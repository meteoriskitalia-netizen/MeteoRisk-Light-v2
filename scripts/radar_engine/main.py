#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — main.py (Fase 1, CLI)

Pipeline:
  fetch (findLastProductByType + downloadProduct) -> validazione GeoTIFF
  -> preprocessing (validità dato, CRS, georeferenziazione)
  -> convective cell detection (per frame)
  -> storm tracking multi-frame (Hungarian, cost combinata)
  -> preliminary scoring (Organization Score 0-100)
  -> convective structure (additivo): SOI 0-100 su celle + storm object
  -> Phase 2 (additivo): hook/struttura/ambiente/fulmini/OT -> stack severo
  -> output atomico derivati (data/radar)

FAILURE POLICY (exit codes):
  0  = ok            (almeno 1 frame valido, output scritto, status=ok)
  3  = degraded      (almeno 1 frame valido ma fetch parziale -> status=degraded)
  4  = error         (nessun frame valido / GeoTIFF corrotto / CRS non
                      interpretabile -> SOLLO latest.json con status=error,
                      storms/tracks restano intatti)

Utilizzo:
  python scripts/radar_engine/main.py [--out-dir data/radar]
                                      [--config <json>]
                                      [--product VMI]
                                      [--max-frames 6]
                                      [--keep-frames]
                                      [--history-dir <dir>]
                                      [--dry-run]
"""

import argparse
import contextlib
import datetime as _dt
import functools
import json
import math
import os
import sys
import threading
import time

# Bootstrap: consente l'esecuzione sia come `python scripts/radar_engine/main.py`
# sia come modulo package (import assoluti vs via `radar_engine`).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import radar_engine as _engine
from radar_engine import clock as clock_mod
from radar_engine import models
from radar_engine import output
from radar_engine import convective_structure as cs_mod
from radar_engine import history
from radar_engine import fetch
from radar_engine import preprocess
from radar_engine import footprint as footprint_mod
from radar_engine import detect as detect_mod
from radar_engine import tracking as track_mod
from radar_engine import cell_trends as trends_mod
from radar_engine import hrd as hrd_mod
from radar_engine import v_cold as v_cold_mod
from radar_engine.config import load_config, CONFIG

_OK = 0
_DEGRADED = 3
_ERROR = 4

# Convergenza locale: 1 grado di latitudine ~ 111.32 km (WGS84 medio).
_KM_PER_DEG_LAT = 111.32
# Prodotti DPC di struttura -> nome interno (ordine di structure_score).
_STRUCTURE_PRODUCTS = (("vil", "product_vil"), ("etm", "product_etm"),
                       ("poh", "product_poh"), ("low", "product_low"),
                       ("high", "product_high"))
# Componenti Fase 2 calcolati PER CANDIDATO (B2).
_PHASE2_COMPONENTS = ("hook", "structure", "env", "ot", "lightning")
# 2026-11-21 (capitolato: osservazione radar != contesto NWP). Soltanto i
# descrittori dell'OSSERVAZIONE entrano nella copertura della confidenza:
# `env` e' il contesto NWP PREVISTO e non puo' aumentare la confidenza del
# radar perche' "concorda". SOI/SOI_v2 restano descrittori separati e `env`
# continua a pesarci (aggregate.DEFAULT_WEIGHTS["env"] = 0.08, documentato).
_RADAR_OBSERVATION_COMPONENTS = ("hook", "structure", "ot", "lightning")


def radar_observation_coverage(candidate, observation_keys=None):
    """Copertura della confidenza sul SOLO osservato radar (guard #5, 2026-11-21).

    `env` e' il contesto NWP PREVISTO e NON e' in `observation_keys`: la sua
    presenza o assenza non puo' cambiare coverage ne' confidence. Ritorna
    (coverage 0..1, n_present, total). Funzione PURA, nessun I/O.
    """
    keys = tuple(observation_keys) if observation_keys is not None else _RADAR_OBSERVATION_COMPONENTS
    if "env" in keys:
        raise ValueError("env_is_nwp_context_not_radar_observation")
    n = sum(1 for k in keys if (candidate or {}).get(k) is not None)
    total = len(keys)
    return (n / float(total) if total else 0.0), n, total
# Campi di `aggregate_ssi_v2` pubblicati PER RECORD in `soi_v2_detail`
# (2026-11-12): sono quelli che rendono attribuibile un soi_v2 (pesi usati,
# componenti presenti/assenti/invalidi/zeri misurati, livello, status).
# Nessun ricalcolo: copia dei valori gia' prodotti da aggregate.py.
_SOI_V2_DETAIL_KEYS = (
    "weights_used", "weights_used_sum", "sum_present_weights",
    "components_present", "components_missing", "components_invalid",
    "components_zero_measured", "level", "level_thresholds", "status")


def _soi_v2_detail(v2):
    """Sottoinsieme AUDITABILE del risultato di aggregate_ssi_v2.

    `soi_v2` da solo non dice perche' un record vale 41: i pesi usati, i
    componenti esclusi e gli zeri MISURATI (hook/ot) sono in questo blocco.
    ValueError se `aggregate_ssi_v2` non ha prodotto una chiave attesa: meglio
    un warning esplicito che un dettaglio pubblicato a meta'."""
    return {k: v2[k] for k in _SOI_V2_DETAIL_KEYS}


# ---------------------------------------------------------------------------
# 2026-11-21 — CONTESTO NWP SEPARATO DALL'OSSERVAZIONE RADAR (capitolato)
# ---------------------------------------------------------------------------
# Due campi NUOVI, entrambi costruiti con severe_stack.field():
#   nwp_environment_context  = previsione/analisi NWP (mai un'osservazione)
#   radar_observed_class     = classe OSSERVATA dal radar (VMI DPC, non .om)
# Nessun campo esistente rimosso/rinominato, nessun bump di versione.
_NWP_CONTEXT_SCHEMA = "meteorisk.radar_nwp_context/1"
_NWP_CONTEXT_SOURCE = "Open-Meteo forecast/archive API (Fase 2 environment.py)"
_NWP_CONTEXT_REFERENCE = "context_schema: meteorisk.radar_nwp_context/1"
_RADAR_CLASS_SOURCE = "Radar-DPC VMI (convective_structure, Fase 1)"
_RADAR_CLASS_REFERENCE = "classe SOI osservata sulla VMI DPC: NON e' una probabilita'"


def _nwp_ctx_field(severe_stack, value, null_reason=None, **extra):
    """Sotto-campo del contesto NWP: field() con source/reference dichiarati."""
    return severe_stack.field(value, _NWP_CONTEXT_SOURCE,
                              _NWP_CONTEXT_REFERENCE,
                              null_reason=null_reason, **extra)


def _iso_to_ms(iso):
    """ISO8601 -> epoch ms (UTC). None se il valore e' assente/non parsabile."""
    if iso is None:
        return None
    raw = str(iso).strip()
    if not raw:
        return None
    norm = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = _dt.datetime.fromisoformat(norm)
    except ValueError:
        for candidate_s, fmt in ((raw[:19], "%Y-%m-%dT%H:%M:%S"),
                                 (raw[:16], "%Y-%m-%dT%H:%M"),
                                 (raw[:10], "%Y-%m-%d")):
            try:
                parsed = _dt.datetime.strptime(candidate_s, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    return int(parsed.timestamp() * 1000)


def _build_nwp_environment_context(severe_stack, detail, radar_time_iso):
    """Contesto NWP (schema .../1) con source/reference su OGNI sotto-campo.

    Cio' che il provider NON pubblica (id del modello, ciclo, lead time,
    dominio nominato) resta null con null_reason ESPLICITO: nessun valore
    inventato. Il lead non si calcola senza ciclo, quindi e' sempre null finche'
    l'API non espone l'istante di inizio del run.
    """
    if not detail:
        return severe_stack.field(
            None, _NWP_CONTEXT_SOURCE, _NWP_CONTEXT_REFERENCE,
            null_reason="nwp_environment_unavailable",
            context_schema=_NWP_CONTEXT_SCHEMA)

    env_src = str(detail.get("environment_source") or "")
    if "ERA5" in env_src:                     # replay: rianalisi dichiarata
        model = _nwp_ctx_field(severe_stack, "ERA5 (archive reanalysis)")
    else:                                     # forecast: best_match, id non noto
        model = _nwp_ctx_field(
            severe_stack, None,
            "model_id_not_published_by_provider (Open-Meteo best_match)")

    cycle = _nwp_ctx_field(severe_stack, None,
                           "cycle_not_published_by_provider")
    lead = _nwp_ctx_field(severe_stack, None,
                          "lead_time_not_derivable_without_cycle")

    valid_iso = detail.get("time_iso")
    valid = (_nwp_ctx_field(severe_stack, valid_iso) if valid_iso else
             _nwp_ctx_field(severe_stack, None, "nwp_valid_time_missing"))

    domain = _nwp_ctx_field(severe_stack, None,
                            "named_model_domain_not_published (point forecast)")

    var_keys = ("cape", "cin", "lifted_index", "temperature_2m",
                "dew_point_2m", "pressure_msl", "freezing_level_height",
                "temperature_700hPa", "temperature_500hPa",
                "geopotential_height_700hPa", "geopotential_height_500hPa",
                "scp", "stp", "ship", "srh_0_3", "ebwd_ms", "wind_profile")
    available = [k for k in var_keys if detail.get(k) is not None]
    variables = _nwp_ctx_field(
        severe_stack, available or None,
        None if available else "no_nwp_variables_available")

    nwp_ms = _iso_to_ms(valid_iso)
    radar_ms = _iso_to_ms(radar_time_iso)
    if nwp_ms is not None and radar_ms is not None:
        offset = _nwp_ctx_field(
            severe_stack, round((nwp_ms - radar_ms) / 1000.0, 3),
            radar_valid_time_iso=radar_time_iso)
    else:
        reason = ("nwp_valid_time_missing" if nwp_ms is None
                  else "radar_observation_time_missing")
        offset = _nwp_ctx_field(severe_stack, None, reason)

    value = {
        "model": model,
        "cycle": cycle,
        "valid_time": valid,
        "lead_time_s": lead,
        "domain": domain,
        "available_variables": variables,
        "radar_time_offset_s": offset,
        "position": {"lat": detail.get("lat"), "lon": detail.get("lon")},
    }
    return severe_stack.field(value, _NWP_CONTEXT_SOURCE,
                              _NWP_CONTEXT_REFERENCE,
                              context_schema=_NWP_CONTEXT_SCHEMA)


def _build_radar_observed_class(severe_stack, candidate):
    """Classe OSSERVATA dal radar (VMI DPC). Mai da .om o dal NWP."""
    level = candidate.get("level")
    if level is None:
        return severe_stack.field(
            None, _RADAR_CLASS_SOURCE, _RADAR_CLASS_REFERENCE,
            null_reason="radar_class_unavailable")
    return severe_stack.field(level, _RADAR_CLASS_SOURCE,
                              _RADAR_CLASS_REFERENCE, soi=candidate.get("soi"))


def _utcnow_str():
    """STORICO (1.2.4.19): orologio di sistema. Dalla 1.2.4.20 il motore usa
    SOLO il clock iniettato (`clock.Clock`); questa funzione resta per i
    chiamanti esterni che la importavano e non e' piu' sul percorso del run."""
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _engine_meta():
    return {
        "name": _engine.ENGINE_NAME,
        "version": _engine.ENGINE_VERSION,
        "phase": _engine.ENGINE_PHASE,
    }


# ---------------------------------------------------------------------------
# TEMPI PER STADIO (2026-11-12)
# ---------------------------------------------------------------------------
# Perche' esiste: il job del radar dura 159-194 s e il motore e' l'86% del job,
# ma dentro il motore non si sapeva DOVE andasse quel tempo. Il workflow
# pubblicava `timings_ms` con `engine_internal` tutto null e motivo
# "engine_non_espone_tempi_per_stadio": non si ottimizza cio' che non si misura.
#
# Semantica (dichiarata, non implicita):
#   - `ms` e' il tempo di PARETE della chiamata (time.perf_counter), INCLUSIVO
#     dei figli: se `cappi_fetch` sta dentro `phase2`, i due numeri si
#     sovrappongono. `parents` dice chi contiene chi; `sum_top_level_ms` e
#     `residual_ms` sono calcolati sui SOLI stadi senza padre, quindi la loro
#     somma piu' il residuo da' `total`.
#   - `calls` = numero di invocazioni misurate (N frame -> N).
#   - Un'eccezione NON perde la misura: il tempo si registra nel `finally`
#     (uno stadio che esplode resta visibile nella tabella).
#   - Il costo dell'accumulo e' un `perf_counter` + un lock per chiamata:
#     misurato < 1% (vedi test_stage_timings.py, che misura l'overhead).
TIMINGS_VERSION = "1.0.0"

# Stadio -> stadi che lo contengono. Lista vuota = top level (tempi disgiunti).
# `preprocess`, `plan_window` e `fetch_dpc` hanno piu' padri possibili perche'
# `read_raster`, `plan_window` e `_download_slots` sono chiamati da piu'
# percorsi di fetch (VMI, CAPPI con fallback, IR_108): il `parents` pubblicato
# elenca TUTTI i contenitori, e `sum_top_level_ms` somma solo chi non ne ha.
STAGE_PARENTS = {
    "fetch_window": (),
    "opera_merge": (),
    "detect": (),
    "tracking_cells": (),
    "storm_tracking": (),
    "tracking_metrics": (),
    "convective_structure": (),
    "phase2": (),
    "nowcast_field": (),
    "write_outputs": (),
    "history_archive": (),
    "predictions_record": (),
    "plan_window": ("fetch_window", "fetch_cappi", "fetch_ir108"),
    "archive_lookup": ("fetch_window",),
    "fetch_dpc": ("fetch_window", "fetch_cappi", "fetch_ir108"),
    "fetch_cappi": ("phase2",),
    "fetch_vil_etm_poh_sri": ("phase2",),
    "fetch_ir108": ("phase2",),
    "lightning_afa": ("phase2",),
    "lightning_legacy_probe": ("phase2",),
    "aggregate_frame": (),
    "preprocess": ("fetch_dpc", "fetch_cappi", "fetch_vil_etm_poh_sri",
                   "fetch_ir108"),
}

# Nota per consumatore: cosa misura davvero ogni stadio quando il nome da solo
# non basta (nessuna etichetta inventata: il nome dell'oggetto misurato).
STAGE_TARGETS = {
    "plan_window": "fetch.plan_window",
    "archive_lookup": "history.read_cells (una chiamata per slot)",
    "fetch_dpc": "fetch._download_slots (frame DPC: VMI + fallback singolo)",
    "fetch_cappi": "fetch.fetch_cappi_set (set CAPPI allineato alla VMI)",
    "fetch_vil_etm_poh_sri": "fetch.fetch_product_bundle (VIL/ETM/POH/SRI)",
    "fetch_ir108": "main._fetch_ir108 (frame IR_108 per l'OT)",
    "nowcast_field": "nowcast_field.run (flusso ottico SRI + trasporto)",
    "preprocess": "preprocess.read_raster (decodifica+validazione GeoTIFF)",
    "aggregate_frame": "aggregation.aggregate_frame (una chiamata per frame)",
}


class StageTimers:
    """Accumulatore thread-safe di tempi per stadio.

    Uso:
        timers = StageTimers()
        with timers.instrument():        # avvolge le funzioni di altri moduli
            with timers.stage("detect"):
                ...

    `instrument()` ripristina gli originali all'uscita: nessuna patch
    permanente del modulo (i test che monkeypatchano `fetch.plan_window`
    continuano a vincere, perche' scrivono l'attributo dopo l'installazione).
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._acc = {}          # name -> [ms, calls]
        self._wrapped = []      # [(module, attr, original)]
        self._t0 = time.perf_counter()
        self._t_stop = None

    # -- misura ------------------------------------------------------------
    def add(self, name, seconds, calls=1):
        """Aggiunge `seconds` allo stadio `name` (thread-safe, mai eccezioni)."""
        try:
            ms = float(seconds) * 1000.0
        except (TypeError, ValueError):
            return
        if ms < 0.0 or not math.isfinite(ms):
            return
        with self._lock:
            rec = self._acc.setdefault(str(name), [0.0, 0])
            rec[0] += ms
            rec[1] += int(calls)

    @contextlib.contextmanager
    def stage(self, name):
        """Misura un blocco di codice. Il tempo si registra anche se il blocco
        solleva (il `finally` precede la propagazione dell'eccezione)."""
        t = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, time.perf_counter() - t)

    def wrap(self, module, attr, name):
        """Avvolge `module.attr` misurando `name`. Ritorna il wrapper."""
        original = getattr(module, attr)
        timers = self

        @functools.wraps(original)
        def _timed(*args, **kwargs):
            t = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                timers.add(name, time.perf_counter() - t)

        setattr(module, attr, _timed)
        self._wrapped.append((module, attr, original))
        return _timed

    @contextlib.contextmanager
    def instrument(self):
        """Installa i wrapper dichiarati in `_INSTRUMENTED` e li ripristina."""
        for module, attr, name in _INSTRUMENTED:
            try:
                if callable(getattr(module, attr, None)):
                    self.wrap(module, attr, name)
            except (AttributeError, TypeError):
                # funzione assente in questa versione del modulo: nessuno
                # stadio inventato, la tabella semplicemente non la contiene.
                continue
        try:
            yield self
        finally:
            while self._wrapped:
                module, attr, original = self._wrapped.pop()
                setattr(module, attr, original)

    # -- pubblicazione ------------------------------------------------------
    def total_ms(self):
        end = self._t_stop if self._t_stop is not None else time.perf_counter()
        return round((end - self._t0) * 1000.0, 3)

    def stop(self):
        """Fissa l'istante finale di `total` (idempotente)."""
        if self._t_stop is None:
            self._t_stop = time.perf_counter()
        return self

    def snapshot(self):
        """Tabella pubblicabile in latest.json, ordinata per ms decrescenti."""
        with self._lock:
            items = [(name, rec[0], rec[1])
                     for name, rec in self._acc.items()]
        items.sort(key=lambda it: (-it[1], it[0]))
        total = self.total_ms()
        stages = {}
        for name, ms, calls in items:
            entry = {
                "ms": round(ms, 3),
                "calls": int(calls),
                "pct": (round(100.0 * ms / total, 2) if total > 0 else None),
                "parents": list(STAGE_PARENTS.get(name, ())),
            }
            target = STAGE_TARGETS.get(name)
            if target:
                entry["target"] = target
            stages[name] = entry
        top = sum(rec["ms"] for rec in stages.values() if not rec["parents"])
        return {
            "unit": "ms",
            "version": TIMINGS_VERSION,
            "total": total,
            "stages": stages,
            "sum_top_level_ms": round(top, 3),
            "residual_ms": round(total - top, 3),
            "sorted_by": "ms_desc",
        }


# (modulo, attributo, nome dello stadio). `main._run` non e' qui: gli stadi
# top-level sono misurati con `with timers.stage(...)` attorno al blocco, cosi'
# il tempo e' quello del codice che gira davvero in quel punto del pipeline.
_INSTRUMENTED = (
    (fetch, "plan_window", "plan_window"),
    (fetch, "_download_slots", "fetch_dpc"),
    (fetch, "fetch_cappi_set", "fetch_cappi"),
    (fetch, "fetch_product_bundle", "fetch_vil_etm_poh_sri"),
    (history, "read_cells", "archive_lookup"),
    (preprocess, "read_raster", "preprocess"),
)


class _NullTimers:
    """Sostituto INERTE quando il run non e' strumentato.

    Esiste perche' `_run_pipeline`/`_phase2_evaluate` sono chiamabili anche
    direttamente (test, script di validazione): senza timers il codice non
    deve ne' cambiare comportamento ne' crashare. `snapshot()` vuoto = nessuna
    chiave nuova nell'output."""

    def add(self, name, seconds, calls=1):
        return None

    def stage(self, name):
        return contextlib.nullcontext()

    def wrap(self, module, attr, name):
        return getattr(module, attr)

    def instrument(self):
        return contextlib.nullcontext(self)

    def snapshot(self):
        return {}


_NULL_TIMERS = _NullTimers()


def _stage_timers(bundle):
    """`StageTimers` del run corrente (inerte se `_run` non e' passato di qui)."""
    return getattr(bundle, "_stage_timers", None) or _NULL_TIMERS


def _log_timings(timers, total_label="engine"):
    """Stampa la tabella degli stadi nel log del run (ordine: ms decrescenti).

    Il log e' l'unico canale che non dipende dal file scritto: `write_outputs`
    serializza latest.json PRIMA di scrivere gli altri file, quindi il suo
    stesso tempo non puo' stare nel file che sta scrivendo (viene aggiunto
    dopo da `output.write_timings`)."""
    snap = timers.snapshot()
    print("[timings] {} total={:.1f} ms (top-level {:.1f} + residuo {:.1f})"
          .format(total_label, snap["total"], snap["sum_top_level_ms"],
                  snap["residual_ms"]))
    for name, rec in snap["stages"].items():
        pct = "-" if rec["pct"] is None else "{:.1f}%".format(rec["pct"])
        print("[timings]   {:<24} {:>10.1f} ms  {:>6}  x{}".format(
            name, rec["ms"], pct, rec["calls"]))

def _candidate_position(candidate):
    """(lon, lat) float del candidato; None se assente/invalido.

    Nessuna posizione inventata: chiave 'position' assente, corta o non
    numerica -> None (i layer per-candidato restano None)."""
    pos = candidate.get("position") or []
    if len(pos) != 2:
        return None
    try:
        lon, lat = float(pos[0]), float(pos[1])
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    return lon, lat


def _candidate_window(frame, lon, lat, radius_km):
    """Finestra INCLUSIVA (r0, r1, c0, c1) che copre il disco di raggio
    `radius_km` attorno a (lon, lat) sul raster `frame`.

    Conversione inversa lon/lat -> (row, col) con transform/geo_transform del
    raster (models.RasterData.lonlat_to_pixel: transformer CRS<->EPSG:4326 in
    direzione INVERSA + affine inversa ~transform). Gli4 angoli del bounding
    box geografico del disco piu' il centro danno gli estremi: l'intersezione
    con la griglia copre il disco anche dove la proiezione deforma gli assi.

    Ritorna None se la posizione non e' invertibile (fuori dominio CRS) o se
    la finestra non interseca la griglia (nessun pixel inventato, FAIL SAFE)."""
    try:
        rows, cols = int(frame.rows), int(frame.cols)
        radius = float(radius_km)
        lat = float(lat)
        lon = float(lon)
    except (TypeError, ValueError):
        return None
    if radius <= 0.0 or rows <= 0 or cols <= 0:
        return None
    dlat = radius / _KM_PER_DEG_LAT
    dlon = radius / max(_KM_PER_DEG_LAT
                        * abs(math.cos(math.radians(lat))), 1e-6)
    try:
        r_c, c_c = frame.lonlat_to_pixel(lon, lat)
    except ValueError:
        return None
    rmin = rmax = r_c
    cmin = cmax = c_c
    for s_lat in (-1.0, 1.0):
        for s_lon in (-1.0, 1.0):
            try:
                r, c = frame.lonlat_to_pixel(lon + s_lon * dlon,
                                             lat + s_lat * dlat)
            except ValueError:
                continue            # angolo fuori dominio CRS: nessun dato li'
            rmin, rmax = min(rmin, r), max(rmax, r)
            cmin, cmax = min(cmin, c), max(cmax, c)
    r0, r1 = max(0, rmin), min(rows - 1, rmax)
    c0, c1 = max(0, cmin), min(cols - 1, cmax)
    if r0 > r1 or c0 > c1:
        return None
    return r0, r1, c0, c1


def _crop(window, arr):
    """Ritaglio ndarray sulla finestra (r0, r1, c0, c1) inclusiva."""
    r0, r1, c0, c1 = window
    return arr[r0:r1 + 1, c0:c1 + 1]


def _cappi_product_map(scfg, levels_km=None):
    """{quota_km: product_type} dei livelli CAPPI da scaricare per MESH.

    `mesh_levels_enabled=False` limita il set a product_low/product_high (il
    comportamento 1.2.4.17): MESH esce null con "cappi_levels<4" e il costo
    per run torna quello della release precedente. Nessun livello inventato:
    la mappa e' quella dichiarata in config.

    1.3-CAPPI-SELETTIVO: `levels_km` (opzionale) restringe ULTERIORMENTE il set
    alle quote dichiarate. I nomi dei prodotti restano quelli di `cappi_products`:
    nessun prodotto inventato, solo un sottoinsieme di quelli dichiarati.
    Chiamato senza `levels_km` (tutti i chiamanti storici) e' byte-identico."""
    out = {}
    for key, name in (scfg.get("cappi_products") or {}).items():
        try:
            h = float(key)
        except (TypeError, ValueError):
            continue
        out[h] = str(name)
    if levels_km is not None:
        # Il set esplicito vince sul taglio low/high: e' un sottoinsieme
        # dichiarato dei 10 prodotti, non un livello inventato.
        keep = set()
        for v in levels_km:
            try:
                keep.add(float(v))
            except (TypeError, ValueError):
                continue
        out = {h: n for h, n in out.items() if h in keep}
    elif not scfg.get("mesh_levels_enabled", True):
        low = scfg.get("product_low")
        high = scfg.get("product_high")
        out = {h: n for h, n in out.items()
               if n in (str(low), str(high))}
    return out


def _fetch_structure_products(config, scfg, ref_shape, warnings,
                              cappi_rd=None, ref_time_ms=None, replay=False,
                              product_bundle=None):
    """Scarica UNA VOLTA i prodotti DPC di struttura (griglia di riferimento).

    vil/etm/poh: `fetch_frames` (il loro ultimo prodotto, come in 1.2.4.17).
    low/high (CAPPI): NON si scaricano qui — arrivano da `cappi_rd`, cioe' dal
    set allineato al timestamp della VMI (fetch.fetch_cappi_set): chiedere
    `findLastProductByType` per un CAPPI darebbe un istante diverso da quello
    della VMI e la colonna verticale mescolerebbe due volumi.
    Ritorna dict {nome: RasterData | None}: prodotto non configurato, non
    scaricabile o con shape diverso dal riferimento -> None con warning
    (nessun dato inventato, nessun crash del layer).

    1.2.4.20 (`replay=True`): vil/etm/poh sono chiesti allo STESSO
    `ref_time_ms` della VMI (`fetch.fetch_product_at`), non all'ultimo
    prodotto. Era il difetto #2 di retro/REPORT.md §5.2: la VIL density veniva
    calcolata su un VIL di oggi.

    2026-11-12 (`product_bundle`): vil/etm/poh arrivano dal bundle allineato
    (fetch.fetch_product_bundle) GIA' filtrati per slot/stale. Il percorso
    storico (fetch_frames/fetch_product_at) resta per i chiamanti che non
    passano il bundle (test di replay e compatibilita')."""
    out = {}
    for name, key in _STRUCTURE_PRODUCTS:
        if name in ("low", "high"):
            rd = (cappi_rd or {}).get(name)
            if rd is None:
                out[name] = None
                continue
            if tuple(rd.data.shape) != tuple(ref_shape):
                warnings.append(f"phase2 structure {name}: shape mismatch")
                out[name] = None
                continue
            out[name] = rd
            continue
        product = scfg.get(key)
        if not product:
            out[name] = None
            continue
        if product_bundle is not None and name in ("vil", "etm", "poh"):
            rd = (product_bundle.get("reference") or {}).get(name)
            if rd is None:
                reason = ((product_bundle.get("reference_reason") or {})
                          .get(name) or "missing")
                warnings.append(
                    "phase2 structure {}: {}".format(name, reason))
                out[name] = None
                continue
            if tuple(rd.data.shape) != tuple(ref_shape):
                warnings.append(f"phase2 structure {name}: shape mismatch")
                out[name] = None
                continue
            out[name] = rd
            continue
        if replay and ref_time_ms is not None:
            rd, meta = fetch.fetch_product_at(config, product, ref_time_ms)
            if rd is None:
                warnings.append(
                    "phase2 structure {}: assente allo slot {} ({})".format(
                        name, fetch._iso(int(ref_time_ms)),
                        meta.get("error")))
                out[name] = None
                continue
            if tuple(rd.data.shape) != tuple(ref_shape):
                warnings.append(f"phase2 structure {name}: shape mismatch")
                out[name] = None
                continue
            out[name] = rd
            continue
        try:
            gframes, gwarn, _ts = fetch.fetch_frames(config, product=product,
                                                      max_frames=1)
            warnings.extend(gwarn)
        except Exception as exc:
            warnings.append(f"phase2 structure {name}: {exc}")
            out[name] = None
            continue
        if not gframes:
            warnings.append(f"phase2 structure {name}: no frames")
            out[name] = None
            continue
        rd = gframes[-1]
        if tuple(rd.data.shape) != tuple(ref_shape):
            warnings.append(f"phase2 structure {name}: shape mismatch")
            out[name] = None
            continue
        out[name] = rd
    return out


def _validate_3d_state(config):
    """Dichiarazione validate-3d attiva, oppure None (pure, nessuna mutazione).

    Lo stato e' scritto in config da `main()` via `_apply_validate_3d` prima
    di `_run`: tutte le letture interne (gate, fetch, output) vedono quindi
    lo stesso valore. Un chiamante diretto di `_run` che mette
    `structure.validate_3d.enabled=True` viene comunque onorato qui: il set
    completo viene forzato a prescindere dalle altre chiavi di config.
    """
    struct = (((config or {}).get("phase2") or {}).get("structure") or {})
    decl = struct.get("validate_3d") or {}
    if not isinstance(decl, dict) or not decl.get("enabled"):
        return None
    out = dict(decl)
    out["force_full_cappi"] = bool(decl.get("force_full_cappi", True))
    out["strict_product_date"] = bool(decl.get("strict_product_date", True))
    return out


def _hail_plausibility_gate(products, scfg):
    """Gate di plausibilita' grandine PRIMA del set completo di CAPPI (1.2.4.26).

    Criterio (NON inventato qui): VIL density = VIL[kg/m2] / ETM[m] * 1000
    >= 3.5 g/m3, la soglia CITATA di Amburn & Wolf 1997 gia' usata da
    severe_stack (VIL_DENSITY_THRESHOLD_G_M3). Il massimo e' calcolato sulla
    griglia intera con `severe_stack._max_vil_density`: una sola
    implementazione del calcolo, nessuna copia della formula.

    MISURA (2026-10-25, `data/state/severe_predictions.jsonl`, 177 run con
    candidati dal 2026-10-23 al 2026-10-25): 26 run (14,7%) avevano almeno una
    cella con vil_density >= 3.5; 151 (85,3%) nessuna. Il criterio qui e'
    GLOBALE, quindi piu' permissivo di quello per cella: 14,7% e' un limite
    INFERIORE di selettivita' e il gate non scarta mai un run che il criterio
    per cella terrebbe.

    Conservativo per costruzione: VIL o ETM assenti -> gate NON valutabile ->
    set completo (l'assenza del dato non e' evidenza di assenza di grandine).
    """
    from radar_engine import severe_stack as ss

    cfg = (scfg or {}).get("hail_gate") or {}
    try:
        threshold = float(cfg.get("vil_density_threshold_g_m3",
                                  ss.VIL_DENSITY_THRESHOLD_G_M3))
    except (TypeError, ValueError):
        threshold = float(ss.VIL_DENSITY_THRESHOLD_G_M3)
    out = {
        "enabled": bool(cfg.get("enabled", True)),
        "threshold_g_m3": threshold,
        "threshold_ref": ss.VIL_DENSITY_THRESHOLD_REF,
        "max_vil_density_g_m3": None,
        "evaluated": False,
        "fetch_full_set": True,
        "reason": None,
    }
    if not out["enabled"]:
        out["reason"] = "gate_disabled"
        return out
    vil = (products or {}).get("vil")
    etm = (products or {}).get("etm")
    if vil is None or etm is None:
        out["reason"] = "vil_or_etm_missing"
        return out
    vd = ss._max_vil_density(vil.data, etm.data)
    if vd is None:
        out["reason"] = "no_valid_vil_or_echo_top"
        return out
    out["max_vil_density_g_m3"] = round(float(vd), 3)
    out["evaluated"] = True
    out["fetch_full_set"] = bool(vd >= threshold)
    out["reason"] = ("hail_plausible" if out["fetch_full_set"]
                     else "hail_implausible")
    return out


def _candidate_cappi_trigger(bundle, scfg):
    """Trigger ADDITIVO e OPT-IN per 4 CAPPI su cella convettiva candidata.

    NON e' un gate grandine: la decisione usa SOI, gia' calcolato in Fase 1
    (`bundle.convective_structures`, riga ~2284) prima che i CAPPI vengano
    scaricati. Nessuna nuova richiesta di rete per DECIDERE, nessun dato
    inventato. Il gate grandine esistente resta intatto e ha la priorita':
    se passa, il set completo da 10 CAPPI viene scaricato come oggi.

    Perche' SOI>=77 e non `candidate_soi=65` (MISURA su 2366 snapshot reali):
    con 65 il trigger scatta nel 100% dei run con candidati, cioe' non e'
    selettivo; con 77 scatta nel 35,5%. Soglia e' SCELTA INGEGNERISTICA
    dichiarata nel campo `reference` del payload pubblicato.

    Il dizionario ritornato porta SEMPRE `value`, `null_reason`, `source`,
    `reference`: nessun campo pubblicato senza motivo/origine. `value=False`
    con `null_reason` dichiarato significa "non valutabile", non "assente".
    """
    cfg = (scfg or {}).get("candidate_cappi_trigger") or {}
    thr = 77.0
    try:
        thr = float(cfg.get("min_soi", 77.0))
    except (TypeError, ValueError):
        pass
    levels = []
    raw_levels = cfg.get("levels_km") or [2.0, 4.0, 6.0, 8.0]
    for v in raw_levels:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        levels.append(float(v))
    if not levels:
        levels = [2.0, 4.0, 6.0, 8.0]
    out = {
        "value": False,
        "null_reason": None,
        "source": ("bundle.convective_structures (SOI Fase 1, gia' calcolato; "
                   "zero richieste di rete aggiuntive)"),
        "reference": str(cfg.get("reference") or (
            "SCELTA INGEGNERISTICA: trigger opt-in SOI>=77; 4 livelli "
            "2/4/6/8 km = minimo volume3d (>=4); nessuna calibrazione locale")),
        "enabled": bool(cfg.get("enabled", False)),
        "threshold_soi": thr,
        "levels_km": levels,
        "max_soi": None,
    }
    if not out["enabled"]:
        out["null_reason"] = "trigger_disabled"
        return out
    candidates = getattr(bundle, "convective_structures", None) or []
    if not candidates:
        out["null_reason"] = "no_candidate_structures"
        return out
    sois = []
    for c in candidates:
        v = c.get("soi") if isinstance(c, dict) else None
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        if v != v:  # NaN
            continue
        sois.append(float(v))
    if not sois:
        out["null_reason"] = "soi_unavailable"
        return out
    mx = max(sois)
    out["max_soi"] = round(mx, 3)
    out["value"] = bool(mx >= thr)
    out["null_reason"] = None
    return out


def _fetch_cappi_levels(config, scfg, ref_rd, warnings, full_set=True,
                        validation_mode=False, levels_km=None):
    """Scarica il SET dei CAPPI allo STESSO productDate della VMI (1.2.4.18).

    `full_set=False` (1.2.4.26, gate grandine): si scaricano SOLO
    product_low/product_high, cioe' gli stessi 2 livelli di
    `mesh_levels_enabled=False`. Overhang e struttura verticale restano
    (usano 2 e 6 km); MESH esce null con "cappi_levels<4".

    Ritorna (results {quota_km: RasterData|None}, names {nome_prodotto: rd},
    summary). Un livello mancante NON ferma il run: il campo che lo usa
    (MESH/overhang) degrada a null con motivo. La griglia di ogni livello deve
    combaciare con quella della VMI: altrimenti il livello viene scartato
    (mai un resampling silenzioso su una colonna verticale).

    1.3-VAL3D: con `validation_mode=True` il fetch vieta il fallback a t-5min
    e lo dichiara nel summary. L'allineamento al productDate della VMI e il
    download parallelo sono quelli gia' misurati (9,75 s per 10 CAPPI).

    1.3-CAPPI-SELETTIVO: `levels_km` restringe il set alle quote richieste dal
    trigger (4 livelli). I nomi dei prodotti sono sempre quelli dichiarati in
    config; nessun livello viene inventato ne' generato localmente."""
    cmap = _cappi_product_map(scfg if full_set
                              else dict(scfg, mesh_levels_enabled=False),
                              levels_km=levels_km)
    names = list(dict.fromkeys(cmap.values()))
    results = {h: None for h in cmap}
    by_name = {}
    summary = {"requested": 0, "fetched": 0, "fallback": 0, "failed": [],
               "bytes": 0, "seconds": 0.0,
               "ref_time_iso": getattr(ref_rd, "time_iso", None)}
    if not names:
        return results, by_name, summary
    got, summary = fetch.fetch_cappi_set(
        config, names, int(ref_rd.time_ms), warnings=warnings,
        validation_mode=validation_mode)
    # COERENZA VERTICALE: se per qualche ragione i livelli arrivano da slot
    # diversi (fallback parziale), si tiene SOLO lo slot con piu' livelli (a
    # parita', il piu' recente): un profilo dBZ(H) mescolato non e' un profilo.
    by_slot = {}
    for name, rd in got.items():
        if rd is not None:
            by_slot.setdefault(int(rd.time_ms), []).append(name)
    keep_slot = None
    if by_slot:
        keep_slot = max(by_slot, key=lambda s: (len(by_slot[s]), s))
        keep_iso = fetch._iso(keep_slot)
        for name, rd in got.items():
            if rd is not None and int(rd.time_ms) != keep_slot:
                warnings.append(
                    "cappi {}: scartato (slot {} != {} del set)".format(
                        name, rd.time_iso, keep_iso))
                got[name] = None
    for h, name in cmap.items():
        rd = got.get(name)
        if rd is None:
            continue
        if tuple(rd.data.shape) != tuple(ref_rd.data.shape):
            warnings.append(f"cappi {name}: shape mismatch")
            continue
        results[h] = rd
        by_name[name] = rd
    summary["kept_slot_iso"] = (None if keep_slot is None
                                else fetch._iso(keep_slot))
    summary["kept_slot_ms"] = keep_slot
    summary["slot_offset_s"] = (None if keep_slot is None
                                else int((keep_slot - ref_rd.time_ms) / 1000))
    summary["levels_per_slot"] = {fetch._iso(s): len(v)
                                  for s, v in by_slot.items()}
    summary["grid_ok"] = sum(1 for rd in results.values() if rd is not None)
    return results, by_name, summary


def _component_containing(arr, valid, threshold, seed_rc):
    """Maschera della componente connessa di `arr>=threshold` che contiene il
    pixel (seed_rc), nello stesso array. None se il seed non e' sopra soglia.

    1.2.4.21: UNA sola implementazione — `footprint.component_mask`. Questo
    wrapper esiste per il chiamante storico (`_cell_footprint`, overhang); la
    semantica e i numeri sono identici alla 1.2.4.20 (test
    `test_footprint.py::test_component_mask_matches_legacy_definition`)."""
    return footprint_mod.component_mask(arr, valid, threshold, seed_rc)


def _cell_footprint(bundle, candidate, config, target_window=None):
    """(window, mask, source) del footprint della CELLA del candidato.

    Identita' (nessun match geometrico fra blob): `cell_id` del record ->
    l'unica DetectedCell con quel cell_id nel frame; la maschera e' la
    componente connessa (soglia detect.dbz_threshold) che contiene il
    CENTROIDE della cella, ricalcolata sulla VMI di quel frame. Per un record
    storm_object si usa l'UNIONE delle maschere delle celle membre.

    Ritorna (None, None, motivo) quando la cella non e' risolvibile: il
    chiamante ricade sulla finestra ±radius_km e lo DICHIARA (`footprint_source`
    = "candidate_window")."""
    frames = list(getattr(bundle, "frames", []) or [])
    rasters = getattr(bundle, "raster_by_frame_index", None)
    if not frames and not rasters:
        return None, None, "no_frames"

    def _raster_for(frame_index):
        """Raster del frame `frame_index`.

        1.2.4.26: con il fetch incrementale `bundle.frames` contiene SOLO i
        frame scaricati, quindi il suo indice NON coincide piu' con
        `cell.frame_index`. La mappa `raster_by_frame_index` (timeline ->
        raster) e' l'unica fonte affidabile quando esiste; senza mappa si usa
        la lista (comportamento storico)."""
        if isinstance(rasters, dict):
            return rasters.get(int(frame_index))
        idx = int(frame_index)
        if 0 <= idx < len(frames):
            return frames[idx]
        return None
    thr = float((config.get("detect") or {}).get("dbz_threshold", 20.0))
    cells = []
    cell_id = candidate.get("cell_id")
    storm_id = candidate.get("storm_object_id")
    if storm_id is not None:
        for objs in (getattr(bundle, "storm_objects_by_frame", None) or []):
            for obj in objs or []:
                if str(getattr(obj, "storm_object_id", "")) == str(storm_id):
                    cells = list(getattr(obj, "cells", None) or [])
                    break
            if cells:
                break
    if not cells and cell_id is not None:
        for frame_cells in (getattr(bundle, "cells_by_frame", None) or []):
            for cell in frame_cells or []:
                if cell.cell_id == cell_id:
                    cells = [cell]
                    break
            if cells:
                break
    if not cells:
        return None, None, "cell_not_found"

    # finestra = unione dei bbox delle celle (clampata al raster)
    raster = None
    r0 = c0 = 10 ** 9
    r1 = c1 = -1
    for cell in cells:
        idx = int(getattr(cell, "frame_index", -1))
        if idx < 0:
            continue
        bmin_r, bmin_c, bmax_r, bmax_c = cell.bbox
        r0, c0 = min(r0, bmin_r), min(c0, bmin_c)
        r1, c1 = max(r1, bmax_r), max(c1, bmax_c)
        got = _raster_for(idx)
        if got is not None:
            raster = got
    if raster is None:
        return None, None, "cell_frame_missing"
    r0 = max(0, r0 - 1)
    c0 = max(0, c0 - 1)
    r1 = min(int(raster.rows) - 1, r1 + 1)
    c1 = min(int(raster.cols) - 1, c1 + 1)
    if target_window is not None:
        # la maschera deve avere la STESSA forma delle griglie ritagliate
        r0, r1 = int(target_window[0]), int(target_window[1])
        c0, c1 = int(target_window[2]), int(target_window[3])
        r0 = max(0, r0)
        c0 = max(0, c0)
        r1 = min(int(raster.rows) - 1, r1)
        c1 = min(int(raster.cols) - 1, c1)
    if r1 < r0 or c1 < c0:
        return None, None, "empty_window"
    import numpy as np
    mask = np.zeros((r1 - r0 + 1, c1 - c0 + 1), dtype=bool)
    used = 0
    for cell in cells:
        idx = int(getattr(cell, "frame_index", -1))
        if idx < 0:
            continue
        src = _raster_for(idx)
        if src is None:
            # Frame ricostruito dall'archivio delle celle: il raster NON c'e'.
            # La cella non e' risolvibile e il chiamante lo dichiara
            # (`footprint.source` = "candidate_window"); nessun valore
            # inventato e nessun raster di un altro istante usato per errore.
            continue
        bmin_r, bmin_c, bmax_r, bmax_c = cell.bbox
        rr0, cc0 = max(0, bmin_r - 1), max(0, bmin_c - 1)
        rr1, cc1 = min(int(src.rows) - 1, bmax_r + 1), min(int(src.cols) - 1,
                                                          bmax_c + 1)
        sub = src.data[rr0:rr1 + 1, cc0:cc1 + 1]
        sub_valid = src.valid_mask[rr0:rr1 + 1, cc0:cc1 + 1]
        seed = (float(cell.centroid_raster[0]) - rr0,
                float(cell.centroid_raster[1]) - cc0)
        comp = _component_containing(sub, sub_valid, thr, seed)
        if comp is None:
            # 2026-11-12 — il centroide di una cella concava puo' cadere FUORI
            # dalla componente connessa (es. CS-...-cel005 del run reale
            # 2026-07-01T13:55Z): il seed sopra soglia piu' vicino al centroide
            # risolve la STESSA componente, senza inventare geometria.
            rr, cc = np.nonzero(sub_valid & (sub >= thr))
            if rr.size:
                d2 = ((rr - seed[0]) ** 2 + (cc - seed[1]) ** 2)
                j = int(np.argmin(d2))
                comp = _component_containing(sub, sub_valid, thr,
                                             (rr[j], cc[j]))
        if comp is None:
            continue
        # intersezione con la finestra comune
        a0, b0 = max(rr0, r0), max(cc0, c0)
        a1, b1 = min(rr1, r1), min(cc1, c1)
        if a1 < a0 or b1 < b0:
            continue
        sub_comp = comp[a0 - rr0:a1 - rr0 + 1, b0 - cc0:b1 - cc0 + 1]
        mask[a0 - r0:a1 - r0 + 1, b0 - c0:b1 - c0 + 1] |= sub_comp
        used += 1
    if used == 0 or not bool(mask.any()):
        return None, None, "cell_mask_not_resolved"
    source = "storm_object_cells" if len(cells) > 1 else "cell_mask"
    return (r0, r1, c0, c1), mask, source


def _candidate_frame_index(bundle, cand):
    """Indice del frame del candidato (dalla cella/oggetto, MAI inventato)."""
    sid = cand.get("storm_object_id")
    if sid is not None:
        for objs in (getattr(bundle, "storm_objects_by_frame", None) or []):
            for obj in objs or []:
                if str(getattr(obj, "storm_object_id", "")) == str(sid):
                    return int(getattr(obj, "frame_index", -1))
    cid = cand.get("cell_id")
    if cid is not None:
        for cells in (getattr(bundle, "cells_by_frame", None) or []):
            for cell in cells or []:
                if cell.cell_id == cid:
                    return int(getattr(cell, "frame_index", -1))
    return None


def _attach_shape_descriptors(bundle, config):
    """ADDITIVO (`multiscale.publish_descriptors`): descrittori di forma/scala
    sui footprint GIA' noti, SENZA watershed e senza nuove classi.

    Con `publish_descriptors=False` (default) non fa nulla: output identico al
    pristino. Con True calcola i descrittori sui componenti noti (footprint
    delle celle) anche quando `multiscale.enabled=False`. Nessun campo
    esistente (soi/soi_v2/severe_stack/rotation_*) viene toccato."""
    mcfg = config.get("multiscale") or {}
    if not mcfg.get("publish_descriptors"):
        return
    import numpy as np
    from radar_engine import multiscale as ms
    candidates = getattr(bundle, "convective_structures", None) or []
    frames = list(getattr(bundle, "frames", []) or [])
    rasters = getattr(bundle, "raster_by_frame_index", None)
    for c in candidates:
        try:
            win, mask, src = _cell_footprint(bundle, c, config)
            if win is None or mask is None:
                c["shape_descriptors"] = ms.shape_descriptors_null(
                    "footprint_unavailable:" + str(src))
                continue
            idx = _candidate_frame_index(bundle, c)
            raster = (rasters.get(idx) if isinstance(rasters, dict) else None)
            if raster is None and idx is not None and 0 <= idx < len(frames):
                raster = frames[idx]
            if raster is None and frames:
                raster = frames[-1]
            if raster is None:
                c["shape_descriptors"] = ms.shape_descriptors_null(
                    "frame_raster_unavailable")
                continue
            r0, r1, c0, c1 = win
            data = np.asarray(raster.data[r0:r1 + 1, c0:c1 + 1], dtype=float)
            valid = np.asarray(raster.valid_mask[r0:r1 + 1, c0:c1 + 1], dtype=bool)
            Z = np.where(valid, data, -9999.0)
            c["shape_descriptors"] = ms.shape_descriptors(
                Z, float(raster.pixel_area_km2), cfg=mcfg,
                component_masks=[mask])
        except Exception as exc:  # layer additivo: mai rompere il pipeline
            c["shape_descriptors"] = ms.shape_descriptors_null(
                "shape_error:" + exc.__class__.__name__)


def _candidate_frame_ms(bundle, cand):
    """epoch ms del frame a cui appartiene il candidato.

    Identita' (nessun match geometrico): storm_object_id -> timestamp
    dell'oggetto; cell_id -> timestamp della cella; fallback `last_seen`
    (ISO pubblicato). None se non risolvibile: il chiamante pubblica null con
    motivo, mai un frame inventato."""
    sid = cand.get("storm_object_id")
    if sid is not None:
        for objs in (getattr(bundle, "storm_objects_by_frame", None) or []):
            for obj in objs or []:
                if str(getattr(obj, "storm_object_id", "")) == str(sid):
                    return int(obj.timestamp_ms)
    cid = cand.get("cell_id")
    if cid is not None:
        for cells in (getattr(bundle, "cells_by_frame", None) or []):
            for cell in cells or []:
                if cell.cell_id == cid:
                    return int(cell.timestamp_ms)
    iso = cand.get("last_seen")
    if iso:
        try:
            return int(clock_mod.parse_iso8601_utc(iso)[0])
        except (TypeError, ValueError):
            return None
    return None


def _bundle_entry(dpc_bundle, slot_ms, name):
    """Entry {valid_time, skew, stale, qc, raster, error} del bundle."""
    if dpc_bundle is None or slot_ms is None:
        return None
    return (((dpc_bundle.get("entries") or {}).get(int(slot_ms))) or {}).get(name)


def _rain_null(reason):
    return {
        "sri_max_mmh": None, "sri_mean_mmh": None,
        "accum_30min_mm": None,
        "source": "SRI_adj",
        "valid_time": None, "stale_for_frame": None, "skew_s": None,
        "null_reason": reason,
        "pixels": 0, "outside_pixels": None,
        "mask_source": None, "mask_pixels": 0,
        "accum": {
            "method": "mean_rate_in_cell_mask_x_step",
            "step_s": None, "frames_used": 0, "frames_total": 0,
            "duration_s": 0.0, "null_reason": reason,
            "frames_skipped": [],
            "note": ("stima da rate istantaneo SRI (mm/h), NON un accumulo "
                     "misurato"),
        },
    }


def _poh_null(reason):
    return {
        "poh_max": None, "poh_pixels_gt_0_5": None,
        "source": "POH", "valid_time": None,
        "stale_for_frame": None, "skew_s": None,
        "null_reason": reason,
        "pixels": 0, "outside_pixels": None, "threshold": 0.5,
        "mask_source": None, "mask_pixels": 0,
    }


def _rain_hail_for_candidate(bundle, cand, dpc_bundle, config, warnings):
    """Feature SRI/POH del candidato dal bundle GIA' allineato.

    Nessuna richiesta HTTP: legge le entry del bundle per lo slot del frame
    del candidato (SRI max/mean, POH max/pixels>0.5) e, per l'accumulo, tutti
    gli slot del bundle. Un prodotto mancante o stale NON entra: null con
    motivo (mai 0). La maschera e' quella della CELLA del candidato
    (`_cell_footprint` senza target_window: finestra del frame della cella,
    non dell'ultimo frame).

    ACCUMULO: per ogni frame usabile, media di SRI dentro la maschera per
    `step_s / 3600` (SRI e' mm/h, il risultato e' mm); la somma e' una STIMA
    da rate istantaneo (dichiarata in `accum.note`), non un accumulo misurato.
    I frame senza pixel validi nella maschera sono esclusi e dichiarati in
    `accum.frames_skipped`."""
    import numpy as np

    bcfg = ((config.get("phase2") or {}).get("structure") or {}).get(
        "bundle") or {}
    try:
        step_s = int(bcfg.get("accum_step_s", 300))
    except (TypeError, ValueError):
        step_s = 300
    try:
        poh_thr = float(bcfg.get("poh_threshold", 0.5))
    except (TypeError, ValueError):
        poh_thr = 0.5

    if dpc_bundle is None:
        return _rain_null("dpc_bundle_unavailable"), _poh_null(
            "dpc_bundle_unavailable")
    slot = _candidate_frame_ms(bundle, cand)
    if slot is None:
        return _rain_null("candidate_frame_unknown"), _poh_null(
            "candidate_frame_unknown")
    fp_win, fp_mask, fp_src = _cell_footprint(bundle, cand, config,
                                              target_window=None)
    if fp_mask is None or fp_win is None:
        return _rain_null("cell_mask_not_resolved"), _poh_null(
            "cell_mask_not_resolved")

    slots = [int(s) for s in (dpc_bundle.get("slots_ms") or [])]
    ref_shape = (tuple(bundle.frames[-1].data.shape)
                 if getattr(bundle, "frames", None) else None)
    rain = _rain_null(None)
    rain["accum"]["step_s"] = step_s
    rain["accum"]["frames_total"] = len(slots)
    rain["accum"]["null_reason"] = None
    rain["mask_source"] = fp_src
    rain["mask_pixels"] = int(fp_mask.sum())
    poh = _poh_null(None)
    poh["threshold"] = poh_thr
    poh["mask_source"] = fp_src
    poh["mask_pixels"] = int(fp_mask.sum())

    # --- SRI istantaneo sul frame del candidato ----------------------------
    e = _bundle_entry(dpc_bundle, slot, "sri")
    if e is None or e.get("qc") is None:
        rain["null_reason"] = "sri_missing_at_frame:{}".format(
            (e or {}).get("error") or "not_fetched")
    elif e.get("stale_for_frame"):
        rain["null_reason"] = "sri_stale_for_frame:skew_s={}".format(
            e.get("skew_s"))
        rain["valid_time"] = e.get("valid_time_iso")
        rain["stale_for_frame"] = True
        rain["skew_s"] = e.get("skew_s")
    else:
        rd = e.get("raster")
        if rd is None:
            rain["null_reason"] = "sri_raster_not_retained"
        elif ref_shape is not None and tuple(rd.data.shape) != ref_shape:
            rain["null_reason"] = "sri_grid_mismatch"
        else:
            stats = preprocess.rate_stats_in_mask(
                _crop(fp_win, rd.data), "SRI", fp_mask)
            rain["valid_time"] = e.get("valid_time_iso")
            rain["stale_for_frame"] = False
            rain["skew_s"] = e.get("skew_s")
            rain["pixels"] = stats.get("pixels")
            rain["outside_pixels"] = stats.get("outside_pixels")
            if stats.get("pixels"):
                rain["sri_max_mmh"] = stats.get("max")
                rain["sri_mean_mmh"] = stats.get("mean")
            else:
                rain["null_reason"] = "no_valid_sri_pixels_in_cell"

    # --- POH istantaneo sul frame del candidato ----------------------------
    p = _bundle_entry(dpc_bundle, slot, "poh")
    if p is None or p.get("qc") is None:
        poh["null_reason"] = "poh_missing_at_frame:{}".format(
            (p or {}).get("error") or "not_fetched")
    elif p.get("stale_for_frame"):
        poh["null_reason"] = "poh_stale_for_frame:skew_s={}".format(
            p.get("skew_s"))
        poh["valid_time"] = p.get("valid_time_iso")
        poh["stale_for_frame"] = True
        poh["skew_s"] = p.get("skew_s")
    else:
        rd = p.get("raster")
        if rd is None:
            poh["null_reason"] = "poh_raster_not_retained"
        elif ref_shape is not None and tuple(rd.data.shape) != ref_shape:
            poh["null_reason"] = "poh_grid_mismatch"
        else:
            stats = preprocess.rate_stats_in_mask(
                _crop(fp_win, rd.data), "POH", fp_mask, threshold=poh_thr)
            poh["valid_time"] = p.get("valid_time_iso")
            poh["stale_for_frame"] = False
            poh["skew_s"] = p.get("skew_s")
            poh["pixels"] = stats.get("pixels")
            poh["outside_pixels"] = stats.get("outside_pixels")
            if stats.get("pixels"):
                poh["poh_max"] = stats.get("max")
                poh["poh_pixels_gt_0_5"] = stats.get("pixels_gt_threshold")
            else:
                poh["null_reason"] = "no_valid_poh_pixels_in_cell"

    # --- ACCUMULO 30 min: somma dei rate istantanei sui frame del bundle ----
    rate_frames = []
    skipped = []
    for s in slots:
        se = _bundle_entry(dpc_bundle, s, "sri")
        if se is None or se.get("qc") is None:
            skipped.append({"slot": fetch._iso(s),
                            "reason": "sri_missing_at_frame"})
            continue
        if se.get("stale_for_frame"):
            skipped.append({"slot": fetch._iso(s),
                            "reason": "sri_stale_for_frame:skew_s={}".format(
                                se.get("skew_s"))})
            continue
        rd = se.get("raster")
        if rd is None:
            skipped.append({"slot": fetch._iso(s),
                            "reason": "sri_raster_not_retained"})
            continue
        if tuple(rd.data.shape) != ref_shape:
            skipped.append({"slot": fetch._iso(s),
                            "reason": "sri_grid_mismatch"})
            continue
        rate_frames.append((s, _crop(fp_win, rd.data)))
    acc = preprocess.accumulate_rate(rate_frames, "SRI", fp_mask, step_s)
    rain["accum"].update({
        "frames_used": acc["frames_used"],
        "duration_s": acc["duration_s"],
        "null_reason": acc["null_reason"],
        "frames_skipped": skipped + [
            {"slot_ms": f["slot_ms"], "reason": f["reason"]}
            for f in (acc.get("frames_skipped") or [])],
        "per_frame": acc.get("per_frame") or [],
    })
    rain["accum_30min_mm"] = acc["accum_mm"]
    return rain, poh


def _attach_poh_to_hail(cand, poh):
    """Aggiunge i campi POH all'oggetto `hail` del record (ADDITIVO).

    `hail` esiste gia' (severe_stack: VIL density, MESH, ...). Il task chiede
    `hail: {poh_max, poh_pixels_gt_0_5, source, valid_time}`: quei campi
    vengono aggiunti in cima e duplicati nel sotto-oggetto `hail.poh`, senza
    rimuovere nulla dello stack severo. Se il layer severo era None si crea
    un oggetto con i soli campi POH (il dato POH esiste comunque)."""
    hail = cand.get("hail")
    if not isinstance(hail, dict):
        hail = {}
    hail["poh"] = poh
    hail["poh_max"] = poh.get("poh_max")
    hail["poh_pixels_gt_0_5"] = poh.get("poh_pixels_gt_0_5")
    hail["poh_source"] = poh.get("source")
    hail["poh_valid_time"] = poh.get("valid_time")
    hail["poh_null_reason"] = poh.get("null_reason")
    # Shape richiesta dal task: `hail.source`/`hail.valid_time` si riferiscono
    # al blocco POH (il sotto-oggetto `hail.poh` ha la stessa shape completa).
    # I campi dello stack severo (VIL density, MESH) restano intatti. Questo e'
    # l'UNICO punto che costruisce `hail` per il record: vale sia quando
    # `cand["hail"]` e' il layer severe_stack sia quando e' None.
    hail["source"] = poh.get("source")
    hail["valid_time"] = poh.get("valid_time")
    cand["hail"] = hail


def _ir108_grid_mismatch(ref, cand):
    """True solo se un metadata e' confrontabile su ENTRAMBI i lati e differisce.

    Confronti: crs_wkt/crs, transform affine entro tolleranza numerica,
    geo_transform (affine o to_wkt), pixel_area_km2 entro tolleranza relativa
    1e-6. Un campo assente/None su almeno un lato -> saltato (mai un mismatch
    inventato). Nessun campo confrontabile -> None (nessuna decisione)."""
    def _str_eq(a, b):
        if a is None or b is None:
            return None
        return str(a) == str(b)

    def _affine_eq(a, b, tol=1e-9):
        if a is None or b is None:
            return None
        try:
            xa = (a.a, a.b, a.c, a.d, a.e, a.f)
            xb = (b.a, b.b, b.c, b.d, b.e, b.f)
        except AttributeError:
            wa = a.to_wkt() if hasattr(a, "to_wkt") else None
            wb = b.to_wkt() if hasattr(b, "to_wkt") else None
            if wa is None or wb is None:
                return None
            return wa == wb
        eq = True
        for x, y in zip(xa, xb):
            try:
                x, y = float(x), float(y)
            except (TypeError, ValueError):
                return None
            if not (math.isfinite(x) and math.isfinite(y)):
                return None
            if abs(x - y) > tol * max(1.0, abs(x), abs(y)):
                eq = False
        return eq

    def _f64_eq(a, b, rel_tol=1e-6):
        if a is None or b is None:
            return None
        try:
            a, b = float(a), float(b)
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(a) and math.isfinite(b)):
            return None
        return a == b or abs(a - b) <= rel_tol * max(abs(a), abs(b))

    checks = (
        _str_eq(getattr(ref, "crs_wkt", None), getattr(cand, "crs_wkt", None)),
        _str_eq(getattr(ref, "crs", None), getattr(cand, "crs", None)),
        _affine_eq(getattr(ref, "transform", None),
                   getattr(cand, "transform", None)),
        _affine_eq(getattr(ref, "geo_transform", None),
                   getattr(cand, "geo_transform", None)),
        _f64_eq(getattr(ref, "pixel_area_km2", None),
                getattr(cand, "pixel_area_km2", None)),
    )
    if all(c is None for c in checks):
        return None
    return any(c is False for c in checks)


def _fetch_ir108(config, ocfg, ref_rd, warnings, replay=False):
    """Scarica il frame DPC IR_108 (OVERSHOOTING TOP), griglia di riferimento.

    ref_rd: RasterData VMI di riferimento (frames[-1]). Ritorna RasterData |
    None: prodotto non configurato, non scaricabile, senza frame o con griglia
    NON allineata alla VMI -> None con warning (nessun dato inventato). Il
    frame IR_108 usa la STESSA griglia TM della VMI (evidenza file reale:
    1200x1400, res 1000 m): shape diverso -> pagina probabilmente cambiata ->
    layer assente (fail-closed); shape uguale ma CRS/transform/geo_transform/
    pixel_area diversi -> stesso shape ma footprint geografico diverso:
    correrebbe in silenzio male il crop della finestra OT calcolata sulla VMI,
    quindi il frame viene rifiutato (B5). Un metadata assente su almeno un lato
    non viene confrontato (nessun mismatch inventato).

    1.2.4.20 (`replay=True`): IR_108 chiesto allo slot della VMI
    (`fetch.fetch_product_at`), non all'ultimo prodotto di oggi."""
    product = ocfg.get("product_ir108")
    if not product:
        warnings.append("ot_unavailable:ir108_non_configurato")
        return None
    if replay:
        rd, meta = fetch.fetch_product_at(config, product,
                                          int(ref_rd.time_ms))
        if rd is None:
            warnings.append(
                "phase2 ot ir108: assente allo slot {} ({})".format(
                    fetch._iso(int(ref_rd.time_ms)), meta.get("error")))
            return None
        if tuple(rd.data.shape) != tuple(ref_rd.data.shape):
            warnings.append("phase2 ot ir108: shape mismatch")
            return None
        if _ir108_grid_mismatch(ref_rd, rd):
            warnings.append("phase2 ot ir108: grid mismatch")
            return None
        return rd
    try:
        gframes, gwarn, _ts = fetch.fetch_frames(config, product=product,
                                                  max_frames=1)
        warnings.extend(gwarn)
    except Exception as exc:
        warnings.append(f"phase2 ot ir108: {exc}")
        return None
    if not gframes:
        warnings.append("phase2 ot ir108: no frames")
        return None
    rd = gframes[-1]
    if tuple(rd.data.shape) != tuple(ref_rd.data.shape):
        warnings.append("phase2 ot ir108: shape mismatch")
        return None
    if _ir108_grid_mismatch(ref_rd, rd):
        warnings.append("phase2 ot ir108: grid mismatch")
        return None
    return rd


def _structure_at_window(products, window, vs):
    """Score + features struttura verticale SULLA FINESTRA del candidato.

    products: dict nome -> RasterData (None = prodotto assente); window:
    (r0, r1, c0, c1) o None. Ritorna (score, features) oppure (None, None)
    quando nessun prodotto e' disponibile, la finestra e' vuota/fuori griglia
    o non contiene alcun valore finito (dato assente -> nessun punteggio).

    UNITA': al ritaglio l'ETM di prodotto (metri) e' convertito in km
    (vs.etm_to_km) e il POH (frazione) in % (vs.poh_to_percent), in modo che
    le soglie 6/9/12 km e 30/50/70 % siano applicate alle unita' giuste.
    I prodotti non configurati restano NaN -> membership 0 (mai inventati)."""
    import numpy as np

    if window is None or not any(rd is not None for rd in products.values()):
        return None, None
    r0, r1, c0, c1 = window
    shape = (int(r1) - int(r0) + 1, int(c1) - int(c0) + 1)
    if shape[0] <= 0 or shape[1] <= 0:
        return None, None
    nan_grid = np.full(shape, np.nan, dtype="float64")
    grids = {}
    any_finite = False
    for name, _key in _STRUCTURE_PRODUCTS:
        rd = products.get(name)
        if rd is None:
            grids[name] = nan_grid
            continue
        g = _crop(window, rd.data)
        if name == "etm":
            g = vs.etm_to_km(g)            # metri -> km (x/1000)
        elif name == "poh":
            g = vs.poh_to_percent(g)       # frazione -> % (x100)
        grids[name] = g
        if not any_finite and bool(np.isfinite(g).any()):
            any_finite = True
    if not any_finite:
        return None, None
    g5 = tuple(grids[n] for n, _k in _STRUCTURE_PRODUCTS)
    return vs.structure_score(*g5), vs.structure_features(*g5)


def _hook_for_candidate(frames, lon, lat, radius_km, hcfg, hook_mod):
    """Hook morfologico sul FOOTPRINT del candidato (ultime N griglie).

    Ogni frame viene ritagliato sulla finestra ±radius_km attorno al
    candidato e la coppia (data, valid_mask) passata a
    hook.hook_score_footprint_detail: finestra assente/fuori griglia ->
    (None, None).

    2026-11-12 — ritorna `(score, features)`: `features` e' il dettaglio
    dell'ULTIMA finestra (core_pixels, bay_wrap_deg, bay_arc_px, concavity,
    intensity, failing_gates, ...). Prima usciva solo lo score e un hook=0.0
    non era attribuibile a un gate (core < 25 px? bay_wrap < 150 deg?)."""
    try:
        n_hist = max(1, int(hcfg.get("history_frames", 3)))
    except (TypeError, ValueError):
        n_hist = 3
    windows = []
    for fr in (frames or [])[-n_hist:]:
        if fr is None:
            return None, None
        win = _candidate_window(fr, lon, lat, radius_km)
        if win is None:
            return None, None
        windows.append((_crop(win, fr.data), _crop(win, fr.valid_mask)))
    if not windows:
        return None, None
    return hook_mod.hook_score_footprint_detail(
        windows, dbz_threshold=hcfg.get("dbz_threshold"))


def _hook_frames(bundle, hcfg):
    """Raster per l'hook morfologico: gli ultimi n_hist frame della TIMELINE.

    1.2.4.26 — con il fetch incrementale `bundle.frames` contiene solo i raster
    scaricati (indici non allineati alla timeline). Se uno dei frame della
    finestra di persistenza e' stato ricostruito dall'archivio delle celle
    (nessun raster), ritorna None: meglio la componente ASSENTE che una
    persistenza su 2 osservazioni spacciata per 3. Senza la mappa
    `raster_by_frame_index` (percorso storico/interi) ritorna `bundle.frames`
    e il comportamento e' quello di sempre."""
    frames = list(getattr(bundle, "frames", []) or [])
    rmap = getattr(bundle, "raster_by_frame_index", None)
    if not isinstance(rmap, dict):
        return frames
    try:
        n_hist = max(1, int(hcfg.get("history_frames", 3)))
    except (TypeError, ValueError):
        n_hist = 3
    total = len(getattr(bundle, "cells_by_frame", []) or [])
    idxs = list(range(max(0, total - n_hist), total))
    if not idxs or any(i not in rmap for i in idxs):
        return None
    return [rmap[i] for i in idxs]


def _structure_summary(cand):
    """Sintesi del descrittore per lo stack severo (campo con fonte)."""
    from radar_engine import severe_stack as ss
    from radar_engine.convective_structure import ROTATION_NULL_REASON
    soi = cand.get("soi")
    return {
        "structure_id": cand.get("structure_id"),
        "soi": ss.field(
            None if soi is None else int(soi),
            "radar_engine.convective_structure (SOI 0-100)",
            "descrittore morfologico interno: nessuna validazione locale, "
            "NON una probabilita'",
            null_reason=None if soi is not None else "soi_not_computed"),
        "level": cand.get("level"),
        "phase": cand.get("phase"),
        "rotation_measurable": False,
        "rotation_null_reason": ROTATION_NULL_REASON,
    }


def _severe_stack_for_candidate(window, products, cappi, env_detail,
                                ot_details, bundle, footprint=None,
                                observed_motion=None, secfg=None,
                                ocfg=None, cappi_meta=None,
                                max_observed_speed_kmh=None,
                                env_null_reason=None, ot_null_reason=None):
    """S1 + S1b + S2 + S2b + S3 del candidato (1.2.4.17 + 1.2.4.18).

    Ogni componente mancante esce con `null_reason`: nessun valore inventato.
    S3 riusa satellite_ot (details gia' calcolati sulla stessa finestra IR).
    S2b (overhang) e S2b/MESH usano `footprint` (maschera della CELLA
    identificata dal cell_id) quando disponibile: nessun matching geometrico
    fra blob. S1b (Bunkers) usa il profilo vento dell'ambiente e il moto
    OSSERVATO dello stesso candidato (velocity_kmh/direction_toward_deg)."""
    from radar_engine import severe_stack as ss

    secfg = secfg or {}
    ocfg = ocfg or {}
    env_layer = ss.environment_layer(env_detail, null_reason=env_null_reason)

    vil = etm = None
    levels = []
    if window is not None:
        if products.get("vil") is not None:
            vil = _crop(window, products["vil"].data)
        if products.get("etm") is not None:
            etm = _crop(window, products["etm"].data)
        for h_km in sorted(cappi or {}):
            rd = cappi[h_km]
            if rd is not None:
                levels.append((h_km, _crop(window, rd.data)))

    # quote termiche: 0 C dal freezing level Open-Meteo, -20 C preferendo
    # l'INTERPOLAZIONE sul profilo T (1.2.4.18), poi l'estrapolazione sul lapse
    h0 = (env_detail or {}).get("freezing_level_m")
    h0_source = ("open-meteo freezing_level_height (ASL)"
                 if h0 is not None else None)
    h20 = (env_detail or {}).get("h20_from_profile_m")
    h20_source = None
    if h20 is not None:
        h20_source = "interpolazione -20 C sul profilo T Open-Meteo"
    else:
        lr = (env_detail or {}).get("lr_700_500")
        h20 = ss.minus20_from_lapse(h0, lr)
        if h20 is not None:
            h20_source = "estrapolazione lineare dal lapse rate 700-500 hPa"

    hail = ss.hail_layer(
        levels, vil, etm, h0_m=h0, h20_m=h20, mask=footprint,
        mesh_table_available=bool(secfg.get("mesh_table_verified", True)),
        mesh_dh_m=float(secfg.get("mesh_dh_m", 1000.0)),
        h0_source=h0_source, h20_source=h20_source,
        slot_iso=(cappi_meta or {}).get("kept_slot_iso"),
        slot_offset_s=(cappi_meta or {}).get("slot_offset_s"),
        v_cold_cfg=(secfg.get("v_cold") or {}))

    # --- S2b: overhang fra i due livelli dichiarati (default 2 e 6 km) ------
    overhang = None
    if secfg.get("overhang_enabled", True):
        low_km = float(ocfg.get("low_km", 2.0))
        high_km = float(ocfg.get("high_km", 6.0))
        low_rd = (cappi or {}).get(low_km)
        high_rd = (cappi or {}).get(high_km)
        lo = _crop(window, low_rd.data) if (low_rd is not None
                                           and window is not None) else None
        hi = _crop(window, high_rd.data) if (high_rd is not None
                                             and window is not None) else None
        overhang = ss.overhang_layer(
            lo, hi, mask=footprint, low_km=low_km, high_km=high_km,
            core_dbz=float(ocfg.get("core_dbz", ss.OVERHANG_CORE_DBZ)),
            strong_dbz=float(ocfg.get("strong_core_dbz", ss.OVERHANG_STRONG_DBZ)),
            slot_iso=(cappi_meta or {}).get("kept_slot_iso"),
            slot_offset_s=(cappi_meta or {}).get("slot_offset_s"))

    # --- S1b: Bunkers RM/LM (descrittore) + scostamento dal moto osservato --
    bunkers = ss.bunkers_layer(
        env_detail=env_detail, observed_motion=observed_motion,
        top_m=float(secfg.get("bunkers_top_m", ss.BUNKERS_TOP_M)),
        deviation=float(secfg.get("bunkers_deviation_ms",
                                  ss.BUNKERS_DEV_MS)),
        max_observed_speed_kmh=max_observed_speed_kmh)

    ot = ss.ot_layer_from_details(
        ot_details, timestamp_iso=getattr(bundle, "radar_timestamp_iso", None),
        null_reason=ot_null_reason)
    # --- S2c: profilo verticale 2/4/6 km per BWER (1.3.0.91) ---------------
    # Stesse griglie CAPPI e stesso footprint di MESH/overhang: nessun dato
    # nuovo. Se il footprint non ha copertura il profilo e' null con motivo.
    bwer_profile = ss.column_profile(levels, mask=footprint)
    return {"environment": env_layer, "hail": hail, "ot": ot,
            "overhang": overhang, "bunkers": bunkers,
            "v_cold": hail.get("v_cold"),
            "cappi_profile": bwer_profile,
            "h0_m": h0, "h20_m": h20, "cappi_levels": len(levels)}


def _read_previous_structures(out_dir):
    """`convective_structures.json` del run precedente (None se assente).

    Va letto PRIMA di `output.write_outputs`, che sovrascrive il file. Serve
    solo alla tendenza di V_cold: nessun'altra parte del motore lo usa."""
    path = os.path.join(out_dir, "convective_structures.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _record_predictions(bundle, config, out_dir):
    """Registro JSONL delle predizioni (1.2.4.17, best-effort).

    Rotazione a `predictions_retention_days` (30) + append. Un errore NON
    cambia l'rc del run: finisce nei warning (stessa politica di history)."""
    try:
        from radar_engine import severe_predictions as pred_mod
    except Exception as exc:                      # pragma: no cover
        bundle.warnings.append(f"severe_predictions import failed: {exc}")
        return None
    secfg = ((config.get("phase2") or {}).get("severe_stack") or {})
    if not secfg.get("predictions_enabled", True):
        return None
    try:
        bundle.severe_predictions = pred_mod.record_predictions(
            bundle, out_dir,
            version=(bundle.engine or {}).get("version"),
            retention_days=int(secfg.get("predictions_retention_days",
                                         pred_mod.RETENTION_DAYS)))
    except Exception as exc:
        bundle.warnings.append(f"severe_predictions failed: {exc}")
    return bundle.severe_predictions


def _flush_environment_usage(bundle):
    """2026-12-20 - riversa in data/state/api_usage.json i contatori delle
    chiamate Open-Meteo di phase2/environment.py (prima escluse dal guardrail).
    Best-effort: un errore finisce nei warning, non cambia l'rc del run."""
    try:
        from radar_engine.phase2 import environment as env_mod
        counts = env_mod.usage_counters()
        if not counts.get("requests"):
            return
        import common
        common.record_api_usage(
            requests=int(counts.get("requests", 0)),
            successful=int(counts.get("successful", 0)),
            failed=int(counts.get("failed", 0)),
            environment=int(counts.get("requests", 0)),
            http_429=int(counts.get("http_429", 0)))
        env_mod.reset_usage_counters()
    except Exception as exc:
        bundle.warnings.append(f"environment usage accounting failed: {exc}")


def _phase2_evaluate(bundle, config):
    """Fase 2 (additivo): sub-layer A1 -> indice v2 + stack severo PER CANDIDATO.

    Policy: ogni sotto-layer e' OPZIONALE; errore/dato assente -> warning in
    bundle.warnings + sub-score None PER IL CANDIDATO toccato (mai crash del
    run, nessun dato inventato). Da B2 hook/struttura/ambiente/fulmini sono
    calcolati sulla FINESTRA LOCALE del candidato (footprint ±km, cache per
    slot/bucket condivise fra i candidati); l'OT (0.5.0) usa il prodotto DPC
    IR_108 e satellite_ot sulla finestra del candidato. L'SSI v2 rinormalizza
    i pesi sui componenti presenti (aggregate). I candidati Fase 1 sono solo
    ARRICCHITI: ssi/level/... e bundle.status restano intatti (lo status e'
    gia' calcolato alla riga 85 del pipeline, prima di questo layer)."""
    p2_cfg = config.get("phase2") or {}
    cs_cfg = config.get("convective_structure") or {}
    timers = _stage_timers(bundle)
    warnings = bundle.warnings
    if not p2_cfg.get("enabled"):
        bundle.phase2 = {"status": "disabled", "warnings": warnings}
        return
    candidates = getattr(bundle, "convective_structures", None) or []
    if not candidates:
        warnings.append("phase2: no candidates")
        bundle.phase2 = {"status": "unavailable", "warnings": warnings}
        return
    try:
        from radar_engine import phase2 as p2_mod
        from radar_engine import severe_stack as severe_stack_mod
        from radar_engine.phase2 import (aggregate, environment, hook,
                                         lightning, lightning_afa, satellite_ot,
                                         vertical_structure)
    except Exception as exc:
        warnings.append(f"phase2 import failed: {exc}")
        bundle.phase2 = {"status": "unavailable", "warnings": warnings}
        return

    result = {"status": "unavailable", "version": p2_mod.PHASE2_VERSION,
              "warnings": warnings}
    bundle.phase2 = result
    frames = list(getattr(bundle, "frames", []) or [])

    # --- 1.2.4.20: CLOCK INIETTATO (replay --as-of) -------------------------
    # Unica sorgente di tempo anche qui: in replay l'istante e' fisso, e le
    # sorgenti che non hanno archivio storico vengono DICHIARATE assenti
    # invece di essere lette da oggi.
    p2_clock = clock_mod.from_config(config)
    replay = p2_clock.replay
    as_of_ms = p2_clock.now_ms() if replay else None
    as_of_mode = getattr(bundle, "as_of_mode", None)

    def _degrade(field, reason, detail=None, count=None):
        """Registra una degradazione dovuta alla modalita' replay (una voce
        per campo+motivo, con il numero di candidati/valori toccati)."""
        if not replay or as_of_mode is None:
            return
        for item in as_of_mode["degraded"]:
            if item.get("field") == field and item.get("null_reason") == reason:
                if count is not None:
                    item["count"] = max(item.get("count") or 0, int(count))
                if detail:
                    item["detail"] = detail
                return
        entry = {"field": field, "null_reason": reason}
        if count is not None:
            entry["count"] = int(count)
        if detail:
            entry["detail"] = detail
        as_of_mode["degraded"].append(entry)

    # --- CONFIG (raggi finestra per-candidato + finestra fulmini) ----------
    hcfg = p2_cfg.get("hook") or {}
    scfg = p2_cfg.get("structure") or {}
    ecfg = p2_cfg.get("environment") or {}
    lcfg = p2_cfg.get("lightning") or {}
    otcfg = p2_cfg.get("ot") or {}
    # 1.2.4.18: blocchi dello stack severo (overhang da struttura, Bunkers e
    # tabella di Witt da severe_stack).
    stack_cfg = p2_cfg.get("severe_stack") or {}
    ocfg = scfg.get("overhang") or {}
    # R1: i default di fallback dei raggi NON sono magic numbers, ma i valori
    # base di config.CONFIG["phase2"] (fonte unica); usati solo se la chiave
    # manca nel blocco iniettato.
    hook_radius = float(hcfg.get(
        "footprint_radius_km", CONFIG["phase2"]["hook"]["footprint_radius_km"]))
    struct_radius = float(scfg.get(
        "local_radius_km", CONFIG["phase2"]["structure"]["local_radius_km"]))
    ltg_radius = float(lcfg.get("radius_km", 30.0))
    ot_radius = float(otcfg.get(
        "footprint_radius_km", CONFIG["phase2"]["ot"]["footprint_radius_km"]))
    try:
        ltg_min_strikes = int(lcfg.get("min_strikes", 1))
    except (TypeError, ValueError):
        ltg_min_strikes = 1
    env_enabled = bool(ecfg.get("enabled", True))
    # 1.2.4.26: raster per l'hook calcolati UNA volta (stessa finestra per
    # tutti i candidati); None = finestra di persistenza incompleta.
    hook_frames = _hook_frames(bundle, hcfg)

    def _warn(msg):
        """Warning deduplicato (i layer per-candidato girano N volte)."""
        if msg not in warnings:
            warnings.append(msg)

    # --- STRUTTURA + IR_108: prodotti DPC scaricati UNA VOLTA (rif. VMI) ----
    products = {}
    ir_rd = None
    cappi = {}
    cappi_summary = {}
    cappi_by_name = {}
    dpc_bundle = None
    if frames:
        # 2026-11-12 — BUNDLE ALLINEATO: VIL/ETM/POH/SRI chiesti allo STESSO
        # productDate di OGNI frame della timeline (non piu' "l'ultimo
        # prodotto" di ciascun tipo). Un prodotto che arriva da uno slot
        # diverso porta `skew_s`; se |skew| >= 300 s e' `stale_for_frame` e
        # non entra nelle feature di quel frame. Il QC (sentinelle per
        # prodotto, pixel validi/fuori dominio, mancanti) e' in
        # preprocess.qc_product/qc_bundle.
        bcfg = scfg.get("bundle") or {}
        if bcfg.get("enabled", True):
            specs = {
                "vil": scfg.get("product_vil"),
                "etm": scfg.get("product_etm"),
                "poh": scfg.get("product_poh"),
                "sri": scfg.get("product_sri"),
            }
            wanted = bcfg.get("products")
            if wanted:
                specs = {n: specs.get(n) for n in wanted if n in specs}
            slots_ms = (getattr(bundle, "frame_slots_ms", None)
                        or [int(r.time_ms) for r in frames])
            ref_rasters = {int(r.time_ms): r for r in (
                getattr(bundle, "dpc_frames", None) or frames)}
            # 1.3.0.90 — TENDENZE PER CELLA: per dvil_dt/detm_dt servono i raster
            # VIL/ETM del frame corrente E dello slot precedente. Il bundle li
            # scarica gia' per ogni slot ma li rilascia subito: qui si trattengono
            # solo gli ultimi 3 slot per vil/etm, non l'intera matrice.
            # `poh`/`sri` mantengono il default storico.
            ref_slot_keep = int(frames[-1].time_ms)
            _slot_set = sorted(set(int(s) for s in slots_ms) | {ref_slot_keep})
            # Ultimi 3 slot (lo stesso lookback di phase2): coprono le strutture
            # che non sono sull'ultimo frame, cosi' dvil_dt/detm_dt non restano
            # null per un raster rilasciato quando il dato esiste.
            _trend_slots = set(_slot_set[-3:])
            _keep_non_ref = set(bcfg.get("retain_non_reference")
                                or ["poh", "sri"])

            def _retain_for_trends(name, slot):
                slot = int(slot)
                if name in _keep_non_ref:
                    return True
                if name in ("vil", "etm") and slot in _trend_slots:
                    return True
                return slot == ref_slot_keep

            dpc_bundle = fetch.fetch_product_bundle(
                config, slots_ms, specs, warnings=warnings,
                reference_slot_ms=frames[-1].time_ms,
                reference_rasters=ref_rasters,
                retain=_retain_for_trends)
            bundle.dpc_bundle = dpc_bundle
        # 1.2.4.26 — ORDINE: prima i prodotti di struttura (VIL/ETM/POH, 3 file),
        # poi il GATE di plausibilita' grandine, poi i CAPPI. Il set completo da
        # 10 livelli (MESH) si scarica solo se il gate lo giustifica; low/high
        # (overhang + struttura verticale) si scaricano SEMPRE.
        products = _fetch_structure_products(config, scfg,
                                             frames[-1].data.shape, warnings,
                                             cappi_rd=None,
                                             ref_time_ms=frames[-1].time_ms,
                                             replay=replay,
                                             product_bundle=dpc_bundle)
        gate = _hail_plausibility_gate(products, scfg)
        v3d = _validate_3d_state(config)
        if v3d is not None:
            # Gate CONTROFATTUALE: si calcola comunque, riabilitandolo su una
            # copia, per poter dichiarare quanti run avrebbero ricevuto solo
            # 2 CAPPI. NON viene applicato: in validazione servono sempre 10.
            counter = _hail_plausibility_gate(
                products,
                dict(scfg, hail_gate=dict(scfg.get("hail_gate") or {},
                                          enabled=True)))
            gate = dict(gate)
            gate["validation_counterfactual"] = counter
            gate["reason"] = "validate_3d_forced_full_set"
            gate["fetch_full_set"] = True
        if gate["evaluated"] and not gate["fetch_full_set"]:
            warnings.append(
                "phase2 cappi: set completo (10 livelli) NON scaricato — gate "
                "grandine: VIL density max {:.3f} g/m3 < {:.1f} g/m3 "
                "({}). MESH -> null; overhang resta su CAPPI_2/CAPPI_6.".format(
                    gate["max_vil_density_g_m3"], gate["threshold_g_m3"],
                    gate["reason"]))
        # In validazione si forza mesh_levels_enabled anche se un chiamante
        # diretto di _run non ha applicato _apply_validate_3d: il set completo
        # non puo' dipendere da una chiave di config dimenticata.
        cappi_scfg = (dict(scfg, mesh_levels_enabled=True)
                      if v3d is not None else scfg)
        # 1.3-CAPPI-SELETTIVO: il trigger e' ADDITIVO al gate grandine.
        # Priorita' invariata: gate PASSA -> 10 CAPPI come prima. Solo se il
        # gate NON passa puo' scattare il set da 4 per il volume 3D.
        trig = _candidate_cappi_trigger(bundle, scfg)
        if gate["fetch_full_set"]:
            cappi_mode = "full_set_hail_gate"
            trig_levels = None
        elif trig["value"]:
            cappi_mode = "candidate_4"
            trig_levels = trig["levels_km"]
            warnings.append(
                "phase2 cappi: gate grandine negativo ma cella convettiva "
                "candidata con SOI max {} >= {} — 4 CAPPI ({}) per il volume "
                "3D; MESH/overhang restano su low/high (2 livelli).".format(
                    trig.get("max_soi"), trig["threshold_soi"],
                    trig["levels_km"]))
        else:
            cappi_mode = "low_high"
            trig_levels = None
        cappi, cappi_by_name, cappi_summary = _fetch_cappi_levels(
            config, cappi_scfg, frames[-1], warnings,
            full_set=gate["fetch_full_set"],
            validation_mode=v3d is not None,
            levels_km=trig_levels)
        cappi_summary["candidate_trigger"] = trig
        cappi_summary["cappi_mode"] = cappi_mode
        # 1.3-CAPPI-SELETTIVO: i 4 livelli extra alimentano SOLO il volume 3D.
        # Lo stack severo continua a vedere i 2 livelli low/high di sempre:
        # MESH/overhang/severita' restano byte-identici al baseline.
        severe_cappi = cappi
        if cappi_mode == "candidate_4":
            _full_map = _cappi_product_map(
                dict(cappi_scfg, mesh_levels_enabled=True))
            _low = str(cappi_scfg.get("product_low"))
            _high = str(cappi_scfg.get("product_high"))
            _keep = {h for h, n in _full_map.items() if n in (_low, _high)}
            severe_cappi = {h: rd for h, rd in cappi.items() if h in _keep}
        # 1.3 — VOLUME 3D: il set CAPPI gia' allineato alla VMI e la VMI stessa
        # sono gia' in memoria qui. Li teniamo sul bundle per il publisher, che
        # gira in _run() DOPO il gate dry-run: nessuna seconda richiesta di
        # rete, nessun dato inventato. Se il gate grandine ha preso solo 2
        # livelli, il publisher degrada a `cappi_levels_lt_4` con motivo.
        bundle._volume_cappi = dict(cappi)
        bundle._volume_ref_rd = frames[-1]
        bundle._volume_vmi_rd = frames[-1]
        cappi_summary["hail_gate"] = gate
        if v3d is not None:
            cappi_summary["validate_3d"] = {
                "enabled": True,
                "force_full_cappi": True,
                "strict_product_date": v3d["strict_product_date"],
                "gate_would_have_fetched_full_set": bool(
                    (gate.get("validation_counterfactual") or {})
                    .get("fetch_full_set")),
            }
        # 1.2.4.26 — livelli CAPPI EFFETTIVAMENTE disponibili dopo il gate
        # (full set o solo low/high) e dopo gli scarti per slot/shape: e' il
        # numero che severe_stack legge per decidere se MESH e' calcolabile
        # (`cappi_levels<4`). Senza questo campo il verdetto del gate non e'
        # controllabile dal pubblicato (vedi output._cappi_fetch_summary).
        cappi_summary["cappi_levels"] = sum(
            1 for rd in cappi.values() if rd is not None)
        # low/high per la struttura verticale: stessi controlli di shape che
        # _fetch_structure_products applicava quando riceveva `cappi_rd`.
        for _name, _key in (("low", "product_low"), ("high", "product_high")):
            _product = scfg.get(_key)
            _rd = cappi_by_name.get(str(_product)) if _product else None
            if _rd is None:
                products[_name] = None
            elif tuple(_rd.data.shape) != tuple(frames[-1].data.shape):
                warnings.append(f"phase2 structure {_name}: shape mismatch")
                products[_name] = None
            else:
                products[_name] = _rd
        if not any(rd is not None for rd in products.values()):
            warnings.append("phase2 structure: no products available")
        # OVERSHOOTING TOP: frame IR_108 (stessa griglia TM della VMI).
        with timers.stage("fetch_ir108"):
            ir_rd = _fetch_ir108(config, otcfg, frames[-1], warnings,
                                 replay=replay)
        if replay:
            if ir_rd is None:
                _degrade("ot", "ir108_history_unavailable")
            for _name in ("vil", "etm", "poh"):
                if products.get(_name) is None:
                    _degrade(_name, "product_not_archived_for_as_of")
    else:
        warnings.append("phase2 structure: no frames")
        ir_rd = None
    result["cappi_fetch"] = cappi_summary

    # --- FULMINI: AFA EUMETSAT (MTG LI) + vecchio feed come SONDA dichiarata --
    # MISURA 2026-11-11: il feed DPC LGT/lgt_5min_*.bin risponde 403 su 12/12
    # slot (findLastProductByType?type=LGT -> 404, downloadProduct LGT -> 400):
    # in produzione `lightning` era null su 4/4 strutture. La sorgente primaria
    # e' ora l'AFA di MTG-I via EUMETView WMS (HTTP 200 senza token, archivio
    # dal 2025-05-30, passo 5 min): UNA richiesta per run. Il vecchio feed si
    # interroga SOLO se l'AFA non e' disponibile, con UNA sonda (niente
    # backoff): il costo in 403 scende da 12 richieste a 0 (1 se l'AFA e' giu').
    afa_cfg = lcfg.get("afa") or {}
    afa_frame = None
    afa_null_reason = None
    if bool(afa_cfg.get("enabled", True)):
        try:
            with timers.stage("lightning_afa"):
                afa_frame = lightning_afa.fetch_afa(
                    now_ms=p2_clock.now_ms(),
                    bbox=afa_cfg.get("bbox"),
                    width=afa_cfg.get("grid_px"),
                    height=afa_cfg.get("grid_px"),
                    wms_url=afa_cfg.get("wms_url"),
                    layer=afa_cfg.get("layer"),
                    max_backoff_steps=afa_cfg.get("max_backoff_steps"),
                    timeout_s=afa_cfg.get("timeout_s"),
                    throttle_s=afa_cfg.get("throttle_s"),
                    cache_dir=afa_cfg.get("cache_dir"))
        except lightning_afa.AfaFetchError as exc:
            afa_null_reason = str(exc)
            warnings.append(f"phase2 lightning AFA: {exc}")
        except Exception as exc:            # guasto imprevisto -> campo null
            afa_null_reason = f"afa_failed:{exc.__class__.__name__}"
            warnings.append(f"phase2 lightning AFA failed: {exc}")
    else:
        afa_null_reason = "afa_disabled"

    # Vecchio feed: SOLO sonda singola, e solo se l'AFA non ha dato un frame.
    # In replay l'AFA usa l'archivio storico (2025-05-30 -> oggi) mentre il
    # vecchio feed non ha archivio: nessuna sonda in --as-of.
    ltg_slots = []
    legacy_probe = None
    if afa_frame is None and replay:
        _degrade("lightning", "lightning_history_unavailable")
        warnings.append("phase2 lightning: modalita' --as-of senza AFA per "
                        "quell'istante (lightning_history_unavailable)")
    elif afa_frame is None and bool(afa_cfg.get("legacy_fallback", True)):
        # La sonda e' DICHIARATA prima dell'esito: costo massimo 1 richiesta.
        warnings.append("phase2 lightning: AFA non disponibile -> sonda "
                        "singola sul vecchio feed DPC (1 richiesta, "
                        "nessun backoff)")
        try:
            with timers.stage("lightning_legacy_probe"):
                legacy_slot = lightning.fetch_ltg(
                    epoch_ms=lightning.ltg_epoch_floor(now_ms=p2_clock.now_ms()))
            ltg_slots = [legacy_slot["strikes"]]
            legacy_probe = "ok"
        except lightning.LightningFetchError as exc:
            legacy_probe = str(exc)
            warnings.append(f"phase2 lightning legacy probe: {exc}")
        except Exception as exc:            # guasto imprevisto -> slot assente
            legacy_probe = f"failed:{exc.__class__.__name__}"
            warnings.append(f"phase2 lightning legacy probe failed: {exc}")

    # --- LAYER PER CANDIDATO: hook/struttura/fulmini/ambiente ---------------
    # Cache condivise: env per bucket (0.1 gradi), fulmini per slot epoch ->
    # N candidati = UNA chiamata per bucket/slot. Ogni sub-valore finisce
    # sul SINGOLO candidato (chiavi lette dai chip dell'app).
    env_cache = {}
    env_errors = {}          # 1.2.4.20: motivo reale del fallimento per bucket
    env_bucket_deg = ecfg.get("cache_grid_deg", environment.ENV_CACHE_GRID_DEG)
    env_failures = 0
    no_position = False
    for c in candidates:
        pos = _candidate_position(c)
        if pos is None:
            no_position = True
            lon = lat = None
        else:
            lon, lat = pos

        # Finestra struttura sul riferimento (ultima VMI): hook usa la sua
        # propria finestra per ciascuno degli ultimi frame della storia.
        window = (_candidate_window(frames[-1], lon, lat, struct_radius)
                  if frames and lon is not None else None)

        hook_score = None
        hook_features = None
        if lon is not None:
            try:
                hook_score, hook_features = _hook_for_candidate(
                    hook_frames, lon, lat, hook_radius, hcfg, hook)
            except Exception as exc:
                _warn(f"phase2 hook failed: {exc}")

        structure_score = None
        structure_feats = None
        if window is not None:
            try:
                structure_score, structure_feats = _structure_at_window(
                    products, window, vertical_structure)
            except Exception as exc:
                _warn(f"phase2 structure failed: {exc}")

        # Overshooting top: finestra IR del candidato -> score + dettagli.
        ot_score = None
        ot_details = None
        if ir_rd is not None and lon is not None and frames:
            ot_window = _candidate_window(frames[-1], lon, lat, ot_radius)
            if ot_window is not None:
                try:
                    ctt = _crop(ot_window, ir_rd.data)
                    vm = (_crop(ot_window, ir_rd.valid_mask)
                          if ir_rd.valid_mask is not None else None)
                    if ctt.size:
                        ot_details = satellite_ot.evaluate_ir_ot(
                            ctt, valid_mask=vm,
                            pixel_area_km2=ir_rd.pixel_area_km2,
                            ctt_threshold_c=otcfg.get("ctt_threshold_c"),
                            anvil_threshold_c=otcfg.get("anvil_threshold_c"),
                            anomaly_threshold_c=otcfg.get(
                                "anomaly_threshold_c"),
                            ring_radius_px=otcfg.get("ring_radius_px"),
                            ring_directions=otcfg.get("ring_directions"),
                            min_anvil_samples=otcfg.get("min_anvil_samples"),
                            erosion_kernel=otcfg.get("erosion_kernel"))
                        if not ot_details.get("valid_pixels"):
                            ot_details = None    # nessun pixel valido
                        else:
                            ot_score = ot_details.get("score")
                except Exception as exc:
                    _warn(f"phase2 ot failed: {exc}")
                    ot_score = None
                    ot_details = None

        lightning_score = None
        if lon is not None and ltg_slots:
            try:
                counts = [(lightning.count_strikes_in_radius(
                    s, lon, lat, ltg_radius) if s is not None else None)
                    for s in ltg_slots]
                lightning_score = lightning.lightning_spatial_score(
                    counts, min_strikes=ltg_min_strikes)
            except Exception as exc:
                _warn(f"phase2 lightning failed: {exc}")

        env_score = None
        env_detail = None
        if env_enabled and lon is not None:
            detail = None
            try:
                detail = environment.evaluate_environment_cached(
                    lat, lon, cache=env_cache, grid_deg=env_bucket_deg,
                    timeout_s=ecfg.get("timeout_s"), as_of_ms=as_of_ms,
                    errors=env_errors)
            except Exception as exc:
                _warn(f"phase2 environment failed: {exc}")
            if detail is None:
                env_failures += 1
            else:
                env_score = detail.get("env_score")
                env_detail = detail
                if result.get("environment") is None:
                    result["environment"] = {
                        "scp": detail.get("scp"), "stp": detail.get("stp"),
                        "ship": detail.get("ship"),
                        "env_score": detail.get("env_score"),
                        "completeness": detail.get("completeness"),
                        "partial": detail.get("partial"),
                        "position": [lon, lat],
                        "bucket": list(environment.cache_bucket(
                            lat, lon, env_bucket_deg)),
                    }

        c["hook"] = hook_score
        c["hook_features"] = hook_features
        c["structure"] = structure_score
        if structure_feats is None:
            c["structure_features"] = None
        else:
            # 'poc' e' il refuso storico di 'poh' (Probability Of Hail): alias
            # emesso con lo stesso valore per compatibilita' con A3.
            c["structure_features"] = dict(structure_feats,
                                            poc=structure_feats.get("poh_max"))
        c["ot"] = ot_score
        c["ot_details"] = ot_details
        c["lightning"] = lightning_score
        # AFA (2026-11-11): area con scariche accumulate, NON un conteggio.
        # value True/False/None + null_reason, source e reference dichiarati.
        c["lightning_afa"] = lightning_afa.field_for_candidate(
            afa_frame, lon, lat, ltg_radius, null_reason=afa_null_reason)
        _afa = c["lightning_afa"]
        _px = _afa.get("active_pixels")
        _ref = float((lcfg.get("afa") or {}).get("activity_ref_px") or 600.0)
        _afa["activity_0_100"] = (
            round(100.0 * min(1.0, max(0.0, float(_px)) / _ref), 1)
            if _px is not None and not isinstance(_px, bool) else None)
        _afa["activity_reference"] = (
            "100*min(1, active_pixels/600); SCELTA INGEGNERISTICA NON TARATA "
            "su etichette indipendenti — descrittore, NON componente soi_v2")
        c["env"] = env_score
        c["env_scp"] = env_score        # chip 'Env' (0-100; SCP grezzo sopra)
        if replay:
            # Visibilita' PER CAMPO del motivo (replay): il dato non esiste in
            # archivio, non e' "assente nel payload di oggi".
            c["as_of_null_reasons"] = {
                "environment": (None if env_detail is not None
                                else "environment_unavailable_for_as_of"),
                "lightning": (None if lightning_score is not None
                              else "lightning_history_unavailable"),
                "ot": (None if ot_score is not None
                       else "ir108_history_unavailable"),
            }

        # --- STACK SEVERO (1.2.4.17 + 1.2.4.18): S1/S1b/S2/S2b/S3 -----------
        footprint = None
        fp_source = "candidate_window"
        fp_pixels = None
        has_ident = (c.get("cell_id") is not None
                     or c.get("storm_object_id") is not None)
        if window is not None and has_ident:
            try:
                fp_win, fp_mask, fp_src = _cell_footprint(
                    bundle, c, config, target_window=window)
            except Exception as exc:
                _warn(f"phase2 footprint failed: {exc}")
                fp_win, fp_mask, fp_src = None, None, "footprint_error"
            if fp_mask is not None:
                footprint = fp_mask
                fp_source = fp_src
                fp_pixels = int(fp_mask.sum())
            else:
                fp_source = "candidate_window ({})".format(fp_src)
        try:
            parts = _severe_stack_for_candidate(
                window, products, severe_cappi, env_detail, ot_details, bundle,
                footprint=footprint,
                observed_motion={"velocity_kmh": (c.get("motion") or {}).get(
                                     "velocity_kmh"),
                                 "direction_toward_deg": (
                                     c.get("motion") or {}).get(
                                         "direction_toward_deg")},
                secfg=stack_cfg, ocfg=ocfg, cappi_meta=cappi_summary,
                max_observed_speed_kmh=((config.get("storm") or {}).get(
                    "motion") or {}).get("max_validated_velocity_kmh"),
                env_null_reason=("environment_unavailable_for_as_of"
                                 if (replay and env_detail is None) else None),
                ot_null_reason=("ir108_history_unavailable"
                                if (replay and ot_details is None
                                    and ir_rd is None) else None))
            from radar_engine import severe_stack as _severe
            c["severe_stack"] = _severe.combine(
                structure=_structure_summary(c), hail=parts["hail"],
                environment=parts["environment"], ot=parts["ot"],
                overhang=parts["overhang"], bunkers=parts["bunkers"],
                v_cold=parts.get("v_cold"))
            c["hail"] = parts["hail"]
            c["overhang"] = parts["overhang"]
            c["bunkers"] = parts["bunkers"]
            _vc = parts.get("v_cold")
            if not isinstance(_vc, dict):
                _vc = {"null_reason": "v_cold_not_computed",
                       "source": v_cold_mod.V_COLD_SOURCE,
                       "reference": v_cold_mod.V_COLD_REFERENCE}
            c["v_cold"] = _vc
            c.update(v_cold_mod.flatten(_vc))
            c["v_cold_null_reason"] = _vc.get("null_reason")
            c["cappi_profile"] = parts.get("cappi_profile")
            c["footprint"] = {"source": fp_source, "pixels": fp_pixels}
        except Exception as exc:
            _warn(f"phase2 severe_stack failed: {exc}")
            c["severe_stack"] = None
            c["hail"] = None
            c["overhang"] = None
            c["bunkers"] = None
            c["v_cold"] = {"null_reason": "severe_stack_exception",
                           "source": v_cold_mod.V_COLD_SOURCE,
                           "reference": v_cold_mod.V_COLD_REFERENCE}
            c.update(v_cold_mod.flatten(c["v_cold"]))
            c["v_cold_null_reason"] = "severe_stack_exception"
            c["cappi_profile"] = None
            c["footprint"] = {"source": fp_source, "pixels": fp_pixels}

        # --- 2026-11-21: CONTESTO NWP vs OSSERVAZIONE RADAR (campi nuovi) ---
        # Due campi AGGIUNTIVI: nessun campo esistente rimosso o rinominato.
        # Il contesto NWP e' SEPARATO: non entra nella confidenza del radar.
        radar_valid_iso = frames[-1].time_iso if frames else None
        c["nwp_environment_context"] = _build_nwp_environment_context(
            severe_stack_mod, env_detail, radar_valid_iso)
        c["radar_observed_class"] = _build_radar_observed_class(
            severe_stack_mod, c)

        # --- 2026-11-12: PIOGGIA (SRI) e GRANDINE (POH) dal bundle ----------
        # Feature calcolate dai prodotti GIA' allineati (nessuna richiesta
        # HTTP): maschera della cella del frame del candidato; un prodotto
        # mancante/stale -> null + motivo, mai 0.
        try:
            rain_feat, poh_feat = _rain_hail_for_candidate(
                bundle, c, dpc_bundle, config, warnings)
        except Exception as exc:
            _warn(f"phase2 rain/hail features failed: {exc}")
            rain_feat = _rain_null(
                "feature_error:{}".format(exc.__class__.__name__))
            poh_feat = _poh_null(
                "feature_error:{}".format(exc.__class__.__name__))
        c["rain"] = rain_feat
        _attach_poh_to_hail(c, poh_feat)

        # --- 1.3.0.90: HRD DPC AFFIANCATO + TENDENZE TEMPORALI -------------
        # `hrd` e' un campo di CONFRONTO: non entra in SOI/severe_stack e non
        # sostituisce nessun indice del motore. I tre delta sono differenze
        # euleriane al centroide fra due slot consecutivi, con finestra e motivo.
        try:
            c["hrd"] = hrd_mod.match_candidate(
                c, getattr(bundle, "hrd", None))
        except Exception as exc:
            _warn("hrd match failed: %s" % exc)
            c["hrd"] = {
                "value": None,
                "null_reason": "hrd_match_error:%s" % exc.__class__.__name__,
                "source": hrd_mod.SOURCE,
                "reference": hrd_mod.REFERENCE,
                "not_replacement": True,
            }
        try:
            _cand_slot = _candidate_frame_ms(bundle, c)
            c.update(trends_mod.build_cell_trends(
                c, _cand_slot,
                getattr(bundle, "dpc_frames", None) or frames,
                dpc_bundle))
        except Exception as exc:
            _warn("cell trends failed: %s" % exc)
            c["dvim_dt"] = {
                "value": None, "null_reason": "trend_error:%s"
                % exc.__class__.__name__, "source": trends_mod.VMI_SOURCE,
                "reference": trends_mod.REFERENCE_VMI}
            c["dvil_dt"] = {
                "value": None, "null_reason": "trend_error:%s"
                % exc.__class__.__name__, "source": trends_mod.VIL_SOURCE,
                "reference": trends_mod.REFERENCE_VIL}
            c["detm_dt"] = {
                "value": None, "null_reason": "trend_error:%s"
                % exc.__class__.__name__, "source": trends_mod.ETM_SOURCE,
                "reference": trends_mod.REFERENCE_ETM}

    # Riepilogo verificabile delle tendenze (nessun dato raw in latest.json).
    result["cell_trends"] = trends_mod.summarize(candidates)

    # --- AFA: riepilogo del frame (una voce per run, non per candidato) ------
    afa_values = [(c.get("lightning_afa") or {}).get("value")
                  for c in candidates]
    result["lightning_afa"] = dict(
        lightning_afa.frame_summary(afa_frame) or {
            "slot_iso": None, "active_pixels": None, "area_km2": None,
            "cells_0p1": None, "source": lightning_afa.SOURCE,
            "reference": lightning_afa.REFERENCE},
        null_reason=afa_null_reason,
        candidates_total=len(candidates),
        candidates_known=sum(1 for v in afa_values if v is not None),
        candidates_active=sum(1 for v in afa_values if v is True),
        legacy_probe=legacy_probe)

    if no_position:
        _warn("phase2: candidate without valid position -> per-cell layers None")
    if env_failures:
        _warn(f"phase2 environment: {env_failures} candidate bucket(s) "
              "without data")

    # --- STATUS: componenti presenti su ALMENO UN candidato -----------------
    comps = {name: sum(1 for c in candidates if c.get(name) is not None)
             for name in _PHASE2_COMPONENTS}
    result["components_status"] = comps
    present = sum(1 for v in comps.values() if v)
    result["status"] = ("ok" if present == len(_PHASE2_COMPONENTS)
                        else "partial" if present else "unavailable")

    # --- SSI v2 per candidato (pesi rinormalizzati sui presenti) ------------
    weights = (p2_cfg.get("aggregate") or {}).get("weights")
    from radar_engine.convective_structure import derive_confidence
    try:
        for c in candidates:
            v2 = aggregate.aggregate_ssi_v2(
                float(c.get("soi") or 0.0), c.get("hook"), c.get("structure"),
                c.get("env"), c.get("ot"), c.get("lightning"), weights=weights)
            c["soi_v2"] = v2["soi_v2"]
            # 2026-11-12 — DETTAGLIO PUBBLICATO: un soi_v2 senza i pesi usati e
            # senza i componenti esclusi non e' verificabile dal record.
            c["soi_v2_detail"] = _soi_v2_detail(v2)
            # A (1.2.4.17): la confidenza si RICALCOLA con la copertura dati
            # nota invece di restare la costante "low".
            # 2026-11-21 (capitolato): la copertura della CONFIDENZA dell'
            # osservazione radar conta SOLO i descrittori osservati. `env` e'
            # il contesto NWP previsto: la sua presenza NON puo' far salire la
            # confidenza del radar. SOI/SOI_v2 e components_status qui sopra
            # restano intatti (descrittori separati; env pesa 0.08 in soi_v2).
            cov, present, _nkeys = radar_observation_coverage(c)  # #5: env escluso
            conf = derive_confidence(
                gates=c.get("gates") or {},
                n_points=int(c.get("n_points") or 0),
                coverage=cov,
                cfg=cs_cfg)
            c["confidence"] = conf["confidence"]
            c["confidence_detail"] = conf
    except ValueError as exc:
        warnings.append(f"phase2 aggregate weights invalid: {exc}")

    # --- 1.2.4.20: RIEPILOGO REPLAY (as_of_mode) ----------------------------
    if replay and as_of_mode is not None:
        # Ambiente: sorgente DICHIARATA, con l'esito reale della richiesta.
        if env_failures:
            reasons = sorted(set(env_errors.values()))
            _degrade("environment", "environment_unavailable_for_as_of",
                     detail=("; ".join(reasons))[:500],
                     count=env_failures)
            as_of_mode["environment_source"] = (
                "archive-api.open-meteo.com (non utilizzabile: "
                + ", ".join(sorted({r.split(":", 1)[-1] for r in reasons}))
                + ")")
        elif env_cache:
            as_of_mode["environment_source"] = (
                "archive-api.open-meteo.com (ERA5)")
        # MESH: conseguenza a valle dell'ambiente assente (quote termiche).
        mesh_null = 0
        for _c in candidates:
            _mesh = (((_c.get("hail") or {}).get("mesh_mm")) or {})
            if (_mesh.get("value") is None
                    and _mesh.get("null_reason") == "thermal_levels_missing"):
                mesh_null += 1
        if mesh_null:
            _degrade("hail.mesh_mm", "thermal_levels_missing", count=mesh_null,
                     detail=("conseguenza di environment_unavailable_for_as_of: "
                             "h0 e H(-20 C) vengono dal profilo termico NWP"))
        result["as_of_mode"] = as_of_mode


def _incremental_allow_replay(config):
    """True solo se il collaudo lo chiede esplicitamente.

    In `--as-of` il motore non riusa l'archivio: un replay deterministico non
    deve dipendere da uno stato live (1.2.4.20). L'interruttore esiste per il
    collaudo A/B (stesso slot con e senza riuso) ed e' OFF per default:
    accenderlo rompe la garanzia di replay, quindi non va usato in produzione.
    """
    return bool(((config.get("source") or {}).get("incremental_fetch") or {})
                .get("allow_replay", False))


def _run(config, out_dir, product, max_frames, dry_run, history_dir=None,
         clock=None, skip_nowcast=False):
    """Esegue il pipeline e pubblica i tempi per stadio (2026-11-12).

    Wrapper sottile: crea i `StageTimers`, installa i wrapper delle funzioni
    di altri moduli per la sola durata del run (`instrument()` li ripristina
    all'uscita: nessuna patch permanente), delega a `_run_pipeline` e chiude
    la misura. La FIRMA resta identica a prima: i chiamanti e i test che
    sostituiscono `main._run` non cambiano. `skip_nowcast` (default False) e'
    l'unica aggiunta (1.3.1.24): il nowcast ha un workflow dedicato."""
    timers = StageTimers()
    with timers.instrument():
        bundle, rc = _run_pipeline(config, out_dir, product, max_frames,
                                   dry_run, history_dir=history_dir,
                                   clock=clock, timers=timers,
                                   skip_nowcast=skip_nowcast)
    timers.stop()
    bundle._stage_timers = timers
    # Tabella FINALE (include write_outputs/history/predictions): il file e'
    # gia' scritto, quindi `main()` la persiste con output.write_timings.
    bundle.timings_ms = timers.snapshot()
    _log_timings(timers)
    return bundle, rc


def _run_pipeline(config, out_dir, product, max_frames, dry_run,
                  history_dir=None, clock=None, timers=None,
                  skip_nowcast=False):
    timers = timers or _NULL_TIMERS
    clock = clock if isinstance(clock, clock_mod.Clock) else \
        clock_mod.from_config(config)
    clock_mod.inject(config, clock)
    period_s = None
    try:
        period_s = int((config.get("source") or {}).get("period_s") or 300)
    except (TypeError, ValueError):
        period_s = 300
    as_of_mode = clock.describe(period_s)
    bundle = models.EngineBundle("ok", clock.now_iso(), output.SOURCE_LABEL)
    bundle.engine = _engine_meta()
    bundle.as_of_mode = as_of_mode
    # Il bundle porta con se' i timers: `_phase2_evaluate` li legge da qui
    # (nessuna firma nuova per i test che la chiamano direttamente).
    bundle._stage_timers = timers

    # ---- FECTH + VALIDAZIONE ------------------------------------------------
    # 1.2.4.26 — percorso INCREMENTALE: `fetch_window` riusa le celle archiviate
    # in `data/radar/history/cells/` per i frame che la run precedente ha gia'
    # processato e scarica solo i nuovi (piu' gli ultimi
    # `phase2_lookback_frames` slot, che servono come raster continui a
    # `_hook_for_candidate`). Archivio assente -> scarica tutto (comportamento
    # storico). In replay (--as-of) non si riusa nulla: un replay non deve
    # dipendere da uno stato live.
    try:
        with timers.stage("fetch_window"):
            frames, warnings, latest_ts, reused, _planned = fetch.fetch_window(
                config, product=product, max_frames=max_frames,
                anchor_ms=clock.anchor_ms(period_s),
                history_dir=(None if (clock.replay
                                      and not _incremental_allow_replay(config))
                             else history_dir),
            )
    except models.SourceError as exc:
        bundle.warnings = [f"fetch failed: {exc}"]
        return bundle, _ERROR

    bundle.frames = frames
    bundle.warnings = list(warnings)
    # 2026-11-12 — copia dei frame DPC PRIMA del mosaico OPERA: il QC del
    # bundle prodotti usa la VMI DPC (sentinelle -9999/-9998), non il mosaico.
    bundle.dpc_frames = list(frames)
    if not frames:
        bundle.status = "error"
        bundle.warnings.append("no valid frames available")
        return bundle, _ERROR

    bundle.status = "degraded" if warnings else "ok"
    bundle.radar_timestamp_ms = frames[-1].time_ms
    bundle.radar_timestamp_iso = frames[-1].time_iso
    try:
        bundle.data_latency_minutes = round(
            (clock.now_ms() - frames[-1].time_ms) / 60000.0, 1
        )
    except Exception:
        bundle.data_latency_minutes = None

    # ---- MOSAICO MULTI-SORGENTE (OPERA CIRRUS, additivo) --------------------
    # 1.2.4.27: la VMI DPC resta la sorgente primaria; OPERA entra dove la VMI
    # non ha un eco (mare/Adriatico/Tirreno e oltre confine) con provenienza
    # per pixel e una fascia di seam esclusa da detect/tracking.
    # DEGRADO PULITO: se OPERA non risponde il run CONTINUA col solo DPC e lo
    # status resta "ok" (l'assenza della seconda sorgente non e' un guasto del
    # motore); il motivo finisce in bundle.opera_status -> latest.json["opera"].
    seam_by_ms = {}
    mosaic_mod = None
    ocfg = config.get("opera") or {}
    if ocfg.get("enabled"):
        try:
            from radar_engine import mosaic as mosaic_mod
            with timers.stage("opera_merge"):
                mosaic = mosaic_mod.apply(
                    frames, config, now_ms=clock.now_ms(),
                    measure_bytes=bool(ocfg.get("measure_bytes", False)))
            bundle.mosaic_summary = mosaic.summary()
            bundle.sources = mosaic_mod.source_summary(mosaic)
            bundle.opera_status = {
                "status": mosaic.status,
                "reason": mosaic.reason,
                "slots_resolved": mosaic.meta.get("slots_resolved"),
                "endpoint": mosaic.meta.get("endpoint"),
                "endpoints_tried": mosaic.meta.get("endpoints_tried"),
                "listing": mosaic.meta.get("listing"),
                "frames_merged": mosaic.meta.get("frames_merged"),
                "seconds": mosaic.meta.get("seconds"),
                "bytes_read": mosaic.meta.get("bytes_read"),
                "bytes_file": mosaic.meta.get("bytes_file"),
                "range_requests": mosaic.meta.get("range_requests"),
                "license": "CC BY 4.0",
                "attribution": ("OPERA CIRRUS composite - (c) EUMETNET OPERA, "
                                "CC BY 4.0 (via Open Radar Data / MeteoGate)"),
            }
            if mosaic.frames:
                seam_by_ms = dict(mosaic.seam_by_time_ms)
                frames = [mf.raster for mf in mosaic.frames]
                bundle.frames = frames
                prov = ocfg.get("provenance_out")
                if prov:
                    try:
                        mosaic_mod.write_provenance(prov, mosaic)
                    except Exception as exc:
                        bundle.warnings.append(
                            f"provenance write failed: {exc}")
            else:
                # degrado: OPERA non disponibile, il dataset resta a sola
                # sorgente DPC ma la provenienza va dichiarata lo stesso.
                bundle.sources = mosaic_mod.dpc_only_summary(frames)
        except Exception as exc:
            # nessuna eccezione propagata: il run resta a sola sorgente DPC
            bundle.opera_status = {"status": "unavailable",
                                   "reason": f"{exc.__class__.__name__}:{exc}"}
            try:
                bundle.sources = mosaic_mod.dpc_only_summary(frames)
            except Exception:
                bundle.sources = []

    # ---- DETECTION ----------------------------------------------------------
    # La TIMELINE e' l'unione dei timestamp reali dei frame scaricati e degli
    # slot ricostruiti dall'archivio. I frame scaricati usano il timestamp
    # REALE della chiave S3 (come sempre); gli slot riusati il loro slot
    # pianificato. Un download che riporta un timestamp diverso resta al suo
    # posto reale (stessa semantica di prima), un frame assente NON viene
    # inventato.
    cfg_detect = config["detect"]
    entries = {}
    with timers.stage("detect"):
        for raster in frames:
            try:
                cells = detect_mod.detect_cells(
                    raster, cfg_detect,
                    exclude_mask=seam_by_ms.get(raster.time_ms))
            except Exception as exc:
                bundle.warnings.append(f"detect@{raster.time_iso} failed: {exc}")
                cells = []
            entries[raster.time_ms] = [raster, cells]
    for slot_ms, archived in (reused or {}).items():
        entries.setdefault(slot_ms, [None, archived])
    bundle.cells_by_frame = []
    bundle.frame_slots_iso = []
    bundle.frame_slots_ms = []
    bundle.raster_by_frame_index = {}
    for idx, slot_ms in enumerate(sorted(entries)):
        raster, cells = entries[slot_ms]
        for c in cells:
            c.frame_index = idx
        bundle.cells_by_frame.append(cells)
        bundle.frame_slots_iso.append(fetch._iso(slot_ms))
        bundle.frame_slots_ms.append(int(slot_ms))
        if raster is not None:
            bundle.raster_by_frame_index[idx] = raster
    # 1.2.4.26: il riuso dei frame NON e' un'anomalia (non deve degradare lo
    # status): e' una modalita' di fetch, pubblicata come campo additivo.
    if reused:
        bundle.fetch_mode = {
            "incremental": True,
            "downloaded_frames": len(frames),
            "reconstructed_frames": len(reused),
            "timeline_slots": len(bundle.cells_by_frame),
        }

    # 1.2.4.27 — CELLE "MIXED": una cella il cui footprint attraversa il seam
    # fra due sorgenti viene marcata (mixed=true) e resta nel dataset: il
    # consumatore sa che la sua intensita' viene da due calibrazioni diverse.
    if mosaic_mod is not None and seam_by_ms:
        n_mixed = 0
        for idx, cells in enumerate(bundle.cells_by_frame):
            raster = bundle.raster_by_frame_index.get(idx)
            if raster is None or not cells:
                continue
            seam = seam_by_ms.get(raster.time_ms)
            if seam is None:
                continue
            n_mixed += mosaic_mod.mark_cells_mixed(
                cells, seam, raster, cfg_detect)
        bundle.mosaic_mixed_cells = n_mixed

    # ---- TRACKING (>=2 frame validi; altrimenti solo detection) -------------
    # Seed dall'archivio rolling (2026-11-11): al primo frame una track viva
    # nell'archivio entro 20 km/30 min continua invece di nascere. In replay
    # (--as-of) il seed e' DISATTIVATO: un replay non dipende dallo stato live.
    # ---- COASTING (2026-11-21): contesto di qualita' del frame -------------
    # Il coasting NON deve mascherare un buco di dato: per ogni frame si
    # dichiara validita', copertura osservativa (pixel validi VMI) ed eventuale
    # stato stale per latenza. Nel output entrano SOLO i contatori aggregati
    # (v. output._coasting_summary): nessuna posizione/raw finisce in latest.
    coast_cfg = config.get("coasting") or {}
    try:
        min_cov = float(coast_cfg.get("min_coverage_fraction", 0.05))
    except (TypeError, ValueError):
        min_cov = 0.05
    try:
        max_lat = float(coast_cfg.get("max_data_latency_min", 30.0))
    except (TypeError, ValueError):
        max_lat = 30.0
    stale_run = (bundle.data_latency_minutes is not None and max_lat > 0
                 and float(bundle.data_latency_minutes) > max_lat)
    frame_contexts = []
    for _idx in range(len(bundle.cells_by_frame)):
        _raster = bundle.raster_by_frame_index.get(_idx)
        if _raster is None:
            # Slot ricostruito dall'archivio: le celle sono OSSERVAZIONI reali.
            # Senza raster e senza celle il frame NON e' valido.
            _ok = bool(bundle.cells_by_frame[_idx])
            frame_contexts.append({
                "valid": _ok,
                "null_reason": None if _ok else "no_valid_frame"})
            continue
        _mask = getattr(_raster, "valid_mask", None)
        _cov = float(_mask.mean()) if _mask is not None else None
        _ctx = {"valid": True,
                "coverage_fraction": round(_cov, 4) if _cov is not None else None,
                "min_coverage_fraction": min_cov,
                "coverage_ok": (_cov is None or _cov >= min_cov)}
        if stale_run:
            _ctx["stale"] = True
            _ctx["null_reason"] = "stale_data"
        frame_contexts.append(_ctx)
    bundle.frame_contexts = frame_contexts

    seed_history = None if clock.replay else history_dir
    with timers.stage("tracking_cells"):
        tracker = track_mod.Tracker(config["tracking"],
                                    cfg_scoring=config.get("scoring"),
                                    history_dir=seed_history,
                                    coasting_cfg=coast_cfg)
        for idx, cells in enumerate(bundle.cells_by_frame):
            tracker.update(cells, idx,
                           frame_ts_ms=bundle.frame_slots_ms[idx],
                           frame_context=frame_contexts[idx])
        tracker.complete_cycles()
        bundle.tracks = tracker.finalize(cfg_scoring=config.get("scoring"))

    # 1.3.2.3 — punti minimi di pubblicazione per layer (config, default 2):
    # output.py lo legge per tracks.json/storm_tracks.json e per la coerenza
    # dei track_id nei GeoJSON (v. _published_min_hits).
    bundle.publish_min_hits = {
        "cell": int((config.get("tracking") or {}).get(
            "min_hits_publish", 2) or 2),
        "storm_object": int(((config.get("storm") or {}).get(
            "tracking") or {}).get("min_hits_publish", 2) or 2),
    }

    # ---- MULTI-SCALE: STORM OBJECT LAYER (Fase 1.7, additivo) ---------------
    # Il layer cella resta intatto; l'aggregazione e lo storm tracking sono
    # un layer di identità aggiuntivo. Errori -> warning (non fa fallire il run).
    storm_cfg = config.get("storm", {"enabled": False})
    # 1.3.0.27 — contatore dei rigetti del gate 110 km/h (sempre intero,
    # anche se il layer storm e' disabilitato o fallisce).
    storm_continuity_rejections = 0
    storm_coasting = None
    storm_tracker = None
    if storm_cfg.get("enabled"):
        try:
            from radar_engine import aggregation as agg_mod
            from radar_engine import storm_tracking as storm_mod
            timers.wrap(agg_mod, "aggregate_frame", "aggregate_frame")
            bundle.storm_objects_by_frame = [
                agg_mod.aggregate_frame(cells, idx, storm_cfg)
                for idx, cells in enumerate(bundle.cells_by_frame)]
            with timers.stage("storm_tracking"):
                storm_tracker = storm_mod.StormObjectTracker(
                    storm_cfg, cfg_scoring=config.get("scoring"),
                    history_dir=seed_history, coasting_cfg=coast_cfg)
                for idx, objs in enumerate(bundle.storm_objects_by_frame):
                    storm_tracker.update(objs, idx,
                                         frame_ts_ms=bundle.frame_slots_ms[idx],
                                         frame_context=frame_contexts[idx])
                storm_continuity_rejections = getattr(
                    storm_tracker, "continuity_rejections", 0)
                storm_coasting = getattr(storm_tracker, "coasting", None)
                storm_tracker.complete_cycles()
                bundle.storm_tracks = storm_tracker.finalize(
                    cfg_scoring=config.get("scoring"))
        except Exception as exc:  # layer additivo: mai rompere il pipeline base
            bundle.warnings.append(f"storm_layer failed: {exc}")
            bundle.storm_objects_by_frame = []
            bundle.storm_tracks = []

    # ---- METRICHE DI REGRESSIONE DEL TRACKING (2026-11-11) -----------------
    # pct_reliable / median_duration_min / id_switch_rate / lineage_split /
    # lineage_merge per layer (cella, storm object) + aggregato. Sempre
    # calcolate, anche se il layer storm fallisce: il blocco e' additivo.
    with timers.stage("tracking_metrics"):
        bundle.tracking_metrics = track_mod.build_tracking_metrics(
            bundle.tracks, getattr(bundle, "storm_tracks", None) or [],
            cell_continuity_rejections=getattr(
                tracker, "continuity_rejections", 0),
            storm_continuity_rejections=storm_continuity_rejections,
            cell_coasting=getattr(tracker, "coasting", None),
            storm_coasting=storm_coasting,
            cell_kept_by_overlap=getattr(tracker, "kept_by_overlap", 0),
            storm_kept_by_overlap=getattr(storm_tracker, "kept_by_overlap", 0),
            cell_reids_stitched=getattr(tracker, "reids_stitched", 0),
            storm_reids_stitched=getattr(storm_tracker, "reids_stitched", 0),
            cell_min_hits=bundle.publish_min_hits["cell"],
            storm_min_hits=bundle.publish_min_hits["storm_object"])

    # ---- CONVECTIVE STRUCTURE (descrittore SOI, additivo) ------------------
    # SOI su celle + storm object tracciati (stessi dati Fase 1, zero richieste
    # rete aggiuntive). Nessun Doppler: rotation_measurable=false. Un errore
    # NON fa fallire il run (warning) e la lista resta [].
    cs_cfg = config.get("convective_structure", {"enabled": False})
    if cs_cfg.get("enabled"):
        try:
            from radar_engine import convective_structure as cs_mod
            # 1.3.1.12 — OUTLINE/ELONGATION PER TUTTE LE STRUTTURE: con il
            # fetch incrementale i frame vecchi hanno solo le celle archiviate
            # (nessun raster). Si scarica il SOLO raster VMI dell'ultima
            # osservazione delle track candidate mancanti dalla mappa
            # raster_by_frame_index: cosi' outline e geometria PCA esistono
            # anche per i track morti (prima frame_not_found su 5/7).
            if cs_cfg.get("on_demand_outline_frames", True):
                try:
                    _need_idx = cs_mod.outline_frame_indices(bundle, cs_cfg)
                    _rmap = getattr(bundle, "raster_by_frame_index", None)
                    _slots_ms = getattr(bundle, "frame_slots_ms", None) or []
                    _missing = []
                    for _idx in _need_idx:
                        if isinstance(_rmap, dict) and _idx in _rmap:
                            continue
                        if 0 <= _idx < len(_slots_ms):
                            _missing.append(int(_slots_ms[_idx]))
                    if _missing:
                        with timers.stage("fetch_outline_frames"):
                            _fetched, _fwarn = fetch.fetch_outline_rasters(
                                config, _missing,
                                product=(config.get("source") or {}).get(
                                    "product_type"))
                            # 1.3.1.12 — le celle archiviate erano state
                            # rilevate sul mosaico DPC+OPERA: per ricostruire
                            # lo STESSO footprint si applica il merge OPERA
                            # storico anche ai raster on-demand (solo dove DPC
                            # non ha dato valido, come in produzione; nessun
                            # gate di freschezza).
                            if (_fetched and
                                    ((config.get("opera") or {}).get("enabled"))):
                                try:
                                    from radar_engine import mosaic as _mosaic_mod
                                    _items = sorted(_fetched.items())
                                    _mres = _mosaic_mod.apply(
                                        [r for _, r in _items], config,
                                        now_ms=clock.now_ms(),
                                        measure_bytes=False, historical=True)
                                    if (_mres.frames
                                            and len(_mres.frames) == len(_items)):
                                        _fetched = {
                                            slot: _mf.raster
                                            for (slot, _), _mf in zip(
                                                _items, _mres.frames)}
                                    if _mres.status != "ok":
                                        _fwarn = list(_fwarn or []) + [
                                            "outline raster mosaic status=%s (%s)"
                                            % (_mres.status, _mres.reason)]
                                except Exception as exc:
                                    _fwarn = list(_fwarn or []) + [
                                        "outline raster mosaic failed: %s"
                                        % exc]
                        bundle.warnings.extend(_fwarn)
                        _rmap = getattr(bundle, "raster_by_frame_index", None)
                        if not isinstance(_rmap, dict):
                            _rmap = {}
                            bundle.raster_by_frame_index = _rmap
                        _slot_to_idx = {int(ms): i for i, ms in enumerate(
                            _slots_ms)}
                        for _slot, _raster in (_fetched or {}).items():
                            _i = _slot_to_idx.get(int(_slot))
                            if _i is not None and _raster is not None:
                                _rmap[int(_i)] = _raster
                except Exception as exc:  # prefetch additivo: mai rompere il run
                    bundle.warnings.append(
                        f"outline raster prefetch failed: {exc}")
            with timers.stage("convective_structure"):
                cs_mod.evaluate(bundle, cs_cfg)
        except Exception as exc:  # layer additivo: mai rompere il pipeline base
            bundle.warnings.append(f"convective_structure layer failed: {exc}")
            bundle.convective_structures = []
            bundle.structure_tracks_evaluated = 0

    # ---- HRD RAW DPC (1.3.0.90, additivo): poligoni Heavy Rain Detection --
    # Perche' qui e NON dentro phase2: il prodotto esiste anche quando non c'e'
    # nessuna struttura convettiva (0 record = nessuna pioggia intensa), e il
    # payload deve poterlo pubblicare lo stesso. `findLastProductByType` per
    # HRD risponde 404: lo slot si chiede a downloadProduct usando il frame di
    # riferimento. Nessun errore fa fallire il run.
    if not dry_run:
        try:
            _hrd_slot = int((getattr(bundle, "dpc_frames", None)
                             or bundle.frames)[-1].time_ms)
            bundle.hrd = hrd_mod.fetch_hrd(
                config, _hrd_slot, warnings=bundle.warnings)
        except Exception as exc:      # additivo: mai rompere il pipeline
            bundle.warnings.append(f"hrd layer failed: {exc}")
            bundle.hrd = hrd_mod.empty_payload(
                "unavailable", "dpc_hrd_layer_error:%s" % exc.__class__.__name__)

    # ---- PHASE 2 (Fase 2, additivo): sub-layer A1 -> SSI v2 sui candidati --
    # Layer ADDITIVO: nessun errore fa fallire il pipeline base (warning) e
    # la firma Fase 1 dei candidati (ssi/level/...) resta intatta.
    try:
        with timers.stage("phase2"):
            _phase2_evaluate(bundle, config)
        _flush_environment_usage(bundle)
    except Exception as exc:  # layer additivo: mai rompere il pipeline base
        bundle.warnings.append(f"phase2 layer failed: {exc}")
        bundle.phase2 = {"status": "unavailable", "warnings": bundle.warnings}

    # ---- V_cold TREND (1.3.0.93, additivo): differenza fra run --------------
    # Gira DOPO phase2 (che calcola v_cold con i CAPPI) e PRIMA di
    # output.write_outputs, che sovrascrive convective_structures.json: il file
    # del run precedente e' ancora sul disco. In replay il file e' di OGGI, non
    # dell'istante ricostruito: non si usa e il trend e' null con motivo.
    try:
        with timers.stage("v_cold_trend"):
            _vc_cfg = (((config.get("phase2") or {}).get("severe_stack") or {})
                       .get("v_cold") or {})
            _prev_payload = (None if clock.replay
                             else _read_previous_structures(out_dir))
            bundle.v_cold_trend_summary = v_cold_mod.attach_trends(
                getattr(bundle, "convective_structures", None) or [],
                _prev_payload,
                max_distance_km=float(_vc_cfg.get(
                    "trend_max_distance_km", 30.0)),
                max_age_min=float(_vc_cfg.get("trend_max_age_min", 30.0)),
                previous_unavailable_reason=(
                    "replay_trend_unavailable" if clock.replay
                    else "previous_structures_unavailable"))
    except Exception as exc:  # layer additivo: mai rompere il pipeline base
        bundle.warnings.append(f"v_cold trend layer failed: {exc}")
        for _c in getattr(bundle, "convective_structures", None) or []:
            _empty = v_cold_mod.trend_field(None, None, None)
            _empty["null_reason"] = "layer_error:{}".format(
                exc.__class__.__name__)
            _c["v_cold_trend_km3_min"] = _empty
            if isinstance(_c.get("v_cold"), dict):
                _c["v_cold"]["v_cold_trend_km3_min"] = _empty

    # ---- NOWCAST DEL CAMPO DI PIOGGIA (novembre 2026, additivo) ------------
    # DOPO il mosaico e DOPO phase2 (che ha gia' scaricato SRI su tutti gli
    # slot del bundle: costo di rete aggiuntivo ZERO), PRIMA dell'output.
    # Sposta il CAMPO (SRI, mm/h) con flusso ottico denso: non e' `forecast.py`
    # (che sposta il contorno di una struttura tracciata) e non dipende dal
    # tracking. Puro trasporto: nessuna crescita di intensita'. Un errore NON
    # fa fallire il run (warning) e il nowcast resta assente con motivo.
    # In dry-run non si scrive nulla (ritorno prima dell'output).
    # 1.3.1.24: `skip_nowcast` (--no-nowcast) salta questo layer quando il
    # radar-engine girato da `radar-engine.yml` non e' piu' lo scrittore del
    # nowcast: lo produce `nowcast-frame.yml` ad ogni frame SRI (5 min) con
    # `scripts/radar_engine/nowcast_frame.py` (stessi moduli, unico
    # scrittore: niente gare fra i due workflow su nowcast.json). Default
    # False: il percorso storico (test, replay, chiamate dirette) e' identico.
    if not dry_run and not skip_nowcast:
        try:
            from radar_engine import nowcast_field as _nowcast
            with timers.stage("nowcast_field"):
                _nowcast.run(bundle, config, out_dir, clock=clock,
                             warnings=bundle.warnings)
            _nc = getattr(bundle, "nowcast", None) or {}
            if not _nc.get("available"):
                bundle.warnings.append(
                    "nowcast: unavailable ({})".format(
                        _nc.get("null_reason")))
        except Exception as exc:  # layer additivo: mai rompere il pipeline base
            bundle.warnings.append("nowcast layer failed: {}".format(exc))
            bundle.nowcast = {"available": False,
                              "null_reason": "layer_error:{}".format(
                                  exc.__class__.__name__)}

    # ---- PIOGGIA INTENSA (STIMA da radar SRI — 1.3.1.22, additivo) ---------
    # Elenco leggero di aree connesse con SRI >= 30 mm/h sul frame SRI piu'
    # recente (SCELTA INGEGNERISTICA dichiarata). Usa lo STESSO bundle DPC
    # gia' scaricato da phase2 (costo di rete ZERO; fallback UNA richiesta
    # SRI solo se il bundle manca). Un errore NON fa fallire il run: il file
    # rain_intense.json pubblica available:false con il motivo.
    if not dry_run:
        try:
            from radar_engine import rain_intense as _rain_intense
            with timers.stage("rain_intense"):
                bundle.rain_intense = _rain_intense.build_from_bundle(
                    bundle, config=config, clock=clock,
                    warnings=bundle.warnings)
        except Exception as exc:  # layer additivo: mai rompere il pipeline base
            bundle.warnings.append("rain_intense layer failed: {}".format(exc))
            try:
                from radar_engine import rain_intense as _rain_intense
                bundle.rain_intense = _rain_intense.unavailable_payload(
                    "layer_error:%s" % exc.__class__.__name__,
                    generated_at=getattr(bundle, "generated_at_iso", None),
                    slot_ms=getattr(bundle, "radar_timestamp_ms", None),
                    slot_iso=getattr(bundle, "radar_timestamp_iso", None))
            except Exception:
                bundle.rain_intense = None

    # ---- DESCRITTORI DI FORMA (additivo, publish_descriptors): -------------
    # Solo se il flag separato e' True: descrittori numerici sui footprint GIA'
    # noti, SENZA watershed e senza classi. Indipendente da multiscale.enabled.
    # Nessun campo protetto (soi/soi_v2/severe_stack/rotation_*) viene toccato.
    if (config.get("multiscale") or {}).get("publish_descriptors"):
        try:
            with timers.stage("shape_descriptors"):
                _attach_shape_descriptors(bundle, config)
        except Exception as exc:  # layer additivo: mai rompere il pipeline base
            bundle.warnings.append(f"shape_descriptors layer failed: {exc}")

    # ---- MORPHOLOGY 3D (1.3, additivo): EVIDENZA volumetrica nel -----------
    # classificatore delle strutture. NON e' un pannello e NON e' un file
    # separato: il campo `morphology_organization` entra nei record
    # convective_structures (accanto a soi/soi_v2) e nel summary di latest.json.
    # Gira DOPO phase2 (e' li' che i CAPPI vengono scaricati) e PRIMA del
    # publisher: il payload volume viene costruito una volta e riutilizzato.
    # soi/level/soi_v2/rotation_* restano INTATTI (nessuna alterazione del
    # motore SOI esistente e nessun Doppler inventato).
    try:
        _attach_morphology_organization(bundle, config)
    except Exception as exc:  # layer additivo: mai rompere il pipeline base
        bundle.warnings.append(f"morphology_organization layer failed: {exc}")
        for _c in getattr(bundle, "convective_structures", None) or []:
            _c["morphology_organization"] = {
                "classification": None, "supports_organized": False,
                "null_reason": "morphology_error:{}".format(exc.__class__.__name__),
                "source": "CAPPI_3D",
            }

    # ---- FASE 7 (additivo): 7 classi morfologiche, lifecycle a 6 fasi, ------
    # BWER/overhang come STRUTTURE CANDIDATE e tracking nuclei grandine.
    # Gira DOPO morphology (gli serve morphology_organization/overhang/hail)
    # e DOPO phase2 (e' li' che CAPPI/hail/overhang vengono calcolati).
    # SOLO chiavi nuove: soi/soi_v2/rotation_*/severe_stack restano INTATTI.
    try:
        from radar_engine import advanced as _adv
        _cappi = getattr(bundle, "_volume_cappi", None) or {}
        bundle.advanced_cappi_levels = sum(
            1 for _rd in _cappi.values() if _rd is not None)
        _adv.attach_advanced(bundle, config)
    except Exception as exc:  # layer additivo: mai rompere il pipeline base
        bundle.warnings.append(f"advanced fase7 layer failed: {exc}")

    # ---- TASSONOMIA MULTI-ASSE (2026-11-21, additiva, DEFAULT OFF) ---------
    # Quattro assi separati (echo_regime / organization_mode / system_scale /
    # tag morfologici+evolutivi) con schema meteorisk.taxonomy/1. Legge SOLO
    # descrittori radar osservati: il contesto NWP resta in
    # nwp_environment_context e NON puo' aumentare la confidenza. Nessun campo
    # esistente viene toccato; con `taxonomy.enabled=False` non viene scritto
    # nulla. Le evidenze multi-frame, se disponibili, vanno passate dal
    # chiamante in `bundle.taxonomy_frame_evidence` (dict per structure_id).
    try:
        from radar_engine import taxonomy as _taxonomy
        _taxonomy.attach(bundle, config)
    except Exception as exc:  # layer additivo: mai rompere il pipeline base
        bundle.warnings.append(f"taxonomy layer failed: {exc}")

    # ---- DOPPLER (1.2.4.84, additivo): shear azimutale OPERA FR ------------
    # Solo radar francesi (frale = Aleria, fraja = Ajaccio): il mosaico DPC
    # VMI non ha velocita' radiale. Nessun errore fa fallire il run; ogni
    # struttura senza candidato porta rotation_shear=null con motivo. In
    # dry-run non si scarica nulla (nessun accesso di rete).
    dop_cfg = config.get("doppler") or {}
    if dop_cfg.get("enabled", True) and not dry_run:
        try:
            from radar_engine import doppler as doppler_mod
            with timers.stage("doppler"):
                _dop_result = doppler_mod.attach(
                    bundle, config, out_dir=out_dir)
            bundle.doppler = _dop_result
            # 1.3 — campi additivi: valorizzati SOLO dal risultato reale del
            # modulo Doppler. Se il layer non produce diagnostica restano None
            # (nessuna chiave nuova nell'output): niente dati simulati.
            bundle.doppler_analysis = _dop_result.get("doppler_analysis")
            bundle.mesocyclone_tracks = _dop_result.get("mesocyclone_tracking")
            # I payload completi (dati REALI gia' calcolati) vanno in file
            # dedicati: latest.json resta lo stato del run, non un dataraw.
            _write_1_3_detail(bundle, out_dir)
        except Exception as exc:  # layer additivo: mai rompere il pipeline base
            bundle.warnings.append(f"doppler layer failed: {exc}")
            bundle.doppler = {"status": "error", "null_reason": str(exc)}
            bundle.doppler_analysis = None
            bundle.mesocyclone_tracks = None

    # ---- SCORING incluso in finalize (per track) ----------------------------
    if len(bundle.cells_by_frame) < 2:
        bundle.warnings.append("tracking skipped (<2 valid frames); "
                               "detection output only, tracking_confidence=insufficient")

    # ---- OUTPUT -------------------------------------------------------------
    if dry_run:
        return bundle, _OK

    # 1.3 — VOLUME 3D (additivo, best-effort): volume.json dai CAPPI reali gia'
    # scaricati dal layer phase2. Nessun errore fa fallire il run; un set
    # incompleto degrada a null_reason esplicito nel payload pubblicato.
    try:
        with timers.stage("volume_publisher"):
            _publish_volume(bundle, out_dir, config)
    except Exception as exc:  # layer additivo: mai rompere il pipeline base
        bundle.warnings.append(f"volume publisher failed: {exc}")

    try:
        # 2026-11-11 — `tracking_metrics` viaggia anche nel blocco `engine`
        # di latest.json: il dato e' pubblicato e verificabile dai run reali.
        engine_meta = dict(_engine_meta())
        engine_meta["tracking_metrics"] = getattr(
            bundle, "tracking_metrics", None)
        # 2026-11-12 — tempi per stadio: snapshot PRIMA della scrittura (cosi'
        # latest.json li contiene gia'), poi `main()` li finalizza con
        # output.write_timings (il tempo di write_outputs si conosce solo dopo).
        bundle.timings_ms = timers.snapshot()
        engine_meta["stage_timings_ms"] = bundle.timings_ms
        with timers.stage("write_outputs"):
            output.write_outputs(bundle, out_dir, engine_meta=engine_meta)
    except models.OutputError as exc:
        return _fail_output(bundle, out_dir, str(exc))
    except Exception as exc:  # guasto imprevisto del writer -> OutputError
        return _fail_output(bundle, out_dir,
                            f"unexpected:{exc.__class__.__name__}:{exc}")
    # 1.2.4.20: in REPLAY non si scrive stato (il registro predizioni appende
    # righe con l'orologio e ruota a 30 giorni; l'archivio rolling dipende
    # dall'indice su disco). Un replay non deve avere effetti collaterali.
    if clock.replay:
        if history_dir:
            bundle.warnings.append(
                "history archive skipped in --as-of mode (nessuno stato scritto)")
        bundle.severe_predictions = {"status": "skipped",
                                     "reason": "as_of_replay"}
    else:
        if history_dir:
            with timers.stage("history_archive"):
                _archive_history(bundle, history_dir, config)
        with timers.stage("predictions_record"):
            _record_predictions(bundle, config, out_dir)
    return bundle, _OK if bundle.status == "ok" else _DEGRADED


def _write_1_3_detail(bundle, out_dir):
    """1.3 — Pubblica i payload Doppler COMPLETI in file dedicati, atomici.

    I dati sono quelli REALI restituiti dal modulo Doppler: qui non si calcola
    nulla e non si inventa nulla. 17/11/2026 (A3): i file esistono SEMPRE;
    quando non ci sono scan VRADH si pubblica uno stato esplicito con
    `null_reason="no_opera_vradh_data"` (nessun dato inventato, nessun file
    mancante). Solleva in caso di errore di scrittura: il chiamante lo
    trasforma in warning senza rompere il run.
    """
    import tempfile
    specs = (
        ("doppler_analysis.json", getattr(bundle, "doppler_analysis", None)),
        ("mesocyclone_tracks.json", getattr(bundle, "mesocyclone_tracks", None)),
    )
    for name, obj in specs:
        if not isinstance(obj, dict) or not obj:
            # A3: il file DEVE esistere anche senza VRADH. Stato dichiarato,
            # non un artefatto vuoto e non un payload con dati inventati.
            obj = {
                "schema": "meteorisk.doppler_detail_status/1",
                "status": "unavailable",
                "available": False,
                "null_reason": "no_opera_vradh_data",
                "generated_at_utc": getattr(bundle, "generated_at_iso", None),
                "detail": name,
                "note": ("Nessuno scan VRADH OPERA disponibile: il layer Doppler "
                         "non ha prodotto il payload. Nessun dato inventato."),
            }
        text = json.dumps(obj, ensure_ascii=False, allow_nan=False,
                          default=str, separators=(",", ":"))
        json.loads(text)  # valida prima della sostituzione atomica
        path = os.path.join(out_dir, name)
        fd, tmp = tempfile.mkstemp(dir=out_dir, prefix=f".{name}-",
                                   suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def _previous_volume_payload(bundle, config=None):
    """Legge UNA volta il blob compatto del run precedente (branch radar-3d).

    Il workflow ripristina ``data/radar/3d/volume.json`` PRIMA del motore. Il
    payload e' messo in cache sul bundle (nessuna seconda lettura) e passato
    sia al publisher sia a ``morphology``. Se il branch e' vuoto o il blob e'
    degradato ritorna None con un warning esplicito: ``volume_growth`` restera'
    null con il motivo reale, senza inferenza da 2 CAPPI.
    """
    if getattr(bundle, "_previous_volume_loaded", False):
        return getattr(bundle, "_previous_volume_payload", None)
    try:
        from radar_engine import volume_publisher as vpub
    except Exception as exc:
        bundle.warnings.append(f"previous 3D volume import failed: {exc}")
        bundle._previous_volume_payload = None
        bundle._previous_volume_loaded = True
        return None
    path = ((config or {}).get("volume") or {}).get("previous_path") \
        or vpub.VOLUME_BLOB_PATH
    payload, reason = vpub.load_previous_volume(path)
    if payload is None:
        bundle.warnings.append(
            "previous 3D volume unavailable ({}): volume_growth null with reason"
            .format(reason))
    bundle._previous_volume_payload = payload
    bundle._previous_volume_loaded = True
    return payload


def _volume_payload_for_morphology(bundle, config=None):
    """Costruisce UNA volta sola il payload volume.json in memoria.

    Il payload e' identico a quello che ``_publish_volume`` pubblichera':
    stessi CAPPI allineati, stessa VMI, stesso timestamp. Viene messo in cache
    sul bundle e riutilizzato dal publisher, senza seconde richieste di rete e
    senza due costruzioni del volume 3D. Ritorna SEMPRE un dict (anche in caso
    di degrado), cosi' il campo morphology puo' dichiarare il motivo.
    """
    cached = getattr(bundle, "_volume_payload", None)
    if isinstance(cached, dict):
        return cached
    try:
        from radar_engine import volume_publisher as vpub
    except Exception as exc:
        bundle.warnings.append(f"volume_publisher import failed: {exc}")
        payload = {"schema": "meteorisk.volume/1", "status": "error",
                   "volume_available": False,
                   "null_reason": "volume_publisher_import_failed",
                   "volume_timestamp_utc": None, "cells": [],
                   "thresholds_dbz": []}
        bundle._volume_payload = payload
        return payload
    cappi = getattr(bundle, "_volume_cappi", None) or {}
    ref_rd = getattr(bundle, "_volume_ref_rd", None)
    vmi_rd = getattr(bundle, "_volume_vmi_rd", None)
    timestamp_utc = (getattr(ref_rd, "time_iso", None)
                     or bundle.generated_at_iso)
    if not cappi:
        # Nessun CAPPI nel run: il publisher non sovrascrive un volume valido
        # gia' pubblicato (A7). Qui serve solo il motivo del campo null.
        payload = {
            "schema": vpub.SCHEMA, "status": "unavailable",
            "volume_available": False, "null_reason": "no_cappi_in_this_run",
            "generated_at_utc": timestamp_utc, "timestamp": timestamp_utc,
            "volume_timestamp_utc": timestamp_utc,
            "cells": [], "thresholds_dbz": [],
        }
    else:
        vcfg = (config or {}).get("volume") or {}
        thresholds = tuple(int(t) for t in (
            vcfg.get("thresholds") or vpub.DEFAULT_THRESHOLDS))
        # Volume precedente dal blob ripristinato del branch radar-3d: senza
        # di esso `volume_growth` resta null con "no_previous_volume".
        prev_payload = _previous_volume_payload(bundle, config)
        try:
            payload = vpub.build_and_publish(
                cappi, ref_rd, vmi_rd, timestamp_utc=timestamp_utc,
                thresholds=thresholds, prev=prev_payload, motions={})
        except Exception as exc:
            bundle.warnings.append(
                f"volume build failed for morphology: "
                f"{exc.__class__.__name__}:{exc}")
            payload = {
                "schema": vpub.SCHEMA, "status": "error",
                "volume_available": False,
                "null_reason": "error:{}".format(exc.__class__.__name__),
                "timestamp": timestamp_utc,
                "volume_timestamp_utc": timestamp_utc,
                "cells": [], "thresholds_dbz": [],
            }
    bundle._volume_payload = payload
    return payload


def _attach_morphology_organization(bundle, config=None):
    """1.3 — EVIDENZA volumetrica DENTRO i record del classificatore.

    Degrado pulito: se volume_available=False (CAPPI < 4 per il gate grandine)
    ogni record riceve ``morphology_organization = null`` con
    ``null_reason="cappi_levels_lt_4"``. Nessuna inferenza da 2 CAPPI, nessun
    ambiente (CAPE/SRH/SCP) e nessun Doppler in questo campo.
    """
    structures = getattr(bundle, "convective_structures", None) or []
    cappi = getattr(bundle, "_volume_cappi", None) or {}
    n_levels = sum(1 for rd in cappi.values() if rd is not None)
    try:
        from radar_engine import morphology as morph_mod
    except Exception as exc:
        bundle.warnings.append(f"morphology import failed: {exc}")
        for c in structures:
            c["morphology_organization"] = {
                "classification": None, "supports_organized": False,
                "null_reason": "morphology_module_unavailable",
                "source": "CAPPI_3D",
            }
        bundle.morphology_summary = {
            "version": "1.0.0", "source": "CAPPI_3D",
            "volume_available": False, "structures_total": len(structures),
            "morphology_present": 0, "organized_vertical": 0,
            "not_organized_vertical": 0,
            "null_by_reason": {"morphology_module_unavailable": len(structures)},
        }
        return
    if not structures:
        bundle.morphology_summary = {
            "version": morph_mod.MORPHOLOGY_VERSION,
            "source": morph_mod.SOURCE,
            "volume_available": n_levels >= 4,
            "structures_total": 0, "morphology_present": 0,
            "organized_vertical": 0, "not_organized_vertical": 0,
            "null_by_reason": {},
            "cappi_levels": n_levels,
        }
        return
    payload = _volume_payload_for_morphology(bundle, config)
    ref = None
    rd = getattr(bundle, "_volume_ref_rd", None)
    if rd is not None:
        arr = getattr(rd, "data", None)
        shape = getattr(arr, "shape", None)
        grid = {}
        if shape is not None and len(shape) >= 2:
            grid = {"shape_zyx": [10, int(shape[0]), int(shape[1])]}
        ref = {
            "crs_wkt": getattr(rd, "crs_wkt", None),
            "transform": getattr(rd, "transform", None),
            "grid": grid,
        }
    vcfg = (config or {}).get("volume") or {}
    mcfg = vcfg.get("morphology")
    prev_payload = _previous_volume_payload(bundle, config)
    _structures, summary = morph_mod.attach(
        payload, structures, ref_rd=ref, cfg=mcfg, prev=prev_payload)
    summary["cappi_levels"] = n_levels
    bundle.morphology_summary = summary


def _publish_volume(bundle, out_dir, config=None):
    """1.3 — Publisher del volume 3D (ADDITIVO, best-effort).

    Il blob vivo e' ``<out_dir>/3d/volume.json``, pubblicato sul branch
    orphan ``radar-3d`` dal workflow (NON su main). Usa SOLO i CAPPI reali
    gia' scaricati e allineati dal layer phase2 e la
    VMI dello stesso frame. Nessuna seconda richiesta di rete, nessun valore
    simulato: se i CAPPI non ci sono (phase2 disabilitato / nessun candidato /
    gate grandine con soli 2 livelli), il payload degrada con `null_reason`
    esplicito. Non solleva: un errore diventa un warning sul bundle.
    """
    try:
        from radar_engine import volume_publisher as vpub
    except Exception as exc:
        bundle.warnings.append(f"volume_publisher import failed: {exc}")
        return None
    cappi = getattr(bundle, "_volume_cappi", None) or {}
    ref_rd = getattr(bundle, "_volume_ref_rd", None)
    vmi_rd = getattr(bundle, "_volume_vmi_rd", None)
    timestamp_utc = (getattr(ref_rd, "time_iso", None)
                     or bundle.generated_at_iso)
    # A7: senza CAPPI non si chiama il publisher (evita di scrivere un
    # volume_available:false sopra un volume valido). Lo stato viene
    # dichiarato nel payload in memoria per latest.json.
    if not cappi:
        bundle.volume = {
            "schema": vpub.SCHEMA,
            "status": "unavailable",
            "volume_available": False,
            "null_reason": "no_cappi_in_this_run",
            "generated_at_utc": timestamp_utc,
            "timestamp": timestamp_utc,
            "cells": [],
        }
        bundle.volume_path = None
        bundle.warnings.append(
            "volume publish skipped: no CAPPI in this run "
            "(ultimo volume valido conservato, non sovrascritto)")
        return None
    # Il payload e' gia' stato costruito da `_attach_morphology_organization`
    # (che gira dopo phase2): lo RIUTILIZZIAMO identico, senza ricostruire il
    # volume 3D due volte. Se per qualsiasi motivo non c'e' cache, si costruisce
    # qui come prima (compatibilita' con i chiamanti diretti di _publish_volume).
    payload = getattr(bundle, "_volume_payload", None)
    if not isinstance(payload, dict):
        vcfg = (config or {}).get("volume") or {}
        thresholds = tuple(int(t) for t in (
            vcfg.get("thresholds") or vpub.DEFAULT_THRESHOLDS))
        # Il volume precedente viene dal blob ripristinato del branch
        # radar-3d (data/radar/3d/volume.json). Se il branch e' vuoto resta
        # None e il growth e' null con "no_previous_volume": nessuna
        # inferenza. Nessun moto riutilizzato: gli ID cella del publisher non
        # coincidono con quelli del tracking, quindi l'asse usa l'asse
        # maggiore dichiarato.
        prev_payload = _previous_volume_payload(bundle, config)
        try:
            payload = vpub.build_and_publish(
                cappi, ref_rd, vmi_rd, timestamp_utc=timestamp_utc,
                thresholds=thresholds, prev=prev_payload, motions={})
        except Exception as exc:
            bundle.warnings.append(
                f"volume publisher failed: {exc.__class__.__name__}:{exc}")
            bundle.volume = {"status": "error", "null_reason": str(exc)}
            return None
    bundle.volume = payload
    # Un payload di ERRORE (build fallita) non viene scritto: il vecchio
    # volume valido resta intatto. Un payload DEGRADATO ma costruito con CAPPI
    # (es. cappi_levels_lt_4) va invece a write_volume_payload, che applica la
    # marcatura A7 `stale` sul documento precedente: comportamento invariato
    # rispetto alla versione senza il layer morphology.
    if payload.get("status") == "error":
        bundle.volume_path = None
        return None
    # Cache 3D a dimensione costante: il volume NON va su main ma sul
    # branch orphan radar-3d, in un solo blob. La copia locale serve da
    # "precedente" per il run successivo (viene ripristinata dal workflow).
    try:
        path = vpub.write_volume_payload(payload, os.path.join(out_dir, "3d"))
        bundle.volume_path = path
        return path
    except Exception as exc:
        bundle.warnings.append(
            f"volume publisher failed: {exc.__class__.__name__}:{exc}")
        bundle.volume = {"status": "error", "null_reason": str(exc)}
        return None


def _archive_history(bundle, history_dir, config=None):
    """Archivio rolling 2h (history.build_history): BEST-EFFORT.

    L'output derivato e' gia' scritto: un errore dell'archivio viene loggato
    come warning (in bundle.warnings -> summary) e NON cambia l'rc del run."""
    # 1.2.4.26 — CELLE PER FRAME: alimentano il fetch incrementale del run
    # successivo. Best-effort come il resto dell'archivio.
    try:
        n_cells = history.build_cells_archive(
            bundle, history_dir,
            signature=history.cells_signature(config or {}))
        print(f"[history] celle archiviate: {n_cells} slot")
    except Exception as exc:
        bundle.warnings.append(f"cells archive failed: {exc}")
        print(f"[history] WARNING: archivio celle non aggiornato: {exc}")
    try:
        index = history.build_history(bundle, history_dir)
    except Exception as exc:
        bundle.warnings.append(f"history archive failed: {exc}")
        print(f"[history] WARNING: archivio rolling non aggiornato: {exc}")
        return None
    if index is None:
        print("[history] nessuno scan da archiviare.")
        return None
    print(f"[history] slots={len(index.get('slots', []))} "
          f"window={index.get('window_slots')}")
    return index


def _fail_output(bundle, out_dir, reason):
    """Scrivi SOLO latest.json (status=error) e ritorna rc 4, mai crash."""
    bundle.status = "error"
    try:
        output.write_status_only(out_dir, "error", bundle.generated_at_iso,
                                 bundle.warnings + [f"output failed: {reason}"],
                                 engine_meta=_engine_meta())
    except Exception:
        pass  # out_dir irrecuperabile: rc 4 comunque (nessun exit 1)
    return bundle, _ERROR


def _apply_validate_3d(config, enabled=False):
    """Applica `--validate-3d` su una CONFIG, senza effetti collaterali altrove.

    Con `enabled=False` NON scrive nessuna chiave: i run normali restano
    byte-identici (gate grandine attivo, 2/10 CAPPI come da regola attuale).
    Con True forza: 10 CAPPI sempre, nessun fallback di slot, dichiarazione
    del controfattuale del gate nel summary del fetch. Nessun dato simulato e
    nessuna modifica a SOI/rotazione: cambia solo QUANTI CAPPI si scaricano.
    """
    if not enabled:
        return None
    struct = config.setdefault("phase2", {}).setdefault("structure", {})
    decl = dict(struct.get("validate_3d") or {})
    decl.update({
        "enabled": True,
        "force_full_cappi": True,
        "strict_product_date": True,
        "applied_by": "main.py --validate-3d",
    })
    struct["validate_3d"] = decl
    struct["mesh_levels_enabled"] = True
    gate_cfg = dict(struct.get("hail_gate") or {})
    gate_cfg["enabled"] = False
    gate_cfg["disabled_reason"] = "validate_3d: set CAPPI completo sempre"
    struct["hail_gate"] = gate_cfg
    fetch_cfg = dict(struct.get("cappi_fetch") or {})
    fetch_cfg["allow_previous_slot"] = False
    fetch_cfg["validation_mode"] = True
    struct["cappi_fetch"] = fetch_cfg
    return decl


def main(argv=None):
    ap = argparse.ArgumentParser(description="Meteorisk Radar Engine — Fase 1")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--config", default=None)
    ap.add_argument("--product", default="VMI")
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--keep-frames", action="store_true")
    ap.add_argument("--history-dir", default=None)
    ap.add_argument("--dry-run", action="store_true")
    # 1.2.4.20 — REPLAY DETERMINISTICO: ancora TUTTE le letture dell'orologio
    # (slot radar, VIL/ETM/POH, IR_108, ambiente, fulmini) a un istante UTC.
    # Default None = comportamento operativo (ora corrente).
    ap.add_argument("--as-of", dest="as_of", default=None, metavar="ISO8601",
                    help="istante UTC di replay (es. 2026-07-01T13:20:00Z); "
                         "default: ora corrente")
    # 1.2.4.21 — FOOTPRINT GEOMETRICO su richiesta: GeoJSON con la componente
    # connessa poligonizzata di OGNI cella e di OGNI struttura. Senza questo
    # flag l'output operativo e' byte-identico alla 1.2.4.20 (nessun file in
    # piu', nessuna soglia toccata).
    ap.add_argument("--footprints", default=None, metavar="PATH",
                    help="scrive il footprint GeoJSON (celle + strutture) in "
                         "PATH; default: non scritto")
    # 1.3-VAL3D — modalita' di Raccolta dati per la validazione scientifica.
    # Default OFF: nessun comportamento cambiato. Con ON: 10 CAPPI in OGNI
    # run, stesso productDate della VMI (nessun fallback a t-5min). Serve a
    # costruire il dataset; NON abilita nuove diagnosi nella UI.
    ap.add_argument("--validate-3d", dest="validate_3d", action="store_true",
                    help="scarica i 10 CAPPI in ogni run (niente gate grandine "
                         "14,7%% e niente fallback di slot) per la validazione "
                         "di morphology_organization; default: OFF")
    # 1.3.1.24 - il nowcast ha un workflow dedicato (`nowcast-frame.yml`, ogni
    # frame SRI a 5 min): radar-engine lo salta e resta scrittore unico di
    # celle/track/strutture/phase2. Default OFF = comportamento storico.
    ap.add_argument("--no-nowcast", dest="no_nowcast", action="store_true",
                    help="salta il layer nowcast_field (nowcast pubblicato dal "
                         "workflow dedicato nowcast-frame.yml); default: OFF")
    args = ap.parse_args(argv)

    config = load_config(args.config)
    validate_3d_decl = _apply_validate_3d(config, args.validate_3d)
    if args.keep_frames:
        config["source"]["keep_raw_frames"] = True
    try:
        clock = (clock_mod.Clock.at_iso(args.as_of) if args.as_of
                 else clock_mod.Clock.live())
    except ValueError as exc:
        ap.error(f"--as-of non interpretabile: {exc}")
    clock_mod.inject(config, clock)
    out_dir = os.path.abspath(args.out_dir or config["output"]["out_dir"])

    # 1.3.1.24: `skip_nowcast` si passa solo quando --no-nowcast e' attivo:
    # i chiamanti/test che sostituiscono `_run` con la firma storica restano
    # compatibili (nessun kwarg nuovo sulle chiamate senza il flag).
    run_kwargs = {"history_dir": args.history_dir, "clock": clock}
    if args.no_nowcast:
        run_kwargs["skip_nowcast"] = True
    bundle, rc = _run(config, out_dir, args.product, args.max_frames,
                      args.dry_run, **run_kwargs)

    fp_summary = None
    if args.footprints and not args.dry_run and getattr(bundle, "frames", None):
        try:
            fp_summary = footprint_mod.write_geojson(args.footprints, bundle,
                                                     config)
        except Exception as exc:  # accessorio: non cambia l'esito del run
            fp_summary = {"status": "error",
                          "error": f"{exc.__class__.__name__}: {exc}"}

    published_structures, skipped_incoherent = cs_mod.split_publishable(
        getattr(bundle, "convective_structures", []) or [])
    summary = {
        "status": bundle.status,
        # 1.2.4.26: `frames` = lunghezza della TIMELINE (frame scaricati +
        # ricostruiti dall'archivio), non i soli download: e' il numero di
        # frame che il tracking ha davvero usato (prima erano lo stesso numero).
        "frames": len(getattr(bundle, "frame_slots_iso", None)
                      or bundle.frames),
        "cells": sum(len(c) for c in bundle.cells_by_frame),
        "tracks": len([t for t in bundle.tracks
                       if sum(1 for p in t.points
                              if getattr(p, "frame_index", 0) >= 0)
                       >= int((getattr(bundle, "publish_min_hits", None)
                               or {}).get("cell", 2))]),
        # 2026-11-11: `structures` = PUBBLICATE in convective_structures.json
        # (track_coherent=True). `skipped_incoherent` = scartate per track non
        # coerente, dichiarate qui e in latest.json.
        "structures": len(published_structures),
        "skipped_incoherent": skipped_incoherent,
        # Rigetti del gate 110 km/h in questo run (solo conteggio). 1.3.0.38:
        # base = associazioni finali post-Hungarian, dichiarata nel campo
        # `continuity_rejections_basis` (la chiave conteggio e' invariata).
        "continuity_rejections": (
            getattr(bundle, "tracking_metrics", None) or {}).get(
                "continuity_rejections", 0),
        "continuity_rejections_basis": (
            getattr(bundle, "tracking_metrics", None) or {}).get(
                "continuity_rejections_basis"),
        "radar_timestamp": bundle.radar_timestamp_iso,
        "latency_min": bundle.data_latency_minutes,
        "warnings": bundle.warnings,
        "phase2_status": (getattr(bundle, "phase2", None) or {}).get(
            "status", "unavailable"),
    }
    as_of_mode = getattr(bundle, "as_of_mode", None)
    if as_of_mode is not None:
        summary["as_of_mode"] = as_of_mode
    if validate_3d_decl is not None:
        summary["validate_3d"] = validate_3d_decl
    if fp_summary is not None:
        summary["footprints"] = fp_summary
    # 2026-11-12 — TEMPI PER STADIO: la tabella FINALE (che include il tempo di
    # `write_outputs`, noto solo DOPO aver scritto i file) viene persistita in
    # latest.json. `write_outputs` ne ha gia' scritto uno snapshot precedente.
    # Best-effort: un guasto della misura non cambia l'esito del run.
    try:
        output.write_timings(out_dir, getattr(bundle, "timings_ms", None))
    except Exception as exc:                     # misura persa, run intatto
        print(f"[timings] WARNING: timings_ms non aggiornato: {exc}")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    # GitHub Actions: espone status/stats come step outputs (se presente).
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"status={bundle.status}\n")
            fh.write(f"frames={summary['frames']}\n")
            fh.write(f"cells={summary['cells']}\n")
            fh.write(f"tracks={summary['tracks']}\n")
            # 2026-11-11: strutture PUBBLICATE (coerenti), non i candidati
            # scartati; il numero scartato ha un output dedicato.
            fh.write("structure_candidates={}\n".format(
                len(published_structures)))
            fh.write(f"skipped_incoherent={skipped_incoherent}\n")
            fh.write("continuity_rejections={}\n".format(
                summary["continuity_rejections"]))
            fh.write("continuity_rejections_basis={}\n".format(
                summary["continuity_rejections_basis"]))
            fh.write(f"phase2_status={summary['phase2_status']}\n")
            fh.write(f"radar_timestamp={bundle.radar_timestamp_iso or ''}\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())