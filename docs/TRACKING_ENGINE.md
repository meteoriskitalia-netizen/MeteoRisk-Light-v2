# Motore di tracking temporalesco: come funziona, copertura della sezione 8, gap e proposte

**Intervento 8** del *Disciplinare tecnico-scientifico degli interventi prioritari*
(§0 vincoli, **§8 Miglioramento del tracking temporalesco**, §13 priorità alta
n. 7, §14–§16). «MeteoRisk Italia Next» = **MeteoRisk Light** (questo repo).

**Snapshot di riferimento**: `main` `11e7f3ef487742df8b5b2850b5ef2c20d4e18a0b`
(2026-12-30T02:07:01Z, tree `e635cd277932a1c4be487ba64a544d00e6448827`, 1.368
file); client **1.3.2.27** (BUILD 290, 2026-12-29), HTML
`mri-light-1.3.2.27.html` 5.403.226 B / 57.024 righe. Fotografia live usata
nell'audit: `data/radar/tracks.json` e `storm_tracks.json` generati
`2026-12-30T02:06:37Z`, `radar_timestamp` `2026-12-30T01:55:00Z`.

**Audit macchina-leggibile**: `docs/TRACKING_AUDIT.json` (schema
`meteorisk.tracking_audit/1`, 75.836 B, sha256
`8fc4d5d811f0084e7cccf574a6b23c1c36a3666b41657198e0a5385143876929`),
prodotto da `scripts/quality/tracking_audit.py` (deterministico, nessuna
dipendenza dall'ora di esecuzione; test in
`scripts/tests/test_tracking_audit.py`). Validazione misurata e limiti:
`docs/TRACKING_VALIDATION.md`.

> **Nota di onestà.** Questo intervento NON modifica il motore di tracking,
> l'HTML, `VERSION`, `sw.js` né i dati. È un audit misurato + specifica +
> proposta di classificazione della qualità + script/test. Dove il §8 chiede
> una funzionalità assente, la voce è marcata come gap con proposta e stato
> §14 ammesso. Nessun numero è stimato: ogni cifra viene dal codice letto,
> dai file del repository o dalla sonda comportamentale descritta.

---

## 1. Sintesi: cosa esiste e cosa manca rispetto al §8

| §8 | Requisito | Cosa esiste (misurato) | Stato |
| :--- | :--- | :--- | :--- |
| 8.1 | Identificazione: segmentazione, celle, ID, associazione, distanza, sovrapposizione, movimento, intensità | Segmentazione `detect.py` (soglia 20 dBZ, area 30–40.000 km²); aggregazione storm object `dilation_overlap` (gap 5 km, dilatazione 8 km); associazione Hungarian con cost function normalizzate; gate fisico 110 km/h; predizione da ultimo segmento; IoU dischi; motion e intensità per track | **COMPLETATO E VERIFICATO** (audit) |
| 8.2 | Split e merge espliciti, senza ID arbitrari, conservando la relazione | `lineage_plan` + `apply_lineage`: `parent_ids`/`child_ids`/`lineage` (`split`/`merge`/`continuation`), eventi `lineage_split`/`lineage_merge`, `birth_kind` (`split_child`/`merge_result`), `death_kind` (`merged_into`), blocco `tracking_events/1`. Solo intra-run e a singolo frame. Riferimenti orfani verso track non pubblicate nei fixture reali | **COMPLETATO E VERIFICATO** (intra-run) / **PARZIALMENTE IMPLEMENTATO** (pubblicazione) / **NON IMPLEMENTATO** (persistenza cross-run) |
| 8.3 | Continuità: interruzioni temporanee, frame mancanti, variazioni intensità, forma, sovrapposizioni; non mantenere indefinitamente track non osservati | Coasting **solo su buco di dato**, max **1** frame (`position_source=coasted`, `observed=false`); re-ID intra-run (≤15 min, ≤20 km, ≤110 km/h, area ≤8x, ΔdBZ ≤15); seed dall'archivio rolling 2 h (≤30 min, 20 km, 110 km/h); uid rolling 2 h; morte esplicita (`dissipated`/`lost`/`merged_into`/`coasting_expired`) | **COMPLETATO E VERIFICATO** (intra-run) / **PARZIALMENTE IMPLEMENTATO** (cross-run: uid con soglia 420 km/h a 5 min) |
| 8.4 | Classificazione qualità OTTIMA/BUONA/INCERTA/INSTABILE/INTERROTTA basata su parametri verificabili | **Assente nel motore e nel client** (0 occorrenze dei 5 termini). Esistono campi diversi e non unificati (`tracking_confidence`, `motion_confidence`, `tracking_ambiguity`, `motion_quality`, `velocity_valid`, `motion_status`) | **NON IMPLEMENTATO** (proposta + distribuzione misurata in questo documento e in `TRACKING_AUDIT.json`) |
| 8.5 | Per ogni cella: ID, posizione, direzione, velocità, età del track, ultima osservazione, intensità radar, eventuale attività elettrica, qualità del tracking | Pannello strutture: ID, posizione, direzione/velocità, durata/frame/percorso, attività elettrica (AFA/fulmini); popup celle: ID, posizione, direzione/velocità, età, ultima osservazione, dBZ. **Mancano per-cella**: qualità del tracking (solo aggregato globale), attività elettrica nel layer celle, valore dBZ e ora ultima osservazione nella riga struttura | **PARZIALMENTE IMPLEMENTATO** (HTML non toccato) |
| 8.6 | Traiettoria: mantenere il cono cinematico; distinguere traccia storica, moto attuale, proiezione futura, incertezza; non spacciare l'estrapolazione per previsione completa | Cono `forecast.py` ≤120 min (passi 30/60/90/120) con forma `dilated_outline`/`ellipse`, `probability_calibrated=false`, gate `_motion_gate`; ensemble 24 traiettorie da 200 Monte Carlo (5 ipotesi, pesi misurati) + densità "non calibrata"; client con gate §8.6 (fit usato, non clampato, track coerente, moto affidabile, direzione ≤45°), traccia storica 2 h (archivio rolling via uid), moto osservato, proiezione, incertezza. Testi: «Forecast ≤2h», «cono forecast», «cono di previsione»; **assente** la parola «estrapolazione» | **PARZIALMENTE IMPLEMENTATO** / etichetta esplicita **NON IMPLEMENTATO** |

Dettaglio completo dei gap: §9 (`G1`–`G8`) e `docs/TRACKING_AUDIT.json`.

---

## 2. Pipeline e identificazione (§8.1)

### 2.1 Segmentazione (celle)

`scripts/radar_engine/detect.py::detect_cells` (config in
`scripts/radar_engine/config.py`, blocco `CONFIG["detect"]`, estratto via AST
in `TRACKING_AUDIT.json → design.config_detect`):

- soglia di riflettività `dbz_threshold = 20.0` dBZ;
- morfologia opzionale `morph_radius_px = 1` (apertura + chiusura),
  connettività 8 (`connectivity_8 = true`);
- etichettatura a componenti connesse (`scipy.ndimage.label`);
- filtro area `min_area_km2 = 30.0`, `max_area_km2 = 40.000.0`;
- per ogni componente: centroide lon/lat, `area_km2`, `max_dbz`, `mean_dbz`,
  `p90_dbz`, `eccentricity`, `solidity`, `compactness`, `pixel_count`;
- `cell_id = "<timestamp_iso>-<indice 3 cifre>"` (es.
  `2026-11-30T04:10:00Z-040`); l'indice è locale al frame.
- I pixel con sentinella/no-data non contano come eco (`stats = mask & valid`).

### 2.2 Aggregazione in storm object

`scripts/radar_engine/config.py → CONFIG["storm"]["aggregation"]`:

- metodo `dilation_overlap` (default): due celle si uniscono se il gap tra i
  cerchi equivalenti è ≤ `merge_gap_km = 5.0` km **oppure** i cerchi dilatati
  di `dilate_km = 8.0` km si sovrappongono;
- `min_cells = 1`, `hull = true`, `density_radius_km = 25.0` (densità locale
  usata dalla diagnostica di ambiguità);
- riferimenti non usati in produzione: `dbscan_eps_km = 15.0`,
  `dbscan_min_cells = 2`;
- ogni storm object riceve `storm_object_id` (es. `SO-000-01`), centroide,
  area, `max_dbz`, `mean_dbz`, `cell_count`, solidity/compactness.

### 2.3 Associazione frame→frame

Due tracker indipendenti, entrambi con assegnazione uno-a-uno **Hungarian**
(`scipy.optimize.linear_sum_assignment`):

- **layer cella** — `tracking.py::Tracker` (`cost_formula = "improved"`,
  produzione):
  `cost = w_distance·min(1, d/100) + w_prediction·min(1, pred_err/50) + w_area·|ΔA|/max(A) + w_intensity·min(1, |ΔdBZ|/35) + w_overlap·(1−IoU_circle)`
  con pesi `w_distance=1.0`, `w_prediction=1.0`, `w_area=6.0`,
  `w_intensity=0.25`, `w_overlap=8.0`; `max_assignment_cost=400.0`
  (sopra → nessuna associazione). Le feature di matching usano le **medie
  degli ultimi `memory_frames=3` punti** per area e max dBZ e la predizione
  dall'ultimo segmento (non Kalman); dopo una cucitura di re-ID la memoria
  riparte dal punto cucito (`reid_reset_frame`). La cella di cost legacy
  (`w_distance`, `w_area`, `w_intensity`, `w_overlap` su scala non
  normalizzata) resta disponibile con `cost_formula="legacy"`.
- **layer storm object** — `storm_tracking.py::StormObjectTracker::storm_cost`
  normalizzata 0..1 per termine:
  `w_distance=1.0` (rif. 100 km), `w_prediction=1.0` (rif. 50 km),
  `w_iou=6.0`, `w_area=2.0`, `w_intensity=0.5` (rif. 35 dBZ),
  `w_cells=1.0` (rif. 10 celle); `max_assignment_cost=400.0`.
  Priorità dichiarata: overlap geometrico (`w_iou`) > continuità del
  centroide (`w_distance`) > continuità di moto (predizione, non Kalman).

**Distanza e sovrapposizione.**

- distanza: haversine geodetica con R = 6371,0088 km
  (`tracking.py::haversine_km`), usata da entrambi i tracker e dalla
  cinematica;
- sovrapposizione: IoU di **dischi equivalenti** (raggio = √(area/π)) —
  `_circle_iou`, non IoU di maschera;
- predizione: ultimo segmento osservato (posizione + velocità × dt), usata
  solo se ≥2 punti non-`centroid_jump`.

**Gate e guardie (produzione).**

| Parametro | Valore | Effetto |
| :--- | ---: | :--- |
| `tracking.max_storm_speed_kmh` | 110.0 km/h | step-gate: se `d > 110·dt` l'associazione è rifiutata e nasce una nuova track |
| `storm.tracking.max_storm_speed_kmh` | 110.0 km/h | stesso gate sul layer storm object |
| `prediction_gate_km` | `None` → = step-gate | secondo gate sull'errore di predizione (stesso raggio) |
| `overlap_kept_min/max_area_ratio` | 0.5 / 2.0 | se il gate 110 km/h scatta ma i dischi si sovrappongono per IoU ≥ 0.2 **e** l'area resta 0.5–2x, l'associazione è TENUTA (stesso ID, `centroid_jump=true`, esclusa dal fit del moto, evento `centroid_jump_overlapped`) |
| `_LINEAGE_IOU` | 0.2 | soglia IoU dischi per le relazioni split/merge |
| `_REID_RADIUS_KM` / `_REID_WINDOW_MIN` | 20 km / 15 min | finestra re-ID intra-run e metrica `id_switch_reids` |
| `_REID_MAX_AREA_RATIO` / `_REID_MAX_DBZ_JUMP` | 8.0 / 15 dBZ | guardia corpo diverso in re-ID |
| `_MOTION_MAX_RESID_KM` | 6.0 km | residuo massimo del fit del moto (layer cella) |
| `storm.motion.max_validated_velocity_kmh` | 200.0 km/h | gate di validazione cinematica (Fase 1.9): se la mediana robusta supera 200 km/h la `velocity_kmh` è `null` con `motion_status="rejected"`, `motion_rejection_reason="physical_speed_gate"` |
| `full_confidence_frames` | 5 | ≥5 osservazioni → `tracking_confidence="full"`, altrimenti `"low"`; <2 punti `"insufficient"` |
| `min_hits_publish` / `min_frames_track` | 2 | una track è pubblicata in `tracks.json`/`storm_tracks.json` con ≥2 punti del ciclo corrente (i singleton sono esclusi; `tracking_publish` pubblica i conteggi) |
| `coasting.max_coast_frames` | 1 | un solo punto stimato, e solo su buco di dato (v. §4) |

**Contatori per run** (`tracking_metrics` in `latest.json` e
`convective_structures.json → engine.tracking_metrics`):

- `continuity_rejections`: associazioni FINALI (uno-a-uno post-Hungarian)
  rifiutate dal gate 110 km/h; base dichiarata
  `continuity_rejections_basis = "final_associations_after_hungarian_v2"`;
- `kept_by_overlap`: associazioni tenute solo grazie a IoU dischi + guardia
  area;
- `reids_stitched`: re-ID cuciti dentro il run;
- `coasted_points`, `coasted_tracks_recovered`, `coasting_null_reasons`;
- `id_switch_jumps` (segmenti osservati >110 km/h non `centroid_jump`),
  `id_switch_reids` (track nate entro 15 min/20 km da una morta senza legame
  di lineage), `id_switch_rate = (jumps + reids) / n_tracks`;
- `centroid_jump_segments`, `lineage_split`, `lineage_merge`,
  `lineage_continuation`, `lineage_links`, `continued_from_history`,
  `median_duration_min` (solo track ATTIVE; `null` se nessuna attiva),
  `median_duration_current_min` (senza punto di archivio).

Esempio misurato sullo snapshot live (notte 2026-12-30T01:55Z, 1 track cella
+ 1 storm track, entrambe "dead" per dissipazione): `n_tracks=2`,
`pct_reliable=50.0`, `continuity_rejections=6`,
`reids_stitched=2`, `id_switch_rate=0.0`, `coasted_points=0`,
`coasting_null_reasons={"insufficient_observed_points": 10}`,
`median_duration_min=null` (nessuna track attiva).

### 2.4 Identità: quali ID esistono e cosa non sono

| ID | Dove | Portata | Stabile? |
| :--- | :--- | :--- | :--- |
| `cell_id` | `tracks.json → points[].cell_id`, `convective_structures.json` | singolo frame/oggetto | no (nuovo a ogni frame) |
| `track_id` | `tracks.json`, `storm_tracks.json`, `structures` | per run, contatore da 1 separato per layer cella e storm object | **locale al run** (riparte da 1 a ogni run) |
| `structure_id` | `convective_structures.json`, `severe_predictions.jsonl` (campo `cell_id` se manca) | `CS-<AAAA-MM-GGTHH>-<cel\|sto><NNN>` dove l'ora è l'ultima osservazione UTC e `NNN` è il `track_id` locale | **no**: collisioni misurate (v. §4.4 e G7) |
| `uid` | slot dell'archivio rolling `radar-history` (`tracks[].uid`, `structures[].track_uid`) | contatore persistente (`next_uid`), max 2 h di finestra | finestra 2 h; associazione greedy con soglia lasca (v. §4.3) |
| `history_uid` | `tracks.json` di track continuate da archivio | rimanda all'`uid` dello slot usato come seed | 2 h |
| `track_uid` | solo slot storia e (`scTrailLookupKey`) client | mappa un candidato alla scia `u#<uid>` | 2 h |

### 2.5 Movimento e intensità

**Layer cella** (`tracking.py::Tracker.finalize`):

- il valore pubblicato `velocity_kmh`/`direction_toward_deg` viene dal **fit
  pesato** `forecast.fit_motion` (stessa regressione usata dal cono):
  ultimi ≤8 punti osservati, pesi 0.5^step, rimozione outlier (soglia 50 km/h
  o MAD sugli estremi, solo se restano ≥4 punti), regressione lineare
  separata su lon/lat vs tempo con ≥4 punti; altrimenti fallback
  sull'ultimo segmento con clamp in [1,110] km/h (`fit_used=false`);
- il valore è pubblicato solo se `fit_used` **e** `resid_std_km < 6 km` **e**
  nessun `centroid_jump`: allora `motion_source="weighted_fit"`,
  `motion_quality="reliable"`; altrimenti `velocity_kmh=null`,
  `motion_quality="unreliable"`, `motion_source="fallback"`,
  `motion_null_reason` in `{fit_not_used, fit_residual_too_high,
  centroid_jump_overlapped, insufficient_points, non_positive_duration}`;
- `distance_km` è la lunghezza MISURATA del percorso (audit), non una
  velocità; `duration_min` include l'eventuale punto coasted,
  `duration_observed_min` no;
- crescita: `growth` = pendenza lineare sugli ultimi 3 punti osservati
  (`area_km2_per_min`, `max_dbz_per_min`, `mean_dbz_per_min`, delta); `growth`
  richiede 3 punti osservati altrimenti null con motivo;
- `organization_score`/`classification` da `scoring.py` (SOI ha poi un suo
  percorso in `convective_structure.py`; non è oggetto di questo intervento).

**Layer storm object** (`storm_tracking.py::StormObjectTracker.finalize`,
`kinematics.py`):

- `velocity_kmh` = **mediana robusta** delle velocità segmentali consecutive
  (nessun Kalman, nessun clamp): `kinematics.robust_track_velocity`;
- pubblica anche `raw_velocity_kmh` (path-speed somma spostamenti / durata),
  `net_velocity_kmh` (primo→ultimo / durata) e
  `median_segment_velocity_kmh` per audit;
- `assess_motion` applica il gate 200 km/h: se la mediana > 200 →
  `velocity_valid=false`, `motion_status="rejected"`, `motion_rejection_reason="physical_speed_gate"`,
  `velocity_kmh=null`; se ci sono segmenti con endpoint merge/split candidato
  → `motion_status="ambiguous_geometry"` (velocity valida ma penalità);
  `not_estimable` se manca la mediana;
- `motion_confidence` (`kinematics.motion_confidence`): low/medium/high da
  numero osservazioni (≥5 full, ≥3 0.5), mean IoU (≥0.35, ≥0.20), CV velocità
  (≤0.40) e deviazione std dell'heading (≤15°), ambiguità media (≤0.5);
  penalità se segmenti ambigui;
- `tracking_ambiguity` (`ambiguity_class`): low/medium/high da candidati
  concorrenti (≥2, ≥3), densità celle entro 25 km (≥5, ≥10), separazione fra
  best e second-best cost (0.12, 0.30), co-locazione merge/split (≤25 km);
- `growth` e `tracking_confidence` come sopra; `score_confidence` high/medium/low
  (≥5 frame e max dBZ ≥35 → high; ≥3 → medium).

---

## 3. Split e merge (§8.2)

### 3.1 Cosa è implementato

Funzioni in `tracking.py` (`lineage_plan`, `apply_lineage`), usate da
**entrambi** i tracker alla fine di ogni `update()`:

1. `lineage_plan(active, objs, assignment, reversed_assign, iou_threshold=0.2)`
   guarda l'IoU fra i **dischi equivalenti** dell'ultimo punto di ogni track
   ATTIVA e ogni oggetto del frame corrente e produce quattro piani, senza
   cambiare l'assegnazione Hungarian:
   - `split_new {col: [parent_ids]}`: un oggetto NUOVO che si sovrappone
     (IoU > 0.2) a una track che continua (o muore) → figlio di split;
   - `merge_new {col: [parent_ids]}`: un oggetto NUOVO che assorbe una track
     morta (non assegnata);
   - `merge_row {row: [parent_ids]}`: una track che continua assorbe una
     track morta (colonna assegnata ad altri);
   - `split_existing {row: [parent_ids]}`: una track che continua eredita la
     massa di una track morta divisasi su più oggetti.
   Conservativo: se un genitore continua e un secondo oggetto è già assegnato
   a un'altra track viva non crea legame; nessun ciclo (un figlio che si
   divide e viene riassorbito non crea 1→N→1).
2. `apply_lineage` scrive su entrambi i lati:
   - `parent_ids`/`child_ids` (liste di `track_id` locali),
   - `lineage` ∈ `split` | `merge` | `continuation` (merge ha precedenza su
     split; `continuation` non sovrascrive un'origine split/merge),
   - eventi di audit `lineage_split` / `lineage_merge` su entrambi i lati.
3. Classificazione di ciclo di vita (additiva, 2026-11-24):
   - `birth_kind`: `first_observation`, `after_reject` (era il candidato
     ungated scelto dall'Hungarian e rifiutato dal gate 110), `split_child`,
     `merge_result`, `reid_continuation`; `physical_birth = false` solo per
     `reid_continuation`; seed d'archivio → `null` con
     `birth_null_reason="continuation_from_history"`;
   - `death_kind`: `dissipated` (frame valido, oggetto assente),
     `lost` (oggetto presente ma associazione rifiutata dal gate/gate rigetto,
     oppure fine run senza osservazione recente), `merged_into` (assorbita da
     un figlio con lineage merge), `coasting_expired` (solo con coasting su
     frame non valido esaurito);
   - blocco `lifecycle` per track: `{birth, continuation, death, coasting{...},
     split, merge, ambiguous, parent_ids, child_ids, lineage, events}`;
   - blocco `tracking_events` schema `meteorisk.tracking_events/1`: eventi
     `birth`, `continuation`, `death`, `temporary_non_observation`, `split`,
     `merge`, `ambiguous_association`, ognuno con `timestamp`, `value`,
     `null_reason`, `source`, `reference` (assenza di evidenza → `value=null`
     con motivo esplicito);
   - `lifecycle_stats` in `latest.json`: conteggi per layer di nascite per
     tipo, morti per tipo, `merges`/`splits` = somma di `len(parent_ids)` sui
     figli (relazioni, non track), `reid_stitches`, mediana di vita (escluse
     le track troncate dalla finestra rolling).

**Candidati ambigui.** Se una riga o colonna ha più di un oggetto/track entro
25 km con costo finito → evento `EVENT_AMBIGUOUS` (`ambiguous`);
`tracking_ambiguity` (solo storm object) usa la stessa co-locazione più
candidati concorrenti, densità e separazione di costo. La diagnostica
per-match (`diagnostics=true`) distingue `ambiguous_merge_candidate` e
`ambiguous_split_candidate`, ma **non è pubblicata** (`diagnostics=false` in
config).

### 3.2 Cosa è misurato (non stimato)

Fixture replay reale 2026-11-21T14:46Z (`scripts/tests/fixtures/`):

| Campione | Track | `lineage` | `parent_ids` | `child_ids` | Eventi lineage | Rif. orfani |
| :--- | ---: | :--- | ---: | ---: | :--- | :--- |
| `real_1446_tracks.json` (celle) | 49 | cont 45, **merge 2, split 2** | 4 | 7 | merge 5, split 3 | **3 child_ids** → track 45, 63, 74 non pubblicate |
| `real_1446_storm_tracks.json` | 15 | cont 14, **merge 1, split 0** | 1 | 2 | merge 3 | **1 parent_id** (26→21) e **2 child_ids** (1→25, 18→21) non pubblicate |

Spiegazione dei numeri: gli eventi `lineage_*` sono registrati su **entrambi**
i lati (genitore e figlio) per questo 2 merge + 2 split (celle) danno 5 + 3
eventi; `tracking_metrics.lineage_split/merge` conta le track con
`lineage == split/merge` (2+2 celle, 1 merge storm), `lifecycle_stats.merges/splits`
conta le relazioni (somma `len(parent_ids)`), e `lifecycle_summary.split`
resta vero anche sul genitore perché guarda l'evento. I riferimenti orfani
nascono perché `lineage_plan` lavora su tutte le track del run (inclusi i
singleton esclusi da `min_hits_publish=2`) mentre i file pubblicati
contengono solo le track con ≥2 frame del ciclo.

### 3.3 Cosa manca (gap)

- **G4**: riferimenti a track non pubblicate (sopra). Proposta: pubblicare
  solo riferimenti risolvibili oppure esplicitare `lineage_external_refs`.
- **G5**: relazioni solo **intra-run** e a **singolo frame** (IoU fra ultimo
  punto e oggetti correnti). Nessuna persistenza cross-run: nel run successivo
  `track_id` riparte da 1 e le relazioni non sono collegate; l'archivio
  rolling assegna `uid` 1-a-1 greedy senza campi di relazione (sonda reale:
  split 1→2 tiene l'uid sul primo figlio e ne crea uno nuovo per il secondo;
  merge 2→1 tiene l'uid del più vicino e perde l'altro).
- **G7**: `structure_id` (`CS-<ora>-<tipo><track_id>`) non è chiave stabile:
  nel registro `severe_predictions.jsonl` 1.457 id `CS-…` su 14.928 hanno un
  salto consecutivo >50 km (max 1.411 km) perché due run nella stessa ora
  riusano lo stesso `track_id` locale per sistemi diversi.

---

## 4. Continuità (§8.3)

### 4.1 Buchi di dato e coasting

`tracking.py`: `frame_gap_status(frame_context)` e `coast_frame_context`:

- il coasting è ammesso **solo** su un buco di dato: frame invalido
  (`valid=false`), copertura insufficiente (`coverage_ok=false` o
  `coverage_fraction < min_coverage_fraction=0.05`), oppure `null_reason`
  dichiarato;
- **veti**: dato stale (`stale=true` o `max_data_latency_min=30`), contesto
  mancante;
- frame valido senza associazione → **nessun** punto stimato: la track muore
  `dissipated` (non `coasting_expired`);
- `max_coast_frames = 1` (config `coasting`, `policy="gap_only"`,
  `allow_on_valid_frame=false`); il valore storico 0 resta in
  `tracking.max_coast_frames` e `storm.tracking.max_coast_frames`;
- il punto stimato propaga l'ultimo moto OSSERVATO (ultime due osservazioni
  dopo l'eventuale re-ID; con <2 osservazioni il coasting è vietato con
  `insufficient_observed_points`): `observed=false`,
  `position_source="coasted"`, nessuna cella/oggetto osservato, attributi
  non posizionali copiati dall'ultima osservazione; **non** entra nel fit del
  moto, non allunga `duration_observed_min`, non genera falsi ID-switch;
- contatori: `coasted_points`, `coasted_tracks_recovered`, mappa
  `coasting_null_reasons` (motivi: `no_valid_frame`, `insufficient_coverage`,
  `stale_data`, `frame_timestamp_missing`, `insufficient_observed_points`,
  `non_positive_coast_interval`, `frame_context_missing`, `frame_valid_no_coasting`);
- snapshot live: `coasted_points=0`, `null_reasons={"insufficient_observed_points": 10}`
  (le track nascono con <2 osservazioni → coasting non applicabile).

### 4.2 Re-ID intra-run

`Tracker._stitch_reids_in_run` e `StormObjectTracker._stitch_reids_in_run`:

- una track **morta** da ≤ `_REID_WINDOW_MIN=15` min, entro
  `_REID_RADIUS_KM=20` km, velocità implicita ≤ `min(110, max_storm_speed_kmh)`
  km/h, rapporto d'area ≤ `_REID_MAX_AREA_RATIO=8.0` e |Δ max dBZ| ≤
  `_REID_MAX_DBZ_JUMP=15.0` viene ripresa da una track **nata** nel frame
  corrente (1 solo punto, non seed, senza legami di lineage), greedy 1-a-1 per
  distanza;
- sopravvive l'identità del genitore (track_id più vecchio), il figlio esce
  dalla lista, il punto passa al genitore, evento esplicito
  `lineage_continuation_in_run` (`EVENT_REID_CONTINUATION`),
  `lineage="continuation"`, morte precedente azzerata (resta l'evento nel
  log), `reid_reset_frame` per far ripartire la memoria;
- mai fra due track vive; mai se esiste già un legame di lineage; mai su seed
  d'archivio;
- contro: `reids_stitched` (live: 1 per layer), `reid_stitches` (dettaglio in
  memoria: distanza, gap, velocità, aree/dBZ prima-dopo).
- Nota (caso limite non osservato nei campioni): la cucitura imposta
  `lineage = "continuation"` anche se la track aveva già un'origine
  `split`/`merge`; gli eventi `lineage_*` e `parent_ids` restano nello
  storico, quindi `birth_kind` e `tracking_events` conservano l'evidenza ma il
  campo `lineage` e il conteggio `tracking_metrics.lineage_split/merge`
  perdono quell'origine. Da decidere prima di toccare il contratto.

### 4.3 Seed e uid cross-run (archivio rolling 2 h)

- `history.py`: 25 slot × 5 min = 2 h (`WINDOW_SLOTS=25`, `SLOT_STEP_S=300`),
  merge idempotente per slot, prune della finestra; ogni slot salva una voce
  per track viva all'ultimo frame (`history._track_entry`) e per struttura
  `on_latest_frame`.
- **Seed** (`load_track_seeds` + `_seed_matches` in entrambi i tracker): al
  primo frame di un run, track dell'archivio con timestamp strettamente
  precedente ed età ≤30 min, entro 20 km e 110 km/h, greedy 1-a-1 per
  distanza; crea un punto di archivio `frame_index=-1` (`continued_from_history=true`,
  `history_uid`, `history_slot`, `history_age_min`); se nel ciclo corrente
  resta una sola osservazione il seed viene rimosso in `finalize` (non si
  pubblica una track da 1 punto).
- **uid** (`_apply_uids`): associa ogni track nuova alla track più vicina
  (greedy nearest-first) dello slot precedente **con lo stesso `track_type`**
  entro `min(120, 20 + 3·dt_min)` km; `next_uid` avanza solo per le nuove
  identità; propaga `track_uid` alle strutture dello slot.
  **Sonda reale** (`TRACKING_AUDIT.json → uid_cross_run_probe`, chiamando la
  funzione vera su payload sintetici):

  | dt | distanza massima accettata | velocità implicita |
  | ---: | ---: | ---: |
  | 5 min | 35,0 km | **420,0 km/h** |
  | 10 min | 50,0 km | 300,0 km/h |
  | 15 min | 65,0 km | 260,0 km/h |
  | 30 min | 110,0 km | 220,0 km/h |
  | 60 min | 120,0 km | 120,0 km/h |

  La funzione non guarda area né intensità (sonda: area 5→5.000 km² e
  +45 dBZ → uid mantenuto) e non registra relazioni split/merge. È il legame
  usato dalla «Traccia 2h» del client (`u#uid`) e da `track_uid`: è un
  legame di prossimità, non un'identità fisica (G6).

### 4.4 Chiusura e non-osservazione indefinita

- `complete_cycles`: chiude le track non osservate sull'ultimo frame
  processato come `dead` (`death_kind="lost"`,
  `death_null_reason="run_ended_without_recent_observation"`); una track
  vista sull'ultimo frame resta `active` (fix D2 1.2.4.17);
- con `max_coast_frames=1` non esistono sopravvivenze oltre un frame di buco;
  ogni track non osservata su frame valido muore `dissipated` o `lost`;
- `tracking_publish` pubblica per layer `tracks_total`, `tracks_published`,
  `singletons_total/excluded`, `active_published`,
  `active_observed_on_latest`, `tracks_with_coasted_points`,
  `tracks_last_point_coasted`. Snapshot live: 10 track totali (inclusi 9
  singleton), 1 pubblicata, 0 attive.

### 4.5 Registro `severe_predictions.jsonl` (continuità dell'ID)

`severe_predictions.py::prediction_row` scrive una riga per record emesso con
`ts`, `cell_id` (= `record["cell_id"]` oppure `structure_id` se manca),
`lat`, `lon`, `soi`, `vil_density`, `mesh`, `ot`, `environment`, `version`,
più campi `v_cold_*` (1.3.0.93); rotazione 30 giorni su main, archivio
`predictions-archive` 365 giorni. **Non contiene** `track_id`, `track_uid`,
`lineage`, `motion_quality` né qualità. Audit della fotografia (31.317 righe,
`2026-11-30T02:07:35Z` → `2026-12-28T10:17:48Z`, 2.886 timestamp distinti):

- 20.815 id unici: 14.928 `CS-<ora>-stoNNN` (18.377 righe) e 5.887 legacy
  `<timestamp>-NNN` (12.940 righe); 0 id di altro formato; 0 righe corrotte;
- 3.844 id ripetuti (2.275 CS, 1.569 legacy), max 12 occorrenze;
- 0 coppie `(cell_id, ts)` duplicate; 2.540 timestamp con più di una riga
  (mediana 7 righe/timestamp, max 60);
- collisioni CS: **1.457 id** su 14.928 con salto consecutivo >50 km (1.614
  salti; esempi: `CS-2026-12-12T01-sto008` 1.411 km,
  `CS-2026-12-10T03-sto129` 1.407,7 km); durata massima dello stesso id
  6.849,1 min (4,76 giorni) — un id `CS-...` viene riusato ben oltre la
  propria ora perché la cancellazione/persistenza dipende dal run;
- metriche: SOI min 65 / p50 71 / p90 80 / max 94 / media 72,081; `mesh>0`
  2.574 righe; `ot=true` 27 righe; `environment` presente in 31.317/31.317.

---

## 5. Qualità del tracking (§8.4)

### 5.1 Cosa esiste nel motore (campi sparsi, non una classe)

| Campo | Dove | Valori | Parametri verificabili |
| :--- | :--- | :--- | :--- |
| `tracking_confidence` | `tracks.json`, `storm_tracks.json` | `full` / `low` / `insufficient` | n. osservazioni: ≥5 → full; 2–4 → low; <2 → insufficient |
| `motion_confidence` | solo `storm_tracks.json` | `low` / `medium` / `high` | n. oss., mean IoU (≥0.35/≥0.20), CV velocità (≤0.40), std heading (≤15°), ambiguità media (≤0.5), penalità merge/split |
| `tracking_ambiguity` | solo `storm_tracks.json` | `low` / `medium` / `high` | candidati concorrenti (≥2/≥3), densità celle 25 km (≥5/≥10), separazione costo (0.12/0.30), co-locazione merge/split ≤25 km |
| `score_confidence` | entrambi | `low` / `medium` / `high` | ≥5 frame e max dBZ ≥35 → high; ≥3 → medium |
| `motion_quality` | entrambi | `reliable` / `unreliable` | cella: fit usato + residuo <6 km + nessun jump; storm: mediana entro gate 200 e non rigettata |
| `velocity_valid`, `motion_status`, `motion_rejection_reason` | `storm_tracks.json` (e strutture) | bool + `valid/rejected/ambiguous_geometry/not_estimable` | gate 200 km/h, segmenti ambigui |
| `track_coherent`, `track_short_safe`, `track_coherence_reason` | `convective_structures.json` | bool / motivo | nessun segmento >110 km/h; <4 punti senza salti = short_safe |
| `ambiguous` (evento) | entrambi | bool | co-locazione ≤25 km con più candidati |
| `status`, `death_kind`, `birth_kind` | entrambi (live) | active/dead; dissipated/lost/merged_into/coasting_expired | ciclo di vita |

### 5.2 Proposta di classificazione a 5 classi (non implementata nel motore)

Regola deterministica, **solo campi pubblicati**, precedenza
`INSTABILE > INTERROTTA > INCERTA > BUONA > OTTIMA` (registrata in
`TRACKING_AUDIT.json → quality_proposal.rules` e codificata in
`tracking_audit.py::quality_proposal`):

- **INSTABILE** (identità/moto non affidabili): `track_coherent == false` se
  presente; `motion_status == "rejected"` o
  `motion_rejection_reason == "physical_speed_gate"`; `centroid_jump_points > 0`
  o almeno un punto con `centroid_jump == true`; almeno un segmento tra
  osservazioni consecutive con velocità > 110 km/h; `tracking_ambiguity == "high"`.
- **INTERROTTA** (osservazione interrotta, non fine fisica): `status == "dead"`
  con `death_kind` in `{lost, coasting_expired}`; ultimo punto coasted
  (`observed == false` / `position_source == "coasted"`); `status == "active"`
  con `last_point_observed == false`.
- **INCERTA**: `tracking_confidence` in `{low, insufficient}` o assente;
  `motion_quality` diverso da `reliable` o assente; per gli storm object
  `motion_confidence == "low"` o assente; `tracking_ambiguity == "medium"`.
- **BUONA**: nessun motivo precedente; `tracking_confidence == "full"` e
  `motion_quality == "reliable"` (e per gli storm object
  `motion_confidence ∈ {medium, high}`, `tracking_ambiguity` non medium/high).
- **OTTIMA**: BUONA + storm object con `motion_confidence == "high"`,
  `tracking_ambiguity == "low"`, `motion_status == "valid"`,
  `n_observed ≥ 5`. **Il layer cella non pubblica
  `motion_confidence`/`tracking_ambiguity`/`motion_status`: per costruzione
  non può raggiungere OTTIMA** con i campi attuali (gap G1).

**Distribuzione misurata della proposta** (NON un output del motore):

| Campione | n | OTTIMA | BUONA | INCERTA | INSTABILE | INTERROTTA |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixture 1446 — celle | 49 | 0 | 22 | 22 | 0 | 5 |
| Fixture 1446 — storm object | 15 | 8 | 2 | 4 | 0 | 1 |
| `phase17_sample` — storm (pre-1.9) | 45 | 0 | 0 | 10 | 35 | 0 |
| Live 2026-12-30T01:55Z — cella | 1 | 0 | 0 | 1 | 0 | 0 |
| Live 2026-12-30T01:55Z — storm | 1 | 0 | 0 | 1 | 0 | 0 |

Motivi più frequenti (dettaglio per campione in `TRACKING_AUDIT.json →
samples.*.quality_proposal.reason_counts`): fixture celle
`motion_quality_unreliable` 24, `tracking_confidence_low` 27,
`last_point_coasted` 5; fixture storm `tracking_confidence_low` 5,
`last_point_coasted` 1; `phase17_sample`: `motion_quality_missing` 45
(payload precedente al gate 1.9), `unstable:segment_gt_110_kmh` 35,
`unstable:tracking_ambiguity_high` 30, `tracking_ambiguity_medium` 15.

**Perché una proposta e non una modifica al motore.** Il disciplinare chiede
una classificazione basata su parametri verificabili, ma il significato delle
5 classi (in particolare INCERTA vs INSTABILE, INTERROTTA vs dissipata) è una
scelta di prodotto/scientifica non ancora validata su etichette: va
concordata. La distribuzione qui sopra è la misura che rende la proposta
verificabile e confrontabile. Stato §14: *IMPLEMENTATO MA NON VALIDATO*
(solo la specifica e l'audit; nessun campo nuovo nei payload).

---

## 6. Informazioni mostrate per cella (§8.5) — audit statico HTML

File: `mri-light-1.3.2.27.html` (5.403.226 B, 57.024 righe), blocco
`scCandidateRowEl` (riga struttura) e `cellsPopupHtml` / `cellsTrackShortText`
(layer celle). Misure da `TRACKING_AUDIT.json → client_static_audit`.

| Informazione §8.5 | Pannello Struttura convettiva (riga + dettaglio) | Layer Celle (popup/hover) |
| :--- | :--- | :--- |
| ID | sì (`Sistema #N` / `Cella #N`) | sì (`cella #N`) |
| Posizione | sì (lat/lon + provincia più vicina) | sì (marker sulla mappa) |
| Direzione | sì (`scMotionLine` → «Moto osservato: … verso …») | sì (`cellsMotionText`) |
| Velocità | sì | sì |
| Età del track | sì (durata, frame, percorso) | sì (`età X min`) |
| Ultima osservazione | **no** (mostra durata/frame/percorso e flag «non sull'ultimo frame») | sì (`last_observed_time`) |
| Intensità radar | **no** come valore (solo conteggio nuclei ≥35 dBZ) | sì (`max dBZ`) |
| Attività elettrica | sì (fulmini o AFA con pixel/area/raggio; «nessuna scarica») | **no** |
| Qualità del tracking per cella | **no** | **no** |

Qualità del tracking: l'HTML mostra **solo un aggregato globale** nei due
pannelli (`scTrackingStats` / `scTrackingConfidenceText`:
«Qualità del tracking: alta/media/bassa · N% delle track con moto affidabile ·
durata mediana X min», con fonte `tracking_metrics` oppure fallback dichiarato
da `tracks.json` o dalle strutture pubblicate; soglie derivate dichiarate
`pct_reliable >= 60` alta, `>= 35` media, altrimenti bassa).
`motion_confidence` e `tracking_ambiguity` hanno **0 occorrenze** nell'HTML;
`tracking_confidence` compare solo come campo globale (`p.tracking_confidence`
/ `tm.confidence`), non per track.

**Gap G2**: aggiungere in `scCandidateRowEl` e `cellsPopupHtml` i campi già
nei payload (`tracking_confidence`, `motion_confidence`, `tracking_ambiguity`,
`motion_quality` → proposta §5.2) e l'attività elettrica (`lightning_afa`)
anche nel layer celle; mostrare `max_dbz` e `last_observed_time` nella riga
struttura. HTML non modificato in questo intervento.

---

## 7. Traiettoria, cono cinematico ed ensemble (§8.6)

### 7.1 Fit e gate del cono (motore, `forecast.py`)

- `fit_motion(points)`: ultimi `_BASIS_MAX=8` punti osservati (punti coasted
  esclusi), rimozione outlier (`_OUTLIER_SPEED_KMH=50` km/h, MAD 2.5×,
  `_ENDPOINT_MIN_KEEP=5`), regressione lineare pesata (`_ALPHA=0.5` per step)
  separata lon/lat vs tempo se `≥ _FIT_MIN_POINTS=4`; `fit_used=true` solo se
  velocità in `_SPEED_RANGE_KMH=(1,110)` km/h; altrimenti fallback
  sull'ultimo segmento con clamp (`clamped=true`). Restituisce
  `velocity_kmh`, `direction_toward_deg`, `resid_std_km`, `cone0_km`,
  `basis_frames`, `n_outliers`, `fit_used`, `clamped`.
- `_motion_gate(track, fit)` — ordine deterministico:
  `fit_not_used` → `velocity_missing` → `motion_unreliable`
  (`motion_quality != reliable`): senza moto affidabile il blocco `forecast`
  è `null` con `forecast_null_reason` esplicito (`not_on_latest_frame`,
  `insufficient_points`, ecc.).
- `HORIZON_MIN=120`, `STEP_MIN=30`, `OFFSETS_MIN=(30, 60, 90, 120)`.
- Incertezza spaziale: con `outline` risolto dalla maschera della cella →
  `cone_shape="dilated_outline"` (banda dilated dalla maschera, semiasse
  `max(6, 15, cone0) + growth·t` con `_CONE_MIN_KM=6`,
  `_CONE_DEFAULT_KM=15`, `_CONE_GROWTH_KM_MIN=1` km/min, ×1.5 se
  `durata < _YOUNG_MINUTES=20`); altrimenti ellisse
  (`cone_shape="ellipse"`, base isotropa × `_CONE_CROSS_RATIO=0.6` sul
  traversale, 32 vertici). Ogni step porta `position`, `at` (ora UTC di
  arrivo), `cone_km`, `cone_km_along`, `cone_km_cross`, `cone_polygon`,
  `cone_area_km2`, `cone_vertices`, `max_dbz`/`mean_dbz`/`area_km2` proiettati
  con decadimento (non una previsione fisica).
- `confidence` del cono: `high` solo con `basis_frames ≥ 6`, nessun outlier,
  residuo <6 km, non giovane, `fit_used` e non clampato; `medium` con
  `basis_frames ≥ 4` e condizioni pulite; altrimenti `low`.
- **Dichiarazione di non-probabilità**: `probability_calibrated=false`,
  `probability_null_reason` esplicito in ogni blocco forecast; `outline`
  (contorno osservato) e `outline_null_reason` separati.

### 7.2 Ensemble di 24 traiettorie (motore, `nwp_motion.py`)

- `N_MEMBERS=200` traiettorie Monte Carlo, `MEMBERS_PUBLISHED=24` scelte ai
  quantili della densità di Mahalanobis (non 24 a caso);
  `ENSEMBLE_METHOD="mixture_hypotheses_members24"`;
  offset `(30, 60, 90, 120)` min; spread a 60 e 120 min
  (`SPREAD_OFFSETS_MIN`).
- Miscela di 5 ipotesi (`HYPOTHESIS_ORDER`): `observed` (moto osservato),
  `nwp_mean_0_6` (vento medio 0–6 km), `nwp_500`, `nwp_700`,
  `bunkers_rm` (Bunkers right-mover, euristico), con errori a 60 min
  **misurati** (`HYPOTHESIS_ERROR_KM_60`, km): observed 39,85 · nwp_mean_0_6
  39,77 · nwp_700 44,94 · nwp_500 49,42 · bunkers_rm 43,93; pesi inverso-varianza
  sul sottoinsieme fair (82 casi) usati nel bench: 0,2345 / 0,2355 / 0,1844 /
  0,1525 / 0,1930; `TRACKER_SIGMA_SPEED_KMH=28,9` e `TRACKER_SIGMA_DIR_DEG=23,52`
  (RMS misurato a 60 min); tetti e floor dichiarati (`SIGMA_SPEED_CAP_KMH=40`,
  `SIGMA_DIR_CAP_DEG=60`, floor 3 km/h e 4°, errore ipotesi floor 1 km,
  minimo 2 membri per ipotesi).
- Se il dataset NWP non è disponibile o stantio (>24 h) o distante >80 km:
  `nwp_motion=null` con motivo, l'ensemble ricade sulla sola ipotesi osservata
  (dichiarato in `ensemble_hypotheses`, `ensemble_basis`).
- Campi aggiuntivi: `nwp_motion`, `motion_blend`, `motion_weights`,
  `ensemble`, `ensemble_members` (24 percorsi × 5 punti), `ensemble_mean`,
  `ensemble_spread_km`, `ensemble_hypotheses`, `ensemble_member_hypothesis`,
  `ensemble_basis`, `ensemble_null_reason`.

### 7.3 Client: cosa disegna e come lo chiama

Gate di disegno (`scForecastUsable`, misurato: tutte le condizioni presenti):
`forecast.fit_used === true`, `clamped !== true`, `scTrackCoherent(c)`,
`scMotionReliable(c)` (motion_quality reliable + velocity numerica), e
direzione del fit entro **45°** dal moto osservato (`delta > 45` → nascosto);
in più la riga `scForecastLine` dichiara il motivo quando il cono non è
disponibile. Il cono è disegnato come densità delle 24 traiettorie
(`ensemble_members`) + linea media, oppure fallback `cone_polygon` se il run
è vecchio; etichette „+30/+60/+90 min · HH:MMZ” (ora UTC = radar_timestamp +
offset). `drawScForecast` omette il cono se due candidati sono in conflitto
(`scForecastConflict`).

Distinzione dei quattro elementi (tutti presenti nel client):

| Elemento | Funzione / etichetta |
| :--- | :--- |
| Traccia storica | «Traccia 2h» (`scAssembleTrails`, archivio rolling `radar-history`, chiave `u#uid`, spezzata se il passo non supera `scTrailStepOk`: limite `min(180, 30 + 5·dtMin)` km o 60 km senza timestamp) |
| Movimento attuale | «Moto osservato: N km/h verso …» (`scMotionLine`) + freccia 30 min |
| Proiezione futura | toggle «Forecast ≤2h», legenda «proiezione cinematica del track» (1 occorrenza), «cono forecast» |
| Incertezza | densità 24 traiettorie «non calibrata», colori `high`/`medium`/`low`, etichette; `probability_calibrated=false` |

**Gap G3 (testi)**: l'HTML chiama il cono «Forecast ≤2h» (4 occorrenze),
«cono forecast» (2), «cono di previsione» (1) e **non** usa mai
«estrapolazione» (0 occorrenze) né «previsione completa» (0); l'unica frase
«non è una previsione» (1 riga, 34593) appartiene al nowcast, non al cono.
La legenda dice «proiezione cinematica del track» e «non calibrata», ma non
c'è la frase esplicita che l'estrapolazione non è una previsione
dell'evoluzione temporalesca. Proposta: rinominare in «Estrapolazione
cinematica ≤2h» e aggiungere la frase in legenda/riga. HTML non modificato.

---

## 8. Output e contratti dati

- `data/radar/tracks.json`: `{generated_at, radar_timestamp, status, tracks[]}`
  dove ogni track ha `track_id`, `type: "cell"`, `status`, `events`,
  `lifecycle`, `n_frames`, `n_observed`, `n_coasted`, `singleton`,
  `last_observed_time`, `last_point_observed`, `last_point_coasted`,
  `birth_time`, `death_time`, `tracking_confidence`, `score_confidence`,
  `parent_ids`, `child_ids`, `lineage`, `continued_from_history`,
  `history_uid`, `history_slot`, `history_age_min`, `birth_kind`,
  `death_kind`, `growth`, `classification`, `organization_score`,
  `class_probs`, `velocity_kmh`, `raw_velocity_kmh`, `net_velocity_kmh`
  (storm), `median_segment_velocity_kmh` (storm), `velocity_valid`,
  `motion_quality`, `motion_null_reason`, `motion_status` (storm),
  `direction_toward_deg`, `direction_from_deg`, `distance_km`, `duration_min`,
  `duration_observed_min`, `area_growth_pct`, `intensity_delta_dbz`, `points[]`
  (`frame_index`, `timestamp_ms`, `lonlat`, `area_km2`, `max_dbz`, `mean_dbz`,
  `observed`, `position_source`, `centroid_jump`, `iou_to_prev`,
  `speed_to_prev_kmh`, `bearing_to_prev_deg`, `ambiguity`), `tracking_events`,
  `system_type`.
- `data/radar/storm_tracks.json`: stesse chiavi con `type: "storm_object"` e
  in più `motion_confidence`, `tracking_ambiguity`, `rejected_segments`,
  `total_segments`, `ambiguous_segments`, `mean_cell_count`, `max_cell_count`,
  `mean_iou_km`.
- `data/radar/convective_structures.json`: `structures[]` con
  `structure_id`, `track_id`, `track_type`, `merged_from`, `merged_cell`,
  `rotation_measurable: false`, `rotation_null_reason`, `track_coherent`,
  `track_short_safe`, `track_coherence_reason`, `motion_reliable`,
  `motion_null_reason`, `velocity`, `forecast` (+ `probability_calibrated:
  false`), `outline`, `motion`, `intensity`, `components`, `gates`,
  `confidence`, `system_type`; `engine.tracking_metrics`; `summary`; `hrd`;
  `taxonomy`; `v_cold`.
- `data/radar/latest.json`: `tracking_metrics` (aggregato + `cell` +
  `storm_object` + `combined`), `lifecycle_stats`, `tracking_publish`,
  `track_system_type`, `births_latest_frame`, `warnings`.
- `data/state/severe_predictions.jsonl`: registro piatto di strutture (v.
  §4.5), senza campi di identità persistente.
- `radar-history` (branch dati, non in questo snapshot): 25 slot da 5 min con
  `tracks[]` (uid) e `structures[]` (track_uid); `predictions-archive`
  (branch cache): archivio 365 giorni delle stesse righe.

Additività: `tracking_events`, `lifecycle`, `birth_kind`/`death_kind`,
`system_type`, `forecast.ensemble_*` sono blocchi aggiuntivi; i campi storici
(`status`, `events`, `points`, `motion_quality`, …) restano.

---

## 9. Gap e proposte (mappatura completa)

| ID | Area | Gap misurato | Proposta | Gravità |
| :--- | :--- | :--- | :--- | :--- |
| G1 | 8.4 qualità | 0 occorrenze di OTTIMA/BUONA/INCERTA/INSTABILE/INTERROTTA nel motore e nell'HTML; campi di qualità sparsi e asimmetrici fra i due layer | Adottare la regola §5.2 come funzione derivata (`quality_class` + `quality_basis`) in `tracks.json`/`storm_tracks.json`; esporre `motion_confidence`/`tracking_ambiguity`/`motion_status` anche nel layer cella | alta |
| G2 | 8.5 informazioni | qualità per cella assente in entrambi i pannelli; attività elettrica assente nel popup celle; valore dBZ e ora ultima osservazione assenti nella riga struttura | Mostrare i campi già presenti nei payload in `scCandidateRowEl` e `cellsPopupHtml` (v. §6) | media |
| G3 | 8.6 traiettoria | etichette «Forecast ≤2h»/«cono di previsione», 0 occorrenze di «estrapolazione»/«previsione completa», frase «non è una previsione» solo nel nowcast | Rinominare «Estrapolazione cinematica ≤2h» e aggiungere in legenda/riga la frase esplicita di non-previsione e non-probabilità | media |
| G4 | 8.2 split/merge | riferimenti `child_ids`/`parent_ids` verso track non pubblicate (celle 3, storm 1+2 nei fixture reali) | Filtrare i riferimenti alle sole track pubblicate o pubblicare `lineage_external_refs` con motivo | media |
| G5 | 8.2 split/merge | relazioni solo intra-run e a singolo frame; archivio rolling senza relazioni; `track_id` locale al run | Persistere `uid` e campi di relazione (`parent_uids`/`child_uids`) negli slot e nei record pubblicati | alta |
| G6 | 8.3 continuità | `history._apply_uids`: soglia 35 km/5 min = 420 km/h (fino a 120 km/60 min), nessuna guardia area/intensità, nessuna relazione (sonda reale) | Allineare al gate 110 km/h con guardia area/dBZ analoga a `_REID_*` e test, oppure dichiarare l'uid come legame di prossimità per la scia | alta |
| G7 | continuità ID / registro | `structure_id` non stabile: 1.457/14.928 id CS con salto >50 km (max 1.411 km); registro senza `track_id`/`track_uid`/`lineage`/qualità | Aggiungere identità e lineage al registro e un id stabile di sistema; mantenere il formato legacy per retrocompatibilità | alta |
| G8 | validazione | nessuna verità di riferimento per il tracking (né dataset di track etichettati né archivio frame completo su main) | Costruire archivio frame + track di riferimento e metriche oggettive dichiarate (MOTA/IDF1 o equivalente); nel frattempo metriche proxy e campioni congelati | alta |

Stato §14 (soli stati ammessi) in `TRACKING_AUDIT.json →
validation_status_14` (14 righe): identificazione, split/merge intra-run,
continuità intra-run e validazione misurata **COMPLETATO E VERIFICATO**;
pubblicazione relazioni, continuità cross-run, informazioni §8.5, traiettoria
e sintesi **PARZIALMENTE IMPLEMENTATO**; persistenza cross-run, qualità 5
classi e disclaimer esplicito **NON IMPLEMENTATO**; proposta qualità
**IMPLEMENTATO MA NON VALIDATO**; validazione con ground truth **BLOCCATO DA
DATI MANCANTI**.

---

## 10. Riproduzione

```bash
python -m scripts.quality.tracking_audit --out docs/TRACKING_AUDIT.json
python -m pytest scripts/tests/test_tracking_audit.py -q --capture=sys
python -m pytest scripts/tests/radar_engine -q -m "not slow"   # test motore esistenti
```

Opzioni: `--root` (radice repo), `--html` (HTML attivo, default `APP_FILE` di
`VERSION`), `--out`. Due esecuzioni sugli stessi file producono byte
identici (`TRACKING_AUDIT.json`: 75.836 B, sha256
`8fc4d5d811f0084e7cccf574a6b23c1c36a3666b41657198e0a5385143876929`).

---

## 11. Limiti di questo documento

- È una fotografia: i file live (`data/radar/*.json`, `severe_predictions.jsonl`)
  cambiano a ogni run; `generated_from.inputs` registra sha256 e byte.
- Il campione `phase17_sample` (2026-07-11) è un payload **precedente** al gate
  cinematico 1.9 (`motion_quality` assente, velocità non validate): i suoi
  numeri descrivono l'evoluzione storica, non il motore attuale.
- La sonda `history._apply_uids` usa payload sintetici: misura la regola
  reale ma non l'archivio `radar-history` (non presente nello snapshot).
- La classificazione a 5 classi è una **proposta** derivata da campi
  pubblicati, non validata su etichette e non ancora un campo del motore.
- L'audit statico HTML verifica la presenza/assenza di codice e testi nel
  file attivo, non esegue il rendering in browser (nessun nuovo test
  headless in questo intervento).
- Non sono stati modificati motore, HTML, `VERSION`, `sw.js`, workflow,
  `data/**`, `TODO_1.3.md`.
