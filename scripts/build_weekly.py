#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tendenza a 7 giorni per le 107 province — generata DALLO STESSO DATASET.

1.3.1.19 — UNIFICAZIONE 3 GIORNI <-> 7 GIORNI (audit 17/12, D2/D5)
------------------------------------------------------------------
Il file precedente ri-scaricava Open-Meteo sulle coordinate dei 107 capoluoghi
(best_match, daily): punto e fonte DIVERSI dalla scheda Provincia (worst-point
convettivo del dataset, dato orario best_match+ecmwf_ifs). Misurato sul live
del 2026-12-18: Tmax giorno 0 uguale in 53/107 province (RM 16.6 vs 15.9).

Questo modulo NON fa richieste di rete: legge il dataset GIA' pubblicato in
`data/latest` e produce `weekly.json` con
  - STESSO PUNTO: `provinces[].selected_point.id` (worst-point convettivo
    best_match, lo stesso punto di `hourly_extended.json` e della scheda
    Provincia);
  - STESSO MODELLO: `best_match`;
  - STESSA METRICA della scheda Provincia 3 giorni (`tdsBuildDay`): finestra
    di 24 h sulle serie ORARIE del punto selezionato:
      tmax = max(temperature_2m)          tmin = min(temperature_2m)
      prcp = sum(precipitation)           pprob = max(precipitation_probability)
      wind = max(windspeed_10m)           gust = max(windgusts_10m)
      code = moda oraria di weathercode (stessa regola di provinces.days[].weathercode)
  - 7 GIORNI: ore 0..71 da `meteorisk-points.json` (models.best_match.hourly
    del punto selezionato) + ore 72..167 da `hourly_extended.json` (best_match,
    stesso point_id, 5 campi t/p/pp/w/c).

CAMPI E LIMITI DICHIARATI (nessun valore inventato)
--------------------------------------------------
  - `gust` e' disponibile solo per i giorni 1-3 (ore 0..71): l'estensione
    oraria a 5 campi non contiene windgusts_10m -> il campo e' OMESSO per i
    giorni 4-7 (non 0).
  - `et0` non e' nel dataset a punti (DAILY_PARAMS Open-Meteo: 6 campi, senza
    evapotraspirazione) -> campo assente, dichiarato in `unavailable_fields`.
  - Un valore nullo della fonte viene omesso dal record di quel giorno.
  - `days[0]` = `metadata.day0`; `run_key` = `metadata.run_info.run_key`;
    `generated_at` = `metadata.generated_at` (stessa generazione del dataset).

SCHEMA `meteorisk.weekly/1` (compatibile col client e con /simple/):
  version, generated_at, days (7 ISO), source ("best_match"), provider,
  attribution, timezone, forecast_days (7), count (107), fields, province_fields,
  point_rule, run_key, point_ids {sigla: id}, unavailable_fields, provinces
  [[sigla, [7 record]], ...].

USO (workflow `update-weather-data.yml`, step dopo il publish):
  python scripts/build_weekly.py
Se il dataset pubblicato manca o non e' coerente (giorno 0, point_id, ore),
il file NON viene toccato e il processo esce 2 (il workflow ha
`continue-on-error: true`).
"""

import argparse
import datetime as _dt
import gzip
import json
import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import common  # noqa: E402

VERSION = "meteorisk.weekly/1"
FORECAST_DAYS = 7
SOURCE_MODEL = "best_match"
PROVIDER = "Open-Meteo"
ATTRIBUTION = ("Meteorological source data: Open-Meteo.com / Data license: "
               "CC BY 4.0 / Processed and aggregated by MeteoRisk Light.")
POINT_RULE = ("selected_point.id di meteorisk-provinces.json (punto piu' "
              "convettivo, worst-point best_match): stesso punto e stessa "
              "metrica oraria della scheda Provincia 3 giorni")
GZIP_BUDGET_BYTES = 120 * 1024

# (chiave compatta, fonte, decimali). Le chiavi non collidono con i 51 campi
# orari di meteorisk-points.json (guardia verificata dai test).
FIELD_META = {
    "tmax": ("Temperatura massima", "C", 1),
    "tmin": ("Temperatura minima", "C", 1),
    "prcp": ("Precipitazione cumulata", "mm", 2),
    "pprob": ("Probabilita' massima di precipitazione", "%", 0),
    "wind": ("Vento massimo a 10 m", "km/h", 1),
    "gust": ("Raffica massima a 10 m", "km/h", 1),
    "code": ("Codice meteo WMO (moda oraria)", "wmo", 0),
}
FIELD_ORDER = ("tmax", "tmin", "prcp", "pprob", "wind", "gust", "code")
UNAVAILABLE_FIELDS = {
    "et0": "non presente nel dataset a punti (DAILY_PARAMS Open-Meteo: 6 campi, senza evapotraspirazione)",
    "gust": "giorni 4-7: non presente nell'estensione oraria a 5 campi (t,p,pp,w,c)",
}

# Guardia esplicita: nessuna chiave del dataset orario puo' comparire qui.
FORBIDDEN_KEYS = frozenset(common.HOURLY_FIELDS) | frozenset(
    ("hourly", "models", "points", "provinceIdx", "coordIdx"))

# hourly_extended.json: campi [t,p,pp,w,c] (vedi common.EXTENDED_FIELD_KEYS)
EXT_INDEX = {"temperature_2m": 0, "precipitation": 1,
             "precipitation_probability": 2, "windspeed_10m": 3,
             "weathercode": 4}
EXT_HOURS = 96
BASE_HOURS = 72


class WeeklyError(RuntimeError):
    """Errore previsto (dataset incoerente/mancante): il file non va scritto."""


def _finite(value):
    if value is None or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return False
    return True


def _num(value, decimals):
    """Numero arrotondato o None. I booleani NON sono numeri validi."""
    if not _finite(value):
        return None
    if decimals == 0:
        return int(round(value))
    out = round(float(value), decimals)
    if out == int(out):
        return int(out)
    return out


def _window(vals):
    return vals[:24] if vals is not None else None


def _window_max(arr, start, end):
    vals = [v for v in (arr[start:end] if isinstance(arr, list) else []) if _finite(v)]
    return max(vals) if vals else None


def _window_min(arr, start, end):
    vals = [v for v in (arr[start:end] if isinstance(arr, list) else []) if _finite(v)]
    return min(vals) if vals else None


def _window_sum(arr, start, end):
    vals = [v for v in (arr[start:end] if isinstance(arr, list) else []) if _finite(v)]
    return sum(vals) if vals else None


def _window_mode_int(arr, start, end):
    """Moda (primo massimo in ordine di apparizione) come common.collapse_day."""
    vals = [v for v in (arr[start:end] if isinstance(arr, list) else []) if _finite(v)]
    if not vals:
        return None
    freq = {}
    for v in vals:
        freq[v] = freq.get(v, 0) + 1
    best = None
    best_count = 0
    for k, v in freq.items():
        if v > best_count:
            best_count = v
            best = k
    try:
        return int(best)
    except (TypeError, ValueError):
        return None


def _iso_days(day0, count=FORECAST_DAYS):
    try:
        d0 = _dt.date.fromisoformat(str(day0))
    except (TypeError, ValueError):
        raise WeeklyError("day0 non valido: %r" % (day0,))
    return [(d0 + _dt.timedelta(days=i)).isoformat() for i in range(count)]


def _point_series(mod, ext_entry, sigla, pid, day0):
    """Serie orarie 168 h del punto selezionato (best_match) per giorno 0..6.

    Ore 0..71: meteorisk-points.json. Ore 72..167: hourly_extended.json
    (stesso point_id, stesso modello). Solleva WeeklyError se non coerenti."""
    hourly = (mod or {}).get("hourly") or {}
    if not isinstance(ext_entry, dict) or not isinstance(ext_entry.get("h"), list):
        raise WeeklyError("%s: hourly_extended assente per il punto %s" % (sigla, pid))
    if ext_entry.get("point_id") != pid:
        raise WeeklyError("%s: hourly_extended point_id %r != selected_point %r"
                          % (sigla, ext_entry.get("point_id"), pid))
    if ext_entry.get("model") != SOURCE_MODEL:
        raise WeeklyError("%s: hourly_extended modello %r != %s"
                          % (sigla, ext_entry.get("model"), SOURCE_MODEL))
    rows = ext_entry["h"]
    if len(rows) != EXT_HOURS:
        raise WeeklyError("%s: hourly_extended %d ore (attese %d)"
                          % (sigla, len(rows), EXT_HOURS))
    series = {}
    for field, idx in EXT_INDEX.items():
        base = hourly.get(field)
        if not isinstance(base, list) or len(base) < BASE_HOURS:
            raise WeeklyError("%s: campo orario %s assente/short nel punto %s"
                              % (sigla, field, pid))
        vals = list(base[:BASE_HOURS])
        for r in rows:
            if not isinstance(r, list) or len(r) != len(EXT_INDEX):
                raise WeeklyError("%s: riga hourly_extended non valida" % sigla)
            vals.append(r[idx])
        series[field] = vals
    # windgusts_10m: disponibile solo nelle prime 72 h (non nell'estensione).
    gust = hourly.get("windgusts_10m")
    series["windgusts_10m"] = list(gust[:BASE_HOURS]) if isinstance(gust, list) else []
    return series


def build_payload(provinces_doc, points_doc, ext_doc, metadata, generated_at=None):
    """Costruisce il documento weekly dal dataset pubblicato (nessuna rete)."""
    if not isinstance(provinces_doc, dict) or not isinstance(provinces_doc.get("provinces"), list):
        raise WeeklyError("meteorisk-provinces.json senza provinces")
    if not isinstance(points_doc, dict) or not isinstance(points_doc.get("points"), list):
        raise WeeklyError("meteorisk-points.json senza points")
    if not isinstance(ext_doc, dict) or not isinstance(ext_doc.get("provinces"), dict):
        raise WeeklyError("hourly_extended.json senza provinces")
    metadata = metadata or {}
    day0 = metadata.get("day0") or ext_doc.get("day0")
    days = _iso_days(day0)
    if ext_doc.get("day0") and str(ext_doc.get("day0")) != str(day0):
        raise WeeklyError("hourly_extended.day0 %r != metadata.day0 %r"
                          % (ext_doc.get("day0"), day0))
    ext_hours = ext_doc.get("hours")
    if not isinstance(ext_hours, list) or len(ext_hours) != EXT_HOURS:
        raise WeeklyError("hourly_extended.hours assente/non 96")
    want_first = days[3] + "T00:00"
    if str(ext_hours[0])[:16] != want_first:
        raise WeeklyError("hourly_extended.hours[0] %r != %s (estensione non allineata al giorno 0)"
                          % (ext_hours[0], want_first))

    by_id = {}
    for p in points_doc["points"]:
        if isinstance(p, dict) and p.get("id") is not None:
            by_id[p["id"]] = p
    ext_provs = ext_doc["provinces"]

    provinces_out = []
    point_ids = {}
    coverage = {key: 0 for key in FIELD_ORDER}
    seen = set()
    for prov in provinces_doc["provinces"]:
        if not isinstance(prov, dict) or not prov.get("sigla"):
            raise WeeklyError("provincia senza sigla")
        sigla = str(prov["sigla"])
        if sigla in seen:
            raise WeeklyError("sigla duplicata: %s" % sigla)
        seen.add(sigla)
        sel = prov.get("selected_point") or {}
        pid = sel.get("id")
        if pid is None:
            raise WeeklyError("%s: selected_point.id assente" % sigla)
        point = by_id.get(pid)
        if point is None:
            raise WeeklyError("%s: punto %r non presente in meteorisk-points.json" % (sigla, pid))
        mod = ((point.get("models") or {}).get(SOURCE_MODEL)) or None
        if not isinstance(mod, dict) or not isinstance(mod.get("hourly"), dict):
            raise WeeklyError("%s: models.%s assente sul punto %s" % (sigla, SOURCE_MODEL, pid))
        ext_list = ((ext_provs.get(sigla) or {}).get("points")) or []
        ext_entry = None
        for e in ext_list:
            if isinstance(e, dict) and e.get("model") == SOURCE_MODEL:
                ext_entry = e
                break
        series = _point_series(mod, ext_entry, sigla, pid, day0)
        records = []
        for d in range(FORECAST_DAYS):
            start, end = d * 24, d * 24 + 24
            rec = {}
            tx = _num(_window_max(series["temperature_2m"], start, end), 1)
            tn = _num(_window_min(series["temperature_2m"], start, end), 1)
            pr = _num(_window_sum(series["precipitation"], start, end), 2)
            pp = _num(_window_max(series["precipitation_probability"], start, end), 0)
            wi = _num(_window_max(series["windspeed_10m"], start, end), 1)
            co = _window_mode_int(series["weathercode"], start, end)
            if tx is not None:
                rec["tmax"] = tx
            if tn is not None:
                rec["tmin"] = tn
            if pr is not None:
                rec["prcp"] = pr
            if pp is not None:
                rec["pprob"] = pp
            if wi is not None:
                rec["wind"] = wi
            if d < 3:
                gu = _num(_window_max(series["windgusts_10m"], start, end), 1)
                if gu is not None:
                    rec["gust"] = gu
            if co is not None:
                rec["code"] = co
            for key in rec:
                coverage[key] += 1
            records.append(rec)
        provinces_out.append([sigla, records])
        point_ids[sigla] = int(pid)

    if not provinces_out:
        raise WeeklyError("nessuna provincia utile")
    present_fields = [key for key in FIELD_ORDER if coverage[key] > 0]
    fields = {}
    for key in present_fields:
        label, unit, decimals = FIELD_META[key]
        fields[key] = {"label": label, "unit": unit, "decimals": decimals}
    run_info = metadata.get("run_info") or {}
    run_key = run_info.get("run_key")
    payload = {
        "version": VERSION,
        "generated_at": generated_at or metadata.get("generated_at") or ext_doc.get("generated_at") or _now_utc(),
        "days": days,
        "source": SOURCE_MODEL,
        "point_rule": POINT_RULE,
        "provider": PROVIDER,
        "attribution": ATTRIBUTION,
        "timezone": common.TIMEZONE,
        "forecast_days": FORECAST_DAYS,
        "count": len(provinces_out),
        "fields": fields,
        "unavailable_fields": dict(UNAVAILABLE_FIELDS),
        "province_fields": ["sigla", "days"],
        "provinces": provinces_out,
    }
    if run_key is not None:
        payload["run_key"] = str(run_key)
    payload["point_ids"] = point_ids
    return payload


def _now_utc():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def serialize(payload):
    """JSON compatto + newline finale, UTF-8 senza BOM, solo LF."""
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n"
    return text.encode("utf-8")


def gzip_size(data):
    return len(gzip.compress(data, 9))


def _all_keys(obj, acc):
    if isinstance(obj, dict):
        for key, value in obj.items():
            acc.add(key)
            _all_keys(value, acc)
    elif isinstance(obj, list):
        for item in obj:
            _all_keys(item, acc)
    return acc


def validate_payload(payload, data=None, max_gzip_bytes=GZIP_BUDGET_BYTES,
                     expected_provinces=None):
    """Contratto del file: schema, 7 giorni, campi, budget, nessun campo orario."""
    if payload.get("version") != VERSION:
        raise WeeklyError("version inattesa: %r" % (payload.get("version"),))
    if payload.get("source") != SOURCE_MODEL:
        raise WeeklyError("source inattesa: %r (atteso %s)" % (payload.get("source"), SOURCE_MODEL))
    days = payload.get("days")
    if not isinstance(days, list) or len(days) != FORECAST_DAYS:
        raise WeeklyError("days deve avere %d date" % FORECAST_DAYS)
    for day in days:
        try:
            _dt.date.fromisoformat(str(day))
        except ValueError:
            raise WeeklyError("data non ISO in days: %r" % (day,))
    provinces = payload.get("provinces")
    if not isinstance(provinces, list) or not provinces:
        raise WeeklyError("provinces vuoto")
    if expected_provinces is not None and len(provinces) != expected_provinces:
        raise WeeklyError("%d province invece di %d" % (len(provinces), expected_provinces))
    if payload.get("count") != len(provinces):
        raise WeeklyError("count %r != province %d" % (payload.get("count"), len(provinces)))
    if not payload.get("point_rule"):
        raise WeeklyError("point_rule assente")
    pids = payload.get("point_ids")
    if not isinstance(pids, dict):
        raise WeeklyError("point_ids assente")
    declared = set((payload.get("fields") or {}).keys())
    used = set()
    seen = set()
    for item in provinces:
        if not isinstance(item, list) or len(item) != 2:
            raise WeeklyError("provincia non compatta [sigla, days]: %r" % (item,))
        sigla, records = item
        if not isinstance(sigla, str) or not sigla:
            raise WeeklyError("sigla non valida: %r" % (sigla,))
        if sigla in seen:
            raise WeeklyError("sigla duplicata: %s" % sigla)
        seen.add(sigla)
        if not isinstance(pids.get(sigla), int):
            raise WeeklyError("%s: point_ids senza id intero" % sigla)
        if not isinstance(records, list) or len(records) != FORECAST_DAYS:
            raise WeeklyError("%s: %r record (attesi %d)"
                              % (sigla, len(records) if isinstance(records, list) else records,
                                 FORECAST_DAYS))
        for rec in records:
            if not isinstance(rec, dict):
                raise WeeklyError("%s: record non oggetto" % sigla)
            for key, value in rec.items():
                if key in FORBIDDEN_KEYS:
                    raise WeeklyError("%s: campo del dataset orario %r" % (sigla, key))
                if value is None:
                    raise WeeklyError("%s: campo %s nullo (va omesso)" % (sigla, key))
                used.add(key)
    if set(pids.keys()) != seen:
        raise WeeklyError("point_ids non allineato alle province")
    extra = used - declared
    if extra:
        raise WeeklyError("campi usati ma non dichiarati: %s" % sorted(extra))
    missing = declared - used
    if missing:
        raise WeeklyError("campi dichiarati senza valori: %s" % sorted(missing))
    if data is None:
        data = serialize(payload)
    if b"\r" in data:
        raise WeeklyError("il file contiene CR (richiesto LF)")
    if data.startswith(b"\xef\xbb\xbf"):
        raise WeeklyError("il file contiene BOM")
    size = gzip_size(data)
    if size > max_gzip_bytes:
        raise WeeklyError("gzip %d B oltre il budget %d B" % (size, max_gzip_bytes))
    return {"raw_bytes": len(data), "gzip_bytes": size, "provinces": len(provinces),
            "fields": len(declared)}


def write_atomic(path, data):
    """Scrittura atomica: un errore non lascia un file troncato ne' un .tmp."""
    path = os.fspath(path)
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _load_json(path, label):
    if not os.path.exists(path):
        raise WeeklyError("%s mancante: %s" % (label, path))
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        raise WeeklyError("%s non leggibile (%s): %s" % (label, exc, path))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Tendenza 7 giorni per le 107 province dallo stesso dataset (nessuna rete).")
    parser.add_argument("--out", default=str(common.DATA_LATEST / "weekly.json"),
                        help="file di output (default data/latest/weekly.json)")
    parser.add_argument("--provinces", default=str(common.DATA_LATEST / "meteorisk-provinces.json"))
    parser.add_argument("--points", default=str(common.DATA_LATEST / "meteorisk-points.json"))
    parser.add_argument("--extended", default=str(common.DATA_LATEST / "hourly_extended.json"))
    parser.add_argument("--metadata", default=str(common.DATA_LATEST / "metadata.json"))
    parser.add_argument("--expect-provinces", type=int, default=None,
                        help="numero atteso di province (default: quante nel file province)")
    parser.add_argument("--dry-run", action="store_true", help="misura senza scrivere il file")
    args = parser.parse_args(argv)

    try:
        provinces_doc = _load_json(args.provinces, "meteorisk-provinces.json")
        points_doc = _load_json(args.points, "meteorisk-points.json")
        ext_doc = _load_json(args.extended, "hourly_extended.json")
        metadata = _load_json(args.metadata, "metadata.json")
        expected = (args.expect_provinces if args.expect_provinces is not None
                    else len(provinces_doc.get("provinces") or []))
        payload = build_payload(provinces_doc, points_doc, ext_doc, metadata)
        data = serialize(payload)
        info = validate_payload(payload, data=data, expected_provinces=expected)
    except WeeklyError as exc:
        print("[weekly] FALLITO (file non aggiornato): %s" % exc, file=sys.stderr)
        return 2

    if args.dry_run:
        print("[weekly] dry-run: %d province, %d giorni, source=%s, run_key=%s, "
              "raw=%d B gzip=%d B, campi=%d"
              % (info["provinces"], len(payload["days"]), payload["source"],
                 payload.get("run_key"), info["raw_bytes"], info["gzip_bytes"],
                 info["fields"]))
        return 0

    try:
        write_atomic(args.out, data)
    except OSError as exc:
        print("[weekly] FALLITO in scrittura (%s): %s" % (args.out, exc), file=sys.stderr)
        return 2
    print("[weekly] scritto %s · %d province · %d giorni · source=%s · run_key=%s · "
          "punto=selected_point (worst-point best_match) · raw=%d B · gzip=%d B · campi=%d"
          % (args.out, info["provinces"], len(payload["days"]), payload["source"],
             payload.get("run_key"), info["raw_bytes"], info["gzip_bytes"], info["fields"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
