#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Misura di V_cold su VOLUMI REALI (3 casi: convettivo, stratiforme, senza eco)
e trend su due slot consecutivi.

Cosa fa, senza inventare nulla:
  1) scarica i 10 CAPPI DPC allo STESSO productDate (source_dpc, nessun
     fallback di slot: un volume e' un volume);
  2) trova gli oggetti 3D con Z >= 40 dBZ dentro lo strato [H0, H-20];
  3) prende il centroide dell'oggetto piu' grande e chiede a Open-Meteo
     (`past_days`) la freezing_level_height e il profilo T/geopotenziale per
     QUELLA ora e QUEL punto. H0 e H-20 non sono mai assunti;
  4) calcola V_cold (40/45 dBZ) e VIL_cold con le funzioni di produzione
     (`radar_engine.v_cold`), poi misura il trend fra due slot reali.

Uso:
    python scripts/validation/measure_v_cold.py --out report.json
La cache dei GeoTIFF sta in %TEMP%\\opencode\\vcold_measure (riusabile).
"""

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_HERE)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from radar_engine import source_dpc                 # noqa: E402
from radar_engine import severe_stack as ss         # noqa: E402
from radar_engine import v_cold                     # noqa: E402
from radar_engine.phase2 import environment as env_mod  # noqa: E402

CAPPI_LEVELS = [float(h) for h in range(1, 11)]
PRODUCTS = {h: "CAPPI_{}".format(int(h)) for h in CAPPI_LEVELS}
DEFAULT_CACHE = os.path.join(os.environ.get("TEMP", "."), "opencode",
                             "vcold_measure")

# Tre volumi reali scelti DOPO una sonda su CAPPI_2/CAPPI_6 (non a caso):
#   convettivo 2026-11-25T12:00Z: max 50.5 dBZ a 2 km, 8.36% di pixel con eco
#   stratiforme 2026-11-27T12:00Z: max 44.0 dBZ a 2 km, 0.99% di eco, 0 >=40 a 6 km
#   senza eco 2026-11-29T12:00Z: max 13.0 dBZ a 2 km, 0.005% di eco
CASES = [
    {"name": "convective", "slot": "2026-11-25T12:00:00Z"},
    {"name": "stratiform", "slot": "2026-11-27T12:00:00Z"},
    {"name": "no_echo", "slot": "2026-11-29T12:00:00Z"},
]
TREND_SLOT = {"name": "convective", "slot": "2026-11-25T12:05:00Z"}


def slot_ms(iso):
    return int(dt.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=dt.timezone.utc).timestamp() * 1000)


def _iso(ms):
    return dt.datetime.fromtimestamp(ms / 1000.0, tz=dt.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def download_set(iso, cache_dir, force=False):
    """Scarica i 10 CAPPI allo stesso productDate. Ritorna path, bytes, meta."""
    os.makedirs(cache_dir, exist_ok=True)
    ms = slot_ms(iso)
    paths = {}
    total = 0
    for h in CAPPI_LEVELS:
        product = PRODUCTS[h]
        path = os.path.join(cache_dir, "{}_{}.tif".format(
            iso.replace(":", ""), product))
        if force or not os.path.exists(path) or os.path.getsize(path) < 1024:
            raw = source_dpc.download_product_payload(product, ms)
            with open(path, "wb") as fh:
                fh.write(raw)
        total += os.path.getsize(path)
        paths[h] = path
    return paths, total


def read_volume(paths):
    """{quota_km: ndarray float32} + transform/crs del primo CAPPI."""
    import rasterio
    levels = {}
    transform = crs = None
    shape = None
    for h in CAPPI_LEVELS:
        with rasterio.open(paths[h]) as ds:
            arr = ds.read(1).astype("float32")
            if transform is None:
                transform, crs = ds.transform, ds.crs
            if shape is None:
                shape = arr.shape
            if arr.shape != shape:
                raise RuntimeError("shape mismatch at {} km".format(h))
        levels[h] = arr
    return levels, transform, crs


def _in_coverage(arr):
    a = np.asarray(arr, dtype="float64")
    finite = np.isfinite(a)
    out = finite & (np.abs(a + 9999.0) <= 1e-6)
    no_echo = finite & (np.abs(a + 9998.0) <= 1e-6)
    return finite & (~out), (finite & (~out) & (~no_echo))


def layer_heights(h0_km, h20_km):
    return [h for h in CAPPI_LEVELS if h0_km - 1e-9 <= h <= h20_km + 1e-9]


def component_stats(levels, h0_km, h20_km, threshold=40.0):
    """Oggetti 3D con Z >= soglia nello strato; 1 voxel = 1 km3."""
    from scipy import ndimage
    hs = layer_heights(h0_km, h20_km)
    if not hs:
        return {"objects": 0, "total_voxels": 0, "max_object_km3": None,
                "mean_object_km3": None, "median_object_km3": None,
                "columns": 0, "centroid_rowcol": None}
    masks = []
    for h in hs:
        _cov, echo = _in_coverage(levels[h])
        masks.append(echo & (levels[h] >= float(threshold)))
    vol = np.stack(masks, axis=0)
    lab, n = ndimage.label(vol, structure=np.ones((3, 3, 3), dtype=int))
    if n == 0:
        return {"objects": 0, "total_voxels": 0, "max_object_km3": None,
                "mean_object_km3": None, "median_object_km3": None,
                "columns": 0, "centroid_rowcol": None}
    sizes = np.bincount(lab.ravel())[1:]
    biggest = int(np.argmax(sizes)) + 1
    coords = np.argwhere(lab == biggest)
    row = int(round(float(coords[:, 1].mean())))
    col = int(round(float(coords[:, 2].mean())))
    return {
        "objects": int(n),
        "total_voxels": int(sizes.sum()),
        "max_object_km3": int(sizes.max()),
        "mean_object_km3": round(float(sizes.mean()), 3),
        "median_object_km3": round(float(np.median(sizes)), 3),
        "columns": int((vol.any(axis=0)).sum()),
        "centroid_rowcol": [row, col],
    }


def mesh_consistency(levels, h0_km, h20_km, threshold=40.0):
    """Per ogni oggetto 3D >=40 dBZ: V_cold e MESH sulla STESSA impronta 2D.

    Serve alla verifica fisica "dove c'e' grandine (MESH alto), V_cold deve
    essere alto". L'impronta e' l'unione delle colonne dell'oggetto: e' la
    stessa semantica del prodotto (footprint della cella), non un match
    geometrico fra blob.
    """
    from scipy import ndimage
    hs = layer_heights(h0_km, h20_km)
    if not hs:
        return {"objects": 0, "pairs": [], "spearman": None,
                "null_reason": "no_levels_in_mixed_layer"}
    masks = []
    for h in hs:
        _cov, echo = _in_coverage(levels[h])
        masks.append(echo & (levels[h] >= float(threshold)))
    vol = np.stack(masks, axis=0)
    lab, n = ndimage.label(vol, structure=np.ones((3, 3, 3), dtype=int))
    pairs = []
    for obj in range(1, n + 1):
        obj2d = (lab == obj).any(axis=0)
        rows, cols = np.where(obj2d)
        if rows.size == 0:
            continue
        r0, r1 = max(0, rows.min() - 2), min(obj2d.shape[0], rows.max() + 3)
        c0, c1 = max(0, cols.min() - 2), min(obj2d.shape[1], cols.max() + 3)
        # MESH richiede >=4 CAPPI: si passano TUTTI i 10 livelli (V_cold usa
        # comunque solo quelli dentro lo strato termico).
        crop_levels = [(h, levels[h][r0:r1, c0:c1]) for h in CAPPI_LEVELS]
        crop_mask = obj2d[r0:r1, c0:c1]
        hail = ss.hail_layer(crop_levels, h0_m=h0_km * 1000.0,
                             h20_m=h20_km * 1000.0, mask=crop_mask)
        mesh = (hail.get("mesh_mm") or {}).get("value")
        vcold = ((hail.get("v_cold") or {}).get("v_cold_40_km3") or {}).get(
            "value")
        pairs.append({"object": obj,
                      "voxels_40": int((lab == obj).sum()),
                      "footprint_pixels": int(obj2d.sum()),
                      "v_cold_40_km3": vcold, "mesh_mm": mesh})
    vals = [(p["v_cold_40_km3"], p["mesh_mm"]) for p in pairs
            if p["v_cold_40_km3"] is not None and p["mesh_mm"] is not None]
    spearman = None
    if len(vals) >= 3:
        try:
            from scipy.stats import spearmanr
            spearman = float(spearmanr([v[0] for v in vals],
                                       [v[1] for v in vals]).statistic)
        except Exception:
            spearman = None
    return {"objects": len(pairs), "pairs": pairs, "spearman": spearman,
            "pairs_both_present": len(vals)}


def _http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "meteorisk-vcold"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def open_meteo_quotes(lon, lat, iso):
    """H0 e H-20 da Open-Meteo forecast (`past_days`) per punto e ora esatti."""
    hourly = ",".join([
        "freezing_level_height",
        "temperature_450hPa", "temperature_500hPa",
        "temperature_600hPa", "temperature_700hPa",
        "geopotential_height_450hPa", "geopotential_height_500hPa",
        "geopotential_height_600hPa", "geopotential_height_700hPa",
    ])
    url = ("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
        "latitude": round(float(lat), 4),
        "longitude": round(float(lon), 4),
        "hourly": hourly,
        "past_days": 8,
        "forecast_days": 1,
        "timezone": "UTC",
    }))
    data = _http_json(url)
    times = ((data.get("hourly") or {}).get("time") or [])
    target = iso[:13] + ":00"
    try:
        idx = times.index(target)
    except ValueError:
        return {"error": "hour_not_in_open_meteo_response",
                "target": target, "first": times[:2], "last": times[-2:]}
    hourly_data = data["hourly"]

    def at(name):
        values = hourly_data.get(name) or []
        return values[idx] if idx < len(values) else None

    h0 = at("freezing_level_height")
    nodes = []
    for pl in (450, 500, 600, 700):
        t = at("temperature_{}hPa".format(pl))
        z = at("geopotential_height_{}hPa".format(pl))
        if t is not None and z is not None:
            nodes.append((float(z), float(t)))
    nodes.sort()
    h20 = env_mod.h20_height_from_t_profile(nodes)
    return {
        "h0_m": (None if h0 is None else float(h0)),
        "h20_m": h20,
        "h0_source": "Open-Meteo forecast past_days: freezing_level_height",
        "h20_source": ("Open-Meteo forecast past_days: interpolazione -20 C "
                       "sul profilo T(H) 450/500/600/700 hPa"),
        "profile_nodes": [{"height_m": h, "temp_c": t} for h, t in nodes],
        "time": target,
        "requested_latlon": [float(lat), float(lon)],
    }


def _transform_lonlat(transform, crs, row, col):
    from pyproj import Transformer
    x, y = transform * (col + 0.5, row + 0.5)
    tr = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    lon, lat = tr.transform(x, y)
    return float(lon), float(lat)


def measure_case(case, cache_dir):
    iso = case["slot"]
    ms = slot_ms(iso)
    paths, nbytes = download_set(iso, cache_dir)
    levels, transform, crs = read_volume(paths)

    # Prima stima con quote di riferimento SOLO per localizzare l'oggetto;
    # le quote vere vengono chieste a Open-Meteo sul centroide.
    ref_h0, ref_h20 = 2.5, 6.0
    comp = component_stats(levels, ref_h0, ref_h20, threshold=40.0)
    if comp["centroid_rowcol"] is not None:
        row, col = comp["centroid_rowcol"]
        lon, lat = _transform_lonlat(transform, crs, row, col)
        site_source = "centroide dell'oggetto 3D >=40 dBZ piu' grande"
    else:
        # Nessun oggetto 3D nello strato di riferimento: il punto si sceglie
        # sul massimo dBZ MISURATO a 2-4 km (non su un punto fisso arbitrario).
        best = None
        for h in (2.0, 3.0, 4.0):
            _cov, echo = _in_coverage(levels[h])
            if not bool(echo.any()):
                continue
            masked = np.where(echo, levels[h], -np.inf)
            idx = int(np.argmax(masked))
            row, col = np.unravel_index(idx, masked.shape)
            val = float(masked[row, col])
            if best is None or val > best[0]:
                best = (val, int(row), int(col), h)
        if best is not None:
            _val, row, col, h = best
            lon, lat = _transform_lonlat(transform, crs, row, col)
            site_source = ("massimo dBZ a {:.0f} km ({:.1f} dBZ); nessun "
                           "oggetto 3D >=40 dBZ nello strato di riferimento"
                           .format(h, _val))
        else:
            lon, lat = 12.5, 42.5
            site_source = ("punto fisso 12.5E 42.5N: nessun eco a 2-4 km "
                           "nel volume")

    quotes = open_meteo_quotes(lon, lat, iso)
    h0_m = quotes.get("h0_m")
    h20_m = quotes.get("h20_m")
    out = {
        "name": case["name"],
        "slot": iso,
        "slot_ms": ms,
        "bytes": int(nbytes),
        "site": [round(lon, 5), round(lat, 5)],
        "site_source": site_source,
        "quotes": quotes,
        "h0_km": (None if h0_m is None else round(h0_m / 1000.0, 3)),
        "h_minus20_km": (None if h20_m is None else round(h20_m / 1000.0, 3)),
    }
    if h0_m is None or h20_m is None:
        out["v_cold"] = None
        out["null_reason"] = "thermal_levels_missing"
        return out

    vc = v_cold.compute_v_cold(
        levels, h0_km=h0_m / 1000.0, h20_km=h20_m / 1000.0,
        h0_source=quotes["h0_source"], h20_source=quotes["h20_source"])
    out["v_cold"] = vc
    out["levels_in_layer"] = vc.get("levels_in_layer")
    out["v_cold_40_km3"] = vc["v_cold_40_km3"]["value"]
    out["v_cold_45_km3"] = vc["v_cold_45_km3"]["value"]
    out["vil_cold_kg_m2"] = vc["vil_cold_kg_m2"]["value"]
    out["null_reason"] = vc.get("null_reason")
    comp40 = component_stats(levels, h0_m / 1000.0, h20_m / 1000.0, 40.0)
    comp45 = component_stats(levels, h0_m / 1000.0, h20_m / 1000.0, 45.0)
    out["objects_40"] = comp40
    out["objects_45"] = comp45
    out["mesh_vs_vcold"] = mesh_consistency(
        levels, h0_m / 1000.0, h20_m / 1000.0)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--cache", default=DEFAULT_CACHE)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    report = {"schema": "meteorisk.v_cold_measurement/1",
              "generated_at": dt.datetime.now(dt.timezone.utc).strftime(
                  "%Y-%m-%dT%H:%M:%SZ"),
              "cases": []}
    cache = os.path.abspath(args.cache)
    for case in CASES:
        print("== {} {}".format(case["name"], case["slot"]), flush=True)
        res = measure_case(case, cache)
        report["cases"].append(res)
        print(json.dumps({k: res.get(k) for k in (
            "name", "slot", "site", "h0_km", "h_minus20_km",
            "levels_in_layer", "v_cold_40_km3", "v_cold_45_km3",
            "vil_cold_kg_m2", "null_reason")}, ensure_ascii=False, indent=2))

    # --- trend su due slot reali (stesso volume convettivo a +5 min) --------
    base = report["cases"][0]
    if base.get("h0_km") is not None and base.get("v_cold_40_km3") is not None:
        print("== trend {}".format(TREND_SLOT["slot"]), flush=True)
        paths2, nbytes2 = download_set(TREND_SLOT["slot"], cache,
                                       force=args.force)
        levels2, _tr, _crs = read_volume(paths2)
        vc2 = v_cold.compute_v_cold(
            levels2, h0_km=base["h0_km"], h20_km=base["h_minus20_km"],
            h0_source=base["quotes"]["h0_source"],
            h20_source=base["quotes"]["h20_source"])
        trend = v_cold.trend_field(
            vc2["v_cold_40_km3"]["value"], base["v_cold_40_km3"], 5.0,
            from_slot=base["slot"], to_slot=TREND_SLOT["slot"])
        report["trend"] = {
            "from_slot": base["slot"], "to_slot": TREND_SLOT["slot"],
            "window_min": 5.0,
            "v_cold_40_from_km3": base["v_cold_40_km3"],
            "v_cold_40_to_km3": vc2["v_cold_40_km3"]["value"],
            "v_cold_40_trend_km3_min": trend.get("value"),
            "null_reason": trend.get("null_reason"),
            "bytes": int(nbytes2),
        }
        print(json.dumps(report["trend"], ensure_ascii=False, indent=2))

    if args.out:
        with open(os.path.abspath(args.out), "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print("written", os.path.abspath(args.out))


if __name__ == "__main__":
    main()
