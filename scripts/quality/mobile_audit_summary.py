#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Riassume gli audit mobile raw (audit_pro/simple/mare.json) in
docs/MOBILE_UX_AUDIT.json (schema meteorisk.mobile_ux_audit/1).

Uso:
    python scripts/quality/mobile_audit_summary.py --raw-dir DIR --out docs/MOBILE_UX_AUDIT.json \
        [--base-record base_archive_record.json]

Il riassunto e' deterministico rispetto agli input (nessun timestamp di
esecuzione proprio: usa i campi finished/started dei raw e gli sha256 dei raw).
"""
import argparse
import hashlib
import json
import os

PAGE_ORDER = ["pro", "simple", "mare"]
SCEN_ORDER = {
    "pro": ["home", "help", "prod_forecast-maps", "prod_radar-player", "prod_nowcast", "prod_forecast",
            "prod_live", "prod_sources", "prod_teleconn", "prod_indici", "intro", "stale"],
    "simple": ["home", "card", "card_hour", "layer_live", "layer_radar", "layer_hydro", "layer_stations", "search"],
    "mare": ["tab_mareggiate", "mareggiate_method_open", "tab_coste", "tab_mappa"],
}
VP_ORDER = ["360x640", "360x800", "390x844", "430x932", "768x1024", "1024x768", "1366x768", "1440x950"]
DETAIL_VPS = {"pro": ["390x844"], "simple": ["390x844"], "mare": ["360x640", "390x844"]}
KEEP_LM = ("leaflet-map", "map", "card", "live-panel", "forecast-maps-panel", "nowcast-panel", "teleconn-panel",
           "indici-panel", "sources-panel", "sync-timeline-panel", "legend-container", "panel-coste", "panel-mappa",
           "map-coast", "point-panel", "geo-list", "help-modal", "intro-banner", "stale-banner", "stale-badge")
BASE_SCEN = {"pro": "home", "simple": "home", "mare": "tab_mareggiate"}


def sha256_file(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def trim_offenders(lst, n=8):
    out = []
    for o in lst[:n]:
        item = {}
        for k in ("sel", "text", "w", "h", "fs", "fg", "bg", "ratio", "left", "right", "top", "need"):
            if k in o:
                v = o[k]
                if k == "text" and isinstance(v, str):
                    v = v[:44]
                item[k] = v
        out.append(item)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-record", default=None)
    args = ap.parse_args()
    raws = {}
    raw_sha = {}
    for page in PAGE_ORDER:
        p = os.path.join(args.raw_dir, "audit_%s.json" % page)
        raws[page] = json.load(open(p, encoding="utf-8"))
        raw_sha[page] = sha256_file(p)
    base_rec = {}
    br = args.base_record or os.path.join(os.path.dirname(os.path.abspath(args.raw_dir)), "base_archive_record.json")
    if os.path.isfile(br):
        base_rec = json.load(open(br, encoding="utf-8"))

    out = {
        "schema": "meteorisk.mobile_ux_audit/1",
        "generated_from": {
            "app_version": "1.3.2.27",
            "app_build": 290,
            "app_file": raws["pro"]["app_file"],
            "main_sha": base_rec.get("main_sha"),
            "main_date": base_rec.get("main_date"),
            "tree_sha": base_rec.get("tree_sha"),
            "pages": {"pro": "/", "simple": "/simple/", "mare": "/mare/"},
            "viewports": VP_ORDER,
            "engine": "Microsoft Edge headless (Playwright Python sync_api, chromium)",
            "method": ("Build locale servito su 127.0.0.1 (file mancanti proxati dal sito live solo per i JSON di repo); "
                       "rete esterna bloccata e immagini esterne stubbate 1x1; Leaflet unpkg di /simple/ rimappato sulla "
                       "copia locale 1.9.4; geocoding mockato (6 risultati) solo nello scenario search; viewport CSS esatto "
                       "senza is_mobile (has_touch per <=768px); <details> chiusi e skip-link esclusi dalle misure di "
                       "overflow; intro banner dismissato via localStorage tranne nello scenario intro."),
            "started": {p: raws[p].get("started") for p in PAGE_ORDER},
            "finished": {p: raws[p].get("finished") for p in PAGE_ORDER},
            "blocked_external_total": {p: raws[p].get("blocked_external_total") for p in PAGE_ORDER},
            "proxy_misses": {p: len(raws[p].get("proxy_misses") or []) for p in PAGE_ORDER},
        },
        "raw_evidence_sha256": raw_sha,
        "matrix": [],
        "details": {},
        "a11y": {},
        "focus": {},
        "help_modal": {},
        "intro_banner": {},
        "stale": {},
        "landmarks_home": {},
        "summary_by_page": {},
    }

    for page in PAGE_ORDER:
        d = raws[page]
        out["details"][page] = {}
        for vp in VP_ORDER:
            if vp not in d["viewports"]:
                continue
            vpd = d["viewports"][vp]
            scns = [s for s in SCEN_ORDER[page] if s in vpd] + sorted(s for s in vpd if s not in SCEN_ORDER[page])
            for scn in scns:
                rec = vpd[scn]
                m = rec.get("measure") or {}
                if "viewport" not in m:
                    out["matrix"].append({"page": page, "viewport": vp, "scenario": scn, "error": m.get("error")})
                    continue
                v = m["viewport"]
                t = m["touch"]
                f = m["font"]
                c = m["contrast"]
                mp = m.get("map")
                row = {
                    "page": page, "viewport": vp, "scenario": scn,
                    "doc_h": v["docH"], "overflow_x": v["overflowX"],
                    "overflow_unclipped": m["overflow"]["unclippedCount"],
                    "clipped_in_scrollers": m["overflow"]["clippedInScrollers"],
                    "touch_total": t["total"], "touch_lt44": t["lt44NoInline"], "touch_lt32": t["lt32NoInline"],
                    "touch_lt24": t["lt24NoInline"], "touch_inline_prose": t["inlineProseExcluded"],
                    "touch_by_tag_lt44": t["byTagLt44"],
                    "font_text_els": f["totalTextEls"], "font_lt12": f["lt12"], "font_lt11": f["lt11"], "font_lt10": f["lt10"],
                    "contrast_eval": c["evaluated"], "contrast_fail": c["failed"], "contrast_unknown": c["unknownBg"],
                    "scrollers": [{"sel": s["sel"], "clientW": s["clientW"], "scrollW": s["scrollW"]} for s in m.get("scrollers", [])],
                    "map_rect": mp["rect"] if mp else None,
                    "map_visible_h": mp["visibleH"] if mp else None,
                    "map_covered_pct": mp["coveredPctSum"] if mp else None,
                    "map_controls": len(mp["controls"]) if mp else None,
                    "console_errors": len(rec.get("console") or []),
                    "pageerrors": len(rec.get("pageerrors") or []),
                    "local_4xx": len(rec.get("bad_local") or []),
                    "local_failed": len(rec.get("failed_local") or []),
                }
                if page == "pro" and scn.startswith("prod_"):
                    row["product_value"] = rec.get("productValue")
                    row["panels_visible"] = sorted(k for k, pv in (rec.get("panels") or {}).items() if pv.get("vis"))
                if page == "simple" and scn == "search":
                    row["geo_list"] = rec.get("geo_list")
                out["matrix"].append(row)
            if vp in DETAIL_VPS[page]:
                out["details"][page][vp] = {}
                for scn in scns:
                    rec = vpd[scn]
                    m = rec.get("measure") or {}
                    if "viewport" not in m:
                        continue
                    lm = {k: vv["rect"] for k, vv in (m.get("landmarks") or {}).items() if vv.get("vis") and k in KEEP_LM}
                    mp = m.get("map")
                    item = {
                        "overflow_offenders": trim_offenders(m["overflow"]["offenders"], 5),
                        "touch_offenders": trim_offenders(m["touch"]["offenders"], 8),
                        "font_offenders": trim_offenders(m["font"]["offenders"], 8),
                        "contrast_offenders": trim_offenders(m["contrast"]["offenders"], 8),
                        "landmarks_visible": lm,
                        "map": {"rect": mp["rect"], "visible_h": mp["visibleH"], "covered_pct": mp["coveredPctSum"],
                                "controls": mp["controls"]} if mp else None,
                    }
                    if page == "pro" and scn == "home":
                        item["focus_sequence"] = rec.get("focus_sequence")
                    if page == "pro" and scn == "help":
                        item["help"] = rec.get("help")
                        item["esc_closes"] = rec.get("esc_closes")
                        item["close_btn_closes"] = rec.get("close_btn_closes")
                    if page == "pro" and scn == "intro":
                        item["intro"] = rec.get("intro")
                    if page == "pro" and scn == "stale":
                        item["stale"] = rec.get("stale")
                    if page == "pro" and scn.startswith("prod_"):
                        item["product_value"] = rec.get("productValue")
                        item["panels"] = rec.get("panels")
                    if page == "simple" and scn == "search":
                        item["geo_list"] = rec.get("geo_list")
                    out["details"][page][vp][scn] = item
        # a11y from 390x844 base scenario
        base = raws[page]["viewports"].get("390x844", {}).get(BASE_SCEN[page])
        if base and "measure" in base and "a11y" in base["measure"]:
            out["a11y"][page] = base["measure"]["a11y"]
        out["focus"][page] = {}
        for vp in ("390x844", "360x640"):
            rec = raws[page]["viewports"].get(vp, {}).get(BASE_SCEN[page], {})
            if rec.get("focus_sequence"):
                out["focus"][page][vp] = rec["focus_sequence"]
        out["landmarks_home"][page] = {}
        for vp in VP_ORDER:
            rec = raws[page]["viewports"].get(vp, {}).get(BASE_SCEN[page])
            if rec and "measure" in rec:
                m = rec["measure"]
                lm = {}
                for k, vv in (m.get("landmarks") or {}).items():
                    if vv.get("vis"):
                        lm[k] = vv["rect"]
                mp = m.get("map")
                sel = {s["id"]: {"rect": s["rect"], "fs": s["fs"], "options": s["options"]} for s in m.get("selectsVisibleTop", []) if s.get("id")}
                out["landmarks_home"][page][vp] = {
                    "visible_landmarks": lm, "selects": sel,
                    "map": {"rect": mp["rect"], "visible_h": mp["visibleH"], "covered_pct": mp["coveredPctSum"],
                            "controls": mp["controls"]} if mp else None,
                    "fixed": m.get("fixed"),
                    "scrollers": [{"sel": s["sel"], "clientW": s["clientW"], "scrollW": s["scrollW"]} for s in m.get("scrollers", [])],
                    "perf": m.get("perf"),
                }
        # help + intro
        if page == "pro":
            for vp in VP_ORDER:
                hr = raws["pro"]["viewports"].get(vp, {}).get("help")
                if hr and "help" in hr:
                    out["help_modal"][vp] = {"help": hr["help"], "esc_closes": hr.get("esc_closes"),
                                             "close_btn_closes": hr.get("close_btn_closes")}
                ir = raws["pro"]["viewports"].get(vp, {}).get("intro")
                if ir and "intro" in ir:
                    out["intro_banner"][vp] = ir["intro"]
                sr = raws["pro"]["viewports"].get(vp, {}).get("stale")
                if sr and "stale" in sr:
                    out["stale"][vp] = sr["stale"]

    # summary per page
    for page in PAGE_ORDER:
        rows = [r for r in out["matrix"] if r["page"] == page and "overflow_x" in r]
        over = [r for r in rows if r["overflow_x"] > 0]
        out["summary_by_page"][page] = {
            "scenarios_measured": len(rows),
            "scenarios_with_overflow": [
                {"viewport": r["viewport"], "scenario": r["scenario"], "overflow_x": r["overflow_x"],
                 "offenders": r["overflow_unclipped"]} for r in over
            ],
            "max_overflow_x": max((r["overflow_x"] for r in rows), default=None),
            "max_touch_lt44": max((r["touch_lt44"] for r in rows), default=None),
            "max_touch_lt32": max((r["touch_lt32"] for r in rows), default=None),
            "max_font_lt11": max((r["font_lt11"] for r in rows), default=None),
            "max_contrast_fail": max((r["contrast_fail"] for r in rows), default=None),
            "pageerrors_total": sum(r.get("pageerrors", 0) for r in rows),
            "local_4xx_total": sum(r.get("local_4xx", 0) for r in rows),
            "local_failed_total": sum(r.get("local_failed", 0) for r in rows),
        }

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=1, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    print("WROTE", args.out, os.path.getsize(args.out), "bytes; matrix rows", len(out["matrix"]))


if __name__ == "__main__":
    main()
