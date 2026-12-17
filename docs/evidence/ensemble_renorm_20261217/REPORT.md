# Release 1.3.1.14 (BUILD 252) — ENSEMBLE: rinormalizzazione del supporto del rumore di banda + `tail_dispersion` spento (0.0) con getter corretto

**Data**: 2026-12-17. **PEZZO ENSEMBLE** (work_enscal). Base riletta da `main`: snapshot **1.3.1.13 (BUILD 251)**, commit `91be378397c3908095ca6f15903488c307b00d72` (2026-12-17T21:18:03Z), tree `bddb0f9810424c347e3f273f0007029e5fe3120c`, 1090 file; `mri-light-1.3.1.13.html` **4.731.530 B** sha256 `0f20a4e7b382803ce0d4a200d45b6e6bab90e2402f0244594f380ade130a5f42` (guardia OK), `VERSION` 509.983 B sha256 `c3f45f7c4060fd4db8966b86cbe0f9d34f4373f9289d6114e82df93008f17517`, `sw.js` 36.341 B sha256 `7e22a25615910816f27ce401f20bcb549ce3cd1ecc5a4f1d5d1eda595e9473f0`. Guardia pre-push: ogni MOD/DEL deve avere su `main` lo stesso blob della base; ogni ADD non deve esistere (altrimenti abort).

---

## A. Cosa è stato corretto

### A1. Rinormalizzazione del supporto del rumore di banda (`nowcast_ensemble.py`)

**Difetto**: in `cascade_noise()` la maschera echo (`noise *= support; noise *= dom`) è applicata **dopo** `irfft2`: azzera il rumore fuori dall'eco e riduce la varianza totale del rumore (audit work_enscal: spread 1,35 → 0,98; sotto-dispersione). La fase casuale distribuisce l'energia di ogni banda su tutto il dominio; tagliarla alla maschera toglie energia che il costrutto `g² + (1-g²) = 1` dava per conservata.

**Fix** (1.3.1.14):
- `cascade_noise(..., support_renorm=True)`: dopo `sup_mask = support * dom`, se `support_renorm` e `f = sum(sup_mask)/sum(dom) > 1e-6`, il rumore è moltiplicato per `1/sqrt(f)` (conserva la varianza per banda rimossa dalla maschera; spread atteso sui pixel bagnati). Guardia `f > 1e-6`: supporto vuoto → rumore zero, nessuna divisione per zero. `support=None` (rumore su tutto il dominio, `noise_support="domain"`) e `noise_scale` tutto zero (senza rumore) **non sono toccati** (early return / nessun rescaling).
- `run_leads()` e `run()`: leggono `noise_support` una volta; flag `noise_support_renorm` (config, default **True**; `False` esplicito = comportamento storico/A-B; chiave assente → True; con `noise_support="domain"` il renorm effettivo è False e dichiarato). Passano `support_renorm=noise_renorm` a `cascade_noise`.
- Payload `noise` (per lead in `ensemble.leads[L].noise` e in `ensemble.noise` dal primo lead): `applied`, `support`, `noise_support`, `support_renorm`, `noise_renorm`, `tail_dispersion`; blocco `tail` per lead: `{factor, dispersion, percentile}`.

### A2. `tail_dispersion` spento (0.0) e bug `or 0.15` corretto

**Evidenza** (work_enscal, 40 dev): la dispersione fra membri del fattore di coda è piatta su 0 / 0,05 / 0,15 (Δ reliability ≤ 0,001, Δ CRPS ≤ 2,2e−5, Δ BSS ≤ 4e−4, unico IC90 fuori zero BSS2@+60 con 0,15 +0,0004). **Difetto di codice**: `float(cfg.get("tail_dispersion") or 0.15)` trasformava `0.0` in `0.15`.

**Fix**:
- `config.py`: `ensemble.tail_dispersion = 0.0` (da 0.05).
- `nowcast_ensemble.py` (`run_leads`): getter esplicito — `None`/assente → `0.0`, altrimenti `max(0.0, float(valore))`; **niente `or`**; `0.0` resta `0.0`.
- Payload: `noise.tail_dispersion` e `tail.dispersion` = `0.0`.

### A3. Parametri NON toccati (restano quelli calibrati)

`tail_factor = 1.8`, `intensity_sigma = 0.3`, `occurrence_scale = 2.0`, `motion_inflation = 1.5`, `members = 20`, `deformation_fraction = 0.0`, `noise_support = "echo"`, `noise_inflation = 1.0`, `integration = "single"`, `motion_mode = "field"`, `nowcast_motion_scale = "sm20"`. Nessuna modifica al deterministico, al trasporto, al rendering o all'HTML oltre al bump versione/changelog.

---

## B. Verifica sul campione 60 ancore (40 dev / 20 confirm)

**Protocollo**: stessa lista giorni di `work_enscal/results/sample_days.json` (pre-registrata), stessi 10 frame SRI 1 km in cache (`work_enscal/cache`, sola lettura), stesso worker (`work_13114/verify/scripts/worker.py`) che chiama `nowcast_field.compute` del **codice 1.3.1.14** (`work_13114/build/scripts`), ancore 11:00 UTC, verità a +15/+30/+60/+90, maschera dominio & valid_osservato & valid_t0, inclusi i giorni asciutti. Baseline = casi `baseline` di work_enscal (1.3.1.10 + sm20): verificate identiche alla base 1.3.1.13 per `nowcast_field.py` (sha256 `276e1cdc...`, diff 0 righe), `nowcast_ensemble.py` di produzione (sha256 `4043cf50...`, stesso codice senza il solo flag vendored) e sezione `ensemble` di `config.py` (stessi valori; uniche differenze di config 1.3.1.13: tassonomia/categorie non usate da `nowcast_field.compute`). Le misure 60 ancore sotto sono la variante `noise_renorm` di work_enscal (stessa rinormalizzazione `1/sqrt(f)` portata in 1.3.1.14; configurazione identica tranne `tail_dispersion` 0,05 vs 0,0): con `tail_dispersion=0.05` il build 1.3.1.14 è bit-identico al vendor (`equivalence_vendor_build.json`). Il replay diretto del build 1.3.1.14 con i default di produzione (`noise_support_renorm=True`, `tail_dispersion=0.0`) è eseguito sui giorni riportati sotto.

**Misure 60 ancore** (variante `noise_renorm` di work_enscal — stessa rinormalizzazione `1/sqrt(f)` portata in 1.3.1.14, configurazione identica tranne `tail_dispersion` 0,05 vs 0,0; evidenze complete in `work_enscal_compare_{dev,confirm,all}.json`):

| Split | n | spread-skill reale@+60 base → var (Δ, IC90) | CRPS@+60 base → var (Δ, IC90) | BSS5@+60 base → var (Δ, IC90) | reliability maxΔ 0,5 / 2 / 5 base → var |
|---|---:|---|---|---|---|
| dev | 40 | 2.987 → 1.912 (Δ −1.075, IC90 [−1.755; −0.784]) | 0.04255 → 0.04254 (Δ −0.00001, IC90 [−0.00038; 0.00040]) | 0.2124 → 0.2174 (Δ +0.0050, IC90 [−0.0143; 0.0383]) | 0.0699 → 0.0677 / 0.1347 → 0.0830 / 0.1466 → 0.0607 |
| confirm | 20 | 2.647 → 1.828 (Δ −0.819, IC90 [−1.665; −0.492]) | 0.06919 → 0.06741 (Δ −0.00178, IC90 [−0.00333; −0.00050]) | 0.0256 → 0.0568 (Δ +0.0312, IC90 [0.0103; 0.0560]) | 0.0834 → 0.1132 / 0.2191 → 0.1294 / 0.3017 → 0.1448 |
| pooled | 60 | 2.829 → 1.877 (Δ −0.953, IC90 [−1.491; −0.696]) | 0.05143 → 0.05083 (Δ −0.00060, IC90 [−0.00122; −0.00006]) | 0.1434 → 0.1581 (Δ +0.0147, IC90 [−0.0036; 0.0376]) | 0.0722 → 0.0860 / 0.1722 → 0.0792 / 0.2038 → 0.0687 |

BSS a +60 per soglia (base → var, Δ, IC90), tutti gli split:

| split | lead | soglia | base | var | Δ | IC90 |
|---|---:|---:|---:|---:|---:|---|
| dev | +15 | 0.5 | 0.5710 | 0.5685 | −0.0026 | [−0.0106; 0.0109] |
| dev | +15 | 2.0 | 0.5629 | 0.5338 | −0.0292 | [−0.0391; −0.0069] |
| dev | +15 | 5.0 | 0.4884 | 0.4757 | −0.0127 | [−0.0249; 0.0161] |
| dev | +30 | 0.5 | 0.4673 | 0.4692 | +0.0019 | [−0.0032; 0.0098] |
| dev | +30 | 2.0 | 0.4135 | 0.4097 | −0.0038 | [−0.0148; 0.0183] |
| dev | +30 | 5.0 | 0.3495 | 0.3485 | −0.0009 | [−0.0185; 0.0341] |
| dev | +60 | 0.5 | 0.3310 | 0.3329 | +0.0019 | [−0.0061; 0.0095] |
| dev | +60 | 2.0 | 0.2782 | 0.2780 | −0.0002 | [−0.0104; 0.0163] |
| dev | +60 | 5.0 | 0.2124 | 0.2174 | +0.0050 | [−0.0143; 0.0383] |
| dev | +90 | 0.5 | 0.2658 | 0.2593 | −0.0065 | [−0.0154; 0.0028] |
| dev | +90 | 2.0 | 0.2089 | 0.2023 | −0.0067 | [−0.0179; 0.0112] |
| dev | +90 | 5.0 | 0.1303 | 0.1220 | −0.0083 | [−0.0242; 0.0202] |
| confirm | +15 | 0.5 | 0.6211 | 0.6111 | −0.0100 | [−0.0142; 0.0001] |
| confirm | +15 | 2.0 | 0.5464 | 0.5189 | −0.0274 | [−0.0355; −0.0178] |
| confirm | +15 | 5.0 | 0.4006 | 0.4161 | +0.0154 | [−0.0018; 0.0589] |
| confirm | +30 | 0.5 | 0.5058 | 0.5048 | −0.0010 | [−0.0064; 0.0114] |
| confirm | +30 | 2.0 | 0.3917 | 0.3832 | −0.0085 | [−0.0158; −0.0000] |
| confirm | +30 | 5.0 | 0.2439 | 0.2688 | +0.0249 | [0.0097; 0.0633] |
| confirm | +60 | 0.5 | 0.3609 | 0.3646 | +0.0038 | [−0.0044; 0.0215] |
| confirm | +60 | 2.0 | 0.1979 | 0.2021 | +0.0042 | [−0.0077; 0.0289] |
| confirm | +60 | 5.0 | 0.0256 | 0.0568 | +0.0312 | [0.0103; 0.0560] |
| confirm | +90 | 0.5 | 0.2357 | 0.2392 | +0.0035 | [−0.0064; 0.0230] |
| confirm | +90 | 2.0 | 0.0760 | 0.0904 | +0.0145 | [−0.0043; 0.0396] |
| confirm | +90 | 5.0 | -0.0743 | -0.0307 | +0.0436 | [−0.0048; 0.0872] |
| all | +15 | 0.5 | 0.5977 | 0.5913 | −0.0064 | [−0.0111; 0.0021] |
| all | +15 | 2.0 | 0.5554 | 0.5270 | −0.0283 | [−0.0351; −0.0181] |
| all | +15 | 5.0 | 0.4523 | 0.4511 | −0.0011 | [−0.0148; 0.0212] |
| all | +30 | 0.5 | 0.4881 | 0.4886 | +0.0004 | [−0.0037; 0.0071] |
| all | +30 | 2.0 | 0.4037 | 0.3977 | −0.0060 | [−0.0127; 0.0048] |
| all | +30 | 5.0 | 0.3067 | 0.3162 | +0.0096 | [−0.0069; 0.0337] |
| all | +60 | 0.5 | 0.3473 | 0.3501 | +0.0028 | [−0.0029; 0.0102] |
| all | +60 | 2.0 | 0.2419 | 0.2437 | +0.0018 | [−0.0063; 0.0144] |
| all | +60 | 5.0 | 0.1434 | 0.1581 | +0.0147 | [−0.0036; 0.0376] |
| all | +90 | 0.5 | 0.2531 | 0.2512 | −0.0019 | [−0.0085; 0.0067] |
| all | +90 | 2.0 | 0.1529 | 0.1552 | +0.0023 | [−0.0094; 0.0173] |
| all | +90 | 5.0 | 0.0550 | 0.0658 | +0.0108 | [−0.0122; 0.0395] |

**Equivalenza del codice e verifica diretta del build 1.3.1.14**: `equivalence_vendor_build.json` — con `tail_dispersion=0.05` il build 1.3.1.14 e il vendor `noise_renorm` di work_enscal danno lo stesso digest SHA-256 sui campi ensemble (membri, probabilità, quantili, spread, media) → **bit-identici** (`bit_identical=true`). Il replay diretto del build 1.3.1.14 con i **default di produzione** (`noise_support_renorm=True`, `tail_dispersion=0.0`) ha prodotto 24/60 giorni in questa sessione (host condiviso con altri job; log in `verify60_fix13114.log`, casi in `work_13114/verify/results/cases/fix13114/` non pushati): sugli stessi giorni 24 giorni: spread-skill reale@+60 2.842 (fix) vs 2.844 (noise_renorm) vs 3.873 (baseline); BSS5@+60 0.0899 vs 0.0899 vs 0.0675; CRPS@+60 0.04803 vs 0.04802 vs 0.04890; deterministico identico. La differenza con `noise_renorm` (tail 0,05) è dovuta solo a `tail_dispersion` 0 vs 0,05, curva piatta misurata su 40 dev (Δ reliability ≤ 0,001, Δ CRPS ≤ 2,2e−5, Δ BSS ≤ 4e−4).

**Reliability (G1 ≤ 0,10)**: dev 0.0699 → 0.0677 / 0.1347 → 0.0830 / 0.1466 → 0.0607; confirm 0.0834 → 0.1132 / 0.2191 → 0.1294 / 0.3017 → 0.1448; pooled 0.0722 → 0.0860 / 0.1722 → 0.0792 / 0.2038 → 0.0687. In conferma nessuna delle tre soglie scende ≤0,10 (0,1132 / 0,1294 / 0,1448): G1 non è raggiunto; 2 e 5 mm/h migliorano in modo netto rispetto alla baseline (0,2191 → 0,1294 e 0,3017 → 0,1448), 0,5 peggiora di +0,0298 con IC90 che include 0 ([−0,0573; +0,0607]). Dev: tutte e tre ≤0,10 (0,0677 / 0,0830 / 0,0607).

**Deterministico**: confronto giorno per giorno baseline vs fix13114 su `deterministic.brier` e `deterministic.crps_mae` giorni completati del replay diretto 1.3.1.14 (24/60): **384 controlli, 0 differenze**, max |Δ| = 0.0 → deterministico invariato (`deterministic_unchanged.json`; `max_abs_diff` 0).

**Bias di frequenza a +60** (base → var): dev: 0,5 0.834→0.793 · 2 0.971→1.100 · 5 0.844→0.982; confirm: 0,5 0.784→0.758 · 2 0.994→1.144 · 5 0.997→1.207; all: 0,5 0.809→0.775 · 2 0.982→1.120 · 5 0.901→1.065.

**Limiti**: 60 giornate (una ancora/giorno, 40 dev / 20 confirm): non è una climatologia; il confirm ha 20 giorni (IC larghi); verità = mosaico SRI DPC 1 km, non stazioni indipendenti; bootstrap a blocchi di giornata non cattura la dipendenza spaziale interna; regime = terzile osservativo; la misura 60 ancore è la variante `noise_renorm` di work_enscal (stessa formula, verificata bit-identica al build con `tail_dispersion=0.05`), non un replay completo 60 giorni del default `tail_dispersion=0.0` (replay diretto completato su 24/60 giorni: dichiarato); **G1 ≤ 0,10 non è raggiunto in conferma** (0,113 / 0,129 / 0,145): adozione con riserva, direzione confermata; a 0,5 la reliability in conferma peggiora di +0,030 ma l'IC90 include 0.

---

## C. Determinismo e payload

`determinism.json` (script `measure_determinism.py`, synthetic 96×96, 3 lead, 20 membri, config 1.3.1.14):
- stesso `seed_slot` due run: hash **6e106351e840e7ef6c273c73fce17776586fdfc449719e69ef2557479de98fa9** identico (`same_seed_identical=true`);
- seed diverso: hash `872ebdcc5b92103c2696a86545f0d8e2d4ebc4a04699a99ad80556a48c73eaeb` diverso (`different_seed_differs=true`);
- payload per lead: `noise.applied=true`, `noise.support/noise_support="echo"`, `noise.noise_renorm=true`, `noise.support_renorm=true`, `noise.tail_dispersion=0.0`, `tail={factor:1.8, dispersion:0.0, percentile:90.0}`.

---

## D. Test e verifiche

| Verifica | Esito |
|---|---|
| `pytest scripts/tests/radar_engine/test_nowcast_ensemble.py scripts/tests/radar_engine/test_band_noise_bwer.py -q --capture=sys` | **40 passed, 38 warnings in 26.46s** (`pytest_dedicated.txt`; 5 nuovi test 1.3.1.14 in `test_nowcast_ensemble.py`) |
| `pytest scripts/tests/radar_engine -q --capture=sys` | **1113 passed, 317 warnings in 1390.92s (0:23:10)** (`pytest_radar_engine_13114.txt`) |
| `pytest scripts/tests/test_html_js_syntax.py -q --capture=sys` | **1 passed in 4.58s** (`test_html_js_syntax.txt`) |
| `node --check` blocchi `<script>` inline + `sw.js` | **13/13 OK**, sw OK (`node_check.txt`) |
| UI `test_structure_ui.mjs`, `test_sw_cache_policy.mjs`, `test_temporal_slider.mjs`, `test_ensemble_module.mjs` | **PASS** (`ui_tests_13114.txt`) |
| Deterministico (giorni completati del replay diretto) | 384 controlli, 0 differenze (sezione B) |

Nuovi unit test in `scripts/tests/radar_engine/test_nowcast_ensemble.py`:
- `test_noise_support_renorm_restores_masked_band_energy`: dentro il supporto il rumore è esattamente `1/sqrt(f)` volte quello mascherato; l'energia media sul dominio torna quella del rumore non mascherato; fuori dal supporto resta zero;
- `test_noise_support_renorm_guards_without_noise_or_support`: `noise_scale=0` identico con/senza supporto/renorm; `support=None` identico con renorm on/off; supporto vuoto → nessun NaN/inf, rumore zero;
- `test_tail_dispersion_zero_is_honored_not_replaced_by_015`: con coda 1,8 e dispersione 0 i membri sono identici (spread 0), con chiave assente idem (default 0), con 0,15 spread > 0; payload coerente (se il bug `or 0.15` fosse presente, 0 darebbe spread > 0);
- `test_payload_declares_noise_renorm_and_tail_dispersion`: payload produzione + override `noise_support_renorm=False` e `noise_support="domain"`;
- `test_default_config_ensemble_13114`: default config (tail_dispersion 0.0, noise_support_renorm True) e parametri invariati.
- `test_compute_ensemble_on_produces_probabilities`: esteso con i campi payload `ensemble.noise.*`.

---

## E. File e release

- **Nuovo HTML**: `mri-light-1.3.1.14.html` — **4733014 B**, 0 CR, nessun BOM, sha256 **`75a3e4d2da16be200fb7de0e55c7ffaf97ada8c4dfef2b897252d891f1a40a37`**; rimosso `mri-light-1.3.1.13.html`. Modifiche: `APP_VERSION = '1.3.1.14'`, entry changelog 1.3.1.14 in testa (nessun'altra modifica al client).
- **`VERSION`**: 512433 B, sha256 **`77e65271c5457a21855c8520feb53af63cffce26c478093237f93ed0db7e4db6`**, `VERSION=1.3.1.14`, `BUILD=252`, `DATE=2026-12-17`, `APP_FILE=mri-light-1.3.1.14.html`; coda storica byte-identica alla base.
- **`sw.js`**: 36341 B, sha256 **`16e778076b9e6b2fb6038ed5e66cf7065734166968cb1bae6b230c0c02e4e582`**, `CACHE_NAME = 'mri-1.3.1.14'`.
- **`scripts/radar_engine/nowcast_ensemble.py`**: 55685 B, sha256 **`1de5e7d074510221e551eb2aa581b72b359b2c17e8774901f155c2fc6e9f6892`**.
- **`scripts/radar_engine/config.py`**: 73248 B, sha256 **`5039a8d27eb074d9e7dac1aa82c2a239d3cc354830e65f69307eb79e847ce7a4`**.
- **`scripts/tests/radar_engine/test_nowcast_ensemble.py`**: 33526 B, sha256 **`1a1df55bc3393061f3348257f28677eba506a57b64192172ceffea32e611b7d7`**.
- **Evidenze**: `docs/evidence/ensemble_renorm_20261217/` (questo REPORT, `summary_60.json`, `work_enscal_compare_{dev,confirm,all}.json`, `verify60_fix13114.log`, `deterministic_unchanged.json`, `determinism.json`, `equivalence_vendor_build.json`, `pytest_*.txt`, `test_html_js_syntax.txt`, `node_check.txt`, `ui_tests_13114.txt`, più le evidenze post-push nel commit successivo).

**Release / live**:

- **Push `main`** (Data API, non-force con guardia base): commit **`08c12ac8eef6e529d5b821ef5161468af3d859b1`**, tree **`48095de57d55a9265dabc01e427c421ab9421828`**, **1104 blob** (base 1090; 21 voci di delta: 15 ADD — `mri-light-1.3.1.14.html` + 14 file di evidenza —, 1 DEL `mri-light-1.3.1.13.html`, 5 MOD `VERSION`/`sw.js`/`scripts/radar_engine/nowcast_ensemble.py`/`config.py`/`scripts/tests/radar_engine/test_nowcast_ensemble.py`); pre-check blob 21/21 OK su main `5e925193c2ac770675b6068c657b6c92aa86907`, post-check 21/21 OK (`push_13114_stdout.txt`). File su `main` verificati dopo i commit dati automatici (`verify_main_13114.txt`, `main_check.json`, main `97cc6464998fa2f114f0d077614128b4acc71ee7`, 1104 blob): 7/7 blob identici alla build, `mri-light-1.3.1.13.html` assente, `VERSION` head = `VERSION=1.3.1.14` / `BUILD=252` / `DATE=2026-12-17` / `APP_FILE=mri-light-1.3.1.14.html`.
- **Pages**: dispatch `deploy-pages.yml` → run **`50174333314`** `completed success` (22:35:16Z → 22:36:18Z, head `97cc646499`); `index.html` servito **4.733.014 B** sha256 **`75a3e4d2da16be200fb7de0e55c7ffaf97ada8c4dfef2b897252d891f1a40a37`** (0 CR, `MATCH True`); `sw.js` servito 36.341 B sha256 `16e778076b9e6b2fb6038ed5e66cf7065734166968cb1bae6b230c0c02e4e582` (`CACHE_NAME = 'mri-1.3.1.14'`, `MATCH True`) (`deploy_pages_13114.txt`).
- **Verifica live del payload ensemble** (`live_13114.json`, `radar_run_13114.txt`): run radar-engine **`50174349734`** (`workflow_dispatch`, head `97cc646499`, 22:35:21Z → 22:42:29Z, `success`) → `data/radar/nowcast.json` su `main` `generated_at 2026-12-17T22:38:30Z`, `source_slot 2026-12-17T22:25:00Z`, `ensemble.enabled=true`, `applied=true`, **18/18 lead** con `noise.noise_support="echo"`, `noise.noise_renorm=true`, `noise.support_renorm=true`, `noise.tail_dispersion=0.0`, `tail={factor:1.8, dispersion:0.0, percentile:90.0}`; tutti i check `index_match`, `sw_match`, `payload_noise_applied`, `payload_noise_support_echo`, `payload_noise_renorm_true`, `payload_support_renorm_true`, `payload_tail_dispersion_zero`, `payload_leads_consistent` = **true**. (Il dispatch manuale aggiuntivo `50174353362` era in corso sullo stesso head al momento della verifica: non necessario.)
