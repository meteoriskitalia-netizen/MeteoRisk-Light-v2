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


def build(config, grid, ts_ms, out_dir):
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
            # colori naturali: il satellite e' la mappa
            out = np.clip(rgb, 0, 255).astype(np.uint8)
        else:
            gray = (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] +
                    0.0722 * rgb[:, :, 2])
            gray = np.clip(gray, 0, 255).astype(np.uint8)
            out = np.dstack([gray, gray, gray])
        path = os.path.join(out_dir, IMAGE_NAME)
        Image.fromarray(out, "RGB").save(path, "WEBP", quality=85,
                                         method=6)
        info.update({"available": True, "image": IMAGE_NAME,
                     "output_bytes": os.path.getsize(path)})
    except Exception as exc:
        info["null_reason"] = "image_error:%s" % exc.__class__.__name__
    return info
