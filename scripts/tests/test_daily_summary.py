# -*- coding: utf-8 -*-
"""Riepilogo giornaliero leggero delle centraline (stations-daily-summary/1).

Copre:
  * build_daily_summary.build_summary: solo i 6 campi della finestra `day`,
    righe compatte, stazioni senza tmax/tmin escluse, partial 1/0/null;
  * main: input assente -> exit 0 senza scrivere; scrittura atomica;
  * publish_stations.verify_daily_summary: accetta il documento valido (anche
    con stations vuota a inizio giornata) e rifiuta schema/campi/righe rotti;
  * budget dichiarato: caso peggiore 4.383 stazioni -> raw <= 300 KB,
    gzip (wire) <= 150 KB (pagina Simple: prima ~16 MB raw dal branch).
"""
import gzip
import importlib.util
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, os.path.join(SCRIPTS, "stations"))

import build_daily_summary as bds  # noqa: E402


def _load_publish_module():
    path = os.path.join(SCRIPTS, "stations", "publish_stations.py")
    spec = importlib.util.spec_from_file_location("publish_stations_for_summary", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _series(stations, schema="stations-daily-series/2", day="2026-12-26"):
    return {
        "schema": schema,
        "generated_at": "2026-12-26T10:00:00Z",
        "day": day,
        "timezone": "Europe/Rome",
        "stations": stations,
    }


def test_build_summary_compacts_only_day_fields():
    doc = _series({
        "A": {"name": "Alfa", "pts": [[1, 2, 3]], "temp_max_day_c": 12.5,
              "temp_min_day_c": 3.25, "temp_max_day_hour": "14", "temp_min_day_hour": 6,
              "temp_day_coverage_frac": 0.9, "temp_day_partial": True,
              "temp_max_1h_c": 99.0},
        "B": {"name": "Beta", "temp_max_day_c": None, "temp_min_day_c": 4.0,
              "temp_min_day_hour": "05", "temp_day_partial": False},
        "C": {"name": "Gamma", "temp_max_day_c": None, "temp_min_day_c": None},
    })
    out = bds.build_summary(doc)
    assert out["schema"] == "stations-daily-summary/1"
    assert out["day"] == "2026-12-26"
    assert out["generated_at"] == "2026-12-26T10:00:00Z"
    assert out["fields"] == list(bds.FIELDS)
    assert out["count"] == 2 and set(out["stations"]) == {"A", "B"}
    assert out["stations"]["A"] == [12.5, 3.25, "14", "6", 0.9, 1]
    assert out["stations"]["B"] == [None, 4.0, None, "05", None, 0]
    # nessun campo extra del blob completo
    assert "pts" not in json.dumps(out) and "temp_max_1h_c" not in json.dumps(out)


def test_build_summary_empty_day_is_valid():
    out = bds.build_summary(_series({"A": {"temp_max_day_c": None}}))
    assert out["count"] == 0 and out["stations"] == {}


def test_build_summary_rejects_unknown_schema_and_bad_shape():
    with pytest.raises(ValueError):
        bds.build_summary(_series({}, schema="stations-daily-series/99"))
    with pytest.raises(ValueError):
        bds.build_summary({"schema": "stations-daily-series/2", "stations": []})
    with pytest.raises(ValueError):
        bds.build_summary(None)


def test_main_missing_input_exits_zero_without_file(tmp_path):
    out = tmp_path / "daily_summary.json"
    rc = bds.main(["--daily-series", str(tmp_path / "assente.json"), "--out", str(out)])
    assert rc == 0
    assert not out.exists()


def test_main_writes_file_and_report(tmp_path, capsys):
    src = tmp_path / "daily_series.json"
    out = tmp_path / "daily_summary.json"
    src.write_text(json.dumps(_series({
        "A": {"temp_max_day_c": 10.0, "temp_min_day_c": 2.0, "temp_day_partial": True},
    })), encoding="utf-8")
    rc = bds.main(["--daily-series", str(src), "--out", str(out), "--json-report"])
    assert rc == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["count"] == 1
    report = json.loads([l for l in capsys.readouterr().out.splitlines() if l.startswith("{")][-1])
    assert report["ok"] is True and report["raw_bytes"] == out.stat().st_size


def test_verify_daily_summary_accepts_valid_and_empty(tmp_path):
    mod = _load_publish_module()
    p = tmp_path / "daily_summary.json"
    p.write_text(json.dumps(bds.build_summary(_series({
        "A": {"temp_max_day_c": 10.0, "temp_min_day_c": None, "temp_day_partial": True},
    }))), encoding="utf-8")
    assert mod.verify_daily_summary(tmp_path, "daily_summary.json") == []
    p.write_text(json.dumps(bds.build_summary(_series({}))), encoding="utf-8")
    assert mod.verify_daily_summary(tmp_path, "daily_summary.json") == []


def test_verify_daily_summary_rejects_broken_documents(tmp_path):
    mod = _load_publish_module()
    p = tmp_path / "daily_summary.json"
    good = bds.build_summary(_series({
        "A": {"temp_max_day_c": 10.0, "temp_day_partial": True},
        "B": {"temp_max_day_c": 11.0, "temp_day_partial": False},
    }))
    cases = [
        ({**good, "schema": "altro/1"}, "schema"),
        ({**good, "fields": ["x"]}, "fields"),
        ({**good, "count": 99}, "count"),
        ({**good, "stations": {"A": [10.0]}}, "riga"),
        ({**good, "stations": {"A": [None, None, None, None, None, None]}, "count": 1}, "senza temp_max"),
        ({**good, "stations": {"A": [10.0, None, None, None, None, "x"]}, "count": 1}, "partial"),
    ]
    for doc, needle in cases:
        p.write_text(json.dumps(doc), encoding="utf-8")
        probs = mod.verify_daily_summary(tmp_path, "daily_summary.json")
        assert probs and any(needle in x for x in probs), (needle, probs)
    p.write_text("non-json", encoding="utf-8")
    assert any("JSON non valido" in x for x in mod.verify_daily_summary(tmp_path, "daily_summary.json"))
    p.unlink()
    assert any("assente" in x for x in mod.verify_daily_summary(tmp_path, "daily_summary.json"))


def test_worst_case_size_budget_4383_stations():
    stations = {
        "rete-lunga:%05d,41.%05d,12.%05d" % (i, i, i): {
            "name": "Stazione %d" % i,
            "temp_max_day_c": 18.75 if i % 3 else 20.0,
            "temp_min_day_c": 4.25 if i % 5 else 1.0,
            "temp_max_day_hour": "14",
            "temp_min_day_hour": "06",
            "temp_day_coverage_frac": 0.958 if i % 2 else 1.0,
            "temp_day_partial": i % 2 == 1,
        } for i in range(4383)
    }
    out = bds.build_summary(_series(stations))
    text = json.dumps(out, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    gz = gzip.compress(text, 9)
    assert out["count"] == 4383
    assert len(text) <= 300 * 1024, len(text)
    assert len(gz) <= 150 * 1024, len(gz)
