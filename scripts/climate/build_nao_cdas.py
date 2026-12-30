#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Produttore dell'indice NAO CDAS OSSERVATO (NOAA CPC) — sola stdlib.

Pubblica ``data/climate/nao_cdas.json`` con:
  * schema, generated_at, fonte NOAA CPC, licenza public domain con
    attribuzione obbligatoria, baseline 1950-2000;
  * la serie giornaliera 1950-01-01 -> ieri (UTC), senza valori inventati;
  * ``status`` onesto: ``ok`` / ``no_observation`` / ``producer_failed`` con
    ``null_reason`` esplicito (mai numeri finti).

Fonte: CPC ``norm.daily.nao.cdas.z500.19500101_current.csv``, colonne
``year,month,day,nao_index_cdas``. Metodologia (CPC nao.shtml, verificata il
2026-12-27): proiezione delle anomalie giornaliere (00Z) di geopotenziale a
500 mb sull'emisfero nord sul pattern NAO; ogni valore giornaliero e'
standardizzato con la deviazione standard dell'indice NAO mensile 1950-2000
interpolato al giorno.

REGOLA / niente artefatti:
  - righe con valore vuoto o sentinel (<= -99) vengono SALTATE, mai messe a
    null o interpolate;
  - date future (oltre ieri UTC) scartate;
  - e' la serie OSSERVATA CDAS, distinta dalla serie GEFS lead=0
    ``nao_daily`` di ``teleconnections.json``: valori leggermente diversi non
    sono un errore (prodotti diversi).

Rete: una sola GET del CSV, con cache locale opzionale (``--cache``).
Uso:
    python -m scripts.climate.build_nao_cdas --out data/climate/nao_cdas.json
    python -m scripts.climate.build_nao_cdas --out out.json --csv fixture.csv
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from quality import status_contract as _status_contract  # noqa: E402

SCHEMA_VERSION = 1
SOURCE = "NOAA Climate Prediction Center (CPC)"
SOURCE_URL = ("https://ftp.cpc.ncep.noaa.gov/cwlinks/"
              "norm.daily.nao.cdas.z500.19500101_current.csv")
VALUE_COLUMN = "nao_index_cdas"
LICENSE = ("NOAA public domain (17 USC 105 / NWS disclaimer) — "
           "attribution required")
ATTRIBUTION = ("NOAA Climate Prediction Center — NAO CDAS daily index "
               "(500 mb Z), https://www.cpc.ncep.noaa.gov/products/precip/"
               "CWlink/pna/nao.shtml")
BASELINE = "1950-2000"
UNIT = "standardized index"
UA = "MeteoRisk-Light NAO CDAS producer/1.0 (public NOAA data)"
DEFAULT_CACHE_MAX_AGE_H = 6.0
METHOD = (
    "Proiezione delle anomalie giornaliere (00Z) di geopotenziale a 500 mb "
    "sull'emisfero nord sul pattern NAO; standardizzazione con la deviazione "
    "standard dell'indice NAO mensile 1950-2000 interpolato al giorno "
    "(CPC nao.shtml).")
NOTE = (
    "Serie OSSERVATA CDAS 1950->oggi (non previsione), distinta dalla serie "
    "GEFS lead=0 nao_daily di teleconnections.json (prodotto diverso: se i "
    "valori differiscono non e' un errore). La stessa serie e' pubblicata "
    "anche come id nao_cdas_daily in teleconnections.json. NAO NON e' il "
    "NAM (il NAM a 1000 hPa e' l'AO CPC).")


class SourceError(RuntimeError):
    """Errore di rete/HTTP sulla sorgente: contiene URL e motivo esatto."""


def utc_today(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()


def parse_nao_csv(text: str, today: date | None = None):
    """Parsa il CSV CPC. Ritorna (points, meta).

    ``points`` e' una lista ``[[epochMs, value], ...]`` ordinata e senza
    duplicati. Vengono scartate: righe con dati mancanti/invalidi, righe con
    data nel futuro e righe con data successiva a ieri (UTC). Nessun valore
    viene inventato per colmare i giorni mancanti.
    """
    today = today or utc_today()
    yesterday = today - timedelta(days=1)
    reader = csv.DictReader(io.StringIO(text))
    fields = set(reader.fieldnames or [])
    if not {"year", "month", "day", VALUE_COLUMN} <= fields:
        raise SourceError("CSV NAO: header inatteso %r" % (reader.fieldnames,))
    by_ts = {}
    stats = {"rows": 0, "kept": 0, "dropped_bad": 0,
             "dropped_future": 0, "duplicates": 0}
    for row in reader:
        stats["rows"] += 1
        try:
            d = date(int(row["year"]), int(row["month"]), int(row["day"]))
            raw = (row.get(VALUE_COLUMN) or "").strip()
            if not raw:
                raise ValueError("valore vuoto")
            v = float(raw)
        except (ValueError, TypeError, KeyError):
            stats["dropped_bad"] += 1
            continue
        if d > yesterday:
            stats["dropped_future"] += 1
            continue
        if v <= -99.0:  # sentinel CPC (-99.9 / -999.9)
            stats["dropped_bad"] += 1
            continue
        ts = int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)
        if ts in by_ts:
            stats["duplicates"] += 1
        by_ts[ts] = v
        stats["kept"] += 1
    points = [[ts, by_ts[ts]] for ts in sorted(by_ts)]
    meta = {
        "last_observation_date": (
            datetime.fromtimestamp(points[-1][0] / 1000, timezone.utc).date().isoformat()
            if points else None),
        "today_utc": today.isoformat(),
        "cutoff_yesterday_utc": yesterday.isoformat(),
        "stats": stats,
    }
    return points, meta


def build_payload(points, meta, generated_at, status="ok",
                  null_reason=None, reason=None) -> dict:
    out = {
        "schema_version": SCHEMA_VERSION,
        "kind": "nao_cdas_observed",
        "generated_at": generated_at,
        "status": status,
        "null_reason": null_reason,
        "reason": reason,
        "source": SOURCE,
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "baseline": BASELINE,
        "unit": UNIT,
        "label": "North Atlantic Oscillation — indice OSSERVATO CDAS a 500 mb",
        "display_name": "NAO osservato (CDAS, 500 mb)",
        "method": METHOD,
        "note": NOTE,
        "is_forecast": False,
        "series": points,
        "last_observation_date": meta.get("last_observation_date"),
        "cutoff_yesterday_utc": meta.get("cutoff_yesterday_utc"),
        "parse_stats": meta.get("stats", {}),
    }
    _st = {"ok": "OK", "no_observation": "DEGRADED", "producer_failed": "UNAVAILABLE"}.get(status, str(status or "UNKNOWN").upper())
    # 1.3.2.30 - G3/G4: contratto data_status + fallback (additivo).
    out["fallback"] = _status_contract.build_fallback(False)
    out["data_status"] = _status_contract.build_data_status(
        "climate_teleconnections", source_status=_st, evaluated_at=generated_at,
        fallback_active=False, source_slot=generated_at,
        reliability_doc=_status_contract.load_reliability())
    return out


def fetch_csv(url: str, timeout: float, cache_path: str | None = None,
              max_age_h: float = DEFAULT_CACHE_MAX_AGE_H) -> tuple[str, bool]:
    """Scarica il CSV; se ``cache_path`` e' fresco lo riusa. Ritorna (testo, from_cache)."""
    if cache_path and os.path.isfile(cache_path):
        age_h = (time.time() - os.path.getmtime(cache_path)) / 3600.0
        if age_h <= max_age_h:
            with open(cache_path, "r", encoding="utf-8") as fh:
                return fh.read(), True
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        raise SourceError("HTTP %s su %s" % (exc.code, url)) from exc
    except urllib.error.URLError as exc:
        raise SourceError("URL error su %s: %s" % (url, exc.reason)) from exc
    text = raw.decode("utf-8", errors="replace")
    if cache_path:
        tmp = cache_path + ".tmp"
        os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, cache_path)
    return text, False


def write_json(path: str, payload: dict) -> int:
    data = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return len(data)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="data/climate/nao_cdas.json")
    ap.add_argument("--url", default=SOURCE_URL)
    ap.add_argument("--csv", help="file CSV locale (test/offline)")
    ap.add_argument("--cache", help="cache locale del CSV grezzo (default: disabilitata)")
    ap.add_argument("--cache-max-age-hours", type=float, default=DEFAULT_CACHE_MAX_AGE_H)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--today", help="YYYY-MM-DD (test): default oggi UTC")
    args = ap.parse_args(argv)

    now = (datetime.fromisoformat(args.today + "T00:00:00+00:00")
           if args.today else datetime.now(timezone.utc))
    generated_at = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    today = utc_today(now)

    try:
        if args.csv:
            with open(args.csv, "r", encoding="utf-8-sig") as fh:
                text = fh.read()
            from_cache = True
        else:
            text, from_cache = fetch_csv(args.url, args.timeout, args.cache,
                                         args.cache_max_age_hours)
        points, meta = parse_nao_csv(text, today)
        if not points:
            payload = build_payload(
                [], meta, generated_at, status="no_observation",
                null_reason="nao_cdas_csv_no_valid_row_up_to_yesterday",
                reason="Il CSV non contiene righe valide fino a ieri (UTC).")
        else:
            payload = build_payload(points, meta, generated_at)
    except (SourceError, OSError, ValueError) as exc:
        payload = build_payload(
            [], {"last_observation_date": None,
                 "cutoff_yesterday_utc": (today - timedelta(days=1)).isoformat(),
                 "stats": {}},
            generated_at, status="producer_failed",
            null_reason="cpc_cdas_nao_unavailable",
            reason=("CSV NAO CDAS non scaricabile o non parsabile: %s. "
                    "Nessun valore inventato.") % exc)
        print("ATTENZIONE: %s" % exc, file=sys.stderr)

    payload["csv_cache_used"] = bool(locals().get("from_cache", False))
    nbytes = write_json(args.out, payload)
    print("scritto %s — %d byte, %d punti, status=%s, ultimo=%s" %
          (args.out, nbytes, len(payload["series"]), payload["status"],
           payload["last_observation_date"]))
    return 0 if payload["status"] in ("ok", "no_observation") else 2


if __name__ == "__main__":
    raise SystemExit(main())
