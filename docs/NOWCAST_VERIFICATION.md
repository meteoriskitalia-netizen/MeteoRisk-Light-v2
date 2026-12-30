# Verifica automatica del nowcast del campo di pioggia

Stato: **2026-11-24** — raccolta e verifica pronte per l'evento della notte
2026-11-24/25. La raccolta parte al primo run `radar-engine` successivo al
push del workflow (branch `nowcast-archive` assente -> creato dal run).

## Cosa fa, in tre pezzi

1. **Archivio leggero dei nowcast emessi** —
   `scripts/radar_engine/nowcast_archive.py`.
   Ogni run copia `data/radar/nowcast.json` in
   `nowcast_archive/YYYY/MM/DD/HHMM.json` (ora UTC dello slot) dentro
   `$RUNNER_TEMP`. Il branch ORPHAN `nowcast-archive` pubblica la directory con
   commit senza parent e `--force-with-lease`, come `radar-history`,
   `predictions-archive` e `srt1-province-archive`. **Mai su `main`, mai
   nell'artefatto Pages.**

2. **Verifica a posteriori** — `scripts/radar_engine/nowcast_verify.py`.
   Quando lo slot osservato di un `valid_time` archiviato e' disponibile,
   scarica l'SRI osservato, **ricalcola** il nowcast dallo stesso slot con lo
   stesso codice (`nowcast_field.compute`) e calcola CSI/POD/FAR di nowcast e
   persistenza alle soglie gia' dichiarate **0.5 / 2.0 / 5.0 mm/h**. La serie
   viene accumulata in `data/radar/nowcast_verification.json`.

3. **Report per evento** — `scripts/validation/nowcast_event_report.py`.
   Riassunto a mano su un intervallo di date, con CSI per lead, confronto con
   la persistenza e casi migliori/peggiori con coordinate.

## Archivio: schema e costi

Schema: `meteorisk.nowcast_archive/1`. Un record per slot contiene:

- `slot`, `slot_basis` (`source_slot` oppure `generated_at` se il nowcast non
  e' disponibile), `source_slot`, `generated_at`, `available`, `null_reason`;
- `motion`, `motion_algorithm`, `motion_pairs`, `motion_stats`,
  `speed_cap_kmh`, `speed_cap_mode`, `vectors_zeroed_by_cap`;
- `frames_used`, `frames_origin`, `frames_slots`;
- `leads[]` con `lead_min`, `valid_time`, `image`, `stats`;
- `grid` (crs/bounds/width/height/risoluzione) e `images` con **nome, byte e
  sha256** dei tre WebP. I WebP **non** vengono copiati.

Retention: **7 giorni** (`RETENTION_DAYS = 7`), potatura a ogni pubblicazione.

Costo MISURATO il 2026-11-24 su 6 slot reali (06:00–11:00Z):

| voce | valore |
| :--- | ---: |
| record | 6 |
| byte totali | 13.032 |
| byte/record | 2.172 (2.166–2.179) |
| record/giorno | 144 (un run ogni 10 min) – 288 (slots DPC ogni 5 min) |
| byte/giorno | ~0,31 – 0,62 MB |
| byte vivi a 7 giorni | ~2,2 – 4,4 MB |

I record `available: false` sono piu' piccoli (nessun lead) e vengono scritti
lo stesso: servono a misurare la disponibilita' del layer, non solo i casi con
pioggia.

## Verifica: semantica (nessun valore inventato)

Ogni riga della serie e' per `(source_slot, lead_min, threshold_mmh)`:

```
source_slot, lead_min, valid_time, threshold_mmh, status,
n_px_observed, domain_pixels,
n_px_observed_ge_threshold, n_px_predicted_ge_threshold,
csi_nowcast, pod, far, hits, misses, false_alarms, correct_negatives,
csi_persistenza, pod_persistenza, far_persistenza,
hits_persistenza, misses_persistenza, false_alarms_persistenza,
correct_negatives_persistenza,
beats_persistence, peak_observed {mmh, lat, lon},
error_location {false_alarm_centroid, miss_centroid}
```

Stati:

| stato | significato |
| :--- | :--- |
| `verified` | osservato presente e punteggi calcolati. I punteggi possono essere `null` se il denominatore e' zero (es. nessun pixel sopra soglia): non sono zeri. |
| `not_informative` | osservato presente ma < 100 pixel >= 0.5 mm/h: i punteggi sarebbero tutti "correct negative". |
| `not_verifiable` | osservato assente/non pubblicato dopo la grazia, oppure ricalcolo non riuscito/non coerente. Porta **sempre** `null_reason` (`observed_missing`, `observed_slot_mismatch`, `sri_frames_lt_3`, `recomputed_source_slot_mismatch`, ...). |

Regole dichiarate:

- soglie: **0.5 / 2.0 / 5.0 mm/h** (le stesse di `nowcast_field.VERIFY_THRESHOLDS_MMH`);
- lead: **15 / 30 / 60 min**;
- persistenza = campo SRI dello slot sorgente, fermo;
- dominio = maschera valida del nowcast & maschera valida dell'osservato;
- `beats_persistence` per riga = `csi_nowcast > csi_persistenza` (null se uno
  dei due non e' definito);
- grazia osservato: **90 min** dopo `valid_time`. Prima della grazia la coppia
  resta `pending` e viene ritentata; dopo, l'assenza produce una riga
  `not_verifiable` con motivo. Il ritardo DPC misurato e' ~7 min: 90 e' un
  margine dichiarato, non una misura;
- nessuna soglia nuova e nessun punteggio pubblicato con osservato mancante.

Efficienza: la verifica ricalcola il nowcast dallo slot archiviato (la copia
leggera non contiene il campo float). Una coppia (slot, lead) costa 6 SRI per
la finestra + 1 osservato. Nel run operativo i tre lead di uno stesso slot
cadono in run diversi: ~21 download/slot complessivi. Limite per run:
`--max-slots 12` (i residui restano per il run successivo). Un guasto di rete
o un record corrotto e' un `[WARN]`; il workflow ha `continue-on-error` e il
run radar prosegue.

## Schema 2 e compatibilita' con lo schema 1

`data/radar/nowcast_verification.json` conserva **intatte le metriche** del
riassunto schema 1 (i 49 casi, `decision_rule`, `leads`, `beats_persistence`,
...). Dal 2026-12-28 il top-level `generated_at` avanza a ogni aggiornamento
della serie (= `series.generated_at`, campo canonico di freschezza); l'istante
originale del riassunto schema 1 resta in `summary_generated_at` e il blocco
`freshness` lo dichiara. Il modulo aggiunge in coda:

```json
{
  "schema": "meteorisk.nowcast_verification/2",
  "schema_version": 2,
  "compatibility": {
    "previous_schema": "meteorisk.nowcast_verification/1",
    "summary_keys_preserved": true,
    "canonical_freshness_field": "generated_at"
  },
  "summary_generated_at": "2026-11-24T11:26:55Z",
  "freshness": {"canonical_field": "generated_at", "series_generated_at": "..."},
  "series": {
    "schema": "meteorisk.nowcast_verification_series/1",
    "retention_days": 7,
    "thresholds_mmh": [0.5, 2.0, 5.0],
    "leads_min": [15, 30, 60],
    "counts": {...},
    "rows": [...]
  }
}
```

Un lettore dello schema 1 continua a leggere le stesse chiavi con gli stessi
valori metrici; l'unica chiave che avanza e' `generated_at` (freschezza del
documento), con l'originale preservato in `summary_generated_at` (verificato
nel test `test_schema2_keeps_schema1_summary`). Le chiavi nuove sono additive:
un lettore che ignora `series` non cambia comportamento.
La serie ha retention **7 giorni** e non viene riscritta quando non ci sono
righe nuove (nessun commit ogni 10 minuti a vuoto). Costo MISURATO: 54 righe
= 59.967 byte (1.110 B/riga); a 144 slot/giorno × 3 lead × 3 soglie = 1.296
righe/giorno, ~1,44 MB/giorno e ~10 MB vivi a 7 giorni (il file resta in
`data/radar/` ed entra nell'artefatto Pages: e' il motivo della retention
corta).

## Prova end-to-end (2026-11-24, dato reale)

6 slot passati, 06:00–11:00Z, con il codice di produzione e SRI DPC reale:

- archivio: 6/6 record, tutti `available: true`;
- verifica: **6/6 slot**, **54/54 righe verificate**, 0 non verificabili,
  54 download SRI, **65,9 s** (11,0 s/slot);
- confronto con `scripts/validation/nowcast_replay.py` sullo stesso intervallo:
  **54/54 coppie identiche** per hits/misses/false alarms/correct negatives,
  sia nowcast sia persistenza.

CSI medi della prova:

| lead | righe | CSI nowcast | CSI persistenza | vinte/perse/pari |
| ---: | ---: | ---: | ---: | ---: |
| 15 min | 18 | 0,309 | 0,238 | 10/6/2 |
| 30 min | 18 | 0,146 | 0,140 | 6/9/3 |
| 60 min | 18 | 0,043 | 0,077 | 4/10/4 |

Pooled su tutte le righe: nowcast **0,237** vs persistenza **0,233**
(20 vittorie, 25 sconfitte, 9 pari). A 60 minuti il nowcast **perde** contro
la persistenza: e' un risultato, non un guasto, ed e' coerente con il limite
dichiarato del trasporto puro (oltre 30 minuti l'affidabilita' cala).

Le 54 righe sono nel file consegnato, con `series.notes` e
`series.provenance` che dichiarano la provenienza della prova.

## Come si usa domani mattina

```bash
python scripts/validation/nowcast_event_report.py \
    --from 2026-11-24T18 --to 2026-11-25T12
```

Opzioni: `--json FILE`, `--markdown FILE`, `--verification PATH`,
`--tz Europe/Rome`. Il filtro e' su `valid_time`: un nowcast emesso prima
delle 18 ma valido dopo le 18 rientra nell'evento. Senza `--tz` un istante
senza `Z`/offset e' letto come **UTC** e il report lo dichiara; con
`--tz Europe/Rome` l'esempio `2026-11-24T18` copre dalle 17:00Z (ora locale
18:00). Se la serie e' vuota il report scrive "nessun dato": non stampa zeri
travestiti da misura.

## File

| file | ruolo |
| :--- | :--- |
| `scripts/radar_engine/nowcast_archive.py` | copia leggera per slot + retention + docs del branch |
| `scripts/radar_engine/nowcast_verify.py` | verifica a posteriori + serie schema 2 |
| `scripts/validation/nowcast_event_report.py` | report per intervallo di date |
| `scripts/tests/radar_engine/test_nowcast_archive_verify.py` | 8 test (archivio, osservato mancante, replay, schema 2, report) |
| `.github/workflows/radar-engine.yml` | restore/archivio/verifica/publish del branch `nowcast-archive` |
| `data/radar/nowcast_verification.json` | riassunto schema 1 + serie schema 2 |

## Limiti dichiarati

- La verifica ricalcola il nowcast: se il codice cambia, le righe nuove possono
  non essere comparabili con le vecchie. Il campo `source_slot` ricalcolato
  deve coincidere con l'archiviato, altrimenti la riga e' `not_verifiable`.
- L'archivio conserva metadati, non il campo: non permette di rigiocare una
  previsione con un codice diverso da quello attuale.
- La persistenza e' il campo fermo, non un NWP: e' la baseline dichiarata.
- La grazia di 90 minuti e' una scelta, non una misura del ritardo DPC.
- Il branch `nowcast-archive` viene creato dal primo run dopo il push: fino a
  quel momento la raccolta non e' attiva. Non e' stato creato da questa
  sessione (nessun push eseguito).

## Insieme di file da pubblicare (verificato contro `main`)

Confronto con `main` remoto (`meteoriskitalia-netizen/MeteoRisk-Light-v2`,
2026-11-24):

| file | azione | base remota |
| :--- | :--- | :--- |
| `scripts/radar_engine/nowcast_archive.py` | ADD | assente su `main` (404) |
| `scripts/radar_engine/nowcast_verify.py` | ADD | assente su `main` |
| `scripts/validation/nowcast_event_report.py` | ADD | assente su `main` |
| `scripts/tests/radar_engine/test_nowcast_archive_verify.py` | ADD | assente su `main` |
| `docs/NOWCAST_VERIFICATION.md` | ADD | assente su `main` |
| `.github/workflows/radar-engine.yml` | UPDATE | il diff contro `main` e' **solo** l'aggiunta dei 4 step/nowcast (156 righe aggiunte, 2 sostituite: le due righe `ORDER` dei tempi) |
| `data/radar/nowcast_verification.json` | UPDATE | il riassunto schema 1 e' **identico** a `main` (49 casi); si aggiungono `schema 2` + `series` |
| `docs/NOWCAST_FIELD.md` | UPDATE | +9 righe (rimando a questo documento) |

⚠️ **NON pubblicare `scripts/radar_engine/main.py` da questa copia di lavoro**:
rispetto a `main` e' piu' vecchio di 5 righe (mancano
`cell_kept_by_overlap`, `storm_kept_by_overlap`, `cell_reids_stitched`,
`storm_reids_stitched`). La copia locale e' una base precedente e
sovrascriverebbe il fix presente su `main`. Il wiring del nowcast in
`main.py` e' gia' su `main` e non richiede modifiche per questa funzione.

`scripts/radar_engine/nowcast_field.py`, `scripts/validation/nowcast_replay.py`,
`scripts/tests/radar_engine/test_nowcast_field.py` e `docs/NOWCAST_REPLAY.md`
sono **byte-identici** a `main`: non sono un delta e non vanno ricaricati.

## Aggiornamento 2026-12-20 - serializzazione compatta e artifact Pages

- Le scritture di `data/radar/nowcast_verification.json` (`merge_rows_file`,
  `merge_series` da `--merge-rows`, scrittura finale) usano JSON compatto
  (`separators=(",", ":")`, niente `indent=1`): misurato 22.180.858 B -> ~17,1 MB
  a parita' di righe/valori (nessuna riga o campo rimosso; la serie resta a
  7 giorni).
- Il file non e' referenziato dal client (`mri-light-*.html`: l'unica occorrenza
  del nome e' nel testo del changelog): `deploy-pages.yml`, `radar-engine.yml`,
  `nowcast-frame.yml` e `update-weather-data.yml` lo rimuovono da `_site` dopo la
  copia di `data/radar` (non entra piu' nell'artifact Pages).
- Il blocco di testa schema 1 (riassunto 49 casi, `generated_at`
  2026-11-24T11:26:55Z) resta INVARIATO per compatibilita' dei lettori v1
  (vedi `compatibility.summary_note`); il `generated_at` aggiornato della serie
  e' in `series.generated_at`.

## Aggiornamento 2026-12-29 - 8b: riassunto compatto per il pannello Fonti & Metodologie

Decisione utente (opzione b): un file **compatto** con POD/FAR/CSI + bias per
lead, pubblicato su Pages, mostrato nel pannello Fonti & Metodologie. La serie
completa (`nowcast_verification.json`, ~18 MB, retention 7 giorni) resta
esclusa dall'artifact Pages (F06).

- **File**: `data/radar/nowcast_reliability_live.json`, schema
  `meteorisk.nowcast_reliability_live/1`.
  **NON e' `data/radar/nowcast_reliability.json`**: quello e' il backtest
  statico (`meteorisk.nowcast_reliability/1`, 24 casi, 12 giornate,
  2026-11-25) letto da `nowcast_field.load_reliability` e incorporato in
  `nowcast.json` -> `reliability_by_lead` (usato dalla legenda del nowcast).
  I due file convivono: il primo e' la **verifica operativa** in continuo, il
  secondo il **backtest** per orizzonte. Il riassunto cita il backtest in
  `reliability_backtest` (solo lead 30/60/90) senza ricopiarlo ne' ricalcolarlo.
- **Generatore**: `scripts/radar_engine/nowcast_reliability_live.py`
  (funzione pura `build_summary`, CLI `--verification`, `--out`,
  `--backtest-reliability`, `--variant`). Deterministico: `generated_at` e'
  copiato dal documento di verifica e nessun campo dipende dall'ora del run;
  due esecuzioni sullo stesso file danno byte identici (nessun commit a vuoto).
- **Workflow** `nowcast-verify.yml`: step
  `Genera riassunto compatto nowcast_reliability_live.json` (`if: always()`,
  dopo la verifica) + lo step di commit autonomo pubblica sulla `main`
  entrambi i file (`nowcast_verification.json` e
  `nowcast_reliability_live.json`) e rigenera il riassunto dopo il
  `--merge-rows`; il riepilogo del run stampa la tabella POD/FAR/CSI/bias.
- **Pages**: il file sta in `data/radar/` e viene copiato in `_site` da
  `deploy-pages.yml`, `update-weather-data.yml`, `nowcast-frame.yml` e
  `radar-engine.yml`. F06 esclude la serie completa: i primi tre rimuovono
  solo `_site/data/radar/nowcast_verification.json`; `radar-engine.yml` usa
  il glob `_site/data/radar/nowcast_verif*.json`, che **non** matcha
  `nowcast_reliability_live.json` (nome scelto anche per questo).
- **Definizioni** (le stesse del verifier, nessuna formula nuova):
  contingenze pooled sui pixel delle righe `status == "verified"`;
  `POD = H/(H+M)`, `FAR = FA/(H+FA)`, `CSI = H/(H+M+FA)`
  (`nowcast_verify._pooled`, che ora espone anche `bias`,
  `bias_persistenza` e i conteggi di persistenza), `bias = (H+FA)/(H+M)`
  (frequency bias, stessa formula di `nowcast_field.bias_by_lead`).
  Persistenza = campo SRI dello slot sorgente tenuto fermo. Variante primaria
  `no_orog` (`orographic_enhancement.enabled = false` in `config.py`); la
  variante `orog` resta nella serie per l'A/B e non entra nel riassunto.
  Soglie `0.5 / 2.0 / 5.0 mm/h`; lead ufficiali `15 / 30 / 60 min`.
- **Schema**: metadati (`schema`, `generated_at`, `measured_on`, `cases`,
  `days`, `source`, `method`, `definitions`, `thresholds_mmh`,
  `leads_official_min`, `variant`, `sample {cases, days, slots,
  first_valid_time, last_valid_time, rows, rows_primary_variant,
  rows_verified, rows_not_informative, rows_not_verifiable, retention_days}`,
  `limits`), `horizons` per lead `"15"`, `"30"`, `"60"`, `"90"`: per i lead
  ufficiali `thresholds` con chiavi `"0.5"`, `"2.0"`, `"5.0"` e per ciascuna
  `cases`, `verified_rows`, `nowcast {pod, far, csi, bias, hits, misses,
  false_alarms, correct_negatives}`, `persistence {stessi campi}`,
  `beats_persistence`, `null_reason`; per `"90"`:
  `thresholds: {}` e `null_reason:
  "lead_not_in_official_verification_leads"` (la serie operativa non misura
  il lead 90) + `reliability_backtest.by_lead["90"]` con il CSI del backtest.
  Valori `null` quando il denominatore e' 0 o non ci sono righe verificate
  (`null_reason: "no_verified_rows"`), mai zeri inventati.
- **Misure reali sul file di main del 2026-12-29T20:43:09Z** (serie
  22/12 20:45Z -> 28/12 10:10Z verificate; 7 giorni, 1.124 slot, 10.023 righe
  verificate `no_orog`): file **7.326 B**, sha256 `3f5bfe6b...67f528c`;
  lead +30: soglia 0.5 POD 0,6418 FAR 0,3594 CSI 0,4719 bias 1,0019
  (persistenza CSI 0,3998); soglia 2.0 POD 0,5581 FAR 0,4510 CSI 0,3827
  bias 1,0165; soglia 5.0 POD 0,4527 FAR 0,5533 CSI 0,2901 bias 1,0135.
  Lead +60: CSI 0,3136 / 0,2216 / 0,1402 (bias 0,9942 / 1,0219 / 0,9968).
  Lead +90: null dalla serie; backtest CSI 0,3513 contro persistenza 0,2852
  (24 casi, 12 giornate, 2026-11-25).
- **Limiti**: finestra mobile di 7 giorni (non climatologia); lead verificati
  solo 15/30/60 (il 90 e' null + backtest citato); contingenza pooled sui
  pixel (non indipendenti, non statistica per evento); escluse dalle metriche
  le righe `not_informative` (<100 pixel osservati >=0.5 mm/h) e
  `not_verifiable`, contate in `sample`; variante primaria `no_orog`; il
  riassunto schema 1 (49 casi, 2026-11-24) non viene ricalcolato. Nota: il
  monitor C3 `nowcast_field.bias_by_lead` somma le righe verificate di
  entrambe le varianti; il riassunto usa SOLO `no_orog`, quindi i bias
  possono differire leggermente da `nowcast.json.bias_by_lead`.
- **Test**: `scripts/tests/radar_engine/test_nowcast_reliability_live.py`
  (contingenza nota -> POD/FAR/CSI/bias attesi, zeri/null, coerenza con
  `nowcast_field.bias_by_lead`, lead 90 null + backtest citato, determinismo,
  compattezza <20 KB, CLI e file mancante) +
  `scripts/tests/test_nowcast_verify_workflow.py` (step generatore, commit di
  entrambi i file, F06 che non esclude il riassunto).

## Aggiornamento 2026-12-30 — Intervento 4 (§2 del disciplinare): verifica storica, archivio a pari validita', metriche

Questo blocco integra il documento (le sezioni precedenti restano valide)
con l'audit misurato del sistema di nowcasting, l'analisi dello scostamento
rispetto al §2, le metriche calcolate e i deliverable:
`docs/NOWCAST_ARCHIVE_SPEC.md` e `docs/NOWCAST_PERFORMANCE.json`.

### 1. Audit dell'algoritmo (§2.1) — misura, non stima

| Voce | Valore misurato / dichiarato | Fonte |
| :--- | :--- | :--- |
| Prodotto radar | DPC **SRI** (Surface Rainfall Intensity, mm/h, Float32), griglia **1200x1400 a 1 km**, cadenza SRI 5 min (PT5M) | `nowcast_field.py`, `docs/NOWCAST_FIELD.md` |
| Frequenza di aggiornamento | `nowcast-frame.yml`: cron `3,8,13,18,23,28,33,38,43,48,53,58 * * * *` (ogni 5 min) + `workflow_run` su radar-engine; `radar-engine` via cron-job.org ogni 10 min | workflow |
| Metodo di movimento | **flusso ottico denso** Lucas-Kanade piramidale (numpy/scipy), mediana per componente delle ultime 3 coppie (passo 5 min), normalizzato a 5 min | `nowcast_field.py` (`MOTION_ALGORITHM = lucas_kanade_pyramidal`) |
| Gestione frame | ultimi **6 frame SRI** (25 min di storia); <3 frame -> `available: false` (`sri_frames_lt_3`) | `FRAMES_WANTED = 6` |
| Moto: cap e riempimento | cap **110 km/h** sostituito con mediana del vicinato (non clamp); riempimento raggio 10 px; mediana 3x3; estensione a tutto il dominio (sigma 25 px); `motion_speed_factor = 0.8` | `nowcast_field.py` |
| Traslazione / trasporto | semi-lagrangiano a passi di 5 min, campionamento bilineare, `transport_mode = single`, griglia 3 km + upsampling, HF restore; rimozione divergenza (Helmholtz) | `nowcast_field.py` |
| Trascinamento / scala | `motion_scale = sm20` (gaussiana sigma 8 px) applicata fino a +60 min | `nowcast_field.py` |
| Decadimento / evoluzione | V4 (`rear_erosion_strong_core`, >5 mm/h) disponibile; trend e evoluzione spettrale **enabled: false** nello snapshot | `nowcast.json` |
| Truncation | `max_lead_min = 90`, rimossi 120/150/180 (rapporto d'aspetto > 1.5x) | `nowcast.json.truncation` |
| Ensemble | **20 membri** (`motion_perturbation+nonparametric_band_noise`) pubblicato nel payload; **spento nel ricalcolo della verifica** (`_compute_config`), che misura il deterministico | `nowcast.json.ensemble`, `nowcast_verify._compute_config` |
| Riancoraggio | regola prodotto: lead 5..30 = previsione, 35..90 = "ri-ancorato" all'osservazione piu' recente (reset a T-30); la verifica misura il nowcast deterministico continuo emesso a `source_slot` per i lead 15/30/60 | `docs/NOWCAST_REANCHOR.md` |
| Orizzonte | **18 lead** 5..90 min passo 5 (`leads_total = 18`); **ufficiali** di verifica **15/30/60** (`official_leads`) | `nowcast.json`, `nowcast_field.OFFICIAL_LEADS` |
| Verifica operativa | `nowcast-verify.yml` (workflow separato, ogni 10 min): ricalcola il nowcast dallo stesso slot archiviato e lo confronta con l'SRI osservato allo stesso `valid_time` | workflow |

### 2. Stato dell'archivio e dello scostamento dal §2 (misurato il 2026-12-29/30)

| Componente | Dove | Cosa conserva | Retention | Misura snapshot |
| :--- | :--- | :--- | :--- | :--- |
| Archivio nowcast | branch ORPHAN `nowcast-archive` | 1 JSON per slot (schema `nowcast_archive/1`): slot, lead, valid_time, moto, cap, riferimenti WebP, griglia, stats; **non** il campo float; **dal 2026-12-30** anche `algorithm_version` (sha256 di `nowcast_field.py`) e `parameters` | **7 giorni** | 1.471 file JSON, 14.213.638 B (media 9.662,6 B; min 1.780; max 9.966), giorni 22–29/12; commit `88993fff` |
| Ledger verifica | branch ORPHAN `nowcast-ledger` | binario `nowcast_ledger/YYYY/MM/DD.bin.zst` (1102 B/record): 3 lead (15/30/60) x 3 soglie (0.5/2/5): contatori, istogramma congiunto 8x8, FSS 3 intorni (9/25/49 px) | **nessuna potatura** (archivio lungo) | 37 file giorno, **5.390 record**, 2.471.935 B compressi, 2026-11-23T00:25Z -> 2026-12-29T22:40Z, commit `b54fda83` |
| Serie operativa | `main`: `data/radar/nowcast_verification.json` | schema 2: riassunto schema 1 (49 casi, congelato) + `series.rows` per (slot, lead, soglia, variante) con contingenze nowcast e persistenza | **7 giorni** | 21.075 righe (9.723 verificate `no_orog`, 768 `not_informative`, 93 `not_verifiable`; doppia variante), 17.886.216 B, sha256 `86df1305...c96428` |
| Riassunto compatto | `main` + Pages: `data/radar/nowcast_reliability_live.json` | schema `nowcast_reliability_live/1`: POD/FAR/CSI/bias + conteggi per lead 15/30/60 x soglie; persistenza; lead 90 null + backtest citato | rigenerato ogni run | 7.305 B, generated_at 2026-12-29T23:48:49Z |
| Backtest statico | `main`: `data/radar/nowcast_reliability.json` | schema `nowcast_reliability/1`: 24 casi / 12 giornate (2026-11-25), lead 30/60/90/120/150/180, CSI + FSS 15 km | statico | 3.641 B |

**Mancava rispetto al §2** (prima di questo intervento):
1. nessun documento `NOWCAST_PERFORMANCE.json` con metriche calcolate, campione,
   periodo e metodologia; nessuna `NOWCAST_ARCHIVE_SPEC.md`;
2. **FSS multi-scala** esisteva solo dentro il ledger binario: non esposto in
   nessun documento/estrazione; la serie 7g e il riassunto live non lo
   riportano;
3. **MAE/RMSE** non calcolati in nessun punto (ne' serie ne' ledger);
4. **lead +45 e +90** non misurati dalla verifica operativa (solo 15/30/60;
   +90 ha un backtest statico di 24 casi, +45 nessun dato);
5. **soglie configurabili**: costanti fisse 0.5/2/5 (il ledger permette
   soglie esatte solo sui bordi dell'istogramma: 0.1/0.5/1/2/5/10/20; per
   una soglia interna restituisce un intervallo, gia' dichiarato);
6. **aree geografiche configurabili** (§2.5): nessun dato spaziale aggregato
   (ne' nel ledger ne' nella serie);
7. **versione algoritmo e parametri** (§2.2): l'archivio leggero non li
   conservava;
8. **campo previsto e osservazioni archiviati**: il campo float non e'
   conservato (si ricalcola deterministicamente dallo slot con lo stesso
   codice), l'osservato non e' conservato (si riscarica l'SRI DPC allo
   stesso `valid_time`); vedi `NOWCAST_ARCHIVE_SPEC.md` per la specifica e i
   limiti.

### 3. Implementato

- `scripts/quality/nowcast_performance.py` (schema
  `meteorisk.nowcast_performance/1`): estrae dal ledger lungo POD/FAR/CSI/bias
  pooled e FSS multi-scala (9/25/49 px = 9/25/49 km), con soglie configurabili
  (bordi esatti; soglie interne -> solo intervallo min/max), controlla la
  coerenza esatta con `nowcast_reliability_live.json` (9 celle lead x soglia),
  legge la serie 7g (con persistenza) e il backtest statico (citato per +90),
  dichiara `VALIDAZIONE NON DISPONIBILE` con motivo per cio' che i dati non
  coprono; CLI deterministica -> `docs/NOWCAST_PERFORMANCE.json`.
- `scripts/radar_engine/nowcast_verify.py`: `scores_row` aggiunge `mae_mmh` e
  `rmse_mmh` (mm/h, esatti sui pixel del dominio `ok`, indipendenti dalla
  soglia; `null` su `not_informative`/`not_verifiable`). Campi **additivi**:
  le righe esistenti restano valide; le righe nuove della serie li portano.
- `scripts/radar_engine/nowcast_archive.py`: il record leggero aggiunge
  `algorithm_version` (sha256 di `nowcast_field.py`) e `parameters` (scalari
  effettivi del run: scala moto, speed factor, trasporto, truncation, decay,
  ensemble, reanchor). Nessun cambio di schema obbligatorio: chiavi additive.
- `scripts/tests/test_nowcast_performance.py` (16 test): contingenze note,
  FSS multi-scala da ledger sintetico, filtro `n_obs_rain >= 100`, soglie su
  bordo vs intervallo, filtri temporali, persistenza e coerenza con
  `recent_7d`/live, MAE/RMSE pesati e su `scores_row`, blocchi non
  disponibili, backtest +90, `algorithm_version`/`parameters`, CLI
  deterministica.
- Documenti: questo aggiornamento, `docs/NOWCAST_ARCHIVE_SPEC.md`,
  `docs/NOWCAST_PERFORMANCE.json`, indice `docs/README.md`.
- **Nessuna modifica** a HTML, `VERSION`, `sw.js`, workflow, `data/**`,
  `TODO_1.3.md`.

### 4. Metodo e definizioni (le stesse di verifier/live, nessuna formula nuova)

- **Caso**: coppia (slot sorgente, lead); entra se l'osservato ha almeno
  **100 pixel >= 0.5 mm/h** (stessa regola di `nowcast_verify`, altrimenti
  `not_informative`).
- **Pari validita'**: l'osservato e' accettato solo se il raster ha
  `time_ms == valid_time` (la cache di `SriFetcher` e' indicizzata per
  `time_ms`: un frame con orario diverso non viene usato); il nowcast e'
  ricalcolato dallo slot archiviato e il `source_slot` ricalcolato deve
  coincidere con l'archiviato, altrimenti `not_verifiable`.
- **Metriche**: `POD = H/(H+M)`, `FAR = FA/(H+FA)`, `CSI = H/(H+M+FA)`,
  `bias = (H+FA)/(H+M)` (frequency bias), contingenze **pooled** sui pixel;
  `null` se il denominatore e' 0.
- **FSS** (Roberts & Lean 2008): frazioni binarie in intorni quadrati di lato
  **9/25/49 px = 9/25/49 km** (griglia SRI nativa 1200x1400 a 1 km); calcolato
  dal ledger all'ingestione (non ricostruibile dall'istogramma). Statistica:
  n casi con FSS definito, media, mediana, p10, p90, min, max. E' una media
  per caso, non pesata sui pixel.
- **MAE/RMSE**: per le righe nuove, `mae_mmh = mean(|pred-obs|)` e
  `rmse_mmh = sqrt(mean((pred-obs)^2))` sui pixel del dominio `ok`; pooled
  pesato sui pixel `MAE = sum(mae_i n_i)/sum(n_i)`,
  `RMSE = sqrt(sum(rmse_i^2 n_i)/sum(n_i))`.
- **Soglie**: default 0.5/2.0/5.0 mm/h; il ledger consente qualsiasi soglia
  sui bordi dell'istogramma (0.1, 0.5, 1, 2, 5, 10, 20 mm/h) in modo esatto
  (blocco `threshold_sweep` in `NOWCAST_PERFORMANCE.json`); una soglia
  interna a un bin produce solo `bounds`/`score_bounds` (min/max), non un
  numero puntuale.
- **Lead**: richiesti 15/30/45/60/90; misurati dal ledger **15/30/60**.
- **Baseline**: persistenza = campo SRI dello slot sorgente tenuto fermo
  (nella serie 7g e nel backtest; non nel ledger v1).
- **Variante primaria**: `no_orog` (`orographic_enhancement.enabled = false`
  in `config.py`); `orog` resta nella serie per l'A/B.

### 5. Risultati calcolati (ledger 2026-11-23 -> 2026-12-29, 37 giorni UTC)

Campione: 5.390 record/slot, 37 giorni; lead 15: 5.384 calcolati -> **4.724**
casi verificati (660 `not_informative`); lead 30: 5.381 -> **4.690** (691);
lead 60: 5.376 -> **4.693** (683).

| Lead | Soglia mm/h | Casi | POD | FAR | CSI | Bias | FSS 9 km | FSS 25 km | FSS 49 km |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| +15 | 0.5 | 4.724 | 0,7847 | 0,2035 | 0,6536 | 0,9851 | 0,8302 | 0,9044 | 0,9298 |
| +15 | 2.0 | 4.724 | 0,7045 | 0,2964 | 0,5433 | 1,0013 | 0,7303 | 0,8229 | 0,8571 |
| +15 | 5.0 | 4.724 | 0,5845 | 0,4195 | 0,4109 | 1,0069 | 0,6285 | 0,7440 | 0,7910 |
| +30 | 0.5 | 4.690 | 0,6788 | 0,3014 | 0,5250 | 0,9716 | 0,6903 | 0,8128 | 0,8712 |
| +30 | 2.0 | 4.690 | 0,5719 | 0,4221 | 0,4034 | 0,9897 | 0,5611 | 0,6979 | 0,7682 |
| +30 | 5.0 | 4.690 | 0,4244 | 0,5762 | 0,2691 | 1,0014 | 0,4305 | 0,5816 | 0,6673 |
| +60 | 0.5 | 4.693 | 0,5405 | 0,4269 | 0,3853 | 0,9431 | 0,4892 | 0,6241 | 0,7231 |
| +60 | 2.0 | 4.693 | 0,4108 | 0,5753 | 0,2639 | 0,9672 | 0,3426 | 0,4759 | 0,5844 |
| +60 | 5.0 | 4.693 | 0,2509 | 0,7414 | 0,1459 | 0,9701 | 0,2155 | 0,3365 | 0,4499 |

- FSS: la numerosita' per cella e' 4.724/4.690/4.693 a 0.5 mm/h; a 2.0
  mm/h 4.536–4.538 / 4.507–4.509 / 4.523; a 5.0 mm/h 4.078 / 4.080 / 4.124
  (casi con FSS definito; FSS = null se non c'e' riferimento positivo).
- **Coerenza** (`NOWCAST_PERFORMANCE.json.consistency`): i contatori del
  ledger filtrati sulla finestra di 7 giorni di `nowcast_reliability_live.json`
  coincidono **9/9 celle** (H/M/FA/CN esatti) e i punteggi arrotondati a 4
  decimali coincidono; anche la serie 7g ricostruita coincide **9/9** con il
  riassunto pubblicato. Il ledger e' quindi una fonte fedele della serie.
- Sweep soglie esatte ricostruite dall'istogramma (CSI a +15 / +60):
  0.1 -> 0,6824 / 0,4283; 0.5 -> 0,6536 / 0,3853; 1.0 -> 0,6121 / 0,3377;
  2.0 -> 0,5433 / 0,2639; 5.0 -> 0,4109 / 0,1459; 10.0 -> 0,2922 / 0,0717;
  20.0 -> 0,1876 / 0,0266 (tutte `exact: true`).
- Serie 7g (2026-12-22 23:50Z -> 2026-12-28 10:10Z; 1.076/1.079/1.086 casi
  per lead): conferma il degrado con il lead (CSI 0.5 mm/h: 0,6193 -> 0,4700
  -> 0,3126) e il vantaggio sulla persistenza in tutte le 9 celle (CSI
  persistenza 0,5362 / 0,4041 / 0,2809 a 0.5 mm/h).

### 6. Non disponibile (dichiarato, nessun numero inventato)

Tutti i blocchi seguenti sono in `NOWCAST_PERFORMANCE.json` con
`status: "VALIDAZIONE NON DISPONIBILE"` e `reason`:

- **Lead +45**: non nella verifica operativa (lead ufficiali 15/30/60), non
  nel ledger v1, non nel backtest statico (30..180 senza 45). Nessun
  risultato verificato archiviato.
- **Lead +90 (serie operativa)**: `lead_not_in_official_verification_leads`.
  Esiste solo il **backtest statico** `nowcast_reliability.json`: 24 casi,
  12 giornate, 2026-11-25, FSS a 15 km -> CSI nowcast 0,3513 vs persistenza
  0,2852, FSS 0,3958 vs 0,3468. E' citato a parte (campione separato, non si
  somma al ledger).
- **MAE/RMSE storici**: 0 righe su 21.075 contengono `mae_mmh`/`rmse_mmh`;
  il ledger v1 conserva istogramma 8x8 (bin superiore `[20, inf)`) e
  contatori, non i raster -> non ricostruibili. Il verifier ora li calcola
  per le righe nuove.
- **Ripartizione geografica** (nord/centro/sud/isole/montagna/pianura/costa):
  nessuna informazione spaziale nei record del ledger v1 ne' contatori per
  area nella serie.
- **Persistenza sul ledger lungo**: il ledger v1 non la archivia (disponibile
  nella serie 7g e nel backtest statico).

### 7. Provenienza e riproduzione

Snapshot: `main` `30c162c930930a1241a2727acbcbc659809fe52a`
(2026-12-29T23:51:00Z), ledger `nowcast-ledger`
`b54fda835316da8f1a2af503a9117260b76a0c0d`; `generated_at` del documento =
`2026-12-29T23:48:49Z` (dalla serie di verifica). Gli sha256 delle fonti
sono in `NOWCAST_PERFORMANCE.json.sources` (serie `86df1305...c96428`, live
`058f3848...b71bbe`, backtest `9d845d56...cbacfe`).

```bash
# rigenera docs/NOWCAST_PERFORMANCE.json da uno snapshot del ledger
python -m scripts.quality.nowcast_performance \
  --ledger-dir <snapshot>/nowcast_ledger --ledger-commit <sha> \
  --verification data/radar/nowcast_verification.json \
  --live data/radar/nowcast_reliability_live.json \
  --backtest data/radar/nowcast_reliability.json \
  --out docs/NOWCAST_PERFORMANCE.json

# test mirati
python -m pytest scripts/tests/test_nowcast_performance.py \
  scripts/tests/radar_engine/test_nowcast_archive_verify.py \
  scripts/tests/radar_engine/test_nowcast_ledger.py \
  scripts/tests/radar_engine/test_nowcast_reliability_live.py -q
```

Lo snapshot del ledger e' stato scaricato con l'API tarball del commit
`b54fda83` (`nowcast_ledger/YYYY/MM/DD.bin.zst`); `nowcast_ledger.iter_records`
legge i file `.bin.zst` (zstandard) o `.bin.gz`.

### 8. Limiti dichiarati (oltre a quelli delle sezioni precedenti)

- La finestra di 37 giorni e' operativa, non una climatologia; non e' una
  validazione indipendente: nessun holdout temporale, un solo prodotto radar
  (DPC SRI), nessun secondo dataset o nowcast indipendente.
- La contingenza e' pooled sui pixel (non indipendenti); la numerosita' del
  campione e' il numero di casi (slot x lead), non di pixel.
- FSS: solo 3 intorni archiviati (9/25/49 km) e statistica per caso.
- La verifica ricalcola il nowcast con il codice corrente: se cambia il
  codice o la configurazione, le righe nuove possono non essere comparabili
  con le vecchie (il `source_slot` ricalcolato deve coincidere; altrimenti
  `not_verifiable`). L'archivio leggero ora registra `algorithm_version` e
  `parameters`, ma i record storici non li hanno.
- La persistenza e' l'unico riferimento archiviato; non c'e' un confronto con
  un'advezione semplice separata ne' con nowcast esterni.
- `+45` e `+90` restano non verificati operativamente: per coprirli serve un
  ledger v2 (o una serie dedicata) con quei lead (vedi
  `NOWCAST_ARCHIVE_SPEC.md` §5).

### 9. Variante sperimentale `stau` (A/B opzionale, 2026-12-30)

`nowcast_verify.py` sa ricalcolare, accanto alle varianti di produzione
(`no_orog` primaria, `orog` per l'A/B dell'enhancement additivo), una terza
variante **`stau`** che accende SOLO la modalita' sperimentale
`orographic_stau` (`scripts/radar_engine/nowcast_stau.py`: crescita /
decadimento moltiplicativi a passi lungo i lead, vento NWP in quota, gate di
umidita' e stabilita', tetto di massa). La produzione resta spenta:
`orographic_stau.enabled: false`; la terza variante si chiede con

```bash
python scripts/radar_engine/nowcast_verify.py --archive-dir ... \
    --verification data/radar/nowcast_verification.json --stau-ab
```

oppure con `orographic_stau.verify_ab: true` in config. Senza il flag o la
chiave il comportamento e' identico a prima (nessun ricalcolo in piu'). Le
righe hanno `variant: "stau"` e sono accoppiate a `no_orog` da
`stau_orographic_ab` (schema `meteorisk.nowcast_stau_ab/1`: `paired_cases`,
`cells` per lead/soglia con CSI/POD/FAR/bias di `stau` e `no_orog` +
persistenza, `overall`, `case_wins`, `stau_beats_no_orog`, `decision`); il
blocco viene aggiunto solo quando esistono righe `stau`. Con `--stau-ab` una
coppia gia' verificata viene ricalcolata se le mancano le righe `stau`.
Documentazione e limiti del metodo: `docs/NOWCAST_STAU_ORO.md`.

### 10. Studio di associazione: convergenza dei venti e nascita/dissipazione (2026-12-30)

Non e' un backtest del nowcast e non aggiunge varianti a `nowcast_verify.py`:
e' uno studio pre-registrato di associazione fra la divergenza orizzontale
del vento NWP a bassa quota (850/925 hPa, 10 m; 12:00 UTC) e la nascita di
pioggia dove il radar SRI 2 km e' asciutto da 3 frame o la dissipazione di
pioggia esistente, su 60 ancore (40 selezione / 20 confirm congelati).
**Verdetto: NESSUN SEGNALE CONFERMATO** — nessun modulo o flag di produzione
aggiunto (`wind_convergence` non esiste in `config.py`; produzione
invariata). In confirm (20 gg) la nascita in forte convergenza Q1 vs forte
divergenza Q5 ha RR 1,82 [1,14; 3,34] a +30 e 2,35 [1,59; 4,16] a +60, ma
la dose-risposta non e' monotona (rho -0,40/-0,60), il segno per giornata
non e' significativo (10/5/5; p=0,302; Holm sui 2 test primari p=0,604) e
il contrasto non supera il controllo di 16 shift spaziali (p_null 0,353 a
+30). La dissipazione non e' confermata (RR Q5/Q1 0,99 a +30; 7/20 giornate
informative, sotto la soglia di 15). Dettagli, numeri e limiti:
`docs/NOWCAST_CONVERGENZA_VENTI.md`; protocollo e report completo in
`work_nc_conv/` (locale). Il documento `docs/NOWCAST_VERIFICATION.md`
continua a coprire solo la verifica del nowcast.
