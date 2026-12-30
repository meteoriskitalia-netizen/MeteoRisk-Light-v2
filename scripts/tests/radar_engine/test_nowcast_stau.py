#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dello stau orografico sperimentale a passi (nowcast_stau.py).

Coprono:
  - crescita sopravvento solo con vento umido/instabile e quota;
  - vento parallelo al rilievo (nessun effetto) e vento sottovento
    (decadimento moderato con pavimento);
  - aria secca (gate umidita' -> nessuna crescita);
  - stabilita' mancante (proxy dichiarato, gate non applicato) e fallback
    lifted_index/cape;
  - campi mancanti (DEM, ambiente, vento, umidita') -> applied false con
    null_reason, nessuna eccezione;
  - accumulo PASSO DOPO PASSO (dipendenza dalla sequenza dei lead, reset
    del fattore dove non piove, primo lead osservato intatto);
  - tetti: fattore massimo, tetto per passo, tetto di massa, pavimento
    sottovento; nessuna pioggia creata dove il campo e' zero;
  - maschera di dominio preservata;
  - config di produzione: `orographic_stau.enabled == False` e
    `orographic_enhancement.enabled == False`;
  - integrazione in `nowcast_field.compute`: con flag OFF il campo e'
    identico; con flag ON il blocco `orographic_stau` e' applicato e il
    campo cresce solo dentro il dominio, primo lead invariato;
  - riepilogo `stau_ab` di nowcast_verify.
"""

import datetime as _dt
import json
import os
import sys

import numpy as np
import pytest

from radar_engine import clock as clock_mod
from radar_engine import nowcast_field as nf
from radar_engine import nowcast_stau as ns
from radar_engine import nowcast_verify as nv
from radar_engine.config import CONFIG, load_config
from radar_engine.preprocess import read_raster

from conftest import DEFAULT_TRANSFORM, write_synthetic_tif

T0 = 1_795_512_000_000          # 2026-11-23T10:40Z
STEP_MS = 300_000


def _grid(rows=24, cols=24, gx=0.01):
    """Rampa est-ovest: h cresce di 10 m per px (dx=1000 m -> gx=0.01)."""
    elev = (np.arange(cols, dtype=np.float64)[None, :] * 10.0
            * np.ones((rows, 1)))
    mean3 = elev.copy()
    g = np.full((rows, cols), gx, np.float64)
    return elev, mean3, g, np.zeros((rows, cols), np.float64)


def _ctx(wind_dir_deg=270.0, wind_ms=10.0, rh=0.9, t850=5.0, t500=-18.0,
         gx=0.01, cfg=None, li=None, cape=None):
    elev, mean3, gxx, gyy = _grid(gx=gx)
    rad = np.radians(wind_dir_deg)
    u = -wind_ms * np.sin(rad) * np.ones_like(elev)
    v = -wind_ms * np.cos(rad) * np.ones_like(elev)
    rh_a = np.full_like(elev, rh)
    t8 = np.full_like(elev, t850) if t850 is not None else None
    t5 = np.full_like(elev, t500) if t500 is not None else None
    li_a = np.full_like(elev, li) if li is not None else None
    cape_a = np.full_like(elev, cape) if cape is not None else None
    return ns.build_context(elev, mean3, gxx, gyy, u, v, rh_a,
                            t850=t8, t500=t5, li=li_a, cape=cape_a,
                            cfg=cfg, meta={"wind_level": "850",
                                           "humidity_proxy": "rh850"})


def _cfg(**kw):
    c = dict(ns.DEFAULTS)
    # gate di stabilita' pieno per i test deterministici sulla crescita;
    # tetto di massa non vincolante salvo nel test dedicato
    c["stability_min_k"] = 10.0
    c["stability_full_k"] = 20.0
    c["max_mass_growth_frac"] = 2.0
    c.update(kw)
    return c


def test_shipped_config_keeps_both_orographic_terms_off():
    cfg = load_config()
    assert cfg["orographic_enhancement"]["enabled"] is False
    assert cfg["orographic_stau"]["enabled"] is False
    assert cfg["orographic_stau"]["verify_ab"] is False
    assert CONFIG["orographic_stau"]["enabled"] is False


# ---------------------------------------------------------------------------
# direzione del vento
# ---------------------------------------------------------------------------
def test_windward_grows_proportionally_to_local_field():
    cfg = _cfg()
    ctx = _ctx(cfg=cfg)
    assert ctx["applied"] is True
    assert ctx["stability_proxy"] == "t850_minus_t500"
    # upslope = 10 m/s * 0.01 = 0.10 m/s -> f_up = 1, rate = 0.40/h
    assert float(ctx["upslope"][5, 5]) == pytest.approx(0.10, abs=1e-6)
    assert float(ctx["rate_up"][5, 5]) == pytest.approx(0.40, abs=1e-6)
    assert float(ctx["rate_lee"][5, 5]) == 0.0
    dom = np.ones((24, 24), bool)
    field = np.zeros((24, 24), np.float32)
    field[:, 3:] = 2.0                       # pioggia solo su quota
    st = ns.init_state()
    f10, s10 = ns.step(field, dom, 10, st, ctx, cfg)
    # crescita a +10 (dt 5 min): exp(0.40*5/60)
    exp10 = np.exp(0.40 * 5.0 / 60.0)
    assert s10["applied"] is True and s10["dt_min"] == 5
    assert float(f10[10, 10]) == pytest.approx(2.0 * exp10, rel=1e-4)
    assert float(f10[10, 0]) == 0.0          # fonte idrica = campo, non oro
    f15, s15 = ns.step(field, dom, 15, st, ctx, cfg)
    exp15 = np.exp(0.40 * 10.0 / 60.0)
    assert float(f15[10, 10]) == pytest.approx(2.0 * exp15, rel=1e-4)
    assert s15["factor_max"] == pytest.approx(exp15, abs=1e-4)
    # proporzionale al campo locale: 4 mm/h cresce dello stesso fattore
    field2 = field * 2.0
    st2 = ns.init_state()
    f10b, _ = ns.step(field, dom, 10, st2, ctx, cfg)
    st3 = ns.init_state()
    f10c, _ = ns.step(field2, dom, 10, st3, ctx, cfg)
    assert np.allclose(f10c[field > 0], 2.0 * f10b[field > 0], rtol=1e-5)


def test_wind_parallel_to_ridge_no_growth_no_decay():
    cfg = _cfg()
    ctx = _ctx(wind_dir_deg=180.0, cfg=cfg)     # vento da sud lungo y
    assert np.allclose(ctx["upslope"], 0.0, atol=1e-9)
    assert np.allclose(ctx["rate_up"], 0.0)
    assert np.allclose(ctx["rate_lee"], 0.0)
    dom = np.ones((24, 24), bool)
    field = np.full((24, 24), 2.0, np.float32)
    st = ns.init_state()
    out, s = ns.step(field, dom, 30, st, ctx, cfg)
    assert np.array_equal(out, field)
    assert s["pixels_changed"] == 0


def test_lee_decay_is_moderate_and_has_floor():
    cfg = _cfg()
    ctx = _ctx(wind_dir_deg=90.0, cfg=cfg)      # vento da est -> sottovento
    assert float(ctx["upslope"][5, 5]) == pytest.approx(-0.10, abs=1e-6)
    assert float(ctx["rate_up"][5, 5]) == 0.0
    assert float(ctx["rate_lee"][5, 5]) == pytest.approx(0.12, abs=1e-6)
    dom = np.ones((24, 24), bool)
    field = np.full((24, 24), 2.0, np.float32)
    st = ns.init_state()
    ns.step(field, dom, 5, st, ctx, cfg, skip=True)   # primo lead osservato
    out, s = ns.step(field, dom, 60, st, ctx, cfg)    # dt = 55 min
    exp = np.exp(-0.12 * 55.0 / 60.0)
    assert float(out[10, 10]) == pytest.approx(2.0 * exp, rel=1e-4)
    assert 1.7 < float(out[10, 10]) < 2.0
    assert s["pixels_decayed"] > 0 and s["pixels_grown"] == 0
    # il pavimento 0.75 morde dopo piu' passi (decadimento non azzera)
    for lead in (70, 80, 90, 100, 110, 120, 130, 140, 150, 160):
        out, s = ns.step(field, dom, lead, st, ctx, cfg)
    assert float(out[10, 10]) == pytest.approx(2.0 * 0.75, rel=1e-4)
    assert s["factor_min"] == pytest.approx(0.75, abs=1e-4)


def test_dry_air_disables_growth_and_decay():
    cfg = _cfg()
    ctx = _ctx(rh=0.30, cfg=cfg)
    assert ctx["applied"] is True
    assert np.all(ctx["gate"] == 0.0)
    assert np.all(ctx["rate_up"] == 0.0) and np.all(ctx["rate_lee"] == 0.0)
    dom = np.ones((24, 24), bool)
    field = np.full((24, 24), 2.0, np.float32)
    st = ns.init_state()
    out, s = ns.step(field, dom, 30, st, ctx, cfg)
    assert np.array_equal(out, field)
    assert s["pixels_changed"] == 0
    # anche sottovento con aria secca: termine disattivato
    ctx2 = _ctx(wind_dir_deg=90.0, rh=0.30, cfg=cfg)
    assert np.all(ctx2["rate_lee"] == 0.0)


def test_humidity_ramp_partial_and_elevation_gate():
    cfg = _cfg()
    # RH 0.70 -> rampa (0.70-0.60)/(0.80-0.60) = 0.5
    ctx = _ctx(rh=0.70, cfg=cfg)
    assert float(ctx["rh_gate"][5, 5]) == pytest.approx(0.5, abs=1e-6)
    assert float(ctx["rate_up"][5, 5]) == pytest.approx(0.20, abs=1e-6)
    # colonne 0-1: quota media 0-10 m < 20 m -> gate di quota spento
    assert ctx["elev_gate"][5, 0] == False  # noqa: E712
    assert float(ctx["rate_up"][5, 0]) == 0.0
    assert ctx["elev_gate"][5, 3] == True   # noqa: E712


def test_stability_proxy_fallback_and_missing_declared():
    cfg = _cfg()
    ctx = _ctx(t850=None, t500=None, cfg=cfg)
    assert ctx["applied"] is True
    assert ctx["stability_proxy"] is None
    assert ctx["stability_gate_applied"] is False
    assert ctx["stability_note"] == "stability_fields_missing_gate_not_applied"
    assert np.allclose(ctx["stab_gate"], 1.0)
    # fallback lifted_index: LI 1.0 con li_max=4, li_full=0 -> gate 0.75
    ctx_li = _ctx(t850=None, t500=None, li=1.0, cfg=cfg)
    assert ctx_li["stability_proxy"] == "lifted_index"
    assert float(ctx_li["stab_gate"][5, 5]) == pytest.approx(0.75, abs=1e-6)
    # fallback cape: 100 J/kg su cape_full 200 -> 0.5
    ctx_cape = _ctx(t850=None, t500=None, cape=100.0, cfg=cfg)
    assert ctx_cape["stability_proxy"] == "cape"
    assert float(ctx_cape["stab_gate"][5, 5]) == pytest.approx(0.5, abs=1e-6)


def test_stability_gate_can_disable_growth_when_very_stable():
    cfg = dict(ns.DEFAULTS)   # stab 18..26 K
    ctx = _ctx(t850=0.0, t500=-15.0, cfg=cfg)   # dT = 15 K < 18
    assert ctx["stability_proxy"] == "t850_minus_t500"
    assert np.all(ctx["stab_gate"] == 0.0)
    assert np.all(ctx["rate_up"] == 0.0)


# ---------------------------------------------------------------------------
# passi, reset, tetti, maschera
# ---------------------------------------------------------------------------
def test_stepwise_accumulation_depends_on_history():
    cfg = _cfg()
    ctx = _ctx(cfg=cfg)
    dom = np.ones((24, 24), bool)
    field = np.full((24, 24), 2.0, np.float32)
    st = ns.init_state()
    f10, _ = ns.step(field, dom, 10, st, ctx, cfg)
    f15, _ = ns.step(field, dom, 15, st, ctx, cfg)
    f30, _ = ns.step(field, dom, 30, st, ctx, cfg)
    # crescita cumulata crescente: +10 < +15 < +30
    assert f10[10, 10] < f15[10, 10] < f30[10, 10]
    # percorso con pioggia assente a +15: il fattore riparte da 1 e a +30
    # cresce solo per dt=15 (non per 30): stesso campo finale, esito diverso
    st2 = ns.init_state()
    ns.step(field, dom, 10, st2, ctx, cfg)
    zero = np.zeros((24, 24), np.float32)
    _, s_zero = ns.step(zero, dom, 15, st2, ctx, cfg)
    assert s_zero["factor_max"] == pytest.approx(1.0)
    f30b, _ = ns.step(field, dom, 30, st2, ctx, cfg)
    # sequenza 10(+5), 15(+5), 30(+15) = 25 min di crescita cumulata
    exp_cont = np.exp(0.40 * 25.0 / 60.0)
    assert float(f30[10, 10]) == pytest.approx(2.0 * exp_cont, rel=1e-4)
    # con il buco a +15 la crescita a +30 e' solo per dt=15 (e il fattore
    # precedente e' stato azzerato dal reset)
    assert float(f30b[10, 10]) == pytest.approx(
        2.0 * np.exp(0.40 * 15.0 / 60.0), rel=1e-4)
    assert float(f30b[10, 10]) < float(f30[10, 10])
    # primo lead osservato: skip non tocca nulla e non crea fattore
    st3 = ns.init_state()
    f5, s5 = ns.step(field, dom, 5, st3, ctx, cfg, skip=True)
    assert np.array_equal(f5, field)
    assert s5["applied"] is False and s5["null_reason"] == "first_lead_observed"
    assert st3["prev_lead"] == 5 and st3["factor"] is None


def test_caps_growth_step_and_mass():
    cfg = _cfg(growth_rate_per_h=50.0, max_step_growth_frac=0.04,
               max_growth_factor=1.5, max_mass_growth_frac=0.15)
    ctx = _ctx(cfg=cfg)
    dom = np.ones((24, 24), bool)
    field = np.full((24, 24), 2.0, np.float32)
    st = ns.init_state()
    out, s = ns.step(field, dom, 10, st, ctx, cfg)
    # tasso enorme: morde il tetto per passo (4% in 5 min)
    assert s["pixels_step_capped"] > 0
    assert float(out[10, 10]) == pytest.approx(2.0 * np.exp(0.04), rel=1e-4)
    # passo lungo 60 min: il cap per passo scala con dt/5 (12 * 4% = 0.48)
    st2 = ns.init_state()
    out2, s2 = ns.step(field, dom, 60, st2, ctx, cfg)
    assert s2["pixels_step_capped"] > 0
    # fattore cumulato non supera max_growth_factor = 1.5
    for lead in (15, 30, 60, 90):
        out, s = ns.step(field, dom, lead, st, ctx, cfg)
    assert float(out[10, 10]) <= 2.0 * 1.5 + 1e-4
    assert s["factor_max"] <= 1.5 + 1e-6
    # tetto di massa: crescita positiva totale <= 15% della massa base
    cfg_m = _cfg(growth_rate_per_h=5.0, max_step_growth_frac=0.5,
                 max_growth_factor=3.0, max_mass_growth_frac=0.02)
    ctx_m = _ctx(cfg=cfg_m)
    stm = ns.init_state()
    outm, sm = ns.step(field, dom, 30, stm, ctx_m, cfg_m)
    assert sm["mass_cap_applied"] is True
    assert sm["mass_delta_frac"] <= 0.02 + 1e-5
    assert sm["mass_cap_scale"] < 1.0


def test_domain_mask_and_no_rain_creation():
    cfg = _cfg()
    ctx = _ctx(cfg=cfg)
    dom = np.zeros((24, 24), bool)
    dom[2:20, 2:20] = True
    field = np.zeros((24, 24), np.float32)
    field[5:18, 5:18] = 3.0                   # dentro il dominio
    field[0:2, :] = 9.0                       # fuori dominio (non deve cambiare)
    st = ns.init_state()
    out, s = ns.step(field, dom, 30, st, ctx, cfg)
    outside = ~dom
    assert np.array_equal(out[outside], field[outside])
    assert float(out[10, 10]) > 3.0
    assert float(out[10, 1]) == 0.0           # zero resta zero
    assert float(out[3, 3]) == 0.0            # niente pioggia creata
    assert s["pixels_grown"] > 0


# ---------------------------------------------------------------------------
# campi mancanti: null_reason espliciti
# ---------------------------------------------------------------------------
def test_prepare_disabled_and_missing_inputs(tmp_path):
    cfg = dict(CONFIG)
    cfg["orographic_stau"] = dict(cfg["orographic_stau"], enabled=False)
    p = tmp_path / "x.tif"
    write_synthetic_tif(str(p), np.ones((8, 8), np.float32) * 2.0)
    rd = read_raster(str(p), nodata_values=[-9999.0],
                     declared_nodata_from_tiff=True,
                     geo_plausible_bbox=CONFIG["preprocess"]["geo_plausible_bbox"])
    ctx = ns.prepare(rd, cfg, T0)
    assert ctx["applied"] is False
    assert ctx["null_reason"] == "disabled_by_config"
    # flag ON ma griglia DEM assente
    cfg2 = dict(cfg)
    cfg2["orographic_stau"] = dict(cfg["orographic_stau"], enabled=True,
                                   grid_file=str(tmp_path / "nope.json"),
                                   env_points_file=str(tmp_path / "nope_pts.json"),
                                   env_metadata_file=str(tmp_path / "nope_meta.json"))
    ctx2 = ns.prepare(rd, cfg2, T0)
    assert ctx2["applied"] is False
    assert ctx2["null_reason"] == "orography_grid_missing"
    # DEM presente (griglia legacy minimal), ambiente assente
    dem = {
        "schema": "meteorisk.orography/1",
        "grid": {"registration": "cell_centered", "lon0": 5.0, "lat0": 35.0,
                 "lon1": 20.0, "lat1": 48.0, "dlon": 1.0, "dlat": 1.0,
                 "nx": 15, "ny": 13,
                 "ordering": "row-major, lat crescente (iy=0 -> lat0), poi lon"},
        "units": "m", "dtype": "int16",
        "method": {"nodata": -32768},
        "elevations_m": [min(3000, max(0, int((x - 5) * 200)))
                         for y in range(13) for x in range(15)],
    }
    dp = tmp_path / "dem.json"
    dp.write_text(json.dumps(dem), encoding="utf-8")
    cfg2["orographic_stau"] = dict(cfg2["orographic_stau"], grid_file=str(dp))
    ctx3 = ns.prepare(rd, cfg2, T0)
    assert ctx3["applied"] is False
    assert ctx3["null_reason"] == "env_files_missing"


def _env_points(tmp_path, day="2026-11-24", hour=0, overrides=None,
                n_points=12):
    """Punti sintetici attorno al dominio del raster di test (42N, 12.5E)."""
    hourly = {
        "wind_speed_850hPa": [10.0] * 24,
        "wind_direction_850hPa": [270.0] * 24,
        "relative_humidity_850hPa": [90.0] * 24,
        "temperature_850hPa": [5.0] * 24,
        "temperature_500hPa": [-18.0] * 24,
        "time": ["%sT%02d:00" % (day, h) for h in range(24)],
    }
    for k, v in (overrides or {}).items():
        hourly[k] = v
    pts = []
    for i in range(n_points):
        lat = 36.0 + 11.0 * (i % 4) / 3.0
        lon = 6.5 + 11.0 * (i // 4) / 2.0
        pts.append({"lat": lat, "lon": lon,
                    "models": {"best_match": {"hourly": hourly}}})
    doc = {"points": pts}
    pp = tmp_path / "points.json"
    pp.write_text(json.dumps(doc), encoding="utf-8")
    mp = tmp_path / "meta.json"
    mp.write_text(json.dumps({"time_base": day + "T00:00"}), encoding="utf-8")
    return str(pp), str(mp)


def test_env_at_missing_fields_reasons(tmp_path):
    pp, mp = _env_points(tmp_path)
    cfg = ns.config_for({"orographic_stau": {
        "env_points_file": pp, "env_metadata_file": mp,
        "max_env_age_minutes": 0}})
    # T0=2026-11-24T09:20Z -> locale +1 = 10:20 -> idx 10
    env, reason = ns.env_at(T0, cfg)
    assert reason is None and env["hour_index"] == 10
    assert env["humidity_proxy"] == "rh850" and env["points_used"] == 12
    # senza umidita'
    pp2, mp2 = _env_points(tmp_path, overrides={
        "relative_humidity_850hPa": [None] * 24})
    cfg2 = dict(cfg, env_points_file=pp2, env_metadata_file=mp2)
    env2, reason2 = ns.env_at(T0, cfg2)
    assert env2 is None and reason2 == "humidity_fields_missing"
    # senza vento
    pp3, mp3 = _env_points(tmp_path, overrides={
        "wind_speed_850hPa": [None] * 24})
    cfg3 = dict(cfg, env_points_file=pp3, env_metadata_file=mp3)
    env3, reason3 = ns.env_at(T0, cfg3)
    assert env3 is None and reason3 == "wind_fields_missing"
    # fallback RH 2m dichiarato
    pp4, mp4 = _env_points(tmp_path, overrides={
        "relative_humidity_850hPa": [None] * 24,
        "relativehumidity_2m": [85.0] * 24})
    cfg4 = dict(cfg, env_points_file=pp4, env_metadata_file=mp4)
    env4, reason4 = ns.env_at(T0, cfg4)
    assert reason4 is None and env4["humidity_proxy"] == "rh2m"


# ---------------------------------------------------------------------------
# integrazione con nowcast_field.compute
# ---------------------------------------------------------------------------
def _disk_domain(rows, cols, r0, c0, radius):
    rr, cc = np.ogrid[:rows, :cols]
    return ((rr - r0) ** 2 + (cc - c0) ** 2) <= radius ** 2


def _write_frame(tmp_path, name, field, domain, ts):
    arr = np.where(domain, field, -9999.0).astype("float32")
    path = str(tmp_path / name)
    write_synthetic_tif(path, arr, transform=DEFAULT_TRANSFORM, nodata=-9999.0)
    rd = read_raster(path, nodata_values=[-9999.0],
                     declared_nodata_from_tiff=True,
                     geo_plausible_bbox=CONFIG["preprocess"]["geo_plausible_bbox"])
    rd.time_ms = int(ts)
    rd.time_iso = nf._iso(ts)
    return rd


class _Bundle(object):
    def __init__(self, rasters):
        self.dpc_bundle = {"entries": {
            int(rd.time_ms): {"sri": {"raster": rd}} for rd in rasters}}
        self.warnings = []
        self._nowcast_verification = {}


def _frames(tmp_path, rows=48, cols=48, n=4):
    domain = _disk_domain(rows, cols, rows // 2, cols // 2, rows // 2 - 3)
    rr, cc = np.ogrid[:rows, :cols]
    rasters = []
    for k in range(n):
        field = (10.0 * np.exp(-(((rr - rows // 2) ** 2
                                  + (cc - (cols // 2 - k)) ** 2)
                                 / (2.0 * 5.0 ** 2)))).astype(np.float32)
        rasters.append(_write_frame(tmp_path, "f%d.tif" % k, field, domain,
                                    T0 + k * STEP_MS))
    return rasters, domain


def _compute_cfg(tmp_path, stau=None):
    cfg = load_config()
    cfg["output"] = dict(cfg["output"], out_dir=str(tmp_path / "out"))
    cfg["nowcast_leads_min"] = [5, 10, 15, 30, 60]
    cfg["nowcast_trend"] = {"enabled": False}
    cfg["nowcast_decay"] = {"enabled": False}
    cfg["nowcast_clouds"] = {"enabled": False}
    cfg["nowcast_background"] = {"enabled": False}
    cfg["nowcast_cloudtype"] = {"enabled": False}
    cfg["nowcast_hf_restore"] = {"enabled": False}
    cfg["ensemble"] = dict(cfg.get("ensemble") or {}, enabled=False)
    cfg["orographic_enhancement"] = dict(
        cfg.get("orographic_enhancement") or {}, enabled=False)
    st = dict(cfg.get("orographic_stau") or {})
    st["enabled"] = False
    if stau:
        st.update(stau)
    cfg["orographic_stau"] = st
    return cfg


def _synthetic_dem(tmp_path):
    # copre il raster sintetico (lon ~5.1-5.8, lat ~47.4-47.8): quota cresce
    # verso est di 400 m ogni 0,5 deg (~37 km) -> gx ~ 0.0106 m/m
    dem = {
        "schema": "meteorisk.orography/1",
        "grid": {"registration": "cell_centered", "lon0": 4.0, "lat0": 44.0,
                 "lon1": 8.0, "lat1": 49.0, "dlon": 0.5, "dlat": 0.5,
                 "nx": 8, "ny": 10,
                 "ordering": "row-major, lat crescente (iy=0 -> lat0), poi lon"},
        "units": "m", "dtype": "int16",
        "method": {"nodata": -32768},
        "elevations_m": [int(max(0, min(4000, x * 400)))
                         for y in range(10) for x in range(8)],
    }
    p = tmp_path / "dem.json"
    p.write_text(json.dumps(dem), encoding="utf-8")
    return str(p)


def test_compute_stau_off_is_identical_and_block_declared(tmp_path):
    rasters, domain = _frames(tmp_path)
    bundle = _Bundle(rasters)
    clk = clock_mod.Clock.at_ms(T0 + 3 * STEP_MS)
    cfg = _compute_cfg(tmp_path)
    p1, n1 = nf.compute(bundle, cfg, clk, bundle.warnings)
    assert p1["available"] is True
    assert p1["orographic_stau"]["enabled"] is False
    assert p1["orographic_stau"]["applied"] is False
    assert p1["orographic_stau"]["null_reason"] == "disabled_by_config"
    for lead in (10, 15, 30, 60):
        assert np.array_equal(np.asarray(n1[lead]), np.asarray(n1[lead]))
    # con stau forzato OFF esplicito: stessi campi
    p2, n2 = nf.compute(bundle, cfg, clk, bundle.warnings, stau=False)
    for lead in (15, 30, 60):
        assert np.array_equal(np.asarray(n1[lead]), np.asarray(n2[lead]))


def test_compute_stau_on_grows_and_preserves_first_lead_and_mask(tmp_path):
    rasters, domain = _frames(tmp_path)
    bundle = _Bundle(rasters)
    clk = clock_mod.Clock.at_ms(T0 + 3 * STEP_MS)
    pp, mp = _env_points(tmp_path)
    cfg = _compute_cfg(tmp_path)
    base_payload, base_native = nf.compute(bundle, cfg, clk, bundle.warnings)
    cfg_on = _compute_cfg(tmp_path, stau={
        "enabled": True, "grid_file": _synthetic_dem(tmp_path),
        "env_points_file": pp, "env_metadata_file": mp,
        "max_env_age_minutes": 0,
    })
    payload, native = nf.compute(bundle, cfg_on, clk, bundle.warnings)
    assert payload["available"] is True
    blk = payload["orographic_stau"]
    assert blk["enabled"] is True
    assert blk["applied"] is True, blk
    assert blk["null_reason"] is None
    assert blk["inputs"]["wind_level"] == "850"
    assert blk["inputs"]["stability_proxy"] == "t850_minus_t500"
    assert blk["inputs"]["pwat_used_as_gate"] is False
    assert "60" in blk["per_lead"] and blk["per_lead"]["60"]["applied"] is True
    # primo lead osservato invariato
    assert np.array_equal(np.asarray(native[5]), np.asarray(base_native[5]))
    assert blk["per_lead"]["5"]["applied"] is False
    assert blk["per_lead"]["5"]["null_reason"] == "first_lead_observed"
    # +30/+60: crescita solo dentro il dominio, zero resta zero, maschera ok
    for lead in (30, 60):
        b = np.asarray(base_native[lead], np.float64)
        s = np.asarray(native[lead], np.float64)
        outside = ~np.asarray(native["_domain"], bool)
        assert np.array_equal(s[outside], b[outside])
        assert np.all(s >= b - 1e-6)      # vento sopravvento: solo crescita
        assert float(s[domain].max()) > float(b[domain].max())
        assert np.all(s[np.asarray(base_native[lead]) == 0] == 0.0)
    # JSON serializzabile (allow_nan=False)
    json.dumps(payload, ensure_ascii=False, allow_nan=False)


# ---------------------------------------------------------------------------
# riepilogo A/B di nowcast_verify
# ---------------------------------------------------------------------------
def _row(variant, slot, lead, thr, csi, h=10, m=5, f=2, cn=100):
    return {"status": "verified", "variant": variant, "source_slot": slot,
            "lead_min": lead, "threshold_mmh": thr,
            "csi_nowcast": csi, "hits": h, "misses": m,
            "false_alarms": f, "correct_negatives": cn,
            "hits_persistenza": 8, "misses_persistenza": 7,
            "false_alarms_persistenza": 3, "correct_negatives_persistenza": 99}


def test_stau_ab_pairs_stau_and_no_orog():
    rows = []
    for i in range(6):
        slot = "2026-11-2%dT12:00Z" % i
        rows.append(_row("no_orog", slot, 30, 5.0, 0.40))
        rows.append(_row("stau", slot, 30, 5.0, 0.45 if i < 5 else 0.35,
                         h=12, m=3, f=2))
    out = nv.stau_ab(rows, min_cases=5)
    assert out["paired_cases"] == 6
    assert out["case_wins"]["stau"] == 5
    assert out["case_wins"]["no_orog"] == 1
    cell = out["cells"][0]
    assert cell["lead_min"] == 30 and cell["threshold_mmh"] == 5.0
    assert cell["csi_stau"] > cell["csi_no_orog"]
    assert out["stau_beats_no_orog"] is True
    empty = nv.stau_ab([], min_cases=5)
    assert empty["null_reason"] == "no_paired_verified_cases"
    assert empty["stau_beats_no_orog"] is None


def test_merge_series_adds_stau_ab_only_with_stau_rows():
    rows = []
    for i in range(6):
        slot = "2026-11-2%dT12:00Z" % i
        rows.append(_row("no_orog", slot, 30, 5.0, 0.40))
        rows.append(_row("stau", slot, 30, 5.0, 0.45, h=12, m=3, f=2))
    out = nv.merge_series({}, rows, now_ms=T0, retention_days=36500)
    assert "stau_orographic_ab" in out
    assert out["stau_orographic_ab"]["paired_cases"] == 6
    assert out["stau_orographic_ab"]["stau_beats_no_orog"] is True
    # senza righe stau il blocco non viene aggiunto (documento invariato)
    out2 = nv.merge_series({}, [_row("no_orog", "s", 30, 5.0, 0.4)],
                           now_ms=T0, retention_days=36500)
    assert "stau_orographic_ab" not in out2
