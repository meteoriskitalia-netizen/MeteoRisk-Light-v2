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

Gate: regione `italia` e i domini di `COMPOSITE_DOMAINS` /
`PRECIP_SNOW_COMPOSITE_DOMAINS` in `render_fm_webp.py` (stesso gate per
`__precip_snowlevel` e `__precip_snow_daily`). **Multimodello dal 2026-12-30**
(verifica sui manifest live dei branch `fm2-*`, 8/8 campi presenti in ogni
frame dal T+1 in poi):

| dominio | branch | frame live | passo reale | esito |
| :--- | :--- | ---: | :--- | :--- |
| `ecmwf_ifs025` | `fm2-ecmwf` | 85 | 3 h fino a T+144, poi 6 h | abilitato |
| `dwd_icon_eu` | `fm2-dwd` | 93 | 1 h fino a T+78, poi 3 h (81..120) | abilitato |
| `dwd_icon` | `fm2-dwdicon` | 71 | 1 h (T+1..70) | abilitato |
| `meteofrance_arpege_world025` | `fm2-meteofrance` | 57 | 1 h fino a T+48, poi 3 h (51..72) | abilitato |
| `dwd_icon_d2` | `fm2-dwd` | 49 | 1 h (T+1..48) | abilitato con maschera copertura |
| `ncep_gfs013` | `fm2-ncep` | 90 | 1 h | ESCLUSO: mancano i 5 campi di quota |
| `ncep_gfs025` | `fm2-ncep` | 30 | 1 h | ESCLUSO: nessun campo di superficie |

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
              "snow_min_mm": 0.05, "isobar_interval": 100.0,
              "isobar_major_interval": 500.0, "label_unit": "m", ...},
"daily": {"schema": "meteorisk.precip_snow_daily/1",
          "timezone": "Europe/Rome", "window": "local_day",
          "sectors_file": "sectors.json", "sectors_available": true,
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

## 4. `sectors.json` — schema `meteorisk.precip_snow_daily/1`

Chiavi: `schema`, `generated_at`, `reference_time`, `run_id`, `domain`,
`region`, `timezone`, `window`, `snow_fraction_threshold`,
`snow_level_offset_m`, `phase_rule`, `snow_level_rule`,
`snow_min_altitude_rule`, `domain_coverage`, `sectors` (6 aree),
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
  `italy`. **Multimodello 2026-12-30**: i compositi esistono per i domini
  `ecmwf_ifs025`, `dwd_icon_eu`, `dwd_icon`, `meteofrance_arpege_world025`,
  `dwd_icon_d2` (non per `ncep_gfs025`/`ncep_gfs013`). `fmVarKnown`:
  riconosciuto come il composito orario (basta il raster `precipitation` nel
  manifest `.om`). Il client deve seguire il **dominio selezionato**: i file
  stanno in `data/fm2-rendered/italia/<domain>/runs/<run_id>/__precip_snow_daily/`
  (stesso schema di percorso delle altre variabili); leggere
  `index.json -> domains.<domain>.variables.__precip_snow_daily` solo se
  presente, altrimenti mostrare l'assenza per quel modello (non ricadere su
  un altro dominio).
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
  «neve N m sotto la stima statica». **D2**: usare `outside_domain` /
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
