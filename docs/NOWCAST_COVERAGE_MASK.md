# Maschera di copertura del nowcast (`nowcast_coverage_mask.png`)

Release **1.3.0.95** (BUILD 236). Chiude il puntatore rotto della 1.3.0.94:
il payload portava `domain_mask = "latest_sri_valid_mask"` (una **stringa**) e
su `main` non esisteva alcun file della maschera (`*valid_mask*`: **0** voci).
La 1.3.0.94 usava la maschera **geometrica statica** dei 26 siti DPC come
supplente: un sito spento restava dentro il cerchio, quindi il tratteggio non
sapeva del buco. Caso misurato: **LAURO spento -> SRI valido 9,8% del disco**.

## 1. Cosa pubblica il motore

La `valid_mask` del frame SRI piu' recente era **gia' calcolata in memoria**.
Ora viene riproiettata **una volta** (`reproject_to_grid`, nearest) sulla
stessa griglia EPSG:3857 dei WebP del nowcast (`_output_grid`, 1500 m) e
scritta come:

| campo | valore |
| :--- | :--- |
| file | `data/radar/nowcast_coverage_mask.png` |
| encoding | PNG **1-bit** (`1bit_png`) |
| polarita' | **bianco = coperto** (`white=covered`) |
| griglia | 1183 x 1272 px, `EPSG:3857`, bounds del payload `grid` |
| dimensione misurata | **5.206 B** (slot 2026-12-03T11:00Z con LAURO spento), **5.789 B** (slot 2026-12-04T20:10Z con LAURO acceso) |
| soglia | 100 KB (`COVERAGE_MASK_MAX_BYTES`); oltre, riduzione 1/2 o 1/4 con `scale` dichiarato |

Il payload dichiara l'asset in `domain_mask`:

```json
"domain_mask": {
  "available": true,
  "source": "latest_sri_valid_mask",
  "file": "nowcast_coverage_mask.png",
  "encoding": "1bit_png",
  "polarity": "white=covered",
  "width": 1183,
  "height": 1272,
  "grid_width": 1183,
  "grid_height": 1272,
  "scale": 1,
  "crs": "EPSG:3857",
  "bounds": [504349.918, 4173378.794, 2278637.352, 6081022.777],
  "slot": "2026-12-04T20:10:00Z",
  "valid_fraction": 0.509661,
  "valid_pixels": 766926,
  "total_pixels": 1504776,
  "png_valid_fraction": 0.509661,
  "bytes": 5789,
  "max_bytes": 102400,
  "over_budget": false,
  "null_reason": null
}
```

Se il raster non c'e' (SRI non disponibile, griglia assente, scrittura
fallita): `domain_mask.available = false` e `null_reason` dichiara il motivo
(`sri_unavailable`, `domain_mask_unavailable`, `domain_mask_write_failed:...`).
La maschera non viene mai inventata.

Il ramo **"nessuna pioggia"** scrive la maschera lo stesso: la copertura del
radar non dipende dal fatto che piova.

## 2. Come la usa il client

Precedenza:

1. `domain_mask` **oggetto** con `available:true` e un file -> si carica il PNG
   con `fetch(..., {cache:'no-store'})` (il Service Worker usa
   stale-while-revalidate su `data/radar/**`), si ricostruisce l'alpha dal
   1-bit (255 dove il pixel e' bianco) e si usa come maschera dei fori
   (`destination-out`) del tratteggio;
2. **fallback** se il payload e' vecchio (stringa), l'asset manca o il
   caricamento/decodifica fallisce -> **26 cerchi geometrici** della 1.3.0.94
   (C-band 150 km, X-band 80 km). La maschera statica **non e' stata rimossa**.

Il tratteggio vive nel pane `nowcastCoveragePane` z **405**, sotto nuvole
(406), pioggia (407) e probabilita' (408): la pioggia non viene mai
attraversata. Il titolo della legenda dichiara la modalita' attiva (maschera
del dato con file/slot/copertura, oppure fallback geometrico).

## 3. Misure sui raster reali

| raster | slot | `valid_fraction` griglia | PNG | LAURO coperto |
| :--- | :--- | ---: | ---: | :---: |
| `work_sites/sri_20261203_1200.tif` | 2026-12-03T11:00Z | 0,460574 | 5.206 B | **no** (9,75% del disco sul raster, 9,96% sulla griglia nowcast) |
| `work_sites/sri_latest.tif` | 2026-12-04T20:10Z | 0,509661 | 5.789 B | si' (100% del disco) |

`valid_fraction` e' la frazione di pixel **della griglia di output** coperti
dalla `valid_mask`: il denominatore e' la griglia del nowcast, non il disco
di un singolo sito.

**Replay reale 2026-12-03T11:00Z** (`nf.run`, stessi 6 frame SRI DPC, stesso
entry point del workflow; ensemble probabilistico disattivato perche' non
tocca ne' la maschera ne' il campo deterministico, v. limiti):

- PNG: **1.183 x 1.272**, **5.206 B**, `scale 1`, `valid_fraction 0,460574`;
- contratto sul tratteggio, **tutta la griglia** (1.504.776 px): **0** pixel di
  tratteggio sui **693.060** pixel coperti; tratteggio presente sul **49,97%**
  degli **811.716** pixel scoperti (densita' del pattern a 45 gradi);
- disco di LAURO (150 km, 49.551 px sulla griglia): **9,96% coperto**,
  **50,01%** dei pixel scoperti tratteggiati; il centro di LAURO e' scoperto e
  tratteggiato;
- pixel diff with/without (patch 41x41): LAURO **500/1.681 (29,7%)**,
  fuori copertura **1.008/1.681 (60,0%)**, dentro copertura asciutto **0**,
  pioggia (alpha 255) **0**.

## 4. Limiti dichiarati

- La maschera e' la **valid_mask dell'ultimo frame SRI**, non lo stato
  dichiarato dei siti: dice dove il prodotto ha un dato, non "questo sito e'
  acceso". Un sito acceso ma senza eco resta coperto (corretto: il dato
  esiste ed e' zero).
- La maschera e' per-slot e viene riscritta a ogni run: non e' una climatologia.
- Il PNG e' alla risoluzione della griglia (1500 m). Una riduzione 1/2 o 1/4
  e' prevista solo oltre i 100 KB e verrebbe dichiarata in `scale`; sui due
  slot misurati non serve.
- Il fallback geometrico resta un **supplente dichiarato**, non una seconda
  verita': serve solo a non lasciare la mappa senza tratteggio se l'asset non
  arriva.
- Il replay di verifica ha l'**ensemble probabilistico disattivato**: 20
  membri x 18 lead non toccano la maschera (calcolata prima) ne' il campo
  deterministico mostrato a +15. La vista probabilita' non fa parte di questa
  verifica e nel replay e' dichiarata `disabled_by_config`; in produzione
  l'ensemble resta attivo.
