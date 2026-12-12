# Release 1.3.1.9 (BUILD 247) — Pannello Criticità DPC compatto

Misura locale del 2026-12-12, viewport **1400 × 950** (Edge headless, CDP,
`getBoundingClientRect`). File attivo: `mri-light-1.3.1.9.html`
(**4.684.096 byte**, 0 CR, nessun BOM, sha256
`43b7c7629c90dafcc564d05c72c3abf47833e9f0d4154cf8873a3abae3e39a63`).

## Il difetto

Il pannello `div#hydro-panel.hydro-panel` era **sempre aperto** appena si
accendeva il layer «Criticità DPC». Mostrava:

> «**Criticità DPC — Dopodomani 14/12/2026 · 3 rischi separati** …
> Idrogeol. 187 0 0 0 · Idraulico 187 0 0 0 · Temporali 187 0 0 0 …»

Il 14/12 non è coperto dal bollettino (il DPC pubblica oggi e domani), quindi
quei numeri erano **zeri veri ma inutili** e la riga «non disponibile» era
sepolta sotto 460-490 px di legenda. L'utente: **«è ingombrante…»**.

## Misura dell'ingombro (prima)

| Cosa | Oggi 12/12 (dato presente) | Giorno non coperto (stato della schermata utente) |
| :--- | ---: | ---: |
| altezza | **463,9 px** | **491,2 px** |
| larghezza | **302 px** | 302 px |
| % altezza viewport | **48,83%** | 51,71% |
| % area schermo | **10,53%** | 11,15% |
| righe di testo (misurate) | **25** | 27 |
| elementi visibili | **91** | 91 |
| badge mini | **3** + 12 swatch | 3 + 12 |
| numeri di livello | **12** (la tabella 3×4) | 12 |
| bottoni | 0 | 0 |

Il pannello occupava **quasi metà dell'altezza** e un decimo dell'area dello
schermo. Il titolo andava su 2 righe; i 3 badge mini andavano su 2 righe.

## Cosa è cambiato (1.3.1.9)

| Intervento | Implementazione |
| :--- | :--- |
| **collassabile** | `#hydro-toggle` è un `<button>` con `aria-expanded` / `aria-controls`; `#hydro-body` ha `hidden` di default. **Chiuso di default.** |
| **riga singola** | «**Criticità DPC · 12/12 · 0 gialle**» (il giorno dipende dalla `.day-selector` globale; nessun anno). |
| **dettaglio nel popup/tendina** | I 3 rischi (Idrogeol., Idraulico, Temporali) compaiono **solo al click**, nella tendina dello stesso pannello, ancorata in basso: il bottone non scappa e il pannello ufficiale DPC resta lo stesso. |
| **i numeri «0 0 0 0»** | Rimossi. Nel dettaglio ogni rischio mostra solo i livelli presenti (`2 gialle`, `1 arancione`, `1 rossa`) oppure «**nessuna**» con il verde DPC. Zero non viene stampato. |
| **la data** | `shortDate()`: «12/12» (senza «Oggi/Domani/Dopodomani», senza anno). Il nome del giorno resta nel selettore globale. |
| **giorno non coperto** | La riga dice «**non disponibile**», non «0 gialle»: uno zero per un giorno senza bollettino sarebbe un'informazione falsa. |
| **switch «Criticità DPC»** | **Non toccato**: stessa posizione misurata **755,5 / 272 · 110 × 22 px** prima e dopo. |

## Misura dell'ingombro (dopo)

| Cosa | Prima 1.3.1.8 | Dopo 1.3.1.9 **chiuso** | Dopo 1.3.1.9 aperto al click |
| :--- | ---: | ---: | ---: |
| altezza | 463,9 px (491,2 senza dato) | **34,2 px** | 381,6 px |
| larghezza | 302 px | **302 px** | 302 px |
| % altezza viewport | 48,83% | **3,60%** | 40,17% |
| % area schermo | 10,53% | **0,78%** | 8,66% |
| righe di testo | 25 | **1** | 21 |
| elementi visibili | 91 | **7** | 46 |
| badge/numeri visibili | 3 badge + 12 swatch + 12 numeri | **0** | 0 numeri (3 celle «nessuna») |
| bottoni | 0 | 1 | 1 |

**Variazione a pannello chiuso: −429,7 px di altezza (−92,6%), da 48,83% a
3,60% dell'altezza, da 10,53% a 0,78% dell'area dello schermo.**
Il criterio richiesto (**≤ 60 px, 1 riga**) è rispettato: **34,2 px, 1 riga**.

### Riga compatta misurata

- Oggi 12/12 (dato presente, tutti zero): `Criticità DPC · 12/12 · 0 gialle`.
- Domani 13/12 (non coperto dal bollettino): `Criticità DPC · 13/12 · non disponibile`.
- **Dopodomani 14/12** (il caso esatto della schermata utente, misurato LIVE
  su Pages): `Criticità DPC · 14/12 · non disponibile`, **34,2 px, 1 riga**.
  Il DPC non pubblica il 14/12: uno zero sarebbe falso. Se il giorno fosse
  pubblicato con tutti i livelli a zero la riga sarebbe `14/12 · 0 gialle`.
- Con un giorno coperto e criticità presenti la stessa riga diventa, per
  esempio, `Criticità DPC · 12/12 · 2 gialle · 1 arancione` (ordine
  rosso → arancione → giallo, conteggio delle zone per livello massimo fra i
  3 rischi: stessa semantica del `dpc_map_class`, nessuna somma in un indice).

## Click reale (non `element.click()`)

`Input.dispatchMouseEvent` sul centro della riga (`268,5 / 804,9`), su 1.3.1.9:

| Passo | altezza pannello | `#hydro-body` | `aria-expanded` | centro mappa | zoom |
| :--- | ---: | :--- | :--- | :--- | ---: |
| chiuso prima | 34,2 px | hidden | false | 42.500000, 12.500000 | 6 |
| dopo 1° click | **381,6 px** | visibile | **true** | 42.500000, 12.500000 | 6 |
| dopo 2° click | **34,2 px** | hidden | false | 42.500000, 12.500000 | 6 |

- Il bottone resta **nella stessa posizione** (x 118,5 / y 788,8 / 300 × 32,2)
  in tutti e tre gli stati: la tendina cresce verso l'alto, il click non
  muove la mappa (`stopPropagation`) e non sposta il target.
- **0 eccezioni JS**.
- Evidenza: `click_test_1319.json`, `after_1319_click_aperto.png`,
  `after_1319_click_chiuso.png`.

## Il criterio

| | Prima | Dopo |
| :--- | :--- | :--- |
| altezza | 463,9 px (491,2 senza dato) | **34,2 px chiuso** |
| righe | 25 | **1** |
| ingombro | invasivo (48,8% dell'altezza) | **discreto (3,6%)** |
| informazione | tutta visibile | **al click** (pannello ufficiale accessibile con 1 click) |

## Non toccati

- zone DPC (**187**), badge di rischio, tooltip, 306 punti;
- switch «Criticità DPC» (stessa posizione, stesso `onchange`);
- layer, colori, pattern e popup delle zone;
- nowcast, mappe previsionali, radar, satellite.

## File cambiati

- `mri-light-1.3.1.9.html` (nuovo; rimosso `mri-light-1.3.1.8.html`);
- `VERSION` (BUILD=247, DATE=2026-12-12, APP_FILE=`mri-light-1.3.1.9.html`);
- `sw.js` (`CACHE_NAME = 'mri-1.3.1.9'`);
- `scripts/tests/test_hydro_panel_compact.mjs` (nuovo test di regressione, 21 check);
- `docs/evidence/hydro_panel_compact_20261212/` (questo report + screenshot + misure).

## Test eseguiti (misurati)

| Test | Esito |
| :--- | :--- |
| `node scripts/tests/test_hydro_panel_compact.mjs` | **PASS 21/21** |
| `pytest scripts/tests/test_html_js_syntax.py -q --capture=sys` | **1 passed** (tutti i blocchi `<script>` inline compilano) |
| `node scripts/tests/test_sw_cache_policy.mjs` | **PASS** (CACHE_NAME 1.3.1.9) |
| `node scripts/tests/test_fascia_slots.mjs` | **PASS** (APP_VERSION 1.3.1.9) |
| `node scripts/tests/test_number_format.mjs` | **PASS** |
| `node scripts/tests/test_risk_layer_override.mjs` | **PASS** |
| `node scripts/tests/test_risk_layer_product.mjs` | **PASS** |
| `py_compile` ricorsivo su `scripts/` | **354/354 OK, 0 errori** |
| `yaml.safe_load` sui 21 workflow | **21/21 OK** |
| VERSION: coda storica | **byte-identica** alla 1.3.1.8 (`base[4:] == new[14:]`) |

## Riproduzione

```powershell
# test di regressione del pannello
node scripts/tests/test_hydro_panel_compact.mjs
# sintassi di TUTTI i blocchi <script> inline
python -m pytest scripts/tests/test_html_js_syntax.py -q --capture=sys
# misura in browser (dalla cartella work_1319)
node tools/measure_panel.mjs http://127.0.0.1:8778/mri-light-1.3.1.9.html after_1319
node tools/verify_click_1319.mjs http://127.0.0.1:8778/mri-light-1.3.1.9.html after_1319_click
```

Evidenze locali: `work_1319/evidence/` (screenshot completi e crop,
`before_1318_measure.json`, `after_1319_measure.json`,
`click_test_1319.json`, composite `before_after_panel.png`).

## Verifica LIVE (Pages, 2026-12-12)

- Push: release commit **`abe91b8e549f3cb79b28ccfba24b7329be848920`**
  (2026-12-12T13:52:07Z), tree `35f429f1fee8f904b3ae092dcffd86130ac64c17`,
  **1006 blob**. Post-check **14/14** blob identici;
  `mri-light-1.3.1.8.html` assente.
- Pages: run **`48982137761`** (`workflow_dispatch`), `completed success`
  alle 13:53:34Z. `index.html` servito = **4.684.096 byte**, sha256
  **`43b7c7629c90dafcc564d05c72c3abf47833e9f0d4154cf8873a3abae3e39a63`**,
  0 CR → **MATCH** con il file locale. `sw.js` servito = **36.340 byte**,
  sha256 **`e9d3800d01d204c997f2f0349e52310ea48018ae3ffaeb719018bfb65ededf2e`**
  → **MATCH**.
- CDP live (Edge headless, viewport 1400 × 950, URL Pages):
  - APP_VERSION **1.3.1.9**; **187** path `hydro-zone`; switch
    `#switch-hydro` checked, **755,5 / 272 · 110 × 22 px** (invariato);
  - pannello chiuso **302 × 34,2 px**, **3,60%** dell'altezza, **0,78%**
    dell'area, **1 riga**, **7 elementi visibili**, **0** badge/numeri;
    riga `Criticità DPC · 12/12 · 0 gialle`;
  - click reale (`Input.dispatchMouseEvent`, 268,5 / 804,9) → **381,6 px**,
    `aria-expanded=true`, 3 celle rischio, 3 etichette «nessuna»;
  - secondo click → **34,2 px**, `aria-expanded=false`;
  - **Dopodomani 14/12 selezionato live**: riga
    `Criticità DPC · 14/12 · non disponibile`, **34,2 px, 1 riga** (il DPC
    non pubblica il 14/12: nessuno zero falso);
  - centro mappa **42.500000 / 12.500000**, zoom **6** invariati in tutti e
    3 gli stati; **0 eccezioni JS**.
- Screenshot live: `live_1319_closed_panel.png` (chiuso),
  `live_1319_open_panel.png` (aperto al click),
  `live_1319_dopodomani_panel.png` (caso esatto «14/12»); misure in
  `live_1319_click.json`.

