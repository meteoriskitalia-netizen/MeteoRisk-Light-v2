# -*- coding: utf-8 -*-
"""Scarica le previsioni marine Open-Meteo per i 64 punti offshore italiani e
scrive `data/latest/marine.json` + `data/latest/marine_summary.json`.

UNA sola chiamata batch (64 coordinate, 11 variabili, 7 giorni, orario,
`cell_selection=sea`, `timezone=Europe/Rome` + `timeformat=unixtime`: l'asse
temporale arriva in epoch UTC e viene salvato in ISO UTC; la UI lo mostra in
Europe/Rome). Licenza dati: CC BY 4.0 (attribuzione obbligatoria salvata nel
JSON), piano free non commerciale.

Validazione (gate): HTTP 200; numero risposte == numero punti; asse temporale
comune; ogni variabile presente con >= 95% di ore non nulle; griglia del
modello presente e offset <= 15 km. Se un controllo fallisce lo script esce 2
SENZA scrivere: l'ultimo dataset valido su main resta in piedi (nessun valore
terra o troncato spacciato per mare).

Solo stdlib (urllib): nessuna dipendenza da installare nel workflow.
Uso:
  python scripts/marine/fetch_marine.py --out data/latest/marine.json \
      --summary-out data/latest/marine_summary.json
"""
import argparse
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import marine_lib as ML  # noqa: E402
from points import POINTS, ZONES  # noqa: E402

API_URL = "https://marine-api.open-meteo.com/v1/marine"
MAX_OFFSET_KM = 15.0
MIN_NON_NULL_FRACTION = 0.95
USER_AGENT = "MeteoRisk-Light-v2/1.0 (marine data pipeline; Open-Meteo CC BY 4.0)"


def http_get_json(url, timeout=90):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", 200)
        body = resp.read()
    if status != 200:
        raise RuntimeError("HTTP %s da %s" % (status, url[:120]))
    return json.loads(body.decode("utf-8"))


def build_url(api_url, points, days=7):
    params = {
        "latitude": ",".join("%.4f" % p["lat"] for p in points),
        "longitude": ",".join("%.4f" % p["lon"] for p in points),
        "hourly": ",".join(ML.API_VARS),
        "forecast_days": str(days),
        "timezone": ML.TIMEZONE,
        "timeformat": "unixtime",
        "cell_selection": "sea",
    }
    return api_url + "?" + urllib.parse.urlencode(params)


def validate_payload(payload, points, min_fraction=MIN_NON_NULL_FRACTION,
                     max_offset_km=MAX_OFFSET_KM):
    """Ritorna (ok, errori, statistiche). Non solleva: raccoglie tutti i problemi."""
    errors = []
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        return False, ["risposta non lista: %s" % type(payload).__name__], {}
    if len(payload) != len(points):
        return False, ["attesi %d punti, ricevute %d risposte" % (len(points), len(payload))], {}
    first_times = None
    per_var = {v[0]: 0 for v in ML.VARIABLES}
    total_hours = 0
    for meta, resp in zip(points, payload):
        if not isinstance(resp, dict):
            errors.append("%s: risposta non oggetto" % meta["name"])
            continue
        hourly = resp.get("hourly") or {}
        times = hourly.get("time")
        if not isinstance(times, list) or not times:
            errors.append("%s: hourly.time mancante" % meta["name"])
            continue
        if first_times is None:
            first_times = times
            total_hours = len(times)
            if total_hours < 24 * 5:
                errors.append("orizzonte troppo corto: %d ore" % total_hours)
        elif times != first_times:
            errors.append("%s: asse temporale diverso dal primo punto" % meta["name"])
        gl, go = resp.get("latitude"), resp.get("longitude")
        if gl is None or go is None:
            errors.append("%s: griglia modello mancante" % meta["name"])
        else:
            off = ML.haversine_km(meta["lat"], meta["lon"], float(gl), float(go))
            if off > max_offset_km:
                errors.append("%s: cella a %.1f km (max %.1f km)" % (meta["name"], off, max_offset_km))
        for api_key in ML.API_VARS:
            vals = hourly.get(api_key)
            if not isinstance(vals, list) or len(vals) != len(times):
                errors.append("%s: %s assente o lunghezza errata" % (meta["name"], api_key))
                continue
            nn = sum(1 for v in vals if v is not None)
            per_var[api_key] += nn
            if nn < min_fraction * len(times):
                errors.append("%s: %s non nulli %d/%d (<%.0f%%)"
                              % (meta["name"], api_key, nn, len(times), min_fraction * 100))
    expected = len(points) * total_hours if total_hours else 0
    stats = {"hours": total_hours, "expected_values_per_var": expected,
             "non_null": per_var}
    return (len(errors) == 0), errors, stats


def write_json_atomic(path, obj, compact=True):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    if compact:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(obj, ensure_ascii=False, indent=1)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    os.replace(tmp, path)
    return len((text + "\n").encode("utf-8"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Fetch Open-Meteo Marine -> marine.json + marine_summary.json")
    ap.add_argument("--out", default="data/latest/marine.json")
    ap.add_argument("--summary-out", default="data/latest/marine_summary.json")
    ap.add_argument("--api-url", default=API_URL)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--timeout", type=int, default=90)
    ap.add_argument("--now", default=None, help="ISO UTC per test deterministici (default: adesso)")
    ap.add_argument("--dry-run", action="store_true", help="valida e stampa, non scrive file")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    if args.now:
        now = datetime.strptime(args.now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    generated_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    url = build_url(args.api_url, POINTS, args.days)
    t0 = time.time()
    try:
        payload = http_get_json(url, timeout=args.timeout)
    except (urllib.error.URLError, urllib.error.HTTPError, RuntimeError, ValueError, OSError) as exc:
        print("[ERRORE] fetch Open-Meteo Marine fallito: %s" % exc, file=sys.stderr)
        return 2
    dt = time.time() - t0

    ok, errors, stats = validate_payload(payload, POINTS)
    if not ok:
        print("[ERRORE] validazione fallita (%d problemi): nessun file scritto" % len(errors), file=sys.stderr)
        for e in errors[:20]:
            print("  - %s" % e, file=sys.stderr)
        return 2

    try:
        marine = ML.build_marine(payload, generated_at, POINTS, ZONES)
        summary = ML.build_summary(marine, int(now.timestamp()))
    except ValueError as exc:
        print("[ERRORE] costruzione dataset fallita: %s" % exc, file=sys.stderr)
        return 2

    raw_marine = json.dumps(marine, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    raw_summary = json.dumps(summary, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    gz_marine = len(gzip.compress(raw_marine, 9))
    gz_summary = len(gzip.compress(raw_summary, 9))

    counts = summary["counts"]
    mx_pt = max((p for p in marine["points"] if any(v is not None for v in p["hs"])),
                key=lambda p: max(v for v in p["hs"] if v is not None))
    mx_val = max(v for v in mx_pt["hs"] if v is not None)
    mx_idx = mx_pt["hs"].index(mx_val)
    start_epoch = ML.parse_iso_utc(marine["time_start"])

    print("[OK] Open-Meteo Marine: %d punti, %d ore (%s -> %s), %.2f s, risposta batch %d B"
          % (len(marine["points"]), marine["hours"], marine["time_start"], marine["time_end"], dt,
             len(json.dumps(payload))))
    print("[OK] valori non nulli per variabile: %s (attesi %d)"
          % ({k: v for k, v in stats["non_null"].items()}, stats["expected_values_per_var"]))
    print("[OK] max Hs 7 gg: %.2f m a %s alle %s; episodi: %d (mareggiata %d, forte %d, estremo %d, in corso %d)"
          % (mx_val, mx_pt["name"], ML.iso_utc(start_epoch + mx_idx * 3600),
             counts["total"], counts["mareggiata"], counts["forte"], counts["estremo"], counts["in_corso"]))
    print("[OK] marine.json: %d B raw / %d B gzip-9; marine_summary.json: %d B raw / %d B gzip-9"
          % (len(raw_marine), gz_marine, len(raw_summary), gz_summary))

    if args.dry_run:
        print("[INFO] --dry-run: nessun file scritto")
        return 0

    n1 = write_json_atomic(args.out, marine)
    n2 = write_json_atomic(args.summary_out, summary)
    print("[OK] scritti %s (%d B) e %s (%d B)" % (args.out, n1, args.summary_out, n2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
