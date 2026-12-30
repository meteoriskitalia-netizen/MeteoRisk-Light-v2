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
  * stesso reference_time, lo state
    NON e' completo e la sorgente
    offre piu' frame di quelli
    pubblicati (``valid_times`` di
    in-progress o ``meta.json``)       -> GO   (``completion``)
  * stesso reference_time, nessuna
    delle condizioni                   -> NO   (``same_run``)
  * state incompleto ma tetto
    ``completion_tries`` raggiunto      -> NO   (``completion_exhausted``)
  * state con ``quota_missing_frames``
    > 0 e ``quota_backfill_tries`` sotto
    ``MAX_QUOTA_BACKFILL_TRIES``        -> GO   (``quota_backfill``)
  * quota mancante ma tentativi al tetto-> NO   (``quota_backfill_exhausted``)
  * sorgente piu' vecchia dello state -> NO   (``source_behind``)
  * sorgente irraggiungibile/illeggibile -> GO (``source_unavailable``,
    fail-open: meglio un run in piu' che perdere un run nuovo).

Perche' esiste il ramo ``completion`` (MISURATO il 2026-12-01): un run puo'
essere pubblicato a meta' (es. ECMWF 12Z del 2026-11-30 fermo a 50/85) mentre
la sorgente ha gia' alzato ``completed: true``. Senza questo ramo lo state
diceva ``source_completed=true`` e il gate rispondeva ``same_run`` per sempre:
il motore non veniva piu' chiamato e il run restava troncato. Il tetto e' lo
stesso del motore (``MAX_COMPLETION_TRIES = 3``): dopo 3 tentativi si smette e
il manifest dichiara ``complete: false`` con ``expected_frames`` reale.

Con piu' domini (DWD, NCEP) il gate va avanti se ALMENO UNO vuole andare.

Sorgente per dominio: gli id interni `dwd_icon`, `dwd_icon_eu`, `dwd_icon_d2`
leggono in-progress/meta dal rispettivo dominio NATIVO Open-Meteo
(`dwd_icon_global_native`, `dwd_icon_eu_native`, `dwd_icon_d2_native`, vedi
`SOURCE_DOMAIN_ALIASES`); lo state resta sotto l'id interno
(`data/fm2/dwd_icon*/state.json`), invariato.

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

# Dal 30/11/2026 Open-Meteo pubblica i 3 DWD ICON solo sui domini nativi
# (``data_spatial/dwd_icon*`` non esistono piu': HTTP 404). Il gate legge
# in-progress/meta dal nome NATIVO; lo state resta sotto l'id interno
# (``data/fm2/dwd_icon*/state.json``), che non cambia.
SOURCE_DOMAIN_ALIASES = {
    "dwd_icon": "dwd_icon_global_native",
    "dwd_icon_eu": "dwd_icon_eu_native",
    "dwd_icon_d2": "dwd_icon_d2_native",
}


def source_domain(domain):
    """Nome del dominio sul bucket Open-Meteo (nativo per i 3 DWD)."""
    return SOURCE_DOMAIN_ALIASES.get(domain, domain)

# Tetto dei tentativi di COMPLETAMENTO di un run gia' pubblicato ma incompleto.
# Deve restare UGUALE a `forecast_v2_engine.MAX_COMPLETION_TRIES`: il gate e il
# motore devono fermarsi nello stesso momento, altrimenti il gate continuerebbe
# a svegliare un motore che ha gia' smesso di riprovare.
MAX_COMPLETION_TRIES = 3
# Tetto dei tentativi di BACKFILL QUOTA (domini con sorgente companion, es.
# ncep_gfs013 <- ncep_gfs025): deve restare UGUALE a
# `forecast_v2_engine.QUOTA_BACKFILL_MAX_TRIES`. Finche' lo state dichiara
# `quota_missing_frames > 0` e i tentativi sono sotto il tetto il gate
# risveglia il workflow (`quota_backfill`), cosi' i frame rimasti senza quota
# (gfs025 in ritardo) vengono riempiti quando i 5 campi arrivano su S3.
MAX_QUOTA_BACKFILL_TRIES = 3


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


def decide_one(source, state, domain=None, timeout=20.0):
    """(go, reason) per UN dominio. Vedi la tabella nel docstring.

    `domain` serve solo al ramo ``completion``: quando `in-progress.json` non
    dichiara piu' frame dello state, il conteggio aggiornato si legge dal
    ``meta.json`` del run GIA' pubblicato (stesso schema, cresce in diretta).
    Senza `domain` il ramo si limita ai `valid_times` della sorgente (utile ai
    test puri, nessuna rete).
    """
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

    # --- BACKFILL QUOTA (domini con sorgente companion) --------------------
    try:
        _qmiss = int(state.get("quota_missing_frames") or 0)
    except (TypeError, ValueError):
        _qmiss = 0
    if _qmiss > 0:
        try:
            _qtries = int(state.get("quota_backfill_tries") or 0)
        except (TypeError, ValueError):
            _qtries = 0
        if _qtries < MAX_QUOTA_BACKFILL_TRIES:
            return True, "quota_backfill"
        return False, "quota_backfill_exhausted"

    # --- COMPLETAMENTO dello STESSO run -----------------------------------
    # Il difetto riparato: `same_run` guardava solo reference_time e
    # `source_completed`, quindi un run pubblicato a meta' restava tale per
    # sempre. Qui si guarda anche il NOSTRO state (frame/expected/complete).
    if not state_is_complete(state):
        tries = state_completion_tries(state)
        if tries >= MAX_COMPLETION_TRIES:
            return False, "completion_exhausted"
        published = state_frames(state)
        source_frames = len((source or {}).get("valid_times") or [])
        if source_frames > published:
            return True, "completion"
        if domain:
            meta, _err = fetch_json(run_meta_url(domain, lref), timeout=timeout)
            meta_frames = len((meta or {}).get("valid_times") or [])
            if meta_frames > published:
                return True, "completion"
    return False, "same_run"


def state_frames(state):
    """Frame che NOI abbiamo pubblicato per il run dello state (0 se ignoto)."""
    try:
        return int((state or {}).get("frames_published") or 0)
    except (TypeError, ValueError):
        return 0


def state_completion_tries(state):
    """Tentativi di completamento gia' spesi (0 se il campo manca)."""
    try:
        return int((state or {}).get("completion_tries") or 0)
    except (TypeError, ValueError):
        return 0


def state_is_complete(state):
    """True se lo state dichiara il run completo per NOI.

    Preferisce il campo esplicito ``complete`` (scritto dal motore); per gli
    state piu' vecchi ricade su ``frames_published >= expected_frames``. Senza
    nessuno dei due il run e' trattato come incompleto (conservativo: al
    massimo si paga una GET di ``meta.json``).
    """
    if not isinstance(state, dict):
        return False
    complete = state.get("complete")
    if complete is True:
        return True
    if complete is False:
        return False
    frames = state.get("frames_published")
    expected = state.get("expected_frames")
    try:
        return bool(frames is not None and expected is not None
                    and int(frames) >= int(expected))
    except (TypeError, ValueError):
        return False


def run_meta_url(domain, ref_time_iso):
    """URL del ``meta.json`` del run (cresce mentre la sorgente pubblica)."""
    d = parse_dt(ref_time_iso)
    if d is None:
        return ""
    return "%s/%s/%04d/%02d/%02d/%02d00Z/meta.json" % (
        SOURCE_BASE, source_domain(domain), d.year, d.month, d.day, d.hour)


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
            "%s/%s/in-progress.json" % (SOURCE_BASE, source_domain(domain)),
            timeout=timeout)
        state, st_err = fetch_json(
            state_url(repo, branch, domain, cache_buster), timeout=timeout)
        if s_err:
            go, reason = True, "source_unavailable"
        else:
            go, reason = decide_one(source, state, domain=domain, timeout=timeout)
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
            "state_complete": state_is_complete(state),
            "state_frames": (state or {}).get("frames_published"),
            "state_expected": (state or {}).get("expected_frames"),
            "completion_tries": state_completion_tries(state),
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
                    "source_valid_times", "state_frames", "state_expected",
                    "completion_tries"):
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
              "state=%s (completed=%s, %s/%s frame, complete=%s, tries=%s)"
              % (res["domain"], "true" if res["go"] else "false",
                 res["reason"], res["source_reference_time"],
                 res["source_completed"], res["source_valid_times"],
                 res["state_reference_time"], res["state_completed"],
                 res["state_frames"], res["state_expected"],
                 res["state_complete"], res["completion_tries"]))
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
