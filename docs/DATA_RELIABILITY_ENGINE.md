# DATA_RELIABILITY_ENGINE — Indicatore di affidabilità dei dati MeteoRisk (§5)

**Versione motore:** 1.0.0 (`scripts/quality/reliability.py`, `ENGINE_NAME = "MeteoRisk Data Reliability Engine"`)
**Data di riferimento:** 2026-12-30 (snapshot `main` `018f6b975b43e5bfa773b6c86196d0d6b94b8441`, valutato a `2026-12-29T23:10:00Z`, manifest satellite `satellite-cache` rif. `f2ee550a70a2`)
**Documenti collegati:** `docs/RELIABILITY_THRESHOLDS.md` (soglie e criteri), `docs/DATA_QUALITY_ENGINE.md` (motore QC), `docs/DATASET_AUDIT.md` (audit dei dataset)

---

## 1. Obiettivo e distinzione concettuale

L'indicatore risponde a una domanda sola: **quanto è affidabile il dato pubblicato di questa sorgente, dal punto di vista tecnico?** Deriva il livello di ogni sorgente dal documento di stato del motore QC (`docs/DATA_SOURCE_STATUS.json`), che misura freschezza, completezza, copertura, integrità, coerenza, continuità, qualità dell'elaborazione e fallback.

**Non è**:

- **probabilità di un fenomeno** (nessun campo del JSON contiene probabilità; non viene usata nessuna calibrazione);
- **pericolo o rischio** (nessuna soglia meteo, nessuna palette semaforo dei rischi, nessun verde di «assenza di pericolo»);
- **accuratezza di una previsione o di un indice** (non è una validazione scientifica; le limitazioni dichiarate dei prodotti restano in `limitations` e in alcuni casi generano un tetto esplicito, vedi §6.4).

L'affidabilità è una proprietà **del dato e del suo confezionamento**, non dell'evento meteorologico: un dato OTTIMA può descrivere tempo tranquillo o violento; un dato LIMITATA resta un dato incerto da mostrare con avvertenza, non «meno pericoloso».

### 1.1 Cosa entra nel livello (solo parametri disponibili)

Le nove componenti del §5.1 del disciplinare sono ricalcate una per una:

| Componente (§5.1) | Chiave JSON | Come è misurata (dalli controlli QC) | Se non disponibile |
| :--- | :--- | :--- | :--- |
| Freschezza del dato | `freshness` | età / limite massimo; controlli `freshness.*`, lag osservazioni, p90 età osservazioni | `non_applicabile` (sorgenti `REFERENCE`) o `non_misurabile` → tetto LIMITATA |
| Completezza | `completeness` | celle nulle, serie interamente nulle, slot 7×25, layer WMS, serie parziali dichiarate | `non_misurata` |
| Copertura geografica | `coverage` | punti/stazioni/siti validi nel bbox, siti radar utilizzabili, stazioni fresche, sorgenti satellite presenti | `non_misurata` (nessuna copertura continua inventata) |
| Risoluzione | `resolution` | risoluzione dichiarata nei controlli QC (griglia) | `non_dichiarata`; **mai** usata per il livello |
| Qualità della sorgente | `source_quality` | range di plausibilità ed estremi (`physical.*`) con quota massima per controllo | `non_misurata` |
| Integrità | `integrity` | assenza di FAIL strutturali, schema/JSON, file mancante | `non_valutabile` (NOT_COLLECTED) |
| Continuità | `continuity` | buchi nelle serie temporali (`gaps`), slot consecutivi, arco del registro | `non_misurata` |
| Coerenza temporale | `temporal_coherence` | controlli `temporal` e `coherence` non-freschezza, con quota anomalie | `non_misurata` |
| Qualità dell'elaborazione | `processing_quality` | unità, gate di validazione produttore, filtri QC, semantica non confermata, fallback attivo | `non_misurata` |

In più, fuori dalle nove componenti ma dichiarati nel §5.4 e nel §4: **stato QC** (`status`), **ultimo aggiornamento** (`last_update`), **fonte** (`source.producer_workflow`, file), **limitazioni** (`limitations`), **fallback** (`fallback.active`, marker), **motivazione** (`reasons`). La risoluzione è l'unico parametro del §5.1 che non è quantificato in livello: il disciplinare vieta soglie arbitrarie e non esiste un confronto scientifico fra una griglia radar 1 km, 306 punti forecast e una griglia 0,25° — viene esposta, quando dichiarata dal QC, per trasparenza.

---

## 2. Architettura

```
docs/DATA_SOURCE_STATUS.json  (QC, schema meteorisk.data_quality_status/1)
             |
             v
scripts/quality/reliability.py   (funzione pura, deterministica, nessuna rete, nessun orologio)
   evaluate_source(src) -> 9 componenti + gate + tetti + reasons + metrics
   build_reliability_document(status_doc) -> documento completo
   build_status_section(rel_doc) -> sezione compatta per lo status QC
             |
             +--> docs/DATA_RELIABILITY_STATUS.json        (documento completo, schema meteorisk.data_reliability_status/1)
             +--> docs/DATA_SOURCE_STATUS.json -> "reliability" (sezione compatta, schema meteorisk.data_reliability_summary/1)
```

File:

| File | Ruolo |
| :--- | :--- |
| `scripts/quality/reliability.py` | motore (livelli, palette, profili, 9 componenti, gate/tetti, costruzione documenti, CLI) |
| `scripts/quality/audit.py` | integrazione: dopo l'audit QC calcola e incorpora `reliability`; `--reliability-out` scrive il documento completo |
| `scripts/quality/catalog.py` | aggiunta additiva: il check `coherence.counts` (neve METAR) espone `total/fresh/snow/pure/mixed/rejected_qc` in `metrics` per la copertura stazioni fresche |
| `scripts/tests/test_reliability_engine.py` | test unitari, determinismo, integrazione audit, smoke sul documento reale |
| `.github/workflows/data-quality.yml` | ogni 3 ore + dispatch: test dei due motori, audit con `--reliability-out`, gate sullo schema, commit di entrambi i JSON |
| `docs/DATA_RELIABILITY_STATUS.json` | documento completo generato (19 sorgenti, 9 componenti, metriche, motivazioni, limitazioni) |
| `docs/DATA_SOURCE_STATUS.json` | status QC con sezione `reliability` compatta (riepilogo + `by_source`) |
| `docs/RELIABILITY_THRESHOLDS.md` | registro delle soglie (scelte ingegneristiche dichiarate) |

Nessun file dati, HTML, `VERSION`, `sw.js`, `simple/`, `mare/` o `TODO_1.3.md` è modificato. Il motore è **di sola lettura** e **deterministico**: stesso documento di stato in ingresso → stessi byte in uscita; `generated_at` coincide con l'`evaluated_at` dello status QC (non usa l'ora del sistema).

---

## 3. Input, output e comandi

### 3.1 Input

`docs/DATA_SOURCE_STATUS.json` (schema `meteorisk.data_quality_status/1`), prodotto da `python -m scripts.quality.audit`. Per ogni sorgente il motore usa: `id`, `name`, `category`, `status`, `realtime`, `producer_workflow`, `expected_cadence_min`, `max_age_min`, `time_kind`, `last_data_utc`, `age_min`, `files`, `check_summary`, `checks` (con `id`, `category`, `status`, `message`, `metrics`, `freshness`), `fallback`, `limitations`, `noop_guard`. Nessun altro file viene letto: il calcolo è riproducibile da solo con quel JSON.

### 3.2 Output

- **`docs/DATA_RELIABILITY_STATUS.json`** — schema `meteorisk.data_reliability_status/1`: `engine`, `generated_at`, `evaluated_at`, `source_status` (schema, istante, snapshot), `disclaimer`, `levels`, `palette`, `definitions`, `summary` (`sources_total`, `by_level`, `sources_by_level`), `sources[]`.
- **`docs/DATA_SOURCE_STATUS.json` → chiave `reliability`** — schema `meteorisk.data_reliability_summary/1`: `engine`, `generated_at`, `disclaimer`, `levels`, `palette`, `summary`, `by_source{id: {level, level_order, level_color, reasons, metrics}}`. Lo schema QC resta `meteorisk.data_quality_status/1` e il blocco `summary` QC è invariato.

Campi di ogni sorgente in `DATA_RELIABILITY_STATUS.json`:

| Campo | Significato |
| :--- | :--- |
| `id`, `name`, `category`, `profile_family` | identità e famiglia di criteri |
| `level`, `level_order`, `level_color`, `level_pattern` | livello assegnato (OTTIMA..NON DISPONIBILE), ordine 0..4, colore e pattern della palette dedicata |
| `status` | stato QC di partenza (OK/DEGRADED/STALE/INVALID/MISSING/REFERENCE/NOT_COLLECTED) |
| `last_update` | `last_data_utc`, `age_min`, `max_age_min`, `expected_cadence_min`, `time_kind` |
| `source` | `producer_workflow`, elenco `files` |
| `reasons` | **motivazione dell'indicatore**: i motivi misurati che determinano il livello finale |
| `limitations` | limitazioni dichiarate del prodotto (dal catalogo QC) |
| `metrics` | metriche piatte per UI/consumatori (età, rapporto freschezza, nulli, quote, fallback...) |
| `components` | le 9 componenti: `applicable`, `level`, `status`, `reason`, `metrics` |
| `caps` | tetti dichiarati applicati (profilo, freschezza non misurabile, ...) |
| `fallback`, `check_summary`, `noop_guard` | contesto QC |

### 3.3 Comandi

```bash
# audit completo: status QC + documento affidabilita'
python -m scripts.quality.audit --root . --out docs/DATA_SOURCE_STATUS.json \
    --reliability-out docs/DATA_RELIABILITY_STATUS.json [--satellite-manifest ... --satellite-ref ...]

# solo affidabilita' da uno status QC esistente
python -m scripts.quality.reliability --status docs/DATA_SOURCE_STATUS.json --out docs/DATA_RELIABILITY_STATUS.json

# test
python -m pytest scripts/tests/test_quality_engine.py scripts/tests/test_reliability_engine.py -q --capture=sys
```

Exit code CLI: `0` esito calcolato e file scritto; `1` errore d'uso/lettura/scrittura. `audit --strict` invariato (exit 2 se INVALID/MISSING).

---

## 4. I cinque livelli

| Livello | Ordine | Colore | Pattern | Icona | Criteri sintetici |
| :--- | :---: | :--- | :--- | :--- | :--- |
| **OTTIMA** | 0 | `#1B4F72` blu scuro | pieno | diamante pieno | tutte le componenti misurate OTTIMA; nessun tetto o fallback attivo |
| **BUONA** | 1 | `#2E86C1` blu | pieno | diamante pieno | anomalie minori entro 0,1%, freschezza ≤ 80% del limite, serie parziali ≤ 10%, tetto non operativo dichiarato |
| **LIMITATA** | 2 | `#7FB3D5` blu chiaro | pieno chiaro | diamante vuoto | almeno una componente oltre soglia (es. nulli > 5–35%, freschezza 80–100% del limite), fallback attivo, elaborazione sperimentale/non validata, freschezza non misurabile |
| **INSUFFICIENTE** | 3 | `#6C3483` viola | tratteggio fitto | triangolo | stato `INVALID` o `STALE`, FAIL strutturali o di freschezza, quota anomalie estrema |
| **NON DISPONIBILE** | 4 | `#6E6E6E` grigio | tratteggio rado | croce | file primario assente (`MISSING`) o sorgente non raccolta (`NOT_COLLECTED`) |

Criteri numerici completi: `docs/RELIABILITY_THRESHOLDS.md` §3–§4. Le soglie sono **scelte ingegneristiche dichiarate** (non validate scientificamente); il motore non produce punteggi 0-100 né medie pesate.

---

## 5. Algoritmo (regola del componente peggiore)

1. **Gate di stato**: `MISSING`/`NOT_COLLECTED` → NON DISPONIBILE; `INVALID`/`STALE` → INSUFFICIENTE.
2. **Nove componenti** valutate indipendentemente; ognuna assegna un livello oppure è dichiarata non applicabile/non misurata. Le non misurate non concorrono e non vengono stimate.
3. **Tetti**: caps del profilo sorgente (§6.4), tetto per fallback attivo (§6.3), tetto LIMITATA per freschezza non misurabile.
4. **Livello finale** = livello più grave fra gate, componenti misurate e tetti (nessuna compensazione fra componenti).
5. **Motivazione** (`reasons`): i motivi delle componenti/tetti/gate che hanno il livello finale (per OTTIMA: le componenti misurate che lo motivano). Le componenti con livello migliore restano visibili in `components` con la propria `reason`.
6. **Metriche**: i numeri misurati restano nel JSON (`metrics`, `components[*].metrics`) senza arrotondamenti fuorvianti (4 decimali).

Esempio reale (`forecast_openmeteo`, snapshot 2026-12-29T23:10:00Z) → **LIMITATA**:

- completezza LIMITATA: 32,83% celle orarie nulle (752.322 su 2.291.328), 34/104 serie interamente nulle (32,69%);
- qualità sorgente LIMITATA: quota massima estremi 0,300% (visibilità; più RH 700/850 hPa oltre 100%);
- elaborazione LIMITATA: unità non dichiarate dentro `meteorisk-points.json`;
- freschezza OTTIMA (4,87/45 min = 0,11), copertura OTTIMA (306 punti validi nel bbox), integrità OTTIMA, continuità OTTIMA, coerenza temporale BUONA (18/44.064 coppie raffica<vento = 0,041%).
- Il livello finale è **LIMITATA** (peggiore fra LIMITATA e i BUONA/OTTIMA), con tutte le motivazioni misurate in `reasons`.

---

## 6. Criteri specifici per sorgente

Il disciplinare (§5.3) chiede criteri diversi per radar, centraline, modelli, satellite e le altre sorgenti del progetto. La differenza è realizzata su due livelli: quali metriche della sorgente sono disponibili (lette dai suoi check QC) e i tetti dichiarati del profilo.

### 6.1 Famiglie di criteri

| Famiglia | Sorgenti | Criteri misurati specifici |
| :--- | :--- | :--- |
| **Radar** | `radar_engine_dpc`, `radar_accumulation`, `radar_derived_products`, `radar_availability_opera`, `radar_nowcast` | età prodotto e slot (`radar_timestamp`/`valid_time`/`source_slot`), frames/slot, griglia dichiarata (risoluzione informativa), fallback volume/frame, semantica non confermata, disponibilità siti OPERA (ok/partial/unavailable), buchi serie, tetto per elaborazione sperimentale o non indipendente |
| **Centraline** | `stations_meteohub`, `snow_metar` | età emissione + età osservazioni p90/max, numero stazioni e distribuzione nel bbox, posizioni duplicate, filtri QC produttore (`info.qc_counters`), estremi fisici, stazioni METAR fresche/totali, fallback campi stimati (`gust_est_*`) |
| **Modelli / previsioni** | `forecast_openmeteo`, `derived_forecast_products`, `marine_forecast`, `marine_map_meteohub` | freschezza emissione e validità, completezza serie orarie/estese/mare (celle nulle, serie tutte nulle), lunghezza e continuità serie (gaps), coerenza temporale e relazioni (raffica≥vento, dew≤T), unità dichiarate, gate di validazione produttore, layer WMS ready |
| **Satellite** | `satellite_engine` | timestamp manifest e slot, 7 sorgenti × 25 slot completi e allineati, sorgenti presenti, frame identici/senza segnale (AFA), copertura spaziale delle immagini **non** valutata dal manifest (dichiarato) |
| **Altri (progetto)** | `hydro_criticality_dpc`, `climate_teleconnections`, `phenomena_events`, `synoptic_surface`, `risk_skill`, `reference_artifacts`, `severe_predictions_register` | criticità DPC: bollettino del giorno + zone; teleconnessioni: lag osservazioni AO/NAO, serie parziali, integrità serie; fenomeni: no-op guard senza heartbeat → freschezza non misurabile + tetto tier; sinottica: griglia + tetto euristica non validata; risk skill: freschezza/schema/min_cases; riferimento/registro: staticità e continuità registro, tetto BUONA |

### 6.2 Profili delle 19 sorgenti

| Sorgente | Famiglia | Tetto profilo | Tetto fallback attivo |
| :--- | :--- | :--- | :--- |
| `forecast_openmeteo` | modelli | — | LIMITATA |
| `derived_forecast_products` | modelli derivati | — | LIMITATA |
| `stations_meteohub` | stazioni | — | BUONA |
| `snow_metar` | stazioni METAR | — | LIMITATA |
| `radar_engine_dpc` | radar | — | LIMITATA |
| `radar_availability_opera` | radar disponibilità | — | LIMITATA |
| `radar_nowcast` | nowcast | BUONA | LIMITATA |
| `radar_accumulation` | radar | BUONA | LIMITATA |
| `radar_derived_products` | radar derivati | LIMITATA | LIMITATA |
| `satellite_engine` | satellite | — | LIMITATA |
| `marine_forecast` | mare | — | LIMITATA |
| `marine_map_meteohub` | mare | — | LIMITATA |
| `hydro_criticality_dpc` | criticità | — | LIMITATA |
| `climate_teleconnections` | teleconnessioni | — | LIMITATA |
| `phenomena_events` | fenomeni | LIMITATA | LIMITATA |
| `synoptic_surface` | sinottica | LIMITATA | LIMITATA |
| `risk_skill` | verifica rischio | — | LIMITATA |
| `reference_artifacts` | riferimento | BUONA | LIMITATA |
| `severe_predictions_register` | registro | BUONA | LIMITATA |

Sorgente nuova non presente nell'elenco: profilo `generica` (nessun tetto di profilo, tetto fallback LIMITATA), valutata con le stesse nove componenti generiche.

### 6.3 Fallback

Se `fallback.active = true` il fallback non viene mai presentato come dato originale: la componente `processing_quality` scende al tetto del profilo (LIMITATA di default; BUONA per `stations_meteohub` dove il marker è un campo derivato dichiarato e separato) e il marker è riportato nella motivazione. `STALE` (last-known-good non aggiornato) è gestito dal gate → INSUFFICIENTE.

### 6.4 Tetti per elaborazione dichiarata

I tetti non sono giudizi di accuratezza: riflettono lo stato dichiarato nel catalogo QC (sperimentale/non validato/statico) e impediscono che un prodotto sperimentale o statico venga presentato come dato operativo pienamente affidabile finché non esiste una validazione (che è fuori scope di questo intervento).

- `radar_derived_products`: stime sperimentali non validate sull'Italia, semantica TEMP non confermata → **LIMITATA**;
- `synoptic_surface`: classificazione euristica non validata quantitativamente → **LIMITATA**;
- `phenomena_events`: tier SUSPECT/CORROBORATED senza verifica esterna, nessun heartbeat → **LIMITATA**;
- `radar_nowcast`, `radar_accumulation`: verifica/validazione operativa non indipendente o lead non ufficiali → **BUONA**;
- `reference_artifacts`, `severe_predictions_register`: artefatti statici/di registro, non feed operativi → **BUONA**.

---

## 7. Presentazione all'utente (§5.4) — contratto per la UI

Il disciplinare chiede che **ogni prodotto** mostri: **stato**, **ultimo aggiornamento**, **fonte**, **eventuali limitazioni**, **motivazione dell'indicatore**. Il contratto dati è già disponibile nel JSON (nessuna UI è stata modificata in questo intervento, vedi §10):

| Voce richiesta | Campo JSON | Esempio |
| :--- | :--- | :--- |
| Stato | `sources[i].level` (+ `level_color`, `level_pattern`) | `LIMITATA` |
| Ultimo aggiornamento | `sources[i].last_update.last_data_utc` / `age_min` | `2026-12-29T23:05:08Z` (4,9 min) |
| Fonte | `sources[i].source.producer_workflow` + `files` | `update-weather-data.yml`, `data/latest/meteorisk-points.json` |
| Limitazioni | `sources[i].limitations[]` | «34 serie orarie su 104 sono interamente nulle...» |
| Motivazione | `sources[i].reasons[]` | «completezza serie orarie: 32,83% celle nulle...» |

Formato di visualizzazione raccomandato:

```
AFFIDABILITÀ: LIMITATA
Motivo: completezza serie orarie 32,83% celle nulle (34/104 serie interamente nulle);
        unità non dichiarate in meteorisk-points.json; estremi 0,30% (visibilità).
Ultimo aggiornamento: 2026-12-29 23:05:08 UTC (4,9 min fa)
Fonte: Open-Meteo (update-weather-data.yml)
Limiti: ...
```

Regole di presentazione:

1. Mostrare **sempre** la motivazione (`reasons`) insieme al livello; non mostrare un colore senza testo.
2. Testo obbligatorio vicino al badge (da `disclaimer`): «L'affidabilità del dato misura la qualità tecnica del dato, non la probabilità né il pericolo di un fenomeno.»
3. Non usare il verde dei rischi per l'affidabilità e viceversa; non usare la parola «sicuro»/«pericolo» per i livelli di affidabilità.
4. Per `LIMITATA`/`INSUFFICIENTE`/`NON DISPONIBILE` mostrare anche `limitations` o una sintesi; per `NON DISPONIBILE` mostrare lo stato QC (`MISSING`/`NOT_COLLECTED`).
5. I campi `components` e `metrics` sono opzionali in UI (pannello dettagli); il badge usa `level`, `level_color`, `level_pattern`, `reasons`.

### 7.1 Palette dedicata (separata da quella dei rischi)

| Livello | Colore | Pattern | Icona |
| :--- | :--- | :--- | :--- |
| OTTIMA | `#1B4F72` | pieno | diamante pieno |
| BUONA | `#2E86C1` | pieno | diamante pieno |
| LIMITATA | `#7FB3D5` | pieno chiaro | diamante vuoto |
| INSUFFICIENTE | `#6C3483` | tratteggio fitto | triangolo |
| NON DISPONIBILE | `#6E6E6E` | tratteggio rado | croce |

- **Nessun verde, giallo, arancio o rosso semaforo**: la scala è blu → viola → grigio e non può essere confusa con i colori di pericolo/rischio, che restano invariati e separati.
- `palette.semantics = "reliability_only_not_hazard"`, `green_used = false`, `risk_palette_distinct = true`: il contratto è nel JSON e verificato da test.
- Accessibilità: il livello non è mai comunicato dal solo colore (pattern + icona + etichetta testuale).

---

## 8. Risultato reale sullo snapshot corrente

Snapshot `main` `018f6b975b43e5bfa773b6c86196d0d6b94b8441` (1.3.2.27), valutato a `2026-12-29T23:10:00Z`; manifest satellite `satellite-cache` rif. `f2ee550a70a2`; QC:

- **QC**: 19 sorgenti, 265 check — 239 PASS, 15 INFO, 10 WARN, 0 FAIL, 1 N/A; stati 14 OK, 3 DEGRADED (`forecast_openmeteo`, `stations_meteohub`, `satellite_engine`), 2 REFERENCE.
- **Affidabilità**: **OTTIMA 5 · BUONA 6 · LIMITATA 8 · INSUFFICIENTE 0 · NON DISPONIBILE 0** (19/19 sorgenti).

| Sorgente | Livello | Stato QC | Motivazione sintetica (dettaglio in `reasons`) |
| :--- | :--- | :--- | :--- |
| `forecast_openmeteo` | **LIMITATA** | DEGRADED | 32,83% celle nulle, 34/104 serie tutte nulle; estremi 0,300% (visibilità) + RH >100%; unità non dichiarate; coerenza raffica<vento 0,041% (BUONA) |
| `derived_forecast_products` | **OTTIMA** | OK | freschezza 0,11; 0 nulli su 102.720; 23 check PASS; 2 serie senza buchi |
| `stations_meteohub` | **BUONA** | DEGRADED | 1 posizione duplicata/4.875 (0,021%); 2 dew point estremi (0,087%); 2 osservazioni oltre 180 min (0,041%); fallback dichiarato raffica stimata (23 stazioni) |
| `snow_metar` | **LIMITATA** | OK | 58/99 stazioni fresche (58,6%): rete rada dichiarata |
| `radar_engine_dpc` | **LIMITATA** | OK | fallback attivo: volume publish skipped (ultimo volume valido conservato) |
| `radar_availability_opera` | **LIMITATA** | OK | 24/30 siti utilizzabili (80,0%), 0 ok, 24 partial, 6 unavailable |
| `radar_nowcast` | **BUONA** | OK | freschezza slot 15/25 = 0,60; tetto verifica operativa non indipendente / lead non ufficiali |
| `radar_accumulation` | **BUONA** | OK | tetto SRT1 stima con integrazione a terra, validazione interna non indipendente |
| `radar_derived_products` | **LIMITATA** | OK | semantica TEMP non confermata; fallback `fetch_frames_fallback`; tetto stime sperimentali non validate |
| `satellite_engine` | **LIMITATA** | DEGRADED | AFA 25/25 frame senza segnale (100%); freschezza slot 25/35 = 0,71 (BUONA); 7×25 slot completi |
| `marine_forecast` | **OTTIMA** | OK | freschezza 0,48; 0 nulli su 118.272; 64 punti nel bbox; 12 campi fisici PASS; 168 ore continue |
| `marine_map_meteohub` | **OTTIMA** | OK | freschezza 0,49; 5 layer WMS ready; 5 serie (411 istanti) senza buchi |
| `hydro_criticality_dpc` | **OTTIMA** | OK | freschezza 0,01; bollettino del giorno; 187 zone; tutti i check PASS |
| `climate_teleconnections` | **BUONA** | OK | lag AO/NAO 71,17/96 h = 0,74; 2/24 serie parziali dichiarate (8,33%) |
| `phenomena_events` | **LIMITATA** | OK | freschezza non misurabile (no-op guard senza heartbeat) + tetto tier senza verifica esterna |
| `synoptic_surface` | **LIMITATA** | OK | tetto classificazione euristica non validata quantitativamente; griglia 1440×281 (0,25°) dichiarata |
| `risk_skill` | **OTTIMA** | OK | freschezza 0,30; 7 pericoli; tutti i check PASS |
| `reference_artifacts` | **BUONA** | REFERENCE | tetto artefatti statici/datati, non feed operativo |
| `severe_predictions_register` | **BUONA** | REFERENCE | tetto registro materiale, non verità di terreno; 31.331 righe ordinate, arco 28,46 giorni |

Osservazione: lo stato QC `OK` non implica automaticamente OTTIMA (es. `snow_metar` LIMITATA per copertura stazioni fresche, `radar_engine_dpc` LIMITATA per fallback attivo, `synoptic_surface` LIMITATA per tetto di elaborazione); viceversa `DEGRADED` non implica INSUFFICIENTE (centraline BUONA). `INSUFFICIENTE` e `NON DISPONIBILE` non compaiono in questo snapshot ma sono coperti dai test sintetici (STALE/INVALID/MISSING/NOT_COLLECTED).

---

## 9. Automazione e integrazione

`.github/workflows/data-quality.yml` (esistente, aggiornato):

1. esegue i test di **entrambi** i motori: `scripts/tests/test_quality_engine.py` + `scripts/tests/test_reliability_engine.py`;
2. esegue `python -m scripts.quality.audit ... --out docs/DATA_SOURCE_STATUS.json --reliability-out docs/DATA_RELIABILITY_STATUS.json`;
3. gate Python: schema QC + schema affidabilità, 19 sorgenti, `by_level` con le 5 chiavi e somma 19, sezione `reliability` uguale al documento completo (riepilogo e livelli per sorgente);
4. committa `docs/DATA_SOURCE_STATUS.json` **e** `docs/DATA_RELIABILITY_STATUS.json` solo se cambiati (cadenza ogni 3 ore, `25 */3 * * *`, + `workflow_dispatch`; `concurrency: data-quality-audit`).

Nessun segreto oltre al `GITHUB_TOKEN` implicito; nessuna dipendenza nuova (solo libreria standard Python).

---

## 10. Limiti dichiarati e passi successivi

1. **UI non implementata** (nessun file HTML modificato, per non interferire con la release 1.3.2.27 in corso): badge/pannello che mostrano `level`, `level_color`, `reasons`, `last_update`, `limitations` sono il passo successivo. Il contratto dati e la palette sono definiti qui (§7) e nel JSON; stato complessivo dell'indicatore: **PARZIALMENTE IMPLEMENTATO** (motore, soglie, documentazione, test e JSON completi; presentazione UI mancante).
2. **Soglie ingegneristiche**: nessuna validazione statistica; sono dichiarate in `docs/RELIABILITY_THRESHOLDS.md` e coperte da test. Possono essere riviste con dati storici quando disponibili.
3. **Qualità/accuratezza non misurata**: il livello non quantifica l'accuratezza delle previsioni né la validità scientifica di indici/nowcast/SOI/MESH; le limitazioni dichiarate sono riportate e, dove esiste uno stato sperimentale/non validato, generano un tetto esplicito.
4. **Copertura**: il QC misura elementi dichiarati nel bbox, siti radar, stazioni fresche, sorgenti satellite; **non** una copertura continua del territorio né il contenuto pixel delle immagini (fuori dai dati del repository).
5. **Risoluzione**: esposta solo se dichiarata nei controlli QC (radar accumulo, sinottica); non usata per il livello.
6. **Completezza delle centraline**: nessuna metrica di celle nulle/stazioni per variabile; la componente è `non_misurata` (non viene stimata). Le coperture per variabile sono visibili nei singoli controlli fisici (`n_numeric`) ma non sono usate come soglia.
7. **Freschezza dei fenomeni**: non misurabile dal file (no-op guard senza heartbeat) → tetto LIMITATA; servirebbe un heartbeat dal workflow.
8. **Artefatti di riferimento e registro**: statici per costruzione, tetto BUONA.
9. **Nessuna probabilità**: il JSON non contiene campi di probabilità né di pericolo; eventuali numeri (es. CSI in `nowcast_reliability_live.json`) non sono importati nel livello.

### 10.1 Stato di validazione (§14)

| Componente | Stato | Motivo |
| :--- | :--- | :--- |
| Motore affidabilità (`scripts/quality/reliability.py`) | **COMPLETATO E VERIFICATO** | 37 casi di test (con `test_quality_engine.py`: 56 passed), determinismo, integrazione audit, smoke reale |
| Soglie e criteri (`docs/RELIABILITY_THRESHOLDS.md`) | **COMPLETATO E VERIFICATO** | allineate alle costanti del codice e ai test; natura ingegneristica dichiarata |
| Documentazione (`docs/DATA_RELIABILITY_ENGINE.md`) | **COMPLETATO E VERIFICATO** | architettura, livelli, componenti, presentazione, risultati reali |
| Output JSON (`DATA_RELIABILITY_STATUS.json` + sezione in `DATA_SOURCE_STATUS.json`) | **COMPLETATO E VERIFICATO** | 19/19 sorgenti, 5 livelli, generato dall'audit reale; schema e gate nel workflow |
| Automazione `data-quality.yml` | **COMPLETATO E VERIFICATO** | YAML valido, test+gate+commit di entrambi i JSON; run verificato dopo il push |
| Integrazione UI (badge/pannello) | **NON IMPLEMENTATO** (passo successivo) | esclusa da questo intervento (un altro intervento è in corso sull'HTML); contratto e palette pronti |
| Validazione scientifica delle soglie | **IMPLEMENTATO MA NON VALIDATO** | scelte ingegneristiche dichiarate; servono dati storici per una taratura |
| Accuratezza dei prodotti (previsioni, nowcast, indici) | **NON IMPLEMENTATO** | fuori scope (§5 riguarda l'affidabilità del dato; le validazioni sono interventi del disciplinare §1–§3) |

---

## 11. Riferimenti

- Disciplinare tecnico-scientifico degli interventi prioritari, §5 (Indicatore di affidabilità dei dati), §14 (reporting), §15–§16 (condizioni e ciclo in 10 passi).
- `docs/RELIABILITY_THRESHOLDS.md` — registro delle soglie e dei tetti (versione 1.0.0).
- `docs/DATA_QUALITY_ENGINE.md` — motore QC, stati, controlli, fallback, output.
- `docs/DATASET_AUDIT.md` — audit misurato dei dataset e problemi aperti.
- `docs/DATA_RELIABILITY_STATUS.json`, `docs/DATA_SOURCE_STATUS.json` — output correnti.
