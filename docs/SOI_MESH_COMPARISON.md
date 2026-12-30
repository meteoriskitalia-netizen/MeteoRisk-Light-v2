# Confronto SOI ↔ MESH — Intervento 5, sezione 3

**Data:** 2026-12-30.
**Snapshot valutato:** `main` `42ad581f476228ac96b950c8838ef235e1bd4281`
(tree `6b4c8ed7789bb669d846dcc58108b04e57f082fa`, 1.351 file).
**Supporto:** `docs/SOI_CALIBRATION.md`, `docs/MESH_VALIDATION.md`,
`docs/SOI_MESH_AUDIT.json` (schema `meteorisk.soi_mesh_audit/1`).
**Nessuna modifica a HTML/UI, pesi, formule, soglie.** Proposte UI in §5
(non implementate).

---

## 1. Cosa sono (e cosa non sono)

| | **SOI v1 / soi_v2** | **MESH** |
| :--- | :--- | :--- |
| Cosa misura | descrittore morfologico composito 0–100 di una struttura convettiva (5 componenti v1; base+5 descrittori Fase 2 in v2) | stima del **diametro massimo atteso** di grandine (mm), Witt et al. 1998 |
| Input | SOI v1: max/mean dBZ, Organization Score, solidita'/compattezza, frame, crescita area; `soi_v2` aggiunge hook (VMI), structure (VIL/ETM/POH/overhang 2/6 km), env NWP (peso 0 dal 2026-11-21), OT (IR_108), lightning | 10 CAPPI DPC 1–10 km in dBZ + H0 (freezing level NWP) e H(-20) (profilo T NWP) |
| Unita' / scala | 0–100 (interi), bande 50/65/80 (v1) e 50/70/85 (v2) | mm (continuo), nessuna soglia nel codice |
| Ruolo | descrittore di organizzazione/intensita' morfologica | **proxy sperimentale** di grandine; non misura diretta |
| Validazione | **non validato** (nessuna calibrazione pesi: 0 etichette a livello struttura) | **validazione italiana bloccata** (0 etichette di grandine nel periodo delle stime) |
| Probabilita' | nessuna (`probability: null`) | nessuna |
| Rotazione | non misurabile (`rotation_measurable: false`, nessun Doppler) | non pertinente |

**Non sono intercambiabili**: SOI misura l'organizzazione (con un 25% di
`intensity_core` in v1), MESH stima una dimensione di grandine. Né l'uno né
l'altro e' una probabilita' o una diagnosi di severita'.

---

## 2. Componenti condivisi e dipendenze (dal codice)

- **Riflettivita' DPC come sorgente comune**: `intensity_core` (SOI v1) usa
  max/mean dBZ della VMI; `hook` usa la VMI (core ≥ 45 dBZ); `structure`
  (peso 0,10 in `soi_v2`) usa VIL/ETM/POH + overhang fra CAPPI 2 e 6 km;
  `overhang` (S2b) usa CAPPI 2/6 km; `MESH` usa CAPPI 1–10 km; `v_cold` usa
  gli stessi CAPPI 1–10 km e le stesse H0/H(-20) di MESH. **Tutti dipendono
  dallo stesso campo di riflettivita' DPC e dalla stessa griglia 1 km**.
- **Accoppiamento diretto**: verificato assente — `mesh_from_cappi` non
  riceve SOI, `aggregate_ssi_v2` non riceve MESH (`structure_score` non usa
  MESH, usa VIL/ETM/POH/overhang; `soi_v2_detail` non contiene MESH).
- **Doppio conteggio potenziale** (in visualizzazione o in una futura fusione):
  1. `structure` di `soi_v2` e `MESH`/`VIL density`/`overhang` leggono gli
     stessi prodotti: un valore alto di structure e un MESH alto non sono
     due conferme indipendenti;
  2. `v_cold` e MESH condividono CAPPI e quote termiche;
  3. `intensity_core` (25% di SOI v1) e MESH condividono la riflettivita'
     (un core piu' intenso tende ad alzare entrambi: correlazione misurata
     SOI↔MESH debole ma positiva, §3);
  4. **nessuno dei due e' validato**: sommarli o moltiplicarli in un indice
     unico moltiplicherebbe due misure non validate e correlate (errore di
     indipendenza).
- `env` (NWP) e' escluso da `soi_v2` dal 2026-11-21 (peso 0,00; corrige
  config in questo intervento, §SOI_CALIBRATION §4.4) e non entra in MESH
  (che usa solo H0/H-20 da NWP).

---

## 3. Numeri misurati (descrittivi, non validazione)

### 3.1 Correlazioni su archivio previsioni (50.021 righe, 66 giorni, 2026-10-23 → 2026-12-28)

Coppie con entrambi i valori non null; Pearson / Spearman:

| Coppia | n | Pearson | Spearman |
| :--- | ---: | ---: | ---: |
| SOI ↔ MESH | 21.038 | **0,0576** | **0,0226** |
| SOI ↔ VIL density | 17.432 | 0,0324 | −0,0158 |
| MESH ↔ VIL density | 12.258 | **0,8366** | **0,8240** |
| SOI ↔ CAPE (S1) | 47.376 | 0,0864 | 0,1025 |
| MESH ↔ CAPE (S1) | 21.038 | 0,2538 | 0,2692 |
| SOI ↔ shear 0–6 km | 47.376 | −0,0329 | −0,0298 |
| MESH ↔ shear 0–6 km | 21.038 | −0,0206 | −0,0898 |

Registro su main (31.327 righe, 30 giorni): SOI↔MESH 0,1027/0,0635 (n=15.830),
MESH↔VIL density 0,7864/0,7514 (n=8.211), SOI↔VIL density 0,0920/0,0139
(n=8.433). Stessa direzione.

Lettura: **SOI e MESH sono quasi indipendenti** nel registro (|rho| < 0,07),
come atteso (SOI e' dominato da struttura/persistenza, MESH dal profilo
verticale). **MESH e VIL density sono fortemente correlati** (rho ≈ 0,82–0,84)
perche' derivano dalla stessa riflettivita' e dallo stesso ETM/VIL: non sono
due stime indipendenti. SOI↔MESH debole non e' una prova di validita' di
nessuno dei due. MESH↔CAPE debole (0,25) e SOI↔CAPE ~0,09: il contesto
ambientale non spiega le differenze.

### 3.2 OT e contesto

- Archivio: `ot` presente 45.865/50.021, `true` **52** (0,11%): SOI medio
  70,10 con OT vs 71,75 senza; MESH presente in 21 dei 52 record con OT true,
  media 6,75 mm (max 31,27) contro 0,81 mm nei record con OT false (n=19.054):
  descrittivo, non validazione.
- Snapshot 1.100 record: `soi_v2` medio 50,06 vs SOI 72,64 (delta −22,60);
  componenti Fase 2: hook >0 9/1.090, structure >0 476/1.092, OT >0 0/744,
  lightning presente 0/1.100; `env` presente 633 (peso 0 dopo il fix).
- Collaudo 69 strutture (6 eventi grandine, 5 hit/1 miss): SOI medio 74,12
  (65–88), `soi_v2` medio 57,54 (44–69); MESH **null 69/69**
  (`thermal_levels_missing`); VIL density presente 69/69 (mediana 1,876 g/m³,
  p90 4,338). Quindi nel solo collaudo con eventi di grandine **non esiste
  un valore MESH** da confrontare con SOI: nessuna coppia SOI↔MESH etichettata.

### 3.3 Riepilogo dei dati disponibili per una relazione SOI↔MESH

| Domanda | Dato disponibile | Risposta |
| :--- | :--- | :--- |
| SOI e MESH sono correlati? | 21.038 coppie (archivio) | correlazione lineare/monotona ~0 (0,058 / 0,023): descrittivamente indipendenti |
| Quale componente SOI e' legata a MESH? | MESH↔VIL density 0,84; SOI↔VIL density ~0 | il legame passa per VIL/ETM (structure/overhang), non per l'SOI aggregato |
| Esiste un'etichetta che dica se MESH o SOI "hanno ragione"? | 309/339 etichette grandine, 0 nel periodo archivio; 6 run collaudo con MESH null | **nessuna** |
| Si puo' stimare POD/FAR/CSI? | 0 accoppiamenti grandine | **NO: BLOCCATO DA DATI MANCANTI** |
| Si puo' stimare la probabilita' congiunta? | nessuna calibrazione | **NO** |

---

## 4. Rischi di doppio conteggio (dichiarati)

1. **Stessa sorgente**: SOI v2 (`structure`), VIL density, overhang, MESH e
   v_cold leggono lo stesso campo DPC; presentarli come conferme separate e'
   un doppio conteggio.
2. **Price of double counting**: `structure` (peso 0,10 in `soi_v2`) e MESH
   possono muoversi insieme per la stessa ragione fisica (updraft intenso →
   VIL alto → sia structure sia MESH alti). La correlazione aggregata
   SOI↔MESH e' bassa, ma **a parita' di struttura** la condivisione di input
   resta.
3. **SOI v1 contiene intensita'**: `intensity_core` (25%) e
   `growth_sustained` (20%) non sono "organizzazione"; chiamarlo "indice di
   organizzazione" e affiancarlo a MESH come se fossero due dimensioni
   indipendenti e' fuorviante.
4. **Nessuna regola di fusione**: qualunque media/soglia congiunta
   (es. "SOI alto e MESH alto") non e' calibrata; 6 eventi non bastano
   (n=60 richiesti per POD ±0,10).
5. **Proposta di coesistenza**: mostrare i due campi separatamente con
   etichette e null_reason propri; nessun indice composito nuovo finche' non
   esiste una validazione.

---

## 5. Proposta di coesistenza (non implementata; UI non toccata)

Livelli da distinguere nella UI (il disciplinare §3.2 elenca i primi
quattro):

| Livello | Cosa mostrare | Etichetta obbligatoria | Stato |
| :--- | :--- | :--- | :--- |
| Segnale radar compatibile con grandine | VIL density ≥ 3,5 g/m³ (Amburn & Wolf citata), POH, overhang ≥ 45/50 dBZ | «descrittore radar — soglia citata, non validata localmente» | sperimentale |
| Stima MESH | `mesh_mm.value` (mm), con h0/h20, livelli CAPPI, `slot_mismatch` | «MESH — proxy sperimentale del diametro massimo atteso; non misura diretta; non calibrato in Italia» | sperimentale, validazione bloccata |
| Osservazione verificata | METAR/SPECI QC A/B (grandine; 309 branch / 339 estese) | «osservazione di stazione (METAR/SPECI)» | dataset di ricerca |
| Calibrazione disponibile | — | «calibrazione non disponibile in Italia (0 etichette nel periodo delle stime)» | assente |
| SOI (v1/v2) | banda descrittiva + componenti + `soi_v2_detail` | «descrittore morfologico composito 0–100 — non severita', non probabilita'; rotazione non misurabile» | sperimentale, non validato |

Proposte concrete per il prossimo intervento UI (nessuna applicata ora):
- badge separati per SOI, MESH, VIL density/POH, OT, fulmini, ambiente;
- testo «proxy» e «non calibrato» accanto al valore MESH; mostrare
  `null_reason` quando null; non colorare MESH con soglie di allerta;
- mostrare `soi_v2_detail.weights_used` (trasparenza) e NON chiamare SOI
  "probabilita'";
- nessun indicatore unico che sommi SOI e MESH.

---

## 6. Riproduzione e stato §14

Numeri e comando: `docs/SOI_CALIBRATION.md` §7 e `docs/SOI_MESH_AUDIT.json`
(blocchi `inputs.predictions_archive.correlations`,
`inputs.predictions_registry.correlations`,
`inputs.structures_*`, `mesh_matching`, `status_14`).

| Ambito | Stato |
| :--- | :--- |
| Relazione SOI↔MESH misurata (correlazioni descrittive, 50.021 righe) | **COMPLETATO E VERIFICATO** |
| Analisi doppio conteggio (input condivisi, nessun accoppiamento diretto) | **COMPLETATO** |
| Coesistenza (separazione di livelli + etichette + proposal UI) | **COMPLETATO** (documento; UI non modificata) |
| Fusione SOI+MESH o probabilita' congiunta | **NON IMPLEMENTATA** (vietata senza calibrazione; bloccata) |
| **Sintesi sezione 3 (SOI + MESH + confronto)** | **PARZIALMENTE IMPLEMENTATO** (deliverable presenti; calibrazione e validazione dichiarate bloccate) |
