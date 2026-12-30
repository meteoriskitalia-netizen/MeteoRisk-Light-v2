#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — snow_estimate.py (dicembre 2026, 1.3.1.16)

NEVE STIMATA RADAR + TEMPERATURA — **STIMA, NON OSSERVAZIONE**.

Perche' esiste
--------------
Il radar DPC non ha un prodotto di fase: `SRI` e' intensita' di pioggia al
suolo (mm/h, Z-R di pioggia) e `VMI` e' riflettivita' massima verticale.
L'unica osservazione diretta di "sta nevicando" sono i METAR/SPECI (layer
separato, `snow_metar.json`). Questo modulo produce una **stima** spaziale
continua: dove il radar vede precipitazione (`SRI > 0,1 mm/h`) e la
temperatura di bulbo umido (`Tw`, formula di Stull 2011) e' bassa.

Regola (dichiarata, non calibrata sull'Italia)
----------------------------------------------
  Tw = Stull 2011 da T e RH (%):
     Tw = T*atan(0.151977*sqrt(RH+8.313659)) + atan(T+RH)
          - atan(RH-1.676331) + 0.00391838*RH^(3/2)*atan(0.023101*RH)
          - 4.686035
  SRI > 0,1 mm/h  e  Tw <= 0,5 C  -> NEVE (stima)
  SRI > 0,1 mm/h  e  0,5 < Tw <= 1,5 C -> MISTA (stima)
  Tw > 1,5 C -> nessun pixel (pioggia)
Soglie da letteratura (NWS WR TA1901 snow level Tw 0,5 C; Casellas et al.
2021; You et al. 2021), non calibrate sull'Italia. Il layer non e' una
osservazione: limiti dichiarati nel JSON e in legenda (nebbia/cuscinetti,
rappresentativita' della T in quota, SRI e' mm/h di pioggia).

Sorgenti
--------
* Precipitazione: DPC `SRI` (5 min, griglia 1200x1400 a 1 km Transverse
  Mercator). Ultimo prodotto pubblicato (`findLastProductByType`).
* Temperatura: DPC `TEMP` (orario, 576x631 ~2 km EPSG:4326, campo di
  temperatura coerente con T2m; semantica NON documentata dal gestore:
  `0` = riempimento/mare e `-99999` = nodata trattati come mancanti, come
  nell'audit del 17/12/2026).
* Umidita': `relativehumidity_2m` oraria dai 306 punti Open-Meteo
  `best_match` di `data/latest/meteorisk-points.json` (IDW k=4, cutoff
  100 km, ~30 km di risoluzione dichiarata). Se manca, si deriva da
  `dew_point_2m` + `temperature_2m` con Magnus (17.625/243.04).
Se TEMP non e' disponibile si usa `temperature_2m` Open-Meteo (stessa IDW)
e il campo `temperature_source` lo dichiara; se manca anche quella il
prodotto e' `available: false` con motivo (nessun pixel inventato).

Uscita
------
`data/radar/snow_est.json` (schema `meteorisk.snow_estimate/1`) +
`data/radar/snow_est.webp` (RGBA lossless, griglia EPSG:3857 1500 m identica
a quella del nowcast: bounds/width/height nel JSON). Stile nel WebP:
  neve  = tratteggio diagonale `/` ciano/ghiaccio
  mista = tratteggio diagonale `\\` ambra
Fuori maschera alpha = 0. Pixel senza T/RH validi con precipitazione: NON
marcati, contati in `counts.precip_missing_aux_pixels`.

Il modulo non fallisce mai il run radar: un errore di fetch/IO scrive il JSON
`available: false` con `null_reason` ed esce 0 (stessa politica di
`nowcast_archive.py` / `accumulation.py`).
"""

import argparse
import datetime as _dt
import json
import math
import os
import sys
import tempfile

import numpy as np

if __package__ in (None, ""):  # eseguito come script
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from radar_engine import source_dpc, nowcast_field
else:
    from . import source_dpc, nowcast_field
try:
    from quality import status_contract as _status_contract
except Exception:  # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from quality import status_contract as _status_contract

SCHEMA = "meteorisk.snow_estimate/1"
OUT_JSON = "snow_est.json"
OUT_IMAGE = "snow_est.webp"

SRI_MIN_MMH = 0.1
SNOW_TW_MAX_C = 0.5
MIXED_TW_MAX_C = 1.5
RH_CUTOFF_KM = 100.0
OUTPUT_RES_M = 1500.0

LABEL = "STIMA \u2014 non osservazione"
FORMULA_TEXT = (
    "Tw = Stull 2011 da T (TEMP DPC ~2 km) e RH (Open-Meteo best_match); "
    "SRI DPC > 0,1 mm/h; neve Tw <= 0,5 C, mista 0,5 < Tw <= 1,5 C"
)
LIMITS = [
    "STIMA radar + temperatura, NON osservazione diretta (i fiocchi non si osservano).",
    "TEMP DPC: semantica del prodotto non documentata; 'temperatura ~2 m' e' "
    "inferita dalla coerenza numerica con Open-Meteo (audit 17/12/2026); "
    "0 = riempimento/mare e -99999 = nodata trattati come mancanti.",
    "RH da Open-Meteo best_match (306 punti, IDW k=4 cutoff 100 km, ~30 km): "
    "risoluzione grossolana, in montagna l'umidita' reale puo' differire.",
    "SRI e' mm/h di pioggia (Z-R Marshall-Palmer): non e' intensita' di neve.",
    "Nebbia/cuscinetti freddi e inversioni in pianura: Tw bassa in valle/pianura "
    "puo' non corrispondere a neve al suolo; in quota la T di griglia puo' "
    "sbagliare di qualche grado.",
    "Soglie Tw 0,5/1,5 C da letteratura (NWS WR TA1901, Casellas et al. 2021, "
    "You et al. 2021): NON calibrate sull'Italia.",
    "Nessuna validazione statistica POD/FAR: il layer e' una stima sperimentale.",
]

_ISO = "%Y-%m-%dT%H:%M:%SZ"
_UTC = _dt.timezone.utc


def _utcnow_iso(now=None):
    if now is None:
        now = _dt.datetime.now(_UTC)
    elif isinstance(now, str):
        txt = now.strip()
        if txt.endswith("Z"):
            txt = txt[:-1]
        now = _dt.datetime.fromisoformat(txt[:19]).replace(tzinfo=_UTC)
    return now.astimezone(_UTC).strftime(_ISO)


def _iso(ms):
    if ms is None:
        return None
    return _dt.datetime.fromtimestamp(int(ms) / 1000.0, _UTC).strftime(_ISO)


# ---------------------------------------------------------------------------
# Fisica: Stull 2011 + RH da T/Td (Magnus)
# ---------------------------------------------------------------------------
def stull_wet_bulb(t_c, rh_pct):
    """Temperatura di bulbo umido (Stull 2011), T in C, RH in %, vettoriale.

    RH viene limitata a [0, 100]; NaN dove T o RH non sono finiti.
    """
    t = np.asarray(t_c, dtype=np.float64)
    rh = np.asarray(rh_pct, dtype=np.float64)
    t, rh = np.broadcast_arrays(t, rh)
    ok = np.isfinite(t) & np.isfinite(rh)
    t_safe = np.where(ok, t, 0.0)
    rh_safe = np.where(ok, np.clip(rh, 0.0, 100.0), 50.0)
    tw = (t_safe * np.arctan(0.151977 * np.sqrt(rh_safe + 8.313659))
          + np.arctan(t_safe + rh_safe)
          - np.arctan(rh_safe - 1.676331)
          + 0.00391838 * np.power(rh_safe, 1.5) * np.arctan(0.023101 * rh_safe)
          - 4.686035)
    return np.where(ok, tw, np.nan).astype(np.float32)


def relative_humidity_from_t_td(t_c, td_c):
    """RH (%) da T e Td con Magnus (17.625 / 243.04), vettoriale."""
    t = np.asarray(t_c, dtype=np.float64)
    td = np.asarray(td_c, dtype=np.float64)
    t, td = np.broadcast_arrays(t, td)
    ok = np.isfinite(t) & np.isfinite(td)
    t_safe = np.where(ok, t, 0.0)
    td_safe = np.where(ok, td, 0.0)
    es_td = np.exp(17.625 * td_safe / (243.04 + td_safe))
    es_t = np.exp(17.625 * t_safe / (243.04 + t_safe))
    rh = np.clip(100.0 * es_td / np.maximum(es_t, 1e-12), 0.0, 100.0)
    return np.where(ok, rh, np.nan).astype(np.float32)


# ---------------------------------------------------------------------------
# Classificazione (pura, testabile senza I/O)
# ---------------------------------------------------------------------------
def classify_snow(sri_mmh, t_c, rh_pct, sri_min=SRI_MIN_MMH,
                  snow_tw_max=SNOW_TW_MAX_C, mixed_tw_max=MIXED_TW_MAX_C):
    """Maschere neve/mista da SRI, T e RH sulla stessa griglia.

    Ritorna un dict con maschere bool (stessa forma) e stime Tw/counts.
      precip           = isfinite(SRI) & SRI > sri_min
      tw               = stull_wet_bulb(T, RH) dove T e RH sono finiti
      snow             = precip & isfinite(tw) & tw <= snow_tw_max
      mixed            = precip & isfinite(tw) & snow_tw_max < tw <= mixed_tw_max
      precip_missing_aux = precip & (~isfinite(T) | ~isfinite(RH))
    """
    sri = np.asarray(sri_mmh, dtype=np.float64)
    t = np.asarray(t_c, dtype=np.float64)
    rh = np.asarray(rh_pct, dtype=np.float64)
    sri, t, rh = np.broadcast_arrays(sri, t, rh)
    precip = np.isfinite(sri) & (sri > float(sri_min))
    tw = stull_wet_bulb(t, rh).astype(np.float64)
    aux_ok = np.isfinite(t) & np.isfinite(rh)
    snow = precip & aux_ok & np.isfinite(tw) & (tw <= float(snow_tw_max))
    mixed = (precip & aux_ok & np.isfinite(tw) & (tw > float(snow_tw_max))
             & (tw <= float(mixed_tw_max)))
    missing = precip & (~aux_ok)
    return {
        "precip": precip,
        "snow": snow,
        "mixed": mixed,
        "precip_missing_aux": missing,
        "tw": tw,
    }


def render_overlay(snow_mask, mixed_mask):
    """RGBA (H, W, 4) uint8: neve tratteggio `/` ciano, mista `\\` ambra.

    Periodo 8 px (griglia 1500 m), linea 3 px. Alpha 0 altrove.
    """
    snow = np.asarray(snow_mask, dtype=bool)
    mixed = np.asarray(mixed_mask, dtype=bool)
    if snow.shape != mixed.shape or snow.ndim != 2:
        raise ValueError("maschere con forma inattesa")
    h, w = snow.shape
    yy, xx = np.indices((h, w))
    out = np.zeros((h, w, 4), dtype=np.uint8)
    if snow.any():
        hatch = ((xx + yy) % 8) < 3
        out[snow] = (56, 189, 248, 115)          # base ciano/ghiaccio
        line = snow & hatch
        out[line] = (240, 249, 255, 240)         # tratteggio chiaro
    if mixed.any():
        hatch = ((xx - yy) % 8) < 3
        out[mixed] = (251, 146, 60, 115)          # base ambra
        line = mixed & hatch
        out[line] = (255, 247, 237, 240)         # tratteggio chiaro
    return out


def _mask_bbox_lonlat(mask, grid):
    """Bbox lon/lat (min_lon, min_lat, max_lon, max_lat) dei pixel della maschera."""
    if mask is None or not np.asarray(mask).any():
        return None
    ys, xs = np.where(np.asarray(mask))
    b = grid["bounds"]
    res = float(grid["resolution_m"])
    x = float(b[0]) + (xs.astype(np.float64) + 0.5) * res
    y = float(b[3]) - (ys.astype(np.float64) + 0.5) * res
    from pyproj import Transformer
    tr = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    lon, lat = tr.transform(x, y)
    return [round(float(np.min(lon)), 4), round(float(np.min(lat)), 4),
            round(float(np.max(lon)), 4), round(float(np.max(lat)), 4)]


# ---------------------------------------------------------------------------
# I/O raster
# ---------------------------------------------------------------------------
class _RasterRef:
    """Riferimento minimo per nowcast_field._output_grid / reproject_to_grid."""

    def __init__(self, rows, cols, transform, crs, crs_wkt=None):
        self.rows = int(rows)
        self.cols = int(cols)
        self.transform = transform
        self.crs = crs
        self.crs_wkt = crs_wkt or (crs.to_wkt() if hasattr(crs, "to_wkt") else str(crs))
        self._tr = None

    def pixel_to_lonlat(self, r, c):
        x, y = self.transform @ (float(c) + 0.5, float(r) + 0.5)
        if self._tr is None:
            from pyproj import Transformer
            self._tr = Transformer.from_crs(self.crs_wkt, "EPSG:4326",
                                            always_xy=True)
        lon, lat = self._tr.transform(x, y)
        return (lon, lat)


def _read_sri_tif(path):
    """Legge SRI DPC: field mm/h con NaN su sentinelle (<= -9000)."""
    import rasterio
    with rasterio.open(path) as ds:
        arr = ds.read(1).astype(np.float32)
        ref = _RasterRef(ds.height, ds.width, ds.transform, ds.crs)
        meta = {"rows": ds.height, "cols": ds.width,
                "crs": str(ds.crs), "bounds": list(ds.bounds)}
    valid = np.isfinite(arr) & (arr > -9000.0)
    field = np.where(valid, arr, np.nan).astype(np.float32)
    return field, valid, ref, meta


def _read_temp_tif(path):
    """Legge TEMP DPC: 0 e -99999 (e <= -9000) sono mancanti."""
    import rasterio
    with rasterio.open(path) as ds:
        arr = ds.read(1).astype(np.float32)
        ref = _RasterRef(ds.height, ds.width, ds.transform, ds.crs)
        meta = {"rows": ds.height, "cols": ds.width,
                "crs": str(ds.crs), "bounds": list(ds.bounds)}
    valid = np.isfinite(arr) & (arr > -9000.0) & (arr != 0.0)
    field = np.where(valid, arr, np.nan).astype(np.float32)
    return field, valid, ref, meta


def _sample_dpc_raster_on_grid(field, valid, ref, grid, resampling="bilinear"):
    """Riproietta un campo DPC (con valid) sulla griglia EPSG:3857 di uscita."""
    return nowcast_field.reproject_to_grid(
        field, valid, ref, grid, resampling=resampling, clamp_min=None)


def _points_config(points_path):
    return {"nowcast_snow": {"t2m_path": points_path}}


def _hourly_points_field(points_path, variable, ts_ms, grid,
                         fallback="ecmwf_ifs", cutoff_km=RH_CUTOFF_KM):
    """Campo orario IDW k=4 (cutoff 100 km) da meteorisk-points.json.

    Ritorna (field float32 HxW con NaN fuori copertura, meta dict) oppure
    (None, motivo).
    """
    cfg = _points_config(points_path)
    try:
        table, err = nowcast_field._hourly_table(
            cfg, variable, model="best_match", fallback=fallback)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, "points_load_error:%s" % exc.__class__.__name__
    if table is None:
        return None, "points_%s_missing:%s" % (variable, err or "empty")
    day0 = table.get("day0")
    try:
        hour = nowcast_field._hour_index(day0, int(ts_ms))
        vals, lats, lons = nowcast_field._hour_column(table, hour)
    except (ValueError, TypeError, KeyError) as exc:
        return None, "points_hour_error:%s" % exc.__class__.__name__
    if len(vals) < 10:
        return None, "points_%s_lt_10" % variable
    field = nowcast_field._idw_on_grid(vals, lats, lons, grid,
                                       cutoff_km=float(cutoff_km))
    meta = {
        "source": "data/latest/meteorisk-points.json (best_match hourly)",
        "variable": variable, "points": int(len(vals)),
        "approx_resolution_km": 30, "hour_index": int(hour),
        "day0": str(day0)[:10],
        "interpolation": "IDW k=4, cutoff %d km" % int(cutoff_km),
    }
    return field.astype(np.float32), meta


def _load_humidity(points_path, ts_ms, grid):
    """RH (%) sulla griglia: relativehumidity_2m, altrimenti da Td + T2m."""
    rh, meta = _hourly_points_field(points_path, "relativehumidity_2m",
                                    ts_ms, grid)
    if rh is not None:
        return rh, meta
    reason1 = meta
    td, meta_td = _hourly_points_field(points_path, "dew_point_2m",
                                       ts_ms, grid)
    if td is None:
        return None, "rh_missing:%s;td_missing:%s" % (reason1, meta_td)
    tt, meta_tt = _hourly_points_field(points_path, "temperature_2m",
                                       ts_ms, grid)
    if tt is None:
        return None, "rh_missing:%s;t_missing:%s" % (reason1, meta_tt)
    rh = relative_humidity_from_t_td(tt, td)
    meta_der = dict(meta_td)
    meta_der["variable"] = "relativehumidity_2m (derived from dew_point_2m + temperature_2m, Magnus 17.625/243.04)"
    meta_der["derived"] = True
    return rh, meta_der


def _load_temperature(points_path, ts_ms, grid):
    t, meta = _hourly_points_field(points_path, "temperature_2m",
                                   ts_ms, grid)
    if t is None:
        return None, meta
    meta = dict(meta)
    meta["source_kind"] = "open-meteo_best_match"
    return t, meta


# ---------------------------------------------------------------------------
# Fetch DPC
# ---------------------------------------------------------------------------
def _fetch_dpc(product, api_base, origin, timeout_s, download_timeout_s,
               cache_dir=None):
    """Ultimo prodotto DPC -> (bytes, time_ms, key, period_s). Solleva SourceError."""
    info = source_dpc.get_latest_product(product, api_base=api_base,
                                         origin=origin, timeout_s=timeout_s)
    key, content = source_dpc.download_product(
        info, api_base=api_base, origin=origin, timeout_s=timeout_s,
        download_timeout_s=download_timeout_s, retries=1)
    if cache_dir:
        try:
            os.makedirs(cache_dir, exist_ok=True)
            name = os.path.basename(key) or (product + ".tif")
            with open(os.path.join(cache_dir, name), "wb") as fh:
                fh.write(content)
        except OSError:
            pass
    return content, int(info.time_ms), key, int(info.period_s)


def _write_temp_tif(content, suffix=".tif"):
    fd, path = tempfile.mkstemp(prefix="mri_snow_", suffix=suffix)
    with os.fdopen(fd, "wb") as fh:
        fh.write(content)
    return path


def _atomic_write_json(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def _atomic_write_webp(path, rgba):
    from PIL import Image
    img = Image.fromarray(np.ascontiguousarray(rgba))
    tmp = path + ".tmp"
    img.save(tmp, format="WEBP", lossless=True, method=4)
    os.replace(tmp, path)
    return os.path.getsize(path)


# ---------------------------------------------------------------------------
# Payload
# ---------------------------------------------------------------------------
def build_payload(*, available, null_reason, generated_at,
                  radar_slot_ms, radar_slot_iso, radar_key, radar_bytes,
                  temp_slot_ms, temp_slot_iso, temp_key, temp_bytes,
                  temp_source, temp_source_meta, humidity_meta,
                  grid, counts, snow_bbox, mixed_bbox, image_meta,
                  thresholds=None, formula=FORMULA_TEXT, limits=LIMITS):
    thresholds = thresholds or {
        "sri_min_mmh": SRI_MIN_MMH,
        "snow_tw_max_c": SNOW_TW_MAX_C,
        "mixed_tw_max_c": MIXED_TW_MAX_C,
        "sri_unit": "mm/h",
        "tw_formula": "Stull 2011",
    }
    return {
        "schema": SCHEMA,
        "available": bool(available),
        "null_reason": null_reason,
        "generated_at": generated_at,
        "label": LABEL,
        "disclaimer": "STIMA radar + temperatura: non e' un'osservazione diretta.",
        "formula": formula,
        "thresholds": thresholds,
        "reference_time": radar_slot_iso,
        "radar_slot_iso": radar_slot_iso,
        "radar_slot_ms": radar_slot_ms,
        "temp_slot_iso": temp_slot_iso,
        "temp_slot_ms": temp_slot_ms,
        "sources": {
            "precipitation": {
                "product": "SRI", "source": "Radar-DPC SRI (mm/h, Z-R di pioggia)",
                "slot_iso": radar_slot_iso, "slot_ms": radar_slot_ms,
                "key": radar_key, "bytes": radar_bytes,
                "note": "SRI e' mm/h di pioggia, non intensita' di neve.",
            },
            "temperature": {
                "product": "TEMP", "source": temp_source,
                "slot_iso": temp_slot_iso, "slot_ms": temp_slot_ms,
                "key": temp_key, "bytes": temp_bytes,
                "meta": temp_source_meta,
                "semantics_note": (
                    "TEMP DPC: campo temperatura ~2 m inferito (documentazione "
                    "API assente); 0 = riempimento/mare, -99999 = nodata."),
            },
            "humidity": humidity_meta,
        },
        "grid": {
            "crs": grid.get("crs"),
            "bounds": grid.get("bounds"),
            "width": grid.get("width"),
            "height": grid.get("height"),
            "resolution_m": grid.get("resolution_m"),
            "bbox_lonlat": grid.get("bbox_lonlat"),
        },
        "style": {
            "snow": {"hatch": "/", "base_rgba": [56, 189, 248, 115],
                     "line_rgba": [240, 249, 255, 240],
                     "label": "neve stimata (Tw <= 0,5 C)"},
            "mixed": {"hatch": "\\", "base_rgba": [251, 146, 60, 115],
                      "line_rgba": [255, 247, 237, 240],
                      "label": "mista stimata (0,5 < Tw <= 1,5 C)"},
        },
        "image": image_meta,
        "counts": counts,
        "snow_bbox_lonlat": snow_bbox,
        "mixed_bbox_lonlat": mixed_bbox,
        "limits": limits,
        "fallback": _status_contract.build_fallback(False),
        "data_status": _status_contract.build_data_status(
            "radar_derived_products",
            source_status=("OK" if available else "UNAVAILABLE"),
            evaluated_at=generated_at,
            fallback_active=False,
            source_slot=radar_slot_iso,
            reliability_doc=_status_contract.load_reliability(),
        ),
    }


def _unavailable_payload(reason, generated_at, radar_slot_ms=None,
                         radar_slot_iso=None, temp_slot_ms=None,
                         temp_slot_iso=None, grid=None):
    return build_payload(
        available=False, null_reason=str(reason),
        generated_at=generated_at,
        radar_slot_ms=radar_slot_ms, radar_slot_iso=radar_slot_iso,
        radar_key=None, radar_bytes=0,
        temp_slot_ms=temp_slot_ms, temp_slot_iso=temp_slot_iso,
        temp_key=None, temp_bytes=0,
        temp_source=None, temp_source_meta=None, humidity_meta=None,
        grid=grid or {}, counts=None, snow_bbox=None, mixed_bbox=None,
        image_meta={"file": OUT_IMAGE, "available": False},
    )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
def compute_estimate(sri_path, temp_path, points_path,
                     radar_slot_ms, temp_slot_ms,
                     out_dir,
                     radar_key=None, radar_bytes=0,
                     temp_key=None, temp_bytes=0,
                     temp_slot_is_dpc=True, generated_at=None,
                     radar_slot_iso=None, temp_slot_iso=None):
    """Calcola maschere, WebP e payload. Ritorna (payload, rgba)."""
    generated_at = generated_at or _utcnow_iso()
    radar_slot_iso = radar_slot_iso or _iso(radar_slot_ms)
    temp_slot_iso = temp_slot_iso or _iso(temp_slot_ms)

    sri, sri_valid, sri_ref, _sri_meta = _read_sri_tif(sri_path)
    grid = nowcast_field._output_grid(sri_ref, res_m=OUTPUT_RES_M)
    # griglia serializzabile (senza object dst_transform)
    grid_meta = {k: grid[k] for k in ("crs", "bounds", "width", "height",
                                      "resolution_m", "bbox_lonlat")}

    sri_grid = _sample_dpc_raster_on_grid(sri, sri_valid, sri_ref, grid,
                                          resampling="bilinear")

    temp_source = None
    temp_source_meta = None
    t_grid = None
    temp_meta_extra = None
    if temp_path:
        temp_arr, temp_valid, temp_ref, temp_geom = _read_temp_tif(temp_path)
        t_grid = _sample_dpc_raster_on_grid(temp_arr, temp_valid, temp_ref,
                                            grid, resampling="bilinear")
        temp_source = "Radar-DPC TEMP (~2 km, orario, EPSG:4326)"
        temp_source_meta = {
            "source_kind": "dpc_temp",
            "raster": temp_geom,
            "valid_semantics": "0 = riempimento/mare, -99999 = nodata -> mancanti",
            "semantics_confirmed": False,
        }
        temp_meta_extra = temp_geom

    if t_grid is None or not np.isfinite(t_grid).any():
        t_fb, meta_fb = _load_temperature(points_path, temp_slot_ms or radar_slot_ms,
                                          grid)
        if t_fb is not None and np.isfinite(t_fb).any():
            t_grid = t_fb
            temp_source = "Open-Meteo best_match temperature_2m (fallback; TEMP DPC assente)"
            temp_source_meta = meta_fb
        elif t_grid is None:
            return _unavailable_payload(
                "temperature_missing:TEMP_e_open-meteo_assenti", generated_at,
                radar_slot_ms, radar_slot_iso, temp_slot_ms, temp_slot_iso,
                grid_meta), None

    rh_grid, rh_meta = _load_humidity(points_path, temp_slot_ms or radar_slot_ms,
                                      grid)
    if rh_grid is None:
        return _unavailable_payload(
            "humidity_missing:%s" % (rh_meta,), generated_at,
            radar_slot_ms, radar_slot_iso, temp_slot_ms, temp_slot_iso,
            grid_meta), None

    masks = classify_snow(sri_grid, t_grid, rh_grid)
    snow = masks["snow"]
    mixed = masks["mixed"]
    precip = masks["precip"]
    tw = masks["tw"]

    n_precip = int(precip.sum())
    n_snow = int(snow.sum())
    n_mixed = int(mixed.sum())
    n_missing = int(masks["precip_missing_aux"].sum())
    total = int(snow.size)
    tw_precip = tw[precip & np.isfinite(tw)]
    counts = {
        "total_pixels": total,
        "precip_pixels": n_precip,
        "snow_pixels": n_snow,
        "mixed_pixels": n_mixed,
        "precip_missing_aux_pixels": n_missing,
        "precip_with_tw_pixels": int(tw_precip.size),
        "snow_pct_of_precip": (round(100.0 * n_snow / n_precip, 3)
                               if n_precip else 0.0),
        "mixed_pct_of_precip": (round(100.0 * n_mixed / n_precip, 3)
                                if n_precip else 0.0),
        "snow_pct_of_total": round(100.0 * n_snow / total, 4),
        "mixed_pct_of_total": round(100.0 * n_mixed / total, 4),
        "tw_min_c_among_precip": (round(float(tw_precip.min()), 2)
                                  if tw_precip.size else None),
        "tw_max_c_among_precip": (round(float(tw_precip.max()), 2)
                                  if tw_precip.size else None),
        "pixel_area_km2": round((float(grid["resolution_m"]) / 1000.0) ** 2, 4),
        "snow_area_km2": round(n_snow * (float(grid["resolution_m"]) / 1000.0) ** 2, 2),
        "mixed_area_km2": round(n_mixed * (float(grid["resolution_m"]) / 1000.0) ** 2, 2),
    }

    rgba = render_overlay(snow, mixed)
    os.makedirs(out_dir, exist_ok=True)
    img_path = os.path.join(out_dir, OUT_IMAGE)
    img_bytes = _atomic_write_webp(img_path, rgba)
    image_meta = {
        "file": OUT_IMAGE, "available": True,
        "width": int(grid["width"]), "height": int(grid["height"]),
        "bytes": int(img_bytes),
        "encoding": "webp_lossless_rgba",
        "pixel_area_km2": counts["pixel_area_km2"],
    }

    # metadato TEMP con sorgente effettiva (DPC o fallback)
    payload = build_payload(
        available=True, null_reason=None, generated_at=generated_at,
        radar_slot_ms=radar_slot_ms, radar_slot_iso=radar_slot_iso,
        radar_key=radar_key, radar_bytes=int(radar_bytes or 0),
        temp_slot_ms=temp_slot_ms, temp_slot_iso=temp_slot_iso,
        temp_key=temp_key, temp_bytes=int(temp_bytes or 0),
        temp_source=temp_source, temp_source_meta=temp_source_meta,
        humidity_meta=rh_meta, grid=grid_meta, counts=counts,
        snow_bbox=_mask_bbox_lonlat(snow, grid),
        mixed_bbox=_mask_bbox_lonlat(mixed, grid),
        image_meta=image_meta,
    )
    # il coefficiente di risoluzione umidita' e la sorgente T restano espliciti
    payload["sources"]["temperature"]["semantics_confirmed"] = False
    if temp_meta_extra is not None:
        payload["sources"]["temperature"]["raster"] = temp_meta_extra
    return payload, rgba


def run(out_dir="data/radar", points_path="data/latest/meteorisk-points.json",
        api_base=None, origin=None, sri_file=None, temp_file=None,
        timeout_s=30, download_timeout_s=60, cache_dir=None,
        generated_at=None, sri_time_iso=None, temp_time_iso=None,
        radar_slot_ms=None, temp_slot_ms=None):
    """Esegue fetch (se i file non sono passati) e scrive JSON + WebP.

    Non solleva per errori di fetch/dati: scrive il JSON unavailable e
    ritorna il payload. Solo un errore di scrittura del JSON propaga.
    """
    os.makedirs(out_dir, exist_ok=True)
    generated_at = generated_at or _utcnow_iso()
    json_path = os.path.join(out_dir, OUT_JSON)
    tmp_sri = tmp_temp = None
    try:
        radar_key = temp_key = None
        if sri_file:
            sri_path = sri_file
            radar_slot_ms = radar_slot_ms or None
            radar_slot_iso = sri_time_iso
        else:
            sri_bytes, radar_slot_ms, radar_key, _period = _fetch_dpc(
                "SRI", api_base, origin, timeout_s, download_timeout_s,
                cache_dir=cache_dir)
            tmp_sri = _write_temp_tif(sri_bytes)
            sri_path = tmp_sri
            radar_slot_iso = sri_time_iso or _iso(radar_slot_ms)
            radar_bytes = len(sri_bytes)
        if sri_file:
            radar_bytes = os.path.getsize(sri_file)
            if radar_slot_ms is None:
                # dal nome file DD-MM-YYYY-HH-MM.tif se possibile
                import re
                m = re.search(r"(\d{2})-(\d{2})-(\d{4})-(\d{2})-(\d{2})\.tif$",
                              os.path.basename(sri_file))
                if m:
                    dt = _dt.datetime(int(m.group(3)), int(m.group(2)),
                                      int(m.group(1)), int(m.group(4)),
                                      int(m.group(5)), tzinfo=_UTC)
                    radar_slot_ms = int(dt.timestamp() * 1000)
                    radar_slot_iso = radar_slot_iso or _iso(radar_slot_ms)
            if radar_slot_iso and not radar_slot_ms:
                dt = _dt.datetime.strptime(radar_slot_iso[:19], _ISO).replace(tzinfo=_UTC)
                radar_slot_ms = int(dt.timestamp() * 1000)

        if temp_file:
            temp_path = temp_file
            temp_bytes = os.path.getsize(temp_file)
            temp_key = os.path.basename(temp_file)
            if temp_time_iso and not temp_slot_ms:
                dt = _dt.datetime.strptime(temp_time_iso[:19], _ISO).replace(tzinfo=_UTC)
                temp_slot_ms = int(dt.timestamp() * 1000)
                temp_slot_iso = _iso(temp_slot_ms)
            elif temp_slot_ms is None:
                import re as _re
                m = _re.search(r"(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})_1h_Temp\.tif$",
                               os.path.basename(temp_file))
                if m:
                    dt = _dt.datetime(int(m.group(1)), int(m.group(2)),
                                      int(m.group(3)), int(m.group(4)),
                                      int(m.group(5)), tzinfo=_UTC)
                    temp_slot_ms = int(dt.timestamp() * 1000)
                else:
                    temp_slot_ms = radar_slot_ms
                temp_slot_iso = _iso(temp_slot_ms)
        else:
            temp_content, temp_slot_ms, temp_key, _p2 = _fetch_dpc(
                "TEMP", api_base, origin, timeout_s, download_timeout_s,
                cache_dir=cache_dir)
            tmp_temp = _write_temp_tif(temp_content)
            temp_path = tmp_temp
            temp_bytes = len(temp_content)
            temp_slot_iso = temp_time_iso or _iso(temp_slot_ms)

        if radar_slot_iso is None and radar_slot_ms is not None:
            radar_slot_iso = _iso(radar_slot_ms)
        if temp_slot_iso is None and temp_slot_ms is not None:
            temp_slot_iso = _iso(temp_slot_ms)

        payload, _rgba = compute_estimate(
            sri_path, temp_path, points_path,
            radar_slot_ms=radar_slot_ms, temp_slot_ms=temp_slot_ms,
            out_dir=out_dir, radar_key=radar_key, radar_bytes=radar_bytes,
            temp_key=temp_key, temp_bytes=temp_bytes,
            generated_at=generated_at, radar_slot_iso=radar_slot_iso,
            temp_slot_iso=temp_slot_iso,
        )
        _atomic_write_json(json_path, payload)
        return payload
    except Exception as exc:  # degradazione dichiarata, mai crash del run
        reason = "%s:%s" % (exc.__class__.__name__, str(exc)[:200])
        payload = _unavailable_payload(
            reason, generated_at,
            radar_slot_ms=radar_slot_ms,
            radar_slot_iso=sri_time_iso,
            temp_slot_ms=temp_slot_ms,
            temp_slot_iso=temp_time_iso,
        )
        try:
            _atomic_write_json(json_path, payload)
        except OSError:
            pass
        print("[WARN] snow_estimate non disponibile: %s" % reason)
        return payload
    finally:
        for p in (tmp_sri, tmp_temp):
            if p:
                try:
                    os.remove(p)
                except OSError:
                    pass


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Neve stimata radar DPC (SRI) + temperatura (TEMP DPC + RH Open-Meteo): stima, non osservazione")
    ap.add_argument("--out-dir", default="data/radar")
    ap.add_argument("--points", default="data/latest/meteorisk-points.json")
    ap.add_argument("--api-base", default=None)
    ap.add_argument("--origin", default=None)
    ap.add_argument("--sri-file", default=None, help="SRI GeoTIFF locale (replay/prova)")
    ap.add_argument("--temp-file", default=None, help="TEMP GeoTIFF locale (replay/prova)")
    ap.add_argument("--sri-time-iso", default=None)
    ap.add_argument("--temp-time-iso", default=None)
    ap.add_argument("--radar-slot-ms", type=int, default=None)
    ap.add_argument("--temp-slot-ms", type=int, default=None)
    ap.add_argument("--timeout-s", type=int, default=30)
    ap.add_argument("--download-timeout-s", type=int, default=60)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--generated-at", default=None)
    args = ap.parse_args(argv)
    payload = run(
        out_dir=args.out_dir, points_path=args.points,
        api_base=args.api_base, origin=args.origin,
        sri_file=args.sri_file, temp_file=args.temp_file,
        timeout_s=args.timeout_s, download_timeout_s=args.download_timeout_s,
        cache_dir=args.cache_dir, generated_at=args.generated_at,
        sri_time_iso=args.sri_time_iso, temp_time_iso=args.temp_time_iso,
        radar_slot_ms=args.radar_slot_ms, temp_slot_ms=args.temp_slot_ms,
    )
    if payload.get("available"):
        c = payload["counts"]
        print("[INFO] snow_est: slot=%s temp=%s snow=%d mixed=%d precip=%d "
              "missing_aux=%d" % (
                  payload.get("radar_slot_iso"), payload.get("temp_slot_iso"),
                  c["snow_pixels"], c["mixed_pixels"], c["precip_pixels"],
                  c["precip_missing_aux_pixels"]))
    else:
        print("[WARN] snow_est unavailable: %s" % payload.get("null_reason"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
