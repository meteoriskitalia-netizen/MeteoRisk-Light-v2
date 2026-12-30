# RELIABILITY_THRESHOLDS — Soglie e criteri dell'indicatore di affidabilità dei dati

**Versione:** 1.0.0 (allineata a `scripts/quality/reliability.py` `ENGINE_VERSION = "1.0.0"`)
**Data di riferimento:** 2026-12-30 (snapshot `main` `018f6b975b43e5bfa773b6c86196d0d6b94b8441`, valutato a `2026-12-29T23:10:00Z`)
**Ambito:** disciplinare tecnico-scientifico degli interventi prioritari, §5 «Indicatore di affidabilità dei dati».

> **Natura delle soglie.** Tutte le soglie di questo documento sono **scelte ingegneristiche dichiarate**, non validate scientificamente e non derivate da una distribuzione statistica. Non assegnano probabilità, non misurano l'accuratezza di un modello né il pericolo di un fenomeno: classificano la **qualità tecnica del dato pubblicato** in cinque livelli. Sono costanti nel codice (`scripts/quality/reliability.py`), riproducibili e coperte da test unitari; ogni modifica richiede l'aggiornamento di questo file, del test e della versione del motore.

Riferimenti: `docs/DATA_RELIABILITY_ENGINE.md` (architettura, livelli, presentazione), `docs/DATA_QUALITY_ENGINE.md` (motore QC da cui derivano le metriche), `docs/DATA_SOURCE_STATUS.json` (input), `docs/DATA_RELIABILITY_STATUS.json` (output completo).

---

## 1. Regola di composizione del livello

Il livello finale di una sorgente è il **livello più grave** (regola worst-case, nessuna media pesata e nessun punteggio 0-100) fra:

1. il **gate di stato** QC (tabella §2);
2. le **nove componenti misurate** (tabella §3): ognuna produce un livello oppure è dichiarata `applicable=false` se il parametro non è disponibile;
3. i **tetti dichiarati** per sorgente (tabella §4: elaborazione sperimentale, artefatti statici, fallback attivo);
4. il **tetto per freschezza non misurabile** (LIMITATA) quando il file non espone alcun timestamp/limite utilizzabile.

Una componente `applicable=false` **non concorre** al livello e non viene stimata: il JSON lo dichiara con `applicable: false`, `level: null` e `status` (`non_misurata`, `non_dichiarata`, `non_applicabile`, `non_valutabile`). Ordine dei livelli: `OTTIMA` (0) → `BUONA` (1) → `LIMITATA` (2) → `INSUFFICIENTE` (3) → `NON DISPONIBILE` (4).

---

## 2. Gate di stato (dallo status QC)

| Stato QC della sorgente | Livello affidabilità | Motivo |
| :--- | :--- | :--- |
| `OK`, `DEGRADED`, `REFERENCE` | nessun gate (si applicano componenti e tetti) | sorgente presente e integra; `WARN`/`REFERENCE` pesano attraverso le componenti e i tetti |
| `STALE` | **INSUFFICIENTE** | dato oltre il limite di freschezza (`max_age_min`) |
| `INVALID` | **INSUFFICIENTE** | almeno un FAIL strutturale (schema, JSON, range impossibili, coordinate, ...) |
| `MISSING` | **NON DISPONIBILE** | file primario assente |
| `NOT_COLLECTED` | **NON DISPONIBILE** | sorgente non presente in questo snapshot (es. satellite senza manifest) |

Un confronto sintetico: `DEGRADED` (WARN) non equivale a `INSUFFICIENTE`; la gravità del WARN dipende dalla quota misurata (§3.5, §3.8) o dal tipo di anomalia (es. unità non dichiarate → LIMITATA).

---

## 3. Soglie per componente

Tutte le metriche sono lette dal documento `docs/DATA_SOURCE_STATUS.json` (schema `meteorisk.data_quality_status/1`); il motore di affidabilità **non legge i dati** e non usa l'ora del sistema.

### 3.1 Freschezza (`freshness`)

Per ogni sorgente `realtime=true` si calcola il **rapporto di freschezza** `r = età / limite` e si prende il **rapporto peggiore** fra:

- `age_min / max_age_min` della sorgente (età dichiarata dallo status QC);
- ogni controllo con flag `freshness: true` e metrica `age_min`/`max_age_min` (es. `freshness.primary`, `freshness.radar_timestamp`, `freshness.slot`, `freshness.validation`);
- ogni controllo con `lag_hours`/`max_lag_hours` (es. `temporal.ao_cdas_observation_lag`, `nao_cdas`);
- ogni controllo con `age_min_p90`/`max_age_min` (età delle osservazioni delle centraline: si usa il **p90**, non il massimo, per non far dominare una singola stazione; il massimo resta nelle metriche).

| Rapporto `r` | Livello | Costante nel codice |
| :--- | :--- | :--- |
| `r <= 0.50` | **OTTIMA** | `FRESHNESS_OT = 0.50` |
| `0.50 < r <= 0.80` | **BUONA** | `FRESHNESS_OK = 0.80` |
| `0.80 < r <= 1.00` | **LIMITATA** | — |
| `r > 1.00` oppure stato `STALE` | **INSUFFICIENTE** | — |
| sorgente `realtime=false` | `non_applicabile` (non concorre) | — |
| nessun rapporto disponibile | `non_misurabile` → tetto **LIMITATA** (§4.2) | — |

Il limite `max_age_min` è una soglia per sorgente del **catalogo QC** (`scripts/quality/catalog.py`), non una costante del motore di affidabilità. Limite del dataset previsionale, aggiornato il **2026-12-30**:

| Sorgente | Cadenza pipeline | Vecchio `max_age_min` | Nuovo `max_age_min` | Perché |
| :--- | :--- | :--- | :--- | :--- |
| `forecast_openmeteo` | run ogni 20', **pubblicazione solo su nuovo run ECMWF/cambio best_match** | 45 min | **190 min** | 600 pubblicazioni (2026-12-14 → 2026-12-30, 599 intervalli fra `generated_at`): p50 39,98 · p90 60,60 · p95 79,93 · p99 100,05 · max 180,06 min; 198/599 intervalli (33,1%) oltre 45 min. 190 = max misurato + ~10 min di margine: p50/p95 → OTTIMA (`r` 0,21/0,42), p99 → BUONA (0,53), max misurato → LIMITATA (0,95), INSUFFICIENTE solo oltre ~3h10m |
| `derived_forecast_products` | stesso ciclo del dataset base (stessi `generated_at`) | 45 min | **190 min** | eredita lo stesso limite (`FORECAST_FRESHNESS_MAX_AGE_MIN` in `catalog.py`) |

Esempi misurati (snapshot 2026-12-29T23:10:00Z, con il vecchio limite di 45 min): `forecast_openmeteo` 4,87/45 = 0,108 → OTTIMA; lo stesso dato a 106,55 min con il nuovo limite 190 è 0,561 → BUONA (con 45 era STALE, 2,37). `radar_nowcast` 15,00/25 = 0,600 (slot sorgente) → BUONA; `radar_availability_opera` 27,72/75 = 0,370 → OTTIMA; `climate_teleconnections` lag AO/NAO 71,17/96 = 0,741 → BUONA; `marine_forecast` 201,95/420 = 0,481 → OTTIMA.

### 3.2 Completezza (`completeness`)

Metriche ammesse (solo se presenti nei controlli QC):

- `completeness.hourly`: `null_pct`, `all_null_series`, `series`;
- `coherence.marine_series` / `coherence.ext_nulls_have_reason`: `null_cells` / `cells` → `null_pct = 100 * null_cells / cells`;
- `coherence.slots_25` PASS (satellite): 7 sorgenti × 25 slot completi → OTTIMA;
- `coherence.layers_count` + `coherence.status_ready` PASS (mare): layer WMS dichiarati pronti → OTTIMA;
- `info.partial_series` (teleconnessioni): quota `serie parziali / serie totali` (`coherence.series_aggregate.series`).

| Condizione (celle orarie) | Livello | Costanti |
| :--- | :--- | :--- |
| `null_pct <= 1.0` **e** `all_null_series == 0` | **OTTIMA** | `COMPLETENESS_OT_NULL_PCT = 1.0` |
| `null_pct <= 5.0` **e** `all_null_series == 0` | **BUONA** | `COMPLETENESS_OK_NULL_PCT = 5.0` |
| `null_pct <= 35.0` **e** `all_null_series / series <= 0.40` | **LIMITATA** | `COMPLETENESS_MAX_NULL_PCT = 35.0`, `COMPLETENESS_MAX_ALL_NULL_RATIO = 0.40` |
| altrimenti (o FAIL su un controllo di completezza) | **INSUFFICIENTE** | — |

| Condizione (serie parziali dichiarate) | Livello | Costanti |
| :--- | :--- | :--- |
| quota `== 0` | **OTTIMA** | — |
| `0 < quota <= 0.10` | **BUONA** | `COMPLETENESS_OK_PARTIAL_RATIO = 0.10` |
| `0.10 < quota <= 0.30` | **LIMITATA** | `COMPLETENESS_MAX_PARTIAL_RATIO = 0.30` |
| `quota > 0.30` | **INSUFFICIENTE** | — |

Un controllo `completeness` `WARN`/`FAIL` non altrimenti quantificato vale LIMITATA/INSUFFICIENTE. Se non esiste alcuna metrica di completezza, la componente è `applicable=false` (`non_misurata`).

Esempi misurati: `forecast_openmeteo` `null_pct=32,83`, `34/104` serie tutte nulle (32,69%) → **LIMITATA**; `marine_forecast` 0 nulli su 118.272 → OTTIMA; `derived_forecast_products` 0 nulli su 102.720 → OTTIMA; `satellite_engine` 7×25 slot → OTTIMA; `climate_teleconnections` 2/24 serie parziali (8,33%) → BUONA; `stations_meteohub` nessuna metrica di celle nulle → `non_misurata`.

### 3.3 Copertura (`coverage`)

La copertura misura **quello che il QC sa misurare**: elementi dichiarati validi nel bbox, quota di siti radar utilizzabili, stazioni fresche, sorgenti satellite presenti. **Non** è una copertura continua del territorio (nessuna griglia di copertura pixel nel QC): il limite è dichiarato nella documentazione e nel campo `reason`.

| Metrica | Livello | Costanti |
| :--- | :--- | :--- |
| Controllo `spatial.*` con `n` (o `features`) e quota anomalie `(invalid + missing_or_non_numeric + outside_bbox + duplicate_positions) / n` | `0` → OTTIMA; `<= 0.1%` → BUONA; `> 0.1%` → LIMITATA; FAIL → INSUFFICIENTE | `COVERAGE_MINOR_SHARE = 0.001` |
| Controllo `coverage.*` (`actual >= minimum`) PASS | OTTIMA (il minimo dichiarato è una soglia di presenza, non un obiettivo di copertura) | — |
| `info.availability_counts` (siti radar OPERA) | `ok/n >= 90%` → OTTIMA; `(ok+partial)/n >= 80%` e `ok/n >= 50%` → BUONA; `(ok+partial)/n >= 50%` → LIMITATA; altrimenti INSUFFICIENTE | `COVERAGE_RADAR_OK_RATIO = 0.90`, `..._USABLE_BUONA = 0.80`, `..._OK_BUONA = 0.50`, `..._USABLE_MIN = 0.50` |
| `coherence.counts` (METAR, stazioni fresche/totali) | `>= 90%` → OTTIMA; `>= 75%` → BUONA; `>= 50%` → LIMITATA; `< 50%` → INSUFFICIENTE | `COVERAGE_FRESH_OTTIMA = 0.90`, `..._BUONA = 0.75`, `..._MIN = 0.50` |
| `coherence.sources_count` (satellite) | `>= 7` sorgenti presenti → OTTIMA; `1..6` → LIMITATA; 0 → INSUFFICIENTE | `EXPECTED_SATELLITE_SOURCES = 7` |

Esempi misurati: `radar_availability_opera` ok=0, partial=24, unavailable=6 su 30 → 80,0% utilizzabili ma 0% ok → **LIMITATA**; `snow_metar` 58/99 stazioni fresche (58,6%) → **LIMITATA**; `stations_meteohub` 1 posizione duplicata su 4.875 (0,021%) → BUONA; `forecast_openmeteo` 306 punti validi nel bbox, 0 anomalie → OTTIMA; `satellite_engine` 7/7 sorgenti → OTTIMA.

### 3.4 Risoluzione (`resolution`)

La risoluzione **non è quantificata in un livello**: non esiste una soglia scientifica che renda confrontabili prodotti diversi (griglia radar 1 km, punti forecast, griglia sinottica 0,25°, ecc.). La componente è sempre `applicable=false`:

- se un controllo QC dichiara la griglia (`coherence.grid_and_units` → `griglia 1200x1400`; `coherence.grid` → `griglia 1440x281 a 0.25 gradi`), il valore è esposto in `metrics.declared` con `status: "dichiarata_non_valutata"`;
- altrimenti `status: "non_dichiarata"` con motivo esplicito.

Nessun tetto o livello deriva dalla risoluzione.

### 3.5 Qualità della sorgente — plausibilità fisica (`source_quality`)

Dai controlli di categoria `physical`:

| Condizione | Livello | Costante |
| :--- | :--- | :--- |
| nessun controllo `physical` | `non_misurata` | — |
| FAIL fisico | **INSUFFICIENTE** | — |
| WARN fisico con quota estrema per-controllo `extreme_flagged / n_numeric <= 0.1%` (oppure frame senza segnale `<= 0.1%`) | **BUONA** | `ANOMALY_MINOR_SHARE = 0.001` |
| WARN fisico con quota massima `> 0.1%` o anomalia senza quota | **LIMITATA** | — |
| tutti i controlli `physical` PASS | **OTTIMA** | — |

Si usa la **quota massima fra i controlli WARN**, non la media sull'intera sorgente: un campo con lo 0,6% di valori anomali non viene diluito da molti campi puliti.

Esempi misurati: `forecast_openmeteo` WARN su RH 700/850 hPa e visibilità, quota massima 0,300% (visibilità) → **LIMITATA**; `stations_meteohub` 2 dew point estremi su 2.293 (0,087%) → BUONA; `satellite_engine` AFA 25/25 frame senza segnale (100%) → **LIMITATA**.

### 3.6 Integrità (`integrity`)

| Condizione | Livello |
| :--- | :--- |
| `MISSING` / `NOT_COLLECTED` | gestiti dai gate (§2); integrità `non_valutabile` o INSUFFICIENTE per file mancante |
| almeno un FAIL strutturale (o stato `INVALID`) | **INSUFFICIENTE** |
| nessun FAIL strutturale (i FAIL di sola freschezza restano nella componente freschezza) | **OTTIMA** |

### 3.7 Continuità (`continuity`)

| Metrica | Livello |
| :--- | :--- |
| controlli temporali con `gaps` (serie orarie/forecast/mare) | somma `gaps == 0` → **OTTIMA**; `> 0` → **LIMITATA**; FAIL → INSUFFICIENTE |
| `coherence.slots_25` + `coherence.slot_allineato` PASS (satellite) | **OTTIMA** (25 slot × 7 sorgenti allineati) |
| `coherence.jsonl` PASS con `span_days` (registro severe) | **OTTIMA** (righe valide, arco dichiarato, 0 righe rotte) |
| `coherence.available_dates` + `temporal.valid_date` PASS (criticità DPC) | **OTTIMA** (bollettino del giorno presente) |
| `temporal.span_168h` PASS (mare) | **OTTIMA** (168 ore orarie) |
| `coherence.hourly_length_72` + `coherence.daily_length_3` PASS (forecast) | **OTTIMA** (lunghezze serie attese) |
| nessuna metrica | `non_misurata` |

### 3.8 Coerenza temporale (`temporal_coherence`)

Considera i controlli delle categorie `temporal` e `coherence` **non** marcati `freshness`:

| Condizione | Livello |
| :--- | :--- |
| FAIL | **INSUFFICIENTE** |
| WARN con quota misurabile (`violations/n_pairs` oppure `older_than_max_age/n`) `<= 0.1%` | **BUONA** |
| WARN con quota `> 0.1%` oppure WARN senza quota | **LIMITATA** |
| nessun WARN/FAIL, almeno un controllo PASS | **OTTIMA** |

Esempi misurati: `forecast_openmeteo` WARN `coherence.gust_ge_windspeed` 18/44.064 = 0,041% → BUONA; `stations_meteohub` WARN `temporal.obs_age` 2/4.875 = 0,041% (2 osservazioni oltre 180 min) → BUONA; tutti i controlli PASS per radar, mare, teleconnessioni, satellite, ecc. → OTTIMA.

### 3.9 Qualità dell'elaborazione (`processing_quality`)

| Condizione | Livello |
| :--- | :--- |
| controllo `unit` FAIL | **INSUFFICIENTE** |
| controllo `unit` WARN (unità non dichiarate/incoerenti) | **LIMITATA** |
| `coherence.validation_gate` PASS / WARN / FAIL | OTTIMA / LIMITATA / INSUFFICIENTE |
| `info.qc_counters` presente | nota "filtri QC produttore attivi" (livello OTTIMA come candidato) |
| `info.temp_semantics_unconfirmed` con `semantics_confirmed=false` | **LIMITATA** |
| fallback attivo (`fallback.active=true`) | tetto della tabella §4.1 (default LIMITATA; `stations_meteohub` BUONA) |
| nessun fallback attivo | OTTIMA |
| nessuna metrica | `non_misurata` |

Esempi misurati: `forecast_openmeteo` `units.declared_in_artifact` WARN → LIMITATA; `radar_engine_dpc` fallback attivo (volume precedente conservato: nessun CAPPI in questo run) → LIMITATA; `radar_derived_products` `fetch_frames_fallback` + `semantics_confirmed=false` → LIMITATA; `stations_meteohub` fallback dichiarato (raffica stimata `gust_est_*` per 23 stazioni) → BUONA.

---

## 4. Tetti dichiarati

### 4.1 Tetto per fallback attivo (`fallback.active = true`)

| Sorgente | Tetto | Motivo dichiarato |
| :--- | :--- | :--- |
| `stations_meteohub` | **BUONA** | il marker è un campo derivato/stimato dichiarato e separato (`gust_est_*`: stima/lower bound, non raffica misurata); il dato misurato resta distinto |
| tutte le altre sorgenti | **LIMITATA** | fallback non presentato come dato originale (default prudente); per `radar_engine_dpc` e `radar_derived_products` il marker è un fallback operativo reale (volume/frame precedente) |

### 4.2 Tetto per freschezza non misurabile

Se la componente freschezza è `non_misurabile` (nessun timestamp/limite utilizzabile, es. `phenomena_events` no-op guard senza heartbeat), il livello non può superare **LIMITATA** con motivo esplicito.

### 4.3 Tetti per sorgente (profilo `caps`)

| Sorgente | Famiglia criteri | Tetto | Motivo (dalle limitazioni del catalogo QC) |
| :--- | :--- | :--- | :--- |
| `radar_nowcast` | nowcast | BUONA | verifica operativa non indipendente (confronto con SRI della stessa fonte); lead oltre 15/30/60 min non ufficiali |
| `radar_accumulation` | radar | BUONA | SRT1 è una stima radar con integrazione a terra; validazione interna non indipendente |
| `radar_derived_products` | radar derivati | LIMITATA | stime sperimentali (`rain_intense`, `snow_est`) con soglie ingegneristiche non validate sull'Italia; `snow_est` usa TEMP con semantica non confermata |
| `phenomena_events` | fenomeni | LIMITATA | tier SUSPECT/CORROBORATED senza verifica esterna; freschezza operativa non esposta |
| `synoptic_surface` | sinottica | LIMITATA | classificazione euristica fronti/blocchi non validata quantitativamente |
| `reference_artifacts` | riferimento | BUONA | artefatti statici/datati di riferimento, non feed operativo |
| `severe_predictions_register` | registro | BUONA | registro append-only materiale per future validazioni, non verità di terreno |
| tutte le altre | — | nessun tetto | — |

Sorgenti senza tetto (possono raggiungere OTTIMA se tutte le componenti misurate sono OTTIMA): `forecast_openmeteo`, `derived_forecast_products`, `stations_meteohub`, `snow_metar`, `radar_engine_dpc`, `radar_availability_opera`, `satellite_engine`, `marine_forecast`, `marine_map_meteohub`, `hydro_criticality_dpc`, `climate_teleconnections`, `risk_skill`.

---

## 5. Cosa NON è soglia (dichiarato)

- **Probabilità di un fenomeno** e **pericolo/rischio**: non sono misurati né stimati da questo motore; nessun campo del JSON li contiene. L'affidabilità del dato non è la confidenza di un evento.
- **Accuratezza / validazione scientifica** di indici, nowcast, SOI, MESH, fronti: non entra nel livello; le limitazioni dichiarate sono riportate in `limitations` e i tetti esprimono solo lo stato dichiarato (sperimentale/non validato/statico).
- **Risoluzione**: esposta se dichiarata dal QC, mai trasformata in livello o punteggio.
- **Copertura geografica continua**: non misurata dal QC (solo elementi/rete dichiarati); non viene inventata.
- **Punteggi 0-100**: nessun punteggio sintetico; le uniche cifre sono metriche misurate e rapporti diagnostici (`r`, percentuali).
- **Eta' per sorgenti `REFERENCE`**: non applicabile per costruzione (artefatti statici); il tetto BUONA dichiara che non sono feed operativi.

---

## 6. Verifica e manutenzione

- Test unitari dedicati: `scripts/tests/test_reliability_engine.py` (soglie di freschezza, completezza, copertura, qualità fisica, coerenza, continuità, fallback, tetti, gate, determinismo, integrazione audit, smoke sul documento reale). Esecuzione: `python -m pytest scripts/tests/test_quality_engine.py scripts/tests/test_reliability_engine.py -q --capture=sys`.
- Ogni modifica a una soglia o a un tetto richiede: (1) aggiornamento di `scripts/quality/reliability.py` (costanti `FRESHNESS_*`, `COMPLETENESS_*`, `COVERAGE_*`, `ANOMALY_MINOR_SHARE`, `PROFILES`), (2) aggiornamento di questo documento con data e motivo, (3) test che copra il nuovo valore, (4) nuova versione `ENGINE_VERSION` se cambia il comportamento in modo osservabile.
- I valori misurati cambiano a ogni snapshot: questo documento non riporta numeri come soglie, ma solo esempi datati; la fonte dei numeri correnti è `docs/DATA_RELIABILITY_STATUS.json`.

### Storico

| Versione | Data | Modifica |
| :--- | :--- | :--- |
| 1.0.0 | 2026-12-30 | prima versione: 5 livelli, 9 componenti, gate, tetti per sorgente, soglie sopra dichiarate |
| 1.0.0 (catalogo QC) | 2026-12-30 | `max_age_min` di `forecast_openmeteo` e `derived_forecast_products`: 45 → **190 min** (cadenza reale misurata su 599 intervalli, max 180,06 min); nessuna costante di `reliability.py` cambiata |
