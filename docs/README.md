# docs — Indice della documentazione

Report e documentazione storica. Ogni descrizione è derivata dal titolo (prima
riga) del file stesso; i file non vengono modificati.

- API_BUDGET_MANAGEMENT.md — API usage guardrails (tetto di sicurezza della pipeline)
- CENTRALIZED_DATA_PIPELINE.md — Centralized Data Pipeline 1.0.0.8 (Best Match Canary + Initial Bootstrap)
- LICENSES.md — Licenze (Public Educational Edition)
- METEORISK_LIGHT_1.0.0.13_SCIAUDIT_MIGLIORAMENTI_REPORT.md — Applicazione dei 14 miglioramenti del bollettino audit scientifico
- METEORISK_LIGHT_1.0.0.14_PLAYER_FLUIDITY_REPORT.md — Report player fluido sat24-style
- METEORISK_LIGHT_1.0.0.15_ENSEMBLE_OPENMETEO_REPORT.md — Report modulo ensemble Open-Meteo (client-side)
- METEORISK_LIGHT_1.0.0.2_REPAIR_REPORT.md — Repair report (root cause + UI cleanup + second pass fix)
- METEORISK_LIGHT_1.0.0.4_IMPLEMENTATION_REPORT.md — Implementation report 1.0.0.4
- METEORISK_LIGHT_1.0.0.5_IMPLEMENTATION_REPORT.md — Implementation report 1.0.0.5
- METEORISK_LIGHT_1.0.0.6_IMPLEMENTATION_REPORT.md — Implementation report 1.0.0.6
- METEORISK_LIGHT_1.0.0.7_IMPLEMENTATION_REPORT.md — Implementation report 1.0.0.7
- METEORISK_LIGHT_1.0.0.8_IMPLEMENTATION_REPORT.md — Implementation report 1.0.0.8
- METEORISK_LIGHT_1.0.0.9_RADAR_PLAYER_AUDIT_REPORT.md — Audit 2 Radar Player (Report B)
- METEORISK_LIGHT_1.0.0.9_RENDERING_TEMPORALE_REPORT.md — Report tecnico HOTFIX3: rendering temporale delle mappe (slider orario)
- METEORISK_LIGHT_1.0.0.9_RESPONSIVE_AUDIT_REPORT.md — Report A: audit responsive (HOTFIX4)
- METEORISK_LIGHT_1.0.0.9_SCIENTIFIC_AUDIT_IT_MEDITERRANEO.md — Audit scientifico degli indici convettivi (Italia/Mediterraneo)
- METEORISK_LIGHT_DATA_ARCHITECTURE_AUDIT.md — Data architecture & model update audit

- INDEX_FORMULAS.md — Schede tecniche degli indici meteorologici (Intervento 3, §1.2; 44 voci)
- SCIENTIFIC_INDEX_AUDIT.md — Audit scientifico degli indici: inventario, problemi, correzioni, soglie, stato §14 (Intervento 3)
- INDEX_VALIDATION_REPORT.md — Validazione preliminare misurata e cosa manca per validare (Intervento 3, §1.6)
- NOWCAST_ARCHIVE_SPEC.md — Specifica dell'archivio previsioni+osservazioni a pari validità del nowcast (Intervento 4, §2.2)
- NOWCAST_PERFORMANCE.json — Metriche storiche del nowcasting calcolate dal ledger (Intervento 4, §2; JSON)
- SOI_CALIBRATION.md — Calibrazione SOI: componenti, pesi, disponibilita', sensibilita', limiti (Intervento 5, §3.1)
- MESH_VALIDATION.md — Validazione MESH: implementazione Witt 1998, etichette, matching, limiti (Intervento 5, §3.2)
- SOI_MESH_COMPARISON.md — Confronto SOI↔MESH: correlazioni, doppio conteggio, coesistenza (Intervento 5, §3)
- SOI_MESH_AUDIT.json — Audit SOI/MESH macchina-leggibile (Intervento 5, §3; JSON)
- RISK_ENGINE.md — Motore dei rischi per fenomeno: funzioni, soglie, mappe, complessivo, aggregazione, gap misurati (Intervento 6, §6)
- RISK_METHODOLOGY.md — Metodologia del rischio per fenomeno: pericolo/esposizione/vulnerabilita'/rischio, audit §6.1-6.4, proposte (Intervento 6, §6)
- RISK_METHODOLOGY.json — Audit del sistema di rischio macchina-leggibile (Intervento 6, §6; JSON)
- MODEL_COMPARISON.md — Confronto simultaneo dei modelli: inventario, copertura, unita', geometria, tempi, diff best_match vs ecmwf_ifs, modalita' 7.3, limiti (Intervento 7, §7)
- MODEL_COMPARISON.json — Audit del confronto modelli macchina-leggibile (Intervento 7, §7; JSON)
- MODEL_COMPARISON_FM2_LIVE.json — Snapshot live FM2 in input all'audit (manifest 7 domini + indici fm2-rendered, 2026-12-30T01:32Z; Intervento 7, §7)
- TRACKING_ENGINE.md — Motore di tracking temporalesco: identificazione, associazione, split/merge, continuita', moto, cono cinematico, qualita' §8.4 (proposta), informazioni mostrate, gap e proposte (Intervento 8, §8)
- TRACKING_VALIDATION.md — Validazione misurata del tracking: campioni reali, split/merge, durate, salti, gate 110/200 km/h, registri, cosa manca per una validazione vera (Intervento 8, §8)
- TRACKING_AUDIT.json — Audit del tracking macchina-leggibile (schema meteorisk.tracking_audit/1; Intervento 8, §8; JSON)
- UNCERTAINTY_FRAMEWORK.md — Rappresentazione dell'incertezza: tipi A-G, misure, regole di visualizzazione, gap e stato §14 (Intervento 9, §9)
- UNCERTAINTY_VISUALIZATION.md — Visualizzazione dell'incertezza: mappe, ensemble, nowcasting, fattibilita', proposte P1-P8 con costi e rischi (Intervento 9, §9)
- UNCERTAINTY_AUDIT.json — Audit dell'incertezza macchina-leggibile (schema meteorisk.uncertainty_audit/1; Intervento 9, §9; JSON)
- SNOW_PROFILE_ENGINE.md — Profilo verticale neve: cosa esiste, dati verticali disponibili (850/700/500 hPa solo best_match), profilo T/Td/Tw per punto, strati caldi/warm nose, zero termico, fattibilita' e stato §14 (Intervento 10, §10)
- PRECIPITATION_PHASE_METHOD.md — Metodo di classificazione della fase: soglie Tw 0,5/1,5 C, snow_fraction, fase incerta (warm nose, conflitto col modello, profilo assente), separazione osservato/stimato, limiti e validazione (Intervento 10, §10)
- SNOW_PROFILE_AUDIT.json — Audit del profilo verticale neve e della fase macchina-leggibile (schema meteorisk.snow_profile_audit/1; Intervento 10, §10; JSON)
- MOBILE_UX_AUDIT.md — Audit mobile e UX responsiva: cosa esiste, misure Edge headless su 3 pagine e 8 viewport (overflow, touch, leggibilita', contrasto, a11y, mappa, prestazioni), problemi con priorita' e proposta di navigazione mobile dedicata (Intervento 11, §11)
- RESPONSIVE_TESTS.md — Matrice viewport x pagina x scenari, esiti misurati, comandi per riprodurre (Intervento 11, §11.7)
- MOBILE_UX_AUDIT.json — Audit mobile macchina-leggibile (schema meteorisk.mobile_ux_audit/1; Intervento 11, §11; JSON)

- DATA_QUALITY_ENGINE.md — Motore centralizzato di controllo qualità dei dataset: 19 sorgenti, 265 check, stati, fallback, comandi (Intervento 1, §4)
- DATASET_AUDIT.md — Audit misurato dei dataset: problemi trovati, sorgenti conformi, limiti (Intervento 1, §4)
- DATA_SOURCE_STATUS.json — Stato macchina per sorgente del controllo qualità, con sezione affidabilità incorporata (schema meteorisk.data_quality_status/1; Intervento 1/2, §4-§5; JSON)
- DATA_RELIABILITY_ENGINE.md — Indicatore di affidabilità del dato: 5 livelli, componenti, criteri per sorgente, contratto di presentazione (Intervento 2, §5)
- RELIABILITY_THRESHOLDS.md — Soglie e criteri dell'indicatore di affidabilità, natura ingegneristica dichiarata (Intervento 2, §5)
- DATA_RELIABILITY_STATUS.json — Documento macchina dell'affidabilità del dato: 19 sorgenti, livelli, motivi, limitazioni, palette dedicata (schema meteorisk.data_reliability_status/1; Intervento 2, §5; JSON)
- NOWCAST_VERIFICATION.md — Verifica automatica del nowcast del campo di pioggia: metriche, ledger, limiti, validazione non disponibile (Intervento 4, §2)
- INTEGRAZIONE_INTERVENTI.md — Verifica della catena QC → affidabilità → elaborazione → indici → incertezza → previsioni → mappe di pericolo → UI: stato per anello, esempio radar obsoleto, gap e proposte G1-G10 (§12)
- DISCIPLINARE_REPORT.md — Report conclusivo del disciplinare: stato §14 dei 12 interventi, numeri chiave, matrice delle funzionalità, audit dei 25 deliverable, coerenza, condizioni finali (§14-§16)
- DISCIPLINARE_AUDIT.json — Audit macchina dei 25 deliverable e della coerenza documentale (schema meteorisk.disciplinare_audit/1; §12-§14; JSON)
