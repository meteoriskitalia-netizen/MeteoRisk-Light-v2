# DATASET AUDIT — Controllo qualità dei dataset MeteoRisk

**Data dell'audit:** 2026-12-29
**Snapshot valutato:** `main` = `cbf966bac0c42081fc32c76fd7ac628446e21915` (2026-12-29T22:37:28Z, release 1.3.2.26 / BUILD 289), tarball scaricato alle 22:38:06Z
**Istante di valutazione (`--now`):** 2026-12-29T22:40:00Z
**Manifest satellite:** branch `satellite-cache` rif. `161aa01a53ba` (2026-12-29T22:33:26Z), `satellite/manifest.json` 14.610 byte, sha256 `b70fff196afab7214abf11f415213a6831d17960f61848cf52c5787eeed480b1`
**Motore:** `scripts/quality/` v1.0.0 — `docs/DATA_QUALITY_ENGINE.md`
**Stato macchina:** `docs/DATA_SOURCE_STATUS.json` (schema `meteorisk.data_quality_status/1`)

> Nota di lettura: questo documento riporta **solo** misure eseguite sullo snapshot e sulle fonti citate. Le soglie del motore sono scelte ingegneristiche di plausibilità, non soglie meteorologiche validate; un `WARN` segnala un'anomalia da verificare, non un dato necessariamente sbagliato.

---

## 1. Stato iniziale e sintesi

Prima di questo intervento il repository aveva **gate di qualità locali** dentro i singoli produttori (validatori, contatori di scarto, `null_reason`, retry), ma **nessun motore centralizzato** e **nessun file di stato per sorgente** (`docs/DATA_QUALITY_ENGINE.md`, `docs/DATASET_AUDIT.md`, `docs/DATA_SOURCE_STATUS.json` non esistevano nello snapshot base). I controlli erano eterogenei: alcuni produttori marcano il fallback, altri lasciano il file precedente con il solo `generated_at`.

Risultato dell'audit (19 sorgenti, 47 file, 122.549.096 byte referenziati):

| Esito | N. | Sorgenti / dettaglio |
| :--- | ---: | :--- |
| Sorgenti valutate | **19/19** | 18 su `main` + satellite dal manifest `satellite-cache` |
| `OK` | **14** | derived, snow_metar, radar_engine, radar_availability, radar_nowcast, radar_accumulation, radar_derived, marine_forecast, marine_map, hydro, climate, phenomena, synoptic, risk_skill |
| `DEGRADED` | **3** | `forecast_openmeteo`, `stations_meteohub`, `satellite_engine` |
| `REFERENCE` | **2** | `reference_artifacts`, `severe_predictions_register` |
| `STALE` / `INVALID` / `MISSING` / `NOT_COLLECTED` | **0** | nessuna sorgente ferma o corrotta all'istante di valutazione |
| Check totali | **265** | `PASS` **240**, `INFO` **15**, `WARN` **9**, `FAIL` **0**, `N/A` **1** |
| Fallback attivo dichiarato | **3 sorgenti** | `stations_meteohub` (23 stazioni con raffica stimata), `radar_engine_dpc` (volume CAPPI conservato), `radar_derived_products` (`rain_intense.fetch_source=fetch_frames_fallback`) |

### 1.1 Tabella per sorgente

| Sorgente | Stato | Check (P/I/W/F/N/A) | Età dato | Note principali |
| :--- | :--- | :--- | ---: | :--- |
| `forecast_openmeteo` | **DEGRADED** | 65/1/6/0/0 | 14,97 min | 6 WARN: completezza (34 serie tutte nulle), RH 101%, visibilità <100 m, raffica < vento, unità non dichiarate |
| `derived_forecast_products` | OK | 23/0/0/0/0 | 14,97 min | 107 province, 96 ore ext, 168 h simple, 7 giorni weekly |
| `stations_meteohub` | **DEGRADED** | 16/2/2/0/0 | 9,28 min | 4.920 stazioni; 1 posizione duplicata fra reti; 2 dew point estremi (RH 1%) |
| `snow_metar` | OK | 5/0/0/0/0 | 8,72 min | 99 stazioni totali, 58 fresche, 0 neve |
| `radar_engine_dpc` | OK | 12/1/0/0/0 | 2,95 min | 18 frame, 5 celle, 5 storm object, 0 track/strutture; volume CAPPI conservato |
| `radar_availability_opera` | OK | 3/1/0/0/0 | 38,25 min | 30 siti: 0 ok, 24 partial, 6 unavailable (copertura reale) |
| `radar_nowcast` | OK | 13/2/0/0/0 | 5,55 min | 18 lead (ufficiali 15/30/60), 1.105 casi verifica 7 gg, verifica corrente 49 casi |
| `radar_accumulation` | OK | 8/0/0/0/0 | 2,72 min | SRT1 1200×1400, validazione 198 coppie |
| `radar_derived_products` | OK | 12/2/0/0/0 | 2,95 min | pioggia intensa 0 eventi; neve 67 px = 150,75 km²; fallback frame dichiarato |
| `satellite_engine` | **DEGRADED** | 6/0/1/0/0 | 6,57 min | 7 sorgenti × 25 slot; AFA 25/25 frame identici senza segnale |
| `marine_forecast` | OK | 23/0/0/0/0 | 171,95 min | 64 punti, 12 zone, 168 h, 0 nulli, 42 episodi |
| `marine_map_meteohub` | OK | 12/0/0/0/0 | 171,92 min | 5 layer WMS ready, 162 step |
| `hydro_criticality_dpc` | OK | 6/0/0/0/0 | 538,52 min | bollettino 2026-12-29, `stale=false`, 187 zone |
| `climate_teleconnections` | OK | 16/1/0/0/0 | 145,25 min | 24 serie / 50.740 punti; AO/NAO ultima obs 2026-12-27 (70,67 h) |
| `phenomena_events` | OK | 4/2/0/0/1 | 216,27 min* | no-op guard: età non valutabile; 0 eventi/0 badge |
| `synoptic_surface` | OK | 5/1/0/0/0 | 146,32 min | 7 feature, griglia 1440×281 a 0,25° |
| `risk_skill` | OK | 4/0/0/0/0 | 443,82 min | 7 pericoli, `min_cases=60`, finestra 2026-12-20→28 |
| `reference_artifacts` | REFERENCE | 6/1/0/0/0 | n/d | report datati: 2026-09-09, 2026-11-10, 2026-11-18, 2026-11-25 |
| `severe_predictions_register` | REFERENCE | 1/1/0/0/0 | 2.182,2 min (36,4 h) | 31.344 righe JSONL valide, ultimo record 2026-12-28T10:17:48Z |

\* `phenomena_events`: `generated_at` è l'ultima modifica di contenuto; la run `phenomena-verify` #5051 del 2026-12-29T22:23:13Z è risultata `success` via API GitHub, quindi il file vecchio non indica un guasto.

---

## 2. Problemi reali misurati

### P1 — Forecast: 753.285 celle orarie nulle (32,88%), 34 serie interamente nulle, ma `validation.json` dà 4.944 PASS

- `meteorisk-points.json`: 306 punti × 2 modelli (`best_match`, `ecmwf_ifs`) × 52 campi orari × 72 ore = **2.291.328 celle**; **753.285 celle nulle (32,88%)**, 0 non finite.
- **34 serie (modello, campo) su 104 sono interamente nulle**: 749.088 celle pari a **34 × 22.032**. Sono **33 campi di `ecmwf_ifs`** — `dew_point_700hPa`, `dew_point_850hPa`, `freezing_level_height`, `geopotential_height_{500,700,850}hPa`, `k_index`, `lifted_index`, `relative_humidity_{700,850}hPa`, `temperature_{500,700,850}hPa`, `wind_direction_{500,600,700,800,850,900,925,950,975,1000}hPa`, `wind_speed_{500,600,700,800,850,900,925,950,975,1000}hPa` — più `k_index` anche per `best_match` (1 campo).
- Nulli parziali: `ecmwf_ifs.convective_inhibition` 4.197/22.032.
- `validation.json` dichiara `valid=true`, `outcome=OK`, **4.944 check PASS**, 0 errori: il validatore attuale accetta i nulli (controlla i tipi solo dei valori non nulli) e non ha un controllo di completezza per serie obbligatorie. Il motore lo colma con `completeness.hourly` → **WARN** (nessun dato rimosso: i nulli restano tali e sono resi visibili).
- Verifica puntuale dei nulli: 10.404 serie punto-campo interamente nulle (34 × 306).

### P2 — Forecast: 100 coppie raffica < vento sostenuto (su 44.064)

- `windgusts_10m >= windspeed_10m` violata **100/44.064** coppie (0,227%): **74 `best_match`**, **26 `ecmwf_ifs`**.
- Deficit massimo **5,8 km/h**: punto id 211 (`AO`), ora 1, `best_match`: vento 19,8 km/h, raffica 14,0 km/h. Terzo esempio: id 211 ora 0 (21,2 vs 15,8).
- Il motore lo segnala `WARN` (non corregge, non rimuove). Possibili cause (non verificate in questo giro): incoerenza del modello/fornitore o campionamento fra le due variabili.

### P3 — Forecast: 3 valori di umidità relativa > 100% a livelli di pressione (101%)

- `relative_humidity_700hPa`: **2 valori 101,0%** — punto id 282 (`MO`), `best_match`, ore 55 e 56.
- `relative_humidity_850hPa`: **1 valore 101,0%** — punto id 67 (`PO`), `best_match`, ora 59.
- Il motore tratta 100–105% come plausibile (sovrasaturazione di modello) ma oltre 100% come **estremo da verificare** (`WARN`); nessun valore rimosso. Gli stessi campi su `ecmwf_ifs` sono interamente nulli (P1).

### P4 — Forecast: 258 valori di visibilità < 100 m (minimo 60 m)

- 258/44.064 valori (0,59%): **129 `best_match` + 129 `ecmwf_ifs`**, minimo 60 m, massimo 90.720 m. Sono estremi plausibili (nebbia fitta) segnalati `WARN`, non rimossi.
- `freezing_level_height` e `lifted_index`: 44.064 valori numerici in `best_match` (2 campi × 22.032) e 44.064 celle nulle in `ecmwf_ifs` (P1).

### P5 — Forecast: unità non dichiarate nel file a punti

- `meteorisk-points.json` non contiene alcuna chiave `units` (né `metadata.json`); le unità sono una convenzione implicita (Open-Meteo: degC, mm, km/h, hPa, %). Il motore verifica i range secondo questa convenzione e segnala `WARN units.declared_in_artifact`. I prodotti derivati (`hourly_extended`, `simple_hourly`, `weekly.fields.*.unit`) e le centraline (`units`) dichiarano invece le unità e passano il controllo.

### P6 — Centraline MeteoHub: 4.920 stazioni, età, duplicati e dew point estremi da RH 1%

- 4.920 stazioni, 25 reti, 0 ID duplicati, 0 coordinate fuori bbox; 22 stazioni escluse senza dati, 1 rete sconosciuta, 128 valori fuori range, 10.401 valori troppo vecchi (contatori del produttore).
- `obs_time`: 4.920/4.920 validi; età **min 20, p50 40, p90 55, max 160 min**; **348 stazioni** con osservazione >60 min, 51 >120 min, **0** oltre `max_age_minutes=180`; 0 nel futuro. La finestra del produttore (180 min) è rispettata.
- **1 posizione duplicata** a 4 decimali: `dpcn-lombardia:44.96139,10.95500` e `simnpr:44.96139,10.95500` (entrambe "Bondanello", reti diverse). È un `WARN`: può essere condivisione fisica del sito, non un ID duplicato. `validate_document` controlla l'ID, non la posizione fra reti.
- **2 dew point estremi** (< -40 °C) fra 2.327 valori: `mnw:37.69800,13.00600` "scl461" **-45,1 °C** (T 8,4 °C, RH 1%) e `mnw:45.54600,11.32500` "vnt103" **-47,2 °C** (T 5,0 °C, RH 1%; serie dew oraria -48,3/-47,7/-47,2). Il dew point è derivato con Magnus da T/RH: il valore è coerente con RH=1%, il dato sospetto a monte è l'RH all'1%. `WARN`, non rimosso.
- QC già attivi nel produttore (contatori dal file): `temp_points_qc_rejected=16`, `rh_points_qc_rejected=53`, `dew_points_qc_rejected=5`, `rain/wind_points_qc_rejected=0`.
- **23 stazioni** (rete `dpcn-puglia`) pubblicano `gust_est_1h_ms`/`gust_est_3h_ms` (raffica stimata, limite inferiore) in campi separati da `gust_max_*`: marcati come fallback dichiarato attivo.

### P7 — Satellite: AFA con 25/25 frame identici, 0 pixel attivi, `served_iso` nullo

- Manifest: 7 sorgenti × 25 slot da `2026-12-29T20-15-00Z` a `2026-12-29T22-15-00Z`, passo 5 min, tutte allineate su `manifest.slot`; `generated_at=2026-12-29T22:33:26Z` (età 6,57 min), slot 22:15 (età 25 min). I 6 gruppi EUMETSAT coprono 150 frame; AFA 25.
- `afa_meta`: **25/25 frame** con `active_pixels=0`, `has_signal=false`, `served_iso=null`, **un solo sha256 distinto**, 2.368 byte ciascuno. Il motore marca `WARN afa.no_signal_identical_frames`: dal solo manifest non è distinguibile «nessun fulmine nella finestra» da «risposta WMS vuota». Il nome del workflow dice «6 sorgenti», il manifest ne espone 7 (6 EUMETSAT + AFA): discrepanza di etichetta, non di struttura.
- Il motore non valuta il contenuto delle immagini WebP (non presenti su main).

### P8 — Fenomeni: file fermi da 3h36m ma workflow regolarmente eseguito (no-op guard)

- `data/phenomena/events.json` e `badges.json`: `generated_at=2026-12-29T19:03:44Z` (età 216,27 min), `badges.radar_timestamp=2026-12-29T18:50:00Z`, mentre il radar più recente è `22:25:00Z`; eventi 0, badge 0.
- Via API GitHub: `phenomena-verify` run **#5051**, `workflow_dispatch`, `status=completed`, `conclusion=success`, 22:23:13Z→22:23:43Z; run precedenti #5050 (22:03Z) e #5049 (21:43Z) pure `success`. Il workflow gira ogni 20 min e non riscrive i file se il contenuto sostanziale non cambia (no-op guard in `phenomena/engine.py`).
- Conseguenza: `generated_at`/`radar_timestamp` **non sono un heartbeat**; il motore imposta `freshness.primary=N/A` + INFO, non `STALE`. Un eventuale guasto del workflow non sarebbe distinguibile dal solo file.

### P9 — Fallback e last-known-good: cosa è dichiarato e cosa no

- **Dichiarati e rilevati dal motore**:
  - `radar_engine_dpc`: `latest.warnings` = `["phase2: no candidates", "volume publish skipped: no CAPPI in this run (ultimo volume valido conservato, non sovrascritto)"]`; `fallback.active=true`.
  - `radar_derived_products`: `rain_intense.fetch_source="fetch_frames_fallback"`; `snow_est.sources.temperature.semantics_confirmed=false` (TEMP DPC ~2 km, semantica non confermata, `INFO`).
  - `stations_meteohub`: 23 stazioni con raffica stimata (campi separati).
  - `hydro`: `stale=false`, `stale_reason=null`; il fallback (`stale=true`, `zones=[]`) è dichiarato nel produttore.
  - `nowcast`: `available=true`, `null_reason=null`; `motion_null_reason="no_neighbor_motion"` con 186 pixel non riempiti (`INFO`).
  - `climate`: `tnh_monthly` e `pt_monthly` hanno `source_status="partial_latest_months_missing_in_source"` (dichiarato); AO/NAO `profile_10hpa.value=null` con `null_reason="psl_r1_dailyavgs_stale_since_2026-03-17"`.
- **Non dichiarati (solo età)**: forecast, centraline, neve METAR, mare, marine_map, radar engine (oltre al warning testuale). In caso di fetch fallito il file precedente resta su `main` con il vecchio `generated_at`: il motore, se l'età supera `max_age_min`, lo marca `STALE` e aggiunge `fallback.markers=["STALE: possibile last-known-good non aggiornato; il file non espone un flag di fallback"]`. Nel caso reale del mare: run **#5** del 2026-12-29T19:43:23Z `failure` allo step 6 «Test builder e contratto dati mare» (commit saltato), run **#6** 19:47:46Z `success`, file generato 19:48:03Z. Il file valido precedente non è stato sovrascritto; oggi l'età è 171,95 min < 420 min, quindi `OK`.
- **Registro predizioni severe**: 31.344 righe JSONL valide (0 righe rotte, 0 `ts` mancanti, ordine crescente), primo `ts` 2026-11-29T22:40:42Z, ultimo 2026-12-28T10:17:48Z (36,4 h prima della valutazione), arco 28,5 giorni. Il registro è append-only e popolato solo in presenza di celle/strutture; l'età dell'ultimo record è `INFO`, non `STALE`.

### P10 — Mare, nowcast, accumulo, radar, clima, sinottica, criticità: misure a supporto degli `OK`

- **Mare** (`marine.json`, `marine_summary.json`, `marine_points.json`): 64 punti, 12 zone, 168 ore (2026-12-28T23:00Z→2027-01-04T22:00Z), **0 celle nulle** su 64×11×168 = 118.272; `offset_km` max 9,64 km (gate 15 km); `hs` max 5,26 m, `sst` 9,8–17,3 °C, `sl` −0,91…+0,23 m; 42 episodi = 42 eventi = somma `n_events` delle 12 zone. Layer WMS: 5 (`ww3_hs`, `ww3_t01`, 3 `shyfem_*_wl`), `ww3` 96 passi × 2, `shyfem` 73 passi × 3; `marine_layers.total_steps=162`; tutti i gruppi e i forcing `ready`.
- **Nowcast**: `nowcast.json` 18 lead, ufficiali 15/30/60, `source_slot=22:25Z`, `generated_at=22:34:27Z`; `nowcast_reliability_live.json` `cases=1105`, `days=7`; `nowcast_verification.json` `status=ok`, `cases_total=49` nella finestra corrente.
- **Accumulo SRT1**: `fetch.requested_slot == actual_slot == 22:25Z`, `fallback_steps=0`, griglia 1200×1400, validazione vs centraline `n=198`.
- **Neve stimata**: `precip_pixels=206`, `snow_pixels=67`, `mixed_pixels=0`, `total_pixels=1.504.776`, `precip_missing_aux_pixels=137`, area neve 150,75 km² (pixel 2,25 km²), `Tw` tra −8,65 e +5,35 °C sui pixel con precipitazione.
- **Radar**: `latest.json` `generated_at=22:37:03Z`, `radar_timestamp=22:25:00Z`, `data_latency_minutes=12,1` (coerente entro 0,25 min), 18 frame, 5 celle, 5 storm object, 0 track, 0 strutture, `rotation_measurable=false` con motivo `no_radial_velocity_in_dpc_2d_mosaic`; `tracks.json` e `storm_tracks.json` coerenti; `storms.geojson`/`storm_objects.geojson` FeatureCollection valide. `radar_availability.json`: 30 siti, 24 `partial`, 6 `unavailable`, 0 `ok`; campi nulli tutti con `null_reason`.
- **Criticità DPC**: `valid_date=2026-12-29` = oggi `Europe/Rome` alle 22:40Z, `stale=false`, 187 zone, `available_dates` include la data.
- **Clima**: `teleconnections.json` 24 serie, 50.740 punti, tutte ordinate e finite; AO CDAS 28.119 punti, NAO CDAS 28.118; ultima osservazione 2026-12-27 (70,67 h, limite 96 h). Verifica live della fonte CPC eseguita in questa sessione (dopo lo snapshot): le code dei CSV `norm.daily.ao.cdas.z1000...` e `...nao.cdas.z500...` terminano il 2026-12-27 con 2,745203989272975 e 1,501749270880933, identici ai file. Lo scarto di 2 giorni è della fonte, non dello script.
- **Sinottica**: `generated_at=20:13:41Z`, `valid_time=21:00Z`, `run_reference_time=12:00Z`, 7 feature (block + raw_field), 0 coordinate invalide su 600 controllate; `horizon_exhausted=true`, `fields_missing=[]`.
- **Neve METAR**: 99 stazioni totali, 58 fresche (max 90 min), 0 neve, 0 scartate QC; `stations=[]`, `qc_rejected=[]` coerenti.
- **Riferimento**: `nowcast_reliability.json` `measured_on=2026-11-25`, 24 casi, 12 giorni; `collimation.json` 2026-11-10, 3 frame, 85.569 coppie; `validation/extended_summary.json` 2026-09-09 (25 casi, 434 frame, 4 regioni, 2 stagioni); `syn_webp/index.json` 2026-11-18 (6 frame, `experimental=true`, `validation=NONE`, `publication_status=development_only`); `MEASUREMENTS.json` 6 record, 551.670 byte, 201 fronti.

---

## 3. Controlli qualità già esistenti (misurati nel codice) e gap coperti

| Ambito | Già presente | Gap che il motore copre |
| :--- | :--- | :--- |
| Forecast Open-Meteo | `validate_dataset.py`: presenza file, metadati, driver ECMWF, day0/time_base, ID contigui, bbox ampia [30,70]×[−40,40], 72/3 valori, tipi dei non nulli, 107 province, punti nei poligoni, worst-point, estensione (unità, passi, range, null con `null_reason`); `validation.json` 4.944 PASS | Serie interamente nulle non rilevate (753.285 celle, 34 serie); RH a 700/850 hPa >100%; `gust < wind`; unità non dichiarate nel file a punti; nessun flag last-known-good. |
| Centraline MeteoHub | `fetch_stations.py`: `LIMITS` e scarto fuori range, gate temperatura (`temp_qc.py`: rate 6 °C/h + salto 3 °C), range RH/dew/wind/rain, `null_reason` obbligatorio, dedup per rete, ID/obs_time, unità, `validate_document` (min 500 stazioni, max 7,5 MB, `gust_est` separato e gate), `validate_index` riga per riga; `publish_stations.py` ripristina/committa solo i due file | Posizioni duplicate fra reti (1 coppia), dew point estremi da RH 1% (2), età osservazioni >60 min (348) non aggregate in un report unico; manca un flag last-known-good. |
| Radar DPC | `preprocess.qc_product`/`qc_bundle` (pixel validi, fuori dominio, zeri, echo, stale, disallineamenti), `align_domain_masks`, `output.validate_outputs` (schema, lifecycle, system_type, HRD, strutture, SOI, `rotation_measurable=false`), retry/polling in `fetch.py`/`source_dpc.py`, fallback slot dichiarato | QC centralizzato di freschezza/coerenza fra i 6 file; conteggio dei fallback da `warnings`; i raster GeoTIFF non sono su main (restano al produttore). |
| Nowcast | `available`/`null_reason`, lead ufficiali, `nowcast_reliability_live`, verifica operativa separata | Controllo di allineamento slot/età/lead e coerenza casi; limiti esposti come INFO. |
| Mare | `fetch_marine.validate_payload` (HTTP, 64 risposte, asse comune, ≥95% non nulli, offset ≤15 km), `build_marine_points.validate_payload` (contratto, classi Douglas, NaN, giorni), test workflow; `fetch_marine.py` timeout 90 s **senza retry** | Controlli fisici/unità/completezza, freschezza 7 h, marker `STALE` come last-known-good; nessun retry sul fetch mare (limite dichiarato). |
| Satellite | `satellite_engine.fetch_png` 4 tentativi, timeout 60 s, backoff 5 s×2+jitter; AFA 1 GET; branch orphan, skip slot esistenti; push con lease | Valutazione del manifest (7×25 slot, allineamento, età) e flag AFA identico/senza segnale; nessun QC immagini. |
| Criticità DPC | `_get` 3 tentativi/timeout 45 s, `stale`/`stale_reason`, `--if-stale`, zone vuote se stale | Confronto `valid_date` con oggi `Europe/Rome` e marker di fallback. |
| Teleconnessioni / AO-NAO | Sentinelle −99.9 escluse, `null_reason`, `status`, test di build, cache CSV 6 h, gate nel workflow; `not_implemented` per NAM 10 hPa | Controllo ordinamento/finitezza/completezza di tutte le serie, lag ultima osservazione, marker serie parziali. |
| Fenomeni | No-op guard, radar degradato ⇒ badge vuoti, tier SUSPECT/CORROBORATED | Nessun `STALE` fuorviante; dichiarazione esplicita che manca un heartbeat. |
| Sinottica / Syn WebP | `build_syn_webp.validate_set` (6 WebP, sha256, byte, dimensioni, provenienza .om, CC BY 4.0, nessun blocco disegnato) | Controllo coordinate/griglia/validità del JSON sinottico e flag `experimental/NONE` degli artefatti di riferimento. |
| Altri | `hydro`, `weekly.validate_payload`, `risk` ecc. hanno gate propri | Audit unico, stato per sorgente e riproducibilità. |

---

## 4. Metodologia

1. **Snapshot**: scaricato `main` via tarball GitHub al commit `cbf966b` (1.321 file); il manifest satellite è stato letto dal branch `satellite-cache` (commit `161aa01a53ba`) e passato con `--satellite-manifest`.
2. **Definizione delle regole**: 19 `SourceSpec` in `scripts/quality/catalog.py`; ogni soglia fisica e ogni `max_age_min` sono scelte ingegneristiche dichiarate accanto al campo (nessuna soglia presentata come scientifica).
3. **Esecuzione**: `python -m scripts.quality.audit --root . --now 2026-12-29T22:40:00Z --satellite-manifest … --snapshot-commit cbf966b… --out docs/DATA_SOURCE_STATUS.json`. Il motore legge i file, non la rete (la verifica CPC live è un controllo separato documentato in P10).
4. **Test**: `pytest scripts/tests/test_quality_engine.py -q --capture=sys` → **19 passed**; `py_compile` su 8 file di `scripts/quality/`; `yaml.safe_load` su 26 workflow; audit reale → 19 sorgenti, 265 check, 0 FAIL.
5. **Nessuna correzione dei dati**: i problemi trovati sono segnalati in `DATA_SOURCE_STATUS.json`; nessun file dati è stato modificato.

### 4.1 Riproduzione

```bash
# test
python -m pytest scripts/tests/test_quality_engine.py -q --capture=sys

# audit (senza satellite: satellite_engine = NOT_COLLECTED)
python -m scripts.quality.audit --root . --out docs/DATA_SOURCE_STATUS.json

# audit con satellite e istante dello snapshot
python -m scripts.quality.audit --root . --now 2026-12-29T22:40:00Z \
  --satellite-manifest satellite/manifest.json --satellite-ref 161aa01a53ba \
  --snapshot-commit cbf966bac0c42081fc32c76fd7ac628446e21915 \
  --out docs/DATA_SOURCE_STATUS.json

# controlli di supporto
python -m py_compile scripts/quality/*.py
python -c "import yaml,glob; [yaml.safe_load(open(p,encoding='utf-8')) for p in glob.glob('.github/workflows/*.yml')]"
```

---

## 5. Fonti dei dati

| Sorgente | Origine | Licenza / note |
| :--- | :--- | :--- |
| Forecast a punti e derivati | Open-Meteo (`best_match`, `ecmwf_ifs`) | CC BY 4.0, attribuzione in `metadata.json` |
| Centraline | MeteoHub / Agenzia ItaliaMeteo – CINECA | CC BY 4.0, attribuzione per rete in `stations/latest.json` |
| Neve METAR | NOAA/NWS via Iowa Environmental Mesonet (IT__ASOS) | pubblico dominio dichiarato dal produttore |
| Radar | Radar-DPC (VMI, VIL, ETM, CAPPI, SRI, SRT1, TEMP, HRD), OPERA CIRRUS/VRADH | DPC CC BY-SA 4.0 per SRT1 (nel file); OPERA CC BY 4.0; licenze nei singoli JSON |
| Satellite | EUMETSAT via EUMETView, AFA (MTG FD LI AFA) | CC BY 4.0, fonte nel manifest |
| Mare | Open-Meteo Marine; MeteoHub WMS (WW3 MEDITA, SHYFEM) | CC BY 4.0 |
| Criticità | DPC — Bollettini di criticità idrogeologica/idraulica | CC BY 4.0 |
| Clima | NOAA CPC, NOAA NCEI ERSSTv5, NOAA CSL/SSWC | pubblico dominio / CC BY (SSW, citato) |
| Fenomeni | derivati radar + MLI EUMETSAT via WMS | CC BY 4.0 |
| Sinottica / Syn WebP | Open-Meteo `.om` | CC BY 4.0, sperimentale |

---

## 6. Limitazioni dell'audit

- **Solo artefatti pubblicati**: niente pixel GeoTIFF/WebP, niente stato in memoria dei run; il QC dei raster resta nel produttore. Il satellite è valutato dal manifest.
- **Nessun blocco a monte**: i problemi P1–P4 sono `WARN`, non impediscono la pubblicazione; l'eventuale gate(`--strict`) non è collegato ai workflow produttori.
- **Fenomeni senza heartbeat**: P8 non è risolvibile dal solo file; servono i log Actions (verificati manualmente in questo audit, non dal motore).
- **Soglie ingegneristiche**: range e `max_age_min` sono scelte dichiarate, non validate statisticamente; `WARN` non equivale a dato errato.
- **Unità forecast non dichiarate**: P5 è un limite del formato attuale; il motore assume la convenzione Open-Meteo.
- **Copertura parziale**: 47 file referenziati; altri file di stato/validazione (es. `data/state/api_usage.json`, `data/validation/*` non elencati) non sono ancora sorgenti del catalogo.
- **Nessuna validazione scientifica**: questo audit non valida SOI, MESH, nowcast o indici (interventi 3–5 del disciplinare).
