# -*- coding: utf-8 -*-
"""Test di ``merge_index_on_disk``: le run precedenti restano nell'indice.

PERCHE' ESISTE: il publisher del blocco render costruisce ``index.json`` dal
solo shard della run corrente (una run). Sostituendo in blocco la voce del
dominio nel documento del branch, le run precedenti (ancora pubblicate sul
branch) sparivano da ``index.json`` fino al giro dell'index-builder. Misurato
il 2026-12-30 su ``dwd_icon_d2``: run 21Z parziale 10/49 + 18Z/15Z complete
sul branch, ma per ~5 minuti l'indice ha elencato SOLO il parziale. Qui si
verifica che il merge unisca per id, aggiorni la run corrente e conservi le
altre (al massimo 3, per reference_time decrescente) e gli altri domini.
"""
import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MODULE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                           "publish_fm2_render_block.py")


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "publish_render_block_index_runs_test", MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load_module()
REGION = "italia"
DOMAIN = "dwd_icon_d2"


def _run(run_id, ref, frames, complete, var_count=2):
    return {
        "id": run_id,
        "reference_time": ref,
        "generated_at": "2026-12-30T22:00:00Z",
        "expected_frames": 49,
        "frames_available": frames,
        "completion_pct": round(100.0 * frames / 49, 1),
        "complete": complete,
        "variables": {"variable_%d" % i: {"count": frames}
                      for i in range(var_count)},
        "bbox": {"lat_min": 43.18, "lon_min": 6.5,
                 "lat_max": 47.2, "lon_max": 18.6},
        "bounds": [[43.18, 6.5], [47.2, 18.6]],
        "grid": {"nx": 606, "ny": 202},
    }


def _doc(domains):
    return {"version": "fm2-webp-2", "generated_at": "2026-12-30T22:00:00Z",
            "region": REGION, "theme": "light", "themes": ["light"],
            "bbox": {"lat_min": 36.5, "lon_min": 6.5,
                     "lat_max": 47.2, "lon_max": 18.6},
            "domains": domains}


def _index(out_dir):
    with open(os.path.join(str(out_dir), REGION, "index.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def test_merge_conserva_le_run_precedenti_e_aggiorna_la_corrente(tmp_path):
    base = _doc({
        DOMAIN: {"current_run": "R21", "runs": [
            _run("R21", "2026-12-30T21:00:00Z", 10, False),
            _run("R18", "2026-12-30T18:00:00Z", 49, True),
            _run("R15", "2026-12-30T15:00:00Z", 49, True),
        ], "variables": {}, "bbox": {}, "bounds": [], "grid": {}},
        "ecmwf_ifs025": {"current_run": "E12", "runs": [
            _run("E12", "2026-12-30T12:00:00Z", 85, True)]},
    })
    local = _doc({DOMAIN: {
        "current_run": "R21", "runs": [
            _run("R21", "2026-12-30T21:00:00Z", 12, False)],
        "variables": {"variable_0": {"count": 12}},
        "bbox": {"lat_min": 43.18, "lon_min": 6.5,
                 "lat_max": 47.2, "lon_max": 18.6},
        "bounds": [[43.18, 6.5], [47.2, 18.6]],
        "grid": {"nx": 606, "ny": 202},
    }})
    out = tmp_path / "out"
    changed = P.merge_index_on_disk(str(out), REGION, base, local, DOMAIN,
                                    ["light"])
    assert changed is True
    doc = _index(out)
    dom = doc["domains"][DOMAIN]
    assert [r["id"] for r in dom["runs"]] == ["R21", "R18", "R15"]
    # la voce locale (appena resa) vince su quella del base per la stessa run
    assert dom["runs"][0]["frames_available"] == 12
    assert dom["runs"][1]["frames_available"] == 49
    # l'altro dominio non viene toccato
    assert doc["domains"]["ecmwf_ifs025"]["runs"][0]["id"] == "E12"
    # current_run e variables sono quelli della run locale
    assert dom["current_run"] == "R21"
    assert dom["variables"] == {"variable_0": {"count": 12}}


def test_merge_nuova_run_entra_in_testa_e_le_vecchie_restano_fino_a_tre(
        tmp_path):
    base = _doc({
        DOMAIN: {"current_run": "R12", "runs": [
            _run("R12", "2026-12-30T12:00:00Z", 49, True),
            _run("R09", "2026-12-30T09:00:00Z", 49, True),
            _run("R06", "2026-12-30T06:00:00Z", 49, True),
        ]},
    })
    local = _doc({DOMAIN: {
        "current_run": "R15", "runs": [
            _run("R15", "2026-12-30T15:00:00Z", 3, False)],
        "variables": {"variable_0": {"count": 3}},
        "bbox": {}, "bounds": [], "grid": {},
    }})
    out = tmp_path / "out"
    assert P.merge_index_on_disk(str(out), REGION, base, local, DOMAIN,
                                 ["light"]) is True
    dom = _index(out)["domains"][DOMAIN]
    assert [r["id"] for r in dom["runs"]] == ["R15", "R12", "R09"]
    assert dom["current_run"] == "R15"
    assert dom["runs"][0]["frames_available"] == 3
    assert dom["variables"] == {"variable_0": {"count": 3}}


def test_merge_senza_run_precedenti_si_comporta_come_prima(tmp_path):
    base = _doc({"ecmwf_ifs025": {"current_run": "E12", "runs": [
        _run("E12", "2026-12-30T12:00:00Z", 85, True)]}})
    local = _doc({DOMAIN: {
        "current_run": "R15", "runs": [
            _run("R15", "2026-12-30T15:00:00Z", 3, False)],
        "variables": {"variable_0": {"count": 3}},
        "bbox": {}, "bounds": [], "grid": {},
    }})
    out = tmp_path / "out"
    assert P.merge_index_on_disk(str(out), REGION, base, local, DOMAIN,
                                 ["light"]) is True
    dom = _index(out)["domains"][DOMAIN]
    assert [r["id"] for r in dom["runs"]] == ["R15"]
    assert dom["current_run"] == "R15"


def test_merge_noop_se_gia_allineato(tmp_path):
    base = _doc({DOMAIN: {"current_run": "R15", "runs": [
        _run("R15", "2026-12-30T15:00:00Z", 3, False)],
        "variables": {"variable_0": {"count": 3}},
        "bbox": {}, "bounds": [], "grid": {},
    }})
    out = tmp_path / "out"
    changed = P.merge_index_on_disk(str(out), REGION, base,
                                    _doc({DOMAIN: base["domains"][DOMAIN]}),
                                    DOMAIN, ["light"])
    assert changed is False
    assert not os.path.exists(os.path.join(str(out), REGION, "index.json"))
