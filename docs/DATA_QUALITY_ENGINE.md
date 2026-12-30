# DATA QUALITY ENGINE — Controllo qualità centralizzato dei dataset MeteoRisk

**Versione:** 1.0.0
**Data:** 2026-12-29
**Ambito:** Intervento 1 del *Disciplinare tecnico-scientifico degli interventi prioritari* — §4 «Controllo qualità dei dataset»
**Stato:** implementato, testato e verificato sullo snapshot `main` `cbf966bac0c42081fc32c76fd7ac628446e21915` (release 1.3.2.26, BUILD 289). Audit misurato: `docs/DATASET_AUDIT.md`; stato macchina: `docs/DATA_SOURCE_STATUS.json`.

Il motore è **di sola lettura**: legge gli artefatti pubblicati nel repository, applica controlli riusabili e scrive **solo** il file di stato. Non cancella, non interpola, non corregge e non sostituisce valori. Un valore estremo plausibile viene segnalato (`WARN`) e resta nei dati; un valore impossibile o una struttura incoerente viene marcato (`FAIL`) e reso visibile nello stato della sorgente.

---

## 1. Architettura

```
data/**  +  satellite-cache:satellite/manifest.json (opzionale)
                         |
                         v
   scripts/quality/catalog.py   (19 sorgenti, regole specifiche per sorgente)
                         |
     +-------------------+-------------------+-------------------+
     |                   |                   |                   |
 temporal.py         physical.py         spatial.py         coherence.py
 eta', futuro,       range plausibili,   bbox, coordinate,  schema, lunghezze,
 ordine, buchi,      estremi (WARN),     duplicati ID/pos,  nulli, null_reason,
 epoch ms            unita'              copertura          relazioni, completezza
     |                   |                   |                   |
     +-------------------+-------------------+-------------------+
                         v
              CheckResult (PASS/INFO/WARN/FAIL/N/A)
                         |
                         v
        aggregate_status() -> OK/DEGRADED/STALE/INVALID/MISSING/REFERENCE/NOT_COLLECTED
                         |
                         v
             docs/DATA_SOURCE_STATUS.json
                         |
                         v
     .github/workflows/data-quality.yml (ogni 3 ore + workflow_dispatch)
```

### 1.1 File del motore

| File | Ruolo |
| :--- | :--- |
| `scripts/quality/checks.py` | modello `CheckResult`, stati, priorità, aggregazione, serializzazione sicura (niente NaN/Inf). |
| `scripts/quality/temporal.py` | parsing UTC (ISO-8601, data, epoch s/ms con hint), freschezza, età, ritardo osservazioni, liste di timestamp (ordine/duplicati/buchi), coerenza ISO↔epoch. |
| `scripts/quality/physical.py` | range di plausibilità per variabile/unità, flag estremi **senza rimozione**, verifica unità con normalizzazione, relazioni fra campi appaiati. |
| `scripts/quality/spatial.py` | coordinate valide, bbox, duplicati di ID e posizione, copertura minima. |
| `scripts/quality/coherence.py` | schema, uguaglianza fra campi, lunghezze array, completezza (nulli/serie interamente nulle/non finiti), `null_reason`, integrità artefatti di riferimento. |
| `scripts/quality/catalog.py` | le 19 definizioni di sorgente: file, produttore, cadenza, età massima, timestamp primario, politica di fallback, evaluator, soglie fisiche specifiche. |
| `scripts/quality/audit.py` | CLI; genera `docs/DATA_SOURCE_STATUS.json`; `--strict` esce 2 se esiste una sorgente `INVALID`/`MISSING`. |
| `scripts/tests/test_quality_engine.py` | 19 test: casi sintetici per ogni controllo, aggregazione, satellite, CLI su repo vuoto, smoke test strutturale sul repo reale. |
| `.github/workflows/data-quality.yml` | esegue i test, recupera il manifest satellite dal branch `satellite-cache`, esegue l'audit e committa solo `docs/DATA_SOURCE_STATUS.json` se cambiato. |

### 1.2 Comandi

```bash
# audit sullo stato corrente (scrive docs/DATA_SOURCE_STATUS.json)
python -m scripts.quality.audit --root . --out docs/DATA_SOURCE_STATUS.json

# audit con satellite (manifest dal branch satellite-cache) e istante fissato
python -m scripts.quality.audit --root . --now 2026-12-29T22:40:00Z \
  --satellite-manifest /path/satellite_manifest.json --satellite-ref <sha> \
  --snapshot-commit <sha-main> --out docs/DATA_SOURCE_STATUS.json

# gate rigido (exit 2 se INVALID o MISSING)
python -m scripts.quality.audit --strict

# test del motore
python -m pytest scripts/tests/test_quality_engine.py -q --capture=sys
```

Exit code: `0` = audit eseguito e file scritto (anche in presenza di `WARN`/`STALE`/`INVALID`: lo stato è il contenuto del file, non l'esito del processo); `1` = errore d'uso/scrittura; `2` = solo con `--strict` e almeno una sorgente `INVALID`/`MISSING`.

---

## 2. Modello di stato

### 2.1 Esito di un controllo

| Stato | Significato | Effetto sullo stato sorgente |
| :--- | :--- | :--- |
| `PASS` | controllo superato | nessuno |
| `INFO` | informazione o limitazione dichiarata (es. poi aggirata con `no-op guard`, fallback dichiarato) | nessuno |
| `WARN` | anomalia da verificare, dato conservato (estremo, completezza, unità non dichiarate, relazione non stretta) | `DEGRADED` |
| `FAIL` | controllo fallito | `INVALID`; se `freshness=True` e non ci sono altri `FAIL`, `STALE` |
| `N/A` | controllo non applicabile o non eseguibile | nessuno |

### 2.2 Stato di una sorgente

| Stato | Criterio |
| :--- | :--- |
| `OK` | sorgente realtime, nessun `FAIL`, nessun `WARN` |
| `DEGRADED` | sorgente realtime, nessun `FAIL`, almeno un `WARN` |
| `STALE` | sorgente realtime, nessun `FAIL` strutturale, almeno un `FAIL` di freschezza (`freshness=True`: età oltre `max_age_min` o timestamp nel futuro oltre 120 s) |
| `INVALID` | almeno un `FAIL` strutturale (schema/JSON, range impossibili, coordinate fuori bbox, duplicati di ID, incoerenza, file secondario mancante) |
| `MISSING` | file primario assente |
| `REFERENCE` | artefatto di riferimento/statico valido (nessun controllo di età applicato; `FAIL` strutturale ⇒ `INVALID`) |
| `NOT_COLLECTED` | sorgente non presente nello snapshot (es. satellite senza manifest esterno) |

Priorità: `MISSING`/`NOT_COLLECTED` (file primario assente o non fornito) → `INVALID` → `STALE` → `DEGRADED` → `REFERENCE` → `OK`.
Un evaluator che solleva un'eccezione non blocca le altre sorgenti: produce un check `engine.evaluator` `FAIL` solo per la propria sorgente (`evaluate_source`).

La freschezza è misurata sul timestamp dichiarato dal file (`generated_at`, `checked_at`, `radar_timestamp`, `source_slot`, `valid_time`, `slot`, `last_processed_at`, `valid_date`): l'ora di **emissione** e l'ora di **validità** sono campi distinti e vengono controllate separatamente quando entrambe esistono.

### 2.3 Regola sul fallback

Ogni sorgente espone in `DATA_SOURCE_STATUS.json`:

```json
"fallback": {
  "policy": "comportamento del produttore in caso di errore",
  "marker_field": "campo che dichiara il fallback, oppure 'assente'",
  "active": true,
  "markers": ["..."]
}
```

- `fallback.active=true` quando il file contiene un fallback dichiarato attivo (es. `gust_est_*` nelle centraline, `rain_intense.fetch_source=fetch_frames_fallback`, volume radar conservato in `latest.warnings`) **oppure** quando la sorgente è `STALE` e il produttore lascia l'ultimo dato valido senza flag esplicito (`STALE: possibile last-known-good non aggiornato`).
- Un last-known-good non viene mai presentato come dato originale fresco: lo stato diventa `STALE` (o `DEGRADED`/`INVALID` secondo il caso) e il fallback è elencato in `markers`.
- Il motore **non** ripara i file e **non** decide di scartare valori: rende visibile il problema. L'integrazione con l'indicatore di affidabilità e con la UI è l'intervento successivo (Intervento 2 del disciplinare, §13); in questo giro il file di stato è pronto per essere consumato.

---

## 3. Controlli temporali (§4.1)

- **Fuso e UTC**: tutti i timestamp sono normalizzati a UTC; un ISO senza fuso viene interpretato come UTC (assunzione dichiarata). Il fuso locale `Europe/Rome` è usato solo dove il dato è dichiarato in ora locale (`timezone: Europe/Rome`, `valid_date` DPC, ore di `hourly_extended`).
- **Epoch**: un epoch numerico è millisecondi se `|valore| ≥ 10^10` (10^10 s = anno 2286), altrimenti secondi. Le serie teleconnessioni usano millisecondi anche per il 1950-1973 (valori < 10^11): lì il motore passa `unit_hint="ms"` in modo esplicito. Un epoch negativo è convertito con `1970-01-01 + timedelta(seconds=...)` (funziona anche su Windows, dove `fromtimestamp(<0)` solleva `OSError`).
- **Freschezza**: `check_freshness` fallisce se il timestamp manca/non è interpretabile (FAIL strutturale), se l'età supera `max_age_min` (FAIL `freshness=True` → `STALE`) o se il timestamp è nel futuro oltre 120 s (tolleranza di orologio; FAIL `freshness=True`).
- **Ritardo osservazioni**: `check_max_lag` (WARN oltre soglia) è usato per l'ultima osservazione AO/NAO CDAS (limite 96 h): un ritardo della fonte non rende `STALE` un file aggiornato correttamente.
- **Liste di timestamp**: valori non interpretabili, duplicati non ammessi e ordine non crescente sono `FAIL`; buchi oltre `passo × 1,5` (o `× 1,05` per serie orarie) sono `WARN`.
- **Coerenza validità/emissione**: per prodotti osservativi (`radar_timestamp`, `source_slot`, `valid_time` SRT1) la validità non può essere successiva a `generated_at` oltre 1 minuto; per previsioni (`valid_time` sinottica) è ammesso il futuro.

---

## 4. Controlli fisici e unità (§4.2, §4.4)

Le soglie sono **scelte ingegneristiche di plausibilità** specifiche per variabile e sorgente: servono a intercettare byte rotti, unità sbagliate o incoerenze, **non** sono soglie meteorologiche validate né allerta. Ogni intervallo è dichiarato nel catalogo accanto al campo.

- `[lo, hi]` = plausibilità: fuori intervallo ⇒ `FAIL`.
- `[extreme_lo, extreme_hi]` (opzionale) = estremo da verificare: dentro la plausibilità ma oltre ⇒ `WARN`, **valore conservato**.
- `NaN`/`Inf`/non numerici ⇒ `FAIL`; `None` saltato e misurato dalla completezza; campo tutto nullo ⇒ `N/A` (la completezza lo segnala a parte).
- Unità: confronto normalizzato (`C`/`degC`, `km/h`/`kmh`, `kg/m²`/`kg/m2`, `%`…). Unità mancante o diversa ⇒ `FAIL`; se il file non dichiara affatto le unità ⇒ `WARN` dedicato.

### 4.1 Previsioni Open-Meteo (`forecast_openmeteo`)

Campi orari controllati su entrambi i modelli (`best_match`, `ecmwf_ifs`) e su tutti i 306 punti:

| Campo | Unità attesa | Plausibile | Estremo (WARN) |
| :--- | :--- | :--- | :--- |
| `temperature_2m` | degC | -60 … 60 | <-30, >45 |
| `relativehumidity_2m` | % | 0 … 100 | — |
| `dew_point_2m` | degC | -90 … 60 | <-40, >30 |
| `pressure_msl` | hPa | 870 … 1085 | <970, >1055 |
| `cape` | J/kg | 0 … 10000 | >5000 |
| `precipitation_probability` | % | 0 … 100 | — |
| `windspeed_10m` | km/h | 0 … 250 | >120 |
| `winddirection_10m` | deg | 0 … 360 | — |
| `windspeed_100m` | km/h | 0 … 300 | >160 |
| `winddirection_100m` | deg | 0 … 360 | — |
| `windgusts_10m` | km/h | 0 … 300 | >160 |
| `precipitation`, `showers` | mm | 0 … 500 | >60 |
| `freezing_level_height` | m | 0 … 7000 | — |
| `lifted_index` | degC | -25 … 80 | — |
| `convective_inhibition` | J/kg | 0 … 5000 | >1000 |
| `visibility` | m | 0 … 100000 | <100 |
| `cloud_cover` | % | 0 … 100 | — |
| `total_column_integrated_water_vapour` | kg/m2 | 0 … 120 | >70 |
| `snowfall_water_equivalent` | mm | 0 … 500 | >50 |
| `weathercode` | wmo | 0 … 99 | — |
| `temperature_*hPa`, `dew_point_*hPa` | degC | -90 … 60 / -100 … 50 | -50…45 / -60…35 |
| `relative_humidity_*hPa` | % | 0 … 105 | >100 (sovrasaturazione di modello) |
| `wind_speed_*hPa` | km/h | 0 … 400 | >300 |
| `wind_direction_*hPa` | deg | 0 … 360 | — |
| `geopotential_height_*hPa` | m | -500 … 25000 | — |

Relazioni controllate (WARN, non bloccanti):
`dew_point_2m ≤ temperature_2m + 0,5`; `windgusts_10m ≥ windspeed_10m − 0,01`.

Nota sulle unità: `meteorisk-points.json` **non dichiara** le unità; la convenzione Open-Meteo (degC, mm, km/h, hPa, %) è verificata dal catalogo e segnalata come `WARN units.declared_in_artifact`.

### 4.2 Centraline MeteoHub (`stations_meteohub`)

| Campo | Unità | Plausibile | Estremo (WARN) |
| :--- | :--- | :--- | :--- |
| `temperature_2m` | degC | -130 … 60 | <-30, >45 |
| `relative_humidity_2m` | % | 0 … 100 | — |
| `dew_point_2m` | degC | -90 … 60 | <-40, >30 |
| `wind_speed_10m` | m/s | 0 … 75 | >40 |
| `wind_gust_10m` | m/s | 0 … 75 | >50 |
| `precipitation` | mm | 0 … 200 | >100 |
| `station_pressure_hPa` | hPa | 600 … 1085 | — |
| `river_level_m` | m | -50 … 100 | — |

Unità dichiarate attese: `temperature_2m/degC`, `relative_humidity_2m/%`, `wind_speed_10m/m/s`, `wind_direction_10m/deg`, `precipitation/mm`, `station_pressure_hPa/hPa`, `wind_gust_10m/m/s`, `dew_point_2m/degC`.
Controlli aggiuntivi: 4.920 stazioni minime 500; ID e coordinate unici; `obs_time` valido, non futuro, non oltre `max_age_minutes` (180); `index.json` con stessi ID e `generated_at` di `latest.json`; `daily_summary.count == len(stations)` e `≤` stazioni totali; `daily_summary` non pretendere tutte le 4.920 stazioni (solo quelle con dati giornalieri, misurate 3.371).
QC già presenti nel produttore esposti come `INFO` (non rifatti dal motore): punti scartati per temperatura 16, umidità 53, dew point 5; 128 valori fuori range; 10.401 valori troppo vecchi; 22 stazioni senza dati.

### 4.3 Mare (`marine_forecast`, `marine_map_meteohub`)

| Campo | Unità | Plausibile | Estremo (WARN) |
| :--- | :--- | :--- | :--- |
| `hs`, `wwh`, `swh` | m | 0 … 20 | >8 |
| `hdir`, `wwdir`, `swdir` | deg | 0 … 360 | — |
| `hp`, `wwp`, `swp` | s | 0 … 30 | — |
| `sst` | degC | -2 … 40 | <-1, >32 |
| `sl` | m | -10 … 10 | — |

`marine.json`: 64 punti, 12 zone, 168 ore, nessun nullo, `offset_km` 0…15 (gate produttore), `time_end − time_start = 167 h`, `marine_summary.counts.total == len(events) == somma n_events zone`, `marine_points` 64 punti e stesse unità. `marine_map.json`: 5 layer WMS (`ww3_hs`, `ww3_t01`, `shyfem_{bolam,ecmwf,icon}_wl`), unità `m`/`s`, `status` dei gruppi `ww3`/`shyfem` e forcing `ready`, liste `times` orarie ordinate; `marine_layers.total_steps == somma step` (162) e gruppi `ww3`/`shyfem` `ready`.

### 4.4 Altri prodotti

- **Nowcast**: `available=true`, unità `mm/h`, lead ufficiali 15/30/60 presenti, `source_slot` non successivo a `generated_at`; `nowcast_reliability_live.cases == sample.cases` (1.105); `nowcast_verification.status=ok` e `cases_total>0` (49 nella finestra corrente).
- **Accumulo SRT1**: `status=ok`, unità `mm`, griglia 1200×1400, `transform` a 6 valori, 1 slot pubblicato, `requested_slot == actual_slot`, `fallback_steps` esposto; validazione con `n>0` (198 coppie).
- **Prodotti radar derivati**: `rain_intense` unità mm/h e soglia 30 mm/h, `count == len(events)`, `fetch_source` esposto; `snow_est` unità mm/h e soglia 0,1 mm/h, `snow + mixed ≤ precip ≤ total` (67+0 ≤ 206 ≤ 1.504.776), immagine `snow_est.webp` disponibile, `semantics_confirmed=false` per TEMP DPC riportato come `INFO`.
- **Satellite**: 7 sorgenti × 25 slot (20:15→22:15Z, passo 5 min), tutte terminanti su `manifest.slot`; AFA: se 25/25 frame sono identici con 0 pixel attivi, nessun segnale e `served_iso` nullo ⇒ `WARN afa.no_signal_identical_frames` (non è possibile distinguere assenza di fulmini da risposta WMS vuota dal solo manifest).
- **Criticità DPC**: schema `meteorisk.hydro.criticality/2`, `stale=false`, `valid_date` uguale a oggi in `Europe/Rome`, `valid_date` in `available_dates`, ≥1 zona (187).
- **Teleconnessioni**: 24 serie, 50.740 punti totali, timestamp crescenti, valori finiti, nessun sentinel −99,9 nelle serie; serie parziali `tnh_monthly` e `pt_monthly` dichiarate dalla fonte; AO/NAO CDAS 28.119/28.118 punti, `last_observation_date` coerente con l'ultima serie, ritardo ultima osservazione ≤96 h (misurato 70,67 h).
- **Sinottica**: `schema_version=1`, griglia 1440×281 a 0,25°, `valid_time ≥ run_reference_time`, feature con coordinate valide (coppie `[lat, lon]` nel formato del file), `availability` esposto.
- **Fenomeni**: `events`/`badges` liste, stesso `generated_at`, `badges.radar_timestamp` interpretabile; nessun controllo di età (no-op guard, §5).
- **Risk skill**: schema `risk-skill/1`, 7 pericoli (`cold, hail, heat, rain, snow, thunderstorm, wind`), `min_cases=60`, `coverage` presente.
- **Registro predizioni severe**: JSONL con 31.344 righe valide, 0 righe rotte, 0 `ts` mancanti, ordine crescente; l'età dell'ultimo record (36,4 h) è `INFO`, non `STALE`.
- **Artefatti di riferimento**: `nowcast_reliability.json` (`measured_on 2026-11-25`, 24 casi, 12 giorni, limiti presenti), `collimation.json` (3 frame, 85.569 coppie, limiti), `validation/extended_summary.json`, `syn_webp/index.json` (6 frame, `experimental=true`, validazione `NONE`) e `MEASUREMENTS.json`: nessuna età applicata, stato `REFERENCE`.

---

## 5. Controlli spaziali, coerenza, completezza (§4.3, §4.4)

- **Bbox**: punti forecast e centraline `[35,6,48.5,19.5]` (lat_min, lon_min, lat_max, lon_max); punti marini `[35,6,47,20]`; eventi `rain_intense` nello stesso bbox Italia. Coordinate fuori bbox, non numeriche o fuori range globale ⇒ `FAIL`; ID duplicati ⇒ `FAIL`; posizioni duplicate a 4 decimali ⇒ `WARN` (può essere condivisione del sito fra reti).
- **Copertura**: punti forecast 306, stazioni ≥500 e `counts.stations == len(stations)`, 107 province in `hourly_extended`/`simple_hourly`/`weekly`/`meteorisk-provinces`, 64 punti marini, 12 zone, ≥1 zona DPC, 7 sorgenti satellite, 5 layer WMS.
- **Schemi e lunghezze**: schema/versione; 72 valori orari × 3 giorni e 3 valori giornalieri per ogni punto/modello; estensione 96 ore da `start_hour=72` con passo 1 h; 168 ore per `simple_hourly` e per le serie marine; cinque campi `[t,p,pp,w,c]` per riga estesa; `count`/`province_count` coerenti; `generated_at` uguali fra file dello stesso ciclo (`metadata`, `hourly_extended`, `simple_hourly`, `weekly`; `marine`/`summary`/`points`; `latest`/`convective_structures`/`tracks`/`storm_tracks`; `events`/`badges`).
- **Completezza**: `check_completeness` distingue celle nulle, celle non finite e **serie interamente nulle**. Per il forecast aggrega per `(modello, campo)`: 104 serie (2 modelli × 52 campi), 2.291.328 celle, 753.285 nulle (32,88%); 34 serie interamente nulle (749.088 celle) ⇒ `WARN`. Un `FAIL` è riservato a valori non finiti. Per `hourly_extended`, `null` è ammesso solo se esiste `null_reason` nel record del punto.
- **Coerenza di unità**: `units` devono corrispondere a quelle attese (normalizzate); per `weekly.json` l'unità è dentro `fields.*.unit`; per `marine_layers`/`marine_map` le unità dei layer sono confrontate con `m`/`s`.
- **Relazioni**: `dew_point ≤ temperature + 0,5`; `gust ≥ wind − 0,01`; `data_latency_minutes` coerente con `radar_timestamp`/`generated_at` entro 0,25 min; conteggi radar (`frames_count>0`, `tracks`/`storm_tracks` = `tracks_count`/`storm_tracks_count`); `rotation_measurable=false` con `rotation_null_reason`; `snow+mixed ≤ precip ≤ total`; `counts` radar-availability sommano a `n_sites`.
- **Nulli con motivo**: per ogni campo radar-availability con `value=null` deve esistere `null_reason`; per `hourly_extended` i punti con celle nulle devono avere `null_reason`; per `rain_intense`/`snow_est`/`nowcast` il campo `available=false` deve avere `null_reason`.

---

## 6. Catalogo delle sorgenti (19)

Colonna «età max» = `max_age_min` del catalogo; «cadenza» = cadenza attesa dal workflow/dispatcher (non è un SLA contrattuale, è la soglia operativa scelta per distinguere un ritardo da un fermo; il margine è almeno una run mancata, salvo il limite di 7 h per il mare che copre il ritardo di pubblicazione del run). Per `forecast_openmeteo`/`derived_forecast_products` la cadenza del dispatcher (20') non è la cadenza di **pubblicazione**: la pipeline pubblica solo su nuovo run ECMWF o cambio best_match. Misurato il 2026-12-30 su 600 pubblicazioni (599 intervalli fra `generated_at`, 2026-12-14 → 2026-12-30): p50 39,98 · p90 60,60 · p95 79,93 · p99 100,05 · max 180,06 min; 45 min veniva superato in 198 intervalli su 599 (33,1%), quindi il limite è 190 min (= max misurato + ~10 min, vedi `docs/RELIABILITY_THRESHOLDS.md` §3.1).

| # | id | Categoria | File primari | Cadenza / età max | Timestamp primario | Fallback marker |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `forecast_openmeteo` | previsione NWP | `latest/metadata.json`, `meteorisk-points.json`, `validation.json`, `state/last_model_run.json` | 20 / 190 min | `generated_at` (+ `checked_at`, `last_processed_at`) | assente (solo `generated_at`) |
| 2 | `derived_forecast_products` | previsione derivata | `hourly_extended`, `simple_hourly`, `weekly`, `meteorisk-provinces` | 20 / 190 min | `generated_at` | assente |
| 3 | `stations_meteohub` | osservazione stazioni | `stations/latest.json`, `index.json`, `daily_summary.json` | 10 / 30 min | `generated_at` (+ `obs_time` per stazione) | `gust_est_*` separato e dichiarato |
| 4 | `snow_metar` | osservazione METAR | `latest/snow_metar.json` | 10 / 45 min | `generated_at` | assente |
| 5 | `radar_engine_dpc` | radar | `radar/latest.json`, `convective_structures.json`, `tracks.json`, `storm_tracks.json`, `storms.geojson`, `storm_objects.geojson` | 10 / 25 min | `generated_at` + `radar_timestamp` | `warnings` (volume conservato) |
| 6 | `radar_availability_opera` | radar (copertura) | `radar/radar_availability.json` | 30 / 75 min | `generated_at` | assente |
| 7 | `radar_nowcast` | nowcast | `radar/nowcast.json`, `nowcast_reliability_live.json`, `nowcast_verification.json` | 5 / 20 min | `generated_at` + `source_slot` | `available`/`null_reason` |
| 8 | `radar_accumulation` | radar | `radar/accumulation.json`, `accumulation_validation.json` | 10 / 25 min | `generated_at` + `fetch.valid_time` | `fetch.fallback_steps` |
| 9 | `radar_derived_products` | radar derivato | `radar/rain_intense.json`, `snow_est.json`, `snow_est.webp` | 10 / 25 min | `generated_at` + slot SRI/TEMP | `fetch_source`, `available`, `semantics_confirmed` |
| 10 | `satellite_engine` | satellite | branch `satellite-cache:satellite/manifest.json` (via `--satellite-manifest`) | 10 / 25 min (slot 35) | `generated_at` + `slot` | assente (slot mancanti = assenza) |
| 11 | `marine_forecast` | mare | `latest/marine.json`, `marine_summary.json`, `marine_points.json` | 360 / 420 min | `generated_at` | assente |
| 12 | `marine_map_meteohub` | mare (WMS) | `latest/marine_map.json`, `marine_layers.json` | 360 / 420 min | `generated_at` | `status.*` ready/non ready |
| 13 | `hydro_criticality_dpc` | criticità | `hydro/criticality.json` | 1440 / 1500 min | `generated_at` + `valid_date` locale | `stale`, `stale_reason`, `zones=[]` |
| 14 | `climate_teleconnections` | teleconnessioni | `climate/teleconnections.json`, `ao_cdas.json`, `nao_cdas.json` | 1440 / 1560 min | `generated_at` (+ ultima osservazione) | `source_status`, `null_reason`, `n_source_missing` |
| 15 | `phenomena_events` | fenomeni | `phenomena/events.json`, `badges.json` | 20 / — (no-op) | `generated_at` = ultima modifica contenuto | assente (no heartbeat) |
| 16 | `synoptic_surface` | sinottica | `radar/synoptic.json` | 1440 / 1560 min | `generated_at` + `valid_time` | `availability` |
| 17 | `risk_skill` | verifica rischio | `state/risk_skill.json` | 1440 / 1560 min | `generated_at` | assente |
| 18 | `reference_artifacts` | riferimento | `radar/nowcast_reliability.json`, `collimation.json`, `validation/extended_summary.json`, `syn_webp/index.json`, `MEASUREMENTS.json` | non realtime | data del report | non applicabile |
| 19 | `severe_predictions_register` | registro | `state/severe_predictions.jsonl` | non realtime | `ts` ultimo record | non applicabile |

Per ogni sorgente `DATA_SOURCE_STATUS.json` riporta i file con `exists`, `bytes`, `sha256`; `last_data_utc`, `age_min`; `check_summary`; l'elenco completo dei check; `fallback`; le `limitations`.

---

## 7. Gestione degli errori e fallback per sorgente (§4.5)

Questa tabella riassume **cosa fa oggi il produttore** (verificato nel codice/workflow) e **cosa aggiunge il motore**. Le fonti esterne restano indipendenti: il fallimento di una non blocca le altre; ogni workflow committa solo i propri file.

| Sorgente | Retry / timeout | Cache / ultimo valido | Fallback dichiarato? | Rischio «fallback sembra originale» e copertura QC |
| :--- | :--- | :--- | :--- | :--- |
| Forecast Open-Meteo | `common.py`: retry con backoff + jitter, timeout espliciti, budget guardrails; fallback opzionale su HTTP 400 (una ripetizione senza parametri opzionali); canary Best Match | `validate_dataset.py` non pubblica su fallimento; resta l'ultimo dataset valido su main | solo `hourly_optional`/`unavailable_fields` per campi mancanti; nessun flag last-known-good | Un file fermo conserva `generated_at`: il motore lo rende `STALE` e `fallback.active=true`. `validation.json` 4.944 PASS non rileva 753.285 celle nulle (gap colmato dal motore con `completeness.hourly` WARN). |
| Prodotti derivati forecast | stesso ciclo | stesso gate | `weekly.unavailable_fields` | età e coerenza con `metadata.generated_at`; nessun flag last-known-good. |
| Centraline MeteoHub | `http_get` 3 tentativi, timeout 180 s, gzip, backoff 2/4 s; 4xx (non 429) senza retry | `publish_stations.py` verifica i due file, ripristina l'ultimo valido da HEAD se mancano, non committa se il fetch è KO; `min_stations=500`, `max_bytes=7.500.000` | `gust_est_*` (stima, 23 stazioni) in campo separato con `null_reason` e `derived_fields`; `gust_max_*` misurato resta distinto | Un file fermo resta con `generated_at`/`obs_time` vecchi: `STALE` + `fallback.active`. Le raffiche stimate sono conteggiate come `fallback.active` (non sono presentate come misurate). |
| Neve METAR | `fetch_snow_metar.py` timeout 30 s (nessun retry interno); step `continue-on-error` | su errore esce 2 senza scrivere; resta lo snapshot precedente | assente | età `generated_at` massimo 45 min → `STALE` se il file resta vecchio. |
| Radar DPC (motore) | `source_dpc`/`fetch`: retry, polling entro budget (`retry_wait_s`), fallback S3/OPERA (slot), validazione download; `preprocess.qc_product`/`qc_bundle` contano pixel validi/fuori dominio/zeri/echo e disallineamenti; `output.validate_outputs` | se manca il volume/CAPPI il run degrada e conserva l'ultimo volume valido (`latest.warnings`) | `latest.warnings` dichiara il volume conservato; `mosaic` dichiara `substituted`/`substitute_reason`; `rotation_measurable=false` con motivo | `warnings` → `fallback.active=true`; tempo `radar_timestamp` ed età `generated_at` separati; il motore non vede i raster GeoTIFF (non su main): il QC pixel resta nel produttore. |
| Radar availability | `radar-availability.yml` (30 min) | ultimo file valido | campi null con `null_reason` | `INFO` sui conteggi 0 ok / 24 partial / 6 unavailable; `FAIL` se i nulli non hanno motivo. |
| Nowcast SRI | `fetch.py` (stessi retry DPC), `nowcast-frame` 5 min; `nowcast-verify` 10 min | `available=false` + `null_reason`; verifica in file separato | `available`/`null_reason`; `motion_null_reason` | `fallback.active` se `available=false`; lead ufficiali 15/30/60 verificati; `nowcast_reliability_live` e `nowcast_verification` controllati separatamente. |
| Accumulo SRT1 | fetch SRT1 con retry/polling e fallback slot | `slots_published`/`slots_requested` | `fetch.fallback_steps`, `tried_slots` | se `fallback_steps>0` → marker; controlli su griglia/unità/slot/validazione. |
| Prodotti radar derivati | `rain_intense`/`snow_est` nel run radar | `available`/`null_reason` | `rain_intense.fetch_source` (misurato `fetch_frames_fallback`), `snow_est.semantics_confirmed=false` | marker attivo su `fetch_frames_fallback`; soglie/unità/coerenza conteggi verificate; restano STIME dichiarate. |
| Satellite | `fetch_png`: 4 tentativi, timeout 60 s, backoff 5 s × 2 + jitter; AFA 1 GET senza retry | branch orphan `satellite-cache`, 25 slot scorrevoli, skip se il file esiste; push con `--force-with-lease` | nessun flag per frame mancante | il motore valuta il manifest: 7 sorgenti × 25 slot, slot allineati; AFA 25 frame identici senza segnale ⇒ `WARN`; nessun QC del contenuto delle immagini (solo metadati). |
| Mare (Open-Meteo) | `fetch_marine.py`: una chiamata, timeout 90 s, nessun retry; gate `validate_payload`; `marine_points`/`marine_summary` con `validate_payload` | su errore exit 2 senza scrivere; resta l'ultimo file valido su main | assente | età max 7 h → `STALE` + marker last-known-good. Caso misurato il 29/12: run #5 fallita al test builder prima del commit, run #6 riuscita 4 min dopo; il file precedente non è stato sovrascritto. |
| Mare (MeteoHub WMS) | `fetch_marine_map.py` timeout 60 s/20 s, nessun retry; step `continue-on-error` | resta l'ultimo `marine_map.json` valido | `status.*` ready/non ready (ma non «manifest vecchio») | età max 7 h; se un gruppo non è `ready` → marker; `marine_layers` controlla 162 step. |
| Criticità DPC | `_get` 3 tentativi, timeout 45 s, backoff, retry su 429/5xx | `--if-stale` evita rete fuori finestra; se manca il bollettino odierno resta il precedente | `stale=true`, `stale_reason`, `zones=[]` | `stale` → marker + `DEGRADED`; `valid_date` confrontata con oggi `Europe/Rome`. |
| Teleconnessioni | builder CPC con cache CSV (`--cache-max-age-hours 6`); workflow `experimental-products` giornaliero | su fonte assente `status != ok`, `null_reason`, `series=[]` | `source_status`, `null_reason`, `n_source_missing` | `FAIL` su serie malformate/non finite/non ordinate; `WARN` su sentinel −99; lag osservazione >96 h ⇒ WARN; serie parziali dichiarate ⇒ INFO. |
| Fenomeni | `phenomena-verify` ogni 20 min; radar degradato ⇒ prune e badge vuoti | no-op guard: file non riscritti se il contenuto sostanziale non cambia | nessun heartbeat | il motore **non** dichiara `STALE` per età: `freshness.primary=N/A` + INFO su `radar_timestamp`; la freschezza operativa richiede i log Actions. |
| Sinottica | workflow giornaliero | ultimo file | `availability` (campi mancanti/orizzonte) | età max 26 h; coordinate, griglia, validità ≥ run. |
| Risk skill | workflow risk-verification | ultimo file | assente | età max 26 h; 7 pericoli, `min_cases`, `coverage`. |
| Riferimento | report/manuali | datati | non applicabile | nessuna età; `REFERENCE`; integrità minima dei campi cardine. |
| Registro severe | append su `radar-engine`, rotazione 30 gg | righe corrotte contate e scartate dal produttore | non applicabile | JSONL valido, ordine, età ultimo record = INFO. |

### 7.1 Punti dove oggi un fallback può sembrare originale (misurati)

1. **Forecast, centraline, neve METAR, mare, marine_map, radar engine**: se il fetch fallisce, il file precedente resta su `main` con il proprio `generated_at` e **senza** un campo `fallback`. Solo l'età lo distingue; il motore la valuta e marca `STALE` + `fallback.active=true`, ma il client non legge ancora `DATA_SOURCE_STATUS.json`.
2. **Fenomeni**: `events.json`/`badges.json` hanno `generated_at` = ultima modifica di contenuto e `badges.radar_timestamp` può essere vecchio (18:50Z contro radar 22:25Z) anche con workflow eseguito con successo; il file non espone un heartbeat.
3. **Radar engine**: `warnings` dichiara il volume conservato, ma il salto è solo testuale e non un campo strutturato; il motore lo estrae in `fallback.markers`.
4. **`rain_intense`**: `fetch_source=fetch_frames_fallback` è un fallback dichiarato e attivo; il campo esiste, il motore lo conta.
5. **Satellite**: uno slot mancante semplicemente non compare; non c'è un flag per frame. Il controllo copre solo la forma del manifest.
6. **Registro severe**: nessuna riga da 36,4 h; può essere assenza di strutture, non un guasto. Il motore non lo tratta come `STALE`.

---

## 8. Output `DATA_SOURCE_STATUS.json` e automazione

Schema `meteorisk.data_quality_status/1`:

```json
{
  "schema": "meteorisk.data_quality_status/1",
  "engine": {"name": "MeteoRisk Data Quality Engine", "version": "1.0.0", "mode": "read_only_artifact_audit"},
  "generated_at": "...", "evaluated_at": "...",
  "snapshot": {"commit": "...", "fetched_at": "...", "satellite_manifest": "satellite-cache:satellite/manifest.json", "satellite_ref": "...", "sources": 19},
  "definitions": {"source_status": {...}, "check_status": {...}, "priority": [...], "fallback_rule": "..."},
  "summary": {"sources_total": 19, "by_status": {...}, "checks_total": 265, "checks_by_status": {...},
              "sources_with_fail": [], "sources_stale": [], "sources_degraded": [...], "sources_invalid": [],
              "sources_not_collected": [], "sources_with_fallback_active": [...]},
  "sources": [
    {"id": "...", "name": "...", "category": "...", "status": "...", "producer_workflow": "...",
     "expected_cadence_min": 10, "max_age_min": 25.0, "time_kind": "...", "last_data_utc": "...", "age_min": 2.95,
     "files": [{"path": "...", "exists": true, "bytes": 0, "sha256": "..."}],
     "check_summary": {"total": 13, "PASS": 12, "INFO": 1, "WARN": 0, "FAIL": 0, "N/A": 0},
     "checks": [{"id": "...", "category": "...", "status": "PASS", "message": "...", "metrics": {...}}],
     "fallback": {"policy": "...", "marker_field": "...", "active": false, "markers": []},
     "limitations": ["..."]}
  ]
}
```

- **Automazione**: `.github/workflows/data-quality.yml` gira ogni 3 ore (`25 */3 * * *`) e su `workflow_dispatch`; esegue i test, legge `satellite-cache:satellite/manifest.json` con un fetch superficiale, lancia l'audit, verifica lo schema e committa **solo** `docs/DATA_SOURCE_STATUS.json` se cambiato. Non tocca dati, HTML, `VERSION`, `sw.js`, `simple/` o `mare/`. Il workflow non esegue `--strict` (un dato fermo non deve fermare l'audit: lo deve rendere visibile nel file).
- **Log/metriche**: l'output del CLI stampa una riga per sorgente (stato, conteggi PASS/INFO/WARN/FAIL/N/A, età, fallback attivo) e un riepilogo; ogni check è nel JSON con `message` e `metrics` (conteggi, minimi/massimi, campioni limitati). Lo step GitHub Actions riporta il riepilogo e il gate di schema.

---

## 9. Limiti dichiarati

1. **Audit di artefatti, non di pixel**: il motore legge i file pubblicati su `main`. I raster radar (VMI/VIL/ETM/CAPPI/SRI/TEMP GeoTIFF) e le immagini WebP non sono su `main`: il QC dei pixel resta quello del produttore (`preprocess.qc_product`, `validate_outputs`, gate dei workflow). Il satellite è valutato dal manifest, non dal contenuto delle immagini.
2. **Nessun blocco a monte**: il motore non modifica i produttori né impedisce la pubblicazione di un file con `WARN`; i `FAIL` strutturali sono visibili nello stato e con `--strict` danno exit 2, ma nessun workflow produttore chiama ancora `--strict`. L'integrazione come gate di pubblicazione o come input dell'indicatore di affidabilità è rimandata agli interventi successivi.
3. **Last-known-good**: per le sorgenti che non marcano il fallback, il motore può solo dedurlo da `STALE` (età); non può sapere se un file fermo sia un last-known-good valido o un produttore rotto. La distinzione richiede i log delle run.
4. **Fenomeni**: senza heartbeat nel file, la freschezza operativa non è valutabile dal repository; serve il log delle run (`phenomena-verify` ha run ogni 20 min, verificato via API il 29/12: run #5051 success alle 22:23:13Z).
5. **Soglie**: tutte le soglie fisiche e i `max_age_min` sono scelte ingegneristiche dichiarate in `catalog.py`; non sono validate statisticamente né sono soglie meteorologiche. Un `WARN` non è un errore e non dimostra che il dato sia sbagliato.
6. **Unità mancanti nel forecast**: il file a punti non dichiara le unità; il catalogo verifica i valori secondo la convenzione Open-Meteo, ma un cambio di unità a monte non sarebbe visibile dal solo JSON senza questa assunzione.
7. **Fusi orari**: i timestamp sono normalizzati a UTC; la gestione delle ore locali `Europe/Rome` attorno ai cambi d'ora legale (duplicazione/salto dell'ora) non è coperta da un test dedicato in questo intervento.
8. **Copertura**: 19 sorgenti coprono i principali artefatti su `main`; file di stato/validazione non elencati (es. `data/state/api_usage.json`, `data/validation/*` oltre `extended_summary`, `data/climate/normals_1991_2020.json`) restano fuori dal catalogo e vanno aggiunti come `SourceSpec` quando serviranno. I 47 file referenziati pesano 122.549.096 byte (snapshot misurato).
9. **Nessuna validazione scientifica**: il motore verifica coerenza e plausibilità tecnica, non correttezza scientifica degli algoritmi (SOI, MESH, nowcast, indici): quelle sono gli interventi 3, 4, 5 del disciplinare.

---

## 10. Riferimenti

- `docs/DATASET_AUDIT.md` — audit misurato dello snapshot 2026-12-29.
- `docs/DATA_SOURCE_STATUS.json` — stato macchina generato (19 sorgenti, 265 check).
- `scripts/quality/*.py`, `scripts/tests/test_quality_engine.py`, `.github/workflows/data-quality.yml`.
- Disciplinare: §4 «Controllo qualità dei dataset», §12 integrazione, §14 stati di validazione.
