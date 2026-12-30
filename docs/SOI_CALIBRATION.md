# Calibrazione SOI (Structural Organization Index) — Intervento 5, sezione 3.1

**Data:** 2026-12-30.
**Mandato:** quinto intervento prioritario del *Disciplinare tecnico-scientifico
degli interventi prioritari* — §0 (vincoli), §3.1 (SOI: componenti, pesi,
interpretazione, risultato), §13, §14–§16. «MeteoRisk Italia Next» = MeteoRisk
Light (questo repo).
**Snapshot valutato:** `main` **`42ad581f476228ac96b950c8838ef235e1bd4281`**
(2026-12-30T00:15:56Z, tree `6b4c8ed7789bb669d846dcc58108b04e57f082fa`, 1.351
file; tarball 55.270.451 B, sha256 `53c0cbdc96c0689b...`).
**Documento macchina-leggibile di supporto:** `docs/SOI_MESH_AUDIT.json`
(schema `meteorisk.soi_mesh_audit/1`, 35.720 B, sha256
`a061196bd4025b6086a0583b249f776d5a5d173dbebb8d64ddb90f6ef1f990ce`,
generato da `scripts/quality/soi_mesh_audit.py`; due esecuzioni sugli stessi
input danno byte identici).
**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, workflow, `data/**`,
`TODO_1.3.md`. **Pesi non calibrati** (dati insufficienti, misurato sotto).
**Una sola correzione di codice:** in `scripts/radar_engine/config.py` il
peso `env` di `soi_v2` era rimasto `0.08` mentre `aggregate.DEFAULT_WEIGHTS`
(e il test `test_soi_v2_env_removed.py`) lo hanno portato a `0.00` il
2026-11-21; `main.py` passa i pesi di `config` a `aggregate_ssi_v2`, quindi la
produzione pesava ancora `env`. Allineato a `0.00` (coerenza con la policy
gia' decisa, **non** calibrazione; effetto misurato in §4.4).

---

## 1. Cosa esiste (misurato sul codice dello snapshot)

### 1.1 SOI v1 — `scripts/radar_engine/convective_structure.py`

`structural_organization_index(track)` (alias storico
`supercell_signature_index`) calcola un descrittore 0–100 da una track
(≥ 2 punti) come media pesata di **5 componenti** 0..1:

| Componente | Peso | Formula (dal codice) |
| :--- | ---: | :--- |
| `intensity_core` | **0,25** | `0,6*norm(max_dbz_max, 35, 55) + 0,4*norm(mean_dbz_mean, 20, 45)` (config `intensity_ref_dbz=[35,55]`) |
| `organization` | **0,30** | `clamp01(organization_score/100)` (Organization Score di `scoring.py`) |
| `core_morphology` | **0,10** | `0,5*clamp01((solidity-0,5)/0,4) + 0,5*(1-clamp01((compactness-1)/(compactness_ref-1)))`, `compactness_ref=8,0` |
| `persistence` | **0,15** | `clamp01(n_frame/5)` (`persistence_ref_frames=5`) |
| `growth_sustained` | **0,20** | `0,6*growth + 0,4*intensity_kept`; `growth=clamp01((area_fine-area_inizio)/area_inizio/2)`, `intensity_kept=1-clamp01((max_dbz_inizio-max_dbz_fine)/max_dbz_inizio)` |

`SOI = round(100 * somma(peso_i * componente_i))`, componenti arrotondati a
4 decimali prima della somma. **Bande descrittive** (config `bands`):
0–49 `unorganized`, 50–64 `organized`, 65–79 `strong`, 80–100 `intense`.
**Gate di candidatura** (tutti richiesti): `soi >= 65`, `max_dbz >= 45 dBZ`,
`min_frames=2`, `organization_score >= 56` (floor della banda "Organized
Convective Cell"). **Confidenza derivata**:
`conf = 0,50*G + 0,30*P + 0,20*C` (gate superati, persistenza, copertura
descrittori Fase 2 `hook/structure/ot/lightning`); senza copertura i pesi si
rinormalizzano su G+P e il livello e' limitato a `medium`.
`rotation_measurable=false` con motivo
`no_radial_velocity_in_dpc_2d_mosaic` (VMI DPC a singola riflettivita': la
rotazione non e' misurabile; nessun campo si chiama mesociclone/supercella).

### 1.2 SOI v2 — `scripts/radar_engine/phase2/aggregate.py`

`aggregate_ssi_v2(base, hook, structure, env, ot, lightning)` combina l'SOI
v1 (`base`) con i 5 descrittori Fase 2:

| Componente | Peso dichiarato (DEFAULT_WEIGHTS) | Peso effettivo in produzione prima del fix | Fonte |
| :--- | ---: | ---: | :--- |
| `base` | **0,60** | 0,60 | SOI v1 |
| `hook` | **0,15** | 0,15 | `phase2/hook.py` |
| `structure` | **0,10** | 0,10 | `phase2/vertical_structure.py` |
| `env` | **0,00** (dal 2026-11-21) | **0,08** (config.py, difetto) | `phase2/environment.py` (`env_score`) |
| `ot` | **0,04** | 0,04 | `phase2/satellite_ot.py` (IR_108) |
| `lightning` | **0,03** | 0,03 | `phase2/lightning.py` (feed legacy DPC) |

- Formula: `soi_v2 = min(100, round(somma_k w_used[k]*value[k]))` con
  `w_used[k] = w[k] / somma(w[j] per j presenti)` (somma 1,0 sui presenti;
  `weights_sum` dichiarato = 0,92 dopo il peso `env=0`).
- Presenza: un valore finito (0,0 compreso) e' **presente** (0,0 misurato
  conta col suo peso); `None`/NaN/inf/non numerico e' **assente** ed escluso
  con rinormalizzazione. `components_missing` / `components_zero_measured` /
  `weights_used` sono pubblicati in `soi_v2_detail`.
- Bande `soi_v2` (diverse dall'SOI v1): 0–49 `unorganized`, 50–69 `organized`,
  70–84 `strong`, 85–100 `intense`. **I due indici non sono comparabili**
  (stesse parole, soglie e valori diversi).
- `config.CONFIG["phase2"]["aggregate"]["weights"]` (usato da `main.py`)
  conteneva ancora `"env": 0.08`; il test `test_soi_v2_env_removed.py`
  verificava `DEFAULT_WEIGHTS["env"] == 0.0` ma nessun test confrontava il
  mirror di config. La snapshot del 2026-12-17 mostra `weights_used` con
  `env=0,08247` e `sum_present_weights=0.97` (misurato, §4.4).

---

## 2. Analisi per componente (sezione 3.1 del disciplinare)

Fonti delle misure: **collaudo** = 6 run `1.2.4.21` in
`work_validation/runs` (69 strutture, 5 hit / 1 miss sugli eventi di
grandine); **snapshot** = 170 file distinti `convective_structures.json` trovati
nel workspace (135 con record, 154 duplicati per sha256 scartati), 1.100
record, 2026-05-11 → 2026-12-30, campione **opportunistico** (non un archivio
di produzione: snapshot dell'ultimo run catturati da sessioni diverse, versioni
di codice miste). I numeri sono in `docs/SOI_MESH_AUDIT.json`.

| Componente | Peso (v1 / v2) | Disponibilita' misurata (snapshot 1.100) | Collaudo (69) | Media (se presente) | Note |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `intensity_core` (v1) | 0,25 | 1.100/1.100 | 69/69 | 0,651 | max dBZ + media dBZ della track |
| `organization` (v1) | 0,30 | 1.100/1.100 | 69/69 | 0,765 | Organization Score / 100 |
| `core_morphology` (v1) | 0,10 | 1.100/1.100 | 69/69 | 0,793 | solidita' e compattezza |
| `persistence` (v1) | 0,15 | 1.100/1.100 | 69/69 | 0,937 | n_frame / 5 |
| `growth_sustained` (v1) | 0,20 | 1.100/1.100 | 69/69 | 0,571 | crescita area + tenuta intensita' |
| `hook` (v2) | 0,15 | presente 1.090, >0 **9** (0,8%), zero 1.081, mancante 10 | presente 69, >0 1 (max 31,8) | 0,34 (presenti) | zero-inflation estrema |
| `structure` (v2) | 0,10 | presente 1.092, >0 476, zero 616, mancante 8 | presente 69, >0 67 | 17,11 | mediana 0, p90 65, max 100 |
| `env` (v2) | 0,00 (dichiarato) / 0,08 (config) | presente 633, zero 216, >0 417, mancante 467 | **0/69** (replay) | 12,81 | `env_score` NWP; assente nel registro previsioni |
| `ot` (v2) | 0,04 | presente 744, **>0 0**, zero 744, mancante 356 | presente 28, >0 0 | 0,0 | mai scattato nel campione |
| `lightning` (v2) | 0,03 | **presente 0/1.100** | 0/69 | — | sempre escluso (assente) |

### 2.1 Hook (`phase2/hook.py`)

- **Calcolo**: morfologia su riflettivita' VMI (core ≥ 45 dBZ, ≥ 25 px),
  bordo con Moore tracing, "bay" concava (profondita' ≥ 6 px, arco ≥ 8 px,
  riferimento 40 px, avvolgimento ≥ 60° con gate 150°, riferimento 300°),
  concavita' `1-area/hull` con riferimento 0,25; score fuzzy pesi
  `bay_wrap 0,35 + concavity 0,25 + bay_arc 0,25 + intensity 0,15`; persistenza
  su 2–3 campioni (pesi 1,2,3). E' una firma **geometrica** 2D, non dinamica.
- **Disponibilita'**: 1.090/1.100 presente; ma **1.081/1.090 sono 0,0
  misurati** e solo 9 sono > 0 (max 73,5). Nel collaudo 68/69 sono 0,0.
- **Peso**: 0,15 in `soi_v2` (16,9% dei pesi rinormalizzati quando presenti
  base/hook/structure/ot). Un hook a 0,0 misurato **resta** con il suo peso:
  e' una costante negativa di fatto (15% del punteggio) se il descrittore non
  scatta quasi mai.
- **Stabilita' temporale**: non misurabile come serie continua (campione
  opportunistico); i 9 casi > 0 sono concentrati in date diverse (non una
  serie).
- **Sensibilita' agli errori**: soglie in **pixel** (25 px core = 25 km² a
  1 km; 6 px; 8/40 px) e in gradi; un errore di maschera/risoluzione cambia
  i gate. Non sono stati fatti test di perturbazione (dichiarato).
- **Dipendenza dalla risoluzione**: intrinseca (soglie in pixel su griglia
  DPC 1 km); non verificata ad altre risoluzioni.

### 2.2 Vertical structure / overhang (`phase2/vertical_structure.py` + `severe_stack.overhang_layer`)

- **Calcolo**: `structure_score` 0–100 = somma pesata di membership fuzzy a 3
  soglie di **VIL** (20/35/50 kg/m², peso 0,35), **ETM** (6/9/12 km, 0,25;
  conversione m→km nel chiamante), **POH** (30/50/70 %, 0,25; frazione→% nel
  chiamante), **overhang** (frazione 0,15/0,30/0,50, 0,15) dove
  `overhang_index = sum(high & ~low)/sum(high)` fra CAPPI 2 km e 6 km
  (soglia dBZ 40). In parallelo `severe_stack.overhang_layer` (S2b) misura
  per colonna `dBZ6-dBZ2`, `elevated` (≥45 a 6 km e <45 a 2 km) e `strong`
  (≥50 a 6 km): soglie **scelta ingegneristica**, non entrano in `structure_score`.
- **Disponibilita'**: 1.092/1.100 presente (476 > 0, 616 = 0,0 misurato, 8
  mancante); collaudo 69/69 (67 > 0, mediana 49,3, max 100).
- **Peso**: 0,10 in `soi_v2`.
- **Stabilita'/sensibilita'**: dipende da 4 prodotti DPC (VIL, ETM, POH,
  CAPPI 2/6); `structure_score` **non rinormalizza** un descrittore mancante
  (griglia tutta NaN = membership 0): un prodotto assente abbassa lo score.
  Un 0,0 puo' essere "prodotto presente ma nessun eco" oppure "prodotto
  mancante"; il record pubblica `structure_features` (vil/etm/poh/overhang)
  ma `null_reason` del prodotto non e' in `structure_features`.
- **Risoluzione**: soglie in unita' fisiche; overhang su CAPPI 1 km e quote
  fisse 2/6 km (dipendenza dalla quota e dallo smoothing DPC).

### 2.3 Environmental (`phase2/environment.py`)

- **Calcolo**: `env_score = 100 * tanh(SCP/3) * clamp01(completeness)`
  (fuzzy su SCP; SCP = variante `scp_env` con fattore CIN non canonico, vedi
  `docs/SCIENTIFIC_INDEX_AUDIT.md`). `env_detail` viene da Open-Meteo
  (previsione NWP, non osservazione).
- **Disponibilita'**: 633/1.100 presente (417 > 0, 216 = 0,0, 467 mancante);
  collaudo **0/69** (replay: archivio Open-Meteo senza profilo, l'ambiente
  e' null con motivo). Nel registro previsioni `environment` e' presente in
  50.021/50.021 righe ma contiene SOLO i campi S1 (`cape_jkg`, `cin_jkg`,
  `lcl_m`, `shear_0_6_ms`, `srh_0_3_m2s2`, `wmaxshear_ms2`): **`env_score`,
  SCP, STP, SHIP non sono pubblicati** (verificato sulle chiavi).
- **Peso**: dichiarato **0,00** dal 2026-11-21 (#4: il contesto NWP non entra
  nel punteggio radar, resta pubblicato e fuori dalla confidenza); in
  produzione, fino a questo intervento, **0,08** per il mirror di config non
  allineato (§4.4).
- **Sensibilita'**: e' una previsione NWP, non un dato radar; la decisione
  #4 la esclude per costruzione.
- **Risoluzione**: griglia cache 0,1° (~11 km), molto piu' grossolana dei
  CAPPI 1 km.

### 2.4 Overshooting top (`phase2/satellite_ot.py`)

- **Calcolo**: `evaluate_ir_ot` su IR_108 (finestra 45 km): soglie
  `ctt_threshold_c=-58`, `anvil_threshold_c=-48`, `anomaly_threshold_c=6.5`,
  anello `ring_radius_px=8` (8 km a 1 km) su 16 direzioni, minimo 5 campioni
  anvil, erosione 3; score 0–100 (confidence da numero pixel: 3+ = high,
  1–2 = medium — scelta ingegneristica).
- **Disponibilita'**: 744/1.100 presente, **tutti 0,0** (nessun OT rilevato);
  356 mancante (IR_108 assente/replay); collaudo 28/69 presenti, tutti 0,0.
  Nel registro previsioni `ot` e' presente in 45.865/50.021 righe (91,7%) e
  `true` in **52** (0,11%): SOI medio 70,10 con OT vs 71,75 senza (descrittivo).
- **Peso**: 0,04.
- **Sensibilita'**: dipende dal canale IR_108 e dalle soglie termiche; nel
  campione snapshot non ha mai superato il gate (coerente con stagione fredda,
  non verificato per stagione).
- **Risoluzione**: `ring_radius_px=8` = 8 km sulla griglia IR; soglie in °C.

### 2.5 Lightning (`phase2/lightning.py` + `lightning_afa.py`)

- **Calcolo**: `lightning_spatial_score` su conteggi entro 30 km in 4 slot
  (`window_slots=4`, `min_strikes=1`): `lightning_score(rate, jump)` con pesi
  `rate 0,70 + jump 0,30`, riferimenti 100 fulmini/5 min e 100 di salto.
- **Disponibilita'**: **0/1.100** record hanno `lightning` presente (sempre
  `null`); collaudo 0/69. Il feed legacy DPC LGT e' documentato come 403 e
  la sorgente primaria e' ora **AFA EUMETSAT MTG LI** (`lightning_afa`,
  `activity_0_100 = 100*min(1, active_pixels/600)`), che pero' e' pubblicata
  come campo separato e **NON e' un componente di `soi_v2`** (dichiarato nel
  codice e nella reference del campo).
- **Peso**: 0,03 — di fatto **mai applicato** nel campione (escluso come
  assente e rinormalizzato).
- **Limite strutturale**: il layer fulmini non ha alimentato `soi_v2` in
  nessuno dei 1.100 record; il peso 0,03 e' una costante nulla finche' il
  feed legacy non torna o il componente non viene collegato all'AFA (scelta
  di prodotto, non fatta qui).

### 2.6 Tracking quality (`tracking.py`, `convective_structure.py`)

- **Calcolo**: non e' un componente separato di `soi_v2`; entra in SOI v1 via
  `persistence` (n_frame/5, peso 0,15) e `growth_sustained` (0,20, area e
  tenuta dell'intensita' lungo la track), piu' i **gate**: `min_frames=2`,
  coerenza del track (`_track_coherence`: ≥ 4 punti e nessun segmento oltre
  110 km/h; track corte con `track_short_safe`), `motion_reliable`
  (`track_coherent` + velocity + `motion_quality='reliable'`). `confidence`
  include la persistenza (0,30).
- **Misure (snapshot 1.100)**: `n_points` mediana 6 (p10 4, p90 10, max 19);
  `track_coherent` true 920 / false 82 / assente 98; `motion_reliable` true
  876 / false 115 / assente 109; `motion_null_reason`:
  `fit_not_used` 39, `track_not_coherent` 76; `confidence` high 1.071,
  medium 29; `cell_count`: 1 cella 517, 2–3 301, ≥ 4 184. Collaudo:
  `n_points` mediana 6, `confidence` high 68 / medium 1 (campi motion
  assenti nello schema 1.2.4.21).
- **Sensibilita'**: la persistenza satura a 5 frame (un track di 5+ frame
  vale 1,0); il gate 110 km/h e' una soglia di continuita'; non ci sono
  misure di errore di associazione qui.

---

## 3. Pesi: cosa si puo' fare con i dati disponibili

### 3.1 Requisiti del disciplinare

Regressione / modelli statistici / ottimizzazione controllata /
cross-validation / validazione temporale indipendente, con pesi giustificati
e **senza ottimizzare il SOI sugli stessi eventi usati per valutarlo**.

### 3.2 Dati disponibili (misurati)

| Fonte | Righe / record | Componenti SOI | Etichette | Utilizzabile per calibrare? |
| :--- | ---: | :--- | :--- | :--- |
| `data/state/severe_predictions.jsonl` (registro 30 gg) | 31.327 | **NO** (solo `soi`, `mesh`, `vil_density`, `ot`, `environment` S1) | nessuna | NO |
| branch `predictions-archive` (2026-10-23 → 2026-12-28) | 50.021 (66 giorni) | **NO** (stesse colonne) | nessuna | NO |
| snapshot locali `convective_structures.json` | 1.100 record (170 file distinti, 135 con record) | SI (v1 + Fase 2 + `soi_v2_detail` in 894) | nessuna | NO (campione opportunistico, nessuna etichetta) |
| collaudo 6 run `1.2.4.21` | 69 strutture | SI (v1 + hook/structure/ot; env/lightning null) | 6 eventi grandine: 5 hit / 1 miss (evento) | NO (n=6 eventi) |
| etichette METAR/SPECI branch `validation-labels` | 42.391 (309 grandine QC A/B) | — | SI | NO (0 nel periodo archivio previsioni, vedi §MESH) |
| etichette estese locali (hourly, 2026-12-11) | 44.579 (339 grandine QC A/B) | — | SI | NO (0 grandine dopo 2026-10-23) |

Osservazioni misurate che bloccano la calibrazione:

1. **0 etichette allineate a livello di struttura**: il registro previsioni
   non contiene i componenti di SOI v2 ne' `soi_v2_detail`; non esiste uno
   storico di `convective_structures.json` (solo l'ultimo run su main).
2. **Censura a monte**: il registro e' fatto di soli **candidati**
   (`soi >= 65`): SOI minimo 65, massimo 95 (archivio 50.021 righe: 44.833
   `strong`, 5.188 `intense`, 0 `organized` e 0 `unorganized`). Senza
   negativi (SOI < 65) nessuna regressione e' identificabile.
3. **n=6 eventi di collaudo** (5 hit / 1 miss) contro **n=60** richiesto per
   un POD 0,8 con semi-larghezza 0,10 all'intervallo di Wilson 95%
   (`power_analysis.py`, misurato: n=60, CI [0,6822, 0,8817]). Il campione
   e' il **10%** del minimo.
4. I 6 eventi sono gli stessi gia' usati per il collaudo: ottimizzare i pesi
   su di essi violerebbe il divieto di validare sugli stessi eventi.
5. Il tasso di grandine QC A/B e' 0,0382 casi/giorno (6 in 157 giorni,
   `docs/VALIDAZIONE_RISULTATI.md` §3): n=60 richiede ~1.574 giorni (~4,3
   anni) a tasso costante -> ~2030 (proiezione, non misura).

### 3.3 Esito

**CALIBRAZIONE DEI PESI SOI: BLOCCATO DA DATI MANCANTI.**
Nessun peso modificato; **nessun SOI v3**; SOI v1 conservato identico.
L'unica modifica ai pesi e' la correzione di coerenza `env 0,08 -> 0,00`
(§4.4), che ripristina il valore gia' deciso e testato il 2026-11-21 e non
e' il frutto di una stima.

**Cosa serve** (in ordine):
1. pubblicare a ogni run un archivio completo per candidato (componenti
   SOI v1, `hook/structure/ot/lightning/env`, `soi_v2_detail`, geometria
   footprint, track) — proposta di schema, non implementata qui;
2. etichette a livello di evento/struttura allineate al footprint (METAR
   grandine + vento severo/temporale, QC A/B) con campionamento dei negativi
   (rapporto ≥ 5:1, `docs/METODI_VALIDATI_SEVERO.md` §4.1);
3. split temporale pre-registrato (es. stagione 2027 sviluppo, 2028
   validazione), soglie congelate prima del test, 2–3 stagioni;
4. solo allora regressione/logistica o ottimizzazione vincolata, con metrica
   out-of-sample (POD/CSI, Brier se probabilita'; ma il SOI non deve
   diventare una probabilita').

---

## 4. Sensibilita' e contributi (misurati sui dati esistenti)

### 4.1 Contributo dei componenti SOI v1 (media)

Collaudo (69 strutture; SOI medio 74,12):

| Componente | Peso | Media | Contributo (punti SOI) | Quota |
| :--- | ---: | ---: | ---: | ---: |
| `intensity_core` | 0,25 | 0,6410 | 16,03 | 21,6% |
| `organization` | 0,30 | 0,7687 | 23,06 | 31,1% |
| `core_morphology` | 0,10 | 0,8376 | 8,38 | 11,3% |
| `persistence` | 0,15 | 0,9855 | 14,78 | 20,0% |
| `growth_sustained` | 0,20 | 0,5958 | 11,92 | 16,1% |

Snapshot (1.100 record; SOI medio 72,64): intensity 16,28 (22,4%),
organization 22,94 (31,6%), core_morphology 7,93 (10,9%), persistence 14,05
(19,3%), growth 11,41 (15,7%). Ricostruzione del SOI registrato dai 5
componenti: **0 mismatch su 1.169 record** (69 + 1.100).

### 4.2 Leave-one-out (SOI ricalcolato senza il componente, pesi rinormalizzati)

| Componente rimosso | Collaudo n=69: delta medio / |delta| medio / max / cambi livello | Snapshot n=1.100: delta medio / |delta| medio / max / cambi |
| :--- | :--- | :--- |
| `intensity_core` | +3,42 / 3,88 / 13 / 17 | +2,47 / 3,41 / 13 / 191 |
| `organization` | −1,10 / 2,81 / 7 / 13 | −1,68 / 2,56 / 7 / 201 |
| `core_morphology` | −1,12 / 1,70 / 5 / 12 | −0,76 / 1,76 / 7 / 156 |
| `persistence` | −4,25 / 4,39 / 7 / 24 | −3,74 / 4,13 / 7 / 369 |
| `growth_sustained` | +3,65 / 5,80 / 12 / 29 | +3,87 / 5,92 / 12 / 323 |

Lettura: togliere `persistence` abbassa il SOI (il campione e' fatto di
track lunghe, media 0,94–0,99); togliere `growth_sustained` o `intensity_core`
lo alza (i due componenti mediamente bassi pesano piu' della media degli
altri). Le bande cambiano in 12–369 record su 1.100: il SOI e' sensibile in
modo non banale ai pesi, ma **non esiste un criterio esterno** per dire quale
pesatura sia migliore.

### 4.3 SOI v2: disponibilita' e scarto dall'SOI v1

- Snapshot: `soi_v2` presente 1.092/1.100; media 50,06, mediana 48, min 40,
  max 72, p90 60; livelli `unorganized` 604, `organized` 487, `strong` 1.
  Delta vs `soi` (stesse righe): medio **−22,60**, min −35, max −5.
- Collaudo: `soi_v2` 69/69; media 57,54, mediana 58, min 44, max 69; delta
  medio **−16,58** (min −24, max −5); livelli `organized` 60, `unorganized` 9.
  (Nel collaudo `env` e `lightning` sono null, `hook` quasi sempre 0, `ot` 0:
  `soi_v2` e' trascinato dalla base e da `structure`.)
- Lo scarto non e' un errore: `soi_v2` e' un indice diverso con bande
  diverse; va mostrato come tale, non come correzione di SOI.

### 4.4 Il difetto `env` e l'effetto della correzione (misurato)

- Evidenza: in 894 record snapshot con `soi_v2_detail`, **537** hanno
  `weights_used.env > 0` con media **0,082507**; `sum_present_weights` vale
  0,97 in 532 record, 0,89 in 83, 0,85 in 274, 0,93 in 5. La snapshot
  `2026-12-17T16:21:29Z` (record `soi=73`, `env=1.7`) pubblica
  `weights_used.env = 0.08247` e `soi_v2 = 45`: il contesto NWP pesava ancora.
- Correzione (config.py): `env: 0.08 -> 0.00`, commento aggiornato, test di
  regressione `test_config_aggregate_weights_match_default_weights` in
  `scripts/tests/test_soi_mesh_audit.py`.
- Effetto misurato ricalcolando `soi_v2` con `env=0` sugli stessi 894 record:
  **514 cambiano** (media +1,79 punti, max |delta| 5, 100 cambi di livello);
  gli altri 380 non hanno `env` presente e restano identici. `env` presente
  in 633/1.100 record totali (537/894 con dettaglio). Nessun effetto su SOI v1.

---

## 5. Interpretazione: organizzazione, intensita', severita', probabilita'

- **SOI v1 non e' un indice puro di organizzazione**: contiene
  `intensity_core` (25%, max e media dBZ) e `growth_sustained` (20%, crescita
  d'area e tenuta dell'intensita'). E' un composito **intensita' + morfologia
  + persistenza**. `organization_score` pesa 30% ed e' a sua volta una
  combinazione di regole.
- **Intensita' convettiva**: e' una grandezza misurata a parte (max/mean dBZ,
  VIL, ETM); non va confusa con l'organizzazione ne' con la severita'.
- **Severita'**: il SOI non e' validato contro eventi severi; il gate
  `candidate=True` dichiara solo che i descrittori superano soglie
  ingegneristiche (SOI ≥ 65, max dBZ ≥ 45, organization ≥ 56), non che ci
  sia un evento severo.
- **Probabilita'**: `probability` resta `null`; nessun campo del SOI e' una
  probabilita' calibrata. La rotazione resta `rotation_measurable=false`.
- **Uso corretto**: descrittore morfologico sperimentale, con livello
  dichiarato, per ranking e visualizzazione; non come allerta o probabilita'.

---

## 6. SOI originale vs SOI aggiornato

| Voce | SOI v1 (originale) | `soi_v2` prima del fix | `soi_v2` dopo il fix |
| :--- | :--- | :--- | :--- |
| Pesi | 0,25 / 0,30 / 0,10 / 0,15 / 0,20 | base 0,60, hook 0,15, structure 0,10, **env 0,08**, ot 0,04, lightning 0,03 | base 0,60, hook 0,15, structure 0,10, **env 0,00**, ot 0,04, lightning 0,03 |
| Somma pesi richiesta | 1,00 | 1,00 | 0,92 (rinormalizzata sui presenti) |
| Statistiche | collaudo: media 74,12, 65–88; snapshot: media 72,64, 65–92 | snapshot: media 50,06; delta vs SOI −22,60 | ricalcolo su 894 record: 514 cambiati, media +1,79, max +5, 100 livelli |
| Motivazione | — | (difetto: config non allineata alla decisione #4 del 2026-11-21) | coerenza con `DEFAULT_WEIGHTS` e test esistenti; **non** calibrazione |
| Livello di validazione | descrittore sperimentale, **non validato** | **non validato** | **non validato** |

**Nessun SOI v3.** I pesi restano quelli storici; cambiarli senza dati
sarebbe una scelta qualitativa, vietata dal disciplinare.

---

## 7. Riproduzione e stato §14

Comando (dalla radice dello snapshot; gli input esterni sono i file scaricati
in questa sessione: registro, archivio `predictions-archive`, etichette
`validation-labels`, etichette estese locali, 6 run del collaudo, snapshot):

```
python -m scripts.quality.soi_mesh_audit \
  --predictions data/state/severe_predictions.jsonl \
  --archive <dir predictions-archive> \
  --labels <labels.jsonl> --labels-extended <labels_hourly_20261211.jsonl> \
  --collaudo <dir work_validation/runs> \
  --snapshots-root <radice workspace> \
  --out docs/SOI_MESH_AUDIT.json
```

Test: `pytest scripts/tests/test_soi_mesh_audit.py -q --capture=sys` (15
passati); suite mirata 201 passati; suite `scripts/tests/radar_engine` 1.215
passati. Dettaglio in `REPORT.md`.

| Ambito | Stato |
| :--- | :--- |
| SOI v1 (formula, componenti, bande, gate) | **COMPLETATO E VERIFICATO** (ricostruzione 1.169/1.169 record, 0 mismatch) |
| Analisi componenti (hook, structure/overhang, env, OT, lightning, tracking) | **COMPLETATO E VERIFICATO** (misure su 1.100 snapshot + 69 collaudo) |
| Pesi calibrati / SOI v3 | **BLOCCATO DA DATI MANCANTI** (0 etichette a livello struttura, n=6 eventi vs 60) |
| Correzione coerenza `env` in `soi_v2` | **COMPLETATO E VERIFICATO** (diff misurato su 894 record; test) |
| Interpretazione (organizzazione/intensita'/severita'/probabilita') | **COMPLETATO** (documentato) |
| Validazione indipendente del SOI | **NON DISPONIBILE** (mancano etichette allineate e campione) |
| **Sintesi sezione 3.1** | **PARZIALMENTE IMPLEMENTATO** (SOI mantenuto, componenti e limiti misurati; calibrazione bloccata) |
