#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Replay REALE del tracker cella (1.3.2.3) — nessun dato sintetico.

Il replay ricostruisce le frame-liste dai PUNTI OSSERVATI pubblicati nel
fixture reale congelato `real_1446_tracks.json` / `real_1446_storm_tracks.json`
(run 2026-11-21T14:46:06Z, gli stessi JSON pubblicati allora): i punti
`observed=false` / `position_source='coasted'` NON entrano nell'input.

Regola 1.3.2.3 verificata qui (sostituisce il vecchio COAST2 di 2 frame):
  - su frame VALIDI non si crea nessun punto stimato: 0 punti coasted, nessuna
    morte `coasting_expired` (prima: 2 frame di coasting su ogni frame senza
    match -> 31 punti stimati su 216 = 14,4% e 15/17 morti coasting_expired);
  - la morte su frame valido e' `dissipated` (o `lost` se il candidato e'
    rifiutato dal gate 110 km/h), non `coasting_expired`;
  - un buco di dato (frame non valido) produce punti stimati marcati
    `observed=false` / `position_source='coasted'`, al massimo 1 frame.
"""
import json
import math
import os

from radar_engine import models, storm_tracking as stm, tracking as trk
from radar_engine.config import CONFIG

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))
RADAR = os.path.join(ROOT, "scripts", "tests", "fixtures")


def _load(name):
    with open(os.path.join(RADAR, "real_1446_" + name), encoding="utf-8") as fh:
        return json.load(fh)


def _frames(points, key):
    """Frame-liste dai soli PUNTI OSSERVATI (coasted esclusi)."""
    by_frame, seen = {}, set()
    for p in points:
        fi = p.get("frame_index", -1)
        if int(fi) < 0:
            continue
        if p.get("observed") is False or p.get("position_source") == "coasted":
            continue
        ident = (fi, p.get(key))
        if ident is None or ident in seen:
            continue
        seen.add(ident)
        by_frame.setdefault(int(fi), []).append(p)
    out = []
    for k in sorted(by_frame):
        pts = sorted(by_frame[k], key=lambda p: str(p.get(key)))
        out.append((k, min(int(p["timestamp_ms"]) for p in pts), pts))
    return out


def _cell(p):
    return models.DetectedCell(
        cell_id=p["cell_id"], timestamp_ms=int(p["timestamp_ms"]),
        timestamp_iso=p["timestamp"], area_km2=p["area_km2"],
        centroid_raster=(0.0, 0.0), centroid_lonlat=tuple(p["lonlat"]),
        bbox_raster=(0, 0, 1, 1), max_dbz=p["max_dbz"], mean_dbz=p["mean_dbz"],
        p90_dbz=p["max_dbz"], eccentricity=p.get("eccentricity"),
        solidity=p.get("solidity") or 1.0, compactness=p.get("compactness") or 1.0,
        pixel_count=1, frame_index=int(p["frame_index"]))


def _obj(p):
    area = float(p["area_km2"])
    o = models.StormObject(
        storm_object_id=p["storm_object_id"], timestamp_ms=int(p["timestamp_ms"]),
        timestamp_iso=p["timestamp"], frame_index=int(p["frame_index"]), cells=[],
        centroid_lonlat=tuple(p["lonlat"]), area_km2=area,
        equiv_radius_km=math.sqrt(max(area, 0.0) / math.pi),
        bbox_lonlat=tuple(p["lonlat"] + p["lonlat"]), convex_hull_lonlat=[],
        max_dbz=p["max_dbz"], mean_dbz=p["mean_dbz"], p90_dbz=p["max_dbz"],
        cell_density=int(p.get("cell_count") or 1))
    o.tracking_ambiguity = p.get("tracking_ambiguity")
    o.ambiguity_reason = {"merge_split": False, "competing": 1}
    return o


def _run_cell(frames, gap_at=None):
    coast = dict(CONFIG["coasting"])
    tr = trk.Tracker(dict(CONFIG["tracking"]), coasting_cfg=coast)
    for pos, (k, ts, pts) in enumerate(frames):
        if gap_at is not None and pos in gap_at:
            tr.update([], k, frame_ts_ms=ts,
                      frame_context={"valid": False,
                                     "null_reason": "no_valid_frame"})
        else:
            tr.update([_cell(p) for p in pts], k, frame_ts_ms=ts,
                      frame_context={"valid": True, "coverage_ok": True})
    tr.complete_cycles()
    return tr, tr.finalize()


def _replay():
    tj, sj = _load("tracks.json"), _load("storm_tracks.json")
    cframes = _frames([p for t in tj["tracks"] for p in t["points"]], "cell_id")
    sframes = _frames([p for t in sj["tracks"] for p in t["points"]],
                      "storm_object_id")
    tr, ctracks = _run_cell(cframes)
    s = stm.StormObjectTracker(CONFIG["storm"],
                               coasting_cfg=dict(CONFIG["coasting"]))
    for k, ts, pts in sframes:
        s.update([_obj(p) for p in pts], k, frame_ts_ms=ts,
                 frame_context={"valid": True, "coverage_ok": True})
    s.complete_cycles()
    return tr, ctracks, s, s.finalize()


def _summary(tracker, tracks, kind):
    m = trk.tracking_metrics(tracks, kind, min_hits=2)
    dk = {}
    for t in tracks:
        if t.status == models.STATUS_DEAD:
            dk[t.death_kind] = dk.get(t.death_kind, 0) + 1
    return {
        "n_tracks": len([t for t in tracks
                         if len([p for p in t.points
                                 if getattr(p, "frame_index", 0) >= 0]) >= 2]),
        "n_all": len(tracks),
        "active": sum(1 for t in tracks if t.status == models.STATUS_ACTIVE),
        "death_kinds": dk,
        "coasted_points": tracker.coasting["coasted_points"],
        "coasted_tracks_recovered": tracker.coasting["coasted_tracks_recovered"],
        "kept_by_overlap": getattr(tracker, "kept_by_overlap", 0),
        "reids_stitched": getattr(tracker, "reids_stitched", 0),
        "continuity_rejections": getattr(tracker, "continuity_rejections", 0),
        "id_switch_rate": m["id_switch_rate"],
        "id_switch_jumps": m["id_switch_jumps"],
        "id_switch_reids": m["id_switch_reids"],
        "median_duration_min": m["median_duration_min"],
        "pct_reliable": m["pct_reliable"],
    }


def test_config_1323_values():
    assert CONFIG["coasting"]["max_coast_frames"] == 1
    assert CONFIG["coasting"]["policy"] == "gap_only"
    assert CONFIG["coasting"]["allow_on_valid_frame"] is False
    assert CONFIG["tracking"]["max_coast_frames"] == 0
    assert CONFIG["storm"]["tracking"]["max_coast_frames"] == 0
    assert CONFIG["storm"]["tracking"]["max_storm_speed_kmh"] == 110.0
    assert CONFIG["tracking"]["max_storm_speed_kmh"] == 110.0
    assert CONFIG["tracking"]["cost_formula"] == "improved"


def test_replay_real_has_frames():
    tj = _load("tracks.json")
    frames = _frames([p for t in tj["tracks"] for p in t["points"]],
                     "cell_id")
    assert len(frames) >= 2
    assert sum(len(p) for _k, _t, p in frames) >= 100


def test_replay_valid_frames_have_zero_coasted_points():
    tr, tracks, s, stracks = _replay()
    assert tr.coasting["coasted_points"] == 0
    assert s.coasting["coasted_points"] == 0
    for t in tracks + stracks:
        for p in t.points:
            if getattr(p, "frame_index", 0) < 0:
                continue
            assert getattr(p, "observed", True) is True
            assert getattr(p, "position_source", None) != "coasted"


def test_replay_no_coasting_expired_deaths_on_valid_frames():
    tr, tracks, s, stracks = _replay()
    for t in tracks + stracks:
        if t.status == models.STATUS_DEAD:
            assert t.death_kind != models.DEATH_KIND_COASTING_EXPIRED
            assert t.death_kind in (models.DEATH_KIND_DISSIPATED,
                                    models.DEATH_KIND_LOST,
                                    models.DEATH_KIND_MERGED_INTO)


def test_replay_no_unflagged_centroid_jump_on_valid_frames():
    # Nessun salto >110 km/h NON dichiarato: ogni segmento sopra il gate e'
    # un passo `centroid_jump` (overlap-kept) con area 0,5-2x, oppure il gate
    # lo rifiuta (nuova track). Nel fixture restano 2 passi centroid_jump cella.
    tr, tracks, s, stracks = _replay()
    flagged = 0
    for t in tracks + stracks:
        obs = [p for p in t.points
               if getattr(p, "observed", True)
               and getattr(p, "frame_index", 0) >= 0]
        for a, b in zip(obs, obs[1:]):
            dt_h = (b.timestamp_ms - a.timestamp_ms) / 3600000.0
            assert dt_h > 0
            speed = trk.haversine_km(a.lonlat, b.lonlat) / dt_h
            if speed <= 110.0 + 1e-6:
                continue
            assert getattr(b, "centroid_jump", False) is True, speed
            ratio = b.area_km2 / max(a.area_km2, 1e-9)
            assert 0.5 <= ratio <= 2.0, ratio
            flagged += 1
    assert flagged == 2


def test_replay_measured_numbers_cell_and_storm():
    # Numeri MISURATI sul fixture reale con il codice 1.3.2.3 (input = soli
    # punti osservati: 185 celle / 66 storm object su 6 frame).
    tr, tracks, s, stracks = _replay()
    cell = _summary(tr, tracks, "cell")
    storm = _summary(s, stracks, "storm_object")
    assert cell["n_tracks"] == 46
    assert cell["n_all"] == 48
    assert cell["active"] == 28
    assert cell["coasted_points"] == 0
    assert cell["death_kinds"] == {
        models.DEATH_KIND_MERGED_INTO: 2,
        models.DEATH_KIND_LOST: 8,
        models.DEATH_KIND_DISSIPATED: 10,
    }
    assert cell["kept_by_overlap"] == 2
    assert cell["reids_stitched"] == 3
    assert cell["continuity_rejections"] == 12
    assert cell["id_switch_jumps"] == 0
    assert cell["id_switch_rate"] == 0.109
    assert storm["n_tracks"] == 14
    assert storm["active"] == 9
    assert storm["coasted_points"] == 0
    assert storm["death_kinds"] == {
        models.DEATH_KIND_LOST: 2,
        models.DEATH_KIND_DISSIPATED: 3,
    }
    assert storm["kept_by_overlap"] == 0
    assert storm["reids_stitched"] == 1
    assert storm["id_switch_jumps"] == 0


def test_replay_gap_frame_coasts_once_and_marks_unobserved():
    tj = _load("tracks.json")
    frames = _frames([p for t in tj["tracks"] for p in t["points"]],
                     "cell_id")
    tr, tracks = _run_cell(frames, gap_at={3})
    assert tr.coasting["coasted_points"] > 0          # solo il buco dichiarato
    assert tr.coasting["coasted_tracks_recovered"] > 0
    estimated = [p for t in tracks for p in t.points
                 if getattr(p, "position_source", None) == "coasted"]
    assert len(estimated) == tr.coasting["coasted_points"]
    assert all(p.observed is False for p in estimated)
    assert all(p.cell_id is None for p in estimated)
    # al massimo 1 punto stimato per track (max_coast_frames=1)
    for t in tracks:
        est = [p for p in t.points
               if getattr(p, "position_source", None) == "coasted"]
        assert len(est) <= 1
    for t in tracks:
        if t.status == models.STATUS_DEAD:
            assert t.death_kind != models.DEATH_KIND_COASTING_EXPIRED
