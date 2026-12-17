# Release 1.3.1.11 (BUILD 249) — Mappa rischi P0: nebbia da `visibility` (WMO), scala unica badge↔fill, `selectDay()` e pannello DPC

**Data**: 2026-12-17. **Base riletta da `main`**: snapshot 1.3.1.10, commit `d0ef91938f9d171e6dbcc27bdb737d92487d1ed4` (2026-12-17T18:14:46Z), 1021 file; `VERSION` 501.391 B sha256 `fc6c6bd6…`, `sw.js` 36.341 B sha256 `754e4431…`, `mri-light-1.3.1.10.html` 4.685.268 B sha256 `cac951e3…`. Guardia pre-push: i blob di `VERSION`, `sw.js`, `mri-light-1.3.1.10.html` su `main` devono essere identici alla base e i file nuovi assenti.

Riferimento difetti: audit `work_risklogic/REPORT.md` (sulla 1.3.1.9), dataset **work_1319/build/data** invariato e verificato per hash: `meteorisk-points.json` (11.567.108 B, sha256 `e30b576c…`, 306 punti × 72 h × 2 modelli `best_match`/`ecmwf_ifs`), `dpc_zones.json` (303.318 B, sha256 `94536a60…`, 187 zone). Campione: **561 zone-giorno** (187 × 3 giorni).

---

## A. Nebbia da `visibility` (WMO), visibile di default

### Prima (1.3.1.10)
- Badge `fog` emesso **solo** con `isSviluppoActive` e codice WMO 45/48, **livello 1 fisso**. Con Sviluppo OFF (default) **0 zone-giorno** con badge nebbia.
- `visibility` (m) presente **306/306** punti su entrambi i modelli, **0 null** su 22.032 ore/modello, **mai letta** da nessuna regola.
- Misure sul campione (audit prima): ore `visibility < 1000 m` = **3.268**/22.032 per modello; ore WMO 45/48 = 1.912 (`best_match`) / 2.903 (`ecmwf_ifs`); ore **solo-visibilità** (vis < 1000 e niente 45/48) = **2.345** best_match / 388 ecmwf; point-day `vis < 1000` = 455/918 per modello; **point-day solo-visibilità** = 251 best_match / 15 ecmwf. Con Sviluppo ON (solo WMO 45/48) avrebbero avuto `fog L1` **320/561** zone-giorno (46 con fill 0).

### Dopo (1.3.1.11) — soglie dichiarate (nessuna soglia nuova oltre la proposta del report)
Fonte primaria: **`visibility` prevista alla stessa ora** (m). Livello derivato per ogni ora:
| Livello | Soglia `visibility` | Significato | Fonte |
|---|---|---|---|
| L1 | `< 1000 m` | nebbia | definizione **WMO** (nebbia = visibilità < 1 km) |
| L2 | `< 500 m` | nebbia fitta | prassi di allerta pubblica (Met Office/KNMI), riportata nel report come scelta ingegneristica |
| L3 | `< 200 m` | nebbia densa | idem |
| L4 | `< 50 m` | nebbia molto densa | idem |

- **Fallback WMO 45/48**: dove `visibility` **non è disponibile** (valore `null`/assente a quell'ora) e il codice WMO è 45 o 48 → **L1**. Se `visibility` c'è, decide la visibilità (il codice 45/48 da solo non accende più il badge: coerente con «fallback dove visibility non c'è»).
- **Stessa ora**: ogni ora usa solo la propria `visibility` (nessun mix fra ore). Vista giornaliera: ora più severa del giorno (a pari livello vince la visibilità minore); vista oraria: ora selezionata.
- **Visibile di default**: rimosso il gate `isSviluppoActive`. Badge **Nebbia** con 4 livelli di densità (`RISK_DEFS.fog.label = 'Nebbia'`, `BADGE_LEVEL_RANGE.fog = [1,2,3,4]`), titolo badge `Nebbia — Visibilità prevista N m alle HH:00: nebbia … (definizione WMO: nebbia < 1000 m)`, testi `riskLevelLine`/`riskLevelImpact` dedicati per i 4 livelli, legenda aggiornata. Il badge entra anche nel fill come componente autonomo (livello 1-4).
- **Fallback live allineato**: `HOURLY_PARAMS` del client ora termina con `…,k_index,visibility,cloud_cover,snowfall_water_equivalent` (stessi 3 opzionali di `scripts/common.py` e del dataset).

### Misure nebbia prima/dopo (stesso campione 561 zone-giorno)
| Misura | Prima (default 1.3.1.10) | Prima (Sviluppo ON, solo WMO 45/48) | Dopo (1.3.1.11) |
|---|---:|---:|---:|
| Zone-giorno con badge nebbia | **0** | 320 (tutte L1) | **295** |
| … L1 / L2 / L3 / L4 | 0/0/0/0 | 320/0/0/0 | **61 / 107 / 127 / 0** |
| … sorgente visibilità / codice WMO | — | 0 / 320 | **295 / 0** (0 null di visibility nel dataset) |
| … senza alcun codice WMO 45/48 nei punti peggiori | — | 0 | **14** (copertura nuova, prima persa) |
| Zone-giorno con nebbia e fill 0 | 0 | 46 | **0** |
| Point-model-day con badge nebbia (1.836) | 0 | 716 (solo WMO) | **910** (L1 192, L2 338, L3 380) |

> Il numero 295 < 320 (Sviluppo ON) perché con `visibility` presente il codice 45/48 da solo non basta: i giorni con codice 45/48 ma visibilità ≥ 1000 m non accendono più il badge, mentre entrano i giorni con visibilità < 1000 m senza codice. Il fallback WMO 45/48 è verificato dai test sintetici (visibility null/assente → L1 da codice 45 e 48); nel dataset del campione `visibility` non è mai null quindi il fallback non viene esercitato (dichiarato).

---

## B. Scala unica badge ↔ fill

### Prima (1.3.1.10) — difetti misurati dall'audit
- **217/561 zone-giorno incoerenti** (38,7%): **134 fill < badge**, **83 fill > badge**.
- Doppia scala: badge pioggia `>1/15/45/90`, fill R2 `>0.2/1/15/45`; badge vento (raffiche) `>25/40/60/80`, fill R2 `>50/75/100`; R2 `prob>20/60` → L1/L2 mentre il badge dà pioggia L1 solo con `prob>60` (e informativa grigia altrove); R2 ignorava `showers` e soppressione temporale; R2 aveva gambe temporalesche proprie (`code>=95 & rain>=3/10 & cape>=150/300`, `80-90 & rain>=8`, `meso`) che non coincidono col badge temporale; **`rain`, `wind`, `thunderstorm` esclusi dai componenti del fill** (`R2_COVERED_RISK_IDS = {rain, wind, thunderstorm}`).
- **R2 giornaliero con soglie orarie su cumulate 24 h**: `computeR2ForStore` passava `daily.precipitation_sum` (24 h) a `riskLevelR2` che applicava `>0.2/1/15/45` → 15-45 mm/24 h = R2 L3 «pioggia oltre 15 mm» mentre il badge `rain` dava L2 (`>15`, `>45` = L3). 7 zone-giorno con rain L2 e fill 3.
- Esempi: `Alta collina piacentino-parmense` day2 raffica 43,6 km/h → badge Vento L2, fill 0; `Basi-D` day0 rain L2, fill 3.

### Dopo (1.3.1.11) — cosa è cambiato
1. **Stesse soglie per badge e fill** (`riskLevelRainValue` / `riskLevelWindValue` usate sia da `computeRisksForAgg` sia da `riskLevelR2`):
   - pioggia: `>1 / >15 / >45 / >90` (mm/24 h in giornaliera, mm/h in oraria) — **soglie già del badge** (Arpa Piemonte/regioni 24 h, commento esistente);
   - raffiche (`windgusts_10m`): `>25 / >40 / >60 / >80` km/h — **soglie già del badge**;
   - probabilità `>60%` → pioggia L1 (come il badge); rovescio convettivo (`showers>0.1` con `prob>=10` o `rain>0.1`) → pioggia L1; temporale attivo (codice WMO 95-99) sopprime solo la pioggia L1 (già coperta dal badge temporale).
2. **`R2_COVERED_RISK_IDS = { rain: 1, wind: 1 }`**: **`thunderstorm` tolto** → il badge temporale (L2/L3, o «possibili» L1/L2) è un componente autonomo del fill. Anche la convezione organizzata **evento** non è più saltata nei componenti (non essendo più rappresentata da R2).
3. **R2 = max(livello pioggia, livello raffiche)** con gli stessi campi del badge; rimosse le gambe temporalesche e le soglie orarie 0.2/1/15/45 e 50/75/100; i testi `riskR2Reason` aggiornati alle soglie uniche (`pioggia oltre 90/45/15/1 mm`, `raffiche oltre 80/60/40/25 km/h`, `probabilità di pioggia oltre 60%`, `rovescio convettivo…`).
4. **Vista giornaliera**: `computeR2ForStore` usa le **cumulate 24 h** (`daily.precipitation_sum`, `daily.weathercode` + scansione ore per il temporale, `showers` sommati, massimo raffiche/probabilità) con le **soglie giornaliere** `1/15/45/90`; rimosso il loop orario che riapplicava soglie orarie. La finestra «dall'ora corrente in poi» del giorno 0 resta (usa somma ore residue per la pioggia): è una funzione pre-esistente, fuori dal campione audit (dichiarato sotto).
5. **Merge dual**: in `mergeRiskLists`, a parità di livello una voce **attiva** (non `info`) vince sulla pioggia informativa grigia dell'altro modello (altrimenti fill 1 con top badge 0); il merge dual della nebbia sceglie l'oggetto col livello più alto e, a pari livello, la visibilità minore.

**Nessuna soglia nuova inventata**: tutte le soglie del fill sono quelle già presenti nei badge; le uniche soglie introdotte sono quelle della nebbia da `visibility` (WMO <1000 m + densità 500/200/50 m dalla proposta del report).

### Risultato dell'audit (stesso port Python, stesso dataset, 561 zone-giorno)
| Misura | Prima 1.3.1.10 | Dopo 1.3.1.11 |
|---|---:|---:|
| **Incoerenze badge↔fill** | **217 / 561** | **0 / 561** |
| fill < badge | 134 | **0** |
| fill > badge | 83 | **0** |
| Distribuzione fill 0/1/2/3/4 | 98 / 223 / 189 / 38 / 13 | 21 / 173 / 181 / 155 / 31 |

- Evidenze: `audit_summary_before.json`, `audit_summary_after.json`, `mismatch_examples_before.json` (60 casi), `mismatch_examples_after.json` (`[]`), `before_after_metrics.json`, port `audit_risk_13111.py`.
- **Badge esistenti**: invariati in tutti i conteggi (snow, freezing_rain, ice, freeze_thaw, cold, extreme_cold, wind, rain L2, thunderstorm, hail, heat, supercell) **salvo**:
  - `fog`: 0 → 61 L1 + 107 L2 + 127 L3 (nuova feature);
  - `rain_L1` 133 → 194 e `rain_info` 154 → 93 (**61 zone-giorno** spostate da informativa grigia ad attiva per il fix del merge dual a pari livello: stessa soglia, la voce attiva dell'altro modello non viene più nascosta dall'informativa; **5** di queste erano le ultime incoerenze residue dopo l'allineamento delle soglie);
  - `generic_L3` 2 → 1 (1 zona-giorno che prima cadeva nel fallback generico ora ha il badge nebbia: `risks` non è più vuoto).
- **Limite dichiarato (live giorno 0)**: nella verifica CDP l'audit badge↔fill ricalcolato nell'app dà **0/187** incoerenze sui giorni 1 e 2 e **8/187** sul giorno 0 (es. `Bacino di Levante / Carso`: fill 0, badge rain L1). Causa: la finestra pre-esistente «dall'ora corrente in poi» del giorno 0 taglia solo il calcolo R2 (ore residue, sera del 17/12), mentre i badge giornalieri usano l'intera giornata. Non è un difetto introdotto qui e il campione audit (561 zone-giorno, valutazione a giornata intera) è a 0; non modificato in questo P0 (toccherebbe la semantica del giorno 0).

---

## C. `selectDay()` aggiorna il pannello Criticità DPC

- Prima: il refresh `hydroRefreshForDay()` era agganciato **solo** al listener `click` di `.day-selector`; una chiamata `selectDay(n)` senza click (es. programmatica) aggiornava mappa/badge ma non il pannello DPC.
- Dopo: `selectDay()` chiama `window.hydroRefreshForDay()` (guardia `typeof`) dopo aver aggiornato `currentDay` e la classe attiva; rimosso il listener click ridondante.
- Verifica locale e live (CDP, Edge headless): `toggleHydroLayer(true)` → pannello 17/12 «3 gialle»; `selectDay(1)` senza click → pannello **18/12 «27 gialle»**; `selectDay(0)` → **17/12 «3 gialle»**.

---

## Test e verifiche

| Verifica | Esito |
|---|---|
| `pytest scripts/tests/test_html_js_syntax.py` (node --check su ogni blocco `<script>`) | **1 passed** |
| `pytest scripts/tests/test_visibility_points.py test_points_additive_fields.py test_html_js_syntax.py` | **32 passed** |
| Test dedicato `scripts/tests/test_rischi_p0_13111.mjs` | **46/46 PASS** |
| `node --check` su 13 blocchi `<script>` inline + `sw.js` | **13/13 OK**, `sw.js` OK |
| `py_compile` ricorsivo `scripts/` | **355/355 OK** |
| `yaml.safe_load` workflow `.github/workflows/*.yml` | **22/22 OK** |
| Suite `.mjs` (49 file in build vs 48 base) | base **33/48 PASS**, build **34/49 PASS** (stessi nomi falliti prima/dopo + nuovo test PASS; nessuna regressione) |
| Pytest suite | non-radar: 19 failed, 1129 passed, 11 skipped in 244.90s (0:04:04) (19 failed preesistenti: fixture assenti `example_synoptic.json`/`fixtures/latest_block_reduced.json`, `data/latest` live presente, test stale `nowcastSetView`, wiring workflow; gli stessi fallimenti verificati sulla base 1.3.1.10; 1 flaky `test_incrementale_da_meta_e_identico_al_render_completo`); `radar_engine`: 1078 passed, 20 deselected, 50 warnings in 346.47s (0:05:46); `phenomena`: 126 passed in 9.41s |
| Audit badge↔fill | **217/561 → 0/561** |
| Nebbia | **0 → 295** zone-giorno (L1 61, L2 107, L3 127, L4 0) |
| CDP locale (build servita in HTTP) | 187 zone, **0 eccezioni**, 0 errori console; giorno 0: 138 zone-giorno nebbia (21/46/70/1); giorni 1-2: 94 e 96; screenshot `local_fog_zone.png` (Alpago Cansiglio, nebbia densa 180 m) |
| CDP live (Pages) | versione `1.3.1.11`, **187 zone**, **0 eccezioni**, 0 errori console; giorno 0: 138 zone-giorno nebbia (L1 21 / L2 46 / L3 70 / L4 1), incoerenze badge↔fill 8/187; giorno 1: 94 nebbia, incoerenze 0; giorno 2: 96 nebbia, incoerenze 0; badge Nebbia nel DOM a zoom 9: 115; selectDay: 17/12→18/12→17/12 |

**NON VERIFICATO / limiti dichiarati**:
- Le soglie di densità L2-L4 (500/200/50 m) sono **scelta ingegneristica** da prassi di allerta pubblica (Met Office/KNMI), non validate su METAR italiani in questa sede; L1 (<1000 m) è la definizione WMO di nebbia.
- Il campione è il singolo episodio invernale del dataset (3 giorni, 2026-12-11..13): i conteggi descrivono lo snapshot, non una climatologia.
- L'audit è un port Python fedele delle funzioni dell'HTML (stesso dataset, SnowIce reale via Node), non l'esecuzione dell'intera app in browser; i punti virtuali della densificazione client-side non sono inclusi.
- Il fallback WMO 45/48 è coperto da test sintetici (visibility null/assente); nel dataset del campione visibility non è mai null.
- Giorno 0 live: 8/187 incoerenze badge↔fill dovute alla finestra oraria pre-esistente (vedi sopra), dichiarate e non corrette.

---

## Release

- File nuovo: **`mri-light-1.3.1.11.html`** — **4.694.165 B**, 0 CR, nessun BOM, sha256 **`ae7161410787528140a580f84f0cc58a9821eb6b48d3345c5da4112fe506ae4a`**; rimosso `mri-light-1.3.1.10.html`.
- **`VERSION`**: 503.428 B, sha256 `7945d041fe2657717ccd775ced6b17c76a78e039a4b3e33575bc8e629d833a71`, `VERSION=1.3.1.11`, `BUILD=249`, `DATE=2026-12-17`, `APP_FILE=mri-light-1.3.1.11.html`; coda storica byte-identica alla base.
- **`sw.js`**: 36.341 B, sha256 `46c0edab8939daaafe6bdd598f8980b6a9b38dd6b401b807cdc84f99698fabdb`, `CACHE_NAME = 'mri-1.3.1.11'`.
- Nuovo test: `scripts/tests/test_rischi_p0_13111.mjs`. Evidenze: `docs/evidence/rischi_p0_nebbia_scala_20261217/` (questo report, audit before/after, esempi, misure locali/live, screenshot, port audit).
- Push `main` (Data API, non-force con guardia base): commit **`d20977be82c1f277a0462f9811ac12f1a6872429`**, tree **`8e6664998f0b91c8bdbde5f14f9923e17cd3a88f`**, blob **1022**; post-check blob OK, `mri-light-1.3.1.10.html` assente.
- **Pages**: dispatch `deploy-pages.yml` → run **`50131700000`** (`success`); `index.html` servito 4694165 B, sha256 `ae71614107875281…`, 0 CR; `sw.js` servito combacia (CACHE_NAME `mri-1.3.1.11`).
- Verifica live CDP: **versione `1.3.1.11`, **187 zone**, **0 eccezioni**, 0 errori console; giorno 0: 138 zone-giorno nebbia (L1 21 / L2 46 / L3 70 / L4 1), incoerenze badge↔fill 8/187; giorno 1: 94 nebbia, incoerenze 0; giorno 2: 96 nebbia, incoerenze 0; badge Nebbia nel DOM a zoom 9: 115; selectDay: 17/12→18/12→17/12**; screenshot `live_fog_zone.png` (Alpago Cansiglio - Bacino Piave, giorno 0, livello 3, visibilità 180 m; pannello con testo Nebbia: True).
