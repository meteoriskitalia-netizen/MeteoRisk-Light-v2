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
    ("ecmwf_ifs025", "europa", False),
    ("ecmwf_ifs025", "north", False),
    ("ecmwf_ifs025", "domain", False),
    ("dwd_icon_eu", "italia", False),
    ("ncep_gfs025", "italia", False),
    ("dwd_icon", "italia", False),
    ("meteofrance_arpege_world025", "italia", False),
])
def test_daily_gate_is_explicit(domain, region, expected):
    assert mod.composite_allowed(DAILY_ID, domain, region) is expected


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
