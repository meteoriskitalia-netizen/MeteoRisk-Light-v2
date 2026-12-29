#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine - nowcast_frame.py (1.3.1.24)

RUNNER LEGGERO DEL SOLO NOWCAST DEL CAMPO DI PIOGGIA (unico scrittore).

Perche' esiste
--------------
Il nowcast deve ripartire ad OGNI frame SRI (cadenza DPC 5 minuti). Il
workflow `radar-engine.yml` completo dura ~300-500 s (motore ~200-370 s di
cui `nowcast_field` ~150 s, 58% del motore MISURATO il 2026-12-19 sul run
50471483122): portarlo a 5 minuti satura il concurrency group `radar-history`
e accumula coda. Questo script esegue SOLO `nowcast_field.run` (stessi moduli,
stessa config, stesso downloader `fetch.fetch_frames` del motore) in un
workflow dedicato `nowcast-frame.yml`, lasciando `radar-engine.yml` a 10 min
per celle/track/strutture/phase2.

Cosa produce
------------
Gli stessi file del percorso del motore, scritti in `--out-dir` da
`nowcast_field.write_products`:
  nowcast.json, nowcast_coverage_mask.png, nowcast_lead*.webp,
  nowcast_clouds*.webp, nowcast_bg*.webp, nowcast_prob*.webp.
`nowcast_reliability.json` e `nowcast_verification.json` NON vengono
riscritti: sono letti dal checkout di main (out_dir) come fa il motore.

Ingressi (nessun secondo algoritmo)
-----------------------------------
- SRI: `fetch.fetch_frames(product="SRI", max_frames=FRAMES_WANTED)` con
  anchor live (clock.anchor_ms -> None -> findLastProductByType): ultimi 6
  fotogrammi disponibili, lo stesso fallback di `nowcast_field.fetch_sri_frames`.
  I raster sono messi in un bundle minimale nella STESSA forma del bundle DPC
  del motore (`{"entries": {slot_ms: {"sri": {"raster": rd}}}}`), cosi'
  `frames_origin` resta `dpc_bundle` e `compute()` trova il raster di griglia
  senza un secondo download.
- IR_108 (nuvole, contesto): scaricato da `nowcast_clouds.build` via
  `fetch.fetch_frames(product="IR_108")`, come nel percorso senza bundle.
- Punti NWP (`data/latest/meteorisk-points.json`), reliability, verification:
  file gia' presenti nel checkout di main.

Regole di degrado (dichiarate)
------------------------------
- Fetch SRI fallito o < 3 frame: `changed=false`, exit 0, NESSUN file
  toccato: un guasto di rete di un tick non deve cancellare il nowcast buono
  pubblicato (il motore, senza frame, uscirebbe prima; qui si conserva
  l'ultimo prodotto valido).
- Con >= 3 frame si pubblica l'esito di `nowcast_field.run` (anche
  `available:false` con motivo, es. `no_rain_in_latest_frame` o
  `motion_unavailable`: e' lo stesso contratto del motore).
- `--skip-if-unchanged`: se `nowcast.json` in out_dir e' `available:true` e
  `source_slot` >= slot dell'ultimo frame SRI scaricato, non si ricalcola
  (`changed=false`). Evita ricalcoli doppi quando piu' trigger arrivano sullo
  stesso frame.

GATE (--gate-only)
------------------
Modalita' SOLO stdlib (nessun numpy/rasterio): legge `nowcast.json` da main
via API GitHub (o da file con `--nowcast-json`) e l'ultimo slot SRI DPC, e
scrive `needed=true|false` in GITHUB_OUTPUT. `needed=false` solo se il
nowcast pubblicato e' `available:true` con `source_slot` uguale (o piu'
recente) allo slot SRI. Ogni errore di rete -> `needed=true` (fail-open: il
run successivo decide con i dati veri).
"""

import argparse
import datetime as _dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

# Eseguibile come script (`python scripts/radar_engine/nowcast_frame.py`):
# sys.path[0] e' scripts/radar_engine, serve scripts/ per `import radar_engine`.
_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS_DIR = os.path.dirname(_HERE)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

_UTC = _dt.timezone.utc
_ISO = "%Y-%m-%dT%H:%M:%SZ"
DPC_BASE = "https://radar-api.protezionecivile.it"
DPC_ORIGIN = "https://meteoriskitalia-netizen.github.io"
GITHUB_API = "https://api.github.com"
DEFAULT_REPO = "meteoriskitalia-netizen/MeteoRisk-Light-v2"
NOWCAST_REL = "data/radar/nowcast.json"
MIN_FRAMES = 3


def iso_from_ms(ms):
    return _dt.datetime.fromtimestamp(int(ms) / 1000.0, _UTC).strftime(_ISO)


def parse_iso_ms(value):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    txt = s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s
    dt = _dt.datetime.fromisoformat(txt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_UTC)
    return int(dt.timestamp() * 1000)


def _discover_sri_slot_via_s3(now_ms, max_age_min=120.0):
    """Fallback discovery slot SRI dal bucket webp DPC (stdlib-only).

    Delega a source_dpc.discover_latest_slot_via_s3: HEAD sul tile
    deterministico SRI/YYYY/MM/DD/HHMM/6/34/23/sri.webp (ListObjectsV2 sul
    bucket e' 403 AccessDenied, misurato 2026-12-29). Import locale: il gate
    --gate-only resta senza numpy/rasterio (source_dpc+models sono stdlib).
    """
    from radar_engine import source_dpc
    eff_age = 120.0 if max_age_min is None else max_age_min
    return source_dpc.discover_latest_slot_via_s3(
        "SRI", now_ms=now_ms, max_age_min=eff_age)


def latest_sri_slot_ms(api_base=None, origin=None, timeout_s=20,
                       max_age_min=120.0, retries=3, retry_wait_s=1.0,
                       now_ms=None, sleeper=None, s3_fallback=True):
    """Ultimo slot SRI pubblicato da DPC (findLastProductByType?type=SRI).

    2026-12-28 — CACHE STALE: la risposta DPC puo' arrivare dalla cache
    Akamai con un timestamp fermo a giorni prima (misurato 2026-12-15T06:00Z
    il 27/12 mentre lo slot reale era 21:50Z). Il gate then confrontava il
    nowcast pubblicato con quell'ancora vecchia e decideva needed=false
    (stallo di ~18 min misurato il 27/12 21:44->22:02). Qui si valida
    l'ancora contro l'orologio (solo freschezza, mai per inventare lo slot) e
    si ritenta con no-cache + cache-buster `&_=<epoch_ms>`.

    2026-12-29 — FALLBACK S3: se DOPO i retry l'API HTTP e' ancora stale o
    risponde 503 (misurato: ancora ferma a 2026-12-28T10:10Z, cache-buster ->
    Akamai 503), si cerca lo slot sul bucket webp DPC con HEAD sul tile
    deterministico (`_discover_sri_slot_via_s3`). Se nessuno slot fresco e'
    trovato ne' via HTTP ne' via S3 si solleva: il chiamante fa fail-open
    (needed=true). `s3_fallback=False` disattiva il fallback (test/replay).
    """
    base = (api_base or DPC_BASE).rstrip("/")
    attempts = max(1, int(retries))
    wait_s = max(0.0, float(retry_wait_s or 0.0))
    wait_fn = sleeper or time.sleep
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    last_err = None
    stale_err = None
    for attempt in range(attempts):
        url = base + "/findLastProductByType?type=SRI"
        if attempt:
            url += "&_=%d" % (now + attempt * 1000
                              + int(time.time() * 1000) % 1000)
        req = urllib.request.Request(url)
        req.add_header("Accept", "application/json")
        req.add_header("Cache-Control", "no-cache")
        req.add_header("Pragma", "no-cache")
        if origin:
            req.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
            items = (doc or {}).get("lastProducts") or []
            if not items:
                raise ValueError("no_product")
            raw = items[0].get("time")
            if raw is None:
                raise ValueError("missing_product_time")
            ms = int(raw)
        except Exception as exc:  # rete/parsing: ritenta, poi fail-open
            last_err = exc
            if attempt + 1 < attempts and wait_s > 0:
                wait_fn(wait_s * (attempt + 1))
            continue
        age_min = (now - ms) / 60000.0
        if max_age_min is not None and max_age_min > 0 and age_min > max_age_min:
            stale_err = ValueError(
                "stale_latest_product:age_min=%.1f" % age_min)
            last_err = stale_err
            if attempt + 1 < attempts and wait_s > 0:
                wait_fn(wait_s * (attempt + 1))
            continue
        return ms

    if s3_fallback:
        try:
            disc = _discover_sri_slot_via_s3(now, max_age_min=max_age_min)
        except Exception as s3_exc:
            parts = []
            if stale_err is not None:
                parts.append(str(stale_err))
            if last_err is not None and str(last_err) not in parts:
                parts.append(str(last_err))
            if not parts:
                parts.append("latest_sri_slot_unavailable")
            parts.append("s3_fallback:%s" % s3_exc)
            raise ValueError(" | ".join(parts))
        lm = disc.get("last_modified_ms")
        print("[INFO] latest_sri_slot_ms: slot %s from s3_tile_probe "
              "(source: s3_tile_probe, reason: %s, probes=%s, "
              "last_modified=%s)"
              % (iso_from_ms(disc["time_ms"]),
                 "http_stale" if stale_err is not None else "http_error",
                 disc.get("probes"),
                 iso_from_ms(lm) if lm is not None else "n/a"))
        return int(disc["time_ms"])

    parts = []
    if stale_err is not None:
        parts.append(str(stale_err))
    if last_err is not None and str(last_err) not in parts:
        parts.append(str(last_err))
    raise ValueError(" | ".join(parts) if parts
                     else "latest_sri_slot_unavailable")


def gate_decision(published, latest_slot_ms):
    """(needed, reason) confrontando nowcast pubblicato e ultimo slot SRI."""
    if not isinstance(published, dict):
        return True, "published_missing"
    if not published.get("available"):
        return True, "published_unavailable:%s" % (
            published.get("null_reason") or "unknown")
    src = published.get("source_slot")
    if not src:
        return True, "published_without_source_slot"
    try:
        src_ms = parse_iso_ms(src)
    except (TypeError, ValueError):
        return True, "published_slot_unparseable"
    if src_ms is None:
        return True, "published_without_source_slot"
    if int(src_ms) >= int(latest_slot_ms):
        return False, "same_or_newer_slot"
    return True, "new_sri_slot"


def fetch_published_github(repo=DEFAULT_REPO, ref="main", path=NOWCAST_REL,
                           token=None, timeout_s=20):
    """nowcast.json da main via Contents API (nessuna cache CDN). None se 404."""
    url = "%s/repos/%s/contents/%s?ref=%s" % (
        GITHUB_API, repo, path, ref)
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github.raw+json")
    req.add_header("User-Agent", "meteorisk-nowcast-frame")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8")
        return json.loads(raw)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def read_published_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_github_output(values):
    out = os.environ.get("GITHUB_OUTPUT")
    lines = []
    for key, value in values.items():
        sval = "" if value is None else str(value)
        sval = sval.replace("\n", " ").replace("\r", " ")
        lines.append("%s=%s" % (key, sval))
        print("[OUTPUT] %s=%s" % (key, sval))
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            for line in lines:
                fh.write(line + "\n")


def _gate(args):
    token = (os.environ.get("GH_TOKEN")
             or os.environ.get("GITHUB_TOKEN"))
    if args.nowcast_json:
        published = read_published_file(args.nowcast_json)
    else:
        try:
            published = fetch_published_github(
                repo=args.repo, ref=args.ref, token=token)
        except Exception as exc:
            print("[WARN] gate: nowcast.json non leggibile (%s): needed=true"
                  % exc)
            published = None
    try:
        latest_ms = latest_sri_slot_ms(
            api_base=args.dpc_base, origin=args.dpc_origin)
    except Exception as exc:
        print("[WARN] gate: DPC findLastProductByType SRI fallito (%s): "
              "needed=true" % exc)
        write_github_output({"needed": "true", "gate_reason": "dpc_error",
                             "latest_sri_slot": ""})
        return 0
    needed, reason = gate_decision(published, latest_ms)
    pub_slot = (published or {}).get("source_slot") if isinstance(published, dict) else None
    print("[INFO] gate: latest_sri_slot=%s published_source_slot=%s "
          "available=%s -> needed=%s (%s)" % (
              iso_from_ms(latest_ms), pub_slot,
              (published or {}).get("available") if isinstance(published, dict) else None,
              "true" if needed else "false", reason))
    write_github_output({
        "needed": "true" if needed else "false",
        "gate_reason": reason,
        "latest_sri_slot": iso_from_ms(latest_ms),
        "published_source_slot": pub_slot or "",
    })
    return 0


def _bundle_from_rasters(rasters):
    """Bundle minimale con la stessa forma di bundle.dpc_bundle del motore."""
    class _Bundle(object):
        pass

    bundle = _Bundle()
    bundle.dpc_bundle = {"entries": {
        int(rd.time_ms): {"sri": {"raster": rd}} for rd in rasters}}
    bundle.warnings = []
    return bundle


def _run(args):
    from radar_engine import clock as clock_mod
    from radar_engine import fetch as fetch_mod
    from radar_engine import nowcast_field as nf
    from radar_engine.config import load_config

    t0 = time.time()
    config = load_config(args.config)
    clock = clock_mod.Clock.live()
    clock_mod.inject(config, clock)
    out_dir = os.path.abspath(args.out_dir or config["output"]["out_dir"])
    os.makedirs(out_dir, exist_ok=True)

    period_s = int((config.get("source") or {}).get("period_s") or 300)
    t_fetch = time.time()
    try:
        rasters, fwarn, _ts = fetch_mod.fetch_frames(
            config, product="SRI", max_frames=nf.FRAMES_WANTED,
            anchor_ms=clock.anchor_ms(period_s))
    except Exception as exc:
        print("[WARN] nowcast_frame: fetch SRI fallito (%s: %s): nowcast "
              "pubblicato NON toccato" % (exc.__class__.__name__, exc))
        write_github_output({"changed": "false", "reason": "sri_fetch_failed",
                             "slot": "", "available": ""})
        return 0
    fetch_s = time.time() - t_fetch
    warnings = [w for w in (fwarn or []) if w]
    if len(rasters) < MIN_FRAMES:
        print("[WARN] nowcast_frame: %d frame SRI (<%d): nowcast pubblicato "
              "NON toccato (warning: %s)" % (
                  len(rasters), MIN_FRAMES, "; ".join(warnings[:5])))
        write_github_output({"changed": "false", "reason": "sri_frames_lt_3",
                             "slot": "", "available": ""})
        return 0
    latest_ms = int(rasters[-1].time_ms)
    latest_iso = iso_from_ms(latest_ms)

    if args.skip_if_unchanged:
        published = read_published_file(os.path.join(out_dir, "nowcast.json"))
        needed, reason = gate_decision(published, latest_ms)
        if not needed:
            print("[INFO] nowcast_frame: slot SRI %s gia' pubblicato "
                  "(source_slot=%s): nessun ricalcolo (%s)" % (
                      latest_iso, published.get("source_slot"), reason))
            write_github_output({
                "changed": "false", "reason": reason, "slot": latest_iso,
                "available": str(bool(published.get("available")))})
            return 0

    bundle = _bundle_from_rasters(rasters)
    bundle.warnings.extend(warnings)
    t_compute = time.time()
    payload = nf.run(bundle, config, out_dir, clock=clock,
                     warnings=bundle.warnings)
    compute_s = time.time() - t_compute
    changed = True
    print("[INFO] nowcast_frame: slot=%s available=%s null_reason=%s "
          "frames=%s frames_origin=%s leads=%d fetch_s=%.1f compute_s=%.1f "
          "total_s=%.1f" % (
              payload.get("source_slot"), payload.get("available"),
              payload.get("null_reason"), payload.get("frames_used"),
              payload.get("frames_origin"), len(payload.get("leads") or []),
              fetch_s, compute_s, time.time() - t0))
    for w in (bundle.warnings or [])[:12]:
        print("[WARN] %s" % w)
    # controllo minimo di integrita' del JSON scritto
    try:
        with open(os.path.join(out_dir, "nowcast.json"), encoding="utf-8") as fh:
            on_disk = json.load(fh)
        if on_disk.get("source_slot") != payload.get("source_slot"):
            raise ValueError("source_slot mismatch")
    except Exception as exc:
        print("[ERROR] nowcast.json scritto ma non rileggibile (%s)" % exc)
        write_github_output({"changed": "false", "reason": "json_check_failed",
                             "slot": latest_iso, "available": ""})
        return 1
    write_github_output({
        "changed": "true" if changed else "false",
        "reason": "computed",
        "slot": payload.get("source_slot") or latest_iso,
        "available": str(bool(payload.get("available"))),
        "compute_s": "%.1f" % compute_s,
        "fetch_s": "%.1f" % fetch_s,
    })
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Nowcast frame-only runner (radar_engine.nowcast_field)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--skip-if-unchanged", action="store_true",
                    help="non ricalcola se nowcast.json ha gia' questo slot")
    ap.add_argument("--gate-only", action="store_true",
                    help="solo confronto slot (stdlib): needed=true|false")
    ap.add_argument("--nowcast-json", default=None,
                    help="(gate) file locale invece dell'API GitHub")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY")
                    or DEFAULT_REPO)
    ap.add_argument("--ref", default="main")
    ap.add_argument("--dpc-base", default=DPC_BASE)
    ap.add_argument("--dpc-origin", default=DPC_ORIGIN)
    args = ap.parse_args(argv)
    if args.gate_only:
        return _gate(args)
    return _run(args)


if __name__ == "__main__":
    sys.exit(main())
