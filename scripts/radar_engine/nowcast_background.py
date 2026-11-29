#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Satellite come BASE della vista Nowcast (2026-11-29).

Giorno: Geo Colour RGB a colori naturali, opaco (e' la mappa).
Notte: IR 10.5 in grigi. Confini/etichette restano sopra (pane vettoriale),
pioggia sopra tutto. Una sola immagine per slot.
"""
import datetime as _dt
import math
import os
import time
import urllib.parse
import urllib.request

import numpy as np

WMS = "https://view.eumetsat.int/geoserver/wms"
LAYER_DAY = "mtg_fd:rgb_geocolour"
LAYER_NIGHT = "mtg_fd:ir105_hrfi"
IMAGE_NAME = "nowcast_bg.webp"
SOLAR_ZENITH_DAY_DEG = 85.0
OPACITY = 1.0


def solar_zenith_deg(ts_ms, lat, lon):
    dt = _dt.datetime.fromtimestamp(int(ts_ms) / 1000.0, _dt.timezone.utc)
    doy = dt.timetuple().tm_yday
    decl = math.radians(23.44) * math.sin(
        2.0 * math.pi * (284 + doy) / 365.0)
    hour = dt.hour + dt.minute / 60.0 + dt.second / 3600.0
    ha = math.radians((hour + lon / 15.0 - 12.0) * 15.0)
    la = math.radians(lat)
    cosz = (math.sin(la) * math.sin(decl) +
            math.cos(la) * math.cos(decl) * math.cos(ha))
    return float(math.degrees(math.acos(max(-1.0, min(1.0, cosz)))))


def _center(grid):
    from pyproj import Transformer
    b = grid["bounds"]
    tr = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    return tr.transform((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)


def rgba_from_ir_bt(temp_c, valid, t_min=-70.0, t_max=40.0):
    """DPC IR_108 (°C) -> RGBA con alpha dalla BT (formula richiesta)."""
    t = np.asarray(temp_c, np.float32)
    v = (np.asarray(valid, bool) & np.isfinite(t) &
         (t > -100.0) & (t < 80.0))
    bt = t + 273.15
    a = np.clip((298.0 - bt) / 40.0, 0.0, 1.0) ** 2.5
    alpha = np.where(v, np.clip(a, 0.0, 1.0) * 255.0, 0).astype(np.uint8)
    # colore: bianco < -40 °C, blu-grigio a -10 °C, interpolato
    t = np.where(v, t, -10.0)
    x = np.clip((t - (-40.0)) / 30.0, 0.0, 1.0)
    col = (np.array([127.0, 166.0, 201.0]) * (1.0 - x[..., None]) +
           np.array([255.0, 255.0, 255.0]) * x[..., None])
    out = np.dstack([np.clip(col, 0, 255).astype(np.uint8), alpha])
    return out, v


def build(config, grid, ts_ms, out_dir, ir_temp=None, ir_valid=None):
    cfg = dict((config or {}).get("nowcast_background") or {})
    info = {
        "enabled": bool(cfg.get("enabled", True)),
        "available": False, "mode": None, "role": "context",
        "opacity": float(cfg.get("opacity") or OPACITY),
        "alpha_method": "uniform_layer_opacity",
        "note": ("satellite come base del Nowcast: colori naturali di "
                 "giorno, IR in grigi di notte; confini sopra, pioggia "
                 "sopra. Contesto, non previsione."),
        "image": None, "null_reason": None,
    }
    if not info["enabled"]:
        info["null_reason"] = "disabled_by_config"
        return info
    lon, lat = _center(grid)
    zen = solar_zenith_deg(ts_ms, lat, lon)
    info["solar_zenith_deg"] = round(zen, 2)
    day = zen < SOLAR_ZENITH_DAY_DEG
    info["mode"] = "day" if day else "night"
    layer = LAYER_DAY if day else LAYER_NIGHT
    info["source"] = layer
    width = int(cfg.get("width") or 512)
    if (not day) and ir_temp is not None:
        try:
            rg, vv = rgba_from_ir_bt(ir_temp, ir_valid)
            height = max(1, int(round(width * grid["height"]
                                      / grid["width"])))
            from PIL import Image
            img = Image.fromarray(rg, "RGBA").resize(
                (width, height), Image.BILINEAR)
            path = os.path.join(out_dir, IMAGE_NAME)
            img.save(path, "WEBP", quality=85, method=6)
            info.update({
                "available": True, "source": "DPC_IR_108",
                "alpha_method": "per_pixel_ir_bt", "image": IMAGE_NAME,
                "output_bytes": os.path.getsize(path),
                "image_size": [width, height],
                "alpha_thresholds": {"formula": "((298-BT_K)/40)^2.5"},
                "visible_fraction": round(float(
                    (np.asarray(rg)[:, :, 3] > 128).mean()), 4),
            })
            return info
        except Exception as exc:
            info["null_reason"] = "ir_bt_error:%s" % exc.__class__.__name__
            return info
    width = max(256, min(width, 1024))
    height = max(1, int(round(width * grid["height"] / grid["width"])))
    b = grid["bounds"]
    params = {
        "service": "WMS", "version": "1.3.0", "request": "GetMap",
        "layers": layer, "styles": "", "crs": "EPSG:3857",
        "bbox": "%.3f,%.3f,%.3f,%.3f" % (b[0], b[1], b[2], b[3]),
        "width": str(width), "height": str(height),
        "format": "image/png", "transparent": "false",
    }
    url = WMS + "?" + urllib.parse.urlencode(params)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=int(cfg.get("timeout_s")
                                                     or 45)) as r:
            png = r.read()
    except Exception as exc:
        info["null_reason"] = "wms_error:%s" % exc.__class__.__name__
        info["fetch_s"] = round(time.perf_counter() - t0, 2)
        return info
    info["fetch_s"] = round(time.perf_counter() - t0, 2)
    info["png_bytes"] = len(png)
    info["image_size"] = [width, height]
    try:
        from io import BytesIO
        from PIL import Image
        img = Image.open(BytesIO(png)).convert("RGB")
        rgb = np.asarray(img, np.float32)
        if day:
            # RICETTA B: alpha per-pixel, non opacita' globale.
            mx = rgb.max(axis=2)
            mn = rgb.min(axis=2)
            sat = np.divide(mx - mn, np.maximum(mx, 1.0))
            t = np.clip((mn / 255.0 - 0.50) / 0.30, 0.0, 1.0)
            a = (t * t * (3.0 - 2.0 * t)) * (1.0 - 0.6 * sat)
            alpha = (np.clip(a, 0.0, 1.0) * 255.0).astype(np.uint8)
            # colore: rgb schiarito del 25% verso il bianco
            col = np.clip(rgb * 0.75 + 255.0 * 0.25, 0, 255).astype(np.uint8)
            out = np.dstack([col, alpha])
            info["alpha_method"] = "per_pixel_geocolor_ricetta_b"
            info["alpha_mean_cloud"] = round(float(
                alpha[alpha > 128].mean() / 255.0), 3) if (alpha > 128).any() else 0
        else:
            gray = (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] +
                    0.0722 * rgb[:, :, 2])
            gray = np.clip(gray, 0, 255).astype(np.uint8)
            # Notte: alpha dalla luminanza IR (proxy del BT). Solo le
            # sommita' fredde (pixel chiari) superano la soglia: il suolo
            # caldo resta trasparente, niente blob grigio.
            g = gray.astype(np.float32)
            a = np.clip((g - 120.0) / 100.0, 0.0, 1.0) ** 2.5
            alpha = (a * 255.0).astype(np.uint8)
            # blu-bianco: 127,166,201 -> 255,255,255
            t = np.clip(a, 0.0, 1.0)[..., None]
            col = (np.array([127.0, 166.0, 201.0]) * (1.0 - t) +
                   np.array([255.0, 255.0, 255.0]) * t)
            out = np.dstack([np.clip(col, 0, 255).astype(np.uint8), alpha])
            info["alpha_method"] = "per_pixel_ir_bt_proxy"
        path = os.path.join(out_dir, IMAGE_NAME)
        Image.fromarray(out, "RGBA").save(path, "WEBP", quality=85,
                                          method=6)
        info.update({"available": True, "image": IMAGE_NAME,
                     "output_bytes": os.path.getsize(path)})
    except Exception as exc:
        info["null_reason"] = "image_error:%s" % exc.__class__.__name__
    return info
