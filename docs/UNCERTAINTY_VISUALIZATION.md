# UNCERTAINTY_VISUALIZATION - Come rappresentare l'incertezza: mappe, ensemble, nowcasting, fattibilita', costi e rischi (Intervento 9, §9)

**Data:** 2026-12-30.
**Documento del disciplinare:** §9 (9.1 tipi A-G, 9.2 ensemble, 9.3 mappe, 9.4 previsioni
locali, 9.5 nowcasting).
**Compagno:** `docs/UNCERTAINTY_FRAMEWORK.md` (i 7 tipi, cosa e' misurato, regole);
`docs/UNCERTAINTY_AUDIT.json` (70.301 B, schema `meteorisk.uncertainty_audit/1`, sha256
`155eceeed18792cce1fd14b22bdd366cd178dcbb9be490467daa20fbd6709c60`).
**Snapshot:** `main` `1206598125f72be98d9ace47387030e0cb6cc810` (2026-12-30T03:01:18Z),
client **1.3.2.27** (BUILD 290), HTML 5.403.226 B / 57.025 righe.

Questo documento risponde a tre domande: **cosa si puo' rappresentare oggi con i dati
attuali**, **cosa non si puo'** (e perche'), **quale proposta concreta conviene** con
costi e rischi. Non modifica il client: e' un progetto motivato dalle misure dell'audit
(non un elenco di idee generiche).

---

## 1. Requisiti del disciplinare (§9.2-9.5) e dove siamo

| Requisito | Cosa chiede | Stato misurato oggi | Fattibile con i dati attuali? |
| :--- | :--- | :--- | :--- |
| §9.2 ensemble: membri, media, mediana, dispersione, percentili, intervalli, prob. calibrate | mostrare le statistiche dell'ensemble | nowcast: 20 membri, 5 soglie, p10/p50/p90 e spread nel JSON (aggregati), **non** mostrati nel client; puntuale: 7 modelli, 18 var, media/min/max/p25-p75, **no** mediana/p10/p90/spread | **si'** per le statistiche gia' calcolate (client-only per il puntuale, stats aggregate per il nowcast); **no** per probabilita' calibrate |
| §9.3 mappe: dispersione, differenza fra modelli, intervalli, aree di incertezza, copertura insufficiente | rappresentazioni cartografiche dedicate | copertura insufficiente: si' (`nowcast_coverage_mask.png` + tratteggio); probabilita' nowcast: 90 WebP; dispersione/intervalli/differenza su mappa: **assenti** | dispersione/intervalli nowcast: **si'** (il motore calcola p10/p50/p90/spread, oggi solo aggregati); mappe ensemble NWP: **no** senza pipeline; differenza modelli su griglia: **no** senza griglia comune |
| §9.3 colori: non confondere incertezza e intensita' | palette separate | **non** soddisfatto: palette probabilita' nowcast a 7 stop multihue; distanza RGB minima **27,22** dall'intensita' (3/7 stop < 60) e **20,25** dal rischio (3/7 stop < 60); affidabilita' dato invece distinta (108,04) | **si'** (cambio palette + rigenerazione WebP) |
| §9.4 previsioni locali: scenario centrale, variabilita' modelli, accordo, dispersione, evoluzione temporale | vista locale multi-modello | modulo Ensemble puntuale a punto (7 modelli, 18 var, fascia p25-p75); modello singolo prevalente nelle schede; accordo weathercode misurato (33,23% orario) ma non mostrato come accordo | **parzialmente**: il modulo ensemble c'e' (on-demand, non persistito); manca l'aggregazione multi-modello nella scheda punto |
| §9.5 nowcasting: posizione, velocita', evoluzione, intensita' | distinguere le quattro incertezze | posizione/velocita': perturbazione moto + cono (200->24 traiettorie, `probability_calibrated=false`); evoluzione: troncamento +90, ri-ancoraggio +30; intensita': occorrenza/intensita' + spread; etichette non separate | **si'** per etichettare e mostrare i campi esistenti; **parzialmente** per l'intensita' (nessuna mappa di spread) |

---

## 2. Inventario di cio' che esiste e si puo' gia' rappresentare

### 2.1 Nowcast probabilistico (il prodotto piu' maturo)

- **Dati vivi** (`data/radar/nowcast.json`): 18 lead (5..90), 5 soglie (0,5/2/5/10/20
  mm/h), **20 membri**, metodo `motion_perturbation+nonparametric_band_noise`, rumore di
  banda attivo (6 bande, guadagni misurati), `motion_inflation=1.5`,
  `deformation_fraction=0.0`, integrazione `single`; 90 WebP di probabilita' (5 per lead),
  tutti presenti; legenda 101 voci; smoothing immagine 1,5 px (dato JSON non smussato);
  per ogni lead `stats.spread_mean_mmh`, `stats.spread_max_mmh`, `stats.prob.*`,
  `stats.quantiles.p10/p50/p90`.
- **Cosa mostra il client**: toggle manuale "Frequenza ensemble (20 membri)" (default
  intensita'), 5 soglie, immagini a ogni lead, legenda 0-100%, dicitura "incertezza del
  moto, non probabilita' fisica calibrata" (15 occorrenze della frase nel file).
- **Fotografia live**: slot 2026-12-30T02:50Z, notte senza pioggia significativa:
  `spread_mean_mmh=0.0` su tutti i lead, `spread_max_mmh` massimo 0,1311 mm/h,
  `prob_0p5` massimo 0. I valori di spread non sono visibili nel client (0 occorrenze di
  `spread_mean_mmh`, `spread_max_mmh`, `quantiles`, `stats.prob`).

### 2.2 Ensemble puntuale Open-Meteo (client-side)

- 7 modelli, 18 variabili (14 dirette + 4 derivate), whitelist per modello (6..18
  variabili), 7 run operative deterministiche, endpoint ensemble pubblico, fetch
  **on-demand** (accordion chiuso, nessun payload salvato: 0 file `*ensemble*` in `data/`).
- Statistiche: media (serie API), min, max, p25, p75; fascia 25-75% disegnata; tooltip con
  media/min/max/fascia/run operativa; barre di superamento (soglia 0,1) **solo** per
  `snowfall`; **nessuna** mediana, p10, p90, spread numerico; **0** occorrenze di
  "calibrat" nel blocco ensemble.
- Il numero di membri e' rilevato dinamicamente da `<var>_memberNN` e dipende dalla
  risposta API: non e' persistito.

### 2.3 Tracking e cono

- `scripts/radar_engine/nwp_motion.py`: 200 traiettorie Monte Carlo -> **24 pubblicate**
  (`ensemble_members`), media, `ensemble_spread_km` (offset 60/120 min: std lungo,
  trasverso, p90 trasverso), 5 ipotesi, `probability_calibrated=false`.
- `forecast.py`: cono a 120 min, passi 30, semiasse minimo 6 km, base 15 km, crescita
  1 km/min, bande 0,50/0,75/0,90; `_PROBABILITY_NULL_REASON` dichiara che le bande
  vengono dagli errori radiali storici del tracker, non da osservazioni.
- Client: densita' di 24 traiettorie etichettata "non calibrata".

### 2.4 Affidabilita' del dato, QC, copertura

- `docs/DATA_RELIABILITY_STATUS.json`: 19 sorgenti, 5 livelli (3 OTTIMA / 7 BUONA /
  9 LIMITATA / 0 INSUFFICIENTE / 0 NON DISPONIBILE), componenti, motivazioni,
  limitazioni, palette dedicata (blu-viola-grigio, `green_used=false`,
  `risk_palette_distinct=true`).
- `docs/DATA_SOURCE_STATUS.json`: 265 controlli (240 PASS, 15 INFO, 9 WARN, 0 FAIL,
  1 N/A).
- Copertura radar: `domain_mask` 45,9% valido (690.646 / 1.504.776 px),
  `nowcast_coverage_mask.png`, legenda tratteggio "fuori copertura radar ... non e'
  sereno".
- **Non esposti nel client**: 0 occorrenze di `DATA_RELIABILITY`, `level_color`; `docs/`
  non viene copiato in `_site` da `deploy-pages.yml` (vengono copiati `data/*`, `client/`,
  `simple/`, `mare/`, icone, HTML, sw).

---

## 3. Cosa NON e' fattibile oggi (e perche')

1. **Probabilita' calibrate del nowcast.** Il payload dichiara "NON calibrata in
   produzione". I documenti archiviati coprono configurazioni diverse (motion 3,0 in
   `NOWCAST_ENSEMBLE_CONFERMA.md`, 1,5 in produzione; deformazione 0,6 vs 0,0; A/B del
   rumore su 2 casi). Senza una verifica prospettica della configurazione corrente
   (Brier/reliability/CRPS su run futuri archiviati) non si puo' mostrare "probabilita'
   calibrata". *Costo del prerequisito:* archivio previsioni+osservazioni prospettico
   (vedi `docs/NOWCAST_ARCHIVE_SPEC.md`); non e' un lavoro di visualizzazione.
2. **Mappe di dispersione/percentili da ensemble NWP.** Nessun payload ensemble e' nel
   repo: l'API ensemble e' interrogata dal browser per una localita' alla volta. Servono
   pre-aggregazione e storage lato server (proposta P6).
3. **Differenza fra modelli su mappa.** I 7 domini FM2 e i 2 modelli puntuali non
   condividono una griglia comune nel dato pubblicato (il confronto e' a punti o
   affiancato); una mappa di differenza richiede interpolazione su griglia comune e
   dichiarazione dell'unita' (cfr. `docs/MODEL_COMPARISON.md`).
4. **Intervalli temporali di arrivo e probabilita' spaziale per punto.** Richiedono una
   distribuzione per punto (ensemble o storico di errori per lead): oggi il dataset
   puntuale ha 2 modelli deterministici e nessuna verifica per lead. Bloccato da dati.
5. **Probabilita' di classificazione (weathercode, tipo di sistema, livello di rischio).**
   Manca una verita' di riferimento etichettata; l'accordo fra modelli (33,23% orario) e'
   accordo, non accuratezza. Bloccato da dati (stessa conclusione degli interventi 5-8).
6. **Percentili/spread del nowcast su mappa senza rigenerare le immagini.** Il JSON
   contiene solo aggregati per lead (`stats`), non i campi p10/p50/p90/spread: per una
   mappa servono nuovi WebP generati dal motore (che calcola gia' i campi).

---

## 4. Proposte concrete (con costi e rischi)

Le proposte sono ordinate per rapporto valore/costo. "Basso/medio/alto" e' una stima
qualitativa dichiarata; le ancore misurate sono citate quando esistono. Nessuna proposta
introduce probabilita' calibrate o inventate.

### P1 - Statistiche di incertezza del nowcast nel pannello, senza nuove immagini (basso costo)

- **Cosa:** nel pannello nowcast (accanto alla legenda probabilita') mostrare per il lead
  corrente i valori gia' presenti in `ensemble.leads[L].stats`: `spread_mean_mmh`,
  `spread_max_mmh`, `quantiles.p10/p50/p90` (max/mean) e `prob_0p5.max`; aggiungere una
  riga "Dispersione fra i 20 membri: ... (non e' una probabilita' calibrata)".
- **File:** `mri-light-1.3.2.27.html` (o versione successiva), funzione `ncProbDraw`
  (~L14199) e blocco legenda (`#nc-prob-legend-note`, L3681-3733); test `.mjs` sul JSON
  mutabile (valori presenti/assenti, `null_reason`).
- **Costo:** basso - solo client; nessun nuovo dato; nessun cambio di payload.
- **Rischio:** basso - attenzione a non far sembrare i numeri "probabilita'"; usare
  unita' mm/h e etichetta "dispersione (spread) fra membri".
- **Fattibilita':** immediata con i dati attuali.

### P2 - Palette dedicata all'incertezza e rigenerazione delle 90 immagini (costo medio)

- **Cosa:** sostituire `PROB_PALETTE` (oggi 7 stop multihue, L147) con una palette
  sequenziale **non sovrapposta** a intensita' e rischio (proposta: rampa neutra
  desaturata, es. bianco -> grigio-blu -> ardesia, con alpha crescente e, per
  l'accessibilita', contorni/tratteggio dove utile). La legenda 0-100% resta numerica.
  Le 90 immagini di probabilita' vanno rigenerate al run successivo (nome file invariato:
  nessun cambio di client per i nomi).
- **File:** `scripts/radar_engine/nowcast_ensemble.py` (`PROB_PALETTE`, L147;
  `_prob_lut`/`probability_rgba`), test Python del modulo; verifica automatica delle
  distanze RGB minime (>= 60) da legenda intensita' (`nowcast.json -> legend`) e da
  `RISK_BAND_COLORS`; `docs`.
- **Costo:** medio - rigenerazione 90 WebP (gia' prodotte in ogni run; il payload live
  riporta `cost_seconds.total = 1281.906` s per l'ensemble, valore del motore non
  ri-temporizzato qui) + test; nessun nuovo storage (le immagini sostituiscono le
  esistenti).
- **Rischio:** medio - impatto visivo su una vista pubblica; mitigare con A/B visivo su
  un caso reale e confronto affiancato prima/dopo; la palette deve restare leggibile
  anche su sfondo radar scuro.

### P3 - Ensemble puntuale: mediana, p10/p90, spread numerico e disclaimer (basso costo)

- **Cosa:** in `ensStatsFrom` (L46292) aggiungere mediana, p10, p90 e deviazione standard
  fra i membri (calcolati lato client dagli stessi `members` gia' scaricati); mostrarli
  nel tooltip (L47009-47060) e nella legenda (L46570-46592). Aggiungere al grafico
  `bars` (solo `snowfall`) la dicitura "frequenza fra i membri (non probabilita'
  calibrata)". Nessun cambio API.
- **File:** HTML (blocco ensemble L45679-47095); test `.mjs` del modulo ensemble.
- **Costo:** basso - nessun dato nuovo, nessuna chiamata in piu'.
- **Rischio:** basso - i valori dipendono dai membri restituiti dall'API (numero
  dinamico): gestire `members.length === 0` e `null`; non mostrare stime se mancano
  membri.

### P4 - Incertezza del cono di tracking: etichette per posizione/velocita'/evoluzione/intensita' (basso costo)

- **Cosa:** nel pannello Struttura convettiva, affiancare allo spread/`ensemble_members`
  gia' pubblicati quattro righe esplicite (§9.5): posizione (fascio 24 traiettorie,
  `ensemble_spread_km` a 60/120 min), velocita' (coerenza moto / `motion_confidence`),
  evoluzione (decadimento/troncamento, nessuna previsione oltre l'orizzonte), intensita'
  (tendenza del track + limiti). Dichiarare `probability_calibrated=false`.
- **File:** HTML (sezione `sc*`), payload gia' disponibile (nessuna modifica al motore);
  test `.mjs` dedicati.
- **Costo:** basso - solo client.
- **Rischio:** basso - evitare di presentare il fascio come "probabilita'"; l'etichetta
  "densita' di 24 traiettorie simulate - non calibrata" esiste e va mantenuta.

### P5 - Affidabilita' del dato nel pannello Fonti (costo basso-medio)

- **Cosa:** pubblicare il riassunto di `docs/DATA_RELIABILITY_STATUS.json` (105.488 B;
  bastano `summary` + `sources[].level/reasons/limitations/last_update`) come file in
  `data/latest/` (o via raw GitHub) e mostrarlo in Fonti con i 5 livelli e la palette
  dedicata (blu-viola-grigio, mai verde).
- **File:** workflow che genera `DATA_RELIABILITY_STATUS.json` (`.github/workflows/data-quality.yml`)
  + copia del riassunto in `data/`; HTML pannello Fonti; test `.mjs`.
- **Costo:** basso-medio - un file in piu' (~100 KB) e una modifica di workflow; nessuna
  nuova misura (i livelli esistono gia').
- **Rischio:** basso - la palette e' gia' separata; non riusare i colori del rischio;
  il pannello deve mostrare anche i motivi e i limiti, non solo il colore.

### P6 - Mappe di dispersione/percentili da ensemble NWP (costo alto; pilota)

- **Cosa (pilota):** pre-aggregare lato server, per **1-2 variabili** (es. temperatura
  2 m, precipitazione oraria) e pochi lead, un ensemble pubblico (Open-Meteo ensemble
  API o `data_spatial` se espone membri), calcolare media, mediana, p10, p50, p90, spread
  e (solo come frequenza fra membri, non calibrata) la frazione sopra soglia; pubblicare
  WebP in `data/radar/` o `data/latest/` con legenda dedicata e palette di P2.
- **File:** nuovo script in `scripts/forecast_v2/` o `scripts/`, workflow dedicato,
  client (nuovo layer);
- **Costo:** alto - download/archiviazione di N membri x lead x griglia, calcolo,
  storage WebP, run periodico; una stima numerica richiede una misura sul pilota (non
  inventata qui). Il modulo ensemble puntuale lato browser non e' riutilizzabile come
  sorgente server senza una raccolta dedicata.
- **Rischio:** alto - limiti dell'API (rate/timeout), peso del repository/Pages (il
  deploy copia `data/latest` e `data/radar`: attenzione ai limiti di `_site`), rischio
  di presentare la frequenza come probabilita' calibrata. Mitigazione: pilota su una
  variabile, una regione, 3 lead; etichette obbligatorie e palette dedicata; niente
  numeri finche' il campione non c'e'.

### P7 - Tempo di arrivo e incertezza spaziale per punto (bloccato)

- **Cosa:** intervalli p10-p90 sull'ora di un evento e semiasse di posizione per punto.
- **Prerequisito:** una distribuzione per punto (ensemble puntuale persistito o storico
  di errori per lead verificato). Oggi il dataset ha 2 modelli deterministici e nessuna
  verifica per lead del puntuale.
- **Costo/rischio:** non stimabili senza il dato; **stato: BLOCCATO DA DATI MANCANTI**.

### P8 - Accordo fra modelli mostrato come accordo (costo basso)

- **Cosa:** nel pannello di confronto, mostrare l'accordo/disaccordo misurato
  (weathercode: 33,23% orario su 22.032 coppie, 20,15% giornaliero su 918) come
  "accordo fra modelli", non come affidabilita'; per le variabili numeriche usare le
  statistiche di differenza gia' in `docs/MODEL_COMPARISON.json` con unita' dichiarate.
- **File:** HTML confronto modelli; nessun nuovo dato.
- **Costo:** basso.
- **Rischio:** basso - il rischio e' semantico (§9.4: l'accordo non e' affidabilita'):
  va scritto nella legenda.

---

## 5. Matrice di fattibilita' (dati attuali)

| Rappresentazione | Dati necessari | Disponibili oggi? | Fattibile ora? | Proposta |
| :--- | :--- | :--- | :--- | :--- |
| Frequenza ensemble nowcast (5 soglie x 18 lead) | 90 WebP + legenda + stats | **si'** (90/90 file) | gia' fatto | P2 (palette) + P1 (stats) |
| Spread/p10-p90 nowcast **come statistiche** | `ensemble.leads[L].stats` | **si'** (aggregati) | **si'** | P1 |
| Spread/p10-p90 nowcast **su mappa** | campi grigliati p10/p50/p90/spread | parziale: il motore li calcola, il JSON pubblica solo aggregati; mancano WebP | dopo generazione immagini | P1 estensione / P6 no |
| Statistiche complete ensemble puntuale | `members` dal fetch API | **si'** (on-demand) | **si'** (client) | P3 |
| Dispersione/percentili NWP su griglia | griglia ensemble pre-aggregata | **no** (0 payload) | **no** | P6 (pilota) |
| Differenza fra modelli su mappa | due modelli su griglia comune | **no** (griglie diverse; confronto a punti) | **no** | dopo P6 / interpolazione dichiarata |
| Mappa aree a copertura insufficiente | `domain_mask` / maschera | **si'** (gia' tratteggio) | **si'** (gia' fatto) | estendere a tutte le mappe |
| Incertezza cono tracking (posizione/velocita') | `ensemble_members`, `ensemble_spread_km`, `probability_calibrated=false` | **si'** | **si'** (client) | P4 |
| Incertezza evoluzione/intensita' nowcast | troncamento, ri-ancoraggio, occ/intensita', spread | **si'** | **si'** (etichette) | P1/P4 |
| Affidabilita' del dato per sorgente | `DATA_RELIABILITY_STATUS.json` | **si'** nel repo, **no** su Pages | si' dopo copia in `data/` | P5 |
| Probabilita' calibrate nowcast/NWP | verifica prospettica (Brier/reliability/CRPS) | **no** (solo archivio su configurazioni diverse) | **no** | prerequisito archivio prospettico |
| Intervalli temporali/spaziali per punto | ensemble puntuale persistito o storico errori | **no** | **no** | P7 (bloccato) |
| Probabilita' di classe (weathercode/tipo/rischio) | etichette verificate (matrice di confusione) | **no** | **no** | dopo ground truth |

---

## 6. Costi e rischi di sintesi

| Voce | Costo | Rischio | Mitigazione |
| :--- | :--- | :--- | :--- |
| P1 stats nowcast nel pannello | basso (client) | basso (lettura errata come prob.) | etichetta "dispersione fra 20 membri, non probabilita' calibrata"; unita' mm/h |
| P2 palette incertezza + 90 WebP | medio (rigenerazione immagini al run) | medio (impatto visivo) | test automatico distanza RGB >= 60 da intensita' e rischio; A/B su caso reale; legenda numerica invariata |
| P3 statistiche ensemble puntuale | basso (client) | basso (API senza membri) | gestione `members.length==0`/null; nessuna stima se mancano membri |
| P4 etichette cono | basso (client) | basso (semantica) | mantenere "non calibrata"; `probability_calibrated=false` |
| P5 affidabilita' dato in Fonti | basso-medio (file + workflow + client) | basso | palette dedicata; mostrare motivi/limiti; `docs/` non e' servito da Pages |
| P6 pilota ensemble su griglia | alto (download/storage/calcolo/WebP) | alto (API, peso repo, semantica) | pilota 1 variabile/3 lead; etichette; non chiamarla probabilita' calibrata; misurare il costo prima di estendere |
| P7 intervalli temporali/spaziali punto | non stimabile | bloccato | richiede dati (storico per lead) |
| P8 accordo modelli | basso (client) | basso (semantica) | dizione "accordo fra modelli", mai "affidabilita'" |

Ancore misurate utili per stimare P2/P6: il payload `nowcast.json` pesa 140.647 B (la
fotografia analizzata), le 90 immagini di probabilita' esistono gia' in `data/radar/`
(estensione attuale: 90 file `nowcast_prob*.webp`), l'ensemble del nowcast riporta
`cost_seconds.total = 1281.906` s (valore del motore, non ri-temporizzato qui), il
dataset puntuale pesa 11.873.674 B (306 punti x 2 modelli x 72 h). Il deploy Pages copia
`data/latest`, `data/radar`, `data/geography`, `data/climate`, `data/stations`,
`data/hydro`, `data/phenomena`, `data/mare`, `satellite`, `client/`, `simple/`, `mare/`
e non `docs/`: un nuovo JSON da mostrare va messo in `data/` o letto via raw.

---

## 7. Ordine consigliato e criteri di accettazione

1. **P2 (palette)** + test di distanza: e' l'unico requisito §9.3 oggi **violato** con
   numeri (27,22 e 20,25). Criterio: nessuna coppia di colori della palette incertezza a
   distanza < 60 da legenda intensita' e da `RISK_BAND_COLORS`; legenda numerica e
   dicitura non calibrata invariate; 90/90 WebP rigenerate.
2. **P1, P3, P4** (etichette e statistiche con dati gia' presenti, solo client): valore
   alto, rischio basso. Criterio: nessun numero inventato; `null` -> "n.d."; diciture
   obbligatorie verificate da test; nessuna regressione sulle viste esistenti.
3. **P5** (affidabilita' dato nel client): chiude il §5.4 lato interfaccia. Criterio:
   riavere i 5 livelli con motivazione e limiti, palette blu-viola-grigio.
4. **P8** (accordo come accordo): chiude il §9.4.
5. **P6** (ensemble su griglia, pilota): solo dopo P2 e con una misura di costo reale;
   criterio: 1 variabile, 3 lead, palette dedicata, etichette non calibrate, costo
   misurato prima di estendere.
6. **P7 e probabilita' calibrate:** restano **bloccati da dati mancanti** finche' non
   esiste un archivio prospettico (per il nowcast: `NOWCAST_ARCHIVE_SPEC.md`; per il
   puntuale: storico previsioni/osservazioni per lead).

---

## 8. Stato di validazione (sintesi §14)

| Ambito | Stato |
| :--- | :--- |
| Analisi di fattibilita' con dati attuali (questo documento + audit) | **COMPLETATO E VERIFICATO** |
| Proposte P1/P3/P4/P8 (solo client, dati esistenti) | **NON IMPLEMENTATO** (progettato) |
| Proposta P2 (palette dedicata + 90 WebP) | **NON IMPLEMENTATO** (progettato; violazione misurata) |
| Proposta P5 (affidabilita' dato nel client) | **NON IMPLEMENTATO** |
| Proposta P6 (ensemble NWP su griglia, pilota) | **NON IMPLEMENTATO** |
| Proposta P7 (intervalli temporali/spaziali per punto) | **BLOCCATO DA DATI MANCANTI** |
| Probabilita' calibrate (nowcast o puntuale) | **BLOCCATO DA DATI MANCANTI** |
| Visualizzazione incertezza nel client: stato attuale (nowcast frequenza, legenda, reliability, copertura) | **PARZIALMENTE IMPLEMENTATO** |

Limiti: le proposte non sono state applicate (vincolo dell'intervento: HTML, VERSION,
sw.js non modificati); i costi di P2/P6 sono qualitativi con le sole ancore misurate
citate; nessuna modifica ai workflow o al motore.

Riproduzione delle misure: `python -m scripts.quality.uncertainty_audit --out
docs/UNCERTAINTY_AUDIT.json`; dettaglio completo in `docs/UNCERTAINTY_FRAMEWORK.md`.
---

## Aggiornamento 2026-12-30 — stato dopo le release 1.3.2.28–1.3.2.33

> Il documento soprastante fotografa lo stato al **2026-12-30T05:28Z (client 1.3.2.27)**. Questo aggiornamento porta lo stato al client **1.3.2.33 (BUILD 296, `main` `9bbbe294434bf7c5653a3b05f59b80a0ad9c3`)**, senza riscrivere le sezioni storiche. Fonti: `docs/UNCERTAINTY_AUDIT.json` rigenerato (app 1.3.2.33), verifica live del 2026-12-30T12:07Z (`work_master_fase1/evidence/live_probe.json`), NOTE di `VERSION` 1.3.2.28–1.3.2.33.

### Cosa è stato implementato (proposte P*/gap U* del disciplinare)

| Proposta / gap del documento | Stato al 2026-12-30 | Evidenza misurata |
| :--- | :--- | :--- |
| **P5 / G1** Affidabilità del dato nel client | **IMPLEMENTATO** (1.3.2.28) | `scripts/deploy/build_pages_site.sh` copia `docs/DATA_RELIABILITY_STATUS.json` in `_site/data/latest/data_reliability.json`; live **HTTP 200**, 105.926 B, sha256 `0ec82bcb…`; il client (`DATA_REL_URL`, `dataRelBuildHtml`, caricamento lazy all'apertura di Fonti) mostra i 19 sorgenti per livello (5 livelli blu→viola→grigio, mai verde), motivi, età, fonte, limiti, `evaluated_at`, avviso se la fotografia è più vecchia di 6 h. |
| **P2 / G7** Palette dedicata all'incertezza | **IMPLEMENTATO lato palette** (1.3.2.29) | `scripts/radar_engine/nowcast_ensemble.py`: `PROB_PALETTE` sequenziale viola chiaro→scuro a 5 stop (nessun verde); distanze minime RGB misurate **70,43** vs legenda intensità e **85,01** vs palette rischio (soglia ≥60 soddisfatta, 0/5 stop <60). Il documento di audit rigenerato classifica U3 ancora «PARZIALMENTE IMPLEMENTATO» per il criterio multihue, ma le distanze misurate ora rispettano il requisito §9.3. |
| **P1/G7** Spread e percentili del nowcast nel pannello | **PARZIALMENTE IMPLEMENTATO** (1.3.2.29) | Il client legge `stats.spread_mean_mmh`/`stats.spread_max_mmh` e `stats.quantiles.p10/p50/p90` (max sul dominio) e li mostra con la nota «Non è una probabilità calibrata» (`ncProbStatsHtml`); **restano non pubblicati** i WebP dedicati p10/p50/p90/spread (i 90 WebP restano di sola probabilità). |
| **G7** Ensemble puntuale: mediana/p10/p90/spread | **PARZIALMENTE IMPLEMENTATO** (1.3.2.29) | Il client calcola e mostra mediana, p10/p90 e spread (dev. std) dai membri; barre di superamento solo per `snowfall`; nessuno storico dei payload ensemble (0 snapshot). |
| **G7/P8** Accordo fra modelli come accordo | **IMPLEMENTATO** (1.3.2.29) | `docs/MODEL_COMPARISON.json` pubblicato su Pages in `data/latest/model_comparison.json` (live HTTP 200, 176.886 B, sha256 `161272b8…`) e mostrato come «accordo», non come affidabilità. |
| **G3/G4** Contratto `data_status` + fallback | **IMPLEMENTATO** (1.3.2.29–1.3.2.30) | `scripts/quality/status_contract.py` usato dai produttori; `data_status`+`fallback` in radar/nowcast/punti/satellite/mare/teleconnessioni (non ancora in tutti i payload). |
| **G5/G6/G8** Tracking 5 classi, heartbeat, Pericolo/Rischio | **IMPLEMENTATO** (1.3.2.29) | `quality_class` in tracks/storm_tracks/strutture; `data/phenomena/heartbeat.json` live HTTP 200; «Pericolo/Rischio» e `driverPhenomenon` in UI. |
| **G2/G9** Soglie stallo unificate, `evaluated_at` | **IMPLEMENTATO** (1.3.2.28) | Soglia radar unica 45 min chip/banner + meteo nel banner; avviso fotografia vecchia >6 h. |
| **G10** Mobile/accessibilità | **IMPLEMENTATO** (1.3.2.28–1.3.2.31) | Fix overflow/touch/contrasto, barra inferiore + bottom sheet, header compatto, legenda a foglio, tooltip touch; regole P1 confinate a ≤767 px in 1.3.2.31. |
| Polling staleness nowcast/radar | **IMPLEMENTATO** (1.3.2.33) | `MRIStale` rilegge ogni 5 min `nowcast.json`/`latest.json`/`metadata.json` con `cache:'no-store'`; soglia nowcast da `generated_at`. |

### Cosa resta aperto (stato misurato in `docs/UNCERTAINTY_AUDIT.json`, app 1.3.2.33)

- **U1 — ensemble NWP su griglia / mappa di incertezza: NON IMPLEMENTATO** (nessun payload ensemble nel repo; modulo solo puntuale).
- **U6 — spread/percentili su mappa: NON IMPLEMENTATO** (mostrati nel pannello, non come WebP dedicati).
- **U8 — intervalli temporali/spaziali quantitativi: NON IMPLEMENTATO** (nessun intervallo di arrivo/spaziale).
- **U4 — ensemble puntuale: statistiche complete ma payload non archiviati** (PARZIALMENTE IMPLEMENTATO).
- **U5/U9 — probabilità nowcast e classificazione: IMPLEMENTATO MA NON VALIDATO** (calibrazione prospettica bloccata da dati; `probability_calibrated=false`).
- **U7 — `docs/NOWCAST_RELIABILITY.md` ancora disallineato** dal JSON (CSI +30: 0,5522 nel JSON vs 0,518 nel doc storico); lead +90 non misurato dalla verifica operativa.
- **P6/P7** (ensemble su griglia, probabilità calibrate, intervalli) restano **BLOCCATI DA DATI MANCANTI**.
- Nota di coerenza: nel JSON di audit rigenerato U10 risulta ancora «PARZIALMENTE IMPLEMENTATO» perché il controllo conta token statici (`DATA_RELIABILITY` 5 occorrenze, `level_color` 0) mentre l'implementazione 1.3.2.28 usa nomi diversi (`DATA_REL_URL`, `DATA_REL_LEVELS`): la funzionalità è presente e verificata nel codice e live (P5/G1 sopra).
