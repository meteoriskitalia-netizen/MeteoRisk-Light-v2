#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'audit del profilo verticale neve e della fase (Intervento 10, sez. 10).

Copre, senza rete:
- schema, generated_from (sha256 di tutti gli input), determinismo;
- inventario AST: snow_estimate.py, fetch_snow_metar.py, render_fm_webp.py
  (compositi __precip_snowlevel / __precip_snow_daily), forecast_v2_engine.py,
  environment.py, common.py, quality/snow_profile.py;
- client HTML: soglie snow_possible (FL-500, 800 m), fasce neve, assenza di
  profilo verticale/warm nose;
- disponibilita' dati: 306 punti x 72 h x 2 modelli, livelli 850/700/500 solo
  best_match, livello sotto il suolo, nodi per profilo;
- profilo: warm nose, zero termico vs freezing_level_height, Stull fuori range;
- fase: classi, certezza, motivi di incertezza, incoerenze misurate (T2>0 con
  SWE>0, SWE=0 con T2<=0, weathercode neve senza SWE, ...);
- osservato vs stimato: METAR, neve al suolo, snow_est, nowcast snow, modello;
- gap S1..S7 (stati ammessi), stato §14, limiti, JSON committato, documenti,
  CLI.

NOTA: i numeri legati ai file live valgono per gli sha256 in
``generated_from.inputs`` (snapshot 2026-12-30). Se i file live cambiano,
rigenerare ``docs/SNOW_PROFILE_AUDIT.json`` con
``python -m scripts.quality.snow_profile_audit``.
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

from quality import snow_profile as sp  # noqa: E402
from quality import snow_profile_audit as sa  # noqa: E402

ALLOWED_STATES = {
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
}


@pytest.fixture(scope="module")
def audit():
    return sa.build_audit(ROOT)


# --------------------------------------------------------------------------- #
# Schema, fonti, determinismo
# --------------------------------------------------------------------------- #
def test_schema_and_generated_from(audit):
    assert audit["schema"] == "meteorisk.snow_profile_audit/1"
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
        "VERSION", "data/latest/meteorisk-points.json", "data/radar/snow_est.json",
        "data/latest/snow_metar.json", "data/stations/latest.json",
        "scripts/radar_engine/snow_estimate.py", "scripts/stations/fetch_snow_metar.py",
        "scripts/forecast_v2/forecast_v2_engine.py", "scripts/forecast_v2/render_fm_webp.py",
        "scripts/quality/snow_profile.py",
    ):
        meta = gf["inputs"][rel]
        assert meta["bytes"] > 0 and len(meta["sha256"]) == 64
    assert gf["points_generated_at"]
    assert gf["snow_est_generated_at"] and gf["snow_metar_generated_at"]
    assert gf["stations_generated_at"]


def test_determinism(audit):
    a2 = sa.build_audit(ROOT)
    assert json.dumps(audit, ensure_ascii=False, sort_keys=True) == \
        json.dumps(a2, ensure_ascii=False, sort_keys=True)


# --------------------------------------------------------------------------- #
# Inventario (AST)
# --------------------------------------------------------------------------- #
def test_inventory_snow_estimate_and_metar(audit):
    inv = audit["inventory"]
    se = inv["radar_snow_estimate"]
    c = se["constants"]
    assert c["SCHEMA"] == "meteorisk.snow_estimate/1"
    assert c["SRI_MIN_MMH"] == 0.1
    assert c["SNOW_TW_MAX_C"] == 0.5
    assert c["MIXED_TW_MAX_C"] == 1.5
    assert c["RH_CUTOFF_KM"] == 100.0
    assert c["OUTPUT_RES_M"] == 1500.0
    assert c["LABEL"] == "STIMA \u2014 non osservazione"
    assert "Stull" in c["FORMULA_TEXT"]
    for fn in ("stull_wet_bulb", "relative_humidity_from_t_td", "classify_snow",
               "compute_estimate", "run", "main"):
        assert fn in se["functions"]
    sm = inv["snow_metar"]
    assert sm["constants"]["SCHEMA"] == "meteorisk.snow_metar/1"
    assert sm["constants"]["MAX_AGE_MIN"] == 90
    assert sm["constants"]["TW_MAX_C"] == 2.5
    assert sm["constants"]["T_PARTIAL_MAX_C"] == 2.0
    for fn in ("build_snapshot", "classify_snow_tokens", "stull_wet_bulb"):
        assert fn in sm["functions"]


def test_inventory_renderer_and_engine(audit):
    rw = audit["inventory"]["render_fm_webp"]
    assert rw["constants"]["SNOW_LEVEL_STEP_M"] == 100.0
    assert rw["constants"]["SNOW_LEVEL_MAJOR_INTERVAL_M"] == 500.0
    assert rw["constants"]["SNOW_LEVEL_MIN_M"] == 0.0
    comp = rw["composite_precip_snowlevel"]
    assert comp["snow_fraction_threshold"] == 0.5
    assert comp["snow_level_offset_m"] == 500.0
    assert comp["isobar_interval"]["default"] == 100.0
    for f in ("precipitation", "snowfall_water_equivalent", "snow_fraction",
              "temperature_850hPa", "temperature_500hPa",
              "geopotential_height_1000hPa", "geopotential_height_850hPa",
              "geopotential_height_500hPa"):
        assert f in comp["fields"]
    # nessuna umidita' nei campi del composito quota neve
    assert not any("humid" in f or "dew_point" in f for f in comp["fields"])
    daily = rw["composite_precip_snow_daily"]
    assert daily["snow_fraction_threshold"] == 0.5
    assert daily["snow_level_offset_m"] == 500.0

    fv = audit["inventory"]["forecast_v2_engine"]
    assert fv["temperature_levels_hpa_troposphere"] == [500, 850]
    assert fv["humidity_levels_hpa"] == [700, 850]
    assert fv["geopotential_levels_hpa_troposphere"] == [500, 850, 1000]
    for v in ("snowfall_water_equivalent", "snow_fraction", "snow_fraction_6h",
              "freezing_level_height", "snow_depth"):
        assert v in fv["snow_and_phase_vars"]
    assert fv["V2_RISK_VARS_count"] >= 30

    env = audit["inventory"]["phase2_environment"]
    for fn in ("temperature_profile_nodes", "h20_height_from_t_profile"):
        assert fn in env["functions"]
    assert env["constants"]["PROFILE_LEVELS_HPA"] == [1000, 925, 850, 700, 600, 500, 450]

    cm = audit["inventory"]["common"]
    assert cm["HOURLY_PARAMS_count"] == 52
    assert cm["temperature_level_params"] == [
        "temperature_850hPa", "temperature_700hPa", "temperature_500hPa"]
    assert len(cm["geopotential_level_params"]) == 3
    assert len(cm["humidity_level_params"]) == 4

    spm = audit["inventory"]["snow_profile_module"]["constants"]
    assert spm["SNOW_TW_MAX_C"] == 0.5
    assert spm["MIXED_TW_MAX_C"] == 1.5
    assert spm["STANDARD_LEVELS_HPA"] == [850, 700, 500]
    assert spm["MODEL_SNOW_FRACTION_THRESHOLD"] == 0.5


def test_client_thresholds_and_absence_of_profile(audit):
    cl = audit["client"]
    assert cl["exists"] is True
    th = cl["thresholds"]
    assert th["freezingLevelOffsetM"] == 500
    assert th["minElevationNoFlM"] == 800
    assert th["snowFractionMin"] == 0.5
    assert th["liquidSnowFractionMax"] == 0.5
    assert th["snowBandSplitM"] == 800
    assert th["snowBandSplitHighM"] == 1200
    assert th["snowByBand"] == {
        "low": [2, 5, 15, 30], "high": [5, 15, 30, 50], "veryhigh": [10, 30, 50, 70]}
    assert "10:1" in th["swe_to_cm_ratio"]
    pt = cl["profile_terms"]
    assert pt["warm_nose"] == 0
    assert pt["wet_bulb_computation_in_client"] == 0
    assert pt["stull_formula_coefficients_0.151977"] == 0
    assert pt["snowProfile_flag"] == 0
    lbl = cl["labels"]
    assert lbl["STIMA/EURISTICA_NON_VALIDATA"] >= 1
    assert lbl["non_osservazione"] >= 1
    assert lbl["OSSERVATO_diretto"] >= 1
    assert lbl["freezing_level_minus_500"] >= 1


# --------------------------------------------------------------------------- #
# Disponibilita' dei dati
# --------------------------------------------------------------------------- #
def test_points_dataset_availability(audit):
    pd = audit["data_availability"]["points_dataset"]
    assert pd["points"] == 306
    assert pd["models"] == ["best_match", "ecmwf_ifs"]
    assert pd["hours"] == 72
    assert pd["point_hours_per_model"] == 22032
    assert pd["hourly_params_count"] == 52
    s = pd["summary"]
    assert s["best_match"]["any_pressure_level_non_null"] is True
    assert s["ecmwf_ifs"]["any_pressure_level_non_null"] is False
    for k in ("temperature_850hPa", "temperature_700hPa", "temperature_500hPa",
              "relative_humidity_850hPa", "relative_humidity_700hPa",
              "dew_point_850hPa", "dew_point_700hPa",
              "geopotential_height_850hPa", "geopotential_height_700hPa",
              "geopotential_height_500hPa", "freezing_level_height",
              "snowfall_water_equivalent", "precipitation"):
        assert s["best_match"]["level_fields_pct"].get(k, s["best_match"]["surface_fields_pct"].get(k)) == 100.0
    for k in list(s["ecmwf_ifs"]["level_fields_pct"].keys()):
        assert s["ecmwf_ifs"]["level_fields_pct"][k] == 0.0
    assert s["ecmwf_ifs"]["surface_fields_pct"]["freezing_level_height"] == 0.0
    assert s["ecmwf_ifs"]["surface_fields_pct"]["snowfall_water_equivalent"] == 100.0

    ug = pd["underground_levels"]["best_match"]
    assert ug["850"]["below_or_at_surface"] == 2268
    assert ug["850"]["points_with_any_below_surface"] == 38
    assert ug["850"]["points_never_above_surface"] == 28
    assert ug["700"]["below_or_at_surface"] == 72
    assert ug["700"]["points_with_any_below_surface"] == 1
    assert ug["500"]["below_or_at_surface"] == 0
    assert pd["aloft_nodes_distribution"]["best_match"] == {"1": 72, "2": 2196, "3": 19764}
    assert pd["aloft_nodes_distribution"]["ecmwf_ifs"] == {"0": 22032}
    assert pd["points_with_any_aloft_level"] == {"best_match": 306, "ecmwf_ifs": 0}
    assert pd["points_with_3_aloft_levels_all_hours"] == {"best_match": 268, "ecmwf_ifs": 0}
    assert pd["points_never_aloft"] == {"best_match": 0, "ecmwf_ifs": 306}
    el = pd["elevation_m"]
    assert el["max"] == 3216.0 and el["points_gt_3000"] == 1
    assert el["points_gt_1500"] == 28 and el["points_gt_2000"] == 12


def test_payload_summaries(audit):
    da = audit["data_availability"]
    se = da["radar_snow_est"]
    assert se["available"] is True
    assert se["label"] == "STIMA \u2014 non osservazione"
    assert se["thresholds"]["sri_min_mmh"] == 0.1
    assert se["thresholds"]["snow_tw_max_c"] == 0.5
    assert se["thresholds"]["mixed_tw_max_c"] == 1.5
    assert se["counts"]["precip_pixels"] == 0
    sm = da["snow_metar"]
    assert sm["stations_total"] == 99
    assert sm["stations_fresh"] == 52
    assert sm["stations_snow"] == 0
    assert sm["max_age_min"] == 90 and sm["qc_tw_max_c"] == 2.5
    ns = da["nowcast_snow"]
    assert ns["method"] == "temperature_threshold"
    assert ns["threshold_c"] == 1.5
    assert ns["threshold_tested_c"] == [1.0, 1.5, 2.0]
    assert "non classificazione di fase" in ns["note"]
    assert ns["leads"] == 17 and ns["lead_hours"] == 18


# --------------------------------------------------------------------------- #
# Profilo verticale
# --------------------------------------------------------------------------- #
def test_profile_audit_best_match(audit):
    pb = audit["profile_audit"]["best_match"]
    assert pb["profiles_total"] == 22032
    assert pb["profiles_with_aloft_levels"] == 22032
    assert pb["crossing_count_distribution"] == {"0": 1893, "1": 19912, "2": 227}
    assert pb["warm_nose_total"] == 227
    assert pb["warm_nose_with_precip"] == 10
    assert len(pb["warm_nose_cases_with_precip"]) == 10
    assert pb["warm_nose_pct_of_profiles"] == pytest.approx(1.03, abs=0.01)
    assert pb["warm_nose_with_precip_pct_of_precip"] == pytest.approx(0.258, abs=0.01)
    assert pb["warm_nose_max_temperature"]["median"] == pytest.approx(0.8, abs=0.01)
    assert pb["warm_nose_max_temperature"]["max"] == pytest.approx(6.6, abs=0.01)
    assert pb["warm_nose_thickness_m"]["median"] == pytest.approx(560.9, abs=0.1)
    assert pb["warm_nose_thickness_m"]["max"] == pytest.approx(2390.4, abs=0.1)
    assert pb["warm_nose_thickness_partial_profiles"] == 0
    assert pb["warm_nose_thickness_ge_500m"] == 120
    assert pb["warm_nose_thickness_ge_1000m"] == 67
    assert pb["warm_nose_max_t_ge_1c"] == 110
    assert pb["warm_nose_max_t_ge_2c"] == 37
    assert pb["warm_nose_max_t_ge_3c"] == 22
    assert pb["warm_nose_surface_t2_le_0"] == 227
    assert pb["warm_nose_surface_t2_gt_0"] == 0
    for case in pb["warm_nose_cases_with_precip"]:
        assert case["warm_layer_thickness_m"] > 0
        assert case["precip_mm"] > 0
        assert case["Tw_c"] <= 0.5
        assert case["warm_layer_max_t_c"] > 0
    fl = pb["freezing_level_vs_field"]
    assert fl["n"] == 20139
    assert pb["freezing_level_field_non_null"] == 22032
    assert pb["freezing_level_profile_non_null"] == 20139
    assert fl["abs_median_m"] == pytest.approx(56.9, abs=0.1)
    assert fl["abs_p90_m"] == pytest.approx(304.7, abs=0.1)
    assert fl["within_300m_pct"] == pytest.approx(89.79, abs=0.05)
    assert fl["abs_max_m"] == pytest.approx(1343.3, abs=0.1)
    assert pb["stull_surface_out_of_range"] == 890
    assert pb["stull_surface_out_of_range_causes"]["rh_gt_99"] == 890
    assert pb["tw_surface_min_max"]["min"] == pytest.approx(-17.95, abs=0.01)


def test_profile_audit_ecmwf(audit):
    pe = audit["profile_audit"]["ecmwf_ifs"]
    assert pe["profiles_total"] == 22032
    assert pe["profiles_with_aloft_levels"] == 0
    assert pe["crossing_count_distribution"] == {"0": 22032}
    assert pe["warm_nose_total"] == 0
    assert pe["freezing_level_field_non_null"] == 0
    assert pe["freezing_level_vs_field"] == {"n": 0}
    assert pe["stull_surface_out_of_range"] > 0


# --------------------------------------------------------------------------- #
# Fase
# --------------------------------------------------------------------------- #
def test_phase_audit_best_match(audit):
    ph = audit["phase_audit"]["best_match"]
    assert ph["hours_total"] == 22032
    assert ph["precip_hours"] == 3879
    assert ph["swe_positive_hours"] == 742
    assert ph["tw_bands_precip"] == {"snow": 821, "mixed": 80, "rain": 2978}
    assert ph["classes"] == {"none": 0, "snow": 712, "rain": 2978,
                             "mixed": 80, "uncertain": 109}
    assert sum(ph["classes"].values()) == ph["precip_hours"]
    assert ph["certainty_on_precip"] == {
        "profile_consistent": 712, "tw_band": 3058, "uncertain": 109}
    assert ph["uncertain_reasons"] == {"model_phase_conflict": 99, "warm_nose_aloft": 10}
    assert sum(ph["uncertain_reasons"].values()) == ph["classes"]["uncertain"]
    inc = ph["incoherence"]
    assert inc["precip_gt0"] == 3879
    assert inc["swe_gt0"] == 742
    assert inc["sf_ge_half_precip"] == 721
    assert inc["sf_lt_half_precip"] == 3158
    assert inc["t2_gt0_swe_gt0"] == 56
    assert inc["t2_gt0_sf_ge_half"] == 46
    assert inc["t2_le0_precip_gt0"] == 720
    assert inc["t2_le0_precip_gt0_swe_eq0"] == 34
    assert inc["t2_le0_precip_gt0_sf_lt_half"] == 45
    assert inc["wc_snow"] == 827
    assert inc["wc_snow_swe_eq0"] == 106
    assert inc["wc_snow_t2_gt0"] == 69
    assert inc["swe_gt0_wc_not_snow"] == 21
    assert inc["t2_tw_mismatch_precip"] == 101
    assert inc["wc_snow_precip_sf_lt_half"] == 51
    # accordo fase metodo vs fase modello
    agree = ph["model_phase_agreement_precip"]
    assert agree["snow|snow"] == 712
    assert agree["rain|liquid"] == 2978
    assert agree["uncertain|liquid"] == 103
    assert agree["uncertain|snow"] == 6
    assert sum(agree.values()) == 3879


def test_phase_audit_ecmwf(audit):
    ph = audit["phase_audit"]["ecmwf_ifs"]
    assert ph["hours_total"] == 22032
    assert ph["precip_hours"] == 5987
    assert ph["swe_positive_hours"] == 859
    assert ph["tw_bands_precip"] == {"snow": 1022, "mixed": 125, "rain": 4840}
    assert ph["classes"] == {"none": 0, "snow": 809, "rain": 4835,
                             "mixed": 125, "uncertain": 218}
    assert sum(ph["classes"].values()) == ph["precip_hours"]
    assert ph["certainty_on_precip"] == {"provisional": 5769, "uncertain": 218}
    assert ph["uncertain_reasons"] == {"model_phase_conflict": 218}
    inc = ph["incoherence"]
    assert inc["t2_gt0_swe_gt0"] == 85
    assert inc["t2_gt0_sf_ge_half"] == 68
    assert inc["t2_le0_precip_gt0"] == 891
    assert inc["t2_le0_precip_gt0_swe_eq0"] == 120
    assert inc["t2_le0_precip_gt0_sf_lt_half"] == 136
    assert inc["wc_snow"] == 859
    assert inc["wc_snow_swe_eq0"] == 0
    assert inc["t2_tw_mismatch_precip"] == 131


def test_phase_method_declared(audit):
    pm = audit["phase_method"]
    assert pm["module"] == "scripts/quality/snow_profile.py"
    assert "0.151977" in pm["tw_formula"]
    assert pm["thresholds_c"] == {"snow_tw_max": 0.5, "mixed_tw_max": 1.5}
    assert pm["phases"] == list(sp.PHASES)
    assert pm["uncertain_reasons"] == list(sp.UNCERTAIN_REASONS)
    rules = " ".join(pm["rules"])
    assert "warm_nose_aloft" in rules and "model_phase_conflict" in rules
    assert "NON emessi" in rules


# --------------------------------------------------------------------------- #
# Osservato vs stimato
# --------------------------------------------------------------------------- #
def test_observations_vs_estimates(audit):
    obs = audit["observations_vs_estimates"]
    ids = [c["id"] for c in obs["classes"]]
    assert ids == ["metar_present_weather", "stations_snow_depth",
                   "radar_snow_estimate", "nowcast_snow_phase",
                   "model_snow_phase", "snow_level_static"]
    by_id = {c["id"]: c for c in obs["classes"]}
    sm = by_id["metar_present_weather"]["counts"]
    assert sm["stations_total"] == 99 and sm["stations_fresh"] == 52
    assert sm["stations_snow"] == 0 and sm["stations_mixed"] == 0
    st = by_id["stations_snow_depth"]["counts"]
    assert st["stations_total"] == 4878
    assert st["snow_depth_non_null"] == 160
    assert st["snow_depth_gt0"] == 143
    assert st["fresh_snow_non_null"] == 15 and st["fresh_snow_gt0"] == 10
    se = by_id["radar_snow_estimate"]["counts"]
    assert se["precip_pixels"] == 0 and se["snow_pixels"] == 0
    assert by_id["radar_snow_estimate"]["label_in_payload"] == "STIMA \u2014 non osservazione"
    assert "OSSERVAZIONE" in by_id["metar_present_weather"]["label_in_payload"]
    ns = by_id["nowcast_snow_phase"]["counts"]
    assert ns["method"] == "temperature_threshold" and ns["threshold_c"] == 1.5
    mp = by_id["model_snow_phase"]["counts"]
    assert mp["best_match"]["swe_positive_hours"] == 742
    assert mp["best_match"]["snow_fraction_ge_0.5_hours"] == 721
    assert mp["ecmwf_ifs"]["swe_positive_hours"] == 859
    assert mp["ecmwf_ifs"]["snow_fraction_ge_0.5_hours"] == 823
    assert by_id["snow_level_static"]["counts"]["offset_m"] == 500.0
    smy = obs["summary"]
    assert smy["observed_products"] == 2 and smy["estimated_products"] == 4
    assert all(smy["labels_verified"].values())


# --------------------------------------------------------------------------- #
# Gap, stato §14, limiti, documenti
# --------------------------------------------------------------------------- #
def test_gaps_and_status(audit):
    gaps = audit["gaps"]
    assert [g["id"] for g in gaps] == ["S1", "S2", "S3", "S4", "S5", "S6", "S7"]
    for g in gaps:
        assert g["titolo"] and g["evidenza"] and g["proposta"]
        assert g["stato"] in ALLOWED_STATES
    assert {g["stato"] for g in gaps} <= ALLOWED_STATES
    assert "BLOCCATO DA DATI MANCANTI" in {g["stato"] for g in gaps}
    rows = audit["validation_status_14"]
    assert len(rows) == 13
    assert {r["stato"] for r in rows} <= ALLOWED_STATES
    states = {r["stato"] for r in rows}
    assert "COMPLETATO E VERIFICATO" in states
    assert "BLOCCATO DA DATI MANCANTI" in states
    assert "NON IMPLEMENTATO" in states
    assert audit["limits"]
    assert audit["reproduce"]["deterministic"] is True
    assert "snow_profile_audit" in audit["reproduce"]["command"]


def test_docs_deliverables_present():
    eng = ROOT / "docs" / "SNOW_PROFILE_ENGINE.md"
    meth = ROOT / "docs" / "PRECIPITATION_PHASE_METHOD.md"
    for p in (eng, meth):
        assert p.exists(), str(p)
        raw = p.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf")
        assert b"\r" not in raw
    txt = eng.read_text(encoding="utf-8")
    for key in ("SNOW_PROFILE_AUDIT.json", "snow_profile.py", "warm nose", "850",
                "700", "500", "ecmwf_ifs", "best_match"):
        assert key.lower() in txt.lower(), key
    mtxt = meth.read_text(encoding="utf-8")
    for key in ("Stull", "0,5", "1,5", "snow_fraction", "incerta", "METAR",
                "warm_nose_aloft", "model_phase_conflict", "provvisoria"):
        assert key.lower() in mtxt.lower(), key


# --------------------------------------------------------------------------- #
# JSON committato e CLI
# --------------------------------------------------------------------------- #
def test_committed_audit_json():
    p = ROOT / "docs" / "SNOW_PROFILE_AUDIT.json"
    assert p.exists()
    raw = p.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    data = json.loads(raw.decode("utf-8"))
    assert data["schema"] == "meteorisk.snow_profile_audit/1"
    assert data["generated_from"]["app_version"]
    assert data["generated_from"]["inputs"]["VERSION"]["sha256"]
    assert data["profile_audit"]["best_match"]["profiles_total"] == 22032
    assert data["phase_audit"]["best_match"]["classes"]["snow"] == 712
    assert len(data["gaps"]) == 7
    assert {r["stato"] for r in data["validation_status_14"]} <= ALLOWED_STATES
    # il JSON committato e' lo snapshot: i numeri valgono per gli sha256 in
    # generated_from.inputs (i file live cambiano a ogni run; per rigenerare:
    # python -m scripts.quality.snow_profile_audit --out docs/SNOW_PROFILE_AUDIT.json)
    assert data["generated_from"]["inputs"]["data/latest/meteorisk-points.json"]["sha256"]
    assert data["inventory"]["radar_snow_estimate"]["constants"]["SNOW_TW_MAX_C"] == 0.5
    assert data["client"]["thresholds"]["freezingLevelOffsetM"] == 500
    assert data["observations_vs_estimates"]["summary"]["labels_verified"]


def test_cli_writes_json(tmp_path):
    out = tmp_path / "SNOW_PROFILE_AUDIT.json"
    rc = sa.main(["--root", str(ROOT), "--out", str(out)])
    assert rc == 0
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    data = json.loads(raw.decode("utf-8"))
    assert data["schema"] == "meteorisk.snow_profile_audit/1"
    assert data["profile_audit"]["best_match"]["warm_nose_total"] == 227
    assert len(data["gaps"]) == 7
