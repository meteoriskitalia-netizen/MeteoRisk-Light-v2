# -*- coding: utf-8 -*-
"""Controlli fisici e di unita' (sezioni 4.2 e 4.4 del disciplinare).

Le soglie sono SPECIFICHE per variabile e sorgente: vivono nel catalogo
(`catalog.py`) accanto al campo che controllano, non qui. Questo modulo offre
solo i motori riusabili.

Politica sugli estremi: un valore fuori dal range di plausibilita' e' un FAIL
(impossibile o corrotto); un valore plausibile ma oltre la soglia di
"estremo da verificare" e' un WARN e NON viene rimosso. Il motore non scrive
sui dati.
"""
from __future__ import annotations

import math
from typing import Any, Iterable

from .checks import (
    CHECK_FAIL,
    CHECK_PASS,
    CHECK_WARN,
    CheckResult,
    check,
    failed,
    not_applicable,
    passed,
    warned,
)


def normalize_unit(unit: Any) -> str | None:
    """Normalizza le grafie d'unita' ricorrenti nei dataset MeteoRisk."""
    if unit is None:
        return None
    text = str(unit).strip().lower().replace(" ", "")
    text = text.replace("\u00b0", "deg").replace("Â", "").replace("â", "")
    aliases = {
        "c": "degc",
        "degc": "degc",
        "celsius": "degc",
        "degcelsius": "degc",
        "k": "k",
        "f": "degf",
        "degf": "degf",
        "%": "%",
        "percent": "%",
        "pct": "%",
        "frazione(0-1)": "1",
        "fraction": "1",
        "1": "1",
        "m/s": "m/s",
        "m.s-1": "m/s",
        "ms-1": "m/s",
        "km/h": "km/h",
        "kmh": "km/h",
        "kph": "km/h",
        "mm": "mm",
        "mm/h": "mm/h",
        "mm/hr": "mm/h",
        "mmh-1": "mm/h",
        "hpa": "hpa",
        "m": "m",
        "km": "km",
        "s": "s",
        "min": "min",
        "h": "h",
        "deg": "deg",
        "degrees": "deg",
        "degree": "deg",
        "dbz": "dbz",
        "kg/m2": "kg/m2",
        "kg/m\u00b2": "kg/m2",
        "kg/m^2": "kg/m2",
        "mm/h": "mm/h",
        "standardizedindex": "standardized_index",
        "eventi": "eventi",
        "wmo": "wmo",
    }
    return aliases.get(text, text)


def check_units(
    check_id: str,
    declared: Any,
    expected: dict[str, Any],
    *,
    label: str = "units",
) -> CheckResult:
    """Confronta le unita' dichiarate nel file con quelle attese dal catalogo.

    Un'unita' mancante o diversa e' FAIL di categoria `unit`: senza unita'
    dichiarate il dato non e' interpretabile in modo univoco (es. km/h vs m/s).
    """
    if not expected:
        return not_applicable(check_id, "unit", "%s: nessuna unita' attesa" % label)
    if not isinstance(declared, dict):
        return failed(
            check_id,
            "unit",
            "%s assente o non oggetto nel file" % label,
            expected=len(expected),
        )
    mismatches: list[dict] = []
    missing: list[str] = []
    for key, exp in expected.items():
        if key not in declared:
            missing.append(key)
            continue
        got = declared.get(key)
        if normalize_unit(got) != normalize_unit(exp):
            mismatches.append({"key": key, "expected": exp, "declared": got})
    metrics = {
        "declared_keys": len(declared),
        "expected_keys": len(expected),
        "missing": len(missing),
        "mismatches": len(mismatches),
    }
    if missing:
        metrics["missing_samples"] = missing[:6]
    if mismatches:
        metrics["mismatch_samples"] = mismatches[:6]
    if missing or mismatches:
        return failed(
            check_id,
            "unit",
            "%s: %d mancanti, %d incoerenti" % (label, len(missing), len(mismatches)),
            **metrics,
        )
    return passed(
        check_id,
        "unit",
        "%s: %d/%d unita' coerenti" % (label, len(expected), len(expected)),
        **metrics,
    )


def check_values(
    check_id: str,
    values: Iterable[Any],
    *,
    unit: str,
    lo: float,
    hi: float,
    extreme_lo: float | None = None,
    extreme_hi: float | None = None,
    label: str | None = None,
    sample_limit: int = 4,
    skip_none: bool = True,
) -> CheckResult:
    """Range di plausibilita' + flag estremi (senza scartare nulla).

    - None: saltato se skip_none=True (i nulli sono misurati altrove);
    - NaN/Inf o non numerico: conteggiato come non finito -> FAIL;
    - fuori [lo, hi]: FAIL con conteggio e primi esempi;
    - dentro [lo, hi] ma fuori [extreme_lo, extreme_hi]: WARN "estremo da
      verificare", il valore resta nei dati.
    """
    name = label or check_id
    vals = list(values)
    n = 0
    seen = 0
    nonfinite = 0
    nonnumeric = 0
    out: list[dict] = []
    extreme: list[dict] = []
    vmin = None
    vmax = None
    for index, raw in enumerate(vals):
        seen += 1
        if raw is None:
            if skip_none:
                continue
            nonnumeric += 1
            continue
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            nonnumeric += 1
            continue
        value = float(raw)
        if not math.isfinite(value):
            nonfinite += 1
            continue
        n += 1
        if vmin is None or value < vmin:
            vmin = value
        if vmax is None or value > vmax:
            vmax = value
        if value < lo or value > hi:
            if len(out) < sample_limit:
                out.append({"index": index, "value": value})
        elif (extreme_lo is not None and value < extreme_lo) or (
            extreme_hi is not None and value > extreme_hi
        ):
            if len(extreme) < sample_limit:
                extreme.append({"index": index, "value": value})
    out_count = 0
    extreme_count = 0
    # Secondo passaggio solo se necessario: i campioni sopra sono limitati,
    # quindi si ricontano i casi per il totale esatto.
    if n:
        for raw in vals:
            if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float)):
                continue
            value = float(raw)
            if not math.isfinite(value):
                continue
            if value < lo or value > hi:
                out_count += 1
            elif (extreme_lo is not None and value < extreme_lo) or (
                extreme_hi is not None and value > extreme_hi
            ):
                extreme_count += 1
    metrics = {
        "field": name,
        "unit": unit,
        "plausible_range": [lo, hi],
        "n_numeric": n,
        "nonnumeric": nonnumeric,
        "nonfinite": nonfinite,
    }
    if vmin is not None:
        metrics["min"] = vmin
        metrics["max"] = vmax
    if extreme_lo is not None or extreme_hi is not None:
        metrics["extreme_range"] = [extreme_lo, extreme_hi]
        metrics["extreme_flagged"] = extreme_count
        if extreme:
            metrics["extreme_samples"] = extreme
    if nonfinite or nonnumeric:
        metrics["invalid_numeric"] = nonfinite + nonnumeric
    if n == 0 and nonfinite == 0 and nonnumeric == 0:
        return not_applicable(
            check_id,
            "physical",
            "%s: nessun valore numerico (tutti nulli)" % name,
            **metrics,
        )
    metrics["out_of_plausible"] = out_count
    if out:
        metrics["out_samples"] = out
    if nonfinite or nonnumeric:
        return failed(
            check_id,
            "physical",
            "%s: %d non finiti, %d non numerici" % (name, nonfinite, nonnumeric),
            **metrics,
        )
    if out_count:
        return failed(
            check_id,
            "physical",
            "%s: %d valori fuori range plausibile [%s, %s] %s"
            % (name, out_count, lo, hi, unit),
            **metrics,
        )
    if extreme_count:
        return warned(
            check_id,
            "physical",
            "%s: %d valori estremi da verificare (non rimossi) %s"
            % (name, extreme_count, unit),
            **metrics,
        )
    return passed(
        check_id,
        "physical",
        "%s: %d valori in [%s, %s] %s (min %s, max %s)"
        % (name, n, lo, hi, unit, vmin, vmax),
        **metrics,
    )


def check_relation(
    check_id: str,
    pairs: Iterable[tuple[Any, Any]],
    relation: str,
    *,
    label: str,
    tolerance: float = 0.0,
    severity: str = CHECK_WARN,
    sample_limit: int = 4,
    left_name: str = "left",
    right_name: str = "right",
) -> CheckResult:
    """Verifica una relazione fra due campi numerici appaiati.

    relation: "le" (left <= right + tolerance), "ge" (left >= right - tolerance),
    "lt", "gt". Le coppie con None/non numerici vengono saltate e contate.
    Di default una violazione e' WARN (anomalia di coerenza da verificare, non
    corruzione certa); severity="FAIL" la rende bloccante.
    """
    if relation not in ("le", "ge", "lt", "gt"):
        raise ValueError("relazione sconosciuta: %r" % (relation,))
    n = 0
    skipped = 0
    violations = 0
    max_deficit = 0.0
    samples: list[dict] = []
    for index, (left, right) in enumerate(pairs):
        if not isinstance(left, (int, float)) or isinstance(left, bool):
            skipped += 1
            continue
        if not isinstance(right, (int, float)) or isinstance(right, bool):
            skipped += 1
            continue
        a, b = float(left), float(right)
        if not (math.isfinite(a) and math.isfinite(b)):
            skipped += 1
            continue
        n += 1
        if relation == "le":
            deficit = a - (b + tolerance)
        elif relation == "ge":
            deficit = (b - tolerance) - a
        elif relation == "lt":
            deficit = 0.0 if a < b - tolerance else (a - b + tolerance)
        elif relation == "gt":
            deficit = 0.0 if a > b + tolerance else (b - a + tolerance)
        else:
            raise ValueError("relazione sconosciuta: %r" % (relation,))
        if deficit > 0:
            violations += 1
            if deficit > max_deficit:
                max_deficit = deficit
            if len(samples) < sample_limit:
                samples.append(
                    {"index": index, left_name: a, right_name: b, "deficit": round(deficit, 4)}
                )
    metrics = {
        "label": label,
        "relation": relation,
        "tolerance": tolerance,
        "n_pairs": n,
        "skipped": skipped,
        "violations": violations,
        "max_deficit": round(max_deficit, 4),
    }
    if samples:
        metrics["samples"] = samples
    if violations:
        status = CHECK_FAIL if severity == CHECK_FAIL else CHECK_WARN
        return check(
            check_id,
            "coherence",
            status,
            "%s: %d/%d violazioni di %s (deficit massimo %.3f)"
            % (label, violations, n, relation, max_deficit),
            **metrics,
        )
    return passed(
        check_id,
        "coherence",
        "%s: 0 violazioni di %s su %d coppie" % (label, relation, n),
        **metrics,
    )
