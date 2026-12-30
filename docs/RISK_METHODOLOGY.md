# RISK_METHODOLOGY.md — Metodologia del rischio per fenomeno (Intervento 6, §6)

**Disciplinare:** «MeteoRisk Italia Next — Disciplinare tecnico-scientifico degli
interventi prioritari», §0, §6 (6.1–6.4), §13, §14–§16.
**Compagni:** `RISK_ENGINE.md` (architettura, funzioni, tabella unica soglie,
misure di dettaglio), `RISK_METHODOLOGY.json` (tutte le misure in formato
macchina-leggibile, schema `meteorisk.risk_methodology/1`).
**Snapshot:** `main` `5cf64732457df3da89ddba4175a804e22ee4daa5`; client
**1.3.2.27** (BUILD 290); dati live 2026-12-30T00:25:38Z (306 punti, 107
province, 2 modelli, 3 giorni). HTML non modificato da questo intervento.

---

## 1. La distinzione concettuale (§6.3)

Il disciplinare impone di distinguere quattro concetti:

| Concetto | Definizione (§6.3) | Cosa misura MeteoRisk Light oggi |
| :--- | :--- | :--- |
| **PERICOLO** | Intensità e probabilità del fenomeno meteorologico | **Sì**: livello ordinale L0–L4 per 13 pericoli pubblici (+3 di Sviluppo), da soglie dichiarate su variabili previste dal modello. Non è una probabilità calibrata: nessun campo di probabilità è prodotto. |
| **ESPOSIZIONE** | Presenza di persone, infrastrutture e beni | **No**: nessun dataset di popolazione, edifici, infrastrutture, beni nel repository (0 file). |
| **VULNERABILITÀ** | Propensione a subire danni | **No**: nessun indicatore di vulnerabilità (età, materiali, pendenza, stato, capacità). |
| **RISCHIO** | Conseguenze potenziali dall'interazione pericolo × esposizione × vulnerabilità | **No**: non viene calcolato un rischio socioeconomico. La parola «Rischio complessivo» nell'app indica la **sintesi dei livelli di pericolo** (massimo, non somma), non il rischio finale. |

**Dichiarazione esplicita.** MeteoRisk Light produce un **pericolo
meteorologico** / **indicatore di criticità meteorologica** / **potenziale di
fenomeno intenso**; **non** produce un rischio socioeconomico completo e non
dichiara di farlo. Il client lo scrive già in due punti della scheda Fonti
(misurato: 1 occorrenza ciascuno):
- «Questo colore è il livello più alto tra i pericoli. Non è una stima di
  impatto o di rischio. Esposizione, vulnerabilità ed effetti combinati non
  sono inclusi.» (riga 4161);
- «Le valutazioni di rischio generate dall'app sono algoritmiche e
  sperimentali…» (2 occorrenze di «algoritmiche e sperimentali»).

**Limite della terminologia attuale.** L'interfaccia usa «Rischio complessivo»
per la sintesi dei pericoli e chiama «Rischio pioggia», «Rischio temporali», …
le mappe dei pericoli (titolo leggenda: `'Rischio ' + label`), mentre il
selettore usa l'optgroup «Pericoli» e la legenda del pericolo dice «Mappa del
pericolo selezionato». Le parole «ESPOSIZIONE», «VULNERABILITÀ», «FENOMENO
DOMINANTE» (maiuscole) e «PERICOLO / ESPOSIZIONE / VULNERABILITÀ / RISCHIO»
come sezione dedicata non esistono (0 occorrenze; cfr. `RISK_ENGINE.md` §8.3).

---

## 2. Metodologia del pericolo

### 2.1 Livelli e significato

- Scala ordinale L0–L4: L0 nessuno, L1 Attenzione (solo badge/lista, non colora
  il complessivo), L2 Moderato, L3 Forte, L4 Estremo; L5 Mesociclone solo con
  «Sviluppo» attivo e solo per la convezione organizzata.
- Le soglie sono **scelte ingegneristiche dichiarate** (`SCELTA INGEGNERISTICA`
  nel sorgente, 32 occorrenze) ispirate a riferimenti (riferimento ER 24 h,
  WMO per la nebbia <1000 m, letteratura convettiva citata nel file); **non
  sono calibrate sull'Italia** e non esiste validazione statistica (vedi §8).
- Nessuna probabilità è attribuita a nessun livello: i campi sono livelli
  ordinali; l'unica «probabilità» del dataset è `precipitation_probability`
  del modello (usata solo come soglia/innesco per la pioggia informativa).
- «Rischio complessivo» = **massimo** dei livelli di pericolo ≥2 (non somma);
  L1 solo badge/lista. Misura: su 1.836 casi punto-giorno-modello il
  complessivo coincide con il massimo dei livelli ≥2 delle mappe per pericolo
  (grandine esclusa, fuori dal complessivo) in **1.836/1.836** casi.

### 2.2 Come si forma ogni livello (sintesi; dettaglio in `RISK_ENGINE.md` §4)

| Fenomeno | Variabili | Regola in una riga | Soglie (L1→L4) |
| :--- | :--- | :--- | :--- |
| Pioggia | `precipitation` oraria, `daily.precipitation_sum`, max scorrevole 12 h | max fra cumulata 24 h (o 1 h in vista oraria) e 12 h | 24 h >20/50/90/130 mm · 12 h >20/45/80/110 mm · 1 h >10/25/40/50 mm/h |
| Vento/raffiche | `windgusts_10m` (fallback `windspeed_10m`) | raffica max del giorno (o dell'ora) | >40/60/80/100 km/h uniformi |
| Temporali | `weathercode`, CAPE, WMS, SRH, SCP, indici K/TT/SWEAT/PWAT/θe/lapse | codice 95–99 → L2; organizzato → L3; «possibili» L2 con regola indici sperimentale | L2/L3 come §3 `RISK_ENGINE`; cap pubblico 3 |
| Grandine | `hailMetrics.category`, gate convettivo | categoria da CAPE/SHIP/WMAXSHEAR/codice; **fuori dal complessivo** | medium-large 2, large 3, very-large 4, altrimenti 1 |
| Neve | SWE, T oraria, quota | SWE 24 h con T≤0 per fascia altimetrica | 2/5/15/30 · 5/15/30/50 · 10/30/50/70 cm |
| Neve possibile | T, precipitazione, snow_fraction, quota | euristica non validata, solo badge | nessun livello cm |
| Gelicidio | precipitazione liquida, T oraria | mm/h con T≤0 nella stessa ora | 0,1/0,5/2/5 mm/h |
| Ghiaccio su strada | precipitazione liquida accumulata con T≤0 | mm/24 h | 0,2/1/5/10 mm |
| Disgelo-rigelo | Tmax, Tmin, neve al suolo, serie oraria | ore di rigelo dopo il picco | 2/6/12/18 h |
| Gelo | Tmin e Tmed per fascia altimetrica | Tmin di fascia OR Tmed ER | 0/−8/−12/−20 °C (≤800 m) · −5/−12/−20/−25 °C (>800 m); Tmed <0/−3/−8 e <−3/−8/−10 |
| Caldo | Tmax del punto più basso della provincia | soglie + persistenza 2 giorni | 35/38/39/40 °C; persistenza 37/38/39 °C |
| Nebbia | `visibility` (fallback codice 45/48) | soglie WMO | <1000/500/50/20 m |
| Convezione organizzata (Sviluppo) | CAPE, shear, SRH, SCP, WMS, RH | potenziale/evento; L5 mesociclone solo Sviluppo | WMS≥800 o SRH≥80+CAPE≥150 o SCP≥1; L5 con gate meso |

---

## 3. Separazione per fenomeno (§6.1) — audit

Richiesti 9 prodotti indipendenti: Pioggia, Pioggia intensa, Vento, Raffiche,
Temporali, Grandine, Neve, Caldo, Freddo.

| Richiesto | Presente | Mappa / metrica | Esito |
| :--- | :--- | :--- | :--- |
| Pioggia | sì | `risk_rain` «Pioggia» | indipendente (badge, fill, mappa) |
| Pioggia intensa | **no** | — | accorpata a Pioggia: le soglie 1 h (10/25/40/50 mm/h) esistono ma solo in vista oraria, al posto delle 24 h; in vista giornaliera si usano 24 h + 12 h. Nessuna mappa separata né livello contemporaneo |
| Vento | **no** | `risk_wind` «Vento e raffiche» | accorpata: il livello usa le raffiche |
| Raffiche | **no** | `risk_wind` | accorpata: il vento medio (media 10 m) non genera livello (probe `wind_mean_only_90` → nessun pericolo); la metrica «Vento» (Meteo) mostra anch'essa le raffiche |
| Temporali | sì | `risk_thunderstorm` (+ `risk_supercell` solo Sviluppo) | indipendente; «temporali possibili» L2 da indici convettivi sperimentali (non validati) |
| Grandine | sì, ma esclusa dal complessivo | `risk_hail` «Grandine» | mappa e badge dedicati; **fuori da fill e Rischio complessivo** dal 1.3.2.24 (misurato: 34 badge L1 nel campione, 0 L2+; probe L2/L4 → complessivo 0) |
| Neve | sì | `risk_snow` «Neve (accumulo)» | indipendente; `snow_possible` solo badge, escluso da mappa `risk_snow` e da fill (28 casi live, 9 senza altre componenti) |
| Caldo | sì | `risk_heat` «Caldo» | indipendente |
| Freddo | sì | `risk_cold` «Gelo (temperature minime)» | indipendente; fonde `cold` e `extreme_cold` |

Sintesi: **6/9 indipendenti**; 3/9 accorpati (Pioggia intensa → Pioggia; Vento
e Raffiche → una mappa); Grandine è mappa dedicata ma fuori dal complessivo.
In più ci sono 4 mappe non richieste (gelicidio, ghiaccio su strada,
disgelo-rigelo, nebbia), 1 di Sviluppo (convezione organizzata), la metrica
«Rischio Termico» (Heat Index/Humidex/Wind Chill, sotto «Meteo») e le 5
metriche meteo classiche.

---

## 4. Rischio complessivo e fenomeno dominante (§6.2)

### 4.1 Algoritmo (misurato sul sorgente, non riscritto)

1. per ogni modello e ogni punto: `computeRisksForAgg(agg)` → lista dei pericoli
   con livello;
2. `zoneRiskComponents(agg)` → componenti di fill: livello ≥2, non informative,
   senza `vorticosi`/`snow_possible`/`hail`/`supercell` (Sviluppo OFF); pioggia
   e raffiche sono riassunte nella componente unica `risk` (R2);
3. multi-punto: per ogni id vince il livello più alto fra i punti (a pari
   livello il valore più severo) → **punto peggiore per singolo pericolo**;
4. dual model: ogni modello calcola le sue componenti, poi massimo per id
   (nessun campo mescolato);
5. ordinamento `zoneRiskCompare`: livello decrescente → rank (evento > ordinario
   > potenziale) → `RISK_IMPORTANCE`;
6. la prima componente è il **fenomeno dominante** (`driverId`, `driverLabel`);
   il suo livello è il **livello complessivo**; le altre sono «Altri rischi»;
   `riskDriverLine` aggiunge la nota «Effetti combinati non quantificati» se
   almeno due componenti sono ≥2.

### 4.2 Cosa dice l'interfaccia

- Badge riepilogo: `<Livello> · <driverLabel>` (es. «Forte · raffiche oltre
  80 km/h»), con il colore del livello.
- Nota: «Colore = rischio più alto fra TUTTI i pericoli previsti (livello =
  massimo dei livelli): Colore dovuto a: <label> (livello N). Altri rischi:
  …».
- Tooltip provincia: driver + dischi dei rischi attivi.
- Non esiste la forma «RISCHIO COMPLESSIVO: ALTO · FENOMENO DOMINANTE: VENTO
  · Altri fenomeni: limitati»: manca la stringa «FENOMENO DOMINANTE» (0
  occorrenze) e manca un campo strutturato in JSON. `driverId` per pioggia e
  raffiche è `'risk'`; il fenomeno si ricava dall'etichetta (`pioggia …` /
  `raffiche …`).

### 4.3 Misure sul dataset live

**1.836 casi punto-giorno-modello** (306 punti × 2 modelli × 3 giorni, vista
giornaliera, Sviluppo OFF):

| Misura | Valore |
| :--- | ---: |
| Distribuzione livello complessivo | L0 829 (45,2%) · L2 885 (48,2%) · L3 73 (4,0%) · L4 49 (2,7%) |
| Casi con fill (≥1 componente ≥2) | 1.007 (54,8%) |
| Casi con soli badge L1 | 453 (24,7%) |
| Casi con ≥2 componenti ≥2 | 209 (20,8% dei casi con fill; 11,4% di tutti) |
| Fenomeno dominante (casi con complessivo ≥2) | nebbia 726 · vento 210 · disgelo-rigelo 34 · gelicidio 14 · temporali 13 · neve 6 · gelo 3 · ghiaccio 1 |
| `driverId='risk'` (pioggia/raffiche) | 210/1.007, tutti con etichetta `raffiche …` |
| Coerenza complessivo = max mappe per pericolo (≥2, grandine esclusa) | 1.836/1.836 |
| Coerenza R2 = max(pioggia, raffiche) | 1.836/1.836 |

**Province** (642 casi provincia-giorno-modello + 321 dual): distribuzione
L0 164 / L2 390 / L3 48 / L4 40; driver nebbia 320, vento 116, disgelo-rigelo
21, gelicidio 13, temporali 5, neve 3; provincia con ≥2 componenti ≥2: 162
(25,2%); dual: 321/321 pari al massimo dei due modelli, driver nebbia 139,
vento 78, disgelo-rigelo 12, gelicidio 10, temporali 5, neve 2.

**Lettura onesta.** Il campione è una fotografia invernale di 3 giorni: la
nebbia domina perché nel periodo la visibilità bassa è frequente nei dati.
I numeri descrivono il comportamento del motore su quel dataset, non la
frequenza climatologica dei fenomeni. In Sviluppo ON, sugli stessi aggregati,
compaiono `supercell` (17 casi) e `vorticosi` (15 casi L1); il complessivo non
cambia nel campione.

---

## 5. Coerenza geografica (§6.4)

### 5.1 Metodo di aggregazione (documentato)

- **Dati**: 306 punti reali distribuiti su 107 province (1: 16 province, 2: 33,
  3: 29, 4: 15, 5: 8, 6: 5, 7: 1; mediana 3, media 2,86; quote −4…3216 m).
  I punti virtuali IDW citati dal client sono generati nel browser e non sono
  nel file pubblicato.
- **Provincia** = unione per pericolo dei punti della provincia (massimo per
  id; a pari livello il valore più severo). Non è una media areale né un
  valore unico arbitrario: è il «punto peggiore per singolo pericolo».
- **Caldo/gelo**: riferimento termico = punto reale più basso della provincia
  (`tempRef`), non il punto convettivo.
- **Dual model**: ogni modello aggrega i propri punti, poi massimo per id.
- **Zona DPC**: stessa logica nel client (187 zone non pubblicate nel dataset;
  non misurate qui).

### 5.2 Misure di rappresentatività

- Provincia vs `selected_point`: livello provinciale **maggiore** in
  **180/642** casi (28,0%), uguale in 462, minore in 0; il driver cambia negli
  stessi 180 casi; dual 94/321 maggiore, 227 uguale, 0 minore. Il punto
  selezionato (punto «convettivo») da solo sottostima quindi il livello
  provinciale in circa un caso su quattro nel campione.
- Dual = massimo dei modelli: 321/321.
- La provincia non espone **percentile**, **area interessata**, **quota di
  territorio**, **distribuzione interna** (nessun campo nel client né nei
  file). Il pannello dichiara il metodo (righe ~50447 e ~47531), ma non mostra
  queste misure.

### 5.3 Cosa servirebbe per il §6.4 completo (non implementato)

- geometrie provinciali e punti campione con pesi d'area (i poligoni
  `province_italiane.geojson` esistono in `data/geography/`);
- per ogni provincia e pericolo: massimo, p50/p90/p95 dei punti, frazione di
  punti sopra soglia, area interessata (intersezione poligono/punti o griglia);
- dichiarare la risoluzione (306 punti ≈ 2,86 punti/provincia non basta per un
  percentile robusto) e l'incertezza di campionamento.

---

## 6. Esposizione e vulnerabilità: cosa manca e cosa servirebbe

**Stato: NON IMPLEMENTATO.** Nessun file di esposizione/vulnerabilità in
`data/` (0 corrispondenze); il client non calcola rischio socioeconomico.
Per un rischio completo (R = f(H, E, V)) servirebbero, con licenze e
attribuzioni verificabili:

| Componente | Dati candidati | Uso |
| :--- | :--- | :--- |
| Popolazione esposta | censimento ISTAT per sezione di censimento (popolazione per fascia d'età, abitazioni), dati aperti con licenza CC BY | esposizione residenziale; gruppi fragili (anziani, bambini) per vulnerabilità |
| Edifici e beni | OpenStreetMap (edifici, scuole, ospedali, strade, ferrovie), catasto o dataset regionali aperti | esposizione di infrastrutture e beni |
| Vulnerabilità fisica | età media edifici, materiali, pendenza (DEM), rischio idraulico/idrogeologico DPC/ISPRA | propensione al danno (allagamento, frana, vento, neve) |
| Capacità / vulnerabilità sociale | indice di deprivazione, copertura ospedaliera, piani comunali | fattori di aggravamento |
| Ricettività / mobilità | flussi turistici, spiagge, campeggi | esposizione temporanea |

Metodo possibile: strati E e V normalizzati 0–1 per provincia/comune, matrice
di rischio H×E×V o prodotto scalare con pesi dichiarati, con **incertezza
esplicita** e soglie da validare; **nessun numero di questi è oggi nel
prodotto**. Fino ad allora valgono le diciture «pericolo meteorologico»,
«indicatore di criticità meteorologica», «potenziale di fenomeno intenso».

---

## 7. Esiti della separazione (riepilogo misurato)

- **Già reale**: 11 mappe per pericolo + 1 di Sviluppo in `#metric-select`
  (12 metriche `risk_*`, etichette 12/12 coerenti); badge filtrati al pericolo
  selezionato; L1 non colora il complessivo; esclusione esplicita di `info`,
  `vorticosi`, `snow_possible`, `hail`, `supercell` (OFF) dal fill; «punto
  peggiore per pericolo» e punto più basso per la temperatura; dual model senza
  mescolanza di campi; complessivo = massimo spiegato con driver e altri rischi;
  note su soglie non validate e «verde ≠ allerta ufficiale» nella legenda.
- **Incompleto**: Pioggia intensa non separata; Vento e Raffiche in una mappa
  (e il vento medio non è un pericolo); Grandine mappa dedicata ma fuori dal
  complessivo; neve possibile senza metrica; driverId `'risk'` per pioggia e
  raffiche; nessun JSON con livelli/dominante; terminologia «Rischio» per i
  pericoli; commenti stale sulla nebbia (200 m vs 50 m); cattura di verifica
  ferma al client 1.3.0.53/54; validazione statistica bloccata.

---

## 8. Stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Inventario pericoli, tabella unica soglie, mappe per pericolo | **COMPLETATO E VERIFICATO** |
| Rischio complessivo con fenomeno dominante (calcolo, ordinamento, etichetta) | **COMPLETATO E VERIFICATO** |
| Separazione §6.1: 9 prodotti richiesti | **PARZIALMENTE IMPLEMENTATO** (6/9 indipendenti) |
| Rischio complessivo come massimo spiegato (componenti, altri fenomeni) | **COMPLETATO E VERIFICATO** |
| Fenomeno dominante in forma strutturata/JSON | **IMPLEMENTATO MA NON VALIDATO** |
| Distinzione PERICOLO / ESPOSIZIONE / VULNERABILITÀ / RISCHIO | **PARZIALMENTE IMPLEMENTATO** (solo disclaimer) |
| Esposizione e vulnerabilità | **NON IMPLEMENTATO** |
| Coerenza geografica e aggregazione documentata | **COMPLETATO E VERIFICATO** |
| Percentile, area interessata, distribuzione interna | **NON IMPLEMENTATO** |
| Coerenza della cattura di verifica col motore corrente | **NON IMPLEMENTATO** (7 mismatch R2, 12 mismatch livello, 6/13 pericoli mancanti su 22 casi soglia) |
| Validazione statistica delle soglie (POD/FAR/CSI) | **BLOCCATO DA DATI MANCANTI** (`risk_skill.json`: solo temporali con osservazioni, 22<60 positivi; 6/7 pericoli senza stazioni) |
| Modifica HTML/UI | **NON IMPLEMENTATA** (proposte §9) |
| **Sintesi intervento 6** | **PARZIALMENTE IMPLEMENTATO** |

---

## 9. Proposte non applicate (patch di riferimento)

Nessuna modifica all'HTML in questo intervento; per il prossimo passo:

1. **Fenomeno dominante strutturato**: in `computeZoneRiskSummary`
   (riga ~40826) aggiungere `driverPhenomenon` derivato da `driverId` e, per
   `risk`, dal prefisso di `r2Reason` (`pioggia` → `rain`, `raffiche` → `wind`);
   esporlo in un futuro export JSON (`risk_state` per provincia/giorno) con
   `{level, dominant:{id,label,level}, components:[{id,level,label}], others}`
   e nella UI con le diciture del disciplinare («FENOMENO DOMINANTE: …»).
2. **Terminologia**: rinominare le etichette dei pericoli in «Pericolo …»
   (legenda `_legendTitle = 'Rischio ' + label` a riga ~44827) e mantenere
   «Rischio complessivo» solo per la sintesi, con la nota «sintesi di pericolo,
   non rischio socioeconomico»; aggiungere in Fonti la sezione con le 4
   definizioni di §6.3.
3. **Separazione §6.1**: aggiungere due metriche `risk_rain_intense` (soglie
   1 h anche in vista giornaliera: massimo oraria) e `risk_gust` separata da un
   eventuale `risk_wind_mean`; decidere se la grandine entra nel complessivo
   (oggi esclusa) o resta dichiaratamente un indicatore a parte.
4. **Coerenza commenti**: correggere le due righe stale sulla nebbia (200 → 50
   e 200/50 → 50/20) in `RISK_LEVEL_THRESHOLDS` e `BADGE_LEVEL_RANGE`.
5. **Cattura di verifica**: allineare `risk_forecast_capture.py` a
   `RISK_LEVEL_THRESHOLDS` correnti (soglie 24 h/12 h/1 h, raffiche 40/60/80/100,
   caldo 35/38/39/40 + persistenza, gelo per fascia, temporale L3 solo
   organizzato, nebbia, gelicidio, ghiaccio, disgelo-rigelo, gelo estremo) o
   dichiarare nel `risk_skill.json` che i livelli vengono da una logica
   storica; aggiungere i 6 pericoli mancanti; usare `engine_version` della
   logica che ha prodotto i livelli, non solo `APP_FILE`.
6. **Aggregazione §6.4**: pubblicare per provincia/pericolo massimo, p50/p90,
   quota di punti sopra soglia e area interessata; dichiarare che 306 punti su
   107 province non bastano per percentili robusti.
7. **UI mobile**: mostrare i livelli per pericolo in una lista compatta con
   icona, livello e soglia (senza aggiungere probabilità).

---

## 10. Limiti di questo audit

- Campione live: una sola fotografia (2026-12-30, 3 giorni, 2 modelli, vista
  giornaliera, Sviluppo OFF); i numeri descrivono il motore su questi dati, non
  la climatologia. La vista oraria e le zone DPC non sono misurate qui.
- Le misure usano le funzioni estratte dall'HTML con l'harness Node: la
  selezione delle funzioni è la stessa dei test `.mjs` esistenti; eventuali
  dipendenze non estratte fallirebbero con `extraction_missing` non vuoto
  (qui: 0).
- L'aggregazione provinciale usa i 306 punti reali pubblicati; i punti virtuali
  IDW generati in browser non sono inclusi.
- Il confronto con la cattura usa 22 casi soglia sintetici: dimostra il
  disallineamento, non copre tutte le combinazioni.
- Nessun dato di esposizione/vulnerabilità: la parte socioeconomica è
  dichiarata non implementata e non stimata.
- Nessuna modifica a HTML, VERSION, sw.js, workflow, data, TODO_1.3.md.
