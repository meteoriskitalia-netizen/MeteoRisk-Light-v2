# `__precip_snow_daily` — «Piogge previste»: accumulo giornaliero e quota neve per settore

Documento di contratto del composito giornaliero pubblicato dal renderer
(`scripts/forecast_v2/render_fm_webp.py`, post-pass
`render_precip_snow_daily_pass`). Integrazione client: fase successiva (nessuna
modifica a `mri-light-*.html` in questa consegna).

## 1. Che cos'è

Un'immagine WebP **per giorno civile Europe/Rome** (regione `italia`, crop alla
risoluzione del dominio upscalato: 385×453 per ECMWF 0.25, 580×692 per
`dwd_icon_eu`, 613×729 per `ncep_gfs013`) con:

- **pioggia accumulata** nel giorno (mm/24 h) — palette `precipitation_24h`
  (18 bande, stessi colori di `precipitation`, breakpoint
  `0, 0.5, 1, 2, 3, 5, 8, 12, 15, 20, 30, 40, 60, 80, 100, 125, 150, 200` mm);
- **neve accumulata** (mm di acqua equivalente) — palette `snow_solid`
  (0..30 mm);
- **isolinee della quota neve minima del giorno** (`FL − 500 m`, minimo per
  cella fra i passi del giorno) ogni 100 m, maggiori ogni 500 m, etichette
  `NNNN m` con la stessa politica dell'orario (`_draw_snow_level_contours`).
  Per i 5 domini storici i 5 campi di pressione vengono dallo STESSO frame;
  per **`ncep_gfs013`** i 5 campi vengono da **`ncep_gfs025`** (stesso modello
  NOAA GFS, stesso run/valid_time, riproiettati bilineari 0.25° → 0.117° dal
  motore) e il manifest lo dichiara (`snow_level_source: "ncep_gfs025"`,
  `snow_level_resolution_deg: 0.25`, `snow_level_regridded: true`).

Vale anche per `__precip_snowlevel` (orario): stesse isolinee a 100 m
(maggiori 500 m), etichette prioritarie maggiori→minori + ricerca esaustiva
ogni 3 px, clamp a 0 m («0 m = neve al livello del mare»). Il 50 m sotto
1000 m è stato scartato (affollamento sui pendii alpini).

Gate: regione `italia` e domini espliciti in `render_fm_webp.py`:
`PRECIP_SNOW_LEVEL_DOMAINS` (= `PRECIP_SNOW_COMPOSITE_DOMAINS` =
`PRECIP_SNOW_DAILY_DOMAINS`) per `__precip_snowlevel` e `__precip_snow_daily`.
**Multimodello dal 2026-12-30**, **GFS 0.013 con quota da GFS 0.025 dal
2026-12-30** (verifica sui manifest live dei branch `fm2-*`, 8/8 campi presenti
in ogni frame dal T+1 in poi per i 5 domini completi; per `ncep_gfs013` 3
campi di superficie propri + 5 campi proxy dal motore):

| dominio | branch | frame live | passo reale | sorgente quota | `__precip_snowlevel` | `__precip_snow_daily` |
| :--- | :--- | ---: | :--- | :--- | :--- | :--- |
| `ecmwf_ifs025` | `fm2-ecmwf` | 85 | 3 h fino a T+144, poi 6 h | same_frame | abilitato | abilitato |
| `dwd_icon_eu` | `fm2-dwd` | 93 | 1 h fino a T+78, poi 3 h (81..120) | same_frame | abilitato | abilitato |
| `dwd_icon` | `fm2-dwdicon` | 71 | 1 h (T+1..70) | same_frame | abilitato | abilitato |
| `meteofrance_arpege_world025` | `fm2-meteofrance` | 57 | 1 h fino a T+48, poi 3 h (51..72) | same_frame | abilitato | abilitato |
| `dwd_icon_d2` | `fm2-dwd` | 49 | 1 h (T+1..48) | same_frame | abilitato (maschera copertura) | abilitato (maschera copertura) |
| `ncep_gfs013` | `fm2-ncep` | 209 | 1 h fino a T+120, poi 3 h | **ncep_gfs025** (regrid bilineare 0.25° → 0.117°) | **abilitato** (frame con quota) | **abilitato** (quota anche parziale) |
| `ncep_gfs025` | `fm2-ncep` | 209 | 1 h fino a T+120, poi 3 h | — | escluso (nessun campo di superficie) | escluso (nessun campo di superficie) |

`ncep_gfs013`: il motore (`forecast_v2_engine.py`) legge i 5 campi di
pressione dal frame SORGENTE `ncep_gfs025` dello stesso run/valid_time via
HTTP Range (misurato: 44 richieste / 74 KB per frame, nessun download del
frame gfs025 da 112 MB né checkout del dominio fratello), li regrida
bilineari sulla griglia di output di gfs013 (112.330/112.330 punti coperti)
e li scrive come **child extra** del `.om` di gfs013 (17+5 = 22 child;
`var_order` e `variables` pubblicate restano 17, i 5 proxy compaiono in
`variables[<vt>]` con `source_domain: "ncep_gfs025"`, `regridded: true`,
`source_resolution_deg: 0.25`). La quota neve è calcolata con la STESSA
formula FL−500 (`snow_level_grid`) degli altri domini → isolinee orarie e
giornaliere, `sl_*` nei settori. Se un frame gfs025 dello stesso valid_time
non c'è ancora (o la lettura fallisce) il frame gfs013 resta a 17 var e il
renderer dichiara la quota parziale (`snow_level_partial: true`,
`snow_level_missing_valid_times`, `snow_level_missing_days`,
`snow_level_days_without_data`) o assente (`snow_level_available: false`,
`snow_level_null_reason: "gfs025_frame_missing"`); il motore fa BACKFILL dei
frame mancanti ai giri successivi. Vedi §8 e §9.

`dwd_icon_d2`: il crop `italia` si ferma a 43,18N e la griglia nativa a rombo
lascia celle NaN fuori dominio (misurato sul frame reale 2026-12-30T1000Z:
15,6% del crop italia e 17,4% dell'intera griglia; maschera NaN identica per
tutti gli 8 campi). Quelle celle NON diventano «nessuna neve»:
`hours_valid` resta 0, le statistiche del settore si calcolano solo sulle
celle osservate, le righe senza celle osservate hanno `outside_domain: true`,
`null_reason: "outside_domain" | "no_data"` e statistiche `null` (vedi §4).

## 2. Regole di accumulo

- `precipitation` nei frame `.om` è l'accumulo **del passo** che termina al
  `valid_time`; `snowfall_water_equivalent` (SWE) è la parte solida dello
  stesso passo; `snow_fraction = clip(SWE/P, 0, 1)`.
- **Durata del passo per dominio** (`precip_snow_step_hours`): per
  `ecmwf_ifs025` resta la regola storica 3 h fino a T+144 poi 6 h
  (`ecmwf_step_hours`); per gli altri domini è la differenza REALE fra il
  `valid_time` corrente e il precedente del manifest (1 h, poi 3 h dove il
  modello cambia passo — vedi tabella §1). Un manifest senza T+0 non permette
  di dedurre il passo dei domini non ECMWF: quel primo frame viene saltato.
- **Celle non valide** (`valid` = `precipitation` finita in
  `precip_snow_daily_step`; misurato su D2: NaN coincide con tutti gli 8
  campi): non entrano in neve/pioggia/rate/quota e `hours_valid` per cella
  resta 0. Una cella con P valida e SWE NaN resta valida come prima.
- Ogni passo `[t−dt, t]` è ripartito fra i giorni civili locali
  (`Europe/Rome`, `zoneinfo`) per **sovrapposizione oraria**:
  `peso = ore_di_sovrapposizione / dt`. Es. passo 21–24Z = 22–01 locali →
  2/3 al giorno che finisce, 1/3 al successivo. I giorni DST durano 23/25 h.
- **Fase conservativa** (scelta dichiarata): per ogni cella e passo
  `neve = SWE` se `snow_fraction ≥ 0.5` **e** `SWE > 0`, altrimenti 0;
  `pioggia = precipitazione − neve`. Quindi `pioggia + neve = precipitazione`
  esatto (la regola dell'orario `max(P−SWE,0)` fuori dalla maschera perdeva il
  SWE delle celle miste: 3,57% del totale sulle 533 celle Italia).
- Giorno con meno di **6 h** coperte (es. il 13/01 da 1 h del run completo):
  **omesso** e dichiarato in `omitted_days` (manifest e `sectors.json`).
- Giorno con ore coperte < ore del giorno locale (24, o 23/25 ai cambi d'ora):
  `partial: true` (es. il primo giorno del run, 23 h nel run 00Z).

Token e nome file: `valid_time = YYYY-MM-DDT00:00Z` → file
`YYYY-MM-DDT0000.webp`. Il token è l'**etichetta** del giorno civile locale,
NON l'inizio della finestra: la finestra è 00–24 locali, cioè
`giorno−1 23:00Z → giorno 23:00Z` (ora solare).

## 3. File pubblicati (stessa struttura delle altre variabili)

```
data/fm2-rendered/italia/<domain>/runs/<run_id>/__precip_snow_daily/
  YYYY-MM-DDT0000.webp     un WebP per giorno
  sectors.json             schema meteorisk.precip_snow_daily/1
  latest.json              manifest della variabile (stesso schema degli altri)
```

Il percorso e' **per dominio** (`<domain>` = `ecmwf_ifs025`, `dwd_icon_eu`,
`dwd_icon`, `meteofrance_arpege_world025`, `dwd_icon_d2`): nessuna collisione
fra modelli. Sul branch `fm2-rendered` il render-merge di ciascun fornitore
possiede l'intero prefisso `data/fm2-rendered/<regione>/<dominio>/` (WebP e
JSON, inclusi `sectors.json` e `latest.json`) e `prune_fm2_run_index.py`
potando i WebP delle run vecchie lascia i JSON; `forecast-maps-index.yml`
ricostruisce `index.json`/`timeline.json` per tutti i domini senza modifiche
(`DAILY_VARIABLE_IDS` e' per id di variabile, quindi vale per ogni dominio).

La geografia serve al calcolo dei settori (`data/geography/regions_data.json`,
`province_italiane.geojson`, `orography_it_0p05.json`): il checkout del job
`engine` di `forecast-maps-ecmwf.yml`, `forecast-maps-dwd.yml`,
`forecast-maps-dwdicon.yml` e `forecast-maps-meteofrance.yml` include
`data/geography` nello `sparse-checkout`. Se la geografia manca, il post-pass
scrive comunque i WebP ma NON `sectors.json`, e il manifest lo dichiara
(`daily.sectors_file: null`, `daily.sectors_available: false`, riga
`! __precip_snow_daily: sectors.json non calcolato` nel log).

`index.json` (region `italia`, dominio `ecmwf_ifs025`, `variables.__precip_snow_daily`)
è quello standard del renderer: `unit: "mm"`, `dir`, `themes.light.count` =
numero di giorni, `valid_times` = token dei giorni, `manifest`.
`timeline.json`: il giornaliero ha un **gruppo proprio** (la firma è diversa
perché i token sono giornalieri) e NON subisce la potatura della testa
(`DAILY_VARIABLE_IDS` in `build_timeline_index.py`): il token `00:00Z` del
giorno corrente verrebbe altrimenti scartato su una run 12Z.

### `latest.json` — campi specifici

Oltre ai campi comuni (`frames`, `valid_times`, `bbox`, `bounds`, `grid`, ...):

```jsonc
"frames": [
  {"file": "2027-01-01T0000.webp", "valid_time": "2027-01-01T00:00Z",
   "bytes": 92618, "date": "2027-01-01",
   "hours_covered": 24.0, "expected_hours": 24.0, "partial": false}
],
"expected_frames": 12,        // per il giornaliero = NUMERO DI GIORNI
"complete": true,             // true se nessun giorno DOPO il primo e' partial
                              // (il primo giorno di una run e' sempre partial:
                              // un run 00Z copre dalle 00Z, manca la 1a ora locale)
"composite": {"kind": "precip_snow_daily", "raster": "precipitation",
              "rain_scale": "precipitation_24h", "snow_scale": "snow_solid",
              "snow_fraction_threshold": 0.5, "snow_level_offset_m": 500.0,
              "snow_min_mm": 0.05,
              // campi .om usati: 8 (per ncep_gfs013 i 5 di pressione sono i
              // proxy scritti dal motore, source_domain ncep_gfs025)
              "fields": ["precipitation", "snowfall_water_equivalent",
                         "snow_fraction", "temperature_850hPa", ...],
              // quota neve: true se almeno un giorno ha quota; fonte e regrid
              "snow_level_available": true,
              "snow_level_null_reason": null,   // "gfs025_frame_missing" se
                                                // GFS013 non ha quota in nessun
                                                // giorno; "no_pressure_level_fields"
                                                // per domini senza sorgente
              "snow_level_partial": false,      // true se qualche passo/giorno
                                                // e' senza quota (GFS013)
              "snow_level_source": "same_frame", // "ncep_gfs025" per GFS013
              "snow_level_resolution_deg": null, // 0.25 per GFS013
              "snow_level_regridded": false,     // true per GFS013 (bilineare)
              "snow_level_missing_valid_times": [], // GFS013: valid_time senza
                                                    // i 5 campi (gfs025 mancante)
              "snow_level_missing_days": [],        // giorni parzialmente senza
              "snow_level_days_without_data": [],   // giorni senza quota
              "snow_level_fields": ["temperature_850hPa", "temperature_500hPa",
                                    "geopotential_height_1000hPa",
                                    "geopotential_height_850hPa",
                                    "geopotential_height_500hPa"],
              "isobar_interval": 100.0,        // null se !snow_level_available
              "isobar_major_interval": 500.0,  // null se !snow_level_available
              "isobar_unit": "m", "level_rule": "...", "label_unit": "m",
              ...},
"daily": {"schema": "meteorisk.precip_snow_daily/1",
          "timezone": "Europe/Rome", "window": "local_day",
          "sectors_file": "sectors.json", "sectors_available": true,
          "snow_level_available": true,      // come composite
          "snow_level_null_reason": null,
          "snow_level_partial": false,
          "snow_level_source": "same_frame", // "ncep_gfs025" per GFS013
          "snow_level_resolution_deg": null, // 0.25 per GFS013
          "snow_level_regridded": false,
          "snow_level_missing_valid_times": [],
          "snow_level_missing_days": [],
          "snow_level_days_without_data": [],
          "days": 12,
          "days_partial": ["2026-12-29", "2027-01-09"],
          "omitted_days": [{"date": "2027-01-13", "hours_covered": 1.0,
                            "reason": "hours_covered<6"}],
          "phase_rule": "...", "token_rule": "...", "step_rule": "...",
          "rain_scale": "precipitation_24h", "snow_scale": "snow_solid",
          "sector_areas": ["Nord", "Centro Tirreno", "Centro Adriatico",
                           "Sud", "Sicilia", "Sardegna"],
          "sectors_cells": {"Nord": 220, "Centro Tirreno": 87, ...},
          // multimodello 2026-12-30: totali sulla griglia italia completa
          // del dominio, copertura e settori fuori/parzialmente in dominio
          "sectors_cells_total": {"Nord": 220, ...},
          "coverage_complete": true,
          "sectors_outside_domain": [],
          "sectors_partial_domain": [],
          "domain_coverage": { ... stesso blocco di sectors.json ... }}
```

`sectors_cells` = celle del settore nel crop del dominio (per D2 sono solo
quelle a nord di 43,18N). `sectors_cells_total` = celle del settore sulla
griglia italia completa del dominio. `coverage_complete` = false per
`dwd_icon_d2`; `sectors_outside_domain` = `["Sud","Sicilia","Sardegna"]` per
D2; `sectors_partial_domain` = `["Centro Tirreno","Centro Adriatico"]` per D2.
Per `ncep_gfs013` il crop 470×239 (0.117°) copre tutto il bbox italia:
`coverage_complete: true` (la griglia 0.117 non ha un centro esattamente a
36.5N/6.5E: primo centro 36.6092, precedente 36.4920 fuori regione; la
copertura e' calcolata simmetrica, `complete: true`), celle
1000/397/193/450/189/189 (totale 2418), `sectors_outside_domain: []`.

**Quota neve GFS 0.013 (dal 2026-12-30)**: `fields` = gli 8 campi,
`snow_level_fields` = i 5 di pressione, `isobar_*` / `level_rule` /
`label_unit` valorizzati (le stesse costanti degli altri domini: 100 m,
maggiori 500 m, unità `m`), `snow_level_source: "ncep_gfs025"`,
`snow_level_resolution_deg: 0.25`, `snow_level_regridded: true`. Quota
PARZIALE (alcuni frame gfs025 in ritardo): `snow_level_partial: true`,
`snow_level_missing_valid_times`, `snow_level_missing_days`; i WebP dei
giorni con almeno un passo quotato hanno le isolinee, la formula usa solo i
passi con quota (i passi senza quota restano nell'accumulo pioggia/neve).
Quota ASSENTE per l'intera run: `snow_level_available: false`,
`snow_level_null_reason: "gfs025_frame_missing"`, `snow_level_fields: []`,
`isobar_unit/isobar_interval/isobar_major_interval/level_rule/label_unit` =
`null`, nessuna isolinea. `snow_level_available: false` con
`"no_pressure_level_fields"` resta solo per un dominio fuori allowlist.

## 4. `sectors.json` — schema `meteorisk.precip_snow_daily/1`

Chiavi: `schema`, `generated_at`, `reference_time`, `run_id`, `domain`,
`region`, `timezone`, `window`, `snow_fraction_threshold`,
`snow_level_offset_m`, `phase_rule`,
`snow_level_available` (bool: almeno un giorno con quota),
`snow_level_null_reason` (`null`, oppure `"gfs025_frame_missing"` se nessun
giorno ha quota per GFS013, oppure `"no_pressure_level_fields"` per un dominio
senza sorgente quota), `snow_level_source` (`"same_frame"` o `"ncep_gfs025"`),
`snow_level_resolution_deg` (`null` o `0.25`), `snow_level_regridded` (bool),
`snow_level_partial` (bool: almeno un passo/giorno senza quota),
`snow_level_missing_valid_times` (lista di valid_time senza i 5 campi),
`snow_level_missing_days` (giorni con almeno un passo senza quota),
`snow_level_days_without_data` (giorni senza alcuna quota),
`snow_level_steps_with_quota` / `snow_level_steps_without_quota` (conteggi
passi), `snow_level_rule`, `snow_min_altitude_rule`, `domain_coverage`, `sectors` (6 aree),
`sector_cell_counts` (celle del settore nel crop del dominio: 220/87/44/96/44/42
= 533 sul crop ECMWF 0.25; per gli altri domini dipendono dalla risoluzione),
`days` (per ogni giorno: `date`, `token`, `file`, `hours_covered`,
`expected_hours`, `partial`, `steps` = `[[valid_time,
ore_di_sovrapposizione], ...]`, piu' `snow_level_available`,
`snow_level_partial`, `snow_level_missing_steps`),
`omitted_days`, `rows`.

`rows`: una riga per **ogni giorno × ognuna delle 6 macro-aree**
(`ITALIA_AREAS` del client: Nord, Centro Tirreno, Centro Adriatico, Sud,
Sicilia, Sardegna). Se il settore non ha neve nel giorno i campi neve/quota
sono `null` (la riga esiste comunque).

### `domain_coverage` (multimodello 2026-12-30)

```
"domain_coverage": {
  "complete": true|false,        // crop del dominio copre tutto il bbox italia?
  "grid": {nx, ny, latMin, lonMin, dx, dy},   // griglia del crop
  "full_grid": {...},            // solo se complete=false: griglia italia intera
  "sector_cells_in_region": {6 aree: celle nel crop},
  "sector_cells_total": {6 aree: celle sulla griglia italia completa},
  "sector_cells_outside_bbox": {6 aree: totali - in_regione},
  "sectors_outside_bbox": [...], // settori con 0 celle in regione (D2: Sud, Sicilia, Sardegna)
  "sectors_partial_bbox": [...], // settori tagliati dal bordo del crop (D2: Centro Tirreno, Centro Adriatico)
  "rule": "..."
}
```

Nuovi campi di **ogni riga** (tutti i domini; per ECMWF valgono
`cells_total = cells`, `cells_observed = cells`, `coverage_fraction = 1.0`):

| campo | significato |
| :--- | :--- |
| `cells_total` | celle del settore sulla griglia italia completa del dominio |
| `cells_observed` | celle del settore con dato valido nel giorno (`hours_valid > 0`, cioè non NaN) |
| `cells_observed_full` | celle con tutte le ore del giorno valide |
| `cells_partial_data` | celle con dato solo su una parte dei passi del giorno |
| `cells_no_data` | celle nel crop ma senza dato valido (NaN: bordo del rombo D2) |
| `cells_outside_domain` | celle del settore fuori dal crop del dominio (D2: Sud/Sicilia/Sardegna = tutte) |
| `coverage_fraction` | `cells_observed / cells_total` |
| `outside_domain` | true se nessuna cella del settore è osservata: statistiche **tutte `null`** (mai `0` = «nessuna neve») |
| `partial_domain` | true se 0 < `cells_observed` < `cells_total` |
| `null_reason` | `"outside_domain"` (nessuna cella nel crop) o `"no_data"` (celle nel crop ma tutte NaN) quando `outside_domain`; altrimenti null |

Le statistiche (`snow_cells`, `rain_cells`, `rain_mean_mm`,
`rain_mm_area_total`, `snow_mm_area_total`, `max_snow_mm`, `max_rain_mm`,
`max_rate_mm_h`, `max_snow_rate_mm_h`, quote) si calcolano SOLO sulle celle
osservate (`cells_observed`); `snow_min_altitude_m` ecc. sono `null` se non
c'è neve fra le celle osservate. Per i domini con crop completo e senza NaN
(ECMWF, ICON-EU, ICON, ARPEGE) i valori coincidono con quelli precedenti.

| campo | significato |
| :--- | :--- |
| `date`, `sector`, `hours_covered`, `partial`, `cells` | giorno, area, ore coperte, parzialità, celle dell'area (fisse) |
| `snow_cells`, `rain_cells` | celle con `snow > 1e-6` mm / `rain > 1e-6` mm |
| `rain_mean_mm`, `max_rain_mm`, `rain_mm_area_total` | pioggia: media sulle celle dell'area, massimo, somma (mm, pioggia clippata ≥0) |
| `snow_mm_area_total`, `max_snow_mm` | neve: somma e massimo (mm SWE ≈ cm neve, convenzione app) |
| `max_rate_mm_h`, `max_snow_rate_mm_h` | intensità massima (precipitazione / ore del passo; neve / ore del passo) fra i passi che toccano il giorno |
| `snow_min_altitude_m`, `snow_min_alt_lat`, `snow_min_alt_lon` | **quota più bassa dove il modello dà neve**: DEM media (0,02°, `orography_it_0p05.json`) della cella 0,25° più bassa con neve nel giorno + coordinate del centro cella |
| `sl_min_on_snow_m` | minimo della quota statica `FL−500` fra le celle con neve (minimo del giorno per cella, ignorando i passi con quota non definita); `null` se nessuna cella con neve ha quota definita |
| `sl_med_on_snow_m` | mediana della stessa quota fra le celle con neve |
| `sl_min_at_lowest_snow_cell_m` | quota `FL−500` (minimo del giorno fra i passi con neve) nella cella più bassa con neve |
| `lowest_snow_cell_dz_sl_minus_alt` | `SL@cella − altitudine`: **positivo = neve del modello sotto la stima statica** (es. 1/1 Nord: 680 − 160 = +520 m) |
| `snow_cells_sl_undefined` | celle con neve in cui almeno un passo con neve ha quota non definita (`T1000*≤0` o nessun passaggio) |
| `sl_min_sector_all_m` | minimo di `FL−500` su tutte le celle del settore (anche senza neve), contesto |
| `snow_level_available` | true se il giorno ha almeno un passo con i 5 campi di pressione (tutti i 6 domini con sorgente quota); false se il giorno non ha quota |
| `snow_level_null_reason` | `null` se `snow_level_available`; `"gfs025_frame_missing"` se il giorno GFS013 non ha quota (gfs025 assente); `"no_pressure_level_fields"` se il dominio non ha sorgente quota |
| `snow_level_partial` | true se il giorno ha quota su alcuni passi e non su altri (solo GFS013) |

Per `ncep_gfs013` con quota companion: i campi `sl_*` si calcolano sui passi
che hanno i 5 campi di pressione (minimo fra i passi con quota); le celle con
neve in un passo SENZA quota finiscono in `snow_cells_sl_undefined` (non
sono «quota definita» né «nessuna neve»). Se un giorno non ha alcuna quota
(`snow_level_available: false`, `snow_level_null_reason:
"gfs025_frame_missing"`): TUTTI i campi `sl_*` e `snow_cells_sl_undefined`
sono `null` (non 0), accumuli, celle, `max_*`, `rain_*`, `snow_*` e
`snow_min_altitude_m` (DEM della cella più bassa con neve, non è un livello
di pressione) restano calcolati. Il campo `null_reason` di riga resta dedicato
alla copertura (`outside_domain`/`no_data`), non alla quota.

Esempio (run ECMWF 2026-12-29T00Z, 1/1 Nord): `snow_cells 103`,
`max_snow_mm 30.8`, `snow_min_altitude_m 160`, `sl_min_on_snow_m 37`,
`sl_min_at_lowest_snow_cell_m 680`, `lowest_snow_cell_dz_sl_minus_alt 520`.
Gli stessi numeri dell'Appendice A del report di studio (tranne
`sl_min_on_snow_m`/`sl_med_on_snow_m` nelle celle con un passo a quota
indefinita: qui vale il minimo **definito**, come da §4.1 del report; es.
6/1 Nord −298 m invece di −294 m).

Regola di fase nel collaudo: il `rain_mm_area_total` conservativo è più alto
della tabella del prototipo (che usava la regola oraria) della quota di SWE
mista; neve, quote e celle sono identiche.

## 5. Come lo esporrà il client (passo successivo)

- Costante `FM_SYNTH_PRECIP_SNOW_DAILY = '__precip_snow_daily'`, regione
  `italy`. **Multimodello 2026-12-30**: il composito giornaliero E l'orario
  `__precip_snowlevel` esistono per `ecmwf_ifs025`, `dwd_icon_eu`,
  `dwd_icon`, `meteofrance_arpege_world025`, `dwd_icon_d2` **e
  `ncep_gfs013`** (quota neve da `ncep_gfs025`, regrid bilineare 0.25° →
  0.117°, dichiarata nel manifest); non per `ncep_gfs025`. `fmVarKnown`:
  riconosciuto come il composito orario (basta il raster `precipitation` nel
  manifest `.om`). Il client deve seguire il **dominio selezionato**: i file
  stanno in `data/fm2-rendered/italia/<domain>/runs/<run_id>/<var>/` (stesso
  schema di percorso delle altre variabili); leggere
  `index.json -> domains.<domain>.variables.__precip_snow_daily` (e
  `__precip_snowlevel`) solo se presente, altrimenti mostrare l'assenza per
  quel modello (non ricadere su un altro dominio).
- **GFS 0.013 ora ha la quota neve** (dal 2026-12-30, richiesta utente): nel
  manifest `composite`/`daily` porta `snow_level_available: true`,
  `snow_level_source: "ncep_gfs025"`, `snow_level_resolution_deg: 0.25`,
  `snow_level_regridded: true`; il WebP orario e giornaliero ha le isolinee
  (`label_unit: "m"`, `isobar_interval: 100`, maggiori 500) e `sectors.json`
  ha `sl_*` come gli altri domini. Il client deve quindi trattare GFS013
  come gli altri modelli con quota (niente più etichetta «solo accumulo,
  senza quota neve»), ma **leggere i flag dal manifest** e gestire la quota
  PARZIALE: se `snow_level_partial === true` (alcuni valid_time senza gfs025,
  elencati in `snow_level_missing_valid_times` / `snow_level_missing_days`),
  la mappa del giorno con quota ha le isolinee; se un giorno è in
  `snow_level_days_without_data` o una riga ha `snow_level_available: false`
  con `snow_level_null_reason: "gfs025_frame_missing"`, mostrare accumuli
  senza quote per quel giorno/riga (sl_* null), mai 0. Il flag
  `snow_level_available` resta la fonte di verità (se false: UI senza legenda
  quota, non chiamare `sl_*`). `snow_level_available: false` con
  `"no_pressure_level_fields"` non dovrebbe più comparire per GFS013.
  Nota temporale: i giorni `partial` del giornaliero sono un concetto
  distinto (`partial` = ore coperte < 24 locali) e restano mostrati come
  «parziale».
- Modalità **Giorni** (default della voce «Piogge previste»): nessuna
  animazione, play/slider/preload nascosti e `fmStartPreload`/`fmPreloadQueue`
  non accodano nulla per questo id; chip dei giorni da
  `index.json -> domains.<domain>.variables.__precip_snow_daily.themes.light.valid_times`
  (token `YYYY-MM-DDT00:00Z`), selezione = `fmIdx` sul gruppo della timeline
  (`timeline_groups.<gid>.timeline`), URL frame = `<dir>/<file>` come oggi;
  se un giorno è `partial` (campo `partial: true` in `latest.json` /
  `days[].partial` in `sectors.json`) mostrare «parziale».
- Tabella settori: `GET <data/fm2-rendered>/italia/<domain>/runs/<run_id>/__precip_snow_daily/sectors.json`
  (una volta per run, ~42 KB su ECMWF circa, dipende dal dominio): righe del
  giorno selezionato; mostrare «neve nel modello fino a `snow_min_altitude_m` m»,
  «quota FL−500 minima `sl_min_on_snow_m` m», e quando
  `lowest_snow_cell_dz_sl_minus_alt ≥ 200` e `max_rate_mm_h ≥ 2` l'avviso
  «neve N m sotto la stima statica» (solo se `snow_level_available`).
  **GFS013**: come gli altri quando `snow_level_available` è true (quota da
  ncep_gfs025); se il giorno è senza quota, accumuli + `snow_min_altitude_m`
  (DEM), nessuna quota.
  **D2**: usare `outside_domain` /
  `null_reason` (riga «fuori dominio del modello» o «senza dato», non «n.d. -
  nessuna neve») e `partial_domain` / `coverage_fraction` per i settori
  tagliati (Centro Tirreno, Centro Adriatico); mostrare la quota di copertura
  (es. `cells_observed`/`cells_total`). Per `dwd_icon_d2` il WebP è solo la
  parte a nord di 43,18N (stesso bbox delle altre mappe D2).
- Il WebP `__precip_snowlevel` (orario) per i nuovi domini segue lo stesso
  gate e lo stesso percorso `italia/<domain>/runs/<run>/__precip_snowlevel/`.
- Legenda giornaliera: `precipitation_24h` (mm/24h) + `snow_solid` (mm) +
  note quota; il toggle **Orario** resta `__precip_snowlevel` (isolinee 100 m).
- `precipitation_24h` va copiata nel client (`FM_COLOR_SCALE_OVERRIDES`,
  come `snow_solid`) e in `test_fm_webp_palette_sync.mjs`.

## 6. Costi misurati (host locale, run ECMWF 2026-12-29T00Z parziale 72 frame)

- Accumulo giornaliero (lettura 71 frame + calcolo): 1,16 s (read 0,99 s,
  accumulo 0,17 s).
- 12 giorni pubblicati (29/12–09/01): WebP **1.345.594 B** (79,6–150,6 KB/
  giorno, media 112,1 KB) con isolinee 100 m; `sectors.json` **42.817 B**;
  render 9,5 s + settori 0,85 s, totale post-pass **11,5 s** seriale.
- Senza isolinee il prototipo misurava 34–38 KB/giorno (~0,54 MB/15 giorni):
  le isolinee fini sono la voce di byte aggiunta (~+80 KB/giorno).
- Run orario `__precip_snowlevel` con isolinee 100 m: 71 frame,
  **9.414.092 B** (105,9–168,1 KB, media 132,6 KB; prima 46–78 KB, ~2,0×),
  71,2 s seriali (~1,0 s/frame con decodifica; +0,17–0,22 s/frame per il
  disegno 100 m).
- `color_scales.json`: aggiunta `precipitation_24h` (+4.062 B). Nota: lo sha
  dell'intero file cambia → la prima run dopo il deploy può non riconoscere
  `--existing-palette-sha` (sha del vecchio file sul branch) e rifare il run
  una volta; dal primo blocco pubblicato il nuovo `color_scales.json` va sul
  branch e l'incrementale torna a riusare (il digest per-variabile
  `palette_var_sha256` dei manifest non cambia per le altre variabili).

## 7. Misure multimodello (host locale, frame reali live 2026-12-30, build 1.3.2.32)

Misure registrate in `work_snow_multi/evidence/render_real.json` e
`daily_real.json`; script in `work_snow_multi/tools/`.

**`__precip_snowlevel` su 1 frame reale T+1 (CLI `--vars __precip_snowlevel
--workers 1`, tempo parete incl. avvio Python ~1,5 s):**

| dominio | frame | WebP | byte | secondi |
| :--- | :--- | ---: | ---: | ---: |
| `ecmwf_ifs025` | 2026-12-30T0300Z | 385x453 | 165.198 | 2,79 |
| `dwd_icon_eu` | 2026-12-30T0700Z | 580x692 | 441.664 | 3,72 |
| `dwd_icon` | 2026-12-30T0700Z | 577x688 | 359.176 | 3,97 |
| `meteofrance_arpege_world025` | 2026-12-30T0700Z | 385x453 | 183.182 | 2,43 |
| `dwd_icon_d2` | 2026-12-30T1000Z | 1816x857 | 1.260.722 | 9,10 |

Regressione ECMWF: stesso input col renderer di `main` (base) e con quello
modificato → WebP **byte-identico** (sha256 `0e1bf6a27838595d...`, 385x453,
165.198 B). Il frame D2 ha il 60,3% di pixel trasparenti (NaN fuori dominio +
asciutto), coerente con il 15,6% di NaN del crop.

**Post-pass giornaliero reale:**

- `dwd_icon_eu`, run 2026-12-30T06Z, 24 frame 1 h del 31/12 (T+18..T+41) →
  giorno 2026-12-31 **24 h complete** (non parziale), 1 WebP **274.638 B**,
  `sectors.json` **7.099 B**, post-pass **2,94 s** (read 0,35 s, accumulo
  0,21 s, render 1,49 s, settori 0,88 s). Verifica indipendente (lettura
  diretta dei 24 `.om`): max diff su pioggia, neve e totale = **0,0**;
  `rain + snow == ptotal` esatto; totale pioggia giorno 141.817,9 mm sul crop,
  neve 30.979,0 mm (max 82,6 mm). Settore Nord: 3.536 celle, 974 con neve,
  `max_snow_mm` 49,6, `snow_min_altitude_m` 575, `sl_min_on_snow_m` 213,
  `sl_min_at_lowest_snow_cell_m` 739 (Δ +164 m).
  Con la regola ECMWF il passo sarebbe stato 3 h: giorni 69,0 h e totale
  pioggia 137.715,8 mm (errato).
- `dwd_icon_d2`, run 2026-12-30T09Z, 9 frame 1 h del 31/12 (T+15..T+23) →
  giorno 2026-12-31 **parziale 9 h / 24**, 1 WebP **778.996 B**,
  `sectors.json` **6.928 B**, post-pass **7,59 s** (read 0,47, accumulo 0,13,
  render 5,40, settori 1,56; geometria vettoriale). `domain_coverage.complete
  false`: celle in regione/totali = Nord 34.550/34.550 (osservate 34.550,
  0 NaN fra le celle italiane), Centro Tirreno 5.074/13.401 (osservate 2.436,
  NaN 2.638, copertura 18,2%), Centro Adriatico 1.741/6.727 (osservate 598,
  NaN 1.143, copertura 8,9%), Sud 0/15.398, Sicilia 0/6.545, Sardegna 0/6.369
  → `outside_domain: true`, `null_reason: "outside_domain"`, statistiche
  **null**; Centro Tirreno/Adriatico `partial_domain: true`.
  Il Nord ha 7.973 celle con neve, `max_snow_mm` 29,2, quota minima 508 m.

**Geometria settori vettoriale** (`italy_sector_geometry`): risultati
bit-identici alla versione per-cella su 5 griglie (ecmwf 49x43, icon_eu
194x172, icon 97x86, D2 crop 606x202, D2 completa 606x536: griglia int16 e
DEM `array_equal`, 0 differenze) e tempi: D2 completa 536x606 **1,28 s**
contro **71,8 s** della versione precedente; icon_eu 0,53 s contro 6,9 s.

## 8. NCEP GFS 0.013 - quota neve da ncep_gfs025 (2026-12-30)

`ncep_gfs013` pubblica 17 variabili fra cui i **3 campi di superficie** del
composito (`precipitation`, `snowfall_water_equivalent`, `snow_fraction`) ma
**nessuno dei 5 campi di pressione**; `ncep_gfs025` (stesso modello NOAA GFS,
stesso run, stessi 209 `valid_times` MISURATI sul run 2026-12-30T12Z) pubblica
i 5 campi (`temperature_850hPa`, `temperature_500hPa`,
`geopotential_height_1000/850/500hPa`). Dal 2026-12-30 la quota neve di GFS
0.013 si calcola da quei 5 campi, senza dipendere dal leg/job gfs025:

- **Dove si legge**: nel **motore** (`forecast_v2_engine.py`,
  `read_quota_fields_for_frame`), che per ogni frame di `ncep_gfs013` legge il
  frame SORGENTE `data_spatial/ncep_gfs025/<run>/<valid_time>.om` da Open-Meteo
  via HTTP Range (solo la finestra di griglia che serve al crop italia) e lo
  regrida **bilineare** (`bilinear_resample_window`) sulla griglia di output di
  gfs013 (470x239, 0.117°). Nessun checkout di `data/fm2/ncep_gfs025`, nessun
  ordine fra i due leg, nessun download del frame gfs025 intero (112 MB).
- **Dove finisce**: come **5 child extra** del `.om` di gfs013 accanto alle 17
  variabili pubblicate (`var_order` resta 17; frame normali 22 child, T+0 14
  perche' 5 campi di superficie T+0 sono assenti come sempre + 5 quota). In
  `latest.json` ogni `variables[<vt>]` dei 5 campi ha `source_domain:
  "ncep_gfs025"`, `source_var`, `proxy_for: "ncep_gfs013"`, `regridded: true`,
  `regrid: "bilinear"`, `source_resolution_deg: 0.25`. Il manifest porta
  `quota_source: {source_domain, fields, resolution_deg, regrid, target,
  frames_with_quota, frames_missing_quota, missing_reasons, backfill_tries}`.
- **Gate**: `PRECIP_SNOW_LEVEL_DOMAINS` (= `PRECIP_SNOW_COMPOSITE_DOMAINS` =
  `PRECIP_SNOW_DAILY_DOMAINS`) ha **6 domini** (i 5 storici + `ncep_gfs013`);
  `PRECIP_SNOW_DAILY_NO_SNOW_LEVEL_DOMAINS = frozenset()`;
  `precip_snow_daily_fields(domain)` = gli 8 campi per tutti e 6;
  `precip_snow_snow_level_available("ncep_gfs013")` = True;
  `PRECIP_SNOW_QUOTA_OPTIONAL_DOMAINS = {"ncep_gfs013"}` (solo per GFS013 i 5
  campi di pressione sono OPZIONALI per frame); `snow_level_source_info(dom)`
  = `{source_domain: "ncep_gfs025", resolution_deg: 0.25, regridded: true,
  regrid: "bilinear"}` per GFS013, `{source_domain: "same_frame",
  resolution_deg: null, regridded: false, regrid: null}` per gli altri.
  `ncep_gfs025` resta escluso (nessun campo di superficie).
- **Lag/assenza gfs025 e BACKFILL**: se il frame gfs025 dello stesso
  `valid_time` non e' ancora su S3 (HEAD 404 -> `gfs025_frame_missing`) o la
  lettura fallisce dopo i retry (`gfs025_read_error`), il frame gfs013 si
  scrive COMUNQUE con le sue 17 variabili (pioggia/neve accumulate regolari);
  i valid_time mancanti finiscono in `quota_source.frames_missing_quota` /
  `missing_reasons` e in `state.json` (`quota_missing_frames`,
  `quota_backfill_tries`). `check_source.decide_one` risponde `go` con
  `quota_backfill` finche' `quota_missing_frames > 0` e i tentativi sono sotto
  `MAX_QUOTA_BACKFILL_TRIES = 3` (= `QUOTA_BACKFILL_MAX_TRIES`), poi
  `quota_backfill_exhausted`. Al giro successivo il motore, nel ramo NO-OP
  (stesso `reference_time`/`valid_times`/bbox), tenta il **backfill**: rilegge
  i `.om` locali del run (gia' nel checkout del job) e aggiunge i 5 child
  quota solo ai frame mancanti, aggiorna `latest.json`/`state.json`,
  incrementa `backfill_tries` e scrive il progress manifest NON-noop
  (`complete: true`, `frames` piena) cosi' il renderer rigenera le celle
  orarie mancanti e il giornaliero. Se non ci sono frame nuovi il giro resta
  NO-OP ma il tentativo viene contato (tetto lato gate). Il ramo e' coperto
  da 11 test in `scripts/tests/test_forecast_v2_quota_companion.py` (incluso
  il rilascio di reader/child prima di `os.replace` su Windows).
- **Renderer e quota parziale**: `read_daily_steps_from_frames` per GFS013
  richiede i 3 campi di superficie su TUTTI i passi (T+0 saltato come sempre)
  e legge i 5 di pressione dove ci sono: passo con quota -> `snow_level`
  calcolato e `has_snow_level: true`; passo senza -> `snow_level` NaN,
  `has_snow_level: false`, pioggia/neve conteggiate comunque. Per gli altri 5
  domini restano richiesti tutti gli 8 campi (passo senza 8 campi saltato).
  `precip_snow_daily_step` restituisce `has_snow_level`; l'accumulatore conta
  `steps_quota_ok`/`steps_quota_missing`/`no_quota_steps` per giorno e in cima
  `snow_level_missing_valid_times`, `steps_with_snow_level`,
  `steps_without_snow_level`. Un giorno con almeno un passo quotato ha
  isolinee e `sl_*` calcolati su quei passi; le celle con neve in passi senza
  quota finiscono in `snow_cells_sl_undefined`. Un giorno senza quota:
  `snow_level_available: false`, `snow_level_null_reason:
  "gfs025_frame_missing"`, nessuna isolinea, tutti i `sl_*` null;
  accumuli/`max_*`/`snow_min_altitude_m` (DEM) restano calcolati.
- **Flag manifest** (`latest.json`): `composite` e `daily` portano
  `snow_level_available`, `snow_level_null_reason`, `snow_level_partial`,
  `snow_level_source`, `snow_level_resolution_deg`, `snow_level_regridded`,
  `snow_level_missing_valid_times`, `snow_level_missing_days`,
  `snow_level_days_without_data`; `composite.snow_level_fields` = i 5 campi,
  `isobar_unit/isobar_interval/isobar_major_interval/level_rule/label_unit`
  valorizzati finche' `snow_level_available` (100 m, maggiori 500 m, unita'
  `m`); `fields` = gli 8 campi per tutti e 6 i domini. Il manifest orario
  `__precip_snowlevel` porta gli stessi campi sorgente nel `composite`.
- **Flag `sectors.json`**: in cima le stesse chiavi (`snow_level_source`,
  `resolution_deg`, `regridded`, `partial`, `missing_valid_times`,
  `missing_days`, `days_without_data`, `steps_with_quota`,
  `steps_without_quota`); ogni `days[i]` ha `snow_level_available`,
  `snow_level_partial`, `snow_level_missing_steps`; ogni riga ha
  `snow_level_available`, `snow_level_null_reason`, `snow_level_partial`.
  Per i 5 domini senza quota companion: `source_domain: "same_frame"`,
  `partial: false`, liste vuote; tutti i campi vecchi (doc, righe, giorni)
  restano identici (vedi regressione sotto).
- **Copertura**: invariata dal 2026-12-30 sera (`complete: true`, 2418 celle
  italia, simmetria `_grid_covers_italia`).
- **Workflow**: nessuna modifica. `forecast-maps-ncep.yml` resta con `engine`
  matrice `[ncep_gfs025, ncep_gfs013]` e checkout sparse del solo
  `data/fm2/${{ matrix.domain }}` + `data/geography`; il motore legge gfs025
  da Open-Meteo (stesso run/valid_time) e scrive la quota nel frame gfs013.
  Test YAML dedicato: `test_ncep_workflow_quota_from_s3_no_sibling_checkout`
  (nessun `data/fm2/ncep_gfs025|013` nel workflow, niente `needs`, YAML valido).
  `render-merge`, `forecast-maps-index.yml`, `publish_fm2_render_block.py`
  invariati (per dominio).

### Misure reali (host locale, 2026-12-30, frame live run 2026-12-30T12Z)

Script: `work_snow_gfs/tools/probe_gfs025_quota.py`,
`probe_engine_quota_read.py`, `probe_quota_speed.py`, `measure_quota_real.py`;
evidenze `work_snow_gfs/evidence/gfs025_quota_probe.json`,
`engine_quota_read.json`, `quota_speed.json`, `live_engine_gfs013/`,
`gfs013_quota_real.json`, `gfs013_quota_daily_extra.json`.

- **Geometria e regrid**: griglia gfs025 0.25° 1440x721 globale (bbox -90..90,
  -180..179.75); griglia gfs013 470x239 crop (lat 34.0319..61.9134, lon
  -15.0000..39.9609). Tutti i **112.330/112.330** punti gfs013 sono dentro la
  griglia gfs025 (100%); bilineare esatto su campo lineare (errore max
  6,8e-13). 5 campi presenti nel frame live gfs025 (22 child, 3.704.664 B) e
  0/5 nel frame gfs013 (17 child); 3/3 campi di superficie in gfs013.
- **Costo lettura quota** (range, 5 campi): 44 richieste / 74.461 B / 3,32 s
  con handle gia' aperto (frame 2026-12-30T13Z); a indice child caldo
  51-52 richieste / 80,3-81,7 KB / 3,35-4,23 s/frame (prima lettura 372 req /
  115.410 B / 10,17 s per l'enumerazione dei child, memorizzata per processo);
  confronto con il frame gfs025 pubblicato su `fm2-ncep` (stessa griglia
  0.25): diff max **0,0483 °C** su T850/T500 (passo 0,1 °C) e **0,000 m** su
  Z1000/Z850/Z500 (passo 1 m) = solo quantizzazione.
- **Motore live, 26 frame** (`2026-12-30T12Z` T+0..T+25): 26/26 frame con 5
  campi quota (tutti 22 child tranne T+0 14); 718,3 s wall (host lento: il solo
  leg gfs013 fa 548 richieste/frame in range); quota = **1.664 req / 2.135.227
  B** (64 req, 82,1 KB/frame) contro 14.235 req / 14.285.852 B del resto
  (11,7% richieste, 14,9% byte); 0 frame senza quota; output 19.864.336 B
  (467.584-806.664 B/frame).
- **Renderer su 26 frame reali** (`render_domain --vars
  __precip_snowlevel,__precip_snow_daily`, regione italia, workers 1):
  41,14 s. Orario: **25 WebP** (T+1..T+25; T+0 saltato senza superficie)
  = 7.325.894 B (272.708-324.950 B), manifest con `snow_level_source:
  "ncep_gfs025"`, `0.25`, `regridded: true`, `isobar_interval: 100`,
  maggiori 500, `label_unit: "m"`. Giornaliero: **2 WebP** (30/12 293.860 B,
  11 h; 31/12 254.786 B, 14 h; entrambi `partial: true`, run corta) =
  548.646 B, `sectors.json` 13.456 B; post-pass da solo 3,67 s (read 0,25,
  accumulo 0,137, render 2,657, settori 0,618), `snow_level_partial: false`,
  25 passi con quota / 0 senza. Isolinee: 30/12 **29 livelli / 43 etichette**
  (livelli assenti nel campo 200, 400), 31/12 **25 livelli / 36 etichette**
  (assente 2700).
- **Verifica indipendente** (frame 2026-12-31T00Z, crop italia 91x103):
  formula FL−500 ricalcolata con codice separato vs `snow_level_grid` max
  diff **0,0 m**; 100% celle finite; quota 560,8 / mediana 1.750,4 / max
  3.092,6 m; i 5 campi sul crop: T850 -2,4..11,2 °C, T500 -22,3..-11,2 °C,
  Z1000 55..207 m, Z850 1383..1545 m, Z500 5471..5762 m; confronto con
  rilettura fresca S3 gfs025: diff max 0,05 °C e 0,5 m (meta' passo di
  quantizzazione). Settori 31/12: Nord 1000 celle, 295 neve / 733 pioggia,
  `max_snow_mm` 40,0, `max_rain_mm` 52,4, `snow_min_altitude_m` 730,
  `sl_min_on_snow_m` 554, `sl_med_on_snow_m` 844, `sl_min_sector_all_m` 554,
  `snow_cells_sl_undefined` 0; Centro Adriatico 1 neve, quota 1821 (alt
  1441); Centro Tirreno 0 neve, `sl_min_sector_all_m` 1282 (quota contesto
  presente anche senza neve); tutte le 12 righe (2 giorni x 6 aree)
  `snow_level_available: true`, `null_reason` di quota null. Nel giorno
  30/12 (parziale 11 h) Nord: 220 neve, `max_snow_mm` 6,5, `snow_min_altitude_m`
  772, `sl_min_on_snow_m` 310.
- **Regressione `dwd_icon_eu`** (24 frame reali 31/12, base vs build): WebP
  **byte-identico** (sha256
  `483c4d4a11eb7730eadb341fd890982514206dc55ebf3d5bfe211e87ed0cf35b`),
  record e telemetria isolinee identici; campi vecchi delle righe di
  `sectors.json` **0 differenze**, sotto-chiavi vecchie di `days[]` **0
  differenze**; differenze solo additive: 9 chiavi nuove in cima
  (`snow_level_source`, `snow_level_resolution_deg`, `snow_level_regridded`,
  `snow_level_partial`, `snow_level_missing_valid_times`,
  `snow_level_missing_days`, `snow_level_days_without_data`,
  `snow_level_steps_with_quota`, `snow_level_steps_without_quota`), 1 per
  riga (`snow_level_partial`), 3 per giorno (`snow_level_available`,
  `snow_level_partial`, `snow_level_missing_steps`). **ECMWF sintetico**
  (stessi passi sintetici, base vs build): WebP byte-identico, record e
  isolinee identici, campi vecchi righe 0 differenze. I test
  `test_precip_snow_daily.py` + `test_render_fm_webp_precip_snow.py` sono
  **110/110 passati**; il file nuovo `test_forecast_v2_quota_companion.py`
  ne aggiunge 11; `test_forecast_v2_gfs_allowlist.py` e
  `test_model_horizon_and_check_source.py` coprono il ramo quota assente e il
  gate `quota_backfill` (295 passati, 3 saltati sull'insieme mirato motore +
  compositi).

## 9. Storia: perche' il 2026-12-30 mattina era "solo accumulo" e cosa e' cambiato

La prima versione (commit 59e932c) teneva GFS013 in «solo accumulo» perche'
vedeva gfs025 come dominio separato da leggere nel renderer: checkout sparse
del solo `data/fm2/<dominio>`, leg paralleli su run diversi, orizzonti che
al 2026-12-30T17:24Z davano gfs025 154/209 contro gfs013 209/209 (~7 giorni
senza quota) e ~774 MB di frame gfs025 da scaricare per run. La domanda
successiva dell'utente («perchè GFS 0.013 senza quota neve?») ha portato alla
soluzione adottata: **leggere i 5 campi nel motore dal frame SORGENTE gfs025
dello stesso run/valid_time via HTTP Range (82 KB/frame, non 112 MB ne' 774 MB
di checkout), regridarli bilineari e scriverli nel frame gfs013**; il
renderer non cambia sorgente (legge sempre e solo i `.om` del proprio
dominio), la quota e' opzionale per frame con backfill lato motore/gate, e i
limiti residui sono dichiarati: quota a **0.25°** (orografia piu' grossolana
della griglia precipitazione 0.117°), **non validata** contro osservazioni
(GFS013 non pubblica upper-air; e' lo stesso modello NOAA GFS, regrid
dichiarato `snow_level_source: "ncep_gfs025"`, `regridded: true`), e i run
gia' pubblicati prima di questo cambio (privi di `quota_source` nel manifest)
restano senza quota finche' non arriva il run successivo. Nessuna quota
inventata: dove i 5 campi non ci sono il livello e' NaN e il motivo e'
`gfs025_frame_missing` / `gfs025_read_error`.
