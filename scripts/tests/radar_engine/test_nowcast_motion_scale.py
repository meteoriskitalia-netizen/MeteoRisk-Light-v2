#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C3 (1.3.1.7): moto a scala grande `sm20` e monitor del bias.

Copertura:
  1. lo smoothing gaussiano normalizzato sulla pioggia riduce il rumore ma
     conserva un moto costante e resta finito su tutto il dominio;
  2. `compute` dichiara nel payload `motion_scale`, `motion_smoothing_px`
     (20 px, non 3), i lead <= +60 e il filtro mediano 3x3 separato;
  3. a +65..+90 il campo e' IDENTICO alla configurazione `off` (1.3.1.6):
     il moto a scala grande non si applica oltre +60;
  4. il bias di frequenza a 5 mm/h e' calcolato dalle righe VERIFICATE e
     produce un warning quando il +60 supera 1,2; senza serie e' null con
     motivo (nessun numero inventato).
"""
import json

import numpy as np
import pytest
from affine import Affine
import rasterio

from radar_engine import clock as clock_mod
from radar_engine import nowcast_field as nf
from radar_engine.config import CONFIG, load_config
from radar_engine.preprocess import read_raster

T0 = 1_790_000_000_000
STEP_MS = nf.STEP_MIN * 60 * 1000
TRANSFORM = Affine(1000.0, 0.0, -600000.0, 0.0, -1000.0, 650000.0)
WKT = (
    'PROJCS["unnamed",GEOGCS["WGS 84",DATUM["WGS_1984",'
    'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
    'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
    'PARAMETER["latitude_of_origin",42],'
    'PARAMETER["central_meridian",12.5],PARAMETER["scale_factor",1],'
    'PARAMETER["false_easting",0],PARAMETER["false_northing",0],'
    'UNIT["metre",1],AXIS["Easting",EAST],AXIS["Northing",NORTH]]'
)


def _disk(rows, cols, cy, cx, radius):
    rr, cc = np.ogrid[:rows, :cols]
    return (rr - cy) ** 2 + (cc - cx) ** 2 <= radius ** 2


def _write_frame(tmp_path, name, field, domain, ts):
    arr = np.where(domain, field, -9999.0).astype("float32")
    path = str(tmp_path / name)
    with rasterio.open(path, "w", driver="GTiff", height=arr.shape[0],
                       width=arr.shape[1], count=1, dtype="float32",
                       transform=TRANSFORM, crs=WKT, nodata=-9999.0) as dst:
        dst.write(arr, 1)
    rd = read_raster(
        path, nodata_values=[-9999.0], declared_nodata_from_tiff=True,
        geo_plausible_bbox=CONFIG["preprocess"]["geo_plausible_bbox"])
    rd.time_ms = int(ts)
    rd.time_iso = nf._iso(ts)
    return rd


def _frames(tmp_path, rows=200, cols=200, n=3):
    domain = _disk(rows, cols, 100, 100, 95)
    out = []
    for k in range(n):
        rr, cc = np.ogrid[:rows, :cols]
        field = 20.0 * np.exp(-(((rr - 100) ** 2 + (cc - (60 + k)) ** 2)
                               / (2.0 * 6.0 ** 2)))
        out.append(_write_frame(tmp_path, "f%d.tif" % k, field, domain,
                                T0 + k * STEP_MS))
    return out


class _Bundle(object):
    def __init__(self, rasters, verification=None):
        self.dpc_bundle = {"entries": {
            int(rd.time_ms): {"sri": {"raster": rd}} for rd in rasters}}
        self.warnings = []
        self._nowcast_verification = verification


def _config(tmp_path):
    cfg = load_config()
    cfg["output"] = dict(cfg["output"], out_dir=str(tmp_path / "out"))
    cfg["nowcast_trend"] = {"enabled": False}
    cfg["nowcast_decay"] = {"enabled": False}
    cfg["nowcast_clouds"] = {"enabled": False}
    cfg["nowcast_background"] = {"enabled": False}
    cfg["nowcast_cloudtype"] = {"enabled": False}
    cfg.setdefault("ensemble", {})["enabled"] = False
    cfg["nowcast_transport_coarse"] = 0
    cfg["nowcast_hf_restore"] = {"enabled": False}
    return cfg


def _run(tmp_path, cfg, verification=None):
    rasters = _frames(tmp_path)
    bundle = _Bundle(rasters, verification=verification)
    payload, native = nf.compute(
        bundle, cfg, clock_mod.Clock.at_ms(T0 + 2 * STEP_MS),
        bundle.warnings)
    return payload, native, bundle, rasters


def test_smooth_motion_large_scale_denoises_without_moving_the_mean():
    rng = np.random.default_rng(7)
    rows = cols = 120
    rain = _disk(rows, cols, 60, 60, 45)
    u = np.full((rows, cols), 2.0, np.float32)
    v = np.full((rows, cols), -1.0, np.float32)
    u[rain] += rng.normal(0.0, 0.8, int(rain.sum())).astype(np.float32)
    v[rain] += rng.normal(0.0, 0.8, int(rain.sum())).astype(np.float32)
    su, sv, info = nf.smooth_motion_large_scale(u, v, rain)
    assert info["applied"] is True
    assert info["sigma_px"] == nf.MOTION_SCALE_SIGMA_PX
    assert info["level_px"] == 20
    assert np.isfinite(su).all() and np.isfinite(sv).all()
    # il moto costante resta, il rumore si riduce
    assert abs(float(np.median(su[rain])) - 2.0) < 0.1
    assert abs(float(np.median(sv[rain])) + 1.0) < 0.1
    du0 = np.hypot(u - 2.0, v + 1.0)[rain]
    du1 = np.hypot(su - 2.0, sv + 1.0)[rain]
    assert float(np.std(du1)) < 0.6 * float(np.std(du0))
    # fuori dalla pioggia il campo e' comunque definito (mediana di pioggia)
    assert np.isfinite(su[~rain]).all()


def test_smooth_motion_large_scale_empty_mask_is_declared():
    u = np.ones((20, 20), np.float32)
    v = np.zeros((20, 20), np.float32)
    su, sv, info = nf.smooth_motion_large_scale(u, v, np.zeros_like(u, bool))
    assert info["applied"] is False
    assert info["null_reason"] == "no_rain_pixels"
    assert np.array_equal(su, u) and np.array_equal(sv, v)


def test_payload_declares_sm20_and_lead_limit(tmp_path):
    payload, native, _bundle, _r = _run(tmp_path, _config(tmp_path))
    assert payload["available"] is True
    assert payload["motion_scale"] == "sm20"
    assert payload["motion_scale_applied"] is True
    assert payload["motion_smoothing_px"] == 20
    assert payload["motion_median_filter_px"] == 3
    assert payload["motion_scale_max_lead_min"] == 60
    assert payload["motion_scale_sigma_px"] == 8.0
    # 1.3.2.37 (F2): blend lineare sm20 -> denso su [60, 80]; sm20 pieno
    # fino a +60, peso > 0 fino a +75.
    assert payload["motion_scale_blend_leads"] == [60.0, 80.0]
    assert payload["motion_scale_blend"] == "linear_sm20_to_dense"
    # 1.3.2.38: il prodotto si ferma a +60 -> tutti i 12 lead usano sm20
    assert payload["motion_scale_leads"] == list(range(5, 65, 5))
    assert payload["motion_scale_info"]["regularization"]["sigma_km"] == 35.0
    assert payload["motion_scale_info"]["applied"] is True
    assert payload["motion_scale_speed_kmh"]["median"] is not None
    assert "_motion_scale" in native
    # la serie di verifica non c'e': il bias e' null con motivo, non un numero
    assert payload["bias_by_lead"]["by_lead"]["60"]["bias"] is None
    assert payload["bias_by_lead"]["null_reason"] == \
        "verification_series_missing"


def test_over_60_is_identical_to_dense_off(tmp_path):
    """1.3.2.37 (F2): a +80/+90 il campo e' il denso (`off`); +65..+75 sono
    il BLEND lineare sm20->denso (niente salto netto a +65)."""
    cfg_on = _config(tmp_path)
    cfg_on["nowcast_motion_scale"] = "sm20"
    # test interno del blend oltre +60: lista esplicita e troncamento off
    # (in produzione il prodotto si ferma a +60, 1.3.2.38).
    cfg_on["nowcast_leads_min"] = list(range(5, 91, 5))
    cfg_on["nowcast_truncation"] = {"enabled": False}
    p_on, n_on, _b, _r = _run(tmp_path, cfg_on)
    cfg_off = _config(tmp_path)
    cfg_off["nowcast_motion_scale"] = "off"
    cfg_off["nowcast_leads_min"] = list(range(5, 91, 5))
    cfg_off["nowcast_truncation"] = {"enabled": False}
    p_off, n_off, _b2, _r2 = _run(tmp_path, cfg_off)
    assert p_on["motion_scale_applied"] is True
    assert p_off["motion_scale_applied"] is False
    assert p_off["motion_smoothing_px"] == nf.MOTION_SMOOTH_PX
    # da +80 in su: stesso campo del denso (byte per byte)
    for lead in (80, 85, 90):
        assert np.allclose(n_on[lead], n_off[lead], rtol=0, atol=0), lead
    # +65..+75: blend, diverso sia dal denso sia dallo sm20 puro (a +65 50%)
    for lead in (65, 70, 75):
        assert not np.allclose(n_on[lead], n_off[lead], rtol=0, atol=0), lead
    # a +30 il moto a scala grande cambia il trasporto (non e' un no-op)
    assert not np.allclose(n_on[30], n_off[30], rtol=0, atol=0)


def _verification(lead60_hits, lead60_misses, lead60_fa):
    rows = []
    for lead in (15, 30, 60):
        for thr in (0.5, 2.0, 5.0):
            h = lead60_hits if (lead == 60 and thr == 5.0) else 0
            m = lead60_misses if (lead == 60 and thr == 5.0) else 0
            f = lead60_fa if (lead == 60 and thr == 5.0) else 0
            rows.append({
                "status": "verified", "lead_min": lead,
                "threshold_mmh": thr,
                "hits": h, "misses": m, "false_alarms": f,
                "correct_negatives": 1000,
            })
    return {"status": "evaluated", "series": {"rows": rows},
            "counts": {"rows": len(rows)}}


def test_bias_monitor_warns_above_1_2(tmp_path):
    # (100+40)/(100+10) = 1.2727 > 1.2
    payload, _n, bundle, _r = _run(
        tmp_path, _config(tmp_path),
        verification=_verification(100, 10, 40))
    bias = payload["bias_by_lead"]
    assert bias["threshold_mmh"] == 5.0
    assert bias["limit"] == 1.2
    assert bias["by_lead"]["60"]["bias"] == 1.2727
    assert bias["warning"] is True
    assert bias["warning_lead_min"] == 60
    assert any("bias@+60" in w and "1.273" in w for w in bundle.warnings)


def test_bias_monitor_does_not_warn_below_limit(tmp_path):
    # (100+10)/(100+20) = 0.9167 < 1.2
    payload, _n, bundle, _r = _run(
        tmp_path, _config(tmp_path),
        verification=_verification(100, 20, 10))
    bias = payload["bias_by_lead"]
    assert bias["by_lead"]["60"]["bias"] == 0.9167
    assert bias["warning"] is False
    assert not any("bias@+60" in w for w in bundle.warnings)


def test_bias_monitor_without_series_is_null_and_no_warning(tmp_path):
    payload, _n, bundle, _r = _run(
        tmp_path, _config(tmp_path), verification={"status": "not_evaluated"})
    bias = payload["bias_by_lead"]
    assert bias["null_reason"] == "verification_series_missing"
    assert bias["warning"] is False
    assert bias["by_lead"]["60"]["bias"] is None
    assert not any("bias@+60" in w for w in bundle.warnings)
