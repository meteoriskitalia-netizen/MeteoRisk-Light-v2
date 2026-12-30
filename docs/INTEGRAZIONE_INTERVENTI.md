# INTEGRAZIONE FRA I DIECI INTERVENTI — Verifica della catena QC → affidabilità → elaborazione → indici → incertezza → previsioni → mappe di pericolo → UI (§12)

**Data:** 2026-12-30 (UTC).
**Mandato:** §12 *Integrazione fra i dieci interventi* del *Disciplinare tecnico-scientifico degli interventi prioritari* («MeteoRisk Italia Next» = MeteoRisk Light, repo `meteoriskitalia-netizen/MeteoRisk-Light-v2`).
**Snapshot valutato:** `main` `26343476e411ffdc836c6e4c8885622e691ea1c2` (2026-12-30T05:29:33Z, tree `18524fb4afad30887a756e02609f8b5365c2968c`, 1.392 file, tarball 55.652.437 B, sha256 `ee0bbd2dd54742e6…`). Client **1.3.2.27 (BUILD 290)**, HTML `mri-light-1.3.2.27.html` 5.403.226 B / 57.025 righe, `simple/index.html` 221.076 B, `mare/index.html` 73.926 B.
**Natura di questo documento:** verifica e mappa dei flussi; **nessuna modifica** a HTML, `VERSION`, `sw.js`, workflow, dati o motori in questo intervento. Le proposte sono dichiarate come tali e non applicate.
**Evidenze riproducibili:** `work_next_12_integr/evidence/` (grep, commit, push, verifica), `docs/DISCIPLINARE_AUDIT.json`.

---

## 1. Cosa chiede il §12 e come è stato verificato

Il §12 chiede che gli interventi **non siano sistemi isolati** ma condividano una struttura comune lungo la catena:

```
CONTROLLO QUALITÀ → AFFIDABILITÀ DEL DATO → ELABORAZIONE METEOROLOGICA → INDICI E ALGORITMI
→ INCERTEZZA → PRODOTTI PREVISIONALI → MAPPE DI PERICOLO → INTERFACCIA
```

e fornisce l'esempio pratico del **radar obsoleto** (6 passi: QC rileva il ritardo → l'affidabilità segnala una limitazione → il nowcasting riceve la qualità della sorgente → il tracking segnala la possibile perdita di affidabilità → la mappa continua a funzionare ma mostra l'avvertenza → l'utente non riceve una falsa impressione di precisione).

**Metodo (misurato, non stimato):**

1. Lettura dei 12 deliverable di intervento e dei loro JSON; conta delle occorrenze dei file di stato QC/affidabilità nei consumatori (HTML, motori, workflow).
2. Verifica HTTP delle URL Pages per i due JSON di stato; lettura di `deploy-pages.yml` (cosa finisce in `_site`).
3. Lettura del codice client 1.3.2.27 (`#stale-banner`, `#stale-badge`, `#stale-chip`, `#nowcast-client-badge`, `nowcastLowReliability`, pannello Fonti) e dei motori (`nowcast_frame.py`, `latest.json`, `nowcast.json`, `tracking.py`, `config.py`).
4. Lettura dei file di stato reali su `main` (`docs/DATA_SOURCE_STATUS.json`, `docs/DATA_RELIABILITY_STATUS.json`, `data/radar/latest.json`, `data/radar/nowcast.json`, `data/radar/nowcast_reliability_live.json`, `data/latest/metadata.json`).
5. Controllo dei run del workflow `data-quality.yml` via API GitHub al 2026-12-30T05:35Z.
6. Commit dei push: `work_next_12_integr/evidence/commits_since_base.json` (303 commit dal 2026-12-29T22:00Z; 11 commit dei push + 2 commit del workflow).

**Tre concetti diversi, da non confondere (regola del §5 e del §9):**

| Concetto | Cosa misura | Dove vive oggi | NON è |
| :--- | :--- | :--- | :--- |
| Affidabilità del dato (§5) | qualità tecnica del dato: freschezza, completezza, fallback, integrità | `docs/DATA_RELIABILITY_STATUS.json` (5 livelli) | probabilità, pericolo, skill di previsione |
| Affidabilità/skill del nowcast (§2/§9) | POD/FAR/CSI/bias vs persistenza | `nowcast.json` (`verification`, `leads[].reliability`), `data/radar/nowcast_reliability_live.json` | qualità del dato di sorgente |
| Incertezza (§9) | variabilità/dispersione (ensemble 20 membri, frequenza non calibrata) | `nowcast.json` (`ensemble`, `probability = frequenza`) | probabilità calibrata o pericolo |

---

## 2. Mappa dei flussi: cosa passa (e cosa no) fra gli anelli

| # | Anello | Cosa produce (misurato) | Chi lo consuma oggi | Collegamento all'anello successivo |
| ---: | :--- | :--- | :--- | :--- |
| 1 | **Controllo qualità** (§4) | `scripts/quality/` (19 sorgenti, 265 check), `docs/DATA_SOURCE_STATUS.json` aggiornato dal workflow `data-quality.yml` (test + gate + commit) | il motore di affidabilità (`scripts/quality/reliability.py`), `scripts/quality/uncertainty_audit.py` (lettura statica) | **sì, verso 2** (l'affidabilità è calcolata dai check QC). Nessun produttore legge il QC; nessun gate a monte; non pubblicato su Pages |
| 2 | **Affidabilità del dato** (§5) | `scripts/quality/reliability.py` (5 livelli), `docs/DATA_RELIABILITY_STATUS.json` + sezione `reliability` in `DATA_SOURCE_STATUS.json`, `docs/RELIABILITY_THRESHOLDS.md` | nessun consumatore runtime: 0 occorrenze in HTML, 0 nei motori/workflow; `deploy-pages.yml` non copia `docs/` | **no**: `DATA_RELIABILITY_STATUS.json` non è su Pages (HTTP 404 misurato) e non è letto da alcun prodotto; il contratto UI è pronto in `DATA_RELIABILITY_ENGINE.md` §7 |
| 3 | **Elaborazione meteorologica** | radar engine (`latest.json`: `status`, `data_latency_minutes`, `warnings`, `volume.null_reason`, `fetch_mode`), nowcast (`nowcast.json`: `available`, `null_reason`, `source_slot`, `lead_origin_note`, `verification`), stazioni (`gust_est_*`), forecast (`metadata.json` `generated_at`, `run_info`), criticità DPC (`stale`, `stale_reason`) | il client (letture dirette), il nowcast, il tracking | **parziale**: ogni produttore ha controlli/fallback LOCALI e li dichiara nei propri campi; nessuno riceve il livello di affidabilità (§5) né lo propaga come campo comune |
| 4 | **Indici e algoritmi** | 44 indici catalogati (`INDEX_FORMULAS.md`), fix `environment.py` e `config.py`, `null_reason` in `convective_structures.json`/`nowcast.json`, `rotation_measurable=false`, `cappi_slot_iso`/`slot_mismatch`, `probability_calibrated=false` | client (calcolo indici), pannello indici sperimentali, tracking/SOI | **parziale**: `null_reason` e limiti dichiarati per algoritmo; nessun campo di affidabilità della sorgente; calibrazione SOI/MESH bloccata da dati |
| 5 | **Incertezza** | nowcast ensemble 20 membri (5 soglie × 18 lead = 90 WebP), `low_reliability_over_min=90`, `verification`/`reliability_by_lead`, `nowcast_reliability_live.json`; 7 tipi A-G | client: etichetta «frequenza ensemble, non probabilità fisica calibrata», etichetta «affidabilità bassa» oltre 90 min, sezione live in Fonti (POD/FAR/CSI) | **parziale**: incertezza e skill del nowcast esposte; affidabilità del dato (§5) non esposta; spread/percentili e palette incertezza non implementati (proposte P1-P8) |
| 6 | **Prodotti previsionali** | `meteorisk-points.json` (2 modelli, 306 punti), `metadata.json` (`generated_at`, `run_info`), `validation.json`, derivati (`hourly_extended`, `simple_hourly`, `weekly`, `provinces`) | client (mappe, indici, rischi), Simple, script di audit | **parziale**: il client traccia l'età di `metadata.json` (soglia 180 min, solo badge); nessun `null_reason` per le ~753k celle nulle; ECMWF parziale solo testo statico in Fonti; nessun livello di affidabilità |
| 7 | **Mappe di pericolo** | rischi per fenomeno (11 pubblici + 1 Sviluppo), rischio complessivo spiegato, `risk_skill.json`; criticità DPC (`stale`, `stale_reason`, `zones=[]`); fenomeni (`radar_timestamp`); layer radar/nowcast | client (mappa rischi, layer radar/nowcast, criticità, fenomeni), Simple (blocca la colorazione se `doc.stale`) | **parziale**: radar/nowcast hanno banner di stallo; criticità DPC ha stale dichiarato e rispettato; le mappe di rischio non conoscono lo stato/età del forecast di input; nessuna incertezza sulle mappe |
| 8 | **Interfaccia** | `#stale-banner` (1.3.2.27: radar >45 min, nowcast >30 min, ambra fino al 2×, rosso oltre; in flusso, `role=status`, nascosto da fresco), `#stale-badge` (solo se stale; radar/meteo/nowcast), `#stale-chip` (radar, soglia 20 min), `#nowcast-client-badge` (active/fallback), Fonti (verifica nowcast live, fonti statiche, glossario `null_reason`), etichette STIMA/osservato, «non probabilità fisica calibrata» | utente | **parziale**: mostra lo stallo di radar/nowcast e l'età in badge; NON mostra i 5 livelli di affidabilità né `DATA_RELIABILITY_STATUS.json`, né stato/limitazioni per sorgente, né i fallback dichiarati dal QC; il banner non gestisce il meteo >180 min |

---

## 3. Stato per anello (con evidenze misurate)

Legenda degli stati richiesti dal mandato: **COMPLETATO** = l'anello esiste, è verificato e il collegamento in ingresso/uscita è cablato; **PARZIALE** = l'anello esiste ma il collegamento con l'anello precedente o successivo è solo locale/parziale; **NON IMPLEMENTATO** = assente. (Stato §14 dell'intervento complessivo: §7.)

### 3.1 Anello 1 — Controllo qualità (§4) — **COMPLETATO (motore), collegamento a valle PARZIALE**

**Esiste e verificato:**
- Motore `scripts/quality/` (8 moduli: `checks.py`, `temporal.py`, `physical.py`, `spatial.py`, `coherence.py`, `catalog.py`, `audit.py`, `__init__.py`; ~182 KB), CLI `python -m scripts.quality.audit`, test `scripts/tests/test_quality_engine.py` (19 test).
- 19 sorgenti, 265 check. Snapshot su `main` (`generated_at 2026-12-29T23:24:14Z`): **14 OK, 3 DEGRADED** (`forecast_openmeteo`, `stations_meteohub`, `satellite_engine`), **2 REFERENCE**, 0 STALE/INVALID/MISSING/NOT_COLLECTED; check **240 PASS, 15 INFO, 9 WARN, 0 FAIL, 1 N/A**; fallback attivo dichiarato su `stations_meteohub`, `radar_engine_dpc`, `radar_derived_products`.
- Workflow `.github/workflows/data-quality.yml`: test di entrambi i motori, audit, gate Python su schema/19 sorgenti/somma livelli, commit dei soli `docs/DATA_SOURCE_STATUS.json` + `docs/DATA_RELIABILITY_STATUS.json`. Cadenza dichiarata `25 */3 * * *` + `workflow_dispatch`.
- 47 file valutati, 122.549.096 byte; il motore è di sola lettura sui dati.

**Collegamento in uscita:**
- → anello 2: cablato (`reliability.py` legge lo status QC; sezione `reliability` incorporata in `DATA_SOURCE_STATUS.json`; gate di coerenza nel workflow: `embedded_equals_full`).
- → produttori/workflow: **nessun collegamento**; `--strict` esiste ma non è collegato ai workflow produttori (dichiarato in `DATASET_AUDIT.md`).
- → Pages/UI: **nessun collegamento** (`deploy-pages.yml` copia `data/*`, `client/`, `simple/`, `mare/`, icone, HTML, `sw.js`; non copia `docs/`).

**Freschezza della fotografia (misurata):** al 2026-12-30T05:35Z l'API GitHub riporta per `data-quality.yml` **solo 2 run**, entrambi `workflow_dispatch` (`#2` 23:23:48Z `success`, `#1` 23:03:07Z `success`); i run schedulati delle 00:25Z e 03:25Z **non risultano eseguiti** e i JSON su `main` sono del 23:24:14Z (~6 h prima dello snapshot). Conseguenza: la fotografia QC/affidabilità è un'istantanea **non garantita fresca**; chi la mostra deve sempre esibire `evaluated_at`/`generated_at`.

### 3.2 Anello 2 — Affidabilità del dato (§5) — **PARZIALE**

**Esiste e verificato:**
- `scripts/quality/reliability.py` (56.303 B), 5 livelli (OTTIMA/BUONA/LIMITATA/INSUFFICIENTE/NON DISPONIBILE), regola del componente peggiore, profili per famiglia (modelli, stazioni, radar, satellite, mare, criticità, teleconnessioni, riferimento) con tetti dichiarati; 37 casi di test (`test_reliability_engine.py`); 56 test QC+affidabilità.
- Output: `docs/DATA_RELIABILITY_STATUS.json` (schema `meteorisk.data_reliability_status/1`; 19 sorgenti; campi `level`, `status`, `last_update`, `source`, `reasons[]`, `limitations[]`, `components`, `metrics`; palette dedicata blu→viola→grigio con `green_used=false`, `risk_palette_distinct=true`; disclaimer «non è probabilità né pericolo») + sezione compatta in `docs/DATA_SOURCE_STATUS.json`.
- Snapshot su `main` (`generated_at 2026-12-29T23:24:14Z`): **OTTIMA 3 · BUONA 7 · LIMITATA 9 · INSUFFICIENTE 0 · NON DISPONIBILE 0**. LIMITATA: `forecast_openmeteo`, `stations_meteohub`, `snow_metar`, `radar_engine_dpc`, `radar_availability_opera`, `radar_derived_products`, `satellite_engine`, `phenomena_events`, `synoptic_surface`.
- Documenti `DATA_RELIABILITY_ENGINE.md`, `RELIABILITY_THRESHOLDS.md`; contratto di presentazione §5.4 in `DATA_RELIABILITY_ENGINE.md` §7 (stato, ultimo aggiornamento, fonte, limitazioni, motivazione, testo obbligatorio vicino al badge).

**Collegamento in ingresso:** QC (sì).
**Collegamento in uscita:** **nessuno**.
- `grep` su HTML 1.3.2.27: `DATA_RELIABILITY` = **0 occorrenze**, `DATA_SOURCE_STATUS` = **0 occorrenze**; `affidabilit` = 16 righe (etichette nowcast e changelog, non il livello §5); `reliability` = 36 righe (nowcast reliability/verification e changelog).
- `grep` su `scripts/` (esclusi `scripts/quality/` e `tests/`): nessun riferimento a `DATA_RELIABILITY_STATUS`/`DATA_SOURCE_STATUS`; nessun motore, workflow o client lo legge.
- `deploy-pages.yml`: `docs/` non è copiato in `_site`; verifica HTTP: `https://meteoriskitalia-netizen.github.io/MeteoRisk-Light-v2/docs/DATA_RELIABILITY_STATUS.json` → **404**.
- `UNCERTAINTY_AUDIT.json` (gap U2) misura la stessa cosa: «indicatore affidabilità dato nel client: 0 occorrenze DATA_RELIABILITY».

**Perché è PARZIALE:** motore, soglie, JSON, test e automazione sono completi; la presentazione all'utente (§5.4) e il consumo da parte di prodotti/UI sono **non implementati** (vincolo: HTML non modificato negli interventi 1-11).

### 3.3 Anello 3 — Elaborazione meteorologica — **PARZIALE**

**Cosa c'è (misurato):**
- **Radar engine**: `latest.json` espone `status`, `radar_timestamp`, `data_latency_minutes` (11,9 min allo snapshot), `warnings` (2: `phase2: no candidates`; `volume publish skipped: no CAPPI in this run (ultimo volume valido conservato, non sovrascritto)`), `volume.status/null_reason`, `fetch_mode`, `opera.status/reason`, `doppler_coverage.stale`/`coverage_null_reason`, `tracking_confidence`, `tracking_metrics`. Fallback CAPPI: `fetch_cappi_set` con attesa 120 s, retry 5xx, fallback slot precedente con set completo e campi `cappi_slot_iso`/`cappi_slot_offset_s`/`slot_mismatch`; i livelli di slot diversi vengono scartati.
- **Nowcast** (`nowcast_frame.py`): se il fetch SRI fallisce o arrivano <3 frame → `changed=false`, exit 0, **nessun file toccato** (si conserva l'ultimo prodotto valido); con ≥3 frame pubblica l'esito (anche `available:false` + `null_reason`, es. `no_rain_in_latest_frame`, `motion_unavailable`); i lead sono contati da `source_slot` (`lead_origin_note`), non dall'orologio.
- **Tracking**: `frame_gap_status` vieta il coasting se il frame è `stale` o il contesto manca (`COAST_NULL_STALE_DATA`); `tracking_confidence` per track `full`/`low`; `latest.json` porta i conteggi; proposta qualità 5 classi in `TRACKING_ENGINE.md` §8.4 **non implementata**.
- **Stazioni**: policy di fallback = ultimo valido con il proprio `generated_at`; raffica stimata in campi separati `gust_est_*` (23 stazioni nel QC); QC li dichiara.
- **Forecast**: `metadata.json` `generated_at`, `run_info`, `fetch_timestamps`; se fetch/validazione falliscono resta l'ultimo dataset valido con il `generated_at` originale (nessun campo `fallback` esplicito: il QC deduce dal solo `STALE`).
- **Criticità DPC**: `stale=true`, `stale_reason`, `zones=[]`; Simple non colora se `doc.stale` (righe ~1016, 2287, 2347 di `simple/index.html`); Pro mostra l'avvertenza (`staleTxt`/`status`, ~56747/56805).
- **Fenomeni**: `events.json`/`badges.json` senza heartbeat; no-op guard non distinguibile da un guasto dal file (QC: freschezza `N/A` + INFO; affidabilità LIMITATA per tetto).

**Collegamento:** nessun produttore legge `DATA_SOURCE_STATUS.json` o `DATA_RELIABILITY_STATUS.json`; ognuno ha la propria logica di freschezza/fallback e i propri campi. **Non esiste un campo comune** `source_status`/`reliability_level` negli output di elaborazione.

**Gap:** (a) un solo contratto di stato per prodotto; (b) fallback non uniforme (forecast/stazioni/neve METAR/mare/marine_map non hanno un flag esplicito); (c) il livello §5 non arriva ai prodotti; (d) il QC è post-hoc, non blocca e non avvisa i produttori.

### 3.4 Anello 4 — Indici e algoritmi — **PARZIALE**

**Cosa c'è (misurato):**
- §1: catalogo di **44 indici** (`index_catalog.py`, `INDEX_FORMULAS.md` 95.696 B, 931 righe), `SCIENTIFIC_INDEX_AUDIT.md`, `INDEX_VALIDATION_REPORT.md`; ancore 109/109; fix `environment.py`: (1) `stp_env` usa la magnitudine di CIN (segno), (2) `wind_profile_nodes` quote AGL con `elevation` Open-Meteo, scarto livelli sotto il suolo, metadati; test `test_environment.py` aggiornato (23/23 environment, 188/188 set allargato). Nessuna validazione di skill: bloccata da etichette (dichiarata).
- §3: SOI v1 preservato (1.169/1.169 record ricostruiti, 0 mismatch); SOI v2 `env` 0,08→0,00 (514/894 record cambiati, media +1,79); MESH Witt 1998 verificato (esempio numerico 6,6951 mm; nessuna soglia nel codice; 19,05 mm solo riferimento ingegneristico); archivio 66 gg: 50.021 righe, MESH non-null 21.038 (42,06%), max 48,001 mm; 0 etichette di grandine nella finestra → validazione MESH **bloccata**; SOI↔MESH rho 0,058; MESH↔VIL density rho 0,837.
- Campi di onestà nei payload: `null_reason` (es. `rotation_null_reason: no_radial_velocity_in_dpc_2d_mosaic` in `convective_structures.json`; `wind_profile_incomplete_0_6km`; `nowcast_unavailable`; `motion_unavailable`), `rotation_measurable: false`, `probability` assente/`null`, `probability_calibrated=false` (cono), `cappi_slot_iso`/`slot_mismatch`, `semantics_confirmed=false` (snow_est TEMP), etichette `STIMA — non osservazione`.
- Client: `null_reason` compare nel glossario statico degli indici sperimentali (righe ~3929-3979) e nel messaggio Doppler (`coverage_null_reason`, ~13962); per il resto i valori mancanti sono `n/d`. Il glossario dichiara anche i limiti (ECMWF pressure levels mancanti ecc.).

**Collegamento:** gli algoritmi non consumano il livello §5 né lo stato QC; emettono `null_reason` locali. **Gap:** nessun campo comune `reliability` accanto agli output; `null_reason` non mostrato in modo uniforme (glossario/Doppler sì, altri solo `n/d`); proposte §1 su etichette BRN/shear/SRH/SWEAT, gate EHI, SCP/STP/SHIP, MWPI, Heat Index **non applicate** (HTML non toccato).

### 3.5 Anello 5 — Incertezza — **PARZIALE**

**Cosa c'è (misurato):**
- Tassonomia A-G (`UNCERTAINTY_FRAMEWORK.md`), audit `UNCERTAINTY_AUDIT.json` (19 test + 90 collegati), gap U1-U7; nessuna palette dedicata all'incertezza: distanza RGB minima probabilità↔intensità **27,22** (3/7 stop <60), probabilità↔rischio **20,25** (3/7 <60), affidabilità↔rischio **108,04**; 149 `null_reason` nel nowcast (130+14+4+1).
- Nowcast probabilistico: 20 membri, 5 soglie, 18 lead → 90/90 WebP; legenda client: «Frequenza ensemble (20 membri) >0,5 mm/h — incertezza del moto, non probabilità fisica calibrata» (righe 3681, 3684); `ensemble.limits` nel JSON; `probability` = frequenza, non calibrata.
- Affidabilità del nowcast deterministico: `nowcast.json.verification` (snapshot: status ok, `beats_persistence=true`, 49 casi, CSI medio 0,4994 vs persistenza 0,4784, delta +0,02099, lead ufficiali 15/30/60); `reliability_by_lead` (24 casi/12 giornate, CSI/FSS per lead, `loses_to_persistence_from_min`); `low_reliability_over_min=90` → il client aggiunge «· affidabilità bassa» oltre 90 min (`nowcastLowReliability`, riga ~35015); `nowcastReliabilityForLead` mostra CSI per i lead misurati.
- Pannello Fonti: sezione «Verifica operativa del nowcast» caricata lazy da `data/radar/nowcast_reliability_live.json` (schema `meteorisk.nowcast_reliability_live/1`; snapshot 05:28:20Z: 1.032 casi, 6 giorni, orizzonti 15/30/60/90, variante `no_orog`, persistenza inclusa); NON usa il backtest statico `nowcast_reliability.json` (dichiarato nel commento).
- Cono di tracking: 24 traiettorie simulate, etichetta «non calibrata», `probability_calibrated=false`.

**Gap:** affidabilità del dato (§5) non esposta; spread/percentili nowcast non nel client; statistiche ensemble puntuali complete assenti; ensemble NWP su griglia/mappe assente; palette incertezza assente; incertezza temporale/spaziale e di classificazione bloccata da dati; proposte P1-P8 di `UNCERTAINTY_VISUALIZATION.md` non applicate (inclusa **P5**, che coincide con la prima proposta di §5 qui sotto).

### 3.6 Anello 6 — Prodotti previsionali — **PARZIALE**

**Cosa c'è (misurato):**
- Dataset puntuale: 306 punti, 2 modelli (`best_match`, `ecmwf_ifs`) + `dual` derivato; `metadata.json` `generated_at`, `run_info` (`run_key`, `driver_model`, `run_init_ts`, `run_available_ts`, `fetched_at`), `fetch_timestamps`, `point_count=306`, `province_count=107`; `validation.json` (4.944 check PASS e 0 errori nel QC, ma il validatore accetta i nulli); `meteorisk-points.json` ~11,87 MB.
- QC/affidabilità: `forecast_openmeteo` **DEGRADED / LIMITATA** per 753.285 celle nulle su 2.291.328 (32,88% nel DATASET_AUDIT; 32,83% nel JSON di affidabilità), **34/104 serie interamente nulle** (33 campi ECMWF + `k_index` di `best_match`), 3 RH 101%, 258 visibilità <100 m, unità non dichiarate (convenzione Open-Meteo); coerenza raffica<vento 100/44.064 (max 5,8 km/h). Nel JSON punti **non c'è `null_reason` per cella** (dichiarato in affidabilità: «nulli senza null_reason»).
- Modelli/mappe: `MODEL_COMPARISON` misura ECMWF **19/52 campi** (63,7% celle nulle, 33 campi vuoti), `best_match` 51/52; FM2 7 domini, `var_order` 17-41, rendered 16-35; 10 `valid_times` comuni; diff temperature_2m bias +0,661 °C, MAE 1,296, RMSE 1,899, r 0,953; PWAT/visibility identici fra i modelli (da non usare come accordo).
- Client: `meteo` è tracciato con `metadata.generated_at` e soglia 180 min in `BANNER_THRESHOLDS_MIN`; `render()` lo include nello `staleAny` → `#stale-badge`; **ma `renderBanner()` compone il testo solo per radar e nowcast**: un meteo fermo >180 min mostra il badge fisso, non il banner in flusso. Il testo statico in Fonti dichiara «ECMWF IFS NON copre 33 dei 52 campi orari (19/52 coperti, **63,9%** celle nulle)» contro **63,7%** misurato (§7 mostra la discrepanza; HTML non modificato).

**Gap:** livello di affidabilità del forecast non mostrato; nulli senza motivo per cella; fallback (ultimo dataset valido) non dichiarato nel JSON; banner solo per radar/nowcast; copertura ECMWF parziale solo testo statico.

### 3.7 Anello 7 — Mappe di pericolo — **PARZIALE**

**Cosa c'è (misurato):**
- Rischi per fenomeno: 11 prodotti pubblici + 1 Sviluppo; 6/9 prodotti richiesti indipendenti (Pioggia intensa e Vento+Raffiche accorpati; Grandine fuori dal complessivo); rischio complessivo = massimo spiegato con componente dominante («Altri rischi»); coerenza 1.836/1.836 con le mappe per pericolo (R² 1.836/1.836); 306 punti, 107 province (1-7 punti, mediana 3); 180/642 province oltre il punto selezionato; `driverId`/`driverLabel` in UI.
- `risk_skill.json`: engine 1.3.2.7; cattura di verifica **disallineata** (7 mismatch R², 12 mismatch livello, 6/13 pericoli mancanti); solo temporali osservati (22 < 60); validazione statistica delle soglie **bloccata**.
- Pericolo vs rischio: distinzione documentata; **0 dati di esposizione/vulnerabilità**; un solo disclaimer in Fonti; nessun percentile/area/distribuzione interna.
- Criticità DPC: `stale/stale_reason/zones=[]` rispettato in Simple; in Pro avviso. Fenomeni: `badges.json`/`events.json` con `radar_timestamp`; no heartbeat; affidabilità LIMITATA.
- Radar/nowcast: il layer continua a mostrare l'ultimo dato valido con banner/chip di stallo (vedi 3.8).

**Collegamento:** le mappe di rischio derivano dal forecast puntuale (anello 6) nel client; non conoscono né lo stato QC né il livello §5 del forecast; non c'è un'etichetta di stato/età sull'input della mappa; nessuna mappa di incertezza. `risk_audit` ha misurato anche che i commenti «stale nebbia» in HTML sono 2 e non corretti (non toccati).

**Gap:** stato/incertezza dell'input sulle mappe di pericolo; distinzione pericolo/rischio solo testuale; verifica di rischio disallineata dal motore; dati di esposizione/vulnerabilità assenti.

### 3.8 Anello 8 — Interfaccia — **PARZIALE**

**Cosa c'è (misurato in HTML 1.3.2.27 / BUILD 290):**
- `#stale-banner` (in flusso sopra `.map-card`, `role=status`, `aria-live=polite`, `hidden` da fresco; `data-level=amber|red`): compare se radar `latest.json` >45 min o nowcast `source_slot` >30 min; ambra fino al doppio, rosso oltre; varianti di testo per N1 browser attivo/fallback server. `BANNER_THRESHOLDS_MIN = {radar:45, nowcast:30, meteo:180}`.
- `#stale-badge`: fisso in basso a destra, **compare solo in stato stale** (1.3.2.27), righe «Radar DPC / Dataset meteo / Nowcast: aggiornato X fa»; `render()` lo attiva se QUALSIASI sorgente supera la propria soglia (quindi anche meteo >180 min).
- `#stale-chip`: chip nella riga di status radar, soglia **20 min** (`THRESHOLDS_MIN.radar=20`), verde/ambra/rosso; tooltip con soglia e fonte.
- Nowcast: `#nowcast-client-badge` con stati `active|fallback|ready|computing|off`; etichetta «affidabilità bassa» oltre `low_reliability_over_min` (90); `reanchored`/«ri-ancorato» oltre +30 min; `nowcast.json` `available`/`null_reason` gestiti; sezione Fonti con verifica operativa live (POD/FAR/CSI/bias per lead e soglia, confronto persistenza, casi trascorsi).
- Altro: etichette `STIMA — non osservazione` (rain_intense, snow_est, halo/hail MESH «stima da radar, non segnalazione al suolo»), «Frequenza ensemble … non probabilità fisica calibrata», «Frequenza di 24 traiettorie simulate … non calibrata», glossario `null_reason`, avviso criticità DPC stale, testi statici fonti/limiti (ECMWF 19/52, Doppler 2 radar francesi, SOI non misura la rotazione, nowcast >+30 ri-ancorato).
- Mobile/UX (intervento 11): 187 misure (Pro 91, Simple 64, Mare 32); overflow orizzontale solo Mare (5/32: 35 px e 19 px a 360); touch <44 px Pro home 25/31, Simple 8/16, Mare 55/78; contrasto Pro 22/228, Simple 20/52, Mare 323/1035; badge stale fisso copre **20,8%** della mappa a 360×640 e **12,3%** a 390×844; boot Pro 12.024 KB (96,4% `meteorisk-points.json`).

**Cosa NON c'è (misurato):**
- Nessun badge/pannello dei **5 livelli di affidabilità** (`DATA_RELIABILITY` = 0 occorrenze in HTML; JSON non su Pages, 404); nessun campo `level_color`/palette dedicata in client; nessuna lista `reasons`/`limitations`/`last_update` per sorgente; nessun disclaimer «affidabilità ≠ probabilità né pericolo» vicino a un badge (esiste il testo del nowcast).
- Nessun consumo dei fallback dichiarati dal QC (`stations_meteohub` 23 stazioni con raffica stimata, `radar_engine_dpc` volume conservato, `radar_derived_products` `fetch_frames_fallback`): l'utente vede il dato come gli altri.
- Banner: non copre il meteo >180 min (solo badge); non copre satellite, stazioni, neve, mare, fenomeni; soglia radar doppia (chip 20 min vs banner 45 min).
- Simple e Mare: nessun indicatore di affidabilità del dato; Simple gestisce stale DPC e fallback dichiarati locali; Mare no.
- Problemi di accessibilità/mobile misurati dall'intervento 11 (touch, contrasto, landmark, skip-link, focus) non corretti (proposti per 1.3.2.28).

---

## 4. Esempio guida: radar obsoleto — traccia end-to-end

Scenario: il radar DPC non pubblica nuovi frame oltre la soglia attesa; il file `data/radar/latest.json` conserva l'ultimo `radar_timestamp`; il nowcast conserva o riprova; l'utente apre l'app.

| Passo del §12 | Cosa dovrebbe succedere | Cosa succede oggi (misurato) | Stato |
| ---: | :--- | :--- | :--- |
| 1 | Il controllo qualità identifica il ritardo | `radar_engine_dpc` nel catalogo QC ha `max_age_min=25` e cadenza attesa 10 min: superata la soglia il check di freschezza fallisce → `STALE` in `DATA_SOURCE_STATUS.json`; il livello di affidabilità passa a **INSUFFICIENTE** («dato oltre il limite di freschezza (STALE)»). **Ma** il QC gira ogni 3 h (e al 05:35Z i run schedulati non risultano eseguiti): la fotografia è post-hoc, non istantanea | **PARZIALE** (esiste, non tempestivo né collegato ai produttori) |
| 2 | L'indicatore di affidabilità segnala una limitazione | `docs/DATA_RELIABILITY_STATUS.json` aggiorna `radar_engine_dpc` (level, `reasons`, `limitations`, `last_update`); la sezione `reliability` di `DATA_SOURCE_STATUS.json` è coerente. **Ma** nessun consumatore: non è su Pages (404), HTML non lo nomina, i motori non lo leggono | **PARZIALE** (calcolato, non mostrato né propagato) |
| 3 | Il nowcasting riceve l'informazione sulla qualità della sorgente | Il nowcast **non** riceve alcun campo di qualità (§5). Localmente: `nowcast_frame.py` se il fetch fallisce o arrivano <3 frame non tocca i file (conserva l'ultimo valido); `nowcast.json` mantiene `source_slot` vecchio, i lead sono contati da `source_slot` (nessuna falsa validità), `generated_at` mostra l'ultimo calcolo; `available:false`+`null_reason` se non calcolabile. Il client rileva `nowcast` >30 min → banner | **PARZIALE** (degrado locale onesto; nessuna informazione di qualità condivisa) |
| 4 | Il tracking segnala la possibile perdita di affidabilità | `tracking.py` usa il contesto frame: con frame `stale` vieta il coasting (`COAST_NULL_STALE_DATA`), `tracking_confidence` `full`/`low`; `latest.json` porta `warnings` e `data_latency_minutes`. **Non** c'è un campo «affidabilità del tracking» legato allo stato sorgente né la qualità a 5 classi (proposta §8.4 non implementata); il cono resta disegnato se ci sono track (etichetta «non calibrata», ma non «sorgente in ritardo») | **PARZIALE** |
| 5 | La mappa continua a funzionare, ma visualizza l'avvertenza | Sì per radar e nowcast: il layer mostra l'ultimo dato valido; `#stale-banner` in flusso (radar >45 min) con testo «Dati radar fermi alle HH:MM UTC (X h Y min fa) — il nowcast non è aggiornato» (varianti N1/fallback); `#stale-chip` >20 min; `#stale-badge` fisso. Per le mappe di rischio/forecast: solo badge meteo >180 min (non banner) e nessuno stato sull'input; satellite/stazioni/neve/mare senza indicatore | **PARZIALE** |
| 6 | L'utente non riceve una falsa impressione di precisione | Presenti: etichette STIMA/non osservazione, «frequenza ensemble, non probabilità fisica calibrata», «affidabilità bassa» oltre 90 min, stati fallback N1, nota «>+30 min ri-ancorato», glossario `null_reason`, avviso criticità DPC stale. Assenti: livello di affidabilità del dato (5 livelli), motivi/limitazioni per sorgente, indicazione dei fallback (volume radar conservato, raffica stimata, ecc.) | **PARZIALE** |

**Conclusione dell'esempio:** i passi 1, 3, 4, 5, 6 funzionano **in modo locale e onesto** (nessun dato inventato, nessuna falsa validità temporale, nessun banner da fresco), ma **non sono collegati** fra loro: il passo 1 non alimenta il passo 3/4/5, e il passo 2 non arriva all'utente. La catena esiste come **fotografia asincrona** (`docs/DATA_SOURCE_STATUS.json` + `docs/DATA_RELIABILITY_STATUS.json`) e come **meccanismi locali** dei singoli prodotti, non come flusso unico.

---

## 5. Struttura comune: cosa condividono gli 11 interventi (e cosa manca)

| Intervento | Script di audit (in `scripts/quality/`) | Test | JSON audit (schema) | `status_14` nel JSON | `generated_from` | `limits` | `reproduce` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 §4 QC | `audit.py` + 5 moduli | `test_quality_engine.py` | `DATA_SOURCE_STATUS.json` (`meteorisk.data_quality_status/1`) | no | no | no | no |
| 2 §5 Affidabilità | `reliability.py` | `test_reliability_engine.py` | `DATA_RELIABILITY_STATUS.json` (`meteorisk.data_reliability_status/1`) | no | no | no | no |
| 3 §1 Indici | `index_catalog.py`, `index_formulas.py`, `index_audit.py` | `test_index_audit.py` | — (report MD + ancore) | n/a | n/a | n/a | n/a |
| 4 §2 Nowcast | `nowcast_performance.py` | `test_nowcast_performance.py` | `NOWCAST_PERFORMANCE.json` (`meteorisk.nowcast_performance/1`) | no | no | sì | sì |
| 5 §3 SOI/MESH | `soi_mesh_audit.py` | `test_soi_mesh_audit.py` | `SOI_MESH_AUDIT.json` (`meteorisk.soi_mesh_audit/1`) | sì | no | no | no |
| 6 §6 Rischi | `risk_audit.py` + `risk_audit_harness.mjs` | `test_risk_audit.py` | `RISK_METHODOLOGY.json` (`meteorisk.risk_methodology/1`) | sì | no | no | no |
| 7 §7 Modelli | `model_comparison.py` | `test_model_comparison.py` | `MODEL_COMPARISON.json` (`meteorisk.model_comparison/1`) + `_FM2_LIVE` | sì | sì | sì | sì |
| 8 §8 Tracking | `tracking_audit.py` | `test_tracking_audit.py` | `TRACKING_AUDIT.json` (`meteorisk.tracking_audit/1`) | sì | sì | sì | sì |
| 9 §9 Incertezza | `uncertainty_audit.py` | `test_uncertainty_audit.py` | `UNCERTAINTY_AUDIT.json` (`meteorisk.uncertainty_audit/1`) | sì | sì | sì | sì |
| 10 §10 Neve | `snow_profile.py`, `snow_profile_audit.py` | `test_snow_profile.py`, `test_snow_profile_audit.py` | `SNOW_PROFILE_AUDIT.json` (`meteorisk.snow_profile_audit/1`) | sì | sì | sì | sì |
| 11 §11 Mobile | `mobile_audit.py`, `_collect.js`, `_summary.py` | `test_mobile_ux_audit.py` | `MOBILE_UX_AUDIT.json` (`meteorisk.mobile_ux_audit/1`) | no | sì | no | no |

**Convenzioni condivise (verificate):** tutti gli audit stanno in `scripts/quality/`, i test in `scripts/tests/`, i deliverable in `docs/` con indice `docs/README.md`, ogni JSON ha uno `schema` versionato `meteorisk.*/1`, i report hanno la tabella `Stato §14` con gli stati ammessi, le misure dichiarano snapshot/`generated_from` e limiti. **Mancano** un envelope comune (campi obbligatori `schema`, `generated_at`, `snapshot`, `status_14`, `limits`, `reproduce` in TUTTI i JSON), un registro unico degli audit, e soprattutto un **contratto runtime comune** fra gli audit e i prodotti (l'unico collegamento è QC→affidabilità). Proposta: definire `scripts/quality/audit_contract.py` (o documento) con l'elenco degli 11 audit, schema minimo del JSON, comando di riproduzione e stato §14, e verificarlo con un test; aggiungere i campi mancanti ai 5 JSON che ne sono privi.

---

## 6. Gap e proposte concrete (ordinate per costo/beneficio)

Nessuna di queste proposte è applicata in questo intervento (vincolo: niente HTML/VERSION/sw.js/workflow/dati toccati qui). Ogni proposta dichiara file, costo, rischio, criteri di accettazione.

### G1 — Pubblicare l'affidabilità del dato su Pages e mostrarla in Fonti (P0, costo basso) — coincide con P5 di `UNCERTAINTY_VISUALIZATION.md`
- **Cosa:** esportare un riassunto compatto (o il documento intero, ~105 KB; meglio un riassunto ~15-25 KB con `evaluated_at`, `summary`, `sources[].id/name/level/level_color/level_pattern/reasons/limitations/last_update`) in `data/latest/data_reliability.json` generato da `data-quality.yml` insieme a `DATA_RELIABILITY_STATUS.json`, così finisce in `_site` senza toccare `deploy-pages.yml` (in alternativa: copiare `docs/DATA_RELIABILITY_STATUS.json` in `_site/data/` in `deploy-pages.yml`).
- **Dove:** `.github/workflows/data-quality.yml`, `scripts/quality/reliability.py` (funzione `compact_summary`), HTML pannello Fonti (`#sources-panel`, nuova sezione `#data-reliability-section` lazy), test `.mjs` + test Python.
- **Regole:** palette dedicata blu→viola→grigio, mai verde; mostrare sempre `reasons` e `disclaimer`; mostrare `evaluated_at` (non l'orologio del browser); non usare la parola «sicuro/pericolo».
- **Accettazione:** HTTP 200 su Pages del riassunto; il pannello Fonti mostra 19 righe con livello+motivo+età+fonte+limiti; test che verificano palette distinta e presenza del disclaimer; nessun colore di rischio riusato.

### G2 — Unificare le soglie di stallo e includere il meteo nel banner (P0, costo basso)
- **Cosa:** oggi `#stale-chip` radar = 20 min, `#stale-banner` radar = 45 min, nowcast = 30 min, meteo = 180 min (solo badge). Portare le soglie in un unico posto (es. `data/latest/staleness.json` generato dal QC con `max_age_min` per sorgente) o almeno allineare chip/banner e aggiungere il testo meteo al banner; mostrare nel banner anche lo stato «fotografia QC» (`evaluated_at`).
- **Dove:** HTML (release dedicata 1.3.2.28), `scripts/quality/catalog.py` (soglie già presenti), test `.mjs`.
- **Accettazione:** una sola soglia radar per chip e banner; banner con testo per meteo >180 min; test su fresco/stale/rosso; nessun banner da fresco.

### G3 — Contratto comune `data_status` nei payload dei prodotti (P1, costo medio)
- **Cosa:** aggiungere a `latest.json`, `nowcast.json`, `convective_structures.json`, `meteorisk-points.json`/`metadata.json`, `rain_intense.json`, `snow_est.json` un blocco additivo:
  `"data_status": {"reliability_level": "...", "reliability_reasons": [...], "source_status": "OK|DEGRADED|STALE|...", "evaluated_at": "...", "fallback_active": false, "source_slot": "..."}` — derivato dal documento di affidabilità (per id sorgente) o almeno dai campi locali; **nessuna modifica agli algoritmi**.
- **Dove:** produttori (`scripts/radar_engine/output.py`, `nowcast_frame.py`, `update-weather-data`), un modulo condiviso `scripts/quality/status_contract.py` con mapping id-sorgente→prodotto; test unitari.
- **Accettazione:** ogni payload ha il blocco; il client lo legge e lo mostra accanto al titolo del prodotto (es. «Affidabilità dato: LIMITATA — motivo…», colore dedicato); il QC verifica che il blocco sia coerente con `DATA_RELIABILITY_STATUS.json`; nessun test esistente rotto.

### G4 — Fallback dichiarato in modo uniforme dai produttori (P1, costo medio)
- **Cosa:** il §4.5 chiede che «un fallback non deve essere presentato come dato originale». Oggi il QC deduce il fallback dall'età o da campi sparsi; forecast, centraline, neve METAR, mare, marine_map non hanno un flag esplicito. Aggiungere `"fallback": {"active": bool, "reason": "...", "since": "..."}` (o `null`) a ogni payload; il client mostra un'etichetta «dato conservato dal …» quando attivo.
- **Dove:** produttori (`update-weather-data`, `stations.yml`, `marine*.yml`, `radar_engine/output.py`, `nowcast_frame.py`), `scripts/quality/catalog.py` (check che il flag esista), HTML.
- **Accettazione:** test sintetici per ogni produttore; QC: 0 sorgenti senza flag; UI: badge «fallback» visibile quando attivo (e test che non compaia da fresco).

### G5 — Tracking: qualità a 5 classi e propagazione dello stato sorgente (P1, costo medio-alto)
- **Cosa:** implementare la proposta §8.4 di `TRACKING_ENGINE.md` (G1-G7: qualità per track, etichette, disclaimer «estrapolazione, non previsione completa»), collegandola a `data_status`: se il radar è `STALE`/`INSUFFICIENTE`, la qualità del track non può essere «alta» e il cono va etichettato «sorgente in ritardo».
- **Dove:** `scripts/radar_engine/tracking.py`, `output.py`, `convective_structures.json`, HTML (layer celle/cono), test tracking.
- **Accettazione:** distribuzione misurata della qualità su fixture/registro; test che con frame stale la qualità è declassata e il cono è marcato; nessuna probabilità inventata.

### G6 — Heartbeat dei fenomeni e freschezza misurabile (P1, costo basso)
- **Cosa:** aggiungere `run_at`/`heartbeat` a `data/phenomena/events.json`/`badges.json` (anche in caso di no-op), così il QC misura la freschezza senza i log Actions; rimuovere il tetto LIMITATA da `phenomena_events`.
- **Dove:** `scripts/phenomena/*` (produttore), `scripts/quality/catalog.py` (check), test.
- **Accettazione:** QC `phenomena_events` con età misurabile; livello non più limitato dal tetto «freschezza non misurabile»; test no-op con heartbeat aggiornato.

### G7 — Incertezza visibile: palette dedicata, spread/percentili, accordo modelli (P2, costo medio-alto)
- **Cosa:** applicare P1-P4/P8 di `UNCERTAINTY_VISUALIZATION.md`: palette incertezza separata (distanza RGB >60 da intensità e rischio), statistiche spread/p10/p50/p90 del nowcast nel pannello, statistiche ensemble puntuali complete (mediana/p10/p90/spread), accordo fra modelli mostrato come accordo (non come probabilità), etichetta ovunque «frequenza ensemble, non probabilità calibrata».
- **Dove:** `scripts/radar_engine/nowcast_field.py` (palette/JSON), HTML, test.
- **Accettazione:** test automatici di distanza palette; pannello con statistiche misurate; nessun uso di «probabilità» per la frequenza; `probability_calibrated` resta `false`.

### G8 — Mappe di pericolo: stato dell'input e distinzione pericolo/rischio (P2, costo medio)
- **Cosa:** mostrare su ogni mappa di pericolo lo stato/età dell'input (forecast o radar) e il livello di affidabilità del dato (G1/G3); dichiarare «pericolo» dove mancano esposizione/vulnerabilità (già 0 dati) e non chiamarlo «rischio» senza disclaimer vicino; allineare `risk_skill.json`/cattura di verifica al motore corrente (7 mismatch R², 12 livello, 6/13 pericoli) o spegnere l'etichetta di verifica finché non è coerente.
- **Dove:** HTML mappa rischi, `scripts/risk*` (capture), `risk_audit.py` (test di coerenza).
- **Accettazione:** ogni mappa mostra input+età+livello; test che la cattura di verifica sia coerente col motore o dichiarata non disponibile.

### G9 — Automazione QC/affidabilità verificata e frequente (P2, costo basso)
- **Cosa:** al 05:35Z i run schedulati di `data-quality.yml` non risultano eseguiti e i JSON hanno ~6 h; verificare il cron (o spostare l'audit in un workflow più frequente), aggiungere nel JSON un campo `stale_after`/`next_expected_at` e un check di freschezza del documento stesso; il client mostra `evaluated_at` e segnala se la fotografia è vecchia (>6 h).
- **Dove:** `.github/workflows/data-quality.yml`, `scripts/quality/audit.py`, HTML Fonti.
- **Accettazione:** run schedulato osservato in 24 h; `evaluated_at` visibile in UI; test che con fotografia vecchia il badge lo dichiari.

### G10 — Fix mobile/accessibilità della UI (P2, release 1.3.2.28)
- **Cosa:** dal `MOBILE_UX_AUDIT.md`: overflow Mare (`.coast-top/.wms-top` `minmax(0,1fr)`, tabelle in wrapper), touch target <44 px, contrasto, landmark/skip-link in Pro/Simple, badge stale che copre la mappa (20,8% a 360), `test_mobile_responsive.mjs` rosso; ridurre il peso di `meteorisk-points.json` (11,6 MB al boot, 96,4%).
- **Accettazione:** i criteri di `MOBILE_UX_AUDIT.md` §6 e `RESPONSIVE_TESTS.md` (overflow 0, touch ≥44, contrasto ≥4,5:1, badge non copre la mappa).

### Priorità consigliata
1. **G1 + G2 + G9** (basso costo, chiude il buco «affidabilità non visibile» e allinea le soglie).
2. **G3 + G4 + G6** (contratto comune e fallback espliciti, §4.5).
3. **G5 + G8** (tracking e mappe di pericolo coerenti con lo stato sorgente).
4. **G7 + G10** (incertezza visibile e mobile, release dedicata).

---

## 7. Stato §14 di questo intervento (§12)

| Componente | Stato | Motivo |
| :--- | :--- | :--- |
| Verifica della catena QC→UI (lettura codice, grep, HTTP, JSON, workflow, commit) | **COMPLETATO E VERIFICATO** | misure riproducibili in `work_next_12_integr/evidence/` e `docs/DISCIPLINARE_AUDIT.json`; nessuna stima |
| Documento §12 (questo file) | **COMPLETATO E VERIFICATO** | mappa per anello, esempio radar obsoleto, struttura comune, gap/proposte |
| Catena runtime integrata (affidabilità propagata a nowcast/tracking/mappe/UI) | **PARZIALE** | anelli 1-2 collegati; 2→3/4/5/6/7/8 non cablato; UI mostra solo stallo radar/nowcast e alcune etichette oneste; `DATA_RELIABILITY_STATUS.json` non pubblicato (404) e 0 occorrenze in HTML |
| Proposte G1-G10 | **NON IMPLEMENTATE** | documentate, con file/costo/rischio/accettazione; richiedono modifiche a HTML/workflow/produttori fuori dal perimetro di questo intervento |
| **Sintesi intervento §12** | **PARZIALMENTE IMPLEMENTATO** | verifica e documentazione complete; integrazione runtime non realizzata (proposte pronte) |

---

## 8. Come riprodurre le misure

```powershell
# 1) presenza dei due JSON di stato su main e assenza su Pages (404)
curl.exe -s -o NUL -w "%{http_code}" https://meteoriskitalia-netizen.github.io/MeteoRisk-Light-v2/docs/DATA_RELIABILITY_STATUS.json

# 2) occorrenze nel client 1.3.2.27
Select-String -Path mri-light-1.3.2.27.html -Pattern 'DATA_RELIABILITY|DATA_SOURCE_STATUS'
Select-String -Path mri-light-1.3.2.27.html -Pattern 'stale-banner|stale-badge|stale-chip|nowcastLowReliability'

# 3) consumatori nei motori (deve risultare vuoto fuori da scripts/quality e tests)
Get-ChildItem scripts -Recurse -Include *.py,*.js,*.mjs |
  Where-Object { $_.FullName -notmatch '\\quality\\|\\tests\\' } |
  Select-String -Pattern 'DATA_RELIABILITY_STATUS|DATA_SOURCE_STATUS'

# 4) fotografia QC/affidabilità
python -c "import json; d=json.load(open('docs/DATA_SOURCE_STATUS.json',encoding='utf-8')); print(d['summary']); r=json.load(open('docs/DATA_RELIABILITY_STATUS.json',encoding='utf-8')); print(r['summary'])"

# 5) run del workflow data-quality
gh run list --workflow data-quality.yml --limit 10

# 6) audit dei 25 deliverable e coerenza documenti
python -m scripts.quality.disciplinare_audit --root . --check
```

**Riferimenti incrociati:** `docs/DISCIPLINARE_REPORT.md` (report conclusivo §14-§16), `docs/DATA_RELIABILITY_ENGINE.md` §7 e §9, `docs/DATA_QUALITY_ENGINE.md`, `docs/UNCERTAINTY_VISUALIZATION.md` §2.4 e P5, `docs/TRACKING_ENGINE.md` §8.4, `docs/MOBILE_UX_AUDIT.md` §2-§6, `docs/DISCIPLINARE_AUDIT.json`.
---

## Aggiornamento 2026-12-30 — stato dopo 1.3.2.28–1.3.2.33

> Il documento sopra fotografa la catena al **2026-12-30T05:35Z (client 1.3.2.27)**: in particolare «0 consumatori / 404» per `DATA_RELIABILITY_STATUS.json` e «proposte G1-G10 NON IMPLEMENTATE» sono **superati**. Stato al client **1.3.2.33 (BUILD 296, `main` `9bbbe294434bf7c5653a3b05f59b80a0ad9c3`)**.

### Proposte G1–G10: cosa è stato chiuso

| Proposta | Stato | Release / evidenza |
| :--- | :--- | :--- |
| G1 — affidabilità del dato su Pages e in Fonti | **CHIUSA** | 1.3.2.28: `build_pages_site.sh` copia `docs/DATA_RELIABILITY_STATUS.json` in `_site/data/latest/data_reliability.json`; live 2026-12-30T12:07Z **HTTP 200**, 105.926 B, sha256 `0ec82bcb…`; il client (1.3.2.33) ha `DATA_REL_URL='data/latest/data_reliability.json'`, `DATA_REL_LEVELS` (5 livelli blu→viola→grigio, mai verde), `dataRelBuildHtml` in Fonti (lazy, motivi/età/fonte/limiti/evaluated_at, avviso >6 h) |
| G2 — soglie stallo unificate + meteo nel banner | **CHIUSA** | 1.3.2.28 (soglia radar 45' unica chip/banner, meteo nel banner); 1.3.2.33 (polling globale 5', età nowcast da `generated_at`, banner con pubblicazione e slot) |
| G3 — contratto `data_status` nei payload | **CHIUSA (parziale copertura)** | 1.3.2.29 `scripts/quality/status_contract.py`: `data_status`+`fallback` in radar latest/tracks/structures, nowcast, rain_intense, snow_est, metadata; 1.3.2.30 esteso a satellite, marine*, teleconnections/ao/nao; `meteorisk-points.json`; non tutti i payload |
| G4 — fallback dichiarato uniforme | **CHIUSA (parziale copertura)** | come G3; `fallback` presente nei payload dove il produttore lo pubblica |
| G5 — tracking qualità 5 classi + stato sorgente | **CHIUSA** | 1.3.2.29 `quality_class` in tracks/storm_tracks/strutture, declassamento su sorgente in ritardo, qualità in riga struttura/popup, incertezza cono 4 righe |
| G6 — heartbeat fenomeni | **CHIUSA** | 1.3.2.29 `data/phenomena/heartbeat.json` scritto a ogni run di `phenomena-verify.yml` (live HTTP 200); QC `phenomena_events` misura la freschezza da `heartbeat.run_at` |
| G7 — palette incertezza, spread/percentili, accordo modelli | **CHIUSA (con residui)** | 1.3.2.29 palette dedicata in `nowcast_ensemble.py` (min RGB 70,4 vs intensità, 85,0 vs rischio), spread/p10/p50/p90 nel pannello nowcast, ensemble puntuale mediana/p10/p90/spread, accordo da `MODEL_COMPARISON.json` (pubblicato in `data/latest/model_comparison.json`, live 200, 176.886 B); restano non pubblicati i WebP dedicati spread/percentili e l'ensemble su mappa |
| G8 — stato input mappe di pericolo e Pericolo/Rischio | **CHIUSA (con residui)** | 1.3.2.29 «Pericolo/Rischio», `driverPhenomenon`, definizioni in Fonti, stato/età input; resta il tema coerenza di `risk_skill.json`/cattura di verifica (non misurata in questo ciclo) |
| G9 — freschezza QC e `evaluated_at` in UI | **CHIUSA (con residuo operativo)** | 1.3.2.28 `evaluated_at` in Fonti + avviso fotografia vecchia >6 h; il workflow `data-quality.yml` committa i 2 JSON; la frequenza dei run schedulati non è stata ri-misurata qui |
| G10 — fix mobile/accessibilità | **CHIUSA** | 1.3.2.28 (overflow Mare 0, touch ≥44, font ≥11, contrasto WCAG, skip-link/focus, badge stale nascosto su mobile), 1.3.2.29–30 (barra inferiore, bottom sheet, header compatto, legenda a foglio, tooltip touch), 1.3.2.31 (regole P1 solo ≤767 px: desktop ripristinato) |

### Correzioni puntuali alle affermazioni del documento (storiche)

- «`DATA_RELIABILITY_STATUS.json` … 0 consumatori (0 occorrenze in HTML, 0 nei motori; `docs/` non copiato in `_site`, URL Pages 404)»: **non più vero**. Il documento è pubblicato su Pages come `data/latest/data_reliability.json` (HTTP 200) ed è consumato dal client in Fonti; i **motori** di calcolo continuano a non usarlo come input (0 riferimenti nei moduli di produzione fuori da `scripts/quality`).
- «Proposte G1–G10 NON IMPLEMENTATE»: **superato** (tabella sopra).
- «al 05:35Z solo 2 run di `data-quality.yml`, entrambi `workflow_dispatch`»: stato operativo puntuale al 1.3.2.27; non ri-misurato in questo aggiornamento (il JSON su `main` in `work_master_fase1` ha `generated_at 2026-12-30T06:53:48Z`).
- Il resto della catena (anelli 1–8) resta come descritto: il collegamento dati→UI è migliorato con `data_status`/`fallback`, affidabilità in Fonti, quality_class e palette incertezza, ma **non è una propagazione bloccante** del livello di affidabilità fino ai prodotti di calcolo.

Evidenze: `work_master_fase1/evidence/live_probe.json`, `docs/CHANGELOG.md` (1.3.2.28–1.3.2.33), `docs/UNCERTAINTY_VISUALIZATION.md` (Aggiornamento 2026-12-30).
