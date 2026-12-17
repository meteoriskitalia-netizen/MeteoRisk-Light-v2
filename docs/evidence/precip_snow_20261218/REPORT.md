# Release 1.3.1.15 (BUILD 253) — «Piogge previste» (ECMWF): pioggia, neve viola e isolinee quota neve

**Data**: 2026-12-18. **PEZZO MAPPA PIOGGE PREVISTE** (work_snowmap). Base riletta da `main`: snapshot **1.3.1.14 (BUILD 252)**, commit `a35a64a30df635aa93504873f0fc2a544ca8925f` (2026-12-17T22:51:51Z), tree `cf44d02f302e03fe00eff3c9d560880234c67723`, 1109 file; `mri-light-1.3.1.14.html` **4.733.014 B** sha256 `75a3e4d2da16be200fb7de0e55c7ffaf97ada8c4dfef2b897252d891f1a40a37` (guardia OK), `VERSION` 512.433 B sha256 `77e65271c5457a21855c8520feb53af63cffce26c478093237f93ed0db7e4db6`, `sw.js` 36.341 B sha256 `16e778076b9e6b2fb6038ed5e66cf7065734166968cb1bae6b230c0c02e4e582`; `render_fm_webp.py` 260.547 B sha256 `bf37ad028112522f05805984c9b0493bdd834e2112f0791f215efd6c6ba50e67`, `color_scales.json` 182.620 B sha256 `5c1e967b3edc28d1e6c2aa2138b2893f37f4da5d21d7858dc74843c16d619bae` (`fetch_base.txt`, `base_archive_record.json`). Guardia pre-push: ogni MOD/DEL deve avere su `main` lo stesso blob della base; ogni ADD non deve esistere.

Scelte applicate (confermate dall'utente): colore neve **viola/lavanda**; soglia neve `snow_fraction >= 0,5` con `SWE > 0`; accumulo **passo del modello** (`precipitation`, `snowfall_water_equivalent`, `snow_fraction`: mm su 3 h fino a T+144, 6 h dopo); isolinee **quota neve = FL − 500 m ogni 500 m** con etichette numeriche `NNNN m`; etichetta voce **«Piogge previste»**; attiva = sostituisce i poligoni, uscita = li ripristina; **solo Italia** (385×453), run corrente + 2 precedenti; solo `#metric-select` in questa consegna.

---

## A. Renderer (`scripts/forecast_v2/render_fm_webp.py` + `color_scales.json`)

### A1. Composito `__precip_snowlevel`

Nuova voce in `COMPOSITE_VARS` (`kind: precip_snowlevel`, `raster: precipitation`, 8 `fields`): legge dallo **stesso frame** `.om` `precipitation`, `snowfall_water_equivalent`, `snow_fraction`, `temperature_850hPa`, `temperature_500hPa`, `geopotential_height_1000hPa`, `geopotential_height_850hPa`, `geopotential_height_500hPa`. `temperature_2m` esiste nel frame ma **non** è usato dalla formula (nessun dato inutile letto). Calcolo sulla griglia SORGENTE prima di crop/resample:

- **maschera neve** = `snow_fraction >= 0,5` **e** `SWE > 0` (`snow_fraction` NaN → 0, come nel campo ECMWF dove è NaN se precipitation ≤ 0);
- **neve** (mm acqua equivalente) = `SWE` dove la maschera è vera, altrimenti 0 → palette nuova **`snow_solid`**;
- **pioggia** (mm) = `max(precipitation − SWE, 0)` fuori dalla maschera, altrimenti 0 → palette **`precipitation`** (18 bande invariata). Il clip a 0 è dichiarato: su ECMWF SWE può superare `precipitation` di ~0,1 mm (misurato nel report di ricognizione), mai produrre pioggia negativa;
- **quota neve** (m) = `FL − 500`:
  `T1000* = T850 + 6.5·(Z850−Z1000)/1000` (solo ramo freddo `T850 ≤ 0`);
  `FL` = interpolazione lineare del primo passaggio `>0 → ≤0 °C` tra `(Z1000,T1000*)`, `(Z850,T850)`, `(Z500,T500)`.
  Ramo caldo (`T850 > 0`): passaggio 850–500 se `T500 ≤ 0`, altrimenti NaN. Ramo freddo: passaggio `T1000*`–`T850` se `T1000* > 0`, altrimenti NaN (FL sotto il livello 1000 hPa → nessuna isolinea positiva). Nessun `freezing_level_height` inventato: il campo non esiste in ECMWF (0/85 frame);
- **isolinee**: `contour_interval_for` = **500 m** (default tutte le regioni; il composito esiste solo su italia), etichette `_format_level(level, 500) + " m"` (es. `1500 m`), linea bianca con casing scuro `(15,23,42,150)`, `strict_labels` + inchiostro adattivo (stesse opzioni del composito strip `__pressure_geopot`); nessuna etichetta scritta sul raster.

**Gate esplicito**: `COMPOSITE_DOMAINS["__precip_snowlevel"] = {"ecmwf_ifs025"}`, `COMPOSITE_REGIONS[...] = {"italia"}` con `composite_allowed(domain, region)` applicato in 4 punti (aggiunta automatica del composito nel ciclo frame, filtro nomi con `--vars`, stato incrementale, seconda serratura nel worker). `composite_ready` richiede tutti gli 8 campi: il **T+0** (senza precipitation/SWE/snow_fraction) è escluso → **84/85 frame compositabili** (stesso comportamento di `precipitation`, 84 valid_times).

**Palette `snow_solid`** in `color_scales.json` (light == dark, unit `mm`, 16 bande sugli stessi breakpoint di `snowfall_water_equivalent`: `0, 0.1, 0.2, 0.5, 1, 2, 3, 4.5, 6, 8, 10, 12.5, 15, 20, 25, 30`): banda `[0,0.1)` trasparente, poi `#ddd6fe → #c4b5fd → #a78bfa → #8b5cf6 → #7c3aed → #6d28d9 → #5b21b6 → #4c1d95 → #581c87 → #701a75 → #86198f → #9d174d → #881337 → #630e28 → #3c0818`. Nessun colore in comune con `precipitation` (test).

**Digest incrementale**: `scale_sha256` per i compositi con `extra_scales` include la scala raster (`precipitation`), la scala neve (`snow_solid`) e `digest_style` (soglia 0,5, offset 500 m, intervallo 500, colori/casing isolinee, `label_unit`). Gli altri digest restano **identici** alla formula storica (verificato: `scale_sha256.__pressure_geopot == scale_sha256.geopotential_height_500hPa`, `precipitation` == formula storica).

**Manifest per-variabile**: blocco `composite` dedicato con `kind`, `raster`, `rain_scale`, `snow_scale`, `snow_fraction_threshold`, `snow_level_offset_m`, `snow_level_formula`, `fields`, `isobar_unit: "m"`, `isobar_interval: 500`, `label_unit: "m"`, `label_font_px`, `regions: ["italia"]`, `domains: ["ecmwf_ifs025"]` (estratto reale in `manifest_italia_ecmwf___precip_snowlevel.json`). Il blocco di `__pressure_geopot` è invariato.

**Workflow**: nessuna modifica a `forecast-maps-ecmwf.yml` (che non passa `--vars`, quindi aggiunge il composito automaticamente; `publish_fm2_render_block.py`, `--index-only` e `build_timeline_index.py` sono generici). L'incrementale esistente pubblica il composito in `fm2-rendered/italia/ecmwf_ifs025/runs/<run>/__precip_snowlevel/` e lo include in `index.json`/`timeline.json`; la retention a 3 run (`prune_fm2_run_index.py --keep 3`) vale per tutte le variabili.

### A2. Verifica su frame ECMWF reali e tempi MISURATI

Frame scaricati dal branch `fm2-ecmwf` (run **2026-12-17T12:00Z**, T+0, T+6 18Z, T+60 20/12 00Z, T+120 22/12 12Z, T+348 31/12 12Z), render con `--domains ecmwf_ifs025 --vars __precip_snowlevel --north-projection disc` e **`--method 4`** (lo stesso del workflow; il default del renderer è 6):

| Prova | Output | In-render | Wall | WebP |
| :--- | :--- | ---: | ---: | ---: |
| 1 frame (18Z), `--workers 1` | 385×453, 1 file | 1,3 s | 2,39 s | 55.608 B |
| 4 frame (18Z, 20/12 00Z, 22/12 12Z, 31/12 12Z), `--workers 1` | 385×453, 4 file | 2,9 s | 3,83 s | 227.340 B |
| 4 frame, `--workers 4` | 385×453, 4 file | 5,0 s | 6,01 s | 227.340 B |
| 1 frame con default `--method 6` (non produzione) | 1 file | 8,6 s | 9,61 s | 53.308 B (7,54 s in `PIL._webp.WebPEncode`) |

- **Costo marginale seriale** (`--method 4`, questo host): `(2,9 − 1,3) / 3 = 0,53 s/frame` (Italia). Stima **84 frame seriali ≈ 1,3 + 83×0,53 ≈ 45,5 s** (stima, non misura dei 42 frame restanti); con `--workers 4` l'avvio del pool domina su 4 frame (5,0 s), su 84 frame è parallelism allineato al resto del renderer. Nel render ECMWF completo (41 variabili × 84 frame × 3 regioni) il composito aggiunge **1 file per frame solo su Italia**: costo relativo < 1–2%. Il valore "5–7 min" del report di ricognizione era una stima basata sul metodo 6 (encoding Pillow 7,5 s/frame misurato qui): con il metodo 4 di produzione il costo è ~8× minore.
- **T+0**: il frame 12Z non è compositabile (campi assenti) → 4 file prodotti sui 5 frame presenti, il log riporta `vars absent in frame: __precip_snowlevel` (con `--vars` esplicito; in modalità automatica T+0 viene semplicemente saltato).
- **Gate**: nessun file in `europa/`, `north/`, `domain/`; solo `italia/ecmwf_ifs025/runs/20261217T120000Z/__precip_snowlevel/*.webp` (4 file).
- **Immagini**: `preview_2026-12-20T0000.png` e `preview_2026-12-17T1800.png` (PNG ingranditi 2× su fondo scuro, dai WebP reali). Neve viola/lavanda visibile sulle Alpi NW; pioggia blu/verde/giallo; isolinee bianche con etichette `1000 m`, `1500 m`, `2000 m`, `2500 m`. Conteggio pixel sul WebP `--method 4`: 18Z 664 px neve / 1.402 px isolinea bianca; 20/12 00Z **9.929 px neve**; 22/12 12Z 8.626; 31/12 12Z 8.745. Dimensioni 385×453 verificate su tutti.
- **Indice/timeline**: `--index-only` sul render di prova produce `index.json` con `ecmwf_ifs025.variables.__precip_snowlevel` (count 4, dir `ecmwf_ifs025/runs/20261217T120000Z/__precip_snowlevel`); `build_timeline_index.py` produce `variables.__precip_snowlevel.group = "g0"` con 4 frame.
- **Storage**: 4 WebP = 227.340 B (55–60 KB/frame) → stima ~4,6 MB per run lungo (84 frame), ~14 MB con 3 run.

---

## B. Client (`mri-light-1.3.1.15.html`)

- **Voce**: `<option value="precip_snow">Piogge previste</option>` in `#metric-select`, subito dopo «Rischio complessivo»; le voci di sviluppo restano nascoste/disabilitate.
- **Attivazione** (`selectMetric('precip_snow')` → `snowMapActivate()`): `fmDomain='ecmwf_ifs025'`, `fmVariable='__precip_snowlevel'`, `fmRegion='italy'` (→ server `italia`), `fmRegionUserChosen=true`, `fmRunManual=false`; apertura di `#forecast-maps-panel` riusando `toggleForecastMaps()` (stesso player, slider, run selector, preload, status); classe `fm-snow-preset` che nasconde i 3 `.fm-row` (dominio/variabile/area) via CSS; titolo `Piogge previste · ECMWF IFS 0.025`; nascosti `.time-controls`, `#hour-slider-wrap`, `#legend-container`; `fmOverlayVariable=null`.
- **Legenda dedicata** (`fmPrecipSnowLegend`, ramo di `fmUpdateLegend`): barra **Pioggia** (18 bande `FM_PRECIP_COLORS`, unità `mm · 3 h`/`6 h` dal passo dei valid_times), barra **Neve (acqua equivalente) · mm · viola/lavanda** (16 bande `FM_SNOWSOLID_COLORS`), righe: `Neve colorata dove snow_fraction ≥ 0,5 (SWE > 0)`, `Isolinee bianche: quota neve (m) = zero termico − 500 m · ogni 500 m`, nota `Quota neve stimata da ECMWF FL−500 (±300 m)`, fonte `ECMWF IFS 0.025 via Open-Meteo (CC BY 4.0)`.
- **Mappa**: raster WebP su `forecastMapsPane` (z 360) con opacità 0,74 come le mappe previsionali; confini nazionali/costaline Natural Earth su `forecastGeographyPane` (z 411) sopra il raster, come già fa `toggleForecastMaps` (`fmSetForecastGeographyVisible(true)`); i poligoni provinciali/legenda rischi sono nascosti da `fmHideRiskOverlays()`.
- **Uscita** (`snowMapDeactivate`): chiude il pannello con lo stesso `toggleForecastMaps()` (ferma player, rimuove layer, `fmRestoreRiskOverlays`), ripristina classe/titolo, `legend-container`, `.time-controls`, `#hour-slider-wrap` (regola tempmax/tempmin) e il preset FM precedente (dominio/variabile/regione/run). Agganci: `selectMetric` con altra metrica; `toggleForecastMaps` se il pannello viene chiuso mentre `snowMapActive` (riporta `#metric-select` a `risk` e ridipinge i poligoni); `productDefs().rischi.off` chiama `snowMapDeactivate()` prima di `syncProductUI()` (altrimenti «Mappe previsionali» troverebbe il pannello già attivo). `updateMapColors` e `renderLegend` escono subito con `snowMapActive`.
- **Nessun fallback `.om`**: in `fmRebuild`, se `fmVariable === '__precip_snowlevel'` e il WebP composito manca, i layer vengono rimossi e lo status dichiara «Piogge previste: WebP composito non disponibile per questa run. Arriverà col prossimo ciclo ECMWF.» (il raster `.om` di `precipitation` non conterrebbe né neve colorata né isolinee quota neve). `fmLoadDomain` riconosce il composito come variabile sintetica se il dominio ha `precipitation`; `fmRasterVarFor`, `fmVarLabel` («Piogge previste»), `fmContourInterval` (0) aggiornati.
- **Palette client**: `FM_SNOWSOLID_BREAKPOINTS/COLORS/COLOR_SCALE` identici a `scales.snow_solid` di `color_scales.json`; `snow_solid` registrata in `FM_COLOR_SCALE_OVERRIDES`.

---

## C. Test e verifiche (MISURATI)

| Verifica | Esito |
| :--- | :--- |
| `pytest scripts/tests/test_render_fm_webp_precip_snow.py scripts/tests/test_render_fm_webp_composite.py scripts/tests/test_color_scales_anomaly.py scripts/tests/test_html_js_syntax.py -q --capture=sys` | **80 passed in 7.77s** (`pytest_dedicated.txt`) — 31 nuovi test sul composito |
| `node scripts/tests/test_precip_snow_map.mjs` | **PASS (45/45 controlli)** (`mjs_precip_snow_map.txt`) |
| `node scripts/tests/test_fm_webp_palette_sync.mjs` | **PASS 167/167** (sezione K snow_solid, con prova di sensibilità) (`mjs_palette_sync.txt`) |
| `pytest scripts/tests/test_html_js_syntax.py -q --capture=sys` | **1 passed** (`node --check` su ogni blocco `<script>` inline) |
| `node --check` blocchi `<script>` inline (13) + `sw.js` | **13/13 OK, sw.js OK** (`node_check.txt`) |
| Suite `.mjs` (53 file) | **38 PASS / 15 exit 1**; i 15 nomi sono **identici alla base** (rieseguiti sulla base: 15/15 exit 1), nessuna regressione |
| `pytest scripts/tests/radar_engine -q --capture=sys` | **in corso al primo commit / esito nella sezione E aggiornata** (log `pytest_radar_engine.txt` aggiunto dal commit successivo) |

Nuovi test renderer (`test_render_fm_webp_precip_snow.py`, 31 casi): definizione e 8 campi; palette raster; gate dominio/regione (8 combinazioni); `composite_ready` su tutti i campi e T+0; intervallo 500 m e `label_unit`; formula quota neve nei 4 rami (caldo, freddo, T1000*≤0, T500>0, NaN); campi pioggia/neve (soglia 0,5, clip a 0, NaN→pioggia, SWE>0); scala `snow_solid` (16 bande, trasparenza, distinta dalla pioggia); digest composito include neve/stile, digest esistenti invariati; livelli isolinee 500 m ed etichetta `1500 m`.
Nuovi test client (`test_precip_snow_map.mjs`, 45 controlli): struttura select/pannello/CSS; modulo FM reale in vm (costanti, `fmRasterVarFor`, `fmVarLabel`, `fmContourInterval`, legenda dedicata con tutte le diciture e passo 3 h); `snowMapActivate`/`snowMapDeactivate` su DOM finto (preset, classi, titolo, controlli, chiusura via `toggleForecastMaps`, ripristino preset, `panelAlreadyClosed`, pannello già attivo, doppia attivazione); 12 check di wiring statico (`selectMetric`, `updateMapColors`, `renderLegend`, `rischi.off`, `toggleForecastMaps`, `fmLoadDomain`, `fmRebuild`, ecc.).

---

## D. Limiti dichiarati

- La quota neve `FL − 500 m` è una **regola empirica già adottata dall'app** (`±300 m`), non una misura: nel report di ricognizione l'errore mediano contro il FL nativo di GFS/DWD è 55/84 m su 12 punti e 7 giorni (controllo, non verità). Le isolinee possono non coincidere con il bordo della neve ECMWF (misurato su 23 frame del run 12Z: es. 22/12 12Z 43/124 celle).
- `snowfall_water_equivalent` su ECMWF è una **stima del fornitore** (può superare `precipitation` di ~0,1 mm): la pioggia è `max(precipitation − SWE, 0)`.
- Il **T+0** non ha `precipitation`/SWE/snow_fraction: il composito parte dal primo frame successivo (84/85). Le run pubblicate **prima** di questa release non hanno il composito finché il renderer nuovo non le ri-renderizza: la timeline di `__precip_snowlevel` contiene solo i run resi col codice nuovo (il prodotto vive di run corrente + 2 precedenti man mano che la retention avanza).
- Nessuna validazione spaziale/POD/FAR della mappa neve (nessuna etichetta indipendente usata qui). Non è stato toccato il modello dati né aggiunta la voce al menu «Mappe previsionali» (solo `#metric-select`, come da consegna).
- Il composito è renderizzato **solo per `italia` (385×453)** e solo `ecmwf_ifs025`: le altre regioni/domini non hanno il file per costruzione (gate testato). L'isolinea a quota ≤ 0 m (FL < 500 m) verrebbe etichettata con il valore negativo/zero calcolato: nel campione Italia del report non si presenta; nessuna soglia di taglio inventata.
- Verifica UI in browser reale (CDP) e dati pubblicati: vedi sezione E (commit successivo, dopo push/Pages/workflow).

---

## E. File e release

(sezione aggiornata dopo push/Pages e verifica live)
