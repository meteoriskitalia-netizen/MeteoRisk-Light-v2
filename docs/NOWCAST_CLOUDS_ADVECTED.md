# Nuvole IR advette nel nowcast (2026-11-27)

## Stato 2026-12-19 — RIATTIVATO (per-lead di nuovo attivo)

Il 2026-11-30 il commit `c95e638a` aveva spento il percorso per-lead (`single:true`,
`images_by_lead:{}`): una sola immagine ferma per slot, con GeoColour di giorno
e IR di notte. Il layer risultava un fondo immobile. Dal 2026-12-19:

- **`nowcast_clouds.day_mode: "ir"`** (default in `config.py`): il layer si
  chiama «Nuvole IR» e usa **DPC IR_108 sia di giorno sia di notte**. La
  GeoColour RGB resta solo come modalita' legacy opt-in
  (`day_mode: "geocolour"`, immagine singola) e **non** e' fallback automatico
  se IR manca: in quel caso `clouds.available:false` con
  `ir108_unavailable_30min`, il nowcast pioggia resta.
- **`nowcast_clouds.per_lead: true`** (default): `build()` restituisce
  `temp`/`valid` con `single:false`; `write_products` scrive i **18**
  `nowcast_clouds_leadNNN.webp` (lead 5..90) + `nowcast_clouds.webp` base,
  popola `images_by_lead` e dichiara `single:false` e
  `source:"DPC_IR_108"`. `per_lead:false` ripristina la singola immagine
  legacy.
- **Gate nuvole nella scala continua**: disponibile se esiste almeno un
  pixel valido sotto il taglio suolo `+3 °C` (non piu' il gate a `-20 °C`
  delle classi, che nascondeva le nuvole medie/basse diurne).
- **Advezione**: stessa `coarse_advect` sul campo °C continuo con un vettore
  globale rigido. La sorgente del vettore, in ordine: vento di guida NWP
  850/700 hPa (`meteorisk-points.json`), poi `phase_vector` IR se disponibile
  (oggi `history_enabled:false`), poi la mediana del moto pioggia
  (`global_cloud_motion`). Il vettore e il timestamp slot sono nel payload
  (`clouds.advection.*`).
- **Client**: gia' cablato (`nowcastCloudsName` usa `images_by_lead[lead]`,
  `nowcastCloudsSetLead` e' chiamata in `nowcastApplyFrame`; title/legenda
  dicono gia' «DPC IR_108 10.8 um 1 km ... ai lead TRASLATE col moto del
  nowcast»). **Nessuna modifica HTML** in questa release engine-only: il
  preload delle nuvole non e' stato aggiunto (caricate on-demand al cambio
  lead).
- **Limiti dichiarati**: advezione rigida (un solo vettore globale, non un
  campo per pixel); e' un'estrapolazione dichiarata, non previsione fisica
  della nuvola; nel ramo "nessuna pioggia nell'ultimo frame" non c'e' moto
  del nowcast e resta la sola immagine base (`single:true`); se IR manca le
  nuvole sono null con motivo.
- **Advezione sulla griglia di output** (1500 m, 1183x1272): il campo °C
  viene riproiettato UNA volta e advetto li' (un warp bilineare per lead,
  non 171 passi); il vettore vento di guida e' in pixel della griglia di
  output (`clouds.advection.vector_frame = "output_grid"`,
  `output_resolution_m = 1500`); i fallback (phase correlation / moto
  pioggia) sono convertiti da pixel sorgente a pixel output.
- **Quantizzazione WebP dichiarata** (`clouds.webp`): lossless,
  `downsample: 4` (295x318, ~6 km/px), `alpha_step: 112` (alpha 0/112/224),
  `tone_levels: 1` (bianco); la temperatura continua e' a monte (non nel
  file). Prima della quantizzazione (scala completa 243 alpha x 52 toni,
  ds2 591x636) il per-lead reale del 2026-12-19T10:30Z produceva 1,6 MB in
  19 file e ~137 s di parete sotto carico; dopo: **111.304 B** totali
  (base 6.336 + 18 lead 104.968, 5,8 kB/file) e **18,5 s CPU** (misura
  `process_time` sul campo reale: prep 1,1 s, adv 6,2 s, rgba 5,8 s,
  quant 1,5 s, write 1,6 s, base 0,8 s, wind 0,7 s, feather 0,7 s).
  Il budget indicato (~100 kB/slot, 20 s) e' rispettato (111 kB, 18,5 s CPU;
  il tempo di parete sul runner va confermato dal run reale).

## Stato precedente (difetto)

`clouds.image` era **una sola WebP per slot** e
`nowcastCloudsRefresh()` non conosceva il lead: scorrendo i 18 frame la
nuvola restava **ferma**. Sembrava uno sfondo immobile, che suggerisce una
nuvola ferma — falso.

## Opzione scelta: A — advezione dichiarata

**Metodo**: la temperatura IR (°C) viene traslata con lo **stesso campo di
moto** del nowcast (`u,v` dopo regolarizzazione e speed factor), con la
stessa media a blocchi a 3 km usata per la pioggia (`coarse_advect`, senza
mass-cap e senza clip a zero: la temperatura e' negativa).

Per ogni lead viene ricostruita la RGBA con `rgba_from_temp` (bilineare,
smoothstep 2 °C, blur 0,7 px, downsample 2) e scritta una WebP.

Il payload lo dichiara:

```json
"clouds": {
  "method": "advected",
  "role": "context",
  "not_a_rain_forecast": true,
  "advection": {
    "transport": "coarse_warp_temperature",
    "speed_factor": 0.8,
    "lead_min": [5, 10, ..., 90],
    "note": "Nuvole traslate col moto del nowcast: contesto estrapolato, non previsione di pioggia ne' della nuvola."
  },
  "image": "nowcast_clouds.webp",
  "images_by_lead": {"5": "nowcast_clouds_lead005.webp", ...}
}
```

L'etichetta nel client dice **«contesto IR estrapolato col moto del
nowcast, non previsione di pioggia né della nuvola»**.

## Perche' A e non B

B (nuvole solo al primo frame) e' la piu' onesta, ma lascia il player senza
contesto dopo il primo frame. A e' un'estrapolazione dichiarata, coerente
con la pioggia che e' anch'essa un'estrapolazione. **Un fondo immobile e'
peggio di un'estrapolazione dichiarata**, perche' suggerisce che la nuvola
sia ferma.

## Costo misurato

Slot `2026-11-27T19:20Z`, 18 lead:

| voce | byte |
| :--- | ---: |
| 18 WebP nuvole per lead | **85.116** (4,5-4,9 KB ciascuna) |
| `nowcast_clouds.webp` (fallback/primo) | 15.482 |
| **totale nuvole** | **100.598** |
| pioggia 18 frame | 553.892 |
| **totale output nowcast** | **654.490** |

Le nuvole advette costano **~100 kB**, non ~290 kB: la temperatura
advetta produce campi piu' semplici del frame classificato originale.
Accettabile; non serve la variante a 6 immagini.

## Verifica del movimento

Centroide dell'alpha delle nuvole (soglia 16/255), griglia 3 km:

| lead | centroide px | spostamento | area px |
| ---: | :--- | ---: | ---: |
| +5 | (459,1; 399,3) | 0 | 7.111 |
| +30 | (456,1; 393,2) | **20,4 km** | 6.540 |
| +60 | (452,4; 384,9) | **47,5 km** | 5.790 |
| +90 | (446,8; 375,9) | **79,3 km** | 4.972 |

Non e' uno sfondo fermo: a +90 la nuvola si e' spostata di ~79 km e l'area
si e' ridotta del 30% uscendo dal dominio/riscaldandosi.

Immagini:

- `docs/evidence/nowcast_clouds_advected_20261127/clouds_advected_5_30_60_90.png` (37.459 B)
- `.../rain_clouds_advected_030.png` (91.192 B)
- `.../rain_clouds_advected_060.png` (90.497 B)
- `.../advected_report.json`

## Client

- `nowcastApplyFrame()` chiama `nowcastCloudsSetLead(lead)`.
- `nowcastCloudsName(cl, lead)` sceglie `images_by_lead[lead]`, fallback
  `cl.image`.
- `nowcastCloudsAdd` e `nowcastCloudsRefresh` usano il lead corrente.
- Il toggle resta separato da Intensita'/Probabilita'; le nuvole non
  accendono la pioggia.

## Test

- `test_nowcast_field::test_clouds_payload_and_image`: `method=advected`,
  `single:false`, 18 `images_by_lead`, 18 file >0 byte con **hash distinti**,
  direzione del centroide coerente col vettore globale (`cos > 0.8`);
  `test_clouds_missing_ir_unavailable_while_nowcast_runs` (IR mancante:
  nuvole null con motivo, nowcast OK, 7 tentativi slot);
  `test_clouds_ir_used_by_day_and_night_no_geocolour` (giorno e notte IR,
  GeoColour mai chiamata col default); `test_clouds_geocolour_is_opt_in_legacy_single`.
  `test_nowcast_clouds::test_continuous_mode_shows_warm_clouds_below_warm_cut`.
- `test_cloud_toggle_is_separate`: la vista segue il lead e il testo dice
  «estrapolato col moto del nowcast».
- `radar_engine`: **1011 passed**.

## Limiti

- E' un'estrapolazione: la nuvola non si muove necessariamente come la
  pioggia. La dichiarazione e' nel payload e nella legenda.
- L'advezione non crea nuova convezione: una nube che non c'e' nell'ultimo
  IR non compare.
- La temperatura advetta fuori dominio e' esclusa; l'area puo' ridursi
  (misurato -30% a +90) e il campo non viene re-inflazza.
