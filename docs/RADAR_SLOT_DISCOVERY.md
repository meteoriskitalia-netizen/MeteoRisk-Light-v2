# Discovery dello slot radar (ancora HTTP + fallback bucket webp DPC)

Stato: 2026-12-29. Moduli: `scripts/radar_engine/source_dpc.py`
(`get_latest_product`, `probe_tile_slot`, `discover_latest_slot_via_s3`),
`scripts/radar_engine/fetch.py` (`plan_window`),
`scripts/radar_engine/nowcast_frame.py` (`latest_sri_slot_ms`),
`.github/workflows/nowcast-frame.yml` (gate inline, stessa logica).

## Perche' esiste

Lo slot corrente dei prodotti DPC si ottiene da
`GET https://radar-api.protezionecivile.it/findLastProductByType?type=<PROD>`.
L'API e' dietro Akamai e puo' rispondere da cache con un timestamp fermo:

- **24-27/12/2026**: ancora stale intermittente (14/12 per VMI, 15/12 per SRI),
  52/137 run `radar-engine` fallite il 27/12. Gia' gestita dal 28/12 con
  controllo di freschezza (`latest_product_max_age_min`, default 120) e retry
  con `Cache-Control: no-cache` + cache-buster `&_=<epoch_ms>`.
- **28-29/12/2026 (misurato il 29/12 18:14-18:25Z)**: l'API e' ferma a
  **2026-12-28T10:10:00Z** (SRI/VMI/ETM/SRT1; VIL 09:15Z; IR_108 21/12
  23:30Z). Qualsiasi variante dell'URL (cache-buster `&_=`, `lang=it` non in
  cache) risponde **HTTP 503 Akamai**; `POST /downloadProduct` risponde 200
  solo per timestamp <= 2026-12-28T10:10Z e **503 per ogni slot successivo**
  (provati 10:15, 10:20, 10:30, 12:00 del 28/12 e 17:55, 18:00, 18:05, 18:10
  del 29/12; stesso esito con Origin/Referer del sito DPC o assenti).
  Il retry con cache-buster trasforma quindi l'errore `stale_latest_product`
  in `http_503` (ultimo errore della catena): il messaggio combinato ora
  conserva entrambi i motivi.

## Verifica indipendente che i dati esistono (29/12 18:17-18:22Z)

- bucket webp pubblico
  `s3-prod-dpc-radar-webp-cache.s3.eu-south-1.amazonaws.com`: tile SRI, VMI,
  SRT1 a 2026-12-29 18:15Z con `Last-Modified` 18:22:24Z (latenza ~7 min,
  coerente con 6:41-7:11 misurata il 19/12); `SITES/.../sites.geojson`
  18:10Z = 200.
- WebSocket `wss://radar-wss.protezionecivile.it/` (canale ufficiale
  annunci): messaggi CAPPI_4/5/6/9 a 18:10Z, CUM3/6/12/24 a 18:00Z, 29/12.
- `VIL`, `ETM`, `CAPPI_2/6`, `IR_108`, `TEMP`, `POH` non hanno tile al path
  di probe (403): il fallback copre solo SRI, VMI, SRT1.

## Ordine di risoluzione (`get_latest_product`, `latest_sri_slot_ms`)

1. **HTTP primaria**: `findLastProductByType` con validazione di freschezza
   contro l'orologio (<= 120 min) e retry con cache-buster. Se fresca, si usa
   e il fallback non viene toccato (nessuna richiesta extra).
2. **Fallback S3** (solo se tutti i tentativi HTTP sono stale/errore):
   `discover_latest_slot_via_s3(product)` scorre dal piu' recente
   (`now` arrotondato per difetto al passo di 300 s) verso il passato,
   massimo 24 slot e mai oltre `max_age_min`; per ogni candidato fa
   **HEAD** su un tile deterministico sempre in copertura (Italia centrale):

   ```
   <origin>/<PROD>/<YYYY>/<MM>/<DD>/<HHMM>/6/34/23/<file>.webp
   file = sri | vmi | srt1
   origin = i 4 origin equivalenti del bucket (virtual-hosted e path-style)
   ```

   - `200` = slot pubblicato; `Last-Modified` viene letto come verifica e
     scartato se anteriore allo slot di oltre 60 s (header assente o
     malformato tollerato: resta la verifica contro l'orologio).
   - `403`/`404` = slot assente (S3 risponde AccessDenied anche alle chiavi
     assenti perche' ListBucket non e' concesso): nessun failover di origin.
   - errore rete/5xx di un origin: si passa al successivo; se tutti gli
     origin falliscono la richiesta lo slot **non** e' dichiarato assente,
     si solleva `s3_probe_unavailable`.
   - Primo 200 valido = slot corrente; il `ProductInfo` porta
     `source="s3_tile_probe"`, `http_fallback_reason` (`http_stale` o
     l'ultimo errore HTTP), `s3_last_modified_ms`, `s3_probes`.
   - Una riga di log riporta `source: s3_tile_probe, reason: http_stale` (o
     `http_error`), `probes`, `last_modified`, `origin`.
3. Se nemmeno il fallback trova uno slot fresco valido: `SourceError` con la
   catena dei motivi (`stale_latest_product:... | http_503 | s3_fallback:...`).
   Il gate nowcast fa fail-open (`needed=true`); il motore esce con rc 4 e
   lascia intatti gli ultimi dati validi.

**NON si usa ListObjectsV2**: misurato il 29/12 su tutti e 4 gli origin
(virtual-hosted e path-style) e su entrambi i bucket
(`s3-prod-dpc-radar-webp-cache`, `s3-prod-dpc-radar`): **403 AccessDenied**
(`<Code>AccessDenied</Code>` XML). Non esiste quindi un listing XML da
paginare; il probe HEAD sul path deterministico da' la stessa informazione
(slot piu' recente) con costo misurato **0,2-0,4 s per HEAD**, **0 byte di
corpo**, tipicamente 2-4 HEAD per run (slot corrente + 1-2 precedenti), e
nessun limite di paginazione. Costo massimo teorico 24 HEAD (~6-9 s) solo se
la finestra di 2 ore e' tutta vuota.

## Limiti dichiarati

- Il fallback scopre **quale slot e' pubblicato**, non scarica i dati: i
  GeoTIFF (VMI/CAPPI/VIL/ETM/SRI/SRT1/IR_108) passano solo da
  `POST /downloadProduct`. Il 29/12 18:15Z quell'endpoint risponde 503 per
  ogni slot > 2026-12-28T10:10Z: con il fallback il motore pianifica lo slot
  vero e lo logga, ma i download falliscono e il run resta rc 4 (nessun dato
  fresco pubblicato finche' DPC non ripristina l'API). Il fallback e' il
  rimedio strutturale per la classe "ancora stale ma download funzionanti"
  (24-27/12) e per il gate.
- Nessuna lettura del WebSocket nel motore (richiederebbe connessione
  persistente e protocollo STOMP/json): il WebSocket e' usato solo come
  verifica diagnostica.
- Non cambia `period_s` ne' inventa slot: lo slot e' quello del path del
  tile (timestamp reale del prodotto), validato contro l'orologio.
- `s3_fallback_enabled=false` in `config.source` (o `s3_fallback=False` nelle
  API) riporta al solo percorso HTTP.

## Test

`scripts/tests/radar_engine/test_s3_slot_fallback.py` (26 casi): discovery
con slot recente, vuoto/malformato, Last-Modified invalido, max_age,
prodotto non supportato; probe HEAD (403 singolo origin, failover rete +
parsing Last-Modified, header malformato, tutti gli origin in errore);
`get_latest_product` (HTTP stale -> S3 con source/reason, HTTP ok -> nessun
probe, stale/503 + S3 vuoto -> errore combinato, CAPPI non supportato);
`latest_sri_slot_ms` e gate `--gate-only`; compilazione ed esecuzione del
gate inline di `nowcast-frame.yml` con rete finta (HTTP stale + S3 200 ->
`needed=true`, `new_sri_slot`).
