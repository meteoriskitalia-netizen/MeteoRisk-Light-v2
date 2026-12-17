# -*- coding: utf-8 -*-
"""Release 1.3.1.13 (BUILD 251): precisione neve nell'indice centraline.

Difetto misurato il 2026-12-17T18:10:25Z (work_live_snow/REPORT.md):
`build_index` arrotondava a 1 decimale TUTTI i campi, quindi 46 stazioni con
1-4 cm di neve al suolo diventavano 0 (102 >0 nell'indice contro 148 >0 in
latest.json) e 9 stazioni con neve fresca diventavano 1 (solo Melo 0,05 ->
0,1). Fix: snow_depth_m e fresh_snow_depth_m a 2 decimali in build_index e
validate_index; gli altri campi restano a 1 decimale.
"""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "stations"))

import fetch_stations as fs  # noqa: E402

NETWORKS = {
    "simnpr": {"name": "Rete di prova", "url": "https://example.invalid"},
}


def _latest(stations):
    return {
        "generated_at": "2026-12-17T18:10:25Z",
        "source": "test",
        "source_url": "https://example.invalid",
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "max_age_minutes": 180,
        "attribution": [
            {
                "network": "simnpr",
                "text": "Rete di prova",
                "url": "https://example.invalid",
            }
        ],
        "units": {
            "snow_depth_m": "m",
            "fresh_snow_depth_m": "m",
            "temperature_2m": "degC",
        },
        "stations": stations,
    }


def _station(sid, **values):
    base = {
        "id": sid,
        "network": "simnpr",
        "obs_time": "2026-12-17T18:00:00Z",
        "lat": 44.9,
        "lon": 10.4,
        "name": "Stazione " + sid,
    }
    base.update(values)
    return base


def test_two_decimal_fields_declared():
    assert "snow_depth_m" in fs.INDEX_TWO_DECIMAL_FIELDS
    assert "fresh_snow_depth_m" in fs.INDEX_TWO_DECIMAL_FIELDS
    assert "river_level_m" not in fs.INDEX_TWO_DECIMAL_FIELDS


@pytest.mark.parametrize(
    "value,expected",
    [
        (0.01, 0.01),
        (0.02, 0.02),
        (0.03, 0.03),
        (0.04, 0.04),
        (0.05, 0.05),
        (0.85, 0.85),
        (1.25, 1.25),
        (0.0, 0.0),
        (2.0, 2),
    ],
)
def test_snow_fields_keep_centimetres(value, expected):
    latest = _latest(
        [
            _station("snow", snow_depth_m=value, fresh_snow_depth_m=value,
                     temperature_2m=value),
        ]
    )
    index = fs.build_index(latest, NETWORKS)
    pos_snow = fs.INDEX_STATION_FIELDS.index("snow_depth_m")
    pos_fresh = fs.INDEX_STATION_FIELDS.index("fresh_snow_depth_m")
    row = index["stations"][0]
    assert row[pos_snow] == expected
    assert row[pos_fresh] == expected
    assert fs.validate_index(index, latest) == []


def test_other_fields_stay_one_decimal():
    latest = _latest([_station("s", temperature_2m=1.25, river_level_m=1.25,
                               snow_depth_m=1.25)])
    index = fs.build_index(latest, NETWORKS)
    row = index["stations"][0]
    pos = fs.INDEX_STATION_FIELDS.index
    assert row[pos("temperature_2m")] == 1.2
    assert row[pos("river_level_m")] == 1.2
    assert row[pos("snow_depth_m")] == 1.25
    assert fs.validate_index(index, latest) == []


def test_46_snow_stations_and_9_fresh_not_truncated_to_zero():
    """Riproduce il caso misurato: 46 stazioni 1-4 cm + 102 gia' >= 0.1 m =
    148 >0; 9 stazioni di neve fresca 0.01-0.05 m = 9 >0 (prima 1)."""
    stations = []
    # 46 stazioni con 0,01-0,04 m (1-4 cm): con _round1 diventavano 0.
    # Solo le prime 9 hanno neve fresca > 0 (0,01-0,05 m): con _round1
    # restava solo lo 0,05 (1 stazione su 9).
    fresh_values = [0.01, 0.02, 0.03, 0.04, 0.05, 0.01, 0.02, 0.03, 0.04]
    for i in range(46):
        stations.append(_station(
            "small-%02d" % i,
            snow_depth_m=0.01 + (i % 4) * 0.01,
            fresh_snow_depth_m=fresh_values[i] if i < 9 else 0.0,
        ))
    # 102 stazioni con neve al suolo >= 0,1 m (restavano >0 anche con _round1).
    for i in range(102):
        stations.append(_station(
            "large-%03d" % i,
            snow_depth_m=0.10 + (i % 8) * 0.10,
            fresh_snow_depth_m=0.0,
        ))
    # 6 stazioni con neve fresca 0 (solo 9 delle 15 sono >0).
    for i in range(6):
        stations.append(_station(
            "freshzero-%d" % i,
            snow_depth_m=0.0,
            fresh_snow_depth_m=0.0,
        ))
    latest = _latest(stations)
    index = fs.build_index(latest, NETWORKS)
    fields = index["station_fields"]
    pos_snow = fields.index("snow_depth_m")
    pos_fresh = fields.index("fresh_snow_depth_m")
    rows = index["stations"]
    snow_pos = sum(1 for r in rows if r[pos_snow] is not None and r[pos_snow] > 0)
    fresh_pos = sum(1 for r in rows if r[pos_fresh] is not None and r[pos_fresh] > 0)
    assert snow_pos == 148
    assert fresh_pos == 9
    assert fs.validate_index(index, latest) == []


def test_validate_index_rejects_wrong_snow_rounding():
    latest = _latest([_station("s", snow_depth_m=1.25,
                               fresh_snow_depth_m=0.03)])
    index = fs.build_index(latest, NETWORKS)
    fields = index["station_fields"]
    pos_snow = fields.index("snow_depth_m")
    pos_fresh = fields.index("fresh_snow_depth_m")
    broken = json.loads(json.dumps(index))
    broken["stations"][0][pos_snow] = 1.2   # arrotondamento vecchio
    broken["stations"][0][pos_fresh] = 0.0   # troncamento vecchio
    problems = fs.validate_index(broken, latest)
    assert any("snow_depth_m" in p for p in problems), problems
    assert any("fresh_snow_depth_m" in p for p in problems), problems


def test_real_snapshot_if_present_preserves_all_positive_snow():
    """Sul data/stations/latest.json reale (se presente) l'indice ricostruito
    NON perde nessuna stazione con neve > 0 ne' neve fresca > 0."""
    path = os.path.join(ROOT, "data", "stations", "latest.json")
    if not os.path.exists(path):
        pytest.skip("data/stations/latest.json assente in questa copia")
    latest = json.loads(open(path, encoding="utf-8").read())
    stations = latest.get("stations") or []
    if not stations:
        pytest.skip("latest.json senza stazioni")
    index = fs.build_index(latest, extra_fields=fs.INDEX_EXTRA_FIELDS)
    fields = index["station_fields"]
    pos_snow = fields.index("snow_depth_m")
    pos_fresh = fields.index("fresh_snow_depth_m")
    rows = index["stations"]
    lat_pos_snow = sum(1 for s in stations
                       if s.get("snow_depth_m") is not None and s["snow_depth_m"] > 0)
    idx_pos_snow = sum(1 for r in rows if r[pos_snow] is not None and r[pos_snow] > 0)
    lat_pos_fresh = sum(1 for s in stations
                        if s.get("fresh_snow_depth_m") is not None
                        and s["fresh_snow_depth_m"] > 0)
    idx_pos_fresh = sum(1 for r in rows if r[pos_fresh] is not None and r[pos_fresh] > 0)
    assert lat_pos_snow > 0, "nessuna stazione con neve nel campione reale"
    assert idx_pos_snow == lat_pos_snow, (idx_pos_snow, lat_pos_snow)
    assert idx_pos_fresh == lat_pos_fresh, (idx_pos_fresh, lat_pos_fresh)
    # e nessun valore positive viene arrotondato a 0
    for r, s in zip(rows, stations):
        if s.get("snow_depth_m") is not None and s["snow_depth_m"] > 0:
            assert r[pos_snow] > 0, (s.get("id"), s["snow_depth_m"], r[pos_snow])
        if s.get("fresh_snow_depth_m") is not None and s["fresh_snow_depth_m"] > 0:
            assert r[pos_fresh] > 0, (s.get("id"), s["fresh_snow_depth_m"], r[pos_fresh])
    assert fs.validate_index(index, latest) == []
