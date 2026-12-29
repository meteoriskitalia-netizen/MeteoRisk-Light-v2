# -*- coding: utf-8 -*-
"""Audit deterministico degli indici meteorologici sul dataset punti.

Intervento 3 del disciplinare (sezione 1: §1.1-§1.6). Legge in sola lettura
``data/latest/meteorisk-points.json`` (o un percorso passato con --points) e
produce un documento JSON con:
  - copertura dei campi e segno CIN misurati;
  - geometria delle quote (500 hPa AGL, livelli di pressione sotto il suolo);
  - disponibilita' e distribuzione degli indici calcolati (variante client);
  - diagnostica SWEAT (gate 15 kt, termine direzionale negativo);
  - confronti fra varianti (client / environment.py / definizione canonica);
  - indici termici e nebbia (dominio di applicabilita');
  - accordo inter-modello (best_match vs ecmwf_ifs) su CAPE/PWAT/CIN;
  - elenco di controlli automatici con esito.

Nessuna validazione contro osservazioni: il documento misura consistenza
interna, disponibilita' e scostamenti fra varianti. L'assenza di un dataset
etichettato e' dichiarata in docs/INDEX_VALIDATION_REPORT.md.

Uso:
  python -m scripts.quality.index_audit --points data/latest/meteorisk-points.json \
      --out out.json
Exit code 0 se l'audit e' prodotto, 1 su errore d'uso/lettura.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys

from . import index_formulas as F
from . import index_catalog as CAT

SCHEMA = "meteorisk.index_audit/1"
TOOL_VERSION = "1.0.0"

KEY_FIELDS = (
    "cape", "convective_inhibition", "lifted_index", "k_index",
    "temperature_2m", "dew_point_2m", "relativehumidity_2m", "pressure_msl",
    "temperature_850hPa", "temperature_700hPa", "temperature_500hPa",
    "dew_point_850hPa", "dew_point_700hPa",
    "relative_humidity_850hPa", "relative_humidity_700hPa",
    "geopotential_height_850hPa", "geopotential_height_700hPa",
    "geopotential_height_500hPa", "freezing_level_height",
    "windspeed_10m", "winddirection_10m", "wind_speed_500hPa",
    "wind_direction_500hPa", "wind_speed_700hPa", "wind_direction_700hPa",
    "wind_speed_850hPa", "wind_direction_850hPa",
    "total_column_integrated_water_vapour", "weathercode", "precipitation",
    "showers", "visibility",
)
PRESSURE_WIND_LEVELS = (1000, 975, 950, 925, 900, 850, 800, 700, 600, 500)


# ---------------------------------------------------------------------------
# Statistica descrittiva (pure Python, deterministica)
# ---------------------------------------------------------------------------
def _percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo]))


def _r(v, nd=4):
    if v is None or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return round(float(v), nd)


def describe(values, nd=4):
    vals = sorted(float(v) for v in values if v is not None and math.isfinite(v))
    if not vals:
        return {"n": 0, "min": None, "p05": None, "median": None, "p95": None,
                "max": None, "mean": None}
    return {
        "n": len(vals),
        "min": _r(vals[0], nd),
        "p05": _r(_percentile(vals, 0.05), nd),
        "median": _r(_percentile(vals, 0.50), nd),
        "p95": _r(_percentile(vals, 0.95), nd),
        "max": _r(vals[-1], nd),
        "mean": _r(sum(vals) / len(vals), nd),
    }


def pearson(xs, ys):
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys)
             if x is not None and y is not None
             and math.isfinite(x) and math.isfinite(y)]
    n = len(pairs)
    if n < 3:
        return {"n": n, "r": None}
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pairs)
    if sxx <= 0 or syy <= 0:
        return {"n": n, "r": None}
    return {"n": n, "r": round(sxy / math.sqrt(sxx * syy), 4)}


# ---------------------------------------------------------------------------
# Accesso ai campi orari
# ---------------------------------------------------------------------------
def _get(hourly, key, idx):
    arr = hourly.get(key)
    if not isinstance(arr, list) or idx < 0 or idx >= len(arr):
        return None
    v = arr[idx]
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _hour_len(hourly):
    lens = [len(v) for v in hourly.values() if isinstance(v, list)]
    return max(lens) if lens else 0


# ---------------------------------------------------------------------------
# Variante client degli indici sperimentali (computeIndiciSperimentali)
# ---------------------------------------------------------------------------
def compute_experimental_indices(hourly, idx, model="best_match"):
    """Specchio di computeIndiciSperimentali (blocco //#pure# 1.3.2.14).

    Ritorna {id: {"value": float|None, "null_reason": str|None}}.
    """
    out = {k: {"value": None, "null_reason": None} for k in (
        "pwat", "k_index", "total_totals", "sweat", "theta_e_850", "brn",
        "lapse_850_700", "lapse_700_500")}
    loc = "ecmwf_pressure_levels_missing" if model == "ecmwf_ifs" else "pressure_levels_missing"
    temp_reason = "ecmwf_pressure_levels_missing" if model == "ecmwf_ifs" else "temperature_missing"

    def setv(k, v, reason):
        out[k] = {"value": v, "null_reason": None if v is not None else reason}

    t850 = _get(hourly, "temperature_850hPa", idx)
    t700 = _get(hourly, "temperature_700hPa", idx)
    t500 = _get(hourly, "temperature_500hPa", idx)
    td850 = _get(hourly, "dew_point_850hPa", idx)
    td700 = _get(hourly, "dew_point_700hPa", idx)
    rh850 = _get(hourly, "relative_humidity_850hPa", idx)
    rh700 = _get(hourly, "relative_humidity_700hPa", idx)
    if td850 is None and t850 is not None and rh850 is not None:
        td850 = F.magnus_dewpoint_c(t850, rh850)
    if td700 is None and t700 is not None and rh700 is not None:
        td700 = F.magnus_dewpoint_c(t700, rh700)
    ws850 = _get(hourly, "wind_speed_850hPa", idx)
    wd850 = _get(hourly, "wind_direction_850hPa", idx)
    ws500 = _get(hourly, "wind_speed_500hPa", idx)
    wd500 = _get(hourly, "wind_direction_500hPa", idx)
    cape = _get(hourly, "cape", idx)
    z850 = _get(hourly, "geopotential_height_850hPa", idx)
    z700 = _get(hourly, "geopotential_height_700hPa", idx)
    z500 = _get(hourly, "geopotential_height_500hPa", idx)

    pwat = _get(hourly, "total_column_integrated_water_vapour", idx)
    setv("pwat", pwat, ("ecmwf_pwat_missing" if model == "ecmwf_ifs" else "pwat_missing"))

    k = None
    kr = None
    if t850 is None or t700 is None or t500 is None:
        kr = temp_reason
    elif td850 is None or td700 is None:
        kr = "dew_point_missing"
    else:
        k = F.k_index_c(t850, t700, t500, td850, td700)
    setv("k_index", k, kr)

    tt = None
    tr = None
    if t850 is None or t500 is None:
        tr = temp_reason
    elif td850 is None:
        tr = "dew_point_missing"
    else:
        tt = F.total_totals_c(t850, t500, td850)
    setv("total_totals", tt, tr)

    sw = None
    swr = None
    if tt is None or td850 is None:
        swr = temp_reason if (t850 is None or t700 is None or t500 is None) else "dew_point_missing"
    elif ws850 is None or wd850 is None or ws500 is None or wd500 is None:
        swr = "wind_missing"
    else:
        sw = F.sweat_miller1972(td850, tt, ws850 / 1.852, ws500 / 1.852,
                                wd850, wd500)
    setv("sweat", sw, swr)

    te = None
    ter = None
    if t850 is None:
        ter = temp_reason
    elif td850 is None:
        ter = "dew_point_missing"
    else:
        te = F.theta_e_bolton_k(t850, td850, 850.0, tl_form="td_form")
        if te is None:
            ter = "not_computable"
    setv("theta_e_850", te, ter)

    shear = None
    if model != "ecmwf_ifs":
        w10 = _get(hourly, "windspeed_10m", idx)
        d10 = _get(hourly, "winddirection_10m", idx)
        if None not in (w10, d10, ws500, wd500):
            s = F.wind_to_uv_ms(w10, d10, "kmh")
            l = F.wind_to_uv_ms(ws500, wd500, "kmh")
            shear = F.bulk_shear_ms(s[0], s[1], l[0], l[1])
    brn = None
    brr = None
    if cape is None:
        brr = "cape_missing"
    elif shear is None:
        brr = "ecmwf_pressure_levels_missing" if model == "ecmwf_ifs" else "shear_missing"
    elif shear <= 0:
        brr = "shear_zero"
    else:
        brn = F.brn_proxy_shear_10m_500hpa(cape, shear)
    setv("brn", brn, brr)

    for key, t_lo, t_hi, z_lo, z_hi in (
        ("lapse_850_700", t850, t700, z850, z700),
        ("lapse_700_500", t700, t500, z700, z500),
    ):
        val, rsn = None, None
        if t_lo is None or t_hi is None:
            rsn = temp_reason
        elif z_lo is None or z_hi is None:
            rsn = loc if model == "ecmwf_ifs" else "geopotential_missing"
        else:
            h_lo = F.geopotential_to_geometric_m(z_lo)
            h_hi = F.geopotential_to_geometric_m(z_hi)
            if h_lo is None or h_hi is None:
                rsn = "geopotential_missing"
            elif not ((h_hi - h_lo) / 1000.0 > 0.1):
                rsn = "geopotential_thickness_invalid"
            else:
                val = F.lapse_rate_c_per_km(t_lo, h_lo, t_hi, h_hi)
        setv(key, val, rsn)
    return out


# ---------------------------------------------------------------------------
# Variante client di computeSevereIndices / computeHailMetrics
# ---------------------------------------------------------------------------
def _geo_agl(gph, elevation):
    if gph is None:
        return None
    h = F.geopotential_to_geometric_m(gph)
    if h is None:
        return None
    return max(0.0, h - (elevation or 0.0))


def _levels_agl_table(g850, g700, g500, elevation):
    table = {1000: 0.0}
    table[850] = _geo_agl(g850, elevation)
    table[700] = _geo_agl(g700, elevation)
    table[500] = _geo_agl(g500, elevation)
    for pl, ph in ((1000, 850), (850, 700), (700, 500)):
        zl, zh = table.get(pl), table.get(ph)
        if zl is None or zh is None:
            continue
        ln_l, ln_h = math.log(pl), math.log(ph)
        for p in (975, 950, 925, 900, 800, 600):
            if p >= pl or p <= ph:
                continue
            t = (ln_h - math.log(p)) / (ln_h - ln_l)
            table[p] = zl + t * (zh - zl)
    return table


def compute_app_severe_indices(hourly, idx, elevation=0):
    """Specchio di computeSevereIndices + computeHailMetrics (client 1.3.2.27).

    Ritorna dict con i valori calcolati dal client; None dove il client non
    calcola (gate CAPE<100 o livelli mancanti)."""
    cape = _get(hourly, "cape", idx) or 0.0
    out = {"missing": None, "cape": cape}
    if not cape or cape < 100.0:
        out["missing"] = "cape_below_100_or_missing"
        return out
    w10 = _get(hourly, "windspeed_10m", idx) or 0.0
    d10 = _get(hourly, "winddirection_10m", idx) or 0.0
    sfc = F.wind_to_uv_ms(w10, d10, "kmh")
    wnd = {}
    any_core = False
    for pl in (925, 850, 700, 500, 1000, 975, 950, 925, 900, 800, 600):
        ws = _get(hourly, "wind_speed_%dhPa" % pl, idx)
        wd = _get(hourly, "wind_direction_%dhPa" % pl, idx)
        if ws is not None and wd is not None:
            wnd[pl] = F.wind_to_uv_ms(ws, wd, "kmh")
            if pl in (925, 850, 700, 500):
                any_core = True
    if (not any_core) or wnd.get(700) is None or wnd.get(500) is None:
        out["missing"] = "pressure_levels_missing"
        return out
    g850 = _get(hourly, "geopotential_height_850hPa", idx)
    g700 = _get(hourly, "geopotential_height_700hPa", idx)
    g500 = _get(hourly, "geopotential_height_500hPa", idx)
    z06agl = _geo_agl(g500, elevation)
    z03agl = _geo_agl(g700, elevation)
    ztab = _levels_agl_table(g850, g700, g500, elevation)
    levels03 = [sfc] + [wnd[p] for p in (1000, 975, 950, 925, 900, 850, 800, 700)
                        if p in wnd]
    levels06 = [sfc] + [wnd[p] for p in (1000, 975, 950, 925, 900, 850, 800, 700, 600, 500)
                        if p in wnd]
    z06 = [0.0] + [ztab.get(p) for p in (1000, 975, 950, 925, 900, 850, 800, 700, 600, 500)
                   if p in wnd]
    shear06 = F.bulk_shear_ms(sfc[0], sfc[1], wnd[500][0], wnd[500][1])
    sm = F.bunkers_rm(levels06, z06)
    srh3 = F.srh_discrete_m2s2(levels03, sm[0], sm[1])
    l850 = wnd.get(850)
    shear01 = F.bulk_shear_ms(sfc[0], sfc[1], l850[0], l850[1]) if l850 else 0.0
    levels01 = [sfc] + [wnd[p] for p in (1000, 975, 950, 925, 900, 850) if p in wnd]
    srh1 = F.srh_discrete_m2s2(levels01, sm[0], sm[1]) if len(levels01) >= 2 else 0.0
    l700 = wnd.get(700)
    dls03 = F.bulk_shear_ms(sfc[0], sfc[1], l700[0], l700[1])
    scp = F.scp_app_modified(cape, shear06, srh3)
    ehi = F.ehi_app(cape, srh3)
    t2 = _get(hourly, "temperature_2m", idx)
    td2 = _get(hourly, "dew_point_2m", idx)
    lcl = F.lcl_lawrence_m(t2, td2)
    cin = _get(hourly, "convective_inhibition", idx)
    stp = 0.0
    if cape is not None and cape > 0 and shear06 >= 10.0 and srh3 >= 50.0:
        # specchio del client: LCL mancante -> 0.5, CIN mancante -> 0
        lcl_term = max(0.0, min(1.0, (2000.0 - lcl) / 1000.0)) if (lcl is not None and lcl > 0.0) else 0.5
        cin_abs = abs(cin) if cin is not None else 0.0
        cin_term = max(0.0, min(1.0, (200.0 - cin_abs) / 150.0))
        stp = (cape / 1000.0) * min(srh3 / 50.0, 2.0) * min(shear06 / 20.0, 1.0) \
            * lcl_term * cin_term
    wms = F.wmaxshear(cape, shear06)
    out.update({
        "shear06": shear06, "srh3": srh3, "dls03": dls03, "shear01": shear01,
        "srh1": srh1, "scp": scp, "ehi": ehi, "lcl": lcl, "stp": stp,
        "cin": cin, "wmaxshear": wms, "storm_motion_uv": sm, "z06agl": z06agl,
        "z03agl": z03agl, "n_levels03": len(levels03),
        "wmaxshear03": F.wmaxshear(cape, dls03) if dls03 is not None else None,
        "craven": (cape * shear06) if shear06 is not None else None,
    })
    # --- SHIP client (computeHailMetrics + computeHailFromParams) ---
    showers = _get(hourly, "showers", idx) or 0.0
    code = _get(hourly, "weathercode", idx) or 0.0
    fzl_asl = _get(hourly, "freezing_level_height", idx)
    fzl_agl = max(0.0, fzl_asl - (elevation or 0.0)) if fzl_asl is not None else None
    t700 = _get(hourly, "temperature_700hPa", idx)
    t500 = _get(hourly, "temperature_500hPa", idx)
    z700 = _get(hourly, "geopotential_height_700hPa", idx)
    z500 = _get(hourly, "geopotential_height_500hPa", idx)
    pmsl = _get(hourly, "pressure_msl", idx)
    lr = None
    if t700 is not None and t500 is not None and z700 is not None and z500 is not None:
        h700 = F.geopotential_to_geometric_m(z700)
        h500 = F.geopotential_to_geometric_m(z500)
        if h700 is not None and h500 is not None and (h500 - h700) / 1000.0 > 0.1:
            lr = (t700 - t500) / ((h500 - h700) / 1000.0)
    q = F.mixing_ratio_gkg(td2, pmsl) if (td2 is not None and pmsl is not None) else None
    ship = None
    if cape >= 100.0 and shear06 >= 5.0 and None not in (q, lr, t500, fzl_agl):
        # ship_app_ml_proxy non applica il boost categoria; la formula SHIP e' la stessa
        if lr > 0:
            ship = F.ship_app_ml_proxy(cape, q, lr, t500, shear06, fzl_agl)
    out.update({"ship": ship, "dls": shear06, "fzl_agl": fzl_agl,
                "mr_gkg": q, "lr_700_500": lr, "conv_precip": showers,
                "code": code})
    return out


def _app_hail_matches_conv(hourly, idx):
    """Gate convettivo di computeHailMetrics: CAPE>=100 e (showers>=0.1 o code>=95)."""
    cape = _get(hourly, "cape", idx) or 0.0
    if cape < 100.0:
        return False
    showers = _get(hourly, "showers", idx) or 0.0
    code = _get(hourly, "weathercode", idx) or 0.0
    return showers >= 0.1 or code >= 95.0


# ---------------------------------------------------------------------------
# Audit principale
# ---------------------------------------------------------------------------
def audit_points(points_doc, source_path=None):
    points = points_doc.get("points") or []
    models = list(points_doc.get("models") or [])
    n_points = len(points)

    # copertura campi chiave per modello
    coverage = {}
    for m in models:
        cnt = {f: {"n": 0, "non_null": 0} for f in KEY_FIELDS}
        for p in points:
            h = (p.get("models") or {}).get(m, {}).get("hourly") or {}
            L = _hour_len(h)
            for f in KEY_FIELDS:
                arr = h.get(f)
                if isinstance(arr, list):
                    cnt[f]["n"] += len(arr)
                    cnt[f]["non_null"] += sum(1 for v in arr if v is not None)
        for f, c in cnt.items():
            c["pct"] = round(100.0 * c["non_null"] / c["n"], 2) if c["n"] else None
        coverage[m] = cnt

    # segno CIN
    cin_sign = {}
    for m in models:
        neg = pos = zero = 0
        vals = []
        for p in points:
            arr = ((p.get("models") or {}).get(m, {}).get("hourly") or {}).get("convective_inhibition") or []
            for v in arr:
                if v is None:
                    continue
                vals.append(float(v))
                if v < 0:
                    neg += 1
                elif v > 0:
                    pos += 1
                else:
                    zero += 1
        cin_sign[m] = {"n": len(vals), "negative": neg, "positive": pos, "zero": zero,
                       "min": _r(min(vals)) if vals else None,
                       "max": _r(max(vals)) if vals else None}

    # geometria
    elevations = [float(p.get("elevation") or 0.0) for p in points]
    geom = {
        "elevation_m": describe(elevations, 1),
        "points_gt_800m": sum(1 for e in elevations if e > 800),
        "points_gt_1500m": sum(1 for e in elevations if e > 1500),
        "points_gt_2000m": sum(1 for e in elevations if e > 2000),
    }
    z500_agl = []
    z850_below_ground_rows = 0
    z700_below_ground_rows = 0
    rows_total = 0
    below_by_point = set()
    for pi, p in enumerate(points):
        elev = float(p.get("elevation") or 0.0)
        h = ((p.get("models") or {}).get("best_match", {}).get("hourly") or {})
        L = _hour_len(h)
        for idx in range(L):
            z500 = _get(h, "geopotential_height_500hPa", idx)
            z850 = _get(h, "geopotential_height_850hPa", idx)
            z700 = _get(h, "geopotential_height_700hPa", idx)
            rows_total += 1
            if z500 is not None:
                z500_agl.append(z500 - elev)
            if z850 is not None and z850 < elev:
                z850_below_ground_rows += 1
                below_by_point.add(pi)
            if z700 is not None and z700 < elev:
                z700_below_ground_rows += 1
    geom.update({
        "rows_best_match": rows_total,
        "z500_agl_m": describe(z500_agl, 1),
        "z500_agl_ge_6000_rows": sum(1 for z in z500_agl if z >= 6000.0),
        "z850_below_ground_rows": z850_below_ground_rows,
        "z850_below_ground_pct_rows": _r(100.0 * z850_below_ground_rows / rows_total, 2) if rows_total else None,
        "z850_below_ground_points": len(below_by_point),
        "z700_below_ground_rows": z700_below_ground_rows,
        "z700_below_ground_pct_rows": _r(100.0 * z700_below_ground_rows / rows_total, 2) if rows_total else None,
    })

    # raccolte per indici
    exp_vals = {k: [] for k in ("pwat", "k_index", "total_totals", "sweat",
                                "theta_e_850", "brn", "lapse_850_700", "lapse_700_500")}
    exp_null = {k: {} for k in exp_vals}
    exp_ecmwf_non_null = {k: 0 for k in exp_vals}
    exp_ecmwf_total = 0
    sweat_diag = {"n": 0, "negative_shear_term": 0, "f850_lt_15kt": 0,
                  "f500_lt_15kt": 0, "either_lt_15kt": 0, "both_lt_15kt": 0,
                  "app_vs_strict_changed": 0, "app_min": None, "strict_min": None,
                  "app_max": None, "strict_max": None}
    app_vals = {k: [] for k in ("shear06", "srh3", "dls03", "shear01", "srh1",
                                "scp", "stp", "ehi", "lcl", "wmaxshear",
                                "wmaxshear03", "ship", "z06agl")}
    app_null = {"cape_below_100_or_missing": 0, "pressure_levels_missing": 0}
    app_ship_eval_n = 0
    # confronti fra varianti
    cross = {
        "theta_e_tl_max_diff_k": 0.0,
        "theta_e_max_diff_k": 0.0,
        "theta_e_pairs": 0,
        "geo_conversion_max_diff_m": None,
        "scp": {"n": 0, "app_ge_1": 0, "canonical_ge_1": 0,
                "changed": 0, "app": [], "canonical": []},
        "stp": {"n": 0, "app": [], "environment": [], "spc_effective": []},
        "ship": {"n": 0, "app": [], "spc_44e6": [], "environment_42e6": []},
        "ehi": {"n": 0, "app_gt0": 0, "canonical": [], "app": []},
    }
    # termici
    termo = {"heat_applicable_n": 0, "heat_applicable": [], "humidex": [],
             "wind_chill_applicable_n": 0, "wind_chill": [], "fog_score": []}
    # inter-modello
    inter = {k: {"bm": [], "ecmwf": [], "identical": 0}
             for k in ("cape", "total_column_integrated_water_vapour", "convective_inhibition")}

    for p in points:
        elev = float(p.get("elevation") or 0.0)
        hm = (p.get("models") or {}).get("best_match", {}).get("hourly") or {}
        he = (p.get("models") or {}).get("ecmwf_ifs", {}).get("hourly") or {}
        L = _hour_len(hm)

        # ECMWF: disponibilita' indici (stessi indici del pannello sperimentale)
        if models and "ecmwf_ifs" in models:
            Le = _hour_len(he)
            for idx in range(Le):
                res = compute_experimental_indices(he, idx, "ecmwf_ifs")
                exp_ecmwf_total += 1
                for k, r in res.items():
                    if r["value"] is not None:
                        exp_ecmwf_non_null[k] += 1
                for k, r in res.items():
                    if r["value"] is None and r["null_reason"]:
                        exp_null[k][r["null_reason"]] = exp_null[k].get(r["null_reason"], 0) + 1

        for idx in range(L):
            res = compute_experimental_indices(hm, idx, "best_match")
            for k, r in res.items():
                if r["value"] is None:
                    rsn = r["null_reason"] or "not_computable"
                    exp_null[k][rsn] = exp_null[k].get(rsn, 0) + 1
                else:
                    exp_vals[k].append(r["value"])

            # SWEAT diagnostics
            td850 = _get(hm, "dew_point_850hPa", idx)
            t850 = _get(hm, "temperature_850hPa", idx)
            rh850 = _get(hm, "relative_humidity_850hPa", idx)
            if td850 is None and t850 is not None and rh850 is not None:
                td850 = F.magnus_dewpoint_c(t850, rh850)
            t500 = _get(hm, "temperature_500hPa", idx)
            t700 = _get(hm, "temperature_700hPa", idx)
            ws850 = _get(hm, "wind_speed_850hPa", idx)
            wd850 = _get(hm, "wind_direction_850hPa", idx)
            ws500 = _get(hm, "wind_speed_500hPa", idx)
            wd500 = _get(hm, "wind_direction_500hPa", idx)
            if None not in (t850, t700, t500, td850, ws850, wd850, ws500, wd500):
                tt = F.total_totals_c(t850, t500, td850)
                f850, f500 = ws850 / 1.852, ws500 / 1.852
                sw_app = F.sweat_miller1972(td850, tt, f850, f500, wd850, wd500)
                sw_strict = F.sweat_miller1972(
                    td850, tt, f850, f500, wd850, wd500,
                    enforce_15kt_gate=True, clamp_negative_shear_term=True)
                sweat_diag["n"] += 1
                swing = 125.0 * (math.sin(math.radians(wd500 - wd850)) + 0.2)
                if swing < 0:
                    sweat_diag["negative_shear_term"] += 1
                if f850 < 15.0:
                    sweat_diag["f850_lt_15kt"] += 1
                if f500 < 15.0:
                    sweat_diag["f500_lt_15kt"] += 1
                if f850 < 15.0 or f500 < 15.0:
                    sweat_diag["either_lt_15kt"] += 1
                if f850 < 15.0 and f500 < 15.0:
                    sweat_diag["both_lt_15kt"] += 1
                if sw_app is not None and sw_strict is not None and abs(sw_app - sw_strict) > 1e-9:
                    sweat_diag["app_vs_strict_changed"] += 1
                for key, val in (("app_min", sw_app), ("app_max", sw_app),
                                 ("strict_min", sw_strict), ("strict_max", sw_strict)):
                    cur = sweat_diag[key]
                    if val is None:
                        continue
                    if cur is None:
                        sweat_diag[key] = val
                    elif key.endswith("_min"):
                        sweat_diag[key] = min(cur, val)
                    else:
                        sweat_diag[key] = max(cur, val)
                # theta-e eq15 vs td_form
                te_td = F.theta_e_bolton_k(t850, td850, 850.0, tl_form="td_form")
                te_eq = F.theta_e_bolton_k(t850, td850, 850.0, tl_form="eq15")
                if te_td is not None and te_eq is not None:
                    cross["theta_e_pairs"] += 1
                    cross["theta_e_max_diff_k"] = max(cross["theta_e_max_diff_k"], abs(te_td - te_eq))
                    tl1 = F.bolton_tl_td_form_k(t850, td850)
                    tl2 = F.bolton_tl_eq15_k(t850, td850)
                    if tl1 is not None and tl2 is not None:
                        cross["theta_e_tl_max_diff_k"] = max(cross["theta_e_tl_max_diff_k"], abs(tl1 - tl2))

            # severe indices app-like
            si = compute_app_severe_indices(hm, idx, elev)
            if si.get("missing"):
                app_null[si["missing"]] = app_null.get(si["missing"], 0) + 1
            else:
                for k in ("shear06", "srh3", "dls03", "shear01", "srh1", "scp",
                          "stp", "ehi", "lcl", "wmaxshear", "wmaxshear03", "z06agl"):
                    if si.get(k) is not None:
                        app_vals[k].append(si[k])
                if si.get("shear06") is not None and si.get("srh3") is not None:
                    scp_can = F.scp_canonical(si["cape"], si["srh3"], si["shear06"])
                    cross["scp"]["n"] += 1
                    if si["scp"] >= 1.0:
                        cross["scp"]["app_ge_1"] += 1
                    if scp_can >= 1.0:
                        cross["scp"]["canonical_ge_1"] += 1
                    if abs(si["scp"] - scp_can) > 1e-9:
                        cross["scp"]["changed"] += 1
                    cross["scp"]["app"].append(si["scp"])
                    cross["scp"]["canonical"].append(scp_can)
                    ehi_can = F.ehi_canonical(si["cape"], si["srh3"])
                    cross["ehi"]["n"] += 1
                    if si["ehi"] > 0:
                        cross["ehi"]["app_gt0"] += 1
                    cross["ehi"]["app"].append(si["ehi"])
                    cross["ehi"]["canonical"].append(ehi_can)
                if None not in (si.get("lcl"), si.get("srh1"), si.get("cin")) \
                        and si.get("shear06") is not None and si.get("srh3") is not None:
                    stp_env = F.stp_environment_variant(si["cape"], si["lcl"], si["srh1"], si["shear06"], si["cin"])
                    stp_spc = F.stp_canonical_effective(si["cape"], si["lcl"], si["srh3"], si["shear06"], si["cin"])
                    if stp_env is not None and stp_spc is not None:
                        cross["stp"]["n"] += 1
                        cross["stp"]["app"].append(si.get("stp") if si.get("stp") is not None else 0.0)
                        cross["stp"]["environment"].append(stp_env)
                        cross["stp"]["spc_effective"].append(stp_spc)
                ship = si.get("ship")
                if ship is not None:
                    app_ship_eval_n += 1
                    if si.get("mr_gkg") is not None and si.get("lr_700_500") is not None:
                        t500_row = _get(hm, "temperature_500hPa", idx)
                        sh_spc = F.ship_spc_canonical(si["cape"], si["mr_gkg"], si["lr_700_500"], t500_row, si["shear06"], 44000000.0)
                        sh_env = F.ship_environment_variant(si["cape"], si["mr_gkg"], si["lr_700_500"], t500_row, si["shear06"], si.get("fzl_agl"))
                        if sh_spc is not None and sh_env is not None:
                            cross["ship"]["n"] += 1
                            cross["ship"]["app"].append(ship)
                            cross["ship"]["spc_44e6"].append(sh_spc)
                            cross["ship"]["environment_42e6"].append(sh_env)
                if si.get("ship") is not None:
                    app_vals["ship"].append(si["ship"])

            # termici
            t2 = _get(hm, "temperature_2m", idx)
            rh2 = _get(hm, "relativehumidity_2m", idx)
            td2 = _get(hm, "dew_point_2m", idx)
            w10 = _get(hm, "windspeed_10m", idx)
            if t2 is not None and rh2 is not None:
                if t2 >= 27.0:
                    hi = F.heat_index_rothfusz_c(t2, rh2)
                    if hi is not None:
                        termo["heat_applicable_n"] += 1
                        termo["heat_applicable"].append(hi)
                hx = F.humidex(t2, td2)
                if hx is not None:
                    termo["humidex"].append(hx)
                if t2 is not None and td2 is not None:
                    fg = F.fog_score_c(t2 - td2, w10 if w10 is not None else 0.0, rh2)
                    if fg is not None:
                        termo["fog_score"].append(fg)
            if t2 is not None and w10 is not None and t2 <= 10.0 and w10 > 4.8:
                wc = F.wind_chill_c(t2, w10)
                if wc is not None:
                    termo["wind_chill_applicable_n"] += 1
                    termo["wind_chill"].append(wc)

            # inter-modello (stesso punto, stessa ora)
            for k_inter, key in (("cape", "cape"),
                                 ("total_column_integrated_water_vapour", "total_column_integrated_water_vapour"),
                                 ("convective_inhibition", "convective_inhibition")):
                vb = _get(hm, key, idx)
                ve = _get(he, key, idx)
                if vb is not None and ve is not None:
                    inter[k_inter]["bm"].append(vb)
                    inter[k_inter]["ecmwf"].append(ve)
                    if vb == ve:
                        inter[k_inter]["identical"] += 1

    # conversione geo: massimo scostamento sull'intervallo di geopotenziali usato
    max_geo_diff = 0.0
    for gph in (1500.0, 3000.0, 5500.0, 5840.0):
        a = F.geopotential_to_geometric_m(gph)
        b = F.geopotential_to_geometric_standard_m(gph)
        if a is not None and b is not None:
            max_geo_diff = max(max_geo_diff, abs(a - b))
    cross["geo_conversion_max_diff_m"] = _r(max_geo_diff, 3)

    # riepilogo cross
    inter_model = {}
    for k, d in inter.items():
        xs, ys = d["bm"], d["ecmwf"]
        pr = pearson(xs, ys)
        diffs = [a - b for a, b in zip(xs, ys)]
        inter_model[k] = {
            "n_shared": pr["n"], "pearson_r": pr["r"],
            "identical_pairs": d["identical"],
            "identical_pct": _r(100.0 * d["identical"] / pr["n"], 2) if pr["n"] else None,
            "mean_diff_bm_minus_ecmwf": _r(sum(diffs) / len(diffs), 4) if diffs else None,
            "mean_bm": _r(sum(xs) / len(xs), 4) if xs else None,
            "mean_ecmwf": _r(sum(ys) / len(ys), 4) if ys else None,
        }

    derived_bm = {k: describe(v) for k, v in exp_vals.items()}
    derived_bm["null_reasons"] = {k: dict(sorted(v.items())) for k, v in exp_null.items() if v}
    derived_ecmwf = {
        "rows": exp_ecmwf_total,
        "non_null_pct": {k: (_r(100.0 * v / exp_ecmwf_total, 2) if exp_ecmwf_total else None)
                         for k, v in exp_ecmwf_non_null.items()},
    }
    severe_bm = {k: describe(v) for k, v in app_vals.items()}
    severe_bm["gate_null"] = app_null
    severe_bm["ship_formula_computable_rows"] = app_ship_eval_n
    severe_bm["ship_note"] = ("formula SHIP valutata su tutte le righe con input presenti; il client "
                              "pubblicherebbe il valore solo con gate convettivo (showers>=0.1 o code>=95)")

    cross_out = {
        "theta_e_tl_max_diff_k": _r(cross["theta_e_tl_max_diff_k"], 6),
        "theta_e_max_diff_k": _r(cross["theta_e_max_diff_k"], 6),
        "theta_e_pairs": cross["theta_e_pairs"],
        "geo_conversion_max_diff_m": cross["geo_conversion_max_diff_m"],
        "scp": {
            "n": cross["scp"]["n"],
            "app_ge_1": cross["scp"]["app_ge_1"],
            "canonical_ge_1": cross["scp"]["canonical_ge_1"],
            "changed": cross["scp"]["changed"],
            "app": describe(cross["scp"]["app"]),
            "canonical": describe(cross["scp"]["canonical"]),
        },
        "stp": {
            "n": cross["stp"]["n"],
            "app": describe(cross["stp"]["app"]),
            "environment": describe(cross["stp"]["environment"]),
            "spc_effective": describe(cross["stp"]["spc_effective"]),
        },
        "ship": {
            "n": cross["ship"]["n"],
            "app_ml_proxy_44e6": describe(cross["ship"]["app"]),
            "spc_44e6": describe(cross["ship"]["spc_44e6"]),
            "environment_42e6": describe(cross["ship"]["environment_42e6"]),
        },
        "ehi": {
            "n": cross["ehi"]["n"],
            "app_gt0": cross["ehi"]["app_gt0"],
            "app": describe(cross["ehi"]["app"]),
            "canonical": describe(cross["ehi"]["canonical"]),
        },
    }

    thermal_out = {
        "heat_index_applicable_n": termo["heat_applicable_n"],
        "heat_index_applicable": describe(termo["heat_applicable"]),
        "humidex": describe(termo["humidex"]),
        "wind_chill_applicable_n": termo["wind_chill_applicable_n"],
        "wind_chill": describe(termo["wind_chill"]),
        "fog_score": describe(termo["fog_score"]),
    }

    checks = [
        {"id": "cin_non_negative_best_match",
         "pass": cin_sign.get("best_match", {}).get("negative", 1) == 0,
         "detail": cin_sign.get("best_match")},
        {"id": "cin_non_negative_ecmwf",
         "pass": cin_sign.get("ecmwf_ifs", {}).get("negative", 1) == 0,
         "detail": cin_sign.get("ecmwf_ifs")},
        {"id": "k_index_source_always_null_best_match",
         "pass": coverage.get("best_match", {}).get("k_index", {}).get("non_null", -1) == 0},
        {"id": "k_index_source_always_null_ecmwf",
         "pass": coverage.get("ecmwf_ifs", {}).get("k_index", {}).get("non_null", -1) == 0},
        {"id": "z500_agl_below_6000_all_rows",
         "pass": geom["z500_agl_ge_6000_rows"] == 0,
         "detail": {"rows": rows_total, "max_z500_agl_m": geom["z500_agl_m"]["max"]}},
        {"id": "theta_e_tl_forms_equivalent_within_0_05K",
         "pass": cross_out["theta_e_tl_max_diff_k"] is not None and cross_out["theta_e_tl_max_diff_k"] < 0.05},
        {"id": "theta_e_forms_equivalent_within_0_01K",
         "pass": cross_out["theta_e_max_diff_k"] is not None and cross_out["theta_e_max_diff_k"] < 0.01},
        {"id": "brn_standard_0_6km_computable_from_points_dataset",
         "pass": False,
         "detail": "nessun punto arriva a 6 km AGL (max z500 AGL %s m)" % geom["z500_agl_m"]["max"]},
        {"id": "ecmwf_pressure_level_indices_availability",
         "pass": all(v == 0 for k, v in derived_ecmwf["non_null_pct"].items() if k != "pwat"),
         "detail": derived_ecmwf["non_null_pct"]},
    ]

    doc = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "source_file": os.path.basename(source_path) if source_path else None,
        "source_sha256": None,
        "snapshot": {
            "generated_at": points_doc.get("generated_at"),
            "day0": points_doc.get("day0"),
            "schema_version": points_doc.get("schema_version"),
            "models": models,
            "points": n_points,
            "forecast_days": points_doc.get("forecast_days"),
        },
        "catalog_summary": CAT.summary(),
        "coverage": coverage,
        "cin_sign": cin_sign,
        "geometry": geom,
        "derived_experimental_best_match": derived_bm,
        "derived_experimental_ecmwf": derived_ecmwf,
        "severe_app_best_match": severe_bm,
        "sweat_diagnostics": {
            **{k: (_r(v, 4) if isinstance(v, float) else v) for k, v in sweat_diag.items()},
            "negative_shear_term_pct": _r(100.0 * sweat_diag["negative_shear_term"] / sweat_diag["n"], 2) if sweat_diag["n"] else None,
            "either_lt_15kt_pct": _r(100.0 * sweat_diag["either_lt_15kt"] / sweat_diag["n"], 2) if sweat_diag["n"] else None,
        },
        "cross_implementation": cross_out,
        "thermal": thermal_out,
        "inter_model": inter_model,
        "checks": checks,
    }
    return doc


def audit_file(path):
    with open(path, "rb") as fh:
        raw = fh.read()
    doc = json.loads(raw.decode("utf-8"))
    out = audit_points(doc, source_path=path)
    out["source_sha256"] = hashlib.sha256(raw).hexdigest()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit indici MeteoRisk (sola lettura)")
    ap.add_argument("--points", default="data/latest/meteorisk-points.json")
    ap.add_argument("--out", default=None, help="file JSON di output (default: stdout)")
    args = ap.parse_args(argv)
    if not os.path.isfile(args.points):
        print("ERRORE: dataset non trovato: %s" % args.points, file=sys.stderr)
        return 1
    res = audit_file(args.points)
    txt = json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(txt)
        print("scritto", args.out)
    else:
        sys.stdout.write(txt)
    for c in res["checks"]:
        print("CHECK", c["id"], "PASS" if c["pass"] else "INFO/NON-PASS",
              c.get("detail", "") if not c["pass"] else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
