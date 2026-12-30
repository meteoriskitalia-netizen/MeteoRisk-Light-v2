#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""1.3.2.37 (BUILD 300) - trattamento del nowcast: F1 HF neutro sulla massa,
F2 continuita' +60/+65 (blend lineare sm20->denso su [60, 80]), F3 Helmholtz
sm20 sigma 35 km (da 20), F5 fascia 0,3-0,5 alpha 70 (traccia leggera).
"""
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
    'PARAMETER["central_meridian",12.5],'
    'PARAMETER["scale_factor",1],'
    'PARAMETER["false_easting",0],'
    'PARAMETER["false_northing",0],'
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
        # due lobi con texture (HF) e moto differenziato (sinistra +1, destra +2)
        f1 = 18.0 * np.exp(-(((rr - 95) ** 2 + (cc - (55 + k)) ** 2)
                             / (2.0 * 5.0 ** 2)))
        f2 = 22.0 * np.exp(-(((rr - 105) ** 2 + (cc - (135 + 2 * k)) ** 2)
                             / (2.0 * 5.0 ** 2)))
        rr2, cc2 = np.mgrid[0:rows, 0:cols]
        tex = 1.0 + 0.25 * np.sin(cc2 * 0.9) * np.cos(rr2 * 0.7)
        field = np.clip((f1 + f2) * tex, 0.0, 100.0).astype(np.float32)
        out.append(_write_frame(tmp_path, "f%d.tif" % k, field, domain,
                                T0 + k * STEP_MS))
    return out


class _Bundle(object):
    def __init__(self, rasters):
        self.dpc_bundle = {"entries": {
            int(rd.time_ms): {"sri": {"raster": rd}} for rd in rasters}}
        self.warnings = []
        self._nowcast_verification = None


def _config(tmp_path, **over):
    cfg = load_config()
    cfg["output"] = dict(cfg["output"], out_dir=str(tmp_path / "out"))
    cfg["nowcast_trend"] = {"enabled": False}
    cfg["nowcast_decay"] = {"enabled": False}
    cfg["nowcast_clouds"] = {"enabled": False}
    cfg["nowcast_background"] = {"enabled": False}
    cfg["nowcast_cloudtype"] = {"enabled": False}
    cfg.setdefault("ensemble", {})["enabled"] = False
    cfg["nowcast_transport_coarse"] = 0
    # Test interni di F2/F3 sul blend oltre +60: lista esplicita e troncamento
    # off (la produzione 1.3.2.38 si ferma a +60, verificato in
    # test_nowcast_field.py).
    cfg["nowcast_truncation"] = {"enabled": False}
    cfg["nowcast_leads_min"] = [15, 30, 60, 65, 80, 90]
    for k, v in over.items():
        cfg[k] = v
    return cfg


def _run(tmp_path, cfg):
    rasters = _frames(tmp_path)
    bundle = _Bundle(rasters)
    payload, native = nf.compute(
        bundle, cfg, clock_mod.Clock.at_ms(T0 + 2 * STEP_MS),
        bundle.warnings)
    return payload, native, bundle, rasters


# ---------------------------------------------------------------------------
# F1 - HF neutro sulla massa
# ---------------------------------------------------------------------------
def test_restore_hf_is_mass_neutral():
    rows, cols = 120, 140
    rr, cc = np.mgrid[0:rows, 0:cols]
    domain = _disk(rows, cols, 60, 70, 55)
    field = (15.0 * np.exp(-(((rr - 60) ** 2 + (cc - 70) ** 2)
                             / (2.0 * 9.0 ** 2)))
             * (1.0 + 0.3 * np.sin(cc * 0.8))).astype(np.float32)
    field = np.where(domain, field, 0.0).astype(np.float32)
    cur_var, _ = nf.hf_stats(field, domain)
    assert cur_var is not None and cur_var > 0
    # riferimento HF dell'analisi piu' ricco del campo da ripristinare
    ref_var = 2.5 * cur_var
    pre = float(field[domain].sum())
    out, info = nf.restore_hf(field, ref_var, 30, domain)
    post = float(out[domain].sum())
    assert info["applied"] is True
    assert info["mass_neutral"] is True
    assert info["mass_before"] == pytest.approx(pre, rel=1e-6)
    assert info["mass_after"] == pytest.approx(post, rel=1e-6)
    assert abs(post / pre - 1.0) <= 0.005
    # la HF e' stata davvero ripristinata (non e' un no-op)
    assert info["lambda"] > 0
    assert info["hf_after"] > info["hf_before"]


def test_compute_hf_mass_ratio_is_one(tmp_path):
    cfg = _config(tmp_path, nowcast_hf_restore={
        "enabled": True, "sigma_px": 4.0, "level": 0.70,
        "growth_per_90min": 0.20})
    cfg["nowcast_transport_coarse"] = 3
    payload, native, _b, _r = _run(tmp_path, cfg)
    assert payload["available"] is True
    per = payload["hf_restore"]["per_lead"]
    applied = 0
    for lead in ("15", "30", "60"):
        info = per[lead]
        assert info["applied"] is True, (lead, info)
        assert info["mass_neutral"] is True
        assert abs(info["mass_after"] / info["mass_before"] - 1.0) <= 0.005
        applied += 1
    assert applied == 3
    # massa del campo post-HF = massa pre-HF (verifica diretta sul campo)
    dom = np.asarray(native["_domain"], bool)
    assert abs(float(native[30][dom].sum())
               / per["30"]["mass_before"] - 1.0) <= 0.005


# ---------------------------------------------------------------------------
# F2 - continuita' +60/+65: blend lineare sm20 -> denso su [60, 80]
# ---------------------------------------------------------------------------
def test_blend_metadata_and_defaults():
    assert nf.MOTION_SCALE_BLEND_LEADS == (60.0, 80.0)
    cfg = load_config()
    assert cfg["nowcast_motion_scale_blend_leads"] == [60.0, 80.0]
    assert cfg["nowcast_motion_scale_divergence_sigma_km"] == 35.0


def test_lead65_uses_the_linear_blend(tmp_path):
    cfg = _config(tmp_path, nowcast_hf_restore={"enabled": False})
    payload, native, _b, _r = _run(tmp_path, cfg)
    assert payload["available"] is True
    assert payload["motion_scale_blend_leads"] == [60.0, 80.0]
    assert payload["motion_scale_blend"] == "linear_sm20_to_dense"
    assert payload["motion_scale_leads"] == [15, 30, 60, 65]
    u_dense, v_dense = native["_motion"]
    u_scale, v_scale = native["_motion_scale"]
    scale = native["_mass_scale"]
    dom = np.asarray(native["_domain"], bool)
    # Il moto effettivo al +65 e' (sm20 + denso)/2: ricostruisci il campo
    # atteso dal frame osservato (stesso _warp del compute single).
    _warp = nf._warp
    obs = None
    for slot, by_name in _b.dpc_bundle["entries"].items():
        rd = by_name["sri"]["raster"]
        if int(slot) == max(int(k) for k in _b.dpc_bundle["entries"]):
            obs = np.where(np.asarray(rd.valid_mask, bool),
                           np.asarray(rd.data, np.float32), 0.0)
    assert obs is not None
    # a +65 il peso del denso e' (65-60)/(80-60) = 0,25
    u65 = (0.75 * u_scale + 0.25 * u_dense).astype(np.float32)
    v65 = (0.75 * v_scale + 0.25 * v_dense).astype(np.float32)
    steps = 65.0 / 5.0
    smp, inside = _warp(obs, -(u65 * np.float32(steps)),
                        -(v65 * np.float32(steps)), order=3)
    exp = np.where(inside & dom, smp, 0.0).astype(np.float32)
    if scale[65] != 1.0:
        exp = exp * np.float32(scale[65])
    assert np.allclose(exp, native[65], rtol=1e-5, atol=1e-4)
    # +80 e' il denso puro (peso 1)
    smp2, inside2 = _warp(obs, -(u_dense * np.float32(16.0)),
                          -(v_dense * np.float32(16.0)), order=3)
    exp80 = np.where(inside2 & dom, smp2, 0.0).astype(np.float32)
    if scale[80] != 1.0:
        exp80 = exp80 * np.float32(scale[80])
    assert np.allclose(exp80, native[80], rtol=1e-5, atol=1e-4)


def test_no_centroid_jump_at_65(tmp_path):
    """Con il blend il baricentro non salta a +65 piu' di 1,5x la mediana."""
    from scipy import ndimage as ndi
    cfg = _config(tmp_path, nowcast_hf_restore={"enabled": False})
    cfg["nowcast_leads_min"] = list(range(5, 91, 5))
    payload, native, _b, _r = _run(tmp_path, cfg)
    cents = []
    for L in range(5, 91, 5):
        f = np.asarray(native[L], np.float32)
        m = f >= 0.5
        if not m.any():
            continue
        ys, xs = np.nonzero(m)
        cents.append((L, float(ys.mean()), float(xs.mean())))
    jumps = []
    for i in range(1, len(cents)):
        L0, y0, x0 = cents[i - 1]
        L1, y1, x1 = cents[i]
        jumps.append((L0, L1, float(np.hypot(y1 - y0, x1 - x0))))
    vals = [j[2] for j in jumps]
    med = float(np.median(vals))
    j65 = [j[2] for j in jumps if j[0] == 60 and j[1] == 65][0]
    assert j65 <= 1.5 * med + 1e-6, (j65, med, jumps)


# ---------------------------------------------------------------------------
# F3 - Helmholtz sm20 sigma 35 km
# ---------------------------------------------------------------------------
def test_helmholtz_default_sigma_35_and_divergence_reduction():
    assert nf.MOTION_SCALE_DIVERGENCE_SIGMA_KM == 35.0
    rng = np.random.default_rng(11)
    rows = cols = 96
    u = rng.normal(0.0, 1.0, (rows, cols)).astype(np.float32)
    v = rng.normal(0.0, 1.0, (rows, cols)).astype(np.float32)
    out_u, out_v, info = nf.regularize_motion(u, v, 4.0)
    assert info["applied"] is True
    before = info["divergence_before"]["mean_abs"]
    after = info["divergence_after"]["mean_abs"]
    assert after < before
    assert info["divergence_reduction"] > 0.3


def test_payload_regularization_sigma_is_35(tmp_path):
    cfg = _config(tmp_path, nowcast_hf_restore={"enabled": False})
    payload, _n, _b, _r = _run(tmp_path, cfg)
    reg = payload["motion_scale_info"]["regularization"]
    assert reg["sigma_km"] == 35.0
    assert reg["applied"] is True
    # il moto denso resta a 100 km
    assert payload["motion_regularization"]["sigma_km"] == 100.0


# ---------------------------------------------------------------------------
# F5 - fascia 0,3-0,5 alpha 70
# ---------------------------------------------------------------------------
def test_veil_band_03_05_alpha_70():
    assert nf.ALPHA_FLOOR_MMH == 0.3
    assert nf.ALPHA_VEIL_MMH == 0.5
    assert nf.ALPHA_VEIL_ALPHA == 70
    assert nf.PALETTE[0] == (0.3, (0, 40, 80))
    px = nf._rgba(np.array([[0.29, 0.30, 0.49, 0.50, 1.0]],
                           dtype=np.float32))[0]
    assert int(px[0, 3]) == 0
    assert int(px[1, 3]) == 70 and list(px[1, :3]) == [0, 40, 80]
    assert int(px[2, 3]) == 70
    assert int(px[3, 3]) == 165 and list(px[3, :3]) == [0, 55, 100]
    assert int(px[4, 3]) == 235
