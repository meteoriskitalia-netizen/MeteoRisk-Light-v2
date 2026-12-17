# Release 1.3.1.12 (BUILD 250) — PEZZO 4 audit tracking radar: tassonomia attiva, etichette corrette

**Data**: 2026-12-17. **Base riletta da `main`**: snapshot 1.3.1.11, commit `5e210272030226defa649f409091e72f54761bb2` (2026-12-17T19:21:07Z), tree `6c8633da7a72edffeef5326e87bfec5cd8bbbab7`, 1043 file; `VERSION` 503.428 B sha256 `7945d041…`, `sw.js` 36.341 B sha256 `46c0edab…`, `mri-light-1.3.1.11.html` 4.694.165 B sha256 `ae716141…` (identici al live 1.3.1.11). Rispetto allo snapshot 1.3.1.11 dell'audit sono cambiati solo i file `data/*` (commit automatici dei workflow); il codice è identico.

Riferimento difetti: `work_tracking/AUDIT_TRACKING_RADAR_2026-12-17.md` (snapshot radar 2026-12-17T17:55Z). **Misure prima/dopo**: payload pubblicato 1.3.1.11 al 17:55Z vs replay deterministico `--as-of 2026-12-17T17:55:00Z` dello stesso codice 1.3.1.12 (stessi frame DPC; 924 celle, 140 track, 7 strutture identici allo snapshot dell'audit); evidenze in `metrics_before_1755.json`, `metrics_after_1755.json`, `metrics_before_after.txt`.

---

## A. Tassonomia attivata (`taxonomy.py`)

### Perché era disabilitata (misurato sul codice 1.3.1.11)
1. `config.py`: `taxonomy.enabled = False` (default esplicito; `test_taxonomy.py` lo asseriva).
2. `main.py` chiamava `taxonomy.attach(bundle, config)` ma **nessun chiamante popolava `bundle.taxonomy_frame_evidence`**: `annotate_records` usava una sola osservazione per record e l'isteresi a 2 frame lasciava tutti gli assi a `unknown`.
3. `taxonomy._geometry` leggeva `outline.coordinates[0]` come anello: l'outline pubblicato dal motore è un **MultiPolygon** (nuclei ≥35 dBZ) → geometria sempre `{}` (elongazione assente).
4. `outline` risolto solo su 2/7 strutture (5/7 `frame_not_found`): con il fetch incrementale `bundle.frames` contiene solo i 3 raster scaricati, mentre `cell.frame_index` è l'indice della timeline a 18 slot; `_frame_index_by_iso` cercava nella lista compatta e `_rasters_by_frame` enumerava `bundle.frames`.

### Cosa è stato fatto
- `config.taxonomy.enabled = True`; nuova `taxonomy.build_frame_evidence(bundle, records)` ricostruisce le evidenze multi-frame dai **soli punti osservati** del track (`observed=True`, mai `coasted`), con area, dBZ max/mean, delta, crescita area, persistenza, celle e geometria per frame; chiamata automaticamente da `attach` se `bundle.taxonomy_frame_evidence` manca.
- `taxonomy._geometry`/`_bow_metric` gestiscono Polygon e MultiPolygon (poligono più grande, PCA 2D).
- Nuovo campo sintetico **`system_type`** (schema `meteorisk.system_type/1`) per ogni struttura, con `value`, `label`, `basis`, `evidence`, `rule_support` (supporto di regole, NON probabilità), `confidence` (max `medium`), `confirmed=false`, `nwp_influence="none"`, `source`, `reference`, `null_reason`. Lessico chiuso: `isolated_cell`, `multicell_cluster`, `linear_system_candidate`, `mcs_candidate`, `areal_nonlinear_system`, `embedded_convection`, `stratiform_shield`, `unknown`.
- Restano gli assi `taxonomy` esistenti (`echo_regime`, `organization_mode`, `system_scale`, `morphology_tags`, `evolution_stage`, `enhanced_V_IR`) con isteresi 2 frame; il blocco `taxonomy` e `system_type` sono pubblicati in `convective_structures.json` (record + summary + blocco radice `taxonomy`) e i soli conteggi in `latest.json`.
- **Soglie** (in `taxonomy.DEFAULT_THRESHOLDS`/`REFERENCE` e `config.taxonomy`): 35 dBZ / 50 km² gate convettivo (Gallus et al. 2008 WAF 23:101-113; pysteps T-DaTing 41 dBZ/50 px), 20–35 dBZ stratiforme (Rigo & Llasat 2004 NHESS 4:59-68), mixed/embedded mean <35 dBZ (Parker & Johnson 2000 MWR 128:3413-3436), linea ≥75 km / ratio ≥3 / ≥3 celle / ≥3 frame, MCS storm object con area ≥5000 km² (fallback MCS area ≥1000 km² con cell count ≥4), ≥4 celle, durata ≥60 min, echo top ≥6000 m, asse ≥100 km ratio ≥3 (BAMS 105(8) E1619-E1643; Ashley et al. 2019 WAF 34:1605-1631), areale ≥1000 km² ratio <3 ≥3 frame, cella isolata ≤1 cella / area ≤500 km² / ratio <2, cluster ≥2 celle / area ≥150 km², embedded area ≥150 km² con max ≥35 e mean <35. **Tutte SCELTA INGEGNERISTICA non validata su casi italiani**; il contesto NWP resta escluso (`nwp_influence=none`).

### Risultato (7/7 strutture, replay 17:55)

| Misura | Prima 1.3.1.11 (17:55) | Dopo 1.3.1.12 (replay 17:55) |
|---|---:|---:|
| Strutture pubblicate | 7 | 7 |
| Con `taxonomy` (assi) | 0/7 | 7/7 |
| Con `system_type` non nullo | 0/7 | 7/7 |
| `system_type_counts` | — | areal_nonlinear_system 2 · multicell_cluster 2 · isolated_cell 2 · mcs_candidate 1 (totale 7) |
| `taxonomy` assi echo / organizzazione / scala | assente | echo: mixed 6, unknown 1 · org: areal_nonlinear_system 3, embedded_convection 3, unknown 1 · scale: cluster_candidate 2, cell_candidate 1, unknown 4 |
| `confidence` di `system_type` | — | medium 6 · low 1 |

| Struttura | track | `system_type` | conf. | `basis` (regola) |
|---|---|---|---|---|
| `CS-2026-12-17T17-sto001` | storm_object 1 | areal_nonlinear_system | medium | area>=1000 km2 & ratio<3.0 & frame>=3 |
| `CS-2026-12-17T17-sto028` | storm_object 28 | **mcs_candidate** | medium | storm_object & area>=5000 km2 & celle>=4 & durata>=60 min & echo_top>=6000 m |
| `CS-2026-12-17T17-sto060` | storm_object 60 | multicell_cluster | medium | celle>=2 & area>=150 km2 |
| `CS-2026-12-17T17-cel002` | cell 2 | areal_nonlinear_system | medium | area>=1000 km2 & ratio<3.0 & frame>=3 |
| `CS-2026-12-17T16-sto032` | storm_object 32 | multicell_cluster | medium | celle>=2 & area>=150 km2 |
| `CS-2026-12-17T17-sto088` | storm_object 88 | isolated_cell | low | fallback dichiarato: nessun gate superiore |
| `CS-2026-12-17T17-sto098` | storm_object 98 | isolated_cell | medium | celle<=1 & area<=500 km2 & ratio<2.0 |

Limiti dichiarati: nessuna validazione locale su etichette italiane (scelte ingegneristiche + riferimenti); `rule_support` non è probabilità; la geometria dei frame precedenti l'ultima osservazione è approssimata (convex hull dello storm object o ellisse da eccentricità del punto cella), mentre l'ultima osservazione usa l'outline PCA pubblicato; i punti coasted sono esclusi dalle evidenze; `echo_top` per MCS è quello disponibile in `morphology_organization` (CAPPI), non per-frame.

### Etichetta nel pannello
- `mri-light-1.3.1.12.html`: aggiunta `scSystemType(c)` con etichette italiane (`SC_SYSTEM_TYPE_LABELS`) e fasi (`SC_LIFECYCLE_LABELS`); la riga candidato del pannello **Struttura convettiva** (e della lista LIVE, stesso `scCandidateRowEl`) mostra **`Tipo: <system_type> · fase: <lifecycle_stage>`** (classe `sc-row-system`, tooltip con regola, supporto, confidenza, `nwp_influence`, elongazione/lunghezza/echo top); la `morphology_class` resta nel dettaglio. Aggiunta la didascalia «Tipo» in `#sc-caption`. Fallback dichiarato: payload senza `system_type` → si mostra `morphology_class` come prima.
- Test funzionale `scripts/tests/test_taxonomy_ui_13112.mjs` (10/10 PASS) e `test_structure_ui.mjs` (9/9 PASS); verifica browser locale/live sotto.

---

## B. Etichette sbagliate corrette

### B1. `SINGLE_CELL` con raw `None` da 3 frame (CS-...-cel002, 7.586 km²)
- **Prima**: `morphology_class.value="SINGLE_CELL"`, `raw_value=None`, sequenza `…SINGLE_CELL, null, null, null`, `stable_frames=16`; `_smooth_class_sequence` ignorava i `None` e non azzerava mai la classe stabile.
- **Dopo**: un frame con raw `None` azzera la classe stabile (`stable=None`, `pending=None`, `streak=0`); la prima classe valida successiva riparte come all'inizio. `test_smooth_class_sequence_hysteresis` aggiornato; replay: `cel002` ha `morphology_class.value=null`, `raw_value=null` (non è più `SINGLE_CELL`); `SINGLE_CELL` con raw `None` = **0/7** (prima 1/7).

### B2. Struttura `active/on_latest` con track morto e ultimo punto coasted (CS-...-sto060)
- **Prima**: `status="active"`, `on_latest_frame=true`, `track_status_raw="dead"`, `last_seen=17:55` (coasted) con `last_observed=17:45`, `position` a 12,3 km dall'ultima osservazione e **forecast presente**.
- **Dopo**: `on_latest_frame`, `status`, `last_seen`, `position` e forecast usano l'**ultima OSSERVAZIONE** (`last_observed`); il punto stimato è in `last_estimated` (timestamp, frame, posizione, distanza dall'ultima osservazione). Se il raw è `active` ma l'ultimo punto è coasted → `status="coasting"` (non `active`); se raw `dead` → `status="dead"`, `forecast=null`, `forecast_null_reason="not_on_latest_frame"`. Replay: `sto060` ha `status="dead"`, `track_status_raw="dead"`, `on_latest_frame=false`, `last_seen=last_observed=17:45:00Z`, `forecast=null/not_on_latest_frame`; `active` con raw dead = **0/7**, `on_latest` con gap coasted = **0/7**, forecast su raw dead = **0/7** (prima 1/7 ciascuno, sempre `sto060`).

### B3. MCS raw soppresso (track 28, CS-...-sto028)
- **Prima**: raw `MCS` negli ultimi 2 frame, `value="MULTICELL"` per isteresi a 3; il summary dichiarava `MCS: requires_60min_and_echo_top_6000m` tra le classi irraggiungibili, benché echo_top 10.000 m fosse disponibile (area 7.272 km², 8 celle, 65 min).
- **Dopo**: `advanced.mcs_hysteresis_frames = 2` (il gate MCS include già durata ≥60 min, area ≥5000 km², ≥4 celle, echo top ≥6000 m; 2 frame consecutivi bastano e non sopprimono un MCS che raggiunge il gate negli ultimi 2 frame); le altre classi restano a 3 frame. `morphology_class_unreachable` non contiene più MCS; `morphology_class_reachable` include MCS e `morphology_class_conditional` dichiara i gate. Replay: `sto028` `morphology_class.value="MCS"`, `raw_value="MCS"`; MCS raw 1 = MCS value 1 (prima raw 1, value 0); `summary.mcs_unreachable=false`.

### B4. `outline`/elongazione solo 2/7
- **Causa**: indice frame cercato in `bundle.frames` (compatto, solo lookback) invece della timeline `frame_slots_iso`; `_rasters_by_frame` enumerava `bundle.frames` invece di `raster_by_frame_index`; i frame ricostruiti dall'archivio celle non hanno raster in memoria.
- **Dopo**: `footprint._frame_index_by_iso` usa `frame_slots_iso` (fallback `bundle.frames`); `_rasters_by_frame` usa `raster_by_frame_index`; `frame_labels`/`record_footprint`/`forecast._resolve_outline` usano la mappa (motivo dichiarato `frame_raster_unavailable` se manca). Prima di `convective_structure.evaluate`, `main.py` calcola gli indici dell'ultima osservazione delle track candidate (`convective_structure.outline_frame_indices`) e scarica **solo** i raster VMI mancanti (`fetch.fetch_outline_rasters`, parallelo; configurabile `convective_structure.on_demand_outline_frames`).
- **Caso reale trovato e corretto (incrementale)**: al primo run locale incrementale (19:40Z) 3/6 outline restavano `cell_mask_not_resolved` perché le celle archiviate erano state rilevate sul **mosaico DPC+OPERA** e il raster on-demand era DPC-only. Aggiunto `mosaic.apply(..., historical=True)` (nessun gate di freschezza assoluta, solo allineamento di slot; priorità DPC invariata, OPERA solo dove DPC non ha dato valido) applicato ai raster on-demand in `main.py`. Al run incrementale successivo (19:50Z): **4/4 outline** e 4/4 elongazione (prima 3/6). Replay 17:55 (tutti i raster scaricati): outline **7/7**, elongazione **7/7** (prima 2/7, 5 `frame_not_found`). Costo misurato: `fetch_outline_frames` **1.646,5 ms** nel run incrementale locale 19:50Z (download raster mancanti + merge OPERA storico); `opera_merge` 20,4 s nel replay locale su 18 frame (il merge è già fatto in produzione sui 3 frame lookback; qui si aggiunge solo per i frame mancanti).

### B5. Summary calcolato sui candidati (9) invece che sui pubblicati (7)
- `output._advanced_summary(bundle, cells)` e `output._taxonomy_summary(bundle, cells)` ricalcolano i conteggi sui soli record pubblicati (`advanced.resummarize_for_records`, `taxonomy.resummarize_for_records`); replay: `summary.advanced_morphology_class_counts` somma **6** (MULTICELL 3, MCS 1, SINGLE_CELL 2; 1 record null) su **7** strutture pubblicate (prima somma 9 su 7); `taxonomy.structures_total` = **7**, `system_type_counts` coerente con i record.

---

## Test e verifiche

| Verifica | Esito |
|---|---|
| Test dedicati `scripts/tests/radar_engine/test_taxonomy_etichette_13112.py` (10 test, incluso merge OPERA storico) | **10 passed** |
| `pytest scripts/tests/radar_engine -q --capture=sys` (suite completa finale) | **1108 passed, 317 warnings in 269.74s** |
| `pytest scripts/tests/test_html_js_syntax.py -q --capture=sys` | **1 passed** |
| `node --check` su 13 blocchi `<script>` inline + `sw.js` | **13/13 OK**, `sw.js` OK |
| Test dedicato UI `node scripts/tests/test_taxonomy_ui_13112.mjs` | **10/10 PASS** |
| `node scripts/tests/test_structure_ui.mjs` / `test_sw_cache_policy.mjs` | **PASS / PASS** |
| `py_compile` ricorsivo `scripts/radar_engine` | **OK (exit 0)** |
| Replay 17:55 (motore reale, nowcast saltato dal wrapper locale) | **7 strutture, 7/7 system_type, 7/7 outline, 924 celle, 140 track** |
| Run incrementale locale 19:50Z (history archive, nowcast saltato) | **4 strutture, 4/4 system_type, 4/4 outline** |
| Browser locale (CDP, server su replay 17:55) | **v1.3.1.12, scPanel 7/7 righe `Tipo:`, livePanel 7/7, 0 eccezioni, 0 console error** |
| Browser live Pages (CDP, HTML 1.3.1.12 servito) | **v1.3.1.12, payload 6/6 `system_type`, 6/6 outline, scPanel 6/6 righe `Tipo:`, livePanel 6/6, 0 eccezioni, 0 console error** |

**NON VERIFICATO / limiti dichiarati**: le soglie del `system_type` sono scelte ingegneristiche con riferimenti di letteratura, non validate su etichette italiane; il prefetch outline aggiunge download VMI on-demand e merge OPERA storico (misurato nel run locale, non in produzione); il run locale di validazione ha saltato il nowcast (non pertinente) e usa l'archivio celle `radar-history`; la validazione live dipende dal prossimo run radar con il codice 1.3.1.12.

---

## Release

- File nuovo: **`mri-light-1.3.1.12.html`** — **4.699.256 B**, 0 CR, nessun BOM, 47.188 righe, sha256 **`e1143d2b1ef91b79a8ea5067b6b5f70bd89f1259a0b2c6cca80c985afb9835e2`**; rimosso `mri-light-1.3.1.11.html`.
- **`VERSION`**: 506.558 B, 2094 righe, sha256 **`d301a4ea52ed5d8953e9d7f415479676eb4a18159f27e622677de2322c8cc2c8`**, `VERSION=1.3.1.12`, `BUILD=250`, `DATE=2026-12-17`, `APP_FILE=mri-light-1.3.1.12.html`; coda storica byte-identica alla base.
- **`sw.js`**: 36.341 B, sha256 **`cbd32a58d9d72803023a0d18647e12654e148b185e16031501cbe548fd65731f`**, `CACHE_NAME = 'mri-1.3.1.12'`.
- Nuovi test: `scripts/tests/radar_engine/test_taxonomy_etichette_13112.py`, `scripts/tests/test_taxonomy_ui_13112.mjs`. Evidenze: `docs/evidence/taxonomy_etichette_20261217/` (questo report, metriche prima/dopo, log test, console motore locale, screenshot, JSON verifiche locali/live).
- Push `main` (Data API, non-force con guardia base, pre-check blob base OK): commit **`30e06be446ef1cacb0b88228e706e0e1dc5d7235`**, tree **`400139e2246245dca306625bd7138fd14205b094`**, **1061** blob (1043 + 19 ADD − 1 DEL; 34 voci di delta: 19 ADD, 14 MOD, 1 DEL); post-check blob 34/34 OK, `mri-light-1.3.1.11.html` assente. Commit 2 (`docs/evidence`): REPORT finale + evidenze live (`live_13112.json`, screenshot, `metrics_after_live_payload.json`).
- **Pages**: dispatch `deploy-pages.yml` → run **`50146935898`** (`success`, 20:11:09Z→20:12:17Z); `index.html` servito **4.699.256 B**, sha256 **`e1143d2b1ef91b79a8ea5067b6b5f70bd89f1259a0b2c6cca80c985afb9835e2`**, 0 CR; `sw.js` servito 36.341 B sha256 `cbd32a58d9d72803023a0d18647e12654e148b185e16031501cbe548fd65731f` (`CACHE_NAME mri-1.3.1.12` OK).
- Verifica live CDP (`live_13112.json`, `metrics_after_live_payload.json`): Pages serve l'HTML 1.3.1.12; payload radar live 2026-12-17T20:05:00Z (`generated_at` 20:14:10Z, run `radar-engine.yml` **50147282035** del 20:12:53Z→20:18:12Z `success`; unit test (suite radar_engine) superati sul runner allo step 7, engine allo step 11): **6 strutture, 6/6 `system_type`** (areal_nonlinear_system 2, isolated_cell 4), **6/6 `taxonomy`**, **6/6 outline/elongazione** (prefetch + mosaico OPERA storico verificati in produzione reale), 0 `SINGLE_CELL` con raw None, 0 `active` con raw dead, 0 `on_latest` con gap coasted, 0 forecast su raw dead, `summary_mcs_unreachable=false`, `summary.structures=6`, `taxonomy.structures_total=6`, `unknown=0`. Pannello Struttura convettiva: 6/6 righe con `Tipo: ... · fase: ...`; pannello LIVE: 6/6 righe; **0 eccezioni**, **0 errori console**; screenshot `live_13112_sc_panel.png`, `live_13112_live_panel.png`.
