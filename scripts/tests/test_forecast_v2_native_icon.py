# -*- coding: utf-8 -*-
"""Adattatore ICON nativo Open-Meteo (strada A, 2026-12-19).

Copre:
  * mappatura id dominio interno -> dominio nativo e INVARIANZA degli id
    (``dwd_icon``, ``dwd_icon_eu``, ``dwd_icon_d2`` restano quelli di prima in
    motore/manifest/workflow/branch/client);
  * griglie target (D2 1215x746, EU 881x449, global 2879x561) e crop D2 con
    epsilon (j1 = 745, non 744 per errore di virgola mobile);
  * ``crs_wkt`` di uscita WGS84 + BBOX (parse_bbox/derive_grid del motore):
    MAI il crs nativo senza BBOX;
  * maschera D2 precalcolata (bitmap in repo, sha256, 135.877 celle = 14,99%);
  * regridding nearest su frame sintetico (1,N) -> (ny,nx) + maschera;
  * T+0 senza campi accumulati: warning, nessun crash;
  * manifest/NO-OP con ``process_domain`` sul ramo nativo (rete e piano
    sostituiti da doppi, output .om scrtti davvero);
  * check_source.py: gate su in-progress/meta NATIVI, state sotto l'id interno;
  * test di integrazione con frame nativo REALE (si attiva quando esiste la
    directory indicata da ``MRI_NATIVE_ICON_FIXTURES``: d2/eu/global
    ``*_coordinates.om`` e ``*_t1.om``; altrimenti skip dichiarato).
"""
import importlib
import importlib.util
import os
import sys

import pytest

np = pytest.importorskip("numpy")
omfiles = pytest.importorskip("omfiles")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
FV = os.path.join(REPO_ROOT, "scripts", "forecast_v2")
ENGINE_PATH = os.path.join(FV, "forecast_v2_engine.py")
if FV not in sys.path:
    sys.path.insert(0, FV)

import native_icon as N  # noqa: E402


def _load_engine():
    spec = importlib.util.spec_from_file_location(
        "forecast_v2_engine_native_ut", ENGINE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENGINE = _load_engine()
C = importlib.import_module("check_source")


def _write_native_om(path, arrays, scalars=None):
    """Scrive un .om nativo sintetico con array (1,N) e scalari."""
    w = omfiles.OmFileWriter.at_path(path)
    children = []
    for name, arr in arrays.items():
        arr = np.ascontiguousarray(np.asarray(arr, dtype=np.float32))
        chunks = [1, min(1024, int(arr.shape[1]))]
        children.append(w.write_array(
            arr, chunks=chunks, scale_factor=10.0, add_offset=0.0,
            compression="pfor_delta_2d_int16", name=name))
    for name, value in (scalars or {}).items():
        if isinstance(value, str):
            children.append(w.write_scalar(value, name=name))
        else:
            children.append(w.write_scalar(int(value), name=name))
    root = w.write_group(name="", children=children)
    w.close(root)
    return path


# ---------------------------------------------------------------------------
# Mappatura domini / URL
# ---------------------------------------------------------------------------
def test_mapping_domains_and_ids_unchanged():
    assert N.source_domain("dwd_icon") == "dwd_icon_global_native"
    assert N.source_domain("dwd_icon_eu") == "dwd_icon_eu_native"
    assert N.source_domain("dwd_icon_d2") == "dwd_icon_d2_native"
    assert N.source_domain("ecmwf_ifs025") == "ecmwf_ifs025"
    assert N.is_native_domain("dwd_icon") and N.is_native_domain("dwd_icon_d2")
    assert not N.is_native_domain("ecmwf_ifs025")
    # Gli id interni NON cambiano: restano nei domini di default e in GRIDS.
    for d in ("dwd_icon", "dwd_icon_eu", "dwd_icon_d2"):
        assert d in ENGINE.V2_DOMAINS
        assert d in ENGINE.GRIDS
        assert d in ENGINE.DOMAIN_BBOX
        assert ENGINE.source_domain_name(d) == N.NATIVE_SOURCE[d]
        assert ENGINE.s3_url(d, "2026-12-18T21:00:00Z", "2026-12-18T22:00Z").startswith(
            "https://openmeteo.s3.amazonaws.com/data_spatial/%s/2026/12/18/2100Z/"
            % N.NATIVE_SOURCE[d])
        assert ENGINE.s3_manifest_url(d).endswith("/%s/latest.json"
                                                % N.NATIVE_SOURCE[d])
        assert ENGINE.s3_in_progress_url(d).endswith("/%s/in-progress.json"
                                                    % N.NATIVE_SOURCE[d])
        assert N.NATIVE_SOURCE[d] in ENGINE.s3_run_meta_url(d, "2026-12-18T21:00:00Z")
    # Non-DWD: URL invariate.
    assert "/ecmwf_ifs025/" in ENGINE.s3_manifest_url("ecmwf_ifs025")
    assert "/ecmwf_ifs025/" in ENGINE.s3_url(
        "ecmwf_ifs025", "2026-12-18T00:00:00Z", "2026-12-18T03:00Z")
    assert ENGINE.source_domain_name("ncep_gfs025") == "ncep_gfs025"


def test_native_manifest_has_no_bbox_but_output_crs_has_it():
    native_wkt = ('GEOGCRS["ICON Native Grid",\n    DATUM["Sphere",\n'
                  '        ELLIPSOID["Sphere",6371229,0]],\n'
                  '    CS[ellipsoidal,2]]')
    assert ENGINE.is_geographic_crs(native_wkt)
    assert ENGINE.parse_bbox(native_wkt) is None
    assert ENGINE.derive_grid(native_wkt, 542040, 1) is None


# ---------------------------------------------------------------------------
# Griglie target e CRS di uscita
# ---------------------------------------------------------------------------
def test_target_grids_and_crops_match_previous_outputs():
    expect = {
        "dwd_icon_d2": dict(shape=(1215, 746), lonMin=-3.94, latMin=43.18,
                            dx=0.02, dy=0.02,
                            bbox=(43.18, -3.94, 58.08, 20.34)),
        "dwd_icon_eu": dict(shape=(881, 449), lonMin=-15.0, latMin=34.0,
                            dx=0.0625, dy=0.0625,
                            bbox=(34.0, -15.0, 62.0, 40.0)),
        "dwd_icon": dict(shape=(2879, 561), lonMin=-180.0, latMin=20.0,
                         dx=0.125, dy=0.125,
                         bbox=(20.0, -180.0, 90.0, 179.75)),
    }
    for d, exp in expect.items():
        grid = N.full_grid(d)
        # coerenza con GRIDS del motore
        for key in ("nx", "ny", "dx", "dy"):
            assert grid[key] == ENGINE.GRIDS[d][key], (d, key)
        idx = N.crop_indices(grid, ENGINE.bbox_for(d))
        og = idx["out_grid"]
        assert (og["nx"], og["ny"]) == exp["shape"]
        assert og["lonMin"] == exp["lonMin"] and og["latMin"] == exp["latMin"]
        assert og["dx"] == exp["dx"] and og["dy"] == exp["dy"]
        # Il crop e' identico a quello del manifest pubblicato pre-30/11.
        assert (idx["i0"], idx["i1"], idx["j0"], idx["j1"]) == {
            "dwd_icon_d2": (0, 1214, 0, 745),
            "dwd_icon_eu": (136, 1016, 72, 520),
            "dwd_icon": (0, 2878, 880, 1440),
        }[d]
        # Il vecchio bbox_to_indices del motore per D2 perdeva l'ultima riga:
        # il ramo nativo usa crop_indices (epsilon) e NON tocca la funzione.
        if d == "dwd_icon_d2":
            assert ENGINE.bbox_to_indices(grid, ENGINE.bbox_for(d))["out_grid"]["ny"] == 745
        crs = N.output_crs_wkt(og)
        assert crs.startswith('GEOGCRS["WGS 84"')
        assert "ICON Native Grid" not in crs
        bb = ENGINE.parse_bbox(crs)
        assert bb == pytest.approx(exp["bbox"], abs=1e-9)
        dg = ENGINE.derive_grid(crs, og["nx"], og["ny"])
        assert (dg["nx"], dg["ny"]) == exp["shape"]
        assert dg["dx"] == pytest.approx(og["dx"], rel=1e-9)
        assert dg["dy"] == pytest.approx(og["dy"], rel=1e-9)


# ---------------------------------------------------------------------------
# Maschera D2
# ---------------------------------------------------------------------------
def test_d2_mask_precomputed_bitmap():
    mask = N.load_d2_mask()
    assert mask.shape == N.D2_MASK_SHAPE
    assert mask.dtype == np.bool_
    assert int(mask.sum()) == 135877
    assert int(mask.sum()) == 135877  # fuori mesh 14,99% di 906.390
    # La bitmap e' un artefatto binario del repo, piccola e verificata.
    path = os.path.join(FV, N.MASK_FILE)
    assert os.path.isfile(path) and os.path.getsize(path) < 4096
    # Centro della griglia (50N, 8E) dentro il mesh; angoli fuori.
    j = int(round((50.0 - 43.18) / 0.02))
    i = int(round((8.0 + 3.94) / 0.02))
    assert not mask[j, i]
    assert mask[0, 0] and mask[0, -1] and mask[-1, 0] and mask[-1, -1]
    # La maschera e' un sottoinsieme dei NaN del vecchio frame DWD 30/11 e
    # non marca MAI una cella valida del vecchio prodotto (verificato sul
    # fixture reale in work_iconbest; qui si controlla la struttura).
    assert 0.14 < mask.mean() < 0.16


def test_d2_mask_corruption_is_rejected(tmp_path, monkeypatch):
    bad = tmp_path / N.MASK_FILE
    bad.write_bytes(b"not-a-valid-mask")
    monkeypatch.setattr(N, "_HERE", str(tmp_path))
    with pytest.raises(Exception):
        N.load_d2_mask()


# ---------------------------------------------------------------------------
# Lettura frame sintetico (1,N): mapping nearest + maschera + meta input
# ---------------------------------------------------------------------------
def test_read_native_frame_maps_nearest_and_applies_mask(tmp_path):
    path = str(tmp_path / "native_t1.om")
    vals = np.array([[10.0, 20.0, 30.0, 40.0]], dtype=np.float32)
    u = np.array([[1.0, 2.0, 3.0, 4.0]], dtype=np.float32)
    _write_native_om(path, {"temperature_2m": vals, "wind_u_component_10m": u}, {
        "forecast_reference_time": 1797627600,
        "valid_time": 1797631200,
        "crs_wkt": 'GEOGCRS["ICON Native Grid"]',
        "coordinates": "lat lon",
    })
    nearest = np.array([0, 1, 2, 3], dtype=np.int32)
    mask = np.array([[False, True], [False, False]])
    plan = {"domain": "dwd_icon_d2", "native_points": 4, "shape": (2, 2),
            "nearest": nearest, "mask": mask, "mask_cells": 1}
    read_vars = [
        {"name": "temperature_2m", "sources": ["temperature_2m"]},
        {"name": "dew_point_2m", "sources": []},
        {"name": "wind_u_component_10m", "sources": ["wind_u_component_10m"]},
        {"name": "wind_v_component_10m", "sources": ["wind_v_component_10m"]},
        {"name": "cape", "sources": ["cape"]},
    ]
    d = N.read_native_frame(path, "dwd_icon_d2", plan, read_vars,
                            ENGINE.resolve_direct,
                            input_names=ENGINE.V2_INPUT_VAR_NAMES)
    t = d["arrays"]["temperature_2m"]
    assert t.shape == (2, 2)
    assert t[0, 0] == pytest.approx(10.0) and np.isnan(t[0, 1])
    assert t[1, 0] == pytest.approx(30.0) and t[1, 1] == pytest.approx(40.0)
    # input letto ma NON in meta; variabile assente -> non in arrays
    assert "wind_u_component_10m" in d["arrays"]
    assert "wind_u_component_10m" not in d["meta"]
    assert d["meta"]["temperature_2m"] == {
        "source_domain": "dwd_icon_d2", "source_var": "temperature_2m",
        "derived": False}
    assert "cape" not in d["arrays"]
    assert d["ref_unix"] == 1797627600
    assert d["shape"] == (2, 2)


def test_read_native_frame_rejects_wrong_point_count(tmp_path):
    path = str(tmp_path / "bad.om")
    _write_native_om(path, {"temperature_2m": np.zeros((1, 5), dtype=np.float32)})
    plan = {"domain": "dwd_icon_d2", "native_points": 4, "shape": (2, 2),
            "nearest": np.zeros(4, dtype=np.int32), "mask": None}
    with pytest.raises(ValueError):
        N.read_native_frame(path, "dwd_icon_d2", plan,
                            [{"name": "temperature_2m", "sources": ["temperature_2m"]}],
                            ENGINE.resolve_direct)


# ---------------------------------------------------------------------------
# T+0 senza accumulati
# ---------------------------------------------------------------------------
def test_t0_native_without_accumulators_warns_without_crashing(tmp_path):
    path = str(tmp_path / "t0.om")
    _write_native_om(path, {"temperature_2m": np.full((1, 4), 5.0, dtype=np.float32)}, {
        "forecast_reference_time": 1797627600, "valid_time": 1797627600,
        "crs_wkt": 'GEOGCRS["ICON Native Grid"]', "coordinates": "lat lon",
    })
    plan = {"domain": "dwd_icon_d2", "native_points": 4, "shape": (2, 2),
            "nearest": np.array([0, 1, 2, 3], dtype=np.int32),
            "mask": np.zeros((2, 2), dtype=bool)}
    idx = N.crop_indices(N.full_grid("dwd_icon_d2"),
                         ENGINE.bbox_for("dwd_icon_d2"))
    read_vars = ENGINE.read_vars_for("dwd_icon_d2")
    # per il test la griglia e' 2x2: il crs di uscita e' quello D2 (solo BBOX)
    d = ENGINE._read_native_local_frame(path, "dwd_icon_d2", plan, read_vars,
                                        idx["out_grid"])
    assert "temperature_2m" in d["arrays"]
    for accum in ("precipitation", "rain", "showers", "snowfall_water_equivalent"):
        assert accum not in d["arrays"]
    assert any("precipitation" in w for w in d["warnings"])
    assert any("surface_pressure" in w for w in d["warnings"])
    assert ENGINE.parse_bbox(d["crs_frame"]) == pytest.approx(
        (43.18, -3.94, 58.08, 20.34), abs=1e-9)


# ---------------------------------------------------------------------------
# process_domain ramo nativo: manifest, BBOX frame, download.mode, NO-OP
# ---------------------------------------------------------------------------
def _fake_args(out_dir, valid_frames=1):
    return ENGINE.build_parser().parse_args([
        "--domains", "dwd_icon_d2", "--valid-frames", str(valid_frames),
        "--out", str(out_dir)])


def test_process_domain_native_d2_manifest_frame_and_noop(tmp_path, monkeypatch):
    n_points = N.NATIVE_POINTS["dwd_icon_d2"]
    assert n_points == 542040
    native_frame = str(tmp_path / "native_frame.om")
    arr = np.full((1, n_points), 5.0, dtype=np.float32)
    _write_native_om(native_frame, {"temperature_2m": arr}, {
        "forecast_reference_time": 1797627600,
        "valid_time": 1797631200,
        "crs_wkt": 'GEOGCRS["ICON Native Grid"]',
        "coordinates": "lat lon",
    })
    ref = "2026-12-18T21:00:00Z"
    valid = ["2026-12-18T21:00Z"]
    manifest_src = {
        "reference_time": ref, "valid_times": valid, "completed": True,
        "last_modified_time": "2026-12-18T22:15:32Z",
        "crs_wkt": ('GEOGCRS["ICON Native Grid",\n    DATUM["Sphere",\n'
                    '        ELLIPSOID["Sphere",6371229,0]],\n'
                    '    CS[ellipsoidal,2]]'),
        "variables": {"temperature_2m": {}},
    }
    idx = N.crop_indices(N.full_grid("dwd_icon_d2"),
                         ENGINE.bbox_for("dwd_icon_d2"))
    og = idx["out_grid"]
    clean_plan = {
        "domain": "dwd_icon_d2", "native_domain": "dwd_icon_d2_native",
        "native_points": n_points, "shape": (og["ny"], og["nx"]),
        "nearest": np.zeros(og["ny"] * og["nx"], dtype=np.int32),
        "mask": N.load_d2_mask(), "mask_cells": 135877,
        "build_s": 0.0, "query_s": 0.0, "nearest_km_median": 0.0,
        "nearest_km_p95": 0.0, "nearest_km_max": 0.0,
    }
    fetch_calls = []
    plan_calls = []

    def fake_load_manifest(domain):
        assert domain == "dwd_icon_d2"  # id interno invariato
        return dict(manifest_src)

    def fake_fetch_frame(url, domain, valid_name, cache_dir, frames_cache,
                         label="frame"):
        fetch_calls.append((url, domain, valid_name))
        return native_frame, False

    def fake_ensure_coords(domain, cache_dir, frames_cache="", **kw):
        return str(tmp_path / "fake_coordinates.om")

    def fake_get_plan(domain, coords_path, tgt_lats, tgt_lons, **kw):
        plan_calls.append(domain)
        assert len(tgt_lats) == og["ny"] and len(tgt_lons) == og["nx"]
        return clean_plan

    monkeypatch.setattr(ENGINE, "load_manifest", fake_load_manifest)
    monkeypatch.setattr(ENGINE, "fetch_frame", fake_fetch_frame)
    monkeypatch.setattr(ENGINE, "range_supported", lambda: False)
    monkeypatch.setattr(N, "ensure_coordinates", fake_ensure_coords)
    monkeypatch.setattr(N, "get_plan", fake_get_plan)

    out_dir = tmp_path / "out"
    args = _fake_args(out_dir)
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    res = ENGINE.process_domain("dwd_icon_d2", args, str(cache_dir), "", {}, False)
    assert res["status"] == "ok", res
    assert not res.get("noop")
    # ID dominio interno invariato in output e URL sorgente nativo
    assert res["domain"] == "dwd_icon_d2"
    assert fetch_calls and fetch_calls[0][0].startswith(
        "https://openmeteo.s3.amazonaws.com/data_spatial/dwd_icon_d2_native/")
    assert fetch_calls[0][1] == "dwd_icon_d2"
    assert plan_calls == ["dwd_icon_d2"]

    dom_dir = out_dir / "dwd_icon_d2"
    man = __import__("json").loads((dom_dir / "latest.json").read_text("utf-8"))
    assert man["domain"] == "dwd_icon_d2"
    assert man["grid"] == {"nx": 1215, "ny": 746, "lonMin": -3.94,
                           "latMin": 43.18, "dx": 0.02, "dy": 0.02}
    assert man["bbox"] == {"lat_min": 43.18, "lon_min": -3.94,
                           "lat_max": 58.08, "lon_max": 20.34}
    assert man["source_grid"]["native_domain"] == "dwd_icon_d2_native"
    assert man["source_grid"]["native_points"] == 542040
    assert man["grid_source"] == "native target grid (GRIDS)"
    assert man["resampling"] == "native ICON -> nearest (per-domain grid)"
    assert man["download"]["mode"] == "download"
    assert man["download"]["grid_probe_mode"] == "native"
    assert man["download"]["download_frames"] == 1
    assert man["download"]["range_frames"] == 0
    assert man["download"]["native_points"] == 542040
    assert len(man["var_order"]) == len(ENGINE.risk_vars_for("dwd_icon_d2")) == 35
    assert len(man["frames"]) == 1

    # Frame .om scritto: crs_wkt di USCITA regolare con BBOX (non il nativo)
    fr = omfiles.OmFileReader.from_path(str(dom_dir / man["frames"][0]["file"]))
    try:
        crs = fr.get_child_by_name("crs_wkt").read_scalar()
        assert "ICON Native Grid" not in crs
        assert ENGINE.parse_bbox(crs) == pytest.approx(
            (43.18, -3.94, 58.08, 20.34), abs=1e-9)
        child = fr.get_child_by_name("temperature_2m")
        a = child.read_array((slice(0, 746), slice(0, 1215)))
        # la maschera D2 e' stata applicata: fuori mesh NaN, dentro il valore
        assert int(np.isnan(a).sum()) == 135877
        assert float(np.nanmax(a)) == pytest.approx(5.0)
    finally:
        fr.close()

    # --- secondo giro: NO-OP (nessun download, manifest invariato) ---
    before = (dom_dir / "latest.json").read_bytes()
    fetch_before = len(fetch_calls)
    res2 = ENGINE.process_domain("dwd_icon_d2", args, str(cache_dir), "", {}, False)
    assert res2["status"] == "ok" and res2.get("noop") is True
    assert res2["reason"] == "manifest invariato"
    assert len(fetch_calls) == fetch_before
    assert (dom_dir / "latest.json").read_bytes() == before


# ---------------------------------------------------------------------------
# check_source.py: gate sui nomi nativi, state sotto l'id interno
# ---------------------------------------------------------------------------
def test_check_source_maps_dwd_domains_to_native():
    assert C.source_domain("dwd_icon") == "dwd_icon_global_native"
    assert C.source_domain("dwd_icon_eu") == "dwd_icon_eu_native"
    assert C.source_domain("dwd_icon_d2") == "dwd_icon_d2_native"
    assert C.source_domain("ecmwf_ifs025") == "ecmwf_ifs025"
    url = C.run_meta_url("dwd_icon_d2", "2026-12-18T21:00:00Z")
    assert "/dwd_icon_d2_native/2026/12/18/2100Z/meta.json" in url


def test_check_source_run_uses_native_source_url_and_new_run_go(monkeypatch):
    seen = []

    def fake_fetch(url, timeout=20):
        seen.append(url)
        if "in-progress.json" in url:
            assert "/dwd_icon_d2_native/in-progress.json" in url
            return ({"reference_time": "2026-12-18T21:00:00Z", "completed": True,
                     "valid_times": ["x"] * 49}, None)
        if "/data/fm2/dwd_icon_d2/state.json" in url:
            return ({"reference_time": "2026-11-30T15:00:00Z",
                     "frames_published": 49, "expected_frames": 49,
                     "complete": True, "source_completed": True}, None)
        return None, "http_404"

    monkeypatch.setattr(C, "fetch_json", fake_fetch)
    data = C.run(["dwd_icon_d2"], "fm2-dwd", "owner/repo", timeout=1)
    assert data["go"] is True
    r = data["results"][0]
    assert r["domain"] == "dwd_icon_d2"
    assert r["reason"] == "new_run"
    assert any("/data/fm2/dwd_icon_d2/state.json" in u for u in seen)
    assert any("/dwd_icon_d2_native/in-progress.json" in u for u in seen)


# ---------------------------------------------------------------------------
# Integrazione con frame nativo REALE (fixture locale, altrimenti skip)
# ---------------------------------------------------------------------------
FIXTURE_DIR = os.environ.get("MRI_NATIVE_ICON_FIXTURES", "")


@pytest.mark.skipif(not FIXTURE_DIR or not os.path.isdir(FIXTURE_DIR),
                    reason="fixture reali non presenti (imposta MRI_NATIVE_ICON_FIXTURES)")
def test_integration_real_native_frames():
    cases = [
        ("dwd_icon_d2", "d2_coordinates.om", "d2_t1.om", 157514),
        ("dwd_icon_eu", "eu_coordinates.om", "eu_t1.om", 0),
        ("dwd_icon", "global_coordinates.om", "global_t1.om", 0),
    ]
    for domain, coords_name, frame_name, expect_nan in cases:
        coords = os.path.join(FIXTURE_DIR, coords_name)
        frame = os.path.join(FIXTURE_DIR, frame_name)
        if not (os.path.isfile(coords) and os.path.isfile(frame)):
            pytest.skip("fixture mancante per %s" % domain)
        grid = N.full_grid(domain)
        idx = N.crop_indices(grid, ENGINE.bbox_for(domain))
        og = idx["out_grid"]
        tlat, tlon = ENGINE.target_latlon(grid, idx)
        plan = N.build_plan(domain, coords, tlat, tlon, log=lambda m: None)
        assert plan["shape"] == (og["ny"], og["nx"])
        assert plan["native_points"] == N.NATIVE_POINTS[domain]
        read_vars = ENGINE.read_vars_for(domain)
        d = N.read_native_frame(frame, domain, plan, read_vars,
                                ENGINE.resolve_direct,
                                input_names=ENGINE.V2_INPUT_VAR_NAMES)
        # 29 variabili dirette+input risolte (come sul vecchio regolare)
        assert len(d["arrays"]) == 29
        assert "surface_pressure" not in d["arrays"]
        arrays, meta = d["arrays"], d["meta"]
        warns = ENGINE.derive_per_frame(arrays, meta, domain)
        warns += ENGINE.missing_published_warnings(read_vars, arrays, domain)
        # tutte le 27 pubblicate dirette (29 - 2 input) + 8 derivate stateless
        pub = [rv["name"] for rv in ENGINE.risk_vars_for(domain)]
        direct_pub = [n for n in pub if n not in ENGINE.DERIVED_VARS
                      and n not in ENGINE.V2_INPUT_VAR_NAMES]
        assert all(n in arrays for n in direct_pub if n != "surface_pressure")
        assert "dew_point_2m" in arrays and "wind_speed_10m" in arrays
        assert any("surface_pressure" in w for w in warns)
        a = arrays["temperature_2m"]
        assert a.shape == (og["ny"], og["nx"])
        assert int(np.isnan(a).sum()) == expect_nan
        if domain == "dwd_icon_d2":
            assert int(plan["mask"].sum()) == 135877
            # la maschera D2 e' applicata: celle fuori mesh -> NaN
            assert np.isnan(a[plan["mask"]]).all()
        # valori fisici plausibili (global in inverno: min misurato -61.65 C)
        assert -90.0 <= float(np.nanmin(a)) < 0.0
        assert float(np.nanmax(a)) < 45.0
        assert d["ref_unix"] is not None
        crs = N.output_crs_wkt(og)
        assert ENGINE.parse_bbox(crs) is not None
