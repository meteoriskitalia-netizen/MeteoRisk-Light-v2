# RISK_ENGINE.md — Motore dei rischi per fenomeno (Intervento 6, §6)

**Disciplinare:** «MeteoRisk Italia Next — Disciplinare tecnico-scientifico degli
interventi prioritari», §0, §6 (6.1 prodotti separati, 6.2 rischio complessivo,
6.3 distinzione concettuale, 6.4 coerenza geografica), §13 (priorità alta n. 6),
§14–§16.
**Snapshot misurato:** `main` `5cf64732457df3da89ddba4175a804e22ee4daa5`
(2026-12-30T00:51:17Z) — client **1.3.2.27** (BUILD 290, 2026-12-29),
`mri-light-1.3.2.27.html` **5.403.226 byte**, 57.025 righe, sha256
`556d496deb4f8b065701e53d305404d7c28cb0b5be97c3e84f613b4f212c490f`.
**Dati live usati per le misure:** `data/latest/meteorisk-points.json`
(sha256 `2398b0e50b2488ac…`, 306 punti, 2 modelli `best_match` + `ecmwf_ifs`,
72 ore = 3 giorni) e `data/latest/meteorisk-provinces.json` (sha256
`911d7accd52dcfeb…`, 107 province), `generated_at` 2026-12-30T00:25:38Z,
giorni 2026-12-30 / 2026-12-31 / 2027-01-01.
**Compagni di questo documento:** `RISK_METHODOLOGY.md` (metodo, distinzione
pericolo/esposizione/vulnerabilità/rischio, proposte), `RISK_METHODOLOGY.json`
(documento macchina-leggibile, schema `meteorisk.risk_methodology/1`, prodotto
da `python -m scripts.quality.risk_audit`), `scripts/quality/risk_audit.py` +
`scripts/quality/risk_audit_harness.mjs` + `scripts/tests/test_risk_audit.py`.
**HTML non modificato** in questo intervento.

> **Avvertenza di lettura.** Tutti i numeri di questo documento sono MISURE
> prodotte dall'audit (o citati dai file sorgente indicati). Il campione live è
> una singola fotografia invernale (3 giorni, 306 punti, 2 modelli): non è una
> climatologia e non dimostra la validità delle soglie. La validazione
> statistica è dichiarata nello stato §14.

---

## 1. Che cos'è e dove vive il motore

Il «sistema di rischio» di MeteoRisk Light è **interamente lato client**: non
esiste un file pubblicato con i livelli di rischio. I livelli L0–L4 per
fenomeno, il livello complessivo e il fenomeno dominante sono calcolati in
browser dalle funzioni JavaScript dentro `mri-light-1.3.2.27.html` a partire
dai dati orari dei punti (`meteorisk-points.json`). I file pubblicati
(`meteorisk-provinces.json`) contengono solo aggregati descrittivi
(`precip_sum`, `gusts`, `temp_max`, `temp_min`, `rain_intensity_max`,
`thunder_hours`, `hail_hours`, `snow_hours`, `cape_max`, `freezing_max`, …), non
i livelli.

Il sistema produce un **livello ordinale di pericolo** (non una probabilità)
da 0 a 4 — L1 Attenzione, L2 Moderato, L3 Forte, L4 Estremo — e, solo con
«Sviluppo» attivo, L5 Mesociclone per la convezione organizzata. Fonte unica
delle soglie: la tabella `RISK_LEVEL_THRESHOLDS` (modulo `SnowIceBadge`,
esposta come globale; definita una sola volta nel file).

**Unica eccezione lato server:** `scripts/verification/risk_forecast_capture.py`
(JOB A della verifica previsione-vs-osservazione) replica una parte del calcolo
per fotografare i livelli previsti; è un port del client 1.3.0.53/54 e risulta
**disallineato** dal motore corrente (misurato al §8.6).

### 1.1 Funzioni chiave (righe del file 1.3.2.27)

| Funzione / costante | Riga | Ruolo |
| :--- | ---: | :--- |
| `RISK_THRESHOLDS` (in `SnowIceBadge`) → `RISK_LEVEL_THRESHOLDS` | 4474 / 4425 | tabella unica delle soglie |
| `computeRisksForAgg(agg)` | 9403 | lista rischi per id (`computeActiveRisks` la applica alla provincia) |
| `snowIceBadgeResultForAgg` / `snowIceRisksForAgg` | 9336 / 9366 | neve, neve possibile, gelicidio, ghiaccio, disgelo-rigelo, gelo, gelo estremo |
| `zoneRiskComponents(agg)` | 40731 | componenti che entrano nel fill/complessivo |
| `computeZoneRiskSummary(agg)` | 40826 | livello complessivo + `driverId` + `driverLabel` + `components` |
| `zoneRiskCompare` / `zoneRiskRank` / `zoneRiskImportance` | 40718 / 40708 / 40714 | ordinamento (livello → evento/ordinario/potenziale → importanza) |
| `riskDriverLine(agg, risks)` | 9679 | riga «Colore dovuto a: … Altri rischi: …» |
| `mergeZoneRiskLists(lists)` | 9247 | merge multi-punto per id (punto peggiore per pericolo) |
| `mergeComponentLists(a, b)` | 40782 | merge componenti fra modelli (dual) |
| `mergeModelAnalyses(aggA, aggB, …)` | 38606 | aggregato dual per il display; conserva `_modelAggA/_modelAggB` |
| `computeR2ForStore` / `riskLevelR2` | 40550 / 40452 | livello R2 (pioggia + raffiche) |
| `getMetricValue(metric, agg)` | 41958 | valore mostrato dalla mappa per la metrica scelta |
| `riskHazardLevel(metric, agg)` | 41896 | livello di una metrica `risk_*` = livello del badge/pericolo |
| `riskFilterRisksForHazardMetric(risks, metric)` | 41949 | filtra badge/lista al solo pericolo selezionato |
| `RISK_HAZARD_METRICS` | 41871 | 12 metriche pericolo → id |
| `#metric-select` | 3334 | selettore metriche (26 voci: 22 pubbliche + 4 Sviluppo) |
| `renderLegend` (legenda compatta + «?») | 44762 ss. | legenda per metrica e note di soglia |
| `showRiskSummary` | 10036 | barra riepilogo: badge livello+driver, dischi, elenco, nota |
| `buildRiskTooltip` | 9714 | tooltip provincia con driver e dischi |
| `meteorisk-points.json` / `meteorisk-provinces.json` | — | dati di ingresso (nessun livello di rischio) |

---

## 2. Dati di ingresso e flusso di calcolo

### 2.1 Dati di ingresso (misurati)

- **`meteorisk-points.json`**: 306 punti (tutti reali), 107 province (`provinceIdx`),
  quote da −4 a 3216 m; 2 modelli (`best_match`, `ecmwf_ifs`); 72 ore (3 giorni)
  per variabile; campi orari opzionali `visibility`, `cloud_cover`,
  `snowfall_water_equivalent`, `total_column_integrated_water_vapour` con
  copertura **306/306** per entrambi i modelli; `snowfall` e `snow_depth` non
  sono presenti nel file (restano `null` nel payload neve).
- **`meteorisk-provinces.json`**: 107 province, giorni con `precip_sum`, `gusts`,
  `wind_max`, `wind_avg`, `temp_max`, `temp_min`, `cape_max`, `freezing_max`,
  `rain_intensity_max`, `thunder_hours`, `hail_hours`, `snow_hours`, … e
  `selected_point` (id del punto rappresentativo).
- Punti per provincia (misurato): distribuzione 1: 16, 2: 33, 3: 29, 4: 15,
  5: 8, 6: 5, 7: 1 → **min 1, mediana 3, max 7, media 2,86**; nessuna provincia
  senza punti.

### 2.2 Catena di calcolo (per punto e per modello)

1. **`computeAggregateForStore(store)`** (riga 42676) costruisce l'aggregato del
   giorno (vista `currentHour='all'`) o dell'ora: `rain` (somma giornaliera o
   valore orario), `rain12h` (massimo scorrevole di 12 ore continue con dato
   completo), `gusts` (massimo giornaliero), `wind` (media), `prob`, `code`
   (peggiore WMO del giorno: 95–99 se presente), `showers`, `cape` (all'ora
   rappresentativa), `hailMetrics` + `hailSizeMetrics`, `severeIndices` (shear
   0–6 km, SRH 0–3 km, SCP…), `convIndicesRisk` (regola indici convettivi
   sperimentali), `fog` (visibilità oraria + fallback codice 45/48),
   `snowIcePayload` (temperatura, precipitazione, SWE, snow_fraction derivata,
   `temperature_2m_max/min`, quota, `swe_24h_cold_mm`), `heatPersistLevel`,
   `tempMaxRef/tempMinRef` dal punto più basso della provincia (`tempRef`),
   `r2Level`, `r2Reason`.
2. **`computeRisksForAgg(agg)`** (riga 9403) produce la lista dei rischi attivi
   per id (`rain`, `wind`, `thunderstorm`, `hail`, `heat`, `snow`,
   `snow_possible`, `freezing_rain`, `ice`, `freeze_thaw`, `cold`,
   `extreme_cold`, `fog`; con Sviluppo anche `supercell`, `vorticosi`,
   `downburst`). `info:true` = voce informativa grigia (non criticità).
3. **`zoneRiskComponents(agg)`** (riga 40731) filtra ciò che entra nel fill e nel
   complessivo:
   - scarta `r.info` (informativa), `r.level < FILL_MIN` (**L1 solo badge/lista**;
     `fillMinLevel = 2`), gli id coperti da R2 (`rain`, `wind` →
     `R2_COVERED_RISK_IDS = { rain: 1, wind: 1 }`), `vorticosi`,
     `snow_possible` (euristica), **`hail`** (indicatore NWP non validato,
     FUORI dal Rischio complessivo dal 1.3.2.24) e `supercell` con Sviluppo
     OFF. Aggiunge la componente sintetica `risk` = livello R2 (pioggia +
     raffiche) con etichetta dal `r2Reason`.
4. **`computeZoneRiskSummary(agg)`** (riga 40826) ordina le componenti con
   `zoneRiskCompare`: livello decrescente → `zoneRiskRank` (evento 2 >
   ordinario 1 > potenziale 0) → `RISK_IMPORTANCE` (supercell, vorticosi, hail,
   thunderstorm, downburst, rain, wind, freezing_rain, ice, freeze_thaw, snow,
   snow_possible, fog, generic, extreme_cold, cold, heat). Restituisce
   `{ level, driverId, driverLabel, driverPotential, driverConvEvent,
   driverRadar, components }`: **livello complessivo = livello della prima
   componente** (massimo, non somma), **fenomeno dominante = `driverId` +
   `driverLabel`**.
5. **`riskDriverLine`** (riga 9679): «Colore dovuto a: <label> (livello N). Altri
   rischi: …» con al massimo 3 altri rischi; se due componenti sono ≥2 aggiunge
   «Effetti combinati non quantificati: il colore è il massimo dei livelli, non
   una somma.»
6. **Multi-punto (zona DPC e provincia, 1.3.1.21/1.3.1.23)**: per ogni modello
   si calcolano gli aggregati di **tutti i punti** e si fondono per id con
   `mergeZoneRiskLists` (vince il livello più alto; a pari livello il valore più
   severo: gelo più freddo, caldo più caldo, nebbia con visibilità minore,
   accumuli/valori maggiori). È il **«punto peggiore per singolo pericolo»**;
   per caldo/gelo il riferimento termico è il **punto reale più basso** della
   provincia (`provinceTempRefFor` / `attachProvinceTempRef`), non un punto
   virtuale.
7. **Dual model** (`best_match` + `ecmwf_ifs`): ogni modello calcola i propri
   livelli con i propri campi (nessun campo mescolato), poi si prende il
   massimo per id (`mergeRiskLists`, `mergeComponentLists`); i campi di
   `mergeModelAnalyses` servono solo al display.
8. **Mappa e UI**: `getMetricValue(metric, agg)` restituisce il livello per la
   metrica scelta; `colorForMetricValue` usa `RISK_BAND_COLORS`
   `['#22c55e','#a3e635','#eab308','#f97316','#ef4444','#a855f7']`; in
   «Rischio complessivo» il fill colora da L2 in su (L1 solo badge/lista),
   mentre le metriche per pericolo colorano anche L1; badge con `riskDiscHtml`,
   legenda `renderLegend` con chip + `<details class="legend-help">?`, barra
   `showRiskSummary`, tooltip `buildRiskTooltip`.

---

## 3. Tabella unica delle soglie (`RISK_LEVEL_THRESHOLDS`)

Valori letti dal client (l'audit li estrae eseguendo il file, non copiandoli):

| Gruppo | L1 → L4 | Note / operatore |
| :--- | :--- | :--- |
| Pioggia 24 h | >20 / >50 / >90 / >130 mm | soglie strette |
| Pioggia 12 h | >20 / >45 / >80 / >110 mm | massimo scorrevole 12 h (dato completo obbligatorio) |
| Pioggia 1 h | >10 / >25 / >40 / >50 mm/h | solo vista oraria (in vista giornaliera si usa 24 h + 12 h) |
| Raffiche (vento) | >40 / >60 / >80 / >100 km/h | **uniformi per ogni quota** (pianura/collina/montagna identiche) |
| Nebbia (visibilità) | <1000 / <500 / <50 / <20 m | L1 solo badge; fallback codice WMO 45/48 dove la visibilità manca |
| Neve 24 h ≤800 m | ≥2 / ≥5 / ≥15 / ≥30 cm | pianura/collina |
| Neve 24 h 800–1200 m | ≥5 / ≥15 / ≥30 / ≥50 cm | montagna |
| Neve 24 h >1200 m | ≥10 / ≥30 / ≥50 / ≥70 cm | alta montagna |
| Gelo (Tmin) ≤800 m | ≤0 / <−8 / <−12 / <−20 °C | la fascia mancante = pianura/collina (prudente) |
| Gelo (Tmin) >800 m | ≤−5 / <−12 / <−20 / <−25 °C | |
| Gelo (Tmed) ≤800 m / >800 m | L2→L4: <0/<−3/<−8 °C · <−3/<−8/<−10 °C | ramo ER sulla media (OR con Tmin) |
| Caldo | ≥35 / ≥38 / ≥39 / ≥40 °C | persistenza 2 giorni a 37/38/39 °C (L2/L3/L4) |
| Disgelo-rigelo | 2 / 6 / 12 / 18 h | ore di rigelo dopo il picco di Tmax |
| Ghiaccio su strada | 0,2 / 1 / 5 / 10 mm/24 h | precipitazione liquida accumulata con T≤0 |
| Gelicidio | 0,1 / 0,5 / 2 / 5 mm/h | precipitazione liquida con T≤0 nella stessa ora |
| Temporali | L2 codice WMO 95–99; L3 solo ambiente organizzato | organizzato: WMS≥800 **o** SRH≥80 con CAPE≥150 **o** SCP≥1; **nessun L4 pubblico** (cap 3; L4 solo Sviluppo) |
| Temporali possibili (indici) | L2 (regola conservativa, sperimentale) | rovescio + ≥2 fra K≥30, TT≥50, SWEAT≥250 + umidità (PWAT≥25 mm o θe850≥330 K) + lapse (850-700≥5,5 o 700-500≥6,0 °C/km); CIN \|>150\| inibisce |
| Fill | `fillMinLevel = 2` | il colore del complessivo parte da L2 |

Soglie dichiarate come **scelta ingegneristica** nel sorgente (`SCELTA
INGEGNERISTICA`, 32 occorrenze nel file): non sono calibrate sull'Italia. La
legenda del Rischio complessivo riporta la nota «Verde ≠ nessuna allerta
ufficiale» e la nota sulle soglie ingegneristiche non validate sul Mediterraneo
(4 occorrenze nel file).

---

## 4. Pericoli: id, regole, dove entrano

### 4.1 Pericoli pubblici e di Sviluppo

| id rischio | etichetta UI (opzione / `RISK_DEFS`) | metrica `risk_*` | entra nel fill/complessivo? | regola e soglie |
| :--- | :--- | :--- | :--- | :--- |
| `rain` | Pioggia / Rovesci e pioggia | `risk_rain` | sì (via R2; L1 solo badge) | 24 h + 12 h (vista giornaliera) o 1 h + 12 h (vista oraria); se temporale attivo e livello ≤1 → 0; sotto soglia con prob>60% o rovescio/pioggerella → voce informativa grigia (`info:true`), non L1 |
| `wind` | Vento e raffiche / Vento | `risk_wind` | sì (via R2; L1 solo badge) | livello dalle **raffiche** (`agg.gusts`, fallback `agg.wind`), 40/60/80/100 km/h uniformi; il vento medio non genera livello |
| `thunderstorm` | Temporali | `risk_thunderstorm` | sì | codice WMO 95–99 → L2; L3 solo organizzato (WMS≥800 o SRH≥80+CAPE≥150 o SCP≥1); cap pubblico L3; «temporali possibili» L2 sperimentale con indici convettivi; L1 informativo storico se CAPE/LI senza indici |
| `hail` | Grandine | `risk_hail` | **NO** (esclusa da fill e complessivo) | `hailMetrics.category` (medium-large 2, large 3, very-large 4, altrimenti 1) con gate `hasConvEnv` (temporale attivo o prob>30 o rain>2 o CAPE≥200); badge/lista e metrica dedicata |
| `snow` | Neve (accumulo) | `risk_snow` | sì | `SnowIceBadge`: accumulo SWE 24 h con T≤0 per fascia altimetrica (2/5/15/30 · 5/15/30/50 · 10/30/50/70 cm) |
| `snow_possible` | Neve possibile | — (nessuna metrica) | **NO** (solo badge) | euristica non validata: T≤0 + precipitazione, snow_fraction<0,5, SWE≈0 o <0,5; quota ≥ FL_min−500 m o senza FL >800 m; nessun accumulo in cm |
| `freezing_rain` | Gelicidio | `risk_freezing_rain` | sì | 0,1/0,5/2/5 mm/h di pioggia liquida con T≤0 nella stessa ora |
| `ice` | Ghiaccio su strada | `risk_ice` | sì | 0,2/1/5/10 mm/24 h di precipitazione liquida nelle ore con T≤0 |
| `freeze_thaw` | Disgelo/rigelo notturno | `risk_freeze_thaw` | sì | 2/6/12/18 h di rigelo (Tmax>0, Tmin≤0, neve al suolo>0) |
| `cold`, `extreme_cold` | Gelo (temperature minime) / Gelate, Gelo estremo | `risk_cold` (ids `['cold','extreme_cold']`) | sì | Tmin per fascia (≤800 m: 0/−8/−12/−20 °C; >800 m: −5/−12/−20/−25 °C) + ramo Tmed; `extreme_cold` = L4 estremo |
| `heat` | Caldo / Caldo intenso | `risk_heat` | sì | 35/38/39/40 °C + persistenza 2 giorni a 37/38/39 °C (solo vista giornaliera) |
| `fog` | Nebbia (visibilità) | `risk_fog` | sì | visibilità <1000/500/50/20 m (L1 solo badge); fallback codice WMO 45/48 dove la visibilità manca |
| `supercell` | Convezione organizzata (Sviluppo) | `risk_supercell` | solo con Sviluppo ON | `assessConvOrg` + `detectMesocyclone`: potenziale/evento; L5 mesociclone solo Sviluppo; con Sviluppo OFF nascosto da badge/lista/fill |
| `vorticosi` | Ambiente favorevole a vortici (NWP) | — | **NO** (L1 fisso, non colora) | solo Sviluppo; informazione ambientale, non un vortice previsto |
| `downburst` | Downburst / raffiche (potenziale NWP) | — | solo Sviluppo | solo Sviluppo |

`R2_COVERED_RISK_IDS = { rain: 1, wind: 1 }`: nel complessivo pioggia e raffiche
non compaiono come componenti separate ma come **un'unica componente `risk`**
(livello `r2Level`, etichetta dal `r2Reason`, es. «pioggia oltre 50 mm/24h» o
«raffiche oltre 80 km/h»). Misura: su 1.836 casi punto-giorno-modello,
`r2Level` coincide con `max(livello rain, livello wind)` in **1.836/1.836**
casi (0 mismatch).

### 4.2 `RISK_HAZARD_METRICS` (12 metriche) e selettore

`#metric-select` (riga 3334) ha **26 opzioni**: 22 pubbliche + 4 di Sviluppo
(`data-metric-dev="1" hidden disabled`). Optgroup:

| Optgroup | Voci |
| :--- | :--- |
| Panoramica | `risk` «Rischio complessivo», `precip_snow` «Piogge previste» |
| Mare | `mare_mareggiate`, `mare_coste`, `mare_onde` (sezioni-azione) |
| Pericoli (11) | `risk_rain` Pioggia · `risk_wind` Vento e raffiche · `risk_thunderstorm` Temporali · `risk_hail` Grandine · `risk_snow` Neve (accumulo) · `risk_freezing_rain` Gelicidio (pioggia gelata) · `risk_ice` Ghiaccio su strada (accumulo) · `risk_freeze_thaw` Disgelo/rigelo notturno · `risk_cold` Gelo (temperature minime) · `risk_heat` Caldo · `risk_fog` Nebbia (visibilità) |
| Meteo | Temp. Max, Temp. Min, Umidità, Pressione, Vento, Rischio Termico |
| Sviluppo (4) | `risk_supercell` Convezione organizzata · `fog` Nebbia (indice ambientale euristico) · `conv` Conv. · `hail` Grandine (indice/dimensione) |

`RISK_HAZARD_METRICS` ha **12 voci**: le 11 dei Pericoli + `risk_supercell`
(`ids: ['supercell']`). Verifica di coerenza etichette opzione ↔ label
`RISK_HAZARD_METRICS`: **12/12 corrispondono** (0 mismatch). Per ogni metrica
`risk_*`:
- `getMetricValue` → `riskHazardLevel` = massimo livello fra gli id elencati
  nella lista di `computeRisksForDualAgg` (esclusi `info`), `null` se
  `agg.dataMissing`;
- `riskFilterRisksForHazardMetric(risks, metric)` filtra badge e lista al solo
  pericolo (usato in `updateRiskBadges` e `showRiskSummary`);
- `riskHazardLegendItems` = 5 chip (Nessuno, L1 Attenzione, L2 Moderato,
  L3 Forte, L4 Estremo; + L5 Mesociclone solo per `risk_supercell` con
  Sviluppo ON);
- `riskHazardThresholdNote(metric)` produce la nota di soglia del «?» della
  legenda (es. `risk_rain`: «pioggia 24 h >20/50/90/130 mm; 12 h
  >20/45/80/110 mm; 1 h >10/25/40/50 mm/h»).

---

## 5. Rischio complessivo, fenomeno dominante e testi

- Il **livello complessivo** (`computeZoneRiskSummary(...).level`) è il livello
  della componente in testa dopo l'ordinamento; nella UI «Rischio complessivo»
  colora solo da L2 (L1 resta badge/lista).
- Il **fenomeno dominante** è `driverId` + `driverLabel`: in `showRiskSummary`
  il badge mostra `<Livello> · <driverLabel>` (es. «Forte · raffiche oltre
  80 km/h») e la nota «Colore = rischio più alto fra TUTTI i pericoli previsti
  (livello = massimo dei livelli): Colore dovuto a: … Altri rischi: …»; lo
  stesso `riskDriverLine` compare nel tooltip (`buildRiskTooltip`) e nel tooltip
  badge provincia.
- **Cosa manca** (misurato): non esiste un campo strutturato «fenomeno
  dominante» in un file JSON né una stringa «FENOMENO DOMINANTE» (0 occorrenze
  nel file); per pioggia/raffiche `driverId` è `'risk'` e il fenomeno si ricava
  solo dall'etichetta testuale (`pioggia …` / `raffiche …`). Misura sui casi
  live con complessivo ≥2: **210/1.007** casi hanno `driverId='risk'` (tutti
  con etichetta `raffiche …`, fenomeno `wind`); gli altri `driverId` sono già
  l'id del pericolo (`fog` 726, `freeze_thaw` 34, `freezing_rain` 14,
  `thunderstorm` 13, `snow` 6, `cold` 3, `ice` 1).
- La frase «Altri fenomeni: limitati» non è prodotta: la UI elenca «Altri
  rischi: <label> (livello), …» (fino a 3).

---

## 6. Separazione reale già presente (verificata)

Controlli statici sul sorgente (26/26 veri, `static.code_checks`):
`zoneRiskComponents` esclude `info`, `< FILL_MIN`, `R2_COVERED_RISK_IDS`,
`vorticosi`, `snow_possible`, `hail`, `supercell` con Sviluppo OFF;
`computeZoneRiskSummary` restituisce `driverId`/`driverLabel`/`components` e
ordina con `zoneRiskCompare`; `riskDriverLine` contiene «Colore dovuto a: »,
«Altri rischi: » e la nota sugli effetti combinati; `riskHazardLevel` legge
`computeRisksForDualAgg` e filtra `m.ids`; `riskFilterRisksForHazardMetric` è
presente; `RISK_THRESHOLDS` e `RISK_HAZARD_METRICS` sono definite una sola
volta; `R2_COVERED_RISK_IDS = { rain: 1, wind: 1 }`.

Misure sul live (1.836 casi punto-giorno-modello, vista giornaliera, Sviluppo
OFF):
- **Coerenza complessivo ↔ mappe per pericolo**: il livello complessivo
  coincide con il massimo dei livelli ≥2 delle metriche per pericolo (esclusa
  `risk_hail`, fuori dal complessivo) in **1.836/1.836** casi (0 mismatch);
- distribuzione del complessivo: L0 829 (45,2%), L2 885 (48,2%), L3 73 (4,0%),
  L4 49 (2,7%); nessun caso a livello 1 (L1 non colora il complessivo);
- 1.007 casi con fill (54,8%); 453 casi con soli badge L1 (24,7%);
- componenti presenti: 0 nel 45,2%, 1 nel 43,5%, 2 nel 10,3%, 3 nello 0,9%,
  4 nello 0,2% → **209 casi con ≥2 componenti ≥2** (20,8% dei casi con fill);
- pericoli con voce attiva ≥1 (badge) / ≥2 (fill): nebbia 1.092/842, vento
  777/309, pioggia 71/4, neve 57/9, disgelo-rigelo 55/40, gelicidio 40/15,
  grandine 34/0, neve possibile 28/0, gelo 27/4, ghiaccio 17/4, temporali
  15/15, caldo 0/0; pioggia informativa (grigia) 1.320 casi;
- **grandine**: 34 badge L1 (0 L2+ nel campione invernale), esclusa da fill e
  complessivo (probe sintetici: grandine L2 e L4 → `summary.level = 0`,
  `components = []`, metrica `risk_hail` = 2/4);
- **neve possibile**: 28 casi, di cui 9 senza alcuna componente di fill (solo
  badge, fuori mappa);
- **Sviluppo ON** (stessi aggregati, seconda valutazione): compaiono
  `supercell` 17 casi ≥1, `vorticosi` 15 casi L1; la distribuzione del
  complessivo non cambia nel campione (nessun L5).

---

## 7. Aggregazione geografica (§6.4) — metodo e misure

- **Unità**: provincia (107) e zona DPC (187 zone nel client; non misurata qui
  perché le zone non sono nel dataset pubblicato). Campione: 306 punti.
- **Metodo provincia** (1.3.1.23): per ogni modello si aggregano **tutti** i
  punti della provincia (`allPointAggsForProvince` → `computeAggregateForStore`
  con `_tempRef` dal punto reale più basso) e si unisce per id con
  `mergeZoneRiskLists` (massimo per pericolo, a pari livello il valore più
  severo). Per caldo/gelo il riferimento termico è il punto reale più basso;
  per il resto (raffiche, pioggia, probabilità) vale il massimo fra i punti. La
  provincia non è una media areale: è il **punto peggiore per singolo
  pericolo**.
- **Misure (642 casi provincia-giorno-modello = 107 × 3 × 2; dual 321 = 107 × 3)**:
  - distribuzione livello provinciale (singolo modello): L0 164 (25,5%),
    L2 390 (60,7%), L3 48 (7,5%), L4 40 (6,2%);
  - driver (singolo modello): nebbia 320, vento 116, disgelo-rigelo 21,
    gelicidio 13, temporali 5, neve 3; dual: nebbia 139, vento 78,
    disgelo-rigelo 12, gelicidio 10, temporali 5, neve 2;
  - **provincia vs punto selezionato** (`selected_point` di
    `meteorisk-provinces.json`): livello provinciale maggiore in **180/642**
    casi (28,0%), uguale in 462, minore in **0**; il driver cambia in 180/642;
    dual: 94/321 maggiore, 227 uguale, 0 minore;
  - dual = massimo dei due modelli: **321/321** casi;
  - provincia con ≥2 componenti ≥2: **162/642** (25,2%); grandine badge 26/642
    (0 L2+); neve ≥2 in 7/642.
- **Cosa non c'è** (§6.4): percentile provinciale, area interessata, frazione
  di territorio, distribuzione interna alla provincia. La UI dichiara il metodo
  nel pannello («Valore della zona: per ogni pericolo il punto peggiore fra i
  punti di campionamento…», riga ~50447; «Valore principale = punto più
  convettivo selezionato. Estremi, media e badge neve = tutti i punti della
  provincia (reali + virtuali IDW)…», riga ~47531). I punti virtuali IDW sono
  generati nel browser e **non** sono nel file pubblicato: le misure di questo
  audit usano i 306 punti reali.

---

## 8. Gap e incongruenze misurate

### 8.1 Requisito §6.1 (9 prodotti separati) — stato misurato

| Richiesto (§6.1) | Mappa presente | Stato |
| :--- | :--- | :--- |
| Pioggia | `risk_rain` | indipendente |
| Pioggia intensa | — | **accorpata** a Pioggia: in vista oraria usa le soglie 1 h (10/25/40/50 mm/h) al posto delle 24 h; in vista giornaliera restano 24 h + 12 h. Nessuna mappa/misura separata |
| Vento | `risk_wind` | **accorpata** con Raffiche («Vento e raffiche») |
| Raffiche | `risk_wind` | **accorpata**: il livello usa solo le raffiche; il vento medio non produce livello (probe `wind_mean_only_90` → nessun pericolo) |
| Temporali | `risk_thunderstorm` (+ `risk_supercell` solo Sviluppo) | indipendente |
| Grandine | `risk_hail` | indipendente **ma esclusa dal complessivo e dal fill** (34 badge live, 0 L2+; probe L2/L4 → complessivo 0) |
| Neve | `risk_snow` | indipendente (`snow_possible` solo badge, escluso da mappa e fill) |
| Caldo | `risk_heat` | indipendente |
| Freddo | `risk_cold` | indipendente (id `cold` + `extreme_cold`; etichetta «Gelo (temperature minime)») |

Sintesi: **6/9 indipendenti**, 3/9 accorpati in 2 mappe (Pioggia intensa →
Pioggia; Vento + Raffiche → Vento e raffiche); Grandine è una mappa dedicata
ma fuori dal complessivo. Il sistema ha in più 4 mappe non richieste da §6.1
(gelicidio, ghiaccio su strada, disgelo-rigelo, nebbia) + 1 di Sviluppo
(convezione organizzata).

### 8.2 Rischio complessivo = massimo «spiegato», ma con id non pulito

Il complessivo è sempre accompagnato dalle componenti e dalla riga «Colore
dovuto a: … Altri rischi: …» (misurato: 1.007/1.007 casi con complessivo ≥2
hanno almeno 1 componente; 209 hanno ≥2 componenti ≥2). Tuttavia:
- `driverId` per pioggia/raffiche è `'risk'` (210/1.007 casi): il fenomeno
  dominante è solo nell'etichetta testuale;
- nessun JSON pubblica livello + componente dominante + componenti (il file
  province contiene solo aggregati grezzi);
- nella UI il termine «Rischio complessivo» coesiste con «Pericoli» e le
  legende per pericolo si chiamano «Rischio pioggia», «Rischio temporali», …:
  la parola «rischio» indica sia il pericolo sia la sintesi.

### 8.3 Distinzione PERICOLO / ESPOSIZIONE / VULNERABILITÀ / RISCHIO

- Presente **1 sola frase** nella scheda Fonti («Questo colore è il livello più
  alto tra i pericoli. Non è una stima di impatto o di rischio. Esposizione,
  vulnerabilità ed effetti combinati non sono inclusi.», riga 4161) e 2
  occorrenze di «algoritmiche e sperimentali» sulle valutazioni di rischio.
- Assenti: una sezione con le 4 definizioni; i termini maiuscoli «ESPOSIZIONE»
  (0), «VULNERABILITÀ» (0), «PERICOLO» (8, in altri contesti), «FENOMENO
  DOMINANTE» (0).
- Nessun dataset di esposizione o vulnerabilità in `data/` (0 file con nomi
  `popul/espos/vulnerab/exposure/vuln/census/istat`). Il prodotto è un
  **indicatore di criticità meteorologica** (pericolo), non un rischio
  socioeconomico: vedi `RISK_METHODOLOGY.md` §1 e §6.

### 8.4 Commenti stale misurati (non corretti: HTML non toccato)

- riga ~40333: commento «nebbia <1000 (solo badge) / **200** / 50 / 20 m»
  contro `fogVisM = [1000, 500, 50, 20]` (L2 500 m, L3 50 m) e legenda;
- riga ~44943: commento `BADGE_LEVEL_RANGE` «L1, <500 m L2, **<200 m** L3,
  <50 m L4» contro la tabella (50/20).
- Le stesse soglie nella legenda e nel «?» leggono la tabella (verificato:
  `nebbia &lt;' + _RTl.fogVisM.join('/')`), quindi il comportamento è corretto:
  sono solo commenti da riallineare.

### 8.5 Verifica statistica (dati disponibili)

`data/state/risk_skill.json` (schema `risk-skill/1`, `generated_at`
2026-12-29T15:16:11Z, finestra 2026-12-20 → 2026-12-28, 9 giorni, `min_cases`
60, `engine_version` **1.3.2.7** contro app **1.3.2.27**):
- 7 pericoli verificati (`rain`, `wind`, `thunderstorm`, `hail`, `heat`,
  `cold`, `snow`): **solo `thunderstorm`** ha osservazioni (n=963: hits 1,
  misses 21, false alarms 5, correct negatives 936 → `positive_labeled=22<60`,
  `feasible=false`, nessun POD/FAR/CSI pubblicato);
- 6 pericoli su 7 hanno `no_observation=963`: 5 per `no_station_in_province`,
  `hail` per `forecast_null:component_not_replicated_phaseB`;
- **nessuna soglia è validata statisticamente**.

### 8.6 Cattura di verifica disallineata dal motore corrente

`scripts/verification/risk_forecast_capture.py` si dichiara port del client
**1.3.0.53/54**: usa R2 con soglie pioggia 45/15/1 mm e raffiche 100/75/50
km/h, caldo 30/32/35/38 °C, freddo 0/−2/−5/−8 °C, temporale L3/L4 con
`rain>=3 & cape>=150` / `rain>=10 & cape>=300`, neve con
`freezing_level<=1400`, grandine `null`
(`component_not_replicated_phaseB`). Confronto su **22 casi soglia** con le
funzioni reali del client corrente (`verification_capture` nel JSON):

| Misura | Valore |
| :--- | ---: |
| Casi soglia confrontati | 22 |
| Mismatch `R2` | **7/22** |
| Mismatch di livello per pericolo | **12** (pioggia 4, caldo 3, gelo 3, vento 1, temporale 1) |
| Casi `null` nella cattura dove il client ha un livello (grandine) | 1 (`thunder_95_org`: cattura `null`, client `risk_hail=1`) |
| Pericoli pubblici del client non coperti dalla cattura | **6/13** (`snow_possible`, `freezing_rain`, `ice`, `freeze_thaw`, `extreme_cold`, `fog`) |
| Pericoli della cattura | 7 (`rain, wind, thunderstorm, hail, heat, cold, snow`) |

Esempi misurati: pioggia 25 mm/24 h → cattura L3, client L1 (soglia attuale
>20); pioggia 10 mm/24 h → cattura L1, client 0; raffiche 45 km/h → cattura 0,
client L1 (>40); caldo 36 °C → cattura L3, client L1 (≥35); gelo −9 °C
(pianura, Tmax 10) → cattura L4, client L2 (<−8); temporale codice 95 con
pioggia 3 mm e CAPE 800 ma shear nullo → cattura L3, client L2 (L3 solo
organizzato). Conseguenza: `risk_skill.json` è etichettato con la versione
dell'app ma misura i livelli di una logica vecchia.

### 8.7 Altre osservazioni

- `info_only` pioggia 1.320 casi; il badge informativo non alza nessun
  livello (verificato).
- `fog` domina il campione invernale (726/1.007 casi con complessivo ≥2):
  dipende dal campione (3 giorni) e dalla prevalenza di nebbia/visibilità
  bassa nel periodo; non è un giudizio sul peso del fenomeno.
- `snow_possible` non ha metrica dedicata: chi seleziona `risk_snow` non lo
  vede.
- Il file non contiene livelli di rischio: qualunque verifica esterna deve
  rieseguire il client (come fa `risk_audit_harness.mjs`).

---

## 9. Stato di validazione (§14)

| Ambito | Stato |
| :--- | :--- |
| Inventario pericoli, tabella unica soglie, mappe per pericolo (11 pubblici + 1 Sviluppo) | **COMPLETATO E VERIFICATO** (soglie lette dal client; 12/12 etichette; 26 opzioni; 1.836 casi misurati; 10 test .mjs esistenti verdi) |
| Rischio complessivo con fenomeno dominante (calcolo, ordinamento, etichetta) | **COMPLETATO E VERIFICATO** (coerenza ≥2 con massimo delle mappe 1.836/1.836; R2 1.836/1.836) |
| Separazione §6.1: 9 prodotti richiesti | **PARZIALMENTE IMPLEMENTATO** (6/9 indipendenti; Pioggia intensa e Vento+Raffiche accorpati; Grandine fuori dal complessivo) |
| Rischio complessivo come massimo spiegato (componenti, altri fenomeni) | **COMPLETATO E VERIFICATO** (209/1.836 casi con ≥2 componenti ≥2; riga «Colore dovuto a… Altri rischi…») |
| Fenomeno dominante in forma strutturata/JSON | **IMPLEMENTATO MA NON VALIDATO** (in memoria/UI; `driverId='risk'` per pioggia/raffiche in 210/1.007 casi; nessun JSON) |
| Distinzione PERICOLO / ESPOSIZIONE / VULNERABILITÀ / RISCHIO | **PARZIALMENTE IMPLEMENTATO** (1 disclaimer in Fonti; mancano le 4 definizioni e i dati E/V) |
| Esposizione e vulnerabilità | **NON IMPLEMENTATO** (0 dataset) |
| Coerenza geografica e aggregazione documentata | **COMPLETATO E VERIFICATO** (306 punti/107 province; punto peggiore per pericolo; provincia > selected_point in 180/642; dual 321/321 = max) |
| Percentile, area interessata, distribuzione interna | **NON IMPLEMENTATO** |
| Coerenza della cattura di verifica col motore corrente | **NON IMPLEMENTATO** (7 mismatch R2, 12 mismatch livello, 6/13 pericoli mancanti) |
| Validazione statistica delle soglie (POD/FAR/CSI) | **BLOCCATO DA DATI MANCANTI** (solo thunderstorm osservato, 22<60 positivi; 6/7 pericoli senza osservazioni) |
| Modifica HTML/UI | **NON IMPLEMENTATA** (proposte in `RISK_METHODOLOGY.md` §9) |
| **Sintesi intervento 6** | **PARZIALMENTE IMPLEMENTATO** (deliverable, audit, JSON, test; nessuna modifica a HTML o codice applicativo) |

---

## 10. Riproduzione

```text
python -m scripts.quality.risk_audit --out docs/RISK_METHODOLOGY.json
python -m pytest scripts/tests/test_risk_audit.py -q --capture=sys
node --check scripts/quality/risk_audit_harness.mjs
```

L'audit è deterministico (due esecuzioni sugli stessi input producono lo
stesso file: 119.293 byte, sha256
`5ca9c9e5516bdf3499590eadf8fa5841d76cc6ad5874a3f34c6fa4af2f67dbbe`),
richiede `node` (stesso requisito dei test `.mjs`) e non usa la rete.
