# -*- coding: utf-8 -*-
"""Intervento 5 (sezione 3 del disciplinare): audit SOI e MESH.

Test puri e deterministici (nessuna rete): costanti allineate ai moduli di
produzione, ricostruzione SOI v1, leave-one-out, coerenza config/aggregate per
il peso env, statistiche registro/archivio, matching MESH<->etichette con
zero etichette di grandine (stato BLOCCATO DA DATI MANCANTI), CLI
deterministica.
"""
import json
import math
import os
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
_SCRIPTS = _TESTS.parent
_ROOT = _SCRIPTS.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from radar_engine import convective_structure as cs       # noqa: E402
from radar_engine import severe_stack as ss               # noqa: E402
from radar_engine.config import CONFIG                    # noqa: E402
from radar_engine.phase2 import aggregate as agg          # noqa: E402
from scripts.quality import soi_mesh_audit as audit       # noqa: E402


# ---------------------------------------------------------------------------
# costanti e coerenza con la produzione
# ---------------------------------------------------------------------------
def test_weights_match_production_modules():
    assert audit.SOI_V1_WEIGHTS == dict(cs._DEF_WEIGHTS)
    assert audit.SOI_V2_WEIGHTS == dict(agg.DEFAULT_WEIGHTS)
    assert round(sum(audit.SOI_V1_WEIGHTS.values()), 9) == 1.0
    assert agg.DEFAULT_WEIGHTS["env"] == 0.0
    assert audit.MESH_REFERENCE_THRESHOLDS_MM == (6.35, 19.05, 25.4, 31.75, 38.1, 45.8, 50.0)


def test_config_aggregate_weights_match_default_weights():
    """Regressione del difetto: config.py aveva env=0.08 mentre il default
    (e il test dal 2026-11-21) lo vuole 0.00; main.py passa i pesi di config.
    Se i due divergono, la produzione pesa env malgrado la policy dichiarata."""
    cfg_w = (((CONFIG.get("phase2") or {}).get("aggregate") or {}).get("weights"))
    assert cfg_w == dict(agg.DEFAULT_WEIGHTS)
    assert cfg_w["env"] == 0.0


def test_mesh_constants_coherent_with_severe_stack():
    assert ss.WITT_MESH_MM_COEFF == audit.WITT_COEFF == 2.54
    assert ss.MESH_DH_M == 1000.0
    assert ss.MESH_MIN_CAPPI_LEVELS == 4
    assert ss.WITT_Z_L_DBZ == 40.0 and ss.WITT_Z_U_DBZ == 50.0
    assert ss.WITT_E_DOT_COEFF == 5e-6 and ss.WITT_E_DOT_EXP == 0.084
    assert ss.WITT_SHI_SCALE == 0.1


# ---------------------------------------------------------------------------
# utilita' pure
# ---------------------------------------------------------------------------
def test_quantile_basic_stats_and_correlations():
    q = audit.quantile([0.0, 10.0, 20.0, 30.0], 0.5)
    assert q == pytest.approx(15.0)
    st = audit.basic_stats([1, 2, 3, 4])
    assert st["n"] == 4 and st["min"] == 1.0 and st["max"] == 4.0
    assert st["median"] == pytest.approx(2.5)
    assert st["mean"] == pytest.approx(2.5)
    assert audit.basic_stats([])["n"] == 0
    assert audit.basic_stats([1, 2, float("nan")])["n"] == 2
    assert audit._pearson([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)
    assert audit._pearson([1, 2, 3], [6, 4, 2]) == pytest.approx(-1.0)
    assert audit.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    # con pari: ranghi medi, correlazione definita e <= 1
    s = audit.spearman([1, 1, 2, 3], [1, 2, 2, 3])
    assert s is not None and -1.0 <= s <= 1.0
    blk = audit.correlation_block([(1, 2), (2, 4), (3, 6)], nd=6)
    assert blk["n"] == 3 and blk["pearson"] == pytest.approx(1.0)


def test_haversine_and_parse_ts():
    assert audit.haversine_km(45.0, 9.0, 45.0, 9.0) == 0.0
    d = audit.haversine_km(45.0, 9.0, 45.0, 10.0)  # ~78.6 km a 45N
    assert 77.0 < d < 80.0
    ms = audit.parse_ts_ms("2026-12-30T00:00:00Z")
    assert ms is not None
    assert audit.parse_ts_ms("2026-12-30T00:00:00Z") - audit.parse_ts_ms(
        "2026-12-29T23:00:00Z") == 3600000
    assert audit.parse_ts_ms("non-una-data") is None


# ---------------------------------------------------------------------------
# SOI: formule di riferimento
# ---------------------------------------------------------------------------
def test_level_for_bands():
    assert audit.level_for(49, audit.SOI_V1_BANDS) == "unorganized"
    assert audit.level_for(50, audit.SOI_V1_BANDS) == "organized"
    assert audit.level_for(65, audit.SOI_V1_BANDS) == "strong"
    assert audit.level_for(80, audit.SOI_V1_BANDS) == "intense"
    assert audit.level_for(None, audit.SOI_V1_BANDS) is None
    assert audit.level_for(70, audit.SOI_V2_BANDS) == "strong"


def test_soi_v1_from_components_and_leave_one_out():
    comps = {
        "intensity_core": 0.5, "organization": 0.8, "core_morphology": 0.9,
        "persistence": 1.0, "growth_sustained": 0.4,
    }
    soi, used = audit.soi_v1_from_components(comps)
    expected = round(100 * (0.25 * 0.5 + 0.30 * 0.8 + 0.10 * 0.9
                            + 0.15 * 1.0 + 0.20 * 0.4))
    assert soi == expected
    assert sum(used.values()) == pytest.approx(1.0)
    # leave-one-out: pesi rinormalizzati sui 4 rimanenti
    soi_drop, used_drop = audit.soi_v1_from_components(comps, drop="persistence")
    assert "persistence" not in used_drop
    assert sum(used_drop.values()) == pytest.approx(1.0)
    assert used_drop["organization"] == pytest.approx(0.30 / 0.85)
    assert soi_drop != soi
    # clamp a [0,1] e None su componenti assenti
    assert audit.soi_v1_from_components({"organization": 5.0})[0] == 100
    assert audit.soi_v1_from_components({"organization": -3.0})[0] == 0
    assert audit.soi_v1_from_components({}) == (None, {})
    assert audit.soi_v1_from_components({"organization": float("nan")}) == (None, {})


def test_soi_v2_from_components_matches_aggregate():
    combos = [
        {"base": 65, "hook": 0.0, "structure": 1.2, "env": 9.2, "ot": 0.0},
        {"base": 80, "env": 40.0},
        {"base": 70, "hook": 10.0, "structure": 20.0, "env": 30.0,
         "ot": 5.0, "lightning": 40.0},
        {"env": 50.0},
    ]
    for vals in combos:
        ref = agg.aggregate_ssi_v2(vals.get("base"), vals.get("hook"),
                                   vals.get("structure"), vals.get("env"),
                                   vals.get("ot"), vals.get("lightning"))
        got = audit.soi_v2_from_components(vals)
        if vals.get("base") is None:
            # env da solo, peso 0 -> nessun punteggio
            assert got is None and ref["soi_v2"] is None
        else:
            assert got == ref["soi_v2"]


# ---------------------------------------------------------------------------
# riepiloghi su file sintetici
# ---------------------------------------------------------------------------
def _write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def test_summarize_predictions_synthetic(tmp_path):
    rows = [
        {"ts": "2026-11-01T10:00:00Z", "soi": 70, "mesh": 5.0, "vil_density": 2.0,
         "ot": False, "environment": {"cape_jkg": {"value": 100.0},
                                      "shear_0_6_ms": {"value": 10.0}},
         "lat": 45.0, "lon": 9.0, "version": "0.3.0"},
        {"ts": "2026-11-01T10:10:00Z", "soi": 80, "mesh": 20.0, "vil_density": None,
         "ot": True, "environment": {"cape_jkg": {"value": 500.0},
                                     "shear_0_6_ms": {"value": 20.0}},
         "lat": 44.0, "lon": 10.0, "version": "0.3.0"},
        {"ts": "2026-11-02T10:10:00Z", "soi": 90, "mesh": None, "vil_density": 4.0,
         "ot": None, "environment": None, "lat": 43.0, "lon": 11.0,
         "version": "0.3.0"},
    ]
    p = tmp_path / "pred.jsonl"
    _write_jsonl(p, rows)
    s = audit.summarize_predictions([str(p)], collect_rows=True)
    assert s["rows"] == 3 and s["rows_bad"] == 0
    assert s["period"]["first_ts"] == "2026-11-01T10:00:00Z"
    assert s["period"]["last_ts"] == "2026-11-02T10:10:00Z"
    assert s["mesh"]["present"] == 2 and s["mesh"]["null"] == 1
    assert s["mesh"]["thresholds_mm"]["6.35"] == 1
    assert s["mesh"]["thresholds_mm"]["19.05"] == 1
    assert s["vil_density"]["present"] == 2
    assert s["ot"]["present"] == 2 and s["ot"]["true"] == 1
    assert s["environment"]["present"] == 2
    assert s["correlations"]["soi_mesh"]["n"] == 2
    assert s["by_month"]["2026-11"]["rows"] == 3
    assert s["by_month"]["2026-11"]["mesh_ge_19_05"] == 1
    compact = s["_compact_rows"]
    assert len(compact) == 3 and compact[0][0] < compact[1][0]


def test_summarize_structures_synthetic_and_dedupe(tmp_path):
    recs = [
        {
            "soi": 80, "soi_v2": 60,
            "components": {"intensity_core": 0.8, "organization": 0.9,
                           "core_morphology": 0.8, "persistence": 1.0,
                           "growth_sustained": 0.5},
            "hook": 0.0, "structure": 30.0, "env": 10.0, "ot": 0.0,
            "lightning": None,
            "soi_v2_detail": {"weights_used": {"base": 0.6 / 0.97,
                                               "hook": 0.15 / 0.97,
                                               "structure": 0.10 / 0.97,
                                               "env": 0.08 / 0.97,
                                               "ot": 0.04 / 0.97},
                              "sum_present_weights": 0.97,
                              "components_missing": ["lightning"]},
            "hail": {"mesh_mm": {"value": None, "null_reason": "thermal_levels_missing"},
                     "vil_density_g_m3": {"value": 2.0, "null_reason": None}},
        },
        {
            "soi": 64, "soi_v2": 64,
            "components": {"intensity_core": 0.5, "organization": 0.8,
                           "core_morphology": 0.7, "persistence": 0.8,
                           "growth_sustained": 0.4},
            "hook": None, "structure": None, "env": None, "ot": None,
            "lightning": None,
            "hail": {"mesh_mm": {"value": 12.5, "null_reason": None},
                     "vil_density_g_m3": {"value": None, "null_reason": "vil_product_missing"}},
        },
    ]
    doc = {"generated_at": "2026-12-01T00:00:00Z", "structures": recs}
    p1 = tmp_path / "a" / "convective_structures.json"
    p1.parent.mkdir()
    p1.write_text(json.dumps(doc), encoding="utf-8")
    p2 = tmp_path / "b" / "convective_structures.json"
    p2.parent.mkdir()
    p2.write_text(json.dumps(doc), encoding="utf-8")  # stesso sha256 -> dedup
    s = audit.summarize_structures([str(p1), str(p2)])
    assert s["files_distinct"] == 1
    assert s["files_with_records"] == 1
    assert s["files_duplicates_skipped"] == 1
    assert s["records"] == 2
    # SOI v1 ricostruito: verificare che i due record tornino col registrato
    c = s["components_v1"]
    assert c["intensity_core"]["present"] == 2
    assert c["intensity_core"]["mean"] == pytest.approx(0.65)
    assert c["intensity_core"]["mean_contribution_points"] == pytest.approx(16.25)
    assert s["reconstruction"]["n_compared"] == 2
    assert s["reconstruction"]["n_mismatch"] == 0
    # leave-one-out disponibile per tutti i campi
    assert s["leave_one_out"]["persistence"]["n"] == 2
    # Fase 2: hook presente 0.0 (misurato) vs missing
    assert s["components_v2"]["hook"]["present"] == 1
    assert s["components_v2"]["hook"]["zero_measured"] == 1
    assert s["components_v2"]["hook"]["missing"] == 1
    assert s["components_v2"]["lightning"]["present"] == 0
    # detail: peso env 0.08 osservato e correzione a 0.00 misurata
    det = s["soi_v2_detail_observed"]
    assert det["records_with_detail"] == 1
    assert det["records_with_env_weight_gt0"] == 1
    eff = s["env_weight_correction_effect"]
    # solo i record con soi_v2_detail entrano nel confronto
    assert eff["records_compared"] == 1
    assert eff["records_changed"] == 1
    assert eff["records_with_env_present"] == 1
    # MESH: un null con motivo, un valore
    m = s["mesh_in_structures"]
    assert m["values_present"] == 1 and m["values_null"] == 1
    assert m["null_reasons"] == {"thermal_levels_missing": 1}
    assert m["value_stats"]["max"] == 12.5
    assert m["vil_density_present"] == 1


def test_summarize_labels_synthetic(tmp_path):
    rows = [
        {"ts_utc": "2015-01-01T08:50:00Z", "type": "hail", "qc": "C",
         "station": "LICD", "lat": 35.5, "lon": 12.6},
        {"ts_utc": "2026-07-01T13:20:00Z", "type": "hail", "qc": "B",
         "station": "LIMF", "lat": 45.2, "lon": 7.6},
        {"ts_utc": "2026-11-01T08:55:00Z", "type": "thunderstorm", "qc": "B",
         "station": "LIPY", "lat": 43.6, "lon": 13.3},
        {"ts_utc": "2026-11-01T09:00:00Z", "type": "severe_wind", "qc": "B",
         "station": "LIVC", "lat": 44.2, "lon": 10.7},
    ]
    p = tmp_path / "labels.jsonl"
    _write_jsonl(p, rows)
    s = audit.summarize_labels(str(p))
    assert s["rows"] == 4 and s["rows_bad"] == 0
    assert s["truth_total"] == 3
    assert s["truth_hail"] == 1
    assert s["truth_hail_last_ts"] == "2026-07-01T13:20:00Z"
    assert s["truth_by_type"]["thunderstorm"] == 1
    assert s["period"][1] == "2026-11-01T09:00:00Z"


def test_match_mesh_labels_blocked_without_hail():
    preds = [
        (audit.parse_ts_ms("2026-11-01T08:50:00Z"), 43.6167, 13.3603, 78, 25.0),
        (audit.parse_ts_ms("2026-11-01T10:00:00Z"), 45.0, 9.0, 70, 2.0),
        (audit.parse_ts_ms("2026-11-01T12:00:00Z"), 45.0, 9.0, 72, None),
    ]
    labels = [
        {"type": "thunderstorm", "ts_ms": audit.parse_ts_ms("2026-11-01T08:55:00Z"),
         "lat": 43.6, "lon": 13.3, "station": "LIPY", "qc": "B"},
        {"type": "hail", "ts_ms": audit.parse_ts_ms("2026-07-01T13:20:00Z"),
         "lat": 45.2, "lon": 7.6, "station": "LIMF", "qc": "B"},
    ]
    m = audit.match_mesh_labels(preds, labels, radius_km=10, window_min=60)
    assert m["labels_in_prediction_window"] == 1
    assert m["hail_labels_in_window"] == 0
    assert m["status"] == audit.BLOCKED
    assert m["reason"] == "no_hail_labels_in_prediction_window"
    assert m["hail_matches"] is None
    d = m["descriptive_cooccurrence_only"]
    assert d["matched_labels_any_prediction"] == 1
    assert d["matched_labels_by_type"] == {"thunderstorm": 1}
    assert d["matched_labels_any_prediction_mesh_ge_threshold"] == 1
    assert d["prediction_rows_mesh_ge_threshold"] == 1
    assert d["prediction_rows_mesh_ge_threshold_with_label"] == 1


def test_match_mesh_labels_hail_present_is_not_validation():
    preds = [(audit.parse_ts_ms("2026-07-01T13:20:00Z"), 45.2025, 7.6494, 80, 30.0)]
    labels = [{"type": "hail", "ts_ms": audit.parse_ts_ms("2026-07-01T13:20:00Z"),
               "lat": 45.2025, "lon": 7.6494, "station": "LIMF", "qc": "B"}]
    m = audit.match_mesh_labels(preds, labels, radius_km=10, window_min=60)
    assert m["hail_labels_in_window"] == 1
    assert m["hail_matches"] == 1
    assert m["hail_matches_mesh_ge_threshold"] == 1
    # niente negativi campionati -> non e' una validazione
    assert m["status"] == audit.UNAVAILABLE
    assert m["reason"] == "no_negative_sampling_and_no_contingency"


def test_declared_blocks_live_check_config_aligned():
    d = audit.declared_blocks()
    lc = d["live_check"]
    assert lc["soi_v1_weights_match"] is True
    assert lc["soi_v2_default_weights_match"] is True
    assert lc["config_matches_default"] is True
    assert lc["mesh_coeff"] == 2.54
    assert lc["mesh_dh_m"] == 1000.0
    assert lc["mesh_min_levels"] == 4
    assert d["soi_v2"]["declared_sum"] == pytest.approx(0.92)
    assert d["mesh"]["threshold_in_code"] is False
    assert d["mesh"]["sri_in_mesh"] is False


def test_cli_deterministic(tmp_path):
    pred = [
        {"ts": "2026-11-01T10:00:00Z", "soi": 70, "mesh": 20.0, "vil_density": 2.0,
         "ot": False, "environment": {"cape_jkg": {"value": 100.0}},
         "lat": 45.0, "lon": 9.0, "version": "0.3.0"},
        {"ts": "2026-11-01T10:10:00Z", "soi": 75, "mesh": None, "vil_density": None,
         "ot": None, "environment": None, "lat": 45.1, "lon": 9.1,
         "version": "0.3.0"},
    ]
    labels = [
        {"ts_utc": "2026-11-01T10:05:00Z", "type": "thunderstorm", "qc": "B",
         "station": "LIPY", "lat": 45.0, "lon": 9.0},
        {"ts_utc": "2026-07-01T13:20:00Z", "type": "hail", "qc": "B",
         "station": "LIMF", "lat": 45.2, "lon": 7.6},
    ]
    pp = tmp_path / "pred.jsonl"
    lp = tmp_path / "labels.jsonl"
    _write_jsonl(pp, pred)
    _write_jsonl(lp, labels)
    out1 = tmp_path / "out1.json"
    out2 = tmp_path / "out2.json"
    for out in (out1, out2):
        rc = audit.main(["--predictions", str(pp), "--labels", str(lp),
                         "--out", str(out)])
        assert rc == 0
    b1 = out1.read_bytes()
    b2 = out2.read_bytes()
    assert b1 == b2
    assert b"\r" not in b1
    doc = json.loads(b1.decode("utf-8"))
    assert doc["schema"] == audit.SCHEMA
    assert doc["inputs"]["predictions_registry"]["rows"] == 2
    assert doc["inputs"]["labels_branch"]["truth_hail"] == 1
    assert doc["mesh_matching"]["hail_labels_in_window"] == 0
    assert doc["mesh_matching"]["status"] == audit.BLOCKED
    assert doc["status_14"]["mesh_validation_italy"] == audit.BLOCKED
    assert doc["status_14"]["soi_calibration_weights"] == audit.BLOCKED
    assert doc["power"]["n_required"] == 60
    # nessun valore NaN/Infinity serializzato (la parola "NaN" compare solo
    # nel testo della formula dichiarata, non come token JSON)
    assert b": NaN" not in b1 and b": Infinity" not in b1
    json.loads(b1.decode("utf-8"),
               parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
