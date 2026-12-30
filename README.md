# MeteoRisk Light — dashboard meteorologica statica-first

Dashboard meteorologica statica-first per l'Italia: radar delle tempeste (DPC),
satellite EUMETSAT e dati Open-Meteo, servita interamente da GitHub Pages — nessun
back-end applicativo, nessuna dipendenza runtime oltre agli asset statici.

Repository: https://github.com/meteoriskitalia-netizen/MeteoRisk-Light-v2

## Versione attiva: 1.3.2.7 (BUILD 270, 2026-12-20)

Fonte di verita' della release corrente: `VERSION` (`VERSION=1.3.2.7`, `BUILD=270`,
`DATE=2026-12-20`, `APP_FILE=mri-light-1.3.2.7.html`) e `sw.js` (`CACHE_NAME = 'mri-1.3.2.7'`).
Il changelog dettagliato della release corrente e' nel campo `NOTE=` di `VERSION`
e nel changelog in-app; il README non viene aggiornato a ogni bump. Le sezioni
sotto sono **storico** fino alla 1.3.0.71 e non descrivono piu' la release attiva.

## Storico: release 1.3.0.71 e precedenti (non piu' attive)

- File applicativo: `mri-light-1.3.0.71.html` (`APP_VERSION = '1.3.0.71'`; changelog in-app) + `sw.js` (`CACHE_NAME = 'mri-1.3.0.71'`, `TILE_CACHE = 'mri-tiles-1.3.0.71'`, `FRAME_CACHE = 'mri-frames-1.3.0.71'`) + `VERSION` (`BUILD=201`, `DATE=2026-11-24`).
- **1.3.0.69 — Centraline: indice completo, fallback al file completo, peso temporale, tre metodi di interpolazione** (bump da 1.3.0.68). **Server**: `scripts/stations/fetch_stations.py` aggiunge a `INDEX_EXTRA_FIELDS` le **13 colonne** che il client del campo centraline seleziona e che mancavano (`rain_3h_mm`, `gust_max_3h_ms`, `wind_mean_3h_ms`, `wind_mean_30m_ms`, `gust_max_30m_ms`, `temp_max/min` 5m/30m/1h/3h). Il difetto misurato: «Pioggia cumulata + 3 ore» dava **0 stazioni usate su 0** mentre `latest.json` aveva `rain_3h_mm` su 3.827 stazioni. Misurato sul `data/stations/latest.json` di `main` (4.947 stazioni): **46 → 59 `station_fields`**, 1.857.420 → 2.107.888 B raw, **176.314 → 205.232 B gzip** (+28.918 B, +16,4%); il tetto passa da 204.800 a **245.760 B (240 KiB)**, margine 40.528 B (il vecchio tetto veniva sfondato di 432 B e l'indice sarebbe degradato a `name_omitted`). I campi della **giornata** (`temp_max_day_c`, `temp_min_day_c`, ore del picco, `temp_day_partial`) **non** entrano nell'indice: non esistono in `latest.json` (0/4.947) e vivono nel blob `daily_series.json`. Nuovo `scripts/tests/test_station_field_index.py`: legge `STATION_FIELD_FIELDS` dall'HTML attivo, costruisce l'indice con la funzione del server e **fallisce** se un campo del client manca o se un campo del blob finisce nell'indice. **Client**: tre stati onesti del messaggio (assente da entrambi i file / assente nell'indice ma presente in `latest.json` → caricamento on-demand con cache e merge delle sole chiavi assenti / presente ma senza valori + `*_null_reason`); **peso temporale** `w = 1/(d²+1)·exp(-età/τ)` al posto del filtro secco a 90 minuti (età massima e τ: pioggia/vento/raffica 180/45, temperatura/rugiada/umidità 360/120, neve 720/240 — SCELTE INGEGNERISTICHE, non una taratura), con finestra e orari reali (`*_window_end`), età mediana e invariante dei conteggi nella riga di stato; **tre metodi** `#stationfield-method` (local k=12/25 km, full k=16 senza cutoff con 58.112/58.112 pixel di terra dipinti, contour con isolinee marching squares e livelli per variabile); legenda con **una etichetta per banda visibile**; **neve senza zeri**; selettore variabile a 9 voci (rimosse direzione vento, pressione di stazione, livello idrico); popup rigenerato al cambio parametro. Costi misurati (realm normale): local 105-121 ms, full 203 ms, contour 193 ms + 24 ms di isolinee.
- **1.3.0.68 - Temperatura delle centraline: gate di plausibilità fisica, massimo giornaliero riparato, Pro «oggi» dal blob** (bump da 1.3.0.67). Il caso reale: il blob del 2026-11-23T21:31Z pubblicava `temp_max_day_c = 52,0 °C` per Palma di Montechiaro (`dpcn-sicilia:37.20139,13.76111`) con istantanea 14,8 °C. Nuovo `scripts/stations/temp_qc.py` (condiviso): si scarta un campione se `|dT| > 3,0 °C` **e** `|dT|/dt > 6,0 °C/h` rispetto all'ultimo campione accettato (SCELTA INGEGNERISTICA dichiarata: il föhn a +4 °C/h passa, il salto da sensore rotto no; oltre 3 h di buco il rate non è valutabile). Il fetcher usa come **ancora** l'ultimo campione sano del blob giornaliero *prima* della finestra (`--baseline`), perché la finestra di 180 minuti può cominciare dentro il guasto (misurato: primo campione 43,1 °C, istantanea 40,5 °C; con l'ancora 14,8 °C). `build_daily_series` azzera i punti incoerenti, ricostruisce i bucket orari che si discostano di oltre 15 °C dai punti e li elimina se tutti i punti dell'ora sono scartati. Misurato sul blob reale: massimo **52,0 → 27,5 °C**, zero stazioni sopra 30 °C, **171/5.158** stazioni con almeno un campione scartato; sul payload live 10 campioni su 5 stazioni, massimo istantaneo 25,7 °C e `temp_max_3h` 19,5 °C (senza ancora 40,5 e 42,9). Client Pro: la finestra `day` di `tmax`/`tmin` legge da `stationsDailyLoad()` (non da `latest.json`, dove i campi non esistono), mostra «carico la giornata...» finché il blob non arriva e si ridisegna; ora del picco, `temp_day_partial` e `temp_day_coverage_frac` dal record del blob. Test: `test_station_temp_qc.py` (9 casi), `test_station_field.mjs` 128 controlli / 0 falliti; il fixture del record duplicato resta a 250 K (il fetcher per la temperatura tiene il **gruppo** con il ref più recente, quindi il gate non scarta il tratto nuovo) e `test_station_daily_buckets` usa un bucket plausibile invece di 49-51 °C, che il nuovo gate ricostruirebbe correttamente.
- **1.3.0.67 - Simple: centraline con massima/minima della giornata, umidità e finestra selezionabile** (bump da 1.3.0.66). Il layer «Centraline» della Simple passa a **8 variabili** (temperatura, massima, minima, umidità relativa, pioggia 1 h, pioggia 3 h, vento medio, raffica) più un selettore **finestra** (`oggi (dalle 00:00)`, `1 ora`, `3 ore`), disabilitato con il motivo per le variabili istantanee. Finestre 1 h/3 h da `data/stations/latest.json` (`temp_max_1h_c`, `temp_max_3h_c`, `temp_min_1h_c`, `temp_min_3h_c` + coperture), giornata da `data/stations/daily_series.json` (`temp_max_day_c`, `temp_min_day_c`, `temp_max_day_hour`, `temp_min_day_hour`, `temp_day_coverage_frac`, `temp_day_partial`), caricato solo quando serve: in `latest.json` e `index.json` quei campi **non** sono pubblicati. Se un campo manca non viene disegnato nulla e la nota lo dichiara. Legenda con unità, scala, N stazioni usate, copertura media e ora del picco. Confronto con la Pro a parità di stazione e campo: 7/7 valori identici. Simple: 93.304 byte raw / 28.890 gzip.
- **1.3.0.66 - Client centraline ALLINEATO al server .61/.65**: la 1.3.0.65 aveva `BUILD=195` e `VERSION=1.3.0.65` ma `APP_FILE` restava `mri-light-1.3.0.62.html` e l'HTML non era stato toccato (misurato: `e3da638f` modifica solo `VERSION`), quindi le finestre termiche esistevano solo lato server. Questa release porta nel client: selettore Finestra con 5 min / 30 min / 1 ora / 3 ore / 6 ore / 24 ore / oggi (dalla mezzanotte), SEMPRE abilitato con la temperatura dove la finestra e' una media (`temp_mean_*`), con la nota esatta quando la media non e' pubblicata e i motivi del server (`temp_5m_null_reason`, `series_too_coarse_for_5min`/`_30min`, `coverage_below_50pct`) letti e tradotti; `tmax`/`tmin` con `temp_max_*`/`temp_min_*` e la GIORNATA (`temp_max_day_c`, `temp_min_day_c`), ora del picco (`temp_max_day_hour`: riga di stato `max 18,2 °C alle 14:00`) e `temp_day_partial`; umidita' relativa, punto di rugiada, neve al suolo (cm) e vento/raffica a 30 min; direzione del vento, pressione di stazione e livello idrico ESCLUSI con motivo scritto. Morbidezza: K 8->12, fade 8->14 km, supersampling x2 con media a box in premoltiplicato, tent 3x3 solo su RGB, maschera riapplicata, `image-rendering: auto`; misurato T2m 44,3 -> 156,1 ms e granulosita' 0,478 -> 0,418 °C (-12,5%), pioggia 3 h 42,5 -> 175,3 ms e 0,033 -> 0,029 mm (-12,7%). Grafico: niente piu' `await dailyP`, popup aggiornato all'arrivo del blob, `serie iniziata da N osservazioni`, blob letto raw-first. Deploy: `curl --compressed` e `::warning::` se il blob non si recupera. Test: `_app_path.mjs` (27 test che aprivano `mri-light-1.2.4.101.html` ora girano davvero: 9 PASS / 28 exit 1 -> 27 PASS / 12 exit 1), `test_station_field.mjs` 122 controlli, nuovo `test_stations_chart.mjs` (5 rossi sul pristino). I fallimenti residui sono elencati nella sezione qui sotto.

### Fallimenti residui della suite `.mjs` (misurati sulla 1.3.0.66)

I 27 test che aprivano `mri-light-1.2.4.101.html` erano **rossi per un motivo finto** (file inesistente, `ENOENT` prima del primo assert). Dopo `scripts/tests/_app_path.mjs` girano davvero e mostrano i difetti veri, **non corretti in questa release**:

| Test | Prima | Dopo | Causa del fallimento |
| :--- | :--- | :--- | :--- |
| `contract_dataset_loader` | exit 1 | exit 1 | dataset: `data/latest/meteorisk-points.json` ha 51 variabili orarie contro l'atteso del contratto |
| `test_color_coherence` | ENOENT | 1 fail | valore 0,4 -> `#7d93a8` (potenziale convettivo neutro) fuori dal contratto colore |
| `test_day_mapping` | ENOENT | 1 fail | il percorso DPC non usa `currentDay - currentDayOffset()` come indice calendario |
| `test_fm_webp_fastpath` | ENOENT | 1 fail | l'index-builder non pubblica `north/index.json` |
| `test_live_panel_gating` | ENOENT | 1 fail | `applyPublicEditionFeatureVisibility()` eseguita a parse-time, prima di `startApp` |
| `test_mobile_responsive` | ENOENT | 2 fail | manca `min-height: 44px` su `.tool-btn` e `.day-btn` |
| `test_player_fluidity` | ENOENT | 2 fail | riga toggle senza `.toolbar-row`; touch target non via `var(--touch-min)` |
| `test_public_storm_summary` | ENOENT | exit 1 | testo della sintesi cambiato (atteso diverso da «Ambiente favorevole.») |
| `test_radar_trails_forecast` | ENOENT | 4 fail | match del candidato piu' vicino entro 30 km, `distance_km`, `scRefreshMarkerIcons`, delegazione su `#sc-phenomena` |
| `test_sciaudit` | ENOENT | 5 fail | soglie LCL/CAPE stagionali e canali SRH 0-1 km non piu' nel codice |
| `test_stations_v2` | ENOENT | 19/57 | etichette della serie (testo cambiato in 1.3.0.8+) e asse della rosa del vento (1.3.0.17): il test codifica l'UI precedente |

Nota: `test_app_mode_selector.mjs` e' un test in corso di modifica di un'altra sessione (staged, fuori sincrono con l'html) e non e' contato qui.

- **1.3.0.62 - Simple: linguette, giorno con le sue ore, ricerca comune, radar Universal Blue e switch relativo** (bump da 1.3.0.60; `1.3.0.61`/`BUILD=191` era in pubblicazione da un altro agente, quindi si usa il BUILD libero successivo). Card provincia con tre linguette (`3 giorni` default, `7 giorni`, `Ora per ora`): una sola sezione visibile, misurata a 390×844 in 282 px (3 giorni) e 495 px (7 giorni + 24 ore) senza scroll interno né overflow orizzontale. Striscia a 7 giorni cliccabile (`role=button`, `tabindex=0`, Enter/Spazio, `title`, `aria-pressed`): il giorno attivo è evidenziato e sotto compare la tabella oraria di quel giorno con la data (`Ore di martedì 24/11`); i giorni 3-6 mostrano il messaggio dichiarato «Orari non disponibili per questo giorno: il dataset copre le prime 72 ore» e zero righe, perché `simple_hourly.json` copre 72 ore (24+24+24 su 107/107 province). Ricerca comune on-demand nell'header con geocoding Open-Meteo (`countryCode=IT`, GeoNames CC BY 4.0): click → mappa centrata sul comune e **previsione della provincia** che lo contiene (dichiarato nel banner), fallback locale sulle 107 province se l'API non risponde, «Nessun comune trovato» altrimenti. Radar ricolorato nel browser con la palette Universal Blue a 13 stop identica alla Pro (`RADAR_DBZ_SCALE`, `VMI dBZ = R×60/255`, `R<25` → trasparente) e legenda dBZ con mm/h equivalenti; il test `test_radar_palette_shared.mjs` fallisce se le due palette divergono. Switch Pro/Semplice/Sviluppo con percorsi **relativi** (`../`, `../?dev=1`, `simple/`) e link duplicati rimossi. Simple: 73.874 byte raw / 23.494 gzip.
- **1.3.0.60 - Campo osservato dalle centraline nel pannello LIVE**: quinto toggle (`#live-toggle-stationfield`, subito dopo Centraline) con legenda `#live-stationfield-box`: variabile (temperatura 2 m, pioggia cumulata, vento medio, raffica massima) e finestra (1 h, 3 h, 6 h, 24 h). `renderStationFieldOverlay()` interpola i valori osservati su un frame Mercator `W=256` (`computeContinuousFrame`) con la maschera terra delle province (`rasterLandMask`, GeoJSON esplicito) e un indice a bucket da 0,1° su array piatti: k=8, raggio 25 km, peso `w = 1/(d²+1)`, opacità `235 × clamp((25 − d_k)/8, 0, 1)`; fuori dal raggio, sul mare e fuori dalle province il pixel resta trasparente. Pane `stationFieldPane` z 405, `pointerEvents: none`, `L.imageOverlay(..., {opacity: 0.85, interactive: false})`, cache `{var, window, generated_at}`. Costo misurato del raster (realm normale, 256×227, punti sintetici): **51 ms** con 8.536 punti, **41 ms** con 3.472 (densità di una giornata reale). `stationsNormalize` conserva i campi reali `rain_1h_mm`/`rain_3h_mm`, `wind_mean_1h_ms`/`wind_mean_3h_ms`, `wind_max_3h_ms`, `gust_max_1h_ms`/`gust_max_3h_ms` con le rispettive `*_coverage_frac`: una stazione con copertura < 0,5 o osservazione più vecchia di 90 min non entra. Le finestre 6 h/24 h vengono da `data/stations/daily_series.json` (branch `stations-daily`, schema **`stations-daily-series/2`**, 5.157 stazioni, 17,77 MB) e sono disponibili **solo** se il campo c'è e almeno una stazione ha la finestra completa (`rain_6h_partial` false su **815/4.000** (20:00Z); `rain_24h_partial` true su **4.000/4.000**; `wind_6h_partial` e `wind_24h_partial` true su **1.560/1.560**), quindi oggi 6 h pioggia è selezionabile mentre 6 h vento e tutte le 24 h restano **disabilitate con il motivo**. `stationsDailyLoad` accetta ora lo schema `/2` (prima lo rifiutava: la serie giornaliera e le finestre lunghe non erano leggibili). Colori: temperatura sulla scala `temperature_2m` del registro (42 bande, la stessa delle mappe), pioggia 1 h/3 h su `precipitation` (0-50 mm, prima banda trasparente), 6 h su `precipitation_6h` (legenda ritagliata a 0-30 mm), vento/raffica in classi 5/10/15/20/25 m/s (Bft 3/5/7/8/10, **SCELTA INGEGNERISTICA**) con gli RGB della rampa `wind`. Percentili misurati sullo snapshot `latest.json` **2026-11-23T19:50:32Z** (5.000 stazioni, **non** una climatologia): temperatura n=3.431 p50 7,8 · p90 13,5 · p99 17,9 · max 43,1 °C; pioggia 1 h n=3.974 p99 1,53 · max 7,6 mm; pioggia 3 h n=3.727 p99 4,2 · max 13,6 mm; vento medio 1 h n=1.617 p50 0,9 · p90 3,5 · p99 8,2 · max 17,5 m/s; raffica 1 h n=343 p50 3,5 · p90 9,86 · p99 18,7 · max 20,7 m/s. Test: nuovo `scripts/tests/test_station_field.mjs` (63 controlli: IDW a mano su 3 punti, cutoff → alpha 0, maschera terra, copertura < 0,5, selezione campo per variabile/finestra, parzialità del blob, 6 h senza blob disabilitata), misurato in fallimento sull'html 1.3.0.57 pristino (exit 1).
- **1.3.0.59 - Vista Simple `/simple/`, selettore Pro/Semplice/Sviluppo e payload orario compatto**: release pubblicata su `main` dal commit `3874487c` (`mri-light-1.3.0.59.html`, `BUILD=189`, `simple/index.html`, `scripts/simple/build_simple_hourly.py`, `data/latest/simple_hourly.json`, deploy di `/simple/` nei workflow). **Non prodotta in questa sessione**: qui è registrata solo per continuità dello storico, i cui dettagli sono nel commit.
- **1.3.0.57 - Override manuale del layer province e tooltip su tutta l'app**: nuovo switch `#switch-provinces` accanto a Colori: `riskLayerPaintAllowed()` (`isRiskProductActive() || riskLayerOverride`) entra nei gate di `updateMapColors`, `updateMarkerSelection` e `restyleBorderOverlay`, mentre `updateRiskBadges`, `renderLegend` e `fmHideRiskOverlays`/`fmRestoreRiskOverlays` restano legati al prodotto (nessun badge e nessuna legenda fuori dai rischi, nessun `map.removeLayer`). `syncContextualToggles` nasconde lo switch nel prodotto rischi, `syncMetricSelectEnabled`/`onMetricSelectChange` riabilitano la metrica con l'override, `hydroPaintSignature` include `riskLayerOverride`. Tooltip: 60 controlli statici e 12 generati dal codice (`mriTip`), 18 link esterni con `Apri <dominio> in una nuova scheda`, `role=button`+`tabindex`+Enter/Spazio su `.fm-close` e sui due `.fl-title`. Test: nuovo `scripts/tests/test_tooltips_coverage.py` (MISURATO 60 controlli senza `title` sull'html 1.3.0.55, 0 sul 1.3.0.57) e nuovo `scripts/tests/test_risk_layer_override.mjs` (12 assert); `test_risk_layer_product.mjs` aggiornato a `riskLayerPaintAllowed`.
- **1.3.0.55 - Caption senza Blitzortung, bordi provinciali, 23 tooltip, master delle strutture convettive, AFA con crocette**: la didascalia della timeline sincronizzata non nomina piu Blitzortung (`isLightningActive` vero solo con almeno una sorgente abilitata, nessun fallback a una sorgente spenta, gate anche in `updateSyncCaption`). I confini provinciali si spengono fuori dal prodotto «Rischi» (ramo `!isRiskProductActive()` in `restyleBorderOverlay` dopo `isSelected`: la provincia selezionata resta azzurra; nessun `removeLayer`). 23 pulsanti e linguette hanno il tooltip `title`. `enableLinkedScProducts()` accende traccia/forecast/fenomeni prima di `refreshLiveSupercells()` nel master del pannello LIVE. Motore satellite: `apply_afa_texture`/`afa_to_webp` disegnano crocette scure **solo** sui pixel attivi (alpha identico, buchi non riempiti) e `texture_version` in `afa_meta` rielabora dal disco i 25 slot gia' pubblicati; legenda AFA con swatch a crocette e testo esplicito. Test: `scripts/tests/radar_engine/test_afa_texture.py` (6 casi) e `scripts/tests/test_caption_borders_tooltips.mjs`, entrambi misurati in fallimento sul 1.3.0.54 pristino.
- **1.3.0.54 - La mappa dei rischi appartiene al prodotto «Mappa dei rischi»**: `riskLayerAllowedFor(productId)` (pura, `true` solo per `rischi`) e `isRiskProductActive()` sono l'unica fonte di verita'. Il gate `!isRiskProductActive()` sta in `updateMapColors` (primo controllo: poligoni neutri `#334155` con `fillOpacity 0`, `opacity 1`, `weight 0`, nessun `map.removeLayer`, quindi hover e clic provincia invariati), `updateMarkerSelection` (clic provincia = secondo pittore), `updateRiskBadges` (subito dopo `clearRiskBadges`) e `renderLegend` (`#legend-container` nascosto fuori dal prodotto, ma non quando lo usa il layer Criticita DPC o l'embed radar). `syncProductUI` chiude con `updateMapColors()`, `hydroPaintSignature` include `activeProductId`, `syncContextualToggles` nasconde lo switch «Rischi» e `toggleForecastMaps` ridipinge alla chiusura. CAMBI DICHIARATI: senza prodotto (o con un altro prodotto) la mappa e' neutra, lo switch e la legenda rischi spariscono. Test: nuovo `scripts/tests/test_risk_layer_product.mjs` (misurato exit 1 sul 1.3.0.53 pristino, exit 0 sul nuovo).
- **1.3.0.53 - AFA attivo con legenda, palette DPC su Universal Blue, legenda precipitazioni**: i due pulsanti AFA (LIVE e Radar Player) usano `afaSlotIsoForUi()` (frame della timeline -> ultimo frame radar -> slot del pannello SC) invece del solo `scRadarData`: con il pannello SC vuoto il toggle non accendeva nulla. Stato coerente senza slot, retry del manifest satellite, opacita 0.85, legenda AFA con slot servito/`has_signal`/`active_pixels`, lessico «area con emissione ottica» e licenza CC BY 4.0 al posto di `AccessConstraints: none`. `dpcRecolorPixels` decodifica il valore per prodotto (`dBZ = R*60/255`, `mm/h = R*100/255`, `mm = R*200/255`, `°C = -70 + R*105/255`) e usa `RADAR_DBZ_SCALE` (Universal Blue) per la VMI; rampe dichiarate per SRI/cumulate/temperatura al posto della LUT a 4 bande su R grezzo; HRD resta senza ricolorazione (codifica non misurata). La legenda dBZ non e piu nascosta per DPC e dichiara asse del prodotto, mm/h equivalenti (Z=200·R^1,6), tile lossy e VMI come massimo sulla verticale. Test: nuovo `test_radar_palette_legend.mjs` (fallisce sul pristino), html/js, sw cache policy, radar 857. NON verificato: resa visiva su Pages prima del dispatch.
- **1.3.0.45 - AFA multi-frame static-first, radar DPC robustezza**: 25 slot WebP AFA su satellite-cache, manifest additivo (`sources.afa` + `afa_meta`), client senza WMS e senza secondo fetch, Player sincronizzato; radar-engine.yml con health check freschezza (soglia 20 min), timeout deploy 5 min e concurrency di workflow rimossa. La separazione delle code e l'`--existing-list` sullo slot parziale delle mappe NON sono state applicate: i due slot condividono run_id/path e il force-with-lease richiede serializzazione (dichiarato nel report). Test: AFA 5/5, radar 843, html/js 1 passed, node --check 9/9, sw cache policy OK. NON verificato: resa visiva su Pages prima del dispatch.
- **1.3.0.43 - Pannello LIVE e Radar: layer AFA attivabile, badge VORTEX identificabile**: nel pannello LIVE e nel Radar Player il layer AFA (Area di Formazione Attiva) e attivabile come livello selezionabile; il badge VORTEX e ora identificabile (etichetta dedicata) nei dati radar. Nessuna modifica al motore radar, ai workflow o agli html storici. Verifiche: node --check 9/9 blocchi inline, test_html_js_syntax 1 passed, pytest radar 822, 0 residui vecchia versione, coda VERSION byte-identica. NON verificato: resa visiva su Pages prima del dispatch.
- **1.3.0.42 - Rimozione 4 metriche ingannevoli dal selettore**: rimosse le opzioni wmaxshear, scp, ship, hslc dal selettore delle metriche (0 opzioni con data-newindex-metric="1" rimaste nell html); la logica di gating resta come fallback inerte. Nessuna modifica al codice radar o ai workflow. Verifiche: node --check 9/9 blocchi inline, test_html_js_syntax, pytest radar 822 passati. NON verificato: resa visiva su Pages prima del dispatch.
- **1.3.0.41 - 10 CAPPI sempre, AFA descrittore graduato, CREA WDA**: per decisione utente il `hail_gate` e disabilitato (`levels_when_implausible=full`): tutti i 10 CAPPI vengono scaricati in ogni run, costo 703,9 MB/giorno accettato. L AFA espone `activity_0_100 = 100*min(1, active_pixels/600)` con `activity_ref_px=600` (SCELTA INGEGNERISTICA NON TARATA, frame reale 14:35Z = 582 px): descrittore, NON componente SOI, tracking invariato. Aggiunti `import_crea_wda.py`, `join_crea_wda_provinces.py`, `docs/VALIDAZIONE_CREA_WDA.md` e il relativo test. HTML base 1.3.0.40 con DPC legenda sempre visibile, neve Bolzano e AFA nel LIVE. Verifiche: radar 822 passati (atteso), test_html_js_syntax, test_crea_wda_import, node --check 8/8. NON verificato prima del dispatch: resa visiva su Pages.
- **1.3.0.39 - Rischio generico con driver reale, criticita DPC con pattern ufficiali**: Fix A: il rischio generico usa il driver reale (etichetta `driverLabel` generica) invece di un valore fisso. Fix B: pattern DPC ufficiali con `ensurePatterns` corretto nei 3 pani (righe/puntini/pieno); verificato nel browser su 187 zone, 40 gialle + 3 arancioni per domani, CSS computed `url(#hydroStripe)`/`url(#hydroDot)` confermati. Solo client HTML: codice radar invariato. Verifiche: node --check 9/9, test_html_js_syntax e suite radar. NON verificato: resa visiva finale su Pages prima del dispatch.

## Storico: release 1.3.0.37 e precedenti (non piu' attive)

- File applicativo: `mri-light-1.3.0.21.html` (`APP_VERSION = '1.3.0.21'`; changelog in-app) + `sw.js` (`CACHE_NAME = 'mri-1.3.0.21'`, `TILE_CACHE = 'mri-tiles-1.3.0.21'`, `FRAME_CACHE = 'mri-frames-1.3.0.21'`)
- **1.3.0.21 - Analisi sinottica disattivata e toggle OFF al boot**: rimossa la voce Analisi sinottica dal selettore prodotto (10 -> 9 opzioni), il pannello #synoptic-panel e le funzioni dedicate. Restano intatti Teleconnessioni e indici e la vista WebP sinottica SPERIMENTALE: gli helper condivisi synState, synEsc, synFmtIso e synFetch non sono stati toccati. Le frasi del bollettino #forecast-details sono byte-identiche. I toggle Traccia 2h / Forecast / Fenomeni / Grandine partono ora OFF come gli altri toggle del pannello LIVE (stati a false e classi statiche senza on); la logica di click e invariata. BUILD=149, tre cache del service worker rinnovate, vecchio html `mri-light-1.3.0.18.html` rimosso. Verificato: node --check 9/9 blocchi, test_html_js_syntax 1 passed, harness boot 8/8 toggle OFF. NON verificato: resa visiva nel browser.
- **1.3.0.18 - WebP sinottici sperimentali e AO CDAS osservato**: pubblicati 6 WebP reali da frame .om ECMWF (run 18/11 00Z, 962x482, 551.670 byte) su branch cache orphan `fm2-syn-webp` (7 file, dimensione costante) e mostrati in vista dedicata con didascalia run/valid time/lead e riga evidente «SPERIMENTALE — non validato, nessuna accuratezza misurata». Il motore fronti resta `development_only`: nessun POD/FAR/CSI, servono circa 97 eventi con verita indipendente. Aggiunto AO CDAS 1000 mb come serie OSSERVATA NOAA CPC in Teleconnessioni (grafico SVG inline, baseline 1979-2000, public domain con attribuzione, 28.078 punti, media 120 gg 0.5419); NON chiamato NAM, profilo 10hPa dichiarato fino al 17/03/2026 con `null_reason`. Nuovo workflow `experimental-products.yml`, due produttori e due test. BUILD=148, tre cache del service worker rinnovate, vecchio html `mri-light-1.3.0.17.html` rimosso. NON verificato: resa visiva nel browser interno (Edge vietato) e run GitHub Actions dei nuovi job.
- **1.3.0.15 - Blocchi TM90 visibili e finestre teleconnessioni per famiglia**: all attivazione del layer sinottico la mappa fa fitBounds sui 3 blocchi TM90 reali e alla disattivazione torna alla vista salvata; tratto azzurro 4 px tratteggiato con etichetta lat/lon a meta blocco e pulsante Torna all Italia. Simboli frontali convenzionali solo se il JSON emette kind=front (0 fronti oggi, nessun simbolo inventato, nessun raw_field disegnato). Finestre teleconnessioni per famiglia con cicli fisici: QBO/ENSO/PNA 5 anni, AMO storico 1856-oggi, NAO/AO 12 mesi, SSW timeline di 45 eventi 1958-oggi; default automatico per famiglia, nomi leggibili e significato italiano per le 22 serie, PNA DJF evidenziato, zero richieste di rete nuove. BUILD=145, tre cache del service worker rinnovate, vecchio html mri-light-1.3.0.14.html rimosso. NON verificato: resa visiva nel browser interno (Edge vietato) e run GitHub Actions del dispatch Pages.
- **1.3.0.14 - Feature sinottiche sulla mappa e vista teleconnessioni 30 giorni**: Feature sinottiche (blocchi TM90 validati) disegnate sulla mappa Leaflet; rimossi SVG astratti e grafici teleconnessioni duplicati dal pannello sinottico; vista 30 giorni per le teleconnessioni. Solo i blocchi TM90 con geometria valida sono disegnati come polilinee sul pane `synopticPane` della mappa Leaflet (toggle spento di default, caricamento lazy); i `raw_field` non calibrati restano testo e sono contati nella legenda. Rimosse le card SVG/barre e i 22 grafici teleconnessioni duplicati dal pannello sinottico: le serie vivono solo nel prodotto Teleconnessioni, con selettore Completa / Ultimi 30 giorni senza richieste di rete. Nessun poligono, simbolo frontale, colore o dato inventato; la legenda legge fonte e licenza dal JSON. BUILD=144, tre cache del service worker rinnovate, vecchio html mri-light-1.3.0.13.html rimosso. NON verificato: resa visiva nel browser interno (Edge vietato) e run GitHub Actions del dispatch Pages.
- **1.3.0.13 - Schede NAM/ITCZ unificate alle immagini NOAA**: Schede NAM/ITCZ unificate alle immagini NOAA con licenza; rimossi duplicati e testi di degrado ridondanti. Schede di degrado duplicate rimosse; restano intatte le 22 serie, gli URL CPC, il retry 404 e il gate .map-card. BUILD=143, tre cache del service worker rinnovate, vecchio html mri-light-1.3.0.12.html rimosso. NON verificato: resa visiva nel browser interno (Edge vietato) e caricamento di rete delle immagini NOAA CPC.
- **1.3.0.12 - UI teleconnessioni, mappe NAM/ITCZ, copy data/climate, cooldown e radar-3d**: retry UNA sola volta su HTTP 404 con cache-buster (`?cb=timestamp`) dopo 1500 ms e `.map-card {display:none}` con `activeProductId='teleconn'` (misura nel browser interno: `none` / altezza 0). Due mappe di contesto NOAA CPC public domain nella sezione Teleconnessioni, con didascalia e attribuzione obbligatorie: vento zonale medio 60°N a 10 hPa — NON è l'indice NAM (aggiornamento giornaliero, nome file costruito per stagione) e posizione ITCZ/ITF (aggiornamento **DEKADALE**, non giornaliero). Nessun valore numerico estratto dalle immagini, nessuna attività solare; NAM e ITCZ restano `RICHIEDE TOKEN` / `NON VERIFICATO` come serie nei dati. `radar-engine.yml` e `update-weather-data.yml` copiano ora `data/climate` in `_site` per fermare i 404 transiente di `teleconnections.json`. Fix cooldown: liveness probe opt-in di una richiesta su `check_model_runs.py` e `check_best_match.py` (35/35 mirati + 8/8 nuovi), con test dedicato. Fix radar-3d (`mkdir -p "$RUNNER_TEMP/timings"`) già su main, mantenuto. **Buchi NON risolti e dichiarati**: tracking con `confidence: low` (A/B con gate contestuale rifiutato: reliable 41,5→47,0% ma `id_switch` 0,351→0,495 peggiora); SOI descrittori a zero non risolto (gate non morde, `soi_v2` non validato non toccato). BUILD=142, tre cache del service worker rinnovate, vecchio html 1.3.0.11 rimosso.
- **1.3.0.11 - Fix radar-3d, teleconnessioni QBO/AMO/PNA/SSW e grafici fuori mappa**: fix del job separato `radar-3d` (12 failure consecutivi dal 18/11): aggiunto `mkdir -p "$RUNNER_TEMP/timings"` prima del `tmark`, perché il redirect falliva su un runner fresco e `set -e` interrompeva lo step in meno di 1 s prima del guard; push e lease invariati. Con Sviluppo OFF la voce «Ambiente favorevole a convezione organizzata» sparisce da testo e `title` del badge nel riepilogo rischi, non solo dalla lista; colori, soglie e calcolo invariati. Produttore teleconnessioni ampliato con QBO 30/50 hPa (NOAA CPC, m/s, solo blocco ORIGINAL DATA), AMO (NOAA NCEI ERSSTv5, °C), PNA daily con filtro `lead==0` **e** `member==0` e timeline SSW storica CSL/SSWC (Butler et al. 2017, doi 10.5194/essd-9-63-2017; definizione Charlton & Polvani 2007). **Nessuna attività solare.** Nuova voce separata «Teleconnessioni e indici» nel selettore prodotto, fuori dall'«Analisi sinottica», con grafici SVG inline e interpretazione per l'Italia; legge `data/climate/teleconnections.json` in lazy (zero richieste al boot). NAM 10 hPa = `RICHIEDE TOKEN`, ITCZ = `NON VERIFICATO`, entrambi mostrati come «non disponibile — motivo». `deploy-pages.yml` copia ora `data/climate` in `_site` (`teleconnections.json` era 404 su Pages). Test: radar 661 passati, teleconnessioni 14, sinottici 12, stazioni 35 passati + 1 skipped. NON verificato: resa visiva/overflow nel browser interno se disconnesso, run GitHub Actions del job radar-3d e del dispatch Pages, validazione scientifica delle nuove serie su eventi italiani. BUILD=141, tre cache del service worker rinnovate, vecchio html 1.3.0.10 rimosso.
- **1.3.0.10 - Archivio predizioni e backfill di validazione 3D**: archivio predizioni severe ADDITIVO su branch cache orphan `predictions-archive` (blob per giorno, retention 365 giorni, commit senza parent e push con `--force-with-lease`), costo MISURATO 818.809 byte/giorno = 298,9 MB/anno; il registro a 30 giorni su main resta invariato. Backfill 3D: 20 file derivati in `data/validation/backfill_3d` (939.079 byte, 88 righe, 77 positivi AFA / 11 negativi). Gate >=60/60 NON raggiunto: mancano 49 negativi; nessun POD/FAR/CSI calcolato o pubblicato. BUILD=140, tre cache del service worker rinnovate, vecchio html 1.3.0.9 rimosso. NON verificato: run GitHub Actions dei nuovi job, validazione TM90, gate di validazione non raggiunto, retest completo non eseguito.
- **1.3.0.9 - Produttore sinottico**: nuovo `scripts/synoptic/` che scrive `data/radar/synoptic.json` con blocco TM90 da geopotenziale 500 hPa (soglia citata Tibaldi-Molteni 1990) e campi grezzi non calibrati come `raw_field`; nessun simbolo frontale inventato e nessun dato simulato. Nuovo workflow `synoptic.yml` (cron 12:23 UTC + dispatch) che commetta SOLO il JSON con gate scientifico e dispatch di deploy-pages. BUILD=139, tre cache del service worker rinnovate, vecchio html 1.3.0.8 rimosso. NON verificato: run end-to-end GitHub Actions, sintassi bash, resa visiva in browser e validazione TM90 su eventi italiani.
- **1.3.0.8 - Unificazione consegne 1.3**: correzioni scientifiche allineate al codice; pannello di analisi sinottica con simboli costruiti solo da label presenti e grafici teleconnessioni NOAA etichettati come indice OSSERVATO (17 serie, filtro lead uguale a 0 e member uguale a 0); motori radar unificati con cache 3D e validazione 3D; serie giornaliera delle centraline servita da un solo blob vivo sul branch orphan stations-daily. Versione 1.3.0.8, BUILD=138, tre cache del service worker rinnovate e vecchio html rimosso. Nessun dato simulato. NON verificato: resa visiva in browser interno ed esecuzione end-to-end su GitHub Actions.
- **1.3.0.7 - Sette correzioni UI**: serie centraline con messaggio per 1 o 2 osservazioni raccolte oggi senza inventare punti; prodotto di default Mappa dei rischi; comando Evidenzia Zone a Rischio subito dopo il selettore prodotto; metriche Nebbia/Conv./Grandine nascoste e disabilitate fuori Sviluppo (7 voci visibili, 10 con Sviluppo); pannello criticita DPC compatto con dettagli chiusi e 3 badge separati sempre visibili; nota sui soli 3 rischi DPC spostata nel title; legenda dBZ per RainViewer/LibreWXR con la tabella ufficiale Universal Blue, nessuna palette inventata. Solo client, nessun motore e nessun dato simulato.

- **1.3.0.6 - Volume CAPPI come evidenza e centraline**: il volume CAPPI entra nel classificatore come morphology_organization per struttura con degrado esplicito a meno di 4 CAPPI, senza toccare soi, soi_v2 e rotazione; il pannello 3D viene rimosso dalla UI. Le centraline hanno serie giornaliera che si azzera a mezzanotte, curva NWP affiancata, tendina corretta, vento a 16 quadranti e nuovi campi reali pressione di stazione, raffica e neve, con idrometrico separato. Nessun dato simulato.


- **1.3.0.5 - Unione UI contestuale e Criticita DPC v2**: toggle radar/satellite e high-risk compaiono solo con il prodotto pertinente; nuova voce Mappa dei rischi con riga metrica visibile solo li; pannello Volume 3D con min-height 44px quando aperto. Criticita DPC v2: giorno dalla .day-selector globale, 3 rischi separati mostrati insieme, dati oggi e domani, rimossi dpc-alert-select e toggleDpcAlert. Classe grigia CONV_POTENTIAL_COLOR eliminata: il potenziale senza innesco ora e verde/Basso. Dati idro schema /2 con fetcher e test aggiornati. Nessun dato simulato.

- **1.3.0.4 - 6 fix tendine e viewer 3D**: radar e satellite sono toggle sempre visibili fuori tendina; il selettore prodotti ammette un solo prodotto attivo, un opzione per nessuno e spegne il precedente con il suo handler storico; Evidenzia zone a rischio e' un toggle visibile; La Caletta non e' piu nelle opzioni; la metrica si abilita solo con Rischio e nessun prodotto attivo; i prodotti di sviluppo compaiono solo con Sviluppo ON e si spengono se Sviluppo si spegne. Il pannello Volume 3D si apre davvero (flex-shrink corretto, 104 px invece di 14 px): con volume_available:false dichiara cappi_levels_lt_4 e 0 canvas, con true mostra i parametri per cella e le sezioni se presenti, con caricamento lazy. Nessun motore, palette o dato simulato toccato.

- **1.3.0.3 - UI a tendine, nebbia gated, Doppler degradato, viewer 3D lazy**: il controllo centraline e' una tendina a 6 parametri con grafico SVG e serie accumulata in localStorage; metriche e prodotti sono tendine da 10 voci con tutti gli handler storici preservati. La nebbia colora solo le ore con score>=75, vento<=4 km/h e RH>=95 nella STESSA ora (grigio se nessuna); il Doppler con 0 feature mostra coverage_null_reason senza canvas; il viewer 3D legge volume.json su richiesta e dichiara cappi_levels_lt_4 senza costruire niente.

- **1.3.0.2 - A2/A3/A4/A5/A6/A7/A8 + ore future**: copertura Doppler e dettagli mai scritti come dato inventato (null_reason espliciti); volume valido protetto e path harness separata nel workflow; soglia WMAXSHEAR unificata a 800 e frase possibile mesociclone solo con Sviluppo attivo anche nei title; commento nebbia corretto. Mappa rischi del giorno 0 calcolata solo dalle ore correnti in poi (dalle HH:MM), giorni 1 e 2 integrali e invariati. 631 test radar engine, 0 failure.

- **1.3.0.0 â€” Doppler / mesocicloni / volume 3D**: couplets VRADH reali con Nyquist verificato e 4 stati onesti; tracking della firma rotante fra scansioni senza etichette di conferma; volume 3D dai 10 CAPPI DPC allineati pubblicato in `data/radar/volume.json`. Riepiloghi in `latest.json`, payload completi in `data/radar/doppler_analysis.json` e `mesocyclone_tracks.json`. Morfologia CAPPI separata dalla rotazione.
- **Revisione logica convettiva**: potenziale NWP e innesco temporalesco sono distinti. Sviluppo espone i badge di potenziale mesociclonico anche senza attivare Nuovi Indici. Il codice WMO identifica il fenomeno istantaneo e non richiede anche pioggia cumulata; il downburst riconosce anche i rovesci convettivi. Il detector a livello zero non produce piu' livelli artificiali.
- **Grandine e nebbia**: massimi giornalieri per dimensione/probabilita' grandine indipendenti dall'ora rappresentativa CAPE; precipitazione convettiva distinta dalla pioggia totale. Codici WMO 45/48 conservati anche senza T/Td e descritti come indice euristico non probabilistico.
- **Tracking e riepiloghi**: ora del sistema organizzato allineata al segnale; abbinamenti SOI-cella entro 10 km e solo sull'ultimo frame, con indicazione esplicita quando manca un'associazione.
- La .94 e tutte le release precedenti restano inalterate.

## Versione precedente: 1.2.4.94

- File applicativo: `mri-light-1.2.4.94.html` (`APP_VERSION = '1.2.4.94'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.94', date: '2026-11-15' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.94'`, `TILE_CACHE = 'mri-tiles-1.2.4.94'`,
  `FRAME_CACHE = 'mri-frames-1.2.4.94'`, `NETWORK_TIMEOUT_MS = 10000`, `INDEX_TIMEOUT_MS = 2000`,
  servito come `/sw.js` e copiato in `_site/sw.js` da `deploy-pages.yml`, `radar-engine.yml`,
  `update-weather-data.yml`).
- Contenuto della 1.2.4.94 (release sopra la 1.2.4.93) - **Organizzazione del temporale in tre livelli (solo testo)**. Solo client: nessuna modifica a `scripts/`, dataset, renderer, motore radar o al calcolo di CAPE/shear/SRH/SCP.
  - **Il difetto**: il riepilogo diceva `senza organizzazione prevista` ogni volta che il bit unico `r.organized` era falso, cioe' senza un innesco nella stessa ora **e** `WMAXSHEAR >= 1000` oppure `SRH >= 100` con `CAPE >= 500`. Con shear 0-6 km 18-20 m/s e `WMAXSHEAR` 800-999 l'ambiente e' organizzato: la frase era falsa.
  - **La regola nuova (tre livelli)**: (1) meso vero, stessi gate di `detectMesocyclone` (CAPE/DLS/SRH/SCP) -> `con organizzazione (mesociclone possibile)` in Sviluppo e `con organizzazione (cella organizzata possibile)` con Sviluppo spento; (2) altrimenti almeno una fra **`WMAXSHEAR` 0-6 km >= 800 m2/s2** (Taszarek et al. 2017/2020: 800-1200 e' la fascia favorevole a celle organizzate), **shear 0-6 km >= 18 m/s** (DLS 15-18 m/s = convezione organizzata), **SRH 0-3 km >= 100 m2/s2** -> `con possibile organizzazione (ambiente favorevole)`; (3) altrimenti `senza organizzazione prevista`. Nessuna soglia nuova: sono quelle gia' nel progetto.
  - **Superfici aggiornate**: riepilogo sticky (`riskLevelLine` + `riskLevelImpact` con i valori `WMAXSHEAR`/shear/`SRH3` e le soglie), tooltip provincia (riga `Temporali: ...` con le soglie), badge (versione breve), riquadro `Colore dovuto a` (versione breve quando il colore lo decide un temporale), `title` del disco, `riskComponentLabel`, nota metodologica in Fonti & Metodologie. Se i due modelli non concordano la classe di testo e' la piu' forte dei due (meso > ambiente favorevole > senza organizzazione), sempre calcolata con i campi del suo modello.
  - **Misure (pagina servita, dataset 2026-11-15, 107 province, Sviluppo OFF)**: **prima 22 province** con `senza organizzazione` (12 con la frase del riepilogo, 10 con `senza organizzazione marcata` nel dettaglio dei temporali possibili), **dopo 0**. Dopo: **15** `con possibile organizzazione (ambiente favorevole)` nel riepilogo (RM, AV, CE, GR, LT, NA, OR, PZ, SA, SS, SU, TA, TP, VT, VV) + **11** con la stessa classe solo nel dettaglio (livello 1-2), **0** `mesociclone`. Delle 12 province che prima dicevano `senza organizzazione prevista`, tutte e 12 avevano almeno una gamba sopra soglia (10 `SRH >= 100`, 10 `shear >= 18`, 1 `WMAXSHEAR >= 800`).
  - **Misure pagina servita**: 0 eccezioni JS, 0 `console.error`, 0 overflow orizzontale a 1440x900 e 390x844; `node --check` su ogni blocco inline; `pytest scripts/tests/test_html_js_syntax.py -q` PASS; `yaml.safe_load` 3/3 workflow.
- Contenuto della 1.2.4.93 (release precedente, sopra la 1.2.4.92) - **Frasi delle aree senza tetto di 60 parole: contenuto completo**. Solo client: nessuna modifica a `scripts/`, dataset, renderer o motore radar.
  - **Il limite di 60 parole non era una regola utente**: era stato deciso nella 1.2.4.92. `italiaAreaSentence` non prova piu' sei varianti per rientrare nel budget: costruisce sempre la frase completa, con trend termico, importo neve, eccezione di quota e nota delle fasce.
  - **Ordine naturale dei pezzi**: cielo -> fenomeni -> fasce -> temperature -> gelate -> neve -> vento -> trend (`italiaAreaSentenceBuild`). Prima il vento stava fra temperature e neve e il trend era attaccato alla temperatura.
  - **Guardia diagnostica a 110 parole**: se la frase supera 110 parole viene scritto **una sola volta** un `console.warn` (non in UI) e il testo resta **integrale**; nessun taglio.
  - **Misure A/B (stessi oggetti `st` del dataset 2026-11-14T07:45Z, 18 frasi su 3 giorni)**: 6 frasi cambiano; 2 solo per l'ordine neve/vento (Nord e Centro Tirreno di oggi, 52 e 49 parole invariate) e 4 recuperano pezzi prima scartati. Oggi: Centro Adriatico 43, Sud 48, Sicilia **56 -> 63** (torna `con le minime piu' basse in montagna`), Sardegna 35. Domani Nord **66 -> 82** (tornano `Massime in calo di 3 gradi in montagna` e `1,4-7,0 mm eq`); Dopodomani Nord **60 -> 79** (tornano trend, importo neve e `fino a 990 m`); Dopodomani Centro Adriatico **59 -> 67** (torna il trend). Ordine verificato su Domani Nord: cielo 0, piogge 22, piu' piovoso 86, massime 125, gelate 188, neve 224, vento 302, trend 402.
  - **Misure pagina servita**: 0 eccezioni JS, 0 `console.error`, 0 overflow orizzontale a 1440x900 e 390x844; `node --check` 9/9 blocchi inline; `pytest scripts/tests/test_html_js_syntax.py -q` PASS; `yaml.safe_load` 3/3 workflow.
- Contenuto della 1.2.4.92 (release precedente, sopra la 1.2.4.91) - **Gelo non piu' esagerato; frasi delle aree riscritte (massime/minime comprese, gelate per fascia, quota neve per zona)**. Solo client: nessuna modifica a `scripts/`, dataset, renderer o motore radar.
  - **Badge gelo/caldo**: il livello usa il **punto reale piu' basso della provincia** (pianura/valle) per entrambi i modelli, non il punto "peggiore in ottica convettiva" (in inverno una cima a 1.800-2.300 m) ne' il minimo fra due modelli calcolato su punti diversi. Soglie invariate e simmetriche: gelo `0/-2/-5/-8 °C`, caldo `30/32/35/38 °C`; il livello 4 (**estremo**) e' riservato alle fasce sotto 800 m (in montagna il massimo e' 3). Il pannello e il tooltip dicono la temperatura e la soglia che hanno deciso il livello.
  - **Misure (dataset 2026-11-14T06:05Z, 107 province, Edge headless CDP)**: prima **10 province** con badge gelo (1 lieve, 4 moderato, 1 forte, **4 estremo**: BL -9,1, PN -8,8, SO -10,8, VB -12,9 °C, tutti da un punto di montagna; VB aveva la pianura a +6,6 °C); dopo **3 province**, tutte a livello 2 (BL -2,8 °C a 864 m, BZ -4,6 °C a 1.382 m, SO -4,2 °C a 1.661 m), **0 estreme**.
  - **Frasi delle 6 aree**: `Massime comprese tra X e Y °C` e `minime comprese tra A e B °C` (X/A minimo, Y/B massimo fra le fasce mostrate), con la posizione dell'estremo freddo solo se utile; gelate nominate solo per le fasce con minima <= 0 °C (`in pianura` / `nelle vallate` / `in montagna` / `ovunque`) e non piu' "solo in montagna" quando ne gelano due; quota neve calcolata **solo nelle ore con neve** (`snowfall_water_equivalent > 0`, freezing level - 500 m) e distinta per zona quando la forbice supera 400 m (altrimenti una quota "circa"). Budget di 60 parole per area; cielo, fenomeni e vento invariati. Nota metodologica aggiornata.
  - **Misure frasi (pagina locale, Edge headless CDP)**: le 6 frasi del giorno visibile contengono tutte "Massime comprese" e "minime comprese"; Nord 56 parole, Centro Tirreno 41, Centro Adriatico 43, Sud 48, Sicilia 56, Sardegna 35 (tutte <= 60); esempio Nord: `Massime comprese tra 11 e 16 °C, minime comprese tra −9 e 1 °C. Gelate nelle vallate e in montagna. ... Neve oltre 1500 m circa, 0,9 mm eq.`; 0 eccezioni JS, 0 overflow a 1440x900 e 390x844.
- Contenuto della 1.2.4.91 (release precedente, sopra la 1.2.4.90) - **Criticita' DPC sospende la colorazione dei rischi; riepilogo 7 giorni ancorato alla localita'**. Solo client: nessuna modifica a `scripts/`, dataset, renderer, motore radar o al blocco Accumulo SRT1 della 1.2.4.90.
  - **Sovrapposizione idro/rischi risolta**: con `#switch-hydro` ON i 107 poligoni provinciali passano a uno stile neutro (nessun riempimento di rischio, solo bordo sottile) e la legenda dei rischi mostra l'avviso `colorazione dei rischi sospesa: attivo il layer Criticita' DPC`; allo spegnimento i `fill` dei 107 path tornano **identici** a prima (confronto completo, non solo dei conteggi). Se metrica o giorno sono cambiati con il layer attivo lo stile viene ricalcolato. Badge provinciali e pannello laterale **non cambiano**. Lo stato e' salvato per layer, stesso schema di `fmHideRiskOverlays`/`fmRestoreRiskOverlays`.
  - **Riepilogo settimanale**: le 7 celle seguono la localita' selezionata. Un comune usa la sua serie se `weekly.json` la espone, altrimenti la **provincia che lo contiene** (`LOCAL_COMUNE_TO_SIGLA`, point-in-polygon sul GeoJSON o capoluogo piu' vicino: dati gia' in memoria) e l'intestazione dichiara `provincia di X (comune di Y)`; se la provincia non e' determinabile si usa l'area macro. Un capoluogo e il caso senza localita' restano **identici a prima**. Le 6 frasi nazionali restano **sempre** visibili con gli stessi numeri; `tendenza non disponibile` compare solo se `weekly.json` manca davvero, col motivo. Nessuna richiesta di rete aggiuntiva.
  - **Misure (Edge headless CDP, 1440x900 e 390x844)**: idro ON -> **187 path idro**, **1 solo fill** sui 107 provinciali (`#334155`), avviso in legenda; idro OFF -> **107/107 path identici** su fill/fill-opacity/stroke/stroke-width/stroke-opacity; 3 cicli ON/OFF + cambio giorno -> **0 eccezioni** e poligoni sempre neutri. Weekly: nessuna localita' -> celle RM (default); Roma -> identiche a default e ai valori RM; Milano -> valori MI; La Caletta -> valori NU con intestazione `Prossimi 7 giorni - provincia di Nuoro (comune di La Caletta)`; 6 frasi nazionali identiche; **1 sola richiesta** `weekly.json`; bloccato -> messaggio col motivo e 0 eccezioni. **0 overflow** orizzontale; `node --check` **9/9** blocchi inline.
- Contenuto della 1.2.4.90 (release precedente, sopra la 1.2.4.89) - **accumulo osservato dell'ultima ora (SRT1, Radar-DPC) nella linguetta Aree**. Solo client: nessuna modifica a `scripts/`, dataset, renderer o motore radar; le due sorgenti erano gia' pubblicate e nessuna parte della UI le usava.
  - **Il blocco**: `#acc-card` dentro `#fc-pane-aree` di `#forecast-details`, sotto la sintesi delle 6 macro-aree. Per ognuna delle 6 aree una riga con nome, `p50` e `max` in mm e una barra orizzontale su **scala fissa 0-30 mm** dichiarata a schermo (oltre 30 mm satura); intestazione con `valid_time` (`HH:MM UTC`), `window_h` e stato dell'eta' del file (`aggiornato N min fa`).
  - **Attribuzione e validazione**: riga esatta `Fonte: Radar-DPC SRT1 - Dipartimento della Protezione Civile, CC BY-SA 4.0`; riga `Accordo con le centraline: MAE <x> mm - n=<y>` con i numeri da `metrics` di `data/radar/accumulation_validation.json` (fallback ai campi `validation` di `accumulation.json`), sottoinsieme a finestra esatta 1 h quando `n > 0`, e nota in corsivo che SRT1 integra gia' una rete pluviometrica a terra.
  - **Solo millimetri**: nessuna soglia, nessun colore o parola di pericolo nel blocco.
  - **Degrado dichiarato**: 404 -> `Accumulo non disponibile (file mancante)`; rete fallita -> `Accumulo non disponibile (lettura non riuscita)`; JSON illeggibile -> `formato non leggibile`; file piu' vecchio di 30 minuti -> dati visibili con badge ambra `dato di N minuti fa`. Zero eccezioni in tutti i casi.
  - **Una richiesta per sessione**: due richieste in tutto (una per file), avviate alla prima apertura della linguetta Aree e messe in cache in memoria (`accLoadPromise`/`accState`), nessun polling.
  - **Misure (Edge headless CDP 157.0.4341.46, viewport esatto 1440x900 e 390x844)**: 6/6 aree con p50 e max identici al JSON e barre 2,3/73,2/66,1/75,5/0,0/7,9% sulla scala 0-30 mm; 2 richieste in tutta la sessione; 0 eccezioni JS e 0 `console.error` in 8 scenari; 0 overflow (documento 1440/1440 e 390/390, blocco 340/340 e 326/326, 0 elementi con scroll orizzontale interno); linguette Provincia e 7 giorni con lo stesso testo della 1.2.4.89 (917 e 1271 caratteri, 0 differenze); con Provincia attiva il blocco ha altezza 0 e `offsetParent` null.
- Contenuto della 1.2.4.89 (release sopra la 1.2.4.88) - **mesociclone ripristinato come etichetta e visibile solo in Sviluppo**. Solo client: nessuna modifica a `scripts/`, dataset, renderer, motore radar o al calcolo (`assessConvOrg` resta `level = o.meso ? 5 : 3`, `detectMesocyclone` e `calcSCPimproved` invariati).
  - **Etichetta Mesociclone**: dove `detectMesocyclone` e' vero la categoria livello 5 torna a chiamarsi `Mesociclone` in `riskR2Reason`, `riskComponentLabel`, `RISK_DEFS` (`mesoLabel`/`mesoTitle`), `riskLevelLine`, `riskLevelImpact`, riepilogo e legenda. Il testo dichiara sempre che e' un ambiente **previsto**, non osservato.
  - **Gate Sviluppo sul livello 5**: con Sviluppo OFF il livello mostrato e' cappato a 4 (rosso) in `getMetricValue` case `risk`, in `zoneRiskComponents`, nell'override di `computeAggregateForStore` e nel badge; la voce di legenda viola e' nascosta, le note statiche e la guida sono condizionate e la parola `mesociclone` non compare nel testo visibile (0 occorrenze misurate in legenda, legenda badge, guida, tooltip, riepilogo e `body.innerText`). Con Sviluppo ON il viola torna, la legenda riporta `Mesociclone` e il riepilogo dice `Mesociclone`.
  - **Cache dual**: `toggleSviluppo` azzera `dualAggCache` (e `modelStores.__dualAggCache`), altrimenti la cache per provincia+giorno+ora continuava a servire l'aggregato calcolato nella modalita' precedente e il cambio non si vedeva.
  - **Misure (Edge headless CDP, 1440x900 e 390x844, dataset live)**: OFF -> 5 province a livello 5 nella 1.2.4.88 diventano **0 viola**, le stesse 5 (CE, CS, FR, IS, SA) scendono a **livello 4 rosso**; distribuzione 1:9, 2:50, 3:27, 4:16, 5:0, senza dato:5 su 107. ON -> **5 viola** (CE, CS, FR, IS, SA) etichettate `Mesociclone`; distribuzione 1:3, 2:28, 3:59, 4:11, 5:5, senza dato:1. **0** eccezioni JS, **0** `console.error`, **0** overflow orizzontale. Le altre classi non cambiano: badge per provincia identici alla 1.2.4.88 in OFF e ON (0 differenze) e metrica Conv. identica su 107 province x 5 categorie. `node --check` 9/9 blocchi inline.
- Contenuto della 1.2.4.88 (release precedente, sopra la 1.2.4.87) - **mappa dei rischi: livello 5 solo con convezione organizzata coerente, badge vortici neutro e informativo**. Solo client: nessuna modifica a `scripts/`, dataset, renderer o motore radar; `sw.js` tocca solo le 3 var di cache, i workflow non cambiano (leggono `APP_FILE`).
  - **Livello 5 senza convezione organizzata osservata**: `assessConvOrg` assegnava il livello 5 al solo `SCP >= 1` anche con `detectMesocyclone` false. Misurato il 2026-11-13 sui 257 punti reali: 7 province a livello 5, di cui 2 (LT, OR) senza alcuna ora con `detectMesocyclone` vero; sulla pagina con i 50 punti virtuali erano 8 (in piu' RM). Ora il livello 5 richiede la stessa condizione di `detectMesocyclone`: restano 5 (CE, CS, FR, IS, SA), LT 5 -> 2 e OR 5 -> 3. Il testo del livello 5 e' `convezione organizzata con innesco nella stessa ora (ambiente favorevole NWP)`.
  - **Badge vortici neutro**: da `Vortici / tornado (potenziale NWP)` a `Ambiente favorevole a vortici (NWP)`, icona informativa, colore grigio-blu, livello sempre 1, e il badge non entra nel massimo che colora la provincia. Gate nella stessa ora: CAPE >= 500 J/kg, shear 0-6 km >= 20 m/s, SRH 0-3 km >= 100 m2/s2, LCL <= 1500 m (2500 m in stagione fredda) e temporale attivo (weather code 95-99 + pioggia > 0,1 mm/h). Pagina: 17 -> 8 province (tutte livello 1); 257 punti reali: 16 -> 8.
  - **Misure (Edge headless CDP, 1440x900 e 390x844)**: livello 5 da 8 a 5 province, badge vorticosi da 17 a 8, etichetta da `Vortici / tornado (potenziale NWP)` a `Ambiente favorevole a vortici (NWP)`; **0** eccezioni JS e **0** overflow orizzontale. Le altre classi non cambiano: pioggia 97, vento 102, temporale 49, grandine 22, downburst 11, nebbia 90, caldo/freddo 5, convezione organizzata 17. `node --check` 9/9 blocchi inline; `test_sw_cache_policy.mjs` PASS (2 FAIL solo per le icone PNG assenti nella copia temporanea).
- Contenuto della 1.2.4.87 (release sopra la 1.2.4.86) - **celle tracciate: soglia a 30 minuti e badge visibile fra 15 e 30; workflow senza nome html scritto a mano**. Due difetti misurati e riparati; solo client + i 3 workflow che copiano l'app in `_site`.
  - **Soglia di staleness a 30 minuti**: il 2026-11-13 alle 18:08:46Z `data/radar/tracks.json` aveva 16 minuti di eta', la costante `CELLS_STALE_MS` valeva 15 minuti -> `cellsStats.markers = 0`, riga `n/d`, nessuna cella disegnata. Il motore pubblica ogni 10 minuti e l'aggiornamento arriva con ritardo: con 15 minuti il layer si azzerava di routine. La costante unica e' portata a `30 * 60 * 1000`, senza duplicarla.
  - **Fra 15 e 30 minuti le celle restano**: stesso colore per dBZ, stesso contesto NWP nel popup, nessun filtro; badge VISIBILE nella legenda (`.cells-age-badge`, sfondo ambra) con `dato di N minuti fa`, e conteggio che riflette lo stato (`107 celle tracciate - 3 strutture organizzate - 66 fuori dalle aree previste - dato di 22 minuti fa`).
  - **Oltre 30 minuti**: nessun disegno, `cellsStats.markers = 0`, motivo con l'ora del file (`data/radar/tracks.json fermo: generato <ISO> (N min fa, soglia 30 min)`), badge assente.
  - **Workflow**: `deploy-pages.yml`, `radar-engine.yml` e `update-weather-data.yml` leggono `APP_FILE` da `VERSION` e copiano quel file in `_site/index.html`; se `APP_FILE` e' vuoto o il file non esiste il passo fallisce con `::error::APP_FILE non trovato in VERSION` ed exit 1. Evidenza: il run `radar-engine` 3467 e' fallito con `cp: cannot stat 'mri-light-1.2.4.85.html'` per la race sul nome.
  - **Misure**: Edge headless CDP 1440x900 e 390x844 -> fresco **107/107** marcatori e badge assente; `generated_at` a -22 minuti -> **107/107** e badge `dato di 22 minuti fa`; a -35 minuti -> **0** marcatori e motivo con ISO e soglia. **0** eccezioni JS, **0** `console.error`, **0** overflow orizzontale. `node --check` **9/9** blocchi inline; `pytest scripts/tests/test_html_js_syntax.py` **1 passed**; `yaml.safe_load` **3/3**.
- Contenuto della 1.2.4.86 (release sopra la 1.2.4.85) - **criticita' idrogeologica/idraulica ufficiale del DPC in mappa**. Solo client: l'html `mri-light-1.2.4.86.html` e' la 1.2.4.85 piu' il patch `hydro-layer-1.2.4.85.diff` (4 hunk, fuzz 0, risultato byte-identico a 2.803.542 byte / sha256 `0f29026b274b9df14117ce0d517a98c947760fbaa863651a4b88d4519769efb0`); `sw.js` tocca solo le 3 var di cache, i workflow solo le righe `cp`/commenti del nome del file.
  - **Layer separato dalla precipitazione prevista**: switch `Criticita' DPC` nel gruppo degli altri layer meteo (default OFF, caricamento alla prima accensione) che legge `data/hydro/criticality.json` e disegna le zone del bollettino giornaliero del Dipartimento della Protezione Civile in un `L.geoJSON` nel pane `hydroPane` (z 450, sopra i poligoni provinciali e sotto i marker), decodificando la griglia TopoJSON (ring piatti con delta interi).
  - **Tre rischi separati, quattro livelli ufficiali**: il selettore `Rischio` sceglie quale rischio colorare (idrogeologico, idraulico, temporali) senza sommarli in un indice unico; i 4 livelli sono nessuna/gialla/arancione/rossa con i colori dello `style` JSON del DPC (`#90c985`, `#f8f865`, `#f0bf01`, `#fd6767`); la legenda a 4 righe porta i conteggi delle zone del rischio selezionato e il popup mostra i tre rischi separati con il numero di comuni.
  - **Attribuzione e degrado dichiarato**: nel pannello `Fonte: Dipartimento della Protezione Civile` con licenza CC BY 4.0 e il disclaimer che la criticita' e' prevista dal DPC e non e' un'allerta emessa da MeteoRisk; con bollettino `stale` o `valid_date` diversa da oggi (Europe/Rome) il layer non disegna nulla e il pannello scrive il motivo con la data dell'ultimo bollettino, con il file mancante scrive `Dato non disponibile: <motivo>`.
  - **Misure (Edge headless CDP, 1440x900 e 390x844)**: switch ON -> **187 zone** disegnate nel pane `hydroPane` (**258** poligoni componenti nel dato), legenda con i conteggi del bollettino (**126/44/17/0** idrogeologico, **152/29/6/0** idraulico, **167/20/0/0** temporali), **0** eccezioni JS, **0** overflow orizzontale; switch OFF -> **0** zone disegnate; `data/hydro/criticality.json` bloccato via rete -> **0** zone e messaggio con il motivo.
- Contenuto della 1.2.4.85 (release sopra la 1.2.4.84) - **celle tracciate in mappa**. Solo client: l'html `mri-light-1.2.4.85.html` era gia' su `main` con il layer e non viene toccato nel contenuto funzionale; `sw.js` tocca solo le 3 var di cache, i workflow solo le righe `cp`/commenti del nome del file.
  - **Tutti i track di cella, non solo le strutture**: quarto toggle del pannello LIVE che disegna su un canvas unico (pane `cellsPane`, z 548) TUTTI i track di cella di `data/radar/tracks.json` (136 nel payload del 2026-11-13T17:05Z), non solo le strutture organizzate di `convective_structures.json` (6 nello stesso run). Un cerchio da 4,5 px per track, colore = riflettivita' massima del track (<30 azzurro, 30-40 verde, 40-50 ambra, >=50 rosso), popup al click e tooltip all'hover; nessun marker DOM per cella.
  - **Contesto NWP nel popup, mai un filtro**: la riga previsionale e' calcolata sui dati gia' in memoria di `data/latest/meteorisk-points.json` (zero richieste nuove) e non decide chi disegnare; la riga di conteggio scrive `N celle tracciate - M strutture organizzate - K fuori dalle aree previste` e se il dataset manca il campo K e' omesso con il motivo, senza inventare un numero.
  - **Degrado dichiarato**: se `tracks.json` manca o `generated_at` e' piu' vecchio di 15 minuti il layer non si disegna e la legenda scrive il motivo con la data del file; nessun marker fantasma. Layer spento -> 0 marcatori celle, strutture invariate.
- Contenuto della 1.2.4.84 (release sopra la 1.2.4.83) - **shear Doppler in mappa e area di copertura geometrica**. Solo client: nessuna modifica a `scripts/` (motore, `doppler.py`, renderer, dataset, `color_scales.json`); `sw.js` tocca solo le 3 var di cache e i 3 commenti che le documentano, i workflow solo le righe `cp`/commenti del nome del file.
  - **Shear azimutale osservato**: per ogni struttura con `rotation_shear.shear_ms_km` numerico un **cerchietto di 22x22 px con la freccia di azimuth** (0 gradi = Nord, senso orario) posto **sotto** il pennant **dentro lo stesso `divIcon`**: un solo marker per struttura, niente icone sovrapposte, nessun click conteso. E' un descrittore geometrico osservato dal radar Doppler, **non** una diagnosi di circolazione. Tooltip e riga del pannello Struttura convettiva portano la stessa stringa con i campi del payload (`shear_ms_km`, `azimuth_deg`, `range_km`, `beam_height_km`, `confidence`, `radar`), numeri con la virgola, siti tradotti (`frale` -> Aleria, `fraja` -> Ajaccio). Chip di riepilogo `Shear Doppler X/Y`, presente solo quando il payload pubblica la chiave.
  - **Area di copertura geometrica**: il geojson puo' contenere due famiglie di feature distinte da `properties.kind`: `geometric` (copertura dell'antenna, non dipende dal tempo) e `observed` (copertura misurata nei volumi, raggi con almeno un gate valido). Se esiste almeno una `geometric` il client disegna **solo quelle** e l'area non si restringe quando non piove; le `observed` restano nel file ma non vengono disegnate. Se `kind` non c'e' (file precedente) si disegnano **tutte** le feature come prima; se esiste solo `observed` si disegnano le osservate. Il canvas composito non cambia: maschera opaca fuori schermo, tinta una volta, composizione unica a **alpha 0,10**, nessun bordo, nessun tratteggio. La legenda LIVE dichiara quale area sta guardando (`Area disegnata: N settori geometrici ... - M aree osservate nel file non disegnate`).
  - **Nessun simbolo quando il dato manca**: con `shear_ms_km` null nessun glifo e una riga grigia `Shear azimutale non disponibile: <codice> - <spiegazione>` con i codici del motore mappati (10) e un codice ignoto scritto cosi' com'e'; con la chiave `rotation_shear` assente (payload vecchi) nessun simbolo, nessuna riga, nessun chip, nessuna eccezione.
  - **Misure (Edge headless CDP)**: area di `main` alle 19:56Z (7 feature, nessun `kind`) -> **7 aree disegnate**, 1 canvas, **0** path vettoriali, **0** tratteggi, alpha **26/255 = 0,102** dentro e **0** fuori; Roma (12,4964E 41,9028N) allora **fuori** dall'area osservata (alpha 0, bordo piu' vicino **3,6 km**, feature `frale` `min_elevation`). Alle 20:06Z il motore ha pubblicato `coverage_geometric`: **10 feature (3 `geometric` + 7 `observed`)** e la pagina **servita** disegna **3 aree geometriche su 10**, le **7 osservate non sono disegnate**, **Roma e' DENTRO** (alpha **26**), il punto interno alle sole osservate e' **0**, 1 canvas, **0** path vettoriali, **0** tratteggi. Shear con fixture valorizzata: **1 glifo**, tooltip e riga `Shear azimutale 6,2 m/s/km · az 95° · 48 km · fascio 0,7 km · confidenza media · Doppler Aléria`, chip `1/1`; con null: **0** glifi e la riga-motivo; con chiave assente: **0** glifi, **0** righe, nessun chip. Parole vietate nel pannello (`rotazione`/`mesociclone`/`supercella`): **0**. Overflow orizzontale **0** a 1440x900 e 390x844, **0** eccezioni JS, **0** `console.error`. `node --check` **8/8**, `test_html_js_syntax.py` **1 passed**, suite `.mjs` **28 file -> 26 PASS / 2 non-zero** (stessi nomi della baseline 1.2.4.83: `contract_dataset_loader`, `test_fm_webp_fastpath`).
- Contenuto della 1.2.4.83 (release sopra la 1.2.4.82) - **niente linee, una zona di densita'**. Solo client: nessuna modifica a `scripts/` (motore, ensemble, renderer, dataset, `color_scales.json`, classi di rischio); `sw.js` tocca solo le 3 var di cache e i 3 commenti, i workflow solo le righe `cp`/commenti del nome del file.
  - **La richiesta**: le 24 traiettorie non vanno mostrate come linee ma come **materia prima di una densita'**, mostrata come area colorata con opacita' crescente dove le traiettorie si concentrano.
  - **Come**: ogni percorso e' rasterizzato su un canvas offscreen con pennello bianco **additivo** (`globalCompositeOperation='lighter'`, `lineWidth` **6 px**, `globalAlpha` **0,10** per membro, `lineJoin/lineCap round`); il campo e' sfocato in **FLOAT** (3 passate di box blur separabile orizzontale+verticale, sigma ~ raggio) e mappato in opacita' con `alpha = clamp(densita'^0.7 x 0,55, 0, 0,55)` dopo la normalizzazione a **max 1**. Il pane forecast riceve **UN** `L.imageOverlay` per struttura con `opacity: 1` (l'alpha e' gia' nel canvas, classe `sc-ens-density`). **Zero** path di linea per i membri, **zero** poligoni con `fill-opacity > 0` nel ramo con membri. La media resta una linea marcata a opacita' **0,9**; le etichette `+30/+60/+90` restano sulla media.
  - **Kernel geografico, non pixel**: raggio di sfocatura **26 km** convertiti in pixel allo zoom corrente e clampati a **[6, 44] px** -> 7,4 px a z5, 14,9 a z6, 29,7 a z7, 44 da z8. Motivo misurato: con un blur fisso di 10 px a z8 le 24 traiettorie riemergono come "dita" (il fascio si allarga in pixel, il blur no). Il blur e' fatto in JS su `Float32Array` e non con `ctx.filter` perche' il canale alpha del canvas e' a 8 bit e con `blur() + getImageData` il campo usciva a **bande concentriche** visibili.
  - **Misure (Edge headless CDP, payload 2026-11-11T14:05Z, 4 strutture, 24 membri)**: **0** path di linea dei membri, **1 imageOverlay per struttura (4/4)**, **0** poligoni con `fill-opacity > 0`. Alpha campionati sulla sezione perpendicolare al percorso medio al passo finale, **decrescenti 4/4**: `cel006` **0,472 / 0,152 / 0,000** (rapporto non finito: densita' nulla al bordo), `sto002` **0,262 / 0,149 / 0,072** (**3,65**), `sto025` **0,168 / 0,051 / 0,051** (**3,29**), `sto003` **0,218 / 0,129 / 0,051** (**4,28**). Rapporto fra l'area con `alpha >= 0,275` e quella con `alpha >= 0,055`: **0,175-0,211** (non e' un ellisse uniforme). Tempo di costruzione per struttura: **2,9-25,0 ms** a z6, **53,6-69,1 ms** a z8 con rebuild forzato (tetto di 180.000 px, sotto il quale il canvas viene rasterizzato piu' piccolo e ingrandito dal browser).
  - **Fallback invariato**: run senza `ensemble_members` -> `cone_polygon` pieno o nastro da `cone_km` come nella 1.2.4.82.
  - **Verifiche**: `node --check` **8/8**; `pytest scripts/tests/test_html_js_syntax.py` **1 passed**; suite `.mjs` **28 file -> 26 PASS / 2 non-zero**, gli stessi nomi della baseline 1.2.4.82 (`contract_dataset_loader`, `test_fm_webp_fastpath`); 1440x900 e 390x844 overflow **0**, **0 eccezioni JS**, **0 console.error**, `elementFromPoint` su un marker restituisce il marker; rotazione/mesociclone/supercella **0** nel pannello.
- Contenuto della 1.2.4.82 (release sopra la 1.2.4.81) - **rimosso il poligono pieno quando e' disponibile il fascio di traiettorie**. Solo client: nessuna modifica a `scripts/` (motore radar, renderer, dataset, `color_scales.json`, classi di rischio), al fascio o al cono lato motore; `sw.js` tocca solo le 3 var di cache e i 3 commenti, i workflow solo le righe `cp`/commenti del nome del file.
  - **Il difetto**: con un payload misto (alcune strutture con `ensemble_members`, altre no) la 1.2.4.81 disegnava il fascio per le prime e il `cone_polygon` PIENO per le seconde: **72 linee + 3 medie E 1 poligono** `fill:#22c55e` `fill-opacity:0.35` (o `#94a3b8` 0,18), cioe' la macchia tornava sotto le linee. La regola era per-record, non per-run.
  - **La correzione**: nuovo `scRadarEnsembleAvailable()`: se ALMENO UNA struttura con forecast ha `ensemble_members` non vuoto (marcatore del motore 1.2.4.81+), `drawScForecast` non crea **NESSUN** `L.polygon` pieno, nemmeno per le strutture senza membri. Per quelle restano il path tratteggiato e le etichette `+30/+60/+90`. Nessun contorno dell'anello 90%: meglio niente che una forma piena.
  - **Fallback invariato**: run < 1.2.4.81 (nessuna struttura con membri) -> `cone_polygon` pieno o nastro da `cone_km`, esattamente come prima; il poligono ora porta `className: 'sc-cone-fallback'` per contarlo nei test.
  - **Misure (Edge headless CDP, payload 2026-11-11T14:05Z, 4 strutture)**: con il fascio **0 path con `fill-opacity > 0`**, **96 linee membro** (24x4), **4 medie**; payload misto (3 con fascio, 1 senza): **prima 1** path con `fill-opacity` 0,35, **dopo 0** path con `fill-opacity > 0`, 72 linee + 3 medie; fallback run vecchia (payload 2026-11-11T20:05Z, 11 strutture, 0 con `ensemble_members`): poligoni pieni **invariati** (5). 1440x900 e 390x844 overflow **0**, **0 eccezioni JS**, rotazione/mesociclone/supercella **0**.
  - **Verifiche**: `node --check` **8/8**; `pytest scripts/tests/test_html_js_syntax.py` **1 passed**; suite `.mjs` **28 file -> 26 PASS / 2 non-zero**, gli stessi nomi della baseline 1.2.4.81 (`contract_dataset_loader`, `test_fm_webp_fastpath`).
- Contenuto della 1.2.4.81 (release sopra la 1.2.4.80) - **fascio di 24 traiettorie al posto delle bande annidate**. Motore + client: `scripts/radar_engine/nwp_motion.py` (24 membri, media, spread), `scripts/radar_engine/forecast.py` (niente `cone_bands`, resta `cone_polygon`), `scripts/radar_engine/convective_structure.py` (3 campi nuovi sul record); client: 24 polilinee + media, nessun riempimento; `sw.js` tocca solo le 3 var di cache e i 3 commenti, i workflow solo le righe `cp`/commenti del nome del file.
  - **Il difetto**: le bande annidate 50/75/90% erano una macchia sfumata e non mostravano dove si concentrano le traiettorie. Il motore pubblicava `cone_bands` (3 anelli per step) e le isolinee KDE 25/50/75/90% dell'ensemble, che il client non ha mai disegnato.
  - **Il fascio**: `ensemble_members` = 24 percorsi `[[lon,lat] x 5]` (t=0/30/60/90/120 min, 3 decimali ~100 m) in **12 coppie speculari** rispetto all'asse del moto, ai quantili di densita' dell'ensemble da **200** membri (rango di |z|). `ensemble_mean` = traiettoria del blend (5 punti). `ensemble_spread_km` a 60/120 min = std lungo/trasverso + p90 trasverso sui 200 membri. Seed deterministico invariato (`_seed_for(structure_id, anchor_ms)`).
  - **Il client**: 24 polilinee `weight 1`, `opacity 0,12`, colore unico del cono; media `weight 2,5`, `opacity 0,9`; **nessun riempimento**. Etichette `+30/+60/+90` sulla media. `cone_bands` non esiste piu' nell'output; fallback run < 1.2.4.81: `cone_polygon` singolo (o nastro da `cone_km`), nessuna banda. Legenda: `Fascio di 24 traiettorie simulate - la densita' indica la direzione piu' probabile; non calibrato`.
  - **Misure (payload 2026-11-11T14:05Z, 4 strutture, seed identico 4/4)**: **366.662 B -> 145.383 B** (-221.279 B, **-60,3%**), sotto il tetto di 200 KB con 24 membri. `cone_bands` da solo pesava **43.746 B**, le isolinee KDE **192.637 B**, i 3 campi nuovi **9.580 B**. A 60 min: **4-12** membri su 24 entro 5 km dalla traiettoria media; larghezza trasversale p90 **14,7-34,1 km**. PCA su tutti i punti del fascio: asse lungo **0,5-5,3 gradi** dalla direzione del moto (limite 20), rapporto lunghezza/larghezza **1,54-2,53**. Sulle 7 strutture live del run 2026-11-11T19:15Z: asse **0,4-1,9 gradi**, L/W **1,16-2,45**.
  - **Verifiche**: `pytest scripts/tests/radar_engine` **430 passed** (baseline **429**); `pytest scripts/tests/test_html_js_syntax.py` **1 passed**; `node --check` **8/8**; suite `.mjs` **28 file -> 26 PASS / 2 non-zero**, gli stessi nomi della baseline 1.2.4.80 (`contract_dataset_loader`, `test_fm_webp_fastpath`); Edge headless CDP **19/19** check sul payload a 4 strutture (**96 linee membro = 24x4**, **4 medie**, **0 poligoni di banda**), fallback **7/7** (4 `cone_polygon`, 0 bande), 1440x900 e 390x844 overflow **0**, **0 eccezioni JS**, **0 console.error**, `elementFromPoint` sul marker restituisce il marker.
- Contenuto della 1.2.4.80 (release sopra la 1.2.4.79) - **bande di probabilita annidate 50/75/90 e contorno della cella**. Solo client: nessuna modifica a `scripts/` (motore radar, renderer, dataset, `color_scales.json`, classi di rischio); `sw.js` tocca solo le 3 var di cache e i 3 commenti, i workflow solo le righe `cp`/commenti del nome del file.
  - **Bande annidate**: il motore pubblica per ogni step `forecast.steps[].cone_bands` con 3 anelli (`level` 0.5/0.75/0.9, `polygon` `[[lon,lat],...]`). Il client li disegna dall'esterno verso l'interno: 90% alpha **0,08**, 75% **0,14**, 50% **0,22**, stessa tinta del cono (verde `#22c55e` high, ambra `#f59e0b` medium, grigio `#94a3b8` low), bordo **1 px** a opacita' 0,25. Z-order globale: tutte le 90 sotto, poi le 75, poi le 50; path, etichette `+30/+60/+90` e frecce restano sopra. Misura sul run `2026-11-11T13:35Z`: 5 strutture, 4 con forecast, **16 step**, **48 bande** (16 per livello); contenimento 50 dentro 75 dentro 90 su **803 vertici -> 0 fuori**; z-order DOM ultima 90 indice **15**, prima 75 **16**, prima 50 **32**, ultimo path **50**.
  - **Contorno della cella**: il record pubblica `outline` (GeoJSON Polygon, anche con buchi), `outline_coverage_pct`, `outline_components_dropped`, `outline_null_reason`. Il client lo disegna con una linea **1,2 px** `#0f172a` a opacita' **0,55** e **nessun riempimento**, in un pane dedicato z **545** sopra il cono e sotto i marker (550). Misura: **5/5** strutture con outline, **5 path** disegnati. Se `outline` e' null non si disegna nulla e non compare alcun messaggio.
  - **Fallback**: se `cone_bands` manca (run < 1.2.4.80) si usa `cone_polygon` come prima; se manca anche quello, il nastro storico da `cone_km`. Verificato con due fixture sul payload reale: (A) senza `cone_bands` -> 0 bande, 4 poligoni singoli dash `3,4` con fill 0,35/0,22; (B) senza `cone_bands` e senza `cone_polygon` -> 0 bande, 4 poligoni dal nastro, 0 eccezioni.
  - **Legenda**: nuova riga `Bande di probabilità 50/75/90% — derivate dagli errori storici del tracker, non calibrate`; `probability_calibrated:false` rispettato (4/4 forecast).
  - **Misure**: rapporto area cono 90% / area struttura non piu' una costante, **4,2-1.370,6x** sul run misurato (il brief indicava 5,6-207x, non riprodotto su questo campione; il rapporto dipende dalla dimensione della cella, da 44 km2 a 3.875 km2). Verifiche: `node --check` **8/8**; `pytest scripts/tests/test_html_js_syntax.py` **1 passed**; suite `.mjs` **28 file -> 26 PASS / 2 non-zero**, gli STESSI nomi della baseline 1.2.4.79 (`contract_dataset_loader`, `test_fm_webp_fastpath`); 1440x900 e 390x844 overflow **0**, **0 eccezioni JS**, **0 console.error**; `elementFromPoint` su un marker restituisce il marker; rotazione/mesociclone/supercella **0** nel pannello; Top-N 4 in evidenza, confidence, mini timeline, allerta di prossimita' e area Doppler (1 canvas nel pane 405) verificati.
- Contenuto della 1.2.4.79 (release sopra la 1.2.4.78) - **R2 orario coerente: raffiche e probabilita dell'ora, non i massimi del giorno**. Solo client: nessuna modifica a `scripts/` (motore radar, renderer, dataset, `color_scales.json`, classi di rischio), al cono (dilatazione del poligono lato motore), a Top-N/confidence/timeline; `sw.js` tocca solo le 3 var di cache e i 3 commenti, i workflow solo le righe `cp`/commenti del nome del file.
  - **Il difetto**: `computeR2ForStore` passava a ogni ora la raffica massima e la probabilita massima del giorno. Un'ora calma con una raffica forte nel pomeriggio veniva classificata come se la raffica fosse in quell'ora. Misurato da un backtest indipendente su 3.360 celle-giorno: accensioni di R2 >= 3 da **75** a **173** (2,3x), FAR da **0,787** a **0,896**.
  - **La correzione**: nuovo `r2HourlyInput(store, ix)`; ogni ora usa SOLO `windgusts_10m`, `precipitation_probability` e `precipitation` di quell'ora. Campo orario mancante -> `null` (mai il massimo del giorno): la condizione che lo usa non scatta.
  - **Scala invariata**: `riskLevelR2`, `riskR2Reason`, soglie 100/75/50 km/h, 45/15/1/0,2 mm, 60/20%, pesi, ordine dei livelli e meso (5) invariati. La vista giornaliera continua a usare i massimi del giorno (pioggia cumulata, raffica massima, probabilita massima).
  - **Verifiche**: fixture con raffica 80 km/h solo alle 18:00 -> 06:00 non supera il livello per vento, 18:00 si; distribuzione oraria prima/dopo sui dati serviti; rotazione/mesociclone/supercella 0 nel pannello; `node --check` 8/8; `pytest scripts/tests/test_html_js_syntax.py` 1 passed; suite `.mjs` 28 file con baseline 1.2.4.78 (26 PASS, 2 non-zero pre-esistenti) e confronto per nome; 1440x900 e 390x844 overflow 0, 0 eccezioni.
- Contenuto della 1.2.4.78 (release sopra la 1.2.4.77) - **Top-N con gerarchia, confidence del tracking nel LIVE, mini timeline al click, allerta solo con moto affidabile, cono ellittico dal poligono del motore**. Solo client: nessuna modifica a `scripts/` (motore radar, renderer, dataset, `color_scales.json`, classi di rischio); i workflow toccano solo le righe `cp`/commenti del nome del file.
  - **Top-N e gerarchia**: le prime **4** strutture per SOI (**3** sotto 1280 px) in evidenza con badge `#1..#N`, bordo viola e sfondo; le altre in un `<details>` chiuso `Altre strutture (N) Â· ordinate per SOI`. Ordinamento SOI decrescente con tie-break deterministico sulla chiave del track; l'intestazione dichiara il criterio (`organizzazione stimata dalla morfologia, senza Doppler`). Marker del Top-N piu' grandi (+10 px, peso +0,8, alone tratteggiato e pallino numerato). Con meno strutture del Top-N il gruppo secondario non esiste.
  - **Confidence del tracking nel LIVE**: `#live-sc-confidence` e `#sc-confidence`, stesso testo `Qualita' del tracking: alta|media|bassa|n/d Â· N% delle track con moto affidabile Â· durata mediana N min` + riga della fonte. Fonte: `tracking_metrics`, altrimenti `tracking_confidence`, altrimenti fallback **dichiarato** da `tracks.json` (track `motion_quality=reliable` con velocita' numerica, mediana di `duration_min`), altrimenti dalle strutture pubblicate (campione biased, solo SOI >= 65). Se manca tutto: `n/d`.
  - **Mini timeline al click**: SVG inline con tre sparkline (area kmÂ², dBZ max, km/h), ultimo valore a destra e asse `HH:MMZâ€“HH:MMZ`, testata `N frame Â· range Â· fonte`. Priorita' delle serie, tutta dati gia' in memoria: `track_points` se array, `tracks.json` (per uno storm object `merged_cell.track_id`), archivio 2h delle tracce, stato corrente. Velocita' fra punti consecutivi, oltre 200 km/h scartata (stesso gate del track).
  - **Allerta solo con moto affidabile**: primo gate `motion_reliable=true` (altrimenti `N non allertabili (moto non affidabile (motion_reliable=false))`), secondo gate ETA calcolabile (`distanza / velocita' > 0`). L'ETA arrotonda al **minuto** (prima a 5): 12 km a 40 km/h = **18 min**.
  - **Cono ellittico**: il motore pubblica `forecast.steps[].cone_polygon` (33 vertici chiusi, GeoJSON Polygon), `cone_km_along`, `cone_km_cross` e `cone_shape: "ellipse"`. `scBuildForecastCone` usa il **poligono del motore** quando c'e' (anelli dei 4 step fusi in un solo anello con l'inviluppo convesso dei vertici: nessun punto inventato) e tiene il nastro da `cone_km` come **fallback** per le run precedenti. Misura su struttura reale: area **34.218 kmÂ²** contro **57.256 kmÂ²** del cerchio di raggio `cone_km` (rapporto **0,598**), 270,3 km lungo il moto (uguale) e 162,2 km di traverso invece di 270,3. Colori, opacita', `scForecastUsable` ed etichette `+30/+60/+90` invariati.
  - **Test e misure**: `node --check` sui blocchi inline **8/8**; `pytest scripts/tests/test_html_js_syntax.py` **1 passed**; suite `.mjs` **28 file**, confronto per nome con la baseline misurata sulla 1.2.4.77 PRIMA delle modifiche. Marcatori intatti: `#live-toggle-doppler`, `scAlertEvaluate`, `#forecast-details` (3 tab), 6 aree, fasce altimetriche.
- Contenuto della 1.2.4.77 (release sopra la 1.2.4.76) - **fase 4: PWA installabile e offline parziale**. Solo client + service worker + asset statici: nessuna modifica a `scripts/` (tranne `scripts/tests/test_sw_cache_policy.mjs`), al motore radar, al renderer, a `color_scales.json`, al dataset o alle classi di rischio; i workflow toccano solo le righe `cp`/commenti del nome del file e le 5 righe che pubblicano manifest/offline/icone.
  - **PWA installabile**: nuovi asset statici alla radice `manifest.webmanifest` (724 B, JSON valido: `name`, `short_name`, `start_url`, `display: standalone`, `background_color`/`theme_color` `#0b1220`, `lang: it`, icone 192 e 512), `offline.html` (2.390 B), `icons/icon-192.png` (32.332 B) e `icons/icon-512.png` (147.100 B, PNG reali con IHDR 192x192 e 512x512). L'html dichiara **solo due righe nuove** dopo `<title>`: `<link rel="manifest" href="manifest.webmanifest">` e `<link rel="apple-touch-icon" href="icons/icon-192.png">`. Nessun'altra modifica alla 1.2.4.76: la fase 3 (`scAlertEvaluate`, coni, frecce) e l'area Doppler (`#live-toggle-doppler`) restano intatte.
  - **Tile offline 7 giorni**: nuova cache `mri-tiles-*` per `tile.openstreetmap.org/z/x/y.png`, cache-first con TTL **7 giorni** e tetto **400 voci** (~16 MB). Ogni copia porta `x-mri-cached-at`; se e' scaduta vince la rete; se la rete manca si serve la copia marcata `X-MRI-Cache: stale`. La cache dei tile e' separata da quella dell'app: la sua potatura non puo' sfrattare i WebP previsionali.
  - **Ultimi frame 30 minuti**: nuova cache `mri-frames-*` per tile radar DPC (S3), tile RainViewer e frame satellite, cache-first con TTL **30 minuti** e massimo **6 slot per famiglia** (tetto **2000 voci**, ~6 MB). Per il satellite, se lo slot richiesto non e' in cache e la rete manca, si serve il frame piu' recente della stessa sorgente con `X-MRI-Frame: <slot servito>`; per le tile radar questo fallback non c'e' (mescolare istanti diversi nella stessa griglia produrrebbe una mappa chimera).
  - **Pagina offline**: navigazione senza rete e senza html in cache -> `offline.html` precached, marcato `X-MRI-Cache: offline`; se manca anche quello, risposta inline 503 con lo stesso testo italiano. Precache all'install **solo** `index.html` + `manifest.webmanifest` + `offline.html`, tollerante (nessun `addAll`; nessun WebP, tile o frame scaricato all'install).
  - **Policy 1.2.4.56 intatta**: indici `index.json`/`timeline.json`/`color_scales.json` in network-first con timeout **2 s**, WebP previsionali cache-first, `request.cache` rispettato (`no-store` solo rete; `no-cache`/`reload` rete con fallback marcato), navigazione network-first **10 s**, copia di cache marcata `X-MRI-Cache: stale`. `data/radar/**` passa a stale-while-revalidate; `data/stations/**` resta pass-through per scelta.
  - **Test**: `node --check sw.js` -> 0; `test_sw_cache_policy.mjs` -> **124 PASS / 0 FAIL** (baseline **83 PASS / 0 FAIL**, +41 check); 4 asserzioni esistenti cambiate e dichiarate (A3, B2, B3, C4); manifest JSON valido; PNG verificati (magic + IHDR). `pytest scripts/tests/test_html_js_syntax.py` -> **1 passed**.
  - **Prova offline reale** (Edge headless 157 + CDP, server locale spento, browser rilanciato con proxy morto `127.0.0.1:9`): l'app si apre (`readyState=complete`, Leaflet e mappa presenti), **8/8 tile OSM** della zona visitata caricate dalla cache; frame satellite **57.400 B** e tile radar DPC **1.308 B** gia' visti -> **200** dalla cache; uno slot satellite mai visto (08:55) -> **200** con `X-MRI-Cache: stale` e `X-MRI-Frame: 2026-11-11T07-35-00Z` (fallback al piu' recente della famiglia); frame/tile con `x-mri-cached-at` azzerato -> **200** con `X-MRI-Cache: stale` (satellite 57.400 B, tile OSM 27.412 B, tile DPC 1.308 B); pagina offline -> titolo `MeteoRisk Italia - offline` e testo `Sei offline - i dati potrebbero essere vecchi`. Cache misurate: app **7 voci / 2.674.067 B**, tile **17 voci / 522.010 B**, frame **2 voci / 58.708 B**. **0 eccezioni JS, 0 `console.error`**; 6 richieste fallite dichiarate (metadata.json x3 e satellite/manifest.json e radar/latest.json chiesti dal client con `no-store`, `favicon.ico` inesistente). Layout: overflow orizzontale **0** a 1440x900 e 390x844. Marcatori: `#live-toggle-doppler` presente, `scAlertEvaluate` funzione, `ITALIA_AREAS` 6, fasce `pianura/collina/montagna`, `#forecast-details` con 3 tab.
  - **NON verificato** (dichiarato): iOS/Safari; installazione reale su telefono (`beforeinstallprompt`, splash screen, icona sulla home, standalone); quota reale del browser (i tetti sono in voci + stima dai byte misurati); TTL reale a 7 giorni/30 minuti (provato con time-travel sul timestamp, non aspettando); RainViewer nel browser (policy e CORS misurati, ma il frame reale e' stato esercitato su DPC); player satellite EUMETSAT (frame provato come `<img>` e fetch, non dal player); Leaflet offline (arriva dalla cache HTTP del browser, non dal SW); maskable icon; `data/stations/**` fuori scope per scelta.
- Contenuto della 1.2.4.76 (release sopra la 1.2.4.75) - **nowcasting fase 3: coni con gli orari di arrivo, frecce di movimento, allerta di prossimita' e geolocalizzazione**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle classi di rischio, al dataset o al renderer; i workflow toccano solo le 5 righe (`cp` + commenti) del nome del file.
  - **Coni con gli orari**: le etichette non sono piu' solo `+30`: ogni vertice 30/60/90 min porta i minuti dallo scan e l'**ora UTC di arrivo** (`+30 min · 07:05Z`), calcolata da `scForecastArrivalClock` su `radar_timestamp + offset_min`. Il vertice 120 resta senza etichetta per non impilare quattro testi su un cono corto; il lato e' alternato (pari a sinistra, dispari a destra). Se `radar_timestamp` manca l'ora e' omessa e resta `+30 min`.
  - **Frecce di movimento**: per ogni struttura sull'ultimo frame con `motion_reliable` e track coerente, freccia dal centroide nella direzione del moto (`direction_toward_deg`), lunga **30 minuti di tragitto** alla velocita' osservata (`km = v x 0,5`), etichetta `v km/h → punto cardinale`. Nessuna freccia se il moto non e' affidabile o il track non e' coerente; i vettori si disegnano dopo i coni.
  - **Allerta di prossimita'**: punto scelto dall'utente (posizione del dispositivo o clic sulla mappa, segnaposto trascinabile), soglia **10/25/50 km** (default 25, `localStorage`), distanza **punto ↔ bordo del cono** (`scPointToPolygonKm`) e non dal centroide; `arrivo stimato = distanza / velocita'`, arrotondato a 5 minuti, e' una **stima cinematica, non una probabilita'**. Banner su controllo Leaflet in basso a sinistra (`pointer-events:none`, nessun suono) e, sotto 1280 px, lo stesso testo dentro il pannello (`#sc-alert-inline`) perche' il bottom-sheet coprirebbe il controllo mappa. `scAlertEvaluate` valuta ogni struttura sull'ultimo frame con cono disegnabile e dichiara il motivo di quelle senza cono riusando `scForecastLine`.
  - **Geolocalizzazione**: `navigator.geolocation.getCurrentPosition` con timeout **10 s**, `enableHighAccuracy` e `maximumAge 60 s`; i tre errori W3C (1 permesso negato, 2 posizione non disponibile, 3 timeout) hanno messaggi distinti e il codice sconosciuto un messaggio generico. Se il contesto non e' sicuro (serve HTTPS o localhost) il messaggio lo dice e resta il punto cliccabile; `localStorage` e geolocalizzazione sono protetti, un input invalido non imposta il punto, nessuna eccezione.
  - **Misure sulla copia locale statica con i dati reali del run 2026-11-11T06:35:00Z** (Edge headless CDP): 4 strutture, 4 `motion_reliable`, 4 `track_coherent`, 4 `forecast_usable` → **4 frecce, 4 coni, 12 etichette cono** (3 per cono: +30/+60/+90 con ora UTC); lunghezze frecce 14,9/20,0/22,1/19,6 km contro `v x 0,5` 14,9/20,0/22,15/19,6; etichette `30 km/h → W`, `40 km/h → NE`, `44 km/h → NE`, `39 km/h → E`. Allerta: fixture 12 km con soglia 25 → banner visibile `Sistema #36 a 12 km · arrivo stimato 40 min` (distanza 12,000 km), fixture 40 km → banner nascosto (40,000 km), `track_coherent=false` dentro il cono → banner nascosto e stato `1 senza cono (track non coerente)`. Geolocalizzazione: 6 casi → 0 eccezioni, timeout 10000 passato al browser.
  - **La 1.2.4.75 resta intatta**: primo caricamento 0 canvas Doppler e 0 `#btn-doppler`, `#live-toggle-doppler` nel pannello LIVE; dopo il click 1 canvas 754x640, 0 path e 0 `stroke-dasharray` nel pane (z 405); chiusura pannello → 0 canvas e preferenza `0`. Presenti anche le 6 aree, le fasce altimetriche e il pannello a tab. Overflow orizzontale 0 a 1440x900 e 390x844, 0 eccezioni JS e 0 `console.error`. Test: `node --check` 8/8, `test_html_js_syntax.py` 1 passed, suite `.mjs` 28 file → 25 PASS / 3 non-zero (gli stessi 3 nomi della baseline misurata su 1.2.4.75 PRIMA delle modifiche).
- Contenuto della 1.2.4.75 (release sopra la 1.2.4.74) - **area Doppler: superficie riempita unica al posto di 134 contorni tratteggiati, spenta di default e attivabile solo dal pannello LIVE**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle classi di rischio, al dataset o al renderer; i workflow toccano solo le 5 righe (`cp` + commenti) del nome del file.
  - **Area, non contorni**: i 134 poligoni di `data/radar/doppler_coverage.geojson` non sono piu' 134 path con `stroke #ff3b30`, `dashArray "6 4"` e bordo per sito. Si riempiono tutti in **bianco pieno (opaco)** su un canvas **fuori schermo**: le sovrapposizioni non contano e il risultato e' una maschera. La maschera si tinge una volta (`source-in`, `#38bdf8`) e si compone **una sola volta** sulla mappa con `globalAlpha 0.13`: l'opacita' e' identica dove si sovrappongono piu' siti. Nessun bordo (un contorno esterno unico non e' ricavabile in modo pulito: meglio nessuna linea che linee sbagliate). Il canvas sta nel pane `z 405` (sopra il raster radar 400, sotto i bordi 410 e i marker 600), non intercetta il mouse e si ridisegna a `moveend`/`zoomend`/`resize`.
  - **Spenta di default e solo dal LIVE**: `#btn-doppler` e' **rimosso** dalla toolbar (non nascosto) e il controllo e' il terzo toggle del pannello LIVE, `#live-toggle-doppler` (`Area Doppler`), accanto a `Struttura convettiva` e `Centraline`. Con `meteorisk.dopplerCoverage.v1` assente il layer e' OFF: 0 canvas e 0 path al primo caricamento. Funziona con qualunque sorgente del selettore LIVE senza cambiare la voce; chiudendo il pannello il layer si spegne e la preferenza torna a `0`. La legenda `#live-doppler-box` compare solo con il layer acceso: `Area in cui esiste un radar con velocita' radiale (Doppler). Fuori, solo riflettivita': la rotazione non e' misurabile.` + `Fonti: EUMETNET/OPERA (CC BY 4.0)`.
  - **Misure sulla pagina servita in locale (Edge headless CDP)**: primo caricamento 0 canvas Doppler, 0 path, 0 `#btn-doppler`; dopo il click 1 canvas (754x640 px a 1440x900, 348x473 px a 390x844), 0 path e 0 `stroke-dasharray` nel pane; alpha letto dal canvas **33/255 in un punto coperto da 1 sito e 33/255 in un punto coperto da 3 siti** (differenza 0, a DPR 1 e DPR 2); marker delle strutture sopra l'area (pane marker `z 600` contro `z 405`, 10 marker in viewport a 1440x900, `elementFromPoint` restituisce il marker); overflow orizzontale 0 a 1440x900 e 390x844; 0 eccezioni JS e 0 `console.error`.
- Contenuto della 1.2.4.74 (release sopra la 1.2.4.73) - **pannello Struttura convettiva riscritto: composizione, posizione con provincia, moto osservato con i punti utili, cono solo se coerente, drawer laterale; via le parole che il dato non sostiene**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle classi di rischio, al dataset o al renderer; i workflow toccano solo le 5 righe (`cp` + commenti) del nome del file.
  - **Riga riscritta**: `Sistema #17 · 7 celle · 32.025 km²` (o `Cella #43 · 1 cella · 305 km²`), `44,19°N 17,88°E · 277 km da Foggia · fuori Italia` oltre 50 km, `SOI 78/100 · organizzazione stimata (morfologia, senza Doppler)`, `Moto osservato: 64 km/h verso S 180° · 3/6 punti utili` oppure `Moto non determinabile · track non coerente`, `traccia 25 min · 6 frame · percorso 264 km` e descrittori con il contesto (`Hook 0 (nessun hook)`, `Strutt.V 0 (nessuna struttura verticale)`, `OT 0 (nessun OT)`, `Fulmini n/d` con il motivo). Se `cell_count`/`area_km2` mancano (run vecchie) la parte si **omette**: nessun `0`, nessun `n/d celle`. `distance_km` del motore e' la lunghezza del percorso, non la distanza da una provincia: quella e' calcolata sui capoluoghi di `regionsData`.
  - **Cono e badge**: il cono si disegna solo con `fit_used=true`, non clampato, track coerente, moto affidabile e direzione del fit concorde con il moto osservato entro 45°; altrimenti la riga dichiara il motivo. I badge di fenomeni compaiono solo se il loro scan dista al massimo 10 minuti da quello delle strutture; oltre, la nota dice `badge HH:MM (N min prima/dopo)`.
  - **Parole rimosse**: `rotazione`, `mesociclone`, `supercella`, `vortice` e `intenso` come severita' non compaiono nel pannello (misurato 0/0/0/0); il riepilogo dice `N organizzate` / `N molto organizzate`.
  - **Layout**: a >=1280 px drawer fisso a destra di 440 px, mappa 754x640 interamente visibile a 1440x900 e 0 marker sotto il pannello; sotto 1280 px bottom-sheet con `max-height: 44vh`, scroll interno e mappa sopra il foglio (390x844: pannello 371 px = 44%, mappa 472 px visibile, 0 marker coperti, overflow orizzontale 0).
  - **Celle tracciate**: lista separata e collassabile da `data/radar/tracks.json`, prime 10 per `organization_score`, nessun forecast e nessun colore di allerta, piede `95 celle tracciate · 31 con org. ≥50 · 64 sotto`. Il motore non pubblica il SOI per ogni cella (il SOI esiste solo per le strutture candidate): la lista dichiara `org.`, non `SOI`, e il `title` lo spiega.
  - **Misure sul run servito 2026-11-11T07:15:00Z** (4 strutture): 3 con `track_coherent=true`, 4/4 con composizione, 1 riga `Moto non determinabile · track non coerente`, 3 coni (solo i coerenti), 0/0/0/0 parole vietate. Sul run 22:55 (7 strutture, campi nuovi assenti): 6 righe `Moto non determinabile`, 0 composizioni (omesse, non `n/d`), 1 cono (solo #5). Test: `node --check` 8/8, `test_html_js_syntax.py` 1 passed, suite `.mjs` 26 PASS / 2 FAIL preesistenti (stessi nomi della baseline).
- Contenuto della 1.2.4.73 (release sopra la 1.2.4.72) - **sei macro-aree (Sicilia e Sardegna separate) e temperature per fascia altimetrica, trend dentro la stessa fascia, fix `0-0 mm`**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle classi di rischio, al dataset o al renderer; i workflow toccano solo le 5 righe (`cp` + commenti) del nome del file.
  - **Sei aree**: `ITALIA_AREAS` passa da 5 a 6 (Nord, Centro Tirreno, Centro Adriatico, Sud, Sicilia, Sardegna); `Isole maggiori` non esiste piu. Le frasi giornaliere sono 18 (6 x 3) e le settimanali 6; badge `6 macro-aree`; le due occorrenze storiche di `Isole maggiori` restano solo nel changelog in-app delle release 1.2.4.68 e 1.2.4.70.
  - **Fasce altimetriche**: pianura <300 m, collina 300-800 m, montagna >800 m; minime e massime per fascia, `n` province nel `title`, fasce con meno di 3 province omesse, una provincia puo' stare in piu' fasce. Esempio Nord 2026-11-11: pianura 5-19 C (37), collina 5-14 C (15), montagna -1-13 C (19); la montagna e' l'unica fascia sotto zero e la frase dice `Gelate solo in montagna (minima -0,8 C)`.
  - **Trend**: confronto dentro la stessa fascia (massima con massima, minima con minima), una sola variazione per frase (la piu' forte) per restare sotto le 60 parole. Il summary della provincia usa la fascia dominante della provincia (piu' punti) e aggiunge `(montagna ...)` solo se la minima di montagna e' sotto zero.
  - **Fix**: `italiaFmtRange` non produce piu' `0-0 mm` nel caso degenere ma `0 mm`.
- Contenuto della 1.2.4.72 (release sopra la 1.2.4.71) - **disclaimer potenziale/NWP una volta sola, confine Doppler sempre visibile e disegnato di default, legenda fulmini morta rimossa**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle classi di rischio della 1.2.4.71, al dataset o al renderer; i workflow toccano solo le 5 righe (`cp` + commenti) del nome del file.
  - **Niente disclaimer ripetuto**: la riga `Potenziale ambientale (modello NWP): condizioni favorevoli previste, non un evento osservato` non e piu nel corpo della scheda provincia (`#zone-risk-origin` rimosso) ne nei tooltip (badge della scheda, badge sulla mappa, dischi dei rischi, barra riepilogo). La distinzione potenziale/evento resta una sola volta nella legenda badge e nel pulsante `?`. Nel tooltip resta `Colore dovuto a: ... (livello N)`; `osservato dal radar` compare solo se il livello deriva da una cella radar osservata (oggi la scala provincia e solo NWP, quindi non compare).
  - **Confine Doppler**: `#btn-doppler` non e piu `display:none` e non dipende dal player radar; il confine (`data/radar/doppler_coverage.geojson`, 134 poligoni) si carica all'apertura della mappa anche con provider `rainviewer`, con preferenza `meteorisk.dopplerCoverage.v1` in `localStorage`. Su 404/errore il pulsante e disabilitato con il motivo nel `title` e nessuna eccezione.
  - **Legenda fulmini**: rimossi dal pannello LIVE il blocco `Legenda fulmini (eta delle scariche)` (intestazione collassabile + 4 pastiglie eta) e l'hint `#live-hint`; la pastiglia `Fulmini n/d` delle righe candidato non viene piu disegnata quando il valore manca.
- Contenuto della 1.2.4.71 (release sopra la 1.2.4.70) - **classi di rischio ricalibrate: scala R2 con le raffiche, merge per modello, potenziale distinto dall'evento; mantiene i pannelli a tab della 1.2.4.70**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le 5 righe `cp` del nome del file.
  - **Scala R2**: 4 = pioggia >45 mm o raffiche >100 km/h o (codice >=95 e pioggia >=10 mm e CAPE >=300 J/kg); 3 = pioggia >15 mm o raffiche >75 km/h o (codice >=95 e pioggia >=3 mm e CAPE >=150 J/kg) o (codice 80-90 e pioggia >=8 mm); 2 = probabilita >60% o pioggia >1 mm o raffiche >50 km/h; 1 = probabilita >20% o pioggia >0,2 mm. Le congiunte convettive sono valutate ora per ora sullo stesso modello; la classe 5 resta il mesociclone con innesco.
  - **Vento sulle raffiche**: `windgusts_10m` con soglie 50/75/100 km/h. La vecchia `wind >60` non scattava mai (media massima 24,6 km/h contro raffiche 89 km/h). Misurato il 2026-11-10: 3,9% delle province-giorno sopra 75 km/h, 0,3% sopra 100 km/h.
  - **Merge per modello**: livello calcolato per modello e poi massimo; prima il CAPE poteva venire da ECMWF e shear/SRH da `best_match` a ore diverse (4 delle 5 viola di oggi avevano questa incoerenza). ECMWF escluso dalla dinamica: 0 valori non-null su 7.704 ore-punto di vento ai livelli di pressione (0 su 18.504 in 3 giorni).
  - **Potenziale non e evento**: convezione organizzata come classe distinta `#7d93a8`; viola e rosso solo con innesco alla stessa ora; rimossi i gate senza fonte (WMS3 >=500), EHI >=1,0 declassato a display, CAPE saturato a 800 J/kg, veto RH <50% alle quote medie con motivo nel tooltip. Etichette organizzati/celle organizzate solo se il gate passa.
  - **Tooltip e misure**: riga `Colore dovuto a: ... Altri rischi: ...`. Sul dataset 2026-11-10: viola 5 -> 0, rosso 19 -> 3, arancione o superiore 63 -> 32 (29,9%), badge temporali organizzati 8 -> 1; le tre rosse rimaste sono LU, MS e PT con pioggia >45 mm.
  - **Pannelli a tab**: restano `#forecast-details` con le 3 tab, il summary di una riga, le frasi senza toponimi e le raffiche p50-p90 della 1.2.4.70.
- Contenuto della 1.2.4.70 (release sopra la 1.2.4.69) - **un solo pannello previsione con 3 tab (Provincia / Aree / 7 giorni), chiuso di default; frasi senza toponimi e senza conteggi; raffiche p50-p90 per modello; cloud_cover e snowfall_water_equivalent reali**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le 5 righe `cp` del nome del file.
  - **Pannello unico**: `#forecast-details` chiuso di default, summary di una riga con i 3 giorni della provincia selezionata (es. `oggi pioggia 14 mm, max 18 °C · domani pioggia 0,4 mm, max 20 °C · dopodomani pioggia 9 mm, max 20 °C`), 3 tab con `role=tab`/`aria-selected`, frecce sinistra-destra/Home/End, persistenza in `localStorage` (`mri.forecast.tab.v1`, try/catch). Una sola pane visibile: Provincia (3-giorni invariato), Aree (5 macro-aree), 7 giorni (7 celle + 5 frasi). Le 7 celle e le frasi stanno dentro la pane, quindi il pannello chiuso non riserva altezza.
  - **Frasi senza toponimi**: le 15 frasi giornaliere e le 5 settimanali non citano province, regioni o località; i nomi e i conteggi restano solo nei `title`. Rimossi "sulle province interessate" e "con il massimo di X a Y"; il "dove" è un settore generico ("settore tirrenico", "pianura padana", "settore occidentale"). Le frasi sono autosufficienti (cielo e temperature ogni giorno) e misurano 27-50 parole (max 60).
  - **Raffiche p50-p90**: per ogni area/giorno le massime giornaliere per provincia, con p50/p90/p99 separati su `best_match` e `ecmwf_ifs`; il testo usa p50-p90, cita "punte oltre 100 km/h" solo se p99 ≥ 100 (e il range non supera già 100), dichiara la discordia solo se i due p90 differiscono di oltre il 30%. Nel dataset 2026-11-10 la discordia scatta solo per Centro Tirreno oggi (84 vs 58 km/h, 31,0%).
  - **Cielo e neve reali**: cielo da `hourly.cloud_cover` (sereno <20, poco nuvoloso 20-40, nuvoloso con schiarite 40-70, molto nuvoloso 70-90, coperto >90), fallback sul `weathercode` dichiarato nel commento; neve solo con `hourly.snowfall_water_equivalent` > 0 nelle 24 h, con quota (`freezing_level_height` − 500 m, ±300 m) e mm equivalenti. Nel dataset 2026-11-10 la neve compare solo su Nord (Sondrio 0,2 mm oggi, Verbano-Cusio-Ossola 0,4 mm domani, Aosta 26,0 mm dopodomani).
- Contenuto della 1.2.4.69 (release sopra la 1.2.4.68) - **sintesi in stile bollettino e tendenza settimanale per macro-aree, zero conteggi di province nel testo visibile**. Solo client: nessuna modifica a `scripts/`, ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le righe `cp` del nome del file.
  - **15 frasi giornaliere (5 aree x 3 giorni).** Ogni frase dice: cielo (da `weathercode` 0/1/2/3, perche' `cloud_cover` non e' nel dataset: fallback dichiarato nella nota), fenomeno con classi misurate (debole >1 e <=14,5 mm, diffusa <=39,3, intensa oltre; rovesci se >=50% delle province bagnate ha un'ora 80-82/95-96/99 e il massimo supera 14,5 mm), range p25-p75 delle province bagnate e massimo con provincia e regione, fascia piu' piovosa (0-6/6-12/12-18/18-24) con l'ora di picco, temperature con minima e massima dell'area e trend di massime/minime rispetto a ieri (stazionarie se |delta| < 1,5 C), vento con direzione dominante (media vettoriale pesata su `wind_speed_10m`, 8 punti cardinali) e classe sulle raffiche (debole <28,6, moderato <=52,9, teso <=94,1, forte oltre km/h), range e provincia del massimo, quota neve (`freezing_level_height` - 500 m, scarto +/-300 m) solo con precipitazione o sotto i 2.000 m. Nessuna soglia di allerta, nessun consiglio. I conteggi di province restano solo nei `title`.
  - **5 frasi settimanali (una per area) da `weekly.json`.** Giorni che cambiano (run asciutti/piovosi), picco con range p25-p75 e massimo con provincia, massime in calo/rialzo tra due giorni (mediana delle massime dell'area), raffiche tese solo se superano 52,9 km/h. 25-45 parole per frase; nessun conteggio di province. Le 7 mini-celle per provincia restano invariate.
- Contenuto della 1.2.4.68 (release sopra la 1.2.4.67) - **sintesi nazionale per macro-aree e riepilogo settimanale nel pannello destro**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le righe `cp` del nome del file.
  - **`#italia-synth` per macro-aree.** Niente piu' estremi provinciali: per Oggi / Domani / Dopodomani una frase per ognuna delle 5 aree (Nord 47 province, Centro Tirreno 17, Centro Adriatico 11, Sud 18, Isole maggiori 14), con carattere (asciutto / pioggia debole / pioggia diffusa / rovesci / pioggia intensa), numero di province interessate su quelle con dato, neve, raffiche e range delle massime. Soglie dichiarate e misurate sulle 321 province-giorno del dataset 2026-11-10: debole <= 14,5 mm (p75), diffusa <= 39,3 mm (p90), intensa oltre; rovesci con >= 50% delle province bagnate e un'ora 80-82/95-96/99; vento >= 65 km/h (p75); caldo >= 25,0 C (p95), freddo <= 10,8 C (p10). La nota "sintesi dei punti provincia, non di un campo continuo" resta.
  - **`Prossimi 7 giorni`.** Nel pannello destro, dopo la sintesi a 3 giorni: 7 mini-celle NON cliccabili (giorno, icona WMO da `wmoToSvg`, max/min, prcp mm) e una frase nazionale deterministica (giorno piu' piovoso con numero di province, calo o risalita delle massime con i due valori). Fonte `data/latest/weekly.json` (schema `meteorisk.weekly/1`), scaricata UNA volta per sessione solo quando il pannello della provincia e' visibile e in modo non bloccante; 404 o payload malformato -> "tendenza non disponibile" senza eccezioni. Su mobile la riga scorre dentro `.wk-scroll` (`-webkit-overflow-scrolling: touch`), senza overflow della pagina.
  - **Cache invariata.** La sintesi a 3 giorni resta cachata per (dataset, provincia) e non viene ricalcolata a ogni frame dello slider; il weekly e' statico per sessione.
- Contenuto della 1.2.4.67 (release sopra la 1.2.4.66) - **sintesi nazionale Italia a larghezza piena, calcolata una volta per dataset**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le righe `cp` del nome del file.
  - **Blocco `#italia-synth`.** Card a larghezza piena (`grid-column: 1 / -1`) come seconda riga della grid `.container`, dopo `details-card`: toolbar, `map-card`, `#leaflet-map` e il pannello destro non si spostano. Tre colonne **Oggi / Domani / Dopodomani** (a <=600 px restano tre colonne piu' compatte, con font ridotto) aggregate dalle **107 province** del dataset derivato.
  - **Cosa mostra ogni colonna.** Province con pioggia **>1 mm** e **>10 mm** e massimo con la provincia; massima e minima nazionale con la provincia; raffica massima con la provincia; province con **CAPE sopra 200 J/kg** (soglia = **75° percentile pooled** misurato sulle 321 province-giorno, valore grezzo 190 arrotondato) con il massimo; province con **neve** per codice (71/73/75/77/85/86) con accumulo **n/d** (non e' nel dataset); ripartizione **Nord / Centro / Sud** da `regionsData.region` (**47 / 22 / 38** province su 107, il Sud include le Isole).
  - **Solo dati reali, zero rete.** Il calcolo usa i punti di `data/latest/meteorisk-points.json` (257 punti, `best_match`) dentro `applyStaticDataset`: **una volta per dataset**, nessuna richiesta aggiuntiva, nessun modello AI, nessun file nuovo. Ogni metrica dichiara **"N su M con dato"** ed esclude le province senza dato; nessun valore inventato.
  - **Frase legata al giorno selezionato.** La frase sopra le colonne segue il giorno scelto: `selectDay` chiama solo `renderItaliaSentence()`, senza ricalcolare i punti del dataset.
- Contenuto della 1.2.4.66 (release sopra la 1.2.4.65) - **sintesi deterministica a 3 giorni nel pannello destro**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le righe `cp` del nome del file.
  - **Blocco `#three-day-summary`.** Sotto la riga del rischio, tre colonne **Oggi / Domani / Dopodomani** (a <=600px tre righe, una card per giorno con i valori su due colonne interne, mai schiacciate in tre colonne da ~100 px). Per ogni giorno: temperatura massima e minima con l'ora del picco, pioggia totale con probabilità massima e fascia contigua con precipitazione > 0,1 mm (o "assente"), raffica massima e vento medio massimo con l'ora della raffica, CAPE massimo con il numero di ore sopra soglia, quota zero termico media e neve (equivalente acqua) se il campo esiste nel dataset.
  - **Solo dati reali, zero rete.** Il calcolo usa i campi già presenti in `data/latest/meteorisk-points.json` (72 ore x 257 punti, `forecast_days=3`): nessuna richiesta aggiuntiva, nessun modello AI, nessun testo generato. Le frasi di sintesi sono template deterministici. Un campo null su tutte le ore mostra **n/d**, mai 0; se è null solo in alcune ore si usano le ore valide e, sotto 18/24, il dettaglio dichiara quante ore sono state usate.
  - **Arrotondamenti dichiarati.** Temperatura 0,1 °C; pioggia 1 mm (0,1 mm sotto 1 mm); vento 1 km/h; CAPE 1 J/kg; quota zero termico 100 m (media del giorno); neve 0,1 mm.
  - **Soglia CAPE misurata.** 300 J/kg, scelta sulla distribuzione del dataset del 2026-11-10 (18.504 ore-punto): mediana 0, p95 170, p98 330, p99 440 J/kg; ore con CAPE >= 300 = 413 (2,23%), punti-giorno con almeno un'ora sopra = 104 su 771 (13,5%). La nota fissa del blocco dichiara che è **CAPE previsto dal modello NWP, non un temporale osservato**.
  - **Cache per (località, dataset).** Il risultato è memorizzato sullo store della località e ricalcolato solo quando cambia `datasetState.generatedAt` o la località: nessun ricalcolo a ogni frame dello slider. La frase si aggiorna cliccando una delle tre colonne, senza ricalcolare i numeri.
- Contenuto della 1.2.4.65 (release sopra la 1.2.4.64) - **confine di copertura Doppler e legenda delle fonti radar**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le righe `cp` del nome del file.
  - **Confine Doppler.** Nuovo pulsante `#btn-doppler` nel player radar, spento di default e visibile **solo** con il radar attivo (`isRadarActive === true`). Il confine viene letto da `data/radar/doppler_coverage.geojson` (**134 poligoni**, 17.051 punti, 397.313 byte) e disegnato con `L.geoJSON` su un pane dedicato `dopplerPane` con `zIndex 405`: sopra il raster radar (400), sotto i confini amministrativi (410). Stile: `#ff3b30`, weight 1.4, opacity 0.9, `dashArray "6 4"`, fillOpacity 0.035, `interactive:false`. Il valore del pulsante e' `Doppler: ON` / `Doppler: OFF`; la preferenza resta al reload in `localStorage` chiave **`meteorisk.dopplerCoverage.v1`** (`"1"`/`"0"`). Spegnendo il radar il layer sparisce e il pulsante torna nascosto. Misure CDP (Edge headless): **134** path con `stroke-dasharray` e **134** con stroke `#ff3b30` a radar acceso, **0** a radar spento; ON -> OFF -> ON = 134 -> 0 -> 134; reload con preferenza OFF = **0** path, con preferenza ON = **134**; **0 eccezioni JS** e **0 `console.error`**. Primo disegno una tantum: mediana **28,5 ms**, peggior caso **53,1 ms** a 1440x900, **41,1 ms** a 390x844; nessun costo per frame.
  - **Legenda fonti e badge sorgente.** Sotto la mappa compare `#radar-legend` con le fonti effettive (DPC Italia e OPERA CIRRUS / EUMETNET, CC BY 4.0), la percentuale di dominio con eco per ciascuna, il layer visibile e lo stato della fusione. La riga del MAE mediano dichiara valore e metodo: mediana degli MAE per anello di distanza (11 anelli con coppie su 3 frame, 85.569 coppie totali) -> **3,44 dBZ**, con la nota "Differenza fra prodotti, non un errore". Il badge `#sc-source-badge` nel pannello Struttura convettiva mostra la sorgente del record: `DPC + OPERA CIRRUS` (classe `ok`) con `opera.status = "ok"`, `Solo DPC: OPERA non raggiungibile` (classe `warn`) con `unavailable`, piu' uno stato `partial`. Misure: con il `latest.json` reale del run 2026-11-10T15:05:39Z il badge e' `ok` e la legenda mostra DPC **4.84%** e OPERA **11.33%** del dominio con eco; con la fixture `unavailable` il badge passa a `warn` e la legenda dichiara solo DPC. La legenda si aggiorna al cambio frame senza richieste aggiuntive.
- Contenuto della 1.2.4.64 (release sopra la 1.2.4.63) - **guida "?" sempre visibile, tooltip in parole, legende collassabili con memoria**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati, a `color_scales.json`, alle formule o ai calcoli; i workflow toccano solo le righe `cp` del nome del file.
  - **Pulsante "?".** `#help-btn` fisso in alto a destra (34x34, `z-index: 11500`, `top/right: 8px`), fuori dal flusso: nessun contenitore si sposta. Misure CDP: in viewport con `elementFromPoint` = `help-btn` a **1440x900** (1398,8 34x34), **390x844** (348,8 34x34) e **360x640**; **zero** sovrapposizioni con controlli interattivi e con i glifi dell'header (ultimo glifo della riga 2 del titolo a x=243, paragrafo da y=60). Fra 768 e 1279 px scende a `top: 86px`, dove la toolbar finisce a x=1036.
  - **Modale.** Tre sezioni in italiano semplice: (1) i sei gradini del colore province con le soglie del codice; (2) potenziale del modello NWP vs radar osservato, con la frase **"Potenziale alto non significa temporale in corso"** e un esempio con CAPE 1.800 J/kg; (3) ordine di lettura del pannello destro in 5 passi. Chiusura con **Esc**, click sullo sfondo e **X**; focus trap elementare; `role="dialog"`, `aria-modal="true"`. Misure: **1440x900** card 680x552 senza scroll; **390x844** card 366x804, corpo **710/710 senza scroll** e zero scroll orizzontale (364/364); **360x640** card 336x616 con **221 px** di scroll interno dichiarato.
  - **Tooltip.** `title` che spiegano il valore in parole: badge di rischio (`Rischio Alto / Estremo — livello 4 di 5 (Estremo): Potenziali fenomeni pericolosi. Potenziale ambientale del modello (NWP): ...`), indicatore grandine (CAPE con la fascia, WMAXSHEAR, SHIP, shear), chip SOI (`SOI 71/100 (nucleo, forma e persistenza); da 65 il record viene pubblicato; non e una probabilita`), badge sulla mappa (livello + significato + origine). Misurati **65 title informativi su 78**, **14 chip SOI** e **3 badge mappa** nel DOM.
  - **Legende collassabili.** Tre intestazioni generate (`#sc-legend`, `#live-legend`, `#fm-legend`) più le due esistenti (`#badge-legend-toggle`, previsioni/fonti): click per comprimere, titolo sempre visibile (head 32 px), stato in `localStorage` chiave **`meteorisk.legendCollapse.v1`**. Verificato: collassata -> reload -> ancora collassata; riespansa -> reload -> espansa.
  - **Tap su mobile.** I `title` non esistono al tocco: tap su `#zone-badge` (o `#hail-indicator`) apre un popover (**340x66**) con lo stesso testo, il modale resta chiuso (`modalHidden: true`) e si chiude toccando fuori.
  - **Eccezioni.** 0 eccezioni JS; unico 404 di rete `favicon.ico`. Suite `.mjs` 26 PASS / 2 FAIL (stessi due nomi della baseline) e `test_html_js_syntax.py` verde.
- Contenuto della 1.2.4.63 (release sopra la 1.2.4.62) - **la ricerca comuni normalizza la query**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati o a `color_scales.json`; i workflow toccano solo le righe `cp` del nome del file.
  - **Difetto.** Dopo una selezione il campo contiene `Nome (Regione)` e la geocoding API non risolve la parentesi: sulla 1.2.4.62 il campo precompilato `Roma (Lazio)` + Invio faceva **1 richiesta con `name=Roma (Lazio)`** e tornava «Nessun comune trovato».
  - **Fix.** Una funzione unica `citySearchQuery(raw)`, usata da **tutti** i percorsi (`oninput` dentro `handleSearch`, Invio, pulsante Cerca, evento nativo `search` dentro `runCitySearch`), toglie **solo un gruppo finale tra parentesi**, comprime i doppi spazi e trimma. Le parentesi non finali restano. Tabella verificata con richiesta reale: `Roma (Lazio)` -> `Roma` (1 richiesta, 1 risultato); `Milano (Lombardia)` -> `Milano` (1 richiesta, 2 risultati); `Reggio nell'Emilia (Emilia-Romagna)` -> `Reggio nell'Emilia` (1 richiesta, 1 risultato); `Rocca (TE) Centro` -> invariato (1 richiesta, 0 risultati); `  Roma  ` -> `Roma` (1 richiesta, 1 risultato); `()` -> stringa vuota (**0 richieste**, nessun errore).
  - **Caso reale.** 1.2.4.62 servita: prefill senza eventi + Invio -> **1 richiesta `name=Roma (Lazio)`, 0 risultati**. 1.2.4.63: **1 richiesta `name=Roma`, 1 risultato `Roma (Lazio)` selezionabile**; identico col click sul pulsante (focus che resta su `#city-search`). I 6 casi della 1.2.4.62 restano verdi. Mobile 390x844 DPR 2: riga **344 px** (input 294 + gap 6 + pulsante **44x44**), `scrollWidth` **390**, mappa **y=369 h=473 bottom=841 invariata**.
- Contenuto della 1.2.4.62 (release sopra la 1.2.4.61) - **ricerca comuni con gesto esplicito: pulsante Cerca e Invio**. Solo client: nessuna modifica a `scripts/` (motore, renderer, dataset), ai workflow dei dati o a `color_scales.json`; i workflow toccano solo le righe `cp` del nome del file.
  - **Pulsante Cerca.** `#city-search` aveva solo `oninput`: nessun pulsante, nessun gesto esplicito. Ora c'e' un pulsante con `aria-label="Cerca comune o provincia"` e icona lente nella stessa riga, a destra, `mousedown` con `preventDefault()` per non rubare il focus all'input. Misure CDP: **390x844 DPR 2** riga **344 px** (input 294 + gap 6 + pulsante **44x44**), `scrollWidth` **390** (zero overflow), `#leaflet-map` **y=369, h=473, bottom=841 invariata**; **1440x900** riga **362 px** (input 314 + gap 8 + pulsante **40x38**), mappa **135,201 754x640 invariata**. Click reale: **1 richiesta**, focus che resta su `#city-search`.
  - **Invio esplicito.** `keydown` su `Enter` e `NumpadEnter` legge `el.value` a runtime, chiama `preventDefault()` e rilancia `handleSearch(query,{explicit:true})`; **nessuna guardia `lastQuery === query`** (verificata assente nel codice), quindi due Invii fanno due richieste. Caso del difetto misurato: sulla 1.2.4.61 campo precompilato `Roma (Lazio)` senza eventi (autofill) + Invio -> **0 richieste, lista none**; sulla 1.2.4.62 -> **1 richiesta, lista block**. Doppio Invio = **2**, `NumpadEnter` = **1**, evento nativo `search` = **1** (soppresso entro 350 ms dal keydown: keydown+search = **1**), campo vuoto = **0 richieste e nessuna eccezione**, `zzzz` = **1 richiesta con messaggio esplicito**. Al `DOMContentLoaded` nessuna ricerca automatica con valore gia' presente.
- Contenuto della 1.2.4.61 (release sopra la 1.2.4.60) - **chiusura LIVE senza etichette residue e mobile misurato**. Solo client: nessuna modifica a `scripts/` (motore, renderer, `build_meteorisk_dataset.py`), ai workflow dei dati o a `color_scales.json`; i workflow toccano solo le righe `cp` del nome del file.
  - **Difetto 1: chiusura del pannello LIVE.** Sulla 1.2.4.60 il ramo else di `toggleLivePanel()` chiamava `stopLivePanel()` ma non `stationsSetActive(false)`: `liveShowStations` restava `true`, il canvas delle centraline (pane z 560) restava sulla mappa (696x946, 52.200 pixel dipinti) e `stationsAgeTimer` continuava a girare. Ora la chiusura azzera lo stato, toglie la classe `on` da `#live-toggle-stations` e chiama `stationsSetActive(false)`: misurati **0 pixel dipinti**, canvas assente dal pane, **0 richieste** a `data/stations/*` nei 30 s, select `#mnw-source-select` invariato. Alla riapertura lo stato e' OFF (default di sessione).
  - **Difetto 2: mobile.** Misure CDP a 390x844 DPR 2 e 360x640 DPR 1: la mappa partiva a **y=497** (h 473/358) per 232 px di toolbar in 3 righe; il pannello LIVE in flusso la spingeva a **y=813**; tap target <32 px **5/23** (chiuso) e **15/33** (polare, zoom 26x26 a y=934 fuori viewport); testo <11 px **54/95**. Dopo: toolbar in una riga scorrevole da 44 px (232 -> **114**), mappa a **y=369** (bottom 842 a 390x844), LIVE fisso in basso con `overflow-y:auto` che non sposta la mappa, tap target <32 px **0/23** e **0/33** (zoom 32x32 a y=798), testo <11 px **8/95**. Disco polare invariato: diametro **334,1 px CSS = 0,96*348**. Desktop 1440x900 identico (mappa 135,201 754x640; toolbar 120,82 1200x42; tap 15/23; testo 28/95).
- Contenuto della 1.2.4.60 (release sopra la 1.2.4.57) - **modelli coperti letti dal dataset, perimetro Pro dichiarato, cache del confronto per localita'**. Solo client: nessuna modifica a `scripts/` (motore, renderer, `build_meteorisk_dataset.py`), ai workflow dei dati o a `color_scales.json`; i workflow toccano solo le righe `cp` del nome del file.
  - **La lista dei modelli coperti non e' piu' cablata.** Si legge da `metadata.json` -> `models_covered` + `models_derived` a ogni caricamento (fallback all'array statico solo se il campo manca) e si usa in `initWeatherData`, `loadStaticDataset`, `applyStaticDataset`, nel cambio modello, nel pannello confronto, nell'Ensemble e nel grafico. Lo store di provincia di ogni modello coperto si costruisce dal payload gia' scaricato: `points[].models[modello]` nel payload a punti, `series`/`daily` + `model_series[modello]`/`model_daily[modello]` nel payload compatto (stessa forma, nessuna trasformazione dei valori); `dual_best_ecmwf` resta il merge client-side di `best_match` + `ecmwf_ifs`.
  - **Perimetro Pro dichiarato.** Il dataset pubblica `best_match`, `ecmwf_ifs` e il dual derivato; `gfs_seamless` e `italia_meteo_arpae_icon_2i` restano sul percorso API per scelta di perimetro, non per un guasto, e il pannello lo scrive ("disponibile solo in Sviluppo: il dato non e' nel dataset") con richieste stimate e peso. Il primo 429 apre un **gate unico** con countdown a schermo che ferma i cicli live: nessuna attesa silenziosa di 60 s per coordinata e nessun retry a raffica.
  - **Orizzonte derivato dagli array.** 72 h = 3 giorni (48 h = 2): day mapping, pulsanti giorno, pannello confronto e grafico leggono la lunghezza reale delle serie, e il grafico non inventa ore oltre la fine dell'array.
  - **Confronto modelli: 0 richieste cambiando giorno.** La chiave di cache non contiene piu' il giorno (il record contiene gia' tutti i giorni disponibili), quindi cambiare giorno con la stessa localita' costa 0 richieste invece di 1.
- Contenuto della 1.2.4.57 (release sopra la 1.2.4.56) - **dataset prima dell'API in ogni
  pannello, confronto modelli in cache, slider con debounce**. Solo client: nessuna modifica a
  `scripts/` (motore, renderer, `build_meteorisk_dataset.py`), ai workflow dei dati o a
  `color_scales.json`; i workflow toccano solo le 3 righe `cp` del nome del file.
  - **Confronto modelli: da 4 richieste per azione a 1-2, e 0 a parita' di chiave.** Misure
    della 1.2.4.56 (Edge headless, cache disabilitata): 4 richieste per **ogni** `updateUI()`
    (apertura, cambio giorno, un passo di slider, click provincia) — ECMWF daily, GFS daily,
    ECMWF hourly, GFS hourly — tutte a `forecast_days=7` mentre il pannello ne mostra 3; le
    stesse 4 URL partite **5 volte in 11 minuti = 20 richieste, 4 uniche** (80% sprecate); un
    drag completo dello slider `0->24` = **96 richieste**. Ora `daily` e `hourly` viaggiano
    nella **stessa** chiamata, **una richiesta per modello**, `forecast_days=3`, **cache** per
    chiave `(lat, lon, giorno, modelli)` con TTL **10 minuti** e **promise condivisa** se la
    stessa chiave e' gia' in volo.
  - **Gerarchia dataset -> API, dichiarata.** Prima il dataset gia' pubblicato su GitHub
    (`data/latest`, 9.294.452 B, `models_covered` = `best_match` + `ecmwf_ifs`,
    `forecast_days` = 3, 257 punti): il pannello prende **ECMWF dal payload gia' scaricato**
    (0 richieste) e sulla rete resta solo **GFS**, che il dataset **non copre** (lacuna
    dichiarata nel pannello, non errore). La **run operativa GFS** dell'Ensemble (deterministica
    `gfs_seamless`, duplicato di `best_match`) legge il payload; resta API solo `ensemble-api`,
    che non ha equivalente locale. Il grafico orario usa il payload per le province e l'API solo
    per le localita' fuori dataset (es. La Caletta). I **5 campi daily** e i **5 hourly** del
    pannello sono verificati contro il payload (chiave mancante -> record scartato e ricaduta
    sull'API), non assunti.
  - **Niente percorso live quando il dataset esiste, e 429 con attesa.** Un errore transitorio
    (rete, timeout, 5xx, payload incompleto) ritenta **una volta dopo 1 s** e **non** fa partire
    le 257 richieste (misurato sulla 1.2.4.56: pulsante Aggiorna -> **257 richieste, peso 2.808,
    406 s**); si passa all'API solo con **404** o **status != live**, e allora il percorso live
    parte con i **soli 107 capoluoghi** (peso dichiarato nel messaggio) invece di 257, con tutti
    i punti solo su un secondo click esplicito. Sul **429** il pannello rispetta l'attesa letta
    dal `reason` dell'API (fallback 60 s) e mostra «Limite API raggiunto, riprovo tra Ns»
    invece di ripartire al successivo `updateUI` (1 tentativo, nessun backoff: misurato).
  - **Slider orario: debounce 300 ms su `input`, commit immediato su `change`.** Un drag
    completo non chiama piu' `updateUI()` a ogni passo; a parita' di chiave il confronto
    modelli non fa richieste.
- Contenuto della 1.2.4.56 (storico, release sopra la 1.2.4.55) - **tre cause di cache, misurate**:
  - **CAUSA 1 - il Service Worker ignorava `request.cache`.** Il client chiede la timeline con
    `cache: 'no-store'` e l'index con `cache: 'no-cache'`, ma `staleWhileRevalidate` rispondeva
    `if (hit) return hit;` **prima** della rete: con un `index.json` vecchio in CacheStorage il
    player chiedeva gli 8 frame di una run gia' potata, tutti 404, e la mappa restava vuota
    («Nessun frame caricabile: 8 tentativi consecutivi falliti» - misura della diagnosi). Ora
    `request.cache` ha la priorita' su ogni regola: `no-store` = solo rete (la cache non si legge
    nemmeno in errore), `no-cache`/`reload` = rete sempre e cache ammessa solo in errore/5xx,
    marcata `X-MRI-Cache: stale`; la risposta ok aggiorna la cache. La navigazione e' l'eccezione
    dichiarata (un reload puo' arrivare con `reload`): resta network-first con timeout e cache.
    In piu' gli indici aggregati (`index.json`, `timeline.json`, `color_scales.json`) passano a
    **network-first con timeout 2000 ms** per le richieste a cache di default. **MISURATO in
    browser: 2.021 ms** con header `stale`, contro i **10,2 ms** del vecchio
    stale-while-revalidate. INVARIATI: WebP cache-first, `latest.json` e gli altri JSON del
    branch in stale-while-revalidate. Il player riprogramma una rivalidazione 2 s dopo una
    risposta stale (max 3 giri) e ricostruisce i frame **solo se `generated_at` cambia**.
  - **CAUSA 2 - un errore transitorio diventava definitivo.** `cacheFirst` rispondeva 504 se
    la rete falliva senza copia; su un `<img>` l'errore finiva in `fmDeadWebpRemember`, il
    player saltava il frame e dopo lo sblocco quel WebP non veniva piu' richiesto (ripiego
    `.om` da **512.710-525.014 B** in 206 Range contro **~319 KB** del WebP, mappa vuota nel
    frattempo: misura della diagnosi), e la blacklist si azzerava solo ricaricando la pagina.
    Ora, sul solo percorso di errore, una **probe HEAD** distingue 404/410 (frame non
    pubblicato -> blacklist per la vita del run, come la 1.2.4.23) da errore di rete/5xx/timeout
    (**nessuna blacklist**: retry del frame corrente con backoff **1 s / 3 s / 9 s**, tetto 3;
    esauriti, `.om` per quel solo rebuild senza marcare il frame).
  - **CAUSA 3 - la navigazione con timeout 3 s serviva la build precedente.** L'html della
    1.2.4.55 pesa **2.294.179 B**: a 3 s servono **>=6,12 Mbit/s**, sotto quella soglia il SW
    serviva la build in cache e chi aveva una versione vecchia non vedeva le mappe nuove. Il
    timeout della sola navigazione passa a **10000 ms**; se la rete arriva **dopo** e la build
    e' diversa (ETag/Last-Modified/Content-Length) il SW manda un `postMessage` ai client e
    compare il banner `#app-update` gia' esistente, senza ricaricare e senza bloccare il primo
    paint (la fetch tardiva e' tenuta viva da `event.waitUntil`).
  - **Misure in browser (Edge headless + CDP, server locale con due stati degli indici reali).**
    Cache popolata dalla run `20261028T000000Z`, server che pubblica la `20261028T030000Z`: la
    **1.2.4.55** resta sulla run vecchia e chiede `runs/20261028T000000Z/...`; la **1.2.4.56**
    mostra `generated_at 2026-10-28T09:01:19Z` e chiede `runs/20261028T030000Z/...`. Frame in
    cache del SW: **2/2** dopo il primo caricamento; alla riapertura i WebP arrivano dal SW
    (`fromServiceWorker: true`). WebP con 5xx poi 200: **nessuna blacklist**, retry a 1 s,
    frame caricato (`Frame 41/93`); WebP 404: blacklist immediata e salto al frame successivo.
    Index con rete a 5 s: risposta dalla cache in **2.021 ms** con `X-MRI-Cache: stale`.
    Navigazione con html a +12 s: build dalla cache in **10.244 ms** (`transferSize 0`), banner
    nascosto al load e visibile dopo la risposta tardiva, cache aggiornata alla build nuova.
    Rivalidazione con `generated_at` identico: **1** rivalidazione eseguita, `fmTimeline` e
    `fmWebpIndex` **stessi oggetti**, `fmWebpGeneration` invariato (nessun rebuild).
    0 eccezioni JS.
  - **Test**: `test_sw_cache_policy.mjs` **83 PASS / 0 FAIL** (prima 41/0; le asserzioni nuove
    coprono `request.cache`, network-first 2 s, il marker stale, 404 vs 5xx e l'avviso di build
    nuova); `test_html_js_syntax.py` **1 passed**; suite `.mjs` **26 PASS / 2 FAIL**, gli stessi
    due FAIL pre-esistenti della baseline (`contract_dataset_loader` 257 errori,
    `test_fm_webp_fastpath` A15c).

- Storico - Contenuto della 1.2.4.55 (release sopra la 1.2.4.54) - **una modifica, solo documentale nel
  pannello "Fonti Dati & Metodologie"**:
  - **Nuova sezione "Osservazioni al Suolo — Rete di Centraline"**, subito dopo i METAR:
    MeteoHub (Agenzia ItaliaMeteo / CINECA, portale del progetto MISTRAL), **4.269 stazioni su
    26 reti** nel file del 2026-10-27T13:20:25Z (ARPA regionali e MeteoNetwork, **1.045**
    MeteoNetwork), campi temperatura a 2 m, umidità relativa, vento a 10 m e precipitazione.
    **Nessuna visibilità** e **nessuna pressione al livello del mare**: la sorgente espone solo
    la pressione di stazione (`B10004`, livello 1.0.0.0), non riducibile senza la quota.
    Licenza **CC BY 4.0** con attribuzione per ente nel campo `attribution` di
    `data/stations/latest.json`; aggiornamento ogni **10 minuti** (`stations.yml`, cron
    `*/10 * * * *`), latenza mediana misurata **37,7 minuti**, **99,11%** delle osservazioni
    entro **90 minuti**, scarto client a 90 minuti (`STATIONS_MAX_OBS_AGE_MIN`). Periodo di
    accumulo dichiarato per stazione (`precipitation_period_s`: 60, 300, 900, 1.800, 3.600 s
    prevalenti, 600 s su 202 stazioni, due casi a 180/360 s), quindi i millimetri non sono
    confrontabili senza normalizzare. Copertura non uniforme (da 1 a 1.045 stazioni). I dati
    sono **osservati, non previsti**, su uno strato indipendente dal pannello LIVE.
  - **Riferimento morto corretto**: la sezione "Mappe Previsionali" citava `fm2-cache` (branch
    storico, non più scritto da alcun workflow). Ora indica `fm2-rendered` per i WebP e gli
    indici aggregati (scrittore unico `forecast-maps-index.yml`) e i cinque branch per
    fornitore (`fm2-dwdicon`, `fm2-dwd`, `fm2-ecmwf`, `fm2-ncep`, `fm2-meteofrance`) per i
    frame `.om`.
  - **Verificato senza modifiche**: i **7 domini** delle mappe sono 7 anche nei workflow di
    `main`; le risoluzioni dichiarate tornano con i manifest (`dwd_icon_eu` dx 0,0625° =
    6,95 km in latitudine; `dwd_icon` dx 0,125° = 13,9 km N-S e 9,8 km E-W a 45°N).
- Storico - Contenuto della 1.2.4.54 (release sopra la 1.2.4.53) - **due modifiche, entrambe sul client**:
  il **secondo toggle "Centraline"** nel pannello LIVE e la **rimozione della sincronizzazione**
  fra selettore della sorgente e strato delle etichette.
  - **Due toggle affiancati e indipendenti.** `#live-toggle-stations` ("Centraline") sta accanto a
    `#live-toggle-supercells` ("Struttura convettiva") nello stesso `.sc-toggles`, con la stessa
    classe `.sc-toggle`: rettangoli misurati **112,47x17** e **66,91x17 px**, stessa riga
    (`y=174`), altezza identica, distanza **6 px**. I due non si escludono.
  - **Cosa accende.** ON: carica `data/stations/` se serve e mostra il canvas delle etichette, la
    legenda `#live-stations-box` e la riga di stato `#live-stations-status`; OFF: rimuove lo
    strato dal DOM, nasconde legenda e stato e ferma il timer di refresh (60 s). Lo stato e' una
    variabile di sessione (`liveShowStations`), non `localStorage`: al reload parte OFF
    (misurato: `localStorage` vuoto, dopo il reload toggle OFF e canvas assente).
  - **Ortogonale al selettore.** `#mnw-source-select` resta a **tre voci** (`live`, `model`,
    `stations`) e il ramo `renderStationsExtract` resta: il selettore sceglie cosa mostra il
    **pannello**, il toggle accende lo **strato** sulla mappa. `refreshMnwPanel()` non chiama piu'
    `stationsSetActive`, `toggleLiveStations()` non legge ne' scrive `select.value`.
  - **Sei combinazioni verificate** (select x toggle): `select.value` invariato prima e dopo il
    click in **6/6**, **0 eccezioni JS**. Con `stations` + toggle OFF il pannello mostra le
    centraline e la mappa **non** ha etichette (canvas assente, **0** pixel); con `live` + toggle
    ON le etichette stanno sopra i METAR; con `model` + toggle ON sopra l'estratto modelli.
  - **Misure dello strato** (zoom 7, canvas **754x640**, filtro 90 minuti invariato): **4.182/4.275**
    centraline attive, **1.796** candidate, **94** etichette (griglia **32 px**), **147** scartate
    per collisione, **0** intersezioni verificate a coppie su **4.371** coppie, **51.087** pixel
    dipinti, **6,2-46,1 ms** di disegno. Con OFF: canvas rimosso e **0** pixel dipinti.
  - **Difetto pre-esistente corretto.** `fetchWithTimeout()` passava `options.priority` (numero
    della coda interna, es. `40`) dentro `fetch()`; `RequestInit.priority` accetta solo
    `high|low|auto`, quindi l'**Estratto Modelli** falliva prima della rete con `40 is not a valid
    enum` anche nella 1.2.4.53. Ora `delete opts.priority` sulla copia passata a `fetch` e il
    pannello modello carica (misurato: Open-Meteo, **19,6 °C**).
  - **Nebbia e Sviluppo.** `#metric-tab-fog` resta dietro lo switch (none / flex / none), i due
    toggle restano visibili e alti **17 px** in tutti e 3 gli stati.
- Storico - Contenuto della 1.2.4.53 (release sopra la 1.2.4.52) - **due modifiche, entrambe sul client**:
  le centraline osservate diventano **etichette con la temperatura** (rettangoli arrotondati,
  fondo a bande della scala `temperature_2m`, testo a contrasto calcolato, zero sovrapposizioni)
  e la **Struttura convettiva (SOI)** torna visibile nel pannello LIVE per tutti.
  - **Etichette, non puntini.** Con la sorgente "Centraline" ogni stazione visibile e' un
    rettangolo arrotondato (testo **11 px**, angoli 3 px, **32x15 px** misurati sul contesto) con
    la temperatura a 2 m, **una cifra decimale e la virgola** (`13,8`). Il valore senza
    temperatura **non si disegna** (nessun `--`, nessun `n/d`).
  - **Fondo = banda della scala delle mappe.** I **42** breakpoint e i **42** colori di
    `temperature_2m` (**-80..+50 °C**, ultima banda aperta) sono copiati identici da
    `scripts/forecast_v2/color_scales.json` e registrati in `FM_COLOR_SCALE_OVERRIDES` come
    `FM_TEMP2M_COLOR_SCALE` (registro da **21** a **22** chiavi). La scala `temperature` della
    libreria (wml 0.2.2) e' **identica** voce per voce: mappa, legenda ed etichette usano lo
    stesso array.
  - **Testo scelto per contrasto, non a occhio.** Nero `#000000` o bianco `#ffffff`, quello con
    il rapporto WCAG maggiore: **42/42 bande >= 4,5:1**, minimo **4,87:1** (banda -40 °C). Con
    `#0f172a`/`#f8fafc` tre bande restavano sotto (4,14 / 4,21 / 4,46).
  - **Zero sovrapposizioni.** Griglia di occupazione di **(larghezza + 2) x (altezza + 1) px**
    (**34x16**): ogni etichetta marca tutte le celle che copre, quindi due rettangoli possono
    intersecarsi solo se condividono una cella. Ordine per **osservazione piu' recente**: chi
    collide viene scartato (vince la piu' recente). Tetto **250** etichette: la decimazione
    **12->16->24->32->48->64 px** alza il lato finche' non scende sotto il tetto.
  - **Misure (Edge headless, CDP, canvas 754x640, filtro 90 minuti invariato).** File reale
    **4.246** stazioni / **4.105** attive: **60** etichette a zoom 6. Con una **fixture
    dichiarata** (tutte le 4.246 con `obs_time` = adesso, 3.364 con temperatura, coordinate e
    valori reali): **63 / 93 / 91** etichette a zoom **6 / 7 / 8**, **0** sovrapposizioni
    geometriche, **161 / 117 / 55** scartate per collisione, tempo di disegno (mediana su 20)
    **19,1 / 11,7 / 8,9 ms** (soglia 60). Testi intercettati da `fillText`: `16,8` `17,8` `12,5`
    `13,5` `17,1`, **91/91** conformi a `xx,x`.
  - **Click.** Il popup si apre sul **rettangolo** dell'etichetta; il canvas resta
    `pointer-events:none`, quindi un click lontano non viene rubato alla mappa (verificato a
    40,700 px: nessun popup).
  - **Struttura convettiva (SOI) di nuovo visibile per tutti.** `#live-toggle-supercells` non ha
    piu' `style="display:none"` e `toggleSviluppo()` non lo nasconde piu' fuori da Sviluppo. La
    **nebbia resta dietro lo switch**. Corretto nello stesso punto un difetto reale:
    `toggleScRadar()` aggiungeva `active` ma l'inline `display:none` del markup vinceva su
    `.panel-live.active{display:flex}`, quindi il pannello restava chiuso; ora azzera l'inline
    (misurato: `flex`, altezza **312 px**, e di nuovo `none` a altezza 0 al secondo click).
  - Non toccati: filtro delle osservazioni a **90 minuti**, nebbia dietro lo switch, popup e hover
    con tutti i campi, attribuzione CC BY 4.0, mappe previsionali, player.
- Storico - Contenuto della 1.2.4.52 (release sopra la 1.2.4.51) - **due modifiche, entrambe sul client**:
  la legenda delle temperature a 850 e 500 hPa che segue la mappa (scale copiate identiche dal
  JSON del renderer, commit `a449322a`, che finora il client non registrava) e la regione
  **Europa** dei domini globali allargata al **Nord Atlantico** (renderer gia' aggiornato,
  commit `dc9a31b6`).
  - **`temperature_850hPa`: 34 bande da 2 °C, da -32 a +34 °C** (ultima banda aperta
    `[34, +inf)`), in `FM_COLOR_SCALE_OVERRIDES` come `FM_T850_COLOR_SCALE`. Prima la variabile
    non aveva override e la libreria la risolveva per prefisso sulla scala di `temperature`
    (**42 bande -80..+50 °C**): il rosso arrivava solo verso **+38/+40 °C**, quindi i valori reali
    di 850 hPa (**0 °C contro +8 °C**, la differenza che decide la neve in quota) cadevano su tre
    verdi quasi uguali. Range tarato su **10.724.490** celle misurate (15 frame `.om`, 5 domini x
    3 frame): min **-32,1**, p50 **+2,9**, max **+32,6**. **0 °C** resta il verde menta
    `#72E8A5` e la zona **-18..0 °C** e' **identica** alla rampa precedente.
  - **`temperature_500hPa`: 27 bande da 2 °C, da -46 a +6 °C** (ultima banda aperta
    `[6, +inf)`), in `FM_COLOR_SCALE_OVERRIDES` come `FM_T500_COLOR_SCALE`. Con la rampa
    generica il rosso stava a **+38 °C** su un livello che in Italia sta fra **-27 e -7 °C**: la
    mappa era tutta blu. Stessa misura: min **-45,5**, p50 **-18,7**, max **+5,6**; prime **19**
    voci della rampa piu' **8** verdi/gialle, saltando `#11DC3D` (indistinguibile dalla precedente,
    dE2000 **2,0**).
  - Il registro `FM_COLOR_SCALE_OVERRIDES` passa da **19** a **21** chiavi.
  - **Regione `europe` dei 4 domini globali: da `bbox [30, -30, 72, 50]` a `[30, -70, 75, 45]`**,
    cioe' **Labrador, Groenlandia meridionale, Islanda e Azzorre**. Serve perche'
    `fmApplyRegion` **interseca** il bbox della regione con i bounds della run: con il riquadro
    vecchio il Labrador a **60W** sarebbe stato tagliato anche se il WebP lo contiene. Il
    renderer copre ora **30..75N / 70W..45E** con output **921x679** (prima 1121x1111): area piu'
    grande e **file piu' leggeri**, **-27,2%** di byte su `ecmwf_ifs025` e **-31,5%** su
    `dwd_icon` (misurati dal renderer), cifre **8,19 px** a schermo. **Invariati**
    `FM_GLOBAL_DOMAINS`, `fmDomainRegionIds` e i 3 domini regionali: con `dwd_icon_eu` la vista
    Europa resta **34..62N / 15W..40E**.
  - Non toccati: `temperature_2m` (resta -80..+50), `temperature_10hPa`, nebbia dietro lo switch,
    centraline del LIVE, zoom polare, legenda dam, fix mappe.
- Storico - Contenuto della 1.2.4.51 (release sopra la 1.2.4.50) - **tre cose, tutte sul client**.
  - **Il selettore di modalità è eliminato e torna lo switch "Sviluppo" del footer** (dov'era
    nella 1.2.4.47). Rimossi per intero: il markup `#ui-mode-switch` con i due pulsanti
    Pro/Sviluppo, il CSS `#ui-mode-switch`/`.uim-btn` con
    `body:not([data-ui-mode="sviluppo"]) .dev-only`, la regola
    `#app-footer .dev-switch { display:none !important; }`, `readUiMode`/`applyUiMode`/`setUiMode`,
    `uiMode`/`UI_MODES`/`UI_MODE_KEY`/`UI_MODE_LEGACY_KEY`, lo script di pre-paint che scriveva
    `data-ui-mode` e la chiamata di boot. `isSviluppoActive` è pilotato **solo** da
    `toggleSviluppo()`; le chiavi `meteorisk.uiMode.v2` e `meteorisk.uiMode` vengono **rimosse**
    alla prima apertura. Le classi `.dev-only` non esistono più: **Conv./Grandine/Nebbia/SOI** le
    accende e le spegne `toggleSviluppo()` con `style.display` (e uscendo da sviluppo chiude timer e
    layer). Misurato in stato normale: **19 pulsanti** visibili, **3**
    `<select>`, **0** elementi con id `ui-mode-switch`, **0** `data-ui-mode` nel DOM,
    `typeof setUiMode === 'undefined'`, switch del footer visibile e cliccabile. Confronto con la
    1.2.4.47: stessi **20** pulsanti, **differenza di insieme vuota**.
  - **Terza sorgente "Centraline (osservato, ~30 min)"** nel selettore del pannello live: legge
    `data/stations/index.json` su Pages e, se non risponde, `data/stations/latest.json` su
    `raw.githubusercontent` (se rispondono 404 **entrambi** compare un messaggio, nessuna
    eccezione). Filtro `obs_time` entro **90 minuti**; disegno su **un canvas** con
    **decimazione dichiarata** (griglia di **16 px** nello spazio dello schermo, una
    stazione per cella — la piu' recente — lato 12/16/24/32/48/64 px oltre il tetto di
    **600** punti); colore **continuo** per temperatura (-10..+40 °C) con legenda; popup e
    hover con nome, **ente** (attribuzione per rete del file), eta' dell'osservazione,
    temperatura, umidita', vento e pioggia **normalizzata** su `precipitation_period_s`; campi
    mancanti **omessi**. Attribuzione **CC BY 4.0** visibile nel pannello e nel popup. Pannello
    LIVE con **"ultimo aggiornamento: N min fa"**, **attive/totali** e badge **"dato fermo"**
    oltre **2 ore**. Misurato: index.json **542.989 byte** / **4205 stazioni**,
    latest.json **1.063.821 byte**, **1787** attive entro 90 min, **471**
    punti disegnati a zoom 6 in **908 ms**.
  - **Nebbia solo con lo switch**: il tab `#metric-tab-fog` e il badge `id:'fog'` di
    `computeActiveRisks` esistono solo con `isSviluppoActive === true`. Soglie **70/85/95**,
    `FOG_BADGE_MIN` e `case 'fog'` **invariati**. Misurato: **7** tab metriche e
    **0** badge nebbia sulle **107** province in stato normale, **10** tab
    e **0** province con badge con lo switch ON.
- Storico - Contenuto della 1.2.4.50 (release sopra la 1.2.4.49) - **la modalita' "Semplice" e'
  eliminata, non nascosta: restano DUE modalita', `pro` (default) e `sviluppo`**. Solo client.
  - **Rimosso per intero**: il pulsante "Semplice" dal selettore, la legenda `#easy-legend` con il
    suo markup, le **6** regole CSS `body[data-ui-mode="easy"]` piu'
    `body:not([data-ui-mode="easy"]) #easy-legend`, la classe `.easy-hide` da **25** punti del
    markup, `easyRiskSentence` con il dizionario `EASY_RISK_WORDS` e `easyPeriodWord`, il ramo
    `if (uiMode === 'easy')` in `buildRiskTooltip` e il gate `uiMode !== 'easy'` nel
    raggruppamento dei badge.
  - **Selettore a 2 pulsanti**: con profilo nuovo **22 pulsanti** visibili, **3 `<select>`** e
    almeno **13** acronimi; nel DOM servito la parola "Semplice" non compare piu' (**0**
    occorrenze) e le eccezioni JS sono **0**.
  - **Migrazione**: chi ha `easy` salvato in `meteorisk.uiMode.v2` parte in **`pro`** e la chiave
    viene **riscritta** a `pro`; `sviluppo` resta `sviluppo`.
- Storico - Contenuto della 1.2.4.49 (release sopra la 1.2.4.48) - **la pagina si apre di nuovo in
  `pro`**; le tre modalita' (`easy` / `pro` / `sviluppo`) restavano una **scelta** nel selettore.
  Solo client: nessuna modifica a `scripts/`, al renderer, al player o ai workflow dei dati oltre
  alle righe `cp`.
- Storico - Contenuto della 1.2.4.48 (release sopra la 1.2.4.47) - **tre modalita' di visualizzazione
  (`easy` / `pro` / `sviluppo`) scelte da un selettore in toolbar e ricordate in `localStorage`**.
  Solo client: nessuna modifica a `scripts/`, al renderer, al player o ai workflow dei dati oltre
  alle righe `cp`.
  - **`easy` (default nella 1.2.4.48, non piu' dalla 1.2.4.49)**: 6 pulsanti visibili, 0 `<select>`, 0 acronimi e 58
    parole di testo visibile (misurate); legenda a 3 classi in parole (Nessun rischio / Attenzione /
    Forte) al posto di quella tecnica; tooltip di provincia con UNA frase in italiano da un
    dizionario chiuso (max 12 parole, 0 sigle), es. "Oggi nebbia molto fitta e vento forte.".
  - **`pro`**: la UI completa (23 pulsanti, 3 `<select>`, 327 parole, 25 token in maiuscolo su 13
    distinti); rispetto alla 1.2.4.47 la differenza di insieme dei pulsanti e' **solo** i 3 del
    selettore, e le `<select>` sono le stesse.
  - **`sviluppo`**: `pro` piu' i pannelli e i tab tecnici gia' esistenti (SOI "Struttura
    convettiva", tab Conv. e Grandine, selettori shear e livello grandine, Meteociel, Fonte API,
    Nuovi Indici): 42 pulsanti, 19 `<select>`, 706 parole, 57 token su 25 distinti.
  - **Un solo stato** (`uiMode`, chiave `meteorisk.uiMode`) con **mappatura esplicita**
    `isSviluppoActive = (mode === 'sviluppo')`; la visibilita' la decide il CSS con
    `body[data-ui-mode=...]` e le classi `.easy-hide` / `.dev-only`. Tornando in `easy` i pannelli
    di `pro` vengono **chiusi davvero** (non solo nascosti): con il solo CSS la mappa del rischio
    restava senza i **107** poligoni delle province (difetto noto "pannelli chiusi -> 0 poligoni").
- Storico - Contenuto della 1.2.4.47 (release sopra la 1.2.4.46) - **la vista polare si puo' zoomare fino a
  3x e trascinare**, **la legenda del geopotenziale a 500 hPa si legge in decametri con una
  tacca per banda** e **il pannello mappa desktop passa da 560 a 640 px**. Solo client: nessuna
  modifica a `scripts/`, al renderer, al player o ai workflow dei dati oltre alle righe `cp`.
  - **Zoom e trascinamento della vista polare (`north`)**: due pulsanti (`-` e `+`, passo
    **1,25x**), **rotella** ancorata al cursore (passo **1,15x**) e **trascinamento** del disco,
    con `FM_POLAR_ZOOM_MIN = 1` e `FM_POLAR_ZOOM_MAX = 3`. Il tetto a 3 si misura sul WebP
    **1000x1000**: al pannello 754x560 un pixel di immagine vale **0,538 px** di schermo, a zoom 2
    vale **1,075** (upscale 1,075x, testo ancora nitido), a zoom 3 vale **1,613**, a zoom 4
    varrebbe **2,15** e le cifre cotte nel raster sarebbero sfocate, perche' il client non
    conosce isolivelli e valori e non puo' ridisegnarle.
  - **Un solo punto di trasformazione** (`fmPolarGeometry`): disco pre-proiettato, riproiezione
    per pixel del frame Mercator, terra, coste, confini, reticolo e cerchio di bordo passano tutti
    da `{R0, R, cx, cy, zoom}`; se il campo fosse trasformato e le coste no, i due si
    separerebbero. A **zoom 1** la geometria e' **esattamente** quella della 1.2.4.46
    (`cx = w/2`, `cy = h/2`, `R = 0,48*min(w,h)`): misurato sul canvas reale, a zoom 1 il canvas
    e' **identico pixel per pixel** alla 1.2.4.46. Il centro e' memorizzato in unita' di `R0`
    (`ox`, `oy`), quindi un ridimensionamento del pannello conserva l'inquadratura relativa.
  - **Leaflet spento in vista polare, riacceso solo cio' che era acceso**: i gestori che
    ascoltano sul contenitore (`scrollWheelZoom`, `dragging`, `doubleClickZoom`, `boxZoom`,
    `touchZoom`) vengono disabilitati in `north` e riabilitati all'uscita **solo** se erano
    attivi prima. Senza, la rotella faceva lo zoom di una mappa invisibile e il trascinamento
    spostava i pane sotto il disco. La rotella non tocca `map.getZoom()`: verificato che resta
    fermo.
  - **Difetto della prima stesura, trovato in verifica e corretto**: `fmPolarSetActive(true)`
    viene richiamata **a ogni frame** dal player, quindi il ramo che spegne i gestori girava piu'
    volte e al secondo giro salvava `{}` (i gestori erano gia' spenti): uscendo da `north` non si
    riaccendeva **nulla** (misurato: `scrollWheelZoom`, `dragging`, `doubleClickZoom`, `boxZoom`,
    `touchZoom` tutti `false` dopo il ritorno a `italy`). Aggiunta una guardia di idempotenza in
    `fmPolarSetLeafletHandlers`: lo stato salvato si scrive **una volta sola** e viene consumato
    all'uscita; dopo il fix i 5 gestori tornano attivi (misurato).
  - **Legenda Z500 in decametri, 31 tacche**: la carta composita `__pressure_geopot` mostrava
    **9 tacche in metri** (4920...6120) mentre la carta emisferica di riferimento riporta **492,
    496, 500 ... 612 dam** sulle stesse bande. Ora la legenda divide per 10 e mette **31 tacche**,
    una per banda di `FM_GEOP_BREAKPOINTS_500` (4920..6120 m, passo 40), con unita' **`dam`**.
    Il dato resta in metri e la scala colori e' la stessa: cambia solo l'etichetta. Le altre
    variabili restano a 9 tacche.
  - **Le 31 tacche solo su legenda larga (>= 680 px)**: le etichette a 5 caratteri stanno in
    ~610 px; a **390 px di viewport** la legenda e' **348 px** e si misuravano **30 coppie di
    etichette sovrapposte, fino a 12 px**. Sotto la soglia il conteggio torna a **9 tacche**
    (misurato dopo il fix: 0 sovrapposizioni; a 1240 px restano 31).
  - **Pannello mappa desktop 560 -> 640 px**: con 560 px il disco polare misurava
    `0,96*560 = 537,6` px di diametro e le cifre **10,76 px** a schermo (fattore
    `0,96*560/999 = 0,53814`, cifre da 20 px d'inchiostro nel WebP), sotto il riferimento di
    prodotto (Meteociel 11-12 px). Con 640 px il disco e' **614,4 px** e le cifre **12,30 px**
    (`0,96*640/999 = 0,61478`). Cambia **solo** la regola `#leaflet-map` desktop: i breakpoint
    (`max-width: 950px` -> `60vh`; 768-1024 px -> `clamp(380px,60vh,640px)`; `<= 767px` ->
    `56dvh`) hanno altezze proprie e non sono toccati; `#radar-embed-container` resta 560 px.
  - **Follow-up dichiarato**: `PANEL_HEIGHT_PX = 560.0` in
    `scripts/forecast_v2/render_fm_webp.py` e' la costante con cui il renderer sceglie la
    dimensione delle cifre del disco **per un pannello da 560 px**. Il pannello ora e' 640,
    quindi a schermo le cifre sono **12,30 px** invece dei 10,76 px per cui il font e' stato
    scelto. Non e' un difetto visibile (le sovrapposizioni sono disegnate nell'immagine e non
    cambiano), ma la costante va allineata in una release che tocca il renderer: in questa **non**
    e' stata toccata.

## Versione 1.2.4.46 (storica)
- Contenuto della 1.2.4.46 (release sopra la 1.2.4.45) - **la nebbia non si legge piu' come una
  probabilita'** e **il badge si accende solo nel decile alto dell'indice**. Solo client: nessuna
  modifica a `scripts/`, al renderer, al player o ai workflow dei dati oltre alle righe `cp`.
  - **Segnalazione**: per la notte del 2026-10-26 l'app mostrava un valore di nebbia che si
    leggeva come **"70%"** in una provincia dove la nebbia non c'e' stata. Il punteggio 0-100
    di `fogScoreC` e' un **indice di potenziale**, non una probabilita': l'unica cosa da
    correggere e' come viene presentato, piu' la soglia con cui accende il badge.
  - **Misura (43 stazioni METAR, 1.649 bollettini)**: `aviationweather.gov` per singola
    stazione, finestra **2026-10-25T23:00Z -> 2026-10-26T22:20Z** (tutto il giorno 0 del
    dataset), verita' = `FG` nel tempo presente **oppure** visibilita' **< 1000 m**; il nostro
    dato = `data/latest/meteorisk-points.json` (modello `best_match` del punto selezionato di
    ogni provincia) con la formula identica a quella servita. **28 province** abbinate 1:1 alla
    stazione piu' vicina (**<= 30 km**, dislivello **<= 250 m**), **621 ore-provincia**, nessun
    abbinamento oltre 40 km. Unita' del vento verificate prima di applicare la formula:
    `scripts/common.py` non passa `wind_speed_unit`, quindi la serie e' in **km/h** (default
    Open-Meteo) come la firma `fogScoreC(dpd, windKmh, rh, code)` richiede.
  - **Esito**: 3 ore-provincia con nebbia (tutte a Milano Linate, 08-10 locali), 17 con
    visibilita' < 5000 m. A **soglia 30**: TP 3, **FP 205**, FN 0, TN 413 -> il **33,2%** delle
    ore senza nebbia aveva il badge. A **70**: TP 3, **FP 94** (15,2%). A 85: TP 2, FP 63.
    Per classi di indice la nebbia osservata e' 0/197 (0-19), 0/216 (20-29), 0/25 (30-39),
    0/25 (40-49), 0/29 (50-59), 0/32 (60-69), 1/21 (70-79), 1/26 (80-89), 1/50 (90-100):
    **sopra 60 l'indice non discrimina**. In vista giornaliera (massimo delle 24 ore) il badge
    copriva 21/28 province a soglia 30 e 14/28 a soglia 70.
  - **Taratura scelta (una sola)**: `FOG_BADGE_MIN` **30 -> 70** e livelli **30/50/70 ->
    70/85/95** (p90 dell'indice = **85,1**, p95 = 92,8). Sulla stessa finestra: FP **205 -> 94**
    (-54%) con gli stessi 3 eventi (POD 1,00 su questo campione), province col badge **21/28 ->
    14/28**, ore-provincia notturne col badge **179/319 -> 91/319**. Un punteggio di 70 che era
    livello 3 (Forte) ora e' livello 1 (Lieve).
  - **Formula invariata** e **pavimento 85 invariato**: con 3 eventi osservati rifare i pesi
    sarebbe overfitting dichiarato; il pavimento sul codice WMO 45/48 non e' la causa (su 46
    ore-provincia con codice 45/48 cambia il punteggio in **1** caso, differenza media **0,22**,
    e 19/22 non avevano nebbia nemmeno a 85).
  - **Presentazione allineata agli altri badge**: `riskLevelLine` e `riskLevelImpact` non
    avevano il caso `fog` e il riepilogo provinciale stampava **"Nebbia - ."** senza
    descrizione; ora ci sono tre righe per livello e la nota di impatto. Etichetta
    **"Nebbia (potenziale NWP)"** come grandine e convezione organizzata; tooltip **"indice
    N/100 (potenziale del modello, non probabilita)"** invece del solo "N/100"; legenda della
    metrica con gli scaglioni **70-85 / 85-95 / >= 95** e la dicitura **"indice 0-100, non una
    probabilita"**. `BADGE_LEVEL_RANGE.fog` resta `[1,2,3]`.

## Versione 1.2.4.45 (storica)

- Contenuto della 1.2.4.45 (release sopra la 1.2.4.44) - **il primo frame delle mappe
  previsionali non passa piu' dal raster `.om`** e **un solo URL per frame WebP**. Solo client:
  nessuna modifica a `scripts/`, al renderer, al player, ai workflow dei dati o al Service
  Worker oltre alle righe `cp`.
  - **Difetto misurato il 2026-10-26 sulla pagina servita** (Edge headless, profilo nuovo,
    `dwd_icon_eu` / `domain` / `temperature_2m`, byte attribuiti per richiesta): apertura a
    freddo **1.403.949 byte** di `.om` in **5** richieste; cambio regione `domain`->`italy`
    **1.525.652 byte** in **5**; `italy`->`domain` (regione mai visitata) **524.815 byte** in
    **2**. Il WebP dello stesso frame esisteva sempre e con il Service Worker attivo costava
    **0 byte** di rete: il raster era il **100%** del payload di una prima apertura.
  - **Causa: l'ordine, non il dato.** `fmApplyRegion()` finiva con `fmRebuild()`
    incondizionato mentre `fmTimeline`/`fmWebpIndex` erano ancora quelli della regione
    precedente: `fmWebpFrameUrl()` tornava `null` e `fmCurrentOmUrl()` imboccava il raster.
    Indice e timeline arrivano 100-300 ms dopo e il WebP sostituisce il raster, ma i byte sono
    gia' spesi.
  - **Fix A - si aspetta l'indice della regione.** `fmApplyRegion()` chiama
    `fmBeginRegionWait()` quando indice/timeline della regione resa non sono noti; il rebuild
    avviene nel callback di `fmFetchRenderedIndex()` (lo stesso ordine che `fmSetTimeline` usa
    gia' per la timeline) e una guardia in `fmRebuild()` vieta il ramo `.om` mentre l'attesa e'
    in corso. Il `.om` resta come fallback **reale**: indice arrivato senza il WebP di quel
    frame/dominio (verificato togliendo il dominio dall'indice: **1.049.820 byte** in **4**
    richieste, raster a **152 ms**), indice fallito, o nessun esito entro
    `FM_TIMELINE_RETRY_MS` (**60 s**). `fmFetchRenderedIndex()` ora accoda i callback quando un
    fetch e' gia' in volo.
  - **Fix B - un solo URL per frame.** Tolto `?run=` dall'URL WebP del path `index.json`: il
    path contiene gia' `<run_id>`. Misurato: sulla 1.2.4.44 **31/31** URL dell'indice avevano
    `?run=` e nessuno coincideva con l'URL della timeline; sulla 1.2.4.45 **0/31** e l'URL del
    frame e' **identico** (`urlIdentico: true`), quindi la cache puo' servirlo una volta sola.
  - **Risultato dopo il fix** (stessa sonda, build 1.2.4.45 senza Service Worker, quindi con i
    WebP a rete piena): apertura **0 byte** di `.om` in **0** richieste, cambio regione **0/0**,
    cambio dominio **0/0** (due volte), regione mai visitata **0/0**.
  - **404 vero sull'immagine** (URL dichiarato dall'indice ma riscritto su un path inesistente):
    con la timeline attiva il client salta al frame successivo e disegna quello (stato "Frame
    non disponibile: salto al frame 11/93 ... tentativo 6/8"), **0 byte** di `.om`; con TUTTI i
    frame a 404 il fallback `.om` parte comunque (**1.237.910 byte**). Comportamento invariato:
    la gestione dell'errore non e' stata toccata.
  - **Verifica.** `test_html_js_syntax.py` -> **1 passed**; suite `.mjs` **25 PASS / 1 FAIL**
    identica alla 1.2.4.44 (l'unico FAIL e' `test_fm_webp_fastpath.mjs` A15c, che chiede `>= 2`
    occorrenze di `data/fm2-rendered/north/index.json` in `forecast-maps-index.yml`: il file su
    `main` ne ha **1**, quindi il test e' disallineato dal workflow, non dalla release).
- **Nota sullo storico di questo README.** Era fermo alla 1.2.4.34: le release 1.2.4.35 ... 1.2.4.44
  sono documentate in `VERSION` (un blocco per release) e nel changelog in-app, non qui.
- Storico immediato documentato qui sotto: **1.2.4.34**.

## Versione 1.2.4.34 (storica; il README non e' stato aggiornato fino alla 1.2.4.42)

- File applicativo: `mri-light-1.2.4.34.html` (`APP_VERSION = '1.2.4.34'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.34', date: '2026-10-26' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.34'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.34 (release sopra la 1.2.4.32) - **il composito Pressione/Geopotenziale
  e' selezionabile nell'app** e **il Service Worker avvisa quando c'e' una versione nuova**.
  Solo client: nessuna modifica a `scripts/forecast_v2/*` e nessuna ai workflow.
  - **Il composito arriva dal server, con id proprio.** `__pressure_geopot` era pubblicata in
    `index.json` e nella timeline ma non era selezionabile: la pseudo-voce diventava raster Z500
    + overlay vettoriale MSL e su `north` il WebP vinceva comunque (`wantWebp`), quindi a schermo
    nessuna isobara e i valori del geopotenziale scritti. Ora `fmVariable` resta
    `__pressure_geopot` e `fmOverlayVariable` e' sempre null: si usa il WebP composto dal renderer
    (Z500 colorato **senza** valori + isobare MSL **bianche con il valore**).
  - **Fallback dichiarato.** Se la run non ha il WebP composito (run precedenti al renderer
    nuovo) si ricade sul percorso storico `.om` Z500 + overlay MSL, con status e legenda
    "disegnate dal client": senza fallback la mappa sarebbe vuota.
  - **Legenda.** Scala del raster (`geopotential_height_500hPa`) e nota
    "Isobares MSL (hPa) - 5 hPa" su ogni regione (5 hPa, non 10).
  - **Banner "Nuova versione disponibile - ricarica".** Su `updatefound` +
    `statechange === 'activated'` (piu' `controllerchange` e update gia' in attesa) compare
    `#app-update` (stile `#fm-newrun`, fixed, hidden di default) con bottone `location.reload()`.
    La prima installazione non mostra nulla: prima non c'era una versione da aggiornare.
  - **Numeri misurati dal renderer** (non stimati in questa release): rapporto Mercatore dedotto
    dal crop `dwd_icon_eu` **1,2675** (1761x1390) e `ecmwf_ifs025` **1,0090** (1121x1111); il
    rapporto 1,6 chiesto avrebbe stirato il contenuto del **26%** e del **59%**. Etichette Europa
    da 12 px forfettari (3,63/4,54 px a schermo) a font dedotto **7,55/7,56 px**. Composito sul
    disco da 1000 px: **16 livelli, 1.489 anelli**, etichette `strict` con **0** sovrapposte.
    Z500 senza valori; isobare bianche con casing scuro (**38,2%** dell'Europa ha luminanza >210
    nella palette Z500).
  - **Stato reale (dichiarato).** L'`index.json` di `fm2-rendered` letto il 2026-10-26T16:36Z
    espone `__pressure_geopot` solo per `ncep_gfs025` (39 frame); gli altri domini usano il
    fallback finche' il loro run non rigenera i WebP. Composito non verificato pixel per pixel.
  - Verifica: `test_html_js_syntax.py` 1 passed; suite `.mjs` 28 file -> **26 PASS / 2 non-zero**
    (`contract_dataset_loader` dataset-bound, `test_fm_webp_fastpath` A15c), contro la baseline
    di `main` 21 PASS / 7 non-zero: nessun nome nuovo, 5 asserzioni stale (4 `APP_VERSION`
    ferme alla 1.2.4.12 e il passo `fmContourInterval` atteso a 2 invece di 5) riallineate.
- Storico immediato: **1.2.4.32** (legenda del tratteggio neve, release di propagazione).

## Versione 1.2.4.32 (storica)

- File applicativo: `mri-light-1.2.4.32.html` (`APP_VERSION = '1.2.4.32'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.32', date: '2026-10-26' }`) + `sw.js`
  (`CACHE_NAME = 'mri-1.2.4.32'`).
- Contenuto: legenda del tratteggio neve in `precipitation` e `precipitation_6h` (due campioni:
  barra 50-80%, incrocio oltre 80%), `precipitation_6h` prima voce del gruppo, `precipitation`
  rinominata "Precipitazioni (passo del modello)". Soglie 0,5/0,8 scelte di prodotto; il
  tratteggio arriva nelle immagini con la rigenerazione `fm2-webp-2` del renderer.

## Versione 1.2.4.31 (storica)

- File applicativo: `mri-light-1.2.4.31.html` (`APP_VERSION = '1.2.4.31'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.31', date: '2026-10-26' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.31'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.31 (release sopra la 1.2.4.30) - **proiezione e bounds del frame**.
  Nessuna variabile nuova, nessun cambio di palette, nessuna modifica a `scripts/forecast_v2/*`.
  - **La proiezione e' del frame.** `fmRegionProjection(dom, frameEntry)` risolve con la
    precedenza: `projection` del frame della timeline -> `runs[].projection` della run del frame
    nell'`index.json` -> dominio (index, poi timeline) -> regione (timeline, poi index) ->
    `mercator`. Il difetto misurato il 2026-10-26 su `ecmwf_ifs025`/`north`: due run con
    proiezioni diverse (20261025T120000Z striscia 2879x521, 20261025T180000Z disco 1000x1000),
    il dominio dichiarava `stereographic` e i 36 frame della run vecchia venivano disegnati come
    disco (accordo misurato **4,23%** invece di **99,96%**).
  - **I bounds seguono la run.** `fmTimelineFrameBounds(entry)` usa `runs[].bounds` della run del
    frame. Senza, una striscia veniva riproiettata con `north=90` (i bounds del disco): errore
    medio di latitudine **18,895°**, massimo **54,466°** (a 84,95 N campionava 30,49 N).
  - **Quando si vede (dichiarato).** Ogni volta che la proiezione di un dominio cambia
    (attivazione del disco polare, cambio di `--north-disc-size`, rollback a una run precedente) e
    per tutta la durata della retention delle run (3 run): i frame delle run vecchie convivono
    con quelli della run nuova.
  - Verifica: `test_fm_frame_projection.mjs` 24 controlli PASS e `test_fm_timeline_projection.mjs`
    PASS; suite `.mjs` 28 file -> 21 PASS / 7 non-zero, gli stessi 7 nomi della baseline;
    `test_html_js_syntax.py` 1 passed; sulla pagina pubblicata il parser estratto verbatim
    risolve 36 frame mercator + 49 stereographic in 36 + 49.
- NON toccati: `scripts/forecast_v2/*`, `scripts/radar_engine/*`, `scripts/cronjobs/*`, i
  workflow `forecast-maps-*.yml`, `satellite-engine.yml`, `color_scales.json`.

## Versione 1.2.4.30 (storica)

- File applicativo: `mri-light-1.2.4.30.html` (`APP_VERSION = '1.2.4.30'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.30', date: '2026-10-26' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.30'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.30 (release sopra la 1.2.4.29) - **due fix al client, entrambi misurati**.
  Nessuna variabile nuova, nessun cambio di palette.
  - **Fix 1, la proiezione del dominio arriva anche dalla timeline.** `fmRegionProjection`
    risolveva `projection` come dominio da `index.json` -> `timeline.projection` -> regione ->
    `mercator`, ma la timeline porta la chiave anche a livello dominio
    (`domains.<dominio>.projection`, scritta sempre dal renderer e da
    `scripts/forecast_v2/build_timeline_index.py`) e il client leggeva solo la chiave di REGIONE.
    Nello stato misto (ECMWF IFS su disco, `dwd_icon`/`ncep`/arpege ancora su striscia) la chiave
    di regione e' omessa apposta (fix `09f8158b`), quindi finche' `index.json` non arrivava un
    disco polare veniva disegnato come striscia Mercator. Ora
    `fmTimeline.domains[fmDomain].projection` si legge PRIMA delle chiavi di regione, e solo se
    e' una STRINGA: un `projection` che fosse un oggetto viene ignorato e si passa al fallback.
    La chiave di regione resta l'ultimo fallback.
  - **Fix 2, geometria esatta del disco.** `fmPolarPaintProjectedDisc` disegnava `2R x 2R`, ma
    nella sorgente centro e raggio sono `(N-1)/2` su un lato di N pixel: il cerchio `rho=1`
    finiva a `0,999*R` e il polo a `(cx-0,27, cy-0,27)`. Ora il lato e' `2*R*N/(N-1)` (N letto da
    `source.width`/`naturalWidth`, non assunto 1000; con N=1000 e R=268,8 -> 538,14 px) con la
    STESSA origine `(cx-R, cy-R)`; `ctx.clip()` resta del raggio R.
  - Verifica fix 1: parser vero estratto verbatim dall'html, 13 controlli PASS; gli stessi 13
    controlli sul file 1.2.4.29 danno 3 FAIL, cioe' la controprova del difetto.
  - Verifica fix 2: scarto client<->disco sui 37.084 vertici di `ne_50m_coastline` con lat>=20
    (canvas 754x560, R=268,8) da media 0,3912 / max 0,6470 px a media 2,7e-14 / max 2,3e-13 px;
    polo e bordo a 0.
  - Test: `test_html_js_syntax.py` 1 passed; suite `.mjs` 27 file, gli stessi 6 nomi non-zero
    della baseline misurata su `main` PRIMA delle modifiche (`test_ensemble_module`,
    `test_fascia_slots`, `test_fm_webp_fastpath`, `test_fm_webp_palette_sync`,
    `test_player_fluidity`, `test_satellite_sources_italy`); `test_fm_timeline_projection.mjs`
    verde.
- NON toccati: `scripts/forecast_v2/*`, `scripts/radar_engine/*`, `scripts/cronjobs/*`, i
  workflow `forecast-maps-*.yml`, `satellite-engine.yml`, `color_scales.json`.

## Versione 1.2.4.29 (storica)

- File applicativo: `mri-light-1.2.4.29.html` (`APP_VERSION = '1.2.4.29'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.29', date: '2026-10-26' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.29'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.29 (release sopra la 1.2.4.28) - **scale colore delle due variabili a 6
  ore**, lato server e lato client. Nessuna modifica al codice di calcolo.
  - Il motore pubblica `precipitation_6h` e `snow_fraction_6h` dal commit `e67e0607`, ma
    `scripts/forecast_v2/color_scales.json` non aveva le due scale: il renderer le saltava con
    `~ no color scale for ... (skip)` e non esisteva alcun WebP. Aggiunte `scales.precipitation_6h`
    (18 bande 0, 0.2, 0.5, 1, 2, 3, 5, 8, 12, 16, 20, 30, 40, 60, 80, 100, 125, 150; banda
    `[150, +inf)` di SATURAZIONE; unita' `mm in 6 h`) e `scales.snow_fraction_6h` (copia esatta di
    `snow_fraction`: 7 bande 0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0; unita' `frazione 0-1`).
  - Stessa grammatica visiva di `precipitation` (identica sequenza di 18 colori, prima banda
    `[0,0.2)` trasparente), con le bande DIMENSIONATE sulla distribuzione reale: 1.198.911 celle
    bagnate, p50 0.50, p90 2.90, p95 5.10, p99 14.80, p99.9 37.60, p99.99 90.59, max 216.60 mm;
    sotto i 20 mm sta il 99% delle celle bagnate.
  - Client: `FM_PRECIP6H_COLOR_SCALE` e `FM_SNOWFRAC6H_COLOR_SCALE` copiate dal JSON (breakpoints,
    colori e unita', light == dark) e registrate in `FM_COLOR_SCALE_OVERRIDES`; legenda a 18 bande
    con unita' `mm in 6 h` e 7 bande con `frazione 0-1`.
  - Semantica dichiarata: `precipitation_6h` e' la SOMMA dei frame che tassellano le 6 ore
    precedenti di valid_time (6 cornici a passo 1 h, 2 a passo 3 h, 1 a passo 6 h), non "gli ultimi
    6 frame"; `snow_fraction_6h` e' PESATA sulla precipitazione, non la media delle frazioni
    orarie; la soglia neve/pioggia non e' nel motore ne' nel client (la scala e' solo una legenda).
  - Verifica: render reale (ARPEGE 0.25, 10 frame) 20 WebP in `italia` e 10 in `north`, zero skip;
    non regressione 6/6 sha256 identici per `temperature_2m`, `pressure_msl`, `weather_code`,
    `snowfall_water_equivalent`; `test_html_js_syntax.py` 1 passed; suite `.mjs` 19 PASS / 7
    (stessa baseline di `main` con `data/` vuota), `test_fm_webp_palette_sync` 143/144.
- NOTA: questo README era rimasto alla 1.2.4.27 perche' la 1.2.4.28 (fase neve, `weather_code`
  categorico) aggiorno' solo il changelog in-app e `VERSION`. Viene riallineato qui.

## Versione 1.2.4.28 (documentata solo in `VERSION` e nel changelog in-app)

- File applicativo: `mri-light-1.2.4.28.html` (`APP_VERSION = '1.2.4.28'`), `VERSION` con
  `BUILD=28`, `sw.js` con `CACHE_NAME = 'mri-1.2.4.28'`.
- Contenuto: fase neve nel client con 4 etichette (`snowfall_water_equivalent`, `snow_fraction`,
  `precipitation_6h`, `snow_fraction_6h`), scale della neve copiate dal JSON, `weather_code`
  categorico a 45 bande con legenda a 7 famiglie, chiusura di due difetti preesistenti (id
  duplicati, classi senza regola CSS). Il dettaglio completo e' nel changelog in-app e nel blocco
  `VERSION` della 1.2.4.28: questa sezione e' ricostruita da quelle due fonti, non fu scritta
  allora.

## Versione 1.2.4.27 (storica)

- File applicativo: `mri-light-1.2.4.27.html` (`APP_VERSION = '1.2.4.27'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.27', date: '2026-10-26' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.27'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.27 (release sopra la 1.2.4.26) - **percorso client "immagine gia'
  proiettata"** per la vista polare (disco stereografico), con il comportamento della 1.2.4.26
  finche' il renderer non pubblica il campo `projection`:
  - **La proiezione arriva dai DATI, non da una costante del client.** `projection` si legge con
    la precedenza dominio (`index.json` -> `domains.<dominio>.projection`) -> timeline
    (`timeline.json` -> `projection`) -> regione (`index.json` -> `projection`). Valori
    riconosciuti: `mercator` (default) e `stereographic`; campo assente o valore sconosciuto =
    `mercator`, cioe' **esattamente** il percorso della 1.2.4.26 (riproiezione per pixel +
    capolo sintetico).
  - **Il disco non e' ancora pubblicato**: il renderer (`scripts/forecast_v2/*`, **non** toccato)
    non scrive il campo, quindi in produzione non cambia nulla. Quando arrivera',
    `fmPolarPaintProjectedDisc()` disegna l'immagine quadrata **gia' proiettata** nel quadrato
    circoscritto al cerchio di raggio `min(w,h)*0.48` con `clip()` circolare: nessun
    campionamento per pixel, nessun capolo inventato (il polo e' nei dati), angoli = fondo
    `#0b1830`. Su questo percorso `fmPolarFrame.pixels` e' `null` e il frame vive in
    `fmPolarFrame.source` (niente `getImageData`).
  - **La proiezione fa parte dell'identita' del frame**: `fmPolarLoadFrame(url, bounds,
    projection)` ricarica se la proiezione cambia anche a parita' di URL;
    `fmPolarFrameProjection` viene azzerato dal reset del player insieme a `fmPolarFrame`.
  - **Verificato A/B contro la 1.2.4.26** (Edge headless via CDP, blocco polare reale estratto
    dai due file, stesso frame WebP, stesso harness): canvas **pixel-identico** con l'`index.json`
    reale delle 4 regioni (nessuna dichiara `projection`) a **800x600** (`520f4e06`), a
    **1024x700** (`53154e17`) e a **devicePixelRatio 2** (`5dd9114`); **0 eccezioni JS**. Con
    `projection: 'stereographic'` e un disco finto: angoli = fondo, centro e anelli dipinti,
    `fmPolarFrame.pixels === null`; togliendo il campo si torna al percorso Mercator (hash
    `88f0d2e8`).
  - **Test**: `scripts/tests/test_html_js_syntax.py` -> 1 passed; suite `.mjs` 26 file ->
    **19 PASS / 7 exit 1**, gli stessi 7 nomi della baseline 1.2.4.26.

## Versione precedente: 1.2.4.26

- File applicativo: `mri-light-1.2.4.26.html` (`APP_VERSION = '1.2.4.26'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.26', date: '2026-10-26' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.26'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.26 (release sopra la 1.2.4.25) - **la run nuova si vede**:
  - **Il pannello non resta piu' sulla run vecchia.** Causa misurata: `fmDomainChanged()`
    chiama `fmResetPlayerForModelChange()` **prima** che la variabile sia risolta, e
    `fmStartFrameIndex()` restituisce **0** quando la variabile corrente non appartiene al
    dominio nuovo (`fmTimelineGroupId()` null -> nessun frame attivo); poi `fmLoadDomain()`
    confrontava `fmIdx` con `meta.valid_times.length` (manifest `.om`: 26/64 frame) e **non**
    con la timeline (~206), quindi l'indice restava 0 = frame piu' vecchio della run
    precedente. Fix: dopo la risoluzione della variabile si riancora su
    `fmStartFrameIndex()` e il limite usa il numero di frame **della timeline** quando e'
    attiva.
  - **Timeline aggiornata dal polling (5 minuti).** Nuovo flag `fmUserMovedFrame`, azzerato a
    ogni cambio dominio/regione/variabile: se l'utente **non** ha mai toccato
    slider/prev/next/play il player si **riancora** al primo frame del run corrente; se si e'
    mosso il frame **non** viene spostato e compare l'avviso **non bloccante**
    `Nuova run disponibile · vai` nella riga di stato (`#fm-newrun`), che porta al frame
    preferito. Non e' un alert ne' un modal: chi sta guardando +240 h di proposito non deve
    essere strappato via.
  - **`Nord Atlantico` (`natl`) rimosso dal menu regioni**: `fmRenderRegionId()` restituiva
    `null` per `natl` (non e' in `FM_RENDER_REGION_MAP`) e `/natl/` risponde **404**, quindi
    selezionarlo non avviava **nessuna** richiesta. L'Atlantico e' gia' nel riquadro Europa
    (bbox 34..62N / -15..40E, rapporto 1,60:1). Le altre regioni restano identiche e
    `FM_RENDER_REGION_MAP` non e' toccato (non conteneva `natl`).
  - **Didascalia delle sigle** nel pannello radar: toggle `Cosa significano i valori?`
    (`<button>` con `aria-expanded`, accessibile da tastiera) + blocco collassabile
    `#sc-caption` con una riga per sigla e la nota esplicita su cosa **non** e' calcolabile
    (rotazione, probabilita' calibrata). Riusa `.live-legend`/`.legend-title`/`.legend-row`/
    `.live-hint`: nessun CSS nuovo.
  - **`precipitation_cum` tolto dal menu per `ncep_gfs025`**: misurato **0 su 404.640 celle**
    in 3 frame distinti, perche' la sorgente Open-Meteo di quel dominio non pubblica alcuna
    variabile di superficie. Filtro **per dominio** (`FM_DOMAIN_HIDDEN_VARS`), non una lista
    globale: se un giorno il campo arriva basta togliere la voce.
  - **Changelog del satellite riallineato** senza riscrivere le voci storiche: una voce nuova
    dichiara che le voci 1.1.0.4/1.1.0.6 descrivono i frame statici come PNG mentre dal
    1.1.0.8 il client usa `SAT_STATIC_EXT = 'webp'` (i `.png` restano solo per Limaps e i
    tile Blitzortung).

## Versione precedente: 1.2.4.25

- File applicativo: `mri-light-1.2.4.25.html` (`APP_VERSION = '1.2.4.25'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.25', date: '2026-10-25' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.25'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.25 (release sopra la 1.2.4.24) - **poligoni delle province nascosti
  all'apertura delle Mappe previsionali**, **modelli globali che si aprono sulla regione
  Europa** (non piu' sull'emisfero nord) e **livello 10 hPa nell'interfaccia** (solo per i
  domini che lo pubblicano):
  - **Causa misurata** (sito di produzione 1.2.4.24, Edge headless via CDP, Sviluppo OFF):
    il riempimento colorato (`provinceGeoJsonLayer`, pane `tilePane` z 200) era **gia'**
    nascosto dalla 1.2.4.16 (107 path -> 0). Il layer ancora visibile era
    `borderOverlayLayer`, la rete bianca dei confini provinciali ISTAT (pane
    `borderOverlayPane`, z 410, **107 path**, `stroke:#ffffff`, `stroke-width:1.2`,
    `stroke-opacity:0.85`): e' quello che l'utente vede come "poligoni delle province".
  - **Fix**: `borderOverlayLayer` aggiunto a `fmRiskOverlayCandidates()` con nome `borders`:
    stessa lista e stesso stato per-layer della 1.2.4.16 (rimozione con `map.removeLayer`,
    ripristino **solo** dei layer che erano visibili). Nessun `if` separato.
  - **Geografia di riferimento intatta**: `fmCountryBordersLayer` e `fmCoastlinesLayer`
    (Natural Earth, pane `forecastGeographyPane` z 411) **non** sono toccati. Misurato: il
    dataset `ne_50m_admin_0_boundary_lines_land` (390 feature) non contiene le proprieta'
    `ADM0_A3_L`/`ADM0_A3_R`, quindi `fmIsItalyBoundaryFeature` non esclude l'Italia e il
    contorno nazionale resta disegnato (con il pane borderOverlay nascosto via CSS il
    confine alpino e la costa restano visibili).
  - **Verificato in browser** (cartella di release servita in locale + produzione): baseline
    **107** path nel pane borderOverlay; mappe aperte **0** borderOverlay + **0** tilePane,
    **109** voci salvate; chiusura **107 + 107**; con Sfuma ON prima dell'apertura i bordi
    restano `stroke-width:0` anche dopo la chiusura; **0** eccezioni JS.
  - **Test**: `scripts/tests/test_fm_risk_overlay_state.mjs` (W7 riscritta + nuova W7b che
    protegge `fmCountryBordersLayer`/`fmCoastlinesLayer`) e `scripts/tests/test_html_js_syntax.py`
    (`node --check` su ogni blocco `<script>` inline).
  - **Regione iniziale dei modelli globali = Europa** (seconda modifica della 1.2.4.25):
    - `fmRegionDefaultForDomain(domain)` e' la regola unica: `europe` per `dwd_icon`,
      `ecmwf_ifs025`, `ncep_gfs025`, `meteofrance_arpege_world025`; `domain` per
      `dwd_icon_eu`, `dwd_icon_d2`, `ncep_gfs013`. `FM_REGIONS` e l'elenco delle regioni
      ammesse per dominio **non cambiano** (i globali restano `north`/`europe`/`italy`/`natl`):
      cambia solo quale e' **selezionata all'inizio**.
    - La regola vale **solo al primo caricamento del dominio**: `fmRegionUserChosen` diventa
      `true` alla prima `fmRegionChanged()` (scelta manuale) e da quel momento la scelta
      dell'utente non viene sovrascritta cambiando modello.
    - `fmRegionForDomain()` **non forza piu' `north`** per i globali: `timeline.json`,
      `index.json` e i WebP usano la regione scelta (`/europa/`, `/italia/`, `/north/`).
      Prima un modello globale chiedeva sempre `/north/` qualunque fosse il selettore.
    - **Misurato in browser** (Edge headless via CDP, cartella di release servita in locale,
      rete reale `fm2-rendered`, 0 eccezioni JS): apertura con `dwd_icon_eu` -> selettore
      **Intero dominio** e richieste a `/domain/timeline.json` + `/domain/dwd_icon_eu/...`;
      `ecmwf_ifs025`, `ncep_gfs025` e `dwd_icon` -> selettore **Europa** e richieste a
      `/europa/timeline.json` + `/europa/<dominio>/runs/...`; catena `ecmwf` -> `ncep` ->
      `dwd_icon` -> `meteofrance` sempre `/europa/`; ritorno a `dwd_icon_eu` -> **Intero
      dominio**; scelta manuale **Italia** su `ecmwf_ifs025` -> `/italia/timeline.json` +
      `/italia/ecmwf_ifs025/...`, e restando nella stessa sessione `dwd_icon_eu` e
      `ncep_gfs025` restano su `/italia/`.
    - **Test**: `scripts/tests/test_fm_region_global.mjs` riscritto sul nuovo contratto
      (default `europe` per i globali, `domain` per i regionali, regione esplicita rispettata,
      `FM_REGIONS` invariato, flag `fmRegionUserChosen`) -> PASS; `test_html_js_syntax.py`
      -> 1 passed.

  - **Livello 10 hPa nel menu e nella legenda** (terza modifica della 1.2.4.25, solo client):
    il motore pubblica `temperature_10hPa`, `geopotential_height_10hPa` e `wind_speed_10hPa`
    per `ecmwf_ifs025` (27 variabili, era 24) e `ncep_gfs025` (17, era 14), con
    `VAR_10HPA_DOMAINS = {ecmwf_ifs025, ncep_gfs025}`. Il client non aveva ne' etichette ne'
    palette, quindi le tre variabili venivano **scartate** dal filtro di visibilita' di
    `fmLoadDomain` (che ammette `FM_CURATED_VARS` **oppure** una chiave di `FM_VAR_LABELS`).
    - **Etichette**: `Temperatura 10 hPa`, `Geopotenziale 10 hPa`, `Vento 10 hPa`. Il gate e'
      lo stesso `fmLoadDomain`: la voce compare se e solo se il manifest `.om` del dominio
      contiene la variabile, quindi **nessun meccanismo per dominio da inventare** e nessuna
      variabile 10 hPa per i DWD. `FM_CURATED_VARS` resta a **28** voci (aggiungerle li'
      avrebbe cambiato il conteggio bloccato da `test_fm_webp_palette_sync` H6 senza aggiungere
      nulla, perche' il filtro e' in OR con `FM_VAR_LABELS`).
    - **Palette**: copiate **identiche** da `scripts/forecast_v2/color_scales.json` (fonte unica
      del renderer): temperatura 16 bande da **-95 a -20 °C**, geopotenziale 31 bande da
      **29500 a 33700 m** (stessa rampa del geopotenziale 500/850/1000, `FM_GEOP_COLORS_10` =
      alias esplicito dello stesso array), vento 21 bande da **0 a 120 m/s** (stessa rampa
      `wind` del getto 300 hPa, ri-spaziata). Se client e renderer divergono la mappa e la
      legenda si contraddicono: per questo i valori sono quelli pubblicati, non una rampa nuova.
    - **Unita' del vento in m/s**, come tutte le altre scale di velocita' dell'app e come il
      dato `.om` (`VARIABLE_STEP` 0.1 m/s nel motore): dichiararla in km/h avrebbe etichettato
      la legenda con un'unita' sbagliata di un fattore 3,6.
    - **`wind_direction_10hPa` non ha voce ne' scala**, esattamente come
      `wind_direction_10m/850/300hPa`: la direzione e' pubblicata per il reader, non per il
      disegno. Verificato che **nessun** `index.json` pubblicato contiene una variabile
      `wind_direction_*` (0 occorrenze su north/europa/italia), quindi non esiste WebP per lei.
    - **Misurato in browser** (Edge headless via CDP, Sviluppo OFF, release servita in locale,
      rete reale `fm2-rendered`): `ecmwf_ifs025` 27 variabili con le tre voci 10 hPa,
      `ncep_gfs025` 18 voci di menu con le tre voci 10 hPa, `dwd_icon_eu` e `dwd_icon`
      **zero** voci 10 hPa; selezionando `temperature_10hPa` la legenda mostra **16 bande**
      (`[-95 – -90) °C` ... `[-20 – ∞) °C`) e viene richiesto
      `italia/ecmwf_ifs025/runs/20261025T060000Z/temperature_10hPa/2026-10-25T0600.webp`
      (HTTP 200); `geopotential_height_10hPa` 31 bande 29500..33700 m e
      `wind_speed_10hPa` 21 bande 0..120 m/s, entrambi con WebP 200; **0 eccezioni JS**.

## Versione 1.2.4.24 (storico)

- File applicativo: `mri-light-1.2.4.24.html` (`APP_VERSION = '1.2.4.24'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.24', date: '2026-10-25' }`) + `sw.js` (Service Worker,
  `CACHE_NAME = 'mri-1.2.4.24'`, servito come `/sw.js` e copiato in `_site/sw.js` da
  `deploy-pages.yml`, `radar-engine.yml`, `update-weather-data.yml`).
- Contenuto della 1.2.4.24 (release sopra la 1.2.4.23) - **pulsante «Mappe previsionali»
  nella toolbar principale, pannello utilizzabile senza attivare Sviluppo**:
  - **Pulsante spostato**: `<button id="btn-forecast-maps">` era dentro
    `#weather-model-wrapper`, che `toggleSviluppo` mostra solo con Sviluppo ON (`display:none`
    altrimenti): con Sviluppo OFF non era cliccabile (misurato sulla 1.2.4.23: rect **0x0**,
    `offsetParent` **null**, `btnInWrapper` **true**). Ora e' il **primo elemento** di
    `.toolbar > .toolbar-row`, prima di `btn-radar-player`. Invariati `id`,
    `onclick="toggleForecastMaps()"`, emoji e `style`.
  - **Gate di Sviluppo rimosso**: in `toggleSviluppo` e' stata eliminata la guardia (2 righe di
    commento + `if` + chiamata) che chiudeva il pannello quando Sviluppo passava a OFF.
    `#forecast-maps-panel` e' un `div` autonomo dentro `.map-card`, **non** un figlio del
    wrapper, e `toggleForecastMaps()` non legge mai `isSviluppoActive`.
  - **Misurato** (Edge headless via CDP, cartella di release servita da `python -m http.server`,
    Sviluppo OFF): pulsante **176x29 px**, `display:flex`, `offsetParent:BODY`, primo figlio;
    click -> `#forecast-maps-panel.active`, `fmActive===true`, pannello **754x380 px**,
    `map.getSize()` **754x560 prima e dopo** (mappa non schiacciata), `fmInvalidateSize`
    **1** chiamata, tile canvas Leaflet **4 x 512x512**; `toggleSviluppo(true)` e
    `toggleSviluppo(false)` **non** chiudono il pannello (`fmActive` resta `true`) mentre sulla
    1.2.4.23 il solo `toggleSviluppo(false)` lo chiudeva (`fmActive` -> `false`, altezza -> 0).
  - **Pannello realmente funzionante** con Sviluppo OFF: dati **reali** dalla branch
    `fm2-rendered` (`domain/timeline.json` + `domain/index.json`) e `fm2-dwd`
    (`dwd_icon_eu/latest.json` + frame `.om`); status
    `Frame 4/96 · dom 25/10, 02:00 · run 00Z · 25 ott`, slider 0..95, selettore run nascosto
    (timeline attiva).
  - **Polling invariato**: `checkWorkflowDataUpdates()` gira ogni `WORKFLOW_DATA_POLL_MS` =
    **300000 ms** e le richieste a `latest.json`/`index.json`/`timeline.json` stanno tutte
    dentro il ramo `if (fmActive)`: a pannello chiuso **0** richieste a `index.json` e
    `timeline.json` (2 cicli forzati a mano -> solo `data/latest/metadata.json`; 60 s di
    attesa reale -> 0). I 404 locali (`data/latest/metadata.json`, `satellite/manifest.json`,
    `data/radar/latest.json`) sono l'assenza di `data/` nella cartella locale, non un difetto.
- Contenuto della 1.2.4.23 (storico, release sopra la 1.2.4.22) - **pannello Mappe previsionali
  robusto quando la timeline cita frame che non esistono piu'**:
  - **Frame iniziale utile**: all'apertura (e al cambio modello/variabile/run) il pannello
    parte dal primo frame del run piu' recente (`bucket 0`; se assente, dal bucket minimo
    disponibile), non dal frame 0 che nella timeline reale e' il piu' vecchio. Misurato sulla
    timeline reale della regione `domain` (dominio `dwd_icon_eu`, 102 frame): apertura al
    frame 9, `2026-10-23T18:00Z`, run `20261023T180000Z`, layer WebP caricato.
  - **Salto dei frame morti**: se il WebP fallisce (404/errore) il client passa al frame
    successivo (sull'ultimo, al precedente), marca l'URL come morto per la sessione e non lo
    ritenta piu'; il salto automatico si ferma dopo **8 tentativi consecutivi** con un
    messaggio esplicito. Misurato: 6 frame morti (run 09Z potata) saltati e frame 6 caricato;
    con tutti i frame assenti, 8 richieste e stop.
  - **Status coerente**: il path `.om` viene risolto solo quando il WebP non e' utilizzabile;
    il messaggio "Errore frame cache mappe previsionali mancante" non compare piu' sopra un
    WebP visibile e, a caricamento riuscito, lo status descrive il frame effettivo.
  - **Binario invariato**: segmenti colorati contigui e cursore rettangolare (10x16 px,
    raggio 3 px), nessun pallino.
  - **Fallback invariato**: senza `timeline.json` il pannello usa `index.json` come la
    1.2.4.22 (misurati 93 frame e selettore run visibile).
- Contenuto della 1.2.4.22 (storico, release sopra la 1.2.4.21) - **timeline dei frame**:
  la sequenza arriva da `data/fm2-rendered/<regione>/timeline.json` per dominio e variabile,
  il binario dello slider e' colorato per run in segmenti contigui e il selettore di run e'
  nascosto quando la timeline e' attiva, con fallback obbligatorio a `index.json`.
- Contenuto della 1.2.4.21 (storico, release sopra la 1.2.4.20) - **footprint geometrico e
  accoppiamento punto->poligono nel collaudo, nessuna soglia toccata**:
  - **Perche'**: il collaudo della 1.2.4.20 accoppiava il rapporto METAR al **centroide**
    con gate 10 km e dava 0 hit / 6 miss / 69 falsi allarmi. Non era un'assenza di eco
    (48,5 / 44,0 / 35,5 dBZ sulla verticale di LIPL/LIMF/LIPX): nessuna cella aveva il
    centroide entro 10 km (minimo 20,3 km) mentre le celle sono componenti connesse fino a
    **4.659 km2**, e la stazione cade **dentro** l'eco.
  - **`--footprints <path>`** (`scripts/radar_engine/footprint.py`): GeoJSON con il poligono
    (MultiPolygon, buchi inclusi) di **ogni cella** e di **ogni struttura**, ricavato dalla
    componente connessa sulla VMI con le soglie **della config** (`dbz_threshold`,
    `morph_radius_px`, `connectivity_8`) e georeferenziato con l'affine del GeoTIFF. Senza
    il flag l'output operativo e' **byte-identico** alla 1.2.4.20.
  - **Identita' della cella** per `bbox` + `pixel_count` dell'etichetta del frame (non un
    match geometrico fra blob): il pixel del centroide puo' cadere **fuori** da una
    componente concava e in 1.2.4.20 lasciava 3 strutture su 69 senza footprint
    (`cell_mask_not_resolved`); ora **69/69**. L'**overhang non e' stato toccato**.
  - **Accoppiamento** (`scripts/validation/geo_match.py`, `Detection.footprint`): punto
    dentro il poligono o entro 10 km dal bordo; se l'allarme non ha footprint resta la
    distanza dal centroide (regressione coperta dai test). `shapely` **non** e' installato e
    non e' stato aggiunto: point-in-ring, buchi, MultiPolygon e distanza punto-segmento sono
    implementati e testati qui.
  - **Collaudo** (`scripts/validation/asof_bench_footprint.py`, tre varianti dichiarate:
    celle / tutte le strutture / strutture severe) sui 6 eventi grandine METAR QC A/B:
    **celle 5 hit / 1 miss** (1294 allarmi non accoppiati, POD 0,833, Wilson [0,436-0,970],
    CSI 0,004 indicativo), **strutture 5 / 1** (64 non accoppiati, POD 0,833, CSI 0,071)
    contro **0 hit / 6 miss** del centroide. L'unico miss e' **LIMP** (nessuna cella entro
    40,5 km alle 14:50Z).
  - **Tasso base misurato per run** (obbligatorio accanto al POD): area d'Italia coperta
    **10,1%** mediana (celle) e **5,1%** (strutture), massimo 23,1% e 8,7%; stazioni su 99
    coperte **20,7%** e **14,1%** (massimo 37,4% e 21,2%); stazioni con eventi coperte
    "per caso" **26,9%** -> hit attesi a caso 1,6 su 6, P(X>=5)=0,0066. Sotto il 50% di area
    e di stazioni, quindi il POD sul footprint e' informativo. La variante **severa coincide
    con tutte le strutture** (69 record: 56 `strong` + 13 `intense`, solo candidati).
  - **Nessuna taratura**: n=6, nessuna soglia/formula/peso modificato. In replay MESH e
    ambiente sono `null` con motivo: il collaudo misura **SOI, overhang, VIL density**, non
    MESH. **FAR non stimabile** (13 stazioni severe = 1,35% del territorio).
  - **Documentazione**: `docs/REPLAY_AS_OF.md` §9 (definizioni, tasso base per run, matrice
    2x2 con Wilson, confronto con il centroide, limiti dichiarati). **Test**:
    `scripts/tests/radar_engine/test_footprint.py` (10 casi) e
    `scripts/tests/test_footprint_geometry.py` (11 casi).
- Contenuto della 1.2.4.20 (release sopra la 1.2.4.19) - **replay deterministico del radar engine,
  nessuna funzionalita' nuova dell'app**:
  - **`--as-of <ISO8601 UTC>`** (`scripts/radar_engine/main.py`): un unico clock iniettato
    (`scripts/radar_engine/clock.py`) ancora a un istante **tutte** le letture dell'orologio
    che decidevano quali dati scaricare: slot radar, VIL/ETM/POH, IR_108, ambiente e
    fulmini. L'ancora e' l'istante arrotondato per difetto al passo del prodotto
    (`source.period_s = 300`); i 6 frame sono `T0..T-25` come nel run operativo.
  - **Onesta' in replay**: i dati senza archivio storico **non** vengono presi da oggi.
    Ambiente dall'API di **archivio** Open-Meteo, con gate esplicito sulle variabili di
    profilo: se mancano -> `null` con `environment_unavailable_for_as_of`. Fulmini ->
    `null` con `lightning_history_unavailable`; IR_108 -> `null` con `ir108_history_unavailable`;
    MESH -> `null` con `thermal_levels_missing` (dipende dalle quote termiche). Riepilogo
    `as_of_mode {requested, environment_source, degraded[]}` in `latest.json` e
    `convective_structures.json`, **solo** in replay.
  - **Determinismo misurato**: due run con lo stesso `--as-of` danno i sei file di output
    **byte-identici** (sha256 in `docs/REPLAY_AS_OF.md`): `generated_at` e' ancorato
    all'istante richiesto, i tempi di parete sono `null`, registro predizioni e archivio
    rolling sono saltati (nessuno stato scritto).
  - **Collaudo di falsificazione** (`scripts/validation/asof_bench.py`, una volta): 6 eventi
    grandine METAR QC A/B -> **POD 0/6 = 0,000** (Wilson 95% [0,000, 0,390]), CSI 0,000,
    **69** allarmi non accoppiati; **FAR non stimabile** (il METAR copre 14 stazioni =
    1,46% del territorio). L'esito **non e' informativo** (5 esiti su 7 restano compatibili
    con l'attesa dichiarata POD 0,10-0,30). Soglie overhang 45/50 dBZ **invariate**.
  - **Documentazione**: `docs/REPLAY_AS_OF.md` (cosa e' riproducibile, cosa no, tabella dei
    `null_reason`, verifica grep con `file:riga`, limiti dichiarati).
  - **Test**: `scripts/tests/radar_engine/test_as_of_replay.py` (21 casi: ancoraggio delle
    5 sorgenti, degradazione dichiarata, determinismo, CLI).
- Contenuto della 1.2.4.19 (release sopra la 1.2.4.18) - **solo riparazioni, nessuna
  funzionalita' nuova dell'app**:
  - **Storico delle versioni ripristinato** (`VERSION`): la 1.2.4.18 andava da `BUILD=18` a
    `BUILD=16` perche' il blocco della 1.2.4.17 era stato **sostituito** invece di anteposto
    (74.274 -> 72.964 byte). Il blocco 1.2.4.17 e' stato reincollato **verbatim** dal `VERSION`
    della release 1.2.4.17 (titolo, MAJOR/MINOR/PATCH, `BUILD=17`, `RELEASE_TYPE`,
    `DATE=2026-10-23`, `NOTE` integrale, `APP_FILE`) e l'ordine dei blocchi e' ora 19, 18, 17,
    16, 15, ... (28 blocchi; `BUILD=19/18/17/16` tutti presenti e in quest'ordine).
  - **File di validazione consegnati** (esistevano solo nell'albero di lavoro, in nessuna
    release e su nessun branch): `scripts/validation/build_labels.py` (etichette di eventi
    severi dai bollettini METAR/SPECI italiani: grandine `GR`/`GS`, tornado `+FC`, imbuto
    `FC`/`VCFC`, raffica >= 25 m/s, temporale `TS`; QC proprio A/B/C, merge temporale,
    matching con le celle a tre esiti distinti `matched` / `no_cell_within_gate` /
    `no_snapshot_in_window`), `scripts/validation/power_analysis.py` (numerosita' minima di
    eventi severi perche' l'intervallo di Wilson al 95% abbia una semi-larghezza dichiarata,
    `p = 0,5` come caso peggiore) e `docs/VALIDAZIONE_SEVERO.md` (licenze, dataset, potere
    statistico, protocollo). Nessun dato ESWD scaricato, costruito o pubblicato: la licenza
    ESWD vieta pubblicazione e trasmissione dei dati grezzi e dei derivati di scarso valore
    aggiunto (penale contrattuale fino a 60.000 EUR); il documento dichiara il **METAR come
    fonte di verita'** e che i termini ISD/NODD e la policy WMO sul riuso dei messaggi di
    scambio **non sono stati verificati**.
  - **`AGENTS.md` riallineato ai valori misurati**: per l'html della 1.2.4.18 dichiarava
    2.048.467 byte e `905607B4DDF00BE8...`, mentre il disco dice **2.048.782 byte** e
    **`3A442845F14125B6...7E9ADAC0`** (lo stesso valore `rel` del manifest di upload della
    1.2.4.18); la sezione ora descrive la versione attiva 1.2.4.19 con gli hash misurati.
  - **Bump**: html rinominato `mri-light-1.2.4.19.html`, `APP_VERSION` / `APP_RELEASE_DATE` /
    `APP_CHANGELOG` aggiornati in-app, `sw.js` con `CACHE_NAME = 'mri-1.2.4.19'`, righe `cp`
    dei 3 workflow che costruiscono `_site` e i 24 test `.mjs` riallineati in **entrambe** le
    forme (letterale e pattern con i punti escapati: sostituire solo la prima lascia 4 test
    rossi).
- Contenuto della 1.2.4.18 (release precedente, sopra la 1.2.4.17) - **stack severo con etichette oneste**:
  - **S1 ambiente** (`scripts/radar_engine/severe_stack.py`): CAPE/CIN, shear 0-6 km (proxy
    10 m / 500 hPa dichiarato), SRH 0-3 km **solo** se ci sono almeno 4 livelli di vento e uno
    sopra i 2 km (altrimenti `srh: null` con `null_reason`), LCL e WMAXSHEAR. Riferimento
    europeo Pucik et al. 2015 (MWR 143:4805) citato **come riferimento**, mai come soglia locale.
  - **S2 grandine**: VIL density da `VIL`/`ETM` (Amburn & Wolf 1997, soglia 3,5 g/m3 riportata
    come citazione bibliografica, non tarata qui) e MESH (Witt et al. 1998) **solo** con >= 4
    livelli CAPPI: con i 2 livelli configurati (CAPPI_2, CAPPI_6) il campo esce `null` con
    `mesh_unavailable_reason = "cappi_levels<4"`. Nessun "MESH-like" derivato dal VIL.
  - **S3 overshooting top**: riuso di `phase2/satellite_ot.py` (Bedka et al. 2010) con booleano,
    confidence, fonte e timestamp del frame IR.
  - **`combine()`**: verdetto unico dichiarativo con `rotation_measurable: false` e
    `probability: null` + motivo (nessuna etichetta ESWD: nessuna probabilita' calibrata).
  - **Terminologia e artefatti**: `supercell.py` -> `convective_structure.py` (alias di import
    mantenuto), indice `ssi` -> `soi` (`structural_organization_index`), livelli
    `organized / strong / intense`, `data/radar/supercells.json` ->
    `data/radar/convective_structures.json` (chiave `structures`, `structure_id`).
  - **Dedup** cella/storm object (un record per sistema, `merged_from`), fix
    `latest_frame_index` e `status`, `confidence` **derivata** (gate + persistenza + copertura,
    formula nel docstring) al posto della costante `"low"`.
  - **Fulmini**: backoff allineato al modulo (12 passi) e stop dopo 3 errori consecutivi,
    applicato **solo oltre il grace di 9 passi** di ritardo di pubblicazione misurato — da 37
    richieste HTTP 403 per run a 12, un tentativo per slot (fermarsi a 3 azzererebbe il layer,
    perché il primo slot utile arriva tipicamente a k=9).
  - **Registro predizioni**: `data/state/severe_predictions.jsonl` in append con rotazione a
    30 giorni (`ts, cell_id, lat, lon, soi, vil_density, mesh, ot, environment, version`).
## Versione precedente: 1.2.4.16

- Contenuto della 1.2.4.16 (release sopra la 1.2.4.15):
  - **Polo senza pixel "spalmati"** (`fmPolarCapMean` / `fmPolarCapColor`). Due precisazioni
    verificate il 2026-10-23, perche' cambiano la diagnosi rispetto alla 1.2.4.15: (1) la vista
    polare usa SOLO il WebP pre-renderizzato (`fmPolarSetActive` e' attiva solo quando
    `fmWebpFrameUrl()` esiste) e **non esiste alcun painter del frame `.om` in proiezione
    polare**, quindi non c'e' un secondo ramo con il clamp a 85 da correggere; (2) il frame
    `.om` **non contiene dato sopra 85,05 N**: la `bbox` del manifest dice 20..90 ma l'array
    valori del file ha 262 righe a 0,25 gradi (20..85,05; 522 righe a 0,125 per `dwd_icon`) e
    `getValueFromLatLong` a 86/88/90 N restituisce `NaN` sia su `ncep_gfs025` sia su `dwd_icon`,
    quindi "campionare la latitudine vera dal `.om`" e' impraticabile: il dato non esiste.
    Il residuo visibile era il cap: la dissolvenza lineare teneva l'azimuth della riga 0 (con le
    etichette bianche e le frecce scure disegnate dentro il WebP) al 40-60% per quasi tutto il
    cap, e il colore del capolo era la **media**, trascinata dalle etichette. Ora il capolo e'
    la **mediana per canale** dei pixel opachi della riga 0 (helper pura `fmPolarMedian`,
    cacheata su `fmPolarFrame.pixels`) e la dissolvenza e' **cubica** `w0 = (1 - t)^3`:
    continuita' esatta sul bordo (t = 0), 0,51 a un grado, 0,22 a due gradi, 0,06 a tre gradi.
    Misura dell'anello attorno al polo (720 campioni per raggio, frame `ncep_gfs025`
    `pressure_msl` 2026-10-23T00Z): deviazione standard angolare 10,66 -> 2,99 a r = 2 px
    (lat ~89 N), 11,37 -> 6,47 a r = 4, 11,45 -> 9,56 a r = 6; colori distinti 7 -> 13 a r = 2.
  - **Zone a rischio nascoste all'apertura delle mappe previsionali**: `fmRiskOverlayPlan`
    (pura), `fmRiskOverlayCandidates`, `fmHideRiskOverlays` e `fmRestoreRiskOverlays`,
    richiamate da `toggleForecastMaps()`. Lo stato e' **per layer** (visibile/nascosto), non un
    booleano: si nascondono `provinceGeoJsonLayer` (107 poligoni, pane `tilePane`, riempiti da
    `colorForMetric` e **ricolorati** dalla modalita' DPC con `DPC_ALERT_COLORS`), le voci di
    `provinceLayerMap` e `continuousOverlay` (immagine della vista continua, `overlayPane`
    z 400, **sopra** il pane delle mappe a z 360). `borderOverlayLayer` (bordi ISTAT, z 410)
    resta visibile: non porta colore di rischio ed e' l'unico disegnatore dei confini italiani
    (la geografia Natural Earth delle mappe esclude i confini con l'Italia). Se l'utente aveva
    le zone spente, alla chiusura restano spente.
  - **Reset del player al cambio modello/variabile/run**: `fmPlayerResetState` (pura) +
    `fmResetPlayerForModelChange`, agganciata a `fmDomainChanged`, `fmVariableChanged` e
    `fmRunChanged`. Ferma la riproduzione (bottone ▶), riporta `fm-slider` a `0`, azzera
    contatore e data/ora, invalida il frame in volo (`fmWebpGeneration`) e le cache di
    prefetch/decode del modello precedente (`fmStopPreload`, `fmStopWarm`,
    `fmWebpDecodedImages`), toglie i layer e il frame polare vecchi e mostra il loader finche'
    il primo frame del nuovo modello non e' pronto.
  - **Test**: nuovi `scripts/tests/test_fm_polar_cap_fade.mjs` (mediana robusta, dissolvenza
    cubica, assenza di clamp a 85 nel painter, assenza del ramo `.om` polare),
    `scripts/tests/test_fm_risk_overlay_state.mjs` (`fmRiskOverlayPlan` per-layer) e
    `scripts/tests/test_fm_player_reset.mjs` (`fmPlayerResetState`); `test_fm_polar_cap.mjs`
    aggiornato alla nuova formula e al file 1.2.4.16.

## Versione precedente: 1.2.4.15

- File applicativo: `mri-light-1.2.4.15.html` (`APP_VERSION = '1.2.4.15'`).
- Contenuto della 1.2.4.15 (release sopra la 1.2.4.14):
  - **Polare - primo fix dell'artefatto a stella al polo** (`fmPolarPaintBase`): il WebP del
    renderer si ferma a 85,05112878 N (latitudine di taglio Mercator). Il clamp
    `lat = min(north, lat)` mandava ogni pixel sopra 85 N sulla riga 0 del WebP mentre `sx`
    continuava a variare con l'azimuth: la riga 0 veniva replicata a ventaglio su 360 gradi e,
    con isolinee/valori/frecce disegnati dentro il WebP, si vedevano raggi a stella convergenti
    sul polo. La 1.2.4.15 ha interpolato la fascia 85..90 N con `fmPolarCapMean` (media dei
    pixel opachi della riga 0) e `fmPolarCapColor` (`lerp(capolo, riga0_azimuth, 1 - t)`).
  - **Regione Emisfero nord per i 4 domini globali**: `dwd_icon`, `ncep_gfs025`, `ecmwf_ifs025`,
    `meteofrance_arpege_world025` usano sempre la regione `north` per `index.json` e per gli URL
    dei WebP, qualunque sia il valore del selettore UI (`fmRegionForDomain`, `FM_GLOBAL_DOMAINS`).
  - **Service Worker con cache applicativa**: `CACHE_NAME = 'mri-1.2.4.15'`, nessun precache
    dell'html da 2 MB, nessuna intercettazione delle richieste con header `Range` (i frame `.om`
    usano 206), stale-while-revalidate per gli indici e cache-first per i WebP.
  - **CI - merge su `fm2-rendered` serializzati**: gruppo di concurrency unico
    `fm2-rendered-writer` nei 5 workflow per-fornitore.

## Versione precedente: 1.2.4.14

- File applicativo: `mri-light-1.2.4.14.html` (`APP_VERSION = '1.2.4.14'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.14', date: '2026-10-22' }`).
- Contenuto della 1.2.4.14 (release sopra la 1.2.4.13):
  - **Selettore multi-run WebP e retention**:
    - Archiviazione multi-run con percorsi dedicati (`runs/<run_id>/`) e retention delle ultime 3 run storiche per `(regione, dominio)` tramite `scripts/forecast_v2/prune_fm2_run_index.py`.
    - Selettore della run accanto ai controlli del player con data/ora locale, conteggio frame e percentuale di completezza WebP.
    - Flag `fmRunManual`: preserva la run scelta manualmente dall'utente durante il cambio di dominio.
    - Allineamento `fmDisplayValidTimes` / `fmUpdateTimeDisplay` / `fmRebuild`: corretta visualizzazione e gestione oraria per frame storici e attuali.
    - Integrazione completa di tutte le fonti in 'Fonti & Metodologie' (Mappe previsionali `.om`/WebP multi-run, Ensemble, METAR, SSI radar supercelle) e correzione refusi attribuzione.
  - **Manifest polling a due sorgenti indipendente**:
    - Polling ogni 5 minuti con verifica sia del manifest engine (`latest.json`) sia dell'indice WebP (`index.json`).
    - Eliminata la guardia restrittiva su `generated_at` per ricaricare tempestivamente l'indice WebP appena disponibile.
  - **Motore V2 e renderer in streaming frame-by-frame**:
    - Cache `_DOMAIN_CHILD_MAP_CACHE` e letture parallele con `asyncio.Semaphore(32)` in `_selective_arrays_async` (`forecast_v2_engine.py`): elimina le scansioni sequenziali ripetute di `get_child_by_name`, riducendo su `ncep_gfs025` le richieste HTTP Range da 4.633 (~90,8 s/frame) a 2.272–2.293 (~13,2 s/frame a cache fredda) e 1.968–1.974 (~10,4–10,7 s/frame a cache calda).
    - Guardia NO-OP in streaming: `forecast_v2_engine.py` scrive `noop: true` e `frames: []` nel `--progress-manifest`, e `render_fm_webp.py` termina subito con codice `0` senza rigenerare i WebP né sporcare `out_dir`; in modalità `--watch-manifest` garantisce la presenza delle directory dei domini anche a partenza a freddo.
  - **CI e automazione cron-job.org**:
    - Nei 5 workflow per-fornitore (`forecast-maps-{dwd,dwdicon,ecmwf,ncep,meteofrance}.yml`): output `changed=true` dal job `engine` (salta upload degli shard e `render-merge` in caso di NO-OP; `render-merge` gira con `if: ${{ !cancelled() && needs.engine.outputs.changed == 'true' }}` così un dominio cambiato viene pubblicato anche se l'altro dominio della matrice fallisce), rimosso il `fi` orfano in `forecast-maps-ecmwf.yml`, e dispatch `forecast-maps-published` condizionato a `steps.commit_webp.outputs.published == 'true'`.
    - Script `scripts/cronjobs/setup_cronjobs_api.js` (aggiornamento `PATCH` idempotente, payload senza `inputs` per `forecast-maps-index.yml`, rimozione header `User-Agent`, fail-fast su errore `getExistingJobs`, rate-limit 13 s su `PUT` e 1,5 s su `PATCH`) e documentazione `docs/CRONJOBS_SETUP.md`.

## Versione precedente: 1.2.4.13

- File applicativo: `mri-light-1.2.4.13.html` (`APP_VERSION = '1.2.4.13'`; ultimo blocco
  changelog in-app `{ version: '1.2.4.13', date: '2026-10-21' }`).
- Contenuto della 1.2.4.13 (release sopra la 1.2.4.12):
  - **Renderer - WebP autosufficiente**: le isolinee (fitte, con il valore numerico etichettato) e le frecce del vento sono disegnate dentro l'immagine WebP dal renderer server-side: il livello vettoriale WML sovrapposto non e' piu' necessario. I livelli sono multipli regolari dell'unita' nativa e il raster base non viene mai risamplato (l'overlay e' un layer separato in alpha).
  - **Renderer - solo tema light**: rimossa la variante `dark/` e il flag `--themes dark`; il tema scuro non e' piu' generato lato server.
  - **Client - interruttori opzionali rimossi**: dalla sezione Mappe Previsionali spariscono contorni, frecce, griglia, tema scuro e il selettore di densita' (sono tutti dentro il WebP); il fast-path WebP e' sempre preferito quando esiste.
  - **CI - pipeline delle mappe sbloccata**: i 5 workflow per-fornitore non fallivano piu' sul fetch dei branch dati (`sparse-checkout` in modalita' cone con checkout tolerato) ne' sul percorso degli artifact (`download-artifact`): `fm2-rendered` viene finalmente pubblicata (4.620 WebP).
  - **CI - costo della pipeline ridotto**: l'index-builder materializza solo i manifest JSON (non piu' 240+ MiB di WebP) e il render-merge non scarica piu' l'intero albero WebP, perche' il commit usa gia' un indice temporaneo popolato dal tree del branch (sicurezza provata con git reale 2.53.0).
  - **CI - cron-job.org**: i 3 job dei provider sono stati eliminati (ridondanti col cron nativo dei workflow, che avrebbe prodotto un dispatch triplo su `dwd_icon`); restano i 4 job radar/satellite/data/phenomeni.
  - **Test**: nuovo `scripts/tests/test_render_fm_webp_overlay.py` (26 test) e nuovo `scripts/tests/test_fm_webp_selfcontained.mjs` (55 controlli); i contratti light-only dei test esistenti sono stati aggiornati.
- Contenuto della 1.2.4.12 (release sopra la 1.2.4.11):
  - **CI - cache dati su branch dedicato `fm2-cache`**: i frame `.om` e le tile WebP generati
    non vengono piu' committati su `main` ma su un branch dedicato `fm2-cache`, quindi i dati non
    crescono piu' la storia di `main`.
  - **CI - workflow `forecast-maps-v2.yml` riscritto**: legge i dati preesistenti da `fm2-cache`
    (`git fetch --depth=1 origin fm2-cache` + `git checkout FETCH_HEAD -- data/fm2/<dominio>`),
    committa in cima al tip di `fm2-cache`, pusha con retry e chiude con uno **squash a un solo
    commit** (`git commit-tree` + `git push --force-with-lease`): il branch resta a un commit e non
    accumula storia.
  - **Client - nuovo repository**: `FM_CACHE_BASE` e `FM_RENDERED_BASE` ripuntano al nuovo
    repository `meteoriskitalia-netizen/MeteoRisk-Light-v2`, path
    `/refs/heads/fm2-cache/data/...`.
  - **Test**: 20 file aggiornati, 31 riferimenti da `1.2.4.11` a `1.2.4.12` (bump dei riferimenti
    all'APP_FILE, nessuna asserzione nuova).
  - **Nota motore**: nessuna modifica al motore V2 ne' al renderer, `scripts/forecast_v2/*` sono
    identici alla 1.2.4.11.
- Contenuto della 1.2.4.11 (release sopra la 1.2.4.10):
  - **Renderer/Client - palette pioggia riscritta**: 18 bande da 0 a 50 mm, di cui 17 opache
    (alpha 1.0; la sola banda sotto 0,1 mm resta trasparente = nessuna pioggia), contro le 15
    precedenti con le prime trasparenti o semitrasparenti e le ultime 3 identiche. I breakpoint
    0.01/0.055 erano sotto il quanto di 0.1 mm raggiungibile nei dati e il valore minimo positivo
    cadeva su alpha 0.4: la pioggia debole era un velo quasi invisibile.
  - **Renderer/Client - geopotenziale riscritto** sul modello Meteociel: 31 bande con alpha 1.0
    (era 0.7 su tutte), Z500 4920-6120 m passo 40, Z850 700-1900 m, Z1000 -800-400 m. Prima Z500
    aveva 11 bande con salti di 200 m, Z850 lasciava fuori il 23,5% dei valori e Z1000 l'82,4%.
  - **Renderer/Client - isobare e `pressure_msl`**: isobare ogni 5 hPa (erano 4); la banda di
    bianco pieno `[1010, 1016)` di `pressure_msl` (32,9% delle celle) diventa grigio chiaro nel
    solo tema chiaro (nel tema scuro il bianco resta).
  - **Client - palette unica**: legenda e WebP usano le stesse scale nostre, iniettate nel registro
    della libreria (`defaultOmProtocolSettings.colorScales`) e passate come terzo argomento a
    `getColorScale`. Prima la legenda leggeva la scala della libreria e la mappa quella del
    renderer: due palette diverse per la stessa variabile.
  - **Client - legenda a bande di uguale larghezza** (come Meteociel) con tooltip e intervallo, e
    unita' `mm · <passo>` calcolata dai `valid_times` della serie (1 h, 3 h o 6 h secondo il
    dominio e la fascia di orizzonte), omessa se non determinabile.
  - **Motore V2 - domini da 10 a 7**: restano `dwd_icon`, `dwd_icon_eu`, `dwd_icon_d2`,
    `ecmwf_ifs025`, `ncep_gfs025`, `meteofrance_arpege_world025`; rimossi
    `ukmo_global_deterministic_10km`, `jma_gsm`, `cma_grapes_global`, `italia_meteo_arpae_icon_2i`.
  - **Motore V2 - nuovo dominio `ncep_gfs013`**: GFS di superficie a 0,117° (griglia reale
    3072x1536, il nome "013" e' fuorviante), croppato sull'Europa con bbox `(34, -15, 62, 40)` come
    `dwd_icon_eu`. `ncep_gfs025` e' un prodotto solo upper-air e non contiene alcuna variabile di
    precipitazione (0 su 24): la sovrapposizione fra i due e' 0 variabili, quindi si tengono
    entrambi. Con `ncep_gfs013` arrivano precipitazione, nuvole a 3 livelli, neve e vento a 10 m a
    risoluzione doppia.
  - **Motore V2 - download selettivo via HTTP Range**: `fsspec` + `aiohttp` con
    `OmFileReaderAsync.from_fsspec` leggono dal frame remoto solo le variabili necessarie invece del
    file intero, con **fallback esplicito** al download completo se `fsspec` manca o il formato
    remoto non funziona (`--no-range` forza il percorso classico).
  - **Motore V2 - variabili derivate** (prima il motore risolveva solo nomi esatti): `dew_point_2m`
    (Magnus da T2m + RH2m), `wind_speed_*` e `wind_direction_*` (coppia calcolata dalle componenti
    u/v) e `precipitation_cum` (cumulata dall'inizio della run, sommando i frame in ordine di
    `valid_time`).
  - **Motore V2 - contratto del vento**: si pubblicano `wind_speed_10m/850hPa/300hPa` e
    `wind_direction_10m/850hPa/300hPa` in coppia; le componenti `u/v` non sono piu' pubblicate
    (restano letture interne). La libreria client `@openmeteo/weather-map-layer@0.2.2` tratta i nomi
    `_speed_`/`_direction_` come coppia e lancia se manca la secondaria; inoltre per i nomi
    `_[uv]_component` il client derivava gia' `sqrt(u^2+v^2)`, quindi pubblicare u/v mostrava cose
    diverse fra percorso `.om` e percorso WebP.
  - **Motore V2 - 31 variabili pubblicate** (erano 24): aggiunge `dew_point_2m`,
    `relative_humidity_700hPa`, le sei `wind_speed_*`/`wind_direction_*` e `precipitation_cum`,
    togliendo le componenti `u/v` a 10 m.
  - **Client - filtro disponibilita' variabili**: il selettore mostra solo le variabili realmente
    presenti nel dominio (campo `variables` del manifest, unione sui frame), invece di offrire mappe
    destinate a restare vuote (es. `surface_pressure`, assente in tutti i domini).
  - **Client - domini ed etichette**: `FM_DOMAINS` = 7 domini; nuove etichette 'Punto di rugiada
    2 m', 'Umidita' 700 hPa', 'Vento 10 m', 'Vento 850 hPa', 'Jet Stream 300 hPa', 'Cumulata
    precipitazione'.
  - **Test**: `test_forecast_v2_scale_step.py` (quantizzazione `.om`), `test_fm_webp_palette_sync.mjs`
    (coerenza palette renderer/client, con prova di sensibilita'), test della coppia vento e delle
    derivate nel motore.
  - **Nota dati**: i dati dei 4 domini rimossi **saranno potati dopo il deploy**, non in questa
    release.
- Contenuto della 1.2.4.10 (release sopra la 1.2.4.9):
  - **Motore V2 - fix quantizzazione `.om`**: `scale_factor` era passato uguale al passo (0.1)
    mentre la convenzione `omfiles` e' `valore = int / scale_factor`, quindi il passo effettivo
    diventava 10 (10 °C, 10 hPa, 10 m/s, 10 mm/h); le mappe risultavano a 4-5 bande piatte e la
    pioggia sotto i 5 mm/h finiva a 0, cioe' TRASPARENTE. La tabella diventa `VARIABLE_STEP`
    (passo) e il writer riceve `scale_factor = 1.0 / passo`.
  - **Motore V2 - guardia NO-OP**: il motore non riscrive i frame gia' pubblicati se il
    `reference_time` non cambia: servono `--force`/`force_update=true` oppure il ciclo di
    forecast successivo.
  - **Client - filtro disponibilita' variabili**: il selettore variabili mostra solo le variabili
    realmente presenti nel dominio (campo `variables` del manifest, unione sui frame),
    eliminando le mappe vuote (`surface_pressure` e' assente in tutti i 10 domini;
    `ncep_gfs025` pubblica 10 variabili su 24).
  - **Test**: `scripts/tests/test_forecast_v2_scale_step.py` (15 test, round-trip omfiles che
    fallisce col codice vecchio).
- Contenuto della 1.2.4.9 (release sopra la 1.2.4.8):
  - **CI - Mappe previsionali**: nuova regione di rendering WebP `domain` (intero dominio)
    accanto a Europa e Italia nel workflow `forecast-maps-v2.yml` (shard `render` + single-writer
    `render-merge`, indice `domain/index.json`).
  - **Client - legenda a segmenti con tick numerici**: la legenda delle Mappe previsionali
    e' composta da una banda per colore, posizionata in modo proporzionale ai valori reali,
    con tooltip dell'intervallo `[lo - hi)` e un asse a tick adattivi (max 9); fallback
    invariato per le scale non-breakpoint.
  - **Client - preload WebP parallelo (pool)**: il preload usa un pool a concorrenza
    (`FM_PRELOAD_CONCURRENCY`) con fast-path WebP (`new Image`) e fallback automatico al
    layer `.om` su errore/timeout.
  - **Client - fix Mappe previsionali**: gate tema scuro (`themes` array + path per-tema),
    race su metadati/indice (token di generazione), leak Chart.js (un solo `setInterval`
    condiviso + `clearInterval`/timeout), regione `domain` per il rendering per-dominio,
    upsampling mappe e rimozione thinning.
- Contenuto della 1.2.4.8 (release sopra la 1.2.4.7):
  - **Mappe previsionali - fast-path raster WebP pre-renderizzati**: il client serve le
    mappe come raster via `L.imageOverlay` dalla cache `data/fm2-rendered` (non piu' i frame
    `.om` scaricati per il layer raster).
  - **Renderer server-side**: nuovo `scripts/forecast_v2/render_fm_webp.py` (Pillow) che
    renderizza i WebP per regione, con indice per-regione `index.json` e `color_scales.json`.
  - **Regioni di rendering**: Europa e Italia; per ogni coppia regione/dominio il ritaglio
    e' l'intersezione tra il bbox del dominio e il bbox della regione.
  - **Workflow**: `forecast-maps-v2.yml` renderizza i WebP dopo il motore e li pubblica in
    `data/fm2-rendered`; i 3 workflow che copiano `data/fm2` in `_site` copiano anche
    `data/fm2-rendered`.
- Contenuto della 1.2.4.6 (release sopra la 1.2.4.5):
  - **Mappe previsionali - fix "schermata bianca"**: `fmRegisterDomain` ora registra/aggiorna
    la grid Italia sul dominio attivo (`fmDomain`) oltre al fallback legacy `fm2`
    (`applyGrid` in-place); le mappe previsionali tornano a visualizzarsi.
  - **Mappe previsionali - dominio rimosso**: rimosso il dominio CHMI ALADIN (2 km)
    (`chmi_aladin_central_europe_2km`) dall'elenco `FM_DOMAINS` delle Mappe previsionali
    (da 11 a 10 domini); nessun'altra modifica funzionale.
  - **Mappe previsionali cache-only**: rimossa la sorgente S3 (switch `fm-source-select`,
    fallback `useS3`, `fmSourcePref`, `fmSourceChanged`, `FM_BASE`); la cache `data/fm2`
    e' l'unica fonte; gli errori di `fmRegisterDomain`/`fm2FetchMeta` e di frame mancante
    sono ora visibili via `fmSetStatus` (prima muti -> possibile causa "mappe bianche");
    filtro variabili `FM_CURATED_VARS` applicato sempre.
  - **Mappe previsionali V2**: rimosso il client V2 dall'app; pannello "Mappe
    previsionali" con registro domini (`fmRegisterDomain`) nel blocco FM; set variabili curate.
  - **Motore forecast_v2**: orizzonte intero (`V2_MAX_FRAMES=0`, `--valid-frames 0`)
    con workflow `forecast-maps-v2.yml` allineato.
  - **Popup mappe previsionali in-frame**: su mobile il popup delle mappe previsionali
    non copre piu' l'intera pagina (in-frame nel viewport).
  - **Download tile piu' veloce**: block cache da 512 KB nelle richieste tile
    (da 9 a 3 richieste/tile).
  - **Formato numerico**: i valori meteo della UI passano dall'helper `fmtNum(v,d)`
    (blocco `//#pure# BEGIN numFormat`) con precisione fisica: temperatura/vento/pioggia
    1 decimale, umidita/pressione/probabilita interi; i float lunghi della pipeline IDW
    non vengono piu' stampati raw (in `updateUI`, `renderModelDaily`, tooltip chart e
    pannelli MNW); null/non-finiti -> `--`.
  - **Etichette zona**: le province mostrano "Provincia di <nome>" (pannello zona,
    tooltip rischio, riepilogo rischio, status); citta/comune restano con il nome nudo.
  - **Supercelle (LIVE)**: attivazione spostata nel pannello LIVE (rimosso il toggle
    dalla main); sub-toggle Traccia/Forecast/Fenomeni/Grandine nel LIVE, visibili a
    supercelle attive.
  - **Grandine**: nuova metrica sotto Sviluppo con due sottolivelli (Probabilita
    potenziale 0-5 e Dimensione stimata in mm) che colora province/celle (dati
    client-side da `hailMetrics`; soglie stima non calibrate).
  - **Player**: rimosso il "kick" di velocita' (il pacing al 1x resta 1000 ms/frame).
  - **Bordi/confini**: i confini regionali/provinciali sono ora visibili sopra il
    satellite (nuovo pane dedicato, stroke-only).
  - **Grandine**: nuovo toggle dedicato in UI.
  - **CAPPI**: CAPPI_2/CAPPI_6 attivati (overhang non piu' neutro).
  - **Vortex**: proxy hook echo su K frame coerenti + morfologia per-frame persistita
    (`tracks.json`).
  - **Grandine multi-prodotto**: POH primario + struttura verticale (VIL/ETM/CAPPI/overhang)
    + H0 per-cella + gate fulmini ricalibrato.
  - **Vortex**: riduzione falsi positivi + deduplica eventi (badge come evento, non per-frame).
  - **UI**: distinzione esplicita tra rischio ambientale NWP (potenziale) ed evento
    osservato radar.
  - **Nuovo**: logica overshooting top da IR_108 (DPC) sulla griglia radar; entra in
    SSI v2 e come corroboratore satellite di hail/vortex.
  - **Multifonte**: prototipo isolato adapter OPERA CIRRUS (`radar_engine/fusion/`), non attivo.
  - **Pannello LIVE**: ospita la funzione "Supercelle radar" (sub-toggle nel LIVE),
    raggiungibile anche senza fulmini.
  - **Mappe previsionali (1.2.4.0)**: nuova sezione basata su Open-Meteo Weather Map
    Layer (maps.open-meteo.com / openmeteo.s3.amazonaws.com, CC BY 4.0), nata al posto
    del vecchio modulo Meteociel (dismesso); solo visualizzazione sinottica, nessun
    impatto sui calcoli. Selettore modello/dominio (default DWD ICON EU 0.0625,
    `dwd_icon_eu`; 10 domini dopo la rimozione del dominio CHMI ALADIN nella 1.2.4.5), variabile e ora di previsione; selettore area
    geografica (11 voci: 10 aree bbox predefinite + "Intero dominio"); player con
    velocita' (Lenta/Normale/Veloce) e slider; tasto "Preload" con contatore di
    avanzamento + warm-ahead del frame successivo; layer serviti via protocollo `om://`;
    flag `forecastMaps` attivo di default.
- **Limiti noti**: l'overshooting top e' un proxy IR-only (senza WV/BTD); l'adapter
  OPERA CIRRUS e' un prototipo isolato e non attivo; le soglie hail/vortex sono
  sperimentali.
- Le release vivono in `releases\MeteoRisk-Light-X.Y.Z-GitHub-Production-Hardening\`.
- Regola dello storico: si PRESERVA. Mai rinominare una cartella di release esistente;
  per una nuova versione si crea una nuova cartella copiando lo stato attivo e bumpando
  solo i file sensibili (html, VERSION, workflow, test).

## Architettura dati

Sito statico piu' sei workflow GitHub Actions che aggiornano i dati e pubblicano su Pages:

| Workflow | Ruolo |
| --- | --- |
| `radar-engine.yml` | ogni 5 min scarica i prodotti radar DPC (VMI), rileva e traccia le celle convettive, committa **solo** i derivati in `data/radar/` (`latest.json`, `storms.geojson`, `tracks.json`, `supercells.json`) e l'archivio rolling su branch orfano `radar-history`, build dell'artefatto Pages e deploy |
| `satellite-engine.yml` | ogni 5 min scarica i frame WMS EUMETSAT (6 sorgenti: 3 Europa + 3 Italia), li ri-codifica in WebP e li pubblica con force-push sul branch orfano `satellite-cache` (finestra rolling di 25 slot = 2 ore). **Niente** build/deploy Pages in questo workflow: i frame arrivano su Pages perche' radar-engine e update-weather-data la restaurano da `satellite-cache` nell'artefatto di deploy |
| `update-weather-data.yml` | ogni 10 min: check del run ECMWF IFS + canary Best Match -> fetch Open-Meteo -> build, validazione e pubblicazione del dataset derivato in `data/latest/` (commit e deploy **solo** con nuovo dataset valido) |
| `phenomena-verify.yml` | ogni 10 min valuta i fenomeni grandine/rotazione dai derivati radar + fulmini MLI EUMETSAT (WMS anonimo, CC-BY-4.0) e committa `data/phenomena/{events,badges}.json` su `main` (niente build/deploy: i file arrivano su Pages nell'artefatto di radar-engine e update-weather-data) |
| `forecast-maps-v2.yml` | ogni 6h (cron-job.org) genera la cache mappe previsionali V2 in `data/fm2/` (`<VALID>.om` + `latest.json`, crop multi-variabile, orizzonte intero `--valid-frames 0`, prune). Da 1.2.4.12 i dati (frame `.om` + WebP) NON stanno piu' su `main` ma sul branch `fm2-cache`: il commit nasce dal tree del branch + allowlist dei soli path `data/fm2/**` (isolamento indice), il push dei WebP e' incrementale a soglia 1,4 GiB, il job engine ha `timeout-minutes: 180` |
| `deploy-pages.yml` | deploy manuale/consolidamento: ricostruisce `_site/` con app + `data/latest`, `data/geography`, `data/radar` (incl. archivio rolling `radar-history`), `data/phenomena`, `data/fm2` e `satellite/` (finestra `satellite-cache`) e pubblica su Pages (`configure-pages` + `upload-pages-artifact@v4` + `deploy-pages@v4`, concurrency dedicata `pages-deploy` come gli altri) |

- I 4 domini **globali** (`dwd_icon`, `ecmwf_ifs025`, `ncep_gfs025`, `meteofrance_arpege_world025`) usano il bbox emisferico `NORTH_HEMISPHERE_BBOX = (20.0, -180.0, 90.0, 180.0)` (lat 20..90N, lon intera), definito in `scripts\forecast_v2\forecast_v2_engine.py`. Il renderer WebP pubblica anche la regione north, selezionabile come Emisfero nord nel player. Il client la presenta in proiezione stereografica polare dall'alto: riproietta i frame WebP, mantenendo colori, isolinee numeriche e frecce del vento; aggiunge graticola e coste Natural Earth. Il frame sorgente è Web Mercator fino a 85.05N, quindi il piccolo cappuccio fino al Polo usa il valore del bordo più vicino. T850 è etichettata ogni 4°C. I 3 regionali mantengono i loro bbox (`dwd_icon_eu`/`ncep_gfs013` `(34,-15,62,40)`, `dwd_icon_d2` `(43.18,-3.94,58.08,20.34)`).

- I frame satellitari sono WebP a **risoluzione invariata**: stesso slot, stesso
  orologio e stessi formati dati della codifica precedente, solo meno byte.
- GeoTIFF radar raw e payload Open-Meteo non vengono mai committati: solo derivati.

### Archivio SRT1 per provincia (`srt1-province-archive`)

`scripts/radar_engine/srt1_province_archive.py` pubblica, una volta per run,
le statistiche orarie di cumulata SRT1 **per provincia** (107) in
`YYYY/MM/DD/HH.json` sul branch orfano `srt1-province-archive`: per ogni
provincia `mean`/`max`/`p90` in mm, `wet` (frazione di pixel bagnati),
`valid` (frazione di pixel della provincia dentro la copertura radar), `px` e
`vpx`. Nessuna griglia viene archiviata.

Serve al verificatore: `scripts/verification/risk_verification.py
--radar-province-dir` legge quelle ore e porta `coverage.radar.reason` a `ok`,
registrando `rd` (max mm della provincia) e `rdc` (copertura) per ogni riga di
pioggia. Senza archivio il campo resta `radar_grid_not_embedded`, perche'
`accumulation.json` pubblica statistiche per macro-area e non la griglia.

Costo misurato sul prodotto reale (2026-11-23): la griglia SRT1 e'
1400x1200 (13.440.000 B non compressi) e un GeoTIFF deflate pesa 418.712 B
(slot secco), 419.611 B (autunno), 669.077 B (convettivo, max 94,98 mm) —
10,05-16,06 MB al giorno a 24 file, cioe' **3,42-5,46 GiB/anno** (4,10 sul
valore tipico). Le statistiche per provincia costano **11.032 B per ora**
(0,26 MB/giorno, **96,6 MB/anno = 92,2 MiB**): **45,5x meno** del GeoTIFF
deflate tipico (38x sullo slot secco, 61x sul convettivo). Per questo si
archiviano le statistiche, non la griglia.

`valid` non e' un dettaglio: la copertura radar **cambia da slot a slot**
(misurato: 2026-11-23T09:30Z -> 98/107 province sopra 0,5, le 9 siciliane sotto;
2026-11-13T19:10Z -> 106/107). Una provincia sotto la soglia resta **senza**
`rd`: "radar cieco" non e' "0 mm misurati".

**Licenza.** Radar-DPC e' **CC BY-SA 4.0**. L'archivio e' un'**opera derivata**:
ogni file dichiara `licence`, `licence_url`, `attribution` e `derivative`, e il
branch pubblico porta `README.md` + `LICENCE.md`. Il **share-alike** impone che
i derivati ridistribuiti restino CC BY-SA 4.0 con la stessa attribuzione
("Dati: Radar-DPC — Dipartimento della Protezione Civile").


## Trigger

Ogni workflow parte da `workflow_dispatch` (manuale); i workflow operativi
accettano anche `repository_dispatch`:

- `ci-run` -> radar-engine + satellite-engine (dispatch esterno ogni 5 min);
- `ci-weather` -> update-weather-data (dispatch esterno ogni 10 min).

Eccezione: il monolite legacy `forecast-maps-v2.yml` ha SOLO `workflow_dispatch`:
il trigger `repository_dispatch` [ci-run] e' stato rimosso con il commit `f3c093e3`
(P0.1, 2026-12-29, "disarm forecast-maps-v2 monolith").

Il dispatch esterno e' **best-effort**: se non arriva, l'unico recupero e' un
trigger manuale via `workflow_dispatch`. Nessuna garanzia di latenza fissa sui dati.

## Test

Verifiche di riferimento (eseguite su questa release):

```bash
# Comando ufficiale su questo host: la cattura fd di pytest e' instabile
# (OSError: [WinError 6] Handle non valido sui test che lanciano subprocess) e
# con -s la console cp1252 rompe sul carattere U+2192, quindi --capture=sys.
$env:PYTHONIOENCODING='utf-8'                        # PowerShell
python -m pytest scripts\tests\radar_engine -q       # 227 passed
python -m pytest scripts\tests\phenomena -q          # 125 passed, 1 skipped
python -m pytest scripts\tests -q --ignore=scripts\tests\test_decide_cycle.py --capture=sys
                                                     # 649 passed, 9 failed PRE-ESISTENTI, 1 skipped
                                                     # 9 = 6 FileNotFoundError regions_data.json + 1 api_usage.json + 2 AssertionError (test_bootstrap)
python -m py_compile <tutti i .py sotto scripts\>    # 118/118 OK, 0 errori (118 file, ricorsivo)
python -c "import yaml,glob; [yaml.safe_load(open(f,encoding='utf-8')) for f in glob.glob('.github/workflows/*.yml')]"  # 12 workflow, 12/12 OK
node --test "scripts/tests/**/*.mjs"                 # suite .mjs: 25 file, 17 PASS, 8 EXIT 1 (7 pre-esistenti + contract_dataset_loader.mjs senza dataset baseline)
```

Comandi e conteggi aggiornati sono quelli documentati in `C:\Users\aless\Desktop\AGENTS.md`, sezione "Verifica/qualita'" (il documento di progetto e' il file in `C:\Users\aless\Desktop\`, NON dentro `meteorisk\`).

## Convenzioni del repo

- **Push**: lo fa SEMPRE l'utente manualmente (tramite GitHub Desktop), oppure solo su
  esplicita richiesta dell'utente. Nessun push/commit/clone verso il remote senza
  richiesta esplicita.
- **Staging**: `GITHUB UPLOAD\` contiene SOLO il delta ADD+UPDATE, secondo la nota
  interna `_NOTE_UPLOAD_README.txt` (da leggere prima di operare).
- **Mai in staging**: `data/`, `__pycache__/`, `.pytest_cache/`, `.git/`, cartelle
  `releases\` vecchie.
- **Niente token/PAT** salvati nei file di configurazione o istruzioni.

## File chiave

- `mri-light-1.2.4.24.html` — applicazione (html/css/js unico, nessuna dipendenza runtime)
- `sw.js` — Service Worker (cache applicativa: WebP, indici; mai le richieste Range `.om`)
- `VERSION` — bump di versione e storico note di rilascio
- `.github/workflows/{radar-engine,satellite-engine,update-weather-data,phenomena-verify,deploy-pages,forecast-maps-v2}.yml` — i 6 workflow
- `scripts/radar_engine/` — motore radar DPC (Fase 1 + descrittore di struttura convettiva
  `convective_structure.py`/SOI + stack severo `severe_stack.py`, sperimentali)
- `scripts/satellite_engine.py` + `scripts/satellite_engine_requirements.txt` — download
  dei frame EUMETSAT e ri-codifica WebP
- `scripts/*.py` — pipeline meteo (check, decision, fetch, build, validate, publish)
- `scripts/tests/` — test pytest e suite `.mjs`
- `data/latest/` — dataset derivato (nello snapshot locale solo `.gitkeep`: il dataset
  reale e' generato e committato dai workflow)
- `docs/` — report e documentazione storica

