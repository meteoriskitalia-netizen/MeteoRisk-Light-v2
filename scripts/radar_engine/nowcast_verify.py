#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — nowcast_verify.py (novembre 2026)

VERIFICA AUTOMATICA A POSTERIORI DEL NOWCAST EMESSO.

Quando lo slot osservato corrispondente a un `valid_time` archiviato e'
disponibile, questo modulo:

  1) legge i record leggeri dell'archivio (`nowcast_archive/YYYY/MM/DD/HHMM.json`,
     scritti da `nowcast_archive.py`);
  2) ricalcola il nowcast dallo STESSO slot con lo STESSO codice del run
     (`nowcast_field.compute`): la copia archiviata non contiene il campo
     float, quindi il confronto e' possibile solo ricalcolando. Il
     `source_slot` ricalcolato DEVE coincidere con quello archiviato,
     altrimenti la riga e' `not_verifiable` con motivo
     `recomputed_source_slot_mismatch` (nessun punteggio su un istante
     diverso);
  3) scarica l'SRI OSSERVATO allo stesso `valid_time` e calcola, per i SOLI
     lead UFFICIALI (15/30/60 min) e per ogni soglia GIA' DICHIARATA (0.5 /
     2.0 / 5.0 mm/h), CSI/POD/FAR del nowcast e della PERSISTENZA (campo fermo
     allo slot sorgente). Gli altri 12 frame prodotti per il player (5, 10, 20,
     25, 35, 40, 45, 65, 70, 75, 80, 85, 90, 120, 150, 180 min) NON entrano
nella verifica (dal 1.3.2.38 i lead oltre +60 non sono nemmeno pubblicati):
     sono trasporto cumulativo per la fluidita', non un secondo prodotto da
     validare. La loro affidabilita' si misura nel backtest dedicato a 3 ore
     (`scripts/validation/nowcast_reliability_backtest.py`).

La serie temporale viene accumulata in `data/radar/nowcast_verification.json`
mantenendo INTATTE le METRICHE del riassunto esistente (il file schema 1 con
i 49 casi): lo schema diventa `meteorisk.nowcast_verification/2` e la chiave
`series` contiene una riga per (source_slot, lead, soglia). Un lettore dello
schema 1 continua a leggere le stesse chiavi; dal 2026-12-28 il top-level
`generated_at` avanza a ogni aggiornamento della serie (= `series.generated_at`)
e l'istante originale del riassunto resta in `summary_generated_at`.

Ledger compatto (opzionale, `--ledger-dir`)
-------------------------------------------
Con `--ledger-dir` lo stesso passo scrive anche un record binario da 1102 byte
in `nowcast_ledger.YYYY/MM/DD.bin.zst` (`nowcast_ledger.py`, schema
`meteorisk.nowcast_ledger/1`): istogramma congiunto 8x8, contatori di
contingenza e FSS. Usa gli array `pred/obs/dom` GIA' in memoria (zero rete
aggiuntiva). Il ledger e' l'archivio lungo (nessuna potatura), il file
`nowcast_verification.json` resta la serie operativa a 7 giorni.

MAE/RMSE (intervento 4, sezione 2 del disciplinare)
---------------------------------------------------
Le righe `verified` portano anche `mae_mmh` e `rmse_mmh`: errore assoluto
medio e radice dell'errore quadratico medio in mm/h sui pixel del dominio
valutato (`ok` = dominio & osservato valido & persistenza valida), esatti e
indipendenti dalla soglia (stesso valore sulle 3 righe di soglia del lead).
Campi additivi: le righe vecchie senza i campi restano valide; `null` sulle
righe `not_informative` e `not_verifiable`.

Semantica degli stati (nessun valore inventato)
-----------------------------------------------
- `verified`: osservato presente, punteggi calcolati (possono essere `null`
  se il denominatore e' 0, es. nessun pixel previsto/osservato sopra soglia);
- `not_informative`: osservato presente ma con meno di `--min-rain-pixels`
  pixel >= 0.5 mm/h: i punteggi sarebbero tutti "correct negative";
- `not_verifiable`: osservato assente/non ancora pubblicato, oppure
  ricalcolo non riuscito/non coerente. Porta SEMPRE `null_reason`.

Attesa dichiarata: un valid_time non ancora osservabile non produce una riga
definitiva finche' non scade `--grace-min` (default 90 minuti: il ritardo di
pubblicazione DPC misurato e' ~7 minuti; 90 e' un margine dichiarato, non una
misura). Fino a quel momento la coppia resta `pending` e viene ritentata al
run successivo. Dopo la grazia, l'assenza produce una riga `not_verifiable`
con motivo `observed_missing` (o `observed_slot_mismatch`).

Il modulo NON solleva nel percorso operativo: un guasto di rete o un record
corrotto produce `[WARN]` e il run prosegue. Nessun file di `data/radar/`
diverso da `nowcast_verification.json` viene toccato.

Ripresa, budget e catch-up (1.3.1.10, BUILD=248)
------------------------------------------------
Dal BUILD=248 la verifica gira in un workflow SEPARATO dal radar
(`nowcast-verify.yml`, concurrency group proprio `nowcast-verify`) e deve
restare dentro un budget senza perdere il lavoro fatto:

- **scrittura incrementale per slot**: dopo ogni slot finalizzato il file
  `nowcast_verification.json` viene riscritto in modo atomico (`merge_series`
  + `_atomic_write`); se il processo viene fermato (timeout o errore) gli
  slot gia' valutati restano sul disco e il run successivo riparte da li';
- **finalizza-una-volta**: uno slot viene valutato solo quando TUTTI i lead
  ufficiali presenti nell'archivio (15/30/60) sono risolti: osservato
  disponibile oppure grazia (`--grace-min`) scaduta. Un lead futuro o un
  osservato ancora mancante dentro la grazia lascia l'intero slot `pending`
  (nessun ricalcolo) e si ritenta al run dopo. Cosi' ogni slot si ricalcola
  UNA volta invece di 2-3 volte (lead 15, poi 30, poi 60);
- **riduzione del lavoro**: nella copia di configurazione del verifier sono
  spenti l'ensemble (gia' spento prima) e le nuvole IR (`nowcast_clouds`,
  contesto non pluvio: non entrano in nessuna metrica). I campi nativi
  pluvio restano identici: nessuna modifica al motore;
- **budget**: `--time-budget-s` controlla il tempo prima di ogni slot; a
  budget esaurito il ciclo si ferma in modo pulito con lo stato parziale
  gia' salvato (`stopped_by: time_budget`). Il tetto esterno resta lo
  `timeout-minutes` dello step;
- **catch-up**: `--catchup-hours N` estende la finestra degli slot mancanti
  oltre `--max-lookback-hours` (es. 168 = retention 7 giorni). L'ordine e'
  prima la coda dal ultimo slot della serie in avanti (recupero del buco
  recente), poi i buchi piu' vecchi in ordine cronologico;
- **nessuna riga persa sul push**: `--rows-out` salva le righe nuove in JSONL
  e `--merge-rows` le rifonde nel file appena riallineato a `main` prima del
  push (rebase + retry del workflow).
"""

import argparse
import copy
import datetime as _dt
import json
import os
import sys
import tempfile
import time
import warnings as _pywarnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np

# Bootstrap identico a main.py: eseguibile sia come script sia come modulo.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar_engine import clock as clock_mod            # noqa: E402
from radar_engine import fetch as fetch_mod            # noqa: E402
from radar_engine import nowcast_archive as na         # noqa: E402
from radar_engine import nowcast_field as nf           # noqa: E402
from radar_engine import nowcast_ledger as nledger     # noqa: E402

SCHEMA = "meteorisk.nowcast_verification/2"
SCHEMA_VERSION = 2
PREVIOUS_SCHEMA = "meteorisk.nowcast_verification/1"
SERIES_SCHEMA = "meteorisk.nowcast_verification_series/1"

SERIES_RETENTION_DAYS = 7
GRACE_MIN = 90
MAX_LOOKBACK_HOURS = 4
MAX_SLOTS_PER_RUN = 12
MIN_OBS_RAIN_PIXELS = 100          # come il default di nowcast_replay.py
# 1.3.1.10 (BUILD=248): budget, ripresa e catch-up del backlog.
CATCHUP_HOURS = 0                  # 0 = solo finestra --max-lookback-hours
TIME_BUDGET_S = 0.0                # 0 = nessun tetto interno (solo timeout step)
PREFETCH_WORKERS = 4               # download SRI paralleli dentro un run
SRI_CACHE_CAP = 256                # frame SRI tenuti in cache nel run

_ISO = "%Y-%m-%dT%H:%M:%SZ"
_UTC = _dt.timezone.utc
_STEP_MS = nf.STEP_MIN * 60 * 1000


def _now_ms(now=None):
    if now is None:
        return int(time.time() * 1000)
    if isinstance(now, (int, float)):
        return int(now)
    ms = na.parse_iso_ms(now)
    if ms is None:
        raise ValueError("invalid_now:%r" % (now,))
    return int(ms)


def _iso(ms):
    return clock_mod.iso_from_ms(ms)


def _atomic_write(path, text):
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    json.loads(text)                  # validazione PRIMA della sostituzione
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".nowcast-verify-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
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


def load_document(path):
    """Legge `nowcast_verification.json`; file assente -> {} (dichiarato)."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def row_key(row):
    return (str(row.get("source_slot")),
            int(row.get("lead_min")),
            round(float(row.get("threshold_mmh")), 3),
            str(row.get("variant") or "no_orog"))


def official_leads(record):
    """Lead del record che entrano nella verifica ufficiale (15/30/60).

    Un record vecchio (schema 1, senza flag `official`) viene filtrato con la
    costante di `nowcast_field`: nessun lead viene inventato."""
    out = []
    for lead in record.get("leads") or []:
        try:
            lead_min = int(lead.get("lead_min"))
        except (TypeError, ValueError):
            continue
        flag = lead.get("official")
        if flag is None:
            flag = lead_min in nf.OFFICIAL_LEADS
        if flag and lead_min in nf.OFFICIAL_LEADS:
            out.append(lead)
    return out


def existing_keys(doc):
    out = set()
    for row in ((doc.get("series") or {}).get("rows") or []):
        try:
            out.add(row_key(row))
        except (TypeError, ValueError):
            continue
    return out


# ---------------------------------------------------------------------------
# accesso agli SRI (finestra 6 frame + singolo osservato)
# ---------------------------------------------------------------------------
class SriFetcher(object):
    """Cache per-run degli SRI. Conta i download (misura nei report).

    1.3.1.10: distingue i timestamp gia' in cache da quelli mancanti
    (`missing`, nessun nuovo tentativo nello stesso run) e puo' scaricare in
    parallelo i singoli osservati (`prefetch`, `workers`). La cache e'
    condivisa fra slot consecutivi: le finestre di 6 frame di slot a 10
    minuti di distanza si sovrappongono per 4 frame e non vengono
    riscaricate.
    """

    def __init__(self, config, fetch_fn=None, cap=SRI_CACHE_CAP):
        self.config = config
        self.fetch_fn = fetch_fn or fetch_mod.fetch_frames
        self.cap = int(cap)
        self.cache = {}
        self.missing = set()
        self.downloads = 0
        self.failures = 0

    def _store(self, frames):
        for rd in frames or []:
            if rd is not None and rd.time_ms is not None:
                self.cache[int(rd.time_ms)] = rd
        # cache semplice: gli slot della finestra sono al massimo ~80
        if len(self.cache) > self.cap:
            for key in sorted(self.cache)[:len(self.cache) - self.cap]:
                self.cache.pop(key, None)

    def _fetch_one(self, ts):
        """Un solo frame SRI ancorato a `ts` (thread-safe: nessuno stato)."""
        try:
            frames, _warn, _latest = self.fetch_fn(
                self.config, product="SRI", max_frames=1, anchor_ms=int(ts))
            return frames, None
        except Exception as exc:
            return None, exc

    def prefetch(self, timestamps, workers=PREFETCH_WORKERS):
        """Scarica in parallelo i timestamp mancanti (uno per thread)."""
        todo = []
        for ts in timestamps or []:
            ts = int(ts)
            if ts in self.cache or ts in self.missing or ts in todo:
                continue
            todo.append(ts)
        if not todo:
            return
        n = max(1, min(int(workers or 1), len(todo)))
        if n == 1:
            results = [(ts,) + self._fetch_one(ts) for ts in todo]
        else:
            with ThreadPoolExecutor(max_workers=n) as pool:
                maybe = list(pool.map(self._fetch_one, todo))
            results = [(ts, maybe[i][0], maybe[i][1])
                       for i, ts in enumerate(todo)]
        for ts, frames, exc in results:
            if exc is not None:
                self.failures += 1
                self.missing.add(ts)
                continue
            self.downloads += len(frames or [])
            self._store(frames)
            if ts not in self.cache:
                self.missing.add(ts)

    def get(self, ts):
        ts = int(ts)
        if ts in self.cache:
            return self.cache[ts]
        if ts in self.missing:
            return None
        self.prefetch([ts], workers=1)
        return self.cache.get(ts)

    def window(self, end_ms, n=6):
        end_ms = int(end_ms)
        expected = [end_ms - k * _STEP_MS for k in range(n - 1, -1, -1)]
        if all(ts in self.cache for ts in expected):
            return [self.cache[ts] for ts in expected]
        cached = [ts for ts in expected if ts in self.cache]
        if cached:
            # riuso parziale (slot consecutivi): scarica solo i frame mancanti
            missing = [ts for ts in expected if ts not in self.cache]
            self.prefetch(missing, workers=min(4, len(missing)))
            return [self.cache[ts] for ts in expected if ts in self.cache]
        try:
            frames, _warn, _latest = self.fetch_fn(
                self.config, product="SRI", max_frames=n, anchor_ms=end_ms)
        except Exception:
            self.failures += 1
            return []
        self.downloads += len(frames or [])
        self._store(frames)
        for ts in expected:
            if ts not in self.cache:
                self.missing.add(ts)
        return [self.cache[ts] for ts in expected if ts in self.cache]


class _Bundle(object):
    """Bundle minimo per `nowcast_field.compute` (solo dpc_bundle)."""

    def __init__(self, rasters):
        self.dpc_bundle = {"entries": {
            int(rd.time_ms): {"sri": {"raster": rd}} for rd in rasters}}
        self.warnings = []
        self._nowcast_verification = {}


def _default_compute(bundle, config, clk, orographic=None):
    return nf.compute(bundle, config, clk, list(bundle.warnings), out_dir=None,
                      orographic=orographic)


def _compute_config(config):
    """Copia di configurazione per il ricalcolo della verifica (1.3.1.10).

    - solo i lead ufficiali 15/30/60;
    - ensemble spento (la verifica misura il deterministico: 1.3.0.93);
    - nuvole IR spente: sono CONTESTO (non pioggia), non entrano in nessuna
      metrica e il loro build costa ~40% del compute + download rete. I campi
      pluvio nativi restano identici (nessuna dipendenza da nowcast_clouds).
    """
    compute_config = dict(config or {})
    compute_config["nowcast_leads_min"] = tuple(nf.OFFICIAL_LEADS)
    compute_config["ensemble"] = dict(
        (config or {}).get("ensemble") or {}, enabled=False)
    compute_config["nowcast_clouds"] = dict(
        (config or {}).get("nowcast_clouds") or {}, enabled=False)
    return compute_config


def _run_compute(compute_fn, bundle, compute_config, clk, orographic=None):
    """Chiama il compute sopprimendo i warning numerici (non i valori)."""
    with np.errstate(all="ignore"), _pywarnings.catch_warnings():
        _pywarnings.simplefilter("ignore")
        return compute_fn(bundle, compute_config, clk,
                          orographic=orographic)


# ---------------------------------------------------------------------------
# coordinate e punteggi
# ---------------------------------------------------------------------------
def _lonlat(rd, row, col):
    try:
        lon, lat = rd.pixel_to_lonlat(int(row), int(col))
    except (AttributeError, TypeError, ValueError):
        return None
    if not (np.isfinite(lon) and np.isfinite(lat)):
        return None
    return {"lat": round(float(lat), 5), "lon": round(float(lon), 5)}


def peak_observed(obs, dom, rd):
    masked = np.where(dom, obs, -np.inf)
    if not np.isfinite(masked).any():
        return None
    idx = int(np.argmax(masked))
    if not np.isfinite(masked.ravel()[idx]):
        return None
    row, col = np.unravel_index(idx, masked.shape)
    pos = _lonlat(rd, row, col)
    if pos is None:
        return None
    return {"mmh": round(float(obs[row, col]), 3), "lat": pos["lat"],
            "lon": pos["lon"]}


def _centroid(mask, rd):
    rows, cols = np.nonzero(mask)
    if rows.size == 0:
        return None
    return _lonlat(rd, int(round(float(rows.mean()))),
                   int(round(float(cols.mean()))))


def scores_row(source_slot, lead, valid_iso, threshold, pred, pers, obs,
               domain, rd, min_rain_pixels=MIN_OBS_RAIN_PIXELS,
               variant="no_orog"):
    """Una riga (slot, lead, soglia, variante). Nessun valore se il dato manca."""
    ok = (np.isfinite(pred) & np.isfinite(obs)
          & np.asarray(domain, dtype=bool))
    n_obs_rain = int(np.sum(obs[ok] >= 0.5))
    base = {
        "source_slot": source_slot,
        "lead_min": int(lead),
        "valid_time": valid_iso,
        "threshold_mmh": float(threshold),
        "variant": str(variant),
        "n_px_observed": n_obs_rain,
        "domain_pixels": int(ok.sum()),
        "n_px_observed_ge_threshold": int(np.sum(obs[ok] >= threshold)),
        "n_px_predicted_ge_threshold": int(np.sum(pred[ok] >= threshold)),
    }
    peak = peak_observed(obs, ok, rd)
    if n_obs_rain < int(min_rain_pixels):
        base.update({
            "status": "not_informative",
            "null_reason": "no_observed_rain_below_min_pixels",
            "csi_nowcast": None, "pod": None, "far": None,
            "csi_persistenza": None,
            "pod_persistenza": None, "far_persistenza": None,
            "hits": None, "misses": None, "false_alarms": None,
            "correct_negatives": None,
            "hits_persistenza": None, "misses_persistenza": None,
            "false_alarms_persistenza": None,
            "correct_negatives_persistenza": None,
            "beats_persistence": None,
            "mae_mmh": None, "rmse_mmh": None,
            "peak_observed": peak,
            "error_location": None,
        })
        return base

    cn = nf.contingency(pred, obs, ok, threshold)
    cp = nf.contingency(pers, obs, ok, threshold)
    sn, sp = nf.scores(cn), nf.scores(cp)
    pm = (pred >= threshold) & ok
    om = (obs >= threshold) & ok
    beats = None
    if sn["csi"] is not None and sp["csi"] is not None:
        beats = bool(sn["csi"] > sp["csi"])
    # MAE/RMSE esatti sul dominio valutato (mm/h), indipendenti dalla soglia:
    # additivi per la serie (stessa definizione per ogni riga di soglia).
    diff = (np.asarray(pred)[ok].astype(np.float64)
            - np.asarray(obs)[ok].astype(np.float64))
    mae = round(float(np.mean(np.abs(diff))), 4)
    rmse = round(float(np.sqrt(np.mean(diff * diff))), 4)
    base.update({
        "status": "verified",
        "null_reason": None,
        "csi_nowcast": sn["csi"], "pod": sn["pod"], "far": sn["far"],
        "csi_persistenza": sp["csi"],
        "pod_persistenza": sp["pod"], "far_persistenza": sp["far"],
        "hits": sn["hits"], "misses": sn["misses"],
        "false_alarms": sn["false_alarms"],
        "correct_negatives": sn["correct_negatives"],
        "hits_persistenza": sp["hits"], "misses_persistenza": sp["misses"],
        "false_alarms_persistenza": sp["false_alarms"],
        "correct_negatives_persistenza": sp["correct_negatives"],
        "beats_persistence": beats,
        "mae_mmh": mae, "rmse_mmh": rmse,
        "peak_observed": peak,
        "error_location": {
            "false_alarm_centroid": _centroid(pm & (~om), rd),
            "miss_centroid": _centroid(om & (~pm), rd),
        },
    })
    return base


def not_verifiable_rows(source_slot, lead, valid_iso, reason,
                        n_px_observed=None):
    """Una riga per soglia con stato `not_verifiable` e motivo esplicito."""
    rows = []
    for thr in nf.VERIFY_THRESHOLDS_MMH:
        rows.append({
            "source_slot": source_slot,
            "lead_min": int(lead),
            "valid_time": valid_iso,
            "threshold_mmh": float(thr),
            "variant": None,
            "status": "not_verifiable",
            "null_reason": reason,
            "n_px_observed": n_px_observed,
            "domain_pixels": None,
            "n_px_observed_ge_threshold": None,
            "n_px_predicted_ge_threshold": None,
            "csi_nowcast": None, "pod": None, "far": None,
            "csi_persistenza": None,
            "pod_persistenza": None, "far_persistenza": None,
            "hits": None, "misses": None, "false_alarms": None,
            "correct_negatives": None,
            "hits_persistenza": None, "misses_persistenza": None,
            "false_alarms_persistenza": None,
            "correct_negatives_persistenza": None,
            "beats_persistence": None,
            "mae_mmh": None, "rmse_mmh": None,
            "peak_observed": None,
            "error_location": None,
        })
    return rows


def _pooled(rows):
    """Somme di contingenza, CSI pooled (H/(H+M+F)), POD, FAR e bias
    di frequenza ((H+F)/(H+M), stessa formula di
    `nowcast_field.bias_by_lead`) sui totali; conteggi anche per la
    persistenza. Chiavi additive rispetto agli usi esistenti."""
    h = sum(int(r.get("hits") or 0) for r in rows)
    m = sum(int(r.get("misses") or 0) for r in rows)
    f = sum(int(r.get("false_alarms") or 0) for r in rows)
    cn = sum(int(r.get("correct_negatives") or 0) for r in rows)
    hp = sum(int(r.get("hits_persistenza") or 0) for r in rows)
    mp = sum(int(r.get("misses_persistenza") or 0) for r in rows)
    fp = sum(int(r.get("false_alarms_persistenza") or 0) for r in rows)
    cnp = sum(int(r.get("correct_negatives_persistenza") or 0) for r in rows)

    def csi(a, b, c):
        den = a + b + c
        return round(a / den, 4) if den else None

    return {
        "n_rows": len(rows),
        "hits": h, "misses": m, "false_alarms": f, "correct_negatives": cn,
        "csi_nowcast": csi(h, m, f),
        "pod": round(h / (h + m), 4) if (h + m) else None,
        "far": round(f / (h + f), 4) if (h + f) else None,
        "bias": round((h + f) / float(h + m), 4) if (h + m) else None,
        "hits_persistenza": hp, "misses_persistenza": mp,
        "false_alarms_persistenza": fp,
        "correct_negatives_persistenza": cnp,
        "csi_persistenza": csi(hp, mp, fp),
        "pod_persistenza": round(hp / (hp + mp), 4) if (hp + mp) else None,
        "far_persistenza": round(fp / (hp + fp), 4) if (hp + fp) else None,
        "bias_persistenza": (round((hp + fp) / float(hp + mp), 4)
                             if (hp + mp) else None),
    }


def orography_ab(rows, min_cases=5):
    """A/B orografia: stessi slot, varianti `orog` e `no_orog` + persistenza.

    Confronto APPAIATO per (slot, lead, soglia): entrano solo le celle in cui
    ENTRAMBE le varianti hanno una riga `verified`, cosi' la differenza non e'
    un effetto di campione. Il verdetto usa il CSI pooled sui totali di
    contingenza (H/(H+M+F)), non la media di CSI con denominatori diversi.
    """
    verified = [r for r in rows if r.get("status") == "verified"]
    by = {}
    for r in verified:
        v = str(r.get("variant") or "no_orog")
        key = (int(r.get("lead_min")), round(float(r.get("threshold_mmh")), 3),
               str(r.get("source_slot")))
        by.setdefault(key, {})[v] = r
    paired = {k: d for k, d in by.items()
              if "orog" in d and "no_orog" in d}
    out = {
        "schema": "meteorisk.nowcast_orography_ab/1",
        "variant_key": "variant",
        "variants": ["orog", "no_orog", "persistenza"],
        "min_cases_per_verdict": int(min_cases),
        "paired_cases": len(paired),
        "cells": [],
        "overall": {},
        "null_reason": None,
    }
    if not paired:
        out["null_reason"] = "no_paired_verified_cases"
        out["beats_persistence_no_orog"] = None
        out["beats_persistence_orog"] = None
        out["orog_beats_no_orog"] = None
        return out

    orog_rows = [d["orog"] for d in paired.values()]
    no_rows = [d["no_orog"] for d in paired.values()]
    wins = {"orog": 0, "no_orog": 0, "tie": 0}
    lead_thr = {}
    for d in paired.values():
        o = d["orog"].get("csi_nowcast")
        n = d["no_orog"].get("csi_nowcast")
        if o is None or n is None:
            continue
        if o > n:
            wins["orog"] += 1
        elif n > o:
            wins["no_orog"] += 1
        else:
            wins["tie"] += 1
        key = (int(d["orog"]["lead_min"]),
               round(float(d["orog"]["threshold_mmh"]), 3))
        lead_thr.setdefault(key, {"orog": [], "no_orog": []})
        lead_thr[key]["orog"].append(d["orog"])
        lead_thr[key]["no_orog"].append(d["no_orog"])

    for (lead, thr) in sorted(lead_thr):
        cell = lead_thr[(lead, thr)]
        po = _pooled(cell["orog"])
        pn = _pooled(cell["no_orog"])
        out["cells"].append({
            "lead_min": lead, "threshold_mmh": thr,
            "n_cases": po["n_rows"],
            "csi_orog": po["csi_nowcast"],
            "csi_no_orog": pn["csi_nowcast"],
            "csi_persistenza": po["csi_persistenza"],
            "pod_orog": po["pod"], "pod_no_orog": pn["pod"],
            "far_orog": po["far"], "far_no_orog": pn["far"],
            "delta_csi_orog_minus_no_orog": (
                round(po["csi_nowcast"] - pn["csi_nowcast"], 4)
                if (po["csi_nowcast"] is not None
                    and pn["csi_nowcast"] is not None) else None),
        })

    po = _pooled(orog_rows)
    pn = _pooled(no_rows)
    out["overall"] = {"orog": po, "no_orog": pn}
    out["case_wins"] = wins
    enough = len(paired) >= int(min_cases)

    def _better(a, b):
        if not enough or a is None or b is None:
            return None
        return bool(a > b)

    out["beats_persistence_orog"] = _better(po["csi_nowcast"],
                                            po["csi_persistenza"])
    out["beats_persistence_no_orog"] = _better(pn["csi_nowcast"],
                                               pn["csi_persistenza"])
    out["orog_beats_no_orog"] = _better(po["csi_nowcast"], pn["csi_nowcast"])
    if not enough:
        out["null_reason"] = "paired_cases_below_%d" % int(min_cases)
    out["decision"] = (
        "l'orografia MIGLIORA il nowcast" if out["orog_beats_no_orog"] is True
        else "l'orografia PEGGIORA il nowcast" if out["orog_beats_no_orog"] is False
        else "non conclusivo (casi insufficienti o pari)")
    return out


def stau_ab(rows, min_cases=5):
    """A/B sperimentale STAU (`stau` vs `no_orog` + persistenza).

    Stesso disegno appaiato di `orography_ab`: entrano solo le celle
    (slot, lead, soglia) con righe `verified` in ENTRAMBE le varianti.
    La variante `stau` e' la modalita' SPERIMENTALE `orographic_stau`
    (flag spento in produzione; qui ricalcolata con `--stau-ab` o
    `orographic_stau.verify_ab=true`), `no_orog` e' la produzione.
    """
    verified = [r for r in rows if r.get("status") == "verified"]
    by = {}
    for r in verified:
        v = str(r.get("variant") or "no_orog")
        if v not in ("stau", "no_orog"):
            continue
        key = (int(r.get("lead_min")), round(float(r.get("threshold_mmh")), 3),
               str(r.get("source_slot")))
        by.setdefault(key, {})[v] = r
    paired = {k: d for k, d in by.items() if "stau" in d and "no_orog" in d}
    out = {
        "schema": "meteorisk.nowcast_stau_ab/1",
        "variant_key": "variant",
        "variants": ["stau", "no_orog", "persistenza"],
        "min_cases_per_verdict": int(min_cases),
        "paired_cases": len(paired),
        "cells": [],
        "overall": {},
        "null_reason": None,
    }
    if not paired:
        out["null_reason"] = "no_paired_verified_cases"
        out["beats_persistence_stau"] = None
        out["beats_persistence_no_orog"] = None
        out["stau_beats_no_orog"] = None
        return out
    stau_rows = [d["stau"] for d in paired.values()]
    no_rows = [d["no_orog"] for d in paired.values()]
    wins = {"stau": 0, "no_orog": 0, "tie": 0}
    lead_thr = {}
    for d in paired.values():
        s = d["stau"].get("csi_nowcast")
        n = d["no_orog"].get("csi_nowcast")
        if s is None or n is None:
            continue
        if s > n:
            wins["stau"] += 1
        elif n > s:
            wins["no_orog"] += 1
        else:
            wins["tie"] += 1
        key = (int(d["stau"]["lead_min"]),
               round(float(d["stau"]["threshold_mmh"]), 3))
        lead_thr.setdefault(key, {"stau": [], "no_orog": []})
        lead_thr[key]["stau"].append(d["stau"])
        lead_thr[key]["no_orog"].append(d["no_orog"])
    for (lead, thr) in sorted(lead_thr):
        cell = lead_thr[(lead, thr)]
        ps = _pooled(cell["stau"])
        pn = _pooled(cell["no_orog"])
        out["cells"].append({
            "lead_min": lead, "threshold_mmh": thr,
            "n_cases": ps["n_rows"],
            "csi_stau": ps["csi_nowcast"],
            "csi_no_orog": pn["csi_nowcast"],
            "csi_persistenza": ps["csi_persistenza"],
            "pod_stau": ps["pod"], "pod_no_orog": pn["pod"],
            "far_stau": ps["far"], "far_no_orog": pn["far"],
            "bias_stau": ps["bias"], "bias_no_orog": pn["bias"],
            "delta_csi_stau_minus_no_orog": (
                round(ps["csi_nowcast"] - pn["csi_nowcast"], 4)
                if (ps["csi_nowcast"] is not None
                    and pn["csi_nowcast"] is not None) else None),
        })
    ps = _pooled(stau_rows)
    pn = _pooled(no_rows)
    out["overall"] = {"stau": ps, "no_orog": pn}
    out["case_wins"] = wins
    enough = len(paired) >= int(min_cases)

    def _better(a, b):
        if not enough or a is None or b is None:
            return None
        return bool(a > b)

    out["beats_persistence_stau"] = _better(ps["csi_nowcast"],
                                            ps["csi_persistenza"])
    out["beats_persistence_no_orog"] = _better(pn["csi_nowcast"],
                                               pn["csi_persistenza"])
    out["stau_beats_no_orog"] = _better(ps["csi_nowcast"],
                                        pn["csi_nowcast"])
    if not enough:
        out["null_reason"] = "paired_cases_below_%d" % int(min_cases)
    out["decision"] = (
        "lo stau SPERIMENTALE migliora il nowcast"
        if out["stau_beats_no_orog"] is True
        else "lo stau SPERIMENTALE peggiora il nowcast"
        if out["stau_beats_no_orog"] is False
        else "non conclusivo (casi insufficienti o pari)")
    return out


# ---------------------------------------------------------------------------
# fusione nella serie (schema 2, riassunto intatto)
# ---------------------------------------------------------------------------
def _parse_row_valid(row):
    try:
        return na.parse_iso_ms(row.get("valid_time"))
    except (TypeError, ValueError):
        return None


def merge_series(doc, new_rows, now_ms, retention_days=SERIES_RETENTION_DAYS,
                 min_rain_pixels=MIN_OBS_RAIN_PIXELS):
    """Fonde le righe nella serie senza toccare le METRICHE del riassunto
    schema 1; aggiorna il top-level `generated_at` all'istante del merge."""
    original = copy.deepcopy(doc or {})
    merged = {}
    for row in ((original.get("series") or {}).get("rows") or []):
        try:
            merged[row_key(row)] = row
        except (TypeError, ValueError):
            continue
    for row in new_rows or []:
        merged[row_key(row)] = row

    cutoff = int(now_ms) - int(retention_days) * 86400000
    kept = []
    for key in sorted(merged, key=lambda k: (
            _parse_row_valid(merged[k]) or 0, k[1], k[2])):
        row = merged[key]
        valid_ms = _parse_row_valid(row)
        if valid_ms is not None and valid_ms < cutoff:
            continue
        kept.append(row)

    out = original
    had_summary = "cases_total" in original
    # 2026-12-28 — FRESCHEZZA DEL TOP-LEVEL (metriche schema 1 intatte):
    # il riassunto schema 1 non si ricalcola, ma `generated_at` deve dire
    # quando il documento e' stato aggiornato l'ultima volta. Prima restava
    # fermo all'istante del riassunto (2026-11-24T11:26:55Z) mentre
    # `series.generated_at` era di oggi: i monitor che leggono il top-level
    # vedevano un file fermo da settimane. L'istante originale del riassunto
    # si conserva in `summary_generated_at`; il blocco `freshness` dichiara
    # `generated_at` come campo canonico (= series.generated_at).
    summary_generated_at = original.get("summary_generated_at")
    if summary_generated_at is None and original.get("generated_at") is not None:
        summary_generated_at = original.get("generated_at")
    now_iso = _iso(now_ms)
    out["generated_at"] = now_iso
    if summary_generated_at is not None:
        out["summary_generated_at"] = summary_generated_at
    out["schema"] = SCHEMA
    out["schema_version"] = SCHEMA_VERSION
    out["compatibility"] = {
        "previous_schema": PREVIOUS_SCHEMA,
        "summary_keys_preserved": had_summary,
        "summary_note": (
            "Le METRICHE del riassunto schema 1 (status, beats_persistence, "
            "cases_total, leads, decision_rule, ...) NON vengono ricalcolate "
            "ne' modificate da questo modulo: la serie operativa si aggiunge "
            "sotto `series`. `generated_at` e' l'istante dell'ultimo "
            "aggiornamento del documento (= series.generated_at); "
            "`summary_generated_at` conserva l'istante del riassunto schema 1."),
        "series_key": "series",
        "canonical_freshness_field": "generated_at",
        "unknown_keys_ignored_by_v1_readers": True,
    }
    old_series = original.get("series") if isinstance(
        original.get("series"), dict) else {}
    series = dict(old_series)
    series.update({
        "schema": SERIES_SCHEMA,
        "generated_at": now_iso,
        "retention_days": int(retention_days),
        "min_rain_pixels_per_case_lead": int(min_rain_pixels),
        "thresholds_mmh": list(nf.VERIFY_THRESHOLDS_MMH),
        "leads_min": list(nf.OFFICIAL_LEADS),
        "counts": {
            "rows": len(kept),
            "slots": len({str(r.get("source_slot")) for r in kept}),
            "verified": sum(1 for r in kept if r.get("status") == "verified"),
            "not_informative": sum(
                1 for r in kept if r.get("status") == "not_informative"),
            "not_verifiable": sum(
                1 for r in kept if r.get("status") == "not_verifiable"),
        },
        "rows": kept,
    })
    out["series"] = series
    out["freshness"] = {
        "canonical_field": "generated_at",
        "generated_at": now_iso,
        "series_generated_at": now_iso,
        "summary_generated_at": summary_generated_at,
        "note": ("generated_at = ultimo aggiornamento del documento (serie "
                 "operativa); summary_generated_at = istante del riassunto "
                 "schema 1, non ricalcolato."),
    }
    out["orography_ab"] = orography_ab(kept)
    if any(str(r.get("variant")) == "stau" for r in kept) or \
            "stau_orographic_ab" in original:
        out["stau_orographic_ab"] = stau_ab(kept)
    return out


def merge_rows_file(verification_path, rows_path, now_ms,
                    retention_days=SERIES_RETENTION_DAYS,
                    min_rain_pixels=MIN_OBS_RAIN_PIXELS):
    """Rifonde le righe JSONL di `--rows-out` nel file di verifica (1.3.1.10).

    Usata dal workflow dopo `git pull --rebase` prima del push su main: se il
    file remoto e' cambiato durante il run (o arriva un'altra serie), le
    righe nuove di questo run vengono rifuse con `merge_series` invece di
    sovrascrivere il file. Idempotente: stesse righe -> stesso contenuto.
    """
    doc = load_document(verification_path)
    rows = []
    corrupt = 0
    try:
        with open(rows_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    corrupt += 1
                    continue
                if isinstance(row, dict):
                    rows.append(row)
                else:
                    corrupt += 1
    except OSError:
        return {"rows": 0, "corrupt": 0, "written": False}
    if not rows:
        return {"rows": 0, "corrupt": corrupt, "written": False}
    out = merge_series(doc, rows, now_ms, retention_days=retention_days,
                       min_rain_pixels=min_rain_pixels)
    # 2026-12-20 (audit F06): JSON compatto (niente indent=1): stessi dati,
    # 22,18 MB -> ~17,1 MB misurati sul file reale.
    _atomic_write(verification_path,
                  json.dumps(out, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")))
    return {"rows": len(rows), "corrupt": corrupt, "written": True}


# ---------------------------------------------------------------------------
# verifica
# ---------------------------------------------------------------------------
def verify_pending(archive_root, verification_path, config, now=None,
                   fetch_fn=None, compute_fn=None,
                   grace_min=GRACE_MIN,
                   max_lookback_hours=MAX_LOOKBACK_HOURS,
                   max_slots=MAX_SLOTS_PER_RUN,
                   min_rain_pixels=MIN_OBS_RAIN_PIXELS,
                   retention_days=SERIES_RETENTION_DAYS,
                   from_iso=None, to_iso=None, force=False,
                   ledger_dir=None,
                   catchup_hours=CATCHUP_HOURS,
                   time_budget_s=TIME_BUDGET_S,
                   rows_out=None,
                   prefetch_workers=PREFETCH_WORKERS,
                   stau_variant=False):
    """Verifica le coppie (slot, lead) dovute e non ancora nella serie.

    1.3.1.10 (BUILD=248): scrittura incrementale dopo ogni slot, budget di
    tempo (`time_budget_s`), finalizza-una-volta (uno slot si valuta solo
    quando tutti i lead ufficiali sono risolti), catch-up del backlog
    (`catchup_hours`). Ritorna un dizionario di misure. Non solleva per dati
    mancanti; un record corrotto viene contato e saltato.
    """
    t0 = time.time()
    now_ms = _now_ms(now)
    doc = load_document(verification_path)
    done = set() if force else existing_keys(doc)
    want_stau = bool(stau_variant or
                     ((config or {}).get("orographic_stau") or {}).get(
                         "verify_ab", False))
    if want_stau and not force:
        # con la variante sperimentale servono anche le righe `stau`:
        # una coppia e' gia' fatta solo se ha la variante `stau`.
        done_pairs = {(key[0], key[1]) for key in done if key[3] == "stau"}
    else:
        done_pairs = {(key[0], key[1]) for key in done}
    fetcher = SriFetcher(config, fetch_fn=fetch_fn)
    compute_fn = compute_fn or _default_compute
    grace_ms = int(grace_min) * 60000
    cutoff_ms = now_ms - int(retention_days) * 86400000

    start_ms = now_ms - int(max_lookback_hours) * 3600000
    if catchup_hours and int(catchup_hours) > 0:
        start_ms = min(start_ms, now_ms - int(catchup_hours) * 3600000)
    end_ms = now_ms
    if from_iso:
        start_ms = na.parse_iso_ms(from_iso)
    if to_iso:
        end_ms = na.parse_iso_ms(to_iso)

    stats = {
        "now": _iso(now_ms),
        "window": {"from": _iso(start_ms), "to": _iso(end_ms)},
        "catchup_hours": int(catchup_hours or 0),
        "time_budget_s": float(time_budget_s or 0.0),
        "grace_min": int(grace_min),
        "records_seen": 0,
        "slots_due": 0,
        "slots_capped": 0,
        "slots_deferred_cap": 0,
        "slots_deferred_budget": 0,
        "slots_pending": 0,
        "slots_evaluated": 0,
        "pairs_pending": 0,
        "rows_added": 0,
        "rows_verified": 0,
        "rows_not_informative": 0,
        "rows_not_verifiable": 0,
        "player_leads_skipped": 0,
        "records_corrupt": 0,
        "sri_downloads": 0,
        "sri_failures": 0,
        "incremental_writes": 0,
        "stopped_by": None,
        "ledger_dir": os.path.abspath(ledger_dir) if ledger_dir else None,
        "ledger_records": 0,
        "ledger_records_merged": 0,
        "ledger_day_bytes": 0,
        "ledger_seconds": 0.0,
        "warnings": [],
    }
    written_any = False
    rows_fh = None
    if rows_out:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(rows_out)) or ".",
                        exist_ok=True)
            rows_fh = open(rows_out, "w", encoding="utf-8", newline="\n")
        except OSError as exc:
            stats["warnings"].append("rows_out_failed:%s:%s" % (
                exc.__class__.__name__, exc))
            rows_fh = None

    def _flush_rows_out(rows):
        if rows_fh is None:
            return
        try:
            for row in rows:
                rows_fh.write(json.dumps(
                    row, ensure_ascii=False, allow_nan=False) + "\n")
            rows_fh.flush()
        except (OSError, ValueError, TypeError) as exc:
            stats["warnings"].append("rows_out_write_failed:%s:%s" % (
                exc.__class__.__name__, exc))

    def _persist(slot_rows):
        nonlocal doc, written_any
        doc = merge_series(doc, slot_rows, now_ms,
                           retention_days=retention_days,
                           min_rain_pixels=min_rain_pixels)
        _atomic_write(verification_path,
                      json.dumps(doc, ensure_ascii=False, allow_nan=False,
                                 separators=(",", ":")))
        written_any = True
        stats["incremental_writes"] += 1
        _flush_rows_out(slot_rows)

    # raggruppa le coppie dovute per slot sorgente (un solo ricalcolo)
    slots_map = {}
    for rec in na.iter_records(archive_root):
        stats["records_seen"] += 1
        if not rec.get("available"):
            continue
        slot_iso = rec.get("source_slot")
        if not slot_iso:
            continue
        try:
            slot_ms = na.parse_iso_ms(slot_iso)
        except (TypeError, ValueError):
            stats["records_corrupt"] += 1
            continue
        if slot_ms is None or slot_ms < start_ms or slot_ms > end_ms:
            continue
        for lead in rec.get("leads") or []:
            try:
                lead_min = int(lead.get("lead_min"))
                valid_ms = na.parse_iso_ms(lead.get("valid_time"))
            except (TypeError, ValueError):
                stats["records_corrupt"] += 1
                continue
            if lead_min not in nf.OFFICIAL_LEADS:
                # frame del player: registrati nell'archivio, NON verificati
                stats["player_leads_skipped"] += 1
                continue
            if valid_ms is None:
                continue
            if valid_ms < cutoff_ms:
                # riga che la retention cancellerebbe subito: non si ricalcola
                continue
            # una coppia e' chiusa se esiste gia' una qualunque delle sue 3
            # righe di soglia (le righe si scrivono sempre tutte e 3 insieme)
            if (str(slot_iso), lead_min) in done_pairs:
                continue
            slots_map.setdefault((str(slot_iso), slot_ms), []).append(
                (lead_min, valid_ms, lead.get("valid_time")))

    # PRIORITA': prima la coda dall'ultimo slot della serie in avanti (buco
    # recente, es. dal 07:35Z), in ordine cronologico; poi i buchi piu'
    # vecchi, sempre in ordine cronologico.
    existing_slots = sorted({key[0] for key in done})
    last_slot_ms = None
    if existing_slots:
        try:
            last_slot_ms = na.parse_iso_ms(existing_slots[-1])
        except (TypeError, ValueError):
            last_slot_ms = None
    groups = sorted(slots_map.items(), key=lambda kv: kv[0][1])
    if last_slot_ms is None:
        frontier, older = groups, []
    else:
        frontier = [g for g in groups if g[0][1] >= last_slot_ms]
        older = [g for g in groups if g[0][1] < last_slot_ms]
    ordered = frontier + older
    stats["slots_due"] = len(ordered)

    for idx, ((slot_iso, slot_ms), due_all) in enumerate(ordered):
        if stats["slots_evaluated"] >= int(max_slots):
            remaining = len(ordered) - idx
            stats["stopped_by"] = "max_slots"
            stats["slots_deferred_cap"] += remaining
            stats["slots_capped"] += remaining
            break
        if float(time_budget_s or 0.0) > 0.0 and \
                (time.time() - t0) >= float(time_budget_s):
            remaining = len(ordered) - idx
            stats["stopped_by"] = "time_budget"
            stats["slots_deferred_budget"] += remaining
            stats["slots_capped"] += remaining
            break

        due_sorted = sorted(due_all, key=lambda x: (x[0], x[1]))
        # 1) se un lead ufficiale non e' ancora dovuto, l'intero slot resta
        #    pending: nessun fetch e nessun ricalcolo finche' non sono dovuti
        #    tutti (finalizza-una-volta).
        future = [d for d in due_sorted if d[1] > now_ms]
        if future:
            stats["slots_pending"] += 1
            stats["pairs_pending"] += len(due_sorted)
            continue

        # 2) scarica gli osservati (in parallelo) e classifica i lead
        fetcher.prefetch([d[1] for d in due_sorted],
                         workers=prefetch_workers)
        observed = {}
        for lead_min, valid_ms, _valid_iso in due_sorted:
            observed[(lead_min, valid_ms)] = fetcher.get(valid_ms)
        to_score = [d for d in due_sorted
                    if observed[(d[0], d[1])] is not None]
        missing = [d for d in due_sorted
                   if observed[(d[0], d[1])] is None]
        expired_missing = [d for d in missing
                           if now_ms >= d[1] + grace_ms]
        pending_missing = [d for d in missing
                           if now_ms < d[1] + grace_ms]
        if pending_missing:
            # osservato non ancora pubblicato dentro la grazia: si ritenta al
            # run successivo senza ricalcolare lo slot (e senza scrivere righe
            # parziali che andrebbero poi completate con un altro compute).
            stats["slots_pending"] += 1
            stats["pairs_pending"] += len(pending_missing)
            continue

        slot_rows = []
        for lead_min, _valid_ms, valid_iso in expired_missing:
            slot_rows.extend(not_verifiable_rows(
                slot_iso, lead_min, valid_iso, "observed_missing"))
        # se non c'e' nessun osservato da confrontare, le righe not_verifiable
        # dei lead oltre la grazia sono gia' definitive (nessun ricalcolo).
        slot_finalized = bool(not to_score and slot_rows)

        if to_score:
            frames = fetcher.window(slot_ms, n=nf.FRAMES_WANTED)
            if len(frames) < 3:
                reason = "sri_frames_lt_3"
                if any(now_ms < v + grace_ms for _l, v, _i in to_score):
                    stats["slots_pending"] += 1
                    stats["pairs_pending"] += len(to_score)
                    continue
                for lead_min, _valid_ms, valid_iso in to_score:
                    slot_rows.extend(not_verifiable_rows(
                        slot_iso, lead_min, valid_iso, reason))
                slot_finalized = True
            else:
                clk = clock_mod.Clock.at_ms(int(frames[-1].time_ms))
                bundle = _Bundle(frames)
                compute_config = _compute_config(config)
                try:
                    payload, native = _run_compute(
                        compute_fn, bundle, compute_config, clk, None)
                except Exception as exc:
                    stats["warnings"].append("compute_failed:%s:%s" % (
                        exc.__class__.__name__, exc))
                    payload, native = {
                        "available": False,
                        "null_reason": "compute_error:%s" % (
                            exc.__class__.__name__)}, None
                cfg_orog = bool(((config or {}).get(
                    "orographic_enhancement") or {}).get("enabled", True))
                primary_variant = "orog" if cfg_orog else "no_orog"
                ab_variant = "no_orog" if cfg_orog else "orog"
                try:
                    payload_ab, native_ab = _run_compute(
                        compute_fn, bundle, compute_config, clk,
                        (not cfg_orog))
                except Exception as exc:
                    stats["warnings"].append("compute_ab_failed:%s:%s" % (
                        exc.__class__.__name__, exc))
                    payload_ab, native_ab = None, None
                payload_stau, native_stau = None, None
                if want_stau:
                    try:
                        cfg_stau = dict(compute_config)
                        _stau_cfg = dict((compute_config.get(
                            "orographic_stau") or {}))
                        _stau_cfg["enabled"] = True
                        cfg_stau["orographic_stau"] = _stau_cfg
                        payload_stau, native_stau = _run_compute(
                            compute_fn, bundle, cfg_stau, clk, None)
                    except Exception as exc:
                        stats["warnings"].append(
                            "compute_stau_failed:%s:%s" % (
                                exc.__class__.__name__, exc))
                        payload_stau, native_stau = None, None
                if not payload.get("available") or native is None:
                    reason = payload.get("null_reason") or "nowcast_unavailable"
                    if any(now_ms < v + grace_ms for _l, v, _i in to_score):
                        stats["slots_pending"] += 1
                        stats["pairs_pending"] += len(to_score)
                        continue
                    for lead_min, _valid_ms, valid_iso in to_score:
                        slot_rows.extend(not_verifiable_rows(
                            slot_iso, lead_min, valid_iso, reason))
                    slot_finalized = True
                elif payload.get("source_slot") != slot_iso:
                    reason = "recomputed_source_slot_mismatch"
                    stats["warnings"].append(
                        "%s: %s (archiviato %s)" % (
                            reason, payload.get("source_slot"), slot_iso))
                    for lead_min, _valid_ms, valid_iso in to_score:
                        slot_rows.extend(not_verifiable_rows(
                            slot_iso, lead_min, valid_iso, reason))
                    slot_finalized = True
                else:
                    domain = native["_domain"]
                    pers, pvalid = nf._rain_array(frames[-1])
                    variants = [(primary_variant, native)]
                    if native_ab is not None:
                        variants.append((ab_variant, native_ab))
                    if native_stau is not None:
                        variants.append(("stau", native_stau))
                    # Ledger compatto: SOLO la variante primaria, stessi array
                    # gia' in memoria (zero rete aggiuntiva).
                    ledger_preds, ledger_obss, ledger_doms, ledger_valid = (
                        {}, {}, {}, {})
                    for lead_min, _valid_ms, valid_iso in to_score:
                        obs_rd = observed[(lead_min, _valid_ms)]
                        obs, ovalid = nf._rain_array(obs_rd)
                        dom = domain & ovalid & pvalid
                        for variant, nat in variants:
                            pred = nat.get(lead_min)
                            if pred is None:
                                slot_rows.extend(not_verifiable_rows(
                                    slot_iso, lead_min, valid_iso,
                                    "lead_not_computed"))
                                continue
                            if variant == primary_variant:
                                ledger_preds[lead_min] = pred
                                ledger_obss[lead_min] = obs
                                ledger_doms[lead_min] = dom
                                ledger_valid[lead_min] = _valid_ms
                            for thr in nf.VERIFY_THRESHOLDS_MMH:
                                row = scores_row(
                                    slot_iso, lead_min, valid_iso, thr,
                                    pred, pers, obs, dom, obs_rd,
                                    min_rain_pixels=min_rain_pixels,
                                    variant=variant)
                                slot_rows.append(row)
                    if ledger_dir and ledger_preds:
                        try:
                            t_ledger = time.time()
                            grid = np.asarray(ledger_preds[
                                next(iter(ledger_preds))]).shape
                            res = nledger.append_slot(
                                ledger_dir, slot_ms, ledger_preds,
                                ledger_obss, ledger_doms, ledger_valid,
                                generated_ms=now_ms,
                                grid=(int(grid[1]), int(grid[0])))
                            stats["ledger_records"] += 1
                            if res.get("merged"):
                                stats["ledger_records_merged"] += 1
                            stats["ledger_day_bytes"] = int(
                                res["compressed_bytes"])
                            stats["ledger_seconds"] += round(
                                time.time() - t_ledger, 3)
                        except Exception as exc:  # il ledger non blocca
                            stats["warnings"].append("ledger_failed:%s:%s" % (
                                exc.__class__.__name__, exc))
                    slot_finalized = True

        if slot_finalized and slot_rows:
            try:
                _persist(slot_rows)
            except Exception as exc:
                stats["warnings"].append("persist_failed:%s:%s" % (
                    exc.__class__.__name__, exc))
                continue
            for lead_min, _valid_ms, _valid_iso in due_sorted:
                done_pairs.add((slot_iso, lead_min))
            for row in slot_rows:
                status = row.get("status")
                if status == "verified":
                    stats["rows_verified"] += 1
                elif status == "not_informative":
                    stats["rows_not_informative"] += 1
                elif status == "not_verifiable":
                    stats["rows_not_verifiable"] += 1
            stats["rows_added"] += len(slot_rows)
            stats["slots_evaluated"] += 1

    if rows_fh is not None:
        try:
            rows_fh.close()
        except OSError:
            pass
    # NIENTE RISCRITTURE INUTILI: se non ci sono righe nuove e il file e' gia'
    # schema 2 con `orography_ab`, non si riscrive. ECCEZIONE: se manca la
    # chiave `orography_ab` (file scritto prima dell'A/B) si riscrive UNA
    # volta per aggiungerla.
    written = written_any
    if not written_any and (doc.get("schema") != SCHEMA
                            or "orography_ab" not in doc):
        out = merge_series(doc, [], now_ms, retention_days=retention_days,
                           min_rain_pixels=min_rain_pixels)
        _atomic_write(verification_path,
                      json.dumps(out, ensure_ascii=False, allow_nan=False,
                                 separators=(",", ":")))
        written = True
    stats["verification_written"] = written
    stats["sri_downloads"] = fetcher.downloads
    stats["sri_failures"] = fetcher.failures
    stats["seconds"] = round(time.time() - t0, 2)
    stats["verification_file"] = os.path.abspath(verification_path)
    stats["verification_bytes"] = (os.path.getsize(verification_path)
                                   if os.path.exists(verification_path)
                                   else 0)
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Verifica a posteriori del nowcast SRI vs persistenza")
    ap.add_argument("--archive-dir", default=None)
    ap.add_argument("--verification",
                    default="data/radar/nowcast_verification.json")
    ap.add_argument("--now", default=None,
                    help="istante UTC di riferimento (default: adesso)")
    ap.add_argument("--grace-min", type=int, default=GRACE_MIN)
    ap.add_argument("--max-lookback-hours", type=int,
                    default=MAX_LOOKBACK_HOURS)
    ap.add_argument("--max-slots", type=int, default=MAX_SLOTS_PER_RUN)
    ap.add_argument("--min-rain-pixels", type=int,
                    default=MIN_OBS_RAIN_PIXELS)
    ap.add_argument("--retention-days", type=int,
                    default=SERIES_RETENTION_DAYS)
    ap.add_argument("--from", dest="from_iso", default=None)
    ap.add_argument("--to", dest="to_iso", default=None)
    ap.add_argument("--force", action="store_true",
                    help="ricalcola anche le coppie gia' presenti")
    ap.add_argument("--ledger-dir", default=None,
                    help="directory del ledger compatto (schema "
                         "meteorisk.nowcast_ledger/1); assente = non scritto")
    ap.add_argument("--catchup-hours", type=int, default=CATCHUP_HOURS,
                    help="finestra di catch-up per gli slot mancanti "
                         "(0 = solo --max-lookback-hours; 168 = 7 giorni)")
    ap.add_argument("--time-budget-s", type=float, default=TIME_BUDGET_S,
                    help="tetto di tempo interno al ciclo (0 = nessun tetto)")
    ap.add_argument("--rows-out", default=None,
                    help="scrive le righe nuove in JSONL (per il re-merge "
                         "prima del push)")
    ap.add_argument("--merge-rows", default=None,
                    help="modalita' solo fusione: fonde il JSONL indicato in "
                         "--verification e termina")
    ap.add_argument("--workers", type=int, default=PREFETCH_WORKERS,
                    help="download SRI paralleli nel run")
    ap.add_argument("--report", default=None,
                    help="scrive il riepilogo delle misure in JSON")
    ap.add_argument("--stau-ab", action="store_true",
                    help="variante SPERIMENTALE orographic_stau accanto a "
                         "no_orog/orog (solo misura; non tocca la produzione)")
    args = ap.parse_args(argv)

    from radar_engine.config import load_config
    config = load_config()
    config.setdefault("source", {})
    config["source"].setdefault("fetch_workers", 4)
    if args.merge_rows:
        try:
            res = merge_rows_file(
                args.verification, args.merge_rows, _now_ms(args.now),
                retention_days=args.retention_days,
                min_rain_pixels=args.min_rain_pixels)
        except Exception as exc:
            print("[ERRORE] merge righe verifica fallito (%s:%s)" % (
                exc.__class__.__name__, exc))
            return 1
        print("[INFO] merge righe verifica: %d righe (%d corrotte), %s" % (
            res["rows"], res["corrupt"],
            "file aggiornato" if res["written"] else "nessuna riga"))
        return 0
    if not args.archive_dir:
        ap.error("--archive-dir e' obbligatorio (salvo con --merge-rows)")
    try:
        stats = verify_pending(
            args.archive_dir, args.verification, config, now=args.now,
            grace_min=args.grace_min,
            max_lookback_hours=args.max_lookback_hours,
            max_slots=args.max_slots,
            min_rain_pixels=args.min_rain_pixels,
            retention_days=args.retention_days,
            from_iso=args.from_iso, to_iso=args.to_iso, force=args.force,
            ledger_dir=args.ledger_dir,
            catchup_hours=args.catchup_hours,
            time_budget_s=args.time_budget_s,
            rows_out=args.rows_out,
            prefetch_workers=args.workers,
            stau_variant=args.stau_ab)
    except Exception as exc:              # il run radar non deve fallire
        print("[WARN] verifica nowcast non eseguita (%s:%s)" % (
            exc.__class__.__name__, exc))
        return 0
    print("[INFO] verifica nowcast: %d slot dovuti, %d valutati, %d righe "
          "(%d verificate, %d non informative, %d non verificabili), "
          "%d lead player saltati, %d download SRI, %.1f s, file %s" % (
              stats["slots_due"], stats["slots_evaluated"],
              stats["rows_added"], stats["rows_verified"],
              stats["rows_not_informative"], stats["rows_not_verifiable"],
              stats["player_leads_skipped"], stats["sri_downloads"],
              stats["seconds"],
              "aggiornato" if stats["verification_written"] else "invariato"))
    print("[INFO] verifica nowcast: %d in attesa, %d rinviati (cap %d / "
          "budget %d), %d scritture incrementali, stop=%s, budget=%.0f s" % (
              stats["slots_pending"], stats["slots_capped"],
              stats["slots_deferred_cap"], stats["slots_deferred_budget"],
              stats["incremental_writes"], str(stats["stopped_by"]),
              stats["time_budget_s"]))
    if stats.get("ledger_dir"):
        print("[INFO] ledger: %d record (+%d fusi), %d B il giorno, %.2f s"
              % (stats["ledger_records"], stats["ledger_records_merged"],
                 stats["ledger_day_bytes"], stats["ledger_seconds"]))
    for warning in stats["warnings"][:10]:
        print("[WARN] %s" % warning)
    if args.report:
        _atomic_write(args.report,
                      json.dumps(stats, ensure_ascii=False, indent=1))
        print("[INFO] misure verifica scritte in %s" % args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
