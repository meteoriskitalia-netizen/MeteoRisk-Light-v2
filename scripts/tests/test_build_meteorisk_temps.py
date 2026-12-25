# -*- coding: utf-8 -*-
"""Coerenza temperature fra meteorisk-provinces.json e weekly/simple_hourly.

Fase 1 Simple (B2): `day_summary` deve prendere temp_max/temp_min dalla STESSA
metrica oraria di `build_weekly.py`/`build_simple_hourly.py` (max/min di
`temperature_2m` sulle 24 ore locali del giorno, 1 decimale), non piu' dagli
array daily `temperature_2m_max/min` di Open-Meteo (metrica diversa: misurati
51/321 tmin e 10/321 tmax con scarto > 0,1 C, massimo 1,0 C).
"""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_meteorisk_dataset as bmd  # noqa: E402


def _hourly(temps, extra=None):
    n = len(temps)
    h = {
        "temperature_2m": list(temps),
        "weathercode": [0] * n,
        "precipitation": [0.0] * n,
        "relativehumidity_2m": [60.0] * n,
        "pressure_msl": [1015.0] * n,
        "precipitation_probability": [0] * n,
        "windspeed_10m": [5.0] * n,
        "windspeed_100m": [10.0] * n,
        "windgusts_10m": [20.0] * n,
        "showers": [0.0] * n,
        "cape": [0.0] * n,
        "freezing_level_height": [2500.0] * n,
    }
    if extra:
        h.update(extra)
    return h


def _daily():
    # Valori daily DELIBERATAMENTE diversi dalla serie oraria: se day_summary
    # li usasse ancora, i test sotto fallirebbero.
    return {
        "temperature_2m_max": [99.9, 88.8, 77.7],
        "temperature_2m_min": [-50.0, -40.0, -30.0],
        "precipitation_sum": [1.0, 2.0, 3.0],
        "precipitation_probability_max": [10, 20, 30],
        "windspeed_10m_max": [12.0, 13.0, 14.0],
    }


def test_temp_max_min_come_da_serie_oraria_e_non_da_daily():
    day0 = [10.0] * 24
    day0[5] = 4.25
    day0[14] = 18.75
    hourly = _hourly(day0 + [11.0] * 24 + [12.0] * 24)
    out = bmd.day_summary(hourly, _daily(), 0, "2026-12-26")
    assert out["temp_max"] == 18.8, out["temp_max"]
    assert out["temp_min"] == 4.2, out["temp_min"]
    # gli altri campi restano presi dal daily / collapse come prima
    assert out["precip_sum"] == 1.0
    assert out["prob_max"] == 10
    assert out["wind_max"] == 12.0


def test_ogni_giorno_usa_le_proprie_24_ore_locali():
    t = []
    for d, base in enumerate((10.0, 20.0, 30.0)):
        day = [base] * 24
        day[3] = base - 2.5
        day[15] = base + 4.5
        t.extend(day)
    hourly = _hourly(t)
    daily = _daily()
    for d in range(3):
        out = bmd.day_summary(hourly, daily, d, "2026-12-2%d" % (6 + d))
        assert out["temp_max"] == pytest.approx((10.0, 20.0, 30.0)[d] + 4.5, abs=1e-9)
        assert out["temp_min"] == pytest.approx((10.0, 20.0, 30.0)[d] - 2.5, abs=1e-9)


def test_arrotondamento_a_1_decimale_come_weekly():
    # 6,25 -> 6,2/6.2 con il round Python usato anche da build_weekly._num(v,1)
    t = [6.25, 6.34, 5.5] + [7.0] * 21
    hourly = _hourly(t)
    out = bmd.day_summary(hourly, _daily(), 0, "2026-12-26")
    assert out["temp_max"] == round(7.0, 1)
    assert out["temp_min"] == round(5.5, 1)


def test_buchi_null_non_diventano_zero_e_giorno_tutto_null_resta_none():
    t = [None] * 24 + [None] * 24
    t[2] = 3.0
    t[9] = None
    t[21] = 9.5
    hourly = _hourly(t + [1.0] * 24)
    out0 = bmd.day_summary(hourly, _daily(), 0, "2026-12-26")
    assert out0["temp_max"] == 9.5
    assert out0["temp_min"] == 3.0
    out1 = bmd.day_summary(hourly, _daily(), 1, "2026-12-27")
    assert out1["temp_max"] is None
    assert out1["temp_min"] is None


def test_serie_oraria_mancante_non_fa_fallback_al_daily():
    hourly = _hourly([10.0] * 72)
    hourly.pop("temperature_2m")
    out = bmd.day_summary(hourly, _daily(), 0, "2026-12-26")
    assert out["temp_max"] is None
    assert out["temp_min"] is None
