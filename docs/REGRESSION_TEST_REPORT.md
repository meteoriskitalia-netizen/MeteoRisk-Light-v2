# REGRESSION_TEST_REPORT.md — Stato della suite di regressione

**Data:** 2026-12-30.
**Mandato:** *MeteoRisk Italia — Master Instructions — Scientific Validation & Quality Assurance*, §16 (sistema di test automatici e test di regressione), §20 («i test di regressione sono superati») e §21 (allegato `REGRESSION_TEST_REPORT.md`).
**Snapshot:** `main` `9bbbe294434bf7c5653a3b05f59b80a0ad9c3` (2026-12-30T11:58:02Z; client 1.3.2.33, BUILD 296), copia di lavoro `work_master_fase1/build`. Ambiente: Windows, CPython 3.14.7 (`C:\Users\aless\AppData\Local\Python\bin\python.exe`), pytest 9.1.1, Node.js (suite `.mjs`), `PYTHONIOENCODING=utf-8`.

**Avvertenza di trasparenza:** in questo ciclo (solo documentazione + audit tool) **la suite pytest completa NON è stata ri-misurata fino in fondo**: un tentativo di run completo (`pytest scripts/tests -q --ignore=scripts/tests/test_decide_cycle.py --capture=sys`) è stato interrotto al 26% dopo ~50 min perché bloccato su test lenti/dipendenti dalla rete; non esistono quindi numeri nuovi di suite completa. Sono riportati (a) l'ultima suite completa misurata e documentata nel repo, (b) i run mirati e la suite `.mjs` **misurati oggi**. Nessun numero è inventato.

---

## 1. Risultati misurati in questo ciclo (2026-12-30, build 1.3.2.33)

### 1.1 Suite `.mjs` completa — **MISURATA**

Comando: `python work_master_fase1/tools/run_mjs_suite.py build` (esegue `node scripts/tests/<file>.mjs` per tutti i 103 file; risultati in `work_master_fase1/evidence/mjs_suite_build.tsv`).

| Voce | Valore |
| :--- | ---: |
| File `.mjs` eseguiti | **103** |
| PASS (exit 0) | **90** |
| FAIL (exit ≠ 0) | **13** |
| Nuovi fallimenti introdotti in questo ciclo | **0** (stessi 13 nomi della baseline 1.3.2.33, `work_13233/evidence/mjs_suite_compare.json`) |

I **13 file falliti** (preesistenti, identici alla baseline 1.3.2.33 base/build):
`contract_dataset_loader.mjs`, `test_caption_borders_tooltips.mjs`, `test_color_coherence.mjs`, `test_day_mapping.mjs`, `test_fc_logic_p1_1333.mjs`, `test_fm_webp_fastpath.mjs`, `test_live_panel_gating.mjs`, `test_player_fluidity.mjs`, `test_public_storm_summary.mjs`, `test_radar_palette_legend.mjs`, `test_sciaudit.mjs`, `test_station_field.mjs`, `test_stations_v2.mjs`.

Cause dichiarate (dai report 1.3.2.32/1.3.2.33): sono fallimenti **preesistenti** alla baseline (stessi nomi su `base` e su `build`); `contract_dataset_loader.mjs` è dataset-bound (richiede dati non presenti nel tarball); `test_station_field.mjs` è **flaky/time-dependent** (falliva in entrambi i membri della coppia base/build di 1.3.2.33 e in run precedenti alternava); gli altri sono asserzioni/attese storiche su HTML/fixture non aggiornate dalle release client (non toccati in questo ciclo e non causati da questi documenti). Non è stata fatta una nuova analisi causa-per-causa: lo stato è quello misurato.

### 1.2 Test `.mjs` mirati — **MISURATI** (tutti PASS)

`evidence/checks_docs.txt`: `test_13233_stale_poll.mjs` 15 check, `test_13232_fase0.mjs` 14, `test_13232_badge_status.mjs` 14, `test_13231_integrazione.mjs` 17, `test_13229_integrazione.mjs` 26, `test_13228_integrazione.mjs` 33, `test_13227_igiene.mjs` 32, `test_mobile_responsive.mjs`, `test_forecast_details_13119.mjs`, `test_forecast_slot_e2e.mjs`, `test_fc_summary_audit_13220.mjs` 47, `test_fc_temp_area_13221.mjs` 26, `test_indici_rischio_metriche_13215.mjs`, `test_indici_sperimentali_13214.mjs` → **14/14 file PASS**.

### 1.3 Pytest mirato (documentazione + qualità) — **MISURATO**

Comando: `pytest scripts/tests/test_disciplinare_report.py scripts/tests/test_soi_mesh_audit.py scripts/tests/test_html_js_syntax.py scripts/tests/test_quality_engine.py scripts/tests/test_reliability_engine.py scripts/tests/test_uncertainty_audit.py scripts/tests/test_tracking_audit.py scripts/tests/test_risk_audit.py scripts/tests/test_mobile_ux_audit.py scripts/tests/test_13229_backend.py scripts/tests/test_13230_backend.py scripts/tests/test_13231_backend.py -q --capture=sys` (`evidence/pytest_targeted_docs.txt`).

- Durante la stesura (prima dei 2 documenti finali): **149 passed, 1 skipped, 4 failed** (154 test raccolti) — i 4 failed erano tutti in `test_disciplinare_report.py` e dovuti all'assenza dei 2 file non ancora scritti (`scientific_34_presenti`: 32/34). Gli altri 11 file del blocco: **142 passed, 1 skipped, 0 failed**.
- Dopo il completamento dei 10 documenti (`pytest scripts/tests/test_disciplinare_report.py scripts/tests/test_soi_mesh_audit.py -q --capture=sys`, `evidence/pytest_disciplinare_final.txt`): **26 passed** (`test_disciplinare_report.py` 11/11 + `test_soi_mesh_audit.py` 15/15); `disciplinare_audit --check` → **27/27 check OK**. Il blocco mirato di §1.3 risulta quindi 153 passed / 1 skipped / 0 failed.
- Test mirati per area (dai report degli interventi, snapshot 1.3.2.27–1.3.2.33): `test_soi_mesh_audit.py` 15; `test_quality_engine.py` 19; `test_reliability_engine.py` 37; `test_nowcast_performance.py` 16; `test_model_comparison.py` 13 (3 dataset-bound); `test_tracking_audit.py` 18; `test_uncertainty_audit.py` 19; `test_snow_profile_audit.py` 46 (5 dataset-bound); `test_mobile_ux_audit.py` 13; `test_index_*` 42; `test_environment.py` 23; `test_precip_snow_daily.py` + `test_render_fm_webp_precip_snow.py` **97 passed**.

### 1.4 Audit disciplinare e nuovi test — **MISURATI** (dopo i 10 documenti)

- `python -m scripts.quality.disciplinare_audit --root . --check --out docs/DISCIPLINARE_AUDIT.json` → **27/27 check OK**, `nominali 25/25`, `scientific 34/34`, `missing=[]`.
- Nuovi test aggiunti in `scripts/tests/test_disciplinare_report.py`: `test_scientific_34_deliverable`, `test_scientific_rileva_mancante`; i test preesistenti (9) restano invariati e verdi.

### 1.5 Controlli statici — **MISURATI**

| Controllo | Comando | Esito |
| :--- | :--- | :--- |
| Compilazione Python di tutti gli script | `compileall.compile_dir("scripts")` (build 1.3.2.33) | **True** (0 errori; 437 file `.py` sotto `scripts/`, test inclusi) |
| YAML workflow | `yaml.safe_load` su `.github/workflows/*.yml` | **26/26 OK** |
| Sintassi `sw.js` | `node --check sw.js` | **rc 0** |
| Sintassi JS inline dell'HTML | `test_html_js_syntax.py` | **1 passed** (nel run mirato §1.3) |
| File modificati in questo ciclo | UTF-8, LF, 0 BOM, 0 CR | verificato su tutti i file nuovi/modificati e sui 34 deliverable (`scientific_eol_lf_senza_bom` OK) |

---

## 2. Ultima suite pytest completa documentata (NON ri-misurata in questo ciclo)

| Snapshot | Comando | Esito | Fonte |
| :--- | :--- | :--- | :--- |
| 1.3.2.27 / Intervento 11 (post-push, 2026-12-30) | `pytest scripts\tests -q --ignore=scripts\tests\test_decide_cycle.py --capture=sys` | **2.926 passed, 26 failed, 13 skipped** | `docs/DISCIPLINARE_REPORT.md` §2.11 |
| 1.3.2.27 / Intervento 10 | idem | 2.917 passed, 22 failed, 13 skipped | `DISCIPLINARE_REPORT.md` §2.10 |
| 1.3.2.27 / Intervento 7 | idem | 2.835 passed, 21 failed, 13 skipped (20 preesistenti + 1 flake del renderer) | `DISCIPLINARE_REPORT.md` §2.7 |

**Composizione dei 26 failed dell'ultima suite completa (1.3.2.27):** 21 fallimenti **preesistenti** (non introdotti dagli interventi) + 5 **dataset-bound** di `test_snow_profile_audit.py` (asserzioni su numeri dell'istantanea di audit cambiati con i dati live dopo l'audit). Nello stesso periodo i test mirati di chiusura riportavano anche 6 fallimenti snapshot-bound (`test_model_comparison.py::test_diff_stats` e 5 di `test_snow_profile_audit.py`): asserzioni su cifre di una fotografia, non errori di codice.

I 13 **skipped** sono test che richiedono condizioni non disponibili nell'ambiente (es. dipendenze/risorse opzionali); restano dichiarati.

**Perché non sono stati corretti in questo ciclo:** il mandato di questo ciclo è documentale (10 documenti scientifici + audit); correggere i test dataset-bound richiederebbe congelare fixture o rendere parametrici i test (proposta già indicata in `DISCIPLINARE_REPORT.md` §4.3), fuori perimetro e da fare con un intervento dedicato.

---

## 3. Test e verifiche dei documenti prodotti in questo ciclo

| Controllo | Esito |
| :--- | :--- |
| Presenza dei 10 nuovi file in `docs/` (non vuoti, UTF-8 LF, 0 BOM, JSON validi) | **10/10 OK** (`scientific_34_presenti`, `scientific_json_validi`, `scientific_eol_lf_senza_bom`) |
| Elencati in `docs/README.md` | **34/34** deliverable scientifici elencati (`scientific_readme_elenca`) |
| Schema JSON `MESH_COMPARISON.json` = `meteorisk.mesh_comparison/1`; `SCIENTIFIC_VALIDATION_STATUS.json` = `meteorisk.scientific_validation_status/1` | **OK** (`scientific_json_schema`) |
| Stati ammessi in `SCIENTIFIC_VALIDATION_STATUS.json` (solo i 4 del §17) e `evidence` non vuota per ogni area | **21/21 aree OK** (`scientific_validation_status`); 0 VALIDATO, 14 IMPLEMENTATO NON VALIDATO, 3 SPERIMENTALE, 4 NON DISPONIBILE |
| Aggiornamenti in coda a `UNCERTAINTY_VISUALIZATION.md`, `UNCERTAINTY_FRAMEWORK.md`, `INTEGRAZIONE_INTERVENTI.md` | presenti; il documento è append-only (testo storico intatto); il test `test_documento_integrazione_contenuti` resta verde |
| `test_disciplinare_report.py` | **11 test** (9 preesistenti + 2 nuovi) tutti passati dopo il completamento dei documenti |
| Verifica live 2026-12-30T12:07:56Z (`evidence/live_probe.json`) | `index.html` 200 sha = build; `sw.js` 200 sha = build; `/simple/` 200; `/mare/` 200; `data/latest/data_reliability.json` 200; `data/latest/model_comparison.json` 200; `data/latest/metadata.json` 200; `data/latest/meteorisk-points.json` 200; `data/radar/nowcast.json` 200; `data/radar/latest.json` 200; `data/phenomena/heartbeat.json` 200 (unico 404: `data/latest/data_source_summary.json`, file non previsto dal sito) |

---

## 4. Limiti dichiarati

- Suite pytest completa **non ri-misurata** a 1.3.2.33 (tentativo interrotto; ultima misura completa: 1.3.2.27, 2.926/26/13). I numeri di §2 sono quelli documentati, non nuovi.
- I 13 fallimenti `.mjs` sono preesistenti e non analizzati causa-per-causa in questo ciclo; 1 è flaky (`test_station_field.mjs`).
- Nessun run della pipeline CI, nessun test su dispositivo fisico, nessun test browser aggiuntivo in questo ciclo (solo verifica HTTP del sito live).
- I test dataset-bound (snapshot/live) restano fragili per costruzione: rileggono dati che cambiano a ogni run.
