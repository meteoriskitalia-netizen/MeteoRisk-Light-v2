#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Profilo verticale neve e classificazione della fase (Intervento 10, sez. 10).

Modulo PURO (solo standard library): costruisce il profilo verticale
T / Td / RH / Tw dai dati che il repository ha davvero e classifica la fase
della precipitazione con criteri dichiarati, senza inventare livelli ne'
dichiarare certa una fase che il profilo non sostiene.

Dati realmente disponibili (misurati dall'audit ``snow_profile_audit.py``)
---------------------------------------------------------------------------
* ``data/latest/meteorisk-points.json`` (306 punti, 72 h, modelli
  ``best_match`` e ``ecmwf_ifs``):
  - superficie: ``temperature_2m``, ``relativehumidity_2m``,
    ``dew_point_2m``, ``pressure_msl``, ``precipitation``,
    ``snowfall_water_equivalent``, ``freezing_level_height``;
  - ``best_match``: T a **850 / 700 / 500 hPa**; Td e RH a **850 / 700 hPa**;
    geopotenziale a **850 / 700 / 500 hPa** (quote geopotenziali in m);
  - ``ecmwf_ifs``: **nessun** livello di pressione, niente
    ``freezing_level_height`` (campi tutti ``null``: 0/22.032).
* I frame ``.om`` delle mappe FM2 (``forecast_v2_engine.py``) portano in piu'
  ``temperature_850hPa``, ``temperature_500hPa``, ``relative_humidity_850hPa``,
  ``relative_humidity_700hPa``, ``geopotential_height_1000/850/500hPa``: un
  livello di temperatura in meno dei punti (manca 700 hPa).
* Il radar ``snow_estimate.py`` ha solo T e RH a ~2 m (TEMP DPC + IDW dei
  punti): nessun profilo verticale.
* ``snow_metar.json`` (METAR/SPECI) e' l'unica OSSERVAZIONE diretta di fase.

Cosa NON fa questo modulo
-------------------------
* Non interpola livelli che non esistono: se un livello manca o e' sotto il
  suolo (quota <= elevazione + 2 m) viene scartato, non stimato.
* Non distingue neve granulosa (ice pellets) da gelicidio (freezing rain):
  con 3 livelli sopra il suolo non e' classificabile in modo appropriato;
  il caso finisce in ``uncertain`` con motivo ``warm_nose_aloft``.
* Non usa i codici meteo del modello (``weathercode``) come prova di fase:
  possono contraddire SWE/precip (misurato dall'audit: 106 ore con codice
  neve e SWE = 0 nel solo ``best_match``).

Formule
-------
* Tw = Stull 2011 (J. Appl. Meteorol. Climatol. 50, 2267-2269), valida per
  RH 5-99 % e T -20..+50 C a ~1013 hPa; qui e' applicata anche ai livelli di
  pressione come approssimazione dichiarata (errore dovuto alla pressione
  non corretto: vedi ``docs/PRECIPITATION_PHASE_METHOD.md``).
* RH da T e Td: Magnus 17.625 / 243.04 (stessa coppia di
  ``radar_engine/snow_estimate.py`` e ``stations/fetch_snow_metar.py``).
* Quota geometrica dal geopotenziale: H = R*G / (1.00122*R - G),
  R = 6.371.000 m (stessa formula di ``geoToMetres`` nel client).

Soglie di fase (letteratura, NON calibrate sull'Italia)
-------------------------------------------------------
* Tw <= 0,5 C  -> banda neve
* 0,5 < Tw <= 1,5 C -> banda mista
* Tw > 1,5 C  -> banda pioggia
Sono le stesse soglie di ``radar_engine/snow_estimate.py`` (NWS WR TA1901
snow level Tw 0,5 C; Casellas et al. 2021; You et al. 2021).

Classi di fase
--------------
* ``none``      : nessuna precipitazione (precip <= 0 o assente).
* ``snow``      : banda neve, nessun warm nose, profilo disponibile
                  (``certainty="profile_consistent"``) oppure profilo assente
                  (``certainty="provisional"``, solo superficie).
* ``mixed``     : banda mista (0,5 < Tw <= 1,5 C).
* ``rain``      : banda pioggia (Tw > 1,5 C).
* ``uncertain`` : prove contraddittorie o insufficienti:
                  - ``warm_nose_aloft``: banda neve ma strato T > 0 sopra uno
                    strato T <= 0 (rifusione/rigelo non distinguibili);
                  - ``model_phase_conflict``: il criterio di superficie dice
                    neve/mista ma la fase del modello (snow_fraction < 0,5)
                    dice liquido, oppure dice pioggia ma il modello da'
                    snow_fraction >= 0,5 con SWE > 0;
                  - ``surface_humidity_missing``: manca RH/Td -> niente Tw;
                  - ``precipitation_missing``: manca la precipitazione.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

TOOL_VERSION = "1.0.0"

# Livelli di pressione con temperatura nei punti del repository.
STANDARD_LEVELS_HPA = (850, 700, 500)

# Soglie Tw (letteratura, non calibrate sull'Italia; stesse di snow_estimate.py).
SNOW_TW_MAX_C = 0.5
MIXED_TW_MAX_C = 1.5

# Stull 2011: range di validita' dichiarato dal paper.
STULL_RH_RANGE = (5.0, 99.0)
STULL_T_RANGE = (-20.0, 50.0)

# Magnus (stessa coppia di snow_estimate.py).
MAGNUS_A = 17.625
MAGNUS_B = 243.04

# Geopotenziale -> quota geometrica (stessa formula del client geoToMetres).
EARTH_RADIUS_M = 6371000.0
GEO_RATIO = 1.00122

# Soglia snow_fraction per la fase nevosa del modello (engine/renderer).
MODEL_SNOW_FRACTION_THRESHOLD = 0.5

PHASES = ("none", "snow", "rain", "mixed", "uncertain")
CERTAINTIES = ("profile_consistent", "tw_band", "provisional", "uncertain")
UNCERTAIN_REASONS = (
    "warm_nose_aloft",
    "model_phase_conflict",
    "surface_humidity_missing",
    "surface_temperature_missing",
    "precipitation_missing",
)


# --------------------------------------------------------------------------- #
# Fisica
# --------------------------------------------------------------------------- #
def stull_wet_bulb(t_c, rh_pct):
    """Temperatura di bulbo umido (Stull 2011), scalare.

    T in C, RH in %; RH limitata a [0, 100]. ``None`` se T o RH mancano.
    """
    if t_c is None or rh_pct is None:
        return None
    try:
        t = float(t_c)
        rh = float(rh_pct)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(t) and math.isfinite(rh)):
        return None
    rh = min(100.0, max(0.0, rh))
    return (t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
            + math.atan(t + rh) - math.atan(rh - 1.676331)
            + 0.00391838 * (rh ** 1.5) * math.atan(0.023101 * rh)
            - 4.686035)


def stull_in_range(t_c, rh_pct):
    """True se (T, RH) cadono nel range di validita' dichiarato di Stull 2011."""
    if t_c is None or rh_pct is None:
        return False
    return (STULL_RH_RANGE[0] <= float(rh_pct) <= STULL_RH_RANGE[1]
            and STULL_T_RANGE[0] <= float(t_c) <= STULL_T_RANGE[1])


def saturation_vapor_pressure_hpa(t_c):
    """Pressione di saturazione (Magnus 6.112 hPa, 17.625, 243.04)."""
    t = float(t_c)
    return 6.112 * math.exp(MAGNUS_A * t / (MAGNUS_B + t))


def relative_humidity_from_dewpoint(t_c, td_c):
    """RH % da T e Td con Magnus 17.625/243.04 (stessa coppia di snow_estimate)."""
    if t_c is None or td_c is None:
        return None
    t = float(t_c)
    td = float(td_c)
    es_td = math.exp(MAGNUS_A * td / (MAGNUS_B + td))
    es_t = math.exp(MAGNUS_A * t / (MAGNUS_B + t))
    rh = 100.0 * es_td / max(es_t, 1e-12)
    return min(100.0, max(0.0, rh))


def dew_point_from_rh(t_c, rh_pct):
    """Td (C) da T e RH (inversa di Magnus 17.625/243.04). None se manca."""
    if t_c is None or rh_pct is None:
        return None
    t = float(t_c)
    rh = float(rh_pct)
    if not (math.isfinite(t) and math.isfinite(rh)):
        return None
    if rh <= 0.0:
        return None
    rh = min(100.0, rh)
    gamma = math.log(rh / 100.0) + MAGNUS_A * t / (MAGNUS_B + t)
    return MAGNUS_B * gamma / (MAGNUS_A - gamma)


def geopotential_to_geometric_m(gph_m):
    """Quota geometrica ASL (m) da quota geopotenziale (m).

    H = R*G / (1.00122*R - G), R = 6.371.000 m: stessa formula di
    ``geoToMetres`` nel client (``mri-light-*.html``).
    """
    if gph_m is None:
        return None
    g = float(gph_m)
    if not math.isfinite(g) or g <= 0.0:
        return None
    den = GEO_RATIO * EARTH_RADIUS_M - g
    if den <= 0.0:
        return None
    return EARTH_RADIUS_M * g / den


# --------------------------------------------------------------------------- #
# Profilo verticale
# --------------------------------------------------------------------------- #
def build_vertical_profile(surface, levels):
    """Costruisce il profilo verticale ordinato per quota.

    ``surface``: dict con ``elevation_m``, ``temperature_2m``,
    ``relative_humidity_2m``, ``dew_point_2m``, ``pressure_msl``.
    ``levels``: dict ``{hPa: {"temperature_c", "dew_point_c",
    "relative_humidity_pct", "geopotential_height_m"}}``.

    Ritorna una lista di nodi (dict) ordinata per ``height_m`` crescente:
      - nodo superficie: ``source="surface"``, ``height_m = elevation + 2``
        (altezza standard dello schermo termometrico a 2 m);
      - nodi di pressione: ``source="<hPa>hPa"``, quota geometrica da
        geopotenziale; scartati se la quota e' <= altezza del nodo
        superficie (livello sotto il suolo / coincidente col suolo: NON si
        estrapola).
    Ogni nodo porta ``temperature_c``, ``dew_point_c``,
    ``relative_humidity_pct``, ``wet_bulb_c``, ``tw_in_stull_range``,
    ``pressure_hpa``. Un nodo senza temperatura NON entra nel profilo
    (richiesto per qualunque uso verticale). Td/RH mancanti restano ``None``
    e Tw = ``None``.
    """
    surface = surface or {}
    elev = surface.get("elevation_m")
    if elev is None:
        elev = 0.0
    h_sfc = float(elev) + 2.0
    nodes = []

    t2 = surface.get("temperature_2m")
    td2 = surface.get("dew_point_2m")
    rh2 = surface.get("relative_humidity_2m")
    if rh2 is None and t2 is not None and td2 is not None:
        rh2 = relative_humidity_from_dewpoint(t2, td2)
    if td2 is None and t2 is not None and rh2 is not None:
        td2 = dew_point_from_rh(t2, rh2)
    tw2 = stull_wet_bulb(t2, rh2)
    if t2 is not None:
        nodes.append({
            "source": "surface",
            "pressure_hpa": surface.get("pressure_msl"),
            "height_m": round(h_sfc, 1),
            "temperature_c": round(float(t2), 3),
            "dew_point_c": None if td2 is None else round(float(td2), 3),
            "relative_humidity_pct": None if rh2 is None else round(float(rh2), 2),
            "wet_bulb_c": None if tw2 is None else round(tw2, 3),
            "tw_in_stull_range": stull_in_range(t2, rh2),
            "is_surface": True,
        })

    for pl in sorted((levels or {}).keys()):
        lv = levels[pl] or {}
        t = lv.get("temperature_c")
        if t is None:
            continue
        z_g = lv.get("geopotential_height_m")
        if z_g is None:
            continue
        h = geopotential_to_geometric_m(z_g)
        if h is None:
            continue
        if h <= h_sfc:
            continue  # livello sotto il suolo / sul suolo: non si usa
        td = lv.get("dew_point_c")
        rh = lv.get("relative_humidity_pct")
        if rh is None and td is not None:
            rh = relative_humidity_from_dewpoint(t, td)
        if td is None and rh is not None:
            td = dew_point_from_rh(t, rh)
        tw = stull_wet_bulb(t, rh)
        nodes.append({
            "source": "%dhPa" % int(pl),
            "pressure_hpa": int(pl),
            "height_m": round(float(h), 1),
            "temperature_c": round(float(t), 3),
            "dew_point_c": None if td is None else round(float(td), 3),
            "relative_humidity_pct": None if rh is None else round(float(rh), 2),
            "wet_bulb_c": None if tw is None else round(tw, 3),
            "tw_in_stull_range": stull_in_range(t, rh),
            "is_surface": False,
        })

    nodes.sort(key=lambda n: n["height_m"])
    return nodes


def _interp_zero_crossing(h1, t1, h2, t2):
    """Quota della isoterma 0 C fra due nodi (interpolazione lineare in quota)."""
    if t1 is None or t2 is None:
        return None
    if h2 <= h1:
        return None
    if t1 == t2:
        return None
    if (t1 > 0.0) == (t2 > 0.0) and not (t2 == 0.0 and t1 > 0.0):
        return None
    f = (0.0 - t1) / (t2 - t1)
    if f < -1e-9 or f > 1.0 + 1e-9:
        return None
    return h1 + f * (h2 - h1)


def find_zero_crossings(nodes):
    """Tutte le quote dove la T lineare fra nodi adiacenti attraversa 0 C.

    Ritorna una lista di dict ``{height_m, from_c, to_c, direction}`` con
    ``direction="up_negative"`` se passando verso l'alto la T passa da
    >0 a <=0 (raffreddamento) e ``"up_positive"`` nel caso opposto.
    """
    out = []
    for i in range(len(nodes) - 1):
        a = nodes[i]
        b = nodes[i + 1]
        t1 = a.get("temperature_c")
        t2 = b.get("temperature_c")
        if t1 is None or t2 is None:
            continue
        h = _interp_zero_crossing(a["height_m"], t1, b["height_m"], t2)
        if h is None:
            continue
        if t1 > 0.0 and t2 <= 0.0:
            direction = "up_negative"
        elif t1 <= 0.0 and t2 > 0.0:
            direction = "up_positive"
        else:
            continue
        out.append({
            "height_m": round(h, 1),
            "from_c": t1,
            "to_c": t2,
            "direction": direction,
        })
    out.sort(key=lambda c: c["height_m"])
    return out


def freezing_level_m(nodes):
    """Quota dello zero termico: prima attraversata verso l'alto da >0 a <=0 C.

    E' la definizione operativa usata per confrontare il profilo con il campo
    ``freezing_level_height`` del modello (misurato dall'audit). ``None`` se
    il profilo non attraversa lo zero in salita (colonna tutta <=0 o tutta
    >0).
    """
    for c in find_zero_crossings(nodes):
        if c["direction"] == "up_negative":
            return c["height_m"]
    return None


def find_warm_layers(nodes):
    """Strati caldi (T > 0 C) sopra uno strato freddo (T <= 0 C).

    Un "warm nose" e' uno strato con T > 0 C che poggia, verso il basso, su
    almeno un nodo con T <= 0 C. Base e sommita' sono le quote delle isoterme
    0 C interpolate; se lo strato caldo arriva all'ultimo nodo del profilo,
    ``top_height_m`` e' ``None`` e ``thickness_m`` e' la parte nota
    (``thickness_partial=True``).

    Ritorna una lista di dict ``{base_height_m, top_height_m, thickness_m,
    thickness_partial, max_temperature_c, max_temperature_height_m,
    base_source, top_source}``.
    """
    out = []
    n = len(nodes)
    i = 1
    while i < n:
        t_i = nodes[i].get("temperature_c")
        if t_i is None:
            i += 1
            continue
        below = nodes[:i]
        cold_below = [x for x in below if x.get("temperature_c") is not None
                      and x["temperature_c"] <= 0.0]
        if t_i > 0.0 and cold_below:
            j = i
            while (j + 1 < n and nodes[j + 1].get("temperature_c") is not None
                   and nodes[j + 1]["temperature_c"] > 0.0):
                j += 1
            prev = nodes[i - 1]
            base = _interp_zero_crossing(prev["height_m"], prev["temperature_c"],
                                         nodes[i]["height_m"], t_i)
            if base is None:
                # nodo precedente gia' >0 con un nodo freddo piu' sotto: base
                # la quota dell'ultimo nodo <=0 prima del run caldo.
                cold_idx = max(k for k, x in enumerate(below)
                               if x.get("temperature_c") is not None
                               and x["temperature_c"] <= 0.0)
                base = below[cold_idx]["height_m"]
                base_src = below[cold_idx].get("source")
            else:
                base_src = "%s/%s" % (prev.get("source"), nodes[i].get("source"))
            top = None
            top_src = None
            if j + 1 < n:
                nxt = nodes[j + 1]
                if nxt.get("temperature_c") is not None:
                    top = _interp_zero_crossing(
                        nodes[j]["height_m"], nodes[j]["temperature_c"],
                        nxt["height_m"], nxt["temperature_c"])
                    if top is not None:
                        top_src = "%s/%s" % (nodes[j].get("source"),
                                             nxt.get("source"))
            warm_nodes = [x for x in nodes[i:j + 1]
                          if x.get("temperature_c") is not None]
            tmax_node = max(warm_nodes, key=lambda x: x["temperature_c"])
            if top is not None:
                thick = max(0.0, top - base)
                partial = False
            else:
                thick = max(0.0, nodes[j]["height_m"] - base)
                partial = True
            out.append({
                "base_height_m": round(float(base), 1),
                "top_height_m": None if top is None else round(float(top), 1),
                "thickness_m": round(float(thick), 1),
                "thickness_partial": partial,
                "max_temperature_c": float(tmax_node["temperature_c"]),
                "max_temperature_height_m": float(tmax_node["height_m"]),
                "base_source": base_src,
                "top_source": top_src,
            })
            i = j + 1
        else:
            i += 1
    return out


def profile_summary(nodes):
    """Sintesi del profilo: quote, zero crossing, warm layers, strato freddo."""
    crosses = find_zero_crossings(nodes)
    warm = find_warm_layers(nodes)
    sfc = nodes[0] if nodes else None
    aloft = [n for n in nodes if not n.get("is_surface")]
    fl = None
    for c in crosses:
        if c["direction"] == "up_negative":
            fl = c["height_m"]
            break
    # spessore dello strato freddo sotto il primo strato caldo (o fino in cima)
    cold_depth = None
    if sfc is not None:
        if warm:
            cold_depth = round(max(0.0, warm[0]["base_height_m"] - sfc["height_m"]), 1)
        elif aloft and aloft[-1]["temperature_c"] is not None:
            # nessuno strato caldo: la colonna resta <=0 fino all'ultimo nodo
            cold_depth = round(max(0.0, aloft[-1]["height_m"] - sfc["height_m"]), 1)
        elif sfc.get("temperature_c") is not None and sfc["temperature_c"] <= 0.0:
            cold_depth = 0.0
    return {
        "n_nodes": len(nodes),
        "n_aloft_nodes": len(aloft),
        "surface_height_m": None if sfc is None else sfc["height_m"],
        "top_height_m": None if not nodes else nodes[-1]["height_m"],
        "zero_crossings": crosses,
        "freezing_level_m": fl,
        "warm_layers": warm,
        "has_warm_nose": bool(warm),
        "cold_layer_depth_m": cold_depth,
    }


# --------------------------------------------------------------------------- #
# Fase della precipitazione
# --------------------------------------------------------------------------- #
def tw_band(tw_c):
    """Banda termica di fase dalla Tw di superficie (None -> None)."""
    if tw_c is None:
        return None
    if tw_c <= SNOW_TW_MAX_C:
        return "snow"
    if tw_c <= MIXED_TW_MAX_C:
        return "mixed"
    return "rain"


def model_snow_fraction(swe_mm, precip_mm):
    """snow_fraction = clip(SWE / precip, 0, 1); None se non calcolabile."""
    if swe_mm is None or precip_mm is None:
        return None
    try:
        swe = float(swe_mm)
        p = float(precip_mm)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(swe) and math.isfinite(p)) or p <= 0.0:
        return None
    return min(1.0, max(0.0, swe / p))


def classify_phase(nodes, precip_mm=None, swe_mm=None, snow_fraction=None):
    """Classifica la fase della precipitazione da profilo + dati del modello.

    Ritorna un dict:
      ``phase``            : none | snow | rain | mixed | uncertain
      ``certainty``        : profile_consistent | tw_band | provisional | uncertain
      ``reason``           : motivo leggibile (stringa con codici stabili)
      ``tw_surface_c``     : Tw di superficie (Stull) o None
      ``tw_band``          : snow | mixed | rain | None
      ``warm_nose``        : bool
      ``warm_layers``      : lista (da find_warm_layers)
      ``has_aloft_profile``: bool (>=1 nodo di pressione sopra il suolo)
      ``model_snow_fraction``: float o None
      ``model_phase``      : snow | liquid | None (da snow_fraction, soglia 0,5)
      ``conflict``         : bool
    """
    nodes = nodes or []
    sfc = next((n for n in nodes if n.get("is_surface")), None)
    aloft = [n for n in nodes if not n.get("is_surface")]
    warm_layers = find_warm_layers(nodes)
    warm_nose = bool(warm_layers)
    has_aloft = len(aloft) >= 1
    tw = None if sfc is None else sfc.get("wet_bulb_c")
    band = tw_band(tw)
    sf = snow_fraction
    if sf is None and precip_mm is not None and swe_mm is not None:
        sf = model_snow_fraction(swe_mm, precip_mm)
    model_phase = None
    if sf is not None:
        model_phase = "snow" if sf >= MODEL_SNOW_FRACTION_THRESHOLD else "liquid"
    elif swe_mm is not None and precip_mm is not None and precip_mm > 0.0:
        model_phase = "snow" if float(swe_mm) > 0.0 else "liquid"

    out = {
        "phase": "uncertain",
        "certainty": "uncertain",
        "reason": "",
        "tw_surface_c": tw,
        "tw_band": band,
        "warm_nose": warm_nose,
        "warm_layers": warm_layers,
        "has_aloft_profile": has_aloft,
        "model_snow_fraction": None if sf is None else round(float(sf), 4),
        "model_phase": model_phase,
        "conflict": False,
    }

    if precip_mm is None:
        out["reason"] = "precipitation_missing"
        return out
    try:
        p = float(precip_mm)
    except (TypeError, ValueError):
        out["reason"] = "precipitation_missing"
        return out
    if not math.isfinite(p) or p <= 0.0:
        out["phase"] = "none"
        out["certainty"] = "tw_band"
        out["reason"] = "no_precipitation"
        return out

    if sfc is None:
        out["reason"] = "surface_temperature_missing"
        return out
    if tw is None:
        out["reason"] = "surface_humidity_missing"
        return out

    if band == "snow":
        if warm_nose:
            out["reason"] = "warm_nose_aloft"
            return out
        if model_phase == "liquid":
            out["conflict"] = True
            out["reason"] = "model_phase_conflict"
            return out
        out["phase"] = "snow"
        if has_aloft:
            out["certainty"] = "profile_consistent"
            out["reason"] = "tw_le_0.5_no_warm_layer"
        else:
            out["certainty"] = "provisional"
            out["reason"] = "no_vertical_profile"
        return out

    if band == "mixed":
        # Banda mista: sia una fase solida sia una liquida del modello sono
        # compatibili con la miscela; non e' un conflitto.
        out["phase"] = "mixed"
        out["certainty"] = "provisional" if not has_aloft else "tw_band"
        out["reason"] = "tw_mixed_band"
        return out

    # band == "rain"
    if model_phase == "snow":
        out["conflict"] = True
        out["reason"] = "model_phase_conflict"
        return out
    out["phase"] = "rain"
    if has_aloft:
        out["certainty"] = "tw_band"
        out["reason"] = "tw_gt_1.5"
    else:
        out["certainty"] = "provisional"
        out["reason"] = "tw_gt_1.5_no_vertical_profile"
    return out


# --------------------------------------------------------------------------- #
# Lettura del dataset puntuale
# --------------------------------------------------------------------------- #
def profile_inputs_from_point_hour(point, hour, model="best_match"):
    """Estrae ``surface`` e ``levels`` da un punto/orario di meteorisk-points."""
    hm = ((point.get("models") or {}).get(model) or {}).get("hourly") or {}
    elevation = point.get("elevation")
    if elevation is None:
        elevation = 0.0

    def at(name, idx=hour):
        arr = hm.get(name)
        if not isinstance(arr, list) or idx >= len(arr):
            return None
        return arr[idx]

    surface = {
        "elevation_m": elevation,
        "temperature_2m": at("temperature_2m"),
        "relative_humidity_2m": at("relativehumidity_2m"),
        "dew_point_2m": at("dew_point_2m"),
        "pressure_msl": at("pressure_msl"),
        "precipitation_mm": at("precipitation"),
        "snowfall_water_equivalent_mm": at("snowfall_water_equivalent"),
        "freezing_level_height_m": at("freezing_level_height"),
        "weathercode": at("weathercode"),
    }
    levels = {}
    for pl in STANDARD_LEVELS_HPA:
        t = at("temperature_%dhPa" % pl)
        z = at("geopotential_height_%dhPa" % pl)
        td = at("dew_point_%dhPa" % pl)
        rh = at("relative_humidity_%dhPa" % pl)
        if t is None and z is None and td is None and rh is None:
            continue
        levels[pl] = {
            "temperature_c": t,
            "dew_point_c": td,
            "relative_humidity_pct": rh,
            "geopotential_height_m": z,
        }
    return surface, levels


def analyse_point_hour(point, hour, model="best_match"):
    """Profilo + sintesi + fase per un punto/orario del dataset."""
    surface, levels = profile_inputs_from_point_hour(point, hour, model=model)
    nodes = build_vertical_profile(surface, levels)
    summary = profile_summary(nodes)
    phase = classify_phase(
        nodes,
        precip_mm=surface.get("precipitation_mm"),
        swe_mm=surface.get("snowfall_water_equivalent_mm"),
    )
    return {
        "point_id": point.get("id"),
        "sigla": point.get("sigla"),
        "lat": point.get("lat"),
        "lon": point.get("lon"),
        "elevation_m": point.get("elevation"),
        "model": model,
        "hour": hour,
        "surface": surface,
        "levels": levels,
        "nodes": nodes,
        "profile": summary,
        "phase": phase,
    }


# --------------------------------------------------------------------------- #
# CLI: ispezione di un punto/orario
# --------------------------------------------------------------------------- #
def build_parser():
    p = argparse.ArgumentParser(
        description="Profilo verticale neve e fase (intervento 10, sezione 10)")
    p.add_argument("--points", default="data/latest/meteorisk-points.json",
                   help="percorso di meteorisk-points.json")
    p.add_argument("--point-id", type=int, default=None)
    p.add_argument("--hour", type=int, default=0)
    p.add_argument("--model", default="best_match",
                   choices=("best_match", "ecmwf_ifs"))
    p.add_argument("--json", action="store_true",
                   help="stampa l'intero risultato in JSON")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    with open(args.points, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    pts = data.get("points") or []
    if args.point_id is None:
        if not pts:
            print("nessun punto nel dataset")
            return 1
        point = pts[0]
    else:
        point = next((p for p in pts if p.get("id") == args.point_id), None)
        if point is None:
            print("point-id %s non trovato" % args.point_id)
            return 1
    res = analyse_point_hour(point, args.hour, model=args.model)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    print("punto %s %s (%.3f, %.3f) elev %.0f m - %s h=%d" % (
        res["point_id"], res["sigla"], res["lat"], res["lon"],
        res["elevation_m"] or 0, res["model"], res["hour"]))
    for n in res["nodes"]:
        print("  %-8s %7.0f m  %6.1f hPa  T=%s  Td=%s  RH=%s  Tw=%s" % (
            n["source"], n["height_m"], n["pressure_hpa"] or float("nan"),
            n["temperature_c"], n["dew_point_c"],
            n["relative_humidity_pct"], n["wet_bulb_c"]))
    p = res["profile"]
    print("  FL profilo: %s m | warm nose: %s | strati caldi: %d" % (
        p["freezing_level_m"], p["has_warm_nose"], len(p["warm_layers"])))
    for w in p["warm_layers"]:
        print("    strato caldo %.0f-%.0f m (spessore %.0f m) max %.1f C a %.0f m" % (
            w["base_height_m"], w["top_height_m"] if w["top_height_m"] is not None else float("nan"),
            w["thickness_m"], w["max_temperature_c"], w["max_temperature_height_m"]))
    ph = res["phase"]
    print("  fase: %s (%s) - %s | Tw %s | band %s | model %s (sf=%s)" % (
        ph["phase"], ph["certainty"], ph["reason"], ph["tw_surface_c"],
        ph["tw_band"], ph["model_phase"], ph["model_snow_fraction"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
