# -*- coding: utf-8 -*-
"""Test del composito ``__precip_snowlevel`` ("Piogge previste", 1.3.1.15).

Il prodotto: raster pioggia (palette ``precipitation``) + neve solida
(palette ``snow_solid`` viola/lavanda, dove ``snow_fraction >= 0.5`` e SWE > 0)
+ isolinee di quota neve ``FL - 500 m`` ogni 500 m con etichette ``NNNN m``.
Legge 8 campi dello STESSO frame .om ECMWF; gate esplicito: solo dominio
``ecmwf_ifs025`` e regione ``italia``.

Qui si testano le funzioni reali del renderer (nessun mock del calcolo):
formula della quota neve (Metodo B), campi pioggia/neve, gate, intervallo,
palette snow_solid e digest incrementale. Il render end-to-end su un frame
vero ECMWF e' misurato a parte (evidenza della release).
"""
import importlib.util
import json
import os

import numpy as np
import pytest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RENDERER_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2", "render_fm_webp.py")
SCALES_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2", "color_scales.json")
COMPOSITE_ID = "__precip_snowlevel"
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


def _load_renderer():
    assert os.path.isfile(RENDERER_PATH), RENDERER_PATH
    spec = importlib.util.spec_from_file_location("render_fm_webp_precip_snow_ut",
                                                  RENDERER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mod = _load_renderer()


# --------------------------------------------------------------------------- #
# Definizione e gate
# --------------------------------------------------------------------------- #
def test_the_composite_is_declared_with_its_eight_fields():
    assert COMPOSITE_ID in mod.COMPOSITE_VARS
    comp = mod.COMPOSITE_VARS[COMPOSITE_ID]
    assert comp["kind"] == "precip_snowlevel"
    assert comp["raster"] == "precipitation"
    assert comp["snow_scale"] == "snow_solid"
    assert comp["snow_fraction_threshold"] == 0.5
    assert comp["snow_level_offset_m"] == 500.0
    assert tuple(comp["fields"]) == FIELDS
    assert "freezing_level_height" not in comp["fields"]


def test_the_composite_borrows_the_rain_palette():
    assert mod.palette_var(COMPOSITE_ID) == "precipitation"
    assert mod.palette_var("__pressure_geopot") == "geopotential_height_500hPa"


@pytest.mark.parametrize("domain,region,expected", [
    ("ecmwf_ifs025", "italia", True),
    ("ecmwf_ifs025", None, True),
    ("dwd_icon_eu", "italia", True),
    ("dwd_icon", "italia", True),
    ("meteofrance_arpege_world025", "italia", True),
    ("dwd_icon_d2", "italia", True),
    ("dwd_icon_eu", None, True),
    ("ecmwf_ifs025", "europa", False),
    ("ecmwf_ifs025", "north", False),
    ("ecmwf_ifs025", "domain", False),
    ("dwd_icon_eu", "europa", False),
    ("dwd_icon", "europa", False),
    ("meteofrance_arpege_world025", "europa", False),
    ("dwd_icon_d2", "europa", False),
    ("ncep_gfs013", "italia", False),
    ("ncep_gfs025", "italia", False),
])
def test_the_domain_and_region_gate_is_explicit(domain, region, expected):
    assert mod.composite_allowed(COMPOSITE_ID, domain, region) is expected


def test_multimodel_gate_is_the_same_for_hourly_and_daily():
    # orario: 5 domini con gli 8/8 campi nello stesso frame (ncep_gfs013
    # escluso: niente campi di pressione per frame; ncep_gfs025 escluso:
    # nessun campo di superficie). Giornaliero: gli stessi 5 + ncep_gfs013
    # in versione SOLO ACCUMULO (3 campi di superficie, nessuna quota neve).
    want = {"ecmwf_ifs025", "dwd_icon_eu", "dwd_icon",
            "meteofrance_arpege_world025", "dwd_icon_d2"}
    assert set(mod.COMPOSITE_DOMAINS["__precip_snowlevel"]) == want
    assert set(mod.COMPOSITE_DOMAINS["__precip_snow_daily"]) == (
        want | {"ncep_gfs013"})
    assert "ncep_gfs013" not in mod.COMPOSITE_DOMAINS["__precip_snowlevel"]
    assert "ncep_gfs025" not in mod.COMPOSITE_DOMAINS["__precip_snowlevel"]
    assert "ncep_gfs025" not in mod.COMPOSITE_DOMAINS["__precip_snow_daily"]
    # il composito orario resta sugli 8 campi di COMPOSITE_VARS
    assert tuple(mod.COMPOSITE_VARS["__precip_snowlevel"]["fields"]) == FIELDS
    # solo italia
    assert mod.COMPOSITE_REGIONS["__precip_snowlevel"] == frozenset({"italia"})
    assert mod.COMPOSITE_REGIONS["__precip_snow_daily"] == frozenset({"italia"})


def test_the_gate_does_not_open_other_variables():
    # il gate ristretto vale solo per __precip_snowlevel: __pressure_geopot resta
    # senza restrizioni e una variabile normale non e' un composito.
    assert mod.composite_allowed("__pressure_geopot", "ecmwf_ifs025", "italia") is True
    assert mod.composite_allowed("__pressure_geopot", "dwd_icon_eu", "europa") is True
    assert mod.composite_allowed("precipitation", "ecmwf_ifs025", "italia") is False


def test_composite_ready_needs_all_eight_fields():
    assert mod.composite_ready(COMPOSITE_ID, list(FIELDS)) is True
    for missing in FIELDS:
        present = [f for f in FIELDS if f != missing]
        assert mod.composite_ready(COMPOSITE_ID, present) is False, missing


def test_composite_ready_excludes_the_t0_frame():
    """Il T+0 ECMWF non ha precipitation/SWE/snow_fraction: 84/85 compositabili."""
    t0_fields = ["temperature_850hPa", "temperature_500hPa",
                 "geopotential_height_1000hPa", "geopotential_height_850hPa",
                 "geopotential_height_500hPa", "temperature_2m"]
    assert mod.composite_ready(COMPOSITE_ID, t0_fields) is False
    # il vecchio composito continua a funzionare come prima
    assert mod.composite_ready("__pressure_geopot",
                               ["geopotential_height_500hPa", "pressure_msl"]) is True
    assert mod.composite_ready("__pressure_geopot",
                               ["geopotential_height_500hPa"]) is False


def test_contour_interval_is_100m_with_major_500():
    """1.3.2.x: livelli ogni 100 m (clamp 0), maggiori ogni 500 m."""
    assert mod.contour_interval_for(COMPOSITE_ID, "italia") == 100.0
    assert mod.contour_interval_for(COMPOSITE_ID, None) == 100.0
    comp = mod.COMPOSITE_VARS[COMPOSITE_ID]
    assert comp["isobar_interval"] == {"default": 100.0}
    assert comp["isobar_major_interval"] == 500.0
    assert comp["isobar_min_level"] == 0.0
    assert comp["isobar_unit"] == "m"


def test_label_unit_is_metres():
    comp = mod.COMPOSITE_VARS[COMPOSITE_ID]
    assert comp["label_unit"] == " m"
    assert comp["isobar_unit"] == "m"
    assert mod._format_level(1500, 100) + comp["label_unit"] == "1500 m"
    assert mod._format_level(1200, 100) + comp["label_unit"] == "1200 m"


# --------------------------------------------------------------------------- #
# Formula quota neve (FL - 500 m)
# --------------------------------------------------------------------------- #
def test_warm_branch_interpolates_between_850_and_500():
    # T850 = 5, T500 = -15, Z850 = 1500, Z500 = 5500
    # FL = 1500 + (0-5)*(5500-1500)/(-15-5) = 1500 + 1000 = 2500 -> 2000
    out = mod.snow_level_grid([5.0], [-15.0], [100.0], [1500.0], [5500.0])
    assert out[0] == pytest.approx(2000.0)


def test_warm_branch_ignores_t1000star():
    # stesso warm branch: Z1000 non entra
    a = mod.snow_level_grid([5.0], [-15.0], [100.0], [1500.0], [5500.0])
    b = mod.snow_level_grid([5.0], [-15.0], [-900.0], [1500.0], [5500.0])
    assert a[0] == pytest.approx(b[0])


def test_cold_branch_uses_t1000star():
    # T850 = -2, Z850 = 1500, Z1000 = 100:
    # T1000* = -2 + 6.5*(1400)/1000 = 7.1
    # FL = 100 + (0-7.1)*(1400)/(-2-7.1) = 100 + 7.1*1400/9.1 = 1192.307...
    # quota neve = FL - 500 = 692.307...
    out = mod.snow_level_grid([-2.0], [-20.0], [100.0], [1500.0], [5500.0])
    expected = 100.0 + (0.0 - 7.1) * 1400.0 / (-2.0 - 7.1) - 500.0
    assert out[0] == pytest.approx(expected)
    assert out[0] == pytest.approx(692.3076923, abs=1e-6)


def test_cold_branch_with_t1000star_below_zero_has_no_fl():
    # T850=-2, Z1000=100, Z850=400 -> T1000* = -2 + 6.5*0.3 = -0.05 <= 0
    out = mod.snow_level_grid([-2.0], [-20.0], [100.0], [400.0], [5500.0])
    assert np.isnan(out[0])


def test_no_crossing_above_zero_when_t500_positive():
    out = mod.snow_level_grid([5.0], [2.0], [100.0], [1500.0], [5500.0])
    assert np.isnan(out[0])


def test_nan_inputs_stay_nan():
    out = mod.snow_level_grid(
        np.array([[5.0, np.nan, 5.0]]),
        np.array([[-15.0, -15.0, np.nan]]),
        np.array([[100.0, 100.0, 100.0]]),
        np.array([[1500.0, 1500.0, 1500.0]]),
        np.array([[5500.0, 5500.0, 5500.0]]))
    assert out[0, 0] == pytest.approx(2000.0)
    assert np.isnan(out[0, 1]) and np.isnan(out[0, 2])


# --------------------------------------------------------------------------- #
# Campi pioggia / neve solida / maschera
# --------------------------------------------------------------------------- #
def _levels(row):
    return (np.array([[row[0]]]), np.array([[row[1]]]), np.array([[100.0]]),
            np.array([[1500.0]]), np.array([[5500.0]]))


def _fields(precip, swe, sf, t850, t500):
    t850a, t500a, z1000, z850, z500 = _levels([t850, t500])
    return mod.precip_snow_fields(
        np.array([[precip]]), np.array([[swe]]), np.array([[sf]]),
        t850a, t500a, z1000, z850, z500)


def test_snow_mask_threshold_half_and_swe_positive():
    # sf 0.5 con SWE > 0 -> neve; sf 0.49 -> pioggia
    rain, snow, mask, _ = _fields(10.0, 0.4, 0.5, 5.0, -15.0)
    assert mask[0, 0] == 1.0 and snow[0, 0] == pytest.approx(0.4)
    assert rain[0, 0] == 0.0
    rain, snow, mask, _ = _fields(10.0, 0.4, 0.49, 5.0, -15.0)
    assert mask[0, 0] == 0.0 and snow[0, 0] == 0.0
    assert rain[0, 0] == pytest.approx(9.6)


def test_rain_is_precipitation_minus_swe_clipped_at_zero():
    # SWE > precipitation (misurato fino a +0.1 mm su ECMWF): pioggia = 0, mai negativa
    rain, snow, mask, _ = _fields(0.5, 0.6, 0.4, 5.0, -15.0)
    assert mask[0, 0] == 0.0 and snow[0, 0] == 0.0
    assert rain[0, 0] == 0.0
    rain, snow, mask, _ = _fields(10.0, 0.0, 0.0, 5.0, -15.0)
    assert rain[0, 0] == pytest.approx(10.0)


def test_nan_snow_fraction_is_treated_as_rain():
    # su ECMWF snow_fraction e' NaN dove precipitation <= 0 (e in assenza di campo)
    rain, snow, mask, _ = _fields(2.0, 0.0, float("nan"), 5.0, -15.0)
    assert mask[0, 0] == 0.0 and rain[0, 0] == pytest.approx(2.0)
    assert snow[0, 0] == 0.0


def test_snow_mask_requires_swe_positive():
    rain, snow, mask, _ = _fields(0.0, 0.0, 0.9, 5.0, -15.0)
    assert mask[0, 0] == 0.0 and snow[0, 0] == 0.0 and rain[0, 0] == 0.0


def test_snow_level_is_carried_through_the_composite_fields():
    _, _, _, sl = _fields(10.0, 0.4, 0.5, 5.0, -15.0)
    assert sl[0, 0] == pytest.approx(2000.0)


# --------------------------------------------------------------------------- #
# Palette snow_solid e digest incrementale
# --------------------------------------------------------------------------- #
def test_snow_solid_scale_is_in_color_scales_json():
    with open(SCALES_PATH, "r", encoding="utf-8-sig") as fh:
        scales = json.load(fh)["scales"]
    assert "snow_solid" in scales
    s = scales["snow_solid"]
    assert s["light"] == s["dark"]
    lv = s["light"]
    assert lv["type"] == "breakpoint"
    assert lv["unit"] == "mm"
    assert len(lv["breakpoints"]) == 16
    assert len(lv["colors"]) == 16
    assert lv["breakpoints"] == [0, 0.1, 0.2, 0.5, 1, 2, 3, 4.5, 6, 8, 10, 12.5, 15, 20, 25, 30]
    assert all(lv["breakpoints"][i] > lv["breakpoints"][i - 1]
               for i in range(1, 16))
    # prima banda trasparente, alpha 0 solo sulla prima
    assert lv["colors"][0] == [0, 0, 0, 0]
    assert [i for i, c in enumerate(lv["colors"]) if c[3] == 0] == [0]
    # distinta dalla scala pioggia (nessun colore in comune con precipitation)
    rain_cols = {tuple(c) for c in scales["precipitation"]["light"]["colors"]}
    snow_cols = {tuple(c) for c in lv["colors"][1:]}
    assert not (rain_cols & snow_cols)
    # rampa viola/lavanda: R e B dominano sul verde nelle bande chiare
    pale = lv["colors"][1]
    assert pale[2] >= pale[0] > pale[1] or pale[2] > pale[1]


def test_composite_scale_digest_includes_snow_scale_and_style():
    scales = mod.load_color_scales()
    base = mod.scale_sha256(scales, COMPOSITE_ID)
    assert base and len(base) == 64
    # cambiare la scala NEVE cambia il digest del composito...
    mut = json.loads(json.dumps(scales))
    mut["snow_solid"]["light"]["colors"][3][0] ^= 255
    assert mod.scale_sha256(mut, COMPOSITE_ID) != base
    # ...ma non quello di precipitation (che non dipende dalla neve)
    assert mod.scale_sha256(mut, "precipitation") == mod.scale_sha256(scales, "precipitation")
    # cambiare lo stile (soglia) cambia il digest: il WebP viene ri-renderizzato
    old = mod.COMPOSITE_VARS[COMPOSITE_ID]["digest_style"]
    try:
        mod.COMPOSITE_VARS[COMPOSITE_ID]["digest_style"] = dict(old, snow_fraction_threshold=0.6)
        assert mod.scale_sha256(scales, COMPOSITE_ID) != base
    finally:
        mod.COMPOSITE_VARS[COMPOSITE_ID]["digest_style"] = old
    assert mod.scale_sha256(scales, COMPOSITE_ID) == base


def test_existing_scale_digest_does_not_change():
    """Il digest delle variabili esistenti resta quello della formula storica."""
    import hashlib
    scales = mod.load_color_scales()
    variant = mod._scale_variant(scales, "precipitation", "light")
    text = json.dumps({"theme": "light", "scale": variant}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert mod.scale_sha256(scales, "precipitation") == expected
    assert mod.scale_sha256(scales, "__pressure_geopot") == mod.scale_sha256(
        scales, "geopotential_height_500hPa")


def test_snow_level_contours_are_every_500m_and_labelled():
    assert mod.contour_levels(500.0, 926.0, 2596.0) == [1000.0, 1500.0, 2000.0, 2500.0]
    assert mod.contour_levels(500.0, 0.0, 0.0) == [0.0]
    assert "1500 m" == mod._format_level(1500.0, 500.0) + " m"


# --------------------------------------------------------------------------- #
# 1.3.2.x - isolinee quota neve ogni 100 m (maggiori 500) ed etichette garantite
# --------------------------------------------------------------------------- #
def test_snow_level_levels_step_100_from_zero_clamped():
    # quota minima 654 m, massima 1180 m -> 700..1100 ogni 100
    lv = mod.snow_level_levels(654.0, 1180.0)
    assert lv == [700.0, 800.0, 900.0, 1000.0, 1100.0]
    # campo che scende sotto zero: si parte da 0 m ("neve al livello del mare")
    lv0 = mod.snow_level_levels(-359.0, 499.0)
    assert lv0 == [0.0, 100.0, 200.0, 300.0, 400.0]
    assert lv0[0] == 0.0 and all(v >= 0.0 for v in lv0)
    # campo interamente negativo: nessun livello (non esistono linee)
    assert mod.snow_level_levels(-350.0, -10.0) == []
    # 1200 e 1500 distinguibili: entrambi presenti come livelli
    lv2 = mod.snow_level_levels(1190.0, 1520.0)
    assert 1200.0 in lv2 and 1500.0 in lv2
    # clamp duro sotto 0
    assert mod.snow_level_levels(0.0, 0.0) == [0.0]
    assert mod.snow_level_levels(50.0, 60.0) == []


def test_snow_level_major_levels_are_the_500m_multiples():
    majors = [v for v in mod.snow_level_levels(0.0, 2000.0)
              if mod.is_snow_major_level(v)]
    assert majors == [0.0, 500.0, 1000.0, 1500.0, 2000.0]
    assert not mod.is_snow_major_level(1200.0)
    assert mod.is_snow_major_level(1500.0)
    assert not mod.is_snow_major_level(100.0)


def test_snow_level_style_hierarchy_constants():
    # maggiori piu' marcate e con font maggiore dei minori (stile del prototipo)
    assert mod.SNOW_LEVEL_MAJOR_LINE_PX > mod.SNOW_LEVEL_MINOR_LINE_PX
    assert mod.SNOW_LEVEL_MAJOR_ALPHA > mod.SNOW_LEVEL_MINOR_ALPHA
    assert mod.SNOW_LEVEL_FONT_MAJOR_PX > mod.SNOW_LEVEL_FONT_MINOR_PX
    assert mod.SNOW_LEVEL_MAJOR_CASING_ALPHA > mod.SNOW_LEVEL_MINOR_CASING_ALPHA


def _cgrid_ramp(nx=40, ny=12):
    return {"nx": nx, "ny": ny, "latMin": 40.0, "lonMin": 10.0,
            "dx": 0.25, "dy": 0.25}


def _draw_snow(z, cgrid, scale=10, ss=2.0, **kw):
    W = (int(cgrid["nx"]) - 1) * scale + 1
    H = int(cgrid.get("out_ny") or ((int(cgrid["ny"]) - 1) * scale + 1))
    layer = mod.Image.new("RGBA", (int(W * ss), int(H * ss)), (0, 0, 0, 0))
    draw = mod.ImageDraw.Draw(layer)
    stats = {}
    res = mod._draw_snow_level_contours(
        draw, z, cgrid, scale, ss=ss, font_px=16, stats=stats, **kw)
    return res, stats, layer


def _boxes_from_labels(res, font_px_major=16, font_px_minor=13, ss=2.0):
    boxes = []
    for level, x, y in res["labels"]:
        fpx = font_px_major if mod.is_snow_major_level(level) else font_px_minor
        font = mod._font(int(round(fpx * ss)))
        text = mod._format_level(level, mod.SNOW_LEVEL_STEP_M) + " m"
        bb = mod._label_bbox_px(font, text, ss)
        boxes.append((x + bb[0], y + bb[1], x + bb[2], y + bb[3]))
    return boxes


def test_ramp_100m_all_levels_labelled_and_1200_1500_distinct():
    """Rampa 1050..1550 m: 1100..1500 ogni 100, tutti etichettati, 1200 e
    1500 presenti come etichette distinte, nessuna sovrapposizione."""
    nx, ny = 40, 12
    cols = np.linspace(0.0, 1.0, nx)[None, :]
    z = np.repeat(1000.0 + 590.0 * cols, ny, axis=0)
    res, stats, _layer = _draw_snow(z, _cgrid_ramp(nx, ny))
    assert res["levels"] == [1100.0, 1200.0, 1300.0, 1400.0, 1500.0]
    assert res["missing_levels"] == []
    assert res["overlaps"] == 0
    labeled = set(res["labeled_levels"])
    assert {1200.0, 1500.0} <= labeled
    # etichette distinte e leggibili: 1200 m e 1500 m compaiono come testi
    texts = [mod._format_level(lv, 100.0) + " m"
             for lv, _x, _y in res["labels"]]
    assert "1200 m" in texts and "1500 m" in texts
    # nessun box etichetta si sovrappone a un altro
    boxes = _boxes_from_labels(res)
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            assert not mod._boxes_hit([boxes[j]], *boxes[i]), (i, j)
    # stats aggiornate come il valore di ritorno
    assert stats["labels"] and stats["levels"] == res["levels"]


def test_short_contour_gets_a_label_from_exhaustive_fallback():
    """Isolinea corta (< spaziatura): i candidati regolari sono vuoti, il
    ripiego esaustivo ogni 3 px trova comunque posto per l'etichetta."""
    nx, ny = 11, 11
    z = np.full((ny, nx), 50.0)
    # piccola collina: 450 al centro, 130 sui 4 vicini -> anello 100 m corto
    z[5, 5] = 450.0
    z[5, 4] = z[5, 6] = z[4, 5] = z[6, 5] = 130.0
    cg = _cgrid_ramp(nx, ny)
    z2 = z.copy()
    z2[2, 2] = 260.0
    z2[2, 1] = z2[2, 3] = z2[1, 2] = z2[3, 2] = 80.0
    res, _stats, _layer = _draw_snow(z2, cg, scale=10)
    assert 100.0 in res["levels"], res["levels"]
    assert 100.0 in res["labeled_levels"], res["labeled_levels"]
    assert res["label_counts"].get("100.0", 0) >= 1
    assert res["overlaps"] == 0
    # il conteggio per livello somma il numero di etichette
    assert sum(res["label_counts"].values()) == len(res["labels"])


def test_snow_level_contour_does_not_change_other_draw_routes():
    """_draw_contours generico (altre variabili) resta quello storico:
    il composito quota neve passa solo da _draw_snow_level_contours."""
    import inspect
    src = inspect.getsource(mod._overlay_drawer)
    assert "snow_levels" in src and "_draw_snow_level_contours" in src
    src2 = inspect.getsource(mod._draw_contours)
    assert "snow_level_levels" not in src2
