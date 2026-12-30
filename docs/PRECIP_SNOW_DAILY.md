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
  **Solo per i domini che pubblicano i 5 campi di pressione**
  (`temperature_850/500hPa`, `geopotential_height_1000/850/500hPa`); per
  `ncep_gfs013` non ci sono isolinee (`snow_level_available: false`).

Vale anche per `__precip_snowlevel` (orario): stesse isolinee a 100 m
(maggiori 500 m), etichette prioritarie maggiori→minori + ricerca esaustiva
ogni 3 px, clamp a 0 m («0 m = neve al livello del mare»). Il 50 m sotto
1000 m è stato scartato (affollamento sui pendii alpini).

Gate: regione `italia` e domini espliciti in `render_fm_webp.py`:
`PRECIP_SNOW_LEVEL_DOMAINS` (= `PRECIP_SNOW_COMPOSITE_DOMAINS`) per
`__precip_snowlevel`, `PRECIP_SNOW_DAILY_DOMAINS` per `__precip_snow_daily`.
**Multimodello dal 2026-12-30**, **GFS 0.013 solo accumulo dal 2026-12-30**
(verifica sui manifest live dei branch `fm2-*`, 8/8 campi presenti in ogni
frame dal T+1 in poi per i 5 domini completi; 3/3 campi di superficie per
`ncep_gfs013`):

| dominio | branch | frame live | passo reale | `__precip_snowlevel` | `__precip_snow_daily` |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `ecmwf_ifs025` | `fm2-ecmwf` | 85 | 3 h fino a T+144, poi 6 h | abilitato | abilitato |
| `dwd_icon_eu` | `fm2-dwd` | 93 | 1 h fino a T+78, poi 3 h (81..120) | abilitato | abilitato |
| `dwd_icon` | `fm2-dwdicon` | 71 | 1 h (T+1..70) | abilitato | abilitato |
| `meteofrance_arpege_world025` | `fm2-meteofrance` | 57 | 1 h fino a T+48, poi 3 h (51..72) | abilitato | abilitato |
| `dwd_icon_d2` | `fm2-dwd` | 49 | 1 h (T+1..48) | abilitato (maschera copertura) | abilitato (maschera copertura) |
| `ncep_gfs013` | `fm2-ncep` | 209 | 1 h fino a T+120, poi 3 h | **escluso** (niente campi di pressione) | **abilitato SOLO ACCUMULO** (senza quota neve) |
| `ncep_gfs025` | `fm2-ncep` | 209 | 1 h fino a T+120, poi 3 h | escluso (nessun campo di superficie) | escluso (nessun campo di superficie) |

`ncep_gfs013` (3 campi di superficie: `precipitation`,
`snowfall_water_equivalent`, `snow_fraction`; nessuno dei 5 campi di quota):
il giornaliero si produce con gli stessi colori/scale e le stesse regole di
accumulo/fase, senza isolinee; manifest e `sectors.json` dichiarano
`snow_level_available: false` e `snow_level_null_reason:
"no_pressure_level_fields"`; tutti i campi `sl_*` sono `null` (mai 0) e
`snow_min_altitude_m` (DEM della cella più bassa con neve, non è un livello
di pressione) resta calcolato. Vedi §8; il perché non si usi `ncep_gfs025`
come fonte quota è in §9.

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
              // campi .om realmente usati: 8 con quota, 3 di superficie per
              // ncep_gfs013 (precipitation, snowfall_water_equivalent,
              // snow_fraction)
              "fields": ["precipitation", "snowfall_water_equivalent",
                         "snow_fraction", "temperature_850hPa", ...],
              // quota neve: true per i 5 domini con i campi di pressione;
              // false per ncep_gfs013 con motivo e nessuna isolinea
              "snow_level_available": true,
              "snow_level_null_reason": null,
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
          "snow_level_available": true,      // false per ncep_gfs013
          "snow_level_null_reason": null,    // "no_pressure_level_fields"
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

**Quota neve assente (GFS 0.013)**: `composite.snow_level_available: false`,
`composite.snow_level_null_reason` e `daily.snow_level_null_reason` =
`"no_pressure_level_fields"`, `snow_level_fields: []`, `fields` = i 3 campi
di superficie, `isobar_unit/isobar_interval/isobar_major_interval/level_rule/
label_unit` = `null`; il WebP non ha isolinee.

## 4. `sectors.json` — schema `meteorisk.precip_snow_daily/1`

Chiavi: `schema`, `generated_at`, `reference_time`, `run_id`, `domain`,
`region`, `timezone`, `window`, `snow_fraction_threshold`,
`snow_level_offset_m`, `phase_rule`,
`snow_level_available` (bool; false per `ncep_gfs013`),
`snow_level_null_reason` (`null` oppure `"no_pressure_level_fields"`),
`snow_level_rule`, `snow_min_altitude_rule`, `domain_coverage`, `sectors` (6 aree),
`sector_cell_counts` (celle del settore nel crop del dominio: 220/87/44/96/44/42
= 533 sul crop ECMWF 0.25; per gli altri domini dipendono dalla risoluzione),
`days` (per ogni giorno: `date`, `token`, `file`, `hours_covered`,
`expected_hours`, `partial`, `steps` = `[[valid_time,
ore_di_sovrapposizione], ...]`), `omitted_days`, `rows`.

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
| `snow_level_available` | true se il dominio ha la quota (5 domini); **false per `ncep_gfs013`** |
| `snow_level_null_reason` | `null` se la quota è disponibile; `"no_pressure_level_fields"` se manca (GFS013) |

Per `ncep_gfs013` (`snow_level_available: false`, `snow_level_null_reason:
"no_pressure_level_fields"`, anche in cima al documento): TUTTI i campi
`sl_*` e `snow_cells_sl_undefined` sono `null` (non 0: non significa «nessuna
neve» né «quota definita»); accumuli, celle, `max_*`, `rain_*`, `snow_*` e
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
  `italy`. **Multimodello 2026-12-30**: il composito giornaliero esiste per
  `ecmwf_ifs025`, `dwd_icon_eu`, `dwd_icon`, `meteofrance_arpege_world025`,
  `dwd_icon_d2` **e `ncep_gfs013`** (solo accumulo, senza quota neve); non
  per `ncep_gfs025`. `__precip_snowlevel` (orario) resta sui soli 5 domini
  con gli 8 campi (niente GFS013, niente GFS025). `fmVarKnown`: riconosciuto
  come il composito orario (basta il raster `precipitation` nel manifest
  `.om`). Il client deve seguire il **dominio selezionato**: i file stanno in
  `data/fm2-rendered/italia/<domain>/runs/<run_id>/__precip_snow_daily/`
  (stesso schema di percorso delle altre variabili); leggere
  `index.json -> domains.<domain>.variables.__precip_snow_daily` solo se
  presente, altrimenti mostrare l'assenza per quel modello (non ricadere su
  un altro dominio).
- **GFS 0.013 = «solo accumulo, senza quota neve»** (opzione/modello nel
  selettore): il manifest della variabile porta
  `composite.snow_level_available: false`, `daily.snow_level_available:
  false`, `snow_level_null_reason: "no_pressure_level_fields"`; il WebP ha
  pioggia+neve accumulata senza isolinee e `sectors.json` ha `sl_*`/`snow_cells_sl_undefined`
  null (con `snow_level_null_reason` per riga, `snow_level_available: false`).
  Il client, quando `snow_level_available === false`, deve: mostrare la mappa
  senza legenda/etichette di quota, non chiamare `sl_*` (mostrare accumuli,
  `max_snow_mm`, `max_rate_mm_h`, celle, `snow_min_altitude_m` che è DEM),
  non offrire la vista oraria `__precip_snowlevel` per GFS013 (assente:
  nessun file), e dichiarare in UI «quota neve non disponibile per GFS 0.013
  (modello senza livelli di pressione)». Se un futuro manifest avesse
  `snow_level_available: true` (es. quota da altra sorgente), la stessa UI
  può mostrare le quote: il flag è la fonte di verità, non il nome dominio.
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
  **GFS013**: accumuli + `snow_min_altitude_m` (DEM), nessuna quota.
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

## 8. NCEP GFS 0.013 — solo accumulo, senza quota neve (2026-12-30)

`ncep_gfs013` pubblica 17 variabili fra cui i **3 campi di superficie** del
composito (`precipitation`, `snowfall_water_equivalent`, `snow_fraction`) ma
**nessuno dei 5 campi di pressione** (`temperature_850/500hPa`,
`geopotential_height_1000/850/500hPa`): verificato sui frame live del run
2026-12-30T12Z (`2026-12-30T1300.om`, 17 child, 0 dei 5 campi quota presenti;
campi controllati anche sugli altri frame dal T+1). Per questo:

- **gate**: `PRECIP_SNOW_LEVEL_DOMAINS` (= `PRECIP_SNOW_COMPOSITE_DOMAINS`,
  orario `__precip_snowlevel`) resta sui 5 domini con 8/8 campi;
  `PRECIP_SNOW_DAILY_DOMAINS` aggiunge `ncep_gfs013` per il solo
  `__precip_snow_daily`. `PRECIP_SNOW_DAILY_NO_SNOW_LEVEL_DOMAINS =
  {"ncep_gfs013"}`; `precip_snow_daily_fields("ncep_gfs013")` = i 3 campi di
  superficie; `precip_snow_snow_level_available(domain)` = True solo per i 5
  domini con i livelli di pressione.
- **regole**: accumulo, passo (differenza reale fra `valid_time` consecutivi:
  1 h fino a T+120, poi 3 h), fase conservativa (`neve = SWE` se
  `snow_fraction >= 0.5` e `SWE > 0`; `pioggia = P - neve`), ripartizione
  oraria Europe/Rome, `hours_valid`, giorni parziali/omessi: **invariati**.
  `precip_snow_daily_step` accetta i 5 campi quota `None`: in quel caso
  `snow_level` è NaN ovunque e pioggia/neve/maschera sono identici al caso
  completo (test dedicato).
- **WebP**: stessi colori/scale (`precipitation_24h`, `snow_solid`), **nessuna
  isolinea** (nessuna chiamata a `_draw_snow_level_contours`; `contour` del
  post-pass = 0 livelli/0 etichette).
- **flag manifest** (`latest.json`): `composite.snow_level_available: false`,
  `composite.snow_level_null_reason: "no_pressure_level_fields"`,
  `composite.snow_level_fields: []`, `composite.fields` = i 3 campi di
  superficie, `isobar_unit/isobar_interval/isobar_major_interval/level_rule/
  label_unit` = `null`; `daily.snow_level_available: false`,
  `daily.snow_level_null_reason: "no_pressure_level_fields"`. Per i 5 domini
  con quota i flag sono `true`/`null` e i campi esistenti non cambiano.
- **flag `sectors.json`**: in cima `snow_level_available` /
  `snow_level_null_reason`; per ogni riga gli stessi due campi. Con
  `snow_level_available: false` **tutti** i campi `sl_*` e
  `snow_cells_sl_undefined` sono `null` (mai 0); accumuli, celle, `max_*`,
  `rain_*`, `snow_*` e `snow_min_altitude_m` (DEM della cella più bassa con
  neve: non è un livello di pressione) restano calcolati; `null_reason`
  (copertura) resta `null` se la riga è osservata.
- **copertura**: la griglia GFS013 0.117° non ha un centro esattamente a
  36.5N/6.5E; il primo centro del crop `italia` è 36.6092 (precedente 36.4920
  fuori regione). `_grid_covers_italia` è stata resa **simmetrica** (anche
  sotto il bordo inferiore vale il test sul centro precedente, come già sopra
  il bordo superiore): `ncep_gfs013` risulta `domain_coverage.complete: true`
  (2418 celle: Nord 1000, Centro Tirreno 397, Centro Adriatico 193, Sud 450,
  Sicilia 189, Sardegna 189; `sectors_outside_bbox: []`,
  `sectors_partial_bbox: []`). Per i 5 domini esistenti e per D2 il risultato
  non cambia (verificato: complete già true/false come prima; test GFS013
  aggiunto).
- **workflow**: `forecast-maps-ncep.yml`, job `engine`, sparse-checkout +
  `data/geography` (serve a `sectors.json`: `regions_data.json`,
  `province_italiane.geojson`, `orography_it_0p05.json`). `render-merge`,
  `forecast-maps-index.yml` e `publish_fm2_render_block.py` già per dominio:
  nessuna modifica (verificato).

### Misure reali (host locale, frame live fm2-ncep, run 2026-12-30T12Z)

Script `work_snow_gfs/tools/measure_gfs013_real.py`, evidenze
`work_snow_gfs/evidence/gfs013_real.json`. 25 frame reali
`2026-12-30T23Z..2026-12-31T23Z` (16,19 MB), `render_domain --vars
__precip_snow_daily --workers 1`:

- giorno **2026-12-31**: 24 passi da 1 h, **24/24 h complete** (non
  parziale), 0 giorni omessi; WebP 613×729 **61.098 B** (sha256
  `9daa81098d6d23967ae667e83700da9fd00d1f8279c271905133451aa53167ef`);
  `sectors.json` **7.983 B**; tempi: read 0,128 s, accumulo 0,185 s,
  render 1,024 s, settori 0,779 s, post-pass 2,115 s (parete `render_domain`
  2,29 s).
- verifica indipendente (lettura diretta dei 24 `.om`): max diff pioggia,
  neve e totale = **0,0**; `rain + snow == ptotal` diff 0,0; `hours_valid`
  24..24; totale pioggia 30.018,2 mm, neve 15.877,4 mm (max 53,8 mm).
- settori (31/12): Nord 1000 celle, 344 con neve, 768 con pioggia,
  `max_snow_mm` 53,8, `snow_min_altitude_m` 360; Centro Tirreno 9 neve /
  397 pioggia, max 0,4, alt 833; Centro Adriatico 5 neve / 154 pioggia,
  max 0,2, alt 1105; Sud/Sicilia/Sardegna 0 neve (`max_snow_mm` 0,0,
  `snow_min_altitude_m` null); **tutte** le righe `snow_level_available:
  false`, `snow_level_null_reason: "no_pressure_level_fields"`, `sl_*` null,
  `sl_min_on_snow_m`/`sl_med_on_snow_m` null.
- regressione `dwd_icon_eu` (24 frame reali 31/12, base vs build): WebP
  **byte-identico** (sha256
  `483c4d4a11eb7730eadb341fd890982514206dc55ebf3d5bfe211e87ed0cf35b`),
  record e telemetria isolinee identici, campi vecchi di tutte le righe di
  `sectors.json` **0 differenze**; chiavi nuove solo additive
  (`snow_level_available`, `snow_level_null_reason` in cima e per riga).

## 9. Perché GFS 0.013 NON usa i 5 campi di quota di GFS 0.025 (verificato 2026-12-30)

Domanda: `ncep_gfs025` pubblica 22 variabili, fra cui i 5 campi di
pressione; essendo lo stesso modello GFS a risoluzione diversa, si potrebbe
calcolare `FL-500` per GFS 0.013 riproiettando i 5 campi di GFS 0.025 sulla
griglia 0.013? **Verifica** (`work_snow_gfs/tools/probe_gfs025_quota.py`,
`evidence/gfs025_quota_probe.json`):

- **campi**: nel frame live `ncep_gfs025 2026-12-30T1300.om` (3.704.664 B,
  22 child) i 5 campi quota **ci sono tutti** (`temperature_850hPa`,
  `temperature_500hPa`, `geopotential_height_1000/850/500hPa`; c'è anche
  `freezing_level_height`); nel frame `ncep_gfs013` omonimo (541.704 B,
  17 child) 0/5 quota e 3/3 superficie.
- **griglie**: gfs025 1440×281 a 0.25° (20..90N, −180..180);
  gfs013 470×239 a 0.117° (lat 34.0319..61.9134, lon −15.0000..39.9609).
  Tutti i **112.330/112.330** punti gfs013 cadono dentro la griglia gfs025
  (100%); un regrid bilineare riproduce un campo lineare con errore max
  6,8e-13. Demo FL−500 sul frame reale (non integrata): 99,86% di punti
  finiti, min −554,2 m, mediana 767,5 m, max 3.119,8 m. Quindi **dal punto di
  vista geometrico si può fare**.

**Perché non è stato adottato (resta «solo accumulo»):**

1. **Pipeline/Percorsi**: `ncep_gfs025` e `ncep_gfs013` sono due leg
   separati della matrice sullo stesso workflow, su runner diversi, con
   checkout sparse del **solo** `data/fm2/<dominio>`; il renderer legge solo
   `domain_dir` (nessun path cross-dominio esiste: andrebbe aggiunto) e la
   directory sorella sul runner non c'è (e, se ci fosse, sarebbe quella del
   run precedente: il leg gfs025 pubblica su `fm2-ncep` in parallelo).
2. **Allineamento/lag dei run (misurato)**: 2026-12-30T17:24Z stesso run 12Z
   ma gfs025 **154/209** frame contro gfs013 **209/209** → 55 frame mancanti
   (dal 2027-01-08T18Z, ~7 giorni); alle 11:07Z **30/209** contro **90/209**.
   Il giornaliero copre ~16 giorni: quei giorni resterebbero senza quota, e
   il recupero del fratello dopo il post-pass non farebbe ripartire il
   giornaliero (gate incrementale: `frames_done == 0` → riuso). Per l'orario
   è peggio: il render è in streaming mentre gfs025 pubblica dopo.
3. **Costo**: i frame gfs025 pesano 3,70 MB l'uno × 209 ≈ **774 MB** di
   checkout extra per il leg gfs013 a ogni run (i 209 frame gfs013 sono
   ~0,6 MB l'uno, nel campione 25 frame = 16,19 MB).
4. **Accuratezza**: la quota FL−500 calcolata a 0,25° perde l'orografia
   0,117° e non è validabile (GFS013 non pubblica upper-air): sarebbe da
   dichiarare «stesso modello, regrid 0.25°» con copertura onesta per giorno.

Adozione pulita in futuro (non un fix del renderer): far leggere i 5 campi
dal **motore** per lo stesso `reference_time` da
`data_spatial/ncep_gfs025`, regrid in engine, retry/completamento coordinato
con la pubblicazione gfs025 e fallback «solo accumulo» per run/giorno; il
client legge già `snow_level_available` (fonte di verità, non il dominio).
