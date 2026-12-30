# MOBILE_UX_AUDIT — Ottimizzazione dell'esperienza mobile (Intervento 11, §11)

**Documento di riferimento:** *Disciplinare tecnico-scientifico degli interventi prioritari*,
§0 (vincoli), **§11 Ottimizzazione dell'esperienza mobile** (11.1 Layout, 11.2 Navigazione,
11.3 Mappe, 11.4 Prestazioni, 11.5 Interazione touch, 11.6 Accessibilità, 11.7 Test),
§13 (priorità trasversale n. 11), §14–§16.
**Progetto:** MeteoRisk Italia Next = **MeteoRisk Light** (questo repo).
**Build valutata:** `mri-light-1.3.2.27.html` (VERSION 1.3.2.27, BUILD 290, 2026-12-29),
`simple/index.html`, `mare/index.html`. Snapshot `main` `ddacc92d49b05ba28d922c466c50e69752ad1d86`
(2026-12-30T04:15:28Z, tree `b87bd9d5538aab601464240576494b2bc0fa279f`, 1.385 file).
**Misure:** Microsoft Edge headless (Playwright Python, Chromium), build locale servito su
127.0.0.1, 8 viewport × 3 pagine × scenari (matrice completa in `RESPONSIVE_TESTS.md`).
**Audit macchina-leggibile:** `docs/MOBILE_UX_AUDIT.json` (schema
`meteorisk.mobile_ux_audit/1`).
**Risultato richiesto dal §11:** `MOBILE_UX_AUDIT.md` (questo documento) e
`RESPONSIVE_TESTS.md`.
**Nessuna modifica a HTML, VERSION, sw.js, workflow o dati in questo intervento**
(vedi §7: i fix sono proposti con priorità, non applicati; release dedicata 1.3.2.28).

---

## 1. Sintesi esecutiva

- **Cosa c'era già (misurato):** tre pagine con breakpoint CSS dedicati (Pro: 36 media query,
  11 query distinte, `--touch-min: 44px` definito e usato 5 volte, 5 `safe-area-inset`,
  2 `prefers-reduced-motion`, 23 regole `:focus-visible`, 33 `<details>`, 33 regole `:hover`;
  Simple: 2 media query, 1 `<details>`; Mare: 2 media query, `<nav role="tablist">`,
  `<main>`, skip-link). Pro ha già: mappa dominante su mobile (altezza effettiva 38dvh con
  override nel blocco `#ui-fix-1-3-0-20`), pannello LIVE nel flusso, toolbar in riga
  scorrevole, legenda compatta, modale guida con ESC/chiusura, banner introduttivo in flusso,
  banner staleness in flusso (1.3.2.27). Simple ha: card provincia e pannello LIVE come
  bottom sheet `position:fixed`. Mare ha: tab di sezione, bollettino, mappa onde, skip-link.
- **Cosa mancava:** (a) **nessuna navigazione mobile dedicata** in Pro e Simple (§11.2):
  Pro usa la stessa testata desktop compressa (`#product-select` nativo 173×28 px,
  `#metric-select` 210×32, `#app-mode-select` 108×24) e pannelli che spingono la mappa
  in basso; 0 landmark `<nav>`/`<main>`, nessuno skip-link; (b) **un audit mobile misurato
  e riproducibile** su tutte e 3 le pagine e tutti i viewport del §11.7 (l'ultimo documento
  responsive è il vecchio `METEORISK_LIGHT_1.0.0.9_RESPONSIVE_AUDIT_REPORT.md` del 2026-09-07,
  su 10 viewport, 1 pagina, senza touch/contrasto/a11y); (c) **test oggettivi** di
  overflow/touch/leggibilità/contrasto: `scripts/tests/test_mobile_responsive.mjs` verifica
  solo la *presenza* di regole CSS, è **già ROSSO su 1.3.2.27** (2 errori: P4 `.tool-btn` e
  `.day-btn` `min-height: 44px` non più vigenti) e asserisce `#leaflet-map` mobile `56dvh`
  (regola ancora presente ma sovrascritta: valore effettivo `38dvh`), quindi non misura il
  rendering; (d) un `MOBILE_UX_AUDIT.json` e un harness riproducibile.
- **Esito misurato (numeri chiave):**
  - **Overflow orizzontale di pagina: 0 px** in **tutti** gli scenari e viewport per **Pro**
    (11 scenari × 8 viewport + 3 misure `stale` = 91 misure) e **Simple** (8 × 8 = 64 misure). **Mare**: 5 casi
    reali su 32 misure — il dettaglio «Metodo, soglie e limiti» aperto sfora di **35 px** a
    360×640 e 360×800 e di **5 px** a 390×844 (tabella a 3 colonne, `width:100%` = 367 px);
    la tab «Bollettino coste» a 360 sfora di **19 px** (`.coast-top` a `grid-template-columns:1fr`
    senza `minmax(0,1fr)`: il track cresce a 360,6 px dentro una card da 344 px).
  - **Touch target < 44 px** (target interattivi visibili, link inline nel testo esclusi):
    Pro home a 390×844 **25/31** (13 < 32 px);
    Simple home **8/16** (tutti < 32 px); Mare «Mareggiate»
    a 360×640 **55/78** (tutti < 32 px, 47 < 24 px; a 1440×950 restano 55/78,
    51 < 32 px: il problema non è solo mobile — `.btn-link` è 91,8×18 px).
  - **Leggibilità:** testo a < 11 px — Pro home 390: **145** elementi
    (141 a 10 px e 4 a 9 px: date striscia oraria, `now-tag`, «ECMWF VS GFS»,
    chip legenda, `#product-status`, `model-tag`, footer); Simple home: **39**
    (4 a 9 px, 35 a 10 px); Mare «Mareggiate» a 360: **322** elementi a 10 px
    (0 sotto 10 px; `dt` delle card evento).
  - **Contrasto (WCAG 2.x, sfondi a tinta):** Pro 390 home **22/228**
    coppie sotto soglia (footer `#475569` su `#0f172a` = **2,36:1**; `hour-slider-label`
    `#64748b` su `#1e293b` = 3,07:1; link attribuzione Leaflet 3,17:1; `model-tag` GFS bianco
    su `#16a34a` 3,3:1); Simple **20/52**; Mare «Mareggiate» **323/1035** (`dt`
    `#64748b` su `#111c31` = **3,58:1** a 10 px; `.k` 3,58:1).
  - **Modale guida (`#help-btn` → `#help-modal`):** a 390×844 card 366×820 dentro il viewport,
    body scrollabile (726 px visibili su 1.938), chiude con ESC e con × (34×34 px, sotto 44);
    `role="dialog"` + `aria-modal="true"`; testo 7.456 caratteri. A 360×640 card 336×616.
  - **Banner introduttivo** (prima apertura): a 390 rect `[10,10,370,330]`, 5 pulsanti tutti
    alti 36 px (< 44); non copre controlli, spinge il contenuto.
  - **Stato stale (32 h 4 min):** banner in flusso sopra la mappa + badge fisso in basso a
    destra che a 360×640 copre il **20.8%** della mappa (badge 166×106 px a
    `x=186..352, y=526..632` sulla mappa `[21,496,318,243]`, spostata dal banner); a 390×844
    il badge copre il 12.3%.
  - **Mappa e piega:** Pro home 360×640 mappa `[21,397,318,243]` (interamente nella prima
    schermata, 243 px visibili su 243), controlli sovraimpressi **20.5%** della
    mappa (zoom 34×64, attribuzione 234×17, 4 interruttori 68-110×32); 390×844 mappa
    `[21,426,348,321]` (tutta visibile, controlli **14.2%**). Aprendo un
    prodotto la mappa scende: Mappe previsionali y=347, Nowcast y=586,
    Radar Player y=697 (timeline 229 px sopra la mappa), **LIVE y=738**
    (pannello 270 px nel flusso: nella prima schermata restano ~106 px di mappa).
  - **Prestazioni (build locale, rete esterna bloccata, 390×844):** Pro home scarica
    **12024 KB** in 20 risorse, di cui **11595 KB (96,4%)** sono
    `data/latest/meteorisk-points.json` (11,6 MB, letto al boot su ogni dispositivo);
    3.444 nodi DOM, heap JS 107,2 MB; Simple 302 nodi DOM;
    Mare 1.781 nodi DOM.
  - **Accessibilità statica:** 0 nomi accessibili mancanti su tutti i controlli delle 3
    pagine (verificato su bottoni/link/input/select visibili); Pro e Simple **non hanno
    landmark semantici** (`<header>`, `<main>`, `<nav>`, `<footer>`) né skip-link; Mare ha
    `header`, `nav` (tablist), `main`, `footer` e skip-link. Focus da tastiera (14 Tab):
    Pro ha 2 controlli **senza outline visibile** (`#help-btn`, `#app-mode-select`);
    Simple e Mare tutti con outline (14/14). 4 `<img>` in Pro senza `alt` sono tile Leaflet
    decorative (non informative).
  - **Console/errori locali:** 0 `pageerror`, 0 risposte 4xx/5xx locali, 0 richieste locali
    fallite in tutte le 187 misure; le richieste esterne bloccate dall'harness (S3/DPC, API
    Open-Meteo, EUMETSAT, RainViewer, unpkg) **non** sono difetti dell'app e non entrano nei
    conteggi.
- **Priorità:** P0 = overflow Mare a 360 px (35/19 px) e navigazione mobile dedicata
  (proposta §5); P1 = touch target 44 px su Pro/Simple/Mare, testo ≥ 11-12 px e contrasto
  (footer, `dt`, `label`, `model-tag`), badge stale che copre la mappa; P2 = prestazioni
  (`meteorisk-points.json` 11,6 MB), landmark/skip-link/focus Pro, test strutturale
  `test_mobile_responsive.mjs` allineato al valore effettivo 38dvh, tooltip `title` solo hover.
- **Stato §14:** vedi §8. In sintesi: audit misurato e documenti **COMPLETATO E VERIFICATO**;
  harness riproducibile **COMPLETATO E VERIFICATO**; navigazione mobile dedicata e fix CSS/JS
  **NON IMPLEMENTATI** (proposti, con criteri di accettazione in §5 e §6); verifica su
  dispositivo fisico/screen reader reale **NON IMPLEMENTATA**.

---

## 2. Metodo (misure, non stime)

- **Ambiente:** Edge headless (`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`)
  pilotato con Playwright Python (Chromium) da `scripts/quality/mobile_audit.py` +
  `mobile_audit_collect.js`. Build locale (`--root`) servita su `127.0.0.1`; i JSON di repo
  non inclusi nello snapshot sono proxati dal sito live solo per la stessa origine; **la rete
  esterna è bloccata** (tile S3/DPC, API Open-Meteo, EUMETSAT, RainViewer) e le immagini
  esterne ricevono un PNG 1×1 trasparente; `/simple/` usa la copia locale di Leaflet 1.9.4
  (`data/geography/leaflet/`, CSS con immagini incorporate, JS identico, senza SRI) al posto
  di unpkg; lo scenario `search` di Simple mocka l'API di geocoding con 6 risultati.
  `is_mobile` è **false** per non far espandere il layout viewport di Chrome headless quando
  un elemento sborda; `has_touch=true` per viewport ≤ 768 px. `localStorage` dismette il
  banner introduttivo tranne nello scenario `intro`. I timestamp di staleness
  (`data/radar/latest.json`, `data/radar/nowcast.json`, `data/latest/metadata.json`) sono
  congelati a «fresh» (−10/−7/−5 min) in tutti gli scenari tranne `stale` (−32 h 4 min), così
  le misure di layout non dipendono dall'ora di esecuzione.
- **Viewport (8):** 360×640, 360×800, 390×844, 430×932, 768×1024, 1024×768, 1366×768,
  1440×950 (riferimento desktop). Tutti i 6 richiesti dal §11.7 più 360×800 e 1440×950.
- **Pagine (3):** `/` (Pro: `mri-light-1.3.2.27.html`), `/simple/` (Simple), `/mare/` (Mare).
- **Scenari:** Pro = `home`, `help` (modale aperto), `prod_forecast-maps`, `prod_radar-player`,
  `prod_nowcast`, `prod_forecast`, `prod_live`, `prod_sources`, `prod_teleconn`, `prod_indici`
  (modalità Sviluppo), `intro` (banner prima apertura), `stale` (dati fermi 32 h 4 min; solo
  360×640, 390×844, 1440×950). Simple = `home`, `card` (provincia RM), `card_hour`,
  `layer_live`, `layer_radar`, `layer_hydro`, `layer_stations`, `search` (dropdown comuni).
  Mare = `tab_mareggiate`, `mareggiate_method_open` (details metodo aperto), `tab_coste`
  (con località selezionata), `tab_mappa`.
- **Misure per scenario** (`mobile_audit_collect.js`): `scrollWidth` − `innerWidth`
  (overflow di pagina) + elementi visibili fuori viewport non contenuti in uno scroller
  (figli di `<details>` chiusi e skip-link esclusi); target interattivi visibili
  (`a[href], button, select, textarea, input, summary, [role=button|tab|switch], [onclick],
  [tabindex="0"]`) con soglie < 44 / < 32 / < 24 px (i link inline in un testo > 40
  caratteri sono esclusi e contati a parte); elementi con testo diretto e font < 12 / 11 /
  10 px; contrasto WCAG 2.x calcolato su sfondo a tinta (composizione dei background
  trasparenti; sfondi con gradiente/immagine marcati non valutati); nomi accessibili,
  `alt`, `lang`, landmark, `aria-live`, ruoli, skip-link; rettangolo mappa, pixel visibili
  nella prima schermata, area coperta da controlli; risorse/`transferSize`, nodi DOM, heap JS
  (se disponibile), tempi di navigazione; scroller orizzontali visibili; elementi `fixed`.
- **Limiti dichiarati del metodo:** è un browser Chromium headless, non Safari/iOS né un
  dispositivo fisico: niente test di gesture reali (pinch/pan), niente VoiceOver/TalkBack,
  niente misura di jank/60 fps; i tempi in ms sono indicativi (3 browser in parallelo durante
  l'acquisizione); `transferSize` locale non è compresso (GitHub Pages può comprimere i JSON);
  il contrasto non valuta sfondi con gradiente/immagine né il testo dentro canvas/SVG mappa;
  il viewport `is_mobile=false` misura il CSS responsive ma non il comportamento della barra
  URL mobile. I 403 esterni (hai richiesto S3/DPC ecc.) sono esclusi per costruzione.

---

## 3. Cosa esisteva già (misurato su 1.3.2.27)

| Area | Pro (`mri-light-1.3.2.27.html`) | Simple (`simple/index.html`) | Mare (`mare/index.html`) |
|---|---|---|---|
| Media query / query distinte | 36 / 11 | 2 / 2 (760, 420) | 2 / 2 (860, 520) |
| `--touch-min: 44px` | sì, usato 5 volte | no | no |
| `safe-area-inset` | 5 | 2 | 0 |
| `prefers-reduced-motion` | 2 | 0 | 0 |
| Regole `:focus-visible` | 23 | 3 | 1 (globale) |
| `<details>` | 33 | 1 | 3 |
| `<nav>` / `<main>` / skip-link | 0 / 0 / no | 0 / 0 / no | 1 / 1 / sì |
| Attributi `title` (tooltip hover) | 261 | 52 | 4 |
| Selettore prodotto | `#product-select` nativo (11 opzioni) | – | – |
| Selettore metrica | `#metric-select` (24 opzioni in 5 optgroup) | – | – |
| Selettore modalità | `#app-mode-select` Pro/Semplice/Sviluppo | idem | – |
| Giorno | Oggi/Domani/Dopodomani (32 px) | – | – |
| Pannelli prodotto | in flusso sotto la mappa (`#forecast-maps-panel`, `#live-panel`, `#nowcast-panel`, `#teleconn-panel`, `#indici-panel`, `#sources-panel`) | card e LIVE panel `position:fixed` bottom sheet | tab + pannelli |
| Legenda | `#legend-container` + `<details>` radar | barra legenda | legende nelle card |
| Guida | `#help-btn` fisso 34×34 → `#help-modal` | footer con fonti | `details.method` |
| Banner | `#intro-banner` (in flusso) + `#stale-banner` (in flusso, 1.3.2.27) + `#stale-badge` fisso | `#updated` in header | `#global-status` |

- **Struttura testata mobile Pro (390×844):** titolo 16 px + badge + pulsante «Info · Cos'è
  MeteoRisk?» 138×32, selettore modalità 108×24, 3 bottoni giorno 120×32, riga prodotto
  (label + `#product-select` 173×28 + eventuale «Evidenzia Zone a Rischio» + `#product-status`
  su riga propria), riga metrica 210×32, riga radar scorrevole (solo con radar), mappa y=426.
  Tutto entro i 360/390 px: **nessun overflow** (verificato).
- **Mappa mobile effettiva:** il blocco `@media (max-width:767px)` più recente
  (`#ui-fix-1-3-0-20`, riga ~2460) imposta `#leaflet-map { height: clamp(32dvh, 38dvh, 46dvh);
  min-height: 220px; touch-action: pan-y }`. Il precedente `clamp(45dvh,56dvh,66dvh)` è
  sovrascritto: a 360×640 la mappa è 243 px (38dvh), a 390×844 è 321 px. Il test strutturale
  `scripts/tests/test_mobile_responsive.mjs` eseguito su 1.3.2.27 dà **RESULT: FAIL (2
  errori)**: `P4 .toolbar .tool-btn min-height 44` (oggi `min-height: 0` nel blocco mobile) e
  `P4 .day-btn min-height 44` (oggi 32 px); inoltre verifica la presenza di
  `clamp(45dvh,56dvh,66dvh)` (presente) ma **non il valore in vigore** (38dvh) — doppio drift
  tra test e CSS.
- **Modale guida:** markup `role="dialog" aria-modal="true"` con `#help-close` 34×34; chiusura
  con ESC e con × misurabile e funzionante; body `overflow-y:auto`; misure per viewport in
  §4.7 (card, body scrollabile, ×).
- **Stato fresco vs stale:** con timestamp freschi (`fresh`) banner e badge stale sono
  `hidden`/`display:none` in tutti i viewport; con −32 h 4 min compaiono (banner in flusso,
  badge fisso).

---

## 4. Audit misurato

### 4.1 Layout e overflow orizzontale (§11.1)

**Pro – scenario base `home` (tutti i viewport):**

| Viewport | overflowX | elementi fuori viewport | touch <44 | touch <32 | font <11 px | font <10 px | contrasto fail/valutati | mappa (w×h a y · px visibili · controlli sovraimpressi) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 360x640 | 0 | 0 | 25 | 13 | 145 | 4 | 22/228 | 318×243 a y=397 · visibili 243 px · controlli 20.5% |
| 360x800 | 0 | 0 | 25 | 13 | 145 | 4 | 22/228 | 318×304 a y=430 · visibili 304 px · controlli 16.4% |
| 390x844 | 0 | 0 | 25 | 13 | 145 | 4 | 22/228 | 348×321 a y=426 · visibili 321 px · controlli 14.2% |
| 430x932 | 0 | 0 | 25 | 13 | 145 | 4 | 22/228 | 388×354 a y=386 · visibili 354 px · controlli 11.6% |
| 768x1024 | 0 | 0 | 27 | 19 | 163 | 11 | 22/228 | 714×614 a y=304 · visibili 614 px · controlli 3.4% |
| 1024x768 | 0 | 0 | 50 | 42 | 163 | 11 | 22/228 | 554×461 a y=304 · visibili 461 px · controlli 5.9% |
| 1366x768 | 0 | 0 | 50 | 42 | 163 | 11 | 22/228 | 754×640 a y=247 · visibili 521 px · controlli 3.1% |
| 1440x950 | 0 | 0 | 50 | 42 | 163 | 11 | 22/228 | 754×640 a y=247 · visibili 640 px · controlli 3.1% |

**Simple – scenario base `home`:**

| Viewport | overflowX | elementi fuori viewport | touch <44 | touch <32 | font <11 px | font <10 px | contrasto fail/valutati | mappa (w×h a y · px visibili · controlli sovraimpressi) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 360x640 | 0 | 0 | 8 | 8 | 39 | 4 | 21/52 | 360×368 a y=157 · visibili 368 px · controlli 3.3% |
| 360x800 | 0 | 0 | 8 | 8 | 39 | 4 | 20/51 | 360×528 a y=157 · visibili 528 px · controlli 2.3% |
| 390x844 | 0 | 0 | 8 | 8 | 39 | 4 | 20/52 | 390×572 a y=157 · visibili 572 px · controlli 2% |
| 430x932 | 0 | 0 | 8 | 8 | 39 | 4 | 20/51 | 430×660 a y=157 · visibili 660 px · controlli 1.6% |
| 768x1024 | 0 | 0 | 8 | 8 | 39 | 4 | 21/52 | 768×816 a y=87 · visibili 816 px · controlli 0.7% |
| 1024x768 | 0 | 0 | 8 | 8 | 39 | 4 | 21/52 | 1024×560 a y=87 · visibili 560 px · controlli 0.8% |
| 1366x768 | 0 | 0 | 8 | 8 | 39 | 4 | 21/52 | 1366×560 a y=87 · visibili 560 px · controlli 0.6% |
| 1440x950 | 0 | 0 | 8 | 8 | 39 | 4 | 21/52 | 1440×742 a y=87 · visibili 742 px · controlli 0.4% |

**Mare – scenario base `tab_mareggiate`:**

| Viewport | overflowX | elementi fuori viewport | touch <44 | touch <32 | font <11 px | font <10 px | contrasto fail/valutati | mappa (w×h a y · px visibili · controlli sovraimpressi) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 360x640 | 0 | 0 | 55 | 55 | 322 | 0 | 323/1035 | - |
| 360x800 | 0 | 0 | 55 | 55 | 322 | 0 | 323/1035 | - |
| 390x844 | 0 | 0 | 55 | 55 | 322 | 0 | 323/1035 | - |
| 430x932 | 0 | 0 | 55 | 55 | 322 | 0 | 323/1035 | - |
| 768x1024 | 0 | 0 | 55 | 51 | 322 | 0 | 323/1035 | - |
| 1024x768 | 0 | 0 | 55 | 51 | 322 | 0 | 323/1035 | - |
| 1366x768 | 0 | 0 | 55 | 51 | 322 | 0 | 323/1035 | - |
| 1440x950 | 0 | 0 | 55 | 51 | 322 | 0 | 323/1035 | - |

**Casi con overflow > 0 (solo Mare):**

| Pagina | Viewport | Scenario | overflowX | elementi fuori viewport (senza scroller) | esempio di elemento |
|---|---|---|---:|---:|---|
| mare | 360x640 | mareggiate_method_open | 35 | 11 | `table:nth-of-type(1)` (right=395, w=367) |
| mare | 360x640 | tab_coste | 19 | 54 | `div#map-coast` (right=379, w=360.6) e `section#point-panel` (right=379, w=360.6) |
| mare | 360x800 | mareggiate_method_open | 35 | 11 | - |
| mare | 360x800 | tab_coste | 19 | 54 | - |
| mare | 390x844 | mareggiate_method_open | 5 | 11 | `table:nth-of-type(1)` (right=395, w=367) |

- **Pro:** 0 px di overflow in tutti i 91 scenari misurati (11 scenari su 8 viewport + stale
  su 360/390/1440). Il layout mobile regge: toolbar a riga scorrevole, riga prodotto a
  capo, `#product-status` su riga propria, selettore fascia dentro il viewport, niente
  pannelli tagliati. Gli scroller orizzontali sono dichiarati e interni: striscia oraria
  `#hourly-strip-scroll` 344→1.628 px (contenuto previsioni), `map-toolbar-scroll` 945 px
  in Radar Player e 528 px in LIVE (selettori radar). Nessun elemento `fixed` fuori viewport
  a stato fresco (solo `#help-btn` 34×34 a destra).
- **Simple:** 0 px in tutti i 64 scenari. Card provincia e pannello LIVE sono bottom sheet
  `position:fixed` (max-height 74dvh / 48dvh) con `safe-area-inset-bottom`; il layer LIVE
  aggiunge controlli ma non sfora. Il dropdown di ricerca (6 risultati mock) resta dentro il
  viewport a tutti i viewport.
- **Mare (difetti reali, P0):**
  1. **«Metodo, soglie e limiti» aperto** (tab Mareggiate): la tabella a 3 colonne dentro
     `<details id="ev-method">` misura 367 px (`.method table { width:100% }` con celle a
     testo lungo) in una card da 324 px utili: **+35 px** a 360×640 e 360×800, **+5 px** a
     390×844; a 430×932 rientra. `document.documentElement.scrollWidth` cresce (es. 395 px a
     360) → scroll orizzontale della pagina.
  2. **Tab «Bollettino coste»** a 360: `#map-coast` e `#point-panel` sono larghi 360,6 px
     dentro la card da 344 px (x 18→379): **+19 px** a 360×640 e 360×800. Causa: il blocco
     `@media (max-width:860px){ .coast-top,.wms-top{ grid-template-columns:1fr } }` usa `1fr`
     (minimo automatico = min-content) invece di `minmax(0,1fr)` e i grid item non hanno
     `min-width:0` (stessa classe di difetto già corretta in Pro nella 1.2.4.14).
  3. A 390×844 e superiori Mare è 0; le tabelle dentro `.table-wrap` scrollano internamente.
- **Pannelli Pro e piega (390×844, misurato):** la mappa è tutta visibile in home
  (y=426, h=321, fondo 747 < 844). Aprendo i prodotti in flusso la mappa scende:

| Scenario (390×844) | y mappa | px di mappa visibili nella prima schermata | pannello visibile (rect) |
|---|---:|---:|---|
| home | 426 | 321 | legenda: x=21 y=754.3 348×24 |
| prod_forecast-maps | 347 | 321 | forecast-maps-panel: x=21 y=675.3 348×533 |
| prod_radar-player | 697 | 147 | sync-timeline-panel: x=10 y=446.6 370×229 |
| prod_nowcast | 586 | 258 | sync-timeline-panel: x=10 y=335.6 370×229 |
| prod_forecast | 347 | 321 | forecast-legend-panel: x=10 y=857.3 370×129 |
| prod_live | 738 | 106 | live-panel: x=10 y=446.6 370×270.1 |
| prod_sources | 347 | 321 | sources-panel: x=10 y=857.3 370×689.7 |
| prod_teleconn | n.d. (mappa nascosta) | 0 | teleconn-panel: x=10 y=345.6 370×722.8 |
| prod_indici | n.d. (mappa nascosta) | 0 | indici-panel: x=10 y=345.6 370×1119.7 |

  `prod_teleconn` e `prod_indici` nascondono la mappa e mostrano il pannello dedicato
  (comportamento esistente). Il pannello LIVE (270 px) e la timeline Radar Player (229 px)
  spingono la mappa sotto la piega: la prima schermata resta al pannello, che è un
  comportamento dichiarato ma non una «navigazione mobile dedicata» (§11.2).

### 4.2 Aree toccabili (§11.5)

Target interattivi visibili, link inline nel testo esclusi (soglie: 44 px raccomandato,
32 px già dichiarato nel CSS Pro, 24 px WCAG 2.2 AA 2.5.8).

| Pagina / viewport / scenario | target totali | < 44 px | < 32 px | < 24 px |
|---|---:|---:|---:|---:|
| Pro home 360x640 (`home`) | 31 | 25 | 13 | 6 |
| Pro home 390x844 (`home`) | 31 | 25 | 13 | 6 |
| Pro home 768x1024 (`home`) | 31 | 27 | 19 | 7 |
| Pro home 1024x768 (`home`) | 54 | 50 | 42 | 30 |
| Simple home 390x844 (`home`) | 16 | 8 | 8 | 2 |
| Simple layer LIVE 390x844 (`layer_live`) | 31 | 20 | 20 | 8 |
| Mare Mareggiate 360x640 (`tab_mareggiate`) | 78 | 55 | 55 | 47 |
| Mare Mareggiate 1440x950 (`tab_mareggiate`) | 78 | 55 | 51 | 47 |

(Valori per tutti gli 8 viewport e tutti gli scenari in `RESPONSIVE_TESTS.md` e nel JSON.)

**Pro 390×844 – principali target < 44 px (`home`, misurato):**

- `a` — 51.4×14 px — «Leaflet»
- `span#easter-egg` — 19.2×14 px — «🥚»
- `input#hour-slider` — 287.4×16 px — «»
- `button#hourly-win-24` — 32.7×19 px — «24h»
- `button#hourly-win-48` — 32.7×19 px — «48h»
- `button#hourly-win-72` — 32.7×19 px — «72h»
- `select#app-mode-select` — 108×24 px — «Pro Semplice Sviluppo»
- `summary` — 24×24 px — «?»

**Simple 390×844 – principali target < 44 px (`home`):**

- `a:nth-of-type(1)` — 37.8×12 px — «Leaflet»
- `a:nth-of-type(2)` — 63×12 px — «OpenStreetMap»
- `select#app-mode-select` — 70×24 px — «Pro Semplice Sviluppo»
- `input#geo-input` — 273.2×25 px — «»
- `button#geo-me` — 98.8×25 px — «La mia posizione»
- `select#layer-select` — 153×26 px — «Precipitazione prevista In Italia or»
- `a.leaflet-control-zoom-in:nth-of-type(1)` — 30×30 px — «+»
- `a.leaflet-control-zoom-out:nth-of-type(2)` — 30×30 px — «−»

**Mare 360×640 – principali target < 44 px (`tab_mareggiate`):**

- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»
- `button.btn-link` — 91.8×18 px — «Vedi serie 7 gg →»

- **Pro:** il CSS `--touch-min: 44px` è applicato solo a `.controls > *`, `.btn-timeline`,
  `.metric-tab`, `.mp-switch/.mp-select`, `.search-input/.search-btn`; **non** ai selettori
  della testata (`#app-mode-select` 24, `#product-select` 28, `#metric-select` 32), ai
  bottoni giorno (32), allo zoom Leaflet (30×30), a `#help-btn` (34), alle chiusure di
  pannello (`span.fm-close` 10,6×17), ai pulsanti del banner intro (36), ai pulsanti della
  striscia oraria (19). Restano sotto 44 anche a 768 px (27/31 in home) e a 1024-1440 px
  (50/54 in home; fino a 67/71 con Previsioni): su tablet/desktop touch il problema è lo stesso.
- **Simple:** 8 target < 44 px su home (`#app-mode-select` 24, `#geo-input` 25, `#geo-me` 25,
  `#layer-select` 26, zoom 30×30, link attribuzione 12 px alto, ecc.); con il layer LIVE
  salgono a 20/31 (20 < 32: chip `button.live-chip` 16,5 px di altezza, `#nowcast-prev/next`
  21,5×28, ecc.).
  L'input di ricerca ha già `font-size:16px` su mobile (anti-zoom iOS)? **No**: `#geo-input`
  è 12 px in CSS (`.geo-wrap` media query non lo cambia) → su iOS può causare zoom al focus;
  il campo misura 25 px di altezza.
- **Mare:** 55 target < 44 px e tutti < 32 px (tranne i pulsanti testata 28 px): `button.btn-link`
  «Vedi serie 7 gg →» 91,8×18, `button.linkish` 18 px, `a.back`/`#refresh-btn`/select 28,
  tab 28, `input#coast-rough` 13×13, `input#wms-time` range 16, zoom 30. Su desktop gli
  stessi target restano piccoli (55/78): non è un problema solo di viewport stretto.

### 4.3 Leggibilità: dimensioni testo e contrasto (§11.1, §11.6)

**Pro 390×844 (`home`) – elementi con testo < 11 px (primi 12):**

- `span.now-tag` — 9 px — «adesso»
- `div.hourly-date:nth-of-type(1)` — 9 px — «30/12»
- `div.hourly-date:nth-of-type(1)` — 9 px — «31/12»
- `span:nth-of-type(2)` — 9 px — «ECMWF VS GFS»
- `span#product-status` — 10 px — «Mappa dei rischi attivato.»
- `span.legend-chip:nth-of-type(1)` — 10 px — «Nessuno»
- `span.legend-chip:nth-of-type(2)` — 10 px — «L2 Moderato»
- `span.legend-chip:nth-of-type(3)` — 10 px — «L3 Forte»

**Pro 390×844 – contrasto sotto soglia (primi 12):**

- `div#app-footer` — ratio 2.36 (fg rgb(71, 85, 105) su bg rgb(15,23,42), 10 px, bisogno 4.5) — «MeteoRisk Italia – Light v1.3.»
- `span#easter-egg` — ratio 2.36 (fg rgb(71, 85, 105) su bg rgb(15,23,42), 14 px, bisogno 4.5) — «🥚»
- `label#hour-slider-label` — ratio 3.07 (fg rgb(100, 116, 139) su bg rgb(30,41,59), 11 px, bisogno 4.5) — «Scegli l'ora»
- `div.attribution-small:nth-of-type(16)` — ratio 3.07 (fg rgb(100, 116, 139) su bg rgb(30,41,59), 10 px, bisogno 4.5) — «Satellite: © EUMETSAT · Radar:»
- `a` — ratio 3.17 (fg rgb(0, 120, 168) su bg rgb(206,207,211), 12 px, bisogno 4.5) — «Leaflet»
- `span.model-tag.tag-gfs` — ratio 3.3 (fg rgb(255, 255, 255) su bg rgb(22,163,74), 10 px, bisogno 4.5) — «GFS»
- `span.model-tag.tag-gfs` — ratio 3.3 (fg rgb(255, 255, 255) su bg rgb(22,163,74), 10 px, bisogno 4.5) — «GFS»
- `span.model-tag.tag-gfs` — ratio 3.3 (fg rgb(255, 255, 255) su bg rgb(22,163,74), 10 px, bisogno 4.5) — «GFS»

**Simple 390×844 – testo < 11 px (primi 12):**

- `div.leaflet-control-attribution.leaflet-control` — 9 px — «Leaflet | © OpenStreetMap contributo»
- `a:nth-of-type(1)` — 9 px — «Leaflet»
- `span` — 9 px — «|»
- `a:nth-of-type(2)` — 9 px — «OpenStreetMap»
- `span#layer-hint` — 10 px — «mm cumulati previsti nella giornata »
- `div#map-note` — 10 px — «Clicca una provincia per il dettagli»
- `div#legend-source` — 10 px — «mm previsti dal modello (Open-Meteo »
- `div#status` — 10 px — «Dataset: 107 province · generato 04:»

**Simple 390×844 – contrasto sotto soglia (primi 12):**

- `a:nth-of-type(1)` — ratio 3.18 (fg rgb(0, 120, 168) su bg rgb(206,207,210), 9 px, bisogno 4.5) — «Leaflet»
- `a:nth-of-type(2)` — ratio 3.18 (fg rgb(0, 120, 168) su bg rgb(206,207,210), 9 px, bisogno 4.5) — «OpenStreetMap»
- `span#layer-hint` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «mm cumulati previsti nella gio»
- `div#legend-source` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «mm previsti dal modello (Open-»
- `div#status` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «Dataset: 107 province · genera»
- `p.row:nth-of-type(2)` — ratio 3.75 (fg rgb(100, 116, 139) su bg rgb(15,23,42), 10 px, bisogno 4.5) — «Fonti e licenze — Previsioni: »
- `span#ft-model` — ratio 3.75 (fg rgb(100, 116, 139) su bg rgb(15,23,42), 10 px, bisogno 4.5) — «best_match»
- `p.row:nth-of-type(3)` — ratio 3.75 (fg rgb(100, 116, 139) su bg rgb(15,23,42), 10 px, bisogno 4.5) — «Questa pagina non registra un »

**Mare 360×640 (`tab_mareggiate`) – testo < 11 px (primi 12; 322 dt da 10 px nelle card evento):**

- `dt` — 10 px — «INIZIO»
- `dt` — 10 px — «FINE»
- `dt` — 10 px — «DURATA»
- `dt` — 10 px — «PICCO HS»
- `dt` — 10 px — «ORA DEL PICCO»
- `dt` — 10 px — «DIREZIONE · PERIODO»
- `dt` — 10 px — «LIVELLO MARE AL PICCO»
- `dt` — 10 px — «INIZIO»

**Mare 360×640 – contrasto sotto soglia (primi 12):**

- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «INIZIO»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «FINE»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «DURATA»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «PICCO HS»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «ORA DEL PICCO»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «DIREZIONE · PERIODO»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «LIVELLO MARE AL PICCO»
- `dt` — ratio 3.58 (fg rgb(100, 116, 139) su bg rgb(17,28,49), 10 px, bisogno 4.5) — «INIZIO»

- **Pro:** il blocco mobile porta a 11 px molti label (`.metric-title`, `#live-subtitle`,
  `.legend`, `.fm-legend`, `#sync-caption`, `.model-table`, `#footer-version`, …) ma restano
  **141 elementi a 10 px** (chip legenda `Nessuno/L2/L3/L4`, `#product-status`,
  `model-tag`, `.attribution-small`, footer) e **4 a 9 px** (date striscia oraria, `now-tag`,
  «ECMWF VS GFS»). Contrasto: footer 2,36:1, `hour-slider-label` 3,07:1, attribuzione
  Leaflet 3,17:1, `model-tag` 3,3:1, badge versione e `#product-status` 3,75:1. Non sono
  solo decorazioni: `#product-status` dice quale prodotto è attivo e le chip legenda dicono
  i livelli L2-L4.
- **Simple:** 9 px per l'attribuzione Leaflet, 10 px per `#layer-hint`, `#map-note`,
  `#legend-source`, `#status`, `#dpc-disclaimer` e footer; contrasto `#64748b` su `#111c31`
  (3,58:1) e footer 3,75:1; lo zoom Leaflet disabilitato `−` è 1,75:1 (decorativo, ma
  indica lo stato disabled).
- **Mare:** `dt` delle card evento (INIZIO, FINE, DURATA, PICCO HS, …) **10 px** con
  `#64748b` su `#111c31` = **3,58:1** (sotto 4,5:1 per testo normale): **323** coppie sotto
  soglia su 1.035 valutate, con 322 elementi a 10 px in `tab_mareggiate` (il numero dipende
  dal numero di episodi nel dataset corrente: 16 eventi × ~20 dt); `.k` delle
  metriche e `10,5 px` `.s`; l'attribuzione Leaflet è 9 px. Anche il bollettino coste ha
  `.k` a 10 px e 3,58:1 (8 casi). La pagina «Mare» ha `html,body{font-size:13px}` sotto
  520 px: molti testi secondari scendono sotto 11 px.

### 4.4 Navigazione e menu (§11.2)

- **Stato attuale (misurato):** in **Pro** la navigazione tra i prodotti è un `<select>` nativo
  (`#product-select`, 10 voci: nessuno, Mappe previsionali, Radar Player, Nowcast pioggia,
  Mappa dei rischi, Previsioni, Pannello LIVE, Fonti e metodologie, Teleconnessioni, Indici
  sperimentali) + `#metric-select` (26 voci in 5 optgroup) +
  riga radar scorrevole; in **Simple** `#layer-select` (5 voci: Precipitazione prevista,
  In Italia ora, Criticità DPC, Radar, Centraline); in **Mare** 3 tab (`role="tablist"`,
  navigabili con frecce) — l'unica navigazione «a schede» esistente.
- **Problemi misurati:**
  1. **Nessuna navigazione mobile dedicata**: la testata mobile è la testata desktop
     impilata (titolo, modalità, 3 giorni, prodotto, metrica): a 360×640 la mappa parte a
     y=397, cioè il 62% della prima schermata è navigazione; nessuna barra inferiore, nessun
     menu compatto, nessuna scheda prodotto; i prodotti non primari (Fonti, Teleconnessioni,
     Indici, Previsioni) stanno tutti nella stessa tendina da 10 voci con testo 11 px e
     altezza 28 px.
  2. **Pannelli in flusso che spingono la mappa** (LIVE 738, Radar Player 697, Nowcast 586,
     Mappe previsionali 347 a 390×844): il contenuto resta raggiungibile ma la mappa esce
     dalla prima schermata e la navigazione richiede scroll avanti/indietro. Non è un
     «bottom sheet» con stati peek/expanded.
  3. **Controlli contestuali**: la riga `.map-toolbar-scroll` (selettori radar) è una riga
     da 945 px (Radar Player) o 528 px (LIVE) che si scorre orizzontalmente senza indicatore
     di posizione; `#product-select-row` ha già il wrap corretto (1.3.2.7/1.3.2.24).
  4. **Landmark e screen reader:** 0 `<nav>`, 0 `<main>`, 0 `<header>`, 0 `<footer>` in Pro e
     Simple (solo `<div>`/`<section>`); nessuno skip-link; `#help-modal` è un dialog corretto
     ma i pannelli prodotto non hanno `aria-labelledby` (solo `aria-label` su Teleconnessioni
     e Indici, `role="region"`) né focus gestito all'apertura. In Mare i landmark ci sono.
  5. **Tooltip solo hover**: Pro ha 261 attributi `title` e 33 regole `:hover`; su touch il
     `title` non compare. Esistono alternative parziali (Guida «?», `<details>` «?» delle
     legende, `title` su molti bottoni con testo visibile), ma le spiegazioni delle chip
     legenda e delle voci icona restano solo su hover.
  6. **Menu irraggiungibile:** non misurato nessun controllo fuori viewport (0 overflow);
     i punti 1-4 sono di *esperienza*, non di irraggiungibilità.

### 4.5 Mappe (§11.3)

**Pro home – mappa e controlli (tutti i viewport):**

| Viewport | rect mappa (x,y,w,h) | px visibili nella prima schermata | controlli sovraimpressi (% mappa) |
|---|---|---:|---:|
| 360x640 | [21, 397, 318, 243] | 243 | 20.5% |
| 360x800 | [21, 430, 318, 304] | 304 | 16.4% |
| 390x844 | [21, 426, 348, 321] | 321 | 14.2% |
| 430x932 | [21, 386, 388, 354] | 354 | 11.6% |
| 768x1024 | [27, 304, 714, 614] | 614 | 3.4% |
| 1024x768 | [27, 304, 554, 461] | 461 | 5.9% |
| 1366x768 | [98, 247, 754, 640] | 521 | 3.1% |
| 1440x950 | [135, 247, 754, 640] | 640 | 3.1% |

- **Zoom/pan:** controlli Leaflet `+`/`−` 30×30 px (< 44) in alto a sinistra, dentro la mappa.
  Il CSS mobile (`#ui-fix-1-3-0-20`) imposta `touch-action: pan-y` su `#leaflet-map` a
  ≤ 767 px: lo scroll verticale della pagina resta al browser, il pan orizzontale e il pinch
  zoom della mappa dipendono dal browser e **non sono verificabili in headless** (da
  verificare su dispositivo fisico, limite dichiarato §2); il controllo zoom resta operativo.
- **Controlli che coprono la mappa:** a 360×640 il 20,5% (5,1% attribuzione, 2,8% zoom, 2,6%
  «Rischi», 2,8% «Sfuma», 2,8% «Colori», 4,5% «Criticità DPC»); a 390×844 il
  14.2%. Sono 4 interruttori + zoom + attribuzione, allineati sul bordo
  destro: non coprono il centro Italia (mappa 318×243 a 360: i controlli occupano la fascia
  destra e il basso). Con lo stato **stale** si aggiunge `#stale-badge` fisso (165,6×105,6)
  che a 360×640 copre il **20.8%** della mappa (angolo in basso a destra,
  sopra l'attribuzione) — vedi §4.7.
- **Legenda:** `#legend-container` a 390×844 è 348×24 a y=754 (subito sotto la mappa, dentro
  la prima schermata); le chip sono 10 px (vedi §4.3). Aprendo un prodotto la legenda
  principale lascia il posto a quella del prodotto (`#nowcast-legend`, `#fm-legend`, …).
- **Timeline/player:** in Radar Player la timeline sincronizzata è alta 229 px (390×844) e
  precede la mappa (`rect [10,447,370,229]`), slider a piena larghezza; in Nowcast il
  controllo è dentro `#nowcast-panel`; in Mappe previsionali il player (`fm-player`) ha
  bottoni 32×32 e slider nativo. Tutti entro il viewport (0 overflow).
- **Popup/tooltip:** `.leaflet-popup` max-width `calc(100vw - 24px)` (regola mobile),
  `#caletta-popup` con left/right 12 px, `.bl-tip` max-width `calc(100vw - 24px)`;
  la modale guida è l'unico overlay a schermo intero e chiude con ×/ESC.
- **Simple:** mappa `#map` 360×368 a 360×640 (inizia a y=157, quindi visibile per intero
  nella prima schermata: fondo 525 < 640); controlli solo zoom 30×30 e attribuzione (3,3% di
  copertura); la card provincia (bottom sheet) e il LIVE panel coprono la parte bassa della
  mappa quando aperti (per design). **Mare:** `#map-coast` 360,6×300 a 360 (overflow 19 px,
  §4.1) e mappa WMS nel tab «Mappa onde»; zoom 30×30.

### 4.6 Accessibilità (§11.6)

**Sintesi statica (scenario base 390×844):**

| Pagina | bottoni | link | input | select | senza nome accessibile | img / senza alt | landmarks | aria-live | skip link | heading (h1/h2/h3) |
|---|---:|---:|---:|---:|---:|---|---|---:|---|---|
| pro | 14 | 4 | 2 | 5 | 0 | 4/4 | nessuno | 10 | no | 1/3/10 |
| simple | 1 | 11 | 1 | 2 | 0 | 8/8 | aside×3, footer×1, header×1 | 2 | no | 1/2/2 |
| mare | 62 | 13 | 0 | 1 | 0 | 0/0 | footer×1, header×1, main×1, nav×1 | 7 | sì | 1/4/6 |

**Focus da tastiera (sequenza di 14 Tab):**

| Pagina | Viewport | elementi raggiunti con Tab | con outline visibile | senza indicatore visibile |
|---|---|---:|---:|---|
| pro | 390x844 | 14 | 12 | `button#help-btn`, `select#app-mode-select` |
| pro | 360x640 | 14 | 12 | `button#help-btn`, `select#app-mode-select` |
| simple | 390x844 | 14 | 14 | - |
| simple | 360x640 | 14 | 14 | - |
| mare | 390x844 | 14 | 14 | - |
| mare | 360x640 | 14 | 14 | - |

- **Nomi accessibili:** 0 controlli visibili senza nome (bottoni/link/input/select) su tutte
  e 3 le pagine; `lang="it"` su tutte; 1 solo `h1` per pagina; `aria-live` presente (Pro 10,
  Simple 2, Mare 7). I 4 `<img>` senza `alt` in Pro sono tile Leaflet decorative
  (`alt=""` non impostato da Leaflet) e non veicolano informazione; in Simple le tile sono
  stub 1×1 dell'harness.
- **Focus visibile:** Pro `#app-mode-select` e `#help-btn` **non hanno outline** al focus
  (regole `:focus-visible` assenti per loro; il resto usa l'outline di default del browser,
  `outline: auto 1px`, non uno stile coerente). Simple e Mare: 14/14 con outline (Mare
  `:focus-visible{outline:2px solid #60a5fa}` globale). `#help-btn` cambia solo
  bordo/colore (non misurato come outline).
- **Landmark e screen reader:** Pro/Simple senza `<header>/<main>/<nav>/<footer>` e senza
  skip-link: la navigazione con screen reader è una lista piatta di controlli; le sezioni
  prodotto non hanno intestazione associata (`aria-labelledby` assente sui pannelli, la
  modale guida sì: `aria-labelledby="help-title"` è presente nel markup `#help-modal`).
  Mare ha landmark, `role="tablist"`, `role="tab"`, `role="tabpanel"` e skip-link
  «Salta al contenuto».
- **Dimensione testo/contrasto:** vedi §4.3 (molti 10 px e rapporti 2,36-3,75:1).
- **Colore:** i livelli di rischio hanno etichetta testuale (chip «Nessuno/L2 Moderato/L3
  Forte/L4 Estremo», badge, numeri) e non solo colore; le tavolozze mappa/radar restano
  comunque veicolate dal colore con legenda numerica (nessuna verifica daltonismo possibile
  con misure automatiche: limite dichiarato; proposta di texture/pattern non misurabile qui).

### 4.7 Modale guida, banner introduttivo, stato stale

**Guida e intro per viewport:**

| Viewport | Help: card (w×h) | Help: body scrollabile (client/scroll) | Help: × (w×h) | ESC chiude | Intro: rect | Intro: bottoni (h) |
|---|---|---|---|---|---|---|
| 360x640 | 336×616 | sì (519/2148) | 34×34 | sì | [10, 10, 340, 330] | 36 |
| 360x800 | 336×776 | sì (679/2148) | 34×34 | sì | [10, 10, 340, 330] | 36 |
| 390x844 | 366×820 | sì (726/1938) | 34×34 | sì | [10, 10, 370, 330] | 36 |
| 430x932 | 406×908 | sì (814/1833) | 34×34 | sì | [10, 10, 410, 295] | 36 |
| 768x1024 | 680×1000 | sì (920/1202) | 34×34 | sì | [12, 12, 744, 188] | 36 |
| 1024x768 | 680×744 | sì (664/1202) | 34×34 | sì | [12, 12, 1000, 194] | 36 |
| 1366x768 | 680×744 | sì (664/1202) | 34×34 | sì | [83, 16, 1200, 144] | 36 |
| 1440x950 | 680×926 | sì (846/1202) | 34×34 | sì | [120, 16, 1200, 144] | 36 |

- **Help modal:** entra sempre nel viewport (card = viewport − 24 px), body scrollabile a
  tutti i viewport (tabella sopra: a 390×844 726 px visibili su 1.938), chiude con ESC e con
  ×; il × è 34×34 px (< 44); `#help-btn` è fisso 34×34 in alto a destra (sopra
  `#intro-banner` che riserva 44 px di `padding-right` sul titolo).
- **Intro banner:** visibile solo senza `localStorage.mri.introBanner.v1`, nel flusso,
  dentro il viewport; 5 pulsanti (3 scorciatoie «Apri il LIVE», «Mappe previsionali»,
  «Mappa dei rischi», «Ho capito», «×») alti 36 px (< 44). Non copre la mappa (la spinge).
- **Stato stale (32 h 4 min):**

| Viewport | banner in flusso (rect) | testo banner | badge fisso (rect) | badge sopra la mappa (% mappa) |
|---|---|---|---|---:|
| 360x640 | [21, 419, 318, 50] | Dati radar fermi alle 20:51 UTC (32 h 4 min fa) — il nowcast non è aggiornato. | [186, 526, 166, 106] | 20.8% |
| 390x844 | [21, 415, 348, 50] | Dati radar fermi alle 20:53 UTC (32 h 4 min fa) — il nowcast non è aggiornato. | [203, 730, 179, 106] | 12.3% |
| 1440x950 | [120, 232, 1200, 34] | Dati radar fermi alle 20:56 UTC (32 h 4 min fa) — il nowcast non è aggiornato. | [1218, 884, 214, 58] | 0% |

  Il banner in flusso è corretto (non copre nulla, spinge il contenuto, `role="status"`),
  ma `#stale-badge` fisso a 360 e 390 si sovrappone alla mappa (e all'attribuzione Leaflet)
  in basso a destra: 20,8% della mappa a 360×640 (badge 166×106 a `[186,526]`), 12,3% a
  390×844 (badge 179×106 a `[203,730]`), 0% a 1440×950 (badge 214×58 fuori dalla mappa).
  Proposta: spostare il badge nel flusso/footer quando il banner in flusso è già visibile,
  o ridurlo a chip 44×44 espandibile.

### 4.8 Prestazioni (§11.4)

**Risorse al boot (390×844, build locale, rete esterna bloccata):**

| Pagina | risorse | trasferito (KB, locale) | risorsa più pesante | nodi DOM | heap JS (MB) | DCL (ms) | load (ms) |
|---|---:|---:|---|---:|---:|---:|---:|
| pro | 20 | 12024 | /data/latest/meteorisk-points.json (11595 KB) | 3444 | 107.2 | 1112 | 1128 |
| simple | 19 | 700 | /data/geography/province_italiane.geojson (415 KB) | 302 | 7.9 | 268 | 330 |
| mare | 4 | 210 | /data/geography/leaflet/leaflet.js (144 KB) | 1781 | 2.9 | 191 | 195 |

- **Pro:** `data/latest/meteorisk-points.json` è **11595 KB** su
  12024 KB di trasferimento (96,4%) e viene letto al boot (fetch da 268 ms in
  locale); 10 fetch, 3.444 nodi DOM, heap JS 107,2 MB. Su 4G/3G
  reale è il collo di bottiglia del primo caricamento mobile, nonostante il resto (leaflet
  144 KB, nowcast.json 138 KB, weekly 55 KB) sia piccolo. La cache HTTP/SW è presente
  (`sw.js`); il nowcast client N1 (worker) e il lazy loading di Fonti/nowcast-reliability
  sono già introdotti (1.3.2.0, 1.3.2.25). Proposta: pubblicare una versione ridotta/indicizzata
  o caricare `meteorisk-points.json` in modo lazy/differito (es. dopo il primo paint o solo
  quando serve il pannello punti), oppure compressione/streaming; è il punto P2 principale.
- **Simple:** 19 risorse, 700 KB, 302 nodi DOM, heap 7,9 MB; il layer Radar carica
  `convective_structures.json` + `storm_tracks.json` solo all'apertura (già lazy, dichiarato
  nel footer). Nessun problema misurato.
- **Mare:** 4 risorse, 210 KB, 1.781 nodi DOM, heap 2,9 MB; il tab Bollettino/Mappa carica i
  dataset mare locali. Nessun problema misurato (ma 13.604 px di altezza pagina in
  Mareggiate a 360×640, 8.892 px a 1440×950: lista eventi lunga, scroll; nessun burst di rete).
- **Animazioni/rendering:** non misurato jank/fps (limite); `prefers-reduced-motion` è
  rispettato in Pro (2 regole) ma non in Simple/Mare (0 regole).

---

## 5. Proposta di navigazione mobile dedicata (§11.2)

Obiettivo: **non comprimere l'interfaccia desktop** e **non creare una versione impoverita**
(tutte le funzioni restano). Implementazione consigliata in una release dedicata
**1.3.2.28** con test misurati sul modello di `scripts/quality/mobile_audit.py` (criteri di
accettazione in §6). Di seguito il progetto dettagliato.

### N1. Barra di navigazione inferiore (Pro, ≤ 767 px) — 5 destinazioni

- **Barra fissa in basso** (`position:fixed; bottom:0; left:0; right:0`), altezza 56 px +
  `env(safe-area-inset-bottom)`, 5 voci con icona + etichetta (testo ≥ 11 px), area toccabile
  ≥ 48×48 px, `role="navigation"` + `aria-label="Sezioni principali"`, stato attivo con
  `aria-current="page"` e indicatore non solo cromatico (bordo/underline + grassetto).
- Voci: **Mappa** (prodotto `rischi`, métrica corrente), **Radar** (`radar-player`),
  **Nowcast** (`nowcast`), **LIVE** (`live`), **Altro** (apre il menu §N2).
- La barra è *sincronizzata* con `#product-select` e `activeProductId` (una sola fonte di
  stato: `selectProduct(id)`); su desktop (≥ 768 px) la barra resta nascosta e resta la
  toolbar attuale (nessuna rimozione di controlli).
- Il contenuto riceve `padding-bottom: calc(56px + env(safe-area-inset-bottom))` per non
  finire sotto la barra (verifica: nessun controllo coperto, `#risk-summary` e footer sopra).

### N2. Menu «Altro» e schede di prodotto — pannello espandibile (bottom sheet)

- **Bottom sheet** con 3 stati (peek 38dvh / half 62dvh / full 92dvh), maniglia (44×44),
  intestazione sticky con titolo + **chiudi 44×44**, `role="dialog" aria-modal="true"`,
  focus iniziale sul titolo, ESC/back chiude, ritorno del focus al pulsante che l'ha aperto.
  Contenuto scrollabile (`-webkit-overflow-scrolling:touch`, `overscroll-behavior:contain`).
- Il foglio ospita i prodotti oggi in `#product-select`: Mappe previsionali, Previsioni,
  Fonti e metodologie, Teleconnessioni e indici, Indici sperimentali (solo Sviluppo), più
  la Guida «?» e il link «Mare». Voci con altezza ≥ 48 px, raggruppate per uso («Previsioni»,
  «Analisi», «Informazioni»).
- **Schede interne** (tab) per i prodotti già multi-sezione: Mappe previsionali (Modello/Area/
  Variabile + player), Fonti (sezioni `<details>`), Indici (tab), Nowcast (Vista/Soglia/
  Nuvole). I controlli contestuali restano nella riga `.map-toolbar-scroll` con
  `scroll-snap-type: x proximity` e un indicatore di overflow (gradiente + pallini), non
  nascosti.
- **Mappa sempre visibile**: il foglio non spinge la mappa (overlay scorrevole con
  `max-height: 48dvh` come già fa `#live-panel` ≤ 767 oppure peek 38dvh), a differenza dei
  pannelli in flusso misurati (§4.1). Chiuso il foglio, la mappa torna interamente visibile.

### N3. Testata compatta e controlli contestuali (Pro)

- **Header a 2 righe**: riga 1 = titolo abbreviato + badge versione + «?» 44×44 + «Altro»;
  riga 2 = segmento **Oggi/Domani/Dopodomani** (3 bottoni ≥ 44 px, `aria-pressed`) e
  **selettore metrica** (`#metric-select` con label visibile, altezza 44 px, font 16 px per
  evitare lo zoom iOS). Il selettore «Modalità» (Pro/Semplice/Sviluppo) e «Info · Cos'è
  MeteoRisk?» migrano nel foglio «Altro».
- **Mappa:** interruttori di sovraimpressione (`Rischi/Sfuma/Colori/Province/Criticità DPC`)
  in un unico pulsante «Livelli» 44×44 che apre una mini-scheda (o una riga orizzontale sotto
  la mappa, fuori dalla mappa): riduce la copertura dal 20.5% a ~5% (solo
  zoom 44×44 e attribuzione). Zoom Leaflet portato a 44×44.
- **Legenda** in un foglio inferiore collassato (chip con `aria-label` e testo 12 px,
  espandibile); **badge stale** accorpato al banner in flusso o chip 44×44.

### N4. Simple: allineamento (non impoverimento)

- Header: ricerca 44 px di altezza, font 16 px; `#geo-me` 44; `#app-mode-select` 44;
  `#layer-select` 44. Bottom sheet card/LIVE: maniglia + chiusura 44×44, `aria-modal` e
  focus trap; chip LIVE 44 px. Aggiungere `<main>` + skip-link e `:focus-visible` globale
  come Mare. Le funzioni restano tutte.

### N5. Mare: fix e allineamento

- Fix overflow P0 (`.coast-top/.wms-top { grid-template-columns: minmax(0,1fr) }` + item
  `min-width:0`; tabelle `.method` in `.table-wrap` o `overflow-x:auto` con `max-width:100%`).
- Target: `.tab`, `.back`, `#refresh-btn`, select e input a 44 px; `input#coast-rough` con
  label cliccabile estesa (min 44); `button.btn-link`/`.linkish` con padding (altezza ≥ 44).
- Testo: `dt`/`.k` a ≥ 11-12 px e colore `#94a3b8` (contrasto ~5:1 su `#111c31`); footer 12 px;
  `prefers-reduced-motion`.

### N6. Tooltip e alternative al touch (§11.5)

- Sostituire i `title` delle chip legenda con `<button class="info">` + `aria-label` +
  apertura di una scheda (o `<details>`), già pattern esistente (`.legend-help`). I `title`
  possono restare come fallback desktop. Popup chiudibili con × 44×44 e tocco fuori;
  selettori nativi mantenuti (accessibili) ma con altezza 44 e font 16.

---

## 6. Piano di fix proposto (priorità e criteri di accettazione)

| Pri | Intervento | File | Criterio di accettazione (misurabile con `mobile_audit.py`) |
|---|---|---|---|
| **P0** | Mare: overflow `.coast-top/.wms-top` (`minmax(0,1fr)` + `min-width:0`) e tabelle `.method` | `mare/index.html` CSS | `overflow_x == 0` per `mareggiate_method_open`, `tab_coste` a 360×640/360×800/390×844 |
| **P0** | Navigazione mobile dedicata Pro (N1-N3) | HTML/CSS/JS Pro | barra inferiore 5 voci ≥ 48×48; sheet overlay non sposta la mappa (`map_rect.y` invariato a 390); `#product-select` ancora funzionante su desktop; 0 overflow; test pinned |
| **P1** | Touch target ≥ 44 px (Pro, Simple, Mare) | CSS 3 pagine | `touch_lt44` = 0 (o solo eccezioni documentate WCAG, es. link inline) a 390×844 su home e scenari principali |
| **P1** | Testo minimo: 10 px → 12 px dove è informazione; `dt`/`.k` Mare; footer; chip legenda | CSS | `font_lt11` ≤ 10 su Pro home 390 (solo attribuzioni legali dichiarate), 0 su Mare `dt`/`.k`, 0 su Simple |
| **P1** | Contrasto: footer `#94a3b8`, `label`/`attribution` `#94a3b8`, `model-tag` (testo scuro/bordo), `dt` Mare | CSS | `contrast_fail == 0` nelle coppie valutate di `home` per le 3 pagine |
| **P1** | Badge stale non sopra la mappa su mobile | CSS/JS Pro | `stale.badgeOverMapPct == 0` a 360×640 e 390×844 |
| **P1** | Simple: `#geo-input` 16 px e 44 px, controlli 44 px, `<main>` + skip-link, focus-visible | `simple/index.html` | `touch_lt44 == 0` su home; focus 14/14; landmark presenti |
| **P2** | Prestazioni: `meteorisk-points.json` (11,6 MB al boot) differito/lazy o ridotto | Pro/engine | `topResources[0].kb` < 1000 KB al boot (o caricamento dopo il primo paint misurato) |
| **P2** | Accessibilità Pro: `<main>`, `<nav>`, skip-link, titoli/`aria-labelledby` pannelli, `:focus-visible` su `#help-btn`/`#app-mode-select` | Pro | landmark presenti, focus sequence 14/14 con indicatore, skip link |
| **P2** | `test_mobile_responsive.mjs` (oggi FAIL 2 errori + drift 56dvh): allineare gli attesi a 38dvh/touch reale o togliere i valori superati e aggiungere i check misurati | `scripts/tests/` | test verde con le regole effettive; nessuna asserzione su regole sovrascritte |
| **P2** | Tooltip: da `title` a `aria-label`/scheda per chip legenda e voci icona | HTML/JS | conteggio `title` informativi ridotto; alternativa tap presente |

---

## 7. Modifiche effettuate

- **Nessuna modifica a HTML, `VERSION`, `sw.js`, workflow, `data/**`, `TODO_1.3.md`.**
- Aggiunti: `docs/MOBILE_UX_AUDIT.md` (questo file), `docs/RESPONSIVE_TESTS.md`,
  `docs/MOBILE_UX_AUDIT.json`, `scripts/quality/mobile_audit.py`,
  `scripts/quality/mobile_audit_collect.js`, `scripts/quality/mobile_audit_summary.py`,
  `scripts/tests/test_mobile_ux_audit.py`; aggiornato `docs/README.md` (3 voci).
- Le proposte N1-N6 e il piano §6 sono documentati e **non applicati** (release dedicata
  1.3.2.28).

## 8. Stato di validazione (§14)

| Ambito | Stato |
|---|---|
| Audit mobile misurato su 3 pagine × 8 viewport × scenari (overflow, touch, font, contrasto, a11y, mappa, perf) | **COMPLETATO E VERIFICATO** |
| Documenti `MOBILE_UX_AUDIT.md` e `RESPONSIVE_TESTS.md` con tutti i punti del §11 | **COMPLETATO E VERIFICATO** |
| JSON macchina-leggibile `docs/MOBILE_UX_AUDIT.json` + coerenza con i documenti (test) | **COMPLETATO E VERIFICATO** |
| Harness riproducibile `scripts/quality/mobile_audit.py` + collector + summary + test | **COMPLETATO E VERIFICATO** |
| Navigazione mobile a schede/tab (Mare `role="tablist"`; Pro/Simple `select` + pannelli) | **PARZIALMENTE IMPLEMENTATO** (solo Mare ha tab dedicati; §4.4) |
| Navigazione mobile dedicata (barra inferiore, bottom sheet, schede, header compatto) | **NON IMPLEMENTATO** (proposta §5) |
| Fix CSS overflow Mare 360 px (P0) e touch/leggibilità/contrasto (P1) | **NON IMPLEMENTATO** (piano §6) |
| Fix accessibilità Pro/Simple (landmark, skip-link, focus-visible, aria pannelli) | **NON IMPLEMENTATO** (piano §6) |
| Ottimizzazione `meteorisk-points.json` (11,6 MB al boot) | **NON IMPLEMENTATO** (misurato §4.8, piano §6) |
| Allineamento del test strutturale `test_mobile_responsive.mjs` (2 asserzioni P4 rosse + 56dvh vs 38dvh) | **NON IMPLEMENTATO** (drift misurato §3) |
| Verifica su dispositivo fisico (iOS Safari/Android Chrome), gesture pinch/pan, screen reader VoiceOver/TalkBack, fps/jank | **NON IMPLEMENTATO** (limite dichiarato §2) |
| Verifica del contrasto su sfondi con gradiente/immagine e della distinguibilità dei colori (daltonismo) | **NON IMPLEMENTATO** |

## 9. Limiti residui

- Misure in Edge headless/Chromium: non coprono WebKit/Safari iOS né un telefono reale;
  `is_mobile=false` misura il CSS exact-viewport ma non la barra URL mobile né il pinch.
- Rete esterna bloccata per determinismo: i pannelli che dipendono da API esterne (previsioni
  orarie Open-Meteo, tile S3/DPC, WMS) sono misurati nella *struttura* (con fallback/errore
  dichiarato dal client) e non nei contenuti; i 403 esterni non sono difetti dell'app.
- Il contrasto automatico valuta solo sfondi a tinta (nessuna immagine/gradiente/canvas/SVG
  mappa); la verifica del daltonismo e delle texture non è misurabile con questi strumenti.
- Il numero di elementi `font < 11` e `contrast fail` in Mare dipende dal numero di episodi
  presenti nel dataset snapshot (16 eventi; 322 `dt`).
- La bozza di navigazione mobile dedicata (N1-N6) non è ancora implementata né testata su
  dispositivo: i criteri di accettazione sono definiti in §6 ma lo stato resta NON
  IMPLEMENTATO.
- Testo in italiano: l'audit misura il layout, non la qualità editoriale dei testi.

## 10. Riproduzione

Vedi `docs/RESPONSIVE_TESTS.md` (comandi, dipendenze, matrice e come rigenerare il JSON):
`python scripts/quality/mobile_audit.py all --out evidence/mobile_audit` e
`python scripts/quality/mobile_audit_summary.py --raw-dir evidence/mobile_audit --out docs/MOBILE_UX_AUDIT.json`.
