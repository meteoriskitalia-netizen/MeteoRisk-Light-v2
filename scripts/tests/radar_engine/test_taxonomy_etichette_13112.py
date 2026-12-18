#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Release 1.3.1.12 (BUILD 250) — PEZZO 4: tassonomia attiva e etichette.

Test dedicati (dati sintetici dichiarati; nessun dato radar reale):
  A. taxonomy.py attivo di default; ogni struttura riceve `taxonomy` e
     `system_type` (7/7 su un set sintetico di 7 strutture, conteggi chiusi);
  B. regole system_type: MCS, linea, areale, multicella, cella isolata,
     convezione incorporata, scudo stratiforme; MultiPolygon supportato;
  C. isteresi: raw None azzera la classe (niente SINGLE_CELL su raw None);
  D. MCS non soppresso con 2 frame consecutivi (mcs_hysteresis_frames=2);
  E. track morto / ultimo punto coasted: non active/on_latest, niente
     forecast, last_seen = ultima osservazione, last_estimated separato;
  F. outline: indice timeline da frame_slots_iso, raster da
     raster_by_frame_index, motivo dichiarato se il raster manca;
  G. summary advanced/taxonomy ricalcolato sui soli record pubblicati.
"""
from __future__ import annotations

import copy
import types

from radar_engine import advanced as adv
from radar_engine import config as cfg_mod
from radar_engine import convective_structure as cs
from radar_engine import forecast
from radar_engine import footprint as fp
from radar_engine import models
from radar_engine import output
from radar_engine import taxonomy as tax

from radar_engine import detect as detect_mod
from radar_engine import preprocess
from conftest import (add_blob, blank_grid, make_cell, make_track,
                      write_synthetic_tif)

T0 = 1_777_027_200_000
STEP_MS = 300_000
CFG = cfg_mod.CONFIG["convective_structure"]


def _ring(w, e, s, n):
    return {"type": "Polygon", "coordinates": [[
        [w, s], [e, s], [e, n], [w, n], [w, s]]]}


def _poly(w, e, s, n):
    return [[[w, s], [e, s], [e, n], [w, n], [w, s]]]


def _rec(**over):
    rec = {
        "structure_id": "CS-TEST",
        "system_key": "storm_object:1",
        "track_id": 1,
        "track_type": "storm_object",
        "status": "active",
        "on_latest_frame": True,
        "n_points": 4,
        "observed_points": 4,
        "cell_count": 1,
        "area_km2": 100.0,
        "intensity": {"max_dbz": 48.0, "mean_dbz": 36.0, "delta_dbz": 1.0},
        "motion": {"duration_min": 20.0, "area_growth_pct": 5.0,
                   "direction_toward_deg": 90.0},
        "morphology_organization": {"values": {"echo_top_m": None}},
        "outline": _ring(11.95, 12.05, 41.95, 42.05),
        "outline_core_count": 1,
        "soi": 70,
    }
    rec.update(over)
    return rec


def _line_rec(**over):
    # ~124 km di lunghezza, ~5.5 km di larghezza -> elongazione ~22
    ring = _ring(12.0, 13.5, 42.0, 42.05)
    return _rec(outline=ring, cell_count=4, area_km2=600.0,
                motion={"duration_min": 20.0, "area_growth_pct": 5.0,
                        "direction_toward_deg": 90.0}, **over)


def _bundle_with_tracks(records, tracks=None, storm_tracks=None):
    b = models.EngineBundle("ok", "2026-12-17T18:00:00Z", "test")
    b.convective_structures = list(records)
    b.tracks = list(tracks or [])
    b.storm_tracks = list(storm_tracks or [])
    b.storm_objects_by_frame = []
    return b


def _track_from_cells(track_id, n, obs=2, dbz=50.0, mean=30.0, area=300.0,
                      cells=1, typ="storm_object"):
    cells_list = []
    points = []
    for i in range(n):
        c = make_cell(12.0 + 0.01 * i, 41.0, T0 + i * STEP_MS,
                      area_km2=area, max_dbz=dbz, mean_dbz=mean,
                      frame_index=i, cell_id="c-%s-%s" % (track_id, i))
        cells_list.append(c)
        p = (models.StormTrackPoint(track_id, i, types.SimpleNamespace(
                timestamp_ms=c.timestamp_ms, timestamp_iso=c.timestamp_iso,
                storm_object_id="SO-%03d" % track_id, cell_count=cells,
                centroid_lonlat=c.centroid_lonlat, area_km2=c.area_km2,
                max_dbz=c.max_dbz, mean_dbz=c.mean_dbz,
                tracking_ambiguity="low", solidity=0.9, compactness=3.0))
             if typ == "storm_object"
             else models.TrackPoint(track_id, i, c))
        if i >= obs:
            p.observed = False
            p.position_source = "coasted"
        points.append(p)
    trk = models.Track(track_id, T0)
    trk.points = points
    trk.motion = {
        "organization_score": 90, "classification": "Organized",
        "velocity_kmh": 45.0, "motion_quality": "reliable",
        "motion_null_reason": None, "motion_source": "weighted_fit",
        "direction_toward_deg": 90.0, "distance_km": 5.0,
        "duration_min": 5.0 * (n - 1), "area_growth_pct": 10.0,
        "intensity_delta_dbz": 0.0, "_avg_solidity": 0.9,
        "_avg_compactness": 3.0,
    }
    return trk, cells_list


# ---------------------------------------------------------------------------
# A. tassonomia attiva: 7/7 strutture etichettate
# ---------------------------------------------------------------------------
def test_taxonomy_enabled_by_default_and_seven_of_seven_labelled():
    assert cfg_mod.CONFIG["taxonomy"]["enabled"] is True
    recs = [
        _rec(structure_id="S1", track_type="storm_object", cell_count=8,
             area_km2=7272.0, outline=_ring(8.0, 9.0, 44.0, 45.0),
             motion={"duration_min": 65.0, "area_growth_pct": 5.0,
                     "direction_toward_deg": 20.0},
             morphology_organization={"values": {"echo_top_m": 10000.0}}),
        _rec(structure_id="S2", track_type="storm_object", cell_count=2,
             area_km2=6740.0, outline=_ring(8.0, 9.0, 44.0, 45.0),
             motion={"duration_min": 95.0, "area_growth_pct": -10.0,
                     "direction_toward_deg": 30.0}),
        _rec(structure_id="S3", track_type="storm_object", cell_count=5,
             area_km2=339.0, outline=_ring(10.0, 10.2, 44.0, 44.2),
             motion={"duration_min": 60.0, "area_growth_pct": 30.0,
                     "direction_toward_deg": 70.0}),
        _rec(structure_id="S4", track_type="cell", cell_count=1,
             outline_core_count=3, area_km2=7586.0,
             outline=_ring(8.0, 9.0, 44.0, 45.0),
             motion={"duration_min": 75.0, "area_growth_pct": 20.0,
                     "direction_toward_deg": 30.0}),
        _rec(structure_id="S5", track_type="storm_object", cell_count=2,
             area_km2=6139.0, outline=_ring(8.0, 9.0, 44.0, 45.0)),
        _rec(structure_id="S6", track_type="storm_object", cell_count=1,
             area_km2=59.0, outline=_ring(12.0, 12.05, 42.0, 42.05)),
        _rec(structure_id="S7", track_type="storm_object", cell_count=1,
             area_km2=50.0, outline=_ring(12.0, 12.05, 42.0, 42.05)),
    ]
    # track sintetiche con 3 osservazioni ciascuna (evidenza multi-frame)
    tracks = []
    storm_tracks = []
    for i, rec in enumerate(recs, start=1):
        typ = rec["track_type"]
        trk, cells = _track_from_cells(i, 3, obs=3, dbz=50.0, mean=30.0,
                                       area=rec["area_km2"],
                                       cells=rec["cell_count"], typ=typ)
        for p in trk.points:
            p.area_km2 = rec["area_km2"]
            p.max_dbz = 50.0
            p.mean_dbz = 30.0
        if typ == "storm_object":
            storm_tracks.append(trk)
        else:
            tracks.append(trk)
    bundle = _bundle_with_tracks(recs, tracks=tracks,
                                 storm_tracks=storm_tracks)
    out = tax.attach(bundle, cfg_mod.CONFIG)
    assert out is not None
    assert len(recs) == 7
    labels = [r["system_type"]["value"] for r in recs]
    assert all(v in tax.SYSTEM_TYPES and v != "unknown" for v in labels), labels
    for r in recs:
        st = r["system_type"]
        assert st["schema"] == "meteorisk.system_type/1"
        assert st["confirmed"] is False
        assert st["nwp_influence"] == "none"
        assert st["confidence"] in ("low", "medium")
        assert st["basis"]
        assert st["evidence"]
        assert r["taxonomy"]["schema"] == tax.SCHEMA
        assert r["taxonomy"]["confirmed"] is False
    counts = bundle.taxonomy_summary["system_type_counts"]
    assert sum(counts.values()) == 7
    assert counts["unknown"] == 0
    assert recs[0]["system_type"]["value"] == "mcs_candidate"


def test_system_type_rule_variants_and_multipolygon():
    # MCS: solo storm object con i 4 gate (area, celle, durata, echo top)
    mcs = tax.derive_system_type(_rec(
        cell_count=6, area_km2=7000.0,
        motion={"duration_min": 95.0, "area_growth_pct": 0.0},
        morphology_organization={"values": {"echo_top_m": 10000.0}}))
    assert mcs["value"] == "mcs_candidate"
    # stesso record come cell layer (cell_count=1, no core_count): NON MCS
    mcs_cell = tax.derive_system_type(_rec(
        track_type="cell", cell_count=1, outline_core_count=1,
        area_km2=7000.0,
        motion={"duration_min": 95.0, "area_growth_pct": 0.0},
        morphology_organization={"values": {"echo_top_m": 10000.0}}))
    assert mcs_cell["value"] != "mcs_candidate"
    # Linea: lunghezza >=75 km, ratio >=3, >=3 celle, >=3 frame
    line = tax.derive_system_type(_line_rec())
    assert line["value"] == "linear_system_candidate"
    # Areale non lineare: area >=1000, ratio <3, >=3 frame
    areal = tax.derive_system_type(_rec(
        cell_count=2, area_km2=2000.0, outline=_ring(9.0, 9.4, 44.0, 44.4)))
    assert areal["value"] == "areal_nonlinear_system"
    # Multicella: >=2 celle, area >=150, non areale
    cluster = tax.derive_system_type(_rec(
        cell_count=2, area_km2=300.0, outline=_ring(9.0, 9.1, 44.0, 44.1)))
    assert cluster["value"] == "multicell_cluster"
    # Cella isolata
    iso = tax.derive_system_type(_rec(
        cell_count=1, area_km2=80.0, outline=_ring(9.0, 9.05, 44.0, 44.05)))
    assert iso["value"] == "isolated_cell"
    # Convezione incorporata: area >500 (non isolated), mean<35, max>=35
    emb = tax.derive_system_type(_rec(
        cell_count=1, area_km2=800.0, outline=_ring(9.0, 9.1, 44.0, 44.1),
        intensity={"max_dbz": 45.0, "mean_dbz": 28.0, "delta_dbz": 0.0}))
    assert emb["value"] == "embedded_convection"
    # Scudo stratiforme: 20<=max<35
    strat = tax.derive_system_type(_rec(
        cell_count=1, area_km2=200.0, outline=_ring(9.0, 9.1, 44.0, 44.1),
        intensity={"max_dbz": 28.0, "mean_dbz": 25.0, "delta_dbz": 0.0}))
    assert strat["value"] == "stratiform_shield"
    # Geometria MultiPolygon (outline reale 1.3.0.87): poligono piu' grande
    mp = {"type": "MultiPolygon", "coordinates": [
        _poly(9.0, 9.05, 44.0, 44.05),
        _poly(10.0, 11.2, 44.0, 44.08),
    ]}
    g = tax._geometry({"outline": mp})
    assert g and g["length_km"] > 75.0 and g["aspect_ratio"] >= 3.0


# ---------------------------------------------------------------------------
# C. isteresi: raw None azzera la classe
# ---------------------------------------------------------------------------
def test_hysteresis_none_clears_stable_class():
    seq = ["SINGLE_CELL"] * 13 + [None, None, None]
    smoothed = adv._smooth_class_sequence(seq, 3)
    assert smoothed[-1] is None
    assert smoothed[-3:] == [None, None, None]
    # nessuna conservazione: la sequenza non contiene l'ultima classe dopo None
    assert adv._smooth_class_sequence(
        ["SINGLE_CELL", None, "SINGLE_CELL"], 3) == [
        "SINGLE_CELL", None, "SINGLE_CELL"]


# ---------------------------------------------------------------------------
# D. MCS non soppresso
# ---------------------------------------------------------------------------
def test_mcs_not_suppressed_with_two_frames():
    seq = ["MULTICELL"] * 12 + ["MCS", "MCS"]
    assert adv._smooth_class_sequence(seq, 3, mcs_frames=2)[-1] == "MCS"
    # le altre classi restano a 3 frame consecutivi
    assert adv._smooth_class_sequence(
        ["SINGLE_CELL", "MULTICELL", "MULTICELL"], 3)[-1] == "SINGLE_CELL"
    assert cfg_mod.CONFIG["advanced"]["mcs_hysteresis_frames"] == 2
    # regola MCS morde sul record sintetico
    f = adv.classify_morphology(_rec(
        cell_count=6, area_km2=7272.0,
        motion={"duration_min": 65.0, "area_growth_pct": 0.0},
        morphology_organization={"values": {"echo_top_m": 10000.0}}))
    assert f["value"] == "MCS"


# ---------------------------------------------------------------------------
# E. track morto / ultimo punto coasted: niente active/on_latest
# ---------------------------------------------------------------------------
def _eval_bundle(status, obs_frames=3, coasted_tail=1):
    n = obs_frames + coasted_tail
    trk, cells = _track_from_cells(1, n, obs=obs_frames, dbz=54.0,
                                   mean=50.0, area=300.0, cells=1)
    trk.status = status
    b = models.EngineBundle("ok", "2026-12-17T18:00:00Z", "test")
    b.cells_by_frame = [[c] for c in cells]
    b.storm_objects_by_frame = [[] for _ in cells]
    b.tracks = []
    b.storm_tracks = [trk]
    cs.evaluate(b, CFG)
    assert len(b.convective_structures) == 1
    return b.convective_structures[0]


def test_dead_coasted_track_is_not_active_on_latest():
    rec = _eval_bundle(models.STATUS_DEAD)
    assert rec["on_latest_frame"] is False
    assert rec["status"] == "dead"
    assert rec["track_status_raw"] == models.STATUS_DEAD
    assert rec["forecast"] is None
    assert rec["forecast_null_reason"] == "not_on_latest_frame"
    assert rec["last_seen"] == rec["last_observed"]
    assert rec["last_observed"] == rec["last_seen"]
    assert rec["last_estimated"] is not None
    assert rec["last_estimated"]["timestamp"] != rec["last_observed"]
    assert rec["position"] == rec["last_observed_position"]


def test_active_raw_but_coasted_last_is_coasting_not_active():
    rec = _eval_bundle(models.STATUS_ACTIVE)
    assert rec["on_latest_frame"] is False
    assert rec["status"] == "coasting"
    assert rec["status"] != "active"
    assert rec["forecast"] is None
    assert rec["last_estimated"] is not None


# ---------------------------------------------------------------------------
# F. outline: timeline e raster_by_frame_index
# ---------------------------------------------------------------------------
def test_frame_index_uses_timeline_and_raster_map():
    slots = ["2026-12-17T16:%02d:00Z" % m for m in range(30, 60, 5)]
    slots = slots[:6]  # 6 slot fittizi
    r15 = types.SimpleNamespace(time_ms=1, time_iso=slots[4])
    r16 = types.SimpleNamespace(time_ms=2, time_iso=slots[5])
    cell = types.SimpleNamespace(cell_id="c", frame_index=1)
    b = types.SimpleNamespace(
        frame_slots_iso=slots,
        frames=[r15, r16],          # lista COMPATTA (solo ultimi 2 scaricati)
        raster_by_frame_index={4: r15, 5: r16},
        cells_by_frame=[[], [cell], [], [], [], []],
        storm_objects_by_frame=[],
        storm_tracks=[],
    )
    # indice TIMELINE anche per un frame vecchio non in bundle.frames
    assert fp._frame_index_by_iso(b, slots[1]) == 1
    assert fp._frame_index_by_iso(b, slots[5]) == 5
    rm = fp._rasters_by_frame(b)
    assert rm[4] is r15 and rm[5] is r16
    # _resolve_outline: il frame e' trovato ma il cell non risolve il raster:
    # motivo dichiarato, NON frame_not_found
    rec = {"last_observed": slots[1], "cell_id": "c", "position": [12.0, 41.0]}
    meta, ctx = forecast._resolve_outline(rec, b)
    assert meta["null_reason"] == "frame_raster_unavailable"
    assert meta["frame_iso"] == slots[1]
    assert ctx is None


def test_outline_resolves_on_old_timeline_index_with_raster_map(tmp_path):
    """Fix 1.3.1.12: frame vecchio (indice timeline 2) con raster nella mappa
    timeline->raster e bundle.frames compatto (solo ultimo frame scaricato)."""
    arr = blank_grid(rows=160, cols=160)
    add_blob(arr, 80, 80, 14, 45.0)
    path = write_synthetic_tif(str(tmp_path / "vmi.tif"), arr)
    rd = preprocess.read_raster(
        path, nodata_values=cfg_mod.CONFIG["preprocess"]["nodata_values"])
    rd.time_ms = T0 + 2 * STEP_MS
    rd.time_iso = "2026-12-17T16:40:00Z"
    cells = detect_mod.detect_cells(rd, cfg_mod.CONFIG["detect"])
    assert cells
    for c in cells:
        c.frame_index = 2
    slots = ["2026-12-17T16:30:00Z", "2026-12-17T16:35:00Z",
             "2026-12-17T16:40:00Z", "2026-12-17T16:45:00Z"]
    # bundle.frames compatto: 1 raster (indice lista 0), NON indice timeline 2
    b = types.SimpleNamespace(
        frames=[rd],
        frame_slots_iso=slots,
        raster_by_frame_index={2: rd},
        cells_by_frame=[[], [], cells, []],
        storm_objects_by_frame=[[], [], [], []],
        storm_tracks=[],
        tracks=[],
    )
    rec = {"last_observed": slots[2], "cell_id": cells[0].cell_id,
           "last_observed_position": list(cells[0].centroid_lonlat),
           "position": list(cells[0].centroid_lonlat)}
    meta, ctx = forecast._resolve_outline(rec, b)
    assert meta["null_reason"] is None, meta
    assert meta["geometry"] is not None
    assert meta["pixel_count"] > 0
    assert meta["frame_iso"] == slots[2]
    assert ctx is not None


# ---------------------------------------------------------------------------
# G. summary sui soli record pubblicati
# ---------------------------------------------------------------------------
def test_summary_recomputed_on_published_records_only():
    r1 = _rec(structure_id="S1", track_coherent=True)
    r1["morphology_class"] = {
        "value": "MULTICELL", "raw_value": "MULTICELL",
        "hysteresis": {"smoothed": ["MULTICELL", "MULTICELL"]},
        "null_reason": None,
    }
    r1["lifecycle_stage"] = {"value": "MATURE", "null_reason": None}
    r1["tracking_phase"] = {"value": "mature", "null_reason": None}
    r1["bwer_candidate"] = {"candidate": False}
    r1["overhang_candidate"] = {"candidate": False}
    r1["hail_nuclei_tracking"] = {"value": None, "null_reason": "x"}
    r2 = copy.deepcopy(r1)
    r2["structure_id"] = "S2"
    r2["track_coherent"] = False
    b = _bundle_with_tracks([r1, r2])
    b.advanced_summary = {
        "morphology_class_counts": {k: 0 for k in adv.MORPHOLOGY_CLASSES},
        "morphology_class_raw_counts": {k: 0 for k in adv.MORPHOLOGY_CLASSES},
        "lifecycle_stage_counts": {k: 0 for k in adv.LIFECYCLE_STAGES},
        "tracking_phase_counts": {k: 0 for k in adv.TRACKING_PHASES},
        "morphology_hysteresis_frames": 3, "mcs_hysteresis_frames": 2,
        "cappi_levels": 10, "rotation_evidence_available": False,
        "morphology_class_reachable": ["SINGLE_CELL", "MULTICELL",
                                       "SQUALL_LINE", "MCS"],
        "morphology_class_unreachable": {},
    }
    payload = output.build_convective_structures(b)
    assert len(payload["structures"]) == 1
    assert payload["summary"]["structures"] == 1
    assert payload["summary"]["advanced_morphology_class_counts"]["MULTICELL"] == 1
    assert payload["summary"]["advanced_morphology_class_counts"]["SINGLE_CELL"] == 0


# ---------------------------------------------------------------------------
# H. merge OPERA storico per i raster outline on-demand
# ---------------------------------------------------------------------------
def test_mosaic_apply_historical_enables_opera_without_freshness_gate(
        tmp_path, monkeypatch):
    import numpy as np
    from radar_engine import mosaic, source_opera

    arr = blank_grid(rows=60, cols=60)
    path = write_synthetic_tif(str(tmp_path / "vmi_m.tif"), arr)
    rd = preprocess.read_raster(
        path, nodata_values=cfg_mod.CONFIG["preprocess"]["nodata_values"])
    rd.time_ms = T0
    rd.time_iso = "2026-12-17T16:40:00Z"
    cfg = {"opera": {"enabled": True, "max_age_min": 20,
                     "seam_width_px": 2,
                     "bbox_wgs84": [6.0, 35.0, 20.0, 48.0],
                     "clamp_dbz": [-32.0, 95.0]}}

    class _OF:
        def __init__(self):
            self.data = np.full((60, 60), 25.0, dtype="float32")
            self.time_ms = T0
            self.meta = {}

    monkeypatch.setattr(source_opera, "resolve_slots",
                        lambda targets, **k: {T0: {"key": "K", "time_ms": T0,
                                                   "base": "b/"}})
    monkeypatch.setattr(source_opera, "read_frame", lambda *a, **k: _OF())
    monkeypatch.setattr(mosaic, "_reproject",
                        lambda frame, raster: frame.data)
    now = T0 + 6 * 3600 * 1000          # 6 h dopo: DPC e OPERA "vecchi"
    hist = mosaic.apply([rd], cfg, now_ms=now, measure_bytes=False,
                        historical=True)
    assert hist.status == "ok"
    assert hist.frames[0].stats["is_latest"] is False
    assert hist.frames[0].stats["pixels_opera"] > 0
    live = mosaic.apply([rd], cfg, now_ms=now, measure_bytes=False)
    # senza historical il gate di freschezza assoluta blocca OPERA
    assert live.frames[0].stats["pixels_opera"] == 0
    assert live.frames[0].stats["substitute_reason"] == "opera_stale"


# ---------------------------------------------------------------------------
# I. 1.3.1.17 — F2 coerenza cel138 e F3 system_type per track
# ---------------------------------------------------------------------------
def test_cel138_cell_count_effective_and_morphology_aligned():
    # Stessa forma del record cel138: cell_count registrato 1 (blob 20 dBZ),
    # outline_core_count 2 (nuclei >=35 dBZ), area 244 km2 -> system_type
    # multicell_cluster (celle>=2 & area>=150). Prima morphology_class usava
    # cell_count=1 -> SINGLE_CELL (contraddizione).
    rec = _rec(structure_id="CS-2026-12-17T21-cel138", track_type="cell",
               cell_count=1, outline_core_count=2, area_km2=244.0,
               outline=_ring(6.35, 6.65, 42.2, 42.42),
               motion={"duration_min": 60.0, "area_growth_pct": 5.0,
                       "direction_toward_deg": 20.0})
    st = tax.derive_system_type(rec)
    assert st["value"] == "multicell_cluster"
    assert st["evidence"]["cell_count_recorded"] == 1.0
    assert st["evidence"]["outline_core_count"] == 2.0
    assert st["evidence"]["cell_count_effective"] == 2.0
    mf = adv.classify_morphology(rec)
    assert mf["value"] == "MULTICELL", mf
    assert mf["values"]["cell_count_effective"] == 2.0
    assert mf["values"]["cell_count_recorded"] == 1.0
    # _align_cell_count: cell_count pubblicato = cell_count_effective
    rec2 = copy.deepcopy(rec)
    cs._align_cell_count(rec2)
    assert rec2["cell_count"] == 2
    assert rec2["cell_count_recorded"] == 1
    st2 = tax.derive_system_type(rec2)
    assert rec2["cell_count"] == st2["evidence"]["cell_count_effective"]
    assert st2["evidence"]["cell_count_recorded"] == 1.0
    assert st2["value"] == "multicell_cluster"
    assert adv.classify_morphology(rec2)["value"] == "MULTICELL"
    # storm_object: cell_count NON viene toccato dall'allineamento
    so = _rec(track_type="storm_object", cell_count=1, outline_core_count=3)
    cs._align_cell_count(so)
    assert so["cell_count"] == 1 and "cell_count_recorded" not in so


def _cell_track(track_id=1, n=4, area=300.0, dbz=48.0, mean=36.0,
                ecc=0.5, duration=25.0, observed=4):
    pts = []
    for i in range(n):
        p = {"track_id": track_id, "frame_index": i,
             "timestamp": "2026-12-18T00:%02d:00Z" % (5 * i),
             "timestamp_ms": 1000 + i, "cell_id": "c%d" % i,
             "lonlat": [12.0, 42.0], "area_km2": area,
             "max_dbz": dbz, "mean_dbz": mean, "eccentricity": ecc,
             "solidity": 0.9, "compactness": 1.2}
        if i >= observed:
            p["observed"] = False
            p["position_source"] = "coasted"
        pts.append(p)
    return {"track_id": track_id, "n_frames": n, "duration_min": duration,
            "points": pts, "status": "active"}


def _storm_track(track_id=1, n=4, area=2000.0, dbz=48.0, mean=36.0,
                 max_cc=4, mean_cc=2.0, duration=25.0):
    pts = [{"track_id": track_id, "frame_index": i, "cell_count": max_cc,
            "area_km2": area, "max_dbz": dbz, "mean_dbz": mean}
           for i in range(n)]
    return {"track_id": track_id, "type": "storm_object", "n_frames": n,
            "duration_min": duration, "max_cell_count": max_cc,
            "mean_cell_count": mean_cc, "points": pts, "status": "active"}


def test_track_system_type_cell_limits_and_join():
    st = tax.derive_track_system_type(_cell_track(), "cell")
    assert st["schema"] == "meteorisk.system_type/1"
    assert st["value"] in tax.SYSTEM_TYPES
    assert st["basis"] and st["confidence"] == "low"
    assert "SCELTA INGEGNERISTICA" in st["basis"]
    assert st["confirmed"] is False and st["nwp_influence"] == "none"
    ev = st["evidence"]
    assert ev["geometry_source"].startswith("track_eccentricity_proxy")
    assert ev["echo_top_m"] is None and ev["length_km"] is None
    assert ev["cell_count_recorded"] == 1.0
    assert ev["cell_count_effective"] == 1.0
    assert "echo_top assente" in st["basis"]
    assert ev["limits"] == tax.TRACK_SYSTEM_TYPE_LIMITS
    # 1 cella, area 300 <= 500, ratio (ecc 0.5 -> 1.15) < 2 -> cella isolata
    assert st["value"] == "isolated_cell"
    # join con la struttura (2 nuclei >=35 dBZ) -> cell_count_effective 2
    struct = {"structure_id": "CS-X", "track_id": 1, "track_type": "cell",
              "outline_core_count": 2}
    st2 = tax.derive_track_system_type(_cell_track(), "cell", structure=struct)
    assert st2["evidence"]["outline_core_count"] == 2.0
    assert st2["evidence"]["cell_count_effective"] == 2.0
    assert st2["evidence"]["joined_structure"] == "CS-X"
    assert st2["value"] == "multicell_cluster"
    # eccentricita' 0.95 -> aspect ~3.2 ma senza lunghezza/echo top:
    # linear_system_candidate NON viene inventata
    st3 = tax.derive_track_system_type(_cell_track(ecc=0.95), "cell")
    assert st3["evidence"]["aspect_ratio"] >= 3.0
    assert st3["value"] != "linear_system_candidate"
    # ultimo punto coasted ignorato: si usa l'ultimo observed
    st4 = tax.derive_track_system_type(
        _cell_track(n=5, observed=3, area=120.0, dbz=30.0, mean=28.0), "cell")
    assert st4["evidence"]["persistence_frames"] == 3
    assert st4["evidence"]["max_dbz"] == 30.0


def test_track_system_type_storm_and_unknown():
    st = tax.derive_track_system_type(_storm_track(), "storm_object")
    assert st["value"] == "areal_nonlinear_system"
    assert st["evidence"]["cell_count_effective"] == 4.0
    assert st["evidence"]["max_cell_count"] == 4.0
    assert st["evidence"]["echo_top_m"] is None
    assert st["confidence"] == "low"
    assert "storm track" in st["basis"] or "track-level" in st["basis"]
    st2 = tax.derive_track_system_type(_storm_track(area=300.0), "storm_object")
    assert st2["value"] == "multicell_cluster"
    st3 = tax.derive_track_system_type({"track_id": 9, "points": []}, "cell")
    assert st3["value"] == "unknown"
    assert st3["null_reason"] == "no_valid_radar_datum"
    assert st3["basis"]


def test_tracks_and_storm_tracks_publish_system_type_and_summary(tmp_path):
    trk, _ = _track_from_cells(1, 3, obs=3, dbz=50.0, mean=30.0,
                               area=300.0, cells=1, typ="cell")
    strk_c, _ = _track_from_cells(2, 3, obs=3, dbz=50.0, mean=30.0,
                                  area=2000.0, cells=4, typ="storm_object")
    strk = models.StormTrack(2, T0)
    strk.points = strk_c.points
    strk.motion = dict(strk_c.motion)
    strk.motion["max_cell_count"] = 4
    strk.motion["mean_cell_count"] = 4.0
    strk.status = strk_c.status
    strk.motion_confidence = "medium"
    strk.tracking_ambiguity = "low"
    rec = _rec(structure_id="CS-cel-test", track_id=1, track_type="cell",
               cell_count=1, outline_core_count=2, area_km2=300.0,
               outline=_ring(12.0, 12.1, 41.0, 41.1))
    b = _bundle_with_tracks([rec], tracks=[trk], storm_tracks=[strk])
    b.radar_timestamp_iso = "2026-12-17T18:00:00Z"
    b.radar_timestamp_ms = T0
    b.data_latency_minutes = 0.0
    b.warnings = []
    b.engine = {}
    b.source = "test"
    b.frames = []
    b.cells_by_frame = []
    p = output.build_tracks(b)
    assert len(p["tracks"]) == 1
    st = p["tracks"][0]["system_type"]
    assert st["schema"] == "meteorisk.system_type/1"
    assert st["value"] in tax.SYSTEM_TYPES
    assert st["basis"] and st["confidence"] == "low"
    assert st["evidence"]["outline_core_count"] == 2.0
    assert st["evidence"]["cell_count_effective"] == 2.0
    assert st["value"] == "multicell_cluster"
    ps = output.build_storm_tracks(b)
    assert len(ps["tracks"]) == 1
    sts = ps["tracks"][0]["system_type"]
    assert sts["value"] in tax.SYSTEM_TYPES
    assert sts["basis"]
    assert sts["evidence"]["cell_count_effective"] == 4.0
    latest = output.build_latest(b, None, previous=None)
    tst = latest["track_system_type"]
    assert tst["cell_tracks_total"] == 1
    assert tst["storm_object_tracks_total"] == 1
    assert sum(tst["cell_system_type_counts"].values()) == 1
    assert sum(tst["storm_object_system_type_counts"].values()) == 1
    assert tst["cell_system_type_counts"]["multicell_cluster"] == 1
    # validazione: contratto system_type su tracks.json / storm_tracks.json
    texts = {
        "latest.json": latest,
        "storms.geojson": output.build_storms_geojson(b),
        "tracks.json": p,
        "storm_objects.geojson": output.build_storm_objects_geojson(b),
        "storm_tracks.json": ps,
        "convective_structures.json": output.build_convective_structures(b, None),
    }
    import json as _json
    for name, payload in texts.items():
        (tmp_path / name).write_text(_json.dumps(payload), encoding="utf-8")
    assert output.validate_outputs(str(tmp_path)) == []
    # corruzione deliberata: valore fuori lessico in tracks.json
    bad = _json.loads(_json.dumps(p))
    bad["tracks"][0]["system_type"]["value"] = "bogus_type"
    (tmp_path / "tracks.json").write_text(_json.dumps(bad), encoding="utf-8")
    errs = output.validate_outputs(str(tmp_path))
    assert any("tracks.json system_type value out of lexicon" in e for e in errs), errs
    # ripristino e corruzione storm_tracks.json (confirmed true)
    (tmp_path / "tracks.json").write_text(_json.dumps(p), encoding="utf-8")
    bad2 = _json.loads(_json.dumps(ps))
    bad2["tracks"][0]["system_type"]["confirmed"] = True
    (tmp_path / "storm_tracks.json").write_text(_json.dumps(bad2), encoding="utf-8")
    errs2 = output.validate_outputs(str(tmp_path))
    assert any("storm_tracks.json system_type confirmed != False" in e for e in errs2), errs2
