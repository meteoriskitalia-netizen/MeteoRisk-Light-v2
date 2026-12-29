# -*- coding: utf-8 -*-
"""Test unitari del payload compatto punti mare
(scripts/marine/build_marine_points.py -> data/latest/marine_points.json):
ora civile Europe/Rome (regola DST UE), raggruppamento giorni, finestra 72 h,
righe giornaliere, livello mareggiata per giorno, schema e validazione.

Casi SINTETICI e deterministici: nessuna rete.
"""
import gzip
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "marine"))

import build_marine_points as BP  # noqa: E402
import marine_lib as ML  # noqa: E402
from points import POINTS, ZONES  # noqa: E402


def _times(n, start="2026-12-27T23:00:00Z"):
    base = ML.parse_iso_utc(start)
    return [base + i * 3600 for i in range(n)]


def _payload_point(lat=44.3333, lon=8.8333, n=168, times=None, hs=None, **over):
    if times is None:
        times = _times(n)
    hourly = {"time": times}
    for api_key in ML.API_VARS:
        if api_key == "wave_height" and hs is not None:
            hourly[api_key] = list(hs)
        else:
            hourly[api_key] = [1.0] * n
    for k, v in over.items():
        hourly[k] = v
    return {"latitude": lat, "longitude": lon, "hourly": hourly}


def _synthetic_marine(n=168, hs_by_point=None):
    base = ML.parse_iso_utc("2026-12-27T23:00:00Z")
    times = [base + i * 3600 for i in range(n)]
    payload = []
    for i, p in enumerate(POINTS):
        hs = [0.4] * n
        if hs_by_point and i in hs_by_point:
            hs = list(hs_by_point[i])
        kw = {}
        if i == 0:
            kw = {"wave_direction": [250.0] * n, "wave_period": [8.24] * n,
                  "sea_level_height_msl": [-0.31] * n, "sea_surface_temperature": [16.14] * n}
        payload.append(_payload_point(n=n, times=times, hs=hs, lat=p["lat"], lon=p["lon"], **kw))
    return ML.build_marine(payload, "2026-12-28T00:00:00Z", POINTS, ZONES)


# --------------------------------------------------------------------------- Europe/Rome
def test_rome_offset_hours_dst_rule():
    # 2026: ora legale dall'ultima domenica di marzo (29/03) all'ultima di ottobre (25/10), 01:00 UTC
    assert ML.rome_offset_hours(ML.parse_iso_utc("2026-03-29T00:59:59Z")) == 1
    assert ML.rome_offset_hours(ML.parse_iso_utc("2026-03-29T01:00:00Z")) == 2
    assert ML.rome_offset_hours(ML.parse_iso_utc("2026-07-01T12:00:00Z")) == 2
    assert ML.rome_offset_hours(ML.parse_iso_utc("2026-10-25T00:59:59Z")) == 2
    assert ML.rome_offset_hours(ML.parse_iso_utc("2026-10-25T01:00:00Z")) == 1
    assert ML.rome_offset_hours(ML.parse_iso_utc("2026-12-29T12:00:00Z")) == 1
    # 2027: ultima domenica di marzo = 28/03, di ottobre = 31/10
    assert ML.rome_offset_hours(ML.parse_iso_utc("2027-03-28T00:59:59Z")) == 1
    assert ML.rome_offset_hours(ML.parse_iso_utc("2027-03-28T01:00:00Z")) == 2
    assert ML.rome_offset_hours(ML.parse_iso_utc("2027-10-31T00:59:59Z")) == 2
    assert ML.rome_offset_hours(ML.parse_iso_utc("2027-10-31T01:00:00Z")) == 1


def test_rome_day_key_around_midnight():
    assert ML.rome_day_key(ML.parse_iso_utc("2026-12-28T22:59:59Z")) == "2026-12-28"
    assert ML.rome_day_key(ML.parse_iso_utc("2026-12-28T23:00:00Z")) == "2026-12-29"  # +1 CET
    assert ML.rome_day_key(ML.parse_iso_utc("2026-07-01T21:59:59Z")) == "2026-07-01"
    assert ML.rome_day_key(ML.parse_iso_utc("2026-07-01T22:00:00Z")) == "2026-07-02"  # +2 CEST
    # confronto con zoneinfo se disponibile (tzdata); altrimenti si salta solo questo controllo
    try:
        from zoneinfo import ZoneInfo
        from datetime import datetime, timezone
        tz = ZoneInfo("Europe/Rome")
        for iso in ("2026-03-29T00:59:59Z", "2026-03-29T01:00:00Z", "2026-07-01T12:00:00Z",
                    "2026-10-25T00:59:59Z", "2026-10-25T01:00:00Z", "2026-12-29T00:00:00Z"):
            ep = ML.parse_iso_utc(iso)
            off = datetime.fromtimestamp(ep, tz=timezone.utc).astimezone(tz).utcoffset().total_seconds() / 3600
            assert ML.rome_offset_hours(ep) == int(off)
    except Exception as exc:  # pragma: no cover - solo se manca tzdata
        if "ZoneInfoNotFound" not in type(exc).__name__:
            raise


# --------------------------------------------------------------------------- indici / giorni
def test_h72_indices():
    assert BP.h72_indices(10, 168, step=3) == list(range(10, 83, 3))
    assert len(BP.h72_indices(10, 168, step=3)) == 25
    assert BP.h72_indices(10, 168, step=6) == list(range(10, 83, 6))
    # vicino alla fine: clamp a hours-1
    assert BP.h72_indices(160, 168, step=3) == [160, 163, 166]
    assert BP.h72_indices(167, 168, step=3) == [167]


def test_build_days_and_event_levels():
    m = _synthetic_marine()
    days, day_hours = BP.build_days(m["time_start"], m["hours"])
    assert m["time_start"] == "2026-12-27T23:00:00Z"  # 28/12 00:00 a Roma (CET)
    assert days[0] == "2026-12-28"
    assert len(days) == 7
    assert sum(len(v) for v in day_hours.values()) == 168
    lv = BP.event_levels(m, days, day_hours)
    assert isinstance(lv, dict)


def test_daily_aggregation_values():
    n = 48
    start = "2026-12-28T23:00:00Z"   # 29/12 00:00 Europe/Rome (CET)
    times = _times(n, start=start)
    hs = [0.5] * n
    # giorno 1 (indici 0..23): picco 3.0 all'indice 5; giorno 2 (24..47): picco 4.4 all'indice 30
    for i in range(2, 9):
        hs[i] = 2.7
    hs[5] = 3.0
    for i in range(26, 36):
        hs[i] = 4.0
    hs[30] = 4.4
    pts = [{"id": 0, "name": "Punto A", "zone": "ligure", "lat": 44.0, "lon": 9.0},
           {"id": 1, "name": "Punto B", "zone": "ligure", "lat": 44.2, "lon": 9.2}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(n=n, times=times, hs=hs, wave_direction=[250.0] * n,
                       wave_period=[8.24] * n, sea_surface_temperature=[16.14] * n,
                       swell_wave_height=[0.66] * n, sea_level_height_msl=[-0.31] * n)
    p2 = _payload_point(n=n, times=times, hs=[0.2] * n, lat=44.2, lon=9.2)
    m = ML.build_marine([p, p2], "2026-12-29T00:00:00Z", pts, zones)
    assert len(m["events"]) == 2
    now = ML.parse_iso_utc("2026-12-29T03:00:00Z")
    doc = BP.build_points_payload(m, "2026-12-29T03:00:00Z", now)
    days = doc["days"]
    assert days == ["2026-12-29", "2026-12-30"]
    a = doc["points"][0]
    assert a["now"]["h"] == 4 and a["now"]["t"] == "2026-12-29T03:00:00Z"
    assert a["now"]["hs"] == 2.7 and a["now"]["cls"] == ML.douglas_class(2.7)
    assert a["now"]["hdir"] == 250 and a["now"]["hp"] == 8.2
    assert a["now"]["sst"] == 16.1 and a["now"]["sl"] == -0.31
    f = BP.DAILY_FIELDS
    r0 = dict(zip(f, a["daily"][0]))
    r1 = dict(zip(f, a["daily"][1]))
    assert r0["d"] == "2026-12-29" and r0["hs_max"] == 3.0 and r0["hs_max_h"] == 5
    assert r0["cls"] == 4 and r0["level"] == "mareggiata"     # 7 h sopra 2.5 -> mareggiata (giorno 1)
    assert r0["hdir"] == 250 and r0["hp"] == 8.2
    assert r0["swh_max"] == 0.66 and r0["sst_mean"] == 16.1
    assert r1["hs_max"] == 4.4 and r1["hs_max_h"] == 30 and r1["cls"] == 5
    assert r1["level"] == "forte"                              # 3 h >= 4.0 -> forte (giorno 2)
    # punto B: nessun evento
    b = doc["points"][1]
    assert all(row[BP.DAILY_FIELDS.index("level")] is None for row in b["daily"])
    assert b["daily"][0][BP.DAILY_FIELDS.index("hs_max")] == 0.2
    # zone: centroide dei punti (44.1, 9.1)
    z = doc["zones"][0]
    assert z["lat"] == pytest.approx(44.1, abs=1e-6) and z["lon"] == pytest.approx(9.1, abs=1e-6)


def test_h72_series_alignment():
    n = 48
    start = "2026-12-28T23:00:00Z"
    times = _times(n, start=start)
    hs = [round(0.1 * (i % 10), 2) for i in range(n)]
    pts = [{"id": 0, "name": "A", "zone": "ligure", "lat": 44.0, "lon": 9.0}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(n=n, times=times, hs=hs)
    m = ML.build_marine([p], "2026-12-29T00:00:00Z", pts, zones)
    now = ML.parse_iso_utc("2026-12-29T05:00:00Z")  # indice 6
    doc = BP.build_points_payload(m, "2026-12-29T05:00:00Z", now, h72_step=3)
    idx = doc["h72"]["indices"]
    assert idx[0] == 6 and idx[-1] == 45 and idx == list(range(6, 48, 3))
    h72 = doc["points"][0]["h72"]
    assert set(h72.keys()) == set(BP.H72_FIELDS)
    assert all(len(v) == len(idx) for v in h72.values())
    assert h72["hs"] == [hs[i] for i in idx]
    assert h72["hdir"] == [1.0] * len(idx)


def test_none_preserved_not_zero():
    n = 24
    times = _times(n)
    hs = [None] * n
    pts = [{"id": 0, "name": "A", "zone": "ligure", "lat": 44.0, "lon": 9.0}]
    zones = [("ligure", "Mar Ligure")]
    p = _payload_point(n=n, times=times, hs=hs, wave_direction=[None] * n)
    m = ML.build_marine([p], "2026-12-29T00:00:00Z", pts, zones)
    doc = BP.build_points_payload(m, "2026-12-29T00:00:00Z", ML.parse_iso_utc("2026-12-28T23:00:00Z"))
    p0 = doc["points"][0]
    assert p0["now"]["hs"] is None and p0["now"]["cls"] is None
    assert p0["now"]["hdir"] is None
    assert all(v is None for v in p0["h72"]["hs"])
    assert all(row[1] is None and row[7] is None for row in p0["daily"])


def test_payload_schema_and_sizes_on_full_synthetic_dataset():
    hs_by_point = {}
    for i in range(0, 64, 4):
        hs = [0.4] * 168
        for k in range(30, 50):
            hs[k] = 3.0
        hs_by_point[i] = hs
    m = _synthetic_marine(hs_by_point=hs_by_point)
    now = ML.parse_iso_utc("2026-12-29T10:00:00Z")
    doc = BP.build_points_payload(m, "2026-12-29T10:00:00Z", now)
    assert doc["schema"] == "meteorisk.marine_points/1"
    assert doc["point_count"] == 64 and len(doc["points"]) == 64
    assert doc["daily"]["fields"] == BP.DAILY_FIELDS
    assert doc["daily"]["timezone"] == "Europe/Rome"
    assert len(doc["zones"]) == 12
    assert all("lat" in z and "lon" in z for z in doc["zones"])
    assert BP.validate_payload(doc) == []
    raw = (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    gz = len(gzip.compress(raw, 9))
    # payload leggero: molto meno di marine.json (555 KB raw / 107 KB gzip)
    assert len(raw) < 110000, len(raw)
    assert gz < 30000, gz
    assert "open-meteo" in doc["attribution"].lower() and "CC BY 4.0" in doc["attribution"]
    assert "allerta" in doc["disclaimer"].lower()
    # i giorni con evento hanno level != None
    lvl = [row[8] for p in doc["points"] for row in p["daily"] if row[8]]
    assert len(lvl) > 0 and all(x in ("mareggiata", "forte", "estremo") for x in lvl)


def test_validate_payload_catches_tampering():
    m = _synthetic_marine(n=48)
    doc = BP.build_points_payload(m, "2026-12-29T00:00:00Z", ML.parse_iso_utc("2026-12-29T00:00:00Z"))
    assert BP.validate_payload(doc) == []
    bad = json.loads(json.dumps(doc))
    bad["points"][0]["now"]["cls"] = 8
    assert any("cls" in e for e in BP.validate_payload(bad))
    bad = json.loads(json.dumps(doc))
    bad["points"][0]["daily"][0][8] = "uragano"
    assert any("level" in e for e in BP.validate_payload(bad))
    bad = json.loads(json.dumps(doc))
    bad["points"].pop()
    assert any("64" in e for e in BP.validate_payload(bad))
    bad = json.loads(json.dumps(doc))
    bad["h72"]["indices"] = [1, 4]
    assert any("h72" in e for e in BP.validate_payload(bad))
    assert BP.validate_payload("x")


def test_main_missing_input_and_ok(tmp_path):
    rc = BP.main(["--marine", str(tmp_path / "missing.json"), "--out", str(tmp_path / "o.json")])
    assert rc == 2 and not (tmp_path / "o.json").exists()

    m = _synthetic_marine(n=48)
    src = tmp_path / "marine.json"
    src.write_text(json.dumps(m), encoding="utf-8")
    out = tmp_path / "marine_points.json"
    st = tmp_path / "st.json"
    rc = BP.main(["--marine", str(src), "--out", str(out), "--now", "2026-12-29T00:00:00Z",
                  "--status-out", str(st)])
    assert rc == 0 and out.exists()
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["schema"] == "meteorisk.marine_points/1" and doc["built_at"] == "2026-12-29T00:00:00Z"
    assert BP.validate_payload(doc) == []
    assert json.loads(st.read_text(encoding="utf-8"))["point_count"] == 64
