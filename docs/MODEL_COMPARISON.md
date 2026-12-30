# MODEL_COMPARISON.md — Confronto simultaneo dei modelli (Intervento 7, §7)

**Mandato:** settimo intervento del *Disciplinare tecnico-scientifico degli
interventi prioritari* — §0 (vincoli), **§7 Confronto simultaneo dei modelli**
(7.1 funzionalità, 7.2 condizioni di confronto, 7.3 modalità A/B/C/D, 7.4
interpretazione), §13 (priorità alta n. 9), §14–§16.
«MeteoRisk Italia Next» = **MeteoRisk Light** (questo repo).

**Snapshot valutato:** `main` **`ed2ffde31dc57d5c0af1f1205d339536d67277ce`**
(2026-12-30T01:21:03Z, tree `79d952edc4e1cd4800fc5ac9327f1d9790ef9933`,
1.363 file; tarball 55.381.007 B, sha256 `f62fa16a6462ff00…`). Client
**1.3.2.27** (BUILD 290, 2026-12-29), `mri-light-1.3.2.27.html` sha256
`556d496deb4f8b065701e53d305404d7c28cb0b5be97c3e84f613b4f212c490f`.

**Dati misurati:**
- dataset puntuale live `data/latest/meteorisk-points.json` (generated_at
  **2026-12-30T01:06:52Z**, `day0` 2026-12-30; 306 punti, 107 province, 2
  modelli, 72 ore × 52 campi orari, 3 giorni × 6 campi giornalieri);
- snapshot live FM2 `docs/MODEL_COMPARISON_FM2_LIVE.json` (fetched_at
  **2026-12-30T01:32:32Z**, sha256 `f671d03517233ffb…`): manifest
  `latest.json` dei 7 domini e indici `fm2-rendered` delle 4 regioni
  (`italia`, `europa`, `north`, `domain`, generati 01:24:57–01:28:58Z);
- costanti reali lette via AST da `scripts/forecast_v2/forecast_v2_engine.py`,
  `scripts/forecast_v2/native_icon.py`, `scripts/forecast_v2/render_fm_webp.py`,
  `scripts/common.py`, `scripts/forecast_v2/color_scales.json` e HTML attivo.

**Audit macchina-leggibile:** `docs/MODEL_COMPARISON.json` (schema
`meteorisk.model_comparison/1`, 176.886 B, 7.094 righe, sha256
`161272b8497a5f0d14dfae385e6d2e222d9487a64134e6295530a0febab41132`,
deterministico: due esecuzioni byte-identiche) prodotto da
`scripts/quality/model_comparison.py` e testato da
`scripts/tests/test_model_comparison.py`.

**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, workflow, `data/**`,
`TODO_1.3.md`. Le modalità UI sono proposte (§8); questo intervento misura,
documenta e fornisce lo strumento di audit.

---

## 1. Stato iniziale: cosa esiste oggi (misurato)

### 1.1 Previsione puntuale (scheda dettagli)

- `#weather-model-select` ha **5 opzioni**: `dual_best_ecmwf` (selezionata di
  default, `selectedWeatherModel = 'dual_best_ecmwf'`), `best_match`,
  `ecmwf_ifs`, `gfs_seamless`, `italia_meteo_arpae_icon_2i`. Il contenitore
  `#weather-model-wrapper` è `display:none` di default: il selettore è
  visibile **solo con Sviluppo ON** (commento a riga 3756 e stile misurato).
- Il **dataset** pubblica solo 2 modelli (`best_match`, `ecmwf_ifs`; da
  `metadata.json → models_covered`) più il derivato client `dual_best_ecmwf`
  (`applyDatasetModelCoverage`). `gfs_seamless` e `italia_meteo_arpae_icon_2i`
  **non sono nel dataset**: restano solo API dirette (dichiarato in
  `#status-msg`, riga 54609).
- **Dual-model** (`dual_best_ecmwf`): `mergeModelAnalyses` fa un merge
  *risk-preserving* dei due modelli (`pick`: massimo per pioggia, vento,
  raffiche, CAPE, probabilità; pressione più lontana da 1013; codice
  temporalesco preferito) e per il livello di rischio calcola i livelli **per
  modello** e prende il **massimo** (`computeZoneRiskSummary` →
  `_modelAggA`/`_modelAggB`). Non è una vista affiancata: dove ECMWF è vuoto
  resta `best_match` (dichiarato a riga 47511).
- **Copertura ECMWF**: funzione `ecmwfHourlyCoverage(points)` (riga 47917) +
  `tdsCoverageBoxText()` (riga 47498). Campi calcolati: `fields_total`,
  `fields_full`, `fields_partial`, `fields_null`, `fields_covered`,
  `cells_total`, `cells_null`, `null_pct`, `missing_fields`.
- **Testo statico** sulla copertura: righe 4009 (Fonti) e 47914 (commento)
  dichiarano «19/52 coperti, 63,9% celle nulle». Lo storico nel changelog
  contiene anche 63,9% (riga 5764) e 65,2% (riga 5767, voce storica).
  **Misura live di questo snapshot: 19/52 campi coperti, 63,7% celle nulle
  (730.230/1.145.664)**: i campi coincidono (19/52), la percentuale statica
  differisce di **0,2 punti** (63,9% contro 63,7%). L'HTML non è stato toccato;
  la funzione live calcola il valore corretto.
- `#chart-model-select`: 3 opzioni (`locale`, `ecmwf`, `gfs`) — **un solo
  modello per volta** nel grafico orario.
- `#indici-model-select`: `best_match` / `ecmwf_ifs` (indici sperimentali,
  ECMWF con livelli di pressione non coperti → `n.d.` con motivo).

### 1.2 Pannello «Comparazione Modelli (3 Giorni) — ECMWF vs GFS»

- Presente in `model-compare-section` (HTML righe 4312–4344), titolo
  `Comparazione Modelli (3 Giorni)`, sottotitolo `ECMWF vs GFS`.
- Modalità: `daily` (tabella Giorno × Modello con T. Max/Min, Pioggia, Vento)
  e `hourly` (tabella Ora × ECMWF / GFS, 24 ore del giorno scelto).
- Variabili richieste: giornaliere
  `temperature_2m_max, temperature_2m_min, precipitation_sum, windspeed_10m_max, weathercode`;
  orarie
  `temperature_2m, precipitation, precipitation_probability, windspeed_10m, weathercode`;
  `MODEL_COMPARE_DAYS = 3`.
- Modelli: `ecmwf_ifs` e `gfs_seamless` (da `modelCompareUrl` e
  `modelCompareDatasetModel`). Gerarchia: prima il dataset
  (`modelCompareDatasetModel('ecmwf_ifs')` → dati locali, 0 richieste), poi
  l'API `https://api.open-meteo.com/v1/forecast` per ciò che manca. Poiché
  `gfs_seamless` **non è in `models_covered`**, GFS arriva **sempre
  dall'API** (richiesta di rete dichiarata nel pannello; gestione 429 con
  backoff).
- Aggiornamento **manuale** (`refreshModelComparison`, pulsante «Aggiorna»),
  cache in memoria; **nessun TTL** verificato nel codice
  (`cache_ttl_seconds_check_present: false`). È una **tabella puntuale**, non
  una mappa; `best_match` non compare in questo pannello.

### 1.3 Mappe previsionali FM2

- **7 domini** (`FM_DOMAINS` = `V2_DOMAINS`):
  `dwd_icon_eu`, `dwd_icon_d2`, `ecmwf_ifs025`, `ncep_gfs025`,
  `ncep_gfs013`, `dwd_icon`, `meteofrance_arpege_world025`.
- Selettori **singoli** (nessun `multiple`): `#fm-domain-select`,
  `#fm-variable-select`, `#fm-region-select`, `#fm-run-select`. 11 regioni UI
  in `FM_REGIONS` (`domain`, `north`, `europe`, `med`, `italy`, `namerica`,
  `samerica`, `africa`, `asia`, `oceania`, `arctic`); 4 regioni renderizzate
  (`italia`, `europa`, `north`, `domain`); 28 variabili curate
  (`FM_CURATED_VARS`), 60 etichette in `FM_VAR_LABELS`, 27 scale in
  `FM_COLOR_SCALE_OVERRIDES`; 1 variabile nascosta per dominio
  (`ncep_gfs025: ['precipitation_cum']`).
- Nel blocco FM2 (dal marker `MAPPE PREVISIONALI` a `ZONE A RISCHIO`) le
  occorrenze dei termini di confronto sono: `affianc` 0, `side-by-side` 0,
  `fmCompare` 0, `fmDiff` 0, `fmSecond` 0, `diffMap` 0, `secondo dominio` 0;
  `confront` 2 (entrambe estranee: confronto di proiezione e rivalidazione
  stale). **Nessuna mappa affiancata né mappa differenza.**

### 1.4 Modulo Ensemble (Open-Meteo, client-side)

- Accordion `#ens-body hidden`, `ensState.open = false`: **nessuna fetch a
  modulo chiuso** (`if (!ensState.open) return;`), cache solo in memoria di
  sessione, `ENS_TIMEOUT_MS = 40000` (40 s; il report storico 1.0.0.15
  dichiarava 25 s: valore del codice attuale misurato).
- Endpoint `https://ensemble-api.open-meteo.com/v1/ensemble`, **7 modelli**
  (`ENS_MODELS`): `ecmwf_ifs025` (3/7/15 gg), `ecmwf_aifs025` (3/7/15),
  `icon_eu_eps` (1/3/5), `icon_global_eps` (3/5/7), `ncep_gefs025` (3/7/10),
  `ncep_gefs05` (7/15/35), `ukmo_global_ensemble_20km` (3/5/7).
- **18 variabili** in `ENS_VARS`: 14 dirette + 4 derivate locali
  (`freezing_level`, `theta_e_850`, `cum_precipitation`, `t850_t500_precip`).
  Whitelist per modello (`ENS_MODEL_VARS`, voci disponibili nel selettore):

| Modello ensemble | Voci disponibili | Note |
| :--- | ---: | :--- |
| `ecmwf_ifs025` (ECMWF IFS ENS 0.25°) | 18 | 14 dirette + 4 derivate |
| `ecmwf_aifs025` (ECMWF AIFS 0.25°) | 15 | senza raffiche, CAPE, neve al suolo |
| `icon_eu_eps` (ICON-EU-EPS) | 8 | campi di superficie |
| `icon_global_eps` (ICON-EPS globale) | 6 | campi di superficie |
| `ncep_gefs025` (GEFS 0.25°) | 9 | superficie |
| `ncep_gefs05` (GEFS 0.5°) | 18 | 14 dirette + 4 derivate |
| `ukmo_global_ensemble_20km` (MOGREPS-G) | 8 | campi di superficie |

- Grafici: spaghetti dei membri + media (serie `mean` dall'API) + fascia
  p25–p75; statistiche dai membri `min`, `max`, `p25`, `p75`
  (`ensStatsFrom`); rilevamento dinamico dei membri
  (`^<api>_member(\d+)$`); run operativa deterministica sovrapposta
  (`ENS_DET_MODELS`, 7 voci → API `ecmwf_ifs025`, `ecmwf_aifs025`, `icon_eu`,
  `icon_global`, `gfs_seamless` (per entrambi i GEFS), `ukmo_seamless`); per
  GFS la run operativa viene dal `best_match` del dataset se la località è nel
  dataset (`ENS_DET_DATASET_MAP`), dichiarato come «run operativa: Best Match
  dal dataset».
- **Solo punto** (`ensResolveLocation`), una località alla volta; **nessun
  ensemble su mappa**; nessuna probabilità calibrata dichiarata; le barre
  usano la frequenza dei membri sopra soglia (`ENS_RAIN_THRESHOLD_MM = 0.1`).
  I conteggi dei membri (50 IFS/AIFS, 39 ICON-EU/globale, 30 GEFS, 17
  MOGREPS-G) sono quelli dichiarati e misurati il 2026-09-08 nel report
  1.0.0.15: in questo audit **non** sono stati ri-verificati via rete.

---

## 2. Inventario dei modelli nei dati (misurato)

### 2.1 Dataset puntuale

| Voce | Valore misurato |
| :--- | :--- |
| Modelli | `best_match`, `ecmwf_ifs` (+ derivato client `dual_best_ecmwf`) |
| Punti / province | 306 / 107 (1–7 punti per provincia) |
| Orizzonte | 72 ore (3 giorni) orarie + 3 giorni giornalieri |
| Campi orari | **52** per modello (chiavi array presenti in entrambi) |
| Campi giornalieri | **6** per modello |
| Ore estese | 96 h (72→167) × 5 campi (`t,p,pp,w,c`), 107 province, punto selezionato |
| Campi opzionali | 4 (`visibility`, `cloud_cover`, `snowfall_water_equivalent`, `total_column_integrated_water_vapour`), 306/306 località con dato per entrambi |
| Run | `run_key 1798567200` = **2026-12-29T18:00:00Z**, driver `ecmwf_ifs`, `update_strategy: coordinated` |
| Base temporale | `time_base 2026-12-30T00:00`, fuso `Europe/Rome` → in UTC le 72 h vanno da 2026-12-29T23:00Z a 2027-01-01T22:00Z |
| `simple_hourly.json` | solo `best_match`, 168 h, 5 campi (`t,p,pp,w,c`) |

### 2.2 FM2: 7 domini, sorgente `data_spatial`, griglia e variabili pubblicate

Le variabili pubblicate per dominio sono ricavate dalle costanti reali del
motore (`V2_RISK_VARS` 41 voci, `VAR_10HPA_DOMAINS`, `VAR_SWE_DOMAINS`,
`DOMAIN_PUBLISHED_VARS` esatte per `ncep_gfs025` e `ncep_gfs013`). I manifest
live confermano **7/7** `var_order` identici alla lista del motore.

| Dominio | Etichetta client | Sorgente `data_spatial` (S3) | Bbox (lat, lon) | Griglia sorgente | Passo km (lat / lon@45°N) | Var. pubblicate | Ref. live | `valid_times` / frame |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: |
| `dwd_icon_eu` | DWD ICON EU (0.0625) | `dwd_icon_eu_native` (nativo) | 34–62N, 15W–40E | 1377×657 @0.0625° | 6,957 / 4,920 | 35 | 2026-12-29T21:00Z | 31 / 31 |
| `dwd_icon_d2` | DWD ICON-D2 (2 km, 48 h) | `dwd_icon_d2_native` (nativo) | 43.18–58.08N, 3.94W–20.34E | 1215×746 @0.02° | 2,226 / 1,574 | 35 | 2026-12-30T00:00Z | 49 / 49 |
| `ecmwf_ifs025` | ECMWF IFS 0.25 | `ecmwf_ifs025` | 20–90N, 180W–180E | 1440×721 @0.25° | 27,830 / 19,679 | **41** | 2026-12-29T18:00Z | 49 / 49 |
| `ncep_gfs025` | NOAA GFS 0.25 | `ncep_gfs025` | 20–90N, 180W–180E | 1440×721 @0.25° | 27,830 / 19,679 | **22** | 2026-12-29T18:00Z | 209 / 209 |
| `ncep_gfs013` | NOAA GFS 0.117 (Europa) | `ncep_gfs013` | 34–62N, 15W–40E | 3072×1536 @0.1172° | 13,041 / 9,224 | **17** | 2026-12-29T18:00Z | 209 / 209 |
| `dwd_icon` | DWD ICON Global | `dwd_icon_global_native` (nativo) | 20–90N, 180W–180E | 2879×1441 @0.125° | 13,915 / 9,839 | 35 | 2026-12-29T18:00Z | 93 / 93 |
| `meteofrance_arpege_world025` | Meteo-France ARPEGE World | `meteofrance_arpege_world025` | 20–90N, 180W–180E | 1440×721 @0.25° | 27,830 / 19,679 | 35 | 2026-12-29T18:00Z | 67 / 67 |

- I 3 domini DWD usano i domini **nativi non strutturati** di Open-Meteo
  (`dwd_icon_global_native` 2.949.120 punti, `dwd_icon_eu_native` 768.608,
  `dwd_icon_d2_native` 542.040) riportati alla griglia regolare di output
  (`native_icon.py`, nearest-neighbor cKDTree; maschera D2).
- Tutti i manifest live sono `complete: true` con
  `frames == expected_frames`; le griglie live sono il crop del bbox
  (es. ECMWF/GFS025/ARPEGE 1440×281, ICON 2879×561, ICON-EU 881×449,
  D2 1215×746, GFS013 470×239).
- **Variabili comuni ai 7 domini: 1 sola** (`precipitation_cum`). Le 4
  variabili di superficie `temperature_2m`, `precipitation`, ecc. esistono in
  6/7 (mancano in `ncep_gfs025`, che ha solo livelli di pressione, CAPE,
  raffiche e 10 hPa: 22 voci); `ncep_gfs013` ha solo campi di superficie (17
  voci) e interseca `ncep_gfs025` in **1** variabile. I 5 domini senza
  allowlist esatta (`dwd_icon`, `dwd_icon_eu`, `dwd_icon_d2`, `ecmwf_ifs025`,
  `meteofrance_arpege_world025`) condividono 35 variabili fra loro; ECMWF ne
  ha 41 (6 voci 10 hPa in più).

### 2.3 Copertura reale FM2 renderizzata (`fm2-rendered`, indici live)

Regioni renderizzate e proiezioni:

| Regione | Bbox | Proiezione | Domini | `generated_at` |
| :--- | :--- | :--- | ---: | :--- |
| `italia` | 36.5–47.2N, 6.5–18.6E | Web Mercator (EPSG:3857) | 7 | 2026-12-30T01:28:57Z |
| `europa` | 30–75N, 70W–45E | Web Mercator | 7 | 2026-12-30T01:28:57Z |
| `north` | 20–90N, 180W–180E | **stereografica polare** (`polar_stereographic`, centro 90N/0E, `edge_lat 20`, disco 1000 px) | 4 globali | 2026-12-30T01:24:57Z |
| `domain` | bbox del dominio | Web Mercator | 3 regionali (EU, D2, GFS013) | 2026-12-30T01:28:58Z |

Variabili **realmente renderizzate** per dominio (indice `italia`; tra
parentesi le sintetiche `__*`; le altre regioni differiscono per le 3
anomalie in `europa`/`north`).

| Dominio | Renderizzate `italia` | Sintetiche | Mancanti rispetto al manifest | Extra |
| :--- | ---: | :--- | :--- | :--- |
| `dwd_icon` | 31 | `__pressure_geopot` | 4: `surface_pressure`, `wind_direction_10m/850/300hPa` | — |
| `dwd_icon_eu` | 31 | `__pressure_geopot` | 4 (stesse) | — |
| `dwd_icon_d2` | 31 | `__pressure_geopot` | 4 (stesse) | — |
| `ecmwf_ifs025` | 31 | `__pressure_geopot`, `__precip_snowlevel`, `__precip_snow_daily` | 10: le 4 + `rain`, `weather_code`, `freezing_level_height`, `wind_u/v_component_10hPa`, `wind_direction_10hPa` | — |
| `ncep_gfs025` | 17 | `__pressure_geopot` | 5: `wind_direction_850/300/10hPa`, `wind_u/v_component_10hPa` | — |
| `ncep_gfs013` | 16 | — | 1: `wind_direction_10m` | — |
| `meteofrance_arpege_world025` | 26 | `__pressure_geopot` | 9: le 4 + `snow_depth`, `rain`, `showers`, `weather_code`, `freezing_level_height` | — |

- In `europa` e `north` compaiono anche 3 variabili di anomalia
  (`temperature_850hPa_anomaly`, `geopotential_height_500hPa_anomaly`,
  `pressure_msl_anomaly`) per tutti i domini tranne `ncep_gfs013`; in
  `italia` non ci sono. I compositi `__precip_snowlevel`/`__precip_snow_daily`
  esistono solo per `ecmwf_ifs025`/`italia` (gate `COMPOSITE_DOMAINS`/
  `COMPOSITE_REGIONS`).
- **Nessuna variabile ha unità diverse fra domini o regioni** (0 casi su
  tutte le variabili renderizzate; 0 discrepanze con `color_scales.json`).
- Variabili comuni a tutti i 7 domini in `italia`: **solo
  `precipitation_cum`** (come nel motore). 25 variabili sono comuni a 6/7
  domini (tutte tranne `ncep_gfs025`), 2 a 5/7 (`showers`, `snow_depth`), 1 a
  4/7 (`freezing_level_height`), 2 a 3/7 (`rain`, `weather_code`), 3 a 2/7
  (10 hPa: `geopotential_height_10hPa`, `temperature_10hPa`,
  `wind_speed_10hPa`); `ncep_gfs025` e `ncep_gfs013` condividono 1 sola
  variabile. In `north` (4 domini globali) le variabili comuni renderizzate
  sono **16**; in `domain` (3 regionali) **16**.
- Run conservate in `fm2-rendered`: 3 run per dominio/regione (retention),
  tranne `dwd_icon_d2` con 1 sola run nello snapshot (run 00Z appena
  pubblicata); la run corrente di ogni dominio è completa al 100%.

### 2.4 Sorgenti Open-Meteo

- `data_spatial` S3: base `https://openmeteo.s3.amazonaws.com/data_spatial`,
  `v2_out data/fm2`; mappa dominio → sorgente in §2.2 (3 DWD nativi, 4 id
  diretti).
- API forecast punti (`https://api.open-meteo.com/v1/forecast`,
  `scripts/common.py`): `DUAL_MODELS = "best_match,ecmwf_ifs"`,
  `HOURLY_PARAMS` 52 campi (di cui 4 opzionali in coda), `DAILY_PARAMS` 6,
  `PUBLISH_DAYS = 3`, `FORECAST_DAYS = 7` richiesti, estensione
  `EXTENDED_START_HOUR = 72`, `EXTENDED_HOURS = 96`, 5 campi estesi,
  `TIMEZONE = Europe/Rome`.
- API ensemble (client, HTML): 7 modelli (`ecmwf_ifs025`, `ecmwf_aifs025`,
  `icon_eu_eps`, `icon_global_eps`, `ncep_gefs025`, `ncep_gefs05`,
  `ukmo_global_ensemble_20km`), run operative deterministiche mappate su 6
  API (`ecmwf_ifs025`, `ecmwf_aifs025`, `icon_eu`, `icon_global`,
  `gfs_seamless`, `ukmo_seamless`).

---

## 3. Copertura reale per modello (dataset puntuale)

Semantica identica a `ecmwfHourlyCoverage(points)` del client: `fields_total`
= chiavi array del primo punto per il modello; `fields_null` = campi con
tutte le celle nulle; `fields_partial` = campi con almeno una cella nulla;
`fields_covered = fields_total - fields_null`; `null_pct` =
`round(cells_null/cells_total*1000)/10`.

| Modello | Campi | Pieni | Parziali | Vuoti (100%) | Coperti | Celle totali | Celle nulle | % nulle |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `best_match` | 52 | 51 | 0 | 1 | 51 | 1.145.664 | 22.032 | 1,9% |
| `ecmwf_ifs` | 52 | 18 | 1 | **33** | **19** | 1.145.664 | 730.230 | **63,7%** |

- `best_match`: unico campo vuoto `k_index` (vuoto al 100% anche su ECMWF).
- `ecmwf_ifs`: **33 campi vuoti** = 20 vento (speed+dir a
  1000/975/950/925/900/850/800/700/600/500 hPa), 3 temperatura (850/700/500),
  2 umidità relativa (850/700), 2 dew point (850/700), 3 geopotenziale
  (850/700/500), `freezing_level_height`, `lifted_index`, `k_index`.
  Unico campo parziale: **`convective_inhibition`** con 3.174 celle nulle su
  22.032 (14,4%; 18.858 valori validi).
- Campi **coperti su entrambi** (19): `temperature_2m`, `relativehumidity_2m`,
  `dew_point_2m`, `pressure_msl`, `cape`, `precipitation_probability`,
  `windspeed_10m`, `winddirection_10m`, `windspeed_100m`,
  `winddirection_100m`, `windgusts_10m`, `weathercode`, `precipitation`,
  `showers`, `snowfall_water_equivalent`, `total_column_integrated_water_vapour`,
  `visibility`, `cloud_cover`, `convective_inhibition`.
- **Anomalia misurata**: `visibility` e `total_column_integrated_water_vapour`
  sono **identici cella per cella** nei due modelli (22.032/22.032 celle
  uguali; MAE 0). Con `cloud_cover` (5.392/22.032 identiche) e
  `snowfall_water_equivalent` (21.049/22.032, molte celle secche) sono
  parzialmente sovrapposti. I due campi opzionali identici **non sono una
  prova di accordo fra modelli** e nel confronto vanno letti come tali (la
  causa non è stata indagata: l'audit misura il fatto).
- Giornalieri: 6/6 campi coperti su entrambi i modelli (5.508 celle per
  modello, 0 nulle).
- Ore estese (`hourly_extended.json`): entrambi i modelli, 107 province,
  5 campi × 96 h = 10.272 celle per campo per modello, **0 nulle**; stesso
  `point_id` per i due modelli in 107/107 province (verificato).

---

## 4. Unità, nomi e conversioni (§7.2 «unità compatibili»)

- **FM2**: unità da `color_scales.json` (40 scale, `light.unit`) e indici
  `fm2-rendered`; per le direzioni (`wind_direction_*`, senza scala colore) e
  per le componenti u/v a 10 hPa l'unità è presa dalle costanti del motore
  (`WIND_DIRECTION_STEP` = gradi; `wind_u/v_component_10hPa` = m/s). Unità
  coerenti su tutte le regioni/domini renderizzati (0 variazioni).
- **Dataset puntuale**: unità dai default Open-Meteo (nessun
  `wind_speed_unit` in `fetch_source_batch` → **km/h** per tutte le velocità
  e raffiche) e da `EXTENDED_UNITS`/`HOURLY_OPTIONAL_UNITS` di `common.py`
  (m, %, mm, kg/m²).
- **Stessa grandezza**: 22 campi orari del dataset puntuale hanno un
  equivalente FM2; di questi **19 hanno la stessa unità** (nessuna
  conversione) e **3 richiedono la conversione km/h → m/s** (fattore
  0,27777778 = 1/3,6):

| Campo dataset puntuale | Variabile FM2 | Unità punto | Unità FM2 | Conversione |
| :--- | :--- | :--- | :--- | :--- |
| `windspeed_10m` | `wind_speed_10m` | km/h | m/s | × 1/3,6 |
| `windgusts_10m` | `wind_gusts_10m` | km/h | m/s | × 1/3,6 |
| `wind_speed_850hPa` | `wind_speed_850hPa` | km/h | m/s | × 1/3,6 |

- **Nomi diversi per la stessa grandezza** (5, oltre ai 2 vento sopra):
  `relativehumidity_2m` → `relative_humidity_2m`, `weathercode` →
  `weather_code`, `winddirection_10m` → `wind_direction_10m`.
- `snowfall_water_equivalent`: stessa unità fisica (mm di acqua equivalente),
  in FM2 l'etichetta è «mm (acqua equivalente)» → compatibile senza
  conversione.
- **Solo dataset puntuale (30 campi orari)**: `precipitation_probability`,
  `visibility`, `convective_inhibition`, `lifted_index`, `k_index`,
  `total_column_integrated_water_vapour`, `windspeed_100m`,
  `winddirection_100m`, `temperature/dew_point/relative_humidity/
  geopotential_height` a 700 hPa, 16 campi vento a 975/950/925/900/800/700/
  600/500/1000 hPa.
- **Solo FM2 (19 variabili)**: `rain`, `snow_depth`, `snow_fraction`,
  `precipitation_6h`, `snow_fraction_6h`, `precipitation_cum`,
  `surface_pressure`, 3 `cloud_cover_*` (low/mid/high),
  `geopotential_height_1000hPa`, 6 variabili 10 hPa, `wind_speed_300hPa`,
  `wind_direction_300hPa`.
- I 6 campi giornalieri del dataset puntuale (Tmax/Tmin, `precipitation_sum`,
  `windspeed_10m_max`, `precipitation_probability_max`, `weathercode`) non
  hanno un equivalente FM2 diretto (FM2 pubblica campi istantanei/accumuli
  6 h e compositi 24 h solo per ECMWF/Italia). Dei 5 campi estesi, 4 hanno
  equivalente FM2 (`t`→`temperature_2m`, `p`→`precipitation`,
  `w`→`windspeed_10m` con conversione, `c`→`weather_code`);
  `precipitation_probability` no.

---

## 5. Stessa area: bbox, griglie, proiezioni (§7.2 «stessa area geografica»)

Aree sferiche (R = 6371,0088 km) e intersezioni con il bbox Italia
(36,5–47,2N, 6,5–18,6E; area 1.190.703,2 km²):

| Dominio | Area bbox km² | Intersezione Italia km² | Copre l'Italia? | Nota |
| :--- | ---: | ---: | :--- | :--- |
| `dwd_icon_eu` | 12.614.572,4 | 1.190.703,2 | sì (100%) | — |
| `dwd_icon_d2` | 2.829.397,9 | 423.773,2 | **no: 35,59%** | copre solo da 43,18N in su (Italia settentrionale) |
| `ecmwf_ifs025` | 167.806.537,6 | 1.190.703,2 | sì | emisfero nord 20–90N |
| `ncep_gfs025` | 167.806.537,6 | 1.190.703,2 | sì | emisfero nord |
| `ncep_gfs013` | 12.614.572,4 | 1.190.703,2 | sì | Europa |
| `dwd_icon` | 167.806.537,6 | 1.190.703,2 | sì | emisfero nord |
| `meteofrance_arpege_world025` | 167.806.537,6 | 1.190.703,2 | sì | emisfero nord |

- **Area comune a tutti e 7 i domini** = bbox di `dwd_icon_d2`
  (43,18–58,08N, 3,94W–20,34E), 2.829.397,9 km²; intersezione con l'Italia
  **423.773,2 km² = 35,59%** del bbox Italia. Un confronto «stessa area» su
  tutti e 7 i domini è quindi possibile solo sull'Italia a nord di 43,18N
  (o accettando N/D a sud per D2).
- Passo di griglia (km): D2 2,226 lat / 1,574 lon@45N; ICON-EU 6,957/4,920;
  ICON Global 13,915/9,839; GFS 0.117 13,041/9,224; ECMWF/GFS 0.25/ARPEGE
  27,830/19,679. A 42N il passo lon cambia di poco (D2 1,655; ICON-EU 5,170;
  ECMWF 20,682).
- **Regione `italia` renderizzata**: il ritaglio reale è l'intersezione col
  bbox del dominio, quindi i bounds differiscono per arrotondamento di
  griglia (e per D2): ECMWF/ARPEGE [[36.5,6.5],[47.0,18.5]] (49×43),
  GFS025 49×43, DWD Global 97×86, ICON-EU 194×172 (fino a 47.1875/18.5625),
  GFS013 103×91, **D2 [[43.18,6.5],[47.2,18.6]] (606×202)**. Per una vista
  affiancata «stessa area» il riquadro comune è quello `italia` con D2
  limitato a nord di 43,18N (o il bbox D2).
- Proiezione: `italia`/`europa`/`domain` in Web Mercator EPSG:3857
  (proiezione implicita); `north` in stereografica polare (metadati
  `projection_meta`: centro 90N/0E, `edge_lat 20`, formula
  `rho = tan((90-lat)/2)/tan((90-edge_lat)/2)`). Per una mappa affiancata
  fra domini globali la regione `north` va usata solo con i 4 domini globali
  (i regionali non sono renderizzati lì).

---

## 6. Stessa ora di validità, run e lead time

- **Fusi**: dataset puntuale in `Europe/Rome` (array orari del `day0`); FM2 in
  **UTC** (`valid_times` con suffisso Z). A dicembre l'offset è +1 h: le 72 h
  del dataset (2026-12-30 00:00 locale) corrispondono a
  **2026-12-29T23:00Z → 2027-01-01T22:00Z**. Confrontare senza conversione
  sfasa di 1 h.
- **Run**: il dataset puntuale è agganciato al run **ECMWF IFS
  2026-12-29T18:00:00Z** (`run_init_ts 1798567200`, driver `ecmwf_ifs`;
  `best_match` scaricato nello stesso ciclo coordinato). Nello snapshot FM2 i
  `reference_time` sono: 18Z per `ecmwf_ifs025`, `ncep_gfs025`, `ncep_gfs013`,
  `dwd_icon`, `meteofrance_arpege_world025`; **21Z** per `dwd_icon_eu`;
  **00Z (30/12)** per `dwd_icon_d2`. Lo stesso `valid_time` ha quindi **lead
  time diversi** (es. 2026-12-30T00:00Z = +6 h per i domini 18Z, +0 h per
  D2): va dichiarato accanto a ogni pannello.
- **`valid_times` comuni ai 7 domini nello snapshot: 10** (da
  2026-12-30T00:00Z a 2026-12-31T03:00Z, passo 3 h) — limite del dominio più
  corto (`dwd_icon_eu`, 31 frame orari). Matrice dei `valid_times` comuni
  (n, stessa snapshot):

| | icon | eu | d2 | ecmwf | gfs025 | gfs013 | arpege |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **icon** | 93 | 31 | 49 | 41 | 93 | 93 | 67 |
| **eu** | 31 | 31 | 28 | 11 | 31 | 31 | 31 |
| **d2** | 49 | 28 | 49 | 17 | 49 | 49 | 45 |
| **ecmwf** | 41 | 11 | 17 | 49 | 49 | 49 | 35 |
| **gfs025** | 93 | 31 | 49 | 49 | 209 | 209 | 67 |
| **gfs013** | 93 | 31 | 49 | 49 | 209 | 209 | 67 |
| **arpege** | 67 | 31 | 45 | 35 | 67 | 67 | 67 |

- **Sovrapposizione fra le 72 h del dataset puntuale (in UTC) e i domini
  FM2**: `dwd_icon` 72, `ncep_gfs025` 72, `ncep_gfs013` 72, `dwd_icon_d2` 49,
  `meteofrance_arpege_world025` 53, `dwd_icon_eu` 29, **`ecmwf_ifs025` 24**
  (i frame FM2 ECMWF sono a passo 3 h: 00/03/…/21Z), tutti e 7 insieme 10.
  Il dataset puntuale è orario (72 valori); FM2 ECMWF non copre tutte le ore.

---

## 7. Confronto numerico best_match vs ecmwf_ifs (stesso punto, stessa ora, stesso campo)

Base: 306 punti × 72 h = **22.032 celle** per campo (18.858 per CIN) dove
entrambi i modelli sono non nulli; `diff = best_match − ecmwf_ifs`; unità del
dataset (temperatura °C, vento km/h, pioggia mm, pressione hPa, CAPE J/kg,
umidità %, visibilità m, PWAT kg/m²). `p95` = percentile nearest-rank su
|diff|. È una **fotografia** (2026-12-30T01:06Z, 3 giorni): non una
climatologia e non una verifica di correttezza.

### 7.1 Campi orari (celle appaiate)

| Campo | n | Media BM | Media ECMWF | Bias BM−EC | MAE | RMSE | p95 \|d\| | max \|d\| | r |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `temperature_2m` (°C) | 22.032 | 6,724 | 6,064 | **+0,661** | 1,296 | 1,899 | 3,8 | 16,9 | 0,953 |
| `dew_point_2m` (°C) | 22.032 | 3,232 | 3,166 | +0,066 | 1,413 | 2,022 | 4,2 | 16,3 | 0,948 |
| `relativehumidity_2m` (%) | 22.032 | 80,05 | 83,35 | −3,30 | 7,93 | 10,87 | 23,0 | 60,0 | 0,774 |
| `pressure_msl` (hPa) | 22.032 | 1015,00 | 1014,94 | +0,066 | 0,602 | 0,802 | 1,6 | 5,4 | 0,993 |
| `cape` (J/kg) | 22.032 | 5,50 | 13,55 | −8,05 | 11,47 | 33,98 | 60,0 | 490,0 | 0,469 |
| `precipitation` (mm/h) | 22.032 | 0,1515 | 0,1545 | −0,0031 | 0,1438 | 0,4472 | 0,8 | 7,8 | 0,643 |
| `precipitation_probability` (%) | 22.032 | 14,26 | 24,13 | **−9,86** | 12,33 | 23,72 | 61,0 | 100,0 | 0,779 |
| `cloud_cover` (%) | 22.032 | 68,55 | 67,94 | +0,61 | 18,68 | 29,92 | 70,0 | 100,0 | 0,677 |
| `showers` (mm/h) | 22.032 | 0,0151 | 0,0413 | −0,0262 | 0,0453 | 0,2237 | 0,2 | 5,6 | 0,221 |
| `snowfall_water_equivalent` (mm) | 22.032 | 0,0372 | 0,0347 | +0,0025 | 0,0304 | 0,2040 | 0,0 | 5,0 | 0,710 |
| `convective_inhibition` (J/kg) | 18.858 | 3,05 | 17,78 | **−14,73** | 18,06 | 33,85 | 76,0 | 342,0 | 0,069 |
| `windspeed_10m` (km/h) | 22.032 | 9,993 | 9,049 | +0,945 | 3,841 | 5,482 | 11,1 | 46,7 | 0,739 |
| `windspeed_100m` (km/h) | 22.032 | 18,084 | 16,449 | +1,635 | 6,077 | 8,792 | 18,1 | 87,8 | 0,818 |
| `windgusts_10m` (km/h) | 22.032 | 25,132 | 24,838 | +0,295 | 8,481 | 11,947 | 24,9 | 86,1 | 0,794 |
| `visibility` (m) | 22.032 | 17.898,86 | 17.898,86 | **0,000** | 0,000 | 0,000 | 0,0 | 0,0 | 1,000* |
| `total_column_integrated_water_vapour` (kg/m²) | 22.032 | 12,2509 | 12,2509 | **0,000** | 0,000 | 0,000 | 0,0 | 0,0 | 1,000* |

\* Serie **identiche** (22.032/22.032 celle): campi non informativi per il
confronto fra modelli (vedi §3).

Campi circolari e categoriali:

| Campo | n | Esito |
| :--- | ---: | :--- |
| `winddirection_10m` | 22.032 | MAE circolare 36,013°; p95 135°; max 180° |
| `winddirection_100m` | 22.032 | MAE circolare 30,976°; p95 125°; max 180° |
| `weathercode` (orario) | 22.032 | accordo esatto **33,23%** (7.321/22.032); coppie più frequenti (BM,ECMWF): (3,3) 3.162, (0,0) 1.873, (3,51) 1.426, (1,0) 905, (61,51) 819, (2,1) 721 |

Campi con ECMWF vuoto (33): nessun confronto numerico (elencati in §3;
`skipped` nel JSON). Tra questi `k_index` è vuoto anche su `best_match`.

### 7.2 Campi giornalieri (918 celle = 306 punti × 3 giorni)

| Campo | n | Media BM | Media ECMWF | Bias BM−EC | MAE | RMSE | p95 \|d\| | max \|d\| | r |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `temperature_2m_max` (°C) | 918 | 9,778 | 9,522 | +0,256 | 0,816 | 1,078 | 2,2 | 5,3 | 0,981 |
| `temperature_2m_min` (°C) | 918 | 3,731 | 2,696 | +1,035 | 1,833 | 2,620 | 5,3 | 16,3 | 0,919 |
| `precipitation_sum` (mm) | 918 | 3,634 | 3,709 | −0,075 | 2,114 | 4,323 | 9,8 | 29,5 | 0,822 |
| `windspeed_10m_max` (km/h) | 918 | 18,036 | 15,777 | +2,260 | 4,678 | 6,926 | 13,5 | 45,3 | 0,782 |
| `precipitation_probability_max` (%) | 918 | 39,94 | 59,82 | **−19,88** | 21,87 | 32,83 | 74,0 | 97,0 | 0,765 |
| `weathercode` (giornaliero) | 918 | — | — | — | — | — | — | — | accordo esatto **20,15%** (185/918) |

### 7.3 Coerenza interna e aggregazioni (stessa metrica)

- Somma delle 24 ore di `precipitation` oraria vs `precipitation_sum`
  giornaliero: `best_match` 918 giorni, max |diff| **0,02 mm**, 0 giorni
  oltre 0,11 mm; `ecmwf_ifs` 918 giorni, max |diff| **0,00 mm**, 0 oltre
  0,11 mm. Le due metriche sono coerenti nello stesso modello (arrotondamento
  a 0,1 mm).
- `showers` ≤ `precipitation`: 2 celle su 22.032 per ciascun modello con
  `showers > precipitation` di oltre 0,01 mm (massimo +0,1 mm): livello di
  arrotondamento.
- `precipitation_sum` giornaliero vs somma oraria: base per un confronto
  «stessa metrica, stessa aggregazione» fra i due modelli (bias −0,075 mm/3 g,
  MAE 2,11 mm, RMSE 4,32 mm su 3 giorni).

---

## 8. Le quattro modalità §7.3: cosa esiste, cosa manca, come si farebbe

### A. Mappa affiancata (due o più modelli contemporaneamente)

- **Oggi**: assente. FM2 mostra **un** dominio alla volta (selettori singoli,
  single-map); il pannello «ECMWF vs GFS» è una tabella puntuale. Il
  dual-model è un merge risk-preserving, non un'affiancata.
- **Dati disponibili**: WebP pre-renderizzati per dominio × regione ×
  variabile × run × valid_time su `fm2-rendered` (`index.json` per regione),
  con gli stessi nomi delle variabili e **unità coerenti** fra domini; 7
  domini in `italia`/`europa`, 4 globali in `north`, 3 regionali in `domain`.
  Variabili comuni: 1 su 7 in `italia`/`europa` (`precipitation_cum`), 25
  condivise da 6/7 domini (tranne GFS 0.25), 16 su 4 in `north`; alcune
  variabili del manifest non sono renderizzate (§2.3).
- **Come si farebbe (proposta non applicata)**: due riquadri Leaflet
  sincronizzati (stessa regione, stessa variabile, stessa run o stesso
  valid_time scelto dall'intersezione dei manifest), lettura dei WebP esistenti
  con `index.json` per dominio/regione; badge per riquadro con dominio,
  `reference_time` e lead time (i run differiscono: §6); unità già allineate;
  maschera/N/D dichiarato fuori copertura (D2 sotto 43.18N); nessuna nuova
  pipeline dati strettamente necessaria.
- **Limiti**: run non simultanee (18Z/21Z/00Z); solo 3 run conservate; solo
  regioni/variabili renderizzate; valid_times comuni ai 7 = 10 nello snapshot.

### B. Mappa differenza (differenza fra due modelli)

- **Oggi**: assente. I WebP sono raster colorati (non numerici): non si può
  sottrarre il colore. Nessuna funzione `fmDiff`/`fmCompare` nel blocco FM2.
- **Dati disponibili**: i campi numerici `.om` sui branch `fm2-<fornitore>`
  (7 domini, `var_order` 17–41) e le griglie dei manifest (`grid`, bbox);
  unità FM2 coerenti fra domini (nessuna conversione); le direzioni sono
  angoli (differenza circolare) e `weather_code` è categorico (non
  sottraibile).
- **Come si farebbe (proposta non applicata)**: calcolo lato server (stile
  compositi `__pressure_geopot`/`__precip_snowlevel`) o in un nuovo step di
  render: leggere i due `.om` allo **stesso valid_time**, ricampionare sulla
  griglia comune (es. `italia` a 0.05°/0.1°, oppure bbox D2 per i 7), sottrarre
  `campo A − campo B`, mascherare dove uno dei due manca e pubblicare un WebP
  con scala divergente centrata su 0 e legenda in unità della variabile;
  dichiarare `reference_time`/lead dei due domini; per i 7 domini insieme il
  valid_time deve stare nei 10 comuni.
- **Limiti**: richiede renderer + UI (non fatti); nessun archivio storico;
  `valid_times` comuni limitati (10); le variabili non renderizzate oggi
  richiedono lettura `.om`; `weather_code` non è una variabile di differenza;
  D2 copre solo il 35,59% del bbox Italia.

### C. Profilo locale (grafico temporale di più modelli per una località)

- **Oggi**: **parziale**. Esistono: (1) la scheda dettagli con un modello per
  volta (`best_match`/`ecmwf_ifs`) o il dual risk-preserving; (2) il grafico
  orario con selettore singolo (`locale`/`ecmwf`/`gfs`); (3) la tabella
  «ECMWF vs GFS» (3 giorni, 5 variabili giornaliere + 5 orarie) con ECMWF dal
  dataset e GFS solo API; (4) gli indici sperimentali con `best_match` /
  `ecmwf_ifs`. Non esiste un grafico a linee sovrapposte multi-modello né una
  tabella `best_match` vs `ecmwf_ifs`.
- **Dati disponibili**: dataset puntuale con 306 punti × 2 modelli × 72 h ×
  52 campi (ECMWF 19/52 coperti, CIN parziale; 6 campi giornalieri entrambi;
  96 h estese × 5 campi entrambi, stesso punto 107/107), unità già coerenti,
  stesso indice orario (nessuno sfasamento di tempo fra i due modelli nel
  dataset). GFS/ARPAE solo via API (con 429); il dataset non pubblica GFS.
- **Come si farebbe (proposta non applicata)**: grafico multi-linea sul punto
  selezionato con `best_match` e `ecmwf_ifs` sugli stessi indici orari, per i
  19 campi coperti (per i 6 campi estesi entrambi i modelli: t, p, w, c — non
  `pp`); trattare `n.d.` dove ECMWF è nullo (mai riempire con best_match);
  tabella affiancata per i 6 campi giornalieri; GFS opzionale con richiesta
  API dichiarata; nessuna conversione di unità (dataset già in km/h e °C).
- **Limiti**: ECMWF non copre 33/52 campi; nessuna verifica storica; 72 h
  (96 h estese solo 5 campi); il pannello attuale «ECMWF vs GFS» non mostra
  `best_match` e GFS non è nel dataset.

### D. Confronto ensemble (dispersione e accordo fra scenari)

- **Oggi**: **parziale (a punto)**. Modulo Ensemble client-side con 7 modelli
  Open-Meteo, 18 variabili (14 dirette + 4 derivate), membri rilevati
  dinamicamente, media + fascia p25–p75 + min/max, run operativa
  deterministica (per GFS dal `best_match` del dataset), on-demand, cache di
  sessione. **Non** c'è ensemble su mappa, non c'è confronto fra due ensemble
  nello stesso grafico, non c'è probabilità calibrata (e non viene dichiarata
  tale).
- **Dati disponibili**: solo API ensemble pubblica on-demand (nessun ensemble
  nel dataset/repo). Su `data_spatial` i domini ensemble Europe esporrebbero
  solo `precipitation_probability` (studio `work_pretemp_models/REPORT.md`,
  2026-12-28); i membri grezzi ECMWF IFS Europe 50 membri peserebbero
  ~64,1 MB/frame raw (stesso studio).
- **Come si farebbe (proposta non applicata)**: mantenere il modulo a punto;
  per una mappa ensemble servono prodotti pre-aggregati lato server
  (media/percentili/spread) oppure i membri grezzi (costo/volume alti);
  per il confronto fra ensemble servirebbe plottare più modelli sullo stesso
  canvas (oggi il selettore è singolo) dichiarando che sono insiemi diversi.
- **Limiti**: nessuna probabilità calibrata; conteggi membri non ri-verificati
  in questo audit; nessuna mappa; nessuna verifica storica.

Riassunto delle modalità:

| Modalità §7.3 | Stato misurato | Dati sufficienti oggi? |
| :--- | :--- | :--- |
| A. Mappa affiancata | NON IMPLEMENTATO | sì per WebP esistenti (regione/variabile/run comuni), con i limiti §8A |
| B. Mappa differenza | NON IMPLEMENTATO | sì lato server da `.om` su griglia comune; no da soli WebP |
| C. Profilo locale multi-modello | PARZIALMENTE IMPLEMENTATO (tabella ECMWF vs GFS; grafico mono-modello) | sì per `best_match`+`ecmwf_ifs` sui 19 campi coperti; GFS solo API |
| D. Confronto ensemble | PARZIALMENTE IMPLEMENTATO (modulo a punto, 7 modelli) | punto: sì (API, on-demand); mappa: no senza pre-aggregazione |

---

## 9. Interpretazione §7.4: concordanza ≠ correttezza

- Le statistiche del §7 sono di **accordo/disaccordo fra modelli**, non di
  **abilità** (skill): nessuna osservazione entra nel calcolo, nessun modello
  viene dichiarato migliore. Una concordanza alta (es. `pressure_msl`
  r=0,993) o bassa (es. `convective_inhibition` r=0,069) non dice quale
  modello sia più vicino alla realtà.
- **Verifica storica**: il repository non contiene un archivio previsioni
  per modello + osservazioni alla stessa ora di validità (esistono
  `data/state/risk_skill.json` per il motore di rischio e i ledger del
  nowcast, non una verifica NWP per modello). Non esistono quindi POD/MAE/
  RMSE storici per `best_match`/`ecmwf_ifs`/FM2 da pubblicare: §7.4 è
  **BLOCCATO DA DATI MANCANTI**.
- Per sbloccarla servirebbe: registrare a ogni run i campi pubblicati per
  modello (già presenti in `meteorisk-points.json` e nei manifest FM2) e
  confrontarli con osservazioni alla stessa ora di validità (stazioni/METAR
  già nel repo), con metriche per variabile e lead time — stesso principio
  del ledger nowcast (`docs/NOWCAST_ARCHIVE_SPEC.md`). Finché non esiste,
  l'unica affermazione lecita è «i modelli concordano/differiscono di X su
  questo snapshot».

---

## 10. Implementazione consegnata

- **`scripts/quality/model_comparison.py`** (nuovo, 79.000 B, 1.614 righe):
  - estrazione AST delle costanti reali (`forecast_v2_engine.py`,
    `native_icon.py`, `render_fm_webp.py`, `common.py`);
  - lettura del dataset puntuale, calcolo copertura con la semantica
    `ecmwfHourlyCoverage`, statistiche appaiate, controlli di aggregazione;
  - geometria sferica (aree, intersezioni, bbox comune, step km);
  - allineamento temporale (fusi, reference_time, valid_times comuni,
    sovrapposizione colle 72 h del dataset);
  - audit statico dell'HTML (forecast details, pannello ECMWF vs GFS, FM2,
    modulo Ensemble), confronto testo statico copertura vs misura live;
  - analisi dello snapshot FM2 (manifest + indici rendered) e stato §14;
  - CLI `--root --html --points --metadata --extended --provinces
    --fm2-live --out`; output JSON deterministico.
- **`docs/MODEL_COMPARISON.json`**: audit completo (schema
  `meteorisk.model_comparison/1`).
- **`docs/MODEL_COMPARISON_FM2_LIVE.json`**: snapshot live FM2 in input
  (manifest dei 7 domini con `var_order`/`valid_times`/griglia/bbox/run;
  indici `fm2-rendered` con variabili/unità/run/proiezione), 95.056 B,
  sha256 `f671d03517233ffb7e822525c634e0a4507ed351906679b6ee9cdc4ced670796`,
  fetched_at 2026-12-30T01:32:32Z. Senza questo file l'audit gira lo stesso e
  marca `fm2_live.available = false`.
- **`scripts/tests/test_model_comparison.py`**: 13 test (costanti motore,
  costanti comuni, audit statico HTML, copertura punti, testo statico vs
  live, statistiche diff, geometria, unità/nomi, allineamento temporale,
  snapshot live, snapshot sintetico, stato §14 + determinismo, CLI).

Rigenerazione (deterministica, stessa snapshot → stesso sha256):

```
python -m scripts.quality.model_comparison \
  --fm2-live docs/MODEL_COMPARISON_FM2_LIVE.json \
  --out docs/MODEL_COMPARISON.json
```

---

## 11. Stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Inventario dei modelli presenti nei dati (points 2 modelli + dual derivato; FM2 7 domini; API Open-Meteo forecast/ensemble; data_spatial) | **COMPLETATO E VERIFICATO** |
| Copertura reale per modello (points: ECMWF 19/52 campi, 63,7% celle nulle; best_match 51/52; FM2 `var_order` 17–41; FM2 rendered 16–35) | **COMPLETATO E VERIFICATO** |
| Unità, nomi e conversioni (km/h→m/s; nomi diversi points↔FM2; unità coerenti in FM2) | **COMPLETATO E VERIFICATO** |
| Griglie, bbox, proiezioni e stessa area (aree sferiche, intersezioni, step km, regioni rendered) | **COMPLETATO E VERIFICATO** |
| Allineamento temporale (fusi, reference_time, valid_times comuni, lead time) | **COMPLETATO E VERIFICATO** |
| Confronto numerico best_match vs ecmwf_ifs sul dataset live (stesse celle, stessi campi) | **COMPLETATO E VERIFICATO** |
| Modalità A — mappa affiancata (2+ modelli contemporaneamente) | **NON IMPLEMENTATO** |
| Modalità B — mappa differenza fra due modelli | **NON IMPLEMENTATO** |
| Modalità C — profilo locale multi-modello (grafico sovrapposto) | **PARZIALMENTE IMPLEMENTATO** |
| Modalità D — confronto ensemble (modulo client 7 modelli a punto; manca ensemble su mappa) | **PARZIALMENTE IMPLEMENTATO** |
| Verifica storica dei modelli / statistica di skill (§7.4) | **BLOCCATO DA DATI MANCANTI** |
| UI/HTML: implementazione delle modalità di confronto (proposte, HTML non toccato) | **NON IMPLEMENTATO** |
| **Sintesi intervento 7** (audit + deliverable + script/JSON/test; UI non modificata) | **PARZIALMENTE IMPLEMENTATO** |

Nessuna riga dichiara «COMPLETATO E VERIFICATO» senza test a supporto:
l'audit statico e numerico è coperto dai 13 test e dal determinismo del JSON;
le modalità UI non sono state implementate (per mandato: HTML/VERSION/sw.js
non toccati).

---

## 12. Limitazioni residue e proposte (next)

1. **Fotografia, non climatologia**: il confronto numerico usa un solo
   snapshot (2026-12-30T01:06Z, 3 giorni, 306 punti). Non dimostra quale
   modello sia più accurato.
2. **ECMWF 19/52**: 33 campi vuoti; nessun confronto numerico su livelli di
   pressione, freezing level, lifted/k index. La CIN è parziale (14,4% nulle).
3. **`visibility` e PWAT identici fra i modelli** (22.032/22.032 celle): da
   non usare come prova di accordo; causa non indagata in questo intervento.
4. **Testo statico copertura**: 63,9% scritto nell'HTML (righe 4009, 47914)
   contro 63,7% misurato (730.230/1.145.664). HTML non toccato: la funzione
   `ecmwfHourlyCoverage` calcola il valore live.
5. **FM2**: nessuna mappa affiancata/differenza; run con `reference_time`
   diversi (18Z/21Z/00Z); valid_times comuni ai 7 = 10 nello snapshot; D2
   copre il 35,59% del bbox Italia; alcune variabili del manifest non sono
   renderizzate; nessun archivio storico oltre 3 run.
6. **Profilo locale**: il pannello esistente confronta ECMWF con GFS (API),
   non `best_match` con `ecmwf_ifs`; il grafico orario è mono-modello.
7. **Ensemble**: modulo a punto, nessun ensemble su mappa; nessuna probabilità
   calibrata; conteggi dei membri non ri-verificati via rete in questo audit.
8. **Verifica storica §7.4**: nessun archivio previsioni+osservazioni per
   modello; nessuna skill calcolabile oggi.
9. **Snapshot FM2 come input datato**: i conteggi di run/frame/valid_times
   cambiano a ogni run; lo sha256 dello snapshot è in `generated_from`.

Proposte non applicate (in ordine di valore/costo):
- **UI C** (basso costo): grafico multi-modello `best_match` + `ecmwf_ifs`
  dal dataset sui 19 campi coperti, `n.d.` dove ECMWF è nullo, più i 6 campi
  giornalieri; tabella affiancata.
- **UI A** (medio): due riquadri sincronizzati sui WebP esistenti (variabile
  e area comuni, badge run/lead, N/D fuori copertura).
- **UI B** (medio-alto): mappa differenza server-side dai `.om` su griglia
  comune con scala divergente e maschera di copertura.
- **Verifica §7.4** (strutturale): archivio previsioni per modello +
  osservazioni a pari valid_time, metriche per variabile e lead.
- **Ensemble su mappa** (alto): solo con prodotti pre-aggregati server-side o
  membri grezzi (costo/volume elevati).
