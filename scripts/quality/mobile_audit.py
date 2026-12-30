#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit mobile misurato (Intervento 11, sezione 11) - Edge headless via Playwright.

Uso (dalla root del repo):
    python scripts/quality/mobile_audit.py pro|simple|mare|all [--out DIR]
        [--root DIR] [--port 8791] [--vp 390x844] [--no-shots]

Cosa fa: serve il build LOCALE su 127.0.0.1 (i file mancanti del repo vengono
proxati dal sito live: solo per JSON non inclusi nello snapshot), blocca la rete
esterna (tile S3/DPC, API Open-Meteo, WMS, EUMETSAT, RainViewer) e stubbizza le
immagini esterne con un PNG 1x1. Leaflet unpkg di /simple/ e' rimappato sulla
copia locale 1.9.4 (data/geography/leaflet/), l'API di geocoding (solo nello
scenario "search") riceve una risposta finta deterministica. In questo modo le
misure di layout sono riproducibili e i 403 esterni non entrano nei conteggi.

Misura per ogni viewport (360x640, 360x800, 390x844, 430x932, 768x1024,
1024x768, 1366x768, 1440x950 come riferimento) e per ogni pagina:
- overflow orizzontale della pagina (scrollWidth - innerWidth) ed elementi che
  sbordano senza essere dentro un contenitore scrollabile (i figli di <details>
  chiusi e lo skip-link sono esclusi);
- touch target interattivi visibili: totale e <44 / <32 / <24 px (i link inline
  nel testo sono contati a parte);
- leggibilita': elementi con testo a <12 / <11 / <10 px; contrasto WCAG 2.x su
  sfondo a tinta (4,5:1 normale, 3:1 grande), sfondi con gradiente non valutati;
- accessibilita': nomi accessibili, alt, lang, landmarks, aria-live, skip link,
  focus da tastiera (sequenza Tab: indicatore outline presente);
- overlay/mappa: rettangolo della mappa, altezza visibile entro la piega,
  percentuale di mappa coperta dai controlli in sovraimpressione;
- prestazioni: risorse fetchate, nodi DOM, heap JS, tempi di caricamento;
- console error/pageerror (solo per capire i casi; le richieste esterne
  bloccate non sono difetti dell'app).

Output: <out>/audit_<page>.json (raw) e <out>/shots/*.png se non --no-shots.
Richiede Microsoft Edge + playwright Python (sync_api). Vedi docs/RESPONSIVE_TESTS.md.
"""
import argparse
import glob
import http.server
import json
import os
import re
import socketserver
import sys
import threading
import time
import urllib.request

from playwright.sync_api import sync_playwright

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
LIVE = "https://meteoriskitalia-netizen.github.io/MeteoRisk-Light-v2/"
PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da6364f8cf0000000300014d3f5f8e0000000049454e44ae426082")

VIEWPORTS = [
    ("360x640", 360, 640, True),
    ("360x800", 360, 800, True),
    ("390x844", 390, 844, True),
    ("430x932", 430, 932, True),
    ("768x1024", 768, 1024, False),
    ("1024x768", 1024, 768, False),
    ("1366x768", 1366, 768, False),
    ("1440x950", 1440, 950, False),
]

GEO_FAKE = json.dumps({
    "results": [
        {"name": "Roma", "latitude": 41.89, "longitude": 12.48, "country": "Italia", "country_code": "IT",
         "admin1": "Lazio", "admin2": "Roma", "timezone": "Europe/Rome", "population": 2873000},
        {"name": "Roma Capitale", "latitude": 41.9, "longitude": 12.5, "country": "Italia", "country_code": "IT",
         "admin1": "Lazio", "timezone": "Europe/Rome", "population": 1000},
        {"name": "Romano di Lombardia", "latitude": 45.52, "longitude": 9.75, "country": "Italia", "country_code": "IT",
         "admin1": "Lombardia", "admin2": "Bergamo", "timezone": "Europe/Rome", "population": 20000},
        {"name": "Romagnano Sesia", "latitude": 45.63, "longitude": 8.38, "country": "Italia", "country_code": "IT",
         "admin1": "Piemonte", "admin2": "Novara", "timezone": "Europe/Rome", "population": 4000},
        {"name": "Rometta", "latitude": 38.17, "longitude": 15.42, "country": "Italia", "country_code": "IT",
         "admin1": "Sicilia", "admin2": "Messina", "timezone": "Europe/Rome", "population": 2000},
    ]
}).encode("utf-8")


def detect_app_file(root):
    best = None
    best_key = None
    for path in glob.glob(os.path.join(root, "mri-light-*.html")):
        m = re.search(r"mri-light-([0-9]+(?:\.[0-9]+)*)\.html$", os.path.basename(path))
        if not m:
            continue
        key = tuple(int(x) for x in m.group(1).split("."))
        if best_key is None or key > best_key:
            best_key, best = key, os.path.basename(path)
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("page", choices=["pro", "simple", "mare", "all"])
    ap.add_argument("--root", default=os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")))
    ap.add_argument("--out", default=None)
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--vp", default=None, help="un solo viewport, es. 390x844")
    ap.add_argument("--no-shots", action="store_true")
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    out_dir = os.path.abspath(args.out or os.path.join(root, "evidence", "mobile_audit"))
    shots_dir = os.path.join(out_dir, "shots")
    os.makedirs(shots_dir, exist_ok=True)
    app_file = detect_app_file(root)
    if not app_file:
        raise SystemExit("nessun mri-light-*.html in " + root)
    collect_js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mobile_audit_collect.js"), encoding="utf-8").read()
    baseurl = "http://127.0.0.1:%d" % args.port
    urls = {"pro": baseurl + "/", "simple": baseurl + "/simple/", "mare": baseurl + "/mare/"}
    viewports = VIEWPORTS
    if args.vp:
        viewports = [v for v in VIEWPORTS if v[0] == args.vp]
        if not viewports:
            raise SystemExit("viewport sconosciuto: " + args.vp)
    pages = ["pro", "simple", "mare"] if args.page == "all" else [args.page]

    cache = {}
    proxy_log = []
    state = {"blocked": {}, "blocked_total": 0, "ext_fetch": 0, "img_stub": 0, "fresh_mode": "fresh"}

    def _iso(ms):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ms / 1000.0))

    def rewrite_freshness(rel):
        """Congela i timestamp di staleness (radar/nowcast/meteo) per un audit
        deterministico: fresh (-10/-7/-5 min) o stale (-32h04m)."""
        if rel not in ("data/radar/latest.json", "data/radar/nowcast.json", "data/latest/metadata.json"):
            return None
        local = os.path.join(root, rel.replace("/", os.sep))
        if not os.path.isfile(local):
            return None
        try:
            j = json.loads(open(local, encoding="utf-8").read())
        except Exception:
            return None
        now_ms = time.time() * 1000.0
        stale = state.get("fresh_mode") == "stale"
        old = _iso(now_ms - (32 * 60 + 4) * 60000.0)
        if rel == "data/radar/latest.json":
            base_ms = now_ms - ((32 * 60 + 4) if stale else 10) * 60000.0
            if "radar_timestamp" in j: j["radar_timestamp"] = old if stale else _iso(base_ms)
            if "radar_timestamp_ms" in j: j["radar_timestamp_ms"] = int(base_ms)
            if "generated_at" in j: j["generated_at"] = old if stale else _iso(now_ms - 7 * 60000.0)
        elif rel == "data/radar/nowcast.json":
            val = old if stale else _iso(now_ms - 5 * 60000.0)
            if "source_slot" in j: j["source_slot"] = val
            if "generated_at" in j: j["generated_at"] = val
        elif rel == "data/latest/metadata.json":
            j["generated_at"] = old if stale else _iso(now_ms - 7 * 60000.0)
        return json.dumps(j).encode("utf-8")

    def live_fetch(path):
        if path in cache:
            return cache[path]
        try:
            req = urllib.request.Request(LIVE + path, headers={"User-Agent": "meteorisk-mobile-audit"})
            with urllib.request.urlopen(req, timeout=20) as r:
                data = (r.read(), r.headers.get("Content-Type") or "application/octet-stream")
            cache[path] = data
            return data
        except Exception as exc:  # noqa: BLE001
            proxy_log.append({"path": path, "error": str(exc)[:120]})
            return None

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=root, **kw)

        def log_message(self, *a):
            pass

        def guess_type(self, path):
            if path.endswith(".html"):
                return "text/html; charset=utf-8"
            if path.endswith(".js") or path.endswith(".mjs"):
                return "application/javascript; charset=utf-8"
            if path.endswith(".json") or path.endswith(".geojson"):
                return "application/json; charset=utf-8"
            if path.endswith(".css"):
                return "text/css; charset=utf-8"
            return super().guess_type(path)

        def do_GET(self):
            p = self.path.split("?", 1)[0]
            rel = p.lstrip("/")
            if p in ("/", "/index.html"):
                rel = app_file
            elif p in ("/simple/", "/simple"):
                rel = "simple/index.html"
            elif p in ("/mare/", "/mare"):
                rel = "mare/index.html"
            local = os.path.join(root, rel.replace("/", os.sep))
            if not os.path.isfile(local) and rel == "index.html":
                local = os.path.join(root, app_file)
            if os.path.isfile(local):
                try:
                    with open(local, "rb") as fh:
                        data = fh.read()
                    rel_norm = rel.replace("\\", "/")
                    fresh = rewrite_freshness(rel_norm)
                    if fresh is not None:
                        data = fresh
                    if rel_norm == "simple/index.html":
                        # Simple carica Leaflet 1.9.4 da unpkg con SRI: in audit locale
                        # e senza rete esterna usiamo la copia locale 1.9.4 (CSS con
                        # immagini incorporate, JS identico) togliendo l'integrity.
                        txt = data.decode("utf-8")
                        txt = txt.replace("https://unpkg.com/leaflet@1.9.4/dist/leaflet.css", "/data/geography/leaflet/leaflet.css")
                        txt = txt.replace("https://unpkg.com/leaflet@1.9.4/dist/leaflet.js", "/data/geography/leaflet/leaflet.js")
                        txt = txt.replace(' integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="', "")
                        txt = txt.replace(' integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="', "")
                        data = txt.encode("utf-8")
                    ctype = self.guess_type(local)
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    return
                except Exception:
                    pass
            got = live_fetch(rel)
            if got is not None:
                data, ctype = got
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_response(404)
            self.end_headers()

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = Server(("127.0.0.1", args.port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.3)
    leaflet_css = open(os.path.join(root, "data", "geography", "leaflet", "leaflet.css"), "rb").read()
    leaflet_js = open(os.path.join(root, "data", "geography", "leaflet", "leaflet.js"), "rb").read()

    def route_handler(route):
        req = route.request
        url = req.url
        if url.startswith(baseurl + "/"):
            return route.continue_()
        if "unpkg.com/leaflet@1.9.4/dist/leaflet.css" in url:
            return route.fulfill(status=200, content_type="text/css", body=leaflet_css)
        if "unpkg.com/leaflet@1.9.4/dist/leaflet.js" in url:
            return route.fulfill(status=200, content_type="application/javascript", body=leaflet_js)
        if "geocoding-api.open-meteo.com" in url:
            return route.fulfill(status=200, content_type="application/json", body=GEO_FAKE)
        if req.resource_type == "image":
            state["img_stub"] += 1
            return route.fulfill(status=200, content_type="image/png", body=PNG_1X1)
        host = url.split("/")[2] if "://" in url else url
        state["blocked"][host] = state["blocked"].get(host, 0) + 1
        state["blocked_total"] += 1
        if req.resource_type in ("fetch", "xhr"):
            state["ext_fetch"] += 1
        return route.abort()

    def new_ctx(browser, w, h, mobile):
        # Niente is_mobile (in Chrome headless espande il layout viewport oltre il
        # device quando un elemento sborda, mascherando l'overflow): viewport CSS
        # esatto = larghezza device + has_touch per i viewport <= 768.
        kw = {"viewport": {"width": w, "height": h}, "service_workers": "block",
              "device_scale_factor": 1, "has_touch": bool(w <= 768), "is_mobile": False}
        ctx = browser.new_context(**kw)
        ctx.add_init_script("try { localStorage.setItem('mri.introBanner.v1','1'); } catch (e) {}")
        ctx.route("**/*", route_handler)
        return ctx

    def attach(page, bucket):
        def on_console(msg):
            if msg.type in ("error", "warning"):
                bucket["console"].append({"type": msg.type, "text": msg.text[:300]})
        def on_pageerror(err):
            bucket["pageerrors"].append(str(err)[:300])
        def on_requestfailed(req):
            if not req.url.startswith(baseurl):
                return
            bucket["failed_local"].append({"url": req.url[:200], "failure": (req.failure or "")[:120]})
        def on_response(resp):
            if resp.status >= 400 and resp.url.startswith(baseurl):
                bucket["bad_local"].append({"status": resp.status, "url": resp.url[:200]})
        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        page.on("requestfailed", on_requestfailed)
        page.on("response", on_response)

    def new_bucket():
        return {"console": [], "pageerrors": [], "failed_local": [], "bad_local": []}

    def focus_audit(page, n=14):
        page.evaluate("() => { try { document.activeElement && document.activeElement.blur(); } catch(e){} window.scrollTo(0,0); }")
        page.wait_for_timeout(200)
        out = []
        for _ in range(n):
            page.keyboard.press("Tab")
            page.wait_for_timeout(90)
            info = page.evaluate("""() => {
              const el = document.activeElement;
              if (!el || el === document.body) return null;
              const c = getComputedStyle(el); const r = el.getBoundingClientRect();
              let s = el.tagName.toLowerCase();
              if (el.id) s += '#' + el.id;
              else if (el.className && typeof el.className === 'string') s += '.' + el.className.trim().split(/\\s+/).slice(0,2).join('.');
              let hasInd = (c.outlineStyle !== 'none' && parseFloat(c.outlineWidth) > 0);
              let fv = false; try { fv = el.matches(':focus-visible'); } catch (e) {}
              return { sel: s, text: ((el.innerText || el.getAttribute('aria-label') || el.getAttribute('title') || '').replace(/\\s+/g,' ').trim()).slice(0,40),
                       visible: r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth,
                       indicator: !!hasInd, focusVisible: fv, outline: c.outlineStyle + ' ' + c.outlineWidth,
                       bg: c.backgroundColor, border: c.borderTopColor,
                       rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] };
            }""")
            if info:
                out.append(info)
        return out

    def run_page(browser, page_name):
        out = {"page": page_name, "url": urls[page_name], "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "app_file": app_file, "edge": EDGE, "viewports": {}, "proxy_misses": [], "shots": []}

        def save():
            with open(os.path.join(out_dir, "audit_%s.json" % page_name), "w", encoding="utf-8", newline="\n") as fh:
                json.dump(out, fh, indent=1, ensure_ascii=False)
                fh.write("\n")

        def snap(page, name):
            if args.no_shots:
                return
            p = os.path.join(shots_dir, name + ".png")
            try:
                page.screenshot(path=p)
                out["shots"].append(os.path.basename(p))
            except Exception:
                pass

        def store(vp, scn, page, bucket, extra=None):
            try:
                m = page.evaluate(collect_js)
            except Exception as exc:  # noqa: BLE001
                m = {"error": str(exc)}
            rec = {"measure": m, "console": bucket["console"][:40], "pageerrors": bucket["pageerrors"][:20],
                   "failed_local": bucket["failed_local"][:20], "bad_local": bucket["bad_local"][:20]}
            if extra:
                rec.update(extra)
            out["viewports"].setdefault(vp, {})[scn] = rec
            save()
            if "viewport" in rec["measure"]:
                m2 = rec["measure"]
                print("  [%s] %-18s vw=%d overflow=%s touch44=%s(<32:%s) font<11=%s contrastFail=%s errors=%d" % (
                    vp, scn, m2["viewport"]["w"], m2["viewport"]["overflowX"], m2["touch"]["lt44NoInline"],
                    m2["touch"]["lt32NoInline"], m2["font"]["lt11"], m2["contrast"]["failed"],
                    len(bucket["pageerrors"])), flush=True)
            else:
                print("  [%s] %-18s ERROR %s" % (vp, scn, rec["measure"].get("error")), flush=True)
            return rec

        for vpname, w, h, mob in viewports:
            print("== %s %s" % (page_name.upper(), vpname), flush=True)
            out["viewports"].setdefault(vpname, {})
            if page_name == "pro":
                ctx = new_ctx(browser, w, h, mob)
                page = ctx.new_page()
                b = new_bucket()
                attach(page, b)
                page.goto(urls["pro"], wait_until="domcontentloaded", timeout=120000)
                page.wait_for_load_state("domcontentloaded", timeout=120000)
                try:
                    page.wait_for_function("() => typeof selectProduct === 'function' && !!document.getElementById('app-version-badge')", timeout=30000)
                except Exception:
                    pass
                page.wait_for_timeout(5500)
                snap(page, "pro_%s_home" % vpname)
                extra = {"product": page.evaluate("() => document.getElementById('product-select') ? document.getElementById('product-select').value : null"),
                         "metric": page.evaluate("() => document.getElementById('metric-select') ? document.getElementById('metric-select').value : null")}
                if vpname in ("390x844", "360x640"):
                    extra["focus_sequence"] = focus_audit(page, 14)
                store(vpname, "home", page, b, extra)
                for k in b:
                    b[k].clear()
                try:
                    page.evaluate("() => { const el = document.getElementById('help-btn'); if (el) el.click(); }")
                    page.wait_for_timeout(500)
                    help_info = page.evaluate("""() => {
                      const m = document.getElementById('help-modal');
                      const card = m ? m.querySelector('.help-card') : null;
                      const body = document.getElementById('help-body');
                      const close = document.getElementById('help-close');
                      const r = (e) => { if (!e) return null; const x = e.getBoundingClientRect(); return {x:Math.round(x.x),y:Math.round(x.y),w:Math.round(x.width),h:Math.round(x.height),bottom:Math.round(x.bottom),right:Math.round(x.right)}; };
                      return { hidden: m ? m.hidden : null, modalDisplay: m ? getComputedStyle(m).display : null,
                        modal: r(m), card: r(card), body: body ? { rect:r(body), scrollH: body.scrollHeight, clientH: body.clientHeight, scrollable: body.scrollHeight > body.clientHeight + 2, overflowY: getComputedStyle(body).overflowY } : null,
                        close: close ? { rect:r(close), w:Math.round(close.getBoundingClientRect().width), h:Math.round(close.getBoundingClientRect().height) } : null,
                        textLen: m ? (m.innerText || '').replace(/\\s+/g,' ').trim().length : 0,
                        role: m ? m.getAttribute('role') : null, ariaModal: m ? m.getAttribute('aria-modal') : null };
                    }""")
                    snap(page, "pro_%s_help" % vpname)
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(350)
                    esc_hidden = page.evaluate("() => { const m = document.getElementById('help-modal'); return m ? (m.hidden || getComputedStyle(m).display === 'none') : null; }")
                    page.evaluate("() => { const el = document.getElementById('help-btn'); if (el) el.click(); }")
                    page.wait_for_timeout(300)
                    page.evaluate("() => { const el = document.getElementById('help-close'); if (el) el.click(); }")
                    page.wait_for_timeout(300)
                    close_hidden = page.evaluate("() => { const m = document.getElementById('help-modal'); return m ? (m.hidden || getComputedStyle(m).display === 'none') : null; }")
                    store(vpname, "help", page, b, {"help": help_info, "esc_closes": esc_hidden, "close_btn_closes": close_hidden})
                except Exception as exc:  # noqa: BLE001
                    store(vpname, "help", page, b, {"error": str(exc)})
                prods = ["forecast-maps", "radar-player", "nowcast", "forecast", "live", "sources", "teleconn", "indici"]
                for prod in prods:
                    for k in b:
                        b[k].clear()
                    try:
                        if prod == "indici":
                            page.evaluate("() => { try { applyAppMode('dev'); } catch(e) {} }")
                            page.wait_for_timeout(500)
                        try:
                            page.select_option("#product-select", prod, timeout=4000)
                        except Exception:
                            page.evaluate("(p) => { const s = document.getElementById('product-select'); if (s) s.value = p; selectProduct(p); }", prod)
                        page.wait_for_timeout(3600 if prod == "radar-player" else 2200)
                        if vpname in ("360x640", "390x844"):
                            snap(page, "pro_%s_%s" % (vpname, prod))
                        vis = page.evaluate("""() => {
                          const ids = ['sources-panel','forecast-maps-panel','live-panel','nowcast-panel','teleconn-panel','indici-panel','forecast-legend-panel','mare-panel','sync-timeline-panel','legend-container'];
                          const out = {};
                          for (const id of ids) { const e = document.getElementById(id); if (!e) continue; const r = e.getBoundingClientRect(); const c = getComputedStyle(e); out[id] = { vis: !(c.display==='none'||c.visibility==='hidden'||e.hidden||r.width<1||r.height<1), rect:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)] }; }
                          const ps = document.getElementById('product-select');
                          return { productValue: ps ? ps.value : null, panels: out };
                        }""")
                        store(vpname, "prod_" + prod, page, b, vis)
                    except Exception as exc:  # noqa: BLE001
                        out["viewports"][vpname]["prod_" + prod] = {"error": str(exc)}
                ctx.close()
                # intro banner (fresh, senza localStorage)
                ctx = new_ctx(browser, w, h, mob)
                page = ctx.new_page()
                page.add_init_script("try { localStorage.removeItem('mri.introBanner.v1'); } catch (e) {}")
                b = new_bucket()
                attach(page, b)
                page.goto(urls["pro"], wait_until="domcontentloaded", timeout=120000)
                page.wait_for_load_state("domcontentloaded", timeout=120000)
                try:
                    page.wait_for_function("() => typeof selectProduct === 'function' && !!document.getElementById('app-version-badge')", timeout=30000)
                except Exception:
                    pass
                page.wait_for_timeout(4500)
                intro = page.evaluate("""() => {
                  const el = document.getElementById('intro-banner');
                  if (!el) return null;
                  const r = el.getBoundingClientRect();
                  const btns = Array.from(el.querySelectorAll('button')).map((b) => { const q = b.getBoundingClientRect(); return { id: b.id, w: Math.round(q.width), h: Math.round(q.height), text: (b.innerText||'').trim().slice(0,30) }; });
                  return { hidden: el.hidden, display: getComputedStyle(el).display, rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
                           bottom: Math.round(r.bottom), buttons: btns, textLen: (el.innerText||'').replace(/\\s+/g,' ').trim().length };
                }""")
                snap(page, "pro_%s_intro" % vpname)
                store(vpname, "intro", page, b, {"intro": intro})
                ctx.close()

                # ---- stale 32h (banner in flusso + badge fixed) - solo viewport chiave
                if vpname in ("360x640", "390x844", "1440x950"):
                    state["fresh_mode"] = "stale"
                    try:
                        ctx = new_ctx(browser, w, h, mob)
                        page = ctx.new_page()
                        b = new_bucket()
                        attach(page, b)
                        page.goto(urls["pro"], wait_until="domcontentloaded", timeout=120000)
                        page.wait_for_load_state("domcontentloaded", timeout=120000)
                        try:
                            page.wait_for_function("() => typeof selectProduct === 'function' && !!document.getElementById('app-version-badge')", timeout=30000)
                        except Exception:
                            pass
                        page.wait_for_timeout(5000)
                        snap(page, "pro_%s_stale" % vpname)
                        stale = page.evaluate("""() => {
                          const bn = document.getElementById('stale-banner'); const bd = document.getElementById('stale-badge');
                          const R = (e) => { if (!e) return null; const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; };
                          const map = document.getElementById('leaflet-map'); const mr = map ? map.getBoundingClientRect() : null;
                          let overlap = 0;
                          if (bd && mr) { const r = bd.getBoundingClientRect(); const ix = Math.max(0, Math.min(r.right, mr.right) - Math.max(r.left, mr.left)); const iy = Math.max(0, Math.min(r.bottom, mr.bottom) - Math.max(r.top, mr.top)); overlap = mr.width * mr.height > 0 ? Math.round(ix * iy / (mr.width * mr.height) * 1000) / 10 : 0; }
                          return { banner: bn ? { hidden: bn.hidden, display: getComputedStyle(bn).display, rect: R(bn), text: (bn.innerText||'').replace(/\\s+/g,' ').trim().slice(0,160), level: bn.getAttribute('data-level') } : null,
                                   badge: bd ? { display: getComputedStyle(bd).display, rect: R(bd), text: (bd.innerText||'').replace(/\\s+/g,' ').trim().slice(0,140), level: bd.getAttribute('data-level') } : null,
                                   mapRect: R(map), badgeOverMapPct: overlap };
                        }""")
                        store(vpname, "stale", page, b, {"stale": stale})
                        ctx.close()
                    except Exception as exc:  # noqa: BLE001
                        out["viewports"][vpname]["stale"] = {"error": str(exc)}
                    finally:
                        state["fresh_mode"] = "fresh"
            elif page_name == "simple":
                ctx = new_ctx(browser, w, h, mob)
                page = ctx.new_page()
                b = new_bucket()
                attach(page, b)
                page.goto(urls["simple"], wait_until="domcontentloaded", timeout=120000)
                page.wait_for_load_state("domcontentloaded", timeout=120000)
                try:
                    page.wait_for_function("() => typeof setLayer === 'function' && typeof selectProvince === 'function'", timeout=30000)
                except Exception:
                    pass
                page.wait_for_timeout(3200)
                snap(page, "simple_%s_home" % vpname)
                fb = focus_audit(page, 14) if vpname in ("390x844", "360x640") else None
                store(vpname, "home", page, b, {"focus_sequence": fb} if fb else None)
                try:
                    page.evaluate("() => { if (typeof selectProvince === 'function') selectProvince('RM', 'test audit'); }")
                    page.wait_for_timeout(900)
                    snap(page, "simple_%s_card" % vpname)
                    store(vpname, "card", page, b)
                    page.evaluate("() => { const t = document.getElementById('tab-hour'); if (t) t.click(); }")
                    page.wait_for_timeout(700)
                    store(vpname, "card_hour", page, b)
                    page.evaluate("() => { if (typeof closeCard === 'function') closeCard(); }")
                    page.wait_for_timeout(250)
                except Exception as exc:  # noqa: BLE001
                    out["viewports"][vpname]["card"] = {"error": str(exc)}
                for layer, waitms in [("live", 1300), ("radar", 1000), ("hydro", 700), ("stations", 1000)]:
                    try:
                        page.evaluate("(l) => { setLayer(l); }", layer)
                        page.wait_for_timeout(waitms)
                        if vpname in ("390x844", "360x640"):
                            snap(page, "simple_%s_%s" % (vpname, layer))
                        store(vpname, "layer_" + layer, page, b)
                    except Exception as exc:  # noqa: BLE001
                        out["viewports"][vpname]["layer_" + layer] = {"error": str(exc)}
                try:
                    page.evaluate("() => { setLayer('precip'); }")
                    page.wait_for_timeout(400)
                    page.evaluate("() => { const i = document.getElementById('geo-input'); if (i) { i.focus(); i.value = 'Roma'; i.dispatchEvent(new Event('input', {bubbles:true})); } }")
                    page.wait_for_timeout(900)
                    snap(page, "simple_%s_search" % vpname)
                    geo = page.evaluate("""() => { const l = document.getElementById('geo-list'); if (!l) return null; const r = l.getBoundingClientRect(); return { open: l.classList.contains('open'), rows: l.querySelectorAll('.geo-row').length, rect:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)], bottom: Math.round(r.bottom), vh: innerHeight }; }""")
                    store(vpname, "search", page, b, {"geo_list": geo})
                except Exception as exc:  # noqa: BLE001
                    out["viewports"][vpname]["search"] = {"error": str(exc)}
                ctx.close()
            elif page_name == "mare":
                ctx = new_ctx(browser, w, h, mob)
                page = ctx.new_page()
                b = new_bucket()
                attach(page, b)
                page.goto(urls["mare"], wait_until="domcontentloaded", timeout=120000)
                page.wait_for_load_state("domcontentloaded", timeout=120000)
                try:
                    page.wait_for_function("() => window.MarePage && typeof window.MarePage.selectTab === 'function'", timeout=30000)
                except Exception:
                    pass
                page.wait_for_timeout(4000)
                snap(page, "mare_%s_mareggiate" % vpname)
                fb = focus_audit(page, 14) if vpname in ("390x844", "360x640") else None
                store(vpname, "tab_mareggiate", page, b, {"focus_sequence": fb} if fb else None)
                try:
                    page.evaluate("() => { const d = document.getElementById('ev-method'); if (d) d.open = true; }")
                    page.wait_for_timeout(300)
                    store(vpname, "mareggiate_method_open", page, b)
                    page.evaluate("() => { const d = document.getElementById('ev-method'); if (d) d.open = false; }")
                except Exception as exc:  # noqa: BLE001
                    out["viewports"][vpname]["mareggiate_method_open"] = {"error": str(exc)}
                try:
                    page.evaluate("() => { window.MarePage.selectTab('coste'); }")
                    page.wait_for_timeout(1800)
                    page.evaluate("() => { try { window.MarePage.selectPoint(0); } catch(e) {} }")
                    page.wait_for_timeout(600)
                    snap(page, "mare_%s_coste" % vpname)
                    store(vpname, "tab_coste", page, b)
                except Exception as exc:  # noqa: BLE001
                    out["viewports"][vpname]["tab_coste"] = {"error": str(exc)}
                try:
                    page.evaluate("() => { window.MarePage.selectTab('mappa'); }")
                    page.wait_for_timeout(1800)
                    snap(page, "mare_%s_mappa" % vpname)
                    store(vpname, "tab_mappa", page, b)
                except Exception as exc:  # noqa: BLE001
                    out["viewports"][vpname]["tab_mappa"] = {"error": str(exc)}
                ctx.close()
        out["proxy_misses"] = proxy_log[:30]
        out["blocked_external_hosts"] = state["blocked"]
        out["blocked_external_total"] = state["blocked_total"]
        out["image_stubs"] = state["img_stub"]
        out["external_fetch_blocked"] = state["ext_fetch"]
        out["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        save()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=EDGE, headless=True,
                                     args=["--disable-gpu", "--no-first-run", "--no-default-browser-check", "--hide-scrollbars"])
        try:
            for pg in pages:
                t0 = time.time()
                run_page(browser, pg)
                print("DONE", pg, "in", round(time.time() - t0, 1), "s", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
