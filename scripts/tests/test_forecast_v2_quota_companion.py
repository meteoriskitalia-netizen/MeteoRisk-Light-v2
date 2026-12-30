# -*- coding: utf-8 -*-
"""QUOTA NEVE COMPANION: ncep_gfs013 prende i 5 campi di pressione da
ncep_gfs025 (stesso modello/run/valid_time, regrid BILINEARE 0.25 -> 0.117)
e li scrive come child extra del proprio frame `.om` (var_order resta 17).

Nessuna rete: HEAD/lettura range e frame sono sostituiti.
Copre:
  * bilinear_resample_window (campo lineare esatto, costante, fuori griglia);
  * read_quota_fields_for_frame (404 -> gfs025_frame_missing; errore range
    dopo i retry -> gfs025_read_error; successo + contatori range);
  * process_domain('ncep_gfs013') con 8 frame e quota presente su un
    prefisso: frame con 22 child (17 + 5 quota) e meta di provenienza,
    frame senza quota a 17 child; quota_source nel manifest e nello state;
  * BACKFILL al giro successivo (stesso manifest, a NO-OP): riempie i soli
    frame mancanti leggendo i `.om` locali, aggiorna manifest/state, scrive
    il progress manifest non-noop (complete true) per il renderer;
  * backfill senza nuovi frame: resta NO-OP, incrementa i tentativi nello
    state (tetto lato gate check_source).
"""
import argparse
import importlib.util
import json
import os

import pytest

np = pytest.importorskip("numpy")
OmFileReader = pytest.importorskip("omfiles").OmFileReader

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
ENGINE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                           "forecast_v2_engine.py")

spec = importlib.util.spec_from_file_location("forecast_v2_engine_quota_ut",
                                              ENGINE_PATH)
ENGINE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ENGINE)

WKT = ('GEOGCRS["test",DATUM["t",ELLIPSOID["e",6371229,0]],'
       'CS[ellipsoidal,2],BBOX[36,6,47,18]]')
SHAPE = (8, 8)
BBOX = (36.0, 6.0, 47.0, 18.0)
REF = "2026-12-30T12:00:00Z"
VALID = ["2026-12-30T%02d:00Z" % h for h in range(12, 20)]   # T+0..T+7
SURFACE = [rv["name"] for rv in ENGINE.risk_vars_for("ncep_gfs013")]
QUOTA = list(ENGINE.QUOTA_SOURCE_FIELDS)
QUOTA_VAL = {
    "temperature_850hPa": 2.0,
    "temperature_500hPa": -18.0,
    "geopotential_height_1000hPa": 100.0,
    "geopotential_height_850hPa": 1500.0,
    "geopotential_height_500hPa": 5500.0,
}
assert len(SURFACE) == 17 and len(QUOTA) == 5


# --------------------------------------------------------------------------- #
# Bilineare
# --------------------------------------------------------------------------- #
def test_bilinear_resample_linear_field_exact():
    ny, nx = 11, 13
    yy, xx = np.meshgrid(np.arange(ny, dtype=np.float64),
                         np.arange(nx, dtype=np.float64), indexing="ij")
    src = 100.0 + 7.5 * yy - 3.25 * xx
    fy = np.linspace(2.3, 8.7, 9)
    fx = np.linspace(1.2, 11.4, 14)
    jmin, imin = 2, 1
    win = src[jmin:10, imin:13]
    got = ENGINE.bilinear_resample_window(win, jmin, imin, fy, fx, ny, nx)
    want = 100.0 + 7.5 * fy[:, None] - 3.25 * fx[None, :]
    assert float(np.max(np.abs(got - want))) < 1e-9


def test_bilinear_resample_constant_and_outside_nan():
    src = np.full((5, 6), 42.0)
    fy = np.array([-0.5, 0.0, 2.25, 4.0])
    fx = np.array([0.0, 2.5, 6.0, 5.0])
    got = ENGINE.bilinear_resample_window(src, 0, 0, fy, fx, 5, 6)
    assert np.isnan(got[0]).all()            # riga fuori (fy < 0)
    assert np.isnan(got[:, 2]).all()         # colonna fuori (fx > 5)
    fin = got[np.isfinite(got)]
    assert fin.size > 0 and np.allclose(fin, 42.0)


def test_bilinear_resample_window_edges_and_nan_cells():
    # una cella NaN si propaga ai 4 vicini che la usano, non altrove
    src = np.arange(16, dtype=np.float64).reshape(4, 4)
    src[1, 1] = np.nan
    got = ENGINE.bilinear_resample_window(
        src, 0, 0, np.array([0.0, 1.5, 3.0]), np.array([0.0, 1.5, 3.0]),
        4, 4)
    assert got[0, 0] == 0.0
    assert got[2, 2] == 15.0
    assert np.isnan(got[1, 1])


# --------------------------------------------------------------------------- #
# read_quota_fields_for_frame
# --------------------------------------------------------------------------- #
def test_read_quota_head_404_is_missing(monkeypatch):
    monkeypatch.setattr(ENGINE, "http_status", lambda *a, **k: 404)
    monkeypatch.setattr(ENGINE, "_selective_run", lambda *a, **k: (
        _ for _ in ()).throw(AssertionError("non deve leggere se 404")))
    arrs, reason, grid = ENGINE.read_quota_fields_for_frame(
        "ncep_gfs025", REF, VALID[0], np.zeros(3), np.zeros(4))
    assert arrs is None and grid is None
    assert reason == ENGINE.QUOTA_MISSING_REASON == "gfs025_frame_missing"


def test_read_quota_range_error_after_retries(monkeypatch):
    monkeypatch.setattr(ENGINE, "http_status", lambda *a, **k: 200)
    monkeypatch.setattr(ENGINE.time, "sleep", lambda s: None)
    calls = []

    def boom(coro, stats):
        calls.append(1)
        coro.close()
        raise RuntimeError("range down")

    monkeypatch.setattr(ENGINE, "_selective_run", boom)
    dl = {}
    arrs, reason, grid = ENGINE.read_quota_fields_for_frame(
        "ncep_gfs025", REF, VALID[0], np.zeros(3), np.zeros(4), dl=dl,
        retries=2)
    assert arrs is None and grid is None
    assert reason == ENGINE.QUOTA_READ_ERROR_REASON == "gfs025_read_error"
    assert len(calls) == 2


def test_read_quota_success_counts_range_bytes(monkeypatch):
    monkeypatch.setattr(ENGINE, "http_status", lambda *a, **k: 200)
    arrs = {f: np.full((2, 3), 1.0, dtype=np.float32) for f in QUOTA}
    src_grid = {"nx": 1440, "ny": 721, "lonMin": -180.0, "latMin": -90.0,
                "dx": 0.25, "dy": 0.25}

    def ok(coro, stats):
        coro.close()
        stats.requests += 44
        stats.bytes += 74461
        return {"arrays": arrs, "source_grid": src_grid}

    monkeypatch.setattr(ENGINE, "_selective_run", ok)
    dl = {}
    got, reason, grid = ENGINE.read_quota_fields_for_frame(
        "ncep_gfs025", REF, VALID[0], np.zeros(2), np.zeros(3), dl=dl)
    assert got is arrs and reason is None and grid is src_grid
    assert dl["quota_range_requests"] == 44
    assert dl["quota_range_bytes"] == 74461


def test_quota_field_meta_declares_provenance():
    meta = ENGINE.quota_field_meta("ncep_gfs025", "temperature_850hPa",
                                   "ncep_gfs013")
    assert meta["source_domain"] == "ncep_gfs025"
    assert meta["source_var"] == "temperature_850hPa"
    assert meta["proxy_for"] == "ncep_gfs013"
    assert meta["regridded"] is True and meta["regrid"] == "bilinear"
    assert meta["source_resolution_deg"] == 0.25
    assert meta["derived"] is False


# --------------------------------------------------------------------------- #
# process_domain: scrittura quota + backfill
# --------------------------------------------------------------------------- #
def _payload():
    return {
        "reference_time": REF,
        "valid_times": list(VALID),
        "completed": True,
        "crs_wkt": WKT,
        "last_modified_time": "2026-12-30T12:30:00Z",
        "variables": {},
    }


def _args(tmp_path, **over):
    base = {
        "valid_frames": 0, "force": False, "progress_manifest": "",
        "out": str(tmp_path / "out"), "no_range": False, "no_prune": False,
        "allow_partial_run": False, "partial_min_frames": 1,
        "partial_probe_hours": 12, "publish_every": 0,
        "publish_command": "", "publish_timeout": 60,
    }
    base.update(over)
    return argparse.Namespace(**base)


def _setup(monkeypatch, tmp_path, quota_ok_vts):
    """Monkeypatch rete/frame; `quota_ok_vts` = set di valid_time con quota."""
    by_name = {ENGINE.valid_time_to_filename(v): v for v in VALID}
    ok = set(quota_ok_vts)

    def fake_load_frame(url, dom, vname, cache_dir, frames_cache, risk_vars,
                        grid, lats, lons, idx, dl, allow_range=True,
                        expected_absent=frozenset()):
        vt = by_name[vname]
        arrays = {n: np.zeros(SHAPE, dtype=np.float32) for n in SURFACE}
        meta = {n: {"source_domain": "ncep_gfs013", "derived": False}
                for n in SURFACE}
        return {"crs_frame": WKT, "arrays": arrays, "meta": meta,
                "warnings": [], "mode": "range", "shape": SHAPE,
                "ref_unix": int(ENGINE.parse_iso(REF).timestamp())}

    def fake_quota(src_domain, ref_time, vt, tgt_lats, tgt_lons, dl=None,
                   retries=2):
        assert src_domain == "ncep_gfs025"
        assert ref_time == REF
        assert tuple(np.asarray(tgt_lats).shape) == (SHAPE[0],)
        assert tuple(np.asarray(tgt_lons).shape) == (SHAPE[1],)
        if vt in ok:
            arrs = {f: np.full(SHAPE, QUOTA_VAL[f], dtype=np.float32)
                    for f in QUOTA}
            return arrs, None, {"nx": 1440, "ny": 721, "dx": 0.25, "dy": 0.25,
                                "lonMin": -180.0, "latMin": -90.0}
        return None, ENGINE.QUOTA_MISSING_REASON, None

    monkeypatch.setattr(ENGINE, "load_manifest", lambda d: _payload())
    monkeypatch.setattr(ENGINE, "probe_frame_shape",
                        lambda *a, **k: (SHAPE, "range"))
    monkeypatch.setattr(ENGINE, "bbox_for", lambda d: BBOX)
    monkeypatch.setattr(ENGINE, "grid_guard", lambda d, g: [])
    monkeypatch.setattr(ENGINE, "load_frame", fake_load_frame)
    monkeypatch.setattr(ENGINE, "read_quota_fields_for_frame", fake_quota)
    monkeypatch.setattr(ENGINE, "http_status", lambda *a, **k: 404)
    monkeypatch.setattr(ENGINE, "_urlopen", lambda *a, **k: (
        _ for _ in ()).throw(AssertionError("nessuna rete attesa")))
    return ok


def _children(path):
    rd = OmFileReader.from_path(path)
    try:
        return set(ENGINE.array_child_names(rd))
    finally:
        rd.close()


def _run(tmp_path, progress="", force=False):
    return ENGINE.process_domain(
        "ncep_gfs013", _args(tmp_path, progress_manifest=progress,
                             force=force),
        str(tmp_path / "cache"), "", {}, False)


def test_process_domain_gfs013_quota_partial_then_backfill(monkeypatch,
                                                            tmp_path):
    ok = _setup(monkeypatch, tmp_path, VALID[:5])
    res = _run(tmp_path)
    assert res["status"] == "ok", res
    assert res["quota_source"]["frames_with_quota"] == 5
    assert res["quota_source"]["frames_missing_quota"] == 3
    out = tmp_path / "out" / "ncep_gfs013"
    man = json.loads((out / "latest.json").read_text("utf-8"))
    # var_order resta l'allowlist pubblicata (17); i 5 campi quota sono child
    # extra e compaiono in variables[vt] con la provenienza
    assert man["var_order"] == SURFACE
    assert len(man["var_order"]) == 17
    qs = man["quota_source"]
    assert qs["source_domain"] == "ncep_gfs025"
    assert qs["fields"] == QUOTA
    assert qs["resolution_deg"] == 0.25
    assert qs["regrid"] == "bilinear"
    assert qs["regridded"] is True
    assert qs["frames_with_quota"] == 5
    assert qs["frames_missing_quota"] == VALID[5:]
    assert qs["missing_reasons"] == {
        v: ENGINE.QUOTA_MISSING_REASON for v in VALID[5:]}
    assert qs["backfill_tries"] == 0
    # frame con quota: 22 child (17 + 5) e meta; frame senza: 17 child
    p0 = out / (ENGINE.valid_time_to_filename(VALID[0]) + ".om")
    p5 = out / (ENGINE.valid_time_to_filename(VALID[5]) + ".om")
    ch0, ch5 = _children(str(p0)), _children(str(p5))
    assert set(QUOTA) <= ch0 and set(SURFACE) <= ch0
    assert len(ch0) == 22
    assert not (set(QUOTA) & ch5)
    assert man["frames"][0]["variables"] == 22
    assert man["frames"][5]["variables"] == 17
    vmeta0 = man["variables"][VALID[0]]
    assert all(f in vmeta0 for f in QUOTA)
    assert vmeta0["temperature_850hPa"] == ENGINE.quota_field_meta(
        "ncep_gfs025", "temperature_850hPa", "ncep_gfs013")
    assert vmeta0["temperature_2m"]["source_domain"] == "ncep_gfs013"
    vmeta5 = man["variables"][VALID[5]]
    assert not any(f in vmeta5 for f in QUOTA)
    # state: 3 frame senza quota, 0 tentativi di backfill
    st = json.loads((out / "state.json").read_text("utf-8"))
    assert st["quota_missing_frames"] == 3
    assert st["quota_backfill_tries"] == 0

    # --- BACKFILL: gfs025 ora ha i frame mancanti; il motore e' in NO-OP ma
    # riempie SOLO i 3 frame mancanti e scrive il progress non-noop.
    ok.clear()
    ok.update(VALID)
    prog = tmp_path / "progress.json"
    res2 = _run(tmp_path, progress=str(prog))
    assert res2["status"] == "ok", res2
    assert res2.get("noop") is not True
    assert res2["quota_backfilled"] == 3
    assert res2["quota_missing"] == []
    man2 = json.loads((out / "latest.json").read_text("utf-8"))
    assert man2["quota_source"]["frames_with_quota"] == 8
    assert man2["quota_source"]["frames_missing_quota"] == []
    assert man2["quota_source"]["missing_reasons"] == {}
    assert man2["quota_source"]["backfill_tries"] == 1
    for vt in VALID[5:]:
        p = out / (ENGINE.valid_time_to_filename(vt) + ".om")
        ch = _children(str(p))
        assert set(QUOTA) <= ch and len(ch) == 22
        assert all(f in man2["variables"][vt] for f in QUOTA)
    assert [f["variables"] for f in man2["frames"]] == [22] * 8
    st2 = json.loads((out / "state.json").read_text("utf-8"))
    assert st2["quota_missing_frames"] == 0
    assert st2["quota_backfill_tries"] == 1
    pj = json.loads(prog.read_text("utf-8"))
    assert not pj.get("noop")
    assert pj.get("complete") is True
    assert len(pj["frames"]) == 8


def test_process_domain_gfs013_backfill_still_missing_is_noop_and_counts(
        monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, VALID[:5])
    res = _run(tmp_path)
    assert res["status"] == "ok" and res["quota_source"]["frames_with_quota"] == 5
    out = tmp_path / "out" / "ncep_gfs013"
    # secondo giro: gfs025 non ha ancora i frame mancanti -> NO-OP, ma il
    # tentativo di backfill viene contato nello state (tetto gate)
    prog = tmp_path / "progress.json"
    res2 = _run(tmp_path, progress=str(prog))
    assert res2["status"] == "ok"
    assert res2["noop"] is True
    assert res2["reason"] == "manifest invariato"
    pj = json.loads(prog.read_text("utf-8"))
    assert pj.get("noop") is True
    st2 = json.loads((out / "state.json").read_text("utf-8"))
    assert st2["quota_missing_frames"] == 3
    assert st2["quota_backfill_tries"] == 1
    # terzo giro: ancora mancanti -> tries 2 (lo state mantiene il conteggio)
    _run(tmp_path)
    st3 = json.loads((out / "state.json").read_text("utf-8"))
    assert st3["quota_missing_frames"] == 3
    assert st3["quota_backfill_tries"] == 2


def test_process_domain_gfs013_all_quota_present(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, VALID)
    res = _run(tmp_path)
    assert res["status"] == "ok", res
    assert res["quota_source"]["frames_with_quota"] == 8
    assert res["quota_source"]["frames_missing_quota"] == 0
    man = json.loads((tmp_path / "out" / "ncep_gfs013" / "latest.json")
                     .read_text("utf-8"))
    assert man["quota_source"]["frames_missing_quota"] == []
    assert all(f["variables"] == 22 for f in man["frames"])
    st = json.loads((tmp_path / "out" / "ncep_gfs013" / "state.json")
                    .read_text("utf-8"))
    assert st["quota_missing_frames"] == 0


def test_other_domains_get_no_quota_source(monkeypatch, tmp_path):
    """Un dominio senza companion (es. ncep_gfs025) non ha quota_source ne'
    chiama il lettore quota."""
    by_name = {ENGINE.valid_time_to_filename(v): v for v in VALID}
    called = []

    def fake_quota(*a, **k):
        called.append(1)
        return None, ENGINE.QUOTA_MISSING_REASON, None

    def fake_load(url, dom, vname, cache_dir, frames_cache, risk_vars,
                  grid, lats, lons, idx, dl, allow_range=True,
                  expected_absent=frozenset()):
        names = [rv["name"] for rv in ENGINE.risk_vars_for("ncep_gfs025")]
        arrays = {n: np.zeros(SHAPE, dtype=np.float32) for n in names}
        meta = {n: {"source_domain": "ncep_gfs025", "derived": False}
                for n in names}
        return {"crs_frame": WKT, "arrays": arrays, "meta": meta,
                "warnings": [], "mode": "range", "shape": SHAPE,
                "ref_unix": int(ENGINE.parse_iso(REF).timestamp())}

    monkeypatch.setattr(ENGINE, "load_manifest", lambda d: _payload())
    monkeypatch.setattr(ENGINE, "probe_frame_shape",
                        lambda *a, **k: (SHAPE, "range"))
    monkeypatch.setattr(ENGINE, "bbox_for", lambda d: BBOX)
    monkeypatch.setattr(ENGINE, "grid_guard", lambda d, g: [])
    monkeypatch.setattr(ENGINE, "load_frame", fake_load)
    monkeypatch.setattr(ENGINE, "read_quota_fields_for_frame", fake_quota)
    monkeypatch.setattr(ENGINE, "http_status", lambda *a, **k: 404)
    monkeypatch.setattr(ENGINE, "_urlopen", lambda *a, **k: (
        _ for _ in ()).throw(AssertionError("nessuna rete attesa")))
    res = ENGINE.process_domain(
        "ncep_gfs025", _args(tmp_path), str(tmp_path / "cache"), "", {}, False)
    assert res["status"] == "ok", res
    assert called == []
    assert "quota_source" not in res
    man = json.loads((tmp_path / "out" / "ncep_gfs025" / "latest.json")
                     .read_text("utf-8"))
    assert "quota_source" not in man
    st = json.loads((tmp_path / "out" / "ncep_gfs025" / "state.json")
                    .read_text("utf-8"))
    assert "quota_missing_frames" not in st
    assert "quota_backfill_tries" not in st
