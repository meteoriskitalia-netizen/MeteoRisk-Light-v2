# MESH_DATA_QUALITY.md — Qualità dei dati per la stima MESH

**Data:** 2026-12-30.
**Mandato:** *MeteoRisk Italia — Master Instructions — Scientific Validation & Quality Assurance*, §6 «Calibrazione e validazione MESH» (trattare MESH come **stima radar** della grandine, non misura diretta; verificare formula, coefficienti, soglie, unità, qualità della riflettività, copertura radar, risoluzione, distanza dal radar, attenuazione, bright band, fusione delle osservazioni, disponibilità di profili atmosferici; distinguere condizioni favorevoli / stima radar / grandine osservata / dimensione verificata; non usare segnalazioni non verificate come verità assoluta) e §7 (stati del dato).
**Snapshot di riferimento:** `main` `9bbbe294434bf7c5653a2b05f59b80a0ad9c3` (2026-12-30T11:58:02Z; client 1.3.2.33, BUILD 296). Le misure provengono dall'audit dell'Intervento 5 sullo snapshot `42ad581f476228ac96b950c8838ef235e1bd4281` (`docs/SOI_MESH_AUDIT.json`, blocchi `declared.mesh`, `inputs.structures_*`, `inputs.predictions_*`, `mesh_matching`, `mesh_matching_branch_labels`); il codice MESH non è cambiato fra i due snapshot.
**Documenti di supporto:** `docs/MESH_VALIDATION.md` (formula e validazione), `docs/MESH_COMPARISON.json` (confronto macchina-leggibile), `docs/SOI_MESH_COMPARISON.md`, `docs/SNOW_PROFILE_ENGINE.md` (profilo termico), `work_next_5_soimesh/REPORT.md`.
**Nessuna modifica a:** HTML, `VERSION`, `sw.js`, workflow, `data/**`, `TODO_1.3.md`; nessuna soglia o formula modificata.

**Esito in una riga:** gli input radar della stima MESH sono **tracciabili e coerenti** (10 CAPPI DPC 1–10 km a 1 km, allineati allo stesso `productDate` della VMI, sentinelle esplicite, gate a ≥4 livelli per pixel, `null_reason` sempre dichiarato); il punto debole misurabile è il **profilo termico** (H0 e H(−20) da NWP Open-Meteo a ~11 km, profilo a 3 livelli solo `best_match`, assente in `ecmwf_ifs` e in replay: 69/69 strutture di collaudo con `thermal_levels_missing`) e la **verifica al suolo** (0 etichette di grandine nella finestra dell'archivio previsioni). MESH resta **stima sperimentale, non validata in Italia**.

---

## 1. La catena del dato MESH (dal codice verificato)

| Anello | Cosa entra | Qualità / controllo misurato | Limite dichiarato |
| :--- | :--- | :--- | :--- |
| **Riflettività** | 10 CAPPI DPC `CAPPI_1`…`CAPPI_10` = quote **1–10 km**, passo **1 km**, `float32` già in **dBZ** (nessuno scale/offset) | griglia DPC 1 km 1200×1400 **identica alla VMI** (nessun resampling); sentinelle `-9999` = fuori copertura a quella quota, `-9998` = in copertura senza eco (`_dpc_level_mask`); `MESH_MIN_CAPPI_LEVELS = 4` per pixel | nessun livello sotto 1 km; CAPPI DPC interpolati/levigati; riflettività a singola frequenza, nessuna correzione di attenuazione/beam broadening |
| **Allineamento temporale** | `fetch.fetch_cappi_set`: i 10 CAPPI chiesti allo **stesso `productDate` della VMI** | attesa condivisa fino a 120 s sui 500 (slot non pubblicato = HTTP 500, non 404), retry; fallback allo slot precedente **riscaricando il set completo**; livelli di slot diversi scartati; `cappi_slot_iso`, `cappi_slot_offset_s`, `slot_mismatch` pubblicati nel campo `mesh_mm` | un fallback allo slot precedente introduce uno sfasamento fino a 5 min (dichiarato, non corretto) |
| **Maschera spaziale** | `mask = footprint` della cella (dal `cell_id`) quando risolvibile; altrimenti finestra candidato (`candidate_window`) | `_apply_mask` porta fuori maschera a `-9999` (fuori copertura, **non zero**); `cappi_coverage` pubblica livelli validi, `max_levels_per_pixel`, `coverage_pixels`, `window_pixels`, `regione`, `verdict` | footprint dipende dal tracking (vedi `docs/TRACKING_VALIDATION.md`); nessuna distribuzione per area, solo massimo sul footprint |
| **Profilo termico H0 / H(−20)** | `h0` = `freezing_level_height` Open-Meteo (quota ASL); `h20` = interpolazione del −20 °C sul profilo T Open-Meteo (fallback estrapolazione lineare dal lapse rate 700–500 hPa) | `h0_source`/`h20_source` pubblicati; validi richiesti `0 < h0 < h20`, `h20 ≤ 20 km`; gate `thermal_levels_missing`/`thermal_levels_invalid` | NWP ~11 km (previsione, non sounding); profilo a 3 livelli (850/700/500 hPa) e **solo `best_match`** (ECMWF 0/22.032 ore-punto con livelli); quote ASL vs paper in ARL da sounding; errore non quantificato |
| **Formula** | `E(Z) = 5e-6·10^(0.084Z)·W(Z)`; `W(Z)` 0 ≤40 dBZ, lineare 40–50, 1 ≥50; `SHI = 0.1·Σ E(Z_i)·W_T(H_i)·dh`; `MEHS = 2.54·√SHI` | Witt et al. 1998 eq. (1)–(3) p. 288 ed eq. (6) p. 293; esempio numerico verificato con la funzione di produzione: 55 dBZ a 4 km, h0=3 km, h20=6 km, dh=1000 m → SHI 6,947823, MEHS **6,695116 mm**; nessuna soglia nel codice; `WITT_PAPER_ROUND_MM = 6.35` pubblicato come metadato ma **non applicato** | `dh = 1000 m` fisso (Witt usa spessore adattivo 250 m–1 km); H0/H(−20) da NWP; costante 2,54 calibrata su **147 segnalazioni USA** (75° percentile), non ritarata |
| **VIL density (S2, accanto a MESH)** | VIL [kg/m²] / ETM [m] × 1000 | soglia citata 3,5 g/m³ (Amburn & Wolf 1997) pubblicata con `above_threshold`, **non applicata** a MESH; `hail_gate.enabled = false` in config | non è MESH e non la sostituisce; nessun fallback «MESH-like» dal VIL |

**Uscita**: `mesh_mm` con `value`, `null_reason`, `shi`, `dh_m`, `h0_m`, `h20_m`, `h0_source`, `h20_source`, `cappi_levels*`, `pixels`, `min_levels_per_pixel`, `coverage_*`, `slot_*`, `paper_rounding_step_mm`, `note`. Nessun valore inventato: se un gate non passa, `value = null` con motivo.

---

## 2. Qualità del profilo termico e struttura verticale (misurata)

Le quote H0 e H(−20) dipendono dal profilo termico Open-Meteo. L'audit del profilo verticale (Intervento 10, `docs/SNOW_PROFILE_AUDIT.json`, 306 punti × 72 h = **22.032 ore-punto per modello**) misura:

| Voce (best_match) | Misura |
| :--- | :--- |
| Livelli di pressione disponibili per profilo | 3 livelli in 19.764 ore-punto (89,7%), 2 in 2.196 (10,0%), 1 in 72 (0,3%) |
| `ecmwf_ifs` profili con livelli | **0/22.032** (tutti mancanti) |
| 850 hPa sotto o alla superficie | **2.268 ore-punto** (10,29%) su **38 punti** (28 punti mai sopra il suolo) → 850 hPa inaffidabile/assente lì |
| 700 hPa sotto o alla superficie | 72 ore-punto (1 punto) |
| **Warm nose** (strato caldo in quota, T > 0 °C sopra lo zero termico) | **227 profili (1,03%)**; spessore mediano 560,9 m (p90 1.968,8 m, max 2.390,4 m); T max mediana 0,8 °C (p90 2,9, max 6,6); 10 con precipitazione |
| Zero termico da profilo vs campo `freezing_level_height` | n=20.139; \|diff\| mediana 56,9 m, p90 304,7 m, max 1.343,3 m; entro 100 m 66,7%, entro 300 m 89,79% |
| Stull fuori range (Tw) | 3.533 nodi in quota, 890 a superficie (RH > 99%) |

**Conseguenza per MESH:** H(−20) è ricavato da un profilo a 3 punti con inversioni possibili (1% dei profili ha un warm nose) e senza livelli ECMWF; l'interpolazione lineare di `h20` e il fallback sul lapse rate 700–500 sono approssimazioni dichiarate, non verificate contro sounding. Nel **collaudo** (6 run `1.2.4.21` in replay) l'archivio Open-Meteo **non restituisce CAPE/profilo termico** → `h0/h20` mancanti → **69/69 strutture con MESH null `thermal_levels_missing`** (mentre VIL density è presente 69/69, mediana 1,876 g/m³, p90 4,338).

---

## 3. Copertura reale e motivi di null (misurati)

### 3.1 Snapshot di strutture (1.100 record, 170 file distinti, 135 con record)

| Esito MESH | Record | Quota |
| :--- | ---: | ---: |
| Valore presente | 322 | 29,3% |
| Null — `thermal_levels_missing` | **426** | 38,7% |
| Null — `cappi_levels<4` | 183 | 16,6% |
| Null — `no_cappi_coverage_in_window` | 115 | 10,5% |
| Null — `pixel_coverage_below_4_levels` | 46 | 4,2% |
| Null — `no_hail_block` | 8 | 0,7% |
| **Null totali** | **778** | **70,7%** |

Valori presenti (322): max 25,4 mm, mediana 0, p90 0,857, p95 3,395, p99 10,517. VIL density presente 590/1.100 (null 502 `no_valid_vil_or_echo_top`). Il campione snapshot è **opportunistico** (non un archivio): le frequenze sono indicative.

### 3.2 Collaudo (6 run, 69 strutture)

MESH presente **0/69**, null **69/69** con `thermal_levels_missing`; VIL density presente 69/69 (mediana 1,876 g/m³, p90 4,338, max 6,033). Il motivo è strutturale del replay: senza profilo termico non ci sono H0/H(−20).

### 3.3 Archivio previsioni di produzione (`predictions-archive`, 66 giorni, 50.021 righe)

| Voce | Misura |
| :--- | ---: |
| MESH non-null | **21.038** (42,06%) |
| MESH null | 28.983 (57,94%) — il registro **non pubblica il motivo** del null |
| Min / mediana / media | 0,000 / 0,000 / 0,785 mm |
| p90 / p95 / p99 / max | 2,401 / 4,907 / 11,787 / **48,001 mm** |
| ≥ 19,05 mm (0,75 in, riferimento ingegneristico non applicato dal codice) | **30 righe** (0,143% dei presenti) |
| ≥ 6,35 mm (0,25 in, passo di arrotondamento del paper, non soglia) | 747 |
| ≥ 25,4 / 31,75 / 38,1 / 45,8 / 50 mm | 14 / 4 / 1 / 1 / 0 |
| Per mese: ott (3 gg) / nov / dic | non-null 876 / 4.352 / 15.810; ≥19,05 mm 3 / 13 / 14 |
| Periodo | 2026-10-23T21:21:40Z → 2026-12-28T10:17:48Z |

Registro su `main` (30 giorni, 31.327 righe, 2026-11-30 → 2026-12-28): MESH non-null **15.830 (50,53%)**, null 15.497; max 48,001; ≥ 19,05 mm **14** righe; ≥ 6,35 mm 246; coincide riga per riga con l'archivio nello stesso periodo (`registry_equal_archive_rows_in_period = true`).

Tutte le righe del registro/archivio sono candidate con `soi ≥ 65` (nessun negativo): manca un campionamento dei casi senza grandine.

---

## 4. Coerenza temporale, API e robustezza

- **Timestamp**: ogni stima è agganciata al proprio candidato; `mesh_mm` pubblica `cappi_slot_iso`, `cappi_slot_offset_s`, `slot_mismatch` e, quando il fallback è attivo, i livelli di uno slot diverso vengono scartati (il set viene riscaricato completo). Il modello `mesh_mm` non contiene un `generated_at` proprio nei documenti di struttura esaminati.
- **API**: uno slot non ancora pubblicato risponde **HTTP 500** (non 404); `fetch_cappi_set` attende una volta sola (fino a 120 s) e ritenta solo sui 5xx; il fallback allo slot precedente è disattivato in `--validate-3d`.
- **Duplicati / ordine**: lo snapshot è deduplicato per sha256 (154 file duplicati scartati su 324 trovati); il registro/archivio ha 0 righe malformate (`rows_bad = 0`).
- **Valori fisicamente plausibili**: MESH è continuo, non negativo per costruzione (sqrt di SHI); 0 righe con valore null exception; max 48,001 mm nell'archivio. **Nessun controllo di plausibilità fisica** (es. granuli > massimo teorico) implementato nel motore: il valore massimo 48 mm è plausibile per Witt ma non verificato al suolo.
- **Copertura per pixel**: richiesti ≥ 4 livelli in copertura; 46 strutture cadono su `pixel_coverage_below_4_levels` e 115 su `no_cappi_coverage_in_window`; 183 su `cappi_levels<4` (set incompleto). Sono tutti null dichiarati, non zeri.

---

## 5. Fattori fisici non corretti (dichiarati)

| Fattore richiesto dal §6 | Stato nel codice/audit |
| :--- | :--- |
| **Distanza dal radar** | non corretta: il CAPPI DPC è un mosaico nazionale a 1 km; nessuna stratificazione per distanza dal radar |
| **Attenuazione** | non corretta (nessun dato di attenuazione a due vie; DPC mosaico a singola riflettività) |
| **Beam broadening** | non corretto (CAPPI già interpolati/levigati dal DPC) |
| **Bright band / fusione** | non modellata: la fusione è affidata indirettamente a `W_T(H)`; nessuna correzione di bright band |
| **Hail/rain mixing** | nessuna separazione (MESH usa tutta la riflettività sopra 40 dBZ) |
| **Granulometria** | nessuna (MESH stima il diametro massimo atteso, non una distribuzione) |
| **Soglie** | nessuna soglia applicata nel codice; 19,05 mm e 6,35 mm sono solo riferimenti di conteggio/arrotondamento |
| **Fusione con osservazioni** | non implementata; nessun confronto con radar indipendente o disdrometro |

---

## 6. Distinzione dei livelli (cosa è osservato e cosa è stima)

| Livello | Cosa dice | Disponibilità misurata |
| :--- | :--- | :--- |
| **Condizioni favorevoli** | VIL density ≥ 3,5 g/m³ (soglia citata, non validata localmente), POH, overhang ≥ 45/50 dBZ a 6/2 km | presenti come descrittori; non sono MESH |
| **Stima radar (MESH)** | diametro massimo **atteso** al suolo (mm), proxy sperimentale | 21.038 righe non-null nell'archivio 66 gg (42,06%); max 48,001 mm |
| **Grandine osservata** | METAR/SPECI QC A/B (stazioni) | 309 etichette branch `validation-labels` (488 hail totali, 179 QC C esclusi; 42.212 verità su 42.391 righe); 339 estese (44.382 verità su 44.579); ultima grandine **2026-10-11T23:50Z** (LIPX); **0** nella finestra dell'archivio previsioni (2026-10-23 → 2026-12-28) |
| **Dimensione verificata** | — | **nessuna** (le etichette METAR non danno una dimensione verificata contro MESH; 0 accoppiamenti) |

Matching descrittivo etichette↔stime (raggio 10 km, ±60 min): `hail_labels_in_window = 0`, `hail_matches = null`; 107 etichette non-grandine in finestra (91 temporale, 16 vento severo) con 6 etichette temporale vicine a una riga previsione (distanza mediana 7,49 km) e 0 vicine a righe con MESH ≥ 19,05 mm; delle 30 righe ≥ 19,05 mm, 0 hanno un'etichetta entro 10 km/±60 min. **Non è un FAR** (nessun negativo campionato) e non dice nulla sulla validità di MESH.

---

## 7. Classificazione del dato (mappatura sugli stati del §7)

| Stato §7 | Applicazione a MESH |
| :--- | :--- |
| **Dato valido** | `mesh_mm.value` presente con ≥4 CAPPI in copertura, h0/h20 validi (`0 < h0 < h20`, `h20 ≤ 20 km`), nessuno `slot_mismatch` |
| **Dato valido ma datato** | value presente con `cappi_slot_offset_s > 0` / `slot_mismatch = true` (fallback allo slot precedente, fino a 5 min) — dichiarato nel campo |
| **Dato parzialmente disponibile** | non applicabile al valore pubblicato (massimo sul footprint); la copertura parziale è in `cappi_coverage` |
| **Dato sospetto** | non valutato automaticamente: nessun test di plausibilità fisica né confronto con radar indipendente |
| **Dato non valido** | null con `thermal_levels_invalid` / `cappi_grid_mismatch` |
| **Dato non disponibile** | null con motivo esplicito: `thermal_levels_missing`, `cappi_levels<4`, `no_cappi_coverage_in_window`, `pixel_coverage_below_4_levels`, `no_hail_block`, `witt_table_unavailable`, `no_valid_dbz` |

Nessun errore di rete diventa zero: i gate di `mesh_from_cappi`/`hail_layer` restituiscono `value = null` con `null_reason` (mai un MESH «finto» dal VIL). Il registro previsioni però **non conserva il `null_reason`** della riga MESH (colonna null senza motivo): lacuna dichiarata.

---

## 8. Stato di qualità e di validazione

| Ambito | Stato §14 | Evidenza |
| :--- | :--- | :--- |
| Input radar (10 CAPPI, griglia, sentinelle, allineamento, gate ≥4 livelli, `null_reason`) | **COMPLETATO E VERIFICATO** | codice + esempio numerico + test `radar_engine` (1.215 passed) + distribuzione misurata |
| Formula Witt 1998 eq. 1–3, 6 e unità | **COMPLETATO E VERIFICATO** | esempio 6,695116 mm; nessuna soglia nel codice |
| Qualità profilo termico (H0, H(−20), warm nose, livelli mancanti) | **COMPLETATO E VERIFICATO** (misura) | 227 warm nose/22.032 (1,03%); 850 hPa sotto suolo 2.268 ore-punto; ECMWF 0/22.032; 69/69 collaudo `thermal_levels_missing` |
| Distribuzione MESH in produzione (archivio 66 gg / registro 30 gg) | **COMPLETATO E VERIFICATO** | 21.038/50.021 non-null; max 48,001 mm; ≥19,05 mm 30 righe (0,143%) |
| Matching MESH ↔ grandine osservata | **BLOCCATO DA DATI MANCANTI** | 0 etichette grandine nella finestra; 6 run collaudo con MESH null |
| Fattori fisici (distanza radar, attenuazione, bright band, mixing) | **NON IMPLEMENTATO** | nessuna correzione nel codice |
| Calibrazione / soglia MESH Italia | **NON DISPONIBILE** | 0 validazione; 19,05 mm solo riferimento ingegneristico |
| **Stato §17 per MESH come stima operativa** | **SPERIMENTALE** | proxy non validato; nessuna verifica empirica italiana |

**Limiti dichiarati:** campione snapshot opportunistico; motivi null MESH assenti nel registro; 0 etichette grandine in finestra; profilo termico NWP a 3 livelli (solo `best_match`), 1% warm nose, 850 hPa sotto suolo in 38 punti; nessuna rianalisi indipendente (ERA5) né sounding; nessuna correzione fisica; costante 2,54 USA (147 segnalazioni) non ritarata; nessuna dimensione verificata al suolo.
