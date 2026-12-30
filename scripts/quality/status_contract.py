# -*- coding: utf-8 -*-
"""Contratto comune `data_status` e `fallback` per i payload dei prodotti (G3/G4).

G3 (docs/INTEGRAZIONE_INTERVENTI.md sez. 6): ogni payload dei prodotti porta un
blocco ADDITIVO `data_status`:

    {"schema": "meteorisk.data_status/1",
     "source_id": "radar_engine_dpc",
     "source_status": "OK|DEGRADED|STALE|...",   # stato locale del produttore
     "reliability_level": "OTTIMA|BUONA|LIMITATA|INSUFFICIENTE|NON DISPONIBILE" | null,
     "reliability_reasons": [...],
     "evaluated_at": "...",                       # istante della fotografia QC
     "fallback_active": false,
     "fallback_reason": null,
     "source_slot": "..."}

Il livello di affidabilita' viene dal documento `docs/DATA_RELIABILITY_STATUS.json`
(5 livelli, palette dedicata blu->viola->grigio, mai verde). Se il documento non
e' presente il campo `reliability_level` resta `null` con
`reliability_available: false`: nessun livello viene inventato dal produttore.
Il blocco e' solo descrittivo: non modifica gli algoritmi ne' i dati pubblicati.

G4: `fallback` uniforme {"active": bool, "reason": str|null, "since": str|null}
(se non attivo: {"active": false, "reason": null, "since": null}).

Modulo puro (sola libreria standard), deterministico, senza rete.
"""
from __future__ import annotations

import json
import os

STATUS_SCHEMA = "meteorisk.data_status/1"
FALLBACK_SCHEMA = "meteorisk.fallback/1"

# Mapping prodotto UI -> sorgenti di affidabilita' (stesso elenco nel client,
# variabile JS PRODUCT_STATUS_SOURCES in mri-light-*.html).
PRODUCT_SOURCE_MAP = {
    "forecast-maps": ["forecast_openmeteo", "derived_forecast_products"],
    "forecast": ["forecast_openmeteo"],
    "rischi": ["forecast_openmeteo"],
    "radar-player": ["radar_engine_dpc"],
    "live": ["radar_engine_dpc", "satellite_engine"],
    "nowcast": ["radar_nowcast"],
    "teleconn": ["climate_teleconnections"],
    "indici": ["forecast_openmeteo"],
    "sources": [],
    "mare_mareggiate": ["marine_forecast"],
    "mare_coste": ["marine_map_meteohub"],
    "mare_onde": ["marine_map_meteohub"],
}

DEFAULT_RELIABILITY_PATH = os.path.join("docs", "DATA_RELIABILITY_STATUS.json")


def _resolve_reliability_path():
    """Percorso di default: cwd se contiene il documento, altrimenti radice repo.

    I workflow girano dalla radice (docs/ presente); i test e i chiamanti da
    un'altra cwd risolvono il docs/ del repository che contiene questo modulo.
    Resta un percorso di default: un path esplicito non viene mai riscritto.
    """
    if os.path.isfile(DEFAULT_RELIABILITY_PATH):
        return DEFAULT_RELIABILITY_PATH
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.join(os.path.dirname(os.path.dirname(here)), "docs", "DATA_RELIABILITY_STATUS.json")
    return cand if os.path.isfile(cand) else DEFAULT_RELIABILITY_PATH


def load_reliability(path=None):
    """Legge il documento di affidabilita' (None se assente/non valido).

    Nessun errore: un documento mancante o corrotto lascia il contratto senza
    livello (campo null) invece di inventare un livello.
    """
    if path is None:
        path = _resolve_reliability_path()
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("schema") != "meteorisk.data_reliability_status/1":
        return None
    if not isinstance(doc.get("sources"), list):
        return None
    return doc


def source_reliability(reliability_doc, source_id):
    """(level, reasons, evaluated_at, available) per `source_id`."""
    if not isinstance(reliability_doc, dict):
        return None, [], None, False
    for src in reliability_doc.get("sources") or []:
        if isinstance(src, dict) and src.get("id") == source_id:
            level = src.get("level")
            reasons = src.get("reasons")
            reasons = [str(r) for r in reasons] if isinstance(reasons, list) else []
            ev = reliability_doc.get("evaluated_at") or reliability_doc.get("generated_at")
            return (level if isinstance(level, str) else None), reasons, ev, isinstance(level, str)
    return None, [], reliability_doc.get("evaluated_at") or reliability_doc.get("generated_at"), False


def _strip_none(obj):
    """Rimuove ricorsivamente i valori None (per payload con invariante 'nessun null')."""
    if isinstance(obj, dict):
        return {k: _strip_none(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_strip_none(x) for x in obj]
    return obj


def build_fallback(active=False, reason=None, since=None, omit_nulls=False):
    """Blocco fallback uniforme (G4). Con omit_nulls i campi None sono omessi."""
    active = bool(active)
    out = {
        "schema": FALLBACK_SCHEMA,
        "active": active,
        "reason": (str(reason) if active and reason else None),
        "since": (str(since) if active and since else None),
    }
    return _strip_none(out) if omit_nulls else out


def build_data_status(source_id, *, source_status="OK", evaluated_at=None,
                      fallback_active=False, fallback_reason=None,
                      source_slot=None, reliability_doc=None,
                      extra_reasons=None, omit_nulls=False):
    """Blocco `data_status` additivo per un payload di prodotto (G3).

    Con omit_nulls=True i campi con valore None sono omessi (stesso significato):
    serve ai payload che hanno l'invariante storica 'nessun null nel JSON'
    (teleconnections.json, test_no_invented_null_values).
    """
    level, reasons, rel_eval, available = source_reliability(
        reliability_doc, source_id)
    if extra_reasons:
        for r in extra_reasons:
            if r and str(r) not in reasons:
                reasons.append(str(r))
    out = {
        "schema": STATUS_SCHEMA,
        "source_id": source_id,
        "source_status": str(source_status or "OK"),
        "reliability_available": bool(available),
        "reliability_level": level,
        "reliability_reasons": reasons,
        "evaluated_at": rel_eval or evaluated_at,
        "fallback_active": bool(fallback_active),
        "fallback_reason": (str(fallback_reason) if fallback_active and fallback_reason else None),
        "source_slot": source_slot,
    }
    return _strip_none(out) if omit_nulls else out


def fallback_from_warnings(warnings, markers=None):
    """Deriva (active, reason) dai warnings del produttore (radar engine).

    Solo marker testuali gia' pubblicati dal motore; nessuna euristica nuova.
    """
    markers = markers or (
        "volume publish skipped",
        "fallback",
        "conservato",
    )
    if not isinstance(warnings, (list, tuple)):
        return False, None
    for w in warnings:
        s = str(w)
        low = s.lower()
        for m in markers:
            if m in low:
                return True, s[:240]
    return False, None
