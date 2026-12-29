# -*- coding: utf-8 -*-
"""Test unitari del pre-render layer mare (scripts/marine/build_marine_layers.py):
bbox Web Mercator, URL GetMap WMS, nomi file, conversione PNG->WebP lossless,
hash d'ingresso (NO-OP), manifest, retry/errori, main senza rete.

Tutti i casi sono SINTETICI: nessuna rete reale (http_get e' monkeypatchato).
Il contratto sui file reali (data/mare, data/latest/marine_layers.json) sta
in test_marine_data_contract.py.
"""
import io
import json
import os
import sys
import urllib.parse

import pytest
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "marine"))

import build_marine_layers as BL  # noqa: E402


def _png_rgba(w=64, h=48, transparent=True):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0) if transparent else (10, 20, 30, 255))
    px = im.load()
    colors = [(31, 119, 180, 255), (255, 127, 14, 255), (44, 160, 44, 255), (214, 39, 40, 255)]
    for y in range(h):
        for x in range(w):
            if (x + y) % 5 == 0:
                continue  # lascia zone trasparenti (maschera mare)
            px[x, y] = colors[(x // 8 + y // 6) % len(colors)]
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue(), im


def _png_palette(w=32, h=24):
    im = Image.new("P", (w, h), 0)
    pal = [0, 0, 0, 0, 31, 119, 180, 255, 255, 127, 14, 255, 44, 160, 44, 255]
    im.putpalette(pal + [0] * (768 - len(pal)))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = (x // 4 + y // 4) % 4
    buf = io.BytesIO()
    im.save(buf, format="PNG", transparency=0)
    return buf.getvalue()


def _caps_xml(times_by_layer):
    parts = []
    for name, times in times_by_layer.items():
        parts.append(
            "<Layer queryable='1'><Name>%s</Name><Title>%s</Title>"
            "<CRS>EPSG:4326</CRS><Dimension name='time' units='ISO8601'>%s</Dimension></Layer>"
            % (name, name, ",".join(times)))
    return ("<?xml version='1.0' encoding='UTF-8'?>"
            "<WMS_Capabilities xmlns='http://www.opengis.net/wms' version='1.3.0'>"
            "<Capability><Layer>%s</Layer></Capability></WMS_Capabilities>" % "".join(parts)).encode("utf-8")


# --------------------------------------------------------------------------- bbox / size
def test_bbox_3857_and_size():
    b = BL.bbox_3857(BL.BBOX_GEO)
    assert len(b) == 4
    assert b[0] == pytest.approx(667916.94, abs=1.0)      # lon 6
    assert b[2] == pytest.approx(2170730.5, abs=1.0)      # lon 19.5
    assert b[1] == pytest.approx(BL.mercator_y(35.0))
    assert b[3] == pytest.approx(BL.mercator_y(47.0))
    assert b[0] < b[2] and b[1] < b[3]
    w, h = BL.size_for_bbox(BL.BBOX_GEO, 1024)
    assert (w, h) == (1024, 1212)
    # aspetto coerente: h/w = (maxy-miny)/(maxx-minx)
    assert h / w == pytest.approx((b[3] - b[1]) / (b[2] - b[0]), rel=0.002)


def test_getmap_url_params():
    url = BL.getmap_url(BL.GETMAP_URL, "ww3_hs-hs", "2026-12-29T12:00:00.000Z",
                        BL.BBOX_GEO, 1024, 1212)
    assert url.startswith("https://maps.mistralportal.it/wms?")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query, keep_blank_values=True)
    assert q["SERVICE"] == ["WMS"] and q["VERSION"] == ["1.3.0"] and q["REQUEST"] == ["GetMap"]
    assert q["LAYERS"] == ["ww3_hs-hs"] and q["STYLES"] == [""]
    assert q["CRS"] == ["EPSG:3857"]
    assert q["WIDTH"] == ["1024"] and q["HEIGHT"] == ["1212"]
    assert q["FORMAT"] == ["image/png"] and q["TRANSPARENT"] == ["TRUE"]
    assert q["TIME"] == ["2026-12-29T12:00:00.000Z"]   # TIME esatto, mai omesso
    bb = [float(x) for x in q["BBOX"][0].split(",")]
    assert len(bb) == 4 and bb == pytest.approx(BL.bbox_3857(BL.BBOX_GEO), abs=0.01)


def test_step_token_and_relpath():
    assert BL.step_token("2026-12-29T12:00:00.000Z") == "20261229T1200Z"
    assert BL.step_token("2027-01-01T00:00:00Z") == "20270101T0000Z"
    assert BL.step_relpath("ww3_hs", "2026-12-29T12:00:00.000Z") == "layers/ww3_hs/20261229T1200Z.webp"
    assert BL.step_relpath("shyfem_ecmwf_wl", "2027-01-01T00:00:00.000Z") == \
        "layers/shyfem_ecmwf_wl/20270101T0000Z.webp"


# --------------------------------------------------------------------------- PNG -> WebP
def test_convert_png_to_webp_lossless_rgba():
    png, im = _png_rgba()
    webp = BL.convert_png_to_webp(png, expected_size=(64, 48), verify=True)
    assert webp[:4] == b"RIFF" and webp[8:12] == b"WEBP"
    back = Image.open(io.BytesIO(webp))
    assert back.format == "WEBP" and back.size == (64, 48)
    assert back.convert("RGBA").tobytes() == im.tobytes()
    # il PNG sintetico e' grande, il WebP lossless deve essere piu' piccolo
    assert len(webp) < len(png)


def test_convert_png_palette_with_transparency():
    png = _png_palette()
    ref = Image.open(io.BytesIO(png)).convert("RGBA")
    webp = BL.convert_png_to_webp(png, expected_size=(32, 24), verify=True)
    back = Image.open(io.BytesIO(webp)).convert("RGBA")
    assert back.size == ref.size and back.tobytes() == ref.tobytes()


def test_convert_wrong_size_and_non_png_raise():
    png, _ = _png_rgba()
    with pytest.raises(ValueError):
        BL.convert_png_to_webp(png, expected_size=(1024, 1212), verify=False)
    with pytest.raises(Exception):
        BL.convert_png_to_webp(b"non un png", verify=False)


# --------------------------------------------------------------------------- plan / hash / manifest
def test_plan_layers_and_input_hash():
    t = ["2026-12-29T12:00:00.000Z", "2026-12-29T13:00:00.000Z"]
    caps = {"ww3_hs-hs": {"times": t, "title": "x", "bbox": None},
            "ww3_t01-t01": {"times": t, "title": "x", "bbox": None}}
    plan = BL.plan_layers(caps)
    ids = [(d["id"], len(ts)) for d, ts in plan]
    assert ids == [("ww3_hs", 2), ("ww3_t01", 2), ("shyfem_ecmwf_wl", 0)]
    h1 = BL.compute_input_hash(plan[:2], BL.BBOX_GEO, 1024, 1212)
    assert h1 == BL.compute_input_hash(plan[:2], BL.BBOX_GEO, 1024, 1212)
    t2 = ["2026-12-29T12:00:00.000Z", "2026-12-29T14:00:00.000Z"]
    plan2 = BL.plan_layers({"ww3_hs-hs": {"times": t2}, "ww3_t01-t01": {"times": t2}})[:2]
    assert BL.compute_input_hash(plan2, BL.BBOX_GEO, 1024, 1212) != h1
    assert BL.compute_input_hash(plan[:2], [6.0, 35.0, 19.5, 46.0], 1024, 1212) != h1
    assert BL.compute_input_hash(plan[:2], BL.BBOX_GEO, 1024, 1024) != h1
    # solo -> filtro sui layer richiesti
    only = BL.plan_layers(caps, only=["ww3_t01"])
    assert [d["id"] for d, _ in only] == ["ww3_t01"]


def test_build_manifest_structure():
    steps = [
        {"t": "2026-12-29T12:00:00.000Z", "f": "layers/ww3_hs/20261229T1200Z.webp", "b": 10000},
        {"t": "2026-12-29T13:00:00.000Z", "f": "layers/ww3_hs/20261229T1300Z.webp", "b": 11000},
    ]
    layers_out = [{
        "id": "ww3_hs", "name": "ww3_hs-hs", "group": "ww3", "model": "WW3 MEDITA",
        "variable": "hs", "unit": "m", "label": "Altezza significativa dell'onda (Hs)",
        "forcing": None, "expected_count": 3, "steps": steps,
        "missing": ["2026-12-29T14:00:00.000Z"],
    }]
    m = BL.build_manifest("2026-12-29T15:00:00Z", "abc123", BL.BBOX_GEO, 1024, 1212,
                          layers_out, {"ww3": {"status": "ready"}}, {"seconds_total": 12.5})
    assert m["schema"] == "meteorisk.marine_layers/1"
    assert m["wms_url"] == "https://maps.mistralportal.it/wms"
    assert m["wms_version"] == "1.3.0"
    assert m["projection"] == "EPSG:3857 (Web Mercator)"
    assert m["bbox"] == [6.0, 35.0, 19.5, 47.0]
    assert m["leaflet_bounds"] == [[35.0, 6.0], [47.0, 19.5]]
    assert m["width"] == 1024 and m["height"] == 1212
    assert m["format"] == "image/webp" and m["source_format"] == "image/png"
    assert m["base_path"] == "data/mare/"
    assert "CC BY 4.0" in m["license"] and "Agenzia ItaliaMeteo" in m["attribution"]
    assert "lossless" in m["license_note"].lower()
    assert m["total_steps"] == 2 and m["total_bytes"] == 21000
    l = m["layers"][0]
    assert l["count"] == 2 and l["expected_count"] == 3 and l["complete"] is False
    assert l["missing"] == ["2026-12-29T14:00:00.000Z"]
    assert l["start"] == "2026-12-29T12:00:00.000Z" and l["end"] == "2026-12-29T13:00:00.000Z"
    assert l["steps"][0]["f"] == "data/mare/layers/ww3_hs/20261229T1200Z.webp"
    assert l["steps"][0]["b"] == 10000
    assert m["status"]["ww3"]["status"] == "ready"
    # manifest leggero
    raw = json.dumps(m).encode("utf-8")
    assert len(raw) < 4000


# --------------------------------------------------------------------------- fetch/convert per passo
def test_fetch_convert_one_ok_and_file(tmp_path):
    png, _ = _png_rgba(32, 24)
    webp = BL.convert_png_to_webp(png, expected_size=(32, 24), verify=True)
    calls = []

    def fake(layer, t):
        calls.append((layer, t))
        return png, webp

    out = str(tmp_path)
    t_iso, nb, secs, err = BL._fetch_convert_one(
        "http://x", BL.LAYER_DEFS[0], "2026-12-29T12:00:00.000Z", BL.BBOX_GEO, 32, 24,
        out, 5, 2, fetch_convert_fn=fake)
    assert err is None and nb == len(webp) and len(calls) == 1
    dest = os.path.join(out, "layers", "ww3_hs", "20261229T1200Z.webp")
    assert os.path.exists(dest) and open(dest, "rb").read() == webp


def test_fetch_convert_one_retry_then_error(tmp_path, monkeypatch):
    monkeypatch.setattr(BL.time, "sleep", lambda s: None)
    png, _ = _png_rgba(32, 24)
    webp = BL.convert_png_to_webp(png, expected_size=(32, 24), verify=False)
    state = {"n": 0}

    def flaky(layer, t):
        state["n"] += 1
        if state["n"] == 1:
            raise OSError("rete instabile")
        return png, webp

    r = BL._fetch_convert_one("http://x", BL.LAYER_DEFS[0], "2026-12-29T12:00:00.000Z",
                              BL.BBOX_GEO, 32, 24, str(tmp_path), 5, 2, fetch_convert_fn=flaky)
    assert r[3] is None and r[1] == len(webp) and state["n"] == 2

    def boom(layer, t):
        raise RuntimeError("sempre giu")

    r2 = BL._fetch_convert_one("http://x", BL.LAYER_DEFS[0], "2026-12-29T13:00:00.000Z",
                               BL.BBOX_GEO, 32, 24, str(tmp_path / "b"), 5, 2, fetch_convert_fn=boom)
    assert r2[1] is None and "sempre giu" in r2[3]
    assert not os.path.exists(str(tmp_path / "b" / "layers"))


# --------------------------------------------------------------------------- main: errori e NO-OP
def test_main_capabilities_error_writes_nothing(tmp_path, monkeypatch):
    def boom(url, timeout=60, accept="*/*"):
        raise OSError("rete giu")
    monkeypatch.setattr(BL, "http_get", boom)
    man = tmp_path / "marine_layers.json"
    rc = BL.main(["--out-dir", str(tmp_path / "mare"), "--manifest-out", str(man)])
    assert rc == 2 and not man.exists() and not (tmp_path / "mare").exists()


def test_main_primary_layer_missing_returns_2(tmp_path, monkeypatch):
    xml = _caps_xml({"ww3_t01-t01": ["2026-12-29T12:00:00.000Z"]})
    monkeypatch.setattr(BL, "http_get", lambda url, timeout=60, accept="*/*": xml)
    man = tmp_path / "marine_layers.json"
    rc = BL.main(["--out-dir", str(tmp_path / "mare"), "--manifest-out", str(man)])
    assert rc == 2 and not man.exists()


def test_main_noop_does_not_download(tmp_path, monkeypatch):
    t = ["2026-12-29T12:00:00.000Z", "2026-12-29T13:00:00.000Z"]
    xml = _caps_xml({"ww3_hs-hs": t})
    plan = BL.plan_layers({"ww3_hs-hs": {"times": t}}, only=["ww3_hs"])
    ih = BL.compute_input_hash(plan, BL.BBOX_GEO, 1024, 1212)
    existing = {
        "schema": "meteorisk.marine_layers/1", "input_hash": ih, "bbox": BL.BBOX_GEO,
        "width": 1024, "height": 1212, "total_steps": 2, "total_bytes": 20000,
        "layers": [{"id": "ww3_hs", "steps": [{"t": t[0], "f": "data/mare/x.webp", "b": 1}]}],
    }
    man = tmp_path / "marine_layers.json"
    man.write_text(json.dumps(existing), encoding="utf-8")
    calls = []

    def http_get(url, timeout=60, accept="*/*"):
        calls.append(url)
        if "GetCapabilities" in url:
            return xml
        raise AssertionError("GetMap non deve essere chiamato in NO-OP: %s" % url)

    monkeypatch.setattr(BL, "http_get", http_get)
    st = tmp_path / "status.json"
    rc = BL.main(["--out-dir", str(tmp_path / "mare"), "--manifest-out", str(man),
                  "--existing-manifest", str(man), "--layers", "ww3_hs", "--status-out", str(st)])
    assert rc == 0
    assert len(calls) == 1
    assert json.loads(st.read_text(encoding="utf-8"))["noop"] is True
    assert not (tmp_path / "mare").exists()
    # il manifest esistente non e' stato riscritto
    assert json.loads(man.read_text(encoding="utf-8"))["input_hash"] == ih
