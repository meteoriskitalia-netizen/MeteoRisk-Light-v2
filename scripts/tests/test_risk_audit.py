#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'audit del sistema di rischio (intervento 6, sezione 6).

Copre, senza rete:
- estrazione statica dall'HTML attivo (opzioni #metric-select, filtri di
  separazione, esclusioni dal fill, disclaimer);
- harness Node sulle funzioni REALI del client con un dataset sintetico di
  4 punti / 2 province / 2 modelli / 3 giorni: coerenza complessivo <-> mappe
  per pericolo, R2 <-> pioggia/raffiche, aggregazione provinciale multi-punto,
  dual model = massimo dei singoli, casi senza pericolo;
- confronto con la cattura di verifica (risk_forecast_capture): rileva la
  deriva sulle soglie e i pericoli mancanti;
- determinismo del JSON di audit (due esecuzioni byte-identiche);
- presenza e forma della sezione §14 nel JSON.

Se node non e' disponibile i test che eseguono l'harness vengono saltati
(stesso criterio di test_html_js_syntax.py).
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent  # radice del repo
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from quality import risk_audit  # noqa: E402

NODE = shutil.which("node")

ALLOWED_STATES = {
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
}


def _app_html() -> Path:
    p = risk_audit.resolve_app_html(ROOT)
    if not p.exists():
        pytest.skip("HTML dell'app non trovato: %s" % p)
    return p


# --------------------------------------------------------------------------- #
# Fixture dataset sintetico (2 modelli, 3 giorni, 2 province, 4 punti)
# --------------------------------------------------------------------------- #
def _arr(v, n=72):
    return [v] * n


def _base_hourly():
    h = {
        "temperature_2m": _arr(10),
        "relativehumidity_2m": _arr(70),
        "dew_point_2m": _arr(5),
        "pressure_msl": _arr(1013),
        "cape": _arr(0),
        "precipitation_probability": _arr(10),
        "windspeed_10m": _arr(10),
        "winddirection_10m": _arr(180),
        "windspeed_100m": _arr(12),
        "winddirection_100m": _arr(190),
        "windgusts_10m": _arr(10),
        "weathercode": _arr(3),
        "precipitation": _arr(0),
        "showers": _arr(0),
        "freezing_level_height": _arr(2500),
        "visibility": _arr(10000),
        "cloud_cover": _arr(50),
        "snowfall_water_equivalent": _arr(0),
        "total_column_integrated_water_vapour": _arr(15),
        "lifted_index": _arr(2),
        "convective_inhibition": _arr(0),
        "k_index": _arr(None),
        "temperature_850hPa": _arr(15),
        "dew_point_850hPa": _arr(12),
        "temperature_700hPa": _arr(5),
        "dew_point_700hPa": _arr(2),
        "temperature_500hPa": _arr(-15),
        "relative_humidity_850hPa": _arr(60),
        "relative_humidity_700hPa": _arr(50),
        "geopotential_height_850hPa": _arr(1500),
        "geopotential_height_700hPa": _arr(3000),
        "geopotential_height_500hPa": _arr(5500),
    }
    for lvl, spd, dr in ((1000, 12, 190), (975, 13, 195), (950, 14, 200), (925, 15, 205), (900, 16, 210),
                         (850, 20, 200), (800, 22, 220), (700, 25, 220), (600, 27, 240), (500, 30, 250)):
        h["wind_speed_%dhPa" % lvl] = _arr(spd)
        h["wind_direction_%dhPa" % lvl] = _arr(dr)
    return h


def _make_dataset(tmp_path: Path):
    """4 punti: 0-1 in provincia 0 (pianura/montagna), 2-3 in provincia 1.

    Giorno 0: punto 0 raffiche 65 km/h (L2), punto 1 pioggia 25 mm/24h (L1);
    provincia 0 = livello 2 con fenomeno dominante 'wind' (punto peggiore per
    pericolo). Provincia 1 senza pericoli. Giorni 1-2 senza pericoli.
    """
    points = []
    # punto 0: raffiche 65 il giorno 0
    h0 = _base_hourly()
    h0["windgusts_10m"] = _arr(65, 24) + _arr(10, 48)
    # punto 1: pioggia 25 mm/24h il giorno 0 (solo badge L1, non fill)
    # punto 2 e 3: nessun pericolo
    specs = [
        {"id": 0, "provinceIdx": 0, "sigla": "AA", "coordIdx": 0, "lat": 45.0, "lon": 10.0, "elevation": 150,
         "hourly": h0, "daily": {"precipitation_sum": [0, 0, 0]}},
        {"id": 1, "provinceIdx": 0, "sigla": "AA", "coordIdx": 1, "lat": 45.2, "lon": 10.2, "elevation": 900,
         "hourly": _base_hourly(), "daily": {"precipitation_sum": [25, 0, 0]}},
        {"id": 2, "provinceIdx": 1, "sigla": "BB", "coordIdx": 0, "lat": 44.0, "lon": 9.0, "elevation": 100,
         "hourly": _base_hourly(), "daily": {"precipitation_sum": [0, 0, 0]}},
        {"id": 3, "provinceIdx": 1, "sigla": "BB", "coordIdx": 1, "lat": 44.2, "lon": 9.2, "elevation": 200,
         "hourly": _base_hourly(), "daily": {"precipitation_sum": [0, 0, 0]}},
    ]
    for sp in specs:
        models = {}
        for m in ("best_match", "ecmwf_ifs"):
            daily = {
                "weathercode": [3, 3, 3],
                "temperature_2m_max": [10, 10, 10],
                "temperature_2m_min": [5, 5, 5],
                "precipitation_sum": sp["daily"]["precipitation_sum"],
                "windspeed_10m_max": [10, 10, 10],
                "precipitation_probability_max": [10, 10, 10],
            }
            models[m] = {"hourly": sp["hourly"], "daily": daily}
        points.append({
            "id": sp["id"], "provinceIdx": sp["provinceIdx"], "sigla": sp["sigla"],
            "coordIdx": sp["coordIdx"], "lat": sp["lat"], "lon": sp["lon"],
            "elevation": sp["elevation"], "models": models, "summary": [],
        })
    days = ["2026-12-30", "2026-12-31", "2027-01-01"]
    provinces = []
    for idx, sigla in ((0, "AA"), (1, "BB")):
        # provincia 0: selected_point = punto 1 (pioggia L1) mentre il punto 0 ha
        # raffiche L2 -> il aggregato provinciale (punto peggiore per pericolo)
        # alza il livello rispetto al punto selezionato.
        sel = 1 if idx == 0 else 2
        provinces.append({
            "idx": idx, "sigla": sigla, "prov": "%s (%s)" % (sigla, sigla), "region": "X",
            "selected_point": {"id": sel, "score": 10, "coordIdx": 0, "lat": 45.0, "lon": 10.0},
            "days": [{"day": d, "temp_max": 10.0, "temp_min": 5.0, "precip_sum": 0.0, "prob_max": 10,
                      "wind_max": 10.0, "weathercode": 3, "humidity": 70, "pressure": 1013,
                      "precip_hourly": 0.0, "showers": 0.0, "gusts": 10.0, "wind_avg": 5.0,
                      "wind100_max": 12.0, "cape_max": 0, "freezing_max": 2500,
                      "rain_intensity_max": 0.0, "thunder_hours": 0, "hail_hours": 0,
                      "snow_hours": 0} for d in days],
        })
    points_payload = {
        "schema_version": 4, "status": "live", "generated_at": "2026-12-30T00:00:00Z",
        "forecast_days": 3, "timezone": "Europe/Rome", "models": ["best_match", "ecmwf_ifs"],
        "day0": days[0], "points": points,
    }
    prov_payload = {
        "schema_version": 4, "status": "live", "generated_at": "2026-12-30T00:00:00Z",
        "province_count": 2, "provinces": provinces,
    }
    pp = tmp_path / "points.json"
    pr = tmp_path / "provinces.json"
    pp.write_text(json.dumps(points_payload), encoding="utf-8")
    pr.write_text(json.dumps(prov_payload), encoding="utf-8")
    return pp, pr


# --------------------------------------------------------------------------- #
# A. Estrazione statica sull'HTML reale
# --------------------------------------------------------------------------- #
def test_metric_select_reali():
    html = _app_html().read_text(encoding="utf-8", errors="replace")
    ms = risk_audit.extract_metric_select(html)
    assert ms["found"] is True
    pericoli = [g for g in ms["optgroups"] if g["label"] == "Pericoli"]
    assert len(pericoli) == 1
    labels = [(o["value"], o["label"]) for o in pericoli[0]["options"]]
    assert labels == [
        ("risk_rain", "Pioggia"),
        ("risk_wind", "Vento e raffiche"),
        ("risk_thunderstorm", "Temporali"),
        ("risk_hail", "Grandine"),
        ("risk_snow", "Neve (accumulo)"),
        ("risk_freezing_rain", "Gelicidio (pioggia gelata)"),
        ("risk_ice", "Ghiaccio su strada (accumulo)"),
        ("risk_freeze_thaw", "Disgelo/rigelo notturno"),
        ("risk_cold", "Gelo (temperature minime)"),
        ("risk_heat", "Caldo"),
        ("risk_fog", "Nebbia (visibilità)"),
    ]
    dev = [o for g in ms["optgroups"] if g["label"] == "Sviluppo" for o in g["options"]]
    assert any(o["value"] == "risk_supercell" and o["dev"] for o in dev)
    assert len(ms["public_values"]) == 22
    assert len(ms["dev_values"]) == 4
    assert ms["public_values"][0] == "risk"


def test_static_checks_reali():
    html_path = _app_html()
    html = html_path.read_text(encoding="utf-8", errors="replace")
    ms = risk_audit.extract_metric_select(html)
    # dichiarato minimo ricavato dall'HTML per i controlli statici
    m = risk_audit.re.search(r"var RISK_HAZARD_METRICS = \{([\s\S]*?)\n\s*\};", html)
    assert m, "RISK_HAZARD_METRICS non trovato"
    haz = {}
    for line in m.group(1).splitlines():
        mm = risk_audit.re.search(r"(\w+):\s*\{\s*ids:\s*\[([^\]]*)\],\s*label:\s*'([^']+)'", line)
        if mm:
            ids = [x.strip().strip("'") for x in mm.group(2).split(",") if x.strip()]
            haz[mm.group(1)] = {"ids": ids, "label": mm.group(3)}
    assert len(haz) == 12, sorted(haz)
    declared = {
        "thresholds": {"fogVisM": [1000, 200, 50, 20]},
        "hazard_metrics": haz,
    }
    static = risk_audit.extract_static(html, html_path, declared, ms)
    assert static["code_checks_all_true"], [k for k, v in static["code_checks"].items() if not v]
    assert static["hazard_label_mismatches"] == []
    assert len(static["hazard_label_checks"]) == 12
    req = {r["requested"]: r for r in static["requested_6_1"]}
    assert req["Pioggia"]["status"] == "indipendente" and req["Pioggia"]["present_in_client"]
    assert req["Pioggia intensa"]["status"] == "accorpata" and not req["Pioggia intensa"]["present_in_client"]
    assert req["Vento"]["metrics"] == ["risk_wind"] and req["Raffiche"]["metrics"] == ["risk_wind"]
    assert req["Grandine"]["status"] == "indipendente_ma_esclusa_dal_complessivo"
    w = static["wording"]
    assert w["disclaimer_esposizione_vulnerabilita_effetti_esclusi"] == 1
    assert w["disclaimer_non_e_stima_di_rischio"] == 1
    # 1.3.2.29 G8: "FENOMENO DOMINANTE" e' intenzionale (definizione in Fonti,
    # titolo del badge rischi con data-phenomenon, e 1 riga di changelog).
    assert w["stringa_fenomeno_dominante"] == 3
    assert w["esposizione_maiuscolo"] == 0 and w["vulnerabilita_maiuscolo"] == 0
    assert w["nota_verde_non_allerta_ufficiale"] == 1
    assert w["nota_soglie_ingegneristiche_non_validate_mediterraneo"] >= 1
    # 1.3.2.41: commenti/legenda/tabella allineati a [1000, 200, 50, 20]; zero commenti stale
    assert len(static["stale_comments"]) == 0, static["stale_comments"]
    assert static["threshold_texts"]["fog_help_uses_table"] is True


# --------------------------------------------------------------------------- #
# B. Harness Node su dataset sintetico (funzioni reali del client)
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not NODE, reason="node non disponibile")
def test_harness_fixture_live(tmp_path):
    pp, pr = _make_dataset(tmp_path)
    html = _app_html()
    harness = SCRIPTS / "quality" / "risk_audit_harness.mjs"
    out = risk_audit.run_harness(NODE, harness, html, pp, pr)
    assert out["meta"]["extraction_missing"] == []
    assert out["meta"]["points"] == 4 and out["meta"]["provinces"] == 2
    t = out["live"]["totals"]
    assert t["cases"] == 4 * 2 * 3
    # complessivo (>=2) == massimo dei livelli >=2 delle mappe per pericolo (grandine esclusa)
    assert t["coherence_mismatch"] == 0
    assert t["coherence_ge2_eq"] == t["cases"]
    # R2 == max(badge pioggia, badge raffiche) su tutti i casi
    assert t["r2_ne_max_rain_wind"] == 0
    assert t["r2_eq_max_rain_wind"] == t["cases"]
    # il punto 0 il giorno 0 (2 modelli) e' l'unico con livello 2 (raffiche 65 km/h)
    assert t["overall_level_dist"].get("2") == 2
    assert t["driver_phenomenon"] == {"wind": 2}
    assert t["driver_id"] == {"risk": 2}
    # pioggia 25 mm/24h = L1 solo badge (fuori dal fill); nessuna grandine
    assert t["active_ge1"].get("rain") == 2 and "rain" not in t["active_ge2"]
    assert t["hail_ge1"] == 0 and t["hail_ge2"] == 0
    # provincia 0 giorno 0 = punto peggiore per pericolo (wind dal punto 0)
    prov = out["live"]["provinces"]
    assert prov["cases"] == 2 * 2 * 3
    assert prov["gt_selected_point"] == 2 and prov["lt_selected_point"] == 0
    assert prov["dual_cases"] == 2 * 3
    assert prov["dual_ne_max_single"] == 0 and prov["dual_eq_max_single"] == prov["dual_cases"]
    assert prov["dual_level_dist"].get("2") == 1 and prov["dual_driver_phenomenon"].get("wind") == 1
    # i probe dimostrano: grandine esclusa dal complessivo, pioggia 12h, vento medio non genera livello
    probes = {p["name"]: p for p in out["probes"]}
    hail = probes["hail_L2_mediumlarge"]
    assert hail["active"].get("hail") == 2 and hail["metrics"].get("risk_hail") == 2
    assert hail["summary"]["level"] == 0 and hail["comps"] == []
    assert probes["rain_12h_46_L2"]["summary"]["level"] == 2
    assert probes["wind_mean_only_90"]["active"] == {}
    assert all(v == 0 for v in probes["wind_mean_only_90"]["metrics"].values())
    assert probes["thunder_meso_dev_on"]["summary"]["level"] == 5
    assert probes["thunder_meso_no_dev"]["summary"]["level"] == 3


# --------------------------------------------------------------------------- #
# C. Confronto con la cattura di verifica
# --------------------------------------------------------------------------- #
def _probe_like(name, r2, client_levels, overall=0):
    metrics = {
        "risk_rain": client_levels.get("rain", 0),
        "risk_wind": client_levels.get("wind", 0),
        "risk_thunderstorm": client_levels.get("thunderstorm", 0),
        "risk_hail": client_levels.get("hail", 0),
        "risk_heat": client_levels.get("heat", 0),
        "risk_cold": client_levels.get("cold", 0),
        "risk_snow": client_levels.get("snow", 0),
    }
    return {
        "name": name,
        "input": {"precip_sum": 25, "gusts": 10, "temp_max": 10, "temp_min": 5,
                  "weathercode": 3, "cape_max": 0, "elevation": 100},
        "r2": r2,
        "summary": {"level": overall},
        "metrics": metrics,
    }


def test_confronto_cattura_rileva_deriva():
    probes = [_probe_like("rain_25_24h", r2=1, client_levels={"rain": 1}, overall=0)]
    res = risk_audit.compare_capture(ROOT, probes)
    assert res["available"] is True
    assert res["capture_hazards_count"] == 7
    assert res["client_public_risk_ids_count"] == 13
    assert res["missing_hazards_count"] == 6
    assert set(res["missing_hazards_in_capture"]) == {
        "snow_possible", "freezing_rain", "ice", "freeze_thaw", "extreme_cold", "fog"}
    # la cattura usa la vecchia soglia (>15 -> 3) e il vecchio R2 (>15 -> 3)
    assert res["r2_mismatches"] == 1
    assert res["level_mismatches"] == 1
    assert res["per_hazard_level_mismatches"] == {"rain": 1}
    assert res["aligned_with_current_client"] is False


def test_confronto_cattura_caso_allineato():
    # pioggia 140 mm/24h: vecchia e nuova tabella danno entrambe L4
    probes = [{
        "name": "rain_140_24h",
        "input": {"precip_sum": 140, "gusts": 10, "temp_max": 10, "temp_min": 5,
                  "weathercode": 3, "cape_max": 0, "elevation": 100},
        "r2": 4, "summary": {"level": 4},
        "metrics": {"risk_rain": 4, "risk_wind": 0, "risk_thunderstorm": 0, "risk_hail": 0,
                    "risk_heat": 0, "risk_cold": 0, "risk_snow": 0},
    }]
    res = risk_audit.compare_capture(ROOT, probes)
    assert res["r2_mismatches"] == 0
    assert res["level_mismatches"] == 0
    assert res["aligned_with_current_client"] is False  # restano 6 pericoli non coperti


# --------------------------------------------------------------------------- #
# D. Audit completo su fixture: determinismo, schema, §14
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(not NODE, reason="node non disponibile")
def test_audit_completo_deterministico_e_status(tmp_path):
    pp, pr = _make_dataset(tmp_path)
    a = risk_audit.build_audit(ROOT, points=str(pp), provinces=str(pr), node=NODE)
    b = risk_audit.build_audit(ROOT, points=str(pp), provinces=str(pr), node=NODE)
    ta = json.dumps(a, ensure_ascii=False, sort_keys=True)
    tb = json.dumps(b, ensure_ascii=False, sort_keys=True)
    assert ta == tb
    assert a["schema"] == "meteorisk.risk_methodology/1"
    html_path = _app_html()
    assert a["sources"]["html"]["bytes"] == html_path.stat().st_size
    assert a["sources"]["html"]["sha256"] == risk_audit.hashlib.sha256(html_path.read_bytes()).hexdigest()
    # tabella unica dichiarata
    th = a["declared"]["thresholds"]
    assert th["rainDaily"] == [20, 50, 90, 130]
    assert th["rainHourly"] == [10, 25, 40, 50]
    assert th["rain12h"] == [20, 45, 80, 110]
    assert th["windByBand"]["pianura"] == [40, 60, 80, 100]
    assert th["fogVisM"] == [1000, 200, 50, 20]
    assert th["heatC"] == [35, 38, 39, 40]
    assert th["fillMinLevel"] == 2
    assert a["declared"]["fill_min_level"] == 2
    assert sorted(a["declared"]["r2_covered_ids"]) == ["rain", "wind"]
    # stato §14: stati ammessi e sintesi presente
    assert a["status_14"]
    for item in a["status_14"]:
        assert item["state"] in ALLOWED_STATES, item
        assert item["scope"] and item["evidence"]
    assert a["status_14"][-1]["scope"].startswith("Sintesi intervento 6")
    # nessuna esposizione/vulnerabilita' dichiarata disponibile
    assert a["exposure_vulnerability"]["available"] is False


@pytest.mark.skipif(not NODE, reason="node non disponibile")
def test_cli_scrive_json(tmp_path):
    pp, pr = _make_dataset(tmp_path)
    out = tmp_path / "audit.json"
    rc = risk_audit.main(["--points", str(pp), "--provinces", str(pr), "--out", str(out), "--node", NODE])
    assert rc == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema"] == "meteorisk.risk_methodology/1"
    assert "\r" not in out.read_text(encoding="utf-8")
