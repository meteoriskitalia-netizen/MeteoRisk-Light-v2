# UNCERTAINTY_FRAMEWORK - Rappresentazione dell'incertezza: i 7 tipi A-G, cosa e' misurato e regole di visualizzazione (Intervento 9, §9)

**Data:** 2026-12-30.
**Documento del disciplinare:** *MeteoRisk Italia Next - Disciplinare tecnico-scientifico
degli interventi prioritari*, **§9 Migliore rappresentazione dell'incertezza**
(9.1 tipi A-G, 9.2 ensemble, 9.3 mappe, 9.4 previsioni locali, 9.5 nowcasting).
**Ambito:** MeteoRisk Light (questo repository).
**Snapshot misurato:** `main` `1206598125f72be98d9ace47387030e0cb6cc810` (2026-12-30T03:01:18Z,
tree `26fd36894e46ec46b43f54a2575b82d14561c64f`, 1.373 file; tarball 55.477.382 B,
sha256 `3d3d58cf0b7639ac...`). Client **1.3.2.27** (BUILD 290, 2026-12-29), HTML
`mri-light-1.3.2.27.html` 5.403.226 B / 57.025 righe.
**Misure:** tutte le cifre di questo documento vengono da
`docs/UNCERTAINTY_AUDIT.json` (70.301 B, schema `meteorisk.uncertainty_audit/1`,
sha256 `155eceeed18792cce1fd14b22bdd366cd178dcbb9be490467daa20fbd6709c60`,
generato da `scripts/quality/uncertainty_audit.py`) o dai file citati. I file live
(`data/radar/*.json`, `data/latest/meteorisk-points.json`) sono una fotografia:
`generated_from.inputs` dell'audit ne registra sha256 e byte.
**Documento complementare:** `docs/UNCERTAINTY_VISUALIZATION.md` (come rappresentare:
mappe, ensemble, nowcasting, opzioni, costi/rischi).

---

## 1. Scopo e distinzioni concettuali

Il §9 chiede di rendere **esplicita** l'incertezza associata ai prodotti meteorologici,
in modo trasversale all'applicazione, senza usare un unico valore generico per tutte le
componenti. L'incertezza non e' una probabilita' calibrata, non e' un pericolo e non e'
l'affidabilita' tecnica del dato: sono quattro concetti distinti che nel sistema hanno
misure e palette diverse.

| Concetto | Cosa misura | Dove vive nel sistema | Colore / segno |
| :--- | :--- | :--- | :--- |
| **Incertezza** | quanto puo' variare una stima (osservazione, modello, tempo, spazio, algoritmo, copertura, classe) | questo documento + `UNCERTAINTY_VISUALIZATION.md`; oggi solo in parte (nowcast probabilistico e affianchi) | *nessuna palette dedicata oggi*: da introdurre (gap U3); mai riusare verde/semaforo di pericolo |
| **Probabilita' calibrata** | frequenza attesa di un evento verificata su un campione (Brier/reliability/CRPS) | **non esiste** per il nowcast in produzione ne' per il dataset puntuale | non mostrata come tale finche' non esiste una verifica prospettica |
| **Pericolo / rischio** | intensita' e potenziale del fenomeno (e livello di rischio) | mappe rischi, `RISK_LEVEL_THRESHOLDS`, `RISK_BAND_COLORS` (`#22c55e`...`#a855f7`) | verde -> lime -> giallo -> arancio -> rosso -> magenta: **riservata a pericolo/rischio** |
| **Affidabilita' del dato** | qualita' tecnica del dato pubblicato (freschezza, completezza, copertura, integrita', ...) | `docs/DATA_RELIABILITY_STATUS.json`, 5 livelli, 19 sorgenti | blu -> viola -> grigio (`#1B4F72`, `#2E86C1`, `#7FB3D5`, `#6C3483`, `#6E6E6E`), **mai verde**, distinta dal rischio (distanza RGB minima misurata 108,04) |

**Regola madre (disciplinare §9.2 e §15):** la dispersione fra membri di un ensemble
**non e' una probabilita' calibrata**; l'accordo fra modelli **non e' un punteggio di
affidabilita'**; l'affidabilita' del dato **non e' probabilita' ne' pericolo**; il
nowcasting deterministico **non e' una previsione completa dell'evoluzione temporalesca**.

---

## 2. Inventario dei sette tipi di incertezza (disciplinare §9.1)

Definizioni dal disciplinare:

- **A. Incertezza osservativa**
- **B. Incertezza del modello**
- **C. Incertezza temporale**
- **D. Incertezza spaziale**
- **E. Incertezza algoritmica**
- **F. Incertezza dovuta alla copertura**
- **G. Incertezza di classificazione**

Sintesi misurata (dettaglio per tipo nel §3; gli stati sono quelli ammessi dal §14):

| Tipo | Dove nasce nel sistema | Cosa e' quantificato oggi (misurato) | Cosa non e' quantificato | Stato §14 |
| :--- | :--- | :--- | :--- | :--- |
| **A** osservativa | QC 19 sorgenti, affidabilita' dato, `domain_mask`, verifica nowcast vs SRI | 19 sorgenti / 265 controlli QC (240 PASS, 15 INFO, 9 WARN, 0 FAIL, 1 N/A); affidabilita' 3 OTTIMA / 7 BUONA / 9 LIMITATA; copertura radar valida 0,458969 (690.646 / 1.504.776 px); verifica 49 casi / 9.244.031 px | errore di misura/calibrazione degli strumenti, Z-R, attenuazione, intervalli di confidenza sulle osservazioni | PARZIALMENTE IMPLEMENTATO |
| **B** del modello | 2 modelli puntuali + modulo Ensemble client 7 modelli / 18 var; verifica nowcast vs persistenza | 306 punti x 2 modelli x 72 h; 52 parametri orari; `precipitation_probability` 44.064/44.064 non nulli; accordo weathercode 33,23% orario (7.321/22.032) e 20,15% giornaliero (185/918); verifica nowcast delta CSI medio +0,020985; reliability live 1.059 casi / 6 giorni | ensemble NWP su griglia (solo API puntuale on-demand, 0 payload nel repo); membri/copertura API non persistiti; probabilita' calibrate; skill per variabile del modello puntuale | PARZIALMENTE IMPLEMENTATO |
| **C** temporale | lead nowcast, ri-ancoraggio, troncamento, reliability per orizzonte, freshness | 18 lead (5..90 min), lead ufficiali 15/30/60; ri-ancoraggio oltre 30 min (12 lead 35..90 ri-ancorati); troncamento a 90 min (rimossi 120/150/180); `low_reliability_over_min` 90; 6 orizzonti backtest; verifica operativa 15/30/60 (+90 null) | intervalli temporali di arrivo (percentili dell'ora), errore per lead del forecast puntuale, incertezza del timestamp osservativo oltre eta'/freshness | PARZIALMENTE IMPLEMENTATO |
| **D** spaziale | perturbazione del moto ensemble, FSS/BSS per scala, cono del tracking, griglia nowcast | blocco moto 100 km; FSS 15 km; griglia pubblicata 1183x1272 a 1500 m (EPSG:3857), copertura valida 0,458969; cono: minimo 6 km, base 15 km, crescita 1 km/min, banda 0,50/0,75/0,90 | mappe spaziali di dispersione/percentili da ensemble NWP; probabilita' spaziale per punto; lunghezza di correlazione degli errori; incertezza spaziale del puntuale | PARZIALMENTE IMPLEMENTATO |
| **E** algoritmica | ensemble 20 membri (moto + rumore di banda), approssimazioni dichiarate, `probability_calibrated=false`, backtest archiviati | metodo `motion_perturbation+nonparametric_band_noise`; 20 membri; rumore attivo (6 bande, guadagni misurati); `motion_inflation` 1,5; `deformation_fraction` 0,0; integrazione `single`; 10 file di esperimenti in `audit/ensemble_*.json`; limite "NON calibrata in produzione" nel payload | calibrazione prospettica della configurazione di produzione (1,5/0,0); bilancio d'errore separabile dell'algoritmo; skill fuori campione del cono di tracking | IMPLEMENTATO MA NON VALIDATO |
| **F** copertura | `domain_mask`, maschera tratteggiata, `null_reason`, componente copertura dell'affidabilita', copertura parametri puntuali | copertura radar 0,458969; `null_reason`: 130 in `nowcast.json`, 14 in `nowcast_reliability_live.json`, 4 in `radar/latest.json`, 1 in `convective_structures.json`, 0 nei punti; 52 parametri orari (n. nulli 1,923% best_match, 63,739% ecmwf_ifs); 4 parametri opzionali 306/306 | probabilita' che un punto fuori copertura sia asciutto; copertura dei modelli come incertezza areale; perdita di informazione quantitativa per copertura parziale | PARZIALMENTE IMPLEMENTATO |
| **G** classificazione | accordo weathercode fra modelli, classi di rischio/affidabilita', tassonomia/SOI/MESH sperimentali | accordo weathercode 33,23% / 20,15%; palette rischio 6 colori (classi L1..L5 + Lieve) vs affidabilita' 5 livelli; `probability_calibrated=false` sul cono | probabilita' di classe calibrate; matrice di confusione/accuratezza su etichette verificate; probabilita' della fase pioggia/neve | PARZIALMENTE IMPLEMENTATO |

Nessun tipo e' "COMPLETATO E VERIFICATO" come rappresentazione **completa**: il §9 chiede
infatti anche mappe di incertezza, percentili e intervalli che oggi mancano
(`docs/UNCERTAINTY_VISUALIZATION.md`). Cio' che e' verificato e' l'**inventario misurato**
e cio' che esiste (payload, etichette, verifica).

---

## 3. Schede dei sette tipi (dove nasce, cosa e' quantificato, cosa no)

### A. Incertezza osservativa

**Dove nasce.**
- Controllo qualita' centralizzato: `docs/DATA_SOURCE_STATUS.json` (schema
  `meteorisk.data_quality_status/1`), 19 sorgenti, **265 controlli**: 240 PASS, 15 INFO,
  9 WARN, 0 FAIL, 1 N/A; stato sorgenti: 14 OK, 3 DEGRADED, 2 REFERENCE, 0 STALE/INVALID/
  MISSING/NOT_COLLECTED.
- Indicatore di affidabilita' del dato: `docs/DATA_RELIABILITY_STATUS.json` (schema
  `meteorisk.data_reliability_status/1`), 19 sorgenti classificate **3 OTTIMA, 7 BUONA,
  9 LIMITATA, 0 INSUFFICIENTE, 0 NON DISPONIBILE**; `not_probability=true`,
  `not_hazard=true`, palette dedicata.
- Copertura del dato radar: `data/radar/nowcast.json -> domain_mask`:
  `valid_fraction = 0,458969`, `valid_pixels = 690.646`, `total_pixels = 1.504.776`,
  `over_budget = false`, `source = latest_sri_valid_mask`.
- Verifica del nowcast contro l'osservazione SRI: blocco `verification` di `nowcast.json`
  (49 casi, 49 con pioggia, 9.244.031 pixel di pioggia).

**Cosa e' quantificato.** Freschezza/completezza/copertura/integrita'/coerenza/continuita'/
elaborazione/qualita' sorgente/coerenza temporale come componenti dell'affidabilita' del
dato; copertura radar pixel-level; POD/FAR/CSI/bias della verifica nowcast (sotto).

**Cosa non e' quantificato.** Errore di misura degli strumenti (radar, satellite,
centraline), calibrazione Z-R, attenuazione, incertezza della stima di pioggia radar,
intervalli di confidenza sulle osservazioni. L'affidabilita' del dato e' una proprieta'
tecnica del dato pubblicato, **non** un intervallo di errore sull'osservazione.

**Stato: PARZIALMENTE IMPLEMENTATO.** Il QC e l'indicatore esistono e sono verificati;
manca l'errore osservativo vero e la loro esposizione nel client (gap U10).

### B. Incertezza del modello

**Dove nasce.**
- Dataset puntuale `data/latest/meteorisk-points.json` (schema v4, 306 punti):
  modelli `best_match` e `ecmwf_ifs`, `forecast_days` 3, 72 ore orarie; 52 parametri
  orari per modello (6 giornalieri); celle orarie per modello 1.145.664, nulle
  22.032 (1,923%) per `best_match` e 730.230 (63,739%) per `ecmwf_ifs`.
  `precipitation_probability`: **44.064/44.064** celle non nulle (0..100), presente in
  entrambi i modelli. 4 parametri opzionali (`visibility`, `cloud_cover`,
  `snowfall_water_equivalent`, `total_column_integrated_water_vapour`) 306/306.
- Modulo **Ensemble** lato client (`mri-light-1.3.2.27.html` L45702-47095): 7 modelli
  (`ecmwf_ifs025`, `ecmwf_aifs025`, `icon_eu_eps`, `icon_global_eps`, `ncep_gefs025`,
  `ncep_gefs05`, `ukmo_global_ensemble_20km`), 18 variabili (14 dirette + 4 derivate),
  endpoint `https://ensemble-api.open-meteo.com/v1/ensemble`, fetch **on-demand**
  (accordion chiuso di default), nessun payload ensemble salvato nel repo
  (`ensemble_payload_files_in_repo = []`).
- Verifica del nowcast contro persistenza e verifica operativa (sotto).
- Accordo fra modelli: `docs/MODEL_COMPARISON.json`, weathercode `best_match` vs
  `ecmwf_ifs`: accordo esatto **33,23%** orario (7.321/22.032) e **20,15%** giornaliero
  (185/918).

**Cosa e' quantificato.** La probabilita' di precipitazione oraria fornita dai modelli
puntuali (44.064/44.064 celle); lo scarto fra modelli sul weathercode; la verifica del
nowcast deterministico; la reliability del nowcast per orizzonte; il modulo ensemble a
punto mostra media, min/max, fascia p25-p75 e spaghetti plot (nessuna mediana/p10/p90/
spread numerico).

**Cosa non e' quantificato.** Ensemble NWP su griglia/mappa (nessun dato nel repo;
nessuna copertura persistente di membri/variabili); probabilita' calibrate; skill per
variabile/lead del modello puntuale. **Nessuna** probabilita' di ensemble viene
presentata come calibrata.

**Stato: PARZIALMENTE IMPLEMENTATO.**

### C. Incertezza temporale

**Dove nasce.**
- Convenzione dei lead: `lead_origin = source_slot`; `leads_total = 18` (5..90 min passo
  5), `official_leads = [15, 30, 60]`; `gap_minutes = []` (0 buchi nel payload live);
  `frames_used = 6`.
- Ri-ancoraggio (`reanchor`): `window_min = 30`, lead standard 5..30, lead ri-ancorati
  **35..90 (12 lead)**; regola: oltre +30 min il campo mostrato e' l'aggiornamento
  dell'osservazione piu' recente, non una previsione a 60/90 min (dichiarato).
- Troncamento (`truncation`): `max_lead_min = 90`, rimossi `[120, 150, 180]`, motivo
  rapporto d'aspetto delle strutture (`1,65x` a +120 vs `1,09x` a +90).
- Affidabilita' per orizzonte: `reliability_by_lead` (6 orizzonti 30..180) e
  `low_reliability_over_min = 90`; blocco `reliability` presente in `leads` solo per
  30/60/90; verifica operativa per lead 15/30/60; il +90 non e' misurato dalla verifica
  operativa (`lead_not_in_official_verification_leads`).
- Freschezza/eta' da `domain_mask.slot`, `generated_at`, `source_slot`, `freshness`,
  `age_min`; banner staleness nel client.

**Cosa e' quantificato.** Lead, ri-ancoraggio, troncamento, CSI/FSS per orizzonte
(backtest) e POD/FAR/CSI/bias per lead (verifica operativa); eta' del dato.

**Cosa non e' quantificato.** Intervalli temporali (es. percentili dell'ora di arrivo),
incertezza temporale del forecast puntuale per lead, incertezza del timestamp oltre
eta'/freshness.

**Stato: PARZIALMENTE IMPLEMENTATO.**

### D. Incertezza spaziale

**Dove nasce.**
- Ensemble nowcast: perturbazione del moto per blocchi da `100 km`, `motion_inflation`
  1,5, `deformation_fraction` 0,0 (spenta), integrazione `single`, cap 60 m/s; instabilita'
  misurata nel live: fattore 1,0, coerenza 0,942192, velocita' mediana 22,103 km/h.
- Verifica a scala: FSS a 15 km; BSS dichiarato a 20 km per il convettivo
  (`docs/NOWCAST_ENSEMBLE_CONFERMA.md`).
- Cono del tracking (`scripts/radar_engine/forecast.py` L82, L93, L98, L99, L134):
  orizzonte 120 min, passi 30, semiasse minimo 6 km, base 15 km, crescita 1 km/min,
  rapporto trasverso 0,6, bande 0,50/0,75/0,90.
- Griglia pubblicata: `1183 x 1272` a `1500 m`, EPSG:3857; copertura valida 45,9%.

**Cosa e' quantificato.** Larghezza del blocco di errore del moto; FSS/FSS-side;
dimensione del cono; copertura pixel; spread aggregato per lead (`spread_max_mmh`
0,0340-0,1311 mm/h nel payload live, `spread_mean_mmh` 0,0 in tutti i lead: fotografia
notturna senza pioggia significativa).

**Cosa non e' quantificato.** Mappe spaziali di dispersione o percentili da ensemble NWP;
probabilita' spaziale per singolo punto; lunghezza di correlazione degli errori;
incertezza spaziale del dataset puntuale (306 punti non sono una griglia).

**Stato: PARZIALMENTE IMPLEMENTATO.**

### E. Incertezza algoritmica

**Dove nasce.**
- `scripts/radar_engine/nowcast_ensemble.py`: `METHOD = "motion_perturbation+nonparametric_band_noise"`
  (L101), `MEMBERS = 20` (L105), `MOTION_PARALLEL_MS = 10.88`, `MOTION_PERPENDICULAR_MS = 5.76`
  (L106-107), `THRESHOLDS_MMH = (0.5, 2, 5, 10, 20)` (L111), `QUANTILES = (10, 50, 90)`
  (L112), `PROB_DECIMALS = 2` (L113), `MOTION_BLOCK_KM = 100` (L130),
  `MAX_PERTURBATION_MS = 60` (L133), `PROB_IMAGE_SMOOTH_PX = 1.5` (L172).
- `scripts/radar_engine/config.py` L969-1010: `enabled=true`, `members=20`,
  `deformation_fraction=0.0` (L978), `motion_inflation=1.5` (L979),
  `occurrence_scale=2.0` (L985), `tail_factor=1.8` (L1000), `tail_dispersion=0.0`
  (L1005), `noise_method="nonparametric"` (L1007).
- Limiti dichiarati nel modulo (L206-207) e ripetuti nel payload: "Probabilita' =
  frequenza di ensemble, NON calibrata in produzione"; nessuna perturbazione
  dell'ambiente (CAPE, shear); nessun membro NWP; membri non indipendenti.
- `scripts/radar_engine/nwp_motion.py` L1593: `"probability_calibrated": False`
  (e `forecast.py` L139 `_PROBABILITY_NULL_REASON =
  "bands_from_historical_tracker_radial_errors_not_observations"`).
- Evidenze sperimentali archiviate in `audit/ensemble_*.json` (**10 file**):
  `ensemble_advection_ab.json`, `ensemble_confirm_v4.json`, `ensemble_dev_v4.json`,
  `ensemble_grid_high.json`, `ensemble_grid_occ2.json`, `ensemble_grid_sigma.json`,
  `ensemble_grid_tail.json`, `ensemble_integration_ab.json`,
  `ensemble_mass_check.json`, `ensemble_visual_ab.json`.

**Cosa dicono i documenti archiviati (letti, non rieseguiti; configurazioni diverse).**
- `docs/NOWCAST_ENSEMBLE_ESITO.md`: criteri dichiarati prima -> BSS per giornata PASS,
  **Reliability ±10% NON PASSA** su tutte le soglie (delta 0,46-0,59), **CRPS meglio
  della climatologia NON PASSA**, BSS pooled negativo a tutti i lead a 0,5 mm/h
  (-0,136 / -0,447 / -0,703 a +15/+30/+60). A/B 1.3.0.91 con rumore di banda attivo
  (2 casi, 2 giornate): BSS peggiora leggermente quasi ovunque, CRPS 0,5296 -> 0,5075,
  RMSE 2,9758 -> 2,5881, spread 1,3536 -> 0,9792, rapporto RMSE/spread 2,1985 -> 2,6432
  (ensemble ancora sotto-disperso).
- `docs/NOWCAST_ENSEMBLE_CONFERMA.md`: conferma su 12 giornate pre-dichiarate con
  `motion 3.00`, `noise 1.00`, `occ 2.00`, `sigma 0.30`, 20 membri: BSS 0,5 mm/h
  0,532 / 0,465 / 0,319 a +15/+30/+60; 2 mm/h 0,475 / 0,395 / 0,251; 5 mm/h 0,287 / 0,186 /
  0,121. A 1 km il regime convettivo ha BSS negativo (-0,340 / -0,702 / -1,258); a celle
  20 km il verdetto e' **PASSA** (BSS convettivo 0,335 / 0,261 / 0,127; reliability
  delta 0,090 / 0,066 / 0,078; CRPS meglio della climatologia). Sul set di sviluppo i
  criteri NON passavano (convettivo) e la `occurrence_scale=2.0` e' stata scelta dopo
  aver visto il set di conferma (dichiarato).
- **Attenzione:** la configurazione di produzione misura oggi `motion_inflation=1.5`,
  `deformation_fraction=0.0`, rumore attivo: nessuno dei due documenti certifica
  esattamente questa configurazione in modo prospettico. Per questo il payload dichiara
  **NON calibrata in produzione** e lo stato resta **IMPLEMENTATO MA NON VALIDATO**.

**Cosa non e' quantificato.** Calibrazione prospettica della configurazione corrente;
bilancio d'errore separabile dell'algoritmo (matching, decay, orografia, optical flow);
skill fuori campione del cono di tracking.

**Stato: IMPLEMENTATO MA NON VALIDATO.**

### F. Incertezza dovuta alla copertura

**Dove nasce.**
- `domain_mask` in `nowcast.json` (sopra) e maschera `nowcast_coverage_mask.png`
  (4 occorrenze nel client; legenda "tratteggio = fuori copertura radar ... fuori il
  dato non esiste, non e' sereno").
- `null_reason` in tutti i payload: conteggi misurati (sui file selezionati):
  `nowcast.json` **130**, `nowcast_reliability_live.json` **14**, `radar/latest.json` **4**,
  `convective_structures.json` **1**, `nowcast_reliability.json` **0**, `tracks.json` **0**,
  `storm_tracks.json` **0**, `meteorisk-points.json` **0**, `hourly_extended.json` **0**,
  `simple_hourly.json` **0**, `weekly.json` **0**; totale **149**.
- Affidabilita' del dato: componente copertura (5 livelli); copertura del dataset
  puntuale (306 punti; `ecmwf_ifs` 63,739% celle nulle; 4 parametri opzionali 306/306).
- Blocchi di incertezza presenti in `nowcast.json` (16/16 elencati nell'audit).

**Cosa e' quantificato.** Frazione di dominio radar valida (45,9%), maschera, flag di
assenza (`null_reason`), livello di affidabilita' per sorgente, celle nulle per modello.

**Cosa non e' quantificato.** Probabilita' che un punto fuori copertura sia asciutto;
copertura dei modelli come incertezza areale; perdita d'informazione quantitativa per
copertura parziale.

**Stato: PARZIALMENTE IMPLEMENTATO.**

### G. Incertezza di classificazione

**Dove nasce.**
- Confronto fra modelli sul `weathercode`: accordo esatto 33,23% orario (7.321/22.032) e
  20,15% giornaliero (185/918) (`docs/MODEL_COMPARISON.json`).
- Classi discrete: rischio 6 colori (`RISK_BAND_COLORS` L41799: `#22c55e`, `#a3e635`,
  `#eab308`, `#f97316`, `#ef4444`, `#a855f7`; profilo `getRiskProfile` L41407-41434);
  affidabilita' del dato 5 livelli.
- Tassonomia/SOI/MESH: `docs/SOI_MESH_AUDIT.json`, `docs/SOI_CALIBRATION.md`,
  `docs/MESH_VALIDATION.md` (MESH proxy sperimentale, non misura diretta);
  `convective_structures.json` live: 0 strutture al momento della fotografia.
- `probability_calibrated=false` sul cono; `rotation_measurable=false` (non e'
  classificazione di rotazione, ma la limitazione e' dichiarata).

**Cosa e' quantificato.** Accordo/disaccordo fra modelli sul weathercode; numero di
classi/colori; livelli di affidabilita'; dichiarazioni di sperimentalita'.

**Cosa non e' quantificato.** Probabilita' di classe calibrate, matrice di confusione /
accuratezza su etichette verificate, probabilita' della fase pioggia/neve.

**Stato: PARZIALMENTE IMPLEMENTATO.**

---

## 4. Ensemble (disciplinare §9.2)

### 4.1 Nowcast probabilistico a 20 membri (vivo)

- **Metodo:** `motion_perturbation+nonparametric_band_noise` (L101), 20 membri,
  disegno stratificato deterministico (nessun campionamento casuale); rumore di banda
  attivo: 6 bande, guadagni `measured_rho_6_anchors`, supporto echo, rinormalizzazione
  del supporto, `tail_dispersion = 0.0`, `post_transform_applied=false`;
  perturbazione del moto: ±10,88 m/s paralleli e ±5,76 m/s perpendicolari (STEPS/BPS,
  citati), blocchi 100 km, `deformation_fraction=0.0`, `motion_inflation=1.5`,
  integrazione `single`, instabilita' calcolata (fattore 1,0; coerenza 0,942192;
  velocita' mediana 22,103 km/h).
- **Output pubblicato:** 18 lead (5..90 min, passo 5) x 5 soglie (0,5 / 2 / 5 / 10 / 20 mm/h)
  = **90 WebP** di probabilita', **90/90 presenti su disco**; legenda a 101 voci
  (0..1 passo 0,01), tacche 0/0,25/0,5/0,75/1; soglia primaria 0,5 mm/h; smoothing
  immagine 1,5 px (il dato JSON resta non smussato); quantili p10/p50/p90 per lead
  (`stats.quantiles`), `spread_mean_mmh`, `spread_max_mmh`; `prob_decimals=2`.
- **Cosa e' mostrato dal client:** vista "Frequenza ensemble (20 membri)" con toggle
  manuale (default intensita'), 5 soglie, immagini a ogni lead, legenda 0-100% con le
  diciture: "frequenza dell'ensemble (20 membri) ... incertezza del moto, non probabilita'
  fisica calibrata" (`mri-light-1.3.2.27.html` L3681, L3684, L3719, L3726-3733, L14110,
  L14229, L35075; 15 occorrenze della frase "non probabilita' fisica calibrata" e 37 di
  "frequenza ensemble" sul totale).
- **Cosa NON e' mostrato:** spread e percentili p10/p50/p90 (0 occorrenze di
  `spread_mean_mmh`, `spread_max_mmh`, `quantiles`, `stats.prob` nel client): le 90
  immagini sono solo di probabilita'. Manca una mappa di dispersione o di intervallo.
- **Stato della calibrazione:** frequenza di ensemble, **non** probabilita' calibrata in
  produzione (dichiarato nel payload e nel modulo). Evidenze archiviate nel §3.E.
- **Costo misurato dal motore nel payload:** `ensemble.cost_seconds.total = 1281.906` s
  (valore riportato dal payload, non ri-temporizzato in questo audit).

### 4.2 Ensemble puntuale lato client

- **7 modelli:** ECMWF IFS ENS 0.25° (giorni 3/7/15), ECMWF AIFS 0.25° (3/7/15),
  ICON-EU-EPS (1/3/5), ICON-EPS globale (3/5/7), GEFS 0.25° (3/7/10), GEFS 0.5° (7/15/35),
  MOGREPS-G 20 km (3/5/7) (`const ENS_MODELS`, L45702-45710). 7 run operative
  deterministiche mappate (`ENS_DET_MODELS`, L45747-45755). ARPEGE non e' disponibile
  come ensemble su Open-Meteo (commento L45700-45701).
- **18 variabili** (`ENS_VARS`, L45770-45795): 14 dirette + 4 derivate
  (`freezing_level`, `theta_e_850`, `cum_precipitation`, `t850_t500_precip`);
  16 grafici `spaghetti`, 1 `bars` (`snowfall`), 1 `composite`.
  Whitelist per modello (numero variabili): `ecmwf_ifs025` 18, `ecmwf_aifs025` 15,
  `icon_eu_eps` 8, `icon_global_eps` 6, `ncep_gefs025` 9, `ncep_gefs05` 18,
  `ukmo_global_ensemble_20km` 8 (L45726-45734).
- **Statistiche calcolate:** media (serie API), min, max, p25, p75 (`ensStatsFrom`
  L46292-46316 -> chiavi `min, max, p25, p75`); fascia 25-75% disegnata (L46869 e segg.);
  tooltip con media, min/max, fascia 25-75%, run operativa; grafico `bars` con
  percentuale di membri sopra soglia **0,1** (`ENS_RAIN_THRESHOLD_MM`, L45805; solo
  `snowfall`). **Mancano** mediana, p10, p90, spread numerico (verificato: 0 occorrenze
  nella funzione statistiche).
- **Membri:** rilevati dinamicamente da `<var>_memberNN` (nessun numero hardcoded,
  `ensNormalize` L46188-46289); il conteggio dipende dalla risposta dell'API e non e'
  salvato nel repo. Il modulo non contiene alcuna parola "calibrat" (0 occorrenze nel
  blocco ensemble) e non dichiara probabilita' calibrate; le 3 occorrenze di
  "probabilit" sono la probabilita' di superamento delle barre / asse destro.
- **Dati nel repo:** nessun payload ensemble (0 file `*ensemble*` in `data/`); fetch
  on-demand, accordion chiuso (`aria-expanded="false"`, body `hidden`).

### 4.3 Ensemble del tracking (cono)

- `scripts/radar_engine/nwp_motion.py`: `N_MEMBERS = 200` (L112), `MEMBERS_PUBLISHED = 24`
  (L119), offset 30/60/90/120 min (L113), 5 ipotesi (`observed`, `nwp_mean_0_6`,
  `nwp_500`, `nwp_700`, `bunkers_rm`, L199-200), `ENSEMBLE_METHOD =
  "mixture_hypotheses_members24"`, spread a 60/120 min, `probability_calibrated=False`
  (L1593).
- Nel client: densita' di **24 traiettorie simulate** etichettata "non calibrata"
  (etichetta presente); `ensemble_members` 15 occorrenze. Live: 0 strutture (fotografia).
- Regola: il fascio di traiettorie e' **incertezza di posizione** del cono, non una
  probabilita' calibrata ne' una previsione completa dell'evoluzione temporalesca.

---

## 5. Verifica e affidabilita' del nowcast (misure disponibili)

Tutti i valori vengono da `data/radar/nowcast.json` (`reliability_by_lead`,
`verification`, `bias_by_lead`), `data/radar/nowcast_reliability.json`,
`data/radar/nowcast_reliability_live.json`.

### 5.1 Backtest statico per orizzonte (`reliability_by_lead`)

- `measured_on = 2026-11-25`, **12 giornate x 2 ancore = 24 casi**, soglie CSI
  0,5/2/5 mm/h, FSS a 15 km; `loses_to_persistence_from_min = null`.
- Orizzonti (casi 24 ciascuno; nowcast CSI / persistenza CSI / delta / nowcast FSS /
  persistenza FSS / delta FSS / livello):
  +30: 0,5522 / 0,4583 / +0,0939 / 0,7146 / 0,6293 / +0,0853 / media;
  +60: 0,4228 / 0,3435 / +0,0793 / 0,5107 / 0,4300 / +0,0807 / media;
  +90: 0,3513 / 0,2852 / +0,0660 / 0,3958 / 0,3468 / +0,0490 / media;
  +120: 0,3008 / 0,2413 / +0,0594 / 0,3199 / 0,2876 / +0,0322 / **bassa**;
  +150: 0,2533 / 0,1971 / +0,0562 / 0,2660 / 0,2284 / +0,0377 / **bassa**;
  +180: 0,2269 / 0,1736 / +0,0533 / 0,2229 / 0,1931 / +0,0298 / **bassa**.
  Nel JSON attuale tutti i delta CSI e FSS sono positivi; il livello "bassa" parte da
  +120, mentre `low_reliability_over_min = 90` (il payload mostra "affidabilita' bassa"
  oltre 90 min). Il blocco `reliability` e' agganciato ai lead 30/60/90.
- **Disallineamento misurato:** `docs/NOWCAST_RELIABILITY.md` (righe 11-20) riporta
  valori vecchi (CSI +30 = 0,518, FSS favorevole alla persistenza, "NO" a +150/+180),
  diversi dal JSON corrente (CSI +30 = 0,5522, delta FSS positivi). `stale_doc_detected =
  true`: il documento non e' stato rigenerato ed e' una fonte da non usare al posto del
  JSON.

### 5.2 Verifica operativa (`nowcast_reliability_live.json`)

- `generated_at = 2026-12-30T02:57:55Z`, `measured_on = 2026-12-28`, **1.059 casi /
  6 giorni**, variante `no_orog`, retention 7 giorni; 21.174 righe (10.545 primarie,
  9.435 verificate, 1.110 non informative, 84 non verificabili).
- Lead ufficiali 15/30/60, soglie 0,5/2/5: **9 celle** pod/far/csi/bias + CSI
  persistenza. Esempi a 0,5 mm/h: +15 POD 0,7621 / FAR 0,2393 / CSI 0,6147 / bias 1,0018
  (persistenza CSI 0,5366); +30 CSI 0,4658 (persistenza 0,4080); +60 CSI 0,3111
  (persistenza 0,2875). +90: non misurato (`lead_not_in_official_verification_leads`),
  rimanda al backtest statico.
- 7 limiti dichiarati (pixel non indipendenti, finestra mobile, no climatologia, ecc.).
- Il client mostra questo pannello in Fonti & Metodologie (lazy, `nowcast_reliability_live.json`
  L52215-52369) con tabella POD/FAR/CSI/bias/CSI persistenza/casi e il +90 dichiarato
  non misurato; la legenda del nowcast usa i CSI 30/60/90 del backtest con disclaimer
  "La frequenza ensemble (vista manuale) non e' una probabilita' fisica calibrata"
  (L35048-35077).

### 5.3 Verifica del nowcast deterministico (`verification`) e bias

- 49 casi (49 con pioggia), 9.244.031 pixel di pioggia, finestra 2026-11-22T06:25Z ->
  2026-11-24T06:25Z; 9 celle lead x soglia; nowcast CSI migliore della persistenza in
  **8/9** celle; decision rule: CSI medio 0,499421 vs persistenza 0,478436, delta
  **+0,020985**; `beats_persistence = true`; `publish_scores = true`; regole di
  pubblicazione (min 5 casi per la decisione, 20 per i punteggi, 10.000 pixel di pioggia).
- `bias_by_lead` (soglia 5 mm/h, limite 1,2): +15 1,1254, +30 1,1341, +60 1,1085;
  `warning = false`.
- Attenzione: e' una contingenza pooled sui pixel (non indipendenti), non una
  climatologia.

---

## 6. Regole di visualizzazione (disciplinare §9.3, §9.4, §9.5 e §15)

Le regole seguenti valgono per ogni futura rappresentazione e sono il criterio con cui
l'audit misura i gap (U1-U10). Sono obbligatorie, non stilistiche.

**R1 - Incertezza ≠ probabilita' calibrata.** Una frequenza di ensemble va chiamata
"frequenza dell'ensemble (N membri)" e accompagnata dalla dichiarazione "non probabilita'
fisica calibrata" finche' non esiste una verifica prospettica (Brier/reliability/CRPS)
della configurazione di produzione. Nel nowcast oggi la dichiarazione c'e' (payload +
15 occorrenze nel client); nel modulo ensemble puntuale non c'e' alcuna probabilita'
calibrata (0 occorrenze di "calibrat"). Mai rimuovere la dicitura senza la misura.

**R2 - Incertezza ≠ pericolo ≠ intensita' ≠ affidabilita' del dato.** Non usare colori o
parole che possano essere letti come "pericolo" (verde-giallo-rosso) o come "intensita'".
Le palette sono tre e separate: intensita' (legenda SRI), pericolo/rischio
(`RISK_BAND_COLORS`), affidabilita' del dato (blu-viola-grigio, mai verde).

**R3 - Palette dedicata all'incertezza.** Misura attuale: la palette di probabilita'
nowcast (`PROB_PALETTE`, 7 stop, 4 settori di tinta: blu, verde, giallo, rosso) ha
distanza RGB minima **27,22** dalla legenda intensita' (3/7 stop < 60) e **20,25** dalla
palette di rischio (3/7 stop < 60): **non** soddisfa il §9.3 ("Non utilizzare colori che
confondano incertezza e intensita' del fenomeno"). Va sostituita con una palette
sequenziale dedicata (es. viola/ciano a bassa saturazione, con pattern per
l'accessibilita'), mantenendo la legenda numerica 0-100%.

**R4 - Nessuna probabilita' inventata.** Se un campo non e' disponibile si pubblica
`null_reason` e lo si mostra come "n.d."/motivo; non si sostituisce con 0 o con una
stima. Il nowcast dichiara 130 `null_reason`; il client li usa (es. "frequenza ensemble
non disponibile ... (motivo)").

**R5 - Accordo fra modelli ≠ affidabilita'.** L'accordo (es. weathercode 33,23%) e' una
misura di concordanza, non una probabilita' ne' un punteggio di affidabilita' (§9.4).
Mostrarlo come "accordo fra modelli a questa ora", mai come "affidabilita' 90%".

**R6 - Copertura insufficiente visibile e distinta.** Fuori copertura radar = dato
assente, non "sereno": si usa il tratteggio/maschera (`nowcast_coverage_mask.png`), e
una futura mappa di incertezza deve mostrare esplicitamente le aree a copertura
insufficiente (pattern, non un colore di intensita').

**R7 - Ensemble completo quando disponibile.** Per un ensemble mostrare, se disponibili:
numero membri, media, mediana, dispersione (spread), percentili (p10/p90), intervalli
(p25-p75); probabilità calibrate solo se esistono. Oggi: nowcast live ha 20 membri,
p10/p50/p90 e spread nel JSON ma il client non li mostra (U6); ensemble puntuale ha
media/min/max/p25-p75 ma non mediana/p10/p90/spread (U4).

**R8 - Previsioni locali.** Per una localita' mostrare scenario centrale, variabilita'
dei modelli, accordo, dispersione ed evoluzione temporale; non trasformare l'accordo in
un punteggio di affidabilita' (§9.4).

**R9 - Nowcasting.** Distinguere quattro incertezze: posizione, velocita', evoluzione,
intensita' (§9.5). Oggi sono parzialmente coperte: posizione/velocita' dalla
perturbazione del moto e dal cono (semiax, spread); evoluzione dal troncamento a +90 e
dal ri-ancoraggio oltre +30; intensita' dalla perturbazione di occorrenza/intensita' e
dallo spread. Devono essere etichettate separatamente, non fuse in un solo numero.

**R10 - Accessibilita'.** Non affidare l'informazione al solo colore: legenda numerica,
pattern/tratteggio, etichette testuali e tooltip; il colore non e' l'unico canale.

**R11 - Affidabilita' del dato separata.** Usare i 5 livelli e la palette dedicata
(già definita in `docs/DATA_RELIABILITY_STATUS.json`), con stato, ultima osservazione,
fonte, limitazioni e motivazione; mai verde, mai riusata per pericolo/rischio.

**R12 - Coerenza dei documenti.** Un documento che contraddice il JSON di riferimento
(come `docs/NOWCAST_RELIABILITY.md`) e' un difetto: va rigenerato o marcato obsoleto
(gap U7).

---

## 7. Cosa e' visibile oggi nel client (mappatura)

| Elemento | Payload / dati | UI oggi | Tipo | Note |
| :--- | :--- | :--- | :--- | :--- |
| Nowcast probabilita' ensemble | `nowcast.json -> ensemble` (20 membri, 5 soglie x 18 lead, 90 WebP) | toggle "Frequenza ensemble", 5 soglie, legenda 0-100%, diciture non calibrata (L3681-3733) | B/D/E | palette da separare (U3); spread/percentili non mostrati (U6) |
| Nowcast deterministico e lead | `leads[]`, `reanchor`, `truncation`, `low_reliability_over_min` | player 18 lead, note ri-ancoraggio, "affidabilita' bassa" oltre 90 | C | lead ufficiali 15/30/60 |
| Reliability per orizzonte | `reliability_by_lead` | frase legenda con CSI 30/60/90 + disclaimer ensemble | B/C | fonte JSON aggiornata; doc MD stantio (U7) |
| Verifica operativa | `nowcast_reliability_live.json` | pannello Fonti: tabella 3 lead x 3 soglie, +90 non misurato, limiti | A/B | lazy load |
| Copertura radar | `domain_mask`, `nowcast_coverage_mask.png` | tratteggio "fuori copertura radar" | F | 45,9% valido |
| Ensemble puntuale | API Open-Meteo on-demand (7 modelli, 18 var) | accordion con spaghetti, fascia p25-p75, tooltip min/max/media, barre solo neve | B | nessun dato salvato; mancano mediana/p10/p90/spread (U4); nessun "calibrat" |
| Tracking / cono | `nwp_motion` (200->24), `ensemble_members`, `ensemble_spread_km` | densita' 24 traiettorie "non calibrata" | D/E | `probability_calibrated=false` |
| Affidabilita' del dato | `docs/DATA_RELIABILITY_STATUS.json` | **assente** (0 occorrenze `DATA_RELIABILITY` nel client) | A/F | gap U10; `docs/` non e' servito da Pages |
| Mappe di dispersione/incertezza | **assenti** | **assenti** | B/D | gap U1/U8 |
| Palette incertezza dedicata | **assente** | palette probabilita' multihue sovrapposta | - | gap U3 |

---

## 8. Gap misurati (U1-U10)

Dettaglio completo (evidenza + proposta) in `docs/UNCERTAINTY_AUDIT.json -> gaps`.

| ID | Titolo | Evidenza chiave | Stato |
| :--- | :--- | :--- | :--- |
| U1 | Nessun ensemble NWP su griglia / mappa di incertezza | 0 payload ensemble nel repo; modulo solo puntuale (7 modelli, 18 var, on-demand) | NON IMPLEMENTATO |
| U2 | Tipi B-G non esposti come campi/etichette dedicati | 17 occorrenze "incertezza del moto"; 130 `null_reason` in nowcast.json; 0 occorrenze DATA_RELIABILITY nel client | PARZIALMENTE IMPLEMENTATO |
| U3 | Palette probabilita' nowcast sovrapposta a intensita' e rischio | distanza minima 27,22 vs intensita' (3/7 stop <60); 20,25 vs rischio (3/7 stop <60); affidabilita' distinta (108,04) | PARZIALMENTE IMPLEMENTATO |
| U4 | Ensemble puntuale: statistiche incomplete e dati non archiviati | stats `min,max,p25,p75` (no mediana/p10/p90/spread); barre solo `snowfall` >0,1; 0 "calibrat"; 0 payload | PARZIALMENTE IMPLEMENTATO |
| U5 | Probabilita' nowcast: frequenza a 20 membri non calibrata in produzione | `limits` dichiara NON calibrata; 15 occorrenze etichetta; configurazione 1,5/0,0 non certificata prospetticamente | IMPLEMENTATO MA NON VALIDATO |
| U6 | Spread e percentili nowcast non mostrati nel client | p10/p50/p90 e spread nel JSON; 0 occorrenze di spread/quantiles/stats.prob nel client; 90 WebP solo probabilita' | NON IMPLEMENTATO |
| U7 | Reliability: campioni piccoli, +90 non operativo, doc MD disallineato | 24 casi/12 gg; 1.059/6 gg retention 7; +90 null; doc MD stale (0,518 vs 0,5522) | PARZIALMENTE IMPLEMENTATO |
| U8 | Incertezza temporale/spaziale senza intervalli quantitativi | lead 18, reanchor 30, troncamento 90, griglia 1183x1272 a 1500 m; nessun intervallo di arrivo/spaziale | NON IMPLEMENTATO |
| U9 | Classificazione senza probabilita' ne' verifica su etichette | weathercode 33,23% / 20,15%; 6 classi rischio, 5 affidabilita'; nessuna matrice di confusione | IMPLEMENTATO MA NON VALIDATO |
| U10 | Indicatore affidabilita' dato non esposto nel client | 19 sorgenti (3/7/9/0/0), palette dedicata, ma 0 occorrenze nel client; `docs/` non copiato su Pages | PARZIALMENTE IMPLEMENTATO |

---

## 9. Stato di validazione (disciplinare §14)

| Ambito | Stato |
| :--- | :--- |
| Tassonomia dei 7 tipi A-G (definizione, dove nasce, quantificato/non quantificato) | **COMPLETATO E VERIFICATO** |
| Inventario misurato di dove l'incertezza e' presente (payload, UI, ensemble, reliability, null_reason, colori) | **COMPLETATO E VERIFICATO** |
| Audit macchina-leggibile `docs/UNCERTAINTY_AUDIT.json` + script + test | **COMPLETATO E VERIFICATO** |
| Indicatore di affidabilita' del dato (5 livelli, 19 sorgenti, 265 controlli QC) | **COMPLETATO E VERIFICATO** |
| Affidabilita' del dato esposta nel client per sorgente | **NON IMPLEMENTATO** |
| Ensemble nowcast 20 membri e mappe di frequenza (5 soglie x 18 lead = 90 WebP) | **COMPLETATO E VERIFICATO** |
| Etichettatura "frequenza ensemble, non probabilita' calibrata" nel payload e nel client | **COMPLETATO E VERIFICATO** |
| Calibrazione prospettica delle probabilita' nowcast nella configurazione di produzione | **PARZIALMENTE IMPLEMENTATO** |
| Visualizzazione spread/percentili (p10/p50/p90) del nowcast nel client | **NON IMPLEMENTATO** |
| Verifica operativa nowcast (POD/FAR/CSI/bias) e `reliability_by_lead` vs persistenza | **COMPLETATO E VERIFICATO** |
| Modulo ensemble puntuale client (7 modelli, 18 variabili, fascia p25-p75) | **PARZIALMENTE IMPLEMENTATO** |
| Statistiche ensemble puntuali complete (mediana, p10/p90, spread numerico) | **NON IMPLEMENTATO** |
| Ensemble NWP su griglia e mappe di incertezza (dispersione, intervalli, differenza modelli) | **NON IMPLEMENTATO** |
| Palette dedicata all'incertezza distinta da intensita' e pericolo | **NON IMPLEMENTATO** |
| Incertezza temporale/spaziale come intervalli/probabilita' e incertezza di classificazione calibrata | **BLOCCATO DA DATI MANCANTI** |
| Sintesi intervento 9 (documenti, audit, test; HTML/VERSION/sw.js non modificati) | **PARZIALMENTE IMPLEMENTATO** |

---

## 10. Limiti e riproduzione

- **Fotografia, non climatologia.** `nowcast.json` e' dello slot 2026-12-30T02:50Z in
  condizioni notturne con pioggia scarsa: `spread_mean_mmh = 0,0` su tutti i lead,
  `spread_max_mmh` massimo 0,1311 mm/h, `prob_0p5` massimo 0. Non e' un campione
  statistico e non dice nulla sulla calibrazione.
- **Backtest archiviati, non rieseguiti.** I documenti `NOWCAST_ENSEMBLE_ESITO.md` e
  `NOWCAST_ENSEMBLE_CONFERMA.md` si riferiscono a configurazioni diverse da quella di
  produzione (motion 3,0 vs 1,5; deformazione 0,6 vs 0,0; cascata/rumore in epoche
  diverse). Sono citati per trasparenza, non come certificazione.
- **Dataset puntuale.** I 306 punti sono localita' (non una griglia); `precipitation_probability`
  e' quella fornita dai modelli Open-Meteo, senza una nostra calibrazione.
- **Verifica operativa.** Contingenza pooled sui pixel (non indipendenti), retention 7
  giorni, solo lead 15/30/60; il +90 e' coperto solo dal backtest statico.
- **Audit statico.** Non esegue il motore ne' il browser; misura file, payload, codice e
  HTML. I conteggi valgono per gli sha256 in `generated_from.inputs`.
- **Documento disallineato.** `docs/NOWCAST_RELIABILITY.md` riporta valori vecchi: non
  usarlo come fonte; la fonte e' `data/radar/nowcast.json -> reliability_by_lead`.

**Riproduzione:**

```
python -m scripts.quality.uncertainty_audit --out docs/UNCERTAINTY_AUDIT.json
```

L'audit e' deterministico (due run byte-identiche, 70.301 B, sha256
`155eceeed18792cce1fd14b22bdd366cd178dcbb9be490467daa20fbd6709c60`).
I riferimenti di riga a codice e HTML sono nel blocco `references` del JSON.
Vedi anche `docs/UNCERTAINTY_VISUALIZATION.md` per le proposte di rappresentazione con
costi e rischi.
---

## Aggiornamento 2026-12-30 — stato dei gap U1–U10 dopo 1.3.2.28–1.3.2.33

> Le sezioni soprastanti sono lo stato al client 1.3.2.27. Dopo le release 1.3.2.28–1.3.2.33 (`main` `9bbbe294434bf7c5653a3b05f59b80a0ad9c3`) il quadro misurato in `docs/UNCERTAINTY_AUDIT.json` (rigenerato, app 1.3.2.33) è il seguente:

| Gap | Stato aggiornato | Nota (evidenza) |
| :--- | :--- | :--- |
| U1 | **NON IMPLEMENTATO** | nessun ensemble NWP su griglia/mappa (0 payload ensemble nel repo; modulo solo puntuale) |
| U2 | **PARZIALMENTE IMPLEMENTATO** | blocchi di incertezza nowcast (16 presenti: bias, clouds, decay, domain_mask, ensemble, evolution, reliability_by_lead, …), `null_reason` 573 sui payload selezionati; non un blocco `uncertainty` uniforme per ogni prodotto |
| U3 | **PARZIALMENTE IMPLEMENTATO** | palette dedicata viola a 5 stop in `nowcast_ensemble.py` (`PROB_PALETTE`), mai verde; distanze min RGB 70,43 vs intensità e 85,01 vs rischio (≥60); l'audit mantiene «parziale» per il criterio multihue |
| U4 | **PARZIALMENTE IMPLEMENTATO** | statistiche client complete: min, max, p25, p75, p10, median, p90, stdev; barre superamento solo per `snowfall`; 0 payload ensemble archiviati |
| U5 | **IMPLEMENTATO MA NON VALIDATO** | frequenza ensemble 20 membri, etichetta «non calibrata», `probability_calibrated=false`; configurazione 1,5/0,0 non certificata prospetticamente |
| U6 | **PARZIALMENTE IMPLEMENTATO** (aggiornato) | spread e p10/p50/p90 letti dal payload e mostrati nel pannello nowcast (`ncProbStatsHtml`); nessun WebP dedicato spread/percentili (90 WebP di sola probabilità) |
| U7 | **PARZIALMENTE IMPLEMENTATO** | `docs/NOWCAST_RELIABILITY.md` ancora stantio (CSI +30 0,5522 nel JSON vs 0,518 nel doc); +90 non misurato dalla verifica operativa; live 1.017 casi / 7 giorni |
| U8 | **NON IMPLEMENTATO** | nessun intervallo quantitativo di arrivo/spazio |
| U9 | **IMPLEMENTATO MA NON VALIDATO** | accordo weathercode 33,23% orario / 20,15% giornaliero; nessuna matrice di confusione |
| U10 | **IMPLEMENTATO nel client** (aggiornato) | `DATA_RELIABILITY_STATUS.json` pubblicato su Pages (`data/latest/data_reliability.json`, live HTTP 200 105.926 B) e mostrato in Fonti (5 livelli, motivi, età, fonte, limiti, `evaluated_at`, avviso >6 h); l'audit JSON lo segna ancora parziale per conteggio token (`DATA_RELIABILITY` 5, `level_color` 0) |

Dettaglio delle release e delle evidenze in `docs/UNCERTAINTY_VISUALIZATION.md` (sezione «Aggiornamento 2026-12-30») e `docs/CHANGELOG.md` (voci 1.3.2.28–1.3.2.33).
