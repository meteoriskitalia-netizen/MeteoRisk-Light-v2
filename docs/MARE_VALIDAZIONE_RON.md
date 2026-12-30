# Validazione Hs modello vs boe ISPRA RON - check pilota (C4, 2026-12-30)

Stato: **check pilota eseguito** su 4 boe RON x 2 mesi (2023-01, 2023-10),
7/8 confronti riusciti (Monopoli 2023-01: CSV non trovato, HTTP 404).
Non e' una validazione operativa del forecast in tempo reale: dato storico
Open-Meteo (`best_match`) contro osservazioni RON; commit di codice e dati in
`work_mare_c4/REPORT.md`.

## 1. Fonte osservativa accessibile (MISURATO il 2026-12-30)

**ISPRA - Rete Ondametrica Nazionale (RON), Linked Open Data**

- Pagina dataset: `https://dati.isprambiente.it/dataset/ron/` -> HTTP 200,
  52.602 B; licenza dichiarata: **Creative Commons Attribution 4.0
  International (CC BY 4.0)** (testo nella pagina).
- Endpoint SPARQL: `https://dati.isprambiente.it/sparql` -> HTTP 200
  (`Accept: application/sparql-results+json`). Query di esempio del dataset
  (parametro `Wave`, filtro per stazione e mese) restituisce l'URL del file.
- **16 stazioni** con coordinate `wgs84_pos:lat/long` (istantanea in
  `work_mare_c4/evidence/ron_stations.json`): Alghero, Ancona, Cagliari,
  Catania, Cetraro, Civitavecchia, Crotone, La Spezia, Mazara del Vallo,
  Monopoli, Ortona, Palermo, Ponza, Ragusa, Siniscola, Venezia.
- **314 mesi** con dati Wave, dal **1989-07** al **2023-10** (ultimo mese
  pubblicato nel LOD alla misura; nessun dato 2024-2026 nel LOD).
- File mensile CSV: `https://rep.isprambiente.it/file/ron/<slug>_wave_<YYYYMM>.csv`
  (es. `monopoli_wave_201401.csv`, HTTP 200, 56.766 B; La Spezia e Mazara del
  Vallo usano lo slug con `-`). Colonne: `UTC;Hm0;Dir;Tm;Tp` con passo 30 min
  (Hm0 = altezza significativa Hs in metri). Misurato: 1.391-1.488 righe/mese
  per le 4 stazioni del pilota.
- **Limite trovato**: Monopoli 2023-01 ha l'URL nel LOD
  (`https://rep.isprambiente.it/file/ron/monopoli_wave_202301.csv`) ma il file
  risponde **HTTP 404**: il pilota lo registra come errore, non lo nasconde.

## 2. Modello di confronto

- Modello: **Open-Meteo Marine API** (`https://marine-api.open-meteo.com/v1/marine`,
  CC BY 4.0), `models=best_match`, `hourly=wave_height`,
  `start_date`/`end_date` = mese, `timezone=UTC`, `cell_selection=sea`,
  coordinate della boa. La risposta restituisce la cella usata (es. La Spezia
  43.929/9.828 -> cella 43.91667/9.8333435).
- Osservazioni: RON a 30 min; per ogni ora UTC si usa la **media di HH:00 e
  HH:30** non nulle (se una manca si usa l'altra; nessun nullo diventa zero).
- Coppie ora per ora sui timestamp comuni non nulli; metriche: n, bias
  (modello - boa), MAE, RMSE, Pearson r, medie e massimi.
- Script riproducibile: `scripts/marine/validate_ron.py` (stdlib, nessuna
  dipendenza); test unitari `scripts/tests/test_marine_ron_validation.py`.

Comando (rete):
```
python scripts/marine/validate_ron.py \
  --stations "La Spezia,Monopoli,Ponza,Alghero" \
  --months 2023-01,2023-10 --out docs/MARE_VALIDAZIONE_RON.json
```

## 3. Risultati misurati (2026-12-30)

Dati completi in `docs/MARE_VALIDAZIONE_RON.json`; evidenza pilota in
`work_mare_c4/evidence/pilot_ron_results.json`.

| Boa | Mese | n | bias (m) | MAE (m) | RMSE (m) | r | media boa (m) | media modello (m) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| La Spezia | 2023-01 | 744 | -0.097 | 0.183 | 0.252 | 0.961 | 1.141 | 1.044 |
| Monopoli | 2023-01 | - | - | - | - | - | - | **errore: CSV 404** |
| Ponza | 2023-01 | 744 | -0.063 | 0.177 | 0.267 | 0.963 | 1.288 | 1.225 |
| Alghero | 2023-01 | 744 | -0.179 | 0.271 | 0.397 | 0.962 | 2.135 | 1.956 |
| La Spezia | 2023-10 | 743 | -0.164 | 0.228 | 0.392 | 0.950 | 1.217 | 1.053 |
| Monopoli | 2023-10 | 741 | -0.065 | 0.133 | 0.165 | 0.927 | 0.584 | 0.519 |
| Ponza | 2023-10 | 738 | -0.097 | 0.148 | 0.207 | 0.968 | 0.930 | 0.833 |
| Alghero | 2023-10 | 743 | -0.178 | 0.200 | 0.280 | 0.985 | 1.198 | 1.020 |

Lettura onesta: in questo campione (4 boe, 2 mesi, 5.197 coppie orarie valide) il
modello storico `best_match` e' correlato con le boe (r 0.927-0.985) e tende
a **sottostimare** Hs (bias da -0.063 a -0.179 m; MAE 0.13-0.27 m; RMSE
0.165-0.397 m). Non e' generalizzabile all'Italia ne' ai run operativi: due
mesi, quattro punti, un solo modello storico, nessuna stratificazione per
Hs/lead.

## 4. Altre fonti verificate (blocchi e stato)

Evidenza: `work_mare_c4/evidence/boe_sources.json`.

| Fonte | Misura 2026-12-30 | Esito |
| :--- | :--- | :--- |
| ISPRA RON LOD / CSV | HTTP 200, 16 stazioni, 1989-07..2023-10; 1 CSV del pilota 404 | **usata per il pilota**; dato non aggiornato al 2026 |
| EMODnet Physics ERDDAP | 2 tentativi iniziali TLS timeout (25 s); poi `search/index.json` HTTP 200 (query `wave` 21.597 B; `La Spezia` 200, `ISPRA`/`Ponza`/`Monopoli` timeout) | raggiungibile a intermittenza; nessuna boa italiana ondametrica individuata con query rapide -> non integrato |
| Copernicus Marine in situ MED (`INSITU_MED_PHYBGCWAV_DISCRETE_MYNRT_013_035`) | STAC product HTTP 200; asset `platforms.json.gz` 200 (10.928 B); `timeChunked`/`geoChunked`/`platformChunked` **403 AccessDenied**; `native` **404 NoSuchKey** | metadati pubblici, dati non scaricabili senza account/percorso diverso -> non integrato |
| ARPAE boa Calipso | pagina HTTP 200 (21.308 B), nessun endpoint JSON/CSV pubblico individuato nel HTML | solo pagina informativa -> non integrato |
| OMIRL ARPAL | `https://omirl.regione.liguria.it/Omirl/rest/stations` HTTP 404 | endpoint REST non pubblico/inesistente -> non integrato |
| mareografico.it | HTTP 200 (10.355 B), nessuna API JSON documentata nel HTML | solo portale -> non integrato |

## 5. Proposta operativa (non implementata)

1. Ripetere il pilot su piu' mesi/stazioni quando servono numeri di validazione
   (lo script accetta liste arbitrarie; ogni stazione-mese costa 1 CSV + 1
   chiamata Open-Meteo).
2. Per il forecast operativo (lead 0-72 h) usare l'archivio giornaliero
   `data/latest/mare_storico/` (C4) oppure snapshot `marine.json` archiviati,
   non l'API storica di Open-Meteo.
3. Per dati RON 2021+ in tempo reale servirebbe un accesso al portale
   mareografico/WHOW (non trovato un endpoint pubblico JSON); in alternativa
   EMODnet/Copernicus con account.
