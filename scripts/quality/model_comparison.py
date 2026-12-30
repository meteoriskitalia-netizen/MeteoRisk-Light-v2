#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit del confronto simultaneo dei modelli (intervento 7, sezione 7).

Produce il documento macchina-leggibile ``docs/MODEL_COMPARISON.json``
(schema ``meteorisk.model_comparison/1``) con MISURE, non stime:

- **Inventario dei modelli presenti nei dati**: dataset puntuale
  ``data/latest/meteorisk-points.json`` (``best_match`` + ``ecmwf_ifs``,
  derivato dual ``dual_best_ecmwf``), 7 domini FM2 del motore
  ``scripts/forecast_v2/forecast_v2_engine.py`` (variabili pubblicate per
  dominio ricavate dalle costanti reali via AST, non da copie), mappa dei
  domini sul bucket Open-Meteo ``data_spatial``
  (``scripts/forecast_v2/native_icon.py``), costanti della pipeline punti
  (``scripts/common.py``) e modulo ensemble del client.
- **Copertura reale per modello**: conteggio celle non nulle del dataset
  puntuale con la STESSA semantica di ``ecmwfHourlyCoverage`` del client
  (campi pieni / parziali / vuoti, percentuale celle nulle, elenco campi
  mancanti), ore estese, e — se e' fornito lo snapshot live FM2 — manifest
  ``latest.json`` dei 7 domini (``var_order``, ``valid_times``, griglia,
  bbox, run) e indici ``fm2-rendered`` per regione (variabili realmente
  renderizzate, unita', run, proiezione).
- **Unita', nomi, griglie, bbox, proiezioni**: unita' FM2 da
  ``color_scales.json`` / indici renderizzati; unita' del dataset puntuale
  dai default Open-Meteo e dalle costanti di ``scripts/common.py``;
  conversioni necessarie (km/h -> m/s), nomi diversi per la stessa grandezza
  (``windspeed_10m`` vs ``wind_speed_10m``), aree sferiche dei bbox,
  intersezioni con il bbox Italia e fra i 7 domini, passo di griglia in km.
- **Allineamento temporale**: fuso del dataset puntuale (Europe/Rome) vs UTC
  dei ``valid_times`` FM2, ``reference_time`` per dominio, ``valid_times``
  comuni ai 7 domini nello snapshot live, sovrapposizione con le 72 ore del
  dataset puntuale.
- **Confronto numerico best_match vs ecmwf_ifs** sulle stesse celle
  (stesso punto, stessa ora, stesso campo, dove entrambi non nulli):
  n, medie, bias, MAE, RMSE, mediana, p95, max, correlazione; campi
  circolari (direzione vento) con differenza angolare; ``weathercode`` con
  accordo esatto; controlli di aggregazione (somma oraria pioggia vs
  ``precipitation_sum`` giornaliero; ``showers`` vs ``precipitation``).
- **Audit statico del client** (HTML attivo): opzioni di
  ``#weather-model-select``, pannello ``#model-compare-*`` (ECMWF vs GFS,
  tabella giornaliera/oraria), blocco FM2 (un solo dominio per volta),
  modulo Ensemble (7 modelli, variabili per modello, statistiche, run
  operativa), testi di copertura statici confrontati con la misura live.
- **Stato §14** con i soli stati ammessi.

Semantica "nessun valore inventato"
-----------------------------------
- Tutte le cifre vengono dai file del repository o dallo snapshot live FM2
  passato con ``--fm2-live`` (in quel caso il suo sha256 e ``fetched_at``
  sono registrati in ``generated_from``; lo snapshot non viene riscaricato).
- Nessuna statistica di verifica storica (skill/POD dei modelli) viene
  inventata: il repository non contiene un archivio previsioni+osservazioni
  per modello e la sezione §7.4 resta BLOCCATA DA DATI MANCANTI.
- Deterministico: nessun campo dipende dall'ora di esecuzione.

Uso::

    python -m scripts.quality.model_comparison \
        --fm2-live docs/MODEL_COMPARISON_FM2_LIVE.json \
        --out docs/MODEL_COMPARISON.json

oppure (default risolti dalla root del repo)::

    python scripts/quality/model_comparison.py
"""
from __future__ import annotations

import argparse
import ast
import datetime as _dt
import hashlib
import html as _html
import json
import math
import os
import re
import sys
from pathlib import Path

SCHEMA = "meteorisk.model_comparison/1"
TOOL_VERSION = "1.0.0"

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_SCRIPTS)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

EARTH_RADIUS_KM = 6371.0088
ITALY_BBOX = (36.5, 6.5, 47.2, 18.6)  # (lat_min, lon_min, lat_max, lon_max) = V2_BBOX

# Unita' del dataset puntuale: default Open-Meteo (nessun wind_speed_unit nella
# richiesta di scripts/common.py fetch_source_batch) + unita' dichiarate in
# common.py per i campi opzionali ed estesi. Sono le unita' con cui il client
# legge i valori; NON vengono inferite dal valore.
POINTS_UNITS = {
    "temperature_2m": "°C",
    "relativehumidity_2m": "%",
    "dew_point_2m": "°C",
    "pressure_msl": "hPa",
    "cape": "J/kg",
    "precipitation_probability": "%",
    "windspeed_10m": "km/h",
    "winddirection_10m": "°",
    "windspeed_100m": "km/h",
    "winddirection_100m": "°",
    "windgusts_10m": "km/h",
    "weathercode": "codice WMO",
    "precipitation": "mm",
    "showers": "mm",
    "freezing_level_height": "m",
    "convective_inhibition": "J/kg",
    "lifted_index": "°C",
    "k_index": "°C",
    "visibility": "m",
    "cloud_cover": "%",
    "snowfall_water_equivalent": "mm",
    "total_column_integrated_water_vapour": "kg/m²",
    "temperature_2m_max": "°C",
    "temperature_2m_min": "°C",
    "precipitation_sum": "mm",
    "windspeed_10m_max": "km/h",
    "precipitation_probability_max": "%",
}
for _lvl in ("1000", "975", "950", "925", "900", "850", "800", "700", "600", "500"):
    POINTS_UNITS["wind_speed_%shPa" % _lvl] = "km/h"
    POINTS_UNITS["wind_direction_%shPa" % _lvl] = "°"
for _lvl in ("850", "700", "500"):
    POINTS_UNITS["temperature_%shPa" % _lvl] = "°C"
    POINTS_UNITS["relative_humidity_%shPa" % _lvl] = "%"
    POINTS_UNITS["dew_point_%shPa" % _lvl] = "°C"
    POINTS_UNITS["geopotential_height_%shPa" % _lvl] = "m"
EXTENDED_POINT_FIELDS = {
    "t": "temperature_2m", "p": "precipitation", "pp": "precipitation_probability",
    "w": "windspeed_10m", "c": "weathercode",
}

# Nomi del dataset puntuale -> nome della stessa grandezza in FM2 (motore).
# Solo quando la grandezza esiste davvero in entrambi (verificata contro le
# variabili pubblicate del motore e i campi del dataset).
POINTS_TO_FM2 = {
    "temperature_2m": "temperature_2m",
    "relativehumidity_2m": "relative_humidity_2m",
    "dew_point_2m": "dew_point_2m",
    "pressure_msl": "pressure_msl",
    "cape": "cape",
    "windspeed_10m": "wind_speed_10m",
    "winddirection_10m": "wind_direction_10m",
    "windgusts_10m": "wind_gusts_10m",
    "weathercode": "weather_code",
    "precipitation": "precipitation",
    "showers": "showers",
    "freezing_level_height": "freezing_level_height",
    "cloud_cover": "cloud_cover",
    "snowfall_water_equivalent": "snowfall_water_equivalent",
    "temperature_850hPa": "temperature_850hPa",
    "temperature_500hPa": "temperature_500hPa",
    "relative_humidity_850hPa": "relative_humidity_850hPa",
    "relative_humidity_700hPa": "relative_humidity_700hPa",
    "geopotential_height_500hPa": "geopotential_height_500hPa",
    "geopotential_height_850hPa": "geopotential_height_850hPa",
    "wind_speed_850hPa": "wind_speed_850hPa",
    "wind_direction_850hPa": "wind_direction_850hPa",
    "wind_speed_800hPa": "wind_speed_800hPa",
    "wind_direction_800hPa": "wind_direction_800hPa",
    "wind_speed_700hPa": "wind_speed_700hPa",
    "wind_direction_700hPa": "wind_direction_700hPa",
    "wind_speed_600hPa": "wind_speed_600hPa",
    "wind_direction_600hPa": "wind_direction_600hPa",
    "wind_speed_500hPa": "wind_speed_500hPa",
    "wind_direction_500hPa": "wind_direction_500hPa",
    "wind_speed_925hPa": "wind_speed_925hPa",
    "wind_direction_925hPa": "wind_direction_925hPa",
    "wind_speed_900hPa": "wind_speed_900hPa",
    "wind_direction_900hPa": "wind_direction_900hPa",
    "wind_speed_950hPa": "wind_speed_950hPa",
    "wind_direction_950hPa": "wind_direction_950hPa",
    "wind_speed_975hPa": "wind_speed_975hPa",
    "wind_direction_975hPa": "wind_direction_975hPa",
    "wind_speed_1000hPa": "wind_speed_1000hPa",
    "wind_direction_1000hPa": "wind_direction_1000hPa",
}

ALLOWED_STATES = {
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
}


# --------------------------------------------------------------------------- #
# Utilita' di base
# --------------------------------------------------------------------------- #
def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def _round(x, nd=4):
    if x is None:
        return None
    if isinstance(x, float):
        if math.isnan(x) or math.isinf(x):
            return None
        return round(x, nd)
    return x


def percentile_nearest(sorted_vals, q):
    """Percentile a rango piu' vicino (definizione dichiarata: indice
    ceil(q*n)-1 su lista ordinata; q in (0,1])."""
    n = len(sorted_vals)
    if n == 0:
        return None
    idx = int(math.ceil(q * n)) - 1
    idx = max(0, min(n - 1, idx))
    return sorted_vals[idx]


def resolve_app_html(root: Path, html: str | None = None) -> Path:
    if html:
        p = Path(html)
        if not p.is_absolute():
            p = root / p
        return p
    ver = root / "VERSION"
    if ver.exists():
        for line in ver.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("APP_FILE="):
                cand = root / line.split("=", 1)[1].strip()
                if cand.exists():
                    return cand
    cands = sorted(root.glob("mri-light-*.html"))
    if cands:
        return cands[-1]
    return root / "index.html"


def read_meta_version(root: Path) -> dict:
    out = {"app_version": None, "app_build": None, "app_release_date": None, "app_file": None}
    ver = root / "VERSION"
    if not ver.exists():
        return out
    lines = ver.read_text(encoding="utf-8", errors="replace").splitlines()[:60]
    for line in lines:
        if line.startswith("VERSION=") and out["app_version"] is None:
            out["app_version"] = line.split("=", 1)[1].strip()
        elif line.startswith("BUILD=") and out["app_build"] is None:
            try:
                out["app_build"] = int(line.split("=", 1)[1].strip())
            except ValueError:
                out["app_build"] = line.split("=", 1)[1].strip()
        elif line.startswith("DATE=") and out["app_release_date"] is None:
            out["app_release_date"] = line.split("=", 1)[1].strip()
        elif line.startswith("APP_FILE=") and out["app_file"] is None:
            out["app_file"] = line.split("=", 1)[1].strip()
    return out


# --------------------------------------------------------------------------- #
# Lettura costanti Python via AST (nessuna importazione di moduli con dipendenze)
# --------------------------------------------------------------------------- #
def _eval_node(node, ns, predefs=None):
    predefs = predefs or {}
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in ns:
            return ns[node.id]
        if node.id in predefs:
            return predefs[node.id]
        raise ValueError("nome non risolto: %s" % node.id)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        vals = [_eval_node(e, ns, predefs) for e in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(vals)
        if isinstance(node, ast.Set):
            return set(vals)
        return vals
    if isinstance(node, ast.Dict):
        return {_eval_node(k, ns, predefs): _eval_node(v, ns, predefs)
                for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = node.func.id
        args = [_eval_node(a, ns, predefs) for a in node.args]
        if fn == "frozenset":
            return frozenset(args[0]) if args else frozenset()
        if fn == "tuple":
            return tuple(args[0]) if args else tuple()
        if fn == "set":
            return set(args[0]) if args else set()
        if fn == "list":
            return list(args[0]) if args else []
        if fn == "dict":
            return {}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand, ns, predefs)
    if isinstance(node, ast.BinOp):
        a = _eval_node(node.left, ns, predefs)
        b = _eval_node(node.right, ns, predefs)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            return a / b
    raise ValueError("nodo non supportato: %s" % ast.dump(node)[:160])


def load_python_constants(path: Path, wanted, predefs=None) -> dict:
    src = Path(path).read_text(encoding="utf-8")
    tree = ast.parse(src)
    ns = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in wanted:
                try:
                    ns[name] = _eval_node(node.value, ns, predefs)
                except Exception:  # noqa: BLE001 - costante non valutabile: resta assente
                    pass
    return ns


def load_engine_constants(root: Path) -> dict:
    path = root / "scripts" / "forecast_v2" / "forecast_v2_engine.py"
    wanted = [
        "V2_DOMAINS", "V2_RISK_VARS", "V2_INPUT_VARS", "DOMAIN_BBOX",
        "NORTH_HEMISPHERE_BBOX", "V2_BBOX", "GRIDS", "VAR_10HPA_DOMAINS",
        "VARS_10HPA", "VAR_SWE_DOMAINS", "VARS_SWE", "VARS_WINDOW6H",
        "DOMAIN_PUBLISHED_VARS", "DOMAIN_INPUT_VARS", "S3_HOST", "S3_BASE",
        "S3_LIST_PREFIX", "V2_OUT",
    ]
    ns = load_python_constants(path, set(wanted))
    risk = [v["name"] for v in ns["V2_RISK_VARS"]]
    var10 = set(ns.get("VARS_10HPA", ()))
    swe = set(ns.get("VARS_SWE", ())) | set(ns.get("VARS_WINDOW6H", ()))
    allow_map = ns.get("DOMAIN_PUBLISHED_VARS", {}) or {}

    def published_for(domain):
        names = list(risk)
        if domain not in ns.get("VAR_10HPA_DOMAINS", frozenset()):
            names = [n for n in names if n not in var10]
        if domain not in ns.get("VAR_SWE_DOMAINS", frozenset()):
            names = [n for n in names if n not in swe]
        allow = allow_map.get(domain)
        if allow is not None:
            names = [n for n in names if n in allow]
        return names

    domains = list(ns["V2_DOMAINS"])
    published = {d: published_for(d) for d in domains}
    native = load_python_constants(
        root / "scripts" / "forecast_v2" / "native_icon.py",
        {"NATIVE_SOURCE", "NATIVE_POINTS", "FULL_GRIDS"},
    )
    renderer = load_python_constants(
        root / "scripts" / "forecast_v2" / "render_fm_webp.py",
        {"REGIONS", "REGION_PIXEL_ASPECT", "REGION_MAX_OUT_W", "DOMAIN_REGION",
         "NORTH_REGION", "DOMAIN_REGION_SKIP_GLOBAL", "NORTH_REGION_SKIP_NON_GLOBAL",
         "WEBP_VERSION", "COMPOSITE_DOMAINS", "COMPOSITE_REGIONS"},
    )
    cs_path = root / "scripts" / "forecast_v2" / "color_scales.json"
    scales = json.loads(cs_path.read_text(encoding="utf-8-sig")).get("scales", {})
    cs_units = {}
    for k, v in scales.items():
        if not isinstance(v, dict):
            continue
        light = v.get("light") if isinstance(v.get("light"), dict) else {}
        dark = v.get("dark") if isinstance(v.get("dark"), dict) else {}
        unit = light.get("unit", dark.get("unit"))
        if unit is not None:
            cs_units[k] = unit
    native_source = native.get("NATIVE_SOURCE", {}) or {}
    # Unita' non presenti in color_scales.json (le direzioni non hanno una scala
    # colore: sono vettori/arrotondamenti) ricavate dalle costanti del motore:
    # WIND_DIRECTION_STEP commentato "direzione meteorologica in gradi" e
    # VARIABLE_STEP delle componenti u/v a 10 hPa "0.1 m/s".
    unit_fallback = {}
    for name in risk:
        if name.startswith("wind_direction_"):
            unit_fallback[name] = "°"
    unit_fallback["wind_u_component_10hPa"] = "m/s"
    unit_fallback["wind_v_component_10hPa"] = "m/s"
    return {
        "domains": domains,
        "risk_vars": risk,
        "unit_fallback": unit_fallback,
        "input_vars": [v["name"] for v in ns.get("V2_INPUT_VARS", [])],
        "domain_bbox": ns.get("DOMAIN_BBOX", {}),
        "italy_bbox": tuple(ns.get("V2_BBOX", ITALY_BBOX)),
        "north_hemisphere_bbox": tuple(ns.get("NORTH_HEMISPHERE_BBOX", (20.0, -180.0, 90.0, 180.0))),
        "grids": ns.get("GRIDS", {}),
        "published_vars": published,
        "published_counts": {d: len(v) for d, v in published.items()},
        "risk_vars_10hpa": sorted(var10),
        "risk_vars_swe_window": sorted(swe),
        "swe_domains": sorted(ns.get("VAR_SWE_DOMAINS", [])),
        "h10_domains": sorted(ns.get("VAR_10HPA_DOMAINS", [])),
        "exact_allowlist_domains": sorted(allow_map.keys()),
        "s3_host": ns.get("S3_HOST"),
        "s3_base": ns.get("S3_BASE"),
        "s3_list_prefix": ns.get("S3_LIST_PREFIX"),
        "v2_out": ns.get("V2_OUT"),
        "native_source": native_source,
        "native_points": native.get("NATIVE_POINTS", {}),
        "full_grids": native.get("FULL_GRIDS", {}),
        "render_regions": renderer.get("REGIONS", {}),
        "region_pixel_aspect": renderer.get("REGION_PIXEL_ASPECT", {}),
        "region_max_out_w": renderer.get("REGION_MAX_OUT_W", {}),
        "renderer_skip_global": renderer.get("DOMAIN_REGION_SKIP_GLOBAL"),
        "renderer_skip_non_global": renderer.get("NORTH_REGION_SKIP_NON_GLOBAL"),
        "composite_domains": {k: sorted(v) for k, v in (renderer.get("COMPOSITE_DOMAINS") or {}).items()},
        "composite_regions": {k: sorted(v) for k, v in (renderer.get("COMPOSITE_REGIONS") or {}).items()},
        "color_scales": cs_units,
        "scale_keys": sorted(scales.keys()),
        "color_scales_version": json.loads(cs_path.read_text(encoding="utf-8-sig")).get("version"),
    }


def load_common_constants(root: Path) -> dict:
    path = root / "scripts" / "common.py"
    ns = load_python_constants(path, {
        "DUAL_MODELS", "HOURLY_PARAMS", "DAILY_PARAMS", "HOURLY_OPTIONAL_PARAMS",
        "HOURLY_OPTIONAL_UNITS", "PUBLISH_DAYS", "PUBLISH_HOURS", "FORECAST_DAYS",
        "EXTENDED_START_HOUR", "EXTENDED_HOURS", "EXTENDED_FIELDS", "EXTENDED_UNITS",
        "OPENMETEO_BASE", "TIMEZONE",
    })
    hourly = [x for x in str(ns.get("HOURLY_PARAMS", "")).split(",") if x]
    daily = [x for x in str(ns.get("DAILY_PARAMS", "")).split(",") if x]
    return {
        "dual_models": [x for x in str(ns.get("DUAL_MODELS", "")).split(",") if x],
        "hourly_params": hourly,
        "hourly_params_count": len(hourly),
        "daily_params": daily,
        "optional_params": list(ns.get("HOURLY_OPTIONAL_PARAMS", ())),
        "optional_units": dict(ns.get("HOURLY_OPTIONAL_UNITS", {})),
        "publish_days": ns.get("PUBLISH_DAYS"),
        "forecast_days_requested": ns.get("FORECAST_DAYS"),
        "extended_start_hour": ns.get("EXTENDED_START_HOUR"),
        "extended_hours": ns.get("EXTENDED_HOURS"),
        "extended_fields": list(ns.get("EXTENDED_FIELDS", ())),
        "extended_units": dict(ns.get("EXTENDED_UNITS", {})),
        "endpoint": ns.get("OPENMETEO_BASE"),
        "timezone": ns.get("TIMEZONE"),
    }


# --------------------------------------------------------------------------- #
# Geometria sferica
# --------------------------------------------------------------------------- #
def bbox_area_km2(bbox) -> float:
    lat1, lon1, lat2, lon2 = bbox
    if lat2 <= lat1 or lon2 <= lon1:
        return 0.0
    rlat1, rlon1, rlat2, rlon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    return EARTH_RADIUS_KM ** 2 * (rlon2 - rlon1) * (math.sin(rlat2) - math.sin(rlat1))


def bbox_intersection(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def bbox_inter_area_km2(a, b) -> float:
    i = bbox_intersection(a, b)
    return bbox_area_km2(i)


def bbox_contains(outer, inner) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and outer[2] >= inner[2] and outer[3] >= inner[3]


def geometry_block(engine: dict, it_bbox, snapshot: dict | None) -> dict:
    domains = engine["domains"]
    bbox_map = engine["domain_bbox"]
    it_area = bbox_area_km2(it_bbox)
    per = {}
    for d in domains:
        bb = tuple(bbox_map[d])
        g = engine["grids"].get(d, {})
        lat_span = bb[2] - bb[0]
        lon_span = bb[3] - bb[1]
        inter = bbox_intersection(bb, it_bbox)
        inter_area = bbox_area_km2(inter)
        dx = float(g.get("dx") or 0)
        dy = float(g.get("dy") or 0)
        per[d] = {
            "bbox": [bb[0], bb[1], bb[2], bb[3]],
            "lat_span_deg": _round(lat_span, 4),
            "lon_span_deg": _round(lon_span, 4),
            "area_km2": _round(bbox_area_km2(bb), 1),
            "full_grid": {"nx": g.get("nx"), "ny": g.get("ny"), "dx": g.get("dx"), "dy": g.get("dy")},
            "cell_km_lat": _round(dy * 111.32, 3),
            "cell_km_lon_at_45N": _round(dx * 111.32 * math.cos(math.radians(45.0)), 3),
            "cell_km_lon_at_42N": _round(dx * 111.32 * math.cos(math.radians(42.0)), 3),
            "italy_intersection_km2": _round(inter_area, 1),
            "italy_coverage_fraction": _round(inter_area / it_area, 4) if it_area else None,
            "covers_italy_bbox_fully": bbox_contains(bb, it_bbox),
            "italy_missing_km2": _round(it_area - inter_area, 1),
        }
    common_bb = (
        max(bbox_map[d][0] for d in domains),
        max(bbox_map[d][1] for d in domains),
        min(bbox_map[d][2] for d in domains),
        min(bbox_map[d][3] for d in domains),
    )
    common_inter = bbox_intersection(common_bb, it_bbox)
    common_inter_area = bbox_area_km2(common_inter)
    pair = {}
    for a in domains:
        pair[a] = {b: _round(bbox_inter_area_km2(tuple(bbox_map[a]), tuple(bbox_map[b])), 1)
                   for b in domains}
    out = {
        "italy_bbox": [it_bbox[0], it_bbox[1], it_bbox[2], it_bbox[3]],
        "italy_bbox_area_km2": _round(it_area, 1),
        "domains": per,
        "common_all_domains": {
            "bbox": [common_bb[0], common_bb[1], common_bb[2], common_bb[3]],
            "area_km2": _round(bbox_area_km2(common_bb), 1),
            "equals_dwd_icon_d2_bbox": (len(domains) > 0 and all(
                list(common_bb) == list(bbox_map[d]) for d in domains if d == "dwd_icon_d2")),
            "italy_intersection_km2": _round(common_inter_area, 1),
            "italy_coverage_fraction": _round(common_inter_area / it_area, 4) if it_area else None,
        },
        "pairwise_intersection_km2": pair,
        "renderer_regions": {},
    }
    for rid, rb in (engine.get("render_regions") or {}).items():
        out["renderer_regions"][rid] = {
            "bbox": list(rb) if isinstance(rb, (tuple, list)) else None,
            "pixel_aspect": (engine.get("region_pixel_aspect") or {}).get(rid),
            "max_out_width": (engine.get("region_max_out_w") or {}).get(rid),
            "note": "domain = bbox del manifest del dominio (solo domini non globali)" if rb is None else None,
        }
    if snapshot:
        rendered = snapshot.get("rendered") or {}
        out["live_rendered_regions"] = {}
        for reg, rr in rendered.items():
            doms = {}
            for d, dv in (rr.get("domains") or {}).items():
                doms[d] = {
                    "bounds": dv.get("bounds"),
                    "grid": dv.get("grid"),
                    "variables_real": len(dv.get("variables") or {}),
                    "synthetic": [x.get("name") for x in (dv.get("synthetic") or [])],
                    "current_run": dv.get("current_run"),
                    "runs_retained": dv.get("runs_n"),
                }
            out["live_rendered_regions"][reg] = {
                "generated_at": rr.get("generated_at"),
                "bbox": rr.get("bbox"),
                "projection": rr.get("projection") or "mercator (EPSG:3857, implicito)",
                "projection_meta": rr.get("projection_meta"),
                "domains": doms,
            }
    return out


# --------------------------------------------------------------------------- #
# Snapshot live FM2
# --------------------------------------------------------------------------- #
def analyse_fm2_live(snapshot: dict, engine: dict) -> dict:
    man = snapshot.get("manifests") or {}
    domains = engine["domains"]
    manifests = {}
    for d in domains:
        rec = man.get(d)
        if not rec:
            manifests[d] = {"present": False}
            continue
        vo = list(rec.get("var_order") or [])
        expected = list(engine["published_vars"].get(d) or [])
        manifests[d] = {
            "present": True,
            "branch": rec.get("branch"),
            "bytes": rec.get("bytes"),
            "version": rec.get("version"),
            "reference_time": rec.get("reference_time"),
            "generated_at": rec.get("generated_at"),
            "valid_times_n": len(rec.get("valid_times") or []),
            "valid_first": (rec.get("valid_times") or [None])[0],
            "valid_last": (rec.get("valid_times") or [None])[-1],
            "expected_frames": rec.get("expected_frames"),
            "complete": rec.get("complete"),
            "partial_completed": rec.get("partial_completed"),
            "frames_n": rec.get("frames_n"),
            "bbox": rec.get("bbox"),
            "grid": rec.get("grid"),
            "source_grid": rec.get("source_grid"),
            "grid_source": rec.get("grid_source"),
            "resampling": rec.get("resampling"),
            "license": rec.get("license"),
            "run_source_reference_time": (rec.get("run_source") or {}).get("reference_time"),
            "run_source_name": (rec.get("run_source") or {}).get("name"),
            "var_order": vo,
            "var_order_count": len(vo),
            "var_order_matches_engine": vo == expected,
            "var_order_missing_vs_engine": [v for v in expected if v not in vo],
            "var_order_extra_vs_engine": [v for v in vo if v not in expected],
            "warnings_n": rec.get("warnings_n"),
        }
    # tempi di validita' comuni
    valid_sets = {d: set(man[d].get("valid_times") or []) for d in domains if d in man}
    common = sorted(set.intersection(*valid_sets.values())) if valid_sets else []
    pair_times = {}
    for a in domains:
        pair_times[a] = {b: len(valid_sets.get(a, set()) & valid_sets.get(b, set())) for b in domains}
    rendered = {}
    units_by_var = {}
    for reg, rr in (snapshot.get("rendered") or {}).items():
        rdoms = {}
        for d, dv in (rr.get("domains") or {}).items():
            real = dict(dv.get("variables") or {})
            for v, u in real.items():
                units_by_var.setdefault(v, set()).add(u)
            expected = list(engine["published_vars"].get(d) or [])
            missing = [v for v in expected if v not in real]
            extra = [v for v in real if v not in expected]
            rdoms[d] = {
                "variables_real_n": len(real),
                "synthetic": [x.get("name") for x in (dv.get("synthetic") or [])],
                "missing_from_engine_published": missing,
                "extra_vs_engine_published": extra,
                "current_run": dv.get("current_run"),
                "runs_retained": dv.get("runs_n"),
                "runs": dv.get("runs"),
                "bounds": dv.get("bounds"),
                "grid": dv.get("grid"),
                "units": {k: real[k] for k in sorted(real)},
            }
        rendered[reg] = {
            "generated_at": rr.get("generated_at"),
            "bbox": rr.get("bbox"),
            "projection": rr.get("projection") or "mercator (EPSG:3857, implicito)",
            "projection_meta": rr.get("projection_meta"),
            "domains": rdoms,
        }
    unit_spread = {v: sorted(x for x in us if x is not None) for v, us in units_by_var.items()}
    return {
        "available": True,
        "fetched_at": snapshot.get("fetched_at"),
        "manifests": manifests,
        "common_valid_times_all_domains": {
            "n": len(common),
            "first": common[0] if common else None,
            "last": common[-1] if common else None,
            "list": common,
        },
        "pairwise_common_valid_times_n": pair_times,
        "rendered": rendered,
        "rendered_units_by_var": unit_spread,
        "units_multi_valued": {v: us for v, us in unit_spread.items() if len(us) > 1},
    }


# --------------------------------------------------------------------------- #
# Dataset puntuale: copertura e confronto numerico
# --------------------------------------------------------------------------- #
def _model_field_keys(points, model, level):
    """Stessa semantica del client: chiavi array del PRIMO punto per il modello."""
    if not points:
        return []
    h = (points[0].get("models") or {}).get(model, {}).get(level) or {}
    return [k for k, v in h.items() if isinstance(v, list)]


def coverage_for_level(points, model, level) -> dict:
    keys = _model_field_keys(points, model, level)
    out = {
        "fields_total": len(keys),
        "fields_full": 0,
        "fields_partial": 0,
        "fields_null": 0,
        "fields_covered": 0,
        "cells_total": 0,
        "cells_null": 0,
        "null_pct": 0.0,
        "missing_fields": [],
        "partial_fields": [],
        "per_field": {},
    }
    for k in keys:
        tot = 0
        nul = 0
        for p in points:
            arr = (((p.get("models") or {}).get(model) or {}).get(level) or {}).get(k)
            if not isinstance(arr, list):
                continue
            for v in arr:
                tot += 1
                if v is None:
                    nul += 1
        non = tot - nul
        status = "full" if tot > 0 and nul == 0 else ("null" if tot > 0 and nul == tot else "partial")
        if status == "full":
            out["fields_full"] += 1
        elif status == "null":
            out["fields_null"] += 1
            out["missing_fields"].append(k)
        else:
            out["fields_partial"] += 1
            out["partial_fields"].append({"field": k, "cells": tot, "null": nul})
        out["cells_total"] += tot
        out["cells_null"] += nul
        out["per_field"][k] = {
            "cells": tot, "non_null": non, "null": nul, "status": status,
            "non_null_pct": _round(100.0 * non / tot, 2) if tot else None,
        }
    out["fields_covered"] = out["fields_total"] - out["fields_null"]
    out["null_pct"] = round(out["cells_null"] / out["cells_total"] * 1000.0) / 10.0 if out["cells_total"] else 0.0
    return out


def analyse_extended(ext: dict) -> dict:
    if not ext:
        return {"available": False}
    by_model = {}
    by_sig_model = {}
    for sig, pv in (ext.get("provinces") or {}).items():
        for pt in pv.get("points") or []:
            m = pt.get("model")
            rec = by_model.setdefault(m, {"entries": 0, "provinces": set(), "cells": [0] * 5, "nulls": [0] * 5, "point_ids": set()})
            rec["entries"] += 1
            rec["provinces"].add(sig)
            rec["point_ids"].add(pt.get("point_id"))
            by_sig_model.setdefault(sig, {})[m] = pt.get("point_id")
            for row in pt.get("h") or []:
                for j in range(min(5, len(row))):
                    rec["cells"][j] += 1
                    if row[j] is None:
                        rec["nulls"][j] += 1
    same_point = 0
    compared = 0
    for sig, mm in by_sig_model.items():
        if len(mm) >= 2:
            compared += 1
            vals = list(mm.values())
            if all(v == vals[0] for v in vals):
                same_point += 1
    fields = list(ext.get("fields") or [])
    out = {"available": True, "hours": len(ext.get("hours") or []), "start_hour": ext.get("start_hour"),
           "fields": fields, "same_point_between_models": {"provinces_compared": compared, "equal": same_point},
           "models": {}}
    for m, rec in sorted(by_model.items(), key=lambda kv: str(kv[0])):
        out["models"][m] = {
            "entries": rec["entries"],
            "provinces": len(rec["provinces"]),
            "point_ids_n": len(rec["point_ids"]),
            "per_field": {fields[j] if j < len(fields) else str(j): {"cells": rec["cells"][j], "null": rec["nulls"][j]}
                          for j in range(5)},
        }
    return out


def _safe_float(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def paired_values(points, field, level="hourly"):
    a_all, b_all = [], []
    for p in points:
        ma = ((p.get("models") or {}).get("best_match") or {}).get(level) or {}
        mb = ((p.get("models") or {}).get("ecmwf_ifs") or {}).get(level) or {}
        aa = ma.get(field)
        bb = mb.get(field)
        if not isinstance(aa, list) or not isinstance(bb, list):
            continue
        for x, y in zip(aa, bb):
            if _safe_float(x) and _safe_float(y):
                a_all.append(float(x))
                b_all.append(float(y))
    return a_all, b_all


def numeric_stats(a, b) -> dict:
    n = len(a)
    if n == 0:
        return {"n": 0}
    d = [x - y for x, y in zip(a, b)]
    ad = [abs(x) for x in d]
    mean = lambda v: sum(v) / len(v)
    mx, my = mean(a), mean(b)
    varx = sum((x - mx) ** 2 for x in a) / n
    vary = sum((y - my) ** 2 for y in b) / n
    cov = sum((x - mx) * (y - my) for x, y in zip(a, b)) / n
    corr = cov / math.sqrt(varx * vary) if varx > 0 and vary > 0 else None
    sd = sorted(d)
    sad = sorted(ad)
    med = sd[n // 2] if n % 2 else 0.5 * (sd[n // 2 - 1] + sd[n // 2])
    identical = sum(1 for x, y in zip(a, b) if x == y)
    return {
        "n": n,
        "bm_mean": _round(mx),
        "ec_mean": _round(my),
        "bias_bm_minus_ec": _round(mean(d)),
        "mae": _round(mean(ad)),
        "rmse": _round(math.sqrt(mean([x * x for x in d]))),
        "median_diff": _round(med),
        "p95_abs": _round(percentile_nearest(sad, 0.95)),
        "max_abs": _round(max(ad)),
        "corr": _round(corr, 5),
        "identical_cells": identical,
        "identical_series": identical == n,
    }


def circular_stats(a, b) -> dict:
    n = len(a)
    if n == 0:
        return {"n": 0}
    d = []
    for x, y in zip(a, b):
        v = abs((x - y + 180.0) % 360.0 - 180.0)
        d.append(v)
    sd = sorted(d)
    return {
        "n": n,
        "circular_mae_deg": _round(sum(d) / n, 3),
        "circular_p95_deg": _round(percentile_nearest(sd, 0.95), 3),
        "circular_max_deg": _round(max(d), 3),
        "identical_cells": sum(1 for x, y in zip(a, b) if x == y),
    }


def categorical_stats(a, b) -> dict:
    n = len(a)
    if n == 0:
        return {"n": 0}
    agree = sum(1 for x, y in zip(a, b) if x == y)
    pairs = {}
    for x, y in zip(a, b):
        pairs[(int(x), int(y))] = pairs.get((int(x), int(y)), 0) + 1
    top = sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    return {
        "n": n,
        "exact_agreement": agree,
        "exact_agreement_pct": _round(100.0 * agree / n, 2),
        "top_pairs_bm_ec": [{"bm": k[0], "ec": k[1], "n": c} for k, c in top],
    }


def diff_stats(points) -> dict:
    hourly = {}
    daily = {}
    skipped = {}
    for level, target in (("hourly", hourly), ("daily", daily)):
        keys = set()
        for p in points:
            keys |= set((((p.get("models") or {}).get("best_match") or {}).get(level) or {}).keys())
            keys |= set((((p.get("models") or {}).get("ecmwf_ifs") or {}).get(level) or {}).keys())
        for k in sorted(keys):
            a, b = paired_values(points, k, level)
            if not a:
                skipped["%s.%s" % (level, k)] = "nessuna cella con entrambi i modelli non nulli"
                continue
            if k == "weathercode":
                target[k] = categorical_stats(a, b)
            elif "winddirection" in k or k.startswith("wind_direction_"):
                target[k] = circular_stats(a, b)
            else:
                target[k] = numeric_stats(a, b)
    # controlli di aggregazione
    agg = {}
    for m in ("best_match", "ecmwf_ifs"):
        days = 0
        max_diff = 0.0
        mism = 0
        for p in points:
            h = (((p.get("models") or {}).get(m) or {}).get("hourly") or {}).get("precipitation")
            dsum = (((p.get("models") or {}).get(m) or {}).get("daily") or {}).get("precipitation_sum")
            if not isinstance(h, list) or not isinstance(dsum, list):
                continue
            for day in range(min(len(dsum), len(h) // 24)):
                s = sum(x for x in h[day * 24:(day + 1) * 24] if _safe_float(x))
                if not _safe_float(dsum[day]):
                    continue
                diff = abs(s - float(dsum[day]))
                days += 1
                max_diff = max(max_diff, diff)
                if diff > 0.11:
                    mism += 1
        agg[m] = {"days_checked": days, "max_abs_diff_mm": _round(max_diff, 4),
                  "mismatches_over_0.11mm": mism}
    showers_gt = {}
    for m in ("best_match", "ecmwf_ifs"):
        n = 0
        bad = 0
        max_pos = 0.0
        for p in points:
            h = ((p.get("models") or {}).get(m) or {}).get("hourly") or {}
            pr = h.get("precipitation")
            sh = h.get("showers")
            if not isinstance(pr, list) or not isinstance(sh, list):
                continue
            for x, y in zip(pr, sh):
                if not (_safe_float(x) and _safe_float(y)):
                    continue
                n += 1
                d = y - x
                if d > 0.01:
                    bad += 1
                    max_pos = max(max_pos, d)
        showers_gt[m] = {"cells": n, "showers_gt_precip_by_more_0.01mm": bad, "max_showers_minus_precip_mm": _round(max_pos, 3)}
    return {
        "basis": "stesso punto, stessa ora (stesso indice nella serie), stesso campo; solo celle con entrambi i modelli non nulli; diff = best_match - ecmwf_ifs",
        "units": {k: POINTS_UNITS.get(k) for k in sorted(set(list(hourly.keys()) + list(daily.keys())))},
        "hourly": hourly,
        "daily": daily,
        "aggregation_checks": {
            "hourly_precip_sum_vs_daily_precipitation_sum": agg,
            "showers_vs_precipitation": showers_gt,
        },
        "skipped": skipped,
    }


def time_alignment(points_payload: dict, metadata: dict, snapshot: dict | None) -> dict:
    out = {
        "points_timezone": metadata.get("timezone") or points_payload.get("timezone"),
        "points_arrays_timezone_basis": "Europe/Rome (orari locali del giorno day0)",
        "fm2_valid_times_basis": "UTC (suffisso Z nei manifest e negli indici fm2-rendered)",
        "offset_hours_in_snapshot_season": 1 if metadata.get("day0") else None,
    }
    day0 = metadata.get("day0")
    time_base = metadata.get("time_base")
    hours = len((((points_payload.get("points") or [{}])[0].get("models") or {}).get("best_match") or {}).get("hourly", {}).get("temperature_2m") or [])
    out["points_hours"] = hours
    if day0 and time_base:
        try:
            base_local = _dt.datetime.fromisoformat(str(time_base) + ":00").replace(
                tzinfo=_dt.timezone(_dt.timedelta(hours=out["offset_hours_in_snapshot_season"] or 0)))
            utc = [(base_local + _dt.timedelta(hours=i)).astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
                   for i in range(hours)]
            out["points_valid_times_utc_first"] = utc[0] if utc else None
            out["points_valid_times_utc_last"] = utc[-1] if utc else None
            out["points_valid_times_utc_n"] = len(utc)
            out["_points_utc"] = utc
        except ValueError:
            pass
    out["run_info"] = metadata.get("run_info")
    rk = (metadata.get("run_info") or {}).get("run_init_ts")
    if isinstance(rk, (int, float)):
        out["run_init_utc"] = _dt.datetime.fromtimestamp(rk, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out["points_run_reference"] = out.get("run_init_utc")
    if snapshot:
        man = snapshot.get("manifests") or {}
        pts_utc = set(out.get("_points_utc") or [])
        overlap = {}
        for d, rec in man.items():
            vt = set(rec.get("valid_times") or [])
            inter = sorted(pts_utc & vt)
            overlap[d] = {"n": len(inter), "first": inter[0] if inter else None, "last": inter[-1] if inter else None}
        out["fm2_reference_times"] = {d: (rec.get("reference_time")) for d, rec in man.items()}
        out["points_72h_overlap_with_domain"] = overlap
        lex = sorted((man.get(d) or {}).get("valid_times") or [] for d in man)
        if lex:
            common = sorted(set.intersection(*[set(x) for x in lex]))
            out["points_72h_overlap_with_all_domains"] = len(pts_utc & set(common))
    out.pop("_points_utc", None)
    return out


# --------------------------------------------------------------------------- #
# Audit statico HTML
# --------------------------------------------------------------------------- #
def _strip_tags(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s or "")
    return re.sub(r"\s+", " ", _html.unescape(s)).strip()


def select_options(html: str, select_id: str) -> list:
    m = re.search(r'<select[^>]*\bid="%s"[^>]*>(.*?)</select>' % re.escape(select_id), html, re.S)
    if not m:
        return []
    out = []
    for om in re.finditer(r"<option([^>]*)>(.*?)</option>", m.group(1), re.S):
        attrs = om.group(1) or ""
        vm = re.search(r'value="([^"]*)"', attrs)
        out.append({"value": vm.group(1) if vm else None, "label": _strip_tags(om.group(2)),
                    "selected": bool(re.search(r"\bselected\b", attrs))})
    return out


def _block_between(text: str, start: str, end: str) -> str:
    i = text.find(start)
    if i < 0:
        return ""
    j = text.find(end, i + len(start))
    if j < 0:
        return text[i:]
    return text[i:j + len(end)]


def parse_client_features(html: str, metadata: dict, engine: dict) -> dict:
    lines = html.splitlines()

    # ---- forecast details (modello puntuale) ----
    weather_opts = select_options(html, "weather-model-select")
    chart_opts = select_options(html, "chart-model-select")
    indici_opts = select_options(html, "indici-model-select")
    sel_default = re.search(r"var selectedWeatherModel\s*=\s*'([^']+)'", html)
    cov_fn = "function ecmwfHourlyCoverage(" in html
    cov_keys = []
    m = re.search(r"function ecmwfHourlyCoverage\(points\)\s*\{(.*?)\n    \}", html, re.S)
    if m:
        cov_keys = sorted(set(re.findall(r"\b(fields_total|fields_full|fields_partial|fields_null|fields_covered|cells_total|cells_null|null_pct|missing_fields)\b", m.group(1))))
    static_cov = []
    for i, ln in enumerate(lines, 1):
        for mm in re.finditer(r"(\d+)/(\d+)\s+(?:campi orari\s+)?coperti", ln):
            static_cov.append({"line": i, "fields_covered": int(mm.group(1)), "fields_total": int(mm.group(2)),
                               "text": ln.strip()[:220]})
        for mm in re.finditer(r"(\d+)[,.](\d+)%\s+celle nulle", ln):
            static_cov.append({"line": i, "null_pct": float(mm.group(1) + "." + mm.group(2)),
                               "text": ln.strip()[:220]})
    # testo unico "19/52 coperti, 63,9% celle nulle" (la seconda regex non cattura
    # se nella stessa riga c'e' gia' il primo match: la si cerca a parte).
    for i, ln in enumerate(lines, 1):
        mm = re.search(r"(\d+)/(\d+)\s+coperti,\s*(\d+)[,.](\d+)%\s+celle nulle", ln)
        if mm:
            static_cov.append({"line": i, "fields_covered": int(mm.group(1)), "fields_total": int(mm.group(2)),
                               "null_pct": float(mm.group(3) + "." + mm.group(4))})
    # dedupe per (line, fields, pct)
    seen = set()
    sc = []
    for x in static_cov:
        key = (x.get("line"), x.get("fields_covered"), x.get("fields_total"), x.get("null_pct"))
        if key in seen:
            continue
        seen.add(key)
        sc.append(x)
    wrapper = re.search(r'<div id="weather-model-wrapper"[^>]*style="([^"]*)"', html)
    hidden_default = bool(wrapper and "display:none" in wrapper.group(1).replace(" ", ""))
    forecast_details = {
        "weather_model_select_options": weather_opts,
        "weather_model_select_visible_only_dev": hidden_default,
        "selected_weather_model_default": sel_default.group(1) if sel_default else None,
        "dataset_models_covered": metadata.get("models_covered"),
        "dataset_models_derived": metadata.get("models_derived") or ["dual_best_ecmwf (derivato client)"],
        "dual_model_id": "dual_best_ecmwf",
        "dual_merge": "risk-preserving: mergeModelAnalyses (best_match + ecmwf_ifs) e livello = max dei livelli calcolati per modello",
        "ecmwf_hourly_coverage_function": cov_fn,
        "ecmwf_hourly_coverage_fields": cov_keys,
        "static_coverage_text": sc,
        "chart_model_select_options": chart_opts,
        "indici_model_select_options": indici_opts,
    }

    # ---- pannello ECMWF vs GFS ----
    mc_pos = html.find('<div class="model-compare-section">')
    mc_block = html[mc_pos:mc_pos + 4000] if mc_pos >= 0 else ""
    mc_title = re.search(r"<span>\s*([^<]*Comparazione[^<]*)</span>", mc_block)
    mc_sub = re.search(r"ECMWF vs GFS", mc_block)
    mode_opts = select_options(html, "model-compare-mode")
    const = {}
    for name in ("MODEL_COMPARE_DAYS",):
        mm = re.search(r"var %s\s*=\s*(\d+)" % name, html)
        const[name] = int(mm.group(1)) if mm else None
    for name in ("MODEL_COMPARE_DAILY_VARS", "MODEL_COMPARE_HOURLY_VARS"):
        mm = re.search(r"var %s\s*=\s*'([^']+)'" % name, html)
        const[name] = [x for x in mm.group(1).split(",") if x] if mm else []
    mc_url_models = sorted(set(re.findall(r"modelCompareUrl\(lat,\s*lon,\s*'([^']+)'\)", html)))
    mc_ds_models = sorted(set(re.findall(r"modelCompareDatasetModel\('([^']+)'", html)))
    mc_models_datasets = set(metadata.get("models_covered") or [])
    model_compare = {
        "present": "model-compare-section" in html and "modelCompareUrl" in html,
        "title": mc_title.group(1).strip() if mc_title else None,
        "subtitle_ecmwf_vs_gfs": bool(mc_sub),
        "mode_options": mode_opts,
        "days": const["MODEL_COMPARE_DAYS"],
        "daily_variables": const["MODEL_COMPARE_DAILY_VARS"],
        "hourly_variables": const["MODEL_COMPARE_HOURLY_VARS"],
        "models_requested": mc_url_models,
        "models_dataset_first_check": mc_ds_models,
        "endpoint_in_url_builder": "api.open-meteo.com/v1/forecast" in html[mc_block.find("modelCompareUrl") if False else html.find("function modelCompareUrl"):html.find("function modelCompareUrl") + 900],
        "gfs_in_dataset": "gfs_seamless" in mc_models_datasets,
        "ecmwf_in_dataset": "ecmwf_ifs" in mc_models_datasets,
        "dataset_first": "function modelCompareDatasetModel" in html,
        "manual_refresh": "function refreshModelComparison" in html,
        "refresh_button_present": 'id="model-compare-refresh"' in html,
        "cache_ttl_seconds_check_present": bool(re.search(r"modelCompareCache\[[^\]]+\][^;]{0,80}(Date\.now|expire|expires|ttl)", html)),
        "compare_is_map": False,
        "compare_is_table": "class=\"model-table\"" in html,
    }

    # ---- blocco FM2 ----
    fm_dom_m = re.search(r"var FM_DOMAINS = \[(.*?)\n\];", html, re.S)
    fm_domains = []
    if fm_dom_m:
        for mm in re.finditer(r"\{\s*id:\s*'([^']+)',\s*label:\s*'([^']+)',\s*group:\s*'([^']+)'\s*\}", fm_dom_m.group(1)):
            fm_domains.append({"id": mm.group(1), "label": mm.group(2), "group": mm.group(3)})
    fm_reg_m = re.search(r"var FM_REGIONS = \[(.*?)\n\];", html, re.S)
    fm_regions = []
    if fm_reg_m:
        for mm in re.finditer(r"\{\s*id:\s*'([^']+)',\s*label:\s*'([^']+)',\s*bbox:\s*(null|\[[^\]]*\])\s*\}", fm_reg_m.group(1)):
            bb = None if mm.group(3) == "null" else [float(x.strip()) for x in mm.group(3)[1:-1].split(",")]
            fm_regions.append({"id": mm.group(1), "label": mm.group(2), "bbox": bb})
    branch = _block_between(html, "var FM_DOMAIN_BRANCH_MAP = {", "};")
    branch_map = dict(re.findall(r"(\w+):\s*'([^']+)'", branch))
    hidden = _block_between(html, "var FM_DOMAIN_HIDDEN_VARS = {", "};")
    hidden_vars = {}
    for mm in re.finditer(r"(\w+):\s*\[([^\]]*)\]", hidden):
        hidden_vars[mm.group(1)] = re.findall(r"'([^']+)'", mm.group(2))
    cur = re.search(r"var FM_CURATED_VARS = \[(.*?)\];", html)
    curated = re.findall(r"'([^']+)'", cur.group(1)) if cur else []
    labels_blk = _block_between(html, "var FM_VAR_LABELS = {", "\n};")
    labels_n = len(re.findall(r"^\s*(\w+):\s*'", labels_blk, re.M))
    over_blk = _block_between(html, "var FM_COLOR_SCALE_OVERRIDES = {", "};")
    overrides_n = len(re.findall(r"\b\w+:\s*FM_\w+_COLOR_SCALE\b", over_blk))
    dom_sel_tag = re.search(r"<select[^>]*id=\"fm-domain-select\"[^>]*>", html)
    var_sel_tag = re.search(r"<select[^>]*id=\"fm-variable-select\"[^>]*>", html)
    reg_sel_tag = re.search(r"<select[^>]*id=\"fm-region-select\"[^>]*>", html)
    run_sel_tag = re.search(r"<select[^>]*id=\"fm-run-select\"[^>]*>", html)
    fm_block = ""
    a = html.find("// ================= MAPPE PREVISIONALI")
    b = html.find("// ================= 1.2.4.16 / 1.2.4.25 - ZONE A RISCHIO")
    if a >= 0 and b > a:
        fm_block = html[a:b]
    fm_kw = {k: len(re.findall(k, fm_block, re.I)) for k in
             ("confront", "affianc", "side-by-side", "fmCompare", "fmDiff", "fmSecond", "diffMap", "secondo dominio")}
    fm2 = {
        "domains": fm_domains,
        "domains_n": len(fm_domains),
        "regions": fm_regions,
        "regions_n": len(fm_regions),
        "branch_map": branch_map,
        "domain_hidden_vars": hidden_vars,
        "curated_vars_n": len(curated),
        "var_labels_n": labels_n,
        "color_scale_overrides_n": overrides_n,
        "single_domain_select": bool(dom_sel_tag and "multiple" not in dom_sel_tag.group(0).lower()),
        "single_variable_select": bool(var_sel_tag and "multiple" not in var_sel_tag.group(0).lower()),
        "single_region_select": bool(reg_sel_tag and "multiple" not in reg_sel_tag.group(0).lower()),
        "single_run_select": bool(run_sel_tag and "multiple" not in run_sel_tag.group(0).lower()),
        "fm_block_comparison_keyword_counts": fm_kw,
        "side_by_side_map_present": False,
        "difference_map_present": False,
    }

    # ---- modulo Ensemble ----
    def block_const(start, end):
        i = html.find(start)
        if i < 0:
            return ""
        j = html.find(end, i + len(start))
        return html[i:j + len(end)] if j >= 0 else html[i:]

    ens_models_blk = block_const("const ENS_MODELS = {", "\n    };")
    ens_models = []
    for mm in re.finditer(r"(\w+):\s*\{\s*label:\s*'([^']+)',\s*api:\s*'([^']+)',\s*days:\s*\[([^\]]+)\]\s*\}", ens_models_blk):
        ens_models.append({"key": mm.group(1), "label": mm.group(2), "api": mm.group(3),
                           "days": [int(x.strip()) for x in mm.group(4).split(",") if x.strip()]})
    ens_vars_blk = block_const("const ENS_VARS = [", "\n    ];")
    ens_vars_ids = re.findall(r"\{\s*id:\s*'([^']+)'", ens_vars_blk)
    ens_derived = len(re.findall(r"derived:\s*true", ens_vars_blk))
    ens_model_vars_blk = block_const("const ENS_MODEL_VARS = {", "\n    };")
    ens_model_vars = {}
    for mm in re.finditer(r"(\w+):\s*\[([^\]]*)\]", ens_model_vars_blk):
        ens_model_vars[mm.group(1)] = re.findall(r"'([^']+)'", mm.group(2))
    ens_det_blk = block_const("const ENS_DET_MODELS = {", "\n    };")
    ens_det = {}
    for mm in re.finditer(r"(\w+):\s*\{\s*api:\s*'([^']+)',\s*label:\s*'([^']+)'\s*\}", ens_det_blk):
        ens_det[mm.group(1)] = {"api": mm.group(2), "label": mm.group(3)}
    api_base = re.search(r"const ENS_API_BASE\s*=\s*'([^']+)'", html)
    timeout = re.search(r"const ENS_TIMEOUT_MS\s*=\s*(\d+)", html)
    rain_thr = re.search(r"const ENS_RAIN_THRESHOLD_MM\s*=\s*([0-9.]+)", html)
    stats_blk = block_const("function ensStatsFrom(members, N) {", "\n    }")
    stats_keys = sorted(set(re.findall(r"\b(min|max|p25|p75)\s*=\s*new Array", stats_blk)))
    ens_body_hidden = bool(re.search(r'<div[^>]*id="ens-body"[^>]*\bhidden\b', html))
    ens_state_open_false = bool(re.search(r"const ensState = \{[^}]*open:\s*false", html, re.S))
    ensemble = {
        "present": "ENS_API_BASE" in html and bool(ens_models),
        "endpoint": api_base.group(1) if api_base else None,
        "models": ens_models,
        "models_n": len(ens_models),
        "model_vars": {k: v for k, v in ens_model_vars.items()},
        "model_vars_counts": {k: len(v) for k, v in ens_model_vars.items()},
        "vars_total": len(ens_vars_ids),
        "vars_direct": len(ens_vars_ids) - ens_derived,
        "vars_derived": ens_derived,
        "vars_ids": ens_vars_ids,
        "det_models": ens_det,
        "det_models_n": len(ens_det),
        "timeout_ms": int(timeout.group(1)) if timeout else None,
        "rain_threshold_mm": float(rain_thr.group(1)) if rain_thr else None,
        "stats_keys_from_members": stats_keys,
        "mean_series_from_api": "mean: meanArr.slice(0)" in html,
        "dynamic_member_detection": "_member(" in html or "_member\\\\(" in html or "member(\\d+)$" in html or "member(\\\\d+)$" in html,
        "accordion_closed_default": ens_body_hidden and ens_state_open_false,
        "on_demand_fetch": "if (!ensState.open) return;" in html,
        "session_memory_cache_only": "ensState.cache = data" in html and "localStorage" not in block_const("const ensState = {", "let ensHover"),
        "point_location_only": "ensResolveLocation()" in html,
        "map_ensemble_present": False,
        "calibrated_probability_claimed": False,
    }
    return {
        "forecast_details": forecast_details,
        "model_compare_panel": model_compare,
        "fm2_maps": fm2,
        "ensemble_module": ensemble,
    }


# --------------------------------------------------------------------------- #
# Unita' e nomi
# --------------------------------------------------------------------------- #
def _fm2_unit(engine: dict, var: str):
    return engine["color_scales"].get(var) or (engine.get("unit_fallback") or {}).get(var)


def _canonical_unit(u):
    if u is None:
        return None
    s = str(u).strip()
    if " (" in s:
        s = s.split(" (", 1)[0].strip()
    return s


def units_and_naming(points_payload: dict, engine: dict, common: dict) -> dict:
    models = list(points_payload.get("models") or [])
    points_fields = set()
    for p in (points_payload.get("points") or [])[:1]:
        for m in models:
            h = (((p.get("models") or {}).get(m) or {}).get("hourly") or {})
            points_fields |= {k for k, v in h.items() if isinstance(v, list)}
    daily_fields = set()
    if points_payload.get("points"):
        for m in models:
            d = (((points_payload["points"][0].get("models") or {}).get(m) or {}).get("daily") or {})
            daily_fields |= {k for k, v in d.items() if isinstance(v, list)}
    fm2_union = set()
    for d in engine["domains"]:
        fm2_union |= set(engine["published_vars"][d])
    # copertura dei due modelli per campo (non-null > 0) per indicare se il
    # confronto col dato FM2 e' possibile per ENTRAMBI i modelli del dataset.
    cov = {}
    for m in models:
        cov[m] = coverage_for_level(points_payload.get("points") or [], m, "hourly")
    mapping = []
    for f in sorted(points_fields):
        fmv = POINTS_TO_FM2.get(f)
        if fmv and fmv in fm2_union:
            pu = POINTS_UNITS.get(f)
            fu = _fm2_unit(engine, fmv)
            cu_p, cu_f = _canonical_unit(pu), _canonical_unit(fu)
            conv_factor = 1.0
            conversion = None
            if cu_p == "km/h" and cu_f == "m/s":
                conv_factor = 1.0 / 3.6
                conversion = "km/h * (1/3.6) = m/s"
            entry = {
                "points_field": f,
                "fm2_var": fmv,
                "same_name": f == fmv,
                "points_unit": pu,
                "fm2_unit": fu,
                "units_equal": cu_p == cu_f,
                "raw_units_equal": pu == fu,
                "conversion_to_fm2": conversion,
                "factor_to_fm2": _round(conv_factor, 8),
                "points_model_non_null": {m: (cov[m]["per_field"].get(f, {}).get("non_null", 0) > 0) for m in models},
                "fm2_published_domains_n": sum(1 for d in engine["domains"] if fmv in engine["published_vars"][d]),
            }
            mapping.append(entry)
    only_points = sorted(f for f in points_fields if not (POINTS_TO_FM2.get(f) in fm2_union))
    mapped_fm = {POINTS_TO_FM2[f] for f in points_fields if POINTS_TO_FM2.get(f) in fm2_union}
    only_fm2 = sorted(v for v in fm2_union if v not in mapped_fm)
    name_mismatch = [x for x in mapping if not x["same_name"]]
    unit_mismatch = [x for x in mapping if not x["units_equal"]]
    return {
        "points_hourly_fields_n": len(points_fields),
        "points_daily_fields_n": len(daily_fields),
        "fm2_union_published_vars_n": len(fm2_union),
        "points_to_fm2_comparable_n": len(mapping),
        "points_to_fm2_mapping": mapping,
        "name_mismatches": [{"points_field": x["points_field"], "fm2_var": x["fm2_var"], "points_unit": x["points_unit"], "fm2_unit": x["fm2_unit"]} for x in name_mismatch],
        "unit_mismatches": [{"points_field": x["points_field"], "fm2_var": x["fm2_var"], "points_unit": x["points_unit"], "fm2_unit": x["fm2_unit"], "conversion_to_fm2": x["conversion_to_fm2"], "factor_to_fm2": x["factor_to_fm2"]} for x in unit_mismatch],
        "only_in_points_hourly": only_points,
        "only_in_fm2": only_fm2,
        "comparable_without_conversion_n": sum(1 for x in mapping if x["units_equal"]),
        "comparable_with_conversion_n": sum(1 for x in mapping if not x["units_equal"]),
        "extended_fields_map": {k: {"points_field": v, "fm2_var": POINTS_TO_FM2.get(v), "points_unit": POINTS_UNITS.get(v), "fm2_unit": _fm2_unit(engine, POINTS_TO_FM2.get(v, ""))} for k, v in EXTENDED_POINT_FIELDS.items()},
        "points_units_source": "default Open-Meteo (nessun wind_speed_unit in scripts/common.py fetch_source_batch) + EXTENDED_UNITS/HOURLY_OPTIONAL_UNITS di common.py",
        "fm2_units_source": "scripts/forecast_v2/color_scales.json (light.unit) e indici fm2-rendered",
    }


# --------------------------------------------------------------------------- #
# Costruzione audit
# --------------------------------------------------------------------------- #
def build_audit(root: Path, html: str | None = None, points: str | None = None,
                metadata: str | None = None, extended: str | None = None,
                provinces: str | None = None, fm2_live: str | None = None) -> dict:
    root = Path(root)
    html_path = resolve_app_html(root, html)
    points_path = Path(points) if points else root / "data" / "latest" / "meteorisk-points.json"
    if points and not points_path.is_absolute():
        points_path = root / points_path
    meta_path = Path(metadata) if metadata else root / "data" / "latest" / "metadata.json"
    if metadata and not meta_path.is_absolute():
        meta_path = root / meta_path
    ext_path = Path(extended) if extended else root / "data" / "latest" / "hourly_extended.json"
    if extended and not ext_path.is_absolute():
        ext_path = root / ext_path
    prov_path = Path(provinces) if provinces else root / "data" / "latest" / "meteorisk-provinces.json"
    if provinces and not prov_path.is_absolute():
        prov_path = root / prov_path
    snap_path = Path(fm2_live) if fm2_live else root / "docs" / "MODEL_COMPARISON_FM2_LIVE.json"
    if fm2_live and not snap_path.is_absolute():
        snap_path = root / snap_path

    html_text = html_path.read_text(encoding="utf-8", errors="replace")
    points_payload = json.loads(points_path.read_text(encoding="utf-8"))
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    ext = json.loads(ext_path.read_text(encoding="utf-8")) if ext_path.exists() else {}
    prov = json.loads(prov_path.read_text(encoding="utf-8")) if prov_path.exists() else {}
    snapshot = json.loads(snap_path.read_text(encoding="utf-8")) if snap_path.exists() else None
    engine = load_engine_constants(root)
    common = load_common_constants(root)
    ver = read_meta_version(root)
    models = list(points_payload.get("models") or [])
    pts = points_payload.get("points") or []
    first_bm = (((pts[0].get("models") or {}).get("best_match") or {}).get("hourly") or {}) if pts else {}
    hours = len(next((v for v in first_bm.values() if isinstance(v, list)), []) or [])

    # copertura
    hourly_cov = {m: coverage_for_level(pts, m, "hourly") for m in models}
    daily_cov = {m: coverage_for_level(pts, m, "daily") for m in models}
    ext_cov = analyse_extended(ext)
    # dai per-field via i campi null/partial
    cov_block = {
        "points_hourly": {
            "fields_total": hourly_cov.get("best_match", {}).get("fields_total"),
            "models": hourly_cov,
        },
        "points_daily": {
            "fields_total": daily_cov.get("best_match", {}).get("fields_total"),
            "models": daily_cov,
        },
        "points_extended": ext_cov,
        "points_hourly_optional": points_payload.get("hourly_optional"),
        "fm2_engine_published": {
            d: {"n": engine["published_counts"][d], "vars": engine["published_vars"][d]}
            for d in engine["domains"]
        },
        "fm2_live": analyse_fm2_live(snapshot, engine) if snapshot else {"available": False},
    }

    # geometria
    it_bbox = tuple(engine.get("italy_bbox") or ITALY_BBOX)
    geom = geometry_block(engine, it_bbox, snapshot)

    # tempo
    ta = time_alignment(points_payload, meta, snapshot)

    # diff
    dfs = diff_stats(pts)

    # client
    feats = parse_client_features(html_text, meta, engine)

    # verifica testo statico copertura vs misura live
    live_cov = hourly_cov.get("ecmwf_ifs", {})
    static_vs_live = []
    seen_check = set()
    for x in feats["forecast_details"]["static_coverage_text"]:
        if x.get("fields_covered") is not None:
            key = ("fields", x.get("line"), x["fields_covered"], x["fields_total"])
            if key not in seen_check:
                seen_check.add(key)
                static_vs_live.append({
                    "kind": "fields", "line": x.get("line"),
                    "static_fields": "%s/%s" % (x["fields_covered"], x["fields_total"]),
                    "live_fields": "%s/%s" % (live_cov.get("fields_covered"), live_cov.get("fields_total")),
                    "fields_match": x["fields_covered"] == live_cov.get("fields_covered") and x["fields_total"] == live_cov.get("fields_total"),
                })
        if x.get("null_pct") is not None:
            key = ("null_pct", x.get("line"), x["null_pct"])
            if key not in seen_check:
                seen_check.add(key)
                static_vs_live.append({
                    "kind": "null_pct", "line": x.get("line"),
                    "static_null_pct": x["null_pct"], "live_null_pct": live_cov.get("null_pct"),
                    "match": abs(x["null_pct"] - float(live_cov.get("null_pct") or 0)) < 0.05,
                })
    feats["forecast_details"]["static_text_vs_live"] = static_vs_live

    # inventario
    inv_prov = {}
    if prov:
        provs = prov.get("provinces") or []
        inv_prov = {
            "province_count": prov.get("province_count") or len(provs),
            "selected_point_rule": (provs[0].get("selected_point") if provs and isinstance(provs[0], dict) else None) is not None,
            "generated_at": prov.get("generated_at"),
        }
        if provs and isinstance(provs[0], dict) and isinstance(provs[0].get("selected_point"), dict):
            inv_prov["selected_point_keys"] = sorted(provs[0]["selected_point"].keys())
    simple_path = root / "data" / "latest" / "simple_hourly.json"
    simple = {}
    if simple_path.exists():
        sj = json.loads(simple_path.read_text(encoding="utf-8"))
        simple = {"model": sj.get("model"), "hours": len(sj.get("hours") or []), "fields": sj.get("fields"), "generated_at": sj.get("generated_at")}

    # elenco dei campi del dataset con i due modelli
    inventory = {
        "points_dataset": {
            "models": models,
            "models_derived": ["dual_best_ecmwf"],
            "models_covered_metadata": meta.get("models_covered"),
            "point_count": len(pts),
            "hourly_hours": hours,
            "forecast_days": meta.get("forecast_days"),
            "hourly_fields": hourly_cov.get("best_match", {}).get("fields_total"),
            "daily_fields": daily_cov.get("best_match", {}).get("fields_total"),
            "timezone": meta.get("timezone"),
            "time_base": meta.get("time_base"),
            "day0": meta.get("day0"),
            "generated_at": points_payload.get("generated_at") or meta.get("generated_at"),
            "run_info": meta.get("run_info"),
            "fetch_timestamps": meta.get("fetch_timestamps"),
            "update_strategy": meta.get("update_strategy"),
            "hourly_optional": points_payload.get("hourly_optional"),
            "simple_hourly": simple,
            "provinces": inv_prov,
        },
        "fm2": {
            "domains": engine["domains"],
            "domain_source_model": {d: engine["native_source"].get(d, d) for d in engine["domains"]},
            "native_domains": sorted(engine["native_source"].keys()),
            "native_points": engine["native_points"],
            "published_vars": engine["published_vars"],
            "published_var_counts": engine["published_counts"],
            "common_vars_all_domains": sorted(set.intersection(*[set(engine["published_vars"][d]) for d in engine["domains"]])) if engine["domains"] else [],
            "risk_vars_total": len(engine["risk_vars"]),
            "risk_vars_10hpa": engine["risk_vars_10hpa"],
            "risk_vars_swe_and_window6h": engine["risk_vars_swe_window"],
            "exact_allowlist_domains": engine["exact_allowlist_domains"],
            "color_scales_version": engine["color_scales_version"],
            "color_scales_units": engine["color_scales"],
            "units_fallback": engine.get("unit_fallback") or {},
            "units_fallback_source": "forecast_v2_engine.py: WIND_DIRECTION_STEP ('direzione meteorologica in gradi') e VARIABLE_STEP wind_u/v_component_10hPa ('0.1 m/s')",
            "renderer_composite_vars": engine.get("composite_domains") or {},
            "renderer_composite_regions": engine.get("composite_regions") or {},
            "renderer_color_scale_extras": sorted(set(engine["scale_keys"]) - set(engine["risk_vars"])),
        },
        "open_meteo": {
            "data_spatial": {
                "host": engine["s3_host"],
                "base": engine["s3_base"],
                "list_prefix": engine["s3_list_prefix"],
                "v2_out": engine["v2_out"],
                "domains": {d: {"source_domain": engine["native_source"].get(d, d),
                                "native": d in engine["native_source"]} for d in engine["domains"]},
            },
            "forecast_api": {
                "endpoint": common.get("endpoint"),
                "dual_models": common.get("dual_models"),
                "hourly_params_count": common.get("hourly_params_count"),
                "daily_params": common.get("daily_params"),
                "optional_params": common.get("optional_params"),
                "optional_units": common.get("optional_units"),
                "publish_days": common.get("publish_days"),
                "forecast_days_requested": common.get("forecast_days_requested"),
                "extended_start_hour": common.get("extended_start_hour"),
                "extended_hours": common.get("extended_hours"),
                "extended_fields": common.get("extended_fields"),
                "extended_units": common.get("extended_units"),
                "timezone": common.get("timezone"),
            },
            "ensemble_api": {
                "endpoint": feats["ensemble_module"].get("endpoint"),
                "models": [m["api"] for m in feats["ensemble_module"].get("models") or []],
                "models_n": feats["ensemble_module"].get("models_n"),
                "det_models": feats["ensemble_module"].get("det_models"),
            },
        },
    }

    # stato §14
    status = [
        {"ambito": "Inventario dei modelli presenti nei dati (points 2 modelli + dual derivato; FM2 7 domini; API Open-Meteo forecast/ensemble; data_spatial)", "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Copertura reale per modello (points: ECMWF %s/%s campi, %.1f%% celle nulle; best_match %s/%s; FM2 var_order 17-41; FM2 rendered 16-35)" % (
            live_cov.get("fields_covered"), live_cov.get("fields_total"), float(live_cov.get("null_pct") or 0),
            hourly_cov.get("best_match", {}).get("fields_covered"), hourly_cov.get("best_match", {}).get("fields_total")),
         "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Unita', nomi e conversioni (km/h->m/s; nomi diversi points<->FM2; unita' coerenti in FM2)", "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Griglie, bbox, proiezioni e stessa area (aree sferiche, intersezioni, step km, regioni rendered)", "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Allineamento temporale (fusi, reference_time, valid_times comuni, lead time)", "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Confronto numerico best_match vs ecmwf_ifs sul dataset live (stesse celle, stessi campi)", "stato": "COMPLETATO E VERIFICATO"},
        {"ambito": "Modalita' A - mappa affiancata (2+ modelli contemporaneamente)", "stato": "NON IMPLEMENTATO"},
        {"ambito": "Modalita' B - mappa differenza fra due modelli", "stato": "NON IMPLEMENTATO"},
        {"ambito": "Modalita' C - profilo locale multi-modello (grafico sovrapposto)", "stato": "PARZIALMENTE IMPLEMENTATO"},
        {"ambito": "Modalita' D - confronto ensemble (modulo client 7 modelli a punto; manca ensemble su mappa)", "stato": "PARZIALMENTE IMPLEMENTATO"},
        {"ambito": "Verifica storica dei modelli / statistica di skill (§7.4)", "stato": "BLOCCATO DA DATI MANCANTI"},
        {"ambito": "UI/HTML: implementazione delle modalita' di confronto (proposte, HTML non toccato)", "stato": "NON IMPLEMENTATO"},
        {"ambito": "Sintesi intervento 7 (audit + deliverable + script/JSON/test; UI non modificata)", "stato": "PARZIALMENTE IMPLEMENTATO"},
    ]
    for row in status:
        assert row["stato"] in ALLOWED_STATES

    limitations = [
        "Il confronto numerico best_match vs ecmwf_ifs e' una fotografia del dataset live (%s, %s, %d ore, %d punti): non e' una climatologia ne' una verifica di skill." % (
            points_payload.get("generated_at"), meta.get("day0"), hours, len(pts)),
        "ECMWF IFS nel dataset puntuale copre %s/%s campi orari (%.1f%% celle nulle; 33 campi vuoti al 100%%); sui campi mancanti (livelli di pressione, freezing level, lifted/k index) non esiste confronto numerico." % (
            live_cov.get("fields_covered"), live_cov.get("fields_total"), float(live_cov.get("null_pct") or 0)),
        "visibility e total_column_integrated_water_vapour sono identici cella per cella nei due modelli (22032/22032): non sono utilizzabili come prova di accordo/disaccordo fra modelli.",
        "Le 4 modalita' §7.3 non sono state implementate nell'HTML: mappa affiancata e mappa differenza non esistono; il pannello 'ECMWF vs GFS' e' una tabella puntuale e GFS non e' nel dataset (solo API); il grafico orario seleziona un solo modello.",
        "FM2: nessun archivio storico oltre le 3 run in fm2-rendered; i 7 domini hanno reference_time diversi e valid_times comuni (tutti e 7) pari a %s nello snapshot; dwd_icon_d2 copre solo il %.2f%% del bbox Italia." % (
            (cov_block["fm2_live"].get("common_valid_times_all_domains") or {}).get("n") if snapshot else "n/d",
            100.0 * (geom["domains"].get("dwd_icon_d2", {}).get("italy_coverage_fraction") or 0.0)),
        "Alcune variabili pubblicate dal motore non sono renderizzate negli indici fm2-rendered (wind_direction_* in tutte le regioni; per ECMWF anche rain, weather_code, freezing_level_height, 10 hPa u/v/dir): per una mappa affiancata su quelle variabili serve il render o la lettura dei frame .om.",
        "Nessuna verifica storica previsione-osservazione per modello e' presente nel repository: §7.4 non e' valutabile e nessun modello viene dichiarato migliore.",
        "Lo snapshot live FM2 e' un input datato (%s): i conteggi di run/frame/valid_times cambiano a ogni run; lo sha256 dello snapshot e' registrato in generated_from." % (snapshot.get("fetched_at") if snapshot else None),
    ]
    next_steps = [
        "UI A: pannello a due riquadri sincronizzati (stessa variabile, regione, run o stesso valid_time) usando i WebP esistenti per dominio/regione; badge run/lead per dominio; N/D dichiarato fuori copertura (dwd_icon_d2 sotto 43.18N).",
        "UI B: mappa differenza calcolata dai campi numerici (.om) su una griglia comune (es. italia 0.05/0.1 gradi), non dai colori dei WebP; unita' FM2 gia' coerenti; maschera fuori copertura e avviso se i reference_time differiscono.",
        "UI C: grafico multi-modello sovrapposto sul punto usando il dataset (best_match + ecmwf_ifs sui 19 campi coperti; n.d. dove ECMWF e' nullo) e, opzionalmente, GFS via API dichiarando la richiesta di rete.",
        "UI D: mantenere il modulo ensemble a punto; per l'ensemble su mappa servono prodotti pre-aggregati (media/percentili/spread) lato server oppure i membri grezzi (~64 MB/frame raw per ECMWF 50 membri, studio work_pretemp_models/REPORT.md).",
        "Verifica §7.4: archivio previsioni per modello + osservazioni alla stessa ora di validita' e metriche per lead (stesso schema del ledger nowcast); senza archivio nessun modello puo' essere dichiarato migliore.",
    ]

    generated_from = {
        "app_html": html_path.name,
        "app_html_sha256": sha256_file(html_path),
        "app_version": ver.get("app_version"),
        "app_build": ver.get("app_build"),
        "app_release_date": ver.get("app_release_date"),
        "points": str(points_path.name),
        "points_sha256": sha256_file(points_path),
        "points_generated_at": points_payload.get("generated_at"),
        "points_day0": meta.get("day0"),
        "metadata_sha256": sha256_file(meta_path),
        "extended_sha256": sha256_file(ext_path) if ext_path.exists() else None,
        "provinces_sha256": sha256_file(prov_path) if prov_path.exists() else None,
        "fm2_live_snapshot": snap_path.name if snapshot else None,
        "fm2_live_snapshot_sha256": sha256_file(snap_path) if snapshot else None,
        "fm2_live_fetched_at": snapshot.get("fetched_at") if snapshot else None,
    }
    return {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "generated_from": generated_from,
        "inventory": inventory,
        "client_features": feats,
        "coverage": cov_block,
        "units_and_naming": units_and_naming(points_payload, engine, common),
        "geometry": geom,
        "time_alignment": ta,
        "diff_stats": dfs,
        "validation_status_14": status,
        "limitations": limitations,
        "next_steps_proposals": next_steps,
        "reproduce": {
            "command": "python -m scripts.quality.model_comparison --fm2-live docs/MODEL_COMPARISON_FM2_LIVE.json --out docs/MODEL_COMPARISON.json",
            "options": {
                "root": "radice del repository",
                "html": "HTML attivo (default da VERSION APP_FILE)",
                "points": "data/latest/meteorisk-points.json",
                "metadata": "data/latest/metadata.json",
                "extended": "data/latest/hourly_extended.json",
                "provinces": "data/latest/meteorisk-provinces.json",
                "fm2_live": "snapshot live FM2 (manifest latest.json dei 7 domini + indici fm2-rendered)",
            },
            "deterministic": True,
        },
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Audit confronto simultaneo dei modelli (sezione 7)")
    p.add_argument("--root", default=None, help="radice del repository (default: dedotta dal file)")
    p.add_argument("--html", default=None, help="HTML attivo (default: VERSION APP_FILE)")
    p.add_argument("--points", default=None, help="meteorisk-points.json")
    p.add_argument("--metadata", default=None, help="metadata.json")
    p.add_argument("--extended", default=None, help="hourly_extended.json")
    p.add_argument("--provinces", default=None, help="meteorisk-provinces.json")
    p.add_argument("--fm2-live", default=None, help="snapshot live FM2 (optional)")
    p.add_argument("--out", default=None, help="file JSON di output (default docs/MODEL_COMPARISON.json)")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(_ROOT).resolve()
    out = Path(args.out) if args.out else root / "docs" / "MODEL_COMPARISON.json"
    if not out.is_absolute():
        out = root / out
    audit = build_audit(root, html=args.html, points=args.points, metadata=args.metadata,
                        extended=args.extended, provinces=args.provinces, fm2_live=args.fm2_live)
    text = json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print(json.dumps({
        "out": str(out), "bytes": len(text.encode("utf-8")), "schema": SCHEMA,
        "sha256": sha256_bytes(text.encode("utf-8")),
        "ecmwf_hourly": "%s/%s (%.1f%% null)" % (
            audit["coverage"]["points_hourly"]["models"]["ecmwf_ifs"]["fields_covered"],
            audit["coverage"]["points_hourly"]["models"]["ecmwf_ifs"]["fields_total"],
            audit["coverage"]["points_hourly"]["models"]["ecmwf_ifs"]["null_pct"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
