# -*- coding: utf-8 -*-
"""1.3.0.91 — BWER con profilo CAPPI reale + rumore di banda senza cascata.

Copre:
  * `severe_stack.column_profile` (2/4/6 km) e i suoi motivi di null;
  * `advanced.bwer_candidate(profile=...)` con `gates` popolati e
    `profile_reason` propagato;
  * i guadagni g_b(n)=rho_b(n) con ancora rho(0)=1;
  * `nowcast_ensemble.band_state_from_gains` + `run_leads` con e senza rumore,
    con il metodo dichiarato (`motion_perturbation` quando il rumore manca).
"""
import numpy as np

from radar_engine import advanced as adv
from radar_engine import nowcast_ensemble as ens
from radar_engine import nowcast_field as nf
from radar_engine import severe_stack as ss


def _field(value, shape=(4, 4)):
    return np.full(shape, float(value), dtype="float32")


def _profile_levels(low, mid, high, shape=(4, 4)):
    return {2.0: _field(low, shape), 4.0: _field(mid, shape),
            6.0: _field(high, shape)}


# ---------------------------------------------------------------------------
# column_profile
# ---------------------------------------------------------------------------
def test_column_profile_reads_the_three_levels():
    levels = _profile_levels(40.0, 25.0, 50.0)
    prof = ss.column_profile(levels)
    assert prof["null_reason"] is None
    assert prof["low_dbz"] == 40.0
    assert prof["mid_dbz"] == 25.0
    assert prof["high_dbz"] == 50.0
    assert prof["heights_km"] == [2.0, 4.0, 6.0]
    assert prof["cappi_levels_valid"] == 3
    assert prof["column_source"] == "window"
    assert prof["no_echo_levels"] == []


def test_column_profile_picks_the_strongest_low_column():
    levels = _profile_levels(20.0, 10.0, 10.0)
    levels[2.0][2, 3] = 45.0
    levels[4.0][2, 3] = 20.0
    levels[6.0][2, 3] = 50.0
    prof = ss.column_profile(levels)
    assert prof["column"] == [2, 3]
    assert prof["low_dbz"] == 45.0


def test_column_profile_no_echo_mid_uses_declared_floor():
    levels = _profile_levels(40.0, ss.DPC_NODATA_NO_ECHO, 50.0)
    prof = ss.column_profile(levels)
    assert prof["null_reason"] is None
    assert prof["mid_dbz"] == ss.BWER_NO_ECHO_DBZ
    assert prof["no_echo_levels"] == ["mid_dbz"]
    assert prof["column_dbz_measured"]["mid"] is None


def test_column_profile_reasons_are_distinct():
    # 0 pixel in copertura -> motivo "no data", non "meno di 4 livelli"
    prof = ss.column_profile(_profile_levels(
        ss.DPC_NODATA_OUT_OF_COVERAGE, ss.DPC_NODATA_OUT_OF_COVERAGE,
        ss.DPC_NODATA_OUT_OF_COVERAGE))
    assert prof["null_reason"] == "no_cappi_coverage_in_window"
    assert prof["coverage_pixels"] == 0
    # copertura solo a 2 e 4 km -> profilo incompleto (non "assente")
    prof2 = ss.column_profile(_profile_levels(
        40.0, 25.0, ss.DPC_NODATA_OUT_OF_COVERAGE))
    assert prof2["null_reason"] == "cappi_levels_incomplete_in_window"
    # manca proprio un livello CAPPI -> profile_level_missing
    prof3 = ss.column_profile({2.0: _field(40.0), 6.0: _field(50.0)})
    assert prof3["null_reason"] == "profile_level_missing"
    # le tre quote coprono ma a 2 km non c'e' eco -> nessun core
    prof4 = ss.column_profile(_profile_levels(
        ss.DPC_NODATA_NO_ECHO, 20.0, 50.0))
    assert prof4["null_reason"] == "no_echo_at_low_level"


def test_column_profile_uses_the_cell_mask():
    levels = _profile_levels(30.0, 20.0, 10.0)
    levels[2.0][0, 0] = 55.0          # fuori dalla maschera
    mask = np.zeros((4, 4), dtype=bool)
    mask[3, 3] = True
    prof = ss.column_profile(levels, mask=mask)
    assert prof["column_source"] == "cell_mask"
    assert prof["column"] == [3, 3]
    assert prof["low_dbz"] == 30.0


# ---------------------------------------------------------------------------
# bwer_candidate con il profilo
# ---------------------------------------------------------------------------
def test_bwer_gates_populated_with_profile():
    prof = ss.column_profile(_profile_levels(40.0, 25.0, 50.0))
    f = adv.bwer_candidate({}, cappi_levels=10, profile=prof)
    assert f["candidate"] is True
    assert f["gates"] == {"high_echo_ge_45": True,
                          "weak_channel_ge_margin": True}
    assert f["values"] == {"low_dbz": 40.0, "mid_dbz": 25.0,
                           "high_dbz": 50.0}
    assert f["heights_km"] == [2.0, 4.0, 6.0]
    assert f["quality"] == "A_observed"


def test_bwer_gate_false_is_measured_not_null():
    prof = ss.column_profile(_profile_levels(40.0, 35.0, 30.0))
    f = adv.bwer_candidate({}, cappi_levels=10, profile=prof)
    assert f["candidate"] is False
    assert f["gates"] == {"high_echo_ge_45": False,
                          "weak_channel_ge_margin": False}
    assert f["null_reason"] is None


def test_bwer_profile_reason_is_propagated():
    f = adv.bwer_candidate({}, cappi_levels=10, profile=None,
                           profile_reason="no_cappi_coverage_in_window")
    assert f["value"] is None
    assert f["null_reason"] == "no_cappi_coverage_in_window"
    assert f["gates"] == {}


# ---------------------------------------------------------------------------
# rumore di banda senza cascata
# ---------------------------------------------------------------------------
def test_band_gains_from_measured_rho_and_anchor():
    gains = nf._band_gains_by_lead(nf.SPECTRAL_RHO, (5, 30, 60, 90))
    assert set(gains) == {5, 30, 60, 90}
    # ordine di `_half_band_index`: 0 = >=64 px ... 5 = 2-4 px
    assert gains[30][0] == 0.853          # 64+ km, ancora MISURATA a +30
    assert gains[30][5] == 0.016          # 2-4 km, ancora MISURATA a +30
    assert gains[90][5] == 0.007
    # ancora rho(0)=1: al lead 5 la banda fine e' ancora molto coerente
    assert gains[5][5] > 0.5
    assert all(0.0 <= g <= 1.0 for row in gains.values() for g in row)


def test_band_state_and_gain_arrays():
    dom = np.ones((64, 64), dtype="float32")
    state = ens.band_state_from_gains(
        {30: [0.8, 0.5, 0.2, 0.1, 0.05, 0.01]}, dom)
    g, nscale = ens.band_gain_arrays(state, 30)
    assert g.shape == (64, 33)
    assert nscale.shape == g.shape
    assert g[0, 0] == 1.0                 # DC sempre coerente
    assert nscale[0, 0] == 0.0
    assert float(g.min()) >= 0.0 and float(g.max()) <= 1.0
    assert ens.band_gain_arrays(None, 30) == (None, None)


def _run_with_state(state, reason=None):
    shape = (48, 48)
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]]
    # blob con struttura spaziale: un campo COSTANTE non ha potenza di banda e
    # il rumore (fase casuale) sarebbe correttamente nullo.
    field = (8.0 * np.exp(-((yy - 24.0) ** 2 + (xx - 24.0) ** 2) / 60.0)
             ).astype("float32")
    zeros = np.zeros(shape, dtype="float32")
    domain = np.ones(shape, dtype=bool)
    cfg = {"members": 4, "thresholds_mmh": (0.5,), "motion_inflation": 0.0,
           "noise_support": "echo", "fft_workers": 1,
           "band_gains_source": "measured_rho_6_anchors"}
    if reason:
        cfg["band_noise_null_reason"] = reason
    blocks, fields = ens.run_leads(
        {30: field}, zeros, zeros, domain, (30,), state, cfg,
        1.0, 300.0, 1764622800000, latest=field,
        mass_target={30: float(field.sum())})
    return blocks[30], fields[30]


def test_run_leads_applies_band_noise_and_declares_the_method():
    dom = np.ones((48, 48), dtype="float32")
    state = ens.band_state_from_gains(
        {30: [0.8, 0.5, 0.2, 0.1, 0.05, 0.01]}, dom)
    block, fields = _run_with_state(state)
    assert block["noise"]["applied"] is True
    assert block["noise"]["gains_source"] == "measured_rho_6_anchors"
    assert block["noise"]["bands"] == 6
    assert block["method"] == ens.METHOD_FULL
    members = np.asarray(fields["members"])
    assert members.shape == (4, 48, 48)
    # il rumore deve cambiare i membri rispetto al campo costante
    assert float(np.mean(np.std(members, axis=0))) > 0.0


def test_run_leads_without_state_declares_motion_only():
    block, _fields = _run_with_state(None, reason="disabled_by_config")
    assert block["noise"]["applied"] is False
    assert block["noise"]["null_reason"] == "disabled_by_config"
    assert block["method"] == ens.METHOD_MOTION
