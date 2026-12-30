# SNOW_PROFILE_ENGINE - Profilo verticale per la neve: cosa esiste, dati disponibili, profilo T/Td/Tw, strati caldi, fattibilita' (Intervento 10, §10)

**Data:** 2026-12-30.
**Documento del disciplinare:** *MeteoRisk Italia Next - Disciplinare tecnico-scientifico
degli interventi prioritari*, **§10 Profilo verticale per la neve** (10.1 dati necessari,
10.2 analisi del profilo, 10.3 output, 10.4 osservazioni).
**Ambito:** MeteoRisk Light (questo repository).
**Snapshot misurato:** `main` `f7ec46e2aa90081e7ef4a1332ccda0b134c46f5c` (2026-12-30T03:33:46Z,
tree `dd05c34d97460a6cb5acf3b87c7c4f38baca23aa`, 1.378 file). Client **1.3.2.27**
(BUILD 290), HTML `mri-light-1.3.2.27.html` 5.403.226 B.
**Fotografia live:** `data/latest/meteorisk-points.json` generato
`2026-12-30T02:04:58Z` (306 punti, 2 modelli, 72 h); `data/radar/snow_est.json`
`2026-12-30T03:27:20Z`; `data/latest/snow_metar.json` `2026-12-30T03:31:06Z`;
`data/stations/latest.json` `2026-12-30T03:30:41Z`; `data/radar/nowcast.json`
generato `2026-12-30T03:01Z` circa.
**Misure:** tutte le cifre di questo documento vengono da
`docs/SNOW_PROFILE_AUDIT.json` (schema `meteorisk.snow_profile_audit/1`, generato da
`scripts/quality/snow_profile_audit.py`, deterministica) o dai file citati.
`generated_from.inputs` dell'audit registra sha256 e byte di ogni input.
**Documento complementare:** `docs/PRECIPITATION_PHASE_METHOD.md` (metodo di
classificazione della fase: soglie, Tw, snow_fraction, fase incerta, osservato/stimato,
limiti e validazione).
**Modulo di calcolo:** `scripts/quality/snow_profile.py` (profilo T/Td/RH/Tw, zero
crossing, strati caldi, fase con certezza) con test
`scripts/tests/test_snow_profile.py` e `scripts/tests/test_snow_profile_audit.py`.

---

## 1. Requisiti del §10 e stato misurato

| Requisito §10 | Cosa c'e' oggi (misurato) | Stato §14 |
| :--- | :--- | :--- |
| **10.1** temperatura verticale, umidita' verticale, wet-bulb, pressione, geopotenziale, quota, zero termico | `best_match` nei 306 punti: T a **850/700/500 hPa** (100%), Td e RH a **850/700 hPa** (100%), geopotenziale a **850/700/500 hPa** (100%), `freezing_level_height` (100%), T2m/Td2m/RH2m (100%). `ecmwf_ifs`: **0/22.032** su tutti i livelli di pressione e su `freezing_level_height`. Nei frame `.om` FM2: T a 850/500, RH a 850/700, geopotenziale a 1000/850/500. **Nessun** profilo Tw verticale calcolato in produzione. | **PARZIALMENTE IMPLEMENTATO** (dati: 3 livelli su 1 modello; calcolo: nuovo modulo quality) |
| **10.2** strati sopra/sotto lo zero, spessore strati caldi, Tw, raffreddamento evaporativo, profondita' strato freddo, warm nose; fasi neve/pioggia/mista/altre/incerta | Strato caldo e zero crossing calcolati da `snow_profile.py` su 22.032 profili `best_match`: **227** profili con warm nose (1,03%), **10** con precipitazione. Calore latente / raffreddamento evaporativo: **non stimati** (nessun modello micro-fisico). Fase: 5 classi + certezza (`snow_profile.classify_phase`). | **PARZIALMENTE IMPLEMENTATO** (calcolo nel modulo, non esposto in app) |
| **10.3** output verticale con quota, T, Tw, zero termico, strati sopra/sotto, spiegazione | Nessuna UI verticale in `mri-light-1.3.2.27.html`: 0 occorrenze di "warm nose", 0 di coefficienti Stull (`0.151977`, `4.686035`), 0 di `snowProfile`. Il client mostra solo quote statiche (`FL_min - 500 m`, `snow_min_altitude_m`, `sl_min_on_snow_m`). Il modulo `snow_profile.py` espone nodi + Tw + strati + frase di fase; la resa grafica e' proposta (§8). | **NON IMPLEMENTATO** nel client |
| **10.4** separare neve METAR, neve osservata, neve stimata radar+profilo, previsione modellistica | Gia' separate nei payload: `snow_metar.json` ("OSSERVAZIONE diretta ... non stima"), `stations/latest.json` (`snow_depth_m`, `fresh_snow_depth_m`), `snow_est.json` ("STIMA — non osservazione"), `nowcast.json -> snow` ("stima da temperatura 2 m, non classificazione di fase"), SWE/`snow_fraction` del modello, quota `FL-500`. Etichette verificate dall'audit (`labels_verified`, 4/4 true). | **COMPLETATO E VERIFICATO** (per le etichette; la fase stimata radar resta euristica non validata) |

**Regola del disciplinare rispettata:** nessuna osservazione inventata, nessun
livello atmosferico inventato (`snow_profile.py` non interpola livelli mancanti e
scarta i livelli sotto il suolo), nessuna fase dichiarata certa quando il profilo
non basta (certezza `provisional` senza livelli, `uncertain` su conflitto o warm nose).

---

## 2. Cosa esiste oggi nel sistema (inventario misurato)

Tutti i valori vengono da `inventory` e `data_availability` di
`docs/SNOW_PROFILE_AUDIT.json` (estrazione AST dei sorgenti, parsing statico
dell'HTML, lettura dei payload live).

### 2.1 Prodotti e moduli che toccano neve / fase

| Componente | File | Cosa fa (misurato) | Tipo |
| :--- | :--- | :--- | :--- |
| Stima radar neve | `scripts/radar_engine/snow_estimate.py` (33.575 B, 23 funzioni) | `SRI DPC > 0,1 mm/h` + `Tw = Stull 2011(T TEMP DPC ~2 km, RH Open-Meteo best_match IDW)`; neve `Tw <= 0,5 C`, mista `0,5 < Tw <= 1,5 C`; overlay `snow_est.webp`; costanti `SRI_MIN_MMH=0.1`, `SNOW_TW_MAX_C=0.5`, `MIXED_TW_MAX_C=1.5`, `RH_CUTOFF_KM=100`, `OUTPUT_RES_M=1500`. **Solo T/RH a ~2 m: nessun livello verticale.** | STIMA |
| METAR/SPECI | `scripts/stations/fetch_snow_metar.py` | tempo presente WMO (token `SN`/`SG`/mista), QC `Tw <= 2,5 C` (`TW_MAX_C=2.5`), freschezza `MAX_AGE_MIN=90`, `T_PARTIAL_MAX_C=2.0`; scrive `data/latest/snow_metar.json` (`meteorisk.snow_metar/1`). | OSSERVAZIONE diretta |
| Neve al suolo stazioni | `data/stations/latest.json` (campi `snow_depth_m`, `fresh_snow_depth_m`) | 4.878 stazioni, 25 reti: 160 con `snow_depth_m` (143 > 0, max 1,2 m), 15 con `fresh_snow_depth_m` (10 > 0, max 0,19 m, `sir-toscana`). | OSSERVAZIONE al suolo |
| Nowcast neve | `scripts/radar_engine/nowcast_field.py` (blocco `snow`, riga ~3782) | `method: temperature_threshold`, soglia `1.5 C` su T2m best_match IDW, soglie testate `[1.0, 1.5, 2.0]`, 18 lead (pixel in 17 lead), nota: "stima da temperatura 2 m, non classificazione di fase: la fase dipende dal profilo verticale". | STIMA |
| Mappe quota neve | `scripts/forecast_v2/render_fm_webp.py` | `snow_level_grid(t850, t500, z1000, z850, z500, offset_m=500)`: FL = primo incrocio `>0 -> <=0` fra `(Z1000, T1000*)`, `(Z850, T850)`, `(Z500, T500)` con `T1000* = T850 + 6.5 K/km * (Z850 - Z1000)/1000` **solo** se `T850 <= 0`; quota = `FL - 500 m`. Fase `precip_snow_fields`: `snow = SWE` dove `snow_fraction >= 0.5` e `SWE > 0`, `rain = max(P - SWE, 0)` fuori maschera. Compositi `__precip_snowlevel` e `__precip_snow_daily` (gate `ecmwf_ifs025` + `italia`), `snow_fraction_threshold=0.5`, `snow_level_offset_m=500.0`, isolinee `SNOW_LEVEL_STEP_M=100.0`, maggiori 500 m, minimo 0 m. **Nessuna umidita', nessun Tw, nessun warm nose.** | STIMA / PREVISIONE |
| Motore FM2 `.om` | `scripts/forecast_v2/forecast_v2_engine.py` | `V2_RISK_VARS` 41 voci; di livello: T solo 850 e 500 hPa (troposfera; 10 hPa a parte), RH 850 e 700 hPa, geopotenziale 1000/850/500 hPa; `snowfall_water_equivalent`, `snow_fraction` (derivata, nostra), `snow_fraction_6h`, `freezing_level_height`, `snow_depth`. `VAR_SWE_DOMAINS`: 6 domini (`dwd_icon`, `dwd_icon_eu`, `dwd_icon_d2`, `ecmwf_ifs025`, `ncep_gfs013`, `meteofrance_arpege_world025`). | PREVISIONE |
| Profilo ambiente | `scripts/radar_engine/phase2/environment.py` | `temperature_profile_nodes` + `h20_height_from_t_profile`: T a 700/500 hPa (+ 600/450 opzionali) + geopotenziale per la quota del -20 C usata da MESH. `PROFILE_LEVELS_HPA` 7 livelli solo per vento/geopotenziale. **Nessuna umidita' di livello, nessun wet-bulb, nessuna fase.** | descrittore MESH |
| Dataset puntuale | `scripts/common.py` (`HOURLY_PARAMS`, 52 parametri) + `data/latest/meteorisk-points.json` | 306 punti x 2 modelli x 72 h = 22.032 ore-punto per modello. Livelli richiesti: T 850/700/500; Td e RH 850/700; geopotenziale 850/700/500; vento 1000..500 (10 livelli). | PREVISIONE |
| Client | `mri-light-1.3.2.27.html` (`SnowIceBadge` v3.2.0) | `snow_possible`: euristica `FL_min - 500` arrotondata a 100 m, senza FL serve quota > 800 m e Tmin < 0; `snow_fraction` derivata `clip(SWE/precip, 0, 1)` (riga ~42616); badge neve da SWE 24 h in ore con T <= 0, fasce `<=800 m: 2/5/15/30`, `800-1200 m: 5/15/30/50`, `>1200 m: 10/30/50/70` cm/24 h, `1 mm SWE ~ 1 cm`; gelicidio con `snow_fraction < 0,5` e T <= 0; nessun profilo verticale. | STIMA/EURISTICA |

### 2.2 Valori di soglia del client (parsing statico, misurati)

| Costante (`SnowIceBadge`) | Valore |
| :--- | ---: |
| `freezingLevelOffsetM` | 500 |
| `minElevationNoFlM` | 800 |
| `snowFractionMin` | 0,5 |
| `liquidSnowFractionMax` | 0,5 |
| `snowBandSplitM` | 800 |
| `snowBandSplitHighM` | 1200 |
| `snowByBand.low` / `.high` / `.veryhigh` | 2/5/15/30 · 5/15/30/50 · 10/30/50/70 cm/24 h |

Etichette presenti nel client (conteggi): `STIMA/EURISTICA NON VALIDATA` 3,
`non osservazione` 10, `OSSERVATO diretto` 5, `OSSERVAZIONE` 4, `Stull 2011` 9,
`snow_level_source` 4, `freezing_level_minus_500` 2, `no_freezing_level` 2,
`snow_fraction` 67. Segni di profilo verticale nel client: **0** "warm nose",
**0** coefficienti Stull, **0** `snowProfile`; `wet_bulb_temperature_2m` compare 2
volte solo come **etichetta di variabile** (nessun calcolo). `profilo verticale`
compare 5 volte ma mai nella logica di fase neve (nota del nowcast: "la fase dipende
dal profilo verticale, non solo da T a 2 m" — una dichiarazione, non un calcolo).

---

## 3. Dati verticali disponibili (misurati)

### 3.1 Livelli nel dataset puntuale (`meteorisk-points.json`, 22.032 ore-punto per modello)

| Campo | `best_match` non nulli | `ecmwf_ifs` non nulli |
| :--- | ---: | ---: |
| `temperature_850hPa` / `700hPa` / `500hPa` | 22.032 / 22.032 / 22.032 (100%) | 0 / 0 / 0 |
| `relative_humidity_850hPa` / `700hPa` | 22.032 / 22.032 (100%) | 0 / 0 |
| `dew_point_850hPa` / `700hPa` | 22.032 / 22.032 (100%) | 0 / 0 |
| `geopotential_height_850hPa` / `700hPa` / `500hPa` | 22.032 / 22.032 / 22.032 (100%) | 0 / 0 / 0 |
| `freezing_level_height` | 22.032 (100%) | **0** |
| `temperature_2m`, `relativehumidity_2m`, `dew_point_2m` | 100% | 100% |
| `precipitation`, `snowfall_water_equivalent`, `weathercode` | 100% | 100% |

- **Nessun campo** `temperature_925hPa`, `temperature_800hPa`, `temperature_600hPa`,
  `relative_humidity_500hPa`, `dew_point_500hPa` nei punti: le colonne non esistono
  nel payload (52 parametri orari totali, di cui 30 di livello di pressione: 20 di
  vento, 3 di temperatura, 2 di RH, 2 di Td, 3 di geopotenziale).
- **ECMWF IFS** nei punti non espone alcun livello di pressione ne'
  `freezing_level_height`: il profilo verticale e' **assente** (22.032/22.032 ore).
- Quote tipiche (h=0): `Z850` 1.499-1.554 gpm (mediana 1.530), `Z700` 3.055-3.120,
  `Z500` 5.630-5.761. Elevazione dei 306 punti: min -4 m, mediana 290 m, max 3.216 m;
  28 punti > 1.500 m, 12 > 2.000 m, 1 > 3.000 m.

### 3.2 Livelli sotto il suolo (da filtrare SEMPRE)

La quota geometrica del livello (da geopotenziale) puo' stare **sotto** l'elevazione
del punto: il valore del modello e' un'estrapolazione e non va usato come "strato
sopra la superficie".

| Livello | Sotto/alla superficie (ore-punto) | Punti con almeno 1 ora sotto | Punti mai sopra il suolo | Sopra il suolo |
| :--- | ---: | ---: | ---: | ---: |
| 850 hPa | **2.268** | 38 | 28 | 19.764 |
| 700 hPa | **72** | 1 | 1 | 21.960 |
| 500 hPa | 0 | 0 | 0 | 22.032 |

Esempio: punto 69 (SO, 1.709 m) ha Z850 ~1.515 m < 1.709 m -> il livello 850 hPa e'
**scartato**; il profilo usa superficie (1.711 m), 700 hPa (2.978,8 m), 500 hPa
(5.551,1 m). Senza questo filtro, un `T850 > 0` a quota alpina verrebbe letto come
"warm nose sopra la superficie" (falso).

### 3.3 Nodi sopra il suolo per profilo (`best_match`)

| Nodi di pressione sopra il suolo | Ore-punto | Quota |
| ---: | ---: | ---: |
| 3 (850+700+500) | 19.764 | 89,7% |
| 2 | 2.196 | 10,0% |
| 1 (solo 500 hPa, punti > ~3.000 m) | 72 | 0,3% |
| 0 (`ecmwf_ifs`) | 22.032 | 100% (dell'altro modello) |

Punti con 3 livelli in tutte le 72 ore: **268/306**; con almeno un livello sopra il
suolo: **306/306** (`best_match`), **0/306** (`ecmwf_ifs`).

### 3.4 Fonti che NON hanno un profilo verticale

| Fonte | Livelli | Note |
| :--- | :--- | :--- |
| `snow_estimate.py` (radar) | solo ~2 m (TEMP DPC + RH IDW) | `Tw = Stull 2011(T2m, RH2m)`; nessun livello |
| `fetch_snow_metar.py` (METAR) | solo 2 m (T, Td, RH, Tw QC) | tempo presente WMO |
| `nowcast_field.py -> snow` | solo 2 m (best_match IDW) | soglia T2m < 1,5 C |
| `render_fm_webp.py` quota neve | 850 e 500 hPa + Z1000/850/500 | T1000* con gradiente fisso 6,5 K/km; niente umidita' |
| `environment.py` | T 700/500 (+600/450) + Z | solo per quota -20 C (MESH), niente umidita' |
| Frame `.om` FM2 | T 850/500, RH 850/700, Z 1000/850/500 | un livello di T in meno dei punti |

---

## 4. Come si costruisce il profilo T/Td/Tw per punto (`scripts/quality/snow_profile.py`)

Modulo puro (solo standard library, nessuna rete, deterministico), `TOOL_VERSION 1.0.0`.
Costanti: `STANDARD_LEVELS_HPA = (850, 700, 500)`, `SNOW_TW_MAX_C = 0.5`,
`MIXED_TW_MAX_C = 1.5`, `STULL_RH_RANGE = (5, 99)`, `STULL_T_RANGE = (-20, 50)`,
`EARTH_RADIUS_M = 6371000`, `GEO_RATIO = 1.00122`,
`MODEL_SNOW_FRACTION_THRESHOLD = 0.5`.

### 4.1 Formulario

1. **Bulbo umido (Stull 2011, J. Appl. Meteorol. Climatol. 50, 2267-2269):**
   `Tw = T*atan(0.151977*sqrt(RH+8.313659)) + atan(T+RH) - atan(RH-1.676331)
   + 0.00391838*RH^1.5*atan(0.023101*RH) - 4.686035` (T in C, RH in %, limitato a
   [0, 100]). Valido per RH 5-99% e T -20..+50 C a ~1013 hPa. `stull_in_range`
   dichiara se il nodo cade fuori range.
2. **RH da T/Td** (Magnus 17,625 / 243,04, stessa coppia di `snow_estimate.py`):
   `RH = 100*exp(17.625*Td/(243.04+Td)) / exp(17.625*T/(243.04+T))`; inverso per Td.
3. **Quota geometrica dal geopotenziale:** `H = R*G/(1.00122*R - G)`,
   `R = 6.371.000 m` — stessa formula di `geoToMetres` nel client (differenza
   dalla formula fisica standard `R*G/(R-G)` documentata in `INDEX_FORMULAS.md`:
   fino a 7,1 m nel range usato, trascurabile contro la spaziatura dei livelli ~1,5-2,5 km).
4. **Nodo superficie:** quota `elevazione + 2 m` (altezza dello schermo termometrico
   a 2 m); pressione = `pressure_msl`.
5. **Nodi di pressione:** quota geometrica da geopotenziale; **scartati** se
   `quota <= elevazione + 2 m` (sotto il suolo) o se manca T o il geopotenziale;
   Td derivato da RH e RH derivato da Td se uno dei due manca; Tw solo se c'e' RH (o Td).
6. **Ordinamento** per quota crescente; ogni nodo: `source`, `pressure_hpa`,
   `height_m`, `temperature_c`, `dew_point_c`, `relative_humidity_pct`,
   `wet_bulb_c`, `tw_in_stull_range`, `is_surface`.

### 4.2 Funzioni del modulo

| Funzione | Ritorno |
| :--- | :--- |
| `stull_wet_bulb(t_c, rh_pct)` | Tw (C) o `None` |
| `stull_in_range(t_c, rh_pct)` | bool (range del paper) |
| `relative_humidity_from_dewpoint(t_c, td_c)` | RH % |
| `dew_point_from_rh(t_c, rh_pct)` | Td (C) |
| `geopotential_to_geometric_m(gph_m)` | quota geometrica ASL (m) |
| `build_vertical_profile(surface, levels)` | lista nodi ordinata (filtro sotto-suolo incluso) |
| `find_zero_crossings(nodes)` | attraversate di 0 C interpolate in quota (`direction`: `up_negative` = T>0 -> <=0) |
| `freezing_level_m(nodes)` | prima attraversata `>0 -> <=0` (zero termico "da sopra") o `None` |
| `find_warm_layers(nodes)` | strati con T>0 C sopra un nodo T<=0 C: base, sommita' (interpolate), spessore, T massima |
| `profile_summary(nodes)` | sintesi: n nodi, zero crossing, FL, strati caldi, profondita' strato freddo |
| `classify_phase(nodes, precip_mm, swe_mm, snow_fraction)` | fase + certezza + motivo (vedi `PRECIPITATION_PHASE_METHOD.md`) |
| `profile_inputs_from_point_hour(point, hour, model)` | estrazione `surface` + `levels` da `meteorisk-points.json` |
| `analyse_point_hour(point, hour, model)` | risultato completo (nodi, sintesi, fase) |
| `model_snow_fraction(swe_mm, precip_mm)` | `clip(SWE/precip, 0, 1)` o `None` |
| `tw_band(tw_c)` | `snow` / `mixed` / `rain` / `None` |

### 4.3 Esempio reale A — profilo senza attraversata (punto 69, SO, h=24, `best_match`)

Punto 69 (Sondrio, 1.709 m): il livello 850 hPa e' sotto il suolo e viene scartato.

| Nodo | Quota (m) | P (hPa) | T (C) | Td (C) | RH (%) | Tw (C) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| surface | 1.711,0 | 1.014,7 | -1,2 | -1,7 | 96 | -1,66 |
| 700 hPa | 2.978,8 | 700 | -7,3 | -7,3 | 100 | -7,48 |
| 500 hPa | 5.551,1 | 500 | -17,5 | — | — | — (nessuna RH) |

Zero crossing: 0; FL profilo: `None`; strati caldi: 0; profondita' strato freddo
3.840 m. Fase: `snow`, certezza `profile_consistent`, motivo
`tw_le_0.5_no_warm_layer` (T2 -1,2, Tw -1,66; SWE 0,6 mm / precip 0,7 mm,
`snow_fraction` 0,857; `freezing_level_height` del modello 1.550 m).

### 4.4 Esempio reale B — profilo con warm nose e precipitazione (punto 230, TO, h=70)

Punto 230 (Torino collina, 924 m): T2 -0,2 C, Tw -1,35 C, T850 +1,1 C, T700 -5,8 C,
T500 -20,1 C; P 0,7 mm, SWE 0,7 mm (`snow_fraction` 1,0).

| Nodo | Quota (m) | P (hPa) | T (C) | Td (C) | RH (%) | Tw (C) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| surface | 926,0 | 1.002,8 | -0,2 | -2,1 | 87 | -1,36 |
| 850 hPa | 1.335,0 | 850 | +1,1 | -3,0 | 74 | -1,05 |
| 700 hPa | 2.876,0 | 700 | -5,8 | -8,5 | 81 | -7,19 |
| 500 hPa | 5.444,0 | 500 | -20,1 | — | — | — (nessuna RH) |

Base strato caldo **988,9 m** (incrocio 0 C fra superficie e 850 hPa), sommita'
**1.580,4 m** (fra 850 e 700), spessore **591,5 m**, T massima **+1,1 C** a 1.335 m
(nodo 850 hPa). Lo 850 hPa e' sopra il suolo (1.335 m > 926 m): il livello si usa.
Zero termico del profilo = 1.580,4 m (campo del modello 1.700 m). Fase: **incerta**,
motivo `warm_nose_aloft` (con Tw <= 0,5 C e uno strato > 0 C sopra, la rifusione e
l'eventuale rigelo non sono distinguibili con 3 livelli: vedi
`PRECIPITATION_PHASE_METHOD.md` §3).

### 4.5 CLI

```
python -m scripts.quality.snow_profile --points data/latest/meteorisk-points.json \
    --point-id 230 --hour 70 --model best_match
python -m scripts.quality.snow_profile --point-id 0 --hour 0 --json
```

Stampa i nodi (quota, pressione, T, Td, RH, Tw), lo zero termico, gli strati caldi
con spessore e T massima, e la fase con certezza e motivo.

---

## 5. Strati caldi / warm nose (definizione, calcolo, misure)

**Definizione operativa usata:** uno strato con `T > 0 C` che poggia, verso il basso,
su almeno un nodo del profilo con `T <= 0 C` (il caso classico: superficie sotto
zero, livello di pressione sopra zero). Base e sommita' sono le quote delle isoterme
0 C interpolate linearmente fra i due nodi adiacenti; se lo strato arriva all'ultimo
nodo del profilo la sommita' e' `None` (`thickness_partial=true`).

**Misure su 22.032 profili `best_match` (snapshot):**

| Misura | Valore |
| :--- | ---: |
| Profili con warm nose | **227** (1,03%) |
| di cui con superficie T2 <= 0 C | **227** (0 con T2 > 0) |
| Profili con warm nose e precipitazione > 0 | **10** (0,258% delle 3.879 ore di precipitazione) |
| T massima nello strato caldo: min / mediana / p90 / max | 0,1 / **0,8** / 2,9 / **6,6** C |
| T massima >= 1 / 2 / 3 C | 110 / 37 / 22 profili |
| Spessore strato caldo: min / mediana / p90 / max | 14,3 / **560,9** / 1.968,8 / **2.390,4** m |
| Spessore >= 500 m / >= 1000 m | 120 / 67 profili |
| Profili con sommita' fuori profilo (parziali) | 0 |
| Attraversate dello zero: 0 / 1 / 2 | 1.893 / 19.912 / 227 |

**I 10 casi con warm nose e precipitazione (tutti `best_match`, tutti classificati
`uncertain / warm_nose_aloft`):**

| Punto | Sigla | Quota m | h | T2 C | T850 C | Tw C | P mm | SWE mm | sf | base m | sommita' m | spess. m | T max C |
| ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 72 | BL | 864 | 26 | -0,5 | 0,5 | -0,80 | 0,20 | 0,0 | 0,0 | 1.150,8 | 1.528,2 | 377,4 | 0,5 |
| 72 | BL | 864 | 29 | -0,2 | 0,6 | -0,42 | 0,15 | 0,0 | 0,0 | 1.002,9 | 1.527,3 | 524,4 | 0,6 |
| 72 | BL | 864 | 39 | -0,5 | 0,1 | -0,64 | 0,20 | 0,1 | 0,5 | 1.274,0 | 1.378,9 | 104,9 | 0,1 |
| 160 | BL | 1.380 | 29 | -0,5 | 0,1 | -0,88 | 0,08 | 0,08 | 1,0 | 1.403,3 | 1.427,5 | 24,2 | 0,1 |
| 160 | BL | 1.380 | 34 | -0,1 | 0,1 | -0,31 | 0,50 | 0,5 | 1,0 | 1.386,3 | 1.410,8 | 24,5 | 0,1 |
| 160 | BL | 1.380 | 35 | 0,0 | 0,2 | -0,21 | 0,60 | 0,6 | 1,0 | 1.382,0 | 1.427,2 | 45,2 | 0,2 |
| 230 | TO | 924 | 70 | -0,2 | 1,1 | -1,35 | 0,70 | 0,7 | 1,0 | 988,9 | 1.580,4 | 591,5 | 1,1 |
| 243 | BL | 1.325 | 48 | -0,3 | 0,5 | -0,52 | 0,10 | 0,0 | 0,0 | 1.337,9 | 1.431,0 | 93,1 | 0,5 |
| 243 | BL | 1.325 | 49 | -0,7 | 0,9 | -1,24 | 0,23 | 0,0 | 0,0 | 1.339,5 | 1.477,2 | 137,7 | 0,9 |
| 252 | BZ | 1.382 | 31 | 0,0 | 0,4 | -0,13 | 0,30 | 0,3 | 1,0 | 1.384,0 | 1.479,5 | 95,5 | 0,4 |

Lettura: sono **warm nose deboli e bassi** (massimo +1,1 C, spessore tipico 24-592 m,
punti fra 864 e 1.382 m): il livello caldo e' lo strato 850-hPa appena sopra lo
zero, non un'inversione da gelicidio. Con 4 dei 10 casi il modello da' `snow_fraction
= 0` (liquido) e con 6 da' neve: la contraddizione e' proprio il segnale che la fase
non e' certa. Un warm nose fra 850 e 700 hPa o fra 1000 e 850 hPa (sotto il primo
livello di pressione) **puo' non essere visto**: limite dichiarato.

---

## 6. Zero termico: profilo a 3 livelli contro `freezing_level_height` del modello

Confronto fra lo zero termico ricavato dal profilo filtrato (prima attraversata
`>0 -> <=0` interpolata fra nodi) e il campo `freezing_level_height` dello stesso
`best_match` (22.032 ore, 100% non nullo). Solo per le ore in cui il profilo
attraversa lo zero (20.139; 1.893 profili non attraversano: colonna tutta <= 0 o
tutta > 0, mentre il campo del modello esiste comunque).

| Misura | Valore |
| :--- | ---: |
| n (profili con attraversata e campo presente) | 20.139 |
| bias mediano (profilo - campo) | **-6,4 m** |
| \|diff\| mediana | **56,9 m** |
| \|diff\| p75 / p90 / p99 / max | 136,0 / **304,7** / 762,1 / **1.343,3 m** |
| entro 50 / 100 / 200 / 300 / 500 m | 46,36% / **66,7%** / 83,29% / **89,79%** / 95,9% |

Lo zero termico del campo del modello e' piu' fine della griglia verticale dei punti
(3 livelli): l'interpolazione lineare fra 2 m-850-700-500 hPa riproduce il campo
entro 100 m in 2 casi su 3 ed entro 300 m nel 90% (p90 305 m). I casi con errore
grande (> 500 m, ~4,1%) sono profili con inversione o gradiente forte fra due nodi
distanti. **Non e' una verifica indipendente**: profilo e campo vengono dallo stesso
modello; misura solo l'effetto della spaziatura verticale.

**Stull fuori range:** 890/22.032 Tw di superficie (4,0%) sono calcolati con RH > 99%
(nella pratica RH = 100%: tutti i casi `rh_gt_99=890`, `rh_lt_5=0`, `t_lt_minus20=0`);
nei nodi di pressione 3.533 nodi hanno RH = 100% (i `dew_point_*hPa` coincidono con
`temperature_*hPa`). Valori Tw di superficie: min -17,95 C, max 13,98 C.

---

## 7. Quota neve e fase: cosa fa il sistema oggi, cosa aggiunge il profilo

- **Quota neve statica** (`render_fm_webp.snow_level_grid`): FL dai soli T850/T500
  con `T1000*` stimata con gradiente fisso 6,5 K/km (solo ramo freddo), **meno 500 m**;
  nessuna umidita', nessun Tw, nessun rilevamento dello strato caldo. Nel client:
  `snow_possible` usa `FL_min - 500` arrotondato a 100 m (senza FL: quota > 800 m e
  Tmin < 0). I settori giornalieri (`__precip_snow_daily`) pubblicano
  `snow_min_altitude_m` (DEM dove il modello da' neve) e `sl_min_on_snow_m` = `FL-500`.
- **Fase del modello**: `snow_fraction = clip(SWE/precip, 0, 1)` (derivata, nostra) con
  soglia 0,5; il composito orario/giornaliero la usa per separare pioggia e neve.
- **Fase stimata radar** (`snow_estimate.py`): Tw a ~2 m da TEMP DPC + RH IDW;
  neve Tw <= 0,5, mista 0,5-1,5 C. **Nessun livello verticale.**
- **Cosa aggiunge il profilo** (`snow_profile.py`): Tw a ogni nodo, zero crossing,
  zero termico, strati caldi con spessore e T massima, fase con certezza e motivo
  (`snow` / `rain` / `mixed` / `uncertain` / `none`) e `certainty` (`profile_consistent`
  / `tw_band` / `provisional` / `uncertain`). Su `best_match`: 712 ore neve certa,
  80 miste, 2.978 pioggia, **109 incerte** (99 conflitto col modello + 10 warm nose);
  su `ecmwf_ifs` (profilo assente): 809 neve provvisoria, 125 mista provvisoria,
  4.835 pioggia provvisoria, 218 incerte (conflitto). Dettaglio completo in
  `docs/PRECIPITATION_PHASE_METHOD.md` e in `phase_audit` dell'audit.

---

## 8. Cosa e' fattibile con i dati attuali e cosa no

| Capacita' | Fattibile oggi? | Dati necessari | Note |
| :--- | :--- | :--- | :--- |
| Profilo T/Td/RH/Tw per punto (306 x 72 h, `best_match`) | **Si'** (fatto, `snow_profile.py`) | 3 livelli 850/700/500 + superficie | 268/306 punti hanno 3 livelli in tutte le ore; 72 ore = 3 giorni |
| Zero termico dal profilo, confronto col campo | **Si'** | T + Z 850/700/500 | errore mediano 57 m, p90 305 m (§6) |
| Rilevamento warm nose e spessore | **Si'**, con risoluzione ~1,5-2,5 km | T + Z ai livelli | 227 profili; strati sottili fra i livelli possono sfuggire |
| Fase con certezza e fase incerta | **Si'** (`classify_phase`) | T2/RH2/Td2 + livelli + SWE/precip | vedi `PRECIPITATION_PHASE_METHOD.md` |
| Classificare neve granulosa / gelicidio (ice pellets / freezing rain) | **No** | almeno 4-5 livelli sotto 700 hPa + Tw/umidita' | con 3 livelli si finisce in `uncertain / warm_nose_aloft` |
| Profilo verticale su `ecmwf_ifs` | **No** | livelli di pressione + FL | 0/22.032 ore |
| Profilo nei frame `.om` (griglia) | **Parziale** | T 850/500, RH 850/700, Z 1000/850/500 | manca T700; nessun Tw verticale |
| Wet-bulb verticale "vero" a tutti i livelli | **No** | RH a 500 hPa (manca) | Tw ai nodi 850/700 (RH) e 500 (senza) |
| Raffreddamento evaporativo / calore latente | **No** | modello micro-fisico / colonna satura | oggi non stimato; la letteratura (ARPAV, MeteoSwiss) lo cita come causa di abbassamento della quota |
| Profilo verticale nel client (grafico o tabella) | **No** (non esposto) | payload punti gia' presente | proposta P1 §8.1 |
| Validazione statistica della fase (POD/FAR/CSI) | **No** | archivio (punto, ora, profilo, fase, METAR, neve al suolo) | snapshot asciutto: METAR 0 nevicate, `snow_est` 0 pixel di precipitazione (§9) |

### 8.1 Proposta di output verticale (per un intervento successivo sul client; qui non applicata)

Per ogni punto/orario (o per il punto selezionato) mostrare un profilo verticale con:
asse quota (m) 0-6.000, nodi a superficie/850/700/500 hPa con **T** (linea), **Tw**
(linea tratteggiata), quota dello **zero termico** (linea orizzontale), fascia
**sopra** (T>0) e **sotto** (T<=0) lo zero colorate diversamente (non con i colori
di pericolo), **strato caldo** evidenziato con spessore e T massima, e una **frase
sintetica** della classificazione (es. «neve: Tw -1,7 C, nessuno strato caldo»;
«fase incerta: strato caldo +1,1 C fra 989 e 1.580 m»). Il nodo di superficie va
marcato con la quota del punto (elevazione + 2 m). Dati gia' disponibili nel payload
punti per `best_match`; per `ecmwf_ifs` mostrare solo T2/Tw di superficie con
l'etichetta «profilo verticale non disponibile».

---

## 9. Separazione osservato / stimato (stato misurato)

| Prodotto | Tipo | File / campo | Snapshot | Etichetta nel payload |
| :--- | :--- | :--- | :--- | :--- |
| METAR/SPECI tempo presente | **OSSERVAZIONE diretta** | `data/latest/snow_metar.json` | 99 stazioni, 52 fresche (<= 90 min), **0 neve / 0 mista**, 0 scartate QC | "OSSERVAZIONE diretta (tempo presente WMO), non stima." |
| Altezza neve / neve fresca stazioni | **OSSERVAZIONE al suolo** | `data/stations/latest.json` (`snow_depth_m`, `fresh_snow_depth_m`) | 4.878 stazioni (25 reti); `snow_depth_m` 160 non nulli, **143 > 0** (max 1,2 m); `fresh_snow_depth_m` 15, **10 > 0** (max 0,19 m, `sir-toscana`) | campi stazione; non e' fase in corso |
| Neve stimata radar + T/RH | **STIMA** | `data/radar/snow_est.json` + `snow_est.webp` | `available: true`, 0 pixel di precipitazione allo slot (03:27Z): 0 neve / 0 mista | "STIMA — non osservazione"; avvertenza "i fiocchi non si osservano" |
| Nowcast neve | **STIMA (T2m)** | `data/radar/nowcast.json -> snow` | `method: temperature_threshold`, soglia 1,5 C, 17 lead con pixel, 0 pixel neve/mista | "stima da temperatura 2 m, non classificazione di fase: la fase dipende dal profilo verticale." |
| SWE / `snow_fraction` / weathercode | **PREVISIONE (modello)** | `data/latest/meteorisk-points.json` | `best_match`: SWE>0 in 742 ore, `snow_fraction >= 0,5` in 721; `ecmwf_ifs`: 859 / 823 | campi modello |
| Quota neve `FL - 500 m` | **STIMA statica** | renderer `__precip_snowlevel` / `__precip_snow_daily`; client `snow_possible` | offset 500 m; senza FL quota > 800 m | testi "FL - 500", "STIMA/EURISTICA NON VALIDATA" |

L'audit verifica che le etichette di separazione esistano davvero
(`observations_vs_estimates.summary.labels_verified`: 4/4 `true`).

---

## 10. Stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Inventario misurato di cio' che esiste per neve e fase (moduli, soglie, payload, client) | **COMPLETATO E VERIFICATO** |
| Modulo profilo verticale (T/Td/RH/Tw, zero crossing, strati caldi) + test | **COMPLETATO E VERIFICATO** |
| Classificazione della fase con certezza e motivi + test | **COMPLETATO E VERIFICATO** |
| Audit macchina-leggibile `docs/SNOW_PROFILE_AUDIT.json` + script + test | **COMPLETATO E VERIFICATO** |
| Documenti `SNOW_PROFILE_ENGINE.md` e `PRECIPITATION_PHASE_METHOD.md` | **COMPLETATO E VERIFICATO** |
| Separazione osservato (METAR, neve al suolo) vs stimato (snow_est, nowcast snow, SWE modello, quota FL-500) nei payload | **COMPLETATO E VERIFICATO** |
| Profilo verticale completo (livelli 925/800/600/400 hPa, umidita' a tutti i livelli) nel dataset puntuale | **BLOCCATO DA DATI MANCANTI** |
| Livelli di pressione e `freezing_level_height` su ECMWF IFS | **BLOCCATO DA DATI MANCANTI** |
| Profilo verticale / Tw / fase incerta esposti nel client HTML | **NON IMPLEMENTATO** |
| Validazione della fase contro METAR/neve al suolo (POD/FAR/CSI, taratura soglie) | **BLOCCATO DA DATI MANCANTI** |
| Classificazione neve granulosa / gelicidio dal profilo | **BLOCCATO DA DATI MANCANTI** |
| Filtro dei livelli sotto il suolo applicato anche nei consumatori esistenti (renderer, snow_est, environment) | **NON IMPLEMENTATO** |
| Uso di Tw/umidita' nella quota neve del renderer (oggi FL - 500 m statica, T1000* con 6,5 K/km) | **NON IMPLEMENTATO** |

---

## 11. Limiti dichiarati

1. **Fotografia, non campione:** i file live valgono per gli sha256 in
   `generated_from.inputs`; lo snapshot e' notturno e asciutto (`snow_est` 0 pixel
   di precipitazione, METAR 0 stazioni con neve). I casi di fase vengono dai 306
   punti x 72 h del modello.
2. **Solo 3 livelli di temperatura** (850/700/500 hPa) e **2 di umidita'**
   (850/700 hPa), solo `best_match`; `ecmwf_ifs` ha 0 livelli. Risoluzione verticale
   ~1,5-2,5 km: strati caldi o freddi sottili possono non essere visibili.
3. **Stull 2011** e' valido per RH 5-99% e T -20..+50 C a ~1013 hPa; applicato ai
   livelli di pressione senza correzione di pressione (approssimazione dichiarata);
   a RH = 100% (890 Tw di superficie, 3.533 nodi in quota) e' fuori dal range
   dichiarato del paper (errore piccolo, ma dichiarato).
4. **Zero termico del profilo** e' interpolato linearmente fra nodi e filtrato sotto
   il suolo; il confronto col campo del modello non e' una verifica indipendente
   (stessa fonte) e misura solo l'effetto della spaziatura.
5. **Warm nose** rilevato solo fra i nodi disponibili (superficie, 850, 700, 500 hPa):
   uno strato caldo interamente fra due livelli o sotto il primo livello di pressione
   puo' sfuggire; la base/sommita' sono interpolazioni lineari.
6. **Nessuna classificazione di neve granulosa / gelicidio** e nessuna stima di
   raffreddamento evaporativo o calore latente.
7. **Audit statico:** non esegue il motore radar ne' il browser; l'HTML e' letto come
   testo (conteggi) e i sorgenti via AST (nessuna importazione).

---

## 12. Riproduzione

```
python -m scripts.quality.snow_profile_audit --out docs/SNOW_PROFILE_AUDIT.json
python -m pytest scripts/tests/test_snow_profile.py scripts/tests/test_snow_profile_audit.py -q
python -m scripts.quality.snow_profile --point-id 230 --hour 70 --model best_match
```

L'audit e' deterministico (due esecuzioni producono lo stesso JSON byte per byte);
`docs/SNOW_PROFILE_AUDIT.json` e' il file committato e corrisponde allo snapshot
descritto in `generated_from`.
