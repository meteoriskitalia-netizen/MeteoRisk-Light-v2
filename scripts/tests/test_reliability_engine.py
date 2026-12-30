# -*- coding: utf-8 -*-
"""Test dell'indicatore di affidabilita' dei dati (§5, scripts/quality/reliability.py).

Casi sintetici per i cinque livelli, le nove componenti, i tetti per sorgente,
l'integrazione in DATA_SOURCE_STATUS.json + DATA_RELIABILITY_STATUS.json, il
determinismo e uno smoke test sul documento di stato reale del repository.
Nessuna rete; scritture solo dentro tmp_path.
"""
from __future__ import annotations

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.quality import checks as C
from scripts.quality import reliability as R
from scripts.quality.audit import main as audit_main, run_audit

EVAL_AT = "2026-12-29T22:40:00Z"


def _chk(cid, category, status, message="controllo", metrics=None, freshness=False):
    row = {"id": cid, "category": category, "status": status, "message": message}
    if metrics:
        row["metrics"] = metrics
    if freshness:
        row["freshness"] = True
    return row


def _base_checks(age=10.0, max_age=40.0):
    return [
        _chk("schema.test", "schema", "PASS", "schema ok"),
        _chk(
            "freshness.primary",
            "temporal",
            "PASS",
            "eta' ok",
            {"field": "test.generated_at", "age_min": age, "max_age_min": max_age},
            freshness=True,
        ),
    ]


def _src(sid="forecast_openmeteo", *, status="OK", realtime=True, age=10.0, max_age=40.0,
         checks=None, fallback=None, category="previsione_nwp", **extra):
    checks = _base_checks(age, max_age) if checks is None else checks
    fb = fallback if fallback is not None else {
        "policy": "test",
        "marker_field": "assente",
        "active": False,
        "markers": [],
    }
    row = {
        "id": sid,
        "name": "Sorgente test " + sid,
        "category": category,
        "status": status,
        "realtime": realtime,
        "producer_workflow": "test.yml",
        "expected_cadence_min": 20,
        "max_age_min": max_age,
        "time_kind": "emissione",
        "last_data_utc": "2026-12-29T22:30:00Z",
        "age_min": age,
        "files": [],
        "check_summary": C.summarize_checks(checks),
        "checks": checks,
        "fallback": fb,
        "limitations": [],
    }
    row.update(extra)
    return row


def _doc(sources):
    return {
        "schema": C.STATUS_SCHEMA,
        "engine": {"name": "test", "version": "1.0.0"},
        "generated_at": EVAL_AT,
        "evaluated_at": EVAL_AT,
        "snapshot": {},
        "sources": sources,
    }


# ---------------------------------------------------------------------------
# Livelli, palette, semantica
# ---------------------------------------------------------------------------
def test_livelli_palette_e_semantica():
    assert R.LEVEL_CODES == ("OTTIMA", "BUONA", "LIMITATA", "INSUFFICIENTE", "NON DISPONIBILE")
    assert [R.LEVEL_ORDER[c] for c in R.LEVEL_CODES] == [0, 1, 2, 3, 4]
    colors = [row["color"] for row in R.LEVELS]
    assert len(set(colors)) == 5
    # nessun verde/semaforo: la palette dell'affidabilita' non riusa i colori di rischio/pericolo
    risk_semaphore = {"#2E7D32", "#388E3C", "#66BB6A", "#FFEB3B", "#FBC02D", "#F57C00", "#E53935", "#D32F2F", "#C62828"}
    assert not (set(c.upper() for c in colors) & risk_semaphore)
    assert R.PALETTE["semantics"] == "reliability_only_not_hazard"
    assert R.PALETTE["risk_palette_distinct"] is True
    assert R.PALETTE["green_used"] is False
    for row in R.LEVELS:
        assert row["description"] and row["pattern"] and row["label_it"] == row["code"]
    assert "probabilita" in R.DISCLAIMER.lower()
    assert "pericolo" in R.DISCLAIMER.lower()


# ---------------------------------------------------------------------------
# Gate di stato: NON DISPONIBILE / INSUFFICIENTE
# ---------------------------------------------------------------------------
def test_gate_missing_not_collected_invalid_stale():
    missing = _src(
        "snow_metar",
        status="MISSING",
        checks=[_chk("file_presence", "schema", "FAIL", "file primario mancante")],
    )
    res = R.evaluate_source(missing)
    assert res["level"] == R.LEVEL_NON_DISPONIBILE
    assert res["components"]["integrity"]["level"] == R.LEVEL_INSUFFICIENTE
    assert any("MISSING" in r for r in res["reasons"])

    not_collected = _src(
        "satellite_engine",
        status="NOT_COLLECTED",
        age=None,
        max_age=25.0,
        checks=[_chk("info.not_collected", "schema", "INFO", "manifest satellite assente")],
    )
    res = R.evaluate_source(not_collected)
    assert res["level"] == R.LEVEL_NON_DISPONIBILE
    assert res["components"]["integrity"]["applicable"] is False

    invalid = _src(
        "stations_meteohub",
        status="INVALID",
        checks=[
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("schema.broken", "schema", "FAIL", "JSON rotto"),
            _chk("freshness.primary", "temporal", "PASS", "ok", {"age_min": 5, "max_age_min": 30}, freshness=True),
        ],
    )
    res = R.evaluate_source(invalid)
    assert res["level"] == R.LEVEL_INSUFFICIENTE
    assert res["components"]["integrity"]["level"] == R.LEVEL_INSUFFICIENTE
    assert any("INVALID" in r for r in res["reasons"])

    stale = _src(
        "radar_engine_dpc",
        status="STALE",
        age=60.0,
        max_age=25.0,
        checks=[
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("freshness.primary", "temporal", "FAIL", "troppo vecchio",
                 {"age_min": 60.0, "max_age_min": 25.0}, freshness=True),
        ],
    )
    res = R.evaluate_source(stale)
    assert res["level"] == R.LEVEL_INSUFFICIENTE
    assert res["components"]["freshness"]["level"] == R.LEVEL_INSUFFICIENTE
    assert res["components"]["integrity"]["level"] == R.LEVEL_OTTIMA
    assert any("STALE" in r for r in res["reasons"])


# ---------------------------------------------------------------------------
# Freschezza
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "ratio,expected",
    [
        (0.10, "OTTIMA"),
        (0.50, "OTTIMA"),
        (0.51, "BUONA"),
        (0.80, "BUONA"),
        (0.81, "LIMITATA"),
        (1.00, "LIMITATA"),
        (1.01, "INSUFFICIENTE"),
    ],
)
def test_freschezza_soglie(ratio, expected):
    max_age = 40.0
    src = _src(age=ratio * max_age, max_age=max_age)
    comp = R.evaluate_source(src)["components"]["freshness"]
    assert comp["level"] == expected, comp
    assert comp["metrics"]["freshness_ratio"] == round(ratio, 4)


def test_freschezza_forecast_limite_catalogo_190_min():
    # Il catalogo QC (scripts/quality/catalog.py) fissa 190 min per
    # forecast_openmeteo e derived_forecast_products (misura 2026-12-30:
    # 599 intervalli, p50 39,98 / p95 79,93 / p99 100,05 / max 180,06 min).
    from scripts.quality import catalog

    for sid in ("forecast_openmeteo", "derived_forecast_products"):
        max_age = catalog.SOURCES_BY_ID[sid].max_age_min
        assert max_age == 190.0
        for age, expected in ((95.0, "OTTIMA"), (152.0, "BUONA"),
                              (190.0, "LIMITATA"), (190.1, "INSUFFICIENTE")):
            src = _src(sid, age=age, max_age=max_age)
            comp = R.evaluate_source(src)["components"]["freshness"]
            assert comp["level"] == expected, (sid, age, comp)
    # il caso reale del 2026-12-30T17:11:33Z (106,55 min) passa da STALE a BUONA
    comp = R.evaluate_source(_src("forecast_openmeteo", age=106.55, max_age=190.0))["components"]["freshness"]
    assert comp["level"] == "BUONA"
    assert comp["metrics"]["freshness_ratio"] == 0.5608


def test_freschezza_peggiore_fra_controlli_primari_e_secondari():
    checks = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("freshness.primary", "temporal", "PASS", "ok", {"age_min": 5.0, "max_age_min": 40.0}, freshness=True),
        _chk("freshness.secondary", "temporal", "PASS", "slot", {"age_min": 28.0, "max_age_min": 40.0}, freshness=True),
    ]
    src = _src(age=5.0, max_age=40.0, checks=checks)
    comp = R.evaluate_source(src)["components"]["freshness"]
    assert comp["level"] == "BUONA"  # 28/40 = 0.70
    assert comp["metrics"]["worst"]["label"] == "freshness.secondary"

    # lag osservazioni (ore) e p90 osservazioni (minuti) entrano nello stesso rapporto
    checks2 = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("freshness.primary", "temporal", "PASS", "ok", {"age_min": 5.0, "max_age_min": 1560.0}, freshness=True),
        _chk("temporal.obs_lag", "temporal", "PASS", "lag", {"lag_hours": 71.0, "max_lag_hours": 96.0}),
        _chk("temporal.obs_age", "temporal", "PASS", "p90", {"age_min_p90": 70.0, "max_age_min": 180.0, "age_min_max": 185.0}),
    ]
    comp2 = R.evaluate_source(_src("climate_teleconnections", checks=checks2))["components"]["freshness"]
    assert comp2["level"] == "BUONA"  # 71/96 = 0.74 (peggiore di 70/180 = 0.39)
    assert comp2["metrics"]["worst"]["label"] == "temporal.obs_lag"


def test_freschezza_non_misurabile_tetto_limitata():
    checks = [
        _chk("freshness.primary", "temporal", "N/A", "no-op guard: l'eta' del file non misura la freschezza",
             {"generated_at": "2026-12-29T19:03:44Z"}),
        _chk("schema.test", "schema", "PASS", "ok"),
    ]
    src = _src("phenomena_events", age=None, max_age=None, checks=checks, category="fenomeni")
    res = R.evaluate_source(src)
    assert res["components"]["freshness"]["status"] == "non_misurabile"
    assert res["level"] == "LIMITATA"
    assert any(c["id"] == "freshness_non_misurabile" for c in res["caps"])
    assert any("non misurabile" in r for r in res["reasons"])


def test_freschezza_non_applicabile_per_reference():
    src = _src("reference_artifacts", status="REFERENCE", realtime=False, age=None, max_age=None,
               checks=[_chk("schema.test", "schema", "PASS", "ok")])
    res = R.evaluate_source(src)
    assert res["components"]["freshness"]["status"] == "non_applicabile"
    assert res["components"]["freshness"]["applicable"] is False
    assert res["level"] == "BUONA"  # tetto per artefatti statici


# ---------------------------------------------------------------------------
# Completezza
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "null_pct,all_null,series,expected",
    [
        (0.5, 0, 100, "OTTIMA"),
        (1.0, 0, 100, "OTTIMA"),
        (4.9, 0, 100, "BUONA"),
        (5.0, 0, 100, "BUONA"),
        (2.0, 5, 100, "LIMITATA"),   # serie interamente nulle -> non BUONA
        (32.83, 34, 104, "LIMITATA"),
        (35.0, 40, 100, "LIMITATA"),
        (35.1, 0, 100, "INSUFFICIENTE"),
        (10.0, 41, 100, "INSUFFICIENTE"),  # > 40% serie tutte nulle
    ],
)
def test_completezza_soglie(null_pct, all_null, series, expected):
    checks = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("completeness.hourly", "completeness", "WARN", "serie orarie",
             {"series": series, "cells": 1000, "nulls": 10, "null_pct": null_pct, "all_null_series": all_null}),
    ]
    src = _src("forecast_openmeteo", checks=checks)
    comp = R.evaluate_source(src)["components"]["completeness"]
    assert comp["level"] == expected, comp
    assert comp["metrics"]["null_pct"] == round(null_pct, 2)
    assert comp["metrics"]["all_null_series"] == all_null


def test_completezza_marine_serie_parziali_slot():
    checks = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.marine_series", "coherence", "PASS", "nessun nullo",
             {"cells": 118272, "null_cells": 0}),
    ]
    comp = R.evaluate_source(_src("marine_forecast", checks=checks))["components"]["completeness"]
    assert comp["level"] == "OTTIMA"
    assert comp["metrics"]["null_pct"] == 0.0

    checks2 = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.series_aggregate", "coherence", "PASS", "24 serie", {"series": 24}),
        _chk("info.partial_series", "completeness", "INFO", "parziali",
             {"partial": ["a:partial", "b:partial"]}),
    ]
    comp2 = R.evaluate_source(_src("climate_teleconnections", checks=checks2))["components"]["completeness"]
    assert comp2["level"] == "BUONA"  # 2/24 = 8.33%

    checks3 = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.slots_25", "completeness", "PASS", "25 slot", {"sources": 7, "offenders": []}),
    ]
    comp3 = R.evaluate_source(_src("satellite_engine", checks=checks3))["components"]["completeness"]
    assert comp3["level"] == "OTTIMA"

    comp_missing = R.evaluate_source(_src("radar_engine_dpc"))["components"]["completeness"]
    assert comp_missing["applicable"] is False


# ---------------------------------------------------------------------------
# Copertura
# ---------------------------------------------------------------------------
def test_copertura_siti_radar():
    def comp_for(ok, partial, unavailable):
        checks = [
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("info.availability_counts", "completeness", "INFO", "disponibilita'",
                 {"ok": ok, "partial": partial, "invalid": 0, "stale": 0, "unavailable": unavailable}),
        ]
        return R.evaluate_source(_src("radar_availability_opera", checks=checks))["components"]["coverage"]

    assert comp_for(29, 1, 0)["level"] == "OTTIMA"
    assert comp_for(20, 5, 5)["level"] == "BUONA"
    assert comp_for(0, 24, 6)["level"] == "LIMITATA"
    assert comp_for(5, 10, 15)["level"] == "LIMITATA"
    assert comp_for(0, 10, 20)["level"] == "INSUFFICIENTE"


def test_copertura_stazioni_fresche_metar():
    def comp_for(fresh, total=99, with_metrics=True):
        m = {"total": total, "fresh": fresh} if with_metrics else {}
        msg = "conteggi coerenti: totali=%d fresche=%d neve=0 (0+0) scartate_qc=0" % (total, fresh)
        checks = [
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("coherence.counts", "coherence", "PASS", msg, m),
        ]
        return R.evaluate_source(_src("snow_metar", checks=checks))["components"]["coverage"]

    assert comp_for(95)["level"] == "OTTIMA"
    assert comp_for(80)["level"] == "BUONA"
    assert comp_for(58)["level"] == "LIMITATA"
    assert comp_for(30)["level"] == "INSUFFICIENTE"
    # fallback: documenti di stato precedenti al campo metrics (solo messaggio)
    assert comp_for(58, with_metrics=False)["level"] == "LIMITATA"
    assert comp_for(58, with_metrics=False)["metrics"]["fresh_station_ratio"] == round(58 / 99, 4)


def test_copertura_spaziale_duplicati_e_soglia_minoritaria():
    def comp_for(duplicate, status="WARN", n=4875):
        checks = [
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("spatial.stations", "spatial", status, "punti",
                 {"n": n, "invalid": 0, "missing_or_non_numeric": 0, "outside_bbox": 0,
                  "duplicate_positions": duplicate}),
        ]
        return R.evaluate_source(_src("stations_meteohub", checks=checks))["components"]["coverage"]

    assert comp_for(0, "PASS")["level"] == "OTTIMA"
    assert comp_for(1, "WARN")["level"] == "BUONA"     # 1/4875 = 0.021% <= 0.1%
    assert comp_for(100, "WARN")["level"] == "LIMITATA"  # 2.05% > 0.1%
    assert comp_for(0, "FAIL")["level"] == "INSUFFICIENTE"


def test_copertura_satellite_sorgenti_presenti():
    checks = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.sources_count", "schema", "PASS", "7 sorgenti",
             {"sources": ["afa", "eumetsat", "a", "b", "c", "d", "e"]}),
    ]
    comp = R.evaluate_source(_src("satellite_engine", checks=checks))["components"]["coverage"]
    assert comp["level"] == "OTTIMA"
    assert comp["metrics"]["satellite_sources_present"] == 7


# ---------------------------------------------------------------------------
# Qualita' della sorgente (range fisici)
# ---------------------------------------------------------------------------
def test_qualita_sorgente_estremi():
    def comp_for(flagged, numeric, frames=None, has_signal=None):
        m = {"field": "x", "n_numeric": numeric, "extreme_flagged": flagged}
        if frames is not None:
            m = {"frames": frames, "has_signal_frames": has_signal}
        checks = [
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("physical.x", "physical", "WARN", "estremi", m),
        ]
        return R.evaluate_source(_src(checks=checks))["components"]["source_quality"]

    assert comp_for(2, 2293)["level"] == "BUONA"      # 0.087% <= 0.1%
    assert comp_for(258, 44064)["level"] == "LIMITATA"  # 0.585% > 0.1%
    assert comp_for(0, 0, frames=25, has_signal=0)["level"] == "LIMITATA"  # 25/25 senza segnale
    assert comp_for(0, 0, frames=25, has_signal=25)["level"] == "BUONA"    # 0% anomalie

    checks_fail = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("physical.x", "physical", "FAIL", "fuori range"),
    ]
    assert R.evaluate_source(_src(checks=checks_fail))["components"]["source_quality"]["level"] == "INSUFFICIENTE"

    checks_pass = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("physical.x", "physical", "PASS", "ok", {"n_numeric": 10, "extreme_flagged": 0}),
    ]
    assert R.evaluate_source(_src(checks=checks_pass))["components"]["source_quality"]["level"] == "OTTIMA"

    assert R.evaluate_source(_src())["components"]["source_quality"]["applicable"] is False


# ---------------------------------------------------------------------------
# Coerenza temporale e continuita'
# ---------------------------------------------------------------------------
def test_coerenza_temporale_warn_con_quota():
    def comp_for(violations, pairs, status="WARN"):
        checks = [
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("coherence.x", "coherence", status, "x", {"violations": violations, "n_pairs": pairs}),
        ]
        return R.evaluate_source(_src(checks=checks))["components"]["temporal_coherence"]

    assert comp_for(2, 4875)["level"] == "BUONA"       # 0.041%
    assert comp_for(100, 44064)["level"] == "LIMITATA"  # 0.227%
    assert comp_for(0, 100, "PASS")["level"] == "OTTIMA"

    checks_fail = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.x", "coherence", "FAIL", "incoerente"),
    ]
    assert R.evaluate_source(_src(checks=checks_fail))["components"]["temporal_coherence"]["level"] == "INSUFFICIENTE"

    checks_noshare = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.x", "coherence", "WARN", "anomalia dichiarata senza quota"),
    ]
    assert R.evaluate_source(_src(checks=checks_noshare))["components"]["temporal_coherence"]["level"] == "LIMITATA"


def test_continuita_buchi_slot_registro():
    checks_gap = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("temporal.serie", "temporal", "PASS", "serie", {"n": 96, "gaps": 0}),
    ]
    comp = R.evaluate_source(_src("derived_forecast_products", checks=checks_gap))["components"]["continuity"]
    assert comp["level"] == "OTTIMA"
    assert comp["metrics"]["continuity_gaps"] == 0

    checks_gap2 = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("temporal.serie", "temporal", "PASS", "serie", {"n": 96, "gaps": 2}),
    ]
    assert R.evaluate_source(_src(checks=checks_gap2))["components"]["continuity"]["level"] == "LIMITATA"

    checks_slots = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("coherence.slots_25", "completeness", "PASS", "25 slot", {"sources": 7}),
        _chk("coherence.slot_allineato", "coherence", "PASS", "allineato"),
    ]
    assert R.evaluate_source(_src("satellite_engine", checks=checks_slots))["components"]["continuity"]["level"] == "OTTIMA"

    checks_reg = [
        _chk("coherence.jsonl", "coherence", "PASS", "ok", {"records": 31344, "bad_json_lines": 0, "span_days": 28.48}),
    ]
    comp_reg = R.evaluate_source(
        _src("severe_predictions_register", status="REFERENCE", realtime=False, age=None, max_age=None, checks=checks_reg)
    )["components"]["continuity"]
    assert comp_reg["level"] == "OTTIMA"

    assert R.evaluate_source(_src())["components"]["continuity"]["applicable"] is False


# ---------------------------------------------------------------------------
# Elaborazione, fallback, tetti
# ---------------------------------------------------------------------------
def test_processing_unita_validation_gate_qc_counters():
    checks_warn = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("units.x", "unit", "WARN", "unita' non dichiarate", {"declared": False}),
    ]
    comp = R.evaluate_source(_src(checks=checks_warn))["components"]["processing_quality"]
    assert comp["level"] == "LIMITATA"
    assert comp["metrics"]["unit_warn"] == 1

    checks_ok = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("units.x", "unit", "PASS", "ok", {"declared_keys": 5}),
        _chk("coherence.validation_gate", "coherence", "PASS", "valid=true", {"checks": 4944}),
        _chk("info.qc_counters", "completeness", "INFO", "qc", {"values_out_of_range": 1}),
    ]
    comp2 = R.evaluate_source(_src(checks=checks_ok))["components"]["processing_quality"]
    assert comp2["level"] == "OTTIMA"
    assert comp2["metrics"]["validation_checks"] == 4944

    checks_sem = [
        _chk("schema.test", "schema", "PASS", "ok"),
        _chk("info.temp_semantics_unconfirmed", "coherence", "INFO", "semantica non confermata",
             {"semantics_confirmed": False}),
    ]
    assert R.evaluate_source(_src(checks=checks_sem))["components"]["processing_quality"]["level"] == "LIMITATA"


def test_fallback_tetto_per_sorgente():
    def fb_checks():
        return [
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("freshness.primary", "temporal", "PASS", "ok", {"age_min": 5.0, "max_age_min": 25.0}, freshness=True),
        ]

    fb = {"policy": "p", "marker_field": "m", "active": True,
          "markers": ["latest.warnings: volume publish skipped: ultimo volume valido conservato"]}
    radar = _src("radar_engine_dpc", age=5.0, max_age=25.0, checks=fb_checks(), fallback=fb)
    res = R.evaluate_source(radar)
    assert res["components"]["processing_quality"]["level"] == "LIMITATA"
    assert res["level"] == "LIMITATA"
    assert any("fallback" in r for r in res["reasons"])

    fb_st = {"policy": "p", "marker_field": "m", "active": True,
             "markers": ["raffica stimata dichiarata (gust_est_1h_ms=23 stazioni)"]}
    stations = _src("stations_meteohub", age=5.0, max_age=30.0, checks=fb_checks(), fallback=fb_st)
    res_st = R.evaluate_source(stations)
    assert res_st["components"]["processing_quality"]["level"] == "BUONA"
    assert res_st["level"] == "BUONA"

    # fallback su sorgente OTTIMA senza tetto specifico -> LIMITATA (default prudente)
    forecast = _src("forecast_openmeteo", age=5.0, max_age=190.0, checks=fb_checks(), fallback=fb_st)
    assert R.evaluate_source(forecast)["level"] == "LIMITATA"


def test_tetti_dichiarati_per_sorgente():
    def clean_checks(sid):
        base = _base_checks(5.0, 45.0) if sid != "reference_artifacts" else [_chk("schema.test", "schema", "PASS", "ok")]
        return base

    derived = R.evaluate_source(_src("radar_derived_products", age=5.0, max_age=25.0,
                                     checks=clean_checks("radar_derived_products")))
    assert derived["level"] == "LIMITATA"
    assert derived["components"]["processing_quality"]["level"] == "OTTIMA"

    syn = R.evaluate_source(_src("synoptic_surface", age=5.0, max_age=1560.0,
                                 checks=clean_checks("synoptic_surface")))
    assert syn["level"] == "LIMITATA"

    ref = R.evaluate_source(_src("reference_artifacts", status="REFERENCE", realtime=False,
                                 age=None, max_age=None, checks=clean_checks("reference_artifacts")))
    assert ref["level"] == "BUONA"

    reg = R.evaluate_source(_src("severe_predictions_register", status="REFERENCE", realtime=False,
                                 age=None, max_age=None,
                                 checks=[_chk("schema.test", "schema", "PASS", "ok"),
                                         _chk("coherence.jsonl", "coherence", "PASS", "ok",
                                              {"records": 10, "bad_json_lines": 0, "span_days": 2.0})]))
    assert reg["level"] == "BUONA"

    # sorgente pulita -> OTTIMA (la regola non degrada per default)
    clean = R.evaluate_source(_src("hydro_criticality_dpc", age=10.0, max_age=1500.0))
    assert clean["level"] == "OTTIMA"
    assert clean["reasons"]  # motivazione sempre presente


# ---------------------------------------------------------------------------
# Documento, determinismo, integrazione con l'audit
# ---------------------------------------------------------------------------
def test_documento_determinismo_e_sezione_compatta():
    sources = [
        _src("forecast_openmeteo", checks=[
            _chk("schema.test", "schema", "PASS", "ok"),
            _chk("freshness.primary", "temporal", "PASS", "ok", {"age_min": 10.0, "max_age_min": 40.0}, freshness=True),
            _chk("completeness.hourly", "completeness", "WARN", "nulli",
                 {"series": 104, "null_pct": 32.83, "all_null_series": 34}),
        ]),
        _src("hydro_criticality_dpc", age=10.0, max_age=1500.0),
    ]
    doc_in = _doc(sources)
    rel1 = R.build_reliability_document(doc_in)
    rel2 = R.build_reliability_document(doc_in)
    assert json.dumps(rel1, ensure_ascii=False, sort_keys=True) == json.dumps(rel2, ensure_ascii=False, sort_keys=True)
    assert rel1["schema"] == R.SCHEMA
    assert rel1["generated_at"] == EVAL_AT
    assert rel1["source_status"]["schema"] == C.STATUS_SCHEMA
    assert rel1["summary"]["sources_total"] == 2
    assert sum(rel1["summary"]["by_level"].values()) == 2
    assert set(rel1["summary"]["by_level"]) == set(R.LEVEL_CODES)
    assert rel1["definitions"]["not_probability"] is True
    assert rel1["definitions"]["not_hazard"] is True
    for row in rel1["sources"]:
        assert set(row["components"]) == set(R.COMPONENT_NAMES)
        assert row["level"] in R.LEVEL_CODES
        assert row["reasons"]
        assert row["level_color"] in R.PALETTE["levels"].values()

    section = R.build_status_section(rel1)
    assert section["schema"] == R.STATUS_SECTION_SCHEMA
    assert section["summary"] == rel1["summary"]
    assert set(section["by_source"]) == {"forecast_openmeteo", "hydro_criticality_dpc"}
    assert section["by_source"]["forecast_openmeteo"]["level"] == "LIMITATA"
    assert section["by_source"]["hydro_criticality_dpc"]["level"] == "OTTIMA"
    assert section["palette"]["semantics"] == "reliability_only_not_hazard"
    # serializzabile in JSON rigoroso (niente NaN)
    json.dumps(rel1, ensure_ascii=False, allow_nan=False)
    json.dumps(section, ensure_ascii=False, allow_nan=False)


def test_input_non_valido():
    with pytest.raises(ValueError):
        R.build_reliability_document({"schema": "altro/1", "sources": []})
    with pytest.raises(ValueError):
        R.build_reliability_document({"schema": C.STATUS_SCHEMA, "sources": []})


def test_audit_integra_affidabilita_e_file_separato(tmp_path):
    status_out = tmp_path / "docs" / "DATA_SOURCE_STATUS.json"
    rel_out = tmp_path / "docs" / "DATA_RELIABILITY_STATUS.json"
    rc = audit_main([
        "--root", str(tmp_path),
        "--now", "2026-12-29T22:40:00Z",
        "--out", str(status_out),
        "--reliability-out", str(rel_out),
        "--quiet",
    ])
    assert rc == 0
    status = json.loads(status_out.read_text(encoding="utf-8"))
    rel = json.loads(rel_out.read_text(encoding="utf-8"))
    assert status["schema"] == C.STATUS_SCHEMA
    assert "reliability" in status and status["reliability"]["schema"] == R.STATUS_SECTION_SCHEMA
    assert rel["schema"] == R.SCHEMA
    # repo vuoto: tutte le sorgenti MISSING/NOT_COLLECTED -> NON DISPONIBILE
    assert rel["summary"]["sources_total"] == 19
    assert rel["summary"]["by_level"]["NON DISPONIBILE"] == 19
    assert set(status["reliability"]["by_source"]) == {s["id"] for s in rel["sources"]}
    for row in rel["sources"]:
        emb = status["reliability"]["by_source"][row["id"]]
        assert emb["level"] == row["level"]
        assert emb["reasons"] == row["reasons"]
    for path in (status_out, rel_out):
        raw = path.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw


def test_cli_reliability_e_errore(tmp_path):
    doc = _doc([_src("hydro_criticality_dpc", age=10.0, max_age=1500.0)])
    inp = tmp_path / "status.json"
    out = tmp_path / "rel.json"
    inp.write_text(json.dumps(doc), encoding="utf-8")
    rc = R.main(["--status", str(inp), "--out", str(out), "--quiet"])
    assert rc == 0
    rel = json.loads(out.read_text(encoding="utf-8"))
    assert rel["schema"] == R.SCHEMA
    assert rel["sources"][0]["level"] == "OTTIMA"

    rc_err = R.main(["--status", str(tmp_path / "manca.json"), "--out", str(out), "--quiet"])
    assert rc_err == 1


# ---------------------------------------------------------------------------
# Smoke test sul documento di stato reale del repository
# ---------------------------------------------------------------------------
def test_smoke_repo_reale_affidabilita():
    status_path = os.path.join(ROOT, "docs", "DATA_SOURCE_STATUS.json")
    if not os.path.isfile(status_path):
        pytest.skip("docs/DATA_SOURCE_STATUS.json assente in questa copia")
    with open(status_path, "r", encoding="utf-8") as handle:
        status = json.load(handle)
    if status.get("schema") != C.STATUS_SCHEMA:
        pytest.skip("status QC di schema diverso")
    rel = R.build_reliability_document(status)
    assert rel["summary"]["sources_total"] == len(status["sources"]) == len(rel["sources"])
    assert sum(rel["summary"]["by_level"].values()) == rel["summary"]["sources_total"]
    assert set(rel["summary"]["by_level"]) == set(R.LEVEL_CODES)
    for row in rel["sources"]:
        assert row["level"] in R.LEVEL_CODES
        assert row["level_order"] == R.LEVEL_ORDER[row["level"]]
        assert row["reasons"] and all(isinstance(x, str) for x in row["reasons"])
        assert set(row["components"]) == set(R.COMPONENT_NAMES)
        assert row["last_update"]["last_data_utc"] is not None or row["status"] in ("MISSING", "NOT_COLLECTED")
        assert isinstance(row["limitations"], list)
        for comp in row["components"].values():
            if comp["applicable"] and comp["level"] is not None:
                assert comp["level"] in R.LEVEL_CODES
    embedded = status.get("reliability")
    if embedded:
        assert embedded["schema"] == R.STATUS_SECTION_SCHEMA
        assert embedded["summary"] == rel["summary"]
        for row in rel["sources"]:
            assert embedded["by_source"][row["id"]]["level"] == row["level"]

    if os.path.isfile(os.path.join(ROOT, "data", "latest", "metadata.json")):
        doc = run_audit(ROOT, now=_now(), out_path=None)
        assert doc["schema"] == C.STATUS_SCHEMA
        assert doc["reliability"]["schema"] == R.STATUS_SECTION_SCHEMA
        assert sum(doc["reliability"]["summary"]["by_level"].values()) == 19


def _now():
    import datetime as dt

    return dt.datetime(2026, 12, 29, 22, 40, 0, tzinfo=dt.timezone.utc)
