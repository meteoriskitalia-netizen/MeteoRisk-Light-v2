#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit dell'incertezza (intervento 9, sezione 9 del disciplinare).

Produce il documento macchina-leggibile ``docs/UNCERTAINTY_AUDIT.json``
(schema ``meteorisk.uncertainty_audit/1``) con MISURE, non stime, su dove
l'incertezza e' gia' presente nel sistema e su cosa manca:

- **Tipi di incertezza A-G** (sezione 9.1): per ciascuno, dove nasce nel
  sistema, cosa e' quantificato (con numeri misurati) e cosa no.
- **Ensemble nowcast** (``scripts/radar_engine/nowcast_ensemble.py`` +
  ``data/radar/nowcast.json``): costanti reali via AST (20 membri, 5 soglie,
  quantili p10/p50/p90, 12 lead 5..60, 5 immagini per lead = 60 WebP), stato del
  rumore di banda, perturbazione del moto, spread e probabilita' del payload.
- **Verifica e affidabilita' del nowcast**: ``reliability_by_lead`` (backtest
  statico 24 casi / 12 giorni, 6 orizzonti), ``nowcast_reliability_live.json``
  (casi, giorni, 3 lead ufficiali, 3 soglie, orizzonte di prodotto +60), blocco
  ``verification`` (49 casi, 9 celle lead x soglia, decision rule) e
  ``bias_by_lead``.
- **Ensemble puntuale lato client**: 7 modelli, 18 variabili (14 dirette + 4
  derivate), whitelist per modello, statistiche calcolate (min/max/p25/p75,
  media dall'API), barre di superamento (solo ``snowfall``), fetch on-demand
  dall'API Open-Meteo (nessun payload ensemble nel repo).
- **Dataset puntuale** (``data/latest/meteorisk-points.json``): 306 punti,
  2 modelli (``best_match``, ``ecmwf_ifs``), 72 ore, 52 parametri orari,
  ``precipitation_probability`` 44.064/44.064 non nulli, celle nulle.
- **Campi di incertezza nei payload**: conteggio di ``null_reason`` per file,
  blocchi di incertezza di ``nowcast.json``, stato di ``domain_mask``.
- **Colori** (sezione 9.3): palette probabilita' nowcast vs legenda intensita'
  vs palette di rischio vs palette di affidabilita' del dato, con distanze RGB
  misurate; uso o non uso del verde.
- **Etichette**: conteggio delle diciture "frequenza ensemble", "non
  probabilita' fisica calibrata", "incertezza del moto"; occorrenze di
  "calibrat" nel blocco ensemble puntuale (0).
- **Tracking**: cono e ensemble 200 -> 24 traiettorie (``nwp_motion.py``),
  ``probability_calibrated=false``.
- **Gap** U1-U10 con evidenza e proposta, **stato sezione 14** (soli stati
  ammessi) e limiti.

Semantica "nessun valore inventato"
-----------------------------------
- Tutte le cifre vengono dai file del repository (snapshot ``base``).
- I file live (``data/radar/*.json``, ``data/latest/meteorisk-points.json``)
  sono una FOTOGRAFIA: ``generated_from.inputs`` ne registra sha256 e byte.
- Deterministico: nessun campo dipende dall'ora di esecuzione.

Uso::

    python -m scripts.quality.uncertainty_audit --out docs/UNCERTAINTY_AUDIT.json

oppure (stessi default risolti dalla root del repo)::

    python scripts/quality/uncertainty_audit.py
"""
from __future__ import annotations

import argparse
import ast
import colorsys
import hashlib
import json
import math
import re
from pathlib import Path

SCHEMA = "meteorisk.uncertainty_audit/1"
TOOL_VERSION = "1.0.0"
_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_STATES = (
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
)

UNCERTAINTY_TYPES = (
    ("A", "Incertezza osservativa"),
    ("B", "Incertezza del modello"),
    ("C", "Incertezza temporale"),
    ("D", "Incertezza spaziale"),
    ("E", "Incertezza algoritmica"),
    ("F", "Incertezza dovuta alla copertura"),
    ("G", "Incertezza di classificazione"),
)


# --------------------------------------------------------------------------- #
# Utilita' I/O e misure
# --------------------------------------------------------------------------- #
def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _file_meta(path: Path, root: Path | None = None) -> dict | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    rel = None
    if root is not None:
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = str(path)
    return {"path": rel, "bytes": len(raw), "sha256": _sha256_bytes(raw)}


def _read_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _count_key(obj, key: str) -> int:
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                n += 1
            n += _count_key(v, key)
    elif isinstance(obj, list):
        for x in obj:
            n += _count_key(x, key)
    return n


def _round(x, nd=6):
    if isinstance(x, bool) or x is None:
        return x
    if isinstance(x, (int, float)):
        return round(float(x), nd)
    return x


# --------------------------------------------------------------------------- #
# Estrazione costanti (AST, nessuna importazione del motore)
# --------------------------------------------------------------------------- #
def _eval_node(node: ast.AST, ns: dict):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Dict):
        out = {}
        for k, v in zip(node.keys, node.values):
            if k is None:
                raise ValueError("dict unpack non supportato")
            out[_eval_node(k, ns)] = _eval_node(v, ns)
        return out
    if isinstance(node, ast.List):
        return [_eval_node(x, ns) for x in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_eval_node(x, ns) for x in node.elts)
    if isinstance(node, ast.Set):
        return {_eval_node(x, ns) for x in node.elts}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval_node(node.operand, ns)
        return -v if isinstance(node.op, ast.USub) else +v
    if isinstance(node, ast.BinOp):
        a = _eval_node(node.left, ns)
        b = _eval_node(node.right, ns)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            return a / b
        raise ValueError("binop non supportato")
    if isinstance(node, ast.Name):
        if node.id in ns:
            return ns[node.id]
        raise KeyError(node.id)
    if isinstance(node, ast.Subscript):
        base = _eval_node(node.value, ns)
        idx = _eval_node(node.slice, ns)
        return base[idx]
    raise ValueError("nodo non supportato: %s" % type(node).__name__)


def _literal_constants(path: Path) -> dict:
    """Costanti letterali di modulo (assegnazioni semplici Name = literal)."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    ns: dict = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            try:
                ns[name] = _eval_node(node.value, ns)
            except Exception:
                continue
    return ns


def _jsonable(value):
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


def _function_names(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [n.name for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _resolve_app_html(root: Path) -> Path:
    vt = (root / "VERSION").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^APP_FILE=(.+)$", vt, re.M)
    if not m:
        raise FileNotFoundError("APP_FILE assente in VERSION")
    return root / m.group(1).strip()


def _parse_version(root: Path) -> dict:
    vt = (root / "VERSION").read_text(encoding="utf-8", errors="replace")
    out = {"app_version": None, "build": None, "release_date": None, "app_file": None}
    m = re.search(r"^VERSION=([0-9][0-9.]+)$", vt, re.M)
    if m and len(m.group(1).split(".")) == 4:
        out["app_version"] = m.group(1)
    b = re.search(r"^BUILD=(\d+)$", vt, re.M)
    if b:
        out["build"] = int(b.group(1))
    d = re.search(r"^DATE=([0-9-]+)$", vt, re.M)
    if d:
        out["release_date"] = d.group(1)
    f = re.search(r"^APP_FILE=(.+)$", vt, re.M)
    if f:
        out["app_file"] = f.group(1).strip()
    return out


def load_design(root: Path) -> dict:
    re_dir = root / "scripts" / "radar_engine"
    forecast_ns = _literal_constants(re_dir / "forecast.py")
    ns = {"_SPEED_RANGE_KMH": forecast_ns.get("SPEED_RANGE_KMH")}
    ns["SPEED_RANGE_KMH"] = forecast_ns.get("SPEED_RANGE_KMH")
    cfg_tree = ast.parse((re_dir / "config.py").read_text(encoding="utf-8"))
    config = None
    for node in cfg_tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id == "CONFIG":
            config = _eval_node(node.value, ns)
            break
    if not isinstance(config, dict):
        raise ValueError("CONFIG non risolvibile da config.py")
    ens = _literal_constants(re_dir / "nowcast_ensemble.py")
    nwp = _literal_constants(re_dir / "nwp_motion.py")
    rel_live = _literal_constants(re_dir / "nowcast_reliability_live.py")
    ver = _literal_constants(re_dir / "nowcast_verify.py")

    ens_cfg = config.get("ensemble") or {}
    ens_cfg_keys = [
        "enabled", "members", "motion_parallel_ms", "motion_perpendicular_ms",
        "advection_mode", "motion_mode", "integration", "motion_block_km",
        "deformation_fraction", "motion_inflation", "noise_inflation",
        "mass_conservation", "intensity_sigma", "intensity_block_km",
        "occurrence_scale", "occurrence_block_km", "occurrence_max_intensity",
        "tail_factor", "tail_dispersion", "tail_percentile", "noise_method",
        "thresholds_mmh", "prob_decimals", "prob_image_threshold_mmh",
        "image_thresholds_mmh", "band_noise", "leads_min",
    ]
    ens_keys = [
        "SCHEMA", "METHOD", "METHOD_MOTION", "MEMBERS", "MOTION_PARALLEL_MS",
        "MOTION_PERPENDICULAR_MS", "PARALLEL_LEVELS", "PERPENDICULAR_LEVELS",
        "THRESHOLDS_MMH", "QUANTILES", "PROB_DECIMALS", "NOISE_METHOD",
        "OCCURRENCE_BLOCK_KM", "INTENSITY_BLOCK_KM", "OCCURRENCE_MAX_DRY",
        "MOTION_MODE", "MOTION_BLOCK_KM", "DEFORMATION_FRACTION",
        "DEFORMATION_SCALE_KM", "MAX_PERTURBATION_MS", "COHERENCE_FULL",
        "WEAK_MOTION_KMH", "RAIN_MIN_MMH", "PROB_PALETTE", "PROB_ALPHA_MIN",
        "PROB_ALPHA_FULL", "PROB_ALPHA_MAX", "PROB_IMAGE_SMOOTH_PX",
        "WEBP_QUALITY", "PROB_LEGEND_TICKS", "PROB_LUT_STEPS",
    ]
    nwp_keys = [
        "N_MEMBERS", "MEMBERS_PUBLISHED", "ENSEMBLE_OFFSETS_MIN",
        "SPREAD_OFFSETS_MIN", "HYPOTHESIS_ORDER", "ENSEMBLE_METHOD",
        "METHOD", "MEMBER_DECIMALS", "TRACKER_SIGMA_SPEED_KMH",
        "TRACKER_SIGMA_DIR_DEG", "SIGMA_SPEED_FLOOR_KMH",
        "SIGMA_DIR_FLOOR_DEG", "SIGMA_SPEED_CAP_KMH", "SIGMA_DIR_CAP_DEG",
    ]
    fc_keys = [
        "HORIZON_MIN", "STEP_MIN", "OFFSETS_MIN", "METHOD",
        "_CONE_MIN_KM", "_CONE_DEFAULT_KM", "_CONE_GROWTH_KM_MIN",
        "_CONE_CROSS_RATIO", "_CONE_VERTICES", "_CONE_SHAPE",
        "_CONE_BASIS", "_CONE_BAND_LEVELS", "_CONE_BAND_SCALES",
        "_CONE_BAND_P50_KM_30", "_CONE_BAND_P75_KM_30",
        "_CONE_BAND_P90_KM_30", "_PROBABILITY_NULL_REASON",
        "_SPEED_RANGE_KMH", "SPEED_RANGE_KMH",
    ]
    return _jsonable({
        "config_ensemble": {k: ens_cfg.get(k) for k in ens_cfg_keys
                            if k in ens_cfg},
        "ensemble_constants": {k: ens.get(k) for k in ens_keys},
        "nwp_motion_constants": {k: nwp.get(k) for k in nwp_keys},
        "forecast_constants": {k: forecast_ns.get(k) for k in fc_keys},
        "reliability_live_constants": {
            k: rel_live.get(k) for k in (
                "SCHEMA", "OUTPUT_NAME", "BACKTEST_NAME", "PRIMARY_VARIANT",
                "EXTRA_REPORT_LEADS", "BACKTEST_LEADS")
        },
        "nowcast_verify_constants": {
            k: ver.get(k) for k in (
                "SCHEMA", "SCHEMA_VERSION", "PREVIOUS_SCHEMA", "SERIES_SCHEMA",
                "SERIES_RETENTION_DAYS", "GRACE_MIN", "MIN_OBS_RAIN_PIXELS")
        },
    })


# --------------------------------------------------------------------------- #
# Ensemble nowcast
# --------------------------------------------------------------------------- #
def audit_nowcast_ensemble(root: Path, design: dict) -> dict:
    path = root / "data" / "radar" / "nowcast.json"
    d = _read_json(path)
    e = d.get("ensemble") or {}
    leads = e.get("leads") or {}
    lead_ids = sorted(int(k) for k in leads.keys())
    all_images: list[str] = []
    stats_per_lead = {}
    spread_means = []
    spread_maxes = []
    prob05_max = []
    quantile_keys = set()
    for k in sorted(leads.keys(), key=int):
        v = leads[k]
        imgs = v.get("images") or {}
        all_images.extend(str(x) for x in imgs.values())
        st = v.get("stats") or {}
        sm = st.get("spread_mean_mmh")
        sx = st.get("spread_max_mmh")
        if isinstance(sm, (int, float)):
            spread_means.append(float(sm))
        if isinstance(sx, (int, float)):
            spread_maxes.append(float(sx))
        p05 = ((st.get("prob") or {}).get("prob_0p5") or {}).get("max")
        if isinstance(p05, (int, float)):
            prob05_max.append(float(p05))
        quantile_keys.update((st.get("quantiles") or {}).keys())
        stats_per_lead[k] = {
            "spread_mean_mmh": sm, "spread_max_mmh": sx,
            "prob_0p5_max": p05,
            "images": len(imgs),
        }
    exists = sum(1 for n in all_images
                 if (root / "data" / "radar" / n).exists())
    codes = _function_names(root / "scripts" / "radar_engine" / "nowcast_ensemble.py")
    limits = e.get("limits") or ""
    ns = design["ensemble_constants"]
    payload = {
        "schema": e.get("schema"),
        "enabled": e.get("enabled"),
        "applied": e.get("applied"),
        "null_reason": e.get("null_reason"),
        "method": e.get("method"),
        "members": e.get("members"),
        "thresholds_mmh": e.get("thresholds_mmh"),
        "prob_decimals": e.get("prob_decimals"),
        "prob_image_threshold_mmh": e.get("prob_image_threshold_mmh"),
        "image_thresholds_mmh": e.get("image_thresholds_mmh"),
        "image_smoothing_px": e.get("image_smoothing_px"),
        "legend_entries": len(e.get("legend") or []),
        "legend_ticks": e.get("legend_ticks"),
        "legend_unit": e.get("legend_unit"),
        "leads_count": len(lead_ids),
        "lead_ids_min": lead_ids,
        "images_per_lead": sorted(set(
            (v.get("images") or {}).__len__() for v in leads.values())),
        "images_total": len(all_images),
        "images_unique": len(set(all_images)),
        "images_present_on_disk": exists,
        "image_names_sample": sorted(set(all_images))[:6],
        "cost_seconds": e.get("cost_seconds"),
        "noise": {
            "method": (e.get("noise") or {}).get("method"),
            "applied": (e.get("noise") or {}).get("applied"),
            "bands": (e.get("noise") or {}).get("bands"),
            "gains_source": (e.get("noise") or {}).get("gains_source"),
            "support": (e.get("noise") or {}).get("support"),
            "support_renorm": (e.get("noise") or {}).get("support_renorm"),
            "noise_renorm": (e.get("noise") or {}).get("noise_renorm"),
            "tail_dispersion": (e.get("noise") or {}).get("tail_dispersion"),
            "post_transform_applied": (e.get("noise") or {}).get("post_transform_applied"),
        },
        "motion_perturbation": {
            "parallel_ms": (e.get("motion_perturbation") or {}).get("parallel_ms"),
            "perpendicular_ms": (e.get("motion_perturbation") or {}).get("perpendicular_ms"),
            "mode": (e.get("motion_perturbation") or {}).get("mode"),
            "integration": (e.get("motion_perturbation") or {}).get("integration"),
            "block_km": (e.get("motion_perturbation") or {}).get("block_km"),
            "deformation_fraction": (e.get("motion_perturbation") or {}).get("deformation_fraction"),
            "motion_inflation": (e.get("motion_perturbation") or {}).get("motion_inflation"),
            "noise_inflation": (e.get("motion_perturbation") or {}).get("noise_inflation"),
            "instability_factor": ((e.get("motion_perturbation") or {}).get("instability") or {}).get("factor"),
            "coherence": ((e.get("motion_perturbation") or {}).get("instability") or {}).get("coherence"),
            "median_speed_kmh": ((e.get("motion_perturbation") or {}).get("instability") or {}).get("median_speed_kmh"),
        },
        "stats_live": {
            "leads_with_spread_mean_positive": sum(1 for x in spread_means if x > 0),
            "spread_mean_max_mmh": max(spread_means) if spread_means else None,
            "spread_max_mmh_max": max(spread_maxes) if spread_maxes else None,
            "leads_with_spread_max_positive": sum(1 for x in spread_maxes if x > 0),
            "prob_0p5_max_over_leads": max(prob05_max) if prob05_max else None,
            "quantiles_keys": sorted(quantile_keys),
            "per_lead": stats_per_lead,
        },
        "limits_mentions_frequency": "frequenza di ensemble" in limits,
        "limits_mentions_not_calibrated": "NON calibrata in produzione" in limits,
        "limits_mentions_no_env_perturbation": "Nessuna perturbazione dell'ambiente" in limits,
        "limits_text": limits,
        "payload_limits_declared": bool(limits),
    }
    return {
        "code": {
            "module": "scripts/radar_engine/nowcast_ensemble.py",
            "functions": codes,
            "functions_count": len(codes),
            "constants": ns,
        },
        "payload": payload,
    }


# --------------------------------------------------------------------------- #
# Affidabilita' e verifica del nowcast
# --------------------------------------------------------------------------- #
def audit_nowcast_reliability(root: Path) -> dict:
    nc = _read_json(root / "data" / "radar" / "nowcast.json")
    rel = nc.get("reliability_by_lead") or {}
    rel_static = _read_json(root / "data" / "radar" / "nowcast_reliability.json")
    rel_live = _read_json(root / "data" / "radar" / "nowcast_reliability_live.json")
    ver = nc.get("verification") or {}
    bias = nc.get("bias_by_lead") or {}
    low_rel = nc.get("low_reliability_over_min")
    horizons = rel.get("horizons") or {}
    hz_out = {}
    for k, v in horizons.items():
        hz_out[k] = {
            "lead_min": v.get("lead_min"),
            "cases": v.get("cases"),
            "nowcast_csi": v.get("nowcast_csi"),
            "persistence_csi": v.get("persistence_csi"),
            "csi_delta": v.get("csi_delta"),
            "nowcast_fss": v.get("nowcast_fss"),
            "persistence_fss": v.get("persistence_fss"),
            "fss_delta": v.get("fss_delta"),
            "nowcast_beats_persistence": v.get("nowcast_beats_persistence"),
            "low_reliability": v.get("low_reliability"),
            "level": v.get("level"),
        }
    # lead con blocco reliability nel payload
    leads_rel = []
    for item in (nc.get("leads") or []):
        if item.get("reliability"):
            leads_rel.append(int(item.get("lead_min")))
    # incoerenza doc vs JSON misurata (non stimata)
    doc_path = root / "docs" / "NOWCAST_RELIABILITY.md"
    doc_txt = doc_path.read_text(encoding="utf-8", errors="replace") if doc_path.exists() else ""
    csi30 = (horizons.get("30") or {}).get("nowcast_csi")
    csi30_s = ("%.3f" % csi30) if isinstance(csi30, (int, float)) else None
    csi30_s4 = ("%.4f" % csi30) if isinstance(csi30, (int, float)) else None
    static_payload = {
        "schema": rel.get("schema"),
        "measured_on": rel.get("measured_on"),
        "method": rel.get("method"),
        "days": rel.get("days"),
        "anchors": rel.get("anchors"),
        "cases": rel.get("cases"),
        "csi_thresholds_mmh": rel.get("csi_thresholds_mmh"),
        "fss_side_km": rel.get("fss_side_km"),
        "official_leads_unchanged": rel.get("official_leads_unchanged"),
        "loses_to_persistence_from_min": rel.get("loses_to_persistence_from_min"),
        "limits": rel.get("limits"),
        "horizons_count": len(hz_out),
        "horizons": hz_out,
        "all_csi_delta_positive": all(
            (v.get("csi_delta") or 0) > 0 for v in hz_out.values()),
        "all_fss_delta_positive": all(
            (v.get("fss_delta") or 0) > 0 for v in hz_out.values()),
        "low_reliability_from_horizon": next(
            (k for k, v in hz_out.items() if v.get("low_reliability")), None),
        "lead_reliability_present_in_leads": leads_rel,
        "low_reliability_over_min_payload": low_rel,
        "file_matches_payload": (
            rel_static.get("cases") == rel.get("cases")
            and rel_static.get("measured_on") == rel.get("measured_on")),
    }
    doc_consistency = {
        "doc": "docs/NOWCAST_RELIABILITY.md",
        "json_nowcast_csi_30": csi30,
        "json_nowcast_csi_30_3dec": csi30_s,
        "json_nowcast_csi_30_4dec": csi30_s4,
        "doc_contains_json_value": bool(
            (csi30_s and csi30_s in doc_txt) or (csi30_s4 and csi30_s4 in doc_txt)),
        "doc_contains_old_0_518": "0.518" in doc_txt,
        "stale_doc_detected": bool(
            (csi30_s and csi30_s not in doc_txt)
            and (csi30_s4 and csi30_s4 not in doc_txt)
            and "0.518" in doc_txt),
    }
    # reliability live
    live_hz = {}
    live_cells = 0
    for k, v in (rel_live.get("horizons") or {}).items():
        thrs = v.get("thresholds") or {}
        entry = {
            "lead_min": v.get("lead_min"),
            "official": v.get("official"),
            "cases": v.get("cases"),
            "null_reason": v.get("null_reason"),
            "thresholds": {},
        }
        for thr, e in thrs.items():
            nc_m = e.get("nowcast") or {}
            pe_m = e.get("persistence") or {}
            entry["thresholds"][thr] = {
                "cases": e.get("cases"),
                "verified_rows": e.get("verified_rows"),
                "nowcast": {kk: nc_m.get(kk) for kk in ("pod", "far", "csi", "bias")},
                "persistence_csi": pe_m.get("csi"),
            }
            live_cells += 1
        live_hz[k] = entry
    sp = rel_live.get("sample") or {}
    live_payload = {
        "schema": rel_live.get("schema"),
        "generated_at": rel_live.get("generated_at"),
        "measured_on": rel_live.get("measured_on"),
        "cases": rel_live.get("cases"),
        "days": rel_live.get("days"),
        "variant": rel_live.get("variant"),
        "thresholds_mmh": rel_live.get("thresholds_mmh"),
        "leads_official_min": rel_live.get("leads_official_min"),
        "sample": {k: sp.get(k) for k in (
            "cases", "days", "slots", "first_valid_time", "last_valid_time",
            "rows", "rows_primary_variant", "rows_verified",
            "rows_not_informative", "rows_not_verifiable", "retention_days")},
        "horizons": live_hz,
        "cells_measured": live_cells,
        "lead_90_present": "90" in (rel_live.get("horizons") or {}),
        "lead_90_null_reason": ((rel_live.get("horizons") or {}).get("90") or {}).get("null_reason"),
        "limits_count": len(rel_live.get("limits") or []),
        "limits": rel_live.get("limits"),
        "backtest_by_lead_leads": sorted(((rel_live.get("reliability_backtest") or {}).get("by_lead") or {}).keys(), key=int),
    }
    # verification block
    ver_cells = {}
    wins = 0
    total = 0
    for k, e in (ver.get("leads") or {}).items():
        n = e.get("nowcast") or {}
        p = e.get("persistence") or {}
        ver_cells[k] = {
            "lead_min": e.get("lead_min"),
            "threshold_mmh": e.get("threshold_mmh"),
            "rain_pixels": e.get("rain_pixels"),
            "cases_with_rain": e.get("cases_with_rain"),
            "nowcast_csi": n.get("csi"),
            "persistence_csi": p.get("csi"),
            "nowcast_pod": n.get("pod"),
            "nowcast_far": n.get("far"),
            "mean_case_csi_nowcast": e.get("mean_case_csi_nowcast"),
            "mean_case_csi_persistence": e.get("mean_case_csi_persistence"),
        }
        total += 1
        if isinstance(n.get("csi"), (int, float)) and isinstance(p.get("csi"), (int, float)) \
                and n["csi"] > p["csi"]:
            wins += 1
    ver_payload = {
        "schema": ver.get("schema"),
        "status": ver.get("status"),
        "beats_persistence": ver.get("beats_persistence"),
        "null_reason": ver.get("null_reason"),
        "cases_total": ver.get("cases_total"),
        "cases_with_rain": ver.get("cases_with_rain"),
        "rain_pixels_total": ver.get("rain_pixels_total"),
        "publish_scores": ver.get("publish_scores"),
        "publish_rule": ver.get("publish_rule"),
        "decision_rule": ver.get("decision_rule"),
        "window": ver.get("window"),
        "generated_at": ver.get("generated_at"),
        "summary_generated_at": ver.get("summary_generated_at"),
        "cells_count": total,
        "cells_nowcast_csi_better": wins,
        "cells": ver_cells,
        "series_summary": ver.get("series_summary"),
        "bias_by_lead": {
            "metric": bias.get("metric"),
            "formula": bias.get("formula"),
            "threshold_mmh": bias.get("threshold_mmh"),
            "limit": bias.get("limit"),
            "leads": bias.get("leads"),
            "by_lead": {k: {"bias": (v or {}).get("bias"), "n_rows": (v or {}).get("n_rows")}
                        for k, v in (bias.get("by_lead") or {}).items()},
            "warning": bias.get("warning"),
            "null_reason": bias.get("null_reason"),
        },
    }
    return {
        "static_backtest": static_payload,
        "static_doc_consistency": doc_consistency,
        "live": live_payload,
        "verification": ver_payload,
    }


# --------------------------------------------------------------------------- #
# Dataset puntuale e accordo fra modelli
# --------------------------------------------------------------------------- #
def audit_point_dataset(root: Path) -> dict:
    pts = _read_json(root / "data" / "latest" / "meteorisk-points.json")
    models = list(pts.get("models") or [])
    points = pts.get("points") or []
    hourly_cells = {m: 0 for m in models}
    hourly_nulls = {m: 0 for m in models}
    pp_total = 0
    pp_nonnull = 0
    pp_min = None
    pp_max = None
    union_hourly = set()
    daily_counts = {}
    extraneous_ensemble_keys = 0
    for p in points:
        for m in models:
            hm = ((p.get("models") or {}).get(m) or {}).get("hourly") or {}
            dm = ((p.get("models") or {}).get(m) or {}).get("daily") or {}
            daily_counts[m] = len(dm)
            for k, arr in hm.items():
                union_hourly.add(k)
                if any(t in k.lower() for t in ("member", "ensemble", "percentil", "spread")):
                    extraneous_ensemble_keys += 1
                hourly_cells[m] += len(arr)
                hourly_nulls[m] += sum(1 for x in arr if x is None)
                if k == "precipitation_probability":
                    for x in arr:
                        if isinstance(x, (int, float)):
                            pp_total += 1
                            pp_nonnull += 1
                            pp_min = x if pp_min is None else min(pp_min, x)
                            pp_max = x if pp_max is None else max(pp_max, x)
                        else:
                            pp_total += 1
    ho = pts.get("hourly_optional") or {}
    ho_cov = ho.get("coverage") or {}
    ho_locs = {}
    for m, c in ho_cov.items():
        ho_locs[m] = {"locations": c.get("locations"), "with_data": c.get("with_data"),
                      "by_param": c.get("by_param")}
    ml = _read_json(root / "docs" / "MODEL_COMPARISON.json")
    wc_h = ((ml.get("diff_stats") or {}).get("hourly") or {}).get("weathercode") or {}
    wc_d = ((ml.get("diff_stats") or {}).get("daily") or {}).get("weathercode") or {}
    cov = ml.get("coverage") or {}
    return {
        "schema_version": pts.get("schema_version"),
        "status": pts.get("status"),
        "generated_at": pts.get("generated_at"),
        "forecast_days": pts.get("forecast_days"),
        "timezone": pts.get("timezone"),
        "models": models,
        "models_count": len(models),
        "points_count": len(points),
        "hourly_params_count": len(union_hourly),
        "hourly_params": sorted(union_hourly),
        "daily_params_count": daily_counts,
        "hourly_cells_per_model": hourly_cells,
        "hourly_nulls_per_model": hourly_nulls,
        "hourly_null_pct_per_model": {
            m: (_round(100.0 * hourly_nulls[m] / hourly_cells[m], 3)
                if hourly_cells[m] else None) for m in models},
        "precipitation_probability": {
            "cells_total": pp_total,
            "cells_non_null": pp_nonnull,
            "all_non_null": pp_total > 0 and pp_total == pp_nonnull,
            "min": pp_min,
            "max": pp_max,
            "models_count": 2 if pp_total else 0,
        },
        "hourly_optional": {
            "params": ho.get("params"),
            "params_count": len(ho.get("params") or []),
            "coverage": ho_locs,
        },
        "ensemble_fields_in_points_payload": extraneous_ensemble_keys,
        "model_comparison": {
            "weathercode_hourly": {
                "n": wc_h.get("n"), "exact_agreement": wc_h.get("exact_agreement"),
                "exact_agreement_pct": wc_h.get("exact_agreement_pct"),
            },
            "weathercode_daily": {
                "n": wc_d.get("n"), "exact_agreement": wc_d.get("exact_agreement"),
                "exact_agreement_pct": wc_d.get("exact_agreement_pct"),
            },
            "points_hourly_fields_total": (cov.get("points_hourly") or {}).get("fields_total"),
        },
    }


# --------------------------------------------------------------------------- #
# Campi di incertezza nei payload
# --------------------------------------------------------------------------- #
_PAYLOAD_FILES = (
    "data/radar/nowcast.json",
    "data/radar/nowcast_reliability.json",
    "data/radar/nowcast_reliability_live.json",
    "data/radar/latest.json",
    "data/radar/convective_structures.json",
    "data/radar/tracks.json",
    "data/radar/storm_tracks.json",
    "data/latest/meteorisk-points.json",
    "data/latest/hourly_extended.json",
    "data/latest/simple_hourly.json",
    "data/latest/weekly.json",
)

_NOWCAST_UNCERTAINTY_BLOCKS = (
    "ensemble", "reliability_by_lead", "verification", "bias_by_lead",
    "domain_mask", "reanchor", "truncation", "motion_scale", "hf_restore",
    "decay", "spectral_evolution", "evolution", "orographic_enhancement",
    "snow", "clouds", "motion_regularization",
)


def audit_payloads(root: Path) -> dict:
    counts = {}
    for rel in _PAYLOAD_FILES:
        p = root / rel
        if not p.exists():
            counts[rel] = None
            continue
        obj = _read_json(p)
        counts[rel] = _count_key(obj, "null_reason")
    nc = _read_json(root / "data" / "radar" / "nowcast.json")
    blocks = {k: (k in nc) for k in _NOWCAST_UNCERTAINTY_BLOCKS}
    dm = nc.get("domain_mask") or {}
    grid = nc.get("grid") or {}
    return {
        "null_reason_counts": counts,
        "null_reason_total_selected": sum(v for v in counts.values() if v),
        "nowcast_uncertainty_blocks": blocks,
        "nowcast_uncertainty_blocks_present": sum(1 for v in blocks.values() if v),
        "domain_mask": {k: dm.get(k) for k in (
            "available", "source", "valid_fraction", "valid_pixels",
            "total_pixels", "over_budget", "null_reason")},
        "grid": {k: grid.get(k) for k in (
            "crs", "width", "height", "resolution_m", "bbox_lonlat")},
        "frames_used": nc.get("frames_used"),
        "gap_minutes_count": len(nc.get("gap_minutes") or []),
        "lead_origin": nc.get("lead_origin"),
        "leads_total": nc.get("leads_total"),
        "official_leads": nc.get("official_leads"),
    }


# --------------------------------------------------------------------------- #
# Client HTML: etichette, ensemble puntuale, pannello verifica
# --------------------------------------------------------------------------- #
def _find_block(lines: list[str], start_marker: str, end_marker: str | None = None) -> tuple[str, int, int]:
    start = None
    for i, l in enumerate(lines):
        if start_marker in l:
            start = i
            break
    if start is None:
        raise ValueError("marcatore non trovato: %s" % start_marker)
    end = None
    if end_marker is not None:
        for j in range(start + 1, len(lines)):
            if end_marker in lines[j]:
                end = j
                break
    if end is None:
        raise ValueError("fine blocco non trovata per: %s" % start_marker)
    return "\n".join(lines[start:end]), start + 1, end + 1


def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_distance(a, b) -> float:
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def _hue_sector(rgb) -> int:
    r, g, b = (x / 255.0 for x in rgb)
    h, _, _ = colorsys.rgb_to_hsv(r, g, b)
    return int((h * 360.0) // 60.0) % 6


def audit_client(root: Path, html_path: Path | None = None) -> dict:
    path = Path(html_path) if html_path else _resolve_app_html(root)
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    lines = text.split("\n")
    rel = lambda pat: len(re.findall(pat, text, re.I | re.S))
    labels = {
        "lines_total": len(lines),
        "frequenza_ensemble_occurrences": rel(r"frequenza\s+(?:dell['\u2019]|dell')?ensemble"),
        "non_probabilita_fisica_calibrata_occurrences": rel(r"non\s+probabilit[\u00e0a]\s+fisica\s+calibrata"),
        "incertezza_del_moto_occurrences": rel(r"incertezza\s+del\s+moto"),
        "frequenza_20_membri_occurrences": rel(r"frequenza\s+(?:dell['\u2019]|dell')?ensemble\s*\(20\s+membri\)"),
        "calibrat_lines": sum(1 for l in lines if "calibrat" in l.lower()),
        "calibrat_lines_with_ensemble_or_frequency": sum(
            1 for l in lines if "calibrat" in l.lower()
            and ("ensemble" in l.lower() or "frequenza" in l.lower())),
        "incertezza_term_occurrences": rel(r"incertezz"),
        "uncertainty_term_occurrences": rel(r"uncertainty"),
        "spread_mean_mmh_occurrences": text.count("spread_mean_mmh"),
        "spread_max_mmh_occurrences": text.count("spread_max_mmh"),
        "quantiles_occurrences": text.count("quantiles"),
        "stats_prob_occurrences": text.count("stats.prob"),
    }
    default_thr_m = re.search(r"ncProbThr\s*=\s*([0-9.]+)", text)
    nowcast_ui = {
        "view_buttons": {
            "intensity": text.count('id="nc-view-intensity"'),
            "prob": text.count('id="nc-view-prob"'),
        },
        "prob_toggle_default_off": "ncProbOn = false" in text or "ncProbOn=false" in text,
        "threshold_buttons": [float(x) for x in re.findall(
            r'onclick="ncProbSetThr\(([0-9.]+)\)"', text)],
        "default_threshold": float(default_thr_m.group(1)) if default_thr_m else None,
        "reliability_by_lead_occurrences": text.count("reliability_by_lead"),
        "low_reliability_over_min_occurrences": text.count("low_reliability_over_min"),
        "nowcast_reliability_live_url": "data/radar/nowcast_reliability_live.json" in text,
        "nowcast_rel_panel_builder": "function nowcastRelBuildHtml(" in text,
        "nowcast_rel_lazy_load": "nowcastRelEnsureLoaded" in text,
        "coverage_mask_occurrences": text.count("nowcast_coverage_mask"),
        "coverage_legend_tratteggio_present": "tratteggio = fuori copertura radar" in text,
        "domain_mask_occurrences": text.count("domain_mask"),
        "data_reliability_in_client": {
            "DATA_RELIABILITY": text.count("DATA_RELIABILITY"),
            "data_reliability": text.count("data_reliability"),
            "reliability_status": text.count("reliability_status"),
            "level_color": text.count("level_color"),
        },
    }
    # --- blocco ensemble puntuale ---
    ens_start = None
    for i, l in enumerate(lines):
        if "const ENS_MODELS = {" in l:
            ens_start = i
            break
    if ens_start is None:
        raise ValueError("const ENS_MODELS non trovato nell'HTML")
    # fine blocco: prima funzione top-level dopo ensTooltipText
    tooltip_line = None
    for i in range(ens_start, len(lines)):
        if "function ensTooltipText(" in lines[i]:
            tooltip_line = i
            break
    if tooltip_line is None:
        raise ValueError("ensTooltipText non trovato")
    end_idx = len(lines) - 1
    for i in range(tooltip_line + 1, len(lines)):
        if re.match(r"^    function ", lines[i]):
            end_idx = i
            break
    ens_block = "\n".join(lines[ens_start:end_idx])
    models_blk = _find_block(lines, "const ENS_MODELS = {", "};")[0]
    ens_models = {}
    for m in re.finditer(r"^\s*(\w+):\s*\{([^}]*)\}", models_blk, re.M):
        key, body = m.group(1), m.group(2)
        lab = re.search(r"label:\s*'([^']*)'", body)
        api = re.search(r"api:\s*'([^']*)'", body)
        days = re.search(r"days:\s*\[([^\]]*)\]", body)
        ens_models[key] = {
            "label": lab.group(1) if lab else None,
            "api": api.group(1) if api else None,
            "days": [int(x) for x in re.findall(r"\d+", days.group(1))] if days else [],
        }
    vars_blk = _find_block(lines, "const ENS_MODEL_VARS = {", "};")[0]
    model_vars = {}
    for m in re.finditer(r"^\s*(\w+):\s*\[([^\]]*)\]", vars_blk, re.M):
        vals = re.findall(r"'([^']+)'", m.group(2))
        model_vars[m.group(1)] = len(vals)
    ev_blk = _find_block(lines, "const ENS_VARS = [", "];")[0]
    var_ids = re.findall(r"\{\s*id:\s*'([^']+)'", ev_blk)
    charts = re.findall(r"chart:\s*'([^']+)'", ev_blk)
    chart_counts = {}
    for c in charts:
        chart_counts[c] = chart_counts.get(c, 0) + 1
    derived = len(re.findall(r"derived:\s*true", ev_blk))
    bars_vars = []
    for m in re.finditer(r"\{\s*id:\s*'([^']+)'[^}]*chart:\s*'bars'", ev_blk):
        bars_vars.append(m.group(1))
    # funzione statistiche
    stats_fn = ""
    for i in range(ens_start, end_idx):
        if "function ensStatsFrom(" in lines[i]:
            stats_fn = "\n".join(lines[i:i + 90])
            break
    stats_ret = re.search(r"return \{([^}]*)\}", stats_fn)
    stats_keys = []
    if stats_ret:
        stats_keys = [x.split(":")[0].strip() for x in stats_ret.group(1).split(",") if ":" in x]
    thr_m = re.search(r"const ENS_RAIN_THRESHOLD_MM\s*=\s*([0-9.]+)", text)
    det_blk = _find_block(lines, "const ENS_DET_MODELS = {", "};")[0]
    det_models = re.findall(r"^\s*(\w+):\s*\{", det_blk, re.M)
    point_ensemble = {
        "endpoint": "https://ensemble-api.open-meteo.com/v1/ensemble" if "https://ensemble-api.open-meteo.com/v1/ensemble" in text else None,
        "accordion_closed_default": 'id="ens-head"' in text and 'aria-expanded="false"' in text,
        "body_hidden_default": 'id="ens-body" hidden' in text,
        "fetch_on_demand_marker": "ensState" in text and "open: false" in text,
        "models_count": len(ens_models),
        "models": ens_models,
        "model_vars_count": model_vars,
        "vars_count": len(var_ids),
        "vars_ids": var_ids,
        "direct_vars_count": len(var_ids) - derived,
        "derived_vars_count": derived,
        "chart_counts": chart_counts,
        "bars_vars": bars_vars,
        "rain_threshold_mm": float(thr_m.group(1)) if thr_m else None,
        "stats_keys": stats_keys,
        "stats_mean_source": "mean: meanArr.slice(0)" in ens_block,
        "stats_has_min": "min" in stats_keys,
        "stats_has_max": "max" in stats_keys,
        "stats_has_p25": "p25" in stats_keys,
        "stats_has_p75": "p75" in stats_keys,
        "stats_has_median": "median" in stats_fn.lower(),
        "stats_has_p10": "p10" in stats_fn.lower(),
        "stats_has_p90": "p90" in stats_fn.lower(),
        "stats_has_spread_numeric": "spread" in stats_fn.lower() or "std" in stats_fn.lower(),
        "calibrat_occurrences_in_block": len(re.findall(r"calibrat", ens_block, re.I)),
        "probabilit_occurrences_in_block": len(re.findall(r"probabilit", ens_block, re.I)),
        "deterministic_models_mapped": len(det_models),
        "deterministic_models": det_models,
        "ensemble_payload_files_in_repo": sorted(
            p.relative_to(root).as_posix()
            for p in (root / "data").rglob("*ensemble*") if p.is_file()),
    }
    return {
        "app_file": path.name,
        "bytes": len(raw),
        "sha256": _sha256_bytes(raw),
        "lines_total": len(lines),
        "labels": labels,
        "nowcast_ui": nowcast_ui,
        "point_ensemble": point_ensemble,
    }


# --------------------------------------------------------------------------- #
# Colori: palette probabilita' vs intensita' vs rischio vs affidabilita'
# --------------------------------------------------------------------------- #
def audit_coloring(root: Path, design: dict, client: dict, nowcast_ens: dict) -> dict:
    prob_palette = design["ensemble_constants"].get("PROB_PALETTE") or []
    prob_stops = [{"prob": st[0], "rgb": list(st[1])} for st in prob_palette]
    nc = _read_json(root / "data" / "radar" / "nowcast.json")
    intensity = [{"mmh": s.get("mmh"), "rgb": list(s.get("rgb") or [])}
                 for s in (nc.get("legend") or [])]
    # risk palette dall'HTML (RISK_BAND_COLORS)
    html = (Path(root) / client["app_file"]).read_text(encoding="utf-8", errors="replace")
    m = re.search(r"var\s+RISK_BAND_COLORS\s*=\s*\[([^\]]*)\]", html)
    risk_hex = re.findall(r"#[0-9a-fA-F]{6}", m.group(1)) if m else []
    risk = [{"index": i, "hex": h, "rgb": list(_hex_to_rgb(h))} for i, h in enumerate(risk_hex)]
    # reliability palette dal documento di stato
    rel_doc = _read_json(root / "docs" / "DATA_RELIABILITY_STATUS.json")
    rel_pal = (rel_doc.get("palette") or {}).get("levels") or {}
    reliability = [{"level": k, "hex": v, "rgb": list(_hex_to_rgb(v))}
                   for k, v in rel_pal.items()]
    # distanze
    per_prob = []
    for st in prob_stops:
        rgb = st["rgb"]
        if intensity:
            ne = min(intensity, key=lambda x: _rgb_distance(rgb, x["rgb"]))
            d_int = _rgb_distance(rgb, ne["rgb"])
        else:
            ne, d_int = None, None
        if risk:
            nr = min(risk, key=lambda x: _rgb_distance(rgb, x["rgb"]))
            d_risk = _rgb_distance(rgb, nr["rgb"])
        else:
            nr, d_risk = None, None
        per_prob.append({
            "prob": st["prob"],
            "rgb": rgb,
            "nearest_intensity_mmh": ne["mmh"] if ne else None,
            "dist_intensity": _round(d_int, 2) if d_int is not None else None,
            "nearest_risk_hex": nr["hex"] if nr else None,
            "nearest_risk_index": nr["index"] if nr else None,
            "dist_risk": _round(d_risk, 2) if d_risk is not None else None,
        })
    d_int_vals = [x["dist_intensity"] for x in per_prob if x["dist_intensity"] is not None]
    d_risk_vals = [x["dist_risk"] for x in per_prob if x["dist_risk"] is not None]
    # reliability vs risk
    rel_risk_min = None
    rel_risk_pair = None
    for r in reliability:
        for k in risk:
            d = _rgb_distance(r["rgb"], k["rgb"])
            if rel_risk_min is None or d < rel_risk_min:
                rel_risk_min = d
                rel_risk_pair = [r["level"], k["hex"]]
    def _green_dominant(rgb):
        r, g, b = rgb
        return g > max(r, b) * 1.15 and g > 80
    rel_green = [r["level"] for r in reliability if _green_dominant(r["rgb"])]
    prob_hues = sorted({_hue_sector(x["rgb"]) for x in prob_stops})
    return {
        "probability_palette": prob_stops,
        "intensity_legend": intensity,
        "risk_palette": risk,
        "reliability_palette": reliability,
        "probability_vs_intensity": {
            "per_stop": per_prob,
            "min_distance": _round(min(d_int_vals), 2) if d_int_vals else None,
            "stops_below_60": sum(1 for x in d_int_vals if x < 60),
            "stops_below_40": sum(1 for x in d_int_vals if x < 40),
            "stops_total": len(prob_stops),
        },
        "probability_vs_risk": {
            "min_distance": _round(min(d_risk_vals), 2) if d_risk_vals else None,
            "stops_below_60": sum(1 for x in d_risk_vals if x < 60),
            "stops_below_40": sum(1 for x in d_risk_vals if x < 40),
            "stops_total": len(prob_stops),
            "per_stop_dist": [x["dist_risk"] for x in per_prob],
            "per_stop_nearest": [x["nearest_risk_hex"] for x in per_prob],
        },
        "probability_multihue_sectors": prob_hues,
        "probability_multihue": len(prob_hues) >= 4,
        "reliability_vs_risk": {
            "min_distance": _round(rel_risk_min, 2) if rel_risk_min is not None else None,
            "closest_pair": rel_risk_pair,
            "distinct_ge_60": bool(rel_risk_min is not None and rel_risk_min >= 60),
        },
        "reliability_green_used_measured": bool(rel_green),
        "reliability_green_levels": rel_green,
        "reliability_declared": {
            "semantics": (rel_doc.get("palette") or {}).get("semantics"),
            "risk_palette_distinct": (rel_doc.get("palette") or {}).get("risk_palette_distinct"),
            "green_used": (rel_doc.get("palette") or {}).get("green_used"),
        },
        "probability_legend_live_entries": len((nc.get("ensemble") or {}).get("legend") or []),
    }


# --------------------------------------------------------------------------- #
# Tracking: cono ed ensemble
# --------------------------------------------------------------------------- #
def audit_tracking_cone(root: Path, design: dict, client: dict) -> dict:
    nwp_src = (root / "scripts" / "radar_engine" / "nwp_motion.py").read_text(encoding="utf-8")
    html = (Path(root) / client["app_file"]).read_text(encoding="utf-8", errors="replace")
    cs = _read_json(root / "data" / "radar" / "convective_structures.json")
    structures = cs.get("structures") or []
    return {
        "nwp_motion_constants": design["nwp_motion_constants"],
        "forecast_constants": design["forecast_constants"],
        "probability_calibrated_false_in_code": '"probability_calibrated": False' in nwp_src,
        "probability_calibrated_true_in_code": '"probability_calibrated": True' in nwp_src,
        "probability_null_reason": design["forecast_constants"].get("_PROBABILITY_NULL_REASON"),
        "live_structures_count": len(structures),
        "live_structures_with_ensemble": sum(
            1 for s in structures if s.get("ensemble_members")),
        "client_mentions_non_calibrata": "non calibrata" in html.lower(),
        "client_density_24_trajectories_label": "Densit\u00e0 di 24 traiettorie simulate" in html,
        "client_ensemble_members_occurrences": html.count("ensemble_members"),
    }


# --------------------------------------------------------------------------- #
# Tipi di incertezza A-G
# --------------------------------------------------------------------------- #
def build_types(audit: dict) -> dict:
    dr = audit["data_reliability"]
    qc = audit["data_quality_summary"]
    ens = audit["nowcast_ensemble"]["payload"]
    rel = audit["nowcast_reliability"]
    pt = audit["point_dataset"]
    pl = audit["payloads"]
    col = audit["coloring"]
    cl = audit["client"]
    tr = audit["tracking_cone"]
    labels = cl["labels"]
    dm = pl["domain_mask"]
    live = rel["live"]
    stat = rel["static_backtest"]
    ver = rel["verification"]
    types = {}

    types["A"] = {
        "code": "A",
        "name": "Incertezza osservativa",
        "where_it_arises": [
            "controllo qualita' centralizzato sulle 19 sorgenti (docs/DATA_SOURCE_STATUS.json)",
            "indicatore di affidabilita' del dato a 5 livelli (docs/DATA_RELIABILITY_STATUS.json)",
            "copertura del dato radar nel nowcast (domain_mask del payload)",
            "verifica del nowcast contro il radar osservato SRI (verification)",
        ],
        "quantified": {
            "qc_sources": qc["sources_total"],
            "qc_checks": qc["checks_total"],
            "qc_checks_by_status": qc["checks_by_status"],
            "reliability_sources": dr["sources_total"],
            "reliability_by_level": dr["by_level"],
            "radar_domain_valid_fraction": dm["valid_fraction"],
            "radar_domain_valid_pixels": dm["valid_pixels"],
            "radar_domain_total_pixels": dm["total_pixels"],
            "verification_cases": ver["cases_total"],
            "verification_rain_pixels": ver["rain_pixels_total"],
        },
        "not_quantified": [
            "errore di misura/calibrazione degli strumenti (radar, satellite, centraline): nessun modello di errore",
            "incertezza della stima di pioggia radar (Z-R, attenuazione, calibrazione): non modellata",
            "intervalli di confidenza sulle osservazioni: assenti",
        ],
        "status": "PARZIALMENTE IMPLEMENTATO",
        "evidence": [
            "docs/DATA_SOURCE_STATUS.json",
            "docs/DATA_RELIABILITY_STATUS.json",
            "data/radar/nowcast.json#domain_mask",
            "data/radar/nowcast.json#verification",
        ],
    }

    types["B"] = {
        "code": "B",
        "name": "Incertezza del modello",
        "where_it_arises": [
            "dataset puntuale a 2 modelli deterministici (best_match, ecmwf_ifs)",
            "modulo Ensemble lato client (7 modelli, 18 variabili, API Open-Meteo on-demand)",
            "verifica del nowcast contro persistenza (CSI/FSS) e verifica operativa",
            "confronto fra modelli sul weathercode (docs/MODEL_COMPARISON.json)",
        ],
        "quantified": {
            "point_models": pt["models"],
            "point_models_count": pt["models_count"],
            "points_count": pt["points_count"],
            "point_forecast_days": pt["forecast_days"],
            "point_precipitation_probability_cells": pt["precipitation_probability"]["cells_total"],
            "point_precipitation_probability_non_null": pt["precipitation_probability"]["cells_non_null"],
            "ensemble_models_count": cl["point_ensemble"]["models_count"],
            "ensemble_vars_count": cl["point_ensemble"]["vars_count"],
            "weathercode_hourly_agreement_pct": pt["model_comparison"]["weathercode_hourly"]["exact_agreement_pct"],
            "weathercode_daily_agreement_pct": pt["model_comparison"]["weathercode_daily"]["exact_agreement_pct"],
            "nowcast_verification_decision_delta": (
                (ver.get("decision_rule") or {}).get("delta")),
            "reliability_static_days": stat["days"],
            "reliability_static_cases": stat["cases"],
            "reliability_live_cases": live["cases"],
            "reliability_live_days": live["days"],
        },
        "not_quantified": [
            "ensemble NWP su griglia/mappa: assente nel repo (solo API puntuale on-demand; nessun payload salvato)",
            "numero di membri e copertura variabili dell'API ensemble non misurati in modo persistente",
            "probabilita' calibrate di modello: nessuna (il payload nowcast dichiara NON calibrata)",
            "skill per variabile/lead del modello puntuale: non calcolata qui (solo accordo weathercode e verifica pioggia nowcast)",
        ],
        "status": "PARZIALMENTE IMPLEMENTATO",
        "evidence": [
            "data/latest/meteorisk-points.json",
            cl["app_file"] + "#ENS_MODELS",
            "docs/MODEL_COMPARISON.json",
            "data/radar/nowcast.json#verification",
            "data/radar/nowcast_reliability_live.json",
        ],
    }

    types["C"] = {
        "code": "C",
        "name": "Incertezza temporale",
        "where_it_arises": [
            "lead del nowcast ancorati a source_slot; ri-ancoraggio oltre +30 min e troncamento a +60",
            "affidabilita' per orizzonte (reliability_by_lead) e verifica operativa per lead",
            "freshness/eta' e staleness dei dati (banner e indicatori di affidabilita')",
            "campi null_reason per dato mancante o non applicabile",
        ],
        "quantified": {
            "nowcast_leads_count": ens["leads_count"],
            "nowcast_official_leads": pl["official_leads"],
            "lead_origin": pl["lead_origin"],
            "reanchor_window_min": ((audit["_nowcast_raw"].get("reanchor") or {}).get("window_min")),
            "reanchored_leads_count": len(((audit["_nowcast_raw"].get("reanchor") or {}).get("reanchored_leads") or [])),
            "truncation_max_lead_min": ((audit["_nowcast_raw"].get("truncation") or {}).get("max_lead_min")),
            "truncation_removed_leads": ((audit["_nowcast_raw"].get("truncation") or {}).get("removed_leads")),
            "gap_minutes_count": pl["gap_minutes_count"],
            "frames_used": pl["frames_used"],
            "low_reliability_over_min": stat["low_reliability_over_min_payload"],
            "reliability_horizons_count": stat["horizons_count"],
            "reliability_live_leads_official": live["leads_official_min"],
            "verification_window": ver["window"],
        },
        "not_quantified": [
            "intervalli temporali di arrivo (es. percentile dell'ora di inizio): assenti",
            "incertezza temporale del forecast puntuale per lead (nessuna barra/errore per ora): assente",
            "incertezza del timestamp di osservazione oltre eta'/freshness: non modellata",
        ],
        "status": "PARZIALMENTE IMPLEMENTATO",
        "evidence": [
            "data/radar/nowcast.json#reanchor",
            "data/radar/nowcast.json#truncation",
            "data/radar/nowcast.json#reliability_by_lead",
            "data/radar/nowcast_reliability_live.json",
        ],
    }

    types["D"] = {
        "code": "D",
        "name": "Incertezza spaziale",
        "where_it_arises": [
            "ensemble nowcast: perturbazione del moto per blocchi e spread fra membri",
            "verifica a scala dichiarata (FSS 15 km; BSS dichiarato a 20 km per il convettivo)",
            "cono cinematico del tracking con semiasse minimo e crescita",
            "griglia del nowcast pubblicata (grid e domain_mask)",
        ],
        "quantified": {
            "ensemble_motion_block_km": ens["motion_perturbation"]["block_km"],
            "ensemble_spread_max_mmh_live": ens["stats_live"]["spread_max_mmh_max"],
            "reliability_fss_side_km": stat["fss_side_km"],
            "nowcast_grid": pl["grid"],
            "domain_valid_fraction": dm["valid_fraction"],
            "cone_min_km": tr["forecast_constants"].get("_CONE_MIN_KM"),
            "cone_default_km": tr["forecast_constants"].get("_CONE_DEFAULT_KM"),
            "cone_growth_km_min": tr["forecast_constants"].get("_CONE_GROWTH_KM_MIN"),
            "cone_cross_ratio": tr["forecast_constants"].get("_CONE_CROSS_RATIO"),
            "cone_band_levels": tr["forecast_constants"].get("_CONE_BAND_LEVELS"),
        },
        "not_quantified": [
            "mappe spaziali di dispersione/percentili da ensemble NWP: assenti",
            "probabilita' spaziali per punto (es. intervallo di posizione del punto previsto): assenti",
            "lunghezza di correlazione degli errori spaziali: non stimata",
            "incertezza spaziale della temperatura/vento puntuale (nessuna griglia di varianza)",
        ],
        "status": "PARZIALMENTE IMPLEMENTATO",
        "evidence": [
            "data/radar/nowcast.json#ensemble",
            "data/radar/nowcast.json#grid",
            "scripts/radar_engine/forecast.py",
            "scripts/radar_engine/nwp_motion.py",
        ],
    }

    types["E"] = {
        "code": "E",
        "name": "Incertezza algoritmica",
        "where_it_arises": [
            "ensemble a 20 membri: perturbazione del moto + rumore di banda non parametrico",
            "approssimazioni dichiarate del nowcast (integrazione single, deformazione 0, troncamento)",
            "probability_calibrated=false e limiti espliciti nel payload e nel codice",
            "backtest archiviati su configurazioni diverse (docs/NOWCAST_ENSEMBLE_*)",
        ],
        "quantified": {
            "ensemble_method": ens["method"],
            "ensemble_members": ens["members"],
            "noise_applied": ens["noise"]["applied"],
            "noise_bands": ens["noise"]["bands"],
            "noise_gains_source": ens["noise"]["gains_source"],
            "motion_inflation": ens["motion_perturbation"]["motion_inflation"],
            "deformation_fraction": ens["motion_perturbation"]["deformation_fraction"],
            "integration": ens["motion_perturbation"]["integration"],
            "config_motion_inflation": (audit["design"]["config_ensemble"] or {}).get("motion_inflation"),
            "config_deformation_fraction": (audit["design"]["config_ensemble"] or {}).get("deformation_fraction"),
            "config_occurrence_scale": (audit["design"]["config_ensemble"] or {}).get("occurrence_scale"),
            "config_tail_dispersion": (audit["design"]["config_ensemble"] or {}).get("tail_dispersion"),
            "tracking_probability_calibrated": False if tr["probability_calibrated_false_in_code"] else None,
            "limits_mentions_not_calibrated": ens["limits_mentions_not_calibrated"],
            "ensemble_audit_experiment_files": audit["archived_experiments"]["count"],
        },
        "not_quantified": [
            "calibrazione prospettica della configurazione di produzione (motion_inflation 1.5): non dimostrata",
            "bilancio d'errore completo dell'algoritmo (matching, decay, orografia, optical flow): non separabile dai dati attuali",
            "skill fuori campione del cono/ensemble di tracking: non validata",
        ],
        "status": "IMPLEMENTATO MA NON VALIDATO",
        "evidence": [
            "scripts/radar_engine/nowcast_ensemble.py",
            "docs/NOWCAST_ENSEMBLE_ESITO.md",
            "docs/NOWCAST_ENSEMBLE_CONFERMA.md",
            "audit/ensemble_advection_ab.json",
        ],
    }

    types["F"] = {
        "code": "F",
        "name": "Incertezza dovuta alla copertura",
        "where_it_arises": [
            "maschera di copertura radar del nowcast (domain_mask, PNG tratteggiato)",
            "null_reason nei payload quando un dato/campo non e' disponibile",
            "indicatore di affidabilita' del dato: componente copertura",
            "copertura dei parametri orari del dataset puntuale (52 parametri, celle nulle)",
        ],
        "quantified": {
            "domain_mask_valid_fraction": dm["valid_fraction"],
            "domain_mask_valid_pixels": dm["valid_pixels"],
            "domain_mask_total_pixels": dm["total_pixels"],
            "null_reason_total_selected_payloads": pl["null_reason_total_selected"],
            "null_reason_nowcast_json": pl["null_reason_counts"].get("data/radar/nowcast.json"),
            "points_hourly_params": pt["hourly_params_count"],
            "points_hourly_null_pct_best_match": pt["hourly_null_pct_per_model"].get("best_match"),
            "points_hourly_null_pct_ecmwf_ifs": pt["hourly_null_pct_per_model"].get("ecmwf_ifs"),
            "points_hourly_optional_params": pt["hourly_optional"]["params_count"],
            "coverage_legend_present": cl["nowcast_ui"]["coverage_legend_tratteggio_present"],
        },
        "not_quantified": [
            "probabilita' che un punto fuori copertura radar sia asciutto: non calcolabile (fuori copertura = dato assente)",
            "copertura dei modelli puntuali come incertezza areale: assente (306 punti, non una griglia)",
            "stima quantitativa della perdita di informazione per copertura parziale: solo maschera/flag",
        ],
        "status": "PARZIALMENTE IMPLEMENTATO",
        "evidence": [
            "data/radar/nowcast.json#domain_mask",
            "data/radar/nowcast.json#null_reason",
            "data/latest/meteorisk-points.json",
            cl["app_file"] + "#nowcast_coverage_mask",
        ],
    }

    types["G"] = {
        "code": "G",
        "name": "Incertezza di classificazione",
        "where_it_arises": [
            "accordo fra modelli sul weathercode (best_match vs ecmwf_ifs)",
            "livelli di rischio e di affidabilita' del dato (classi discrete)",
            "tassonomia dei sistemi convettivi, SOI/MESH sperimentali",
            "campi probability_calibrated=false e null_reason",
        ],
        "quantified": {
            "weathercode_hourly_agreement_pct": pt["model_comparison"]["weathercode_hourly"]["exact_agreement_pct"],
            "weathercode_hourly_pairs": pt["model_comparison"]["weathercode_hourly"]["n"],
            "weathercode_daily_agreement_pct": pt["model_comparison"]["weathercode_daily"]["exact_agreement_pct"],
            "weathercode_daily_pairs": pt["model_comparison"]["weathercode_daily"]["n"],
            "risk_classes_colors": len(col["risk_palette"]),
            "reliability_levels": len(col["reliability_palette"]),
            "classification_probability_calibrated": False if tr["probability_calibrated_false_in_code"] else None,
        },
        "not_quantified": [
            "probabilita' di classe calibrate (weathercode, tipo di sistema, livello di rischio): assenti",
            "matrice di confusione / accuratezza delle classificazioni su etichette verificate: non disponibile",
            "incertezza della fase pioggia/neve (soglia T2m): non quantificata come probabilita'",
        ],
        "status": "PARZIALMENTE IMPLEMENTATO",
        "evidence": [
            "docs/MODEL_COMPARISON.json",
            "data/latest/meteorisk-points.json",
            cl["app_file"] + "#RISK_BAND_COLORS",
            "docs/DATA_RELIABILITY_STATUS.json",
        ],
    }
    return types


# --------------------------------------------------------------------------- #
# Gap
# --------------------------------------------------------------------------- #
def build_gaps(audit: dict) -> list[dict]:
    ens = audit["nowcast_ensemble"]["payload"]
    pt_ens = audit["client"]["point_ensemble"]
    pt = audit["point_dataset"]
    rel = audit["nowcast_reliability"]
    col = audit["coloring"]
    labels = audit["client"]["labels"]
    ui = audit["client"]["nowcast_ui"]
    dm = audit["payloads"]["domain_mask"]
    gaps = [
        {
            "id": "U1",
            "titolo": "Nessun ensemble NWP su griglia ne' mappa di incertezza",
            "evidenza": (
                "payload ensemble nel repo: %d file; modulo ensemble solo a punto lato client "
                "(%d modelli, %d variabili, fetch on-demand dall'API); nessuna mappa di dispersione/"
                "intervalli." % (len(pt_ens["ensemble_payload_files_in_repo"]),
                                pt_ens["models_count"], pt_ens["vars_count"])),
            "proposta": (
                "Pre-aggregare lato server un sottoinsieme ensemble (es. 2-4 variabili, media, "
                "p10/p50/p90, spread, probabilita' di superamento) su griglia e pubblicarlo come "
                "layer separato; costo: storage WebP + run pipeline, non stimato qui."),
            "stato": "NON IMPLEMENTATO",
        },
        {
            "id": "U2",
            "titolo": "Tipi di incertezza B-G non esposti come campi/etichette dedicati",
            "evidenza": (
                "solo il nowcast probabilistico e' etichettato come incertezza (%d occorrenze "
                "'incertezza del moto'); macchina: %d null_reason in nowcast.json; indicatore "
                "affidabilita' dato nel client: %d occorrenze DATA_RELIABILITY." % (
                    labels["incertezza_del_moto_occurrences"],
                    audit["payloads"]["null_reason_counts"].get("data/radar/nowcast.json", 0),
                    ui["data_reliability_in_client"]["DATA_RELIABILITY"])),
            "proposta": (
                "Aggiungere per ogni prodotto un blocco dichiarativo 'uncertainty' con tipo(A-G), "
                "metodo e numeri disponibili (senza inventare probabilita'), partendo da C/D/F/G "
                "gia' misurati (lead, griglia, copertura, accordo modelli)."),
            "stato": "PARZIALMENTE IMPLEMENTATO",
        },
        {
            "id": "U3",
            "titolo": "Palette probabilita' nowcast sovrapposta a intensita' e rischio",
            "evidenza": (
                "palette probabilita' a %d stop multihue (settori %s); distanza minima RGB vs "
                "legenda intensita' %.2f (%d/%d stop <60), vs palette rischio %.2f (%d/%d stop <60); "
                "palette affidabilita' distinta dal rischio (min %.2f)." % (
                    len(col["probability_palette"]),
                    col["probability_multihue_sectors"],
                    col["probability_vs_intensity"]["min_distance"] or -1,
                    col["probability_vs_intensity"]["stops_below_60"],
                    col["probability_vs_intensity"]["stops_total"],
                    col["probability_vs_risk"]["min_distance"] or -1,
                    col["probability_vs_risk"]["stops_below_60"],
                    col["probability_vs_risk"]["stops_total"],
                    col["reliability_vs_risk"]["min_distance"] or -1)),
            "proposta": (
                "Palette dedicata all'incertezza (es. sequenziale viola/ciano a bassa saturazione "
                "con pattern), distinta da intensita' (SRI) e pericolo/rischio; mantenere la "
                "legenda numerica 0-100% e la dichiarazione non calibrata."),
            "stato": "PARZIALMENTE IMPLEMENTATO",
        },
        {
            "id": "U4",
            "titolo": "Ensemble puntuale: statistiche incomplete e dati non archiviati",
            "evidenza": (
                "statistiche client: %s (mediana=%s, p10=%s, p90=%s, spread=%s); barre "
                "superamento solo per %s (soglia %s); occorrenze 'calibrat' nel blocco: %d; "
                "payload ensemble salvati: %d; dataset punti: precipitation_probability %d/%d "
                "non nulli." % (
                    pt_ens["stats_keys"], pt_ens["stats_has_median"], pt_ens["stats_has_p10"],
                    pt_ens["stats_has_p90"], pt_ens["stats_has_spread_numeric"],
                    pt_ens["bars_vars"], pt_ens["rain_threshold_mm"],
                    pt_ens["calibrat_occurrences_in_block"],
                    len(pt_ens["ensemble_payload_files_in_repo"]),
                    pt["precipitation_probability"]["cells_non_null"],
                    pt["precipitation_probability"]["cells_total"])),
            "proposta": (
                "Aggiungere mediana, p10/p90 e spread numerico al tooltip/legenda; salvare uno "
                "snapshot giornaliero del payload ensemble (per riproducibilita') e dichiarare "
                "la probabilita' di superamento come frequenza fra membri non calibrata."),
            "stato": "PARZIALMENTE IMPLEMENTATO",
        },
        {
            "id": "U5",
            "titolo": "Probabilita' nowcast: frequenza a 20 membri, non calibrata in produzione",
            "evidenza": (
                "metodo %s; membri %d; noise.applied=%s; limite dichiarato nel payload=%s; "
                "occorrenze etichetta 'non probabilita' fisica calibrata' %d." % (
                    ens["method"], ens["members"], ens["noise"]["applied"],
                    ens["limits_mentions_not_calibrated"],
                    labels["non_probabilita_fisica_calibrata_occurrences"])),
            "proposta": (
                "Mantenere la dichiarazione; la calibrazione va misurata in modo prospettico "
                "sulla configurazione di produzione (vedi report archiviati per configurazioni "
                "diverse) prima di rimuovere l'etichetta."),
            "stato": "IMPLEMENTATO MA NON VALIDATO",
        },
        {
            "id": "U6",
            "titolo": "Spread e percentili del nowcast non mostrati nel client",
            "evidenza": (
                "p10/p50/p90 e spread presenti nel payload (%s lead, quantili %s) ma il client "
                "non li legge: spread_mean_mmh=%d, spread_max_mmh=%d, quantiles=%d, stats.prob=%d "
                "occorrenze; pubblicati %d WebP di sola probabilita'." % (
                    ens["leads_count"], ens["stats_live"]["quantiles_keys"],
                    labels["spread_mean_mmh_occurrences"],
                    labels["spread_max_mmh_occurrences"],
                    labels["quantiles_occurrences"],
                    labels["stats_prob_occurrences"], ens["images_present_on_disk"])),
            "proposta": (
                "Pubblicare WebP dedicati per spread/p50/p90 (o un layer selezionabile) e "
                "mostrarli nel pannello nowcast; richiede generazione immagini lato engine."),
            "stato": "NON IMPLEMENTATO",
        },
        {
            "id": "U7",
            "titolo": "Affidabilita' del nowcast: campioni piccoli e documento disallineato",
            "evidenza": (
                "backtest statico: %d casi / %d giorni, %d orizzonti, orizzonte bassa affidabilita' %s; "
                "live: %d casi / %d giorni (retention %s gg), lead operativi %s, orizzonte di prodotto +60 (lead 90 presente=%s, null_reason %s); "
                "docs/NOWCAST_RELIABILITY.md stantio=%s (CSI +30 nel JSON %.4f, nel doc vecchio 0.518)." % (
                    rel["static_backtest"]["cases"], rel["static_backtest"]["days"],
                    rel["static_backtest"]["horizons_count"],
                    rel["static_backtest"]["low_reliability_from_horizon"],
                    rel["live"]["cases"], rel["live"]["days"],
                    (rel["live"]["sample"] or {}).get("retention_days"),
                    rel["live"]["leads_official_min"], rel["live"]["lead_90_present"], rel["live"]["lead_90_null_reason"],
                    rel["static_doc_consistency"]["stale_doc_detected"],
                    rel["static_doc_consistency"]["json_nowcast_csi_30"])),
            "proposta": (
                "Rigenerare/archiviare docs/NOWCAST_RELIABILITY.md dal JSON corrente; estendere "
                "la verifica operativa a +90 o dichiararne il limite; non presentare i CSI pooled "
                "come climatologia."),
            "stato": "PARZIALMENTE IMPLEMENTATO",
        },
        {
            "id": "U8",
            "titolo": "Incertezza temporale/spaziale senza intervalli quantitativi",
            "evidenza": (
                "lead nowcast %d (ufficiali %s), ri-ancoraggio oltre %s min, troncamento a %s min; "
                "griglia %dx%d passo %s m, copertura valida %.4f; nessun intervallo temporale "
                "di arrivo ne' probabilita' spaziale per punto." % (
                    ens["leads_count"], audit["payloads"]["official_leads"],
                    (audit["_nowcast_raw"].get("reanchor") or {}).get("window_min"),
                    (audit["_nowcast_raw"].get("truncation") or {}).get("max_lead_min"),
                    audit["payloads"]["grid"]["width"], audit["payloads"]["grid"]["height"],
                    audit["payloads"]["grid"]["resolution_m"], dm["valid_fraction"])),
            "proposta": (
                "Definire e pubblicare intervalli (es. p10/p90 dell'ora di arrivo e semiasse "
                "spaziale) solo dove esistono dati per stimarli; altrimenti mantenere i flag "
                "reanchor/truncation come limiti dichiarati."),
            "stato": "NON IMPLEMENTATO",
        },
        {
            "id": "U9",
            "titolo": "Classificazione senza probabilita' ne' verifica su etichette",
            "evidenza": (
                "accordo weathercode best_match vs ecmwf_ifs: %s%% orario (%s/%s), %s%% giornaliero "
                "(%s/%s); palette rischio %d classi, affidabilita' %d livelli; nessuna matrice di "
                "confusione ne' probabilita' di classe." % (
                    pt["model_comparison"]["weathercode_hourly"]["exact_agreement_pct"],
                    pt["model_comparison"]["weathercode_hourly"]["exact_agreement"],
                    pt["model_comparison"]["weathercode_hourly"]["n"],
                    pt["model_comparison"]["weathercode_daily"]["exact_agreement_pct"],
                    pt["model_comparison"]["weathercode_daily"]["exact_agreement"],
                    pt["model_comparison"]["weathercode_daily"]["n"],
                    len(col["risk_palette"]), len(col["reliability_palette"]))),
            "proposta": (
                "Per la classificazione mostrare l'accordo fra modelli come accordo (non "
                "affidabilita') e, quando ci saranno etichette verificate, matrice di confusione "
                "e frequenze per classe; SOI/MESH restano sperimentali."),
            "stato": "IMPLEMENTATO MA NON VALIDATO",
        },
        {
            "id": "U10",
            "titolo": "Indicatore di affidabilita' del dato non esposto nel client",
            "evidenza": (
                "19 sorgenti classificate (%s), palette dedicata (verde usato=%s, distinta dal "
                "rischio=%s), ma nel client HTML: DATA_RELIABILITY=%d, level_color=%d occorrenze." % (
                    audit["data_reliability"]["by_level"],
                    audit["data_reliability"]["green_used_declared"],
                    audit["data_reliability"]["risk_palette_distinct_declared"],
                    ui["data_reliability_in_client"]["DATA_RELIABILITY"],
                    ui["data_reliability_in_client"]["level_color"])),
            "proposta": (
                "Esporre nel pannello Fonti il livello di affidabilita' per sorgente con "
                "motivazione e limitazioni (gia' presenti nel JSON), senza riusare i colori del "
                "rischio ne' il verde."),
            "stato": "PARZIALMENTE IMPLEMENTATO",
        },
    ]
    return gaps


# --------------------------------------------------------------------------- #
# Stato sezione 14
# --------------------------------------------------------------------------- #
def build_status() -> list[dict]:
    return [
        {"ambito": "Tassonomia dei 7 tipi di incertezza A-G (definizione, dove nasce, quantificato/non quantificato)",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Inventario misurato di dove l'incertezza e' presente (payload, UI, ensemble, reliability, null_reason, colori)",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Audit macchina-leggibile docs/UNCERTAINTY_AUDIT.json + script + test",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Indicatore di affidabilita' del dato (5 livelli, 19 sorgenti, 265 controlli QC)",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Affidabilita' del dato esposta nel client per sorgente",
         "stato": "NON IMPLEMENTATO"},
        {"ambito": "Ensemble nowcast 20 membri e mappe di frequenza (5 soglie x 12 lead 5..60 = 60 WebP, 1.3.2.38)",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Etichettatura 'frequenza ensemble, non probabilita' calibrata' nel payload e nel client",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Calibrazione prospettica delle probabilita' nowcast nella configurazione di produzione",
         "stato": "PARZIALMENTE IMPLEMENTATO"},
        {"ambito": "Visualizzazione spread/percentili (p10/p50/p90) del nowcast nel client",
         "stato": "NON IMPLEMENTATO"},
        {"ambito": "Verifica operativa nowcast (POD/FAR/CSI/bias) e reliability_by_lead vs persistenza",
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Modulo ensemble puntuale client (7 modelli, 18 variabili, fascia p25-p75)",
         "stato": "PARZIALMENTE IMPLEMENTATO"},
        {"ambito": "Statistiche ensemble puntuali complete (mediana, p10/p90, spread numerico)",
         "stato": "NON IMPLEMENTATO"},
        {"ambito": "Ensemble NWP su griglia e mappe di incertezza (dispersione, intervalli, differenza modelli)",
         "stato": "NON IMPLEMENTATO"},
        {"ambito": "Palette dedicata all'incertezza distinta da intensita' e pericolo",
         "stato": "NON IMPLEMENTATO"},
        {"ambito": "Incertezza temporale/spaziale come intervalli/probabilita' e incertezza di classificazione calibrata",
         "stato": "BLOCCATO DA DATI MANCANTI"},
        {"ambito": "Sintesi intervento 9 (UNCERTAINTY_FRAMEWORK.md, UNCERTAINTY_VISUALIZATION.md, audit, test; HTML/VERSION/sw.js non modificati)",
         "stato": "PARZIALMENTE IMPLEMENTATO"},
    ]


# --------------------------------------------------------------------------- #
# Riferimenti a codice/righe (misurati, non hardcoded)
# --------------------------------------------------------------------------- #
def _line_of(path: Path, needle: str) -> int | None:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for i, line in enumerate(lines):
        if needle in line:
            return i + 1
    return None


def audit_line_refs(root: Path, client: dict) -> dict:
    html_path = root / client["app_file"]
    html_markers = {
        "nowcast_prob_legend_title": 'id="nc-prob-legend-title"',
        "nowcast_view_prob": 'id="nc-view-prob"',
        "nowcast_threshold_05": 'onclick="ncProbSetThr(0.5)"',
        "nowcast_reliability_panel": "function nowcastRelBuildHtml(",
        "nowcast_reliability_live_url": "var NOWCAST_REL_URL",
        "nowcast_reliability_text": "function nowcastReliabilityText(",
        "nowcast_low_reliability": "function nowcastLowReliability(",
        "nowcast_coverage_mask": "nowcast_coverage_mask",
        "ENS_MODELS": "const ENS_MODELS = {",
        "ENS_MODEL_VARS": "const ENS_MODEL_VARS = {",
        "ENS_DET_MODELS": "const ENS_DET_MODELS = {",
        "ENS_VARS": "const ENS_VARS = [",
        "ENS_API_BASE": "const ENS_API_BASE =",
        "ENS_RAIN_THRESHOLD_MM": "const ENS_RAIN_THRESHOLD_MM =",
        "ensNormalize": "function ensNormalize(",
        "ensStatsFrom": "function ensStatsFrom(",
        "ensDraw": "function ensDraw(",
        "ensTooltipText": "function ensTooltipText(",
        "RISK_BAND_COLORS": "var RISK_BAND_COLORS",
    }
    html_refs = {k: _line_of(html_path, v) for k, v in html_markers.items()}
    re_dir = root / "scripts" / "radar_engine"
    py_markers = {
        "nowcast_ensemble.py": {
            "METHOD": 'METHOD = "motion_perturbation',
            "MEMBERS": "MEMBERS = 20",
            "THRESHOLDS_MMH": "THRESHOLDS_MMH =",
            "QUANTILES": "QUANTILES =",
            "PROB_PALETTE": "PROB_PALETTE = (",
            "LIMITS": "LIMITS = (",
            "run_leads": "def run_leads(",
        },
        "config.py": {
            "ensemble": '"ensemble": {',
            "motion_inflation": '"motion_inflation": 1.5',
            "deformation_fraction": '"deformation_fraction": 0.0',
        },
        "nwp_motion.py": {
            "N_MEMBERS": "N_MEMBERS = 200",
            "MEMBERS_PUBLISHED": "MEMBERS_PUBLISHED = 24",
            "probability_calibrated": '"probability_calibrated": False',
        },
        "forecast.py": {
            "HORIZON_MIN": "HORIZON_MIN = 120",
            "_CONE_MIN_KM": "_CONE_MIN_KM = 6.0",
            "_PROBABILITY_NULL_REASON": "_PROBABILITY_NULL_REASON = (",
        },
        "nowcast_reliability_live.py": {
            "PRIMARY_VARIANT": 'PRIMARY_VARIANT = "no_orog"',
            "EXTRA_REPORT_LEADS": "EXTRA_REPORT_LEADS =",
            "BACKTEST_LEADS": "BACKTEST_LEADS =",
        },
    }
    py_refs = {}
    for fname, markers in py_markers.items():
        refuse = re_dir / fname
        py_refs[fname] = {k: _line_of(refuse, v) for k, v in markers.items()}
    return {
        "html": {"file": client["app_file"], "lines": html_refs},
        "python": py_refs,
    }


# --------------------------------------------------------------------------- #
# Assemblaggio
# --------------------------------------------------------------------------- #
def build_audit(root, html=None) -> dict:
    root = Path(root).resolve()
    version = _parse_version(root)
    design = load_design(root)
    nowcast_ensemble = audit_nowcast_ensemble(root, design)
    reliability = audit_nowcast_reliability(root)
    point_dataset = audit_point_dataset(root)
    payloads = audit_payloads(root)
    client = audit_client(root, Path(html) if html else None)
    coloring = audit_coloring(root, design, client, nowcast_ensemble)
    tracking_cone = audit_tracking_cone(root, design, client)
    dr_doc = _read_json(root / "docs" / "DATA_RELIABILITY_STATUS.json")
    dq_doc = _read_json(root / "docs" / "DATA_SOURCE_STATUS.json")
    data_reliability = {
        "schema": dr_doc.get("schema"),
        "generated_at": dr_doc.get("generated_at"),
        "sources_total": (dr_doc.get("summary") or {}).get("sources_total"),
        "by_level": (dr_doc.get("summary") or {}).get("by_level"),
        "levels": [lv.get("label_it") or lv.get("code") for lv in (dr_doc.get("levels") or [])],
        "levels_count": len(dr_doc.get("levels") or []),
        "green_used_declared": (dr_doc.get("palette") or {}).get("green_used"),
        "risk_palette_distinct_declared": (dr_doc.get("palette") or {}).get("risk_palette_distinct"),
        "semantics": (dr_doc.get("palette") or {}).get("semantics"),
        "not_probability": (dr_doc.get("definitions") or {}).get("not_probability"),
        "not_hazard": (dr_doc.get("definitions") or {}).get("not_hazard"),
    }
    dq_summary = dq_doc.get("summary") or {}
    data_quality_summary = {
        "schema": dq_doc.get("schema"),
        "sources_total": dq_summary.get("sources_total"),
        "by_status": dq_summary.get("by_status"),
        "checks_total": dq_summary.get("checks_total"),
        "checks_by_status": dq_summary.get("checks_by_status"),
    }
    archived_files = sorted((root / "audit").glob("ensemble_*.json"))
    archived_experiments = {
        "count": len(archived_files),
        "files": [p.name for p in archived_files],
    }
    raw_nowcast = _read_json(root / "data" / "radar" / "nowcast.json")
    line_refs = audit_line_refs(root, client)
    inputs = {}
    for rel in (
        "VERSION",
        "scripts/radar_engine/nowcast_ensemble.py",
        "scripts/radar_engine/nwp_motion.py",
        "scripts/radar_engine/forecast.py",
        "scripts/radar_engine/config.py",
        "scripts/radar_engine/nowcast_reliability_live.py",
        "scripts/radar_engine/nowcast_verify.py",
        "scripts/quality/reliability.py",
        "scripts/quality/catalog.py",
        "docs/DATA_RELIABILITY_STATUS.json",
        "docs/DATA_SOURCE_STATUS.json",
        "docs/MODEL_COMPARISON.json",
        "docs/NOWCAST_PERFORMANCE.json",
        "docs/NOWCAST_ENSEMBLE_ESITO.md",
        "docs/NOWCAST_ENSEMBLE_CONFERMA.md",
        "docs/NOWCAST_RELIABILITY.md",
        "docs/NOWCAST_RELIABILITY_90.md",
        "docs/SOI_MESH_AUDIT.json",
        "docs/RISK_METHODOLOGY.json",
        "data/radar/nowcast.json",
        "data/radar/nowcast_reliability.json",
        "data/radar/nowcast_reliability_live.json",
        "data/radar/latest.json",
        "data/radar/convective_structures.json",
        "data/latest/meteorisk-points.json",
        "audit/ensemble_advection_ab.json",
        "audit/ensemble_confirm_v4.json",
    ):
        meta = _file_meta(root / rel, root)
        if meta:
            inputs[rel] = meta
    if client.get("app_file"):
        meta = _file_meta(root / client["app_file"], root)
        if meta:
            inputs["html:" + client["app_file"]] = meta

    audit = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "generated_from": {
            "app_version": version.get("app_version"),
            "build": version.get("build"),
            "release_date": version.get("release_date"),
            "app_file": client.get("app_file"),
            "inputs": inputs,
            "nowcast_generated_at": raw_nowcast.get("generated_at"),
            "nowcast_source_slot": raw_nowcast.get("source_slot"),
            "reliability_live_generated_at": reliability["live"]["generated_at"],
            "points_generated_at": point_dataset["generated_at"],
        },
        "design": design,
        "nowcast_ensemble": nowcast_ensemble,
        "nowcast_reliability": reliability,
        "point_dataset": point_dataset,
        "payloads": payloads,
        "client": client,
        "coloring": coloring,
        "tracking_cone": tracking_cone,
        "data_reliability": data_reliability,
        "data_quality_summary": data_quality_summary,
        "archived_experiments": archived_experiments,
        "references": line_refs,
        "_nowcast_raw": {
            "reanchor": raw_nowcast.get("reanchor"),
            "truncation": raw_nowcast.get("truncation"),
        },
        "limitations": [
            "I file live (data/radar/*.json, data/latest/meteorisk-points.json) cambiano a ogni run: i numeri valgono per gli sha256 in generated_from.inputs.",
            "Il payload nowcast.json analizzato e' una fotografia notturna: spread_max_mmh e prob_0p5 sono bassi/zero (nessuna pioggia significativa nel dominio); non e' un campione climatologico.",
            "I backtest citati (docs/NOWCAST_ENSEMBLE_ESITO.md, docs/NOWCAST_ENSEMBLE_CONFERMA.md) sono ARCHIVIATI su configurazioni diverse da quella di produzione (motion_inflation 1.5, deformation 0.0): non sono rieseguiti qui e non certificano la configurazione corrente.",
            "Il numero di membri e la copertura dell'API ensemble di Open-Meteo non sono misurati: il modulo li rileva dinamicamente al fetch e nessun payload ensemble e' salvato nel repo.",
            "La verifica operativa del nowcast e' una contingenza pooled sui pixel (pixel non indipendenti; retention 7 giorni): non e' una statistica per evento ne' una climatologia.",
            "L'audit e' statico (codice, payload, HTML): non esegue il motore ne' verifiche nel browser.",
        ],
        "reproduce": {
            "command": "python -m scripts.quality.uncertainty_audit --out docs/UNCERTAINTY_AUDIT.json",
            "options": {
                "root": "radice del repository",
                "html": "HTML attivo (default APP_FILE di VERSION)",
                "out": "file JSON di output (default docs/UNCERTAINTY_AUDIT.json)",
            },
            "deterministic": True,
        },
    }
    audit["uncertainty_types"] = build_types(audit)
    audit["gaps"] = build_gaps(audit)
    audit["validation_status_14"] = build_status()
    # rimuove il blocco di lavoro interno dal JSON finale
    audit.pop("_nowcast_raw", None)
    return audit


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Audit dell'incertezza (sezione 9)")
    p.add_argument("--root", default=None, help="radice del repository (default: dedotta dal file)")
    p.add_argument("--html", default=None, help="HTML attivo (default APP_FILE di VERSION)")
    p.add_argument("--out", default=None, help="file JSON di output (default docs/UNCERTAINTY_AUDIT.json)")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(_ROOT).resolve()
    out = Path(args.out) if args.out else root / "docs" / "UNCERTAINTY_AUDIT.json"
    if not out.is_absolute():
        out = root / out
    audit = build_audit(root, html=args.html)
    text = json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(json.dumps({
        "out": str(out),
        "bytes": len(text.encode("utf-8")),
        "schema": SCHEMA,
        "sha256": _sha256_bytes(text.encode("utf-8")),
        "gaps": len(audit["gaps"]),
        "uncertainty_types": len(audit["uncertainty_types"]),
        "ensemble_members": audit["nowcast_ensemble"]["payload"]["members"],
        "ensemble_images": audit["nowcast_ensemble"]["payload"]["images_present_on_disk"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
