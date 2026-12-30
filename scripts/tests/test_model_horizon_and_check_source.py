# -*- coding: utf-8 -*-
"""Orizzonte del modello + decisione del check leggero (polling mappe).

Nessuna rete: si testano le funzioni pure. Il check completo (2 GET) e' stato
misurato a parte contro gli endpoint reali; qui si blocca la REGOLA.
"""
import importlib.util
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FV = os.path.join(REPO_ROOT, "scripts", "forecast_v2")


def _load(name):
    path = os.path.join(FV, name + ".py")
    spec = importlib.util.spec_from_file_location(name + "_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load("model_horizon")
C = _load("check_source")


def test_orizzonti_misurati():
    # Valori dal meta.json dei run completati Open-Meteo (2026-12-01).
    assert H.model_horizon_frames("ecmwf_ifs025") == 85
    assert H.model_horizon_frames("dwd_icon") == 113
    assert H.model_horizon_frames("dwd_icon_eu") == 93
    assert H.model_horizon_frames("dwd_icon_d2") == 49
    assert H.model_horizon_frames("ncep_gfs025") == 209
    assert H.model_horizon_frames("ncep_gfs013") == 209
    assert H.model_horizon_frames("meteofrance_arpege_world025") == 67
    assert H.model_horizon_frames("sconosciuto") is None


def test_expected_e_pavimento_ma_la_sorgente_puo_allungare():
    # prefisso 50 -> orizzonte 85
    assert H.expected_frames_for("ecmwf_ifs025", 50) == 85
    # sorgente piu' lunga della tabella: vince la sorgente
    assert H.expected_frames_for("ecmwf_ifs025", 90) == 90
    # dominio ignoto: comportamento storico (quello che dichiara la sorgente)
    assert H.expected_frames_for("sconosciuto", 42) == 42
    assert H.expected_frames_for("sconosciuto") is None


def _src(ref, completed=False, n=50):
    return {"reference_time": ref, "completed": completed,
            "valid_times": ["x"] * n}


def _state(ref, source_completed=False, frames=50, expected=85, complete=False,
           tries=0):
    return {"reference_time": ref, "source_completed": source_completed,
            "frames_published": frames, "expected_frames": expected,
            "complete": complete, "completion_tries": tries}


def test_check_no_state_go():
    go, reason = C.decide_one(_src("2026-12-01T00:00:00Z"), None)
    assert go is True and reason == "no_state"


def test_check_run_nuovo_go():
    go, reason = C.decide_one(_src("2026-12-01T06:00:00Z"),
                              _state("2026-12-01T00:00:00Z"))
    assert go is True and reason == "new_run"


def test_check_stesso_run_senza_frame_nuove_no():
    # La sorgente dichiara gli STESSI frame che abbiamo gia' pubblicato:
    # non c'e' nulla da completare.
    go, reason = C.decide_one(_src("2026-12-01T00:00:00Z", False, 50),
                              _state("2026-12-01T00:00:00Z", False, 50))
    assert go is False and reason == "same_run"


def test_check_completamento_go():
    # CASO REALE 2026-11-30 12Z: pubblicato 50/85, la sorgente ne offre 85.
    # Il vecchio `same_run` guardava solo source_completed e lasciava il run
    # troncato per sempre: ora il gate guarda anche il NOSTRO state.
    go, reason = C.decide_one(_src("2026-11-30T12:00:00Z", True, 85),
                              _state("2026-11-30T12:00:00Z", True, 50, 85,
                                     complete=False))
    assert go is True and reason == "completion"


def test_check_completamento_da_meta_quando_in_progress_non_cresce(monkeypatch):
    # `in-progress.json` puo' dichiarare lo stesso prefisso dello state; il
    # conteggio aggiornato sta nel `meta.json` del run (85 frame).
    ref = "2026-11-30T12:00:00Z"
    meta_url = C.run_meta_url("ecmwf_ifs025", ref)

    def fake_fetch(url, timeout=20):
        if url == meta_url:
            return ({"reference_time": ref, "completed": True,
                     "valid_times": ["x"] * 85}, None)
        return None, "http_404"

    monkeypatch.setattr(C, "fetch_json", fake_fetch)
    go, reason = C.decide_one(
        _src(ref, True, 50), _state(ref, True, 50, 85, complete=False),
        domain="ecmwf_ifs025", timeout=1)
    assert go is True and reason == "completion"


def test_check_completamento_tetto_raggiunto_no():
    go, reason = C.decide_one(
        _src("2026-11-30T12:00:00Z", True, 85),
        _state("2026-11-30T12:00:00Z", True, 50, 85, complete=False, tries=3))
    assert go is False and reason == "completion_exhausted"


def test_check_completamento_penultimo_tentativo_go():
    go, reason = C.decide_one(
        _src("2026-11-30T12:00:00Z", True, 85),
        _state("2026-11-30T12:00:00Z", True, 50, 85, complete=False, tries=2))
    assert go is True and reason == "completion"


def test_check_sorgente_completata_go():
    go, reason = C.decide_one(_src("2026-12-01T00:00:00Z", True, 85),
                              _state("2026-12-01T00:00:00Z", False, 83))
    assert go is True and reason == "source_completed"


def test_check_gia_completato_no():
    go, reason = C.decide_one(_src("2026-12-01T00:00:00Z", True, 85),
                              _state("2026-12-01T00:00:00Z", True, 85,
                                     complete=True))
    assert go is False and reason == "same_run"


def test_check_sorgente_indietro_no():
    go, reason = C.decide_one(_src("2026-11-30T18:00:00Z"),
                              _state("2026-12-01T00:00:00Z"))
    assert go is False and reason == "source_behind"


def test_check_sorgente_illeggibile_fail_open():
    go, reason = C.decide_one({}, None)
    assert go is True and reason == "source_manifest_invalid"


def test_run_piu_domini_va_avanti_se_uno_e_nuovo(monkeypatch):
    payloads = {
        "a": {"reference_time": "2026-12-01T00:00:00Z", "completed": True,
              "valid_times": ["x"] * 10},
        "b": {"reference_time": "2026-12-01T06:00:00Z", "completed": False,
              "valid_times": ["x"] * 5},
    }
    states = {
        "a": _state("2026-12-01T00:00:00Z", True, 10, 10, True),
        "b": _state("2026-12-01T00:00:00Z", False, 5, 10, False),
    }

    def fake_fetch(url, timeout=20):
        if "in-progress.json" in url:
            for key in payloads:
                if "/%s/" % key in url:
                    return payloads[key], None
        for key in states:
            if "/data/fm2/%s/" % key in url:
                return states[key], None
        return None, "http_404"

    monkeypatch.setattr(C, "fetch_json", fake_fetch)
    data = C.run(["a", "b"], "fm2-test", "owner/repo", timeout=1)
    assert data["go"] is True
    by = {r["domain"]: r for r in data["results"]}
    assert by["a"]["go"] is False and by["a"]["reason"] == "same_run"
    assert by["b"]["go"] is True and by["b"]["reason"] == "new_run"


def test_run_fail_open_se_la_sorgente_non_risponde(monkeypatch):
    monkeypatch.setattr(C, "fetch_json",
                        lambda url, timeout=20: (None, "URLError: down"))
    data = C.run(["ecmwf_ifs025"], "fm2-ecmwf", "owner/repo", timeout=1)
    assert data["go"] is True
    assert data["results"][0]["reason"] == "source_unavailable"


# --------------------------------------------------------------------------- #
# Quota neve companion (ncep_gfs013 <- ncep_gfs025): gate di backfill
# --------------------------------------------------------------------------- #
def _qstate(ref, missing, tries, complete=True):
    st = _state(ref, source_completed=True, frames=209, expected=209,
                complete=complete)
    st["quota_missing_frames"] = missing
    st["quota_backfill_tries"] = tries
    return st


def test_check_quota_backfill_go_finche_sotto_il_tetto():
    ref = "2026-12-01T00:00:00Z"
    src = _src(ref, True, 209)
    for tries in range(0, C.MAX_QUOTA_BACKFILL_TRIES):
        go, reason = C.decide_one(src, _qstate(ref, 5, tries))
        assert go is True and reason == "quota_backfill", (tries, reason)


def test_check_quota_backfill_esaurito_no():
    ref = "2026-12-01T00:00:00Z"
    src = _src(ref, True, 209)
    st = _qstate(ref, 5, C.MAX_QUOTA_BACKFILL_TRIES)
    go, reason = C.decide_one(src, st)
    assert go is False and reason == "quota_backfill_exhausted"


def test_check_quota_zero_resta_same_run():
    ref = "2026-12-01T00:00:00Z"
    src = _src(ref, True, 209)
    go, reason = C.decide_one(src, _qstate(ref, 0, 0))
    assert go is False and reason == "same_run"


def test_check_quota_non_maschera_un_run_nuovo():
    # con un run nuovo il motivo resta new_run (prima del controllo quota)
    go, reason = C.decide_one(_src("2026-12-01T06:00:00Z", True, 209),
                              _qstate("2026-12-01T00:00:00Z", 5, 0))
    assert go is True and reason == "new_run"


def test_max_quota_backfill_tries_allineato_al_motore():
    E = _load("forecast_v2_engine")
    assert C.MAX_QUOTA_BACKFILL_TRIES == E.QUOTA_BACKFILL_MAX_TRIES == 3
