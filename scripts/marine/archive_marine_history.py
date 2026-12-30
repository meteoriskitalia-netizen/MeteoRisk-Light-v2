# -*- coding: utf-8 -*-
"""Archivio giornaliero compatto delle previsioni mare (JSONL per mese).

Perche' esiste (C4 2026-12-30): la pipeline pubblica solo lo snapshot di 7
giorni (`marine.json`, `marine_summary.json`, `marine_points.json`); senza un
archivio non e' possibile fare serie storiche o validazione a posteriori
contro boe. Questo script trasforma `marine.json` in una riga JSONL per giorno
civile Europe/Rome, con statistiche giornaliere per punto e per zona, e la
upserta nel file mensile `data/latest/mare_storico/YYYY-MM.jsonl`:

  * una riga per data (upsert idempotente: piu' run nello stesso giorno
    aggiornano la stessa riga, le righe di altri giorni restano intatte);
  * schede per punto: array di 8 valori in `point_fields`
    [hs_max, hs_mean, peak_h (ora locale 0..23), hdir, hp, sst_mean,
     sl_min, sl_max]; `null` se il dato manca (mai zero inventato);
  * schede per zona: array di 8 valori in `zone_fields`
    [hs_max, hs_mean, hs_p90, sst_mean, sl_min, sl_max, n_points,
     max_point_id]; aggregati sui punti della zona definiti in marine.json;
  * p90 = nearest-rank (indice ceil(0.9*n)-1) sui valori orari della zona;
  * nessuna osservazione: sono previsioni del run piu' recente del giorno
    (lead 0-24 h circa), non un'analisi. La riga di un giorno viene scritta
    dall'ultimo run del giorno stesso (il giorno successivo non e' piu' nella
    finestra di 7 giorni di marine.json).

Il file vive in `data/latest/mare_storico/` (copiato su Pages da
scripts/deploy/build_pages_site.sh con `cp -R data/latest/.`); un mese pesa
~30 righe x ~4-5 KB = ~120-150 KB; nessun branch aggiuntivo.

Solo stdlib. Uso:
  python scripts/marine/archive_marine_history.py \
      --marine data/latest/marine.json \
      --history-dir data/latest/mare_storico \
      [--date YYYY-MM-DD] [--now ISO]
"""
import argparse
import gzip
import json
import math
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import marine_lib as ML  # noqa: E402

SCHEMA = "meteorisk.marine_history/1"
POINT_FIELDS = ["hs_max", "hs_mean", "peak_h", "hdir", "hp", "sst_mean", "sl_min", "sl_max"]
ZONE_FIELDS = ["hs_max", "hs_mean", "hs_p90", "sst_mean", "sl_min", "sl_max", "n_points", "max_point_id"]


def _vals(seq, idxs):
    return [seq[i] for i in idxs if 0 <= i < len(seq) and seq[i] is not None]


def _mean(vals, dec):
    if not vals:
        return None
    return round(sum(float(v) for v in vals) / len(vals), dec)


def _extreme(vals, dec, want_max=True):
    if not vals:
        return None
    v = max(vals) if want_max else min(vals)
    return round(float(v), dec)


def _p90(vals, dec):
    if not vals:
        return None
    s = sorted(float(v) for v in vals)
    k = min(len(s) - 1, max(0, int(math.ceil(0.9 * len(s))) - 1))
    return round(s[k], dec)


def day_indices(marine, date):
    """Indici ora di marine.json che cadono nel giorno civile `date` (Europe/Rome)."""
    start = ML.parse_iso_utc(marine["time_start"])
    hours = int(marine["hours"])
    out = []
    for i in range(hours):
        ep = start + i * 3600
        if ML.rome_day_key(ep) == date:
            out.append(i)
    return out


def local_hour(epoch):
    off = ML.rome_offset_hours(epoch)
    return datetime.fromtimestamp(int(epoch) + off * 3600, tz=timezone.utc).hour


def build_day_record(marine, date):
    """Costruisce la riga giornaliera (dict) per `date` da `meteorisk.marine/1`."""
    idxs = day_indices(marine, date)
    if not idxs:
        raise ValueError("data %s assente nella finestra di marine.json (%s..%s)"
                         % (date, marine.get("time_start"), marine.get("time_end")))
    start = ML.parse_iso_utc(marine["time_start"])
    points = marine.get("points") or []
    zones = marine.get("zones") or []

    point_rows = {}
    by_id = {}
    for p in points:
        pid = p["id"]
        by_id[pid] = p
        hs = _vals(p.get("hs") or [], idxs)
        sst = _vals(p.get("sst") or [], idxs)
        sl = _vals(p.get("sl") or [], idxs)
        if hs:
            pk_val = max(hs)
            pk_idx = next(i for i in idxs if p["hs"][i] == pk_val)
        else:
            pk_idx = None
        peak_h = local_hour(start + pk_idx * 3600) if pk_idx is not None else None
        hdir = p["hdir"][pk_idx] if pk_idx is not None else None
        hp = p["hp"][pk_idx] if pk_idx is not None else None
        point_rows[str(pid)] = [
            _extreme(hs, 2, True),
            _mean(hs, 2),
            peak_h,
            hdir,
            hp,
            _mean(sst, 1),
            _extreme(sl, 2, False),
            _extreme(sl, 2, True),
        ]

    zone_rows = {}
    for z in zones:
        zid = z["id"]
        zp = [by_id[pid] for pid in (z.get("points") or []) if pid in by_id]
        hs_all = []
        sst_all = []
        sl_all = []
        n_points = 0
        max_val = None
        max_pid = None
        for p in zp:
            hs = _vals(p.get("hs") or [], idxs)
            if hs:
                n_points += 1
                hs_all.extend(hs)
                pk = max(hs)
                if max_val is None or pk > max_val:
                    max_val = pk
                    max_pid = p["id"]
            sst_all.extend(_vals(p.get("sst") or [], idxs))
            sl_all.extend(_vals(p.get("sl") or [], idxs))
        zone_rows[zid] = [
            _extreme(hs_all, 2, True),
            _mean(hs_all, 2),
            _p90(hs_all, 2),
            _mean(sst_all, 1),
            _extreme(sl_all, 2, False),
            _extreme(sl_all, 2, True),
            n_points,
            max_pid,
        ]

    return {
        "schema": SCHEMA,
        "date": date,
        "generated_at": marine.get("generated_at"),
        "time_start": marine.get("time_start"),
        "hours_in_day": len(idxs),
        "source": marine.get("source"),
        "point_fields": POINT_FIELDS,
        "zone_fields": ZONE_FIELDS,
        "points": point_rows,
        "zones": zone_rows,
    }


def _line_date(line):
    try:
        obj = json.loads(line)
    except ValueError:
        return None
    return obj.get("date") if isinstance(obj, dict) else None


def upsert_day(path, record):
    """Upserta la riga di `record['date']` in un JSONL mensile (altre righe intatte)."""
    lines = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                raw = raw.rstrip("\r\n")
                if not raw.strip():
                    continue
                d = _line_date(raw)
                if d == record["date"]:
                    continue
                lines.append((d or "", raw))
    new_line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    lines.append((record["date"], new_line))
    lines.sort(key=lambda x: x[0])
    text = "\n".join(raw for _, raw in lines) + "\n"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return len(text.encode("utf-8")), len(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Archivio giornaliero mare (JSONL mensile)")
    ap.add_argument("--marine", default="data/latest/marine.json")
    ap.add_argument("--history-dir", default="data/latest/mare_storico")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (default: giorno locale di generated_at)")
    ap.add_argument("--now", default=None, help="ISO UTC per test deterministici")
    args = ap.parse_args(argv)

    if not os.path.exists(args.marine):
        print("[ERRORE] marine.json assente: %s" % args.marine, file=sys.stderr)
        return 2
    try:
        with open(args.marine, "r", encoding="utf-8") as fh:
            marine = json.load(fh)
        date = args.date
        if not date:
            gen = args.now or marine.get("generated_at")
            date = ML.rome_day_key(ML.parse_iso_utc(gen))
        if len(date) != 10 or date[4] != "-" or date[7] != "-":
            raise ValueError("data non valida: %r" % date)
        rec = build_day_record(marine, date)
        path = os.path.join(args.history_dir, date[:7] + ".jsonl")
        nbytes, nlines = upsert_day(path, rec)
    except (ValueError, KeyError, OSError) as exc:
        print("[ERRORE] archivio mare non scritto: %s" % exc, file=sys.stderr)
        return 2
    raw = json.dumps(rec, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    print("[OK] mare_history %s: %d punti, %d zone, %d ore; riga %d B raw / %d B gzip-9; %s (%d righe, %d B)"
          % (date, len(rec["points"]), len(rec["zones"]), rec["hours_in_day"],
             len(raw), len(gzip.compress(raw, 9)), path, nlines, nbytes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
