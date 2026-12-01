# -*- coding: utf-8 -*-
"""Cache del file NWP dei 257 punti (nowcast_field): un parse per processo."""

import json
import os

import numpy as np
import pytest

from radar_engine import nowcast_field as nf


@pytest.fixture(autouse=True)
def _reset_caches():
    nf._POINTS_DOC_CACHE.update(key=None, doc=None, loads=0)
    nf._POINTS_TABLE_CACHE.clear()
    nf._GRID_LONLAT_CACHE.clear()
    nf._GRID_NEIGHBOURS_CACHE.clear()
    yield
    nf._POINTS_DOC_CACHE.update(key=None, doc=None, loads=0)
    nf._POINTS_TABLE_CACHE.clear()
    nf._GRID_LONLAT_CACHE.clear()
    nf._GRID_NEIGHBOURS_CACHE.clear()


def _write_points(path, temps=(1.0, 2.0, 3.0), ncells=12):
    points = []
    for i in range(ncells):
        lat = 38.0 + (i % 4) * 2.0
        lon = 8.0 + (i // 4) * 2.0
        points.append({
            "lat": lat, "lon": lon,
            "models": {"best_match": {"hourly": {
                "temperature_2m": list(temps),
                "cloud_cover": [0, 50, 100][:len(temps)],
                "wind_speed_850hPa": [10.0] * len(temps),
                "wind_direction_850hPa": [270.0] * len(temps),
            }}},
        })
    doc = {"day0": "2026-12-01", "points": points}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    return doc


def _grid(width=16, height=16, res=20000.0):
    from rasterio.transform import from_origin
    bounds = [1200000.0, 4900000.0, 1520000.0, 5220000.0]
    return {"crs": "EPSG:3857", "bounds": bounds, "width": width,
            "height": height, "resolution_m": res,
            "dst_transform": from_origin(bounds[0], bounds[3], res, res)}


def _cfg(path):
    return {"nowcast_snow": {"enabled": True, "threshold_c": 1.5,
                             "t2m_path": path}}


def test_document_parsed_once_for_all_leads(tmp_path):
    path = str(tmp_path / "points.json")
    _write_points(path)
    cfg = _cfg(path)
    for _ in range(18):
        table, err = nf._hourly_table(cfg, "temperature_2m",
                                      fallback="ecmwf_ifs")
        assert err is None and table is not None
    assert nf._POINTS_DOC_CACHE["loads"] == 1
    assert nf._POINTS_DOC_CACHE["key"] is not None


def test_hour_column_clamps_like_previous_code(tmp_path):
    path = str(tmp_path / "points.json")
    _write_points(path, temps=(1.0, 2.0))
    cfg = _cfg(path)
    table, _ = nf._hourly_table(cfg, "temperature_2m")
    vals, _lats, _lons = nf._hour_column(table, 99)
    assert np.allclose(vals, 2.0)
    vals0, _lats, _lons = nf._hour_column(table, -5)
    assert np.allclose(vals0, 1.0)


def test_t2m_field_same_cache_one_parse_two_hours(tmp_path):
    path = str(tmp_path / "points.json")
    _write_points(path, temps=tuple(float(i) for i in range(24)))
    cfg = _cfg(path)
    grid = _grid()
    f1, m1 = nf._load_t2m_field(cfg, 1796116500000, grid)  # 09:15 UTC
    f2, m2 = nf._load_t2m_field(cfg, 1796123700000, grid)  # 11:15 UTC
    assert f1 is not None and f2 is not None
    assert m1["hour_index"] == 9
    assert m2["hour_index"] == 11
    assert nf._POINTS_DOC_CACHE["loads"] == 1
    assert f1.shape == (grid["height"], grid["width"])
    assert np.isfinite(f1).any()
    # la temperatura cambia con l'ora: non e' lo stesso campo
    assert not np.allclose(f1, f2, equal_nan=True)


def test_file_change_invalidates_cache(tmp_path):
    path = str(tmp_path / "points.json")
    _write_points(path, temps=(1.0, 2.0, 3.0))
    cfg = _cfg(path)
    table, _ = nf._hourly_table(cfg, "temperature_2m")
    assert table is not None
    _write_points(path, temps=(5.0, 6.0, 7.0, 8.0))
    os.utime(path, None)
    table2, _ = nf._hourly_table(cfg, "temperature_2m")
    assert nf._POINTS_DOC_CACHE["loads"] == 2
    vals, _lats, _lons = nf._hour_column(table2, 0)
    assert np.allclose(vals, 5.0)


def test_missing_file_returns_declared_reason(tmp_path):
    cfg = _cfg(str(tmp_path / "missing.json"))
    field, reason = nf._load_t2m_field(cfg, 1796116500000, _grid())
    assert field is None
    assert reason.startswith("points_load_error:")
