# -*- coding: utf-8 -*-
"""Controlli di coerenza e completezza (sezione 4.4 del disciplinare).

Confronti fra campi, schemi, lunghezze degli array, nulli/non finiti, presenza
di motivi per i nulli. Nessuna euristica nascosta: ogni esito porta i conteggi.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

from .checks import (
    CHECK_INFO,
    CHECK_PASS,
    CHECK_WARN,
    CheckResult,
    check,
    failed,
    info,
    not_applicable,
    passed,
    warned,
)


def check_schema(
    check_id: str,
    doc: Any,
    expected: Any,
    *,
    field: str = "schema",
    label: str = "schema",
    allowed: Iterable[Any] | None = None,
) -> CheckResult:
    """Verifica un campo schema/versione (esatto oppure in un insieme ammesso)."""
    if not isinstance(doc, dict):
        return failed(check_id, "schema", "%s: documento non oggetto" % label)
    got = doc.get(field)
    allowed_set = list(allowed) if allowed is not None else [expected]
    ok = got in allowed_set
    metrics = {"field": field, "got": got, "expected": allowed_set[0] if len(allowed_set) == 1 else allowed_set}
    if ok:
        return passed(check_id, "schema", "%s: %r" % (label, got), **metrics)
    return failed(check_id, "schema", "%s: %r non ammesso (atteso %r)" % (label, got, metrics["expected"]), **metrics)


def check_equal(
    check_id: str,
    values: dict[str, Any],
    *,
    label: str = "valori",
    category: str = "coherence",
) -> CheckResult:
    """Tutti i valori del dizionario devono essere uguali (es. generated_at)."""
    if not values:
        return not_applicable(check_id, category, "%s: nessun valore" % label)
    first_key = next(iter(values))
    first = values[first_key]
    mismatches = {k: v for k, v in values.items() if v != first}
    if mismatches:
        return failed(
            check_id,
            category,
            "%s: %d valori diversi da %s=%r" % (label, len(mismatches), first_key, first),
            reference={first_key: first},
            mismatches=mismatches,
        )
    return passed(
        check_id,
        category,
        "%s: tutti uguali su %d chiavi (%s=%r)" % (label, len(values), first_key, first),
        n=len(values),
        value=first,
    )


def check_array_lengths(
    check_id: str,
    arrays: dict[str, Sequence[Any]],
    expected: int,
    *,
    label: str = "array",
) -> CheckResult:
    """Tutti gli array devono avere la lunghezza attesa."""
    if not arrays:
        return not_applicable(check_id, "coherence", "%s: nessun array" % label)
    offenders: dict[str, int] = {}
    for key, value in arrays.items():
        try:
            length = len(value)
        except TypeError:
            offenders[key] = -1
            continue
        if length != expected:
            offenders[key] = length
    metrics = {"expected": expected, "arrays": len(arrays), "offenders": len(offenders)}
    if offenders:
        metrics["offender_samples"] = dict(list(offenders.items())[:8])
        return failed(
            check_id,
            "coherence",
            "%s: %d/%d array con lunghezza diversa da %d"
            % (label, len(offenders), len(arrays), expected),
            **metrics,
        )
    return passed(
        check_id,
        "coherence",
        "%s: %d array di lunghezza %d" % (label, len(arrays), expected),
        **metrics,
    )


def check_completeness(
    check_id: str,
    series: Iterable[tuple[str, Sequence[Any]]],
    *,
    label: str = "serie",
    warn_all_null: bool = True,
    warn_partial_null: bool = False,
    sample_limit: int = 10,
) -> CheckResult:
    """Conteggia nulli, non finiti e serie INTERAMENTE nulle.

    Una serie tutta nulla (es. 72 ore x 306 punti di un campo richiesto) e'
    un buco di completezza, non un valore mancante isolato: WARN con l'elenco
    dei campi coinvolti (limitato a `sample_limit`). `warn_partial_null=True`
    trasforma anche i nulli parziali in WARN (default: solo INFO).
    """
    rows = [(name, list(values)) for name, values in series]
    if not rows:
        return not_applicable(check_id, "completeness", "%s: nessuna serie" % label)
    cells = 0
    nulls = 0
    nonfinite = 0
    all_null: list[str] = []
    partial_null: dict[str, int] = {}
    cells_in_all_null = 0
    for name, values in rows:
        cells += len(values)
        n_null = 0
        for value in values:
            if value is None:
                n_null += 1
            elif isinstance(value, float) and not math.isfinite(value):
                nonfinite += 1
                nulls += 1
                n_null += 1
        nulls += n_null
        if values and n_null == len(values):
            all_null.append(name)
            cells_in_all_null += len(values)
        elif n_null:
            partial_null[name] = partial_null.get(name, 0) + n_null
    metrics = {
        "label": label,
        "series": len(rows),
        "cells": cells,
        "nulls": nulls,
        "nonfinite": nonfinite,
        "null_pct": round(100.0 * nulls / cells, 2) if cells else 0.0,
        "all_null_series": len(all_null),
        "all_null_fields": len(all_null),
        "cells_in_all_null_series": cells_in_all_null,
        "partial_null_series": len(partial_null),
    }
    if all_null:
        metrics["all_null_samples"] = all_null[:sample_limit]
    if partial_null:
        top = sorted(partial_null.items(), key=lambda kv: (-kv[1], kv[0]))[:sample_limit]
        metrics["partial_null_top"] = [{"name": k, "nulls": v} for k, v in top]
    if nonfinite:
        return failed(
            check_id,
            "completeness",
            "%s: %d celle non finite" % (label, nonfinite),
            **metrics,
        )
    if all_null and warn_all_null:
        return warned(
            check_id,
            "completeness",
            "%s: %d/%d serie interamente nulle (%d celle)"
            % (label, len(all_null), len(rows), cells_in_all_null),
            **metrics,
        )
    if partial_null and warn_partial_null:
        return warned(
            check_id,
            "completeness",
            "%s: %d serie con nulli parziali (%d celle null su %d)"
            % (label, len(partial_null), nulls, cells),
            **metrics,
        )
    if nulls:
        return info(
            check_id,
            "completeness",
            "%s: %d celle nulle su %d (%.2f%%), %d serie tutte nulle"
            % (label, nulls, cells, metrics["null_pct"], len(all_null)),
            **metrics,
        )
    return passed(
        check_id,
        "completeness",
        "%s: %d celle, nessun nullo" % (label, cells),
        **metrics,
    )


def check_nulls_have_reason(
    check_id: str,
    items: Iterable[dict],
    *,
    value_key: str = "value",
    reason_key: str = "null_reason",
    label: str = "elementi",
    sample_limit: int = 5,
) -> CheckResult:
    """Ogni valore nullo deve dichiarare un motivo (nessun buco silenzioso)."""
    rows = list(items)
    n_null = 0
    missing_reason = 0
    samples: list[Any] = []
    for index, item in enumerate(rows):
        if not isinstance(item, dict):
            continue
        if item.get(value_key) is None:
            n_null += 1
            if not item.get(reason_key):
                missing_reason += 1
                if len(samples) < sample_limit:
                    samples.append(
                        {
                            "index": index,
                            "id": item.get("id") or item.get("name") or item.get("key"),
                        }
                    )
    metrics = {"label": label, "n": len(rows), "nulls": n_null, "missing_reason": missing_reason}
    if samples:
        metrics["samples"] = samples
    if missing_reason:
        return failed(
            check_id,
            "coherence",
            "%s: %d valori nulli senza %s" % (label, missing_reason, reason_key),
            **metrics,
        )
    return passed(
        check_id,
        "coherence",
        "%s: %d valori nulli, tutti con %s" % (label, n_null, reason_key),
        **metrics,
    )


def check_reference_integrity(
    check_id: str,
    doc: Any,
    *,
    required_keys: Sequence[str],
    label: str = "artefatto",
) -> CheckResult:
    """Un artefatto di riferimento (non realtime) e' integro se ha i campi cardine."""
    if not isinstance(doc, dict):
        return failed(check_id, "coherence", "%s: documento non oggetto" % label)
    missing = [k for k in required_keys if k not in doc]
    if missing:
        return failed(
            check_id,
            "coherence",
            "%s: campi mancanti %s" % (label, missing),
            missing=missing,
        )
    return passed(
        check_id,
        "coherence",
        "%s: campi cardine presenti (%d)" % (label, len(required_keys)),
        keys=list(required_keys),
    )
