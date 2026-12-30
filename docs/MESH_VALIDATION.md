# Validazione MESH — Intervento 5, sezione 3.2

**Data:** 2026-12-30.
**Mandato:** quinto intervento prioritario del *Disciplinare tecnico-scientifico
degli interventi prioritari* — §0 (vincoli), §3.2 (MESH: input, formula, unita',
soglie, dati mancanti, calibrazione, output), §13, §14–§16.
**Snapshot valutato:** `main` **`42ad581f476228ac96b950c8838ef235e1bd4281`**
(2026-12-30T00:15:56Z, tree `6b4c8ed7789bb669d846dcc58108b04e57f082fa`, 1.351
file).
**Documento macchina-leggibile di supporto:** `docs/SOI_MESH_AUDIT.json`
(blocchi `declared.mesh`, `inputs.predictions_*`, `mesh_matching`,
`status_14`).
**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, workflow, `data/**`,
`TODO_1.3.md`; nessuna soglia o formula modificata.

**Esito in una riga:** implementazione **verificata** (Witt et al. 1998,
eq. 1–3 p. 288 ed eq. 6 p. 293, 10 CAPPI DPC); **validazione italiana
BLOCCATA DA DATI MANCANTI**: 0 etichette di grandine nel periodo in cui
esistono stime MESH (ultima grandine METAR QC A/B: 2026-10-11T23:50Z;
archivio previsioni: dal 2026-10-23T21:21:40Z). MESH resta **proxy
sperimentale, non misura diretta** della grandine al suolo.

---

## 1. Cosa e' implementato (verificato sul codice)

Modulo: `scripts/radar_engine/severe_stack.py` (`mesh_from_cappi`,
`hail_layer`, costanti) + wiring in `scripts/radar_engine/main.py`
(`_severe_stack_for_candidate`, `_fetch_cappi_levels`, `_hail_plausibility_gate`).

### 1.1 Input radar

| Voce | Valore misurato nel codice/config |
| :--- | :--- |
| Livelli | `CAPPI_1` … `CAPPI_10` = quote **1–10 km**, passo **1 km** (`cappi_products` in `config.phase2.structure`) |
| Griglia | DPC 1 km (1200×1400 nativa); stessa griglia della VMI (nessun resampling) |
| Valori | `float32` gia' in **dBZ** (nessuno scale/offset) |
| Sentinelle | `-9999` = fuori copertura a quella quota; `-9998` = in copertura senza eco (`DPC_NODATA_*`; `_dpc_level_mask`) |
| Allineamento temporale | i 10 CAPPI sono chiesti allo **stesso `productDate` della VMI** (`fetch.fetch_cappi_set`); attesa attiva 10 s/round fino a 120 s sui 500 (non 404); fallback allo slot precedente `allow_previous_slot=True` riscaricando il **set completo**; i livelli di uno slot diverso vengono scartati e dichiarati (`cappi_slot_iso`, `cappi_slot_offset_s`, `slot_mismatch`). In `--validate-3d` il fallback e' disattivato. |
| Gate di plausibilita' grandine | presente (`_hail_plausibility_gate`, soglia VIL density 3,5 g/m³, Amburn & Wolf 1997) ma **disabilitato in config** (`hail_gate.enabled=false`, decisione 2026-11-21): il set a 10 CAPPI viene chiesto sempre; `mesh_levels_enabled=true` |
| Maschera | `mask=footprint` della cella (dal `cell_id`) quando risolvibile; altrimenti finestra candidato (`candidate_window`); `_apply_mask` porta fuori maschera a `-9999` (fuori copertura, non zero) |
| Livelli minimi | `MESH_MIN_CAPPI_LEVELS = 4` per pixel (`usable = n_in_cov >= 4`) |
| dh | `MESH_DH_M = 1000.0` (passo reale dei CAPPI) |
| Tabella Witt | `mesh_table_verified=true` -> `table_available=True` (se fosse `False`: `witt_table_unavailable`, MESH null) |

### 1.2 Formula e unita' (Witt et al. 1998)

Trascrizione nel codice (commenti e costanti):

```
W(Z)   = 0 se Z <= 40 dBZ;  (Z-40)/10 se 40 < Z < 50;  1 se Z >= 50 dBZ
E(Z)   = 5e-6 * 10^(0.084*Z) * W(Z)          [J m-2 s-1]
W_T(H) = 0 se H <= H0;  (H-H0)/(Hm20-H0) se H0 < H < Hm20;  1 se H >= Hm20
SHI    = 0.1 * somma_i E(Z_i) * W_T(H_i) * dh  [J m-2 s-1], dh = 1000 m
MEHS   = 2.54 * sqrt(SHI)                     [mm]
```

- `WITT_E_DOT_COEFF=5e-6`, `WITT_E_DOT_EXP=0.084`, `WITT_Z_L_DBZ=40`,
  `WITT_Z_U_DBZ=50`, `WITT_SHI_SCALE=0.1`, `WITT_MESH_MM_COEFF=2.54`,
  `WITT_PAPER_ROUND_MM=6.35` (0,25 in: il paper arrotonda l'output; **qui il
  valore non viene arrotondato**, il passo e' pubblicato come metadato).
- `W_T` e' valutato alla quota del livello; `E(Z)` e' calcolato solo dove il
  livello e' **in copertura ed ha eco** (fuori copertura: contributo 0; `-9998`:
  nessun eco). Il valore pubblicato e' il **massimo** di MEHS sui pixel
  utilizzabili (quelli con ≥ 4 livelli in copertura) della maschera/finestra.
- `h0` = quota dello 0 °C da `freezing_level_height` Open-Meteo (ASL);
  `h20` = interpolazione del -20 °C sul profilo T Open-Meteo, fallback
  estrapolazione lineare dal lapse rate 700–500 hPa
  (`minus20_from_lapse`); fonti pubblicate in `h0_source`/`h20_source`.
  `slot_mismatch` e `cappi_slot_offset_s` sono pubblicati nel campo `mesh_mm`.
- **Esempio numerico verificato con la funzione di produzione**
  (`mesh_from_cappi`, 10 livelli 1–10 km, 55 dBZ solo a 4 km, h0=3 km,
  h20=6 km, dh=1000 m): `SHI = 6,947823`, `MEHS = 6,695116 mm`
  (E(55) = 5e-6·10^(0.084·55) = 0,20843; W_T(4) = 1/3;
  0,1·0,20843·(1/3)·1000 = 6,9478; 2,54·sqrt(6,9478) = 6,6951).

### 1.3 Unita', soglie, conversioni

- **Unita'**: Z in dBZ; H e H0/H20 in km nel calcolo (m a monte:
  `h0_m/1000`, `h20_m/1000`); dh in m; SHI in J m⁻² s⁻¹; MEHS in **mm**
  (diametro massimo atteso).
- **Soglie**: **nessuna soglia MESH e' applicata nel codice** (verificato:
  `threshold_in_code=false`, 0 occorrenze di 19,05 mm nel codice di
  produzione). MESH viene pubblicato come valore continuo; il campo porta la
  nota «diametro massimo ATTESO … sovrastima nota … nessuna verifica
  italiana». `19,05 mm` = `0,75 in` e' un **riferimento ingegneristico di
  visualizzazione** citato dal disciplinare, non una soglia calibrata; in
  questo audit e' usato solo per contare le righe sopra tale valore (§4).
  Anche `6,35 mm` (0,25 in) e' solo il passo di arrotondamento del paper,
  non una soglia applicata.
- **Conversioni**: in `vertical_structure.py` (non in MESH) ETM metri→km e POH
  frazione→% sono applicati dal chiamante; **MESH non usa ETM/POH/VIL**, usa
  solo i CAPPI in dBZ e le quote termiche. **SRI** (rain rate, mm/h) **non
  entra in MESH**: nessuna occorrenza in `severe_stack.py`; SRI alimenta
  pioggia/nowcast e la VIL density usa VIL+ETM.
- `VIL density` (S2, accanto a MESH in `hail_layer`) = `VIL[kg/m²] /
  ETM[m] * 1000` con soglia citata 3,5 g/m³ (Amburn & Wolf 1997), pubblicata
  con `above_threshold` ma **non applicata** a MESH.

### 1.4 Gestione dei dati mancanti (`null_reason`, mai zero inventato)

Gate in ordine in `mesh_from_cappi`/`hail_layer`: `witt_table_unavailable`,
`cappi_grid_mismatch`, `cappi_levels<4` (o `<2`), `thermal_levels_missing`,
`thermal_levels_invalid`, `no_cappi_coverage_in_window`,
`pixel_coverage_below_4_levels`, `no_valid_dbz`. La diagnostica di copertura
(`cappi_coverage`: livelli validi, `max_levels_per_pixel`,
`coverage_pixels`, `window_pixels`, `region`, `verdict`) e' pubblicata anche
quando MESH e' null per quote termiche mancanti. Per VIL density:
`vil_product_missing`, `etm_product_missing`, `no_valid_vil_or_echo_top`.
Nessun fallback "MESH-like" dal VIL.

---

## 2. Verifica dell'implementazione (esito)

- Costanti, formula, unita' e sentinelle verificati nel codice e con
  l'esempio numerico di §1.2; la suite `scripts/tests/radar_engine` (1.215
  test, inclusi `test_mesh_overhang_bunkers.py`, `test_severe_stack.py`,
  `test_severe_predictions.py`, `test_predictions_archive.py`) passa per
  intero su questo snapshot.
- Il campo `mesh_mm` pubblica `value`, `null_reason`, `shi`, `dh_m`, `h0_m`,
  `h20_m`, `h0_source`, `h20_source`, `cappi_levels*`, `pixels`,
  `min_levels_per_pixel`, `coverage_*`, `slot_*`, `paper_rounding_step_mm`,
  `note` (in `hail_layer`).
- **Non verificato**: accuratezza fisica della stima (e' l'oggetto della
  validazione, bloccata); nessun confronto con radar indipendente o
  disdrometro; nessuna verifica della sensibilita' a `dh` o a `h0/h20`
  perturbati (studiabile con i CAPPI archiviati, non fatto qui).

---

## 3. Confronto con Witt et al. 1998 (calibrazione USA)

- Il paper (Witt, Eilts, Stumpf, Johnson, Mitchell & Thomas 1998, *Wea.
  Forecasting* 13(2):286–303) calibra `MEHS = 2,54·sqrt(SHI)` sul **75°
  percentile di 147 segnalazioni di grandine** negli USA; MESH stima il
  **diametro massimo atteso** della grandine al suolo, non una misura.
- **Sovrastima nota** (Picca & Ryzhkov 2012, citato in Murillo & Homeyer
  2019): MESH tende a sovrastimare la dimensione; la costante 2,54 e' una
  scelta su un campione USA (clima, rete di segnalazioni e popolazione
  diversi).
- **Trasferibilita'**: non dimostrata. In Italia non esiste nessuna
  validazione di MESH ne' una ricalibrazione della costante. La costante
  2,54 e' usata come da paper; il coefficiente non e' stato modificato.
- Differenze rispetto al WSR-88D del paper: **dh=1000 m fisso** (Witt usa
  componenti 2D con spessore adattivo e gate 250 m–1 km), **10 livelli
  1–10 km** (nessun livello sotto 1 km), H0/H-20 da **NWP** (Open-Meteo,
  quote ASL) invece che da sounding (ARL), profilo verticale da CAPPI DPC
  interpolati/levigati. `h0/h20` validi richiesti: `0 < h0 < h20`;
  `h20 ≤ 20 km` per l'estrapolazione.

---

## 4. Dati disponibili e matching con le etichette (misurato)

### 4.1 Etichette METAR/SPECI disponibili

| Dataset | Righe | Verita' QC A/B | Grandine QC A/B | Stazioni | Periodo | Ultima grandine |
| :--- | ---: | ---: | ---: | ---: | :--- | :--- |
| branch `validation-labels` (`labels.jsonl`, 24.999.406 B, sha256 `5f8023f65e7d53937bb1487848fbd416e2d1170fcf6379d80497f8fbb5ded2c2`) | 42.391 | 42.212 | **309** (di cui 488 hail totali, 179 QC C esclusi: 223 large ≥5 mm, 86 small <5 mm) | 99 | 2015-01-01T08:50Z → 2026-10-23T16:55Z | **2026-10-11T23:50:00Z** (LIPX) |
| etichette estese locali (`labels_hourly_2015_20261211.jsonl`, 26.325.415 B, sha256 `0d4e6d9cd9f7e421c2c45a25634e9bff34f5ca0f361fe1af14601694e3dd3eb6`, ev. locale non su main) | 44.579 | 44.382 | **339** | 104 | 2015-01-01T08:50Z → 2026-11-28T14:50Z | **2026-10-11T23:50:00Z** (LIPX) |

Ripartizione verita' branch: thunderstorm 39.494, severe_wind 2.329,
hail 309, funnel_cloud 76, tornado 4. Grandine nel solo 2026: **12** eventi
(identici nei due dataset). Nel 2026 dopo il 2026-10-23: **0** eventi di
grandine.

### 4.2 Stime MESH disponibili

| Fonte | Righe | Periodo | MESH non-null | MESH null | Statistiche MESH (non-null) | ≥ 19,05 mm | ≥ 6,35 mm |
| :--- | ---: | :--- | ---: | ---: | :--- | ---: | ---: |
| branch `predictions-archive` (66 file giorno, 119.167.076 B, commit `e183d36a9597`) | 50.021 | 2026-10-23T21:21:40Z → 2026-12-28T10:17:48Z (66 giorni) | **21.038** (42,06%) | 28.983 | min 0, mediana 0, media 0,785, p90 2,401, p95 4,907, p99 11,787, max **48,001** | **30** (0,143% dei presenti) | 747 |
| registro su main `severe_predictions.jsonl` (30 gg) | 31.327 | 2026-11-30 → 2026-12-28 | 15.830 (50,5%) | 15.497 | media 0,414, p90 0,933, p95 2,429, p99 8,478, max 48,001 | 14 | 246 |

- Il registro su main coincide riga per riga con l'archivio nello stesso
  periodo (`registry_period_rows=31.327`, `registry_equal_archive_rows_in_period=true`).
- Soglie di riferimento (solo conteggio, non applicate dal codice):
  ≥ 25,4 mm 14 righe, ≥ 31,75 mm 4, ≥ 38,1 mm 1, ≥ 45,8 mm 1, ≥ 50 mm 0
  (archivio 66 giorni). Per mese: ottobre (3 giorni) 876 MESH non-null e
  3 ≥ 19,05; novembre 4.352 e 13; dicembre 15.810 e 14.
- **Motivi di null misurati** su 1.100 record di struttura degli snapshot
  (170 file distinti, 135 con record, dedup sha256): `thermal_levels_missing`
  426, `cappi_levels<4` 183, `no_cappi_coverage_in_window` 115,
  `pixel_coverage_below_4_levels` 46, `no_hail_block` 8; valori presenti 322
  (max 25,4 mm). Nel **collaudo** (6 run, 69 strutture): MESH null **69/69**
  con `thermal_levels_missing` (replay: l'archivio Open-Meteo non ha CAPE/
  profilo termico, quindi h0/h20 mancano — vedi `docs/VALIDAZIONE_RISULTATI.md`
  §4.3). La VIL density e' invece presente 69/69 (mediana 1,876 g/m³, p90
  4,338, max 6,033).
- Il registro previsioni **non contiene il motivo** del null MESH (colonna
  `mesh` null senza `null_reason`): i motivi sopra vengono solo dai record di
  struttura (snapshot/collaudo).

### 4.3 Matching etichette ↔ stime (esito: 0 accoppiamenti)

Protocollo dichiarato: raggio **10 km**, finestra temporale **±60 min**
(`--radius-km 10 --window-min 60`); l'etichetta e' un punto (stazione), la
stima un punto (centroide del candidato). Il matching e' **descrittivo**; non
produce POD/FAR.

- Finestra dell'archivio previsioni: **2026-10-23T21:21:40Z →
  2026-12-28T10:17:48Z**.
- Etichette branch (finiscono 2026-10-23T16:55Z): **0** etichette in finestra
  (nessun accoppiamento possibile).
- Etichette estese (finiscono 2026-11-28T14:50Z): **107** etichette verita'
  in finestra — **91 thunderstorm + 16 severe_wind, 0 hail**.
- `hail_labels_in_window = 0` → **stato `BLOCCATO DA DATI MANCANTI`**,
  motivo `no_hail_labels_in_prediction_window`. `hail_matches = null`.
- Co-occorrenza descrittiva con le 107 etichette non-grandine: 6 etichette
  hanno almeno una riga previsione entro 10 km/±60 min (tutte thunderstorm,
  distanza mediana 7,49 km); **0** etichette hanno una riga con MESH ≥ 19,05
  mm; delle **30** righe con MESH ≥ 19,05 mm, **0** hanno un'etichetta entro
  10 km/±60 min. Questo **non e' un FAR** (nessun campionamento dei negativi,
  etichette non-grandine) e non dice nulla sulla validita' di MESH come stima
  di grandine.
- Anche i **6 eventi di grandine del collaudo** (2026-05-28 → 2026-10-11,
  5 hit / 1 miss) hanno MESH **null** (69/69 `thermal_levels_missing`): non
  esiste nessuna stima MESH numerica confrontabile con una delle 309 (o 339)
  etichette di grandine.

### 4.4 Perche' manca il dato (misurato)

1. L'archivio delle etichette si ferma al 2026-10-23 (branch) / 2026-11-28
   (esteso locale); **dopo il 2026-10-11 non c'e' nessuna grandine METAR
   QC A/B**.
2. L'archivio delle stime parte dal 2026-10-23 (prima non esisteva una
   raccolta giornaliera delle righe di previsione; il registro su main ruota
   a 30 giorni).
3. Le 6 sole run con radar e grandine (collaudo) sono in modalita' replay con
   profilo termico assente: MESH e' null per costruzione.
4. Non esiste un archivio storico dei volumi CAPPI DPC 2015–2026: le 309
   etichette storiche non sono ricalcolabili senza una sorgente radar
   d'archivio (e H0/H-20 da rianalisi).

---

## 5. Incertezze note (dichiarate)

- **Proxy, non misura**: MESH stima un diametro massimo atteso (75° percentile
  USA), non la grandine caduta; sovrastima nota (Picca & Ryzhkov 2012).
- **Quote termiche da NWP** (Open-Meteo, risoluzione ~11 km, previsione, non
  sounding): H0 da `freezing_level_height` (ASL), H(-20) da interpolazione
  sul profilo T o estrapolazione dal lapse rate 700–500; errore non
  quantificato; il paper usa quote ARL da sounding.
- **Passo verticale 1000 m** fisso (10 livelli 1–10 km; nessun livello sotto
  1 km); CAPPI DPC interpolati/levigati dal DPC.
- **Un solo valore per candidato**: massimo sul footprint; non distribuzione,
  non area; il matching con una stazione e' puntuale (10 km, ±60 min).
- **Nessuna correzione** per attenuazione, fusione, hail/rain mixing,
  distanza dal radar, beam broadening, granulometria; la calibrazione 2,54
  non e' stata rifatta ne' verificata in Italia.
- **Soglie**: 19,05 mm e 6,35 mm non sono validate ne' implementate nel
  codice; qualunque soglia mostrata in UI e' una scelta ingegneristica da
  etichettare come tale.
- **Campione snapshot opportunistico** (non un archivio): i motivi di null
  MESH 1.100 record vanno letti come indicativi, non come frequenze di
  produzione; il registro/archivio e' invece la serie di produzione.

---

## 6. Cosa serve per validare MESH in Italia

1. **Etichette di grandine nel periodo dell'archivio**: estendere il feed
   METAR/SPECI oltre il 2026-11-28 (il costruttore `build_labels.py` esiste;
   servono cache/aggiornamento) e continuare l'archivio previsioni (gia'
   attivo dal 2026-10-23, 50.021 righe/66 giorni).
2. **Numerosita'**: n=60 eventi di grandine per POD 0,8 ±0,10 (Wilson 95%);
   con 6 eventi in 157 giorni (0,0382/giorno) servono ~1.574 giorni (~2030,
   proiezione a tasso costante) e un rapporto ≥ 5:1 di casi non severi
   (≥ 300 negativi) — `docs/METODI_VALIDATI_SEVERO.md` §4.1.
3. **Allineamento spaziale**: matching footprint/poligono (non solo
   centroide) e campionamento dei negativi (celle senza evento);
   finestra e raggio **pre-registrati** prima del test, stratificazione per
   distanza dal radar, stagione, ora, regime; soglia congelata prima della
   valutazione.
4. **Verifica fisica**: perturbazione di H0/H(-20) e dh con i CAPPI
   archiviati; eventuale rianalisi ERA5 (CDS) per H0/H(-20) indipendenti dal
   NWP operativo.
5. **Output UI** (non fatto qui): tenere distinti segnale radar compatibile
   con grandine (VIL density/POH/overhang), stima MESH, osservazione
   verificata e calibrazione disponibile; non mostrare probabilita'.

---

## 7. Riproduzione e stato §14

Comando: vedi `docs/SOI_CALIBRATION.md` §7 (`--predictions`, `--archive`,
`--labels`, `--labels-extended`, `--collaudo`, `--snapshots-root`). I numeri
di §4 sono in `docs/SOI_MESH_AUDIT.json` (`inputs.predictions_archive`,
`inputs.predictions_registry`, `mesh_matching`,
`mesh_matching_branch_labels`, `inputs.structures_collaudo.mesh_in_structures`,
`inputs.structures_snapshots.mesh_in_structures`).

| Ambito | Stato |
| :--- | :--- |
| Implementazione MESH (formula Witt eq. 1–3, 6; unita'; sentinelle; gate; null_reason) | **COMPLETATO E VERIFICATO** (lettura codice + esempio numerico + test esistenti) |
| Confronto con Witt USA (147 segnalazioni, coeff. 2,54) | **COMPLETATO** (differenze e limiti documentati) |
| Distribuzione stime MESH (archivio 66 gg / registro 30 gg; motivi null) | **COMPLETATO E VERIFICATO** |
| Conteggio e verifica etichette (branch 42.391 / estese 44.579) | **COMPLETATO E VERIFICATO** (sha256, periodi, conteggi) |
| Matching MESH ↔ grandine | **BLOCCATO DA DATI MANCANTI** (0 etichette grandine in finestra archivio; 6 run collaudo con MESH null) |
| Calibrazione / soglia MESH Italia | **NON DISPONIBILE** (nessuna soglia nel codice; 19,05 mm solo riferimento ingegneristico) |
| Validazione indipendente (radar/dataset esterni) | **NON DISPONIBILE** |
| **Sintesi sezione 3.2** | **PARZIALMENTE IMPLEMENTATO** (verifica fatta; calibrazione bloccata) |
