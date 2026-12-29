# SCIENTIFIC_INDEX_AUDIT.md — Audit scientifico degli indici meteorologici

**Progetto:** MeteoRisk Light — *Intervento 3* del «Disciplinare tecnico-scientifico degli interventi prioritari» (priorita' critica n. 3 del §13: **Validazione scientifica degli indici**, §1; critica n. 3; §14–§16).
**Data:** 2026-12-30 (UTC 2026-12-29T23:27Z–2026-12-30).
**Baseline misurata:** `main` `2b1730c0820dc45f63252437a48c67c260b7c0e4` (2026-12-29T23:25:44Z, 1.340 file), app `mri-light-1.3.2.27.html` (BUILD 290), dataset `data/latest/meteorisk-points.json` (`generated_at 2026-12-29T23:05:08.061431+00:00`, `day0 2026-12-30`, 306 punti, 2 modelli `best_match` + `ecmwf_ifs`, 72 ore = 22.032 slot per modello; sha256 **`cbe60797f5653cd544c12e0a3d6274a7396460ec29b170695b18fc2c6069705f`**, in `work_next_3_indici/evidence/index_audit_snapshot.json` → `source_sha256`).
**Deliverable collegati:** `docs/INDEX_FORMULAS.md` (schede tecniche, 44 voci), `docs/INDEX_VALIDATION_REPORT.md` (misure e cosa manca per validare), `work_next_3_indici/REPORT.md` (rapporto d'intervento, §14, ciclo in 10 passi).
**Vincoli rispettati (§0/§15):** nessuna funzionalita', indice, layer, modello o dato rimosso; **HTML, `VERSION`, `sw.js`, workflow e dati non modificati**; `TODO_1.3.md` non toccato; nessuna probabilita' attribuita a prodotti non calibrati; nessuna soglia presentata come validata; nessun risultato di validazione inventato; ogni numero di questo documento proviene da misure eseguite localmente (comandi in `work_next_3_indici/REPORT.md` §Evidenze).

---

## 1. Metodo e perimetro

1. **Inventario** di tutti gli indici presenti nel client HTML (blocco indici sperimentali 1.3.2.14, logica rischi, metriche di rischio/convezione, indici termici, nebbia, pesto radar) e nei moduli Python (`scripts/radar_engine/phase2/environment.py`, `scripts/radar_engine/severe_stack.py`, `scripts/radar_engine/convective_structure.py`, `scripts/radar_engine/phase2/aggregate.py`), piu' i campi diretti Open-Meteo nel dataset punti.
2. **Catalogo macchina-leggibile** `scripts/quality/index_catalog.py` (schema `meteorisk.index_catalog/1`): 44 voci con formula, significato, unita', input, livelli, fonte, approssimazioni, limiti, gestione null, implementazione (file + simbolo verificato da ancora), disponibilita', stato §14, correzioni/proposte. `python -m scripts.quality.index_catalog --verify-anchors --root .` → **109/109 simboli trovati, 0 mancanti**.
3. **Formule di riferimento pure** `scripts/quality/index_formulas.py`: riscrittura indipendente delle formule (canoniche e varianti implementate) con test su casi noti; confrontata con il client e con `environment.py`.
4. **Audit misurato** `scripts/quality/index_audit.py` sul dataset reale: copertura campi, segno CIN, geometria delle quote, distribuzioni, confronti fra varianti, accordo inter-modello, indici termici. Output deterministico in `work_next_3_indici/evidence/index_audit_snapshot.json`.
5. **Verifica del codice**: ispezione delle funzioni reali del client `mri-light-1.3.2.27.html`; per l'audit il blocco indici e' stato replicato in Python (nessuna esecuzione browser in questo intervento). Il test client esistente `scripts/tests/test_indici_sperimentali_13214.mjs` e' stato eseguito sulla build (HTML non modificato): **RESULT: PASS (0 errori)**.

---

## 2. Inventario (§1.1): 44 voci, dove sono, stato

**44 voci** nel catalogo: **40 IMPLEMENTATO MA NON VALIDATO**, **1 NON IMPLEMENTATO** (Showalter), **3 BLOCCATO DA DATI MANCANTI** (LFC, EL, DCAPE); **14 proprietarie** MeteoRisk, **44/44 sperimentali/non validate** (nessuna ha oggi una validazione di skill contro osservazioni). Dettaglio completo in `docs/INDEX_FORMULAS.md` §2.

### 2.1 Indici richiesti esplicitamente dal §1.1

| Indice | Dove e' calcolato (implementazione) | Dato / disponibilita' 2026-12-29 | Stato §14 |
| :--- | :--- | :--- | :--- |
| CAPE | diretto Open-Meteo (`hourly.cape`); letto in HTML `computeSevereIndices`, `computeHailMetrics`, `computeDayMaxForStore`; Python `environment.parse_environment` | best_match 22.032/22.032; ECMWF 22.032/22.032; max 320 / 470 J/kg | IMPLEMENTATO MA NON VALIDATO |
| CIN | diretto (`convective_inhibition`), magnitudine positiva; HTML `computeSevereIndices`, `computeConvectiveIndex`, …; Python `stp_env` (corretto) | best_match 100% (max 195); ECMWF 85,3% (max 342); 0 negativi | IMPLEMENTATO MA NON VALIDATO |
| Lifted Index | diretto `lifted_index`; usato in `getRiskProfileNew`, `computeConvectiveIndex`, `computeThunderProb` | best_match 100% (min −1,4 / max 23,4 °C); ECMWF **0%** | IMPLEMENTATO MA NON VALIDATO |
| Showalter | assente | input T/Td 850 + T500 presenti solo best_match; richiede integrazione pseudo-adiabatica | **NON IMPLEMENTATO** |
| K-index | sorgente `k_index` sempre null (0/22.032 su entrambi i modelli); calcolato HTML `computeIndiciSperimentali` (e `riskIndiciFromHourly`/`hailMetrics.kIndex`) | calcolato best_match 100%; ECMWF 0% (`ecmwf_pressure_levels_missing`) | IMPLEMENTATO MA NON VALIDATO |
| Total Totals | HTML `computeIndiciSperimentali` | calcolato best_match 100%; ECMWF 0% | IMPLEMENTATO MA NON VALIDATO |
| SWEAT | HTML `computeIndiciSperimentali` | calcolato best_match 100%; ECMWF 0%; 20,97% dei valori ha termine direzionale negativo, 40,91% ha almeno un vento <15 kt (gate non applicato) | IMPLEMENTATO MA NON VALIDATO |
| SRH | HTML `srh03km`/`computeSevereIndices` (10 m + 1000..700 hPa per SRH3; 10 m + 1000..850 per SRH1); Python `environment.srh_discrete` (10 m + 1000/925/850); `severe_stack.srh_from_hodograph` (profilo con quote, gate ≥4 nodi) | non e' un campo del dataset; calcolato da venti orari: best_match 100% livelli, ECMWF 0% | IMPLEMENTATO MA NON VALIDATO |
| DLS (shear) | HTML `computeSevereIndices`/`computeHailMetrics`/`indiciShear06`: sfc→500 hPa (proxy); `dls03` sfc→700; `shear01` sfc→850; Python `environment.ebwd` sfc→500; `severe_stack.bulk_shear` interpolato a 6 km se il profilo copre | 500 hPa AGL 2.147–5.763 m (mediana 5.286; 0/22.032 righe ≥6.000 m) | IMPLEMENTATO MA NON VALIDATO |
| EHI | HTML `computeEHI` = (CAPE/1000)(SRH3/150), gate CAPE≥100, SRH≥20 | calcolato 248/22.032 righe (gate CAPE, inverno); max 0,311 (canonico /160000: 0,291) | IMPLEMENTATO MA NON VALIDATO |
| SCP | HTML `calcSCPimproved` (variante locale); Python `environment.scp_env` (variante con CIN); canonico Thompson 2004 assente | 248 righe; ≥1: client 0/248, canonico 17/248; mediana 0,122 vs 0,349 | IMPLEMENTATO MA NON VALIDATO |
| STP | HTML `computeSevereIndices` (variante modificata, calcolata e NON consumata); Python `environment.stp_env` (corretto segno CIN) | 248 righe; mediane app 0,205 / env 0,094 / SPC-effective 0,081 | IMPLEMENTATO MA NON VALIDATO |
| SHIP | HTML `computeHailFromParams` (“ML-SHIP”, 44e6, cap mediterranei); Python `environment.ship_env` (42e6, cap US) | 248 righe con input; mediane 0,0046 / 0,0064 / SPC 0,0088 (max ~2,5x fra varianti) | IMPLEMENTATO MA NON VALIDATO |
| BRN | HTML `computeIndiciSperimentali` (CAPE/(0,5·shear²), shear **10 m→500 hPa**) | 22.032/22.032 best_match; ECMWF 0%; mediana 0 (CAPE 0), max 7,59 | IMPLEMENTATO MA NON VALIDATO (**proxy**, non BRN 0-6 km standard) |
| WMAXSHEAR | HTML `computeHailFromParams` (`hailMetrics.wmaxshear` = sqrt(2 CAPE)·dls sfc→500); `wmaxshear03` calcolato non consumato; Python `severe_stack.environment_layer` | 248 righe; max 932,4 / 465,9 m²/s² | IMPLEMENTATO MA NON VALIDATO |
| PWAT | diretto `total_column_integrated_water_vapour` (kg/m² = mm) | best_match 100%; ECMWF 100% **ma identico a best_match 22.032/22.032 (non indipendente)** | IMPLEMENTATO MA NON VALIDATO |
| LCL | HTML `computeLclApprox` = 125·(T−Td); Python `environment` `sb_lcl`; `severe_stack.environment_layer` | best_match 100% (T/Td 2 m); ECMWF 100% | IMPLEMENTATO MA NON VALIDATO |
| LFC | assente | non esposto da Open-Meteo; profilo T/Td/p insufficiente | **BLOCCATO DA DATI MANCANTI** |
| EL | assente | come LFC | **BLOCCATO DA DATI MANCANTI** |
| Theta-e | HTML `indiciThetaE850` (Bolton 1980 eq. 43 con T_L in forma T/Td), duplicato `ensThetaE` | best_match 100%; ECMWF 0%; min 287,3 / max 311,8 K | IMPLEMENTATO MA NON VALIDATO |
| Lapse rates | HTML `computeIndiciSperimentali` (850–700, 700–500), `computeHailFromParams` (700–500), `detectDownburst` (850–700); Python `environment.lr_700_500` | best_match 100%; ECMWF 0%; 850–700: −1,99…9,23 °C/km; 700–500: 3,17…8,95 °C/km | IMPLEMENTATO MA NON VALIDATO |
| MWPI | HTML `detectDownburst` (proxy: CAPE/100 + Γ(850–700, solo se ≥5,5) + (T−Td)850 − (T−Td)700) | solo Dev; CAPE<600 → mwpi=0; snapshot CAPE max 320 (BM) / 470 (ECMWF) → mai attivato | IMPLEMENTATO MA NON VALIDATO |
| Indici proprietari | SOI, SOI v2, MESH/SHI, VIL density, overhang, Bunkers RM/LM, overshooting top, classi grandine, score hail/downburst/convezione/temporale/mesociclone/vortici, probTornado Ingrosso, CAPE×DLS, Heat Index, Humidex, Wind Chill, fogScoreC | vedi `docs/INDEX_FORMULAS.md` §2 | 14 voci, tutte IMPLEMENTATO MA NON VALIDATO |

### 2.2 Altri indici presenti (non convettivi) e indici assenti

- **Termici/biometeorologici**: Heat Index (Rothfusz 1990), Humidex (Masterton & Richardson 1979), Wind Chill (Osczevski & Bluestein 2005), metrica `thermalrisk` (Dev). Snapshot invernale: Heat Index applicabile 0/22.032 righe (T<27 °C), Humidex −21,7…19,9, Wind Chill applicabile 10.411 righe (−29,3…9,7 °C).
- **Visibilita'/nebbia**: `fogScoreC` (0,55 saturazione + 0,25 calma + 0,20 umidita'), euristica dichiarata; il badge/fill nebbia usa la **visibilita'** prevista, non `fogScoreC`.
- **Radar severo (Python)**: SOI 0–100 (pesi 0,25/0,30/0,10/0,15/0,20), SOI v2 (base/hook/structure/ot/lightning, ambiente rimosso), MESH (Witt et al. 1998, 10 CAPPI), VIL density (Amburn & Wolf 1997), overhang (45/50 dBZ), Bunkers RM/LM (profilo con quote), OT (Bedka et al. 2010). La calibrazione SOI/MESH e' oggetto della sezione 3 del disciplinare (altro intervento): qui sono inventariati e dichiarati non validati.
- **Assenti**: Showalter (NON IMPLEMENTATO), LFC/EL/DCAPE (BLOCCATO DA DATI MANCANTI). Vedi `docs/INDEX_FORMULAS.md` §3.
- **Calcolati e non consumati**: STP, `probTornado` (Ingrosso 2023 Eq. 3), `wmaxshear03`, CAPE×DLS (`craven`) in `computeSevereIndices`; nessun riferimento a `.stp`/`probTornado`/`wmaxshear03` altrove nel client (verificato per ricerca testuale). Restano calcolati e non esposti.

---

## 3. Problemi trovati (con evidenza misurata)

Severita': **P1** = errore di formula/segno o etichetta scientificamente fuorviante; **P2** = divergenza fra implementazioni o limite dichiarabile; **P3** = igiene/documentazione. "FIX" = corretto in questo intervento (solo codice Python e test; HTML intatto). "PROPOSTA" = modifica client rimandata (HTML non toccato per il mandato).

### P1-1. STP: segno della CIN sbagliato in `environment.py` — **FIX**
- `scripts/radar_engine/phase2/environment.py::stp_env` calcolava il termine CIN come `(200 + sb_cin)/150` assumendo CIN **negativa**. Il docstring lo dichiarava ("CIN valore NEGATIVO come da convenzione Open-Meteo"), ma i dati reali sono l'opposto: **CIN sempre ≥ 0** (best_match 22.032/22.032: 0 negativi, 3.824 positivi, max 195; ECMWF 18.798/18.798: 0 negativi, 13.439 positivi, max 342; verificato 2026-12-29).
- Effetto: con CIN=+50 il termine vecchio valeva (200+50)/150 = **1,667** invece di (200−50)/150 = **1,000** (+66,7%); con CIN=+150 valeva 2,333 invece di 0,333 (×7); con CIN≥200 il termine restava >0 invece di annullarsi. Lo STP **cresceva con l'inibizione convettiva**. Il test esistente usava CIN=−100 nel fixture sintetico, quindi non lo vedeva.
- Correzione: `(CIN_TERM_OFFSET_SB - abs(float(sb_cin))) / CIN_TERM_DIVISOR_SB`, compatibile con entrambe le convenzioni di segno; docstring/modulo aggiornati; test aggiunti (simmetria ±50, CIN 150 vs 50, CIN 250 → 0, integrazione con payload CIN +100 = −100 → `stp=0,075`; 42 test verdi).

### P1-2. BRN presentato come BRN ma calcolato con shear 10 m–500 hPa — **PROPOSTA (dichiarato nel catalogo/doc)**
- `indiciShear06` (client) = |V(500 hPa) − V(10 m)|; `computeIndiciSperimentali` calcola `BRN = CAPE/(0,5·shear²)` con quello shear, etichettato "BRN (Bulk Richardson Number)" con riferimento "shear 0-6 km". Lo standard (Weisman & Klemp 1982) usa lo shear bulk **0–6 km AGL**.
- Misura: su 22.032 righe best_match, quota geometrica di 500 hPa meno elevazione = **2.147–5.763 m AGL** (mediana 5.286; p05 3.673; p95 5.675); **0/22.032 righe raggiungono 6.000 m AGL** (su 306/306 punti il 500 hPa non copre 6 km AGL). Il dataset punti non ha vento/geopotenziale sopra 500 hPa: il BRN standard **non e' calcolabile** dal dataset del client (i livelli 600/450 hPa esistono solo nella chiamata oraria del radar engine, non in `meteorisk-points.json`).
- Stato: sperimentale, non e' un gate della regola indici (dichiarato nel commento `RISK_LEVEL_THRESHOLDS.convIndices`); va rinominato "BRN proxy (shear 10 m–500 hPa)" nel pannello e nel glossario. Il gold test client (D5: CAPE 1500, shear 20 → BRN 7,5) resta valido come test della formula, non del significato 0–6 km.

### P1-3. SWEAT: gate 15 nodi assente e termine direzionale negativo non limitato — **PROPOSTA (gate 15 kt gia' dichiarato nel client)**
- Formula client: `12·Td850 + 20·(TT−49) + 2·f850 + f500 + 125·[sin(dd500−dd850)+0,2]`, con omissione dei termini Td850<0 e TT<49; **nessun gate sui 15 kt** (dichiarato in `reference` e glossario) e **nessun clamp del termine direzionale**.
- Misure su 22.032 righe best_match: termini direzionali negativi **4.620 (20,97%)**; `f850 < 15 kt` 8.910 (40,4%), `f500 < 15 kt` 321 (1,5%), almeno uno <15 kt **9.013 (40,91%)**, entrambi <15 kt 218 (1,0%). Valori client: **min −80,51, max 449,83**; variante "strict" (gate 15 kt + clamp termine negativo): **min 0, max 373,05**, con valore cambiato in **11.791/22.032 righe (53,5%)**.
- Varianti di letteratura: MetPy azzera S se dd850∉[130,250]°, dd500∉[210,310]°, dd500−dd850≤0, venti<15 kt; Haby azzera i termini negativi; NWS Glossary riporta la formula nuda. Qualunque variante scelta va dichiarata. Proposta: applicare gate 15 kt e clamp (o gate MetPy completo), aggiornare test 13214 e glossario.

### P1-4. CAPE/CIN/LI: parcel non documentato e modello sotto `best_match` non pubblicato — **PROPOSTA (dichiarazione)**
- Open-Meteo dichiara CAPE/CIN **mean-layer** per ICON/MeteoSwiss; per GFS/ECMWF la pagina della variabile non specifica il parcel; il contesto `nwp_environment_context.model` del radar engine riporta `model_id_not_published_by_provider (Open-Meteo best_match)`. Il dataset punti non contiene metadati di parcel.
- Il codice mescola le etichette: `environment.py` chiamava la CAPE "MLCAPE" e la passava a `stp_env(sb_cape=...)`; il client chiama "MUCAPE" la CAPE di SHIP ("ML-SHIP" altrove). **Non e' possibile distinguere SB/ML/MU ne' confrontare valori con parcel diversi senza segnalarlo** (§1.3).
- Azione: etichettare ovunque "CAPE del modello (parcel non documentato dal fornitore)"; nessuna conversione SB/ML/MU inventata. Il docstring di `environment.py` e' stato corretto (non afferma piu' "MLCAPE").

### P1-5. Etichette "0-6 km" e "0-3 km" su shear/SRH non standard; livelli sotto il suolo usati nel client — **PROPOSTA (client) + FIX (Python)**

| Oggetto | Etichetta | Calcolo reale | Misura |
| :--- | :--- | :--- | :--- |
| `computeSevereIndices.shear06` | "0-6 km bulk shear" | \|V(500 hPa) − V(10 m)\| | profondita' reale 2.147–5.763 m AGL; 0/22.032 righe a 6 km |
| `computeSevereIndices.dls03` | 0-3 km | \|V(700 hPa) − V(10 m)\| | top 700 hPa ASL, non interpolato a 3 km AGL |
| `computeSevereIndices.srh3` | SRH 0-3 km | integrale discreto 10 m + 1000..700 hPa | top 700 hPa ASL, non interpolato; nessun gate numero nodi (puo' integrare con 2 nodi) |
| `computeSevereIndices.srh1` | SRH 0-1 km | 10 m + 1000..850 hPa | top 850 hPa ≈1,5 km ASL, non 1 km AGL |
| `environment.py srh_0_3` | SRH 0-3 km | 10 m + 1000/925/850 hPa | top **850 hPa ≈1,5 km ASL**: dichiarato ora in `flags.srh_0_3_top_hpa=850` e `srh_0_3_note` (valore invariato per non cambiare il prodotto) |
| `severe_stack.environment_layer` | shear 0-6 / SRH 0-3 | profilo con quote, gate ≥4 nodi; fallback `ebwd` sfc–500 (reference gia' dice "proxy 0-5.5 km") | coerente; il profilo `wind_profile_nodes` mescolava 10 m AGL con quote ASL — **FIX** sotto |

- **Livelli sotto il suolo nel client**: 850 hPa sotto la quota del punto in **2.243/22.032 righe (10,18%) su 36/306 punti** (T/vento 850 hPa comunque presenti e usati in K/TT/θe/lapse/SRH); 700 hPa sotto suolo in 72 righe (0,33%). Il client usa livelli estrapolati sotto terra senza filtro; proposta: scartare i livelli con quota <= `store.elevation` come ora in `environment.py`.
- **Gate CAPE≥100** in `computeSevereIndices`: con CAPE<100 restituisce shear/SRH/SCP null. Nello snapshot invernale **21.784/22.032 righe (98,87%)** hanno CAPE<100 o mancante → gli indici cinematici sono calcolati solo su **248 righe**. E' un limite per ambienti HSLC italiani (CAPE 50–99 J/kg) e va dichiarato (proposta: calcolare shear/SRH indipendentemente dalla CAPE).
- **`mesocycloneEnvironment` contraddice il commento 1.2.4.69**: il commento dice "L'EHI NON E' PIU' UN GATE, e' SOLO DISPLAY ... Il gate resta il solo SCP>=1.0", ma la funzione (righe 40215–40223 della baseline 1.3.2.27) usa `(scp >= 1.0 || ehi >= 0.5)` con `ehi = computeEHI(...)`. Contraddizione codice/documentazione: proposta di allineare (decisione di prodotto) e testare.
- **`wind_profile_nodes` quote miste** (Python): il nodo di superficie era a 10 m AGL, i livelli a quota **ASL**; `bunkers_rm_lm` richiede un profilo che parta da ≤500 m e arrivi a ≥6.000 m. Su un punto a 3.000 m il profilo 450 hPa (~6,3 km ASL) risultava "0-6 km" pur coprendo ~3 km AGL. **FIX**: `parse_environment` legge `payload["elevation"]` (verificato live: Open-Meteo restituisce `"elevation": 241.0` per il punto di prova), `wind_profile_nodes(..., terrain_elevation_m=...)` sottrae l'elevazione e scarta i livelli ≤ suolo; `evaluate_environment` aggiunge `terrain_elevation_m`, `flags.profile_height_reference`, `profile_height_references`; se `elevation` manca, comportamento storico + flag `mixed_surface_agl_levels_asl`. `h20_from_profile_m` e i nodi di temperatura restano ASL (i CAPPI DPC sono ASL). Test aggiunti (profilo AGL, scarto 850 hPa sotto suolo a 1.500 m, top <6.000 m).

### P2-1. Tre varianti di SCP nello stesso prodotto — **PROPOSTA**
- Canonica Thompson et al. (2004): `(MUCAPE/1000)·(SRH0-3/50)·(SH0-6/20)`.
- Client `calcSCPimproved`: `(CAPE/1000)·f_shear·f_srh`, `f_shear=0` se shear<10 altrimenti `min(shear/20,1)`; `f_srh=0` se SRH<50 altrimenti `min(SRH/100,1.5)` (SRH/100 = **meta'** del canonico, tetti e gate locali; commento nel codice: "SCELTA LOCALE NON CALIBRATA").
- `environment.scp_env`: `(CAPE/1000)·(SRH/50)·(EBWD/20)·min(40/|CIN|, 4)` (termine CIN assente in Thompson 2004; CIN mancante → 1,0 neutro).
- Misura (248 righe con CAPE≥100 e indici cinematici): client mediana **0,122**, max 0,435, SCP≥1 in **0/248**; canonico mediana **0,349**, max 1,505, ≥1 in **17/248**; valore cambiato in **246/248** righe. Il gate "SCP≥1" del client e' tarato sulla variante /100 e non e' confrontabile con la letteratura: da dichiarare nel tooltip/glossario (o allineare e ricalibrare).

### P2-2. STP divergente fra client, Python e SPC — **PROPOSTA**
- SPC operativo ("STP (CIN)"): `(mlCAPE/1500)·(ESRH/150)·(EBWD/12)·((2000−mlLCL)/1000)·((mlCINH+200)/150)`; "STP fixed": `sbCAPE/1500`, SRH 0-1/150, shear 0-6/20, senza CIN (pagina SPC consultata 2026-12-30).
- Client: `(CAPE/1000)·min(SRH3/50,2)·min(shear/20,1)·clamp((2000−LCL)/1000)·clamp((200−|CIN|)/150)`, gate shear≥10 e SRH≥50; calcolato e **mai consumato**; non e' lo STP canonico (CAPE/1000, SRH 0-3/50, tetti).
- `environment.stp_env`: `(CAPE/1500)·((2000−LCL)/1000)·(SRH1/150)·(EBWD/20)·((200−|CIN|)/150)`; LCL Lawrence, SRH1 proxy 10 m–925, EBWD proxy sfc–500, BWD/20 invece di /12.
- Misura (248 righe): mediane **0,205** (app) / **0,094** (env) / **0,081** (SPC-effective); max 0,62 / 0,74 / 0,31. Da non esporre come STP; se esposto usare SPC e dichiarare i proxy.

### P2-3. SHIP: due denominatori e due set di cap — **PROPOSTA**
- SPC documenta **44.000.000** (pagina "Significant Hail Parameter (SHiP)") e **42.000.000** (help mesoanalisi), con cap MR [11, 13,6] g/kg, shear [7, 27] m/s, T500 portata a −5,5 °C, correzioni CAPE<1300, LR<5,8, freezing<2400.
- Client: 44e6, ma cap "mediterranei" dichiarati MR [7, 13,6] e shear [7, 30]; `environment.py`: 42e6 con cap US [11,13,6]/[7,27].
- Misura (248 righe): mediane **0,0046** (client) / **0,0064** (env) / **0,0088** (SPC 44e6); max 0,0437 / 0,0719 / 0,1108 (fino a ~2,5×). Nei dati invernali il cap MR=7 del client alza i valori in ambiente secco; il cap shear 30 non compensa. Commento client "se SHIP > 0.8" vs codice `ship > 1.0` (P3).
- La classifica dimensionale (WMAXSHEAR_adj 300/500/1000/1500/2000 → 10/20/35/50/80 mm; `fzlPenalty` 4000–4500 m; melting gate >4500 m; `codeBoost` 1,2) e' **interamente SCELTA INGEGNERISTICA** non validata (dichiarato).

### P2-4. EHI: divisore 150 vs 160, gate 0 vs null, contraddizione sul gate — **PROPOSTA**
- `computeEHI` = `(CAPE/1000)·(SRH3/150)` con gate CAPE≥100 e SRH≥20 → **0** (non null) sotto soglia; canonico `(CAPE·SRH)/160.000`. Misura su 248 righe: client max 0,311 / mediana 0,081 / 234 righe >0; canonico max 0,291 / mediana 0,076 / min −0,0045 (SRH negativa, non clampata nel riferimento) (rapporto 150/160 = 0,9375 → +6,7% sul client dove il gate passa; dato in `index_audit_snapshot.json` → `cross_implementation.ehi`).
- Contraddizione `mesocycloneEnvironment` (P1-5). Soglie EHI 0,5/1,5 (De Martin 2020, citate nel codice) non validate localmente.

### P2-5. MWPI: proxy 700 hPa, gate Γ≥5,5, `0` ambiguo, nessun test dedicato — **PROPOSTA**
- `detectDownburst`: `mwpi = CAPE/100 + (Γ se ≥5,5 altrimenti 0) + (T−Td)850 − (T−Td)700`; 670 hPa sostituito da 700 hPa (proxy dichiarato); `mwpi = 0` quando CAPE<600 (0 = "non calcolato", non "MWPI nullo"); `z700/z850` fallback silenzioso a 3.000/1.500 m se mancano. Sutura Pryor (2010): CAPE/100 + Γ(850–670) + (T−Td)850 − (T−Td)670. Snapshot invernale: CAPE max 320/470 < 600 → mai attivato. Solo Dev. Nessun test dedicato trovato (`index_catalog` formula_check = "VERIFICATO SOLO IL RIFERIMENTO").

### P2-6. Indici termici e nebbia: formule verificate, dominio e soglie non italiani — **PROPOSTA**
- Heat Index (Rothfusz): verificato su esempio NWS 90 °F / 70% → 41,07 °C (105,9 °F); sotto 27 °C ritorna T (0/22.032 righe applicabili nello snapshot invernale). Soglie 27/32/41/54 °C = categorie NWS, non validate in Italia. Usato solo nella metrica termica Dev, **non** nel badge caldo (che usa Tmax secca).
- Humidex: 30 °C / Td 20 °C → 37,58 (verificato); soglie 30/35/40/46 = canadesi.
- Wind Chill: 0 °C / 20 km/h → −5,24 °C; −5 °C / 30 km/h → −13,00 °C (verificati); valido per T≤10 °C e V>4,8 km/h; soglie −27/−39/−47/−55 °C = canadesi; 10.411 righe applicabili nello snapshot (−29,3…9,7 °C).
- `fogScoreC`: pesi 0,55/0,25/0,20 e soglie 1/4 °C, 4/22 km/h, 80/100% = SCELTA INGEGNERISTICA; il file contiene **due definizioni identiche** di `fogScoreC` (P3); la colorazione richiede score≥75, vento≤4 km/h, RH≥95% nella stessa ora; le fasce 25–49 e 50–74 sono di fatto irraggiungibili come "punteggio pubblicato" perche' il valore che qualifica e' solo ≥75 (vedi anche `work_riskthr`).

### P2-7. PWAT ECMWF identico a best_match: non e' un dato indipendente — **MISURATO, PROPOSTA (etichetta)**
- Confronto stesso punto/ora: `total_column_integrated_water_vapour` best_match == ecmwf_ifs in **22.032/22.032 righe (100%)**; CAPE identica 14.745/22.032 (66,9%, in gran parte zeri; r di Pearson 0,448; differenza media BM−ECMWF −8,79 J/kg); CIN identica 4.456/18.798 (23,7%; r 0,071; diff media −14,72 J/kg); T2m identica solo 728/22.032 (3,3%).
- Verifica live 2026-12-30 su API Open-Meteo (lat 45.555, lon 8.346): `models=best_match` e `models=ecmwf_ifs` restituiscono **la stessa serie PWAT** (12,1/12,5/12,8/12,5 mm) ma T2m diversa (−1,6… vs +0,6…). Quindi il fornitore stesso restituisce lo stesso PWAT per i due modelli: **PWAT "ECMWF" non e' una verifica indipendente di PWAT best_match**. Da dichiarare in UI/Fonti.

### P2-8. K-index: sorgente sempre null, calcolo client, modello hardcoded — **PROPOSTA minima**
- `k_index` Open-Meteo: 0/22.032 su best_match e 0/22.032 su ECMWF. Il client lo calcola da T/Td 850/700/500 (22.032/22.032 best_match; ECMWF 0% perché mancano i livelli). `riskApplyIndicesToHailMetrics` imposta `kIndexSource='calcolato'` (corretto). In `computeDayMaxForStore` e `computeAggregateForStore` la chiamata `riskIndiciFromHourly(hourly, ix, 'best_match')` passa la stringa `'best_match'` anche sugli store ECMWF: oggi senza effetto (ECMWF non ha livelli) ma il `null_reason` sarebbe `pressure_levels_missing` invece di `ecmwf_pressure_levels_missing` (P3).

### P2-9. Theta-e: due forme T_L e due Magnus nel client — **VERIFICATO EQUIVALENTE, P3**
- `indiciThetaE850` usa `T_L = 1/(1/(TdK−56)+ln(TK/TdK)/800)+56`; `bolton_tl_eq15` = `55+2840/(3.5 ln T − ln e − 4.805)`. Su **22.032 coppie reali** (T/Td 850 hPa): differenza massima T_L **0,0265 K**, theta-e **0,00141 K** → approssimazione accettabile e verificata (non e' un errore). `ensThetaE` duplica la formula con Magnus 17,271/237,7 invece di 17,67/243,5 (P3: unificare).

### P2-10. Geopotenziale→geometrico: approssimazione 1.00122 — **VERIFICATO, P3**
- `geoToMetres` / `geo_to_metres`: `H = R·G/(1.00122·R − G)` con R=6.371.000 m; formula standard NWS `H = R·G/(R−G)` con R=6.356.766 m. Scostamento massimo nel range usato: **7,14 m a 5.840 m** (~0,12%); sul lapse rate 850–700 (spessore ~1,5 km) ~0,01–0,02 °C/km. Accettabile; dichiarato.

### P3-1. Igiene minore
- `fogScoreC` definita due volte identiche nel client; `computeHailFromParams` commento "SHIP > 0.8" vs codice `> 1.0`; `display` STP/probTornado/wmaxshear03/craven mai usati; commento `calcSCPimproved` cita `/100` correttamente; `environment.py` flag `freezing_correction_applied` era condizionato a `scp is not None` invece di `ship is not None` (**FIX**); `environment.py` docstring diceva "formula SPC" per SCP con termine CIN non canonico (corretto il docstring); `parse_environment` non leggeva `elevation` (**FIX**).
- `severe_stack.py` `bunkers_layer` usa `wind_profile`; dopo il FIX le quote sono AGL quando il payload porta `elevation`, quindi il gate 0–6 km diventa reale (su montagna il profilo può non coprire 6 km → `null_reason=wind_profile_incomplete_0_6km`, comportamento onesto).

---

## 4. Controllo unita'/segni/interpolazione (§1.2)

| Controllo | Esito misurato | Riferimento |
| :--- | :--- | :--- |
| Conversioni km/h→m/s, km/h→kt | verificate su casi noti (20 m/s da 72 km/h, 20 kt da 37,04 km/h; SWEAT 494,7556) | `test_index_audit.py`, test client 13214 |
| Direzione vento "da" e convenzione u,v | u=−V sin, v=−V cos; 270° → u=+V (verificato); `uv_to_wind_ms(10,0)` → 270° | test |
| Kelvin/Celsius | T_L in K da T+273,15; theta-e in K (332,94 K caso noto); K/TT/lapse in °C | test |
| hPa/Pa | tutti hPa; e in hPa; nessun Pa | ispezione + test |
| Segno CIN | **dato reale ≥0** (0 negativi); STP corretto con abs; CIN penalty client gia' usava abs | audit + test |
| Segno LI | convenzione standard (negativo = instabile); client usa `li < -4`, `-li/9` (coerente); ECMWF null | ispezione |
| Ordinamento livelli | `levels03/06` in quota crescente (1000→700/500 + sfc); corretto; livelli sotto il suolo non filtrati nel client (P1-5) | ispezione + audit |
| Geopotenziale/quote | `geoToMetres` 1.00122 (diff max 7,14 m); AGL/ASL corrette in Python dopo FIX; client mescola ASL e AGL | audit |
| Interpolazione verticale | nessuna interpolazione a 6 km/3 km AGL nel client; `levelsAGLTable` interpola in log-p tra 1000/850/700/500 per la media Bunkers | ispezione |
| Condizioni limite | K/TT/Td mancanti → null con motivo; BRN shear 0 → `shear_zero`; SWEAT termini omessi Td<0/TT<49; PWAT ECMWF null con `ecmwf_pwat_missing`; theta-e e≥p → null; lapse spessore ≤0,1 km → null | test + audit null_reason |
| Coerenza theta-e T_L | 0,0265 K (T_L) / 0,00141 K (theta-e) su 22.032 coppie | audit |
| Unita' SWEAT | nodi (km/h / 1,852), non km/h o m/s | test |

**Null_reason misurati (snapshot 2026-12-29)**: su ECMWF tutti gli indici a pressione (K, TT, SWEAT, theta-e, BRN, lapse 850–700, lapse 700–500) = 22.032/22.032 `ecmwf_pressure_levels_missing`; PWAT presente 22.032/22.032 su ECMWF (ma identico a best_match); su best_match 22.032/22.032 calcolabili (nessun null) per i 7 indici a pressione + PWAT. Per gli indici "severe" del client: 21.784/22.032 righe con `cape_below_100_or_missing`, 0 con `pressure_levels_missing`, 248 calcolate.

---

## 5. Profilo atmosferico (§1.3): classificazione per indice

| Indice | Origine del calcolo | Tipo (§1.3) | Note |
| :--- | :--- | :--- | :--- |
| CAPE, CIN, LI | modello NWP via Open-Meteo | **profilo modellistico** (fornito dal modello, non verificabile livello per livello) | parcel **non documentato**; metodo di integrazione non esposto; livelli mancanti non esposti; non distinguibile SB/ML/MU |
| K-index, Total Totals, SWEAT, theta-e 850, lapse 850–700 / 700–500 | livelli 850/700/500 hPa del modello (best_match) | **profilo modellistico** su 3 livelli di pressione | Td da dew point di livello o Magnus da RH; 850 hPa sotto suolo su 36/306 punti (T/vento estrapolati) |
| PWAT | campo integrato del modello | **profilo modellistico** (integrale fornitore) | ECMWF identico a best_match |
| BRN (client) | CAPE + vento 10 m/500 hPa | **calcolo approssimato** (proxy) | non 0–6 km; standard non calcolabile dal dataset punti |
| shear 0-6, SRH 0-3, SRH 0-1 (client) | venti a livelli di pressione + geopotenziale | **calcolo approssimato** | livelli fissi, nessuna interpolazione a quota AGL; sotto suolo non filtrati |
| STP, SCP, SHIP, EHI, WMAXSHEAR (client) | compositi degli input sopra | **calcolo approssimato** | formule modificate dichiarate in parte; vedi §3 |
| LCL | 125·(T2m−Td2m) | **calcolo approssimato** | Lawrence 2005; non LCL di parcel di profilo |
| MWPI | proxy 700 hPa, Γ con gate 5,5 | **calcolo approssimato** | non attivato nello snapshot |
| Showalter, LFC, EL, DCAPE | — | **calcolo non disponibile** | vedi `INDEX_FORMULAS.md` §3 |
| CAPE/CIN/LI su ECMWF | — | **non disponibile** | LI/CIN/livelli mancanti (ECMWF: CIN 85,3%, LI 0%, pressione 0%) |
| Indici radar (MESH, VIL density, overhang, OT, SOI) | radar/satellite | **osservazione radar/satellite** (non sounding) | non validati; MESH non e' misura al suolo |

**Parcle CAPE/CIN**: il disciplinare chiede di verificare surface-based, mixed-layer, most-unstable, profondita' di mixing, metodo di integrazione, trattamento livelli mancanti, definizione LCL/LFC/EL. **Nessuna di queste informazioni e' disponibile nel dataset**: Open-Meteo non pubblica il parcel per tutte le variabili (solo ICON documenta mean-layer), non pubblica LFC/EL (mancano i campi) ne' il metodo di integrazione. Non e' stato quindi calcolato alcun valore con parcel alternativi (nessun confronto fra parcel diversi e' stato fatto ne' presentato).

---

## 6. BRN — verifica specifica (§1.4)

- **Standard**: BRN = CAPE / (0,5·U²) con U = **shear bulk 0–6 km AGL** (Weisman & Klemp 1982; il BRN e' usato per distinguere regimi di celle: BRN≈10-50 equilibrio, <10 shear-dominato, >50 galleggiamento-dominato).
- **Implementazione client**: `indiciShear06` = |V(500 hPa) − V(10 m)|; `brnVal = cape/(0,5·shear06²)`; fonte dichiara "shear calcolato come in computeSevereIndices". **Non** e' lo shear 0–6 km standard: 500 hPa si trova a **2.147–5.763 m AGL** (mediana 5.286) e **0/22.032 righe** coprono 6.000 m AGL; a 3.216 m di quota il 500 hPa e' a 2.466 m AGL.
- **Standard calcolabile?** NO con il dataset `meteorisk-points.json`: mancano vento e geopotenziale sopra 500 hPa (nessun 600/450 hPa nel dataset punti; il radar engine li chiede solo nella chiamata ambiente oraria). Il BRN 0–6 km standard e' **BLOCCATO DA DATI MANCANTI** lato client.
- **Classificazione**: il BRN del pannello e' un **proxy sperimentale** (shear 10 m–500 hPa); valore misurato: mediana 0 (CAPE 0), max 7,59 (su 22.032 righe best_match). La regola `convIndices` lo tratta come descrittore, non gate (coerente con "non presentarlo come BRN standard" del §1.4 se l'etichetta viene corretta).
- **Azione**: mantenuto disponibile ed etichettato sperimentale; formula testata (D5: 1500/(0,5·20²)=7,5); proposto il rinominamento UI "BRN proxy (shear 10 m–500 hPa)". Nessuna soglia BRN usata come gate.

---

## 7. Soglie meteorologiche (§1.5)

Nessuna soglia e' stata calibrata su un dataset italiano etichettato: restano **riferimenti bibliografici o scelte ingegneristiche**. Nessuna soglia geografica arbitraria e' stata introdotta; le soglie regionali italiane citate (Puglia/Toscana/Liguria/ER) riguardano gli avvisi al suolo, non gli indici. Registro completo delle soglie degli indici:

| Indice / famiglia | Soglie in uso (dove) | Origine dichiarata | Stato |
| :--- | :--- | :--- | :--- |
| K-index | <20 stabile, 20-30, 30-40, >40 (glossario); gate ≥30 (`convIndices.kMin`) | Miller (1972)/George (1960), riferimento USA | indicativa, non validata in Italia |
| Total Totals | <44, 44-49, 50-54, ≥55 (glossario); gate ≥50 | Miller (1972), USA | indicativa, non validata |
| SWEAT | <250 basso, 250-300, ≥300 (glossario); gate ≥250 | Miller (1972), USA | indicativa, non validata; gate 15 kt assente |
| PWAT | <20 secco, 20-30 umido, ≥30 molto umido, >45-50 estremo (glossario); gate ≥25 mm | indicativa (non da studio italiano) | indicativa, non validata |
| Theta-e 850 | <320 bassa, 320-330 moderata, ≥330 elevata (glossario); gate ≥330 K | Bolton (1980) per la formula; soglie indicative | indicativa, non validata |
| Lapse rate 850–700 / 700–500 | <5,5 / 5,5-7,0 / >7,0; <6,0 / 6,0-7,5 / >7,5; gate 5,5 e 6,0; downburst lr≥5 e 6,0; SHIP correzione <5,8 | glossario + SPC SHIP (5,8) | indicative / SPC non locale |
| BRN | <10 shear dominante, 10-50 equilibrio, >50 shear debole | Weisman & Klemp (1982), USA | riferimento, non gate |
| CAPE | gate 100 (severe/hail), 150 (vortici/HSLC), 200-250 (conv), 500, 600 (downburst), 800 (saturazione Westermayer 2017), 1000/1500/2500 (metriche storiche), 1300/1500 (SHIP/STP) | SPC/NWS + Westermayer 2017 + Taszarek; 800 citato | soglie letterarie/USA, non validate in Italia |
| CIN | >100 e >150 (capanne), 200-350 (penalita' continua 100→350), 200 (STP), 150 (conv index) | ingegneristica | scelta ingegneristica dichiarata |
| Shear | ≥5 (hail gate), 10 (SCP/STP gate), 15 (vortici/MWPI), 18 (organizzazione/HSLC), 20/27/30 (SHIP/STP/SCP), 25 (SHIP cap) | Thompson/Taszarek/SPC + cap mediterranei client | letteratura + scelte locali dichiarate |
| SRH 0-3 / 0-1 | 20 (EHI gate), 50 (SCP/STP gate), 80 (vortici/organizzazione), 100 (organizzazione/EHI), 150 (STP), 250 (conv index) | Thompson/Ingrosso/Taszarek | letterarie, non locali |
| LCL | ≤1000/1500 m (vortici; 2500 m nov-feb), 2000 m (STP), 2400 m (SHIP freezing correction) | Pucik 2015 / Taszarek / SPC | riferimento + stagionalita' empirica |
| SCP | ≥1 (mesociclone/organizzazione) | Thompson 2004, ma applicata alla variante /100 del client | non confrontabile con il canonico; non validata |
| EHI | >0,5 (forte), >1,5 (estremo), gate 0,5 in `mesocycloneEnvironment` | De Martin et al. 2020 (citato), studio preTEMP | citazione non verificata nel repo; non validata |
| WMAXSHEAR | 300/500/1000/1500/2000 (classi grandine), 600 (mesociclo), 800 (organizzazione; Taszarek 2017/2020), 1200 (saturazione) | Taszarek + scelte ingegneristiche per la grandine | 800 letteraria; classi grandine ingegneristiche |
| SHIP | >1,0 (boost small-medium→medium-large; il commento del codice cita >0.8: disallineamento P3); correlato alle classi WMAXSHEAR | SPC (SHIP>1 favorevole a grandine significativa) | riferimento SPC; varianti non locali |
| MWPI | Γ≥5,5, CAPE≥600 | ingegneristica/proxy | scelta ingegneristica |
| Downburst score | 0,34 / 0,50 / 0,68 / 0,84; sCape 2600 J/kg; WBZ 2200–4500 m | Miglietta 2025 (contesto) + ingegneristica dichiarata | non calibrata (no ROC) |
| Hail score/dimensioni | 10/20/35/50/80 mm; FZL penalty 4000–4500; melting gate >4500; code boost 96/99 1,2 | ingegneristica dichiarata ("categorie non validate in Italia") | non validata |
| Heat Index / Humidex / Wind Chill | 27/32/41/54 °C; 30/35/40/46; −27/−39/−47/−55 °C; domini T/RH/V | NWS (USA), Environment Canada | non validi per l'Italia senza verifica |
| fogScoreC | pesi 0,55/0,25/0,20; DPD 1–4 °C; vento 4–22 km/h; RH 80–100%; qualificazione ≥75, V≤4, RH≥95 | ingegneristica (campione METAR insufficiente dichiarato) | non validata |
| SOI / MESH / VIL density / overhang / OT | SOI bande 50/65/80; VILd 3,5 g/m³; overhang 45/50 dBZ; OT 3+ pixel; MESH nessuna soglia locale | letteratura (Amburn&Wolf; Witt; Bedka) + ingegneristica | da calibrare nella sezione 3 |

**Conclusione §1.5**: le soglie statunitensi (K/TT/SWEAT/BRN/CAPE/SCP/STP/SHIP/Heat Index) sono usate come **riferimenti orientativi o scelte ingegneristiche**, non come soglie validate per l'Italia; le soglie "italiane" citate (De Martin 2020, Ingrosso 2020, Miglietta 2025) non sono verificate nel repository ne' validate su un dataset etichettato. Tutto e' dichiarato nei campi `reference`/`thresholds` e in questo audit; nessuna soglia geografica arbitraria e' stata introdotta.

---

## 8. Correzioni implementate e modifiche

**Solo codice Python + test + documentazione; HTML, VERSION, sw.js, workflow, dati non toccati.**

| File | Azione | Contenuto |
| :--- | :--- | :--- |
| `scripts/radar_engine/phase2/environment.py` | UPDATE | (a) `stp_env`: CIN come magnitudine (`200 - |CIN|`), docstring/modulo corretti; (b) `parse_environment` legge `elevation`; (c) `wind_profile_nodes(..., terrain_elevation_m)` quote AGL + scarto livelli ≤ suolo; (d) `evaluate_environment` usa l'elevazione, aggiunge `terrain_elevation_m`, `flags.profile_height_reference`, `profile_height_references`, `srh_0_3_top_hpa`, `srh_1km_top_hpa`, `srh_0_3_note`; (e) `freezing_correction_applied` legato a `ship`; (f) docstring SCP/STP/SHIP/parcel onesti |
| `scripts/quality/index_formulas.py` | ADD | Riferimenti puri testati (canonici + varianti) |
| `scripts/quality/index_catalog.py` | ADD | Catalogo 44 indici, schema `meteorisk.index_catalog/1`, verifica ancore (109/109) |
| `scripts/quality/index_audit.py` | ADD | Audit deterministico su dataset punti (`meteorisk.index_audit/1`) |
| `scripts/tests/test_index_audit.py` | ADD | 24 test (catalogo, formule, casi noti, audit sintetico, snapshot reale) |
| `scripts/tests/test_environment.py` | UPDATE | +5 test (CIN magnitudine, profilo AGL, elevazione, CIN positivo end-to-end) |
| `docs/INDEX_FORMULAS.md` | ADD | Schede tecniche 44 indici (generato dal catalogo) |
| `docs/SCIENTIFIC_INDEX_AUDIT.md` | ADD | Questo audit |
| `docs/INDEX_VALIDATION_REPORT.md` | ADD | Report di validazione (misure, cosa manca, §14) |
| `docs/README.md` | UPDATE | Indice documentazione: 3 nuove voci |

**Funzionalita'**: nulla rimosso o ridenominato; gli 8 indici del pannello sperimentale, tutti gli indici della logica rischi, le metriche e il radar severo restano disponibili. Le uniche variazioni di comportamento sono nel radar engine Python: STP con CIN corretta (prima cresceva con CIN), profilo vento in AGL dove il fornitore fornisce `elevation` (Bunkers può diventare null su montagna se non copre 6 km AGL: comportamento onesto), flag `freezing_correction_applied` corretto.

---

## 9. Proposte per il client (HTML non modificato — passo successivo)

Priorita' suggerite per una release client successiva (tutte con test da aggiornare):

**P0**
1. BRN: rinominare etichetta e glossario in "BRN proxy (shear 10 m–500 hPa)" e non chiamare 0–6 km lo shear; mostrare la profondita' reale se disponibile.
2. Shear/SRH: etichettare "shear 10 m–500 hPa (proxy)" e "SRH 10 m–700 hPa (proxy)"; filtrare i livelli di pressione sotto suolo con `store.elevation`; gate minimo nodi SRH; togliere il gate CAPE≥100 dal calcolo di shear/SRH (o dichiararlo).
3. SWEAT: applicare gate 15 kt e clamp del termine direzionale negativo (o gate MetPy completo) e aggiornare glossario/test; in alternativa dichiarare nel valore che il gate non e' applicato.
4. CAPE/CIN/LI: dichiarare "parcel non documentato dal fornitore" e "ECMWF non disponibile"; non usare l'etichetta MUCAPE/MLCAPE in modo assertivo.
5. `mesocycloneEnvironment`: allineare codice e commento 1.2.4.69 sull'EHI (solo SCP≥1 oppure aggiornare commento e test).
6. PWAT: dichiarare che il PWAT ECMWF fornito e' identico a best_match (non indipendente).

**P1**
7. SCP: dichiarare la variante locale /100 nel tooltip/glossario (o allineare al canonico e ricalibrare); non usare "SCP≥1" senza la variante.
8. STP: non esporre; se esposto usare formula SPC e dichiarare i proxy (SRH1/LCL/sfc-500).
9. SHIP: uniformare denominatore/cap fra client e `environment.py` o dichiarare la differenza; correggere il commento ">0.8" in ">1.0".
10. EHI: denominatore canonico 160000 o dichiarare 150000; restituire null (non 0) sotto gate.
11. MWPI: null distinto da 0 quando CAPE<600; etichettare proxy 700 hPa e gate Γ≥5,5.
12. Heat Index: restituire null sotto 27 °C (invece di T); rimuovere duplicato `fogScoreC`; unificare `ensThetaE` su Magnus 17,67/243,5.
13. `riskIndiciFromHourly` chiamato con `'best_match'` fisso: passare il modello dello store.
14. K-index/TT/SWEAT/θe/BRN/lapse nel pannello: aggiungere nota che i valori sono sperimentali e non validati (gia' presente come badge) e che le soglie sono indicative (gia' presente).

---

## 10. Stato di validazione (§14) — sintesi

| Ambito | Stato §14 | Evidenza |
| :--- | :--- | :--- |
| Catalogo, schede tecniche, formule di riferimento, audit, test | **COMPLETATO E VERIFICATO** | 42 test mirati verdi (19 in `test_index_audit.py` + 23 in `test_environment.py`, di cui 5 nuovi), 188 test nel set allargato, `py_compile` 410/410, ancore 109/109; test client `.mjs` 13214 PASS |
| Correzione segno CIN (`environment.stp_env`) | **COMPLETATO E VERIFICATO** | test unitari e integrazione; nessun run radar reale eseguito in questa sessione (limite dichiarato) |
| Correzione profilo vento AGL (`environment.py`) | **COMPLETATO E VERIFICATO** | test unitari; nessun run radar reale eseguito |
| Validazione scientifica degli indici contro osservazioni (§1.6) | **BLOCCATO DA DATI MANCANTI** | nessun dataset etichettato di eventi severi allineato a sounding/profilo; vedi `INDEX_VALIDATION_REPORT.md` |
| Etichette client BRN/shear/SRH/SWEAT, gate EHI, SCP/STP/SHIP UI | **NON IMPLEMENTATO** (proposta; HTML non toccato per mandato) | §9 |
| Showalter | **NON IMPLEMENTATO** | §2.2 |
| LFC, EL, DCAPE | **BLOCCATO DA DATI MANCANTI** | §2.2, `INDEX_FORMULAS.md` §3 |
| Calibrazione SOI/MESH | **NON IMPLEMENTATO** (fuori perimetro: sezione 3 del disciplinare) | dichiarato |
| **Sintesi intervento** | **PARZIALMENTE IMPLEMENTATO** | deliverable e correzioni Python fatti; proposte client e validazione residua |

---

## 11. Riferimenti bibliografici (usati nel codice e nell'audit)

- Miller, R. C. (1972). *Notes on analysis and severe-storm forecasting procedures of the Air Force Global Weather Central*. AFGWC Tech. Rep. 72-1 (K-index, Total Totals, SWEAT).
- George, J. J. (1960). *Weather Forecasting for Aeronautics*. Academic Press (K-index).
- Bolton, D. (1980). The computation of equivalent potential temperature. *Mon. Wea. Rev.* 108:1046–1053 (eq. 15, eq. 43).
- Lawrence, E. N. (2005). The relationship between relative humidity and the dewpoint temperature in moist air. *Bull. Amer. Meteor. Soc.* 86:1837 (LCL ≈ 125·(T−Td)).
- Weisman, M. L., & Klemp, J. B. (1982). The dependence of numerically simulated convective storms on vertical wind shear and buoyancy. *Mon. Wea. Rev.* 110:504–520 (BRN).
- Davies-Jones, R. (1990). Test of helicity as a tornado forecast parameter. *Preprints, 16th Conf. on Severe Local Storms*, AMS (SRH).
- Bunkers, M. J., Richardson, Y. P., Thompson, J. A., Hart, R. L., & Markowski, P. M. (2000). Predicting supercell motion using a new hodograph technique. *Wea. Forecasting* 15:61–79.
- Taszarek, M., Brooks, H. E., & Czernecki, B. (2017). Sounding-derived parameters associated with convective storms in Poland. *Mon. Wea. Rev.* 145:1511–1528 (WMAXSHEAR; riferimento europeo).
- Thompson, R. L., Edwards, R., Hart, J. A., Elmore, K. L., & Markowski, P. (2003). Close proximity soundings within supercell environments obtained from the Rapid Update Cycle. *Wea. Forecasting* 18:1243–1261 (STP).
- Thompson, R. L., et al. (2004). An update to the supercell composite and significant tornado parameters (SCP/STP). *22nd Conf. Severe Local Storms* (conferenza; definizione operativa SPC).
- SPC, *Significant Tornado Parameter (STP)* help page (`spc.noaa.gov/exper/soundings/help/stp.html`), consultata 2026-12-30.
- SPC, *Significant Hail Parameter (SHiP)*: `spc.noaa.gov/help/ship.html` (44.000.000) e `spc.noaa.gov/exper/mesoanalysis/help/help_sigh.html` (42.000.000), consultate 2026-12-30.
- Witt, A., Eilts, M. D., Stumpf, G. J., Johnson, J. T., Mitchell, E. D., & Thomas, K. W. (1998). An enhanced hail detection algorithm for the WSR-88D. *Wea. Forecasting* 13(2):286–303 (MESH, eq. 1–3, 6).
- Amburn, S. A., & Wolf, P. L. (1997). VIL density as a hail indicator. *Wea. Forecasting* 12(3):473–478.
- Pryor, K. L. (2010). *The Microburst Wind Potential Index (MWPI)*; Pryor & Ellrod (MWPI = CAPE/100 + Γ + (T−Td)850 − (T−Td)670).
- Bedka, K., et al. (2010). Objective satellite-based detection of overshooting tops using infrared window channel brightness temperature gradients. *J. Appl. Meteor. Climatol.* 49:181–202.
- Rothfusz, L. P. (1990). *The Heat Index "Equation"*. NWS SR-90-23; Masterton & Richardson (1979) Humidex; Osczevski & Bluestein (2005) Wind Chill (JAG/TI).
- Westermayer et al. (2017), *Meteorol. Z.* 26:59 (saturazione CAPE 800 J/kg); De Martin et al. (2020), Ingrosso et al. (2020, 2023), Miglietta et al. (2025) come citati nel codice — **citazioni del codice, non verificate nel repository in questo intervento**.
- MetPy 1.7 `sweat_index` documentation e NOAA NWS Glossary (SWEAT), consultati 2026-12-30.
