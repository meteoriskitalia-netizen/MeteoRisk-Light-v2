# RESPONSIVE_TESTS — Matrice viewport × pagina × scenari (Intervento 11, §11.7)

**Build:** `mri-light-1.3.2.27.html` (VERSION 1.3.2.27, BUILD 290), `simple/index.html`,
`mare/index.html`. **Snapshot `main`:** `ddacc92d49b05ba28d922c466c50e69752ad1d86`
(2026-12-30T04:15:28Z, tree `b87bd9d5538aab601464240576494b2bc0fa279f`, 1.385 file).
**Ambiente:** Microsoft Edge headless (`msedge.exe`) + Playwright Python (Chromium), build
locale su `127.0.0.1`, rete esterna bloccata (vedi §2 e §7). **Risultato macchina-leggibile:**
`docs/MOBILE_UX_AUDIT.json` (schema `meteorisk.mobile_ux_audit/1`); documento di analisi:
`docs/MOBILE_UX_AUDIT.md`. **Evidenze della sessione:** `work_next_11_mobile/evidence/`
(`audit_pro.json`, `audit_simple.json`, `audit_mare.json`, `static_scan.json`,
`shots/*.png` — 100+ screenshot).

---

## 1. Matrice viewport × pagina × scenari

**Viewport (8):** 360×640, 360×800, 390×844, 430×932, 768×1024, 1024×768, 1366×768,
1440×950 (riferimento desktop). I 6 del §11.7 (360, 390, 430, 768, 1024, 1366) più 360×800
(smartphone piccolo alto) e 1440×950 (desktop di riferimento).

**Pagine (3):** `/` = Pro (`mri-light-1.3.2.27.html`), `/simple/` = Simple, `/mare/` = Mare.

**Scenari (24: 12 Pro + 8 Simple + 4 Mare; 187 misure = 11×8 Pro + 3 `stale` + 8×8 Simple + 4×8 Mare):**

| Pagina | Scenari | # | Totale misure (8 viewport) |
|---|---|---:|---:|
| Pro `/` | `home` (Mappa dei rischi), `help` (modale guida), `prod_forecast-maps`, `prod_radar-player`, `prod_nowcast`, `prod_forecast`, `prod_live`, `prod_sources`, `prod_teleconn`, `prod_indici` (Sviluppo), `intro` (banner prima apertura), `stale` (dati fermi 32 h 4 min — solo 360×640, 390×844, 1440×950) | 12 | 91 |
| Simple `/simple/` | `home`, `card` (provincia RM, tab 3 giorni), `card_hour` (tab ora per ora), `layer_live`, `layer_radar`, `layer_hydro`, `layer_stations`, `search` (dropdown comuni, geocoding mockato) | 8 | 64 |
| Mare `/mare/` | `tab_mareggiate`, `mareggiate_method_open` (`details` metodo aperto), `tab_coste` (località selezionata), `tab_mappa` (mappa onde) | 4 | 32 |

**Cosa si misura per ogni cella** (dettaglio in `scripts/quality/mobile_audit_collect.js`):
overflow di pagina (`scrollWidth` − `innerWidth`) ed elementi fuori viewport senza scroller
(figli di `<details>` chiusi e skip-link esclusi); target interattivi visibili con
`< 44` / `< 32` / `< 24` px (link inline nel testo esclusi); elementi con testo diretto a
`< 12` / `< 11` / `< 10` px; coppie testo/sfondo sotto contrasto WCAG (4,5:1 normale,
3:1 grande; sfondi con gradiente non valutati); nomi accessibili/alt/landmark/aria-live/
skip-link; sequenza di 14 Tab con verifica dell'indicatore di focus (solo 390×844 e
360×640); rettangolo della mappa, pixel visibili nella prima schermata, % di mappa coperta
dai controlli; risorse/`transferSize`/nodi DOM/heap JS; scroller orizzontali; elementi
`fixed`; console error e `pageerror`.

---

## 2. Comandi per riprodurre

**Prerequisiti:** Windows con Microsoft Edge installato in
`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`; Python 3.14 con `playwright`
(`pip install playwright`; non serve scaricare browser, usa Edge); Node ≥ 20 per
`node --check`/test `.mjs`. Nessuna dipendenza da API esterne: l'harness le blocca.

```powershell
# 1) Audit misurato (tutte le pagine, 8 viewport, ~8-12 min; oppure una pagina: pro|simple|mare)
python scripts/quality/mobile_audit.py all --root . --out evidence\mobile_audit
#    varianti: --vp 390x844 (un solo viewport)  --no-shots  --port 8791

# 2) Riassunto deterministico -> docs/MOBILE_UX_AUDIT.json
python scripts/quality/mobile_audit_summary.py --raw-dir evidence\mobile_audit --out docs\MOBILE_UX_AUDIT.json

# 3) Test automatici dell'audit (senza browser)
python -m pytest scripts\tests\test_mobile_ux_audit.py -q --capture=sys

# 4) Test strutturale esistente (presenza regole CSS; NON misura il rendering)
#    su 1.3.2.27 e' ROSSO (2 errori P4 + drift 56dvh/38dvh): vedi MOBILE_UX_AUDIT.md §3
node scripts\tests\test_mobile_responsive.mjs
```

- Output raw: `evidence/mobile_audit/audit_pro.json`, `audit_simple.json`, `audit_mare.json`;
  screenshot in `evidence/mobile_audit/shots/<pagina>_<viewport>_<scenario>.png`.
  In questa sessione gli stessi file sono in `work_next_11_mobile/evidence/` (raw) e
  `work_next_11_mobile/evidence/shots/` (screenshot).
- I comandi in `scripts/quality/mobile_audit.py` sono gli stessi usati per produrre
  `docs/MOBILE_UX_AUDIT.json` (stesso collector `mobile_audit_collect.js`, stesso
  `mobile_audit_summary.py`); il JSON committato contiene la matrice completa (187 righe) e
  i dettagli dei viewport chiave (390×844 per Pro/Simple; 360×640 e 390×844 per Mare) con gli
  sha256 dei raw.
- **Nota tempi:** 3 esecuzioni in parallelo (Pro, Simple, Mare) sono state usate in questa
  sessione; i tempi `dclMs`/`loadMs`/`heapMB` nel JSON sono indicativi di quel contesto.

---

## 3. Risultati misurati

### 3.1 Pro — scenario base `home` (tutti i viewport)

Legenda colonne: *elementi fuori viewport* = elementi visibili che sbordano senza essere
dentro un contenitore scrollabile; *touch <44 / <32* = target interattivi visibili sotto
soglia (link inline nel testo esclusi); *font <11 / <10* = elementi con testo diretto sotto
soglia; *contrasto fail/valutati* = coppie sotto WCAG (normale 4,5:1, grande 3:1);
*mappa* = larghezza×altezza a y, pixel visibili nella prima schermata, % di mappa coperta dai
controlli sovraimpressione (zoom, attribuzione, interruttori).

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

### 3.2 Simple — scenario base `home` (tutti i viewport)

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

### 3.3 Mare — scenario base `tab_mareggiate` (tutti i viewport)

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

### 3.4 Tutti gli scenari al viewport 390×844

**Pro:**

| Scenario | overflowX | touch <44 (<32) | font <11 (<10) | contrasto fail/valutati |
|---|---:|---:|---:|---:|
| home | 0 | 25 (13) | 145 (4) | 22/228 |
| help | 0 | 25 (13) | 145 (4) | 22/228 |
| prod_forecast-maps | 0 | 34 (13) | 144 (4) | 23/237 |
| prod_radar-player | 0 | 35 (18) | 143 (4) | 26/238 |
| prod_nowcast | 0 | 33 (15) | 165 (4) | 25/254 |
| prod_forecast | 0 | 40 (29) | 159 (20) | 23/257 |
| prod_live | 0 | 37 (14) | 162 (4) | 25/253 |
| prod_sources | 0 | 23 (12) | 161 (4) | 23/244 |
| prod_teleconn | 0 | 18 (7) | 147 (4) | 19/223 |
| prod_indici | 0 | 21 (7) | 167 (12) | 18/267 |
| intro | 0 | 30 (13) | 148 (4) | 22/233 |
| stale | 0 | 25 (13) | 145 (4) | 22/230 |

**Simple:**

| Scenario | overflowX | touch <44 (<32) | font <11 (<10) | contrasto fail/valutati |
|---|---:|---:|---:|---:|
| home | 0 | 8 (8) | 39 (4) | 20/52 |
| card | 0 | 8 (8) | 39 (4) | 20/52 |
| card_hour | 0 | 8 (8) | 39 (4) | 20/52 |
| layer_live | 0 | 20 (20) | 68 (21) | 24/96 |
| layer_radar | 0 | 9 (9) | 61 (25) | 27/70 |
| layer_hydro | 0 | 9 (9) | 39 (4) | 20/50 |
| layer_stations | 0 | 10 (10) | 39 (4) | 20/53 |
| search | 0 | 14 (8) | 45 (4) | 20/63 |

**Mare:**

| Scenario | overflowX | touch <44 (<32) | font <11 (<10) | contrasto fail/valutati |
|---|---:|---:|---:|---:|
| tab_mareggiate | 0 | 55 (55) | 322 (0) | 323/1035 |
| mareggiate_method_open | 5 | 55 (55) | 322 (0) | 323/1081 |
| tab_coste | 0 | 75 (23) | 18 (4) | 8/663 |
| tab_mappa | 0 | 14 (14) | 4 (4) | 0/82 |

### 3.5 Casi con overflow orizzontale di pagina > 0 (tutti i viewport)

| Pagina | Viewport | Scenario | overflowX | elementi fuori viewport (senza scroller) | esempio di elemento |
|---|---|---|---:|---:|---|
| mare | 360x640 | mareggiate_method_open | 35 | 11 | `table:nth-of-type(1)` (right=395, w=367) |
| mare | 360x640 | tab_coste | 19 | 54 | `img.leaflet-tile.leaflet-tile-loaded:nth-of-type(1)` (right=166, w=256) |
| mare | 360x800 | mareggiate_method_open | 35 | 11 | - |
| mare | 360x800 | tab_coste | 19 | 54 | - |
| mare | 390x844 | mareggiate_method_open | 5 | 11 | `table:nth-of-type(1)` (right=395, w=367) |

Esito: **Pro e Simple PASS (0 overflow in 91 + 64 misure)**; **Mare FAIL** su
`mareggiate_method_open` (360×640 = 35 px, 360×800 = 35 px, 390×844 = 5 px) e `tab_coste`
(360×640 = 19 px, 360×800 = 19 px); gli altri 27 casi Mare = 0. Fix proposto in
`MOBILE_UX_AUDIT.md` §4.1 e §6 (P0).

### 3.6 Guida, banner introduttivo, stato stale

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

| Viewport | banner in flusso (rect) | testo banner | badge fisso (rect) | badge sopra la mappa (% mappa) |
|---|---|---|---|---:|
| 360x640 | [21, 419, 318, 50] | Dati radar fermi alle 20:51 UTC (32 h 4 min fa) — il nowcast non è aggiornato. | [186, 526, 166, 106] | 20.8% |
| 390x844 | [21, 415, 348, 50] | Dati radar fermi alle 20:53 UTC (32 h 4 min fa) — il nowcast non è aggiornato. | [203, 730, 179, 106] | 12.3% |
| 1440x950 | [120, 232, 1200, 34] | Dati radar fermi alle 20:56 UTC (32 h 4 min fa) — il nowcast non è aggiornato. | [1218, 884, 214, 58] | 0% |

### 3.7 Accessibilità statica (390×844 base)

| Pagina | bottoni | link | input | select | senza nome accessibile | img / senza alt | landmarks | aria-live | skip link | heading (h1/h2/h3) |
|---|---:|---:|---:|---:|---:|---|---|---:|---|---|
| pro | 14 | 4 | 2 | 5 | 0 | 4/4 | nessuno | 10 | no | 1/3/10 |
| simple | 1 | 11 | 1 | 2 | 0 | 8/8 | aside×3, footer×1, header×1 | 2 | no | 1/2/2 |
| mare | 62 | 13 | 0 | 1 | 0 | 0/0 | footer×1, header×1, main×1, nav×1 | 7 | sì | 1/4/6 |

### 3.8 Focus da tastiera (14 Tab)

| Pagina | Viewport | elementi raggiunti con Tab | con outline visibile | senza indicatore visibile |
|---|---|---:|---:|---|
| pro | 390x844 | 14 | 12 | `button#help-btn`, `select#app-mode-select` |
| pro | 360x640 | 14 | 12 | `button#help-btn`, `select#app-mode-select` |
| simple | 390x844 | 14 | 14 | - |
| simple | 360x640 | 14 | 14 | - |
| mare | 390x844 | 14 | 14 | - |
| mare | 360x640 | 14 | 14 | - |

### 3.9 Mappa Pro (home) e spostamento con i prodotti (390×844)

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

### 3.10 Prestazioni al boot (390×844, build locale)

| Pagina | risorse | trasferito (KB, locale) | risorsa più pesante | nodi DOM | heap JS (MB) | DCL (ms) | load (ms) |
|---|---:|---:|---|---:|---:|---:|---:|
| pro | 20 | 12024 | /data/latest/meteorisk-points.json (11595 KB) | 3444 | 107.2 | 1112 | 1128 |
| simple | 19 | 700 | /data/geography/province_italiane.geojson (415 KB) | 302 | 7.9 | 268 | 330 |
| mare | 4 | 210 | /data/geography/leaflet/leaflet.js (144 KB) | 1781 | 2.9 | 191 | 195 |

### 3.11 Esito sintetico per area

| Area (soglia) | Pro | Simple | Mare |
|---|---|---|---|
| Overflow orizzontale (= 0 px) | **PASS** (0/91) | **PASS** (0/64) | **FAIL** (5/32: 35, 35, 5, 19, 19 px) |
| Touch target ≥ 44 px | **FAIL** (25/31 < 44 a 390 home; 50/54 a 1024) | **FAIL** (8/16 < 44 a 390 home; 20/31 col LIVE) | **FAIL** (55/78 < 44 a 360; 55/78 anche a 1440) |
| Touch target ≥ 32 px (gate dichiarato Pro) | **FAIL** (13 < 32 a 390 home) | **FAIL** (8 < 32 a 390 home) | **FAIL** (55 < 32 a 360) |
| Testo ≥ 11 px (informazione) | **FAIL** (145 elem. < 11 a 390 home) | **FAIL** (39) | **FAIL** (322 `dt` a 10 px a 360) |
| Contrasto ≥ 4,5:1 (testo normale) | **FAIL** (22 coppie a 390 home) | **FAIL** (20) | **FAIL** (323 coppie a 360) |
| Modale guida nel viewport + ESC/× | **PASS** | n.a. | n.a. |
| Banner intro nel viewport | **PASS** (rect dentro; bottoni 36 px < 44) | n.a. | n.a. |
| Badge stale non sopra la mappa | **FAIL** (20.8% a 360; 12.3% a 390) | n.a. | n.a. |
| Landmark semantici + skip-link | **FAIL** (0 landmark, no skip) | **FAIL** (header/footer only, no main/skip) | **PASS** (header/nav/main/footer + skip) |
| Focus visibile :focus-visible | **FAIL** (2/14 senza outline) | **PASS** (14/14) | **PASS** (14/14) |
| Nomi accessibili mancanti | **PASS** (0) | **PASS** (0) | **PASS** (0) |
| Nessun errore JS / 4xx locale | **PASS** (0 pageerror, 0 4xx) | **PASS** | **PASS** |
| Prestazioni boot (payload) | **FAIL** (11595 KB su 12024 KB: points 96,4%) | **PASS** (700 KB) | **PASS** (210 KB) |
| Navigazione mobile dedicata (§11.2) | **NON IMPLEMENTATA** | **NON IMPLEMENTATA** (select + bottom sheet) | **PARZIALE** (tab + skip, nessuna barra) |

---

## 4. Soglie e criteri di lettura

- **Overflow:** `scrollWidth - innerWidth == 0` a ogni viewport (criterio del §11.7). Un
  elemento dentro un contenitore con `overflow-x: auto/scroll` o `hidden/clip` il cui
  rettangolo è dentro il viewport è classificato come «scrollabile/clippato» e non è un
  overflow di pagina; i figli di `<details>` chiusi e lo skip-link (`left:-9999px`) sono
  esclusi dalla scansione.
- **Touch:** soglia raccomandata 44×44 px (Apple HIG / WCAG 2.5.5); 32×32 è il gate minimo
  dichiarato nel CSS mobile Pro (`#ui-fix-1-3-0-20`); 24×24 è il minimo WCAG 2.2 AA (2.5.8).
  Un target è «sotto soglia» se `width < 44 || height < 44`. I link inline dentro un testo
  (> 40 caratteri) sono esclusi (eccezione WCAG 2.5.8) e contati a parte.
- **Font:** informazione/testo leggibile ≥ 11-12 px; l'audit misura il `font-size` calcolato
  degli elementi con nodo di testo diretto visibile (esclusi `script/style/option/svg`).
- **Contrasto:** rapporto WCAG 2.x `(L1+0.05)/(L2+0.05)`; soglia 4,5:1 per testo normale e
  3:1 per testo grande (≥ 24 px, o ≥ 18,66 px in grassetto); sfondi con gradiente/immagine
  marcati «non valutati»; il colore effettivo viene composto risalendo i background
  trasparenti.
- **Mappa:** `map_covered_pct` = somma delle aree di intersezione tra i controlli
  sovraimpressione visibili (zoom, attribuzione, `.map-corner-switches > *`, selettore
  fascia, etichetta nowcast) e il rettangolo della mappa, diviso l'area della mappa.
- **Accessibilità:** nome accessibile = `aria-label`/`aria-labelledby`/`title`/`label[for]`/
  `label` contenitore/testo/`placeholder`/`value`; focus visibile = `outline-style != none`
  e `outline-width > 0` dopo Tab (non conta il solo cambio di colore).

---

## 5. Evidenze

- `work_next_11_mobile/evidence/audit_pro.json` (Pro: 11 scenari × 8 viewport + 3 `stale` = 91 misure),
  `audit_simple.json` (8 × 8 = 64), `audit_mare.json` (8 × 4 = 32); gli sha256 sono in
  `docs/MOBILE_UX_AUDIT.json` → `raw_evidence_sha256`.
- `work_next_11_mobile/evidence/static_scan.json`: conteggio statico di media query,
  `--touch-min`, safe-area, `:focus-visible`, `:hover`, `aria-*`, `role`, tag semantiche,
  `details`, `title` per le 3 pagine.
- `work_next_11_mobile/evidence/shots/*.png`: screenshot per pagina × viewport (home) e
  scenari chiave (help, intro, stale, prodotto, card/layer/search, tab Mare) — almeno uno
  per pagina e viewport.
- `docs/MOBILE_UX_AUDIT.json`: matrice completa (187 righe), dettagli 390×844 (Pro, Simple)
  e 360×640+390×844 (Mare) con i primi offender per touch/font/contrasto/overflow, landmark,
  mappa, guida, intro, stale, focus, a11y, prestazioni.

---

## 6. Test automatici collegati

| Test | Comando | Esito |
|---|---|---|
| Test dell'audit (schema, matrice, coerenza, finding, documenti, harness, versione) | `pytest scripts/tests/test_mobile_ux_audit.py -q --capture=sys` | esito in `work_next_11_mobile/REPORT.md` |
| Test strutturale esistente (presenza regole CSS) | `node scripts/tests/test_mobile_responsive.mjs` | **FAIL (2 errori)** su 1.3.2.27: `P4 .toolbar .tool-btn min-height 44` e `P4 .day-btn min-height 44`; in più asserisce `56dvh` (presente ma sovrascritto da `38dvh`) — drift documentato in `MOBILE_UX_AUDIT.md` §3 |
| `node --check` sul collector | `node --check scripts/quality/mobile_audit_collect.js` | OK |
| `py_compile` su harness e summary | `python -m py_compile scripts/quality/mobile_audit.py scripts/quality/mobile_audit_summary.py` | OK |
| Suite completa del repo | `pytest scripts/tests -q --ignore=scripts/tests/test_decide_cycle.py --capture=sys` | esito in `work_next_11_mobile/REPORT.md` |

---

## 7. Limiti dichiarati del test

- **Browser:** Edge headless/Chromium, non Safari/iOS; `is_mobile=false` (viewport CSS
  esatto) per non far espandere il layout viewport di Chrome headless quando un elemento
  sborda; `has_touch=true` per ≤ 768 px. Niente pinch/pan reale, niente VoiceOver/TalkBack,
  niente fps/jank.
- **Rete esterna bloccata:** tile S3/DPC, API Open-Meteo, EUMETSAT, RainViewer, unpkg sono
  bloccati/stubbati; `/simple/` usa Leaflet 1.9.4 locale (CSS con immagini incorporate, JS
  identico) senza `integrity`; lo scenario `search` mocka il geocoding. I 403 esterni non
  sono conteggiati come difetti dell'app; i pannelli che dipendono da API esterne sono
  misurati nella struttura, non nei contenuti.
- **Staleness congelata:** in tutti gli scenari tranne `stale`, i timestamp di
  `data/radar/latest.json`, `data/radar/nowcast.json`, `data/latest/metadata.json` sono
  riscritti a «fresh» (−10/−7/−5 min) per misure indipendenti dall'ora; nello scenario
  `stale` a −32 h 4 min.
- **Mare:** il numero di `dt` a 10 px e di contrasti falliti in `tab_mareggiate` dipende dal
  numero di episodi del dataset (16 nello snapshot).
- **Contrasto:** solo sfondi a tinta; niente gradiente/immagine/canvas mappa, niente
  simulazione daltonismo.
- **Tempi:** acquisizione con 3 browser in parallelo in questa sessione: `dclMs`/`loadMs`/
  `heapMB` sono indicativi, non un benchmark.
