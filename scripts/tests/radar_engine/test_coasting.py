#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Coasting 1.3.2.3 — SOLO su buchi di dato, max 1 frame (test sintetici).

Regola (audit 2026-12-17 -> 1.3.2.3):
  - su un frame VALIDO senza associazione NON si crea nessun punto stimato:
    la track muore `dissipated` (prima: 2 frame di coasting su qualunque frame
    senza match -> 408/1674 punti stimati e 87/105 morti coasting_expired);
  - un punto stimato si crea SOLO su un buco di dato (frame non valido o
    copertura insufficiente), al massimo 1 frame; stale e contesto assente
    vietano il coasting con null_reason esplicito;
  - il punto stimato e' observed=False / position_source='coasted', non entra
    nel fit del moto, non allunga duration_observed_min e non e' un frame
    osservato (duration_observed_min invariato).

Tutti i casi usano celle/oggetti e timestamp SINTETICI: verificano la
MECCANICA, non un guadagno meteorologico. Il replay reale e' in
scripts/validation/coast_acceptance.py e in scripts/tests/radar_engine/
test_coast2_replay_acceptance.py.
"""

import math

from radar_engine import models
from radar_engine import output
from radar_engine import tracking as trk
from radar_engine import storm_tracking as st
from radar_engine.config import CONFIG

from conftest import make_cell

T0 = 1_777_027_200_000
STEP = 300_000
COAST_CFG = dict(CONFIG.get("coasting") or {})
VALID = {"valid": True, "coverage_ok": True}
GAP = {"valid": False, "null_reason": "no_valid_frame"}
STALE = {"valid": True, "stale": True}


def _tracker():
    return trk.Tracker(dict(CONFIG["tracking"]), coasting_cfg=COAST_CFG)


def _storm_tracker():
    return st.StormObjectTracker(CONFIG["storm"], coasting_cfg=COAST_CFG)


def _cell(i, lon, ts=None):
    return make_cell(lon, 41.0, T0 + i * STEP if ts is None else ts,
                     cell_id="c{}".format(i), frame_index=i)


def _obj(i, lon):
    cells = [_cell(i, lon), _cell(i, lon + 0.005)]
    area = sum(c.area_km2 for c in cells)
    o = models.StormObject(
        storm_object_id="o{}".format(i), timestamp_ms=T0 + i * STEP,
        timestamp_iso=cells[0].timestamp_iso, frame_index=i, cells=cells,
        centroid_lonlat=(lon, 41.0), area_km2=area,
        equiv_radius_km=math.sqrt(area / math.pi),
        bbox_lonlat=(lon, 41.0, lon + 0.01, 41.01),
        convex_hull_lonlat=[], max_dbz=55.0, mean_dbz=50.0, p90_dbz=52.0,
        cell_density=2)
    o.tracking_ambiguity = "low"
    o.ambiguity_reason = {"merge_split": False, "competing": 1}
    return o


# (a) VALID frame without match -> NO coasting, death dissipated --------------
def test_valid_frame_without_match_does_not_coast_and_dissipates():
    t = _tracker()
    t.update([_cell(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    t.update([_cell(1, 12.10)], 1, frame_ts_ms=T0 + STEP, frame_context=VALID)
    t.update([], 2, frame_ts_ms=T0 + 2 * STEP, frame_context=VALID)
    track = t.tracks[0]
    assert track.status == models.STATUS_DEAD
    assert track.death_kind == models.DEATH_KIND_DISSIPATED
    assert track.death_kind != models.DEATH_KIND_COASTING_EXPIRED
    assert len(track.points) == 2
    assert t.coasting["coasted_points"] == 0
    assert all(p.observed is True for p in track.points)


def test_valid_frame_with_cells_but_no_match_dissipates_not_coasting():
    t = _tracker()
    t.update([_cell(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    # cella lontanissima: il gate 110 km/h rifiuta l'associazione
    t.update([_cell(1, 20.00)], 1, frame_ts_ms=T0 + STEP,
             frame_context=VALID)
    track = t.tracks[0]
    assert track.status == models.STATUS_DEAD
    assert track.death_kind == models.DEATH_KIND_LOST   # gated -> lost
    assert t.coasting["coasted_points"] == 0
    assert len(t.tracks) == 2


# (b) GAP frame -> one coasted point, marked observed=False -------------------
def test_gap_frame_creates_one_coasted_point_and_is_never_observed():
    t = _tracker()
    t.update([_cell(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    t.update([_cell(1, 12.10)], 1, frame_ts_ms=T0 + STEP, frame_context=VALID)
    t.update([], 2, frame_ts_ms=T0 + 2 * STEP, frame_context=GAP)
    track = t.tracks[0]
    assert track.status == models.STATUS_ACTIVE
    assert len(track.points) == 3
    pt = track.points[-1]
    assert pt.position_source == "coasted" and pt.observed is False
    assert pt.cell_id is None and pt.frame_index == 2
    # 0.1 deg lon / 5 min propagato di un altro passo -> ~12.20
    assert 12.19 <= pt.lonlat[0] <= 12.21
    assert t.coasting["coasted_points"] == 1
    # riassociazione al frame 3: il punto stimato NON diventa origine del gate
    t.update([_cell(3, 12.30)], 3, frame_ts_ms=T0 + 3 * STEP,
             frame_context=VALID)
    assert track.status == models.STATUS_ACTIVE
    assert t.coasting["coasted_tracks_recovered"] == 1
    assert track.points[-1].observed is True
    # il punto stimato serializzato dichiara observed=false/position_source
    d = track.to_dict()
    coasted = [p for p in d["points"] if p.get("position_source") == "coasted"]
    assert len(coasted) == 1 and coasted[0]["observed"] is False
    assert d["n_observed"] == 3 and d["n_coasted"] == 1
    assert d["last_point_observed"] is True and d["last_point_coasted"] is False


def test_gap_frame_storm_layer():
    s = _storm_tracker()
    s.update([_obj(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    s.update([_obj(1, 12.10)], 1, frame_ts_ms=T0 + STEP, frame_context=VALID)
    s.update([], 2, frame_ts_ms=T0 + 2 * STEP, frame_context=GAP)
    track = s.tracks[0]
    assert track.status == models.STATUS_ACTIVE
    assert track.points[-1].position_source == "coasted"
    assert track.points[-1].observed is False
    assert s.coasting["coasted_points"] == 1


# (c) max 1 frame: second consecutive gap kills; never coasting_expired ------
def test_second_gap_frame_kills_track_without_coasting_expired():
    t = _tracker()
    t.update([_cell(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    t.update([_cell(1, 12.10)], 1, frame_ts_ms=T0 + STEP, frame_context=VALID)
    t.update([], 2, frame_ts_ms=T0 + 2 * STEP, frame_context=GAP)
    assert t.tracks[0].status == models.STATUS_ACTIVE
    t.update([], 3, frame_ts_ms=T0 + 3 * STEP, frame_context=GAP)
    track = t.tracks[0]
    assert track.status == models.STATUS_DEAD
    assert models.EVENT_DEATH in track.events
    assert track.death_kind != models.DEATH_KIND_COASTING_EXPIRED
    assert track.death_kind == models.DEATH_KIND_LOST   # buco di dato
    assert len(track.points) == 3                        # 2 obs + 1 stima
    assert t.coasting["coasted_points"] == 1
    assert t.coasting["coasted_tracks_recovered"] == 0


def test_insufficient_coverage_is_a_data_gap_stale_is_a_veto():
    bad = {"valid": True, "coverage_ok": False, "coverage_fraction": 0.01,
           "min_coverage_fraction": 0.05}
    allowed, reason = trk.coast_frame_context(bad)
    assert allowed is True and reason == "insufficient_coverage"
    # stale: vietato con motivo esplicito, nessun punto stimato
    t = _tracker()
    t.update([_cell(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    t.update([_cell(1, 12.10)], 1, frame_ts_ms=T0 + STEP, frame_context=VALID)
    t.update([], 2, frame_ts_ms=T0 + 2 * STEP, frame_context=STALE)
    track = t.tracks[0]
    assert track.status == models.STATUS_DEAD
    assert track.coasting_null_reason == "stale_data"
    assert t.coasting["coasted_points"] == 0
    assert t.coasting["null_reasons"]["stale_data"] == 1
    # frame valido: il coasting non e' applicabile (dissipazione, non un veto)
    allowed, reason = trk.coast_frame_context(VALID)
    assert allowed is False and reason == "frame_valid_no_coasting"
    # contesto assente: vietato
    allowed, reason = trk.coast_frame_context(None)
    assert allowed is False and reason == "frame_context_missing"


def test_gap_without_timestamp_does_not_invent_a_position():
    t = _tracker()
    t.update([_cell(0, 12.00)], 0, frame_ts_ms=T0, frame_context=VALID)
    t.update([_cell(1, 12.10)], 1, frame_ts_ms=T0 + STEP, frame_context=VALID)
    t.update([], 2, frame_ts_ms=None, frame_context=GAP)
    track = t.tracks[0]
    assert track.status == models.STATUS_DEAD
    assert len(track.points) == 2
    assert t.coasting["coasted_points"] == 0
    assert t.coasting["null_reasons"]["frame_timestamp_missing"] == 1


# (d) motion fit identical with and without coasted point ---------------------
def test_motion_fit_identical_with_and_without_coasted_point():
    # 5 osservazioni su 6 frame; il frame 2 e' un buco (coasted) in `with_coast`.
    frames = [(0, 12.00), (1, 12.10), (3, 12.30), (4, 12.40), (5, 12.50)]
    base = models.Track(1, T0)
    coasted = models.Track(1, T0)
    for i, lon in frames:
        c = _cell(i, lon)
        base.points.append(models.TrackPoint(1, i, c))
        coasted.points.append(models.TrackPoint(1, i, c))
    gap = models.TrackPoint(1, 2, _cell(2, 12.20))
    gap.position_source, gap.observed = "coasted", False
    coasted.points.insert(2, gap)
    t1 = trk.Tracker(dict(CONFIG["tracking"]))
    t2 = trk.Tracker(dict(CONFIG["tracking"]))
    t1.tracks, t2.tracks = [base], [coasted]
    t1.finalize()
    t2.finalize()
    for key in ("velocity_kmh", "direction_toward_deg", "direction_from_deg",
                "distance_km", "duration_min", "duration_observed_min",
                "motion_quality", "motion_null_reason"):
        assert base.motion[key] == coasted.motion[key], key
    assert base.tracking_confidence == coasted.tracking_confidence
    assert base.to_dict()["duration_observed_min"] == \
        coasted.to_dict()["duration_observed_min"]


# config / output ------------------------------------------------------
def test_config_new_coasting_policy_and_110kmh_gate():
    assert CONFIG["coasting"]["max_coast_frames"] == 1
    assert CONFIG["coasting"]["policy"] == "gap_only"
    assert CONFIG["coasting"]["allow_on_valid_frame"] is False
    assert CONFIG["tracking"]["max_coast_frames"] == 0
    assert CONFIG["storm"]["tracking"]["max_coast_frames"] == 0
    assert CONFIG["tracking"]["max_storm_speed_kmh"] == 110.0
    assert CONFIG["storm"]["tracking"]["max_storm_speed_kmh"] == 110.0
    assert CONFIG["tracking"]["cost_formula"] == "improved"
    assert "SCELTA INGEGNERISTICA" in CONFIG["coasting"]["reference"]


def test_latest_publishes_counters_without_raw_points(tmp_path):
    b = models.EngineBundle("ok", "2026-04-30T10:00:00Z", output.SOURCE_LABEL)
    b.radar_timestamp_iso = "2026-04-30T10:00:00Z"
    b.radar_timestamp_ms = T0
    b.cells_by_frame = [[], []]
    b.tracks = []
    b.tracking_metrics = trk.build_tracking_metrics(
        [], [], cell_coasting={"coasted_points": 3,
                               "coasted_tracks_recovered": 2,
                               "null_reasons": {"stale_data": 1}},
        storm_coasting={"coasted_points": 1,
                        "coasted_tracks_recovered": 0,
                        "null_reasons": {"no_valid_frame": 2}})
    out = str(tmp_path / "radar")
    paths = output.write_outputs(b, out)
    import json
    with open(paths["latest.json"], encoding="utf-8") as fh:
        latest = json.load(fh)
    assert latest["coasted_points"] == 4
    assert latest["coasted_tracks_recovered"] == 2
    assert latest["coasting_null_reasons"] == {
        "stale_data": 1, "no_valid_frame": 2}
    assert "points" not in latest and "positions" not in latest
