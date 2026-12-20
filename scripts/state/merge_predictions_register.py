#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unione registro predizioni con main + ROTAZIONE applicata (2026-12-20).

Bug misurato (audit B F07): data/state/severe_predictions.jsonl su main aveva
58 giorni / 101,8 MB mentre la rotazione dichiarata e' 30 giorni. Causa: lo
step `Commit output derivato` di radar-engine.yml rifaceva l'unione (awk) con
il file di HEAD^ (main) DOPO che severe_predictions.rotate() aveva rimosso le
righe vecchie -> le righe >30 giorni rientravano a ogni run.

Questo script fa: unione (righe di main prima, poi quelle del run), dedup per
riga esatta preservando l'ordine, e filtro `ts >= now_utc - retention_days`
(le righe corrotte/senza ts valido sono scartate e CONTATE, come rotate()).
Scrive solo se il contenuto cambia (atomico).
"""
import argparse
import datetime as dt
import json
import os
import sys
import tempfile

_FMT = "%Y-%m-%dT%H:%M:%S"


def _parse_ts(v):
    if not isinstance(v, str) or len(v) < 19:
        return None
    try:
        return dt.datetime.strptime(v[:19], _FMT).replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _atomic_write(path, text):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".pred-merge-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def merge_register(main_path, current_path, retention_days, now=None):
    now_dt = now or dt.datetime.now(dt.timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=dt.timezone.utc)
    cutoff = now_dt - dt.timedelta(days=int(retention_days))
    seen = set()
    kept = []
    dropped_old = dropped_invalid = kept_from_main = 0
    for src, is_main in ((main_path, True), (current_path, False)):
        try:
            with open(src, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line in seen:
                        continue
                    seen.add(line)
                    try:
                        row = json.loads(line)
                    except ValueError:
                        dropped_invalid += 1
                        continue
                    ts = _parse_ts(row.get("ts") if isinstance(row, dict) else None)
                    if ts is None:
                        dropped_invalid += 1
                        continue
                    if ts < cutoff:
                        dropped_old += 1
                        continue
                    if is_main:
                        kept_from_main += 1
                    kept.append(line)
        except OSError:
            continue
    text = "".join(l + "\n" for l in kept)
    old_text = None
    try:
        old_text = open(current_path, "r", encoding="utf-8").read()
    except OSError:
        old_text = None
    changed = old_text != text
    if changed:
        _atomic_write(current_path, text)
    return {"kept": len(kept), "dropped_old": dropped_old,
            "dropped_invalid": dropped_invalid,
            "kept_from_main": kept_from_main,
            "cutoff": cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "changed": changed}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--main", required=True, help="copia del registro su main (HEAD^)")
    ap.add_argument("--current", required=True, help="registro del run (da ruotare/unire)")
    ap.add_argument("--retention-days", type=int, default=30)
    ap.add_argument("--now", default=None)
    args = ap.parse_args(argv)
    now = None
    if args.now:
        now = dt.datetime.strptime(args.now[:19], _FMT).replace(tzinfo=dt.timezone.utc)
    rep = merge_register(args.main, args.current, args.retention_days, now=now)
    print(json.dumps(rep, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
