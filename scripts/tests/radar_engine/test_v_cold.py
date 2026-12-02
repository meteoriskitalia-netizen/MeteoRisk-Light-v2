# -*- coding: utf-8 -*-
"""Test 1.3.0.93 — V_cold (volume >=40/45 dBZ nello strato 0..-20 C).

Copertura per contratto:
  - formula V_cold = somma_h N_h * 1 km2 * 1 km, con N_h pixel >= soglia;
  - VIL_cold mass-weighted = 3.44e-6 * somma_h Z_lin^(4/7) * dh;
  - livelli nello strato [H0, H-20] e bordo non campionato dichiarato;
  - sentinelle DPC -9999 (fuori copertura) e -9998 (in copertura, senza eco);
  - null SEMPRE con motivo: thermal_levels_missing, cappi_levels_lt_4,
    no_levels_in_mixed_layer, h0_above_10km, no_cappi_coverage_in_window;
  - trend fra run: valore, finestra reale, match per track/posizione e motivi.
"""
import math

import numpy as np
import pytest

from radar_engine import v_cold as vc


def _levels(dbz=50.0, shape=(3, 3), heights=range(1, 11)):
    return [(float(h), np.full(shape, float(dbz))) for h in heights]


def test_constants_match_contract():
    assert vc.V_COLD_THRESHOLDS_DBZ == (40.0, 45.0)
    assert vc.VIL_COEFF == pytest.approx(3.44e-6)
    assert vc.VIL_EXPONENT == pytest.approx(4.0 / 7.0)
    assert vc.V_COLD_DH_M == 1000.0
    assert vc.V_COLD_MIN_CAPPI_LEVELS == 4


def test_v_cold_counts_levels_in_layer_and_exact_volume():
    out = vc.compute_v_cold(_levels(50.0), h0_km=3.0, h20_km=5.5)
    assert out["null_reason"] is None
    assert out["levels_in_layer"] == [3.0, 4.0, 5.0]
    assert out["levels_in_layer_count"] == 3
    # 9 pixel * 3 livelli * 1 km3 (griglia 1 km, dh 1 km)
    assert out["v_cold_40_km3"]["value"] == pytest.approx(27.0)
    assert out["v_cold_45_km3"]["value"] == pytest.approx(27.0)
    assert out["v_cold_40_km3"]["pixels_ge"] == 27
    assert out["v_cold_40_km3"]["levels_in_layer"] == [3.0, 4.0, 5.0]
    assert out["coverage_region"] == "window"
    assert out["layer_thickness_km"] == 2.5
    assert out["sampled_thickness_km"] == 3.0
    assert out["sampled_fraction"] == pytest.approx(1.0)  # cap a 1
    assert out["layer_truncated_below_km"] == pytest.approx(0.0)
    assert out["layer_truncated_above_km"] == pytest.approx(0.5)


def test_vil_cold_is_mass_weighted_greene_clark():
    out = vc.compute_v_cold(_levels(50.0), h0_km=3.0, h20_km=5.5)
    z = 10.0 ** (50.0 / 10.0)
    expected = vc.VIL_COEFF * 3 * (z ** vc.VIL_EXPONENT) * 1000.0
    assert out["vil_cold_kg_m2"]["value"] == pytest.approx(expected)
    assert out["vil_cold_kg_m2"]["mean_kg_m2"] == pytest.approx(
        round(expected, 4))
    assert out["vil_cold_kg_m2"]["max_kg_m2"] == pytest.approx(expected)
    assert out["vil_cold_kg_m2"]["pixels"] == 9


def test_threshold_40_and_45_are_distinct():
    out = vc.compute_v_cold(_levels(42.0), h0_km=3.0, h20_km=5.0)
    assert out["v_cold_40_km3"]["value"] == pytest.approx(27.0)
    # 42 dBZ < 45: zero MISURATO (copertura presente), non null
    assert out["v_cold_45_km3"]["value"] == pytest.approx(0.0)
    assert out["v_cold_45_km3"]["null_reason"] is None
    assert out["v_cold_45_km3"]["pixels_ge"] == 0


def test_cell_mask_restricts_volume():
    mask = np.zeros((4, 4), dtype=bool)
    mask[1:3, 1:3] = True
    out = vc.compute_v_cold(_levels(50.0, shape=(4, 4)),
                            h0_km=3.0, h20_km=5.0, mask=mask)
    assert out["coverage_region"] == "cell_mask"
    assert out["window_pixels"] == 4
    assert out["v_cold_40_km3"]["value"] == pytest.approx(12.0)
    assert out["vil_cold_kg_m2"]["pixels"] == 4


def test_no_echo_sentinel_is_real_zero_not_null():
    # 10 livelli (gate >=4), ma nello strato 3..5 km non c'e' eco.
    levels = _levels(50.0, shape=(2, 2))
    levels = [(h, np.full((2, 2), vc.DPC_NODATA_NO_ECHO)
               if h in (3.0, 4.0, 5.0) else g) for h, g in levels]
    out = vc.compute_v_cold(levels, h0_km=3.0, h20_km=5.0)
    assert out["null_reason"] is None
    assert out["v_cold_40_km3"]["value"] == pytest.approx(0.0)
    assert out["v_cold_40_km3"]["null_reason"] is None
    assert out["vil_cold_kg_m2"]["value"] == pytest.approx(0.0)
    assert out["echo_pixels"] == 0
    assert out["pixels_in_coverage"] == 4 * 3      # -9998 conta come coperto


def test_out_of_coverage_is_null_not_zero():
    # 10 livelli, ma nello strato 3..5 km nessuno e' in copertura.
    levels = [(float(h), np.full((2, 2),
                                 vc.DPC_NODATA_OUT_OF_COVERAGE)
               if h in (3, 4, 5) else np.full((2, 2), 50.0))
              for h in range(1, 11)]
    out = vc.compute_v_cold(levels, h0_km=3.0, h20_km=5.0)
    assert out["v_cold_40_km3"]["value"] is None
    assert out["v_cold_40_km3"]["null_reason"] == "no_cappi_coverage_in_window"
    assert out["null_reason"] == "no_cappi_coverage_in_window"
    assert out["coverage_region"] == "window"
    # La geometria dello strato resta pubblicata anche senza copertura.
    assert out["levels_in_layer"] == [3.0, 4.0, 5.0]
    assert out["layer_thickness_km"] == pytest.approx(2.0)
    assert out["sampled_thickness_km"] == pytest.approx(3.0)


def test_partial_coverage_is_declared():
    levels = [(float(h),
               np.full((2, 2), vc.DPC_NODATA_OUT_OF_COVERAGE)
               if h == 3 else np.full((2, 2), 50.0))
              for h in range(1, 11)]
    out = vc.compute_v_cold(levels, h0_km=3.0, h20_km=5.0)
    assert out["v_cold_40_km3"]["value"] == pytest.approx(8.0)
    assert out["v_cold_40_km3"]["partial_coverage"] is True
    assert out["partial_coverage_pixels"] == 4
    assert out["levels_with_coverage"] == [4.0, 5.0]


def test_missing_thermal_levels_are_null_with_reason():
    out = vc.compute_v_cold(_levels(50.0), h0_km=None, h20_km=None)
    assert out["null_reason"] == "thermal_levels_missing"
    for key in ("v_cold_40_km3", "v_cold_45_km3", "vil_cold_kg_m2",
                "h0_km", "h_minus20_km"):
        assert out[key]["value"] is None
        assert out[key]["null_reason"] == "thermal_levels_missing"


def test_h0_above_10km_is_null_with_reason():
    out = vc.compute_v_cold(_levels(50.0), h0_km=10.5, h20_km=12.0)
    assert out["null_reason"] == "h0_above_10km"
    assert out["v_cold_40_km3"]["null_reason"] == "h0_above_10km"
    # la quota e' pubblicata (non e' un dato mancante): il motivo e' l'assenza
    # di livelli CAPPI dentro lo strato.
    assert out["h0_km"]["value"] == pytest.approx(10.5)


def test_fewer_than_four_cappi_is_null_with_reason():
    out = vc.compute_v_cold(_levels(50.0, heights=(3, 4, 5)),
                            h0_km=3.0, h20_km=5.0)
    assert out["null_reason"] == "cappi_levels_lt_4"
    assert out["v_cold_40_km3"]["null_reason"] == "cappi_levels_lt_4"


def test_invalid_thermal_levels_are_declared():
    out = vc.compute_v_cold(_levels(50.0), h0_km=5.0, h20_km=5.0)
    assert out["null_reason"] == "thermal_levels_invalid"
    out2 = vc.compute_v_cold(_levels(50.0), h0_km=-1.0, h20_km=5.0)
    assert out2["null_reason"] == "thermal_levels_invalid"


def test_no_cappi_level_inside_layer():
    out = vc.compute_v_cold(_levels(50.0, heights=(1, 2, 3, 4)),
                            h0_km=5.0, h20_km=6.0)
    assert out["null_reason"] == "no_levels_in_mixed_layer"
    assert out["v_cold_40_km3"]["null_reason"] == "no_levels_in_mixed_layer"
    assert out["levels_in_layer"] == []


def test_layer_truncation_is_declared():
    out = vc.compute_v_cold(_levels(50.0), h0_km=0.5, h20_km=10.5)
    assert out["levels_in_layer"] == [float(h) for h in range(1, 11)]
    assert out["layer_truncated_below_km"] == pytest.approx(0.5)
    assert out["layer_truncated_above_km"] == pytest.approx(0.5)
    assert out["sampled_fraction"] == pytest.approx(1.0)


def test_hail_layer_and_combine_expose_v_cold():
    from radar_engine import severe_stack as ss
    levels = _levels(50.0, shape=(2, 2))
    hail = ss.hail_layer(levels, h0_m=3000.0, h20_m=5500.0,
                         h0_source="open-meteo freezing_level_height (ASL)",
                         h20_source="interpolazione -20 C sul profilo T")
    assert "v_cold" in hail
    assert hail["v_cold"]["v_cold_40_km3"]["value"] == pytest.approx(12.0)
    assert hail["v_cold"]["h0_km"]["source"].startswith("open-meteo")
    combined = ss.combine(hail=hail)
    assert combined["v_cold"] is hail["v_cold"]


# ---------------------------------------------------------------------------
# Trend
# ---------------------------------------------------------------------------
def test_trend_field_exact_value():
    out = vc.trend_field(30.0, 20.0, 5.0,
                         from_slot="2026-12-02T08:30:00Z",
                         to_slot="2026-12-02T08:35:00Z")
    assert out["value"] == pytest.approx(2.0)
    assert out["unit"] == "km3/min"
    assert out["window_min"] == pytest.approx(5.0)
    assert out["from_value"] == pytest.approx(20.0)
    assert out["to_value"] == pytest.approx(30.0)


def test_trend_never_zero_for_missing_inputs():
    assert vc.trend_field(None, 20.0, 5.0)["value"] is None
    assert vc.trend_field(30.0, None, 5.0)["value"] is None
    assert vc.trend_field(30.0, 20.0, None)["value"] is None
    assert vc.trend_field(30.0, 20.0, 0.0)["value"] is None
    assert vc.trend_field(30.0, 20.0, 0.0)["null_reason"] == \
        "non_positive_window"
    assert vc.trend_field(30.0, None, 5.0)["null_reason"] == \
        "previous_v_cold_missing"


def _structure(value=30.0, lon=12.0, lat=45.0, ts="2026-12-02T08:35:00Z",
               track_id=7):
    return {
        "track_id": track_id, "track_type": "cell", "position": [lon, lat],
        "last_seen": ts,
        "v_cold": {"v_cold_40_km3": {"value": value, "null_reason": None}},
    }


def test_attach_trends_matches_previous_structure():
    cur = _structure(30.0)
    prev = _structure(20.0, lon=12.01, lat=45.01,
                      ts="2026-12-02T08:30:00Z")
    summary = vc.attach_trends([cur], {"structures": [prev]})
    trend = cur["v_cold_trend_km3_min"]
    assert trend["value"] == pytest.approx(2.0)
    assert trend["window_min"] == pytest.approx(5.0)
    assert trend["same_track_id"] is True
    assert cur["v_cold"]["v_cold_trend_km3_min"] is trend
    assert summary["present"] == 1


def test_attach_trends_without_previous_is_null_with_reason():
    cur = _structure(30.0)
    summary = vc.attach_trends([cur], None)
    trend = cur["v_cold_trend_km3_min"]
    assert trend["value"] is None
    assert trend["null_reason"] == "previous_structures_unavailable"
    assert summary["present"] == 0


def test_attach_trends_far_previous_is_not_used():
    cur = _structure(30.0)
    prev = _structure(20.0, lon=13.0, lat=46.0,
                      ts="2026-12-02T08:30:00Z")
    vc.attach_trends([cur], {"structures": [prev]})
    trend = cur["v_cold_trend_km3_min"]
    assert trend["value"] is None
    assert trend["null_reason"] == "no_previous_structure_within_radius"


def test_attach_trends_stale_previous_is_not_used():
    cur = _structure(30.0)
    prev = _structure(20.0, ts="2026-12-02T07:00:00Z")
    vc.attach_trends([cur], {"structures": [prev]}, max_age_min=30.0)
    assert cur["v_cold_trend_km3_min"]["null_reason"] == \
        "no_previous_structure_within_radius"


def test_output_summary_counts_v_cold():
    from radar_engine import output

    class _B(object):
        convective_structures = [
            {"v_cold": {
                "v_cold_40_km3": {"value": 12.0, "null_reason": None},
                "v_cold_45_km3": {"value": 0.0, "null_reason": None},
                "vil_cold_kg_m2": {"value": 3.0, "null_reason": None},
                "h0_km": {"value": 3.0, "null_reason": None},
                "h_minus20_km": {"value": 5.5, "null_reason": None},
                "levels_in_layer": [3.0, 4.0, 5.0],
                "null_reason": None},
             "v_cold_trend_km3_min": {"value": 0.4, "null_reason": None}},
            {"v_cold": {
                "v_cold_40_km3": {"value": None,
                                  "null_reason": "thermal_levels_missing"},
                "v_cold_45_km3": {"value": None,
                                  "null_reason": "thermal_levels_missing"},
                "vil_cold_kg_m2": {"value": None,
                                   "null_reason": "thermal_levels_missing"},
                "h0_km": {"value": None, "null_reason": "thermal_levels_missing"},
                "h_minus20_km": {"value": None,
                                 "null_reason": "thermal_levels_missing"},
                "levels_in_layer": [], "null_reason": "thermal_levels_missing"},
             "v_cold_trend_km3_min": {
                 "value": None, "null_reason": "previous_structures_unavailable"}},
        ]

    summary = output._v_cold_summary(_B())
    assert summary["structures_total"] == 2
    assert summary["v_cold_40_present"] == 1
    assert summary["v_cold_40_max_km3"] == pytest.approx(12.0)
    assert summary["vil_cold_max_kg_m2"] == pytest.approx(3.0)
    assert summary["v_cold_40_null_reasons"] == {
        "thermal_levels_missing": 1}
    assert summary["v_cold_trend_present"] == 1
    assert summary["levels_in_layer_counts"] == {"3": 1, "0": 1}


def test_flatten_keeps_real_zero():
    block = {
        "v_cold_40_km3": {"value": 0.0, "null_reason": None},
        "v_cold_45_km3": {"value": None, "null_reason": "x"},
        "vil_cold_kg_m2": {"value": 0.0, "null_reason": None},
        "h0_km": {"value": 2.0, "null_reason": None},
        "h_minus20_km": {"value": 5.0, "null_reason": None},
        "levels_in_layer": [3.0, 4.0],
        "null_reason": None,
        "source": vc.V_COLD_SOURCE,
    }
    flat = vc.flatten(block)
    assert flat["v_cold_40_km3"] == 0.0
    assert flat["vil_cold_kg_m2"] == 0.0
    assert flat["v_cold_45_km3"] is None
    assert flat["levels_in_layer"] == [3.0, 4.0]
    assert flat["v_cold_null_reason"] is None
