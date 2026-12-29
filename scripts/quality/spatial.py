# -*- coding: utf-8 -*-
"""Controlli spaziali riusabili (sezione 4.3 del disciplinare).

Coordinate, bbox di copertura, duplicati di identita' e di posizione. Non
riscrive coordinate e non scarta punti: rende visibili i problemi.
"""
from __future__ import annotations

import math
from typing import Any, Iterable

from .checks import (
    CHECK_FAIL,
    CHECK_PASS,
    CheckResult,
    check,
    failed,
    not_applicable,
    passed,
    warned,
)


def check_coordinates(
    check_id: str,
    points: Iterable[dict],
    *,
    lat_key: str = "lat",
    lon_key: str = "lon",
    bbox: tuple[float, float, float, float],
    id_key: str | None = "id",
    label: str = "punti",
    coord_precision: int = 4,
    sample_limit: int = 4,
) -> CheckResult:
    """Coordinate valide, dentro il bbox atteso, senza ID/posizioni duplicate.

    bbox = (lat_min, lon_min, lat_max, lon_max). Un punto con lat/lon mancante
    o non numerica e' invalido (FAIL). Un punto fuori bbox e' FAIL: il bbox e'
    il dominio dichiarato dal prodotto. ID duplicati = FAIL; coordinate
    duplicate (stessa posizione a 4 decimali) = WARN (puo' essere legittimo per
    reti diverse, va verificato).
    """
    lat_min, lon_min, lat_max, lon_max = bbox
    rows = list(points)
    n = len(rows)
    invalid = 0
    outside = 0
    missing = 0
    seen_ids: set = set()
    dup_ids = 0
    seen_pos: set = set()
    dup_pos = 0
    lats: list[float] = []
    lons: list[float] = []
    bad_samples: list[dict] = []
    outside_samples: list[dict] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            invalid += 1
            continue
        lat = row.get(lat_key)
        lon = row.get(lon_key)
        if (
            isinstance(lat, bool)
            or isinstance(lon, bool)
            or not isinstance(lat, (int, float))
            or not isinstance(lon, (int, float))
            or not math.isfinite(float(lat))
            or not math.isfinite(float(lon))
        ):
            missing += 1
            invalid += 1
            if len(bad_samples) < sample_limit:
                bad_samples.append({"index": index, "lat": str(lat)[:40], "lon": str(lon)[:40]})
            continue
        lat = float(lat)
        lon = float(lon)
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            invalid += 1
            if len(bad_samples) < sample_limit:
                bad_samples.append({"index": index, "lat": lat, "lon": lon, "why": "range_globale"})
            continue
        lats.append(lat)
        lons.append(lon)
        if not (lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
            outside += 1
            if len(outside_samples) < sample_limit:
                item = {"index": index, "lat": round(lat, 5), "lon": round(lon, 5)}
                if id_key and id_key in row:
                    item["id"] = str(row.get(id_key))[:60]
                outside_samples.append(item)
        pos = (round(lat, coord_precision), round(lon, coord_precision))
        if pos in seen_pos:
            dup_pos += 1
        else:
            seen_pos.add(pos)
        if id_key is not None:
            rid = row.get(id_key)
            if rid is None:
                continue
            if rid in seen_ids:
                dup_ids += 1
            else:
                seen_ids.add(rid)
    metrics: dict[str, Any] = {
        "label": label,
        "n": n,
        "bbox": [lat_min, lon_min, lat_max, lon_max],
        "invalid": invalid,
        "missing_or_non_numeric": missing,
        "outside_bbox": outside,
        "duplicate_ids": dup_ids,
        "duplicate_positions": dup_pos,
    }
    if lats:
        metrics["lat_min"] = round(min(lats), 5)
        metrics["lat_max"] = round(max(lats), 5)
        metrics["lon_min"] = round(min(lons), 5)
        metrics["lon_max"] = round(max(lons), 5)
    if bad_samples:
        metrics["invalid_samples"] = bad_samples
    if outside_samples:
        metrics["outside_samples"] = outside_samples
    if n == 0:
        return failed(check_id, "spatial", "%s: nessun punto da controllare" % label, **metrics)
    if invalid or outside or dup_ids:
        return failed(
            check_id,
            "spatial",
            "%s: %d invalidi, %d fuori bbox, %d ID duplicati su %d"
            % (label, invalid, outside, dup_ids, n),
            **metrics,
        )
    if dup_pos:
        return warned(
            check_id,
            "spatial",
            "%s: %d posizioni duplicate (stessa coordinata a %d decimali) su %d"
            % (label, dup_pos, coord_precision, n),
            **metrics,
        )
    return passed(
        check_id,
        "spatial",
        "%s: %d punti validi, tutti nel bbox, nessun ID/posizione duplicato"
        % (label, n),
        **metrics,
    )


def check_min_count(
    check_id: str,
    actual: int,
    minimum: int,
    *,
    label: str = "elementi",
    category: str = "coverage",
) -> CheckResult:
    """Copertura minima (numero di punti/stazioni/zone)."""
    if category not in ("spatial", "completeness", "coherence"):
        category = "completeness"
    if actual < minimum:
        return failed(
            check_id,
            category,
            "%s: %d < minimo %d" % (label, actual, minimum),
            actual=actual,
            minimum=minimum,
        )
    return passed(
        check_id,
        category,
        "%s: %d >= minimo %d" % (label, actual, minimum),
        actual=actual,
        minimum=minimum,
    )
