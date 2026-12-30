# MARE nella Mappa dei rischi — contratto dati e workflow dedicato

Stato: 2026-12-29. Base `main` 1.3.2.21 (BUILD 284), senza toccare HTML della Pro,
`VERSION`, `sw.js`, `/mare/index.html`, `/simple/`. Aggiornamento 29/12 sera:
**filtro temporale** dei layer WebP (tenuti solo i passi con
`t >= now - keep_past_minutes`, default 60 min) e trigger `workflow_run` dopo
`marine.yml` (dettaglio §2; prima del filtro il manifest elencava 96+96+73=265
passi con start 27/12 01Z e lo slider della Mappa dei rischi partiva giorni fa).
Aggiornamento **C4 2026-12-30** (limiti e qualita' dati: summary compattato,
orizzonte WMS misurato, datum SHYFEM canonico, check pilota boe RON, archivio
giornaliero): dettaglio in §9.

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
| Manifest layer WebP | `main`: `data/latest/marine_layers.json` | `data/latest/marine_layers.json` | 24.523 B raw / 3.736 B gzip-9 (dopo il filtro 29/12) |
| Immagini layer WebP (162) | branch orphan **`mare-map`**: `data/mare/layers/<layer_id>/<YYYYMMDDTHHMMZ>.webp` (ripristinato in `_site/data/mare/...` dai 4 workflow di deploy) | `data/mare/layers/<layer_id>/<YYYYMMDDTHHMMZ>.webp` | 1.636.966 B totali (~10,1 KB/passo) |
| Punti compatti mappa | `main`: `data/latest/marine_points.json` | `data/latest/marine_points.json` | 84.524 B raw / 20.350 B gzip-9 |
| Riepilogo mare (eventi+zone) | `main`: `data/latest/marine_summary.json` (aggiornato da `marine.yml`) | `data/latest/marine_summary.json` | **14.736 B raw / 3.010 B gzip-9** dopo C4 (30/12; prima 16.247/3.086; 47 eventi, 12 zone, `lat/lon` per evento; v2 non pubblicato 6.732/2.622) |
| Archivio giornaliero mare | `main`: `data/latest/mare_storico/YYYY-MM.jsonl` (una riga/giorno, C4) | `data/latest/mare_storico/YYYY-MM.jsonl` | 3.854 B raw / 1.457 B gzip-9 per riga (30/12, 64 punti + 12 zone); ~116 KB/mese, ~1,41 MB/anno raw |
| Validazione boa RON (pilota) | `docs/MARE_VALIDAZIONE_RON.md` + `.json` | non servita su Pages | 7/8 confronti (4 boe x 2 mesi 2023) |
| Serie orarie complete (on-demand) | `main`: `data/latest/marine.json` | `data/latest/marine.json` | 555.848 B raw / 108.037 B gzip-9 |
| Manifest WMS per `/mare/` (invariato) | `main`: `data/latest/marine_map.json` | `data/latest/marine_map.json` | 14.176 B |
| Pagina `/mare/` (NON toccata) | `mare/index.html` | `mare/` | — |

**Regola URL**: i percorsi in `marine_layers.json` (`steps[].f`) sono **relativi
alla radice del sito** (es. `data/mare/layers/ww3_hs/20261229T1200Z.webp`), come
`data/latest/marine_summary.json`. Poiché la Pro sta nella radice del sito,
`fetch('data/latest/marine_layers.json')` e `L.imageOverlay('data/mare/...')`
funzionano direttamente dalla pagina Pro; non usarli relativi a `/mare/`.

**Perché il branch orphan `mare-map`**: 265 WebP ≈ 2,7 MB per run prima del filtro (oggi ~162 ≈ 1,6 MB); metterli su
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

File: `.github/workflows/marine-map.yml`. Trigger: cron proprio **`41 */6 * * *`**
(00:41, 06:41, 12:41, 18:41 UTC; 24 min dopo `marine.yml` che gira a `:17`, così
legge il `marine.json` appena aggiornato) + **`workflow_run`** sul workflow
`marine.yml` (nome esatto `Marine (mare, onde e mareggiate)`, tipo `completed`,
condizione di job `github.event_name != 'workflow_run' || github.event.workflow_run.conclusion == 'success'`:
non gira se `marine.yml` fallisce) + `workflow_dispatch`. `permissions: contents:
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
   **Filtro temporale (fix 29/12)**: dopo `plan_layers` e prima di
   `compute_input_hash`, `filter_plan_by_time` tiene solo i passi con
   `t >= now - keep_past_minutes` (`--keep-past-minutes`, default **60** min,
   `DEFAULT_KEEP_PAST_MINUTES`; `now` è l'istante del run o `--now`). Motivo: la
   GetCapabilities MeteoHub elenca anche giorni di passato (misurato 29/12 19:41Z:
   WW3 96 passi 28/12 01Z→01/01 00Z, 42 passati; SHYFEM 73 passi 29/12 00Z→01/01
   00Z, 19 passati). `count`, `expected_count`, `start`, `end`, `missing`,
   `total_steps`, `total_bytes` e l'`input_hash` (chiave NO-OP) sono calcolati sui
   **soli passi filtrati**; il range grezzo della sorgente resta in
   `status.source_ranges` + `status.filter` (`cutoff`, `keep_past_minutes`, `rule`).
   Se un layer che aveva passi in capability resta **senza passi dopo il filtro**
   lo script esce **2** con `[ERRORE]` (niente manifest vuoto/parziale).
   **NO-OP**: se `input_hash` (hash di layer + elenchi `TIME` filtrati + bbox +
   size) è uguale a quello del manifest già su main, non scarica nulla (0,7 s, 1
   richiesta). Poiché il filtro dipende da `now`, a ogni passo che scade il hash
   cambia e il manifest viene rigenerato (i vecchi WebP del layer vengono rimossi
   dalla cartella prima del download e il branch orphan viene riscritto).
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

**Fix filtro temporale (29/12/2026, misure live).** Run `marine-map.yml`
**52599404022** (`workflow_dispatch`, 29/12 19:44:13Z→19:45:45Z, job 84 s,
`success`, head `8fdedc272f`): capability grezza WW3 `ww3_hs`/`ww3_t01` 96 passi
28/12 01Z→01/01 00Z, SHYFEM 73 passi 29/12 00Z→01/01 00Z; filtro
`t >= 18:44:30Z` (now 19:44:30Z − 60 min) → **54/96, 54/96, 54/73 passi** tenuti,
tutti **29/12 19:00Z → 01/01 00:00Z** (42+42+19 = 103 passi passati esclusi).
Risultato: **162 passi, 1.636.966 B WebP** (`ww3_hs` 589.370 B, `ww3_t01`
521.540 B, `shyfem_ecmwf_wl` 526.056 B), manifest **24.523 B raw / 3.736 B
gzip-9**, `input_hash = b3970a5d829da7d0…`, build **65,95 s** (cap 1,66 s +
fetch/conv 63,25 s, **165 richieste HTTP** = 1 capability + 2 status + 162
GetMap), test **73 passed in 0,69 s**. Branch `mare-map` = commit
**`52d4d0a264bfeb0574d542ae1125bac148dea2f2`** (0 parent, **162 blob**,
1.636.966 B, nessun passo prima delle 19:00Z); commit dati main
**`9a3eda666b`**; `deploy-pages` run **52599667572** `success`
(19:45:42Z→19:47:08Z). Verifica LIVE Pages: `marine_layers.json` HTTP 200
**24.523 B**, `generated_at 2026-12-29T19:44:30Z`, `total_steps 162`,
`start 19:00:00Z` per i 3 layer (54 passi ciascuno); 9 WebP campione
(primo/medio/ultimo per layer) HTTP 200 con byte = `steps[].b` e magic
`RIFF/WEBP`; vecchi passi `20261227T0100Z`, `20261228T1200Z`,
`20261229T1800Z` **HTTP 404** su Pages.
**Trigger `workflow_run` verificato**: il primo `marine.yml` dispacciato alle
19:43Z (run **52599258733**) e' fallito al gate test perche' il manifest su main
era ancora quello vecchio con passi passati; il suo `workflow_run` marine-map
(**52599337003**) e' stato correttamente **skipped** (`conclusion=failure`). Dopo
la pubblicazione del nuovo manifest, `marine.yml` run **52600030818** `success`
(19:47:46Z→19:48:19Z) ha fatto partire da solo `marine-map.yml` run
**52600133071** (`event=workflow_run`, 19:48:21Z→19:48:43Z, `success`): passo
layer **NO-OP in 2 s** (stesso `input_hash`), test 1 s, commit main
`0e3b49fc6f` (solo `marine_points.json`), nessun nuovo push su `mare-map`.

**Storico pre-filtro (29/12/2026 14:22Z, 265 passi).**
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
  "generated_at": "2026-12-29T19:44:30Z",
  "input_hash": "b3970a5d829da7d0... (sha256 di layer+TIME FILTRATI+bbox+size: chiave del NO-OP e cache-busting)",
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
  "status": {
    "ww3": {...}, "shyfem": {...},               // da /api/ww3/status e /api/marine/shyfem/status (best effort)
    "filter": {"keep_past_minutes": 60.0, "cutoff": "2026-12-29T18:41:14Z", "rule": "t >= now - keep_past_minutes"},
    "source_ranges": {                           // range GREZZO della capability + passi tenuti (audit)
      "ww3_hs": {"raw_count": 96, "raw_start": "2026-12-28T01:00:00.000Z", "raw_end": "2027-01-01T00:00:00.000Z",
                 "kept_count": 54, "kept_start": "2026-12-29T19:00:00.000Z", "kept_end": "2027-01-01T00:00:00.000Z",
                 "dropped_past": 42},
      "ww3_t01": {...}, "shyfem_ecmwf_wl": {...}
    }
  },
  "build": { "seconds_total": 65.95, "seconds_fetch_convert": 63.25, "http_requests": 165,
             "workers": 4, "steps_ok": 162, "steps_failed": 0, "layers_produced": 3, ... },
  "total_steps": 162,
  "total_bytes": 1636966,
  "layers": [
    {
      "id": "ww3_hs", "name": "ww3_hs-hs", "wms_layer": "ww3_hs-hs",
      "group": "ww3", "model": "WW3 MEDITA", "variable": "hs", "unit": "m",
      "label": "Altezza significativa dell'onda (Hs)", "forcing": null,
      "times": ["2026-12-29T19:00:00.000Z", "..."],
      "count": 54, "expected_count": 54, "complete": true, "missing": [],
      "start": "2026-12-29T19:00:00.000Z", "end": "2027-01-01T00:00:00.000Z",
      "steps": [
        {"t": "2026-12-29T19:00:00.000Z", "f": "data/mare/layers/ww3_hs/20261229T1900Z.webp", "b": 9134}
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
- `generated_at` / `build` cambiano a ogni run; `input_hash` cambia se cambiano i
  passi (incluso lo scadere di un passo dal filtro `t >= now - keep_past_minutes`;
  utile per cache-busting `?v=<input_hash[0:8]>` se il SW/browser cachea le immagini).
- `status.filter` (`keep_past_minutes`, `cutoff`, `rule`) e `status.source_ranges`
  (range grezzo della GetCapabilities + passi tenuti/scartati per layer) sono
  additivi: il client usa `layers[].times/start/end/count/steps` come prima.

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
- Orizzonte: ~2-4 giorni (WW3 96 passi orari 28/12 01Z→01/01 00Z; SHYFEM 73 passi
  29/12 00Z→01/01 00Z nella misura del 29/12) — NON 7 giorni come Open-Meteo.
  Dal fix del 29/12 il manifest contiene **solo i passi con
  `t >= generated_at - keep_past_minutes` (default 60 min)**: il primo passo è al
  massimo ~1 h indietro; il range grezzo della sorgente è in `status.source_ranges`.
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
  l'episodio (`point_id`); `events[*].zone_name` **rimosso il 30/12/2026 (C4)**:
  il nome della zona si ricava da `zones[]` (`id -> name`), come gia' fanno
  `/mare/index.html` (`zoneNameFrom`) e il client Pro 1.3.2.39
  (`ev.zone_name || mareZoneName(summary, ev.zone)`). Misurato: 16.247 ->
  14.736 B raw (-9,3%), 3.086 -> 3.010 B gzip-9 (-2,5%), 47/47 eventi e
  coordinate invariati. Il formato v2 (eventi come array + dizionario punti)
  sarebbe 6.732 B raw / 2.622 B gzip-9, ma romperebbe il client Pro attuale.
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

- Orizzonte mappa WMS: **fonte non estendibile, misurato il 30/12/2026 ~22Z**
  (evidenza `work_mare_c4/evidence/wms_measure.json`): GetCapabilities
  429.898 B, 61 layer totali, **solo 5 layer mare** (`ww3_hs-hs`,
  `ww3_t01-t01`, 3 `SHYFEM-*-wl`). WW3: **96 passi orari** 28/12 01Z ->
  01/01 00Z (4 giorni di calendario, ~69 h di passato, ~26 h future residue
  con run `2026122900`, lastUpdate 29/12 14:33Z); SHYFEM: **73 passi** 30/12
  00Z -> 02/01 00Z (3 giorni, ~22 h passate, ~50 h residue con run `20261230`).
  Un `TIME` fuori elenco risponde **HTTP 400** (GWC Error, provato su
  03/01 00Z WW3 e 05/01 00Z SHYFEM): l'orizzonte non e' estendibile via WMS.
  `marine_map.json` espone per layer `span_hours`, `cadence_hours`,
  `hours_remaining_at_generation`, `hours_past_at_generation` e
  `horizon_note`; `marine_layers.json` riporta `horizon_note`. Non 7 giorni
  come Open-Meteo.
- Nessuna **direzione onda** come layer mappa (non esiste un layer WMS MeteoHub
  per la direzione; solo vettori GeoJSON ~172 KB/file, non usati).
- Livello mare SHYFEM: datum **non dichiarato dal servizio** (assente da
  GetCapabilities e bundle; 0 occorrenze di `datum` nella capability) → valore
  informativo, non confrontabile con lo zero mareografico locale (ZMPS) ne'
  con soglie regionali di marea; non genera episodi. Dichiarazione unica in
  `scripts/marine/marine_lib.py` (`DATUM_SHYFEM`, `DATUM_SHYFEM_NOTE`) usata da
  `/mare/index.html` (paragrafo visibile `#wms-datum-note`, note legenda,
  limiti) e dai manifest (`marine_map.json` campi `datum_shyfem`,
  `datum_shyfem_note`, `layers[].datum` sui layer SHYFEM; `marine_layers.json`
  stessi campi top-level e `layers[].datum`). Forzante scelta: **ECMWF**
  (BOLAM/ICON restano su `/mare/`).
- WebP lossless = pixel identici al PNG, ma la **palette** è quella MeteoHub
  (la legenda di `/mare/` è nostra, non ufficiale).
- `marine_points.json`: copre marker, popup, bollettino istantaneo, righe
  giornaliere e 72 h a 3 h; **non** contiene le 168 h orarie complete (restano
  in `marine.json`, on-demand).
- Le misure del servizio MeteoHub sono di **un giorno** (aggiornamenti WW3 ~03:26Z,
  SHYFEM 08:35–13:14Z): il cron `41 */6` + `workflow_run` dopo `marine.yml` sono
  scelti su quelle, non sono uno SLA.
- **Filtro temporale**: `keep_past_minutes` default 60 min è una scelta
  ingegneristica (margine per l'ora in corso), non un requisito MeteoHub. Se la
  sorgente smette di pubblicare e l'orizzonte si esaurisce, il primo layer che
  resta senza passi fa uscire lo script **2** (errore dichiarato) e resta l'ultimo
  manifest valido: non viene pubblicato un manifest vuoto, ma nemmeno si
  aggiornano i passi finché la sorgente non torna. La guardia del workflow sul
  numero di WebP è scesa da 100 a **24** (contratto `>=24` passi/layer): con il
  filtro il conteggio dipende dalle ore residue della sorgente.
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

# rebuild locale (rete reale, non scrive su main); --keep-past-minutes default 60
python scripts/marine/build_marine_layers.py --out-dir data/mare \
  --manifest-out data/latest/marine_layers.json [--now 2026-12-29T20:30:00Z] \
  [--keep-past-minutes 60]
python scripts/marine/build_marine_points.py --marine data/latest/marine.json \
  --out data/latest/marine_points.json

# run reale del workflow dedicato
gh workflow run marine-map.yml --ref main   # oppure POST /actions/workflows/marine-map.yml/dispatches
```

- **Filtro temporale (29/12/2026 19:44Z)**: run `marine-map.yml` **52599404022**
  `success` (84 s), branch `mare-map` `52d4d0a264bf…` (0 parent, 162 WebP, 1.636.966 B),
  main `9a3eda666b`, deploy Pages `52599667572` `success`; verifica live manifest 24.523 B
  (start 19:00:00Z, 54+54+54 passi) e 9 WebP campione 200 / vecchi passi 404 (dettaglio §2).
  Catena trigger verificata: `marine.yml` **52600030818** `success` → `workflow_run`
  `marine-map.yml` **52600133071** `success` (NO-OP layer 2 s, main `0e3b49fc6f`).
- Storico pre-filtro: run `marine-map.yml` **52540295821**, `success`, 29/12/2026
  14:22:12Z→14:24:13Z (121 s), head `960bfd7f82`; branch `mare-map` `8cc95c66db2a…`
  (0 parent, 265 WebP); commit dati su main `c621deab09`; deploy Pages `52540688475`
  `success`. Verifica live: manifest/points/summary/3 WebP campione HTTP 200 (dettaglio §2).
- Storico secondo run `marine-map.yml` **52541645975** (`success`, 14:29:48Z→14:30:15Z =
  **27 s**): passo layer **NO-OP** in 3 s (input_hash invariato, nessun download),
  branch `mare-map` **non riscritto** (ref ancora `8cc95c66db2a…`), `marine_points.json`
  ribuildato (84.718 B raw) e committato su main (`71830b5f19`), deploy Pages
  `52541765152` `success`; verifica live ripetuta OK (manifest 36.054 B, 42/42 eventi con
  `lat`/`lon`, 3 WebP campione 200 con byte = manifest).
- Test locali: **73 passed** su `test_marine_layers.py` + `test_marine_points.py` +
  `test_marine_builder.py` + `test_marine_data_contract.py` (29/12/2026, dopo il
  filtro temporale e con manifest filtrato in `data/latest`); suite Python
  completa in copia locale: 2653 passed, 21 failed in moduli NON mare (synoptic,
  bootstrap, tooltips, render_fm_webp, nowcast mask…), fallimenti già presenti nella
  copia base (`test_radar_workflow_nowcast_mask` e gli altri verificati sulla base).


---

## 9. C4 - limiti e qualita' dati (2026-12-30)

Evidenze locali in `work_mare_c4/evidence/` (riepilogo: `SUMMARY` in `work_mare_c4/REPORT.md`).

### 9.1 `marine_summary.json`: compattazione e misura

- **Prima** (base 30/12 19:35Z, 47 eventi, 12 zone): **16.247 B raw / 3.086 B gzip-9**.
- **Dopo**: rimosso `events[].zone_name` (il nome e' in `zones[].name`; Pro
  1.3.2.39 usa gia' il fallback `ev.zone_name || mareZoneName(summary, ev.zone)`,
  `/mare/index.html` usa `zoneNameFrom`): **14.736 B raw / 3.010 B gzip-9**
  (-1.511 B, -9,3% raw; -76 B, -2,5% gzip). Eventi 47/47 invariati, coordinate
  `lat`/`lon` 47/47 presenti.
- **Target 3-5 KB**: rispettato sul **gzip** (3.010 B), non sul **raw**. Con lo
  schema v1 a oggetti per evento il raw non scende sotto ~14,7 KB (47 eventi x
  ~230 B + 12 zone 2,4 KB + intestazione 1,4 KB). Un formato v2 (eventi come
  array + dizionario dei 35 punti coinvolti, prototipo misurato) pesa
  **6.732 B raw / 2.622 B gzip**: non pubblicato perche' richiede l'aggiornamento
  contestuale del client Pro (oggi legge `ev.point`, `ev.lat`, ...) e di
  `/mare/`; da fare in una release coordinata se si vuole il raw 3-5 KB.
- Test aggiornati: `test_marine_builder.py`, `test_marine_data_contract.py`,
  `test_mare_rischi_13219.mjs`, `test_mare_ui.mjs`.

### 9.2 Orizzonte WMS MeteoHub (2-4 giorni): verificato, non estendibile

Misura 2026-12-30 ~22:11Z (`work_mare_c4/evidence/wms_measure.json`):
GetCapabilities 200, 429.898 B, 61 layer, 5 layer mare. WW3 96 passi
(2026-12-28T01Z..2027-01-01T00Z), SHYFEM 73 passi (2026-12-30T00Z..2027-01-02T00Z).
Run WW3 `2026122900` (lastUpdate 29/12 14:33Z, ~26 h residue), SHYFEM `20261230`
(lastUpdate 30/12 13:17Z, ~50 h residue). `TIME` oltre l'ultimo passo ->
HTTP 400 sia su WW3 (03/01) sia su SHYFEM (02/01+): la fonte non offre altri
passi (nessun altro layer mare nelle capability). `fetch_marine_map.py` scrive
nel manifest `horizon_note` + per-layer `span_hours`/`cadence_hours`/
`hours_remaining_at_generation`/`hours_past_at_generation`; `/mare/` e
`docs` dichiarano il limite con i numeri misurati (non piu' "2-4 giorni" e
basta).

### 9.3 Datum SHYFEM: dichiarazione allineata

Capability WMS: 0 occorrenze di `datum`; il bundle non lo dichiara. Costanti
uniche `DATUM_SHYFEM = "non_dichiarato_dal_servizio"` e `DATUM_SHYFEM_NOTE` in
`marine_lib.py`, usate in `fetch_marine_map.py` e `build_marine_layers.py`;
`/mare/index.html` ha il paragrafo visibile `#wms-datum-note` + note legenda +
limiti; `docs/MARE_MAP.md` §7 e §9.3. I manifest esistenti hanno gia' il testo
"non e' dichiarato"; i campi strutturati nuovi compaiono al prossimo run
(`marine_map.json` aggiornato subito con i campi nuovi; `marine_layers.json` al
prossimo `marine-map.yml`).

### 9.4 Boe di confronto: check pilota ISPRA RON

Vedi **`docs/MARE_VALIDAZIONE_RON.md`** + `docs/MARE_VALIDAZIONE_RON.json` +
`scripts/marine/validate_ron.py` + `scripts/tests/test_marine_ron_validation.py`.
Sintesi: RON LOD accessibile via SPARQL (16 stazioni con coordinate, 314 mesi
1989-07..2023-10, CSV 30 min `UTC;Hm0;Dir;Tm;Tp`, CC BY 4.0). Pilota 4 boe
(La Spezia, Monopoli, Ponza, Alghero) x 2 mesi (2023-01, 2023-10): **7/8
confronti** (Monopoli 2023-01 CSV 404), 5.197 coppie orarie, r 0.927-0.985,
bias -0.063..-0.179 m, MAE 0.133-0.271 m, RMSE 0.165-0.397 m. Non e'
validazione operativa. EMODnet ERDDAP: raggiungibile a intermittenza (timeout
TLS poi 200), nessuna boa italiana ondametrica individuata con query rapide.
CMEMS in situ MED: STAC pubblico ma asset dati 403/404 senza account. ARPAE /
OMIRL / mareografico: solo pagine web, nessun endpoint pubblico trovato.

### 9.5 Storico: archivio giornaliero compatto

Nuovo `scripts/marine/archive_marine_history.py` + step in `marine.yml`
(dopo il fetch, prima dei test) + test `scripts/tests/test_marine_archive.py`.
- File: `data/latest/mare_storico/YYYY-MM.jsonl` (su main, copiato su Pages da
  `cp -R data/latest/.`); una riga per giorno civile Europe/Rome, upsert
  idempotente per data (piu' run nello stesso giorno aggiornano la stessa riga;
  gli altri giorni restano byte-identici).
- Contenuto riga (`meteorisk.marine_history/1`): `date`, `generated_at`,
  `time_start`, `hours_in_day`, `points` (64 id -> 8 valori: `hs_max`,
  `hs_mean`, `peak_h` locale, `hdir`, `hp`, `sst_mean`, `sl_min`, `sl_max`),
  `zones` (12 id -> 8 valori: `hs_max`, `hs_mean`, `hs_p90`, `sst_mean`,
  `sl_min`, `sl_max`, `n_points`, `max_point_id`). Null mai sostituiti da zero.
- Peso misurato: 1 riga = 3.854 B raw / 1.457 B gzip-9; ~116 KB/mese,
  ~1,41 MB/anno raw (~0,53 MB/anno gzip). Nessun branch nuovo; su main pesa
  ~0,25% di un solo `marine.json` (558.391 B) per anno.
- Limite dichiarato: sono **previsioni** del run piu' recente del giorno (non
  osservazioni); la riga del giorno viene sovrascritta dagli ultimi run del
  giorno; se tutti i run di un giorno falliscono il giorno manca (nessun
  riempimento inventato). Prima riga caricata: 2026-12-30.
