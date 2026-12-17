#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
READ-ONLY audit of the "Mappa dei rischi" (187 DPC zones) logic.
Measures, on the real dataset snapshot in work_1319/build/data (2026-12-11..13),
the rules in work_13111/build/mri-light-1.3.1.11.html (1.3.1.11, BUILD 249):
nebbia da visibility (WMO) + scala unica badge<->fill.

Faithful port of:
  - SnowIceBadge 3.0.0  -> executed via Node on the REAL module (work_snowbadge/snow_ice_badge.js)
  - computeSevereIndices / computeHailMetrics / computeHailFromParams / assessConvOrg
  - detectMesocyclone / mesocycloneEnvironment / computeEHI / calcSCPimproved
  - computeDayMaxForStore / computeAggregateForStore / computeR2ForStore / riskLevelR2
  - computeRisksForAgg / getRiskProfile (default: Sviluppo OFF, Nuovi Indici OFF)
  - computeZoneRiskSummary / zoneRiskComponents / zoneRiskCompare
  - DPCZ buildIndex / worstPoint (scorePointForProvince) / aggFor
Assumption declared: full-day evaluation from hour 0 for all 3 days (no 'from current hour' cut
and no virtual densification points, which are generated client-side and not in the JSON).
"""
import json, math, os, subprocess, sys
from collections import Counter, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
BUILD = os.path.join(ROOT, 'work_1319', 'build', 'data')
OUT = os.path.join(ROOT, 'work_13111', 'evidence', 'audit_after')
os.makedirs(OUT, exist_ok=True)

PTS = json.load(open(os.path.join(BUILD, 'latest', 'meteorisk-points.json'), encoding='utf-8'))['points']
ZONES_DOC = json.load(open(os.path.join(BUILD, 'geography', 'dpc_zones.json'), encoding='utf-8'))
MODELS = ['best_match', 'ecmwf_ifs']
DAYS = [0, 1, 2]

def num(v):
    return None if v is None else v

def clamp(x, a, b):
    return max(a, min(b, x))

# ------------------------------------------------------------------ geometry
G = ZONES_DOC['geometry']
SC, TR = G['scale'], G['translate']

def decode_ring(flat):
    x = y = 0
    pts = []
    for i in range(0, len(flat) - 1, 2):
        x += flat[i]; y += flat[i + 1]
        pts.append((x * SC[0] + TR[0], y * SC[1] + TR[1]))
    return pts

def decode_zone(z):
    polys = []
    for p in z['polygons']:
        polys.append([decode_ring(r) for r in p])
    return polys

def pip_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]; xj, yj = ring[j]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside

def pip_feature(polys, bbox, lon, lat):
    if lon < bbox[0] or lon > bbox[2] or lat < bbox[1] or lat > bbox[3]:
        return False
    for rings in polys:
        if not pip_ring(lon, lat, rings[0]):
            continue
        in_hole = any(pip_ring(lon, lat, rings[r]) for r in range(1, len(rings)))
        if not in_hole:
            return True
    return False

ZONES = []
for idx, z in enumerate(ZONES_DOC['zones']):
    polys = decode_zone(z)
    xs = [pt[0] for rings in polys for ring in rings for pt in ring]
    ys = [pt[1] for rings in polys for ring in rings for pt in ring]
    bbox = [min(xs), min(ys), max(xs), max(ys)]
    ZONES.append({'index': idx, 'name': z['name'], 'zone_id': z.get('zone_id'), 'polys': polys,
                  'bbox': bbox, 'geography': z.get('geography'), 'mean_elevation_m': z.get('mean_elevation_m'),
                  'centroid': z.get('centroid'), 'label_point': z.get('label_point') or z.get('centroid'),
                  'area_km2': z.get('area_km2'), 'comuni_count': z.get('comuni_count')})

def find_zone(lon, lat):
    for zi, z in enumerate(ZONES):
        if pip_feature(z['polys'], z['bbox'], lon, lat):
            return zi
    return -1

def hav_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1 = math.radians(lat1); p2 = math.radians(lat2)
    dp = p2 - p1; dl = math.radians(lon2 - lon1)
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(x))

# index: points per zone (interior) / nearest fallback (same algorithm as DPCZ.buildIndex)
zone_pts = [[] for _ in ZONES]
nearest = [None] * len(ZONES)
assigned = 0
for pi, pt in enumerate(PTS):
    zi = find_zone(pt['lon'], pt['lat'])
    pt['_zone'] = zi
    if zi >= 0:
        zone_pts[zi].append(pi)
        assigned += 1
for zi in range(len(ZONES)):
    if zone_pts[zi]:
        continue
    lp = ZONES[zi]['label_point']
    best, bd = -1, float('inf')
    for pi, pt in enumerate(PTS):
        d = hav_km(lp[1], lp[0], pt['lat'], pt['lon'])
        if d < bd:
            bd = d; best = pi
    zone_pts[zi].append(best)
    nearest[zi] = round(bd, 1)
    PTS[best].setdefault('_nearest_for', []).append(zi)

geo_stats = {
    'points': len(PTS),
    'zones': len(ZONES),
    'points_inside_a_zone': assigned,
    'points_outside_any_zone': len(PTS) - assigned,
    'zones_with_internal_point': sum(1 for z in range(len(ZONES)) if nearest[z] is None),
    'zones_using_nearest_fallback': sum(1 for z in range(len(ZONES)) if nearest[z] is not None),
    'nearest_km_max': max([d for d in nearest if d is not None], default=0),
    'nearest_km_median': sorted([d for d in nearest if d is not None])[len([d for d in nearest if d is not None]) // 2] if any(nearest) else 0,
    'zone_points_min': min(len(a) for a in zone_pts),
    'zone_points_median': sorted(len(a) for a in zone_pts)[len(zone_pts) // 2],
    'zone_points_max': max(len(a) for a in zone_pts),
    'zone_points_hist': dict(Counter(len(a) for a in zone_pts)),
    'nearest_fallback_list': [{'zone': ZONES[z]['name'], 'zone_index': z, 'km': nearest[z],
                               'point': zone_pts[z][0], 'point_province': PTS[zone_pts[z][0]]['sigla']}
                              for z in range(len(ZONES)) if nearest[z] is not None],
}

# ------------------------------------------------------------------ helper: data arrays
def hget(pt, model, name):
    return pt['models'][model]['hourly'].get(name)

def dget(pt, model, name):
    return pt['models'][model]['daily'].get(name)

# ------------------------------------------------------------------ SnowIce payloads (as computeAggregateForStore)
def snow_payload(pt, model, day):
    s = day * 24; e = s + 24
    def cut(name):
        a = hget(pt, model, name)
        return a[s:e] if a is not None else None
    sf = cut('snow_fraction')  # absent in dataset -> None
    prec = cut('precipitation'); swe = cut('snowfall_water_equivalent')
    if not sf and swe is not None and prec is not None:
        sf = []
        for i in range(len(prec)):
            p = prec[i]; w = swe[i]
            sf.append(clamp(w / p, 0.0, 1.0) if (p is not None and p > 0 and w is not None) else None)
    dmax = dget(pt, model, 'temperature_2m_max'); dmin = dget(pt, model, 'temperature_2m_min')
    return {
        'temperature_2m': cut('temperature_2m'),
        'precipitation': prec,
        'snowfall_water_equivalent': swe,
        'snow_fraction': sf,
        'snow_depth': cut('snow_depth'),
        'snowfall': cut('snowfall'),
        'dew_point_2m': cut('dew_point_2m'),
        'weathercode': cut('weathercode'),
        'temperature_2m_max': dmax[day] if dmax is not None and dmax[day] is not None else None,
        'temperature_2m_min': dmin[day] if dmin is not None and dmin[day] is not None else None,
        'elevation_m': pt.get('elevation'),
    }

payloads = []
for pi, pt in enumerate(PTS):
    for m in MODELS:
        for d in DAYS:
            payloads.append({'key': f'{pi}|{m}|{d}', 'payload': snow_payload(pt, m, d)})
p = subprocess.run(['node', os.path.join(os.path.dirname(__file__), 'snow_eval.cjs')],
                   input=json.dumps(payloads), text=True, capture_output=True, cwd=ROOT)
if p.returncode != 0:
    sys.stderr.write(p.stderr); sys.exit(1)
SNOW_RES = json.loads(p.stdout)
SNOW_VERSION = SNOW_RES['version']
SNOW = {}
for k, v in SNOW_RES['results'].items():
    SNOW[tuple(k.split('|'))] = v  # keys ('pi','model','day') as strings -> use str(day)

def snow_badges(pi, m, d):
    return SNOW[(str(pi), m, str(d))]['badges']

# ------------------------------------------------------------------ severe indices / hail
def to_uv_kmh(speed_kmh, dir_deg):
    rad = math.radians(dir_deg); ms = speed_kmh / 3.6
    return (-ms * math.sin(rad), -ms * math.cos(rad))

def geo_to_metres(gph):
    if gph is None:
        return None
    R = 6371000.0; ratio = 1.00122
    return R * gph / (ratio * R - gph)

def geo_agl(gph, elev):
    if gph is None:
        return None
    return max(0.0, geo_to_metres(gph) - (elev or 0))

def levels_agl_table(g850, g700, g500, elev):
    t = {1000: 0.0}
    t[850] = geo_agl(g850, elev); t[700] = geo_agl(g700, elev); t[500] = geo_agl(g500, elev)
    order = [1000, 850, 700, 500]; mid = [975, 950, 925, 900, 800, 600]
    for a in range(len(order) - 1):
        pl, ph = order[a], order[a + 1]
        zl, zh = t[pl], t[ph]
        if zl is None or zh is None:
            continue
        lnL, lnH = math.log(pl), math.log(ph)
        for p in mid:
            if p >= pl or p <= ph:
                continue
            tt = (lnH - math.log(p)) / (lnH - lnL)
            t[p] = zl + tt * (zh - zl)
    return t

def mean_wind(levels):
    if not levels:
        return (0.0, 0.0)
    return (sum(l[0] for l in levels) / len(levels), sum(l[1] for l in levels) / len(levels))

def mean_wind_strata(levels, zagl):
    if not levels or not zagl:
        return 0.0, 0.0
    mu = mv = wsum = 0.0
    for i in range(len(levels) - 1):
        z1, z2 = zagl[i], zagl[i + 1]
        dH = max(0.0, z2 - z1) if (z1 is not None and z2 is not None) else 0.0
        if dH <= 0:
            continue
        um = (levels[i][0] + levels[i + 1][0]) / 2
        vm = (levels[i][1] + levels[i + 1][1]) / 2
        mu += um * dH; mv += vm * dH; wsum += dH
    if wsum <= 0:
        return mean_wind(levels)
    return mu / wsum, mv / wsum

def bunkers_rm(levels06, zagl):
    mu, mv = mean_wind_strata(levels06, zagl) if zagl else mean_wind(levels06)
    u0, v0 = levels06[0]; uT, vT = levels06[-1]
    shx, shy = uT - u0, vT - v0
    shmag = math.hypot(shx, shy)
    if shmag < 0.1:
        return mu, mv
    dev = 7.5
    return mu + dev * shy / shmag, mv + dev * (-shx) / shmag

def srh03km(levels, cx, cy):
    srh = 0.0
    for i in range(len(levels) - 1):
        u1, v1 = levels[i]; u2, v2 = levels[i + 1]
        srh += (u2 - cx) * (v1 - cy) - (u1 - cx) * (v2 - cy)
    return srh

def compute_severe_indices(pt, m, ix):
    h = pt['models'][m]['hourly']
    elev = pt.get('elevation') or 0
    cape = h['cape'][ix] if h.get('cape') else 0
    if not cape or cape < 100:
        return {'shear06': 0, 'srh3': 0, 'scp': 0, 'dls03': 0, 'stormMotion': (0, 0), 'shear01': 0, 'srh1': 0}
    w10 = h.get('windspeed_10m', [0] * 72)[ix] or 0
    d10 = h.get('winddirection_10m', [0] * 72)[ix] or 0
    sfc = to_uv_kmh(w10, d10)
    wnd = {}
    any_core = False
    for pl in [925, 850, 700, 500, 1000, 975, 950, 900, 800, 600]:
        ws = h.get(f'wind_speed_{pl}hPa', [None] * 72)[ix] if h.get(f'wind_speed_{pl}hPa') else None
        wd = h.get(f'wind_direction_{pl}hPa', [None] * 72)[ix] if h.get(f'wind_direction_{pl}hPa') else None
        if ws is not None and wd is not None:
            wnd[pl] = to_uv_kmh(ws, wd)
            if pl in (925, 850, 700, 500):
                any_core = True
    if (not any_core) or wnd.get(700) is None or wnd.get(500) is None:
        return {'shear06': 0, 'srh3': 0, 'scp': 0, 'dls03': 0, 'stormMotion': (0, 0), 'shear01': 0, 'srh1': 0}
    g850 = h['geopotential_height_850hPa'][ix] if h.get('geopotential_height_850hPa') else None
    g700 = h['geopotential_height_700hPa'][ix] if h.get('geopotential_height_700hPa') else None
    g500 = h['geopotential_height_500hPa'][ix] if h.get('geopotential_height_500hPa') else None
    ztable = levels_agl_table(g850, g700, g500, elev)
    levels03 = [sfc] + [wnd[pl] for pl in [1000, 975, 950, 925, 900, 850, 800, 700] if pl in wnd]
    levels06 = [sfc] + [wnd[pl] for pl in [1000, 975, 950, 925, 900, 850, 800, 700, 600, 500] if pl in wnd]
    z06 = [0.0] + [ztable.get(pl) for pl in [1000, 975, 950, 925, 900, 850, 800, 700, 600, 500] if pl in wnd]
    l500 = wnd[500]
    shear06 = math.hypot(l500[0] - sfc[0], l500[1] - sfc[1])
    sm = bunkers_rm(levels06, z06)
    srh3 = srh03km(levels03, sm[0], sm[1])
    l850 = wnd.get(850)
    shear01 = math.hypot(l850[0] - sfc[0], l850[1] - sfc[1]) if l850 else 0
    levels01 = [sfc] + [wnd[pl] for pl in [1000, 975, 950, 925, 900, 850] if pl in wnd]
    srh1 = srh03km(levels01, sm[0], sm[1]) if len(levels01) >= 2 else 0
    l700 = wnd[700]
    dls03 = math.hypot(l700[0] - sfc[0], l700[1] - sfc[1])
    scp = calc_scp(cape, shear06, srh3)
    return {'shear06': shear06, 'srh3': srh3, 'scp': scp, 'dls03': dls03, 'stormMotion': sm,
            'shear01': shear01, 'srh1': srh1}

def calc_scp(cape, shear06, srh3):
    if cape is None or cape < 100:
        return 0
    cape_term = cape / 1000.0
    shear_term = 0 if shear06 < 10 else min(shear06 / 20.0, 1.0)
    srh_term = 0 if srh3 < 50 else min(srh3 / 100.0, 1.5)
    return cape_term * shear_term * srh_term

def compute_ehi(cape, srh3):
    if cape is None or cape < 100 or (srh3 or 0) < 20:
        return 0
    return (cape / 1000.0) * (srh3 / 150.0)

def mesocyclone_env(cape, shear06, srh3, scp):
    if cape is None or not math.isfinite(cape):
        return False
    cape_ok = (cape >= 500) or (cape >= 150 and shear06 >= 18 and srh3 >= 80)
    ehi = compute_ehi(cape, srh3)
    return cape_ok and shear06 >= 18 and srh3 >= 80 and (scp >= 1.0 or ehi >= 0.5)

def detect_meso(cape, shear06, srh3, scp, code, rain):
    return mesocyclone_env(cape, shear06, srh3, scp) and 95 <= code <= 99

def mixing_ratio(td, p):
    if td is None or p is None:
        return None
    e = 6.112 * math.exp(17.67 * td / (td + 243.5))
    return max(0.1, 0.622 * e / (p - e) * 1000.0)

def compute_hail_from_params(cape, dls, precip, code, t700, t500, z700, z500, td2m, pmsl, fzl_agl, elev):
    res = {'category': 'none', 'size_mm': 0, 'wmaxshear': 0, 'ship': 0, 'dls': dls, 'fzl_agl': fzl_agl, 'cape': cape}
    if cape < 100 or dls < 5:
        return res
    wmaxshear = math.sqrt(2 * cape) * dls
    res['wmaxshear'] = wmaxshear
    ship = 0.0
    if all(v is not None for v in (t700, t500, z700, z500, td2m, pmsl)):
        mr = mixing_ratio(td2m, pmsl)
        h700g = geo_to_metres(z700); h500g = geo_to_metres(z500)
        dH = 0.0
        if h700g is not None and h500g is not None:
            dH = (h500g - h700g) / 1000.0
        lr = (t700 - t500) / dH if dH > 0.1 else (t700 - t500) / ((z500 - z700) / 1000.0)
        if mr is not None and lr > 0 and math.isfinite(lr):
            mr_c = max(7.0, min(mr, 13.6)); shr_c = max(7.0, min(dls, 30.0))
            t500_abs = max(abs(t500), 5.5)
            ship = (cape * mr_c * lr * t500_abs * shr_c) / 44000000.0
            if cape < 1300:
                ship *= (cape / 1300.0)
            if lr < 5.8:
                ship *= (lr / 5.8)
            if fzl_agl is not None and fzl_agl < 2400:
                ship *= (fzl_agl / 2400.0)
    res['ship'] = ship
    fzl_penalty = 1.0
    if fzl_agl is not None and 4000 < fzl_agl <= 4500:
        fzl_penalty = max(0.3, 1.0 - (fzl_agl - 4000) / 3000.0)
    code_boost = 1.2 if code in (96, 99) else 1.0
    wms_adj = wmaxshear * fzl_penalty * code_boost
    if wms_adj < 300:
        cat, size = 'none', 0
    elif wms_adj < 500:
        cat, size = 'small', 10
    elif wms_adj < 1000:
        cat, size = 'small-medium', 20
    elif wms_adj < 1500:
        cat, size = 'medium-large', 35
    elif wms_adj < 2000:
        cat, size = 'large', 50
    else:
        cat, size = 'very-large', 80
    if ship > 1.0 and cat == 'small-medium':
        cat, size = 'medium-large', 35
    if code < 95 and wms_adj < 300:
        cat, size = 'none', 0
    if fzl_agl is not None and fzl_agl > 4500:
        if cat in ('small', 'small-medium'):
            cat, size = 'none', 0
        elif cat == 'medium-large':
            cat, size = 'small-medium', 20
    res['category'] = cat; res['size_mm'] = size
    return res

def compute_hail_metrics(pt, m, ix):
    h = pt['models'][m]['hourly']; elev = pt.get('elevation') or 0
    cape = h['cape'][ix] or 0
    code = h['weathercode'][ix] if h.get('weathercode') else 0
    precip = h['precipitation'][ix] if h.get('precipitation') else 0
    result = {'category': 'none', 'size_mm': 0, 'wmaxshear': 0, 'ship': 0, 'dls': 0, 'fzl_agl': None, 'cape': cape, 'code': code}
    if not cape or cape < 100:
        return result
    conv_precip = h['showers'][ix] if h.get('showers') else 0
    if conv_precip < 0.1 and code < 95:
        w10 = h['windspeed_10m'][ix] if h.get('windspeed_10m') else 0
        d10 = h['winddirection_10m'][ix] if h.get('winddirection_10m') else 0
        sfc = to_uv_kmh(w10, d10)
        w500 = h.get('wind_speed_500hPa', [None] * 72)[ix] if h.get('wind_speed_500hPa') else None
        d500 = h.get('wind_direction_500hPa', [None] * 72)[ix] if h.get('wind_direction_500hPa') else None
        if w500 is not None and d500 is not None:
            l500 = to_uv_kmh(w500, d500)
            result['dls'] = math.hypot(l500[0] - sfc[0], l500[1] - sfc[1])
        else:
            result['dls'] = 0
        result['wmaxshear'] = math.sqrt(2 * cape) * result['dls']
        fz = h['freezing_level_height'][ix] if h.get('freezing_level_height') else None
        result['fzl_agl'] = max(0, fz - elev) if fz is not None else None
        return result
    w10 = h['windspeed_10m'][ix] if h.get('windspeed_10m') else 0
    d10 = h['winddirection_10m'][ix] if h.get('winddirection_10m') else 0
    sfc = to_uv_kmh(w10, d10)
    w500 = h.get('wind_speed_500hPa', [None] * 72)[ix] if h.get('wind_speed_500hPa') else None
    d500 = h.get('wind_direction_500hPa', [None] * 72)[ix] if h.get('wind_direction_500hPa') else None
    if w500 is None or d500 is None:
        return result
    l500 = to_uv_kmh(w500, d500)
    dls = math.hypot(l500[0] - sfc[0], l500[1] - sfc[1])
    fz = h['freezing_level_height'][ix] if h.get('freezing_level_height') else None
    fzl_agl = max(0, fz - elev) if fz is not None else None
    g = lambda name: (h[name][ix] if h.get(name) else None)
    r = compute_hail_from_params(cape, dls, conv_precip, code,
                                 g('temperature_700hPa'), g('temperature_500hPa'),
                                 g('geopotential_height_700hPa'), g('geopotential_height_500hPa'),
                                 g('dew_point_2m'), g('pressure_msl'), fzl_agl, elev)
    r['code'] = code
    return r

def assess_conv_org(o):
    cape = o.get('cape'); srh3 = o.get('srh3'); wms6 = o.get('wms6') or 0; scp = o.get('scp')
    rh850 = o.get('rh850'); rh700 = o.get('rh700')
    if cape is not None and not math.isfinite(cape): cape = None
    if srh3 is not None and not math.isfinite(srh3): srh3 = None
    if not math.isfinite(wms6): wms6 = 0
    if scp is not None and not math.isfinite(scp): scp = None
    if rh850 is not None and not math.isfinite(rh850): rh850 = None
    if rh700 is not None and not math.isfinite(rh700): rh700 = None
    rh_mid = None; rh_hours = 0
    if rh850 is not None and rh700 is not None:
        rh_mid = (rh850 + rh700) / 2; rh_hours = 2
    elif rh850 is not None:
        rh_mid = rh850; rh_hours = 1
    elif rh700 is not None:
        rh_mid = rh700; rh_hours = 1
    trigger = 95 <= (o.get('code') or 0) <= 99
    env_wms = wms6 >= 800
    env_srh = (srh3 is not None and srh3 >= 80) and (cape is not None and cape >= 150)
    env = env_wms or env_srh
    level = 0; kind = 'none'
    if env:
        if trigger:
            kind = 'event'; level = 5 if o.get('meso') else 3
        else:
            kind = 'potential'; level = 1
        if rh_mid is not None and rh_mid < 50:
            level = max(1, level - 1)
    return {'kind': kind, 'level': level, 'trigger': trigger, 'env': env, 'rhMid': rh_mid,
            'rhHours': rh_hours, 'dryVeto': (rh_mid is not None and rh_mid < 50),
            'mesoPotential': bool(o.get('mesoPotential'))}

# ------------------------------------------------------------------ day aggregate (computeDayMaxForStore + computeAggregateForStore)
SEV_CACHE = {}
HML_CACHE = {}

def sev(pti, m, ix):
    k = (pti, m, ix)
    if k not in SEV_CACHE:
        SEV_CACHE[k] = compute_severe_indices(PTS[pti], m, ix)
    return SEV_CACHE[k]

def hail(pti, m, ix):
    k = (pti, m, ix)
    if k not in HML_CACHE:
        HML_CACHE[k] = compute_hail_metrics(PTS[pti], m, ix)
    return HML_CACHE[k]

def day_max(pti, m, day):
    pt = PTS[pti]; h = pt['models'][m]['hourly']; elev = pt.get('elevation') or 0
    d = day
    best_idx = -1; best_cape = 0
    for hh in range(24):
        ci = d * 24 + hh
        cv = h['cape'][ci] if h.get('cape') else 0
        if cv > best_cape:
            best_cape = cv; best_idx = ci
    if best_idx < 0:
        return {'repIdx': -1, 'severeIndices': None, 'hailMetrics': None, 'hailSizeMetrics': None,
                'scLevel': 0, 'scHour': -1, 'scReal': False, 'scKind': 'none', 'scRhMid': None,
                'scRhHours': 0, 'scDryVeto': False, 'scReasons': [], 'scMesoPotential': False}
    scLevel = 0; scHour = -1; scReal = False; scKind = 'none'; scRhMid = None; scRhHours = 0
    scDryVeto = False; scReasons = []; scMesoPotential = False
    hail_size_peak = None; hail_size_hour = -1
    for hh in range(24):
        ix = d * 24 + hh
        code = h['weathercode'][ix] if h.get('weathercode') else 0
        rain = h['precipitation'][ix] if h.get('precipitation') else 0
        capeM = h['cape'][ix] if h.get('cape') else 0
        si = sev(pti, m, ix)
        hm = dict(hail(pti, m, ix))
        hm['cin'] = h['convective_inhibition'][ix] if h.get('convective_inhibition') else None
        hm['li'] = h['lifted_index'][ix] if h.get('lifted_index') else None
        hm['kIndex'] = h['k_index'][ix] if h.get('k_index') else None
        if hm and (hail_size_peak is None or (hm.get('size_mm') or 0) > (hail_size_peak.get('size_mm') or 0)):
            hail_size_peak = dict(hm); hail_size_peak['peakHour'] = ix; hail_size_hour = ix
        meso = detect_meso(capeM, si.get('shear06') or 0, si.get('srh3') or 0, si.get('scp') or 0, code, rain)
        ca = assess_conv_org({
            'code': code, 'rain': rain, 'cape': capeM, 'srh3': si.get('srh3'),
            'wms6': hm.get('wmaxshear') or 0, 'scp': si.get('scp'),
            'rh850': h['relative_humidity_850hPa'][ix] if h.get('relative_humidity_850hPa') else None,
            'rh700': h['relative_humidity_700hPa'][ix] if h.get('relative_humidity_700hPa') else None,
            'meso': meso,
            'mesoPotential': mesocyclone_env(capeM, si.get('shear06') or 0, si.get('srh3') or 0, si.get('scp') or 0),
        })
        if ca['level'] > scLevel:
            scLevel = ca['level']; scHour = ix; scReal = ca['kind'] == 'event'
            scKind = ca['kind']; scRhMid = ca['rhMid']; scRhHours = ca['rhHours']
            scDryVeto = ca['dryVeto']; scReasons = []
        scMesoPotential = scMesoPotential or bool(ca['mesoPotential'])
    rep_idx = scHour if (scLevel >= 1 and scHour >= 0) else best_idx
    si_rep = sev(pti, m, rep_idx)
    hm_rep = dict(hail(pti, m, rep_idx))
    h = pt['models'][m]['hourly']
    hm_rep['cin'] = h['convective_inhibition'][rep_idx] if h.get('convective_inhibition') else None
    hm_rep['li'] = h['lifted_index'][rep_idx] if h.get('lifted_index') else None
    hm_rep['kIndex'] = h['k_index'][rep_idx] if h.get('k_index') else None
    return {'repIdx': rep_idx, 'severeIndices': si_rep, 'hailMetrics': hm_rep,
            'hailSizeMetrics': hail_size_peak or hm_rep, 'hailSizeHour': hail_size_hour,
            'scLevel': scLevel, 'scHour': scHour, 'scReal': scReal, 'scKind': scKind,
            'scRhMid': scRhMid, 'scRhHours': scRhHours, 'scDryVeto': scDryVeto, 'scReasons': scReasons,
            'scMesoPotential': scMesoPotential}

# 1.3.1.11 - scala unica badge <-> fill: stesse soglie dei badge.
RAIN_LEVEL_THRESHOLDS = [1, 15, 45, 90]
WIND_GUST_LEVEL_THRESHOLDS = [25, 40, 60, 80]

def risk_level_rain_value(rain):
    r = rain if (rain is not None and math.isfinite(rain)) else 0
    if r > RAIN_LEVEL_THRESHOLDS[3]: return 4
    if r > RAIN_LEVEL_THRESHOLDS[2]: return 3
    if r > RAIN_LEVEL_THRESHOLDS[1]: return 2
    if r > RAIN_LEVEL_THRESHOLDS[0]: return 1
    return 0

def risk_level_wind_value(gusts):
    g = gusts if (gusts is not None and math.isfinite(gusts)) else 0
    if g > WIND_GUST_LEVEL_THRESHOLDS[3]: return 4
    if g > WIND_GUST_LEVEL_THRESHOLDS[2]: return 3
    if g > WIND_GUST_LEVEL_THRESHOLDS[1]: return 2
    if g > WIND_GUST_LEVEL_THRESHOLDS[0]: return 1
    return 0

def risk_level_rain_badge(o):
    o = o or {}
    rain = o.get('rain') if (o.get('rain') is not None and math.isfinite(o.get('rain'))) else 0
    prob = o.get('prob') if (o.get('prob') is not None and math.isfinite(o.get('prob'))) else 0
    showers = o.get('showers') if (o.get('showers') is not None and math.isfinite(o.get('showers'))) else 0
    code = o.get('code') or 0
    is_thunder = 95 <= code <= 99
    lvl = risk_level_rain_value(rain)
    if lvl <= 0 and prob > 60: lvl = 1
    if is_thunder and lvl <= 1: lvl = 0
    if lvl <= 0 and not is_thunder and showers > 0.1 and (prob >= 10 or rain > 0.1): lvl = 1
    return lvl

def risk_level_wind_badge(o):
    o = o or {}
    g = o.get('gusts') if (o.get('gusts') is not None and math.isfinite(o.get('gusts'))) else (
        o.get('wind') if (o.get('wind') is not None and math.isfinite(o.get('wind'))) else 0)
    return risk_level_wind_value(g)

def risk_level_r2(o):
    o = o or {}
    return max(risk_level_rain_badge(o), risk_level_wind_badge(o))

def risk_rain_reason(o, lvl):
    o = o or {}
    rain = o.get('rain') if (o.get('rain') is not None and math.isfinite(o.get('rain'))) else 0
    prob = o.get('prob') if (o.get('prob') is not None and math.isfinite(o.get('prob'))) else 0
    if lvl >= 4: return 'pioggia oltre 90 mm'
    if lvl == 3: return 'pioggia oltre 45 mm'
    if lvl == 2: return 'pioggia oltre 15 mm'
    if lvl == 1:
        if rain > 1: return 'pioggia oltre 1 mm'
        if prob > 60: return 'probabilita di pioggia oltre 60%'
        return 'rovescio convettivo previsto (showers > 0,1 mm)'
    return 'nessun rischio rilevante'

def risk_wind_reason(lvl):
    if lvl >= 4: return 'raffiche oltre 80 km/h'
    if lvl == 3: return 'raffiche oltre 60 km/h'
    if lvl == 2: return 'raffiche oltre 40 km/h'
    if lvl == 1: return 'raffiche oltre 25 km/h'
    return 'nessun rischio rilevante'

def r2_reason(o):
    o = o or {}
    rl = risk_level_rain_badge(o); wl = risk_level_wind_badge(o)
    if rl >= wl and rl > 0: return risk_rain_reason(o, rl)
    if wl > 0: return risk_wind_reason(wl)
    return 'nessun rischio rilevante'

def r2_for_day(pti, m, day):
    pt = PTS[pti]; h = pt['models'][m]['hourly']; daily = pt['models'][m]['daily']
    d = day
    rain_sum = 0.0; gust_max = 0.0; prob_max = 0.0; showers_sum = 0.0
    for k in range(24):
        ix = d * 24 + k
        rv = h['precipitation'][ix] if h.get('precipitation') else None
        if rv is not None: rain_sum += rv
        gv = h['windgusts_10m'][ix] if h.get('windgusts_10m') else None
        if gv is not None and gv > gust_max: gust_max = gv
        pv = h['precipitation_probability'][ix] if h.get('precipitation_probability') else None
        if pv is not None and pv > prob_max: prob_max = pv
        sv = h['showers'][ix] if h.get('showers') else None
        if sv is not None: showers_sum += sv
    ps = daily.get('precipitation_sum')
    rain = ps[d] if (ps and ps[d] is not None) else rain_sum
    # probabilita' e temporale del giorno: stessi valori del badge (max ore / best day code)
    prob = prob_max
    code = best_day_code(pti, m, day)
    o = {'rain': rain, 'gusts': gust_max, 'prob': prob, 'code': code, 'showers': showers_sum}
    return {'level': risk_level_r2(o), 'reason': r2_reason(o)}

def best_day_code(pti, m, day):
    pt = PTS[pti]; h = pt['models'][m]['hourly']; daily = pt['models'][m]['daily']
    wc_arr = daily.get('weathercode')
    best = wc_arr[day] if (wc_arr and wc_arr[day] is not None) else 0
    for wc in range(24):
        ix = day * 24 + wc
        wcv = h['weathercode'][ix] if h.get('weathercode') else 0
        wcp = h['precipitation'][ix] if h.get('precipitation') else 0
        if wcv >= 95 and wcv > best:
            best = wcv
        elif wcv >= 95:
            best = max(best, 95)
        elif wcv in (80, 81, 82) and wcp > 0.1 and best < 85:
            best = wcv
    return best

# 1.3.1.11 - nebbia da visibility (WMO) con fallback codice WMO 45/48 (L1).
FOG_VIS_L1 = 1000; FOG_VIS_L2 = 500; FOG_VIS_L3 = 200; FOG_VIS_L4 = 50

def fog_level_from_visibility(vis):
    if vis is None or not isinstance(vis, (int, float)) or not math.isfinite(vis):
        return 0
    if vis < FOG_VIS_L4: return 4
    if vis < FOG_VIS_L3: return 3
    if vis < FOG_VIS_L2: return 2
    if vis < FOG_VIS_L1: return 1
    return 0

def fog_view(pti, m, day):
    pt = PTS[pti]; h = pt['models'][m]['hourly']
    scores = [None] * 24; codes = [None] * 24; qualifies = [False] * 24
    best = None; best_hour = -1; signal_code = 0; signal_hour = -1
    fog_level = 0; fog_level_hour = -1; fog_level_vis = None
    fog_level_source = None; fog_level_code = None
    vis_arr = h.get('visibility') or []
    for fh in range(24):
        fi = day * 24 + fh
        fT = h['temperature_2m'][fi] if h.get('temperature_2m') else None
        fD = h['dew_point_2m'][fi] if h.get('dew_point_2m') else None
        fW = h['windspeed_10m'][fi] if h.get('windspeed_10m') else None
        fH = h['relativehumidity_2m'][fi] if h.get('relativehumidity_2m') else None
        fC = h['weathercode'][fi] if h.get('weathercode') else None
        s = None
        if fT is not None and fD is not None:
            s = fog_score_c(fT - fD, fW, fH)
        scores[fh] = s; codes[fh] = fC
        ok = (s is not None and math.isfinite(s) and s >= 75 and
              fW is not None and math.isfinite(fW) and fW <= 4.0 and
              fH is not None and math.isfinite(fH) and fH >= 95.0)
        qualifies[fh] = bool(ok)
        if ok and (best is None or s > best):
            best = s; best_hour = fh
        if (fC == 45 or fC == 48) and (signal_code == 0 or fC > signal_code):
            signal_code = fC; signal_hour = fh
        fV = vis_arr[fi] if fi < len(vis_arr) else None
        has_vis = fV is not None and isinstance(fV, (int, float)) and math.isfinite(fV)
        is_fog_code = fC in (45, 48)
        h_lv = fog_level_from_visibility(fV) if has_vis else (1 if is_fog_code else 0)
        h_src = 'visibility' if has_vis else ('wmo_code' if is_fog_code else None)
        better = False
        if h_lv > fog_level: better = True
        elif h_lv == fog_level and h_lv >= 1:
            if h_src == 'visibility' and fog_level_source != 'visibility': better = True
            elif h_src == 'visibility' and fog_level_source == 'visibility' and has_vis and fog_level_vis is not None and fV < fog_level_vis: better = True
        if better:
            fog_level = h_lv; fog_level_hour = fh
            fog_level_vis = fV if has_vis else None
            fog_level_source = h_src
            fog_level_code = fC if is_fog_code else None
    return {'score': best, 'hour': best_hour, 'signalCode': signal_code or None, 'signalHour': signal_hour,
            'level': fog_level, 'levelHour': fog_level_hour, 'visibility': fog_level_vis,
            'source': fog_level_source, 'code': fog_level_code}

def fog_score_c(dpd, wind, rh):
    if any(v is None or not math.isfinite(v) for v in (dpd, wind, rh)):
        return None
    sat = clamp((4.0 - dpd) / (4.0 - 1.0), 0, 1)
    calm = clamp((22.0 - wind) / (22.0 - 4.0), 0, 1)
    hum = clamp((rh - 80.0) / (100.0 - 80.0), 0, 1)
    return round(100 * (0.55 * sat + 0.25 * calm + 0.20 * hum))

def elev_band(elev):
    if elev is None or not isinstance(elev, (int, float)):
        return None
    if elev < 300: return 'pianura'
    if elev <= 800: return 'collina'
    return 'montagna'

# agg for one point/model/day (store = this point, tempRef = optional dict)
def build_agg(pti, m, day, temp_ref_pti=None):
    pt = PTS[pti]; h = pt['models'][m]['hourly']; daily = pt['models'][m]['daily']
    dm = day_max(pti, m, day)
    r2 = r2_for_day(pti, m, day)
    if dm['scLevel'] >= 5 and dm['scKind'] == 'event':
        r2 = {'level': 4, 'reason': 'temporale con innesco previsto (ambiente favorevole NWP)'}  # Sviluppo OFF cap 4
    s = day * 24; e = s + 24
    ws = [v for v in h['windspeed_10m'][s:e] if v is not None] if h.get('windspeed_10m') else []
    prob = [v for v in h['precipitation_probability'][s:e] if v is not None] if h.get('precipitation_probability') else []
    gust = [v for v in h['windgusts_10m'][s:e] if v is not None] if h.get('windgusts_10m') else []
    shows = [v for v in h['showers'][s:e] if v is not None] if h.get('showers') else []
    bp = best_day_code(pti, m, day) if False else None
    # code scan (uses best_day_code helper with pt)
    code = best_day_code_code(pt, m, day)
    cape = h['cape'][dm['repIdx']] if dm['repIdx'] >= 0 and h.get('cape') else None
    ps = daily.get('precipitation_sum')
    rain = ps[day] if (ps and ps[day] is not None) else sum(v for v in h['precipitation'][s:e] if v is not None)
    tr = PTS[temp_ref_pti] if temp_ref_pti is not None else pt
    tref = tr['models'][m]
    tmax_ref = tref['daily']['temperature_2m_max'][day] if tref['daily'].get('temperature_2m_max') else None
    tmin_ref = tref['daily']['temperature_2m_min'][day] if tref['daily'].get('temperature_2m_min') else None
    frost = fog_view(pti, m, day)
    return {
        'pti': pti, 'model': m, 'day': day,
        'snowIcePayload': snow_payload(pt, m, day),
        'prob': max(prob) if prob else 0,
        'rain': rain,
        'showers': sum(shows) if shows else 0,
        'wind': (sum(ws) / len(ws)) if ws else 0,
        'gusts': max(gust) if gust else 0,
        'code': code,
        'tempMax': daily['temperature_2m_max'][day] if daily.get('temperature_2m_max') else None,
        'tempMin': daily['temperature_2m_min'][day] if daily.get('temperature_2m_min') else None,
        'tempMaxRef': tmax_ref, 'tempMinRef': tmin_ref,
        'tempRefBand': elev_band(tr.get('elevation')),
        'tempRefElev': tr.get('elevation'),
        'cape': cape,
        'severeIndices': dm['severeIndices'],
        'hailMetrics': dm['hailMetrics'],
        'hailSizeMetrics': dm['hailSizeMetrics'],
        'scLevel': dm['scLevel'], 'scHour': dm['scHour'], 'scReal': dm['scReal'], 'scKind': dm['scKind'],
        'scRhMid': dm['scRhMid'], 'scRhHours': dm['scRhHours'], 'scDryVeto': dm['scDryVeto'],
        'scMesoPotential': dm['scMesoPotential'], 'scReasons': dm['scReasons'],
        'rh850': h['relative_humidity_850hPa'][dm['repIdx']] if (dm['repIdx'] >= 0 and h.get('relative_humidity_850hPa')) else None,
        'rh700': h['relative_humidity_700hPa'][dm['repIdx']] if (dm['repIdx'] >= 0 and h.get('relative_humidity_700hPa')) else None,
        'r2Level': r2['level'], 'r2Reason': r2['reason'],
        'fog': frost,
        'elevation': pt.get('elevation'),
    }

def best_day_code_code(pt, m, day):
    h = pt['models'][m]['hourly']; daily = pt['models'][m]['daily']
    wc_arr = daily.get('weathercode')
    best = wc_arr[day] if (wc_arr and wc_arr[day] is not None) else 0
    for wc in range(24):
        ix = day * 24 + wc
        wcv = h['weathercode'][ix] if h.get('weathercode') else 0
        wcp = h['precipitation'][ix] if h.get('precipitation') else 0
        if wcv >= 95 and wcv > best:
            best = wcv
        elif wcv >= 95:
            best = max(best, 95)
        elif wcv in (80, 81, 82) and wcp > 0.1 and best < 85:
            best = wcv
    return best

# ------------------------------------------------------------------ risks (computeRisksForAgg, default dev=False)
def get_risk_profile(prob, rain, wind, code, cape, si):
    shear = (si or {}).get('shear06', 0); srh = (si or {}).get('srh3', 0); scp = (si or {}).get('scp', 0)
    is_meso = detect_meso(cape, shear, srh, scp, code, rain)
    level = 1
    if is_meso:
        return 5
    if rain > 45 or wind > 60 or (95 <= code <= 99):
        return 4
    if rain > 15 or wind > 40 or (80 <= code <= 90) or (95 <= code <= 99):
        return 3
    if prob > 60 or rain > 1 or wind > 25:
        return 2
    if prob > 20 or rain > 0.2:
        return 1
    return level

def compute_risks_for_agg(agg, snow_badges_list, dev=False):
    risks = []
    si = agg.get('severeIndices') or {}
    code = agg.get('code') or 0
    cape = agg.get('cape') or 0
    prob = agg.get('prob') or 0
    rain = agg.get('rain') or 0
    is_thunder = 95 <= code <= 99
    conv = (agg.get('showers') or 0) > 0.1
    h = agg.get('hailMetrics') or {}
    has_conv_env = is_thunder or prob > 30 or rain > 2 or cape >= 200
    heat_shower = conv and not (si.get('shear06', 0) >= 20 or si.get('scp', 0) >= 0.5 or
                                (h.get('wmaxshear') or 0) >= 500 or cape >= 2500)
    if agg.get('scLevel', 0) >= 1:
        conv_assess = {'kind': agg['scKind'], 'level': agg['scLevel'], 'trigger': agg['scReal'],
                       'rhMid': agg.get('scRhMid'), 'rhHours': agg.get('scRhHours'),
                       'dryVeto': agg.get('scDryVeto'), 'mesoPotential': agg.get('scMesoPotential')}
    else:
        conv_assess = assess_conv_org({
            'code': code, 'rain': rain, 'cape': cape, 'srh3': si.get('srh3'),
            'wms6': h.get('wmaxshear') or 0, 'scp': si.get('scp'),
            'rh850': agg.get('rh850'), 'rh700': agg.get('rh700'),
            'meso': detect_meso(cape, si.get('shear06', 0), si.get('srh3', 0), si.get('scp', 0), code, rain),
            'mesoPotential': agg.get('scMesoPotential', False),
        })
    if conv_assess and conv_assess['kind'] != 'none' and conv_assess['level'] >= 1:
        lvl = conv_assess['level']
        if not dev:
            lvl = min(4, lvl)
        risks.append({'id': 'supercell', 'level': lvl, 'potential': conv_assess['kind'] == 'potential',
                      'convEvent': conv_assess['kind'] == 'event', 'meso': conv_assess['level'] >= 5,
                      'mesoPotential': bool(conv_assess.get('mesoPotential'))})
    rain_level = 0
    if rain > 1:
        rain_level = 4 if rain > 90 else 3 if rain > 45 else 2 if rain > 15 else 1
    elif prob > 60:
        rain_level = 1
    if is_thunder and rain_level <= 1:
        rain_level = 0
    if rain_level:
        risks.append({'id': 'rain', 'level': rain_level, 'conv': conv, 'heat': heat_shower})
    elif (not is_thunder) and conv and (prob >= 10 or rain > 0.1):
        risks.append({'id': 'rain', 'level': 1, 'conv': True, 'heat': heat_shower})
    elif (not is_thunder) and (prob >= 10 or rain > 0.1):
        risks.append({'id': 'rain', 'level': 1, 'info': True})
    gust_active = agg.get('gusts') if agg.get('gusts') is not None else (agg.get('wind') or 0)
    if (gust_active or 0) > 25:
        wl = 4 if gust_active > 80 else 3 if gust_active > 60 else 2 if gust_active > 40 else 1
        risks.append({'id': 'wind', 'level': wl, 'value': gust_active})
    # 1.3.1.11 - nebbia da visibility (WMO), visibile di default; fallback codice 45/48.
    fog = agg.get('fog') or {}
    if fog.get('level', 0) >= 1:
        risks.append({'id': 'fog', 'level': fog['level'],
                      'visibility': fog.get('visibility') if fog.get('source') == 'visibility' else None,
                      'source': fog.get('source'), 'code': fog.get('code'),
                      'hour': fog.get('levelHour')})
    if is_thunder:
        tlvl = 3 if (si.get('scp') or 0) > 0.2 else 2
        if dev and detect_meso(cape, si.get('shear06', 0), si.get('srh3', 0), si.get('scp', 0), code, rain):
            tlvl = 4
        elif dev and (si.get('scp') or 0) > 0.5:
            tlvl = max(tlvl, 3)
        risks.append({'id': 'thunderstorm', 'level': tlvl, 'organized': conv_assess['kind'] == 'event',
                      'orgClass': None})
    elif conv:
        hm = agg.get('hailMetrics') or {}
        li_c = hm.get('li'); k_c = hm.get('kIndex'); cin_c = hm.get('cin')
        env_conv = cape >= 250 or (li_c is not None and li_c <= -3) or (k_c is not None and k_c >= 26)
        capped = (cin_c is not None and abs(cin_c) > 150)
        if env_conv and not capped:
            tpos = 2 if (cape >= 1000 or (li_c is not None and li_c <= -6) or (k_c is not None and k_c >= 31)) else 1
            risks.append({'id': 'thunderstorm', 'level': tpos, 'poss': True, 'orgClass': None})
    hail_for_day = agg.get('hailSizeMetrics') or h
    if hail_for_day and hail_for_day.get('category') not in (None, 'none') and has_conv_env:
        cat = hail_for_day['category']
        hlvl = 4 if cat == 'very-large' else 3 if cat == 'large' else 2 if cat == 'medium-large' else 1
        if dev and detect_meso(cape, si.get('shear06', 0), si.get('srh3', 0), si.get('scp', 0), code, rain) and hlvl < 4:
            hlvl = max(hlvl, 3)
        risks.append({'id': 'hail', 'level': hlvl, 'category': cat})
    heat_temp = agg.get('tempMaxRef') if agg.get('tempMaxRef') is not None else agg.get('tempMax')
    if heat_temp is not None and heat_temp >= 30:
        hl = 4 if heat_temp >= 38 else 3 if heat_temp >= 35 else 2 if heat_temp >= 32 else 1
        cap = 3 if agg.get('tempRefBand') == 'montagna' else 4
        risks.append({'id': 'heat', 'level': min(hl, cap), 'temp': heat_temp,
                      'threshold': 38 if hl >= 4 else 35 if hl >= 3 else 32 if hl >= 2 else 30,
                      'band': agg.get('tempRefBand'), 'capped': hl > cap, 'uncappedLevel': hl})
    for b in snow_badges_list or []:
        r = {'id': b['id'], 'level': b['level'], 'value': b.get('value'), 'threshold': b.get('threshold')}
        if b['id'] in ('cold', 'extreme_cold'):
            r['temp'] = b.get('value'); r['threshold'] = b.get('threshold'); r['band'] = ''
        risks.append(r)
    # Sviluppo-only: vorticosi/downburst skipped (dev=False); with dev=True they are computed elsewhere (not needed here)
    if not risks:
        prof = get_risk_profile(prob, rain, agg.get('wind') or 0, code, cape, si)
        if prof >= 2:
            if 80 <= code <= 90:
                drv = 'codice WMO ' + str(code) + ' (rovesci previsti, pioggia non quantificata)'
            elif (agg.get('wind') or 0) > 25:
                drv = 'vento medio ' + str(round(agg.get('wind') or 0)) + ' km/h (raffiche sotto soglia)'
            else:
                drv = 'profilo generale sfavorevole senza un singolo fenomeno predominante'
            risks.append({'id': 'generic', 'level': min(prof, 3), 'driverLabel': drv})
    return risks

RISK_IMPORTANCE = ['supercell', 'vorticosi', 'hail', 'thunderstorm', 'downburst', 'rain', 'wind',
                   'freezing_rain', 'ice', 'freeze_thaw', 'snow', 'fog', 'generic', 'extreme_cold', 'cold', 'heat']
R2_COVERED = {'rain', 'wind'}

def zone_risk_components(agg, risks):
    out = []
    r2 = agg.get('r2Level') or 0
    r2_shown = min(4, r2) if r2 > 4 else r2  # dev off cap
    if r2_shown > 0:
        out.append({'id': 'risk', 'level': r2_shown, 'potential': False, 'convEvent': False,
                    'label': agg.get('r2Reason')})
    for r in risks:
        if not r.get('level'):
            continue
        if r.get('info'):
            continue
        if r['id'] in R2_COVERED:
            continue
        if r['id'] == 'vorticosi':
            continue
        out.append({'id': r['id'], 'level': r['level'], 'potential': bool(r.get('potential')),
                    'convEvent': bool(r.get('convEvent')), 'temp': r.get('temp'),
                    'threshold': r.get('threshold'), 'label': r['id']})
    return out

def zone_rank(c):
    if c.get('convEvent'): return 2
    if c.get('potential'): return 0
    return 1

def zone_importance(cid):
    if cid == 'risk': return 99
    try:
        return RISK_IMPORTANCE.index(cid)
    except ValueError:
        return 99

def merge_component_lists(a, b):
    by = {}
    for c in a + b:
        cid = c['id']
        if cid not in by:
            by[cid] = dict(c)
        elif c['level'] > by[cid]['level']:
            by[cid] = dict(c)
        elif c['level'] == by[cid]['level'] and cid in ('cold', 'heat'):
            if c.get('temp') is not None and (by[cid].get('temp') is None or
               (cid == 'cold' and c['temp'] < by[cid]['temp']) or (cid == 'heat' and c['temp'] > by[cid]['temp'])):
                by[cid] = dict(c)
    comps = list(by.values())
    comps.sort(key=lambda c: (-c['level'], -zone_rank(c), zone_importance(c['id'])))
    return comps

def summary_from_components(comps):
    if not comps:
        return {'level': 0, 'driverId': None, 'driverPotential': False, 'driverConvEvent': False,
                'driverLabel': 'Nessun rischio rilevante', 'fill': 0, 'components': []}
    drv = comps[0]
    lvl = drv['level']
    fill = 0 if drv.get('potential') else max(1, min(4, lvl))
    return {'level': lvl, 'driverId': drv['id'], 'driverPotential': bool(drv.get('potential')),
            'driverConvEvent': bool(drv.get('convEvent')), 'fill': fill, 'components': comps}

# ------------------------------------------------------------------ per-point point-level evaluation + zone conv-worst selection
def point_score(pti, m):
    pt = PTS[pti]; h = pt['models'][m]['hourly']
    max_cape = 0; storm = 0; hail_h = 0
    capes = h.get('cape') or []; codes = h.get('weathercode') or []
    for i in range(len(capes)):
        cv = capes[i] or 0
        if cv > max_cape: max_cape = cv
        wc = codes[i] if i < len(codes) else 0
        if wc is not None and wc >= 95: storm += 1
        if wc in (96, 99): hail_h += 1
    return max_cape + storm * 150 + hail_h * 300

print('Computing point scores ...')
SCORES = {(pi, m): point_score(pi, m) for pi in range(len(PTS)) for m in MODELS}

def storm_worst_idx(zi, m):
    cands = zone_pts[zi]
    best = max(cands, key=lambda pi: (SCORES[(pi, m)], -cands.index(pi)))
    return best

def temp_ref_idx(zi):
    cands = zone_pts[zi]
    return min(cands, key=lambda pi: (PTS[pi].get('elevation') if PTS[pi].get('elevation') is not None else 1e9, cands.index(pi)))

# cache agg per (pti, m, day) without temp ref (needs tempRef per zone) -> build with tempRef param
POINT_AGGS = {}
def point_agg(pti, m, day):
    k = (pti, m, day)
    if k not in POINT_AGGS:
        POINT_AGGS[k] = build_agg(pti, m, day, None)
    return POINT_AGGS[k]

# snow badge cache per point/model/day already in SNOW
def snow_badges_for(pti, m, day):
    return SNOW[(str(pti), m, str(day))]['badges']

print('Evaluating point-level risks ...')
# point-level risks for all points/models/days (default dev=False) - used for union/worst analysis
POINT_RISKS = {}
for pti in range(len(PTS)):
    for m in MODELS:
        for d in DAYS:
            agg = point_agg(pti, m, d)
            # For single point, tempRef = itself; rebuild light agg with tempRef fields pointing to itself (same)
            risks = compute_risks_for_agg(agg, snow_badges_for(pti, m, d), dev=False)
            POINT_RISKS[(pti, m, d)] = risks

# Fog dev=True counts per point/model/day (WMO signal at point): use agg.fog signalCode
# (runs only under Sviluppo ON; measure how many point-days would get a fog badge)
FOG_SIGNAL_PD = sum(1 for pti in range(len(PTS)) for m in MODELS for d in DAYS
                    if (point_agg(pti, m, d).get('fog') or {}).get('signalCode') in (45, 48))

# ------------------------------------------------------------------ zone-level computation (per model then dual)
print('Evaluating zone-level risks ...')
zone_results = {}
for zi in range(len(ZONES)):
    wpts = {m: storm_worst_idx(zi, m) for m in MODELS}
    tref = temp_ref_idx(zi)
    per_model = {}
    for m in MODELS:
        per_model[m] = {}
        for d in DAYS:
            agg = build_agg(wpts[m], m, d, tref)
            sb = snow_badges_for(wpts[m], m, d)
            risks = compute_risks_for_agg(agg, sb, dev=False)
            comps = zone_risk_components(agg, risks)
            per_model[m][d] = {'agg': agg, 'risks': risks, 'comps': comps, 'snow_badges': sb,
                               'worst_pti': wpts[m], 'tempRef_pti': tref}
    for d in DAYS:
        # dual merge risks by id max level (computeRisksForDualAgg -> mergeRiskLists)
        merged = {}
        for m in MODELS:
            for r in per_model[m][d]['risks']:
                rid = r['id']; cur = merged.get(rid)
                if cur is None or (r.get('level', 0) > cur.get('level', 0)):
                    merged[rid] = dict(r)
                elif r.get('level', 0) == cur.get('level', 0):
                    # 1.3.1.11 - a pari livello vince la voce ATTIVA (non info)
                    if cur.get('info') and not r.get('info'):
                        merged[rid] = dict(r)
                    elif cur.get('info') or r.get('info'):
                        pass
                    elif rid in ('cold', 'heat') and r.get('temp') is not None and (cur.get('temp') is None or
                           (rid == 'cold' and r['temp'] < cur['temp']) or (rid == 'heat' and r['temp'] > cur['temp'])):
                        merged[rid] = dict(r)
        risks_dual = list(merged.values())
        # components dual merge
        comps_dual = merge_component_lists(per_model['best_match'][d]['comps'], per_model['ecmwf_ifs'][d]['comps'])
        summ = summary_from_components(comps_dual)
        # top badge (icon) by level then importance (supercell lv<=2 importance cap 2)
        def badge_rank(r):
            imp = RISK_IMPORTANCE.index(r['id']) if r['id'] in RISK_IMPORTANCE else 99
            if r['id'] == 'supercell' and (r.get('level') or 0) <= 2:
                imp = max(imp, 2)
            return (-(r.get('level') or 0), imp)
        top_badge = sorted(risks_dual, key=badge_rank)[0] if risks_dual else None
        zone_results[(zi, d)] = {
            'worst_point_best_match': wpts['best_match'], 'worst_point_ecmwf': wpts['ecmwf_ifs'],
            'tempRef_point': tref,
            'risks': risks_dual, 'components': comps_dual, 'summary': summ,
            'badge_top': top_badge,
            'per_model': {m: {'risks': per_model[m][d]['risks'], 'r2': per_model[m][d]['agg']['r2Level'],
                              'r2Reason': per_model[m][d]['agg']['r2Reason'],
                              'snow': per_model[m][d]['snow_badges'],
                              'worst_pti': wpts[m]} for m in MODELS},
        }

# ------------------------------------------------------------------ aggregate stats
def lv_of(risks, rid):
    m = 0
    for r in risks or []:
        if r.get('id') == rid and r.get('level'):
            m = max(m, r['level'])
    return m

def ids_of(risks, min_level=1, include_info=False):
    out = {}
    for r in risks or []:
        if (r.get('level') or 0) < min_level:
            continue
        if r.get('info') and not include_info:
            continue
        if r.get('potential'):
            # potential supercell does not paint (getMetricValue -> 0) but is in list
            pass
        out[r['id']] = max(out.get(r['id'], 0), r['level'])
    return out

# zone-day counts
counts = Counter(); counts_dev_fog = Counter(); fill_dist = Counter(); badge_top_dist = Counter()
mismatch_fill_vs_badge = 0; mismatch_details = []
driver_counts = Counter()
risk_presence = Counter()
for (zi, d), zr in zone_results.items():
    risks = zr['risks']; summ = zr['summary']
    fill = summ['fill']
    fill_dist[fill] += 1
    tb = zr['badge_top']
    if tb:
        badge_top_dist[tb['id']] += 1
    # compare top badge level (excluding potential supercell) vs fill
    active = [r for r in risks if r.get('level') and not r.get('info') and not (r['id'] == 'supercell' and r.get('potential'))]
    top_level = max([r['level'] for r in active], default=0)
    if top_level != fill:
        mismatch_fill_vs_badge += 1
        mismatch_details.append({'zone': ZONES[zi]['name'], 'day': d, 'fill': fill, 'badge_top': top_level,
                                 'badge_top_id': (tb or {}).get('id'), 'driverId': summ['driverId'],
                                 'driverLabel': summ['driverId'], 'risks': [(r['id'], r.get('level'), r.get('info')) for r in risks],
                                 'r2': zr['per_model']['best_match']['r2'], 'r2B': zr['per_model']['ecmwf_ifs']['r2']})
    for r in risks:
        if r.get('info'):
            counts['rain_info'] += 1
            continue
        counts[f"{r['id']}_L{r.get('level')}"] += 1
        if r['id'] == 'supercell' and r.get('potential'):
            counts['supercell_potential_visible' if r.get('level', 0) >= 1 else 'supercell_potential'] += 1
        if r['id'] == 'supercell' and r.get('convEvent'):
            counts['supercell_event'] += 1
    if summ['driverId']:
        driver_counts[summ['driverId']] += 1
    for c in summ['components']:
        risk_presence[c['id']] += 1

# hazard-specific "worst point inside zone" vs conv-worst point used
print('Evaluating hazard-specific worst point vs conv-worst point ...')
HAZARDS = ['snow', 'freezing_rain', 'ice', 'freeze_thaw', 'cold', 'extreme_cold', 'wind', 'rain', 'thunderstorm', 'hail']
point_day_risk = POINT_RISKS
missed = {h: {'zone_days_conv_worst_lt_max': 0, 'examples': []} for h in HAZARDS}
for zi in range(len(ZONES)):
    cands = zone_pts[zi]
    for d in DAYS:
        zr = zone_results[(zi, d)]
        zone_lv = {h: lv_of(zr['risks'], h) for h in HAZARDS}
        # union max across points (dual = max over models&points)
        for h in HAZARDS:
            best_pt = 0; best_info = None
            for pi in cands:
                for m in MODELS:
                    lv = lv_of(point_day_risk[(pi, m, d)], h)
                    if lv > best_pt:
                        best_pt = lv; best_info = (pi, m)
            if best_pt > zone_lv[h]:
                missed[h]['zone_days_conv_worst_lt_max'] += 1
                if len(missed[h]['examples']) < 12:
                    missed[h]['examples'].append({'zone': ZONES[zi]['name'], 'zone_index': zi, 'day': d,
                                                  'zone_level': zone_lv[h], 'best_point_level': best_pt,
                                                  'best_point': best_info[0], 'model': best_info[1],
                                                  'conv_worst_point': zr['worst_point_best_match'],
                                                  'conv_worst_ecmwf': zr['worst_point_ecmwf']})

# ------------------------------------------------------------------ data/fog/visibility measurements
print('Measuring visibility / fog / data availability ...')
fog_stats = {}
for m in MODELS:
    c = Counter()
    for pi in range(len(PTS)):
        pt = PTS[pi]; h = pt['models'][m]['hourly']
        for ix in range(72):
            code = h['weathercode'][ix]
            vis = h['visibility'][ix]
            wmo = code in (45, 48)
            low1k = vis is not None and vis < 1000
            low500 = vis is not None and vis < 500
            low200 = vis is not None and vis < 200
            c['hours'] += 1
            if wmo: c['wmo_45_48'] += 1
            if low1k: c['vis_lt_1000'] += 1
            if low500: c['vis_lt_500'] += 1
            if low200: c['vis_lt_200'] += 1
            if wmo and low1k: c['both_wmo_and_vis_lt_1000'] += 1
            if wmo and not low1k: c['wmo_only'] += 1
            if low1k and not wmo: c['vis_only_lt_1000'] += 1
            # fogScoreC gate (same formula as fogViewForStore) on hours
            s = fog_score_c(h['temperature_2m'][ix] - h['dew_point_2m'][ix],
                            h['windspeed_10m'][ix], h['relativehumidity_2m'][ix])
            ok = s is not None and s >= 75 and h['windspeed_10m'][ix] <= 4 and h['relativehumidity_2m'][ix] >= 95
            if ok: c['fogscore_gate_hours'] += 1
            if ok and low1k: c['gate_and_vis_lt_1000'] += 1
            if ok and not low1k: c['gate_only_code_not_low_vis'] += 1
    # point-day counts
    pd = Counter()
    for pi in range(len(PTS)):
        pt = PTS[pi]; h = pt['models'][m]['hourly']
        for d in DAYS:
            s = d * 24; e = s + 24
            anyw = any(h['weathercode'][i] in (45, 48) for i in range(s, e))
            anyv = any(h['visibility'][i] is not None and h['visibility'][i] < 1000 for i in range(s, e))
            anyv500 = any(h['visibility'][i] is not None and h['visibility'][i] < 500 for i in range(s, e))
            pd['point_days'] += 1
            if anyw: pd['any_wmo_45_48'] += 1
            if anyv: pd['any_vis_lt_1000'] += 1
            if anyv500: pd['any_vis_lt_500'] += 1
            if anyw and anyv: pd['both'] += 1
            if anyw and not anyv: pd['wmo_only'] += 1
            if anyv and not anyw: pd['vis_only'] += 1
    fog_stats[m] = {'hours': dict(c), 'point_days': dict(pd)}

# thunderstorm environment potential etc. raw dataset stats
ds_stats = {}
for m in MODELS:
    c = Counter()
    for pi in range(len(PTS)):
        h = PTS[pi]['models'][m]['hourly']
        for ix in range(72):
            wc = h['weathercode'][ix]; cape = h['cape'][ix] or 0
            sh = h['showers'][ix] or 0
            c['hours'] += 1
            if wc >= 95: c['code_95_99'] += 1
            if wc in (80, 81, 82) and (h['precipitation'][ix] or 0) > 0.1: c['conv_shower_code'] += 1
            if cape >= 150: c['cape_ge_150'] += 1
            if cape >= 250: c['cape_ge_250'] += 1
            if cape >= 500: c['cape_ge_500'] += 1
            if sh > 0.1: c['showers_gt_0_1'] += 1
            if h['windgusts_10m'][ix] > 25: c['gust_gt_25'] += 1
            if h['windgusts_10m'][ix] > 40: c['gust_gt_40'] += 1
            if h['windgusts_10m'][ix] > 60: c['gust_gt_60'] += 1
            if h['windgusts_10m'][ix] > 80: c['gust_gt_80'] += 1
            if (h['precipitation'][ix] or 0) > 1: c['rain_1h_gt_1'] += 1
            if (h['precipitation'][ix] or 0) > 15: c['rain_1h_gt_15'] += 1
            if (h['snowfall_water_equivalent'][ix] or 0) > 0: c['swe_gt_0'] += 1
            if h['freezing_level_height'][ix] <= 1400 if h.get('freezing_level_height') and h['freezing_level_height'][ix] is not None else False: c['fzl_le_1400'] += 1
    # daily totals sums
    for pi in range(len(PTS)):
        daily = PTS[pi]['models'][m]['daily']; h = PTS[pi]['models'][m]['hourly']
        for d in DAYS:
            rain = daily['precipitation_sum'][d] or 0
            if rain > 15: c['day_rain_gt_15'] += 1
            if rain > 45: c['day_rain_gt_45'] += 1
            if rain > 90: c['day_rain_gt_90'] += 1
            g = max([h['windgusts_10m'][d * 24 + k] or 0 for k in range(24)])
            if g > 40: c['day_gust_gt_40'] += 1
            if g > 60: c['day_gust_gt_60'] += 1
            if g > 80: c['day_gust_gt_80'] += 1
    ds_stats[m] = dict(c)

# point-level badge counts per day (default dev off)
point_badge_counts = Counter()
for (pti, m, d), risks in POINT_RISKS.items():
    for r in risks:
        if r.get('info'):
            point_badge_counts['rain_info'] += 1
        else:
            point_badge_counts[f"{r['id']}_L{r.get('level')}"] += 1

# snow badge details (from real module output, all point/model/day)
snow_counts = Counter()
snow_levels = {'snow': Counter(), 'freezing_rain': Counter(), 'ice': Counter(), 'freeze_thaw': Counter(), 'cold': Counter(), 'extreme_cold': Counter()}
snow_maxval = {'snow': 0, 'freezing_rain': 0, 'ice': 0, 'freeze_thaw': 0}
snow_skipped = Counter()
for k, res in SNOW.items():
    pi, m, d = k
    for b in res.get('badges', []):
        snow_counts[b['id']] += 1
        snow_levels[b['id']][b['level']] += 1
        if b['id'] in snow_maxval and b.get('value') is not None:
            snow_maxval[b['id']] = max(snow_maxval[b['id']], b['value'])
    for sk, reason in (res.get('skipped') or {}).items():
        snow_skipped[f'{sk}:{reason}'] += 1
snow_metrics = {}
for key in ['snow', 'freezing_rain', 'ice', 'freeze_thaw', 'cold', 'extreme_cold']:
    worsen = [v for v in SNOW.values() if any(b['id'] == key for b in v.get('badges', []))]
    # sample value range
    vals = [b.get('value') for v in worsen for b in v.get('badges', []) if b['id'] == key and isinstance(b.get('value'), (int, float))]
    snow_metrics[key] = {'point_model_days': len(SNOW), 'triggered': len(worsen),
                         'levels': dict(snow_levels[key]),
                         'min_value': min(vals) if vals else None, 'max_value': max(vals) if vals else None}

# raw hourly snow values: swe6h rolling max distribution, max swe6h per point/day
swe6_stats = {'max_swe6h_any': 0, 'max_swe6h_best': 0, 'max_swe6h_ecmwf': 0, 'point_days_swe6h_ge_1': 0, 'point_days_swe6h_ge_3': 0}
for pi in range(len(PTS)):
    for m in MODELS:
        for d in DAYS:
            arr = PTS[pi]['models'][m]['hourly']['snowfall_water_equivalent'][d * 24:(d + 1) * 24]
            best = 0
            for s0 in range(0, max(1, len(arr) - 5)):
                seg = arr[s0:s0 + 6]
                if len(seg) == 6:
                    best = max(best, sum(seg))
            swe6_stats['max_swe6h_' + ('best' if m == 'best_match' else 'ecmwf')] = max(swe6_stats['max_swe6h_' + ('best' if m == 'best_match' else 'ecmwf')], best)
            swe6_stats['max_swe6h_any'] = max(swe6_stats['max_swe6h_any'], best)
            if best >= 1: swe6_stats['point_days_swe6h_ge_1'] += 1
            if best >= 3: swe6_stats['point_days_swe6h_ge_3'] += 1

# R2 vs rain/wind badge threshold mismatch examples (counts over zone-days)
r2_mismatch = Counter()
for zi in range(len(ZONES)):
    for d in DAYS:
        zr = zone_results[(zi, d)]
        for m in MODELS:
            pm = zr['per_model'][m]
            r2 = pm['r2']
            wl = lv_of(pm['risks'], 'wind'); rl = lv_of(pm['risks'], 'rain')
            r2_mismatch[f'wind_gt_r2'] += 1 if wl > r2 else 0
            r2_mismatch[f'rain_gt_r2'] += 1 if rl > r2 else 0
            r2_mismatch[f'r2_gt_wind'] += 1 if r2 > wl else 0
            r2_mismatch[f'r2_gt_rain'] += 1 if r2 > rl else 0

# ------------------------------------------------------------------ extra targeted measures
extras = Counter()
extra_examples = defaultdict(list)

def add_ex(name, item, limit=6):
    if len(extra_examples[name]) < limit:
        extra_examples[name].append(item)

# (a) mismatch direction breakdown + examples
for det in mismatch_details:
    if det['fill'] > det['badge_top']:
        extras['fill_gt_top_badge'] += 1
        if len(det['risks']) <= 8:
            add_ex('fill_gt_top_badge', det)
    elif det['fill'] < det['badge_top']:
        extras['fill_lt_top_badge'] += 1
        add_ex('fill_lt_top_badge', det)

# thunderstorm / rain / wind badge vs fill (dual)
for (zi, d), zr in zone_results.items():
    fill = zr['summary']['fill']; risks = zr['risks']
    ts = max([r['level'] for r in risks if r.get('id') == 'thunderstorm' and not r.get('info')], default=0)
    if ts > fill:
        extras['thunderstorm_badge_gt_fill_zone_days'] += 1
        add_ex('thunderstorm_badge_gt_fill', {'zone': ZONES[zi]['name'], 'day': d, 'fill': fill, 'ts': ts,
                                              'driver': zr['summary']['driverId']})
    wl = lv_of(risks, 'wind'); rl = lv_of(risks, 'rain')
    if wl > fill:
        extras['wind_badge_gt_fill_zone_days'] += 1
        add_ex('wind_badge_gt_fill', {'zone': ZONES[zi]['name'], 'day': d, 'fill': fill, 'wind': wl,
                                      'gustsA': next((r.get('value') for r in risks if r.get('id') == 'wind'), None)})
    if fill > wl:
        extras['fill_gt_wind_badge_zone_days'] += 1
    if rl > fill:
        extras['rain_badge_gt_fill_zone_days'] += 1
    if fill > rl:
        extras['fill_gt_rain_badge_zone_days'] += 1
    if fill < ts:
        pass
    # storms present in risks but fill 0
    if ts >= 2 and fill == 0:
        extras['thunderstorm_ge2_with_fill0'] += 1

# (b) missed by conv-worst restricted to multi-point zones, distinct zones
multi_missed = {h: 0 for h in HAZARDS}
multi_missed_zd = {h: 0 for h in HAZARDS}
multi_zones_missed = {h: set() for h in HAZARDS}
for zi in range(len(ZONES)):
    cands = zone_pts[zi]
    if len(cands) < 2:
        continue
    for d in DAYS:
        zr = zone_results[(zi, d)]
        for h in HAZARDS:
            zone_lv = lv_of(zr['risks'], h)
            best = 0
            for pi in cands:
                for m in MODELS:
                    best = max(best, lv_of(point_day_risk[(pi, m, d)], h))
            if best > zone_lv:
                multi_missed_zd[h] += 1
                multi_zones_missed[h].add(zi)

# (c) cold at tempRef (lowest point) vs conv-worst point level
cold_tref_gt = 0; cold_tref_gt_zd = 0
for zi in range(len(ZONES)):
    tref = temp_ref_idx(zi)
    for d in DAYS:
        zr = zone_results[(zi, d)]
        zone_cold = max(lv_of(zr['risks'], 'cold'), lv_of(zr['risks'], 'extreme_cold'))
        tref_lv = max(lv_of(point_day_risk[(tref, m, d)], 'cold') for m in MODELS)
        tref_lv = max(tref_lv, max(lv_of(point_day_risk[(tref, m, d)], 'extreme_cold') for m in MODELS))
        if tref_lv > zone_cold:
            cold_tref_gt += 1
            extras['cold_tempref_gt_zone_days'] += 1
            add_ex('cold_tempref_gt_zone', {'zone': ZONES[zi]['name'], 'day': d, 'zone_cold': zone_cold,
                                            'tempref': tref, 'tempref_cold': tref_lv,
                                            'conv_worst': zr['worst_point_best_match'],
                                            'tempref_elev': PTS[tref].get('elevation'),
                                            'conv_worst_elev': PTS[zr['worst_point_best_match']].get('elevation')})

# (d) ice false positive: moisture from rain elsewhere in the day, no same-hour freezing
ice_fp = 0; ice_total = 0; ice_examples = []
for key, res in SNOW.items():
    pi, m, d = key
    if not any(b['id'] == 'ice' for b in res.get('badges', [])):
        continue
    ice_total += 1
    h = PTS[int(pi)]['models'][m]['hourly']
    s = int(d) * 24; e = s + 24
    same_hour = False
    for i in range(s, e):
        t = h['temperature_2m'][i]; td = h['dew_point_2m'][i]; p = h['precipitation'][i]
        if t is not None and t <= 0 and ((p is not None and p > 0) or (td is not None and (t - td) <= 1.0)):
            same_hour = True; break
    if not same_hour:
        ice_fp += 1
        if len(ice_examples) < 8:
            ice_examples.append({'point': int(pi), 'sigla': PTS[int(pi)]['sigla'], 'model': m, 'day': int(d),
                                 'tMin': min([x for x in h['temperature_2m'][s:e] if x is not None]),
                                 'precip_day': sum([x for x in h['precipitation'][s:e] if x is not None])})
extras['ice_badges_point_model_days'] = ice_total
extras['ice_no_same_hour_freezing_moisture'] = ice_fp

# (e) freeze_thaw estimates distribution / L4 examples
ft_l4 = 0; ft_vals = []
for key, res in SNOW.items():
    pi, m, d = key
    for b in res.get('badges', []):
        if b['id'] == 'freeze_thaw':
            ft_vals.append(b.get('value') or 0)
            if b['level'] == 4:
                ft_l4 += 1
                if len(extra_examples['freeze_thaw_L4']) < 8:
                    h = PTS[int(pi)]['models'][m]
                    s = int(d) * 24; e = s + 24
                    arr = h['hourly']['temperature_2m'][s:e]
                    add_ex('freeze_thaw_L4', {'point': int(pi), 'sigla': PTS[int(pi)]['sigla'], 'model': m, 'day': int(d),
                                              'refreezeHours': round(b.get('value') or 0, 1),
                                              'hourlyTmin': min(arr), 'hourlyTmax': max(arr),
                                              'dailyTmax': h['daily']['temperature_2m_max'][int(d)],
                                              'dailyTmin': h['daily']['temperature_2m_min'][int(d)]})
extras['freeze_thaw_L4_point_model_days'] = ft_l4
extras['freeze_thaw_refreeze_hours_max'] = round(max(ft_vals), 2) if ft_vals else 0

# (f) snow L1 below 1 cm etc
snow_l1_below1 = 0; snow_lt1_trigger = 0
for key, res in SNOW.items():
    for b in res.get('badges', []):
        if b['id'] == 'snow':
            v = b.get('value')
            if b['level'] == 1 and (v is None or v < 1): snow_l1_below1 += 1
            if v is not None and 0 < v < 1: snow_lt1_trigger += 1
extras['snow_L1_below_1cm'] = snow_l1_below1
extras['snow_badge_with_swe6h_0_1'] = snow_lt1_trigger

# (g) day-wide snow/ice/cold badges active while the conv-worst point at 12:00 has T>0 and no precip
midday_badge = 0; midday_anyclean = 0
for (zi, d), zr in zone_results.items():
    ids = {r['id'] for r in zr['risks'] if r['id'] in ('snow', 'ice', 'freeze_thaw', 'cold', 'extreme_cold', 'freezing_rain') and not r.get('info')}
    if not ids:
        continue
    midday_anyclean += 1
    w = zr['worst_point_best_match']; h = PTS[w]['models']['best_match']['hourly']
    ix = d * 24 + 12
    if (h['temperature_2m'][ix] or 0) > 0 and (h['precipitation'][ix] or 0) == 0:
        midday_badge += 1
        if len(extra_examples['midday_winter_badge']) < 8:
            add_ex('midday_winter_badge', {'zone': ZONES[zi]['name'], 'day': d, 'badges': sorted(ids),
                                           'T12': h['temperature_2m'][ix], 'P12': h['precipitation'][ix],
                                           'Tmin_day': min(h['temperature_2m'][d * 24:(d + 1) * 24]),
                                           'Tmax_day': max(h['temperature_2m'][d * 24:(d + 1) * 24])})
extras['zone_days_with_winter_badge'] = midday_anyclean
extras['zone_days_winter_badge_but_h12_Tgt0_dry'] = midday_badge

# (h) fog with Sviluppo ON would add L1 badge at conv-worst point; count zone-days and those with fill 0 now
fog_zone_dev = 0; fog_zone_dev_fill0 = 0
for (zi, d), zr in zone_results.items():
    w = zr['worst_point_best_match']; wb = zr['worst_point_ecmwf']
    sig = any((point_agg(w, m, d).get('fog') or {}).get('signalCode') in (45, 48) for m in MODELS)
    if sig:
        fog_zone_dev += 1
        if zr['summary']['fill'] == 0: fog_zone_dev_fill0 += 1
extras['zone_days_fog_signal_at_convworst_dev'] = fog_zone_dev
extras['zone_days_fog_signal_dev_and_fill0'] = fog_zone_dev_fill0

# 1.3.1.11 - nebbia DOPO: badge nebbia da visibility (default, non piu' dev)
fog_after_levels = Counter(); fog_after_sources = Counter(); fog_after_zone_days = 0
fog_after_zd_fill0 = 0; fog_after_examples = []
for (zi, d), zr in zone_results.items():
    fog_risks = [r for r in zr['risks'] if r.get('id') == 'fog' and r.get('level')]
    if not fog_risks:
        continue
    fog_after_zone_days += 1
    best = max(fog_risks, key=lambda r: (r.get('level') or 0))
    fog_after_levels[best['level']] += 1
    fog_after_sources[best.get('source') or 'none'] += 1
    if zr['summary']['fill'] == 0:
        fog_after_zd_fill0 += 1
    if len(fog_after_examples) < 12:
        fog_after_examples.append({'zone': ZONES[zi]['name'], 'day': d, 'level': best['level'],
                                   'visibility': best.get('visibility'), 'source': best.get('source'),
                                   'hour': best.get('hour'), 'fill': zr['summary']['fill'],
                                   'driver': zr['summary']['driverId'],
                                   'risks': [(r['id'], r.get('level')) for r in zr['risks']]})
extras['fog_zone_days_after'] = fog_after_zone_days
extras['fog_zone_days_after_fill0'] = fog_after_zd_fill0
extras['fog_zone_days_after_levels'] = dict(fog_after_levels)
extras['fog_zone_days_after_sources'] = dict(fog_after_sources)
extra_examples['fog_after'] = fog_after_examples

# di cui: zone-giorno con nebbia da visibility ma SENZA alcun codice WMO 45/48
# nei punti peggiori dei due modelli (copertura NUOVA persa prima).
fog_after_no_wmo = 0
for (zi, d), zr in zone_results.items():
    if not any(r.get('id') == 'fog' and r.get('level') for r in zr['risks']):
        continue
    sig = False
    for m, wp in (('best_match', zr['worst_point_best_match']), ('ecmwf_ifs', zr['worst_point_ecmwf'])):
        hh = PTS[wp]['models'][m]['hourly']
        wc = hh.get('weathercode') or []
        if any(wc[d * 24 + k] in (45, 48) for k in range(24)):
            sig = True
    if not sig:
        fog_after_no_wmo += 1
extras['fog_zone_days_after_no_wmo_signal'] = fog_after_no_wmo

# (i) thunderstorm examples
for (zi, d), zr in zone_results.items():
    ts = [r for r in zr['risks'] if r.get('id') == 'thunderstorm']
    if ts and len(extra_examples['thunderstorm_zone_days']) < 12:
        add_ex('thunderstorm_zone_days', {'zone': ZONES[zi]['name'], 'day': d, 'levels': [r.get('level') for r in ts],
                                          'poss': [bool(r.get('poss')) for r in ts],
                                          'fill': zr['summary']['fill'], 'driver': zr['summary']['driverId'],
                                          'r2A': zr['per_model']['best_match']['r2'], 'r2B': zr['per_model']['ecmwf_ifs']['r2']})

# (j) traffic: distinct zones with multi point
extras['zones_with_1_point'] = sum(1 for a in zone_pts if len(a) == 1)
extras['zones_with_ge2_points'] = sum(1 for a in zone_pts if len(a) >= 2)

# (k) rain scale example zone-days where R2 component level differs from rain badge
rain_diff_ex = []
for (zi, d), zr in zone_results.items():
    rl = lv_of(zr['risks'], 'rain'); fill = zr['summary']['fill']
    r2a = zr['per_model']['best_match']['r2']; r2b = zr['per_model']['ecmwf_ifs']['r2']
    if rl and max(r2a, r2b) != rl and len(rain_diff_ex) < 10:
        rain_diff_ex.append({'zone': ZONES[zi]['name'], 'day': d, 'rain_badge': rl, 'r2A': r2a, 'r2B': r2b,
                             'fill': fill, 'driver': zr['summary']['driverId']})
extras['samples_rain_scale_diff'] = len(rain_diff_ex)

# zone-day risks by day
by_day = defaultdict(Counter)
for (zi, d), zr in zone_results.items():
    for r in zr['risks']:
        if r.get('info'):
            by_day[d]['rain_info'] += 1; continue
        by_day[d][f"{r['id']}_L{r.get('level')}"] += 1

# zone-day counts with snow/ice badges etc (from zone results, dual)
zone_summary = {
    'html': 'work_13111/build/mri-light-1.3.1.11.html',
    'dataset': 'work_1319/build/data/latest/meteorisk-points.json (306 points, 3 days, 2 models)',
    'snow_ice_module_version': SNOW_VERSION,
    'geometry': geo_stats,
    'zone_days_total': len(ZONES) * len(DAYS),
    'zone_day_risks_counts_badge_list': dict(counts),
    'zone_day_fill_distribution': dict(fill_dist),
    'zone_day_badge_top_distribution': dict(badge_top_dist),
    'zone_day_fill_vs_top_badge_level_mismatch': mismatch_fill_vs_badge,
    'zone_day_driver_counts': dict(driver_counts),
    'zone_day_component_presence': dict(risk_presence),
    'missed_by_conv_worst_point': {h: {'count': v['zone_days_conv_worst_lt_max'], 'examples': v['examples']} for h, v in missed.items()},
    'fog_visibility': fog_stats,
    'dataset_hourly_stats': ds_stats,
    'point_day_badge_counts': dict(point_badge_counts),
    'snow_badge_metrics': snow_metrics,
    'snow_skipped_reasons': dict(snow_skipped),
    'swe6h_stats': swe6_stats,
    'fog_signal_point_days_dev': FOG_SIGNAL_PD,
    'r2_vs_badge_mismatch': dict(r2_mismatch),
    'extras': dict(extras),
    'extra_examples': {k: v for k, v in extra_examples.items()},
    'multi_point_zones_missed_zd': multi_missed_zd,
    'multi_point_zones_missed_distinct': {h: len(v) for h, v in multi_zones_missed.items()},
    'ice_false_positive_examples': ice_examples,
    'rain_scale_diff_examples': rain_diff_ex,
    'by_day_zone_risks': {str(d): dict(c) for d, c in by_day.items()},
}
json.dump(zone_summary, open(os.path.join(OUT, 'audit_summary.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
slim = {}
for (zi, d), zr in zone_results.items():
    slim[f'{zi}|{d}'] = {
        'zone': ZONES[zi]['name'], 'day': d, 'fill': zr['summary']['fill'],
        'driver': zr['summary']['driverId'], 'driverPotential': zr['summary']['driverPotential'],
        'risks': [{k: r.get(k) for k in ('id', 'level', 'info', 'potential', 'convEvent', 'poss', 'temp', 'value')} for r in zr['risks']],
        'components': [{'id': c['id'], 'level': c['level'], 'potential': c.get('potential'), 'convEvent': c.get('convEvent')} for c in zr['summary']['components']],
        'r2': {m: {'level': zr['per_model'][m]['r2'], 'reason': zr['per_model'][m]['r2Reason'],
                   'worst_point': zr['per_model'][m]['worst_pti']} for m in MODELS},
        'tempRef': zr['tempRef_point'],
    }
json.dump(slim, open(os.path.join(OUT, 'zone_results_slim.json'), 'w', encoding='utf-8'), ensure_ascii=False)
json.dump(mismatch_details[:60], open(os.path.join(OUT, 'mismatch_examples.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in zone_summary.items() if k not in ('missed_by_conv_worst_point', 'fog_visibility', 'dataset_hourly_stats', 'extra_examples')}, ensure_ascii=False, indent=1))
print('\n--- missed by conv worst ---')
print(json.dumps({h: v['zone_days_conv_worst_lt_max'] for h, v in missed.items()}, ensure_ascii=False))
print('\n--- fog_visibility ---')
print(json.dumps(fog_stats, ensure_ascii=False, indent=1))
print('\n--- dataset_hourly_stats ---')
print(json.dumps(ds_stats, ensure_ascii=False, indent=1))

