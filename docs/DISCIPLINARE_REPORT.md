# DISCIPLINARE TECNICO-SCIENTIFICO — Report conclusivo degli interventi prioritari (§14-§16)

**Data:** 2026-12-30 (UTC).
**Oggetto:** chiusura e reporting complessivo del *Disciplinare tecnico-scientifico degli interventi prioritari* per MeteoRisk Light («MeteoRisk Italia Next», repo `meteoriskitalia-netizen/MeteoRisk-Light-v2`).
**Snapshot di chiusura:** `main` `26343476e411ffdc836c6e4c8885622e691ea1c2` (2026-12-30T05:29:33Z; 1.392 file; client **1.3.2.27, BUILD 290**, HTML `mri-light-1.3.2.27.html` 5.403.226 B / 57.025 righe, `simple/index.html` 221.076 B, `mare/index.html` 73.926 B). I dati (`data/**`) cambiano a ogni run: i numeri che dipendono dai dati sono **istantanee** con la loro data/ora; i numeri strutturali (file, sorgenti, test, formule) sono stabili sullo snapshot.
**Commit degli 11 interventi:** elencati in §6; tutti su `main`, non-force, con guardia blob; `docs/README.md` aggiornato dagli interventi 3-11 (le voci §4/§5 mancanti sono state aggiunte in questo intervento di chiusura, §4.2).
**Documento di integrazione (§12):** `docs/INTEGRAZIONE_INTERVENTI.md`.
**Audit macchina-leggibile:** `docs/DISCIPLINARE_AUDIT.json` (generato da `python -m scripts.quality.disciplinare_audit`).
**Stati ammessi dal §14 (usati in tutto il documento):** COMPLETATO E VERIFICATO · IMPLEMENTATO MA NON VALIDATO · PARZIALMENTE IMPLEMENTATO · BLOCCATO DA DATI MANCANTI · NON IMPLEMENTATO. «COMPLETATO E VERIFICATO» è usato solo dove esistono test/misure a supporto.

---

## 1. Sintesi per intervento (§14)

| # | Sezione | Intervento | Commit su `main` | Stato sintesi §14 | Motivo in una riga |
| ---: | :--- | :--- | :--- | :--- | :--- |
| 1 | §4 | Controllo qualità dei dataset | `bf6971f382` (+ `01c3ab59f7` workflow) | **COMPLETATO E VERIFICATO** | motore QC (19 sorgenti, 265 check), audit, 3 deliverable, workflow e 19 test verificati; integrazione UI/gate produttori e QC pixel dichiarati fuori scope/bloccati |
| 2 | §5 | Indicatore di affidabilità dei dati | `873a63901c` (+ `7a1dc56cdc` workflow) | **PARZIALMENTE IMPLEMENTATO** | motore 5 livelli, soglie, JSON, test e automazione completi; presentazione UI (§5.4) non implementata; soglie ingegneristiche non validate |
| 3 | §1 | Validazione scientifica degli indici | `ad0477d934` | **PARZIALMENTE IMPLEMENTATO** | 44 indici catalogati, formule, audit, 2 fix reali (`environment.py`); validazione di skill bloccata da dati; proposte UI non applicate |
| 4 | §2 | Verifica storica del nowcasting | `a9a7c1bbbf` | **PARZIALMENTE IMPLEMENTATO** | metriche reali su 37 giorni; +45/+90, MAE/RMSE storici, aree e validazione indipendente mancanti/bloccati |
| 5 | §3 | Calibrazione SOI e MESH | `9b034c707e` | **PARZIALMENTE IMPLEMENTATO** | SOI v1 verificato, fix `env` 0,08→0,00, MESH Witt verificato; calibrazione/validazione Italia bloccate (0 etichette nella finestra) |
| 6 | §6 | Separazione dei rischi per fenomeno | `7015b9c3e8` | **PARZIALMENTE IMPLEMENTATO** | 6/9 prodotti indipendenti, complessivo spiegato e coerenza 1.836/1.836; esposizione/vulnerabilità non implementate, soglie bloccate, UI non toccata |
| 7 | §7 | Confronto simultaneo dei modelli | `e4e37bc175` | **PARZIALMENTE IMPLEMENTATO** | audit, copertura, unità, tempi e diff misurati; modalità A/B non implementate, C/D parziali, verifica storica bloccata |
| 8 | §8 | Miglioramento del tracking temporalesco | `1f5df80d62` | **PARZIALMENTE IMPLEMENTATO** | audit e validazione misurata; qualità 5 classi, propagazione e dichiarazione esplicita non implementate; ground truth bloccata |
| 9 | §9 | Migliore rappresentazione dell'incertezza | `f7ec46e2aa` | **PARZIALMENTE IMPLEMENTATO** | tassonomia A-G, audit, framework e visualizzazione documentati; UI/palette/mappe non implementate; calibrazione parziale; intervalli bloccati |
| 10 | §10 | Profilo verticale per la neve | `64a0d467c4` | **PARZIALMENTE IMPLEMENTATO** | modulo profilo+fase con certezza, audit, 2 doc e 46 test; profilo completo/ECMWF/validazione bloccati; client non esposto |
| 11 | §11 | Ottimizzazione dell'esperienza mobile | `2bfa0df424` | **PARZIALMENTE IMPLEMENTATO** | audit misurato 3 pagine × 8 viewport (187 misure), doc, harness; navigazione dedicata e fix CSS/JS non implementati (proposti 1.3.2.28) |
| 12 | §12 | Integrazione fra gli interventi | (questo intervento) | **PARZIALMENTE IMPLEMENTATO** | verifica della catena e documento completi; propagazione runtime affidabilità→prodotti→UI non cablata; proposte G1-G10 pronte |

**Totale deliverable nominali del disciplinare:** **25/25 presenti** in `docs/` (24 creati + `NOWCAST_VERIFICATION.md` aggiornato), più **9 JSON di audit** aggiuntivi (totale 34 file di dati/documentazione) e **2 documenti di chiusura** (§12 + questo report) + `DISCIPLINARE_AUDIT.json`. **Nessun deliverable mancante o rinominato** (§4).

---

## 2. Schede per intervento

### 2.1 Intervento 1 — §4 Controllo qualità dei dataset — **COMPLETATO E VERIFICATO**

- **Deliverable §4 (tutti presenti):** `docs/DATA_QUALITY_ENGINE.md` (36.739 B), `docs/DATASET_AUDIT.md` (24.500 B), `docs/DATA_SOURCE_STATUS.json` (150.021 B, generato dal workflow; schema `meteorisk.data_quality_status/1`).
- **Nuove funzionalità:** motore centralizzato di sola lettura `scripts/quality/` (8 moduli, ~182 KB; 19 sorgenti, **265 check**), CLI `python -m scripts.quality.audit` (`--strict`, `--now`, `--satellite-manifest`, `--out`, `--reliability-out`), workflow `data-quality.yml` (test+gate+commit), stato per sorgente consumabile dall'affidabilità.
- **Numeri chiave (snapshot su `main`, `generated_at 2026-12-29T23:24:14Z`):** 19/19 sorgenti valutate (47 file, 122.549.096 B); stati **14 OK, 3 DEGRADED** (`forecast_openmeteo`, `stations_meteohub`, `satellite_engine`), **2 REFERENCE**, 0 STALE/INVALID/MISSING/NOT_COLLECTED; check **240 PASS, 15 INFO, 9 WARN, 0 FAIL, 1 N/A**; fallback attivo dichiarato su `stations_meteohub`, `radar_engine_dpc`, `radar_derived_products`.
- **Problemi reali trovati:** 753.285 celle nulle (34/104 serie tutte nulle) su forecast; 100/44.064 coppie raffica<vento (max 5,8 km/h); 3 RH 101%; 258 visibilità <100 m; unità non dichiarate; 1 posizione duplicata fra reti + 2 dew point estremi da RH 1% + 348 osservazioni >60 min; AFA 25/25 frame identici; no-op guard su fenomeni; fallback non marcati (caso reale mare); registro severe 36,4 h (INFO).
- **Modifiche:** 13 file nuovi (8 moduli QC, 1 test, 1 workflow, 3 doc); poi il workflow ha aggiornato `DATA_SOURCE_STATUS.json` (commit `01c3ab59f7`). **0 file esistenti modificati** al primo push.
- **Test:** 19 test (`test_quality_engine.py`) passati; `py_compile` 404/404; `yaml.safe_load` 26/26; run Actions `52633003172` `success` con commit; determinismo byte-identico.
- **Stato per componente:** motore/audit/doc/workflow **COMPLETATO E VERIFICATO**; integrazione UI/gate produttori **NON IMPLEMENTATO** (poi collegamento QC→affidabilità fatto dall'intervento 2; gate produttori ancora assente); QC pixel raster e contenuto immagini satellite **BLOCCATO DA DATI MANCANTI / NON IMPLEMENTATO**; flag fallback/heartbeat produttori **PARZIALMENTE IMPLEMENTATO**.
- **Limiti:** audit di artefatti (raster/WebP non su main; satellite solo manifest); nessun blocco a monte; last-known-good dedotto dall'età; fenomeni senza heartbeat; soglie ingegneristiche; unità forecast implicite; 47 file coperti.

### 2.2 Intervento 2 — §5 Indicatore di affidabilità dei dati — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §5 (presenti):** `docs/DATA_RELIABILITY_ENGINE.md` (28.415 B), `docs/RELIABILITY_THRESHOLDS.md` (17.895 B); **extra** `docs/DATA_RELIABILITY_STATUS.json` (105.488 B; schema `meteorisk.data_reliability_status/1`) + sezione `reliability` in `DATA_SOURCE_STATUS.json`.
- **Funzionalità:** motore `scripts/quality/reliability.py` (56.303 B, 1.450 righe): **5 livelli** (OTTIMA/BUONA/LIMITATA/INSUFFICIENTE/NON DISPONIBILE), regola del componente peggiore, profili per 19 sorgenti con tetti, palette dedicata blu→viola→grigio (`green_used=false`, `risk_palette_distinct=true`), disclaimer «non è probabilità né pericolo», contratto di presentazione §5.4 in `DATA_RELIABILITY_ENGINE.md` §7.
- **Numeri chiave:** snapshot `23:24:14Z`: **OTTIMA 3 · BUONA 7 · LIMITATA 9 · INSUFFICIENTE 0 · NON DISPONIBILE 0** (variazione rispetto alle 23:10Z: 5/6/8 per dati e orologio, non codice — vedi §5). 19/19 sorgenti con `reasons[]` non vuoti.
- **Test:** 37 casi di affidabilità (`test_reliability_engine.py`; 56 con i 19 QC), determinismo byte-identico; gate workflow `embedded_equals_full=true`; run Actions `52636238041` `success` (commit `7a1dc56cdc`).
- **Modifiche:** 5 ADD + 4 MOD (audit.py, catalog.py, data-quality.yml, DATA_SOURCE_STATUS.json); nessun file applicativo/dato/HTML toccato.
- **Stato per componente:** motore, soglie (documento), documentazione, JSON, automazione **COMPLETATO E VERIFICATO**; validazione scientifica delle soglie **IMPLEMENTATO MA NON VALIDATO**; integrazione UI **NON IMPLEMENTATO**; accuratezza previsioni/nowcast **NON IMPLEMENTATO** (fuori scope); copertura continua/pixel satellite **BLOCCATO DA DATI MANCANTI**.
- **Limiti:** UI non integrata; soglie ingegneristiche; accuracy non misurata; copertura non continua; risoluzione non usata; completezza centraline non misurata; freschezza fenomeni non misurabile (no heartbeat); artefatti statici con tetto BUONA; nessuna probabilità; eredita i limiti del QC.

### 2.3 Intervento 3 — §1 Validazione scientifica degli indici — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §1 (presenti):** `docs/SCIENTIFIC_INDEX_AUDIT.md` (46.923 B), `docs/INDEX_FORMULAS.md` (95.696 B, 931 righe), `docs/INDEX_VALIDATION_REPORT.md` (24.826 B).
- **Funzionalità:** catalogo di **44 indici** (`index_catalog.py` 85.889 B, `index_formulas.py`, `index_audit.py`), schede tecniche con formula/unità/fonte/approssimazioni/limiti/`null_reason`, ancore 109/109, audit su 22.032 righe × 306 punti, verifiche numeriche (θe, EHI, SCP, STP, SHIP, SWEAT, geopotenziale, PWAT).
- **Fix reali:** `scripts/radar_engine/phase2/environment.py` — (1) `stp_env`: CIN usata in magnitudine (segno), (2) `wind_profile_nodes`: quote AGL con `elevation` Open-Meteo, scarto livelli sotto il suolo, metadati; `test_environment.py` aggiornato.
- **Numeri chiave:** copertura best_match 100% su CAPE/CIN/LI/livelli/T-vento 850-700-500/PWAT; ECMWF 100% CAPE, 85,3% CIN, 0% LI/livelli/freezing level; 0/22.032 righe con 500 hPa ≥6.000 m; 850 hPa sotto suolo 2.243/22.032 (10,18%) su 36/306 punti; confronti: EHI client max 0,311 vs canonico 0,291; SCP≥1 0/248 vs 17/248; STP mediane 0,205/0,094/0,081; SWEAT cambiato 11.791/22.032 (53,5%); PWAT identico fra modelli 22.032/22.032 (100%, limite del fornitore).
- **Test:** 42 test mirati, 188/188 set allargato, environment 23/23, ancore 109/109, test `.mjs` 13214 PASS.
- **Stato per componente:** catalogo/schede/formule/audit/test **COMPLETATO E VERIFICATO**; fix `environment.stp_env` e `wind_profile_nodes` **COMPLETATO E VERIFICATO** (unit/integration, nessun run radar reale in sessione); validazione scientifica di skill (ROC/PR/F1/POD) **BLOCCATO DA DATI MANCANTI**; parcel CAPE/CIN/LI, LFC/EL/DCAPE **BLOCCATO DA DATI MANCANTI**; etichette client (BRN/shear/SRH/SWEAT, gate EHI, SCP/STP/SHIP, MWPI null, Heat Index null) **NON IMPLEMENTATO** (proposte); Showalter **NON IMPLEMENTATO**.
- **Limiti:** nessuna validazione di skill; snapshot invernale (CAPE max 320 BM / 470 J/kg ECMWF, 0 righe ≥500); HTML non modificato; `environment.py` non eseguito in run reale; citazioni interne non verificate (De Martin, Ingrosso, Miglietta); PWAT ECMWF non indipendente; nessun run browser.

### 2.4 Intervento 4 — §2 Verifica storica del nowcasting — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §2 (presenti):** `docs/NOWCAST_VERIFICATION.md` (33.966 B, aggiornato), `docs/NOWCAST_ARCHIVE_SPEC.md` (19.190 B), `docs/NOWCAST_PERFORMANCE.json` (33.752 B, schema `meteorisk.nowcast_performance/1`).
- **Funzionalità:** `scripts/quality/nowcast_performance.py` (49.304 B, 1.131 righe) estrae metriche dal ledger; `nowcast_archive.py` aggiunge `algorithm_version` (sha256 di `nowcast_field.py`) e `parameters`; `nowcast_verify.py` aggiunge `mae_mmh`/`rmse_mmh` per le righe future.
- **Numeri chiave:** ledger **37 giorni UTC** (2026-11-23T00:25Z → 2026-12-29T22:40Z), 5.390 record/slot; campione verificato **4.724** (+15), 4.690 (+30), 4.693 (+60); **POD/FAR/CSI/bias/FSS** per 3 lead × 3 soglie (es. +15/0,5 mm/h: POD 0,7847, FAR 0,2035, CSI 0,6536, bias 0,9851, FSS 9/25/49 km 0,8302/0,9044/0,9298; +15/5,0: CSI 0,4109; +60/0,5: CSI 0,3853); sweep soglie 0,1→20 mm/h; coerenza 9/9 col file live.
- **Dichiarato non disponibile:** lead **+45** (mai verificato), **+90** operativo (solo backtest statico 24 casi/12 gg), MAE/RMSE storici (0/9.723 righe), ripartizione geografica, persistenza sul ledger.
- **Test:** 16 nuovi + 55 mirati passati; unit test su archive/verify; nessun run reale nuovo del workflow.
- **Modifiche:** 8 file (4 ADD + 4 MOD: `nowcast_verify.py`, `nowcast_archive.py`, `NOWCAST_VERIFICATION.md`, `docs/README.md`); nessun HTML/VERSION/sw.js/workflow/dato.
- **Stato per componente:** estrazione metriche, documenti, modifiche verify/archive, archivio 37 giorni, pari validità **COMPLETATO E VERIFICATO**; lead +45/+90 operativi, MAE/RMSE storici, geografia **BLOCCATO DA DATI MANCANTI**; archivio campo previsto/osservazioni, validazione indipendente, ledger v2 **NON IMPLEMENTATO**.
- **Limiti:** validazione non indipendente (un solo prodotto, nessun holdout), +45/+90 non verificati, MAE/RMSE solo per righe future, nessuna geografia, persistenza assente nel ledger v1, archivio float/oss non conservati, nessun run reale nuovo, test pre-esistente rosso `test_radar_workflow_nowcast_mask.py` non toccato, HTML non modificato.

### 2.5 Intervento 5 — §3 Calibrazione SOI e MESH — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §3 (presenti):** `docs/SOI_CALIBRATION.md` (25.094 B), `docs/MESH_VALIDATION.md` (18.292 B), `docs/SOI_MESH_COMPARISON.md` (10.057 B); extra `docs/SOI_MESH_AUDIT.json` (35.720 B; schema `meteorisk.soi_mesh_audit/1`).
- **Funzionalità/risultati:** SOI v1 mantenuto invariato (0 mismatch su 69 + 1.100 record); componenti misurate (hook >0 0,8%; structure >0 476/1.092; OT >0 0/744; lightning 0/1.100; env 633); **fix coerenza `config.py` env 0,08→0,00** (537/894 record avevano `env` ≈0,0825; effetto su 514/894, media +1,79, max 5); MESH Witt 1998 eq. 1-3,6 verificato (esempio 6,6951 mm; nessuna soglia nel codice; 19,05 mm = 0,75 solo riferimento); archivio 66 gg: 50.021 righe, MESH non-null 21.038 (42,06%), max 48,001 mm, ≥19,05 mm 30 righe (0,143%); etichette METAR 42.391 (488 hail, 309 QC A/B) / estese 44.579 (339 QC A/B); **0 etichette di grandine nella finestra dell'archivio previsioni** (2026-10-23 → 2026-12-28); 6 run di collaudo: 69/69 MESH null `thermal_levels_missing`; SOI↔MESH rho 0,058 (n=21.038), MESH↔VIL density rho 0,837 (n=12.258).
- **Test:** 15 nuovi, 201 mirati, 1.215 radar_engine wide, py_compile OK, audit deterministico.
- **Modifiche:** 8 file (6 ADD + 2 MOD: `config.py`, `docs/README.md`); nessun altro file di codice.
- **Stato per componente:** SOI v1, analisi componenti, fix env, interpretazione, MESH implementazione/confronto Witt, distribuzione/motivi null, etichette METAR, confronto SOI↔MESH **COMPLETATO E VERIFICATO**; calibrazione pesi SOI/SOI v3 e matching/validazione MESH **BLOCCATO DA DATI MANCANTI**; calibrazione/soglia MESH **NON DISPONIBILE**; fusione SOI+MESH/probabilità e UI **NON IMPLEMENTATE**.
- **Limiti:** campione SOI opportunistico (170 file, 1.100 record); SOI v2 post-fix non verificato su run reale; 0 etichette grandine in finestra; etichette estese solo evidenza locale; correlazioni descrittive non indipendenti; UI non modificata.

### 2.6 Intervento 6 — §6 Separazione dei rischi per fenomeno — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §6 (presenti):** `docs/RISK_ENGINE.md` (32.932 B), `docs/RISK_METHODOLOGY.md` (20.769 B); extra `docs/RISK_METHODOLOGY.json` (119.293 B; schema `meteorisk.risk_methodology/1`).
- **Funzionalità/risultati:** inventario pericoli e tabella unica soglie; **6/9 prodotti indipendenti** (Pioggia intensa e Vento+Raffiche accorpati; Grandine fuori dal complessivo); rischio complessivo = massimo spiegato con componente dominante e «Altri rischi»; coerenza mappe per pericolo 1.836/1.836; R² 1.836/1.836; `driverId`/`driverLabel` in UI (per pioggia/raffiche `driverId='risk'` in 210/1.007 casi); geografia 306 punti/107 province (1-7, mediana 3), 180/642 province oltre il punto selezionato; cattura di verifica **disallineata** (7 mismatch R², 12 mismatch livello, 6/13 pericoli mancanti; `risk_skill.json` engine 1.3.2.7; 22 temporali <60); 0 dati esposizione/vulnerabilità; 1 solo disclaimer in Fonti.
- **Test:** 7 nuovi, 69 mirati, 445 PASS `.mjs`, suite completa 2.823 passed / 20 failed preesistenti (identici su base) / 13 skipped; audit deterministico; harness Node `risk_audit_harness.mjs`.
- **Modifiche:** 7 file (6 ADD + `docs/README.md`); nessun HTML/engine/dato.
- **Stato per componente:** inventario, mappe per pericolo, complessivo spiegato, coerenza geografica **COMPLETATO E VERIFICATO**; separazione 6/9 **PARZIALMENTE IMPLEMENTATO**; fenomeno dominante strutturato **IMPLEMENTATO MA NON VALIDATO**; distinzione pericolo/esposizione/vulnerabilità/rischio **PARZIALMENTE IMPLEMENTATA** (solo disclaimer); esposizione/vulnerabilità, percentile/area, coerenza cattura, modifica HTML **NON IMPLEMENTATI**; validazione statistica soglie **BLOCCATO DA DATI MANCANTI**.
- **Limiti:** fotografia singola (00:25Z, 3 giorni, 2 modelli, vista giornaliera); aggregazione sui 306 punti reali (niente IDW); probe sintetici/da store; cattura non corretta; commenti stale nebbia non corretti; HTML non modificato; nessun dato esposizione/vulnerabilità.

### 2.7 Intervento 7 — §7 Confronto simultaneo dei modelli — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §7 (presente):** `docs/MODEL_COMPARISON.md` (45.082 B); extra `docs/MODEL_COMPARISON.json` (176.886 B), `docs/MODEL_COMPARISON_FM2_LIVE.json` (95.056 B); script `scripts/quality/model_comparison.py` (79.000 B), test 13 casi.
- **Numeri chiave:** esistono forecast details 2 modelli + dual, pannello tabellare ECMWF vs GFS, FM2 7 domini, ensemble 7 modelli a punto; mancano mappa affiancata, mappa differenza, grafico multi-modello sovrapposto, ensemble su mappa, verifica storica; copertura ECMWF **19/52 campi** (63,7% celle nulle, 33 campi vuoti), best_match 51/52; FM2 `var_order` 17-41 (7/7 uguali al motore), rendered 16-35 in `italia`; 22 campi confrontabili, 19 senza conversione, 3 con km/h→m/s; 5 nomi diversi; bbox comune ai 7 = D2 (35,59% Italia); 10 valid_times comuni; diff temperature_2m bias +0,661 °C, MAE 1,296, RMSE 1,899, r 0,953; precipitation MAE 0,1438, RMSE 0,4472, r 0,643; precipitation_sum MAE 2,114, RMSE 4,323, r 0,822; CIN r 0,069; visibility/PWAT identici.
- **Test:** 13 nuovi, 179 mirati, suite completa 2.835 passed / 21 failed (20 preesistenti + 1 flake del renderer non toccato) / 13 skipped; audit deterministico.
- **Modifiche:** 6 file (5 ADD + `docs/README.md`); nessun HTML/engine/dato.
- **Stato per componente:** inventario, copertura, unità/nomi/conversioni, geometria, tempi, diff numerico **COMPLETATO E VERIFICATO**; modalità A/B **NON IMPLEMENTATE**; C/D **PARZIALMENTE IMPLEMENTATE**; verifica storica/skill **BLOCCATO DA DATI MANCANTI**; UI/HTML **NON IMPLEMENTATO**.
- **Limiti:** fotografia singola (01:06Z, 3 giorni, 306 punti); ECMWF 19/52 e CIN 14,4%; visibility/PWAT identici (non accordo); testo statico HTML 63,9% vs 63,7% misurato (HTML non toccato); FM2 nessuna mappa affiancata/diff, run asincrone, D2 35,59%; ensemble solo punto; snapshot FM2 datato.

### 2.8 Intervento 8 — §8 Miglioramento del tracking temporalesco — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §8 (presenti):** `docs/TRACKING_ENGINE.md` (48.391 B), `docs/TRACKING_VALIDATION.md` (22.411 B); extra `docs/TRACKING_AUDIT.json` (75.836 B; schema `meteorisk.tracking_audit/1`); script `tracking_audit.py` (73.932 B), 18 test.
- **Numeri chiave:** esiste tracking multi-layer con gate 110 km/h, split/merge intra-run, re-ID, coasting su buco, seed archivio, gate 200 km/h, cono 24 traiettorie, traccia 2 h; manca classificazione 5 classi (**0 occorrenze** nel motore/HTML), qualità/fulmini nel layer celle, disclaimer esplicito, persistenza cross-run split/merge, guardia fisica sull'uid rolling; fixture 1446 celle 49 (2 merge, 2 split, 0 salti, p50 15 min, 25/49 reliable, 3 ref orfani), storm 15 (1 merge, p50 25 min, 15/15 reliable); phase17 45 storm (119 salti >110, max 10.222,9 km/h); registro 31.317 righe / 20.815 id / 1.457 id con salto >50 km; uid cross-run 35 km/5 min = **420 km/h**; gate 200 su 21 casi: valida 0,8376, max validata 189,5 vs raw 12.265,9 km/h; extended 25 casi: continuità 0,585, birth rate 0,116; mixture 82 fair: RMS 38,878 vs 39,773; ID-switch cella→storm 0,3612→0,0422 e 0,3717→0,0082.
- **Test:** 18 nuovi, 177 tracking esistenti, compileall OK, audit deterministico.
- **Modifiche:** 6 file (5 ADD + `docs/README.md`); nessun motore/HTML.
- **Stato per componente:** inventario 8.1, split/merge intra-run, continuità intra-run, validazione misurata **COMPLETATO E VERIFICATO**; relazioni nei file pubblicati **PARZIALMENTE**; continuità cross-run **PARZIALMENTE**; qualità 5 classi nel motore, persistenza cross-run, etichette client **NON IMPLEMENTATI**; proposta qualità 5 classi **IMPLEMENTATO MA NON VALIDATO**; informazioni per cella/cono **PARZIALMENTE**; validazione con ground truth **BLOCCATO DA DATI MANCANTI**.
- **Limiti:** fotografia live 1+1 track (notte); fixture max 30 min; nessuna verità di riferimento; propagazione (G1-G7) non implementata; uid cross-run misurato su sonda sintetica; campione phase17 pre-1.9; proposta qualità non validata.

### 2.9 Intervento 9 — §9 Migliore rappresentazione dell'incertezza — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §9 (presenti):** `docs/UNCERTAINTY_FRAMEWORK.md` (40.559 B), `docs/UNCERTAINTY_VISUALIZATION.md` (22.587 B); extra `docs/UNCERTAINTY_AUDIT.json` (70.301 B; schema `meteorisk.uncertainty_audit/1`); script `uncertainty_audit.py` (89.182 B), 19 test (+90 collegati).
- **Numeri chiave:** tassonomia 7 tipi A-G; nowcast probabilistico 20 membri, 5 soglie, 18 lead, **90/90 WebP**, legenda 101; reliability statica 24 casi/12 gg, 6 orizzonti, bassa da +120, `low_reliability_over_min` 90; live 1.059 casi/6 gg (all'audit; 1.032 nel file al 05:28Z), 9 celle, +90 null; verification 49 casi, 9 celle, 8/9 migliori, delta CSI +0,020985; bias 1,1254/1,1341/1,1085; punti 306×2 modelli×72 h, 52 parametri, celle nulle 1,923%/63,739%; `precipitation_probability` 44.064/44.064; `weathercode` 33,23%/20,15%; `domain_mask` 0,458969 (690.646/1.504.776); `null_reason` 149 (130+14+4+1); palette probabilità vs intensità **27,22** (3/7 <60), vs rischio **20,25** (3/7 <60), affidabilità vs rischio **108,04**; ensemble 200→24, `probability_calibrated=false`.
- **Test:** 19 nuovi, 90 collegati passati, compileall OK, audit deterministico.
- **Modifiche:** 6 file (5 ADD + `docs/README.md`); nessun HTML/motore/workflow.
- **Stato per componente:** tassonomia A-G, inventario misurato, audit JSON, affidabilità di dato (motore), ensemble 20 membri/mappe frequenza, etichettatura «frequenza ensemble, non probabilità calibrata», verifica operativa nowcast/reliability **COMPLETATO E VERIFICATO**; affidabilità del dato esposta per sorgente nel client, spread/percentili nowcast, statistiche ensemble puntuali, ensemble NWP su griglia, palette incertezza **NON IMPLEMENTATI**; calibrazione prospettica **PARZIALMENTE**; incertezza temporale/spaziale/classificazione **BLOCCATO DA DATI MANCANTI**.
- **Limiti:** fotografia notturna/secca (spread_mean 0); backtest archiviati non rieseguiti; nessuna modifica HTML/motore/workflow; modalità API ensemble non misurata; `docs/NOWCAST_RELIABILITY.md` stantio (segnalato U7, non modificato); audit statico; verifica operativa pooled sui pixel, retention 7 gg.

### 2.10 Intervento 10 — §10 Profilo verticale per la neve — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §10 (presenti):** `docs/SNOW_PROFILE_ENGINE.md` (32.625 B), `docs/PRECIPITATION_PHASE_METHOD.md` (22.592 B); extra `docs/SNOW_PROFILE_AUDIT.json` (71.445 B; schema `meteorisk.snow_profile_audit/1`); script `snow_profile.py` (28.381 B) + `snow_profile_audit.py` (71.932 B), 46 test.
- **Numeri chiave:** 22.032 ore-punto per modello (306×72); best_match livelli 100%, ecmwf_ifs 0%; 850 hPa sotto suolo 2.268 ore-punto (38 punti, 28 mai sopra), 700 hPa 72 (1 punto); nodi per profilo 3/2/1 = 19.764/2.196/72; 268/306 punti con 3 livelli in tutte le ore; **227 profili con warm nose (1,03%)**; T max mediana 0,8 °C (p90 2,9, max 6,6), spessore mediano 560,9 m (p90 1.968,8, max 2.390,4); zero termico profilo vs campo n 20.139, |diff| mediana 56,9 m, p90 304,7 m, entro 100 m 66,7%, entro 300 m 89,79%; fase best_match: snow 712, mixed 80, rain 2.978, **uncertain 109** (99 conflitto, 10 warm nose), none 18.153; ecmwf: snow 809, mixed 125, rain 4.835, uncertain 218; incoerenze best_match: T2>0 & SWE>0 56, T2≤0 & precip>0 & SWE=0 34, weathercode neve 827 (SWE=0 106, T2>0 69), SWE>0 & wc non neve 21, mismatch T2/Tw 101; osservato vs stimato: METAR 99/52/0 neve; neve al suolo 4.878/160/143; `snow_est` 0 pixel di precipitazione; etichette verificate 4/4.
- **Test:** 46 nuovi, 192 collegati, suite completa 2.917 passed / 22 failed / 13 skipped (5 dataset-bound per `data/` vuota nella copia di release).
- **Modifiche:** 8 file (7 ADD + `docs/README.md`); nessun HTML/motore/dato.
- **Stato per componente:** inventario, modulo profilo, classificazione con certezza/motivi, audit JSON, documenti, separazione osservato/stimato **COMPLETATO E VERIFICATO**; profilo completo 925/800/600/400 e livelli ECMWF **BLOCCATO DA DATI MANCANTI**; profilo/Tw/fase incerta nel client, filtro sotto-suolo nei consumatori, uso Tw nella quota neve **NON IMPLEMENTATI**; validazione fase vs METAR/neve al suolo, neve granulosa/gelicidio **BLOCCATO DA DATI MANCANTI**.
- **Limiti:** fotografia notturna/asciutta; 3 livelli T e 2 RH solo best_match; Stull 2011 fuori range a RH=100% (890 Tw superficie, 3.533 nodi); nessuna calibrazione soglie 0,5/1,5 °C né snow_fraction 0,5; zero termico confrontato con la stessa fonte; client non modificato.

### 2.11 Intervento 11 — §11 Ottimizzazione dell'esperienza mobile — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §11 (presenti):** `docs/MOBILE_UX_AUDIT.md` (55.795 B), `docs/RESPONSIVE_TESTS.md` (22.036 B); extra `docs/MOBILE_UX_AUDIT.json` (456.493 B; schema `meteorisk.mobile_ux_audit/1`); harness `mobile_audit.py` + `mobile_audit_collect.js` + `mobile_audit_summary.py`, 13 test.
- **Numeri chiave (Edge headless, build locale, 3 pagine × 8 viewport × 24 scenari = 187 misure: Pro 91, Simple 64, Mare 32):** overflow orizzontale Pro 0/91, Simple 0/64, **Mare 5/32** (35 px metodo aperto a 360×640 e 360×800, 5 px a 390×844; 19 px tab Bollettino coste a 360); touch <44 px: Pro home 25/31 (13 <32), Simple 8/16, Mare 55/78; leggibilità <11 px: Pro 145, Simple 39, Mare 322 dt; contrasto: Pro 22/228 (footer 2,36:1), Simple 20/52, Mare 323/1035 (3,58:1); mappa Pro home 360×640 318×243 y=397, controlli 20,5% (390: 14,2%); LIVE sposta la mappa a y=738; prestazioni boot 390: Pro 12.024 KB (11.595 KB = **96,4%** `meteorisk-points.json`), 3.444 nodi DOM, heap 107,2 MB; Simple 700 KB/302 nodi; Mare 210 KB/1.781 nodi; a11y: 0 controlli senza nome, Pro/Simple 0 landmark e no skip-link, focus Pro 12/14 (mancano `#help-btn`, `#app-mode-select`), Simple/Mare 14/14; help modal OK (ESC e ×); stale 32 h: banner in flusso + badge fisso copre **20,8%** della mappa a 360×640 e **12,3%** a 390×844; `test_mobile_responsive.mjs` rosso (2 errori preesistenti).
- **Test:** 13 nuovi passati; suite completa post-push 2.926 passed / 26 failed (21 preesistenti + 5 dataset-bound `test_snow_profile_audit`) / 13 skipped; 0 fail dei test nuovi.
- **Modifiche:** 8 file (7 ADD + `docs/README.md`); nessun HTML/VERSION/sw.js/workflow/dato.
- **Stato per componente:** audit misurato, documenti, JSON, harness **COMPLETATO E VERIFICATO**; navigazione mobile a schede (solo Mare) **PARZIALMENTE**; navigazione dedicata (barra inferiore, bottom sheet, header compatto), fix CSS overflow/touch/leggibilità/contrasto, fix a11y, ottimizzazione `meteorisk-points.json`, allineamento `test_mobile_responsive.mjs` **NON IMPLEMENTATI** (proposti §5-§6); verifica dispositivo fisico/gesture/screen reader/fps, contrasto su gradienti, daltonismo **NON IMPLEMENTATI**.
- **Limiti:** Edge headless non Safari/iOS, niente gesture reali/VoiceOver/TalkBack/jank; rete esterna bloccata (contenuti API esterni non misurati); contrasto solo sfondi a tinta; tempi indicativi; fix non applicati (release dedicata 1.3.2.28).

### 2.12 Intervento 12 — §12 Integrazione fra gli interventi — **PARZIALMENTE IMPLEMENTATO**

- **Deliverable §12:** `docs/INTEGRAZIONE_INTERVENTI.md` (nessun nome di file richiesto dal §12; documento creato in `docs/`), `docs/DISCIPLINARE_AUDIT.json`, `scripts/quality/disciplinare_audit.py`, `scripts/tests/test_disciplinare_report.py`.
- **Verifica misurata:** catena a 8 anelli: anello 1 (QC) completo verso l'affidabilità; anello 2 (affidabilità) completo nel motore ma **0 consumatori** (0 occorrenze in HTML, 0 nei motori; `docs/` non copiato in `_site`, URL Pages 404); anelli 3-8 con meccanismi locali onesti (nowcast che conserva l'ultimo valido, `source_slot`/lead da slot, `frame_gap_status` stale, `stale/stale_reason` criticità DPC, etichette STIMA, ensemble «non probabilità fisica calibrata», `low_reliability_over_min=90`, Fonti con verifica nowcast live) ma **senza propagazione** del livello di affidabilità né contratto comune; UI 1.3.2.27 con `#stale-banner` (radar >45 min, nowcast >30 min), `#stale-badge` (solo se stale), `#stale-chip` (radar 20 min), `#nowcast-client-badge`; meteo >180 min solo badge, non banner.
- **Esempio radar obsoleto:** passi 1, 3, 4, 5, 6 **PARZIALI** (funzionano localmente ma non sono collegati); passo 2 **PARZIALE** (calcolato in `DATA_RELIABILITY_STATUS.json`, non mostrato né propagato).
- **Freschezza del QC misurata:** al 2026-12-30T05:35Z solo 2 run di `data-quality.yml`, entrambi `workflow_dispatch` (23:03Z, 23:23Z); nessun run schedulato 00:25Z/03:25Z; JSON su `main` del 23:24:14Z (~6 h prima dello snapshot).
- **Proposte (non applicate):** G1 pubblicare riassunto affidabilità su Pages e mostrarlo in Fonti (= P5 di `UNCERTAINTY_VISUALIZATION.md`); G2 soglie di stallo uniche + meteo nel banner; G3 contratto `data_status` nei payload; G4 fallback esplicito uniforme; G5 tracking qualità 5 classi collegata allo stato sorgente; G6 heartbeat fenomeni; G7 palette incertezza + spread/percentili + accordo modelli; G8 stato/incertezza sulle mappe di pericolo e coerenza cattura verifica; G9 automazione QC verificata/fresca e `evaluated_at` in UI; G10 fix mobile/accessibilità 1.3.2.28.
- **Stato per componente:** verifica + documento **COMPLETATO E VERIFICATO**; catena runtime integrata **PARZIALE**; proposte **NON IMPLEMENTATE**; sintesi **PARZIALMENTE IMPLEMENTATO**.

---

## 3. Matrice delle funzionalità — nulla perso (§0, §15, §16)

**Perimetro delle modifiche degli 11 interventi** (verificato sui commit GitHub, `work_next_12_integr/evidence/commits_since_base.json`): **77 file unici** toccati dagli 11 commit di intervento:
- **35 file in `docs/`**: 34 deliverable (24 nuovi nominali + `NOWCAST_VERIFICATION.md` aggiornato + 9 JSON di audit) + `docs/README.md`;
- **24 file in `scripts/quality/`** (nuovi moduli/script di audit);
- **13 file in `scripts/tests/`** (1 test esistente aggiornato `test_environment.py` + 12 test nuovi);
- **4 file di motore modificati in modo additivo/correttivo**: `scripts/radar_engine/phase2/environment.py` (fix segno CIN STP, quote AGL/elevation, scarto livelli sotto suolo), `scripts/radar_engine/config.py` (allineamento `env` 0,00 in `soi_v2`), `scripts/radar_engine/nowcast_verify.py` (`mae_mmh`/`rmse_mmh` additivi), `scripts/radar_engine/nowcast_archive.py` (`algorithm_version`/`parameters` additivi);
- **1 workflow nuovo** `.github/workflows/data-quality.yml` (gli altri workflow non sono stati modificati; il file è stato aggiornato dall'intervento 2 per includere il secondo JSON e i test di affidabilità);
- **2 commit di aggiornamento dati del workflow** (`01c3ab59f7`, `7a1dc56cdc`) che toccano solo `docs/DATA_SOURCE_STATUS.json` e `docs/DATA_RELIABILITY_STATUS.json`.

**Nessun file toccato dagli 11 interventi:** HTML (`mri-light-1.3.2.27.html` — la release 1.3.2.27 è del commit esterno `53a15bb55d`, 23:06Z, 31 file, non uno degli interventi), `VERSION`, `sw.js`, `simple/`, `mare/`, `data/**`, `TODO_1.3.md`, gli altri 25 workflow. Verifica: i 77 path dei commit di intervento non contengono nessuno di questi (elenco completo in §6 e in `docs/DISCIPLINARE_AUDIT.json`).

| Ambito/funzionalità | Prima degli interventi (base 1.3.2.26 / BUILD 289, `cbf966ba`) | Dopo (snapshot 1.3.2.27 / BUILD 290, `26343476`) | Verifica |
| :--- | :--- | :--- | :--- |
| HTML applicativo, UI, pannelli, indici client, layer, modelli, radar/satellite, tracking, dati sperimentali | presenti | **invariati** dagli 11 interventi (0 path HTML/VERSION/sw.js/simple/mare/data nei commit di intervento) | diff dei commit; `git` API; `docs/DISCIPLINARE_AUDIT.json` |
| Indici meteorologici | 44 indici nel client (8 sperimentali + principali) | **44 disponibili, nessuno rimosso**; catalogo/schede + fix engine `environment.py` | `SCIENTIFIC_INDEX_AUDIT.md`, `INDEX_FORMULAS.md` §2-3; test environment/index |
| Layer e prodotti radar/satellitari | VMI, VIL, ETM, SRI, CAPPI, OPERA, nowcast, satellite, fulmini, Doppler | **invariati e funzionanti**; `nowcast.json` ora con `mae_mmh`/`rmse_mmh` (righe future) e archivio con `algorithm_version`/`parameters` (additivi) | test nowcast/archive; nessuna rimozione |
| Tracking | multi-layer, split/merge, re-ID, cono, gate | **invariato** (nessuna modifica al motore; audit e proposta qualità) | `TRACKING_ENGINE.md`, `TRACKING_AUDIT.json` |
| Pannelli di analisi | Fonti & Metodologie, LIVE, Previsioni, Nowcast, Teleconnessioni, Indici sperimentali, Mappa rischi, Mare, Simple | **invariati**; Fonti già includeva la verifica operativa nowcast live (1.3.2.25) | grep HTML; `MOBILE_UX_AUDIT.json` |
| Dati sperimentali | presenti e etichettati | **mantenuti**; etichette STIMA/non calibrato già presenti; nessun dato rimosso o inventato | `UNCERTAINTY_AUDIT.json`, `SNOW_PROFILE_AUDIT.json`, `SOI_MESH_AUDIT.json` |
| Workflow | 25 workflow | **25 invariati + 1 nuovo** `data-quality.yml` (sola lettura, commit dei 2 JSON di stato) | elenco `.github/workflows` (26 file); `yaml.safe_load` dai report |
| `docs/README.md` | indice parziale (17 voci) | aggiornato dagli interventi 3-11; in chiusura aggiunte le 6 voci §4/§5 mancanti + `NOWCAST_VERIFICATION.md` + 2 doc §12 + `DISCIPLINARE_AUDIT.json` | `docs/DISCIPLINARE_AUDIT.json` (`readme_listed`) |
| `TODO_1.3.md`, `VERSION`, `sw.js` | — | **non toccati** (verifica path: 0 occorrenze nei 77 file) | `commits_since_base.json` |
| Test esistenti | suite Python + 25 `.mjs` | **nessuna rimozione**; 1 test esistente aggiornato (`test_environment.py`) per i fix; 12 file di test nuovi | report 1-11 §8; suite completa 2.926 passed / 26 failed (21 preesistenti + 5 dataset-bound) / 13 skipped al post-push 11 |
| Nuovi deliverable | — | 25/25 nominali + 9 JSON extra + 2 doc chiusura + 1 audit JSON | §4; `python -m scripts.quality.disciplinare_audit --check` |

**Esito:** **nessuna funzionalità originale rimossa o semplificata**; le uniche modifiche a codice esistente sono i 4 file di motore (2 fix di correttezza, 2 campi additivi), 1 test aggiornato e i JSON di stato rigenerati dal workflow. Le 1.3.2.27 (banner staleness in flusso, igiene UI) e le altre modifiche client sono di commit esterni (`53a15bb55d`, `ce1e998c03`), non degli interventi del disciplinare.

---

## 4. Verifica finale

### 4.1 Audit dei 25 deliverable nominali (tutti presenti, 25/25)

| Sez. | File in `docs/` | Byte | sha256 (16 hex) | Righe | Presente | In `docs/README.md` |
| :--- | :--- | ---: | :--- | ---: | :---: | :---: |
| 1 | `SCIENTIFIC_INDEX_AUDIT.md` | 46.923 | `eb33aed0e87ac045` | 318 | sì | sì |
| 1 | `INDEX_FORMULAS.md` | 95.696 | `cf7efa328a8ccb38` | 931 | sì | sì |
| 1 | `INDEX_VALIDATION_REPORT.md` | 24.826 | `cac7bdb484cd6907` | 236 | sì | sì |
| 2 | `NOWCAST_VERIFICATION.md` | 33.966 | `0e31146b59843682` | 563 | sì | sì (aggiunto in chiusura) |
| 2 | `NOWCAST_ARCHIVE_SPEC.md` | 19.190 | `4958bb3678af86db` | 283 | sì | sì |
| 2 | `NOWCAST_PERFORMANCE.json` | 33.752 | `2d8a0a8ed9ec554e` | 1.364 | sì | sì |
| 3 | `SOI_CALIBRATION.md` | 25.094 | `f98db176646912aa` | 423 | sì | sì |
| 3 | `MESH_VALIDATION.md` | 18.292 | `27320a2a156ba6ba` | 303 | sì | sì |
| 3 | `SOI_MESH_COMPARISON.md` | 10.057 | `1e1963faa3d8d2fb` | 173 | sì | sì |
| 4 | `DATA_QUALITY_ENGINE.md` | 36.739 | `98b2155751c9fa4b` | 356 | sì | sì (aggiunto in chiusura) |
| 4 | `DATASET_AUDIT.md` | 24.500 | `5ae234b101684b17` | 210 | sì | sì (aggiunto in chiusura) |
| 4 | `DATA_SOURCE_STATUS.json` | 150.021 | `a275e3a69a00af3d` | 5.440 | sì | sì (aggiunto in chiusura) |
| 5 | `DATA_RELIABILITY_ENGINE.md` | 28.415 | `ea61a5efa3b8e898` | 333 | sì | sì (aggiunto in chiusura) |
| 5 | `RELIABILITY_THRESHOLDS.md` | 17.895 | `5f7705d84eb2d3ff` | 232 | sì | sì (aggiunto in chiusura) |
| 6 | `RISK_ENGINE.md` | 32.932 | `0266b86e544200df` | 496 | sì | sì |
| 6 | `RISK_METHODOLOGY.md` | 20.769 | `72245e564d8c9b22` | 329 | sì | sì |
| 7 | `MODEL_COMPARISON.md` | 45.082 | `0c43b45b404e4d8d` | 740 | sì | sì |
| 8 | `TRACKING_ENGINE.md` | 48.391 | `9ab165f20e320cc3` | 739 | sì | sì |
| 8 | `TRACKING_VALIDATION.md` | 22.411 | `c67b49883a9ea128` | 431 | sì | sì |
| 9 | `UNCERTAINTY_FRAMEWORK.md` | 40.559 | `cb1ef4bd92988b6e` | 577 | sì | sì |
| 9 | `UNCERTAINTY_VISUALIZATION.md` | 22.587 | `fca94f678bb5dfe3` | 319 | sì | sì |
| 10 | `SNOW_PROFILE_ENGINE.md` | 32.625 | `b27894bc26cc9515` | 455 | sì | sì |
| 10 | `PRECIPITATION_PHASE_METHOD.md` | 22.592 | `56a92f54b5e6312b` | 354 | sì | sì |
| 11 | `MOBILE_UX_AUDIT.md` | 55.795 | `d053176b207840a7` | 787 | sì | sì |
| 11 | `RESPONSIVE_TESTS.md` | 22.036 | `2866fab819837dff` | 352 | sì | sì |

**Mancanti: 0.** **Rinominati: 0.** **Vuoti: 0.** I due file rigenerati dal workflow (`DATA_SOURCE_STATUS.json`, `DATA_RELIABILITY_STATUS.json`) hanno sha256 aggiornato rispetto al push (contenuto di stato, non documento).

### 4.2 Deliverable aggiuntivi (extra rispetto ai 25 nominali) e indice README

| File in `docs/` | Byte | sha256 (16 hex) | Sez. | Nota |
| :--- | ---: | :--- | :--- | :--- |
| `DATA_RELIABILITY_STATUS.json` | 105.488 | `8b8c01099b15aa1c` | §5 | output macchina del motore affidabilità (aggiornato dal workflow) |
| `SOI_MESH_AUDIT.json` | 35.720 | `a061196bd4025b60` | §3 | audit macchina SOI/MESH |
| `RISK_METHODOLOGY.json` | 119.293 | `5ca9c9e5516bdf34` | §6 | audit macchina rischi |
| `MODEL_COMPARISON.json` | 176.886 | `161272b8497a5f0d` | §7 | audit macchina confronto modelli |
| `MODEL_COMPARISON_FM2_LIVE.json` | 95.056 | `f671d03517233ffb` | §7 | snapshot FM2 di input |
| `TRACKING_AUDIT.json` | 75.836 | `8fc4d5d811f0084e` | §8 | audit macchina tracking |
| `UNCERTAINTY_AUDIT.json` | 70.301 | `155eceeed18792cc` | §9 | audit macchina incertezza |
| `SNOW_PROFILE_AUDIT.json` | 71.445 | `79c19af6ee144921` | §10 | audit macchina neve/fase |
| `MOBILE_UX_AUDIT.json` | 456.493 | `876a151310f6887b` | §11 | audit macchina mobile |
| `INTEGRAZIONE_INTERVENTI.md` | (nuovo) | (vedi audit JSON) | §12 | documento di integrazione |
| `DISCIPLINARE_REPORT.md` | (questo) | (vedi audit JSON) | §14-16 | report conclusivo |
| `DISCIPLINARE_AUDIT.json` | (generato) | — | §14 | audit macchina dei deliverable e della coerenza |

**README:** prima della chiusura mancavano dall'indice `docs/README.md` le voci §4/§5 (`DATA_QUALITY_ENGINE.md`, `DATASET_AUDIT.md`, `DATA_SOURCE_STATUS.json`, `DATA_RELIABILITY_ENGINE.md`, `RELIABILITY_THRESHOLDS.md`, `DATA_RELIABILITY_STATUS.json`) e `NOWCAST_VERIFICATION.md` (preesistente, modificato dall'intervento 4): **corrette in questo intervento** (rinomina/alias non necessari: i nomi dei file coincidono con quelli richiesti dal disciplinare). Aggiunte anche le voci di `INTEGRAZIONE_INTERVENTI.md`, `DISCIPLINARE_REPORT.md`, `DISCIPLINARE_AUDIT.json`. Restano omessi dal README (come già nello snapshot base) documenti storici/preesistenti non richiesti dal disciplinare (es. `NOWCAST_*.md` storici, `METODI_VALIDATI_SEVERO.md`, `VALIDAZIONE_*.md`): omissione preesistente, dichiarata, non introdotta dagli interventi.

### 4.3 Coerenza tra i documenti: controlli e discrepanze dichiarate

**Controlli automatici** (`scripts/quality/disciplinare_audit.py`, in `docs/DISCIPLINARE_AUDIT.json`):
- 25/25 nominali presenti, non vuoti, JSON validi;
- `DATA_SOURCE_STATUS.json`: schema, 19 sorgenti, 265 check, somme `by_status`=19 e `checks_by_status`=265, `reliability.summary` = `DATA_RELIABILITY_STATUS.summary`, 19 livelli ammessi;
- `DATA_RELIABILITY_STATUS.json`: 19 sorgenti, 5 livelli ammessi, somma 19, ogni sorgente con `reasons` non vuoto, `palette.green_used=false` e `risk_palette_distinct=true`;
- `NOWCAST_PERFORMANCE.json`: 37 file/leads 15/30/60, casi verificati +15 = 4.724, CSI 0,5 mm/h +15 = 0,6536 (coerenti con `NOWCAST_VERIFICATION.md`);
- `MOBILE_UX_AUDIT.json`: 91+64+32 = 187 misure, overflow Mare 5/32;
- documenti §12/§14: 8 anelli, 6 passi dell'esempio radar, stati §14 ammessi, nessuna voce «COMPLETATO E VERIFICATO» senza test dichiarati;
- `docs/README.md` elenca tutti i 25 nominali + i 12 file extra/chiusura.

**Discrepanze trovate (tutte dichiarate e riconciliate):**

1. **`DATA_RELIABILITY_ENGINE.md` §8 (snapshot 23:10Z) vs JSON su `main` (23:24:14Z):** il documento riporta OTTIMA 5 · BUONA 6 · LIMITATA 8 e QC 239 PASS/15 INFO/10 WARN; il JSON aggiornato dal workflow 14 minuti dopo riporta **3/7/9** e **240 PASS/15 INFO/9 WARN**. Non è una contraddizione: sono due istantanee a orari diversi (dichiarato nel report dell'intervento 2 §9.2); il documento cita lo snapshot 23:10Z e il JSON è la fotografia più recente. Il controllo di coerenza del workflow verifica `embedded_equals_full` fra i due JSON.
2. **Testo statico HTML «ECMWF 19/52 coperti, 63,9% celle nulle» vs `MODEL_COMPARISON.md` 63,7%:** discrepanza di 0,2 punti percentuali; HTML non modificato in questo ciclo (proposto il fix nella release 1.3.2.28, §7 di `INTEGRAZIONE_INTERVENTI.md`/G10 o fix testuale).
3. **`NOWCAST_PERFORMANCE.json` / `UNCERTAINTY_VISUALIZATION.md`:** i casi del file live (`nowcast_reliability_live.json`) cambiano nel tempo (1.032 casi/6 giorni al 05:28Z; 1.059 al momento dell'audit dell'intervento 9); sono istantanee dichiarate con `measured_on`, non contraddizioni.
4. **Intervento 11:** numero canonico **187 misure** (Pro 91 + Simple 64 + Mare 32) nei documenti e nel JSON; il messaggio di commit del push cita «184» (refuso nel solo messaggio di commit, non nei deliverable). Prendere 187 come valore di riferimento.
5. **`NOWCAST_VERIFICATION.md`** era preesistente e aggiornato dall'intervento 4; non era elencato in `docs/README.md` (vizio preesistente, corretto in chiusura).
6. **Freschezza dei JSON di stato:** `DATA_SOURCE_STATUS.json`/`DATA_RELIABILITY_STATUS.json` su `main` hanno `generated_at 2026-12-29T23:24:14Z`, ~6 h prima dello snapshot di chiusura; al 05:35Z risultano solo 2 run di `data-quality.yml` (entrambi `workflow_dispatch`), nessun run schedulato. Non è una contraddizione documentale ma una limitazione operativa misurata (proposta G9).
7. **`docs/NOWCAST_RELIABILITY.md`** resta disallineato dal JSON (gap U7 dell'intervento 9, dichiarato e non corretto per non toccare documentazione di altro intervento).
8. **Test snapshot-bound (preesistenti, misurati in chiusura):** la suite mirata dei 12 file di test nuovi + `test_environment.py` + `test_disciplinare_report.py` dà **246 passed, 6 failed, 1 skipped** (148,9 s) sul build di chiusura. I 6 failed sono assert su numeri dell'istantanea di audit confrontati con i dati live, cambiati dopo l'audit: `test_model_comparison.py::test_diff_stats` (bias 0,6606 atteso vs 0,6587 live), `test_snow_profile_audit.py` (5: 850 hPa sotto suolo 2268→2263, `snow_est` precip_pixels 0→40, crossing 1893/19912/227→1886/…/214, precip_hours 3879→3635, stazioni fresche 52→53). Non sono causati da questo intervento (nessun file di quei test è stato toccato) e sono la stessa fragilità già vista nella suite completa (`test_snow_profile_audit` dataset-bound); il test di chiusura `test_disciplinare_report.py` passa **9/9** e `disciplinare_audit` **21/21**. Correzione consigliata (fuori perimetro): rendere i test parametrici rispetto al JSON di audit o congelare i dati fixture.

---

## 5. Condizioni finali (§15) — verifica

| Condizione §15 | Esito | Evidenza |
| :--- | :---: | :--- |
| Nessuna perdita delle funzionalità originali | **rispettata** | 0 path HTML/VERSION/sw.js/simple/mare/data/engine funzionale rimossi; 77 file degli interventi: 35 doc, 24 quality, 13 test, 4 engine (2 fix + 2 campi additivi), 1 workflow; §3 |
| Nessuna riduzione arbitraria degli strumenti | **rispettata** | 44 indici disponibili, 7 domini FM2, 2 modelli punti, 25 workflow invariati + 1 nuovo; 0 file di funzionalità rimossi (diff dei commit) |
| Nessuna formula non documentata | **rispettata** | `INDEX_FORMULAS.md` (44 schede), `SCIENTIFIC_INDEX_AUDIT.md`, formule in `MESH_VALIDATION.md` (Witt eq. 1-3,6), `SOI_CALIBRATION.md`, `PRECIPITATION_PHASE_METHOD.md` |
| Nessuna soglia arbitraria presentata come scientifica | **rispettata** | soglie dichiarate ingegneristiche in `RELIABILITY_THRESHOLDS.md`, `SCIENTIFIC_INDEX_AUDIT.md`, `RISK_ENGINE.md`, `TRACKING_ENGINE.md`; `19,05 mm` MESH solo «riferimento ingegneristico» |
| Nessuna probabilità inventata | **rispettata** | `probability: null`, `probability_calibrated: false`, ensemble = «frequenza, non probabilità calibrata»; 0 probabilità in `DATA_RELIABILITY_STATUS.json` |
| Nessun risultato di validazione inventato | **rispettata** | validazioni mancanti dichiarate «BLOCCATO DA DATI MANCANTI» o «VALIDAZIONE NON DISPONIBILE» (nowcast +45/+90/MAE, SOI v3, MESH Italia, skill indici, rischi, tracking, incertezza, neve) |
| Nessuna osservazione artificiale | **rispettata** | nessun dato sintetico pubblicato; fixture/probe solo negli audit e dichiarati; nessun dato rimosso |
| Nessuna confusione fra dato osservato e previsione | **rispettata** | etichette «STIMA — non osservazione», «OSSERVATO dal radar DPC (SRI)», separazione osservato/stimato in `PRECIPITATION_PHASE_METHOD.md`, `NOWCAST_VERIFICATION.md` |
| Nessuna confusione fra pericolo e rischio | **rispettata (con limite dichiarato)** | `RISK_METHODOLOGY.md`: pericolo vs rischio, 0 dati esposizione/vulnerabilità, un disclaimer in Fonti; il rischio complessivo resta «massimo spiegato» di pericoli indicizzati (dichiarato) |
| Nessuna confusione fra qualità del dato e intensità meteorologica | **rispettata** | `DATA_RELIABILITY_STATUS.json`: palette blu-viola-grigio, `green_used=false`, `risk_palette_distinct=true`, disclaimer; nessun campo pericolo/probabilità |
| Nessuna dipendenza dal repository originale | **rispettata** | tutto in `meteoriskitalia-netizen/MeteoRisk-Light-v2`; nessun riferimento operativo al repo dismesso |

---

## 6. File creati/modificati dagli interventi (commit verificati su `main`)

**Commit (dal più vecchio):**

| Intervento | Commit | Data UTC | File | Azione |
| :--- | :--- | :--- | ---: | :--- |
| 1 §4 QC | `bf6971f382` | 2026-12-29T23:02:40Z | 13 | 13 ADD |
| — workflow QC | `01c3ab59f7` | 2026-12-29T23:03:55Z | 1 | DATA_SOURCE_STATUS.json aggiornato dal workflow |
| 2 §5 Affidabilità | `873a63901c` | 2026-12-29T23:23:04Z | 9 | 5 ADD + 4 MOD |
| — workflow QC | `7a1dc56cdc` | 2026-12-29T23:24:17Z | 2 | 2 JSON di stato aggiornati dal workflow |
| 3 §1 Indici | `ad0477d934` | 2026-12-29T23:48:41Z | 10 | 7 ADD + 3 MOD |
| 4 §2 Nowcast | `a9a7c1bbbf` | 2026-12-30T00:10:23Z | 8 | 4 ADD + 4 MOD |
| 5 §3 SOI/MESH | `9b034c707e` | 2026-12-30T00:49:06Z | 8 | 6 ADD + 2 MOD |
| 6 §6 Rischi | `7015b9c3e8` | 2026-12-30T01:12:07Z | 7 | 6 ADD + 1 MOD |
| 7 §7 Modelli | `e4e37bc175` | 2026-12-30T02:05:23Z | 6 | 5 ADD + 1 MOD |
| 8 §8 Tracking | `1f5df80d62` | 2026-12-30T03:00:15Z | 6 | 5 ADD + 1 MOD |
| 9 §9 Incertezza | `f7ec46e2aa` | 2026-12-30T03:33:46Z | 6 | 5 ADD + 1 MOD |
| 10 §10 Neve | `64a0d467c4` | 2026-12-30T04:05:27Z | 8 | 7 ADD + 1 MOD |
| 11 §11 Mobile | `2bfa0df424` | 2026-12-30T05:06:37Z | 8 | 7 ADD + 1 MOD |
| **12 §12 Integrazione** | (commit di questo intervento) | 2026-12-30 | 6 | 5 ADD + 1 MOD (`docs/README.md`); + JSON di audit |

**Elenco dei file degli 11 interventi (77 unici):**

- **Intervento 1 (13):** `scripts/quality/__init__.py`, `checks.py`, `temporal.py`, `physical.py`, `spatial.py`, `coherence.py`, `catalog.py`, `audit.py`; `scripts/tests/test_quality_engine.py`; `.github/workflows/data-quality.yml`; `docs/DATA_QUALITY_ENGINE.md`, `docs/DATASET_AUDIT.md`, `docs/DATA_SOURCE_STATUS.json`.
- **Intervento 2 (9):** `scripts/quality/reliability.py` (ADD), `scripts/tests/test_reliability_engine.py` (ADD), `docs/DATA_RELIABILITY_ENGINE.md` (ADD), `docs/RELIABILITY_THRESHOLDS.md` (ADD), `docs/DATA_RELIABILITY_STATUS.json` (ADD), `scripts/quality/audit.py` (MOD), `scripts/quality/catalog.py` (MOD), `.github/workflows/data-quality.yml` (MOD), `docs/DATA_SOURCE_STATUS.json` (MOD).
- **Intervento 3 (10):** `docs/INDEX_FORMULAS.md`, `docs/INDEX_VALIDATION_REPORT.md`, `docs/SCIENTIFIC_INDEX_AUDIT.md`, `scripts/quality/index_audit.py`, `scripts/quality/index_catalog.py`, `scripts/quality/index_formulas.py`, `scripts/tests/test_index_audit.py` (ADD); `docs/README.md`, `scripts/radar_engine/phase2/environment.py`, `scripts/tests/test_environment.py` (MOD).
- **Intervento 4 (8):** `docs/NOWCAST_ARCHIVE_SPEC.md`, `docs/NOWCAST_PERFORMANCE.json`, `scripts/quality/nowcast_performance.py`, `scripts/tests/test_nowcast_performance.py` (ADD); `docs/NOWCAST_VERIFICATION.md`, `docs/README.md`, `scripts/radar_engine/nowcast_archive.py`, `scripts/radar_engine/nowcast_verify.py` (MOD).
- **Intervento 5 (8):** `docs/SOI_CALIBRATION.md`, `docs/MESH_VALIDATION.md`, `docs/SOI_MESH_COMPARISON.md`, `docs/SOI_MESH_AUDIT.json`, `scripts/quality/soi_mesh_audit.py`, `scripts/tests/test_soi_mesh_audit.py` (ADD); `docs/README.md`, `scripts/radar_engine/config.py` (MOD).
- **Intervento 6 (7):** `docs/RISK_ENGINE.md`, `docs/RISK_METHODOLOGY.md`, `docs/RISK_METHODOLOGY.json`, `scripts/quality/risk_audit.py`, `scripts/quality/risk_audit_harness.mjs`, `scripts/tests/test_risk_audit.py` (ADD); `docs/README.md` (MOD).
- **Intervento 7 (6):** `docs/MODEL_COMPARISON.md`, `docs/MODEL_COMPARISON.json`, `docs/MODEL_COMPARISON_FM2_LIVE.json`, `scripts/quality/model_comparison.py`, `scripts/tests/test_model_comparison.py` (ADD); `docs/README.md` (MOD).
- **Intervento 8 (6):** `docs/TRACKING_ENGINE.md`, `docs/TRACKING_VALIDATION.md`, `docs/TRACKING_AUDIT.json`, `scripts/quality/tracking_audit.py`, `scripts/tests/test_tracking_audit.py` (ADD); `docs/README.md` (MOD).
- **Intervento 9 (6):** `docs/UNCERTAINTY_FRAMEWORK.md`, `docs/UNCERTAINTY_VISUALIZATION.md`, `docs/UNCERTAINTY_AUDIT.json`, `scripts/quality/uncertainty_audit.py`, `scripts/tests/test_uncertainty_audit.py` (ADD); `docs/README.md` (MOD).
- **Intervento 10 (8):** `docs/SNOW_PROFILE_ENGINE.md`, `docs/PRECIPITATION_PHASE_METHOD.md`, `docs/SNOW_PROFILE_AUDIT.json`, `scripts/quality/snow_profile.py`, `scripts/quality/snow_profile_audit.py`, `scripts/tests/test_snow_profile.py`, `scripts/tests/test_snow_profile_audit.py` (ADD); `docs/README.md` (MOD).
- **Intervento 11 (8):** `docs/MOBILE_UX_AUDIT.md`, `docs/RESPONSIVE_TESTS.md`, `docs/MOBILE_UX_AUDIT.json`, `scripts/quality/mobile_audit.py`, `scripts/quality/mobile_audit_collect.js`, `scripts/quality/mobile_audit_summary.py`, `scripts/tests/test_mobile_ux_audit.py` (ADD); `docs/README.md` (MOD).
- **Intervento 12 (6):** `docs/INTEGRAZIONE_INTERVENTI.md`, `docs/DISCIPLINARE_REPORT.md`, `docs/DISCIPLINARE_AUDIT.json`, `scripts/quality/disciplinare_audit.py`, `scripts/tests/test_disciplinare_report.py` (ADD); `docs/README.md` (MOD).

**Fuori perimetro (commit esterni nello stesso periodo, non attribuibili agli 11 interventi):** `53a15bb55d` e `ce1e998c03` (fix client 1.3.2.27, 31+29 file, inclusi HTML/VERSION/sw.js), commit `chore(data|radar|stations|marine|hydro|meso)` dei workflow dati. Sono dichiarati per non attribuire erroneamente agli interventi modifiche che non sono loro.

---

## 7. Ciclo in 10 passi (§16) — mappatura complessiva

| Passo §16 | Dove è stato fatto (interventi 1-11 + §12) | Evidenza |
| ---: | :--- | :--- |
| 1. Analizza il sistema esistente | ogni report §1 (stato iniziale misurato su snapshot base) | `work_next_*/REPORT.md` §1; `evidence/*` |
| 2. Identifica i problemi | ogni report §2 con numeri misurati | es. 753.285 celle nulle, 0 etichette grandine, 420 km/h uid, 187 misure mobile |
| 3. Definisci la metodologia | ogni report §3-§4 + documenti di metodo | `INDEX_FORMULAS.md`, `MESH_VALIDATION.md`, `RISK_METHODOLOGY.md`, `TRACKING_ENGINE.md`, `UNCERTAINTY_FRAMEWORK.md`, `PRECIPITATION_PHASE_METHOD.md` |
| 4. Verifica le fonti scientifiche | schede con fonti e limiti; fonti non verificate dichiarate | `INDEX_FORMULAS.md`; `SCIENTIFIC_INDEX_AUDIT.md` §10; `MESH_VALIDATION.md` |
| 5. Implementa le modifiche | solo dove sicuro e additivo (4 file engine, 1 workflow, moduli audit/test/doc) | §6; nessuna modifica HTML/VERSION/sw.js |
| 6. Scrivi i test | 12 file di test nuovi + 1 aggiornato | §6; 19+37+42+16+15+7+13+18+19+46+13 test per intervento |
| 7. Esegui i test | ogni report §8; suite completa post-push 11: 2.926 passed / 26 failed (21 preesistenti + 5 dataset-bound) / 13 skipped | `work_next_11_mobile/evidence/pytest_full.txt`; `evidence/tests_new_*.txt` di §12 |
| 8. Aggiorna la documentazione | 34 deliverable in `docs/` + README (colmate 7 voci in chiusura) | §4; `docs/DISCIPLINARE_AUDIT.json` |
| 9. Aggiorna la matrice delle funzionalità | ogni report §13; matrice complessiva §3 | `work_next_*/REPORT.md` §13; §3 di questo report |
| 10. Verifica che nulla sia stato perso | matrice §3 + audit path dei 77 file + test | §3; §4.1; `docs/DISCIPLINARE_AUDIT.json` |

---

## 8. Limitazioni complessive e prossimi passi

**Limiti strutturali (comuni, dichiarati):**
1. **Dati mancanti**: etichette di eventi severi allineate (skill indici, MESH Italia, rischi, tracking), livelli di pressione ECMWF e profilo verticale completo, ground truth tracking, esposizione/vulnerabilità, archivio nowcast v2, osservazioni di fase neve. Nessun risultato inventato: gli stati sono «BLOCCATO DA DATI MANCANTI» o «VALIDAZIONE NON DISPONIBILE».
2. **UI non modificata** negli interventi 1-11 (per vincolo): i contratti (affidabilità, incertezza, tracking, neve, mobile) sono documentati e pronti ma non esposti; tutte le proposte di visualizzazione restano da applicare in release dedicate (1.3.2.28+).
3. **Soglie ingegneristiche**: dichiarate come tali e coperte da test; non validate statisticamente.
4. **Audit statici/di artefatti**: non eseguono i motori né il browser; i numeri dipendono dagli snapshot (`generated_from`/sha256).
5. **Freschezza dell'automazione QC**: la cadenza schedulata non è stata osservata nel periodo di chiusura; i JSON possono essere vecchi (mostrare sempre `evaluated_at`).
6. **Mobile**: misure solo in Edge headless, non dispositivo fisico/screen reader/Safari; fix non applicati.

**Prossimi passi ordinati (dettaglio in `INTEGRAZIONE_INTERVENTI.md` §6):**
1. Release 1.3.2.28: G1 (affidabilità del dato su Pages + Fonti), G2 (soglie stallo uniche + meteo nel banner), G9 (automazione QC e `evaluated_at`), G10 (fix mobile/a11y).
2. Contratto comune `data_status` e fallback espliciti (G3, G4) + heartbeat fenomeni (G6).
3. Tracking 5 classi collegato allo stato sorgente (G5) e mappe di pericolo con stato/incertezza + coerenza cattura verifica (G8).
4. Palette incertezza + spread/percentili + accordo modelli (G7).
5. Acquisizione dati per sbloccare le validazioni: etichette severe/ground truth, rianalisi/livelli di pressione, storico nowcast, esposizione/vulnerabilità.

---

## 9. Certificazione e riproducibilità

- **Deliverable nominali:** 25/25 presenti, 0 mancanti (audit `docs/DISCIPLINARE_AUDIT.json`).
- **Report degli interventi:** `work_next_1_qc/REPORT.md` … `work_next_11_mobile/REPORT.md`, `work_next_12_integr/REPORT.md`; evidenze in `work_next_*/evidence/`.
- **Comando di verifica:** `python -m scripts.quality.disciplinare_audit --root . --check` (exit 0 = 25/25 presenti, JSON coerenti, README completo, documenti §12/§14 completi; esito in chiusura **21/21 check OK**); test `python -m pytest scripts/tests/test_disciplinare_report.py -q` (**9/9 passed**).
- **Nessun push force, nessun commit su branch diversi da `main`; nessuna modifica a HTML/VERSION/sw.js/TODO_1.3.md/dati.**

---

## Aggiornamento 2026-12-30 — Master Scientific Validation & Quality Assurance (34/34 deliverable)

> Nota aggiunta in coda; il report soprastante resta lo stato di chiusura del disciplinare al client 1.3.2.27.

Il ciclo *Master Scientific Validation & Quality Assurance* (snapshot `main` `9bbbe294434bf7c5653a3b05f59b80a0ad9c3`, client 1.3.2.33 BUILD 296) ha prodotto i 10 deliverable che completano il set di **34/34** documenti del Master (§3–§14 + §21): `SOI_VALIDATION_REPORT.md`, `SOI_VERSION_COMPARISON.md`, `MESH_DATA_QUALITY.md`, `MESH_COMPARISON.json`, `MODEL_DATA_COVERAGE.md`, `METEORISK_FINAL_AUDIT.md`, `CHANGELOG.md`, `REGRESSION_TEST_REPORT.md`, `SCIENTIFIC_VALIDATION_STATUS.json`, `FEATURE_PRESERVATION_REPORT.md` (i 24 preesistenti sono elencati in `scripts/quality/disciplinare_audit.py`, dict `SCIENTIFIC`).

- `scripts/quality/disciplinare_audit.py`: aggiunti `SCIENTIFIC` (34 file), 2 schemi JSON attesi (`MESH_COMPARISON.json`, `SCIENTIFIC_VALIDATION_STATUS.json`), 4 stati §17 ammessi, 6 nuovi check (`scientific_34_presenti`, `scientific_readme_elenca`, `scientific_eol_lf_senza_bom`, `scientific_json_validi`, `scientific_json_schema`, `scientific_validation_status`) e il blocco `scientific_deliverables` in `docs/DISCIPLINARE_AUDIT.json`; i check dei 25 nominali restano invariati.
- `scripts/tests/test_disciplinare_report.py`: aggiunti `test_scientific_34_deliverable` e `test_scientific_rileva_mancante`.
- `docs/UNCERTAINTY_VISUALIZATION.md`, `docs/UNCERTAINTY_FRAMEWORK.md`, `docs/INTEGRAZIONE_INTERVENTI.md`: sezione «Aggiornamento 2026-12-30» in coda (le affermazioni «0 consumatori / 404» e «G1–G10 non implementate» sono superate: vedi i documenti).
- `docs/README.md`: aggiunte le 10 voci.
- **Nessuna modifica a HTML, `VERSION`, `sw.js`, workflow, dati, test `.mjs`, `TODO_1.3.md`.**

Stato §17 al 2026-12-30 in `docs/SCIENTIFIC_VALIDATION_STATUS.json`: 21 aree, **0 VALIDATO**, 14 IMPLEMENTATO NON VALIDATO, 3 SPERIMENTALE, 4 NON DISPONIBILE. Test misurati: suite `.mjs` 103 file → 90 PASS / 13 FAIL (preesistenti, stessi nomi); check statici (`compileall`, YAML 26/26, `node --check sw.js`, `test_html_js_syntax`) OK; suite pytest completa non ri-misurata (ultima misura 1.3.2.27: 2.926 passed / 26 failed / 13 skipped) — dettaglio in `docs/REGRESSION_TEST_REPORT.md`.
