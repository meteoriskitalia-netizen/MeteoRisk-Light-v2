#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'ASSET della maschera di copertura (nowcast_field.py, 1.3.0.95).

Il difetto che questi test chiudono: il payload portava `domain_mask` come
STRINGA `latest_sri_valid_mask` e nessun file della maschera era pubblicato.
Qui si verifica il contratto nuovo:

  - `nf.run()` scrive `data/radar/nowcast_coverage_mask.png` sulla STESSA
    griglia EPSG:3857 dei WebP del nowcast;
  - il PNG e' 1-bit, polarita' dichiarata `white=covered`, <= 100 KB;
  - `payload["domain_mask"]` e' un OGGETTO con file/width/height/crs/bounds/
    slot/valid_fraction, non una stringa;
  - il ramo "nessuna pioggia" scrive la maschera LO STESSO (la copertura non
    dipende dalla pioggia);
  - senza raster la maschera e' `available:false` con un motivo, mai inventata.
"""

import os

import numpy as np
import pytest
from PIL import Image

from radar_engine import clock as clock_mod
from radar_engine import nowcast_field as nf

from test_nowcast_field import (
    STEP_MS,
    T0,
    _Bundle,
    _config,
    _disk_domain,
    _moving_frames,
    _write_frame,
)


def _run(tmp_path, rasters):
    bundle = _Bundle(rasters)
    out = tmp_path / "out"
    payload = nf.run(bundle, _config(tmp_path), str(out),
                     clock=clock_mod.Clock.at_ms(T0 + 2 * STEP_MS))
    return payload, out


def test_coverage_mask_png_and_payload(tmp_path):
    rasters, domain = _moving_frames(tmp_path, n=3, dx=1)
    payload, out = _run(tmp_path, rasters)
    assert payload["available"] is True

    dm = payload["domain_mask"]
    assert isinstance(dm, dict)
    assert dm["available"] is True
    assert dm["source"] == "latest_sri_valid_mask"
    assert dm["file"] == nf.COVERAGE_MASK_NAME
    assert dm["encoding"] == nf.COVERAGE_MASK_ENCODING
    assert dm["polarity"] == nf.COVERAGE_MASK_POLARITY
    assert dm["crs"] == "EPSG:3857"
    assert len(dm["bounds"]) == 4
    assert dm["slot"] == payload["source_slot"]
    assert dm["scale"] == 1
    assert dm["width"] == dm["grid_width"]
    assert dm["height"] == dm["grid_height"]
    assert dm["valid_pixels"] == int(round(dm["valid_fraction"] *
                                           dm["total_pixels"]))
    assert 0.0 < dm["valid_fraction"] < 1.0

    png = out / nf.COVERAGE_MASK_NAME
    assert png.exists()
    assert dm["bytes"] == os.path.getsize(str(png))
    assert dm["bytes"] <= nf.COVERAGE_MASK_MAX_BYTES
    assert dm["over_budget"] is False
    assert payload["output_bytes"]["coverage_mask"][nf.COVERAGE_MASK_NAME] == \
        dm["bytes"]

    with Image.open(png) as im:
        assert im.mode == "1"
        assert im.size == (dm["width"], dm["height"])
        px = np.asarray(im.convert("L"), dtype=np.uint8)
    # Il PNG e' la stessa rasterizzazione dichiarata in `valid_fraction`.
    assert float((px > 127).mean()) == pytest.approx(dm["valid_fraction"],
                                                     abs=1e-6)
    # Il disco del fixture e' coperto al centro e non lo e' agli angoli
    # (l'angolo del rettangolo EPSG:3857 e' fuori dal dominio a disco).
    assert bool(px[0, 0] > 127) is False
    assert bool(px[-1, -1] > 127) is False


def test_dry_latest_frame_still_publishes_mask(tmp_path):
    """La copertura del radar non dipende dalla pioggia: si scrive lo stesso."""
    domain = _disk_domain(200, 200, 100, 100, 95)
    rasters = []
    for k in range(3):
        field = np.zeros((200, 200), dtype="float32")
        rasters.append(_write_frame(tmp_path, "dry%d.tif" % k, field, domain,
                                    T0 + k * STEP_MS))
    payload, out = _run(tmp_path, rasters)
    assert payload["available"] is False
    assert payload["null_reason"] == "no_rain_in_latest_frame"
    dm = payload["domain_mask"]
    assert dm["available"] is True
    assert dm["file"] == nf.COVERAGE_MASK_NAME
    assert dm["slot"] == nf._iso(T0 + 2 * STEP_MS)
    assert (out / nf.COVERAGE_MASK_NAME).exists()


def test_mask_unavailable_without_raster(tmp_path):
    payload = nf._unavailable("sri_unavailable",
                              clock_mod.Clock.at_ms(T0))
    dm = payload["domain_mask"]
    assert isinstance(dm, dict)
    assert dm["available"] is False
    assert dm["source"] == "latest_sri_valid_mask"
    assert dm["null_reason"] == "sri_unavailable"


def test_mask_write_failure_is_declared(tmp_path, monkeypatch):
    """Se nessuna scala produce un PNG, NON si inventa una maschera."""
    rasters, _domain = _moving_frames(tmp_path, n=3, dx=1)
    bundle = _Bundle(rasters)
    # Nessuna scala disponibile: il writer non produce alcun file.
    monkeypatch.setattr(nf, "COVERAGE_MASK_SCALES", ())
    out = tmp_path / "out"
    payload = nf.run(bundle, _config(tmp_path), str(out),
                     clock=clock_mod.Clock.at_ms(T0 + 2 * STEP_MS))
    dm = payload["domain_mask"]
    assert dm["available"] is False
    assert dm["null_reason"] == "domain_mask_write_failed"
    assert not (out / nf.COVERAGE_MASK_NAME).exists()
