#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test delle TENDENZE PER CELLA (dvim_dt / dvil_dt / detm_dt) — 1.3.0.90.

Nessuna rete: raster sintetici con una mappa lon/lat -> pixel lineare.
Coprono:
  1) delta corretto con finestra REALE di 5 minuti;
  2) valori negativi (top che scende) e positivi (top che sale);
  3) slot precedente assente -> null + motivo, MAI 0;
  4) prodotto mancante/stale -> null + motivo;
  5) centroide fuori griglia o su pixel non valido -> null + motivo;
  6) `previous_slot_ms` e `summarize`.
"""

import math

import numpy as np

from radar_engine import cell_trends


class FakeRaster:
    """Raster minimale: 2x2 pixel, lon 10..14, lat 40..44 (1 grado/pixel)."""

    def __init__(self, values, time_ms, valid=None):
        self.data = np.asarray(values, dtype="float64")
        self.valid_mask = (np.isfinite(self.data) if valid is None
                           else np.asarray(valid, dtype=bool))
        self.rows, self.cols = self.data.shape
        self.time_ms = int(time_ms)
        self.time_iso = "slot-%d" % int(time_ms)

    def lonlat_to_pixel(self, lon, lat):
        if not (10.0 <= lon <= 14.0 and 40.0 <= lat <= 44.0):
            return -1, -1
        col = int((lon - 10.0) / 2.0)
        row = int((44.0 - lat) / 2.0)
        return min(row, self.rows - 1), min(col, self.cols - 1)


def _e(raster, stale=False):
    return {"valid_time_ms": raster.time_ms,
            "valid_time_iso": raster.time_iso,
            "stale_for_frame": bool(stale),
            "raster": raster,
            "error": None}


def test_dvim_and_detm_positive_and_negative():
    t0, t1 = 1000000, 1300000       # 5 min
    vmi = [FakeRaster([[10, 20], [30, 40]], t0),
           FakeRaster([[15, 20], [25, 50]], t1)]
    vil_prev = FakeRaster([[1.0, 2.0], [3.0, 4.0]], t0)
    vil_cur = FakeRaster([[3.0, 2.0], [1.0, 4.0]], t1)
    etm_prev = FakeRaster([[1000, 2000], [3000, 4000]], t0)
    etm_cur = FakeRaster([[1500, 1000], [3000, 5000]], t1)
    bundle = {
        "slots_ms": [t0, t1],
        "entries": {
            t0: {"vil": _e(vil_prev), "etm": _e(etm_prev)},
            t1: {"vil": _e(vil_cur), "etm": _e(etm_cur)},
        },
    }
    cand = {"last_observed_position": [11.0, 43.0], "position": [11.0, 43.0]}
    out = cell_trends.build_cell_trends(cand, t1, vmi, bundle)
    # pixel (0,0): VMI 10 -> 15 in 5 min = +1 dBZ/min
    assert out["dvim_dt"]["value"] == 1.0
    assert out["dvim_dt"]["window_min"] == 5.0
    assert out["dvim_dt"]["null_reason"] is None
    assert out["dvim_dt"]["from_slot"] == "slot-1000000"
    assert out["dvim_dt"]["to_slot"] == "slot-1300000"
    # VIL 1 -> 3 in 5 min = +0.4 kg/m2/min
    assert out["dvil_dt"]["value"] == 0.4
    # ETM 1000 -> 1500 in 5 min = +100 m/min
    assert out["detm_dt"]["value"] == 100.0

    cand2 = {"position": [13.0, 41.0]}     # pixel (1,1): VMI 40 -> 50 = +2
    out2 = cell_trends.build_cell_trends(cand2, t1, vmi, bundle)
    assert out2["dvim_dt"]["value"] == 2.0
    assert out2["dvil_dt"]["value"] == 0.0        # 4 -> 4
    assert out2["detm_dt"]["value"] == 200.0      # 4000 -> 5000

    cand3 = {"position": [13.0, 43.0]}     # pixel (0,1): ETM 2000 -> 1000
    out3 = cell_trends.build_cell_trends(cand3, t1, vmi, bundle)
    assert out3["detm_dt"]["value"] == -200.0


def test_missing_previous_slot_is_null_with_reason():
    t1 = 1300000
    vmi = [FakeRaster([[10, 20], [30, 40]], t1)]
    bundle = {"slots_ms": [t1], "entries": {}}
    out = cell_trends.build_cell_trends({"position": [11.0, 43.0]}, t1,
                                        vmi, bundle)
    assert out["dvim_dt"]["value"] is None
    assert out["dvim_dt"]["null_reason"] == "previous_frame_unavailable"
    assert out["dvil_dt"]["value"] is None
    assert out["dvil_dt"]["null_reason"] == "current_product_not_fetched"
    assert out["detm_dt"]["value"] is None


def test_stale_and_outside_pixel_are_null_with_reason():
    t0, t1 = 1000000, 1300000
    vmi = [FakeRaster([[10, 20], [30, 40]], t0),
           FakeRaster([[15, 20], [25, 50]], t1)]
    vil = FakeRaster([[1.0, 2.0], [3.0, 4.0]], t1)
    etm = FakeRaster([[1000, 2000], [3000, 4000]], t1)
    bundle = {
        "slots_ms": [t0, t1],
        "entries": {
            t0: {"vil": _e(vil, stale=True), "etm": _e(etm)},
            t1: {"vil": _e(vil), "etm": _e(etm)},
        },
    }
    out = cell_trends.build_cell_trends({"position": [11.0, 43.0]}, t1,
                                        vmi, bundle)
    assert out["dvil_dt"]["value"] is None
    assert out["dvil_dt"]["null_reason"] == "previous_stale_for_frame"

    # centroide fuori griglia: il fake raster ritorna (-1,-1)
    out2 = cell_trends.build_cell_trends({"position": [99.0, 99.0]}, t1,
                                         vmi, bundle)
    assert out2["dvim_dt"]["value"] is None
    assert out2["dvim_dt"]["null_reason"] in ("current_outside_raster",
                                              "previous_outside_raster")


def test_previous_slot_and_summary():
    bundle = {"slots_ms": [100, 200, 300]}
    assert cell_trends.previous_slot_ms(bundle, 300) == 200
    assert cell_trends.previous_slot_ms(bundle, 100) is None
    assert cell_trends.previous_slot_ms({}, 300, [
        FakeRaster([[1]], 100), FakeRaster([[1]], 200)]) == 200

    summary = cell_trends.summarize([
        {"dvim_dt": {"value": 1.0}, "dvil_dt": {"value": None,
                                                "null_reason": "x"},
         "detm_dt": {"value": 2.0}},
        {"dvim_dt": {"value": None, "null_reason": "y"},
         "dvil_dt": {"value": 0.0}, "detm_dt": {"value": None,
                                                "null_reason": "x"}},
    ])
    assert summary["candidates_total"] == 2
    assert summary["dvim_dt_present"] == 1
    assert summary["dvil_dt_present"] == 1
    assert summary["detm_dt_present"] == 1
    assert summary["dvim_dt_null_reasons"] == {"y": 1}
    assert summary["detm_dt_null_reasons"] == {"x": 1}
