#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'audit dell'incertezza (intervento 9, sezione 9 del disciplinare).

Copre, senza rete:
- schema, generati_from (VERSION/HTML/inputs con sha256) e determinismo;
- costanti reali da AST (nowcast_ensemble.py, config.py, nwp_motion.py,
  forecast.py) e inventario funzioni;
- payload nowcast ensemble (20 membri, 5 soglie, 18 lead, 90 WebP, legenda 101,
  rumore attivo, limiti "frequenza, NON calibrata in produzione", quantili);
- reliability_by_lead (backtest 24 casi/12 giorni, 6 orizzonti, 3 lead con
  reliability, low_reliability_over_min 90), verifica operativa (3 lead x 3
  soglie, +90 null), blocco verification (9 celle) e bias_by_lead;
- dataset puntuale (306 punti, 2 modelli, 72 ore, 52 parametri, celle nulle,
  precipitation_probability) e accordo weathercode da MODEL_COMPARISON;
- payload: null_reason, blocchi di incertezza di nowcast.json, domain_mask,
  griglia pubblicata;
- client HTML: etichette (frequenza ensemble, non probabilita' calibrata,
  incertezza del moto), 5 soglie, default intensita', pannello verifica,
  copertura, affidabilita' dato assente (0 occorrenze);
- ensemble puntuale: 7 modelli, 18 variabili (14+4), whitelist, statistiche
  min/max/p25/p75 (no mediana/p10/p90/spread), barre solo snowfall, 0 "calibrat",
  nessun payload ensemble nel repo;
- colori: distanze RGB prob vs intensita'/rischio, palette affidabilita'
  distinta e senza verde;
- tracking cone (200 -> 24, probability_calibrated=false);
- tipi A-G, gap U1-U10, stato §14 (soli stati ammessi), limiti;
- documenti UNCERTAINTY_FRAMEWORK.md / UNCERTAINTY_VISUALIZATION.md presenti;
- JSON committato e CLI.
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

from quality import uncertainty_audit as ua  # noqa: E402

ALLOWED_STATES = {
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
}

TYPE_NAMES = {
    "A": "Incertezza osservativa",
    "B": "Incertezza del modello",
    "C": "Incertezza temporale",
    "D": "Incertezza spaziale",
    "E": "Incertezza algoritmica",
    "F": "Incertezza dovuta alla copertura",
    "G": "Incertezza di classificazione",
}


@pytest.fixture(scope="module")
def audit():
    return ua.build_audit(ROOT)


# --------------------------------------------------------------------------- #
# Schema, fonti, determinismo
# --------------------------------------------------------------------------- #
def test_schema_and_generated_from(audit):
    assert audit["schema"] == "meteorisk.uncertainty_audit/1"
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
        "VERSION", "scripts/radar_engine/nowcast_ensemble.py",
        "scripts/radar_engine/nwp_motion.py", "scripts/radar_engine/forecast.py",
        "data/radar/nowcast.json", "data/radar/nowcast_reliability_live.json",
        "data/latest/meteorisk-points.json",
        "docs/DATA_RELIABILITY_STATUS.json",
    ):
        meta = gf["inputs"][rel]
        assert meta["bytes"] > 0 and len(meta["sha256"]) == 64
    assert gf["nowcast_generated_at"] and gf["nowcast_source_slot"]
    assert gf["points_generated_at"] and gf["reliability_live_generated_at"]
    assert len(gf["inputs"]) >= 20


# --------------------------------------------------------------------------- #
# Costanti di progetto (AST)
# --------------------------------------------------------------------------- #
def test_design_constants(audit):
    d = audit["design"]
    ce = d["config_ensemble"]
    assert ce["enabled"] is True
    assert ce["members"] == 20
    assert ce["thresholds_mmh"] == [0.5, 2.0, 5.0, 10.0, 20.0]
    assert ce["motion_inflation"] == 1.5
    assert ce["deformation_fraction"] == 0.0
    assert ce["noise_method"] == "nonparametric"
    assert ce["tail_dispersion"] == 0.0
    assert ce["occurrence_scale"] == 2.0
    ec = d["ensemble_constants"]
    assert ec["SCHEMA"] == "meteorisk.nowcast_ensemble/1"
    assert ec["METHOD"] == "motion_perturbation+nonparametric_band_noise"
    assert ec["MEMBERS"] == 20
    assert ec["MOTION_PARALLEL_MS"] == 10.88
    assert ec["MOTION_PERPENDICULAR_MS"] == 5.76
    assert ec["THRESHOLDS_MMH"] == [0.5, 2.0, 5.0, 10.0, 20.0]
    assert ec["QUANTILES"] == [10, 50, 90]
    assert ec["PROB_DECIMALS"] == 2
    assert ec["MOTION_BLOCK_KM"] == 100.0
    assert ec["MAX_PERTURBATION_MS"] == 60.0
    assert ec["PROB_IMAGE_SMOOTH_PX"] == 1.5
    # 1.3.2.34 (G7/P2): palette incertezza dedicata a 5 stop (blu-slate, mai verde)
    assert len(ec["PROB_PALETTE"]) == 5
    assert all(not (c[1][1] > c[1][0] and c[1][1] > c[1][2]) for c in ec["PROB_PALETTE"])
    nw = d["nwp_motion_constants"]
    assert nw["N_MEMBERS"] == 200
    assert nw["MEMBERS_PUBLISHED"] == 24
    assert nw["ENSEMBLE_OFFSETS_MIN"] == [30, 60, 90, 120]
    assert len(nw["HYPOTHESIS_ORDER"]) == 5
    assert nw["ENSEMBLE_METHOD"] == "mixture_hypotheses_members24"
    fc = d["forecast_constants"]
    assert fc["HORIZON_MIN"] == 120
    assert fc["_CONE_MIN_KM"] == 6.0
    assert fc["_CONE_DEFAULT_KM"] == 15.0
    assert fc["_CONE_GROWTH_KM_MIN"] == 1.0
    assert fc["_CONE_CROSS_RATIO"] == 0.6
    assert len(fc["_CONE_BAND_LEVELS"]) == 3
    assert fc["_PROBABILITY_NULL_REASON"] == \
        "bands_from_historical_tracker_radial_errors_not_observations"
    assert d["reliability_live_constants"]["PRIMARY_VARIANT"] == "no_orog"
    assert d["nowcast_verify_constants"]["SERIES_RETENTION_DAYS"] == 7


def test_ensemble_code_inventory(audit):
    code = audit["nowcast_ensemble"]["code"]
    assert code["functions_count"] == len(code["functions"]) == 28
    for fn in ("run", "run_leads", "member_offsets", "motion_instability",
               "cascade_noise", "block_motion_error", "probability_rgba",
               "legend_payload", "_stats_for_lead", "disabled_payload"):
        assert fn in code["functions"]


# --------------------------------------------------------------------------- #
# Ensemble nowcast (payload live: contratto stabile)
# --------------------------------------------------------------------------- #
def test_nowcast_ensemble_payload(audit):
    p = audit["nowcast_ensemble"]["payload"]
    assert p["enabled"] is True and p["applied"] is True
    assert p["method"] == "motion_perturbation+nonparametric_band_noise"
    assert p["members"] == 20
    assert p["thresholds_mmh"] == [0.5, 2.0, 5.0, 10.0, 20.0]
    assert p["prob_decimals"] == 2
    assert p["prob_image_threshold_mmh"] == 0.5
    assert p["image_thresholds_mmh"] == [0.5, 2.0, 5.0, 10.0, 20.0]
    assert p["image_smoothing_px"] == 1.5
    assert p["leads_count"] == 18
    assert p["lead_ids_min"] == list(range(5, 91, 5))
    assert p["images_per_lead"] == [5]
    assert p["images_total"] == 90 and p["images_unique"] == 90
    assert p["images_present_on_disk"] == 90
    assert p["legend_entries"] == 101
    assert p["legend_ticks"] == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert p["limits_mentions_frequency"] is True
    assert p["limits_mentions_not_calibrated"] is True
    assert p["limits_mentions_no_env_perturbation"] is True
    noise = p["noise"]
    assert noise["applied"] is True
    assert noise["method"] == "nonparametric"
    assert noise["bands"] == 6
    assert noise["support"] == "echo"
    mp = p["motion_perturbation"]
    assert (mp["parallel_ms"], mp["perpendicular_ms"]) == (10.88, 5.76)
    assert mp["mode"] == "field" and mp["integration"] == "single"
    assert mp["block_km"] == 100.0 and mp["deformation_fraction"] == 0.0
    assert mp["motion_inflation"] == 1.5
    sl = p["stats_live"]
    assert sl["quantiles_keys"] == ["p10", "p50", "p90"]
    assert sl["spread_max_mmh_max"] is not None and sl["spread_max_mmh_max"] >= 0
    assert len(sl["per_lead"]) == 18


# --------------------------------------------------------------------------- #
# Reliability, verifica, bias
# --------------------------------------------------------------------------- #
def test_reliability_static_backtest(audit):
    st = audit["nowcast_reliability"]["static_backtest"]
    assert st["schema"] == "meteorisk.nowcast_reliability/1"
    assert st["days"] == 12 and st["cases"] == 24
    assert st["anchors"] == ["11:00", "15:00"]
    assert st["csi_thresholds_mmh"] == [0.5, 2.0, 5.0]
    assert st["fss_side_km"] == 15
    assert st["official_leads_unchanged"] == [15, 30, 60]
    assert st["horizons_count"] == 6
    assert sorted(st["horizons"].keys(), key=int) == ["30", "60", "90", "120", "150", "180"]
    assert st["all_csi_delta_positive"] is True
    assert st["low_reliability_from_horizon"] == "120"
    assert st["lead_reliability_present_in_leads"] == [30, 60, 90]
    assert st["low_reliability_over_min_payload"] == 90
    assert st["file_matches_payload"] is True
    h30 = st["horizons"]["30"]
    assert h30["nowcast_csi"] == pytest.approx(0.5522)
    assert h30["persistence_csi"] == pytest.approx(0.4583)
    assert h30["csi_delta"] == pytest.approx(0.0939)
    assert h30["level"] == "media"
    assert st["horizons"]["120"]["low_reliability"] is True
    assert st["horizons"]["180"]["level"] == "bassa"


def test_reliability_doc_consistency(audit):
    dc = audit["nowcast_reliability"]["static_doc_consistency"]
    assert dc["doc"] == "docs/NOWCAST_RELIABILITY.md"
    assert dc["json_nowcast_csi_30"] == pytest.approx(0.5522)
    assert dc["stale_doc_detected"] == (
        not dc["doc_contains_json_value"] and dc["doc_contains_old_0_518"])


def test_reliability_live_and_verification(audit):
    live = audit["nowcast_reliability"]["live"]
    assert live["schema"] == "meteorisk.nowcast_reliability_live/1"
    assert live["cases"] > 0 and live["days"] >= 1
    assert live["variant"] == "no_orog"
    assert live["thresholds_mmh"] == [0.5, 2.0, 5.0]
    assert live["leads_official_min"] == [15, 30, 60]
    assert live["cells_measured"] == 9
    assert live["lead_90_null_reason"] == "lead_not_in_official_verification_leads"
    assert live["sample"]["retention_days"] == 7
    assert live["backtest_by_lead_leads"] == ["30", "60", "90"]
    assert len(live["limits"]) >= 1
    for lead in ("15", "30", "60"):
        assert sorted(live["horizons"][lead]["thresholds"].keys()) == ["0.5", "2.0", "5.0"]
        for m in live["horizons"][lead]["thresholds"].values():
            assert 0.0 <= m["nowcast"]["csi"] <= 1.0
            assert 0.0 <= m["nowcast"]["pod"] <= 1.0
            assert 0.0 <= m["nowcast"]["far"] <= 1.0
            assert m["nowcast"]["bias"] >= 0
    ver = audit["nowcast_reliability"]["verification"]
    assert ver["schema"] == "meteorisk.nowcast_verification/2"
    assert ver["status"] == "ok"
    assert ver["cases_total"] > 0 and ver["cases_with_rain"] > 0
    assert ver["cells_count"] == 9
    assert 0 <= ver["cells_nowcast_csi_better"] <= 9
    assert ver["decision_rule"]["leads_min"] == [15, 30, 60]
    assert ver["publish_rule"]["min_cases_for_decision"] == 5
    assert ver["publish_rule"]["min_cases_for_scores"] == 20
    assert ver["publish_rule"]["min_rain_pixels_for_scores"] == 10000
    bias = ver["bias_by_lead"]
    assert bias["metric"] == "frequency_bias"
    assert bias["limit"] == 1.2 and bias["threshold_mmh"] == 5.0
    assert bias["leads"] == [15, 30, 60]
    assert set(bias["by_lead"].keys()) == {"15", "30", "60"}


# --------------------------------------------------------------------------- #
# Dataset puntuale e accordo modelli
# --------------------------------------------------------------------------- #
def test_point_dataset(audit):
    pt = audit["point_dataset"]
    assert pt["models"] == ["best_match", "ecmwf_ifs"]
    assert pt["models_count"] == 2
    assert pt["points_count"] > 0
    assert pt["forecast_days"] == 3
    assert pt["hourly_params_count"] >= 15
    assert pt["daily_params_count"] == {"best_match": 6, "ecmwf_ifs": 6}
    assert "precipitation_probability" in pt["hourly_params"]
    pp = pt["precipitation_probability"]
    assert pp["all_non_null"] is True
    assert pp["cells_total"] == pp["cells_non_null"] == pt["points_count"] * 2 * 72
    assert pp["min"] == 0 and 0 < pp["max"] <= 100
    assert pt["hourly_null_pct_per_model"]["best_match"] < 5.0
    assert pt["hourly_null_pct_per_model"]["ecmwf_ifs"] > 50.0
    assert pt["hourly_optional"]["params_count"] == 4
    cov = pt["hourly_optional"]["coverage"]
    assert cov["best_match"]["locations"] == pt["points_count"]
    assert cov["best_match"]["with_data"] == pt["points_count"]
    assert pt["ensemble_fields_in_points_payload"] == 0
    mc = pt["model_comparison"]
    assert mc["weathercode_hourly"]["n"] == 22032
    assert mc["weathercode_hourly"]["exact_agreement"] == 7321
    assert mc["weathercode_hourly"]["exact_agreement_pct"] == 33.23
    assert mc["weathercode_daily"]["n"] == 918
    assert mc["weathercode_daily"]["exact_agreement"] == 185
    assert mc["weathercode_daily"]["exact_agreement_pct"] == 20.15


# --------------------------------------------------------------------------- #
# Payload: null_reason, copertura, griglia
# --------------------------------------------------------------------------- #
def test_payloads_uncertainty_fields(audit):
    p = audit["payloads"]
    counts = p["null_reason_counts"]
    assert counts["data/radar/nowcast.json"] > 0
    assert counts["data/radar/nowcast_reliability_live.json"] > 0
    assert counts["data/latest/meteorisk-points.json"] == 0
    for k, v in counts.items():
        assert v is None or isinstance(v, int)
    assert p["null_reason_total_selected"] == sum(v for v in counts.values() if v)
    assert p["nowcast_uncertainty_blocks_present"] == 16
    assert all(p["nowcast_uncertainty_blocks"].values())
    dm = p["domain_mask"]
    assert dm["available"] is True and dm["over_budget"] is False
    assert 0.0 < dm["valid_fraction"] < 1.0
    assert 0 < dm["valid_pixels"] < dm["total_pixels"]
    g = p["grid"]
    assert g["width"] > 0 and g["height"] > 0
    assert g["resolution_m"] == 1500.0 and g["crs"] == "EPSG:3857"
    assert p["lead_origin"] == "source_slot"
    assert p["leads_total"] == 18
    assert p["official_leads"] == [15, 30, 60]
    assert p["frames_used"] >= 1
    assert isinstance(p["gap_minutes_count"], int)


# --------------------------------------------------------------------------- #
# Client: etichette, UI nowcast, ensemble puntuale
# --------------------------------------------------------------------------- #
def test_client_labels_and_nowcast_ui(audit):
    c = audit["client"]
    assert c["app_file"] == audit["generated_from"]["app_file"]
    assert c["bytes"] > 0 and c["lines_total"] > 0 and len(c["sha256"]) == 64
    lb = c["labels"]
    assert lb["frequenza_ensemble_occurrences"] > 0
    assert lb["frequenza_20_membri_occurrences"] > 0
    assert lb["non_probabilita_fisica_calibrata_occurrences"] > 0
    assert lb["incertezza_del_moto_occurrences"] > 0
    assert lb["calibrat_lines"] > 0
    # 1.3.2.34 (G7/P1): il client legge spread, quantili e stats.prob del lead
    assert lb["spread_mean_mmh_occurrences"] > 0
    assert lb["spread_max_mmh_occurrences"] > 0
    assert lb["quantiles_occurrences"] > 0
    assert lb["stats_prob_occurrences"] > 0
    assert lb["uncertainty_term_occurrences"] > 0
    assert "function ncProbStatsHtml(" in (ROOT / c["app_file"]).read_text(encoding="utf-8", errors="replace")
    ui = c["nowcast_ui"]
    assert ui["view_buttons"] == {"intensity": 1, "prob": 1}
    assert ui["prob_toggle_default_off"] is True
    assert ui["threshold_buttons"] == [0.5, 2.0, 5.0, 10.0, 20.0]
    assert ui["default_threshold"] == 0.5
    assert ui["reliability_by_lead_occurrences"] > 0
    assert ui["low_reliability_over_min_occurrences"] > 0
    assert ui["nowcast_reliability_live_url"] is True
    assert ui["nowcast_rel_panel_builder"] is True
    assert ui["nowcast_rel_lazy_load"] is True
    assert ui["coverage_legend_tratteggio_present"] is True
    assert ui["coverage_mask_occurrences"] > 0
    # 1.3.2.34 (G1/P5): il client ora legge data/latest/data_reliability.json e lo
    # mostra in Fonti; le occorrenze nel sorgente non sono piu' zero.
    drc = ui["data_reliability_in_client"]
    assert drc["DATA_RELIABILITY"] > 0 and drc["data_reliability"] > 0 and drc["reliability_status"] > 0
    assert "function dataRelBuildHtml(" in (ROOT / c["app_file"]).read_text(encoding="utf-8", errors="replace")
    assert "data/latest/data_reliability.json" in (ROOT / c["app_file"]).read_text(encoding="utf-8", errors="replace")


def test_point_ensemble_client(audit):
    pe = audit["client"]["point_ensemble"]
    assert pe["endpoint"] == "https://ensemble-api.open-meteo.com/v1/ensemble"
    assert pe["accordion_closed_default"] is True
    assert pe["body_hidden_default"] is True
    assert pe["fetch_on_demand_marker"] is True
    assert pe["models_count"] == 7
    assert sorted(pe["models"].keys()) == sorted([
        "ecmwf_ifs025", "ecmwf_aifs025", "icon_eu_eps", "icon_global_eps",
        "ncep_gefs025", "ncep_gefs05", "ukmo_global_ensemble_20km"])
    assert pe["models"]["ecmwf_ifs025"]["days"] == [3, 7, 15]
    assert pe["models"]["ncep_gefs05"]["days"] == [7, 15, 35]
    assert pe["models"]["icon_eu_eps"]["days"] == [1, 3, 5]
    assert pe["model_vars_count"] == {
        "ecmwf_ifs025": 18, "ecmwf_aifs025": 15, "icon_eu_eps": 8,
        "icon_global_eps": 6, "ncep_gefs025": 9, "ncep_gefs05": 18,
        "ukmo_global_ensemble_20km": 8}
    assert pe["vars_count"] == 18
    assert pe["direct_vars_count"] == 14 and pe["derived_vars_count"] == 4
    assert pe["chart_counts"] == {"spaghetti": 16, "bars": 1, "composite": 1}
    assert pe["bars_vars"] == ["snowfall"]
    assert pe["rain_threshold_mm"] == 0.1
    # 1.3.2.34 (G7/P3): statistiche complete (mediana, p10, p90, stdev) + etichetta non calibrata
    assert pe["stats_keys"] == ["min", "max", "p25", "p75", "p10", "median", "p90", "stdev"]
    assert pe["stats_mean_source"] is True
    assert pe["stats_has_min"] and pe["stats_has_max"]
    assert pe["stats_has_p25"] and pe["stats_has_p75"]
    assert pe["stats_has_median"] is True
    assert pe["stats_has_p10"] is True
    assert pe["stats_has_p90"] is True
    assert pe["stats_has_spread_numeric"] is True
    assert pe["calibrat_occurrences_in_block"] > 0
    assert pe["probabilit_occurrences_in_block"] > 0
    assert pe["deterministic_models_mapped"] == 7
    assert pe["ensemble_payload_files_in_repo"] == []


# --------------------------------------------------------------------------- #
# Colori e tracking
# --------------------------------------------------------------------------- #
def test_coloring_distances(audit):
    # 1.3.2.34 (G7/P2): palette incertezza dedicata distinta da intensita e rischio (>=60)
    col = audit["coloring"]
    assert len(col["probability_palette"]) == 5
    assert len(col["intensity_legend"]) == 6
    assert len(col["risk_palette"]) == 6
    assert len(col["reliability_palette"]) == 5
    pi = col["probability_vs_intensity"]
    pr = col["probability_vs_risk"]
    assert pi["min_distance"] == pytest.approx(70.43)
    assert pi["stops_below_60"] == 0 and pi["stops_total"] == 5
    assert pr["min_distance"] == pytest.approx(85.01)
    assert pr["stops_below_60"] == 0 and pr["stops_total"] == 5
    assert col["probability_multihue"] is False
    assert col["probability_multihue_sectors"] == [4]
    rr = col["reliability_vs_risk"]
    assert rr["min_distance"] == pytest.approx(108.04)
    assert rr["distinct_ge_60"] is True
    assert col["reliability_green_used_measured"] is False
    assert col["reliability_declared"]["green_used"] is False
    assert col["reliability_declared"]["risk_palette_distinct"] is True
    assert col["reliability_declared"]["semantics"] == "reliability_only_not_hazard"


def test_tracking_cone(audit):
    tr = audit["tracking_cone"]
    assert tr["probability_calibrated_false_in_code"] is True
    assert tr["probability_calibrated_true_in_code"] is False
    assert tr["probability_null_reason"] == \
        "bands_from_historical_tracker_radial_errors_not_observations"
    assert tr["client_density_24_trajectories_label"] is True
    assert tr["client_ensemble_members_occurrences"] > 0
    assert tr["nwp_motion_constants"]["N_MEMBERS"] == 200
    assert tr["nwp_motion_constants"]["MEMBERS_PUBLISHED"] == 24
    assert 0 <= tr["live_structures_with_ensemble"] <= tr["live_structures_count"]


# --------------------------------------------------------------------------- #
# Tipi A-G, gap, stato §14, documenti
# --------------------------------------------------------------------------- #
def test_uncertainty_types(audit):
    types = audit["uncertainty_types"]
    assert sorted(types.keys()) == ["A", "B", "C", "D", "E", "F", "G"]
    for code, name in TYPE_NAMES.items():
        t = types[code]
        assert t["code"] == code and t["name"] == name
        assert t["where_it_arises"] and t["not_quantified"] and t["evidence"]
        assert t["quantified"]
        assert t["status"] in ALLOWED_STATES
    assert types["E"]["status"] == "IMPLEMENTATO MA NON VALIDATO"
    assert types["A"]["quantified"]["qc_sources"] == 19
    assert types["A"]["quantified"]["qc_checks"] > 0
    assert types["B"]["quantified"]["point_models_count"] == 2
    assert types["B"]["quantified"]["ensemble_models_count"] == 7
    assert types["C"]["quantified"]["nowcast_leads_count"] == 18
    assert types["D"]["quantified"]["reliability_fss_side_km"] == 15
    assert types["E"]["quantified"]["ensemble_members"] == 20
    assert types["F"]["quantified"]["null_reason_nowcast_json"] > 0
    assert types["G"]["quantified"]["weathercode_hourly_agreement_pct"] == 33.23


def test_gaps_and_status(audit):
    gaps = audit["gaps"]
    assert [g["id"] for g in gaps] == ["U%d" % i for i in range(1, 11)]
    for g in gaps:
        assert g["titolo"] and g["evidenza"] and g["proposta"]
        assert g["stato"] in ALLOWED_STATES
    assert {g["stato"] for g in gaps} <= ALLOWED_STATES
    assert any(g["stato"] == "NON IMPLEMENTATO" for g in gaps)
    rows = audit["validation_status_14"]
    assert len(rows) == 16
    assert {r["stato"] for r in rows} <= ALLOWED_STATES
    assert "BLOCCATO DA DATI MANCANTI" in {r["stato"] for r in rows}
    assert "NON IMPLEMENTATO" in {r["stato"] for r in rows}
    assert "COMPLETATO E VERIFICATO" in {r["stato"] for r in rows}
    assert audit["limitations"]
    assert audit["reproduce"]["deterministic"] is True


def test_docs_deliverables_present():
    fw = ROOT / "docs" / "UNCERTAINTY_FRAMEWORK.md"
    vis = ROOT / "docs" / "UNCERTAINTY_VISUALIZATION.md"
    for p in (fw, vis):
        raw = p.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert b"\r" not in raw
    txt = fw.read_text(encoding="utf-8")
    for name in TYPE_NAMES.values():
        assert name in txt
    assert "non probabilita' calibrata" in txt.lower() or "non probabilita" in txt.lower()
    for gap in ("U1", "U2", "U3", "U4", "U5", "U6", "U7", "U8", "U9", "U10"):
        assert gap in txt
    vtxt = vis.read_text(encoding="utf-8")
    for key in ("P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "mappe", "ensemble",
                "nowcasting", "Costi", "rischi"):
        assert key.lower() in vtxt.lower()


def test_determinism(audit):
    a2 = ua.build_audit(ROOT)
    s1 = json.dumps(audit, ensure_ascii=False, sort_keys=True)
    s2 = json.dumps(a2, ensure_ascii=False, sort_keys=True)
    assert s1 == s2


def test_committed_audit_json():
    p = ROOT / "docs" / "UNCERTAINTY_AUDIT.json"
    assert p.exists()
    raw = p.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    data = json.loads(raw.decode("utf-8"))
    assert data["schema"] == "meteorisk.uncertainty_audit/1"
    assert data["generated_from"]["app_version"]
    assert data["generated_from"]["inputs"]["VERSION"]["sha256"]
    assert data["references"]["html"]["lines"]["ENS_MODELS"] > 0
    assert data["references"]["python"]["nowcast_ensemble.py"]["MEMBERS"] > 0
    assert data["nowcast_ensemble"]["payload"]["members"] == 20
    assert data["nowcast_ensemble"]["payload"]["images_present_on_disk"] == 90
    assert len(data["gaps"]) == 10
    assert len(data["uncertainty_types"]) == 7
    assert {r["stato"] for r in data["validation_status_14"]} <= ALLOWED_STATES


def test_cli_writes_json(tmp_path):
    out = tmp_path / "UNCERTAINTY_AUDIT.json"
    rc = ua.main(["--root", str(ROOT), "--out", str(out)])
    assert rc == 0
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    data = json.loads(raw.decode("utf-8"))
    assert data["schema"] == "meteorisk.uncertainty_audit/1"
    assert data["nowcast_ensemble"]["payload"]["leads_count"] == 18
    assert len(data["gaps"]) == 10
