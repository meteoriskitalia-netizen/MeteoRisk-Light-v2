# -*- coding: utf-8 -*-
"""Nucleo del motore centralizzato di controllo qualita' MeteoRisk.

Il motore e' SOLO LETTURA sugli artefatti pubblicati: non modifica, non
corregge e non cancella dati. Un valore estremo plausibile viene SEGNALATO
(WARN), non rimosso; un valore impossibile o una struttura corrotta viene
marcato FAIL e reso visibile nello stato della sorgente.

Questo modulo contiene il modello dei risultati e l'aggregazione dello stato
di una sorgente. I controlli concreti vivono in:
  temporal.py    timestamp, eta', fuso, monotonia, duplicati, buchi
  physical.py    range plausibili per variabile/unita', estremi, unita'
  spatial.py     coordinate, bbox, duplicati, copertura
  coherence.py   schema, lunghezze, nulli, relazioni fra campi
  catalog.py     elenco delle sorgenti e dei loro controlli
  audit.py       CLI che produce docs/DATA_SOURCE_STATUS.json
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

ENGINE_NAME = "MeteoRisk Data Quality Engine"
ENGINE_VERSION = "1.0.0"
STATUS_SCHEMA = "meteorisk.data_quality_status/1"

CHECK_PASS = "PASS"
CHECK_WARN = "WARN"
CHECK_FAIL = "FAIL"
CHECK_INFO = "INFO"
CHECK_NA = "N/A"
CHECK_STATUSES = (CHECK_PASS, CHECK_INFO, CHECK_WARN, CHECK_FAIL, CHECK_NA)

SOURCE_OK = "OK"
SOURCE_DEGRADED = "DEGRADED"
SOURCE_STALE = "STALE"
SOURCE_INVALID = "INVALID"
SOURCE_MISSING = "MISSING"
SOURCE_REFERENCE = "REFERENCE"
SOURCE_NOT_COLLECTED = "NOT_COLLECTED"
SOURCE_STATUSES = (
    SOURCE_OK,
    SOURCE_DEGRADED,
    SOURCE_STALE,
    SOURCE_INVALID,
    SOURCE_MISSING,
    SOURCE_REFERENCE,
    SOURCE_NOT_COLLECTED,
)

CATEGORIES = (
    "schema",
    "temporal",
    "physical",
    "spatial",
    "unit",
    "coherence",
    "completeness",
    "fallback",
)


def _clean(value: Any) -> Any:
    """Rende un valore serializzabile in JSON senza NaN/Infinity."""
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return str(value)
        return value
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    return str(value)


@dataclass
class CheckResult:
    """Esito di un singolo controllo.

    freshness=True identifica i controlli di eta'/freschezza: un loro FAIL
    produce lo stato STALE (non INVALID) se non ci sono altri FAIL.
    """

    id: str
    category: str
    status: str
    message: str
    metrics: dict = field(default_factory=dict)
    freshness: bool = False

    def __post_init__(self) -> None:
        if self.status not in CHECK_STATUSES:
            raise ValueError("stato check non ammesso: %r" % (self.status,))
        if self.category not in CATEGORIES:
            raise ValueError("categoria check non ammessa: %r" % (self.category,))

    def as_dict(self) -> dict:
        out = {
            "id": self.id,
            "category": self.category,
            "status": self.status,
            "message": self.message,
        }
        if self.metrics:
            out["metrics"] = _clean(self.metrics)
        if self.freshness:
            out["freshness"] = True
        return out


def check(
    check_id: str,
    category: str,
    status: str,
    message: str,
    freshness: bool = False,
    **metrics: Any,
) -> CheckResult:
    return CheckResult(check_id, category, status, message, dict(metrics), freshness)


def passed(check_id: str, category: str, message: str, **metrics: Any) -> CheckResult:
    return check(check_id, category, CHECK_PASS, message, **metrics)


def warned(check_id: str, category: str, message: str, **metrics: Any) -> CheckResult:
    return check(check_id, category, CHECK_WARN, message, **metrics)


def failed(check_id: str, category: str, message: str, **metrics: Any) -> CheckResult:
    return check(check_id, category, CHECK_FAIL, message, **metrics)


def info(check_id: str, category: str, message: str, **metrics: Any) -> CheckResult:
    return check(check_id, category, CHECK_INFO, message, **metrics)


def not_applicable(check_id: str, category: str, message: str, **metrics: Any) -> CheckResult:
    return check(check_id, category, CHECK_NA, message, **metrics)


def from_bool(
    check_id: str,
    category: str,
    condition: bool,
    ok_message: str,
    fail_message: str,
    *,
    severity: str = CHECK_FAIL,
    freshness: bool = False,
    **metrics: Any,
) -> CheckResult:
    """Controllo booleano: PASS se vero, altrimenti WARN o FAIL."""
    if condition:
        return CheckResult(check_id, category, CHECK_PASS, ok_message, dict(metrics), freshness)
    status = CHECK_WARN if severity == CHECK_WARN else CHECK_FAIL
    return CheckResult(check_id, category, status, fail_message, dict(metrics), freshness)


def aggregate_status(checks: Iterable[CheckResult], realtime: bool = True) -> str:
    """Deriva lo stato della sorgente dagli esiti dei controlli.

    Regole (documentate in docs/DATA_QUALITY_ENGINE.md):
      * qualsiasi FAIL non di freschezza -> INVALID
      * solo FAIL di freschezza -> STALE (sorgente realtime)
      * qualsiasi WARN (senza FAIL) -> DEGRADED (sorgente realtime)
      * nessun WARN/FAIL -> OK (realtime) oppure REFERENCE (non realtime)
    I controlli INFO e N/A non cambiano lo stato.
    """
    checks = list(checks)
    fails = [c for c in checks if c.status == CHECK_FAIL]
    structural = [c for c in fails if not c.freshness]
    if structural:
        return SOURCE_INVALID
    fresh = [c for c in fails if c.freshness]
    if realtime and fresh:
        return SOURCE_STALE
    if not realtime:
        return SOURCE_REFERENCE
    if any(c.status == CHECK_WARN for c in checks):
        return SOURCE_DEGRADED
    return SOURCE_OK


def summarize_checks(checks: Iterable[dict]) -> dict:
    rows = list(checks)
    counts = {name: 0 for name in CHECK_STATUSES}
    for c in rows:
        status = c.get("status")
        if status in counts:
            counts[status] += 1
    return {"total": len(rows), **counts}
