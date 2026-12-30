# METEORISK_FINAL_AUDIT.md — Report finale di audit scientifico e qualità

**Data:** 2026-12-30.
**Mandato:** *MeteoRisk Italia — Master Instructions — Scientific Validation & Quality Assurance*, §21 «Report finale obbligatorio» (15 punti), §17 (stati di validazione: VALIDATO / IMPLEMENTATO NON VALIDATO / SPERIMENTALE / NON DISPONIBILE) e §20 (criteri di accettazione).
**Snapshot di riferimento:** `main` `9bbbe294434bf7c5653a3b05f59b80a0ad9c3` (2026-12-30T11:58:02Z; 1.413 file), client **1.3.2.33**, BUILD **296**, `mri-light-1.3.2.33.html` 5.549.854 B / 59.030 righe (sha256 `f18f23db…a3110`), sito live verificato il 2026-12-30T12:07:56Z (`work_master_fase1/evidence/live_probe.json`).
**Allegati del §21:** `docs/CHANGELOG.md`, `docs/REGRESSION_TEST_REPORT.md`, `docs/SCIENTIFIC_VALIDATION_STATUS.json`, `docs/FEATURE_PRESERVATION_REPORT.md`, `docs/DATA_SOURCE_STATUS.json` (aggiornato dal workflow, `generated_at 2026-12-30T06:53:48Z`). Deliverable di validazione: `SCIENTIFIC_INDEX_AUDIT.md`, `INDEX_FORMULAS.md`, `INDEX_VALIDATION_REPORT.md`, `NOWCAST_VERIFICATION.md`, `NOWCAST_ARCHIVE_SPEC.md`, `NOWCAST_PERFORMANCE.json`, `SOI_CALIBRATION.md`, `SOI_VALIDATION_REPORT.md`, `SOI_VERSION_COMPARISON.md`, `MESH_VALIDATION.md`, `MESH_DATA_QUALITY.md`, `MESH_COMPARISON.json`, `DATA_QUALITY_ENGINE.md`, `DATASET_AUDIT.md`, `DATA_SOURCE_STATUS.json`, `DATA_RELIABILITY_ENGINE.md`, `RELIABILITY_THRESHOLDS.md`, `RISK_ENGINE.md`, `RISK_METHODOLOGY.md`, `MODEL_COMPARISON.md`, `MODEL_DATA_COVERAGE.md`, `TRACKING_ENGINE.md`, `TRACKING_VALIDATION.md`, `UNCERTAINTY_FRAMEWORK.md`, `UNCERTAINTY_VISUALIZATION.md`, `SNOW_PROFILE_ENGINE.md`, `PRECIPITATION_PHASE_METHOD.md`, `MOBILE_UX_AUDIT.md`, `RESPONSIVE_TESTS.md` (**34/34 deliverable del Master presenti**, 10 prodotti/aggiornati in questo ciclo; `python -m scripts.quality.disciplinare_audit --check` → 27/27 check OK).

**Sintesi in una riga:** nessuna funzionalità originale persa; il sistema è **verificabile e onesto sui dati** (stati, motivi null, dati mancanti mai riempiti, fonti e limiti dichiarati); **nessun algoritmo scientifico raggiunge lo stato §17 «VALIDATO»** (0 su 21 aree in `SCIENTIFIC_VALIDATION_STATUS.json`: 14 IMPLEMENTATO NON VALIDATO, 3 SPERIMENTALE, 4 NON DISPONIBILE) perché mancano etichette indipendenti allineate e campioni sufficienti.

---

## 1. Funzionalità originali preservate

**Esito: tutte, nessuna rimossa, rinominata o semplificata.** Matrice completa con prove (marker nel client 1.3.2.33, test, route/dati live, edizioni) in `docs/FEATURE_PRESERVATION_REPORT.md`.

- App Pro (`index.html` live HTTP 200, 5.549.854 B, sha256 = build), `sw.js` live sha = build, `/simple/` 200 (223.297 B), `/mare/` 200 (76.292 B).
- 15 voci in `productDefs()` (mappe previsionali, radar-player, nowcast, rischi, radar, satellite, previsioni, La Caletta, high-risk, LIVE, nuovi indici, fonti, teleconnessioni, indici sperimentali, sinottica WebP); 26 metriche in `#metric-select` (10 pericoli + Mare + variabili); radar DPC (VMI/VIL/ETM/SRI/CAPPI 1–10/OPERA/fulmini/AFA); satellite (7 sorgenti); nowcast server + client N1 (worker `client/nowcast-worker.js` + `nowcast-core.js`); tracking e strutture convettive; SOI v1/`soi_v2` + MESH; FM2 7 domini + composito pioggia/neve 5 domini; dataset puntuale 2 modelli + dual; 44 indici (8 sperimentali); profilo neve/fase; Mare; teleconnessioni 24 serie + NAM/AO/NAO CDAS; LIVE; Fonti e metodologie con affidabilità del dato.
- 26 workflow GitHub Actions, 226 file di test Python, 103 file di test `.mjs`, 138 versioni in `VERSION` (34 della linea 1.3.2.x).
- **Non toccati in questo ciclo:** HTML, `VERSION`, `sw.js`, `simple/`, `mare/`, `data/**`, workflow, motori, test `.mjs`, `TODO_1.3.md`.

## 2. Funzionalità migliorate

- **Trasparenza scientifica e audit**: 22 moduli/script in `scripts/quality/` (QC 19 sorgenti/265 check, affidabilità 19 sorgenti/5 livelli, catalogo 44 indici + formule eseguibili, audit nowcast, confronto modelli, tracking, incertezza, profilo neve, audit mobile, audit SOI/MESH, audit disciplinare ora esteso ai 34 deliverable scientifici).
- **Motori (correzioni reali, additive/correttive)**: `phase2/environment.py` (CIN in magnitudine in `stp_env`, quote AGL con `elevation`, scarto livelli sotto il suolo); `phase2/config.py` (peso `env` di `soi_v2` 0,08→0,00, commit `9b034c70`); `nowcast_verify.py` (`mae_mmh`/`rmse_mmh` per le righe future); `nowcast_archive.py` (`algorithm_version`/`parameters`); `render_fm_webp.py` (composito pioggia/neve multimodello, passo reale per dominio, maschera celle NaN, `domain_coverage`, geometria vettoriale).
- **Client 1.3.2.28–1.3.2.33**: mobile P0/P1/N1–N6 (overflow Mare 0, touch ≥44 px, font ≥11 px, contrasto WCAG, barra inferiore, bottom sheet, header compatto, legenda a foglio, tooltip touch), desktop ripristinato (1.3.2.31), affidabilità del dato in Fonti (G1), soglie stallo unificate + meteo nel banner (G2), `data_status`/`fallback` (G3/G4), tracking qualità 5 classi (G5), heartbeat phenomena (G6), palette incertezza dedicata + spread/percentili + accordo modelli (G7), Pericolo/Rischio e `driverPhenomenon` (G8), `evaluated_at` + avviso >6 h (G9), indici onesti (BRN proxy dichiarato, filtri sotto suolo, gate EHI/Heat Index/MWPI), fase neve dal profilo verticale + SVG T/Tw, prestazioni boot P2 Fase 0 (`dataLoaded` CPU1 4,26→2,96 s, CPU4 11,99→8,71 s, heap 47,6→45,3 MB), staleness globale con polling 5 min ed età da `generated_at` (1.3.2.33).

## 3. Nuove funzionalità

- **Motore QC centralizzato** `scripts/quality/` + workflow `data-quality.yml` (unico workflow nuovo rispetto ai 25 preesistenti) che pubblica `docs/DATA_SOURCE_STATUS.json` (+ sezione `reliability`) e `docs/DATA_RELIABILITY_STATUS.json`.
- **Indicatore di affidabilità del dato** a 5 livelli (palette blu→viola→grigio, mai verde; non probabilità, non pericolo) pubblicato su Pages (`data/latest/data_reliability.json`, live HTTP 200, 105.926 B) e mostrato in Fonti.
- **`scripts/quality/status_contract.py`**: contratto comune `data_status` + `fallback` adottato dai produttori (radar, nowcast, rain_intense, snow_est, metadata, satellite, mare, teleconnessioni, punti).
- **Audit macchina-leggibili**: `SOI_MESH_AUDIT.json`, `RISK_METHODOLOGY.json`, `MODEL_COMPARISON.json` (+ `MODEL_COMPARISON_FM2_LIVE.json` pubblicato in `data/latest/model_comparison.json`, live 200), `TRACKING_AUDIT.json`, `UNCERTAINTY_AUDIT.json`, `SNOW_PROFILE_AUDIT.json`, `MOBILE_UX_AUDIT.json`, `DISCIPLINARE_AUDIT.json`; nuovi in questo ciclo: `MESH_COMPARISON.json`, `SCIENTIFIC_VALIDATION_STATUS.json`.
- **Documentazione di validazione**: 10 nuovi documenti (SOI validation/version comparison, MESH data quality/comparison, model data coverage, final audit, changelog, regression test report, scientific validation status, feature preservation report) + aggiornamenti 2026-12-30 a `UNCERTAINTY_VISUALIZATION.md`, `UNCERTAINTY_FRAMEWORK.md`, `INTEGRAZIONE_INTERVENTI.md` e `DISCIPLINARE_REPORT.md`.
- **Composito pioggia/neve multimodello** (`__precip_snowlevel`, `__precip_snow_daily`) su 5/7 domini (ECMWF, ICON-EU, ICON Global, ARPEGE, ICON-D2 con maschera di copertura; GFS025/GFS013 esclusi per campi mancanti).

## 4. Problemi risolti (misurati)

- **`soi_v2` pesava ancora `env` 0,08 in produzione** (config non allineata al default 0,00 del 2026-11-21): allineata; effetto ricalcolato su 894 record con dettaglio: 514 cambiano, media +1,79 punti, max 5, 100 cambi di livello, 0 effetto su SOI v1.
- **`stp_env` usava la CIN col segno sbagliato** e **i livelli di vento erano quote senza `elevation`**: corretti in `environment.py` (quote AGL, scarto livelli sotto il suolo).
- **Banner staleness falso positivo** (1.3.2.33): il client non rileggeva `nowcast.json` se il prodotto non era attivo e l'età usava `source_slot`; ora polling 5 min globale, età da `generated_at`, banner con pubblicazione e slot.
- **Desktop alterato dalle regole mobile P1** (1.3.2.28/29): confinate a ≤767 px (1.3.2.31).
- **Boot Pro con lavoro inutile** (render continuo e virtuali dual ricalcolati): rimossi in P2 Fase 0 (1.3.2.32; −884 ms + 1 chiamata, virtuali 39/39 riusati, parità 0 differenze).
- **Composito giornaliero accumulato col passo ECMWF fisso su ICON-EU** (137.715,8 mm vs 141.817,9 reali su un giorno di test): passo reale per dominio; D2 con celle NaN gestite senza diventare «nessuna neve».
- **SOI/MESH**: ricostruzione SOI v1 1.169/1.169 (0 mismatch); verifica formula MESH con esempio numerico (6,695116 mm); 0 etichette grandine nella finestra documentato come blocco, non nascosto.
- **Testo statico copertura ECMWF**: dichiarato il residuo 63,9% (HTML) vs 63,7% (live); 1.3.2.31 chiarisce la formulazione del dataset NWP (32,83% celle nulle, 34/104 serie mancanti).
- **`data/latest/*` 404 su Pages** osservato il 30/12 ~09:20Z (work_p2_perf): rientrato; probe 12:07:56Z tutti 200 tranne `data_source_summary.json` (file non previsto).

## 5. Problemi ancora aperti

**Scientifici**
- **0 etichette di grandine nel periodo dell'archivio previsioni** (ultima: 2026-10-11T23:50Z): validazione MESH e matching SOI/MESH **bloccati**; 309/339 etichette QC A/B mai accoppiabili.
- **0 etichette a livello di struttura e 0 negativi** nel registro (solo candidati `soi ≥ 65`): calibrazione pesi SOI/SOI v3 bloccata; n=6 eventi di collaudo vs **n=60** richiesti (10%).
- **Profilo termico insufficiente**: H0/H(−20) da NWP Open-Meteo (~11 km, 3 livelli, solo `best_match`; `ecmwf_ifs` 0/22.032); 227 profili con warm nose (1,03%); 850 hPa sotto suolo in 2.268 ore-punto/38 punti; 69/69 strutture di collaudo `thermal_levels_missing`.
- **Nessuna validazione di skill** per indici, nowcast (non indipendente: 37 gg, un prodotto), tracking (nessuna ground truth), rischi, fase neve.
- **Modello dati**: ECMWF 19/52 campi (63,7% celle nulle); FM2 1 sola variabile comune a 7 domini (`precipitation_cum`); area comune ai 7 = 35,59% Italia (D2); `visibility` e PWAT identici fra i due modelli (non accordo, causa non indagata); composito neve escluso su GFS013/GFS025 (3/8 e 0/3 campi).
- **§15 «Scientific Diagnostics» non implementato** (0 occorrenze nell'HTML): la diagnostica è affidata a Fonti + JSON statici, non a un pannello che legga lo stato reale A–G.
- **Modalità di confronto modelli A/B non implementate**, C/D parziali; ensemble solo a punto; nessun ensemble NWP su griglia.
- **Incertezza**: U1 (ensemble su mappa) e U8 (intervalli quantitativi) non implementati; U6 parziale (spread/percentili in pannello, nessun WebP dedicato); U4 senza archivio payload ensemble.
- **`docs/NOWCAST_RELIABILITY.md` disallineato** dal JSON (CSI +30 0,5522 vs 0,518); lead +90 non coperto dalla verifica operativa.
- **`risk_skill.json`/cattura di verifica** disallineati dal motore (7 mismatch R_, 12 livello, 6/13 pericoli) — dai report interventi 6/8, non rimisurato qui.
- **Versione testo statico** 63,9% vs 63,7% live nell'HTML (non corretto: HTML non toccato).

**Operativi**
- 13 test `.mjs` falliti preesistenti (di cui 1 flaky) e 26 test pytest falliti nell'ultima suite completa (21 preesistenti + 5 dataset-bound `test_snow_profile_audit`); suite completa **non ri-misurata** a 1.3.2.33 in questo ciclo.
- Frequenza dei run schedulati di `data-quality.yml` non ri-misurata; freschezza dei JSON di stato dipendente dal workflow.
- Registro previsioni su `main` con retention 30 giorni; `predictions-archive` 66 giorni; verifica nowcast live 7 giorni.
- Pipeline CI del composito neve non ancora eseguita su run reale; integrazione client del composito giornaliero non fatta (HTML non toccato).
- P2 Fase 1 (payload client columnar, −26% gzip stimato) solo progettata, non implementata.

## 6. Test eseguiti

| Tipo | Eseguito | Risultato |
| :--- | :--- | :--- |
| Suite `.mjs` completa (103 file) | **sì, oggi** (`evidence/mjs_suite_build.tsv`) | **90 PASS / 13 FAIL** (stessi 13 nomi della baseline 1.3.2.33) |
| `.mjs` mirati (14 file) | **sì, oggi** (`evidence/checks_docs.txt`) | **14/14 PASS** |
| Pytest mirato doc+qualità (12 file) | **sì, oggi** (`evidence/pytest_targeted_docs.txt`) | dopo il completamento dei 10 documenti: tutti verdi (vedi `REGRESSION_TEST_REPORT.md` §1.3–1.4) |
| `disciplinare_audit --check` | **sì, oggi** | **27/27 check OK**, nominali 25/25, scientific 34/34 |
| Controlli statici | **sì, oggi** | `compileall` OK (437 .py), YAML 26/26, `node --check sw.js` rc 0, `test_html_js_syntax` 1 passed |
| Pytest suite completa | **no** (tentativo interrotto al 26%) | ultima misura documentata: 1.3.2.27, 2.926 passed / 26 failed / 13 skipped |
| Test mirati per area | dai report interventi | 15 SOI/MESH, 19 QC, 37 reliability, 16 nowcast, 13 model comparison, 18 tracking, 19 incertezza, 46 neve, 13 mobile, 42 indici, 23 environment, 97 precip_snow |
| Browser/Edge e mobile | dai report 1.3.2.28–1.3.2.33 | Edge headless 390×844/1440×900 + test VM; nessun dispositivo fisico |

## 7. Test superati

Tutti i test elencati al punto 6 risultano superati, con l'eccezione dei fallimenti dichiarati al punto 8: 90/103 `.mjs`; 14/14 `.mjs` mirati; run mirato pytest (dopo i documenti) positivo; 27/27 check di audit; 26/26 YAML; `compileall`; `node --check sw.js`; `test_html_js_syntax`; verifica live di 11/12 URL (l'unico 404 è un file non previsto); 34/34 deliverable presenti e coerenti.

## 8. Test falliti

| Test | Quantità | Causa | Introdotto ora? |
| :--- | ---: | :--- | :--- |
| Suite `.mjs` (13 nomi: `contract_dataset_loader`, `test_caption_borders_tooltips`, `test_color_coherence`, `test_day_mapping`, `test_fc_logic_p1_1333`, `test_fm_webp_fastpath`, `test_live_panel_gating`, `test_player_fluidity`, `test_public_storm_summary`, `test_radar_palette_legend`, `test_sciaudit`, `test_station_field`, `test_stations_v2`) | 13 | Preesistenti, stessi nomi su base e build 1.3.2.33; `contract_dataset_loader` dataset-bound; `test_station_field` flaky/time-dependent; gli altri asserzioni/attese storiche non aggiornate | **NO** (0 nuovi) |
| Pytest suite completa (ultima misura 1.3.2.27) | 26 | 21 preesistenti + 5 dataset-bound `test_snow_profile_audit` (numeri dell'istantanea cambiati coi dati live) | **NO** (non ri-misurata a 1.3.2.33) |
| Pytest mirato pre-completamento documenti | 4 (poi risolti) | `scientific_34_presenti`: mancavano i 2 documenti finali in stesura | Risolti con i 10 documenti |

Nessun fallimento è stato nascosto, allentato o aggirato con sleep/retry: i dataset-bound sono dichiarati come tali; i fallimenti preesistenti restano registrati.

## 9. Dataset utilizzati

- **Open-Meteo forecast API**: `best_match` (51/52 campi) ed `ecmwf_ifs` (19/52), 306 punti / 107 province, 72 h orarie + 3 giorni + 96 h estese; dataset `data/latest/meteorisk-points.json` (11.879.547 B al probe 12:07Z), `metadata.json`, `weekly.json`, `simple_hourly.json`, `hourly_extended.json`.
- **Open-Meteo S3 `data_spatial`** (FM2): 7 domini (`dwd_icon`, `dwd_icon_eu`, `dwd_icon_d2` nativi; `ecmwf_ifs025`, `ncep_gfs025`, `ncep_gfs013`, `meteofrance_arpege_world025`), 17–41 variabili per dominio, 3 run conservate.
- **Open-Meteo Ensemble API**: 7 modelli (`ecmwf_ifs025`, `ecmwf_aifs025`, `icon_eu_eps`, `icon_global_eps`, `ncep_gefs025`, `ncep_gefs05`, `ukmo_global_ensemble_20km`), on-demand a punto.
- **DPC Radar**: VMI, VIL, ETM, SRI, CAPPI 1–10 km (mosaico 1 km 1200×1400), fulmini (feed legacy DPC), criticità idrogeologica DPC (187 zone), OPERA (24/30 siti utilizzabili).
- **Satellite**: EUMETSAT (7 sorgenti: `eumetsat`, `eumetsat_italy`, `eumetsat_airmass`, `eumetsat_airmass_italy`, `eumetsat_geocolour`, `eumetsat_geocolour_italy`, `afa` MTG LI), IR_108 per OT.
- **Stazioni**: rete MeteoHub (`data/stations/index.json`, 4.950 elementi validi, 2 anomalie 0,040%; raffiche osservate).
- **Mare**: `marine_forecast` (64 punti, 12 zone, 168 h, 11 variabili, 64×11×168 = 118.272 celle, 0 nulle), 5 layer WMS (`ww3_hs`, `ww3_t01`, `shyfem_bolam_wl`, `shyfem_ecmwf_wl`, `shyfem_icon_wl`).
- **Teleconnessioni**: 24 serie (50.740 punti) + AO CDAS (28.119) + NAO CDAS (28.118) — NOAA CPC/CDAS.
- **METAR/SPECI (NOAA/NCEI via IEM)**: `validation-labels` 42.391 righe, 42.212 verità (thunderstorm 39.494, severe_wind 2.329, hail 309 QC A/B, funnel_cloud 76, tornado 4), 99 stazioni, 2015-01-01 → 2026-10-23; etichette estese locali 44.579 righe, 44.382 verità, 339 hail QC A/B, 104 stazioni, fino al 2026-11-28.
- **Archivi di previsione**: `predictions-archive` (66 giorni, 50.021 righe, 119,2 MB, 2026-10-23 → 2026-12-28); registro `severe_predictions.jsonl` (30 gg, 31.327 righe); snapshot `convective_structures.json` (170 file distinti, 1.100 record); 6 run di collaudo (69 strutture).
- **Geografia**: `regions_data.json`, `province_italiane.geojson`, `orography_it_0p05.json`, DEM.
- **ESWD: NON utilizzato** — 0 record (accordo v. 22/09/2026: divieto di pubblicazione/trasmissione/derivati, penale fino a 60.000 EUR).

## 10. Fonti scientifiche

- **Witt, A., Eilts, M. D., Stumpf, G. J., Johnson, J. T., Mitchell, E. D., & Thomas, K. W. (1998)**, *An enhanced hail detection algorithm for the WSR-88D*, Wea. Forecasting 13(2):286–303 (MESH eq. 1–3 p. 288, eq. 6 p. 293; calibrazione 147 segnalazioni USA).
- **Amburn, S. A., & Wolf, P. L. (1997)**, *VIL density as a hail indicator*, Wea. Forecasting 12(3):473–478 (soglia 3,5 g/m³).
- **Bunkers, B. S., et al. (2000)**, Wea. Forecasting 15:61–79 (storm motion RM/LM, offset 7,5 m/s).
- **Bedka, K. M., et al. (2010)**, JAMC 49:181; **Bedka (2011)** (overshooting top da IR).
- **Púčik, T., et al. (2015)**, MWR 143:4805; **Taszarek, M., et al. (2017)**, MWR 145:1511–1528 (WMAXSHEAR; ambienti Europei).
- **Thompson, R. L., et al. (2003)**, Wea. Forecasting 18:1243–1261 (STP); **Thompson et al. (2004)** (SCP); **Davies-Jones (1990)** (SRH); **Weisman & Klemp (1982)** (BRN); **Hart & Korotky (1989)**, **Rasmussen & Blanchard (1998)** (EHI); **Miller (1972)** (K, TT, SWEAT); **George (1960)**; **Showalter (1953)**; **Bolton (1980)** (theta-e); **Pryor (2010)** (MWPI); **Stull (2011)** (bulbo umido); **Lawrence (2005)** (LCL).
- **Picca & Ryzhkov (2012)** (sovrastima MESH, via Murillo & Homeyer 2019); **Murillo & Homeyer (2019)**, JAMC 58(5) (MESH vs VIL density vs HDR).
- **Letteratura italiana citata e non verificata**: De Martin et al. (2020), Ingrosso (2020), Miglietta — dichiarate come non verificate in `INDEX_FORMULAS.md`.
- **Riferimenti metodologici**: convenzioni unità/vento dei dataset Open-Meteo; bibliografia con stato di verifica (`[V]`, `[A]`, `[NR]`, `[NC]`) in `docs/METODI_VALIDATI_SEVERO.md` e `docs/INDEX_FORMULAS.md`.

## 11. Algoritmi validati

**Nessuno** in senso §17: `SCIENTIFIC_VALIDATION_STATUS.json` → `VALIDATO = 0/21`. Il superamento dei test software non è validazione (§17). Esistono **verifiche di implementazione** (non validazione empirica):

- SOI v1: ricostruzione esatta 1.169/1.169 (0 mismatch); componenti SOI v2 e loro disponibilità misurate.
- MESH: formula Witt riprodotta con esempio numerico verificato (SHI 6,947823; MEHS 6,695116 mm); 10 CAPPI, unità, sentinelle, gate.
- Indici: 44 formule documentate, ancore 109/109, verifiche numeriche (theta-e, EHI, SCP, STP, SHIP, SWEAT, geopotenziale, PWAT), 2 fix reali.
- Nowcast: metriche di verifica su 37 giorni (POD/FAR/CSI/bias/FSS) ma non indipendenti.
- Conversione/interpolazioni: quote geopotenziali, umidità, unità (3 conversioni km/h→m/s verificate), pesi/medie.

## 12. Algoritmi non validati

Tutte le 21 aree di `SCIENTIFIC_VALIDATION_STATUS.json`: 14 **IMPLEMENTATO NON VALIDATO** (formule indici, CAPE/CIN/LI diretti, shear/BRN/SRH, STP/SCP/SHIP/EHI/SWEAT/K/TT/theta-e/MWPI/lapse rate, verifica nowcast, archivio nowcast, QC, affidabilità, risk engine, confronto modelli, tracking, framework incertezza, profilo neve/fase), 3 **SPERIMENTALE** (nowcast probabilistico 20 membri, `soi_v2`, MESH), 4 **NON DISPONIBILE** (Showalter/parcel LFC-EL-DCAPE, calibrazione pesi SOI, validazione/calibrazione MESH Italia, modulo Scientific Diagnostics §15).

## 13. Limiti scientifici

Nessuna verifica empirica indipendente di skill; etichette METAR/SPECI limitate a 99–104 stazioni e nessuna grandine nella finestra dell'archivio (ultima 2026-10-11); campionamento dei negativi assente (registro censurato a `soi ≥ 65`); n=6 eventi contro n=60 richiesti (10%); profilo verticale a 3 livelli solo `best_match` (0 ECMWF), 1,03% warm nose, 850 hPa sotto suolo in 38 punti; MESH proxy USA (147 segnalazioni) con dh fisso 1000 m e senza correzioni fisiche (distanza radar, attenuazione, bright band, mixing); correlazioni SOI/MESH descrittive e non indipendenti (MESH↔VIL density 0,84 = stessa sorgente); confronto modelli su una singola fotografia (3 giorni, 306 punti), `visibility`/PWAT identici non informativi; soglie ingegneristiche non validate; incertezza senza intervalli quantitativi né probabilità calibrate; il nowcast probabilistico è una frequenza ensemble non calibrata; tracking senza ground truth; `soi_v2` dipende da componenti quasi sempre zero/assenti (`hook` 9/1.090, `ot` 0/744, `lightning` 0/1.100).

## 14. Limiti operativi

13 test `.mjs` preesistenti rossi (1 flaky) e 26 pytest preesistenti/dataset-bound; suite completa non ri-misurata a 1.3.2.33; test dataset-bound fragili per costruzione; JSON di stato dipendenti dalla frequenza del workflow `data-quality.yml` (non ri-misurata); registro 30 giorni + archivio 66 giorni + verifica nowcast 7 giorni; pipeline CI del composito neve non ancora eseguita su run reale; integrazione client del composito giornaliero assente; ECMWF 19/52 campi e FM2 1 variabile comune a 7 domini (area comune 35,59% Italia); run FM2 asincrone (18Z/21Z/00Z) e sole 3 run conservate; `docs/NOWCAST_RELIABILITY.md` e `risk_skill.json`/cattura verifica disallineati; testo HTML 63,9% vs 63,7%; P2 Fase 1 non implementata; validazione solo su Edge headless (nessun dispositivo fisico/Safari); dipendenza da servizi esterni (Open-Meteo, DPC, EUMETSAT) senza SLA; limite di retention e 404 temporanei di Pages osservati e rientrati.

## 15. Raccomandazioni future (in ordine di priorità)

1. **Archivio candidati completo**: pubblicare a ogni run componenti SOI v1 + Fase 2 + `soi_v2_detail` + footprint + track + negativi (`soi < 65`), e mantenere l'archivio `predictions-archive`; conservare il `null_reason` MESH nel registro.
2. **Etichette indipendenti**: estendere il feed METAR/SPECI oltre il 2026-11-28, campionare negativi ≥ 5:1, allineare al footprint (non solo centroide), pre-registrare split temporale e soglie congelate (n=60 per POD 0,8 ±0,10 → ~2030 a tasso attuale).
3. **Verifica fisica MESH/SOI**: rianalisi ERA5 (CDS) per H0/H(−20) indipendenti dal NWP; perturbazione di dh e quote; strati termici ECMWF; confronto con radar indipendente/disdrometro.
4. **Modello dati**: livelli di pressione e `freezing_level_height` anche su ECMWF (19/52 → più campi); indagare `visibility`/PWAT identici; rendere FM2 confrontabile (almeno 4–5 variabili comuni ai 7 domini, o accettare ufficialmente il sottoinsieme D2).
5. **Implementare il modulo §15 Scientific Diagnostics** che legga lo stato reale (sorgenti, indici, nowcast, SOI/MESH, modelli, tracking, problemi aperti) dai JSON esistenti, senza valori statici.
6. **Chiudere i gap UI/scientifici**: modalità confronto A/B; ensemble NWP su griglia (pilota); WebP p10/p50/p90/spread; intervalli temporali/spaziali; calibrazione prospettica delle probabilità nowcast; allineare `risk_skill.json`/cattura di verifica; rigenerare `NOWCAST_RELIABILITY.md`.
7. **Test**: rendere parametrici/congelati i test dataset-bound; analizzare e chiudere i 13 `.mjs` preesistenti; ri-misurare la suite completa dopo ogni release.
8. **Prestazioni**: P2 Fase 1 (payload client columnar, −26% gzip stimato) con rollout e fallback; monitorare `meteorisk-points.json` (11,9 MB).
9. **Operatività**: verificare frequenza e freschezza di `data-quality.yml`; eseguire la pipeline del composito neve su run reale e integrare il client; mantenere la verifica live periodica di Pages (index/sw/dati).

---

*Nessun dato di questo report è stimato senza dichiararlo: le cifre provengono dai JSON/report citati o da misure eseguite il 2026-12-30 in `work_master_fase1/evidence/`. Gli stati §17 sono usati solo dove esiste evidenza; «VALIDATO» non è assegnato a nessuna area.*
