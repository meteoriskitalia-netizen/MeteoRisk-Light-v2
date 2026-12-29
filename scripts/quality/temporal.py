# -*- coding: utf-8 -*-
"""Controlli temporali riusabili (sezione 4.1 del disciplinare).

Distinzione esplicita:
  * emissione/generazione: quando il prodotto e' stato scritto (`generated_at`);
  * validita': a quale istante si riferisce il dato (`valid_time`,
    `radar_timestamp`, `source_slot`, `obs_time`, `time_start`, ...).
L'eta' si misura sul timestamp dichiarato e il fuso viene normalizzato a UTC;
un timestamp senza fuso viene interpretato come UTC (assunzione dichiarata).
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Iterable

from .checks import (
    CHECK_PASS,
    CHECK_WARN,
    CheckResult,
    check,
    failed,
    not_applicable,
    passed,
    warned,
)

UTC = dt.timezone.utc


def parse_timestamp(value: Any, unit_hint: str | None = None) -> dt.datetime | None:
    """Converte ISO-8601, data o epoch (s/ms) in datetime aware UTC.

    `unit_hint="ms"` o `"s"` forza l'interpretazione di un epoch numerico:
    per le serie storiche (1950-1973) l'epoch in millisecondi ha la stessa
    grandezza di un epoch in secondi moderno e l'euristica non basta. Senza
    hint: >= 1e10 e' millisecondi (1e10 s = anno 2286), sotto sono secondi.
    """
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, dt.datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        seconds = float(value)
        if unit_hint == "ms":
            seconds /= 1000.0
        elif unit_hint == "s":
            pass
        # epoch in millisecondi (es. 1798583100000, ma anche -631152000000 =
        # 1950-01-01): 1e10 s e' l'anno 2286, quindi sopra 1e10 e' ms.
        elif abs(seconds) >= 1e10:
            seconds /= 1000.0
        try:
            # epoch + timedelta: funziona anche con epoch negativi (1950) su
            # Windows, dove datetime.fromtimestamp(<0) solleva OSError.
            return dt.datetime(1970, 1, 1, tzinfo=UTC) + dt.timedelta(seconds=seconds)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.isdigit():
        return parse_timestamp(int(text))
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                parsed = dt.datetime.strptime(text, fmt)
                break
            except ValueError:
                parsed = None
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def to_utc_iso(value: Any) -> str | None:
    parsed = parse_timestamp(value)
    if parsed is None:
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def age_minutes(now: dt.datetime, value: Any) -> float | None:
    """Eta' in minuti di `value` rispetto a `now` (positiva = passato)."""
    parsed = parse_timestamp(value)
    if parsed is None:
        return None
    return round((now - parsed).total_seconds() / 60.0, 2)


def check_freshness(
    check_id: str,
    now: dt.datetime,
    timestamp: Any,
    max_age_min: float,
    label: str = "generated_at",
    future_tolerance_s: float = 120.0,
    note: str | None = None,
) -> CheckResult:
    """Controllo di eta' (freshness=True).

    - timestamp assente/illeggibile -> FAIL strutturale (il file non dichiara
      quando e' stato prodotto: non e' possibile stimarne l'eta');
    - eta' > max_age_min -> FAIL freshness=True (lo stato sorgente diventa STALE);
    - timestamp nel futuro oltre la tolleranza -> FAIL freshness=True;
    - altrimenti PASS freshness=True.
    """
    parsed = parse_timestamp(timestamp)
    if parsed is None:
        return failed(
            check_id,
            "temporal",
            "%s assente o non interpretabile come istante UTC" % label,
            field=label,
            raw=str(timestamp)[:80] if timestamp is not None else None,
            max_age_min=max_age_min,
        )
    age = round((now - parsed).total_seconds() / 60.0, 2)
    metrics = {
        "field": label,
        "timestamp_utc": parsed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "age_min": age,
        "max_age_min": max_age_min,
    }
    if note:
        metrics["note"] = note
    if age > max_age_min:
        return check(
            check_id,
            "temporal",
            "FAIL",
            "%s: eta' %.1f min oltre il massimo %.1f min" % (label, age, max_age_min),
            freshness=True,
            **metrics,
        )
    if age < -(future_tolerance_s / 60.0):
        return check(
            check_id,
            "temporal",
            "FAIL",
            "%s: timestamp nel futuro di %.1f min (tolleranza %.0f s)"
            % (label, -age, future_tolerance_s),
            freshness=True,
            **metrics,
        )
    return check(
        check_id,
        "temporal",
        CHECK_PASS,
        "%s: eta' %.1f min (massimo %.1f min)" % (label, age, max_age_min),
        freshness=True,
        **metrics,
    )


def check_max_lag(
    check_id: str,
    now: dt.datetime,
    timestamp: Any,
    max_lag_hours: float,
    label: str,
    warn_only: bool = True,
) -> CheckResult:
    """Ritardo dell'ultima osservazione rispetto a un limite dichiarato.

    Per fonti con lag noto del produttore (es. CPC CDAS) un superamento e' un
    WARN, non uno STALE: il file puo' essere aggiornato ma la fonte non ha
    ancora pubblicato l'osservazione piu' recente.
    """
    parsed = parse_timestamp(timestamp)
    if parsed is None:
        return failed(check_id, "temporal", "%s assente o non interpretabile" % label)
    lag_h = round((now - parsed).total_seconds() / 3600.0, 2)
    metrics = {
        "field": label,
        "timestamp_utc": parsed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "lag_hours": lag_h,
        "max_lag_hours": max_lag_hours,
    }
    if lag_h > max_lag_hours:
        msg = "%s: ultima osservazione a %.2f h (limite %.0f h)" % (label, lag_h, max_lag_hours)
        if warn_only:
            return warned(check_id, "temporal", msg, **metrics)
        return failed(check_id, "temporal", msg, **metrics)
    return passed(
        check_id,
        "temporal",
        "%s: ultima osservazione a %.2f h (limite %.0f h)" % (label, lag_h, max_lag_hours),
        **metrics,
    )


def check_timestamp_list(
    check_id: str,
    timestamps: Iterable[Any],
    *,
    allow_duplicates: bool = False,
    expected_step_s: float | None = None,
    tolerance_s: float = 1.0,
    max_gap_factor: float = 1.5,
    label: str = "timestamps",
    warn_only: bool = False,
) -> CheckResult:
    """Valuta una serie di timestamp: parsing, ordine, duplicati, buchi.

    - valori non interpretabili -> FAIL (o WARN se warn_only);
    - duplicati -> FAIL se allow_duplicates=False, altrimenti INFO;
    - ordine non crescente -> FAIL (o WARN se warn_only);
    - con expected_step_s: buchi > step * max_gap_factor + tolerance -> WARN.
    """
    values = list(timestamps)
    if not values:
        return not_applicable(check_id, "temporal", "%s: nessun timestamp" % label, n=0)
    parsed: list[dt.datetime] = []
    invalid = 0
    for value in values:
        moment = parse_timestamp(value)
        if moment is None:
            invalid += 1
        else:
            parsed.append(moment)
    duplicates = 0
    out_of_order = 0
    gaps: list[dict] = []
    for index in range(1, len(parsed)):
        delta = (parsed[index] - parsed[index - 1]).total_seconds()
        if delta == 0:
            duplicates += 1
        elif delta < 0:
            out_of_order += 1
        elif expected_step_s:
            if delta > expected_step_s * max_gap_factor + tolerance_s:
                gaps.append(
                    {
                        "at": parsed[index - 1].strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "gap_s": round(delta, 3),
                    }
                )
    metrics = {
        "n": len(values),
        "parsed": len(parsed),
        "invalid": invalid,
        "duplicates": duplicates,
        "out_of_order": out_of_order,
        "gaps": len(gaps),
    }
    if expected_step_s:
        metrics["expected_step_s"] = expected_step_s
        metrics["max_gap_factor"] = max_gap_factor
    if gaps:
        metrics["gap_samples"] = gaps[:5]
    if parsed:
        metrics["first_utc"] = parsed[0].strftime("%Y-%m-%dT%H:%M:%SZ")
        metrics["last_utc"] = parsed[-1].strftime("%Y-%m-%dT%H:%M:%SZ")

    structural_bad = invalid > 0 or out_of_order > 0 or (duplicates > 0 and not allow_duplicates)
    if structural_bad:
        message = (
            "%s: invalid=%d duplicati=%d fuori-ordine=%d" % (label, invalid, duplicates, out_of_order)
        )
        if warn_only:
            return warned(check_id, "temporal", message, **metrics)
        return failed(check_id, "temporal", message, **metrics)
    if gaps:
        return warned(
            check_id,
            "temporal",
            "%s: %d buchi oltre il passo atteso" % (label, len(gaps)),
            **metrics,
        )
    if duplicates:
        return check(
            check_id,
            "temporal",
            "INFO",
            "%s: %d duplicati ammessi" % (label, duplicates),
            **metrics,
        )
    return passed(
        check_id,
        "temporal",
        "%s: %d istanti ordinati, passo massimo coerente" % (label, len(parsed)),
        **metrics,
    )


def check_epoch_pair(
    check_id: str,
    iso_value: Any,
    epoch_value: Any,
    *,
    label_iso: str = "iso",
    label_epoch: str = "epoch_ms",
    tolerance_s: float = 1.0,
) -> CheckResult:
    """Coerenza tra un campo ISO e il corrispondente epoch (ms o s)."""
    a = parse_timestamp(iso_value)
    b = parse_timestamp(epoch_value)
    if a is None or b is None:
        return failed(
            check_id,
            "coherence",
            "%s/%s non interpretabili" % (label_iso, label_epoch),
            **{label_iso: iso_value, label_epoch: epoch_value},
        )
    delta_s = abs((a - b).total_seconds())
    return check(
        check_id,
        "coherence",
        CHECK_PASS if delta_s <= tolerance_s else "FAIL",
        "coerenza %s <-> %s: scarto %.3f s" % (label_iso, label_epoch, delta_s),
        delta_s=round(delta_s, 3),
        tolerance_s=tolerance_s,
    )


def check_validity_not_after_generation(
    check_id: str,
    generated_at: Any,
    valid_time: Any,
    *,
    label: str = "valid_time",
    allow_future_validity: bool = True,
) -> CheckResult:
    """Un istante di validita' osservata non puo' precedere troppo l'emissione?

    Non e' un invariante generale (un forecast ha valid_time futuro): si usa
    solo per prodotti osservativi/derivati dove valid_time <= generated_at
    (es. source_slot del nowcast, radar_timestamp, slot SRI).
    """
    gen = parse_timestamp(generated_at)
    val = parse_timestamp(valid_time)
    if gen is None or val is None:
        return failed(check_id, "temporal", "%s o generated_at non interpretabili" % label)
    delta_min = round((gen - val).total_seconds() / 60.0, 2)
    if delta_min < -1.0 and not allow_future_validity:
        return failed(
            check_id,
            "temporal",
            "%s successivo di %.1f min a generated_at" % (label, -delta_min),
            delta_min=delta_min,
        )
    return passed(
        check_id,
        "temporal",
        "%s dista %.1f min da generated_at" % (label, delta_min),
        delta_min=delta_min,
    )
