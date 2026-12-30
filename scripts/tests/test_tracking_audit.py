#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'audit del tracking temporalesco (intervento 8, sezione 8).

Copre, senza rete:
- estrazione AST delle costanti reali di config.py/tracking.py/forecast.py/
  kinematics.py/history.py/nwp_motion.py (gate 110 e 200 km/h, re-ID, coasting,
  cono, ensemble 200 -> 24);
- inventario delle funzioni del motore e assenza delle 5 classi di qualita'
  come campo del motore fuori dal modulo dedicato (0 termini OTTIMA/BUONA/
  INCERTA/INSTABILE/INTERROTTA in engine; presenti solo in tracking_quality.py,
  G5 1.3.2.29);
- sonda comportamentale della funzione reale history._apply_uids (35 km a
  5 min = 420 km/h, nessuna relazione split/merge, area/intensita' ignorate);
- campioni reali congelati: fixture replay 1446 (49 celle + 15 storm object),
  campione fase17 (45 storm track, pre-1.9) con conteggi di lineage, segmenti
  >110 km/h, riferimenti orfani e proposta di qualita';
- registri sintetici per severe_predictions (formati ID, collisioni);
- audit statico HTML (cosa e' mostrato per cella, gate del cono, testi);
- sintesi validate archiviate (Fase 1.9 gate 200, extended, mixture, phase17);
- stato §14 con i soli stati ammessi e determinismo del JSON;
- CLI che scrive un JSON valido (LF, nessun BOM).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent  # radice del repo
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from quality import tracking_audit as ta  # noqa: E402

ALLOWED_STATES = {
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
}


@pytest.fixture(scope="module")
def audit():
    return ta.build_audit(ROOT)


# --------------------------------------------------------------------------- #
# Schema e fonti
# --------------------------------------------------------------------------- #
def test_schema_and_generated_from(audit):
    assert audit["schema"] == "meteorisk.tracking_audit/1"
    gf = audit["generated_from"]
    vt = (ROOT / "VERSION").read_text(encoding="utf-8", errors="replace")
    version = None
    build = None
    for line in vt.splitlines():
        if line.startswith("VERSION=") and line.count(".") == 3 and version is None:
            version = line.split("=", 1)[1].strip()
        if line.startswith("BUILD=") and build is None:
            build = int(line.split("=", 1)[1].strip())
    assert gf["app_version"] == version
    assert gf["build"] == build
    assert gf["app_file"] and (ROOT / gf["app_file"]).exists()
    for rel in (
        "VERSION", "scripts/radar_engine/config.py",
        "scripts/radar_engine/tracking.py", "scripts/radar_engine/forecast.py",
        "data/radar/latest.json", "data/state/severe_predictions.jsonl",
        "scripts/tests/fixtures/real_1446_tracks.json",
    ):
        meta = gf["inputs"][rel]
        assert meta["bytes"] > 0 and len(meta["sha256"]) == 64
    assert gf["live_snapshot_at"]


# --------------------------------------------------------------------------- #
# Costanti di progetto (dal sorgente reale)
# --------------------------------------------------------------------------- #
def test_design_constants(audit):
    d = audit["design"]
    ct = d["config_tracking"]
    st = d["config_storm_tracking"]
    assert ct["max_storm_speed_kmh"] == 110.0
    assert st["max_storm_speed_kmh"] == 110.0
    assert d["config_storm_motion"]["max_validated_velocity_kmh"] == 200.0
    assert d["forecast_constants"]["SPEED_RANGE_KMH"] == [1.0, 110.0]
    assert d["config_detect"]["dbz_threshold"] == 20.0
    assert d["config_detect"]["min_area_km2"] == 30.0
    assert ct["cost_formula"] == "improved"
    assert (ct["w_distance"], ct["w_area"], ct["w_intensity"], ct["w_overlap"]) == (1.0, 6.0, 0.25, 8.0)
    assert (st["w_distance"], st["w_iou"], st["w_area"], st["w_intensity"], st["w_cells"]) == (1.0, 6.0, 2.0, 0.5, 1.0)
    assert ct["max_assignment_cost"] == 400.0 and st["max_assignment_cost"] == 400.0
    assert ct["full_confidence_frames"] == 5 and st["full_confidence_frames"] == 5
    assert ct["min_hits_publish"] == 2 and st["min_hits_publish"] == 2
    assert (ct["overlap_kept_min_area_ratio"], ct["overlap_kept_max_area_ratio"]) == (0.5, 2.0)
    assert (st["overlap_kept_min_area_ratio"], st["overlap_kept_max_area_ratio"]) == (0.5, 2.0)
    assert d["config_storm_aggregation"]["method"] == "dilation_overlap"
    assert (d["config_storm_aggregation"]["merge_gap_km"], d["config_storm_aggregation"]["dilate_km"]) == (5.0, 8.0)
    amb = d["config_storm_ambiguity"]
    assert (amb["density_radius_km"], amb["density_medium"], amb["density_high"]) == (25.0, 5, 10)
    assert (amb["cost_sep_high"], amb["cost_sep_medium"]) == (0.12, 0.30)
    co = d["config_coasting"]
    assert co["max_coast_frames"] == 1 and co["policy"] == "gap_only"
    assert co["allow_on_valid_frame"] is False
    assert co["min_coverage_fraction"] == 0.05 and co["max_data_latency_min"] == 30.0
    tk = d["tracking_constants"]
    assert tk["_LINEAGE_IOU"] == 0.2
    assert (tk["_REID_RADIUS_KM"], tk["_REID_WINDOW_MIN"]) == (20.0, 15.0)
    assert (tk["_REID_MAX_AREA_RATIO"], tk["_REID_MAX_DBZ_JUMP"]) == (8.0, 15.0)
    assert tk["EVENT_REID_CONTINUATION"] == "lineage_continuation_in_run"
    assert tk["_MOTION_MAX_RESID_KM"] == 6.0
    fc = d["forecast_constants"]
    assert fc["HORIZON_MIN"] == 120 and fc["STEP_MIN"] == 30
    assert fc["OFFSETS_MIN"] == [30, 60, 90, 120]
    assert fc["_CONE_MIN_KM"] == 6.0 and fc["_CONE_DEFAULT_KM"] == 15.0
    assert fc["_CONE_GROWTH_KM_MIN"] == 1.0 and fc["_CONE_CROSS_RATIO"] == 0.6
    assert fc["_FIT_MIN_POINTS"] == 4 and fc["_BASIS_MAX"] == 8
    nw = d["nwp_motion_constants"]
    assert nw["N_MEMBERS"] == 200 and nw["MEMBERS_PUBLISHED"] == 24
    assert nw["ENSEMBLE_OFFSETS_MIN"] == [30, 60, 90, 120]
    assert sorted(nw["HYPOTHESIS_ORDER"]) == [
        "bunkers_rm", "nwp_500", "nwp_700", "nwp_mean_0_6", "observed"]
    assert d["history_constants"]["WINDOW_SLOTS"] == 25
    assert d["history_constants"]["SLOT_STEP_S"] == 300
    assert d["output_constants"]["TRACKING_EVENTS_SCHEMA"] == "meteorisk.tracking_events/1"


def test_code_inventory(audit):
    code = audit["code"]
    assert all(code["functions"].values()), [k for k, v in code["functions"].items() if not v]
    assert all(code["methods"].values()), [k for k, v in code["methods"].items() if not v]
    assert all(code["snippets"].values()), [k for k, v in code["snippets"].items() if not v]
    assert code["quality_class_terms_absent_in_engine"] is True
    assert all(v == 0 for v in code["quality_class_terms_in_engine"].values())
    # 1.3.2.29 G5: le 5 classi di qualita' sono ammesse SOLO in tracking_quality.py
    assert code["quality_class_terms_allowed_module"] == "tracking_quality.py"
    assert all(v > 0 for v in code["quality_class_terms_in_allowed_module"].values())


# --------------------------------------------------------------------------- #
# Sonda history._apply_uids
# --------------------------------------------------------------------------- #
def test_uid_cross_run_probe(audit):
    probe = audit["uid_cross_run_probe"]
    rows = {r["dt_min"]: r for r in probe["thresholds_by_dt"]}
    assert rows[5]["max_distance_km"] == 35.0
    assert rows[5]["max_implied_speed_kmh"] == 420.0
    assert rows[10]["max_distance_km"] == 50.0
    assert rows[10]["max_implied_speed_kmh"] == 300.0
    assert rows[30]["max_distance_km"] == 110.0
    assert rows[30]["max_implied_speed_kmh"] == 220.0
    assert rows[60]["max_distance_km"] == 120.0
    assert rows[60]["max_implied_speed_kmh"] == 120.0
    sp = probe["split_probe"]
    assert sp["one_keeps_parent_uid"] is True and sp["second_gets_new_uid"] is True
    assert sp["relation_fields_recorded"] is False
    mg = probe["merge_probe"]
    assert mg["survivor_is_nearest_uid"] is True and mg["other_prev_uid_dropped"] is True
    assert mg["relation_fields_recorded"] is False
    assert probe["area_intensity_probe"]["uid_kept_with_area_ratio_1000x_and_dbz_delta_45"] is True
    assert probe["track_type_probe"]["same_position_other_track_type_gets_new_uid"] is True


# --------------------------------------------------------------------------- #
# Campioni reali congelati
# --------------------------------------------------------------------------- #
def test_fixture_real_1446_cell(audit):
    s = audit["samples"]["fixture_real_1446_cell"]
    assert s["n_tracks"] == 49
    assert s["counts"]["lineage"] == {"continuation": 45, "merge": 2, "split": 2}
    assert s["counts"]["status"] == {"active": 28, "dead": 21}
    assert s["counts"]["motion_quality"] == {"reliable": 25, "unreliable": 24}
    assert s["counts"]["tracking_confidence"] == {"full": 22, "low": 27}
    assert s["counts"]["motion_confidence"] == {"null": 49}
    assert s["events"]["lineage_merge"] == 5 and s["events"]["lineage_split"] == 3
    lr = s["lineage_relations"]
    assert (lr["parent_refs"], lr["child_refs"]) == (4, 7)
    assert lr["missing_child_refs"] == 3
    assert lr["missing_child_ref_examples"] == [[3, 45], [41, 63], [52, 74]]
    assert lr["missing_parent_refs"] == 0 and lr["asymmetric_refs"] == 0
    seg = s["motion_segments"]
    assert seg["jumps_gt_110_kmh"] == 0 and seg["centroid_jump_segments"] == 0
    assert seg["max_segment_speed_kmh"] == 106.8
    assert seg["coasted_points"] == 6
    assert s["duration_min"]["n"] == 49 and s["duration_min"]["p50"] == 15.0
    assert s["duration_min"]["p90"] == 30.0
    assert s["velocity_kmh"]["n"] == 25 and s["velocity_kmh"]["max"] == 75.7
    q = s["quality_proposal"]["distribution"]
    assert q == {"OTTIMA": 0, "BUONA": 22, "INCERTA": 22, "INSTABILE": 0, "INTERROTTA": 5}
    assert sum(q.values()) == 49


def test_fixture_real_1446_storm(audit):
    s = audit["samples"]["fixture_real_1446_storm"]
    assert s["n_tracks"] == 15
    assert s["counts"]["lineage"] == {"continuation": 14, "merge": 1}
    assert s["counts"]["motion_quality"] == {"reliable": 15}
    assert s["counts"]["motion_confidence"] == {"high": 15}
    assert s["counts"]["tracking_ambiguity"] == {"low": 15}
    assert s["counts"]["tracking_confidence"] == {"full": 10, "low": 5}
    assert s["counts"]["motion_status"] == {"valid": 15}
    lr = s["lineage_relations"]
    assert (lr["parent_refs"], lr["child_refs"]) == (1, 2)
    assert lr["missing_parent_refs"] == 1 and lr["missing_parent_ref_examples"] == [[26, 21]]
    assert lr["missing_child_refs"] == 2
    assert s["motion_segments"]["jumps_gt_110_kmh"] == 0
    assert s["duration_min"]["p50"] == 25.0
    q = s["quality_proposal"]["distribution"]
    assert q == {"OTTIMA": 8, "BUONA": 2, "INCERTA": 4, "INSTABILE": 0, "INTERROTTA": 1}
    assert sum(q.values()) == 15


def test_phase17_sample_storm(audit):
    s = audit["samples"]["validation_phase17_sample_storm"]
    assert s["n_tracks"] == 45
    assert s["counts"]["motion_confidence"] == {"high": 12, "low": 1, "medium": 32}
    assert s["counts"]["tracking_ambiguity"] == {"high": 30, "medium": 15}
    assert s["counts"]["motion_quality"] == {"null": 45}   # payload pre-1.9
    assert s["motion_segments"]["jumps_gt_110_kmh"] == 119
    assert s["motion_segments"]["max_segment_speed_kmh"] == 10222.9
    q = s["quality_proposal"]["distribution"]
    assert q == {"OTTIMA": 0, "BUONA": 0, "INCERTA": 10, "INSTABILE": 35, "INTERROTTA": 0}
    assert sum(q.values()) == 45


def test_live_samples_present(audit):
    # I file live cambiano a ogni run: si verificano struttura e coerenza,
    # non conteggi fissi.
    for key in ("live_cell_tracks", "live_storm_tracks"):
        s = audit["samples"][key]
        assert s["n_tracks"] == audit["live"]["tracks_count" if key == "live_cell_tracks" else "storm_tracks_count"]
        q = s["quality_proposal"]["distribution"]
        assert set(q.keys()) == set(ta.QUALITY_CLASSES)
        assert sum(q.values()) == s["n_tracks"]
    assert audit["live"]["structures_rotation_measurable"] is False
    assert audit["live"]["structures_rotation_null_reason"] == "no_radial_velocity_in_dpc_2d_mosaic"


# --------------------------------------------------------------------------- #
# Proposta di qualità: regole su track sintetiche
# --------------------------------------------------------------------------- #
def _pt(i, ts, lon, **kw):
    p = {"frame_index": i, "timestamp_ms": ts, "lonlat": [lon, 41.0],
         "observed": True, "max_dbz": 40.0, "area_km2": 100.0}
    p.update(kw)
    return p


def _track_cell(**kw):
    base = {
        "track_id": 1, "status": "active", "tracking_confidence": "full",
        "motion_quality": "reliable", "motion_confidence": None,
        "tracking_ambiguity": None, "death_kind": None,
        "points": [_pt(i, 1000000 + i * 300000, 12.0 + i * 0.02) for i in range(5)],
    }
    base.update(kw)
    return base


def _track_storm(**kw):
    base = _track_cell(motion_confidence="high", tracking_ambiguity="low",
                       motion_status="valid")
    base.update(kw)
    return base


def test_quality_proposal_rules():
    # OTTIMA: storm object con tutti i campi positivi e >=5 osservazioni
    assert ta.quality_proposal(_track_storm(), "storm_object")[0] == "OTTIMA"
    # Il layer cella non ha motion_confidence/ambiguity/status -> al massimo BUONA
    assert ta.quality_proposal(_track_cell(), "cell")[0] == "BUONA"
    # INCERTA: confidenza low o moto unreliable o motion_confidence low
    assert ta.quality_proposal(_track_cell(tracking_confidence="low"), "cell")[0] == "INCERTA"
    assert ta.quality_proposal(_track_cell(motion_quality="unreliable"), "cell")[0] == "INCERTA"
    assert ta.quality_proposal(_track_storm(motion_confidence="low"), "storm_object")[0] == "INCERTA"
    assert ta.quality_proposal(_track_storm(tracking_ambiguity="medium"), "storm_object")[0] == "INCERTA"
    # INSTABILE: salto > 110 km/h, centroid_jump, coherent false, ambiguity high
    pts_jump = [_pt(0, 1000000, 12.0), _pt(1, 1300000, 12.6),
                _pt(2, 1600000, 12.62), _pt(3, 1900000, 12.64), _pt(4, 2200000, 12.66)]
    assert ta.quality_proposal(_track_cell(points=pts_jump), "cell")[0] == "INSTABILE"
    pts_cj = _track_cell()["points"]
    pts_cj[2]["centroid_jump"] = True
    assert ta.quality_proposal(_track_cell(points=pts_cj), "cell")[0] == "INSTABILE"
    assert ta.quality_proposal(_track_storm(track_coherent=False), "storm_object")[0] == "INSTABILE"
    assert ta.quality_proposal(_track_storm(tracking_ambiguity="high"), "storm_object")[0] == "INSTABILE"
    assert ta.quality_proposal(_track_storm(motion_status="rejected"), "storm_object")[0] == "INSTABILE"
    # INTERROTTA: morta per lost / ultimo punto coasted (ha precedenza su INCERTA)
    assert ta.quality_proposal(
        _track_storm(status="dead", death_kind="lost", tracking_confidence="low"),
        "storm_object")[0] == "INTERROTTA"
    pts_c = _track_cell()["points"]
    pts_c[-1]["position_source"] = "coasted"
    pts_c[-1]["observed"] = False
    assert ta.quality_proposal(_track_cell(points=pts_c), "cell")[0] == "INTERROTTA"
    # dissipata non e' interrotta
    assert ta.quality_proposal(
        _track_cell(status="dead", death_kind="dissipated"), "cell")[0] == "BUONA"


def test_quality_rules_documented(audit):
    qp = audit["quality_proposal"]
    assert qp["classes"] == list(ta.QUALITY_CLASSES)
    assert qp["rules"]["precedence"] == ["INSTABILE", "INTERROTTA", "INCERTA", "BUONA", "OTTIMA"]
    for name, dist in qp["distribution_by_sample"].items():
        assert set(dist.keys()) == set(ta.QUALITY_CLASSES)
        assert sum(dist.values()) == audit["samples"][name]["n_tracks"]


# --------------------------------------------------------------------------- #
# severe_predictions
# --------------------------------------------------------------------------- #
def test_severe_predictions_synthetic(tmp_path):
    p = tmp_path / "sp.jsonl"
    rows = [
        {"ts": "2026-01-01T10:00:00Z", "cell_id": "CS-2026-01-01T09-sto001", "lat": 45.0, "lon": 9.0, "soi": 70, "mesh": 0.0, "ot": False, "environment": {"a": 1}, "version": "x"},
        {"ts": "2026-01-01T10:10:00Z", "cell_id": "CS-2026-01-01T09-sto001", "lat": 46.5, "lon": 9.0, "soi": 75, "mesh": 20.0, "ot": True, "environment": None, "version": "x"},
        {"ts": "2026-01-01T10:20:00Z", "cell_id": "CS-2026-01-01T09-sto002", "lat": 45.0, "lon": 9.0, "soi": 65, "mesh": 0.0, "ot": None, "environment": {}, "version": "x"},
        {"ts": "2026-01-01T10:00:00Z", "cell_id": "2026-01-01T09:55:00Z-001", "lat": 45.0, "lon": 9.0, "soi": 66, "mesh": None, "ot": False, "environment": None, "version": "y"},
        {"ts": "2026-01-01T10:00:00Z", "cell_id": "2026-01-01T09:55:00Z-002", "lat": 45.1, "lon": 9.1, "soi": 67, "mesh": 0.0, "ot": False, "environment": None, "version": "y"},
    ]
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
        fh.write("non-json\n")
    res = ta.audit_severe_predictions(p)
    assert res["available"] is True
    assert res["rows"] == 5 and res["bad_lines"] == 1
    assert res["unique_ids"] == 4
    assert res["repeated_ids"] == 1
    assert res["max_occurrences_per_id"] == 2
    assert res["duplicate_id_ts_pairs"] == 0
    assert res["timestamps_with_multiple_rows"] == 1  # solo 10:00 ha piu' di una riga
    fmt = res["id_formats"]
    assert fmt["cs_structure_ids_unique"] == 2 and fmt["cs_structure_ids_rows"] == 3
    assert fmt["legacy_timestamp_ids_unique"] == 2 and fmt["legacy_timestamp_ids_rows"] == 2
    assert fmt["other_ids_unique"] == 0
    col = res["cs_structural_collisions"]
    assert col["ids_with_consecutive_jump_gt_50km"] == 1
    assert col["jumps_gt_50km"] == 1
    assert res["metrics"]["soi"]["min"] == 65.0 and res["metrics"]["soi"]["max"] == 75.0
    assert res["metrics"]["mesh_positive_rows"] == 1
    assert res["metrics"]["ot_true_rows"] == 1
    assert res["metrics"]["environment_present_rows"] == 2
    assert res["metrics"]["tracking_identity_fields_present"] == []


def test_severe_predictions_real_structure(audit):
    sp = audit["severe_predictions"]
    assert sp["available"] is True
    assert sp["rows"] > 0 and sp["unique_ids"] <= sp["rows"]
    fmt = sp["id_formats"]
    assert fmt["cs_structure_ids_unique"] + fmt["legacy_timestamp_ids_unique"] + fmt["other_ids_unique"] == sp["unique_ids"]
    assert fmt["cs_structure_ids_rows"] + fmt["legacy_timestamp_ids_rows"] == sp["rows"]
    assert "cell_id" in sp["row_keys"] and "ts" in sp["row_keys"]
    assert sp["metrics"]["tracking_identity_fields_present"] == []
    assert sp["time_span"]["first_ts"] and sp["time_span"]["last_ts"]


# --------------------------------------------------------------------------- #
# Audit statico client
# --------------------------------------------------------------------------- #
def test_client_static_audit(audit):
    c = audit["client_static_audit"]
    assert c["available"] is True
    assert c["app_file"] == (ROOT / "VERSION").read_text(encoding="utf-8", errors="replace").split("APP_FILE=")[1].splitlines()[0].strip()
    assert all(c["functions_present"].values()), [k for k, v in c["functions_present"].items() if not v]
    fu = c["forecast_usability"]
    assert all(k for k in ("function_present", "requires_fit_used_true", "rejects_clamped",
                           "requires_track_coherent", "requires_motion_reliable",
                           "requires_direction_delta_le_45") if fu[k] is True)
    sr = c["structure_row_display"]
    assert sr["id_track_displayed"] and sr["position_displayed"]
    assert sr["direction_speed_displayed"] and sr["track_age_frames_route_displayed"]
    assert sr["last_observation_time_displayed"] is False
    assert sr["radar_intensity_value_displayed"] is False
    assert sr["lightning_activity_displayed"] is True
    # 1.3.2.29 G5: la riga struttura mostra la qualita' (sc-row-quality / scQualityText)
    assert sr["quality_per_track_displayed"] is True
    cp = c["cells_popup_display"]
    assert cp["id_displayed"] and cp["intensity_max_dbz_displayed"]
    assert cp["direction_speed_displayed"] and cp["last_observation_time_displayed"]
    assert cp["lightning_activity_displayed"] is False
    # 1.3.2.29 G5: il popup cella mostra la qualita' (scQualityText)
    assert cp["quality_per_track_displayed"] is True
    gq = c["global_quality"]
    assert gq["global_tracking_quality_line_present"] is True
    ct = c["cone_texts"]
    # 1.3.2.29 G5: dichiarazione esplicita "Estrapolazione cinematica ... non e' una previsione completa"
    # 1.3.2.37: il pannello Diagnostica scientifica (F TRACKING) aggiunge il disclaimer di
    # estrapolazione; resta richiesta almeno la dichiarazione esplicita (>= 1).
    assert ct["estrapolaz_occurrences"] >= 1
    assert ct["previsione_completa_occurrences"] == 2
    assert ct["non_e_una_previsione_occurrences"] == 2
    assert ct["non_e_una_previsione_in_cone_context"] is False
    assert ct["legend_proiezione_cinematica_del_track"] == 1
    assert ct["legend_24_traiettorie_simulate_non_calibrata"] is True
    ts = c["trajectory_separation"]
    assert ts["historical_trail_present"] and ts["current_motion_present"]
    assert ts["future_projection_present"] and ts["uncertainty_ensemble_present"]
    assert ts["explicit_extrapolation_disclaimer_present"] is True
    pc = c["per_cell_fields_8_5"]
    assert pc["tracking_quality"] is True
    for k in ("track_id", "position", "direction", "speed", "track_age",
              "last_observation", "radar_intensity", "lightning_activity"):
        assert pc[k] is True


# --------------------------------------------------------------------------- #
# Validazione archiviata
# --------------------------------------------------------------------------- #
def test_validation_archives(audit):
    va = audit["validation_archived"]
    ms = va["motion_summary"]
    assert ms["recommended_gate_kmh"] == 200
    ag = ms["after_gate_200"]
    assert ag["gate_kmh"] == 200 and ag["n_cases"] == 21 and ag["n_long_tracks"] == 542
    assert ag["valid_velocity_fraction"] == 0.8376
    assert ag["rejected_velocity_fraction"] == 0.1624
    assert ag["status"] == {"ambiguous_geometry": 81, "rejected": 88, "valid": 373}
    assert ag["segment_statistics"] == {"total": 5315, "rejected": 885,
                                        "rejected_fraction": 0.1665, "ambiguous": 223}
    assert ag["validated_velocity_kmh"]["max"] == 189.5
    assert ms["before_gate"]["validated_velocity_kmh"]["max"] == 12265.9
    ext = va["extended_summary"]["aggregate"]
    assert ext["n_cases"] == 25 and ext["n_convective"] == 21 and ext["n_quiet"] == 4
    assert ext["continuity"] == 0.585 and ext["birth_rate"] == 0.116
    assert ext["motion_confidence_high_frac"] == 0.277
    ext_full = va["extended_summary"]
    assert ext_full["coverage"]["n_cases_total"] == 25
    assert ext_full["coverage"]["n_frames_total"] == 434
    assert ext_full["failure_modes_counts"]["MOTION_INSTABILITY"] == 20
    assert ext_full["failure_modes_counts"]["EDGE_OF_WINDOW"] == 15
    quiet = {q["case"]: q for q in ext_full["quiet_cases"]}
    assert sorted(quiet) == ["QUIET20260722", "QUIET20260823", "QUIET20260904", "QUIET20260906"]
    assert quiet["QUIET20260823"]["total_cells"] == 0
    assert quiet["QUIET20260906"]["total_cells"] == 4 and quiet["QUIET20260906"]["total_tracks"] == 2
    assert all(q["false_high_org"] == 0 for q in quiet.values())
    mix = va["motion_mixture_bench"]
    assert mix["target_min"] == 60.0
    assert mix["cases_60min"] == 165 and mix["fair_subset_cases"] == 82
    assert mix["mixture"]["rms_km"] == 38.878
    assert mix["best_single"] == ["nwp_mean_0_6", 39.773]
    p17 = va["phase17_validation"]
    assert sorted(p17.keys()) == ["QUIET20260823", "SIT20260711", "SIT20260908"]
    assert p17["SIT20260711"]["frames"] == 13
    assert p17["SIT20260711"]["cell_metrics"]["tracks"] == 65
    assert p17["SIT20260711"]["object_metrics"]["tracks"] == 39


# --------------------------------------------------------------------------- #
# Gap, stato §14, determinismo, CLI
# --------------------------------------------------------------------------- #
def test_gaps_and_status(audit):
    ids = [g["id"] for g in audit["gaps"]]
    assert ids == ["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8"]
    for g in audit["gaps"]:
        assert g["titolo"] and g["evidenza"] and g["proposta"]
    rows = audit["validation_status_14"]
    assert len(rows) == 14
    states = {r["stato"] for r in rows}
    assert states <= ALLOWED_STATES
    assert "NON IMPLEMENTATO" in states
    assert "BLOCCATO DA DATI MANCANTI" in states
    assert "PARZIALMENTE IMPLEMENTATO" in states
    assert "COMPLETATO E VERIFICATO" in states
    assert audit["limitations"]


def test_determinism(audit):
    a2 = ta.build_audit(ROOT)
    s1 = json.dumps(audit, ensure_ascii=False, sort_keys=True)
    s2 = json.dumps(a2, ensure_ascii=False, sort_keys=True)
    assert s1 == s2


def test_committed_audit_json():
    p = ROOT / "docs" / "TRACKING_AUDIT.json"
    assert p.exists()
    raw = p.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    data = json.loads(raw.decode("utf-8"))
    assert data["schema"] == "meteorisk.tracking_audit/1"
    assert data["generated_from"]["app_version"]
    assert data["generated_from"]["inputs"]["VERSION"]["sha256"]
    assert len(data["gaps"]) == 8
    assert {r["stato"] for r in data["validation_status_14"]} <= ALLOWED_STATES


def test_cli_writes_json(tmp_path):
    out = tmp_path / "TRACKING_AUDIT.json"
    rc = ta.main(["--root", str(ROOT), "--out", str(out)])
    assert rc == 0
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    data = json.loads(raw.decode("utf-8"))
    assert data["schema"] == "meteorisk.tracking_audit/1"
    assert data["samples"]["fixture_real_1446_cell"]["n_tracks"] == 49
