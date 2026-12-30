# MODEL_DATA_COVERAGE.md — Copertura reale dei dati dei modelli

**Data:** 2026-12-30.
**Mandato:** *MeteoRisk Italia — Master Instructions — Scientific Validation & Quality Assurance*, §10 «Confronto simultaneo dei modelli» (stessa variabile, stesso valid time, stessa area, unità compatibili, run identificabile, lead time comparabile; concordanza / divergenza / dispersione / bias sistematico noto) e §17 (stati di validazione).
**Snapshot di riferimento:** `main` `9bbbe294434bf7c5653a2b05f59b80a0ad9c3` (2026-12-30T11:58:02Z; client 1.3.2.33, BUILD 296). Le misure di copertura provengono dall'audit dell'Intervento 7 (`docs/MODEL_COMPARISON.md`, `docs/MODEL_COMPARISON.json`, `docs/MODEL_COMPARISON_FM2_LIVE.json`; snapshot live `2026-12-30T01:06:52Z`/`01:32:32Z`) e dall'audit del composito multimodello pioggia/neve (`docs/PRECIP_SNOW_DAILY.md`, `work_snow_multi/REPORT.md`, commit `984df854`, push 2026-12-30T11:45:35Z).
**Documenti di supporto:** `docs/MODEL_COMPARISON.md` (confronto completo, unità, geometria, tempi, diff numerico), `docs/MODEL_COMPARISON.json` (schema `meteorisk.model_comparison/1`, 176.886 B), `docs/MODEL_COMPARISON_FM2_LIVE.json` (95.056 B), `docs/PRECIP_SNOW_DAILY.md`.
**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, `TODO_1.3.md`. I conteggi sono un'istantanea: i dati cambiano a ogni run.

**Esito in una riga:** ci sono **due ecosistemi** con coperture molto diverse — il dataset puntuale (`best_match` 51/52 campi; `ecmwf_ifs` **19/52**, 63,7% celle nulle) e le mappe FM2 (7 domini, 17–41 variabili pubblicate, 16–35 renderizzate in `italia`, **1 sola variabile comune a tutti e 7**: `precipitation_cum`); il composito pioggia/neve multimodello è abilitato su **5 domini su 7** (8 campi richiesti). Il confronto «stessa variabile, stessa ora, stessa area» è possibile solo su sottoinsiemi espliciti; le modalità UI A/B restano **NON IMPLEMENTATE** e la verifica storica di skill è **BLOCCATA DA DATI MANCANTI**.

---

## 1. Dataset puntuale (`data/latest/meteorisk-points.json`)

| Voce | Valore misurato (snapshot 2026-12-30T01:06:52Z) |
| :--- | :--- |
| Modelli pubblicati | **2**: `best_match`, `ecmwf_ifs` (+ derivato client `dual_best_ecmwf`, merge risk-preserving) |
| Modelli solo API diretta (non nel dataset) | `gfs_seamless`, `italia_meteo_arpae_icon_2i` |
| Punti / province | 306 / 107 (1–7 punti per provincia) |
| Orizzonte | 72 ore orarie (3 giorni) + 3 giorni giornalieri |
| Campi orari per modello | **52** (di cui 4 opzionali in coda: `visibility`, `cloud_cover`, `snowfall_water_equivalent`, `total_column_integrated_water_vapour`) |
| Campi giornalieri per modello | **6** |
| Ore estese (`hourly_extended.json`) | 96 h × 5 campi (`t, p, pp, w, c`), 107 province, entrambi i modelli, 0 celle nulle (10.272 per campo per modello) |
| `simple_hourly.json` | solo `best_match`, 168 h, 5 campi |
| Run | `run_key 1798567200` = **2026-12-29T18:00:00Z**, driver `ecmwf_ifs`, `update_strategy: coordinated` |
| Base temporale | `time_base 2026-12-30T00:00` in `Europe/Rome` (in UTC 2026-12-29T23:00Z → 2027-01-01T22:00Z) |

### 1.1 Copertura reale per modello

| Modello | Campi | Pieni | Parziali | Vuoti (100%) | Coperti | Celle totali | Celle nulle | % nulle |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `best_match` | 52 | 51 | 0 | 1 | **51** | 1.145.664 | 22.032 | **1,9%** |
| `ecmwf_ifs` | 52 | 18 | 1 | **33** | **19** | 1.145.664 | 730.230 | **63,7%** |

- `best_match`: unico campo vuoto `k_index` (vuoto al 100% anche su ECMWF).
- `ecmwf_ifs`: **33 campi vuoti** = 20 campi vento (speed+dir a 1000/975/950/925/900/850/800/700/600/500 hPa), `temperature_850/700/500hPa`, `relative_humidity_850/700hPa`, `dew_point_850/700hPa`, `geopotential_height_850/700/500hPa`, `freezing_level_height`, `lifted_index`, `k_index`. Unico campo parziale: **`convective_inhibition`** con 3.174 celle nulle su 22.032 (14,4%).
- **19 campi coperti su entrambi** i modelli (base per il confronto numerico): `temperature_2m`, `relativehumidity_2m`, `dew_point_2m`, `pressure_msl`, `cape`, `precipitation_probability`, `windspeed_10m`, `winddirection_10m`, `windspeed_100m`, `winddirection_100m`, `windgusts_10m`, `weathercode`, `precipitation`, `showers`, `snowfall_water_equivalent`, `total_column_integrated_water_vapour`, `visibility`, `cloud_cover`, `convective_inhibition`.
- **Anomalia misurata**: `visibility` e `total_column_integrated_water_vapour` sono **identici cella per cella** fra i due modelli (22.032/22.032 uguali, MAE 0, r 1,000): **non sono una prova di accordo fra modelli**. Anche `cloud_cover` (5.392/22.032 identiche) e `snowfall_water_equivalent` (21.049/22.032) sono parzialmente sovrapposti. Causa non indagata.
- **Giornalieri**: 6/6 campi coperti su entrambi (918 celle per campo per modello, 0 nulle).
- Il testo statico dell'HTML dichiara «19/52 coperti, 63,9% celle nulle»: la misura live dà 63,7% (730.230/1.145.664), differenza 0,2 punti; la funzione `ecmwfHourlyCoverage` calcola il valore live.

---

## 2. Mappe FM2 (`data_spatial`, 7 domini)

| Dominio | Sorgente | Bbox (lat, lon) | Griglia @ passo | Var. pubblicate | Ref. live | `valid_times` / frame |
| :--- | :--- | :--- | :--- | ---: | :--- | ---: |
| `dwd_icon_eu` | `dwd_icon_eu_native` | 34–62N, 15W–40E | 1377×657 @0,0625° (6,96 / 4,92 km) | 35 | 2026-12-29T21:00Z | 31 / 31 |
| `dwd_icon_d2` | `dwd_icon_d2_native` | 43,18–58,08N, 3,94W–20,34E | 1215×746 @0,02° (2,23 / 1,57 km) | 35 | 2026-12-30T00:00Z | 49 / 49 |
| `ecmwf_ifs025` | `ecmwf_ifs025` | 20–90N, 180W–180E | 1440×721 @0,25° (27,83 / 19,68 km) | **41** | 2026-12-29T18:00Z | 49 / 49 |
| `ncep_gfs025` | `ncep_gfs025` | 20–90N, 180W–180E | 1440×721 @0,25° | **22** | 2026-12-29T18:00Z | 209 / 209 |
| `ncep_gfs013` | `ncep_gfs013` | 34–62N, 15W–40E | 3072×1536 @0,1172° (13,04 / 9,22 km) | **17** | 2026-12-29T18:00Z | 209 / 209 |
| `dwd_icon` | `dwd_icon_global_native` | 20–90N, 180W–180E | 2879×1441 @0,125° (13,92 / 9,84 km) | 35 | 2026-12-29T18:00Z | 93 / 93 |
| `meteofrance_arpege_world025` | `meteofrance_arpege_world025` | 20–90N, 180W–180E | 1440×721 @0,25° | 35 | 2026-12-29T18:00Z | 67 / 67 |

- Tutti i manifest live sono `complete: true` con `frames == expected_frames`; i 3 domini DWD usano i domini nativi non strutturati di Open-Meteo riportati alla griglia regolare di output (`native_icon.py`, nearest-neighbor cKDTree; maschera D2).
- **Variabili comuni a tutti e 7 i domini: 1 sola** (`precipitation_cum`). Le 4 variabili di superficie (`temperature_2m`, `precipitation`, ecc.) esistono in 6/7 (mancano in `ncep_gfs025`, che ha solo livelli di pressione, CAPE, raffiche e 10 hPa: 22 voci); `ncep_gfs013` ha solo campi di superficie (17 voci) e interseca `ncep_gfs025` in **1** variabile; i 5 domini senza allowlist esatta condividono 35 variabili (ECMWF ne ha 41, +6 a 10 hPa).
- **Renderizzate in `italia`** (indice `fm2-rendered`): `dwd_icon` 31, `dwd_icon_eu` 31, `dwd_icon_d2` 31, `ecmwf_ifs025` 31, `ncep_gfs025` 17, `ncep_gfs013` 16, `meteofrance_arpege_world025` 26; sintetiche `__pressure_geopot` (tutti tranne gfs013), `__precip_snowlevel` e `__precip_snow_daily` (solo dove abilitate, §3). Variabili del manifest non renderizzate: 4 su DWD (surface_pressure, wind_direction_10m/850/300hPa), 10 su ECMWF, 5 su GFS025, 1 su GFS013, 9 su ARPEGE. In `europa`/`north` compaiono 3 variabili di anomalia (`temperature_850hPa_anomaly`, `geopotential_height_500hPa_anomaly`, `pressure_msl_anomaly`) tranne GFS013.
- **Unità coerenti**: 0 discrepanze fra domini/regioni su tutte le variabili renderizzate e 0 con `color_scales.json` (40 scale).
- **Regioni renderizzate**: `italia` (36,5–47,2N, 6,5–18,6E), `europa` (30–75N, 70W–45E), `north` (20–90N, 180W–180E), `domain` (bbox del dominio): `italia`/`europa`/`domain` in Web Mercator EPSG:3857, `north` in stereografica polare (centro 90N/0E, edge_lat 20, disco 1000 px). Domini per regione: 7 in `italia`/`europa`, 4 globali in `north`, 3 regionali (EU, D2, GFS013) in `domain`. Run conservate: 3 per dominio/regione (retention), tranne D2 con 1 nello snapshot.

---

## 3. Composito pioggia/neve multimodello (`__precip_snowlevel`, `__precip_snow_daily`)

Gate `PRECIP_SNOW_COMPOSITE_DOMAINS` (regione `italia`), verificato sui manifest live dei branch `fm2-*` e sui frame reali (`work_snow_multi`, 2026-12-30):

| Dominio | Branch live | Frame | Passo reale | 8 campi richiesti | Esito |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `ecmwf_ifs025` | `fm2-ecmwf` | 85 | 3 h fino a T+144, poi 6 h | 8/8 | abilitato (già) |
| `dwd_icon_eu` | `fm2-dwd` | 93 | 1 h fino a T+78, poi 3 h | 8/8 | **abilitato** |
| `dwd_icon` | `fm2-dwdicon` | 71 | 1 h (T+1..70) | 8/8 | **abilitato** |
| `meteofrance_arpege_world025` | `fm2-meteofrance` | 57 | 1 h fino a T+48, poi 3 h | 8/8 | **abilitato** |
| `dwd_icon_d2` | `fm2-dwd` | 49 | 1 h (T+1..48) | 8/8 | **abilitato con maschera di copertura** |
| `ncep_gfs013` | `fm2-ncep` | 90 | 1 h | **3/8** (mancano `temperature_850hPa`, `temperature_500hPa`, `geopotential_height_1000/850/500hPa`) | **ESCLUSO** (niente quota neve) |
| `ncep_gfs025` | `fm2-ncep` | 30 | 1 h | **0/3** di superficie (mancano precip/SWE/snow_fraction) | **ESCLUSO** |

- **8 campi richiesti**: `precipitation`, `snowfall_water_equivalent`, `snow_fraction`, `temperature_850hPa`, `temperature_500hPa`, `geopotential_height_1000hPa`, `geopotential_height_850hPa`, `geopotential_height_500hPa`.
- **DWD ICON-D2**: sul frame reale 2026-12-30T1000Z, **157.514 celle NaN = 17,4%** dell'intera griglia, **19.072 = 15,6%** del crop `italia` (righe 0..201, lat 43,18..47,20); la maschera NaN è identica per tutti gli 8 campi. Le celle fuori dominio non diventano «nessuna neve»: `hours_valid = 0`, statistiche solo sulle celle osservate, righe `outside_domain: true`, `null_reason: "outside_domain" | "no_data"`, statistiche `null`. Settori D2 su griglia 606×536: Nord 34.550/34.550, Centro Tirreno 5.074/13.401 (osservate 2.436, copertura 18,2%), Centro Adriatico 1.741/6.727 (598 osservate, 8,9%), Sud/Sicilia/Sardegna 0 (fuori dominio).
- **Passo per dominio**: `precip_snow_step_hours` usa la differenza reale fra `valid_time` consecutivi del manifest (non più la regola fissa ECMWF 3 h applicata a tutti: con quella regola `dwd_icon_eu` veniva accumulato a 3 h/passo con errore misurato 137.715,8 mm vs 141.817,9 mm reali su un giorno di test).
- **File**: per dominio in `data/fm2-rendered/italia/<domain>/runs/<run>/__precip_snow_daily/` (WebP + `sectors.json` schema `meteorisk.precip_snow_daily/1` + `latest.json`) e `__precip_snowlevel/`; integrazione client NON ancora fatta (HTML non toccato: la UI mostra il composito solo dove già gestito da 1.3.2.18).

---

## 4. Unità, nomi e conversioni

- **FM2**: unità da `color_scales.json` (40 scale, `light.unit`) e indici `fm2-rendered`; direzioni in gradi (`WIND_DIRECTION_STEP`), componenti u/v a 10 hPa in m/s. 0 variazioni fra domini/regioni.
- **Dataset puntuale**: unità default Open-Meteo (nessun `wind_speed_unit` in `fetch_source_batch` → **km/h** per tutte le velocità e raffiche) e `EXTENDED_UNITS`/`HOURLY_OPTIONAL_UNITS` di `common.py` (m, %, mm, kg/m²).
- **Stessa grandezza punto ↔ FM2**: 22 campi orari del dataset hanno un equivalente FM2; **19 stessa unità**, **3 richiedono km/h → m/s** (fattore 1/3,6): `windspeed_10m`→`wind_speed_10m`, `windgusts_10m`→`wind_gusts_10m`, `wind_speed_850hPa`→`wind_speed_850hPa`.
- **5 nomi diversi** per la stessa grandezza: `relativehumidity_2m`→`relative_humidity_2m`, `weathercode`→`weather_code`, `winddirection_10m`→`wind_direction_10m` (+ i 2 venti in tabella sopra).
- **Solo dataset puntuale (30 campi orari)**: `precipitation_probability`, `visibility`, `convective_inhibition`, `lifted_index`, `k_index`, `total_column_integrated_water_vapour`, `windspeed_100m`, `winddirection_100m`, `temperature/dew_point/relative_humidity/geopotential_height` a 700 hPa, 16 campi vento a 975/950/925/900/800/700/600/500/1000 hPa.
- **Solo FM2 (19 variabili)**: `rain`, `snow_depth`, `snow_fraction`, `precipitation_6h`, `snow_fraction_6h`, `precipitation_cum`, `surface_pressure`, 3 `cloud_cover_*`, `geopotential_height_1000hPa`, 6 variabili 10 hPa, `wind_speed_300hPa`, `wind_direction_300hPa`.
- I 6 campi giornalieri del dataset non hanno equivalente FM2 diretto; dei 5 campi estesi 4 hanno equivalente FM2, `precipitation_probability` no.

---

## 5. Stessa area: bbox, griglie, intersezioni

Aree sferiche (R = 6371,0088 km) e intersezione con il bbox Italia (36,5–47,2N, 6,5–18,6E; 1.190.703,2 km²):

| Dominio | Area bbox km² | Intersezione Italia km² | Copre l'Italia? |
| :--- | ---: | ---: | :--- |
| `dwd_icon_eu` | 12.614.572,4 | 1.190.703,2 | sì (100%) |
| `dwd_icon_d2` | 2.829.397,9 | 423.773,2 | **no: 35,59%** (solo a nord di 43,18N) |
| `ecmwf_ifs025` | 167.806.537,6 | 1.190.703,2 | sì (emisfero nord 20–90N) |
| `ncep_gfs025` | 167.806.537,6 | 1.190.703,2 | sì |
| `ncep_gfs013` | 12.614.572,4 | 1.190.703,2 | sì (Europa) |
| `dwd_icon` | 167.806.537,6 | 1.190.703,2 | sì |
| `meteofrance_arpege_world025` | 167.806.537,6 | 1.190.703,2 | sì |

- **Area comune a tutti e 7 i domini** = bbox di `dwd_icon_d2` (43,18–58,08N, 3,94W–20,34E): intersezione con l'Italia **423.773,2 km² = 35,59%**. Un confronto «stessa area» sui 7 domini è possibile solo sull'Italia a nord di 43,18N (o con N/D a sud per D2).
- Passo di griglia (km lat / lon@45°N): D2 2,226/1,574; ICON-EU 6,957/4,920; ICON Global 13,915/9,839; GFS 0.117 13,041/9,224; ECMWF/GFS 0.25/ARPEGE 27,830/19,679.
- Regione `italia` renderizzata: il ritaglio reale è l'intersezione col bbox del dominio, con bounds diversi per arrotondamento di griglia (ECMWF/ARPEGE 49×43, DWD Global 97×86, ICON-EU 194×172, GFS013 103×91, **D2 606×202 a nord di 43,18N**).

---

## 6. Stessa ora di validità, run, lead time

- **Fusi**: dataset puntuale in `Europe/Rome`, FM2 in **UTC**. A dicembre l'offset è +1 h: le 72 h del dataset partono da 2026-12-29T23:00Z.
- **Run**: dataset agganciato a ECMWF IFS **2026-12-29T18:00:00Z**; FM2 `reference_time` 18Z per `ecmwf_ifs025`, `ncep_gfs025`, `ncep_gfs013`, `dwd_icon`, `meteofrance_arpege_world025`; **21Z** per `dwd_icon_eu`; **00Z** (30/12) per `dwd_icon_d2`. Lo stesso `valid_time` ha quindi lead time diversi fra domini: va dichiarato accanto a ogni pannello.
- **`valid_times` comuni ai 7 domini** nello snapshot: **10** (2026-12-30T00:00Z → 2026-12-31T03:00Z, passo 3 h; limite del dominio più corto, `dwd_icon_eu` 31 frame).
- **Sovrapposizione con le 72 h del dataset puntuale**: `dwd_icon` 72, `ncep_gfs025` 72, `ncep_gfs013` 72, `dwd_icon_d2` 49, `meteofrance_arpege_world025` 53, `dwd_icon_eu` 29, **`ecmwf_ifs025` 24** (frame FM2 a passo 3 h), tutti e 7 insieme 10.
- **Ensemble**: modulo client-side a **punto** con 7 modelli (`ecmwf_ifs025`, `ecmwf_aifs025`, `icon_eu_eps`, `icon_global_eps`, `ncep_gefs025`, `ncep_gefs05`, `ukmo_global_ensemble_20km`), 18 variabili (14 dirette + 4 derivate), whitelist per modello (18/15/8/6/9/18/8 voci); nessun ensemble su mappa né su griglia.

---

## 7. Cosa il §10 richiede e cosa manca

| Requisito §10 / modalità | Stato | Motivo misurato |
| :--- | :--- | :--- |
| Stessa variabile / stesso campo | **PARZIALE** | 1 sola variabile comune ai 7 in FM2; 19 campi comuni su 52 nel puntuale; 22 equivalenze punto↔FM2 (3 con conversione) |
| Stesso valid time / run identificabile / lead comparabile | **PARZIALE** | run 18Z/21Z/00Z; 10 valid_times comuni ai 7; fusi +1 h; dataset 3 h vs FM2 3 h |
| Stessa area | **PARZIALE** | area comune ai 7 = 35,59% dell'Italia (D2); regioni `north`/`domain` solo per 4/3 domini |
| Unità compatibili | **SÌ** | 0 discrepanze in FM2; 3 conversioni km/h→m/s nel punto |
| 1. Visualizzazione simultanea / 2. mappe affiancate (A) | **NON IMPLEMENTATE** | nessuna mappa affiancata: selettori singoli FM2; il dual-model è un merge risk-preserving |
| 3. Differenza fra modelli (B) | **NON IMPLEMENTATA** | WebP raster colorati non sottraibili; nessun calcolo differenza |
| 4. Profilo verticale (C) | **PARZIALE** | campi verticali solo nel dataset (ECMWF 19/52: nessun livello di pressione); pannello tabellare ECMWF vs GFS esiste, grafico orario mono-modello |
| 5. Confronto puntuale | **PARZIALE** | è il confronto numerico best_match vs ecmwf_ifs (19 campi + 6 giornalieri); GFS solo via API |
| 6. Dispersione ensemble (D) | **PARZIALE** | ensemble solo a punto, non calibrato, nessuna mappa; `probability_calibrated=false` |
| 7. Evoluzione temporale | **PARZIALE** | spaghetti ensemble a punto; nessuna sovrapposizione multi-modello su mappa |
| Verifica storica / skill / bias sistematico | **BLOCCATA DA DATI MANCANTI** | nessun archivio previsioni+osservazioni per modello |
| Concordanza vs correttezza (§10) | **DOCUMENTATO** | accordo `weathercode` 33,23% orario / 20,15% giornaliero; `visibility`/PWAT identici = non informativi; nessuna prova di correttezza |

---

## 8. Sintesi della copertura e stato di validazione

| Area | Copertura reale misurata | Stato §14 |
| :--- | :--- | :--- |
| Dataset puntuale — `best_match` | 51/52 campi (1,9% celle nulle) | **COMPLETATO E VERIFICATO** (misura) |
| Dataset puntuale — `ecmwf_ifs` | **19/52** campi (63,7% celle nulle; 33 vuoti; CIN 14,4% nulle) | **COMPLETATO E VERIFICATO** (misura) |
| FM2 7 domini — pubblicate | 17–41 variabili/dominio; comuni a 7 = 1; comuni a 6 = 25 | **COMPLETATO E VERIFICATO** (misura) |
| FM2 7 domini — renderizzate `italia` | 16–35 variabili/dominio; comuni in `north` 16, in `domain` 16 | **COMPLETATO E VERIFICATO** (misura) |
| Composito pioggia/neve multimodello | **5/7 domini** (8/8 campi); GFS025/GFS013 esclusi; D2 con maschera (15,6% del crop) | **COMPLETATO E VERIFICATO** (test 97 passed; frame reali) |
| Integrazione client del composito | non modificata (HTML non toccato) | **NON IMPLEMENTATA** |
| Confronto numerico best_match vs ecmwf_ifs | 22.032 celle × 15 campi numerici + 3 circolari/categorici; 6 giornalieri | **COMPLETATO E VERIFICATO** |
| Modalità A/B/C/D del §10 | A/B assenti; C/D parziali | **PARZIALMENTE IMPLEMENTATO** / **NON IMPLEMENTATO** |
| Verifica storica (§10 «non considerare corretta la previsione condivisa») | nessun archivio per modello | **BLOCCATO DA DATI MANCANTI** |

**Limiti dichiarati:** fotografia singola (01:06Z/01:32Z, 3 giorni, 306 punti) non climatologia; `visibility`/PWAT identici (fonte comune o duplicazione, causa non indagata); ECMWF 19/52; D2 copre il 35,59% del bbox Italia; run asincrone; 3 run conservate; ensemble solo a punto e non ri-verificato via rete; composito neve client non integrato; pipeline CI del composito non ancora eseguita su run reale.

**Riproduzione:** `python -m scripts.quality.model_comparison --fm2-live docs/MODEL_COMPARISON_FM2_LIVE.json --out docs/MODEL_COMPARISON.json`; dettaglio in `docs/MODEL_COMPARISON.md` §10-§12 e `work_snow_multi/REPORT.md`.
