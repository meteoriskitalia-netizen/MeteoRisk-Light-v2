# SOI_VERSION_COMPARISON.md — Confronto SOI v1 ↔ `soi_v2` (mappatura di «SOI v3»)

**Data:** 2026-12-30.
**Mandato:** *MeteoRisk Italia — Master Instructions — Scientific Validation & Quality Assurance*, §5 «Calibrazione SOI» («Conserva l'indice originale. Se necessario, crea una versione sperimentale separata, denominata SOI v3. Confronta le due versioni senza sovrascrivere i risultati originali») e §17 (stati di validazione).
**Snapshot di riferimento:** `main` `9bbbe294434bf7c5653a2b05f59b80a0ad9c3` (2026-12-30T11:58:02Z); misure dall'audit dell'Intervento 5 sullo snapshot `42ad581f476228ac96b950c8838ef235e1bd4281` (`docs/SOI_MESH_AUDIT.json`).
**Documenti di supporto:** `docs/SOI_CALIBRATION.md`, `docs/SOI_VALIDATION_REPORT.md`, `docs/SOI_MESH_COMPARISON.md`, `work_next_5_soimesh/REPORT.md`.
**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, workflow, `data/**`, `TODO_1.3.md`. **SOI v1 non modificato; nessun nuovo indice creato.**

---

## 1. Mappatura di «SOI v3»: non esiste un terzo indice

Il §5 chiede di conservare l'indice originale e, **se necessario**, creare una versione sperimentale separata chiamata «SOI v3». Nel motore esiste già, dal 2026-11-21, una seconda versione separata: **`soi_v2`** in `scripts/radar_engine/phase2/aggregate.py` (`aggregate_ssi_v2`), i cui pesi sono dichiarati in `DEFAULT_WEIGHTS` e pubblicati in `soi_v2_detail`.

**Decisione dichiarata:** «SOI v3» **non viene creato come terzo indice**. La versione sperimentale del §5 **è mappata su `soi_v2`** nello stato attuale del motore, cioè con la sola correzione di coerenza `config.py phase2.aggregate.weights.env 0.08 → 0.00` (commit **`9b034c70`**, 2026-12-30T00:49:06Z; il valore 0,00 era già quello dichiarato in `DEFAULT_WEIGHTS` dal 2026-11-21 e verificato dal test `test_soi_v2_env_removed.py`; il mirror di config non era allineato e la produzione passava i pesi di config a `aggregate_ssi_v2`).

Motivo: la calibrazione dei pesi è **bloccata da dati mancanti** (0 etichette a livello di struttura, 0 negativi nel registro, n=6 eventi di collaudo contro n=60 richiesti — cfr. `docs/SOI_VALIDATION_REPORT.md` §6). Creare un «SOI v3» con pesi diversi sarebbe una scelta qualitativa non supportata da dati; il §5 stesso condiziona la creazione a «se necessario» e il vincolo §0 vieta modifiche arbitrarie delle metodologie. Le due versioni esistenti (v1 e `soi_v2`) sono quindi confrontate qui **senza sovrascrivere** i risultati originali: il campo `soi` (v1) resta il riferimento pubblicato.

| Nome nel §5 | Implementazione reale | Stato |
| :--- | :--- | :--- |
| SOI originale | **SOI v1** — `convective_structure.py::structural_organization_index` (campo `soi`) | conservato, invariato |
| SOI v3 (sperimentale) | **`soi_v2`** — `phase2/aggregate.py::aggregate_ssi_v2` (campi `soi_v2`, `soi_v2_detail`), con `env = 0.00` | sperimentale, non validato |
| SOI v3 con nuovi pesi calibrati | — | **non disponibile** (calibrazione bloccata) |

---

## 2. Confronto strutturale (dal codice e da `SOI_MESH_AUDIT.json`)

| Voce | **SOI v1** | **`soi_v2`** (mappato a SOI v3) |
| :--- | :--- | :--- |
| Modulo / funzione | `scripts/radar_engine/convective_structure.py` — `structural_organization_index` (alias `supercell_signature_index`) | `scripts/radar_engine/phase2/aggregate.py` — `aggregate_ssi_v2` |
| Componenti | 5: `intensity_core`, `organization`, `core_morphology`, `persistence`, `growth_sustained` | 6: `base` (= SOI v1), `hook`, `structure`, `env`, `ot`, `lightning` |
| Pesi dichiarati | 0,25 / 0,30 / 0,10 / 0,15 / 0,20 (somma **1,00**) | base **0,60**, hook **0,15**, structure **0,10**, env **0,00**, ot **0,04**, lightning **0,03** (somma **0,92**) |
| Normalizzazione | pesi fissi, tutte le componenti 0..1 sempre presenti | `w_used[k] = w[k] / Σ w[presenti]`; `None`/NaN/inf esclusi con rinormalizzazione; **0,0 finito è un valore misurato** e conta col suo peso; `weights_used` e `components_missing` in `soi_v2_detail` |
| Formula | `round(100 · Σ peso_i · comp_i)` (componenti a 4 decimali) | `min(100, round(Σ w_used[k] · value[k]))` |
| Bande | 0–49 `unorganized`, 50–64 `organized`, 65–79 `strong`, 80–100 `intense` | 0–49 `unorganized`, 50–69 `organized`, 70–84 `strong`, 85–100 `intense` (**diverse**) |
| Gate di candidatura | `soi ≥ 65`, `max_dbz ≥ 45 dBZ`, `min_frames = 2`, `organization_score ≥ 56` | nessun gate proprio: è calcolato sulle strutture già candidate da v1 |
| Input | track radar (max/mean dBZ, Organization Score, solidità/compattezza, frame, crescita area) | v1 + hook (VMI), structure (VIL/ETM/POH/overhang 2/6 km), env (NWP, peso 0), OT (IR_108), lightning (feed legacy; assente, AFA esclusa) |
| Rotazione | `rotation_measurable = false` (`no_radial_velocity_in_dpc_2d_mosaic`) | ereditata: nessun campo di rotazione |
| Probabilità | `null` | `null` |

**Avvertenza di confronto:** v1 e `soi_v2` sono **indici diversi** (stesse parole per le bande ma soglie 50/65/80 vs 50/70/85 e valori medi diversi): un valore `soi_v2` non va letto con le bande di v1 né viceversa.

---

## 3. Confronto numerico (misure su 1.169 record)

### 3.1 Distribuzioni

| Campione | Indice | n | media | mediana | min | max | p10 | p90 | Livelli |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| Collaudo (69 strutture) | SOI v1 | 69 | **74,12** | 75 | 65 | 88 | 65,8 | 82,2 | strong 56, intense 13, organized 0, unorganized 0 |
| Collaudo (69) | `soi_v2` | 69 | **57,54** | 58 | 44 | 69 | 49 | 65 | organized 60, unorganized 9, strong 0, intense 0 |
| Snapshot (1.100) | SOI v1 | 1.100 | **72,64** | 72 | 65 | 92 | 66 | 80 | strong 966, intense 134, organized 0, unorganized 0 |
| Snapshot (1.100) | `soi_v2` | 1.092 | **50,06** | 48 | 40 | 72 | 42 | 60 | unorganized 604, organized 487, strong 1, intense 0 |

### 3.2 Scarto `soi_v2 − soi` (stesse righe, dove entrambi presenti)

| Campione | n | delta medio | min | max |
| :--- | ---: | ---: | ---: | ---: |
| Collaudo | 69 | **−16,58** | −24 | −5 |
| Snapshot | 1.092 | **−22,60** | −35 | −5 |

Lo scarto è **sistematicamente negativo**. Cause misurate, non stimate: in `soi_v2` i descrittori Fase 2 quasi mai attivi restano nel punteggio con il loro peso quando sono presenti a 0,0 (`hook` presente 1.090/1.100 ma >0 solo 9; `ot` presente 744 ma >0 **0**; `lightning` presente **0/1.100** ed escluso per assenza), mentre `structure` presente 1.092 con mediana 0 e `env` ha peso 0 dal fix. Il risultato è un indice che, di fatto, misura soprattutto `base` scalato verso il basso: 604/1.092 record snapshot sono `unorganized` per `soi_v2` pur essendo `strong`/`intense` per v1.

### 3.3 Componenti: disponibilità a confronto

| Componente | v1: presente / >0 (snapshot 1.100) | Fase 2 (`soi_v2`): presente / >0 (snapshot 1.100) | Fase 2 nel collaudo (69) |
| :--- | :--- | :--- | :--- |
| `intensity_core` | 1.100 / 1.100 | — (in `base`) | 69 / 69 |
| `organization` | 1.100 / 1.100 | — (in `base`) | 69 / 69 |
| `core_morphology` | 1.100 / 1.100 | — (in `base`) | 69 / 69 |
| `persistence` | 1.100 / 1.100 | — (in `base`) | 69 / 69 |
| `growth_sustained` | 1.100 / 1.100 | — (in `base`) | 69 / 69 |
| `hook` | — | 1.090 / **9** (1081 zero, 10 mancanti) | 69 / 1 (max 31,8) |
| `structure` | — | 1.092 / 476 (616 zero, 8 mancanti) | 69 / 67 |
| `env` | — | 633 / 417 (216 zero, 467 mancanti; peso 0) | **0 / 69** |
| `ot` | — | 744 / **0** (744 zero, 356 mancanti) | 28 / 0 |
| `lightning` | — | **0** / 0 (1.100 mancanti) | 0 / 69 |

### 3.4 Effetto della correzione `env` (unica modifica fra «prima» e «dopo»)

| Voce | Prima del fix (snapshot 2026-12-30) | Dopo il fix `env = 0,00` |
| :--- | :--- | :--- |
| `config.CONFIG[...]["weights"]["env"]` | 0,08 | 0,00 |
| Record snapshot con `soi_v2_detail` | 894 | 894 |
| Record con `weights_used.env > 0` | 537 (media 0,082507; `sum_present_weights` 0,97 in 532, 0,89 in 83, 0,85 in 274, 0,93 in 5) | 0 |
| Effetto ricalcolo | — | **514 record cambiano**: media **+1,79** punti, max \|delta\| **5**, **100 cambi di livello**; 380 invariati |
| Effetto su SOI v1 | — | **nessuno** |

La correzione è di **coerenza** (allineare config al default e alla decisione del 2026-11-21), non di calibrazione: nessun peso è stato scelto sui dati.

---

## 4. Perché il confronto non è una validazione

- **Nessuna verità di riferimento** allineata a livello di struttura (0 etichette) e **nessun negativo** nel registro (solo candidati `soi ≥ 65`): non si può dire quale versione «indovini meglio» un evento severo.
- Le due versioni sono fortemente **dipendenti** (`base` = v1 con peso 0,60): non sono misure indipendenti da confrontare in correlazione.
- Le bande sono diverse per costruzione: il confronto di livelli (v1 `strong` 966 vs `soi_v2` `organized` 487) misura anche la diversa scala, non solo il merito.
- I 6 eventi di collaudo (5 hit / 1 miss) sono al livello dell'**evento**, non della struttura, e sono gli stessi già usati per il collaudo.

---

## 5. Raccomandazione operativa (dichiarata, non applicata alla UI)

1. **Mantenere SOI v1 (`soi`) come indice pubblicato di riferimento** e `soi_v2` come campo separato sperimentale con le proprie bande e `soi_v2_detail`.
2. **Non creare SOI v3** e **non fondere** v1/`soi_v2` in un unico valore finché non esiste un'etichetta indipendente a livello di struttura e un campione con negativi.
3. Prima della prossima calibrazione: pubblicare a ogni run un archivio per candidato con le 5 componenti v1, i 5 descrittori Fase 2, `soi_v2_detail`, geometria del footprint e track; raccogliere etichette METAR/SPECI allineate al footprint con negativi campionati (≥ 5:1); pre-registrare split temporale e soglie congelate (dettaglio in `docs/SOI_CALIBRATION.md` §3.3).
4. L'eventuale ripristino di peso a `hook`/`ot`/`lightning` (oggi quasi sempre 0 o assenti) è una decisione di prodotto, non una calibrazione: richiede una dichiarazione esplicita e una nuova versione, non un ritocco silenzioso.

---

## 6. Stato di validazione

| Oggetto | Stato §17 | Evidenza |
| :--- | :--- | :--- |
| SOI v1 (originale) | **IMPLEMENTATO NON VALIDATO** | formula/ricostruzione 1.169/1.169; nessuna verifica empirica di skill |
| `soi_v2` (mappato a SOI v3) | **SPERIMENTALE** | confronto misurato; componenti Fase 2 in gran parte assenti/zero; nessuna validazione |
| Nuovi pesi / SOI v3 calibrato | **NON DISPONIBILE** | 0 etichette struttura, 0 negativi, n=6 vs 60 |
| Confronto v1 ↔ `soi_v2` | **COMPLETATO E VERIFICATO** (misura) | 1.169 record, delta e livelli in `docs/SOI_MESH_AUDIT.json` |

Riproduzione: vedi `docs/SOI_VALIDATION_REPORT.md` §9 (`scripts/quality/soi_mesh_audit.py`; blocchi `declared.soi_v1`, `declared.soi_v2`, `inputs.structures_*`).
