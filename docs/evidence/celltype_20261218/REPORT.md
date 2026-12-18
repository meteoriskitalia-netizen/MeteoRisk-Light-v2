# Release 1.3.1.17 (BUILD 255) — TIPO DI CELLA: F1/F2 UI + F3 system_type per track

**Data**: 2026-12-18. **Base**: `main` riletta il 2026-12-18 (commit `88ff504a66fc260e212ba7cc9d8c987c0701f139`, 02:24:52Z): release **1.3.1.16 (BUILD 254)**, `mri-light-1.3.1.16.html` **4.751.896 B** sha256 `4a965d4a3191ba0ea278066108b3ff3ee325386a6b8e345fac9a2f8764e06399`, `VERSION` 519.397 B, `sw.js` 36.341 B (`CACHE_NAME = 'mri-1.3.1.16'`). Nessuna soglia nuova: riusate solo quelle di `taxonomy.DEFAULT_THRESHOLDS` e `advanced.DEFAULT_THRESHOLDS`.

---

## F1 — Fallback `scSystemType` sempre con prefisso «Tipo:»

**Prima** (1.3.1.16, riga 15373): se `c.system_type` manca o non è oggetto, `scSystemType(c)` restituiva `scMorphologyClass(c)` **senza** prefisso → la riga `.sc-row-system` mostrava «Cella singola…» / «Classe non determinata» e il prefisso «Tipo:» spariva (payload in cache vecchia).

**Dopo** (1.3.1.17):
- se manca `system_type` ma c'è `morphology_class.value` nel lessico: `Tipo: <label> (fallback: system_type assente nel payload)`;
- se manca anche la classe morfologica: `Tipo: non determinato (payload privo di system_type)`;
- title dedicato che dichiara il fallback; comportamento normale invariato per `system_type` presente (null → `Tipo: non determinato`, valore → `Tipo: <label> · fase: <fase>`).

Test `scripts/tests/test_taxonomy_ui_13112.mjs` aggiornato: caso c4 ora pretende `^Tipo: Multicella \(fallback: system_type assente nel payload\)$`, aggiunti c5 (`{}` → `Tipo: non determinato (payload privo di system_type)`), c6 (`linear_system_candidate` → `Tipo: Linea convettiva (candidato) — squall line · fase: sviluppo`), label canonica invariata.

## F2 — Coerenza cella/nuclei, `morphology_class` allineata, «Morfologia:» nel dettaglio, squall line

**Prima** (misurato sul live 02:26:49Z, radar 02:15Z): 16 strutture, di cui 2 celle con `cell_count=1` (titolo «1 cella») ma `outline_core_count` 3 e 2 (`cell_count_effective` 3 e 2) → `system_type = multicell_cluster` (basis `celle>=2 & area>=150 km2`) e `morphology_class = SINGLE_CELL` (usava `cell_count=1`):
- `CS-2026-12-18T02-cel322`: `cell_count` 1, `outline_core_count` 3, area 856 km² → `multicell_cluster` / `SINGLE_CELL`;
- `CS-2026-12-18T01-cel077`: `cell_count` 1, `outline_core_count` 2, area 58 km² → `multicell_cluster` / `SINGLE_CELL`.

**Dopo**:
- `scripts/radar_engine/convective_structure.py`: nuova `_align_cell_count(rec)` chiamata in `evaluate()` dopo `_copy_outline`: per `track_type == 'cell'` il `cell_count` pubblicato diventa `max(cell_count, outline_core_count)` (nuclei ≥35 dBZ dell'outline, `forecast._resolve_outline` `core_dbz=35`), l'originale resta in `cell_count_recorded`. `storm_object` non viene toccato.
- `scripts/radar_engine/advanced.py`: `classify_morphology` usa `cell_count_effective = max(cell_count_recordato, outline_core_count)` per `track_type == 'cell'` (prima `cell_count=1` per costruzione); `values` espone `cell_count`, `cell_count_recorded`, `cell_count_effective`, `outline_core_count`; `REFERENCE["morphology_class"]` aggiornato.
- `scripts/radar_engine/taxonomy.py`: `derive_system_type` legge `cell_count_recorded` (se presente) come conteggio registrato e continua a calcolare `cells_eff = max(cell_count, outline_core_count)` per il layer cella; `evidence.cell_count_recorded` resta l'originale (1) e `cell_count_effective` il valore usato dalle regole.
- UI: il dettaglio di ogni riga mostra `Morfologia: <classe>` (prima solo il testo della classe) e, se `cell_count_recorded != cell_count`, aggiunge `nuclei ≥35 dBZ: N (celle registrate: M)`. Etichetta: resta la label canonica `Linea convettiva (candidato)` e il testo per quel valore diventa `Tipo: Linea convettiva (candidato) — squall line · fase: …`, con title che dichiara che «squall line» non è un valore a sé di `system_type` (è `linear_system_candidate`) e che la morfologia 2D `SQUALL_LINE` è «Linea di groppo»; legenda aggiornata (`Linea convettiva (candidato) [squall line]` + nota «Morfologia: …» nel dettaglio).

**Verifica sul live dopo il run radar 02:45Z** (payload 02:52:47Z): **26 strutture** (10 celle), `cell_count != cell_count_effective` **0**, contraddizioni tipo/morfologia **0**, 5 celle multi-nucleo con `cell_count_recorded=1` e `cell_count` = `cell_count_effective` = `outline_core_count` (2..8), tutte `morphology_class = MULTICELL`:
`CS-…-cel196` 6/6 `areal_nonlinear_system` `MULTICELL`; `cel294` 2/2 `multicell_cluster` `MULTICELL`; `cel012` 8/8 `areal_nonlinear_system` `MULTICELL`; `cel008` 3/3 `multicell_cluster` `MULTICELL`; `cel338` 2/2 `multicell_cluster` `MULTICELL`. (`cel138` non esiste più negli snapshot successivi: gli id track cambiano a ogni run; la prova è sulle celle multi-nucleo del run nuovo.)

**Prova sul record live precedente** (`probe_engine_13117.json`, moduli nuovi sui payload before): `cel322` 1→3, `MULTICELL`; `cel077` 1→2, `multicell_cluster`, `morphology_class` da `SINGLE_CELL` a `null` (`morphology_inconclusive`, area 58 < 150: il gate MULTICELL non scatta; resta il fallback `multicell_cluster` di system_type — non è più una contraddizione «SINGLE_CELL» ma i due campi non coincidono in questo caso limite, dichiarato).

## F3 — `system_type` per track in `tracks.json` / `storm_tracks.json`

**Nuovo**: `taxonomy.derive_track_system_type(track, track_type=None, *, structure=None, th=None)` — funzione pura sullo stesso ordine/regole/soglie di `derive_system_type` (`DEFAULT_THRESHOLDS`), con parametri opzionali aggiunti a `derive_system_type` (`geom_override`, `basis_note`, `confidence_cap`, `evidence_extra`; con essi assenti il comportamento preesistente è identico). Blocco **compatto** `meteorisk.system_type/1`:
`schema, value, label, basis, confidence, null_reason, status, nwp_influence, confirmed, rule_support, source, evidence` (ridotta: `track_type, area_km2, max_dbz, mean_dbz, aspect_ratio, length_km, geometry_source, cell_count_recorded, outline_core_count, cell_count_effective, duration_min, persistence_frames, echo_top_m, observed_points, joined_structure, limits` + per gli storm track `max_cell_count`, `mean_cell_count`).

**Limiti dichiarati in `basis` e `evidence.limits`** (`TRACK_SYSTEM_TYPE_LIMITS`): elongazione proxy da `eccentricity` dell'ultimo punto osservato (`aspect = 1/sqrt(1-e²)`, `geometry_source = "track_eccentricity_proxy (non PCA outline)"`; 1869/1937 punti live non-null, 96,5%), **niente lunghezza** → `linear_system_candidate` non scatta; **echo_top assente** → `mcs_candidate` non scatta; layer cella `cell_count=1` per costruzione → nuclei dalla struttura corrispondente con join **stretto** `(track_type, track_id)` (solo strutture pubblicate); storm track celle = `max_cell_count`, nessuna eccentricità; `confidence` limitata a `low`; soglie `SCELTA INGEGNERISTICA` non validate su casi italiani.

**Pubblicazione**:
- `output.build_tracks` / `build_storm_tracks`: `_track_payloads(kind)` aggiunge `system_type` a ogni track (join `_track_structure_index` per le strutture);
- `output.build_latest`: blocco additivo `track_system_type` (schema, source, limits, thresholds, confidence_max; `cell_tracks_total`, `cell_system_type_counts`, `cell_null_reason_counts`; `storm_object_tracks_total`, `storm_object_system_type_counts`, `storm_object_null_reason_counts`);
- `output.validate_outputs`: `_validate_system_type_block` (stesso contratto delle strutture: lessico chiuso, `null_reason` se unknown/null, `confirmed` false, `nwp_influence` none, `basis`/`rule_support`/`confidence`, confidenza low/medium) applicato a `convective_structures.json`, **`tracks.json`** e **`storm_tracks.json`** (richiesto su ogni track);
- UI `renderScTrackedCells`: aggiunge `· Tipo: <label>` alla riga di ogni cella quando `system_type.value` è nel lessico (dalla 1.3.1.17 `tracks.json` lo porta).

### Conteggi prima/dopo (misurati via HTTP su Pages)

| Payload | PRIMA 02:26:49Z (radar 02:15Z) | DOPO 02:52:47Z (radar 02:45Z) |
|---|---:|---:|
| `tracks.json` | 2.130.689 B · 252 track · `system_type` **0/252** | 2.255.205 B · 233 track · **233/233** (basis+confidence 233/233) |
| `storm_tracks.json` | 1.160.046 B · 131 track · `system_type` **0/131** | 1.362.729 B · 135 track · **135/135** (basis+confidence 135/135) |
| `convective_structures.json` | 1.457.205 B · 16 strutture · 16/16 `system_type` · 2 celle `cell_count != effective`, 2 contraddizioni `SINGLE_CELL` | 2.399.344 B · 26 strutture · 26/26 `system_type` · **0** celle incoerenti, **0** contraddizioni |
| `latest.json` `track_system_type` | assente | presente (`cell_tracks_total=233`, `storm_object_tracks_total=135`) |

Distribuzione `system_type` dei track pubblicati al 02:45Z: **celle** 233 (stratiform_shield 172, isolated_cell 33, areal_nonlinear_system 12, multicell_cluster 8, embedded_convection 8, linear_system_candidate 0, mcs_candidate 0, unknown 0); **storm track** 135 (stratiform_shield 81, multicell_cluster 28, areal_nonlinear_system 13, isolated_cell 13, embedded 0, linear 0, mcs 0, unknown 0).

**Costo payload misurato sul payload PRIMA identico** (`probe_engine_13117.json`, 252 track cella + 131 storm track): blocco `system_type` medio **1.234,5 char** (max 1.282) per i track cella e **1.251,9 char** (max 1.299) per gli storm track → stima **+314.874 B** su `tracks.json` e **+165.970 B** su `storm_tracks.json` (più i 2×15 char della chiave `"system_type": ` per record): la stima di consegna era +~111 KB / +~67 KB (blocco ~501 char); il blocco reale è più grande perché include `basis` con i limiti dichiarati (~230 char) e l'`evidence` ridotta (~400–500 char) oltre a `limits`. Nessun track senza `basis`/`confidence`.

## Test e verifiche

| Verifica | Esito |
|---|---|
| `pytest scripts/tests/radar_engine -q -m "not slow" --capture=sys` | **1104 passed, 20 deselected** (282,14 s) — `pytest_radar_engine_13117.txt` |
| pytest dedicati (`test_taxonomy.py`, `test_taxonomy_etichette_13112.py`, `test_advanced_fase7.py`, `test_output.py`, `test_tracking_events_publish.py`, `test_html_js_syntax.py`) | **96 passed** — `pytest_dedicated_13117.txt` |
| `test_html_js_syntax.py` | **1 passed** |
| `node --check sw.js` | **OK** (exit 0) |
| `py_compile` ricorsivo su `scripts/` | **362/362 OK** — `py_compile_13117.txt` |
| Suite `.mjs` (53 file) base 1.3.1.16 vs build 1.3.1.17 | **38 PASS / 15 FAIL** in entrambe, **stessi 15 falliti** (`mjs_compare_13117.txt`); `test_taxonomy_ui_13112.mjs` PASS con i nuovi check, `test_structure_ui.mjs` PASS, `test_sw_cache_policy.mjs` PASS |
| Verifica LIVE Edge headless CDP (`live_verify_13117.json`) | **14/14 check true**: `APP_VERSION 1.3.1.17`; **26/26** righe `#live-sc-list .sc-item` con `.sc-row-system` che inizia con `Tipo:`; **26/26** dettagli con `Morfologia: `; 233/233 e 135/135 track con `system_type` + basis/confidence; 0 celle incoerenti; 0 contraddizioni; `latest.json` `track_system_type` coerente; **0 eccezioni JS, 0 errori console** |

Test aggiunti in `scripts/tests/radar_engine/test_taxonomy_etichette_13112.py`: `test_cel138_cell_count_effective_and_morphology_aligned`, `test_track_system_type_cell_limits_and_join`, `test_track_system_type_storm_and_unknown`, `test_tracks_and_storm_tracks_publish_system_type_and_summary` (include validazione OK e corruzioni deliberate di `tracks.json`/`storm_tracks.json`). Aggiornato `test_tracking_events_publish.py` (chiave additiva `system_type` accanto a `tracking_events`; campi esistenti invariati).

## Release, push, Pages, live

- **Delta build vs base**: 11 voci (1 ADD html, 1 DEL vecchio html, 9 MOD). Blob 1206 → 1206.
- **Commit**: `b66052cee8bccc3dcdc672bca7737a3787a3cffb` (parent main al push), tree `ca548d7de218efcf7bba571452f69fbcdca5fc3b`, post-check 11/11 OK (`push_13117_stdout.txt`).
- **File**: `mri-light-1.3.1.17.html` **4.755.840 B** sha256 `e8bae9e81bb692a7945aa5fdf6bac37adc6c8b45cfaad43a5a999adbf045acce` (0 CR, nessun BOM); `VERSION` **522.594 B** sha256 `97994f67d85bbc9bd6d0f4669da0ff6be7842cbd923216d3eb6f96129e55e23a` (head `VERSION=1.3.1.17 / BUILD=255 / DATE=2026-12-18 / APP_FILE=mri-light-1.3.1.17.html`); `sw.js` **36.341 B** sha256 `9477eebe035628689257326114259061723e564e583b05e052b429aeaa106e5b` (`CACHE_NAME = 'mri-1.3.1.17'`); `taxonomy.py` 74.041 B; `advanced.py` 64.038 B; `convective_structure.py` 40.012 B (CRLF come in base: 874 CR = 842 base + 32 righe aggiunte); `output.py` 87.786 B; test: `test_taxonomy_etichette_13112.py` 30.520 B, `test_tracking_events_publish.py` 6.457 B, `test_taxonomy_ui_13112.mjs` 4.821 B. Rimosso `mri-light-1.3.1.16.html`.
- **Pages**: dispatch `deploy-pages.yml` run **`50212617918`** success (02:51:15→02:52:18Z, `deploy_pages_13117.txt`); serviti `index.html` **4.755.840 B** sha256 `e8bae9e8…45acce` **MATCH**, `sw.js` 36.341 B sha256 `9477eebe…6e5b` **MATCH**, `CACHE_NAME` OK.
- **Run radar**: dispatch `radar-engine.yml` run **`50212619384`** success (02:51:30→02:57:51Z) sul codice della release → `data/radar/{tracks,storm_tracks,convective_structures,latest}.json` pubblicati (02:52:47Z, radar 02:45Z) e Pages aggiornata.
- **Verifica main finale** (`main_check_13117.json`, `verify_main_13117.txt`): main `dc3b0134b993317e1afe00c4137a4cb279fac03d` (02:58:56Z, 1206 blob); blob dei 9 file di release/test **9/9 MATCH**; `mri-light-1.3.1.16.html` assente; dati presenti (`tracks.json` 2.255.205 B, `storm_tracks.json` 1.362.729 B, `convective_structures.json` 2.399.344 B, `latest.json` 35.693 B); `VERSION head` corretto.

## Limiti dichiarati (non verificato / scelte)

- Per i track manca l'elongazione PCA dell'outline (proxy da eccentricità per le celle, assente per gli storm track) e manca `echo_top`: `linear_system_candidate` e `mcs_candidate` restano **0** nei track; la geometria non viene derivata dalla struttura corrispondente (join solo per `outline_core_count`).
- Join celle→struttura copre solo i track che hanno una struttura pubblicata (~8/229 e 6/133 nello snapshot 17/12; nel run 02:45Z i multi-nucleo sono 5 su 10 celle); gli altri restano `cell_count_effective=1`.
- `confidence` dei track è sempre `low` (dichiarato in `basis`/`limits`); soglie `SCELTA INGEGNERISTICA` non validate su casi italiani.
- Caso limite `cells_eff>=2` ma `area<150 km²`: `system_type` usa il fallback `multicell_cluster`, `morphology_class` resta `null` (`morphology_inconclusive`) — non più `SINGLE_CELL`, ma i due campi non coincidono.
- `test_tracking_events_publish.py` è stato aggiornato perché `tracks.json` ora aggiunge intenzionalmente la chiave `system_type` accanto a `tracking_events` (i campi preesistenti restano identici, verificato dal test).
- Suite `.mjs` completa: 15 test falliscono sia sulla base 1.3.1.16 sia sulla build (stessi nomi, nessuna regressione introdotta); non sono stati indagati (pre-esistenti).
- Pipeline completa del motore eseguita solo su GitHub Actions (run 50212619384), non in locale con dati DPC reali; in locale verificati i moduli sui payload live e con test sintetici.
