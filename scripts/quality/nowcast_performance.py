# -*- coding: utf-8 -*-
"""Metriche storiche del nowcasting (intervento 4, sezione 2 del disciplinare).

Legge le fonti gia' prodotte dal sistema di verifica del nowcast e produce il
documento ``NOWCAST_PERFORMANCE.json`` (schema
``meteorisk.nowcast_performance/1``):

- **ledger lungo** ``nowcast-ledger`` (``nowcast_ledger/YYYY/MM/DD.bin.zst``,
  schema ``meteorisk.nowcast_ledger/1``): 3 lead (15/30/60), 3 soglie
  (0.5/2.0/5.0), istogramma congiunto 8x8, contatori di contingenza e FSS
  multi-scala (intorni 9/25/49 px = 9/25/49 km sulla griglia SRI da 1 km).
  Da qui si calcolano POD, FAR, CSI, frequency bias (contingenze pooled) e la
  statistica dei casi dell'FSS (media, mediana, p10, p90) per lead x soglia x
  scala. Le soglie configurabili su un bordo dell'istogramma (0.1, 0.5, 1,
  2, 5, 10, 20 mm/h) sono esatte; una soglia interna a un bin restituisce solo
  un intervallo min/max (mai un numero puntuale).
- **serie operativa** ``data/radar/nowcast_verification.json`` (schema 2,
  retention 7 giorni): stesse metriche + persistenza, usata per il controllo
  di coerenza con ``nowcast_reliability_live.json`` e per MAE/RMSE se le righe
  li contengono (campi additivi introdotti in ``nowcast_verify.scores_row``).
- **backtest statico** ``data/radar/nowcast_reliability.json`` (24 casi,
  12 giornate, 2026-11-25): citato per il lead +90 (non misurato dalla serie
  operativa), con la sua numerosita' e il suo metodo.

Semantica «nessun valore inventato»
-----------------------------------
- Se un lead non e' coperto dall'archivio (45, 90) o un dato non e' stato
  archiviato (MAE/RMSE storici, ripartizione geografica) il blocco porta
  ``status: "VALIDAZIONE NON DISPONIBILE"`` e un ``reason`` esplicito.
- I denominatori nulli danno ``null``, non zero.
- Deterministico: nessun campo dipende dall'ora di esecuzione; i tempi sono
  quelli delle fonti (snapshot) o il ``--generated-at`` passato.

Uso::

    python -m scripts.quality.nowcast_performance \
        --ledger-dir <snapshot>/nowcast_ledger --ledger-commit <sha> \
        --verification data/radar/nowcast_verification.json \
        --live data/radar/nowcast_reliability_live.json \
        --backtest data/radar/nowcast_reliability.json \
        --out docs/NOWCAST_PERFORMANCE.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from radar_engine import nowcast_ledger as nl  # noqa: E402

SCHEMA = "meteorisk.nowcast_performance/1"
TOOL_VERSION = "1.0.0"
VALIDATION_UNAVAILABLE = "VALIDAZIONE NON DISPONIBILE"

DEFAULT_LEADS = (15, 30, 45, 60, 90)
DEFAULT_THRESHOLDS = (0.5, 2.0, 5.0)
DEFAULT_NEIGHBORHOODS = (9, 25, 49)
SWEEP_THRESHOLDS = (0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0)
LEDGER_LEADS = tuple(int(x) for x in nl.LEADS)          # (15, 30, 60)
LEDGER_THRESHOLDS = tuple(float(x) for x in nl.THRESHOLDS)
LEDGER_NEIGHBORHOODS = tuple(int(x) for x in nl.NEIGHBORHOODS)
MIN_OBS_RAIN_PIXELS = 100
# Griglia nativa SRI DPC 1200x1400 a 1 km (nowcast_ledger.grid_w/h = 1200/1400;
# docs/NOWCAST_FIELD.md): un pixel = 1 km, quindi un intorno di 9/25/49 px
# copre 9/25/49 km di lato.
PIXEL_KM = 1.0
PRIMARY_VARIANT = "no_orog"

DEFINITIONS = {
    "POD": "H/(H+M) (probability of detection)",
    "FAR": "FA/(H+FA) (false alarm ratio)",
    "CSI": "H/(H+M+FA) (critical success index)",
    "bias": "(H+FA)/(H+M) (frequency bias)",
    "H": "hits (previsto >= soglia e osservato >= soglia)",
    "M": "misses", "FA": "false_alarms", "CN": "correct_negatives",
    "pooling": ("contingenze sommate sui pixel di tutti i casi verificati "
                "(non media di CSI con denominatori diversi)"),
    "case": ("slot sorgente x lead; un caso entra se l'osservato ha almeno "
             "100 pixel >= 0.5 mm/h (stessa regola di nowcast_verify)"),
    "FSS": ("fraction skill score (Roberts & Lean 2008) su frazioni "
            "binarie in intorni quadrati di lato 9/25/49 px = 9/25/49 km; "
            "calcolato al momento dell'ingestione nel ledger, non "
            "ricostruibile dall'istogramma"),
    "fss_statistic": ("statistica sui casi con FSS definito (riferimento "
                      "positivo non nullo): media, mediana, p10, p90 - non "
                      "una media pesata sui pixel"),
    "thresholds_edge": ("il ledger conserva l'istogramma con bordi 0, 0.1, "
                        "0.5, 1, 2, 5, 10, 20, inf mm/h: le soglie su un "
                        "bordo sono esatte, una soglia interna a un bin "
                        "restituisce solo l'intervallo min/max"),
}


# ---------------------------------------------------------------------------
# utilita' numeriche
# ---------------------------------------------------------------------------
def _r(value, nd=4):
    if value is None:
        return None
    value = float(value)
    if math.isnan(value) or math.isinf(value):
        return None
    return round(value, nd)


def _threshold_key(threshold):
    t = float(threshold)
    key = "%.1f" % t
    if abs(float(key) - t) > 1e-9:
        key = "%g" % t
    return key


def _percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def metrics_from_counts(hits, misses, false_alarms, correct_negatives):
    """POD/FAR/CSI/frequency bias dalle 4 celle di contingenza."""
    h, m, fa, cn = [int(x) for x in (hits, misses, false_alarms,
                                     correct_negatives)]
    pod = h / float(h + m) if (h + m) else None
    far = fa / float(h + fa) if (h + fa) else None
    csi = h / float(h + m + fa) if (h + m + fa) else None
    bias = (h + fa) / float(h + m) if (h + m) else None
    return {
        "contingency": {
            "hits": h, "misses": m, "false_alarms": fa,
            "correct_negatives": cn,
        },
        "pod": _r(pod), "far": _r(far), "csi": _r(csi), "bias": _r(bias),
    }


def _bounds_scores(bounds):
    """Intervallo conservativo di POD/FAR/CSI/bias dai limiti dei conteggi."""
    h_lo, h_hi = bounds["hits"]
    m_lo, m_hi = bounds["misses"]
    fa_lo, fa_hi = bounds["false_alarms"]

    def _lo_hi(lo, hi):
        return [_r(lo), _r(hi)] if lo is not None and hi is not None else None

    pod = None
    if h_lo + m_hi > 0 and h_hi + m_lo > 0:
        pod = _lo_hi(h_lo / float(h_lo + m_hi), h_hi / float(h_hi + m_lo))
    far = None
    if fa_lo + h_hi > 0 and fa_hi + h_lo > 0:
        far = _lo_hi(fa_lo / float(fa_lo + h_hi),
                     fa_hi / float(fa_hi + h_lo))
    csi = None
    den_lo = h_lo + m_hi + fa_hi
    den_hi = h_hi + m_lo + fa_lo
    if den_lo > 0 and den_hi > 0:
        csi = _lo_hi(h_lo / float(den_lo), h_hi / float(den_hi))
    bias = None
    if h_hi + m_hi > 0 and h_lo + m_lo > 0:
        bias = _lo_hi((h_lo + fa_lo) / float(h_hi + m_hi),
                      (h_hi + fa_hi) / float(h_lo + m_lo))
    return {"pod": pod, "far": far, "csi": csi, "bias": bias}


def fss_stats(values):
    """Statistica descrittiva (deterministica) di una lista di FSS per caso."""
    vals = []
    for v in values or []:
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv):
            vals.append(fv)
    if not vals:
        return {"n": 0, "mean": None, "median": None, "p10": None,
                "p90": None, "min": None, "max": None}
    vals.sort()
    n = len(vals)
    return {
        "n": n,
        "mean": _r(sum(vals) / float(n)),
        "median": _r(_percentile(vals, 0.5)),
        "p10": _r(_percentile(vals, 0.1)),
        "p90": _r(_percentile(vals, 0.9)),
        "min": _r(vals[0]),
        "max": _r(vals[-1]),
    }


def _ledger_threshold_kind(threshold):
    """'stored' se la soglia e' una delle 3 con contatori dedicati,
    'edge' se e' un bordo dell'istogramma, 'interval' altrimenti."""
    t = float(threshold)
    for stored in LEDGER_THRESHOLDS:
        if abs(stored - t) <= 1e-9:
            return "stored"
    if nl.threshold_edge_index(t) is not None:
        return "edge"
    return "interval"


def _parse_ms(value):
    if value is None:
        return None
    try:
        return nl.parse_iso_ms(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# ledger lungo (schema meteorisk.nowcast_ledger/1)
# ---------------------------------------------------------------------------
def aggregate_ledger(root, thresholds=DEFAULT_THRESHOLDS,
                     neighborhoods=DEFAULT_NEIGHBORHOODS,
                     leads=LEDGER_LEADS,
                     min_rain_pixels=MIN_OBS_RAIN_PIXELS,
                     valid_from_ms=None, valid_to_ms=None):
    """Aggrega i record del ledger lungo per lead x soglia (x scala FSS).

    Ritorna un dizionario con ``status`` (``CALCOLATO`` o
    ``VALIDAZIONE NON DISPONIBILE`` + ``reason``), periodo, campione e
    metriche. Non solleva per directory assente: dichiara il motivo.
    """
    thresholds = tuple(float(t) for t in thresholds)
    neighborhoods = tuple(int(s) for s in neighborhoods)
    leads = tuple(int(x) for x in leads)
    base = {
        "source": "nowcast-ledger (meteorisk.nowcast_ledger/1)",
        "period": None,
        "sample": None,
        "leads": {},
    }
    if not root or not os.path.isdir(root):
        base.update({"status": VALIDATION_UNAVAILABLE,
                     "reason": "ledger_dir_missing"})
        return base
    records = 0
    files = 0
    compressed_bytes = 0
    slot_set = set()
    day_set = set()
    slot_min = None
    slot_max = None
    present = {lead: 0 for lead in leads}
    informative = {lead: 0 for lead in leads}
    acc = {}       # (lead, thr_key) -> [h, m, fa, cn, cases]
    bounds = {}    # (lead, thr_key) -> {"hits":[lo, hi], ...}
    fss_vals = {}  # (lead, thr_key, side) -> [float]

    # conteggio file/byte: nl.iter_records non li espone
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.endswith((".bin.zst", ".bin.gz")):
                files += 1
                try:
                    compressed_bytes += os.path.getsize(
                        os.path.join(dirpath, name))
                except OSError:
                    pass

    for rec in nl.iter_records(root):
        records += 1
        slot_ms = int(rec["slot_ms"])
        slot_set.add(slot_ms)
        day_set.add(nl.iso_from_ms(slot_ms)[:10])
        if slot_min is None or slot_ms < slot_min:
            slot_min = slot_ms
        if slot_max is None or slot_ms > slot_max:
            slot_max = slot_ms
        for lead in leads:
            if lead not in nl.LEADS:
                continue
            hdr = rec["leads"].get(lead)
            if not (hdr and hdr.get("present") and hdr.get("computed")):
                continue
            valid_ms = int(hdr.get("valid_s") or 0) * 1000
            if valid_from_ms is not None and valid_ms < int(valid_from_ms):
                continue
            if valid_to_ms is not None and valid_ms > int(valid_to_ms):
                continue
            present[lead] += 1
            if int(hdr.get("n_obs_rain") or 0) < int(min_rain_pixels):
                continue
            informative[lead] += 1
            hist = rec["hist"][lead]
            for thr in thresholds:
                tkey = _threshold_key(thr)
                kind = _ledger_threshold_kind(thr)
                if kind == "stored":
                    idx = [i for i, v in enumerate(LEDGER_THRESHOLDS)
                           if abs(v - thr) <= 1e-9][0]
                    cnt = rec["counters"][lead][LEDGER_THRESHOLDS[idx]]
                    a = acc.setdefault((lead, tkey), [0, 0, 0, 0, 0])
                    for i in range(4):
                        a[i] += int(cnt[i])
                    a[4] += 1
                elif kind == "edge":
                    res = nl.contingency_from_hist(hist, thr)
                    cnt = res["counts"]
                    a = acc.setdefault((lead, tkey), [0, 0, 0, 0, 0])
                    for i in range(4):
                        a[i] += int(cnt[i])
                    a[4] += 1
                else:
                    res = nl.contingency_from_hist(hist, thr)
                    b = bounds.setdefault((lead, tkey), {
                        "hits": [0, 0], "misses": [0, 0],
                        "false_alarms": [0, 0],
                        "correct_negatives": [0, 0], "cases": 0})
                    for name in ("hits", "misses", "false_alarms",
                                 "correct_negatives"):
                        lo, hi = res["bounds"][name]
                        b[name][0] += int(lo)
                        b[name][1] += int(hi)
                    b["cases"] += 1
                # FSS: archiviato solo per le 3 soglie del ledger e i 3
                # intorni del ledger (schema v1).
                for side in neighborhoods:
                    if side not in LEDGER_NEIGHBORHOODS:
                        continue
                    if not any(abs(thr - st) <= 1e-9
                               for st in LEDGER_THRESHOLDS):
                        continue
                    val = rec["fss"][lead][
                        [t for t in LEDGER_THRESHOLDS
                         if abs(thr - t) <= 1e-9][0]][side]
                    try:
                        fv = float(val)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(fv):
                        fss_vals.setdefault(
                            (lead, tkey, side), []).append(fv)

    if records == 0:
        base.update({"status": VALIDATION_UNAVAILABLE,
                     "reason": "ledger_empty",
                     "sample": {"records": 0, "files": files}})
        return base

    base["status"] = "CALCOLATO"
    base["files"] = files
    base["compressed_bytes"] = compressed_bytes
    base["period"] = {
        "from": nl.iso_from_ms(slot_min),
        "to": nl.iso_from_ms(slot_max),
        "days": len(day_set),
        "filter_valid_from": (nl.iso_from_ms(valid_from_ms)
                              if valid_from_ms is not None else None),
        "filter_valid_to": (nl.iso_from_ms(valid_to_ms)
                            if valid_to_ms is not None else None),
    }
    base["sample"] = {
        "records": records,
        "slots": len(slot_set),
        "files": files,
        "compressed_bytes": compressed_bytes,
        "min_rain_pixels": int(min_rain_pixels),
        "by_lead": {
            str(lead): {
                "computed_cases": present[lead],
                "verified_cases": informative[lead],
                "not_informative_cases": present[lead] - informative[lead],
            } for lead in leads if lead in nl.LEADS
        },
    }
    for lead in leads:
        entry = {"lead_min": lead}
        if lead not in nl.LEADS:
            entry.update({
                "status": VALIDATION_UNAVAILABLE,
                "reason": "lead_not_in_ledger_schema",
                "note": ("il ledger v1 conserva solo i lead %s; il lead %d "
                         "non e' misurato dalla serie operativa ne' "
                         "archiviato nel ledger" % (list(nl.LEADS), lead)),
            })
            base["leads"][str(lead)] = entry
            continue
        if informative[lead] == 0:
            entry.update({
                "status": VALIDATION_UNAVAILABLE,
                "reason": "no_verified_cases_in_window",
                "sample": base["sample"]["by_lead"][str(lead)],
            })
            base["leads"][str(lead)] = entry
            continue
        thresholds_out = {}
        for thr in thresholds:
            tkey = _threshold_key(thr)
            cell = {"threshold_mmh": thr}
            if (lead, tkey) in acc:
                a = acc[(lead, tkey)]
                cell.update({"exact": True, "cases": a[4]})
                cell.update(metrics_from_counts(a[0], a[1], a[2], a[3]))
            else:
                b = bounds.get((lead, tkey)) or {
                    "hits": [0, 0], "misses": [0, 0],
                    "false_alarms": [0, 0], "correct_negatives": [0, 0],
                    "cases": 0}
                cell.update({
                    "exact": False,
                    "status": VALIDATION_UNAVAILABLE,
                    "reason": "threshold_not_on_histogram_edge",
                    "cases": b["cases"],
                    "bounds": {k: b[k] for k in (
                        "hits", "misses", "false_alarms",
                        "correct_negatives")},
                    "score_bounds": _bounds_scores(b),
                })
            fss_out = {}
            for side in neighborhoods:
                if side not in LEDGER_NEIGHBORHOODS:
                    fss_out[str(side)] = {
                        "side_px": side,
                        "side_km": _r(side * PIXEL_KM, 2),
                        "status": VALIDATION_UNAVAILABLE,
                        "reason": "neighborhood_not_in_ledger_schema",
                    }
                    continue
                if (not any(abs(thr - st) <= 1e-9
                            for st in LEDGER_THRESHOLDS)):
                    fss_out[str(side)] = {
                        "side_px": side,
                        "side_km": _r(side * PIXEL_KM, 2),
                        "status": VALIDATION_UNAVAILABLE,
                        "reason": "fss_not_archived_for_threshold",
                    }
                    continue
                stats = fss_stats(fss_vals.get((lead, tkey, side)))
                stats.update({"side_px": side,
                              "side_km": _r(side * PIXEL_KM, 2)})
                if stats["n"] == 0:
                    stats.update({
                        "status": VALIDATION_UNAVAILABLE,
                        "reason": "fss_undefined_all_cases",
                    })
                fss_out[str(side)] = stats
            cell["fss"] = fss_out
            thresholds_out[tkey] = cell
        entry.update({
            "status": "CALCOLATO",
            "sample": base["sample"]["by_lead"][str(lead)],
            "thresholds": thresholds_out,
        })
        base["leads"][str(lead)] = entry
    return base


# ---------------------------------------------------------------------------
# serie operativa (7 giorni) e confronto con nowcast_reliability_live
# ---------------------------------------------------------------------------
def _rows_of(doc):
    if not isinstance(doc, dict):
        return []
    series = doc.get("series") if isinstance(doc.get("series"), dict) else {}
    return [r for r in (series.get("rows") or []) if isinstance(r, dict)]


def _variant_of(row):
    return str(row.get("variant") or PRIMARY_VARIANT)


def aggregate_series(doc, leads=DEFAULT_LEADS, thresholds=DEFAULT_THRESHOLDS,
                     variant=PRIMARY_VARIANT):
    """Metriche dalla serie operativa ``series.rows`` (stessa forma del ledger)."""
    base = {
        "source": ("data/radar/nowcast_verification.json (schema 2, "
                   "series.rows; retention 7 giorni)"),
        "variant": variant,
        "status": VALIDATION_UNAVAILABLE,
        "reason": None,
        "period": None,
        "sample": None,
        "leads": {},
    }
    rows = _rows_of(doc)
    if not rows:
        base["reason"] = "verification_series_missing"
        return base
    verified = [r for r in rows if r.get("status") == "verified"
                and _variant_of(r) == variant]
    valid_times = sorted(str(r.get("valid_time")) for r in verified
                         if r.get("valid_time"))
    all_slots = sorted({str(r.get("source_slot")) for r in rows
                        if r.get("source_slot") is not None})
    base["status"] = "CALCOLATO"
    base["period"] = {
        "from": valid_times[0] if valid_times else None,
        "to": valid_times[-1] if valid_times else None,
        "days": len({v[:10] for v in valid_times if v}),
    }
    base["sample"] = {
        "rows": len(rows),
        "rows_verified_primary_variant": len(verified),
        "slots": len(all_slots),
        "rows_not_informative": sum(
            1 for r in rows if r.get("status") == "not_informative"
            and _variant_of(r) == variant),
        "rows_not_verifiable": sum(
            1 for r in rows if r.get("status") == "not_verifiable"),
    }
    from radar_engine import nowcast_verify as nv  # locale: evita numpy all'import
    leads = tuple(int(x) for x in leads)
    thresholds = tuple(float(t) for t in thresholds)
    for lead in leads:
        lead_rows = [r for r in verified
                     if r.get("lead_min") is not None
                     and int(r["lead_min"]) == lead]
        if not lead_rows:
            base["leads"][str(lead)] = {
                "lead_min": lead,
                "status": VALIDATION_UNAVAILABLE,
                "reason": "lead_not_in_series_rows",
            }
            continue
        thresholds_out = {}
        for thr in thresholds:
            sel = [r for r in lead_rows
                   if abs(float(r.get("threshold_mmh", -1)) - thr) <= 1e-6]
            if not sel:
                thresholds_out[_threshold_key(thr)] = {
                    "threshold_mmh": thr,
                    "status": VALIDATION_UNAVAILABLE,
                    "reason": "threshold_not_in_series_rows",
                }
                continue
            pooled = nv._pooled(sel)
            cell = {
                "threshold_mmh": thr,
                "exact": True,
                "cases": len({str(r.get("source_slot")) for r in sel
                              if r.get("source_slot") is not None}),
                "contingency": {
                    "hits": pooled["hits"], "misses": pooled["misses"],
                    "false_alarms": pooled["false_alarms"],
                    "correct_negatives": pooled["correct_negatives"],
                },
                "pod": pooled["pod"], "far": pooled["far"],
                "csi": pooled["csi_nowcast"], "bias": pooled["bias"],
                "persistence": {
                    "contingency": {
                        "hits": pooled["hits_persistenza"],
                        "misses": pooled["misses_persistenza"],
                        "false_alarms": pooled["false_alarms_persistenza"],
                        "correct_negatives":
                            pooled["correct_negatives_persistenza"],
                    },
                    "pod": pooled["pod_persistenza"],
                    "far": pooled["far_persistenza"],
                    "csi": pooled["csi_persistenza"],
                    "bias": pooled["bias_persistenza"],
                },
            }
            nc = cell["csi"]
            pc = cell["persistence"]["csi"]
            cell["beats_persistence"] = (
                bool(nc > pc) if (nc is not None and pc is not None) else None)
            thresholds_out[_threshold_key(thr)] = cell
        base["leads"][str(lead)] = {
            "lead_min": lead,
            "status": "CALCOLATO",
            "cases": len({str(r.get("source_slot")) for r in lead_rows
                          if r.get("source_slot") is not None}),
            "thresholds": thresholds_out,
        }
    return base


def compare_with_live(aggregate, live_doc):
    """Confronta i contatori aggregati con il riassunto compatto pubblicato."""
    out = {
        "source": "nowcast_reliability_live.json",
        "status": VALIDATION_UNAVAILABLE,
        "reason": None,
        "cells_compared": 0,
        "cells_match": 0,
        "all_match": None,
        "cells": [],
    }
    if not isinstance(live_doc, dict) or not isinstance(
            live_doc.get("horizons"), dict):
        out["reason"] = "live_summary_missing"
        return out
    if not isinstance(aggregate, dict) or aggregate.get("status") != "CALCOLATO":
        out["reason"] = "aggregate_unavailable"
        return out
    mismatches = []
    compared = 0
    matched = 0
    for lead_key, horizon in sorted(
            (live_doc.get("horizons") or {}).items(),
            key=lambda kv: int(kv[0])):
        thr_map = (horizon or {}).get("thresholds") or {}
        if not thr_map:
            continue
        agg_lead = (aggregate.get("leads") or {}).get(str(lead_key)) or {}
        agg_thr = agg_lead.get("thresholds") or {}
        for thr_key, live_cell in sorted(thr_map.items(),
                                         key=lambda kv: float(kv[0])):
            compared += 1
            live_now = ((live_cell or {}).get("nowcast") or {})
            cell = agg_thr.get(thr_key) or {}
            got = cell.get("contingency") or {}
            exp = {k: live_now.get(k) for k in (
                "hits", "misses", "false_alarms", "correct_negatives")}
            scores_ok = True
            for name in ("pod", "far", "csi", "bias"):
                a = cell.get(name)
                b = live_now.get(name)
                if a is None and b is None:
                    continue
                if a is None or b is None or abs(float(a) - float(b)) > 5e-5:
                    scores_ok = False
            ok = (got == exp) and scores_ok
            if ok:
                matched += 1
            else:
                mismatches.append({"lead_min": int(lead_key),
                                   "threshold_mmh": float(thr_key),
                                   "expected": exp, "got": got})
            out["cells"].append({"lead_min": int(lead_key),
                                 "threshold_mmh": float(thr_key), "match": ok})
    out["status"] = "CALCOLATO"
    out["cells_compared"] = compared
    out["cells_match"] = matched
    out["all_match"] = bool(compared > 0 and compared == matched)
    out["mismatches"] = mismatches
    if compared == 0:
        out["reason"] = "no_comparable_cells"
    return out


# ---------------------------------------------------------------------------
# MAE/RMSE e backtest
# ---------------------------------------------------------------------------
def mae_rmse_from_series(doc, variant=PRIMARY_VARIANT,
                         leads=DEFAULT_LEADS,
                         thresholds=DEFAULT_THRESHOLDS):
    """MAE/RMSE pooled dalle righe della serie che li contengono (additivi).

    Ogni riga verified porta ``mae_mmh``, ``rmse_mmh`` e ``domain_pixels``
    (n. pixel valutati). Il pooled e' pesato sui pixel:
    MAE = sum(mae_i * n_i) / sum(n_i);
    RMSE = sqrt(sum(rmse_i^2 * n_i) / sum(n_i)).
    Se nessuna riga contiene i campi -> VALIDAZIONE NON DISPONIBILE.
    """
    rows = _rows_of(doc)
    prim = [r for r in rows if r.get("status") == "verified"
            and _variant_of(r) == variant]
    with_vals = [r for r in prim
                 if r.get("mae_mmh") is not None
                 and r.get("rmse_mmh") is not None
                 and r.get("domain_pixels")]
    out = {
        "status": VALIDATION_UNAVAILABLE,
        "reason": None,
        "rows_checked_verified": len(prim),
        "rows_with_mae_rmse": len(with_vals),
        "definition": ("MAE/RMSE in mm/h sui pixel del dominio (stessa "
                       "maschera delle contingenze); pooled pesato sui "
                       "pixel: MAE=sum(mae_i*n_i)/sum(n_i), "
                       "RMSE=sqrt(sum(rmse_i^2*n_i)/sum(n_i))"),
        "by_lead": {},
    }
    if not with_vals:
        out["reason"] = (
            "no_stored_mae_rmse_in_existing_rows: il ledger v1 conserva "
            "solo istogramma 8x8 e contatori (non i raster); le righe "
            "esistenti della serie non hanno mae_mmh/rmse_mmh. Ora "
            "nowcast_verify.scores_row li calcola per le righe nuove")
        return out
    out["status"] = "CALCOLATO"
    out["reason"] = None
    for lead in leads:
        lead_rows = [r for r in with_vals
                     if int(r.get("lead_min", -1)) == int(lead)]
        if not lead_rows:
            continue
        thr_out = {}
        for thr in thresholds:
            sel = [r for r in lead_rows
                   if abs(float(r.get("threshold_mmh", -1)) - float(thr))
                   <= 1e-6]
            if not sel:
                continue
            w = sum(int(r["domain_pixels"]) for r in sel)
            mae = sum(float(r["mae_mmh"]) * int(r["domain_pixels"])
                      for r in sel) / float(w)
            rmse = math.sqrt(
                sum((float(r["rmse_mmh"]) ** 2) * int(r["domain_pixels"])
                    for r in sel) / float(w))
            thr_out[_threshold_key(thr)] = {
                "rows": len(sel), "pixels": w,
                "mae_mmh": _r(mae), "rmse_mmh": _r(rmse),
            }
        if thr_out:
            out["by_lead"][str(lead)] = thr_out
    return out


def backtest_lead_block(backtest_doc, lead=90):
    """Cita il backtest statico per un lead (senza ricalcolarlo)."""
    if not isinstance(backtest_doc, dict) or not isinstance(
            backtest_doc.get("horizons"), dict):
        return {"status": VALIDATION_UNAVAILABLE,
                "reason": "reliability_backtest_missing"}
    horizon = backtest_doc["horizons"].get(str(int(lead)))
    if not isinstance(horizon, dict):
        return {"status": VALIDATION_UNAVAILABLE,
                "reason": "lead_not_in_backtest"}
    keys = ("lead_min", "cases", "nowcast_csi", "persistence_csi",
            "csi_delta", "csi_by_threshold", "persistence_csi_by_threshold",
            "nowcast_fss", "persistence_fss", "fss_delta",
            "nowcast_beats_persistence", "low_reliability", "level")
    return {
        "status": "DISPONIBILE - backtest statico (non serie operativa)",
        "source": "data/radar/nowcast_reliability.json",
        "schema": backtest_doc.get("schema"),
        "measured_on": backtest_doc.get("measured_on"),
        "cases": backtest_doc.get("cases"),
        "days": backtest_doc.get("days"),
        "fss_side_km": backtest_doc.get("fss_side_km"),
        "csi_thresholds_mmh": backtest_doc.get("csi_thresholds_mmh"),
        "method": backtest_doc.get("method"),
        "values": {k: horizon.get(k) for k in keys if k in horizon},
        "note": ("campione separato di 24 casi / 12 giornate (2026-11-25), "
                 "FSS a 15 km; NON e' la serie operativa e non si somma a "
                 "essa"),
    }


# ---------------------------------------------------------------------------
# documento
# ---------------------------------------------------------------------------
def _default_generated_at(verification_doc):
    if isinstance(verification_doc, dict):
        if verification_doc.get("generated_at"):
            return verification_doc["generated_at"]
        series = verification_doc.get("series")
        if isinstance(series, dict) and series.get("generated_at"):
            return series["generated_at"]
    return None


def build_performance(ledger_dir=None, verification_doc=None, live_doc=None,
                      backtest_doc=None, thresholds=DEFAULT_THRESHOLDS,
                      neighborhoods=DEFAULT_NEIGHBORHOODS,
                      leads=DEFAULT_LEADS,
                      min_rain_pixels=MIN_OBS_RAIN_PIXELS,
                      sweep_thresholds=SWEEP_THRESHOLDS,
                      generated_at=None, ledger_commit=None,
                      sources_extra=None):
    """Costruisce il documento ``meteorisk.nowcast_performance/1``."""
    thresholds = tuple(float(t) for t in thresholds)
    neighborhoods = tuple(int(s) for s in neighborhoods)
    leads = tuple(int(x) for x in leads)
    gen = generated_at if generated_at is not None else _default_generated_at(
        verification_doc)

    ledger = aggregate_ledger(
        ledger_dir, thresholds=thresholds, neighborhoods=neighborhoods,
        leads=leads, min_rain_pixels=min_rain_pixels)
    if ledger_commit:
        ledger["commit"] = ledger_commit
    recent = aggregate_series(
        verification_doc, leads=leads, thresholds=thresholds)

    consistency = {
        "ledger_vs_live_summary": {
            "status": VALIDATION_UNAVAILABLE,
            "reason": "live_summary_or_ledger_missing",
        },
        "series_vs_live_summary": compare_with_live(recent, live_doc),
    }
    if (isinstance(live_doc, dict) and live_doc.get("generated_at")
            and ledger.get("status") == "CALCOLATO"):
        gen_ms = _parse_ms(live_doc.get("generated_at"))
        if gen_ms is not None:
            cutoff = gen_ms - 7 * 86400000
            window_ledger = aggregate_ledger(
                ledger_dir, thresholds=thresholds,
                neighborhoods=(), leads=leads,
                min_rain_pixels=min_rain_pixels, valid_from_ms=cutoff)
            cmp_live = compare_with_live(window_ledger, live_doc)
            cmp_live["cutoff_valid_time"] = nl.iso_from_ms(cutoff)
            cmp_live["window"] = "retention 7 giorni di nowcast_reliability_live"
            consistency["ledger_vs_live_summary"] = cmp_live

    # lead 90: serie operativa non disponibile; backtest statico citato
    for lead in leads:
        entry = ledger["leads"].get(str(lead))
        if entry is None:
            continue
        if lead == 90 and isinstance(backtest_doc, dict):
            entry["backtest_statico"] = backtest_lead_block(backtest_doc, 90)
        if lead == 45 and isinstance(backtest_doc, dict):
            bt45 = backtest_lead_block(backtest_doc, 45)
            entry["backtest_statico"] = bt45
            if bt45.get("status") == VALIDATION_UNAVAILABLE:
                entry["reason"] = (
                    "lead_not_in_official_verification_leads_and_not_in_"
                    "backtest")

    # sweep di soglie esatte ricostruite dall'istogramma (solo se il ledger
    # e' disponibile): dimostra che le soglie sui bordi sono configurabili.
    sweep = None
    if ledger.get("status") == "CALCOLATO" and sweep_thresholds:
        sw = aggregate_ledger(
            ledger_dir, thresholds=tuple(sweep_thresholds),
            neighborhoods=(), leads=LEDGER_LEADS,
            min_rain_pixels=min_rain_pixels)
        sweep = {"thresholds_mmh": [float(t) for t in sweep_thresholds],
                 "source": ("istogramma congiunto 8x8 del ledger: soglie "
                            "sui bordi esatte; soglie interne a un bin "
                            "danno solo intervalli (vedi test)"),
                 "leads": {}}
        for lead in LEDGER_LEADS:
            lentry = (sw.get("leads") or {}).get(str(lead)) or {}
            if lentry.get("status") != "CALCOLATO":
                continue
            sweep["leads"][str(lead)] = {
                k: {"cases": v.get("cases"),
                    "exact": v.get("exact"),
                    "csi": v.get("csi"), "pod": v.get("pod"),
                    "far": v.get("far"), "bias": v.get("bias")}
                for k, v in (lentry.get("thresholds") or {}).items()
            }

    mae_rmse = mae_rmse_from_series(
        verification_doc, leads=leads, thresholds=thresholds)

    doc = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "generated_at": gen,
        "title": ("Verifica storica del nowcasting: metriche calcolate sui "
                  "dati disponibili (sezione 2 del disciplinare)"),
        "pixel_km": PIXEL_KM,
        "leads_requested_min": list(leads),
        "thresholds_requested_mmh": list(thresholds),
        "neighborhoods_requested_px": list(neighborhoods),
        "definitions": dict(DEFINITIONS),
        "sources": {
            "ledger": {
                "branch": "nowcast-ledger",
                "schema": nl.SCHEMA,
                "commit": ledger_commit,
                "status": ledger.get("status"),
                "files": ledger.get("files"),
                "compressed_bytes": ledger.get("compressed_bytes"),
            },
            "verification_series": {
                "file": "data/radar/nowcast_verification.json",
                "schema": (verification_doc or {}).get("schema")
                if isinstance(verification_doc, dict) else None,
                "generated_at": (verification_doc or {}).get("generated_at")
                if isinstance(verification_doc, dict) else None,
                "status": recent.get("status"),
            },
            "reliability_live": {
                "file": "data/radar/nowcast_reliability_live.json",
                "generated_at": (live_doc or {}).get("generated_at")
                if isinstance(live_doc, dict) else None,
            },
            "reliability_backtest": {
                "file": "data/radar/nowcast_reliability.json",
                "measured_on": (backtest_doc or {}).get("measured_on")
                if isinstance(backtest_doc, dict) else None,
                "cases": (backtest_doc or {}).get("cases")
                if isinstance(backtest_doc, dict) else None,
                "days": (backtest_doc or {}).get("days")
                if isinstance(backtest_doc, dict) else None,
            },
        },
        "methodology": {
            "operational_ledger": (
                "contingenze pooled sui pixel delle celle (lead, soglia) "
                "dei record del ledger con n_obs_rain >= %d (stessa soglia "
                "di nowcast_verify: sotto -> not_informative); FSS = "
                "statistica sui casi del valore archiviato dal ledger al "
                "momento dell'ingestione" % min_rain_pixels),
            "recent_7d": (
                "serie operativa schema 2 (retention 7 giorni), variante "
                "%s; stesse formule (_pooled) del verifier" % PRIMARY_VARIANT),
            "consistency": (
                "i contatori del ledger filtrati sulla finestra di 7 giorni "
                "di nowcast_reliability_live.json devono coincidere "
                "esattamente (9 celle lead x soglia) e i punteggi arrotondati "
                "a 4 decimali devono coincidere"),
            "not_available": ("un blocco con status %s e' assente dai dati, "
                              "non un valore pari a zero" % VALIDATION_UNAVAILABLE),
        },
        "operational_ledger": ledger,
        "recent_7d": recent,
        "consistency": consistency,
        "threshold_sweep": sweep,
        "mae_rmse": mae_rmse,
        "lead_45": {
            "status": VALIDATION_UNAVAILABLE,
            "reason": ("lead_not_in_official_verification_leads_and_not_in_"
                       "backtest"),
            "official_leads": list(nf_official_leads()),
            "note": ("il payload del nowcast produce il lead +45 (frame del "
                     "player), ma la verifica operativa e il ledger v1 "
                     "coprono solo 15/30/60 e il backtest statico 30..180 "
                     "non include +45: nessun risultato verificato"),
        },
        "lead_90_operational": {
            "status": VALIDATION_UNAVAILABLE,
            "reason": "lead_not_in_official_verification_leads",
            "official_leads": list(nf_official_leads()),
            "backtest_statico": backtest_lead_block(backtest_doc, 90),
        },
        "geographic_breakdown": {
            "status": VALIDATION_UNAVAILABLE,
            "reason": "ledger_v1_and_series_have_no_spatial_breakdown",
            "requested_areas": ["nord", "centro", "sud", "isole",
                                "montagna", "pianura", "costa"],
            "note": ("il ledger v1 aggrega sull'intero dominio (nessuna "
                     "coordinata); la serie 7g conserva solo il picco e i "
                     "centroidi di errore per riga. Serve un ledger v2 con "
                     "contatori per area (NOWCAST_ARCHIVE_SPEC.md)"),
        },
        "limits": [
            "Ledger lungo: 37 giorni UTC (2026-11-23 .. 2026-12-29), 5390 "
            "slot; e' una finestra operativa, non una climatologia e non "
            "una validazione indipendente (nessun periodo di holdout).",
            "Lead operativi verificati: 15/30/60 min. +45 e +90 non sono "
            "misurati dalla serie operativa ne' archiviati nel ledger v1; "
            "per +90 esiste solo il backtest statico di 24 casi/12 giornate "
            "(2026-11-25), citato senza ricalcolo.",
            "FSS: statistiche per caso (media/mediana/p10/p90) su intorni "
            "di 9/25/49 px (9/25/49 km); il ledger non conserva i raster, "
            "quindi non si puo' ricalcolare l'FSS con altri intorni ne' "
            "fare pooling spaziale diverso.",
            "MAE/RMSE storici non disponibili: il ledger v1 conserva "
            "istogramma 8x8 (bin superiore [20, inf)) e contatori, non i "
            "campi; ora il verifier registra mae_mmh/rmse_mmh per le righe "
            "nuove della serie (retention 7 giorni).",
            "Ripartizione geografica non disponibile: nessuna informazione "
            "spaziale nei record del ledger v1.",
            "Contingenza pooled sui pixel: i pixel non sono indipendenti; "
            "la numerosita' del campione e' il numero di casi (slot x lead), "
            "non il numero di pixel.",
            "Persistenza non presente nel ledger v1: il confronto con la "
            "persistenza e' disponibile nella serie operativa 7g e nel "
            "backtest statico, non nei 37 giorni.",
            "Variante primaria no_orog (orographic_enhancement.enabled=false "
            "in config.py); la variante orog resta nella serie 7g per l'A/B.",
            "Nessun confronto con nowcast indipendenti o con un'advezione "
            "semplice separata: la persistenza e' l'unico riferimento "
            "archiviato (il nowcast e' gia' trasporto a flusso ottico).",
        ],
        "reproduction": {
            "script": "scripts/quality/nowcast_performance.py",
            "commands": [
                ("python -m scripts.quality.nowcast_performance "
                 "--ledger-dir <snapshot>/nowcast_ledger "
                 "--ledger-commit <sha> "
                 "--verification data/radar/nowcast_verification.json "
                 "--live data/radar/nowcast_reliability_live.json "
                 "--backtest data/radar/nowcast_reliability.json "
                 "--out docs/NOWCAST_PERFORMANCE.json"),
                "python -m pytest scripts/tests/test_nowcast_performance.py "
                "scripts/tests/radar_engine/test_nowcast_archive_verify.py "
                "scripts/tests/radar_engine/test_nowcast_ledger.py -q",
            ],
            "ledger_branch": "nowcast-ledger (ORPHAN, un file per giorno UTC)",
            "ledger_snapshot": ("git archive --remote non supportato da "
                                "GitHub: usare l'API tarball del commit del "
                                "branch nowcast-ledger e leggere "
                                "nowcast_ledger/YYYY/MM/DD.bin.zst"),
        },
        "validation_summary": {
            "computed_from_ledger": (
                "POD, FAR, CSI, bias per lead 15/30/60 x soglie 0.5/2.0/5.0; "
                "FSS multi-scala 9/25/49 km; sweep soglie su bordi "
                "dell'istogramma"),
            "computed_from_series_7d": (
                "stesse metriche + persistenza + controllo di coerenza con "
                "nowcast_reliability_live.json"),
            "unavailable": [
                "lead 45 (nessuna serie verificata archiviata)",
                "lead 90 serie operativa (solo backtest statico 24 casi)",
                "MAE/RMSE storici (non archiviati)",
                "ripartizione geografica per area",
                "persistenza sul ledger lungo (non archiviata)",
            ],
            "independent_validation": (
                "NON ESEGUITA: i dati sono la verifica operativa del "
                "nowcast contro l'osservato DPC SRI; nessun holdout "
                "temporale ne' secondo dataset radar indipendente; il "
                "backtest 2026-11-25 e' anch'esso sullo stesso prodotto"),
        },
    }
    if isinstance(sources_extra, dict):
        for key, value in sources_extra.items():
            if key == "ledger" and isinstance(value, dict):
                doc["sources"]["ledger"].update(value)
            else:
                doc["sources"][key] = value
    return doc


def nf_official_leads():
    """Lead ufficiali dal motore (import locale per non caricare numpy se non
    serve)."""
    try:
        from radar_engine import nowcast_field as nf
        return tuple(int(x) for x in nf.OFFICIAL_LEADS)
    except Exception:  # pragma: no cover
        return (15, 30, 60)


def render(doc):
    return json.dumps(doc, ensure_ascii=False, allow_nan=False,
                      indent=1, sort_keys=True) + "\n"


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json_or_none(path):
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _parse_int_list(text):
    return tuple(int(x.strip()) for x in str(text).split(",") if x.strip())


def _parse_float_list(text):
    return tuple(float(x.strip()) for x in str(text).split(",")
                 if x.strip())


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=("Metriche storiche del nowcasting: ledger lungo + serie "
                     "operativa + backtest (NOWCAST_PERFORMANCE.json)"))
    ap.add_argument("--ledger-dir", default=None,
                    help="directory nowcast_ledger (YYYY/MM/DD.bin.zst)")
    ap.add_argument("--ledger-commit", default=None,
                    help="commit del branch nowcast-ledger dello snapshot")
    ap.add_argument("--verification",
                    default="data/radar/nowcast_verification.json")
    ap.add_argument("--live", default="data/radar/nowcast_reliability_live.json")
    ap.add_argument("--backtest", default="data/radar/nowcast_reliability.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--thresholds", default="0.5,2.0,5.0")
    ap.add_argument("--neighborhoods", default="9,25,49")
    ap.add_argument("--leads", default="15,30,45,60,90")
    ap.add_argument("--min-rain-pixels", type=int, default=MIN_OBS_RAIN_PIXELS)
    ap.add_argument("--generated-at", default=None,
                    help="istante del documento (default: generated_at della "
                         "serie di verifica)")
    args = ap.parse_args(argv)

    verification = _load_json_or_none(args.verification)
    live = _load_json_or_none(args.live)
    backtest = _load_json_or_none(args.backtest)
    sources_extra = {}
    for key, path in (("verification_series", args.verification),
                      ("reliability_live", args.live),
                      ("reliability_backtest", args.backtest)):
        if path and os.path.isfile(path):
            sources_extra.setdefault(key, {})["sha256"] = _sha256_file(path)
            sources_extra[key]["bytes"] = os.path.getsize(path)

    doc = build_performance(
        ledger_dir=args.ledger_dir, verification_doc=verification,
        live_doc=live, backtest_doc=backtest,
        thresholds=_parse_float_list(args.thresholds),
        neighborhoods=_parse_int_list(args.neighborhoods),
        leads=_parse_int_list(args.leads),
        min_rain_pixels=args.min_rain_pixels,
        generated_at=args.generated_at, ledger_commit=args.ledger_commit,
        sources_extra=sources_extra)
    text = render(doc)
    out_dir = os.path.dirname(os.path.abspath(args.out)) or "."
    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("[INFO] NOWCAST_PERFORMANCE scritto: %s (%d B)" % (
        args.out, len(text.encode("utf-8"))))
    ledger = doc.get("operational_ledger") or {}
    if ledger.get("status") == "CALCOLATO":
        print("[INFO] ledger: %d record, %d slot, %s .. %s, %d giorni" % (
            ledger["sample"]["records"], ledger["sample"]["slots"],
            ledger["period"]["from"], ledger["period"]["to"],
            ledger["period"]["days"]))
    else:
        print("[INFO] ledger: %s (%s)" % (ledger.get("status"),
                                          ledger.get("reason")))
    for key in ("ledger_vs_live_summary", "series_vs_live_summary"):
        c = (doc.get("consistency") or {}).get(key) or {}
        print("[INFO] coerenza %s: %s (%s/%s celle)" % (
            key, c.get("status"), c.get("cells_match"), c.get("cells_compared")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
