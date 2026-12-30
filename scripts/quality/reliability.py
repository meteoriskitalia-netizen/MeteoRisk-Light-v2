#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Indicatore di affidabilita' dei dati MeteoRisk (disciplinare §5).

Deriva il livello di affidabilita' di ogni sorgente dal documento di stato del
motore di controllo qualita' (docs/DATA_SOURCE_STATUS.json, schema
``meteorisk.data_quality_status/1``). Non legge i dati e non usa l'ora del
sistema: e' una funzione deterministica del documento di stato QC.

Livelli (dal migliore al peggiore):
  OTTIMA, BUONA, LIMITATA, INSUFFICIENTE, NON DISPONIBILE

Nessun punteggio 0-100: si applica la regola del componente peggiore
(worst-case) su nove componenti misurate, tetti dichiarati per sorgente e
gate di stato. Tutte le soglie sono scelte ingegneristiche dichiarate in
docs/RELIABILITY_THRESHOLDS.md (non validate scientificamente).

L'affidabilita' del dato NON e' la probabilita' di un fenomeno e NON e' un
indicatore di pericolo/rischio: la palette e' dedicata (blu/viola/grigio,
mai verde semaforo) e separata da quella dei rischi.

Uso:
  python -m scripts.quality.reliability
  python -m scripts.quality.reliability --status docs/DATA_SOURCE_STATUS.json \
      --out docs/DATA_RELIABILITY_STATUS.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any

from .checks import STATUS_SCHEMA

ENGINE_NAME = "MeteoRisk Data Reliability Engine"
ENGINE_VERSION = "1.0.0"
SCHEMA = "meteorisk.data_reliability_status/1"
STATUS_SECTION_SCHEMA = "meteorisk.data_reliability_summary/1"
THRESHOLDS_DOC = "docs/RELIABILITY_THRESHOLDS.md"
ENGINE_DOC = "docs/DATA_RELIABILITY_ENGINE.md"

LEVEL_OTTIMA = "OTTIMA"
LEVEL_BUONA = "BUONA"
LEVEL_LIMITATA = "LIMITATA"
LEVEL_INSUFFICIENTE = "INSUFFICIENTE"
LEVEL_NON_DISPONIBILE = "NON DISPONIBILE"

LEVEL_ORDER = {
    LEVEL_OTTIMA: 0,
    LEVEL_BUONA: 1,
    LEVEL_LIMITATA: 2,
    LEVEL_INSUFFICIENTE: 3,
    LEVEL_NON_DISPONIBILE: 4,
}
LEVEL_CODES = (
    LEVEL_OTTIMA,
    LEVEL_BUONA,
    LEVEL_LIMITATA,
    LEVEL_INSUFFICIENTE,
    LEVEL_NON_DISPONIBILE,
)

# Palette DEDICATA all'affidabilita' del dato: nessun verde, nessun giallo/arancio/rosso
# semaforo (quelli restano ai rischi/pericolo). Vedi docs/DATA_RELIABILITY_ENGINE.md §6.
LEVELS = (
    {
        "code": LEVEL_OTTIMA,
        "order": 0,
        "label_it": "OTTIMA",
        "color": "#1B4F72",
        "pattern": "pieno",
        "icon": "diamante pieno",
        "description": "tutti i componenti misurati soddisfano i criteri piu' alti; nessun tetto o fallback attivo",
    },
    {
        "code": LEVEL_BUONA,
        "order": 1,
        "label_it": "BUONA",
        "color": "#2E86C1",
        "pattern": "pieno",
        "icon": "diamante pieno",
        "description": "componenti misurati con anomalie minori sotto soglia oppure limite dichiarato non operativo",
    },
    {
        "code": LEVEL_LIMITATA,
        "order": 2,
        "label_it": "LIMITATA",
        "color": "#7FB3D5",
        "pattern": "pieno chiaro",
        "icon": "diamante vuoto",
        "description": "almeno un componente misurato oltre soglia, fallback attivo o elaborazione dichiarata sperimentale/non validata",
    },
    {
        "code": LEVEL_INSUFFICIENTE,
        "order": 3,
        "label_it": "INSUFFICIENTE",
        "color": "#6C3483",
        "pattern": "tratteggio fitto",
        "icon": "triangolo",
        "description": "integrita' compromessa (FAIL strutturali/INVALID) oppure dato oltre il limite di freschezza (STALE)",
    },
    {
        "code": LEVEL_NON_DISPONIBILE,
        "order": 4,
        "label_it": "NON DISPONIBILE",
        "color": "#6E6E6E",
        "pattern": "tratteggio rado",
        "icon": "croce",
        "description": "file primario assente (MISSING) o sorgente non raccolta in questo snapshot (NOT_COLLECTED)",
    },
)

PALETTE = {
    "semantics": "reliability_only_not_hazard",
    "risk_palette_distinct": True,
    "green_used": False,
    "levels": {row["code"]: row["color"] for row in LEVELS},
    "note": (
        "Palette dedicata all'affidabilita' del dato (blu -> viola -> grigio, mai verde/semaforo). "
        "Non riusare questi colori per pericolo, rischio o assenza di pericolo: il verde di assenza "
        "di pericolo resta esclusivo dei rischi. L'affidabilita' del dato non e' la probabilita' "
        "ne' l'intensita' di un fenomeno meteorologico."
    ),
}

DISCLAIMER = (
    "L'affidabilita' del dato misura la qualita' tecnica del dato pubblicato (freschezza, "
    "completezza, copertura, integrita', coerenza, continuita', elaborazione, fallback). "
    "NON e' la probabilita' di un fenomeno meteorologico, NON e' un livello di pericolo o di "
    "rischio e non usa la palette dei rischi."
)

# Profili per sorgente: famiglia di criteri, tetti dichiarati (motivati dalle
# limitazioni del catalogo QC), tetto in caso di fallback attivo.
PROFILES: dict[str, dict[str, Any]] = {
    "forecast_openmeteo": {"family": "modelli", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "derived_forecast_products": {"family": "modelli_derivati", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "stations_meteohub": {"family": "stazioni", "caps": [], "fallback_cap": LEVEL_BUONA},
    "snow_metar": {"family": "stazioni_metar", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "radar_engine_dpc": {"family": "radar", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "radar_availability_opera": {"family": "radar_disponibilita", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "radar_nowcast": {
        "family": "nowcast",
        "caps": [
            (
                LEVEL_BUONA,
                "verifica operativa non indipendente (confronto con SRI della stessa fonte); "
                "lead oltre 15/30/60 min non ufficiali",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
    "radar_accumulation": {
        "family": "radar",
        "caps": [
            (
                LEVEL_BUONA,
                "SRT1 e' una stima radar con integrazione a terra; la validazione interna non e' indipendente",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
    "radar_derived_products": {
        "family": "radar_derivati",
        "caps": [
            (
                LEVEL_LIMITATA,
                "stime sperimentali (rain_intense, snow_est) con soglie ingegneristiche non validate "
                "sull'Italia; snow_est usa TEMP con semantica non confermata",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
    "satellite_engine": {"family": "satellite", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "marine_forecast": {"family": "mare", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "marine_map_meteohub": {"family": "mare", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "hydro_criticality_dpc": {"family": "criticita", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "climate_teleconnections": {"family": "teleconnessioni", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "phenomena_events": {
        "family": "fenomeni",
        "caps": [
            (
                LEVEL_LIMITATA,
                "tier SUSPECT/CORROBORATED senza verifica esterna (nessuna etichetta VERIFIED senza "
                "report esterni)",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
    "synoptic_surface": {
        "family": "sinottica",
        "caps": [
            (
                LEVEL_LIMITATA,
                "classificazione euristica fronti/blocchi non validata quantitativamente",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
    "risk_skill": {"family": "verifica_rischio", "caps": [], "fallback_cap": LEVEL_LIMITATA},
    "reference_artifacts": {
        "family": "riferimento",
        "caps": [
            (
                LEVEL_BUONA,
                "artefatti statici/datati di riferimento, non un feed operativo",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
    "severe_predictions_register": {
        "family": "registro",
        "caps": [
            (
                LEVEL_BUONA,
                "registro append-only materiale per future validazioni, non una verita' di terreno",
            )
        ],
        "fallback_cap": LEVEL_LIMITATA,
    },
}
DEFAULT_PROFILE = {"family": "generica", "caps": [], "fallback_cap": LEVEL_LIMITATA}

# Soglie (scelte ingegneristiche, rispecchiate in docs/RELIABILITY_THRESHOLDS.md).
FRESHNESS_OT = 0.50
FRESHNESS_OK = 0.80
COMPLETENESS_OT_NULL_PCT = 1.0
COMPLETENESS_OK_NULL_PCT = 5.0
COMPLETENESS_MAX_NULL_PCT = 35.0
COMPLETENESS_MAX_ALL_NULL_RATIO = 0.40
COMPLETENESS_OK_PARTIAL_RATIO = 0.10
COMPLETENESS_MAX_PARTIAL_RATIO = 0.30
COVERAGE_MINOR_SHARE = 0.001  # 0.1%
COVERAGE_RADAR_OK_RATIO = 0.90
COVERAGE_RADAR_USABLE_BUONA = 0.80
COVERAGE_RADAR_OK_BUONA = 0.50
COVERAGE_RADAR_USABLE_MIN = 0.50
COVERAGE_FRESH_OTTIMA = 0.90
COVERAGE_FRESH_BUONA = 0.75
COVERAGE_FRESH_MIN = 0.50
ANOMALY_MINOR_SHARE = 0.001  # 0.1%
EXPECTED_SATELLITE_SOURCES = 7


# ---------------------------------------------------------------------------
# Utilità
# ---------------------------------------------------------------------------
def _num(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value == value
        and value not in (float("inf"), float("-inf"))
    )


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def _clean(value: Any) -> Any:
    """Serializzazione JSON senza NaN/Infinity."""
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return value
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def _profile_for(src: dict) -> dict[str, Any]:
    profile = PROFILES.get(src.get("id"))
    if profile is None:
        return dict(DEFAULT_PROFILE)
    return profile


def _check(src: dict, check_id: str) -> dict | None:
    for c in src.get("checks") or []:
        if c.get("id") == check_id:
            return c
    return None


def _comp(
    applicable: bool,
    level: str | None,
    reason: str,
    *,
    status: str | None = None,
    metrics: dict | None = None,
) -> dict:
    return {
        "applicable": bool(applicable),
        "level": level,
        "status": status or ("misurata" if applicable else "non_misurata"),
        "reason": reason,
        "metrics": _clean(metrics or {}),
    }


def _completeness_level(null_pct: float, all_null_series: int, series: int) -> str:
    all_ratio = (all_null_series / series) if series else 0.0
    if null_pct <= COMPLETENESS_OT_NULL_PCT and all_null_series == 0:
        return LEVEL_OTTIMA
    if null_pct <= COMPLETENESS_OK_NULL_PCT and all_null_series == 0:
        return LEVEL_BUONA
    if null_pct <= COMPLETENESS_MAX_NULL_PCT and all_ratio <= COMPLETENESS_MAX_ALL_NULL_RATIO:
        return LEVEL_LIMITATA
    return LEVEL_INSUFFICIENTE


# ---------------------------------------------------------------------------
# Componenti
# ---------------------------------------------------------------------------
def _eval_freshness(src: dict) -> dict:
    if not src.get("realtime"):
        return _comp(
            False,
            None,
            "non applicabile: artefatto di riferimento/statico (realtime=false)",
            status="non_applicabile",
        )
    ratios: list[dict[str, Any]] = []
    age = src.get("age_min")
    max_age = src.get("max_age_min")
    if _num(age) and _num(max_age) and max_age > 0:
        ratios.append(
            {
                "label": "eta' principale",
                "ratio": _round(age / max_age),
                "age_min": age,
                "max_age_min": max_age,
            }
        )
    for c in src.get("checks") or []:
        m = c.get("metrics") or {}
        if (
            c.get("freshness")
            and _num(m.get("age_min"))
            and _num(m.get("max_age_min"))
            and m.get("max_age_min", 0) > 0
        ):
            ratios.append(
                {
                    "label": c.get("id"),
                    "field": m.get("field"),
                    "ratio": _round(m["age_min"] / m["max_age_min"]),
                    "age_min": m["age_min"],
                    "max_age_min": m["max_age_min"],
                }
            )
        if _num(m.get("lag_hours")) and _num(m.get("max_lag_hours")) and m.get("max_lag_hours", 0) > 0:
            ratios.append(
                {
                    "label": c.get("id"),
                    "field": m.get("field"),
                    "ratio": _round(m["lag_hours"] / m["max_lag_hours"]),
                    "age_hours": m["lag_hours"],
                    "max_lag_hours": m["max_lag_hours"],
                }
            )
        if _num(m.get("age_min_p90")) and _num(m.get("max_age_min")) and m.get("max_age_min", 0) > 0:
            ratios.append(
                {
                    "label": (c.get("id") or "") + ".p90",
                    "field": m.get("field"),
                    "ratio": _round(m["age_min_p90"] / m["max_age_min"]),
                    "age_min": m["age_min_p90"],
                    "age_min_max": m.get("age_min_max"),
                    "max_age_min": m["max_age_min"],
                }
            )
    if not ratios:
        return _comp(
            False,
            None,
            "freschezza non misurabile dal file (nessun timestamp/limite utilizzabile nel QC)",
            status="non_misurabile",
        )
    worst = max(ratios, key=lambda r: r["ratio"])
    ratio = float(worst["ratio"])
    if src.get("status") == "STALE" or ratio > 1.0:
        level = LEVEL_INSUFFICIENTE
    elif ratio <= FRESHNESS_OT:
        level = LEVEL_OTTIMA
    elif ratio <= FRESHNESS_OK:
        level = LEVEL_BUONA
    else:
        level = LEVEL_LIMITATA
    if "age_hours" in worst:
        reason = (
            "freschezza: %s lag %.2f h / limite %.2f h (rapporto %.2f)"
            % (worst["label"], worst["age_hours"], worst["max_lag_hours"], ratio)
        )
    else:
        reason = (
            "freschezza: %s eta' %.2f min / limite %.2f min (rapporto %.2f)"
            % (worst["label"], worst["age_min"], worst["max_age_min"], ratio)
        )
    return _comp(
        True,
        level,
        reason,
        metrics={"freshness_ratio": ratio, "worst": worst, "ratios": ratios},
    )


def _eval_integrity(src: dict) -> dict:
    status = src.get("status")
    checks = src.get("checks") or []
    if status == "NOT_COLLECTED":
        return _comp(
            False,
            None,
            "sorgente non raccolta in questo snapshot: integrita' non valutabile",
            status="non_valutabile",
        )
    if status == "MISSING":
        fails = [c.get("id") for c in checks if c.get("status") == "FAIL"]
        return _comp(
            True,
            LEVEL_INSUFFICIENTE,
            "file primario assente (MISSING): %s" % (", ".join(str(x) for x in fails) or "file mancante"),
            metrics={"missing": True, "fail_ids": fails},
        )
    fails = [c for c in checks if c.get("status") == "FAIL"]
    structural = [c for c in fails if not c.get("freshness")]
    schema_checks = [c for c in checks if c.get("category") == "schema"]
    if structural or status == "INVALID":
        ids = [c.get("id") for c in (structural or fails)]
        return _comp(
            True,
            LEVEL_INSUFFICIENTE,
            "%d controlli FAIL strutturali: %s" % (len(fails), ", ".join(str(x) for x in ids[:8])),
            metrics={"fail": len(fails), "fail_ids": ids, "schema_checks": len(schema_checks)},
        )
    notes = []
    if fails:
        notes.append("%d FAIL di sola freschezza (gestiti nel componente freschezza)" % len(fails))
    return _comp(
        True,
        LEVEL_OTTIMA,
        "nessun FAIL strutturale (%d controlli schema, %d controlli totali)%s"
        % (len(schema_checks), len(checks), ("; " + "; ".join(notes)) if notes else ""),
        metrics={
            "fail": len(fails),
            "schema_checks": len(schema_checks),
            "checks_total": len(checks),
        },
    )


def _eval_completeness(src: dict) -> dict:
    checks = src.get("checks") or []
    candidates: list[tuple[str, str, dict]] = []
    handled: set[str] = set()

    def add(level: str, reason: str, **metrics: Any) -> None:
        candidates.append((level, reason, metrics))

    for c in checks:
        cid = c.get("id") or ""
        m = c.get("metrics") or {}
        if cid == "completeness.hourly" and _num(m.get("null_pct")):
            handled.add(cid)
            null_pct = float(m["null_pct"])
            series = int(m.get("series") or 0)
            all_null = int(m.get("all_null_series") or 0)
            level = _completeness_level(null_pct, all_null, series)
            all_ratio = (all_null / series) if series else 0.0
            reason = (
                "completezza serie orarie del dataset NWP (non del punto selezionato): "
                "%.2f%% dei valori presenti, %.2f%% celle nulle" % (100.0 - null_pct, null_pct)
            )
            if _num(m.get("cells")) and _num(m.get("nulls")) and int(m["cells"]) > 0:
                reason += " (%d/%d)" % (int(m["nulls"]), int(m["cells"]))
            reason += ", %d/%d serie mancanti (%.2f%%" % (all_null, series, 100.0 * all_ratio)
            if _num(m.get("cells_in_all_null_series")):
                reason += ", %d celle" % int(m["cells_in_all_null_series"])
            reason += ")"
            partial_top = m.get("partial_null_top") or []
            if isinstance(partial_top, list) and partial_top and isinstance(partial_top[0], dict):
                pt = partial_top[0]
                reason += "; %d serie parziale (%s: %s nulli)" % (
                    int(m.get("partial_null_series") or len(partial_top)),
                    pt.get("name") or "n.d.",
                    pt.get("nulls"),
                )
            add(
                level,
                reason,
                null_pct=_round(null_pct, 2),
                all_null_series=all_null,
                series=series,
                cells=m.get("cells"),
                nulls=m.get("nulls"),
            )
        if cid in ("coherence.marine_series", "coherence.ext_nulls_have_reason") and _num(
            m.get("null_cells")
        ) and _num(m.get("cells")) and m.get("cells", 0) > 0:
            handled.add(cid)
            null_pct = 100.0 * float(m["null_cells"]) / float(m["cells"])
            level = _completeness_level(null_pct, 0, 1)
            add(
                level,
                "%s: %s celle nulle su %s (%.2f%%)"
                % (cid, m["null_cells"], m["cells"], null_pct),
                null_pct=_round(null_pct, 4),
                cells=m["cells"],
                null_cells=m["null_cells"],
            )

    c = _check(src, "coherence.slots_25")
    if c:
        handled.add("coherence.slots_25")
        m = c.get("metrics") or {}
        if c.get("status") == "PASS":
            add(
                LEVEL_OTTIMA,
                "slot completi: %s sorgenti x 25 slot" % (m.get("sources", "tutte")),
                satellite_sources=m.get("sources"),
            )
        elif c.get("status") == "WARN":
            add(LEVEL_LIMITATA, c.get("message") or "slot incompleti")
        elif c.get("status") == "FAIL":
            add(LEVEL_INSUFFICIENTE, c.get("message") or "slot incompleti")

    c_layers = _check(src, "coherence.layers_count")
    c_ready = _check(src, "coherence.status_ready")
    if c_layers and c_ready and c_layers.get("status") == "PASS" and c_ready.get("status") == "PASS":
        handled.update(("coherence.layers_count", "coherence.status_ready"))
        add(
            LEVEL_OTTIMA,
            "tutti i layer WMS dichiarati sono pronti: %s"
            % (c_layers.get("message") or "layer ready"),
            layers=None,
        )

    c = _check(src, "info.partial_series")
    if c:
        partial = (c.get("metrics") or {}).get("partial") or []
        series = None
        for cc in checks:
            mm = cc.get("metrics") or {}
            if cc.get("id") == "coherence.series_aggregate" and _num(mm.get("series")):
                series = int(mm["series"])
                break
        if series:
            ratio = len(partial) / series
            if ratio == 0:
                level = LEVEL_OTTIMA
            elif ratio <= COMPLETENESS_OK_PARTIAL_RATIO:
                level = LEVEL_BUONA
            elif ratio <= COMPLETENESS_MAX_PARTIAL_RATIO:
                level = LEVEL_LIMITATA
            else:
                level = LEVEL_INSUFFICIENTE
            add(
                level,
                "serie parziali dichiarate dalla fonte: %d/%d (%.2f%%)"
                % (len(partial), series, 100.0 * ratio),
                partial_series=len(partial),
                series=series,
                partial_ratio=_round(ratio),
            )
        else:
            add(LEVEL_BUONA, "serie parziali dichiarate dalla fonte: %d" % len(partial))

    for c in checks:
        cid = c.get("id") or ""
        if cid in handled:
            continue
        if c.get("category") != "completeness":
            continue
        if cid.startswith(("coverage.", "info.")):
            continue
        if c.get("status") == "WARN":
            add(LEVEL_LIMITATA, c.get("message") or cid)
        elif c.get("status") == "FAIL":
            add(LEVEL_INSUFFICIENTE, c.get("message") or cid)
        elif c.get("status") == "PASS":
            add(LEVEL_OTTIMA, c.get("message") or cid)

    if not candidates:
        return _comp(
            False,
            None,
            "completezza non misurata in questo snapshot (nessun controllo di celle nulle/slot nel QC)",
        )
    worst_order = max(LEVEL_ORDER[c[0]] for c in candidates)
    worst_level = [c for c in candidates if LEVEL_ORDER[c[0]] == worst_order][0][0]
    reasons = [c[1] for c in candidates if LEVEL_ORDER[c[0]] == worst_order]
    metrics: dict[str, Any] = {}
    for lvl, _, mm in candidates:
        if LEVEL_ORDER[lvl] == worst_order:
            metrics.update(mm)
    return _comp(True, worst_level, "; ".join(reasons), metrics=metrics)


def _eval_coverage(src: dict) -> dict:
    checks = src.get("checks") or []
    candidates: list[tuple[str, str, dict]] = []

    def add(level: str, reason: str, **metrics: Any) -> None:
        candidates.append((level, reason, metrics))

    for c in checks:
        cid = c.get("id") or ""
        m = c.get("metrics") or {}
        if cid.startswith("spatial.") or c.get("category") == "spatial":
            n = m.get("n")
            if not _num(n) and _num(m.get("features")):
                n = m["features"]
            if _num(n) and n > 0:
                bad = sum(
                    int(m.get(k) or 0)
                    for k in (
                        "invalid",
                        "missing_or_non_numeric",
                        "outside_bbox",
                        "duplicate_positions",
                    )
                )
                share = bad / n
                if c.get("status") == "FAIL":
                    level = LEVEL_INSUFFICIENTE
                elif c.get("status") == "WARN":
                    level = LEVEL_BUONA if share <= COVERAGE_MINOR_SHARE else LEVEL_LIMITATA
                else:
                    level = (
                        LEVEL_OTTIMA
                        if share == 0
                        else (LEVEL_BUONA if share <= COVERAGE_MINOR_SHARE else LEVEL_LIMITATA)
                    )
                add(
                    level,
                    "%s: %d elementi validi nel bbox, %d anomalie (%.3f%%)"
                    % (cid, int(n), bad, 100.0 * share),
                    spatial_n=int(n),
                    spatial_anomalies=bad,
                    spatial_anomaly_share=_round(share, 6),
                )
            elif c.get("status") == "WARN":
                add(LEVEL_LIMITATA, c.get("message") or cid)
            elif c.get("status") == "FAIL":
                add(LEVEL_INSUFFICIENTE, c.get("message") or cid)

    for c in checks:
        cid = c.get("id") or ""
        if not cid.startswith("coverage."):
            continue
        m = c.get("metrics") or {}
        if c.get("status") == "PASS":
            level = LEVEL_OTTIMA
        elif c.get("status") == "WARN":
            level = LEVEL_LIMITATA
        elif c.get("status") == "FAIL":
            level = LEVEL_INSUFFICIENTE
        else:
            continue
        extra: dict[str, Any] = {}
        if _num(m.get("actual")):
            extra["coverage_actual"] = m["actual"]
        if _num(m.get("minimum")):
            extra["coverage_minimum"] = m["minimum"]
        add(level, c.get("message") or cid, **extra)

    c = _check(src, "info.availability_counts")
    if c:
        m = c.get("metrics") or {}
        n_sites = m.get("n_sites") or 0
        if not _num(n_sites) or n_sites <= 0:
            n_sites = sum(int(m.get(k) or 0) for k in ("ok", "partial", "invalid", "stale", "unavailable"))
        if n_sites > 0:
            ok = int(m.get("ok") or 0)
            partial = int(m.get("partial") or 0)
            avail = int(m.get("unavailable") or 0)
            usable_ratio = (ok + partial) / n_sites
            ok_ratio = ok / n_sites
            if ok_ratio >= COVERAGE_RADAR_OK_RATIO:
                level = LEVEL_OTTIMA
            elif usable_ratio >= COVERAGE_RADAR_USABLE_BUONA and ok_ratio >= COVERAGE_RADAR_OK_BUONA:
                level = LEVEL_BUONA
            elif usable_ratio >= COVERAGE_RADAR_USABLE_MIN:
                level = LEVEL_LIMITATA
            else:
                level = LEVEL_INSUFFICIENTE
            add(
                level,
                "disponibilita' siti radar: %d/%d utilizzabili (%.1f%%), %d ok (%.1f%%), %d partial, %d unavailable"
                % (ok + partial, n_sites, 100.0 * usable_ratio, ok, 100.0 * ok_ratio, partial, avail),
                radar_sites_total=int(n_sites),
                radar_sites_ok=ok,
                radar_sites_partial=partial,
                radar_sites_unavailable=avail,
                radar_usable_ratio=_round(usable_ratio),
                radar_ok_ratio=_round(ok_ratio),
            )

    c = _check(src, "coherence.counts")
    if c:
        m = c.get("metrics") or {}
        total = m.get("total")
        fresh = m.get("fresh")
        if not _num(total) or not _num(fresh):
            match = re.search(r"totali=(\d+)\s+fresche=(\d+)", c.get("message") or "")
            if match:
                total = int(match.group(1))
                fresh = int(match.group(2))
        if _num(total) and total > 0 and _num(fresh):
            ratio = fresh / total
            if ratio >= COVERAGE_FRESH_OTTIMA:
                level = LEVEL_OTTIMA
            elif ratio >= COVERAGE_FRESH_BUONA:
                level = LEVEL_BUONA
            elif ratio >= COVERAGE_FRESH_MIN:
                level = LEVEL_LIMITATA
            else:
                level = LEVEL_INSUFFICIENTE
            add(
                level,
                "stazioni fresche: %d/%d (%.1f%%)" % (int(fresh), int(total), 100.0 * ratio),
                fresh_stations=int(fresh),
                total_stations=int(total),
                fresh_station_ratio=_round(ratio),
            )

    c = _check(src, "coherence.sources_count")
    if c and c.get("status") == "PASS":
        m = c.get("metrics") or {}
        srcs = m.get("sources") or []
        if len(srcs) >= EXPECTED_SATELLITE_SOURCES:
            level = LEVEL_OTTIMA
        elif len(srcs) >= 1:
            level = LEVEL_LIMITATA
        else:
            level = LEVEL_INSUFFICIENTE
        add(
            level,
            "manifest satellite: %d sorgenti presenti su %d attese (copertura spaziale delle immagini non valutata)"
            % (len(srcs), EXPECTED_SATELLITE_SOURCES),
            satellite_sources_present=len(srcs),
        )

    if not candidates:
        return _comp(
            False,
            None,
            "copertura non misurata in questo snapshot (nessun controllo spaziale/rete nel QC)",
        )
    worst_order = max(LEVEL_ORDER[c[0]] for c in candidates)
    worst_level = [c for c in candidates if LEVEL_ORDER[c[0]] == worst_order][0][0]
    reasons = [c[1] for c in candidates if LEVEL_ORDER[c[0]] == worst_order]
    metrics: dict[str, Any] = {}
    for lvl, _, mm in candidates:
        if LEVEL_ORDER[lvl] == worst_order:
            metrics.update(mm)
    return _comp(True, worst_level, "; ".join(reasons), metrics=metrics)


def _eval_resolution(src: dict) -> dict:
    declared = None
    source_check = None
    checks = src.get("checks") or []
    for c in checks:
        cid = c.get("id") or ""
        msg = c.get("message") or ""
        if cid == "coherence.grid_and_units":
            match = re.search(r"griglia\s+(\d+x\d+)", msg)
            if match:
                declared = "griglia %s" % match.group(1)
                source_check = cid
                break
        if cid == "coherence.grid":
            match = re.search(r"grid\s+(\d+x\d+\s+a\s+[\d.]+\s+gradi)", msg)
            if match:
                declared = "griglia %s" % match.group(1)
                source_check = cid
                break
    if declared:
        return _comp(
            False,
            None,
            "risoluzione dichiarata dal check %s (%s): esposta per trasparenza, non usata per il livello "
            "(nessuna soglia scientifica di confronto fra prodotti diversi)" % (source_check, declared),
            status="dichiarata_non_valutata",
            metrics={"declared": declared, "from_check": source_check},
        )
    return _comp(
        False,
        None,
        "risoluzione non dichiarata nei controlli QC di questo snapshot: non usata per il livello",
        status="non_dichiarata",
    )


def _eval_source_quality(src: dict) -> dict:
    checks = src.get("checks") or []
    phys = [c for c in checks if c.get("category") == "physical"]
    if not phys:
        return _comp(
            False,
            None,
            "qualita' della sorgente (range di plausibilita') non misurata in questo snapshot",
        )
    fails = [c for c in phys if c.get("status") == "FAIL"]
    if fails:
        return _comp(
            True,
            LEVEL_INSUFFICIENTE,
            "controlli fisici FAIL: %s" % ", ".join(str(c.get("id")) for c in fails[:8]),
            metrics={"physical_fail": len(fails), "fail_ids": [c.get("id") for c in fails]},
        )
    warns = [c for c in phys if c.get("status") == "WARN"]
    total_flagged = 0
    total_numeric = 0
    for c in phys:
        m = c.get("metrics") or {}
        if _num(m.get("extreme_flagged")):
            total_flagged += int(m["extreme_flagged"])
        if _num(m.get("n_numeric")):
            total_numeric += int(m["n_numeric"])
    if warns:
        shares: list[tuple[float | None, str]] = []
        for c in warns:
            m = c.get("metrics") or {}
            share: float | None = None
            if _num(m.get("extreme_flagged")) and _num(m.get("n_numeric")) and m.get("n_numeric", 0) > 0:
                share = float(m["extreme_flagged"]) / float(m["n_numeric"])
            elif _num(m.get("frames")) and m.get("frames", 0) > 0 and _num(m.get("has_signal_frames")):
                share = 1.0 - float(m["has_signal_frames"]) / float(m["frames"])
            shares.append((share, str(c.get("id"))))
        measurable = [s for s in shares if s[0] is not None]
        max_share = max((s[0] for s in measurable), default=None)
        if max_share is not None and max_share <= ANOMALY_MINOR_SHARE:
            level = LEVEL_BUONA
        else:
            level = LEVEL_LIMITATA
        if total_numeric:
            reason = "anomalie fisiche su %d controlli WARN (%s): %d/%d valori estremi (%.3f%%); quota massima %s" % (
                len(warns),
                ", ".join(str(c.get("id")) for c in warns[:6]),
                total_flagged,
                total_numeric,
                100.0 * (total_flagged / total_numeric),
                ("%.3f%%" % (100.0 * max_share)) if max_share is not None else "n/d (anomalia dichiarata)",
            )
        else:
            reason = "anomalie fisiche su %d controlli WARN (%s): quota massima anomalie %s" % (
                len(warns),
                ", ".join(str(c.get("id")) for c in warns[:6]),
                ("%.3f%%" % (100.0 * max_share)) if max_share is not None else "n/d (anomalia dichiarata)",
            )
        return _comp(
            True,
            level,
            reason,
            metrics={
                "physical_warn": len(warns),
                "warn_ids": [c.get("id") for c in warns],
                "extreme_flagged": total_flagged,
                "n_numeric": total_numeric,
                "max_warn_share": _round(max_share, 6) if max_share is not None else None,
            },
        )
    return _comp(
        True,
        LEVEL_OTTIMA,
        "controlli fisici PASS (%d campi, nessun estremo segnalato)" % len(phys),
        metrics={"physical_warn": 0, "extreme_flagged": total_flagged, "n_numeric": total_numeric},
    )


def _eval_temporal_coherence(src: dict) -> dict:
    checks = [
        c
        for c in (src.get("checks") or [])
        if c.get("category") in ("temporal", "coherence")
        and not c.get("freshness")
        and c.get("status") in ("PASS", "WARN", "FAIL")
    ]
    if not checks:
        return _comp(
            False,
            None,
            "coerenza temporale non misurata in questo snapshot (nessun controllo temporale/coerenza)",
        )
    fails = [c for c in checks if c.get("status") == "FAIL"]
    if fails:
        return _comp(
            True,
            LEVEL_INSUFFICIENTE,
            "%d controlli temporali/coerenza FAIL: %s"
            % (len(fails), ", ".join(str(c.get("id")) for c in fails[:8])),
            metrics={"fail_ids": [c.get("id") for c in fails]},
        )
    warns = [c for c in checks if c.get("status") == "WARN"]
    if warns:
        shares: list[tuple[float | None, str]] = []
        for c in warns:
            m = c.get("metrics") or {}
            share: float | None = None
            if _num(m.get("violations")) and _num(m.get("n_pairs")) and m.get("n_pairs", 0) > 0:
                share = float(m["violations"]) / float(m["n_pairs"])
            elif _num(m.get("older_than_max_age")) and _num(m.get("n")) and m.get("n", 0) > 0:
                share = float(m["older_than_max_age"]) / float(m["n"])
            shares.append((share, str(c.get("id"))))
        measurable = [s for s in shares if s[0] is not None]
        max_share = max((s[0] for s in measurable), default=None)
        if max_share is not None and max_share <= ANOMALY_MINOR_SHARE:
            level = LEVEL_BUONA
        else:
            level = LEVEL_LIMITATA
        reason = "%d controlli temporali/coerenza WARN (%s); quota massima anomalie %s" % (
            len(warns),
            ", ".join(str(c.get("id")) for c in warns[:8]),
            ("%.3f%%" % (100.0 * max_share)) if max_share is not None else "n/d (anomalia dichiarata)",
        )
        return _comp(
            True,
            level,
            reason,
            metrics={
                "temporal_warn": len(warns),
                "warn_ids": [c.get("id") for c in warns],
                "max_warn_share": _round(max_share, 6) if max_share is not None else None,
            },
        )
    return _comp(
        True,
        LEVEL_OTTIMA,
        "%d controlli temporali/coerenza PASS" % len(checks),
        metrics={"temporal_pass": len(checks)},
    )


def _eval_continuity(src: dict) -> dict:
    checks = src.get("checks") or []
    candidates: list[tuple[str, str, dict]] = []

    def add(level: str, reason: str, **metrics: Any) -> None:
        candidates.append((level, reason, metrics))

    gap_checks = [c for c in checks if _num((c.get("metrics") or {}).get("gaps"))]
    if gap_checks:
        total_gaps = sum(int(c["metrics"]["gaps"]) for c in gap_checks)
        total_n = sum(int(c["metrics"].get("n") or 0) for c in gap_checks)
        ids = [c.get("id") for c in gap_checks]
        if any(c.get("status") == "FAIL" for c in gap_checks):
            level = LEVEL_INSUFFICIENTE
        elif total_gaps > 0:
            level = LEVEL_LIMITATA
        else:
            level = LEVEL_OTTIMA
        add(
            level,
            "continuita' serie temporali: %d serie (%d istanti), %d buchi"
            % (len(gap_checks), total_n, total_gaps),
            continuity_series=len(gap_checks),
            continuity_points=total_n,
            continuity_gaps=total_gaps,
            continuity_check_ids=ids,
        )

    c_slots = _check(src, "coherence.slots_25")
    c_align = _check(src, "coherence.slot_allineato")
    if c_slots and c_align and c_slots.get("status") == "PASS" and c_align.get("status") == "PASS":
        add(
            LEVEL_OTTIMA,
            "continuita' slot satellite: 25 slot x 7 sorgenti allineati all'ultimo slot",
            continuity_slots=25,
        )

    c = _check(src, "coherence.jsonl")
    if c and c.get("status") == "PASS":
        m = c.get("metrics") or {}
        if _num(m.get("span_days")):
            add(
                LEVEL_OTTIMA,
                "continuita' registro: %s righe valide, arco %.2f giorni, %s righe rotte"
                % (m.get("records"), m["span_days"], m.get("bad_json_lines", 0)),
                register_records=m.get("records"),
                register_span_days=m.get("span_days"),
            )

    c = _check(src, "coherence.available_dates")
    c_val = _check(src, "temporal.valid_date")
    if c and c_val and c.get("status") == "PASS" and c_val.get("status") == "PASS":
        add(LEVEL_OTTIMA, "continuita' bollettino: valid_date presente in available_dates e oggi Europe/Rome")

    c = _check(src, "temporal.span_168h")
    if c and c.get("status") == "PASS":
        add(LEVEL_OTTIMA, "continuita' finestra: %s" % (c.get("message") or "168 ore"))

    c1 = _check(src, "coherence.hourly_length_72")
    c2 = _check(src, "coherence.daily_length_3")
    if c1 and c2 and c1.get("status") == "PASS" and c2.get("status") == "PASS":
        add(LEVEL_OTTIMA, "continuita' serie forecast: tutte le serie orarie 72h e giornaliere 3g della lunghezza attesa")

    if not candidates:
        return _comp(
            False,
            None,
            "continuita' non misurata in questo snapshot (nessuna serie/slot con buchi misurabili nel QC)",
        )
    worst_order = max(LEVEL_ORDER[c[0]] for c in candidates)
    worst_level = [c for c in candidates if LEVEL_ORDER[c[0]] == worst_order][0][0]
    reasons = [c[1] for c in candidates if LEVEL_ORDER[c[0]] == worst_order]
    metrics: dict[str, Any] = {}
    for lvl, _, mm in candidates:
        if LEVEL_ORDER[lvl] == worst_order:
            metrics.update(mm)
    return _comp(True, worst_level, "; ".join(reasons), metrics=metrics)


def _eval_processing(src: dict, profile: dict) -> dict:
    checks = src.get("checks") or []
    candidates: list[tuple[str, str, dict]] = []

    def add(level: str, reason: str, **metrics: Any) -> None:
        candidates.append((level, reason, metrics))

    unit = [c for c in checks if c.get("category") == "unit" and c.get("status") in ("PASS", "WARN", "FAIL")]
    if unit:
        fails = [c for c in unit if c.get("status") == "FAIL"]
        warns = [c for c in unit if c.get("status") == "WARN"]
        if fails:
            add(
                LEVEL_INSUFFICIENTE,
                "unita' incoerenti/FAIL: %s" % ", ".join(str(c.get("id")) for c in fails[:6]),
                unit_fail=len(fails),
            )
        elif warns:
            add(
                LEVEL_LIMITATA,
                "unita' non dichiarate o incoerenti: %s" % "; ".join(str(c.get("message") or c.get("id")) for c in warns[:4]),
                unit_warn=len(warns),
                unit_warn_ids=[c.get("id") for c in warns],
            )
        else:
            add(
                LEVEL_OTTIMA,
                "unita' dichiarate e coerenti (%d controlli PASS)" % len(unit),
                unit_pass=len(unit),
            )

    c = _check(src, "coherence.validation_gate")
    if c:
        m = c.get("metrics") or {}
        extra: dict[str, Any] = {}
        if _num(m.get("checks")):
            extra["validation_checks"] = m.get("checks")
        if c.get("status") == "PASS":
            add(
                LEVEL_OTTIMA,
                "gate di validazione produttore PASS (%s controlli)" % m.get("checks", "n/d"),
                **extra,
            )
        elif c.get("status") == "WARN":
            add(LEVEL_LIMITATA, c.get("message") or "gate di validazione WARN", **extra)
        elif c.get("status") == "FAIL":
            add(LEVEL_INSUFFICIENTE, c.get("message") or "gate di validazione FAIL", **extra)

    qc = _check(src, "info.qc_counters")
    if qc and qc.get("metrics"):
        add(
            LEVEL_OTTIMA,
            "filtri QC del produttore attivi (conteggi in info.qc_counters)",
            qc_counters=True,
        )

    c = _check(src, "info.temp_semantics_unconfirmed")
    if c and (c.get("metrics") or {}).get("semantics_confirmed") is False:
        add(LEVEL_LIMITATA, c.get("message") or "semantica non confermata")

    fb = src.get("fallback") or {}
    fallback_cap = profile.get("fallback_cap") or LEVEL_LIMITATA
    if fb.get("active"):
        markers = fb.get("markers") or []
        marker_text = "; ".join(str(x) for x in markers[:2])
        add(
            fallback_cap,
            "fallback/derivazione dichiarata attiva: %s" % (marker_text or "vedi fallback.markers"),
            fallback_active=True,
            fallback_markers=markers[:5],
        )
    else:
        add(LEVEL_OTTIMA, "nessun fallback attivo", fallback_active=False)

    if not candidates:
        return _comp(
            False,
            None,
            "qualita' dell'elaborazione non misurata in questo snapshot",
        )
    worst_order = max(LEVEL_ORDER[c[0]] for c in candidates)
    worst_level = [c for c in candidates if LEVEL_ORDER[c[0]] == worst_order][0][0]
    reasons = [c[1] for c in candidates if LEVEL_ORDER[c[0]] == worst_order]
    metrics: dict[str, Any] = {}
    for lvl, _, mm in candidates:
        if LEVEL_ORDER[lvl] == worst_order:
            metrics.update(mm)
    return _comp(True, worst_level, "; ".join(reasons), metrics=metrics)


# ---------------------------------------------------------------------------
# Valutazione sorgente e documento
# ---------------------------------------------------------------------------
COMPONENT_NAMES = (
    "freshness",
    "completeness",
    "coverage",
    "resolution",
    "source_quality",
    "integrity",
    "continuity",
    "temporal_coherence",
    "processing_quality",
)


def _flat_metrics(src: dict, components: dict) -> dict:
    cs = src.get("check_summary") or {}
    out: dict[str, Any] = {
        "age_min": src.get("age_min"),
        "max_age_min": src.get("max_age_min"),
        "expected_cadence_min": src.get("expected_cadence_min"),
        "checks_total": cs.get("total"),
        "checks_pass": cs.get("PASS"),
        "checks_warn": cs.get("WARN"),
        "checks_fail": cs.get("FAIL"),
        "checks_info": cs.get("INFO"),
        "checks_na": cs.get("N/A"),
        "fallback_active": bool((src.get("fallback") or {}).get("active")),
    }
    for name in COMPONENT_NAMES:
        comp = components.get(name) or {}
        m = comp.get("metrics") or {}
        if name == "freshness":
            if "freshness_ratio" in m:
                out["freshness_ratio"] = m["freshness_ratio"]
        elif name == "completeness":
            for key in ("null_pct", "all_null_series", "series", "partial_series", "partial_ratio"):
                if key in m:
                    out["completeness_" + key] = m[key]
        elif name == "coverage":
            for key in (
                "spatial_n",
                "spatial_anomaly_share",
                "coverage_actual",
                "radar_usable_ratio",
                "radar_ok_ratio",
                "fresh_station_ratio",
                "satellite_sources_present",
            ):
                if key in m:
                    out[key] = m[key]
        elif name == "source_quality":
            for key in ("max_warn_share", "extreme_flagged", "n_numeric"):
                if key in m:
                    out["source_quality_" + key] = m[key]
        elif name == "temporal_coherence":
            if "max_warn_share" in m:
                out["temporal_max_warn_share"] = m["max_warn_share"]
        elif name == "continuity":
            for key in ("continuity_series", "continuity_gaps", "register_span_days"):
                if key in m:
                    out[key] = m[key]
        elif name == "processing_quality":
            for key in ("validation_checks", "unit_warn", "unit_fail"):
                if key in m:
                    out[key] = m[key]
    return _clean(out)


def evaluate_source(src: dict) -> dict:
    """Valuta una singola sorgente dello status QC e ritorna il record di affidabilita'."""
    profile = _profile_for(src)
    components = {
        "freshness": _eval_freshness(src),
        "completeness": _eval_completeness(src),
        "coverage": _eval_coverage(src),
        "resolution": _eval_resolution(src),
        "source_quality": _eval_source_quality(src),
        "integrity": _eval_integrity(src),
        "continuity": _eval_continuity(src),
        "temporal_coherence": _eval_temporal_coherence(src),
        "processing_quality": _eval_processing(src, profile),
    }

    contribs: list[dict[str, Any]] = []
    for name in COMPONENT_NAMES:
        comp = components[name]
        if comp.get("applicable") and comp.get("level"):
            contribs.append({"kind": "component", "id": name, "level": comp["level"], "reason": comp["reason"]})

    caps: list[dict[str, Any]] = []
    for cap_level, cap_reason in profile.get("caps") or []:
        cap = {"kind": "cap", "id": "profile", "level": cap_level, "reason": cap_reason}
        caps.append(cap)
        contribs.append(cap)

    if components["freshness"].get("status") == "non_misurabile":
        cap = {
            "kind": "cap",
            "id": "freshness_non_misurabile",
            "level": LEVEL_LIMITATA,
            "reason": "freschezza operativa non misurabile dal file: il livello non puo' superare LIMITATA",
        }
        caps.append(cap)
        contribs.append(cap)

    status = src.get("status")
    if status in ("MISSING", "NOT_COLLECTED"):
        gate = {
            "kind": "gate",
            "id": "status",
            "level": LEVEL_NON_DISPONIBILE,
            "reason": "stato QC %s: sorgente non disponibile nello snapshot" % status,
        }
        contribs.append(gate)
    elif status == "INVALID":
        contribs.append(
            {
                "kind": "gate",
                "id": "status",
                "level": LEVEL_INSUFFICIENTE,
                "reason": "stato QC INVALID: controlli strutturali FAIL",
            }
        )
    elif status == "STALE":
        contribs.append(
            {
                "kind": "gate",
                "id": "status",
                "level": LEVEL_INSUFFICIENTE,
                "reason": "stato QC STALE: dato oltre il limite di freschezza",
            }
        )

    if contribs:
        worst_order = max(LEVEL_ORDER[c["level"]] for c in contribs)
        final_level = [c["level"] for c in contribs if LEVEL_ORDER[c["level"]] == worst_order][0]
    else:
        worst_order = 0
        final_level = LEVEL_OTTIMA

    reasons: list[str] = []
    for c in contribs:
        if LEVEL_ORDER[c["level"]] != worst_order:
            continue
        prefix = {"component": "", "cap": "tetto ", "gate": ""}.get(c["kind"], "")
        text = (prefix + c["reason"]).strip()
        if text not in reasons:
            reasons.append(text)
    if not reasons:
        reasons = ["tutti i componenti misurati sono OTTIMA"]

    level_row = next(row for row in LEVELS if row["code"] == final_level)
    files = [f.get("path") for f in (src.get("files") or []) if isinstance(f, dict)]
    return _clean(
        {
            "id": src.get("id"),
            "name": src.get("name"),
            "category": src.get("category"),
            "profile_family": profile.get("family"),
            "level": final_level,
            "level_order": LEVEL_ORDER[final_level],
            "level_color": level_row["color"],
            "level_pattern": level_row["pattern"],
            "status": status,
            "last_update": {
                "last_data_utc": src.get("last_data_utc"),
                "age_min": src.get("age_min"),
                "max_age_min": src.get("max_age_min"),
                "expected_cadence_min": src.get("expected_cadence_min"),
                "time_kind": src.get("time_kind"),
            },
            "source": {
                "producer_workflow": src.get("producer_workflow"),
                "files": files,
            },
            "reasons": reasons,
            "limitations": list(src.get("limitations") or []),
            "metrics": _flat_metrics(src, components),
            "components": components,
            "caps": caps,
            "fallback": src.get("fallback") or {},
            "check_summary": src.get("check_summary") or {},
            "noop_guard": bool(src.get("noop_guard")),
        }
    )


def build_reliability_document(status_doc: dict) -> dict:
    """Costruisce il documento completo di affidabilita' dallo status QC."""
    if not isinstance(status_doc, dict):
        raise ValueError("status QC non e' un oggetto JSON")
    if status_doc.get("schema") != STATUS_SCHEMA:
        raise ValueError(
            "schema status QC inatteso: %r (atteso %s)" % (status_doc.get("schema"), STATUS_SCHEMA)
        )
    sources_in = status_doc.get("sources")
    if not isinstance(sources_in, list) or not sources_in:
        raise ValueError("status QC senza sorgenti")
    evaluated = [evaluate_source(src) for src in sources_in]
    by_level = {code: 0 for code in LEVEL_CODES}
    sources_by_level: dict[str, list[str]] = {code: [] for code in LEVEL_CODES}
    for row in evaluated:
        by_level[row["level"]] = by_level.get(row["level"], 0) + 1
        sources_by_level.setdefault(row["level"], []).append(row["id"])
    evaluated_at = status_doc.get("evaluated_at") or status_doc.get("generated_at")
    snapshot = status_doc.get("snapshot") or {}
    return _clean(
        {
            "schema": SCHEMA,
            "engine": {
                "name": ENGINE_NAME,
                "version": ENGINE_VERSION,
                "mode": "derived_from_quality_status_v1",
            },
            "generated_at": evaluated_at,
            "evaluated_at": evaluated_at,
            "source_status": {
                "schema": status_doc.get("schema"),
                "evaluated_at": evaluated_at,
                "snapshot": snapshot,
            },
            "disclaimer": DISCLAIMER,
            "levels": [dict(row) for row in LEVELS],
            "palette": dict(PALETTE),
            "definitions": {
                "level_rule": (
                    "livello finale = componente piu' grave fra gate di stato, componenti misurate e tetti "
                    "dichiarati; nessun punteggio 0-100 e nessuna media pesata"
                ),
                "score": "nessun punteggio numerico sintetico: solo metriche misurate e soglie dichiarate",
                "thresholds_document": THRESHOLDS_DOC,
                "engine_document": ENGINE_DOC,
                "components": {
                    "freshness": "eta' misurata / limite massimo (e lag osservazioni) da controlli freshness del QC",
                    "completeness": "celle nulle, serie interamente nulle, slot e serie parziali dichiarate",
                    "coverage": "punti/stazioni/siti validi nel bbox, quota siti radar utilizzabili, stazioni fresche, sorgenti satellite",
                    "resolution": "risoluzione dichiarata dal QC quando presente: informativa, non usata per il livello",
                    "source_quality": "range di plausibilita' ed estremi (WARN) con quota massima di anomalie",
                    "integrity": "assenza di FAIL strutturali / file mancante / JSON e schema validi",
                    "continuity": "buchi nelle serie temporali, slot consecutivi, arco del registro",
                    "temporal_coherence": "coerenza fra timestamp, run, slot e relazioni temporali",
                    "processing_quality": "unita', gate di validazione produttore, filtri QC, fallback, tetti di elaborazione",
                },
                "not_probability": True,
                "not_hazard": True,
                "palette_semantics": PALETTE["semantics"],
            },
            "summary": {
                "sources_total": len(evaluated),
                "by_level": by_level,
                "sources_by_level": sources_by_level,
            },
            "sources": evaluated,
        }
    )


def build_status_section(rel_doc: dict) -> dict:
    """Sezione compatta di affidabilita' da incorporare in DATA_SOURCE_STATUS.json."""
    by_source = {}
    for row in rel_doc.get("sources") or []:
        by_source[row["id"]] = {
            "level": row["level"],
            "level_order": row["level_order"],
            "level_color": row["level_color"],
            "reasons": list(row.get("reasons") or []),
            "metrics": dict(row.get("metrics") or {}),
        }
    return _clean(
        {
            "schema": STATUS_SECTION_SCHEMA,
            "engine": {
                "name": ENGINE_NAME,
                "version": ENGINE_VERSION,
                "details": "docs/DATA_RELIABILITY_STATUS.json",
            },
            "generated_at": rel_doc.get("generated_at"),
            "disclaimer": rel_doc.get("disclaimer"),
            "levels": [
                {
                    "code": row["code"],
                    "order": row["order"],
                    "color": row["color"],
                    "pattern": row["pattern"],
                }
                for row in rel_doc.get("levels") or []
            ],
            "palette": dict(rel_doc.get("palette") or {}),
            "summary": dict(rel_doc.get("summary") or {}),
            "by_source": by_source,
        }
    )


def _write_json(path: str, doc: dict) -> None:
    abs_path = os.path.abspath(path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    tmp = abs_path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(doc, handle, ensure_ascii=False, indent=1, allow_nan=False)
        handle.write("\n")
    os.replace(tmp, abs_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="MeteoRisk Data Reliability Engine - affidabilita' per sorgente dallo status QC",
    )
    parser.add_argument(
        "--status",
        default="docs/DATA_SOURCE_STATUS.json",
        help="documento di stato QC in ingresso (default: docs/DATA_SOURCE_STATUS.json)",
    )
    parser.add_argument(
        "--out",
        default="docs/DATA_RELIABILITY_STATUS.json",
        help="file JSON di output (default: docs/DATA_RELIABILITY_STATUS.json)",
    )
    parser.add_argument("--quiet", action="store_true", help="non stampare il riepilogo")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        with open(args.status, "r", encoding="utf-8") as handle:
            status_doc = json.load(handle)
        rel_doc = build_reliability_document(status_doc)
        _write_json(args.out, rel_doc)
    except Exception as exc:
        print("[reliability] errore: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    if not args.quiet:
        s = rel_doc["summary"]
        print(
            "DATA RELIABILITY  %s  sorgenti=%d  OTTIMA=%d BUONA=%d LIMITATA=%d INSUFFICIENTE=%d NON_DISPONIBILE=%d"
            % (
                rel_doc.get("evaluated_at"),
                s["sources_total"],
                s["by_level"].get(LEVEL_OTTIMA, 0),
                s["by_level"].get(LEVEL_BUONA, 0),
                s["by_level"].get(LEVEL_LIMITATA, 0),
                s["by_level"].get(LEVEL_INSUFFICIENTE, 0),
                s["by_level"].get(LEVEL_NON_DISPONIBILE, 0),
            )
        )
        for row in rel_doc["sources"]:
            print("  %-28s %-15s %s" % (row["id"], row["level"], "; ".join(row["reasons"])[:150]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
