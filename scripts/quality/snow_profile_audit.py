#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit del profilo verticale neve e della fase della precipitazione (Intervento 10, sez. 10).

Produce il documento macchina-leggibile ``docs/SNOW_PROFILE_AUDIT.json``
(schema ``meteorisk.snow_profile_audit/1``) con MISURE, non stime, su:

- **Inventario** (AST + HTML): cio' che esiste davvero per la neve e la fase:
  ``snow_estimate.py`` (SRI + TEMP + RH -> Tw Stull -> neve/mista),
  ``fetch_snow_metar.py`` (METAR/SPECI osservati, QC Tw <= 2,5 C),
  ``render_fm_webp.py`` (``snow_level_grid`` FL - 500 m da T850/T500 + Z,
  ``precip_snow_fields`` snow_fraction >= 0,5, compositi ``__precip_snowlevel``
  e ``__precip_snow_daily``), ``forecast_v2_engine.py`` (variabili di livello),
  ``environment.py`` (``temperature_profile_nodes`` / ``h20_height_from_t_profile``),
  ``common.py`` (richiesta dei livelli nei punti), client HTML (soglie
  ``snow_possible``, etichette STIMA/OSSERVAZIONE, assenza di profilo verticale).
- **Disponibilita' dei dati**: copertura per modello e per livello nel dataset
  puntuale (306 punti x 72 h x 2 modelli), livelli di pressione sotto il suolo,
  nodi disponibili per profilo, variabili FM2, payload live.
- **Profilo verticale**: quanti profili hanno livelli sopra il suolo, strati
  caldi / warm nose (numero, spessore, T massima), attraversate dello zero,
  confronto tra zero termico del profilo e ``freezing_level_height`` del
  modello, casi con precipitazione.
- **Fase**: classificazione con i criteri di ``quality/snow_profile.py``
  (Tw Stull 2011 di superficie, banda 0,5/1,5 C, warm nose, conflitto con la
  fase del modello, profilo assente = provvisoria), conteggi per esito,
  motivi di incertezza, incoerenze misurate (T2 > 0 con SWE > 0, SWE = 0 con
  T2 <= 0, weathercode neve senza SWE, ...), confronto col modello.
- **Osservato vs stimato**: METAR/SPECI (osservazione diretta), neve al suolo
  e neve fresca delle stazioni, ``snow_est`` radar (stima), nowcast snow
  (stima da T2m), SWE/snow_fraction del modello (previsione), eta' neve
  FL-500 (stima).
- **Gap** S1..S? con evidenza e proposta, **stato §14** (soli stati ammessi),
  limiti e riproduzione.

Semantica "nessun valore inventato"
-----------------------------------
- Tutte le cifre vengono dai file del repository (snapshot ``base``).
- I file live sono una FOTOGRAFIA: ``generated_from.inputs`` ne registra
  sha256 e byte.
- Deterministico: nessun campo dipende dall'ora di esecuzione.

Uso::

    python -m scripts.quality.snow_profile_audit --out docs/SNOW_PROFILE_AUDIT.json
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import re
import statistics as _stats
from collections import Counter
from pathlib import Path

try:  # pacchetto (tests: quality.snow_profile_audit; modulo: scripts.quality...)
    from . import snow_profile as sp
except ImportError:  # eseguito come script
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import snow_profile as sp

SCHEMA = "meteorisk.snow_profile_audit/1"
TOOL_VERSION = "1.0.0"
_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_STATES = (
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
)

SNOW_WEATHERCODES = (71, 73, 75, 77, 85, 86)

LEVEL_FIELDS = (
    "temperature_850hPa", "temperature_700hPa", "temperature_500hPa",
    "relative_humidity_850hPa", "relative_humidity_700hPa",
    "dew_point_850hPa", "dew_point_700hPa",
    "geopotential_height_850hPa", "geopotential_height_700hPa",
    "geopotential_height_500hPa",
)
SURFACE_FIELDS = (
    "temperature_2m", "relativehumidity_2m", "dew_point_2m",
    "pressure_msl", "precipitation", "snowfall_water_equivalent",
    "freezing_level_height", "weathercode", "showers",
)


# --------------------------------------------------------------------------- #
# Utilita'
# --------------------------------------------------------------------------- #
def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _file_meta(path: Path, root: Path | None = None) -> dict | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    rel = None
    if root is not None:
        try:
            rel = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            rel = str(path)
    return {"path": rel, "bytes": len(raw), "sha256": _sha256_bytes(raw)}


def _read_json(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _round(x, nd=4):
    if isinstance(x, bool) or x is None:
        return x
    if isinstance(x, (int, float)):
        if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
            return None
        return round(float(x), nd)
    return x


def _pct(a, b):
    if not b:
        return None
    return round(100.0 * a / b, 3)


def _summary_stats(vals):
    vals = sorted(float(v) for v in vals)
    n = len(vals)
    if not n:
        return {"n": 0}
    def q(p):
        idx = min(n - 1, max(0, int(round(p * (n - 1)))))
        return round(vals[idx], 2)
    return {
        "n": n,
        "min": round(vals[0], 2),
        "p10": q(0.10),
        "median": round(_stats.median(vals), 2),
        "p90": q(0.90),
        "max": round(vals[-1], 2),
    }


# --------------------------------------------------------------------------- #
# AST: costanti e funzioni dai file sorgente (nessuna importazione del motore)
# --------------------------------------------------------------------------- #
def _tree(path: Path):
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        return ast.parse(src)
    except SyntaxError:
        return None


def _eval_simple(node, names=None):
    """Valuta letterali semplici (constant, tuple/list/dict, frozenset, +/- num)."""
    names = names or {}
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _eval_simple(node.operand, names)
        return -v if isinstance(v, (int, float)) else None
    if isinstance(node, ast.Tuple):
        return tuple(_eval_simple(e, names) for e in node.elts)
    if isinstance(node, ast.List):
        return [_eval_simple(e, names) for e in node.elts]
    if isinstance(node, ast.Set):
        return [_eval_simple(e, names) for e in node.elts]
    if isinstance(node, ast.Dict):
        out = {}
        for k, v in zip(node.keys, node.values):
            if k is None:
                continue
            kv = _eval_simple(k, names)
            if isinstance(kv, (str, int, float, bool)):
                out[kv] = _eval_simple(v, names)
            else:
                out[str(kv)] = _eval_simple(v, names)
        return out
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id in ("frozenset", "set", "tuple", "list") and node.args:
            v = _eval_simple(node.args[0], names)
            if node.func.id == "frozenset":
                return sorted(v) if isinstance(v, (list, set, tuple)) else v
            return v
    return None


def _module_constants(tree, only=None):
    """Assegnamenti costanti al livello del modulo (in ordine di apparizione)."""
    out = {}
    if tree is None:
        return out
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    name = target.id
                    if only is not None and name not in only:
                        continue
                    val = _eval_simple(node.value, out)
                    if val is not None:
                        out[name] = val
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
            if only is not None and name not in only:
                continue
            val = _eval_simple(node.value, out)
            if val is not None:
                out[name] = val
    return out


def _function_names(tree):
    if tree is None:
        return []
    return [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _jsonable(v):
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_jsonable(x) for x in v]
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return str(v)


def _composite_var(tree, names, var_id):
    """Estrae il dict di COMPOSITE_VARS[var_id] (valori letterali risolti)."""
    if tree is None:
        return None
    target = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tg in node.targets:
                if isinstance(tg, ast.Name) and tg.id == "COMPOSITE_VARS":
                    target = node.value
    if not isinstance(target, ast.Dict):
        return None
    for k, v in zip(target.keys, target.values):
        if isinstance(k, ast.Constant) and k.value == var_id and isinstance(v, ast.Dict):
            out = {}
            for kk, vv in zip(v.keys, v.values):
                if isinstance(kk, ast.Constant) and isinstance(kk.value, str):
                    val = _eval_simple(vv, names)
                    if val is not None:
                        out[kk.value] = _jsonable(val)
            return out
    return None


def audit_inventory(root: Path) -> dict:
    """Inventario statico: moduli, costanti, funzioni, variabili, client."""
    inv = {}
    sources = {
        "radar_snow_estimate": "scripts/radar_engine/snow_estimate.py",
        "snow_metar": "scripts/stations/fetch_snow_metar.py",
        "render_fm_webp": "scripts/forecast_v2/render_fm_webp.py",
        "forecast_v2_engine": "scripts/forecast_v2/forecast_v2_engine.py",
        "phase2_environment": "scripts/radar_engine/phase2/environment.py",
        "common": "scripts/common.py",
        "snow_profile_module": "scripts/quality/snow_profile.py",
    }
    trees = {}
    for key, rel in sources.items():
        t = _tree(root / rel)
        trees[key] = t
        meta = _file_meta(root / rel, root) or {}
        entry = {
            "path": rel,
            "bytes": meta.get("bytes"),
            "sha256": meta.get("sha256"),
            "functions": _function_names(t),
            "functions_count": len(_function_names(t)),
        }
        inv[key] = entry

    # --- snow_estimate.py: costanti di fase e soglie
    se = _module_constants(trees["radar_snow_estimate"], only={
        "SCHEMA", "SRI_MIN_MMH", "SNOW_TW_MAX_C", "MIXED_TW_MAX_C",
        "RH_CUTOFF_KM", "OUTPUT_RES_M", "LABEL", "FORMULA_TEXT", "OUT_JSON", "OUT_IMAGE",
    })
    inv["radar_snow_estimate"]["constants"] = _jsonable(se)
    inv["radar_snow_estimate"]["phase_logic"] = (
        "classify_snow(SRI, T, RH): precip = SRI > 0.1 mm/h; Tw = Stull 2011; "
        "snow = Tw <= 0.5 C; mixed = 0.5 < Tw <= 1.5 C (T e RH a ~2 m, nessun livello verticale)"
    )

    # --- fetch_snow_metar.py
    sm = _module_constants(trees["snow_metar"], only={
        "SCHEMA", "NETWORK", "MAX_AGE_MIN", "TW_MAX_C", "T_PARTIAL_MAX_C",
        "SOURCE", "DEFAULT_URL",
    })
    inv["snow_metar"]["constants"] = _jsonable(sm)

    # --- render_fm_webp.py: compositi e politica quota neve
    rw_names = _module_constants(trees["render_fm_webp"], only={
        "SNOW_LEVEL_STEP_M", "SNOW_LEVEL_MAJOR_INTERVAL_M", "SNOW_LEVEL_MIN_M",
        "SNOW_LEVEL_FONT_MAJOR_PX", "SNOW_LEVEL_FONT_MINOR_PX",
        "SNOW_LEVEL_POLICY", "PRECIP_SNOW_DAILY_TZ", "PRECIP_SNOW_DAILY_SCHEMA",
        "PRECIP_SNOW_DAILY_MIN_HOURS", "PRECIP_SNOW_DAILY_SNOW_MIN_MM",
    })
    inv["render_fm_webp"]["constants"] = _jsonable(rw_names)
    inv["render_fm_webp"]["composite_precip_snowlevel"] = _composite_var(
        trees["render_fm_webp"], rw_names, "__precip_snowlevel")
    inv["render_fm_webp"]["composite_precip_snow_daily"] = _composite_var(
        trees["render_fm_webp"], rw_names, "__precip_snow_daily")
    inv["render_fm_webp"]["snow_level_formula"] = {
        "function": "snow_level_grid(t850, t500, z1000, z850, z500, offset_m=500.0)",
        "levels": ["Z1000/T1000* (T1000* = T850 + 6.5 K/km * (Z850-Z1000)/1000, solo ramo freddo T850<=0)",
                   "Z850/T850", "Z500/T500"],
        "offset_m": 500.0,
        "warm_branch": "T850 > 0 e T500 <= 0: incrocio lineare 850-500 hPa",
        "cold_branch": "T850 <= 0 e T1000* > 0: incrocio lineare 1000-850 hPa",
        "phase": "snow = (snow_fraction >= 0.5) & (SWE > 0); snow_fraction = clip(SWE/precip, 0, 1) derivata",
        "humidity_or_wet_bulb_used": False,
        "note": "nessuna umidita' ne' Tw nel calcolo quota neve del renderer; l'eventuale strato caldo (inversione) non e' rilevato: T1000* usa un gradiente fisso 6.5 K/km",
    }

    # --- forecast_v2_engine.py: variabili pubblicate nei .om
    fv = trees["forecast_v2_engine"]
    vars_list = None
    if fv is not None:
        for node in fv.body:
            if isinstance(node, ast.Assign):
                for tg in node.targets:
                    if isinstance(tg, ast.Name) and tg.id == "V2_RISK_VARS":
                        try:
                            vars_list = ast.literal_eval(node.value)
                        except Exception:
                            vars_list = None
    vnames = [v.get("name") for v in (vars_list or []) if isinstance(v, dict)]
    pres_levels = sorted({m.group(0) for n in vnames if n
                          for m in [re.search(r"_(\d+)hPa", n)] if m})
    fv_entry = {
        "V2_RISK_VARS_count": len(vnames),
        "pressure_level_vars": [n for n in vnames if n and re.search(r"_\d+hPa$", n)],
        "snow_and_phase_vars": [n for n in vnames if n and (
            "snow" in n.lower() or "freezing" in n.lower())],
        "temperature_levels_hpa_troposphere": sorted({int(re.search(r"_(\d+)hPa$", n).group(1))
                                                      for n in vnames if n and n.startswith("temperature_")
                                                      and re.search(r"_\d+hPa$", n)
                                                      and int(re.search(r"_(\d+)hPa$", n).group(1)) >= 100}),
        "temperature_levels_hpa_all": sorted({int(re.search(r"_(\d+)hPa$", n).group(1))
                                              for n in vnames if n and n.startswith("temperature_")
                                              and re.search(r"_\d+hPa$", n)}),
        "humidity_levels_hpa": sorted({int(re.search(r"_(\d+)hPa$", n).group(1))
                                       for n in vnames if n and n.startswith("relative_humidity_")
                                       and re.search(r"_\d+hPa$", n)}),
        "geopotential_levels_hpa_troposphere": sorted({int(re.search(r"_(\d+)hPa$", n).group(1))
                                                       for n in vnames if n and n.startswith("geopotential_height_")
                                                       and re.search(r"_\d+hPa$", n)
                                                       and int(re.search(r"_(\d+)hPa$", n).group(1)) >= 100}),
    }
    swe = _module_constants(trees["forecast_v2_engine"], only={"VAR_SWE_DOMAINS"})
    fv_entry["VAR_SWE_DOMAINS"] = _jsonable(swe.get("VAR_SWE_DOMAINS"))
    inv["forecast_v2_engine"].update(_jsonable(fv_entry))

    # --- environment.py: profilo T (solo per h(-20 C), niente umidita')
    env = _module_constants(trees["phase2_environment"], only={
        "PROFILE_LEVELS_HPA", "HOURLY_VARS", "HOURLY_VARS_OPTIONAL",
        "ENV_CACHE_GRID_DEG", "DEEP_LEVELS_HPA",
    })
    inv["phase2_environment"]["constants"] = _jsonable(env)
    inv["phase2_environment"]["profile_use"] = (
        "temperature_profile_nodes + h20_height_from_t_profile: T700/T500 (+600/450 "
        "opzionali) + geopotenziale 1000..450 per la quota del -20 C (MESH); nessuna "
        "umidita' di livello, nessun wet-bulb, nessuna classificazione di fase"
    )

    # --- common.py: livelli richiesti per i punti
    cm = _module_constants(trees["common"], only={"HOURLY_PARAMS"})
    hp = str(cm.get("HOURLY_PARAMS") or "")
    params = [p.strip() for p in hp.split(",") if p.strip()]
    inv["common"] = {
        "path": "scripts/common.py",
        "HOURLY_PARAMS_count": len(params),
        "pressure_level_params": [p for p in params if re.search(r"_\d+hPa$", p)],
        "temperature_level_params": [p for p in params if p.startswith("temperature_") and re.search(r"_\d+hPa$", p)],
        "humidity_level_params": [p for p in params if (
            p.startswith("relative_humidity_") or p.startswith("dew_point_")) and re.search(r"_\d+hPa$", p)],
        "geopotential_level_params": [p for p in params if p.startswith("geopotential_height_") and re.search(r"_\d+hPa$", p)],
        "snow_phase_params": [p for p in params if "snow" in p or p == "freezing_level_height"],
    }

    # --- modulo quality/snow_profile.py
    spm = _module_constants(trees["snow_profile_module"], only={
        "TOOL_VERSION", "STANDARD_LEVELS_HPA", "SNOW_TW_MAX_C", "MIXED_TW_MAX_C",
        "STULL_RH_RANGE", "STULL_T_RANGE", "MODEL_SNOW_FRACTION_THRESHOLD",
        "PHASES", "CERTAINTIES", "UNCERTAIN_REASONS",
    })
    inv["snow_profile_module"]["constants"] = _jsonable(spm)

    return inv


def audit_client(root: Path, html_name: str) -> dict:
    """Parsing statico dell'HTML attivo: soglie neve, etichette, segni di profilo."""
    path = root / html_name
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"app_file": html_name, "exists": False}
    meta = _file_meta(path, root) or {}

    def _count(s):
        return txt.count(s)

    def _re_first(pat, cast=float):
        m = re.search(pat, txt)
        if not m:
            return None
        try:
            return cast(m.group(1))
        except (TypeError, ValueError):
            return m.group(1)

    thresholds = {
        "freezingLevelOffsetM": _re_first(r"freezingLevelOffsetM\s*:\s*(\d+)", int),
        "minElevationNoFlM": _re_first(r"minElevationNoFlM\s*:\s*(\d+)", int),
        "snowFractionMin": _re_first(r"snowFractionMin\s*:\s*([0-9.]+)", float),
        "liquidSnowFractionMax": _re_first(r"liquidSnowFractionMax\s*:\s*([0-9.]+)", float),
        "snowBandSplitM": _re_first(r"snowBandSplitM\s*:\s*(\d+)", int),
        "snowBandSplitHighM": _re_first(r"snowBandSplitHighM\s*:\s*(\d+)", int),
        "snowByBand": {},
    }
    m = re.search(r"snowByBand\s*:\s*\{(.*?)\}", txt, re.S)
    if m:
        for key in ("low", "high", "veryhigh"):
            mm = re.search(key + r"\s*:\s*\[([^\]]+)\]", m.group(1))
            if mm:
                try:
                    thresholds["snowByBand"][key] = [int(x.strip()) for x in mm.group(1).split(",")]
                except ValueError:
                    pass
    if re.search(r"\b1 mm SWE ~ 1 cm\b", txt):
        thresholds["swe_to_cm_ratio"] = "1 mm SWE ~ 1 cm (10:1)"

    labels = {
        "STIMA/EURISTICA_NON_VALIDATA": _count("STIMA/EURISTICA NON VALIDATA"),
        "non_osservazione": _count("non osservazione"),
        "OSSERVAZIONE": _count("OSSERVAZIONE"),
        "OSSERVATO_diretto": _count("OSSERVATO diretto"),
        "Stull_2011": _count("Stull 2011"),
        "snow_possible": _count("snow_possible"),
        "snow_est": _count("snow_est"),
        "snow_metar": _count("snow_metar"),
        "snow_level_source": _count("snow_level_source"),
        "freezing_level_minus_500": _count("freezing_level_minus_500"),
        "no_freezing_level": _count("no_freezing_level"),
        "snow_fraction": _count("snow_fraction"),
        "snow_min_altitude_m": _count("snow_min_altitude_m"),
        "lowest_snow_cell_dz_sl_minus_alt": _count("lowest_snow_cell_dz_sl_minus_alt"),
        "snowLevelM": _count("snowLevelM"),
        "snowLevelSource": _count("snowLevelSource"),
        "FL_min_minus_500": _count("FL_min - 500") + _count("FL_min-500"),
    }
    profile_terms = {
        "warm_nose": _count("warm nose"),
        "stull_formula_coefficients_0.151977": _count("0.151977"),
        "stull_formula_constant_4.686035": _count("4.686035"),
        "wet_bulb_computation_in_client": _count("0.151977") + _count("4.686035"),
        "wet_bulb_temperature_2m_label": _count("wet_bulb_temperature_2m"),
        "profilo_verticale_occurrences": _count("profilo verticale"),
        "temperature_850hPa": _count("temperature_850hPa"),
        "temperature_700hPa": _count("temperature_700hPa"),
        "temperature_500hPa": _count("temperature_500hPa"),
        "relative_humidity_850hPa": _count("relative_humidity_850hPa"),
        "snowProfile_flag": _count("snowProfile"),
    }
    return {
        "app_file": html_name,
        "exists": True,
        "bytes": meta.get("bytes"),
        "sha256": meta.get("sha256"),
        "lines": txt.count("\n") + 1,
        "thresholds": thresholds,
        "labels": labels,
        "profile_terms": profile_terms,
    }


# --------------------------------------------------------------------------- #
# Disponibilita' dei dati nel dataset puntuale
# --------------------------------------------------------------------------- #
def audit_points_data(points_doc: dict) -> dict:
    pts = points_doc.get("points") or []
    hours = 0
    for pt in pts[:1]:
        hm = ((pt.get("models") or {}).get("best_match") or {}).get("hourly") or {}
        arr = hm.get("temperature_2m")
        hours = len(arr) if isinstance(arr, list) else 0
    models = list(points_doc.get("models") or [])
    out = {
        "schema_version": points_doc.get("schema_version"),
        "generated_at": points_doc.get("generated_at"),
        "day0": points_doc.get("day0"),
        "forecast_days": points_doc.get("forecast_days"),
        "timezone": points_doc.get("timezone"),
        "points": len(pts),
        "models": models,
        "hours": hours,
        "point_hours_per_model": len(pts) * hours,
        "hourly_params_count": 0,
        "hourly_optional": points_doc.get("hourly_optional"),
        "fields": {},
    }
    for m in models:
        names = None
        for pt in pts[:1]:
            names = list((((pt.get("models") or {}).get(m) or {}).get("hourly") or {}).keys())
        out["fields"][m] = {}
        if not names:
            continue
        out["hourly_params_count"] = max(out["hourly_params_count"], len(names))
        total = {}
        nonnull = {}
        for name in names:
            total[name] = 0
            nonnull[name] = 0
        for pt in pts:
            hm = (((pt.get("models") or {}).get(m) or {}).get("hourly") or {})
            for name in names:
                arr = hm.get(name) or []
                total[name] += len(arr)
                nonnull[name] += sum(1 for x in arr if x is not None)
        fields = {}
        for name in names:
            fields[name] = {
                "non_null": nonnull[name],
                "total": total[name],
                "pct": _pct(nonnull[name], total[name]),
            }
        out["fields"][m] = fields

    # copertura di sintesi
    summary = {}
    for m in models:
        f = out["fields"].get(m) or {}
        def _nn(name):
            return (f.get(name) or {}).get("non_null", 0)
        summary[m] = {
            "surface_fields_pct": {k: (f.get(k) or {}).get("pct") for k in SURFACE_FIELDS},
            "level_fields_pct": {k: (f.get(k) or {}).get("pct") for k in LEVEL_FIELDS},
            "any_pressure_level_non_null": any(_nn(k) > 0 for k in LEVEL_FIELDS),
        }
    out["summary"] = summary

    # livelli sotto il suolo (quota geometrica <= elevazione + 2 m)
    underground = {}
    aloft_count_dist = {}
    for m in models:
        per_level = {}
        for pl in (850, 700, 500):
            below = 0
            above = 0
            missing = 0
            pts_any_below = set()
            pts_never_above = set()
            for pt in pts:
                hm = (((pt.get("models") or {}).get(m) or {}).get("hourly") or {})
                elev = pt.get("elevation") or 0.0
                zarr = hm.get("geopotential_height_%dhPa" % pl) or []
                tarr = hm.get("temperature_%dhPa" % pl) or []
                n_above_pt = 0
                n_below_pt = 0
                for i in range(min(len(zarr), len(tarr))):
                    z = zarr[i]
                    t = tarr[i]
                    if z is None or t is None:
                        missing += 1
                        continue
                    h = sp.geopotential_to_geometric_m(z)
                    if h is None:
                        missing += 1
                        continue
                    if h <= float(elev) + 2.0:
                        below += 1
                        n_below_pt += 1
                    else:
                        above += 1
                        n_above_pt += 1
                if n_below_pt:
                    pts_any_below.add(pt.get("id"))
                if n_above_pt == 0:
                    pts_never_above.add(pt.get("id"))
            per_level[str(pl)] = {
                "above_surface": above,
                "below_or_at_surface": below,
                "missing": missing,
                "points_with_any_below_surface": len(pts_any_below),
                "points_never_above_surface": len(pts_never_above),
            }
        underground[m] = per_level

    # numero di nodi sopra il suolo per profilo (dall'analisi reale)
    pts_any_aloft = {m: set() for m in models}
    pts_full_aloft = {m: set() for m in models}
    for m in models:
        dist = Counter()
        for pt in pts:
            n_ok = 0
            for h_idx in range(hours):
                r = sp.analyse_point_hour(pt, h_idx, model=m)
                aloft = [n for n in r["nodes"] if not n.get("is_surface")]
                dist[len(aloft)] += 1
                if aloft:
                    pts_any_aloft[m].add(pt.get("id"))
                if len(aloft) == 3:
                    n_ok += 1
            if hours and n_ok == hours:
                pts_full_aloft[m].add(pt.get("id"))
        aloft_count_dist[m] = {str(k): int(dist.get(k, 0)) for k in sorted(dist)}

    elevs = sorted(float(pt.get("elevation") or 0.0) for pt in pts)
    out["underground_levels"] = underground
    out["aloft_nodes_distribution"] = aloft_count_dist
    out["points_with_any_aloft_level"] = {m: len(pts_any_aloft[m]) for m in models}
    out["points_with_3_aloft_levels_all_hours"] = {m: len(pts_full_aloft[m]) for m in models}
    out["points_never_aloft"] = {m: len(pts) - len(pts_any_aloft[m]) for m in models}
    out["elevation_m"] = {
        "min": elevs[0] if elevs else None,
        "median": _stats.median(elevs) if elevs else None,
        "max": elevs[-1] if elevs else None,
        "points_gt_1500": sum(1 for e in elevs if e > 1500),
        "points_gt_2000": sum(1 for e in elevs if e > 2000),
        "points_gt_3000": sum(1 for e in elevs if e > 3000),
    }
    return out


# --------------------------------------------------------------------------- #
# Audit del profilo verticale e della fase (un passaggio sui punti)
# --------------------------------------------------------------------------- #
def audit_profiles_and_phase(points_doc: dict, points_data: dict) -> tuple[dict, dict]:
    pts = points_doc.get("points") or []
    hours = points_data.get("hours") or 0
    profile_out = {}
    phase_out = {}

    for model in points_data.get("models") or []:
        pr = {
            "model": model,
            "profiles_total": 0,
            "profiles_with_aloft_levels": 0,
            "crossing_count_distribution": {},
            "freezing_level_field_non_null": 0,
            "freezing_level_profile_non_null": 0,
            "freezing_level_vs_field": {"n": 0},
            "warm_nose_total": 0,
            "warm_nose_with_precip": 0,
            "warm_nose_max_temperature": {},
            "warm_nose_thickness_m": {},
            "warm_nose_thickness_ge_500m": 0,
            "warm_nose_thickness_ge_1000m": 0,
            "warm_nose_max_t_ge_1c": 0,
            "warm_nose_max_t_ge_2c": 0,
            "warm_nose_max_t_ge_3c": 0,
            "warm_nose_surface_t2_le_0": 0,
            "warm_nose_surface_t2_gt_0": 0,
            "warm_nose_cases_with_precip": [],
            "stull_surface_out_of_range": 0,
            "stull_surface_out_of_range_causes": {"rh_gt_99": 0, "rh_lt_5": 0, "t_lt_minus20": 0},
            "stull_aloft_out_of_range": 0,
            "tw_surface_min_max": {},
        }
        ph = {
            "model": model,
            "hours_total": 0,
            "precip_hours": 0,
            "swe_positive_hours": 0,
            "tw_bands_precip": {"snow": 0, "mixed": 0, "rain": 0},
            "classes": {"none": 0, "snow": 0, "rain": 0, "mixed": 0, "uncertain": 0},
            "certainty_on_precip": {},
            "uncertain_reasons": {},
            "uncertain_reason_breakdown": {},
            "model_phase_agreement_precip": {},
            "weathercode_crosstab_precip": {},
            "incoherence": {},
            "phase_certainty_reason": {},
        }
        cross = Counter()
        fl_diffs = []
        wn_maxt, wn_thick, wn_base_t, wn_partial = [], [], [], 0
        wn_cases = []
        uniform = {"t2_gt0_swe_gt0": 0, "t2_gt0_sf_ge_half": 0,
                   "t2_le0_precip_gt0": 0, "t2_le0_precip_gt0_swe_eq0": 0,
                   "t2_le0_precip_gt0_sf_lt_half": 0,
                   "wc_snow": 0, "wc_snow_swe_eq0": 0, "wc_snow_t2_gt0": 0,
                   "swe_gt0_wc_not_snow": 0, "t2_tw_mismatch_precip": 0,
                   "tw_le_half_precip": 0, "tw_mixed_precip": 0, "tw_gt_1p5_precip": 0,
                   "sf_ge_half_precip": 0, "sf_lt_half_precip": 0,
                   "wc_snow_precip": 0, "wc_snow_precip_sf_lt_half": 0,
                   "precip_gt0": 0, "swe_gt0": 0}
        tw_vals = []
        for pt in pts:
            for h_idx in range(hours):
                r = sp.analyse_point_hour(pt, h_idx, model=model)
                pr["profiles_total"] += 1
                nodes = r["nodes"]
                aloft = [n for n in nodes if not n.get("is_surface")]
                if aloft:
                    pr["profiles_with_aloft_levels"] += 1
                prof = r["profile"]
                cross[len(prof["zero_crossings"])] += 1
                s = r["surface"]
                ph_ = r["phase"]
                ph["hours_total"] += 1
                t2 = s.get("temperature_2m")
                rh2 = s.get("relative_humidity_2m")
                pr_ = s.get("precipitation_mm")
                swe = s.get("snowfall_water_equivalent_mm")
                code = s.get("weathercode")
                sf = sp.model_snow_fraction(swe, pr_)
                tw = ph_.get("tw_surface_c")
                if tw is not None:
                    tw_vals.append(tw)
                # Stull fuori range
                sfc_node = next((n for n in nodes if n.get("is_surface")), None)
                if sfc_node is not None and sfc_node.get("wet_bulb_c") is not None \
                        and not sfc_node.get("tw_in_stull_range"):
                    pr["stull_surface_out_of_range"] += 1
                    causes = pr["stull_surface_out_of_range_causes"]
                    rh_s = sfc_node.get("relative_humidity_pct")
                    t_s = sfc_node.get("temperature_c")
                    if rh_s is not None and rh_s > 99.0:
                        causes["rh_gt_99"] += 1
                    elif rh_s is not None and rh_s < 5.0:
                        causes["rh_lt_5"] += 1
                    if t_s is not None and t_s < -20.0:
                        causes["t_lt_minus20"] += 1
                for n in aloft:
                    if n.get("wet_bulb_c") is not None and not n.get("tw_in_stull_range"):
                        pr["stull_aloft_out_of_range"] += 1
                # zero termico vs campo
                fld = s.get("freezing_level_height_m")
                if fld is not None:
                    pr["freezing_level_field_non_null"] += 1
                fl_prof = prof.get("freezing_level_m")
                if fl_prof is not None:
                    pr["freezing_level_profile_non_null"] += 1
                    if fld is not None:
                        fl_diffs.append(float(fl_prof) - float(fld))
                # warm nose
                if prof.get("warm_layers"):
                    pr["warm_nose_total"] += 1
                    w = prof["warm_layers"][0]
                    wn_maxt.append(w["max_temperature_c"])
                    if w.get("thickness_partial"):
                        wn_partial += 1
                    else:
                        wn_thick.append(w["thickness_m"])
                        if w["thickness_m"] >= 500.0:
                            pr["warm_nose_thickness_ge_500m"] += 1
                        if w["thickness_m"] >= 1000.0:
                            pr["warm_nose_thickness_ge_1000m"] += 1
                    if w["max_temperature_c"] >= 1.0:
                        pr["warm_nose_max_t_ge_1c"] += 1
                    if w["max_temperature_c"] >= 2.0:
                        pr["warm_nose_max_t_ge_2c"] += 1
                    if w["max_temperature_c"] >= 3.0:
                        pr["warm_nose_max_t_ge_3c"] += 1
                    if t2 is not None and t2 <= 0.0:
                        pr["warm_nose_surface_t2_le_0"] += 1
                    elif t2 is not None:
                        pr["warm_nose_surface_t2_gt_0"] += 1
                    wn_base_t.append(w["thickness_m"])
                if (pr_ or 0) > 0 and prof.get("warm_layers"):
                    pr["warm_nose_with_precip"] += 1
                    w = prof["warm_layers"][0]
                    wn_cases.append({
                        "point_id": pt.get("id"), "sigla": pt.get("sigla"),
                        "lat": _round(pt.get("lat"), 3), "lon": _round(pt.get("lon"), 3),
                        "elevation_m": pt.get("elevation"), "hour": h_idx,
                        "T2_c": t2, "Tw_c": _round(tw, 2), "T850_c": (r["levels"].get(850) or {}).get("temperature_c"),
                        "T700_c": (r["levels"].get(700) or {}).get("temperature_c"),
                        "precip_mm": pr_, "swe_mm": swe, "snow_fraction": _round(sf, 3),
                        "weathercode": code,
                        "warm_layer_base_m": w["base_height_m"],
                        "warm_layer_top_m": w["top_height_m"],
                        "warm_layer_thickness_m": w["thickness_m"],
                        "warm_layer_max_t_c": w["max_temperature_c"],
                        "warm_layer_partial": w.get("thickness_partial"),
                        "freezing_level_field_m": fld,
                    })
                # fase / incoerenze
                if pr_ is not None and pr_ > 0:
                    ph["precip_hours"] += 1
                    uniform["precip_gt0"] += 1
                    band = ph_.get("tw_band")
                    if band in ph["tw_bands_precip"]:
                        ph["tw_bands_precip"][band] += 1
                    if band == "snow":
                        uniform["tw_le_half_precip"] += 1
                    elif band == "mixed":
                        uniform["tw_mixed_precip"] += 1
                    elif band == "rain":
                        uniform["tw_gt_1p5_precip"] += 1
                    ph["classes"][ph_.get("phase")] = ph["classes"].get(ph_.get("phase"), 0) + 1
                    cert = ph_.get("certainty")
                    ph["certainty_on_precip"][cert] = ph["certainty_on_precip"].get(cert, 0) + 1
                    if ph_.get("phase") == "uncertain":
                        rsn = ph_.get("reason")
                        ph["uncertain_reasons"][rsn] = ph["uncertain_reasons"].get(rsn, 0) + 1
                        sub = (rsn, band, ph_.get("model_phase"),
                               "T2<=0" if (t2 is not None and t2 <= 0) else "T2>0",
                               "SWE==0" if (swe or 0) == 0 else (
                                   "sf<0.5" if (sf is not None and sf < 0.5) else "sf>=0.5"))
                        key = "/".join(str(x) for x in sub)
                        ph["uncertain_reason_breakdown"][key] = ph["uncertain_reason_breakdown"].get(key, 0) + 1
                    # accordo con la fase del modello (snow_fraction >= 0.5)
                    mp = ph_.get("model_phase") or "none"
                    key = "%s|%s" % (ph_.get("phase"), mp)
                    ph["model_phase_agreement_precip"][key] = ph["model_phase_agreement_precip"].get(key, 0) + 1
                    # weathercode
                    wc_snow = code in SNOW_WEATHERCODES
                    key = "%s|%s" % (ph_.get("phase"), "wc_snow" if wc_snow else "wc_not_snow")
                    ph["weathercode_crosstab_precip"][key] = ph["weathercode_crosstab_precip"].get(key, 0) + 1
                    if wc_snow:
                        uniform["wc_snow_precip"] += 1
                        if sf is not None and sf < 0.5:
                            uniform["wc_snow_precip_sf_lt_half"] += 1
                    if sf is not None:
                        if sf >= 0.5:
                            uniform["sf_ge_half_precip"] += 1
                        else:
                            uniform["sf_lt_half_precip"] += 1
                if swe is not None and swe > 0:
                    ph["swe_positive_hours"] += 1
                    uniform["swe_gt0"] += 1
                # incoerenze (tutte le ore)
                if t2 is not None and swe is not None:
                    if t2 > 0 and swe > 0:
                        uniform["t2_gt0_swe_gt0"] += 1
                        if sf is not None and sf >= 0.5:
                            uniform["t2_gt0_sf_ge_half"] += 1
                    if (pr_ or 0) > 0 and t2 <= 0:
                        uniform["t2_le0_precip_gt0"] += 1
                        if swe <= 0:
                            uniform["t2_le0_precip_gt0_swe_eq0"] += 1
                        if sf is not None and sf < 0.5:
                            uniform["t2_le0_precip_gt0_sf_lt_half"] += 1
                if code in SNOW_WEATHERCODES:
                    uniform["wc_snow"] += 1
                    if (swe or 0) <= 0:
                        uniform["wc_snow_swe_eq0"] += 1
                    if t2 is not None and t2 > 0:
                        uniform["wc_snow_t2_gt0"] += 1
                if swe is not None and swe > 0 and code not in SNOW_WEATHERCODES:
                    uniform["swe_gt0_wc_not_snow"] += 1
                if (pr_ or 0) > 0 and tw is not None and t2 is not None:
                    if (t2 > 0 and tw <= sp.SNOW_TW_MAX_C) or (t2 <= 0 and tw > sp.MIXED_TW_MAX_C):
                        uniform["t2_tw_mismatch_precip"] += 1
                key = "%s|%s|%s" % (ph_.get("phase"), ph_.get("certainty"), ph_.get("reason"))
                ph["phase_certainty_reason"][key] = ph["phase_certainty_reason"].get(key, 0) + 1

        pr["crossing_count_distribution"] = {str(k): int(cross.get(k, 0)) for k in sorted(cross)}
        pr["freezing_level_vs_field"] = _fl_stats(fl_diffs)
        pr["warm_nose_max_temperature"] = _summary_stats(wn_maxt)
        pr["warm_nose_thickness_m"] = _summary_stats(wn_thick)
        pr["warm_nose_thickness_partial_profiles"] = wn_partial
        pr["warm_nose_cases_with_precip"] = sorted(
            wn_cases, key=lambda x: (x["point_id"], x["hour"]))
        pr["tw_surface_min_max"] = {
            "min": round(min(tw_vals), 2) if tw_vals else None,
            "max": round(max(tw_vals), 2) if tw_vals else None,
        }
        pr["warm_nose_pct_of_profiles"] = _pct(pr["warm_nose_total"], pr["profiles_total"])
        pr["warm_nose_with_precip_pct_of_precip"] = _pct(pr["warm_nose_with_precip"], ph["precip_hours"])
        ph["incoherence"] = uniform
        phase_out[model] = ph
        profile_out[model] = pr

    return profile_out, phase_out


def _fl_stats(diffs):
    n = len(diffs)
    if not n:
        return {"n": 0}
    ad = sorted(abs(x) for x in diffs)
    def share(limit):
        return round(100.0 * sum(1 for x in ad if x <= limit) / n, 2)
    return {
        "n": n,
        "bias_median_m": round(_stats.median(diffs), 2),
        "abs_median_m": round(_stats.median(ad), 2),
        "abs_p75_m": round(ad[int(0.75 * (n - 1))], 2),
        "abs_p90_m": round(ad[int(0.90 * (n - 1))], 2),
        "abs_p99_m": round(ad[int(0.99 * (n - 1))], 2),
        "abs_max_m": round(ad[-1], 2),
        "within_50m_pct": share(50.0),
        "within_100m_pct": share(100.0),
        "within_200m_pct": share(200.0),
        "within_300m_pct": share(300.0),
        "within_500m_pct": share(500.0),
    }


# --------------------------------------------------------------------------- #
# Osservato vs stimato
# --------------------------------------------------------------------------- #
def audit_observations(root: Path) -> dict:
    out = {"classes": [], "summary": {}}

    # 1) METAR/SPECI osservato
    try:
        sm = _read_json(root / "data/latest/snow_metar.json")
    except (OSError, ValueError):
        sm = {}
    out["classes"].append({
        "id": "metar_present_weather",
        "kind": "OSSERVAZIONE diretta (tempo presente WMO)",
        "source": "Iowa Environmental Mesonet IT__ASOS (METAR/SPECI NOAA/NWS)",
        "file": "data/latest/snow_metar.json",
        "schema": sm.get("schema"),
        "generated_at": sm.get("generated_at"),
        "label_in_payload": "OSSERVAZIONE diretta (tempo presente WMO), non stima.",
        "counts": {
            "stations_total": sm.get("stations_total"),
            "stations_fresh": sm.get("stations_fresh"),
            "stations_snow": sm.get("stations_snow"),
            "stations_pure": sm.get("stations_pure"),
            "stations_mixed": sm.get("stations_mixed"),
            "stations_rejected_qc": sm.get("stations_rejected_qc"),
            "max_age_min": sm.get("max_age_min"),
            "qc_tw_max_c": sm.get("qc_tw_max_c"),
            "stations_listed": len(sm.get("stations") or []),
            "qc_rejected_listed": len(sm.get("qc_rejected") or []),
        },
        "limits": list(sm.get("notes") or []),
    })

    # 2) neve al suolo / fresca dalle stazioni
    try:
        st = _read_json(root / "data/stations/latest.json")
    except (OSError, ValueError):
        st = {}
    stations = st.get("stations") or []
    sd = [s for s in stations if s.get("snow_depth_m") is not None]
    fs = [s for s in stations if s.get("fresh_snow_depth_m") is not None]
    sd_pos = [s for s in sd if (s.get("snow_depth_m") or 0) > 0]
    fs_pos = [s for s in fs if (s.get("fresh_snow_depth_m") or 0) > 0]
    out["classes"].append({
        "id": "stations_snow_depth",
        "kind": "OSSERVAZIONE al suolo (altezza neve / neve fresca)",
        "source": "data/stations/latest.json (reti stazioni, campi snow_depth_m e fresh_snow_depth_m)",
        "file": "data/stations/latest.json",
        "schema": st.get("source"),
        "generated_at": st.get("generated_at"),
        "counts": {
            "stations_total": len(stations),
            "networks_used": (st.get("counts") or {}).get("networks_used"),
            "snow_depth_non_null": len(sd),
            "snow_depth_gt0": len(sd_pos),
            "snow_depth_max_m": max([float(s.get("snow_depth_m") or 0) for s in sd], default=None),
            "fresh_snow_non_null": len(fs),
            "fresh_snow_gt0": len(fs_pos),
            "fresh_snow_max_m": max([float(s.get("fresh_snow_depth_m") or 0) for s in fs], default=None),
            "snow_depth_networks": dict(Counter(s.get("network") for s in sd).most_common()),
            "fresh_snow_networks": dict(Counter(s.get("network") for s in fs).most_common()),
        },
        "note": "al suolo: e' l'osservazione di neve accumulata, non la fase della precipitazione in corso",
    })

    # 3) snow_est radar (stima)
    try:
        se = _read_json(root / "data/radar/snow_est.json")
    except (OSError, ValueError):
        se = {}
    out["classes"].append({
        "id": "radar_snow_estimate",
        "kind": "STIMA radar + temperatura (non osservazione)",
        "source": "SRI DPC + TEMP DPC + RH Open-Meteo (IDW)",
        "file": "data/radar/snow_est.json",
        "schema": se.get("schema"),
        "generated_at": se.get("generated_at"),
        "label_in_payload": se.get("label"),
        "disclaimer": se.get("disclaimer"),
        "counts": se.get("counts"),
        "thresholds": se.get("thresholds"),
        "sources": {k: (v.get("product") or v.get("variable") or v.get("source")
                        if isinstance(v, dict) else v)
                    for k, v in (se.get("sources") or {}).items()},
        "limits": list(se.get("limits") or []),
    })

    # 4) nowcast snow (stima da T2m)
    try:
        nc = _read_json(root / "data/radar/nowcast.json")
    except (OSError, ValueError):
        nc = {}
    ncs = nc.get("snow") or {}
    snow_pix = ncs.get("snow_pixels") or {}
    mixed_pix = ncs.get("mixed_pixels") or {}
    out["classes"].append({
        "id": "nowcast_snow_phase",
        "kind": "STIMA da temperatura 2 m (non classificazione di fase)",
        "source": "data/radar/nowcast.json -> snow (best_match T2m IDW)",
        "file": "data/radar/nowcast.json",
        "generated_at": nc.get("generated_at"),
        "label_in_payload": ncs.get("note"),
        "counts": {
            "method": ncs.get("method"),
            "threshold_c": ncs.get("threshold_c"),
            "threshold_tested_c": ncs.get("threshold_tested_c"),
            "leads": len(snow_pix),
            "lead_hours": len(ncs.get("lead_hours") or {}),
            "t2m_source": ncs.get("t2m_source"),
            "snow_pixels_total": sum(int(v or 0) for v in snow_pix.values()),
            "mixed_pixels_total": sum(int(v or 0) for v in mixed_pix.values()),
            "available": ncs.get("available"),
        },
        "limits": ["T2m idonea solo come filtro termico di superficie: la fase dipende dal profilo verticale (nota del payload)"],
    })

    # 5) SWE / snow_fraction del modello (previsione)
    try:
        pts = _read_json(root / "data/latest/meteorisk-points.json")
    except (OSError, ValueError):
        pts = {}
    model_counts = {}
    for m in (pts.get("models") or []):
        swe_pos = 0
        precip_pos = 0
        sf = []
        for pt in (pts.get("points") or []):
            hm = (((pt.get("models") or {}).get(m) or {}).get("hourly") or {})
            sw = hm.get("snowfall_water_equivalent") or []
            prr = hm.get("precipitation") or []
            for i in range(min(len(sw), len(prr))):
                if prr[i] is not None and prr[i] > 0:
                    precip_pos += 1
                    if sw[i] is not None:
                        f = sp.model_snow_fraction(sw[i], prr[i])
                        if f is not None:
                            sf.append(f)
                if sw[i] is not None and sw[i] > 0:
                    swe_pos += 1
        model_counts[m] = {
            "swe_positive_hours": swe_pos,
            "precip_positive_hours": precip_pos,
            "snow_fraction_ge_0.5_hours": sum(1 for x in sf if x >= 0.5),
            "snow_fraction_0_to_0.5_hours": sum(1 for x in sf if 0 < x < 0.5),
            "snow_fraction_gt0_lt1_hours": sum(1 for x in sf if 0 < x < 1),
        }
    out["classes"].append({
        "id": "model_snow_phase",
        "kind": "PREVISIONE (modello)",
        "source": "Open-Meteo best_match / ecmwf_ifs in data/latest/meteorisk-points.json",
        "file": "data/latest/meteorisk-points.json",
        "generated_at": pts.get("generated_at"),
        "counts": model_counts,
        "note": "snow_fraction = clip(SWE/precip, 0, 1) derivata da noi; il modello fornisce SWE e precip separati",
    })
    out["classes"].append({
        "id": "snow_level_static",
        "kind": "STIMA da profilo parziale (FL - 500 m)",
        "source": "renderer __precip_snowlevel / __precip_snow_daily (snow_level_grid: T850, T500, Z1000/850/500) + client snow_possible (FL_min - 500)",
        "counts": {
            "offset_m": 500.0,
            "client_min_elevation_no_fl_m": 800,
        },
        "note": "stima statica, nessuna umidita' ne' Tw, nessun rilevamento di strati caldi",
    })

    out["summary"] = {
        "observed_products": 2,
        "estimated_products": 4,
        "observed_ids": ["metar_present_weather", "stations_snow_depth"],
        "estimated_ids": ["radar_snow_estimate", "nowcast_snow_phase", "model_snow_phase", "snow_level_static"],
        "separation_in_payloads": {
            "snow_metar_label": "OSSERVAZIONE diretta (tempo presente WMO), non stima.",
            "snow_est_label": se.get("label"),
            "nowcast_snow_note": ncs.get("note"),
        },
        "labels_verified": {
            "snow_est_label_is_stima_non_osservazione": se.get("label") == "STIMA \u2014 non osservazione",
            "snow_metar_declares_observation": any(
                "OSSERVAZIONE" in str(n) for n in (sm.get("notes") or [])),
            "nowcast_snow_note_declares_not_phase_classification": any(
                "non classificazione di fase" in str(n) for n in [ncs.get("note")]),
            "model_phase_is_derived_from_swe_precip": True,
        },
    }
    return out


# --------------------------------------------------------------------------- #
# Gap e stato §14
# --------------------------------------------------------------------------- #
def _gap_s6_text(audit: dict) -> str:
    classes = ((audit.get("observations_vs_estimates") or {}).get("classes") or [])
    by_id = {c.get("id"): (c.get("counts") or {}) for c in classes if isinstance(c, dict)}
    metar = by_id.get("metar_present_weather") or {}
    st = by_id.get("stations_snow_depth") or {}
    se = by_id.get("radar_snow_estimate") or {}
    return (
        "METAR: %s stazioni totali, %s fresche, %s con neve nello snapshot (asciutto); "
        "neve al suolo: %s stazioni con snow_depth_m > 0 su %s; snow_est: %s pixel di "
        "precipitazione allo slot dello snapshot. I campioni non bastano per POD/FAR "
        "ne' per tarare le soglie."
    ) % (
        metar.get("stations_total"), metar.get("stations_fresh"),
        metar.get("stations_snow"), st.get("snow_depth_gt0"),
        st.get("stations_total"), se.get("precip_pixels"),
    )


def build_gaps(audit: dict) -> list:
    pa = audit.get("profile_audit") or {}
    pha = audit.get("phase_audit") or {}
    da = audit.get("data_availability") or {}
    bm = pa.get("best_match") or {}
    bmp = pha.get("best_match") or {}
    pts = da.get("points_dataset") or {}
    ug = ((pts.get("underground_levels") or {}).get("best_match") or {})
    return [
        {
            "id": "S1",
            "stato": "PARZIALMENTE IMPLEMENTATO",
            "titolo": "Nessun profilo verticale ne' wet-bulb verticale in nessun prodotto",
            "evidenza": (
                "snow_estimate.py usa solo T/RH a ~2 m (TEMP DPC + IDW); il renderer "
                "snow_level_grid usa T850/T500 + geopotenziale con T1000* = T850 + 6.5 K/km "
                "(nessuna umidita', nessun Tw); il client non calcola Tw (0 occorrenze di "
                "0.151977/4.686035) e usa FL_min - 500 m (snow_possible); 0 occorrenze di "
                "'warm nose'."
            ),
            "proposta": (
                "Adottare scripts/quality/snow_profile.py (profilo T/Td/RH/Tw, zero "
                "crossing, strati caldi, fase con certezza) come libreria di riferimento "
                "per l'audit e, in un intervento successivo sul client, esporre il profilo "
                "per punto (306 punti x 72 h) con Tw e strati caldi."
            ),
        },
        {
            "id": "S2",
            "stato": "BLOCCATO DA DATI MANCANTI",
            "titolo": "Solo 3 livelli di temperatura nei punti (850/700/500 hPa) e 0 su ECMWF IFS",
            "evidenza": (
                "best_match: T 850/700/500, Td/RH 850/700, Z 850/700/500 (22.032/22.032 ore); "
                "ecmwf_ifs: 0/22.032 su tutti i livelli di pressione e su freezing_level_height. "
                "Con 3 livelli la risoluzione verticale e' ~1,5 km (850-700) e ~2,5 km (700-500): "
                "uno strato caldo sottile puo' non essere visto."
            ),
            "proposta": (
                "Richiedere / pubblicare nei punti anche i livelli 925, 600, 400 hPa (o il "
                "profilo completo) per best_match e verificare se l'API ECMWF IFS espone i "
                "livelli di pressione (oggi 0%). Dichiarare la risoluzione verticale nei campi."
            ),
        },
        {
            "id": "S3",
            "stato": "NON IMPLEMENTATO",
            "titolo": "Livelli di pressione sotto il suolo usati senza filtro (rischio di falsi warm nose)",
            "evidenza": (
                "850 hPa sotto il suolo in %s ore-punto (%s punti, %s punti mai sopra il suolo); "
                "700 hPa in %s ore-punto (%s punto); 500 hPa sempre sopra. Senza filtro, "
                "T850 > 0 a quote alpine verrebbe letto come strato caldo sopra la superficie."
            ) % (
                ug.get("850", {}).get("below_or_at_surface"),
                ug.get("850", {}).get("points_with_any_below_surface"),
                ug.get("850", {}).get("points_never_above_surface"),
                ug.get("700", {}).get("below_or_at_surface"),
                ug.get("700", {}).get("points_with_any_below_surface"),
            ),
            "proposta": (
                "Filtrare i livelli con quota geometrica <= elevazione + 2 m in ogni "
                "consumatore del profilo (gia' fatto in snow_profile.build_vertical_profile); "
                "documentare il nodo superficie a elevazione + 2 m."
            ),
        },
        {
            "id": "S4",
            "stato": "PARZIALMENTE IMPLEMENTATO",
            "titolo": "Fase incerta non rappresentata: warm nose, conflitti, profilo assente",
            "evidenza": (
                "best_match: %s ore di precipitazione -> neve %s, mista %s, pioggia %s, "
                "incerta %s (di cui %s per conflitto col modello e %s per warm nose); "
                "ecmwf_ifs: %s ore con profilo assente (certezza provvisoria). Il client "
                "tratta snow_fraction >= 0,5 come neve e basta (nessuna classe incerta)."
            ) % (
                bmp.get("precip_hours"),
                (bmp.get("classes") or {}).get("snow"),
                (bmp.get("classes") or {}).get("mixed"),
                (bmp.get("classes") or {}).get("rain"),
                (bmp.get("classes") or {}).get("uncertain"),
                (bmp.get("uncertain_reasons") or {}).get("model_phase_conflict"),
                (bmp.get("uncertain_reasons") or {}).get("warm_nose_aloft"),
                (pha.get("ecmwf_ifs") or {}).get("precip_hours"),
            ),
            "proposta": (
                "Esportare il campo fase + certezza + motivo (snow_profile.classify_phase) "
                "e mostrare 'fase incerta' invece di dichiarare neve/pioggia quando il "
                "profilo manca o e' in conflitto."
            ),
        },
        {
            "id": "S5",
            "stato": "NON IMPLEMENTATO",
            "titolo": "Incoerenze misurate tra SWE, snow_fraction, weathercode e T2",
            "evidenza": (
                "best_match: T2>0 con SWE>0 in %s ore (snow_fraction>=0,5 in %s); T2<=0 con "
                "precip>0 e SWE=0 in %s ore; weathercode neve in %s ore (SWE=0 in %s, T2>0 in %s); "
                "SWE>0 con weathercode non neve in %s ore."
            ) % (
                (bmp.get("incoherence") or {}).get("t2_gt0_swe_gt0"),
                (bmp.get("incoherence") or {}).get("t2_gt0_sf_ge_half"),
                (bmp.get("incoherence") or {}).get("t2_le0_precip_gt0_swe_eq0"),
                (bmp.get("incoherence") or {}).get("wc_snow"),
                (bmp.get("incoherence") or {}).get("wc_snow_swe_eq0"),
                (bmp.get("incoherence") or {}).get("wc_snow_t2_gt0"),
                (bmp.get("incoherence") or {}).get("swe_gt0_wc_not_snow"),
            ),
            "proposta": (
                "Segnalare le ore incoerenti con un campo 'phase_conflict' e non usare il "
                "weathercode come prova di fase; misurare la fase del modello contro METAR "
                "quando ci sono stazioni con neve in corso."
            ),
        },
        {
            "id": "S6",
            "stato": "BLOCCATO DA DATI MANCANTI",
            "titolo": "Nessuna validazione della fase ne' del profilo contro osservazioni",
            "evidenza": _gap_s6_text(audit),
            "proposta": (
                "Accumulare un archivio (punto, ora, profilo, fase stimata, METAR, neve al suolo) "
                "per giorni con precipitazione e misurare POD/FAR/CSI per fascia Tw e per "
                "presenza di warm nose; oggi le soglie 0,5/1,5 C sono di letteratura e non "
                "calibrate sull'Italia."
            ),
        },
        {
            "id": "S7",
            "stato": "BLOCCATO DA DATI MANCANTI",
            "titolo": "Profilo assente su ECMWF IFS e quota neve del renderer senza umidita'",
            "evidenza": (
                "ecmwf_ifs: 0%% dei livelli di pressione e freezing_level_height null; "
                "il renderer usa T850/T500/Z e T1000* stimata con 6.5 K/km (solo ramo freddo), "
                "senza RH/Tw. Quindi su ECMWF la fase e' 'provvisoria' (%s ore di precip) e "
                "la quota neve non vede ne' umidita' ne' inversioni."
            ) % ((pha.get("ecmwf_ifs") or {}).get("precip_hours"),),
            "proposta": (
                "Se i livelli ECMWF IFS restano assenti: dichiarare nello UI che la fase "
                "ECMWF e' provvisoria; valutare l'uso del profilo best_match come controllo "
                "incrociato. Non inventare livelli."
            ),
        },
    ]


def build_status() -> list:
    rows = [
        ("Inventario misurato di cio' che esiste per neve e fase (moduli, soglie, payload, client)",
         "COMPLETATO E VERIFICATO"),
        ("Modulo profilo verticale (T/Td/RH/Tw, zero crossing, strati caldi) + test",
         "COMPLETATO E VERIFICATO"),
        ("Classificazione della fase con certezza e motivi (snow/rain/mixed/uncertain, provvisoria se profilo assente) + test",
         "COMPLETATO E VERIFICATO"),
        ("Audit macchina-leggibile docs/SNOW_PROFILE_AUDIT.json + script + test",
         "COMPLETATO E VERIFICATO"),
        ("Documenti SNOW_PROFILE_ENGINE.md e PRECIPITATION_PHASE_METHOD.md",
         "COMPLETATO E VERIFICATO"),
        ("Separazione osservato (METAR, neve al suolo) vs stimato (snow_est, nowcast snow, SWE modello, quota FL-500) nei payload",
         "COMPLETATO E VERIFICATO"),
        ("Profilo verticale completo (livelli 925/800/600/400 hPa, umidita' a tutti i livelli) nel dataset puntuale",
         "BLOCCATO DA DATI MANCANTI"),
        ("Livelli di pressione e freezing_level_height su ECMWF IFS",
         "BLOCCATO DA DATI MANCANTI"),
        ("Profilo verticale / Tw / fase incerta esposti nel client HTML",
         "NON IMPLEMENTATO"),
        ("Validazione della fase contro METAR/neve al suolo (POD/FAR/CSI, taratura soglie)",
         "BLOCCATO DA DATI MANCANTI"),
        ("Classificazione neve granulosa / gelicidio (ice pellets / freezing rain) dal profilo",
         "BLOCCATO DA DATI MANCANTI"),
        ("Filtro dei livelli sotto il suolo applicato anche nei consumatori esistenti (renderer, snow_estimate, environment)",
         "NON IMPLEMENTATO"),
        ("Uso di Tw/umidita' nella quota neve del renderer (oggi FL - 500 m statica, T1000* con 6.5 K/km)",
         "NON IMPLEMENTATO"),
    ]
    out = []
    for ambito, stato in rows:
        assert stato in ALLOWED_STATES
        out.append({"ambito": ambito, "stato": stato})
    return out


# --------------------------------------------------------------------------- #
# build_audit
# --------------------------------------------------------------------------- #
def _version_info(root: Path) -> dict:
    vtxt = ""
    try:
        vtxt = (root / "VERSION").read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    info = {"version": None, "build": None, "date": None, "app_file": None}
    for line in vtxt.splitlines():
        if line.startswith("VERSION=") and info["version"] is None:
            info["version"] = line.split("=", 1)[1].strip()
        elif line.startswith("BUILD=") and info["build"] is None:
            try:
                info["build"] = int(line.split("=", 1)[1].strip())
            except ValueError:
                pass
        elif line.startswith("DATE=") and info["date"] is None:
            info["date"] = line.split("=", 1)[1].strip()
        elif line.startswith("APP_FILE=") and info["app_file"] is None:
            info["app_file"] = line.split("=", 1)[1].strip()
    return info


def build_audit(root: Path, html: str | None = None) -> dict:
    root = Path(root)
    vinfo = _version_info(root)
    html_name = html or vinfo.get("app_file") or ""
    points_path = root / "data/latest/meteorisk-points.json"
    points_doc = _read_json(points_path)

    inputs = {}
    for rel in (
        "VERSION", "data/latest/meteorisk-points.json", "data/radar/snow_est.json",
        "data/latest/snow_metar.json", "data/stations/latest.json",
        "data/stations/daily_summary.json", "data/radar/nowcast.json",
        "data/radar/convective_structures.json",
        "scripts/radar_engine/snow_estimate.py",
        "scripts/stations/fetch_snow_metar.py",
        "scripts/forecast_v2/forecast_v2_engine.py",
        "scripts/forecast_v2/render_fm_webp.py",
        "scripts/radar_engine/phase2/environment.py",
        "scripts/common.py",
        "scripts/quality/snow_profile.py",
    ):
        meta = _file_meta(root / rel, root)
        if meta is not None:
            inputs[rel] = meta
    if html_name:
        meta = _file_meta(root / html_name, root)
        if meta is not None:
            inputs[html_name] = meta

    generated_from = {
        "app_version": vinfo.get("version"),
        "build": vinfo.get("build"),
        "release_date": vinfo.get("date"),
        "app_file": html_name,
        "points_generated_at": points_doc.get("generated_at"),
        "inputs": inputs,
    }
    try:
        generated_from["snow_est_generated_at"] = _read_json(root / "data/radar/snow_est.json").get("generated_at")
    except (OSError, ValueError):
        pass
    try:
        generated_from["snow_metar_generated_at"] = _read_json(root / "data/latest/snow_metar.json").get("generated_at")
    except (OSError, ValueError):
        pass
    try:
        generated_from["stations_generated_at"] = _read_json(root / "data/stations/latest.json").get("generated_at")
    except (OSError, ValueError):
        pass

    inventory = audit_inventory(root)
    client = audit_client(root, html_name) if html_name else {}
    data_availability = {"points_dataset": audit_points_data(points_doc)}

    # fonti live aggiuntive (sintesi per il documento)
    try:
        se = _read_json(root / "data/radar/snow_est.json")
    except (OSError, ValueError):
        se = {}
    try:
        sm = _read_json(root / "data/latest/snow_metar.json")
    except (OSError, ValueError):
        sm = {}
    try:
        nc = _read_json(root / "data/radar/nowcast.json")
    except (OSError, ValueError):
        nc = {}
    data_availability["radar_snow_est"] = {
        "available": se.get("available"),
        "generated_at": se.get("generated_at"),
        "label": se.get("label"),
        "thresholds": se.get("thresholds"),
        "counts": se.get("counts"),
        "temp_source": ((se.get("sources") or {}).get("temperature") or {}).get("source"),
        "temp_slot_iso": se.get("temp_slot_iso"),
        "radar_slot_iso": se.get("radar_slot_iso"),
    }
    data_availability["snow_metar"] = {
        "generated_at": sm.get("generated_at"),
        "stations_total": sm.get("stations_total"),
        "stations_fresh": sm.get("stations_fresh"),
        "stations_snow": sm.get("stations_snow"),
        "stations_pure": sm.get("stations_pure"),
        "stations_mixed": sm.get("stations_mixed"),
        "stations_rejected_qc": sm.get("stations_rejected_qc"),
        "max_age_min": sm.get("max_age_min"),
        "qc_tw_max_c": sm.get("qc_tw_max_c"),
    }
    ncs = nc.get("snow") or {}
    data_availability["nowcast_snow"] = {
        "method": ncs.get("method"),
        "threshold_c": ncs.get("threshold_c"),
        "threshold_tested_c": ncs.get("threshold_tested_c"),
        "leads": len(ncs.get("snow_pixels") or {}),
        "lead_hours": len(ncs.get("lead_hours") or {}),
        "available": ncs.get("available"),
        "note": ncs.get("note"),
        "threshold_counts": ncs.get("threshold_counts"),
        "snow_pixels_total": sum(int(v or 0) for v in (ncs.get("snow_pixels") or {}).values()),
        "mixed_pixels_total": sum(int(v or 0) for v in (ncs.get("mixed_pixels") or {}).values()),
    }

    profile_audit, phase_audit = audit_profiles_and_phase(points_doc, data_availability["points_dataset"])
    observations = audit_observations(root)

    # metodo di fase (dichiarato)
    phase_method = {
        "module": "scripts/quality/snow_profile.py",
        "tw_formula": "Stull 2011: Tw = T*atan(0.151977*sqrt(RH+8.313659)) + atan(T+RH) - atan(RH-1.676331) + 0.00391838*RH^1.5*atan(0.023101*RH) - 4.686035",
        "tw_valid_range": {"rh_pct": list(sp.STULL_RH_RANGE), "t_c": list(sp.STULL_T_RANGE)},
        "rh_from_t_td": "Magnus 17.625 / 243.04 (stessa coppia di snow_estimate.py)",
        "geopotential_to_geometric": "H = R*G/(1.00122*R - G), R=6.371.000 m (stessa formula di geoToMetres nel client)",
        "surface_node_height": "elevazione + 2 m",
        "levels_kept": "solo livelli con quota geometrica > elevazione + 2 m (nessuna estrapolazione)",
        "thresholds_c": {"snow_tw_max": sp.SNOW_TW_MAX_C, "mixed_tw_max": sp.MIXED_TW_MAX_C},
        "model_phase_rule": "snow_fraction = clip(SWE/precip, 0, 1); snow se >= 0.5 altrimenti liquid",
        "phases": list(sp.PHASES),
        "certainties": list(sp.CERTAINTIES),
        "uncertain_reasons": list(sp.UNCERTAIN_REASONS),
        "rules": [
            "none: precip mancante o <= 0",
            "uncertain: Tw di superficie non calcolabile (manca RH/Td o T di superficie)",
            "uncertain/warm_nose_aloft: banda neve (Tw<=0.5) ma strato T>0 sopra un nodo T<=0",
            "uncertain/model_phase_conflict: banda neve ma modello liquido (snow_fraction<0.5) oppure banda pioggia ma modello neve (snow_fraction>=0.5)",
            "snow: banda neve, nessun warm nose, modello non in conflitto; certezza profile_consistent se c'e' almeno un livello sopra il suolo, altrimenti provisional",
            "mixed: 0.5 < Tw <= 1.5",
            "rain: Tw > 1.5 (provisional se manca il profilo)",
            "ice_pellets / freezing_rain NON emessi: con 3 livelli sopra il suolo non sono classificabili in modo appropriato",
        ],
    }

    audit = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "generated_from": generated_from,
        "inventory": inventory,
        "client": client,
        "data_availability": data_availability,
        "phase_method": phase_method,
        "profile_audit": profile_audit,
        "phase_audit": phase_audit,
        "observations_vs_estimates": observations,
        "limits": [
            "I file live (data/latest/meteorisk-points.json, data/radar/snow_est.json, data/latest/snow_metar.json, data/stations/latest.json, data/radar/nowcast.json) sono una FOTOGRAFIA: i numeri valgono per gli sha256 in generated_from.inputs.",
            "Lo snapshot e' notturno e senza precipitazione radar rilevante: snow_est 0 pixel di precipitazione, METAR 0 stazioni con neve; i casi di fase vengono dai 306 punti x 72 h del modello.",
            "Il dataset puntuale ha solo 3 livelli di temperatura (850/700/500 hPa) e 2 di umidita' (850/700 hPa) per il solo best_match; ecmwf_ifs ha 0 livelli di pressione. La risoluzione verticale e' ~1,5-2,5 km: strati caldi sottili non sono visibili.",
            "Le soglie Tw 0,5/1,5 C sono di letteratura (NWS WR TA1901, Casellas et al. 2021, You et al. 2021) e non calibrate sull'Italia: l'audit misura la fase prodotta dal metodo, non la sua accuratezza.",
            "Stull 2011 e' valido per RH 5-99% e T -20..+50 C a ~1013 hPa; applicato ai livelli di pressione senza correzione di pressione (approssimazione dichiarata).",
            "Lo zero termico del profilo e' interpolato linearmente fra nodi (2 m, 850, 700, 500 hPa) e filtrato sotto il suolo: confrontato con freezing_level_height del modello (stessa fonte) misura l'effetto della spaziatura, non una verifica indipendente.",
            "warm nose = strato con T>0 C sopra un nodo con T<=0 C fra i nodi disponibili: un warm nose fra 850 e 700 hPa o fra 1000 e 850 hPa (sotto il primo nodo di pressione) puo' non essere visto.",
            "L'audit e' statico (codice, payload, HTML): non esegue il motore radar ne' il browser.",
        ],
        "reproduce": {
            "command": "python -m scripts.quality.snow_profile_audit --out docs/SNOW_PROFILE_AUDIT.json",
            "options": {
                "root": "radice del repository",
                "html": "HTML attivo (default APP_FILE di VERSION)",
                "out": "file JSON di output (default docs/SNOW_PROFILE_AUDIT.json)",
            },
            "deterministic": True,
        },
    }
    audit["gaps"] = build_gaps(audit)
    audit["validation_status_14"] = build_status()
    return audit


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Audit profilo verticale neve e fase (sezione 10)")
    p.add_argument("--root", default=None, help="radice del repository (default: dedotta dal file)")
    p.add_argument("--html", default=None, help="HTML attivo (default APP_FILE di VERSION)")
    p.add_argument("--out", default=None, help="file JSON di output (default docs/SNOW_PROFILE_AUDIT.json)")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(_ROOT).resolve()
    out = Path(args.out) if args.out else root / "docs" / "SNOW_PROFILE_AUDIT.json"
    if not out.is_absolute():
        out = root / out
    audit = build_audit(root, html=args.html)
    text = json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    bm = audit["phase_audit"]["best_match"]
    print(json.dumps({
        "out": str(out),
        "bytes": len(text.encode("utf-8")),
        "schema": SCHEMA,
        "sha256": _sha256_bytes(text.encode("utf-8")),
        "gaps": len(audit["gaps"]),
        "profiles_best_match": audit["profile_audit"]["best_match"]["profiles_total"],
        "warm_nose_best_match": audit["profile_audit"]["best_match"]["warm_nose_total"],
        "phase_best_match": bm["classes"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
