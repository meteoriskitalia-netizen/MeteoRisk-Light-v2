# -*- coding: utf-8 -*-
"""Test unitari del check pilota RON (scripts/marine/validate_ron.py).

Nessuna rete: `_get` viene sostituito con risposte sintetiche.
"""
import json
import math
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "marine"))

import validate_ron as V  # noqa: E402


CSV_SAMPLE = (
    "UTC;Hm0;Dir;Tm;Tp\r\n"
    "2023-10-01 00:00:00;0.56;354.2;3.2;6.3\r\n"
    "2023-10-01 00:30:00;0.64;355.6;3.2;6.3\r\n"
    "2023-10-01 01:00:00;;355.6;3.2;6.3\r\n"
    "2023-10-01 01:30:00;0.80;10;3;6\r\n"
    "2023-10-01 02:00:00;NaN;10;3;6\r\n"
    "2023-10-01 02:30:00;0.40;10;3;6\r\n"
    "bad line\r\n"
)


def test_station_table_complete_and_unique():
    assert len(V.RON_STATIONS) == 16
    slugs = [v[0] for v in V.RON_STATIONS.values()]
    assert len(set(slugs)) == 16
    for name, (slug, lat, lon) in V.RON_STATIONS.items():
        assert 35 <= lat <= 46 and 6 <= lon <= 19, name
    assert V.RON_STATIONS["La Spezia"][0] == "la-spezia"
    assert V.RON_STATIONS["Mazara del Vallo"][0] == "mazara-del-vallo"
    assert V.ron_csv_url("Monopoli", "2023-10") == "https://rep.isprambiente.it/file/ron/monopoli_wave_202310.csv"
    with pytest.raises(KeyError):
        V.ron_csv_url("NonEsiste", "2023-10")


def test_parse_ron_csv_values_and_missing():
    obs = V.parse_ron_csv(CSV_SAMPLE)
    assert len(obs) == 6
    assert obs[0]["t"] == "2023-10-01T00:00:00Z" and obs[0]["hs"] == 0.56 and obs[0]["tp"] == 6.3
    assert obs[2]["hs"] is None and obs[2]["dir"] == 355.6
    assert obs[4]["hs"] is None  # NaN -> None


def test_hourly_obs_averages_half_hours_and_skips_missing():
    obs = V.parse_ron_csv(CSV_SAMPLE)
    h = V.hourly_obs(obs)
    assert set(h) == {"2023-10-01T00:00", "2023-10-01T01:00", "2023-10-01T02:00"}
    assert h["2023-10-01T00:00"] == pytest.approx(0.60)
    assert h["2023-10-01T01:00"] == pytest.approx(0.80)   # solo :30 disponibile
    assert h["2023-10-01T02:00"] == pytest.approx(0.40)   # solo :30, :00 e' NaN


def test_align_and_metrics():
    obs = V.parse_ron_csv(CSV_SAMPLE)
    times = ["2023-10-01T00:00", "2023-10-01T01:00", "2023-10-01T02:00", "2023-10-01T03:00"]
    vals = [1.0, None, 0.2, 1.5]
    pairs = V.align(obs, times, vals)
    assert len(pairs) == 2
    assert pairs[0] == (1.0, pytest.approx(0.60)) and pairs[1][0] == 0.2
    m = V.metrics(pairs)
    assert m["n"] == 2
    expected = [1.0 - 0.6, 0.2 - 0.4]
    assert m["bias_m"] == pytest.approx(sum(expected) / 2, abs=1e-3)
    assert m["mae_m"] == pytest.approx(sum(abs(x) for x in expected) / 2, abs=1e-3)
    assert m["rmse_m"] == pytest.approx(math.sqrt(sum(x * x for x in expected) / 2), abs=1e-3)
    assert m["r"] == pytest.approx(1.0) or m["r"] is None
    assert V.metrics([]) == {"n": 0}
    # varianza nulla -> r None (nessuna divisione per zero)
    m2 = V.metrics([(1.0, 1.0), (1.0, 1.0)])
    assert m2["r"] is None and m2["bias_m"] == 0.0


def test_compare_station_month_with_fake_http(monkeypatch):
    calls = []

    def fake_get(url, timeout=90):
        calls.append(url)
        if "rep.isprambiente.it" in url:
            return CSV_SAMPLE.encode("utf-8")
        return json.dumps({
            "latitude": 43.9167, "longitude": 9.8333,
            "hourly": {"time": ["2023-10-01T00:00", "2023-10-01T01:00", "2023-10-01T02:00"],
                       "wave_height": [1.0, 0.9, None]},
        }).encode("utf-8")

    monkeypatch.setattr(V, "_get", fake_get)
    r = V.compare_station_month("La Spezia", "2023-10", timeout=5)
    assert r["station"] == "La Spezia" and r["month"] == "2023-10"
    assert r["ron_url"].endswith("la-spezia_wave_202310.csv")
    assert r["om_grid"] == [43.9167, 9.8333]
    assert r["metrics"]["n"] == 2  # terza ora None sul modello -> esclusa
    assert r["metrics"]["bias_m"] == pytest.approx(0.25, abs=1e-3)
    assert any("latitude=43.9290" in u for u in calls)


def test_compare_station_month_ron_404_reported(monkeypatch):
    def fake_get(url, timeout=90):
        raise V.urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    monkeypatch.setattr(V, "_get", fake_get)
    r = V.compare_station_month("Monopoli", "2023-01")
    assert "error" in r and "404" in r["error"]


def test_cli_writes_json(monkeypatch, tmp_path):
    monkeypatch.setattr(V, "compare_station_month", lambda name, month, timeout=90, model="best_match": {
        "station": name, "month": month, "metrics": {"n": 10, "bias_m": -0.1, "mae_m": 0.1, "rmse_m": 0.2, "r": 0.9},
    })
    out = tmp_path / "ron.json"
    rc = V.main(["--stations", "Ponza", "--months", "2023-10", "--out", str(out)])
    assert rc == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["schema"] == "meteorisk.marine_ron_validation/1"
    assert doc["results"][0]["station"] == "Ponza"
    assert V.main(["--stations", "NonEsiste", "--months", "2023-10"]) == 2
