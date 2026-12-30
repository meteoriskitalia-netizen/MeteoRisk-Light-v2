# NOWCAST_ARCHIVE_SPEC — Archivio delle previsioni e delle osservazioni a pari validita' (nowcast)

**Intervento 4 del disciplinare tecnico-scientifico (§2.2).**
Stato del documento: **2026-12-30**. Snapshot misurato: `main`
`30c162c930930a1241a2727acbcbc659809fe52a` (2026-12-29T23:51:00Z), branch
`nowcast-archive` `88993fff512a`, branch `nowcast-ledger` `b54fda835316`
(2026-12-29T23:49:44Z). Documenti collegati:
`docs/NOWCAST_VERIFICATION.md`, `docs/NOWCAST_LEDGER.md`,
`docs/NOWCAST_PERFORMANCE.json`, `docs/NOWCAST_FIELD.md`.

---

## 1. Scopo e principi

Il §2.2 del disciplinare chiede un sistema di archiviazione delle
osservazioni radar e delle previsioni emesse che, per ogni previsione,
conservi: timestamp di emissione, timestamp dell'osservazione iniziale,
modello di nowcasting, area geografica, lead time, campo previsto, soglie di
precipitazione, parametri utilizzati e versione dell'algoritmo. Quando
arriva una nuova osservazione, la previsione va confrontata con
l'osservazione **avente lo stesso tempo di validita'**; frame temporalmente
diversi non vanno confrontati.

Principi inviolabili:
- **nessun dato inventato**: cio' che non e' archiviato e' dichiarato
  mancante (`VALIDAZIONE NON DISPONIBILE` + motivo), non ricostruito per
  ipotesi;
- **pari validita' verificabile**: il confronto usa esattamente
  `valid_time = source_slot + lead_min` e scarta cio' che non coincide;
- **privacy nulla**: l'archivio contiene solo griglia di precipitazione
  radar (mm/h) e metadati; nessun dato personale, nessun utente, nessun
  dispositivo, nessun indirizzo IP, nessuna centralina privata;
- **licenza**: dati derivati dal prodotto **SRI** del Radar-DPC (CC BY-SA
  4.0); attribuzione e share-alike in `README.md`/`LICENCE.md` dei branch e
  nei flag dell'header del ledger;
- **nessuna perdita di funzionalita'**: gli archivi esistenti restano
  invariati; le aggiunte sono additive.

---

## 2. Stato attuale MISURATO (2026-12-29/30)

| Livello | Dove | Formato / schema | Contenuto | Retention | Misura snapshot |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A. Archivio nowcast emessi | branch ORPHAN `nowcast-archive` | JSON, 1 file per slot `nowcast_archive/YYYY/MM/DD/HHMM.json`, schema `meteorisk.nowcast_archive/1` | slot, `source_slot`, `generated_at`, `available`, `null_reason`, moto, cap, frame usati, referenze WebP (nome/byte/sha256), griglia, tutti i 18 lead con `valid_time` e stats; **dal 2026-12-30** `algorithm_version` e `parameters` | **7 giorni** (`RETENTION_DAYS = 7`, potatura a ogni pubblicazione) | **1.471 file**, 14.213.638 B, media 9.662,6 B (min 1.780, max 9.966), giorni 22–29/12/2026; 18 lead per record; `official: true` su 15/30/60 |
| B. Ledger di verifica | branch ORPHAN `nowcast-ledger` | binario little-endian, 1 file per giorno UTC `nowcast_ledger/YYYY/MM/DD.bin.zst`, schema `meteorisk.nowcast_ledger/1`, record **1102 B** | 3 lead (15/30/60) x 3 soglie (0.5/2.0/5.0): contatori H/M/FA/CN, istogramma congiunto 8x8, FSS per 3 intorni (9/25/49 px); header con slot, generated_ms, grid_w/h, flag licenza/fonte | **nessuna potatura** (archivio lungo) | **37 file giorno**, **5.390 record**, 2.471.935 B compressi (zstd), 2026-11-23T00:25Z -> 2026-12-29T22:40Z; griglia 1200x1400 |
| C. Serie operativa | `main`: `data/radar/nowcast_verification.json` | JSON compatto, schema `meteorisk.nowcast_verification/2` (serie `nowcast_verification_series/1`) | riassunto schema 1 congelato (49 casi, 2026-11-24) + `series.rows`: 1 riga per (slot, lead, soglia, variante) con contingenze nowcast e persistenza, punteggi, picco osservato, centroidi errore; **dal 2026-12-30** anche `mae_mmh`/`rmse_mmh` per le righe nuove | **7 giorni** (potatura per `valid_time`) | 21.075 righe (9.723 verificate `no_orog` + 9.723 `orog`, 1.536 `not_informative`, 93 `not_verifiable`), 17.886.216 B, `generated_at` 2026-12-29T23:48:49Z |
| D. Riassunto compatto | `main` + Pages: `data/radar/nowcast_reliability_live.json` | JSON, schema `meteorisk.nowcast_reliability_live/1` | POD/FAR/CSI/bias + conteggi per lead 15/30/60 x soglie, persistenza; lead 90 null + backtest citato | rigenerato ogni run (deterministico) | 7.305 B |
| E. Backtest statico | `main`: `data/radar/nowcast_reliability.json` | JSON, schema `meteorisk.nowcast_reliability/1` | 24 casi / 12 giornate (2026-11-25), lead 30..180, CSI + FSS 15 km | statico | 3.641 B |

Scrittori: `nowcast-frame.yml` (A, ogni 5 min e su `workflow_run`),
`nowcast-verify.yml` (B, C, D ogni 10 min; verifica a posteriori).
Nessuno di questi file entra nell'artefatto Pages tranne D (la serie C e'
esclusa dal deploy, F06).

### 2.1 Copertura dei requisiti §2.2

| Requisito §2.2 | Stato | Dove / nota |
| :--- | :--- | :--- |
| Timestamp di emissione | **COPERTTO** | A: `generated_at`; B: `generated_ms`; C: `generated_at` del documento + `valid_time` per riga (l'istante di emissione della previsione e' `source_slot`, il run e' registrato in A) |
| Timestamp dell'osservazione iniziale | **COPERTTO** | A: `source_slot`; B/C: `slot_ms`/`source_slot` |
| Modello di nowcasting | **COPERTTO** | A: `source: DPC_SRI`, `motion: optical_flow`, `motion_algorithm: lucas_kanade_pyramidal`, `schema`; B: flag fonte Radar-DPC |
| Area geografica | **PARZIALE** | A: `grid` (crs EPSG:3857, bounds, width/height, resolution_m 1500) e maschera di dominio implicita nel raster; B: `grid_w`/`grid_h` (1200x1400); nessuna sotto-area (regioni/pianure/coste) |
| Lead time | **PARZIALE** | A: tutti i 18 lead 5..90 con `valid_time`, `official`; B/C: solo lead ufficiali **15/30/60**. **+45 e +90** non verificati |
| Campo previsto | **PARZIALE** | **Non** archiviati i raster (stima ~20 MB/slot -> ~5,8 GB/giorno a 288 slot/giorno, scartato). A conserva i metadati che permettono di **ricalcolare** deterministicamente il campo con lo stesso codice (`nowcast_field.compute`); B conserva solo aggregati (istogramma, contatori, FSS) |
| Soglie di precipitazione | **COPERTTO (con limiti)** | C: 0.5/2.0/5.0 mm/h; B: istogramma con bordi 0/0.1/0.5/1/2/5/10/20/inf -> soglie esatte sui bordi, intervallo per soglie interne; A: `stats.area_by_threshold_km2` per 0.5/2/5 |
| Parametri utilizzati | **IMPLEMENTATO ORA (additivo)** | A dal 2026-12-30: `parameters` (scalari effettivi: scala moto, sigma, speed factor, trasporto, truncation, decay, ensemble, reanchor, lead ufficiali); i record storici non lo hanno. La configurazione completa (`config.py`) non e' archiviata |
| Versione dell'algoritmo | **IMPLEMENTATO ORA (additivo)** | A dal 2026-12-30: `algorithm_version = "sha256:" + sha256(nowcast_field.py)`; i record storici non lo hanno; B/C non lo hanno |
| Osservazioni radar | **PARZIALE** | Non archiviate: la verifica riscarica l'SRI DPC al `valid_time` esatto. Se il DPC non serve piu' uno slot storico la verifica futura non e' possibile; B conserva gli aggregati dell'osservato |
| Confronto a pari validita' | **COPERTTO** | Vedi §4: `valid_time` esatto, `source_slot` ricalcolato == archiviato, dominio = maschera nowcast & osservato valido & persistenza valida; un frame con orario diverso non viene accettato (`SriFetcher` indicizza per `time_ms`) |

---

## 3. Formato dell'archivio leggero (livello A, schema `meteorisk.nowcast_archive/1`)

Un record per slot UTC in `nowcast_archive/YYYY/MM/DD/HHMM.json`, scritto da
`scripts/radar_engine/nowcast_archive.py`:

- identificazione: `schema`, `slot`, `slot_basis` (`source_slot` o
  `generated_at` se il nowcast non e' disponibile), `source_slot`,
  `generated_at`, `source`, `unit`, `available`, `null_reason`;
- algoritmo: `algorithm_version` (sha256 di `nowcast_field.py`),
  `parameters` (`official_leads`, `leads_total`, `motion_algorithm`,
  `motion_scale`, `motion_scale_sigma_px`, `motion_scale_max_lead_min`,
  `motion_smoothing_px`, `motion_speed_factor`, `motion_extended`,
  `motion_extended_sigma_px`, `transport_mode`, `transport_order`,
  `transport_coarse_factor`, `transport_coarse_method`,
  `hf_restore_enabled`, `hf_restore_method`, `mass_growth_capped`,
  `truncation_max_lead_min`, `decay_enabled`, `decay_method`,
  `evolution_enabled`, `spectral_evolution_enabled`, `ensemble_enabled`,
  `ensemble_members`, `reanchor_window_min`);
- moto: `motion`, `motion_algorithm`, `motion_pairs`, `motion_stats`
  (median/p95 speed, pixels_over_cap), `speed_cap_kmh`, `speed_cap_mode`,
  contatori vettori oltre cap/sostituiti/azzerati, pixel riempiti;
- frame: `frames_used`, `frames_origin`, `frames_slots`;
- lead: `leads[]` con `lead_min`, `valid_time`, `image`, `official`, `stats`
  (max/mean mm/h, pixel pioggia, area per soglia, pixel pubblicati);
- griglia: `grid` (crs, bounds, width, height, resolution_m);
- immagini: `images` {nome: {name, bytes, sha256, present}} — **solo
  riferimenti**, i WebP non sono copiati;
- `limits`.

Il record viene scritto anche con `available: false` (misura la
disponibilita' del layer). La cartella e' pubblicata sul branch ORPHAN
`nowcast-archive` (commit senza parent, `--force-with-lease`), mai su `main`,
mai su Pages.

**Perche' non il campo float**: 18 lead x 1200 x 1400 float32 ~ 121 MB/run
(12 lead ~ 80 MB); 288 slot/giorno stimati ~ 5,8 GB/giorno. Scelta dichiarata:
si conserva il necessario per **ricalcolare** il campo con lo stesso codice;
il campo esatto non e' ricostruibile con un codice diverso (limite).

---

## 4. Regola di pari validita' (implementata in `nowcast_verify.py`)

1. **Finestra archiviata**: 6 frame SRI consecutivi a 5 minuti terminanti in
   `source_slot` (25 min di storia); < 3 frame -> `not_verifiable` con
   `sri_frames_lt_3` (o `pending` dentro la grazia).
2. **Ricalcolo**: `nowcast_field.compute` con configurazione di verifica
   (solo lead ufficiali 15/30/60, ensemble e nuvole off; orografia primaria
   secondo `config.py`: `no_orog`). Il `source_slot` ricalcolato deve essere
   **identico** a quello archiviato; altrimenti tutte le righe dello slot
   sono `not_verifiable` con `recomputed_source_slot_mismatch` (nessun
   punteggio su un istante diverso).
3. **Osservato**: scaricato ancorato a `valid_time`. `SriFetcher.get(ts)`
   restituisce solo il raster memorizzato sotto `time_ms == ts` (la cache e'
   indicizzata per `time_ms`: un frame con orario diverso viene ignorato e
   trattato come mancante). Un osservato mancante entro la grazia di
   **90 minuti** lascia lo slot `pending` (ritentato); dopo la grazia
   produce righe `not_verifiable` con `observed_missing`. Non esiste un
   accoppiamento "al frame piu' vicino".
4. **Dominio**: `dom = domain_mask_nowcast & valid_mask_observed &
   valid_mask_persistence`; fuori dal dominio non si conta nulla.
5. **Soglie**: 0.5 / 2.0 / 5.0 mm/h (costanti del verifier); 3 righe per
   lead; variante primaria e variante A/B `orog` con righe separate
   (`variant`).
6. **Stati**:
   - `verified`: osservato presente, punteggi calcolati (`null` se il
     denominatore e' 0, mai zeri inventati); include `mae_mmh`/`rmse_mmh`;
   - `not_informative`: osservato con < 100 pixel >= 0.5 mm/h (tutti i
     punteggi sarebbero "correct negative");
   - `not_verifiable`: `null_reason` obbligatorio (`observed_missing`,
     `sri_frames_lt_3`, `recomputed_source_slot_mismatch`,
     `lead_not_computed`, ...).
7. **Finalizza-una-volta**: uno slot viene valutato solo quando tutti i lead
   ufficiali presenti nell'archivio sono risolti; poi si ricalcola una volta
   e si aggiungono le righe (dedup per `(source_slot, lead_min,
   threshold_mmh, variant)`).

---

## 5. Specifica proposta per colmare i gap (v2 — **NON IMPLEMENTATA**)

I punti seguenti sono **proposte dichiarate**, non implementate in questo
intervento; servono a coprire i requisiti §2.2/§2.3/§2.4/§2.5 oggi mancanti
senza cambiare gli archivi v1 esistenti.

### 5.1 Ledger v2 (`meteorisk.nowcast_ledger/2`)

Per conservare a lungo termine (senza raster) anche:
- **lead +45 e +90** (5 lead invece di 3; il nowcast li produce gia' nel
  payload, `LEADS_MIN` 5..90 passo 5);
- **MAE/RMSE esatti** per (lead): `sum_abs` (float64) e `sum_sq` (float64)
  su `n_pixels` (u32), ricavati dagli stessi array gia' in memoria nella
  verifica; pooled dai campi = `sum_abs / sum_n`, `sqrt(sum_sq / sum_n)`;
- **contatori di persistenza** per (lead, soglia): 4 u32 in piu' per
  cella, per il confronto sul lungo periodo;
- **contatori per area** (nord, centro, sud, isole, montagna, pianura,
  costa): 7 aree x 5 lead x 3 soglie x 4 u32; richiede maschere di area
  definite una volta (geometria derivata da `data/geography/`, da
  dichiarare nella spec) e calcolate sullo stesso dominio della verifica;
- **versione algoritmo**: `algorithm_version_id` u16 (tabella di mapping
  verso `sha256` del sorgente) + `parameters_hash` (sha256 della coda dei
  parametri effettivi, gia' in A).

Layout indicativo (da fissare con test dedicati prima del rilascio):
header con magic `NLG2`, version=2, `algorithm_version_id`,
`parameters_hash[8]`, contatori e FSS come v1 (estesi ai 5 lead), poi
`persistence` e `mae_rmse` (5 lead x 2 double + u32) e `area_counters`
(7 x 5 x 3 x 4 u32). Dimensione stimata per record ~2,0–2,3 KB contro
1102 B; a 288 slot/giorno ~6,6–7,6 MB/anno compressi (misura da fare).
**Compatibilita'**: un file giorno v1 resta leggibile da un lettore che
riconosce `version` nell'header; i giorni nuovi usano v2 solo se il file
del giorno non esiste (un giorno non mescola versioni). Implementazione
richiesta: `pack`/`unpack` v2, test roundtrip, estrazione metriche
(`nowcast_performance.py`) aggiornata, migrazione NON retroattiva (i 37
giorni v1 restano v1 e i lead 45/90 partono da zero).

### 5.2 Archivio leggero v1 (A) — estensione additiva (fatta il 2026-12-30)

Gia' aggiunti `algorithm_version` e `parameters`; resta proposto:
- `field_sha256` per lead (hash del raster float nativo) per verificare a
  posteriori che il ricalcolo coincida anche nel campo e non solo nel
  `source_slot` (oggi si confronta `source_slot` e i punteggi);
- `config_hash` dell'intera configurazione effettiva usata dal run.

### 5.3 Archiviazione raster (opzione scartata)

Salvare i campi float 18 lead x 1200 x 1400 a 1 km (~121 MB/run, ~5,8
GB/giorno) e' insostenibile sul repo (~25 GB totali) e non necessaria per
le metriche richieste; si preferisce il ricalcolo deterministico con
`algorithm_version`. Se in futuro servisse il replay con codice diverso,
l'alternativa e' un object storage esterno con retention a scelta; non e'
implementata (nessun account/credenziale nuova).

### 5.4 Soglie e aree configurabili

- **Soglie**: gia' configurabili nell'estrattore `nowcast_performance.py`
  (qualsiasi bordo dell'istogramma: 0.1/0.5/1/2/5/10/20 mm/h esatto;
  soglia interna -> solo intervallo). Per soglie arbitrarie esatte serve
  un ledger v2 con istogramma a bordi configurati o un archivio raster.
- **Aree**: con il ledger v2 §5.1 i contatori per area sono calcolati
  all'ingestione con le stesse maschere del dominio; la definizione delle
  aree (nord/centro/sud/isole/montagna/pianura/costa) va scritta in una
  spec di geometria e verificata con test; oggi lo stato e'
  `VALIDAZIONE NON DISPONIBILE` (`ledger_v1_and_series_have_no_spatial_breakdown`).

### 5.5 Lead 45 e 90 nella verifica operativa

Il verifier (`_compute_config`) oggi limita il ricalcolo a
`OFFICIAL_LEADS = (15, 30, 60)`; i lead 45 e 90 sono prodotti dal motore
per il player ma non verificati. Proposta: estendere il ledger v2 a 5 lead
e, nello stesso momento, aggiungere `EXTRA_VERIFICATION_LEADS = (45, 90)`
al ricalcolo di verifica con righe `leads` 45/90 nella serie (stesso
schema, stesse soglie) e un campo `official` distinto; il riassunto
`nowcast_reliability_live.json` va aggiornato contestualmente (schema
nuovo) per non rompere il lettore attuale. **Non fatto ora**: richiede una
release del workflow di verifica e il formato ledger v2; i dati storici per
45/90 non esistono e non sono ricostruibili senza ricalcolo dal DPC (non
eseguito).

---

## 6. Ricostruzione e riproduzione

- **Leggere il ledger lungo**: `nowcast_ledger.iter_records(root)` legge
  `YYYY/MM/DD.bin.zst` (zstandard) o `.bin.gz`; ogni record e' 1102 B
  (schema v1). `nowcast_ledger.record_summary(rec)` ne da' la vista
  leggibile; `contingency_from_hist(hist, t)` ricostruisce i conteggi per
  soglie sui bordi e l'intervallo per soglie interne.
- **Ricostruire una previsione**: dal record A (slot, `frames_slots`,
  `parameters`) si riscaricano i 6 frame SRI allo stesso slot e si chiama
  `nowcast_field.compute` con la configurazione di verifica; il campo
  ricostruito e' valido solo con lo stesso `algorithm_version`. Il verifier
  fa esattamente questo in `verify_pending`; replay manuale:
  `scripts/validation/nowcast_replay.py` (confronto con persistenza).
- **Ricalcolare le metriche**: `python -m scripts.quality.nowcast_performance
  --ledger-dir <snapshot>/nowcast_ledger --ledger-commit <sha>
  --verification data/radar/nowcast_verification.json --live
  data/radar/nowcast_reliability_live.json --backtest
  data/radar/nowcast_reliability.json --out docs/NOWCAST_PERFORMANCE.json`
  (deterministico: stessi input -> stessi byte; `generated_at` = dalla
  serie o `--generated-at`).
- **Scaricare il ledger**: l'API GitHub espone il branch come tarball
  (`/repos/<repo>/tarball/<commit>`); il commit e' registrato in
  `NOWCAST_PERFORMANCE.json.sources.ledger.commit`. Lo snapshot usato qui
  e' `b54fda83...` (37 file giorno, 2.471.935 B compressi).
- **Test**: `scripts/tests/test_nowcast_performance.py` (estrazione,
  contingenze note, FSS multi-scala, soglie, filtri, coerenza live,
  MAE/RMSE, blocchi non disponibili, archivio, CLI deterministica) +
  `test_nowcast_archive_verify.py`, `test_nowcast_ledger.py`,
  `test_nowcast_reliability_live.py`, `test_nowcast_verify_workflow.py`.

---

## 7. Limiti e stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Archivio leggero A (metadati, 7 gg) + `algorithm_version`/`parameters` | **COMPLETATO E VERIFICATO** (test; nessun run reale nuovo in questa sessione) |
| Ledger B v1 (aggregati lunghi) + estrazione metriche | **COMPLETATO E VERIFICATO** (37 giorni reali, coerenza 9/9 col riassunto live) |
| Pari validita' del confronto (stesso `valid_time`, `source_slot` identico) | **COMPLETATO E VERIFICATO** (codice + test; nessun caso reale di mismatch nel campione) |
| Archivio delle **osservazioni** e del **campo previsto** | **BLOCCATO DA DATI MANCANTI / NON IMPLEMENTATO** (proposta §5.3 scartata per costo; ricalcolo deterministico con stesso codice, limite dichiarato) |
| Lead +45 e +90 operativi | **BLOCCATO DA DATI MANCANTI** (proposta §5.5: ledger v2) |
| MAE/RMSE storici | **BLOCCATO DA DATI MANCANTI** (calcolati da ora in `nowcast_verify.scores_row` per le righe nuove) |
| Ripartizione geografica | **BLOCCATO DA DATI MANCANTI** (proposta §5.1) |
| Ledger v2 (5 lead, MAE/RMSE, aree, persistenza, versione) | **NON IMPLEMENTATO** (specifica §5.1) |
| Validazione indipendente | **NON ESEGUITA** (nessun holdout ne' dataset indipendente) |

Privacy: nessun dato personale in nessun livello; i record contengono solo
precipitazione radar su griglia e metadati di run. Licenza: opere derivate
Radar-DPC SRI, CC BY-SA 4.0.
