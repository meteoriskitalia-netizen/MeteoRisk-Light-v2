#!/usr/bin/env python3
"""PROBE LEGGERO: c'e' un run nuovo da elaborare? (nessun frame scaricato)

Perche' esiste
--------------
Il trigger delle mappe non puo' essere "ogni 10 minuti lancia il motore": un
`dwd_icon_eu` completo costa ~30 minuti di download+render. Questo modulo
risponde alla sola domanda "c'e' lavoro nuovo?" con **1-2 richieste HTTP per
dominio** e nessuna dipendenza oltre la stdlib, cosi' il job di controllo dura
~20 secondi anche quando non c'e' nulla da fare.

Cosa NON fa
-----------
Non decide il run da pubblicare: quello lo ridecide il motore
(`forecast_v2_engine.py`, `discover_partial_run`/`completion_probe`) a ogni
run. Il probe e' un FILTRO, non una fonte di verita': se sbaglia per eccesso si
paga un run in piu' (che andra' in NO-OP), se sbaglia per difetto si perde un
ciclo. Per questo ogni errore di rete vale "needed=true" (fail-open).

Le due condizioni che rendono "necessario" un run
-------------------------------------------------
1. `new_run`      : la sorgente ha un `reference_time` piu' recente del nostro.
2. `completion`    : STESSO `reference_time`, ma la sorgente offre adesso PIU'
                     frame di quelli che abbiamo pubblicato. Serve perche'
                     `discover_partial_run` accetta solo reference_time
                     strettamente piu' nuovi: senza questo, un run pubblicato a
                     meta' non si completa MAI (caso reale: ECMWF 12Z del
                     2026-11-30 fermo a 50/85 frame per ~9 ore).

Uso
---
    python scripts/forecast_v2/probe_fm2.py --domains ecmwf_ifs025 --out data/fm2 \
        --github-output "$GITHUB_OUTPUT"

Scrive su stdout un JSON e, con `--github-output`, le chiavi `needed`,
`domains` (JSON array dei domini che richiedono lavoro) e `reason`.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request

LOG = "[probe]"
S3_HOST = "https://openmeteo.s3.amazonaws.com"
S3_BASE = S3_HOST + "/data_spatial"
S3_LIST_PREFIX = "data_spatial"

_RE_LIST_KEY = re.compile(r"<Key>([^<]*)</Key>", re.DOTALL)
_RE_LIST_PREFIX = re.compile(r"<CommonPrefixes>\s*<Prefix>([^<]*)</Prefix>", re.DOTALL)
_RE_RUN_DIR = re.compile(r"^(\d{2})00Z$")

# Quanti giorni indietro guardare nel listing. 2 = oggi + ieri: un run non
# pubblicato da 48 h non e' un ritardo, e' un guasto dichiarato altrove.
PROBE_DAYS = 2


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _urlopen(url: str, timeout: float = 20.0):
    req = urllib.request.Request(url, headers={
        "User-Agent": "MeteoRisk-Light-v2-probe/1.0",
        "Accept": "application/json, application/xml",
    })
    return urllib.request.urlopen(req, timeout=timeout)


def http_read_json(url: str):
    """Ritorna (payload, errore). Nessuna eccezione propagata."""
    try:
        with _urlopen(url) as r:
            return json.loads(r.read().decode("utf-8", "replace")), None
    except Exception as exc:  # noqa: BLE001 - il probe non deve mai esplodere
        return None, exc


def s3_manifest_url(domain: str) -> str:
    return "%s/%s/latest.json" % (S3_BASE, domain)


def s3_in_progress_url(domain: str) -> str:
    return "%s/%s/in-progress.json" % (S3_BASE, domain)


def s3_run_meta_url(domain: str, ref_time_iso: str) -> str:
    d = parse_iso(ref_time_iso)
    return "%s/%s/%04d/%02d/%02d/%02d00Z/meta.json" % (
        S3_BASE, domain, d.year, d.month, d.day, d.hour)


def parse_iso(text: str) -> _dt.datetime:
    s = (text or "").strip().replace("Z", "+00:00")
    dt = _dt.datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc)


def s3_list_prefix(prefix: str, delimiter: str = "/"):
    """ListObjectsV2 anonimo. Ritorna (keys, prefixes, errore)."""
    url = "%s/?list-type=2&prefix=%s" % (
        S3_HOST, urllib.parse.quote(prefix, safe=""))
    if delimiter:
        url += "&delimiter=%s" % urllib.parse.quote(delimiter, safe="")
    try:
        with _urlopen(url) as r:
            body = r.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return None, None, exc
    return (list(_RE_LIST_KEY.findall(body)),
            list(_RE_LIST_PREFIX.findall(body)), None)


def load_published(out_root: str, domain: str):
    """Nostro `latest.json` pubblicato sul branch dati (None se assente)."""
    path = os.path.join(os.path.abspath(out_root), domain, "latest.json")
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            payload = json.load(fh)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _candidate(payload, source: str, url: str):
    if not isinstance(payload, dict):
        return None
    ref = payload.get("reference_time")
    valid = payload.get("valid_times") or []
    if not ref or not valid:
        return None
    try:
        parse_iso(ref)
    except (ValueError, TypeError):
        return None
    return {
        "source": source,
        "url": url,
        "reference_time": ref,
        "valid_times": sorted({str(v) for v in valid}),
        "completed": payload.get("completed"),
    }


def discover_newer(domain: str, published_ref):
    """Run STRETTAMENTE piu' nuovo del nostro (stessa regola del motore).

    OTTIMIZZAZIONE (misurata il 2026-12-01): la prima versione leggeva il
    `meta.json` di OGNI run del giorno per confrontarlo, 11 richieste per
    dominio anche quando non c'era nulla di nuovo (55 s su 7 domini). Il
    `reference_time` e' GIA' nel nome della directory `<HH>00Z/`: si confronta
    quello e si legge il `meta.json` SOLO per il primo run piu' nuovo. Inoltre
    ieri si guarda solo se oggi non ha NESSUN run: con l'ordinamento
    decrescente, se il piu' recente di oggi non e' piu' nuovo del nostro,
    nessun run di ieri puo' esserlo.
    """
    latest_ref = published_ref
    url = s3_in_progress_url(domain)
    payload, _err = http_read_json(url)
    cand = _candidate(payload, "in-progress.json", url)
    if cand and (_is_newer(cand["reference_time"], latest_ref)):
        return cand

    now = _dt.datetime.now(_dt.timezone.utc)
    for back in range(PROBE_DAYS):
        day = now - _dt.timedelta(days=back)
        prefix = "%s/%s/%04d/%02d/%02d/" % (
            S3_LIST_PREFIX, domain, day.year, day.month, day.day)
        _keys, prefixes, err = s3_list_prefix(prefix, "/")
        if err is not None:
            continue
        runs = []
        for p in (prefixes or []):
            name = p.rstrip("/").rsplit("/", 1)[-1]
            if _RE_RUN_DIR.match(name):
                runs.append(name)
        if not runs:
            # Giorno senza run (inizio giornata / sorgente ferma): si guarda ieri.
            continue
        for name in sorted(runs, reverse=True):
            ref = "%04d-%02d-%02dT%s:%s:00Z" % (
                day.year, day.month, day.day, name[:2], name[2:4])
            if not _is_newer(ref, latest_ref):
                # Ordinati dal piu' recente: qui e in poi sono tutti <= nostro.
                break
            meta_url = s3_run_meta_url(domain, ref)
            payload, _err = http_read_json(meta_url)
            cand = _candidate(payload, "prefix-listing+meta.json", meta_url)
            if cand:
                return cand
        # C'e' almeno un run oggi: ieri non puo' essere piu' nuovo.
        break
    return None


def _is_newer(ref, latest_ref) -> bool:
    if not ref:
        return False
    if not latest_ref:
        return True
    try:
        return parse_iso(ref) > parse_iso(latest_ref)
    except (ValueError, TypeError):
        return False


def completion_needed(domain: str, published):
    """Il run pubblicato e' INCOMPLETO e la sorgente ne offre di piu'?

    Stessa regola del motore, con lo stesso tetto: massimo `MAX_COMPLETION_TRIES`
    tentativi, poi si smette (un run che la sorgente non completa non deve far
    ripartire il motore a ogni poll).
    """
    if not published:
        return None
    ref = published.get("reference_time")
    if not ref:
        return None
    if int(published.get("completion_tries") or 0) >= MAX_COMPLETION_TRIES:
        return None
    url = s3_run_meta_url(domain, ref)
    payload, _err = http_read_json(url)
    cand = _candidate(payload, "meta.json(same-run)", url)
    if not cand:
        return None
    have = {str(v) for v in (published.get("valid_times") or [])}
    if len(cand["valid_times"]) <= len(have):
        return None
    return cand


# Deve restare UGUALE a quello del motore (forecast_v2_engine.MAX_COMPLETION_TRIES).
MAX_COMPLETION_TRIES = 3


def probe_domain(domain: str, out_root: str) -> dict:
    published = load_published(out_root, domain)
    row = {
        "domain": domain,
        "needed": False,
        "reason": "up-to-date",
        "published_reference_time": (published or {}).get("reference_time"),
        "published_frames": len((published or {}).get("frames") or []),
        "source_reference_time": None,
        "source_frames": None,
    }
    try:
        cand = discover_newer(domain, row["published_reference_time"])
        if cand:
            row.update(needed=True, reason="new_run",
                       source_reference_time=cand["reference_time"],
                       source_frames=len(cand["valid_times"]))
            return row
        comp = completion_needed(domain, published)
        if comp:
            row.update(needed=True, reason="completion",
                       source_reference_time=comp["reference_time"],
                       source_frames=len(comp["valid_times"]))
    except Exception as exc:  # noqa: BLE001 - fail-open: meglio un run in piu'
        row.update(needed=True, reason="probe_error:%s" % exc)
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Probe leggero dei run Open-Meteo.")
    ap.add_argument("--domains", nargs="+", required=True)
    ap.add_argument("--out", default="data/fm2",
                    help="radice dei nostri manifest pubblicati (<out>/<dominio>/latest.json)")
    ap.add_argument("--probe-out", default="", help="scrive il JSON anche su file")
    ap.add_argument("--github-output", default="",
                    help="file $GITHUB_OUTPUT su cui emettere needed/domains/reason")
    args = ap.parse_args(argv)

    rows = [probe_domain(d, args.out) for d in args.domains]
    needed = [r["domain"] for r in rows if r["needed"]]
    payload = {
        "probe": True,
        "checked_at": _now_iso(),
        "needed": bool(needed),
        "needed_domains": needed,
        "domains": rows,
    }

    print("%s needed=%s  %s" % (
        LOG, "true" if needed else "false",
        ", ".join("%s=%s%s" % (
            r["domain"], r["reason"],
            "/%s" % r["source_reference_time"] if r["source_reference_time"] else "")
            for r in rows)))
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    if args.probe_out:
        tmp = args.probe_out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, args.probe_out)
    if args.github_output:
        with open(args.github_output, "a", encoding="utf-8") as fh:
            fh.write("needed=%s\n" % ("true" if needed else "false"))
            fh.write("domains=%s\n" % json.dumps(needed))
            fh.write("reason=%s\n" % ",".join(
                "%s:%s" % (r["domain"], r["reason"]) for r in rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
