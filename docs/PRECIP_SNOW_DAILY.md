# `__precip_snow_daily` — «Piogge previste»: accumulo giornaliero e quota neve per settore

Documento di contratto del composito giornaliero pubblicato dal renderer
(`scripts/forecast_v2/render_fm_webp.py`, post-pass
`render_precip_snow_daily_pass`). Integrazione client: fase successiva (nessuna
modifica a `mri-light-*.html` in questa consegna).

## 1. Che cos'è

Un'immagine WebP **per giorno civile Europe/Rome** (385×453, regione `italia`)
con:

- **pioggia accumulata** nel giorno (mm/24 h) — palette `precipitation_24h`
  (18 bande, stessi colori di `precipitation`, breakpoint
  `0, 0.5, 1, 2, 3, 5, 8, 12, 15, 20, 30, 40, 60, 80, 100, 125, 150, 200` mm);
- **neve accumulata** (mm di acqua equivalente) — palette `snow_solid`
  (0..30 mm);
- **isolinee della quota neve minima del giorno** (`FL − 500 m`, minimo per
  cella fra i passi del giorno) ogni 100 m, maggiori ogni 500 m, etichette
  `NNNN m` con la stessa politica dell'orario (`_draw_snow_level_contours`).

Vale anche per `__precip_snowlevel` (orario): stesse isolinee a 100 m
(maggiori 500 m), etichette prioritarie maggiori→minori + ricerca esaustiva
ogni 3 px, clamp a 0 m («0 m = neve al livello del mare»). Il 50 m sotto
1000 m è stato scartato (affollamento sui pendii alpini).

Gate: **solo** dominio `ecmwf_ifs025` e regione `italia` (come l'orario).

## 2. Regole di accumulo

- `precipitation` nei frame `.om` è l'accumulo **del passo** che termina al
  `valid_time` (3 h fino a T+144, poi 6 h); `snowfall_water_equivalent` (SWE)
  è la parte solida dello stesso passo; `snow_fraction = clip(SWE/P, 0, 1)`.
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
data/fm2-rendered/italia/ecmwf_ifs025/runs/<run_id>/__precip_snow_daily/
  YYYY-MM-DDT0000.webp     un WebP per giorno
  sectors.json             schema meteorisk.precip_snow_daily/1
  latest.json              manifest della variabile (stesso schema degli altri)
```

La geografia serve al calcolo dei settori (`data/geography/regions_data.json`,
`province_italiane.geojson`, `orography_it_0p05.json`): il checkout del job
`engine` di `forecast-maps-ecmwf.yml` include `data/geography` nello
`sparse-checkout`. Se la geografia manca, il post-pass scrive comunque i WebP
ma NON `sectors.json`, e il manifest lo dichiara (`daily.sectors_file: null`,
`daily.sectors_available: false`, riga `! __precip_snow_daily: sectors.json
non calcolato` nel log).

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
              "snow_min_mm": 0.05, "isobar_interval": 100.0,
              "isobar_major_interval": 500.0, "label_unit": "m", ...},
"daily": {"schema": "meteorisk.precip_snow_daily/1",
          "timezone": "Europe/Rome", "window": "local_day",
          "sectors_file": "sectors.json", "sectors_available": true,
          "days": 12,
          "days_partial": ["2026-12-29", "2027-01-09"],
          "omitted_days": [{"date": "2027-01-13", "hours_covered": 1.0,
                            "reason": "hours_covered<6"}],
          "phase_rule": "...", "token_rule": "...",
          "rain_scale": "precipitation_24h", "snow_scale": "snow_solid",
          "sector_areas": ["Nord", "Centro Tirreno", "Centro Adriatico",
                           "Sud", "Sicilia", "Sardegna"],
          "sectors_cells": {"Nord": 220, "Centro Tirreno": 87, ...}}
```

## 4. `sectors.json` — schema `meteorisk.precip_snow_daily/1`

Chiavi: `schema`, `generated_at`, `reference_time`, `run_id`, `domain`,
`region`, `timezone`, `window`, `snow_fraction_threshold`,
`snow_level_offset_m`, `phase_rule`, `snow_level_rule`,
`snow_min_altitude_rule`, `sectors` (6 aree), `sector_cell_counts` (220/87/44/
96/44/42 = 533 celle dentro le province), `days` (per ogni giorno: `date`,
`token`, `file`, `hours_covered`, `expected_hours`, `partial`, `steps` =
`[[valid_time, ore_di_sovrapposizione], ...]`), `omitted_days`, `rows`.

`rows`: una riga per **ogni giorno × ognuna delle 6 macro-aree**
(`ITALIA_AREAS` del client: Nord, Centro Tirreno, Centro Adriatico, Sud,
Sicilia, Sardegna). Se il settore non ha neve nel giorno i campi neve/quota
sono `null` (la riga esiste comunque).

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

- Costante `FM_SYNTH_PRECIP_SNOW_DAILY = '__precip_snow_daily'`, dominio
  `ecmwf_ifs025`, regione `italy`. `fmVarKnown`: riconosciuto come il
  composito orario (basta il raster `precipitation` nel manifest `.om`).
- Modalità **Giorni** (default della voce «Piogge previste»): nessuna
  animazione, play/slider/preload nascosti e `fmStartPreload`/`fmPreloadQueue`
  non accodano nulla per questo id; chip dei giorni da
  `index.json -> domains.ecmwf_ifs025.variables.__precip_snow_daily.themes.light.valid_times`
  (token `YYYY-MM-DDT00:00Z`), selezione = `fmIdx` sul gruppo della timeline
  (`timeline_groups.<gid>.timeline`), URL frame = `<dir>/<file>` come oggi;
  se un giorno è `partial` (campo `partial: true` in `latest.json` /
  `days[].partial` in `sectors.json`) mostrare «parziale».
- Tabella settori: `GET <data/fm2-rendered>/italia/ecmwf_ifs025/runs/<run_id>/__precip_snow_daily/sectors.json`
  (una volta per run, ~42 KB): righe del giorno selezionato, settori con
  `snow_cells > 0`; mostrare «neve nel modello fino a `snow_min_altitude_m` m»,
  «quota FL−500 minima `sl_min_on_snow_m` m», e quando
  `lowest_snow_cell_dz_sl_minus_alt ≥ 200` e `max_rate_mm_h ≥ 2` l'avviso
  «neve N m sotto la stima statica».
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
