#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CHECK LEGGERO della sorgente Open-Meteo per il polling dei workflow mappe.

Cosa fa (2 GET, nessuna dipendenza, nessun checkout dei dati):

  1. ``data_spatial/<dominio>/in-progress.json`` (~5 KB): il run che la
     sorgente sta pubblicando ADESSO (``reference_time``, ``valid_times``,
     ``completed``).
  2. ``data/fm2/<dominio>/state.json`` sul branch dati del fornitore
     (~300 B, scritto dal motore): l'ultimo run che NOI abbiamo processato.

Decisione, per dominio:

  * state assente                     -> GO   (``no_state``, primo giro)
  * reference_time sorgente > state   -> GO   (``new_run``)
  * stesso reference_time e la
    sorgente ha ``completed: true``
    mentre lo state no                 -> GO   (``source_completed``)
  * stesso reference_time, nessuna
    delle due condizioni               -> NO   (``same_run``)
  * sorgente piu' vecchia dello state -> NO   (``source_behind``)
  * sorgente irraggiungibile/illeggibile -> GO (``source_unavailable``,
    fail-open: meglio un run in piu' che perdere un run nuovo).

Con piu' domini (DWD, NCEP) il gate va avanti se ALMENO UNO vuole andare.

Uso:
  python scripts/forecast_v2/check_source.py \
    --domains ecmwf_ifs025 --branch fm2-ecmwf --repo owner/repo

In GitHub Actions scrive anche gli output ``go``/``reason``/... su
``$GITHUB_OUTPUT``. L'exit code e' SEMPRE 0: il workflow decide con
``needs.gate.outputs.go != 'false'`` (un crash del check non deve bloccare il
run di sicurezza).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

SOURCE_BASE = "https://openmeteo.s3.amazonaws.com/data_spatial"
STATE_BASE = "https://raw.githubusercontent.com"
USER_AGENT = "MeteoRisk-fm2-check/1.0"


def parse_dt(value):
    """ISO8601 -> datetime UTC; None se non parsabile."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def fetch_json(url, timeout=20):
    """GET JSON con timeout. Ritorna (obj, None) o (None, errore testuale)."""
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        return json.loads(raw.decode("utf-8-sig")), None
    except urllib.error.HTTPError as exc:
        return None, "http_%d" % exc.code
    except Exception as exc:  # noqa: BLE001 - rete/DNS/timeout/JSON
        return None, "%s: %s" % (type(exc).__name__, exc)


def decide_one(source, state):
    """(go, reason) per UN dominio. Vedi la tabella nel docstring."""
    sref = (source or {}).get("reference_time") if isinstance(source, dict) else None
    if not sref:
        return True, "source_manifest_invalid"
    if not isinstance(state, dict) or not state:
        return True, "no_state"
    lref = state.get("reference_time")
    if not lref:
        return True, "state_without_reference"
    s_dt, l_dt = parse_dt(sref), parse_dt(lref)
    if s_dt is None or l_dt is None:
        if sref == lref:
            s_dt = l_dt = None
        else:
            return True, "reference_unparsable"
    if s_dt is not None and l_dt is not None:
        if s_dt > l_dt:
            return True, "new_run"
        if s_dt < l_dt:
            return False, "source_behind"
    else:
        # Stringhe non parsabili ma diverse: meglio riprocessare.
        return True, "reference_unparsable"
    if source.get("completed") is True and state.get("source_completed") is not True:
        return True, "source_completed"
    return False, "same_run"


def state_url(repo, branch, domain, cache_buster):
    return "%s/%s/%s/data/fm2/%s/state.json?cb=%s" % (
        STATE_BASE, repo, branch, domain, cache_buster)


def run(domains, branch, repo, timeout):
    started = time.perf_counter()
    cache_buster = int(time.time())
    results = []
    any_go = False
    reasons = []
    for domain in domains:
        source, s_err = fetch_json(
            "%s/%s/in-progress.json" % (SOURCE_BASE, domain), timeout=timeout)
        state, st_err = fetch_json(
            state_url(repo, branch, domain, cache_buster), timeout=timeout)
        if s_err:
            go, reason = True, "source_unavailable"
        else:
            go, reason = decide_one(source, state)
        any_go = any_go or go
        reasons.append("%s:%s" % (domain, reason))
        results.append({
            "domain": domain,
            "go": go,
            "reason": reason,
            "source_reference_time": (source or {}).get("reference_time"),
            "source_completed": (source or {}).get("completed"),
            "source_valid_times": len((source or {}).get("valid_times") or []),
            "state_reference_time": (state or {}).get("reference_time"),
            "state_completed": (state or {}).get("source_completed"),
            "state_complete": (state or {}).get("complete"),
            "state_frames": (state or {}).get("frames_published"),
            "state_expected": (state or {}).get("expected_frames"),
            "source_error": s_err,
            "state_error": st_err,
        })
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return {
        "go": any_go,
        "reason": ",".join(reasons),
        "elapsed_ms": elapsed_ms,
        "results": results,
    }


def write_github_output(path, data):
    if not path:
        return
    lines = []
    for key in ("go", "reason", "elapsed_ms"):
        value = data.get(key)
        if isinstance(value, bool):
            value = "true" if value else "false"
        lines.append("%s=%s" % (key, "" if value is None else value))
    for res in data.get("results") or []:
        prefix = "d_" + res["domain"]
        for key in ("go", "reason", "source_reference_time", "source_completed",
                    "state_reference_time", "state_completed", "state_complete",
                    "source_valid_times", "state_frames", "state_expected"):
            value = res.get(key)
            if isinstance(value, bool):
                value = "true" if value else "false"
            lines.append("%s_%s=%s" % (prefix, key, "" if value is None else value))
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domains", nargs="+", required=True)
    parser.add_argument("--branch", required=True,
                        help="branch dati del fornitore (es. fm2-ecmwf)")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
                        help="owner/repo (default: $GITHUB_REPOSITORY)")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--json", action="store_true",
                        help="stampa il risultato completo in JSON")
    args = parser.parse_args(argv)
    if not args.repo:
        args.repo = "meteoriskitalia-netizen/MeteoRisk-Light-v2"
    try:
        data = run(args.domains, args.branch, args.repo, args.timeout)
    except Exception as exc:  # noqa: BLE001 - fail-open
        data = {"go": True, "reason": "check_crash:%s" % type(exc).__name__,
                "elapsed_ms": 0, "results": []}
    for res in data["results"]:
        print("[check] %-32s go=%-5s reason=%-20s src=%s (%s, %d frame) "
              "state=%s (completed=%s, %s/%s frame)"
              % (res["domain"], "true" if res["go"] else "false",
                 res["reason"], res["source_reference_time"],
                 res["source_completed"], res["source_valid_times"],
                 res["state_reference_time"], res["state_completed"],
                 res["state_frames"], res["state_expected"]))
        if res["source_error"]:
            print("[check] %s: errore sorgente: %s" % (res["domain"], res["source_error"]))
        if res["state_error"]:
            print("[check] %s: errore state: %s" % (res["domain"], res["state_error"]))
    print("[check] go=%s reason=%s elapsed=%d ms"
          % ("true" if data["go"] else "false", data["reason"], data["elapsed_ms"]))
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    write_github_output(os.environ.get("GITHUB_OUTPUT"), data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
