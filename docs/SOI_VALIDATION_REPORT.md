# SOI_VALIDATION_REPORT.md — Rapporto di validazione del SOI (Structural Organization Index)

**Data:** 2026-12-30.
**Mandato:** *MeteoRisk Italia — Master Instructions — Scientific Validation & Quality Assurance*, §5 «Calibrazione SOI» e §17 (stati di validazione). «MeteoRisk Italia Next» = MeteoRisk Light (questo repo).
**Snapshot di riferimento:** `main` `9bbbe294434bf7c5653a2b05f59b80a0ad9c3` (2026-12-30T11:58:02Z; client 1.3.2.33, BUILD 296). Le misure SOI/MESH sono state prodotte dall'audit dell'Intervento 5 sullo snapshot `42ad581f476228ac96b950c8838ef235e1bd4281` (2026-12-30T00:15:56Z) e registrate in `docs/SOI_MESH_AUDIT.json`; il codice SOI non è cambiato fra i due snapshot.
**Documenti di supporto:** `docs/SOI_CALIBRATION.md` (calibrazione: componenti, pesi, disponibilità, sensibilità, limiti), `docs/SOI_VERSION_COMPARISON.md` (confronto v1 ↔ `soi_v2`), `docs/SOI_MESH_COMPARISON.md`, `docs/SOI_MESH_AUDIT.json` (schema `meteorisk.soi_mesh_audit/1`, 35.720 B, sha256 `a061196bd4025b60…f990ce`), `work_next_5_soimesh/REPORT.md`.
**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, workflow, `data/**`, `TODO_1.3.md`. **Nessun peso SOI modificato in questo rapporto** (nessun «SOI v3» creato: vedi `SOI_VERSION_COMPARISON.md`).

**Esito in una riga:** formula e implementazione del SOI v1 sono **verificate** (ricostruzione esatta su 1.169 record, 0 mismatch); la **validazione empirica di skill** (capacità di prevedere grandine/vento severo) è **NON DISPONIBILE** (0 etichette a livello di struttura, 6 soli eventi di collaudo contro n=60 richiesti); il SOI resta un **descrittore morfologico sperimentale, non validato**, non una probabilità e non una prova di rotazione.

---

## 1. Cosa chiede il §5 e come è stato verificato

Il §5 richiede di verificare l'indice SOI distinguendo chiaramente:

- **organizzazione morfologica** (`organization`, `core_morphology`, `hook`);
- **intensità della struttura** (`intensity_core`, VIL/ETM/POH in `structure`);
- **persistenza** (`persistence`, `min_frames`);
- **velocità di movimento** (tracking: `motion_reliable`, gate 110 km/h);
- **evoluzione** (`growth_sustained`);
- **eventuali segnali compatibili con rotazione** (nessuno: `rotation_measurable=false`).

E richiede di analizzare componenti, formule, pesi, normalizzazione, soglie, sensibilità alla risoluzione radar, influenza della copertura e stabilità temporale. «Non interpretare la morfologia radar come prova di rotazione.»

Il SOI esiste in **due versioni** nel motore:

- **SOI v1** — `scripts/radar_engine/convective_structure.py` (`structural_organization_index`, alias storico `supercell_signature_index`): 5 componenti pesate, 0–100.
- **`soi_v2`** — `scripts/radar_engine/phase2/aggregate.py` (`aggregate_ssi_v2`): `base` = SOI v1 (peso 0,60) + 5 descrittori Fase 2 (`hook` 0,15, `structure` 0,10, `env` 0,00 dal 2026-11-21, `ot` 0,04, `lightning` 0,03), rinormalizzati sui presenti.

Dettaglio delle formule in `docs/SOI_CALIBRATION.md` §1 e §2. In questo rapporto: verifica matematica, disponibilità misurata dei componenti, sensibilità, validazione contro etichette indipendenti, stato.

---

## 2. Dati e campione utilizzati (misurati)

| Fonte | Record / righe | Componenti SOI | Etichette | Periodo |
| :--- | ---: | :--- | :--- | :--- |
| **Collaudo** (6 run `1.2.4.21` in `work_validation/runs`) | 69 strutture | v1 (5/5) + Fase 2 (`hook`, `structure`, `ot`; `env`/`lightning` assenti) | 6 eventi grandine: 5 hit / 1 miss (livello evento) | 2026-05-28 → 2026-10-11 |
| **Snapshot** locali `convective_structures.json` | **1.100** record (170 file distinti, 135 con record, 154 duplicati per sha256 scartati) | v1 (5/5) + Fase 2 + `soi_v2_detail` in 894 | nessuna | 2026-05-11 → 2026-12-30 |
| Registro `data/state/severe_predictions.jsonl` (30 gg) | 31.327 | **no** (solo `soi`, `mesh`, `vil_density`, `ot`, `environment` S1) | nessuna | 2026-11-30 → 2026-12-28 |
| Branch `predictions-archive` | 50.021 (66 giorni) | **no** (stesse colonne) | nessuna | 2026-10-23 → 2026-12-28 |
| Etichette METAR/SPECI branch `validation-labels` | 42.391 (verità 42.212; 309 grandine QC A/B) | — | sì (grandine/temporale/vento severo/…) | 2015 → 2026-10-23 |
| Etichette estese locali (`labels_hourly_2015_20261211.jsonl`) | 44.579 (verità 44.382; 339 grandine QC A/B) | — | sì | 2015 → 2026-11-28 |
| Archivio previsioni ↔ etichette | 0 etichette di grandine nella finestra dell'archivio (ultima grandine: 2026-10-11T23:50Z) | — | — | — |

**Campione totale per la ricostruzione SOI v1:** 69 + 1.100 = **1.169 record**.
**Limite dichiarato:** lo snapshot è un campione **opportunistico** (snapshot dell'ultimo run catturati da sessioni diverse, versioni di codice miste), non un archivio di produzione; il registro/archivio è una serie di produzione ma priva di componenti SOI.

---

## 3. Verifica matematica e ricostruzione (COMPLETATO E VERIFICATO)

- **SOI v1**: `SOI = round(100 * Σ peso_i · componente_i)` con componenti arrotondati a 4 decimali; pesi `intensity_core 0,25`, `organization 0,30`, `core_morphology 0,10`, `persistence 0,15`, `growth_sustained 0,20` (somma 1,00); bande 0–49 `unorganized`, 50–64 `organized`, 65–79 `strong`, 80–100 `intense`; gate di candidatura `soi≥65`, `max_dbz≥45 dBZ`, `min_frames=2`, `organization_score≥56`.
- **Ricostruzione dai 5 componenti**: **1.169/1.169 record con 0 mismatch** (69 collaudo + 1.100 snapshot; scarto massimo 0 punti). Il codice riproduce esattamente il valore pubblicato.
- **`soi_v2`**: `min(100, round(Σ w_used[k]·value[k]))` con `w_used = w / Σ w(presenti)`; `None`/NaN esclusi, `0.0` finito è un valore misurato. Presente in 1.092/1.100 snapshot e 69/69 collaudo.
- **Coerenza config ↔ default** (verificata con test): `aggregate.DEFAULT_WEIGHTS` = `{base 0.60, hook 0.15, structure 0.10, env 0.00, ot 0.04, lightning 0.03}` (somma 0,92) e `config.CONFIG["phase2"]["aggregate"]["weights"]` allineata dopo il fix `env 0.08 → 0.00` (commit `9b034c70`, test `test_config_aggregate_weights_match_default_weights` in `scripts/tests/test_soi_mesh_audit.py`).
- **Determinismo**: `soi_mesh_audit.py` produce due volte lo stesso file (35.720 B, sha256 `a061196bd4025b6086a0583b249f776d5a5d173dbebb8d64ddb90f6ef1f990ce`).
- **Test**: `scripts/tests/test_soi_mesh_audit.py` 15 test; `scripts/tests/radar_engine/test_severe_stack.py` e test SOI esistenti nella suite `radar_engine` (1.215 passed al momento dell'audit).

---

## 4. Disponibilità reale dei componenti (misurata)

| Componente | Peso (v1 / v2) | Disponibilità (snapshot 1.100) | > 0 | Collaudo (69) | Media se presente |
| :--- | :--- | :--- | ---: | :--- | ---: |
| `intensity_core` (v1) | 0,25 | 1.100/1.100 | 1.100 | 69/69 | 0,651 |
| `organization` (v1) | 0,30 | 1.100/1.100 | 1.100 | 69/69 | 0,765 |
| `core_morphology` (v1) | 0,10 | 1.100/1.100 | 1.100 | 69/69 | 0,793 |
| `persistence` (v1) | 0,15 | 1.100/1.100 | 1.100 | 69/69 | 0,937 |
| `growth_sustained` (v1) | 0,20 | 1.100/1.100 | 1.100 | 69/69 | 0,571 |
| `hook` (v2) | 0,15 | 1.090 (10 mancanti) | **9 (0,8%)** | 69/69, >0 1 | 0,34 |
| `structure` (v2) | 0,10 | 1.092 (8 mancanti) | 476 | 69/69, >0 67 | 17,11 (mediana 0, p90 65) |
| `env` (v2) | 0,00 | 633 (467 mancanti) | 417 | **0/69** (replay) | 12,81 |
| `ot` (v2) | 0,04 | 744 (356 mancanti) | **0** | 28/69, >0 0 | 0,0 |
| `lightning` (v2) | 0,03 | **0/1.100** | 0 | 0/69 | — |

Letture misurate:

- **v1**: tutte le 5 componenti sono sempre presenti e non nulle su 1.169 record; il SOI v1 è completo per costruzione (pubblicato solo per candidati con `soi ≥ 65`, quindi il campione è **censurato a sinistra**: 0 record `organized`/`unorganized`).
- **Fase 2**: `hook` è zero-inflazionato (1.081/1.090 pari a 0,0 misurato); `ot` non ha mai superato il gate (744/744 a 0,0); `lightning` non è mai presente (il feed legacy è documentato 403; AFA MTG LI è pubblicata come campo separato e non entra in `soi_v2`); `env` è presente in 633 record ma ha peso 0,00 dal 2026-11-21 (in produzione fino al fix `config.py` pesava ancora 0,08; 537/894 record con dettaglio avevano `weights_used.env > 0`, media 0,082507).
- **Effetto del fix `env`**: ricalcolando `soi_v2` con `env=0,00` sugli stessi 894 record con dettaglio, **514 cambiano** (media +1,79 punti, max |delta| 5, 100 cambi di livello), 380 restano identici; 0 effetto su SOI v1.
- Nel registro/archivio previsioni **nessun componente** è pubblicato (solo `soi`, `mesh`, `vil_density`, `ot`, `environment` S1 con `cape_jkg`, `cin_jkg`, `lcl_m`, `shear_0_6_ms`, `srh_0_3_m2s2`, `wmaxshear_ms2`; `env_score`/SCP/STP/SHIP assenti): la calibrazione dei pesi sui dati di produzione non è possibile con lo schema attuale.

---

## 5. Sensibilità, copertura, risoluzione, stabilità, movimento

### 5.1 Contributi e leave-one-out (misurati)

Contributo medio dei componenti SOI v1 (collaudo 69; SOI medio 74,12): `organization` 23,06 punti (31,1%), `intensity_core` 16,03 (21,6%), `persistence` 14,78 (20,0%), `growth_sustained` 11,92 (16,1%), `core_morphology` 8,38 (11,3%). Snapshot 1.100 (SOI medio 72,64): organization 22,94 (31,6%), intensity 16,28 (22,4%), persistence 14,05 (19,3%), growth 11,41 (15,7%), morphology 7,93 (10,9%).

Leave-one-out (SOI ricalcolato senza il componente, pesi rinormalizzati):

| Componente rimosso | Collaudo n=69: delta medio / max / cambi livello | Snapshot n=1.100: delta medio / max / cambi livello |
| :--- | :--- | :--- |
| `intensity_core` | +3,42 / 13 / 17 | +2,47 / 13 / 191 |
| `organization` | −1,10 / 7 / 13 | −1,68 / 7 / 201 |
| `core_morphology` | −1,12 / 5 / 12 | −0,76 / 7 / 156 |
| `persistence` | −4,25 / 7 / 24 | −3,74 / 7 / 369 |
| `growth_sustained` | +3,65 / 12 / 29 | +3,87 / 12 / 323 |

Il SOI è quindi **sensibile ai pesi** (fino a 369 cambi di banda su 1.100 togliendo `persistence`), ma **non esiste un criterio esterno** (etichetta indipendente) per dire quale pesatura sia migliore.

### 5.2 Risoluzione radar, copertura, stabilità temporale

- **Risoluzione**: il SOI v1 usa max/mean dBZ e proprietà geometriche della track; `hook` usa soglie in **pixel** (core ≥ 45 dBZ e ≥ 25 px = 25 km² a 1 km; bay ≥ 6 px; arco ≥ 8 px, riferimento 40 px); `structure` usa quote fisse 2/6 km sui CAPPI e unità fisiche (VIL, ETM, POH). La dipendenza dalla risoluzione **non è verificata** con perturbazioni (nessun test multi-risoluzione): dichiarato.
- **Copertura**: `persistence` e `growth_sustained` dipendono dai frame disponibili della track (saturano a 5 frame); `structure_score` **non rinormalizza** un descrittore mancante (griglia tutta NaN → membership 0) e pubblica `structure_features` ma non il `null_reason` per prodotto; `confidence` (0,50 gate + 0,30 persistenza + 0,20 copertura) è limitata a `medium` senza copertura. Distribuzione `confidence` snapshot: high 1.071, medium 29; collaudo high 68, medium 1.
- **Stabilità temporale**: non misurabile come serie continua sul campione opportunistico (i 9 casi `hook > 0` sono sparsi in date diverse); l'unica serie continua (registro/archivio) ha solo il valore `soi` aggregato (min 65, max 95; 44.833 `strong` + 5.188 `intense` su 50.021).
- **Velocità di movimento**: non è un componente del SOI; entra nel tracking (`track_coherent`, `motion_reliable`, gate 110 km/h). Snapshot 1.100: `track_coherent` true 920 / false 82 / assente 98; `motion_reliable` true 876 / false 115 / assente 109; `motion_null_reason`: `fit_not_used` 39, `track_not_coherent` 76; `n_points` mediana 6 (p10 4, p90 10, max 19); `confidence` del tracking high 1.071 / medium 29. Collaudo: `n_points` mediana 6, `confidence` high 68 / medium 1. **Nessuna verifica** contro posizioni osservate successive nel campione (la validazione del tracking è in `docs/TRACKING_VALIDATION.md`).

---

## 6. Validazione contro etichette indipendenti: esito

| Requisito di validazione | Disponibile? | Misura |
| :--- | :--- | :--- |
| Etichette a livello di **struttura** allineate al footprint | **NO** | 0 etichette struttura; registro/archivio senza componenti né `soi_v2_detail`; nessuno storico di `convective_structures.json` |
| Etichette di grandine nel periodo dell'archivio previsioni | **NO** | 0 (ultima grandine METAR QC A/B: 2026-10-11T23:50Z; archivio dal 2026-10-23T21:21:40Z) |
| Eventi di collaudo con radar | sì, **n=6** | 5 hit / 1 miss (livello evento; 69 strutture: 56 `strong` + 13 `intense`, 0 `organized`/`unorganized`); usati per misurare la regola di accoppiamento, non per validare il SOI |
| Negativi campionati | **NO** | il registro è censurato ai soli candidati (`soi ≥ 65`): 0 negativi (SOI < 65) |
| Numerosità per POD 0,8 ± 0,10 (Wilson 95%) | **NO** | **n=60 richiesto** (CI [0,6822, 0,8817]); campione = 10%; tasso 0,0382 grandini/giorno → ~1.574 giorni (~2030) a tasso costante (proiezione, non misura) |

Conseguenze dichiarate:

- **Nessuna metrica di skill** (POD, FAR, CSI, Brier, AUC) del SOI è calcolabile oggi: non esiste un insieme di verità allineato.
- La **correlazione descrittiva** SOI↔MESH su 21.038 coppie (archivio) è Pearson 0,0576 / Spearman 0,0226: quasi nulla, ma **non è una validazione** (MESH stessa non è validata; cfr. `docs/MESH_VALIDATION.md`, `docs/SOI_MESH_COMPARISON.md`).
- I **6 eventi** di collaudo sono gli stessi già usati per il collaudo del prodotto: ottimizzare i pesi su di essi violerebbe il divieto di validare sugli stessi eventi.

---

## 7. Interpretazione: cosa il SOI è e cosa non è

- **Non è un indice puro di organizzazione**: il SOI v1 contiene `intensity_core` (25%) e `growth_sustained` (20%, crescita d'area e tenuta dell'intensità); `organization` (30%) è a sua volta una combinazione di regole (`Organization Score`).
- **Intensità convettiva** è una grandezza misurata a parte (max/mean dBZ, VIL, ETM): non va confusa con organizzazione né con severità.
- **Severità**: il SOI non è validato contro eventi severi; il gate `candidate=True` dichiara solo il superamento di soglie ingegneristiche (`soi≥65`, `max_dbz≥45`, `organization≥56`).
- **Rotazione**: `rotation_measurable=false` con motivo `no_radial_velocity_in_dpc_2d_mosaic` (VMI DPC a singola riflettività, nessun Doppler): la morfologia radar (hook compreso) **non è prova di rotazione**; nessun campo si chiama mesociclone/supercella.
- **Probabilità**: `probability` resta `null`; nessun campo del SOI è una probabilità calibrata.
- **Uso corretto**: descrittore morfologico sperimentale con livello dichiarato, per ranking e visualizzazione; non come allerta né come probabilità.

---

## 8. Stato di validazione

### 8.1 Stati del §17 (quattro stati ammessi)

| Oggetto | Stato §17 | Motivazione |
| :--- | :--- | :--- |
| Formula SOI v1 e ricostruzione (5 componenti, 1.169/1.169) | **IMPLEMENTATO NON VALIDATO** | implementazione verificata esattamente; nessuna verifica empirica di skill |
| `soi_v2` (aggregato Fase 2, dopo fix `env=0`) | **SPERIMENTALE** | indice sperimentale separato; componenti Fase 2 in gran parte assenti/zero; nessuna validazione |
| Pesi SOI / «SOI v3» calibrati | **NON DISPONIBILE** | 0 etichette struttura, 0 negativi, n=6 vs 60: calibrazione bloccata |
| Validazione indipendente di skill del SOI | **NON DISPONIBILE** | nessun dataset di verità allineato |

### 8.2 Stati del §14 (usati nel disciplinare)

| Ambito | Stato |
| :--- | :--- |
| SOI v1: formula, componenti, bande, gate | **COMPLETATO E VERIFICATO** (ricostruzione 1.169/1.169) |
| Analisi componenti Fase 2 (hook, structure, env, OT, lightning) | **COMPLETATO E VERIFICATO** (1.100 snapshot + 69 collaudo) |
| Correzione coerenza `env` in `config.py` | **COMPLETATO E VERIFICATO** (514/894 record cambiati, test) |
| Calibrazione pesi / SOI v3 | **BLOCCATO DA DATI MANCANTI** |
| Validazione indipendente del SOI | **BLOCCATO DA DATI MANCANTI** |
| **Sintesi §5 (SOI)** | **PARZIALMENTE IMPLEMENTATO** (SOI conservato; verifica fatta; validazione bloccata) |

---

## 9. Riproduzione

```
python -m scripts.quality.soi_mesh_audit \
  --predictions data/state/severe_predictions.jsonl \
  --archive <dir predictions-archive> \
  --labels <labels.jsonl> --labels-extended <labels_hourly_2015_20261211.jsonl> \
  --collaudo <dir work_validation/runs> \
  --snapshots-root <radice workspace> \
  --out docs/SOI_MESH_AUDIT.json
```

I numeri di questo rapporto sono in `docs/SOI_MESH_AUDIT.json` (`declared.soi_v1`, `declared.soi_v2`, `inputs.structures_collaudo`, `inputs.structures_snapshots`, `inputs.predictions_archive`, `power`, `status_14`). Comando completo e credenziali assenti: vedi `docs/SOI_CALIBRATION.md` §7.

**Limiti dichiarati:** campione snapshot opportunistico (170 file, 1.100 record); nessuna verifica su run reale del fix `env`; correlazioni descrittive non indipendenti; 0 etichette grandine nella finestra dell'archivio; nessuna perturbazione su risoluzione/dh/quote; la validazione del SOI resta impossibile finché non esiste un archivio per candidato con componenti e negativi.
