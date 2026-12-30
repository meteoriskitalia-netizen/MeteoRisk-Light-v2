#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test del modulo profilo verticale neve e fase (Intervento 10, sezione 10).

Copre, senza rete:
- Stull 2011 (valori di riferimento, limiti di validita', RH/T mancanti);
- RH da T/Td (Magnus) e suo inverso;
- geopotenziale -> quota geometrica;
- costruzione del profilo: filtro dei livelli sotto il suolo, ordinamento,
  Tw derivato da RH o da Td, livelli senza temperatura scartati;
- attraversate dello zero e zero termico (anche con warm nose);
- strati caldi / warm nose (base, sommita', spessore, T massima, caso parziale);
- classificazione della fase: neve certa, neve provvisoria (profilo assente),
  mista, pioggia, incerta per warm nose, incerta per conflitto col modello,
  incerta per umidita' mancante, asciutto;
- lettura di un punto/orario dal dataset reale (se presente) e CLI.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent  # radice del repo
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from quality import snow_profile as sp  # noqa: E402

POINTS = ROOT / "data" / "latest" / "meteorisk-points.json"


# --------------------------------------------------------------------------- #
# Fisica
# --------------------------------------------------------------------------- #
def test_stull_reference_values():
    # Stull 2011: T=20 C, RH=50% -> Tw ~ 13.7 C (esempio del paper)
    assert sp.stull_wet_bulb(20.0, 50.0) == pytest.approx(13.699, abs=0.01)
    assert sp.stull_wet_bulb(10.0, 80.0) == pytest.approx(7.929, abs=0.02)
    assert sp.stull_wet_bulb(0.0, 50.0) == pytest.approx(-3.498, abs=0.01)
    assert sp.stull_wet_bulb(-10.0, 90.0) == pytest.approx(-10.781, abs=0.02)
    assert sp.stull_wet_bulb(30.0, 30.0) == pytest.approx(18.369, abs=0.02)
    # Tw resta sotto T (la formula di Stull ha errore fino a ~+0,65 C: a RH=100
    # puo' superare T di ~0,01 C; qui la tolleranza e' 0,05 C)
    for t in (-15.0, 0.0, 5.0, 20.0):
        for rh in (10.0, 50.0, 90.0, 100.0):
            assert sp.stull_wet_bulb(t, rh) <= t + 0.05


def test_stull_missing_and_clamp():
    assert sp.stull_wet_bulb(None, 50.0) is None
    assert sp.stull_wet_bulb(10.0, None) is None
    assert sp.stull_wet_bulb(float("nan"), 50.0) is None
    # RH limitata a [0, 100]: 150 equivale a 100
    assert sp.stull_wet_bulb(10.0, 150.0) == pytest.approx(sp.stull_wet_bulb(10.0, 100.0))
    assert sp.stull_wet_bulb(10.0, -5.0) == pytest.approx(sp.stull_wet_bulb(10.0, 0.0))


def test_stull_validity_range():
    assert sp.stull_in_range(20.0, 50.0) is True
    assert sp.stull_in_range(-20.0, 5.0) is True
    assert sp.stull_in_range(0.0, 99.0) is True
    assert sp.stull_in_range(0.0, 100.0) is False   # RH > 99%
    assert sp.stull_in_range(0.0, 4.0) is False     # RH < 5%
    assert sp.stull_in_range(-21.0, 50.0) is False  # T < -20 C
    assert sp.stull_in_range(51.0, 50.0) is False   # T > 50 C
    assert sp.stull_in_range(None, 50.0) is False


def test_humidity_dewpoint_roundtrip():
    rh = sp.relative_humidity_from_dewpoint(10.0, 5.0)
    assert rh == pytest.approx(71.088, abs=0.05)
    td = sp.dew_point_from_rh(10.0, rh)
    assert td == pytest.approx(5.0, abs=1e-6)
    assert sp.relative_humidity_from_dewpoint(5.0, 5.0) == pytest.approx(100.0, abs=1e-6)
    assert sp.relative_humidity_from_dewpoint(None, 5.0) is None
    assert sp.dew_point_from_rh(10.0, None) is None
    assert sp.dew_point_from_rh(10.0, 0.0) is None


def test_geopotential_to_geometric():
    # formula del client geoToMetres: H = R*G/(1.00122*R - G), R=6371000
    r = 6371000.0
    g = 5000.0
    assert sp.geopotential_to_geometric_m(g) == pytest.approx(r * g / (1.00122 * r - g))
    assert sp.geopotential_to_geometric_m(1500.0) == pytest.approx(
        r * 1500.0 / (1.00122 * r - 1500.0))
    assert sp.geopotential_to_geometric_m(1500.0) == pytest.approx(1498.525, abs=0.01)
    assert sp.geopotential_to_geometric_m(5694.0) == pytest.approx(5692.14, abs=0.02)
    assert sp.geopotential_to_geometric_m(None) is None
    assert sp.geopotential_to_geometric_m(0.0) is None
    assert sp.geopotential_to_geometric_m(-10.0) is None


# --------------------------------------------------------------------------- #
# Profilo verticale
# --------------------------------------------------------------------------- #
def _surface(t=0.0, rh=90.0, elev=100.0, p=1000.0, td=None):
    return {"elevation_m": elev, "temperature_2m": t, "relative_humidity_2m": rh,
            "dew_point_2m": td, "pressure_msl": p}


def _levels(t850=-2.0, t700=-8.0, t500=-20.0, z850=1500.0, z700=3100.0, z500=5700.0,
            rh850=80.0, rh700=70.0, td850=None, td700=None):
    return {
        850: {"temperature_c": t850, "dew_point_c": td850, "relative_humidity_pct": rh850,
              "geopotential_height_m": z850},
        700: {"temperature_c": t700, "dew_point_c": td700, "relative_humidity_pct": rh700,
              "geopotential_height_m": z700},
        500: {"temperature_c": t500, "dew_point_c": None, "relative_humidity_pct": None,
              "geopotential_height_m": z500},
    }


def test_build_profile_orders_and_computes_tw():
    nodes = sp.build_vertical_profile(_surface(t=1.0, rh=90.0, elev=100.0), _levels())
    assert [n["source"] for n in nodes] == ["surface", "850hPa", "700hPa", "500hPa"]
    assert nodes[0]["is_surface"] is True
    assert nodes[0]["height_m"] == 102.0          # elevazione + 2 m
    assert nodes[0]["wet_bulb_c"] == pytest.approx(sp.stull_wet_bulb(1.0, 90.0), abs=1e-3)
    # il 500 hPa non ha RH ne' Td -> Tw None, ma il nodo esiste (T presente)
    assert nodes[3]["wet_bulb_c"] is None
    # quote crescenti
    hs = [n["height_m"] for n in nodes]
    assert hs == sorted(hs)


def test_build_profile_filters_underground_levels():
    # punto alpino a 1709 m: 850 hPa (Z ~1515 gpm) e' sotto il suolo -> scartato
    nodes = sp.build_vertical_profile(
        _surface(t=-1.2, rh=96.0, elev=1709.0),
        _levels(t850=4.0, z850=1515.0, z700=3097.0, z500=5694.0))
    assert [n["source"] for n in nodes] == ["surface", "700hPa", "500hPa"]
    assert all(n["height_m"] > 1711.0 for n in nodes[1:])


def test_build_profile_drops_levels_without_temperature():
    lv = _levels()
    lv[700]["temperature_c"] = None
    nodes = sp.build_vertical_profile(_surface(), lv)
    assert "700hPa" not in [n["source"] for n in nodes]
    # livello senza geopotenziale: scartato (non si estrapola la quota)
    lv2 = _levels()
    lv2[850]["geopotential_height_m"] = None
    nodes2 = sp.build_vertical_profile(_surface(), lv2)
    assert "850hPa" not in [n["source"] for n in nodes2]


def test_build_profile_derives_rh_from_td():
    lv = _levels(rh850=None, td850=-3.0, rh700=None, td700=-12.0)
    nodes = sp.build_vertical_profile(_surface(t=2.0, rh=None, td=0.0), lv)
    sfc = nodes[0]
    assert sfc["relative_humidity_pct"] == pytest.approx(
        sp.relative_humidity_from_dewpoint(2.0, 0.0), abs=1e-2)
    n850 = next(n for n in nodes if n["source"] == "850hPa")
    assert n850["relative_humidity_pct"] is not None
    assert n850["wet_bulb_c"] is not None


# --------------------------------------------------------------------------- #
# Zero crossing, zero termico, strati caldi
# --------------------------------------------------------------------------- #
def _nodes(ts, hs, surface_first=True):
    out = []
    for i, (h, t) in enumerate(zip(hs, ts)):
        out.append({
            "source": "surface" if (i == 0 and surface_first) else "%d" % i,
            "height_m": float(h), "temperature_c": float(t),
            "is_surface": (i == 0 and surface_first),
        })
    return out


def test_zero_crossing_and_freezing_level():
    nodes = _nodes([2.0, -2.0, -8.0, -20.0], [100, 1500, 3100, 5700])
    cr = sp.find_zero_crossings(nodes)
    assert len(cr) == 1
    assert cr[0]["direction"] == "up_negative"
    # 2 -> -2 fra 100 e 1500: 100 + 0.5*(1400) = 800 m
    assert cr[0]["height_m"] == pytest.approx(800.0)
    assert sp.freezing_level_m(nodes) == pytest.approx(800.0)


def test_freezing_level_none_when_no_crossing():
    cold = _nodes([-1.0, -5.0, -10.0, -25.0], [100, 1500, 3100, 5700])
    warm = _nodes([10.0, 6.0, 1.0, -1.0], [100, 1500, 3100, 5700])
    assert sp.freezing_level_m(cold) is None
    assert sp.freezing_level_m(warm) is not None
    all_warm = _nodes([10.0, 6.0, 2.0, 1.0], [100, 1500, 3100, 5700])
    assert sp.freezing_level_m(all_warm) is None


def test_warm_layers_synthetic():
    # superficie -1 a 1000 m, 850 hPa +2 a 1500 m, 700 hPa -5 a 3000 m, 500 hPa -20
    nodes = _nodes([-1.0, 2.0, -5.0, -20.0], [1000, 1500, 3000, 5500])
    wl = sp.find_warm_layers(nodes)
    assert len(wl) == 1
    w = wl[0]
    # base: -1->2 fra 1000 e 1500 -> 1000 + 500/3 = 1166.7
    assert w["base_height_m"] == pytest.approx(1166.7, abs=0.1)
    # sommita': 2->-5 fra 1500 e 3000 -> 1500 + (2/7)*1500 = 1928.6
    assert w["top_height_m"] == pytest.approx(1928.6, abs=0.1)
    assert w["thickness_m"] == pytest.approx(761.9, abs=0.2)
    assert w["thickness_partial"] is False
    assert w["max_temperature_c"] == 2.0
    assert w["max_temperature_height_m"] == 1500.0


def test_warm_layers_partial_and_none():
    # strato caldo all'ultimo nodo: sommita' sconosciuta (spessore parziale)
    nodes = _nodes([-1.0, -2.0, 3.0], [1000, 2000, 5700])
    wl = sp.find_warm_layers(nodes)
    assert len(wl) == 1
    assert wl[0]["top_height_m"] is None
    assert wl[0]["thickness_partial"] is True
    assert wl[0]["thickness_m"] == pytest.approx(5700.0 - wl[0]["base_height_m"], abs=0.2)
    # colonna senza strati caldi
    cold = _nodes([-1.0, -5.0, -10.0, -25.0], [100, 1500, 3100, 5700])
    assert sp.find_warm_layers(cold) == []


def test_profile_summary_fl_with_warm_nose_is_top_of_warm_layer():
    nodes = _nodes([-1.0, 2.0, -5.0, -20.0], [1000, 1500, 3000, 5500])
    summary = sp.profile_summary(nodes)
    assert summary["has_warm_nose"] is True
    assert len(summary["warm_layers"]) == 1
    # lo zero termico "da sopra" e' la sommita' dello strato caldo
    assert summary["freezing_level_m"] == pytest.approx(1928.6, abs=0.1)
    assert summary["cold_layer_depth_m"] == pytest.approx(166.7, abs=0.1)


# --------------------------------------------------------------------------- #
# Fase
# --------------------------------------------------------------------------- #
def _profile_nodes(t_sfc, rh_sfc, t850=-5.0, t700=-12.0, t500=-25.0, elev=100.0,
                   with_aloft=True):
    lv = _levels(t850=t850, t700=t700, t500=t500,
                 z850=elev + 1400.0, z700=elev + 2900.0, z500=elev + 5500.0)
    return sp.build_vertical_profile(_surface(t=t_sfc, rh=rh_sfc, elev=elev), lv if with_aloft else {})


def test_tw_band_boundaries():
    assert sp.tw_band(None) is None
    assert sp.tw_band(0.5) == "snow"
    assert sp.tw_band(0.5001) == "mixed"
    assert sp.tw_band(1.5) == "mixed"
    assert sp.tw_band(1.5001) == "rain"


def test_model_snow_fraction():
    assert sp.model_snow_fraction(1.0, 2.0) == 0.5
    assert sp.model_snow_fraction(3.0, 2.0) == 1.0     # clip
    assert sp.model_snow_fraction(0.0, 2.0) == 0.0
    assert sp.model_snow_fraction(1.0, 0.0) is None
    assert sp.model_snow_fraction(None, 1.0) is None


def test_phase_snow_profile_consistent():
    nodes = _profile_nodes(t_sfc=-2.0, rh_sfc=90.0)   # Tw ~ -2.5, nessun warm nose
    ph = sp.classify_phase(nodes, precip_mm=1.0, swe_mm=1.0)
    assert ph["phase"] == "snow"
    assert ph["certainty"] == "profile_consistent"
    assert ph["reason"] == "tw_le_0.5_no_warm_layer"
    assert ph["tw_band"] == "snow"
    assert ph["has_aloft_profile"] is True
    assert ph["warm_nose"] is False
    assert ph["conflict"] is False


def test_phase_snow_provisional_without_profile():
    nodes = _profile_nodes(t_sfc=-2.0, rh_sfc=90.0, with_aloft=False)
    ph = sp.classify_phase(nodes, precip_mm=1.0, swe_mm=1.0)
    assert ph["phase"] == "snow"
    assert ph["certainty"] == "provisional"
    assert ph["reason"] == "no_vertical_profile"
    assert ph["has_aloft_profile"] is False


def test_phase_snow_provisional_ecmwf_style_no_model_signal():
    # ECMWF: solo superficie, SWE/presenti -> nessun conflitto se il modello da' neve
    nodes = _profile_nodes(t_sfc=-2.0, rh_sfc=90.0, with_aloft=False)
    ph = sp.classify_phase(nodes, precip_mm=2.0, swe_mm=1.0)
    assert ph["phase"] == "snow" and ph["certainty"] == "provisional"


def test_phase_mixed_band():
    # T=2.5 C, RH=80% -> Tw ~ 0.73 C: banda mista (0.5 < Tw <= 1.5)
    nodes = _profile_nodes(t_sfc=2.5, rh_sfc=80.0)
    tw = sp.stull_wet_bulb(2.5, 80.0)
    assert 0.5 < tw <= 1.5
    ph = sp.classify_phase(nodes, precip_mm=1.0, swe_mm=0.2)
    assert ph["phase"] == "mixed"
    assert ph["reason"] == "tw_mixed_band"
    assert ph["tw_band"] == "mixed"


def test_phase_rain_band():
    nodes = _profile_nodes(t_sfc=8.0, rh_sfc=70.0, t850=3.0, t700=-2.0, t500=-15.0)
    tw = sp.stull_wet_bulb(8.0, 70.0)
    assert tw > 1.5
    ph = sp.classify_phase(nodes, precip_mm=2.0, swe_mm=0.0)
    assert ph["phase"] == "rain"
    assert ph["certainty"] == "tw_band"
    assert ph["reason"] == "tw_gt_1.5"


def test_phase_uncertain_warm_nose():
    # superficie -1, 850 hPa +2 (sopra il suolo), 700 e 500 freddi: warm nose
    nodes = _profile_nodes(t_sfc=-1.0, rh_sfc=95.0, t850=2.0, t700=-5.0, t500=-20.0)
    assert sp.stull_wet_bulb(-1.0, 95.0) <= 0.5
    ph = sp.classify_phase(nodes, precip_mm=1.0, swe_mm=0.5)
    assert ph["phase"] == "uncertain"
    assert ph["reason"] == "warm_nose_aloft"
    assert ph["warm_nose"] is True
    assert ph["certainty"] == "uncertain"
    assert len(ph["warm_layers"]) == 1


def test_phase_uncertain_model_conflict_snow_vs_liquid():
    nodes = _profile_nodes(t_sfc=-2.0, rh_sfc=90.0)
    # T <= 0 ma il modello da' SWE=0 (liquido): conflitto -> incerta
    ph = sp.classify_phase(nodes, precip_mm=1.0, swe_mm=0.0)
    assert ph["phase"] == "uncertain"
    assert ph["reason"] == "model_phase_conflict"
    assert ph["conflict"] is True
    assert ph["model_phase"] == "liquid"


def test_phase_uncertain_model_conflict_rain_vs_snow():
    nodes = _profile_nodes(t_sfc=8.0, rh_sfc=70.0, t850=3.0, t700=-2.0, t500=-15.0)
    ph = sp.classify_phase(nodes, precip_mm=2.0, swe_mm=1.5)
    assert ph["tw_band"] == "rain"
    assert ph["phase"] == "uncertain"
    assert ph["reason"] == "model_phase_conflict"
    assert ph["conflict"] is True
    assert ph["model_phase"] == "snow"


def test_phase_no_precip_and_missing():
    nodes = _profile_nodes(t_sfc=-2.0, rh_sfc=90.0)
    ph = sp.classify_phase(nodes, precip_mm=0.0, swe_mm=0.0)
    assert ph["phase"] == "none"
    assert ph["reason"] == "no_precipitation"
    ph2 = sp.classify_phase(nodes, precip_mm=None)
    assert ph2["phase"] == "uncertain"
    assert ph2["reason"] == "precipitation_missing"
    # senza umidita' di superficie: niente Tw
    nodes3 = sp.build_vertical_profile(
        {"elevation_m": 100.0, "temperature_2m": -2.0, "relative_humidity_2m": None,
         "dew_point_2m": None, "pressure_msl": 1000.0},
        _levels())
    ph3 = sp.classify_phase(nodes3, precip_mm=1.0, swe_mm=1.0)
    assert ph3["phase"] == "uncertain"
    assert ph3["reason"] == "surface_humidity_missing"
    # nessun nodo di superficie
    ph4 = sp.classify_phase([], precip_mm=1.0, swe_mm=1.0)
    assert ph4["phase"] == "uncertain"
    assert ph4["reason"] == "surface_temperature_missing"


def test_classify_with_explicit_snow_fraction():
    nodes = _profile_nodes(t_sfc=-2.0, rh_sfc=90.0)
    ph = sp.classify_phase(nodes, precip_mm=1.0, swe_mm=None, snow_fraction=0.8)
    assert ph["phase"] == "snow"
    assert ph["model_snow_fraction"] == 0.8000


# --------------------------------------------------------------------------- #
# Dataset reale e CLI
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not POINTS.exists(), reason="meteorisk-points.json assente")
def test_analyse_point_hour_on_real_dataset():
    with open(POINTS, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    pts = doc.get("points") or []
    assert pts, "dataset punti vuoto"
    r = sp.analyse_point_hour(pts[0], 0, model="best_match")
    assert r["point_id"] == pts[0].get("id")
    assert r["model"] == "best_match"
    assert r["nodes"], "profilo vuoto"
    assert r["nodes"][0]["is_surface"] is True
    assert r["phase"]["phase"] in sp.PHASES
    assert r["phase"]["certainty"] in sp.CERTAINTIES
    if r["phase"]["phase"] == "uncertain":
        assert r["phase"]["reason"] in sp.UNCERTAIN_REASONS
    # ecmwf_ifs: nessun livello di pressione -> profilo di solo superficie
    r2 = sp.analyse_point_hour(pts[0], 0, model="ecmwf_ifs")
    assert [n["source"] for n in r2["nodes"]] in (["surface"], [])
    assert r2["phase"]["has_aloft_profile"] is False


@pytest.mark.skipif(not POINTS.exists(), reason="meteorisk-points.json assente")
def test_cli_json_output(capsys):
    rc = sp.main(["--points", str(POINTS), "--point-id", "0", "--hour", "0",
                  "--model", "best_match", "--json"])
    assert rc == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["point_id"] == 0
    assert data["hour"] == 0
    assert "profile" in data and "phase" in data
    assert data["phase"]["phase"] in sp.PHASES


def test_cli_point_not_found():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "points.json"
        p.write_text(json.dumps({"points": []}), encoding="utf-8")
        rc = sp.main(["--points", str(p), "--point-id", "999"])
        assert rc == 1
