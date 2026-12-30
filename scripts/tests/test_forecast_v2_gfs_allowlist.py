# -*- coding: utf-8 -*-
"""ALLOWLIST ESATTA PER DOMINIO dei due domini GFS (opzione C, 2026-12-29).

Decisione utente (opzione C, cosmesi/chiarezza; nessun dato nuovo, nessuna
composizione fra i due file):
  - `ncep_gfs025` (Open-Meteo `data_spatial/ncep_gfs025`, SOLO upper-air):
    pubblica 22 variabili (erano 37 richieste, 15 strutturalmente assenti);
  - `ncep_gfs013` (Open-Meteo `data_spatial/ncep_gfs013`, superfici globali):
    pubblica 17 variabili (erano 35 richieste, 18 strutturalmente assenti).

Le 22 e 17 voci sono MISURATE sul run reale 2026-12-29T12Z (209 frame, branch
`fm2-ncep`), non stimate. I due domini hanno allowlist esatta anche per le
variabili di INPUT (gfs025: u/v 850 e 300 hPa; gfs013: u/v 10 m): le
componenti che servivano solo a derivate droppate non vengono piu' lette.
Gli altri 5 domini restano invariati.

I test coprono anche le assenze ATTESE a T+0 di `ncep_gfs013` (cloud_cover x4,
precipitation, showers, snowfall_water_equivalent e la derivata snow_fraction):
non devono produrre warning; e il caso sintetico `process_domain` con 8 frame
(T+0..T+7) che dimostra `warnings: []` e `var_order` ridotto per entrambi i
domini, con `expected_absent` passato solo a T+0 di `ncep_gfs013`.
"""
import argparse
import importlib.util
import json
import os

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("omfiles")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
ENGINE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                           "forecast_v2_engine.py")


def _load_engine():
    spec = importlib.util.spec_from_file_location(
        "forecast_v2_engine_gfs_allowlist_ut", ENGINE_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENGINE = _load_engine()

# Elenchi MISURATI (ordine = quello di V2_RISK_VARS filtrato, cioe' var_order).
GFS025_RISK = [
    "temperature_850hPa", "temperature_500hPa",
    "relative_humidity_850hPa", "relative_humidity_700hPa",
    "pressure_msl",
    "geopotential_height_500hPa", "geopotential_height_850hPa",
    "geopotential_height_1000hPa",
    "wind_speed_850hPa", "wind_direction_850hPa",
    "wind_speed_300hPa", "wind_direction_300hPa",
    "wind_gusts_10m", "cape", "precipitation_cum",
    "freezing_level_height",
    "temperature_10hPa", "geopotential_height_10hPa",
    "wind_u_component_10hPa", "wind_v_component_10hPa",
    "wind_speed_10hPa", "wind_direction_10hPa",
]
GFS013_RISK = [
    "temperature_2m", "dew_point_2m", "relative_humidity_2m",
    "wind_speed_10m", "wind_direction_10m",
    "cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
    "snow_depth", "precipitation", "precipitation_cum", "showers",
    "snowfall_water_equivalent", "snow_fraction",
    "precipitation_6h", "snow_fraction_6h",
]
GFS025_INPUT = [
    "wind_u_component_850hPa", "wind_v_component_850hPa",
    "wind_u_component_300hPa", "wind_v_component_300hPa",
]
GFS013_INPUT = [
    "wind_u_component_10m", "wind_v_component_10m",
]
GFS025_ABSENT_15 = {
    "temperature_2m", "dew_point_2m", "relative_humidity_2m",
    "surface_pressure", "wind_speed_10m", "wind_direction_10m",
    "cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
    "snow_depth", "precipitation", "rain", "showers", "weather_code",
}
GFS013_ABSENT_18 = {
    "temperature_850hPa", "temperature_500hPa",
    "relative_humidity_850hPa", "relative_humidity_700hPa",
    "pressure_msl", "geopotential_height_500hPa",
    "geopotential_height_850hPa", "geopotential_height_1000hPa",
    "surface_pressure", "wind_speed_850hPa", "wind_direction_850hPa",
    "wind_speed_300hPa", "wind_direction_300hPa", "wind_gusts_10m",
    "cape", "rain", "weather_code", "freezing_level_height",
}
GFS013_T0_DEFERRED = {
    "cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
    "precipitation", "showers", "snowfall_water_equivalent",
    "snow_fraction",
}
OTHER_DOMAINS = {
    "dwd_icon": (35, 6, 41),
    "dwd_icon_eu": (35, 6, 41),
    "dwd_icon_d2": (35, 6, 41),
    "meteofrance_arpege_world025": (35, 6, 41),
    "ecmwf_ifs025": (41, 6, 47),
}


# ===========================================================================
# 1) DICHIARAZIONI E LISTE PER DOMINIO
# ===========================================================================
def test_domain_allowlists_are_explicit_frozensets():
    pub = ENGINE.DOMAIN_PUBLISHED_VARS
    inp = ENGINE.DOMAIN_INPUT_VARS
    assert isinstance(pub, dict) and isinstance(inp, dict)
    assert set(pub) == {"ncep_gfs025", "ncep_gfs013"}
    assert set(inp) == {"ncep_gfs025", "ncep_gfs013"}
    for d, names in pub.items():
        assert isinstance(names, frozenset), d
        assert isinstance(inp[d], frozenset), d
    assert len(pub["ncep_gfs025"]) == 22
    assert len(pub["ncep_gfs013"]) == 17
    assert len(inp["ncep_gfs025"]) == 4
    assert len(inp["ncep_gfs013"]) == 2
    # Ogni nome dell'allowlist esiste davvero in V2_RISK_VARS / V2_INPUT_VARS.
    risk_names = {rv["name"] for rv in ENGINE.V2_RISK_VARS}
    input_names = {rv["name"] for rv in ENGINE.V2_INPUT_VARS}
    assert pub["ncep_gfs025"] == frozenset(GFS025_RISK)
    assert pub["ncep_gfs013"] == frozenset(GFS013_RISK)
    assert inp["ncep_gfs025"] == frozenset(GFS025_INPUT)
    assert inp["ncep_gfs013"] == frozenset(GFS013_INPUT)
    assert pub["ncep_gfs025"] <= risk_names
    assert pub["ncep_gfs013"] <= risk_names
    assert inp["ncep_gfs025"] <= input_names
    assert inp["ncep_gfs013"] <= input_names
    assert ENGINE.domain_has_exact_allowlist("ncep_gfs025") is True
    assert ENGINE.domain_has_exact_allowlist("ncep_gfs013") is True
    for d in OTHER_DOMAINS:
        assert ENGINE.domain_has_exact_allowlist(d) is False
        assert ENGINE.domain_published_allowlist(d) is None
        assert ENGINE.domain_input_allowlist(d) is None


def test_risk_vars_for_gfs025_is_22_in_order():
    got = [rv["name"] for rv in ENGINE.risk_vars_for("ncep_gfs025")]
    assert got == GFS025_RISK, got
    assert len(got) == 22
    # Le 15 strutturalmente assenti NON entrano piu' nella lista richiesta.
    assert not (GFS025_ABSENT_15 & set(got))


def test_risk_vars_for_gfs013_is_17_in_order():
    got = [rv["name"] for rv in ENGINE.risk_vars_for("ncep_gfs013")]
    assert got == GFS013_RISK, got
    assert len(got) == 17
    assert not (GFS013_ABSENT_18 & set(got))


def test_input_and_read_vars_for_gfs_domains():
    assert [rv["name"] for rv in ENGINE.input_vars_for("ncep_gfs025")] == GFS025_INPUT
    assert [rv["name"] for rv in ENGINE.input_vars_for("ncep_gfs013")] == GFS013_INPUT
    read25 = [rv["name"] for rv in ENGINE.read_vars_for("ncep_gfs025")]
    read13 = [rv["name"] for rv in ENGINE.read_vars_for("ncep_gfs013")]
    assert read25 == GFS025_RISK + GFS025_INPUT
    assert read13 == GFS013_RISK + GFS013_INPUT
    assert len(read25) == 26
    assert len(read13) == 19


def test_other_five_domains_unchanged():
    input_names = [rv["name"] for rv in ENGINE.V2_INPUT_VARS]
    for d, (n_risk, n_inp, n_read) in OTHER_DOMAINS.items():
        risk = ENGINE.risk_vars_for(d)
        inp = ENGINE.input_vars_for(d)
        rd = ENGINE.read_vars_for(d)
        assert len(risk) == n_risk, d
        assert len(inp) == n_inp, d
        assert len(rd) == n_read, d
        assert [rv["name"] for rv in inp] == input_names, d
        assert [rv["name"] for rv in rd] == (
            [rv["name"] for rv in risk] + input_names), d


# ===========================================================================
# 2) T+0 ATTESO (`ncep_gfs013`) E BARRIERA ALLE DERIVATE FUORI ALLOWLIST
# ===========================================================================
def test_expected_t0_absent_normalizza_datetime():
    full = ENGINE.expected_t0_absent(
        "ncep_gfs013", "2026-12-29T12:00Z", "2026-12-29T12:00:00Z")
    assert full == frozenset(GFS013_T0_DEFERRED)
    # T+1h NON e' T+0: nessuna esenzione.
    assert ENGINE.expected_t0_absent(
        "ncep_gfs013", "2026-12-29T13:00Z", "2026-12-29T12:00:00Z") == frozenset()
    # gfs025 non ha variabili differite a T+0; dominio ignoto -> vuoto.
    assert ENGINE.expected_t0_absent(
        "ncep_gfs025", "2026-12-29T12:00Z", "2026-12-29T12:00:00Z") == frozenset()
    assert ENGINE.expected_t0_absent(
        "dominio_inesistente", "2026-12-29T12:00Z",
        "2026-12-29T12:00:00Z") == frozenset()


def test_derive_per_frame_respects_gfs_allowlist():
    """Seconda barriera: derivate fuori allowlist NON calcolate e senza warning."""
    a25 = {
        "temperature_2m": np.zeros((1, 1), dtype=np.float32),
        "relative_humidity_2m": np.zeros((1, 1), dtype=np.float32),
        "wind_u_component_10m": np.zeros((1, 1), dtype=np.float32),
        "wind_v_component_10m": np.zeros((1, 1), dtype=np.float32),
        "snowfall_water_equivalent": np.zeros((1, 1), dtype=np.float32),
        "precipitation": np.zeros((1, 1), dtype=np.float32),
        # sorgenti delle derivate AMMESSE per gfs025 (cosi' l'unico motivo
        # per cui una derivata manca e' la barriera dell'allowlist)
        "wind_u_component_850hPa": np.ones((1, 1), dtype=np.float32),
        "wind_v_component_850hPa": np.ones((1, 1), dtype=np.float32),
        "wind_u_component_300hPa": np.ones((1, 1), dtype=np.float32),
        "wind_v_component_300hPa": np.ones((1, 1), dtype=np.float32),
        "wind_u_component_10hPa": np.ones((1, 1), dtype=np.float32),
        "wind_v_component_10hPa": np.ones((1, 1), dtype=np.float32),
    }
    m25 = {}
    warns = ENGINE.derive_per_frame(a25, m25, "ncep_gfs025")
    for name in ("dew_point_2m", "wind_speed_10m", "wind_direction_10m",
                 "snow_fraction"):
        assert name not in a25 and name not in m25, name
    assert warns == [], warns

    a13 = {
        "temperature_2m": np.ones((1, 1), dtype=np.float32),
        "relative_humidity_2m": np.ones((1, 1), dtype=np.float32),
        "wind_u_component_10m": np.ones((1, 1), dtype=np.float32),
        "wind_v_component_10m": np.ones((1, 1), dtype=np.float32),
        "precipitation": np.ones((1, 1), dtype=np.float32),
        "snowfall_water_equivalent": np.ones((1, 1), dtype=np.float32),
        "wind_u_component_850hPa": np.ones((1, 1), dtype=np.float32),
        "wind_v_component_850hPa": np.ones((1, 1), dtype=np.float32),
        "wind_u_component_300hPa": np.ones((1, 1), dtype=np.float32),
        "wind_v_component_300hPa": np.ones((1, 1), dtype=np.float32),
    }
    m13 = {}
    warns = ENGINE.derive_per_frame(a13, m13, "ncep_gfs013")
    for name in ("wind_speed_850hPa", "wind_direction_850hPa",
                 "wind_speed_300hPa", "wind_direction_300hPa"):
        assert name not in a13 and name not in m13, name
    assert warns == [], warns


def test_derive_per_frame_t0_expected_absent_skips_snow_fraction_warning():
    arrays = {
        "temperature_2m": np.zeros((1, 1), dtype=np.float32),
        "relative_humidity_2m": np.zeros((1, 1), dtype=np.float32),
        "wind_u_component_10m": np.zeros((1, 1), dtype=np.float32),
        "wind_v_component_10m": np.zeros((1, 1), dtype=np.float32),
    }
    meta = {}
    warns = ENGINE.derive_per_frame(
        arrays, meta, "ncep_gfs013",
        expected_absent=frozenset(GFS013_T0_DEFERRED))
    assert warns == [], warns
    assert "snow_fraction" not in arrays
    # Senza esenzione (T+1h o dominio diverso) il warning resta.
    warns2 = ENGINE.derive_per_frame(
        dict(arrays), {}, "ncep_gfs013")
    assert any("snow_fraction" in w for w in warns2), warns2


def test_missing_published_warnings_expected_absent_gfs013():
    rv = ENGINE.risk_vars_for("ncep_gfs013")
    warns = ENGINE.missing_published_warnings(
        rv, {}, "ncep_gfs013",
        expected_absent=frozenset(GFS013_T0_DEFERRED))
    names = {w.split("'")[1] for w in warns}
    # A T+0 restano solo le 3 dirette non differite; le 7 differite e le
    # derivate non sono segnalate.
    assert names == {"temperature_2m", "relative_humidity_2m", "snow_depth"}
    assert len(warns) == 3
    warns_all = ENGINE.missing_published_warnings(rv, {}, "ncep_gfs013")
    names_all = {w.split("'")[1] for w in warns_all}
    assert len(names_all) == 10  # 10 dirette dell'allowlist (17 - 7 derivate)


# ===========================================================================
# 3) INTEGRAZIONE `process_domain` CON FRAME SINTETICI: warnings == [], var_order
# ===========================================================================
WKT = ('GEOGCRS["test",DATUM["t",ELLIPSOID["e",6371229,0]],'
       'CS[ellipsoidal,2],BBOX[36,6,47,18]]')
SHAPE = (24, 24)
REF = "2026-12-29T12:00:00Z"
VALID = ["2026-12-29T%02d:00Z" % h for h in range(12, 20)]  # T+0 .. T+7


def _payload():
    return {
        "reference_time": REF,
        "valid_times": list(VALID),
        "completed": True,
        "crs_wkt": WKT,
        "last_modified_time": "2026-12-29T12:30:00Z",
        "variables": {},
    }


def _args(tmp_path):
    return argparse.Namespace(
        valid_frames=0, force=False, progress_manifest="",
        out=str(tmp_path / "out"), no_range=False, no_prune=False,
        allow_partial_run=False, partial_min_frames=1,
        partial_probe_hours=12, publish_every=0, publish_command="",
        publish_timeout=60)


@pytest.mark.parametrize("domain,expected_order", [
    ("ncep_gfs025", GFS025_RISK),
    ("ncep_gfs013", GFS013_RISK),
])
def test_process_domain_gfs_warnings_zero(monkeypatch, tmp_path, domain,
                                          expected_order):
    calls = []

    def fake_load_frame(url, dom, vname, cache_dir, frames_cache, risk_vars,
                        grid, lats, lons, idx, dl, allow_range=True,
                        expected_absent=frozenset()):
        vt = by_name[vname]
        calls.append((dom, vt, set(expected_absent)))
        is_t0 = vt == VALID[0]
        arrays = {}
        if dom == "ncep_gfs025":
            # Il percorso reale (resolve_domain_frame) restituisce dirette +
            # derivate; precipitation_cum la aggiunge process_domain.
            for n in GFS025_RISK:
                if n != "precipitation_cum":
                    arrays[n] = np.zeros(SHAPE, dtype=np.float32)
        else:
            base = ["temperature_2m", "relative_humidity_2m", "snow_depth",
                    "dew_point_2m", "wind_speed_10m", "wind_direction_10m"]
            for n in base:
                arrays[n] = np.ones(SHAPE, dtype=np.float32)
            if not is_t0:
                for n in ("cloud_cover", "cloud_cover_low", "cloud_cover_mid",
                          "cloud_cover_high", "showers"):
                    arrays[n] = np.ones(SHAPE, dtype=np.float32)
                arrays["precipitation"] = np.ones(SHAPE, dtype=np.float32)
                arrays["snowfall_water_equivalent"] = np.full(
                    SHAPE, 0.5, dtype=np.float32)
                arrays["snow_fraction"] = np.full(
                    SHAPE, 0.5, dtype=np.float32)
        meta = {}
        for k in arrays:
            if k not in ENGINE.V2_INPUT_VAR_NAMES:
                meta[k] = {"source_domain": dom, "derived": False}
        return {"crs_frame": WKT, "arrays": arrays, "meta": meta,
                "warnings": [], "mode": "range", "shape": SHAPE,
                "ref_unix": int(ENGINE.parse_iso(REF).timestamp())}

    def fake_write_frame_om(path, ordered, arrays, crs_wkt, coordinates,
                            valid_unix, ref_unix):
        with open(path, "wb") as fh:
            fh.write(b"OM")
        return (2, len([n for n in ordered if n in arrays]))

    by_name = {ENGINE.valid_time_to_filename(v): v for v in VALID}
    monkeypatch.setattr(ENGINE, "load_manifest", lambda d: _payload())
    monkeypatch.setattr(ENGINE, "probe_frame_shape",
                        lambda *a, **k: (SHAPE, "range"))
    monkeypatch.setattr(ENGINE, "bbox_for", lambda d: (36.0, 6.0, 47.0, 18.0))
    monkeypatch.setattr(ENGINE, "grid_guard", lambda d, g: [])
    monkeypatch.setattr(ENGINE, "load_frame", fake_load_frame)
    monkeypatch.setattr(ENGINE, "write_frame_om", fake_write_frame_om)
    # Test offline: la quota companion (gfs013 <- gfs025) non e' oggetto di
    # questo test; qui il frame gfs025 risulta non pubblicato (nessuna rete).
    monkeypatch.setattr(ENGINE, "read_quota_fields_for_frame",
                        lambda *a, **k: (None, ENGINE.QUOTA_MISSING_REASON, None))

    res = ENGINE.process_domain(domain, _args(tmp_path), str(tmp_path / "cache"),
                                "", {}, False)
    assert res["status"] == "ok", res
    man = json.loads((tmp_path / "out" / domain / "latest.json").read_text("utf-8"))
    assert man["warnings"] == [], man["warnings"][:5]
    assert man["var_order"] == expected_order
    assert len(man["var_order"]) == (22 if domain == "ncep_gfs025" else 17)
    assert len(man["frames"]) == len(VALID)
    if domain == "ncep_gfs013":
        # i 5 campi quota NON entrano in var_order/variables quando mancano;
        # il manifest dichiara la sorgente e i valid_times senza quota.
        qs = man["quota_source"]
        assert qs["source_domain"] == "ncep_gfs025"
        assert qs["resolution_deg"] == 0.25
        assert qs["regrid"] == "bilinear"
        assert qs["frames_with_quota"] == 0
        assert qs["frames_missing_quota"] == VALID
        assert qs["missing_reasons"] == {
            v: ENGINE.QUOTA_MISSING_REASON for v in VALID}
        st = json.loads((tmp_path / "out" / domain / "state.json")
                        .read_text("utf-8"))
        assert st["quota_missing_frames"] == len(VALID)
    else:
        assert "quota_source" not in man

    # `expected_absent` passato SOLO al frame T+0 di ncep_gfs013.
    for dom, vt, exp in calls:
        if dom == "ncep_gfs013" and vt == VALID[0]:
            assert exp == GFS013_T0_DEFERRED, (vt, exp)
        else:
            assert exp == set(), (dom, vt, exp)

    # Unioni variabili: gfs025 22 su tutti i frame; gfs013 9 a T+0, 17 dopo.
    unions = []
    for vt in VALID:
        unions.append(set(man["variables"][vt].keys()))
    if domain == "ncep_gfs025":
        assert all(u == set(GFS025_RISK) for u in unions), unions
    else:
        assert len(unions[0]) == 9 and unions[0] <= set(GFS013_RISK), unions[0]
        assert all(u == set(GFS013_RISK) for u in unions[1:]), unions[1:]
