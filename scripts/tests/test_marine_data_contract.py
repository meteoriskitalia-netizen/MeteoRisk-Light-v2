# -*- coding: utf-8 -*-
"""Contratto sul dataset mare reale committato in data/latest/ (se presente).

Verifica schema, unita', copertura, coerenza degli episodi ricalcolati dalla
serie, summary leggero, manifest WMS. Se i file non ci sono (copia senza dati)
i test vengono SALTATI, mai finti verdi.
"""
import glob
import gzip
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "marine"))

import marine_lib as ML  # noqa: E402
from points import POINTS, ZONES  # noqa: E402

LATEST = os.path.join(ROOT, "data", "latest")
MARINE = os.path.join(LATEST, "marine.json")
SUMMARY = os.path.join(LATEST, "marine_summary.json")
MAP = os.path.join(LATEST, "marine_map.json")
LAYERS = os.path.join(LATEST, "marine_layers.json")
PTS = os.path.join(LATEST, "marine_points.json")
HIST_DIR = os.path.join(LATEST, "mare_storico")


def _load(path):
    if not os.path.exists(path):
        pytest.skip("file assente: %s" % path)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh), fh


def _raw(path):
    with open(path, "rb") as fh:
        return fh.read()


def test_marine_dataset_contract():
    m, _ = _load(MARINE)
    assert m["schema"] == "meteorisk.marine/1"
    assert m["timezone"] == "Europe/Rome"
    assert m["hours"] == 168
    assert m["time_start"].endswith("Z") and m["time_end"].endswith("Z")
    assert ML.parse_iso_utc(m["time_end"]) - ML.parse_iso_utc(m["time_start"]) == 167 * 3600
    assert len(m["points"]) == 64 == len(POINTS)
    assert len(m["zones"]) == 12
    assert sum(len(z["points"]) for z in m["zones"]) == 64
    zone_ids = {z[0] for z in ZONES}
    seen = set()
    for p in m["points"]:
        assert p["zone"] in zone_ids
        assert p["id"] not in seen
        seen.add(p["id"])
        assert 35 <= p["lat"] <= 47 and 6 <= p["lon"] <= 20, p["name"]
        assert p["offset_km"] is not None and p["offset_km"] <= 15.0, p["name"]
        for key in ML.KEYS:
            vals = p[key]
            assert isinstance(vals, list) and len(vals) == 168, (p["name"], key)
            nn = sum(1 for v in vals if v is not None)
            assert nn >= 160, (p["name"], key, nn)  # >= 95% ore non nulle
        for h in p["hs"]:
            assert h is None or 0.0 <= h <= 20.0
        for d in p["hdir"]:
            assert d is None or 0 <= d <= 360
        for t in p["sst"]:
            assert t is None or 0.0 <= t <= 35.0
        for s in p["sl"]:
            assert s is None or -2.0 <= s <= 2.0
    for key in ("source", "attribution", "disclaimer", "thresholds", "models_note"):
        assert m[key], key
    assert "open-meteo.com" in m["attribution"].lower()
    assert "CC BY 4.0" in m["attribution"]
    assert "non è un bollettino di allerta" in m["disclaimer"].lower()
    # niente "allerta ufficiale" spacciata: il disclaimer nega esplicitamente
    assert "allerta" in m["disclaimer"].lower()
    # unita' dichiarate
    assert m["units"]["hs"] == "m" and m["units"]["hp"] == "s" and m["units"]["hdir"] == "deg"
    assert m["units"]["sst"] == "C" and m["units"]["sl"].startswith("m")


def test_marine_events_match_recomputation():
    m, _ = _load(MARINE)
    assert isinstance(m["events"], list)
    allowed = {"mareggiata", "forte", "estremo"}
    times = [ML.iso_utc(ML.parse_iso_utc(m["time_start"]) + i * 3600) for i in range(m["hours"])]
    recomputed = []
    znames = {z["id"]: z["name"] for z in m["zones"]}
    events_by_point = {p["id"]: [] for p in m["points"]}
    for p in m["points"]:
        ev = ML.find_episodes(p["hs"], times, hdir=p["hdir"], hp=p["hp"], sl=p["sl"],
                              point_meta={"id": p["id"], "name": p["name"], "zone": p["zone"],
                                          "zone_name": znames[p["zone"]]})
        for e in ev:
            e["peak_class"] = ML.douglas_name(e["peak_hs"])
        events_by_point[p["id"]] = ev
        recomputed.extend(ev)
    recomputed.sort(key=lambda e: (e["start"], -e["peak_hs"], e["point_id"]))
    assert len(m["events"]) == len(recomputed)
    for a, b in zip(m["events"], recomputed):
        assert a == b
    for e in m["events"]:
        assert e["level"] in allowed
        assert e["hours"] >= 3
        assert e["peak_hs"] >= 2.5
        assert e["start"] <= e["peak_time"] <= e["end"]
        assert e["peak_class"] == ML.douglas_name(e["peak_hs"])
        if e["level"] == "estremo":
            assert e["peak_hs"] >= 6.0
        if e["level"] == "forte":
            assert e["peak_hs"] >= 4.0


def test_marine_summary_contract():
    m, _ = _load(MARINE)
    s, _ = _load(SUMMARY)
    assert s["schema"] == "meteorisk.marine_summary/1"
    assert s["time_start"] == m["time_start"] and s["time_end"] == m["time_end"]
    assert s["hours"] == m["hours"]
    assert 0 <= s["now_h"] < m["hours"]
    assert len(s["zones"]) == 12
    assert len(s["events"]) == len(m["events"])
    assert s["counts"]["total"] == len(s["events"])
    assert s["counts"]["mareggiata"] + s["counts"]["forte"] + s["counts"]["estremo"] == len(s["events"])
    assert s["counts"]["in_corso"] == sum(
        1 for e in s["events"] if e["start_h"] <= s["now_h"] <= e["end_h"])
    for e in s["events"]:
        assert e["level"] in ("mareggiata", "forte", "estremo")
        assert 0 <= e["start_h"] <= e["end_h"] < m["hours"]
        assert e["hours"] == e["end_h"] - e["start_h"] + 1
        assert e["start_h"] <= e["peak_time_h"] <= e["end_h"]
    # classifiche di zona coerenti con events e serie
    for z in s["zones"]:
        assert z["id"] in {x[0] for x in ZONES}
        assert z["n_events"] == sum(1 for e in s["events"] if e["zone"] == z["id"])
        if z["hs_now"] is not None:
            assert z["cls"] == ML.douglas_class(z["hs_now"])
        assert z["points"] >= 4
    # C4 (2026-12-30): zona derivabile da zones[].name -> niente zone_name per evento
    for e in s["events"]:
        assert "zone_name" not in e
        assert e["zone"] in {z["id"] for z in s["zones"]}
    # dimensione: gzip nel target 3-5 KB; raw compattato ma non 3-5 KB in schema v1
    raw = _raw(SUMMARY)
    assert len(raw) <= 16000, len(raw)
    assert len(gzip.compress(raw, 9)) <= 5000
    # il disclaimer e l'attribuzione viaggiano anche nel file leggero
    assert "non è un bollettino di allerta" in s["disclaimer"].lower()
    assert "Open-Meteo" in s["attribution"]


def test_marine_map_manifest_contract():
    mp, _ = _load(MAP)
    assert mp["schema"] == "meteorisk.marine_map/1"
    assert mp["wms_url"] == "https://maps.mistralportal.it/wms/cache"
    assert mp["wms_version"] == "1.1.1"
    assert mp["tile_size"] == 1024
    assert "CC BY 4.0" in mp["license"]
    assert "Agenzia ItaliaMeteo" in mp["attribution"]
    ids = [l["id"] for l in mp["layers"]]
    assert ids == ["ww3_hs", "ww3_t01", "shyfem_bolam_wl", "shyfem_ecmwf_wl", "shyfem_icon_wl"]
    for l in mp["layers"]:
        assert l["layer"].startswith("meteohub:")
        times = l["times"]
        assert len(times) >= 24
        assert times == sorted(set(times))
        assert l["start"] == times[0] and l["end"] == times[-1]
        assert l["count"] == len(times)
        # cadenza oraria
        epochs = [ML.parse_iso_utc(t) for t in times]
        assert all(b - a == 3600 for a, b in zip(epochs, epochs[1:]))
        assert l["unit"] in ("m", "s")
        assert l["bbox"] and len(l["bbox"]) == 4
    # ww3 e shyfem hanno orizzonti diversi: non vanno forzati allo stesso elenco
    ww3 = next(l for l in mp["layers"] if l["id"] == "ww3_hs")
    sh = next(l for l in mp["layers"] if l["id"] == "shyfem_icon_wl")
    assert ww3["count"] >= sh["count"] - 30
    assert "status" in mp and isinstance(mp["status"], dict)
    # C4: limite orizzonte e datum SHYFEM dichiarati nel manifest
    assert mp.get("datum_shyfem") == "non_dichiarato_dal_servizio"
    assert "datum" in mp.get("datum_shyfem_note", "").lower()
    assert "HTTP 400" in mp.get("horizon_note", "")
    for l in mp["layers"]:
        assert l["hours_remaining_at_generation"] >= 0
        assert l["hours_past_at_generation"] >= 0
        assert l["span_hours"] > 0 and l["cadence_hours"] == 1.0
        if l["group"] == "shyfem":
            assert l["datum"] == "non_dichiarato_dal_servizio"


def test_marine_layers_manifest_contract():
    """Manifest dei layer WebP pre-renderizzati (workflow marine-map.yml)."""
    mp, _ = _load(LAYERS)
    assert mp["schema"] == "meteorisk.marine_layers/1"
    assert mp["wms_url"] == "https://maps.mistralportal.it/wms"
    assert mp["wms_version"] == "1.3.0"
    assert mp["projection"].startswith("EPSG:3857")
    assert mp["bbox"] == [6.0, 35.0, 19.5, 47.0]
    assert mp["leaflet_bounds"] == [[35.0, 6.0], [47.0, 19.5]]
    assert mp["width"] == 1024 and mp["height"] == 1212
    assert mp["format"] == "image/webp" and mp["source_format"] == "image/png"
    assert "CC BY 4.0" in mp["license"] and "Agenzia ItaliaMeteo" in mp["attribution"]
    assert "lossless" in mp["license_note"].lower()
    ids = [l["id"] for l in mp["layers"]]
    assert ids[0] == "ww3_hs" and "ww3_t01" in ids
    # filtro temporale: il primo passo non e' piu' vecchio di generated_at - keep_past_minutes
    gen_epoch = ML.parse_iso_utc(mp["generated_at"])
    keep_past = (mp.get("status", {}).get("filter") or {}).get("keep_past_minutes", 60)
    cutoff_epoch = gen_epoch - int(round(float(keep_past) * 60))
    total = 0
    for l in mp["layers"]:
        steps = l["steps"]
        assert l["count"] == len(steps) >= 24, l["id"]
        assert ML.parse_iso_utc(l["times"][0]) >= cutoff_epoch, (l["id"], l["times"][0], mp["generated_at"])
        assert l["times"] == [s["t"] for s in steps]
        assert l["times"] == sorted(set(l["times"]))
        epochs = [ML.parse_iso_utc(t) for t in l["times"]]
        assert all(b - a == 3600 for a, b in zip(epochs, epochs[1:]))
        assert l["start"] == l["times"][0] and l["end"] == l["times"][-1]
        for s in steps:
            assert s["f"].startswith("data/mare/layers/%s/" % l["id"]) and s["f"].endswith(".webp")
            assert s["b"] > 0
        total += l["count"]
    assert total == mp["total_steps"]
    assert mp["total_bytes"] == sum(s["b"] for l in mp["layers"] for s in l["steps"])
    assert mp["total_bytes"] < 4_000_000
    raw = _raw(LAYERS)
    assert len(gzip.compress(raw, 9)) <= 12000


def test_marine_points_contract():
    """Payload compatto punti per la Mappa dei rischi (senza marine.json)."""
    pt, _ = _load(PTS)
    assert pt["schema"] == "meteorisk.marine_points/1"
    assert pt["point_count"] == 64 and len(pt["points"]) == 64
    assert 0 <= pt["now_h"] < pt["hours"]
    assert pt["days"] and len(pt["days"]) >= 7
    assert pt["daily"]["fields"][0] == "d" and len(pt["daily"]["fields"]) == 9
    assert len(pt["zones"]) == 12
    for z in pt["zones"]:
        assert 35 <= z["lat"] <= 47 and 6 <= z["lon"] <= 20, z["id"]
    idx = pt["h72"]["indices"]
    assert idx[0] == pt["now_h"] and len(idx) >= 12
    assert "CC BY 4.0" in pt["attribution"] and "Open-Meteo" in pt["attribution"]
    for p in pt["points"]:
        assert p["now"]["h"] == pt["now_h"]
        assert p["now"]["cls"] == ML.douglas_class(p["now"]["hs"])
        assert len(p["daily"]) == len(pt["days"])
        assert len(p["h72"]["hs"]) == len(idx)
        for row in p["daily"]:
            assert row[0] in pt["days"]
            assert row[7] == ML.douglas_class(row[1])
            assert row[8] in (None, "mareggiata", "forte", "estremo")
    raw = _raw(PTS)
    assert len(raw) < 120000, len(raw)
    assert len(gzip.compress(raw, 9)) < 30000


def test_marine_history_contract():
    """Archivio giornaliero C4: JSONL mensile in data/latest/mare_storico."""
    files = sorted(glob.glob(os.path.join(HIST_DIR, "*.jsonl")))
    if not files:
        pytest.skip("archivio mare_storico assente")
    for path in files:
        stem = os.path.basename(path)[:-len(".jsonl")]
        dates = []
        for line in _raw(path).decode("utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            assert rec["schema"] == "meteorisk.marine_history/1"
            assert rec["date"].startswith(stem + "-") and len(rec["date"]) == 10
            assert rec["hours_in_day"] in (23, 24, 25)
            assert rec["point_fields"] == ["hs_max", "hs_mean", "peak_h", "hdir", "hp", "sst_mean", "sl_min", "sl_max"]
            assert rec["zone_fields"] == ["hs_max", "hs_mean", "hs_p90", "sst_mean", "sl_min", "sl_max", "n_points", "max_point_id"]
            assert len(rec["points"]) == 64 and len(rec["zones"]) == 12
            for pid, row in rec["points"].items():
                assert len(row) == 8, pid
                assert row[0] is None or 0.0 <= row[0] <= 20.0
                assert row[2] is None or 0 <= row[2] <= 23
                assert row[5] is None or -2.0 <= row[5] <= 35.0
            for zid, row in rec["zones"].items():
                assert len(row) == 8, zid
                assert row[6] >= 0
            dates.append(rec["date"])
        assert dates == sorted(set(dates))
