# Release 1.3.1.13 (BUILD 251) — NEVE: due bug di visualizzazione corretti + layer «Neve prevista (punti 306)» nel pannello LIVE

**Data**: 2026-12-17. **PEZZO 5 NEVE**. Riferimenti: `work_live_snow/REPORT.md`, `work_snowlevel/REPORT.md`.

**Base riletta da `main`**: snapshot 1.3.1.12, commit `14f077159acaa1bb6a8e4975c63abe2c711d3c48` (2026-12-17T20:22:14Z), tree `b9208b373be0c44254df65e59b2046eee0541243`, 1066 file. Hash base: `VERSION` 506.558 B sha256 `d301a4ea52ed5d8953e9d7f415479676eb4a18159f27e622677de2322c8cc2c8`, `sw.js` 36.341 B sha256 `cbd32a58d9d72803023a0d18647e12654e148b185e16031501cbe548fd65731f`, `mri-light-1.3.1.12.html` **4.699.256 B** sha256 `e1143d2b1ef91b79a8ea5067b6b5f70bd89f1259a0b2c6cca80c985afb9835e2` (= 1.3.1.12 live servita). Guardia pre-push: ogni MOD/DEL deve avere su `main` lo stesso blob della base; ogni ADD non deve esistere (altrimenti abort).

---

## A1. Bug `index.json`: neve troncata a 1 decimale → 2 decimali

**Causa**: `scripts/stations/fetch_stations.py` usava `_round1` per TUTTI i campi valore in `build_index()`; `snow_depth_m` e `fresh_snow_depth_m` hanno 2 decimali in `latest.json` (0,01 m = 1 cm). Sul campione del report (`2026-12-17T18:10:25Z`, 5.044 stazioni): 46 stazioni con 1–4 cm diventavano 0, la neve al suolo >0 passava da 148 a 102, la neve fresca >0 da 9 a 1 (solo Melo 0,05 → 0,1).

**Fix** (`scripts/stations/fetch_stations.py`):
- nuova costante `INDEX_TWO_DECIMAL_FIELDS = frozenset(("snow_depth_m", "fresh_snow_depth_m"))`;
- nuova `_round2()` e `_round_index_value(field, value)` (2 decimali per i campi neve, `_round1` per tutti gli altri);
- `build_index()` e `validate_index()` usano `_round_index_value()`; nota dell'indice e docstring aggiornate;
- gli altri campi restano a 1 decimale (storico e budget invariati).

**Misure prima/dopo** (`index_snow_metrics.json`, codice locale su `latest.json` reale):

| Snapshot | Campo | latest >0 | index vecchio >0 | index nuovo >0 | azzerati (latest>0 → 0) | valori cambiati | gzip nuovo / budget | validate |
|---|---|---:|---:|---:|---:|---:|---:|---|
| 18:10:25Z (5.044 st.) | `snow_depth_m` | **148** | 102 | **148** | 46 → **0** | 136 → 0 (diff >0,005: 0) | 216.106 / 245.760 B (tentativo 0, senza degrado) | `[]` |
| 18:10:25Z | `fresh_snow_depth_m` | **9** | 1 | **9** | 8 → **0** | 9 → 0 | | `[]` |
| 20:20:26Z (5.086 st.) | `snow_depth_m` | **155** | 107 | **155** | 48 → **0** | 144 → 0 | 218.562 / 245.760 B (tentativo 0) | `[]` |
| 20:20:26Z | `fresh_snow_depth_m` | **11** | 4 | **11** | 7 → **0** | 11 → 0 | | `[]` |

Esempi conservati (snapshot 20:20Z): Gorgoglione 0,01 m (era 0), Cecita 0,02 m (era 0), Monte Curcio 0,04 m (era 0); nel popup della stazione il valore è mostrato come `0.01 m` (`stationsPopupHtml` `fmtNum(st.snowDepth, 2)`), e il parametro UI «Neve al suolo (m)» ha `decimals: 2`, unità `m` (`STATIONS_PARAMS.snow`; il campo «Neve al suolo (cm)» del campo interpolato resta in cm con `decimals: 1`). Verifica browser locale su indice rigenerato: **155 >0, 11 fresche >0, 48 valori sotto 5 cm conservati** (prima 107/4 e tutti i 48 a 0).

Test: `scripts/tests/test_snow_index_precision_13113.py` (nuovo: 2 decimali, campi non-neve ancora 1 decimale, caso 46+9 = 148/9, rifiuto arrotondamento vecchio, snapshot reale se presente) + `test_stations.py` aggiornato (atteso 1,25 sui campi neve; confronto campione con `_round_index_value`). `pytest_dedicated.txt`: **55 passed**.

---

## A2. Bug parser METAR `raw.indexOf('SN')` → tokenizzazione WMO

**Causa**: nei due punti del client (caletta LIVE e pannello località/aeroporto più vicino) il tempo presente era classificato con `raw.indexOf(...)`: `raw.indexOf('SN')` matchava `RESN` (neve RECENTE) mostrando «Neve» in atto (es. LIPO `FZFG … RESN`), `raw.indexOf('RA')` letto prima di SN classificava `RASN` come «Pioggia» e matchava anche `RERA` nei gruppi recenti.

**Fix** (nuovo blocco `//#metar13113# BEGIN/END` nel client, usato in entrambi i call site via `metarPresentWxLabel(rawMetar)`):
- `metarWxBodyTokens()`: taglia a ` RMK` (i commenti non contano), normalizza spazi, tokenizza il corpo;
- `metarParsePresentWx()`: accetta solo token conformi alla grammatica WMO dei gruppi di tempo presente `([-+]|VC)? (MI|PR|BC|DR|BL|SH|TS|FZ)? (DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS)+` oppure il solo descrittore `TS`/`SH` (VCTS/VCSH). I gruppi RECENTI (`RE` + fenomeni: `RESN`, `RERA`, `RETS`, …) vanno in `recent` e **non** nel tempo presente; `CAVOK`/`NSC` restano gestiti come tali; token non meteo ignorati;
- `metarWxTokenLabel()`/`metarPresentWxLabel()`: etichette italiane (`-SN` Neve debole, `SN` Neve, `+SN` Neve forte, `SHSN` Rovescio di neve, `SG` Neve tonda, `BLSN` Neve sollevata dal vento, `RASN` Pioggia e neve, `TS` Temporale, `TSRA` Temporale con pioggia, `TSGR` Temporale con grandine, `VCTS` Temporale in vicinanza, `FZFG` Nebbia gelata, `BR` Foschia, `DZ` Pioviggine, …; più fenomeni uniti con ` · `);
- **nessun QC fisico in questo pezzo**: il falso positivo LIRQ `-SN` a 10–12 °C (riportato in `work_live_snow`) resta al pezzo 6; il parser lo tokenizza correttamente come `-SN` (Neve debole) senza confonderlo con RESN/RASN.

**Casi reali prima/dopo** (`metar_parser_cases.json`; vecchia euristica `raw.indexOf` del pannello vs nuovo parser):

| Caso (raw misurato) | Vecchio | Nuovo | present / recent |
|---|---|---|---|
| `LIPO … 0050 … FZFG VV001 M01/M01 Q1015 RESN` | Neve | **Nebbia gelata** | `['FZFG']` / `['RESN']` |
| `LIMZ … FG VV002 00/00 Q1013 RESN` | Neve | **Nebbia** | `['FG']` / `['RESN']` |
| `LIRQ … 9999 -SN … 12/10 Q1003 RERA` | Pioggia | **Neve debole** | `['-SN']` / `['RERA']` |
| `LIVP … 0200 -RASN FG … Q0995` | Pioggia | **Pioggia e neve · Nebbia** | `['-RASN','FG']` / `[]` |
| `LIVP … 0250 SN FG … Q0996` | Neve | **Neve · Nebbia** | `['SN','FG']` / `[]` |
| `LIVP … 0200 +SN FG … Q1006` | Neve | **Neve forte · Nebbia** | `['+SN','FG']` / `[]` |
| `LIMZ … 0100 … -SN VV002 04/04 Q0997` | Neve | **Neve debole** | `['-SN']` / `[]` |
| `SHSN` sintetico | Neve | **Rovescio di neve** | `['SHSN']` / `[]` |
| `TSRA` sintetico | Pioggia | **Temporale con pioggia** | `['TSRA']` / `[]` |
| `CAVOK … RMK -SN` | CAVOK | **CAVOK** | `[]` / `[]` |

Test dedicato `scripts/tests/test_metar_wx_13113.mjs`: **33/33 PASS** (RESN≠SN, RASN, intensità, temporali, FZFG/BR/HZ, CAVOK/NSC, token non meteo, RMK ignorato, LIRQ, call site, assenza `rawMetar.indexOf`).

---

## B. Layer «Neve prevista (punti 306)» nel pannello LIVE

**Dati**: nessun nuovo payload; il client usa il dataset già caricato `data/latest/meteorisk-points.json` (base: `generated_at 2026-12-17T20:05:38Z`, 306 punti reali, 72 h, `best_match` 100% per SWE e FL; `precipitation` 100%). Il layer usa i **306 punti reali** (`provinceSamplePoints` non virtuali), non i punti virtuali IDW: è un layer puntuale, **non** una mappa continua. Distinto da «Neve al suolo» delle centraline (osservato) e dal futuro layer METAR osservato (pezzo 6).

**Filtro** (come richiesto): `snowfall_water_equivalent > 0` **e** `snow_fraction = SWE / precipitazione >= 0,5` con `precipitazione > 0`; se precipitazione manca o è ≤0 il punto è escluso e contato in `excludedPrecipMissing` (frazione non calcolabile, nessun valore inventato). `SNOW_POINTS_MIN_FRACTION = 0.5`.

**Intensità**: `snowfall_water_equivalent` in **mm/h di acqua equivalente**; nel popup anche **cm/h** con la convenzione dichiarata **1 mm SWE ≈ 1 cm di neve fresca (10:1, indicativa)**. Colore per 4 classi SWE mm/h — **SCELTA INGEGNERISTICA dichiarata in legenda** (allineate alle classi comuni di intensità neve in cm/h con la convenzione 10:1):
- debole `< 0,5 mm/h` → `#7dd3fc`
- moderata `0,5–2 mm/h` → `#3b82f6`
- forte `2–4 mm/h` → `#6366f1`
- molto forte `≥ 4 mm/h` → `#a855f7`

**Quota neve stimata**: `freezing_level_height − 500 m (±300 m)` (`SNOW_POINTS_FL_OFFSET_M = 500`, `SNOW_POINTS_FL_RANGE_M = 300`), presentata come **stima, non misura**. Se `freezing_level_height` manca: `snow_level_m = null`, `snow_level_null_reason = 'freezing_level_height_missing'`, popup **n/d (freezing_level_height assente: … nessuna stima inventata)**; il punto resta se passa SWE e frazione (**FL non usato come filtro unico**).

**UI nel pannello LIVE**: nuovo toggle `#live-toggle-snowpoints` «Neve prevista (punti 306)» accanto agli altri toggle (indipendente da Centraline/sorgente); box legenda `#live-snowpoints-box` con stato (ora, conteggi, esclusi, quota n/d), 4 classi colorate con range mm/h, nota unità/quota/filtro, nota produzione e attribuzione Open-Meteo CC BY 4.0. Marker Leaflet `circleMarker` (raggio 7, bordo scuro, riempimento per classe) con popup: punto #id (sigla), «Previsione … NON osservazione. Punti 306, non mappa continua», ora, quota del punto, intensità mm/h e cm/h 10:1, frazione neve %, precipitazione, quota neve stimata (±300 m) o n/d con motivo, classe colore. Default OFF; si spegne alla chiusura del pannello LIVE; `updateUI()` ridisegna al cambio giorno/ora.

**Ora selezionata / lead**: segue `currentDay`/`currentHour` dello slider giorni/ore (indice `day*24+hour`; il dataset è in Europe/Rome). In «Tutto il giorno (Max)» (`currentHour === 'all'`) mostra per ogni punto l'**ora del massimo SWE orario della giornata** che supera il filtro (stessa semantica «Max» dello slider); l'ora del picco è nel popup e nel campo `isDailyMax`.

**Nota produzione** (in legenda): nessun dominio forecast v2 fresco ha oggi neve+FL insieme — DWD fermo al run 2026-11-30, ECMWF/GFS013/ARPEGE neve senza FL, GFS025 FL senza neve → il layer usa i **punti 306** `best_match`. Se il dataset non è caricato: stato esplicito, nessun punto e nessun valore inventato.

**Misure dataset base** (`points_snow_metrics.json`, generato 20:05:38Z, 306 punti):

| Ora locale (Europe/Rome), giorno 0 | SWE>0 | esclusi frazione<0,5 | **punti mostrati** |
|---|---:|---:|---:|
| 18:00 | 1 | 0 | 1 |
| **19:00** (18:00Z) | 4 | 1 | **3** (punti 116 CN 0,6 mm/h FL 2060→quota 1560; 211 AO 0,8 FL 2060→1560; 239 AO 0,1 FL 1720→1220) |
| **20:00** (19:00Z) | 12 | 1 | **11** |
| 21:00 | 13 | 0 | 13 |
| 22:00 | 14 | 0 | 14 |
| 23:00 | 17 | 2 | 15 |
| Tutto il giorno (max orario) | 63 ore-punto | 5 | **15 punti** |
| 72 h totali | 973 ore-punto SWE>0 | — | 917 ore-punto passano il filtro su **29 punti distinti**, SWE 0,03–8,2 mm/h, frazione max 2,0, quota punti 864–3.216 m, FL null su ore che passano = 0 |

Il caso FL mancante è coperto da test unitario e da verifica browser del popup (`n/d (freezing_level_height assente: freezing_level_height_missing — nessuna stima inventata)`): `snow_level_m = null`, nessun numero inventato.

**Verifica browser locale** (`local_13113.json`, Edge headless CDP su server locale che serve la build 1.3.1.13 e l'indice centraline rigenerato col fix; screenshot `local_13113_snowpoints.png`, `local_13113_snowpoints_nw.png`):
- APP 1.3.1.13, mappa caricata, dataset 306 punti reali (`generated_at 2026-12-17T20:05:38.026912+00:00`), 0 eccezioni JS, 0 console error;
- toggle visibile nel `#live-panel`, box legenda visibile con 4 classi; ora 19: **3 marker**, ora 20: **11 marker**; `layerCount == featureCount`, layer sulla mappa, popup con `mm/h`, `cm/h`, `10:1`, `Quota neve stimata`, `± 300 m`; ogni feature: SWE>0, frazione ≥0,5, `snow_level = FL−500` o null con motivo; «Tutto il giorno»: 15 feature tutte `isDailyMax=true`; popup FL null: n/d con motivo, nessun numero inventato;
- centraline: 5.086 stazioni, **155 neve >0 e 11 fresche >0** (indice rigenerato), 48 valori <0,05 m presenti, popup campione `0.01 m`, parametro UI Neve al suolo (m) `decimals:2`; 0 eccezioni/errori.

**File toccati per il layer**: `mri-light-1.3.1.13.html` (toggle, box legenda, blocco JS `//#snow13113#` con `snowPointsClassify`, `snowPointsSnowLevel`, `snowPointsDateLabel`, `snowPointsEvaluate`, `snowPointsFeaturePopup`, funzioni layer `toggleLiveSnowPoints`/`snowPointsSetActive`/`snowPointsRender`, hook `updateUI`, reset chiusura LIVE, nota piccola legenda nowcast «colore = fase stimata, non intensità»), test `scripts/tests/test_snow_points_13113.mjs` (**33/33 PASS**).

---

## C. Cosa NON è in questo pezzo (dichiarato)

- Layer «Neve in atto (METAR)» osservato con batch server-side e QC wet-bulb → **pezzo 6** (il parser METAR di questo pezzo prepara la tokenizzazione; nessun layer osservato e nessun QC fisico aggiunto).
- Fix tracking (coasting/salti/singleton) → dopo.
- Quota neve come layer di campo (`snow_level_height` renderer) → decisione utente; qui solo quota stimata nel layer punti e nel popup.
- Legenda nowcast: aggiunta solo la nota piccola «colore = fase stimata, non intensità: per la neve il colore non codifica l'intensità».
- Non toccati: workflow, altri script/dati, motore radar, renderer.

---

## Test e verifiche

| Verifica | Esito |
|---|---|
| `pytest scripts/tests/test_snow_index_precision_13113.py scripts/tests/test_stations.py scripts/tests/test_station_field_index.py -q --capture=sys` | **55 passed** (`pytest_dedicated.txt`) |
| Test dedicato METAR `node scripts/tests/test_metar_wx_13113.mjs` | **33/33 PASS** |
| Test dedicato layer `node scripts/tests/test_snow_points_13113.mjs` | **33/33 PASS** |
| `pytest scripts/tests/test_html_js_syntax.py -q --capture=sys` | **1 passed** (`test_html_js_syntax.txt`) |
| `node --check` su 13 blocchi `<script>` inline + `sw.js` | **13/13 OK**, sw OK (`node_check.txt`) |
| `pytest scripts/tests/radar_engine -q --capture=sys` | **1108 passed, 317 warnings in 816.93s** (`pytest_radar_engine_13113.txt`) — stessi 1108 della 1.3.1.12 |
| UI `test_structure_ui.mjs`, `test_sw_cache_policy.mjs` (CACHE_NAME mri-1.3.1.13), `test_temporal_slider.mjs` | **PASS** |
| UI pre-esistenti `test_live_panel_gating.mjs`, `test_caption_borders_tooltips.mjs`, `test_stations_v2.mjs` | exit 1 **identico su base 1.3.1.12 e build 1.3.1.13** (dettaglio in `ui_preexisting_failures_13113.txt`; nessuna regressione) |
| Browser locale CDP (build + indice rigenerato) | **v1.3.1.13, ora 19: 3 marker, ora 20: 11 marker, Tutto il giorno: 15, centraline 155/11, 0 eccezioni, 0 console error** (`local_13113.json`, screenshot) |

**Verifica live (Pages + CDP)** (`live_13113.json`, `live_stations_index.json`, `live_payload_summary.json`, screenshot `live_13113_snowpoints.png` e `live_13113_snowpoints_nw.png`): Pages serve `index.html` **4.731.530 B** sha256 `0f20a4e7...`, 0 CR, e `sw.js` 36.341 B sha256 `7e22a256...` (`CACHE_NAME = 'mri-1.3.1.13'`); browser reale Edge headless su `https://meteoriskitalia-netizen.github.io/MeteoRisk-Light-v2/index.html?live=…`: **APP 1.3.1.13**, dataset live 306 punti reali `generated_at 2026-12-17T20:05:38Z` (72 h, campi `snowfall_water_equivalent`, `freezing_level_height`, `precipitation` presenti), toggle visibile, box legenda visibile con 4 classi, **ora 19: 3 marker / ora 20: 11 marker / Tutto il giorno: 15**, `layerCount == featureCount`, popup con unità/quota/`± 300 m`, coerenza quota `FL−500` o null con motivo, **0 eccezioni JS, 0 console error**; centraline live 5.079 stazioni, **157 neve >0 e 11 fresche >0** (49 valori <5 cm conservati; popup campione `0.01 m`).

**NON VERIFICATO / limiti dichiarati**: la soglia/colore delle 4 classi SWE e il 10:1 sono scelte dichiarate, non calibrazioni; il layer punti non coglie neve da cuscinetto freddo in pianura (come da audit); i test UI pre-esistenti restano rossi anche sulla base (non introdotti qui); copertura/qualità del sensore neve delle centraline non verificata qui.

---

## Release

- **Nuovo file**: `mri-light-1.3.1.13.html` — **4.731.530 B**, 47.711 righe, 0 CR, nessun BOM, sha256 **`0f20a4e7b382803ce0d4a200d45b6e6bab90e2402f0244594f380ade130a5f42`**; rimosso `mri-light-1.3.1.12.html`.
- **`VERSION`**: 509.983 B, 2.104 righe, sha256 **`c3f45f7c4060fd4db8966b86cbe0f9d34f4373f9289d6114e82df93008f17517`**, `VERSION=1.3.1.13`, `BUILD=251`, `DATE=2026-12-17`, `APP_FILE=mri-light-1.3.1.13.html`; coda storica byte-identica alla base.
- **`sw.js`**: 36.341 B, sha256 **`7e22a25615910816f27ce401f20bcb549ce3cd1ecc5a4f1d5d1eda595e9473f0`**, `CACHE_NAME = 'mri-1.3.1.13'`.
- **`scripts/stations/fetch_stations.py`**: 154.624 B, sha256 **`b85551409cec779fd261cb3753f36ff98a36d393ec2f282ed1441ff04492b780`**.
- **`scripts/tests/test_stations.py`**: 25.476 B, sha256 **`d873bd144b53708fe1fe57ddf4c7b9d568cbe8cd0f53aa8085cfbd24ab497cb6`**.
- **Nuovi test**: `scripts/tests/test_snow_index_precision_13113.py` (7.647 B, sha256 `d3e8d410ed20159e74c4ead52985ed681a7d202a9774377387d16e0931038ecd`), `scripts/tests/test_metar_wx_13113.mjs` (5.639 B, sha256 `b1e6a876bb141c4976e252421c8a332a3b4b046e7c4197952521bb1b48528a52`), `scripts/tests/test_snow_points_13113.mjs` (10.224 B, sha256 `af27f635e4bc5824f92af79f61634fce2c95656a9740f42bc9bc468d271cb2e4`).
- **Evidenze**: `docs/evidence/neve_prevista_20261217/` (questo report, `index_snow_metrics.json`, `points_snow_metrics.json`, `metar_parser_cases.json`, `local_13113.json`, screenshot locali, log test, evidenze live).
- **Push `main`** (Data API, non-force con guardia base; pre-check blob 23/23 OK): commit **`62c8d7aeead08c2ae2afc44489fbaba2958b3daa`**, tree **`218fa56c9bb2c63cdebf65a07de0d6a4dcbfe111`**, **1083 blob** (base 1066: 18 ADD − 1 DEL + 0 persi; 23 voci di delta: 18 ADD, 4 MOD, 1 DEL); post-check blob 23/23 OK, `mri-light-1.3.1.12.html` assente. Verifica file su main (`verify_main_13113.txt`, `main_check.json`; main si è mosso per commit automatici dati a `5e33ce6fb4d4…`, tree 1083 blob): tutti i 9 file del delta hanno blob identici alla build e `VERSION` head `1.3.1.13/BUILD=251`.
- **Workflow stations** (dispatch `workflow_dispatch`): run **`50156853831`** `success` 21:02:19Z→21:03:10Z su commit `62c8d7aeea`; `data/stations/index.json` rigenerato con il codice 1.3.1.13 (`generated_at 2026-12-17T21:02:32Z`, 2.466.448 B, 5.079 stazioni): **157 >0 neve, 11 >0 fresche, 49 valori <5 cm conservati**, 0 persi; `live_stations_index.json` conferma indice servito == latest (zeroed 0, campioni Gorgoglione 0,01→0,01, S.Nicola 0,01→0,01, Monte Curcio 0,04→0,04, Cecita 0,01→0,01, Verdeggia 0,01→0,01, Cuccarello 0,03→0,03).
- **Pages**: dispatch `deploy-pages.yml` → run **`50157074476`** `success` (21:03:29Z→21:07:57Z); `index.html` servito **4.731.530 B**, sha256 **`0f20a4e7b382803ce0d4a200d45b6e6bab90e2402f0244594f380ade130a5f42`**, 0 CR; `sw.js` servito 36.341 B sha256 `7e22a25615910816f27ce401f20bcb549ce3cd1ecc5a4f1d5d1eda595e9473f0` (`CACHE_NAME mri-1.3.1.13`); `data/stations/index.json` servito da Pages == fix 21:02:32Z (157/11, zeroed 0).
- **Verifica live CDP** (`live_13113.json`, `live_13113_snowpoints.png`, `live_13113_snowpoints_nw.png`): v1.3.1.13, dataset 306 punti 20:05:38Z, toggle/legenda visibili, ora 19: 3 marker, ora 20: 11 marker, Tutto il giorno: 15, centraline 5.079 st. (157 neve, 11 fresche, popup `0.01 m`), **0 eccezioni, 0 console error**.
