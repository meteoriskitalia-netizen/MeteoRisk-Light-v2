#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Merge additivo di data/state/api_usage.json (2026-12-20).

Contesto: radar_engine/phase2/environment.py ora conta le proprie chiamate
Open-Meteo in api_usage.json; anche update-weather-data scrive lo stesso file
dopo un `git pull --rebase`. Un `-X theirs` secco sceglierebbe un solo lato e
perderebbe i contatori dell'altro. I contatori giornalieri sono MONOTONI
(sole addizioni), quindi il merge corretto e' il massimo per campo/giorno:
nessun contatore puo' regredire e le chiavi non numeriche restano quelle del
file corrente.

Uso (workflow): python scripts/state/merge_api_usage.py \
    --current data/state/api_usage.json --other "$RUNNER_TEMP/api_usage_up.json"
"""
import argparse
import json
import os
import sys
import tempfile


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def merge_usage(other, current):
    other = other if isinstance(other, dict) else {}
    current = current if isinstance(current, dict) else {}
    out = dict(other)
    out.update(current)
    days = {}
    for src in (other, current):
        for day, fields in ((src.get("days") or {}) if isinstance(src, dict) else {}).items():
            d = days.setdefault(day, {})
            for k, v in (fields or {}).items():
                if k not in d:
                    d[k] = v
                elif _is_num(d[k]) and _is_num(v):
                    if v > d[k]:
                        d[k] = v
                elif d[k] is None and v is not None:
                    d[k] = v
    out["days"] = days
    stamps = [s for s in (other.get("last_update"), current.get("last_update"))
              if isinstance(s, str)]
    if stamps:
        out["last_update"] = max(stamps)
    if isinstance(current.get("api_usage_guardrails"), dict):
        out["api_usage_guardrails"] = current["api_usage_guardrails"]
    elif isinstance(other.get("api_usage_guardrails"), dict):
        out["api_usage_guardrails"] = other["api_usage_guardrails"]
    return out


def _atomic_write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".api_usage-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--current", required=True)
    ap.add_argument("--other", required=True)
    args = ap.parse_args(argv)
    try:
        cur = json.load(open(args.current, encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    try:
        oth = json.load(open(args.other, encoding="utf-8"))
    except (OSError, ValueError):
        print(json.dumps({"changed": False, "reason": "other_unreadable"}))
        return 0
    merged = merge_usage(oth, cur)
    changed = merged != cur
    if changed:
        _atomic_write_json(args.current, merged)
    print(json.dumps({"changed": changed, "days": len(merged.get("days") or {})},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
