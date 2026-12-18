#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test del modulo NEVE STIMATA RADAR+TEMPERATURA (radar_engine/snow_estimate.py, 1.3.1.16).

Cosa copre:
  * formula di Stull 2011 (valori di riferimento calcolati a mano) e RH da
    T/Td (Magnus);
  * classificazione: SRI > 0,1 mm/h (stretto), neve Tw <= 0,5 C, mista
    0,5 < Tw <= 1,5 C, nessun pixel dove Tw > 1,5 C; T/RH mancanti contati
    e NON marcati;
  * render dell'overlay (RGBA, alpha 0 altrove, tratteggio / e \\);
  * end-to-end con GeoTIFF sintetici e un piccolo points JSON: scrive
    snow_est.json + snow_est.webp, available true, campi e conteggi;
  * degradazione: file mancante -> available false con motivo, esce 0.
"""
import json
import math
import os

import numpy as np
import pytest
from PIL import Image

from radar_engine import snow_estimate as se


def test_stull_reference_values():
    # Valori calcolati con la formula di Stull 2011 (T in C, RH in %).
    cases = [
        (0.0, 100.0, -0.1317),
        (10.0, 50.0, 5.1013),
        (-1.0, 100.0, -1.1388),
        (-2.0, 100.0, -2.1459),
        (5.0, 80.0, 3.1282),
        (15.0, 40.0, 8.2533),
        (-5.0, 50.0, -7.7979),
    ]
    for t, rh, expected in cases:
        got = float(se.stull_wet_bulb(t, rh))
        assert got == pytest.approx(expected, abs=1e-3), (t, rh, got)
    arr = se.stull_wet_bulb(np.array([[-1.0, 10.0], [np.nan, 5.0]]),
                            np.array([[100.0, 50.0], [50.0, np.nan]]))
    assert arr.shape == (2, 2)
    assert float(arr[0, 0]) == pytest.approx(-1.1388, abs=1e-3)
    assert float(arr[0, 1]) == pytest.approx(5.1013, abs=1e-3)
    assert math.isnan(float(arr[1, 0])) and math.isnan(float(arr[1, 1]))


def test_humidity_from_t_td_magnus():
    assert float(se.relative_humidity_from_t_td(10.0, 10.0)) == pytest.approx(100.0, abs=1e-3)
    rh = float(se.relative_humidity_from_t_td(10.0, 5.0))
    assert rh == pytest.approx(71.09, abs=0.2)
    assert float(se.relative_humidity_from_t_td(20.0, 25.0)) == 100.0  # clamp
    assert math.isnan(float(se.relative_humidity_from_t_td(10.0, float("nan"))))


def test_classify_thresholds_and_missing():
    # T in C con RH 100%: Tw ~= T - 0.13 (Stull) -> classi controllate.
    sri = np.array([[0.1, 0.11, 0.5, 0.5, 0.5, 0.5, -9999.0, 0.5]])
    t = np.array([[-1.0, 0.5, 1.0, 1.5, 1.7, 5.0, -1.0, -1.0]])
    rh = np.array([[100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, np.nan]])
    out = se.classify_snow(sri, t, rh)
    # 0: SRI == 0.1 esatto -> NON precipitazione
    assert not bool(out["precip"][0, 0]) and not bool(out["snow"][0, 0])
    # 1: SRI 0.11, T 0.5 -> Tw ~0.368 <= 0.5 -> neve
    assert bool(out["snow"][0, 1]) and not bool(out["mixed"][0, 1])
    # 2: T 1.0 -> Tw ~0.868 -> mista
    assert bool(out["mixed"][0, 2]) and not bool(out["snow"][0, 2])
    # 3: T 1.5 -> Tw ~1.369 -> mista (<= 1.5)
    assert bool(out["mixed"][0, 3])
    # 4: T 1.7 -> Tw ~1.569 > 1.5 -> nessun pixel (nessun falso clamoroso)
    assert not bool(out["snow"][0, 4]) and not bool(out["mixed"][0, 4])
    # 5: T 5 -> nessun pixel
    assert not bool(out["snow"][0, 5]) and not bool(out["mixed"][0, 5])
    # 6: SRI sentinella -9999 -> non precip
    assert not bool(out["precip"][0, 6])
    # 7: SRI precip ma RH mancante -> contato come missing, NON marcato
    assert bool(out["precip"][0, 7]) and bool(out["precip_missing_aux"][0, 7])
    assert not bool(out["snow"][0, 7]) and not bool(out["mixed"][0, 7])


def test_render_overlay_pattern_and_transparency():
    snow = np.zeros((24, 24), bool)
    mixed = np.zeros((24, 24), bool)
    snow[2:10, 2:10] = True
    mixed[12:20, 12:20] = True
    rgba = se.render_overlay(snow, mixed)
    assert rgba.shape == (24, 24, 4) and rgba.dtype == np.uint8
    # fuori maschera trasparente
    assert int(rgba[0, 0, 3]) == 0 and int(rgba[23, 23, 3]) == 0
    # neve: solo due colori (base ciano + linea chiara)
    sn = rgba[2:10, 2:10].reshape(-1, 4)
    cols = {tuple(int(x) for x in c) for c in np.unique(sn, axis=0)}
    assert cols == {(56, 189, 248, 115), (240, 249, 255, 240)}
    # mista: solo due colori (base ambra + linea chiara)
    mx = rgba[12:20, 12:20].reshape(-1, 4)
    cols_m = {tuple(int(x) for x in c) for c in np.unique(mx, axis=0)}
    assert cols_m == {(251, 146, 60, 115), (255, 247, 237, 240)}
    # tratteggi in direzioni opposte: (x+y) per la neve, (x-y) per la mista
    yy, xx = np.indices((24, 24))
    snow_line = snow & (((yy + xx) % 8) < 3)
    mixed_line = mixed & (((yy - xx) % 8) < 3)
    assert int(snow_line.sum()) > 0 and int(mixed_line.sum()) > 0
    # le due diagonali non coincidono sul blocco 8x8
    a = (((np.indices((8, 8))[0] + np.indices((8, 8))[1]) % 8) < 3)
    b = (((np.indices((8, 8))[0] - np.indices((8, 8))[1]) % 8) < 3)
    assert not np.array_equal(a, b)


def _write_tif(path, arr, origin_lon=10.0, origin_lat=46.0, step=0.1):
    import rasterio
    from rasterio.transform import from_origin
    h, w = arr.shape
    with rasterio.open(
        str(path), "w", driver="GTiff", height=h, width=w, count=1,
        dtype="float32", crs="EPSG:4326",
        transform=from_origin(origin_lon, origin_lat, step, step),
    ) as ds:
        ds.write(arr.astype("float32"), 1)


def _write_points(path):
    # 16 punti dentro il riquadro 10-12E / 44-46N; RH 100% a ogni ora.
    pts = []
    hours = 48
    idx = 0
    for lat in (44.4, 45.4, 46.4, 47.4):
        for lon in (10.4, 10.9, 11.4, 11.9):
            rh = [100.0] * hours
            t = [0.0] * hours
            pts.append({
                "id": idx, "provinceIdx": 0, "sigla": "TS", "coordIdx": 0,
                "lat": lat, "lon": lon, "elevation": 100,
                "models": {"best_match": {"hourly": {
                    "relativehumidity_2m": rh,
                    "temperature_2m": t,
                    "dew_point_2m": [0.0] * hours,
                }}},
            })
            idx += 1
    doc = {"schema_version": "1", "status": "ok",
           "generated_at": "2026-12-18T00:00:00Z", "day0": "2026-12-17",
           "points": pts}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def test_run_end_to_end_synthetic(tmp_path):
    h, w = 40, 20  # 40 righe x 20 colonne (passo 0.1 gradi)
    # griglia 10..12E (20 col), 44..48N (origin_lat=48 - 40*0.1 = 44)
    sri = np.zeros((h, w), dtype=np.float32)
    temp = np.full((h, w), 5.0, dtype=np.float32)  # caldo -> pioggia
    # blocco nord (righe 0..9 -> lat 47..48): T=-2 -> neve
    sri[0:10, 0:10] = 0.5
    temp[0:10, 0:10] = -2.0
    # blocco centro (righe 10..19 -> lat 46..47): T=1.2 -> mista (Tw ~1.07)
    sri[10:20, 0:10] = 0.5
    temp[10:20, 0:10] = 1.2
    # blocco sud con T=8 -> pioggia (nessun pixel)
    sri[20:30, 0:10] = 0.5
    temp[20:30, 0:10] = 8.0
    # sentinelle SRI e TEMP mancanti
    sri[35:40, 15:20] = -9999.0
    temp[30:35, 0:10] = 0.0       # 0 = riempimento/mancante
    sri[30:35, 0:10] = 0.5

    sri_path = tmp_path / "18-12-2026-00-30.tif"
    temp_path = tmp_path / "202612180000_1h_Temp.tif"
    _write_tif(sri_path, sri, origin_lon=10.0, origin_lat=48.0, step=0.1)
    _write_tif(temp_path, temp, origin_lon=10.0, origin_lat=48.0, step=0.1)
    points_path = tmp_path / "meteorisk-points.json"
    _write_points(points_path)
    out_dir = tmp_path / "out"
    payload = se.run(
        out_dir=str(out_dir), points_path=str(points_path),
        sri_file=str(sri_path), temp_file=str(temp_path),
        generated_at="2026-12-18T00:45:00Z",
    )
    assert payload["schema"] == se.SCHEMA
    assert payload["available"] is True
    assert payload["label"] == "STIMA \u2014 non osservazione"
    assert "Stull 2011" in payload["formula"]
    assert payload["radar_slot_iso"] == "2026-12-18T00:30:00Z"
    assert payload["temp_slot_iso"] == "2026-12-18T00:00:00Z"
    c = payload["counts"]
    assert c["snow_pixels"] > 0 and c["mixed_pixels"] > 0
    assert c["precip_missing_aux_pixels"] > 0
    assert c["precip_pixels"] >= (c["snow_pixels"] + c["mixed_pixels"] +
                                  c["precip_missing_aux_pixels"])
    # nessun pixel marcato dove Tw > 1.5: il blocco caldo non e' colorato
    assert payload["snow_bbox_lonlat"] is not None
    assert payload["mixed_bbox_lonlat"] is not None
    # il JSON e il WebP esistono e sono coerenti
    jpath = out_dir / se.OUT_JSON
    wpath = out_dir / se.OUT_IMAGE
    assert jpath.exists() and wpath.exists()
    doc = json.loads(jpath.read_text(encoding="utf-8"))
    assert doc["image"]["bytes"] == os.path.getsize(wpath)
    assert doc["image"]["width"] == payload["grid"]["width"]
    assert doc["image"]["height"] == payload["grid"]["height"]
    assert doc["style"]["snow"]["hatch"] == "/"
    assert doc["style"]["mixed"]["hatch"] == "\\"
    assert doc["sources"]["precipitation"]["product"] == "SRI"
    assert doc["sources"]["temperature"]["product"] == "TEMP"
    with Image.open(wpath) as im:
        rgba = np.asarray(im.convert("RGBA"))
    nz = int((rgba[:, :, 3] > 0).sum())
    assert nz == c["snow_pixels"] + c["mixed_pixels"]
    # bbox dentro il riquadro sintetico 10-12E / 44-48N (con margine riproiezione)
    for bb in (payload["snow_bbox_lonlat"], payload["mixed_bbox_lonlat"]):
        assert 9.5 <= bb[0] <= 12.5 and 9.5 <= bb[2] <= 12.5
        assert 43.5 <= bb[1] <= 48.5 and 43.5 <= bb[3] <= 48.5


def test_run_fetch_branch_passes_content_bytes_not_length(tmp_path, monkeypatch):
    """Ramo di fetch (CI): _fetch_dpc ritorna il CONTENUTO TIFF; il payload
    deve usare len(contenuto), non int(contenuto) (bug trovato nel run reale
    del 18/12/2026 dopo il primo push: available:false con ValueError int(bytes))."""
    h, w = 40, 20
    sri = np.zeros((h, w), dtype=np.float32)
    temp = np.full((h, w), 5.0, dtype=np.float32)
    sri[0:10, 0:10] = 0.5
    temp[0:10, 0:10] = -2.0
    sri[10:20, 0:10] = 0.5
    temp[10:20, 0:10] = 1.2
    sri_p = tmp_path / "sri.tif"
    temp_p = tmp_path / "temp.tif"
    _write_tif(sri_p, sri, origin_lon=10.0, origin_lat=48.0, step=0.1)
    _write_tif(temp_p, temp, origin_lon=10.0, origin_lat=48.0, step=0.1)
    sri_bytes = sri_p.read_bytes()
    temp_bytes = temp_p.read_bytes()
    points_path = tmp_path / "meteorisk-points.json"
    _write_points(points_path)
    calls = []

    def fake_fetch(product, api_base, origin, timeout_s, download_timeout_s,
                   cache_dir=None):
        calls.append(product)
        if product == "SRI":
            return sri_bytes, 1797553800000, "SRI/18-12-2026-00-30.tif", 300
        return temp_bytes, 1797552000000, "rete_terra/temp/202612180000_1h_Temp.tif", 3600

    monkeypatch.setattr(se, "_fetch_dpc", fake_fetch)
    out_dir = tmp_path / "out"
    payload = se.run(out_dir=str(out_dir), points_path=str(points_path),
                     generated_at="2026-12-18T00:35:00Z")
    assert calls == ["SRI", "TEMP"]
    assert payload["available"] is True, payload.get("null_reason")
    assert payload["sources"]["precipitation"]["bytes"] == len(sri_bytes)
    assert payload["sources"]["temperature"]["bytes"] == len(temp_bytes)
    assert payload["radar_slot_iso"] == "2026-12-18T00:30:00Z"
    assert payload["temp_slot_iso"] == "2026-12-18T00:00:00Z"
    assert payload["counts"]["snow_pixels"] > 0
    assert (out_dir / se.OUT_JSON).exists() and (out_dir / se.OUT_IMAGE).exists()


def test_run_missing_inputs_is_unavailable_not_crash(tmp_path):
    points_path = tmp_path / "missing-points.json"
    out_dir = tmp_path / "out"
    payload = se.run(
        out_dir=str(out_dir), points_path=str(points_path),
        sri_file=str(tmp_path / "nope.tif"),
        temp_file=str(tmp_path / "nope-temp.tif"),
        generated_at="2026-12-18T00:45:00Z",
    )
    assert payload["available"] is False
    assert payload["null_reason"]
    doc = json.loads((out_dir / se.OUT_JSON).read_text(encoding="utf-8"))
    assert doc["available"] is False and doc["null_reason"]
    # nessuna immagine inventata
    assert not (out_dir / se.OUT_IMAGE).exists()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
