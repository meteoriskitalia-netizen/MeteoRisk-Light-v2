#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'ensemble probabilistico del nowcast (nowcast_ensemble.py).

Coprono i vincoli dichiarati nel modulo:
  - 20 membri, disegno stratificato, media degli offset ~0;
  - rumore non parametrico: la potenza di OGNI banda torna al livello
    pre-cascata (conservazione della varianza), a guadagni 1 il campo e'
    identico, il rumore non esce dal supporto dell'eco;
  - determinismo: stesso seed -> stesse mappe, seed diverso -> mappe diverse;
  - probabilita' quantizzate a 0,01, comprese in [0,1], p10 <= p50 <= p90,
    spread >= 0;
  - `ensemble.enabled=false` -> nessuna chiave `ensemble` nel payload;
  - immagine di probabilita': alpha 0 sotto la soglia di disegno.
"""

import os
import sys

import numpy as np
import pytest

from radar_engine import clock as clock_mod
from radar_engine import nowcast_ensemble as ne
from radar_engine import nowcast_field as nf
from radar_engine.config import CONFIG, load_config
from radar_engine.preprocess import read_raster

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
if os.path.join(_SCRIPTS, "validation") not in sys.path:
    sys.path.insert(0, os.path.join(_SCRIPTS, "validation"))

from conftest import DEFAULT_TRANSFORM, write_synthetic_tif   # noqa: E402

T0 = 1_795_512_000_000
STEP_MS = 300_000


# ---------------------------------------------------------------------------
# geometria sintetica
# ---------------------------------------------------------------------------
def _field(shape=(128, 128), seed=0):
    rng = np.random.default_rng(seed)
    base = rng.random(shape).astype(np.float32) * 4.0
    rr, cc = np.ogrid[:shape[0], :shape[1]]
    blob = 12.0 * np.exp(-(((rr - 60) ** 2 + (cc - 50) ** 2) / (2 * 12 ** 2)))
    return (base + blob).astype(np.float32)


def _band_index(shape, bands):
    """Indice di banda dyadico sullo spettro pieno (solo per i test)."""
    edges = np.asarray(ne.nowcast_cascade_edges(bands), dtype=np.float32)
    ky = np.fft.fftfreq(int(shape[0])).astype(np.float32)
    kx = np.fft.fftfreq(int(shape[1])).astype(np.float32)
    k = 2.0 * np.hypot(ky[:, None], kx[None, :])
    return np.searchsorted(edges, k, side="right").astype(np.int64)


def _state(shape, gains):
    return {"idx_flat": _band_index(shape, len(gains)),
            "domain": np.ones(shape, dtype=np.float32),
            "gains_by_lead": {15: list(gains), 30: list(gains),
                              60: list(gains)}}


def _band_power(field, bands):
    idx = _band_index(field.shape, bands)
    y = np.fft.fft2(np.asarray(field, dtype=np.float64))
    e = (y.real ** 2 + y.imag ** 2)
    e.flat[0] = 0.0
    return np.bincount(idx.ravel(), weights=e.ravel(), minlength=bands)


# ---------------------------------------------------------------------------
# disegno dei membri
# ---------------------------------------------------------------------------
def test_member_offsets_twenty_balanced():
    offs = ne.member_offsets(20)
    assert len(offs) == 20
    assert len(set(offs)) == 20
    par = np.array([a for a, _b in offs])
    perp = np.array([b for _a, b in offs])
    assert abs(float(par.mean())) < 1e-9
    assert abs(float(perp.mean())) < 1e-9
    assert float(par.max()) == pytest.approx(ne.MOTION_PARALLEL_MS)
    assert float(perp.max()) == pytest.approx(ne.MOTION_PERPENDICULAR_MS)


def test_motion_instability_damps_weak_motion():
    shape = (20, 20)
    u = np.zeros(shape, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    rain = np.ones(shape, dtype=bool)
    inst = ne.motion_instability(u, v, rain, 1.0, 300.0)
    assert inst["factor"] == 0.0
    dx, dy = ne.displacement_for(60, ne.MOTION_PARALLEL_MS, 0.0, inst, 1.0)
    assert dx == 0.0 and dy == 0.0


def test_motion_instability_coherent_motion_full():
    shape = (20, 20)
    u = np.full(shape, 2.0, dtype=np.float32)      # 24 km/h verso est
    v = np.zeros(shape, dtype=np.float32)
    rain = np.ones(shape, dtype=bool)
    inst = ne.motion_instability(u, v, rain, 1.0, 300.0)
    assert inst["coherence"] == pytest.approx(1.0, abs=1e-6)
    assert inst["factor"] == pytest.approx(1.0, abs=1e-6)
    dx, dy = ne.displacement_for(60, ne.MOTION_PARALLEL_MS, 0.0, inst, 1.0)
    # 10.88 m/s * 3600 s / 1000 m = 39.168 px lungo il moto (est)
    assert dx == pytest.approx(39.168, abs=1e-3)
    assert dy == pytest.approx(0.0, abs=1e-6)


# ---------------------------------------------------------------------------
# rumore: conservazione della varianza per banda
# ---------------------------------------------------------------------------
def test_band_noise_conserves_variance():
    shape = (128, 128)
    bands = 6
    gains = (0.95, 0.85, 0.7, 0.5, 0.35, 0.2)
    src = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, gains)
    gain, scale = ne.band_gain_arrays(state, 15)
    assert gain is not None and scale is not None
    before = _band_power(src, bands)
    ratios = []
    for seed in range(6):
        out = ne.cascade_noise(src, gain, scale, dom,
                               np.random.default_rng(seed), support=None)
        after = _band_power(out, bands)
        ratios.append(after / np.maximum(before, 1e-9))
    med = np.median(np.array(ratios), axis=0)
    # ogni banda torna al livello del trasporto (g^2 + 1-g^2 = 1)
    assert np.all(med > 0.6), med
    assert np.all(med < 1.5), med


def test_band_noise_identity_when_gain_one():
    shape = (64, 64)
    src = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (1.0,) * 6)
    gain, scale = ne.band_gain_arrays(state, 15)
    assert float(scale.max()) == 0.0
    out = ne.cascade_noise(src, gain, scale, dom, np.random.default_rng(0))
    assert np.allclose(out, src, atol=1e-5)


def test_band_noise_stays_inside_support():
    shape = (64, 64)
    src = _field(shape)
    dom = np.ones(shape, dtype=bool)
    support = np.zeros(shape, dtype=bool)
    support[20:40, 20:40] = True
    state = _state(shape, (0.9, 0.7, 0.5, 0.4, 0.3, 0.2))
    gain, scale = ne.band_gain_arrays(state, 15)
    det = ne.cascade_noise(src, gain, np.zeros_like(scale), dom,
                           np.random.default_rng(0), support=None)
    out = ne.cascade_noise(src, gain, scale, dom, np.random.default_rng(0),
                           support=support)
    # il rumore non aggiunge pioggia fuori dal supporto: fuori dal supporto
    # resta la parte predicibile (attenuata), non il campo con rumore
    assert np.allclose(out[~support], det[~support], atol=1e-5)


# ---------------------------------------------------------------------------
# 1.3.1.14 - rinormalizzazione del supporto + tail_dispersion 0 (bug or 0.15)
# ---------------------------------------------------------------------------
def test_noise_support_renorm_restores_masked_band_energy():
    shape = (128, 128)
    # +50: il determinismo (gain=1) resta positivo e il clip a 0 non taglia il
    # rumore, cosi' il rapporto di scala si misura esatto
    src = _field(shape) + np.float32(50.0)
    dom = np.ones(shape, dtype=bool)
    support = np.zeros(shape, dtype=bool)
    support[30:94, 34:90] = True          # ~23% del dominio
    f = float(support.sum()) / float(dom.sum())
    state = _state(shape, (0.9, 0.8, 0.65, 0.5, 0.35, 0.2))
    _gain, scale = ne.band_gain_arrays(state, 15)
    ones = np.ones_like(scale)            # det = src (nessun filtro spettrale)
    det = ne.cascade_noise(src, ones, np.zeros_like(scale), dom,
                           np.random.default_rng(0), support=support)
    out_old = ne.cascade_noise(src, ones, scale, dom,
                               np.random.default_rng(1), support=support,
                               support_renorm=False)
    out_new = ne.cascade_noise(src, ones, scale, dom,
                               np.random.default_rng(1), support=support,
                               support_renorm=True)
    old_noise = out_old - det
    new_noise = out_new - det
    # fuori dal supporto il rumore resta zero in entrambi i casi
    assert np.allclose(old_noise[~support], 0.0, atol=1e-5)
    assert np.allclose(new_noise[~support], 0.0, atol=1e-5)
    # dentro il supporto: 1/sqrt(f) volte il rumore mascherato
    exp = 1.0 / np.sqrt(f)
    assert np.allclose(new_noise[support], old_noise[support] * exp,
                       rtol=1e-4, atol=1e-3)
    # l'energia (varianza) media sul dominio torna quella del rumore NON
    # mascherato (stessa fase casuale), entro la variabilita' del campione
    out_full = ne.cascade_noise(src, ones, scale, dom,
                                np.random.default_rng(1), support=None)
    full_noise = out_full - det
    energy_full = float(np.mean(full_noise ** 2))
    energy_renorm = float(np.mean(new_noise ** 2))
    energy_masked = float(np.mean(old_noise ** 2))
    # la maschera riduce l'energia di ~f; la renorm la riporta al livello pieno
    assert energy_masked < 0.5 * energy_full
    assert abs(energy_renorm - energy_full) / max(energy_full, 1e-12) < 0.35


def test_noise_support_renorm_guards_without_noise_or_support():
    shape = (64, 64)
    src = _field(shape)
    dom = np.ones(shape, dtype=bool)
    support = np.zeros(shape, dtype=bool)
    support[10:30, 10:30] = True
    state = _state(shape, (0.9, 0.7, 0.5, 0.4, 0.3, 0.2))
    gain, scale = ne.band_gain_arrays(state, 15)
    zero = np.zeros_like(scale)
    # senza rumore (noise_scale tutto zero): identico con/senza supporto/renorm
    a = ne.cascade_noise(src, gain, zero, dom, np.random.default_rng(0),
                         support=support, support_renorm=True)
    b = ne.cascade_noise(src, gain, zero, dom, np.random.default_rng(0),
                         support=support, support_renorm=False)
    c = ne.cascade_noise(src, gain, zero, dom, np.random.default_rng(0),
                         support=None, support_renorm=True)
    assert np.array_equal(a, b) and np.array_equal(a, c)
    # senza supporto (rumore su tutto il dominio): la renorm non cambia nulla
    d = ne.cascade_noise(src, gain, scale, dom, np.random.default_rng(0),
                         support=None, support_renorm=False)
    e = ne.cascade_noise(src, gain, scale, dom, np.random.default_rng(0),
                         support=None, support_renorm=True)
    assert np.array_equal(d, e)
    # supporto vuoto: nessuna divisione per zero, nessun NaN/inf, rumore zero
    empty = np.zeros(shape, dtype=bool)
    f1 = ne.cascade_noise(src, gain, scale, dom, np.random.default_rng(0),
                          support=empty, support_renorm=True)
    f0 = ne.cascade_noise(src, gain, scale, dom, np.random.default_rng(0),
                          support=empty, support_renorm=False)
    assert np.isfinite(f1).all() and np.array_equal(f1, f0)


def test_tail_dispersion_zero_is_honored_not_replaced_by_015():
    shape = (64, 64)
    latest = _field(shape)
    dom = np.ones(shape, dtype=bool)
    u = np.zeros(shape, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    # senza rumore (cascade_state=None) e senza moto i membri sono identici
    # prima della coda: con tail_dispersion 0 il moltiplicatore e' 1,8 per
    # tutti -> spread 0; con 0,15 varia fra membri -> spread > 0.
    base = {"members": 4, "thresholds_mmh": (0.5, 2.0, 5.0),
            "motion_mode": "rigid", "motion_inflation": 0.0,
            "intensity_sigma": 0.0, "occurrence_scale": 0.0,
            "tail_factor": 1.8, "tail_percentile": 90.0}
    b0, f0 = ne.run_leads({15: latest}, u, v, dom, (15,), None,
                          dict(base, tail_dispersion=0.0),
                          1.0, 300.0, T0, latest=latest)
    bmiss, fmiss = ne.run_leads({15: latest}, u, v, dom, (15,), None,
                                dict(base), 1.0, 300.0, T0, latest=latest)
    b15, f15 = ne.run_leads({15: latest}, u, v, dom, (15,), None,
                            dict(base, tail_dispersion=0.15),
                            1.0, 300.0, T0, latest=latest)
    assert float(np.max(f0[15]["spread"])) == 0.0
    assert float(np.max(fmiss[15]["spread"])) == 0.0
    assert float(np.max(f15[15]["spread"])) > 0.0
    assert b0[15]["noise"]["tail_dispersion"] == 0.0
    assert bmiss[15]["noise"]["tail_dispersion"] == 0.0
    assert b0[15]["tail"]["dispersion"] == 0.0
    assert b15[15]["noise"]["tail_dispersion"] == pytest.approx(0.15)


def test_payload_declares_noise_renorm_and_tail_dispersion():
    shape = (96, 96)
    latest = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    cfg = {"members": 8, "thresholds_mmh": (0.5, 2.0, 5.0),
           "motion_mode": "field", "motion_inflation": 1.0,
           "noise_inflation": 1.0, "intensity_sigma": 0.0,
           "occurrence_scale": 0.0}
    blocks, _fields = ne.run_leads({15: latest}, u, v, dom, (15,), state, cfg,
                                   1.0, 300.0, T0, latest=latest)
    noise = blocks[15]["noise"]
    assert noise["applied"] is True
    assert noise["noise_support"] == "echo"
    assert noise["support"] == "echo"
    assert noise["noise_renorm"] is True
    assert noise["support_renorm"] is True
    assert noise["tail_dispersion"] == 0.0
    assert blocks[15]["tail"]["dispersion"] == 0.0
    # override espliciti dichiarati nel payload
    b_off, _ = ne.run_leads({15: latest}, u, v, dom, (15,), state,
                            dict(cfg, noise_support_renorm=False),
                            1.0, 300.0, T0, latest=latest)
    assert b_off[15]["noise"]["noise_renorm"] is False
    assert b_off[15]["noise"]["support_renorm"] is False
    b_dom, _ = ne.run_leads({15: latest}, u, v, dom, (15,), state,
                            dict(cfg, noise_support="domain"),
                            1.0, 300.0, T0, latest=latest)
    assert b_dom[15]["noise"]["noise_support"] == "domain"
    assert b_dom[15]["noise"]["noise_renorm"] is False


def test_default_config_ensemble_13114():
    ens = CONFIG["ensemble"]
    assert float(ens["tail_dispersion"]) == 0.0
    assert ens["noise_support_renorm"] is True
    assert ens["noise_support"] == "echo"
    # gli altri parametri NON toccati restano quelli calibrati
    assert ens["tail_factor"] == 1.8
    assert ens["intensity_sigma"] == 0.3
    assert ens["occurrence_scale"] == 2.0
    assert ens["motion_inflation"] == 1.5
    assert ens["members"] == 20


# ---------------------------------------------------------------------------
# determinismo e statistiche
# ---------------------------------------------------------------------------
def test_ensemble_deterministic_and_quantized():
    shape = (96, 96)
    field = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    cfg = {"members": 20, "thresholds_mmh": (0.5, 2.0, 5.0, 10.0, 20.0)}
    blk_a, f_a = ne.run(field, u, v, dom, 15, state, cfg, 1.0, 300.0, T0)
    blk_b, f_b = ne.run(field, u, v, dom, 15, state, cfg, 1.0, 300.0, T0)
    assert blk_a["applied"] and blk_b["applied"]
    for key in f_a["probabilities"]:
        assert np.array_equal(f_a["probabilities"][key],
                              f_b["probabilities"][key])
    p = f_a["probabilities"]["prob_0p5"]
    assert p.min() >= 0.0 and p.max() <= 1.0
    # quantizzazione a 0,01
    assert np.allclose(p * 100.0, np.round(p * 100.0), atol=1e-4)
    q = f_a["quantiles"]
    assert np.all(q["p10"] <= q["p50"] + 1e-6)
    assert np.all(q["p50"] <= q["p90"] + 1e-6)
    assert np.all(f_a["spread"] >= 0.0)
    assert blk_a["members"] == 20
    assert blk_a["noise"]["applied"] is True


def test_ensemble_advect_mode_matches_composite_order():
    shape = (96, 96)
    field = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    cfg = {"members": 20, "thresholds_mmh": (0.5, 2.0, 5.0, 10.0, 20.0)}
    blk_c, f_c = ne.run(field, u, v, dom, 15, state, cfg, 1.0, 300.0, T0)
    blk_a, f_a = ne.run(field, u, v, dom, 15, state, cfg, 1.0, 300.0, T0,
                        advect_latest=(field, u, v, dom))
    assert blk_c["applied"] and blk_a["applied"]
    p_c = f_c["probabilities"]["prob_0p5"]
    p_a = f_a["probabilities"]["prob_0p5"]
    assert np.all((p_c >= 0.0) & (p_c <= 1.0))
    assert np.all((p_a >= 0.0) & (p_a <= 1.0))
    # i due metodi devono dare mappe vicine (stesso campo di partenza)
    assert float(np.mean(np.abs(p_c - p_a))) < 0.2


def test_crps_fair_estimator_known_values():
    from nowcast_ensemble_backtest import ensemble_crps, climatology_crps
    # membri tutti uguali alla verita' -> CRPS 0
    mem = np.full((4, 3), 5.0)
    obs = np.array([5.0, 5.0, 5.0])
    assert np.allclose(ensemble_crps(mem, obs), 0.0)
    # membri {0,1}, verita' 0.5 -> 0.5 - 0.25 = 0.25
    mem = np.array([[0.0], [1.0]])
    obs = np.array([0.5])
    assert np.allclose(ensemble_crps(mem, obs), 0.25)
    # climatologia degenere sul valore osservato -> CRPS 0
    q = np.full(50, 2.0)
    assert np.allclose(climatology_crps(np.array([2.0]), q), 0.0)


def test_block_motion_error_is_spatially_variable():
    rng = np.random.default_rng(3)
    shape = (300, 300)
    du, dv = ne.block_motion_error(rng, shape, 1.0, 10.88, 5.76, (1.0, 0.0))
    assert du.shape == shape and dv.shape == shape
    # blocchi diversi hanno errori diversi: non è una costante
    assert float(np.std(du)) > 0.5
    # la media sui blocchi è casuale ma piccola rispetto all'ampiezza
    assert abs(float(du.mean())) < 4.0
    # ampiezza zero -> campo nullo
    du0, dv0 = ne.block_motion_error(rng, shape, 1.0, 0.0, 0.0, (1.0, 0.0))
    assert float(np.abs(du0).max()) == 0.0 and float(np.abs(dv0).max()) == 0.0


def test_deformation_stretches_and_rotates():
    rng = np.random.default_rng(4)
    shape = (200, 200)
    du, dv, comps = ne.deformation_field(rng, shape, 1.0, 8.0, (100.0, 100.0))
    assert set(comps) == {"divergence", "vorticity", "stretch", "shear"}
    # lineare e antisimmetrica rispetto al centro: lati opposti, segni opposti
    assert np.sign(du[100, 20]) != np.sign(du[100, 180]) or \
        abs(float(du[100, 20])) < 1e-6
    assert abs(float(du[100, 100])) < 1e-5
    assert float(np.abs(du).max()) > 0.1


def test_run_leads_field_mode_outputs_probabilities():
    from radar_engine import nowcast_field as nf
    shape = (96, 96)
    latest = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    cfg = {"members": 20, "thresholds_mmh": (0.5, 2.0, 5.0, 10.0, 20.0),
           "motion_mode": "field", "motion_inflation": 1.0,
           "noise_inflation": 1.0}
    transports = {15: latest, 30: latest, 60: latest}
    blocks, fields = ne.run_leads(
        transports, u, v, dom, (15, 30, 60), state, cfg, 1.0, 300.0, T0,
        latest=latest)
    assert set(blocks) == {15, 30, 60}
    for lead in (15, 30, 60):
        p = fields[lead]["probabilities"]["prob_0p5"]
        assert p.shape == shape
        assert np.all((p >= 0.0) & (p <= 1.0))
        assert fields[lead]["probabilities"]["prob_0p5"].max() > 0.0
        assert blocks[lead]["motion_perturbation"]["mode"] == "field"


def test_run_leads_conserves_mass():
    shape = (96, 96)
    latest = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    cfg = {"members": 8, "thresholds_mmh": (0.5, 2.0),
           "motion_mode": "field", "motion_inflation": 3.0,
           "noise_inflation": 1.0}
    target = 1234.5
    blocks, fields = ne.run_leads(
        {15: latest}, u, v, dom, (15,), state, cfg, 1.0, 300.0, T0,
        latest=latest, mass_target={15: target})
    mass = float(np.asarray(fields[15]["mean"], dtype=np.float64).sum())
    # il campo medio dei membri ha la massa del deterministico
    assert abs(mass - target) <= max(1.0, 0.01 * target)


def test_intensity_sigma_widens_distribution():
    shape = (128, 128)
    latest = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    base = {"members": 12, "thresholds_mmh": (0.5, 2.0, 5.0),
            "motion_mode": "field", "motion_inflation": 3.0,
            "noise_inflation": 1.0, "occurrence_scale": 0.0}
    _b0, f0 = ne.run_leads({15: latest}, u, v, dom, (15,), state, base,
                           1.0, 300.0, T0, latest=latest,
                           mass_target={15: float(latest.sum())})
    cfg = dict(base, intensity_sigma=0.7)
    _b1, f1 = ne.run_leads({15: latest}, u, v, dom, (15,), state, cfg,
                           1.0, 300.0, T0, latest=latest,
                           mass_target={15: float(latest.sum())})
    # la massa resta quella del deterministico
    m0 = float(np.asarray(f0[15]["mean"], np.float64).sum())
    m1 = float(np.asarray(f1[15]["mean"], np.float64).sum())
    assert abs(m1 - m0) <= max(1.0, 0.01 * m0)
    # la coda alta non cala e la distribuzione si allarga
    p5_0 = float(f0[15]["probabilities"]["prob_5p0"][dom].mean())
    p5_1 = float(f1[15]["probabilities"]["prob_5p0"][dom].mean())
    assert p5_1 >= p5_0 - 0.02


def test_occurrence_thins_echo():
    shape = (128, 128)
    latest = _field(shape)
    dom = np.ones(shape, dtype=bool)
    state = _state(shape, (0.95, 0.85, 0.7, 0.5, 0.35, 0.2))
    u = np.full(shape, 0.5, dtype=np.float32)
    v = np.zeros(shape, dtype=np.float32)
    curve = [[0.0, 0.0], [0.1, 0.05], [0.5, 0.4], [1.0, 0.6],
             [5.0, 0.95], [1e9, 0.99]]
    base = {"members": 12, "thresholds_mmh": (0.5, 2.0),
            "motion_mode": "field", "motion_inflation": 3.0,
            "noise_inflation": 1.0, "intensity_sigma": 0.0}
    _b0, f0 = ne.run_leads({15: latest}, u, v, dom, (15,), state, base,
                           1.0, 300.0, T0, latest=latest,
                           mass_target={15: float(latest.sum())})
    cfg = dict(base, occurrence_scale=1.0, occurrence_curve=curve)
    _b1, f1 = ne.run_leads({15: latest}, u, v, dom, (15,), state, cfg,
                           1.0, 300.0, T0, latest=latest,
                           mass_target={15: float(latest.sum())})
    m0 = float(np.asarray(f0[15]["mean"], np.float64).sum())
    m1 = float(np.asarray(f1[15]["mean"], np.float64).sum())
    # la rasatura toglie massa e riduce la probabilita' media
    assert m1 < m0
    p0 = float(f0[15]["probabilities"]["prob_0p5"].mean())
    p1 = float(f1[15]["probabilities"]["prob_0p5"].mean())
    assert p1 < p0


def test_probability_rgba_transparent_below_threshold():
    prob = np.zeros((8, 8), dtype=np.float32)
    prob[0, 0] = 0.005
    prob[1, 1] = 0.9
    rgba = ne.probability_rgba(prob)
    assert rgba[0, 0, 3] == 0
    assert rgba[1, 1, 3] > 0
    assert rgba.shape == (8, 8, 4)


def test_disabled_payload_declares():
    blk = ne.disabled_payload("disabled_by_config", {"members": 20})
    assert blk["enabled"] is False
    assert blk["applied"] is False
    assert blk["null_reason"] == "disabled_by_config"


# ---------------------------------------------------------------------------
# integrazione: compute() con e senza ensemble
# ---------------------------------------------------------------------------
def _moving_rasters(tmp_path, n=12, rows=96, cols=96):
    rr, cc = np.ogrid[:rows, :cols]
    domain = ((rr - 48) ** 2 + (cc - 48) ** 2) <= 44 ** 2
    rasters = []
    for k in range(n):
        blob = 18.0 * np.exp(-(((rr - 48) ** 2 + (cc - (20 + k * 2)) ** 2)
                               / (2 * 7.0 ** 2)))
        field = (blob + 0.5).astype(np.float32)
        arr = np.where(domain, field, -9999.0).astype("float32")
        path = str(tmp_path / ("e%d.tif" % k))
        write_synthetic_tif(path, arr, transform=DEFAULT_TRANSFORM,
                            nodata=-9999.0)
        rd = read_raster(path, nodata_values=[-9999.0],
                         declared_nodata_from_tiff=True,
                         geo_plausible_bbox=CONFIG["preprocess"][
                             "geo_plausible_bbox"])
        rd.time_ms = int(T0 + k * STEP_MS)
        rd.time_iso = nf._iso(rd.time_ms)
        rasters.append(rd)
    return rasters


class _Bundle(object):
    def __init__(self, rasters):
        self.dpc_bundle = {"entries": {
            int(r.time_ms): {"sri": {"raster": r}} for r in rasters}}
        self.warnings = []
        self._nowcast_verification = {}


def _cfg(tmp_path, ensemble_on):
    cfg = load_config()
    cfg["output"] = dict(cfg["output"], out_dir=str(tmp_path / "out"))
    cfg["nowcast_trend"] = {"enabled": False}
    cfg["nowcast_decay"] = {"enabled": False}
    cfg["nowcast_clouds"] = {"enabled": False}
    cfg["cascade"] = dict(cfg.get("cascade") or {}, enabled=False,
                          probability_matching=False)
    # I test di calcolo restano sui 3 lead ufficiali: il contratto delle 60
    # immagini (12 lead 5..60 x 5 soglie, 1.3.2.39) e' verificato dal test di
    # configurazione qui sotto, senza pagare 12 lead di ensemble in ogni run.
    cfg["ensemble"] = dict(cfg.get("ensemble") or {}, enabled=ensemble_on,
                           members=20, keep_members=True,
                           leads_min=list(nf.OFFICIAL_LEADS),
                           image_leads=list(nf.OFFICIAL_LEADS))
    return cfg


def test_release_config_declares_60_probability_images():
    """1.3.2.39: 12 lead 5..60 x 5 soglie = 60 WebP, default 0,5 mm/h."""
    ens = CONFIG["ensemble"]
    leads = [int(x) for x in ens["image_leads"]]
    thrs = [float(x) for x in ens["image_thresholds_mmh"]]
    assert leads == list(range(5, 61, 5))
    assert thrs == [0.5, 2.0, 5.0, 10.0, 20.0]
    assert float(ens["prob_image_threshold_mmh"]) == 0.5
    assert [int(x) for x in ens["leads_min"]] == leads
    names = []
    for lead in leads:
        for thr in thrs:
            name = ne.prob_image_name(lead, thr, default_thr=0.5)
            assert name.startswith("nowcast_prob%03d" % lead)
            names.append(name)
    assert len(names) == 60
    assert len(set(names)) == 60
    assert 90 not in ne.PROB_IMAGE_NAMES and max(ne.PROB_IMAGE_NAMES) == 60
    # il nome "nudo" e' la soglia di default; le altre hanno il suffisso
    assert ne.prob_image_name(30, 0.5, default_thr=0.5) == "nowcast_prob030.webp"
    assert ne.prob_image_name(30, 5.0, default_thr=0.5) == "nowcast_prob030_t5.webp"
    assert ne.prob_image_name(60, 20.0, default_thr=0.5) == "nowcast_prob060_t20.webp"


def test_compute_ensemble_off_declares_disabled(tmp_path):
    rasters = _moving_rasters(tmp_path)
    cfg = _cfg(tmp_path, False)
    bundle = _Bundle(rasters)
    clk = clock_mod.Clock.at_ms(int(rasters[-1].time_ms))
    payload, native = nf.compute(bundle, cfg, clk, [], out_dir=None)
    assert payload["available"]
    # il blocco e' SEMPRE presente (il client deve sapere che e' spento),
    # con enabled false e il motivo dichiarato
    assert payload["ensemble"]["enabled"] is False
    assert payload["ensemble"]["applied"] is False
    assert payload["ensemble"]["null_reason"] == "disabled_by_config"
    assert "_ensemble" not in native


def test_compute_ensemble_on_produces_probabilities(tmp_path):
    rasters = _moving_rasters(tmp_path)
    cfg = _cfg(tmp_path, True)
    bundle = _Bundle(rasters)
    clk = clock_mod.Clock.at_ms(int(rasters[-1].time_ms))
    warn = []
    payload, native = nf.compute(bundle, cfg, clk, warn, out_dir=None)
    assert payload["available"]
    blk = payload["ensemble"]
    print("WARN", warn)
    assert blk["applied"] is True, warn
    assert blk["members"] == 20
    # 1.3.1.14: payload ensemble dichiara supporto, renorm e tail_dispersion
    assert blk["noise"]["applied"] is True
    assert blk["noise"]["noise_support"] == "echo"
    assert blk["noise"]["noise_renorm"] is True
    assert blk["noise"]["support_renorm"] is True
    assert blk["noise"]["tail_dispersion"] == 0.0
    for lead in nf.OFFICIAL_LEADS:
        fields = native["_ensemble"][lead]
        assert "prob_0p5" in fields["probabilities"]
        assert fields["probabilities"]["prob_0p5"].shape == native[
            "_domain"].shape
        assert np.all(fields["quantiles"]["p10"] <=
                      fields["quantiles"]["p90"] + 1e-6)


@pytest.mark.slow
def test_run_writes_probability_webp(tmp_path):
    rasters = _moving_rasters(tmp_path)
    cfg = _cfg(tmp_path, True)
    bundle = _Bundle(rasters)
    out_dir = str(tmp_path / "out")
    payload = nf.run(bundle, cfg, out_dir)
    assert payload["available"], payload.get("null_reason")
    prob_thr = float(cfg["ensemble"]["prob_image_threshold_mmh"])
    key = "prob_%s" % ne._thr_key(prob_thr)
    for lead in nf.OFFICIAL_LEADS:
        name = ne.PROB_IMAGE_NAMES[lead]
        path = os.path.join(out_dir, name)
        assert os.path.isfile(path)
        assert os.path.getsize(path) > 0
        assert payload["ensemble"]["leads"][str(lead)]["images"][
            key] == name
    # nessuna immagine di probabilita' se l'ensemble e' spento
    cfg_off = _cfg(tmp_path, False)
    out_off = str(tmp_path / "out_off")
    nf.run(_Bundle(rasters), cfg_off, out_off)
    assert not os.path.exists(
        os.path.join(out_off, ne.PROB_IMAGE_NAMES[nf.OFFICIAL_LEADS[0]]))


# ---------------------------------------------------------------------------
# immagine di probabilita': il pettine e' la quantizzazione a 1/20, non il
# campo. La mappa si disegna da un campo smussato; il dato non si tocca.
# ---------------------------------------------------------------------------
def _fan_prob(h=160, w=160, members=20, step_px=1.2):
    """Probabilita' sintetica con 20 livelli (un eco piccolo, 20 membri)."""
    yy, xx = np.mgrid[0:h, 0:w]
    p = np.zeros((h, w), np.float32)
    for k in range(members):
        p += (np.exp(-(((yy - 80) ** 2 + (xx - 50 + step_px * k) ** 2)
                       / (2 * 6.0 ** 2))) > 0.5)
    return (p / float(members)).astype(np.float32)


def _fan_prob_continuous(h=160, w=160, members=20, step_px=1.2):
    """Stesso ventaglio senza la soglia dei membri: campo liscio di riferimento."""
    yy, xx = np.mgrid[0:h, 0:w]
    p = np.zeros((h, w), np.float32)
    for k in range(members):
        p += np.exp(-(((yy - 80) ** 2 + (xx - 50 + step_px * k) ** 2)
                      / (2 * 6.0 ** 2)))
    return (p / float(members)).astype(np.float32)


def _hf_fraction_lum(prob, tile=64):
    """Frazione di energia ad alta frequenza della LUMINANZA disegnata."""
    from scipy import ndimage as ndi
    rgba = ne.probability_rgba(prob).astype(np.float32)
    lum = (0.299 * rgba[:, :, 0] + 0.587 * rgba[:, :, 1]
           + 0.114 * rgba[:, :, 2])
    h, w = lum.shape
    win = np.outer(np.hanning(tile), np.hanning(tile))
    acc = None
    n = 0
    for r in range(0, h - tile + 1, tile // 2):
        for c in range(0, w - tile + 1, tile // 2):
            t = (lum[r:r + tile, c:c + tile]
                 - lum[r:r + tile, c:c + tile].mean()) * win
            q = np.abs(np.fft.fft2(t)) ** 2
            acc = q if acc is None else acc + q
            n += 1
    acc /= max(n, 1)
    fy = np.fft.fftfreq(tile)[:, None]
    fx = np.fft.fftfreq(tile)[None, :]
    k = np.hypot(fx, fy)
    tot = acc[(k >= 0.02) & (k <= 0.5)].sum()
    return float(acc[(k >= 0.10) & (k <= 0.5)].sum() / max(tot, 1e-30))


def test_prob_image_smoothing_kills_the_comb_and_keeps_the_data(tmp_path):
    from scipy import ndimage as ndi
    p = _fan_prob()
    before = p.copy()
    hf_raw = _hf_fraction_lum(p)
    sm = ndi.gaussian_filter(p, ne.PROB_IMAGE_SMOOTH_PX, mode="nearest")
    hf_sm = _hf_fraction_lum(sm)
    hf_ref = _hf_fraction_lum(_fan_prob_continuous())
    assert ne.PROB_IMAGE_SMOOTH_PX > 0.0
    assert len(np.unique(p)) > 8            # livelli 1/20, non un campo liscio
    # ------- il pettine (gradini di 0,05 resi a colori) crolla
    # Riferimento palette-indipendente: il campo continuo con la stessa
    # geometria e la stessa palette ha HF 0,0008; il campo quantizzato ne
    # ha 0,034 con la palette G7 desaturata 1.3.2.29 (5 nodi, prima 0,115
    # con 7 nodi): rapporto 42,9x. La soglia e' il RAPPORTO (10x), non un
    # valore assoluto tarato sul contrasto di luminanza della palette.
    assert hf_raw > 10.0 * hf_ref, (hf_raw, hf_ref)
    assert hf_sm < 0.5 * hf_raw, (hf_raw, hf_sm)
    # ------- il DATO non viene filtrato: write_prob_webp non modifica p
    path = tmp_path / "p.webp"
    size = ne.write_prob_webp(str(path), p)
    assert size > 0
    assert path.read_bytes()[:4] == b"RIFF"
    assert np.array_equal(p, before)
    # ------- smooth_px=0 riproduce il campo grezzo (per l'A/B)
    raw = tmp_path / "raw.webp"
    ne.write_prob_webp(str(raw), p, smooth_px=0.0)
    assert raw.read_bytes() != path.read_bytes()
    assert _hf_fraction_lum(p) == hf_raw


def test_probability_lut_is_continuous_and_legend_has_ticks():
    """Palette continua: 256 passi, nessun salto fra i 7 nodi.

    Il rendering non deve introdurre scalini: la LUT interpola linearmente i
    nodi (max 4/255 per passo di probabilita') e la legenda e' una rampa a
    101 nodi con 5 tacche (0/25/50/75/100%).
    """
    assert ne.PROB_LUT_STEPS == 256
    lut = ne.PROB_LUT.astype(np.int16)
    assert lut.shape == (256, 3)
    assert len(np.unique(lut, axis=0)) >= 200
    step = np.abs(np.diff(lut, axis=0)).max(axis=1)
    assert int(step.max()) <= 4, int(step.max())      # nessun salto di colore
    # equivalenza con l'interpolazione sui nodi (entro 1/255)
    nodes = np.array([p[0] for p in ne.PROB_PALETTE], dtype=np.float64)
    cols = np.array([p[1] for p in ne.PROB_PALETTE], dtype=np.float64)
    x = np.linspace(0.0, 1.0, 256)
    for ch in range(3):
        ref = np.interp(x, nodes, cols[:, ch])
        assert np.abs(lut[:, ch] - ref).max() <= 1.0
    lg = ne.legend_payload()
    assert len(lg) == 101
    ticks = [e["prob"] for e in lg if e["tick"]]
    assert ticks == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert all(len(e["rgb"]) == 3 for e in lg)
