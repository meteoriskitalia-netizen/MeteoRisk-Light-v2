# Release 1.3.1.8 (BUILD 246) â€” Confini regionali spenti sotto le zone DPC

Misura locale del 2026-12-12. File attivo: `mri-light-1.3.1.8.html`
(4.678.887 byte, 0 CR, nessun BOM, sha256
`120d11549a44d8393641a09df6d9314c78cc983063be021b48c6dd1d8d3b747e`).

## Il difetto

Con le 187 zone DPC attive il riempimento delle zone era a `fillOpacity: 0.55`.
Sotto le zone restavano visibili:

- i confini delle **20 regioni**, disegnati DENTRO le tile OSM della basemap
  (linee amministrative della cartografia, non un layer dell'app);
- i confini delle **107 province** della basemap OSM;
- le etichette e le strade della basemap.

L'utente li vedeva come Â«regioni sfocateÂ» sotto il colore delle zone. La
1.3.1.1 aveva spento solo i 107 bordi vettoriali delle province
(`borderOverlayLayer` -> `weight: 0, opacity: 0`), non la basemap.

## La diagnosi (misurata, non ipotizzata)

**Non esiste un layer vettoriale `regions`/`admin1`.** Inventario del DOM
live 1.3.1.7 con le zone attive (zoom 6, `probe_regions_initial.json`):

| Pane | Path | Cosa sono |
| :--- | ---: | :--- |
| `leaflet-tile-pane` | 107 | riempimento delle province (`provinceGeoJsonLayer`) |
| `leaflet-borderOverlay-pane` | 107 | bordi provincia (`borderOverlayLayer`), `stroke-width: 0` |
| `leaflet-dpcZone-pane` | 187 | zone DPC (`path.dpc-zone`) |
| `leaflet-forecastGeography-pane` | 3636 | Natural Earth, pane `display: none` |
| `leaflet-marker-pane` | 72 | badge (non toccati) |

Nessun pane contiene 20 path. Il grep completo Ã¨ in `admin_layers_grep.txt`:
`L.geoJSON` crea solo HRD, province (2 layer), Natural Earth (confini/coste) e
le zone DPC. I comuni esistono solo come lookup
`LOCAL_COMUNE_TO_SIGLA`, non come poligoni.

**La prova A/B**: con le zone attive e il fill delle province portato a 0
(`ab_2_zones_on_prov_fill_off.png`) le linee viola restano; togliendo la
basemap (`ab_5_no_basemap_zones.png`) spariscono. Quindi le regioni sono
nella basemap OSM (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`), non in
un layer dell'app.

## Il fix

In `client/dpc_zones_module.js` (e nel blocco inline identico dentro l'html),
`styleZone` passa da:

```js
fillOpacity: agg ? 0.55 : 0.10
```

a:

```js
fillOpacity: 1
```

Il riempimento delle zone diventa opaco: la basemap non passa piÃ¹
attraverso le zone, quindi i confini regionali, quelli provinciali e le
etichette sottostanti non sono piÃ¹ visibili. Restano i confini delle zone
(`weight: 0.6`) e i colori esatti della legenda.

**Gate/fallback**: lo stile opaco Ã¨ applicato solo quando `DPCZ` Ã¨ attivo
(lo stesso `DPCZ.isActive()` usato da `_zoneBordersOff` in
`restyleBorderOverlay`). Se il dato zone manca, il modulo esce prima di
creare il layer (`W.__dpcZoneStatus = { ready: false, ... }; return;`), la
basemap resta quella di sempre e regioni e province tornano. Nessun nuovo
layer, nessuna nuova sorgente di rete, nessun cambio alla basemap.

## Verifica

| Test | Criterio | Misura |
| :--- | :--- | :--- |
| Zone attive | 0 bordi regionali visibili | 187/187 zone con `fill-opacity=1`; il campione pixel sulla linea OSM Ã¨ costante (sotto) |
| Zone attive | 0 bordi provinciali | `borderOverlayLayer`: 107/107 path con `stroke-width=0` |
| Fallback | regioni e province tornano | zone assenti: 0 path zona, 107/107 bordi provincia visibili (1 a 3 px, 106 a 1.2), fill province 0.55, basemap on |
| Screenshot | prima/dopo con crop sul bordo | `before_after_border_crop.png` (crop 180x140 px Toscana/Umbria, 3x) |
| Pixel | la linea regionale non cambia colore | `pixel_line_test.json` |

### Campione pixel (y=489, x=468..496)

- **Prima (1.3.1.7, fill 0.55)**: R 84..120, G 160..219, B 98..138. Il colore
  cambia lungo la linea amministrativa OSM.
- **Dopo (1.3.1.8, fill 1.0)**: tutti i 29 pixel sono `34,197,94` (0
  variazione). La linea regionale non c'Ã¨ piÃ¹.

### Fallback (misurato)

`fallback_test.json`:

- zone attive: `isActive=true`, 187 path zona, 107 bordi provincia con
  `stroke-width=0`;
- zone assenti (`DPCZ.isActive=false`, layer rimosso): `isActive=false`, 0
  path zona, 107 bordi provincia visibili (`3`: 1, `1.2`: 106), fill
  province 0.55, basemap presente;
- ripristino: di nuovo 187 zone e 107 bordi a 0.

Screenshot: `fallback_1_zones_missing.png`.

## Costo dichiarato

Il fill opaco nasconde anche etichette e strade della basemap **dentro i
poligoni delle zone**. Ãˆ il prezzo per spegnere confini regionali che sono
raster dentro le tile OSM: non esistendo un layer vettoriale delle regioni,
non c'Ã¨ un interruttore selettivo per le sole linee. Fuori dalle zone la
basemap resta invariata (Corsica, Croazia, Francia, mare). Non Ã¨ stata
aggiunta nessuna basemap alternativa (niente Esri/CARTO o altre sorgenti):
sarebbe una nuova dipendenza di rete e una scelta di licenza non richiesta.

## Non toccati

- badge, tooltip, pannello zona, 306 punti, 187 zone DPC;
- nowcast, mappe previsionali, radar, satellite;
- `borderOverlayLayer` e il gate `_zoneBordersOff` (la 1.3.1.1 resta
  invariata);
- dati e geometrie (`data/geography/dpc_zones.*`, `province_italiane.geojson`).

## File cambiati

- `mri-light-1.3.1.8.html` (nuovo; rimosso `mri-light-1.3.1.7.html`);
- `VERSION` (BUILD=246, DATE=2026-12-12, APP_FILE=mri-light-1.3.1.8.html);
- `sw.js` (`CACHE_NAME = 'mri-1.3.1.8'`);
- `client/dpc_zones_module.js` (`styleZone`: `fillOpacity: 1` + commento);
- `scripts/tests/test_dpc_zones_opaque.mjs` (nuovo test di regressione).

## Riproduzione

```powershell
# modulo inline == sorgente client
# (estrazione function styleZone .. function riskLine, confronto byte)
# test di regressione
node scripts/tests/test_dpc_zones_opaque.mjs
# sintassi di TUTTI i blocchi <script> inline
python -m pytest scripts/tests/test_html_js_syntax.py -q --capture=sys
```

Evidenze locali: `work_1318/evidence/` (screenshot completi, crop, JSON dei
test, grep dei layer).

