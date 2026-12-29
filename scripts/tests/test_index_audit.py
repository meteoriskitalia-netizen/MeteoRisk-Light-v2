# -*- coding: utf-8 -*-
"""Intervento 3 (sezione 1 del disciplinare): catalogo, formule e audit indici.

Test puri e deterministici: nessuna rete. I valori noti vengono dai casi
calcolati a mano del test client 1.3.2.14 (test_indici_sperimentali_13214.mjs)
e da esempi verificabili (NWS/Environment Canada), piu' le formule canoniche
definite in docs/INDEX_FORMULAS.md.
"""
import json
import math
import os
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
_SCRIPTS = _TESTS.parent
_ROOT = _SCRIPTS.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.quality import index_catalog as CAT  # noqa: E402
from scripts.quality import index_formulas as F  # noqa: E402
from scripts.quality import index_audit as A  # noqa: E402


# ---------------------------------------------------------------------------
# Catalogo
# ---------------------------------------------------------------------------
def test_catalog_is_valid_and_complete():
    assert CAT.validate_catalog() == []
    s = CAT.summary()
    assert s["total"] >= 40
    assert s["proprietary"] >= 10
    ids = set(CAT.ids())
    required = {
        "cape", "cin", "lifted_index", "showalter", "k_index", "total_totals",
        "sweat", "srh_0_3", "srh_0_1", "shear_0_6", "ehi", "scp", "stp", "ship",
        "brn", "wmaxshear", "pwat", "lcl", "lfc", "el", "theta_e_850",
        "lapse_850_700", "lapse_700_500", "mwpi", "dcape", "vil_density",
        "mesh", "soi", "heat_index", "humidex", "wind_chill", "fog_score",
        "bunkers_rm_lm", "overhang", "overshooting_top",
    }
    missing = sorted(required - ids)
    assert missing == []


def test_catalog_statuses_are_honest():
    by = {e["id"]: e for e in CAT.catalog()}
    for e in by.values():
        assert e["status"] in CAT.VALID_STATUSES
        assert e["status"] != "COMPLETATO E VERIFICATO" or e.get("formula_check")
    assert by["showalter"]["status"] == "NON IMPLEMENTATO"
    for k in ("lfc", "el", "dcape"):
        assert by[k]["status"] == "BLOCCATO DA DATI MANCANTI"
        assert by[k]["implementations"] == []
    # BRN dichiarato proxy, non standard
    brn = by["brn"]
    assert any("proxy" in a.lower() for a in brn["approximations"])
    assert any("non presentarlo come brn standard" in a.lower()
               for a in brn["approximations"] + brn["limits"])
    # SWEAT dichiara il gate 15 kt non applicato
    sw = by["sweat"]
    assert any("15" in a for a in sw["approximations"])
    # nessuna probabilita' presentata come calibrata
    assert "non probabilita" in by["hail_prob_score"]["meaning"].lower() or \
        "non una probabilita" in by["hail_prob_score"]["limits"][0].lower()


def test_catalog_anchors_exist_in_repo():
    checked, missing = CAT.verify_anchors(str(_ROOT))
    assert checked > 80
    assert missing == []


# ---------------------------------------------------------------------------
# Formule: casi noti
# ---------------------------------------------------------------------------
def test_k_index_and_total_totals_known_case():
    assert F.k_index_c(15, 5, -15, 12, 2) == 39.0
    assert F.total_totals_c(15, -15, 12) == 57.0
    assert F.k_index_c(15, None, -15, 12, 2) is None
    assert F.total_totals_c(15, -15, None) is None


def test_sweat_known_case_and_omissions():
    # venti in nodi: 37.04 km/h = 20 kt, 55.56 km/h = 30 kt
    sw = F.sweat_miller1972(12.0, 57.0, 37.04 / 1.852, 55.56 / 1.852, 200.0, 250.0)
    assert sw == pytest.approx(494.75555538987226, abs=1e-6)
    # Td850 < 0 e TT < 49: i due termini sono omessi
    sw2 = F.sweat_miller1972(-2.0, 31.0, 20.0, 30.0, 200.0, 250.0)
    assert sw2 == pytest.approx(2 * 20 + 30 + 125 * (math.sin(math.radians(50)) + 0.2), abs=1e-6)


def test_sweat_gates_strict_vs_client():
    # vento 850 hPa < 15 kt: la variante client non azzera, la strict si'
    app = F.sweat_miller1972(10.0, 50.0, 14.0, 20.0, 200.0, 250.0)
    strict = F.sweat_miller1972(10.0, 50.0, 14.0, 20.0, 200.0, 250.0,
                                enforce_15kt_gate=True)
    assert app > 0
    assert strict == 0.0
    # termine direzionale negativo (dd500 - dd850 = -90 -> sin = -1 -> -100):
    # il client lo somma, la variante con clamp lo azzera
    app_neg = F.sweat_miller1972(10.0, 50.0, 20.0, 30.0, 90.0, 0.0)
    clamp = F.sweat_miller1972(10.0, 50.0, 20.0, 30.0, 90.0, 0.0,
                               clamp_negative_shear_term=True)
    assert app_neg < clamp
    assert clamp - app_neg == pytest.approx(100.0, abs=1e-9)


def test_theta_e_known_cases_and_tl_forms():
    te = F.theta_e_bolton_k(15.0, 12.0, 850.0, tl_form="td_form")
    assert te == pytest.approx(332.93793244266345, abs=1e-6)
    te_eq15 = F.theta_e_bolton_k(15.0, 12.0, 850.0, tl_form="eq15")
    assert te_eq15 == pytest.approx(332.9390657817549, abs=1e-6)
    # fallback RH -> Td Magnus(20,70) = 14.3673 -> 344.1735 K
    td = F.magnus_dewpoint_c(20.0, 70.0)
    assert td == pytest.approx(14.36733353348935, abs=1e-9)
    te_rh = F.theta_e_bolton_k(20.0, td, 850.0, tl_form="td_form")
    assert te_rh == pytest.approx(344.1734697479421, abs=1e-6)
    with pytest.raises(ValueError):
        F.theta_e_bolton_k(20.0, 10.0, 850.0, tl_form="boh")


def test_theta_e_tl_forms_agree_on_grid():
    max_tl = 0.0
    max_te = 0.0
    for t in (-10.0, 0.0, 10.0, 20.0, 30.0):
        for d in (-10.0, -5.0, 0.0, 10.0, 15.0, 20.0, 25.0):
            if d > t:
                continue
            a = F.bolton_tl_eq15_k(t, d)
            b = F.bolton_tl_td_form_k(t, d)
            max_tl = max(max_tl, abs(a - b))
            ea = F.theta_e_bolton_k(t, d, 850.0, tl_form="eq15")
            eb = F.theta_e_bolton_k(t, d, 850.0, tl_form="td_form")
            max_te = max(max_te, abs(ea - eb))
    assert max_tl < 0.05
    assert max_te < 0.01


def test_geopotential_and_lapse_rate_known_case():
    assert F.geopotential_to_geometric_m(3120) == pytest.approx(3117.7231861167493, abs=1e-9)
    assert F.geopotential_to_geometric_m(5840) == pytest.approx(5838.2289941738, abs=1e-9)
    h850 = F.geopotential_to_geometric_m(1500)
    h700 = F.geopotential_to_geometric_m(3000)
    h500 = F.geopotential_to_geometric_m(5500)
    assert F.lapse_rate_c_per_km(15.0, h850, 5.0, h700) == pytest.approx(6.6700919012869475, abs=1e-6)
    assert F.lapse_rate_c_per_km(5.0, h700, -15.0, h500) == pytest.approx(7.99908988441943, abs=1e-6)
    assert F.lapse_rate_c_per_km(5.0, 3000.0, 0.0, 3000.0) is None
    assert F.lapse_rate_c_per_km(5.0, None, 0.0, 3000.0) is None
    # differenza con la conversione standard: pochi metri nel range troposferico
    diff = abs(F.geopotential_to_geometric_m(5840) - F.geopotential_to_geometric_standard_m(5840))
    assert diff < 15.0


def test_lcl_lawrence_and_wind_conventions():
    assert F.lcl_lawrence_m(20.0, 14.36733353348935) == pytest.approx(125.0 * (20.0 - 14.36733353348935), abs=1e-9)
    assert F.lcl_lawrence_m(5.0, 6.0) == 0.0
    assert F.lcl_lawrence_m(None, 2.0) is None
    u, v = F.wind_to_uv_ms(10.0, 270.0)   # vento da ovest -> u positivo
    assert u == pytest.approx(10.0, abs=1e-12) and abs(v) < 1e-12
    u2, v2 = F.wind_to_uv_ms(36.0, 270.0, "kmh")
    assert u2 == pytest.approx(10.0, abs=1e-12) and abs(v2) < 1e-12
    sp, d = F.uv_to_wind_ms(10.0, 0.0)    # verso est -> direzione "da" 270
    assert sp == pytest.approx(10.0, abs=1e-12)
    assert d == pytest.approx(270.0, abs=1e-9)


def test_srh_bunkers_shear():
    levels = [(10.0, 0.0), (12.0, 0.0), (15.0, 0.0)]
    # storm motion (15, 0): SRH = (v - Cy)*(u2-u1) somma = -Cy*(15-10) = 37.5
    assert F.srh_discrete_m2s2(levels, 15.0, -7.5) == pytest.approx(37.5, abs=1e-9)
    sm = F.bunkers_rm([(10.0, 0.0), (20.0, 0.0)])
    assert sm == pytest.approx((15.0, -7.5), abs=1e-9)  # perpendicolare destra (0,-1)
    assert F.bulk_shear_ms(10.0, 0.0, 25.0, 0.0) == pytest.approx(15.0)
    # media pesata per spessore: livelli a 0 e 1000 con venti (0,0) e (10,0) -> (5,0)
    assert F.mean_wind_strata([(0.0, 0.0), (10.0, 0.0)], [0.0, 1000.0]) == pytest.approx((5.0, 0.0))


def test_brn_ehi_wmaxshear():
    assert F.brn_proxy_shear_10m_500hpa(1500.0, 20.0) == pytest.approx(7.5)
    assert F.brn(1500.0, 0.0) is None
    assert F.wmaxshear(1500.0, 20.0) == pytest.approx(math.sqrt(3000.0) * 20.0)
    assert F.ehi_app(1000.0, 150.0) == pytest.approx(1.0)
    assert F.ehi_app(50.0, 150.0) == 0.0
    assert F.ehi_canonical(1000.0, 150.0) == pytest.approx(150000.0 / 160000.0)


def test_scp_variants():
    assert F.scp_canonical(3000.0, 200.0, 30.0) == pytest.approx(18.0)
    assert F.scp_app_modified(3000.0, 30.0, 200.0) == pytest.approx(3.0 * 1.0 * 1.5)
    assert F.scp_app_modified(50.0, 30.0, 200.0) == 0.0
    assert F.scp_environment_variant(3000.0, 200.0, 30.0, 100.0) == pytest.approx(7.2)
    assert F.scp_environment_variant(3000.0, 200.0, 30.0, None) == pytest.approx(18.0)


def test_stp_variants_and_cin_sign():
    # client: CAPE/1000 * min(SRH3/50,2) * min(SH/20,1) * clamp((2000-LCL)/1000) * clamp((200-|CIN|)/150)
    assert F.stp_app_modified(3000.0, 800.0, 300.0, 20.0, 50.0) == pytest.approx(6.0)
    # environment.py: CAPE/1500 * (2000-LCL)/1000 (senza tetto superiore) * SRH1/150 * SH/20 * CIN
    assert F.stp_environment_variant(3000.0, 800.0, 150.0, 20.0, 50.0) == pytest.approx(2.4)
    assert F.stp_environment_variant(3000.0, 800.0, 150.0, 20.0, 50.0) == \
        F.stp_environment_variant(3000.0, 800.0, 150.0, 20.0, -50.0)
    # SPC fixed: (sbCAPE/1500)*(SRH1/150)*(SH/20)*clamp((2000-LCL)/1000)
    assert F.stp_canonical_fixed(3000.0, 800.0, 150.0, 20.0) == pytest.approx(2.0)
    # SPC effective: (mlCAPE/1500)*(ESRH/150)*(EBWD/12, clamp 12-18)*clamp(LCL)*clamp(CIN)
    assert F.stp_canonical_effective(3000.0, 800.0, 300.0, 20.0, 50.0) == pytest.approx(6.0)
    # CIN >= 200 -> termine 0
    assert F.stp_canonical_effective(3000.0, 800.0, 300.0, 20.0, 250.0) == 0.0
    assert F.stp_canonical_effective(None, 800.0, 300.0, 20.0, 50.0) is None


def test_ship_variants():
    app = F.ship_app_ml_proxy(3000.0, 12.0, 7.0, -30.0, 20.0, 3000.0)
    env = F.ship_environment_variant(3000.0, 12.0, 7.0, -30.0, 20.0, 3000.0)
    spc = F.ship_spc_canonical(3000.0, 12.0, 7.0, -30.0, 20.0)
    assert app == pytest.approx(3000 * 12 * 7 * 30 * 20 / 44e6)
    assert env == pytest.approx(3.6)
    assert spc == pytest.approx(app)
    # con MR basso (8 g/kg) il client 'mediterraneo' non clampa a 11, SPC si'
    app_low = F.ship_app_ml_proxy(3000.0, 8.0, 7.0, -30.0, 20.0, 3000.0)
    spc_low = F.ship_spc_canonical(3000.0, 8.0, 7.0, -30.0, 20.0)
    assert app_low < spc_low
    assert F.ship_app_ml_proxy(None, 12.0, 7.0, -30.0, 20.0, 3000.0) is None


def test_thermal_indices_known_values():
    # NWS example: 90 F (32.222 C) con RH 70% -> 105.9 F = 41.07 C
    assert F.heat_index_rothfusz_c(32.2222, 70.0) == pytest.approx(41.0677, abs=0.01)
    assert F.heat_index_rothfusz_c(20.0, 50.0) == 20.0   # sotto 27 C ritorna T
    assert F.humidex(30.0, 20.0) == pytest.approx(37.57805415441279, abs=1e-6)
    assert F.wind_chill_c(-5.0, 30.0) == pytest.approx(-12.996724811921073, abs=1e-6)
    assert F.wind_chill_c(15.0, 30.0) == 15.0
    assert F.wind_chill_c(0.0, 4.8) == 0.0
    assert F.fog_score_c(1.0, 4.0, 95.0) == 95
    assert F.fog_score_c(None, 4.0, 95.0) is None


def test_radar_derived_formulas():
    assert F.vil_density_g_m3(50.0, 10000.0) == pytest.approx(5.0)
    assert F.vil_density_g_m3(50.0, 0.0) is None
    assert F.mesh_mehs_mm(100.0) == pytest.approx(25.4)
    assert F.mesh_mehs_mm(-1.0) is None
    assert F.mwpi_pryor2010(1000.0, 7.0, 15.0, 10.0, 10.0, 5.0) == pytest.approx(17.0)
    assert F.mwpi_downburst_proxy(1000.0, 7.0, 5.0, 5.0) == pytest.approx(17.0)
    assert F.mwpi_downburst_proxy(1000.0, 5.0, 5.0, 5.0) == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------
def _mini_points_doc():
    n = 4
    bm = {
        "time": ["2026-12-30T00:00", "2026-12-30T01:00", "2026-12-30T02:00", "2026-12-30T03:00"],
        "cape": [0.0, 500.0, 1200.0, None],
        "convective_inhibition": [0.0, 25.0, 100.0, None],
        "lifted_index": [5.0, -2.0, -5.0, None],
        "k_index": [None, None, None, None],
        "temperature_2m": [2.0, 20.0, 28.0, 25.0],
        "dew_point_2m": [0.0, 12.0, 15.0, 10.0],
        "relativehumidity_2m": [80.0, 60.0, 50.0, 40.0],
        "pressure_msl": [1015.0] * n,
        "temperature_850hPa": [15.0, 15.0, 15.0, 15.0],
        "temperature_700hPa": [5.0, 5.0, 5.0, 5.0],
        "temperature_500hPa": [-15.0, -15.0, -15.0, -15.0],
        "dew_point_850hPa": [12.0, 12.0, 12.0, 12.0],
        "dew_point_700hPa": [2.0, 2.0, 2.0, 2.0],
        "relative_humidity_850hPa": [85.0] * n,
        "relative_humidity_700hPa": [80.0] * n,
        "geopotential_height_850hPa": [1500.0] * n,
        "geopotential_height_700hPa": [3000.0] * n,
        "geopotential_height_500hPa": [5500.0] * n,
        "freezing_level_height": [3000.0] * n,
        "windspeed_10m": [10.0] * n,
        "winddirection_10m": [270.0] * n,
        "wind_speed_500hPa": [72.0] * n,
        "wind_direction_500hPa": [270.0] * n,
        "wind_speed_700hPa": [50.0] * n,
        "wind_direction_700hPa": [270.0] * n,
        "wind_speed_850hPa": [37.04] * n,
        "wind_direction_850hPa": [200.0] * n,
        "total_column_integrated_water_vapour": [22.5, 25.0, 30.0, 18.0],
        "weathercode": [3, 95, 96, 1],
        "precipitation": [0.0, 2.0, 5.0, 0.0],
        "showers": [0.0, 1.0, 2.0, 0.0],
        "visibility": [10000.0] * n,
    }
    for pl in (1000, 975, 950, 925, 900, 800, 600):
        bm["wind_speed_%dhPa" % pl] = [30.0] * n
        bm["wind_direction_%dhPa" % pl] = [250.0] * n
    ec = {
        "time": bm["time"],
        "cape": [0.0, 550.0, 1300.0, None],
        "convective_inhibition": [0.0, 20.0, None, None],
        "lifted_index": [None] * n,
        "k_index": [None] * n,
        "temperature_2m": [2.0, 21.0, 29.0, 25.0],
        "dew_point_2m": [0.0, 12.0, 15.0, 10.0],
        "relativehumidity_2m": [80.0, 60.0, 50.0, 40.0],
        "pressure_msl": [1015.0] * n,
        "temperature_850hPa": [None] * n,
        "temperature_700hPa": [None] * n,
        "temperature_500hPa": [None] * n,
        "dew_point_850hPa": [None] * n,
        "dew_point_700hPa": [None] * n,
        "relative_humidity_850hPa": [None] * n,
        "relative_humidity_700hPa": [None] * n,
        "geopotential_height_850hPa": [None] * n,
        "geopotential_height_700hPa": [None] * n,
        "geopotential_height_500hPa": [None] * n,
        "freezing_level_height": [None] * n,
        "windspeed_10m": [10.0] * n,
        "winddirection_10m": [270.0] * n,
        "wind_speed_500hPa": [None] * n,
        "wind_direction_500hPa": [None] * n,
        "wind_speed_700hPa": [None] * n,
        "wind_direction_700hPa": [None] * n,
        "wind_speed_850hPa": [None] * n,
        "wind_direction_850hPa": [None] * n,
        "total_column_integrated_water_vapour": list(bm["total_column_integrated_water_vapour"]),
        "weathercode": [3, 95, 96, 1],
        "precipitation": [0.0, 2.0, 5.0, 0.0],
        "showers": [0.0, 1.0, 2.0, 0.0],
        "visibility": [10000.0] * n,
    }
    return {
        "schema_version": 4, "generated_at": "2026-12-30T00:00:00+00:00",
        "day0": "2026-12-30", "forecast_days": 1, "models": ["best_match", "ecmwf_ifs"],
        "points": [{
            "id": 0, "sigla": "XX", "lat": 45.0, "lon": 9.0, "elevation": 300.0,
            "models": {"best_match": {"hourly": bm}, "ecmwf_ifs": {"hourly": ec}},
        }],
    }


def test_audit_points_synthetic_is_deterministic_and_complete():
    doc = _mini_points_doc()
    res1 = A.audit_points(doc, source_path="mini.json")
    res2 = A.audit_points(doc, source_path="mini.json")
    assert json.dumps(res1, sort_keys=True) == json.dumps(res2, sort_keys=True)
    assert res1["snapshot"]["points"] == 1
    assert res1["cin_sign"]["best_match"]["negative"] == 0
    assert res1["checks"]
    # ECMWF: indici a pressione null con ecmwf_pressure_levels_missing
    assert res1["derived_experimental_ecmwf"]["non_null_pct"]["k_index"] == 0.0
    assert res1["derived_experimental_ecmwf"]["non_null_pct"]["pwat"] == 100.0
    # PWAT identico fra i modelli nel fixture -> identical_pairs = 4 (tutti non null)
    assert res1["inter_model"]["total_column_integrated_water_vapour"]["identical_pairs"] == 4
    # il caso SWEAT con 500 hPa a 20 kt e 850 hPa a 20 kt non e' azzerato dal gate
    assert res1["sweat_diagnostics"]["n"] == 4


def test_audit_real_snapshot_if_present():
    p = _ROOT / "data" / "latest" / "meteorisk-points.json"
    if not p.is_file():
        pytest.skip("snapshot punti non presente nella copia")
    doc = json.loads(p.read_text(encoding="utf-8"))
    res = A.audit_points(doc, source_path=str(p))
    # controlli strutturali (indipendenti dallo snapshot)
    assert res["snapshot"]["points"] > 200
    assert res["cin_sign"]["best_match"]["negative"] == 0
    assert res["geometry"]["z500_agl_ge_6000_rows"] == 0
    assert res["cross_implementation"]["theta_e_tl_max_diff_k"] < 0.05
    assert res["checks"]
    assert all(c["id"] for c in res["checks"])
