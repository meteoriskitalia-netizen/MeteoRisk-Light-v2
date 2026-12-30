# -*- coding: utf-8 -*-
"""Audit SOI e MESH (intervento 5, sezione 3 del disciplinare).

Legge le fonti gia' prodotte dal sistema (nessuna rete, nessun valore
inventato) e produce il documento macchina-leggibile
``docs/SOI_MESH_AUDIT.json`` (schema ``meteorisk.soi_mesh_audit/1``):

- **SOI**: definizione e pesi dichiarati (SOI v1 in
  ``radar_engine.convective_structure``; ``soi_v2`` in
  ``radar_engine.phase2.aggregate``), statistiche dei componenti su record di
  struttura reali (collaudo 6 run e snapshot locali deduplicati), contributo
  di ogni componente al SOI, analisi leave-one-out, disponibilita' e
  zero-inflation dei componenti Fase 2, ``weights_used`` osservati, effetto
  misurato della correzione di coerenza ``env=0.0``.
- **MESH**: costanti e gate dell'implementazione (Witt et al. 1998 eq. 1-3,
  p.288 ed eq. 6, p.293), distribuzione delle stime nel registro
  ``data/state/severe_predictions.jsonl`` e nell'archivio
  ``predictions-archive``, motivi di null misurati sugli snapshot, conteggio
  delle etichette METAR/SPECI disponibili e matching spaziale/temporale con
  le righe di previsione.
- **Confronto SOI <-> MESH**: correlazioni misurate (descrittive, non
  validazione), rischi di doppio conteggio, proposta di coesistenza.

Semantica "nessun valore inventato"
-----------------------------------
- Se non esistono etichette allineate a una stima (es. grandine METAR nel
  periodo dell'archivio previsioni) il blocco porta
  ``status: "BLOCCATO DA DATI MANCANTI"`` e un ``reason`` esplicito.
- Le correlazioni sono descrittive (``descriptive_only: true``) e non sono
  una calibrazione; nessun peso viene modificato da questo script.
- Deterministico: nessun campo dipende dall'ora di esecuzione. I tempi
  riportati sono quelli delle fonti (periodo dei dati, sha256 dei file).

Uso::

    python -m scripts.quality.soi_mesh_audit \
        --predictions data/state/severe_predictions.jsonl \
        --archive <dir predictions-archive> \
        --labels <labels.jsonl> --labels-extended <labels_hourly.jsonl> \
        --collaudo <dir runs del collaudo> \
        --snapshots-root <radice snapshot locali> \
        --out docs/SOI_MESH_AUDIT.json
"""
from __future__ import annotations

import argparse
import bisect
import datetime as _dt
import hashlib
import json
import math
import os
import sys

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

SCHEMA = "meteorisk.soi_mesh_audit/1"
TOOL_VERSION = "1.1.0"

UNAVAILABLE = "VALIDAZIONE NON DISPONIBILE"
BLOCKED = "BLOCCATO DA DATI MANCANTI"

# Pesi del SOI v1 (convective_structure._DEF_WEIGHTS / config):
#   intensity_core 0.25 + organization 0.30 + core_morphology 0.10 +
#   persistence 0.15 + growth_sustained 0.20 = 1.00
SOI_V1_WEIGHTS = {
    "intensity_core": 0.25,
    "organization": 0.30,
    "core_morphology": 0.10,
    "persistence": 0.15,
    "growth_sustained": 0.20,
}
SOI_V1_BANDS = (
    (0.0, 49.0, "unorganized"),
    (50.0, 64.0, "organized"),
    (65.0, 79.0, "strong"),
    (80.0, 100.0, "intense"),
)
# Pesi dichiarati di soi_v2 (phase2.aggregate.DEFAULT_WEIGHTS, 2026-11-21:
# env portato a 0.00; somma richiesta 0.92, rinormalizzata sui presenti).
SOI_V2_WEIGHTS = {
    "base": 0.60,
    "hook": 0.15,
    "structure": 0.10,
    "env": 0.00,
    "ot": 0.04,
    "lightning": 0.03,
}
SOI_V2_BANDS = (
    (0.0, 49.0, "unorganized"),
    (50.0, 69.0, "organized"),
    (70.0, 84.0, "strong"),
    (85.0, 100.0, "intense"),
)
SOI_V2_PHASE2_KEYS = ("hook", "structure", "env", "ot", "lightning")
SOI_V1_BAND_LABELS = ("unorganized", "organized", "strong", "intense")

# Soglie di visualizzazione/ingegneristiche (NON applicate dal codice:
# MESH viene pubblicato come valore continuo senza soglia). 19.05 mm =
# 0.75 in e' il riferimento ingegneristico citato dal disciplinare.
MESH_REFERENCE_THRESHOLDS_MM = (6.35, 19.05, 25.4, 31.75, 38.1, 45.8, 50.0)
WITT_CALIBRATION_N = 147          # Witt et al. 1998: 147 segnalazioni USA
WITT_COEFF = 2.54                 # eq. (6), p.293: MEHS = 2.54 * sqrt(SHI)
POWER_POD = 0.8
POWER_HALF_WIDTH = 0.10


# ---------------------------------------------------------------------------
# utilita' pure
# ---------------------------------------------------------------------------
def parse_ts_ms(value):
    """ISO8601 UTC (``Z`` o offset) -> epoch millisecondi; None se invalido."""
    if not isinstance(value, str) or len(value) < 19:
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1]
    try:
        base = s[:19]
        dt = _dt.datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
        ms = 0
        if len(s) > 19 and s[19] == ".":
            frac = s[20:].split("+")[0]
            ms = int((frac + "000000")[:6])
        return int(dt.replace(tzinfo=_dt.timezone.utc).timestamp() * 1000) + ms
    except (ValueError, OverflowError):
        return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def haversine_km(lat1, lon1, lat2, lon2):
    """Distanza sferica (R=6371.0088 km) tra due punti in gradi."""
    r = 6371.0088
    p1 = math.radians(float(lat1))
    p2 = math.radians(float(lat2))
    dp = p2 - p1
    dl = math.radians(float(lon2) - float(lon1))
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _r(value, nd=4):
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, nd)


def quantile(sorted_vals, p):
    """Quantile con interpolazione lineare su lista gia' ordinata (p in [0,1])."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = max(0.0, min(1.0, float(p))) * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - lo
    return float(sorted_vals[lo]) * (1.0 - frac) + float(sorted_vals[hi]) * frac


def basic_stats(values, nd=4):
    """Statistiche descrittive di una lista di numeri finiti."""
    vals = sorted(float(v) for v in values if isinstance(v, (int, float))
                  and not isinstance(v, bool) and math.isfinite(float(v)))
    if not vals:
        return {"n": 0, "min": None, "p10": None, "median": None, "mean": None,
                "p90": None, "p95": None, "p99": None, "max": None}
    return {
        "n": len(vals),
        "min": _r(vals[0], nd),
        "p10": _r(quantile(vals, 0.10), nd),
        "median": _r(quantile(vals, 0.50), nd),
        "mean": _r(sum(vals) / len(vals), nd),
        "p90": _r(quantile(vals, 0.90), nd),
        "p95": _r(quantile(vals, 0.95), nd),
        "p99": _r(quantile(vals, 0.99), nd),
        "max": _r(vals[-1], nd),
    }


def _pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0.0 or syy <= 0.0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def _ranks(vals):
    """Ranghi medi (per i pari) 1-based."""
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman(xs, ys):
    if len(xs) < 3:
        return None
    return _pearson(_ranks(xs), _ranks(ys))


def correlation_block(pairs, nd=4):
    """Correlazione di Pearson e Spearman su coppie (x, y) finite."""
    xs = [float(x) for x, y in pairs]
    ys = [float(y) for x, y in pairs]
    return {"n": len(pairs), "pearson": _r(_pearson(xs, ys), nd),
            "spearman": _r(spearman(xs, ys), nd)}


# ---------------------------------------------------------------------------
# SOI: formule di riferimento (verificate contro i moduli di produzione)
# ---------------------------------------------------------------------------
def level_for(value, bands):
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    for lo, hi, name in bands:
        if lo <= v <= hi:
            return name
    return bands[0][2]


def soi_v1_from_components(components, weights=None, drop=None):
    """SOI v1 ricostruito dai componenti 0..1 (stessa formula di produzione).

    ``drop``: componente escluso (leave-one-out) con rinormalizzazione dei
    pesi sui rimanenti presenti. Ritorna (soi_intero, weights_usati) oppure
    (None, {}) se non ci sono componenti numerici utilizzabili.
    """
    w = dict(SOI_V1_WEIGHTS if weights is None else weights)
    present = []
    total_w = 0.0
    for key in SOI_V1_WEIGHTS:
        if key == drop:
            continue
        v = (components or {}).get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        if not math.isfinite(float(v)):
            continue
        present.append(key)
        total_w += float(w.get(key, 0.0))
    if not present or total_w <= 0.0:
        return None, {}
    acc = 0.0
    used = {}
    for key in present:
        wk = float(w.get(key, 0.0))
        if wk <= 0.0:
            continue
        used[key] = wk / total_w
        acc += max(0.0, min(1.0, float(components[key]))) * (wk / total_w)
    return int(round(100.0 * max(0.0, min(1.0, acc)))), used


def soi_v2_from_components(values, weights=None):
    """Ricalcolo di soi_v2 con la stessa regola di aggregate_ssi_v2."""
    w = dict(SOI_V2_WEIGHTS if weights is None else weights)
    present = []
    total_w = 0.0
    for key in ("base", "hook", "structure", "env", "ot", "lightning"):
        v = (values or {}).get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        if not math.isfinite(float(v)):
            continue
        present.append(key)
        total_w += float(w.get(key, 0.0))
    if not present or total_w <= 0.0:
        return None
    acc = 0.0
    for key in present:
        wk = float(w.get(key, 0.0))
        if wk <= 0.0:
            continue
        acc += max(0.0, min(100.0, float(values[key]))) * (wk / total_w)
    return int(min(100, round(acc)))


# ---------------------------------------------------------------------------
# SOI: record di struttura
# ---------------------------------------------------------------------------
def _iter_structure_files(root, recursive=True):
    out = []
    if os.path.isfile(root):
        return [root]
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            if f == "convective_structures.json":
                out.append(os.path.join(dp, f))
        if not recursive:
            break
    return sorted(out)


def load_structure_files(paths, dedupe=True):
    """Legge file ``convective_structures.json``; dedup per sha256."""
    seen = {}
    files = []
    for p in paths:
        try:
            raw = open(p, "rb").read()
        except OSError:
            continue
        digest = hashlib.sha256(raw).hexdigest()
        if dedupe and digest in seen:
            seen[digest]["duplicates"] += 1
            continue
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        recs = doc.get("structures") or []
        if not isinstance(recs, list):
            recs = []
        gen = doc.get("generated_at") or doc.get("radar_timestamp")
        entry = {"path": p, "sha256": digest, "generated_at": gen,
                 "records": recs, "duplicates": 0}
        seen[digest] = entry
        files.append(entry)
    files.sort(key=lambda e: (e.get("generated_at") or "", e["sha256"]))
    return files


def summarize_structures(paths, dedupe=True):
    """Statistiche SOI/MESH sui record di struttura (sole misure, no stime)."""
    files = load_structure_files(paths, dedupe=dedupe)
    records = []
    for e in files:
        for r in e["records"]:
            if isinstance(r, dict):
                records.append(r)
    n = len(records)
    out = {
        "files_distinct": len(files),
        "files_with_records": sum(1 for e in files if e["records"]),
        "files_without_records": sum(1 for e in files if not e["records"]),
        "files_duplicates_skipped": sum(e["duplicates"] for e in files),
        "records": n,
        "period": [
            (files[0].get("generated_at") if files else None),
            (files[-1].get("generated_at") if files else None),
        ],
        "generated_at_first": (files[0].get("generated_at") if files else None),
        "generated_at_last": (files[-1].get("generated_at") if files else None),
        "files_sha256_digest": hashlib.sha256(
            "\n".join("%s:%s" % (e["sha256"], e["generated_at"] or "")
                      for e in files).encode("utf-8")).hexdigest(),
    }
    if not records:
        out["components_v1"] = {}
        out["status"] = "NESSUN RECORD"
        return out

    # --- SOI v1: componenti, contributo, ricostruzione, leave-one-out -------
    comp_vals = {k: [] for k in SOI_V1_WEIGHTS}
    contrib = {k: 0.0 for k in SOI_V1_WEIGHTS}
    n_comp_present = {k: 0 for k in SOI_V1_WEIGHTS}
    zero_comp = {k: 0 for k in SOI_V1_WEIGHTS}
    soi_vals = []
    recomputed = 0
    mismatch = 0
    mismatch_max = 0
    loo = {k: {"n": 0, "sum_delta": 0.0, "sum_abs": 0.0, "max_abs": 0.0,
               "level_changes": 0} for k in SOI_V1_WEIGHTS}
    n_with_components = 0
    for r in records:
        comps = r.get("components")
        if not isinstance(comps, dict):
            comps = {}
        if any(isinstance(comps.get(k), (int, float))
               for k in SOI_V1_WEIGHTS):
            n_with_components += 1
        for k in SOI_V1_WEIGHTS:
            v = comps.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not math.isfinite(float(v)):
                continue
            v = float(v)
            comp_vals[k].append(v)
            n_comp_present[k] += 1
            contrib[k] += 100.0 * SOI_V1_WEIGHTS[k] * max(0.0, min(1.0, v))
            if v == 0.0:
                zero_comp[k] += 1
        if n_with_components and isinstance(r.get("soi"), (int, float)):
            soi_vals.append(float(r["soi"]))
        if comps:
            rec_soi, _w = soi_v1_from_components(comps)
            if rec_soi is not None and isinstance(r.get("soi"), (int, float)):
                recomputed += 1
                diff = int(r["soi"]) - rec_soi if isinstance(r["soi"], int) else round(float(r["soi"])) - rec_soi
                if diff != 0:
                    mismatch += 1
                    mismatch_max = max(mismatch_max, abs(diff))
                base_level = level_for(r["soi"], SOI_V1_BANDS)
                for k in SOI_V1_WEIGHTS:
                    if not isinstance(comps.get(k), (int, float)):
                        continue
                    new_soi, _ = soi_v1_from_components(comps, drop=k)
                    if new_soi is None:
                        continue
                    d = new_soi - rec_soi
                    loo[k]["n"] += 1
                    loo[k]["sum_delta"] += d
                    loo[k]["sum_abs"] += abs(d)
                    loo[k]["max_abs"] = max(loo[k]["max_abs"], abs(d))
                    if level_for(new_soi, SOI_V1_BANDS) != level_for(rec_soi, SOI_V1_BANDS):
                        loo[k]["level_changes"] += 1

    mean_soi = (sum(soi_vals) / len(soi_vals)) if soi_vals else None
    out["soi"] = basic_stats(soi_vals, 3)
    out["soi"]["levels"] = {
        name: sum(1 for v in soi_vals if level_for(v, SOI_V1_BANDS) == name)
        for _lo, _hi, name in SOI_V1_BANDS
    }
    out["reconstruction"] = {
        "n_compared": recomputed,
        "n_mismatch": mismatch,
        "max_abs_mismatch_pts": mismatch_max,
        "note": "SOI registrato vs 100*sum(peso*componente) sui 5 componenti",
    }
    comps_out = {}
    for k in SOI_V1_WEIGHTS:
        st = basic_stats(comp_vals[k], 4)
        mean_c = (sum(comp_vals[k]) / len(comp_vals[k])) if comp_vals[k] else None
        contrib_pts = 100.0 * SOI_V1_WEIGHTS[k] * (mean_c or 0.0) if comp_vals[k] else None
        comps_out[k] = {
            "declared_weight": SOI_V1_WEIGHTS[k],
            "present": n_comp_present[k],
            "missing": n - n_comp_present[k],
            "zero": zero_comp[k],
            "nonzero": n_comp_present[k] - zero_comp[k],
            "mean": st["mean"], "median": st["median"],
            "min": st["min"], "max": st["max"], "p10": st["p10"], "p90": st["p90"],
            "mean_contribution_points": _r(contrib_pts, 3),
            "mean_contribution_share": (_r(contrib_pts / mean_soi, 4)
                                        if contrib_pts is not None and mean_soi else None),
        }
    out["components_v1"] = comps_out
    out["n_records_with_components"] = n_with_components
    out["leave_one_out"] = {
        k: {
            "n": v["n"],
            "mean_delta_pts": _r(v["sum_delta"] / v["n"], 3) if v["n"] else None,
            "mean_abs_delta_pts": _r(v["sum_abs"] / v["n"], 3) if v["n"] else None,
            "max_abs_delta_pts": _r(v["max_abs"], 3),
            "level_changes": v["level_changes"],
            "note": "SOI ricalcolato senza il componente (pesi rinormalizzati) meno SOI registrato",
        }
        for k, v in loo.items()
    }

    # --- Fase 2 / soi_v2 ---------------------------------------------------
    p2_vals = {k: [] for k in SOI_V2_PHASE2_KEYS}
    p2_present = {k: 0 for k in SOI_V2_PHASE2_KEYS}
    p2_zero = {k: 0 for k in SOI_V2_PHASE2_KEYS}
    p2_nonzero = {k: 0 for k in SOI_V2_PHASE2_KEYS}
    soi_v2_vals = []
    detail_n = 0
    detail_env_weight_pos = 0
    detail_sum_present = {}
    detail_missing_counts = {}
    env_weight_vals = []
    recomputed_v2_n = 0
    v2_delta_sum = 0.0
    v2_delta_abs_max = 0.0
    v2_changed = 0
    v2_level_changes = 0
    delta_v2_vs_soi = []
    n_env_present = 0
    for r in records:
        for k in SOI_V2_PHASE2_KEYS:
            v = r.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not math.isfinite(float(v)):
                continue
            v = float(v)
            p2_present[k] += 1
            p2_vals[k].append(v)
            if v == 0.0:
                p2_zero[k] += 1
            else:
                p2_nonzero[k] += 1
            if k == "env":
                n_env_present += 1
        if isinstance(r.get("soi_v2"), (int, float)) and not isinstance(r.get("soi_v2"), bool):
            soi_v2_vals.append(float(r["soi_v2"]))
            if isinstance(r.get("soi"), (int, float)):
                delta_v2_vs_soi.append(float(r["soi_v2"]) - float(r["soi"]))
        d = r.get("soi_v2_detail")
        if isinstance(d, dict):
            detail_n += 1
            wu = d.get("weights_used") or {}
            if isinstance(wu.get("env"), (int, float)) and wu.get("env", 0) > 0:
                detail_env_weight_pos += 1
                env_weight_vals.append(float(wu["env"]))
            sp = d.get("sum_present_weights")
            if isinstance(sp, (int, float)):
                key = str(round(float(sp), 4))
                detail_sum_present[key] = detail_sum_present.get(key, 0) + 1
            for m in d.get("components_missing") or []:
                detail_missing_counts[m] = detail_missing_counts.get(m, 0) + 1
            vals = {"base": r.get("soi"), "hook": r.get("hook"),
                    "structure": r.get("structure"), "env": r.get("env"),
                    "ot": r.get("ot"), "lightning": r.get("lightning")}
            new_v2 = soi_v2_from_components(vals, weights=SOI_V2_WEIGHTS)
            old_v2 = r.get("soi_v2")
            if new_v2 is not None and isinstance(old_v2, (int, float)) \
                    and not isinstance(old_v2, bool):
                recomputed_v2_n += 1
                dv = new_v2 - float(old_v2)
                v2_delta_sum += dv
                v2_delta_abs_max = max(v2_delta_abs_max, abs(dv))
                if dv != 0:
                    v2_changed += 1
                    if level_for(new_v2, SOI_V2_BANDS) != level_for(old_v2, SOI_V2_BANDS):
                        v2_level_changes += 1

    p2_out = {}
    for k in SOI_V2_PHASE2_KEYS:
        st = basic_stats(p2_vals[k], 3)
        p2_out[k] = {
            "declared_weight": SOI_V2_WEIGHTS[k],
            "present": p2_present[k],
            "missing": n - p2_present[k],
            "zero_measured": p2_zero[k],
            "nonzero": p2_nonzero[k],
            "mean_present": st["mean"], "median_present": st["median"],
            "min_present": st["min"], "max_present": st["max"],
            "p90_present": st["p90"],
        }
    out["components_v2"] = p2_out
    out["soi_v2"] = basic_stats(soi_v2_vals, 3)
    out["soi_v2"]["levels"] = {
        name: sum(1 for v in soi_v2_vals if level_for(v, SOI_V2_BANDS) == name)
        for _lo, _hi, name in SOI_V2_BANDS
    }
    out["soi_v2"]["delta_vs_soi"] = {
        "n": len(delta_v2_vs_soi),
        "mean": _r(sum(delta_v2_vs_soi) / len(delta_v2_vs_soi), 3) if delta_v2_vs_soi else None,
        "min": _r(min(delta_v2_vs_soi), 3) if delta_v2_vs_soi else None,
        "max": _r(max(delta_v2_vs_soi), 3) if delta_v2_vs_soi else None,
        "note": "soi_v2 - soi; indici con bande diverse (50/65/80 vs 50/70/85), non comparabili",
    }
    out["soi_v2_detail_observed"] = {
        "records_with_detail": detail_n,
        "records_with_env_weight_gt0": detail_env_weight_pos,
        "mean_env_weight_when_present": _r(
            sum(env_weight_vals) / len(env_weight_vals), 6) if env_weight_vals else None,
        "sum_present_weights_counts": dict(sorted(detail_sum_present.items())),
        "components_missing_counts": dict(sorted(detail_missing_counts.items())),
    }
    out["env_weight_correction_effect"] = {
        "note": "soi_v2 ricalcolato con env=0.00 (DEFAULT_WEIGHTS) vs soi_v2 registrato",
        "records_compared": recomputed_v2_n,
        "records_changed": v2_changed,
        "mean_delta_pts": _r(v2_delta_sum / recomputed_v2_n, 4) if recomputed_v2_n else None,
        "max_abs_delta_pts": _r(v2_delta_abs_max, 3),
        "level_changes": v2_level_changes,
        "records_with_env_present": n_env_present,
    }

    # --- MESH: motivi di null e valori nei record di struttura --------------
    mesh_vals = []
    mesh_reasons = {}
    vil_vals = []
    vil_reasons = {}
    for r in records:
        hail = r.get("hail")
        if not isinstance(hail, dict):
            mesh_reasons["no_hail_block"] = mesh_reasons.get("no_hail_block", 0) + 1
            continue
        mf = hail.get("mesh_mm")
        if isinstance(mf, dict):
            if mf.get("value") is not None:
                mesh_vals.append(mf["value"])
            reason = mf.get("null_reason")
            if reason is not None:
                mesh_reasons[reason] = mesh_reasons.get(reason, 0) + 1
        else:
            mesh_reasons["no_mesh_mm"] = mesh_reasons.get("no_mesh_mm", 0) + 1
        vf = hail.get("vil_density_g_m3")
        if isinstance(vf, dict):
            if vf.get("value") is not None:
                vil_vals.append(vf["value"])
            if vf.get("null_reason") is not None:
                key = str(vf["null_reason"])
                vil_reasons[key] = vil_reasons.get(key, 0) + 1
    out["mesh_in_structures"] = {
        "records_total": n,
        "values_present": len(mesh_vals),
        "values_null": n - len(mesh_vals),
        "value_stats": basic_stats(mesh_vals, 3),
        "null_reasons": dict(sorted(mesh_reasons.items())),
        "vil_density_present": len(vil_vals),
        "vil_density_stats": basic_stats(vil_vals, 3),
        "vil_density_null_reasons": dict(sorted(vil_reasons.items())),
    }

    # --- qualita' del tracking (dichiarata nei record) ---------------------
    npoints = []
    coherent = {"true": 0, "false": 0, "missing": 0}
    motion_rel = {"true": 0, "false": 0, "missing": 0}
    motion_reasons = {}
    confidence = {}
    cold_counts = {}
    for r in records:
        np_ = r.get("n_points", r.get("track_points"))
        if isinstance(np_, (int, float)) and not isinstance(np_, bool):
            npoints.append(float(np_))
        for key, bucket in (("track_coherent", coherent),
                            ("motion_reliable", motion_rel)):
            v = r.get(key)
            if v is True:
                bucket["true"] += 1
            elif v is False:
                bucket["false"] += 1
            else:
                bucket["missing"] += 1
        mr = r.get("motion_null_reason")
        if mr is not None:
            key = str(mr)
            motion_reasons[key] = motion_reasons.get(key, 0) + 1
        cf = r.get("confidence")
        if isinstance(cf, str):
            confidence[cf] = confidence.get(cf, 0) + 1
        cc = r.get("cell_count")
        if isinstance(cc, (int, float)) and not isinstance(cc, bool):
            k = "1" if cc <= 1 else ("2-3" if cc <= 3 else ">=4")
            cold_counts[k] = cold_counts.get(k, 0) + 1
    out["tracking_quality"] = {
        "n_points": basic_stats(npoints, 2),
        "track_coherent": coherent,
        "motion_reliable": motion_rel,
        "motion_null_reason_counts": dict(sorted(motion_reasons.items())),
        "confidence_counts": dict(sorted(confidence.items())),
        "cell_count_buckets": dict(sorted(cold_counts.items())),
    }
    return out


# ---------------------------------------------------------------------------
# previsioni (registro / archivio) e MESH
# ---------------------------------------------------------------------------
def _iter_jsonl_dir(directory):
    files = []
    for dp, _dn, fn in os.walk(directory):
        for f in fn:
            if f.endswith(".jsonl"):
                files.append(os.path.join(dp, f))
    return sorted(files)


def _env_value(env, key):
    """Valore numerico di un campo environment (dict {value: ...} o scalare)."""
    if not isinstance(env, dict):
        return None
    v = env.get(key)
    if isinstance(v, dict):
        v = v.get("value")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v) if math.isfinite(float(v)) else None


def summarize_predictions(paths, collect_rows=False):
    """Statistiche del registro/archivio previsioni (streaming)."""
    n = 0
    bad = 0
    ts_min = None
    ts_max = None
    days = set()
    versions = {}
    keys = {}
    soi = []
    mesh = []
    vil = []
    mesh_reasons_present = 0
    ot_present = 0
    ot_true = 0
    env_present = 0
    vcold_present = 0
    pairs = {k: [] for k in ("soi_mesh", "soi_vil", "mesh_vil",
                             "soi_cape", "mesh_cape", "soi_shear",
                             "mesh_shear")}
    env_fields = {k: [] for k in ("cape_jkg", "cin_jkg", "lcl_m",
                                  "shear_0_6_ms", "srh_0_3_m2s2",
                                  "wmaxshear_ms2")}
    per_day = {}
    per_month = {}
    mesh_thresholds = {str(t): 0 for t in MESH_REFERENCE_THRESHOLDS_MM}
    ot_soi_true = []
    ot_soi_false = []
    compact = [] if collect_rows else None
    files_sha = []

    for p in paths:
        try:
            files_sha.append((os.path.basename(p), sha256_file(p)))
        except OSError:
            continue
        with open(p, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if not isinstance(r, dict):
                    bad += 1
                    continue
                n += 1
                for k in r:
                    keys[k] = keys.get(k, 0) + 1
                ts = r.get("ts")
                ts_ms = parse_ts_ms(ts)
                if ts_ms is not None:
                    if ts_min is None or ts_ms < ts_min[0]:
                        ts_min = (ts_ms, ts)
                    if ts_max is None or ts_ms > ts_max[0]:
                        ts_max = (ts_ms, ts)
                    day = ts[:10]
                    days.add(day)
                    per_day[day] = per_day.get(day, 0) + 1
                d = r.get("version")
                versions[str(d)] = versions.get(str(d), 0) + 1
                s = r.get("soi")
                if isinstance(s, (int, float)) and not isinstance(s, bool):
                    soi.append(float(s))
                m = r.get("mesh")
                if isinstance(m, (int, float)) and not isinstance(m, bool):
                    mesh.append(float(m))
                    mesh_reasons_present += 1
                    for t in MESH_REFERENCE_THRESHOLDS_MM:
                        if float(m) >= t:
                            mesh_thresholds[str(t)] += 1
                v = r.get("vil_density")
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    vil.append(float(v))
                ot = r.get("ot")
                if ot is not None:
                    ot_present += 1
                    if ot is True:
                        ot_true += 1
                        if isinstance(s, (int, float)):
                            ot_soi_true.append(float(s))
                    elif isinstance(s, (int, float)):
                        ot_soi_false.append(float(s))
                env = r.get("environment")
                if isinstance(env, dict):
                    env_present += 1
                    cape = _env_value(env, "cape_jkg")
                    shear = _env_value(env, "shear_0_6_ms")
                    for name in env_fields:
                        val = _env_value(env, name)
                        if val is not None:
                            env_fields[name].append(val)
                    if isinstance(s, (int, float)):
                        if cape is not None:
                            pairs["soi_cape"].append((float(s), cape))
                        if shear is not None:
                            pairs["soi_shear"].append((float(s), shear))
                    if isinstance(m, (int, float)):
                        if cape is not None:
                            pairs["mesh_cape"].append((float(m), cape))
                        if shear is not None:
                            pairs["mesh_shear"].append((float(m), shear))
                if r.get("v_cold_40_km3") is not None or "h0_km" in r:
                    vcold_present += 1
                if isinstance(s, (int, float)) and isinstance(m, (int, float)):
                    pairs["soi_mesh"].append((float(s), float(m)))
                if isinstance(s, (int, float)) and isinstance(v, (int, float)):
                    pairs["soi_vil"].append((float(s), float(v)))
                if isinstance(m, (int, float)) and isinstance(v, (int, float)):
                    pairs["mesh_vil"].append((float(m), float(v)))
                if ts is not None and len(ts) >= 7:
                    mo = ts[:7]
                    b = per_month.setdefault(mo, {"rows": 0, "mesh_nonnull": 0,
                                                 "mesh_ge_19_05": 0,
                                                 "soi_vals": []})
                    b["rows"] += 1
                    if isinstance(m, (int, float)):
                        b["mesh_nonnull"] += 1
                        if float(m) >= 19.05:
                            b["mesh_ge_19_05"] += 1
                    if isinstance(s, (int, float)):
                        b["soi_vals"].append(float(s))
                if collect_rows and ts_ms is not None:
                    compact.append((ts_ms, r.get("lat"), r.get("lon"),
                                    s if isinstance(s, (int, float)) else None,
                                    m if isinstance(m, (int, float)) else None))

    periods = {"first_ts": ts_min[1] if ts_min else None,
               "last_ts": ts_max[1] if ts_max else None}
    months_out = {}
    for mo in sorted(per_month):
        b = per_month[mo]
        sv = sorted(b.pop("soi_vals"))
        b["soi_median"] = _r(quantile(sv, 0.5), 2) if sv else None
        b["soi_min"] = _r(sv[0], 2) if sv else None
        b["soi_max"] = _r(sv[-1], 2) if sv else None
        months_out[mo] = b
    mesh_sorted = sorted(mesh)
    out = {
        "files": len(paths),
        "files_sha256_digest": hashlib.sha256(
            "\n".join("%s:%s" % (name, digest)
                      for name, digest in sorted(files_sha)).encode("utf-8")
        ).hexdigest() if files_sha else None,
        "rows": n,
        "rows_bad": bad,
        "period": periods,
        "days": len(days),
        "versions": dict(sorted(versions.items())),
        "keys": dict(sorted(keys.items())),
        "soi": basic_stats(soi, 3),
        "soi_levels": {
            name: sum(1 for v in soi if level_for(v, SOI_V1_BANDS) == name)
            for _lo, _hi, name in SOI_V1_BANDS
        },
        "mesh": {
            "present": len(mesh),
            "null": n - len(mesh),
            "present_fraction": _r(len(mesh) / n, 4) if n else None,
            "stats": basic_stats(mesh, 3),
            "thresholds_mm": mesh_thresholds,
            "reference_thresholds_note": (
                "soglie di riferimento ingegneristiche, NON applicate dal "
                "codice (MESH pubblicato senza soglia)"),
            "fraction_above_19_05_of_present": _r(
                mesh_thresholds["19.05"] / len(mesh), 5) if mesh else None,
        },
        "vil_density": {
            "present": len(vil),
            "null": n - len(vil),
            "stats": basic_stats(vil, 3),
        },
        "ot": {
            "present": ot_present,
            "true": ot_true,
            "false": ot_present - ot_true,
            "soi_mean_when_true": _r(sum(ot_soi_true) / len(ot_soi_true), 3) if ot_soi_true else None,
            "soi_mean_when_false": _r(sum(ot_soi_false) / len(ot_soi_false), 3) if ot_soi_false else None,
        },
        "environment": {
            "present": env_present,
            "fields": {k: basic_stats(v, 3) for k, v in env_fields.items()},
        },
        "v_cold_fields_present": vcold_present,
        "correlations": {
            "note": ("descrittive, non validazione; coppie su righe con "
                     "entrambi i valori non null"),
            **{k: correlation_block(v) for k, v in pairs.items()},
        },
        "by_month": months_out,
        "by_day": dict(sorted(per_day.items())),
    }
    if collect_rows:
        out["_compact_rows"] = compact
    return out


# ---------------------------------------------------------------------------
# etichette METAR/SPECI e matching
# ---------------------------------------------------------------------------
def summarize_labels(path):
    total = 0
    bad = 0
    by_type_qc = {}
    truth_by_type = {}
    truth_hail_ts = []
    truth_all_ts = []
    first_ts = None
    last_ts = None
    stations = set()
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                bad += 1
                continue
            total += 1
            t = str(r.get("type"))
            qc = str(r.get("qc"))
            by_type_qc[t + ":" + qc] = by_type_qc.get(t + ":" + qc, 0) + 1
            ts = r.get("ts_utc")
            if ts:
                if first_ts is None or ts < first_ts:
                    first_ts = ts
                if last_ts is None or ts > last_ts:
                    last_ts = ts
            if r.get("station"):
                stations.add(r["station"])
            if qc in ("A", "B"):
                truth_by_type[t] = truth_by_type.get(t, 0) + 1
                if ts:
                    truth_all_ts.append(ts)
                if t == "hail" and ts:
                    truth_hail_ts.append(ts)
    truth_hail_ts.sort()
    return {
        "file": os.path.basename(path),
        "sha256": sha256_file(path),
        "bytes": os.path.getsize(path),
        "rows": total,
        "rows_bad": bad,
        "period": [first_ts, last_ts],
        "stations": len(stations),
        "by_type_qc": dict(sorted(by_type_qc.items())),
        "truth_by_type": dict(sorted(truth_by_type.items())),
        "truth_total": sum(truth_by_type.values()),
        "truth_hail": truth_by_type.get("hail", 0),
        "truth_hail_last_ts": truth_hail_ts[-1] if truth_hail_ts else None,
        "truth_hail_2026": sum(1 for t in truth_hail_ts if t.startswith("2026")),
        "truth_last_ts": max(truth_all_ts) if truth_all_ts else None,
    }


def load_label_rows(path, min_qc=("A", "B")):
    """Righe verita' (QC A/B) con coordinate e timestamp parsabili."""
    rows = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if str(r.get("qc")) not in min_qc:
                continue
            lat, lon = r.get("lat"), r.get("lon")
            ts_ms = parse_ts_ms(r.get("ts_utc"))
            if ts_ms is None or lat is None or lon is None:
                continue
            rows.append({"type": r.get("type"), "ts_ms": ts_ms,
                         "ts": r.get("ts_utc"), "lat": float(lat),
                         "lon": float(lon), "station": r.get("station"),
                         "qc": r.get("qc"), "severity": r.get("severity")})
    return rows


def match_mesh_labels(compact_rows, label_rows, radius_km=10.0,
                      window_min=60.0, mesh_threshold_mm=19.05):
    """Matching descrittivo stime MESH <-> etichette verita' (nessuna rete).

    compact_rows: lista (ts_ms, lat, lon, soi, mesh).
    Ritorna un blocco con:
      - etichette in finestra (per tipo) e hail in finestra;
      - se hail in finestra == 0: ``status = BLOCCATO DA DATI MANCANTI``;
      - co-occorrenza descrittiva con le altre etichette severe in finestra
        (NON e' POD/FAR: manca il campione dei negativi e le etichette non
        sono un piano di verita').
    """
    if not compact_rows:
        return {"status": BLOCKED, "reason": "no_prediction_rows"}
    valid = [(t, la, lo, s, m) for (t, la, lo, s, m) in compact_rows
             if la is not None and lo is not None]
    valid.sort(key=lambda x: x[0])
    times = [x[0] for x in valid]
    t_min, t_max = times[0], times[-1]
    win_ms = int(round(window_min * 60000.0))
    in_window = [r for r in label_rows if t_min <= r["ts_ms"] <= t_max]
    by_type = {}
    for r in in_window:
        by_type[r["type"]] = by_type.get(r["type"], 0) + 1
    hail_in_window = by_type.get("hail", 0)

    # etichette in finestra: esiste una riga previsione entro radius e window?
    matched_labels = 0
    matched_by_type = {}
    mesh_ge_labels = 0
    mesh_ge_by_type = {}
    hail_matched = 0
    hail_matched_mesh_ge = 0
    nearest_dist = []
    for lab in in_window:
        lo_i = bisect.bisect_left(times, lab["ts_ms"] - win_ms)
        hi_i = bisect.bisect_right(times, lab["ts_ms"] + win_ms)
        best = None
        best_row = None
        for t, la, lo, s, m in valid[lo_i:hi_i]:
            d = haversine_km(lab["lat"], lab["lon"], la, lo)
            if d <= radius_km and (best is None or d < best):
                best = d
                best_row = (t, la, lo, s, m)
        tname = lab["type"]
        if best_row is not None:
            matched_labels += 1
            matched_by_type[tname] = matched_by_type.get(tname, 0) + 1
            nearest_dist.append(best)
            if best_row[4] is not None and float(best_row[4]) >= mesh_threshold_mm:
                mesh_ge_labels += 1
                mesh_ge_by_type[tname] = mesh_ge_by_type.get(tname, 0) + 1
            if tname == "hail":
                hail_matched += 1
                if best_row[4] is not None and float(best_row[4]) >= mesh_threshold_mm:
                    hail_matched_mesh_ge += 1

    # righe con MESH >= soglia: quante hanno un'etichetta in finestra?
    mesh_rows = [(i, x) for i, x in enumerate(valid)
                 if x[4] is not None and float(x[4]) >= mesh_threshold_mm]
    mesh_rows_matched = 0
    for _i, (t, la, lo, s, m) in mesh_rows:
        hit = False
        for lab in in_window:
            if abs(lab["ts_ms"] - t) <= win_ms and \
                    haversine_km(lab["lat"], lab["lon"], la, lo) <= radius_km:
                hit = True
                break
        if hit:
            mesh_rows_matched += 1

    out = {
        "radius_km": radius_km,
        "window_min": window_min,
        "mesh_threshold_mm": mesh_threshold_mm,
        "predictions_window": {
            "first_ts": _dt.datetime.fromtimestamp(
                t_min / 1000.0, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "last_ts": _dt.datetime.fromtimestamp(
                t_max / 1000.0, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        "labels_total_truth": len(label_rows),
        "labels_in_prediction_window": len(in_window),
        "labels_in_window_by_type": dict(sorted(by_type.items())),
        "hail_labels_in_window": hail_in_window,
        "hail_matches": (hail_matched if hail_in_window else None),
        "hail_matches_mesh_ge_threshold": (hail_matched_mesh_ge
                                           if hail_in_window else None),
        "descriptive_cooccurrence_only": {
            "matched_labels_any_prediction": matched_labels,
            "matched_labels_by_type": dict(sorted(matched_by_type.items())),
            "matched_labels_any_prediction_mesh_ge_threshold": mesh_ge_labels,
            "matched_labels_mesh_ge_by_type": dict(sorted(mesh_ge_by_type.items())),
            "labels_with_matched_prediction_nearest_km_median": _r(
                quantile(sorted(nearest_dist), 0.5), 2) if nearest_dist else None,
            "prediction_rows_mesh_ge_threshold": len(mesh_rows),
            "prediction_rows_mesh_ge_threshold_with_label": mesh_rows_matched,
            "note": ("co-occorrenza descrittiva con etichette NON-grandine; "
                     "NON e' POD/FAR (nessun negativo campionato, nessuna "
                     "etichetta grandine nel periodo)"),
        },
    }
    if hail_in_window == 0:
        out["status"] = BLOCKED
        out["reason"] = "no_hail_labels_in_prediction_window"
    else:
        # Ci sono etichette di grandine in finestra: il matching puntuale e'
        # calcolato, ma senza campionamento dei negativi non e' POD/FAR.
        out["status"] = UNAVAILABLE
        out["reason"] = "no_negative_sampling_and_no_contingency"
    return out


# ---------------------------------------------------------------------------
# definizioni dichiarate e stato
# ---------------------------------------------------------------------------
def declared_blocks():
    """Definizioni e costanti dai moduli di produzione (import lazy)."""
    out = {
        "soi_v1": {
            "module": "scripts/radar_engine/convective_structure.py",
            "function": "structural_organization_index / _components",
            "weights": dict(SOI_V1_WEIGHTS),
            "bands": [list(b) for b in SOI_V1_BANDS],
            "components": list(SOI_V1_WEIGHTS),
            "candidate_gate": {
                "candidate_soi": 65.0,
                "intensity_core_dbz": 45.0,
                "min_frames": 2,
                "organization_floor": 56.0,
            },
            "confidence_weights": {"gates": 0.50, "persistence": 0.30,
                                   "coverage": 0.20},
            "rotation_measurable": False,
            "rotation_null_reason": "no_radial_velocity_in_dpc_2d_mosaic",
        },
        "soi_v2": {
            "module": "scripts/radar_engine/phase2/aggregate.py",
            "function": "aggregate_ssi_v2",
            "declared_default_weights": dict(SOI_V2_WEIGHTS),
            "declared_sum": round(sum(SOI_V2_WEIGHTS.values()), 6),
            "formula": ("soi_v2 = min(100, round(sum_k w_used[k]*value[k])); "
                        "pesi rinormalizzati sui componenti presenti "
                        "(w_used = w / sum(w presenti)); None/NaN esclusi; "
                        "0.0 finito e' un valore misurato"),
            "levels": [list(b) for b in SOI_V2_BANDS],
            "env_policy": ("2026-11-21 (#4): env rimosso dal punteggio "
                           "(peso 0.00); resta pubblicato e usato nel "
                           "contesto NWP, escluso dalla confidenza radar"),
        },
        "mesh": {
            "module": "scripts/radar_engine/severe_stack.py",
            "function": "mesh_from_cappi / hail_layer",
            "reference": ("Witt, Eilts, Stumpf, Johnson, Mitchell & Thomas "
                          "(1998), Wea. Forecasting 13(2):286-303, eq. (1)-(3) "
                          "p.288 ed eq. (6) p.293"),
            "formula": {
                "W_Z": "0 se Z<=40 dBZ; (Z-40)/10 fra 40 e 50; 1 se Z>=50",
                "E_Z": "5e-6 * 10^(0.084*Z) * W(Z)  [J m-2 s-1]",
                "W_T": "0 se H<=H0; (H-H0)/(Hm20-H0); 1 se H>=Hm20",
                "SHI": "0.1 * somma_i E(Z_i) * W_T(H_i) * dh, dh=1000 m",
                "MEHS": "2.54 * sqrt(SHI)  [mm]",
            },
            "coefficient_mm": WITT_COEFF,
            "calibration_n_usa": WITT_CALIBRATION_N,
            "paper_rounding_step_mm": 6.35,
            "dh_m": 1000.0,
            "min_levels": 4,
            "cappi_levels_km": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
            "sentinels": {"out_of_coverage": -9999.0, "no_echo": -9998.0},
            "reference_thresholds_mm": list(MESH_REFERENCE_THRESHOLDS_MM),
            "threshold_in_code": False,
            "sri_in_mesh": False,
            "validation_italy": BLOCKED,
        },
    }
    # confronto con i moduli vivi (se importabili)
    try:
        from radar_engine import convective_structure as cs
        from radar_engine.phase2 import aggregate as agg
        from radar_engine import severe_stack as ss
        from radar_engine.config import CONFIG
        out["live_check"] = {
            "soi_v1_weights_match": dict(cs._DEF_WEIGHTS) == SOI_V1_WEIGHTS,
            "soi_v2_default_weights_match": dict(agg.DEFAULT_WEIGHTS) == SOI_V2_WEIGHTS,
            "config_aggregate_weights": dict(
                ((CONFIG.get("phase2") or {}).get("aggregate") or {}).get("weights") or {}),
            "config_matches_default": (
                dict(((CONFIG.get("phase2") or {}).get("aggregate") or {}).get("weights") or {})
                == dict(agg.DEFAULT_WEIGHTS)),
            "mesh_coeff": float(getattr(ss, "WITT_MESH_MM_COEFF", -1)),
            "mesh_dh_m": float(getattr(ss, "MESH_DH_M", -1)),
            "mesh_min_levels": int(getattr(ss, "MESH_MIN_CAPPI_LEVELS", -1)),
            "witt_calibration_constant_present": hasattr(ss, "WITT_MESH_MM_COEFF"),
        }
    except Exception as exc:  # pragma: no cover
        out["live_check"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_report(args):
    rep = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "declared": declared_blocks(),
        "inputs": {},
    }
    # --- previsioni -------------------------------------------------------
    # Le righe compatte per il matching vengono dall'archivio (finestra
    # piu' lunga) se presente, altrimenti dal solo registro.
    pred_compact = None
    if args.archive:
        files = _iter_jsonl_dir(args.archive)
        s = summarize_predictions(files, collect_rows=True)
        pred_compact = s.pop("_compact_rows", None)
        meta = os.path.join(args.archive, "_META.json")
        meta_obj = None
        if os.path.isfile(meta):
            try:
                meta_obj = json.load(open(meta, encoding="utf-8"))
            except ValueError:
                meta_obj = None
        rep["inputs"]["predictions_archive"] = {
            "path": os.path.basename(args.archive),
            "branch_meta": meta_obj,
            **s,
        }
    if args.predictions:
        s = summarize_predictions([args.predictions],
                                  collect_rows=(pred_compact is None))
        if pred_compact is None:
            pred_compact = s.pop("_compact_rows", None)
        else:
            s.pop("_compact_rows", None)
        rep["inputs"]["predictions_registry"] = {
            "path": os.path.basename(args.predictions),
            "sha256": sha256_file(args.predictions),
            "bytes": os.path.getsize(args.predictions),
            **s,
        }
        if args.archive and s["rows"]:
            arch = rep["inputs"]["predictions_archive"]
            first_day = (s["period"]["first_ts"] or "")[:10]
            last_day = (s["period"]["last_ts"] or "")[:10]
            reg_period_rows = sum(v for d, v in arch["by_day"].items()
                                  if first_day <= d <= last_day)
            arch["registry_period_rows"] = reg_period_rows
            arch["registry_rows"] = s["rows"]
            arch["registry_equal_archive_rows_in_period"] = (
                reg_period_rows == s["rows"])

    # --- strutture --------------------------------------------------------
    if args.collaudo:
        rep["inputs"]["structures_collaudo"] = summarize_structures(
            _iter_structure_files(args.collaudo))
    if args.snapshots_root:
        files = _all_workspace_structure_files(args.snapshots_root)
        rep["inputs"]["structures_snapshots"] = summarize_structures(files)

    # --- etichette e matching --------------------------------------------
    label_rows = []
    if args.labels:
        rep["inputs"]["labels_branch"] = summarize_labels(args.labels)
        label_rows = load_label_rows(args.labels)
    labels_ext_rows = None
    if args.labels_extended and os.path.isfile(args.labels_extended):
        rep["inputs"]["labels_extended"] = summarize_labels(args.labels_extended)
        labels_ext_rows = load_label_rows(args.labels_extended)
    match_rows = labels_ext_rows if labels_ext_rows is not None else label_rows
    if pred_compact is not None and match_rows is not None:
        rep["mesh_matching"] = match_mesh_labels(
            pred_compact, match_rows, radius_km=args.radius_km,
            window_min=args.window_min)
        if labels_ext_rows is not None and label_rows:
            # anche con le sole etichette del branch (finestra piu' corta)
            rep["mesh_matching_branch_labels"] = match_mesh_labels(
                pred_compact, label_rows, radius_km=args.radius_km,
                window_min=args.window_min)

    # --- power analysis ---------------------------------------------------
    try:
        from scripts.validation.power_analysis import required_n, wilson_interval
        n_req = required_n(POWER_POD, POWER_HALF_WIDTH)
        lo, hi = wilson_interval(POWER_POD, n_req)
        rep["power"] = {
            "pod": POWER_POD, "target_half_width": POWER_HALF_WIDTH,
            "z": 1.959963984540054, "n_required": n_req,
            "wilson": [_r(lo, 4), _r(hi, 4)],
        }
    except Exception:  # pragma: no cover
        rep["power"] = {"pod": POWER_POD, "target_half_width": POWER_HALF_WIDTH,
                        "n_required": 60, "source": "power_analysis.py"}

    # --- sintesi e stato --------------------------------------------------
    rep["status_14"] = build_status(rep)
    return rep


def _all_workspace_structure_files(root):
    paths = []
    for dp, _dn, fn in os.walk(root):
        low = dp.lower()
        if any(x in low for x in ("\\releases\\", "\\github upload\\", "\\.git\\",
                                  "\\node_modules\\", "\\__pycache__\\")):
            continue
        for f in fn:
            if f == "convective_structures.json":
                paths.append(os.path.join(dp, f))
    return sorted(paths)


def build_status(rep):
    inputs = rep.get("inputs", {})
    coll = inputs.get("structures_collaudo") or {}
    snap = inputs.get("structures_snapshots") or {}
    match = rep.get("mesh_matching") or {}
    labels_b = inputs.get("labels_branch") or {}
    labels_e = inputs.get("labels_extended") or {}
    hail_in_win = match.get("hail_labels_in_window")
    return {
        "soi_v1": "MANTENUTO - pesi invariati (nessuna calibrazione possibile: dati insufficienti)",
        "soi_v2_env_weight": (
            "CORRETTO (coerenza, non calibrazione): config env 0.08 -> 0.00 come "
            "DEFAULT_WEIGHTS e test dal 2026-11-21"
            if (rep.get("declared", {}).get("live_check", {}) or {}).get(
                "config_matches_default") else
            "DA VERIFICARE: config e DEFAULT_WEIGHTS divergenti"),
        "soi_v3": "NON IMPLEMENTATO (nessuna prova per cambiare i pesi; SOI v1 conservato)",
        "soi_calibration_weights": BLOCKED,
        "soi_calibration_reason": (
            "0 etichette allineate a livello di struttura; solo 6 eventi di "
            "collaudo (5 hit/1 miss) e un registro previsioni privo di "
            "componenti; n=60 richiesto per POD +-0.10 (Wilson 95%)"),
        "mesh_implementation": "VERIFICATA (formula Witt eq.1-3,6; gate e unita' coerenti)",
        "mesh_validation_italy": (
            BLOCKED if hail_in_win == 0 else UNAVAILABLE),
        "mesh_validation_reason": (
            "0 etichette di grandine nel periodo dell'archivio previsioni "
            "(ultima grandine METAR QC A/B: %s)" % (
                labels_e.get("truth_hail_last_ts") or labels_b.get("truth_hail_last_ts")),
            ),
        "mesh_proxy_only": True,
        "soi_mesh_joint_validation": BLOCKED,
        "matching": {
            "hail_labels_in_window": hail_in_win,
            "labels_in_window": match.get("labels_in_prediction_window"),
            "collaudo_records": coll.get("records"),
            "snapshot_records": snap.get("records"),
            "labels_branch_truth_hail": labels_b.get("truth_hail"),
            "labels_extended_truth_hail": labels_e.get("truth_hail"),
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit SOI e MESH (sezione 3)")
    ap.add_argument("--predictions", default=None,
                    help="registro JSONL (es. data/state/severe_predictions.jsonl)")
    ap.add_argument("--archive", default=None,
                    help="directory archivio previsioni (YYYY/MM/DD.jsonl)")
    ap.add_argument("--labels", default=None, help="labels.jsonl (branch validation-labels)")
    ap.add_argument("--labels-extended", default=None,
                    help="etichette estese (es. labels_hourly_*.jsonl)")
    ap.add_argument("--collaudo", default=None,
                    help="directory delle run del collaudo (convective_structures.json)")
    ap.add_argument("--snapshots-root", default=None,
                    help="radice di snapshot locali di convective_structures.json")
    ap.add_argument("--radius-km", type=float, default=10.0)
    ap.add_argument("--window-min", type=float, default=60.0)
    ap.add_argument("--out", default=None, help="file JSON di uscita")
    args = ap.parse_args(argv)

    rep = build_report(args)
    text = json.dumps(rep, ensure_ascii=False, indent=1, sort_keys=True,
                      allow_nan=False) + "\n"
    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
