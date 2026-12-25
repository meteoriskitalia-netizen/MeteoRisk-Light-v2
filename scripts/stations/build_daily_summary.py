#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Riepilogo giornaliero LEGGERO delle centraline per la vista Simple.

Perche' esiste
--------------
`data/stations/daily_series.json` (schema stations-daily-series/2) e' il blob
vivo sul branch orphan `stations-daily`: contiene la serie completa, i bucket
orari, i delta e i punti (~16 MB raw, ~4,4 MB compressi). La Simple usa SOLO
la finestra `day` di tmax/tmin (campi `temp_max_day_c`, `temp_min_day_c`,
`temp_max_day_hour`, `temp_min_day_hour`, `temp_day_coverage_frac`,
`temp_day_partial`) e non deve scaricare 16 MB per mostrarli.

Questo modulo deriva dal blob completo un file piccolo e ADDITIVO pubblicato
su `main` (data/stations/daily_summary.json), cosi' arriva su Pages insieme a
`data/stations/latest.json` e `data/stations/index.json` senza cambiare il
contratto del branch.

Schema `stations-daily-summary/1`
---------------------------------
{
  "schema": "stations-daily-summary/1",
  "generated_at": "...",              # copiato dal blob completo
  "day": "YYYY-MM-DD",                # giorno locale Europe/Rome del blob
  "timezone": "Europe/Rome",
  "source_schema": "stations-daily-series/2",
  "fields": ["temp_max_day_c", "temp_min_day_c", "temp_max_day_hour",
             "temp_min_day_hour", "temp_day_coverage_frac", "temp_day_partial"],
  "partial_encoding": "1 = parziale, 0 = completo, null = non dichiarato",
  "count": N,                         # numero di stazioni nella mappa
  "stations": {
    "<id>": [temp_max_day_c, temp_min_day_c, temp_max_day_hour,
             temp_min_day_hour, temp_day_coverage_frac, temp_day_partial]
  }
}

Regole di onesta':
  * nessun campo derivato o inventato: si copiano i sei campi del blob;
  * una stazione entra nella mappa solo se ha almeno uno tra
    temp_max_day_c / temp_min_day_c numerico (gli altri restano null);
  * `temp_day_partial` booleano diventa 1/0 (null se assente);
  * input assente/illeggibile -> nessun file scritto, exit 0 con avviso
    (il file valido precedente non viene sovrascritto);
  * se il blob e' valido ma nessuna stazione ha valori del giorno, si scrive
    comunque il documento con `stations: {}` (a inizio giornata e' corretto:
    il vecchio giorno non deve restare nel riepilogo).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile

SCHEMA = "stations-daily-summary/1"
SOURCE_SCHEMAS = ("stations-daily-series/2", "stations-daily-series/1")
FIELDS = (
    "temp_max_day_c",
    "temp_min_day_c",
    "temp_max_day_hour",
    "temp_min_day_hour",
    "temp_day_coverage_frac",
    "temp_day_partial",
)
DEFAULT_IN = os.path.join("data", "stations", "daily_series.json")
DEFAULT_OUT = os.path.join("data", "stations", "daily_summary.json")


def _num_or_none(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def _hour_or_none(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 0 <= value <= 23 else None
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and 0 <= value <= 23 else None
    if isinstance(value, str):
        s = value.strip()
        return s if s else None
    return None


def _partial_code(value):
    if value is True:
        return 1
    if value is False:
        return 0
    return None


def _finite_float(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            f = float(value)
        except (OverflowError, ValueError):
            return None
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return value
    return None


def build_summary(daily_series):
    """Trasforma il documento daily_series nel riepilogo compatto.

    Solleva ValueError se lo schema non e' riconosciuto o `stations` non e'
    una mappa: meglio nessun file che un riepilogo costruito su un formato
    sconosciuto.
    """
    if not isinstance(daily_series, dict):
        raise ValueError("daily_series non e' un oggetto JSON")
    schema = daily_series.get("schema")
    if schema not in SOURCE_SCHEMAS:
        raise ValueError("schema daily_series non riconosciuto: %r" % (schema,))
    stations_in = daily_series.get("stations")
    if not isinstance(stations_in, dict):
        raise ValueError("daily_series senza mappa `stations`")
    out_stations = {}
    for sid, rec in stations_in.items():
        if not isinstance(sid, str) or not sid or not isinstance(rec, dict):
            continue
        tmax = _finite_float(rec.get("temp_max_day_c"))
        tmin = _finite_float(rec.get("temp_min_day_c"))
        if tmax is None and tmin is None:
            continue
        row = [
            tmax,
            tmin,
            _hour_or_none(rec.get("temp_max_day_hour")),
            _hour_or_none(rec.get("temp_min_day_hour")),
            _finite_float(rec.get("temp_day_coverage_frac")),
            _partial_code(rec.get("temp_day_partial")),
        ]
        out_stations[sid] = row
    return {
        "schema": SCHEMA,
        "generated_at": daily_series.get("generated_at"),
        "day": daily_series.get("day"),
        "timezone": daily_series.get("timezone") or "Europe/Rome",
        "source_schema": schema,
        "fields": list(FIELDS),
        "partial_encoding": "1 = parziale, 0 = completo, null = non dichiarato",
        "count": len(out_stations),
        "stations": out_stations,
    }


def write_atomic(path, text):
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    fd, tmp = tempfile.mkstemp(prefix=".daily_summary-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description="Riepilogo giornaliero leggero delle centraline (Simple)")
    ap.add_argument("--daily-series", default=DEFAULT_IN)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--json-report", action="store_true")
    args = ap.parse_args(argv)

    if not os.path.exists(args.daily_series):
        msg = "daily_series assente: %s (nessun file scritto)" % args.daily_series
        print("[daily_summary] ATTENZIONE: " + msg, file=sys.stderr)
        if args.json_report:
            print(json.dumps({"ok": False, "skipped": True, "reason": msg}))
        return 0
    try:
        with io.open(args.daily_series, "r", encoding="utf-8") as fh:
            daily = json.load(fh)
        payload = build_summary(daily)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        print("[daily_summary] ERRORE: %s (nessun file scritto)" % exc, file=sys.stderr)
        if args.json_report:
            print(json.dumps({"ok": False, "error": str(exc)}))
        return 2
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    raw_bytes = len(text.encode("utf-8"))
    write_atomic(args.out, text)
    print("[daily_summary] scritto %s: %d stazioni, day=%s, %d byte"
          % (args.out, payload["count"], payload["day"], raw_bytes))
    if args.json_report:
        print(json.dumps({"ok": True, "out": args.out, "count": payload["count"],
                          "day": payload["day"], "raw_bytes": raw_bytes}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
