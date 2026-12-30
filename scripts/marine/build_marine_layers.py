# -*- coding: utf-8 -*-
"""Pre-renderizza i layer mare MeteoHub in WebP per la Mappa dei rischi.

Perche' esiste (richiesta utente 29/12: "per non intasare lato client le
richieste, servirebbe un workflow dedicato"): il client non deve scaricare
decine di tile WMS da MeteoHub ne' fare richieste per ogni passo. Questo
script, eseguito dal workflow dedicato `marine-map.yml`, scarica UNA volta
per passo i layer mare via GetMap WMS (bbox Italia, EPSG:3857, PNG), li
converte in WebP LOSSLESS (pixel identici: solo conversione di formato, i
contenuti MeteoHub non vengono modificati) e scrive:

  data/mare/layers/<layer_id>/<YYYYMMDDTHHMMZ>.webp   (su branch orphan mare-map)
  data/latest/marine_layers.json                       (manifest su main)

Perche' /wms (GeoServer WMS 1.3.0) e non /wms/cache (GeoWebCache 1.1.1):
  * /wms/cache accetta SOLO tile 1024x1024 tile-aligned (bbox arbitrario o
    WIDTH/HEIGHT diversi -> HTTP 400 "Requested horizontal resolution");
  * /wms (GetMap) accetta WIDTH/HEIGHT arbitrari e CRS=EPSG:3857 con bbox
    dell'Italia: MISURATO 1024x1212 -> PNG 30-37 KB -> WebP lossless 9-12 KB
    in ~1-2 s/passo. La proiezione e' Web Mercator lineare: l'immagine si
    sovrappone con L.imageOverlay(bounds=[[35.0, 6.0], [47.0, 19.5]]).

Licenza: "Marine forecast map" MeteoHub / Agenzia ItaliaMeteo - CINECA,
CC BY 4.0 (attribuzione obbligatoria, salvata nel manifest e nella UI).
Nessun token: solo endpoint pubblici. Se la GetCapabilities fallisce o il
layer primario (ww3_hs-hs) non produce alcun passo, esce 2 SENZA scrivere:
resta l'ultimo manifest+publish valido.

Uso:
  python scripts/marine/build_marine_layers.py \
      --out-dir data/mare --manifest-out data/latest/marine_layers.json \
      --existing-manifest data/latest/marine_layers.json \
      --status-out /tmp/mare_layers_status.json
"""
import argparse
import concurrent.futures
import hashlib
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import fetch_marine_map as FMM  # noqa: E402  (parse_capabilities, parse_status)
import marine_lib as ML  # noqa: E402  (DATUM_SHYFEM, HORIZON_NOTE)
_SCRIPTS_DIR = os.path.dirname(HERE)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from quality import status_contract as _status_contract  # noqa: E402

SCHEMA = "meteorisk.marine_layers/1"
CAPS_URL = "https://maps.mistralportal.it/wms"
GETMAP_URL = "https://maps.mistralportal.it/wms"  # GeoServer WMS 1.3.0 (WIDTH/HEIGHT arbitrari)
WW3_STATUS_URL = "https://maps.mistralportal.it/api/ww3/status"
SHYFEM_STATUS_URL = "https://maps.mistralportal.it/api/marine/shyfem/status"
USER_AGENT = "MeteoRisk-Light-v2/1.0 (marine map pre-render)"

# Bbox geografico (W, S, E, N) che copre tutti i 64 punti offshore + i mari
# italiani: lon 6.0..19.5, lat 35.0..47.0. Dimensione 1024 px di larghezza;
# l'altezza segue l'aspetto Web Mercator (1212 px, misurato).
BBOX_GEO = [6.0, 35.0, 19.5, 47.0]
WIDTH = 1024
MAX_WORKERS = 4
TIMEOUT_S = 60
RETRIES = 2
# Filtro temporale del manifest: tieni solo i passi con t >= now - keep_past_minutes.
# La GetCapabilities MeteoHub elenca anche giorni di passato (es. WW3 27/12 01Z
# con now 29/12): senza filtro lo slider della Mappa dei rischi parte dal passo
# piu' vecchio. 60 min lascia un margine per l'ora in corso (fusorario/clock).
DEFAULT_KEEP_PAST_MINUTES = 60

# Layer pre-renderizzati (3): Hs e T01 di WW3 MEDITA, livello del mare SHYFEM
# con forzante ECMWF (scelta dichiarata: ECMWF e' il modello globale usato
# anche dal resto della pipeline; BOLAM e ICON restano su /mare/ via WMS).
LAYER_DEFS = [
    {"id": "ww3_hs", "name": "ww3_hs-hs", "group": "ww3", "model": "WW3 MEDITA",
     "variable": "hs", "unit": "m", "label": "Altezza significativa dell'onda (Hs)",
     "forcing": None, "required": True},
    {"id": "ww3_t01", "name": "ww3_t01-t01", "group": "ww3", "model": "WW3 MEDITA",
     "variable": "t01", "unit": "s", "label": "Periodo medio dell'onda (T01)",
     "forcing": None, "required": False},
    {"id": "shyfem_ecmwf_wl", "name": "SHYFEM-ECMWF-wl", "group": "shyfem", "model": "SHYFEM",
     "variable": "wl", "unit": "m", "label": "Livello del mare - SHYFEM (ECMWF)",
     "forcing": "ECMWF", "required": False},
]

ATTRIBUTION = "MeteoHub / Agenzia ItaliaMeteo - CINECA (WW3 MEDITA, SHYFEM) - CC BY 4.0"
LICENSE = "CC BY 4.0"
LICENSE_NOTE = ("Marine forecast map - CC BY 4.0, Agenzia ItaliaMeteo - CINECA via MeteoHub. "
                "Qui i PNG GetMap originali sono solo convertiti in WebP lossless (pixel "
                "identici, verificati in build): nessuna modifica a colori, valori o contenuti.")
FORMAT_NOTE = ("WebP lossless (Pillow, method=6) dal PNG GetMap originale: 9-12 KB per passo "
               "contro 30-37 KB del PNG. Palette e pixel sono identici al PNG (verifica pixel "
               "per pixel in fase di build).")


def mercator_x(lon):
    return 6378137.0 * math.radians(lon)


def mercator_y(lat):
    lat = math.radians(lat)
    return 6378137.0 * math.log(math.tan(math.pi / 4.0 + lat / 2.0))


def bbox_3857(bbox_geo):
    w, s, e, n = [float(v) for v in bbox_geo]
    return [mercator_x(w), mercator_y(s), mercator_x(e), mercator_y(n)]


def size_for_bbox(bbox_geo, width=WIDTH):
    """(width, height) con altezza che segue l'aspetto Web Mercator del bbox."""
    minx, miny, maxx, maxy = bbox_3857(bbox_geo)
    height = int(round(float(width) * (maxy - miny) / (maxx - minx)))
    return int(width), height


def parse_time_utc(text):
    s = str(text).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def step_token(time_iso):
    return parse_time_utc(time_iso).strftime("%Y%m%dT%H%MZ")


def step_relpath(layer_id, time_iso):
    return "layers/%s/%s.webp" % (layer_id, step_token(time_iso))


def getmap_url(wms_url, layer_name, time_iso, bbox_geo, width, height):
    minx, miny, maxx, maxy = bbox_3857(bbox_geo)
    params = {
        "SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap",
        "LAYERS": layer_name, "STYLES": "",
        "CRS": "EPSG:3857",
        "BBOX": "%.3f,%.3f,%.3f,%.3f" % (minx, miny, maxx, maxy),
        "WIDTH": str(int(width)), "HEIGHT": str(int(height)),
        "FORMAT": "image/png", "TRANSPARENT": "TRUE",
        "TIME": time_iso,
    }
    return wms_url + "?" + urllib.parse.urlencode(params)


def convert_png_to_webp(png_bytes, expected_size=None, verify=True):
    """PNG -> WebP lossless (method=6). Se verify: decodifica e confronta i pixel."""
    im = Image.open(io.BytesIO(png_bytes))
    im.load()
    if im.format != "PNG":
        raise ValueError("formato immagine inatteso: %r" % im.format)
    if expected_size is not None and tuple(im.size) != tuple(expected_size):
        raise ValueError("dimensione PNG %s != attesa %s" % (im.size, tuple(expected_size)))
    if im.mode == "P":
        # trasparenza della palette: convertire in RGBA prima del salvataggio WebP
        ref = im.convert("RGBA")
    else:
        ref = im.convert("RGBA")
    buf = io.BytesIO()
    ref.save(buf, format="WEBP", lossless=True, method=6)
    webp = buf.getvalue()
    if not webp.startswith(b"RIFF") or webp[8:12] != b"WEBP":
        raise ValueError("output non WebP")
    if verify:
        back = Image.open(io.BytesIO(webp)).convert("RGBA")
        if back.size != ref.size or back.tobytes() != ref.tobytes():
            raise ValueError("WebP lossless non identico al PNG (pixel diversi)")
    return webp


def http_get(url, timeout=TIMEOUT_S, accept="*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", 200)
        body = resp.read()
    if status != 200:
        raise RuntimeError("HTTP %s" % status)
    return body


def plan_layers(caps, layer_defs=None, only=None):
    """[(def, times)] per i layer presenti nella capability (con times ordinati)."""
    defs = layer_defs or LAYER_DEFS
    if only:
        wanted = set(only)
        defs = [d for d in defs if d["id"] in wanted]
    out = []
    for d in defs:
        src = caps.get(d["name"])
        times = (src or {}).get("times") or []
        times = [t for t in times if isinstance(t, str) and t.endswith("Z")]
        if times != sorted(set(times)):
            times = sorted(set(times))
        out.append((d, times))
    return out


def filter_plan_by_time(plan, now, keep_past_minutes=DEFAULT_KEEP_PAST_MINUTES):
    """Tiene solo i passi con t >= now - keep_past_minutes.

    Ritorna (plan_filtrato, source_ranges): plan_filtrato ha la stessa forma di
    plan_layers (ordine dei layer invariato, times filtrati); source_ranges
    conserva per ogni layer il range grezzo della sorgente, il range tenuto e
    quanti passi passati sono stati esclusi (va in manifest.status).
    """
    cutoff = now - timedelta(minutes=float(keep_past_minutes))
    out = []
    ranges = {}
    for d, times in plan:
        kept = []
        for t in times:
            try:
                dt = parse_time_utc(t)
            except (TypeError, ValueError):
                continue
            if dt >= cutoff:
                kept.append(t)
        out.append((d, kept))
        ranges[d["id"]] = {
            "raw_count": len(times),
            "raw_start": times[0] if times else None,
            "raw_end": times[-1] if times else None,
            "kept_count": len(kept),
            "kept_start": kept[0] if kept else None,
            "kept_end": kept[-1] if kept else None,
            "dropped_past": len(times) - len(kept),
        }
    return out, ranges


def compute_input_hash(plan, bbox_geo, width, height):
    """Hash delle SOLE condizioni d'ingresso (layer, elenchi TIME, bbox, size).

    Se non cambia, i PNG (e quindi i WebP) sarebbero identici: il workflow puo'
    fare NO-OP senza riscaricare nulla. generato/tempi non entrano nell'hash.
    """
    material = {
        "bbox": [float(v) for v in bbox_geo], "width": int(width), "height": int(height),
        "layers": [{"id": d["id"], "name": d["name"], "times": list(times)} for d, times in plan],
    }
    return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _fetch_convert_one(wms_url, d, time_iso, bbox_geo, width, height, out_dir, timeout, retries, fetch_convert_fn=None):
    """Scarica un passo, converte, verifica e salva. Ritorna (time_iso, bytes, seconds, err)."""
    t0 = time.time()
    last_err = None
    for attempt in range(max(1, int(retries))):
        try:
            if fetch_convert_fn is not None:
                png, webp = fetch_convert_fn(d["name"], time_iso)
            else:
                url = getmap_url(wms_url, d["name"], time_iso, bbox_geo, width, height)
                png = http_get(url, timeout=timeout)
                if not png.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("risposta non PNG (%d B)" % len(png))
                webp = convert_png_to_webp(png, expected_size=(width, height), verify=True)
            rel = step_relpath(d["id"], time_iso)
            dest = os.path.join(out_dir, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = dest + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(webp)
            os.replace(tmp, dest)
            return time_iso, len(webp), round(time.time() - t0, 3), None
        except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError, RuntimeError) as exc:
            last_err = "%s: %s" % (type(exc).__name__, str(exc)[:120])
            if attempt + 1 < max(1, int(retries)):
                time.sleep(1.5)
    return time_iso, None, round(time.time() - t0, 3), last_err


def build_manifest(generated_at, input_hash, bbox_geo, width, height, layers_out,
                   statuses, build_stats, format_note=FORMAT_NOTE):
    """Manifest `meteorisk.marine_layers/1` (leggero: niente sha per file)."""
    minx, miny, maxx, maxy = bbox_3857(bbox_geo)
    layers = []
    total_steps = 0
    total_bytes = 0
    for lo in layers_out:
        steps = lo["steps"]
        files = ["data/mare/" + s["f"] for s in steps]
        layer_entry = {
            "id": lo["id"], "name": lo["name"], "wms_layer": lo["name"],
            "group": lo["group"], "model": lo["model"], "variable": lo["variable"],
            "unit": lo["unit"], "label": lo["label"], "forcing": lo.get("forcing"),
            "times": [s["t"] for s in steps],
            "count": len(steps),
            "expected_count": lo["expected_count"],
            "complete": len(steps) == lo["expected_count"],
            "missing": lo.get("missing", []),
            "start": steps[0]["t"] if steps else None,
            "end": steps[-1]["t"] if steps else None,
            "steps": [{"t": s["t"], "f": "data/mare/" + s["f"], "b": s["b"]} for s in steps],
        }
        if lo["group"] == "shyfem":
            layer_entry["datum"] = ML.DATUM_SHYFEM
        layers.append(layer_entry)
        total_steps += len(steps)
        total_bytes += sum(s["b"] for s in steps)
    return {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "input_hash": input_hash,
        "source": "MeteoHub - Marine forecast map (WMS GetMap, GeoServer 1.3.0)",
        "wms_url": GETMAP_URL,
        "wms_version": "1.3.0",
        "request_note": ("GetMap WMS 1.3.0 su /wms (NON /wms/cache: accetta solo tile 1024x1024 "
                         "tile-aligned). CRS=EPSG:3857, FORMAT=image/png, TRANSPARENT=TRUE, "
                         "TIME esatto dalla GetCapabilities, STYLES vuoto."),
        "projection": "EPSG:3857 (Web Mercator)",
        "bbox": [float(v) for v in bbox_geo],
        "bbox_3857": [round(minx, 3), round(miny, 3), round(maxx, 3), round(maxy, 3)],
        "width": int(width),
        "height": int(height),
        "leaflet_bounds": [[float(bbox_geo[1]), float(bbox_geo[0])],
                           [float(bbox_geo[3]), float(bbox_geo[2])]],
        "base_path": "data/mare/",
        "format": "image/webp",
        "source_format": "image/png",
        "format_note": format_note,
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "license_note": LICENSE_NOTE,
        "datum_shyfem": ML.DATUM_SHYFEM,
        "datum_shyfem_note": ML.DATUM_SHYFEM_NOTE,
        "horizon_note": ML.HORIZON_NOTE,
        "status": statuses,
        "build": build_stats,
        "total_steps": total_steps,
        "total_bytes": total_bytes,
        "layers": layers,
        "note": ("Layer MeteoHub non modificati nel contenuto (solo PNG->WebP lossless). "
                 "Orizzonte = passi pubblicati dal servizio (WW3 96 passi = 4 giorni di "
                 "calendario, SHYFEM 73 passi = 3 giorni; non 7) e non estendibile via WMS "
                 "(TIME fuori elenco -> HTTP 400); la direzione "
                 "dell'onda non e' un layer WMS MeteoHub; il datum del livello mare SHYFEM non "
                 "e' dichiarato dal servizio (valore informativo, non confrontabile con lo zero mareografico "
                 "locale; non genera episodi). Filtro temporale: tenuti SOLO i passi con t >= now - keep_past_minutes "
                 "(default 60 min; cutoff e range grezzo della sorgente in status.filter e "
                 "status.source_ranges), quindi start e' al massimo ~1 h nel passato. Esiste "
                 "anche data/latest/marine_map.json (manifest WMS per la pagina /mare/, tile "
                 "1024x1024 su /wms/cache): non usato da questa mappa."),
        # 1.3.2.30 - G3/G4: contratto data_status + fallback (additivo).
        "fallback": _status_contract.build_fallback(False),
        "data_status": _status_contract.build_data_status(
            "marine_map_meteohub",
            source_status=("OK" if all(l.get("complete") for l in layers) else "DEGRADED"),
            evaluated_at=generated_at, fallback_active=False, source_slot=generated_at,
            reliability_doc=_status_contract.load_reliability()),
    }


def _write_json_atomic(path, obj):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return len(text.encode("utf-8"))


def _status_out(path, obj):
    if path:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, ensure_ascii=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pre-render layer mare MeteoHub in WebP + manifest")
    ap.add_argument("--out-dir", default="data/mare")
    ap.add_argument("--manifest-out", default="data/latest/marine_layers.json")
    ap.add_argument("--existing-manifest", default=None,
                    help="manifest gia' pubblicato: se input_hash coincide -> NO-OP senza download")
    ap.add_argument("--force", action="store_true", help="ignora --existing-manifest (rebuild)")
    ap.add_argument("--status-out", default=None)
    ap.add_argument("--caps-url", default=CAPS_URL)
    ap.add_argument("--wms-url", default=GETMAP_URL)
    ap.add_argument("--ww3-status-url", default=WW3_STATUS_URL)
    ap.add_argument("--shyfem-status-url", default=SHYFEM_STATUS_URL)
    ap.add_argument("--bbox", default=",".join(str(v) for v in BBOX_GEO))
    ap.add_argument("--width", type=int, default=WIDTH)
    ap.add_argument("--layers", default=None, help="lista id separati da virgola (default: tutti)")
    ap.add_argument("--workers", type=int, default=MAX_WORKERS)
    ap.add_argument("--timeout", type=int, default=TIMEOUT_S)
    ap.add_argument("--retries", type=int, default=RETRIES)
    ap.add_argument("--now", default=None)
    ap.add_argument("--keep-past-minutes", type=float, default=DEFAULT_KEEP_PAST_MINUTES,
                    help="tieni solo i passi con t >= now - keep_past_minutes (default 60)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    if args.now:
        now = datetime.strptime(args.now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    generated_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    t_all = time.time()

    try:
        bbox_geo = [float(v) for v in args.bbox.split(",")]
        if len(bbox_geo) != 4:
            raise ValueError("bbox deve avere 4 valori W,S,E,N")
    except ValueError as exc:
        print("[ERRORE] --bbox non valida: %s" % exc, file=sys.stderr)
        return 2
    width, height = size_for_bbox(bbox_geo, args.width)
    only = [x.strip() for x in args.layers.split(",") if x.strip()] if args.layers else None

    # 1) GetCapabilities (una richiesta)
    caps_url = args.caps_url + "?" + urllib.parse.urlencode(
        {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetCapabilities"})
    t0 = time.time()
    try:
        xml_bytes = http_get(caps_url, timeout=args.timeout, accept="application/xml,text/xml,*/*")
        caps = FMM.parse_capabilities(xml_bytes)
    except Exception as exc:  # rete/XML: nessun file scritto
        print("[ERRORE] GetCapabilities WMS fallita: %s" % exc, file=sys.stderr)
        return 2
    caps_s = round(time.time() - t0, 2)

    if args.keep_past_minutes < 0:
        print("[ERRORE] --keep-past-minutes non puo' essere negativo", file=sys.stderr)
        return 2
    plan_raw = plan_layers(caps, only=only)
    for d, times in plan_raw:
        print("[PLAN] %-16s %-18s %3d passi  %s -> %s" % (
            d["id"], d["name"], len(times), times[0] if times else "-", times[-1] if times else "-"))
    cutoff = now - timedelta(minutes=float(args.keep_past_minutes))
    cutoff_iso = cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
    plan, source_ranges = filter_plan_by_time(plan_raw, now, args.keep_past_minutes)
    for d, times in plan:
        sr = source_ranges[d["id"]]
        print("[FILTER] %-14s tieni %3d/%3d passi  %s -> %s  (cutoff %s, keep_past_minutes=%s)" % (
            d["id"], len(times), sr["raw_count"],
            times[0] if times else "-", times[-1] if times else "-",
            cutoff_iso, args.keep_past_minutes))
    # Un layer che aveva passi in capability ma resta vuoto dopo il filtro e'
    # un errore dichiarato (esce 2 senza scrivere), mai un manifest senza quel layer.
    empty_after_filter = [(d, source_ranges[d["id"]]) for d, times in plan
                          if not times and source_ranges[d["id"]]["raw_count"] > 0]
    if empty_after_filter:
        for d, sr in empty_after_filter:
            print("[ERRORE] layer %s senza passi dopo il filtro temporale "
                  "(cutoff %s, keep_past_minutes=%s; ultimo passo sorgente %s)" % (
                      d["id"], cutoff_iso, args.keep_past_minutes, sr["raw_end"]), file=sys.stderr)
        return 2
    required = [d for d in (LAYER_DEFS if not only else [x for x in LAYER_DEFS if x["id"] in only]) if d.get("required")]
    if required and not any(d["id"] == required[0]["id"] and times for d, times in plan):
        print("[ERRORE] layer primario %s assente o senza passi nella capability" % required[0]["name"],
              file=sys.stderr)
        return 2
    plan = [(d, times) for d, times in plan if times]
    if not plan:
        print("[ERRORE] nessun layer mare utilizzabile nella capability", file=sys.stderr)
        return 2
    input_hash = compute_input_hash(plan, bbox_geo, width, height)
    print("[INFO] input_hash=%s bbox=%s size=%dx%d" % (input_hash[:16], bbox_geo, width, height))

    # 2) NO-OP: stesse condizioni d'ingresso del manifest pubblicato -> nessun download
    if args.existing_manifest and not args.force and os.path.exists(args.existing_manifest):
        try:
            with open(args.existing_manifest, "r", encoding="utf-8") as fh:
                existing = json.load(fh)
        except (OSError, json.JSONDecodeError):
            existing = None
        if isinstance(existing, dict) and existing.get("input_hash") == input_hash \
                and existing.get("width") == width and existing.get("height") == height \
                and existing.get("bbox") == bbox_geo and isinstance(existing.get("layers"), list) \
                and all(l.get("steps") for l in existing["layers"]):
            print("[NOOP] input_hash invariato: layer WebP e manifest gia' aggiornati, nessun download")
            _status_out(args.status_out, {"noop": True, "input_hash": input_hash,
                                          "total_steps": existing.get("total_steps"),
                                          "total_bytes": existing.get("total_bytes"),
                                          "seconds": round(time.time() - t_all, 2)})
            return 0

    # 3) stato servizio (best effort, 2 richieste)
    statuses = {}
    for key, url in (("ww3", args.ww3_status_url), ("shyfem", args.shyfem_status_url)):
        try:
            statuses[key] = FMM.parse_status(json.loads(http_get(url, timeout=20).decode("utf-8")))
        except Exception as exc:
            statuses[key] = {"error": str(exc)[:120]}

    # 4) GetMap + conversione (pool di worker)
    t_fc = time.time()
    layers_out = []
    omitted = []
    requests = 1 + 2  # capability + 2 status
    steps_ok = steps_failed = 0
    for d, times in plan:
        layer_dir = os.path.join(args.out_dir, "layers", d["id"])
        if os.path.isdir(layer_dir):
            for fn in os.listdir(layer_dir):
                if fn.endswith(".webp"):
                    os.remove(os.path.join(layer_dir, fn))
        step_bytes = {}
        missing = []
        requests += len(times)
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = [pool.submit(_fetch_convert_one, args.wms_url, d, t, bbox_geo, width, height,
                                args.out_dir, args.timeout, args.retries) for t in times]
            for fut in concurrent.futures.as_completed(futs):
                t_iso, nbytes, secs, err = fut.result()
                if err is None:
                    step_bytes[t_iso] = nbytes
                    steps_ok += 1
                else:
                    steps_failed += 1
                    missing.append(t_iso)
                    print("[WARN] %s %s fallito: %s" % (d["id"], t_iso, err))
        if not step_bytes:
            omitted.append({"id": d["id"], "name": d["name"], "reason": "nessun passo scaricato"})
            print("[WARN] layer %s omesso: nessun passo scaricato" % d["id"])
            continue
        steps = [{"t": t, "f": step_relpath(d["id"], t), "b": step_bytes[t]}
                 for t in times if t in step_bytes]
        layers_out.append({
            "id": d["id"], "name": d["name"], "group": d["group"], "model": d["model"],
            "variable": d["variable"], "unit": d["unit"], "label": d["label"],
            "forcing": d.get("forcing"), "expected_count": len(times),
            "steps": steps, "missing": sorted(missing),
        })
        print("[OK] %-16s %3d/%3d passi, %d B WebP" % (d["id"], len(steps), len(times), sum(step_bytes.values())))
    fetch_s = round(time.time() - t_fc, 2)

    if not layers_out or (required and not any(l["id"] == required[0]["id"] for l in layers_out)):
        print("[ERRORE] nessun layer pubblicabile (primario assente): nessun file scritto", file=sys.stderr)
        return 2

    build_stats = {
        "seconds_total": round(time.time() - t_all, 2),
        "seconds_capabilities": caps_s,
        "seconds_fetch_convert": fetch_s,
        "http_requests": requests,
        "workers": int(args.workers),
        "steps_ok": steps_ok,
        "steps_failed": steps_failed,
        "layers_produced": len(layers_out),
        "omitted_layers": omitted,
        "png_source": "GetMap WMS 1.3.0 EPSG:3857 PNG trasparente",
    }
    statuses["filter"] = {
        "keep_past_minutes": float(args.keep_past_minutes),
        "cutoff": cutoff_iso,
        "rule": "t >= now - keep_past_minutes",
    }
    statuses["source_ranges"] = source_ranges
    manifest = build_manifest(generated_at, input_hash, bbox_geo, width, height, layers_out,
                              statuses, build_stats)
    text_len = len((json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    print("[OK] manifest %s: %d B raw, %d passi totali, %d B WebP, %.1f s (cap %.2f s + fetch/conv %.2f s, %d richieste HTTP)"
          % (args.manifest_out, text_len, manifest["total_steps"], manifest["total_bytes"],
             build_stats["seconds_total"], caps_s, fetch_s, requests))

    if args.dry_run:
        print("[INFO] --dry-run: manifest non scritto (i WebP sopra sono stati scritti in %s)" % args.out_dir)
    else:
        _write_json_atomic(args.manifest_out, manifest)
        print("[OK] scritto %s" % args.manifest_out)
    _status_out(args.status_out, {
        "noop": False, "input_hash": input_hash, "total_steps": manifest["total_steps"],
        "total_bytes": manifest["total_bytes"], "manifest_bytes": text_len,
        "seconds": build_stats["seconds_total"], "seconds_fetch_convert": fetch_s,
        "http_requests": requests, "steps_failed": steps_failed,
        "layers": {l["id"]: l["count"] for l in manifest["layers"]},
    })
    return 0


if __name__ == "__main__":
    sys.exit(main())
