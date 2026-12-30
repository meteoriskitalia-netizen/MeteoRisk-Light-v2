# Validazione del tracking temporalesco: misure disponibili, risultati e dati mancanti

**Intervento 8** del *Disciplinare tecnico-scientifico degli interventi
prioritari* (§0, **§8 Miglioramento del tracking temporalesco**, §13 priorità
alta n. 7, §14–§16). «MeteoRisk Italia Next» = **MeteoRisk Light**.

**Snapshot**: `main` `11e7f3ef487742df8b5b2850b5ef2c20d4e18a0b`
(2026-12-30T02:07:01Z), client **1.3.2.27** (BUILD 290). Fotografia live:
`tracks.json`/`storm_tracks.json` generati `2026-12-30T02:06:37Z`,
`radar_timestamp` `2026-12-30T01:55:00Z`.

**Fonte di ogni numero**: `docs/TRACKING_AUDIT.json` (schema
`meteorisk.tracking_audit/1`, 75.836 B, sha256
`8fc4d5d811f0084e7cccf574a6b23c1c36a3666b41657198e0a5385143876929`), prodotto
da `scripts/quality/tracking_audit.py` e verificato da
`scripts/tests/test_tracking_audit.py` (18 test). Le metriche del §7 sono
lette dai file `data/validation/*.json` già archiviati (non ricalcolate).
Nessun valore è stimato o inventato.

> **In una riga.** Con i dati attuali si possono misurare *proprietà
> interne* del tracker (durate, split/merge, riferimenti orfani, salti,
> stabilità del moto, coerenza ID, gate) su campioni reali congelati e su
> riepiloghi storici; **non** si può misurare l'accuratezza rispetto a una
> verità di riferimento (track/celle corrette, falsi track veri, skill del
> cono fuori campione) perché nel repository non esiste alcun dataset di
> track di riferimento né un archivio dei frame radar su `main`.

---

## 1. Metodo

### 1.1 Cosa misura l'audit

1. **Progettazione reale**: costanti estratte via AST da `config.py`,
   `tracking.py`, `kinematics.py`, `forecast.py`, `history.py`,
   `nwp_motion.py`, `output.py`, più 48 funzioni e 16 metodi verificati
   presenti (48/48, 16/16) e 41/41 frammenti di sorgente chiave.
2. **Sonda comportamentale**: chiamata diretta della funzione reale
   `history._apply_uids` con payload sintetici per misurare la soglia
   cross-run e verificare split/merge/area/type.
3. **Campioni reali congelati**:
   - `scripts/tests/fixtures/real_1446_tracks.json` (49 track cella) e
     `real_1446_storm_tracks.json` (15 storm track): output reale di replay
     del 2026-11-21T14:46:06Z (radar 14:35Z);
   - `data/validation/phase17_sample/storm_tracks.json` (45 storm track,
     radar 2026-07-11T19:35Z; payload **precedente** al gate 1.9: dichiarato);
   - snapshot live `data/radar/tracks.json` + `storm_tracks.json` +
     `convective_structures.json` + `latest.json`;
   - registro `data/state/severe_predictions.jsonl` (30 giorni, 31.317 righe).
4. **Riepiloghi di validazione archiviati** in `data/validation/`:
   `motion_summary.json` (Fase 1.9), `extended_summary.json` (Fase 1.8),
   `motion_mixture_bench.json` (bench delle ipotesi di moto),
   `phase17_validation.json` (confronto cella vs storm object).

### 1.2 Definizioni delle metriche proxy (non verità di riferimento)

- **durata**: `duration_min` (span del record, include eventuale punto
  stimato) e `duration_observed_min` (solo osservati);
- **split/merge**: `lineage == split|merge`, `parent_ids`, `child_ids`,
  eventi `lineage_*`; `lifecycle_stats.merges/splits` = somma
  `len(parent_ids)` sui figli (relazioni); `tracking_metrics.lineage_*` =
  track con quel `lineage`;
- **riferimento orfano**: `parent_id`/`child_id` che non compare tra i
  `track_id` del file pubblicato;
- **salto**: segmento tra due osservazioni consecutive con velocità
  implicita > 110 km/h non marcato `centroid_jump`; i `centroid_jump_segments`
  sono contati a parte;
- **moto affidabile (proxy)**: `motion_quality == "reliable"` (cella: fit
  usato + residuo <6 km; storm: mediana robusta entro gate 200 km/h);
- **coerenza del moto**: distribuzione di `velocity_kmh`, `raw_velocity_kmh`,
  `median_segment_velocity_kmh`, `motion_confidence`, `tracking_ambiguity`,
  `motion_status`;
- **ID switch (proxy)**: `id_switch_jumps` (salti >110 km/h non
  `centroid_jump`) + `id_switch_reids` (track nata entro 15 min/20 km da una
  morta senza legame di lineage), su `n_tracks`;
- **collisione ID nel registro**: stesso `cell_id` in righe consecutive con
  distanza > 50 km (sistemi diversi che riusano `CS-...`).

Nessuna di queste metriche misura "quanto il track è giusto": misurano
coerenza interna e stabilità.

---

## 2. Snapshot live 2026-12-30T01:55Z (notte, attività convettiva assente)

File `tracks.json`: 1 track cella; `storm_tracks.json`: 1 storm track;
`convective_structures.json`: 0 strutture (`rotation_measurable=false`,
`rotation_null_reason="no_radial_velocity_in_dpc_2d_mosaic"`).

- `tracking_metrics` combined: `n_tracks=2`, `n_active_tracks=0`,
  `n_reliable=1`, `pct_reliable=50.0`, `id_switch_rate=0.0`,
  `lineage_split=0`, `lineage_merge=0`, `lineage_continuation=2`,
  `lineage_links=0`, `continuity_rejections=6`
  (`continuity_rejections_basis="final_associations_after_hungarian_v2"`),
  `kept_by_overlap=0`, `reids_stitched=2`, `coasted_points=0`,
  `coasting_null_reasons={"insufficient_observed_points": 10}`,
  `median_duration_min=null`, `median_duration_current_min=null`.
- Per layer (`cell` e `storm_object`): 1 track pubblicata, 9 singleton
  esclusi su 10 track totali (`tracking_publish`), 1 re-ID cucito, 3
  `continuity_rejections`, 0 coasted.
- `lifecycle_stats` (per layer, track totali incl. singleton: 10): nascite
  `first_observation=5`, `after_reject=3`, `split_child=0`, `merge_result=0`
  (8 nascite fisiche); morti `lost=6`, `dissipated=3`, `merged_into=0`,
  `coasting_expired=0`; `merges=0`, `splits=0`, `reid_stitches=1`;
  `median_lifetime_min=null` con
  `median_lifetime_null_reason="no_nontruncated_track_with_two_observed_points"`
  (0 campioni non troncati; 2 troncati dalla storia).
- Track cella (dead, `dissipated`): 2 osservazioni, durata 15 min,
  `motion_quality="unreliable"` (`fallback`), `tracking_confidence="low"`,
  `velocity_kmh=null`; segmento massimo 73,0 km/h.
- Track storm (`dissipated`): 2 osservazioni, durata 15 min,
  `motion_quality="reliable"`, `motion_confidence="low"`,
  `tracking_ambiguity="low"`, `tracking_status="valid"`, `velocity_kmh=48,4`,
  `tracking_confidence="low"`.
- Proposta qualità: 1 INCERTA per layer (motivi:
  `tracking_confidence_low`, `motion_confidence_low` per lo storm;
  `motion_quality_unreliable` per la cella).

**Limite del campione**: 2 track. Serve come verifica di coerenza dei
contratti live, non come misura statistica.

---

## 3. Replay reale 2026-11-21T14:46Z (fixture `real_1446`, motore attuale)

### 3.1 Layer cella — 49 track (`real_1446_tracks.json`)

- Stati: 28 active / 21 dead. `lineage`: 45 continuation, **2 merge, 2
  split**; `parent_ids` 4, `child_ids` 7; eventi `lineage_merge` 5,
  `lineage_split` 3, `ambiguous` 12, `birth` 29, `death` 21,
  `continued_from_history` 20.
- **Riferimenti orfani**: 3 `child_ids` verso track non pubblicate
  (`[3→45]`, `[41→63]`, `[52→74]`); 0 `parent_ids` orfani; 0 asimmetrie
  genitore↔figlio.
- `motion_quality`: 25 `reliable` (source `weighted_fit`) / 24 `unreliable`
  (`fallback`); 24 motivi `motion_quality_unreliable` (24/49 = 49,0%);
  `tracking_confidence`: 22 `full`, 27 `low`; `motion_confidence` e
  `tracking_ambiguity`: **assenti nel layer cella** (49/49 null).
- Durata: n=49, min 5, **p50 15**, p90 30, max 30, media 16,53 min
  (`duration_observed_min` p50 15, media 16,02).
- Frame: p50 3, max 6. Punti: 185 osservati, 6 coasted (3,1% dei 191 punti
  osservati+stimati), 136 segmenti.
- Salti: **0** segmenti >110 km/h, 0 `centroid_jump`; velocità massima di
  segmento 106,8 km/h.
- Velocità pubblicate: n=25, min 18,8, p50 43,8, p90 59,28, max 75,7,
  media 41,05 km/h.
- Proposta qualità: OTTIMA 0, BUONA 22, INCERTA 22, INSTABILE 0, INTERROTTA 5
  (ultimo punto coasted).

### 3.2 Layer storm object — 15 track (`real_1446_storm_tracks.json`)

- Stati: 9 active / 6 dead. `lineage`: 14 continuation, **1 merge, 0 split**;
  `parent_ids` 1, `child_ids` 2; eventi `lineage_merge` 3, `birth` 4,
  `death` 6, `continued_from_history` 11, `ambiguous` 0.
- **Riferimenti orfani**: 1 `parent_id` (26→21) e 2 `child_ids` (1→25,
  18→21) verso track non pubblicate; 0 asimmetrie.
- `motion_quality`: 15/15 `reliable`; `motion_confidence`: 15 `high`;
  `tracking_ambiguity`: 15 `low`; `motion_status`: 15 `valid`;
  `velocity_valid`: 15 `true`; `tracking_confidence`: 10 `full`, 5 `low`.
- Durata: n=15, min 5, **p50 25**, p90 30, max 30, media 21,67 min
  (`duration_observed_min` media 21,33).
- Punti: 66 osservati, 1 coasted, 51 segmenti. Salti >110: **0**; massimo
  72,6 km/h.
- Velocità: n=15, min 10,6, p50 29,4, p90 41,6, max 44,7, media 29,37 km/h.
- Proposta qualità: OTTIMA 8, BUONA 2, INCERTA 4, INSTABILE 0, INTERROTTA 1.

**Lettura.** Nel replay con il motore attuale non ci sono salti di centroide
(soglia massima di segmento 106,8 km/h, sotto il gate 110), il 100% degli
storm object ha moto `reliable`, il 51,0% delle celle è `reliable`. I
riferimenti orfani (3 celle, 3 storm) sono il difetto di pubblicazione
misurato (G4). La durata mediana di 15 min (celle) e 25 min (storm) è
influenzata dalla finestra del replay (max 30 min = 6 frame da 5 min).

---

## 4. Archivio 2026-07-11 (`phase17_sample/storm_tracks.json`) — payload pre-1.9

45 storm track, tutte `dead`, `generated_at` 2026-09-08T23:17:12Z (payload
precedente al gate 1.9: **nessun** `motion_quality`, `velocity_kmh` non
validata):

- durata: min 5, **p50 80**, p90 155, max 155, media 85,56 min; frame p50
  17, max 32;
- `tracking_confidence`: 42 full, 3 low; `motion_confidence`: 32 medium, 12
  high, 1 low; `tracking_ambiguity`: 30 high, 15 medium (0 low);
- **119 segmenti >110 km/h** su 815 punti osservati (770 segmenti); velocità
  massima di segmento **10.222,9 km/h**; `velocity_kmh` p50 261,3, p90
  897,7, max 4.443,2 km/h;
- eventi: `birth` 45, `death` 29, `ambiguous` 11; nessun campo lineage;
- proposta qualità (campi mancanti inclusi): INSTABILE 35, INCERTA 10,
  BUONA 0, OTTIMA 0, INTERROTTA 0 (`motion_quality_missing` 45,
  `segment_gt_110_kmh` 35, `tracking_ambiguity_high` 30,
  `tracking_ambiguity_medium` 15, `tracking_confidence_low` 3,
  `motion_confidence_low` 1).

**Lettura.** È la prova storica del difetto che ha motivato la Fase 1.9
(gate 200 km/h e mediana robusta): 35/45 track hanno almeno un segmento
oltre 110 km/h e la velocità massima supera 10.000 km/h. **Non** è una misura
del motore attuale: va citata solo come confronto storico con il payload
archiviato.

---

## 5. Registro `severe_predictions.jsonl` (30 giorni)

Fotografia: 31.317 righe, 0 righe corrotte, dal `2026-11-30T02:07:35Z` al
`2026-12-28T10:17:48Z`; 2.886 timestamp distinti (mediana 7 righe per
timestamp, max 60); `soi` min 65, p50 71, p90 80, max 94, media 72,081;
`mesh > 0` in 2.574 righe; `ot=true` in 27; `environment` presente in
31.317/31.317.

Identità (misura della continuità ID):

| Voce | Valore |
| :--- | ---: |
| id unici | 20.815 |
| id `CS-<ora>-stoNNN` (unici / righe) | 14.928 / 18.377 |
| id legacy `<timestamp>-NNN` (unici / righe) | 5.887 / 12.940 |
| id ripetuti (CS / legacy) | 2.275 / 1.569 |
| max occorrenze di un id | 12 |
| coppie `(cell_id, ts)` duplicate | 0 |
| timestamp con più di una riga | 2.540 |
| **id CS con salto consecutivo >50 km** | **1.457 / 14.928** |
| salti >50 km totali | 1.614 |
| durata massima dello stesso id CS | 6.849,1 min (4,76 giorni) |
| campi di identità/lineage/qualità nei record | **nessuno** (`track_id`, `track_uid`, `lineage`, `parent_ids`, `child_ids`, `motion_quality` assenti) |

Esempi di collisione: `CS-2026-12-12T01-sto008` tra due righe a 1.411,0 km
(01:39:28Z → 03:09:35Z), `CS-2026-12-10T03-sto129` 1.407,7 km,
`CS-2026-12-09T00-sto019` 1.398,9 km. Causa: `structure_id` =
`CS-<ora ultima osservazione>-<tipo><track_id>` dove `track_id` è locale al
run e riparte da 1; due run nella stessa ora riusano lo stesso id per
sistemi diversi. Il registro è utilizzabile per statistiche di strutture
(SOI/MESH/OT) ma **non** per seguire un track nel tempo (G7).

---

## 6. Sintesi delle validazioni già archiviate (`data/validation/`)

### 6.1 `motion_summary.json` — Fase 1.9, gate 200 km/h (21 casi, 542 track lunghe)

Calibrazione del gate sulla mediana robusta (casi reali):

| Gate (km/h) | n track | quota valida | status valid / rejected / ambiguous_geometry |
| ---: | ---: | ---: | :--- |
| nessuno | 542 | 1,000 | 457 / 0 / 85 |
| 100 | 542 | 0,7417 | 339 / 140 / 63 |
| 150 | 542 | 0,8192 | 368 / 98 / 76 |
| **200** | **542** | **0,8376** | **373 / 88 / 81** |
| 250 | 542 | 0,8450 | 376 / 84 / 82 |
| 300 | 542 | 0,8579 | 381 / 77 / 84 |

Prima/dopo il gate 200 (stessi 21 casi, 5.315 segmenti totali):

- valid_velocity_fraction **0,8376** (rejected 0,1624); segmenti rifiutati
  885/5.315 = 16,65%; segmenti ambigui 223;
- velocità validata (n=454): media 50,5, p50 40,0, p90 105,3, p95 127,5,
  **p99 171,4**, max **189,5** km/h; prima del gate (raw path, n=542): media
  824,7, p50 265,5, p95 3.385,4, p99 6.166,3, max **12.265,9** km/h;
- continuità **0,5853** e birth rate 0,1157 **invariati** prima/dopo (il gate
  di validazione non tocca il matching: `max_storm_speed_kmh` resta 110);
- `motion_confidence`: 153 low, 270 medium, 119 high (`mc_high_frac` 0,2196);
  `organization_score` mediana 47,0;
- `recommended_gate_kmh = 200`.

Caveat: 21 casi, generati 2026-09-09; campione singolo, non climatologia;
la scelta del gate 200 è documentata in `motion_summary.json` e nella
config, non è una validazione su etichette severe.

### 6.2 `extended_summary.json` — 25 casi, 434 frame (2026-09-09)

- copertura: 25 casi = 21 convettivi + 4 QUIET; regioni viste ALPS/PREALPS,
  CENTRAL, NORD, SUD Italia; **mancano** COASTAL/MARITIME e le stagioni
  PRIMAVERA/INVERNO (viste: AUTUMN, SUMMER);
- aggregato: `cells_per_frame_median=21,0`, `objects_per_frame_median=15,0`,
  `org_score_median=47,0`, `motion_confidence_high_frac=0,277`,
  `ambiguity_high_frac=0,144`, **continuità 0,585**, **birth_rate 0,116**;
- analisi dei fallimenti (n. casi): `MOTION_INSTABILITY=20`,
  `EDGE_OF_WINDOW=15`, `UNKNOWN=1`, tutti gli altri 0 (nessuna
  `SEGMENTATION_FAILURE`, `TRACKING_FRAGMENTATION`,
  `OVER_AGGREGATION`, `UNDER_AGGREGATION`, `DATA_QUALITY`);
- 4 casi QUIET: 3 con 0 celle (5, 16, 16 frame) e 1 (`QUIET20260906`, 16
  frame) con 4 celle, 4 storm object, 2 track e `false_high_org=0`; in
  nessuno dei 4 `false_high_org > 0`.

### 6.3 `motion_mixture_bench.json` — 165 casi a 60 min, 82 fair (2026-11-11)

- target 60 min (tolleranza 6 min), min 4 punti di base, gap massimo 15 min;
  casi 60 min = **165**; sottoinsieme **fair = 82** (tutte e 5 le ipotesi
  calcolabili, unico confronto lecito);
- errori a 60 min sul fair subset (RMS km / mean / p50 / p90): osservato
  39,85 / 28,37 / 16,36 / 57,73; NWP medio 0–6 km 39,77 / 32,02 / 28,18 /
  53,96; NWP 500 49,42 / 37,86 / 28,05 / 72,82; NWP 700 44,94 / 34,63 /
  28,06 / 64,51; Bunkers RM 43,93 / 40,07 / 36,26 / 56,76;
- mistura (82 casi): RMS **38,88**, media 29,28, p50 24,28, p90 50,77 km;
  pesi: observed 0,2345, nwp_mean_0_6 0,2355, nwp_700 0,1844, bunkers_rm
  0,1930, nwp_500 0,1525; miglior singola = nwp_mean_0_6 (39,773 km);
- sul campione completo 165 casi l'osservato da solo ha RMS 35,26 km, ma solo
  82 casi hanno tutte le ipotesi: confronto lecito solo sugli 82.
- Caveat: bench interno su 25 unità/serie (non indipendente), non
  climatologia, non una verifica operativa; gli stessi errori alimentano i
  pesi/7 sigma usati da `nwp_motion.py`.

### 6.4 `phase17_validation.json` — 3 casi, confronto cella vs storm object

| Caso | Tipo | Frame | Track cella | Track storm | ID-switch rate cella → storm | Continuità cella → storm | Durata media cella → storm (min) |
| :--- | :--- | ---: | ---: | ---: | :--- | :--- | :--- |
| SIT20260711 | ORGANIZED_MULTICELL | 13 | 65 (693 celle) | 39 (376 oggetti) | 0,3612 → **0,0422** | 0,818 → 0,740 | 48,2 → 43,1 |
| SIT20260908 | ORDINARY_CONVECTION | 13 | 30 (241 celle) | 16 (146 oggetti) | 0,3717 → **0,0082** | 0,605 → 0,683 | 34,3 → 39,4 |
| QUIET20260823 | UNKNOWN | 5 | 0 | 0 | 0,0 → 0,0 | 0,0 | 0,0 |

Criteri di successo dichiarati (booleani): SIT20260711 `c1_reduced_fragmentation=false`,
`c2_motion_stability=false`, `c3_confidence_dynamic=true`; SIT20260908
`c1=true`, `c2=false`, `c3=true`. Gli storm object riducono drasticamente
gli ID-switch proxy (-0,319 e -0,363) ma la stabilità del moto non è
migliorata in entrambi i casi (motion_error_deg 66,17→64,20 e 48,40→50,87).

---

## 7. Proposta di qualità: distribuzione misurata

Regola in `docs/TRACKING_ENGINE.md` §5.2 (precedenza INSTABILE > INTERROTTA >
INCERTA > BUONA > OTTIMA, solo campi pubblicati; **proposta**, non campo del
motore):

| Campione | n | OTTIMA | BUONA | INCERTA | INSTABILE | INTERROTTA |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixture 1446 — celle | 49 | 0 | 22 | 22 | 0 | 5 |
| Fixture 1446 — storm | 15 | 8 | 2 | 4 | 0 | 1 |
| `phase17_sample` (pre-1.9) | 45 | 0 | 0 | 10 | 35 | 0 |
| Live — cella | 1 | 0 | 0 | 1 | 0 | 0 |
| Live — storm | 1 | 0 | 0 | 1 | 0 | 0 |

La distribuzione mostra due cose verificabili: (a) il layer cella non può
raggiungere OTTIMA perché mancano `motion_confidence`/`tracking_ambiguity`/
`motion_status`; (b) sul replay reale 2026-11-21 la maggior parte delle
celle è INCERTA (moto non affidabile o confidenza low) mentre gli storm
object sono per metà OTTIMA. La regola non è validata su etichette: è una
proposta con una distribuzione misurabile.

---

## 8. Cosa NON è misurabile (o NON è dimostrato) con i dati attuali

1. **Accuratezza del tracking rispetto a una verità di riferimento**: non
   esistono track/celle di riferimento etichettati. Non sono calcolabili
   POD/FAR/CSI di tracking, MOTA, IDF1, HOTA né tassi di frammentazione
   "veri". Le uniche metriche sono proxy interne (ID-switch, continuità,
   durata, salti).
2. **Falsi track**: un oggetto rilevato senza eco corrispondente non è
   distinguibile da una cella reale debole/stratiforme senza etichette; i
   casi QUIET (4 sui 25 archiviati) misurano solo l'assenza di celle attese
   in 3 casi su 4 (il quarto ha 4 celle, 2 track, `false_high_org=0`).
3. **Correttezza di split/merge**: le relazioni sono definite da una regola
   geometrica (IoU dischi >0.2); non esiste un'etichetta indipendente di
   "vera fusione/divisione" per misurarne precisione/recall.
4. **Skill del cono/ensemble fuori campione**: il bench delle ipotesi (82
   casi fair) e il gate 200 (21 casi) sono archivi chiusi, non un test
   out-of-sample su stagioni successive; il cono non ha una verifica
   oggettiva per-evento (nessuna metrica Brier/coverage validata; la
   probabilità è dichiarata non calibrata).
5. **Calibrazione delle soglie su etichette**: 110 km/h, 200 km/h, IoU 0.2,
   20 km/15 min, area 8x, ΔdBZ 15 sono scelte ingegneristiche/documentate,
   non tarate su un dataset etichettato.
6. **Comportamento dell'archivio rolling reale**: la sonda misura la regola
   di `_apply_uids` su payload sintetici; l'archivio `radar-history` non è
   nello snapshot (branch dati) né c'è una serie storica congelata su main.
7. **Qualità del layer celle**: `motion_confidence`, `tracking_ambiguity`,
   `motion_status`, `track_coherent` non sono pubblicati per il layer cella
   in `tracks.json`; la proposta qualità per le celle si basa solo su
   `tracking_confidence`, `motion_quality` e salti calcolati dai punti.

---

## 9. Cosa serve per una validazione vera

1. **Archivio frame radar congelato e riproducibile**: una serie continua di
   frame VMI (e CAPPI/IR dove serve) con timestamp, su N giornate e più
   stagioni/regioni (oggi la copertura archiviata è 25 casi, mancano
   primavera/inverno e zone costiere) — i frame esistono sui branch dati /
   `radar-history`, ma non c'è un pacchetto congelato su main con hash.
2. **Track di riferimento**: annotazione indipendente (manuale, o Doppler/
   echo-top dove disponibile, con doppio annotatore e accordo misurato) delle
   celle/track e delle relazioni split/merge. Senza questo, nessuna metrica di
   accuratezza è calcolabile.
3. **Metriche oggettive dichiarate**: MOTA/IDF1/HOTA (o CLEAR MOT adattato)
   per l'associazione; precisione/recall delle relazioni split/merge;
   object-based POD/FAR/CSI per il cono a 60/90/120 min; reliability diagram
   per probabilità solo dopo calibrazione.
4. **Protocollo temporale e numerosità**: split temporale train/validation
   (mai casuale), numerosità minima dichiarata (vedi `docs/VALIDAZIONE_SEVERO.md`
   e `power_analysis.py`); oggi il campione più grande è 49 celle / 15 storm
   su 30 minuti e 45 storm in un unico archivio.
5. **Identità persistente loggata**: `track_id` + `uid` rolling + lineage +
   qualità nei file pubblicati e nel registro `severe_predictions.jsonl`
   (oggi il registro non ha identità e `structure_id` collude: 1.457 id con
   salto >50 km).
6. **Gate cross-run coerente**: allineare `_apply_uids` al gate fisico
   (110 km/h) o dichiararlo esplicitamente come legame di prossimità, con
   test; oggi accetta 35 km in 5 min (420 km/h).
7. **Test di regressione sui campioni congelati**: i fixture `real_1446`
   (49+15 track) e `phase17_sample` (45 track) più `TRACKING_AUDIT.json`
   possono essere usati come baseline riproducibile per ogni futura modifica
   al tracker.

---

## 10. Riproduzione e verifica

```bash
python -m scripts.quality.tracking_audit --out docs/TRACKING_AUDIT.json
python -m pytest scripts/tests/test_tracking_audit.py -q --capture=sys
```

Risultati attesi (misurati): `TRACKING_AUDIT.json` 75.836 B, sha256
`8fc4d5d811f0084e7cccf574a6b23c1c36a3666b41657198e0a5385143876929`,
schema `meteorisk.tracking_audit/1`; `pytest`: **18 passed**. Due esecuzioni
sugli stessi file producono byte identici (`test_determinism`).

---

## 11. Limiti

- I campioni live e il registro cambiano a ogni run: valgono per gli sha256
  registrati in `TRACKING_AUDIT.json → generated_from.inputs`.
- Il campione `phase17_sample` è pre-1.9: non misura il motore attuale.
- Il bench del moto e il gate 200 sono archivi di settembre/novembre 2026,
  non ri-misurati qui.
- La proposta qualità è derivata, non validata e non è un campo del motore.
- Nessuna modifica a motore, HTML, `VERSION`, `sw.js`, workflow, `data/**`,
  `TODO_1.3.md`.
