# -*- coding: utf-8 -*-
"""Test 1.3.2.34 (BUILD 297) - contratto data_status/fallback, tracking 5 classi, palette incertezza, heartbeat phenomena."""
import datetime as dt
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from quality import status_contract
from radar_engine import tracking_quality


def test_status_contract_with_and_without_reliability():
    doc = status_contract.load_reliability(os.path.join(ROOT, "docs", "DATA_RELIABILITY_STATUS.json"))
    assert doc is not None
    st = status_contract.build_data_status(
        "radar_engine_dpc", source_status="OK", evaluated_at="2026-12-30T00:00:00Z",
        fallback_active=True, fallback_reason="volume publish skipped", source_slot="2026-12-30T00:00:00Z",
        reliability_doc=doc)
    assert st["schema"] == "meteorisk.data_status/1"
    assert st["source_id"] == "radar_engine_dpc"
    assert st["reliability_available"] is True
    assert st["reliability_level"] in ("OTTIMA", "BUONA", "LIMITATA", "INSUFFICIENTE", "NON DISPONIBILE")
    src = [s for s in doc["sources"] if s["id"] == "radar_engine_dpc"][0]
    assert st["reliability_level"] == src["level"]
    assert st["reliability_reasons"] == src["reasons"]
    assert st["evaluated_at"] == doc["evaluated_at"]
    assert st["fallback_active"] is True and st["fallback_reason"]
    assert st["source_slot"] == "2026-12-30T00:00:00Z"
    # Senza documento: nessun livello inventato
    st2 = status_contract.build_data_status("radar_engine_dpc", evaluated_at="2026-12-30T00:00:00Z")
    assert st2["reliability_available"] is False
    assert st2["reliability_level"] is None
    assert st2["reliability_reasons"] == []
    assert st2["evaluated_at"] == "2026-12-30T00:00:00Z"


def test_status_contract_fallback_and_mapping():
    fb = status_contract.build_fallback(False)
    assert fb == {"schema": "meteorisk.fallback/1", "active": False, "reason": None, "since": None}
    fb2 = status_contract.build_fallback(True, "errore", "2026-12-30T00:00:00Z")
    assert fb2["active"] is True and fb2["reason"] == "errore" and fb2["since"] == "2026-12-30T00:00:00Z"
    assert status_contract.fallback_from_warnings(["volume publish skipped: x"])[0] is True
    assert status_contract.fallback_from_warnings(["ok"]) == (False, None)
    assert status_contract.PRODUCT_SOURCE_MAP["rischi"] == ["forecast_openmeteo"]
    assert status_contract.PRODUCT_SOURCE_MAP["nowcast"] == ["radar_nowcast"]
    # La mappa Python e quella JS (stessa copia nel client) coincidono per le chiavi principali
    html = open(os.path.join(ROOT, "mri-light-1.3.2.34.html"), encoding="utf-8").read()
    for key in ("forecast-maps", "forecast", "rischi", "radar-player", "live", "nowcast"):
        assert "'%s':" % key in html


def test_tracking_quality_five_classes_and_stale():
    storm_good = {"track_type": "storm_object", "tracking_confidence": "full",
                  "motion_quality": "reliable", "motion_confidence": "high",
                  "tracking_ambiguity": "low", "motion_status": "valid", "n_observed": 6}
    cell_good = {"track_type": "cell", "tracking_confidence": "full", "motion_quality": "reliable"}
    low = {"tracking_confidence": "low", "motion_quality": "unreliable"}
    unstable = {"track_coherent": False, "tracking_confidence": "full", "motion_quality": "reliable"}
    unstable_jump = {"tracking_confidence": "full", "motion_quality": "reliable",
                     "centroid_jump_points": 2}
    unstable_seg = {"tracking_confidence": "full", "motion_quality": "reliable",
                    "points": [{"lat": 44.0, "lon": 9.0, "time": "2026-12-30T10:00:00Z"},
                               {"lat": 45.2, "lon": 9.0, "time": "2026-12-30T10:05:00Z"}]}
    interrupted = {"status": "dead", "death_kind": "lost", "tracking_confidence": "full",
                   "motion_quality": "reliable"}
    interrupted_coast = {"tracking_confidence": "full", "motion_quality": "reliable",
                         "points": [{"observed": False, "position_source": "coasted"}]}
    assert tracking_quality.classify_quality(storm_good, kind="storm_object")["quality_class"] == "OTTIMA"
    assert tracking_quality.classify_quality(cell_good, kind="cell")["quality_class"] == "BUONA"
    assert tracking_quality.classify_quality(low)["quality_class"] == "INCERTA"
    assert tracking_quality.classify_quality(unstable)["quality_class"] == "INSTABILE"
    assert tracking_quality.classify_quality(unstable_jump)["quality_class"] == "INSTABILE"
    assert tracking_quality.classify_quality(unstable_seg)["quality_class"] == "INSTABILE"
    assert tracking_quality.classify_quality(interrupted)["quality_class"] == "INTERROTTA"
    assert tracking_quality.classify_quality(interrupted_coast)["quality_class"] == "INTERROTTA"
    # G5: sorgente in ritardo declassa a INCERTA con motivo source_stale
    stale = tracking_quality.classify_quality(storm_good, kind="storm_object", source_stale=True)
    assert stale["quality_class"] == "INCERTA" and "source_stale" in stale["quality_basis"]
    d = {"tracking_confidence": "full", "motion_quality": "reliable"}
    tracking_quality.annotate_track(d, kind="cell", source_stale=True)
    assert d["quality_class"] == "INCERTA" and d["quality_source_stale"] is True and d["quality_basis"]


def test_nowcast_ensemble_palette_dedicated_no_green():
    import re
    from radar_engine import nowcast_ensemble as ne
    html = open(os.path.join(ROOT, "mri-light-1.3.2.34.html"), encoding="utf-8").read()
    risk = re.search(r"var RISK_BAND_COLORS = \[([^\]]+)\]", html)
    assert risk
    risk_cols = []
    for hx in re.findall(r"#[0-9a-fA-F]{6}", risk.group(1)):
        risk_cols.append((int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)))
    nowcast = json.load(open(os.path.join(ROOT, "data", "radar", "nowcast.json"), encoding="utf-8"))
    intensity = [tuple(x["rgb"]) for x in nowcast["legend"]]
    assert risk_cols and intensity
    palette = [tuple(rgb) for _, rgb in ne.PROB_PALETTE]

    def dist(a, b):
        return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5

    min_int = min(dist(c, i) for c in palette for i in intensity)
    min_risk = min(dist(c, r) for c in palette for r in risk_cols)
    assert min_int >= 60.0, min_int
    assert min_risk >= 60.0, min_risk
    # mai verde semaforo: nessuno stop con G dominante su R e B
    assert all(not (c[1] > c[0] and c[1] > c[2]) for c in palette)
    # fallback client allineato alla palette (stessi stop rgb)
    for c in palette:
        assert "rgb(%d,%d,%d)" % c in html


def test_producers_emit_status_and_fallback():
    from radar_engine import rain_intense
    p = rain_intense.build_payload(available=False, null_reason="x", generated_at="2026-12-30T00:00:00Z",
                                   slot_ms=None, slot_iso=None, events=[], coverage=None,
                                   fetch_source="fetch_frames_fallback")
    assert p["fallback"]["active"] is True
    assert p["data_status"]["schema"] == "meteorisk.data_status/1"
    assert p["data_status"]["source_id"] == "radar_derived_products"
    assert p["data_status"]["reliability_available"] is True
    assert p["data_status"]["source_status"] == "UNAVAILABLE"
    p2 = rain_intense.build_payload(available=True, null_reason=None, generated_at="2026-12-30T00:00:00Z",
                                    slot_ms=1, slot_iso="2026-12-30T00:00:00Z", events=[], coverage=None,
                                    fetch_source="dpc_bundle")
    assert p2["fallback"]["active"] is False and p2["data_status"]["fallback_active"] is False
    # Gli altri produttori contengono il contratto (verifica statica sul sorgente)
    for rel, needle in (("radar_engine/output.py", "_contract_block(payload, bundle)"),
                        ("radar_engine/nowcast_field.py", 'payload["data_status"]'),
                        ("radar_engine/snow_estimate.py", 'source_id' if False else 'radar_derived_products'),
                        ("build_meteorisk_dataset.py", "_contract_metadata(metadata)")):
        src = open(os.path.join(SCRIPTS, rel), encoding="utf-8").read()
        assert needle in src, rel
    assert "annotate_track" in open(os.path.join(SCRIPTS, "radar_engine/output.py"), encoding="utf-8").read()


def test_phenomena_heartbeat_written_even_noop(tmp_path):
    from phenomena import engine, events as ev_store
    radar = tmp_path / "radar"
    out = tmp_path / "phenomena"
    radar.mkdir()
    out.mkdir()
    (radar / "latest.json").write_text(json.dumps({"status": "missing"}), encoding="utf-8")
    r1 = engine.run(radar_dir=str(radar), out_dir=str(out), provider_name="mli",
                    network=False, now=dt.datetime(2026, 12, 30, 10, 0, tzinfo=dt.timezone.utc))
    hb1 = json.loads((out / "heartbeat.json").read_text(encoding="utf-8"))
    assert hb1["schema"] == "meteorisk.phenomena_heartbeat/1"
    assert hb1["degraded"] is True and hb1["events_written"] is True
    ev_bytes = (out / "events.json").read_bytes()
    bd_bytes = (out / "badges.json").read_bytes()
    assert hb1["run_at"]
    # Secondo run: events/badges in no-op (stesso contenuto sostanziale), heartbeat aggiornato
    r2 = engine.run(radar_dir=str(radar), out_dir=str(out), provider_name="mli",
                    network=False, now=dt.datetime(2026, 12, 30, 10, 5, tzinfo=dt.timezone.utc))
    hb2 = json.loads((out / "heartbeat.json").read_text(encoding="utf-8"))
    assert (out / "events.json").read_bytes() == ev_bytes
    assert (out / "badges.json").read_bytes() == bd_bytes
    assert r2["events_written"] is False and r2["badges_written"] is False
    assert hb2["run_at"] != hb1["run_at"]
    assert hb2["events_written"] is False and hb2["badges_written"] is False
    assert ev_store.build_heartbeat("2026-12-30T00:00:00Z", degraded=False, events=2, active=1)["active"] == 1


def test_catalog_phenomena_uses_heartbeat_freshness(tmp_path):
    from quality import catalog
    import datetime as dt
    root = tmp_path
    (root / "data" / "phenomena").mkdir(parents=True)
    (root / "data" / "radar").mkdir(parents=True)
    (root / "data" / "phenomena" / "events.json").write_text(json.dumps(
        {"generated_at": "2020-01-01T00:00:00Z", "window_hours": 24, "events": []}), encoding="utf-8")
    (root / "data" / "phenomena" / "badges.json").write_text(json.dumps(
        {"generated_at": "2020-01-01T00:00:00Z", "radar_timestamp": "2020-01-01T00:00:00Z", "badges": []}), encoding="utf-8")
    now = dt.datetime(2026, 12, 30, 12, 0, tzinfo=dt.timezone.utc)
    (root / "data" / "phenomena" / "heartbeat.json").write_text(json.dumps(
        {"schema": "meteorisk.phenomena_heartbeat/1", "run_at": "2026-12-30T11:50:00Z",
         "radar_timestamp": "2026-12-30T11:45:00Z", "degraded": False, "events": 0, "active": 0}),
        encoding="utf-8")
    ctx = catalog.Context(str(root), now)
    spec = [s for s in catalog.SOURCES if s.id == "phenomena_events"][0]
    assert "data/phenomena/heartbeat.json" in spec.files
    assert spec.max_age_min == 60.0
    res = catalog.eval_phenomena(ctx, spec)
    checks = {c.id: c for c in res["checks"]}
    assert checks["freshness.heartbeat"].status == "PASS"
    assert checks["coherence.heartbeat_schema"].status == "PASS"
    assert res["last_data_utc"] == "2026-12-30T11:50:00Z"
    # heartbeat vecchio -> FAIL fresco
    (tmp_path / "data" / "phenomena" / "heartbeat.json").write_text(json.dumps(
        {"schema": "meteorisk.phenomena_heartbeat/1", "run_at": "2026-12-30T08:00:00Z",
         "degraded": False, "events": 0, "active": 0}), encoding="utf-8")
    ctx2 = catalog.Context(str(root), now)
    res2 = catalog.eval_phenomena(ctx2, spec)
    checks2 = {c.id: c for c in res2["checks"]}
    assert checks2["freshness.heartbeat"].status != "PASS"
