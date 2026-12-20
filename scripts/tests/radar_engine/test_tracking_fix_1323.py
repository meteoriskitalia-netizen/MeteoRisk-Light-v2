#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FIX TRACKING 1.3.2.2 -> 1.3.2.3 (audit 2026-12-17).

Copre i difetti misurati sul payload 2026-12-17T17:55Z (1.3.1.11) e le
regole nuove:
  - costo celle improved (predizione) e gate 110 km/h esplicito in config;
  - overlap-kept con guardia d'area 0,5-2x anche per gli storm object;
  - re-ID in-run anche per gli storm object;
  - coasting solo su buchi di dato, observed/estimated esposti;
  - `min_hits_publish` configurabile: singleton dichiarati in latest.json e
    nessun track_id inesistente nei GeoJSON;
  - una struttura/track e' active/on_latest solo con OSSERVAZIONE recente
    (ultimo punto coasted escluso da status, last_seen, position, area);
  - tracking_metrics pubblicato in latest.json e parametrizzato su min_hits.
"""
import math

from radar_engine import models, output
from radar_engine import convective_structure as cs
from radar_engine import forecast
from radar_engine import storm_tracking as stm
from radar_engine import tracking as trk
from radar_engine.config import CONFIG

from conftest import make_cell

T0 = 1_777_027_200_000
STEP = 300_000
LAT = 45.0
KM_PER_DEG_LON = 111.32 * math.cos(math.radians(LAT))


def _deg(km):
    return km / KM_PER_DEG_LON


def _cell(lon, ts, *, area=120.0, dbz=42.0, fi=0, cid=None, lat=LAT):
    return make_cell(lon, lat, ts, area_km2=area, max_dbz=dbz,
                     mean_dbz=dbz - 4.0, p90_dbz=dbz - 1.0,
                     frame_index=fi, cell_id=cid or "c-%s" % fi)


def _track(tid, pairs, **kw):
    """pairs: [(frame_index, cell), ...] -> Track con TrackPoint reali."""
    t = models.Track(tid, pairs[0][1].timestamp_ms)
    for fi, c in pairs:
        t.points.append(models.TrackPoint(tid, fi, c))
    t.events = list(kw.get("events") or [models.EVENT_BIRTH])
    t.status = kw.get("status", models.STATUS_ACTIVE)
    t.motion = dict(kw.get("motion") or {
        "velocity_kmh": 50.0, "motion_quality": "reliable",
        "duration_min": 5.0, "organization_score": 70.0,
        "classification": "Organized Convective Cell",
    })
    return t


def _sobj(idx, lon, ts, area=800.0, dbz=55.0, fi=0, n_cells=2):
    cells = [make_cell(lon + 0.001 * j, LAT, ts, area_km2=area / n_cells,
                       max_dbz=dbz, mean_dbz=dbz - 3.0, p90_dbz=dbz - 1.0,
                       frame_index=fi, cell_id="so%d-c%d" % (idx, j))
             for j in range(n_cells)]
    o = models.StormObject(
        storm_object_id="so%d" % idx, timestamp_ms=ts,
        timestamp_iso=cells[0].timestamp_iso, frame_index=fi, cells=cells,
        centroid_lonlat=(lon, LAT), area_km2=float(area),
        equiv_radius_km=math.sqrt(area / math.pi),
        bbox_lonlat=(lon, LAT, lon + 0.01, LAT + 0.01),
        convex_hull_lonlat=[], max_dbz=dbz, mean_dbz=dbz - 3.0,
        p90_dbz=dbz - 1.0, cell_density=n_cells)
    o.tracking_ambiguity = "low"
    o.ambiguity_reason = {"merge_split": False, "competing": 1}
    return o


# ---------------------------------------------------------------------------
# 1) costo improved + gate esplicito
# ---------------------------------------------------------------------------
def test_default_cost_is_improved_with_prediction_and_gate_110():
    cfg = dict(CONFIG["tracking"])
    assert cfg["cost_formula"] == "improved"
    assert cfg["max_storm_speed_kmh"] == 110.0
    assert cfg["w_prediction"] > 0
    t = trk.Tracker(cfg)
    assert t._improved is True
    # Il termine di predizione entra davvero nel costo: con soli pesi
    # predizione, la cella sulla posizione prevista costa meno di quella
    # sull'ultima posizione osservata.
    feats = {"last_lonlat": (12.0, LAT), "area_avg_km2": 120.0,
             "dbz_avg": 42.0, "predicted_lonlat": (12.0 + _deg(10.0), LAT)}
    w = dict(cfg)
    w.update({"w_distance": 0.0, "w_prediction": 1.0, "w_area": 0.0,
              "w_intensity": 0.0, "w_overlap": 0.0})
    on_pred = _cell(12.0 + _deg(10.0), T0 + STEP, cid="pred")
    at_last = _cell(12.0, T0 + STEP, cid="last")
    assert trk.match_cost_improved(feats, on_pred, w) == 0.0
    assert trk.match_cost_improved(feats, at_last, w) > 0.0
    # gate step esplicito (non None) con la config di produzione
    sg, pg = t._gate_limits(
        {"last_ts_ms": T0, "last_lonlat": (12.0, LAT)}, 
        _cell(12.0, T0 + STEP), cfg)
    assert sg == 110.0 * (STEP / 3600000.0)
    assert pg == sg


# ---------------------------------------------------------------------------
# 2) storm object: overlap-kept con guardia d'area + re-ID
# ---------------------------------------------------------------------------
def test_storm_overlap_kept_guard_and_motion_null():
    s = stm.StormObjectTracker(CONFIG["storm"],
                               coasting_cfg=dict(CONFIG["coasting"]))
    valid = {"valid": True, "coverage_ok": True}
    s.update([_sobj(0, 12.0, T0, area=800.0, fi=0)], 0, frame_ts_ms=T0,
             frame_context=valid)
    # +12 km in 5 min = 144 km/h, area 2x (entro 0,5-2x), IoU >= 0,2
    s.update([_sobj(1, 12.0 + _deg(12.0), T0 + STEP, area=1600.0, fi=1)], 1,
             frame_ts_ms=T0 + STEP, frame_context=valid)
    assert len(s.tracks) == 1
    assert s.kept_by_overlap == 1
    s.complete_cycles()
    tracks = s.finalize()
    assert tracks[0].motion["velocity_kmh"] is None
    assert tracks[0].motion["motion_null_reason"] == \
        trk.MOTION_NULL_CENTROID_JUMP_OVERLAPPED
    assert tracks[0].motion["motion_quality"] == "unreliable"
    assert tracks[0].points[-1].centroid_jump is True
    assert tracks[0].to_dict()["points"][-1]["centroid_jump"] is True


def test_storm_overlap_refused_for_incompatible_area():
    s = stm.StormObjectTracker(CONFIG["storm"],
                               coasting_cfg=dict(CONFIG["coasting"]))
    valid = {"valid": True, "coverage_ok": True}
    s.update([_sobj(0, 12.0, T0, area=400.0, fi=0)], 0, frame_ts_ms=T0,
             frame_context=valid)
    # area 3x -> fuori guardia: il salto >110 km/h apre una NUOVA track
    s.update([_sobj(1, 12.0 + _deg(12.0), T0 + STEP, area=1200.0, fi=1)], 1,
             frame_ts_ms=T0 + STEP, frame_context=valid)
    assert len(s.tracks) == 2
    assert s.kept_by_overlap == 0
    assert s.continuity_rejections == 1


def test_storm_reid_in_run_stitches_dead_parent_with_newborn():
    s = stm.StormObjectTracker(CONFIG["storm"],
                               coasting_cfg=dict(CONFIG["coasting"]))
    valid = {"valid": True, "coverage_ok": True}
    s.update([_sobj(0, 12.0, T0, area=800.0, fi=0)], 0, frame_ts_ms=T0,
             frame_context=valid)
    s.update([], 1, frame_ts_ms=T0 + STEP, frame_context=valid)
    parent = s.tracks[0]
    assert parent.status == models.STATUS_DEAD
    assert parent.death_kind == models.DEATH_KIND_DISSIPATED
    # nuovo oggetto a 3,9 km / 10 min (23 km/h): stessa cella -> re-ID
    s.update([_sobj(2, 12.0 + _deg(3.9), T0 + 2 * STEP, area=850.0, fi=2)], 2,
             frame_ts_ms=T0 + 2 * STEP, frame_context=valid)
    assert len(s.tracks) == 1
    tr = s.tracks[0]
    assert tr.track_id == 1
    assert tr.status == models.STATUS_ACTIVE
    assert tr.lineage == "continuation"
    assert trk.EVENT_REID_CONTINUATION in tr.events
    assert s.reids_stitched == 1
    assert tr.points[-1].storm_object_id == "so2"
    assert tr.points[-1]._obj.track_id == 1
    assert tr.death_kind is None


# ---------------------------------------------------------------------------
# 3) stata osservato/stimato e D5 (active/on_latest solo con osservazione)
# ---------------------------------------------------------------------------
def test_coasted_point_is_never_observed_and_never_active_on_latest():
    c0 = _cell(12.0, T0, fi=0, cid="c0")
    c1 = _cell(12.05, T0 + STEP, fi=1, cid="c1")
    t = _track(1, [(0, c0), (1, c1)])
    coast = models.TrackPoint(1, 2, _cell(12.0, T0 + 2 * STEP, fi=2, cid="x"))
    coast.cell_id = None
    coast.position_source = "coasted"
    coast.observed = False
    coast.lonlat = (12.10, LAT)
    t.points.append(coast)
    d = t.to_dict()
    assert d["n_frames"] == 3 and d["n_observed"] == 2 and d["n_coasted"] == 1
    assert d["last_point_coasted"] is True
    assert d["last_point_observed"] is False
    assert d["last_observed_time"] == c1.timestamp_iso
    assert d["points"][-1]["observed"] is False
    assert d["points"][-1]["position_source"] == "coasted"
    # struttura: la traccia non e' active/on_latest e non pubblica la stima
    b = models.EngineBundle("ok", "2026-04-30T10:03:00Z", output.SOURCE_LABEL)
    b.cells_by_frame = [[c0], [c1], []]
    rec = cs._candidate_dict(
        b, t, "cell", CONFIG["convective_structure"], 70, "strong", True,
        {"intensity_core_dbz": True, "min_frames": True,
         "organization_organized": True}, {})
    assert rec["on_latest_frame"] is False
    assert rec["status"] != "active"
    assert rec["status"] == "coasting"
    assert rec["last_seen"] == c1.timestamp_iso
    assert rec["last_observed"] == c1.timestamp_iso
    assert rec["last_estimated"] is not None
    assert rec["observed_points"] == 2 and rec["coasted_points"] == 1
    assert rec["position"] == [round(c1.centroid_lonlat[0], 5),
                               round(c1.centroid_lonlat[1], 5)]
    assert rec["area_km2"] == round(c1.area_km2, 2)
    # forecast: _on_latest_frame usa l'ultima OSSERVAZIONE, non la stima
    cand = {"track": t, "track_type": "cell"}
    assert forecast._on_latest_frame(cand, t, b) is False


# ---------------------------------------------------------------------------
# 4) min_hits_publish configurabile + track_id coerenti nei GeoJSON
# ---------------------------------------------------------------------------
def _bundle_with_singletons():
    c1 = _cell(12.0, T0, fi=0, cid="c1")
    c3 = _cell(12.05, T0 + STEP, fi=1, cid="c3")
    cs1 = _cell(12.5, T0 + STEP, fi=1, cid="cs1")
    t1 = _track(1, [(0, c1), (1, c3)])
    t1.events = [models.EVENT_BIRTH]
    t2 = _track(2, [(1, cs1)], status=models.STATUS_DEAD,
                events=[models.EVENT_BIRTH, models.EVENT_DEATH])
    t2.death_kind = models.DEATH_KIND_DISSIPATED
    so = _sobj(7, 12.2, T0 + STEP, fi=1)
    so.track_id = 3
    st = models.StormTrack(3, T0 + STEP)
    st.points.append(models.StormTrackPoint(3, 1, so))
    st.status = models.STATUS_DEAD
    st.death_kind = models.DEATH_KIND_DISSIPATED
    b = models.EngineBundle("ok", "2026-04-30T10:03:00Z", output.SOURCE_LABEL)
    b.radar_timestamp_iso = "2026-04-30T10:00:00Z"
    b.radar_timestamp_ms = T0 + STEP
    b.cells_by_frame = [[c1], [c3, cs1]]
    b.tracks = [t1, t2]
    b.storm_objects_by_frame = [[], [so]]
    b.storm_tracks = [st]
    return b


def test_min_hits_publish_2_declares_singletons_and_nulls_dangling_ids():
    b = _bundle_with_singletons()
    b.publish_min_hits = {"cell": 2, "storm_object": 2}
    b.tracking_metrics = trk.build_tracking_metrics(
        b.tracks, b.storm_tracks, cell_min_hits=2, storm_min_hits=2)
    tracks = output.build_tracks(b)["tracks"]
    assert [t["track_id"] for t in tracks] == [1]
    assert output.build_storm_tracks(b)["tracks"] == []

    sg = output.build_storms_geojson(b)
    pts = {f["properties"]["cell_id"]: f["properties"]
           for f in sg["features"] if f["geometry"]["type"] == "Point"}
    assert pts["c3"]["track_id"] == 1
    assert pts["c3"]["track_id_null_reason"] is None
    # cella nata sull'ultimo frame (track singleton non pubblicata):
    # nessun id inesistente, motivo dichiarato.
    assert pts["cs1"]["track_id"] is None
    assert pts["cs1"]["track_id_null_reason"] == "singleton_below_min_hits"
    lines = [f for f in sg["features"] if f["geometry"]["type"] == "LineString"]
    assert [f["properties"]["track_id"] for f in lines] == [1]

    og = output.build_storm_objects_geojson(b)
    opt = [f for f in og["features"] if f["geometry"]["type"] == "Point"]
    assert len(opt) == 1
    assert opt[0]["properties"]["track_id"] is None
    assert opt[0]["properties"]["track_id_null_reason"] == \
        "singleton_below_min_hits"
    assert not [f for f in og["features"]
                if f["geometry"]["type"] == "LineString"]

    latest = output.build_latest(b)
    assert latest["tracks_count"] == 1
    assert latest["storm_tracks_count"] == 0
    tp = latest["tracking_publish"]
    assert tp["cell"]["min_hits_publish"] == 2
    assert tp["cell"]["singletons_total"] == 1
    assert tp["cell"]["singletons_excluded"] == 1
    assert tp["cell"]["singletons_published"] == 0
    assert tp["cell"]["active_observed_on_latest"] == 1
    assert tp["storm_object"]["singletons_excluded"] == 1
    assert latest["tracking_metrics"]["cell"]["n_tracks"] == 1
    assert latest["tracking_metrics"]["storm_object"]["n_tracks"] == 0


def test_min_hits_publish_1_publishes_singletons_with_flag():
    b = _bundle_with_singletons()
    b.publish_min_hits = {"cell": 1, "storm_object": 1}
    b.tracking_metrics = trk.build_tracking_metrics(
        b.tracks, b.storm_tracks, cell_min_hits=1, storm_min_hits=1)
    tracks = output.build_tracks(b)["tracks"]
    assert [t["track_id"] for t in tracks] == [1, 2]
    single = next(t for t in tracks if t["track_id"] == 2)
    assert single["singleton"] is True and single["n_frames"] == 1
    assert single["n_observed"] == 1
    assert output.build_storm_tracks(b)["tracks"][0]["singleton"] is True
    sg = output.build_storms_geojson(b)
    pts = {f["properties"]["cell_id"]: f["properties"]
           for f in sg["features"] if f["geometry"]["type"] == "Point"}
    assert pts["cs1"]["track_id"] == 2
    og = output.build_storm_objects_geojson(b)
    opt = [f for f in og["features"] if f["geometry"]["type"] == "Point"]
    assert opt[0]["properties"]["track_id"] == 3
    assert len([f for f in og["features"]
                if f["geometry"]["type"] == "LineString"]) == 1
    latest = output.build_latest(b)
    assert latest["tracks_count"] == 2
    assert latest["storm_tracks_count"] == 1
    tp = latest["tracking_publish"]
    assert tp["cell"]["singletons_published"] == 1
    assert tp["cell"]["singletons_excluded"] == 0
    assert tp["storm_object"]["singletons_published"] == 1
    assert latest["tracking_metrics"]["cell"]["n_tracks"] == 2


def test_tracking_metrics_min_hits_parameter_counts_singletons():
    b = _bundle_with_singletons()
    m2 = trk.tracking_metrics(b.tracks, "cell", min_hits=2)
    m1 = trk.tracking_metrics(b.tracks, "cell", min_hits=1)
    assert m2["n_tracks"] == 1
    assert m1["n_tracks"] == 2


# ---------------------------------------------------------------------------
# 5) stato active: solo osservato all'ultimo frame, Punto stimato escluso
# ---------------------------------------------------------------------------
def test_latest_tracking_publish_active_observed_excludes_last_coasted():
    c0 = _cell(12.0, T0, fi=0, cid="c0")
    c1 = _cell(12.05, T0 + STEP, fi=1, cid="c1")
    t = _track(1, [(0, c0), (1, c1)])
    coast = models.TrackPoint(1, 2, _cell(12.0, T0 + 2 * STEP, fi=2, cid="x"))
    coast.cell_id = None
    coast.position_source = "coasted"
    coast.observed = False
    t.points.append(coast)
    # track ancora ACTIVE nel modello ma non osservata sull'ultimo frame
    b = models.EngineBundle("ok", "2026-04-30T10:03:00Z", output.SOURCE_LABEL)
    b.cells_by_frame = [[c0], [c1], []]
    b.tracks = [t]
    tp = output._tracking_publish_summary(b)["cell"]
    assert tp["active_published"] == 1
    assert tp["active_observed_on_latest"] == 0
    assert tp["tracks_last_point_coasted"] == 1
    assert tp["tracks_with_coasted_points"] == 1
