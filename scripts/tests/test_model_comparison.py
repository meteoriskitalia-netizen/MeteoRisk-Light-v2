#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'audit del confronto simultaneo dei modelli (intervento 7, sezione 7).

Copre, senza rete:
- estrazione delle costanti reali del motore FM2 e di common.py via AST;
- audit statico dell'HTML attivo (forecast details, pannello ECMWF vs GFS,
  blocco FM2 a selezione singola, modulo Ensemble a 7 modelli);
- copertura reale del dataset puntuale con la semantica ecmwfHourlyCoverage
  (19/52 campi coperti, 33 vuoti, CIN parziale, 63,7% celle nulle);
- statistiche di confronto best_match vs ecmwf_ifs su celle appaiate
  (temperatura, pioggia, campi identici, weathercode, aggregazioni);
- geometria (aree sferiche, intersezione Italia, bbox comune dei 7 domini);
- unita' e conversioni (km/h -> m/s), nomi diversi per la stessa grandezza;
- snapshot live FM2 sintetico (manifest/indici rendered) e determinismo del
  JSON di audit; stato §14 con i soli stati ammessi.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent  # radice del repo
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from quality import model_comparison as mc  # noqa: E402

SNAPSHOT_PATH = ROOT / "docs" / "MODEL_COMPARISON_FM2_LIVE.json"


@pytest.fixture(scope="module")
def audit():
    return mc.build_audit(ROOT, fm2_live=None)


@pytest.fixture(scope="module")
def audit_live():
    if not SNAPSHOT_PATH.exists():
        pytest.skip("snapshot live FM2 assente: %s" % SNAPSHOT_PATH)
    return mc.build_audit(ROOT, fm2_live=str(SNAPSHOT_PATH))


def test_engine_constants():
    eng = mc.load_engine_constants(ROOT)
    assert eng["domains"] == ["dwd_icon_eu", "dwd_icon_d2", "ecmwf_ifs025", "ncep_gfs025",
                              "ncep_gfs013", "dwd_icon", "meteofrance_arpege_world025"]
    assert eng["published_counts"] == {
        "dwd_icon_eu": 35, "dwd_icon_d2": 35, "ecmwf_ifs025": 41, "ncep_gfs025": 22,
        "ncep_gfs013": 17, "dwd_icon": 35, "meteofrance_arpege_world025": 35,
    }
    common = sorted(set.intersection(*[set(eng["published_vars"][d]) for d in eng["domains"]]))
    assert common == ["precipitation_cum"]
    assert "wind_speed_10m" not in eng["published_vars"]["ncep_gfs025"]
    assert "temperature_2m" in eng["published_vars"]["dwd_icon"]
    assert eng["native_source"] == {
        "dwd_icon": "dwd_icon_global_native",
        "dwd_icon_eu": "dwd_icon_eu_native",
        "dwd_icon_d2": "dwd_icon_d2_native",
    }
    assert eng["s3_base"].endswith("/data_spatial")
    assert eng["grids"]["dwd_icon_d2"]["dx"] == 0.02


def test_common_constants():
    c = mc.load_common_constants(ROOT)
    assert c["dual_models"] == ["best_match", "ecmwf_ifs"]
    assert c["hourly_params_count"] == 52
    assert c["optional_params"] == ["visibility", "cloud_cover", "snowfall_water_equivalent",
                                    "total_column_integrated_water_vapour"]
    assert c["extended_hours"] == 96
    assert c["publish_days"] == 3
    assert c["extended_units"]["w"] == "km/h"


def test_client_features(audit):
    f = audit["client_features"]
    fd = f["forecast_details"]
    vals = [o["value"] for o in fd["weather_model_select_options"]]
    assert vals == ["dual_best_ecmwf", "best_match", "ecmwf_ifs", "gfs_seamless", "italia_meteo_arpae_icon_2i"]
    assert fd["selected_weather_model_default"] == "dual_best_ecmwf"
    assert fd["weather_model_select_visible_only_dev"] is True
    assert fd["ecmwf_hourly_coverage_function"] is True
    assert "fields_covered" in fd["ecmwf_hourly_coverage_fields"]
    assert [o["value"] for o in fd["chart_model_select_options"]] == ["locale", "ecmwf", "gfs"]
    assert [o["value"] for o in fd["indici_model_select_options"]] == ["best_match", "ecmwf_ifs"]

    m = f["model_compare_panel"]
    assert m["present"] is True
    assert m["title"] == "Comparazione Modelli (3 Giorni)"
    assert m["subtitle_ecmwf_vs_gfs"] is True
    assert m["days"] == 3
    assert m["models_requested"] == ["ecmwf_ifs", "gfs_seamless"]
    assert m["daily_variables"] == ["temperature_2m_max", "temperature_2m_min", "precipitation_sum",
                                    "windspeed_10m_max", "weathercode"]
    assert m["hourly_variables"] == ["temperature_2m", "precipitation", "precipitation_probability",
                                     "windspeed_10m", "weathercode"]
    assert m["ecmwf_in_dataset"] is True and m["gfs_in_dataset"] is False
    assert m["compare_is_table"] is True and m["compare_is_map"] is False
    assert m["dataset_first"] is True and m["manual_refresh"] is True

    fm = f["fm2_maps"]
    assert fm["domains_n"] == 7
    assert fm["regions_n"] == 11
    assert fm["single_domain_select"] is True and fm["single_variable_select"] is True
    assert fm["single_region_select"] is True and fm["single_run_select"] is True
    assert fm["side_by_side_map_present"] is False and fm["difference_map_present"] is False
    assert fm["fm_block_comparison_keyword_counts"]["affianc"] == 0
    assert fm["fm_block_comparison_keyword_counts"]["side-by-side"] == 0
    assert fm["fm_block_comparison_keyword_counts"]["fmCompare"] == 0
    assert fm["domain_hidden_vars"] == {"ncep_gfs025": ["precipitation_cum"]}
    assert fm["curated_vars_n"] == 28

    e = f["ensemble_module"]
    assert e["present"] is True
    assert e["models_n"] == 7
    assert e["endpoint"] == "https://ensemble-api.open-meteo.com/v1/ensemble"
    assert e["vars_total"] == 18 and e["vars_direct"] == 14 and e["vars_derived"] == 4
    assert e["stats_keys_from_members"] == ["max", "min", "p25", "p75"]
    assert e["model_vars_counts"]["ecmwf_ifs025"] == 18
    assert e["model_vars_counts"]["icon_eu_eps"] == 8
    assert e["det_models_n"] == 7
    assert e["accordion_closed_default"] is True
    assert e["on_demand_fetch"] is True
    assert e["map_ensemble_present"] is False
    assert e["calibrated_probability_claimed"] is False


def test_coverage_points(audit):
    cov = audit["coverage"]["points_hourly"]["models"]
    bm, ec = cov["best_match"], cov["ecmwf_ifs"]
    assert bm["fields_total"] == 52 and ec["fields_total"] == 52
    assert bm["fields_covered"] == 51 and bm["fields_null"] == 1 and bm["fields_partial"] == 0
    assert bm["missing_fields"] == ["k_index"]
    assert bm["cells_total"] == 1145664 and bm["cells_null"] == 22032 and bm["null_pct"] == 1.9
    assert ec["fields_covered"] == 19 and ec["fields_null"] == 33 and ec["fields_partial"] == 1
    assert ec["cells_total"] == 1145664 and ec["cells_null"] == 730230 and ec["null_pct"] == 63.7
    assert [p["field"] for p in ec["partial_fields"]] == ["convective_inhibition"]
    assert "freezing_level_height" in ec["missing_fields"]
    assert "temperature_850hPa" in ec["missing_fields"]
    assert "visibility" not in ec["missing_fields"]
    assert ec["per_field"]["temperature_2m"]["non_null"] == 22032
    assert ec["per_field"]["convective_inhibition"]["non_null"] == 18858
    assert ec["per_field"]["k_index"]["status"] == "null"
    d = audit["coverage"]["points_daily"]["models"]
    assert d["best_match"]["fields_covered"] == 6 and d["ecmwf_ifs"]["fields_covered"] == 6
    ext = audit["coverage"]["points_extended"]
    assert ext["available"] is True and ext["hours"] == 96
    assert set(ext["models"].keys()) == {"best_match", "ecmwf_ifs"}
    for m in ("best_match", "ecmwf_ifs"):
        assert ext["models"][m]["entries"] == 107
        assert all(v["null"] == 0 for v in ext["models"][m]["per_field"].values())


def test_static_coverage_text_vs_live(audit):
    live = audit["coverage"]["points_hourly"]["models"]["ecmwf_ifs"]
    checks = audit["client_features"]["forecast_details"]["static_text_vs_live"]
    assert checks
    field_checks = [c for c in checks if c["kind"] == "fields"]
    assert field_checks and all(c["fields_match"] for c in field_checks)
    assert field_checks[0]["live_fields"] == "%s/%s" % (live["fields_covered"], live["fields_total"])
    pct_checks = [c for c in checks if c["kind"] == "null_pct"]
    assert any(c["static_null_pct"] == 63.9 and c["match"] is False for c in pct_checks)


def test_diff_stats(audit):
    ds = audit["diff_stats"]
    t = ds["hourly"]["temperature_2m"]
    assert t["n"] == 22032
    assert t["bias_bm_minus_ec"] == pytest.approx(0.6606, abs=1e-4)
    assert t["mae"] == pytest.approx(1.296, abs=1e-3)
    assert t["rmse"] == pytest.approx(1.899, abs=1e-3)
    assert t["corr"] == pytest.approx(0.95343, abs=1e-4)
    p = ds["hourly"]["precipitation"]
    assert p["n"] == 22032 and p["mae"] == pytest.approx(0.1438, abs=1e-4)
    cin = ds["hourly"]["convective_inhibition"]
    assert cin["n"] == 18858
    assert ds["hourly"]["visibility"]["identical_series"] is True
    assert ds["hourly"]["total_column_integrated_water_vapour"]["identical_series"] is True
    assert ds["hourly"]["cloud_cover"]["identical_series"] is False
    wc = ds["hourly"]["weathercode"]
    assert wc["n"] == 22032 and wc["exact_agreement_pct"] == pytest.approx(33.23, abs=0.01)
    wd = ds["hourly"]["winddirection_10m"]
    assert "circular_mae_deg" in wd and wd["n"] == 22032
    dsum = ds["daily"]["precipitation_sum"]
    assert dsum["n"] == 918 and dsum["mae"] == pytest.approx(2.114, abs=1e-3)
    assert ds["daily"]["temperature_2m_max"]["n"] == 918
    agg = ds["aggregation_checks"]["hourly_precip_sum_vs_daily_precipitation_sum"]
    assert agg["best_match"]["days_checked"] == 918 and agg["best_match"]["mismatches_over_0.11mm"] == 0
    assert agg["ecmwf_ifs"]["days_checked"] == 918 and agg["ecmwf_ifs"]["mismatches_over_0.11mm"] == 0
    sh = ds["aggregation_checks"]["showers_vs_precipitation"]
    assert sh["best_match"]["showers_gt_precip_by_more_0.01mm"] == 2
    assert "hourly.lifted_index" in ds["skipped"]
    assert "hourly.k_index" in ds["skipped"]


def test_geometry(audit):
    g = audit["geometry"]
    assert g["italy_bbox"] == [36.5, 6.5, 47.2, 18.6]
    assert g["italy_bbox_area_km2"] == pytest.approx(1190703.2, abs=1.0)
    d2 = g["domains"]["dwd_icon_d2"]
    assert d2["area_km2"] == pytest.approx(2829397.9, abs=1.0)
    assert d2["italy_coverage_fraction"] == pytest.approx(0.3559, abs=1e-4)
    assert d2["covers_italy_bbox_fully"] is False
    assert d2["cell_km_lat"] == pytest.approx(2.226, abs=1e-3)
    assert d2["cell_km_lon_at_45N"] == pytest.approx(1.574, abs=1e-3)
    assert g["domains"]["ecmwf_ifs025"]["covers_italy_bbox_fully"] is True
    assert g["domains"]["ecmwf_ifs025"]["italy_coverage_fraction"] == 1.0
    c = g["common_all_domains"]
    assert c["bbox"] == [43.18, -3.94, 58.08, 20.34]
    assert c["equals_dwd_icon_d2_bbox"] is True
    assert c["italy_coverage_fraction"] == pytest.approx(0.3559, abs=1e-4)
    assert g["pairwise_intersection_km2"]["dwd_icon_d2"]["ecmwf_ifs025"] == pytest.approx(2829397.9, abs=1.0)
    assert "italia" in g["renderer_regions"] and "north" in g["renderer_regions"]
    assert g["renderer_regions"]["north"]["bbox"] == [20.0, -180.0, 85.05112878, 180.0]


def test_units_and_naming(audit):
    u = audit["units_and_naming"]
    assert u["points_hourly_fields_n"] == 52
    assert u["fm2_union_published_vars_n"] == 41
    assert u["points_to_fm2_comparable_n"] == 22
    assert u["comparable_without_conversion_n"] == 19
    assert u["comparable_with_conversion_n"] == 3
    mism = {(x["points_field"], x["fm2_var"]): x for x in u["unit_mismatches"]}
    assert set(mism) == {("windspeed_10m", "wind_speed_10m"), ("windgusts_10m", "wind_gusts_10m"),
                         ("wind_speed_850hPa", "wind_speed_850hPa")}
    assert all(x["points_unit"] == "km/h" and x["fm2_unit"] == "m/s" for x in mism.values())
    assert all(x["factor_to_fm2"] == pytest.approx(0.27777778, abs=1e-8) for x in mism.values())
    names = {(x["points_field"], x["fm2_var"]) for x in u["name_mismatches"]}
    assert names == {("relativehumidity_2m", "relative_humidity_2m"), ("weathercode", "weather_code"),
                     ("winddirection_10m", "wind_direction_10m"), ("windspeed_10m", "wind_speed_10m"),
                     ("windgusts_10m", "wind_gusts_10m")}
    assert "precipitation_cum" in u["only_in_fm2"]
    assert "rain" in u["only_in_fm2"]
    assert "precipitation_probability" in u["only_in_points_hourly"]
    # snowfall: stessa unita' fisica (mm), etichetta FM2 piu' lunga -> compatibile
    sw = [x for x in u["points_to_fm2_mapping"] if x["points_field"] == "snowfall_water_equivalent"][0]
    assert sw["units_equal"] is True and sw["raw_units_equal"] is False


def test_time_alignment(audit, audit_live):
    ta = audit["time_alignment"]
    assert ta["points_timezone"] == "Europe/Rome"
    assert ta["points_hours"] == 72
    assert ta["points_valid_times_utc_first"] == "2026-12-29T23:00Z"
    assert ta["points_valid_times_utc_last"] == "2027-01-01T22:00Z"
    assert ta["run_init_utc"] == "2026-12-29T18:00:00Z"
    tl = audit_live["time_alignment"]
    assert tl["fm2_reference_times"]["dwd_icon_eu"] == "2026-12-29T21:00:00Z"
    assert tl["fm2_reference_times"]["dwd_icon_d2"] == "2026-12-30T00:00:00Z"
    assert tl["points_72h_overlap_with_domain"]["ecmwf_ifs025"]["n"] == 24
    assert tl["points_72h_overlap_with_all_domains"] == 10


def test_live_snapshot(audit_live):
    fl = audit_live["coverage"]["fm2_live"]
    assert fl["available"] is True
    man = fl["manifests"]
    assert set(man.keys()) == set(mc.load_engine_constants(ROOT)["domains"])
    for d in ("dwd_icon_eu", "dwd_icon_d2", "ecmwf_ifs025", "ncep_gfs025", "ncep_gfs013", "dwd_icon",
              "meteofrance_arpege_world025"):
        assert man[d]["present"] is True
        assert man[d]["var_order_matches_engine"] is True
    assert man["ecmwf_ifs025"]["var_order_count"] == 41
    assert man["ncep_gfs025"]["var_order_count"] == 22
    assert man["ncep_gfs013"]["var_order_count"] == 17
    cvt = fl["common_valid_times_all_domains"]
    assert cvt["n"] == 10
    assert cvt["first"] == "2026-12-30T00:00Z" and cvt["last"] == "2026-12-31T03:00Z"
    assert fl["pairwise_common_valid_times_n"]["ecmwf_ifs025"]["dwd_icon_eu"] == 11
    assert fl["units_multi_valued"] == {}
    rend = fl["rendered"]
    assert set(rend.keys()) == {"italia", "europa", "north", "domain"}
    assert rend["north"]["projection"] == "stereographic"
    assert rend["north"]["projection_meta"]["type"] == "polar_stereographic"
    assert set(rend["north"]["domains"].keys()) == {"dwd_icon", "ecmwf_ifs025", "ncep_gfs025",
                                                    "meteofrance_arpege_world025"}
    assert set(rend["domain"]["domains"].keys()) == {"dwd_icon_eu", "dwd_icon_d2", "ncep_gfs013"}
    it_ec = rend["italia"]["domains"]["ecmwf_ifs025"]
    assert it_ec["variables_real_n"] == 31
    assert "__precip_snowlevel" in it_ec["synthetic"] and "__precip_snow_daily" in it_ec["synthetic"]
    assert "wind_direction_10m" in it_ec["missing_from_engine_published"]
    assert "freezing_level_height" in it_ec["missing_from_engine_published"]
    assert rend["italia"]["domains"]["ncep_gfs025"]["variables_real_n"] == 17
    assert rend["italia"]["domains"]["ncep_gfs013"]["variables_real_n"] == 16
    assert rend["italia"]["domains"]["meteofrance_arpege_world025"]["variables_real_n"] == 26
    # geometria + regioni live
    lr = audit_live["geometry"]["live_rendered_regions"]
    assert lr["italia"]["domains"]["dwd_icon_d2"]["grid"]["ny"] == 202
    assert lr["italia"]["domains"]["dwd_icon_d2"]["bounds"][0][0] == 43.18


def test_synthetic_snapshot_analysis():
    eng = mc.load_engine_constants(ROOT)
    snap = {
        "fetched_at": "2026-01-01T00:00:00Z",
        "manifests": {
            "dwd_icon_eu": {"branch": "fm2-dwd", "reference_time": "2026-01-01T00:00:00Z",
                            "valid_times": ["2026-01-01T00:00Z", "2026-01-01T01:00Z"],
                            "var_order": ["temperature_2m"], "bbox": {}, "grid": {}, "run_source": {}},
            "ecmwf_ifs025": {"branch": "fm2-ecmwf", "reference_time": "2026-01-01T00:00:00Z",
                             "valid_times": ["2026-01-01T00:00Z", "2026-01-01T03:00Z"],
                             "var_order": ["temperature_2m", "rain", "not_a_real_var"], "bbox": {}, "grid": {}, "run_source": {}},
        },
        "rendered": {
            "italia": {"generated_at": "2026-01-01T00:10:00Z", "bbox": {"lat_min": 36.5},
                       "domains": {
                           "dwd_icon_eu": {"variables": {"temperature_2m": "°C"}, "synthetic": [],
                                           "current_run": {"id": "x"}, "runs_n": 3, "runs": ["x"],
                                           "bounds": [[36.5, 6.5], [47.1, 18.5]], "grid": {"nx": 2, "ny": 2}},
                           "ecmwf_ifs025": {"variables": {"temperature_2m": "°C", "rain": "mm", "not_a_real_var": "x"},
                                            "synthetic": [{"name": "__pressure_geopot", "unit": "m"}],
                                            "current_run": {"id": "y"}, "runs_n": 3, "runs": ["y"],
                                            "bounds": [[36.5, 6.5], [47.0, 18.5]], "grid": {"nx": 2, "ny": 2}},
                       }},
        },
    }
    res = mc.analyse_fm2_live(snap, eng)
    assert res["available"] is True
    assert res["manifests"]["dwd_icon_eu"]["var_order_matches_engine"] is False
    assert res["manifests"]["dwd_icon_eu"]["var_order_missing_vs_engine"]
    assert res["manifests"]["ecmwf_ifs025"]["var_order_extra_vs_engine"] == ["not_a_real_var"]
    assert res["manifests"]["dwd_icon"]["present"] is False
    assert res["common_valid_times_all_domains"]["n"] == 1
    assert res["pairwise_common_valid_times_n"]["dwd_icon_eu"]["ecmwf_ifs025"] == 1
    r = res["rendered"]["italia"]["domains"]
    assert r["dwd_icon_eu"]["missing_from_engine_published"]
    assert r["ecmwf_ifs025"]["extra_vs_engine_published"] == ["not_a_real_var"]
    assert r["ecmwf_ifs025"]["synthetic"] == ["__pressure_geopot"]
    assert res["units_multi_valued"] == {}


def test_validation_status_and_determinism():
    a1 = mc.build_audit(ROOT, fm2_live=None)
    a2 = mc.build_audit(ROOT, fm2_live=None)
    s1 = json.dumps(a1, ensure_ascii=False, sort_keys=True)
    s2 = json.dumps(a2, ensure_ascii=False, sort_keys=True)
    assert s1 == s2
    states = {r["stato"] for r in a1["validation_status_14"]}
    assert states <= mc.ALLOWED_STATES
    assert "NON IMPLEMENTATO" in states
    assert "PARZIALMENTE IMPLEMENTATO" in states
    assert "BLOCCATO DA DATI MANCANTI" in states
    assert a1["schema"] == "meteorisk.model_comparison/1"
    assert a1["generated_from"]["app_version"]
    assert a1["generated_from"]["points_sha256"]


def test_cli_writes_json(tmp_path):
    out = tmp_path / "MODEL_COMPARISON.json"
    missing_snapshot = tmp_path / "snapshot_assente.json"
    rc = mc.main(["--root", str(ROOT), "--out", str(out), "--fm2-live", str(missing_snapshot)])
    assert rc == 0
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["schema"] == "meteorisk.model_comparison/1"
    assert data["coverage"]["fm2_live"]["available"] is False
    assert not out.read_bytes().startswith(b"\xef\xbb\xbf")
    assert b"\r" not in out.read_bytes()
