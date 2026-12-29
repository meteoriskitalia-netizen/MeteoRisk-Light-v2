# INDEX_VALIDATION_REPORT.md — Validazione preliminare e cosa manca

**Progetto:** MeteoRisk Light — *Intervento 3* del «Disciplinare tecnico-scientifico degli interventi prioritari» (sezione 1: §1.6 Validazione; §14–§16).
**Data:** 2026-12-30. **Baseline:** `main` `2b1730c0820dc45f63252437a48c67c260b7c0e4` (2026-12-29T23:25:44Z), app `mri-light-1.3.2.27.html` (BUILD 290).
**Snapshot dati:** `data/latest/meteorisk-points.json`, `generated_at 2026-12-29T23:05:08.061431+00:00`, `day0 2026-12-30`, sha256 **`cbe60797f5653cd544c12e0a3d6274a7396460ec29b170695b18fc2c6069705f`** (11.874.907 byte, 306 punti × 2 modelli × 72 h = **22.032 slot per modello**).
**Evidenze riproducibili:** `work_next_3_indici/evidence/index_audit_snapshot.json` (audit completo), `threshold_counts.json` (superamenti soglie), `data_coverage.txt` (copertura 52 campi), `pytest.txt`, `py_compile.txt`, `mjs_indici.txt`.
**Documenti collegati:** `docs/SCIENTIFIC_INDEX_AUDIT.md`, `docs/INDEX_FORMULAS.md`.

---

## 1. Sintesi onesta (§1.6, §14, §16)

| Domanda | Risposta |
| :--- | :--- |
| Sono stati verificati inventario, formule, unita', segni, condizioni limite, implementazione? | **SI'** — 44 indici catalogati, 109/109 ancore di codice verificate, formule testate su casi noti, un bug di segno CIN corretto (STP `environment.py`), profilo vento AGL corretto, 42 test mirati + 188 nel set allargato verdi. |
| Gli indici sono stati validati contro osservazioni/eventi documentati con ROC/PR/F1/POD? | **NO** — **nessun dataset etichettato utilizzabile allineato a profili/sounding e' presente nel repository**; nessun valore di skill e' calcolato o dichiarato. |
| Sono state fatte analisi preliminari con numeri reali? | **SI'** — distribuzione, disponibilita'/null_reason, consistenza fisica, confronto fra varianti implementate, accordo inter-modello, applicabilita' degli indici termici (sezioni 3–4). |
| Le soglie sono validate? | **NO** — restano riferimenti letterari (USA/SPC/Canada) o scelte ingegneristiche dichiarate; nessuna e' stata tarata sul Mediterraneo/Italia. |
| Esistono probabilita' calibrate? | **NO** — gli score (conv, thunder, meso, vortici, downburst, hail) sono `kind: potential`, non probabilita'; `probTornado` (Ingrosso 2023) e' calcolato e **non esposto**; `computeMesocycloneProb` espone un campo `prob` ma dichiara `confidenceType: 'non calibrata'`. |
| Stato §14 dell'intervento | **PARZIALMENTE IMPLEMENTATO** (deliverable e correzioni Python completati e verificati; proposte client e validazione scientifica residue; vedi §6). |

**Cosa manca per dichiarare validato un indice**: un dataset etichettato di eventi severi (grandine ≥2 cm, raffiche convettive ≥25 m/s, tornado/trombe) con data/ora e posizione, allineato a **profili verticali archiviati** (sounding o campi modello con parcel documentato) e a un protocollo di validazione pre-registrato (sezione 4). Oggi il repository ha: (a) `data/latest/meteorisk-points.json` = previsione operativa di 3 giorni su 306 punti, senza osservazioni né storico dei profili; (b) `data/validation/crea_wda` = 75 eventi di **danno agricolo** da grandine 2005–2021, solo data e provincia, senza ora, non verita' meteorologica (README nel repo); (c) archivio radar DPC dal 2026-05-20 e registro predizioni 30 giorni (validazione layer severo, documentata in `docs/VALIDAZIONE_RISULTATI.md`: 6 eventi, 13 stazioni severe, 157 giorni) — insufficiente e non allineato a sounding; (d) `docs/VALIDAZIONE_RISULTATI.md` dichiara ESWD **non utilizzabile** per vincoli di licenza; la verita' METAR/SPECI copre 99 stazioni dal 2015 ma non contiene profili verticali. Dettaglio in §4.

---

## 2. Copertura dati e null_reason misurati

### 2.1 Campi di input chiave (22.032 slot per modello)

| Campo | best_match | ecmwf_ifs | Conseguenza |
| :--- | ---: | ---: | :--- |
| `cape` | 100,0% | 100,0% | CAPE confrontabile fra modelli (r 0,448; media BM 5,51 vs ECMWF 14,30 J/kg) |
| `convective_inhibition` | 100,0% | 85,3% | 0 valori negativi su entrambi (magnitudine) |
| `lifted_index` | 100,0% | **0,0%** | indici termodinamici con LI solo best_match |
| `k_index` (sorgente) | **0,0%** | **0,0%** | sempre null: il K-index esiste solo calcolato dal client (best_match 100%) |
| `temperature/dev_point 850-700 hPa`, `temperature 500 hPa` | 100,0% | **0,0%** | K, TT, SWEAT, theta-e, lapse, SHIP, MWPI solo best_match |
| `relative_humidity 850/700 hPa` | 100,0% | **0,0%** | fallback Td via Magnus solo best_match |
| `geopotential_height 850/700/500 hPa` | 100,0% | **0,0%** | lapse/SRH/Bunkers solo best_match |
| `freezing_level_height` | 100,0% | **0,0%** | penalita' melting/FZL solo best_match |
| `wind 10 m, 100 m, 1000..500 hPa` (tutti i livelli) | 100,0% | **0,0%** | shear/SRH/SCP/STP solo best_match |
| `total_column_integrated_water_vapour` (PWAT) | 100,0% | 100,0% | **identico fra i due modelli 22.032/22.032** (vedi §3.5) |
| `weathercode` 95–99 | 5 righe | 22 righe | nessuna convezione organizzata nel campione; prevalgono condizioni invernali |

**Null_reason misurati (indici del pannello sperimentale)**: ECMWF → 22.032/22.032 `ecmwf_pressure_levels_missing` per K, TT, SWEAT, theta-e, BRN, lapse 850–700, lapse 700–500; PWAT presente 22.032/22.032 su ECMWF (ma identico a best_match; `ecmwf_pwat_missing` non osservato in questo snapshot). best_match → 0 null su tutti gli 8 indici del pannello.

**Indici "severe" del client (`computeSevereIndices`)**: su 22.032 righe best_match, **21.784 (98,87%)** sono escluse dal gate `CAPE < 100 o mancante`; **248 righe** calcolate (tutte con CAPE ≥ 100); 0 righe con `pressure_levels_missing`. Il gate nasconde shear/SRH/SCP in ambienti a CAPE 0–99 J/kg (limite, vedi audit P1-5).

### 2.2 Geometria misurata (best_match, 22.032 righe)

- Elevazione punti: min −4 m, mediana 290 m, p95 1.801 m, max 3.216 m; 72 punti >800 m, 28 >1.500 m, 12 >2.000 m.
- **500 hPa AGL** (geopotenziale − elevazione): min **2.147 m**, p05 3.673, mediana 5.286, p95 5.675, max **5.763 m**; **0/22.032 righe ≥ 6.000 m** (default: BRN/0–6 km standard non calcolabile dal dataset punti).
- **850 hPa sotto il suolo** (geopotenziale < elevazione): **2.243/22.032 righe (10,18%) su 36/306 punti**; T e vento 850 hPa comunque non nulli nel dataset (usati dal client in K/TT/θe/lapse/SRH).
- **700 hPa sotto il suolo**: 72/22.032 righe (0,33%), 1 punto.

---

## 3. Analisi preliminari eseguite (numeri misurati, non stime)

Comando: `python -m scripts.quality.index_audit --points data/latest/meteorisk-points.json --out work_next_3_indici/evidence/index_audit_snapshot.json` (deterministico: due esecuzioni danno lo stesso JSON — test `test_audit_points_synthetic_is_deterministic_and_complete`; lo snapshot reale e' verificato da `test_audit_real_snapshot_if_present`).

### 3.1 Distribuzione degli indici del pannello sperimentale (best_match, n = 22.032)

| Indice | min | p05 | mediana | p95 | max | media | unita' |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| K-index | −34,8 | −12,6 | 6,7 | 25,4 | 31,0 | 6,78 | °C (indice) |
| Total Totals | 12,4 | 29,3 | 38,4 | 52,9 | 63,4 | 39,70 | °C (indice) |
| SWEAT (variante client, senza gate) | **−80,51** | 29,28 | 176,92 | 262,57 | 449,83 | 163,90 | indice |
| SWEAT (strict: gate 15 kt + clamp) | **0,0** | — | — | — | 373,05 | — | indice (confronto) |
| Theta-e 850 hPa | 287,31 | 291,23 | 301,02 | 307,87 | 311,75 | 300,58 | K |
| BRN (proxy 10 m–500 hPa) | 0,0 | 0,0 | 0,0 | 0,1715 | 7,59 | 0,027 | adim. |
| Lapse rate 850–700 | −1,99 | 1,16 | 4,97 | 7,93 | 9,23 | 4,67 | °C/km |
| Lapse rate 700–500 | 3,17 | 4,45 | 5,93 | 8,04 | 8,95 | 6,00 | °C/km |
| PWAT | 1,4 | 4,2 | 12,1 | 20,6 | 26,5 | 12,24 | mm |

- K-index negativo (min −34,8) e lapse rate 850–700 negativo (min −1,99 °C/km = inversione) sono **fisicamente possibili** in aria secca/invernale o con inversioni: non sono errori di unita'; il codice non li clampa (corretto).
- BRN max 7,59 < 10: nessun caso di "equilibrio" BRN 10–50 (0/22.032 righe ≥10; 0 ≥50) su questo snapshot invernale.
- Theta-e max 311,75 K < 330 K: nessuna riga supera la soglia "elevata" 330 K (0/22.032).
- Il **campione e' un singolo giorno invernale** (29/12/2026): CAPE max 320 J/kg (BM) e 470 J/kg (ECMWF), **0 righe ≥ 500 J/kg** su entrambi, weathercode 95–99 in 5 righe best_match / 22 ECMWF. Le distribuzioni **non sono rappresentative della stagione conveettiva** e non vanno lette come climatologia.

### 3.2 Superamento soglie (best_match, n = 22.032; `threshold_counts.json`)

| Soglia | Righe che la superano | Nota |
| :--- | ---: | :--- |
| CAPE ≥ 100 / 500 / 1.000 J/kg | 248 / 0 / 0 | gate severe: 1,13% delle righe |
| K-index ≥ 30 (`convIndices.kMin`) | 22 | 0,10% |
| Total Totals ≥ 50 (`ttMin`) | 2.006 | 9,10% |
| SWEAT ≥ 250 (client, senza gate) | 1.832 | 8,31% |
| SWEAT ≥ 250 (strict: gate 15 kt + clamp) | 1.607 | 7,29% (−225 righe, −12,3%) |
| PWAT ≥ 25 mm | 3 | 0,01% |
| Theta-e 850 ≥ 330 K | 0 | 0,00% |
| Lapse 850–700 ≥ 5,5 / 700–500 ≥ 6,0 °C/km | 9.088 / 10.118 | 41,2% / 45,9% |
| Regola `convIndices` completa (≥2 instabilità, umidità, lapse, con showers>0,1) | **0** su 631 righe con input completi e showers>0,1 | coerente con lo snapshot invernale; non dice nulla sulla stagione calda |
| CIN > 150 J/kg (|CIN|) | 11 | 0,05% |
| BRN ≥ 10 / ≥ 50 | 0 / 0 | proxy |
| weathercode 95–99 | 5 | nessuna convezione organizzata |

### 3.3 Confronto fra varianti e implementazioni (stesse righe/input)

| Confronto | Risultato misurato | Implicazione |
| :--- | :--- | :--- |
| Theta-e: T_L Bolton eq. 15 vs forma T/Td del client (22.032 coppie) | diff max T_L **0,0265 K**; diff max theta-e **0,00141 K** | le due forme sono equivalenti; non e' un errore |
| Geopotenziale→geometrico app (1,00122) vs standard NWS (R 6.356.766) | diff max **7,14 m** a 5.840 m (~0,12%) | accettabile, dichiarato |
| EHI client vs canonico (248 righe) | client max 0,311 / mediana 0,081 / 234 >0; canonico max 0,291 / mediana 0,076 / min −0,0045 | divisore 150 vs 160 (+6,7% sul client); gate ritorna 0 invece di null |
| SCP client vs canonico Thompson 2004 (248 righe) | mediana 0,122 vs 0,349; max 0,435 vs 1,505; **SCP≥1: 0/248 vs 17/248**; cambiato in 246/248 | il gate SCP≥1 del client non e' confrontabile col canonico (SRH/100 invece di /50 + tetti) |
| STP client vs environment.py vs SPC-effective (248 righe) | mediane 0,205 / 0,094 / 0,081; max 0,62 / 0,74 / 0,31 | tre formule diverse; client non consumato; environment.py usa proxy (SRH1, sfc-500, BWD/20) |
| SHIP client (44e6, cap 7–13,6/7–30) vs environment.py (42e6, cap US) vs SPC 44e6 (248 righe) | mediane 0,0046 / 0,0064 / 0,0088; max 0,0437 / 0,0719 / 0,1108 | fino a ~2,5× fra varianti sullo stesso input; due pagine SPC (44e6 vs 42e6) |
| SWEAT client vs strict (22.032 righe) | negativo 4.620 (20,97%); almeno un vento <15 kt 9.013 (40,91%); entrambi <15 kt 218 (1,0%); valore cambiato 11.791 (53,5%) | gate e clamp cambiano oltre meta' delle righe |
| STP `environment.py` prima/dopo il FIX del segno CIN | CIN=+50: termine 1,667 → 1,000 (−40%); CIN=+150: 2,333 → 0,333; CIN=+250: 2,667 → 0 | prima lo STP cresceva con l'inibizione |

### 3.4 Agendo sugli indici cinematici: 248 righe calcolate (21.784 escluse dal gate CAPE<100)

su 248 righe best_match con CAPE≥100:
- shear06 (proxy sfc–500): min 13,73 / mediana 28,23 / max 41,48 m/s; z06agl (500 hPa − elevazione) 3.986–5.632 m (mediana 5.398) → **nessuna riga a 6 km**;
- SRH3 (10 m–700 hPa): min −4,02 / mediana 90,13 / max 263,90 m²/s²;
- SRH1 (proxy 10 m–850 hPa): min −51,14 / mediana 57,25 / max 210,86;
- SCP client: min 0 / mediana 0,122 / max 0,435 (0 righe ≥1);
- WMAXSHEAR (proxy): min 221,5 / mediana 446,6 / max 932,4 m²/s² (soglia 800: casi rari);
- LCL: min 0 / mediana 306 / max 950 m;
- EHI: max 0,311; STP client: max 0,62; SHIP: max 0,0437.

### 3.5 Accordo inter-modello (stesso punto e stessa ora; non e' validazione)

| Grandezza | coppie comuni | identiche | r di Pearson | media BM | media ECMWF | diff media (BM−ECMWF) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| CAPE | 22.032 | 14.745 (66,9%, in gran parte zeri) | **0,448** | 5,51 J/kg | 14,30 J/kg | −8,79 J/kg |
| CIN (|CIN|) | 18.798 | 4.456 (23,7%) | **0,071** | 3,02 J/kg | 17,75 J/kg | −14,72 J/kg |
| PWAT | 22.032 | **22.032 (100,0%)** | **1,000** | 12,24 mm | 12,24 mm | 0,00 mm |

- **PWAT identico al 100%**: verificato anche il 2026-12-30 sull'API Open-Meteo live (lat 45,555; lon 8,346): con `models=best_match` e `models=ecmwf_ifs` la serie PWAT e' la stessa (12,1/12,5/12,8/12,5 mm) mentre T2m differisce (−1,6… vs +0,6…). Quindi il PWAT "ECMWF" nel dataset **non e' un dato indipendente**: non va usato come verifica incrociata. E' un fatto del fornitore, non un errore del builder (richieste separate per modello verificate nel codice `fetch_source_data.fetch_batch`).
- CAPE e CIN fra i due modelli hanno correlazione bassa e differenze medie non trascurabili: sono modelli diversi; **non e' una verifica di accuratezza** (nessuna verita' di riferimento).

### 3.6 Indici termici e nebbia (best_match, 22.032 righe)

| Indice | Righe applicabili | min | mediana | max | Nota |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Heat Index (Rothfusz) | **0** (T<27 °C ovunque) | — | — | — | esempio NWS 90 °F/70% → 41,07 °C verificato; sotto 27 °C il client ritorna T |
| Humidex | 22.032 | −21,73 | 6,06 | 19,86 | soglie canadesi non validate |
| Wind Chill | 10.411 (T≤10 °C e V>4,8 km/h) | −29,28 | 3,62 | 9,72 | soglie canadesi non validate |
| fogScoreC | 22.032 (valore grezzo) | 0 | 45 | 100 | p95 98; la qualificazione client richiede ≥75 + V≤4 + RH≥95 |

### 3.7 Controlli automatici dell'audit (`index_audit_snapshot.json` → `checks`)

| ID | Esito | Dettaglio |
| :--- | :--- | :--- |
| `cin_non_negative_best_match` | PASS | 22.032 valori, 0 negativi, 3.824 positivi, max 195 |
| `cin_non_negative_ecmwf` | PASS | 18.798 valori, 0 negativi, 13.439 positivi, max 342 |
| `k_index_source_always_null_best_match` | PASS | 0/22.032 |
| `k_index_source_always_null_ecmwf` | PASS | 0/22.032 |
| `z500_agl_below_6000_all_rows` | PASS | 0/22.032 righe ≥ 6.000 m; max 5.763 m |
| `theta_e_tl_forms_equivalent_within_0_05K` | PASS | max diff 0,0265 K |
| `theta_e_forms_equivalent_within_0_01K` | PASS | max diff 0,00141 K |
| `brn_standard_0_6km_computable_from_points_dataset` | **NON-PASS atteso** | nessun punto arriva a 6 km AGL (max 5.763 m): BRN standard BLOCCATO DA DATI MANCANTI |
| `ecmwf_pressure_level_indices_availability` | PASS | 0% per K/TT/SWEAT/theta-e/BRN/lapse; PWAT 100% |

---

## 4. Cosa serve per una validazione scientifica vera (§1.6) — NON disponibile oggi

### 4.1 Perche' non si possono calcolare ROC / PR / F1 / POD adesso

1. **Nessuna verita' osservata allineata agli indici**: gli indici convettivi vivono nel dataset di **previsione** (3 giorni, 306 punti); nel repository non esiste un archivio storico dei profili modello (dataset punti passati) ne' osservazioni di sounding (radiosonde) ne' un dataset di eventi severi georiferiti con data/ora. Senza etichette binarie (evento si/no) non esistono veri positivi/negativi, quindi ROC, PR, F1, precision, recall, specificita' non sono calcolabili (non sono stati inventati).
2. **Etichette parziali esistenti e inutilizzabili per gli indici**:
   - `data/validation/crea_wda` = 75 eventi di **danno agricolo** da grandine (2005–2021), livello provincia, **senza ora** (`hour: null` 75/75), non verita' meteorologica (README nel repo): non allineabile a un indice orario; servirebbe una rianalisi storica (ERA5/IFS) con profilo completo e un modello di matching esplicito, e resterebbe una proxy di danno.
   - `docs/VALIDAZIONE_RISULTATI.md` (precedente, 2026-10-25): ESWD inutilizzabile (vincoli di licenza, zero record scaricati); verita' METAR/SPECI (99 stazioni, 2015–2026) utile per eventi ma **senza profili verticali**; archivio radar DPC dal 2026-05-20 → 157 giorni, **6 grandini QC A/B su 5 giornate**, 13 stazioni severe; 6 eventi nel collaudo. Numerosita' ~10% di quella necessaria per un POD con semi-larghezza 0,10 (n=60, Wilson): insufficiente.
   - `data/validation/backfill_3d` (radar 3D, 2026-05..10), `dwd_mesocyclones`, `phase17_*`: materiale radar/tracking (sezione 3 e 4 del disciplinare), non coppie (indice convettivo, evento).
   - `docs/METODI_VALIDATI_SEVERO.md` e `scripts/validation/build_labels.py` (etichette METAR/SPECI): forniscono la strada per le etichette temporali di eventi, non i profili.
3. **Tipo di indice**: come ricorda il §1.6, non tutti gli indici sono classificatori. CAPE, CIN, LI, shear, SRH, WMAXSHEAR, BRN, LCL, theta-e, lapse e PWAT sono **indici ambientali**: descrivono condizioni favorevoli, non prevedono direttamente il fenomeno. La validazione corretta e' duplice:
   - **verifica fisica e numerica** (fatta in questo intervento: formule, unita', segni, dominio, null_reason, coerenza inter-variante);
   - **valutazione di skill condizionata** (non fatta): distribuzione condizionata agli eventi vs non eventi, discriminazione (ROC/PR), sensibilita' alle soglie (POD/FAR/CSI con intervalli di Wilson) **solo** per gli indici usati come soglie/gate nella logica rischi e per i compositi (SCP, STP, SHIP, EHI, WMAXSHEAR, MWPI, SOI/MESH), con split temporale indipendente e pre-registrazione delle soglie.

### 4.2 Dataset e misure necessari (minimo)

| Requisito | Cosa serve | Dove si trova / come ottenerlo |
| :--- | :--- | :--- |
| Profili verticali archiviati | almeno 2 stagioni convettive (aprile–ottobre) di T/Td/vento/geopotenziale a livelli di pressione (850, 700, 500 hPa minimo; meglio 1000–500 con parcel documentato), per punto e ora, con il modello sorgente | rianalisi ERA5/IFS via CDS (credenziali) o archiviazione giornaliera dei punti già scaricati; **dichiarare che la rianalisi e' una sorgente diversa dall'analisi operativa** |
| Etichette eventi severi | grandine ≥2 cm, raffica ≥25 m/s, tornado/tromba con data/ora e coordinate; negativi obbligatori | METAR/SPECI (build_labels.py) per temporali/raffiche/grandine; segnalazioni verificate; **non ESWD**; record negativi dalle stesse fonti |
| Allineamento temporale/spaziale | finestra oraria (±1 h) e raggio espliciti (es. 30 km stazione-punto) o matching a cella/provincia; nessun match = escluso, non negativo | protocollo da pre-registrare (cfr. `docs/EVENT_MATCHING_PROTOCOL.md`) |
| Numerosita' | stimare con `scripts/validation/power_analysis.py` (Wilson) per la metrica e il margine scelto; sotto soglia dichiarare "non stimabile" invece di pubblicare percentuali | es. POD con semi-larghezza 0,10 e p=0,5 richiede ~97 positivi (formula Wilson, z=1,96); con prevalenze basse servono molti piu' casi |
| Protocollo e metriche | split temporale train/test (mai ottimizzare e valutare sugli stessi eventi); metriche per classificatori: matrice di confusione, POD, FAR, CSI, bias, HSS, precision, recall, F1, ROC e PR (con AUC e curve), intervalli di Wilson; per indici continui: distribuzioni condizionate, correlazioni, sensibilita' alle soglie; **nessuna probabilita' senza calibrazione** | questo report e `docs/VALIDAZIONE_SEVERO.md` come base; nessuna soglia e' stata tarata qui |

### 4.3 Cosa NON e' stato fatto (dichiarato)

- Nessuna ROC, PR, F1, precision/recall, specificita' o POD/FAR/CSI: mancano etichette.
- Nessuna calibrazione di soglie o pesi (SCP, STP, SHIP, MWPI, downburst, EHI, SOI, MESH).
- Nessun confronto con sounding osservati (nessun sounding nel repo).
- Nessuna esecuzione browser del client in questo intervento (HTML non modificato); il test `.mjs` esistente 13214 e' stato eseguito sulla build ed e' PASS.
- Nessun run reale del radar engine dopo le modifiche a `environment.py`: verifica limitata ai test unitari/integrazione con payload sintetici e all'audit sul dataset punti.
- Nessuna verifica delle citazioni bibliografiche interne al codice non reperibili online (De Martin 2020, Ingrosso 2020/2023, Miglietta 2025): dichiarate come "citazioni del codice non verificate in questo intervento".

---

## 5. Ciclo in 10 passi (§16) — cosa e' stato fatto

| Passo | Azione | Evidenza |
| :--- | :--- | :--- |
| 1. Analizza il sistema esistente | letto client `mri-light-1.3.2.27.html` (blocco indici 1.3.2.14, logica rischi, metriche, termici, nebbia), `environment.py`, `severe_stack.py`, `convective_structure.py`, `aggregate.py`, dataset punti | `SCIENTIFIC_INDEX_AUDIT.md` §1–2; `INDEX_FORMULAS.md` |
| 2. Identifica i problemi | 10 problemi P1/P2 + igiene P3 con misure (segno CIN STP, BRN proxy, SWEAT gate, parcel ignoto, shear/SRH etichette, livelli sotto suolo, SCP/STP/SHIP divergenti, EHI, PWAT identico, ...) | `SCIENTIFIC_INDEX_AUDIT.md` §3; `index_audit_snapshot.json` |
| 3. Definisci la metodologia | catalogo unico 44 voci, formule di riferimento pure, audit deterministico, test su casi noti, nessuna validazione inventata | `index_catalog.py`, `index_formulas.py`, `index_audit.py` |
| 4. Verifica le fonti scientifiche | Miller 1972, Bolton 1980 eq. 15/43, Lawrence 2005, Weisman & Klemp 1982, Davies-Jones 1990, Bunkers 2000, Taszarek 2017, Thompson 2003/2004, SPC STP/SHIP (pagine consultate 2026-12-30), Witt 1998, Amburn & Wolf 1997, Pryor 2010, Bedka 2010, NWS/MetPy SWEAT | `INDEX_FORMULAS.md` §1–2; `SCIENTIFIC_INDEX_AUDIT.md` §11 |
| 5. Implementa le modifiche | FIX `environment.py` (CIN |·| in STP, profilo vento AGL con elevazione, scarto livelli sotto suolo, flag, docstring); nuovi moduli quality; HTML non toccato | `SCIENTIFIC_INDEX_AUDIT.md` §8 |
| 6. Scrivi i test | 19 test in `test_index_audit.py` + 5 nuovi in `test_environment.py` + test snapshots | `scripts/tests/test_index_audit.py`, `test_environment.py` |
| 7. Esegui i test | 42 passed (2 file); 188 passed (set allargato); `py_compile` 410/410; `node test_indici_sperimentali_13214.mjs` PASS; audit reale eseguito | `evidence/pytest.txt`, `py_compile.txt`, `mjs_indici.txt` |
| 8. Aggiorna la documentazione | `INDEX_FORMULAS.md`, `SCIENTIFIC_INDEX_AUDIT.md`, `INDEX_VALIDATION_REPORT.md`, `docs/README.md`, catalogo | file in `docs/` |
| 9. Aggiorna la matrice delle funzionalita' | §13 del report d'intervento: nulla rimosso; 44 indici inventariati; 4 assenti dichiarati | `work_next_3_indici/REPORT.md` |
| 10. Verifica che nulla sia perso | diff base→build: solo file previsti; guardia blob al push; test esistenti verdi | `evidence/verification.txt`, `evidence/push_record.json` |

---

## 6. Stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Inventario, catalogo, schede tecniche, formule di riferimento, audit, test | **COMPLETATO E VERIFICATO** (test a supporto) |
| Correzione STP CIN (environment.py) e profilo AGL (environment.py) | **COMPLETATO E VERIFICATO** (test unitari/integrazione; nessun run radar reale) |
| Validazione contro osservazioni/eventi (ROC, PR, F1, POD, FAR, CSI, specificita', sensibilita' alle soglie) | **BLOCCATO DA DATI MANCANTI** |
| Determinazione del parcel CAPE/CIN/LI | **BLOCCATO DA DATI MANCANTI** (fornitore non documenta per tutti i modelli; nessun sounding) |
| Etichette client (BRN/shear/SRH/SWEAT), gate EHI, allineamento SCP/STP/SHIP, MWPI null | **NON IMPLEMENTATO** (proposte in `SCIENTIFIC_INDEX_AUDIT.md` §9; HTML non toccato per mandato) |
| Showalter | **NON IMPLEMENTATO** |
| LFC, EL, DCAPE | **BLOCCATO DA DATI MANCANTI** |
| Calibrazione SOI/MESH | **NON IMPLEMENTATO** (sezione 3 del disciplinare, altro intervento) |
| **Stato complessivo intervento 3** | **PARZIALMENTE IMPLEMENTATO** |

---

## 7. Riproducibilita' (comandi eseguiti, dalla radice del repo)

```text
python -m scripts.quality.index_catalog --verify-anchors --root .
python -m scripts.quality.index_audit --points data/latest/meteorisk-points.json --out evidence/index_audit_snapshot.json
python -m pytest scripts/tests/test_index_audit.py scripts/tests/test_environment.py -q --capture=sys
python -m pytest scripts/tests/test_environment.py scripts/tests/test_index_audit.py scripts/tests/radar_engine/test_mesh_overhang_bunkers.py scripts/tests/radar_engine/test_as_of_replay.py scripts/tests/test_phase2_main.py scripts/tests/test_quality_engine.py scripts/tests/test_reliability_engine.py scripts/tests/test_html_js_syntax.py -q --capture=sys
python -c "import compileall,sys; sys.exit(0 if compileall.compile_dir('scripts', quiet=1) else 1)"
node scripts/tests/test_indici_sperimentali_13214.mjs
```

Output e numeri esatti: `work_next_3_indici/evidence/` (`pytest.txt`, `pytest_wide.txt`, `py_compile.txt`, `mjs_indici.txt`, `index_audit_snapshot.json`, `threshold_counts.json`, `data_coverage.txt`).
