# PRECIPITATION_PHASE_METHOD - Metodo di classificazione della fase della precipitazione: soglie, Tw, snow_fraction, fase incerta, osservato/stimato (Intervento 10, §10)

**Data:** 2026-12-30.
**Documento del disciplinare:** *MeteoRisk Italia Next - Disciplinare tecnico-scientifico
degli interventi prioritari*, **§10 Profilo verticale per la neve** (10.2 fasi: neve,
pioggia, pioggia mista, neve granulosa o altre forme, fase incerta; 10.4 separazione
osservazioni/stime).
**Ambito:** MeteoRisk Light (questo repository).
**Snapshot misurato:** `main` `f7ec46e2aa90081e7ef4a1332ccda0b134c46f5c` (2026-12-30T03:33:46Z),
client **1.3.2.27** (BUILD 290), `data/latest/meteorisk-points.json` generato
`2026-12-30T02:04:58Z` (306 punti x 2 modelli x 72 h).
**Misure:** tutte le cifre vengono da `docs/SNOW_PROFILE_AUDIT.json` (schema
`meteorisk.snow_profile_audit/1`, sha256 e byte in `generated_from`) o dai file
citati; il metodo vive in `scripts/quality/snow_profile.py` (funzione
`classify_phase`).
**Documento complementare:** `docs/SNOW_PROFILE_ENGINE.md`.

---

## 1. Scopo e principi

Il §10 chiede di migliorare la stima della fase della precipitazione sapendo che
**la sola temperatura al suolo non basta**: la fase dipende da cosa succede lungo la
colonna (fusione in uno strato caldo, rigelo in uno strato freddo sotto, umidita' e
bulbo umido).

Regole seguite, coerenti con il disciplinare (§0, §15):

1. **Nessuna fase certa se il profilo non la sostiene**: se manca il profilo la
   classificazione e' `provisional` (solo superficie); se le prove si contraddicono o
   c'e' uno strato caldo sopra uno freddo la fase e' `uncertain`.
2. **Non inventare dati**: nessun livello interpolato dove non esiste; i livelli di
   pressione sotto il suolo (quota <= elevazione + 2 m) sono scartati.
3. **Nessuna probabilita'**: il metodo restituisce classi discrete + la certezza e il
   motivo, non probabilita' calibrate (non esistono etichette verificate per
   calibrarle).
4. **Osservato e stimato separati**: METAR/SPECI e neve al suolo sono osservazioni;
   `snow_est`, nowcast snow, SWE/`snow_fraction` del modello e `FL-500` sono stime o
   previsioni; le etichette nei payload sono verificate dall'audit (§5).
5. **Soglie dichiarate come scelte**: le soglie Tw 0,5 / 1,5 C sono di letteratura
   (NWS WR TA1901; Casellas et al. 2021; You et al. 2021) e **non calibrate
   sull'Italia**; la soglia `snow_fraction` 0,5 e' una scelta ingegneristica.

---

## 2. Cosa esiste oggi (metodi di fase nel sistema, misurati)

| Dove | Regola di fase | Soglie / costanti | Livelli usati | Limite dichiarato |
| :--- | :--- | :--- | :--- | :--- |
| `scripts/radar_engine/snow_estimate.py` (`classify_snow`) | `precip = SRI > 0,1 mm/h`; `Tw = Stull 2011(T, RH)` a ~2 m; **neve** `Tw <= 0,5 C`, **mista** `0,5 < Tw <= 1,5 C`, altrimenti nessun pixel | `SRI_MIN_MMH=0.1`, `SNOW_TW_MAX_C=0.5`, `MIXED_TW_MAX_C=1.5`, `RH_CUTOFF_KM=100`, griglia 1.500 m | solo T/RH ~2 m (TEMP DPC + RH IDW dei 306 punti) | "STIMA — non osservazione"; SRI e' mm/h di pioggia; soglie non calibrate sull'Italia; nessun profilo |
| `mri-light-1.3.2.27.html` (`SnowIceBadge` 3.2.0) | `snow_fraction = clip(SWE/precip, 0, 1)`; **neve** se accumulo SWE 24 h (solo ore con T <= 0) supera le soglie per fascia; `snow_possible` (badge, nessun accumulo) se T <= 0, precip > 0, Tmin <= 0, `snow_fraction < 0,5` e quota >= `FL_min - 500 m` | `snowFractionMin=0.5`, `liquidSnowFractionMax=0.5`, `freezingLevelOffsetM=500`, `minElevationNoFlM=800`, fasce 800/1200 m: 2/5/15/30, 5/15/30/50, 10/30/50/70 cm/24 h, `1 mm SWE ~ 1 cm` | T2m, Tmin, FL, SWE, precip, weathercode | `snow_possible` e' "STIMA/EURISTICA NON VALIDATA"; nessun Tw, nessun profilo |
| `scripts/forecast_v2/render_fm_webp.py` (`precip_snow_fields`) | `snow = SWE` se `snow_fraction >= 0,5` e `SWE > 0`, altrimenti 0; `rain = max(P - SWE, 0)` fuori maschera (orario) oppure `P - snow` (giornaliero, conservativo) | `snow_fraction_threshold=0.5`, `snow_level_offset_m=500.0` | `snow_fraction` derivata da SWE/precip; quota `snow_level_grid` da T850/T500/Z1000/850/500 | nessuna umidita', nessun Tw, nessun warm nose |
| `scripts/radar_engine/nowcast_field.py -> snow` | `snow_pixels` dove T2m < soglia; `mixed_pixels` fascia; `method: temperature_threshold` | `threshold_c=1.5`, testate `[1.0, 1.5, 2.0]` | solo T2m (best_match IDW) | testo: "stima da temperatura 2 m, non classificazione di fase: la fase dipende dal profilo verticale" |
| `scripts/stations/fetch_snow_metar.py` | tempo presente WMO: `SN`/`SG` = neve, `RASN`/misti = mista; QC `Tw = Stull 2011(T, RH) <= 2,5 C`; freschezza <= 90 min | `TW_MAX_C=2.5`, `MAX_AGE_MIN=90`, `T_PARTIAL_MAX_C=2.0` | solo 2 m (METAR) | **OSSERVAZIONE diretta**, non stima; rete rada (~70-99 stazioni) |
| `data/latest/meteorisk-points.json` (`weathercode`) | codici 71/73/75/77/85/86 = neve | — | — | usato nel badge come indizio, **non** come prova di fase: incoerente con SWE (§4.3) |
| `scripts/quality/snow_profile.py` (nuovo, questo intervento) | vedi §3 | Tw 0,5/1,5 C, `snow_fraction` 0,5, warm nose T>0 sopra T<=0 | superficie + 850/700/500 hPa (con filtro sotto-suolo) | fase + certezza + motivo; `uncertain` documentato |

---

## 3. Metodo implementato (`snow_profile.classify_phase`)

### 3.1 Input

- `nodes`: profilo verticale da `build_vertical_profile` (nodo superficie a
  `elevazione + 2 m`, nodi di pressione 850/700/500 hPa **solo se sopra il suolo**;
  ogni nodo con T, Td, RH, Tw).
- `precip_mm`: precipitazione del passo (colonna `precipitation`).
- `swe_mm`: acqua equivalente nevosa (colonna `snowfall_water_equivalent`).
- `snow_fraction`: se assente e' derivata `clip(SWE/precip, 0, 1)`.

### 3.2 Albero di decisione (in ordine)

1. **`precip` mancante** -> `uncertain`, motivo `precipitation_missing`.
2. **`precip <= 0`** -> `none` (asciutto, fuori dalla classificazione di fase).
3. **Nodo di superficie assente** -> `uncertain`, `surface_temperature_missing`.
4. **Tw di superficie non calcolabile** (manca RH e Td) -> `uncertain`,
   `surface_humidity_missing`.
5. **Banda termica di superficie** (`tw_band`):
   - `Tw <= 0,5 C` -> banda **neve**
   - `0,5 < Tw <= 1,5 C` -> banda **mista**
   - `Tw > 1,5 C` -> banda **pioggia**
6. **Warm nose**: `find_warm_layers(nodes)` — esiste uno strato con T > 0 C sopra
   un nodo con T <= 0 C?
7. **Fase del modello** (evidenza separata): `snow_fraction = clip(SWE/precip, 0, 1)`;
   `model_phase = snow` se `>= 0,5`, `liquid` altrimenti (se `snow_fraction` non
   disponibile ma SWE e precip si': `snow` se SWE > 0).
8. **Classificazione**:

| Banda Tw | warm nose | conflitto col modello | Esito | Certezza | Motivo |
| :--- | :--- | :--- | :--- | :--- | :--- |
| neve (Tw <= 0,5) | **si'** | — | **`uncertain`** | `uncertain` | `warm_nose_aloft` |
| neve | no | **si'** (`model_phase = liquid`) | **`uncertain`** | `uncertain` | `model_phase_conflict` |
| neve | no | no | **`snow`** | `profile_consistent` se c'e' >= 1 livello sopra il suolo, altrimenti `provisional` | `tw_le_0.5_no_warm_layer` / `no_vertical_profile` |
| mista (0,5 < Tw <= 1,5) | — | — | **`mixed`** | `tw_band` se c'e' profilo, altrimenti `provisional` | `tw_mixed_band` |
| pioggia (Tw > 1,5) | — | **si'** (`model_phase = snow`) | **`uncertain`** | `uncertain` | `model_phase_conflict` |
| pioggia | — | no | **`rain`** | `tw_band` se c'e' profilo, altrimenti `provisional` | `tw_gt_1.5` / `tw_gt_1.5_no_vertical_profile` |

9. **Conflitto col modello**: per la banda neve e' `snow_fraction < 0,5` (il modello
   da' precipitazione liquida dove il criterio termico dice neve); per la banda
   pioggia e' `snow_fraction >= 0,5` (il modello da' neve dove il criterio termico
   dice pioggia). Per la banda mista entrambe le fasi del modello sono compatibili:
   niente conflitto.

### 3.3 Classi e perche'

| Classe | Significato | Perche' cosi' |
| :--- | :--- | :--- |
| `snow` | neve | Tw di superficie <= 0,5 C e nessuno strato caldo sopra: la colonna non offre un livello dove il fiocco possa fondere completamente |
| `mixed` | pioggia mista (neve bagnata) | Tw in banda 0,5-1,5 C: fascia di transizione; la convezione del sistema `snow_estimate.py` (stesse soglie) |
| `rain` | pioggia | Tw > 1,5 C: nessuna evidenza di fase solida (e il modello non da' neve) |
| `uncertain` | **fase incerta** | prove contraddittorie o insufficienti: warm nose (`warm_nose_aloft`), conflitto superficie/modello (`model_phase_conflict`), dati mancanti (umidita'/temperatura/precip) |
| `none` | asciutto | nessuna precipitazione da classificare |

**Neve granulosa (ice pellets) e gelicidio (freezing rain)**: **non emessi**. Per
distinguerli servono lo spessore e la temperatura dello strato caldo (fusione) e di
quello freddo sotto (rigelo), con almeno 4-5 livelli sotto i 700 hPa: con i 3 livelli
disponibili (850/700/500 hPa, ~1,5-2,5 km di spaziatura) una classificazione
"appropriata" non e' possibile. I casi con warm nose sopra superficie sotto zero
finiscono in `uncertain / warm_nose_aloft`: e' li' che vanno cercati gelicidio e
neve granulosa quando ci saranno dati e osservazioni per farlo.

### 3.4 Perche' "provisional" e non "snow certo" senza profilo (ECMWF IFS)

Su `ecmwf_ifs` i 306 punti hanno **0/22.032** valori di pressione e
`freezing_level_height` null: resta solo la superficie. Il metodo restituisce
comunque la classe di superficie (`snow`/`mixed`/`rain`) ma con
`certainty="provisional"` (certezza **provvisoria**): non e' dichiarata certa perche'
uno strato caldo non e' verificabile. Il caso `model_phase_conflict` resta `uncertain`
anche senza profilo (il conflitto e' fra criterio termico di superficie e
`snow_fraction` del modello).

### 3.5 Formulario e soglie

- **Tw di superficie** = `Stull 2011(T2m, RH2m)`; RH da `relativehumidity_2m` o, se
  manca, da `dew_point_2m` + `temperature_2m` (Magnus 17,625/243,04). Lo stesso Tw
  e' calcolato a ogni nodo con RH/Td disponibili (850 e 700 hPa).
- **Soglie Tw**: 0,5 C (neve) e 1,5 C (mista): valori di letteratura, **non
  calibrati sull'Italia**; sono le stesse di `snow_estimate.py`.
- **Warm nose**: `T > 0 C` in un nodo sopra almeno un nodo con `T <= 0 C`; base e
  sommita' interpolate linearmente; spessore e T massima riportati nel campo
  `warm_layers`.
- **Fase modello**: `snow_fraction = clip(SWE/precip, 0, 1)`, soglia 0,5 (stessa di
  `precip_snow_fields` del renderer).
- **Geopotenziale -> quota**: `H = R*G/(1.00122*R - G)` (formula del client).

---

## 4. Cosa dicono i numeri (misurati, snapshot 2026-12-30)

### 4.1 `best_match` — 22.032 ore-punto (306 punti x 72 h)

- Ore con precipitazione > 0: **3.879**; ore con SWE > 0: **742**.
- Bande Tw di superficie sulle ore di precipitazione: **neve 821, mista 80, pioggia 2.978**.
- Classificazione del metodo:

| Classe | Ore | Certezza |
| :--- | ---: | :--- |
| `snow` | **712** | `profile_consistent` 712 |
| `mixed` | **80** | `tw_band` 80 |
| `rain` | **2.978** | `tw_band` 2.978 |
| `uncertain` | **109** | `uncertain` 109 |
| `none` (asciutto) | 18.153 | — |

- **Fase incerta (109 = 2,8% delle ore di precipitazione)**:
  - `model_phase_conflict` **99**: banda neve ma modello liquido (`snow_fraction < 0,5`).
    Dettaglio: T2 <= 0 e SWE = 0 in 30 ore; T2 <= 0 e `snow_fraction < 0,5` in 11;
    T2 > 0 e SWE = 0 in 51; T2 > 0 e `snow_fraction < 0,5` in 7 (30+11+51+7 = 99).
  - `warm_nose_aloft` **10** (tabella in §4.2): 6 con `snow_fraction >= 0,5` (modello
    neve) e 4 con SWE = 0 (`snow_fraction` 0, modello liquido).
- Confronto con la fase del modello (`snow_fraction >= 0,5` = `snow`, altrimenti `liquid`):

| Metodo \ Modello | `snow` | `liquid` |
| :--- | ---: | ---: |
| `snow` | 712 | 0 |
| `mixed` | 3 | 77 |
| `rain` | 0 | 2.978 |
| `uncertain` | 6 | 103 |

- Confronto col `weathercode` del modello (neve = 71/73/75/77/85/86):

| Metodo \ weathercode | neve | non neve |
| :--- | ---: | ---: |
| `snow` | 702 | 10 |
| `mixed` | 5 | 75 |
| `rain` | 0 | 2.978 |
| `uncertain` | 53 | 56 |

### 4.2 I 10 casi con warm nose e precipitazione (`best_match`)

| Punto | Sigla | Quota m | h | T2 | T850 | Tw | P mm | SWE mm | sf | strato caldo (m) | T max | esito |
| ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | :--- |
| 72 | BL | 864 | 26 | -0,5 | 0,5 | -0,80 | 0,20 | 0,0 | 0,0 | 1.150,8-1.528,2 (377 m) | 0,5 | uncertain / warm_nose_aloft |
| 72 | BL | 864 | 29 | -0,2 | 0,6 | -0,42 | 0,15 | 0,0 | 0,0 | 1.002,9-1.527,3 (524 m) | 0,6 | uncertain / warm_nose_aloft |
| 72 | BL | 864 | 39 | -0,5 | 0,1 | -0,64 | 0,20 | 0,1 | 0,5 | 1.274,0-1.378,9 (105 m) | 0,1 | uncertain / warm_nose_aloft |
| 160 | BL | 1.380 | 29 | -0,5 | 0,1 | -0,88 | 0,08 | 0,08 | 1,0 | 1.403,3-1.427,5 (24 m) | 0,1 | uncertain / warm_nose_aloft |
| 160 | BL | 1.380 | 34 | -0,1 | 0,1 | -0,31 | 0,50 | 0,5 | 1,0 | 1.386,3-1.410,8 (25 m) | 0,1 | uncertain / warm_nose_aloft |
| 160 | BL | 1.380 | 35 | 0,0 | 0,2 | -0,21 | 0,60 | 0,6 | 1,0 | 1.382,0-1.427,2 (45 m) | 0,2 | uncertain / warm_nose_aloft |
| 230 | TO | 924 | 70 | -0,2 | 1,1 | -1,35 | 0,70 | 0,7 | 1,0 | 988,9-1.580,4 (592 m) | 1,1 | uncertain / warm_nose_aloft |
| 243 | BL | 1.325 | 48 | -0,3 | 0,5 | -0,52 | 0,10 | 0,0 | 0,0 | 1.337,9-1.431,0 (93 m) | 0,5 | uncertain / warm_nose_aloft |
| 243 | BL | 1.325 | 49 | -0,7 | 0,9 | -1,24 | 0,23 | 0,0 | 0,0 | 1.339,5-1.477,2 (138 m) | 0,9 | uncertain / warm_nose_aloft |
| 252 | BZ | 1.382 | 31 | 0,0 | 0,4 | -0,13 | 0,30 | 0,3 | 1,0 | 1.384,0-1.479,5 (96 m) | 0,4 | uncertain / warm_nose_aloft |

Sono warm nose **deboli** (T max 0,1-1,1 C) e in prevalenza **sottili** (24-138 m
in 7 casi, 377-592 m in 3): con la spaziatura dei livelli ~1,5 km la loro esistenza
e' un'indicazione, non una misura di spessore affidabile. 6 casi su 10 hanno
`snow_fraction >= 0,5` (il modello da' neve), 4 hanno `snow_fraction = 0` (liquido).

### 4.3 `ecmwf_ifs` — 22.032 ore-punto, profilo assente

- Ore con precipitazione > 0: **5.987**; SWE > 0: **859**.
- Bande Tw: neve 1.022, mista 125, pioggia 4.840.
- Classi: `snow` 809 (`provisional`), `mixed` 125 (`provisional`), `rain` 4.835
  (`provisional`), `uncertain` **218** (`model_phase_conflict`: 213 neve-band vs
  liquido, 5 pioggia-band vs neve), `none` 16.045.
- **Nessun** warm nose rilevabile (0 livelli). Confronto col modello: `snow|snow` 809,
  `rain|liquid` 4.835, `mixed|liquid` 116, `mixed|snow` 9, `uncertain|liquid` 213,
  `uncertain|snow` 5.

### 4.4 Incoerenze misurate tra fonti di fase (tutte le ore)

| Incoerenza | `best_match` | `ecmwf_ifs` |
| :--- | ---: | ---: |
| Ore con precipitazione > 0 | 3.879 | 5.987 |
| Ore con SWE > 0 | 742 | 859 |
| Ore con `snow_fraction >= 0,5` (su precip > 0) | 721 | 823 |
| **T2 > 0 C con SWE > 0** | **56** | **85** |
| T2 > 0 C con `snow_fraction >= 0,5` | 46 | 68 |
| T2 <= 0 C con precip > 0 | 720 | 891 |
| T2 <= 0 C con precip > 0 e SWE = 0 | 34 | 120 |
| T2 <= 0 C con precip > 0 e `snow_fraction < 0,5` | 45 | 136 |
| `weathercode` neve (tutte le ore) | 827 | 859 |
| `weathercode` neve con SWE = 0 | **106** | 0 |
| `weathercode` neve con T2 > 0 | 69 | 85 |
| SWE > 0 con `weathercode` non neve | 21 | 0 |
| `weathercode` neve con precip > 0 e `snow_fraction < 0,5` | 51 | 33 |
| T2 > 0 C con Tw <= 0,5 C oppure T2 <= 0 C con Tw > 1,5 C (su precip > 0) | 101 | 131 |

Lettura: il `weathercode` del modello **non e' una prova di fase** (106 ore con codice
neve e SWE = 0 in `best_match`; 51 ore con codice neve e `snow_fraction < 0,5`).
Le 56 ore con T2 > 0 e SWE > 0 sono il caso in cui il modello da' neve con
temperatura di superficie positiva: 46 hanno `snow_fraction >= 0,5` e 10 no.

### 4.5 Profilo: warm nose e zero termico (dettaglio in `SNOW_PROFILE_ENGINE.md`)

- Warm nose: 227/22.032 profili (1,03%), tutti con T2 <= 0 C; 10 con precipitazione.
  T max mediana 0,8 C (p90 2,9, max 6,6); spessore mediano 560,9 m (p90 1.968,8,
  max 2.390,4); >= 500 m in 120 profili, >= 1.000 m in 67.
- Zero termico del profilo vs `freezing_level_height` (`best_match`): n 20.139,
  mediana |diff| 56,9 m, p90 304,7 m, entro 100 m 66,7%, entro 300 m 89,79%.
  1.893 profili non attraversano lo zero (colonna tutta <= 0 o tutta > 0).

---

## 5. Separazione osservato / stimato

| Categoria | Prodotto | File / campo | Snapshot | Etichetta verificata |
| :--- | :--- | :--- | :--- | :--- |
| **OSSERVAZIONE diretta** | METAR/SPECI (tempo presente WMO) | `data/latest/snow_metar.json` | 99 stazioni, 52 fresche (<= 90 min), **0 neve / 0 mista**, 0 scartate QC; QC Tw <= 2,5 C | "OSSERVAZIONE diretta (tempo presente WMO), non stima." |
| **OSSERVAZIONE al suolo** | altezza neve / neve fresca stazioni | `data/stations/latest.json` (`snow_depth_m`, `fresh_snow_depth_m`) | 4.878 stazioni (25 reti); `snow_depth_m` 160 non nulli, **143 > 0** (max 1,2 m); `fresh_snow_depth_m` 15, **10 > 0** (max 0,19 m, `sir-toscana`) | campi stazione (osservazione di accumulo, non fase in corso) |
| **STIMA** | neve radar + T/RH (`snow_est`) | `data/radar/snow_est.json` + `snow_est.webp` | `available: true`, 0 pixel di precipitazione allo slot 03:27Z -> 0 neve / 0 mista | "STIMA — non osservazione" |
| **STIMA** | nowcast snow (T2m < 1,5 C) | `data/radar/nowcast.json -> snow` | `method: temperature_threshold`, soglia 1,5 C, 17 lead con pixel (18 in `lead_hours`), 0 pixel neve/mista | "stima da temperatura 2 m, non classificazione di fase: la fase dipende dal profilo verticale." |
| **PREVISIONE** | SWE / `snow_fraction` / weathercode | `data/latest/meteorisk-points.json` | `best_match` 742 SWE>0 / 721 `sf>=0,5`; `ecmwf_ifs` 859 / 823 | campi modello |
| **STIMA statica** | quota neve `FL - 500 m` | renderer `__precip_snowlevel` / `__precip_snow_daily`, client `snow_possible` | offset 500 m; senza FL quota > 800 m | "FL - 500", "STIMA/EURISTICA NON VALIDATA" |

`observations_vs_estimates.summary.labels_verified`: `snow_est_label_is_stima_non_osservazione`,
`snow_metar_declares_observation`, `nowcast_snow_note_declares_not_phase_classification`,
`model_phase_is_derived_from_swe_precip` = tutte `true`.

Nota: l'osservazione diretta di fase (METAR) e l'osservazione di neve al suolo
(`snow_depth_m`) **non vanno fuse**: la prima dice se sta nevicando ora in una
stazione, la seconda dice quanta neve c'e' a terra (accumulo, non fase). Anche i
pixel `snow_est` sono una stima (radar + T/RH) e non un'osservazione: il payload lo
dichiara.

---

## 6. Limiti e validazione: cosa e' dimostrato e cosa no

### 6.1 Cosa e' dimostrato (misurato)

- Il metodo e' **deterministico** e riproducibile: 44.064 chiamate su 306 punti x 72 h
  x 2 modelli nello snapshot, esiti in `phase_audit`.
- Le classi coprono le ore di precipitazione con somme esatte: `best_match`
  712+80+2.978+109 = 3.879; `ecmwf_ifs` 809+125+4.835+218 = 5.987.
- Le incoerenze fra fonti di fase sono misurate (§4.4), non stimate.
- Le etichette osservato/stimato esistono nei payload (4/4 verificate).
- Il filtro dei livelli sotto il suolo cambia i profili: 2.268 ore-punto (850 hPa) +
  72 (700 hPa) sarebbero valori estrapolati; senza filtro sarebbero falsi warm nose
  alpini.

### 6.2 Cosa NON e' dimostrato

- **Accuratezza della classificazione**: non esiste uno snapshot con precipitazione
  osservata simultanea (METAR 0 stazioni con neve, `snow_est` 0 pixel di
  precipitazione): **POD, FAR, CSI non sono calcolati**. Le soglie 0,5/1,5 C non sono
  calibrate sull'Italia.
- **Validita' della fascia mista** e della regola `snow_fraction >= 0,5`: scelte,
  non verificate.
- **Classificazione di ice pellets / freezing rain**: non emessa (dati
  insufficienti); i 10 casi con warm nose e precipitazione sono marcati `uncertain`,
  non classificati.
- **Stull 2011 a pressione ridotta**: la formula e' tarata a ~1013 hPa; applicata a
  850/700/500 hPa senza correzione di pressione (errore atteso modesto ma non
  quantificato qui).
- **Rappresentativita' verticale**: 3 livelli (850/700/500 hPa) + superficie;
  `ecmwf_ifs` senza livelli. 28 punti alpini non hanno mai l'850 hPa sopra il suolo
  e 1 punto non ha mai il 700 hPa.
- **Fisiologia del raffreddamento evaporativo / fusione**: non stimata; la
  letteratura (ARPAV, MeteoSwiss, Minder et al. 2011) la indica come causa di
  abbassamenti anche di 200-700 m della quota neve (in `work_precipsnow2/REPORT.md`
  i riferimenti).

### 6.3 Cosa servirebbe per validare (protocollo minimo, non ancora eseguito)

1. **Archivio per (punto, ora)**: profilo (nodi T/Td/RH/Tw), `snow_fraction`,
   `snow_possible`, classe e certezza del metodo; + esito METAR piu' vicino
   (distanza, freschezza) e `snow_depth_m` (delta 24 h).
2. **Casi con precipitazione**: selezionare ore con `precip > 0` e almeno una
   stazione entro ~30 km; contare le 4 celle della matrice per classe (neve / non
   neve) -> POD/FAR/CSI per banda Tw e per presenza di warm nose.
3. **Numerosita'**: servono centinaia di ore con precipitazione e METAR utile; lo
   snapshot attuale ne ha zero (asciutto). Dichiarare sempre n e intervallo.
4. **Fonti indipendenti**: METAR (fase), neve al suolo (accumulo), radar `SRI`
   (occorrenza) sono indipendenti dal modello puntuale `best_match`.

---

## 7. Stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Inventario misurato dei metodi di fase esistenti (snow_est, client, renderer, nowcast, METAR) | **COMPLETATO E VERIFICATO** |
| Metodo di classificazione della fase con certezza e motivi (`snow_profile.classify_phase`) + test | **COMPLETATO E VERIFICATO** |
| Misura delle incoerenze di fase (T2/SWE/`snow_fraction`/weathercode/Tw) su 44.064 ore-punto | **COMPLETATO E VERIFICATO** |
| Separazione osservato/stimato verificata nei payload | **COMPLETATO E VERIFICATO** |
| Calibrazione delle soglie Tw e `snow_fraction` sull'Italia | **BLOCCATO DA DATI MANCANTI** |
| Validazione POD/FAR/CSI della fase contro METAR e neve al suolo | **BLOCCATO DA DATI MANCANTI** |
| Classificazione di neve granulosa / gelicidio dal profilo | **BLOCCATO DA DATI MANCANTI** |
| Fase incerta e Tw esposti nel client HTML | **NON IMPLEMENTATO** |
| Profilo verticale su ECMWF IFS | **BLOCCATO DA DATI MANCANTI** |

---

## 8. Riproduzione

```
python -m scripts.quality.snow_profile_audit --out docs/SNOW_PROFILE_AUDIT.json
python -m pytest scripts/tests/test_snow_profile.py scripts/tests/test_snow_profile_audit.py -q
python -m scripts.quality.snow_profile --point-id 72 --hour 26 --model best_match --json
```

L'ultimo comando mostra il caso di warm nose con precipitazione (punto 72, h 26):
nodo superficie -0,5 C, Tw -0,80 C, nodo 850 hPa +0,5 C -> `warm_layers` e fase
`uncertain / warm_nose_aloft`.
