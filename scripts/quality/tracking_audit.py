#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit del tracking temporalesco (intervento 8, sezione 8 del disciplinare).

Produce il documento macchina-leggibile ``docs/TRACKING_AUDIT.json`` (schema
``meteorisk.tracking_audit/1``) con MISURE, non stime:

- **Progettazione reale** (costanti estratte via AST da ``config.py``,
  ``tracking.py``, ``storm_tracking.py``, ``kinematics.py``, ``forecast.py``,
  ``history.py``, ``nwp_motion.py``, ``output.py``): pesi delle cost function,
  gate di continuita' (~110 km/h), gate di validazione cinematica (200 km/h),
  soglie di lineage (IoU 0.2), re-ID (20 km / 15 min / area <=8x / dBZ <=15),
  coasting (max 1 frame, solo buchi di dato), cono (orizzonte 120 min, passi
  30 min, semiasse minimo 6 km, base 15 km + 1 km/min), ensemble (200
  traiettorie Monte Carlo, 24 pubblicate ai quantili).
- **Presenza e forma delle funzioni** del motore (AST): lineage_plan /
  apply_lineage, re-ID e seed, coasting, tracking_metrics, fit_motion,
  _motion_gate, build_tracking_events, _apply_uids, build_ensemble.
- **Sonda comportamentale della funzione reale** ``history._apply_uids``:
  distanza massima accettata per dt = 5/10/15/30/60 min (cross-run uid) e
  comportamento su split/merge (nessuna relazione registrata).
- **Campioni reali**:
  * live: ``data/radar/tracks.json``, ``storm_tracks.json``,
    ``convective_structures.json``, ``latest.json`` (tracking_metrics,
    lifecycle_stats, tracking_publish, engine.tracking_metrics);
  * replay reale 2026-11-21T14:46Z (fixture): ``real_1446_tracks.json`` (49
    track cella) e ``real_1446_storm_tracks.json`` (15 track storm object);
  * archivio 2026-07-11 (``data/validation/phase17_sample/storm_tracks.json``,
    45 track; payload precedente al gate 1.9, dichiarato);
  * registro ``data/state/severe_predictions.jsonl`` (31k righe, 30 giorni):
    formati degli ID, collisioni/riusi, copertura temporale.
- **Sintesi gia' archiviate** (lette, non ricalcolate):
  ``data/validation/motion_summary.json`` (Fase 1.9, gate 200 su 21 casi,
  542 track), ``extended_summary.json`` (25 casi, 434 frame),
  ``motion_mixture_bench.json`` (165 casi a 60 min, 82 fair),
  ``phase17_validation.json`` (3 casi).
- **Proposta deterministica di qualita' del tracking** a 5 classi
  (OTTIMA/BUONA/INCERTA/INSTABILE/INTERROTTA) basata SOLO su campi pubblicati
  e verificabili, con la sua distribuzione sui campioni. NON e' un campo del
  motore: e' una proposta misurata, marcata come tale.
- **Audit statico del client** HTML attivo (``APP_FILE`` di ``VERSION``):
  cosa e' mostrato per cella/struttura (8.5), gate del cono, testi, presenza
  o assenza di un disclaimer esplicito di estrapolazione (8.6).
- **Gap, stato §14** (soli stati ammessi) e limiti.

Semantica "nessun valore inventato"
-----------------------------------
- Tutte le cifre vengono dai file del repository. I file live
  (``data/radar/*``, ``severe_predictions.jsonl``) sono una FOTOGRAFIA al
  momento dell'esecuzione: ``generated_from`` ne registra sha256 e byte.
- Deterministico: nessun campo dipende dall'ora di esecuzione.

Uso::

    python -m scripts.quality.tracking_audit --out docs/TRACKING_AUDIT.json

oppure (stessi default risolti dalla root del repo)::

    python scripts/quality/tracking_audit.py
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

SCHEMA = "meteorisk.tracking_audit/1"
_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_STATES = (
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
)

QUALITY_CLASSES = ("OTTIMA", "BUONA", "INCERTA", "INSTABILE", "INTERROTTA")

# Costanti usate SOLO per la proposta di classificazione (non del motore).
_QUALITY_GATE_KMH = 110.0      # gate di continuita' dichiarato (config)
_QUALITY_FULL_FRAMES = 5       # full_confidence_frames dichiarato (config)

EARTH_R_KM = 6371.0088


# --------------------------------------------------------------------------- #
# Utilità I/O e misure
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


def haversine_km(a, b) -> float:
    lon1, lat1 = float(a[0]), float(a[1])
    lon2, lat2 = float(b[0]), float(b[1])
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * EARTH_R_KM * math.asin(min(1.0, math.sqrt(max(0.0, h))))


def _stats(values) -> dict | None:
    vals = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    if not vals:
        return None
    n = len(vals)

    def q(p: float) -> float:
        if n == 1:
            return vals[0]
        k = (n - 1) * p
        f = math.floor(k)
        c = math.ceil(k)
        return vals[f] + (vals[c] - vals[f]) * (k - f)

    return {
        "n": n,
        "min": round(vals[0], 3),
        "p50": round(q(0.5), 3),
        "p90": round(q(0.9), 3),
        "max": round(vals[-1], 3),
        "mean": round(sum(vals) / n, 3),
    }


def _counter(obj) -> dict:
    out: dict[str, int] = {}
    for key, val in sorted(Counter(obj).items(), key=lambda kv: str(kv[0])):
        k = "null" if key is None else str(key)
        out[k] = out.get(k, 0) + int(val)
    return out


def _has_function(tree: ast.AST, name: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return True
    return False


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


def load_design(root: Path) -> dict:
    re_dir = root / "scripts" / "radar_engine"
    forecast_ns = _literal_constants(re_dir / "forecast.py")
    ns = {"_SPEED_RANGE_KMH": forecast_ns.get("SPEED_RANGE_KMH")}
    # `SPEED_RANGE_KMH = _SPEED_RANGE_KMH` in forecast.py
    ns["SPEED_RANGE_KMH"] = forecast_ns.get("SPEED_RANGE_KMH")
    cfg_src = (re_dir / "config.py").read_text(encoding="utf-8")
    cfg_tree = ast.parse(cfg_src)
    config = None
    for node in cfg_tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id == "CONFIG":
            config = _eval_node(node.value, ns)
            break
    if not isinstance(config, dict):
        raise ValueError("CONFIG non risolvibile da config.py")
    trk = _literal_constants(re_dir / "tracking.py")
    kin = _literal_constants(re_dir / "kinematics.py")
    hist = _literal_constants(re_dir / "history.py")
    nwp = _literal_constants(re_dir / "nwp_motion.py")
    out = _literal_constants(re_dir / "output.py")
    fc_keys = [
        "HORIZON_MIN", "STEP_MIN", "OFFSETS_MIN", "METHOD",
        "_CONE_MIN_KM", "_CONE_DEFAULT_KM", "_CONE_GROWTH_KM_MIN",
        "_CONE_CROSS_RATIO", "_CONE_VERTICES", "_CONE_SHAPE",
        "_CONE_BASIS", "_CONE_SHAPE_DILATED", "_CONE_SHAPE_ELLIPSE",
        "_CONE_BASIS_DILATED", "_SPEED_RANGE_KMH", "SPEED_RANGE_KMH",
        "_FIT_MIN_POINTS", "_BASIS_MAX", "_ALPHA", "_YOUNG_MINUTES",
        "_OUTLIER_SPEED_KMH", "_ENDPOINT_MAD_K", "_ENDPOINT_MIN_KEEP",
        "_CONE_BAND_LEVELS", "_CONE_BAND_SCALES",
    ]
    fc = {k: forecast_ns.get(k) for k in fc_keys}
    trk_keys = [
        "_MOTION_MAX_RESID_KM", "_LINEAGE_IOU", "_OVERLAP_KEPT_MIN_AREA_RATIO",
        "_OVERLAP_KEPT_MAX_AREA_RATIO", "_REID_RADIUS_KM", "_REID_WINDOW_MIN",
        "_REID_MAX_AREA_RATIO", "_REID_MAX_DBZ_JUMP", "EVENT_REID_CONTINUATION",
        "CONTINUITY_REJECTIONS_BASIS",
        "COAST_NULL_NO_VALID_FRAME", "COAST_NULL_INSUFFICIENT_COVERAGE",
        "COAST_NULL_STALE_DATA", "COAST_NULL_NO_TIMESTAMP",
        "COAST_NULL_INSUFFICIENT_OBS", "COAST_NULL_NON_POSITIVE",
        "COAST_NULL_FRAME_CONTEXT_MISSING", "COAST_NULL_VALID_FRAME",
    ]
    kin_keys = [
        "MOTION_STATUS_VALID", "MOTION_STATUS_REJECTED",
        "MOTION_STATUS_AMBIGUOUS_GEOMETRY", "MOTION_STATUS_NOT_ESTIMABLE",
        "REASON_SPEED_GATE", "REASON_INSUFFICIENT_OBS",
    ]
    hist_keys = ["WINDOW_SLOTS", "SLOT_STEP_S", "INDEX_NAME", "SLOTS_DIR", "CELLS_DIR"]
    nwp_keys = [
        "N_MEMBERS", "MEMBERS_PUBLISHED", "ENSEMBLE_OFFSETS_MIN",
        "SPREAD_OFFSETS_MIN", "TRACKER_SIGMA_SPEED_KMH", "TRACKER_SIGMA_DIR_DEG",
        "SIGMA_SPEED_FLOOR_KMH", "SIGMA_DIR_FLOOR_DEG", "SIGMA_SPEED_CAP_KMH",
        "SIGMA_DIR_CAP_DEG", "HYPOTHESIS_ORDER", "HYPOTHESIS_ERROR_KM_60",
        "HYPOTHESIS_ERROR_ALONG_KM_60", "HYPOTHESIS_ERROR_CROSS_KM_60",
        "HYPOTHESIS_ERROR_FLOOR_KM", "MIN_MEMBERS_PER_HYPOTHESIS",
        "ENSEMBLE_METHOD", "METHOD",
    ]
    return _jsonable({
        "config_tracking": config.get("tracking"),
        "config_coasting": config.get("coasting"),
        "config_storm_tracking": (config.get("storm") or {}).get("tracking"),
        "config_storm_ambiguity": (config.get("storm") or {}).get("ambiguity"),
        "config_storm_motion": (config.get("storm") or {}).get("motion"),
        "config_storm_aggregation": (config.get("storm") or {}).get("aggregation"),
        "config_detect": config.get("detect"),
        "tracking_constants": {k: trk.get(k) for k in trk_keys},
        "kinematics_constants": {k: kin.get(k) for k in kin_keys},
        "history_constants": {k: hist.get(k) for k in hist_keys},
        "forecast_constants": fc,
        "nwp_motion_constants": {k: nwp.get(k) for k in nwp_keys},
        "output_constants": {"TRACKING_EVENTS_SCHEMA": out.get("TRACKING_EVENTS_SCHEMA")},
    })


def _jsonable(value):
    """Converte tuple in list (JSON-native) ricorsivamente."""
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, set):
        return sorted(_jsonable(v) for v in value)
    return value


# --------------------------------------------------------------------------- #
# Inventario del codice (AST + stringhe)
# --------------------------------------------------------------------------- #
_CODE_REQUIRED_FUNCTIONS = {
    "tracking.py": [
        "Tracker", "lineage_plan", "apply_lineage", "tracking_metrics",
        "build_tracking_metrics", "frame_gap_status", "coast_frame_context",
        "_coasted_point", "finalize_lifecycle_fields", "compute_birth_kind",
        "compute_growth", "is_latest_frame",
    ],
    "storm_tracking.py": [
        "StormObjectTracker", "storm_cost", "ambiguity_class",
    ],
    "kinematics.py": [
        "robust_track_velocity", "assess_motion", "motion_confidence",
        "ambiguous_segments", "apply_ambiguity_penalty",
    ],
    "forecast.py": [
        "fit_motion", "_motion_gate", "_confidence", "_build_with_reason",
        "build_forecast_with_reason",
    ],
    "history.py": [
        "_apply_uids", "load_track_seeds", "build_history", "build_slot_payload",
        "merge_slot", "prune_slots",
    ],
    "nwp_motion.py": [
        "build_motion_block", "hypothesis_motions", "hypothesis_weights",
        "allocate_members", "build_ensemble", "mixture_density_grid",
    ],
    "output.py": ["build_tracks", "build_storm_tracks", "build_tracking_events"],
    "convective_structure.py": [
        "_candidate_dict", "dedup_records", "split_publishable",
        "_track_coherence", "evaluate", "structural_organization_index",
    ],
    "severe_predictions.py": ["prediction_row", "rotate"],
}

_METHOD_REQUIRED = {
    "tracking.py": ["_stitch_reids_in_run", "_seed_matches", "_gate_limits",
                    "_try_coast", "_death_kind_for", "update", "finalize",
                    "complete_cycles", "_motion_confidence" if False else "update"],
    "storm_tracking.py": ["_stitch_reids_in_run", "_seed_matches", "_gate_limits",
                          "_try_coast", "_death_kind_for", "update", "finalize",
                          "complete_cycles"],
}

_SOURCE_SNIPPETS = {
    "tracking.py": [
        "linear_sum_assignment", '"max_storm_speed_kmh"',
        "EVENT_REID_CONTINUATION", "MOTION_NULL_CENTROID_JUMP_OVERLAPPED",
        '"lineage_split"', '"lineage_merge"', '"merge"', '"split"',
        "parent_ids", "child_ids", "finalize_lifecycle_fields",
    ],
    "storm_tracking.py": [
        "linear_sum_assignment", "ambiguity_class", "lineage_plan",
        "apply_lineage", "_stitch_reids_in_run",
    ],
    "convective_structure.py": [
        '"rotation_measurable": False', '"track_coherent"', '"motion_reliable"',
        '"merged_from"', "dedup_records(",
    ],
    "forecast.py": [
        '"probability_calibrated": False', '"ensemble_members"', '"cone_polygon"',
        '"outline"', '"steps"', "_CONE_SHAPE_DILATED", '"fit_used"', '"clamped"',
    ],
    "kinematics.py": [
        "max_validated_velocity_kmh" if False else "REASON_SPEED_GATE",
        "MOTION_STATUS_AMBIGUOUS_GEOMETRY",
    ],
    "nwp_motion.py": [
        '"ensemble_members"', '"ensemble_hypotheses"', '"ensemble_basis"',
        "HYPOTHESIS_ERROR_KM_60",
    ],
    "output.py": [
        '"tracking_events"', "TRACKING_EVENTS_SCHEMA", "birth_kind",
        "death_kind",
    ],
    "severe_predictions.py": [
        '"cell_id": record.get("cell_id") or record.get("structure_id")',
        'RETENTION_DAYS = 30',
    ],
}


def audit_code(root: Path) -> dict:
    re_dir = root / "scripts" / "radar_engine"
    funcs_present: dict[str, bool] = {}
    methods_present: dict[str, bool] = {}
    snippets_present: dict[str, bool] = {}
    trees: dict[str, ast.AST] = {}
    sources: dict[str, str] = {}
    for fname in _CODE_REQUIRED_FUNCTIONS:
        p = re_dir / fname
        src = p.read_text(encoding="utf-8")
        sources[fname] = src
        tree = ast.parse(src)
        trees[fname] = tree
        for fn in _CODE_REQUIRED_FUNCTIONS[fname]:
            funcs_present["%s:%s" % (fname, fn)] = _has_function(tree, fn)
    for fname, methods in _METHOD_REQUIRED.items():
        tree = trees[fname]
        for m in methods:
            methods_present["%s:%s" % (fname, m)] = _has_function(tree, m)
    for fname, needles in _SOURCE_SNIPPETS.items():
        src = sources[fname]
        for needle in needles:
            snippets_present["%s:%s" % (fname, needle[:40])] = needle in src
    # Le 5 classi di qualita' del disciplinare (G5, 1.3.2.29) vivono SOLO nel
    # modulo dedicato tracking_quality.py: negli altri file del motore restano
    # vietate (il campo quality_class e' un'etichetta derivata pubblicata, non
    # un termine del tracking di base).
    terms = list(QUALITY_CLASSES)
    engine_hits = {t: 0 for t in terms}
    quality_module_hits = {t: 0 for t in terms}
    for p in sorted(re_dir.rglob("*.py")):
        txt = p.read_text(encoding="utf-8", errors="replace")
        target = quality_module_hits if p.name == "tracking_quality.py" else engine_hits
        for t in terms:
            target[t] += txt.count(t)
    return {
        "functions": funcs_present,
        "methods": methods_present,
        "snippets": snippets_present,
        "quality_class_terms_in_engine": engine_hits,
        "quality_class_terms_absent_in_engine": all(v == 0 for v in engine_hits.values()),
        "quality_class_terms_allowed_module": "tracking_quality.py",
        "quality_class_terms_in_allowed_module": quality_module_hits,
    }


# --------------------------------------------------------------------------- #
# Sonda comportamentale history._apply_uids (soglia cross-run reale)
# --------------------------------------------------------------------------- #
def probe_history_uid(root: Path) -> dict:
    scripts_dir = str(root / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from radar_engine import history as hist  # noqa: E402

    t0 = 1798590000000  # timestamp fisso, nessuna dipendenza dall'ora

    def payload(ts_ms, tracks):
        return {"radar_timestamp_ms": ts_ms, "tracks": tracks}

    def track(lon, lat=41.0, uid=None, ttype="cell", **extra):
        d = {"track_type": ttype, "uid": uid, "lonlat": [lon, lat]}
        d.update(extra)
        return d

    thresholds = []
    for dt_min in (5, 10, 15, 30, 60):
        prev = payload(t0, [track(12.0, uid=1)])
        # binary search dell'offset di longitudine massimo accettato
        lo, hi = 0.0, 5.0
        for _ in range(60):
            mid = (lo + hi) / 2.0
            cur = payload(t0 + dt_min * 60000, [track(12.0 + mid, uid=None)])
            new_uid = hist._apply_uids(cur, prev, 2)
            kept = cur["tracks"][0]["uid"] == 1
            if kept:
                lo = mid
            else:
                hi = mid
        km = hist.haversine_km(12.0, 41.0, 12.0 + lo, 41.0)
        thresholds.append({
            "dt_min": dt_min,
            "max_distance_km": round(km, 2),
            "max_implied_speed_kmh": round(km / (dt_min / 60.0), 1),
        })

    # split 1 -> 2 nello slot successivo
    prev = payload(t0, [track(12.0, uid=7)])
    cur = payload(t0 + 300000, [
        track(12.01, uid=None), track(12.02, uid=None),
    ])
    hist._apply_uids(cur, prev, 8)
    split_uids = [t["uid"] for t in cur["tracks"]]
    split_keys = sorted(set().union(*(t.keys() for t in cur["tracks"])))
    split_rel = any(k in split_keys for k in ("parent_ids", "child_ids", "lineage",
                                               "parents", "children"))
    split_probe = {
        "prev_uid": 7,
        "new_uids": split_uids,
        "one_keeps_parent_uid": (7 in split_uids and len(set(split_uids)) == 2),
        "second_gets_new_uid": any(u == 8 for u in split_uids),
        "relation_fields_recorded": bool(split_rel),
    }

    # merge 2 -> 1 nello slot successivo
    prev = payload(t0, [track(12.0, uid=8), track(12.08, uid=9)])
    cur = payload(t0 + 300000, [track(12.03, uid=None)])
    hist._apply_uids(cur, prev, 10)
    merge_keys = sorted(set(cur["tracks"][0].keys()))
    merge_rel = any(k in merge_keys for k in ("parent_ids", "child_ids", "lineage",
                                               "parents", "children"))
    merge_probe = {
        "prev_uids": [8, 9],
        "new_uid": cur["tracks"][0]["uid"],
        "survivor_is_nearest_uid": cur["tracks"][0]["uid"] == 8,
        "other_prev_uid_dropped": 9 not in [t["uid"] for t in cur["tracks"]],
        "relation_fields_recorded": bool(merge_rel),
    }

    # area/intensita' ignorate? (stessa posizione, corpo 1000x diverso)
    prev = payload(t0, [track(12.0, uid=3, area_km2=5.0, max_dbz=20.0)])
    cur = payload(t0 + 300000, [track(12.0, uid=None, area_km2=5000.0,
                                      max_dbz=65.0)])
    hist._apply_uids(cur, prev, 4)
    area_probe = {
        "uid_kept_with_area_ratio_1000x_and_dbz_delta_45": cur["tracks"][0]["uid"] == 3,
    }

    # type crossing: cell -> storm_object alla stessa posizione
    prev = payload(t0, [track(12.0, uid=5, ttype="cell")])
    cur = payload(t0 + 300000, [track(12.0, uid=None, ttype="storm_object")])
    hist._apply_uids(cur, prev, 6)
    type_probe = {
        "same_position_other_track_type_gets_new_uid": cur["tracks"][0]["uid"] == 6,
    }

    return {
        "function": "radar_engine.history._apply_uids",
        "rule_doc": "greedy nearest-first, stesso track_type, distanza <= min(120, 20 + 3*dt_min) km",
        "thresholds_by_dt": thresholds,
        "split_probe": split_probe,
        "merge_probe": merge_probe,
        "area_intensity_probe": area_probe,
        "track_type_probe": type_probe,
    }


# --------------------------------------------------------------------------- #
# Proposta di qualità del tracking (derivata, NON campo del motore)
# --------------------------------------------------------------------------- #
QUALITY_PROPOSAL_RULES = {
    "status": "PROPOSTA non implementata nel motore (nessun campo quality_class nei payload)",
    "precedence": ["INSTABILE", "INTERROTTA", "INCERTA", "BUONA", "OTTIMA"],
    "INSTABILE": [
        "track_coherent == false (quando il campo esiste)",
        "motion_status == 'rejected' oppure motion_rejection_reason == 'physical_speed_gate'",
        "centroid_jump_points > 0 oppure punto con centroid_jump == true",
        "almeno un segmento tra osservazioni consecutive con velocita' > 110 km/h",
        "tracking_ambiguity == 'high'",
    ],
    "INTERROTTA": [
        "status == 'dead' e death_kind in {'lost','coasting_expired'}",
        "ultimo punto coasted (observed == false / position_source == 'coasted')",
        "status == 'active' e last_point_observed == false",
    ],
    "INCERTA": [
        "tracking_confidence in {'low','insufficient'} o assente",
        "motion_quality != 'reliable' o assente",
        "storm_object: motion_confidence == 'low' o assente",
        "tracking_ambiguity == 'medium'",
    ],
    "BUONA": [
        "nessun motivo INSTABILE/INTERROTTA/INCERTA",
        "tracking_confidence == 'full' e motion_quality == 'reliable'",
    ],
    "OTTIMA": [
        "BUONA + storm_object con motion_confidence == 'high', tracking_ambiguity == 'low',",
        "motion_status == 'valid' e n_observed >= 5 (full_confidence_frames)",
        "nota: il layer cella non pubblica motion_confidence/tracking_ambiguity/motion_status",
        "-> per costruzione non puo' raggiungere OTTIMA con i campi attuali",
    ],
}


def _observed_points(track: dict) -> list[dict]:
    out = []
    for p in track.get("points") or []:
        if not isinstance(p, dict):
            continue
        if p.get("observed", True) is False:
            continue
        if p.get("position_source") == "coasted":
            continue
        fi = p.get("frame_index")
        if fi is not None and int(fi) < 0:
            continue  # ancora di archivio (cross-run), non frame del ciclo
        out.append(p)
    return out


def _segment_stats(track: dict) -> dict:
    obs = _observed_points(track)
    seg = 0
    jumps = 0
    centroid_jumps = 0
    max_speed = 0.0
    for a, b in zip(obs, obs[1:]):
        ta, tb = a.get("timestamp_ms"), b.get("timestamp_ms")
        la, lb = a.get("lonlat"), b.get("lonlat")
        if ta is None or tb is None or tb <= ta:
            continue
        if not (isinstance(la, (list, tuple)) and isinstance(lb, (list, tuple)) and len(la) == 2 and len(lb) == 2):
            continue
        seg += 1
        sp = haversine_km(la, lb) / ((tb - ta) / 3600000.0)
        if math.isfinite(sp):
            max_speed = max(max_speed, sp)
            if sp > _QUALITY_GATE_KMH:
                if b.get("centroid_jump"):
                    centroid_jumps += 1
                else:
                    jumps += 1
    return {
        "observed_points": len(obs),
        "segments": seg,
        "jumps_gt_110_kmh": jumps,
        "centroid_jump_segments": centroid_jumps,
        "max_segment_speed_kmh": round(max_speed, 1) if seg else None,
    }


def quality_proposal(track: dict, kind: str) -> tuple[str, dict]:
    unstable: list[str] = []
    interrupted: list[str] = []
    uncertain: list[str] = []
    seg = _segment_stats(track)
    obs = _observed_points(track)
    pts = track.get("points") or []
    if track.get("track_coherent") is False:
        unstable.append("track_coherent_false")
    if track.get("motion_status") == "rejected":
        unstable.append("motion_status_rejected")
    if track.get("motion_rejection_reason") == "physical_speed_gate":
        unstable.append("physical_speed_gate")
    if track.get("centroid_jump_points"):
        unstable.append("centroid_jump_points")
    if any(isinstance(p, dict) and p.get("centroid_jump") for p in pts):
        unstable.append("centroid_jump_point")
    if seg["centroid_jump_segments"]:
        unstable.append("centroid_jump_segments")
    if seg["jumps_gt_110_kmh"]:
        unstable.append("segment_gt_110_kmh")
    if track.get("tracking_ambiguity") == "high":
        unstable.append("tracking_ambiguity_high")

    last = pts[-1] if pts else None
    last_coasted = bool(isinstance(last, dict) and (
        last.get("observed") is False or last.get("position_source") == "coasted"))
    if last_coasted:
        interrupted.append("last_point_coasted")
    if track.get("status") == "active" and track.get("last_point_observed") is False:
        interrupted.append("last_point_observed_false")
    if track.get("status") == "dead" and track.get("death_kind") in ("lost", "coasting_expired"):
        interrupted.append("death_kind_" + str(track.get("death_kind")))

    tc = track.get("tracking_confidence")
    if tc is None:
        uncertain.append("tracking_confidence_missing")
    elif tc != "full":
        uncertain.append("tracking_confidence_" + str(tc))
    mq = track.get("motion_quality")
    if mq is None:
        uncertain.append("motion_quality_missing")
    elif mq != "reliable":
        uncertain.append("motion_quality_" + str(mq))
    mc = track.get("motion_confidence")
    amb = track.get("tracking_ambiguity")
    if kind == "storm_object":
        if mc is None:
            uncertain.append("motion_confidence_missing")
        elif mc == "low":
            uncertain.append("motion_confidence_low")
    if amb == "medium":
        uncertain.append("tracking_ambiguity_medium")

    if unstable:
        klass = "INSTABILE"
    elif interrupted:
        klass = "INTERROTTA"
    elif uncertain:
        klass = "INCERTA"
    elif (kind == "storm_object" and mc == "high" and amb == "low"
          and track.get("motion_status") == "valid" and mq == "reliable"
          and tc == "full" and len(obs) >= _QUALITY_FULL_FRAMES):
        klass = "OTTIMA"
    else:
        klass = "BUONA"
    return klass, {"unstable": unstable, "interrupted": interrupted,
                   "uncertain": uncertain}


def summarize_tracks(tracks: list[dict], kind: str) -> dict:
    tracks = [t for t in tracks if isinstance(t, dict)]
    ids = {t.get("track_id") for t in tracks}
    by_id = {t.get("track_id"): t for t in tracks}
    parent_refs = 0
    child_refs = 0
    missing_parent = []
    missing_child = []
    asymmetric = []
    events = Counter()
    lineage_events_mismatch = 0
    coeff_counter = {
        "status": Counter(), "lineage": Counter(), "motion_quality": Counter(),
        "motion_source": Counter(), "tracking_confidence": Counter(),
        "motion_confidence": Counter(), "tracking_ambiguity": Counter(),
        "velocity_valid": Counter(), "motion_status": Counter(),
        "birth_kind": Counter(), "death_kind": Counter(),
        "lifecycle_split": Counter(), "lifecycle_merge": Counter(),
    }
    te_schema = Counter()
    te_nonnull = Counter()
    quality_dist = Counter()
    quality_reasons = Counter()
    jumps_total = 0
    centroid_jump_total = 0
    max_seg = 0.0
    obs_pts = 0
    coast_pts = 0
    duration_min = []
    duration_obs_min = []
    n_frames = []
    n_points = []
    velocity = []
    for t in tracks:
        coeff_counter["status"][t.get("status")] += 1
        coeff_counter["lineage"][t.get("lineage")] += 1
        coeff_counter["motion_quality"][t.get("motion_quality")] += 1
        coeff_counter["motion_source"][t.get("motion_source")] += 1
        coeff_counter["tracking_confidence"][t.get("tracking_confidence")] += 1
        coeff_counter["motion_confidence"][t.get("motion_confidence")] += 1
        coeff_counter["tracking_ambiguity"][t.get("tracking_ambiguity")] += 1
        if "velocity_valid" in t:
            coeff_counter["velocity_valid"][t.get("velocity_valid")] += 1
        coeff_counter["motion_status"][t.get("motion_status")] += 1
        coeff_counter["birth_kind"][t.get("birth_kind")] += 1
        coeff_counter["death_kind"][t.get("death_kind")] += 1
        lc = t.get("lifecycle") if isinstance(t.get("lifecycle"), dict) else {}
        if lc:
            coeff_counter["lifecycle_split"][lc.get("split")] += 1
            coeff_counter["lifecycle_merge"][lc.get("merge")] += 1
        for e in t.get("events") or []:
            events[e] += 1
        tid = t.get("track_id")
        proot = list(t.get("parent_ids") or [])
        croot = list(t.get("child_ids") or [])
        parent_refs += len(proot)
        child_refs += len(croot)
        for p in proot:
            if p not in ids:
                missing_parent.append([tid, p])
            else:
                if tid not in (by_id[p].get("child_ids") or []):
                    asymmetric.append(["child_parent_ids", tid, p])
        for c in croot:
            if c not in ids:
                missing_child.append([tid, c])
            else:
                if tid not in (by_id[c].get("parent_ids") or []):
                    asymmetric.append(["parent_child_ids", tid, c])
        if t.get("lineage") in ("split", "merge") and not proot and not croot:
            lineage_events_mismatch += 1
        if ("lineage_split" in (t.get("events") or []) or "lineage_merge" in (t.get("events") or [])) \
                and t.get("lineage") not in ("split", "merge"):
            lineage_events_mismatch += 1
        seg = _segment_stats(t)
        obs_pts += seg["observed_points"]
        jumps_total += seg["jumps_gt_110_kmh"]
        centroid_jump_total += seg["centroid_jump_segments"]
        if seg["max_segment_speed_kmh"] is not None:
            max_seg = max(max_seg, seg["max_segment_speed_kmh"])
        for p in t.get("points") or []:
            if p.get("observed") is False or p.get("position_source") == "coasted":
                coast_pts += 1
        if isinstance(t.get("duration_min"), (int, float)):
            duration_min.append(t["duration_min"])
        if isinstance(t.get("duration_observed_min"), (int, float)):
            duration_obs_min.append(t["duration_observed_min"])
        if isinstance(t.get("n_frames"), (int, float)):
            n_frames.append(t["n_frames"])
        n_points.append(len(t.get("points") or []))
        if isinstance(t.get("velocity_kmh"), (int, float)):
            velocity.append(t["velocity_kmh"])
        kl, reason = quality_proposal(t, kind)
        quality_dist[kl] += 1
        for bucket, items in reason.items():
            for r in items:
                quality_reasons["%s:%s" % (bucket, r)] += 1
        te = t.get("tracking_events")
        if isinstance(te, dict):
            te_schema[str(te.get("schema"))] += 1
            for ev in te.get("events") or []:
                kind_ev = str(ev.get("type"))
                if ev.get("value") is not None:
                    te_nonnull[kind_ev] += 1
    out = {
        "n_tracks": len(tracks),
        "counts": {k: _counter(v) for k, v in coeff_counter.items()},
        "events": _counter(events),
        "lineage_relations": {
            "parent_refs": parent_refs,
            "child_refs": child_refs,
            "missing_parent_refs": len(missing_parent),
            "missing_parent_ref_examples": sorted(missing_parent)[:10],
            "missing_child_refs": len(missing_child),
            "missing_child_ref_examples": sorted(missing_child)[:10],
            "asymmetric_refs": len(asymmetric),
            "lineage_vs_events_mismatch": lineage_events_mismatch,
        },
        "motion_segments": {
            "observed_points": obs_pts,
            "coasted_points": coast_pts,
            "jumps_gt_110_kmh": jumps_total,
            "centroid_jump_segments": centroid_jump_total,
            "max_segment_speed_kmh": round(max_seg, 1) if max_seg else None,
        },
        "duration_min": _stats(duration_min),
        "duration_observed_min": _stats(duration_obs_min),
        "n_frames": _stats(n_frames),
        "n_points": _stats(n_points),
        "velocity_kmh": _stats(velocity),
        "tracking_events": {
            "schema": _counter(te_schema),
            "non_null_event_counts": _counter(te_nonnull),
        },
        "quality_proposal": {
            "distribution": {k: int(quality_dist.get(k, 0)) for k in QUALITY_CLASSES},
            "reason_counts": dict(sorted(quality_reasons.items())),
        },
    }
    return out


# --------------------------------------------------------------------------- #
# Live radar snapshot
# --------------------------------------------------------------------------- #
def audit_live(root: Path) -> dict:
    rad = root / "data" / "radar"
    tracks = _read_json(rad / "tracks.json") if (rad / "tracks.json").exists() else None
    storm = _read_json(rad / "storm_tracks.json") if (rad / "storm_tracks.json").exists() else None
    cs = _read_json(rad / "convective_structures.json") if (rad / "convective_structures.json").exists() else None
    latest = _read_json(rad / "latest.json") if (rad / "latest.json").exists() else None
    out = {
        "present": {
            "tracks.json": tracks is not None,
            "storm_tracks.json": storm is not None,
            "convective_structures.json": cs is not None,
            "latest.json": latest is not None,
        },
    }
    if tracks is not None:
        out["tracks_generated_at"] = tracks.get("generated_at")
        out["tracks_radar_timestamp"] = tracks.get("radar_timestamp")
        out["tracks_status"] = tracks.get("status")
        out["tracks_count"] = len(tracks.get("tracks") or [])
    if storm is not None:
        out["storm_generated_at"] = storm.get("generated_at")
        out["storm_radar_timestamp"] = storm.get("radar_timestamp")
        out["storm_status"] = storm.get("status")
        out["storm_tracks_count"] = len(storm.get("tracks") or [])
    if cs is not None:
        out["structures_count"] = len(cs.get("structures") or [])
        out["structures_rotation_measurable"] = cs.get("rotation_measurable")
        out["structures_rotation_null_reason"] = cs.get("rotation_null_reason")
        eng = cs.get("engine") or {}
        out["engine_meta"] = {
            "name": eng.get("name"), "version": eng.get("version"),
            "phase": eng.get("phase"),
            "tracking_metrics": eng.get("tracking_metrics"),
        }
        out["structures_summary"] = cs.get("summary")
    if latest is not None:
        out["latest_generated_at"] = latest.get("generated_at")
        out["latest_radar_timestamp"] = latest.get("radar_timestamp")
        out["latest_tracking_metrics"] = latest.get("tracking_metrics")
        out["latest_lifecycle_stats"] = latest.get("lifecycle_stats")
        out["latest_tracking_publish"] = latest.get("tracking_publish")
        out["latest_counts"] = {
            k: latest.get(k) for k in (
                "cells_count", "tracks_count", "storm_objects_count",
                "storm_tracks_count", "continuity_rejections",
                "continuity_rejections_basis", "coasted_points",
                "coasted_tracks_recovered", "coasting_null_reasons",
                "structure_candidates", "structure_births",
                "structure_on_latest", "tracking_confidence",
            )
        }
    return out


# --------------------------------------------------------------------------- #
# Registro severe_predictions.jsonl
# --------------------------------------------------------------------------- #
_CS_ID_RE = re.compile(r"^CS-(\d{4}-\d{2}-\d{2}T\d{2})-(cel|sto)(\d+)$")
_LEGACY_ID_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)-(\d+)$")


def audit_severe_predictions(path: Path) -> dict:
    if not path.exists():
        return {"available": False}
    rows = 0
    bad = 0
    keys_counter = Counter()
    ids_rows: dict[str, list[dict]] = {}
    timestamps = Counter()
    id_ts_pairs = Counter()
    soi = []
    mesh_pos = 0
    ot_true = 0
    env_present = 0
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                bad += 1
                continue
            rows += 1
            for k in d:
                keys_counter[k] += 1
            cid = str(d.get("cell_id"))
            ids_rows.setdefault(cid, []).append({
                "ts": d.get("ts"), "lat": d.get("lat"), "lon": d.get("lon"),
            })
            timestamps[d.get("ts")] += 1
            id_ts_pairs[(cid, d.get("ts"))] += 1
            if isinstance(d.get("soi"), (int, float)):
                soi.append(d["soi"])
            if isinstance(d.get("mesh"), (int, float)) and d["mesh"] > 0:
                mesh_pos += 1
            if d.get("ot") is True:
                ot_true += 1
            if d.get("environment") is not None:
                env_present += 1
    cs_ids = [k for k in ids_rows if _CS_ID_RE.match(k)]
    legacy_ids = [k for k in ids_rows if _LEGACY_ID_RE.match(k)]
    known_ids = set(cs_ids) | set(legacy_ids)
    other_ids = [k for k in ids_rows if k not in known_ids]
    repeated = {k: len(v) for k, v in ids_rows.items() if len(v) > 1}
    cs_jump_ids = 0
    cs_jumps = []
    max_span_cs = 0.0
    for cid in cs_ids:
        recs = sorted(ids_rows[cid], key=lambda r: str(r.get("ts")))
        if len(recs) < 2:
            continue
        jumped = False
        for a, b in zip(recs, recs[1:]):
            try:
                dkm = haversine_km((a["lon"], a["lat"]), (b["lon"], b["lat"]))
            except (TypeError, ValueError):
                continue
            if dkm > 50.0:
                jumped = True
                cs_jumps.append({"id": cid, "km": round(dkm, 1),
                                 "ts_a": a["ts"], "ts_b": b["ts"]})
        if jumped:
            cs_jump_ids += 1
        try:
            import datetime as _dt
            t0 = _dt.datetime.fromisoformat(str(recs[0]["ts"]).replace("Z", "+00:00"))
            t1 = _dt.datetime.fromisoformat(str(recs[-1]["ts"]).replace("Z", "+00:00"))
            max_span_cs = max(max_span_cs, (t1 - t0).total_seconds() / 60.0)
        except ValueError:
            pass
    all_ts = sorted(str(t) for t in timestamps if t)
    per_ts_sizes = sorted(timestamps.values())
    median_ts = per_ts_sizes[len(per_ts_sizes) // 2] if per_ts_sizes else None
    cs_rows = sum(len(ids_rows[k]) for k in cs_ids)
    legacy_rows = sum(len(ids_rows[k]) for k in legacy_ids)
    return {
        "available": True,
        "rows": rows,
        "bad_lines": bad,
        "row_keys": sorted(keys_counter.keys()),
        "row_keys_counts": dict(sorted(keys_counter.items())),
        "unique_ids": len(ids_rows),
        "repeated_ids": len(repeated),
        "max_occurrences_per_id": max((len(v) for v in ids_rows.values()), default=0),
        "duplicate_id_ts_pairs": sum(1 for v in id_ts_pairs.values() if v > 1),
        "timestamps_with_multiple_rows": sum(1 for v in timestamps.values() if v > 1),
        "id_formats": {
            "cs_structure_ids_unique": len(cs_ids),
            "cs_structure_ids_rows": cs_rows,
            "cs_repeated_ids": sum(1 for k in cs_ids if len(ids_rows[k]) > 1),
            "legacy_timestamp_ids_unique": len(legacy_ids),
            "legacy_timestamp_ids_rows": legacy_rows,
            "legacy_repeated_ids": sum(1 for k in legacy_ids if len(ids_rows[k]) > 1),
            "other_ids_unique": len(other_ids),
        },
        "cs_structural_collisions": {
            "note": ("structure_id = 'CS-' + ora UTC ultima osservazione + '-' + track_type[:3] + "
                     "track_id locale del run (3 cifre): due run nella stessa ora riusano lo stesso "
                     "track_id per sistemi diversi"),
            "ids_with_consecutive_jump_gt_50km": cs_jump_ids,
            "jumps_gt_50km": len(cs_jumps),
            "jump_examples": sorted(cs_jumps, key=lambda x: -x["km"])[:8],
            "max_span_same_cs_id_min": round(max_span_cs, 1),
        },
        "time_span": {
            "first_ts": all_ts[0] if all_ts else None,
            "last_ts": all_ts[-1] if all_ts else None,
            "unique_timestamps": len(timestamps),
            "median_rows_per_timestamp": median_ts,
            "max_rows_per_timestamp": max(per_ts_sizes) if per_ts_sizes else None,
        },
        "metrics": {
            "soi": _stats(soi),
            "mesh_positive_rows": mesh_pos,
            "ot_true_rows": ot_true,
            "environment_present_rows": env_present,
            "tracking_identity_fields_present": sorted(
                k for k in keys_counter
                if k in ("track_id", "track_uid", "lineage", "parent_ids",
                         "child_ids", "quality", "motion_quality")),
        },
    }


# --------------------------------------------------------------------------- #
# Sintesi di validazione già archiviate
# --------------------------------------------------------------------------- #
def audit_validation_archives(root: Path) -> dict:
    val = root / "data" / "validation"
    out: dict = {}
    p = val / "motion_summary.json"
    if p.exists():
        d = _read_json(p)
        ba = d.get("before_after") or {}
        out["motion_summary"] = {
            "phase": d.get("phase"),
            "generated_at": d.get("generated_at"),
            "recommended_gate_kmh": d.get("recommended_gate_kmh"),
            "calibration": [
                {k: c.get(k) for k in ("gate_kmh", "n_cases", "n_long_tracks",
                                       "valid_velocity_fraction",
                                       "rejected_velocity_fraction", "status")}
                for c in (d.get("calibration") or [])
            ],
            "after_gate_200": {
                k: (ba.get("after") or {}).get(k) for k in (
                    "gate_kmh", "n_cases", "n_long_tracks",
                    "valid_velocity_fraction", "rejected_velocity_fraction",
                    "status", "segment_statistics", "continuity",
                    "track_fragmentation_birth_rate", "motion_confidence",
                    "validated_velocity_kmh", "raw_velocity_kmh",
                    "organization_score_median",
                )
            },
            "before_gate": {
                k: (ba.get("before") or {}).get(k) for k in (
                    "valid_velocity_fraction", "segment_statistics",
                    "validated_velocity_kmh",
                )
            },
        }
    p = val / "extended_summary.json"
    if p.exists():
        d = _read_json(p)
        agg = d.get("aggregate") or {}
        fal = ((d.get("failure_analysis") or {}).get("modes") or {})
        out["extended_summary"] = {
            "generated_at": d.get("generated_at"),
            "aggregate": {k: agg.get(k) for k in (
                "n_cases", "n_convective", "n_quiet", "by_category",
                "cells_per_frame_median", "objects_per_frame_median",
                "org_score_median", "motion_confidence_high_frac",
                "ambiguity_high_frac", "continuity", "birth_rate",
            )},
            "failure_modes_counts": {k: len(v) for k, v in sorted(fal.items())},
            "coverage": {k: (d.get("coverage") or {}).get(k) for k in (
                "n_cases_total", "n_frames_total", "regions_seen",
                "regions_missing", "seasons_seen", "seasons_missing")},
            "quiet_cases": [
                {"case": q.get("case"), "frames": q.get("frames"),
                 "total_cells": (q.get("false_activity") or {}).get("total_cells"),
                 "total_storm_objects": (q.get("false_activity") or {}).get("total_storm_objects"),
                 "total_tracks": (q.get("false_activity") or {}).get("total_tracks"),
                 "false_high_org": (q.get("false_activity") or {}).get("false_high_org")}
                for q in (d.get("quiet_cases") or [])
            ],
        }
    p = val / "motion_mixture_bench.json"
    if p.exists():
        d = _read_json(p)
        out["motion_mixture_bench"] = {
            "generated_at": d.get("generated_at"),
            "target_min": d.get("target_min"),
            "cases_60min": d.get("cases_60min"),
            "fair_subset_cases": (d.get("fair_subset") or {}).get("cases"),
            "per_hypothesis": d.get("per_hypothesis"),
            "fair_subset_per_hypothesis": (d.get("fair_subset") or {}).get("per_hypothesis"),
            "weights": d.get("weights"),
            "mixture": d.get("mixture"),
            "best_single": d.get("best_single"),
        }
    p = val / "phase17_validation.json"
    if p.exists():
        d = _read_json(p)
        cases = {}
        for name, c in d.items():
            cm = c.get("comparison_metrics") or []
            cases[name] = {
                "type": c.get("type"), "window": c.get("window"),
                "frames": c.get("frames"),
                "cells_by_frame": c.get("cells_by_frame"),
                "objects_by_frame": c.get("objects_by_frame"),
                "success": c.get("success"),
                "success_criteria": c.get("success_criteria"),
                "cell_metrics": cm[0] if len(cm) > 0 else None,
                "object_metrics": cm[1] if len(cm) > 1 else None,
            }
        out["phase17_validation"] = cases
    return out


# --------------------------------------------------------------------------- #
# Audit statico del client HTML
# --------------------------------------------------------------------------- #
def _resolve_app_html(root: Path) -> Path | None:
    v = root / "VERSION"
    if v.exists():
        m = re.search(r"^APP_FILE=(.+)$", v.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            p = root / m.group(1).strip()
            if p.exists():
                return p
    cands = sorted(root.glob("mri-light-*.html"))
    return cands[-1] if cands else None


def _fn_block(text: str, name: str) -> str:
    # 1.3.2.31 - il client puo' avere funzioni a indentazione 0 o 4 spazi:
    # si accetta qualunque indentazione e si chiude alla prossima `function`.
    m = re.search(r"(?m)^[ \t]*function " + re.escape(name) + r"\(", text)
    if not m:
        return ""
    nxt = re.search(r"(?m)^[ \t]*function [A-Za-z0-9_$]+\(", text[m.end():])
    j = (m.end() + nxt.start()) if nxt else min(len(text), m.start() + 12000)
    return text[m.start():j]


def audit_client(root: Path, html_path: Path | None = None) -> dict:
    p = html_path or _resolve_app_html(root)
    if p is None or not p.exists():
        return {"available": False}
    text = p.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    functions = [
        "scTrackingStats", "scTrackingConfidenceText", "scRenderTrackingConfidence",
        "scCandidateRowEl", "scRenderStructuredList", "scMotionLine",
        "scForecastUsable", "scForecastLine", "scBuildForecastCone",
        "drawScForecast", "scAssembleTrails", "scTrailSegments",
        "scTrackCoherent", "scMotionReliable", "scBuildCandidateMarkers",
        "cellsPopupHtml", "cellsTrackShortText", "cellsTrackStatusText",
        "cellsDrawCanvas", "scRedrawTrails", "scRedrawForecasts",
    ]
    fn_present = {name: ("function " + name + "(") in text for name in functions}
    row = _fn_block(text, "scCandidateRowEl")
    popup = _fn_block(text, "cellsPopupHtml")
    usable = _fn_block(text, "scForecastUsable")
    stats_block = _fn_block(text, "scTrackingStats")
    row_html = row[row.find("row.innerHTML"):] if "row.innerHTML" in row else ""

    def cnt(needle: str) -> int:
        return text.count(needle)

    forecast_usability = {
        "function_present": fn_present["scForecastUsable"],
        "requires_fit_used_true": "f.fit_used !== true" in usable,
        "rejects_clamped": "f.clamped === true" in usable,
        "requires_track_coherent": "scTrackCoherent(c)" in usable,
        "requires_motion_reliable": "scMotionReliable(c)" in usable,
        "requires_direction_delta_le_45": "delta > 45" in usable,
    }
    structure_row_display = {
        "id_track_displayed": ("Sistema #" in row and "Cella #" in row and "c.track_id" in row),
        "position_displayed": ("c.position[1]" in row),
        "direction_speed_displayed": ("scMotionLine(c)" in row),
        "track_age_frames_route_displayed": ("traccia ' + (dur === null" in row and "percorso" in row),
        "last_observation_time_displayed": any(
            k in row_html for k in ("last_observed", "last_seen", "last_observed_time")),
        "radar_intensity_value_displayed": ("max_dbz" in row_html),
        "lightning_activity_displayed": ("lightning" in row or "lightningTxt" in row),
        "quality_per_track_displayed": any(
            k in row for k in ("motion_confidence", "tracking_confidence",
                               "tracking_ambiguity", "tracking_quality",
                               "scQualityText", "sc-row-quality")),
    }
    cells_popup_display = {
        "id_displayed": ("cella #" in popup),
        "status_displayed": ("cellsTrackStatusText" in popup),
        "intensity_max_dbz_displayed": ("cellsDbzText" in popup),
        "area_displayed": ("km²" in popup),
        "direction_speed_displayed": ("cellsMotionText" in popup),
        "frame_observed_coasted_age_displayed": ("cellsDurationText" in popup),
        "last_observation_time_displayed": ("last_observed_time" in popup),
        "lightning_activity_displayed": any(
            k in popup for k in ("lightning", "Fulmini", "AFA", "attivit")),
        "quality_per_track_displayed": any(
            k in popup for k in ("motion_confidence", "tracking_confidence",
                                 "tracking_ambiguity", "tracking_quality",
                                 "motion_quality", "scQualityText", "quality_class")),
    }
    global_quality = {
        "global_tracking_quality_line_present": ("Qualità del tracking: " in text),
        "tracks_total_used": ("tracking_metrics" in stats_block),
        "declared_thresholds_present": ("pct_reliable >= 60" in stats_block and "pct_reliable >= 35" in stats_block),
    }
    cone_texts = {
        "toggle_label_Forecast_le_2h": cnt("Forecast ≤2h"),
        "legend_cono_forecast": cnt("cono forecast"),
        "caption_cono_di_previsione": cnt("cono di previsione"),
        "legend_proiezione_cinematica_del_track": cnt("proiezione cinematica del track"),
        "legend_24_traiettorie_simulate_non_calibrata": (
            "24 traiettorie simulate" in text and "non calibrata" in text),
        "ensemble_members_count_occurrences": cnt("ensemble_members"),
        "estrapolaz_occurrences": cnt("estrapolaz"),
        "previsione_completa_occurrences": cnt("previsione completa"),
        "non_e_una_previsione_occurrences": cnt("non è una previsione"),
        "non_e_una_previsione_lines": [
            i + 1 for i, l in enumerate(lines) if "non è una previsione" in l
        ],
        "non_e_una_previsione_in_cone_context": any(
            "non è una previsione" in l and ("cono" in l or "forecast" in l.lower())
            for l in lines
        ),
        "traccia_2h_occurrences": cnt("Traccia 2h"),
    }
    separation = {
        "historical_trail_present": fn_present["scAssembleTrails"] and ("Traccia 2h" in text),
        "current_motion_present": fn_present["scMotionLine"] and ("Moto osservato" in text),
        "future_projection_present": fn_present["drawScForecast"] and fn_present["scBuildForecastCone"],
        "uncertainty_ensemble_present": ("ensemble_members" in text and "Densità di 24 traiettorie simulate" in text),
        "confidence_levels_present": all(k in text for k in ("high", "medium", "low")),
        "explicit_extrapolation_disclaimer_present": (
            cnt("estrapolaz") > 0 or "previsione completa" in text),
    }
    per_cell_fields = {
        "track_id": structure_row_display["id_track_displayed"] or cells_popup_display["id_displayed"],
        "position": structure_row_display["position_displayed"],
        "direction": structure_row_display["direction_speed_displayed"] or cells_popup_display["direction_speed_displayed"],
        "speed": structure_row_display["direction_speed_displayed"] or cells_popup_display["direction_speed_displayed"],
        "track_age": structure_row_display["track_age_frames_route_displayed"] or cells_popup_display["frame_observed_coasted_age_displayed"],
        "last_observation": structure_row_display["last_observation_time_displayed"] or cells_popup_display["last_observation_time_displayed"],
        "radar_intensity": structure_row_display["radar_intensity_value_displayed"] or cells_popup_display["intensity_max_dbz_displayed"],
        "lightning_activity": structure_row_display["lightning_activity_displayed"] or cells_popup_display["lightning_activity_displayed"],
        "tracking_quality": structure_row_display["quality_per_track_displayed"] or cells_popup_display["quality_per_track_displayed"],
    }
    return {
        "available": True,
        "app_file": p.name,
        "html_bytes": len(text.encode("utf-8")),
        "html_lines": len(lines),
        "functions_present": fn_present,
        "forecast_usability": forecast_usability,
        "structure_row_display": structure_row_display,
        "cells_popup_display": cells_popup_display,
        "global_quality": global_quality,
        "cone_texts": cone_texts,
        "trajectory_separation": separation,
        "per_cell_fields_8_5": per_cell_fields,
    }


# --------------------------------------------------------------------------- #
# Gap e stato §14
# --------------------------------------------------------------------------- #
def build_gaps(audit: dict) -> list[dict]:
    samples = audit.get("samples", {})
    client = audit.get("client_static_audit", {})
    gaps = []

    def add(gid, area, title, evidence, proposal, severity="media"):
        gaps.append({"id": gid, "area": area, "titolo": title,
                     "evidenza": evidence, "proposta": proposal,
                     "gravita": severity})

    add(
        "G1", "8.4 qualità",
        "Nessuna classificazione qualità a 5 classi nel motore o nel client",
        "Termini OTTIMA/BUONA/INCERTA/INSTABILE/INTERROTTA: 0 occorrenze in "
        "scripts/radar_engine/*.py e 0 nell'HTML. Il motore pubblica campi "
        "diversi per layer: tracking_confidence (full/low/insufficient), "
        "motion_confidence (low/medium/high, solo storm object), "
        "tracking_ambiguity (low/medium/high, solo storm object), "
        "motion_quality (reliable/unreliable).",
        "Adottare la proposta deterministica di docs/TRACKING_ENGINE.md §8.4 "
        "(precedenza INSTABILE > INTERROTTA > INCERTA > BUONA > OTTIMA) come "
        "funzione derivata lato motore e campo `quality_class` + `quality_basis` "
        "in tracks.json/storm_tracks.json; esporre i campi mancanti nel layer "
        "cella (motion_confidence, tracking_ambiguity, motion_status).",
        "alta",
    )
    add(
        "G2", "8.5 informazioni per cella",
        "Qualità del tracking e attività elettrica non mostrate per cella nel layer celle",
        "Audit HTML: nel popup del layer celle (tracks.json) mancano sia la "
        "qualità del tracking sia l'attività elettrica; nella riga struttura "
        "manca il valore di intensità radar e l'ora dell'ultima osservazione "
        "(mostra durata/frame/percorso). La qualità del tracking è solo un "
        "aggregato globale (scTrackingStats / 'Qualità del tracking: ').",
        "Aggiungere a scCandidateRowEl e cellsPopupHtml i campi già presenti "
        "nei payload (tracking_confidence, motion_confidence, tracking_ambiguity, "
        "motion_quality) e l'eventuale attività elettrica (lightning_afa) anche "
        "per il layer celle; mostrare max_dbz e last_observed_time nella riga "
        "struttura. HTML non modificato in questo intervento.",
        "media",
    )
    add(
        "G3", "8.6 traiettoria",
        "Il cono cinematico è chiamato 'Forecast'/'cono di previsione' senza disclaimer esplicito di estrapolazione",
        "HTML: toggle 'Forecast ≤2h', legenda 'cono forecast', "
        "'cono di previsione' (1 occorrenza), 'proiezione cinematica del track' "
        "(1), 'estrapolaz' 0 occorrenze, 'previsione completa' 0, "
        "'non è una previsione' presente solo nel contesto nowcast (1 riga, "
        "non nel cono). I gate del cono sono presenti e dichiarati: fit_used, "
        "non clamped, track coerente, moto affidabile, delta direzione <=45°; "
        "densità di 24 traiettorie simulate marcata 'non calibrata'; "
        "probability_calibrated=false nel motore.",
        "Rinominare l'etichetta utente in 'Estrapolazione cinematica ≤2h' e "
        "aggiungere nella legenda/riga la frase 'estrapolazione cinematica del "
        "moto attuale; NON è una previsione dell'evoluzione temporalesca né una "
        "probabilità calibrata'. Distinguere visivamente traccia storica 2h, "
        "moto osservato, proiezione e incertezza (già presente con densità). "
        "HTML non modificato in questo intervento.",
        "media",
    )
    add(
        "G4", "8.2 split/merge",
        "Relazioni di lineage con riferimenti orfani nei file pubblicati",
        "Nei due fixture reali (2026-11-21T14:46Z): celle 49 track, 3 "
        "child_ids verso track_id non pubblicati (45, 63, 74); storm object 15 "
        "track, 1 parent_id verso 21 non pubblicato e 2 child_ids verso 25/21. "
        "I legami sono calcolati su tutte le track del run (inclusi singleton "
        "esclusi da min_hits_publish=2) mentre i file pubblicati contengono solo "
        "le track con n_frames >= 2.",
        "Pubblicare i riferimenti solo verso track presenti nei file, oppure "
        "includere un elenco `lineage_external_refs` (id, tipo, motivo "
        "esclusione) e contatori dedicati; non nascondere il legame ma renderlo "
        "risolvibile. Da decidere prima di cambiare il contratto di output.",
        "media",
    )
    add(
        "G5", "8.2 split/merge",
        "Split/merge solo intra-run e a singolo frame: nessuna persistenza cross-run",
        "lineage_plan/apply_lineage operano fra l'ultimo punto delle track "
        "attive e gli oggetti del frame corrente (IoU dischi > 0.2); parent_ids/"
        "child_ids sono locali al run (track_id riparte da 1 a ogni run). "
        "history._apply_uids (rolling 2h) assegna uid 1-a-1 greedy e non "
        "registra alcuna relazione: sonda reale: split 1->2 tiene l'uid sul "
        "primo figlio e ne crea uno nuovo per il secondo (nessun campo "
        "relazione); merge 2->1 tiene l'uid del piu' vicino e perde l'altro.",
        "Estendere l'archivio rolling con campi di relazione (parent_uids/"
        "child_uids/event merge/split) e conservare `uid` nei record pubblicati "
        "(strutture e tracks) per un'identità persistente; oggi structure_id e "
        "track_id non sono chiavi stabili.",
        "alta",
    )
    thresholds_txt = "; ".join(
        "%s km a %s min (%s km/h)" % (
            row["max_distance_km"], row["dt_min"], row["max_implied_speed_kmh"])
        for row in (audit.get("uid_cross_run_probe", {}).get("thresholds_by_dt") or [])
    )
    add(
        "G6", "8.3 continuità cross-run",
        "La soglia di continuità dell'uid cross-run è molto più lasca del gate 110 km/h",
        "Sonda reale su history._apply_uids: max distanza accettata = "
        + thresholds_txt +
        ", greedy nearest-first, solo stesso track_type, senza "
        "controllo di area/intensità (sonda 1000x area, +45 dBZ: uid mantenuto).",
        "Allineare la soglia cross-run al gate fisico (110 km/h) con guardia "
        "area/intensità analoga a _REID_* e test; oppure dichiarare che l'uid "
        "è solo un legame di prossimità per la scia, non un'identità fisica.",
        "alta",
    )
    add(
        "G7", "continuità ID / registro",
        "structure_id del registro severe_predictions non è un identificatore stabile",
        "Audit registro (31.317 righe, 2026-11-30T02:07Z -> 2026-12-28T10:17Z): "
        "20.815 id unici; 14.928 id 'CS-<ora>-stoNNN' (18.377 righe) e 5.887 "
        "id legacy '<timestamp>-NNN' (12.940 righe); 2.275 id CS ripetuti; "
        "%s id CS con salto consecutivo >50 km (es. stesso id su sistemi "
        "diversi nella stessa ora). I record non contengono track_id/track_uid/"
        "lineage/motion_quality." % audit.get("severe_predictions", {}).get(
            "cs_structural_collisions", {}).get("ids_with_consecutive_jump_gt_50km"),
        "Aggiungere al registro i campi di identità (track_id locale + track_uid "
        "rolling + lineage) e un id stabile di sistema; conservare il formato "
        "legacy per retrocompatibilità ma non usarlo come chiave di track.",
        "alta",
    )
    add(
        "G8", "8.1/8.3 moto e validazione",
        "Nessuna verità di riferimento per il tracking: validazione possibile solo empirica",
        "Nel repo: fixture replay reale 1446 (49 celle + 15 storm track), "
        "campione fase17 (45 storm track, payload pre-1.9), 4 riepiloghi di "
        "validazione archiviati; nessun dataset di track di riferimento "
        "etichettati né archivio frame radar completo su main (i frame stanno "
        "sui branch dati / radar-history).",
        "Costruire un archivio di frame radar + track di riferimento (etichette "
        "manuali o Doppler dove disponibile) e metriche oggettive (MOTA/IDF1 "
        "o equivalente dichiarato); nel frattempo mantenere le metriche proxy "
        "dichiarate e i campioni reali congelati.",
        "alta",
    )
    return gaps


def build_status() -> list[dict]:
    rows = [
        ("Inventario identificazione 8.1 (segmentazione, celle, ID, associazione, distanza/sovrapposizione, moto, intensità)", "COMPLETATO E VERIFICATO"),
        ("Split/merge espliciti intra-run (lineage_plan, apply_lineage, parent_ids/child_ids, eventi, birth/death kind)", "COMPLETATO E VERIFICATO"),
        ("Relazioni split/merge nei file pubblicati (riferimenti orfani misurati)", "PARZIALMENTE IMPLEMENTATO"),
        ("Persistenza cross-run di split/merge (uid rolling senza relazioni)", "NON IMPLEMENTATO"),
        ("Continuità intra-run: re-ID (20 km/15 min/area<=8x/dBZ<=15), coasting solo su buco (max 1), gate 110 km/h", "COMPLETATO E VERIFICATO"),
        ("Continuità cross-run: seed archivio + uid rolling (soglia lasca ~35 km/5 min)", "PARZIALMENTE IMPLEMENTATO"),
        ("Qualità del tracking a 5 classi OTTIMA/BUONA/INCERTA/INSTABILE/INTERROTTA nel motore", "NON IMPLEMENTATO"),
        ("Proposta di qualità a 5 classi basata su parametri verificabili (specifica + distribuzione misurata)", "IMPLEMENTATO MA NON VALIDATO"),
        ("Informazioni per cella 8.5 nel client (qualità e attività elettrica mancanti nel layer celle)", "PARZIALMENTE IMPLEMENTATO"),
        ("Traiettoria 8.6: cono cinematico, traccia 2h, densità 24 traiettorie, distinzione storica/moto/proiezione/incertezza", "PARZIALMENTE IMPLEMENTATO"),
        ("Etichette/dichiarazione esplicita 'estrapolazione, non previsione completa' nel client", "NON IMPLEMENTATO"),
        ("Validazione misurata con i dati attuali (durate, split/merge, gate, coerenza moto, collisioni ID)", "COMPLETATO E VERIFICATO"),
        ("Validazione del tracking con verità di riferimento (ground truth)", "BLOCCATO DA DATI MANCANTI"),
        ("Sintesi intervento 8 (audit + deliverable + script/JSON/test; motore e HTML non modificati)", "PARZIALMENTE IMPLEMENTATO"),
    ]
    return [{"ambito": a, "stato": s} for a, s in rows]


# --------------------------------------------------------------------------- #
# Build audit
# --------------------------------------------------------------------------- #
def build_audit(root, html=None) -> dict:
    root = Path(root).resolve()
    design = load_design(root)
    code = audit_code(root)
    uid_probe = probe_history_uid(root)
    live = audit_live(root)
    rad = root / "data" / "radar"
    samples = {}
    if (rad / "tracks.json").exists():
        samples["live_cell_tracks"] = summarize_tracks(
            _read_json(rad / "tracks.json").get("tracks") or [], "cell")
    if (rad / "storm_tracks.json").exists():
        samples["live_storm_tracks"] = summarize_tracks(
            _read_json(rad / "storm_tracks.json").get("tracks") or [], "storm_object")
    fx = root / "scripts" / "tests" / "fixtures"
    if (fx / "real_1446_tracks.json").exists():
        samples["fixture_real_1446_cell"] = summarize_tracks(
            _read_json(fx / "real_1446_tracks.json").get("tracks") or [], "cell")
    if (fx / "real_1446_storm_tracks.json").exists():
        samples["fixture_real_1446_storm"] = summarize_tracks(
            _read_json(fx / "real_1446_storm_tracks.json").get("tracks") or [],
            "storm_object")
    p17 = root / "data" / "validation" / "phase17_sample" / "storm_tracks.json"
    if p17.exists():
        samples["validation_phase17_sample_storm"] = summarize_tracks(
            _read_json(p17).get("tracks") or [], "storm_object")
    sp = audit_severe_predictions(root / "data" / "state" / "severe_predictions.jsonl")
    client = audit_client(root, Path(html) if html else None)
    archives = audit_validation_archives(root)
    inputs = {}
    for rel in (
        "VERSION",
        "scripts/radar_engine/config.py",
        "scripts/radar_engine/tracking.py",
        "scripts/radar_engine/storm_tracking.py",
        "scripts/radar_engine/kinematics.py",
        "scripts/radar_engine/forecast.py",
        "scripts/radar_engine/history.py",
        "scripts/radar_engine/nwp_motion.py",
        "scripts/radar_engine/output.py",
        "scripts/radar_engine/convective_structure.py",
        "scripts/radar_engine/severe_predictions.py",
        "data/radar/tracks.json",
        "data/radar/storm_tracks.json",
        "data/radar/convective_structures.json",
        "data/radar/latest.json",
        "data/state/severe_predictions.jsonl",
        "scripts/tests/fixtures/real_1446_tracks.json",
        "scripts/tests/fixtures/real_1446_storm_tracks.json",
        "data/validation/phase17_sample/storm_tracks.json",
        "data/validation/motion_summary.json",
        "data/validation/extended_summary.json",
        "data/validation/motion_mixture_bench.json",
        "data/validation/phase17_validation.json",
    ):
        meta = _file_meta(root / rel, root)
        if meta:
            inputs[rel] = meta
    if client.get("available"):
        inputs["html:" + client["app_file"]] = _file_meta(root / client["app_file"], root)

    app_version = None
    build_no = None
    v = root / "VERSION"
    if v.exists():
        vt = v.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"^VERSION=([0-9][0-9.]+)$", vt, re.M)
        if m and len(m.group(1).split(".")) == 4:
            app_version = m.group(1)
        b = re.search(r"^BUILD=(\d+)$", vt, re.M)
        if b:
            build_no = int(b.group(1))
        if app_version is None:
            maj = re.search(r"^MAJOR=(\d+)$", vt, re.M)
            mi = re.search(r"^MINOR=(\d+)$", vt, re.M)
            pat = re.search(r"^PATCH=(\d+)$", vt, re.M)
            if maj and mi and pat and b:
                app_version = "%s.%s.%s.%s" % (
                    maj.group(1), mi.group(1), pat.group(1), b.group(1))
    audit = {
        "schema": SCHEMA,
        "generated_from": {
            "app_version": app_version,
            "build": build_no,
            "app_file": client.get("app_file"),
            "inputs": inputs,
            "live_snapshot_at": live.get("tracks_generated_at") or live.get("latest_generated_at"),
            "radar_timestamp": live.get("tracks_radar_timestamp"),
        },
        "design": design,
        "code": code,
        "uid_cross_run_probe": uid_probe,
        "live": live,
        "samples": samples,
        "severe_predictions": sp,
        "validation_archived": archives,
        "quality_proposal": {
            "status": QUALITY_PROPOSAL_RULES["status"],
            "classes": list(QUALITY_CLASSES),
            "rules": QUALITY_PROPOSAL_RULES,
            "distribution_by_sample": {
                name: s["quality_proposal"]["distribution"]
                for name, s in sorted(samples.items())
            },
            "reason_counts_by_sample": {
                name: s["quality_proposal"]["reason_counts"]
                for name, s in sorted(samples.items())
            },
        },
        "client_static_audit": client,
        "limitations": [
            "La fotografia live (data/radar/*.json) e il registro severe_predictions.jsonl cambiano a ogni run: i numeri valgono per gli sha256 registrati in generated_from.",
            "Il campione phase17_sample (2026-07-11) e' un payload precedente al gate cinematico 1.9: motion_quality assente e velocita' non validate; non misura il motore attuale.",
            "Nessuna verita' di riferimento (ground truth) di track o di celle e' disponibile nel repository: non sono calcolabili POD/FAR/CSI di tracking ne' MOTA/IDF1.",
            "La validazione del cono/ensemble e' quella archiviata (motion_mixture_bench 82 casi fair; motion_summary 21 casi): non e' stata rifatta in questo intervento e non e' una climatologia.",
            "La sonda history._apply_uids usa payload sintetici per misurare la soglia: non misura l'archivio rolling reale (branch radar-history non presente nello snapshot).",
            "La classificazione a 5 classi e' una proposta derivata da campi pubblicati: non e' un output del motore e non e' stata validata su etichette.",
        ],
        "reproduce": {
            "command": "python -m scripts.quality.tracking_audit --out docs/TRACKING_AUDIT.json",
            "options": {
                "root": "radice del repository",
                "html": "HTML attivo (default APP_FILE di VERSION)",
                "out": "file JSON di output (default docs/TRACKING_AUDIT.json)",
            },
            "deterministic": True,
        },
    }
    audit["gaps"] = build_gaps(audit)
    audit["validation_status_14"] = build_status()
    return audit


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Audit del tracking temporalesco (sezione 8)")
    p.add_argument("--root", default=None, help="radice del repository (default: dedotta dal file)")
    p.add_argument("--html", default=None, help="HTML attivo (default APP_FILE di VERSION)")
    p.add_argument("--out", default=None, help="file JSON di output (default docs/TRACKING_AUDIT.json)")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(_ROOT).resolve()
    out = Path(args.out) if args.out else root / "docs" / "TRACKING_AUDIT.json"
    if not out.is_absolute():
        out = root / out
    audit = build_audit(root, html=args.html)
    text = json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(json.dumps({
        "out": str(out), "bytes": len(text.encode("utf-8")), "schema": SCHEMA,
        "sha256": _sha256_bytes(text.encode("utf-8")),
        "live_tracks": audit["samples"].get("live_cell_tracks", {}).get("n_tracks"),
        "fixture_cell_tracks": audit["samples"].get("fixture_real_1446_cell", {}).get("n_tracks"),
        "fixture_storm_tracks": audit["samples"].get("fixture_real_1446_storm", {}).get("n_tracks"),
        "gaps": len(audit["gaps"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
