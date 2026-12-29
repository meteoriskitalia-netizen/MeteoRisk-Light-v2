# MARE nella Mappa dei rischi — contratto dati e workflow dedicato

Stato: 2026-12-29. Base `main` 1.3.2.18 (BUILD 281), senza toccare HTML della Pro,
`VERSION`, `sw.js`, `/mare/index.html`, `/simple/`.

Feedback utente (29/12): «in più, per non intasare lato client le richieste,
servirebbe un workflow dedicato» · «perchè mare sta qui sotto? deve essere una
sezione della mappa dei rischi» · «visibili sulla mappa» · «e attivabili nel
dettaglio qui» (`select#metric-select`) · «queste sezioni mi piacciono, ma
attivabili da dove ti ho detto» (`/mare/` tab Mareggiate/Bollettino coste/Mappa onde).

Questo documento è il **contratto per il subagent UI** (integrazione nella
Mappa dei rischi della Pro) e la descrizione del **lato dati/workflow**.

---

## 1. Cosa c'è (file, branch, URL Pages)

| Cosa | Dove vive | URL Pages (sito = radice) | Peso tipico |
| :--- | :--- | :--- | ---: |
| Manifest layer WebP | `main`: `data/latest/marine_layers.json` | `data/latest/marine_layers.json` | 36.054 B raw / 4.638 B gzip-9 |
| Immagini layer WebP (265) | branch orphan **`mare-map`**: `data/mare/layers/<layer_id>/<YYYYMMDDTHHMMZ>.webp` (ripristinato in `_site/data/mare/...` dai 4 workflow di deploy) | `data/mare/layers/<layer_id>/<YYYYMMDDTHHMMZ>.webp` | 2.669.732 B totali (~10 KB/passo) |
| Punti compatti mappa | `main`: `data/latest/marine_points.json` | `data/latest/marine_points.json` | 84.524 B raw / 20.350 B gzip-9 |
| Riepilogo mare (eventi+zone) | `main`: `data/latest/marine_summary.json` (aggiornato da `marine.yml`) | `data/latest/marine_summary.json` | 14.391 B raw / 2.792 B gzip-9 (con `lat`/`lon`) |
| Serie orarie complete (on-demand) | `main`: `data/latest/marine.json` | `data/latest/marine.json` | 555.848 B raw / 108.037 B gzip-9 |
| Manifest WMS per `/mare/` (invariato) | `main`: `data/latest/marine_map.json` | `data/latest/marine_map.json` | 14.176 B |
| Pagina `/mare/` (NON toccata) | `mare/index.html` | `mare/` | — |

**Regola URL**: i percorsi in `marine_layers.json` (`steps[].f`) sono **relativi
alla radice del sito** (es. `data/mare/layers/ww3_hs/20261229T1200Z.webp`), come
`data/latest/marine_summary.json`. Poiché la Pro sta nella radice del sito,
`fetch('data/latest/marine_layers.json')` e `L.imageOverlay('data/mare/...')`
funzionano direttamente dalla pagina Pro; non usarli relativi a `/mare/`.

**Perché il branch orphan `mare-map`**: 265 WebP ≈ 2,7 MB per run; metterli su
main a ogni aggiornamento (fino a 4 run/giorno) gonfierebbe la storia di ~10 MB/giorno.
Il branch viene riscritto con **un solo commit senza parent** (`git commit-tree`)
e pubblicato con `--force-with-lease` (come i branch `fm2-*`): storia = 1 commit.
I 4 workflow che costruiscono `_site` (`deploy-pages.yml`, `radar-engine.yml`,
`update-weather-data.yml`, `nowcast-frame.yml`) ripristinano il branch in
`data/mare` e copiano `data/mare` in `_site/data/mare` (stesso schema di
`radar-history` e `satellite-cache`; tollerante al branch mancante). Manifest e
payload punti (piccoli) restano su main in `data/latest/`.

---

## 2. Workflow dedicato `marine-map.yml`

File: `.github/workflows/marine-map.yml`. Cron proprio **`41 */6 * * *`** (00:41,
06:41, 12:41, 18:41 UTC; 24 min dopo `marine.yml` che gira a `:17`, così legge il
`marine.json` appena aggiornato) + `workflow_dispatch`. `permissions: contents:
write, actions: write`; `concurrency: marine-map` (`cancel-in-progress: false`);
`timeout-minutes: 25`; solo `GITHUB_TOKEN` implicito, nessun token personale.

Passi:
1. **`scripts/marine/build_marine_layers.py`** — legge la GetCapabilities WMS
   1.3.0 di MeteoHub (`https://maps.mistralportal.it/wms`), prende gli elenchi
   `TIME` esatti, scarica **GetMap WMS 1.3.0** `CRS=EPSG:3857`, `FORMAT=image/png`,
   `TRANSPARENT=TRUE`, `TIME` esatto, `STYLES=`, bbox Italia `6.0,35.0,19.5,47.0`
   → `1024×1212` (altezza = aspetto Web Mercator), convertiti in **WebP lossless**
   (Pillow, `method=6`, verifica pixel-per-pixel che il WebP decodificato sia
   identico al PNG: solo conversione di formato, nessuna modifica di colori/valori).
   Layer prodotti (3): `ww3_hs` (`ww3_hs-hs`), `ww3_t01` (`ww3_t01-t01`),
   `shyfem_ecmwf_wl` (`SHYFEM-ECMWF-wl`; forzante **ECMWF** scelta dichiarata:
   è il modello globale usato dal resto della pipeline; BOLAM/ICON restano su
   `/mare/` via WMS). Pool di 4 worker, 2 tentativi per passo; un passo fallito
   finisce in `layers[].missing` (`complete=false`); se `ww3_hs` non produce
   alcun passo lo script esce 2 senza scrivere (resta l'ultimo manifest valido).
   **NO-OP**: se `input_hash` (hash di layer + elenchi `TIME` + bbox + size) è
   uguale a quello del manifest già su main, non scarica nulla (0,7 s, 1 richiesta).
2. **Pubblica sul branch orphan `mare-map`**: `git read-tree --empty` su indice
   temporaneo + `git add -f data/mare` + `git write-tree` + guardia di scope (solo
   `data/mare/layers/<id>/<YYYYMMDDTHHMMZ>.webp`) + `git commit-tree` (nessun
   parent) + `git push --force-with-lease="refs/heads/mare-map:$PARENT"` (5 tentativi).
   Se il passo layer era NO-OP ma il branch manca → rebuild con `--force`.
3. **`scripts/marine/build_marine_points.py`** — deriva `data/latest/marine_points.json`
   da `data/latest/marine.json` (già su main): 64 punti, zona, `now`, `h72`,
   `daily` (schema §4). Se `marine.json` manca: warning e file precedente resta
   (`continue-on-error` sul passo).
4. **Test** (gate prima del commit): `test_marine_layers.py`,
   `test_marine_points.py`, `test_marine_builder.py`, `test_marine_data_contract.py`.
5. **Commit su main** dei soli `data/latest/marine_layers.json` e
   `data/latest/marine_points.json` (mai `git add` di directory: `data/mare` non
   deve finire su main), rebase su `origin/main` e push (3 tentativi).
6. **Dispatch `deploy-pages.yml`** se il branch o main sono cambiati (porta subito
   su Pages layer + manifest + punti, come fa `marine.yml`).

**Perché `/wms` (GeoServer WMS 1.3.0) e non `/wms/cache` (GeoWebCache 1.1.1)**:
misurato il 29/12/2026 — `/wms/cache` accetta **solo tile 1024×1024 tile-aligned**
(un bbox Italia o `WIDTH/HEIGHT` diversi danno HTTP 400 `Requested horizontal
resolution ... best match`); `/wms` GetMap accetta `WIDTH/HEIGHT` arbitrari e
`CRS=EPSG:3857` con bbox Italia: `1024×1212` → PNG 30–37 KB → WebP lossless
9–12 KB in ~1–2 s/passo. La richiesta `TIME` deve essere un passo esatto della
GetCapabilities fresca (un TIME vecchio/non in elenco → ServiceException 200
text/xml: lo script valida il PNG e lo tratta come passo fallito). La pagina
`/mare/` continua a usare `marine_map.json` + `/wms/cache` (invariata).

### Misure reali del run di build (29/12/2026, dati live MeteoHub)

- Layer: `ww3_hs` 96/96 passi (996.532 B), `ww3_t01` 96/96 (961.704 B),
  `shyfem_ecmwf_wl` 73/73 (711.496 B) → **265 passi, 2.669.732 B WebP** (~10,1 KB/passo:
  media 10,4 / 10,0 / 9,75 KB).
- Run locale: **96,7 s** totali (capability 1,40 s + fetch/conversione 94,79 s, 4 worker);
  **268 richieste HTTP** = 1 GetCapabilities + 2 status API + 265 GetMap;
  `input_hash = 89f34883c8e6eb31…` (identico nel run GitHub reale → stessi byte).
- Manifest: **36.054 B raw / 4.638 B gzip-9**; `marine_points.json` (build locale):
  **84.568 B raw / 20.253 B gzip-9** (controllo a `--h72-step 6`: ~66 KB raw; scelto 3 h
  perché resta sotto 100 KB raw). Run GitHub reale (now_h diverso):
  `marine_points.json` **84.524 B raw / 20.350 B gzip-9**.
- **Run reale GitHub Actions** (`marine-map.yml` run **52540295821**, 29/12/2026
  14:22:12Z→14:24:13Z = **121 s** di job, `conclusion: success`): passo pre-render
  **100,0 s** (cap 1,21 s + fetch/conv 97,90 s, 268 richieste, 265/265 passi,
  2.669.732 B); push branch `mare-map` 2 s; payload punti < 1 s; test **69 passed in
  1,02 s**; commit main dei 2 JSON 3 s; dispatch `deploy-pages.yml` riuscito.
  Branch `mare-map` = commit **`8cc95c66db2aafc8a87359829ecc49cb6fdb520b`** (0 parent,
  265 blob, 2.669.732 B). Commit codice = `960bfd7f82`; commit dati
  `chore(mare)` → main `c621deab09` (dopo rebase); `deploy-pages` run **52540688475**
  `success` (14:24:12Z→14:25:34Z). `marine.yml` run **52540321086** `success`
  (14:22:21Z→14:22:44Z): `marine_summary.json` 14.391 B / 2.792 B gzip-9 con 42 eventi
  tutti con `lat`/`lon`; contract test 44 passed, 2 skipped.
- **Verifica LIVE Pages** (dopo il deploy): `data/latest/marine_layers.json` HTTP 200
  36.054 B; `data/latest/marine_points.json` HTTP 200 84.524 B (gzip-9 20.375 B);
  `data/latest/marine_summary.json` HTTP 200 14.391 B (42/42 eventi con `lat`/`lon`,
  12/12 zone con `lat`/`lon`, es. `{point: "La Spezia offshore", zone_name: "Mar Ligure",
  lat: 44.0, lon: 9.95, level: "mareggiata", peak_hs: 2.76}`, zona ligure
  `lat 43.923, lon 9.08`); WebP campione per ognuno dei 3 layer HTTP 200 con byte =
  `steps[].b` del manifest, magic `RIFF/WEBP`, dimensioni 1024×1212; `index.html`
  (5.229.571 B), `mare/` (73.926 B) e `data/latest/marine_map.json` invariati HTTP 200.

---

## 3. `data/latest/marine_layers.json` — schema `meteorisk.marine_layers/1`

```json
{
  "schema": "meteorisk.marine_layers/1",
  "generated_at": "2026-12-29T15:10:00Z",
  "input_hash": "<sha256 di layer+TIME+bbox+size: chiave del NO-OP e cache-busting>",
  "source": "MeteoHub - Marine forecast map (WMS GetMap, GeoServer 1.3.0)",
  "wms_url": "https://maps.mistralportal.it/wms",
  "wms_version": "1.3.0",
  "request_note": "GetMap WMS 1.3.0 su /wms ...",
  "projection": "EPSG:3857 (Web Mercator)",
  "bbox": [6.0, 35.0, 19.5, 47.0],
  "bbox_3857": [667916.944, 4163881.09, 2170730.5, 5942074.1],
  "width": 1024, "height": 1212,
  "leaflet_bounds": [[35.0, 6.0], [47.0, 19.5]],
  "base_path": "data/mare/",
  "format": "image/webp", "source_format": "image/png",
  "format_note": "WebP lossless ... pixel identici al PNG ...",
  "license": "CC BY 4.0",
  "attribution": "MeteoHub / Agenzia ItaliaMeteo - CINECA (WW3 MEDITA, SHYFEM) - CC BY 4.0",
  "license_note": "Marine forecast map - CC BY 4.0 ... PNG->WebP lossless ...",
  "status": { "ww3": {...}, "shyfem": {...} },   // da /api/ww3/status e /api/marine/shyfem/status (best effort)
  "build": { "seconds_total": 96.7, "seconds_fetch_convert": 94.8, "http_requests": 268,
             "workers": 4, "steps_ok": 265, "steps_failed": 0, "layers_produced": 3, ... },
  "total_steps": 265,
  "total_bytes": 2669732,
  "layers": [
    {
      "id": "ww3_hs", "name": "ww3_hs-hs", "wms_layer": "ww3_hs-hs",
      "group": "ww3", "model": "WW3 MEDITA", "variable": "hs", "unit": "m",
      "label": "Altezza significativa dell'onda (Hs)", "forcing": null,
      "times": ["2026-12-27T01:00:00.000Z", "..."],
      "count": 96, "expected_count": 96, "complete": true, "missing": [],
      "start": "2026-12-27T01:00:00.000Z", "end": "2026-12-31T00:00:00.000Z",
      "steps": [
        {"t": "2026-12-27T01:00:00.000Z", "f": "data/mare/layers/ww3_hs/20261227T0100Z.webp", "b": 11044}
      ]
    }
  ],
  "note": "Layer MeteoHub non modificati nel contenuto ... orizzonte ~2-4 giorni ... direzione onda non e' un layer WMS ... datum SHYFEM non dichiarato ..."
}
```

- `layers[].id`: `ww3_hs` | `ww3_t01` | `shyfem_ecmwf_wl` (ordine consigliato in UI: questo).
- `steps[]`: `t` = istante UTC ISO con millisecondi (identico a `marine_map.json`),
  `f` = percorso sito-relativo del WebP, `b` = byte del file.
- `layers[].missing`: istanti attesi ma non prodotti (normalmente `[]`).
- `leaflet_bounds`: `[[latS, lonW], [latN, lonE]]` da passare a `L.imageOverlay`
  (l'immagine è in EPSG:3857 sul bbox `bbox` → si allinea con i tile OSM/Leaflet
  a ogni zoom; non ritagliarla né riscalarla).
- `generated_at` / `build` cambiano a ogni run; `input_hash` cambia solo se
  cambiano i passi (utile per cache-busting `?v=<input_hash[0:8]>` se il SW/browser
  cachea le immagini).

### Uso con Leaflet (`L.imageOverlay` + slider passi)

```js
const man = await fetch('data/latest/marine_layers.json', {cache: 'no-cache'}).then(r => r.json());
const LB = man.leaflet_bounds;                 // [[35.0, 6.0], [47.0, 19.5]]
const LAYER_ID = {hs: 'ww3_hs', t01: 'ww3_t01', wl: 'shyfem_ecmwf_wl'};
const layer = man.layers.find(l => l.id === LAYER_ID.hs);
let overlay = null;

function showStep(i) {                          // i = indice in layer.steps (0..count-1)
  const step = layer.steps[i];
  const url = step.f + '?v=' + man.input_hash.slice(0, 8);   // f e' relativo alla radice del sito
  if (!overlay) {
    overlay = L.imageOverlay(url, LB, {
      opacity: 0.72, interactive: false, className: 'mare-overlay',
      attribution: man.attribution,          // CC BY 4.0 obbligatoria
    }).addTo(map);
  } else {
    overlay.setUrl(url);
    overlay.setBounds(LB);
  }
  // preload del passo successivo (1 sola immagine, ~10 KB)
  if (layer.steps[i + 1]) { new Image().src = layer.steps[i + 1].f + '?v=' + man.input_hash.slice(0, 8); }
}
// passo iniziale: il piu' vicino a Date.now() tra layer.steps[].t (come fa /mare/ per WMS)
```

- Un solo `L.imageOverlay` per volta (un layer alla volta, come su `/mare/`):
  rimuovere l'overlay precedente o riusarlo con `setUrl`.
- Slider passi: `min=0`, `max=layer.count-1`, `step=1`; etichette ora/data UTC
  (formattare in `Europe/Rome` lato UI, come fa `/mare/`).
- Attribuzione obbligatoria e visibile quando il layer mare è attivo:
  «MeteoHub / Agenzia ItaliaMeteo - CINECA (WW3 MEDITA, SHYFEM) - CC BY 4.0»
  (+ link `https://meteohub.agenziaitaliameteo.it/`). Nel manifest è in
  `attribution` e `license`.
- Legenda: quella di `/mare/` (Douglas per Hs, classi T01, scala -0,7..+1,2 m per
  wl) è **nostra** e non sostituisce quella ufficiale MeteoHub; i colori dei WebP
  sono quelli MeteoHub, invariati.
- Orizzonte: ~2-4 giorni (WW3 96 passi orari 27/12 01Z→31/12 00Z; SHYFEM 73 passi
  29/12 00Z→01/01 00Z nella misura del 29/12) — NON 7 giorni come Open-Meteo.
- Nessuna direzione onda/mappa vettori (non è un layer WMS MeteoHub).

---

## 4. `data/latest/marine_points.json` — schema `meteorisk.marine_points/1`

Payload compatto per marker/popup/bollettino della Mappa dei rischi **senza
scaricare `marine.json`** (555 KB raw / 106,7 KB gzip). Derivato SOLO da
`marine.json` (stessi valori, stessi arrotondamenti). 64 punti, 12 zone.

```json
{
  "schema": "meteorisk.marine_points/1",
  "generated_at": "2026-12-29T01:56:15Z",      // da marine.json
  "built_at": "2026-12-29T15:41:00Z",          // quando e' stato costruito
  "timezone": "Europe/Rome",
  "time_start": "2026-12-28T23:00:00Z",
  "time_end": "2027-01-04T22:00:00Z",
  "hours": 168,
  "now_h": 14,
  "now_time": "2026-12-29T13:00:00Z",
  "source": "Open-Meteo Marine API (best_match)",
  "models_note": "...", "attribution": "Weather data by Open-Meteo.com (CC BY 4.0); ...",
  "disclaimer": "Stime automatiche da modello marino a fini informativi: NON e' un bollettino di allerta ...",
  "units": {"hs": "m", "hdir": "deg", "hp": "s", "wwh": "m", "wwdir": "deg", "wwp": "s",
            "swh": "m", "swdir": "deg", "swp": "s", "sst": "C", "sl": "m (rispetto al livello medio globale del mare)"},
  "thresholds": {"mareggiata": {"hs_m": 2.5, "min_hours": 6}, "forte": {"hs_m": 4.0, "min_hours": 3}, "estremo": {"hs_m": 6.0, "min_hours": 3}},
  "thresholds_note": "Regola ingegneristica dichiarata, non allerta ufficiale ...",
  "douglas": ["calmo", "poco mosso", "mosso", "molto mosso", "agitato", "molto agitato", "grosso", "molto grosso", "tempestoso"],
  "douglas_bounds_m": [0.0, 0.1, 0.5, 1.25, 2.5, 4.0, 6.0, 9.0, 14.0, null],
  "days": ["2026-12-29", "2026-12-30", "...", "2027-01-04"],
  "daily": {
    "timezone": "Europe/Rome",
    "fields": ["d", "hs_max", "hs_max_h", "hdir", "hp", "swh_max", "sst_mean", "cls", "level"],
    "note": "..."
  },
  "h72": {
    "step_h": 3, "span_h": 72, "start_h": 14,
    "indices": [14, 17, 20, "...", 86],          // 25 indici di ora da time_start
    "fields": ["hs", "hdir", "hp", "swh", "sst"],
    "units": {"hs": "m", "hdir": "deg", "hp": "s", "swh": "m", "sst": "C"},
    "note": "Finestra di 72 h a partire da now_h (ora di build); indici di ora da time_start."
  },
  "zones": [{"id": "ligure", "name": "Mar Ligure", "lat": 43.923, "lon": 9.08, "points": [0, 1, 2, 3, 4, 5]}],
  "points": [
    {
      "id": 4, "name": "La Spezia offshore", "zone": "ligure",
      "lat": 44.0, "lon": 9.95, "grid_lat": 43.9167, "grid_lon": 9.9167, "offset_km": 3.47,
      "now": {
        "h": 14, "t": "2026-12-29T13:00:00Z",
        "hs": 0.58, "cls": 2,
        "hdir": 240, "hp": 7.2,
        "swh": 0.56, "swdir": 243, "swp": 6.2,
        "wwh": 0.0, "wwdir": 129, "wwp": 0.0,
        "sst": 15.8, "sl": -0.4
      },
      "h72": {
        "hs":   [0.58, 0.56, "..."],              // 25 valori, allineati a h72.indices
        "hdir": [240, 238, "..."],
        "hp":   [7.2, 7.1, "..."],
        "swh":  [0.56, 0.54, "..."],
        "sst":  [15.8, 15.8, "..."]
      },
      "daily": [
        ["2026-12-29", 0.58, 10, 241, 7.2, 0.58, 15.8, 2, null],
        ["2026-12-31", 2.68, 67, 237, 6.7, 1.26, 15.1, 4, "mareggiata"],
        ["2027-01-01", 4.36, 95, 237, 8.0, 2.32, 14.6, 5, "forte"]
      ]
    }
  ],
  "point_count": 64,
  "full_series": {"file": "data/latest/marine.json", "note": "serie orarie complete 168 h x 11 variabili ... on-demand"}
}
```

Note di contratto:
- **`now`**: stesse chiavi brevi di `marine.json` (`hs`, `hdir`, `hp`, `swh`,
  `swdir`, `swp`, `wwh`, `wwdir`, `wwp`, `sst`, `sl`) + `cls` (indice 0..8 in
  `douglas`) + `h` (indice ora da `time_start`) + `t` (ISO UTC di `now_h`).
  `now_h` è l'ora di build; per "adesso" in UI si può ricalcolare l'indice da
  `Date.now()` rispetto a `time_start` (clamp 0..hours-1), come fa `/mare/` con
  `refIdx`. Nessun `null` è mai sostituito da 0.
- **`daily`**: riga-array di **9 elementi** nell'ordine di `daily.fields`,
  allineata a `days` (stesso indice → stesso giorno):
  `[d, hs_max, hs_max_h, hdir, hp, swh_max, sst_mean, cls, level]`
  - `d`: `YYYY-MM-DD` (giorno civile Europe/Rome)
  - `hs_max` (m) e `hs_max_h` (indice di ora da `time_start`, NON ora locale)
  - `hdir` (deg) e `hp` (s): direzione e periodo all'ora di `hs_max`
  - `swh_max` (m), `sst_mean` (°C), `cls` (indice Douglas di `hs_max`)
  - `level`: `"mareggiata" | "forte" | "estremo" | null` = episodio più alto
    (da `marine.events`) che tocca quel giorno per quel punto (un episodio a
    cavallo di due giorni compare su entrambi). Regola dichiarata, non allerta.
  - per il **Bollettino coste** della mappa: `now` (tabella istantanea) +
    `daily` (riga per giorno) bastano; la serie oraria completa di un punto
    (168 h × 11 var) è solo in `marine.json` (on-demand, opzionale).
- **`h72`** (per punto): 5 array paralleli di 25 valori allineati a `h72.indices`
  (= `now_h, now_h+3, …` fino a +72 h, clamp a `hours-1`); chiavi `hs, hdir, hp,
  swh, sst` (unità in `h72.units`). Per grafici/popup a 3 giorni senza altre richieste.
- **`zones[].lat/lon`**: centroide dei punti offshore della zona (non il centro
  geografico del mare); utile per etichette/marker di zona o vista iniziale.
- **`grid_lat/grid_lon/offset_km`**: cella del modello (~0,083°, ~8 km) e
  scostamento dal punto richiesto (trasparenza, come in `marine.json`).
- **Peso**: misurato 84.524 B raw / 20.350 B gzip-9 nel run reale del 29/12/2026 (vs
  `marine.json` 555.848 B raw / 108.037 B gzip-9); gzip calcolato con `gzip.compress(raw, 9)`.

---

## 5. `data/latest/marine_summary.json` — eventi mareggiata con coordinate

Schema invariato `meteorisk.marine_summary/1`; **aggiunti** (additivi, dal
restart di `marine.yml` con `marine_lib.build_summary` aggiornato):
- `events[*].lat`, `events[*].lon`: coordinate del punto offshore che ha generato
  l'episodio (`point_id`); `events[*].zone_name`: nome leggibile della zona.
  Gli altri campi restano: `point_id`, `point`, `zone`, `level` (`mareggiata` |
  `forte` | `estremo`), `start_h`, `end_h`, `hours` (indici di ora da
  `time_start`), `peak_hs`, `peak_time_h`, `peak_dir_deg`, `peak_period_s`,
  `peak_sl_m`.
- `zones[*].lat`, `zones[*].lon`: centroide dei punti offshore della zona;
  resto invariato (`id`, `name`, `points`, `hs_now`, `cls`, `max_hs`,
  `max_time_h`, `max_point`, `level`, `n_events`).
- Top-level: `counts` (`mareggiata`, `forte`, `estremo`, `total`, `in_corso`),
  `now_h`, `now_time`, `time_start`, `time_end`, `hours`, `thresholds`,
  `douglas`, `attribution`, `disclaimer`.

Esempio di marcatura sulla mappa: per ogni `events[*]` un marker a
`[lat, lon]` colorato per `level` (o un cerchio/alone attorno al punto), popup con
`point`, `zone_name`, `level`, `hours`, `peak_hs`, `peak_time_h`; per le zone
`zones[*].lat/lon` con `level`/`n_events`/`hs_now`. La sezione «Mareggiate» può
quindi usare solo `marine_summary.json` (~14,4 KB raw / 2,8 KB gzip-9) senza
`marine.json`.

---

## 6. Licenze e attribuzione (obbligatorie in UI)

- **Mappa onde/livello (WebP)**: MeteoHub / Agenzia ItaliaMeteo - CINECA —
  «Marine forecast map» (WW3 MEDITA, SHYFEM), **CC BY 4.0**. Attribuzione:
  «MeteoHub / Agenzia ItaliaMeteo - CINECA (WW3 MEDITA, SHYFEM) - CC BY 4.0»
  con link `https://meteohub.agenziaitaliameteo.it/`. I PNG GetMap sono solo
  convertiti in **WebP lossless** (pixel identici, verificati a ogni passo):
  nessuna modifica a colori/valori/contenuti — la conversione di formato è
  dichiarata in `license_note` e `format_note` del manifest. Licenza dei dati
  invariata (CC BY 4.0 consente riproduzione e adattamento con attribuzione;
  qui non c'è nemmeno adattamento del contenuto).
- **Dati punto (Open-Meteo Marine)**: «Weather data by Open-Meteo.com (CC BY
  4.0); modelli Météo-France MFWAM/SMOC via Copernicus Marine» — già in
  `attribution` di `marine_points.json` e `marine_summary.json`, con
  `disclaimer` («NON è un bollettino di allerta …»).
- Cartografia di base: OpenStreetMap (ODbL). Leaflet 1.9.4 locale
  (`data/geography/leaflet/`, BSD-2-Clause).

---

## 7. Limiti dichiarati

- Orizzonte mappa WMS: **~2–4 giorni** (quanto pubblicato da MeteoHub), non 7
  come Open-Meteo; `marine_layers.json` lo dichiara nei layer (`start`/`end`).
- Nessuna **direzione onda** come layer mappa (non esiste un layer WMS MeteoHub
  per la direzione; solo vettori GeoJSON ~172 KB/file, non usati).
- Livello mare SHYFEM: datum **non dichiarato** dal servizio → valore
  informativo, non confrontabile con lo zero mareografico locale. Forzante
  scelta: **ECMWF** (BOLAM/ICON restano su `/mare/`).
- WebP lossless = pixel identici al PNG, ma la **palette** è quella MeteoHub
  (la legenda di `/mare/` è nostra, non ufficiale).
- `marine_points.json`: copre marker, popup, bollettino istantaneo, righe
  giornaliere e 72 h a 3 h; **non** contiene le 168 h orarie complete (restano
  in `marine.json`, on-demand).
- Le misure del servizio MeteoHub sono di **un giorno** (aggiornamenti WW3 ~03:26Z,
  SHYFEM 08:35–13:14Z): il cron `41 */6` è scelto su quelle, non è uno SLA.
- Il branch `mare-map` è riscritto a ogni aggiornamento (forza-con-lease): un
  deploy Pages che parte nella finestra tra push branch e commit manifest può
  per pochi secondi avere file vecchi/nuovi misti; il dispatch finale di
  `marine-map.yml` riallinea subito.
- `scripts/marine/fetch_marine_map.py` e `/mare/` NON sono stati toccati: la
  pagina `/mare/` continua con WMS live (`marine_map.json`), il workflow
  dedicato serve la Mappa dei rischi.

---

## 8. Verifica e riproduzione

```
# test unitari + contratto (sui file presenti in data/latest)
python -m pytest scripts/tests/test_marine_layers.py scripts/tests/test_marine_points.py \
  scripts/tests/test_marine_builder.py scripts/tests/test_marine_data_contract.py -q --capture=sys

# rebuild locale (rete reale, non scrive su main)
python scripts/marine/build_marine_layers.py --out-dir data/mare \
  --manifest-out data/latest/marine_layers.json
python scripts/marine/build_marine_points.py --marine data/latest/marine.json \
  --out data/latest/marine_points.json

# run reale del workflow dedicato
gh workflow run marine-map.yml --ref main   # oppure POST /actions/workflows/marine-map.yml/dispatches
```

- Run reale `marine-map.yml`: **52540295821**, `success`, 29/12/2026 14:22:12Z→14:24:13Z
  (121 s), head `960bfd7f82`; branch `mare-map` `8cc95c66db2a…` (0 parent, 265 WebP);
  commit dati su main `c621deab09`; deploy Pages `52540688475` `success`. Verifica live:
  manifest/points/summary/3 WebP campione HTTP 200 (dettaglio §2).
- Secondo run reale `marine-map.yml` **52541645975** (`success`, 14:29:48Z→14:30:15Z =
  **27 s**): passo layer **NO-OP** in 3 s (input_hash invariato, nessun download),
  branch `mare-map` **non riscritto** (ref ancora `8cc95c66db2a…`), `marine_points.json`
  ribuildato (84.718 B raw) e committato su main (`71830b5f19`), deploy Pages
  `52541765152` `success`; verifica live ripetuta OK (manifest 36.054 B, 42/42 eventi con
  `lat`/`lon`, 3 WebP campione 200 con byte = manifest).
- Test locali: 69 passed su `test_marine_layers.py` + `test_marine_points.py` +
  `test_marine_builder.py` + `test_marine_data_contract.py` (29/12/2026); suite Python
  completa in copia locale: 2653 passed, 21 failed in moduli NON mare (synoptic,
  bootstrap, tooltips, render_fm_webp, nowcast mask…), fallimenti già presenti nella
  copia base (`test_radar_workflow_nowcast_mask` e gli altri verificati sulla base).
