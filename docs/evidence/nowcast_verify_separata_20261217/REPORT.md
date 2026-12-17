# Release 1.3.1.10 (BUILD 248) — Verifica nowcast nel workflow separato + budget e ripresa

Data misure: **2026-12-17**, finestra live **17:17:59Z → 18:06:48Z**.
Report di partenza (sola lettura): `work_radarperf/REPORT_RADAR_ENGINE_PERF_2026-12-17.md`
(finestra 14:15–15:59Z, ultime 10 run di `radar-engine.yml`).

## Sintesi

| Voce | Prima (misurato, report 17/12) | Dopo (misurato live 17/12) |
| :--- | ---: | ---: |
| Step «Verifica nowcast contro radar osservato» nel job `radar-engine` | **372–373 s in 8/8 run**, `has timed out after 6 minutes` | **rimosso**: 0 s, 0/4 step (il n. 13 ora e' «Accumulo SRT1») |
| Job `radar-engine` | mediana **690,5 s** (8 run riuscite, 2 cancellate in coda) | **287, 471, 451, 286 s** → mediana **369 s**, media 373,75 s (4 run, 4 success) |
| Prima run col workflow nuovo | (proiezione report: ~318 s) | **287 s** (test 51 s + motore 181 s + commit 10 s + resto) |
| Run con attesa CAPPI (variabilita' nota) | 3/8 run, 78–82 s di attesa, job fino a 767 s | 2/4 run: `fetch_cappi` 81,4 s / 93,3 s, job 471/451 s (−296/−316 s vs 767) |
| `nowcast_verification.json` | fermo al commit **08:01:53Z**, ultima riga slot **07:35Z** (713 slot, 12.546 righe) | **7 commit** tra 17:23:59Z e 18:05:26Z; serie continua **07:35→16:45** (48/48 slot dell'archivio, 15/30/60); 757 slot / 13.350 righe al check 18:02:30Z |
| Timeout verifica | scattava in 8/8 run (6 min) | **mai scattato**: 7/7 run verifica `success`, step 208–317 s (tetto 600 s, budget interno 480 s) |
| Costo per slot verificato | ~56 s/slot (169,3 s / 3 slot, run 8382) | **17,3–26,4 s/slot** (12 slot in 208–317 s; mediana 284 s) |
| `radar_timestamp` → deploy Pages | mediana **20m49s** | non rimisurato in questa finestra (vedi «limiti») |

## A. Verifica separata da `radar-engine.yml`

- Nuovo workflow **`.github/workflows/nowcast-verify.yml`** (`Nowcast Verification (a posteriori)`), con **concurrency group proprio `nowcast-verify`** (`cancel-in-progress: false`), **non** `radar-history` e **non** `pages-deploy-2`.
- Trigger: **`workflow_run`** su `Radar Engine (Fase 1 — Storm Detection & Tracking)` (`types: [completed]`) come trigger primario automatico, **`schedule`** di riserva ogni 10 minuti (`2,12,22,32,42,52 * * * *`) e **`workflow_dispatch`** manuale. Nella finestra osservata `workflow_run` ha lanciato automaticamente 3 run di verifica (50117939558, 50119248541, 50120651164), tutte `success`; lo schedule di riserva non e' stato osservato partire nella finestra (ritardo cron GitHub non misurato).
- Il job `nowcast-verify` legge l'archivio dal branch `nowcast-archive` e il ledger dal branch `nowcast-ledger`, esegue `scripts/radar_engine/nowcast_verify.py`, pubblica il ledger (commit orphan + `--force-with-lease`, 3 tentativi) e **committa in autonomia** `data/radar/nowcast_verification.json` su `main` con un commit dedicato:
  `fetch origin +refs/heads/main:refs/remotes/origin/main` → `reset --hard` → rifusione delle righe nuove con `--merge-rows` (`merge_series`) → commit del solo file → `push origin HEAD:main` con 6 tentativi. Se `main` cambia durante il run (verificato con altri commit di altri workflow tra push e fine verifica) le righe di altri non vengono perse.
- In `radar-engine.yml`: rimossi lo step «Verifica nowcast contro radar osservato (non blocca il run)», il ripristino del ledger, il push del ledger (`Pubblica ledger verifica`) e `nowcast_verification.json` dalla lista `git add` del commit radar. Restano invariati `radar-engine`, `radar-3d` e `deploy-pages` (`needs: radar-engine`); la concurrency del job radar resta `radar-history`.

## B. Budget, ripresa e riduzione del lavoro

Modifiche in `scripts/radar_engine/nowcast_verify.py`:

1. **Scrittura incrementale per slot**: dopo ogni slot finalizzato `merge_series` + `_atomic_write` riscrivono `nowcast_verification.json`; le righe nuove sono anche appese a `--rows-out` JSONL. Se il processo si ferma, gli slot gia' valutati restano su disco e gli step di pubblicazione (`if: always()`) li committano.
2. **Finalizza-una-volta**: uno slot si valuta solo quando tutti i lead ufficiali 15/30/60 sono risolti (osservato disponibile oppure grazia di 90 min scaduta). Un lead futuro o un osservato mancante dentro la grazia lascia l'intero slot `pending` senza ricalcolo. Elimina i 2-3 ricalcoli per slot (lead 15, poi 30, poi 60) che prima rifacevano 2 compute ogni volta.
3. **Riduzione del lavoro**:
   - nella **sola copia di configurazione** del verifier `nowcast_clouds.enabled = false` (contesto IR non pluvio, non entra in nessuna metrica) e `ensemble.enabled = false` (gia' cosi'). Misura locale su SRI reale (slot 2026-12-17T10:00Z): compute 96,68 s + 92,91 s con nuvole → **58,37 s + 57,23 s** senza nuvole (−39,6% circa, e zero download IR). Il motore (`nowcast_field.py`) non e' stato toccato;
   - `SriFetcher` scarica in parallelo gli osservati (`prefetch`, 4 worker), distingue cache/mancanti e riusa i frame di finestra condivisi fra slot consecutivi (`window` scarica solo i frame mancanti). Effetto misurato sul runner: **39–41 download SRI per 12 slot** (~3,3/slot) contro 20 download per 3 slot (~6,7/slot) della run 8382;
   - `np.errstate` + `warnings.catch_warnings` attorno al compute eliminano l'overhead di milioni di warning numerici.
4. **Budget**: `--time-budget-s 480` controlla il tempo prima di ogni slot; il ciclo si ferma in modo pulito (`stopped_by: time_budget`) lasciando il parziale gia' scritto. Lo step ha `timeout-minutes: 10`, il job `timeout-minutes: 15`. Nella finestra live le run si sono fermate prima a `max_slots` (12 slot in 208–317 s), quindi il tetto budget non e' stato raggiunto; il percorso parziale-su-budget e' coperto dal test dedicato.
5. **Catch-up backlog**: `--catchup-hours 168` (retention 7 giorni). Ordine: prima la coda dall'ultimo slot della serie in avanti (recupero del buco recente), poi i buchi piu' vecchi in ordine cronologico. Le righe piu' vecchie della retention non vengono ricalcolate.
6. **Validazione sorgente**: `--timeout-minutes` dello step, `--time-budget-s 480`, `--max-slots 12`, `--grace-min 90`, `--retention-days 7`, `--rows-out`, `--ledger-dir`.

## C. Test unitari nel job radar (dichiarazione)

Non spostati in un job separato e non introdotto `pytest-xdist`: restano nel job `radar-engine` (misurati 51–84 s nelle 4 run dopo; 51 s nella run a 287 s). Scelta dichiarata: evitare una nuova dipendenza e cambio di gate; il guadagno richiesto era la verifica separata.

## Misure live — run `radar-engine` (API GitHub, step e job)

| Run | Creato | Esito | Job `radar-engine` | Test unitari | Motore | Commit | Step verifica | Note |
|---:|---|---|---:|---:|---:|---:|:---:|---|
| 50109211140 | 17:05:25Z | success | 702 s | 54 s | 213 s | 12 s | 373 s (old) | workflow pre-push |
| 50111421754 | 17:15:39Z | success | 587 s | 37 s | 128 s | 10 s | 373 s (old) | workflow pre-push |
| **50113503282** | **17:25:25Z** | **success** | **287 s** | 51 s | 181 s | 10 s | **assente** | prima run new; `fetch_cappi` 3,2 s |
| **50115592374** | **17:35:26Z** | **success** | **471 s** | 84 s | 331 s | 10 s | **assente** | `fetch_cappi` 81,4 s (attesa DPC) |
| **50117638905** | **17:45:35Z** | **success** | **451 s** | 69 s | 321 s | 12 s | **assente** | `fetch_cappi` 93,3 s (attesa DPC) |
| **50119628639** | **17:55:26Z** | **success** | **286 s** | n.d. | n.d. | n.d. | **assente** | run senza attesa CAPPI |

Baseline report (8 run riuscite 14:15–15:59Z): job mediano **690,5 s**, media 693,1 s, range 635–767 s.
Dopo (4 run): mediana **369 s**, media 373,75 s, range 286–471 s; **4/4 success, 0 failure**.
Sul percorso senza attesa CAPPI: 287 s e 286 s (vs 317,5 s attesi da 690,5−373); la differenza nei due run piu' lenti e' l'attesa `fetch_cappi` (81–93 s, gia' documentata nel report con 78–82 s in 3/8 run prima).

## Misure live — workflow `nowcast-verify` (7 run)

| Run | Trigger | Creato | Job | Step verifica | Slot valutati | Righe aggiunte | Commit `nowcast_verification.json` |
|---:|---|---|---:|---:|---:|---:|---|
| 50111979337 | workflow_dispatch | 17:18:16Z | 340 s | 312 s (stats 309,5 s) | 12 | 210 (40 download SRI) | `54f6110` 17:23:59Z |
| 50113628726 | workflow_dispatch | 17:26:02Z | 306 s | 284 s (stats 281,6 s) | 12 | 216 (39 download) | `d361e41` 17:31:05Z |
| 50115484441 | workflow_dispatch | 17:34:56Z | 287 s | 266 s (stats 263,9 s) | 12 | 216 (41 download) | `3bc7236` 17:39:41Z |
| 50117364574 | workflow_dispatch | 17:44:14Z | 230 s | 208 s | 12 | 204 | `712e7ab` 17:48:05Z |
| 50117939558 | **workflow_run** | 17:47:03Z | 335 s | 315 s | 12 | 216 | `0f03577` 17:53:44Z |
| 50119248541 | **workflow_run** | 17:53:33Z | 337 s | 317 s | 12 | n.d. | `622683f` 17:59:24Z |
| 50120651164 | **workflow_run** | 18:00:34Z | 295 s | 272 s | 12 | n.d. | `8d925b9` 18:05:26Z |

- Tutte le 7 run verifica: **success**, esito step verifica `success`, `stopped_by=max_slots` (dove letto), 0 timeout, 12 scritture incrementali per run, ledger pubblicato con `--force-with-lease` in 2–3 s.
- 7 commit del file di verifica dopo 08:01:53Z: `54f6110`, `d361e41`, `3bc7236`, `712e7ab`, `0f03577`, `622683f`, `8d925b9`.

## Stato del file di verifica e backlog

Snapshot **18:02:30Z** (commit `622683f`; byte 14.236.373, sha256 `4e79d4ebfd4e815b43104f4895ca2b0d4a8b56e53ebd6f8eb6ce6f0092123c68`):

- `series.generated_at` 17:54:01Z, `counts`: **757 slot, 13.350 righe** (10.164 verified, 3.186 not_informative, 0 not_verifiable). Prima: 713 slot / 12.546 righe (9.360 verified, 3.186 not_informative).
- **Serie dal 07:35Z recuperata**: 48/48 slot dell'archivio `nowcast-archive` tra 07:35Z e 16:45Z sono presenti con tutti e 3 i lead ufficiali (15/30/60) e 18 righe per slot (prima 07:35Z aveva solo il lead 15; 07:45–16:45 mancanti).
- Slot 17:00–17:45 (6 slot): `pending` fisiologico (lead 60 con osservato non ancora pubblicato o dentro la grazia di 90 min); saranno presi automaticamente dai prossimi run.
- **Backlog storico residuo**: 215 slot mancanti prima di 07:35Z (11–16/12 e 4 slot del 17/12 prima del buco), dentro la retention di 7 giorni. Il catch-up autonomo li sta riempiendo a ~12 slot per run (~18 run ≈ 3 ore alla cadenza di 10 minuti; stima, non misurata). Al taglio del check: 221 slot dovuti mancanti = 6 pending recenti + 215 storici.

## Rilascio, Pages e file

- Commit release: **`352a8667f90c2afa4caf7550e69d0bbc3e0e0dc5`** (tree `717b55fd53067d1c49d78c38172324d2d57f7390`, 1.012 blob: 1.010 base + 3 ADD − 1 DELETE; 0 file persi; delta di 9 voci verificato prima e dopo il push). Push verificato 17:17:59Z.
- Commit follow-up (trigger `workflow_run` + VERSION aggiornato): **`655c94b307e6f6027f6a57c98f8677a4236625d2`** (17:44:59Z, 3 MOD).
- File: ADD `mri-light-1.3.1.10.html` (4.685.268 B, 0 CR, sha256 `cac951e39aa7385add2b30820c9108e37ffdf0d0ff3bbab5e28bb1476b3b459b`), `.github/workflows/nowcast-verify.yml`, `scripts/tests/test_nowcast_verify_workflow.py`; DEL `mri-light-1.3.1.9.html`; MOD `VERSION` (1.3.1.10, BUILD 248, coda storica byte-identica), `sw.js` (`CACHE_NAME = 'mri-1.3.1.10'`), `scripts/radar_engine/nowcast_verify.py`, `.github/workflows/radar-engine.yml`, `scripts/tests/radar_engine/test_nowcast_archive_verify.py`.
- Deploy Pages: run **50111981127** `success` (dispatch 17:18:2xZ, fine 17:19:18Z). Serviti: `/index.html` 4.685.268 B sha256 `cac951e3...6b3b459b` (0 CR, MATCH), `/sw.js` 36.341 B sha256 `754e44318eb2fe808739f1b577d90e6bacb21de9c3d6af2105d6ebd5c0c59119` con `CACHE_NAME = 'mri-1.3.1.10'` (MATCH).

## Test e verifiche eseguite

- `pytest scripts/tests/radar_engine -q -m "not slow" --capture=sys`: **1078 passed, 20 deselected, 50 warnings** (host locale, 309,60 s; 5 test nuovi rispetto ai 1073 della 1.3.1.9).
- Test dedicati: **19 passed** in 22,59 s (`test_nowcast_archive_verify.py` 13, `test_nowcast_verify_workflow.py` 3, `test_html_js_syntax.py` 1, `test_radar_workflow_nowcast_mask.py` 2).
- Nuovi test in `test_nowcast_archive_verify.py`: `test_incremental_write_resume_and_no_recompute`, `test_catchup_only_when_enabled_and_time_budget_partial`, `test_finalize_once_waits_all_official_leads`, `test_priority_frontier_then_older_holes`, `test_merge_rows_file_union_and_idempotent`.
- `node scripts/tests/test_sw_cache_policy.mjs`: PASS; `node scripts/tests/test_hydro_panel_compact.mjs`: PASS (0 errori).
- `py_compile` dei file Python modificati/nuovi: OK. `yaml.safe_load` su **22/22** workflow: OK.
- Push: pre-check base su `main` (blob dei 6 file base identici allo snapshot), delta albero atteso 9 voci, post-check di ogni blob e assenza del vecchio html.

## Limiti dichiarati

- `radar_timestamp` → deploy Pages non e' stato rimisurato end-to-end nella finestra (servirebbe correlare più run con i timestamp di `latest.json`); la riduzione del job radar (−239,5 s sulla mediana delle 4 run dopo, −403,5 s sulla prima run a 287 s) e' misurata, la latenza complessiva e' stimabile ma non dichiarata come misurata.
- Il job `radar-engine` dopo varia ancora con l'attesa CAPPI (2 run su 4: 81–93 s di `fetch_cappi`) e con il carico del runner (test 51–84 s, motore 181–331 s): la mediana di 4 run (369 s) e' un campione breve, non una distribuzione giornaliera.
- Lo schedule nativo di `nowcast-verify.yml` non e' stato visto partire nella finestra (17:18–18:06Z); il trigger automatico verificato e' `workflow_run` (3 run). Lo schedule resta come riserva.
- Backlog storico: 215 slot precedenti al 07:35Z restano da riempire; il meccanismo di catch-up e' verificato ma il completamento richiede ~18 run a 12 slot/run (stima).
- I tempi locali di compute (96,68→58,37 s per singola compute) sono misure su host condiviso e carico variabile; la misura di riferimento e' il tempo per slot sul runner (17,3–26,4 s/slot).
- `pytest-xdist` e spostamento dei test unitari in job separato: non fatti (dichiarato in sezione C).
