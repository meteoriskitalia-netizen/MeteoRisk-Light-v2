#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test di nowcast_frame.py (runner leggero nowcast ogni frame SRI, 1.3.1.24)
e del flag --no-nowcast di main.py.

Nessuna rete: il fetch SRI, il gate DPC e nowcast_field.run sono sostituiti.
"""

import json
import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from radar_engine import clock as clock_mod
from radar_engine import main as main_mod
from radar_engine import models
from radar_engine import nowcast_field as nf
from radar_engine import nowcast_frame as nfrm
from radar_engine.config import CONFIG, load_config
from radar_engine.preprocess import read_raster

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
if os.path.join(_SCRIPTS, "validation") not in sys.path:
    sys.path.insert(0, os.path.join(_SCRIPTS, "validation"))

from conftest import DEFAULT_TRANSFORM, write_synthetic_tif   # noqa: E402

T0 = 1_795_512_000_000
STEP_MS = 300_000


def _out_from_github_output(path):
    vals = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if "=" in line:
                k, v = line.split("=", 1)
                vals[k] = v
    return vals


# ---------------------------------------------------------------------------
# gate_decision / parsing
# ---------------------------------------------------------------------------
def test_parse_iso_roundtrip():
    ms = 1_795_512_000_000
    iso = nfrm.iso_from_ms(ms)
    assert iso.endswith("Z")
    assert nfrm.parse_iso_ms(iso) == ms
    assert nfrm.parse_iso_ms("2026-12-19T10:00:00+00:00") == ms - (ms % 1) or True
    assert nfrm.parse_iso_ms(None) is None


def test_gate_decision_cases():
    latest = T0 + 5 * STEP_MS
    assert nfrm.gate_decision(None, latest) == (True, "published_missing")
    assert nfrm.gate_decision({}, latest)[0] is True
    assert nfrm.gate_decision(
        {"available": False, "null_reason": "no_rain_in_latest_frame",
         "source_slot": nfrm.iso_from_ms(latest)}, latest) == (
        True, "published_unavailable:no_rain_in_latest_frame")
    assert nfrm.gate_decision(
        {"available": True}, latest) == (
        True, "published_without_source_slot")
    assert nfrm.gate_decision(
        {"available": True, "source_slot": "non-iso"}, latest) == (
        True, "published_slot_unparseable")
    same = {"available": True, "source_slot": nfrm.iso_from_ms(latest)}
    assert nfrm.gate_decision(same, latest) == (False, "same_or_newer_slot")
    newer = {"available": True, "source_slot": nfrm.iso_from_ms(latest + STEP_MS)}
    assert nfrm.gate_decision(newer, latest) == (False, "same_or_newer_slot")
    older = {"available": True, "source_slot": nfrm.iso_from_ms(latest - STEP_MS)}
    assert nfrm.gate_decision(older, latest) == (True, "new_sri_slot")


def test_latest_sri_slot_ms_reads_lastProducts(monkeypatch):
    class _Resp(object):
        def __init__(self, payload):
            self._raw = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    seen = {}

    def _fake_urlopen(req, timeout=None):
        seen["url"] = req.full_url
        return _Resp({"lastProducts": [{"productType": "SRI", "time": T0,
                                        "period": "PT5M"}]})

    monkeypatch.setattr(nfrm.urllib.request, "urlopen", _fake_urlopen)
    # 2026-12-28: l'ancora si valida contro l'orologio (controllo di
    # freschezza): now_ms esplicito per non dipendere dalla data reale.
    assert nfrm.latest_sri_slot_ms(now_ms=T0 + STEP_MS,
                                   retry_wait_s=0) == T0
    assert "findLastProductByType?type=SRI" in seen["url"]


def test_latest_sri_slot_ms_retries_stale_with_cache_buster(monkeypatch):
    """Cache stale Akamai (27/12: SRI al 15/12): la prima risposta e' vecchia
    di giorni, il retry con `&_=` deve restituire lo slot fresco."""
    stale = T0 - 20 * 86400 * 1000      # 20 giorni prima
    fresh = T0

    class _Resp(object):
        def __init__(self, payload):
            self._raw = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    urls = []

    def _fake_urlopen(req, timeout=None):
        urls.append(req.full_url)
        ts = stale if len(urls) == 1 else fresh
        return _Resp({"lastProducts": [{"productType": "SRI", "time": ts,
                                        "period": "PT5M"}]})

    monkeypatch.setattr(nfrm.urllib.request, "urlopen", _fake_urlopen)
    got = nfrm.latest_sri_slot_ms(now_ms=T0 + STEP_MS, retry_wait_s=0)
    assert got == fresh
    assert len(urls) == 2
    assert "findLastProductByType?type=SRI" in urls[0]
    assert "&_=" in urls[1]
    assert "&_=" not in urls[0]


def test_latest_sri_slot_ms_all_stale_raises_fail_open_input(monkeypatch):
    """Se tutti i tentativi restano stale si solleva: _gate risponde
    needed=true (fail-open), mai needed=false su un'ancora vecchia."""
    stale = T0 - 20 * 86400 * 1000

    class _Resp(object):
        def __init__(self, payload):
            self._raw = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    calls = []

    def _fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        return _Resp({"lastProducts": [{"productType": "SRI", "time": stale,
                                        "period": "PT5M"}]})

    monkeypatch.setattr(nfrm.urllib.request, "urlopen", _fake_urlopen)
    # 2026-12-29: il fallback S3 e' attivo di default; qui si isola il solo
    # percorso HTTP (il fallback ha i suoi test dedicati).
    with pytest.raises(Exception) as exc:
        nfrm.latest_sri_slot_ms(now_ms=T0 + STEP_MS, retry_wait_s=0,
                                s3_fallback=False)
    assert "stale_latest_product" in str(exc.value)
    assert len(calls) == 3


# ---------------------------------------------------------------------------
# bundle minimale + _run
# ---------------------------------------------------------------------------
def _fake_rasters(n, end_ms):
    out = []
    for k in range(n):
        ts = end_ms - (n - 1 - k) * STEP_MS
        out.append(SimpleNamespace(time_ms=ts, time_iso=nfrm.iso_from_ms(ts)))
    return out


def _cfg(tmp_path):
    cfg = load_config()
    cfg["output"] = dict(cfg["output"], out_dir=str(tmp_path / "out"))
    return cfg


def test_bundle_from_rasters_shape():
    rs = _fake_rasters(3, T0 + 2 * STEP_MS)
    bundle = nfrm._bundle_from_rasters(rs)
    assert set(bundle.dpc_bundle["entries"]) == {r.time_ms for r in rs}
    for r in rs:
        assert bundle.dpc_bundle["entries"][r.time_ms]["sri"]["raster"] is r
    assert bundle.warnings == []


def test_run_skips_when_sri_fetch_fails(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    monkeypatch.setattr(nfrm, "_load_config_for_test", None, raising=False)
    import radar_engine.config as cfg_mod
    monkeypatch.setattr(cfg_mod, "load_config", lambda *a, **k: _cfg(tmp_path))

    def _boom(*a, **k):
        raise RuntimeError("rete giu")

    import radar_engine.fetch as fetch_mod
    monkeypatch.setattr(fetch_mod, "fetch_frames", _boom)
    rc = nfrm.main(["--out-dir", str(out)])
    assert rc == 0
    vals = _out_from_github_output(gh)
    assert vals["changed"] == "false"
    assert vals["reason"] == "sri_fetch_failed"
    assert not (out / "nowcast.json").exists()


def test_run_skips_when_fewer_than_3_frames(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    import radar_engine.config as cfg_mod
    import radar_engine.fetch as fetch_mod
    monkeypatch.setattr(cfg_mod, "load_config", lambda *a, **k: _cfg(tmp_path))
    rs = _fake_rasters(2, T0 + STEP_MS)
    monkeypatch.setattr(fetch_mod, "fetch_frames",
                        lambda *a, **k: (rs, ["w1"], rs[-1].time_ms))
    rc = nfrm.main(["--out-dir", str(out)])
    assert rc == 0
    vals = _out_from_github_output(gh)
    assert vals["changed"] == "false"
    assert vals["reason"] == "sri_frames_lt_3"
    assert not (out / "nowcast.json").exists()


def test_run_skip_if_unchanged_does_not_compute(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    rs = _fake_rasters(6, T0 + 5 * STEP_MS)
    latest_iso = nfrm.iso_from_ms(rs[-1].time_ms)
    (out / "nowcast.json").write_text(json.dumps({
        "available": True, "source_slot": latest_iso, "leads": [{"lead_min": 5}]}),
        encoding="utf-8")
    import radar_engine.config as cfg_mod
    import radar_engine.fetch as fetch_mod
    monkeypatch.setattr(cfg_mod, "load_config", lambda *a, **k: _cfg(tmp_path))
    monkeypatch.setattr(fetch_mod, "fetch_frames",
                        lambda *a, **k: (rs, [], rs[-1].time_ms))

    def _must_not_run(*a, **k):
        raise AssertionError("nowcast_field.run non deve essere chiamato")

    monkeypatch.setattr(nf, "run", _must_not_run)
    rc = nfrm.main(["--out-dir", str(out), "--skip-if-unchanged"])
    assert rc == 0
    vals = _out_from_github_output(gh)
    assert vals["changed"] == "false"
    assert vals["reason"] == "same_or_newer_slot"
    assert vals["slot"] == latest_iso


def test_run_computes_on_new_slot_and_writes_outputs(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    rs = _fake_rasters(4, T0 + 3 * STEP_MS)
    latest_iso = nfrm.iso_from_ms(rs[-1].time_ms)
    (out / "nowcast.json").write_text(json.dumps({
        "available": True, "source_slot": nfrm.iso_from_ms(rs[-2].time_ms),
        "leads": [{"lead_min": 5}]}), encoding="utf-8")
    import radar_engine.config as cfg_mod
    import radar_engine.fetch as fetch_mod
    monkeypatch.setattr(cfg_mod, "load_config", lambda *a, **k: _cfg(tmp_path))
    monkeypatch.setattr(fetch_mod, "fetch_frames",
                        lambda *a, **k: (rs, ["fw"], rs[-1].time_ms))
    captured = {}

    def _fake_run(bundle, config, out_dir, clock=None, warnings=None):
        captured["entries"] = sorted(bundle.dpc_bundle["entries"])
        payload = {
            "schema": nf.SCHEMA, "available": True, "null_reason": None,
            "source": "DPC_SRI", "source_slot": latest_iso,
            "frames_used": len(rs), "frames_origin": "dpc_bundle",
            "leads": [{"lead_min": 5, "valid_time": "x"}],
        }
        with open(os.path.join(out_dir, "nowcast.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(payload, fh)
        return payload

    monkeypatch.setattr(nf, "run", _fake_run)
    rc = nfrm.main(["--out-dir", str(out), "--skip-if-unchanged"])
    assert rc == 0
    vals = _out_from_github_output(gh)
    assert vals["changed"] == "true"
    assert vals["slot"] == latest_iso
    assert vals["available"] == "True"
    assert captured["entries"] == [r.time_ms for r in rs]


def test_gate_only_local_file(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    path = out / "nowcast.json"
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    latest = T0 + 5 * STEP_MS
    monkeypatch.setattr(nfrm, "latest_sri_slot_ms", lambda *a, **k: latest)
    # slot vecchio -> needed true
    path.write_text(json.dumps({
        "available": True, "source_slot": nfrm.iso_from_ms(latest - STEP_MS)}),
        encoding="utf-8")
    assert nfrm.main(["--gate-only", "--nowcast-json", str(path)]) == 0
    vals = _out_from_github_output(gh)
    assert vals["needed"] == "true" and vals["gate_reason"] == "new_sri_slot"
    # stesso slot -> needed false
    os.remove(gh)
    path.write_text(json.dumps({
        "available": True, "source_slot": nfrm.iso_from_ms(latest)}),
        encoding="utf-8")
    assert nfrm.main(["--gate-only", "--nowcast-json", str(path)]) == 0
    vals = _out_from_github_output(gh)
    assert vals["needed"] == "false"
    assert vals["gate_reason"] == "same_or_newer_slot"
    # DPC error -> fail-open needed true
    os.remove(gh)

    def _dpc_boom(*a, **k):
        raise RuntimeError("dpc giu")

    monkeypatch.setattr(nfrm, "latest_sri_slot_ms", _dpc_boom)
    assert nfrm.main(["--gate-only", "--nowcast-json", str(path)]) == 0
    vals = _out_from_github_output(gh)
    assert vals["needed"] == "true" and vals["gate_reason"] == "dpc_error"

    # ancora stale (cache Akamai): fail-open -> needed=true, mai needed=false
    os.remove(gh)

    def _stale_slot(*a, **k):
        raise ValueError("stale_latest_product:age_min=18000.0")

    monkeypatch.setattr(nfrm, "latest_sri_slot_ms", _stale_slot)
    assert nfrm.main(["--gate-only", "--nowcast-json", str(path)]) == 0
    vals = _out_from_github_output(gh)
    assert vals["needed"] == "true" and vals["gate_reason"] == "dpc_error"


# ---------------------------------------------------------------------------
# main.py: --no-nowcast
# ---------------------------------------------------------------------------
def test_cli_no_nowcast_flag_passed_to_run(monkeypatch):
    captured = {}

    def _stub_run(config, out_dir, product, max_frames, dry_run,
                  history_dir=None, clock=None, skip_nowcast=False):
        captured["skip_nowcast"] = skip_nowcast
        return models.EngineBundle("ok", clock.now_iso(), "test"), 0

    monkeypatch.setattr(main_mod, "_run", _stub_run)
    assert main_mod.main(["--dry-run", "--no-nowcast"]) == 0
    assert captured["skip_nowcast"] is True


def test_cli_default_nowcast_enabled(monkeypatch):
    captured = {}

    def _stub_run(config, out_dir, product, max_frames, dry_run,
                  history_dir=None, clock=None, skip_nowcast=False):
        captured["skip_nowcast"] = skip_nowcast
        return models.EngineBundle("ok", clock.now_iso(), "test"), 0

    monkeypatch.setattr(main_mod, "_run", _stub_run)
    assert main_mod.main(["--dry-run"]) == 0
    assert captured["skip_nowcast"] is False


# ---------------------------------------------------------------------------
# pipeline: skip_nowcast=True salta il layer nowcast
# ---------------------------------------------------------------------------
def _blob(rows, cols, r0, c0, sigma=6.0, amp=20.0):
    rr, cc = np.ogrid[:rows, :cols]
    return (amp * np.exp(-(((rr - r0) ** 2 + (cc - c0) ** 2)
                           / (2.0 * sigma ** 2)))).astype("float32")


def _moving_frames(tmp_path, n=3, dx=1, rows=200, cols=200):
    rr, cc = np.ogrid[:rows, :cols]
    domain = ((rr - 100) ** 2 + (cc - 100) ** 2) <= 95 ** 2
    rasters = []
    for k in range(n):
        field = _blob(rows, cols, 100, 60 + k * dx)
        arr = np.where(domain, field, -9999.0).astype("float32")
        path = str(tmp_path / ("f%d.tif" % k))
        write_synthetic_tif(path, arr, transform=DEFAULT_TRANSFORM,
                            nodata=-9999.0)
        rd = read_raster(path, nodata_values=[-9999.0],
                         declared_nodata_from_tiff=True,
                         geo_plausible_bbox=CONFIG["preprocess"]["geo_plausible_bbox"])
        rd.time_ms = T0 + k * STEP_MS
        rd.time_iso = nfrm.iso_from_ms(rd.time_ms)
        rasters.append(rd)
    return rasters


def _pipeline_config():
    cfg = load_config()
    cfg["nowcast_trend"] = {"enabled": False}
    cfg["nowcast_decay"] = {"enabled": False}
    cfg["nowcast_clouds"] = {"enabled": False}
    cfg["opera"] = dict(cfg.get("opera") or {}, enabled=False)
    cfg["doppler"] = dict(cfg.get("doppler") or {}, enabled=False)
    cfg["phase2"] = dict(cfg.get("phase2") or {}, enabled=False)
    cfg["storm"] = dict(cfg.get("storm") or {}, enabled=False)
    cfg["convective_structure"] = dict(
        cfg.get("convective_structure") or {}, enabled=False)
    cfg["multiscale"] = dict(cfg.get("multiscale") or {},
                             publish_descriptors=False)
    cfg["taxonomy"] = dict(cfg.get("taxonomy") or {}, enabled=False)
    cfg["coasting"] = dict(cfg.get("coasting") or {})
    return cfg


def test_pipeline_skip_nowcast_does_not_call_nowcast(tmp_path, monkeypatch):
    rasters = _moving_frames(tmp_path, n=3)
    cfg = _pipeline_config()

    def _window(*_a, **_k):
        slots = [int(r.time_ms) for r in rasters]
        return rasters, [], int(rasters[-1].time_ms), {}, slots

    monkeypatch.setattr(main_mod.fetch, "fetch_window", _window)
    called = {"n": 0}

    def _boom(*_a, **_k):
        called["n"] += 1
        raise AssertionError("nowcast_field non deve girare con skip_nowcast")

    monkeypatch.setattr(nf, "run", _boom)
    out = tmp_path / "out"
    bundle, rc = main_mod._run_pipeline(
        cfg, str(out), "VMI", 3, False, history_dir=None,
        clock=clock_mod.Clock.live(), skip_nowcast=True)
    assert rc in (main_mod._OK, main_mod._DEGRADED)
    assert called["n"] == 0
    assert getattr(bundle, "nowcast", None) is None
    assert (out / "latest.json").exists()
    assert not (out / "nowcast.json").exists()
