# Cache del file NWP nel run con neve — 2026-12-01

Perimetro: `scripts/radar_engine/nowcast_field.py` (solo i tre loader NWP).
Nessuna modifica a HTML, workflow o config.

## Difetto misurato

`_load_t2m_field` apriva e parsava `data/latest/meteorisk-points.json`
(9.540.316 byte) a ogni lead: **18 chiamate nel loop di `write_products` +
1 chiamata iniziale = 19**. Il costo per chiamata era ~5,2 s, ma non era il
JSON (0,64 s): la proiezione EPSG:3857 della griglia (4,1 s) e il k-d tree
(3,2 s) venivano rifatti a ogni lead.

## Intervento

- un solo parse del documento per processo, con chiave `(path, mtime_ns,
  size)` cosi' un aggiornamento del file invalida la cache;
- tabella oraria per variabile costruita una volta (`_hourly_table`), con la
  stessa semantica di clamp all'ultima ora e lo stesso fallback
  `best_match` -> `ecmwf_ifs` del codice precedente;
- base geometrica della griglia (lon/lat + 4 vicini k-d tree) in cache;
- `_load_nwp_cloud_cover` e `_load_steering_wind` usano lo stesso documento,
  quindi anch'essi non riaprono il file.

## Misura prima/dopo (stesso run, stesso bundle, anchor 2026-12-01T09:15Z)

| voce | prima | dopo | delta |
| :--- | ---: | ---: | ---: |
| run completo `nowcast_field.run` | **390,26 s** | **292,79 s** | **-97,47 s (-25,0%)** |
| somma dei 19 loader T2m | **98,66 s** | **13,09 s** | **-85,57 s (-86,7%)** |
| parse del file (per processo) | 19 | **1** | -18 |
| prima chiamata (proiezione+tree) | 5,27 s | 5,15 s | — |
| chiamate successive | 4,93–6,30 s | 0,37–0,57 s | ~-4,7 s cad. |

Il run e' lo stesso codice di produzione (`nowcast_field.run`), 6 frame SRI
reali, 18 immagini + nuvole, `nowcast_snow.available = true`, pixel neve
10..148 per lead. Il fetch della rete e' escluso dal tempo del run
(pre-caricato prima del cronometro).

## Verifica di non-regressione

- **27/27 file WebP identici** (sha256) tra prima e dopo.
- `nowcast.json` identico a meno di **10 campi** `ensemble/cost_seconds/*`
  (tempi di esecuzione, non contenuto): 0 differenze di dati.
- Nuovi test `scripts/tests/radar_engine/test_nowcast_points_cache.py`:
  **5 passed** (parse unico su 18 chiamate, clamp orario, cambio d'ora,
  invalidazione su mtime, file assente dichiarato).
- `scripts/tests/radar_engine/test_nowcast_field.py`: **53 passed, 1 failed**.
  Il fallimento e' `test_output_json_and_webp` che si aspetta
  `legend[0].mmh == 0.3` mentre `PALETTE` parte da 1.0 (valore pubblicato nel
  payload live). Il loader non tocca la legenda: il test e' disallineato
  rispetto alla palette corrente, non e' una regressione di questa modifica.

File: `bench_before.json`, `bench_after.json`, `changes.diff`.
