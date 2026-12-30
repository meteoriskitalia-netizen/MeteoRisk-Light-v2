# -*- coding: utf-8 -*-
"""Qualita' del tracking a 5 classi (G5, TRACKING_ENGINE.md sez. 5.2).

Regola deterministica sui SOLI campi pubblicati, precedenza
INSTABILE > INTERROTTA > INCERTA > BUONA > OTTIMA:

- INSTABILE: track non coerente, moto rigettato/gate fisico, salti di centroide
  (centroid_jump_points > 0 o punto con centroid_jump=true), almeno un segmento
  tra osservazioni consecutive > 110 km/h, tracking_ambiguity == "high".
- INTERROTTA: status dead con death_kind lost/coasting_expired, ultimo punto
  stimato (observed=false / position_source=="coasted"), active con
  last_point_observed == false.
- INCERTA: tracking_confidence low/insufficient o assente, motion_quality non
  "reliable" o assente, motion_confidence low/assente (storm object),
  tracking_ambiguity medium.
- BUONA: nessun motivo precedente e tracking_confidence full + motion_quality
  reliable (e per storm object motion_confidence medium/high, ambiguity non
  medium/high).
- OTTIMA: BUONA + storm object con motion_confidence high, tracking_ambiguity
  low, motion_status valid, n_observed >= 5.

G5 aggiunge: se la sorgente radar e' in ritardo (stale/insufficiente) la
qualita' non puo' essere alta: il risultato viene declassato a INCERTA con
motivo `source_stale` (e il cono/etichetta deve dichiarare "sorgente in
ritardo").

Modulo puro, nessuna dipendenza, nessun dato inventato.
"""
from __future__ import annotations

QUALITY_CLASSES = ("OTTIMA", "BUONA", "INCERTA", "INSTABILE", "INTERROTTA")
_SEGMENT_MAX_KMH = 110.0


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _points(track):
    pts = track.get("points") if isinstance(track, dict) else None
    return pts if isinstance(pts, list) else []


def _has_segment_over_110(track):
    pts = _points(track)
    prev = None
    for p in pts:
        if not isinstance(p, dict):
            continue
        if p.get("centroid_jump") is True:
            return True
        lat = _num(p.get("lat", (p.get("position") or [None, None])[1] if isinstance(p.get("position"), list) and len(p.get("position")) == 2 else None))
        lon = _num(p.get("lon", (p.get("position") or [None, None])[0] if isinstance(p.get("position"), list) and len(p.get("position")) == 2 else None))
        t = p.get("timestamp") or p.get("time") or p.get("t")
        if lat is None or lon is None:
            prev = None
            continue
        if prev is not None and t is not None:
            from datetime import datetime, timezone
            try:
                a = datetime.fromisoformat(str(prev[2]).replace("Z", "+00:00")).astimezone(timezone.utc)
                b = datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(timezone.utc)
                dt_h = abs((b - a).total_seconds()) / 3600.0
                if 0 < dt_h <= 0.5:
                    import math
                    p1, p2 = math.radians(prev[0]), math.radians(lat)
                    dl = math.radians(lon - prev[1])
                    h = (math.sin((p2 - p1) / 2) ** 2 +
                         math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2)
                    dist = 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))
                    if dist / dt_h > _SEGMENT_MAX_KMH:
                        return True
            except (TypeError, ValueError):
                pass
        prev = (lat, lon, t)
    return False


def classify_quality(track, *, kind="cell", source_stale=False):
    """Ritorna {quality_class, quality_basis, source_stale} per un track."""
    t = track if isinstance(track, dict) else {}
    basis = []
    # INSTABILE
    if t.get("track_coherent") is False:
        basis.append("unstable:track_not_coherent")
    if t.get("motion_status") == "rejected" or t.get("motion_rejection_reason") == "physical_speed_gate":
        basis.append("unstable:motion_rejected")
    jp = _num(t.get("centroid_jump_points"))
    if (jp is not None and jp > 0) or _has_segment_over_110(t):
        basis.append("unstable:segment_gt_110_kmh")
    if t.get("tracking_ambiguity") == "high":
        basis.append("unstable:tracking_ambiguity_high")
    if basis:
        return {"quality_class": "INSTABILE", "quality_basis": basis,
                "source_stale": bool(source_stale)}

    # INTERROTTA
    pts = _points(t)
    last = pts[-1] if pts and isinstance(pts[-1], dict) else {}
    if (t.get("status") == "dead" and t.get("death_kind") in ("lost", "coasting_expired")) \
            or last.get("observed") is False \
            or last.get("position_source") == "coasted" \
            or (t.get("status") == "active" and t.get("last_point_observed") is False):
        basis.append("interrupted:last_point_coasted")
        return {"quality_class": "INTERROTTA", "quality_basis": basis,
                "source_stale": bool(source_stale)}

    # INCERTA
    tc = t.get("tracking_confidence")
    mq = t.get("motion_quality")
    mc = t.get("motion_confidence")
    ta = t.get("tracking_ambiguity")
    if tc in ("low", "insufficient") or tc is None:
        basis.append("tracking_confidence_%s" % (tc or "missing"))
    if mq != "reliable":
        basis.append("motion_quality_%s" % (mq or "missing"))
    if kind == "storm_object" and (mc == "low" or mc is None):
        basis.append("motion_confidence_%s" % (mc or "missing"))
    if ta == "medium":
        basis.append("tracking_ambiguity_medium")
    if basis:
        if source_stale:
            basis.append("source_stale")
        return {"quality_class": "INCERTA", "quality_basis": basis,
                "source_stale": bool(source_stale)}

    # BUONA / OTTIMA (solo storm object con campi completi puo' essere OTTIMA)
    n_obs = _num(t.get("n_observed"))
    if n_obs is None:
        n_obs = sum(1 for p in pts if isinstance(p, dict) and p.get("observed") is not False)
    if source_stale:
        return {"quality_class": "INCERTA", "quality_basis": ["source_stale"],
                "source_stale": True}
    if (kind == "storm_object" and mc == "high" and ta == "low"
            and t.get("motion_status") == "valid" and n_obs >= 5):
        return {"quality_class": "OTTIMA", "quality_basis": ["tracking_full_motion_high"],
                "source_stale": False}
    return {"quality_class": "BUONA", "quality_basis": ["tracking_full_motion_reliable"],
            "source_stale": False}


def annotate_track(track, *, kind="cell", source_stale=False):
    """Aggiunge (in place) quality_class/quality_basis/quality_source_stale."""
    res = classify_quality(track, kind=kind, source_stale=source_stale)
    track["quality_class"] = res["quality_class"]
    track["quality_basis"] = res["quality_basis"]
    track["quality_source_stale"] = res["source_stale"]
    return track
