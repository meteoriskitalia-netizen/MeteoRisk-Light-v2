# -*- coding: utf-8 -*-
"""Test 1.3.2.36 (BUILD 299) - G3/G4 estesi: satellite, mare, teleconnessioni, dataset punti.

Verifica che i produttori emettano `data_status` (meteorisk.data_status/1) e
`fallback` (meteorisk.fallback/1, quest'ultimo con i soli campi previsti) e che
il livello di affidabilita' venga dal documento docs/DATA_RELIABILITY_STATUS.json
(mai inventato: senza documento resta null e reliability_available false).
"""
import datetime as dt
import importlib.util
import json
import os
import sys
import tempfile
import pathlib

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from quality import status_contract


def _doc():
    return json.load(open(os.path.join(ROOT, "docs", "DATA_RELIABILITY_STATUS.json"), encoding="utf-8"))


def _level(src_id):
    return [s for s in _doc()["sources"] if s["id"] == src_id][0]["level"]


def test_status_contract_omit_nulls_and_default_path():
    fb = status_contract.build_fallback(False, omit_nulls=True)
    assert fb == {"schema": "meteorisk.fallback/1", "active": False}
    st = status_contract.build_data_status(
        "climate_teleconnections", source_status="OK", evaluated_at="2026-12-30T00:00:00Z",
        reliability_doc=status_contract.load_reliability(), omit_nulls=True)
    assert b"null" not in json.dumps(st).encode("utf-8")
    assert st["schema"] == "meteorisk.data_status/1"
    assert st["reliability_available"] is True
    assert st["reliability_level"] == _level("climate_teleconnections")
    # percorso di default risolto anche fuori dalla cwd del repo
    old = os.getcwd()
    try:
        os.chdir(tempfile.gettempdir())
        assert status_contract.load_reliability() is not None
    finally:
        os.chdir(old)


def test_marine_producers_emit_status_and_fallback():
    from marine import marine_lib as ml
    from marine import build_marine_points as bp
    marine = json.load(open(os.path.join(ROOT, "data", "latest", "marine.json"), encoding="utf-8"))
    now = int(ml.parse_iso_utc(marine["time_start"])) + 3600 * 5
    summary = ml.build_summary(marine, now)
    assert summary["fallback"] == {"schema": "meteorisk.fallback/1", "active": False, "reason": None, "since": None}
    assert summary["data_status"]["schema"] == "meteorisk.data_status/1"
    assert summary["data_status"]["source_id"] == "marine_forecast"
    assert summary["data_status"]["reliability_available"] is True
    assert summary["data_status"]["reliability_level"] == _level("marine_forecast")
    pts = bp.build_points_payload(marine, "2026-12-30T08:00:00Z", now)
    assert pts["data_status"]["source_id"] == "marine_forecast"
    assert pts["data_status"]["reliability_level"] == _level("marine_forecast")
    assert pts["fallback"]["active"] is False
    # il contratto di marine_lib.build_marine e' emesso dal produttore
    src = open(os.path.join(SCRIPTS, "marine", "marine_lib.py"), encoding="utf-8").read()
    assert '"fallback": _status_contract.build_fallback(False)' in src
    assert '"marine_forecast"' in src
    for rel, needle in (("scripts/marine/build_marine_layers.py", "marine_map_meteohub"),
                        ("scripts/marine/fetch_marine_map.py", "marine_map_meteohub")):
        t = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert needle in t and "build_data_status" in t and "build_fallback" in t, rel


def test_satellite_manifest_emits_status_and_fallback():
    spec = importlib.util.spec_from_file_location("satellite_engine", os.path.join(SCRIPTS, "satellite_engine.py"))
    se = importlib.util.module_from_spec(spec)
    sys.modules["satellite_engine"] = se
    spec.loader.exec_module(se)
    with tempfile.TemporaryDirectory() as d:
        se.write_manifest(pathlib.Path(d), dt.datetime(2026, 12, 30, 8, 0, tzinfo=dt.timezone.utc),
                          "2026-12-30T08:00:00Z")
        m = json.load(open(os.path.join(d, "manifest.json"), encoding="utf-8"))
    assert m["data_status"]["schema"] == "meteorisk.data_status/1"
    assert m["data_status"]["source_id"] == "satellite_engine"
    assert m["data_status"]["source_status"] == "UNAVAILABLE"  # nessun frame nel tmp
    assert m["data_status"]["reliability_available"] is True
    assert m["data_status"]["reliability_level"] == _level("satellite_engine")
    assert m["data_status"]["source_slot"] == m["slot"]
    assert m["fallback"] == {"schema": "meteorisk.fallback/1", "active": False, "reason": None, "since": None}


def test_teleconnections_and_cdas_emit_status_and_fallback():
    from climate import build_ao_cdas as ao
    from climate import build_nao_cdas as nao
    for mod, label in ((ao, "ao"), (nao, "nao")):
        ok = mod.build_payload([], {"stats": {}}, "2026-12-30T08:00:00Z", status="ok")
        assert ok["fallback"]["schema"] == "meteorisk.fallback/1" and ok["fallback"]["active"] is False
        assert ok["data_status"]["source_id"] == "climate_teleconnections"
        assert ok["data_status"]["source_status"] == "OK"
        assert ok["data_status"]["reliability_level"] == _level("climate_teleconnections")
        # evaluated_at = fotografia QC del documento di affidabilita' (non il generated_at del payload)
        assert ok["data_status"]["evaluated_at"] == _doc()["evaluated_at"], label
        bad = mod.build_payload([], {"stats": {}}, "2026-12-30T08:00:00Z", status="producer_failed")
        assert bad["data_status"]["source_status"] == "UNAVAILABLE"
    src = open(os.path.join(SCRIPTS, "synoptic", "build_teleconnections.py"), encoding="utf-8").read()
    assert '"climate_teleconnections"' in src and "build_data_status" in src
    assert "omit_nulls=True" in src  # invariante storica: nessun null nel JSON teleconnessioni
    # il blocco generato non contiene null
    st = status_contract.build_data_status("climate_teleconnections", evaluated_at="2026-12-30T08:00:00Z",
                                           reliability_doc=status_contract.load_reliability(), omit_nulls=True)
    assert "null" not in json.dumps(st)


def test_points_dataset_contract_block():
    import build_meteorisk_dataset as builder
    pts = {"schema_version": 4, "status": "live", "generated_at": "2026-12-30T08:00:00Z", "day0": "2026-12-30",
           "points": []}
    out = builder._contract_points(dict(pts))
    assert out["data_status"]["schema"] == "meteorisk.data_status/1"
    assert out["data_status"]["source_id"] == "forecast_openmeteo"
    assert out["data_status"]["reliability_available"] is True
    assert out["data_status"]["reliability_level"] == _level("forecast_openmeteo")
    assert out["fallback"] == {"schema": "meteorisk.fallback/1", "active": False, "reason": None, "since": None}
    empty = builder._contract_points({"status": "empty", "generated_at": "2026-12-30T08:00:00Z", "points": []})
    assert empty["data_status"]["source_status"] == "EMPTY"
