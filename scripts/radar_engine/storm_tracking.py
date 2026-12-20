#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — storm_tracking.py (Fase 1.7, Parti B/C/D)

Layer di IDENTITÀ PRINCIPALE: lo StormObjectTracker lavora sugli storm object
aggregati (aggregation.aggregate_frame). Il CellTracker (tracking.py) resta il
layer LOCALE e NON viene sostituito (multi-layer).

Parte B — cost function normalizzata 0..1 per termine:
    cost = w_distance * min(1, d/distance_ref)
         + w_prediction * min(1, pred_error/prediction_ref)   (motion continuity)
         + w_iou * (1 - IoU_circle)
         + w_area * |ΔA|/max(A)
         + w_intensity * min(1, |ΔdBZmax|/intensity_ref)
         + w_cells * min(1, |Δcell_count|/cell_count_ref)
    PRIORITÀ: geometry overlap (w_iou) > centroid continuity (w_distance) >
    motion continuity (predizione, NON Kalman). Tutti i pesi configurabili.

Parte C — motion sullo storm object (velocità/direzione) con motion_confidence
    low/medium/high (track age, n osservazioni, continuità geometrica mean-IoU,
    coerenza velocità/CV + std circolare heading, ambiguità residua). Campo
    SEPARATO da organization_score e score_confidence (scoring rimane Fase 1).
    La motion object-level è la scala significativa nei cluster densi (dove la
    singola cella ha score_confidence=low o cell density alta).

Parte D — tracking_ambiguity (DIAGNOSTICA, qualità dell'identificazione):
    competing candidates + cell density locale + merge/split candidati +
    assignment cost separation. Mai usata come firma meteorologica.

GATE DI CONTINUITA' anche sugli storm object (2026-11-11). Prima esisteva
solo nel tracker delle CELLE: qui `max_storm_speed_kmh` era None, quindi un
ID-switch o un salto di centroide restava nella stessa track. MISURATO sul
run 2026-11-10T22:55:36Z: 20 storm track su 37 avevano almeno un segmento
oltre 110 km/h (41 segmenti, massimo 12.703 km/h) e 5 delle 7 strutture
pubblicate erano costruite su quei salti. Ora l'associazione e' RIFIUTATA
quando la velocita' implicita (distanza dall'ultima osservazione / dt)
supera 110 km/h (config `storm.tracking.max_storm_speed_kmh`, stesso valore
del gate delle celle): il salto apre una NUOVA track invece di essere
assorbito nella stessa identita'.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment

from . import models
from .tracking import (haversine_km, bearing_deg, dest_from, _circle_iou,
                       lineage_plan, apply_lineage, _speed_range_kmh,
                       COAST_POSITION_SOURCE, coast_frame_context,
                       coasting_counters, _coasted_point,
                       finalize_lifecycle_fields,
                       EVENT_REID_CONTINUATION,
                       MOTION_NULL_CENTROID_JUMP_OVERLAPPED,
                       COAST_NULL_VALID_FRAME, COAST_NULL_NO_TIMESTAMP,
                       frame_gap_status,
                       _REID_RADIUS_KM, _REID_WINDOW_MIN,
                       _REID_MAX_AREA_RATIO, _REID_MAX_DBZ_JUMP,
                       _LINEAGE_IOU,
                       _OVERLAP_KEPT_MIN_AREA_RATIO,
                       _OVERLAP_KEPT_MAX_AREA_RATIO)

_EPS = 1e-12

# Fase 1.9 — cinematica: FONTE UNICA in kinematics.py (estrazione 1.2.4.1).
# I simboli sono ri-esportati qui per retro-compatibilità dell'API storica
# (storm_tracking.segment_velocities_kmh, .assess_motion, .MOTION_STATUS_*, ...).
from .kinematics import (  # noqa: F401
    _AMB_CODE, _AMB_TEXT,
    MOTION_STATUS_VALID, MOTION_STATUS_REJECTED,
    MOTION_STATUS_AMBIGUOUS_GEOMETRY, MOTION_STATUS_NOT_ESTIMABLE,
    REASON_SPEED_GATE, REASON_INSUFFICIENT_OBS,
    segment_deltas, segment_velocities_kmh, robust_track_velocity,
    ambiguous_segments, assess_motion, apply_ambiguity_penalty,
    motion_confidence,
)


def storm_cost(prev, obj, cfg):
    """Cost normalizzata (0..1 per termine) per l'Hungarian su storm objects."""
    wd = float(cfg["w_distance"])
    wp = float(cfg.get("w_prediction", 0.0))
    wiou = float(cfg["w_iou"])
    wa = float(cfg["w_area"])
    wi = float(cfg["w_intensity"])
    wc = float(cfg.get("w_cells", 0.0))

    d = haversine_km(prev.lonlat, obj.centroid_lonlat)
    dist_ref = float(cfg.get("distance_ref_km", 100.0))
    nd = min(1.0, d / max(dist_ref, _EPS))

    pred_term = 0.0
    if wp > 0 and prev.predicted_lonlat is not None:
        ref_p = float(cfg.get("prediction_ref_km", 50.0))
        pe = haversine_km(prev.predicted_lonlat, obj.centroid_lonlat)
        pred_term = min(1.0, pe / max(ref_p, _EPS))

    iou = _circle_iou(prev.lonlat, prev.area_km2,
                      obj.centroid_lonlat, obj.area_km2)
    area_norm = abs(prev.area_km2 - obj.area_km2) / \
        max(prev.area_km2, obj.area_km2, _EPS)
    # default dalla config base (fonte unica), non un magic number
    from . import config as _config
    i_ref = float(cfg.get(
        "intensity_ref_dbz",
        _config.CONFIG["storm"]["tracking"]["intensity_ref_dbz"]))
    int_norm = min(1.0, abs(prev.max_dbz - obj.max_dbz) / max(i_ref, _EPS))
    c_ref = float(cfg.get("cell_count_ref", 10.0))
    cell_norm = min(1.0, abs(prev.cell_count - obj.cell_count) / max(c_ref, _EPS))

    return (wd * nd + wp * pred_term + wiou * (1.0 - iou)
            + wa * area_norm + wi * int_norm + wc * cell_norm)


# ---------------------------------------------------------------------------
# Parte D — tracking_ambiguity (metrica diagnostica)
# ---------------------------------------------------------------------------
def ambiguity_class(competing, density, cost_sep, merge_split, cfg_amb):
    """Classifica la qualità dell'identificazione per uno storm object.

    competing  : n track attive con costo finito per questo oggetto
    density    : n celle entro density_radius_km (cell_density aggregata)
    cost_sep    : separation ratio (second_best - best)/max(second_best, best)
                  in (0,1]; 1 = best chiaramente distinto.
    merge_split : True se l'oggetto è merge/split candidato (<=25 km, co-loc.)
    Ritorna (class, reason dict)."""
    score = 0
    reason = {"competing": int(competing), "cell_density": int(density),
              "cost_separation": round(cost_sep, 3), "merge_split":
              bool(merge_split)}
    if int(competing) >= int(cfg_amb.get("competing_high", 3)):
        score += 2
    elif int(competing) >= 2:
        score += 1
    dhi = int(cfg_amb.get("density_high", 10))
    dmed = int(cfg_amb.get("density_medium", 5))
    if density >= dhi:
        score += 2
    elif density >= dmed:
        score += 1
    if cost_sep < float(cfg_amb.get("cost_sep_high", 0.12)):
        score += 2
    elif cost_sep < float(cfg_amb.get("cost_sep_medium", 0.30)):
        score += 1
    if merge_split:
        score += 2
    klass = "high" if score >= 4 else ("medium" if score >= 2 else "low")
    reason["class"] = klass
    reason["score"] = score
    return klass, reason


class _SeedStormObject:
    """Vista minima di una track dell'archivio come storm object.

    `cell_count` manca negli slot scritti prima del 2026-11-11: il neutro 1
    non altera il matching (il seed usa solo centroide/area); la morfologia
    mancante usa 1.0 come nel layer cella.
    """

    def __init__(self, seed):
        import datetime as _dt
        self.storm_object_id = "history:{}".format(seed.get("uid"))
        self.timestamp_ms = int(seed["timestamp_ms"])
        iso = seed.get("timestamp_iso")
        if not iso:
            iso = _dt.datetime.fromtimestamp(
                self.timestamp_ms / 1000.0, _dt.timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.timestamp_iso = iso
        self.cell_count = int(seed["cell_count"]
                              if seed.get("cell_count") is not None else 1)
        self.centroid_lonlat = tuple(seed["lonlat"])
        self.area_km2 = float(seed["area_km2"])
        self.max_dbz = float(seed.get("max_dbz") or 0.0)
        self.mean_dbz = float(seed.get("mean_dbz") or 0.0)
        self.solidity = float(seed["solidity"]
                              if seed.get("solidity") is not None else 1.0)
        self.compactness = float(seed["compactness"]
                                 if seed.get("compactness") is not None else 1.0)
        self.tracking_ambiguity = None
        self.frame_index = -1


class StormObjectTracker:
    """Tracker indipendente su storm object (Hungarian per frame)."""

    def __init__(self, cfg_storm, cfg_scoring=None, diagnostics=None,
                 history_dir=None, seed_max_km=20.0, seed_max_age_min=30.0,
                 seed_max_speed_kmh=None, coasting_cfg=None):
        self.cfg = cfg_storm
        self.coasting_cfg = coasting_cfg
        self.coasting = coasting_counters()
        self.tracking_cfg = cfg_storm["tracking"]
        self.amb_cfg = cfg_storm["ambiguity"]
        self.motion_cfg = cfg_storm.get("motion", {})
        self.cfg_scoring = cfg_scoring
        self.tracks = []
        self._next_track_id = 1
        self.diag = []
        # 1.3.0.38: contatore per run delle ASSOCIAZIONI FINALI rifiutate dal
        # gate di continuita' (stessa semantica del layer cella: uno per legame
        # uno-a-uno post-Hungarian, NON per coppia (i,j) della matrice di costo).
        self.continuity_rejections = 0
        # 1.3.2.3 — stessi contatori del layer cella: associazioni tenute per
        # sovrapposizione dei dischi (con guardia area 0,5-2x) e re-ID cuciti
        # dentro il run. Prima lo storm tracker non aveva ne' overlap-kept ne'
        # re-ID (asimmetria misurata: 40 kept / 11 re-ID solo celle, 0 storm).
        self.kept_by_overlap = 0
        self.reids_stitched = 0
        self.reid_stitches = []
        self._diagnostics = bool(
            diagnostics if diagnostics is not None
            else self.tracking_cfg.get("diagnostics", False))
        # D2 (1.2.4.17): ultimo frame PROCESSATO (v. complete_cycles).
        self._last_frame_index = None
        # Seed dall'archivio rolling (2026-11-11): stessa semantica del layer
        # cella, track_type="storm_object". None = off (replay/libreria/test).
        self.history_dir = history_dir
        self.seed_max_km = float(seed_max_km)
        self.seed_max_age_min = float(seed_max_age_min)
        self.seed_max_speed_kmh = (float(seed_max_speed_kmh)
                                   if seed_max_speed_kmh is not None else None)
        self._seed_attempted = False

    # ------------------------------------------------------------------
    # matching helpers
    # ------------------------------------------------------------------
    def _features(self, track):
        # Come nel layer cella: il punto di archivio (frame_index=-1) non
        # partecipa alla predizione del matching, solo alla storia/moto.
        # Coasting: il gate 110 km/h e la predizione si misurano sempre
        # dall'ultima OSSERVAZIONE, mai dal punto stimato.
        pts = [p for p in track.points
               if getattr(p, "observed", True)
               and getattr(p, "frame_index", 0) >= 0]
        if not pts:
            pts = [p for p in track.points if getattr(p, "observed", True)] \
                or track.points
        # 1.3.2.3 — come nel layer cella: dopo una cucitura di re-ID la memoria
        # riparte dal punto cucito; un passo `centroid_jump` (overlap-kept) non
        # e' un'osservazione di moto e non entra nella predizione.
        reset = getattr(track, "reid_reset_frame", None)
        mem_src = pts
        if reset is not None:
            mem_src = [p for p in pts if p.frame_index >= int(reset)] or pts
        last = mem_src[-1]
        predicted = None
        motion_pts = [p for p in mem_src
                      if not getattr(p, "centroid_jump", False)]
        if len(motion_pts) >= 2:
            a, b = motion_pts[-2], motion_pts[-1]
            dt_h = (b.timestamp_ms - a.timestamp_ms) / 3600000.0
            if dt_h > 0:
                d = haversine_km(a.lonlat, b.lonlat)
                speed = d / dt_h
                if d > 1e-9:
                    predicted = {"speed_kmh": speed,
                                 "bearing": bearing_deg(a.lonlat, b.lonlat),
                                 "from_ts_ms": b.timestamp_ms,
                                 "from_lonlat": b.lonlat}
        return {
            "last_lonlat": last.lonlat,
            "last_ts_ms": last.timestamp_ms,
            "area": last.area_km2,
            "max_dbz": last.max_dbz,
            "cell_count": last.cell_count,
            "predicted": predicted,
        }

    def _target_prediction(self, feats, obj_ts_ms):
        pr = feats.get("predicted")
        if not pr:
            return None
        dt_h = (obj_ts_ms - pr["from_ts_ms"]) / 3600000.0
        if dt_h <= 0:
            return None
        return dest_from(pr["from_lonlat"], pr["bearing"],
                         pr["speed_kmh"] * dt_h)

    def _new_track(self, obj, frame_index, seed=None, after_reject=False):
        track = models.StormTrack(self._next_track_id, obj.timestamp_ms)
        self._next_track_id += 1
        if seed is not None:
            # Continuazione cross-run: punto REALE dell'archivio (run
            # precedente), frame_index=-1 per non contarlo nel ciclo corrente.
            prior = _SeedStormObject(seed)
            track.points.append(models.StormTrackPoint(track.track_id, -1, prior))
            track.birth_ms = int(prior.timestamp_ms)
            track.continued_from_history = True
            track.history_uid = seed.get("uid")
            track.history_slot = seed.get("slot")
            track.history_age_min = seed.get("age_min")
            track.lineage = "continuation"
            track.events.append("continued_from_history")
        pt = models.StormTrackPoint(track.track_id, frame_index, obj)
        track.points.append(pt)
        if seed is None:
            track.events.append(models.EVENT_BIRTH)
            if after_reject:
                track.birth_after_gate_reject = True
                track.events.append(models.EVENT_BIRTH_AFTER_GATE_REJECT)
        obj.track_id = track.track_id
        # ambiguità di nascita: solo cell density locale (nessun competitor)
        klass, reason = ambiguity_class(0, obj.cell_density, 1.0, False,
                                        self.amb_cfg)
        obj.tracking_ambiguity = klass
        obj.ambiguity_reason = reason
        pt.ambiguity = klass
        return track

    def _mark_death(self, track, kind):
        """Chiude una storm track registrando il motivo al momento della morte."""
        track.status = models.STATUS_DEAD
        track.death_ms = track.points[-1].timestamp_ms
        if models.EVENT_DEATH not in track.events:
            track.events.append(models.EVENT_DEATH)
        track.death_kind = kind
        track.death_null_reason = None

    def _merged_into(self, track):
        """True se la track e' stata assorbita da un figlio con lineage merge.

        Stessa semantica del layer cella: `child_ids` da solo non basta (anche
        uno split ne produce) e l'evento lineage_merge e' anche sul survivor.
        """
        ids = set(getattr(track, "child_ids", None) or [])
        if not ids:
            return False
        for other in self.tracks:
            if other is track:
                continue
            if getattr(other, "lineage", None) != "merge":
                continue
            if track.track_id in (getattr(other, "parent_ids", None) or []):
                return True
        return False

    def _death_kind_for(self, track, cells_present, gated_row, max_coast,
                        frame_context=None):
        """Stessa semantica del layer cella (v. Tracker._death_kind_for).

        1.3.2.3: con il contesto di frame `coasting_expired` NON e' il motivo di
        morte di default: frame valido senza associazione -> `dissipated`.
        Senza contesto (firma storica) resta la semantica Fase 1.
        """
        if self._merged_into(track):
            return models.DEATH_KIND_MERGED_INTO
        if frame_context is None:
            if max_coast > 0 and getattr(track, "_coast_frames", 0) >= max_coast:
                return models.DEATH_KIND_COASTING_EXPIRED
            if not cells_present:
                return models.DEATH_KIND_LOST
            if gated_row:
                return models.DEATH_KIND_LOST
            return models.DEATH_KIND_DISSIPATED
        if gated_row:
            return models.DEATH_KIND_LOST
        if cells_present:
            return models.DEATH_KIND_DISSIPATED
        is_gap, _reason, veto = frame_gap_status(frame_context)
        if is_gap and not veto:
            return models.DEATH_KIND_LOST
        return models.DEATH_KIND_DISSIPATED

    def _seed_matches(self, objs):
        """Accoppia gli storm object del primo frame alle track dell'archivio.

        Stessi vincoli del layer cella: 20 km, 30 min, gate 110 km/h,
        accoppiamento greedy uno-a-uno. Un archivio illeggibile -> nessun seed.
        """
        if self._seed_attempted or not self.history_dir or not objs:
            return {}
        self._seed_attempted = True
        from . import history as history_mod
        try:
            seeds = history_mod.load_track_seeds(
                self.history_dir, int(objs[0].timestamp_ms),
                track_type="storm_object", max_age_min=self.seed_max_age_min)
        except Exception:
            return {}
        if not seeds:
            return {}
        max_speed = self.seed_max_speed_kmh
        if max_speed is None:
            max_speed = float(_speed_range_kmh()[1])
        candidates = []
        for ci, obj in enumerate(objs):
            for si, seed in enumerate(seeds):
                dist = haversine_km(tuple(seed["lonlat"]), obj.centroid_lonlat)
                if dist > self.seed_max_km:
                    continue
                age_h = float(seed["age_min"]) / 60.0
                if age_h <= 0:
                    continue
                if dist / age_h > max_speed:
                    continue
                candidates.append((dist, ci, si))
        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        used_cells, used_seeds, out = set(), set(), {}
        for _dist, ci, si in candidates:
            if ci in used_cells or si in used_seeds:
                continue
            out[ci] = seeds[si]
            used_cells.add(ci)
            used_seeds.add(si)
        return out

    def _max_coast_frames(self):
        src = self.coasting_cfg or self.tracking_cfg or {}
        try:
            return max(0, int(src.get("max_coast_frames", 0) or 0))
        except (TypeError, ValueError):
            return 0

    def _note_coast_reason(self, track, reason):
        track.coasting_null_reason = reason
        counts = self.coasting["null_reasons"]
        counts[reason] = counts.get(reason, 0) + 1

    def _try_coast(self, track, frame_index, frame_ts_ms, frame_context,
                   max_coast, rows):
        """Aggiunge UN punto stimato solo su un buco di dato (v. Tracker)."""
        if max_coast <= 0 or getattr(track, "_coast_frames", 0) >= max_coast:
            return False
        if frame_ts_ms is None and self.coasting_cfg is None:
            # Retrocompatibilita': v. Tracker._try_coast (grace M1, no point).
            track._coast_frames = getattr(track, "_coast_frames", 0) + 1
            rows.append({"track_id": track.track_id,
                         "prev_storm_object_id": track.points[-1].storm_object_id,
                         "current_storm_object_id": None,
                         "status": "coasting"})
            return True
        allowed, reason = coast_frame_context(frame_context)
        if not allowed:
            if reason not in (None, COAST_NULL_VALID_FRAME):
                self._note_coast_reason(track, reason)
            return False
        if frame_ts_ms is None:
            self._note_coast_reason(track, COAST_NULL_NO_TIMESTAMP)
            return False
        pt, err = _coasted_point(track, frame_index, frame_ts_ms,
                                 models.StormTrackPoint, "storm_object_id")
        if pt is None:
            self._note_coast_reason(track, err)
            return False
        track.points.append(pt)
        track._coast_frames = getattr(track, "_coast_frames", 0) + 1
        track.coasted_points = getattr(track, "coasted_points", 0) + 1
        self.coasting["coasted_points"] += 1
        rows.append({"track_id": track.track_id,
                     "prev_storm_object_id": track.points[-2].storm_object_id,
                     "current_storm_object_id": None,
                     "status": "coasting",
                     "position_source": COAST_POSITION_SOURCE})
        return True

    def _note_coast_recovery(self, track):
        if (getattr(track, "coasted_points", 0) > 0
                and not getattr(track, "coasted_recovered", False)):
            track.coasted_recovered = True
            self.coasting["coasted_tracks_recovered"] += 1

    def _gate_limits(self, feats, obj):
        """Raggi massimi (km) del gate di continuita' (110 km/h di default).

        Nessun hardcode: il valore arriva da storm.tracking.max_storm_speed_kmh
        (stessa semantica del gate delle celle: d > speed * dt -> associazione
        rifiutata, nuova track)."""
        max_speed = self.tracking_cfg.get("max_storm_speed_kmh")
        if not max_speed:
            return None, None
        dt_h = (obj.timestamp_ms - feats["last_ts_ms"]) / 3600000.0
        if dt_h <= 0:
            return None, None            # dt nullo: gate non applicabile
        step_gate = float(max_speed) * dt_h
        pred_gate = self.tracking_cfg.get("prediction_gate_km")
        pred_gate = float(pred_gate) if pred_gate else step_gate
        return step_gate, pred_gate

    def _stitch_reids_in_run(self, born, rows=None):
        """Ricuce i re-ID dentro il run per gli storm object (1.3.2.3).

        Stessa regola del layer cella (`Tracker._stitch_reids_in_run`): una
        traccia MORTA da non piu' di `_REID_WINDOW_MIN` (15 min), entro
        `_REID_RADIUS_KM` (20 km), velocita' implicita <= 110 km/h (e gate
        configurato), area <=8x e |delta dBZ| <=15 viene ripresa dalla traccia
        NATA nel frame corrente; l'identita' che sopravvive e' il parent (ID
        piu' vecchio), con evento esplicito `EVENT_REID_CONTINUATION`. Nessuna
        fusione fra tracce vive e nessun doppio legame di lineage.
        """
        born = [c for c in (born or [])
                if c.status == models.STATUS_ACTIVE
                and len(c.points) == 1
                and not getattr(c, "continued_from_history", False)
                and not getattr(c, "parent_ids", None)
                and not getattr(c, "child_ids", None)]
        if not born:
            return {}
        max_speed = float(_speed_range_kmh()[1])
        gate = self.tracking_cfg.get("max_storm_speed_kmh")
        if gate:
            max_speed = min(max_speed, float(gate))
        candidates = []
        for parent in self.tracks:
            if parent.status != models.STATUS_DEAD or not parent.points:
                continue
            if getattr(parent, "child_ids", None):
                continue
            observed = [p for p in parent.points
                        if getattr(p, "observed", True)]
            if not observed:
                continue
            first_ts = observed[-1].timestamp_ms
            for child in born:
                pt = child.points[0]
                gap_min = (pt.timestamp_ms - first_ts) / 60000.0
                if gap_min <= 0 or gap_min > _REID_WINDOW_MIN:
                    continue
                dist = haversine_km(observed[-1].lonlat, pt.lonlat)
                if dist > _REID_RADIUS_KM:
                    continue
                if dist / (gap_min / 60.0) > max_speed:
                    continue
                prev = observed[-1]
                big = max(pt.area_km2, prev.area_km2)
                small = min(pt.area_km2, prev.area_km2)
                if big / max(small, _EPS) > _REID_MAX_AREA_RATIO:
                    continue
                if abs(pt.max_dbz - prev.max_dbz) > _REID_MAX_DBZ_JUMP:
                    continue
                candidates.append((dist, gap_min, parent, child))
        candidates.sort(key=lambda item: (item[0], item[1],
                                          item[2].track_id, item[3].track_id))
        used_parents, used_children, stitched = set(), set(), {}
        for dist, gap_min, parent, child in candidates:
            if parent.track_id in used_parents or \
                    child.track_id in used_children:
                continue
            if parent.status != models.STATUS_DEAD or not parent.points:
                continue
            pt = child.points[0]
            prev = parent.points[-1]
            prev_obj_id = prev.storm_object_id
            pt.track_id = parent.track_id
            if getattr(pt, "_obj", None) is not None:
                pt._obj.track_id = parent.track_id
            parent.points.append(pt)
            parent.events.append(EVENT_REID_CONTINUATION)
            parent.lineage = "continuation"
            parent.status = models.STATUS_ACTIVE
            parent.death_ms = None
            parent.death_kind = None
            parent.death_null_reason = None
            parent._coast_frames = 0
            parent.reid_reset_frame = pt.frame_index
            self._note_coast_recovery(parent)
            if child in self.tracks:
                self.tracks.remove(child)
            if parent in self.tracks:
                self.tracks.remove(parent)
            self.tracks.append(parent)
            used_parents.add(parent.track_id)
            used_children.add(child.track_id)
            stitched[child.track_id] = parent.track_id
            self.reids_stitched += 1
            self.reid_stitches.append({
                "parent_id": parent.track_id, "child_id": child.track_id,
                "gap_min": round(gap_min, 2),
                "distance_km": round(dist, 3),
                "speed_kmh": round(dist / (gap_min / 60.0), 1),
            })
            if rows is not None:
                rows.append({"track_id": parent.track_id,
                             "prev_storm_object_id": prev_obj_id,
                             "current_storm_object_id": pt.storm_object_id,
                             "status": "reid_continuation",
                             "distance_km": round(dist, 3),
                             "gap_min": round(gap_min, 2)})
        return stitched

    # ------------------------------------------------------------------
    def update(self, objs, frame_index, frame_ts_ms=None, frame_context=None):
        """Come `Tracker.update`: frame_ts_ms/frame_context opzionali (coasting)."""
        self._last_frame_index = int(frame_index)
        max_coast = self._max_coast_frames()
        active = [t for t in self.tracks if t.status == models.STATUS_ACTIVE]
        seed_map = self._seed_matches(objs) if not active else {}
        if not active or not objs:
            rows = []
            born = []
            for ci, obj in enumerate(objs):
                track = self._new_track(obj, frame_index, seed=seed_map.get(ci))
                self.tracks.append(track)
                born.append(track)
                rows.append({"track_id": track.track_id,
                             "prev_storm_object_id": None,
                             "current_storm_object_id": obj.storm_object_id,
                             "status": "new_track"})
            for t in active:
                if not objs and self._try_coast(
                        t, frame_index, frame_ts_ms, frame_context,
                        max_coast, rows):
                    continue
                self._mark_death(t, self._death_kind_for(
                    t, cells_present=False, gated_row=False,
                    max_coast=max_coast, frame_context=frame_context))
                rows.append({"track_id": t.track_id,
                             "prev_storm_object_id": t.points[-1].storm_object_id,
                             "current_storm_object_id": None,
                             "status": "terminated"})
            self._stitch_reids_in_run(born, rows)
            self._record(frame_index, rows)
            return

        feats_list = [self._features(t) for t in active]
        n_r, n_c = len(active), len(objs)
        max_cost = float(self.tracking_cfg["max_assignment_cost"])
        max_cont_kmh = float(_speed_range_kmh()[1])   # 110 km/h, fonte unica
        oc_min = float(self.tracking_cfg.get(
            "overlap_kept_min_area_ratio", _OVERLAP_KEPT_MIN_AREA_RATIO))
        oc_max = float(self.tracking_cfg.get(
            "overlap_kept_max_area_ratio", _OVERLAP_KEPT_MAX_AREA_RATIO))
        cost = np.full((n_r, n_c), np.inf, dtype=float)
        # 1.3.0.38: matrice SENZA gate (solo tetto di costo) + insieme delle
        # coppie rifiutate dal gate, per contare le associazioni FINALI perse.
        cost_ungated = np.full((n_r, n_c), np.inf, dtype=float)
        gated_pairs = set()
        overlap_kept_pairs = set()
        meta = {}
        for i, (t, feats) in enumerate(zip(active, feats_list)):
            for j, obj in enumerate(objs):
                sg, pg = self._gate_limits(feats, obj)
                d = haversine_km(feats["last_lonlat"], obj.centroid_lonlat)
                dt_h = (obj.timestamp_ms - feats["last_ts_ms"]) / 3600000.0
                # Gate fisico configurato (`max_storm_speed_kmh`): con la
                # produzione (110 km/h) e' lo stesso gate delle celle; un test
                # che lo mette None lo disabilita esplicitamente (contratto
                # storico di test_phase19: matching senza gate). Lo storm
                # tracker NON ha un gate hard-coded separato.
                speed_gate = sg is not None and d > sg
                iou = _circle_iou(feats["last_lonlat"], feats["area"],
                                  obj.centroid_lonlat, obj.area_km2)
                # 1.3.2.3 — overlap-kept come nel layer cella, con la stessa
                # guardia d'area (0,5-2x): il salto di centroide non diventa un
                # moto e l'ID resta solo se il corpo ha taglia compatibile.
                cur_area_ratio = obj.area_km2 / max(feats["area"], _EPS)
                area_compatible = (oc_min <= cur_area_ratio <= oc_max)
                overlap_kept = bool(speed_gate and iou >= float(_LINEAGE_IOU)
                                    and area_compatible)
                if speed_gate and not overlap_kept:
                    gated_pairs.add((i, j))
                pred_target = self._target_prediction(feats, obj.timestamp_ms)
                prev = _PtAdapter(
                    lonlat=feats["last_lonlat"],
                    area=feats["area"], max_dbz=feats["max_dbz"],
                    cell_count=feats["cell_count"],
                    predicted_lonlat=pred_target)
                c = storm_cost(prev, obj, self.tracking_cfg)
                if c <= max_cost:
                    cost_ungated[i, j] = c
                # Matrice gated: INF sui rigetti (tranne overlap-kept).
                if speed_gate and not overlap_kept:
                    continue
                if (not overlap_kept and pg is not None
                        and pred_target is not None
                        and haversine_km(pred_target, obj.centroid_lonlat) > pg):
                    continue
                cost[i, j] = c
                if overlap_kept:
                    overlap_kept_pairs.add((i, j))
                meta[(i, j)] = {
                    "distance_km": round(d, 3),
                    "iou": round(iou, 4),
                    "area_ratio": round(obj.area_km2 / max(feats["area"], _EPS), 3),
                    "intensity_difference": round(abs(feats["max_dbz"] - obj.max_dbz), 2),
                    "cell_count_diff": abs(feats["cell_count"] - obj.cell_count),
                    "prediction_error_km": round(
                        haversine_km(pred_target, obj.centroid_lonlat), 3)
                        if pred_target is not None else None,
                    "gates": (sg, pg),
                }

        # merge/split co-locazione (<=25 km) come nel layer cella
        near_row = np.zeros(n_r, dtype=int)
        near_col = np.zeros(n_c, dtype=int)
        for (i, j), m in meta.items():
            if m["distance_km"] <= 25.0 and np.isfinite(cost[i, j]):
                near_row[i] += 1
                near_col[j] += 1
        amb_rows = set(np.where(near_row > 1)[0].tolist())
        amb_cols = set(np.where(near_col > 1)[0].tolist())

        def _hungarian(matrix):
            """Assignment uno-a-uno (Hungarian) sulla matrice data."""
            out, rev = {}, {}
            if matrix.size:
                fin = np.isfinite(matrix)
                if fin.any():
                    big = max_cost * max(matrix.shape) + 1.0
                    work = np.where(fin, matrix, big)
                    r_idx, c_idx = linear_sum_assignment(work)
                    for ti, ci in zip(r_idx, c_idx):
                        if (np.isfinite(matrix[ti, ci])
                                and matrix[ti, ci] <= max_cost):
                            out[ti] = ci
                            rev[ci] = ti
            return out, rev

        assignment, reversed_assign = _hungarian(cost)
        ungated_assignment, _ = _hungarian(cost_ungated)
        # 1.3.0.38 — una per associazione finale rifiutata dal gate, NON una
        # per coppia (i,j): N track x M candidati tutti fuori gate conta
        # min(N,M), non N*M.
        self.continuity_rejections += sum(
            1 for i, j in ungated_assignment.items() if (i, j) in gated_pairs)
        # 1.3.2.3 — associazioni tenute SOLO per sovrapposizione (con guardia
        # d'area): stesso contatore `kept_by_overlap` del layer cella.
        kept_pairs = {(i, j) for (i, j) in overlap_kept_pairs
                      if assignment.get(i) == j}
        self.kept_by_overlap += len(kept_pairs)
        # 2026-11-24 — classificazione della nascita/morte: il candidato
        # UNGATED scelto dall'Hungarian che il gate elimina (stessa base del
        # contatore qui sopra). Non qualsiasi coppia sotto il tetto di costo.
        gated_assignment = {(i, j) for (i, j) in ungated_assignment.items()
                            if (i, j) in gated_pairs}
        gated_rows = {i for (i, _j) in gated_assignment}
        rejected_cols = {j for (_i, j) in gated_assignment}

        # Lineage merge/split (2026-11-11): piano prima della creazione delle
        # track nuove, cosi' i figli ereditano parent_ids.
        lineage = lineage_plan(active, objs, assignment, reversed_assign)

        # -- matched: cost separation + ambiguity (Parte D) ---------------- *
        for ti, ci in assignment.items():
            obj = objs[ci]
            track = active[ti]
            prev_last = track.points[-1]
            pt = models.StormTrackPoint(track.track_id, frame_index, obj)
            d = haversine_km(prev_last.lonlat, obj.centroid_lonlat)
            iou = _circle_iou(prev_last.lonlat, prev_last.area_km2,
                              obj.centroid_lonlat, obj.area_km2)
            dt_h = max((obj.timestamp_ms - prev_last.timestamp_ms) / 3600000.0, _EPS)
            pt.iou_to_prev = iou
            pt.speed_to_prev_kmh = d / dt_h
            pt.bearing_to_prev_deg = bearing_deg(prev_last.lonlat, obj.centroid_lonlat)
            if (ti, ci) in kept_pairs:
                # Stesso corpo che cambia forma (area compatibile): l'ID resta
                # ma il passo NON e' un moto (fuori dal fit, vettore nullo).
                pt.centroid_jump = True
                pt.overlap_iou = round(iou, 4)
                track.centroid_jump_points = \
                    getattr(track, "centroid_jump_points", 0) + 1
                if MOTION_NULL_CENTROID_JUMP_OVERLAPPED not in track.events:
                    track.events.append(MOTION_NULL_CENTROID_JUMP_OVERLAPPED)
            track.points.append(pt)
            track._coast_frames = 0
            self._note_coast_recovery(track)
            if ti in amb_rows or ci in amb_cols:
                track.events.append(models.EVENT_AMBIGUOUS)
            obj.track_id = track.track_id

            # cost separation per colonna (best vs second-best)
            col = cost[:, ci]
            vals = np.sort(col[np.isfinite(col)])
            if len(vals) >= 2:
                sep = (vals[1] - vals[0]) / max(vals[1], _EPS)
            else:
                sep = 1.0
            competing = int(np.isfinite(col).sum())
            merge_split = (ti in amb_rows) or (ci in amb_cols)
            klass, reason = ambiguity_class(
                competing, obj.cell_density, sep, merge_split, self.amb_cfg)
            obj.tracking_ambiguity = klass
            obj.ambiguity_reason = reason
            pt.ambiguity = klass

        # -- diag rows -------------------------------------------------------
        rows = []
        for ti, t in enumerate(active):
            for ci, obj in enumerate(objs):
                m = meta.get((ti, ci))
                if m is None:
                    if self._diagnostics:
                        rows.append({"track_id": t.track_id,
                                     "prev_storm_object_id": t.points[-1].storm_object_id,
                                     "current_storm_object_id": obj.storm_object_id,
                                     "status": "rejected_cost",
                                     "distance_km": round(haversine_km(
                                         t.points[-1].lonlat, obj.centroid_lonlat), 3)})
                    continue
                is_matched = ti in assignment and assignment[ti] == ci
                status = "matched" if is_matched else "rejected_cost"
                if is_matched and ci in amb_cols:
                    status = "ambiguous_merge_candidate"
                if is_matched and ti in amb_rows:
                    status = "ambiguous_split_candidate"
                if self._diagnostics:
                    rows.append({"track_id": t.track_id,
                                 "prev_storm_object_id": t.points[-1].storm_object_id,
                                 "current_storm_object_id": obj.storm_object_id,
                                 "status": status,
                                 "total_cost": round(cost[ti, ci], 4)
                                 if np.isfinite(cost[ti, ci]) else None,
                                 **m})

        new_tracks_by_col = {}
        for j, obj in enumerate(objs):
            if j not in reversed_assign:
                track = self._new_track(obj, frame_index,
                                        after_reject=(j in rejected_cols))
                self.tracks.append(track)
                new_tracks_by_col[j] = track
                rows.append({"track_id": track.track_id,
                             "prev_storm_object_id": None,
                             "current_storm_object_id": obj.storm_object_id,
                             "status": "new_track"})
        apply_lineage(active, new_tracks_by_col, lineage)
        for ti, t in enumerate(active):
            if ti not in assignment:
                if self._try_coast(t, frame_index, frame_ts_ms,
                                   frame_context, max_coast, rows):
                    continue
                self._mark_death(t, self._death_kind_for(
                    t, cells_present=True, gated_row=(ti in gated_rows),
                    max_coast=max_coast, frame_context=frame_context))
                rows.append({"track_id": t.track_id,
                             "prev_storm_object_id": t.points[-1].storm_object_id,
                             "current_storm_object_id": None,
                             "status": "terminated"})
        # 1.3.2.3 — re-ID dentro il run anche per gli storm object (stessa
        # regola del layer cella: parent morto <=15 min, <=20 km, <=110 km/h,
        # area <=8x, |delta dBZ| <=15; nessuna fusione fra tracce vive).
        self._stitch_reids_in_run(list(new_tracks_by_col.values()), rows)
        self._record(frame_index, rows)

    def _record(self, frame_index, rows):
        if self._diagnostics:
            self.diag.append({"frame": frame_index, "matches": rows})

    def complete_cycles(self):
        """Chiude le storm track non osservate sull'ultimo frame processato.

        D2 (1.2.4.17): stesso fix del tracker cella — una track vista
        sull'ultimo frame resta "active", non "dead"."""
        last = getattr(self, "_last_frame_index", None)
        for track in self.tracks:
            if track.status != models.STATUS_ACTIVE:
                continue
            obs = [p for p in track.points
                   if getattr(p, "observed", True)] or track.points
            if last is not None and obs and obs[-1].frame_index == last:
                continue
            track.status = models.STATUS_DEAD
            track.death_ms = obs[-1].timestamp_ms if obs else None
            # 1.3.2.3 — chiusura amministrativa a fine run (v. Tracker): nessun
            # `coasting_expired` di default, la traccia non era osservata
            # sull'ultimo frame -> `lost` con motivo esplicito.
            if getattr(track, "death_kind", None) is None:
                track.death_kind = models.DEATH_KIND_LOST
                track.death_null_reason = "run_ended_without_recent_observation"
        return self.tracks

    # ------------------------------------------------------------------
    # Parte C — motion + motion_confidence a livello storm object
    # ------------------------------------------------------------------
    def _motion_confidence(self, track):
        # delega alla FONTE UNICA (kinematics.py)
        return motion_confidence(track, self.motion_cfg, self.tracking_cfg)

    def finalize(self, cfg_scoring=None):
        from . import scoring
        full_frames = int(self.tracking_cfg.get("full_confidence_frames", 5))
        scfg = cfg_scoring or self.cfg_scoring or scoring._fallback_scoring()
        for track in self.tracks:
            # Stessa regola del layer cella: un seed con una sola osservazione
            # nel ciclo non viene pubblicato come track (l'ancora di archivio
            # non e' un frame corrente).
            pts_now = [p for p in track.points
                       if getattr(p, "frame_index", 0) >= 0]
            if getattr(track, "continued_from_history", False) and \
                    len(pts_now) < 2:
                track.points = pts_now
                if pts_now:
                    track.birth_ms = pts_now[0].timestamp_ms
            all_pts = track.points
            # 2026-11-24 — origine/morte/crescita (v. tracking.Track).
            finalize_lifecycle_fields(track)
            # Coasting: ogni statistica di moto usa SOLO le osservazioni.
            pts = [p for p in all_pts if getattr(p, "observed", True)] or all_pts
            duration_min = ((all_pts[-1].timestamp_ms
                             - all_pts[0].timestamp_ms) / 60000.0)
            duration_observed_min = (
                (pts[-1].timestamp_ms - pts[0].timestamp_ms) / 60000.0
                if len(pts) >= 2 else 0.0)
            n = len(pts)
            if n < 2:
                track.tracking_confidence = "insufficient"
                track.score_confidence = "low"
                track.motion_confidence = "low"
                continue
            track.tracking_confidence = ("full" if n >= full_frames else "low")
            track.score_confidence = (
                "high" if n >= full_frames and max(p.max_dbz for p in pts) >= 35.0
                else ("medium" if n >= 3 else "low"))
            # motion_confidence legge track.points: gli si passa solo l'osservato.
            _saved_points = track.points
            track.points = pts
            try:
                track.motion_confidence = self._motion_confidence(track)
            finally:
                track.points = _saved_points
            amb_codes = [_AMB_CODE.get(p.ambiguity, 1) for p in pts
                         if p.ambiguity is not None]
            track.tracking_ambiguity = _AMB_TEXT.get(max(amb_codes), "high") \
                if amb_codes else "high"
            if duration_min <= 0:
                track.motion = {
                    "velocity_kmh": None,
                    "raw_velocity_kmh": None,
                    "net_velocity_kmh": None,
                    "median_segment_velocity_kmh": None,
                    "velocity_valid": False,
                    "motion_quality": "unreliable",
                    "motion_null_reason": REASON_INSUFFICIENT_OBS,
                    "motion_status": MOTION_STATUS_NOT_ESTIMABLE,
                    "motion_rejection_reason": REASON_INSUFFICIENT_OBS,
                    "rejected_segments": 0,
                    "total_segments": max(n - 1, 0),
                    "ambiguous_segments": 0,
                    "duration_min": round(duration_min, 1),
                    "duration_observed_min": round(duration_observed_min, 1),
                }
                continue
            # 1.3.2.3 — un passo `centroid_jump` (overlap-kept) e' un'osservazione
            # ma NON un passo di moto: fuori dal fit cinematico, vettore nullo
            # con motivo esplicito (stessa regola del layer cella).
            jump_pts = [p for p in pts if getattr(p, "centroid_jump", False)]
            kin_pts = [p for p in pts if not getattr(p, "centroid_jump", False)]
            if len(kin_pts) < 2:
                kin_pts = pts
            kin = robust_track_velocity(kin_pts)
            # GATE DI VALIDAZIONE (Fase 1.9, Parte B): legge da storm.motion,
            # disaccoppiato dal matching. default None (calibrazione).
            gate = self.motion_cfg.get("max_validated_velocity_kmh")
            gate = float(gate) if gate else None
            amb_seg = ambiguous_segments(kin_pts)
            assess = assess_motion(kin, gate, amb_seg)
            if jump_pts:
                assess = dict(assess)
                assess["velocity_kmh"] = None
                assess["velocity_valid"] = False
                assess["motion_status"] = MOTION_STATUS_AMBIGUOUS_GEOMETRY
                assess["motion_rejection_reason"] = \
                    MOTION_NULL_CENTROID_JUMP_OVERLAPPED
            # Parte E: penalty motion_confidence se merge/split coinvolti
            penalty, penalized = apply_ambiguity_penalty(
                track.motion_confidence, amb_seg)
            track.motion_confidence = penalty
            toward = bearing_deg(pts[0].lonlat, pts[-1].lonlat)
            from_deg = (toward + 180.0) % 360.0
            growth = (pts[-1].area_km2 - pts[0].area_km2) / pts[0].area_km2 * 100.0 \
                if pts[0].area_km2 > 0 else 0.0
            idelta = pts[-1].max_dbz - pts[0].max_dbz
            vel = assess["velocity_kmh"]
            track.motion = {
                "distance_km": round(sum(d for d, _ in segment_deltas(pts)), 2),
                "velocity_kmh": round(vel, 1) if vel is not None else None,
                "raw_velocity_kmh": round(kin["raw_velocity_kmh"], 1)
                if kin["raw_velocity_kmh"] is not None else None,
                "net_velocity_kmh": round(kin["net_velocity_kmh"], 1)
                if kin["net_velocity_kmh"] is not None else None,
                "median_segment_velocity_kmh":
                    round(kin["median_segment_velocity_kmh"], 1)
                    if kin["median_segment_velocity_kmh"] is not None else None,
                "velocity_valid": bool(assess["velocity_valid"]),
                # Qualita' del moto PUBBLICATO, allineata alla cella layer
                # (stesso nome di campo). Qui `velocity_kmh` e' la MEDIANA
                # segmentale gia' filtrata dal gate cinematico calibrato
                # (storm.motion.max_validated_velocity_kmh, 200 km/h in
                # config, vedi validation/run_phase19.py): `motion_quality`
                # rispecchia `velocity_valid` e NON riapplica il range di
                # forecast.py, che vale per la path-speed grezza del layer
                # cella (tracking.py).
                "motion_quality": ("reliable" if assess["velocity_valid"]
                                   else "unreliable"),
                # Contratto di `convective_structures.json`: quando la
                # velocity e' None il motivo sta anche in `motion_null_reason`
                # (stesso nome del layer cella). `track_coherent` viene
                # calcolato sul record pubblicato (convective_structure.py).
                "motion_null_reason": (None if assess["velocity_valid"]
                                       else assess["motion_rejection_reason"]),
                "motion_status": assess["motion_status"],
                "motion_rejection_reason": assess["motion_rejection_reason"],
                "rejected_segments": int(assess["rejected_segments"]),
                "total_segments": int(kin["n_segments"]),
                "ambiguous_segments": len(amb_seg),
                "motion_confidence_ambiguity_penalty": penalized,
                "direction_toward_deg": round(toward, 1),
                "direction_from_deg": round(from_deg, 1),
                "duration_min": round(duration_min, 1),
                "duration_observed_min": round(duration_observed_min, 1),
                "area_growth_pct": round(growth, 1),
                "intensity_delta_dbz": round(idelta, 2),
                "mean_cell_count": round(sum(p.cell_count for p in pts) / n, 2),
                "max_cell_count": int(max(p.cell_count for p in pts)),
                "mean_iou_km": round(sum(p.iou_to_prev for p in pts[1:]
                                         if p.iou_to_prev is not None) / max(n - 1, 1), 4),
                "_avg_solidity": round(sum(p.solidity for p in pts) / n, 4),
                "_avg_compactness": round(sum(p.compactness for p in pts) / n, 4),
            }
            if jump_pts:
                track.motion["centroid_jump_points"] = len(jump_pts)
            score, label, probs, _c = scoring.organization_score(track, scfg)
            track.motion["organization_score"] = score
            track.motion["classification"] = label
            track.motion["class_probs"] = probs
            # reflection PUNTO -> oggetto (per storm_objects.geojson)
            for p in pts:
                if p._obj is not None:
                    p._obj.motion_speed_kmh = round(vel, 2) \
                        if vel is not None else None
                    p._obj.raw_motion_speed_kmh = round(kin["raw_velocity_kmh"], 2) \
                        if kin["raw_velocity_kmh"] is not None else None
                    p._obj.motion_direction = round(toward, 1)
                    p._obj.motion_confidence = track.motion_confidence
                    p._obj.velocity_valid = bool(assess["velocity_valid"])
                    p._obj.motion_status = assess["motion_status"]
                    p._obj.motion_rejection_reason = assess["motion_rejection_reason"]
                    p._obj.motion_ambiguity_penalty = penalized
                    p._obj.organization_score = score
                    p._obj.score_confidence = track.score_confidence
        return self.tracks


class _PtAdapter:
    """Vista minima prev-like per storm_cost (ultimo punto di una track attiva)."""
    def __init__(self, lonlat, area, max_dbz, cell_count, predicted_lonlat):
        self.lonlat = lonlat
        self.area_km2 = area
        self.max_dbz = max_dbz
        self.cell_count = cell_count
        self.predicted_lonlat = predicted_lonlat