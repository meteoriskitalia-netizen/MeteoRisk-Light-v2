# Release 1.3.1.16 (BUILD 254) — NEVE ATTUALE nel pannello LIVE

**Data**: 2026-12-18. **PEZZO**: NEVE ATTUALE nel panel LIVE (sostituisce il layer «Neve prevista (punti 306)» della 1.3.1.13).
**Base**: `main` riletta il 2026-12-18 (ultima release 1.3.1.15 BUILD 253): `work_13115/build` verificato blob-per-blob contro `main` (commit `cbf3a3ac`, poi `2e19b1a5` al push; `mri-light-1.3.1.15.html` 4.749.284 B sha256 `aacc9048…052405`, `VERSION` 515.173 B, `sw.js` 36.341 B; `VERSION` head `1.3.1.15 / BUILD=253 / APP_FILE=mri-light-1.3.1.15.html`). Nessun dato inventato, nessuna credenziale su disco; misure e output sotto.

---

## A. Rimozione del layer «Neve prevista (punti 306)»

Rimosso per intero dalla UI e dal JS del client:
- pulsante `#live-toggle-snowpoints` e relativo commento (1.3.1.13);
- box legenda `#live-snowpoints-box` (`live-snowpoints-*`);
- blocco JS `//#snow13113# BEGIN … END` e wrapper `liveShowSnowPoints / snowPointsActive / snowPointsLayer / snowPointsLastRender / snowPointsPrimaryStore / snowPointsMetaList / snowPointsBuildLegend / snowPointsRemoveLayer / snowPointsRender / toggleLiveSnowPoints / snowPointsSetActive`;
- hook in `updateUI()` e reset alla chiusura del pannello LIVE;
- test dedicato `scripts/tests/test_snow_points_13113.mjs` **rimosso** dal repo.

Verifica statica (`test_live_snow_actual_13116.mjs`, A1–A4): `live-toggle-snowpoints`, `live-snowpoints-box`, `//#snow13113#`, `toggleLiveSnowPoints`, `snowPointsRender`, `liveShowSnowPoints` **assenti** nel client 1.3.1.16. Lo storico nel changelog resta (testo storico, non codice). La neve prevista resta la mappa «Piogge previste» ECMWF della 1.3.1.15: nessun doppione.

---

## B. «Neve stimata radar + temperatura» — STIMA, non osservazione

**Modulo**: `scripts/radar_engine/snow_estimate.py` (nuovo, 33.575 B). **Step workflow** `radar-engine.yml` dopo l'accumulo SRT1, prima dei timings; il commit radar aggiunge `data/radar/snow_est.json` e `data/radar/snow_est.webp` (agli stessi path di Pages: `cp -R data/radar`).

**Sorgenti e regola**
- Precipitazione: **SRI DPC** (mm/h, PT5M, griglia 1200×1400 a 1 km Transverse Mercator). Fetch `findLastProductByType?type=SRI` + `downloadProduct` (~0,80 MB per slot).
- Temperatura: **TEMP DPC** (orario, 576×631 ~0,02° EPSG:4326, ~0,31 MB). Semantica **non documentata** dal gestore: `T = 0` (riempimento/mare) e `-99999` (nodata) trattati come mancanti, come nell'audit 17/12 (`0` = 278.156 px, valori fisici 83.008 px). Se TEMP manca o non ha pixel validi si usa il fallback dichiarato `temperature_2m` Open-Meteo (stessa IDW); se manca anche quello → `available:false`, `temperature_missing:...`.
- Umidità: `relativehumidity_2m` oraria dai **306 punti** `best_match` di `data/latest/meteorisk-points.json` (IDW k=4, cutoff 100 km, ~30 km di risoluzione dichiarata; fallback `dew_point_2m` + `temperature_2m` con Magnus 17.625/243.04).
- **Tw = Stull 2011** (formula completa in docstring e nel JSON): `Tw = T·atan(0.151977·√(RH+8.313659)) + atan(T+RH) − atan(RH−1.676331) + 0.00391838·RH^(3/2)·atan(0.023101·RH) − 4.686035`.
- Classi: `SRI > 0,1 mm/h` **e** `Tw ≤ 0,5 °C` → **neve**; `0,5 < Tw ≤ 1,5 °C` → **mista**; `Tw > 1,5 °C` → nessun pixel. Pixel con precipitazione ma senza T/RH validi: **non marcati**, contati in `precip_missing_aux_pixels`. Soglie da letteratura (NWS WR TA1901, Casellas et al. 2021, You et al. 2021), **non calibrate sull'Italia**.

**Uscita**
- Griglia **EPSG:3857 1500 m identica al nowcast**: 1183×1272, bounds `[504349.918, 4173378.794, 2278637.352, 6081022.777]`, bbox lon/lat `[4.53065, 35.06986, 20.46935, 47.84449]`; proiezione da Transverse Mercator con `rasterio.warp.reproject` (bilineare), NON bbox lon/lat (i meridiani TM sono curvi: stessa scelta documentata del nowcast).
- `data/radar/snow_est.webp`: RGBA lossless; neve = base ciano/ghiaccio `(56,189,248,115)` + tratteggio diagonale `/` chiaro `(240,249,255,240)` (periodo 8 px, linea 3 px); mista = base ambra `(251,146,60,115)` + tratteggio inverso `\` `(255,247,237,240)`; altrove alpha 0.
- `data/radar/snow_est.json` (schema `meteorisk.snow_estimate/1`): `available`, `null_reason`, `label` = **«STIMA — non osservazione»**, `formula`, `thresholds`, `sources` (SRI/TEMP/RH con slot, key, bytes, semantica), `grid`, `style`, `image`, `counts` (pixel, aree km², percentuali, Tw min/max tra i pixel con precipitazione), `snow_bbox_lonlat`, `mixed_bbox_lonlat`, `limits` (7 limiti dichiarati: semantica TEMP, RH 30 km, SRI mm/h di pioggia, nebbia/cuscinetti, soglie da letteratura, nessuna validazione POD/FAR, stima non osservazione).
- Degradazione: qualunque errore di fetch/IO → JSON `available:false` con `null_reason` e uscita 0 (il run radar non fallisce; nessuna immagine inventata).
- **Costo**: 2 richieste DPC per run (SRI ~0,8 MB + TEMP ~0,3 MB; TEMP è oraria e viene ri-scaricata ad ogni run).

**Misure locali sul volume reale** (`snow_est_probe_0030.json/webp`: SRI slot **00:30Z**, TEMP **00:00Z**, punti `meteorisk-points.json` 22:05Z, 306 punti; tempo 9,3 s locali incl. IDW+reproject):

| Voce | Valore |
|---|---:|
| Griglia pubblicata | 1183×1272 (1.504.776 px, 2,25 km²/px) |
| Pixel con precipitazione (SRI > 0,1) | 151.763 |
| di cui con Tw valida | 110.637 |
| di cui senza T/RH (non marcati) | 41.126 |
| **Pixel neve (Tw ≤ 0,5 °C)** | **10.777** (24.248,25 km²; 7,101% del precipitato) |
| **Pixel mista (0,5 < Tw ≤ 1,5 °C)** | **3.667** (8.250,75 km²; 2,416% del precipitato) |
| Tw min / max tra i pixel con precipitazione | −15,21 / 12,82 °C |
| Bbox neve (lon/lat) | 6,8416–13,4442 E · 42,8243–46,8816 N (Alpi/Appennino) |
| Bbox mista (lon/lat) | 7,0033–13,4307 E · 42,7947–46,8263 N |
| WebP | 5.544 B (lossless) |
| Pixel con Tw > 1,5 marcati | 0 per costruzione (test dedicato) |

**Controllo di coerenza con i METAR** (`station_check_probe_0030.json`): campionando `snow_est.webp` nelle coordinate delle 74 stazioni IEM dello snapshot 00:20Z → 73 `none`, **1 `snow` = LIVP Paganella (46,1434N 11,0376E)**; il METAR LIVP delle 23:55Z riportava `-SN FZFG` (Tw −2,15 °C). Coerente. Nota: i test 17:55Z/21:35Z dell'audit (3.499 e 5.725 px con `TEMP<0,5` conservativo senza umidità, 5,2–6,2%) non sono stati ri-eseguiti su quegli slot archiviati; la misura viva a 00:30Z dà 7,1% dei pixel con precipitazione (stesso ordine; la regola ora usa Tw, quindi include Tw ≤ 0,5 con T > 0,5 in aria secca e la classe mista fino a 1,5).
**Download reali tempistica**: run di fix 02:07Z ha prodotto slot SRI 01:55Z + TEMP 01:00Z → 11.524 px neve + 4.160 mista su 148.230 con precipitazione (7,774% neve), 45.033 senza T/RH (`repro_cli2`, e dato pubblicato dal workflow: vedi §Live).

**Limiti dichiarati**: TEMP DPC ~2 m inferita (non confermata dal gestore); offset temporale TEMP oraria vs SRI 5 min (fino a ~1 h, non corretto); RH a ~30 km (IDW); SRI è mm/h di pioggia (Z-R Marshall-Palmer), non intensità di neve; nebbia/cuscinetti/inversioni in pianura e T in quota; soglie non calibrate sull'Italia; nessuna validazione POD/FAR.

---

## C. «Neve in atto (METAR/SPECI)» — OSSERVATO diretto

**Modulo**: `scripts/stations/fetch_snow_metar.py` (nuovo, ~19,9 KB) + anagrafica quote statica `scripts/stations/iem_it_asos_stations.json` (108 stazioni, da `geojson/network/IT__ASOS.geojson` IEM del 18/12/2026; campi `name, lat, lon, elev_m`).

**Snapshot server-side**
- **1 richiesta HTTP per run**: `GET https://mesonet.agron.iastate.edu/api/1/currents.json?network=IT__ASOS` (la richiesta live del 18/12 01:54Z: 74 stazioni, 91,8 KB in ~1 s). Nessuna richiesta dal browser: il client legge solo `data/latest/snow_metar.json`.
- **Cadenza**: step nel workflow `stations.yml` (cron `*/10 * * * *` + dispatch) con `continue-on-error: true`: un rate-limit/errore IEM non fa fallire il job delle centraline; lo script esce 2 **senza toccare l'ultimo file valido**.
- **Parsing WMO**: tokenizzazione del corpo METAR **prima di `RMK`** con la grammatica del tempo presente (`([-+]|VC)? (MI|PR|BC|DR|BL|SH|TS|FZ)? (DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS)+` / TS / SH); gruppi recenti `RE*` esclusi (`RESN` non è neve; `RERA` escluso); mai `raw.indexOf`. `SN`, `-SN`, `+SN`, `SHSN`, `-SHSN`, `+SHSN`, `SG` → `kind=pure`; `RASN`/`SHRASN` (con intensità) → `kind=mixed`; `BLSN` e `VC*` esclusi (neve sollevata / in vicinanza, non neve in caduta sulla stazione); `PL/GS/GR` esclusi. Intensità dal prefisso WMO: `-` light, nessuno moderate, `+` heavy; etichette italiane (`Neve debole`, `Neve`, `Neve forte`, `Rovescio di neve`, `Neve tonda`, `Pioggia e neve`…).
- **QC wet-bulb** (Stull 2011, stesse formule del modulo radar): T/Td da `tmpf/dwpf` (°F→°C) o, se assenti, dal gruppo `TT/DD` del METAR (M = meno); RH da `relh` o Magnus da T/Td; `Tw ≤ 2,5 °C` tenuto; **`Tw > 2,5 °C` scartato** (`wet_bulb_gt_2,5`) → elimina i falsi positivi di pianura; età bollettino > 90 min → `stale_gt_90min`; timestamp futuro > 10 min → `timestamp_in_future`; nessuna T → `no_temperature`; T ≤ 2 °C senza umidità → tenuto con `qc=partial`, `qc_reason=no_humidity_t_le_2`. La visibilità è riportata (dal METAR, fallback `vsby` IEM) ma **non** usata come gate. I report con neve scartati restano in `qc_rejected` con il motivo (auditabile).
- **Schema** `meteorisk.snow_metar/1`: `generated_at`, `source`, `source_url`, `attribution`, `network`, `max_age_min=90`, `qc_tw_max_c=2.5`, `stations_total`, `stations_fresh` (bollettino ≤ 90 min), `stations_snow`, `stations_pure`, `stations_mixed`, `stations_rejected_qc`, `elevation_table`, `notes`, `stations[]` (id, name, lat, lon, elevation_m, phenomenon, label, kind, intensity, visibility_m, temp_c, dewpoint_c, rh_pct, tw_c, valid_utc, age_min, qc, qc_reason, raw) e `qc_rejected[]`. **File scritto anche con 0 stazioni** (`stations_snow: 0`, `stations: []`): è uno stato valido e viene pubblicato.
- **Casi QC misurati** (`qc_metar_cases.json`, now 2026-12-17T22:30Z): LIVP `SN FG` −1/1 °C (Tw −1,14) → **accepted ok**, quota 2129 m, vis 200 m; LIRQ `-SN` 11/10 °C → **rejected `wet_bulb_gt_2,5`**; LIPE `-SN` 5/5 °C → rejected; LIMZ `-SN` 4/4 °C → rejected; LIVP bollettino 3 h prima → rejected `stale_gt_90min`; LIVP `M02///` (T −2, Td assente) → **accepted `partial`**.

**Pubblicazione**: `scripts/stations/publish_stations.py` esteso con `--snow-metar data/latest/snow_metar.json` (file **opzionale**: se esiste e supera `verify_snow_metar` — schema, `generated_at`, `stations` lista, `stations_total` intero ≥ len(stations), stations vuota ammessa — viene committato nello stesso commit delle centraline; se manca o è invalido viene saltato con warning e resta l'ultimo valido su main). `stations.yml` passa l'argomento.

**Snapshot live**: `data/latest/snow_metar.json` pubblicato dal run stations `50204825280` (success, 01:53:24Z→01:54:14Z) → `generated_at 2026-12-18T01:54:00Z`, 74 stazioni totali, 50 fresche ≤ 90 min, **1 stazione con neve: LIVP Paganella `+SN` (Neve forte), Tw −2,15 °C, età 59 min**, 0 scartate dal QC. Snapshot successivi del workflow ogni 10 min. *(Dettaglio aggiornato al momento della verifica live in §Live.)*

---

## D. Altri tocchi

- **LibreWXR `snow=1`** (player): scelta **dichiarata in legenda**, tile URL invariato `/256/{z}/{x}/{y}/2/1_1.png`. In `renderRadarDbzScale`, quando `radarProvider === 'librewxr'`, la legenda dBZ aggiunge: «**LibreWXR**: la tinta neve delle tile (parametro snow=1) è una **STIMA del modello ECMWF IFS 0,1°** calcolata da LibreWXR — non è OPERA, non è un'osservazione. Per la stima italiana radar+temperatura usare «Neve stimata radar+T» nel pannello LIVE.» Nessun tile cambiato (RainViewer usa lo stesso schema `1_1.png`).
- **«Neve al suolo» centraline**: invariato e separato (accumulo `snow_depth_m` / `fresh_snow_depth_m`, non «sta nevicando»).
- **Client (UI LIVE)**: due toggle nuovi accanto a Centraline, al posto del rimosso `#live-toggle-snowpoints`: `#live-toggle-snowest` «Neve stimata radar+T» e `#live-toggle-snowmetar` «Neve in atto (METAR)». Entrambi default OFF, indipendenti dalla sorgente, spenti e rimossi (layer + box) alla chiusura del pannello LIVE, aggiornati nel ciclo 5 min di `refreshLivePanel` (`snowEstRefresh`, `snowMetarRefresh`).
  - **Snow est**: `L.imageOverlay('data/radar/snow_est.webp', bounds EPSG:3857→Leaflet, pane snowEstPane z 408)`; box `#live-snowest-box` con titolo «Neve stimata radar + temperatura — STIMA, non osservazione», stato con slot radar/TEMP, pixel/aree/percentuale o «nessuna neve stimata in questo momento», meta con formula Stull 2011, griglia, stile, fonti, nota limiti e credit. Se `available:false` scrive il motivo e non disegna nulla. Fetch JSON `cache:'no-store'`, URL immagine senza query-string.
  - **Snow METAR**: `L.circleMarker` in `pane:'markerPane'` (z 600, sopra il radar z 400 — **corretto dopo la prima verifica visiva**: con il pane di default `overlayPane` z 400 i marker finivano sotto i tile radar e non si vedevano; ora sono visibili e cliccabili), raggio 9, bordo scuro 2,5; colore per intensità (`light #7dd3fc`, `moderate #3b82f6`, `heavy #1e3a8a`, `mixed #f59e0b`). Popup con ID/nome, etichetta + fenomeno WMO «OSSERVATO METAR/SPECI», quota, Tw, T/Td, visibilità, bollettino, età (ricalcolata client da `valid_utc`), QC/esito, raw; tooltip con ID · etichetta · quota. Box `#live-snowmetar-box` con titolo «Neve in atto (METAR/SPECI) — OSSERVATO», stato con conteggi (`N stazioni segnalano neve in questo momento (P neve, M mista) su T nella rete · OSSERVATO METAR/SPECI · QC wet-bulb ≤ 2,5 °C · ultimo aggiornamento …`) oppure **«0 stazioni in questo momento segnalano neve (osservato METAR/SPECI; T stazioni nella rete, F con bollettino entro 90 min; rete rada, poche stazioni in quota)»**; legenda colori; nota che «0 stazioni» ≠ «non nevica»; meta parsing/QC/scartati; credit.

---

## Test e verifiche

| Verifica | Esito |
|---|---|
| `pytest scripts/tests/radar_engine/test_snow_estimate.py -q --capture=sys` | **7 passed** (Stull, Magnus, soglie/missing, overlay, end-to-end sintetico, ramo fetch con `_fetch_dpc` mockato, missing inputs → unavailable) |
| `pytest scripts/tests/test_snow_metar_13116.py -q --capture=sys` | **9 passed** (parser WMO, etichette, Stull=radar, QC LIRQ/LIPE/LIVP/partial/stale, snapshot 0 stazioni valido, `verify_snow_metar`, publish `--snow-metar` reale su repo git temporaneo) |
| `pytest` dedicati (snow_estimate + snow_metar + publish_stations + stations + html_js_syntax) | **60 passed** (`pytest_dedicated_13116.txt`) |
| `pytest scripts/tests/test_publish_stations.py scripts/tests/test_stations.py` | inclusi sopra: nessuna regressione sul publish/centraline (default senza `--snow-metar` invariato) |
| `pytest scripts/tests/test_html_js_syntax.py -q --capture=sys` | **1 passed** |
| `pytest scripts/tests/radar_engine -q -m "not slow" --capture=sys` (locale, prima del fix) | **1099 passed, 20 deselected** in 282,65 s (`pytest_radar_engine.txt`); dopo il fix: 7 passed sul file modificato + run CI `50206734301` (unit test sempre attivi nel workflow radar-engine) |
| `node --check sw.js` | **OK** (exit 0) |
| Suite `.mjs` completa (53 file): base 1.3.1.15 vs build 1.3.1.16 | **NESSUNA regressione**: base 38 PASS / 15 FAIL; build 38 PASS / 15 FAIL; stessi 15 falliti pre-esistenti su entrambe; `ONLY BASE: test_snow_points_13113.mjs` (rimosso), `ONLY BUILD: test_live_snow_actual_13116.mjs` (PASS 26/26 controlli: 13 statici + 13 comportamento) (`mjs_compare_13116.txt`) |
| `py_compile` ricorsivo su `scripts/` | **362/362 OK** (`py_compile_13116.txt`) |
| `yaml.safe_load` sui workflow toccati | **2/2 OK** (`yaml_13116.txt`) |
| Verifica browser locale (Edge headless CDP su build locale + snow_est/snow_metar reali) | **PASS 23/23** check, 0 eccezioni, 0 console error (`local_snowverify_13116.json`, `local_verify_stdout_13116.txt`, screenshot `local_live_snowest_map.png`, `local_live_snow_both_map.png`, `local_live_snow_metar_only_map.png`, `local_live_panel.png`, `local_live_snowest_full.png`): toggle/box presenti, vecchio layer assente, overlay `snow_est.webp` 1183×1272 caricato, label STIMA/Stull 2011/soglie, METAR reale 1 stazione LIVP con 1 marker e popup completo, testo 0 stazioni verificato sullo stub, nota LibreWXR in legenda, spegnimento e reset alla chiusura, 0 eccezioni. **Correzione visiva**: con il pane di default `overlayPane` (z 400) i marker METAR finivano sotto i tile radar (prima verifica: 0 marker visibili); spostati in `pane:'markerPane'` (z 600), raggio 9, bordo 2,5: visibili e cliccabili |

---

## Release, push, workflow e live

- **File della release** (build → main; delta 35 voci: 28 ADD, 5 MOD, 2 DEL; pre-check blob 35/35 OK; POST-CHECK OK):
  - `mri-light-1.3.1.16.html` — **4.751.896 B**, 47.929 righe, 0 CR, nessun BOM, sha256 **`4a965d4a3191ba0ea278066108b3ff3ee325386a6b8e345fac9a2f8764e06399`** (manifest completo in `manifest_13116.json`); rimosso `mri-light-1.3.1.15.html` (blob main `686825df0f49`).
  - `VERSION` — 519.397 B, 2.134 righe, 0 CR, sha256 **`56b583a5cd38b0de92230bef0b9706c7bfb6e8bd867b061e542884be1cdeb7ea`** (blob `ca569404908e`); head `VERSION=1.3.1.16 / BUILD=254 / DATE=2026-12-18 / APP_FILE=mri-light-1.3.1.16.html`.
  - `sw.js` — 36.341 B, sha256 **`318e39673e536ea477561f92daf66b975202ac74f3b2604c8b708159429019e4`** (blob `ff5822f86d40`), `CACHE_NAME = 'mri-1.3.1.16'`.
  - `scripts/radar_engine/snow_estimate.py` — 33.575 B, sha256 `9fbde0f44ef20477ffa77909b0a923b771e508f8fd108906e62b1da6b499c294` (dopo fix; blob `4a2db991883d`); `scripts/stations/fetch_snow_metar.py` — 19.817 B, sha256 `17fef8e667bfdfd52938380b95e0cfdbf80a6361133b5c8e21d6a2f39179d2ea`; `scripts/stations/iem_it_asos_stations.json` — 10.682 B (108 stazioni); `scripts/stations/publish_stations.py` — 14.940 B, sha256 `53063eb9cb249637235a91fe6b6425f9ec6f8286cf1bbd0e7c137ee17893b946`; `.github/workflows/radar-engine.yml` — 63.497 B; `.github/workflows/stations.yml` — 8.843 B; test `test_snow_estimate.py` 12.079 B sha256 `f9f5fec1e4a88980e06b0129fe24f86dd0d0cfc9e340ad5d40ba544c34fba1f0`, `test_snow_metar_13116.py` 13.338 B, `test_live_snow_actual_13116.mjs` 13.115 B; rimosso `scripts/tests/test_snow_points_13113.mjs`.
- **Push release**: commit **`5a42372dc50fb6af7318dcd7d177178ee12224b1`** (parent main `2e19b1a5`, 2026-12-18T01:50:47Z), tree `287716b2818c3664001142f5294ba30b891bf58b`, **1178 blob** (base 1152: 35 voci, 0 persi); post-check blob 35/35 OK, `mri-light-1.3.1.15.html` e `test_snow_points_13113.mjs` assenti.
- **Fix dopo il primo run reale** (`push_fix_13116_stdout.txt`): il run radar `50204846492` sul commit di release ha prodotto `snow_est.json` con `available:false` e `null_reason` `ValueError:invalid literal for int() with base 10: b'II*\x00…'`: nel ramo di fetch `temp_bytes` riceveva il **contenuto TIFF** e veniva passato a `int()` in `compute_estimate` (`temp_bytes=int(temp_bytes or 0)`). Fix: `temp_bytes = len(temp_content)`; aggiunto test dedicato sul ramo fetch (`_fetch_dpc` mockato, fallisce sul codice vecchio). Commit **`d26b0b7c2c9bf6997f06719258c4c272626e34a4`** (parent `3030fba8`), 2 MOD, 1181 blob, post-check OK.
- **Run workflow**: `stations.yml` **`50204825280`** success (1.53.24→01:54:14Z) → `data/latest/snow_metar.json`; `radar-engine.yml` run di release `50204846492` engine success ma snow_est `available:false` (fix sopra); **`radar-engine.yml` run di fix `50206734301`** su `d26b0b7c` — vedi esito live sotto.
- **Run radar di fix**: `radar-engine.yml` **`50206734301`** sul commit `d26b0b7c` — **success** (02:07:01Z→02:13:26Z; job `radar-engine` 02:07:33→02:12:55, `radar-3d` 02:13:03→02:13:14, `deploy-pages` 02:13:14→02:13:25). Prodotto su main: `data/radar/snow_est.json` **4.607 B** (`available:true`, slot radar **02:05:00Z**, TEMP **01:00:00Z**, 145.592 px precipitazione, **11.600 px neve** 26.100 km² (7,967%), **4.223 px mista** 9.501,75 km² (2,901%), 46.029 senza T/RH non marcati, 99.563 con Tw valida, Tw min −10,08 / max 12,74 °C, griglia 1183×1272) e `data/radar/snow_est.webp` **5.536 B** (sha256 `73f0a6a3eddc70293d725849d9ba3810392fa2b8bbe1a130b5a1d68b6d9b0fd8`); copie `snow_est_published_0205.json/webp`. `data/latest/snow_metar.json` al 02:11:13Z: 74 stazioni, 51 fresche ≤90 min, **1 stazione con neve: LIVP Paganella `SN` (Neve moderata), Tw −3,15 °C, età 16,2 min**, 0 scartate (`snow_metar_published_0211.json`).
- **Pages**: dispatch `deploy-pages.yml` run **`50207737807`** success (02:14:18→02:15:17Z). Verifica diretta di quanto servito da `https://meteoriskitalia-netizen.github.io/MeteoRisk-Light-v2/` (`deploy_pages_13116.txt`): `index.html` **4.751.896 B** sha256 `4a965d4a3191ba0ea278066108b3ff3ee325386a6b8e345fac9a2f8764e06399` **MATCH**; `sw.js` 36.341 B sha256 `318e39673e536ea477561f92daf66b975202ac74f3b2604c8b708159429019e4` **MATCH**, `CACHE_NAME 'mri-1.3.1.16'`; `data/latest/snow_metar.json` 1.656 B sha256 `1dd533624c2e2750e51dcb9125cfb47b749569702dbeb82f0cdbd23553cf27f5`; `data/radar/snow_est.json` 4.607 B sha256 `7cfc85fda16c401cc6a83323acb88e0e7d92d33644a5b7a9d32a404e523f105b`; `data/radar/snow_est.webp` 5.536 B sha256 `73f0a6a3eddc70293d725849d9ba3810392fa2b8bbe1a130b5a1d68b6d9b0fd8`.
- **Verifica LIVE sul sito pubblicato** (Edge headless CDP su `https://meteoriskitalia-netizen.github.io/MeteoRisk-Light-v2/index.html`; `live_snowverify.json`, `live_verify_stdout.txt`, screenshot `live_live_snowest_map.png`, `live_live_snow_both_map.png`, `live_live_snow_metar_only_map.png`, `live_live_panel.png`, `live_live_snowest_full.png`): **PASS 23/23 check**, `errors: []`, 0 eccezioni JS, 0 errori console. Dettagli: `APP_VERSION 1.3.1.16`; `#live-toggle-snowpoints`/`live-snowpoints-box`/funzioni `snowPoints*` **assenti**; nuovi toggle visibili (119,5×17 px e 118,9×17 px) con titoli «Neve stimata radar + temperatura — STIMA, non osservazione» e «Neve in atto (METAR/SPECI) — OSSERVATO»; layer stima caricato (`img.mri-snow-est-overlay` `data/radar/snow_est.webp` 1183×1272 complete, overlay nel pane `snowEstPane`, box visibile, stato «STIMA — non osservazione · 11600 pixel neve (26100 km²) + 4223 pixel mista (9501,75 km²) su 145592 con precipitazione (8,0% neve) · Slot radar 02:05Z · TEMP 01:00Z · griglia EPSG:3857 1,5 km», meta con formula Stull 2011 e soglie, nota limiti); layer METAR caricato (1 marker per 1 stazione, LIVP Paganella `SN`, popup con «Neve (SN) · OSSERVATO METAR/SPECI», quota 2129 m, Tw −3,15 °C, visibilità, età, QC, raw; stato «1 stazioni segnalano neve in questo momento (1 neve, 0 mista) su 74 nella rete · OSSERVATO METAR/SPECI · QC wet-bulb ≤ 2,5 °C · ultimo aggiornamento 02:11Z»); testo 0 stazioni verificato sullo stato reale azzerato via `snowMetarStatusText`: «0 stazioni in questo momento segnalano neve (osservato METAR/SPECI; 74 stazioni nella rete, 51 con bollettino entro 90 min; rete rada, poche stazioni in quota)»; legenda radar con `radarProvider='librewxr'`: contiene «LibreWXR: la tinta neve delle tile (parametro snow=1) è una STIMA del modello ECMWF IFS 0,1° … non è OPERA, non è un'osservazione»; spegnimento layer (box `none`, layer rimossi, bottoni OFF) e chiusura pannello LIVE con reset di entrambi (verificati). Screenshot live con stima+METAR: `live_live_snow_both_map.png`; solo METAR: `live_live_snow_metar_only_map.png`.
- **Verifica main finale** (`verify_main_13116.txt`, `main_check_13116.json`): main `183831f1dfbb5a76ff2f8a0848510cf98270e316` (2026-12-18T02:14:24Z), 1181 blob; blob di tutti i 12 file di release/test OK; `data/latest/snow_metar.json` `c237b033b477` 1.656 B, `data/radar/snow_est.json` `92a470c252dd` 4.607 B, `data/radar/snow_est.webp` `5477e37e44c4` 5.536 B; `mri-light-1.3.1.15.html` e `scripts/tests/test_snow_points_13113.mjs` assenti; `VERSION` head `VERSION=1.3.1.16 / BUILD=254 / DATE=2026-12-18 / APP_FILE=mri-light-1.3.1.16.html`.

---

## Limiti e cose NON verificate

- TEMP DPC: semantica del prodotto non documentata dal gestore; «temperatura ~2 m» resta un'inferenza dalla coerenza numerica con Open-Meteo (audit 17/12). `0` come riempimento/mare e `-99999` nodata sono dedotti dalla distribuzione dell'audit, non confermati dal gestore; un eventuale 0 °C reale su terra verrebbe trattato come mancante.
- Sfasamento temporale TEMP (oraria, ultimo slot) vs SRI (5 min): non corretto (fino a ~1 h); il JSON pubblica entrambi gli slot.
- RH da Open-Meteo `best_match` a ~30 km (306 punti, IDW k=4 cutoff 100 km): in montagna l'umidità può differire; non è una misura.
- Soglie Tw 0,5/1,5 °C da letteratura non calibrate sull'Italia; SRI è mm/h di pioggia; nebbia/cuscinetti/inversioni in pianura e T in quota possono generare falsi positivi/negativi; stima **non** osservazione; nessuna validazione POD/FAR.
- I conteggi dell'audit 17/12 (3.499 px a 17:55Z, 5.725 a 21:35Z) usavano `TEMP<0,5` conservativo senza umidità: non ri-eseguiti su quegli slot; la misura viva 00:30Z/01:55Z dà 7,1–7,8% del precipitato, stesso ordine.
- Rete METAR rada (~74 stazioni, 50 fresche, poche ≥1000 m); bollettini routine 30–60 min; età massima 90 min; «0 stazioni» non significa «non nevica». Visibilità riportata ma non usata come gate QC. IEM può rate-limitare (lo step è `continue-on-error` e non sovrascrive l'ultimo valido).
- Il layer «Neve stimata» è calcolato ad ogni run radar (~10 min) con l'ultimo slot SRI e l'ultima TEMP disponibili; non c'è storico (solo ultimo file su main).
- LibreWXR `snow=1` lasciato attivo e dichiarato in legenda come stima IFS del provider; comportamento per RainViewer non modificato.
- Test `.mjs` pre-esistenti falliti (15) sono gli stessi della base 1.3.1.15 (nessuna regressione introdotta qui).
