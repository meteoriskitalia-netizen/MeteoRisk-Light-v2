# INDEX_FORMULAS.md — Schede tecniche degli indici meteorologici

**Progetto:** MeteoRisk Light — Intervento 3 del *Disciplinare tecnico-scientifico degli interventi prioritari* (sezione 1, §1.2).
**Data:** 2026-12-30. **Baseline misurata:** `main` `2b1730c0820dc45f63252437a48c67c260b7c0e4` (2026-12-29T23:25:44Z), app `mri-light-1.3.2.27.html` (BUILD 290), dataset `data/latest/meteorisk-points.json` (`generated_at 2026-12-29T23:05:08Z`, 306 punti x 2 modelli x 72 h = 22.032 slot per modello).
**Documenti collegati:** `docs/SCIENTIFIC_INDEX_AUDIT.md` (audit, problemi, correzioni, proposte), `docs/INDEX_VALIDATION_REPORT.md` (misure, cosa manca per validare, §14).
**Catalogo macchina-leggibile (fonte unica di questo file):** `scripts/quality/index_catalog.py` (schema `meteorisk.index_catalog/1`, 44 voci). Le formule di riferimento eseguibili e testate sono in `scripts/quality/index_formulas.py`; l'audit deterministico sul dataset e' `scripts/quality/index_audit.py`.

> **Nessun indice e' scientificamente validato contro osservazioni.** Le voci "Stato di validazione (§14)" descrivono lo stato del lavoro e dell'implementazione, non una validazione di skill. Le soglie non validate sono dichiarate come scelte ingegneristiche o riferimenti bibliografici non locali (sezione 1.5 del disciplinare).

## 0. Convenzioni, unita', segni, interpolazione

| Grandezza | Convenzione nel dataset / codice | Note di verifica |
| :--- | :--- | :--- |
| Temperatura | gradi Celsius (°C) nei campi `temperature_*`, Kelvin (K) nelle formule che lo richiedono (theta-e, T_L) | conversione T_K = T_C + 273.15 in `indiciThetaE850`, `ensThetaE`, `index_formulas.py` |
| Pressione | hPa (livelli 1000..450 hPa; `pressure_msl` in hPa) | nessun uso di Pa; `e` in hPa in Bolton/Magnus; `p-e` nella stessa unita' |
| Vento | dataset punti in km/h; funzioni di calcolo in m/s; SWEAT in nodi (1 kn = 1.852 km/h) | conversioni esplicite: `/3.6` (km/h -> m/s), `/1.852` (km/h -> kn); controllate nei test |
| Direzione vento | meteorologica "DA cui", gradi da nord; `u = -V sin(dir)`, `v = -V cos(dir)` | verificato in `test_wind_to_uv_conventions` e `test_lcl_lawrence_and_wind_conventions` |
| CIN | Open-Meteo pubblica `convective_inhibition` come **magnitudine positiva** (J/kg) | misurato 2026-12-29: best_match 22.032/22.032 >= 0 (max 195), ECMWF 18.798/18.798 >= 0 (max 342), 0 negativi. Il bug di segno in `environment.stp_env` e' stato corretto (usa `|CIN|`) |
| CAPE / LI / K-index | CAPE e LI sono valori diretti del modello (J/kg, °C); il campo `k_index` della fonte e' **sempre null** (0/22.032 su entrambi i modelli) ed e' calcolato dal client | il K-index del pannello/rischio e' calcolato da T/Td 850/700/500 |
| Geopotenziale -> quota | client: `H = R*G/(1.00122*R - G)`, R = 6.371.000 m; standard NWS/ISA: `H = R*G/(R-G)`, R = 6.356.766 m | scostamento massimo misurato nel range usato (fino a 5.840 m): **7,14 m** (~0,12%); effetto sul lapse rate ~0,01-0,02 °C/km |
| Quote AGL vs ASL | I livelli di pressione sono ASL; la superficie e' 10 m AGL | dal 2026-12-30 `environment.wind_profile_nodes` sottrae `payload.elevation` e scarta i livelli <= suolo (profilo AGL). Il **client JS non lo fa**: 2.243/22.032 righe (10,18%) su 36/306 punti hanno 850 hPa sotto il suolo ma con vento/T presenti (72 righe, 0,33%, per 700 hPa) |
| Interpolazione verticale | **nessuna** interpolazione a 6 km o 3 km AGL nel client: shear = |V(500 hPa) - V(10 m)|, SRH fino a 700 hPa, SRH "1 km" fino a 850 hPa | misurato: quota 500 hPa - elevazione = 2.147-5.763 m AGL (mediana 5.286; 0/22.032 righe >= 6.000 m). Vedi `SCIENTIFIC_INDEX_AUDIT.md` §1.4 |
| Dati mancanti | ogni funzione restituisce `None` (o 0 dove il client lo fa, dichiarato) con `null_reason`; nessun valore inventato | `null_reason` del client: `ecmwf_pressure_levels_missing`, `pressure_levels_missing`, `temperature_missing`, `dew_point_missing`, `wind_missing`, `shear_missing`, `shear_zero`, `cape_missing`, `geopotential_missing`, `geopotential_thickness_invalid`, `pwat_missing`, `ecmwf_pwat_missing`, `hour_out_of_range`, `store_missing`, `not_computable` |
| ECMWF IFS | 0% dei livelli di pressione e LI/freezing level; CIN 85,3%; CAPE 100%; PWAT 100% (ma identico a best_match 22.032/22.032: non indipendente) | tutti gli indici a pressione su ECMWF sono `n.d.` con `ecmwf_pressure_levels_missing` (misurato) |

## 1. Formule di riferimento eseguibili (`scripts/quality/index_formulas.py`)

Funzioni pure con test in `scripts/tests/test_index_audit.py`:

| Funzione | Definizione | Uso nell'audit |
| :--- | :--- | :--- |
| `vapor_pressure_hpa`, `magnus_dewpoint_c`, `mixing_ratio_gkg` | Magnus 6.112/17.67/243.5; w = 622 e/(p-e) g/kg | Td da RH e MR per SHIP |
| `geopotential_to_geometric_m` / `_standard_m` | conversione app vs NWS (R 6356766) | quantifica lo scostamento (7,14 m) |
| `lapse_rate_c_per_km` | (T_bassa - T_alta)/(z_alta - z_bassa) | 850-700, 700-500 |
| `lcl_lawrence_m` | 125*(T-Td), clamp >= 0 | LCL del client e di `environment.py` |
| `k_index_c`, `total_totals_c` | K, TT (Miller 1972) | coincidono con i casi noti del test client |
| `sweat_miller1972` | formula Miller con flag per gate 15 kt / clamp termine direzionale / veering | variante client (default) + varianti standard per confronto |
| `theta_e_bolton_k` (`tl_form='eq15'` o `'td_form'`) | Bolton eq. 43 con T_L da eq. 15 o forma in T/Td | equivalenza verificata: max diff T_L 0,0265 K, theta-e 0,0014 K su 22.032 coppie |
| `wind_to_uv_ms`, `uv_to_wind_ms`, `bulk_shear_ms` | conversione e shear vettoriale | shear e BRN |
| `srh_discrete_m2s2`, `mean_wind_strata`, `bunkers_rm` | SRH Davies-Jones; media pesata; Bunkers RM | SRH/storm motion |
| `brn`, `brn_proxy_shear_10m_500hpa`, `wmaxshear` | BRN (formula) e proxy dichiarato; WMAXSHEAR | BRN e WMAXSHEAR |
| `ehi_app`, `ehi_canonical` | (CAPE/1000)(SRH/150) con gate vs CAPE*SRH/160000 | quantifica +6,7% del divisore 150 vs 160 |
| `scp_canonical`, `scp_app_modified`, `scp_environment_variant` | Thompson 2004; variante client; variante environment.py | confronto su 248 righe con CAPE>=100 |
| `stp_canonical_effective`, `stp_canonical_fixed`, `stp_app_modified`, `stp_environment_variant` | SPC operativo; SPC fixed; variante client; variante environment.py (con `|CIN|`) | confronto su 248 righe |
| `ship_spc_canonical`, `ship_app_ml_proxy`, `ship_environment_variant` | SPC (44e6/42e6, cap US), variante client (44e6, cap mediterranei), variante environment.py (42e6, cap US) | confronto su 248 righe |
| `mwpi_pryor2010`, `mwpi_downburst_proxy` | Pryor 2010 (850-670 hPa) e proxy client (850-700, Gamma solo se >= 5,5) | riferimento MWPI |
| `heat_index_rothfusz_c`, `humidex`, `wind_chill_c`, `fog_score_c` | Rothfusz; Masterton & Richardson; Osczevski & Bluestein; fogScoreC | indici termici/nebbia |
| `vil_density_g_m3`, `mesh_mehs_mm` | VIL density; MESH = 2.54*sqrt(SHI) | radar/grandine |

---

## 2. Schede tecniche per indice (44 voci del catalogo)

Ogni scheda riporta i campi richiesti dal §1.2: nome, formula, significato fisico, unita', variabili necessarie, livelli, fonte scientifica, approssimazioni, limiti di applicabilita', gestione dati mancanti, implementazione presente, correzioni/proposte. Lo **stato di validazione** usa gli stati del §14.

### CAPE (Convective Available Potential Energy) (`cape`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** CAPE = integrale_g( g * (Tv_parcel - Tv_env)/Tv_env ) dz  [J/kg] — valore diretto del modello, non ricalcolato
- **Significato fisico:** Energia convettiva disponibile: lavoro di galleggiamento dell'aria sollevata fino all'EL.
- **Unita' di misura:** J/kg
- **Variabili necessarie:** hourly.cape
- **Livelli atmosferici:** colonna intera (calcolata dal modello fornitore)
- **Fonte scientifica:** Open-Meteo hourly API (variabili cape, convective_inhibition, lifted_index, total_column_integrated_water_vapour) — formula non ricalcolata: nessun parcel profile nel dataset
- **Approssimazioni:** parcel NON documentato per tutti i modelli: Open-Meteo dichiara mean-layer per ICON/MeteoSwiss; per gli altri non e' specificato; il dataset points non pubblica il modello sotto best_match (null_reason: model_id_not_published_by_provider)
- **Limiti di applicabilita':** CAPE e' un indice ambientale: descrive condizioni favorevoli, non prevede il temporale; non confrontabile fra modelli con parcel diversi; in inverno sul bacino padano/mediterraneo i valori sono tipicamente bassi (misurato 0-320 J/kg il 2026-12-29)
- **Gestione dati mancanti:** null nel dato: non calcolato; null_reason open-meteo_cape_missing nel severe_stack
- **Implementazione presente:** `mri-light-<ver>.html` -> `hourly.cape` (letto da computeSevereIndices / computeHailMetrics / computeDayMaxForStore); `scripts/radar_engine/phase2/environment.py` -> `def parse_environment(` (estrazione campo cape); `scripts/radar_engine/severe_stack.py` -> `cape_jkg` (S1 con null_reason)
- **Disponibilita' dati:** best_match 22.032/22.032 (100%); ecmwf_ifs 22.032/22.032 (100%) nello snapshot 2026-12-29T23:05Z; valore max 320 J/kg (BM) / 470 J/kg (ECMWF)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Dichiarare che il tipo di parcel non e' noto e che best_match non pubblica il modello Sorgente (sezione 1.3 del disciplinare)
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### CIN (Convective Inhibition) (`cin`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** CIN = integrale fra superficie e LFC di -g*(Tv_parcel - Tv_env)/Tv_env dz  [J/kg] — valore diretto del modello, pubblicato come magnitudine positiva
- **Significato fisico:** Energia che deve essere superata per sollevare il parcel fino al LFC.
- **Unita' di misura:** J/kg
- **Variabili necessarie:** hourly.convective_inhibition
- **Livelli atmosferici:** strato superficie-LFC (calcolato dal fornitore)
- **Fonte scientifica:** Open-Meteo hourly API (variabili cape, convective_inhibition, lifted_index, total_column_integrated_water_vapour)
- **Approssimazioni:** parcel non documentato (vedi CAPE); segno: nel dataset 2026-12-29 tutti i valori sono >= 0 (magnitudine): chi somma CIN come numero negativo sbaglia (bug di segno corretto in environment.stp_env)
- **Limiti di applicabilita':** usato come SOGLIA di inibizione (|CIN| > 150 J/kg) in piu' punti del client: e' una scelta ingegneristica, non una soglia validata
- **Gestione dati mancanti:** null -> nessuna penalizzazione CIN (cinPenalty=1) o null_reason open-meteo_cin_missing nel severe_stack
- **Implementazione presente:** `mri-light-<ver>.html` -> `convective_inhibition` (letto in computeSevereIndices, computeDayMaxForStore, computeConvectiveIndex, computeThunderProb); `scripts/radar_engine/phase2/environment.py` -> `def stp_env(` (termine CIN STP corretto con abs(cin)); `scripts/radar_engine/severe_stack.py` -> `cin_jkg` (S1 con null_reason)
- **Disponibilita' dati:** best_match 22.032/22.032 (100%, min 0 max 195, 3.824 > 0); ecmwf_ifs 18.798/22.032 (85,3%, max 342); 0 valori negativi misurati
- **Correzioni necessarie/effettuate:** FIX 2026-12-30: scripts/radar_engine/phase2/environment.py stp_env usava (200 + CIN)/150 assumendo CIN negativa: con i dati reali (positivi) il termine CIN CRESCEVA con l'inibizione. Ora usa |CIN|: (200 - |CIN|)/150. Test aggiunto.
- **Proposte client (HTML non modificato in questo intervento):** Uniformare la documentazione del segno (magnitudine positiva) in tutti i moduli
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Lifted Index (LI) (`lifted_index`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** LI = T500_env - T500_parcel (parcel sollevato dalla superficie/strato al 500 hPa) [°C] — valore diretto del modello
- **Significato fisico:** Differenza di temperatura fra ambiente e parcel a 500 hPa; negativo = instabile.
- **Unita' di misura:** °C
- **Variabili necessarie:** hourly.lifted_index
- **Livelli atmosferici:** superficie -> 500 hPa
- **Fonte scientifica:** Open-Meteo hourly API (variabili cape, convective_inhibition, lifted_index, total_column_integrated_water_vapour)
- **Approssimazioni:** parcel non documentato
- **Limiti di applicabilita':** disponibile solo su best_match (ECMWF 0%); usato con soglie -3/-4/-6 nel client (di derivazione USA, non validate in Italia)
- **Gestione dati mancanti:** null -> li=null; i punteggi termodinamici redistribuiscono il peso sugli altri input
- **Implementazione presente:** `mri-light-<ver>.html` -> `lifted_index` (indici sperimentali (contesto), getRiskProfileNew, computeConvectiveIndex, computeThunderProb); `scripts/radar_engine/phase2/environment.py` -> `lifted_index` (estrazione campo)
- **Disponibilita' dati:** best_match 22.032/22.032 (100%, min -1,4 max 23,4 °C); ecmwf_ifs 0/22.032 (0%)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Etichettare il LI come non disponibile su ECMWF e non usarlo come gate unico
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Showalter Index (`showalter`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** NON IMPLEMENTATO
- **Formula:** SI = T500_env - T500_parcel(da 850 hPa con T850, Td850, sollevamento pseudo-adiabatico)
- **Significato fisico:** Instabilita' dello strato 850-500 hPa rispetto a un parcel a 850 hPa.
- **Unita' di misura:** °C
- **Variabili necessarie:** temperature_850hPa, dew_point_850hPa, temperature_500hPa
- **Livelli atmosferici:** 850 -> 500 hPa
- **Fonte scientifica:** Showalter (1953), J. Meteor. 10:264-267 (definizione classica)
- **Approssimazioni:** nessuna dichiarata
- **Limiti di applicabilita':** non presente nel client ne' nei moduli Python; calcolabile in linea di principio su best_match (T/Td 850 e T 500 presenti) ma richiede integrazione pseudo-adiabatica del parcel non implementata; su ECMWF non e' possibile (0% livelli)
- **Gestione dati mancanti:** non applicabile (non implementato)
- **Implementazione presente:** nessuna
- **Disponibilita' dati:** input presenti su best_match, assenti su ECMWF; indice assente dal prodotto
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Se si vuole aggiungere: implementare l'integrazione pseudo-adiabatica in un modulo Python con test e solo dopo esporlo etichettato come sperimentale
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### K-index (`k_index`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** K = (T850 - T500) + Td850 - (T700 - Td700)
- **Significato fisico:** Indice di instabilita' che combina gradiente termico 850-500 hPa e umidita' a 850/700 hPa.
- **Unita' di misura:** °C (indice)
- **Variabili necessarie:** temperature_850hPa, temperature_700hPa, temperature_500hPa, dew_point_850hPa, dew_point_700hPa, relative_humidity_850hPa, relative_humidity_700hPa
- **Livelli atmosferici:** 850, 700, 500 hPa
- **Fonte scientifica:** Miller (1972), AFGWC Tech. Rep. 72-1 (indici di instabilita'); George (1960), Weather Forecasting for Aeronautics
- **Approssimazioni:** Td ricavato da T e RH con Magnus (6.112, 17.67, 243.5) se dew_point_*hPa manca; il campo sorgente k_index di Open-Meteo e' sempre null (0/22.032): il K-index esiste solo perche' calcolato dal client
- **Limiti di applicabilita':** soglie 20/30/40 (Miller/George) sono di riferimento USA, non validate sul Mediterraneo; dipende da livelli di pressione assenti su ECMWF
- **Gestione dati mancanti:** temperature_missing / dew_point_missing / ecmwf_pressure_levels_missing / pressure_levels_missing; null con null_reason in ogni item
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeIndiciSperimentali(` (formula client; item k_index); `mri-light-<ver>.html` -> `function riskIndiciFromHourly(` (riuso nel calcolo rischi 1.3.2.15); `scripts/quality/index_formulas.py` -> `def k_index_c(` (riferimento testato)
- **Disponibilita' dati:** calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%); sorgente k_index 0/22.032 su entrambi i modelli
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Rinominare la sorgente come 'calcolato' ovunque (gia' fatto in riskApplyIndicesToHailMetrics); verificare che nessuna UI legga hourly.k_index
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Total Totals (TT) (`total_totals`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** TT = T850 + Td850 - 2*T500
- **Significato fisico:** Instabilita' totale: somma del gradiente termico 850-500 e dell'umidita' a 850 hPa.
- **Unita' di misura:** °C (indice)
- **Variabili necessarie:** temperature_850hPa, temperature_500hPa, dew_point_850hPa, relative_humidity_850hPa
- **Livelli atmosferici:** 850, 500 hPa
- **Fonte scientifica:** Miller (1972), AFGWC Tech. Rep. 72-1 (indici di instabilita')
- **Approssimazioni:** Td850 da Magnus se manca il dew point
- **Limiti di applicabilita':** soglie 44/50/55 di riferimento USA, non validate in Italia; dipende da livelli assenti su ECMWF
- **Gestione dati mancanti:** temperature_missing / dew_point_missing / ecmwf_pressure_levels_missing
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeIndiciSperimentali(` (item total_totals); `scripts/quality/index_formulas.py` -> `def total_totals_c(` (riferimento testato)
- **Disponibilita' dati:** calcolabile best_match 100%; ECMWF 0%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### SWEAT (Severe Weather Threat Index) (`sweat`)

- famiglia: **termodinamico/cinematico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** SWEAT = 12*Td850 + 20*(TT-49) + 2*f850 + f500 + 125*[sin(dd500-dd850) + 0.2]  (venti in nodi, direzioni in gradi)
- **Significato fisico:** Combina umidita' a 850 hPa, instabilita' (TT), jet a 850/500 hPa e shear direzionale.
- **Unita' di misura:** indice (adimensionale)
- **Variabili necessarie:** dew_point_850hPa, total_totals, wind_speed_850hPa, wind_speed_500hPa, wind_direction_850hPa, wind_direction_500hPa
- **Livelli atmosferici:** 850, 500 hPa
- **Fonte scientifica:** Miller (1972), AFGWC Tech. Rep. 72-1 (indici di instabilita')
- **Approssimazioni:** km/h -> nodi con /1.852; sin di (dd500-dd850) in radianti; termini 12*Td850=0 se Td850<0 °C e 20*(TT-49)=0 se TT<49 (regole Miller); GATE 15 nodi NON APPLICATO (dichiarato nel client); termine 125*(sin+0.2) NON limitato a >= 0 ne' condizionato alla veering: 4.620/22.032 slot (21,0%) hanno il termine negativo, minimo SWEAT -80,5 sul live; 9.013/22.032 (40,9%) hanno almeno un vento < 15 kt
- **Limiti di applicabilita':** varianti di letteratura diverse sui gate (MetPy azzera S se direzioni fuori 130-250/210-310, dd500-dd850<=0, venti<15 kt; Haby azzera i termini negativi); soglie 250/300 di riferimento USA, non validate in Italia
- **Gestione dati mancanti:** wind_missing / dew_point_missing / temperature_missing / ecmwf_pressure_levels_missing
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeIndiciSperimentali(` (item sweat); `scripts/quality/index_formulas.py` -> `def sweat_miller1972(` (riferimento con flag per i gate; variante client di default)
- **Disponibilita' dati:** calcolabile best_match 100%; ECMWF 0%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Applicare e dichiarare i gate standard: SWEAT=0 se f850 o f500 < 15 kt; clamp a 0 del termine direzionale negativo (o gate MetPy completo) — richiede modifica HTML + aggiornamento test 13214
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### SRH 0-3 km (Storm-Relative Helicity) (`srh_0_3`)

- famiglia: **cinematico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** SRH = sum_i [ (u_{i+1}-Cx)(v_i-Cy) - (u_i-Cx)(v_{i+1}-Cy) ], livelli ordinati per quota, (Cx,Cy) = storm motion
- **Significato fisico:** Elcita' dell'odografo relativa al moto della tempesta: potenziale di rotazione orizzontale.
- **Unita' di misura:** m2/s2
- **Variabili necessarie:** wind_speed/direction 10m e 1000..700 hPa, wind_speed/direction 500 hPa per Bunkers, geopotential_height_850/700/500hPa
- **Livelli atmosferici:** client: 10 m + 1000/975/950/925/900/850/800/700 hPa (fino a 700 hPa ~3 km ASL, NON interpolati a 3 km AGL); environment.py: 10 m + 1000/925/850 hPa (~1,5 km ASL); severe_stack: profilo con quote, integrale fino a 3000 m
- **Fonte scientifica:** Davies-Jones (1990), SRH da integrale discreto dell'odografo; moto Bunkers: Bunkers et al. (2000), Wea. Forecasting 15:61-79
- **Approssimazioni:** JS: nessuna interpolazione a 3 km AGL e nessun filtro dei livelli sotto il suolo (28/306 punti hanno 850 hPa sotto la quota del suolo ma con vento/T presenti); JS: nessun gate sul numero di nodi (puo' integrare con 2 nodi se 1000..800 mancano); JS: gate CAPE >= 100 J/kg in computeSevereIndices: sotto 100 J/kg shear/SRH/SCP sono null anche se cinematicamente calcolabili (limite per ambienti HSLC); Python environment.py: SRH_0_3 integrato solo fino a 850 hPa (approssimazione dichiarata nel docstring); severestack richiede >= 4 nodi e uno sopra 2 km
- **Limiti di applicabilita':** con solo una componente di riflettivita' radar non si misura la rotazione: SRH e' solo ambientale; soglie 80/100 m2/s2 (Ingrosso 2020/Thompson) da verificare localmente
- **Gestione dati mancanti:** wind_missing / pressure_levels_missing / wind_levels<4 / no_wind_level_above_2km (severe_stack) / open-meteo_srh_not_derivable
- **Implementazione presente:** `mri-light-<ver>.html` -> `function srh03km(` (integrale discreto JS); `mri-light-<ver>.html` -> `function computeSevereIndices(` (livelli03 + Bunkers + gate CAPE>=100); `scripts/radar_engine/phase2/environment.py` -> `def srh_discrete(` (variante Python (livelli 1000/925/850)); `scripts/radar_engine/severe_stack.py` -> `def srh_from_hodograph(` (integrale con gate >=4 nodi e quota >2 km); `scripts/quality/index_formulas.py` -> `def srh_discrete_m2s2(` (riferimento testato)
- **Disponibilita' dati:** non e' un campo del dataset: calcolato dal client dai venti orari (best_match 100% dei livelli; ECMWF 0% livelli di pressione)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Etichettare come 'SRH 10m-700hPa (proxy 0-3 km)' oppure interpolare a 3 km AGL e scartare i livelli sotto il suolo; Allineare i livelli tra client (700 hPa) e environment.py (850 hPa) o dichiarare la differenza; Gate nodi minimi come in severe_stack
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### SRH 0-1 km (proxy) (`srh_0_1`)

- famiglia: **cinematico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** stesso integrale SRH discreto sui livelli 10 m + 1000/975/950/925/900/850 hPa
- **Significato fisico:** Elcita' a bassa quota, discriminante per tornado significativi.
- **Unita' di misura:** m2/s2
- **Variabili necessarie:** wind_speed/direction 10m e 1000..850 hPa
- **Livelli atmosferici:** 10 m -> 850 hPa (~1,5 km ASL in pianura): NON e' 0-1 km AGL
- **Fonte scientifica:** Davies-Jones (1990), SRH da integrale discreto dell'odografo; Thompson et al. (2003), Wea. Forecasting 18:1243-1261 (STP)
- **Approssimazioni:** proxy dichiarato: 850 hPa ~1,5 km, non 1 km AGL; usato solo in computeSevereIndices e detectVorticosi (stampo output non consumato in rischio); stp_env Python usa srh_1km da 1000/925 hPa
- **Limiti di applicabilita':** non usato come gate di rischio nel client (vorticosi usa shear01/srh1 solo come output)
- **Gestione dati mancanti:** come srh_0_3
- **Implementazione presente:** `mri-light-<ver>.html` -> `var srh1 =` (livelli01 in computeSevereIndices); `scripts/radar_engine/phase2/environment.py` -> `SRH1_LEVELS_HPA` (proxy environment.py)
- **Disponibilita' dati:** calcolabile best_match 100%; ECMWF 0%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Rinominare 'SRH 0-1 km proxy (10m-850hPa)' nell'output/etichette
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### DLS / shear 0-6 km (proxy sfc-500 hPa) (`shear_0_6`)

- famiglia: **cinematico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** |V(500 hPa) - V(10 m)| (componenti u,v in m/s); nel client anche |V(700 hPa)-V(10m)| per dls03 e |V(850)-V(10m)| per shear01
- **Significato fisico:** Differenza vettoriale del vento nella colonna profonda: organizza updraft e downdraft.
- **Unita' di misura:** m/s
- **Variabili necessarie:** windspeed_10m, winddirection_10m, wind_speed_500hPa, wind_direction_500hPa
- **Livelli atmosferici:** 10 m e 500 hPa (NON interpolato a 6 km AGL)
- **Fonte scientifica:** Taszarek et al. (2017), Mon. Wea. Rev. 145:1511-1528 (WMAXSHEAR)
- **Approssimazioni:** il livello 500 hPa non e' a 6 km AGL: misurato sullo snapshot 2026-12-29, quota geometrica 500 hPa meno elevazione = 2.466-5.744 km AGL (mediana 5.416 km) su 306/306 punti: NESSUN punto arriva a 6 km AGL; geopotenziale -> geometrico con 1.00122 (approssimazione < 0,1% in quota); severe_stack.bulk_shear interpola a 6000 m ma il profilo wind_profile_nodes mescolava 10 m AGL con quote ASL (corretto il 2026-12-30 con l'elevazione del fornitore)
- **Limiti di applicabilita':** chiamato 'shear 0-6 km' in etichette e reference del client: non e' lo standard 0-6 km AGL; gate CAPE>=100 in computeSevereIndices
- **Gestione dati mancanti:** wind_missing; pressure_levels_missing; wind_profile_incomplete_0_6km (severe_stack)
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeSevereIndices(` (shear06 = bulkShearUV(sfc, wnd[500])); `mri-light-<ver>.html` -> `function computeHailMetrics(` (dls = sfc-500 hPa); `mri-light-<ver>.html` -> `function indiciShear06(` (BRN: 10 m-500 hPa); `scripts/radar_engine/phase2/environment.py` -> `ebwd` (EBWD proxy sfc-500 hPa); `scripts/radar_engine/severe_stack.py` -> `def bulk_shear(` (interpolazione a 6000 m se il profilo copre 6 km); `scripts/quality/index_formulas.py` -> `def bulk_shear_ms(` (riferimento testato)
- **Disponibilita' dati:** calcolabile best_match 100%; ECMWF 0%
- **Correzioni necessarie/effettuate:** FIX 2026-12-30 scripts/radar_engine/phase2/environment.py: wind_profile_nodes ora sottrae l'elevazione del fornitore (payload.elevation) e scarta i livelli sotto il suolo; prima le quote dei livelli erano ASL mentre il nodo di superficie era 10 m AGL
- **Proposte client (HTML non modificato in questo intervento):** Etichettare 'shear 10 m-500 hPa (proxy, profondita' reale z500 AGL)' e mostrare z06agl; non chiamarlo 0-6 km finche' non si interpola a 6 km AGL con livelli che la coprano
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### BRN (Bulk Richardson Number) — proxy sperimentale (`brn`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** BRN = CAPE / (0.5 * U^2), con U = |V(500 hPa) - V(10 m)| (client, indici sperimentali)
- **Significato fisico:** Rapporto fra energia convettiva e shear del vento (equilibrio fra galleggiamento e organizzazione).
- **Unita' di misura:** adimensionale
- **Variabili necessarie:** cape, windspeed_10m, winddirection_10m, wind_speed_500hPa, wind_direction_500hPa
- **Livelli atmosferici:** 10 m e 500 hPa (proxy; NON 0-6 km AGL)
- **Fonte scientifica:** Weisman & Klemp (1982), Mon. Wea. Rev. 110:504-520 (BRN)
- **Approssimazioni:** il BRN standard usa lo shear bulk 0-6 km AGL; il dataset points non ha vento/geopotenziale sopra 500 hPa e il 500 hPa AGL e' 2,47-5,74 km (nessun punto a 6 km): il BRN standard 0-6 km NON e' calcolabile dal dataset client; il valore mostrato e' un proxy con shear 10 m-500 hPa; la formula e' la stessa ma l'input U e' diverso -> NON presentarlo come BRN standard
- **Limiti di applicabilita':** BRN dipendente dalla CAPE del fornitore (parcel non documentato); il client lo dichiara 'descrittore' nella regola indici (non e' un gate)
- **Gestione dati mancanti:** cape_missing / shear_missing / shear_zero (shear nulla = divisione per zero) / ecmwf_pressure_levels_missing
- **Implementazione presente:** `mri-light-<ver>.html` -> `function indiciShear06(` (shear proxy 10m-500hPa); `mri-light-<ver>.html` -> `var brnVal = null` (BRN nel blocco indici sperimentali); `scripts/quality/index_formulas.py` -> `def brn_proxy_shear_10m_500hpa(` (riferimento etichettato proxy)
- **Disponibilita' dati:** calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%)
- **Correzioni necessarie/effettuate:** Nessuna modifica al client (HTML non toccato in questo intervento). Il catalogo e docs dichiarano il proxy e il limite di dati.
- **Proposte client (HTML non modificato in questo intervento):** Rinominare l'etichetta in 'BRN proxy (shear 10m-500hPa)' e la nota nel glossario; non chiamare 0-6 km lo shear; Per il BRN standard servono livelli di vento/geopotenziale che coprano 6 km AGL (non presenti nel dataset points)
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (non classificatore)

### WMAXSHEAR (`wmaxshear`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** WMAXSHEAR = sqrt(2*CAPE) * DLS  [m2/s2]; nel client DLS = sfc-500 hPa (proxy) e variante dls03 = sfc-700 hPa
- **Significato fisico:** Velocita' massima dell'updraft (WMAX) moltiplicata per lo shear profondo: miglior discriminatore europeo di ambienti severi (Taszarek 2017).
- **Unita' di misura:** m2/s2
- **Variabili necessarie:** cape, windspeed_10m, winddirection_10m, wind_speed_500hPa, wind_direction_500hPa
- **Livelli atmosferici:** 10 m e 500 hPa (proxy 0-6 km)
- **Fonte scientifica:** Taszarek et al. (2017), Mon. Wea. Rev. 145:1511-1528 (WMAXSHEAR)
- **Approssimazioni:** DLS da sfc-500 hPa, non 0-6 km AGL (stessa limitazione dello shear); variante wmaxshear03 (calcolata in computeSevereIndices con dls03) NON consumata; la variante h03 non e' usata nei gate
- **Limiti di applicabilita':** soglia 800 m2/s2 usata in assessConvOrg e nel badge temporale: e' una soglia letteraria applicata a un proxy di shear, non validata localmente
- **Gestione dati mancanti:** CAPE<100 o livelli mancanti -> 0/null; hailMetrics.wmaxshear=0 quando gate grandine non passa
- **Implementazione presente:** `mri-light-<ver>.html` -> `var wmaxshear = wmax * dls` (hailMetrics.wmaxshear (computeHailFromParams)); `mri-light-<ver>.html` -> `var wmaxshear03 =` (variante 0-3 calcolata e non consumata); `scripts/radar_engine/severe_stack.py` -> `wmaxshear_ms2` (S1 con riferimento Taszarek); `scripts/quality/index_formulas.py` -> `def wmaxshear(` (riferimento testato)
- **Disponibilita' dati:** calcolabile best_match 100% quando CAPE>=100; ECMWF 0% (mancano i venti a 500 hPa)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Dichiarare nel tooltip che WMAXSHEAR usa lo shear proxy sfc-500 hPa
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### EHI (Energy-Helicity Index) 0-3 km (`ehi`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** client: EHI = (CAPE/1000)*(SRH3/150) con gate CAPE>=100 J/kg e SRH3>=20 m2/s2 (altrimenti 0); canonico: (CAPE*SRH3)/160000
- **Significato fisico:** Combina instabilita' (CAPE) ed elicita' (SRH): ambiente favorevole a supercelle/tornado.
- **Unita' di misura:** adimensionale
- **Variabili necessarie:** cape, srh_0_3
- **Livelli atmosferici:** 0-3 km (SRH proxy sfc-700 hPa)
- **Fonte scientifica:** Hart & Korotky (1989); Rasmussen & Blanchard (1998), Mon. Wea. Rev. 126; De Martin et al. (2020) per le soglie italiane
- **Approssimazioni:** denominatore 150.000 invece del canonico 160.000 (+6,7% sul valore); gate e ritorno 0 (non null) sotto soglia: 0 significa 'non calcolato', non 'EHI nullo'; SRH proxy non interpolato a 3 km AGL
- **Limiti di applicabilita':** EHI declassato a display (commento 1.2.4.69), ma mesocycloneEnvironment usa ancora (scp>=1 || ehi>=0.5): contraddizione codice/commento segnalata nel client_proposals
- **Gestione dati mancanti:** CAPE<100 o SRH mancante -> 0 (client) / null nei riferimenti
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeEHI(` (variante client); `mri-light-<ver>.html` -> `function mesocycloneEnvironment(` (usa ehi >= 0.5 come OR con scp>=1); `scripts/quality/index_formulas.py` -> `def ehi_app(` (riferimento variante client); `scripts/quality/index_formulas.py` -> `def ehi_canonical(` (riferimento canonico)
- **Disponibilita' dati:** calcolabile best_match quando CAPE>=100 e livelli presenti; ECMWF 0%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Allineare mesocycloneEnvironment al commento 1.2.4.69 (solo SCP>=1) oppure aggiornare il commento e i test se l'EHI resta gate; Usare il denominatore canonico 160000 o dichiarare il 150000 come scelta
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### SCP (Supercell Composite Parameter) (`scp`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** canonico Thompson 2004: (MUCAPE/1000)*(SRH_0-3/50)*(SH_0-6/20); client (calcSCPimproved): (CAPE/1000)*f_shear*f_srh con f_shear=0 se shear<10 altrimenti min(shear/20,1), f_srh=0 se SRH<50 altrimenti min(SRH/100,1.5); environment.py: (CAPE/1000)*(SRH/50)*(EBWD/20)*min(40/|CIN|,4)
- **Significato fisico:** Ingredienti di una supercella (CAPE, SRH, shear profondo); SCP>=1 usato come gate di convezione organizzata/mesociclone (Thompson 2004).
- **Unita' di misura:** adimensionale
- **Variabili necessarie:** cape, shear_0_6 (proxy), srh_0_3, cin (solo variante environment.py)
- **Livelli atmosferici:** 0-6 km e 0-3 km (proxy)
- **Fonte scientifica:** Thompson et al. (2004), SCP/STP (effective-layer update)
- **Approssimazioni:** TRE varianti diverse nello stesso prodotto: client con SRH/100 (meta' del canonico), tetti 1 e 1,5, gate shear>=10 e SRH>=50; environment.py con fattore CIN non canonico (40/|CIN|, cap 4, neutro 1 se manca); canonico (MUCAPE/1000)*(SRH/50)*(SH/20) senza CIN
- **Limiti di applicabilita':** il gate 'SCP>=1' del client e' tarato sulla variante locale /100: non confrontabile con SCP canonico o con letteratura; environment.py e client non danno lo stesso numero sugli stessi input
- **Gestione dati mancanti:** cape/shear/srh mancanti -> 0 (client) o None (environment.py); CAPE<100 -> 0
- **Implementazione presente:** `mri-light-<ver>.html` -> `function calcSCPimproved(` (variante client); `mri-light-<ver>.html` -> `function detectMesocyclone(` (gate SCP>=1 (via mesocycloneEnvironment)); `scripts/radar_engine/phase2/environment.py` -> `def scp_env(` (variante environment.py con CIN); `scripts/quality/index_formulas.py` -> `def scp_canonical(` (riferimento canonico)
- **Disponibilita' dati:** client: best_match quando CAPE>=100; ECMWF 0%; environment.py: dipende dal fetch Open-Meteo del radar engine
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Dichiarare che lo SCP del client e' una variante locale non canonica (SRH/100) oppure allineare a Thompson 2004 e ricalibrare il gate; Rimuovere/etichettare il fattore CIN nella variante environment.py
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### STP (Significant Tornado Parameter) (`stp`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** SPC (CIN): (mlCAPE/1500)*(ESRH/150)*(EBWD/12)*((2000-mlLCL)/1000)*((mlCIN+200)/150); SPC fixed: sbCAPE/1500, SRH 0-1 km/150, SH 0-6/20, senza CIN; client: (CAPE/1000)*min(SRH3/50,2)*min(shear/20,1)*clamp((2000-LCL)/1000)*clamp((200-|CIN|)/150); environment.py: (CAPE/1500)*((2000-LCL)/1000)*(SRH1/150)*(EBWD/20)*((200-|CIN|)/150)
- **Significato fisico:** Parametro per tornado significativi (F2+): combina CAPE, SRH, shear, LCL basso, CIN debole.
- **Unita' di misura:** adimensionale
- **Variabili necessarie:** cape, lcl, srh_0_1, shear_0_6 (proxy), cin
- **Livelli atmosferici:** 0-1 km, 0-6 km, LCL (approssimato Lawrence)
- **Fonte scientifica:** Thompson et al. (2003), Wea. Forecasting 18:1243-1261 (STP); SPC, Significant Tornado Parameter (STP) help page (formula operativa)
- **Approssimazioni:** client: formula modificata (CAPE/1000 invece di 1500, SRH 0-3/50 con tetto 2 invece di SRH 0-1/150, shear/20, LCL e CIN clampati); NON e' lo STP canonico; commento 'CALCOLATO, NON CONSUMATO' — nessun riferimento a .stp nel client (non mostrato); environment.py: usa srh_1km proxy (10m-925hPa), EBWD sfc-500 (non 0-6 km), BWD/20 (SPC operativo usa EBWD/12), CAPE del fornitore spacciata per sbCAPE; LCL = Lawrence 125*(T-Td) approssimato
- **Limiti di applicabilita':** prodotto non validato; in environment.py STP era anche affetto da bug di segno CIN (corretto il 2026-12-30); non usare come previsione ne' come probabilita'
- **Gestione dati mancanti:** input mancanti -> 0/null; CIN mancante -> termine neutro (client) o 0 (environment.py)
- **Implementazione presente:** `mri-light-<ver>.html` -> `var stp = 0;` (computeSevereIndices, non consumato); `scripts/radar_engine/phase2/environment.py` -> `def stp_env(` (variante Python, CIN corretta con abs); `scripts/quality/index_formulas.py` -> `def stp_canonical_effective(` (riferimento SPC); `scripts/quality/index_formulas.py` -> `def stp_canonical_fixed(` (riferimento SPC fixed); `scripts/quality/index_formulas.py` -> `def stp_app_modified(` (riferimento variante client); `scripts/quality/index_formulas.py` -> `def stp_environment_variant(` (riferimento variante environment.py)
- **Disponibilita' dati:** client: calcolato quando CAPE>=100 e livelli presenti (mai mostrato); ECMWF 0%; environment.py: dipende dal fetch
- **Correzioni necessarie/effettuate:** FIX 2026-12-30 environment.py stp_env: CIN usata come magnitudine (|CIN|), prima (200 + CIN)/150 con CIN reale positiva faceva crescere il termine con l'inibizione; test positivi/negativi aggiunti
- **Proposte client (HTML non modificato in questo intervento):** Non esporre STP; se esposto, usare la formula SPC e dichiarare il proxy; Allineare environment.py a EBWD/12 e a un nome 'STP-like' con proxy dichiarati
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### SHIP / ML-SHIP (Significant Hail Parameter) (`ship`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** SHIP = (CAPE*MR*LR700-500*|T500|*SHR06)/denominatore; SPC: denom 44.000.000 (pagina SHIP) o 42.000.000 (help mesoanalisi), MR in [11,13.6] g/kg, SHR in [7,27] m/s, T500 portata a -5.5 °C, correzioni CAPE<1300, LR<5.8, FZL<2400; client 'ML-SHIP': denom 44e6, MR [7,13.6], SHR [7,30]; environment.py: denom 42e6, MR [11,13.6], SHR [7,27]
- **Significato fisico:** Stima ambientale del potenziale di grandine significativa (>= ~5 cm): CAPE, umidita', lapse rate 700-500, temperatura a 500 hPa, shear 0-6 km.
- **Unita' di misura:** adimensionale
- **Variabili necessarie:** cape, dew_point_2m, pressure_msl, temperature_700hPa, temperature_500hPa, geopotential_height_700hPa, geopotential_height_500hPa, shear_0_6 (proxy), freezing_level_height
- **Livelli atmosferici:** 2 m, 700, 500 hPa, quota di gelo
- **Fonte scientifica:** SPC, Significant Hail Parameter (SHiP): spc.noaa.gov/help/ship.html (44e6) e help mesoanalisi (42e6); Thompson et al. (2004), SCP/STP (effective-layer update)
- **Approssimazioni:** parcel: il client chiama CAPE 'MUCAPE' ma il fornitore non documenta il parcel; MR e' di superficie (non MU); per questo il client lo chiama ML-SHIP; client: caps 'mediterranei' MR [7,13.6] e SHR [7,30] DICHIARATI come scelta locale al posto dei cap US [11,13.6]/[7,27]; LR 700-500 geometrico da geopotenziale (approssimazione <0,1%); environment.py e client usano denominatori diversi (42e6 vs 44e6) e cap diversi: due numeri diversi per lo stesso input
- **Limiti di applicabilita':** non e' una misura di grandine al suolo ne' una previsione: nessuna validazione italiana; soglie categoria (300-2000 m2/s2 WMAXSHEAR, size_mm 10/20/35/50/80) sono scelte ingegneristiche dichiarate non validate
- **Gestione dati mancanti:** input mancanti -> ship 0 (client) o None (environment.py); gate CAPE<100 o DLS<5 -> none
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeHailFromParams(` (calcolo SHIP + classi dimensione); `scripts/radar_engine/phase2/environment.py` -> `def ship_env(` (variante 42e6 caps US); `scripts/quality/index_formulas.py` -> `def ship_spc_canonical(` (riferimento SPC); `scripts/quality/index_formulas.py` -> `def ship_app_ml_proxy(` (riferimento variante client); `scripts/quality/index_formulas.py` -> `def ship_environment_variant(` (riferimento variante environment.py)
- **Disponibilita' dati:** client: best_match quando CAPE>=100 e campi presenti; ECMWF 0% (mancano T/Z 700-500 e freezing level)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Allineare denominatore e cap fra client e environment.py o dichiarare la differenza nel pannello Fonti; Commento client 'se SHIP > 0.8' vs codice 'ship > 1.0': allineare il commento alla soglia usata
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### PWAT / Acqua precipitabile (TCWV) (`pwat`)

- famiglia: **termodinamico/idrico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** PWAT = total_column_integrated_water_vapour (kg/m2 = mm) — valore diretto del modello
- **Significato fisico:** Vapore acqueo integrato nella colonna: indicatore di umidita' disponibile per precipitazioni intense.
- **Unita' di misura:** mm (kg/m2)
- **Variabili necessarie:** hourly.total_column_integrated_water_vapour
- **Livelli atmosferici:** colonna intera
- **Fonte scientifica:** Open-Meteo hourly API (variabili cape, convective_inhibition, lifted_index, total_column_integrated_water_vapour)
- **Approssimazioni:** valore diretto, non calcolato
- **Limiti di applicabilita':** soglie 20/25/30/45-50 mm e '>=25 mm' nella regola indici: indicative non validate sul Mediterraneo
- **Gestione dati mancanti:** pwat_missing (best_match) / ecmwf_pwat_missing (ECMWF)
- **Implementazione presente:** `mri-light-<ver>.html` -> `total_column_integrated_water_vapour` (item pwat; regola convIndices); `scripts/common.py` -> `total_column_integrated_water_vapour` (fetch opzionale in coda, unita' kg/m2)
- **Disponibilita' dati:** best_match 22.032/22.032 (100%); ecmwf_ifs 22.032/22.032 (100%)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### LCL (Lifting Condensation Level, approssimato) (`lcl`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** LCL ~ 125 * (T2m - Td2m)  [m AGL] (Lawrence 2005), clamp >= 0
- **Significato fisico:** Quota a cui il parcel satura sollevandosi: LCL basso favorisce tornado e nubi a base bassa.
- **Unita' di misura:** m (AGL)
- **Variabili necessarie:** temperature_2m, dew_point_2m
- **Livelli atmosferici:** 2 m
- **Fonte scientifica:** Lawrence (2005), Bull. Amer. Meteor. Soc. 86:1837 (LCL ~ 125*(T-Td))
- **Approssimazioni:** formula lineare 125 m/°C: errore tipico di decine di m rispetto al calcolo esatto; richiede T-Td >= 0; non e' l'LCL di un parcel mixed-layer ne' di un profilo
- **Limiti di applicabilita':** usata come gate vorticosi (<=1500 m, 2500 m in stagione fredda) e nello STP: soglie ingegneristiche non validate
- **Gestione dati mancanti:** temperature_dewpoint_missing (null); T-Td<0 -> 0 per clamp
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeLclApprox(` (client); `scripts/radar_engine/phase2/environment.py` -> `sb_lcl = max(LCL_LAWRENCE_M` (environment.py); `scripts/radar_engine/severe_stack.py` -> `lcl_m` (S1); `scripts/quality/index_formulas.py` -> `def lcl_lawrence_m(` (riferimento testato)
- **Disponibilita' dati:** best_match 100% (T/Td 2m); ECMWF 100% (T/Td 2m)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### LFC (Level of Free Convection) (`lfc`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** BLOCCATO DA DATI MANCANTI
- **Formula:** quota a cui il parcel sollevato diventa piu' caldo dell'ambiente (cambio di segno di Tv_parcel - Tv_env)
- **Significato fisico:** Base della convezione libera: sopra l'LFC il parcel accelera verso l'alto.
- **Unita' di misura:** m (ASL o AGL, da dichiarare)
- **Variabili necessarie:** profilo verticale di T, Td, p (e geo) su molti livelli, parcel di riferimento
- **Livelli atmosferici:** colonna intera
- **Fonte scientifica:** definizione standard da sounding (AMS Glossary; MetPy lfc)
- **Approssimazioni:** nessuna dichiarata
- **Limiti di applicabilita':** Open-Meteo non espone LFC; il dataset points ha solo T/Td a 850/700 (e T a 500) + T/Td 2m: non basta per un parcel ascent
- **Gestione dati mancanti:** dato assente; nessun null_reason nel prodotto perche' non esiste il campo
- **Implementazione presente:** nessuna
- **Disponibilita' dati:** non disponibile
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Non aggiungere un LFC stimato senza profilo; se si aggiunge un provider con profilo verticale (es. sounding/ERA5 pressure levels), implementarlo come modulo testato
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### EL (Equilibrium Level) (`el`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** BLOCCATO DA DATI MANCANTI
- **Formula:** quota a cui Tv_parcel torna uguale a Tv_env sopra il livello di neutralita'
- **Significato fisico:** Sommita' dell'updraft (fine della spinta di galleggiamento).
- **Unita' di misura:** m (ASL)
- **Variabili necessarie:** profilo verticale T/Td/p, parcel
- **Livelli atmosferici:** colonna intera fino alla tropopausa
- **Fonte scientifica:** definizione standard da sounding (AMS Glossary; MetPy el)
- **Approssimazioni:** nessuna dichiarata
- **Limiti di applicabilita':** non esposto da Open-Meteo e non calcolabile con i soli livelli del dataset points
- **Gestione dati mancanti:** dato assente
- **Implementazione presente:** nessuna
- **Disponibilita' dati:** non disponibile
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Theta-e 850 hPa (temperatura potenziale equivalente) (`theta_e_850`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** theta_e = theta * exp[(3.376/T_L - 0.00254) * r * (1 + 0.81e-3*r)], theta = T_K*(1000/p)^0.2854, r = w_gkg = 1000*0.622*e/(p-e), T_L da Bolton eq. 15
- **Significato fisico:** Temperatura potenziale equivalente: combina calore e umidita' (in K); alta theta-e = aria calda e umida.
- **Unita' di misura:** K
- **Variabili necessarie:** temperature_850hPa, dew_point_850hPa, relative_humidity_850hPa
- **Livelli atmosferici:** 850 hPa
- **Fonte scientifica:** Bolton (1980), Mon. Wea. Rev. 108:1046-1053 (eq. 15, eq. 43)
- **Approssimazioni:** T_L nel client: forma in T/Td 1/(1/(TdK-56)+ln(TK/TdK)/800)+56; verificato equivalente a Bolton eq. 15 entro 0.027 K su 22.032 coppie (effetto su theta-e <= 0.0014 K); e con Magnus 6.112/17.67/243.5; Td da RH con Magnus se Td manca
- **Limiti di applicabilita':** soglia 330 K nella regola indici e nel glossario: indicativa, non validata in Italia; dipende da livelli assenti su ECMWF (0%)
- **Gestione dati mancanti:** dew_point_missing / temperature_missing / ecmwf_pressure_levels_missing
- **Implementazione presente:** `mri-light-<ver>.html` -> `function indiciThetaE850(` (blocco indici sperimentali); `mri-light-<ver>.html` -> `function ensThetaE(` (duplicato nel modulo ensemble (stessa formula, Magnus 17.271/237.7 per Td)); `scripts/quality/index_formulas.py` -> `def theta_e_bolton_k(` (riferimento (eq15 o td_form))
- **Disponibilita' dati:** calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Unificare indiciThetaE850 ed ensThetaE (due costanti Magnus diverse)
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Lapse rate 850-700 hPa (`lapse_850_700`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** LR = (T850 - T700) / (H_geo(700) - H_geo(850))  [°C/km]; H_geo da geopotenziale con R=6371000, 1.00122
- **Significato fisico:** Gradiente termico verticale nello strato 850-700 hPa: instabilita' e potenziale di downdraft (inverted-V).
- **Unita' di misura:** °C/km
- **Variabili necessarie:** temperature_850hPa, temperature_700hPa, geopotential_height_850hPa, geopotential_height_700hPa
- **Livelli atmosferici:** 850-700 hPa
- **Fonte scientifica:** Bolton (1980), Mon. Wea. Rev. 108:1046-1053 (eq. 15, eq. 43) per T; conversione geo del client (approssimazione)
- **Approssimazioni:** geopotenziale->geometrico 1.00122: differisce dalla formula standard (R=6356766) di ~5,5 m a 5,5 km (~0,1% sullo spessore, ~0,01 °C/km); spessore <= 0,1 km rifiutato; 28/306 punti hanno 850 hPa sotto il suolo (geopotenziale < elevazione) e valori T/wind presenti: il lapse rate usa livelli sotto terra
- **Limiti di applicabilita':** soglie 5,5/6,5/7,0 °C/km: indicative, non validate
- **Gestione dati mancanti:** temperature_missing / geopotential_missing / geopotential_thickness_invalid / ecmwf_pressure_levels_missing
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeIndiciSperimentali(` (lapseRate() interna + item lapse_850_700); `mri-light-<ver>.html` -> `function detectDownburst(` (lr 850-700 (geo ASL, senza elevazione: differenza cancella la quota)); `scripts/quality/index_formulas.py` -> `def lapse_rate_c_per_km(` (riferimento testato)
- **Disponibilita' dati:** calcolabile best_match 22.032/22.032 (100%); ECMWF 0/22.032 (0%)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Scartare i livelli di pressione sotto il suolo usando l'elevazione del punto (come ora in environment.py); Dichiarare la conversione approssimata
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Lapse rate 700-500 hPa (`lapse_700_500`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** LR = (T700 - T500) / (H_geo(500) - H_geo(700))  [°C/km]
- **Significato fisico:** Gradiente termico dello strato medio; usato in SHIP e nel glossario.
- **Unita' di misura:** °C/km
- **Variabili necessarie:** temperature_700hPa, temperature_500hPa, geopotential_height_700hPa, geopotential_height_500hPa
- **Livelli atmosferici:** 700-500 hPa
- **Fonte scientifica:** SPC SHIP (lapse rate 700-500); conversione geo del client
- **Approssimazioni:** stessa conversione geo approssimata; 72/22.032 righe (0,33%) hanno 700 hPa sotto il suolo (un punto); LR 700-500 usato in SHIP; il downburst usa invece il lapse rate 850-700
- **Limiti di applicabilita':** soglie 6,0/7,5 °C/km indicative; correzione SHIP lr<5,8 e' scelta SPC non locale
- **Gestione dati mancanti:** temperature_missing / geopotential_missing / geopotential_thickness_invalid / ecmwf_pressure_levels_missing
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeIndiciSperimentali(` (item lapse_700_500); `mri-light-<ver>.html` -> `function computeHailFromParams(` (lr 700-500 per SHIP); `scripts/radar_engine/phase2/environment.py` -> `lr = (t700 - t500) / dh_km` (lr_700_500 con fallback geopotenziale grezzo); `scripts/quality/index_formulas.py` -> `def lapse_rate_c_per_km(` (riferimento testato)
- **Disponibilita' dati:** calcolabile best_match 100%; ECMWF 0%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### MWPI (Microburst Wind Potential Index, proxy downburst) (`mwpi`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** VERIFICATO SOLO IL RIFERIMENTO (implementazione client non testata da test dedicati)
- **Formula:** Pryor (2010): MWPI = CAPE/100 + Gamma + (T-Td)850 - (T-Td)670; client: CAPE/100 + Gamma(850-700, solo se >= 5.5 °C/km) + (T-Td)850 - (T-Td)700
- **Significato fisico:** Potenziale di downburst (microburst): CAPE, lapse rate ripido e aria secca in quota rispetto al basso.
- **Unita' di misura:** adimensionale (K + J/kg/100)
- **Variabili necessarie:** cape, temperature_850hPa, dew_point_850hPa, temperature_700hPa, dew_point_700hPa, relative_humidity_850hPa, relative_humidity_700hPa, geopotential_height_850hPa, geopotential_height_700hPa
- **Livelli atmosferici:** 850 e 700 hPa (700 usato come proxy di 670 hPa)
- **Fonte scientifica:** Pryor (2010) / Pryor & Ellrod, MWPI = CAPE/100 + Gamma + (T-Td)850 - (T-Td)670
- **Approssimazioni:** 670 hPa sostituito da 700 hPa (proxy dichiarato nel codice); termine Gamma azzerato se < 5.5 °C/km (regola del client, non nella formula originale); Td da dew_point_*hPa o Magnus da RH; se CAPE < 600 il client ritorna mwpi=0: 0 significa 'non calcolato', non 'MWPI nullo'
- **Limiti di applicabilita':** disponibile solo con Sviluppo ON (downburst e' indice sperimentale/Dev); pesi dello score downburst (0.30/0.20/0.20/0.10/0.10/0.10) calibrati qualitativamente, non da ROC
- **Gestione dati mancanti:** CAPE<600 o T850/T700 mancanti -> mwpi=0 (out non null); nessun null_reason dedicato
- **Implementazione presente:** `mri-light-<ver>.html` -> `function detectDownburst(` (mwpi + score downburst); `scripts/quality/index_formulas.py` -> `def mwpi_pryor2010(` (riferimento); `scripts/quality/index_formulas.py` -> `def mwpi_downburst_proxy(` (riferimento variante client)
- **Disponibilita' dati:** best_match 100% (con CAPE>=600); ECMWF 0% (T/Td livelli assenti). Snapshot 2026-12-29: CAPE max 320 J/kg (BM) -> MWPI mai attivato
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Distinguere mwpi null (non calcolato) da 0; etichettare il proxy 700 hPa e il gate Gamma>=5.5; Aggiungere MWPI al glossario Fonti
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### DCAPE (Downdraft CAPE) (`dcape`)

- famiglia: **termodinamico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** BLOCCATO DA DATI MANCANTI
- **Formula:** DCAPE = integrale fra livello di partenza del downdraft (es. 600-700 hPa) e superficie di g*(Tv_env - Tv_downdraft)/Tv_env dz
- **Significato fisico:** Energia potenziale del downdraft: indicatore di raffiche discendenti.
- **Unita' di misura:** J/kg
- **Variabili necessarie:** profilo verticale T/Td/p, parcel saturo discendente
- **Livelli atmosferici:** colonna intera (almeno 700-1000 hPa con piu' livelli)
- **Fonte scientifica:** Gilmore & Wicker (1998), Wea. Forecasting 13:396-409
- **Approssimazioni:** nessuna dichiarata
- **Limiti di applicabilita':** non implementato nel client ne' in Python; il dataset points ha solo T/Td 850/700 + T 500 + 2m: profilo insufficiente per un integrale di downdraft
- **Gestione dati mancanti:** dato assente
- **Implementazione presente:** nessuna
- **Disponibilita' dati:** non disponibile
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### VIL density (`vil_density`)

- famiglia: **radar/grandine** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** VIL density = VIL[kg/m2] / echo_top[m] * 1000  [g/m3]
- **Significato fisico:** Densita' della colonna d'acqua liquida integrata: indicatore di grandine (Amburn & Wolf 1997).
- **Unita' di misura:** g/m3
- **Variabili necessarie:** VIL (Radar-DPC), ETM (echo top)
- **Livelli atmosferici:** colonna radar 2D (mosaico DPC)
- **Fonte scientifica:** Amburn & Wolf (1997), Wea. Forecasting 12(3):473-478 (VIL density 3.5 g/m3)
- **Approssimazioni:** ETM del DPC ha soglia non documentata; VMI clippata a 10 dBZ -> spessore approssimato
- **Limiti di applicabilita':** soglia 3.5 g/m3 e' riferimento bibliografico (90% dei casi severi in USA, abstract), non validata in Italia; non e' un prodotto del client punti ma del radar_engine (severe_stack)
- **Gestione dati mancanti:** no_valid_vil_or_echo_top; vil_product_missing; etm_product_missing
- **Implementazione presente:** `scripts/radar_engine/severe_stack.py` -> `def vil_density(` (S2); `scripts/quality/index_formulas.py` -> `def vil_density_g_m3(` (riferimento testato)
- **Disponibilita' dati:** radar_engine: quando VIL ed ETM sono nel bundle (run reali); snapshot repo: vedi data/radar/latest.json
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### MESH / SHI (Maximum Estimated Size of Hail) (`mesh`)

- famiglia: **radar/grandine** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO (test esistenti test_mesh_overhang_bunkers.py)
- **Formula:** E(Z)=5e-6*10^(0.084*Z)*W(Z); SHI=0.1*int_{H0}^{H(-20)} W_T(H)*E(Z) dH; MESH=2.54*sqrt(SHI) [mm]
- **Significato fisico:** Stima radar della dimensione massima attesa di grandine da riflettivita' verticale (10 CAPPI DPC da 1 km).
- **Unita' di misura:** mm
- **Variabili necessarie:** CAPPI_1..10 Radar-DPC (dBZ), H0 = quota 0 °C (freezing_level_height), H(-20 °C) da profilo T Open-Meteo
- **Livelli atmosferici:** CAPPI 1-10 km slm, passo 1 km
- **Fonte scientifica:** Witt et al. (1998), Wea. Forecasting 13(2):286-303 (MESH, eq. 1-3, 6)
- **Approssimazioni:** dh=1000 m fisso (Witt usa spessori adattivi 250 m-1 km); H0/H-20 da NWP e non da sounding; quote ASL (Witt usa ARL); CAPPI DPC interpolati e lisciati; nessun CAPPI sotto 1 km; calibrazione 2.54 su 147 casi USA (75° percentile); MESH e' stima, non misura: sovrastima nota (Picca & Ryzhkov 2012 in Murillo & Homeyer 2019)
- **Limiti di applicabilita':** nessuna validazione italiana; resta proxy sperimentale (sezione 3.2 del disciplinare); richiede >=4 livelli CAPPI in copertura, altrimenti null con cappi_levels<4
- **Gestione dati mancanti:** cappi_levels<4; pixel_coverage_below_4_levels; thermal_levels_missing; cappi_grid_mismatch; witt_table_unavailable
- **Implementazione presente:** `scripts/radar_engine/severe_stack.py` -> `def mesh_from_cappi(` (S2 Witt et al. 1998); `scripts/radar_engine/severe_stack.py` -> `def hail_layer(` (orchestrazione + null_reason); `scripts/quality/index_formulas.py` -> `def mesh_mehs_mm(` (riferimento eq. 6)
- **Disponibilita' dati:** radar_engine: quando il set CAPPI e' disponibile (gate grandine); non nel client punti
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Distinguere in UI segnale radar / stima MESH / osservazione verificata (sezione 3.2)
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Overhang / nucleo elevato (`overhang`)

- famiglia: **radar/struttura** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** dBZ6 - dBZ2 per colonna; elevated_core: dBZ(6 km)>=45 e dBZ(2 km)<45; strong: dBZ(6 km)>=50
- **Significato fisico:** Presenza di eco intensa in quota sopra eco debole al basso (struttura compatibile con grandine/updraft).
- **Unita' di misura:** dBZ (gradiente) e conteggi di colonne
- **Variabili necessarie:** CAPPI_2, CAPPI_6
- **Livelli atmosferici:** 2 km e 6 km slm
- **Fonte scientifica:** SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** soglie 45/50 dBZ e quote 2/6 km: SCELTA INGEGNERISTICA (nessuna calibrazione); maschera cella/tracking; fallback finestra +/-45 km dichiarato in footprint.source
- **Limiti di applicabilita':** descrive una struttura, non prova rotazione ne' grandine al suolo
- **Gestione dati mancanti:** cappi_low_or_high_missing; no_overlapping_cappi_coverage; no_column_with_echo_both_levels
- **Implementazione presente:** `scripts/radar_engine/severe_stack.py` -> `def overhang_layer(` (S2b)
- **Disponibilita' dati:** radar_engine quando CAPPI_2 e CAPPI_6 sono presenti
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Bunkers RM/LM (storm motion) (`bunkers_rm_lm`)

- famiglia: **cinematico** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO (test esistenti + nuovo test elevazione)
- **Formula:** moto medio 0-6 km (trapezio sulle quote) +/- 7.5 m/s lungo la perpendicolare dello shear V(6 km)-V(sup); RM = +deviazione a destra (emisfero nord), LM = -
- **Significato fisico:** Moto atteso di una supercella right-mover/left-mover; descrittore ambientale, non prova di rotazione.
- **Unita' di misura:** m/s (u,v) + direzione verso
- **Variabili necessarie:** profilo vento con quote (Open-Meteo environment.py), moto osservato dal tracking (opzionale, per la deviazione)
- **Livelli atmosferici:** 0-6 km AGL (richiede profilo che copra 6 km e parta da <=500 m)
- **Fonte scientifica:** Bunkers et al. (2000), Wea. Forecasting 15:61-79
- **Approssimazioni:** offset 7.5 m/s e' euristica Bunkers; profilo wind_profile_nodes: fino al 2026-12-30 mescolava 10 m AGL con quote ASL (corretto con l'elevazione del fornitore e scarto livelli sotto il suolo); moto osservato dal tracking limitato dal gate cinematico 200 km/h
- **Limiti di applicabilita':** non validato quantitativamente; rotation_measurable resta false
- **Gestione dati mancanti:** wind_profile_incomplete_0_6km; shear_below_1ms; observed_motion_missing; observed_motion_above_kinematic_gate
- **Implementazione presente:** `scripts/radar_engine/severe_stack.py` -> `def bunkers_rm_lm(` (S1b); `scripts/radar_engine/phase2/environment.py` -> `def bunkers_right_mover(` (media aritmetica (usata per SRH)); `mri-light-<ver>.html` -> `function bunkersRM(` (client: meanWindStrata con quote AGL); `scripts/quality/index_formulas.py` -> `def bunkers_rm(` (riferimento testato)
- **Disponibilita' dati:** environment.py: quando il profilo orario con quote copre 6 km; dopo la correzione AGL, solo dove 6 km AGL sono realmente coperti
- **Correzioni necessarie/effettuate:** FIX 2026-12-30 environment.py: quote del profilo vento convertite da ASL a AGL con l'elevazione del fornitore e livelli sotto il suolo scartati (prima un punto a 3000 m poteva avere un profilo '0-6 km' di soli ~3 km reali)
- **Proposte client (HTML non modificato in questo intervento):** Nel client, filtrare i livelli sotto il suolo (usando store.elevation) prima di levels03/levels06/levelsAGLTable
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Overshooting Top (OT) (`overshooting_top`)

- famiglia: **satellite/convezione** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** rilevamento IR 10.8 um: gradiente/anomalia fredda di pixel rispetto all'anvil; soglie ctt/anvil/anomaly/ring in satellite_ot.py
- **Significato fisico:** Cupola fredda che supera la sommita' dell'incudine: indicatore di updraft intenso.
- **Unita' di misura:** booleano + confidenza qualitativa (high/medium/low)
- **Variabili necessarie:** IR_108 (MSG SEVIRI 10.8 um, Radar-DPC griglia TM 1 km)
- **Livelli atmosferici:** nube (IR)
- **Fonte scientifica:** Bedka et al. (2010), J. Appl. Meteor. Climatol. 49:181-202 (OT IR 10.8 um)
- **Approssimazioni:** confidenza 3+ pixel high, 1-2 medium: SCELTA INGEGNERISTICA
- **Limiti di applicabilita':** non e' una misura di rotazione ne' di grandine; dipende dalla risoluzione IR e dalla copertura del frame
- **Gestione dati mancanti:** ir108_frame_unavailable; no_valid_ir_pixels; ot_evaluation_failed
- **Implementazione presente:** `scripts/radar_engine/severe_stack.py` -> `def ot_layer_from_grid(` (S3 riuso phase2/satellite_ot.py)
- **Disponibilita' dati:** radar_engine quando IR_108 e' disponibile
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### SOI (Structural Organization Index) — indice proprietario (`soi`)

- famiglia: **radar/organizzazione** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** SOI = 100 * (0.25*intensity_core + 0.30*organization + 0.10*core_morphology + 0.15*persistence + 0.20*growth_sustained); SOI v2 = somma pesata di base/hook/structure/ot/lightning con rinormalizzazione sui presenti
- **Significato fisico:** Descrittore morfologico composito 0-100 dell'organizzazione delle strutture convettive radar; NON una diagnosi, NON una probabilita', NON severita'.
- **Unita' di misura:** punteggio 0-100 (bande unorganized/organized/strong/intense)
- **Variabili necessarie:** track radar (VMI DPC): dBZ max/medio, Organization Score, morfologia, persistenza, crescita; Fase 2: hook, structure, OT, fulmini
- **Livelli atmosferici:** mosaico radar 2D (nessun Doppler: rotazione non misurabile)
- **Fonte scientifica:** indice proprietario MeteoRisk; sezione 3 del disciplinare (calibrazione SOI)
- **Approssimazioni:** pesi storici non calibrati su dataset etichettato; soi_v2 pesa 0.00 l'ambiente NWP (rimosso il 2026-11-21); bande soi_v2 diverse da SOI
- **Limiti di applicabilita':** rotation_measurable=false (no Doppler DPC); soi_v2 < soi di ~20 punti per costruzione (componenti hook/ot spesso 0)
- **Gestione dati mancanti:** componenti assenti -> None (esclusi e peso rinormalizzato in soi_v2); tutti assenti -> null
- **Implementazione presente:** `scripts/radar_engine/convective_structure.py` -> `def structural_organization_index(` (SOI Fase 1); `scripts/radar_engine/phase2/aggregate.py` -> `soi_v2` (SOI v2)
- **Disponibilita' dati:** radar_engine: data/radar/convective_structures.json (quando il run radar pubblica strutture)
- **Correzioni necessarie/effettuate:** Nessuna modifica: la calibrazione SOI/MESH e' l'oggetto della sezione 3 del disciplinare (altro intervento)
- **Proposte client (HTML non modificato in questo intervento):** Mantenere etichette 'descrittore' e rotation_measurable=false
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Classe dimensionale grandine NWP (WMAXSHEAR + SHIP) (`hail_size_class`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** classi WMAXSHEAR_adj: <300 none, 300-500 small (10 mm), 500-1000 small-medium (20), 1000-1500 medium-large (35), 1500-2000 large (50), >=2000 very-large (80); WMAXSHEAR_adj = WMAXSHEAR * fzlPenalty(4000-4500 m) * codeBoost(96/99=1.2); boost small-medium->medium-large se SHIP>1; melting gate >4500 m declassa small/small-medium a none e medium-large a small-medium
- **Significato fisico:** Categoria descrittiva del potenziale di grandine da NWP (non probabilita', non misura).
- **Unita' di misura:** categoria + mm nominali
- **Variabili necessarie:** cape, shear_0_6 (proxy), freezing_level_height, weathercode, ship
- **Livelli atmosferici:** colonna (WMAXSHEAR) + quota di gelo AGL
- **Fonte scientifica:** Taszarek et al. (2017), Mon. Wea. Rev. 145:1511-1528 (WMAXSHEAR); SPC, Significant Hail Parameter (SHiP): spc.noaa.gov/help/ship.html (44e6) e help mesoanalisi (42e6); soglie e penalita': SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** soglie in WMAXSHEAR, fzlPenalty, melting gate, codeBoost e dimensioni mm: tutte SCELTE INGEGNERISTICHE non validate in Italia; commento 'se SHIP > 0.8' vs codice 'ship > 1.0'; fzlPenalty continua solo 4000-4500 m (oltre 4500 solo melting gate)
- **Limiti di applicabilita':** nessuna validazione contro osservazioni di grandine; entra nel fill dei rischi come livello L1-L4 -> da trattare come sperimentale
- **Gestione dati mancanti:** gate CAPE<100 o dls<5 -> none/size 0; fzl mancante -> nessuna penalita' melting (fail-open dichiarato)
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeHailFromParams(` (classi + SHIP); `mri-light-<ver>.html` -> `function computeHailMetrics(` (estrazione parametri)
- **Disponibilita' dati:** best_match quando CAPE>=100 e campi presenti; ECMWF raramente (mancano T/Z 700-500 e freezing level)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Etichettare nel pannello rischi come 'stima NWP non validata'; non usare come previsione di dimensione
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Score potenziale grandine (computeHailProb) (`hail_prob_score`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** env = media pesata di 0.35*min(SHIP/3,1) + 0.30*min((WMS-300)/1700,1) + 0.20*min((CAPE-100)/2400,1) + 0.15*min((shear-5)/25,1) (pesi rinormalizzati sui presenti); score = trigger*(0.45+0.55*env) con trigger da codice WMO/rovescio/pioggia; correzioni FZL>4000/4500 e CIN>150; livello 0-5 da score 0.15/0.3/0.5/0.7
- **Significato fisico:** Score euristico 0-1 del potenziale di grandine (non probabilita' calibrata).
- **Unita' di misura:** score 0-1 + livello 0-5
- **Variabili necessarie:** cape, ship, wmaxshear, shear_0_6, fzl_agl, cin, code, rain, showers
- **Livelli atmosferici:** colonna
- **Fonte scientifica:** SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** tutti i pesi e le soglie sono SCELTE INGEGNERISTICHE non calibrate; il nome 'HailProb' e i commenti parlano di probabilita' ma il valore e' uno score
- **Limiti di applicabilita':** non e' una probabilita' calibrata; usare solo come indicatore sperimentale (Dev)
- **Gestione dati mancanti:** senza CAPE/SHIP/WMAXSHEAR/shear -> score 0 con reason; input mancanti esclusi dalla media pesata
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeHailProb(` (metrica hail prob (Dev))
- **Disponibilita' dati:** best_match quando CAPE>0; ECMWF limitato
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Rinominare 'score potenziale grandine' (non 'probabilita') e dichiarare i pesi non calibrati
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Score downburst (con MWPI) (`downburst_score`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** score = 0.30*sCape + 0.20*sDry + 0.20*sLr + 0.10*sDd + 0.10*sWbz + 0.10*sTrig; soglie 0.34/0.50/0.68/0.84; gate CAPE>=600, lr>=5.0; strutturato se score>=0.5 e sDry>=0.4 e lr>=6.0
- **Significato fisico:** Potenziale di raffiche convettive discendenti (microburst) in ambiente mediterraneo; include MWPI proxy.
- **Unita' di misura:** score 0-1 + livello 0-4
- **Variabili necessarie:** cape, code, rain, showers, t850/t700, td850/td700 (o RH), z850/z700, freezing_level_height
- **Livelli atmosferici:** 850-700 hPa + quota di gelo
- **Fonte scientifica:** Pryor (2010) / Pryor & Ellrod, MWPI = CAPE/100 + Gamma + (T-Td)850 - (T-Td)670; pesi: Miglietta et al. (2025) citato come contesto + SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** caps e coefficienti dello score calibrati qualitativamente (dichiarato nel codice: non da ROC); sCape saturato a 2600 J/kg, sDry (dd700-3)/12, sLr (lr-5.5)/3, sDd (dd700-dd850-2)/6, sWbz finestra 2.2-4.5 km AGL; z700/z850 fallback a 3000/1500 m se mancano (default silenzioso)
- **Limiti di applicabilita':** solo Sviluppo (Dev); nessuna validazione empirica
- **Gestione dati mancanti:** CAPE<600 o T850/T700 mancanti -> level 0, mwpi 0; lr<5 -> level 0
- **Implementazione presente:** `mri-light-<ver>.html` -> `function detectDownburst(` (downburst score + MWPI)
- **Disponibilita' dati:** best_match 100% (CAPE>=600 raro in inverno); ECMWF 0%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Evitare default 3000/1500 m se geopotenziale manca (null + motivo); Dichiarare i pesi non calibrati nella legenda
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Indice Convezione (score termodinamico + shear) (`conv_index`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** termo = pesi 0.45*clamp((CAPE-250)/3750) + 0.30*clamp(-LI/9) + 0.25*clamp((K-15)/25) (pesi rinormalizzati); * cinPenalty (1 sotto 100 J/kg, 0 oltre 350); con shear: 0.55*termo + 0.45*(0.6*clamp(shear/30)+0.4*clamp(SRH/250)) + 0.05/0.05 cross-check SCP/WMAXSHEAR; livelli 0-5 da score 0.15/0.30/0.50/0.70
- **Significato fisico:** Score 0-1 del potenziale convettivo ambientale (Dev).
- **Unita' di misura:** score 0-1 + livello 0-5
- **Variabili necessarie:** cape, li, k_index, cin, shear_0_6, srh_0_3, wmaxshear, scp, code
- **Livelli atmosferici:** colonna + livelli 850/700/500 per K
- **Fonte scientifica:** SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata); soglie CAPE/LI/K da letteratura USA (NWS/SPC) citate nel codice, non validate in Italia
- **Approssimazioni:** saturazioni e pesi ingegneristici; K da K-index calcolato (non dal campo sorgente nullo)
- **Limiti di applicabilita':** 'probabilita' rinominata 'Potenziale' in 10.52.20.0: resta score non calibrato; visibile solo in Dev
- **Gestione dati mancanti:** CAPE/LI/K tutti mancanti -> noData (n/d); input mancanti esclusi dalla media pesata
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeConvectiveIndex(` (metrica conv (Dev)); `mri-light-<ver>.html` -> `function cinPenalty(` (penalita' CIN continua)
- **Disponibilita' dati:** best_match; ECMWF solo CAPE (LI/K null)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Potenziale temporalesco (computeThunderProb) (`thunder_potential`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** env = pesi 0.40*clamp((CAPE-150)/3750) + 0.35*clamp(-LI/9) + 0.25*clamp((K-15)/25) (rinormalizzati); trigger da codice WMO/rovescio (0.12+0.28*env .. 1); score = clamp(trigger*(0.55+0.45*env)) * cinPenalty; livelli 0-5 da score
- **Significato fisico:** Score 0-1 del potenziale temporalesco ambientale + innesco (Dev); NON una probabilita'.
- **Unita' di misura:** score 0-1 + livello 0-5
- **Variabili necessarie:** cape, li, k_index, cin, code, rain, showers
- **Livelli atmosferici:** colonna + 850/700/500
- **Fonte scientifica:** SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** trigger e pesi euristici non calibrati
- **Limiti di applicabilita':** il nome storico 'Prob. Temp.' e' stato rinominato 'Potenziale'; nessuna probabilita' calibrata
- **Gestione dati mancanti:** CAPE/LI/K mancanti -> n/d
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeThunderProb(` (metrica thunderprob (Dev))
- **Disponibilita' dati:** best_match; ECMWF limitato
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Potenziale mesociclonico (computeMesocycloneProb) (`mesocyclone_potential`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** score = 0.45*rot + 0.35*cin + 0.20*termo; rot da EHI>=0.5 + SCP>=1 + WMAXSHEAR>=600 + scLevel; cin da shear>=15 + SRH; termo da CAPE>=100; dataCompleteness a parte; livelli 0-5 da score
- **Significato fisico:** Score di famiglia 0-1 di ambiente favorevole a convezione organizzata/mesociclone (Dev).
- **Unita' di misura:** score 0-1 + livello 0-5
- **Variabili necessarie:** cape, srh_0_3, shear_0_6, scp, wmaxshear, code, rain, prob, scLevel
- **Livelli atmosferici:** colonna + 0-3/0-6 km
- **Fonte scientifica:** SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** pesi 0.45/0.35/0.20 e rampe: SCELTE INGEGNERISTICHE non calibrate; campo 'prob' nel risultato non e' una probabilita' (confidenceType='non calibrata')
- **Limiti di applicabilita':** solo Dev; usare come potenziale, non come previsione
- **Gestione dati mancanti:** tutti i campi mancanti -> n/d; confidence null con confidenceType non calibrata
- **Implementazione presente:** `mri-light-<ver>.html` -> `function computeMesocycloneProb(` (metrica mesocicloni (Dev))
- **Disponibilita' dati:** best_match; ECMWF parziale (CAPE si', shear/SRH no)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Rinominare il campo 'prob' in 'score' per evitare di attribuire probabilita'
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Ambiente favorevole a vortici (detectVorticosi + score) (`vorticosi_potential`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** gate: CAPE>=150, shear_0_6>=15 m/s, SRH_0-3>=80, LCL<=1500 m (2500 m nov-feb), codice WMO 95-99 -> livello 1; score 0-1 dalla mappa del livello
- **Significato fisico:** Indicatore ambientale (non osservazione) di condizioni compatibili con vortici/trombe; non prova di rotazione.
- **Unita' di misura:** livello 0-1 + score 0-1
- **Variabili necessarie:** cape, shear_0_6, srh_0_3, lcl, code, temperature_2m, dew_point_2m
- **Livelli atmosferici:** 0-3/0-6 km proxy + LCL
- **Fonte scientifica:** Pucik et al. (2015); Taszarek et al. (2017/2020); Ingrosso et al. (2020) citati nel codice; soglie: SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** proxy di shear/SRH non 0-3/0-6 km AGL; stagionalita' hslcFactor mese: 0.5/1.0 empirica
- **Limiti di applicabilita':** solo Dev; nessuna validazione
- **Gestione dati mancanti:** gate falliti -> level 0
- **Implementazione presente:** `mri-light-<ver>.html` -> `function detectVorticosi(` (gate ambiente vortici); `mri-light-<ver>.html` -> `function computeVorticosiProb(` (score potenziale (Dev))
- **Disponibilita' dati:** best_match; ECMWF 0% (mancano shear/SRH)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Occorrenza climatologica condizionata (Ingrosso 2023, Eq. 3) (`prob_tornado_ingrosso`)

- famiglia: **proprio/composito** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** log10(P) = -6.6 + WMAX / (3.1 + 5.2*WMAX/WS700), WMAX = sqrt(2*CAPE), WS700 = dls03 (shear sfc-700 hPa)
- **Significato fisico:** Stima empirica di occorrenza climatologica condizionata da Ingrosso (2023); dominio atteso 1e-7..1e-3, NON 0-1.
- **Unita' di misura:** occorrenza (10^logP), non probabilita' 0-1
- **Variabili necessarie:** cape, shear_0_3 (dls03 proxy)
- **Livelli atmosferici:** sfc-700 hPa
- **Fonte scientifica:** Ingrosso et al. (2023) Eq. 3 (citato nel codice)
- **Approssimazioni:** WS700 = dls03 sfc-700 hPa (proxy); formula originale su sounding
- **Limiti di applicabilita':** calcolato e NON consumato ne' mostrato (solo Dev, commento 'non validata su dati italiani — NON e' un rischio 0-1'); §0 regola 11: non attribuire probabilita' a prodotti non calibrati
- **Gestione dati mancanti:** CAPE<=0 o dls03<=0 -> null
- **Implementazione presente:** `mri-light-<ver>.html` -> `var probTornado = null;` (computeSevereIndices, non consumato)
- **Disponibilita' dati:** calcolabile best_match quando CAPE>=100 e livelli presenti; non esposto
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Mantenere non esposto; se esposto, etichettare come occorrenza climatologica non validata e senza campi 'prob'
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### CAPE x DLS (Craven & Brooks 2004) (`craven_brooks`)

- famiglia: **composito** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Formula:** CAPE * DLS (J/kg * m/s)
- **Significato fisico:** Prodotto CAPE x shear profondo: combinazione di instabilita' e organizzazione.
- **Unita' di misura:** J/kg * m/s
- **Variabili necessarie:** cape, shear_0_6 (proxy)
- **Livelli atmosferici:** 0-6 km (proxy sfc-500)
- **Fonte scientifica:** Craven & Brooks (2004), Wea. Forecasting 19:1046-1055 (citato nel codice)
- **Approssimazioni:** DLS proxy sfc-500 hPa
- **Limiti di applicabilita':** calcolato e NON consumato (computeSevereIndices, 'CALCOLATO, NON CONSUMATO')
- **Gestione dati mancanti:** cape o shear null -> null
- **Implementazione presente:** `mri-light-<ver>.html` -> `var craven =` (computeSevereIndices, non consumato)
- **Disponibilita' dati:** calcolabile best_match quando CAPE>=100; non esposto
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Heat Index (NOAA/NWS Rothfusz) (`heat_index`)

- famiglia: **termico/biometeorologico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** HI = polinomio di Rothfusz in T (°C) e RH (%) con correzioni RH<13% (27-44 °C) e RH>85% (27-31 °C); sotto 27 °C ritorna T
- **Significato fisico:** Temperatura percepita per caldo umido.
- **Unita' di misura:** °C
- **Variabili necessarie:** temperature_2m (singleTemp), relativehumidity_2m
- **Livelli atmosferici:** 2 m
- **Fonte scientifica:** NOAA/NWS Rothfusz (1990), Heat Index regression
- **Approssimazioni:** coefficienti Celsius derivati dalla regressione °F; correttezza verificata su esempio NWS 90 °F/70% -> 105,9 °F (41,1 °C); sotto 27 °C ritorna T: non distingue 'non applicabile' da 'valore'
- **Limiti di applicabilita':** sviluppato per clima USA, non validato in Italia; soglie 27/32/41/54 °C = categorie NWS (non soglie di allerta italiane); usato solo nella metrica termica Dev, non nel badge caldo (che usa Tmax secca)
- **Gestione dati mancanti:** T o RH null -> null
- **Implementazione presente:** `mri-light-<ver>.html` -> `function calcHeatIndex(` (formula); `mri-light-<ver>.html` -> `function computeThermalRisk(` (livelli 1-5); `scripts/quality/index_formulas.py` -> `def heat_index_rothfusz_c(` (riferimento testato)
- **Disponibilita' dati:** best_match/ECMWF 100% T/RH; snapshot invernale 2026-12-29: T max quasi sempre <27 °C -> heat index = T (non applicabile)
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Restituire null sotto 27 °C invece della temperatura, per non ambiguita'
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Humidex (Masterton & Richardson 1979) (`humidex`)

- famiglia: **termico/biometeorologico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** H = T + 0.5555*(e - 10), e = 6.11*exp(5417.7530*(1/273.16 - 1/(Td+273.16)))
- **Significato fisico:** Temperatura di disagio percepito (aria umida).
- **Unita' di misura:** °C (indice)
- **Variabili necessarie:** temperature_2m, dew_point_2m (o RH -> Magnus se manca)
- **Livelli atmosferici:** 2 m
- **Fonte scientifica:** Masterton & Richardson (1979), Environment Canada Humidex
- **Approssimazioni:** formula Environment Canada; Td da Magnus (17.625/243.04) se manca il dew point
- **Limiti di applicabilita':** categorie 30/35/40/46 = riferimento canadese, non validato in Italia
- **Gestione dati mancanti:** T o Td null -> null
- **Implementazione presente:** `mri-light-<ver>.html` -> `function calcHumidex(` (formula); `mri-light-<ver>.html` -> `function computeThermalRisk(` (livelli 1-5); `scripts/quality/index_formulas.py` -> `def humidex(` (riferimento testato)
- **Disponibilita' dati:** best_match/ECMWF 100%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### Wind Chill (Osczevski & Bluestein 2005) (`wind_chill`)

- famiglia: **termico/biometeorologico** · sperimentale: **si** · proprietario: **no**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** T_wc = 13.12 + 0.6215*T - 11.37*V^0.16 + 0.3965*T*V^0.16  (T °C, V km/h); ritorna T se T>10 °C o V<=4.8 km/h
- **Significato fisico:** Temperatura percepita per vento e freddo.
- **Unita' di misura:** °C
- **Variabili necessarie:** temperature_2m (o tempMin), windspeed_10m
- **Livelli atmosferici:** 2 m / 10 m
- **Fonte scientifica:** Osczevski & Bluestein (2005), Wind Chill (V in km/h)
- **Approssimazioni:** valida per T<=10 °C e V>4.8 km/h; fuori dominio ritorna T (il livello puo' risultare 'Basso rischio' con T<0 e vento debole)
- **Limiti di applicabilita':** soglie -27/-39/-47/-55 °C = riferimento canadese; non validate in Italia
- **Gestione dati mancanti:** T o vento null -> null
- **Implementazione presente:** `mri-light-<ver>.html` -> `function calcWindChill(` (formula); `mri-light-<ver>.html` -> `function computeThermalRisk(` (livelli 0-5); `scripts/quality/index_formulas.py` -> `def wind_chill_c(` (riferimento testato)
- **Disponibilita' dati:** best_match/ECMWF 100%; snapshot 2026-12-29: applicabile su ore fredde/ventose
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** nessuna
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)

### fogScoreC (indice ambientale nebbia 0-100) (`fog_score`)

- famiglia: **proprio/visibilita** · sperimentale: **si** · proprietario: **si**
- **Stato di validazione (§14):** IMPLEMENTATO MA NON VALIDATO
- **Verifica formula/implementazione:** COMPLETATO E VERIFICATO
- **Formula:** score = round(100*(0.55*sat + 0.25*calm + 0.20*hum)); sat=clamp((4-DPD)/3), calm=clamp((22-V)/(18)), hum=clamp((RH-80)/20); colorazione solo se score>=75 e V<=4 km/h e RH>=95% nella stessa ora
- **Significato fisico:** Punteggio euristico di condizioni favorevoli alla nebbia (non la visibilita' osservata, non una probabilita').
- **Unita' di misura:** punti 0-100
- **Variabili necessarie:** temperature_2m, dew_point_2m, windspeed_10m, relativehumidity_2m
- **Livelli atmosferici:** 2 m / 10 m
- **Fonte scientifica:** SCELTA INGEGNERISTICA MeteoRisk (nessuna citazione scientifica: non validata)
- **Approssimazioni:** soglie e pesi 0.55/0.25/0.20: SCELTA INGEGNERISTICA dichiarata; definizione fogScoreC duplicata due volte identica nel client (una sola usata); fasce 25-49/50-74 di fatto irraggiungibili perche' il valore e' pubblicato solo se >=75
- **Limiti di applicabilita':** non e' un indice validato: il campione METAR 43 stazioni/1.649 bollettini non basta per tarare (dichiarato nel codice); il badge/fill nebbia usa la visibilita' prevista, non fogScoreC
- **Gestione dati mancanti:** T/Td/vento/RH null -> null
- **Implementazione presente:** `mri-light-<ver>.html` -> `function fogScoreC(` (definizione duplicata (identica)); `scripts/quality/index_formulas.py` -> `def fog_score_c(` (riferimento testato)
- **Disponibilita' dati:** best_match/ECMWF 100%
- **Correzioni necessarie/effettuate:** nessuna
- **Proposte client (HTML non modificato in questo intervento):** Rimuovere la seconda definizione duplicata di fogScoreC; Etichettare come indice ambientale euristico nel tooltip
- **Metriche di validazione applicabili:** distribuzione / sensitivita' (indice ambientale, non classificatore)


---

## 3. Indici assenti: stato esplicito (§1.1, §1.3)

| Indice | Stato §14 | Motivo |
| :--- | :--- | :--- |
| Showalter Index | **NON IMPLEMENTATO** | calcolabile in linea di principio da T850/Td850/T500 (best_match) ma richiede integrazione pseudo-adiabatica non implementata; mai esposto |
| LFC | **BLOCCATO DA DATI MANCANTI** | Open-Meteo non espone LFC; il dataset punti non ha un profilo T/Td/p sufficiente per un parcel ascent |
| EL | **BLOCCATO DA DATI MANCANTI** | come LFC: nessun profilo verticale completo, non esposto dal fornitore |
| DCAPE | **BLOCCATO DA DATI MANCANTI** | richiede profilo verticale T/Td/p su piu' livelli per il downdraft; non implementato e non calcolabile dal dataset punti |

**Cosa manca per calcolare LFC/EL/DCAPE/Showalter**: un profilo verticale di temperatura, dew point e geopotenziale (almeno 1000-500 hPa con passo <= 25-50 hPa, idealmente sounding o modello a livelli di pressione nativi) e la definizione del parcel. Open-Meteo fornisce solo 850/700 (T/Td) e 500 (T) oltre a 2 m; il radar engine usa l'API oraria con 700/500/450/600 hPa parziali, ma non un profilo completo.

## 4. Elenco completo delle implementazioni verificate

`python -m scripts.quality.index_catalog --verify-anchors --root .` controlla che ogni simbolo dichiarato nelle schede esista nei file del repository: **109/109 simboli trovati** nella baseline 1.3.2.27 (0 mancanti).
