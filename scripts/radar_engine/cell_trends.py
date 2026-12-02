#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — cell_trends.py (1.3.0.90)

Tendenze TEMPORALI per cella/struttura: `dvim_dt`, `dvil_dt`, `detm_dt`.

Perche' esiste (2026-12-01): VMI, VIL ed ETM erano letti solo come valore
ISTANTANEO. Il dato radar DPC e' pubblicato ogni 5 minuti, quindi la serie
esiste: qui si misura la differenza fra due slot consecutivi nello STESSO punto
geografico (il centroide della struttura), con la finestra REALE fra i due
timestamp di prodotto e un motivo esplicito quando il calcolo non e' possibile.

Limite dichiarato: e' una differenza EULERIANA al pixel del centroide, non una
tendenza lagrangiana (la cella si muove) e non una previsione. Serve a leggere
"il top sale / il VIL cresce", non a correggere il moto.
"""

import math

SCHEMA = "meteorisk.cell_trends/1"

VMI_SOURCE = "Radar-DPC VMI (GeoTIFF dBZ, griglia TM 1 km)"
VIL_SOURCE = "Radar-DPC VIL (GeoTIFF kg/m2, griglia TM 1 km)"
ETM_SOURCE = "Radar-DPC ETM (GeoTIFF m, griglia TM 1 km)"

REFERENCE_VMI = (
    "dvim_dt = (VMI(t) - VMI(t-1)) / minuti fra i due timestamp REALI, al pixel "
    "del centroide della struttura. Differenza EULERIANA: non segue il moto "
    "della cella e non e' una previsione."
)
REFERENCE_VIL = (
    "dvil_dt = (VIL(t) - VIL(t-1)) / minuti fra i due timestamp REALI dei "
    "prodotti, al pixel del centroide. VIL in kg/m2. Differenza EULERIANA."
)
REFERENCE_ETM = (
    "detm_dt = (ETM(t) - ETM(t-1)) / minuti fra i due timestamp REALI dei "
    "prodotti, al pixel del centroide. ETM (echo top) in metri: un valore "
    "positivo e' un top che sale. Differenza EULERIANA."
)


def _round(value, digits=4):
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _null_field(reason, unit, source, reference, **extra):
    out = {
        "value": None,
        "unit": unit,
        "null_reason": reason,
        "source": source,
        "reference": reference,
        "method": "centroid_pixel_difference",
        "window_min": extra.pop("window_min", None),
        "from_value": extra.pop("from_value", None),
        "to_value": extra.pop("to_value", None),
        "from_slot": extra.pop("from_slot", None),
        "to_slot": extra.pop("to_slot", None),
    }
    out.update(extra)
    return out


def _value_field(value, unit, source, reference, from_value, to_value,
                 from_slot, to_slot, window_min, digits=4):
    return {
        "value": _round(value, digits),
        "unit": unit,
        "null_reason": None,
        "source": source,
        "reference": reference,
        "method": "centroid_pixel_difference",
        "window_min": _round(window_min, 1),
        "from_value": _round(from_value, digits),
        "to_value": _round(to_value, digits),
        "from_slot": from_slot,
        "to_slot": to_slot,
    }


def sample_raster(raster, lon, lat):
    """Valore al pixel che contiene (lon, lat) -> (value|None, null_reason)."""
    if raster is None:
        return None, "raster_missing"
    try:
        row, col = raster.lonlat_to_pixel(float(lon), float(lat))
    except (AttributeError, TypeError, ValueError):
        return None, "position_not_invertible"
    if row < 0 or col < 0 or row >= raster.rows or col >= raster.cols:
        return None, "outside_raster"
    try:
        valid = bool(raster.valid_mask[row, col])
    except (AttributeError, IndexError, TypeError):
        return None, "valid_mask_unavailable"
    if not valid:
        return None, "pixel_outside_valid_coverage"
    try:
        value = float(raster.data[row, col])
    except (AttributeError, IndexError, TypeError, ValueError):
        return None, "value_not_numeric"
    if not math.isfinite(value):
        return None, "not_finite"
    return value, None


def _entry(dpc_bundle, slot_ms, name):
    if not isinstance(dpc_bundle, dict) or slot_ms is None:
        return None
    return (((dpc_bundle.get("entries") or {}).get(int(slot_ms))) or {}).get(name)


def _entry_raster(entry, name):
    """(raster|None, reason) di una entry del bundle prodotti."""
    if entry is None:
        return None, "product_not_fetched"
    if entry.get("stale_for_frame"):
        return None, "stale_for_frame"
    raster = entry.get("raster")
    if raster is None:
        return None, entry.get("error") or "raster_not_retained"
    return raster, None


def _product_trend(name, unit, source, reference, dpc_bundle, slot_ms,
                   prev_slot_ms, lon, lat, digits=4):
    cur_entry = _entry(dpc_bundle, slot_ms, name)
    prev_entry = _entry(dpc_bundle, prev_slot_ms, name)
    cur, cur_reason = _entry_raster(cur_entry, name)
    prev, prev_reason = _entry_raster(prev_entry, name)
    cur_slot = (cur_entry or {}).get("valid_time_iso")
    prev_slot = (prev_entry or {}).get("valid_time_iso")
    if cur is None:
        return _null_field("current_%s" % cur_reason, unit, source, reference,
                           to_slot=cur_slot)
    if prev is None:
        return _null_field("previous_%s" % prev_reason, unit, source, reference,
                           to_slot=cur_slot, from_slot=prev_slot)
    cur_value, cur_reason = sample_raster(cur, lon, lat)
    prev_value, prev_reason = sample_raster(prev, lon, lat)
    if cur_value is None:
        return _null_field("current_%s" % cur_reason, unit, source, reference,
                           to_slot=cur_slot, from_slot=prev_slot)
    if prev_value is None:
        return _null_field("previous_%s" % prev_reason, unit, source, reference,
                           to_slot=cur_slot, from_slot=prev_slot,
                           to_value=cur_value)
    try:
        cur_ms = int(cur.time_ms)
        prev_ms = int(prev.time_ms)
    except (AttributeError, TypeError, ValueError):
        return _null_field("timestamp_missing", unit, source, reference,
                           to_slot=cur_slot, from_slot=prev_slot)
    window_min = (cur_ms - prev_ms) / 60000.0
    if not math.isfinite(window_min) or window_min <= 0:
        return _null_field("non_positive_window", unit, source, reference,
                           window_min=window_min, to_slot=cur_slot,
                           from_slot=prev_slot, from_value=prev_value,
                           to_value=cur_value)
    return _value_field((cur_value - prev_value) / window_min, unit, source,
                        reference, prev_value, cur_value,
                        prev.time_iso, cur.time_iso, window_min, digits=digits)


def _vmi_trend(vmi_frames, slot_ms, lon, lat):
    frames = [f for f in (vmi_frames or []) if getattr(f, "time_ms", None)]
    frames.sort(key=lambda f: int(f.time_ms))
    cur = next((f for f in frames if int(f.time_ms) == int(slot_ms)), None)
    if cur is None:
        return _null_field("current_frame_unavailable", "dBZ/min",
                           VMI_SOURCE, REFERENCE_VMI)
    prev = None
    for frame in frames:
        if int(frame.time_ms) < int(cur.time_ms):
            prev = frame
        else:
            break
    if prev is None:
        return _null_field("previous_frame_unavailable", "dBZ/min",
                           VMI_SOURCE, REFERENCE_VMI,
                           to_slot=cur.time_iso)
    cur_value, cur_reason = sample_raster(cur, lon, lat)
    prev_value, prev_reason = sample_raster(prev, lon, lat)
    if cur_value is None:
        return _null_field("current_%s" % cur_reason, "dBZ/min",
                           VMI_SOURCE, REFERENCE_VMI, to_slot=cur.time_iso,
                           from_slot=prev.time_iso)
    if prev_value is None:
        return _null_field("previous_%s" % prev_reason, "dBZ/min",
                           VMI_SOURCE, REFERENCE_VMI, to_slot=cur.time_iso,
                           from_slot=prev.time_iso, to_value=cur_value)
    window_min = (int(cur.time_ms) - int(prev.time_ms)) / 60000.0
    if window_min <= 0:
        return _null_field("non_positive_window", "dBZ/min", VMI_SOURCE,
                           REFERENCE_VMI, window_min=window_min,
                           to_slot=cur.time_iso, from_slot=prev.time_iso,
                           from_value=prev_value, to_value=cur_value)
    return _value_field((cur_value - prev_value) / window_min, "dBZ/min",
                        VMI_SOURCE, REFERENCE_VMI, prev_value, cur_value,
                        prev.time_iso, cur.time_iso, window_min, digits=3)


def previous_slot_ms(dpc_bundle, slot_ms, vmi_frames=None):
    """Slot precedente nella timeline (bundle prodotti, poi frame VMI)."""
    candidates = []
    if isinstance(dpc_bundle, dict):
        candidates = [int(s) for s in (dpc_bundle.get("slots_ms") or [])]
    if not candidates:
        candidates = [int(f.time_ms) for f in (vmi_frames or [])
                      if getattr(f, "time_ms", None)]
    earlier = [s for s in sorted(set(candidates)) if s < int(slot_ms)]
    return earlier[-1] if earlier else None


def build_cell_trends(candidate, slot_ms, vmi_frames, dpc_bundle):
    """I tre campi di tendenza per una struttura/cella.

    `candidate` usa `last_observed_position` (fallback `position`,
    `centroid_lonlat`) come [lon, lat]. `slot_ms` e' il timestamp del frame a
    cui appartiene il candidato. `vmi_frames` sono i frame VMI DPC (non il
    mosaico OPERA: la sorgente deve restare la stessa nei due slot).
    """
    lon = lat = None
    for key in ("last_observed_position", "position", "centroid_lonlat"):
        pos = (candidate or {}).get(key)
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            try:
                lon, lat = float(pos[0]), float(pos[1])
            except (TypeError, ValueError):
                continue
            break
    if lon is None or lat is None:
        return {
            "dvim_dt": _null_field("candidate_position_missing", "dBZ/min",
                                   VMI_SOURCE, REFERENCE_VMI),
            "dvil_dt": _null_field("candidate_position_missing", "kg/m2/min",
                                   VIL_SOURCE, REFERENCE_VIL),
            "detm_dt": _null_field("candidate_position_missing", "m/min",
                                   ETM_SOURCE, REFERENCE_ETM),
        }
    if slot_ms is None:
        return {
            "dvim_dt": _null_field("candidate_slot_missing", "dBZ/min",
                                   VMI_SOURCE, REFERENCE_VMI),
            "dvil_dt": _null_field("candidate_slot_missing", "kg/m2/min",
                                   VIL_SOURCE, REFERENCE_VIL),
            "detm_dt": _null_field("candidate_slot_missing", "m/min",
                                   ETM_SOURCE, REFERENCE_ETM),
        }
    prev_slot = previous_slot_ms(dpc_bundle, slot_ms, vmi_frames)
    return {
        "dvim_dt": _vmi_trend(vmi_frames, slot_ms, lon, lat),
        "dvil_dt": _product_trend("vil", "kg/m2/min", VIL_SOURCE,
                                  REFERENCE_VIL, dpc_bundle, slot_ms,
                                  prev_slot, lon, lat),
        "detm_dt": _product_trend("etm", "m/min", ETM_SOURCE, REFERENCE_ETM,
                                  dpc_bundle, slot_ms, prev_slot, lon, lat,
                                  digits=2),
    }


def summarize(candidates):
    """Conteggi verificabili per phase2/latest (nessun dato per-cella)."""
    candidates = list(candidates or [])
    out = {"candidates_total": len(candidates)}
    for key in ("dvim_dt", "dvil_dt", "detm_dt"):
        present = 0
        reasons = {}
        for cand in candidates:
            field = (cand or {}).get(key) or {}
            if field.get("value") is not None:
                present += 1
            else:
                reason = field.get("null_reason") or "missing"
                reasons[reason] = reasons.get(reason, 0) + 1
        out[key + "_present"] = present
        out[key + "_null_reasons"] = reasons
    return out
