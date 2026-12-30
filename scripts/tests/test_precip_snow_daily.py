# -*- coding: utf-8 -*-
"""Test del composito giornaliero ``__precip_snow_daily`` ("Piogge previste",
accumulo giornaliero per giorno civile Europe/Rome + sectors.json).

Cosa si testa sulle funzioni VERE del renderer (nessun mock del calcolo):
  * definizione/gate/palette/digest del composito giornaliero;
  * scala ``precipitation_24h`` nel color_scales.json (18 bande mm/24h);
  * regola di fase conservativa: neve = SWE dove snow_fraction >= 0.5 e SWE > 0,
    pioggia = P - neve, rain + snow == P;
  * ripartizione a sovrapposizione oraria dell'intervallo del passo sui giorni
    civili Europe/Rome (mezzanotte, passi 3 h e 6 h, cambi d'ora 23/25 h);
  * accumulo giornaliero (somma su 24 h, confronto con somma manuale, giorni
    parziali e omissione dei giorni < 6 h);
  * quota neve minima per settore su un caso sintetico + geografia reale
    (6 macro-aree, 533 celle) + settori senza neve;
  * contratto manifest/index (``_valid_var_manifest``, ``_collect_index_run``)
    e timeline (gruppo proprio, niente potatura della testa);
  * post-pass completo su griglia sintetica (WebP + sectors.json).
"""
import datetime as dt
import importlib.util
import json
import os
import sys

import numpy as np
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
RENDERER_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                             "render_fm_webp.py")
TIMELINE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                             "build_timeline_index.py")
SCALES_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                           "color_scales.json")
DAILY_ID = "__precip_snow_daily"
FIELDS = (
    "precipitation",
    "snowfall_water_equivalent",
    "snow_fraction",
    "temperature_850hPa",
    "temperature_500hPa",
    "geopotential_height_1000hPa",
    "geopotential_height_850hPa",
    "geopotential_height_500hPa",
)


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mod = _load(RENDERER_PATH, "render_fm_webp_precip_daily_ut")
tl = _load(TIMELINE_PATH, "build_timeline_precip_daily_ut")


# --------------------------------------------------------------------------- #
# Definizione, gate, palette, digest
# --------------------------------------------------------------------------- #
def test_daily_composite_definition_and_gate():
    assert DAILY_ID in mod.COMPOSITE_VARS
    comp = mod.COMPOSITE_VARS[DAILY_ID]
    assert comp["kind"] == "precip_snow_daily"
    assert comp["raster"] == "precipitation"
    assert comp["palette"] == "precipitation_24h"
    assert comp["snow_scale"] == "snow_solid"
    assert comp["snow_fraction_threshold"] == 0.5
    assert comp["snow_level_offset_m"] == 500.0
    assert tuple(comp["fields"]) == FIELDS
    assert comp["isobar_interval"] == {"default": 100.0}
    assert comp["isobar_major_interval"] == 500.0
    assert comp["daily_timezone"] == "Europe/Rome"
    assert comp["daily_window"] == "local_day"
    assert mod.palette_var(DAILY_ID) == "precipitation_24h"
    # il composito orario resta sulla sua palette
    assert mod.palette_var("__precip_snowlevel") == "precipitation"
    assert mod.is_daily_composite(DAILY_ID) is True
    assert mod.is_daily_composite("__precip_snowlevel") is False
    assert mod.is_daily_composite("precipitation") is False


@pytest.mark.parametrize("domain,region,expected", [
    ("ecmwf_ifs025", "italia", True),
    ("dwd_icon_eu", "italia", True),
    ("dwd_icon", "italia", True),
    ("meteofrance_arpege_world025", "italia", True),
    ("dwd_icon_d2", "italia", True),
    ("ecmwf_ifs025", "europa", False),
    ("ecmwf_ifs025", "north", False),
    ("ecmwf_ifs025", "domain", False),
    ("dwd_icon_eu", "europa", False),
    ("dwd_icon", "europa", False),
    ("meteofrance_arpege_world025", "europa", False),
    ("dwd_icon_d2", "europa", False),
    ("ncep_gfs013", "italia", True),
    ("ncep_gfs013", "europa", False),
    ("ncep_gfs013", "north", False),
    ("ncep_gfs013", "domain", False),
    ("ncep_gfs025", "italia", False),
])
def test_daily_gate_is_explicit(domain, region, expected):
    # multimodello 2026-12-30: 5 domini con gli 8 campi; ncep_gfs013 ammesso
    # SOLO al giornaliero e SOLO accumulo (3 campi di superficie, niente quota
    # neve); ncep_gfs025 (nessun campo di superficie) resta escluso.
    assert mod.composite_allowed(DAILY_ID, domain, region) is expected


def test_multimodel_composite_domains_set():
    """6 domini con quota neve su orario e giornaliero: i 5 storici (8 campi
    nello stesso frame) + ncep_gfs013 (5 campi di pressione proxy da
    ncep_gfs025, regrid bilineare nel motore). ncep_gfs025 escluso."""
    six = frozenset({"ecmwf_ifs025", "dwd_icon_eu", "dwd_icon",
                     "meteofrance_arpege_world025", "dwd_icon_d2",
                     "ncep_gfs013"})
    assert mod.PRECIP_SNOW_LEVEL_DOMAINS == six
    assert mod.PRECIP_SNOW_COMPOSITE_DOMAINS == six
    assert mod.COMPOSITE_DOMAINS["__precip_snowlevel"] == six
    assert mod.COMPOSITE_DOMAINS["__precip_snow_daily"] == six
    assert mod.PRECIP_SNOW_DAILY_DOMAINS == six
    assert mod.PRECIP_SNOW_DAILY_NO_SNOW_LEVEL_DOMAINS == frozenset()
    assert mod.PRECIP_SNOW_QUOTA_OPTIONAL_DOMAINS == frozenset({"ncep_gfs013"})
    assert "ncep_gfs025" not in mod.PRECIP_SNOW_DAILY_DOMAINS
    assert mod.COMPOSITE_REGIONS["__precip_snow_daily"] == frozenset({"italia"})
    assert mod.COMPOSITE_REGIONS["__precip_snowlevel"] == frozenset({"italia"})
    # GFS013 ora ha quota: orario e giornaliero ammessi solo su italia
    assert mod.composite_allowed("__precip_snowlevel",
                                 "ncep_gfs013", "italia") is True
    assert mod.composite_allowed("__precip_snow_daily",
                                 "ncep_gfs013", "italia") is True
    assert mod.composite_allowed("__precip_snowlevel",
                                 "ncep_gfs013", "europa") is False
    assert mod.composite_allowed("__precip_snow_daily",
                                 "ncep_gfs025", "italia") is False


def test_daily_fields_and_snow_level_availability_by_domain():
    """8 campi per tutti i 6 domini con quota (GFS013: 5 campi proxy da
    ncep_gfs025); flag di sorgente, quota opzionale per frame solo GFS013."""
    for dom in ("ecmwf_ifs025", "dwd_icon_d2", "ncep_gfs013"):
        assert mod.precip_snow_daily_fields(dom) == FIELDS
    for dom in ("ecmwf_ifs025", "dwd_icon_eu", "dwd_icon_d2",
                "ncep_gfs013"):
        assert mod.precip_snow_snow_level_available(dom) is True
    assert mod.precip_snow_snow_level_available("ncep_gfs025") is False
    assert mod.precip_snow_quota_optional("ncep_gfs013") is True
    assert mod.precip_snow_quota_optional("ecmwf_ifs025") is False
    assert mod.precip_snow_quota_optional("dwd_icon_d2") is False
    src = mod.snow_level_source_info("ncep_gfs013")
    assert src == {"source_domain": "ncep_gfs025", "resolution_deg": 0.25,
                   "regridded": True, "regrid": "bilinear"}
    for dom in ("ecmwf_ifs025", "dwd_icon_eu", "dwd_icon",
                "meteofrance_arpege_world025", "dwd_icon_d2"):
        s = mod.snow_level_source_info(dom)
        assert s["source_domain"] == "same_frame"
        assert s["resolution_deg"] is None
        assert s["regridded"] is False
    assert mod.PRECIP_SNOW_NO_LEVEL_REASON == "no_pressure_level_fields"
    assert mod.PRECIP_SNOW_QUOTA_MISSING_REASON == "gfs025_frame_missing"


def test_daily_composite_ready_needs_all_eight_fields():
    assert mod.composite_ready(DAILY_ID, list(FIELDS)) is True
    for missing in FIELDS:
        present = [f for f in FIELDS if f != missing]
        assert mod.composite_ready(DAILY_ID, present) is False, missing
    t0_fields = ["temperature_850hPa", "temperature_500hPa",
                 "geopotential_height_1000hPa", "geopotential_height_850hPa",
                 "geopotential_height_500hPa", "temperature_2m"]
    assert mod.composite_ready(DAILY_ID, t0_fields) is False


def test_daily_worker_task_is_never_per_frame():
    # _render_var_task non deve aprire frame per il giornaliero: skip esplicito
    mod._WORKER_STATE.clear()
    mod._WORKER_STATE.update({"scales": {}})
    res = mod._render_var_task(("nonexistent.om", DAILY_ID,
                                "2026-12-29T03:00Z", "2026-12-29T0300", None))
    assert res.get("skip") == "daily_post_pass"
    assert res.get("var") == DAILY_ID


def test_color_scale_precipitation_24h_is_18_band_mm24h():
    with open(SCALES_PATH, "r", encoding="utf-8-sig") as fh:
        scales = json.load(fh)["scales"]
    assert "precipitation_24h" in scales
    s = scales["precipitation_24h"]
    assert s["light"] == s["dark"]
    lv = s["light"]
    assert lv["type"] == "breakpoint"
    assert lv["unit"] == "mm"
    bp = [0, 0.5, 1, 2, 3, 5, 8, 12, 15, 20, 30, 40, 60, 80, 100, 125, 150, 200]
    assert lv["breakpoints"] == bp
    assert len(lv["colors"]) == 18
    assert all(bp[i] > bp[i - 1] for i in range(1, len(bp)))
    # stessi 18 colori della pioggia oraria; alpha 0 solo sulla prima banda
    assert lv["colors"] == scales["precipitation"]["light"]["colors"]
    assert [i for i, c in enumerate(lv["colors"]) if c[3] == 0] == [0]


def test_daily_scale_digest_includes_rain_snow_and_style():
    scales = mod.load_color_scales()
    base = mod.scale_sha256(scales, DAILY_ID)
    assert base and len(base) == 64
    # cambiare la scala pioggia 24h cambia il digest del giornaliero...
    mut = json.loads(json.dumps(scales))
    mut["precipitation_24h"]["light"]["colors"][3][0] ^= 255
    assert mod.scale_sha256(mut, DAILY_ID) != base
    # ...ma non quello della pioggia oraria
    assert mod.scale_sha256(mut, "precipitation") == mod.scale_sha256(
        scales, "precipitation")
    # la scala neve e' inclusa
    mut2 = json.loads(json.dumps(scales))
    mut2["snow_solid"]["light"]["colors"][3][0] ^= 255
    assert mod.scale_sha256(mut2, DAILY_ID) != base
    # lo stile (soglia neve raster) e' incluso
    old = mod.COMPOSITE_VARS[DAILY_ID]["digest_style"]
    try:
        mod.COMPOSITE_VARS[DAILY_ID]["digest_style"] = dict(
            old, snow_min_mm=0.5)
        assert mod.scale_sha256(scales, DAILY_ID) != base
    finally:
        mod.COMPOSITE_VARS[DAILY_ID]["digest_style"] = old
    assert mod.scale_sha256(scales, DAILY_ID) == base
    # il digest del composito orario e' cambiato rispetto al 500 m (policy 100 m)
    hourly = mod.COMPOSITE_VARS["__precip_snowlevel"]["digest_style"]
    assert hourly["isobar_interval"] == 100.0
    assert hourly["isobar_major_interval"] == 500.0


# --------------------------------------------------------------------------- #
# Regola di fase conservativa
# --------------------------------------------------------------------------- #
def test_precip_snow_daily_step_phase_is_conservative():
    # cella 0: sf .6, SWE .8 <= P 1 -> neve .8, pioggia .2
    # cella 1: sf .4 (mista) -> neve 0, pioggia = P = 2.0 (SWE NON va in neve)
    # cella 2: sf .9, SWE .4 <= P .5 -> neve .4, pioggia .1
    # cella 3: P 0 -> tutto 0
    p = np.array([[1.0, 2.0, 0.5, 0.0]])
    swe = np.array([[0.8, 1.5, 0.4, 0.1]])
    sf = np.array([[0.6, 0.4, 0.9, float("nan")]])
    t850 = np.array([[5.0, 5.0, 5.0, 5.0]])
    t500 = np.array([[-15.0, -15.0, -15.0, -15.0]])
    z1000 = np.array([[100.0, 100.0, 100.0, 100.0]])
    z850 = np.array([[1500.0, 1500.0, 1500.0, 1500.0]])
    z500 = np.array([[5500.0, 5500.0, 5500.0, 5500.0]])
    f = mod.precip_snow_daily_step(p, swe, sf, t850, t500, z1000, z850, z500)
    assert f["snow_step"][0] == pytest.approx([0.8, 0.0, 0.4, 0.0])
    assert f["rain_step"][0] == pytest.approx([0.2, 2.0, 0.1, 0.0])
    assert f["snow_mask"][0].tolist() == [True, False, True, False]
    assert f["precip"][0] == pytest.approx([1.0, 2.0, 0.5, 0.0])
    # conservazione esatta rain + snow == precip
    assert np.allclose(f["rain_step"] + f["snow_step"], f["precip"])
    # quota neve: T850 5, T500 -15, Z850 1500, Z500 5500 -> FL 2500 -> 2000
    assert f["snow_level"][0] == pytest.approx([2000.0] * 4)


def test_precip_snow_daily_step_swe_above_precip_stays_exact():
    # SWE puo' superare di poco P: rain negativa minima, somma ancora esatta
    p = np.array([[0.5]])
    swe = np.array([[0.6]])
    sf = np.array([[0.8]])
    f = mod.precip_snow_daily_step(
        p, swe, sf, np.array([[5.0]]), np.array([[-15.0]]),
        np.array([[100.0]]), np.array([[1500.0]]), np.array([[5500.0]]))
    assert f["snow_step"][0, 0] == pytest.approx(0.6)
    assert f["rain_step"][0, 0] == pytest.approx(-0.1)
    assert f["rain_step"][0, 0] + f["snow_step"][0, 0] == pytest.approx(0.5)


def test_precip_snow_daily_step_nan_and_negative_inputs():
    p = np.array([[np.nan, -1.0, 0.5, 2.0]])
    swe = np.array([[np.nan, 0.0, 0.4, np.nan]])
    sf = np.array([[np.nan, 0.9, 0.9, 0.9]])
    f = mod.precip_snow_daily_step(
        p, swe, sf, np.array([[5.0, 5.0, 5.0, 5.0]]),
        np.array([[-15.0, -15.0, -15.0, -15.0]]),
        np.array([[100.0, 100.0, 100.0, 100.0]]),
        np.array([[1500.0, 1500.0, 1500.0, 1500.0]]),
        np.array([[5500.0, 5500.0, 5500.0, 5500.0]]))
    # NaN e precipitazione negativa -> 0; SWE NaN -> 0 (niente neve)
    assert f["precip"][0] == pytest.approx([0.0, 0.0, 0.5, 2.0])
    assert f["snow_step"][0] == pytest.approx([0.0, 0.0, 0.4, 0.0])
    assert f["rain_step"][0] == pytest.approx([0.0, 0.0, 0.1, 2.0])
    assert np.allclose(f["rain_step"] + f["snow_step"], f["precip"])


# --------------------------------------------------------------------------- #
# Giorni civili Europe/Rome e passi 3 h / 6 h
# --------------------------------------------------------------------------- #
def _utc(s):
    return mod.parse_valid_time_utc(s)


def test_parse_valid_time_utc_accepts_z_and_colon():
    t1 = _utc("2026-12-29T03:00Z")
    t2 = _utc("2026-12-29T03:00:00Z")
    t3 = _utc("2026-12-29T03:00:00+00:00")
    assert t1 == t2 == t3
    assert t1.hour == 3 and t1.tzinfo == dt.timezone.utc
    assert _utc("") is None and _utc("boh") is None


def test_local_day_overlaps_midnight_split():
    # 21-24Z = 22-01 locali: 2 h al giorno che finisce, 1 h al successivo
    a = _utc("2026-12-30T21:00Z")
    b = _utc("2026-12-31T00:00Z")
    assert mod.local_day_overlaps(a, b, "Europe/Rome") == [
        ("2026-12-30", 2.0), ("2026-12-31", 1.0)]
    # 23Z-23Z UTC = giorno civile locale intero (24 h in inverno)
    c = _utc("2026-12-29T23:00Z")
    d = _utc("2026-12-30T23:00Z")
    assert mod.local_day_overlaps(c, d, "Europe/Rome") == [
        ("2026-12-30", 24.0)]
    # passo da 6 h 18-24Z = 19-01 locali: 5 h + 1 h
    e = _utc("2027-01-04T18:00Z")
    f = _utc("2027-01-05T00:00Z")
    assert mod.local_day_overlaps(e, f, "Europe/Rome") == [
        ("2027-01-04", 5.0), ("2027-01-05", 1.0)]
    assert mod.local_day_overlaps(b, a, "Europe/Rome") == []


def test_local_day_hours_handles_dst_23_and_25():
    assert mod.local_day_hours("2026-12-30", "Europe/Rome") == pytest.approx(24.0)
    # primavera: ultima domenica di marzo (29/03/2027) = 23 h
    assert mod.local_day_hours("2027-03-28", "Europe/Rome") == pytest.approx(23.0)
    # autunno: ultima domenica di ottobre (31/10/2027) = 25 h
    assert mod.local_day_hours("2027-10-31", "Europe/Rome") == pytest.approx(25.0)
    # 23-23Z UTC del giorno DST = 23 h reali ripartite sul giorno locale
    a = _utc("2027-03-27T23:00Z")
    b = _utc("2027-03-28T22:00Z")
    assert mod.local_day_overlaps(a, b, "Europe/Rome") == [
        ("2027-03-28", 23.0)]


def test_ecmwf_step_hours_3h_until_144_then_6h():
    ref = _utc("2026-12-29T00:00Z")
    assert mod.ecmwf_step_hours(_utc("2026-12-29T03:00Z"), ref) == 3.0
    assert mod.ecmwf_step_hours(_utc("2027-01-04T00:00Z"), ref) == 3.0  # T+144
    assert mod.ecmwf_step_hours(_utc("2027-01-04T06:00Z"), ref) == 6.0  # T+150
    assert mod.ecmwf_step_hours(_utc("2027-01-05T18:00Z"), ref) == 6.0
    # senza reference_time: differenza dal frame precedente
    assert mod.ecmwf_step_hours(_utc("2026-12-29T03:00Z"), None,
                                _utc("2026-12-29T00:00Z")) == 3.0
    assert mod.ecmwf_step_hours(_utc("2027-01-04T06:00Z"), None,
                                _utc("2027-01-04T00:00Z")) == 6.0
    assert mod.ecmwf_step_hours(_utc("2026-12-29T00:00Z"), None, None) == 0.0


def test_precip_snow_step_hours_multimodel_from_real_spacing():
    """Durata del passo per dominio (manifest live 2026-12-30):
    ECMWF resta sulla regola 3 h -> 6 h; DWD/ARPEGE usano la differenza reale
    fra valid_time consecutivi (1 h, poi 3 h dove il modello cambia passo)."""
    ref = _utc("2026-12-30T06:00Z")
    # ECMWF: invariato (3 h fino a T+144, 6 h dopo), anche senza prev
    e = _utc("2026-12-29T00:00Z")
    assert mod.precip_snow_step_hours(
        _utc("2026-12-29T03:00Z"), e, None, domain="ecmwf_ifs025") == 3.0
    assert mod.precip_snow_step_hours(
        _utc("2027-01-04T06:00Z"), e, None, domain="ecmwf_ifs025") == 6.0
    assert mod.precip_snow_step_hours(
        _utc("2027-01-04T06:00Z"), e, _utc("2027-01-04T00:00Z"),
        domain="ecmwf_ifs025") == 6.0
    # dwd_icon_eu: 1 h fino a T+78, poi 3 h (T+81..120)
    assert mod.precip_snow_step_hours(
        _utc("2026-12-30T07:00Z"), ref, ref, domain="dwd_icon_eu") == 1.0
    # senza frame precedente il passo non e' deducibile -> 0 (frame saltato)
    assert mod.precip_snow_step_hours(
        _utc("2026-12-30T07:00Z"), ref, None, domain="dwd_icon_eu") == 0.0
    assert mod.precip_snow_step_hours(
        _utc("2027-01-02T12:00Z"), ref, _utc("2027-01-02T09:00Z"),
        domain="dwd_icon_eu") == 3.0
    # dwd_icon (1 h) e dwd_icon_d2 (1 h)
    assert mod.precip_snow_step_hours(
        _utc("2026-12-30T07:00Z"), ref, ref, domain="dwd_icon") == 1.0
    assert mod.precip_snow_step_hours(
        _utc("2026-12-30T10:00Z"), _utc("2026-12-30T09:00Z"),
        _utc("2026-12-30T09:00Z"), domain="dwd_icon_d2") == 1.0
    # ARPEGE: 1 h fino a T+48, poi 3 h (T+51..72)
    assert mod.precip_snow_step_hours(
        _utc("2026-12-30T07:00Z"), ref, ref,
        domain="meteofrance_arpege_world025") == 1.0
    assert mod.precip_snow_step_hours(
        _utc("2027-01-01T09:00Z"), ref, _utc("2027-01-01T06:00Z"),
        domain="meteofrance_arpege_world025") == 3.0
    # non ECMWF senza frame precedente: passo non deducibile -> 0 (saltato)
    assert mod.precip_snow_step_hours(
        _utc("2026-12-30T07:00Z"), ref, None, domain=None) == 0.0
    # T+0 -> 0 per tutti
    assert mod.precip_snow_step_hours(
        ref, ref, None, domain="dwd_icon_eu") == 0.0
    assert mod.precip_snow_step_hours(None, ref, ref, domain="dwd_icon") == 0.0


def test_precip_snow_daily_step_valid_mask_marks_nan_cells():
    # griglia 1x4: cella 0 valida con neve, cella 1 NaN (fuori dominio D2),
    # cella 2 valida con pioggia, cella 3 P valida e SWE NaN (resta valida)
    p = np.array([[1.0, np.nan, 2.0, 0.5]])
    swe = np.array([[0.8, np.nan, 0.0, np.nan]])
    sf = np.array([[0.6, np.nan, 0.0, 0.9]])
    f = mod.precip_snow_daily_step(
        p, swe, sf, np.full((1, 4), 5.0), np.full((1, 4), -15.0),
        np.full((1, 4), 100.0), np.full((1, 4), 1500.0),
        np.full((1, 4), 5500.0))
    assert f["valid"][0].tolist() == [True, False, True, True]
    assert f["precip"][0] == pytest.approx([1.0, 0.0, 2.0, 0.5])
    assert f["snow_step"][0] == pytest.approx([0.8, 0.0, 0.0, 0.0])
    assert f["rain_step"][0] == pytest.approx([0.2, 0.0, 2.0, 0.5])
    assert np.isnan(f["snow_level"][0, 1])
    assert f["snow_level"][0, 0] == pytest.approx(2000.0)


def test_accumulate_daily_nan_cells_do_not_count_as_no_snow():
    """Una cella NaN (fuori dominio) resta a hours_valid 0: non entra negli
    accumuli ne' viene letta come 0 mm."""
    p = np.array([[2.0, np.nan]])
    swe = np.array([[1.0, np.nan]])
    sf = np.array([[0.8, np.nan]])
    f = mod.precip_snow_daily_step(
        p, swe, sf, np.full((1, 2), 5.0), np.full((1, 2), -15.0),
        np.full((1, 2), 100.0), np.full((1, 2), 1500.0),
        np.full((1, 2), 5500.0))
    steps = [("2027-01-05T03:00Z", 3.0, f),
             ("2027-01-05T06:00Z", 3.0, f)]
    acc = mod.accumulate_precip_snow_daily(steps, min_day_hours=0.0)
    D = acc["days"]["2027-01-05"]
    assert D["hours_valid"][0, 0] == pytest.approx(6.0)
    assert D["hours_valid"][0, 1] == pytest.approx(0.0)
    assert D["snow"][0, 0] == pytest.approx(2.0)
    assert D["rain"][0, 0] == pytest.approx(2.0)
    assert D["snow"][0, 1] == pytest.approx(0.0)
    assert D["ptotal"][0, 1] == pytest.approx(0.0)
    assert not D["snow_mask"][0, 1]
    assert not np.isfinite(D["sl_min"][0, 1])
    assert D["max_rate"][0, 1] == pytest.approx(0.0)


def _step(vt, step_h, precip, snow_step=None, rain_step=None, mask=None,
          sl=None):
    p = np.asarray(precip, dtype=np.float64)
    if snow_step is None:
        snow_step = np.zeros_like(p)
    snow_step = np.asarray(snow_step, dtype=np.float64)
    if rain_step is None:
        rain_step = p - snow_step
    rain_step = np.asarray(rain_step, dtype=np.float64)
    if mask is None:
        mask = snow_step > 0.0
    mask = np.asarray(mask, dtype=bool)
    if sl is None:
        sl = np.full(p.shape, np.nan)
    return (vt, step_h, {"precip": p, "snow_step": snow_step,
                         "rain_step": rain_step, "snow_mask": mask,
                         "snow_level": np.asarray(sl, dtype=np.float64)})


def test_accumulate_daily_24h_matches_manual_split_of_3h_steps():
    # pioggia uniforme 3 mm/passo 3 h: 9 passi da 00Z 30/12 a 00Z 31/12.
    # Il giorno civile 30/12 locale (Europe/Rome, UTC+1 inverno) e' la finestra
    # 29/12T23Z -> 30/12T23Z: il passo che termina 30/12T00Z (21-24Z) da' 1 h
    # al giorno 30 (00-01 locali) e 2 h al 29; il passo che termina 31/12T00Z
    # da' 2 h al 30 (22-24 locali) e 1 h al 31.
    times = ["2026-12-30T00:00Z", "2026-12-30T03:00Z",
             "2026-12-30T06:00Z", "2026-12-30T09:00Z",
             "2026-12-30T12:00Z", "2026-12-30T15:00Z",
             "2026-12-30T18:00Z", "2026-12-30T21:00Z",
             "2026-12-31T00:00Z"]
    steps = [_step(t, 3.0, np.array([[3.0]])) for t in times]
    acc = mod.accumulate_precip_snow_daily(steps, min_day_hours=6.0)
    days = acc["days"]
    # 29/12 locale: 22-24 = 2 h (2 mm) -> sotto 6 h: omesso
    assert "2026-12-29" not in days
    assert any(o["date"] == "2026-12-29" for o in acc["omitted"])
    # 30/12 locale: 00-24 = 24 h -> 24 mm
    D = days["2026-12-30"]
    assert D["hours"] == pytest.approx(24.0)
    assert D["partial"] is False and D["complete"] is True
    assert D["ptotal"][0, 0] == pytest.approx(24.0)
    assert D["rain"][0, 0] == pytest.approx(24.0)
    assert D["snow"][0, 0] == pytest.approx(0.0)
    assert D["expected_hours"] == pytest.approx(24.0)
    # 31/12 locale: 00-01 = 1 h -> 1 mm -> omesso (< 6 h)
    assert "2026-12-31" not in days
    # conservazione: la somma di TUTTI gli step (9 x 3 = 27 mm) si ripartisce
    # fra i giorni senza perdite ne' doppi conteggi
    total_kept = sum(float(np.nansum(d["ptotal"])) for d in days.values())
    total_omitted = sum(o["hours_covered"] for o in acc["omitted"]) * 1.0
    assert total_kept + total_omitted == pytest.approx(9 * 3.0)
    # somma manuale con i pesi di sovrapposizione
    manual = 0.0
    for t in times:
        end = _utc(t)
        for day, ov in mod.local_day_overlaps(
                end - dt.timedelta(hours=3), end, "Europe/Rome"):
            if day == "2026-12-30":
                manual += 3.0 * (ov / 3.0)
    assert D["ptotal"][0, 0] == pytest.approx(manual)


def test_accumulate_daily_6h_steps_and_fractional_weights():
    # passi da 6 h: 2 mm/passo; giorno 5/1 locale = 19Z 4/1 -> 19Z 5/1
    times = ["2027-01-04T18:00Z", "2027-01-05T00:00Z", "2027-01-05T06:00Z",
             "2027-01-05T12:00Z", "2027-01-05T18:00Z",
             "2027-01-06T00:00Z", "2027-01-06T06:00Z", "2027-01-06T12:00Z",
             "2027-01-06T18:00Z"]
    steps = [_step(t, 6.0, np.array([[2.0]])) for t in times]
    acc = mod.accumulate_precip_snow_daily(steps, min_day_hours=6.0)
    D = acc["days"]["2027-01-05"]
    # 1/6 di 2 (passo che finisce 00Z: 00-01 locali) + 3 passi interi (6)
    # + 5/6 di 2 (passo che finisce 6/1 00Z: 19-24 locali) = 8 mm, 24 h
    assert D["ptotal"][0, 0] == pytest.approx(2.0 * (1 / 6 + 1 + 1 + 1 + 5 / 6))
    assert D["hours"] == pytest.approx(24.0)
    assert D["partial"] is False
    assert D["max_rate"][0, 0] == pytest.approx(2.0 / 6.0)


def test_accumulate_daily_omits_1h_day_like_13_01_full_run():
    # run completo: il passo 6 h che termina 13/1 00Z copre 12/1 19-01
    # locali: 5 h al 12/1 e solo 1 h al 13/1 -> entrambi < 6 h, omessi
    steps = [_step("2027-01-13T00:00Z", 6.0, np.array([[1.0]]))]
    acc = mod.accumulate_precip_snow_daily(steps, min_day_hours=6.0)
    assert acc["days"] == {}
    omitted = {o["date"]: o for o in acc["omitted"]}
    assert set(omitted) == {"2027-01-12", "2027-01-13"}
    assert omitted["2027-01-12"]["hours_covered"] == pytest.approx(5.0)
    assert omitted["2027-01-13"]["hours_covered"] == pytest.approx(1.0)
    assert "hours_covered<6" in omitted["2027-01-13"]["reason"]


def test_accumulate_daily_snow_sl_tracking_and_rate():
    # griglia 1x2: cella 0 neve, cella 1 pioggia
    p = np.array([[1.5, 1.5]])
    steps = [
        _step("2027-01-05T03:00Z", 3.0, p,
              snow_step=np.array([[1.0, 0.0]]),
              sl=np.array([[1200.0, 700.0]])),
        # passo con neve ma quota non definita (NaN): non deve cancellare 900
        _step("2027-01-05T06:00Z", 3.0, p,
              snow_step=np.array([[2.0, 0.0]]), mask=np.array([[True, False]]),
              sl=np.array([[900.0, 800.0]])),
        _step("2027-01-05T09:00Z", 3.0, p,
              snow_step=np.array([[0.5, 0.0]]), mask=np.array([[True, False]]),
              sl=np.array([[np.nan, 650.0]])),
    ]
    acc = mod.accumulate_precip_snow_daily(steps, min_day_hours=0.0)
    D = acc["days"]["2027-01-05"]
    # le 3 celle-ora sono 06-09Z? no: 03Z=00-03Z (local 01-04), 06Z=03-06Z,
    # 09Z=06-09Z: tutte dentro il 5/1 locale
    assert D["snow"][0, 0] == pytest.approx(3.5)
    assert D["snow"][0, 1] == pytest.approx(0.0)
    # pioggia conservativa = P - neve: 0.5 + (-0.5) + 1.0 = 1.0
    assert D["rain"][0, 0] == pytest.approx(1.0)
    assert D["rain"][0, 1] == pytest.approx(4.5)
    assert D["rain"][0, 0] + D["snow"][0, 0] == pytest.approx(4.5)
    assert D["snow_mask"][0, 0] and not D["snow_mask"][0, 1]
    # minimo definito fra i passi con neve (ignora il NaN del terzo passo)
    assert D["snow_min_sl"][0, 0] == pytest.approx(900.0)
    assert D["snow_sl_undefined"][0, 0]
    assert not D["snow_sl_undefined"][0, 1]
    # sl_min su tutti i passi (anche senza neve): 650 in cella 1
    assert D["sl_min"][0, 0] == pytest.approx(900.0)
    assert D["sl_min"][0, 1] == pytest.approx(650.0)
    # intensita' max: 1.5 mm / 3 h = 0.5 mm/h; neve max 2.0/3 = 0.667
    assert D["max_rate"][0, 0] == pytest.approx(0.5)
    assert D["max_snow_rate"][0, 0] == pytest.approx(2.0 / 3.0)


# --------------------------------------------------------------------------- #
# sectors.json: caso sintetico + geografia reale
# --------------------------------------------------------------------------- #
def test_build_daily_sector_document_synthetic_case():
    # griglia 2x3; settore 0 = (0,0),(0,1); settore 1 = resto
    sector_grid = np.array([[0, 0, 1], [1, 1, 1]], dtype=np.int16)
    dem = np.array([[100.0, 400.0, 800.0],
                    [300.0, 900.0, 1500.0]])
    lats = np.array([40.0, 40.25])
    lons = np.array([10.0, 10.25, 10.5])
    shape = (2, 3)
    inf = np.full(shape, np.inf)
    D = {
        "rain": np.array([[0.0, 0.0, 5.0], [8.0, 0.0, 0.0]]),
        "snow": np.array([[5.0, 2.0, 0.0], [0.0, 0.0, 0.0]]),
        "ptotal": np.array([[5.0, 2.0, 5.0], [8.0, 0.0, 0.0]]),
        "hours": 24.0, "steps": [["2027-01-05T03:00Z", 3.0]],
        "snow_mask": np.array([[True, True, False], [False, False, False]]),
        "snow_min_sl": np.array([[1200.0, 900.0, np.inf],
                                 [500.0, np.inf, np.inf]]),
        "snow_sl_undefined": np.zeros(shape, dtype=bool),
        "sl_min": np.array([[1200.0, 900.0, 1100.0],
                            [500.0, 2000.0, 1800.0]]),
        "max_rate": np.array([[1.0, 0.5, 0.2], [2.5, 0.0, 0.0]]),
        "max_snow_rate": np.array([[1.0, 0.4, 0.0], [0.0, 0.0, 0.0]]),
        "expected_hours": 24.0, "partial": False, "complete": True,
    }
    acc = {"tz": "Europe/Rome", "days": {"2027-01-05": D}, "omitted": []}
    doc = mod.build_daily_sector_document(
        acc, sector_grid, dem, lats, lons,
        reference_time="2027-01-05T00:00:00Z", run_id="20270105T000000Z",
        domain="ecmwf_ifs025", region="italia",
        files={"2027-01-05": {"file": "2027-01-05T0000.webp",
                              "valid_time": "2027-01-05T00:00Z"}},
        snow_threshold=0.5, offset_m=500.0)
    assert doc["schema"] == "meteorisk.precip_snow_daily/1"
    assert doc["timezone"] == "Europe/Rome" and doc["window"] == "local_day"
    assert doc["sectors"] == list(mod.DAILY_SECTORS)
    assert doc["sector_cell_counts"] == {
        "Nord": 2, "Centro Tirreno": 4, "Centro Adriatico": 0, "Sud": 0,
        "Sicilia": 0, "Sardegna": 0}
    assert len(doc["rows"]) == 6
    assert doc["days"][0]["date"] == "2027-01-05"
    assert doc["days"][0]["token"] == "2027-01-05T00:00Z"
    assert doc["days"][0]["file"] == "2027-01-05T0000.webp"
    assert doc["days"][0]["hours_covered"] == 24.0
    assert doc["days"][0]["partial"] is False
    nord = [r for r in doc["rows"] if r["sector"] == "Nord"][0]
    # cella piu' bassa con neve = (0,0) DEM 100 m, lat 40.0 lon 10.0
    assert nord["snow_cells"] == 2 and nord["cells"] == 2
    assert nord["max_snow_mm"] == pytest.approx(5.0)
    assert nord["snow_mm_area_total"] == pytest.approx(7.0)
    assert nord["rain_mm_area_total"] == pytest.approx(0.0)
    assert nord["rain_mean_mm"] == pytest.approx(0.0)
    assert nord["max_rain_mm"] == pytest.approx(0.0)
    assert nord["snow_min_altitude_m"] == 100
    assert nord["snow_min_alt_lat"] == pytest.approx(40.0)
    assert nord["snow_min_alt_lon"] == pytest.approx(10.0)
    assert nord["sl_min_on_snow_m"] == 900
    assert nord["sl_med_on_snow_m"] == 1050
    assert nord["sl_min_at_lowest_snow_cell_m"] == 1200
    assert nord["lowest_snow_cell_dz_sl_minus_alt"] == 1100
    assert nord["snow_cells_sl_undefined"] == 0
    assert nord["sl_min_sector_all_m"] == 900  # min su tutto il settore (celle 0)
    assert nord["max_rate_mm_h"] == pytest.approx(1.0)
    assert nord["max_snow_rate_mm_h"] == pytest.approx(1.0)
    # Centro Tirreno (sector 1): 4 celle, pioggia 5+8=13, nessuna neve
    ct = [r for r in doc["rows"] if r["sector"] == "Centro Tirreno"][0]
    assert ct["cells"] == 4 and ct["snow_cells"] == 0
    assert ct["snow_min_altitude_m"] is None
    assert ct["sl_min_on_snow_m"] is None
    assert ct["lowest_snow_cell_dz_sl_minus_alt"] is None
    assert ct["snow_mm_area_total"] == 0.0
    assert ct["rain_mm_area_total"] == pytest.approx(13.0)
    assert ct["max_rain_mm"] == pytest.approx(8.0)
    assert ct["max_rate_mm_h"] == pytest.approx(2.5)
    assert ct["sl_min_sector_all_m"] == 500
    # settore senza celle ne' pioggia (Centro Adriatico): campi neve null
    ca = [r for r in doc["rows"] if r["sector"] == "Centro Adriatico"][0]
    assert ca["cells"] == 0 and ca["snow_cells"] == 0
    assert ca["snow_min_altitude_m"] is None
    assert ca["rain_mm_area_total"] == 0.0
    # settore senza celle: nessun crash, totali a 0 e quota null
    sic = [r for r in doc["rows"] if r["sector"] == "Sicilia"][0]
    assert sic["cells"] == 0 and sic["snow_cells"] == 0
    assert sic["max_rate_mm_h"] == 0.0
    assert sic["snow_min_altitude_m"] is None


def test_ecmwf_workflow_checkout_includes_geography_for_sectors():
    """Il post-pass giornaliero legge data/geography: senza quelle nel
    sparse-checkout del job engine sectors.json non viene prodotto (misurato
    sulla run 52512087830: 0 B, 'No such file regions_data.json')."""
    wf = os.path.join(REPO_ROOT, ".github", "workflows",
                      "forecast-maps-ecmwf.yml")
    txt = open(wf, "r", encoding="utf-8").read()
    assert "data/geography" in txt
    # la riga deve stare nel blocco sparse-checkout del job engine (il gate ha
    # un checkout proprio con il solo scripts/forecast_v2)
    eng = txt.index("\n  engine:\n")
    i = txt.index("sparse-checkout: |", eng)
    block = txt[i:i + 400]
    assert "data/geography" in block
    assert "scripts/forecast_v2" in block
    assert "data/climate" in block


def test_italy_sector_geometry_matches_client_macro_areas():
    """Geografia reale del repo: 6 macro-aree ITALIA_AREAS, 533 celle Italia
    sul crop ECMWF 0.25 (49x43 da 36.5N 6.5E), conteggi 220/87/44/96/44/42."""
    cg = {"nx": 49, "ny": 43, "latMin": 36.5, "lonMin": 6.5,
          "dx": 0.25, "dy": 0.25}
    grid, dem, lats, lons = mod.italy_sector_geometry(cg)
    assert grid.shape == (43, 49)
    counts = {s: int((grid == i).sum())
              for i, s in enumerate(mod.DAILY_SECTORS)}
    assert counts == {"Nord": 220, "Centro Tirreno": 87,
                      "Centro Adriatico": 44, "Sud": 96, "Sicilia": 44,
                      "Sardegna": 42}
    assert int((grid >= 0).sum()) == 533
    # DEM media della cella 45.25N 8.25E (Piemonte): ~160 m (report App. A)
    j = int(round((45.25 - 36.5) / 0.25))
    i = int(round((8.25 - 6.5) / 0.25))
    assert 100.0 <= float(dem[j, i]) <= 300.0
    # cella in mezzo al mare (Tirreno) non e' in nessun settore
    jm = int(round((40.0 - 36.5) / 0.25))
    im = int(round((12.0 - 6.5) / 0.25))
    assert grid[jm, im] == -1


def test_italy_sector_geometry_fast_matches_and_skips_dem():
    """La geometria vettoriale da' gli stessi numeri (533 celle, conteggi
    220/87/44/96/44/42) e ``with_dem=False`` restituisce zmean None (serve ai
    totali di copertura D2, dove il DEM non serve)."""
    cg = {"nx": 49, "ny": 43, "latMin": 36.5, "lonMin": 6.5,
          "dx": 0.25, "dy": 0.25}
    mod._GEO_CACHE.pop("grid", None)
    grid, dem, lats, lons = mod.italy_sector_geometry(cg, with_dem=False)
    assert dem is None
    assert int((grid >= 0).sum()) == 533
    grid2, dem2, _l, _lo = mod.italy_sector_geometry(cg)
    assert np.array_equal(grid, grid2)
    assert dem2 is not None and dem2.shape == (43, 49)
    counts = {s: int((grid2 == i).sum()) for i, s in enumerate(mod.DAILY_SECTORS)}
    assert counts == {"Nord": 220, "Centro Tirreno": 87, "Centro Adriatico": 44,
                      "Sud": 96, "Sicilia": 44, "Sardegna": 42}


def test_daily_domain_coverage_dwd_icon_eu_is_complete():
    """icon_eu 0.0625: il crop italia copre tutto il bbox (36.5..47.2N,
    6.5..18.6E) -> complete True, zero celle fuori bbox."""
    cg = {"nx": 194, "ny": 172, "latMin": 36.5, "lonMin": 6.5,
          "dx": 0.0625, "dy": 0.0625}
    grid, _dem, _la, _lo = mod.italy_sector_geometry(cg)
    cov = mod.daily_domain_coverage(cg, grid)
    assert cov["complete"] is True
    assert cov["sectors_outside_bbox"] == []
    assert cov["sectors_partial_bbox"] == []
    assert sum(cov["sector_cells_total"].values()) == int((grid >= 0).sum()) == 8492
    assert cov["sector_cells_total"] == cov["sector_cells_in_region"]
    assert all(v == 0 for v in cov["sector_cells_outside_bbox"].values())


def test_daily_domain_coverage_dwd_icon_d2_flags_outside_domain():
    """D2 (0.02 gradi): il crop italia si ferma a 43,18N e la griglia nativa
    a rombo ha NaN fuori dominio. La copertura si misura sulla griglia italia
    COMPLETA 536x606: Sud/Sicilia/Sardegna sono fuori bbox (null, non 0)."""
    cg = {"nx": 606, "ny": 202, "latMin": 43.18, "lonMin": 6.5,
          "dx": 0.02, "dy": 0.02}
    grid, _dem, _la, _lo = mod.italy_sector_geometry(cg)
    cov = mod.daily_domain_coverage(cg, grid)
    assert cov["complete"] is False
    assert cov["full_grid"] == {"nx": 606, "ny": 536, "latMin": 36.5,
                                "lonMin": 6.5, "dx": 0.02, "dy": 0.02}
    assert cov["sector_cells_total"] == {
        "Nord": 34550, "Centro Tirreno": 13401, "Centro Adriatico": 6727,
        "Sud": 15398, "Sicilia": 6545, "Sardegna": 6369}
    assert cov["sector_cells_in_region"]["Sud"] == 0
    assert cov["sector_cells_in_region"]["Sicilia"] == 0
    assert cov["sector_cells_in_region"]["Sardegna"] == 0
    assert cov["sectors_outside_bbox"] == ["Sud", "Sicilia", "Sardegna"]
    # il Nord e' tutto a nord di 43,18N (nessuna cella fuori bbox); Centro
    # Tirreno e Centro Adriatico sono tagliati dal bordo sud del crop D2.
    assert cov["sectors_partial_bbox"] == ["Centro Tirreno",
                                           "Centro Adriatico"]
    assert cov["sector_cells_outside_bbox"]["Sud"] == 15398
    assert cov["sector_cells_outside_bbox"]["Nord"] == 0


def test_sector_document_d2_outside_domain_is_null_not_zero():
    """Con copertura D2 e celle NaN fuori dominio: i settori fuori bbox hanno
    outside_domain True e statistiche NULL (mai 0 = nessuna neve); le celle
    NaN dentro il crop (bordo est) sono cells_no_data e non entrano nelle
    statistiche."""
    # griglia 2x2: settore 0 (Nord) = tutte e 2 le righe? usiamo 1 settore
    # pieno + uno fuori copertura tramite coverage esplicita.
    sector_grid = np.array([[0, 0], [0, -1]], dtype=np.int16)
    dem = np.array([[500.0, 400.0], [300.0, 0.0]])
    lats = np.array([44.0, 44.25])
    lons = np.array([10.0, 10.25])
    shape = (2, 2)
    # cella (0,0) neve 2 mm, cella (0,1) NaN (hours_valid 0), (1,0) pioggia
    D = {
        "rain": np.array([[0.0, 0.0], [3.0, 0.0]]),
        "snow": np.array([[2.0, 0.0], [0.0, 0.0]]),
        "ptotal": np.array([[2.0, 0.0], [3.0, 0.0]]),
        "hours": 6.0, "steps": [["2027-01-05T03:00Z", 3.0]],
        "hours_valid": np.array([[6.0, 0.0], [6.0, 0.0]]),
        "snow_mask": np.array([[True, False], [False, False]]),
        "snow_min_sl": np.array([[1200.0, np.inf], [np.inf, np.inf]]),
        "snow_sl_undefined": np.zeros(shape, dtype=bool),
        "sl_min": np.array([[1200.0, np.inf], [800.0, np.inf]]),
        "max_rate": np.array([[0.33, 0.0], [0.5, 0.0]]),
        "max_snow_rate": np.array([[0.33, 0.0], [0.0, 0.0]]),
        "expected_hours": 6.0, "partial": True, "complete": False,
    }
    acc = {"tz": "Europe/Rome", "days": {"2027-01-05": D}, "omitted": []}
    coverage = {
        "complete": False,
        "sector_cells_in_region": {"Nord": 3, "Centro Tirreno": 0,
                                   "Centro Adriatico": 0, "Sud": 0,
                                   "Sicilia": 0, "Sardegna": 0},
        "sector_cells_total": {"Nord": 4, "Centro Tirreno": 1,
                               "Centro Adriatico": 1, "Sud": 10,
                               "Sicilia": 10, "Sardegna": 10},
        "sector_cells_outside_bbox": {"Nord": 1, "Centro Tirreno": 1,
                                      "Centro Adriatico": 1, "Sud": 10,
                                      "Sicilia": 10, "Sardegna": 10},
        "sectors_outside_bbox": ["Centro Tirreno", "Centro Adriatico", "Sud",
                                 "Sicilia", "Sardegna"],
        "sectors_partial_bbox": ["Nord"],
    }
    doc = mod.build_daily_sector_document(
        acc, sector_grid, dem, lats, lons,
        reference_time="2027-01-05T00:00:00Z", run_id="R1",
        domain="dwd_icon_d2", region="italia",
        files={"2027-01-05": {"file": "2027-01-05T0000.webp",
                              "valid_time": "2027-01-05T00:00Z"}},
        snow_threshold=0.5, offset_m=500.0, coverage=coverage)
    assert doc["domain_coverage"] == coverage
    assert doc["sector_cell_counts"]["Nord"] == 3
    nord = [r for r in doc["rows"] if r["sector"] == "Nord"][0]
    # 3 celle nel crop, 1 NaN -> osservate 2 su 4 totali (1 fuori bbox)
    assert nord["cells"] == 3 and nord["cells_total"] == 4
    assert nord["cells_observed"] == 2 and nord["cells_no_data"] == 1
    assert nord["cells_outside_domain"] == 1
    assert nord["coverage_fraction"] == pytest.approx(0.5)
    assert nord["outside_domain"] is False and nord["partial_domain"] is True
    # statistiche solo sulle 2 celle osservate: max snow 2 sul Nord (non 0)
    assert nord["snow_cells"] == 1
    assert nord["max_snow_mm"] == pytest.approx(2.0)
    assert nord["rain_mm_area_total"] == pytest.approx(3.0)
    assert nord["snow_min_altitude_m"] == 500
    # Sud: nessuna cella in regione, fuori dominio -> tutti NULL, mai 0
    sud = [r for r in doc["rows"] if r["sector"] == "Sud"][0]
    assert sud["cells"] == 0 and sud["cells_total"] == 10
    assert sud["outside_domain"] is True
    assert sud["null_reason"] == "outside_domain"
    assert sud["cells_observed"] == 0
    assert sud["coverage_fraction"] == 0.0
    for k in ("snow_cells", "rain_cells", "rain_mean_mm",
              "rain_mm_area_total", "snow_mm_area_total", "max_snow_mm",
              "max_rain_mm", "max_rate_mm_h", "max_snow_rate_mm_h",
              "snow_min_altitude_m", "sl_min_sector_all_m"):
        assert sud[k] is None, k
    # Centro Tirreno sintetico: 0 celle in regione (crop) -> outside + null
    ct = [r for r in doc["rows"] if r["sector"] == "Centro Tirreno"][0]
    assert ct["outside_domain"] is True and ct["snow_cells"] is None


def test_sector_document_cell_with_only_nan_gets_no_data_reason():
    # settore con celle nel crop ma TUTTE NaN -> outside_domain + no_data
    sector_grid = np.array([[0, 0]], dtype=np.int16)
    D = {
        "rain": np.zeros((1, 2)), "snow": np.zeros((1, 2)),
        "ptotal": np.zeros((1, 2)), "hours": 6.0,
        "steps": [["2027-01-05T03:00Z", 3.0]],
        "hours_valid": np.zeros((1, 2)),
        "snow_mask": np.zeros((1, 2), dtype=bool),
        "snow_min_sl": np.full((1, 2), np.inf),
        "snow_sl_undefined": np.zeros((1, 2), dtype=bool),
        "sl_min": np.full((1, 2), np.inf),
        "max_rate": np.zeros((1, 2)), "max_snow_rate": np.zeros((1, 2)),
        "expected_hours": 6.0, "partial": True, "complete": False,
    }
    acc = {"tz": "Europe/Rome", "days": {"2027-01-05": D}, "omitted": []}
    doc = mod.build_daily_sector_document(
        acc, sector_grid, np.zeros((1, 2)), np.array([44.0]),
        np.array([10.0, 10.25]), domain="dwd_icon_d2", region="italia")
    nord = [r for r in doc["rows"] if r["sector"] == "Nord"][0]
    assert nord["outside_domain"] is True
    assert nord["null_reason"] == "no_data"
    assert nord["cells"] == 2 and nord["cells_observed"] == 0
    assert nord["cells_no_data"] == 2
    assert nord["snow_cells"] is None and nord["max_snow_mm"] is None


def test_ncep_workflow_quota_from_s3_no_sibling_checkout():
    """La quota di ncep_gfs013 arriva dal frame SORGENTE gfs025 (range HTTP,
    stesso run/valid_time) letto dal motore: il workflow ncep NON deve
    scaricare il dominio fratello nel checkout e la matrice resta con i due
    domini indipendenti (nessun needs fra gfs013 e gfs025)."""
    import yaml
    path = os.path.join(REPO_ROOT, ".github", "workflows",
                        "forecast-maps-ncep.yml")
    txt = open(path, "r", encoding="utf-8").read()
    doc = yaml.safe_load(txt)
    assert isinstance(doc, dict) and "jobs" in doc
    eng = txt.index("\n  engine:\n")
    i = txt.index("sparse-checkout: |", eng)
    block = txt[i:i + 400]
    assert "data/fm2/${{ matrix.domain }}" in block
    assert "data/geography" in block
    # nessun checkout del dominio fratello: la quota si legge da Open-Meteo
    assert "data/fm2/ncep_gfs025" not in txt
    assert "data/fm2/ncep_gfs013" not in txt
    jobs = doc["jobs"]
    assert "engine" in jobs
    # l'engine dipende SOLO dal gate (fonte), non da un altro dominio/leg
    assert jobs["engine"].get("needs") in ("gate", ["gate"])
    mat = (jobs["engine"].get("strategy") or {}).get("matrix") or {}
    assert "ncep_gfs013" in mat.get("domain", []) and "ncep_gfs025" in mat.get("domain", [])
    # il motore scrive i 5 campi quota nel frame .om; il renderer legge solo
    # data/fm2/${{ matrix.domain }}
    assert "forecast_v2_engine.py" in txt
    assert "render_fm_webp.py" in txt


@pytest.mark.parametrize("wf", [
    "forecast-maps-dwd.yml", "forecast-maps-dwdicon.yml",
    "forecast-maps-meteofrance.yml", "forecast-maps-ecmwf.yml",
    "forecast-maps-ncep.yml"])
def test_engine_checkout_includes_geography_for_sectors(wf):
    """Il post-pass giornaliero legge data/geography (regions_data,
    province, orografia): il job engine di TUTTI i workflow delle mappe deve
    avere data/geography nello sparse-checkout."""
    path = os.path.join(REPO_ROOT, ".github", "workflows", wf)
    txt = open(path, "r", encoding="utf-8").read()
    eng = txt.index("\n  engine:\n")
    i = txt.index("sparse-checkout: |", eng)
    block = txt[i:i + 400]
    assert "data/geography" in block, wf
    assert "scripts/forecast_v2" in block
    assert "data/climate" in block


# --------------------------------------------------------------------------- #
# Contratto manifest / index / timeline
# --------------------------------------------------------------------------- #
def _daily_manifest():
    return {
        "version": mod.WEBP_VERSION,
        "generated_at": "2027-01-05T10:00:00Z",
        "reference_time": "2027-01-05T00:00:00Z",
        "run_id": "20270105T000000Z",
        "expected_frames": 2,
        "complete": False,
        "source_completed": False,
        "region": "italia",
        "domain": "ecmwf_ifs025",
        "variable": DAILY_ID,
        "theme": "light",
        "unit": "mm",
        "bbox": {"lat_min": 36.5, "lon_min": 6.5, "lat_max": 47.2,
                 "lon_max": 18.6},
        "bounds": [[36.5, 6.5], [47.2, 18.6]],
        "grid": {"nx": 49, "ny": 43},
        "frames": [
            {"file": "2027-01-05T0000.webp", "valid_time": "2027-01-05T00:00Z",
             "bytes": 100, "date": "2027-01-05", "hours_covered": 24.0,
             "expected_hours": 24.0, "partial": False},
            {"file": "2027-01-06T0000.webp", "valid_time": "2027-01-06T00:00Z",
             "bytes": 120, "date": "2027-01-06", "hours_covered": 19.0,
             "expected_hours": 24.0, "partial": True},
        ],
        "valid_times": ["2027-01-05T00:00Z", "2027-01-06T00:00Z"],
        "composite": {"kind": "precip_snow_daily", "raster": "precipitation",
                      "rain_scale": "precipitation_24h",
                      "snow_scale": "snow_solid"},
        "daily": {"schema": "meteorisk.precip_snow_daily/1",
                  "timezone": "Europe/Rome", "window": "local_day",
                  "sectors_file": "sectors.json", "days": 2,
                  "days_partial": ["2027-01-06"], "omitted_days": []},
    }


def test_daily_manifest_valid_and_index_collect(tmp_path):
    vm = _daily_manifest()
    assert mod._valid_var_manifest(vm) is True
    bad = json.loads(json.dumps(vm))
    bad["valid_times"] = []
    assert mod._valid_var_manifest(bad) is False
    # --index-only: _collect_index_run legge il manifest dal disco e lo indicizza
    run_id = "20270105T000000Z"
    out_dir = tmp_path / "fm2-rendered"
    vdir = out_dir / "italia" / "ecmwf_ifs025" / "runs" / run_id / DAILY_ID
    vdir.mkdir(parents=True)
    (vdir / "latest.json").write_text(json.dumps(vm), encoding="utf-8")
    (vdir / "2027-01-05T0000.webp").write_bytes(b"x")
    (vdir / "2027-01-06T0000.webp").write_bytes(b"x")
    (vdir / "sectors.json").write_text("{}", encoding="utf-8")
    rec = mod._collect_index_run(
        out_dir / "italia" / "ecmwf_ifs025" / "runs" / run_id,
        str(out_dir), "italia", "ecmwf_ifs025", run_id, ["light"])
    assert rec is not None
    assert DAILY_ID in rec["variables"]
    var = rec["variables"][DAILY_ID]
    assert var["unit"] == "mm"
    assert var["dir"] == "ecmwf_ifs025/runs/%s/%s" % (run_id, DAILY_ID)
    th = var["themes"]["light"]
    assert th["count"] == 2
    assert th["valid_times"] == ["2027-01-05T00:00Z", "2027-01-06T00:00Z"]
    assert th["manifest"] == "ecmwf_ifs025/runs/%s/%s/latest.json" % (
        run_id, DAILY_ID)
    # sectors.json non viene potato da prune_dir (solo *.webp)
    assert (vdir / "sectors.json").is_file()


def _run_record(run_id, ref_time, frames_by_var, expected=85):
    first = last = None
    for frames in frames_by_var.values():
        for vt in frames:
            t = tl.parse_dt(vt)
            if first is None or t < first:
                first = t
            if last is None or t > last:
                last = t
    return {
        "run_id": run_id,
        "reference_time": ref_time,
        "reference_time_source": "manifest",
        "expected_frames": expected,
        "frames": max(len(v) for v in frames_by_var.values()),
        "completed": False,
        "variables": len(frames_by_var),
        "first_valid_time": first.strftime("%Y-%m-%dT%H:%MZ") if first else None,
        "last_valid_time": last.strftime("%Y-%m-%dT%H:%MZ") if last else None,
        "frames_by_var": frames_by_var,
        "projection": "mercator",
        "projection_meta": None,
    }


def test_timeline_daily_variable_has_own_group_and_is_not_head_trimmed():
    run = _run_record(
        "20261229T120000Z", "2026-12-29T12:00:00Z",
        {
            "precipitation": {
                "2026-12-29T06:00Z": "2026-12-29T0600.webp",
                "2026-12-29T15:00Z": "2026-12-29T1500.webp",
            },
            DAILY_ID: {
                "2026-12-29T00:00Z": "2026-12-29T0000.webp",
                "2026-12-30T00:00Z": "2026-12-30T0000.webp",
            },
        })
    doc = tl.merge_domain("ecmwf_ifs025", [run], 3, keep_past_hours=3.0)
    assert doc is not None
    assert doc["head_trim"]["dropped_frames"] == 1   # solo precipitation 06Z
    assert doc["variables"]["precipitation"]["frames"] == 1
    # il giornaliero non viene potato: il token 00:00Z resta anche se < cutoff
    dv = doc["variables"][DAILY_ID]
    assert dv["frames"] == 2
    grp = doc["timeline_groups"][dv["group"]]
    assert grp["variables"] == [DAILY_ID]
    assert [e["valid_time"] for e in grp["timeline"]] == [
        "2026-12-29T00:00Z", "2026-12-30T00:00Z"]
    # gruppo distinto da quello delle variabili orarie
    pg = doc["timeline_groups"][doc["variables"]["precipitation"]["group"]]
    assert pg["variables"] == ["precipitation"]
    assert pg["frames"] == 1


def test_timeline_daily_variable_multimodel_second_domain_not_trimmed():
    """La regola DAILY_VARIABLE_IDS e' per id di variabile: vale anche per
    dwd_icon_eu (e gli altri domini multimodello), senza potatura della testa."""
    run = _run_record(
        "20261230T060000Z", "2026-12-30T06:00:00Z",
        {"precipitation": {"2026-12-31T00:00Z": "2026-12-31T0000.webp"},
         DAILY_ID: {"2026-12-31T00:00Z": "2026-12-31T0000.webp",
                    "2027-01-01T00:00Z": "2027-01-01T0000.webp"}})
    doc = tl.merge_domain("dwd_icon_eu", [run], 3, keep_past_hours=3.0)
    assert doc is not None
    dv = doc["variables"][DAILY_ID]
    assert dv["frames"] == 2
    grp = doc["timeline_groups"][dv["group"]]
    assert grp["variables"] == [DAILY_ID]
    assert [e["valid_time"] for e in grp["timeline"]] == [
        "2026-12-31T00:00Z", "2027-01-01T00:00Z"]


# --------------------------------------------------------------------------- #
# Post-pass completo su griglia sintetica (WebP + sectors.json)
# --------------------------------------------------------------------------- #
def test_render_daily_pass_synthetic_writes_webp_and_sectors(tmp_path,
                                                             monkeypatch):
    # crop sintetico 4x3 dentro il Nord (45-45.5N, 8-8.75E) scala 6 -> 19x13
    cgrid = {"nx": 4, "ny": 3, "latMin": 45.0, "lonMin": 8.0,
             "dx": 0.25, "dy": 0.25}
    scale = 6
    crop = mod._finalise_crop({"row0": 0, "row1": 3, "col0": 0, "col1": 4,
                               "grid": cgrid, "scale": scale})
    W = (4 - 1) * scale + 1
    H = (3 - 1) * scale + 1
    shape = (3, 4)
    # 2 passi da 3 h alternati: neve (SWE 2 mm, sf .8, quota 1200 nel passo
    # f1 e 900 nel passo f2) in cella (0,0); pioggia 3 mm in cella (2,3);
    # il resto asciutto. Quota neve con gradiente sul resto della griglia.
    base = 900.0 + 60.0 * np.arange(4)[None, :] + 40.0 * np.arange(3)[:, None]
    sl1 = base + 250.0
    sl1[0, 0] = 1200.0
    sl2 = base.copy()
    sl2[0, 0] = 900.0
    snow = np.zeros(shape)
    snow[0, 0] = 2.0
    p = np.zeros(shape)
    p[0, 0] = 2.0
    p[2, 3] = 3.0
    f1 = {"precip": p, "snow_step": snow, "rain_step": p - snow,
          "snow_mask": snow > 0, "snow_level": sl1}
    f2 = {"precip": np.zeros(shape), "snow_step": np.zeros(shape),
          "rain_step": np.zeros(shape),
          "snow_mask": np.zeros(shape, dtype=bool), "snow_level": sl2}
    steps = [
        ("2027-01-05T03:00Z", 3.0, f1),
        ("2027-01-05T06:00Z", 3.0, f2),
        ("2027-01-05T09:00Z", 3.0, f1),
        ("2027-01-05T12:00Z", 3.0, f2),
        ("2027-01-05T15:00Z", 3.0, f1),
        ("2027-01-05T18:00Z", 3.0, f2),
        ("2027-01-05T21:00Z", 3.0, f1),
        ("2027-01-06T00:00Z", 3.0, f2),
    ]
    monkeypatch.setattr(mod, "read_daily_steps_from_frames",
                        lambda *a, **k: steps)
    scales = mod.load_color_scales()
    out_root = tmp_path / "out"
    res = mod.render_precip_snow_daily_pass(
        str(tmp_path), str(out_root), "italia", "ecmwf_ifs025", "RUN1",
        [], crop, scales, 90, False, 4,
        reference_time="2027-01-05T00:00:00Z", font_px=16)
    # il passo 6/1 00Z (6 h) da' 2/3 di 3 h? no: 6 h? i passi sono 3 h ->
    # 5/1 21Z-6/1 00Z = 22-01 locali: 2 h al 5/1 (23 h totali) e 1 h al 6/1
    # (omesso perche' < 6 h)
    assert len(res["records"]) == 1
    assert any(o["date"] == "2027-01-06" for o in res["omitted"])
    rec = res["records"][0]
    assert rec["valid_time"] == "2027-01-05T00:00Z"
    assert rec["file"] == "2027-01-05T0000.webp"
    assert rec["hours_covered"] == pytest.approx(23.0)
    assert rec["partial"] is True
    vdir = (out_root / "italia" / "ecmwf_ifs025" / "runs" / "RUN1"
            / DAILY_ID)
    wpath = vdir / rec["file"]
    assert wpath.is_file() and wpath.stat().st_size == rec["bytes"]
    from PIL import Image
    with Image.open(wpath) as im:
        assert im.size == (W, H)
    sec = json.loads((vdir / "sectors.json").read_text(encoding="utf-8"))
    assert sec["schema"] == "meteorisk.precip_snow_daily/1"
    assert len(sec["rows"]) == 6
    nord = [r for r in sec["rows"] if r["sector"] == "Nord"][0]
    # 4 passi da 3 h con SWE 2 mm in (0,0) -> 8 mm neve; pioggia 4 passi x 3
    # mm = 12 mm nella cella pioggia; cella neve: P 2 mm/giorno? vedi sotto
    assert nord["snow_cells"] == 1
    assert nord["max_snow_mm"] == pytest.approx(8.0)
    assert nord["snow_min_altitude_m"] is not None
    # solo i passi f1 hanno neve (mask True) con SL 1200: il min "su neve" e' 1200
    # (il passo f2 asciutto con SL 900 non conta per la quota su neve)
    assert nord["sl_min_on_snow_m"] == 1200
    assert nord["sl_min_sector_all_m"] < 1200   # su tutti i passi scende a 900
    assert nord["rain_mm_area_total"] == pytest.approx(12.0)
    assert res["sectors_bytes"] > 0
    assert res["contour"].get("2027-01-05", {}).get("levels", 0) >= 1


def test_render_daily_pass_per_domain_path_and_coverage(tmp_path, monkeypatch):
    """Multimodello: il post-pass di dwd_icon_eu scrive nel PROPRIO percorso
    <out>/italia/dwd_icon_eu/runs/<run>/__precip_snow_daily/ (nessuna
    collisione con ecmwf_ifs025) e sectors.json dichiara domain +
    domain_coverage completo."""
    cgrid = {"nx": 4, "ny": 3, "latMin": 45.0, "lonMin": 8.0,
             "dx": 0.0625, "dy": 0.0625}
    scale = 6
    crop = mod._finalise_crop({"row0": 0, "row1": 3, "col0": 0, "col1": 4,
                               "grid": cgrid, "scale": scale})
    shape = (3, 4)
    base = 900.0 + 60.0 * np.arange(4)[None, :] + 40.0 * np.arange(3)[:, None]
    snow = np.zeros(shape)
    snow[0, 0] = 2.0
    p = np.zeros(shape)
    p[0, 0] = 2.0
    p[2, 3] = 3.0
    valid = np.ones(shape, dtype=bool)
    f = {"precip": p, "snow_step": snow, "rain_step": p - snow,
         "snow_mask": snow > 0, "snow_level": base, "valid": valid}
    steps = [("2027-01-05T%02d:00Z" % h, 1.0, f) for h in range(3, 9)]
    monkeypatch.setattr(mod, "read_daily_steps_from_frames",
                        lambda *a, **k: steps)
    scales = mod.load_color_scales()
    out_root = tmp_path / "out"
    res = mod.render_precip_snow_daily_pass(
        str(tmp_path), str(out_root), "italia", "dwd_icon_eu", "RUN_EU",
        [], crop, scales, 90, False, 4,
        reference_time="2027-01-05T00:00:00Z", font_px=16)
    vdir = (out_root / "italia" / "dwd_icon_eu" / "runs" / "RUN_EU"
            / DAILY_ID)
    assert vdir.is_dir()
    assert (vdir / "sectors.json").is_file()
    sec = json.loads((vdir / "sectors.json").read_text(encoding="utf-8"))
    assert sec["domain"] == "dwd_icon_eu"
    # il crop sintetico e' un ritaglio dentro il Nord (45..45.125N): la
    # copertura dichiara complete False e i totali della griglia 0.0625 intera
    assert sec["domain_coverage"]["complete"] is False
    assert sec["domain_coverage"]["sector_cells_total"]["Nord"] == 3536
    assert "Sicilia" in sec["domain_coverage"]["sectors_outside_bbox"]
    assert len(sec["rows"]) == 6
    sud = [r for r in sec["rows"] if r["sector"] == "Sud"][0]
    assert sud["outside_domain"] is True and sud["snow_cells"] is None
    # nessuna scrittura incrociata su ecmwf_ifs025
    assert not (out_root / "italia" / "ecmwf_ifs025").exists()
    assert res["coverage"]["complete"] is False


def _write_frame_om(path, arrays, valid_unix, ref_unix):
    from omfiles import OmFileWriter
    w = OmFileWriter.at_path(path)
    children = []
    for name, a in arrays.items():
        arr = np.ascontiguousarray(np.asarray(a, dtype=np.float32))
        children.append(w.write_array(
            arr, chunks=[min(32, int(arr.shape[0])), min(32, int(arr.shape[1]))],
            scale_factor=1.0, add_offset=0.0,
            compression="pfor_delta_2d_int16", name=name))
    children.append(w.write_scalar("EPSG:4326", name="crs_wkt"))
    children.append(w.write_scalar("lon,lat", name="coordinates"))
    children.append(w.write_scalar(int(valid_unix), name="valid_time"))
    children.append(w.write_scalar(int(ref_unix), name="forecast_reference_time"))
    root = w.write_group(name="", children=children)
    w.close(root)


def test_render_domain_multimodel_daily_manifest_and_per_domain_dir(tmp_path):
    """End-to-end su un dominio NON ECMWF (dwd_icon_eu) con frame .om veri
    (sintetici, 7 passi da 1 h): il renderer automatico produce
    __precip_snowlevel e il post-pass __precip_snow_daily nel percorso del
    dominio, e il manifest daily dichiara step_rule + copertura."""
    import argparse
    import datetime as dt
    dom = "dwd_icon_eu"
    bbox = {"lat_min": 45.0, "lon_min": 8.0, "lat_max": 45.5, "lon_max": 8.5}
    nx = ny = 9
    dx = (bbox["lon_max"] - bbox["lon_min"]) / (nx - 1)
    dy = (bbox["lat_max"] - bbox["lat_min"]) / (ny - 1)
    grid = {"nx": nx, "ny": ny, "lonMin": bbox["lon_min"],
            "latMin": bbox["lat_min"], "dx": dx, "dy": dy}
    ddir = tmp_path / "in" / dom
    ddir.mkdir(parents=True)
    ref = dt.datetime(2027, 1, 4, 23, 0, tzinfo=dt.timezone.utc)
    ref_unix = int(ref.timestamp())
    frames = []
    valid_times = []
    for h in range(0, 8):  # T+0 23Z (4/1) + 00Z..06Z del 5/1 = 7 h del 5/1
        t = ref + dt.timedelta(hours=h)
        vt = t.strftime("%Y-%m-%dT%H:%MZ")
        fname = mod.valid_time_to_filename(vt) + ".om"
        valid_times.append(vt)
        frames.append({"file": fname, "valid_time": vt})
        arrs = {}
        for name in FIELDS:
            arr = np.zeros((ny, nx), dtype=np.float32)
            if name == "precipitation":
                arr[2:6, 2:6] = 1.0
            elif name == "snowfall_water_equivalent":
                arr[2:6, 2:3] = 0.8
            elif name == "snow_fraction":
                arr[2:6, 2:3] = 0.9
            elif name == "temperature_850hPa":
                arr[:, :] = 2.0
            elif name == "temperature_500hPa":
                arr[:, :] = -18.0
            elif name == "geopotential_height_1000hPa":
                arr[:, :] = 100.0
            elif name == "geopotential_height_850hPa":
                arr[:, :] = 1500.0
            elif name == "geopotential_height_500hPa":
                arr[:, :] = 5500.0
            arrs[name] = arr
        _write_frame_om(str(ddir / fname), arrs, int(t.timestamp()), ref_unix)
    manifest = {"domain": dom, "bbox": bbox, "grid": grid,
                "reference_time": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "frames": frames, "valid_times": valid_times,
                "var_order": list(FIELDS), "expected_frames": len(frames)}
    (ddir / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    out = tmp_path / "out"
    args = argparse.Namespace(
        watch_manifest=None, limit_frames=0, domains=None, vars=None,
        quality=90, lossless=False, method=4, workers=1, upsample="auto",
        upsample_max=mod.UPSCALE_MAX_DEFAULT, label_font_px=0,
        north_projection="strip", north_disc_size=1000, existing_map=None,
        existing_palette_sha=None)
    ok, skipped, err, _contrib, _frames, _b = mod.render_domain(
        str(ddir), str(out), mod.load_color_scales(), args,
        {"italia": mod.REGIONS["italia"]})
    assert (skipped, err) == (0, None), (skipped, err)
    assert ok > 0
    run_id = mod._run_id(manifest["reference_time"])
    vdir = out / "italia" / dom / "runs" / run_id / DAILY_ID
    assert (vdir / "latest.json").is_file()
    assert (vdir / "sectors.json").is_file()
    assert (out / "italia" / dom / "runs" / run_id
            / "__precip_snowlevel").is_dir()
    vm = json.loads((vdir / "latest.json").read_text(encoding="utf-8"))
    assert vm["domain"] == dom
    assert vm["daily"]["coverage_complete"] is False
    assert vm["daily"]["sectors_cells_total"]["Nord"] == 3536
    assert "differenza reale" in vm["daily"]["step_rule"]
    assert vm["daily"]["domain_coverage"]["complete"] is False
    assert set(vm["composite"]["domains"]) == {
        "ecmwf_ifs025", "dwd_icon_eu", "dwd_icon",
        "meteofrance_arpege_world025", "dwd_icon_d2", "ncep_gfs013"}
    assert vm["composite"]["snow_level_available"] is True
    assert vm["composite"]["snow_level_null_reason"] is None
    assert vm["daily"]["snow_level_available"] is True
    assert vm["daily"]["snow_level_null_reason"] is None
    # 7 passi da 1 h del 5/1 (00Z..06Z, step 1 h ciascuno) -> giorno parziale 7 h
    assert len(vm["frames"]) == 1
    assert vm["frames"][0]["date"] == "2027-01-05"
    assert vm["frames"][0]["hours_covered"] == pytest.approx(7.0)
    assert vm["frames"][0]["partial"] is True
    sec = json.loads((vdir / "sectors.json").read_text(encoding="utf-8"))
    assert sec["domain"] == dom
    sud = [r for r in sec["rows"] if r["sector"] == "Sud"][0]
    assert sud["outside_domain"] is True and sud["snow_cells"] is None

# --------------------------------------------------------------------------- #
# ncep_gfs013: solo accumulo, senza quota neve (2026-12-30)
# --------------------------------------------------------------------------- #
def test_daily_step_without_pressure_fields_accumulo_only():
    """Senza i 5 campi di pressione (None) il passo conserva pioggia/neve/
    maschera validi e lascia snow_level NaN ovunque."""
    p = np.array([[1.0, 2.0, np.nan]])
    swe = np.array([[0.8, 0.0, np.nan]])
    sf = np.array([[0.9, 0.1, np.nan]])
    f = mod.precip_snow_daily_step(p, swe, sf, None, None, None, None, None)
    assert f["valid"][0].tolist() == [True, True, False]
    assert f["snow_step"][0] == pytest.approx([0.8, 0.0, 0.0])
    assert f["rain_step"][0] == pytest.approx([0.2, 2.0, 0.0])
    assert f["snow_mask"][0].tolist() == [True, False, False]
    assert np.isnan(f["snow_level"]).all()
    # stessi numeri di pioggia/neve del caso con quota definita
    f_full = mod.precip_snow_daily_step(
        p, swe, sf, np.full((1, 3), 5.0), np.full((1, 3), -15.0),
        np.full((1, 3), 100.0), np.full((1, 3), 1500.0),
        np.full((1, 3), 5500.0))
    assert np.array_equal(f["rain_step"], f_full["rain_step"])
    assert np.array_equal(f["snow_step"], f_full["snow_step"])
    assert np.array_equal(f["snow_mask"], f_full["snow_mask"])
    assert np.isfinite(f_full["snow_level"][0, 0])


def test_sector_document_without_snow_level_declares_null_reason():
    """snow_level_available=False (GFS013): sl_* e snow_cells_sl_undefined
    null con motivo dichiarato, accumuli e snow_min_altitude_m (DEM) restano."""
    shape = (2, 3)
    rain = np.zeros(shape)
    snow = np.zeros(shape)
    snow[0, 0] = 5.0
    rain[1, 2] = 3.0
    ptotal = rain + snow
    acc = {"tz": "Europe/Rome", "omitted": [], "days": {"2027-01-05": {
        "rain": rain, "snow": snow, "ptotal": ptotal, "hours": 24.0,
        "hours_valid": np.full(shape, 24.0), "steps": [],
        "snow_mask": snow > 0, "snow_min_sl": np.full(shape, np.inf),
        "snow_sl_undefined": np.ones(shape, dtype=bool),
        "sl_min": np.full(shape, np.inf), "max_rate": rain,
        "max_snow_rate": snow / 1.0, "expected_hours": 24.0,
        "complete": True, "partial": False}}}
    sector_grid = np.zeros(shape, dtype=np.int16)   # tutto "Nord"
    dem = np.full(shape, 800.0)
    lats = np.array([45.0, 45.25])
    lons = np.array([8.0, 8.25, 8.5])
    doc = mod.build_daily_sector_document(
        acc, sector_grid, dem, lats, lons, reference_time="2027-01-05T00:00:00Z",
        run_id="RUN", domain="ncep_gfs013", snow_level_available=False)
    assert doc["snow_level_available"] is False
    assert doc["snow_level_null_reason"] == "no_pressure_level_fields"
    assert "no_pressure_level_fields" in doc["snow_level_rule"]
    nord = [r for r in doc["rows"] if r["sector"] == "Nord"][0]
    assert nord["snow_level_available"] is False
    assert nord["snow_level_null_reason"] == "no_pressure_level_fields"
    # accumuli calcolati (nessuna regressione)
    assert nord["snow_cells"] == 1 and nord["rain_cells"] == 1
    assert nord["max_snow_mm"] == pytest.approx(5.0)
    assert nord["max_rain_mm"] == pytest.approx(3.0)
    assert nord["snow_mm_area_total"] == pytest.approx(5.0)
    assert nord["rain_mm_area_total"] == pytest.approx(3.0)
    assert nord["max_rate_mm_h"] == pytest.approx(3.0)
    assert nord["max_snow_rate_mm_h"] == pytest.approx(5.0)
    # quota neve assente: TUTTI i campi sl_* null (mai 0), motivo per riga
    for k in ("sl_min_on_snow_m", "sl_med_on_snow_m",
              "sl_min_at_lowest_snow_cell_m", "lowest_snow_cell_dz_sl_minus_alt",
              "snow_cells_sl_undefined", "sl_min_sector_all_m"):
        assert nord[k] is None, k
    # la quota DEM della cella piu' bassa con neve NON e' un livello di
    # pressione: resta calcolata
    assert nord["snow_min_altitude_m"] == 800
    assert nord["null_reason"] is None
    # ogni riga dichiara l'assenza di quota (nessuna eccezione)
    assert all(r["snow_level_available"] is False
               and r["snow_level_null_reason"] == "no_pressure_level_fields"
               for r in doc["rows"])
    # controprova: con snow_level_available=True (default) i campi esistono
    doc2 = mod.build_daily_sector_document(
        acc, sector_grid, dem, lats, lons, domain="ecmwf_ifs025")
    assert doc2["snow_level_available"] is True
    assert doc2["snow_level_null_reason"] is None
    n2 = [r for r in doc2["rows"] if r["sector"] == "Nord"][0]
    assert n2["snow_level_available"] is True
    assert n2["snow_level_null_reason"] is None


GFS013_QUOTA = {
    "temperature_850hPa": 2.0,            # ramo caldo: T850>0, T500<=0
    "temperature_500hPa": -18.0,
    "geopotential_height_1000hPa": 100.0,
    "geopotential_height_850hPa": 1500.0,
    "geopotential_height_500hPa": 5500.0,  # FL=1900 -> quota 1400 m
}
GFS013_SL_M = 1400.0


def _gfs013_frame_arrays(shape, name_only=None, with_quota=True):
    """Frame ncep_gfs013 sintetico: i 3 campi di superficie + (se with_quota)
    i 5 campi di pressione proxy da ncep_gfs025 (SL = 1400 m ovunque)."""
    p = np.zeros(shape, dtype=np.float32)
    p[2:6, 2:6] = 1.0
    swe = np.zeros(shape, dtype=np.float32)
    swe[2:6, 2:3] = 1.0
    sf = np.zeros(shape, dtype=np.float32)
    sf[2:6, 2:3] = 1.0
    arrs = {"precipitation": p, "snowfall_water_equivalent": swe,
            "snow_fraction": sf, "temperature_2m": np.zeros(shape, np.float32)}
    if with_quota:
        for k, v in GFS013_QUOTA.items():
            arrs[k] = np.full(shape, v, dtype=np.float32)
    if name_only:
        return {k: v for k, v in arrs.items() if k in name_only}
    return arrs


def test_read_daily_steps_from_frames_gfs013_quota_optional(tmp_path):
    """GFS013 (quota companion opzionale per frame): T+0 (solo T2m) saltato;
    T+1/T+3 con gli 8 campi -> snow_level 1400 m; T+2 con i soli 3 campi di
    superficie -> passo presente (pioggia/neve accumulate!) con snow_level NaN
    e has_snow_level False. Per un dominio senza quota opzionale (ecmwf) i
    frame senza 8 campi vengono saltati."""
    import datetime as dt
    shape = (9, 9)
    ddir = tmp_path / "ncep_gfs013"
    ddir.mkdir()
    ref = dt.datetime(2027, 1, 4, 23, 0, tzinfo=dt.timezone.utc)
    ref_unix = int(ref.timestamp())
    frames = []
    with_q = {0: False, 1: True, 2: False, 3: True}
    for h in range(0, 4):
        t = ref + dt.timedelta(hours=h)
        vt = t.strftime("%Y-%m-%dT%H:%MZ")
        fn = mod.valid_time_to_filename(vt) + ".om"
        frames.append({"file": fn, "valid_time": vt})
        if h == 0:
            arrs = _gfs013_frame_arrays(shape, {"temperature_2m"})
        else:
            arrs = _gfs013_frame_arrays(shape, with_quota=with_q[h])
        _write_frame_om(str(ddir / fn), arrs, int(t.timestamp()), ref_unix)
    bbox = {"lat_min": 45.0, "lon_min": 8.0, "lat_max": 45.5, "lon_max": 8.5}
    grid = {"nx": 9, "ny": 9, "lonMin": 8.0, "latMin": 45.0,
            "dx": 0.0625, "dy": 0.0625}
    r0, r1, c0, c1, cg = mod.region_crop(
        bbox, grid, mod.resolve_region_bbox(mod.REGIONS["italia"], bbox))
    crop = {"row0": r0, "row1": r1, "col0": c0, "col1": c1, "grid": cg}
    steps = mod.read_daily_steps_from_frames(
        str(ddir), frames, crop,
        reference_time="2027-01-04T23:00:00.000Z", domain="ncep_gfs013")
    assert len(steps) == 3            # T+1, T+2, T+3 (T+0 senza P/SWE/SF)
    assert [s[0] for s in steps] == ["2027-01-05T00:00Z",
                                     "2027-01-05T01:00Z",
                                     "2027-01-05T02:00Z"]
    assert all(s[1] == 1.0 for s in steps)
    f_full1, f_surf, f_full3 = [s[2] for s in steps]
    assert f_full1["has_snow_level"] is True
    assert f_surf["has_snow_level"] is False
    assert f_full3["has_snow_level"] is True
    for f in (f_full1, f_surf, f_full3):
        assert f["valid"].all()
        assert f["snow_step"].max() == pytest.approx(1.0)   # accumulo invariato
        assert f["rain_step"].max() == pytest.approx(1.0)
    assert float(f_full1["snow_level"].min()) == pytest.approx(GFS013_SL_M)
    assert float(f_full3["snow_level"].max()) == pytest.approx(GFS013_SL_M)
    assert np.isnan(f_surf["snow_level"]).all()
    # dominio senza quota opzionale (ecmwf): richiede gli 8 campi -> solo T+1
    # e T+3 (T+2 coi soli 3 campi di superficie viene saltato)
    steps8 = mod.read_daily_steps_from_frames(
        str(ddir), frames, crop,
        reference_time="2027-01-04T23:00:00.000Z", domain="ecmwf_ifs025")
    assert [s[0] for s in steps8] == ["2027-01-05T00:00Z",
                                      "2027-01-05T02:00Z"]


def _gfs013_steps(shape, with_quota_flags):
    """Passi sintetici 1 h (03Z..08Z del 5/1) per il post-pass GFS013."""
    snow = np.zeros(shape)
    snow[0, 0] = 2.0
    p = np.zeros(shape)
    p[0, 0] = 2.0
    p[2, 3] = 3.0
    base_sl = 900.0 + 60.0 * np.arange(shape[1])[None, :] + \
        40.0 * np.arange(shape[0])[:, None]
    steps = []
    for i, h in enumerate(range(3, 9)):
        has = bool(with_quota_flags[i])
        f = {"precip": p, "snow_step": snow, "rain_step": p - snow,
             "snow_mask": snow > 0,
             "snow_level": base_sl if has else np.full(shape, np.nan),
             "valid": np.ones(shape, dtype=bool),
             "has_snow_level": has}
        steps.append(("2027-01-05T%02d:00Z" % h, 1.0, f))
    return steps


def test_render_precip_snow_daily_pass_ncep_gfs013_partial_quota(
        tmp_path, monkeypatch):
    """Post-pass GFS013 con quota PARZIALE (3 passi con quota, 3 senza):
    WebP con isolinee (calcolate sui passi con quota), sectors.json con
    snow_level_available true, snow_level_partial true, fonte ncep_gfs025,
    sl_* calcolati sui passi con quota, snow_cells_sl_undefined > 0."""
    cgrid = {"nx": 4, "ny": 3, "latMin": 45.0, "lonMin": 8.0,
             "dx": 0.25, "dy": 0.25}
    scale = 6
    crop = mod._finalise_crop({"row0": 0, "row1": 3, "col0": 0, "col1": 4,
                               "grid": cgrid, "scale": scale})
    shape = (3, 4)
    steps = _gfs013_steps(shape, [True, False, True, False, True, False])
    monkeypatch.setattr(mod, "read_daily_steps_from_frames",
                        lambda *a, **k: steps)
    scales = mod.load_color_scales()
    out_root = tmp_path / "out"
    res = mod.render_precip_snow_daily_pass(
        str(tmp_path), str(out_root), "italia", "ncep_gfs013", "RUN_G13",
        [], crop, scales, 90, False, 4,
        reference_time="2027-01-05T00:00:00Z", font_px=16)
    assert res["snow_level_available"] is True
    assert res["snow_level_null_reason"] is None
    assert res["snow_level_partial"] is True
    assert res["snow_level_source"] == "ncep_gfs025"
    assert res["snow_level_resolution_deg"] == 0.25
    assert res["snow_level_regridded"] is True
    assert res["snow_level_missing_valid_times"] == [
        "2027-01-05T04:00Z", "2027-01-05T06:00Z", "2027-01-05T08:00Z"]
    assert res["snow_level_missing_days"] == ["2027-01-05"]
    assert res["snow_level_days_without_data"] == []
    assert res["snow_level_steps_with_quota"] == 3
    assert res["snow_level_steps_without_quota"] == 3
    assert res["sectors_bytes"] > 0
    rec = res["records"][0]
    assert rec["hours_covered"] == pytest.approx(6.0)
    # le isolinee ci sono (giorno con 3 passi quotati)
    assert res["contour"]["2027-01-05"]["levels"] >= 1
    vdir = (out_root / "italia" / "ncep_gfs013" / "runs" / "RUN_G13"
            / DAILY_ID)
    sec = json.loads((vdir / "sectors.json").read_text(encoding="utf-8"))
    assert sec["snow_level_available"] is True
    assert sec["snow_level_null_reason"] is None
    assert sec["snow_level_partial"] is True
    assert sec["snow_level_source"] == "ncep_gfs025"
    assert sec["snow_level_resolution_deg"] == 0.25
    assert sec["snow_level_regridded"] is True
    assert sec["snow_level_missing_valid_times"] == [
        "2027-01-05T04:00Z", "2027-01-05T06:00Z", "2027-01-05T08:00Z"]
    assert sec["snow_level_missing_days"] == ["2027-01-05"]
    assert sec["snow_level_steps_with_quota"] == 3
    assert sec["snow_level_steps_without_quota"] == 3
    assert "ncep_gfs025" in sec["snow_level_rule"]
    day = sec["days"][0]
    assert day["snow_level_available"] is True
    assert day["snow_level_partial"] is True
    assert day["snow_level_missing_steps"] == [
        "2027-01-05T04:00Z", "2027-01-05T06:00Z", "2027-01-05T08:00Z"]
    nord = [r for r in sec["rows"] if r["sector"] == "Nord"][0]
    assert nord["snow_level_available"] is True
    assert nord["snow_level_null_reason"] is None
    assert nord["snow_level_partial"] is True
    assert nord["snow_cells"] == 1
    assert nord["max_snow_mm"] == pytest.approx(12.0)
    assert nord["max_rain_mm"] == pytest.approx(18.0)
    # quota del passo con quota nella cella di neve (base_sl[0,0] = 900)
    assert nord["sl_min_on_snow_m"] == 900
    assert nord["sl_med_on_snow_m"] == 900
    assert nord["sl_min_at_lowest_snow_cell_m"] == 900
    # 3 passi con neve SENZA quota -> la cella di neve resta "sl undefined"
    assert nord["snow_cells_sl_undefined"] == 1
    assert nord["sl_min_sector_all_m"] is not None
    assert nord["snow_min_altitude_m"] is not None
    assert not (out_root / "italia" / "ecmwf_ifs025").exists()


def test_render_precip_snow_daily_pass_ncep_gfs013_no_quota_frames(
        tmp_path, monkeypatch):
    """GFS013 con TUTTI i passi senza quota (gfs025 assente per l'intera
    giornata): accumulo regolare, nessuna isolinea, sl_* null, motivo
    gfs025_frame_missing."""
    cgrid = {"nx": 4, "ny": 3, "latMin": 45.0, "lonMin": 8.0,
             "dx": 0.25, "dy": 0.25}
    crop = mod._finalise_crop({"row0": 0, "row1": 3, "col0": 0, "col1": 4,
                               "grid": cgrid, "scale": 6})
    steps = _gfs013_steps((3, 4), [False] * 6)
    monkeypatch.setattr(mod, "read_daily_steps_from_frames",
                        lambda *a, **k: steps)
    scales = mod.load_color_scales()
    out_root = tmp_path / "out"
    res = mod.render_precip_snow_daily_pass(
        str(tmp_path), str(out_root), "italia", "ncep_gfs013", "RUN_NOQ",
        [], crop, scales, 90, False, 4,
        reference_time="2027-01-05T00:00:00Z", font_px=16)
    assert res["snow_level_available"] is False
    assert res["snow_level_null_reason"] == "gfs025_frame_missing"
    assert res["snow_level_partial"] is False
    assert res["snow_level_source"] == "ncep_gfs025"
    assert res["snow_level_days_without_data"] == ["2027-01-05"]
    assert res["snow_level_steps_with_quota"] == 0
    assert res["snow_level_steps_without_quota"] == 6
    for day_tel in res["contour"].values():
        assert day_tel["levels"] == 0 and day_tel["labels"] == 0
    vdir = (out_root / "italia" / "ncep_gfs013" / "runs" / "RUN_NOQ"
            / DAILY_ID)
    sec = json.loads((vdir / "sectors.json").read_text(encoding="utf-8"))
    assert sec["snow_level_available"] is False
    assert sec["snow_level_null_reason"] == "gfs025_frame_missing"
    assert sec["snow_level_days_without_data"] == ["2027-01-05"]
    nord = [r for r in sec["rows"] if r["sector"] == "Nord"][0]
    assert nord["snow_level_available"] is False
    assert nord["snow_level_null_reason"] == "gfs025_frame_missing"
    assert nord["snow_level_partial"] is False
    assert nord["null_reason"] is None
    assert nord["snow_cells"] == 1
    assert nord["max_snow_mm"] == pytest.approx(12.0)
    assert nord["max_rain_mm"] == pytest.approx(18.0)
    assert nord["snow_min_altitude_m"] is not None
    for k in ("sl_min_on_snow_m", "sl_med_on_snow_m",
              "sl_min_at_lowest_snow_cell_m",
              "lowest_snow_cell_dz_sl_minus_alt",
              "snow_cells_sl_undefined", "sl_min_sector_all_m"):
        assert nord[k] is None, k


def test_render_domain_ncep_gfs013_quota_partial_and_hourly(tmp_path):
    """End-to-end ncep_gfs013: frame .om veri (sintetici) con 8 campi per
    T+1..T+3 e soli 3 campi di superficie per T+4..T+7 (gfs025 in ritardo).
    Il renderer produce __precip_snowlevel SOLO per i frame con quota (3),
    il post-pass produce il giornaliero con snow_level_partial true, fonte
    ncep_gfs025/0.25/bilineare, sl_* calcolati e giorni/giorni parziali."""
    import argparse
    import datetime as dt
    dom = "ncep_gfs013"
    bbox = {"lat_min": 45.0, "lon_min": 8.0, "lat_max": 45.5, "lon_max": 8.5}
    nx = ny = 9
    grid = {"nx": nx, "ny": ny, "lonMin": 8.0, "latMin": 45.0,
            "dx": 0.0625, "dy": 0.0625}
    ddir = tmp_path / "in" / dom
    ddir.mkdir(parents=True)
    ref = dt.datetime(2027, 1, 4, 23, 0, tzinfo=dt.timezone.utc)
    ref_unix = int(ref.timestamp())
    frames = []
    valid_times = []
    quota_vts = []
    missing_vts = []
    for h in range(0, 8):
        t = ref + dt.timedelta(hours=h)
        vt = t.strftime("%Y-%m-%dT%H:%MZ")
        fn = mod.valid_time_to_filename(vt) + ".om"
        valid_times.append(vt)
        frames.append({"file": fn, "valid_time": vt})
        if h == 0:
            arrs = _gfs013_frame_arrays((ny, nx), {"temperature_2m"})
        elif h <= 3:
            arrs = _gfs013_frame_arrays((ny, nx), with_quota=True)
            quota_vts.append(vt)
        else:
            arrs = _gfs013_frame_arrays((ny, nx), with_quota=False)
            missing_vts.append(vt)
        _write_frame_om(str(ddir / fn), arrs, int(t.timestamp()), ref_unix)
    all_fields = list(FIELDS)
    manifest = {"domain": dom, "bbox": bbox, "grid": grid,
                "reference_time": ref.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "frames": frames, "valid_times": valid_times,
                "var_order": all_fields + ["temperature_2m"],
                "expected_frames": len(frames)}
    (ddir / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    out = tmp_path / "out"
    args = argparse.Namespace(
        watch_manifest=None, limit_frames=0, domains=None, vars=None,
        quality=90, lossless=False, method=4, workers=1, upsample="auto",
        upsample_max=mod.UPSCALE_MAX_DEFAULT, label_font_px=0,
        north_projection="strip", north_disc_size=1000, existing_map=None,
        existing_palette_sha=None)
    ok, skipped, err, _contrib, _frames, _b = mod.render_domain(
        str(ddir), str(out), mod.load_color_scales(), args,
        {"italia": mod.REGIONS["italia"]})
    assert (skipped, err) == (0, None), (skipped, err)
    assert ok > 0
    run_id = mod._run_id(manifest["reference_time"])
    base_run = out / "italia" / dom / "runs" / run_id
    # ORARIO: solo i 3 frame con gli 8 campi (T+1..T+3)
    hdir = base_run / "__precip_snowlevel"
    assert hdir.is_dir()
    hm = json.loads((hdir / "latest.json").read_text(encoding="utf-8"))
    assert hm["valid_times"] == quota_vts
    assert len(hm["frames"]) == 3
    hc = hm["composite"]
    assert hc["snow_level_source"] == "ncep_gfs025"
    assert hc["snow_level_resolution_deg"] == 0.25
    assert hc["snow_level_regridded"] is True
    assert hc["snow_level_available"] is True
    assert hc["snow_level_fields"] == list(mod.PRECIP_SNOW_DAILY_LEVEL_FIELDS)
    # GIORNALIERO: tutti i 7 passi (T+1..T+7), quota parziale su 3
    vdir = base_run / DAILY_ID
    assert (vdir / "latest.json").is_file()
    assert (vdir / "sectors.json").is_file()
    vm = json.loads((vdir / "latest.json").read_text(encoding="utf-8"))
    assert vm["domain"] == dom
    assert vm["composite"]["kind"] == "precip_snow_daily"
    assert vm["composite"]["snow_level_available"] is True
    assert vm["composite"]["snow_level_null_reason"] is None
    assert vm["composite"]["snow_level_partial"] is True
    assert vm["composite"]["snow_level_source"] == "ncep_gfs025"
    assert vm["composite"]["snow_level_resolution_deg"] == 0.25
    assert vm["composite"]["snow_level_regridded"] is True
    assert vm["composite"]["snow_level_missing_valid_times"] == missing_vts
    assert vm["composite"]["snow_level_missing_days"] == ["2027-01-05"]
    assert vm["composite"]["snow_level_days_without_data"] == []
    assert vm["composite"]["snow_level_fields"] == list(
        mod.PRECIP_SNOW_DAILY_LEVEL_FIELDS)
    assert vm["composite"]["fields"] == list(FIELDS)
    assert vm["composite"]["isobar_interval"] == 100.0
    assert vm["composite"]["isobar_major_interval"] == 500.0
    assert vm["composite"]["level_rule"] is not None
    assert vm["composite"]["label_unit"] == "m"
    assert vm["daily"]["snow_level_available"] is True
    assert vm["daily"]["snow_level_partial"] is True
    assert vm["daily"]["snow_level_source"] == "ncep_gfs025"
    assert vm["daily"]["snow_level_resolution_deg"] == 0.25
    assert vm["daily"]["snow_level_regridded"] is True
    assert vm["daily"]["snow_level_missing_valid_times"] == missing_vts
    assert vm["daily"]["snow_level_missing_days"] == ["2027-01-05"]
    assert vm["daily"]["sectors_file"] == "sectors.json"
    assert vm["daily"]["sectors_available"] is True
    assert len(vm["frames"]) == 1
    assert vm["frames"][0]["date"] == "2027-01-05"
    assert vm["frames"][0]["hours_covered"] == pytest.approx(7.0)
    assert vm["frames"][0]["partial"] is True
    sec = json.loads((vdir / "sectors.json").read_text(encoding="utf-8"))
    assert sec["domain"] == dom
    assert sec["snow_level_available"] is True
    assert sec["snow_level_null_reason"] is None
    assert sec["snow_level_partial"] is True
    assert sec["snow_level_source"] == "ncep_gfs025"
    assert sec["snow_level_resolution_deg"] == 0.25
    assert sec["snow_level_regridded"] is True
    assert sec["snow_level_missing_valid_times"] == missing_vts
    assert sec["snow_level_missing_days"] == ["2027-01-05"]
    assert sec["snow_level_days_without_data"] == []
    assert sec["snow_level_steps_with_quota"] == 3
    assert sec["snow_level_steps_without_quota"] == 4
    nord = [r for r in sec["rows"] if r["sector"] == "Nord"
            and r["date"] == "2027-01-05"][0]
    assert nord["snow_level_available"] is True
    assert nord["snow_level_null_reason"] is None
    assert nord["snow_level_partial"] is True
    assert nord["snow_cells"] > 0
    assert nord["max_snow_mm"] is not None
    assert nord["sl_min_on_snow_m"] == int(GFS013_SL_M)
    assert nord["sl_med_on_snow_m"] == int(GFS013_SL_M)
    assert nord["sl_min_at_lowest_snow_cell_m"] == int(GFS013_SL_M)
    assert nord["sl_min_sector_all_m"] == int(GFS013_SL_M)
    assert nord["snow_cells_sl_undefined"] > 0
    assert nord["snow_min_altitude_m"] is not None


def test_daily_domain_coverage_gfs013_grid_phase_is_complete():
    """La griglia di ncep_gfs013 (passo 0.117) non ha un centro esattamente a
    36.5N/6.5E: il primo centro del crop e' 36.6092 (il precedente 36.4920 e'
    fuori regione). La copertura deve essere complete=True (il vecchio test
    asimmetrico la dava False e ricalcolava una griglia identica al crop).
    Valori misurati sul crop reale italia di ncep_gfs013 2026-12-30."""
    cgrid = {"nx": 103, "ny": 91,
             "latMin": 36.609171417, "lonMin": 6.562498704,
             "dx": 0.11718749918593292, "dy": 0.11714934853420196}
    mod._GEO_CACHE.pop("grid", None)
    sg, _z, _la, _lo = mod.italy_sector_geometry(cgrid, with_dem=False)
    cov = mod.daily_domain_coverage(cgrid, sg)
    assert cov["complete"] is True
    assert "full_grid" not in cov
    assert cov["sector_cells_total"] == cov["sector_cells_in_region"]
    assert cov["sector_cells_in_region"] == {
        "Nord": 1000, "Centro Tirreno": 397, "Centro Adriatico": 193,
        "Sud": 450, "Sicilia": 189, "Sardegna": 189}
    assert cov["sectors_outside_bbox"] == []
    assert cov["sectors_partial_bbox"] == []
