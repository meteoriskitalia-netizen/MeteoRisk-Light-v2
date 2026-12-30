# -*- coding: utf-8 -*-
"""Test unitari del dominio mare (scripts/marine): classi Douglas, episodi
mareggiata, costruzione schema meteorisk.marine/1 e summary leggero.

Tutti i casi sono SINTETICI e deterministici: nessuna rete. Il contratto sul
dataset reale (data/latest/marine*.json) sta in test_marine_data_contract.py.
"""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "marine"))

import marine_lib as ML  # noqa: E402
import fetch_marine as FM  # noqa: E402
from points import POINTS, ZONES  # noqa: E402


# ---------------------------------------------------------------------------
# Douglas / WMO
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("hs,idx,name", [
    (None, None, None),
    (0.0, 0, "calmo"),
    (0.09, 0, "calmo"),
    (0.1, 1, "poco mosso"),
    (0.49, 1, "poco mosso"),
    (0.5, 2, "mosso"),
    (1.24, 2, "mosso"),
    (1.25, 3, "molto mosso"),
    (2.49, 3, "molto mosso"),
    (2.5, 4, "agitato"),
    (3.99, 4, "agitato"),
    (4.0, 5, "molto agitato"),
    (5.99, 5, "molto agitato"),
    (6.0, 6, "grosso"),
    (8.99, 6, "grosso"),
    (9.0, 7, "molto grosso"),
    (13.99, 7, "molto grosso"),
    (14.0, 8, "tempestoso"),
    (20.0, 8, "tempestoso"),
])
def test_douglas_classes(hs, idx, name):
    assert ML.douglas_class(hs) == idx
    assert ML.douglas_name(hs) == name


def test_douglas_none_and_invalid_not_zero():
    assert ML.douglas_class(None) is None
    assert ML.douglas_class("n.d.") is None
    assert ML.douglas_class(float("nan")) is None
    assert ML.douglas_class(-1) is None
    assert ML.douglas_name(None) is None


# ---------------------------------------------------------------------------
# Episodi mareggiata (SCELTA INGEGNERISTICA dichiarata)
# ---------------------------------------------------------------------------
def _times(n, start="2026-12-28T00:00:00Z"):
    base = ML.parse_iso_utc(start)
    return [ML.iso_utc(base + i * 3600) for i in range(n)]


def _series(n, default=0.5):
    return [default] * n


def _meta():
    return {"id": 7, "name": "Punto test", "zone": "ligure", "zone_name": "Mar Ligure"}


def test_episode_below_threshold_is_not_event():
    hs = _series(24, 2.49)
    assert ML.find_episodes(hs, _times(24), point_meta=_meta()) == []


def test_episode_5_hours_not_enough_for_mareggiata():
    hs = _series(24, 0.5)
    for i in range(4, 9):  # 5 ore >= 2.5
        hs[i] = 2.6
    assert ML.find_episodes(hs, _times(24), point_meta=_meta()) == []


def test_episode_6_hours_is_mareggiata():
    hs = _series(24, 0.5)
    for i in range(4, 10):  # 6 ore
        hs[i] = 2.6
    ev = ML.find_episodes(hs, _times(24), hdir=[100] * 24, hp=[6.0] * 24,
                          sl=[-0.3] * 24, point_meta=_meta())
    assert len(ev) == 1
    e = ev[0]
    assert e["level"] == "mareggiata"
    assert e["start"] == "2026-12-28T04:00:00Z"
    assert e["end"] == "2026-12-28T09:00:00Z"
    assert e["hours"] == 6
    assert e["peak_hs"] == 2.6
    assert e["peak_time"] == "2026-12-28T04:00:00Z"
    assert e["peak_dir_deg"] == 100
    assert e["peak_period_s"] == 6.0
    assert e["peak_sl_m"] == -0.3
    assert e["point_id"] == 7 and e["point"] == "Punto test" and e["zone_name"] == "Mar Ligure"


def test_episode_3_hours_at_4m_is_forte():
    hs = _series(24, 0.5)
    for i in range(4, 12):
        hs[i] = 2.8
    hs[6] = hs[7] = hs[8] = 4.2  # 3 ore contigue >= 4.0
    ev = ML.find_episodes(hs, _times(24), point_meta=_meta())
    assert len(ev) == 1
    assert ev[0]["level"] == "forte"
    assert ev[0]["hours"] == 8
    assert ev[0]["peak_hs"] == 4.2
    assert ev[0]["peak_time"] == "2026-12-28T06:00:00Z"


def test_2_hours_at_4m_is_only_mareggiata():
    hs = _series(24, 0.5)
    for i in range(4, 12):
        hs[i] = 2.8
    hs[6] = hs[7] = 4.2  # solo 2 ore >= 4.0
    ev = ML.find_episodes(hs, _times(24), point_meta=_meta())
    assert len(ev) == 1 and ev[0]["level"] == "mareggiata"


def test_short_episode_3_hours_at_4m_without_6h_is_forte():
    hs = _series(24, 0.5)
    hs[5] = hs[6] = hs[7] = 4.5  # 3 h >= 4 m ma episodio di 3 h (< 6 h)
    ev = ML.find_episodes(hs, _times(24), point_meta=_meta())
    assert len(ev) == 1
    assert ev[0]["level"] == "forte" and ev[0]["hours"] == 3


def test_episode_3_hours_at_6m_is_estremo():
    hs = _series(24, 0.5)
    for i in range(2, 16):
        hs[i] = 3.0
    hs[7] = hs[8] = hs[9] = 6.4
    ev = ML.find_episodes(hs, _times(24), point_meta=_meta())
    assert len(ev) == 1
    assert ev[0]["level"] == "estremo"
    assert ev[0]["peak_hs"] == 6.4


def test_non_contiguous_high_hours_do_not_count():
    hs = _series(24, 0.5)
    for i in range(2, 14):
        hs[i] = 2.8
    hs[4] = hs[6] = hs[8] = 6.1  # >= 6 m ma non contigue
    ev = ML.find_episodes(hs, _times(24), point_meta=_meta())
    assert len(ev) == 1 and ev[0]["level"] == "mareggiata"


def test_none_breaks_episode_and_is_not_zero():
    hs = _series(24, 3.0)
    hs[5] = None  # il nullo interrompe la sequenza contigua
    ev = ML.find_episodes(hs, _times(24), point_meta=_meta())
    # gruppi: 0..4 (5 ore, < 6 h e nessuna ora >= 4 m -> non evento) e 6..23 (18 ore -> mareggiata)
    assert len(ev) == 1
    assert ev[0]["start"] == "2026-12-28T06:00:00Z"
    assert ev[0]["end"] == "2026-12-28T23:00:00Z"
    assert ev[0]["hours"] == 18
    assert ev[0]["level"] == "mareggiata"


def test_two_separate_episodes():
    hs = _series(48, 0.2)
    for i in range(2, 9):
        hs[i] = 2.7
    for i in range(30, 38):
        hs[i] = 3.1
    ev = ML.find_episodes(hs, _times(48), point_meta=_meta())
    assert len(ev) == 2
    assert ev[0]["hours"] == 7 and ev[1]["hours"] == 8
    assert ev[0]["peak_hs"] == 2.7 and ev[1]["peak_hs"] == 3.1


# ---------------------------------------------------------------------------
# build_marine + validazione payload
# ---------------------------------------------------------------------------
def _payload_point(lat=44.3333, lon=8.8333, n=168, times=None, hs=None, **over):
    if times is None:
        base = ML.parse_iso_utc("2026-12-27T23:00:00Z")
        times = [base + i * 3600 for i in range(n)]
    hourly = {"time": times}
    for api_key in ML.API_VARS:
        if api_key == "wave_height" and hs is not None:
            hourly[api_key] = list(hs)
        else:
            hourly[api_key] = [1.0] * n
    for k, v in over.items():
        hourly[k] = v
    return {"latitude": lat, "longitude": lon, "hourly": hourly}


def test_build_marine_schema_and_rounding():
    pts = [
        {"id": 0, "name": "Genova offshore", "zone": "ligure", "lat": 44.30, "lon": 8.85},
        {"id": 1, "name": "Livorno offshore", "zone": "tirreno_nord", "lat": 43.35, "lon": 10.10},
    ]
    zones = [("ligure", "Mar Ligure"), ("tirreno_nord", "Tirreno settentrionale")]
    hs = [0.5] * 168
    p0 = _payload_point(hs=hs, wave_height=[0.666] * 168, wave_direction=[123.6] * 168,
                        wave_period=[6.06] * 168, sea_surface_temperature=[16.14] * 168,
                        sea_level_height_msl=[-0.456] * 168)
    p1 = _payload_point(lat=43.3333, lon=10.0833, hs=hs)
    m = ML.build_marine([p0, p1], "2026-12-28T12:00:00Z", pts, zones)
    assert m["schema"] == "meteorisk.marine/1"
    assert m["generated_at"] == "2026-12-28T12:00:00Z"
    assert m["time_start"] == "2026-12-27T23:00:00Z"
    assert m["time_end"] == "2027-01-03T22:00:00Z"
    assert m["hours"] == 168 and m["timezone"] == "Europe/Rome"
    assert m["units"]["hs"] == "m" and m["units"]["sst"] == "C"
    assert m["zones"][0]["points"] == [0] and m["zones"][1]["points"] == [1]
    p0o = m["points"][0]
    assert p0o["grid_lat"] == 44.3333 and p0o["offset_km"] == pytest.approx(3.93, abs=0.15)
    assert p0o["hs"][0] == 0.67  # 2 decimali
    assert p0o["hdir"][0] == 124   # intero
    assert p0o["hp"][0] == 6.1    # 1 decimale
    assert p0o["sst"][0] == 16.1
    assert p0o["sl"][0] == -0.46
    assert "weather data by open-meteo.com" in m["attribution"].lower()
    assert "non" in m["disclaimer"].lower() and "allerta" in m["disclaimer"].lower()
    assert m["thresholds"]["mareggiata"] == {"hs_m": 2.5, "min_hours": 6}
    assert m["events"] == []


def test_build_marine_events_and_peak_fields():
    n = 48
    base = ML.parse_iso_utc("2026-12-27T23:00:00Z")
    times = [base + i * 3600 for i in range(n)]
    hs = [0.4] * n
    for i in range(10, 18):
        hs[i] = 2.9
    hs[14] = 4.4
    hs[13] = hs[15] = 4.1
    pts = [{"id": 0, "name": "Test", "zone": "ligure", "lat": 44.0, "lon": 9.0}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(n=n, times=times, hs=hs, wave_direction=[250.0] * n,
                       wave_period=[8.24] * n, sea_level_height_msl=[-0.31] * n)
    m = ML.build_marine([p], "2026-12-28T00:00:00Z", pts, zones)
    assert len(m["events"]) == 1
    e = m["events"][0]
    assert e["level"] == "forte" and e["hours"] == 8
    assert e["peak_hs"] == 4.4 and e["peak_time"] == ML.iso_utc(base + 14 * 3600)
    assert e["peak_dir_deg"] == 250 and e["peak_period_s"] == 8.2
    assert e["peak_class"] == "molto agitato"
    assert e["start"] == ML.iso_utc(base + 10 * 3600)
    assert e["end"] == ML.iso_utc(base + 17 * 3600)


def test_build_marine_none_preserved_not_zero():
    pts = [{"id": 0, "name": "Test", "zone": "ligure", "lat": 44.0, "lon": 9.0}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(hs=[None] * 168, wave_direction=[None] * 168)
    m = ML.build_marine([p], "2026-12-28T00:00:00Z", pts, zones)
    assert all(v is None for v in m["points"][0]["hs"])
    assert all(v is None for v in m["points"][0]["hdir"])
    assert m["points"][0]["wwh"][0] == 1.0


def test_build_marine_rejects_wrong_count_and_time_mismatch():
    pts = [{"id": 0, "name": "A", "zone": "ligure", "lat": 44.0, "lon": 9.0},
           {"id": 1, "name": "B", "zone": "ligure", "lat": 44.1, "lon": 9.1}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(n=24)
    with pytest.raises(ValueError):
        ML.build_marine([p], "2026-12-28T00:00:00Z", pts, zones)
    base = ML.parse_iso_utc("2026-12-27T23:00:00Z")
    p2 = _payload_point(n=24, times=[base + i * 3600 for i in range(25)][1:])
    with pytest.raises(ValueError):
        ML.build_marine([p, p2], "2026-12-28T00:00:00Z", pts, zones)


def test_validate_payload_ok_and_failures():
    payload = [_payload_point(lat=p["lat"], lon=p["lon"]) for p in POINTS]
    ok, errors, stats = FM.validate_payload(payload, POINTS)
    assert ok and errors == []
    assert stats["hours"] == 168
    assert stats["expected_values_per_var"] == 64 * 168

    bad = copy.deepcopy(payload)
    bad[3]["hourly"]["wave_height"] = [None] * 168
    ok, errors, _ = FM.validate_payload(bad, POINTS)
    assert not ok and any("wave_height" in e for e in errors)

    bad2 = copy.deepcopy(payload)
    bad2[2]["latitude"] = 30.0  # cella lontanissima
    ok, errors, _ = FM.validate_payload(bad2, POINTS)
    assert not ok and any("cella" in e for e in errors)

    ok, errors, _ = FM.validate_payload(payload[:10], POINTS)
    assert not ok and "attesi 64 punti" in errors[0]


def test_fetch_main_invalid_payload_writes_nothing(tmp_path, monkeypatch):
    out = tmp_path / "marine.json"
    summ = tmp_path / "marine_summary.json"
    monkeypatch.setattr(FM, "http_get_json", lambda url, timeout=90: [])
    rc = FM.main(["--out", str(out), "--summary-out", str(summ)])
    assert rc == 2
    assert not out.exists() and not summ.exists()


def test_fetch_main_network_error_writes_nothing(tmp_path, monkeypatch):
    def boom(url, timeout=90):
        raise OSError("rete giu")
    monkeypatch.setattr(FM, "http_get_json", boom)
    out = tmp_path / "marine.json"
    rc = FM.main(["--out", str(out), "--summary-out", str(tmp_path / "s.json")])
    assert rc == 2 and not out.exists()


# ---------------------------------------------------------------------------
# build_summary
# ---------------------------------------------------------------------------
def test_build_summary_counts_zones_and_hour_indices():
    n = 48
    base = ML.parse_iso_utc("2026-12-27T23:00:00Z")
    times = [base + i * 3600 for i in range(n)]
    hs = [0.4] * n
    for i in range(10, 18):
        hs[i] = 2.9
    hs[13] = hs[14] = hs[15] = 4.3
    pts = [
        {"id": 0, "name": "Punto A", "zone": "ligure", "lat": 44.0, "lon": 9.0},
        {"id": 1, "name": "Punto B", "zone": "ligure", "lat": 44.1, "lon": 9.1},
        {"id": 2, "name": "Punto C", "zone": "adriatico_nord", "lat": 45.0, "lon": 13.0},
    ]
    zones = [("ligure", "Mar Ligure"), ("adriatico_nord", "Adriatico settentrionale")]
    p0 = _payload_point(n=n, times=times, hs=hs, wave_direction=[250.0] * n,
                        wave_period=[8.24] * n, sea_level_height_msl=[-0.31] * n)
    p1 = _payload_point(n=n, times=times, hs=[1.5] * n)
    p2 = _payload_point(n=n, times=times, hs=[0.05] * n)
    m = ML.build_marine([p0, p1, p2], "2026-12-28T00:00:00Z", pts, zones)
    now_epoch = ML.parse_iso_utc("2026-12-28T11:00:00Z")  # indice 12
    s = ML.build_summary(m, now_epoch)
    assert s["schema"] == "meteorisk.marine_summary/1"
    assert s["now_h"] == 12 and s["now_time"] == "2026-12-28T11:00:00Z"
    assert s["counts"] == {"mareggiata": 0, "forte": 1, "estremo": 0, "total": 1, "in_corso": 1}
    assert len(s["events"]) == 1
    e = s["events"][0]
    assert e["start_h"] == 10 and e["end_h"] == 17 and e["hours"] == 8
    assert e["peak_time_h"] == 13 and e["peak_hs"] == 4.3
    assert e["level"] == "forte" and e["point"] == "Punto A"
    assert "peak_class" not in e
    # coordinate per marcare l'evento sulla mappa (1.3.2.x - Mappa dei rischi)
    assert e["lat"] == 44.0 and e["lon"] == 9.0
    # C4 (2026-12-30): zone_name rimosso dall'evento (ridondante: nome in zones[])
    assert "zone_name" not in e
    assert next(z["name"] for z in s["zones"] if z["id"] == e["zone"]) == "Mar Ligure"
    assert "points" not in s  # i punti/serie stanno in marine.json (on-demand)
    zl = next(z for z in s["zones"] if z["id"] == "ligure")
    za = next(z for z in s["zones"] if z["id"] == "adriatico_nord")
    assert zl["points"] == 2 and zl["max_hs"] == 4.3 and zl["max_point"] == "Punto A"
    assert zl["max_time_h"] == 13 and zl["level"] == "forte" and zl["n_events"] == 1
    assert zl["hs_now"] == 2.9 and zl["cls"] == ML.douglas_class(2.9)
    # centroide dei punti offshore della zona (non centro geografico del mare)
    assert zl["lat"] == 44.05 and zl["lon"] == 9.05
    assert za["lat"] == 45.0 and za["lon"] == 13.0
    assert za["level"] is None and za["n_events"] == 0 and za["max_hs"] == 0.05
    assert za["cls"] == 0  # calmo


def test_build_summary_clamps_now_index():
    pts = [{"id": 0, "name": "A", "zone": "ligure", "lat": 44.0, "lon": 9.0}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(n=24)
    m = ML.build_marine([p], "2026-12-28T00:00:00Z", pts, zones)
    s0 = ML.build_summary(m, ML.parse_iso_utc("2026-12-20T00:00:00Z"))
    s1 = ML.build_summary(m, ML.parse_iso_utc("2027-02-01T00:00:00Z"))
    assert s0["now_h"] == 0 and s1["now_h"] == 23


def test_build_map_manifest_horizon_and_datum():
    import fetch_marine_map as FMP
    from datetime import datetime, timedelta, timezone
    t0 = datetime(2026, 12, 28, 1, 0, tzinfo=timezone.utc)
    ww3_times = [(t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z") for i in range(96)]
    s0 = datetime(2026, 12, 30, 0, 0, tzinfo=timezone.utc)
    shy_times = [(s0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%S.000Z") for i in range(73)]
    caps = {}
    for d in FMP.LAYER_DEFS:
        caps[d["name"]] = {"title": d["label"], "bbox": [6.0, 35.0, 19.5, 47.0],
                           "times": shy_times if d["group"] == "shyfem" else ww3_times}
    m = FMP.build_manifest(caps, {"ww3": {"status": "ready"}, "shyfem": {"status": "ready"}},
                           "2026-12-30T22:00:00Z")
    assert m["datum_shyfem"] == ML.DATUM_SHYFEM == "non_dichiarato_dal_servizio"
    assert "HTTP 400" in m["horizon_note"] and "non e' estendibile" in m["horizon_note"]
    assert "datum" in m["datum_shyfem_note"].lower()
    ww3 = next(l for l in m["layers"] if l["id"] == "ww3_hs")
    sh = next(l for l in m["layers"] if l["id"] == "shyfem_ecmwf_wl")
    assert ww3["hours_remaining_at_generation"] == 26.0
    assert ww3["hours_past_at_generation"] == 69.0
    assert ww3["span_hours"] == 95.0 and ww3["cadence_hours"] == 1.0
    assert "datum" not in ww3 and sh["datum"] == ML.DATUM_SHYFEM
    assert sh["hours_remaining_at_generation"] == 50.0
    assert sh["hours_past_at_generation"] == 22.0 and sh["count"] == 73


def test_summary_is_light_on_synthetic_full_dataset():
    """Con 64 punti e pioggia di eventi il summary resta molto piu' piccolo di marine.json."""
    base = ML.parse_iso_utc("2026-12-27T23:00:00Z")
    times = [base + i * 3600 for i in range(168)]
    payload = []
    for i in range(64):
        hs = [0.4] * 168
        if i % 4 == 0:
            for k in range(30, 50):
                hs[k] = 3.0 + (i % 3) * 0.1
        payload.append(_payload_point(n=168, times=times, hs=hs))
    m = ML.build_marine(payload, "2026-12-28T00:00:00Z", POINTS, ZONES)
    s = ML.build_summary(m, ML.parse_iso_utc("2026-12-28T10:00:00Z"))
    raw_m = len(json.dumps(m, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    raw_s = len(json.dumps(s, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert raw_s < raw_m / 20
    assert raw_s < 20000
