# -*- coding: utf-8 -*-
"""Genera il manifest `data/latest/marine_map.json` per la mappa WMS mare
(MeteoHub / Agenzia ItaliaMeteo - CINECA, CC BY 4.0).

Perche' esiste: il browser non deve scaricare la GetCapabilities WMS 1.3.0
(~430 KB) ne' indovinare i `TIME` esatti (il servizio risponde HTTP 400 se il
TIME non e' un passo valido). Questo script legge una volta la capability,
estrae i 5 layer mare con i rispettivi elenchi di istanti, legge gli endpoint
di stato WW3/SHYFEM (lastRun/lastUpdate) e scrive un manifest di ~3-5 KB.

Nessuna modifica ai dati/tile: solo metadati; la pagina usa `/wms/cache`
(WMS 1.1.1 GeoWebCache, tile 1024x1024, `TIME` esatto).

Solo stdlib (urllib + xml.etree). Se la capability non risponde o un layer
atteso manca, esce 2 SENZA scrivere: resta l'ultimo manifest valido.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import marine_lib as ML  # noqa: E402

_SCRIPTS_DIR = os.path.dirname(HERE)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from quality import status_contract as _status_contract  # noqa: E402

CAPS_URL = "https://maps.mistralportal.it/wms"
WMS_CACHE_URL = "https://maps.mistralportal.it/wms/cache"
WW3_STATUS_URL = "https://maps.mistralportal.it/api/ww3/status"
SHYFEM_STATUS_URL = "https://maps.mistralportal.it/api/marine/shyfem/status"
USER_AGENT = "MeteoRisk-Light-v2/1.0 (marine WMS manifest)"
WMS_NS = {"w": "http://www.opengis.net/wms"}

ATTRIBUTION = "MeteoHub / Agenzia ItaliaMeteo - CINECA (WW3 MEDITA, SHYFEM) - CC BY 4.0"
LICENSE = "CC BY 4.0"

# layer WMS -> metadati nostril (id stabile, gruppo, etichetta, unita')
LAYER_DEFS = [
    {
        "name": "ww3_hs-hs", "id": "ww3_hs", "layer": "meteohub:ww3_hs-hs",
        "group": "ww3", "variable": "hs", "unit": "m",
        "label": "Altezza significativa dell'onda (Hs)",
        "model": "WW3 MEDITA",
    },
    {
        "name": "ww3_t01-t01", "id": "ww3_t01", "layer": "meteohub:ww3_t01-t01",
        "group": "ww3", "variable": "t01", "unit": "s",
        "label": "Periodo medio dell'onda (T01)",
        "model": "WW3 MEDITA",
    },
    {
        "name": "SHYFEM-BOLAM-wl", "id": "shyfem_bolam_wl", "layer": "meteohub:SHYFEM-BOLAM-wl",
        "group": "shyfem", "variable": "wl", "unit": "m",
        "label": "Livello del mare - SHYFEM (BOLAM)",
        "model": "SHYFEM", "forcing": "BOLAM",
    },
    {
        "name": "SHYFEM-ECMWF-wl", "id": "shyfem_ecmwf_wl", "layer": "meteohub:SHYFEM-ECMWF-wl",
        "group": "shyfem", "variable": "wl", "unit": "m",
        "label": "Livello del mare - SHYFEM (ECMWF)",
        "model": "SHYFEM", "forcing": "ECMWF",
    },
    {
        "name": "SHYFEM-ICON-wl", "id": "shyfem_icon_wl", "layer": "meteohub:SHYFEM-ICON-wl",
        "group": "shyfem", "variable": "wl", "unit": "m",
        "label": "Livello del mare - SHYFEM (ICON-2I)",
        "model": "SHYFEM", "forcing": "ICON",
    },
]


def http_get(url, timeout=60, accept="application/json"):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", 200)
        body = resp.read()
    if status != 200:
        raise RuntimeError("HTTP %s da %s" % (status, url.split("?")[0]))
    return body


def parse_capabilities(xml_bytes):
    """Estrae per nome layer: times (lista ISO), bbox geografico (lat/lon), title."""
    root = ET.fromstring(xml_bytes)
    found = {}
    for layer in root.iter("{http://www.opengis.net/wms}Layer"):
        name = layer.findtext("w:Name", default="", namespaces=WMS_NS).strip()
        if not name:
            continue
        dims = [d for d in layer.findall("w:Dimension", WMS_NS) if (d.attrib.get("name") or "").lower() == "time"]
        if not dims:
            continue
        times = [t.strip() for t in (dims[0].text or "").split(",") if t.strip()]
        bbox = None
        bb = layer.find("w:EX_GeographicBoundingBox", WMS_NS)
        if bb is not None:
            try:
                bbox = [
                    float(bb.findtext("w:westBoundLongitude", namespaces=WMS_NS)),
                    float(bb.findtext("w:southBoundLatitude", namespaces=WMS_NS)),
                    float(bb.findtext("w:eastBoundLongitude", namespaces=WMS_NS)),
                    float(bb.findtext("w:northBoundLatitude", namespaces=WMS_NS)),
                ]
            except (TypeError, ValueError):
                bbox = None
        if bbox is None:
            bb = layer.find("w:LatLonBoundingBox", WMS_NS)
            if bb is not None:
                try:
                    bbox = [float(bb.attrib["minx"]), float(bb.attrib["miny"]),
                            float(bb.attrib["maxx"]), float(bb.attrib["maxy"])]
                except (KeyError, ValueError):
                    bbox = None
        found[name] = {
            "title": layer.findtext("w:Title", default="", namespaces=WMS_NS).strip(),
            "times": times,
            "bbox": bbox,
        }
    return found


def parse_status(obj):
    """Riduce la risposta di stato a campi essenziali (senza inventare)."""
    if not isinstance(obj, dict):
        return None
    ing = obj.get("ingestion") or {}
    out = {
        "status": ing.get("status"),
        "last_run": ing.get("lastRun"),
        "last_update": ing.get("lastUpdate"),
        "from": ing.get("from"),
        "to": ing.get("to"),
    }
    if ing.get("availableForcings"):
        out["available_forcings"] = ing.get("availableForcings")
    forc = ing.get("forcings")
    if isinstance(forc, dict):
        out["forcings"] = {
            k: {"status": (v or {}).get("status"), "last_update": (v or {}).get("lastUpdate")}
            for k, v in forc.items()
        }
    return out


def _horizon_fields(times, generated_at):
    """Metadati oggettivi dell'orizzonte pubblicato (non inventati)."""
    first = ML.parse_iso_utc(times[0])
    last = ML.parse_iso_utc(times[-1])
    gen = ML.parse_iso_utc(generated_at)
    steps = [ML.parse_iso_utc(t) for t in times]
    cadence = None
    if len(steps) > 1:
        diffs = {b - a for a, b in zip(steps, steps[1:])}
        if len(diffs) == 1:
            cadence = round(diffs.pop() / 3600.0, 2)
    return {
        "span_hours": round((last - first) / 3600.0, 1),
        "cadence_hours": cadence,
        "hours_remaining_at_generation": round(max(0.0, (last - gen) / 3600.0), 1),
        "hours_past_at_generation": round(max(0.0, (gen - first) / 3600.0), 1),
    }


def build_manifest(caps_by_layer, statuses, generated_at):
    layers = []
    for d in LAYER_DEFS:
        src = caps_by_layer.get(d["name"])
        if not src or not src.get("times"):
            raise ValueError("layer WMS %s assente o senza elenco time" % d["name"])
        times = src["times"]
        # controllo leggero: istanti ordinati e con suffisso Z
        if not all(isinstance(t, str) and t.endswith("Z") for t in times):
            raise ValueError("layer %s: formato time inatteso" % d["name"])
        if times != sorted(times) or len(set(times)) != len(times):
            raise ValueError("layer %s: elenco time non ordinato/duplicato" % d["name"])
        entry = {
            "id": d["id"],
            "name": d["name"],
            "layer": d["layer"],
            "group": d["group"],
            "model": d["model"],
            "variable": d["variable"],
            "unit": d["unit"],
            "label": d["label"],
            "forcing": d.get("forcing"),
            "times": times,
            "start": times[0],
            "end": times[-1],
            "count": len(times),
            "bbox": src.get("bbox"),
        }
        entry.update(_horizon_fields(times, generated_at))
        if d["group"] == "shyfem":
            entry["datum"] = ML.DATUM_SHYFEM
        layers.append(entry)
    return {
        "schema": ML.MAP_SCHEMA,
        "generated_at": generated_at,
        "wms_url": WMS_CACHE_URL,
        "wms_version": "1.1.1",
        "tile_size": 1024,
        "request_note": ("GetMap WMS 1.1.1 su /wms/cache: WIDTH=HEIGHT=1024, SRS=EPSG:3857, "
                         "TIME esatto obbligatorio (un TIME non in elenco -> HTTP 400)"),
        "attribution": ATTRIBUTION,
        "license": LICENSE,
        "datum_shyfem": ML.DATUM_SHYFEM,
        "datum_shyfem_note": ML.DATUM_SHYFEM_NOTE,
        "horizon_note": ML.HORIZON_NOTE,
        "note": ("Dati/tile MeteoHub non modificati; legenda e UI sono nostre. "
                 "Orizzonte limitato ai passi pubblicati dalla GetCapabilities "
                 "(WW3 96 passi = 4 giorni di calendario con ~23 h di passato; "
                 "SHYFEM 73 passi = 3 giorni; non 7) e non estendibile via WMS: "
                 "un TIME fuori elenco risponde HTTP 400. Il datum del livello mare "
                 "SHYFEM non e' dichiarato dal servizio: valore informativo, non "
                 "confrontabile con lo zero mareografico locale."),
        "layers": layers,
        "status": statuses,
        # 1.3.2.30 - G3/G4: contratto data_status + fallback (additivo).
        "fallback": _status_contract.build_fallback(False),
        "data_status": _status_contract.build_data_status(
            "marine_map_meteohub",
            source_status=("OK" if layers else "UNAVAILABLE"),
            evaluated_at=generated_at, fallback_active=False, source_slot=generated_at,
            reliability_doc=_status_contract.load_reliability()),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Manifest WMS mare MeteoHub -> marine_map.json")
    ap.add_argument("--out", default="data/latest/marine_map.json")
    ap.add_argument("--caps-url", default=CAPS_URL)
    ap.add_argument("--wms-url", default=WMS_CACHE_URL)
    ap.add_argument("--ww3-status-url", default=WW3_STATUS_URL)
    ap.add_argument("--shyfem-status-url", default=SHYFEM_STATUS_URL)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--now", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    if args.now:
        now = datetime.strptime(args.now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    generated_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    caps_url = args.caps_url + "?" + urllib.parse.urlencode(
        {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetCapabilities"})
    t0 = time.time()
    try:
        xml_bytes = http_get(caps_url, timeout=args.timeout, accept="application/xml,text/xml,*/*")
    except (urllib.error.URLError, urllib.error.HTTPError, RuntimeError, OSError) as exc:
        print("[ERRORE] GetCapabilities WMS fallita: %s" % exc, file=sys.stderr)
        return 2
    dt = time.time() - t0
    try:
        caps = parse_capabilities(xml_bytes)
        statuses = {}
        for key, url in (("ww3", args.ww3_status_url), ("shyfem", args.shyfem_status_url)):
            try:
                statuses[key] = parse_status(json.loads(http_get(url, timeout=20).decode("utf-8")))
            except Exception as exc:  # lo stato e' accessorio: non blocca il manifest
                statuses[key] = {"error": str(exc)[:120]}
        manifest = build_manifest(caps, statuses, generated_at)
        if args.wms_url != WMS_CACHE_URL:
            manifest["wms_url"] = args.wms_url
    except (ET.ParseError, ValueError) as exc:
        print("[ERRORE] manifest WMS non costruibile: %s" % exc, file=sys.stderr)
        return 2

    text = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n"
    print("[OK] capability %d B in %.2f s; %d layer:" % (len(xml_bytes), dt, len(manifest["layers"])))
    for l in manifest["layers"]:
        print("   - %-16s %-24s %3d passi  %s -> %s" % (l["id"], l["layer"], l["count"], l["start"], l["end"]))
    print("[OK] marine_map.json: %d B raw" % len(text.encode("utf-8")))
    if args.dry_run:
        print("[INFO] --dry-run: nessun file scritto")
        return 0
    d = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(d, exist_ok=True)
    tmp = args.out + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, args.out)
    print("[OK] scritto %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
