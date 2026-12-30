# -*- coding: utf-8 -*-
"""Payload compatto `data/latest/marine_points.json` per la Mappa dei rischi.

Perche' esiste (scelta dichiarata): la Mappa dei rischi della Pro deve mostrare
i 64 punti mare (marker, popup, bollettino coste, riga per giorno) senza
scaricare `data/latest/marine.json` (~555 KB raw / ~107 KB gzip) ne' fare
decine di richieste. Questo script deriva da `marine.json` (gia' su main) un
JSON leggero con TUTTO il necessario per la mappa:

  * 64 punti: id, nome, zona, lat/lon, cella di griglia + offset km;
  * `now`: valori all'ora di riferimento (stesse chiavi brevi di marine.json:
    hs, hdir, hp, swh, swdir, swp, wwh, wwdir, wwp, sst, sl) + `cls` (indice
    Douglas 0..8) + `h` (indice ora da time_start) + `t` (ISO UTC);
  * `h72`: serie ogni `H72_STEP_H` ore (default 3) per 72 h da `now_h`
    (indici in `h72.indices`): hs, hdir, hp, swh, sst;
  * `daily`: una riga-array per giorno civile Europe/Rome (elenco `days`,
    ordine in `daily.fields`): hs_max, hs_max_h (indice ora da time_start),
    hdir/hp al picco, swh_max, sst_mean, cls (Douglas del picco), level
    (episodio mareggiata piu' alto che tocca quel giorno per quel punto, da
    marine.events; null se nessuno).

Nessun valore mancante viene sostituito con zero: None -> null (la UI mostra
"n.d."). La serie oraria completa 168 h x 11 variabili resta in marine.json
(on-demand per il dettaglio di un singolo punto e per la pagina /mare/).

Solo stdlib. Uso:
  python scripts/marine/build_marine_points.py \
      --marine data/latest/marine.json \
      --out data/latest/marine_points.json
"""
import argparse
import gzip
import json
import os
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import marine_lib as ML  # noqa: E402

_SCRIPTS_DIR = os.path.dirname(HERE)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from quality import status_contract as _status_contract  # noqa: E402

SCHEMA = "meteorisk.marine_points/1"
H72_STEP_H = 3
H72_SPAN_H = 72
H72_FIELDS = ["hs", "hdir", "hp", "swh", "sst"]
H72_UNITS = {"hs": "m", "hdir": "deg", "hp": "s", "swh": "m", "sst": "C"}
# Riga giornaliera come ARRAY (non oggetto): 7 giorni x 64 punti = 448 righe,
# le chiavi ripetute costavano ~32 KB di JSON in piu' (misurato: 116 KB -> 84 KB raw).
# Ordine FISSO documentato qui e in docs/MARE_MAP.md (cambiarlo = bump schema).
DAILY_FIELDS = ["d", "hs_max", "hs_max_h", "hdir", "hp", "swh_max", "sst_mean", "cls", "level"]
LEVEL_RANK = ML.LEVEL_RANK


def _pick(arr, idx):
    if arr is None or idx is None or idx < 0 or idx >= len(arr):
        return None
    return arr[idx]


def _mean(vals, decimals):
    nums = [float(v) for v in vals if v is not None]
    if not nums:
        return None
    return round(sum(nums) / len(nums), decimals)


def _min(vals, decimals):
    nums = [float(v) for v in vals if v is not None]
    if not nums:
        return None
    return round(min(nums), decimals)


def _max(vals, decimals):
    nums = [float(v) for v in vals if v is not None]
    if not nums:
        return None
    return round(max(nums), decimals)


def h72_indices(now_h, hours, step=H72_STEP_H, span=H72_SPAN_H):
    """Indici di ora da time_start per la finestra 72 h (passo `step`)."""
    last = min(int(now_h) + int(span), int(hours) - 1)
    return list(range(int(now_h), last + 1, int(step)))


def build_days(time_start, hours):
    """(days, day_hours): giorni civili Europe/Rome e indici ora di ciascuno."""
    start = ML.parse_iso_utc(time_start)
    days = []
    day_hours = {}
    for i in range(int(hours)):
        key = ML.rome_day_key(start + i * 3600)
        if key not in day_hours:
            day_hours[key] = []
            days.append(key)
        day_hours[key].append(i)
    return days, day_hours


def event_levels(marine, days, day_hours):
    """(point_id, day) -> livello piu' alto dell'episodio che tocca quel giorno.

    Gli episodi di marine.events hanno start/end ISO UTC; qui si espandono gli
    indici ora [start_h..end_h] e si assegna il livello (rank) a ogni giorno
    civile Europe/Rome toccato. Scelta dichiarata: un episodio a cavallo di due
    giorni compare su entrambi (e' un'informazione di calendario, non un
    conteggio di eventi).
    """
    start_epoch = ML.parse_iso_utc(marine["time_start"])
    hours = int(marine["hours"])
    out = {}
    for e in marine.get("events", []):
        a = int((ML.parse_iso_utc(e["start"]) - start_epoch) // 3600)
        b = int((ML.parse_iso_utc(e["end"]) - start_epoch) // 3600)
        a = max(0, min(hours - 1, a))
        b = max(0, min(hours - 1, b))
        for h in range(a, b + 1):
            key = ML.rome_day_key(start_epoch + h * 3600)
            k = (e["point_id"], key)
            cur = out.get(k)
            if cur is None or LEVEL_RANK[e["level"]] > LEVEL_RANK[cur]:
                out[k] = e["level"]
    return out


def build_daily_rows(p, days, day_hours, ev_levels):
    """Righe giornaliere come array nell'ordine DAILY_FIELDS."""
    rows = []
    hs, hdir, hp, swh, sst = p["hs"], p["hdir"], p["hp"], p["swh"], p["sst"]
    for d in days:
        idxs = day_hours[d]
        seg = [hs[i] for i in idxs if hs[i] is not None]
        if seg:
            mx = max(seg)
            pk = next(i for i in idxs if hs[i] == mx)
            cls = ML.douglas_class(mx)
            hs_max, hs_max_h = mx, pk
        else:
            cls = hs_max = hs_max_h = None
        vals = {
            "d": d,
            "hs_max": hs_max,
            "hs_max_h": hs_max_h,
            "hdir": _pick(hdir, hs_max_h) if hs_max_h is not None else None,
            "hp": _pick(hp, hs_max_h) if hs_max_h is not None else None,
            "swh_max": _max([swh[i] for i in idxs], 2),
            "sst_mean": _mean([sst[i] for i in idxs], 1),
            "cls": cls,
            "level": ev_levels.get((p["id"], d)),
        }
        rows.append([vals[f] for f in DAILY_FIELDS])
    return rows


def build_point(p, now_h, h72_idx, days, day_hours, ev_levels, start_epoch):
    now_iso = ML.iso_utc(start_epoch + now_h * 3600)
    now = {
        "h": now_h,
        "t": now_iso,
        "hs": _pick(p["hs"], now_h),
        "cls": ML.douglas_class(_pick(p["hs"], now_h)),
        "hdir": _pick(p["hdir"], now_h),
        "hp": _pick(p["hp"], now_h),
        "swh": _pick(p["swh"], now_h),
        "swdir": _pick(p["swdir"], now_h),
        "swp": _pick(p["swp"], now_h),
        "wwh": _pick(p["wwh"], now_h),
        "wwdir": _pick(p["wwdir"], now_h),
        "wwp": _pick(p["wwp"], now_h),
        "sst": _pick(p["sst"], now_h),
        "sl": _pick(p["sl"], now_h),
    }
    h72 = {k: [_pick(p[k], i) for i in h72_idx] for k in H72_FIELDS}
    return {
        "id": p["id"],
        "name": p["name"],
        "zone": p["zone"],
        "lat": p["lat"],
        "lon": p["lon"],
        "grid_lat": p["grid_lat"],
        "grid_lon": p["grid_lon"],
        "offset_km": p["offset_km"],
        "now": now,
        "h72": h72,
        "daily": build_daily_rows(p, days, day_hours, ev_levels),
    }


def build_points_payload(marine, built_at, now_epoch, h72_step=H72_STEP_H):
    """Costruisce l'oggetto `meteorisk.marine_points/1` da `meteorisk.marine/1`."""
    if marine.get("schema") != ML.SCHEMA:
        raise ValueError("schema marine inatteso: %r" % marine.get("schema"))
    hours = int(marine["hours"])
    start_iso = marine["time_start"]
    start_epoch = ML.parse_iso_utc(start_iso)
    now_h = ML._now_index(start_iso, hours, now_epoch)
    now_iso = ML.iso_utc(start_epoch + now_h * 3600)
    days, day_hours = build_days(start_iso, hours)
    ev_levels = event_levels(marine, days, day_hours)
    h72_idx = h72_indices(now_h, hours, step=h72_step)

    points = []
    for p in marine["points"]:
        points.append(build_point(p, now_h, h72_idx, days, day_hours, ev_levels, start_epoch))

    zones = []
    for z in marine["zones"]:
        zp = [p for p in marine["points"] if p["zone"] == z["id"]]
        if zp:
            z_lat = round(sum(p["lat"] for p in zp) / len(zp), 3)
            z_lon = round(sum(p["lon"] for p in zp) / len(zp), 3)
        else:
            z_lat = z_lon = None
        zones.append({"id": z["id"], "name": z["name"], "lat": z_lat, "lon": z_lon,
                      "points": list(z["points"])})

    return {
        "schema": SCHEMA,
        "generated_at": marine["generated_at"],
        "built_at": built_at,
        "timezone": marine.get("timezone", ML.TIMEZONE),
        "time_start": start_iso,
        "time_end": marine["time_end"],
        "hours": hours,
        "now_h": now_h,
        "now_time": now_iso,
        "source": marine["source"],
        "models_note": marine.get("models_note"),
        "attribution": marine["attribution"],
        "disclaimer": marine["disclaimer"],
        "units": marine["units"],
        "thresholds": marine["thresholds"],
        "thresholds_note": marine.get("thresholds_note"),
        "douglas": marine["douglas"],
        "douglas_bounds_m": marine["douglas_bounds_m"],
        "days": days,
        "daily": {
            "timezone": ML.TIMEZONE,
            "fields": list(DAILY_FIELDS),
            "note": ("Una riga (array) per giorno civile Europe/Rome in points[].daily, allineata "
                     "a days: d=YYYY-MM-DD, hs_max (m), hs_max_h=indice di ora da time_start, "
                     "hdir (deg) e hp (s) al picco, swh_max (m), sst_mean (C), cls=indice Douglas "
                     "del picco, level=episodio mareggiata piu' alto che tocca il giorno per il "
                     "punto (regola dichiarata, non allerta)."),
        },
        "h72": {
            "step_h": int(h72_step),
            "span_h": H72_SPAN_H,
            "start_h": now_h,
            "indices": h72_idx,
            "fields": list(H72_FIELDS),
            "units": dict(H72_UNITS),
            "note": "Finestra di 72 h a partire da now_h (ora di build); indici di ora da time_start.",
        },
        "zones": zones,
        "points": points,
        "point_count": len(points),
        # 1.3.2.30 - G3/G4: contratto data_status + fallback (eredita da marine.json).
        "fallback": marine.get("fallback") or _status_contract.build_fallback(False),
        "data_status": marine.get("data_status") or _status_contract.build_data_status(
            "marine_forecast", source_status="OK", evaluated_at=marine.get("generated_at"),
            fallback_active=False, source_slot=start_iso,
            reliability_doc=_status_contract.load_reliability()),
        "full_series": {
            "file": "data/latest/marine.json",
            "note": ("serie orarie complete 168 h x 11 variabili per i 64 punti (on-demand per "
                     "il dettaglio di un punto o la pagina /mare/); non necessario per marker, "
                     "popup e bollettino della mappa"),
        },
    }


def validate_payload(doc):
    """Controlli di contratto; ritorna lista di errori (vuota = ok)."""
    errs = []
    if not isinstance(doc, dict):
        return ["payload non oggetto"]
    if doc.get("schema") != SCHEMA:
        errs.append("schema %r != %r" % (doc.get("schema"), SCHEMA))
    pts = doc.get("points")
    if not isinstance(pts, list) or len(pts) != 64:
        errs.append("punti: attesi 64, trovati %s" % (len(pts) if isinstance(pts, list) else type(pts).__name__))
        return errs
    hours = doc.get("hours")
    days = doc.get("days") or []
    h72 = doc.get("h72") or {}
    idx = h72.get("indices") or []
    if not (0 <= doc.get("now_h", -1) < hours):
        errs.append("now_h fuori range")
    if not idx or idx[0] != doc["now_h"]:
        errs.append("h72.indices deve partire da now_h")
    if idx != sorted(set(idx)) or any(i < 0 or i >= hours for i in idx):
        errs.append("h72.indices non ordinati o fuori range")
    if not days:
        errs.append("days mancante")
    seen = set()
    for p in pts:
        pid = p.get("id")
        if pid in seen:
            errs.append("id punto duplicato %r" % (pid,))
        seen.add(pid)
        for k in ("name", "zone", "lat", "lon", "now", "h72", "daily"):
            if k not in p:
                errs.append("punto %r: campo %s mancante" % (pid, k))
        if len(p.get("daily") or []) != len(days):
            errs.append("punto %r: daily %d != days %d" % (pid, len(p.get("daily") or []), len(days)))
        if "hs" in p.get("h72", {}) and len(p["h72"]["hs"]) != len(idx):
            errs.append("punto %r: h72.hs lungo %d != %d" % (pid, len(p["h72"]["hs"]), len(idx)))
        now = p.get("now") or {}
        for k in ("hs", "hdir", "hp", "swh", "swdir", "swp", "wwh", "wwdir", "wwp", "sst", "sl", "cls", "h", "t"):
            if k not in now:
                errs.append("punto %r: now.%s mancante" % (pid, k))
        if now.get("cls") != ML.douglas_class(now.get("hs")):
            errs.append("punto %r: now.cls incoerente con now.hs" % (pid,))
        for key in ML.KEYS + ["cls"]:
            if key in now and isinstance(now[key], float) and now[key] != now[key]:
                errs.append("punto %r: now.%s NaN" % (pid, key))
        for row in p.get("daily") or []:
            if not isinstance(row, list) or len(row) != len(DAILY_FIELDS):
                errs.append("punto %r: riga daily non lunga %d" % (pid, len(DAILY_FIELDS)))
                continue
            dkey, hs_max, _h, _dir, _hp, _swh, _sst, cls, level = row
            if dkey not in days:
                errs.append("punto %r: giorno %r fuori days" % (pid, dkey))
            if cls != ML.douglas_class(hs_max):
                errs.append("punto %r giorno %s: cls incoerente" % (pid, dkey))
            if level not in (None, "mareggiata", "forte", "estremo"):
                errs.append("punto %r giorno %s: level inatteso %r" % (pid, dkey, level))
    for z in doc.get("zones") or []:
        if "lat" not in z or "lon" not in z:
            errs.append("zona %r senza lat/lon" % z.get("id"))
        if not (35 <= (z.get("lat") or 0) <= 47 and 6 <= (z.get("lon") or 0) <= 20):
            errs.append("zona %r: centroide fuori Italia" % z.get("id"))
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(description="Deriva marine_points.json (payload compatto mappa) da marine.json")
    ap.add_argument("--marine", default="data/latest/marine.json")
    ap.add_argument("--out", default="data/latest/marine_points.json")
    ap.add_argument("--now", default=None, help="ISO UTC per test deterministici (default: adesso)")
    ap.add_argument("--h72-step", type=int, default=H72_STEP_H)
    ap.add_argument("--status-out", default=None, help="file JSON di stato per il workflow")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    if args.now:
        now = datetime.strptime(args.now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    built_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")

    if not os.path.exists(args.marine):
        print("[ERRORE] %s assente: nessun payload punti scritto" % args.marine, file=sys.stderr)
        return 2
    try:
        with open(args.marine, "r", encoding="utf-8") as fh:
            marine = json.load(fh)
        doc = build_points_payload(marine, built_at, int(now.timestamp()), h72_step=args.h72_step)
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print("[ERRORE] costruzione marine_points fallita: %s" % exc, file=sys.stderr)
        return 2
    errs = validate_payload(doc)
    if errs:
        print("[ERRORE] validazione marine_points fallita (%d problemi):" % len(errs), file=sys.stderr)
        for e in errs[:20]:
            print("  - %s" % e, file=sys.stderr)
        return 2

    raw = (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    gz = len(gzip.compress(raw, 9))
    print("[OK] marine_points.json: %d B raw / %d B gzip-9; 64 punti; now_h=%d (%s); %d giorni %s..%s; h72 %d passi ogni %d h"
          % (len(raw), gz, doc["now_h"], doc["now_time"], len(doc["days"]), doc["days"][0], doc["days"][-1],
             len(doc["h72"]["indices"]), doc["h72"]["step_h"]))

    if args.dry_run:
        print("[INFO] --dry-run: nessun file scritto")
        return 0

    d = os.path.dirname(os.path.abspath(args.out))
    os.makedirs(d, exist_ok=True)
    tmp = args.out + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(raw)
    os.replace(tmp, args.out)
    print("[OK] scritto %s (%d B)" % (args.out, len(raw)))
    if args.status_out:
        st = {"built_at": built_at, "now_h": doc["now_h"], "bytes": len(raw), "gzip9": gz,
              "point_count": doc["point_count"], "days": len(doc["days"])}
        with open(args.status_out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(st, fh, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
