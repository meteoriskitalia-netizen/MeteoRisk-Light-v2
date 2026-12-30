# -*- coding: utf-8 -*-
"""Catalogo delle sorgenti MeteoRisk e controlli specifici.

Ogni sorgente dichiara:
  * file primario e file collegati (percorsi relativi alla radice del repo);
  * produttore, cadenza attesa e eta' massima accettata;
  * politica di fallback e se il fallback e' marcato nel file;
  * un evaluator che applica i controlli riusabili di temporal/physical/
    spatial/coherence e restituisce esiti + metadati.

Il catalogo e' la fonte unica del file docs/DATA_SOURCE_STATUS.json.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Callable
from zoneinfo import ZoneInfo

from . import checks as C
from .coherence import (
    check_array_lengths,
    check_completeness,
    check_equal,
    check_nulls_have_reason,
    check_reference_integrity,
    check_schema,
)
from .physical import check_relation, check_units, check_values
from .spatial import check_coordinates, check_min_count
from .temporal import (
    age_minutes,
    check_epoch_pair,
    check_freshness,
    check_max_lag,
    check_timestamp_list,
    check_validity_not_after_generation,
    parse_timestamp,
    to_utc_iso,
)

UTC = dt.timezone.utc
ROME = ZoneInfo("Europe/Rome")
QUALITY_VERSION = "1.0.0"

ITALY_BBOX = (35.0, 6.0, 48.5, 19.5)  # lat_min, lon_min, lat_max, lon_max


# ---------------------------------------------------------------------------
# Contesto e definizioni
# ---------------------------------------------------------------------------
class Context:
    """Stato di una singola esecuzione del motore (sola lettura)."""

    def __init__(
        self,
        root: str,
        now: dt.datetime,
        *,
        satellite_manifest: str | None = None,
        satellite_ref: str | None = None,
        snapshot_meta: dict | None = None,
    ) -> None:
        self.root = os.path.abspath(root)
        self.now = now if now.tzinfo else now.replace(tzinfo=UTC)
        self.now = self.now.astimezone(UTC)
        self.satellite_manifest = satellite_manifest
        self.satellite_ref = satellite_ref
        self.snapshot_meta = snapshot_meta or {}
        self._json_cache: dict[str, tuple[Any, str | None]] = {}
        self._file_cache: dict[str, dict] = {}

    def abs_path(self, rel: str) -> str:
        return os.path.join(self.root, rel.replace("/", os.sep))

    def load(self, rel: str) -> tuple[Any, str | None]:
        if rel in self._json_cache:
            return self._json_cache[rel]
        path = self.abs_path(rel)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                doc = json.load(handle)
            result = (doc, None)
        except FileNotFoundError:
            result = (None, "file mancante")
        except Exception as exc:  # JSON rotto, encoding, permessi...
            result = (None, "%s: %s" % (type(exc).__name__, str(exc)[:160]))
        self._json_cache[rel] = result
        return result

    def file_info(self, rel: str, *, external_label: str | None = None) -> dict:
        if rel in self._file_cache:
            return dict(self._file_cache[rel])
        path = self.abs_path(rel)
        info: dict[str, Any] = {
            "path": external_label or rel,
            "exists": os.path.isfile(path),
            "bytes": None,
            "sha256": None,
        }
        if info["exists"]:
            try:
                size = os.path.getsize(path)
                digest = hashlib.sha256()
                with open(path, "rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
                info["bytes"] = size
                info["sha256"] = digest.hexdigest()
            except OSError as exc:
                info["error"] = str(exc)[:120]
        self._file_cache[rel] = dict(info)
        return info


@dataclass
class SourceSpec:
    id: str
    name: str
    category: str
    producer_workflow: str
    cadence_min: int | None
    max_age_min: float | None
    files: tuple[str, ...]
    time_kind: str
    realtime: bool
    evaluator: Callable[[Context, "SourceSpec"], dict]
    fallback_policy: str
    fallback_marker: str = "assente"
    noop_guard: bool = False
    stale_is_last_known_good: bool = True
    limitations: tuple[str, ...] = ()
    status_hint: str | None = None


def _load(ctx: Context, rel: str, results: list) -> Any:
    doc, err = ctx.load(rel)
    if err is not None:
        results.append(
            C.failed(
                "json." + rel,
                "schema",
                "%s non leggibile: %s" % (rel, err),
                file=rel,
                error=err,
            )
        )
    return doc


def _ts(ctx: Context, value: Any) -> Any:
    return value


# ---------------------------------------------------------------------------
# 1. Previsioni Open-Meteo (dataset a punti + validazione)
# ---------------------------------------------------------------------------
# Limite di freschezza del dataset previsionale (forecast_openmeteo e
# derived_forecast_products, stesso ciclo di pubblicazione).
# MISURATO il 2026-12-30 sui commit di data/latest/meteorisk-points.json
# (600 pubblicazioni, 2026-12-14 -> 2026-12-30, 599 intervalli fra generated_at
# consecutivi): p50 39,98 / p75 59,84 / p90 60,60 / p95 79,93 / p99 100,05 /
# max 180,06 min (2026-12-28 03:04->06:05Z). La pipeline pubblica solo su nuovo
# run ECMWF o cambio best_match: le run ogni 20' sono quasi sempre no-op e
# 198 intervalli su 599 (33,1%) superano i 45 min del vecchio limite. Con
# 190 min (= max misurato + ~10 min di margine) nessun intervallo osservato
# diventa STALE: p50/p95 restano OTTIMA (0,21/0,42), p99 BUONA (0,53), il max
# misurato LIMITATA (0,95); INSUFFICIENTE solo oltre ~3h10m di fermo reale.
FORECAST_FRESHNESS_MAX_AGE_MIN = 190.0

FORECAST_PHYS = {
    "temperature_2m": ("degC", -60.0, 60.0, -30.0, 45.0),
    "relativehumidity_2m": ("%", 0.0, 100.0, None, None),
    "dew_point_2m": ("degC", -90.0, 60.0, -40.0, 30.0),
    "pressure_msl": ("hPa", 870.0, 1085.0, 970.0, 1055.0),
    "cape": ("J/kg", 0.0, 10000.0, None, 5000.0),
    "precipitation_probability": ("%", 0.0, 100.0, None, None),
    "windspeed_10m": ("km/h", 0.0, 250.0, None, 120.0),
    "winddirection_10m": ("deg", 0.0, 360.0, None, None),
    "windspeed_100m": ("km/h", 0.0, 300.0, None, 160.0),
    "winddirection_100m": ("deg", 0.0, 360.0, None, None),
    "windgusts_10m": ("km/h", 0.0, 300.0, None, 160.0),
    "precipitation": ("mm", 0.0, 500.0, None, 60.0),
    "showers": ("mm", 0.0, 500.0, None, 60.0),
    "freezing_level_height": ("m", 0.0, 7000.0, None, None),
    "lifted_index": ("degC", -25.0, 80.0, None, None),
    "convective_inhibition": ("J/kg", 0.0, 5000.0, None, 1000.0),
    "visibility": ("m", 0.0, 100000.0, 100.0, None),
    "cloud_cover": ("%", 0.0, 100.0, None, None),
    "total_column_integrated_water_vapour": ("kg/m2", 0.0, 120.0, None, 70.0),
    "snowfall_water_equivalent": ("mm", 0.0, 500.0, None, 50.0),
    "weathercode": ("wmo", 0.0, 99.0, None, None),
}

FORECAST_PREFIX_PHYS = (
    ("temperature_", ("degC", -90.0, 60.0, -50.0, 45.0)),
    ("dew_point_", ("degC", -100.0, 50.0, -60.0, 35.0)),
    # RH di modello sui livelli di pressione: Puo' superare di poco il 100%
    # (sovrasaturazione); 101% misurato in best_match. Plausibile fino a 105,
    # oltre 100 e' un estremo da verificare (WARN), non un valore da scartare.
    ("relative_humidity_", ("%", 0.0, 105.0, None, 100.0)),
    ("wind_speed_", ("km/h", 0.0, 400.0, None, 300.0)),
    ("wind_direction_", ("deg", 0.0, 360.0, None, None)),
    ("geopotential_height_", ("m", -500.0, 25000.0, None, None)),
)

FORECAST_CORE_FIELDS = (
    "temperature_2m",
    "relativehumidity_2m",
    "dew_point_2m",
    "pressure_msl",
    "cape",
    "precipitation_probability",
    "windspeed_10m",
    "winddirection_10m",
    "windgusts_10m",
    "precipitation",
    "weathercode",
)


def _forecast_phys_spec(field_name: str):
    if field_name in FORECAST_PHYS:
        return FORECAST_PHYS[field_name]
    for prefix, spec in FORECAST_PREFIX_PHYS:
        if field_name.startswith(prefix):
            return spec
    return None


def eval_forecast(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = ["meteorisk-points.json non dichiara le unita': la convenzione e' quella Open-Meteo (degC, mm, km/h, hPa, %), verificata dal catalogo del motore."]
    meta = _load(ctx, "data/latest/metadata.json", ch)
    points = _load(ctx, "data/latest/meteorisk-points.json", ch)
    validation = _load(ctx, "data/latest/validation.json", ch)
    state = _load(ctx, "data/state/last_model_run.json", ch)
    if meta is None:
        return {"checks": ch}
    ch.append(check_schema("schema.metadata", meta, "derived_meteorological_risk_data", field="dataset_type"))
    ch.append(C.from_bool("schema.metadata_live", "schema", meta.get("status") == "live",
                          "metadata.status=live", "metadata.status=%r" % meta.get("status")))
    ch.append(check_freshness("freshness.primary", ctx.now, meta.get("generated_at"),
                              FORECAST_FRESHNESS_MAX_AGE_MIN, "metadata.generated_at"))
    if validation is not None:
        ch.append(C.from_bool(
            "coherence.validation_gate", "coherence",
            validation.get("valid") is True and validation.get("outcome") == "OK" and not validation.get("errors"),
            "validation.json: valid=true outcome=OK errori=0",
            "validation.json non valido: outcome=%r errori=%d" % (validation.get("outcome"), len(validation.get("errors") or [])),
            checks=len(validation.get("checks") or []),
        ))
        ch.append(C.info("info.validation_checks", "coherence",
                         "validation.json riporta %d controlli PASS" % len(validation.get("checks") or []),
                         checks=len(validation.get("checks") or [])))
        ch.append(check_freshness("freshness.validation", ctx.now, validation.get("checked_at"),
                                  FORECAST_FRESHNESS_MAX_AGE_MIN, "validation.checked_at"))
    if state is not None and isinstance(meta.get("run_info"), dict):
        ch.append(check_equal(
            "coherence.run_key",
            {"metadata.run_info.run_key": str(meta["run_info"].get("run_key")), "last_model_run.run_key": str(state.get("run_key"))},
            label="run_key",
        ))
        ch.append(check_freshness("freshness.state", ctx.now, state.get("last_processed_at"),
                                  FORECAST_FRESHNESS_MAX_AGE_MIN, "last_model_run.last_processed_at"))
    markers: list[str] = []
    if points is not None:
        ch.append(C.from_bool("schema.points_live", "schema", points.get("status") == "live",
                              "meteorisk-points.json status=live", "meteorisk-points.json status=%r" % points.get("status")))
        plist = points.get("points") or []
        n_points = len(plist)
        ch.append(C.from_bool("coherence.point_count", "coherence",
                              n_points == 306 and meta.get("point_count") == n_points,
                              "306 punti (metadata coerente)", "punti=%d metadata=%r" % (n_points, meta.get("point_count")),
                              points=n_points))
        ids = [p.get("id") for p in plist]
        ch.append(C.from_bool("coherence.point_ids", "coherence", sorted(ids) == list(range(len(plist))),
                              "id punti contigui 0..305", "id punti non contigui o duplicati"))
        ch.append(check_coordinates("spatial.points", plist, bbox=ITALY_BBOX, id_key="id", label="punti forecast"))
        ch.append(check_values("physical.points_elevation", [p.get("elevation") for p in plist],
                               unit="m", lo=-15.0, hi=5000.0, label="elevation"))
        agg: dict[tuple[str, str], list] = {}
        missing_core: set = set()
        bad_models: list[str] = []
        daily_bad: dict[str, int] = {}
        hourly_bad: dict[str, int] = {}
        values_by_field: dict[str, list] = {}
        pair_dew: list = []
        pair_gust: list = []
        for p in plist:
            for model_name in ("best_match", "ecmwf_ifs"):
                model = (p.get("models") or {}).get(model_name)
                if not isinstance(model, dict):
                    bad_models.append("%s:%s" % (p.get("id"), model_name))
                    continue
                hourly = model.get("hourly") or {}
                daily = model.get("daily") or {}
                for field_name in FORECAST_CORE_FIELDS:
                    if field_name not in hourly:
                        missing_core.add("%s:%s" % (model_name, field_name))
                for field_name, arr in hourly.items():
                    if len(arr) != 72:
                        hourly_bad["%s:%s" % (model_name, field_name)] = len(arr)
                    agg.setdefault((model_name, field_name), []).extend(arr)
                    values_by_field.setdefault(field_name, []).extend(arr)
                for field_name, arr in daily.items():
                    if len(arr) != 3:
                        daily_bad["%s:%s" % (model_name, field_name)] = len(arr)
                t_arr = hourly.get("temperature_2m") or []
                td_arr = hourly.get("dew_point_2m") or []
                ws_arr = hourly.get("windspeed_10m") or []
                wg_arr = hourly.get("windgusts_10m") or []
                for i in range(72):
                    pair_dew.append((td_arr[i] if i < len(td_arr) else None, t_arr[i] if i < len(t_arr) else None))
                    pair_gust.append((wg_arr[i] if i < len(wg_arr) else None, ws_arr[i] if i < len(ws_arr) else None))
        ch.append(C.from_bool("coherence.models_present", "coherence", not bad_models,
                              "best_match ed ecmwf_ifs presenti su tutti i punti",
                              "%d punti senza un modello" % len(bad_models), samples=bad_models[:4]))
        ch.append(C.from_bool("coherence.required_fields_present", "coherence", not missing_core,
                              "tutti i campi orari obbligatori presenti su entrambi i modelli",
                              "campi obbligatori mancanti: %s" % sorted(missing_core)[:6],
                              missing=sorted(missing_core)[:6]))
        ch.append(C.from_bool("coherence.hourly_length_72", "coherence", not hourly_bad,
                              "tutte le serie orarie hanno 72 valori",
                              "%d serie orarie con lunghezza != 72" % len(hourly_bad),
                              offenders=list(hourly_bad.items())[:6]))
        ch.append(C.from_bool("coherence.daily_length_3", "coherence", not daily_bad,
                              "tutte le serie giornaliere hanno 3 valori",
                              "%d serie giornaliere con lunghezza != 3" % len(daily_bad),
                              offenders=list(daily_bad.items())[:6]))
        series = [("%s:%s" % (m, k), arr) for (m, k), arr in sorted(agg.items())]
        comp = check_completeness("completeness.hourly", series, label="serie orarie forecast (2 modelli x 306 punti)",
                                  warn_all_null=True, warn_partial_null=False, sample_limit=40)
        ch.append(comp)
        if comp.metrics.get("all_null_series"):
            lim.append(
                "%d serie orarie su %d sono interamente nulle (%d celle su %d, %.2f%%): il campo non e' disponibile per quel modello. Dettaglio in checks[completeness.hourly].metrics."
                % (comp.metrics["all_null_series"], comp.metrics["series"], comp.metrics["cells_in_all_null_series"],
                   comp.metrics["cells"], comp.metrics["null_pct"])
            )
        # Range fisici per campo (tutti i modelli insieme; i nulli sono saltati).
        for field_name in sorted(values_by_field):
            phys = _forecast_phys_spec(field_name)
            if phys is None:
                continue
            unit, lo, hi, elo, ehi = phys
            arr = values_by_field[field_name]
            if not any(v is not None for v in arr):
                continue
            ch.append(check_values(
                "physical." + field_name, arr, unit=unit, lo=lo, hi=hi,
                extreme_lo=elo, extreme_hi=ehi, label=field_name,
            ))
        ch.append(check_relation("coherence.dewpoint_le_temperature", pair_dew, "le",
                                 label="dew_point_2m <= temperature_2m + 0.5", tolerance=0.5,
                                 left_name="dew_point", right_name="temperature"))
        ch.append(check_relation("coherence.gust_ge_windspeed", pair_gust, "ge",
                                 label="windgusts_10m >= windspeed_10m", tolerance=0.01,
                                 left_name="gust", right_name="wind"))
        ch.append(C.warned(
            "units.declared_in_artifact", "unit",
            "meteorisk-points.json non dichiara le unita' nei dati: convenzione Open-Meteo usata da validatore e client",
            expected={"temperature_2m": "degC", "precipitation": "mm", "windspeed_10m": "km/h", "pressure_msl": "hPa"},
            declared=False,
        ))
    last_data = meta.get("generated_at")
    return {"checks": ch, "last_data_utc": to_utc_iso(last_data), "age_min": age_minutes(ctx.now, last_data),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 2. Prodotti derivati del forecast (Simple, ext, weekly, province)
# ---------------------------------------------------------------------------
def eval_derived_forecast(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    meta = _load(ctx, "data/latest/metadata.json", ch)
    ext = _load(ctx, "data/latest/hourly_extended.json", ch)
    simple = _load(ctx, "data/latest/simple_hourly.json", ch)
    weekly = _load(ctx, "data/latest/weekly.json", ch)
    provs = _load(ctx, "data/latest/meteorisk-provinces.json", ch)
    if ext is None:
        return {"checks": ch}
    ch.append(check_schema("schema.hourly_extended", ext, "meteorisk.hourly-ext/1"))
    ch.append(check_freshness("freshness.primary", ctx.now, ext.get("generated_at"),
                              FORECAST_FRESHNESS_MAX_AGE_MIN, "hourly_extended.generated_at"))
    if meta is not None:
        ch.append(check_equal("coherence.generated_at_meta",
                              {"metadata": meta.get("generated_at"), "hourly_extended": ext.get("generated_at")},
                              label="metadata <-> hourly_extended generated_at"))
    units_expected = {"t": "C", "p": "mm", "pp": "%", "w": "km/h", "c": "wmo"}
    ch.append(check_units("units.hourly_extended", ext.get("units"), units_expected))
    ext_hours = ext.get("hours") or []
    ch.append(C.from_bool("coherence.ext_hours", "coherence",
                          len(ext_hours) == 96 and ext.get("start_hour") == 72,
                          "hourly_extended: 96 ore da start_hour=72",
                          "hourly_extended: ore=%d start_hour=%r" % (len(ext_hours), ext.get("start_hour"))))
    ch.append(check_timestamp_list("temporal.ext_hours", ext_hours, expected_step_s=3600.0,
                                   tolerance_s=1.0, max_gap_factor=1.05, label="hourly_extended.hours"))
    ext_provs = ext.get("provinces") or {}
    ext_null_cells = 0
    ext_cells = 0
    ext_no_reason: list[str] = []
    ext_len_bad: list[str] = []
    ext_vals: dict[str, list] = {"t": [], "p": [], "pp": [], "w": []}
    for sigla, block in ext_provs.items():
        pts = (block or {}).get("points") or []
        for p in pts:
            rows = p.get("h") or []
            if len(rows) != 96:
                ext_len_bad.append("%s:%s:%d" % (sigla, p.get("model"), len(rows)))
            any_null = False
            for row in rows:
                if not isinstance(row, (list, tuple)) or len(row) != 5:
                    ext_len_bad.append("%s:riga" % sigla)
                    continue
                ext_cells += 5
                for idx, key in enumerate(("t", "p", "pp", "w")):
                    val = row[idx]
                    if val is None:
                        ext_null_cells += 1
                        any_null = True
                    elif isinstance(val, (int, float)):
                        ext_vals[key].append(val)
            if any_null and not p.get("null_reason"):
                ext_no_reason.append("%s:%s" % (sigla, p.get("model")))
    ch.append(C.from_bool("coherence.ext_provinces", "coherence",
                          len(ext_provs) == 107 and not ext_len_bad,
                          "hourly_extended: 107 province, 2 modelli x 96 righe x 5 campi",
                          "hourly_extended: province=%d anomalie=%d" % (len(ext_provs), len(ext_len_bad)),
                          provinces=len(ext_provs), offenders=ext_len_bad[:5]))
    ch.append(C.from_bool("coherence.ext_nulls_have_reason", "coherence",
                          ext_null_cells == 0 or not ext_no_reason,
                          "hourly_extended: nessun nullo" if ext_null_cells == 0 else "hourly_extended: nulli con null_reason",
                          "hourly_extended: %d celle nulle senza null_reason" % ext_null_cells,
                          null_cells=ext_null_cells, cells=ext_cells, offenders=ext_no_reason[:5]))
    for key, unit, lo, hi, ehi in (("t", "degC", -60.0, 60.0, 45.0), ("p", "mm", 0.0, 500.0, 60.0),
                                   ("pp", "%", 0.0, 100.0, None), ("w", "km/h", 0.0, 250.0, 120.0)):
        if ext_vals[key]:
            ch.append(check_values("physical.ext." + key, ext_vals[key], unit=unit, lo=lo, hi=hi,
                                   extreme_hi=ehi, label="hourly_extended." + key))
    if simple is not None:
        ch.append(check_schema("schema.simple_hourly", simple, "simple-hourly/1"))
        ch.append(check_units("units.simple_hourly", simple.get("units"), units_expected))
        sh_hours = simple.get("hours") or []
        ch.append(C.from_bool("coherence.simple_hours", "coherence",
                              len(sh_hours) == 168,
                              "simple_hourly: 168 ore",
                              "simple_hourly: ore=%d" % len(sh_hours)))
        ch.append(check_timestamp_list("temporal.simple_hours", sh_hours, expected_step_s=3600.0,
                                       tolerance_s=1.0, max_gap_factor=1.05, label="simple_hourly.hours"))
        sh_provs = simple.get("provinces") or {}
        sh_bad = [k for k, v in sh_provs.items() if len((v or {}).get("h") or []) != 168]
        ch.append(C.from_bool("coherence.simple_provinces", "coherence",
                              len(sh_provs) == 107 and not sh_bad,
                              "simple_hourly: 107 province x 168 ore",
                              "simple_hourly: province=%d serie errate=%d" % (len(sh_provs), len(sh_bad)),
                              offenders=sh_bad[:5]))
        if meta is not None:
            ch.append(check_equal("coherence.generated_at_simple",
                                  {"metadata": meta.get("generated_at"), "simple_hourly": simple.get("generated_at")},
                                  label="metadata <-> simple_hourly generated_at"))
    if weekly is not None:
        ch.append(check_schema("schema.weekly", weekly, "meteorisk.weekly/1", field="version"))
        ch.append(C.from_bool("coherence.weekly_contract", "coherence",
                              weekly.get("count") == 107 and len(weekly.get("days") or []) == 7
                              and len(weekly.get("provinces") or []) == 107,
                              "weekly: 107 province x 7 giorni",
                              "weekly: count=%r days=%d province=%d" % (weekly.get("count"), len(weekly.get("days") or []), len(weekly.get("provinces") or []))))
        w_units = {k: (v or {}).get("unit") for k, v in (weekly.get("fields") or {}).items() if isinstance(v, dict)}
        w_expected = {"tmax": "C", "tmin": "C", "prcp": "mm", "pprob": "%", "wind": "km/h", "gust": "km/h", "code": "wmo"}
        ch.append(check_units("units.weekly_fields", w_units, w_expected, label="weekly.fields.*.unit"))
        if meta is not None:
            ch.append(check_equal("coherence.generated_at_weekly",
                                  {"metadata": meta.get("generated_at"), "weekly": weekly.get("generated_at")},
                                  label="metadata <-> weekly generated_at"))
    if provs is not None:
        ch.append(C.from_bool("coherence.provinces", "coherence",
                              provs.get("province_count") == 107 and len(provs.get("provinces") or []) == 107,
                              "meteorisk-provinces.json: 107 province",
                              "meteorisk-provinces.json: count=%r len=%d" % (provs.get("province_count"), len(provs.get("provinces") or []))))
    return {"checks": ch, "last_data_utc": to_utc_iso(ext.get("generated_at")),
            "age_min": age_minutes(ctx.now, ext.get("generated_at")), "fallback_markers": [],
            "limitations": lim}


# ---------------------------------------------------------------------------
# 3. Centraline MeteoHub
# ---------------------------------------------------------------------------
STATION_LIMITS = {
    "temperature_2m": ("degC", -130.0, 60.0, -30.0, 45.0),
    "relative_humidity_2m": ("%", 0.0, 100.0, None, None),
    "dew_point_2m": ("degC", -90.0, 60.0, -40.0, 30.0),
    "wind_speed_10m": ("m/s", 0.0, 75.0, None, 40.0),
    "wind_gust_10m": ("m/s", 0.0, 75.0, None, 50.0),
    "precipitation": ("mm", 0.0, 200.0, None, 100.0),
    "station_pressure_hPa": ("hPa", 600.0, 1085.0, None, None),
    "river_level_m": ("m", -50.0, 100.0, None, None),
}


def eval_stations(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    latest = _load(ctx, "data/stations/latest.json", ch)
    index = _load(ctx, "data/stations/index.json", ch)
    daily = _load(ctx, "data/stations/daily_summary.json", ch)
    if latest is None:
        return {"checks": ch}
    rows = latest.get("stations") or []
    n = len(rows)
    ch.append(check_freshness("freshness.primary", ctx.now, latest.get("generated_at"), 30.0, "stations.generated_at"))
    counts = latest.get("counts") or {}
    ch.append(C.from_bool("coherence.count", "coherence",
                          counts.get("stations") == n,
                          "counts.stations == len(stations) == %d" % n,
                          "counts.stations=%r len=%d" % (counts.get("stations"), n)))
    ch.append(check_min_count("coverage.stations", n, 500, label="stazioni", category="completeness"))
    ch.append(check_coordinates("spatial.stations", rows, bbox=ITALY_BBOX, id_key="id", label="centraline MeteoHub"))
    units_expected = {
        "temperature_2m": "degC", "relative_humidity_2m": "%", "wind_speed_10m": "m/s",
        "wind_direction_10m": "deg", "precipitation": "mm", "station_pressure_hPa": "hPa",
        "wind_gust_10m": "m/s", "dew_point_2m": "degC",
    }
    ch.append(check_units("units.stations", latest.get("units"), units_expected))
    max_age = latest.get("max_age_minutes") or 180
    ages: list[float] = []
    bad_time = 0
    future = 0
    too_old = 0
    for row in rows:
        parsed = parse_timestamp(row.get("obs_time"))
        if parsed is None:
            bad_time += 1
            continue
        age = (ctx.now - parsed).total_seconds() / 60.0
        ages.append(age)
        if age < -2.0:
            future += 1
        if age > float(max_age):
            too_old += 1
    ages.sort()
    age_metrics = {"n": len(ages), "invalid_obs_time": bad_time, "future": future,
                   "older_than_max_age": too_old, "max_age_min": max_age}
    if ages:
        age_metrics.update({
            "age_min_p50": round(ages[len(ages) // 2], 1),
            "age_min_p90": round(ages[int(len(ages) * 0.9)], 1),
            "age_min_max": round(ages[-1], 1),
        })
    if bad_time or future or too_old:
        ch.append(C.warned("temporal.obs_age", "temporal",
                           "obs_time: %d invalidi, %d nel futuro, %d oltre max_age_minutes=%s (max %.1f min)"
                           % (bad_time, future, too_old, max_age, ages[-1] if ages else -1),
                           **age_metrics))
    else:
        ch.append(C.passed("temporal.obs_age", "temporal",
                           "obs_time: %d validi, nessuno oltre %s min (max %.1f, p50 %.1f, p90 %.1f)"
                           % (len(ages), max_age, ages[-1] if ages else -1,
                              ages[len(ages) // 2] if ages else -1, ages[int(len(ages) * 0.9)] if ages else -1),
                           **age_metrics))
    for field_name, (unit, lo, hi, elo, ehi) in STATION_LIMITS.items():
        vals = [r.get(field_name) for r in rows if r.get(field_name) is not None]
        if vals:
            ch.append(check_values("physical." + field_name, vals, unit=unit, lo=lo, hi=hi,
                                   extreme_lo=elo, extreme_hi=ehi, label=field_name))
    if index is not None:
        fields = index.get("station_fields") or []
        irows = index.get("stations") or []
        try:
            id_pos = fields.index("id")
            idx_ids = [r[id_pos] for r in irows if isinstance(r, list) and len(r) > id_pos]
        except ValueError:
            idx_ids = []
        latest_ids = [r.get("id") for r in rows]
        ch.append(C.from_bool("coherence.index_ids", "coherence",
                              index.get("count") == len(irows) == n and idx_ids == latest_ids,
                              "index.json: count e id allineati a latest.json (%d)" % n,
                              "index.json incoerente: count=%r len=%d vs latest=%d" % (index.get("count"), len(irows), n),
                              index_count=index.get("count"), index_rows=len(irows)))
        ch.append(check_equal("coherence.index_generated_at",
                              {"latest": latest.get("generated_at"), "index": index.get("generated_at")},
                              label="latest <-> index generated_at"))
    if daily is not None:
        daily_n = len(daily.get("stations") or {})
        ch.append(C.from_bool("coherence.daily_summary", "coherence",
                              daily.get("count") == daily_n and daily_n <= n,
                              "daily_summary: count=%r == %d stazioni con dati giornalieri (su %d)" % (daily.get("count"), daily_n, n),
                              "daily_summary incoerente: count=%r len=%d latest=%d" % (daily.get("count"), daily_n, n)))
        ch.append(check_freshness("freshness.daily_summary", ctx.now, daily.get("generated_at"), 35.0, "daily_summary.generated_at"))
    qc_fields = {k: counts.get(k) for k in ("temp_points_qc_rejected", "rh_points_qc_rejected",
                                            "dew_points_qc_rejected", "rain_points_qc_rejected",
                                            "wind_points_qc_rejected", "values_out_of_range",
                                            "values_dropped_too_old", "stations_excluded_no_data")}
    ch.append(C.info("info.qc_counters", "completeness",
                     "filtri QC gia' attivi nelle centraline (conteggi dal file)", **qc_fields))
    est_1h = sum(1 for r in rows if isinstance(r.get("gust_est_1h_ms"), (int, float)))
    est_3h = sum(1 for r in rows if isinstance(r.get("gust_est_3h_ms"), (int, float)))
    markers: list[str] = []
    if est_1h or est_3h:
        markers.append(
            "raffica stimata dichiarata (gust_est_1h_ms=%d stazioni, gust_est_3h_ms=%d): e' una stima/lower bound, non una raffica misurata; il campo misurato gust_max_* resta separato" % (est_1h, est_3h)
        )
    ch.append(C.info("info.derived_fallback", "fallback",
                     "campi derivati/stimati dichiarati: %d stazioni con raffica stimata" % est_1h,
                     gust_est_1h=est_1h, gust_est_3h=est_3h))
    lim.append("MeteoHub non espone visibilita', cloud_cover e pressione MSL: campi omessi e dichiarati in omitted_fields; station_pressure_hPa e' pressione di stazione (non MSL).")
    lim.append("temperature_2m e' l'ultimo campione ACCETTATO dopo il gate QC (range + rate 6 degC/h), non necessariamente l'ultimo arrivato.")
    return {"checks": ch, "last_data_utc": to_utc_iso(latest.get("generated_at")),
            "age_min": age_minutes(ctx.now, latest.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 4. Neve METAR/SPECI
# ---------------------------------------------------------------------------
def eval_snow_metar(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    doc = _load(ctx, "data/latest/snow_metar.json", ch)
    if doc is None:
        return {"checks": ch}
    ch.append(check_schema("schema.snow_metar", doc, "meteorisk.snow_metar/1"))
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 45.0, "snow_metar.generated_at"))
    total = doc.get("stations_total")
    fresh = doc.get("stations_fresh")
    snow = doc.get("stations_snow")
    pure = doc.get("stations_pure")
    mixed = doc.get("stations_mixed")
    rej = doc.get("stations_rejected_qc")
    ok_ints = all(isinstance(x, int) and x >= 0 for x in (total, fresh, snow, pure, mixed, rej))
    ch.append(C.from_bool("coherence.counts", "coherence",
                          ok_ints and total >= fresh >= 0 and snow == pure + mixed and snow <= fresh,
                          "conteggi coerenti: totali=%s fresche=%s neve=%s (%s+%s) scartate_qc=%s" % (total, fresh, snow, pure, mixed, rej),
                          "conteggi incoerenti: %s" % {"total": total, "fresh": fresh, "snow": snow, "pure": pure, "mixed": mixed, "rejected": rej},
                          total=total, fresh=fresh, snow=snow, pure=pure, mixed=mixed, rejected_qc=rej))
    ch.append(C.from_bool("coherence.snow_lists", "coherence",
                          len(doc.get("stations") or []) == (snow or 0) and len(doc.get("qc_rejected") or []) == (rej or 0),
                          "liste stations/qc_rejected coerenti con i conteggi",
                          "liste incoerenti: stations=%d (snow=%s) qc_rejected=%d (rej=%s)"
                          % (len(doc.get("stations") or []), snow, len(doc.get("qc_rejected") or []), rej)))
    ch.append(check_min_count("coverage.stations", int(total or 0), 50, label="stazioni METAR totali", category="completeness"))
    lim = [
        "0 stazioni con neve NON significa assenza di neve: rete IT__ASOS rada (%s stazioni totali, %s fresche entro %s min)." % (total, fresh, doc.get("max_age_min")),
        "QC wet-bulb (Tw <= %s degC) dichiarato dal produttore; falsi positivi di pianura scartati e contati." % doc.get("qc_tw_max_c"),
    ]
    return {"checks": ch, "last_data_utc": to_utc_iso(doc.get("generated_at")),
            "age_min": age_minutes(ctx.now, doc.get("generated_at")), "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# 5. Radar DPC - motore principale
# ---------------------------------------------------------------------------
def eval_radar_engine(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    latest = _load(ctx, "data/radar/latest.json", ch)
    structures = _load(ctx, "data/radar/convective_structures.json", ch)
    tracks = _load(ctx, "data/radar/tracks.json", ch)
    storm_tracks = _load(ctx, "data/radar/storm_tracks.json", ch)
    storms = _load(ctx, "data/radar/storms.geojson", ch)
    storm_objects = _load(ctx, "data/radar/storm_objects.geojson", ch)
    if latest is None:
        return {"checks": ch}
    ch.append(C.from_bool("schema.status_ok", "schema", latest.get("status") == "ok",
                          "latest.status=ok", "latest.status=%r" % latest.get("status")))
    ch.append(check_freshness("freshness.primary", ctx.now, latest.get("generated_at"), 25.0, "latest.generated_at"))
    ch.append(check_freshness("freshness.radar_timestamp", ctx.now, latest.get("radar_timestamp"), 30.0, "latest.radar_timestamp"))
    ch.append(check_validity_not_after_generation("temporal.radar_vs_generated", latest.get("generated_at"),
                                                  latest.get("radar_timestamp"), label="radar_timestamp",
                                                  allow_future_validity=False))
    lat_min = age_minutes(ctx.now, latest.get("radar_timestamp"))
    gen_min = age_minutes(ctx.now, latest.get("generated_at"))
    if lat_min is not None and gen_min is not None:
        computed = round(lat_min - gen_min, 2)
        stored = latest.get("data_latency_minutes")
        ch.append(C.from_bool("coherence.data_latency_minutes", "coherence",
                              isinstance(stored, (int, float)) and abs(stored - computed) <= 0.25,
                              "data_latency_minutes=%.1f coerente con radar_timestamp/generated_at" % computed,
                              "data_latency_minutes=%r != calcolato %.1f" % (stored, computed),
                              stored=stored, computed=computed))
    ch.append(C.from_bool("coherence.frames_positive", "coherence",
                          isinstance(latest.get("frames_count"), int) and latest.get("frames_count") >= 1,
                          "frames_count=%s" % latest.get("frames_count"),
                          "frames_count non positivo: %r" % latest.get("frames_count")))
    if structures is not None:
        ch.append(C.from_bool("coherence.structures_same_run", "coherence",
                              structures.get("generated_at") == latest.get("generated_at")
                              and structures.get("radar_timestamp") == latest.get("radar_timestamp")
                              and structures.get("status") == latest.get("status"),
                              "convective_structures.json coerente con latest.json (stesso run)",
                              "convective_structures.json non coerente con latest.json"))
        ch.append(C.from_bool("coherence.structures_count", "coherence",
                              len(structures.get("structures") or []) == ((structures.get("summary") or {}).get("structures")),
                              "structures: lista e summary coerenti (%d)" % len(structures.get("structures") or []),
                              "structures: lista=%d summary=%r" % (len(structures.get("structures") or []), (structures.get("summary") or {}).get("structures"))))
        ch.append(C.from_bool("coherence.rotation_not_measurable", "coherence",
                              structures.get("rotation_measurable") is False and bool(structures.get("rotation_null_reason")),
                              "rotation_measurable=false con null_reason dichiarato",
                              "rotation_measurable/rotation_null_reason incoerenti"))
        lim.append("Convective structures: rotation_measurable=false (%s); SOI e' descrittore strutturale, non una probabilita' ne' una diagnosi di supercella." % structures.get("rotation_null_reason"))
    if tracks is not None and storm_tracks is not None:
        ch.append(C.from_bool("coherence.tracks_count", "coherence",
                              len(tracks.get("tracks") or []) == latest.get("tracks_count")
                              and len(storm_tracks.get("tracks") or []) == latest.get("storm_tracks_count"),
                              "tracks e storm_tracks coerenti con latest (tracks=%s, storm=%s)"
                              % (latest.get("tracks_count"), latest.get("storm_tracks_count")),
                              "tracks incoerenti con latest"))
    for name, gj in (("storms.geojson", storms), ("storm_objects.geojson", storm_objects)):
        if gj is not None:
            ch.append(C.from_bool("schema." + name, "schema", gj.get("type") == "FeatureCollection" and isinstance(gj.get("features"), list),
                                  "%s: FeatureCollection con %d feature" % (name, len(gj.get("features") or [])),
                                  "%s non e' un FeatureCollection valido" % name))
    warnings = latest.get("warnings") or []
    markers: list[str] = []
    if warnings:
        ch.append(C.info("info.radar_warnings", "coherence", "latest.warnings: %s" % "; ".join(str(w) for w in warnings[:4]),
                         n=len(warnings), warnings=warnings[:4]))
        for w in warnings:
            if "conservato" in str(w) or "skipped" in str(w):
                markers.append("latest.warnings: %s" % str(w))
    return {"checks": ch, "last_data_utc": to_utc_iso(latest.get("generated_at")),
            "age_min": age_minutes(ctx.now, latest.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 6. Disponibilita' radar OPERA (tabella siti)
# ---------------------------------------------------------------------------
def eval_radar_availability(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    doc = _load(ctx, "data/radar/radar_availability.json", ch)
    if doc is None:
        return {"checks": ch}
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 75.0, "radar_availability.generated_at"))
    counts = doc.get("counts") or {}
    n_sites = doc.get("n_sites")
    sites = doc.get("sites") or []
    total_counts = sum(v for v in counts.values() if isinstance(v, int))
    ch.append(C.from_bool("coherence.counts_sum", "coherence",
                          total_counts == n_sites == len(sites),
                          "counts sommano a n_sites=%s e len(sites)=%d" % (n_sites, len(sites)),
                          "counts=%r n_sites=%r len=%d" % (counts, n_sites, len(sites)),
                          counts=counts, n_sites=n_sites))
    missing_reason = 0
    for site in sites:
        for f in (site.get("fields") or {}).values():
            if isinstance(f, dict) and f.get("value") is None and not f.get("null_reason"):
                missing_reason += 1
    ch.append(C.from_bool("coherence.null_fields_have_reason", "coherence",
                          missing_reason == 0,
                          "tutti i campi nulli hanno null_reason",
                          "%d campi nulli senza null_reason" % missing_reason,
                          missing_reason=missing_reason))
    ch.append(C.info("info.availability_counts", "completeness",
                     "disponibilita' siti VRADH/OPERA: ok=%s partial=%s unavailable=%s (n=%s)"
                     % (counts.get("ok"), counts.get("partial"), counts.get("unavailable"), n_sites),
                     **counts))
    lim = ["Tabella di disponibilita' VRADH/OPERA, non un prodotto radar: 24 partial e 6 unavailable su 30 siti sono la fotografia della copertura, non un errore del motore."]
    return {"checks": ch, "last_data_utc": to_utc_iso(doc.get("generated_at")),
            "age_min": age_minutes(ctx.now, doc.get("generated_at")), "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# 7. Nowcast SRI e verifica operativa
# ---------------------------------------------------------------------------
def eval_nowcast(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    nowcast = _load(ctx, "data/radar/nowcast.json", ch)
    live = _load(ctx, "data/radar/nowcast_reliability_live.json", ch)
    verify = _load(ctx, "data/radar/nowcast_verification.json", ch)
    if nowcast is None:
        return {"checks": ch}
    markers: list[str] = []
    ch.append(check_schema("schema.nowcast", nowcast, "meteorisk.nowcast_field/1"))
    ch.append(check_freshness("freshness.primary", ctx.now, nowcast.get("generated_at"), 20.0, "nowcast.generated_at"))
    ch.append(check_freshness("freshness.source_slot", ctx.now, nowcast.get("source_slot"), 25.0, "nowcast.source_slot"))
    ch.append(check_validity_not_after_generation("temporal.slot_vs_generated", nowcast.get("generated_at"),
                                                  nowcast.get("source_slot"), label="source_slot",
                                                  allow_future_validity=False))
    ch.append(C.from_bool("coherence.available", "coherence",
                          nowcast.get("available") is True,
                          "nowcast.available=true (sorgente DPC_SRI)",
                          "nowcast.available=%r null_reason=%r" % (nowcast.get("available"), nowcast.get("null_reason")),
                          available=nowcast.get("available"), null_reason=nowcast.get("null_reason")))
    ch.append(C.from_bool("units.nowcast", "unit", nowcast.get("unit") == "mm/h",
                          "nowcast.unit=mm/h", "nowcast.unit=%r" % nowcast.get("unit")))
    leads = nowcast.get("leads") or []
    official = [l.get("lead_min") for l in leads if isinstance(l, dict) and l.get("official")]
    ch.append(C.from_bool("coherence.official_leads", "coherence",
                          {15, 30, 60}.issubset({int(x) for x in official if isinstance(x, (int, float))}),
                          "lead ufficiali 15/30/60 presenti",
                          "lead ufficiali mancanti: %r" % (official,),
                          n_leads=len(leads), official=sorted(official)))
    if not nowcast.get("available"):
        markers.append("nowcast.available=false: motivo %r; nessun campo sostitutivo pubblicato" % nowcast.get("null_reason"))
    if nowcast.get("motion_null_reason"):
        ch.append(C.info("info.motion_fill", "completeness",
                         "motion_null_reason=%s (pixel non riempiti: %s)" % (nowcast.get("motion_null_reason"), nowcast.get("motion_unfilled_pixels")),
                         motion_unfilled_pixels=nowcast.get("motion_unfilled_pixels")))
    if live is not None:
        ch.append(check_schema("schema.reliability_live", live, "meteorisk.nowcast_reliability_live/1"))
        ch.append(check_freshness("freshness.reliability_live", ctx.now, live.get("generated_at"), 30.0, "nowcast_reliability_live.generated_at"))
        cases = live.get("cases")
        sample_cases = (live.get("sample") or {}).get("cases")
        ch.append(C.from_bool("coherence.reliability_cases", "coherence",
                              isinstance(cases, int) and cases == sample_cases and cases > 0,
                              "nowcast_reliability_live: cases=%s == sample.cases" % cases,
                              "cases=%r sample.cases=%r" % (cases, sample_cases),
                              cases=cases))
        hz = live.get("horizons") or {}
        ch.append(C.from_bool("coherence.reliability_horizons", "coherence",
                              all(str(k) in hz for k in (15, 30, 60)),
                              "orizzonti 15/30/60 presenti in nowcast_reliability_live",
                              "orizzonti mancanti: %s" % sorted(hz.keys())))
        ch.append(C.info("info.reliability_limits", "coherence",
                         "limiti dichiarati dalla verifica operativa: %d voci" % len(live.get("limits") or []),
                         limits=live.get("limits") or []))
    if verify is not None:
        ch.append(check_freshness("freshness.verification", ctx.now, verify.get("generated_at"), 30.0, "nowcast_verification.generated_at"))
        ch.append(C.from_bool("coherence.verification_status", "coherence",
                              verify.get("status") == "ok" and isinstance(verify.get("cases_total"), int) and verify.get("cases_total") > 0,
                              "nowcast_verification: status=ok cases_total=%s" % verify.get("cases_total"),
                              "nowcast_verification: status=%r cases_total=%r" % (verify.get("status"), verify.get("cases_total"))))
    lim.append("Nowcast = campi SRI DPC stimati via optical flow; la verifica operativa confronta il nowcast con SRI osservato e non e' una validazione indipendente al suolo.")
    lim.append("lead ufficiali 15/30/60 min; gli altri lead sono sperimentali/non ufficiali (campo official nel JSON).")
    return {"checks": ch, "last_data_utc": to_utc_iso(nowcast.get("generated_at")),
            "age_min": age_minutes(ctx.now, nowcast.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 8. Accumulo SRT1 + validazione vs centraline
# ---------------------------------------------------------------------------
def eval_accumulation(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    acc = _load(ctx, "data/radar/accumulation.json", ch)
    val = _load(ctx, "data/radar/accumulation_validation.json", ch)
    if acc is None:
        return {"checks": ch}
    markers: list[str] = []
    ch.append(C.from_bool("schema.accumulation_status", "schema", acc.get("status") == "ok",
                          "accumulation.status=ok", "accumulation.status=%r" % acc.get("status")))
    ch.append(check_freshness("freshness.primary", ctx.now, acc.get("generated_at"), 25.0, "accumulation.generated_at"))
    fetch = acc.get("fetch") or {}
    slot = fetch.get("valid_time") or fetch.get("actual_slot")
    ch.append(check_freshness("freshness.valid_time", ctx.now, slot, 30.0, "accumulation.valid_time"))
    ch.append(C.from_bool("coherence.slot_allineato", "coherence",
                          fetch.get("requested_slot") == fetch.get("actual_slot") == slot,
                          "slot richiesto == usato == %s" % slot,
                          "slot non allineato: requested=%r actual=%r" % (fetch.get("requested_slot"), fetch.get("actual_slot"))))
    fb_steps = fetch.get("fallback_steps")
    if fb_steps:
        markers.append("accumulation.fetch.fallback_steps=%s (slot precedente usato dal produttore, dichiarato in tried_slots)" % fb_steps)
    product = acc.get("product") or {}
    grid = product.get("grid") or {}
    ch.append(C.from_bool("coherence.grid_and_units", "coherence",
                          product.get("units") == "mm" and grid.get("width") == 1200 and grid.get("height") == 1400
                          and len(grid.get("transform") or []) == 6,
                          "griglia 1200x1400, unita' mm, transform 6 valori",
                          "griglia/unità inattese: units=%r %sx%s" % (product.get("units"), grid.get("width"), grid.get("height"))))
    ch.append(C.from_bool("coherence.slots", "coherence",
                          acc.get("slots_published") == len(acc.get("slots") or []) == 1,
                          "1 slot pubblicato", "slots_published=%r len=%d" % (acc.get("slots_published"), len(acc.get("slots") or []))))
    if val is not None:
        metrics = val.get("metrics") or {}
        ch.append(C.from_bool("coherence.validation_same_slot", "coherence",
                              val.get("valid_time") == slot and val.get("generated_at") == acc.get("generated_at"),
                              "accumulation_validation.json stesso slot e stesso run",
                              "accumulation_validation.json slot/run diversi"))
        n = metrics.get("n")
        ch.append(C.from_bool("coherence.validation_sample", "coherence",
                              isinstance(n, int) and n > 0,
                              "validazione SRT1 vs centraline: n=%s coppie" % n,
                              "validazione SRT1 vs centraline: n=%r" % n, n=n))
    lim = ["SRT1 e' una cumulata radar DPC (stima) integrata con rete a terra; la validazione interna confronta 200 stazioni campionate, non e' validazione indipendente."]
    return {"checks": ch, "last_data_utc": to_utc_iso(acc.get("generated_at")),
            "age_min": age_minutes(ctx.now, acc.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 9. Prodotti derivati radar: pioggia intensa e neve stimata
# ---------------------------------------------------------------------------
def eval_radar_derived(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    markers: list[str] = []
    rain = _load(ctx, "data/radar/rain_intense.json", ch)
    snow = _load(ctx, "data/radar/snow_est.json", ch)
    if rain is None:
        return {"checks": ch}
    ch.append(check_schema("schema.rain_intense", rain, "meteorisk.rain_intense/1"))
    ch.append(check_freshness("freshness.primary", ctx.now, rain.get("generated_at"), 25.0, "rain_intense.generated_at"))
    ch.append(check_freshness("freshness.rain_slot", ctx.now, rain.get("slot_iso"), 30.0, "rain_intense.slot_iso"))
    ch.append(C.from_bool("units.rain_intense", "unit",
                          rain.get("unit") == "mm/h" and rain.get("threshold_mmh") == 30.0,
                          "rain_intense: unita' mm/h, soglia 30 mm/h", "rain_intense: unita'/soglia inattese"))
    events = rain.get("events") or []
    ch.append(C.from_bool("coherence.rain_events_count", "coherence",
                          rain.get("count") == len(events),
                          "rain_intense: count == len(events) == %d" % len(events),
                          "rain_intense: count=%r len(events)=%d" % (rain.get("count"), len(events))))
    if events:
        ch.append(check_coordinates("spatial.rain_events", events, bbox=ITALY_BBOX, id_key=None, label="eventi pioggia intensa"))
    src = rain.get("fetch_source")
    if src and "fallback" in str(src):
        markers.append("rain_intense.fetch_source=%s: frame radar ottenuti via fallback dichiarato" % src)
    ch.append(C.info("info.rain_fetch_source", "fallback", "rain_intense.fetch_source=%r" % src, fetch_source=src))
    if snow is not None:
        ch.append(check_schema("schema.snow_est", snow, "meteorisk.snow_estimate/1"))
        ch.append(check_freshness("freshness.snow_generated", ctx.now, snow.get("generated_at"), 25.0, "snow_est.generated_at"))
        ch.append(check_freshness("freshness.snow_radar_slot", ctx.now, snow.get("radar_slot_iso"), 30.0, "snow_est.radar_slot_iso"))
        ch.append(check_freshness("freshness.snow_temp_slot", ctx.now, snow.get("temp_slot_iso"), 90.0, "snow_est.temp_slot_iso"))
        th = snow.get("thresholds") or {}
        ch.append(C.from_bool("units.snow_est", "unit",
                              th.get("sri_unit") == "mm/h" and th.get("sri_min_mmh") == 0.1,
                              "snow_est: SRI in mm/h, soglia 0.1 mm/h", "snow_est: unita'/soglia inattese: %r" % (th,)))
        counts = snow.get("counts") or {}
        tp = counts.get("total_pixels") or 0
        pp = counts.get("precip_pixels") or 0
        sp = counts.get("snow_pixels") or 0
        mp = counts.get("mixed_pixels") or 0
        ch.append(C.from_bool("coherence.snow_counts", "coherence",
                              sp + mp <= pp <= tp,
                              "snow_est counts coerenti: neve=%d mista=%d <= precipitazione=%d <= totale=%d" % (sp, mp, pp, tp),
                              "snow_est counts incoerenti: %r" % (counts,)))
        temp_src = (snow.get("sources") or {}).get("temperature") or {}
        if temp_src.get("semantics_confirmed") is False:
            ch.append(C.info("info.temp_semantics_unconfirmed", "coherence",
                             "snow_est: semantica TEMP DPC (~2 km) non confermata dalla documentazione (semantics_confirmed=false), dichiarato nel file",
                             semantics_confirmed=False))
            lim.append("snow_est usa TEMP DPC (~2 km) con semantica NON confermata (0=riempimento/mare, -99999=nodata): e' una STIMA, non osservazione.")
        ch.append(C.from_bool("coherence.snow_image", "coherence",
                              (snow.get("image") or {}).get("available") is True and (snow.get("image") or {}).get("file") == "snow_est.webp",
                              "snow_est.image.available=true (snow_est.webp)", "snow_est.image non disponibile"))
    lim.append("rain_intense e snow_est sono STIME (etichetta e disclaimer nel file), non osservazioni; la soglia 30 mm/h e' una scelta ingegneristica non calibrata.")
    return {"checks": ch, "last_data_utc": to_utc_iso(rain.get("generated_at")),
            "age_min": age_minutes(ctx.now, rain.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 10. Satellite (manifest dal branch orphan satellite-cache)
# ---------------------------------------------------------------------------
def _slot_iso(raw: str) -> str | None:
    """'2026-12-29T22-15-00Z' -> '2026-12-29T22:15:00Z'."""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if "T" not in text:
        return None
    date_part, rest = text.split("T", 1)
    rest = rest.rstrip("Z").replace("-", ":")
    return "%sT%sZ" % (date_part, rest)


def eval_satellite(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = [
        "I frame satellite vivono sul branch orphan satellite-cache (7 sorgenti x 25 slot). Questo audit valuta il manifest scaricato dal branch; in un checkout solo-main la sorgente resta NOT_COLLECTED.",
    ]
    path = ctx.satellite_manifest
    if not path:
        ch.append(C.info("availability.not_collected", "schema",
                         "manifest satellite-cache non fornito: sorgente non valutata in questo snapshot"))
        return {"checks": ch, "status_hint": C.SOURCE_NOT_COLLECTED, "fallback_markers": [], "limitations": lim}
    if not os.path.isfile(path):
        ch.append(C.failed("json.satellite_manifest", "schema", "manifest satellite non trovato: %s" % path))
        return {"checks": ch, "fallback_markers": [], "limitations": lim}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except Exception as exc:
        ch.append(C.failed("json.satellite_manifest", "schema", "manifest satellite non leggibile: %s" % exc))
        return {"checks": ch, "fallback_markers": [], "limitations": lim}
    file_entry = ctx.file_info(path, external_label="satellite-cache:satellite/manifest.json")
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 25.0, "satellite.generated_at"))
    sources = doc.get("sources") or {}
    latest_slot_raw = doc.get("slot")
    latest_slot_iso = _slot_iso(latest_slot_raw)
    ch.append(C.from_bool("schema.manifest_slot", "schema", latest_slot_iso is not None,
                          "manifest.slot=%s" % latest_slot_iso,
                          "manifest.slot non interpretabile: %r" % latest_slot_raw))
    if latest_slot_iso:
        ch.append(check_freshness("freshness.slot", ctx.now, latest_slot_iso, 35.0, "satellite.slot"))
    ch.append(C.from_bool("coherence.sources_count", "schema",
                          len(sources) >= 6,
                          "manifest: %d sorgenti (%s)" % (len(sources), ", ".join(sorted(sources))),
                          "manifest: solo %d sorgenti" % len(sources),
                          sources=sorted(sources)))
    count_bad: list[str] = []
    all_slots_ok = True
    iso_first_last = {}
    for name, slots in sorted(sources.items()):
        slots = slots or []
        if len(slots) != 25:
            count_bad.append("%s:%d" % (name, len(slots)))
        iso = [_slot_iso(x) for x in slots]
        if any(x is None for x in iso) or not slots:
            all_slots_ok = False
            continue
        if _slot_iso(slots[-1]) != latest_slot_iso:
            all_slots_ok = False
        iso_first_last[name] = (iso[0], iso[-1])
        # controlla passo/gap per questa sorgente
        res = check_timestamp_list("slots." + name, iso, expected_step_s=300.0, tolerance_s=1.0,
                                   max_gap_factor=1.05, label="satellite." + name)
        if res.status != C.CHECK_PASS:
            ch.append(res)
    ch.append(C.from_bool("coherence.slots_25", "completeness", not count_bad,
                          "tutte le %d sorgenti hanno 25 slot" % len(sources) if sources else "nessuna sorgente",
                          "finestre non da 25 slot: %s" % ", ".join(count_bad[:6]),
                          sources=len(sources), offenders=count_bad[:6]))
    ch.append(C.from_bool("coherence.slot_allineato", "coherence",
                          all_slots_ok and bool(iso_first_last),
                          "tutte le sorgenti terminano con manifest.slot=%s" % latest_slot_iso,
                          "slot finale non allineato a manifest.slot su almeno una sorgente"))
    afa_meta = doc.get("afa_meta") or {}
    afa_vals = [v for v in afa_meta.values() if isinstance(v, dict)]
    if afa_vals:
        active = sum(int(v.get("active_pixels") or 0) for v in afa_vals)
        signal = sum(1 for v in afa_vals if v.get("has_signal"))
        served_null = sum(1 for v in afa_vals if not v.get("served_iso"))
        distinct_sha = len({v.get("sha256") for v in afa_vals})
        identical = distinct_sha == 1 and len(afa_vals) > 1
        metrics = {"frames": len(afa_vals), "active_pixels_total": active, "has_signal_frames": signal,
                   "served_iso_null": served_null, "distinct_sha256": distinct_sha}
        if signal == 0 and identical:
            ch.append(C.warned("afa.no_signal_identical_frames", "physical",
                               "AFA: %d/%d frame identici, 0 pixel attivi, 0 con segnale, served_iso nullo su %d: possibile assenza fulmini o risposta WMS vuota, da verificare"
                               % (len(afa_vals), len(afa_vals), served_null), **metrics))
            lim.append("AFA (fulmini) nell'ultima finestra: 25/25 frame identici (sha256 unico, 2368 byte, active_pixels=0, has_signal=false, served_iso=null). Non e' possibile distinguere assenza di fulmini da risposta vuota del WMS dal solo manifest: segnalato WARN.")
        elif signal == 0:
            ch.append(C.info("afa.no_signal", "physical", "AFA: nessun frame con segnale", **metrics))
    last_data = doc.get("generated_at")
    return {"checks": ch, "last_data_utc": to_utc_iso(last_data), "age_min": age_minutes(ctx.now, last_data),
            "fallback_markers": [], "limitations": lim, "external_files": [file_entry],
            "extra": {"manifest_slot": latest_slot_iso, "branch_ref": ctx.satellite_ref,
                      "branch_note": "manifest scaricato da satellite-cache; il branch non e' nello snapshot main"}}


# ---------------------------------------------------------------------------
# 11. Mare Open-Meteo
# ---------------------------------------------------------------------------
MARINE_UNITS = {
    "hs": "m", "hdir": "deg", "hp": "s", "wwh": "m", "wwdir": "deg", "wwp": "s",
    "swh": "m", "swdir": "deg", "swp": "s", "sst": "C",
    "sl": "m (rispetto al livello medio globale del mare)",
}
MARINE_PHYS = {
    "hs": ("m", 0.0, 20.0, None, 8.0), "hdir": ("deg", 0.0, 360.0, None, None),
    "hp": ("s", 0.0, 30.0, None, None), "wwh": ("m", 0.0, 20.0, None, 8.0),
    "wwdir": ("deg", 0.0, 360.0, None, None), "wwp": ("s", 0.0, 30.0, None, None),
    "swh": ("m", 0.0, 20.0, None, 8.0), "swdir": ("deg", 0.0, 360.0, None, None),
    "swp": ("s", 0.0, 30.0, None, None), "sst": ("degC", -2.0, 40.0, -1.0, 32.0),
    "sl": ("m", -10.0, 10.0, None, None),
}


def eval_marine(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    marine = _load(ctx, "data/latest/marine.json", ch)
    summary = _load(ctx, "data/latest/marine_summary.json", ch)
    points_doc = _load(ctx, "data/latest/marine_points.json", ch)
    if marine is None:
        return {"checks": ch}
    ch.append(check_schema("schema.marine", marine, "meteorisk.marine/1"))
    ch.append(check_freshness("freshness.primary", ctx.now, marine.get("generated_at"), 420.0, "marine.generated_at"))
    ch.append(check_units("units.marine", marine.get("units"), MARINE_UNITS))
    pts = marine.get("points") or []
    zones = marine.get("zones") or []
    ch.append(C.from_bool("coherence.counts", "coherence",
                          len(pts) == 64 and len(zones) == 12 and marine.get("hours") == 168,
                          "marine: 64 punti, 12 zone, 168 ore",
                          "marine: punti=%d zone=%d ore=%r" % (len(pts), len(zones), marine.get("hours"))))
    coords = [{"id": p.get("id"), "lat": p.get("lat"), "lon": p.get("lon")} for p in pts]
    ch.append(check_coordinates("spatial.marine", coords, bbox=(35.0, 6.0, 47.0, 20.0), id_key="id", label="punti marini"))
    ch.append(check_values("physical.offset_km", [p.get("offset_km") for p in pts], unit="km", lo=0.0, hi=15.0,
                           label="offset cella modello (gate produttore <=15 km)"))
    t_start = parse_timestamp(marine.get("time_start"))
    t_end = parse_timestamp(marine.get("time_end"))
    span_ok = bool(t_start and t_end and abs((t_end - t_start).total_seconds() - (168 - 1) * 3600.0) <= 1.0)
    ch.append(C.from_bool("temporal.span_168h", "temporal", span_ok,
                          "time_start -> time_end = 167 h (168 ore orarie)",
                          "intervallo temporale incoerente con 168 ore"))
    field_arrays: dict[str, list] = {k: [] for k in MARINE_UNITS}
    null_cells = 0
    cells = 0
    len_bad: list[str] = []
    for p in pts:
        for key in MARINE_UNITS:
            arr = p.get(key)
            if not isinstance(arr, list):
                len_bad.append("%s:%s" % (p.get("id"), key))
                continue
            if len(arr) != 168:
                len_bad.append("%s:%s:%d" % (p.get("id"), key, len(arr)))
            for v in arr:
                cells += 1
                if v is None:
                    null_cells += 1
                elif isinstance(v, (int, float)):
                    field_arrays[key].append(v)
    ch.append(C.from_bool("coherence.marine_series", "coherence",
                          not len_bad and null_cells == 0,
                          "marine: 64 punti x 11 variabili x 168 ore, nessun nullo",
                          "marine: %d serie anomale, %d celle nulle" % (len(len_bad), null_cells),
                          cells=cells, null_cells=null_cells, offenders=len_bad[:5]))
    for key, (unit, lo, hi, elo, ehi) in MARINE_PHYS.items():
        if field_arrays[key]:
            ch.append(check_values("physical." + key, field_arrays[key], unit=unit, lo=lo, hi=hi,
                                   extreme_lo=elo, extreme_hi=ehi, label="marine." + key))
    if summary is not None:
        sc = summary.get("counts") or {}
        z_events = sum(z.get("n_events", 0) for z in (summary.get("zones") or []) if isinstance(z, dict))
        ch.append(check_equal("coherence.marine_generated_at",
                              {"marine": marine.get("generated_at"), "summary": summary.get("generated_at")},
                              label="marine <-> marine_summary generated_at"))
        ch.append(C.from_bool("coherence.summary_counts", "coherence",
                              sc.get("total") == len(summary.get("events") or []) == z_events,
                              "marine_summary: counts.total == eventi == somma n_events zone (%s)" % sc.get("total"),
                              "marine_summary: counts.total=%r eventi=%d somma_zone=%d" % (sc.get("total"), len(summary.get("events") or []), z_events),
                              counts=sc))
    if points_doc is not None:
        ch.append(C.from_bool("coherence.marine_points", "coherence",
                              points_doc.get("point_count") == len(points_doc.get("points") or []) == 64
                              and (points_doc.get("units") or {}) == marine.get("units"),
                              "marine_points.json: 64 punti, stesse unita'",
                              "marine_points.json incoerente: point_count=%r len=%d" % (points_doc.get("point_count"), len(points_doc.get("points") or []))))
        ch.append(check_equal("coherence.marine_points_generated_at",
                              {"marine": marine.get("generated_at"), "marine_points": points_doc.get("generated_at")},
                              label="marine <-> marine_points generated_at"))
    lim.append("marine.json e' una stima da modello (Open-Meteo Marine best_match, MFWAM/SMOC), non un'osservazione; soglie mareggiata/forte/estremo = regola ingegneristica dichiarata, non allerta.")
    lim.append("La finestra e' 168 h; la pagina /mare/ usa anche layer WMS MeteoHub (marine_map.json) con orizzonte ~2-4 giorni.")
    return {"checks": ch, "last_data_utc": to_utc_iso(marine.get("generated_at")),
            "age_min": age_minutes(ctx.now, marine.get("generated_at")),
            "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# 12. Mare - manifest WMS MeteoHub
# ---------------------------------------------------------------------------
def eval_marine_map(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    markers: list[str] = []
    doc = _load(ctx, "data/latest/marine_map.json", ch)
    layers_doc = _load(ctx, "data/latest/marine_layers.json", ch)
    if doc is None:
        return {"checks": ch}
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 420.0, "marine_map.generated_at"))
    layers = doc.get("layers") or []
    ch.append(C.from_bool("coherence.layers_count", "coherence",
                          len(layers) == 5,
                          "marine_map: 5 layer WMS",
                          "marine_map: %d layer invece di 5" % len(layers)))
    status = doc.get("status") or {}
    not_ready: list[str] = []
    for group, st in status.items():
        if not isinstance(st, dict):
            continue
        if st.get("status") != "ready":
            not_ready.append("%s:%s" % (group, st.get("status")))
        for fname, fst in (st.get("forcings") or {}).items():
            if isinstance(fst, dict) and fst.get("status") != "ready":
                not_ready.append("%s.%s:%s" % (group, fname, fst.get("status")))
    if not_ready:
        markers.append("marine_map status non ready: %s" % ", ".join(not_ready))
    ch.append(C.from_bool("coherence.status_ready", "coherence", not not_ready,
                          "tutti i gruppi WMS (ww3, shyfem e forcing) sono ready",
                          "gruppi WMS non ready: %s" % ", ".join(not_ready)))
    expected_units = {
        "ww3_hs": "m", "ww3_t01": "s", "shyfem_bolam_wl": "m",
        "shyfem_ecmwf_wl": "m", "shyfem_icon_wl": "m",
    }
    u = {l.get("id"): l.get("unit") for l in layers if isinstance(l, dict)}
    ch.append(check_units("units.marine_map", u, expected_units, label="marine_map.layers.unit"))
    for layer in layers:
        lid = layer.get("id")
        times = layer.get("times") or []
        ch.append(check_timestamp_list("temporal.layer." + str(lid), times, expected_step_s=3600.0,
                                       tolerance_s=1.0, max_gap_factor=1.05, label="marine_map.%s.times" % lid))
    if layers_doc is not None:
        ch.append(check_freshness("freshness.layers", ctx.now, layers_doc.get("generated_at"), 420.0, "marine_layers.generated_at"))
        lrs = layers_doc.get("layers") or []
        steps_total = sum(len(l.get("steps") or []) for l in lrs if isinstance(l, dict))
        ch.append(C.from_bool("coherence.layers_steps", "coherence",
                              layers_doc.get("total_steps") == steps_total and steps_total > 0,
                              "marine_layers: total_steps=%s == somma step (%d)" % (layers_doc.get("total_steps"), steps_total),
                              "marine_layers: total_steps=%r somma=%d" % (layers_doc.get("total_steps"), steps_total)))
        lstatus = layers_doc.get("status") or {}
        bad = [g for g in ("ww3", "shyfem") if not (isinstance(lstatus.get(g), dict) and lstatus[g].get("status") == "ready")]
        ch.append(C.from_bool("coherence.layers_status", "coherence", not bad,
                              "marine_layers: gruppi ww3 e shyfem ready", "marine_layers: gruppi non ready: %s" % bad))
    lim = ["MeteoHub WMS (WW3 MEDITA, SHYFEM) e' una previsione modello; il manifest marine_map.json e' aggiornato 'best effort' (continue-on-error): se la sorgente fallisce resta l'ultimo manifest valido senza flag di fallback, l'eta' e' l'unico indicatore."]
    return {"checks": ch, "last_data_utc": to_utc_iso(doc.get("generated_at")),
            "age_min": age_minutes(ctx.now, doc.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 13. Criticita' idrogeologica DPC
# ---------------------------------------------------------------------------
def eval_hydro(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    markers: list[str] = []
    doc = _load(ctx, "data/hydro/criticality.json", ch)
    if doc is None:
        return {"checks": ch}
    ch.append(check_schema("schema.hydro", doc, "meteorisk.hydro.criticality/2"))
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 1500.0, "criticality.generated_at"))
    stale = doc.get("stale")
    if stale:
        markers.append("criticality.stale=true (%s): bollettino non del giorno, zone vuote" % doc.get("stale_reason"))
    ch.append(C.from_bool("coherence.not_stale", "coherence", stale is False,
                          "criticality.stale=false (bollettino del giorno)",
                          "criticality.stale=%r stale_reason=%r" % (stale, doc.get("stale_reason"))))
    today_rome = ctx.now.astimezone(ROME).date().isoformat()
    ch.append(C.from_bool("temporal.valid_date", "temporal",
                          doc.get("valid_date") == today_rome,
                          "valid_date=%s == oggi Europe/Rome (%s)" % (doc.get("valid_date"), today_rome),
                          "valid_date=%r != oggi Europe/Rome %s" % (doc.get("valid_date"), today_rome),
                          valid_date=doc.get("valid_date"), today_rome=today_rome))
    ch.append(C.from_bool("coherence.available_dates", "coherence",
                          doc.get("valid_date") in (doc.get("available_dates") or []),
                          "valid_date presente in available_dates",
                          "valid_date assente da available_dates"))
    zones = doc.get("zones") or []
    ch.append(check_min_count("coverage.zones", len(zones), 1, label="zone di criticita'", category="completeness"))
    lim = [
        "Criticita' PREVISTA dal DPC (bollettino ufficiale, CC BY 4.0): non e' un'allerta emessa da MeteoRisk e non sostituisce i bollettini ufficiali.",
        "valid_date e' la data locale italiana del bollettino; generated_at e' UTC. Se il produttore non trova il bollettino del giorno imposta stale=true e zones=[] (fallback dichiarato).",
    ]
    return {"checks": ch, "last_data_utc": to_utc_iso(doc.get("generated_at")),
            "age_min": age_minutes(ctx.now, doc.get("generated_at")),
            "fallback_markers": markers, "limitations": lim}


# ---------------------------------------------------------------------------
# 14. Teleconnessioni CPC e AO/NAO CDAS
# ---------------------------------------------------------------------------
def _series_check(check_id: str, raw_values: Any, label: str, *, warn_only: bool = False) -> C.CheckResult:
    """Verifica [timestamp_ms, valore] in una serie teleconnessione."""
    if not isinstance(raw_values, list) or not raw_values:
        return C.failed(check_id, "coherence", "%s: serie vuota o non lista" % label)
    bad_pairs = 0
    nonfinite = 0
    sentinel = 0
    ts: list[int] = []
    prev = None
    unsorted = 0
    invalid_ts = 0
    last_date = None
    for item in raw_values:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            bad_pairs += 1
            continue
        t_raw, v_raw = item[0], item[1]
        # Le serie teleconnessioni usano epoch in MILLISECONDI anche per gli
        # anni 1950-1973 (valori < 1e11): hint esplicito, niente euristica.
        parsed = parse_timestamp(t_raw, unit_hint="ms")
        if parsed is None:
            invalid_ts += 1
            continue
        if prev is not None and parsed < prev:
            unsorted += 1
        prev = parsed
        ts.append(t_raw)
        last_date = parsed
        if v_raw is None or isinstance(v_raw, bool) or not isinstance(v_raw, (int, float)) or not math.isfinite(float(v_raw)):
            nonfinite += 1
        elif float(v_raw) <= -99.0:
            sentinel += 1
    metrics = {"label": label, "n": len(raw_values), "bad_pairs": bad_pairs, "invalid_ts": invalid_ts,
               "unsorted": unsorted, "nonfinite": nonfinite, "missing_sentinel": sentinel}
    if last_date is not None:
        metrics["last_utc"] = last_date.strftime("%Y-%m-%dT%H:%M:%SZ")
    if bad_pairs or invalid_ts or nonfinite:
        return C.failed(check_id, "coherence", "%s: %d coppie rotte, %d ts invalidi, %d valori non finiti"
                        % (label, bad_pairs, invalid_ts, nonfinite), **metrics)
    if unsorted:
        return C.failed(check_id, "temporal", "%s: %d timestamp fuori ordine" % (label, unsorted), **metrics)
    if sentinel:
        return C.warned(check_id, "coherence", "%s: %d valori sentinella <= -99 (mancanti)" % (label, sentinel), **metrics)
    return C.passed(check_id, "coherence", "%s: %d punti ordinati, finiti" % (label, len(raw_values)), **metrics)


def eval_teleconnections(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    lim: list = []
    tele = _load(ctx, "data/climate/teleconnections.json", ch)
    ao = _load(ctx, "data/climate/ao_cdas.json", ch)
    nao = _load(ctx, "data/climate/nao_cdas.json", ch)
    if tele is None:
        return {"checks": ch}
    ch.append(check_schema("schema.teleconnections", tele, 2, field="schema_version"))
    ch.append(check_freshness("freshness.primary", ctx.now, tele.get("generated_at"), 1560.0, "teleconnections.generated_at"))
    series = tele.get("series") or []
    ch.append(C.from_bool("coherence.series_count", "coherence",
                          len(series) == 24,
                          "teleconnections: 24 serie",
                          "teleconnections: %d serie (attese 24)" % len(series)))
    partial: list[str] = []
    for item in series:
        if not isinstance(item, dict):
            continue
        sid = item.get("id") or "?"
        if item.get("source_status") and item.get("source_status") != "current":
            partial.append("%s:%s" % (sid, item.get("source_status")))
        # per le 24 serie il controllo puntuale e' aggregato sotto; qui solo struttura
    checks_details = []
    for item in series:
        if not isinstance(item, dict):
            continue
        sid = item.get("id") or "?"
        res = _series_check("series." + sid, item.get("values"), sid)
        checks_details.append(res)
    bad = [r for r in checks_details if r.status in (C.CHECK_FAIL, C.CHECK_WARN)]
    if bad:
        ch.extend(bad[:6])
        ch.append(C.failed("coherence.series_aggregate", "coherence",
                           "teleconnections: %d/%d serie con problemi" % (len(bad), len(checks_details)),
                           bad=len(bad), total=len(checks_details)))
    else:
        n_pts = sum(r.metrics.get("n", 0) for r in checks_details)
        ch.append(C.passed("coherence.series_aggregate", "coherence",
                           "teleconnections: %d/%d serie valide, %d punti totali" % (len(checks_details), len(series), n_pts),
                           series=len(checks_details), points=n_pts))
    if partial:
        ch.append(C.info("info.partial_series", "completeness",
                         "serie parziali dichiarate dalla fonte: %s" % ", ".join(partial), partial=partial))
        lim.append("Serie mensili parziali per dichiarazione della fonte (ultimi mesi -99.9): %s. Nessun valore interpolato." % ", ".join(partial))
    for name, doc in (("ao_cdas", ao), ("nao_cdas", nao)):
        if doc is None:
            continue
        ch.append(check_schema("schema." + name, doc, 1, field="schema_version"))
        ch.append(C.from_bool("coherence.%s_status" % name, "coherence",
                              doc.get("status") == "ok" and doc.get("is_forecast") is False,
                              "%s: status=ok, is_forecast=false" % name,
                              "%s: status=%r is_forecast=%r" % (name, doc.get("status"), doc.get("is_forecast"))))
        ch.append(check_freshness("freshness." + name, ctx.now, doc.get("generated_at"), 1560.0, name + ".generated_at"))
        res = _series_check("series." + name, doc.get("series"), name)
        ch.append(res)
        last_obs = doc.get("last_observation_date")
        last_series = res.metrics.get("last_utc")
        ch.append(C.from_bool("coherence.%s_last_date" % name, "coherence",
                              bool(last_obs) and bool(last_series) and last_series.startswith(str(last_obs)),
                              "%s: last_observation_date=%s coerente con l'ultima serie" % (name, last_obs),
                              "%s: last_observation_date=%r vs serie %r" % (name, last_obs, last_series)))
        if last_series:
            ch.append(check_max_lag("temporal.%s_observation_lag" % name, ctx.now,
                                    last_series + "T00:00:00Z" if len(last_series) == 10 else last_series,
                                    96.0, "%s ultima osservazione" % name))
    lim.append("AO/NAO CDAS: serie OSSERVATE NOAA CPC (non previsione); l'ultima osservazione pubblicata dalla fonte puo' essere indietro di 1-3 giorni (limite 96 h, WARN oltre).")
    return {"checks": ch, "last_data_utc": to_utc_iso(tele.get("generated_at")),
            "age_min": age_minutes(ctx.now, tele.get("generated_at")),
            "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# 15. Fenomeni (eventi/badge) - no-op guard
# ---------------------------------------------------------------------------
def eval_phenomena(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    events = _load(ctx, "data/phenomena/events.json", ch)
    badges = _load(ctx, "data/phenomena/badges.json", ch)
    if events is None:
        return {"checks": ch}
    # G6: heartbeat separato scritto a ogni run (anche no-op).
    hb, _hb_err = ctx.load("data/phenomena/heartbeat.json")
    hb_ok = isinstance(hb, dict) and parse_timestamp(hb.get("run_at")) is not None
    if hb_ok:
        ch.append(check_freshness("freshness.heartbeat", ctx.now, hb.get("run_at"),
                                  60.0, "phenomena.heartbeat.run_at"))
        ch.append(C.from_bool("coherence.heartbeat_schema", "coherence",
                              hb.get("schema") == "meteorisk.phenomena_heartbeat/1",
                              "heartbeat schema ok (run_at=%s)" % hb.get("run_at"),
                              "heartbeat schema inatteso: %r" % hb.get("schema")))
        ch.append(C.info("info.heartbeat_run", "temporal",
                         "heartbeat run_at=%s radar_timestamp=%s degraded=%s events=%s active=%s"
                         % (hb.get("run_at"), hb.get("radar_timestamp"), hb.get("degraded"),
                            hb.get("events"), hb.get("active")),
                         degraded=bool(hb.get("degraded")), events=hb.get("events"),
                         active=hb.get("active")))
    else:
        ch.append(C.not_applicable(
            "freshness.heartbeat", "temporal",
            "heartbeat.json assente: freschezza operativa non misurabile (events/badges protetti dal no-op guard)",
            generated_at=events.get("generated_at"),
        ))
    ev = events.get("events") or []
    bd = (badges or {}).get("badges") or []
    ch.append(C.from_bool("coherence.events_list", "coherence", isinstance(ev, list),
                          "events.json: lista eventi (%d)" % len(ev), "events.json: events non lista"))
    if badges is not None:
        ch.append(C.from_bool("coherence.badges_list", "coherence", isinstance(bd, list),
                              "badges.json: lista badge (%d)" % len(bd), "badges.json: badges non lista"))
        ch.append(check_equal("coherence.generated_at",
                              {"events": events.get("generated_at"), "badges": badges.get("generated_at")},
                              label="events <-> badges generated_at"))
        rt = badges.get("radar_timestamp")
        ch.append(C.from_bool("temporal.badges_radar_timestamp", "temporal",
                              parse_timestamp(rt) is not None,
                              "badges.radar_timestamp=%s" % rt,
                              "badges.radar_timestamp non interpretabile: %r" % rt))
        radar, _ = ctx.load("data/radar/latest.json")
        if isinstance(radar, dict) and rt:
            same = radar.get("radar_timestamp") == rt
            ch.append(C.info("info.noop_upstream_timestamp", "temporal",
                             "badges.radar_timestamp=%s, radar.latest.radar_timestamp=%s (%s)"
                             % (rt, radar.get("radar_timestamp"), "stesso frame" if same else "frame precedente conservato dal no-op guard"),
                             same_frame=same))
    ch.append(C.info("info.noop_guard", "coherence",
                     "no-op guard: eventi=%d badge=%d; file conservato se il contenuto sostanziale non cambia" % (len(ev), len(bd)),
                     events=len(ev), badges=len(bd)))
    lim = [
        "No-op guard del produttore: events.json e badges.json NON vengono riscritti se il contenuto sostanziale non cambia; la freschezza operativa e' misurata da heartbeat.json (run_at), scritto a ogni run.",
        "Tier SUSPECT/CORROBORATED senza verifica esterna: tetto dichiarato del profilo; nessuna etichetta VERIFIED senza report esterni.",
    ]
    last = to_utc_iso(hb.get("run_at")) if hb_ok else to_utc_iso(events.get("generated_at"))
    return {"checks": ch, "last_data_utc": last,
            "age_min": age_minutes(ctx.now, last),
            "fallback_markers": [], "limitations": lim,
            "extra": {"noop_guard": True, "events": len(ev), "badges": len(bd),
                      "badges_radar_timestamp": (badges or {}).get("radar_timestamp"),
                      "heartbeat_run_at": hb.get("run_at") if hb_ok else None}}


# ---------------------------------------------------------------------------
# 16. Sinottica (fronti/blocchi)
# ---------------------------------------------------------------------------
def eval_synoptic(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    doc = _load(ctx, "data/radar/synoptic.json", ch)
    if doc is None:
        return {"checks": ch}
    ch.append(check_schema("schema.synoptic", doc, 1, field="schema_version"))
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 1560.0, "synoptic.generated_at"))
    grid = doc.get("grid") or {}
    ch.append(C.from_bool("coherence.grid", "coherence",
                          grid.get("nx") == 1440 and grid.get("ny") == 281 and grid.get("dx") == 0.25 and grid.get("dy") == 0.25,
                          "synoptic grid 1440x281 a 0.25 gradi",
                          "synoptic grid inattesa: %r" % (grid,)))
    valid = parse_timestamp(doc.get("valid_time"))
    run_ref = parse_timestamp(doc.get("run_reference_time"))
    ch.append(C.from_bool("temporal.valid_after_run", "temporal",
                          bool(valid and run_ref and valid >= run_ref),
                          "valid_time >= run_reference_time",
                          "valid_time precedente a run_reference_time"))
    features = doc.get("features") or []
    bad_coords = 0
    for f in features:
        if not isinstance(f, dict):
            continue
        geom = f.get("geometry")
        if isinstance(geom, list) and geom and isinstance(geom[0], (list, tuple)):
            for pt in geom:
                # synoptic.json usa coppie [lat, lon] (verificato: 60.0,
                # -172.5 per un blocco sull'Atlantico settentrionale).
                if not (isinstance(pt, (list, tuple)) and len(pt) >= 2
                        and isinstance(pt[0], (int, float)) and isinstance(pt[1], (int, float))
                        and -90.0 <= pt[0] <= 90.0 and -180.0 <= pt[1] <= 180.0):
                    bad_coords += 1
        elif geom is not None and not isinstance(geom, list):
            bad_coords += 1
    ch.append(C.from_bool("spatial.features", "spatial",
                          len(features) > 0 and bad_coords == 0,
                          "synoptic: %d feature, coordinate valide" % len(features),
                          "synoptic: %d feature, %d coordinate invalide" % (len(features), bad_coords),
                          features=len(features)))
    ch.append(C.info("info.availability", "completeness",
                     "disponibilita' sinottica: campi mancanti=%s, orizzonte esaurito=%s"
                     % ((doc.get("availability") or {}).get("fields_missing"), (doc.get("availability") or {}).get("horizon_exhausted")),
                     **(doc.get("availability") or {})))
    lim = ["Sinottica giornaliera: la classificazione fronti/blocchi e' un'analisi euristica da singolo valid_time, non validata quantitativamente (vedi limiti nel documento di prodotto)."]
    return {"checks": ch, "last_data_utc": to_utc_iso(doc.get("generated_at")),
            "age_min": age_minutes(ctx.now, doc.get("generated_at")),
            "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# 17. Risk skill (verifica operativa rischi)
# ---------------------------------------------------------------------------
def eval_risk_skill(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    doc = _load(ctx, "data/state/risk_skill.json", ch)
    if doc is None:
        return {"checks": ch}
    ch.append(check_schema("schema.risk_skill", doc, "risk-skill/1"))
    ch.append(check_freshness("freshness.primary", ctx.now, doc.get("generated_at"), 1560.0, "risk_skill.generated_at"))
    hazards = doc.get("hazards") or {}
    expected = {"cold", "hail", "heat", "rain", "snow", "thunderstorm", "wind"}
    missing = sorted(expected - set(hazards.keys()))
    ch.append(C.from_bool("coherence.hazards", "coherence",
                          not missing,
                          "risk_skill: 7 pericoli presenti (%s)" % ", ".join(sorted(hazards.keys())),
                          "risk_skill: pericoli mancanti %s" % missing,
                          hazards=sorted(hazards.keys())))
    ch.append(C.from_bool("coherence.thresholds", "coherence",
                          isinstance(doc.get("min_cases"), int) and doc.get("min_cases") > 0 and isinstance(doc.get("coverage"), dict),
                          "risk_skill: min_cases=%s, coverage presente" % doc.get("min_cases"),
                          "risk_skill: min_cases/coverage mancanti"))
    lim = ["risk_skill.json e' una verifica operativa per (giorno, fascia, provincia, pericolo); non e' una probabilita' calibrata dell'evento. min_cases dichiarato=%s." % doc.get("min_cases")]
    return {"checks": ch, "last_data_utc": to_utc_iso(doc.get("generated_at")),
            "age_min": age_minutes(ctx.now, doc.get("generated_at")),
            "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# 18. Artefatti di riferimento / statici
# ---------------------------------------------------------------------------
def eval_reference(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    docs = {}
    for rel in spec.files:
        docs[rel] = _load(ctx, rel, ch)
    rel_now = docs.get("data/radar/nowcast_reliability.json")
    if rel_now is not None:
        ch.append(check_schema("schema.nowcast_reliability", rel_now, "meteorisk.nowcast_reliability/1"))
        ch.append(C.from_bool("ref.nowcast_reliability", "coherence",
                              bool(rel_now.get("measured_on")) and rel_now.get("cases") == 24 and rel_now.get("days") == 12
                              and bool(rel_now.get("limits")),
                              "nowcast_reliability.json: measured_on=%s cases=24 days=12 limiti=%d" % (rel_now.get("measured_on"), len(rel_now.get("limits") or [])),
                              "nowcast_reliability.json incompleto"))
    coll = docs.get("data/radar/collimation.json")
    if coll is not None:
        ch.append(C.from_bool("ref.collimation", "coherence",
                              isinstance(coll.get("n_frames"), int) and coll.get("n_frames") > 0 and bool(coll.get("limits")),
                              "collimation.json: n_frames=%s, limiti=%d" % (coll.get("n_frames"), len(coll.get("limits") or [])),
                              "collimation.json incompleto"))
    ext = docs.get("data/validation/extended_summary.json")
    if ext is not None:
        ch.append(C.from_bool("ref.extended_summary", "coherence",
                              bool(ext.get("generated_at")) and isinstance(ext.get("metrics_by_case"), (dict, list))
                              and bool(ext.get("assessments")),
                              "extended_summary.json: report di validazione del %s" % ext.get("generated_at"),
                              "extended_summary.json incompleto"))
    syn = docs.get("data/syn_webp/index.json")
    if syn is not None:
        ch.append(C.from_bool("ref.syn_webp", "coherence",
                              syn.get("experimental") is True and str(syn.get("validation", "")).startswith("NONE")
                              and len(syn.get("frames") or []) == 6 and syn.get("status") == "ok",
                              "syn_webp/index.json: 6 frame, experimental=true, validazione=NONE dichiarata",
                              "syn_webp/index.json non conforme al contratto sperimentale"))
    meas = docs.get("data/syn_webp/MEASUREMENTS.json")
    if meas is not None:
        ch.append(C.from_bool("ref.syn_measures", "coherence",
                              isinstance(meas.get("records"), list) and isinstance(meas.get("totals"), dict),
                              "syn_webp/MEASUREMENTS.json: records=%d" % len(meas.get("records") or []),
                              "syn_webp/MEASUREMENTS.json incompleto"))
    ch.append(C.info("info.reference", "temporal",
                     "artefatti di riferimento/statici: nessun controllo di eta' applicato",
                     files=list(spec.files)))
    lim = [
        "Artefatti di riferimento/statici: l'eta' non e' un indicatore di guasto e non viene valutata (nessuno STALE).",
        "data/syn_webp su main e' l'input del publisher sul branch orphan fm2-syn-webp (finestra rolling pubblicata dal workflow experimental-products); non e' il feed live.",
        "nowcast_reliability.json, collimation.json e validation/extended_summary.json sono report datati di validazione/calibrazione, non feed operativi.",
    ]
    return {"checks": ch, "fallback_markers": [], "limitations": lim,
            "last_data_utc": next((to_utc_iso(d.get("generated_at")) for d in docs.values() if isinstance(d, dict) and d.get("generated_at")), None)}


# ---------------------------------------------------------------------------
# 19. Registro predizioni severe (JSONL append-only)
# ---------------------------------------------------------------------------
def eval_severe_register(ctx: Context, spec: SourceSpec) -> dict:
    ch: list = []
    rel = "data/state/severe_predictions.jsonl"
    path = ctx.abs_path(rel)
    if not os.path.isfile(path):
        return {"checks": [C.failed("json." + rel, "schema", "file mancante")]}
    n = 0
    bad = 0
    missing_ts = 0
    first_ts = None
    last_ts = None
    last_dt = None
    unsorted = 0
    prev_dt = None
    bad_samples: list[int] = []
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            n += 1
            try:
                obj = json.loads(line)
            except Exception:
                bad += 1
                if len(bad_samples) < 5:
                    bad_samples.append(lineno)
                continue
            if not isinstance(obj, dict):
                bad += 1
                continue
            ts = obj.get("ts")
            if not ts:
                missing_ts += 1
                continue
            moment = parse_timestamp(ts)
            if moment is None:
                missing_ts += 1
                continue
            if first_ts is None:
                first_ts = ts
            if prev_dt is not None and moment < prev_dt:
                unsorted += 1
            prev_dt = moment
            last_dt = moment
            last_ts = ts
    metrics = {"records": n, "bad_json_lines": bad, "missing_or_invalid_ts": missing_ts, "unsorted": unsorted}
    if bad_samples:
        metrics["bad_line_samples"] = bad_samples
    if first_ts:
        metrics["first_ts"] = first_ts
    if last_ts:
        metrics["last_ts"] = last_ts
    if bad or missing_ts or unsorted:
        ch.append(C.failed("coherence.jsonl", "coherence",
                           "severe_predictions.jsonl: %d righe rotte, %d senza ts valido, %d fuori ordine"
                           % (bad, missing_ts, unsorted), **metrics))
    else:
        span_days = round((last_dt - parse_timestamp(first_ts)).total_seconds() / 86400.0, 2) if last_dt and first_ts else None
        if span_days is not None:
            metrics["span_days"] = span_days
        ch.append(C.passed("coherence.jsonl", "coherence",
                           "severe_predictions.jsonl: %d righe JSON valide, ts ordinati, arco %.2f giorni"
                           % (n, span_days or 0), **metrics))
    if last_dt is not None:
        age_h = round((ctx.now - last_dt).total_seconds() / 3600.0, 2)
        ch.append(C.info("info.last_entry_age", "temporal",
                         "ultimo record del registro: %s (%.1f h prima dell'istante di valutazione); registro append-only popolato solo in presenza di celle/strutture, l'eta' non e' prova di guasto"
                         % (last_ts, age_h), last_ts=last_ts, age_hours=age_h))
    lim = [
        "Registro append-only delle predizioni severe (rotazione 30 giorni): l'assenza di righe recenti puo' riflettere assenza di celle/strutture nel periodo, non un guasto; nessuna etichetta di verita' e' presente.",
        "Il registro e' materiale per la futura validazione, non un risultato di validazione.",
    ]
    return {"checks": ch, "last_data_utc": to_utc_iso(last_ts),
            "age_min": age_minutes(ctx.now, last_ts), "fallback_markers": [], "limitations": lim}


# ---------------------------------------------------------------------------
# Catalogo
# ---------------------------------------------------------------------------
SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec(
        id="forecast_openmeteo",
        name="Previsioni Open-Meteo (best_match + ecmwf_ifs, 306 punti)",
        category="previsione_nwp",
        producer_workflow="update-weather-data.yml (dispatch ops_update_weather_data)",
        cadence_min=20, max_age_min=FORECAST_FRESHNESS_MAX_AGE_MIN,
        files=("data/latest/metadata.json", "data/latest/meteorisk-points.json",
               "data/latest/validation.json", "data/state/last_model_run.json"),
        time_kind="emissione (generated_at) + validita' oraria (time_base/day0)",
        realtime=True, evaluator=eval_forecast,
        fallback_policy="Se fetch o validazione falliscono, validate_dataset non pubblica e resta l'ultimo dataset valido su main; il file conserva il generated_at originale. Nessun campo 'fallback' nel JSON: l'eta' e' l'unico indicatore.",
        fallback_marker="assente (solo generated_at/checked_at)",
        limitations=(
            "Unita' non dichiarate dentro meteorisk-points.json: la convenzione Open-Meteo e' verificata dal catalogo del motore, non dal file.",
            "Le serie orarie possono contenere nulli senza null_reason (il validatore attuale controlla solo i tipi dei valori non nulli).",
        ),
    ),
    SourceSpec(
        id="derived_forecast_products",
        name="Prodotti derivati forecast (hourly_extended, simple_hourly, weekly, province)",
        category="previsione_derivata",
        producer_workflow="update-weather-data.yml (stesso ciclo del dataset base)",
        cadence_min=20, max_age_min=FORECAST_FRESHNESS_MAX_AGE_MIN,
        files=("data/latest/hourly_extended.json", "data/latest/simple_hourly.json",
               "data/latest/weekly.json", "data/latest/meteorisk-provinces.json"),
        time_kind="emissione (generated_at) + ore locali Europe/Rome",
        realtime=True, evaluator=eval_derived_forecast,
        fallback_policy="Stesso gate del dataset base: in caso di fallimento restano i file dell'ultimo ciclo valido, con il loro generated_at. Nessun flag di fallback.",
        fallback_marker="assente (solo generated_at)",
        limitations=(
            "weekly.json dichiara unavailable_fields (et0, gust giorni 4-7): campi mancanti dichiarati, non nulli.",
            "hourly_extended copre 72->167 h con 5 campi; oltre l'orizzonte reale del modello i valori sono null con null_reason.",
        ),
    ),
    SourceSpec(
        id="stations_meteohub",
        name="Centraline MeteoHub (osservazioni in tempo reale)",
        category="osservazione_stazioni",
        producer_workflow="stations.yml (schedule */10 + dispatch)",
        cadence_min=10, max_age_min=30.0,
        files=("data/stations/latest.json", "data/stations/index.json", "data/stations/daily_summary.json"),
        time_kind="osservazione (obs_time per stazione) + emissione (generated_at)",
        realtime=True, evaluator=eval_stations,
        fallback_policy="Su fetch/validazione fallita il publisher non committa e ripristina l'ultimo valido da HEAD: restano i file precedenti con il loro generated_at/obs_time. Le raffiche stimate sono in campi separati (gust_est_*) con null_reason e non sostituiscono gust_max_*.",
        fallback_marker="parziale: gust_est_* separato e dichiarato (derived_fields); nessun flag per last-known-good",
        limitations=(
            "Campi derivati/omessi dichiarati in omitted_fields/derived_fields; la temperatura pubblicata e' l'ultimo campione accettato dal gate QC.",
        ),
    ),
    SourceSpec(
        id="snow_metar",
        name="Neve in atto da METAR/SPECI (rete IEM IT__ASOS)",
        category="osservazione_metar",
        producer_workflow="stations.yml (step snapshot neve, continue-on-error)",
        cadence_min=10, max_age_min=45.0,
        files=("data/latest/snow_metar.json",),
        time_kind="emissione (generated_at) + obs_time per stazione",
        realtime=True, evaluator=eval_snow_metar,
        fallback_policy="Lo step e' continue-on-error: se IEM fallisce lo script esce 2 senza toccare il file e publish_stations salta il file; resta l'ultimo snapshot valido con il suo generated_at.",
        fallback_marker="assente (solo generated_at)",
        limitations=("Rete rada di aeroporti: 0 stazioni con neve non significa assenza di neve.",),
    ),
    SourceSpec(
        id="radar_engine_dpc",
        name="Radar DPC - motore (VMI/VIL/ETM/CAPPI, tracking, strutture)",
        category="radar",
        producer_workflow="radar-engine.yml (dispatch ops_radar_engine ogni 10 min)",
        cadence_min=10, max_age_min=25.0,
        files=("data/radar/latest.json", "data/radar/convective_structures.json",
               "data/radar/tracks.json", "data/radar/storm_tracks.json",
               "data/radar/storms.geojson", "data/radar/storm_objects.geojson"),
        time_kind="validita' radar (radar_timestamp) + emissione (generated_at)",
        realtime=True, evaluator=eval_radar_engine,
        fallback_policy="Se il fetch del volume/CAPPI fallisce il run degrada (warnings) e conserva l'ultimo volume valido; il salto volume e' dichiarato in latest.warnings ('ultimo volume valido conservato, non sovrascritto').",
        fallback_marker="parziale: latest.warnings (es. volume conservato); nessun flag per il singolo file",
        limitations=(
            "Rotazione non misurabile sul mosaico VMI 2D (nessun dato Doppler); SOI e' descrittore strutturale, non severita'.",
        ),
    ),
    SourceSpec(
        id="radar_availability_opera",
        name="Disponibilita' radar OPERA VRADH/SCAN (tabella siti)",
        category="radar",
        producer_workflow="radar-availability.yml (schedule */30)",
        cadence_min=30, max_age_min=75.0,
        files=("data/radar/radar_availability.json",),
        time_kind="emissione (generated_at)",
        realtime=True, evaluator=eval_radar_availability,
        fallback_policy="Tabella di disponibilita' calcolata da S3/ORD; campi non disponibili = null con null_reason. Se il run fallisce resta l'ultima tabella valida.",
        fallback_marker="assente",
        limitations=("24/30 siti partial e 6 unavailable sono la copertura reale misurata, non un difetto del file.",),
    ),
    SourceSpec(
        id="radar_nowcast",
        name="Nowcast SRI (campi 5-180 min) + verifica operativa",
        category="nowcast",
        producer_workflow="nowcast-frame.yml (5 min) + nowcast-verify.yml (10 min)",
        cadence_min=5, max_age_min=20.0,
        files=("data/radar/nowcast.json", "data/radar/nowcast_reliability_live.json",
               "data/radar/nowcast_verification.json"),
        time_kind="validita' slot SRI (source_slot) + emissione (generated_at)",
        realtime=True, evaluator=eval_nowcast,
        fallback_policy="Se il nowcast non e' calcolabile il campo available=false con null_reason (nessun campo sostitutivo); la verifica operativa e' un file separato con i propri limiti dichiarati.",
        fallback_marker="nowcast.available/null_reason",
        limitations=(
            "La verifica operativa confronta il nowcast con SRI osservato (stessa fonte radar), non con osservazioni indipendenti al suolo.",
        ),
    ),
    SourceSpec(
        id="radar_accumulation",
        name="Accumulo radar SRT1 1 h + validazione vs centraline",
        category="radar",
        producer_workflow="radar-engine.yml (step accumulo)",
        cadence_min=10, max_age_min=25.0,
        files=("data/radar/accumulation.json", "data/radar/accumulation_validation.json"),
        time_kind="validita' SRT1 (fetch.valid_time) + emissione (generated_at)",
        realtime=True, evaluator=eval_accumulation,
        fallback_policy="Il fetch SRT1 dichiara requested_slot/actual_slot/fallback_steps/tried_slots: un fallback allo slot precedente e' visibile in fetch.fallback_steps; la validazione interna usa al massimo 200 stazioni.",
        fallback_marker="fetch.fallback_steps / tried_slots",
        limitations=("SRT1 e' una cumulata radar DPC (stima) con integrazione a terra; la validazione interna non e' indipendente.",),
    ),
    SourceSpec(
        id="radar_derived_products",
        name="Prodotti derivati radar: pioggia intensa e neve stimata",
        category="radar",
        producer_workflow="radar-engine.yml (step rain_intense e snow_estimate)",
        cadence_min=10, max_age_min=25.0,
        files=("data/radar/rain_intense.json", "data/radar/snow_est.json", "data/radar/snow_est.webp"),
        time_kind="validita' slot SRI/TEMP + emissione (generated_at)",
        realtime=True, evaluator=eval_radar_derived,
        fallback_policy="rain_intense dichiara fetch_source (es. fetch_frames_fallback); snow_est dichiara available/null_reason e semantics_confirmed=false per TEMP DPC. Tutti i prodotti sono etichettati STIMA, non osservazione.",
        fallback_marker="rain_intense.fetch_source; snow_est.available/null_reason; semantics_confirmed",
        limitations=("rain_intense e snow_est sono stime sperimentali con soglie ingegneristiche non validate sull'Italia.",),
    ),
    SourceSpec(
        id="satellite_engine",
        name="Satellite (finestra rolling 7 sorgenti x 25 slot, branch satellite-cache)",
        category="satellite",
        producer_workflow="satellite-engine.yml (dispatch ops_satellite_engine ogni 10 min)",
        cadence_min=10, max_age_min=25.0,
        files=(),
        time_kind="validita' slot satellite (manifest.slot) + emissione (manifest.generated_at)",
        realtime=True, evaluator=eval_satellite,
        fallback_policy="I frame sono su branch orphan satellite-cache, non su main. Il motore salta gli slot WMS falliti e conserva i precedenti; un frame assente non compare nell'elenco (nessun campo di fallback per frame). AFA ha 1 GET senza retry.",
        fallback_marker="assente (slot mancanti = assenza nella lista)",
        limitations=("Senza --satellite-manifest la sorgente e' NOT_COLLECTED: il repository main non contiene i dati satellite.",),
    ),
    SourceSpec(
        id="marine_forecast",
        name="Mare - previsioni onde/venti (Open-Meteo Marine, 64 punti)",
        category="mare",
        producer_workflow="marine.yml (schedule 17 */6 + dispatch)",
        cadence_min=360, max_age_min=420.0,
        files=("data/latest/marine.json", "data/latest/marine_summary.json", "data/latest/marine_points.json"),
        time_kind="emissione (generated_at) + validita' (time_start/time_end)",
        realtime=True, evaluator=eval_marine,
        fallback_policy="fetch_marine valida con gate (HTTP 200, 64 punti, asse comune, >=95% non nulli, offset <=15 km); su errore esce 2 senza scrivere e resta l'ultimo file valido su main con il suo generated_at. Nessun flag di fallback.",
        fallback_marker="assente (solo generated_at)",
        limitations=("Stime da modello marino (best_match MFWAM/SMOC), non osservazioni.",),
    ),
    SourceSpec(
        id="marine_map_meteohub",
        name="Mare - manifest WMS MeteoHub (WW3 MEDITA, SHYFEM)",
        category="mare",
        producer_workflow="marine-map.yml (schedule 41 */6 + workflow_run + dispatch)",
        cadence_min=360, max_age_min=420.0,
        files=("data/latest/marine_map.json", "data/latest/marine_layers.json"),
        time_kind="emissione (generated_at) + elenchi TIME validi",
        realtime=True, evaluator=eval_marine_map,
        fallback_policy="Step WMS 'best effort' (continue-on-error): se MeteoHub non risponde resta l'ultimo marine_map.json valido con il suo generated_at; lo stato dei gruppi (ready) e' nel file.",
        fallback_marker="parziale: status.* (ready/non ready); nessun flag per manifest vecchio",
        limitations=("Previsione modello MeteoHub, non osservazione; orizzonte ~2-4 giorni.",),
    ),
    SourceSpec(
        id="hydro_criticality_dpc",
        name="Criticita' idrogeologica/idraulica/temporali DPC",
        category="criticita",
        producer_workflow="update-weather-data.yml (job hydro-criticality, --if-stale)",
        cadence_min=1440, max_age_min=1500.0,
        files=("data/hydro/criticality.json",),
        time_kind="validita' (valid_date locale) + emissione (generated_at UTC)",
        realtime=True, evaluator=eval_hydro,
        fallback_policy="Se il bollettino del giorno non e' disponibile il produttore imposta stale=true, stale_reason e zones=[] (fallback dichiarato nel file).",
        fallback_marker="stale / stale_reason / zones=[]",
        limitations=("Criticita' prevista dal DPC, non allerta MeteoRisk.",),
    ),
    SourceSpec(
        id="climate_teleconnections",
        name="Teleconnessioni NOAA CPC/NCEI e AO/NAO CDAS",
        category="teleconnessioni",
        producer_workflow="experimental-products.yml (schedule 30 14 * * *) + synoptic/teleconnections",
        cadence_min=1440, max_age_min=1560.0,
        files=("data/climate/teleconnections.json", "data/climate/ao_cdas.json", "data/climate/nao_cdas.json"),
        time_kind="emissione (generated_at) + ultima osservazione (last_observation_date/serie)",
        realtime=True, evaluator=eval_teleconnections,
        fallback_policy="Sorgenti con buchi/sentinel: i valori mancanti sono omessi o dichiarati (source_status, n_source_missing, null_reason) e mai interpolati. Su fonte non disponibile i builder scrivono status!=ok con null_reason e series=[].",
        fallback_marker="source_status / null_reason / n_source_missing",
        limitations=("Le serie parziali per fonte (tnh, pt) sono dichiarate; NAM 10 hPa non disponibile senza rianalisi autenticata (not_implemented).",),
    ),
    SourceSpec(
        id="phenomena_events",
        name="Fenomeni (eventi HAIL/VORTEX e badge) - no-op guard",
        category="fenomeni",
        producer_workflow="phenomena-verify.yml (dispatch ops_phenomena_verify ogni 20 min; heartbeat.json)",
        cadence_min=20, max_age_min=60.0,
        files=("data/phenomena/events.json", "data/phenomena/badges.json", "data/phenomena/heartbeat.json"),
        time_kind="heartbeat run_at (heartbeat.json) + ultima modifica di contenuto (generated_at)",
        realtime=True, evaluator=eval_phenomena,
        fallback_policy="Radar degradato -> prune e badges vuoti (nessun badge su dati incompleti); no-op guard: events/badges non riscritti se il contenuto sostanziale non cambia; heartbeat.json scritto a ogni run.",
        fallback_marker="heartbeat.json (run_at, degraded) + no-op guard su events/badges",
        noop_guard=True, stale_is_last_known_good=False,
        limitations=("Tier SUSPECT/CORROBORATED senza verifica esterna (tetto dichiarato del profilo). La freschezza operativa e' misurata da heartbeat.json (run_at); events/badges restano protetti dal no-op guard.",),
    ),
    SourceSpec(
        id="synoptic_surface",
        name="Analisi sinottica (fronti/blocchi, grid 0.25 deg)",
        category="sinottica",
        producer_workflow="synoptic.yml (schedule 23 12 * * *)",
        cadence_min=1440, max_age_min=1560.0,
        files=("data/radar/synoptic.json",),
        time_kind="emissione (generated_at) + validita' (valid_time)",
        realtime=True, evaluator=eval_synoptic,
        fallback_policy="Analisi euristica da singolo valid_time; campi mancanti e orizzonte esaurito dichiarati in availability.",
        fallback_marker="availability.fields_missing / horizon_exhausted",
        limitations=("Classificazione fronti/blocchi non validata quantitativamente.",),
    ),
    SourceSpec(
        id="risk_skill",
        name="Risk skill (verifica operativa rischi per provincia/fascia)",
        category="verifica_rischio",
        producer_workflow="risk-verification.yml (schedule 40 22 * * * + 30 6 * * *)",
        cadence_min=1440, max_age_min=1560.0,
        files=("data/state/risk_skill.json",),
        time_kind="emissione (generated_at)",
        realtime=True, evaluator=eval_risk_skill,
        fallback_policy="Skill calcolata solo con numerosita' minima dichiarata (min_cases); nessuna probabilita' calibrata.",
        fallback_marker="assente",
        limitations=("Skill di verifica operativa, non probabilita' calibrata dell'evento.",),
    ),
    SourceSpec(
        id="reference_artifacts",
        name="Artefatti di riferimento/statici (validazioni, backtest, sinottica WebP seed)",
        category="riferimento",
        producer_workflow="report manuali / synoptic / experimental-products (seed su main)",
        cadence_min=None, max_age_min=None,
        files=("data/radar/nowcast_reliability.json", "data/radar/collimation.json",
               "data/validation/extended_summary.json", "data/syn_webp/index.json",
               "data/syn_webp/MEASUREMENTS.json"),
        time_kind="data dichiarata nel report (non realtime)",
        realtime=False, evaluator=eval_reference,
        fallback_policy="Non applicabile: artefatti datati di validazione/riferimento.",
        fallback_marker="non applicabile",
        limitations=("L'eta' non e' valutata: sono report statici, non feed operativi.",),
    ),
    SourceSpec(
        id="severe_predictions_register",
        name="Registro predizioni severe (JSONL append-only, rotazione 30 giorni)",
        category="registro",
        producer_workflow="radar-engine.yml (append su data/state/severe_predictions.jsonl)",
        cadence_min=None, max_age_min=None,
        files=("data/state/severe_predictions.jsonl",),
        time_kind="ts dell'ultimo record (non realtime)",
        realtime=False, evaluator=eval_severe_register,
        fallback_policy="Append-only: righe corrotte contate e scartate dal produttore; nessun valore inventato. Nessun fallback.",
        fallback_marker="non applicabile",
        limitations=("Registro materiale per future validazioni, non un risultato di validazione ne' una verita' di terreno.",),
    ),
)

SOURCES_BY_ID = {s.id: s for s in SOURCES}


# ---------------------------------------------------------------------------
# Esecuzione e finalizzazione
# ---------------------------------------------------------------------------
def _finalize_source(ctx: Context, spec: SourceSpec, result: dict | None, missing_files: list[str] | None = None) -> dict:
    result = result or {}
    checks = list(result.get("checks") or [])
    files = [ctx.file_info(rel) for rel in spec.files]
    if result.get("external_files"):
        files.extend(result["external_files"])
    status_hint = result.get("status_hint") or spec.status_hint
    if missing_files:
        status = C.SOURCE_MISSING
        checks.insert(0, C.failed("file_presence", "schema",
                                  "file primario mancante: %s" % spec.files[0],
                                  missing=missing_files))
    else:
        status = status_hint or C.aggregate_status(checks, realtime=spec.realtime)
    check_dicts = [c.as_dict() for c in checks]
    # timestamp/age: espliciti dell'evaluator oppure dal check freshness.primary
    last_data = result.get("last_data_utc")
    age_min = result.get("age_min")
    if last_data is None or age_min is None:
        for c in checks:
            if c.id == "freshness.primary" and c.freshness and c.metrics.get("timestamp_utc"):
                last_data = last_data or c.metrics.get("timestamp_utc")
                age_min = age_min if age_min is not None else c.metrics.get("age_min")
                break
    markers = list(result.get("fallback_markers") or [])
    if spec.realtime and status == C.SOURCE_STALE and spec.stale_is_last_known_good:
        marker = "STALE: possibile last-known-good non aggiornato; il file non espone un flag di fallback"
        if marker not in markers:
            markers.append(marker)
    limitations = list(spec.limitations) + list(result.get("limitations") or [])
    extra = result.get("extra") or {}
    payload = {
        "id": spec.id,
        "name": spec.name,
        "category": spec.category,
        "status": status,
        "realtime": spec.realtime,
        "producer_workflow": spec.producer_workflow,
        "expected_cadence_min": spec.cadence_min,
        "max_age_min": spec.max_age_min,
        "time_kind": spec.time_kind,
        "last_data_utc": last_data,
        "age_min": age_min,
        "files": files,
        "check_summary": C.summarize_checks(check_dicts),
        "checks": check_dicts,
        "fallback": {
            "policy": spec.fallback_policy,
            "marker_field": spec.fallback_marker,
            "active": bool(markers),
            "markers": markers[:20],
        },
        "limitations": limitations,
    }
    if spec.noop_guard:
        payload["noop_guard"] = True
    if extra:
        payload["extra"] = extra
    return payload


def evaluate_source(ctx: Context, spec: SourceSpec) -> dict:
    if spec.files:
        primary = ctx.abs_path(spec.files[0])
        if not os.path.isfile(primary):
            return _finalize_source(ctx, spec, None, missing_files=[spec.files[0]])
    try:
        result = spec.evaluator(ctx, spec) or {}
    except Exception as exc:  # difesa: un evaluator rotto non deve fermare le altre sorgenti
        result = {"checks": [C.failed("engine.evaluator", "schema",
                                      "evaluator %s: %s: %s" % (spec.id, type(exc).__name__, str(exc)[:200]))]}
    return _finalize_source(ctx, spec, result)


def evaluate_all(ctx: Context) -> list[dict]:
    """Valuta tutte le sorgenti in modo indipendente (un errore non ferma le altre)."""
    return [evaluate_source(ctx, spec) for spec in SOURCES]


def build_status_document(ctx: Context, sources: list[dict], *, generated_at: str | None = None) -> dict:
    by_status = {name: 0 for name in C.SOURCE_STATUSES}
    checks_total = 0
    check_counts = {name: 0 for name in C.CHECK_STATUSES}
    for src in sources:
        by_status[src["status"]] = by_status.get(src["status"], 0) + 1
        for ch in src["checks"]:
            checks_total += 1
            if ch["status"] in check_counts:
                check_counts[ch["status"]] += 1
    return {
        "schema": C.STATUS_SCHEMA,
        "engine": {"name": C.ENGINE_NAME, "version": QUALITY_VERSION, "mode": "read_only_artifact_audit"},
        "generated_at": generated_at or ctx.now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evaluated_at": ctx.now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "snapshot": ctx.snapshot_meta,
        "definitions": {
            "source_status": {
                "OK": "tutti i controlli PASS/INFO/N/A; sorgente realtime",
                "DEGRADED": "nessun FAIL e almeno un WARN (valori estremi, completezza, unita' non dichiarate, ...)",
                "STALE": "nessun FAIL strutturale e almeno un FAIL di freschezza (eta' oltre max_age_min o timestamp nel futuro)",
                "INVALID": "almeno un FAIL strutturale (schema, JSON, range impossibili, coordinate, duplicati, incoerenza)",
                "MISSING": "file primario assente",
                "REFERENCE": "artefatto di riferimento/statico valido (eta' non applicabile)",
                "NOT_COLLECTED": "sorgente non presente in questo snapshot (es. satellite senza manifest esterno)",
            },
            "check_status": {
                "PASS": "controllo superato",
                "INFO": "dato informativo o limitazione dichiarata (non cambia lo stato)",
                "WARN": "anomalia da verificare, dato conservato (porta a DEGRADED)",
                "FAIL": "controllo fallito (porta a INVALID; se freshness=True e nessun altro FAIL, a STALE)",
                "N/A": "controllo non applicabile o non eseguibile",
            },
            "priority": ["MISSING/NOT_COLLECTED", "INVALID", "STALE", "DEGRADED", "REFERENCE", "OK"],
            "fallback_rule": "Un fallback attivo o un last-known-good sono esposti in fallback.active/markers e nello status STALE: non sono mai presentati come dato originale fresco. Il motore non modifica i dati.",
        },
        "summary": {
            "sources_total": len(sources),
            "by_status": by_status,
            "checks_total": checks_total,
            "checks_by_status": check_counts,
            "sources_with_fail": [s["id"] for s in sources if any(c["status"] == C.CHECK_FAIL for c in s["checks"])],
            "sources_stale": [s["id"] for s in sources if s["status"] == C.SOURCE_STALE],
            "sources_degraded": [s["id"] for s in sources if s["status"] == C.SOURCE_DEGRADED],
            "sources_invalid": [s["id"] for s in sources if s["status"] == C.SOURCE_INVALID],
            "sources_not_collected": [s["id"] for s in sources if s["status"] == C.SOURCE_NOT_COLLECTED],
            "sources_with_fallback_active": [s["id"] for s in sources if (s.get("fallback") or {}).get("active")],
        },
        "sources": sources,
    }
