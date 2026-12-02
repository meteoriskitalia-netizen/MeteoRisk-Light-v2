#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — v_cold.py (V_cold, volume nello strato 0..-20 C)

Perche' esiste
--------------
Il top radar e' censurato a 10 km: una parte delle colonne convettive arriva al
tetto del prodotto CAPPI (10 km) senza che il volume sia finito. V_cold non usa
il top: usa TUTTI i CAPPI che cadono nello strato termico 0 C .. -20 C, cioe' il
serbatoio del mixed-phase (dove si forma il graupel e dove si separa la carica).

Formula (richiesta, trascritta)
-------------------------------
    V_cold(t) = somma_h N_h(t) * 1 km2 * 1 km      per h in [H0, H-20]
    N_h       = pixel con Z >= soglia (40 dBZ, e una seconda soglia a 45 dBZ)

Versione mass-weighted (VIL standard, Greene & Clark 1972):

    VIL_cold = 3.44e-6 * somma_h Z_lin^(4/7) * dh
    Z_lin    = 10^(dBZ/10)   [mm6/m3]
    dh       = 1000 m        (passo verticale REALE dei CAPPI DPC)

Onesta' (le regole del motore)
------------------------------
- H0 e H-20 vengono SOLO dal NWP (freezing level + profilo T). Se mancano, il
  campo e' null con `thermal_levels_missing`: nessuna quota inventata.
- -9999 = fuori copertura a quella quota -> pixel NON valutabile.
  -9998 = in copertura senza eco -> 0 dBZ, contributo 0 ma pixel CONTATO nella
  copertura (non e' un dato mancante).
- Se lo strato e' tagliato dai CAPPI (H0 < 1 km oppure H-20 > 10 km) il
  campionamento e' dichiarato in `layer_truncated_below_km` /
  `layer_truncated_above_km` e in `sampled_fraction`: non si finge di aver
  misurato la parte di strato che il prodotto non copre.
- "Mai 0 al posto di null": 0.0 e' pubblicato solo quando c'e' copertura
  radar e nessun pixel supera la soglia (misura reale di assenza di eco
  convettivo). Se non c'e' copertura, il campo e' null con il motivo.

Il modulo e' PURO (solo numpy): nessun I/O, nessuna richiesta di rete.
"""

import math

V_COLD_SCHEMA = "meteorisk.v_cold/1"

# Soglie richieste per V_cold: 40 dBZ (volume convettivo) e 45 dBZ (nucleo).
V_COLD_THRESHOLDS_DBZ = (40.0, 45.0)

# VIL standard (Greene & Clark 1972): 3.44e-6 * Z^(4/7) * dh, Z in mm6/m3,
# dh in metri. Il fattore 1000 della richiesta e' dh = 1 km = 1000 m.
VIL_COEFF = 3.44e-6
VIL_EXPONENT = 4.0 / 7.0
V_COLD_DH_M = 1000.0

# Gate identico a MESH: con meno di 4 quote il profilo verticale non e' un
# volume (SCELTA INGEGNERISTICA, piu' restrittiva di Witt che ne chiede 2).
V_COLD_MIN_CAPPI_LEVELS = 4
V_COLD_MAX_CAPPI_KM = 10.0

# Sentinelle DPC (documentate in severe_stack): -9999 fuori copertura,
# -9998 in copertura senza eco.
DPC_NODATA_OUT_OF_COVERAGE = -9999.0
DPC_NODATA_NO_ECHO = -9998.0

V_COLD_SOURCE = ("Radar-DPC CAPPI_1..CAPPI_10 (GeoTIFF dBZ, griglia TM 1 km) "
                 "+ H0/H-20 dal NWP Open-Meteo")
V_COLD_REFERENCE = (
    "V_cold = somma_h N_h * 1 km2 * 1 km per h in [H0, H-20]; N_h = pixel con "
    "Z >= soglia. H0/H-20 dal NWP, mai inventate. VIL_cold = 3.44e-6 * "
    "somma_h Z_lin^(4/7) * dh (Greene & Clark 1972), dh = 1000 m (passo reale "
    "CAPPI DPC). Discretizzazione DICHIARATA: ogni livello CAPPI dentro lo "
    "strato rappresenta 1 km; se H0/H-20 non coincidono con una quota CAPPI il "
    "bordo dello strato resta non campionato (vedi sampled_fraction)."
)

TREND_METHOD = ("differenza fra il V_cold della struttura nel run precedente "
                "e quello del run corrente, divisa per i minuti REALI fra i due "
                "last_seen; abbinamento per track_id se disponibile, altrimenti "
                "per posizione entro il raggio dichiarato.")
TREND_REFERENCE = (
    "V_cold_trend = (V_cold(t) - V_cold(t-1)) / minuti fra i due last_seen. "
    "Differenza fra strutture abbinate (track_id o posizione): non e' una "
    "previsione e non e' una probabilita'."
)


def _field(value, source, reference, null_reason=None, **extra):
    """Campo pubblicato con value/null_reason/source/reference."""
    if isinstance(value, float) and not math.isfinite(value):
        value = None
        null_reason = null_reason or "not_finite"
    if value is None and not null_reason:
        raise ValueError("v_cold_field_null_without_reason")
    out = {"value": value, "null_reason": null_reason,
           "source": source, "reference": reference}
    out.update(extra)
    return out


def _as_grid(value):
    """ndarray 2D oppure None (accetta scalari per i test)."""
    if value is None:
        return None
    try:
        import numpy as np
    except Exception:                                   # pragma: no cover
        return None
    arr = np.asarray(value, dtype="float64")
    return arr if arr.ndim == 2 else None


def _level_mask(grid):
    """(in_copertura, con_eco) secondo le sentinelle DPC."""
    import numpy as np
    g = np.asarray(grid, dtype="float64")
    finite = np.isfinite(g)
    out_of_cov = finite & (np.abs(g - DPC_NODATA_OUT_OF_COVERAGE) <= 1e-6)
    no_echo = finite & (np.abs(g - DPC_NODATA_NO_ECHO) <= 1e-6)
    in_cov = finite & (~out_of_cov)
    echo = in_cov & (~no_echo)
    return in_cov, echo


def _normalise_levels(levels):
    """[(quota_km, griglia)] ordinati; None/None-grid esclusi."""
    if isinstance(levels, dict):
        pairs = sorted(((float(k), v) for k, v in levels.items()),
                       key=lambda t: t[0])
    else:
        pairs = sorted(((float(h), v) for h, v in (levels or [])),
                       key=lambda t: t[0])
    return [(h, g) for h, g in pairs if g is not None]


def _all_null(reason, n, levels, h0_km, h20_km, h0_source, h20_source,
              slot_iso, slot_offset_s, extra=None):
    """Blocco V_cold null con motivo esplicito su OGNI campo."""
    base = {
        "schema": V_COLD_SCHEMA,
        "source": V_COLD_SOURCE,
        "reference": V_COLD_REFERENCE,
        "null_reason": reason,
        "h0_km": _field(h0_km, h0_source or V_COLD_SOURCE, V_COLD_REFERENCE,
                        null_reason=None if h0_km is not None
                        else "thermal_levels_missing"),
        "h_minus20_km": _field(h20_km, h20_source or V_COLD_SOURCE,
                               V_COLD_REFERENCE,
                               null_reason=None if h20_km is not None
                               else "thermal_levels_missing"),
        "levels_in_layer": [],
        "levels_in_layer_count": 0,
        "cappi_levels": int(n),
        "cappi_levels_available_km": [round(float(h), 3) for h, _g in levels],
        "slot_iso": slot_iso,
        "slot_offset_s": slot_offset_s,
    }
    for name in ("v_cold_40_km3", "v_cold_45_km3", "vil_cold_kg_m2"):
        base[name] = _field(None, V_COLD_SOURCE, V_COLD_REFERENCE,
                            null_reason=reason)
    if extra:
        base.update(extra)
    return base


def compute_v_cold(levels, h0_km=None, h20_km=None, mask=None,
                   h0_source=None, h20_source=None, dh_m=V_COLD_DH_M,
                   thresholds=V_COLD_THRESHOLDS_DBZ,
                   min_levels=V_COLD_MIN_CAPPI_LEVELS,
                   slot_iso=None, slot_offset_s=None,
                   max_cappi_km=V_COLD_MAX_CAPPI_KM):
    """V_cold (km3) e VIL_cold (kg/m2) nello strato [H0, H-20].

    `levels`: {quota_km: griglia_dBZ} oppure [(quota_km, griglia)] (griglie
    allineate, sentinelle DPC -9999/-9998). `mask`: footprint della CELLA
    (stessa forma delle griglie); fuori maschera i pixel valgono -9999.

    Ritorna SEMPRE un dict serializzabile con:
      - `v_cold_40_km3`, `v_cold_45_km3`, `vil_cold_kg_m2` (campi con value,
        null_reason, source, reference);
      - `h0_km`, `h_minus20_km` (campi con la FONTE della quota);
      - `levels_in_layer` (quali dei CAPPI cadono nello strato),
        `levels_in_layer_count`, `layer_thickness_km`, `sampled_thickness_km`,
        `sampled_fraction`, `layer_truncated_below_km`, `layer_truncated_above_km`;
      - `pixels_ge_40`, `pixels_ge_45`, `pixels_in_coverage`,
        `echo_pixels`, `levels_with_coverage`, `partial_coverage_pixels`;
      - `null_reason` (motivo a livello di blocco, None se calcolato).
    """
    import numpy as np

    levels = _normalise_levels(levels)
    n = len(levels)

    try:
        h0 = None if h0_km is None else float(h0_km)
        h20 = None if h20_km is None else float(h20_km)
    except (TypeError, ValueError):
        h0 = h20 = None

    # --- gate nell'ordine del contratto (prima i dati, poi le quote) -------
    if n < int(min_levels):
        return _all_null("cappi_levels_lt_{}".format(int(min_levels)),
                         n, levels, h0, h20, h0_source, h20_source,
                         slot_iso, slot_offset_s)
    if h0 is None or h20 is None:
        return _all_null("thermal_levels_missing", n, levels, h0, h20,
                         h0_source, h20_source, slot_iso, slot_offset_s)
    if (not (math.isfinite(h0) and math.isfinite(h20)) or h0 < 0.0
            or h20 <= h0):
        return _all_null("thermal_levels_invalid", n, levels, h0, h20,
                         h0_source, h20_source, slot_iso, slot_offset_s)
    if h0 > float(max_cappi_km):
        return _all_null("h0_above_{}km".format(int(max_cappi_km)),
                         n, levels, h0, h20, h0_source, h20_source,
                         slot_iso, slot_offset_s)

    # --- geometria dello strato e livelli che lo campionano ----------------
    layer = [(h, g) for h, g in levels
             if h0 - 1e-9 <= h <= h20 + 1e-9]
    if not layer:
        return _all_null("no_levels_in_mixed_layer", n, levels, h0, h20,
                         h0_source, h20_source, slot_iso, slot_offset_s)

    # --- griglie allineate -------------------------------------------------
    shape = None
    grids = []
    for h, g in layer:
        arr = _as_grid(g)
        if arr is None:
            arr = np.asarray([[float(g)]], dtype="float64")
        if shape is None:
            shape = arr.shape
        elif arr.shape != shape:
            return _all_null("cappi_grid_mismatch", n, levels, h0, h20,
                             h0_source, h20_source, slot_iso, slot_offset_s)
        grids.append((float(h), arr))

    region = np.ones(shape, dtype=bool)
    coverage_region = "window"
    if mask is not None:
        m = np.asarray(mask, dtype=bool)
        if m.shape == shape:
            region = m
            coverage_region = "cell_mask"

    dh_km = float(dh_m) / 1000.0
    cell_area_km2 = 1.0          # griglia CAPPI DPC a 1 km
    thresholds = tuple(float(t) for t in thresholds)

    # --- V_cold: somma_h N_h * area * dh ----------------------------------
    v_totals = {t: 0.0 for t in thresholds}
    px_totals = {t: 0 for t in thresholds}
    per_level = []
    n_cov_col = np.zeros(shape, dtype="int16")
    vil_terms = np.zeros(shape, dtype="float64")
    cov_pixels_total = 0
    echo_pixels_total = 0
    levels_with_coverage = []
    for h, g in grids:
        cov, echo = _level_mask(g)
        cov = cov & region
        echo = echo & region
        n_cov_col += cov.astype("int16")
        cov_px = int(cov.sum())
        echo_px = int(echo.sum())
        cov_pixels_total += cov_px
        echo_pixels_total += echo_px
        if cov_px > 0:
            levels_with_coverage.append(round(float(h), 3))
        row = {"h_km": round(float(h), 3), "pixels_in_coverage": cov_px,
               "echo_pixels": echo_px}
        for t in thresholds:
            hits = int((cov & (g >= t)).sum())
            v_totals[t] += hits * cell_area_km2 * dh_km
            px_totals[t] += hits
            row["pixels_ge_{}".format(int(t))] = hits
        per_level.append(row)
        # VIL: solo dove c'e' copertura; -9998 -> 0 (nessun eco), non NaN.
        z_dbz = np.where(echo, g, 0.0)
        with np.errstate(under="ignore", invalid="ignore", over="ignore"):
            z_lin = np.power(10.0, z_dbz / 10.0)
            term = np.power(z_lin, VIL_EXPONENT)
        vil_terms += np.where(echo, term, 0.0)

    if cov_pixels_total == 0:
        # La geometria dello strato e' un'informazione VALIDA anche quando il
        # footprint non ha copertura radar: si pubblica (non si azzera).
        _heights = [round(float(h), 3) for h, _g in grids]
        _thickness = h20 - h0
        return _all_null(
            "no_cappi_coverage_in_window", n, levels, h0, h20,
            h0_source, h20_source, slot_iso, slot_offset_s,
            extra={"coverage_region": coverage_region,
                   "window_pixels": int(region.sum()),
                   "levels_in_layer": _heights,
                   "levels_in_layer_count": len(_heights),
                   "layer_thickness_km": round(_thickness, 4),
                   "sampled_thickness_km": round(len(_heights) * dh_km, 4),
                   "sampled_fraction": (None if _thickness <= 0 else
                                        round(min(1.0,
                                                  len(_heights) * dh_km
                                                  / _thickness), 4)),
                   "layer_truncated_below_km": round(
                       max(0.0, min(_heights) - h0), 4),
                   "layer_truncated_above_km": round(
                       max(0.0, h20 - max(_heights)), 4),
                   "levels_with_coverage": [],
                   "pixels_in_coverage": 0,
                   "echo_pixels": 0,
                   "per_level": [{"h_km": round(float(h), 3),
                                  "pixels_in_coverage": 0,
                                  "echo_pixels": 0}
                                 for h, _g in grids]})

    # --- VIL_cold per colonna (kg/m2) -------------------------------------
    vil_col = np.where(n_cov_col > 0,
                       VIL_COEFF * vil_terms * float(dh_m), np.nan)
    finite = np.isfinite(vil_col)
    vil_max = float(np.nanmax(vil_col)) if finite.any() else None
    vil_mean = float(np.nanmean(vil_col)) if finite.any() else None
    partial = int(((n_cov_col > 0) & (n_cov_col < len(grids))).sum())

    layer_thickness = h20 - h0
    sampled_thickness = len(grids) * dh_km
    sampled_fraction = (min(1.0, sampled_thickness / layer_thickness)
                        if layer_thickness > 0 else None)
    truncated_below = max(0.0, min(h for h, _g in grids) - h0)
    truncated_above = max(0.0, h20 - max(h for h, _g in grids))

    out = {
        "schema": V_COLD_SCHEMA,
        "source": V_COLD_SOURCE,
        "reference": V_COLD_REFERENCE,
        "null_reason": None,
        "h0_km": _field(h0, h0_source or V_COLD_SOURCE, V_COLD_REFERENCE),
        "h_minus20_km": _field(h20, h20_source or V_COLD_SOURCE,
                               V_COLD_REFERENCE),
        "levels_in_layer": [round(float(h), 3) for h, _g in grids],
        "levels_in_layer_count": len(grids),
        "levels_with_coverage": levels_with_coverage,
        "layer_thickness_km": round(layer_thickness, 4),
        "sampled_thickness_km": round(sampled_thickness, 4),
        "sampled_fraction": (None if sampled_fraction is None
                             else round(sampled_fraction, 4)),
        "layer_truncated_below_km": round(truncated_below, 4),
        "layer_truncated_above_km": round(truncated_above, 4),
        "cappi_levels": int(n),
        "cappi_levels_available_km": [round(float(h), 3) for h, _g in levels],
        "dh_m": float(dh_m),
        "cell_area_km2": cell_area_km2,
        "coverage_region": coverage_region,
        "window_pixels": int(region.sum()),
        "pixels_in_coverage": int(cov_pixels_total),
        "echo_pixels": int(echo_pixels_total),
        "partial_coverage_pixels": partial,
        "per_level": per_level,
        "slot_iso": slot_iso,
        "slot_offset_s": slot_offset_s,
        "slots": (None if slot_offset_s is None
                  else bool(int(slot_offset_s) != 0)),
    }
    for t in thresholds:
        name = "v_cold_{}_km3".format(int(t))
        out[name] = _field(
            float(v_totals[t]), V_COLD_SOURCE, V_COLD_REFERENCE,
            threshold_dbz=float(t), unit="km3",
            pixels_ge=int(px_totals[t]),
            levels_in_layer=[round(float(h), 3) for h, _g in grids],
            dh_m=float(dh_m), cell_area_km2=cell_area_km2,
            coverage_region=coverage_region,
            partial_coverage=bool(partial > 0),
            slot_iso=slot_iso, slot_offset_s=slot_offset_s)
    out["vil_cold_kg_m2"] = _field(
        vil_max, V_COLD_SOURCE, V_COLD_REFERENCE, unit="kg/m2",
        max_kg_m2=vil_max, mean_kg_m2=(None if vil_mean is None
                                       else round(vil_mean, 4)),
        pixels=int(finite.sum()),
        formula="3.44e-6 * sum_h Z_lin^(4/7) * dh",
        dh_m=float(dh_m),
        levels_in_layer=[round(float(h), 3) for h, _g in grids],
        partial_coverage=bool(partial > 0),
        coverage_region=coverage_region,
        slot_iso=slot_iso, slot_offset_s=slot_offset_s)
    return out


# ---------------------------------------------------------------------------
# Tendenze fra run (V_cold_trend_km3_min)
# ---------------------------------------------------------------------------
def _parse_iso(value):
    """datetime UTC da ISO8601 (accetta 'Z'); None se non interpretabile."""
    import datetime as _dt
    if not isinstance(value, str) or len(value) < 19:
        return None
    try:
        base = value[:19].replace(" ", "T")
        return _dt.datetime.strptime(base, "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=_dt.timezone.utc)
    except ValueError:
        return None


def _position(record):
    for key in ("position", "last_observed_position", "centroid_lonlat"):
        pos = (record or {}).get(key)
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            try:
                return float(pos[0]), float(pos[1])
            except (TypeError, ValueError):
                continue
    return None


def _record_time(record):
    for key in ("last_seen", "last_observed", "generated_at"):
        dt = _parse_iso((record or {}).get(key))
        if dt is not None:
            return dt
    return None


def haversine_km(lon1, lat1, lon2, lat2):
    """Distanza sferica (km), raggio 6371.0088 km."""
    try:
        lon1, lat1, lon2, lat2 = (float(lon1), float(lat1),
                                  float(lon2), float(lat2))
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (lon1, lat1, lon2, lat2)):
        return None
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = (math.sin(dp / 2.0) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2)
    return 6371.0088 * 2.0 * math.asin(min(1.0, math.sqrt(a)))


def _vc_value(record, name="v_cold_40_km3"):
    block = (record or {}).get("v_cold") or {}
    field = block.get(name) if isinstance(block, dict) else None
    if isinstance(field, dict):
        return field.get("value"), field.get("null_reason")
    value = (record or {}).get(name)
    return (value if isinstance(value, (int, float)) and not isinstance(value, bool)
            else None), (None if value is not None else "v_cold_missing")


def match_previous_structure(current, previous_structures,
                             max_distance_km=30.0, max_age_min=30.0):
    """Struttura del run precedente che corrisponde a `current`.

    Preferenza: stesso `track_id`+`track_type`, poi distanza minima. Richiede
    0 < (t_cur - t_prev) <= max_age_min e distanza <= max_distance_km.
    Ritorna {"record": dict|None, "distance_km", "window_min", "null_reason"}.
    """
    cur_pos = _position(current)
    cur_t = _record_time(current)
    if cur_pos is None:
        return {"record": None, "distance_km": None, "window_min": None,
                "null_reason": "current_position_missing"}
    if cur_t is None:
        return {"record": None, "distance_km": None, "window_min": None,
                "null_reason": "current_time_missing"}
    if not previous_structures:
        return {"record": None, "distance_km": None, "window_min": None,
                "null_reason": "previous_structures_unavailable"}

    cur_id = current.get("track_id")
    cur_type = current.get("track_type")
    best = None
    for rec in previous_structures:
        prev_pos = _position(rec)
        prev_t = _record_time(rec)
        if prev_pos is None or prev_t is None:
            continue
        gap_min = (cur_t - prev_t).total_seconds() / 60.0
        if not (0.0 < gap_min <= float(max_age_min)):
            continue
        dist = haversine_km(cur_pos[0], cur_pos[1],
                            prev_pos[0], prev_pos[1])
        if dist is None or dist > float(max_distance_km):
            continue
        same = (cur_id is not None and rec.get("track_id") == cur_id
                and rec.get("track_type") == cur_type)
        score = (0 if same else 1, dist, gap_min)
        if best is None or score < best[0]:
            best = (score, rec, dist, gap_min)
    if best is None:
        return {"record": None, "distance_km": None, "window_min": None,
                "null_reason": "no_previous_structure_within_radius",
                "max_distance_km": float(max_distance_km),
                "max_age_min": float(max_age_min)}
    return {"record": best[1], "distance_km": round(float(best[2]), 3),
            "window_min": round(float(best[3]), 3), "null_reason": None,
            "same_track_id": bool(best[0][0] == 0)}


def trend_field(current_value, previous_value, window_min,
                from_slot=None, to_slot=None, current_reason=None,
                previous_reason=None, unit="km3/min"):
    """Campo `v_cold_trend_km3_min` con motivo esplicito se non calcolabile."""
    if current_value is None:
        reason = "current_v_cold_missing"
        if current_reason:
            reason = "{}:{}".format(reason, current_reason)
        return _field(None, V_COLD_SOURCE, TREND_REFERENCE,
                      null_reason=reason, unit=unit, method=TREND_METHOD,
                      window_min=None, from_value=previous_value,
                      to_value=None, from_slot=from_slot, to_slot=to_slot)
    if previous_value is None:
        reason = "previous_v_cold_missing"
        if previous_reason:
            reason = "{}:{}".format(reason, previous_reason)
        return _field(None, V_COLD_SOURCE, TREND_REFERENCE,
                      null_reason=reason, unit=unit, method=TREND_METHOD,
                      window_min=None, from_value=None, to_value=current_value,
                      from_slot=from_slot, to_slot=to_slot)
    try:
        window = float(window_min)
    except (TypeError, ValueError):
        return _field(None, V_COLD_SOURCE, TREND_REFERENCE,
                      null_reason="window_missing", unit=unit,
                      method=TREND_METHOD, from_value=previous_value,
                      to_value=current_value, from_slot=from_slot,
                      to_slot=to_slot)
    if not math.isfinite(window) or window <= 0.0:
        return _field(None, V_COLD_SOURCE, TREND_REFERENCE,
                      null_reason="non_positive_window", unit=unit,
                      method=TREND_METHOD, window_min=window,
                      from_value=previous_value, to_value=current_value,
                      from_slot=from_slot, to_slot=to_slot)
    value = (float(current_value) - float(previous_value)) / window
    return _field(value, V_COLD_SOURCE, TREND_REFERENCE, unit=unit,
                  method=TREND_METHOD, window_min=round(window, 3),
                  from_value=previous_value, to_value=current_value,
                  from_slot=from_slot, to_slot=to_slot)


def attach_trends(structures, previous_payload,
                  max_distance_km=30.0, max_age_min=30.0,
                  previous_unavailable_reason=None):
    """Aggiunge `v_cold_trend_km3_min` a ogni struttura (e al blocco v_cold).

    `previous_payload` e' il `convective_structures.json` del run precedente
    (letto PRIMA che l'output lo sovrascriva). Se None, il trend e' null con
    `previous_unavailable_reason` (default `previous_structures_unavailable`),
    mai 0. Ritorna un riepilogo verificabile (nessun dato raw).
    """
    previous = []
    if isinstance(previous_payload, dict):
        previous = previous_payload.get("structures") or []
    structures = list(structures or [])
    summary = {"structures_total": len(structures),
               "previous_structures": len(previous),
               "present": 0, "null_reasons": {}}
    for rec in structures:
        vc = rec.get("v_cold")
        if not isinstance(vc, dict):
            vc = {}
            rec["v_cold"] = vc
        cur_val, cur_reason = _vc_value(rec)
        match = match_previous_structure(
            rec, previous, max_distance_km=max_distance_km,
            max_age_min=max_age_min)
        if match["record"] is None:
            reason = match["null_reason"]
            if reason == "previous_structures_unavailable" \
                    and previous_unavailable_reason:
                reason = previous_unavailable_reason
            trend = trend_field(
                cur_val, None, None, to_slot=rec.get("last_seen"),
                current_reason=cur_reason)
            # il motivo del match e' piu' specifico di "previous missing"
            trend["null_reason"] = reason
            trend["from_slot"] = None
        else:
            prev_val, prev_reason = _vc_value(match["record"])
            trend = trend_field(
                cur_val, prev_val, match["window_min"],
                from_slot=match["record"].get("last_seen"),
                to_slot=rec.get("last_seen"),
                current_reason=cur_reason, previous_reason=prev_reason)
            trend["match_distance_km"] = match["distance_km"]
            trend["same_track_id"] = match.get("same_track_id")
        rec["v_cold_trend_km3_min"] = trend
        vc["v_cold_trend_km3_min"] = trend
        if trend.get("value") is not None:
            summary["present"] += 1
        else:
            key = trend.get("null_reason") or "missing"
            summary["null_reasons"][key] = \
                summary["null_reasons"].get(key, 0) + 1
    return summary


def flatten(block):
    """Campi scalari per il livello superiore del record struttura.

    Il blocco completo resta in `structure["v_cold"]`; questi sono i campi
    richiesti esplicitamente in `convective_structures.json`.
    """
    block = block if isinstance(block, dict) else {}

    def value(name):
        field = block.get(name)
        return field.get("value") if isinstance(field, dict) else None

    return {
        "v_cold_40_km3": value("v_cold_40_km3"),
        "v_cold_45_km3": value("v_cold_45_km3"),
        "vil_cold_kg_m2": value("vil_cold_kg_m2"),
        "h0_km": value("h0_km"),
        "h_minus20_km": value("h_minus20_km"),
        "levels_in_layer": list(block.get("levels_in_layer") or []),
        "v_cold_null_reason": block.get("null_reason"),
        "v_cold_source": block.get("source"),
    }
