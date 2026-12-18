#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test rain_intense.py (1.3.1.22): elenco aree con SRI >= 30 mm/h.

Nessuna rete: raster sintetici; il fallback fetch e' monkeypatchato.
Copre: events_from_grid (8-conn, soglia, min_pixels, ordinamento, centroide,
bbox, area), coverage_from_grid, build_from_raster (available/unavailable),
build_from_bundle (entry dal bundle, stale, raster nullo, bundle assente,
fallback fetch), scrittura e validazione di rain_intense.json in output.
"""

import json
import os
import types

import numpy as np
import pytest

from radar_engine import models
from radar_engine import output
from radar_engine import rain_intense as ri

from conftest import make_cell, make_track


def _xf(lon0, lat0, dlon=0.01, dlat=0.01):
    def fn(row, col):
        return (lon0 + col * dlon, lat0 - row * dlat)
    return fn


def _grid():
    """10x12: blob A (piccolo, max 60), blob B (grande, max 45), 1 pixel a
    29.9 (sotto soglia), 1 pixel a -9999 (fuori copertura), diagonali."""
    a = np.zeros((10, 12), dtype=np.float32)
    a[1, 2] = 60.0
    a[1, 3] = 40.0
    a[2, 3] = 35.0          # 8-conn con (1,3)
    b = np.zeros((10, 12), dtype=np.float32)
    a[7, 8] = 45.0
    a[7, 9] = 44.0
    a[8, 9] = 46.0
    a[8, 10] = 42.0
    a[6, 11] = 29.9         # sotto la soglia 30 -> non entra
    a[9, 0] = -9999.0       # sentinella
    valid = np.ones((10, 12), dtype=bool)
    valid[9, 0] = False
    return a, valid


def test_events_from_grid_components_and_ranking():
    a, valid = _grid()
    evs = ri.events_from_grid(a, valid, _xf(10.0, 45.0), 1.0,
                              threshold_mmh=30.0)
    assert len(evs) == 2
    assert [e["event_id"] for e in evs] == ["RI-01", "RI-02"]
    assert [e["rank"] for e in evs] == [1, 2]
    # il blob A ha max 60 -> primo; comprende i 3 pixel connessi (4,3 incluso)
    e1 = evs[0]
    assert e1["max_mmh"] == 60.0
    assert e1["pixels"] == 3
    assert e1["area_km2"] == 3.0
    assert e1["mean_mmh"] == round((60.0 + 40.0 + 35.0) / 3.0, 2)
    # centroid = media dei centri pixel * trasformazione
    lon = 10.0 + ((2 + 3 + 3) / 3.0) * 0.01
    lat = 45.0 - ((1 + 1 + 2) / 3.0) * 0.01
    assert abs(e1["centroid"][0] - lon) < 1e-4
    assert abs(e1["centroid"][1] - lat) < 1e-4
    # bbox del blob A: righe 1..2, col 2..3
    assert e1["bbox_lonlat"] == [round(10.0 + 2 * 0.01, 5),
                                 round(45.0 - 2 * 0.01, 5),
                                 round(10.0 + 3 * 0.01, 5),
                                 round(45.0 - 1 * 0.01, 5)]
    # blob B (4 pixel, max 46) secondo; il 29.9 e il -9999 NON entrano
    e2 = evs[1]
    assert e2["max_mmh"] == 46.0
    assert e2["pixels"] == 4
    assert e2["area_km2"] == 4.0


def test_events_from_grid_area_scaling_min_pixels_and_empty():
    a, valid = _grid()
    evs = ri.events_from_grid(a, valid, _xf(10.0, 45.0), 2.5,
                              threshold_mmh=30.0, min_pixels=2)
    assert len(evs) == 2              # blob A (3 px) e blob B (4 px) restano
    assert [e["event_id"] for e in evs] == ["RI-01", "RI-02"]
    evs3 = ri.events_from_grid(a, valid, _xf(10.0, 45.0), 2.5,
                               threshold_mmh=30.0, min_pixels=4)
    assert len(evs3) == 1 and evs3[0]["pixels"] == 4
    assert evs3[0]["event_id"] == "RI-01"
    assert evs3[0]["area_km2"] == 10.0
    # nessun pixel >= soglia: lista vuota, nessuna eccezione
    low = np.full((4, 4), 12.0, dtype=np.float32)
    assert ri.events_from_grid(low, None, _xf(10.0, 45.0), 1.0) == []
    # campo tutto NaN/sentinella: lista vuota
    bad = np.full((4, 4), -9999.0, dtype=np.float32)
    assert ri.events_from_grid(bad, None, _xf(10.0, 45.0), 1.0) == []


def test_coverage_from_grid():
    a, valid = _grid()
    cov = ri.coverage_from_grid(a, valid, threshold_mmh=30.0)
    assert cov["valid_pixels"] == 119
    assert cov["pixels_ge_threshold"] == 7
    assert cov["sri_max_mmh"] == 60.0
    cov0 = ri.coverage_from_grid(np.zeros((3, 3), dtype=np.float32), None)
    assert cov0 == {"valid_pixels": 9, "pixels_ge_threshold": 0,
                    "sri_max_mmh": 0.0}
    cov_none = ri.coverage_from_grid(
        np.full((2, 2), np.nan, dtype=np.float32), None)
    assert cov_none["valid_pixels"] == 0 and cov_none["sri_max_mmh"] is None


def _raster(a, valid, area=1.0):
    return types.SimpleNamespace(
        data=a, valid_mask=valid, pixel_area_km2=area,
        pixel_to_lonlat=_xf(10.0, 45.0))


def test_build_from_raster_and_threshold_contract():
    a, valid = _grid()
    p = ri.build_from_raster(_raster(a, valid), slot_ms=1766056200000,
                             slot_iso="2026-12-18T11:10:00Z",
                             generated_at="2026-12-18T11:15:00Z")
    assert p["schema"] == "meteorisk.rain_intense/1"
    assert p["available"] is True and p["null_reason"] is None
    assert p["threshold_mmh"] == 30.0
    assert "SCELTA INGEGNERISTICA" in p["threshold_basis"]
    assert p["label"] == "STIMA \u2014 da radar SRI, non osservato"
    assert p["unit"] == "mm/h"
    assert p["nwp_influence"] == "none"
    assert p["count"] == 2 and len(p["events"]) == 2
    assert p["coverage"]["pixels_ge_threshold"] == 7
    assert p["radar_timestamp"] == "2026-12-18T11:10:00Z"
    assert p["slot_ms"] == 1766056200000
    # JSON serializzabile (allow_nan=False come output.py)
    json.dumps(p, ensure_ascii=False, allow_nan=False)


def test_build_from_raster_zero_events_is_explicit():
    low = np.full((5, 5), 12.5, dtype=np.float32)
    p = ri.build_from_raster(_raster(low, None),
                             slot_iso="2026-12-18T11:10:00Z")
    assert p["available"] is True
    assert p["count"] == 0 and p["events"] == []
    assert p["coverage"]["sri_max_mmh"] == 12.5
    assert p["coverage"]["valid_pixels"] == 25


def test_build_from_raster_missing_is_unavailable():
    p = ri.build_from_raster(None, slot_iso="2026-12-18T11:10:00Z")
    assert p["available"] is False
    assert p["null_reason"] == "sri_raster_missing"
    assert p["events"] == [] and p["count"] == 0
    bad = types.SimpleNamespace(data=np.zeros((2, 2)), valid_mask=None)
    p2 = ri.build_from_raster(bad)  # manca pixel_to_lonlat
    assert p2["available"] is False
    assert p2["null_reason"] == "sri_georef_missing"


def _fake_bundle(entry=None, slot=1766056200000):
    b = models.EngineBundle("ok", "2026-12-18T11:15:00Z", "Radar-DPC")
    b.radar_timestamp_ms = slot
    b.radar_timestamp_iso = "2026-12-18T11:10:00Z"
    b.frames = []
    if entry is not None:
        b.dpc_bundle = {"entries": {slot: {"sri": entry}}}
    return b


def test_build_from_bundle_with_raster_entry():
    a, valid = _grid()
    entry = {"raster": _raster(a, valid), "valid_time_ms": 1766056200000,
             "valid_time_iso": "2026-12-18T11:10:00Z", "stale_for_frame": False,
             "error": None, "skew_s": 0}
    p = ri.build_from_bundle(_fake_bundle(entry))
    assert p["available"] is True
    assert p["count"] == 2
    assert p["fetch_source"] == "dpc_bundle"
    assert p["radar_timestamp"] == "2026-12-18T11:10:00Z"


def test_build_from_bundle_stale_and_missing():
    a, valid = _grid()
    stale = {"raster": _raster(a, valid), "stale_for_frame": True,
             "skew_s": 300, "valid_time_iso": "2026-12-18T11:05:00Z",
             "valid_time_ms": 1766055900000, "error": None}
    p = ri.build_from_bundle(_fake_bundle(stale))
    assert p["available"] is False
    assert p["null_reason"] == "sri_stale_for_frame:skew_s=300"
    none_ras = {"raster": None, "stale_for_frame": False, "skew_s": 0,
                "error": "not_published", "valid_time_iso": None,
                "valid_time_ms": None}
    p2 = ri.build_from_bundle(_fake_bundle(none_ras))
    assert p2["available"] is False
    assert "sri_unavailable_at_reference_slot" in p2["null_reason"]
    p3 = ri.build_from_bundle(_fake_bundle(None))
    assert p3["available"] is False
    assert p3["null_reason"] == "sri_bundle_unavailable"


def test_build_from_bundle_fallback_fetch(monkeypatch):
    a, valid = _grid()
    rd = _raster(a, valid)
    rd.time_ms = 1766056200000
    rd.time_iso = "2026-12-18T11:10:00Z"
    calls = {}

    def fake_fetch(config, product=None, max_frames=None, anchor_ms=None):
        calls.update({"product": product, "max_frames": max_frames,
                      "anchor_ms": anchor_ms})
        return ([rd], [], rd.time_ms)

    monkeypatch.setattr(ri.fetch, "fetch_frames", fake_fetch)
    b = _fake_bundle(None)
    p = ri.build_from_bundle(b, config={"source": {"period_s": 300}},
                             clock=None)
    assert calls == {"product": "SRI", "max_frames": 1, "anchor_ms": None}
    assert p["available"] is True
    assert p["fetch_source"] == "fetch_frames_fallback"
    assert p["count"] == 2
    assert p["radar_timestamp"] == "2026-12-18T11:10:00Z"

    def boom(*args, **kwargs):
        raise RuntimeError("rete giu")

    monkeypatch.setattr(ri.fetch, "fetch_frames", boom)
    warns = []
    p2 = ri.build_from_bundle(_fake_bundle(None), config={"source": {}},
                              warnings=warns)
    assert p2["available"] is False
    assert p2["null_reason"] == "sri_fetch_failed:RuntimeError"
    assert any("rain_intense: SRI fetch failed" in w for w in warns)


def test_build_from_bundle_never_raises_on_bad_raster():
    bad_ras = types.SimpleNamespace(data=np.zeros((3, 3)),
                                    valid_mask=None,
                                    pixel_area_km2=1.0,
                                    pixel_to_lonlat=lambda r, c: (1 / 0, 0))
    entry = {"raster": bad_ras, "stale_for_frame": False, "skew_s": 0,
             "valid_time_ms": 1766056200000,
             "valid_time_iso": "2026-12-18T11:10:00Z", "error": None}
    p = ri.build_from_bundle(_fake_bundle(entry))
    # il transform che solleva viene scartato per componente -> 0 eventi
    assert p["available"] is True and p["count"] == 0
    assert p["coverage"]["sri_max_mmh"] == 0.0


def test_output_writes_and_validates_rain_intense(tmp_path):
    c1 = make_cell(12.0, 41.0, 1_777_027_200_000, area_km2=150,
                   max_dbz=42, cell_id="c1")
    c2 = make_cell(12.1, 41.0, 1_777_027_500_000, area_km2=160,
                   max_dbz=44, cell_id="c2")
    tr = make_track([c1, c2], 1)
    tr.tracking_confidence = "low"
    b = models.EngineBundle("ok", "2026-12-18T11:15:00Z", output.SOURCE_LABEL)
    b.radar_timestamp_iso = c2.timestamp_iso
    b.radar_timestamp_ms = c2.timestamp_ms
    b.frames = []
    b.cells_by_frame = [[c1], [c2]]
    b.tracks = [tr]
    a, valid = _grid()
    b.rain_intense = ri.build_from_raster(
        _raster(a, valid), slot_iso="2026-12-18T11:10:00Z",
        generated_at="2026-12-18T11:15:00Z")
    out_dir = str(tmp_path / "radar")
    paths = output.write_outputs(b, out_dir, engine_meta={"phase": 1})
    assert "rain_intense.json" in paths
    with open(paths["rain_intense.json"], encoding="utf-8") as fh:
        doc = json.load(fh)
    assert doc["schema"] == "meteorisk.rain_intense/1"
    assert doc["count"] == 2
    errors = output.validate_outputs(out_dir)
    assert errors == []
    # payload mancante -> il file non viene scritto (nessun file inventato)
    b2 = models.EngineBundle("ok", "2026-12-18T11:15:00Z", output.SOURCE_LABEL)
    b2.radar_timestamp_iso = c2.timestamp_iso
    b2.radar_timestamp_ms = c2.timestamp_ms
    b2.frames = []
    b2.cells_by_frame = [[c1], [c2]]
    b2.tracks = [tr]
    out2 = str(tmp_path / "radar2")
    paths2 = output.write_outputs(b2, out2, engine_meta={"phase": 1})
    assert "rain_intense.json" not in paths2
    assert not os.path.exists(os.path.join(out2, "rain_intense.json"))


def test_validate_outputs_rejects_bad_rain_intense(tmp_path):
    c1 = make_cell(12.0, 41.0, 1_777_027_200_000, area_km2=150,
                   max_dbz=42, cell_id="c1")
    b = models.EngineBundle("ok", "2026-12-18T11:15:00Z", output.SOURCE_LABEL)
    b.radar_timestamp_iso = c1.timestamp_iso
    b.radar_timestamp_ms = c1.timestamp_ms
    b.frames = []
    b.cells_by_frame = [[c1]]
    b.tracks = []
    b.rain_intense = {"schema": "wrong", "events": "nope"}
    out_dir = str(tmp_path / "radar")
    output.write_outputs(b, out_dir, engine_meta={"phase": 1})
    errors = output.validate_outputs(out_dir)
    assert any("rain_intense.json" in e for e in errors)


def test_build_from_file_live_style_tif(tmp_path):
    """CLI helper: un GeoTIFF SRI sintetico -> payload con eventi reali."""
    from conftest import write_synthetic_tif, DEFAULT_TRANSFORM
    arr = np.zeros((20, 20), dtype=np.float32)
    arr[5:7, 5:7] = 42.0
    arr[15, 15] = 31.0
    arr[0, 0] = -9999.0
    tif = write_synthetic_tif(str(tmp_path / "18-12-2026-11-10.tif"), arr,
                              transform=DEFAULT_TRANSFORM)
    p = ri.build_from_file(tif, threshold_mmh=30.0)
    assert p["available"] is True
    assert p["count"] == 2
    assert p["slot_iso"] == "2026-12-18T11:10:00Z"
    assert p["events"][0]["max_mmh"] == 42.0
    assert p["events"][0]["pixels"] == 4
    assert p["events"][1]["max_mmh"] == 31.0
    # coordinate finite entro il dominio del raster DPC (trasformazione reale)
    lon, lat = p["events"][0]["centroid"]
    assert 0.0 <= lon <= 25.0 and 30.0 <= lat <= 50.0
    assert p["fetch_source"] == "cli_sri_file"
