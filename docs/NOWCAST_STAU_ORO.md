# Stau orografico sperimentale a passi (nowcast_stau.py)

Stato: **SPERIMENTALE, NON VALIDATO — flag OFF in produzione**
(`orographic_stau.enabled: false`). Non riattiva l'enhancement orografico
additivo di Alpert & Shafir (`orographic_enhancement.enabled: false` dal
BUILD=220, `docs/OROGRAFIA_NOWCAST.md`): e' un modulo separato,
`scripts/radar_engine/nowcast_stau.py`, con fisica e flag propri.

## 1. Perche' un modulo nuovo

L'enhancement additivo del novembre 2026 peggiorava l'A/B (CSI 0,4915 contro
0,5198, FAR 0,3614 contro 0,2562 su 42 slot reali; con il DEM 0,02° 0,4787
contro 0,4965 su 4.941 casi) ed era stato spento. Questo modulo prova una
strada diversa:

1. l'**avvezione radar resta la base**: il campo trasportato non viene
   sostituito, solo modulato;
2. crescita/decadimento **moltiplicativi a passi lungo i lead**
   (`F_L = F_{L-1} * exp(inc_L)`), non un fattore unico calcolato alla fine;
3. crescita **sopravvento** proporzionale al **campo locale** (solo dove il
   campo trasportato ha pioggia >= `rain_min_mmh`): l'orografia non genera
   pioggia dove il radar non ne vede;
4. forzante = **vento NWP in quota** (default 850 hPa; 925/700/10 m
   selezionabili) proiettato sul gradiente del DEM: `upslope = u*gx + v*gy`
   [m/s];
5. gate di **quota** (media 3x3 >= 20 m), **umidita'** (RH 850 hPa con
   fallback RH 2 m) e **stabilita' verticale** (proxy T850-T500, fallback
   Lifted Index o CAPE, oppure gate non applicato e dichiarato);
6. **decadimento sottovento moderato** con pavimento; quando i gate non sono
   soddisfatti il termine e' zero;
7. tetti: tasso massimo, fattore massimo per passo, fattore cumulato,
   pavimento e **tetto di massa** (crescita positiva <= `max_mass_growth_frac`
   della massa trasportata del lead).

## 2. Dati disponibili e proxy (misurati sul payload di produzione)

Il payload usato dal motore (`data/latest/meteorisk-points.json`, 306 punti
il 2026-12-30, modello `best_match` + `ecmwf_ifs`) contiene, per
`best_match`: `temperature_2m`, `relativehumidity_2m`, `dew_point_2m`,
`windspeed_10m`/`winddirection_10m`, vento a 100 m, vento a 1000/975/950/925/
900/850/800/700/600/500 hPa, `temperature_850hPa`/`700`/`500`,
`relative_humidity_850hPa`/`700`, `dew_point_850hPa`/`700`, geopotenziali
850/700/500, `cape`, `convective_inhibition`, `lifted_index`, `k_index`,
`total_column_integrated_water_vapour`, `freezing_level_height`,
`visibility`, `cloud_cover`. `ecmwf_ifs` ha solo variabili di superficie.

Cosa usa il modulo (tutto gia' nel repo, nessun download nuovo in
produzione):

| grandezza | fonte | uso |
| :--- | :--- | :--- |
| quota, pendenza | `data/geography/orography_it_0p05.json` (0,02°, 800x650, SRTM, 520.000 celle, uint8 x 20 m LZMA2; loader `orography.py`) | gate di quota + `gx, gy` (Sobel 3x3) |
| vento in quota | `best_match` a 850 hPa (default) o 925/700 hPa (config `wind_level`) | `upslope = u*gx + v*gy` |
| umidita' | `relative_humidity_850hPa` (fallback `relativehumidity_2m`, dichiarato in `inputs.humidity_proxy`) | rampa `rh_min`..`rh_full` |
| stabilita' | `temperature_850hPa - temperature_500hPa` (fallback `lifted_index`, poi `cape`, dichiarato in `inputs.stability_proxy`; se assente gate non applicato e `stability_note`) | rampa `stability_min_k`..`stability_full_k` |
| PWAT, CIN | `total_column_integrated_water_vapour`, `convective_inhibition` | letti e pubblicati come diagnostica (`inputs.pwat_*`, `cin_*`), **non** usati come gate |

L'ambiente e' interpolato con IDW 8 vicini (p=2, cutoff 200 km) sulla griglia
del raster SRI, all'ora del frame piu' recente (indice orario calcolato in
ora locale Europe/Rome CET/CEST da `metadata.time_base`, oppure UTC se la
serie non ha `time_base`) e tenuto costante sull'orizzonte, come
l'enhancement orografico. Se il dataset NWP e' piu' vecchio di
`max_env_age_minutes` (240) o manca qualcosa, `applied: false` con
`null_reason` esplicito. Verifica reale sul payload del 2026-12-30:
`prepare()` applicato in 0,58 s, 306 punti, `hour_index` 15, `age_min` 51,
`humidity_proxy: rh850`, `stability_proxy: t850_minus_t500`, PWAT presente.

## 3. Formula e default (`config.py` -> `orographic_stau`)

```
upslope   = u*gx + v*gy                                  [m/s]
gate_elev = 1 se media3x3(h) >= min_mean_elev_m
gate_rh   = clip((RH - rh_min)/(rh_full - rh_min), 0, 1)
gate_stab = clip((dT - stability_min_k)/(stability_full_k - stability_min_k), 0, 1)
gate      = gate_elev * gate_rh * gate_stab
f_up      = clip((max(upslope,0) - up_min)/(up_ref - up_min), 0, 1)
f_lee     = clip((max(-upslope,0) - down_min)/(down_ref - down_min), 0, 1)
r_up      = growth_rate_per_h * f_up * gate                [1/h]
r_lee     = lee_decay_rate_per_h * f_lee * gate            [1/h]

per ogni lead L (dt = L - lead precedente, 5 min in produzione):
  inc = clip((r_up - r_lee) * dt/60, -cap_d*dt/5, +cap_g*dt/5)
  F_L = clip(F_{L-1} * exp(inc), lee_floor_frac, max_growth_factor)
        solo dove pioggia(L) >= rain_min_mmh (altrove F=1)
  campo(L) = campo_trasportato(L) * F_L  (nel dominio; zero resta zero)
  tetto di massa: crescita positiva totale <= max_mass_growth_frac * massa
```

| parametro | default | nota |
| :--- | ---: | :--- |
| `enabled` / `verify_ab` | `false` / `false` | produzione invariata |
| `wind_level` | `"850"` | `925`, `700`, `10m` selezionabili |
| `min_mean_elev_m` | 20.0 | esclude mare/pianura |
| `rh_min` / `rh_full` | 0.60 / 0.80 | rampa lineare |
| `stability_min_k` / `stability_full_k` | 18 / 26 | dT T850-T500; piu' instabile = piu' favorevole |
| `li_max` / `li_full` | 4.0 / 0.0 | fallback LI |
| `cape_full_jkg` | 200 | fallback CAPE |
| `upslope_min_ms` / `upslope_ref_ms` | 0.02 / 0.10 | dose continua |
| `downslope_min_ms` / `downslope_ref_ms` | 0.02 / 0.10 | lee |
| `growth_rate_per_h` | 0.40 | 1/h a saturazione |
| `lee_decay_rate_per_h` | 0.12 | moderato |
| `max_step_growth_frac` / `max_step_decay_frac` | 0.04 / 0.02 | per 5 min, scalati con dt |
| `max_growth_factor` | 1.5 | tetto cumulato (+50%) |
| `lee_floor_frac` | 0.75 | pavimento sottovento |
| `max_mass_growth_frac` | 0.15 | tetto di massa per lead |
| `rain_min_mmh` | 0.05 | fonte idrica = campo radar |

Tutti i valori sono **scelte ingegneristiche dichiarate**, non una
calibrazione. Il campo non viene esteso fuori dalla maschera/dominio; il primo
lead osservato (+5) non viene toccato (`first_lead_observed`).

## 4. Implementazione e metadati

- `scripts/radar_engine/nowcast_stau.py`: `prepare(rd, config, valid_ms)`,
  `step(field, domain, lead, state, ctx, cfg, skip=False)`, `summarize(...)`;
  funzioni pure `build_context`/`env_at` testabili senza raster.
- `scripts/radar_engine/nowcast_field.py`: `compute(..., stau=None)` (None =
  flag config, True/False = override per test/A-B); hook per lead DOPO
  `hf_restore` e `decay`, PRIMA di `transport_base`/spettrale/ensemble; il
  blocco `orographic_stau` e' nel payload.
- `nowcast.py`/`nowcast.json`: blocco `orographic_stau` con schema
  `meteorisk.nowcast_orographic_stau/1`, `status:
  experimental_not_validated`, `enabled`, `applied`, `null_reason`, `method`,
  `formula`, `params`, `inputs` (proxy, ora NWP, PWAT/CIN), `wind`,
  `upslope_ms`, `gates`, `per_lead` (pixel cresciuti/decaduti/cambiati,
  fattori, delta, massa, tetto di massa), `delta_mean_mm_h`,
  `delta_max_mm_h`, `cells_corrected`, `limits`, `reference`. Con il flag OFF
  il blocco e' `enabled: false, applied: false, null_reason:
  disabled_by_config` e il campo e' identico alla baseline (test dedicato).
- `nowcast_verify.py`: `--stau-ab` o `orographic_stau.verify_ab=true`
  ricalcola la variante `stau` accanto a `no_orog`/`orog` e riassume in
  `stau_orographic_ab` (schema `meteorisk.nowcast_stau_ab/1`); default OFF,
  nessun impatto sul run operativo (vedi `docs/NOWCAST_VERIFICATION.md` §9).
- `null_reason` previsti: `disabled_by_config`, `orography_grid_missing`,
  `env_files_missing`, `env_unreadable`, `env_time_base_missing/invalid`,
  `env_slot_outside_horizon`, `env_stale_<n>min`, `wind_level_unsupported`,
  `wind_fields_missing`, `humidity_fields_missing`, `env_fields_incomplete`,
  `no_land_cells_in_domain`, `prepare_error:*`, `first_lead_observed`,
  `shape_mismatch`, `no_lead_applied`.

## 5. Test sintetici (`scripts/tests/radar_engine/test_nowcast_stau.py`)

17 test, tutti verdi in locale: crescita sopravvento proporzionale al campo
locale; vento parallelo al rilievo (nessun effetto); sottovento (decadimento
moderato con pavimento 0.75); aria secca (gate umidita' disattiva crescita e
decadimento); rampa RH parziale e gate di quota; stabilita' mancante (proxy
dichiarato, gate non applicato), fallback LI/CAPE, stabilita' molto stabile
che azzera la crescita; accumulo passo-passo dipendente dalla storia (reset
del fattore dove non piove; primo lead intatto); tetti per passo, cumulato e
di massa; maschera di dominio preservata e nessuna pioggia creata da campo
zero; campi mancanti con `null_reason`; `env_at` (ora locale, fallback RH 2 m,
campi mancanti); integrazione `nowcast_field.compute` con flag OFF identico
alla baseline e flag ON applicato con primo lead e maschera invariati;
`stau_ab`/`merge_series`. I test esistenti dei moduli toccati restano verdi
(118 passed su `test_nowcast_field`, `test_nowcast_archive_verify`,
`test_nowcast_ledger`, `test_orography`, `test_config_merge`, `test_output`).

## 6. Backtest (protocollo pre-registrato `work_stau_oro/PROTOCOL.md`)

Dati: 60 ancore `work_evostau` (SRI 2 km, 37/37 slot), split congelato 40
selezione / 20 confirm; ambiente NWP Open-Meteo `best_match` storico a **86
punti** (ogni 3° dei 257 di produzione), ora 12:00 UTC, 60/60 giorni (48 da
`historical-forecast-api`, 12 completati da `api.open-meteo.com/v1/forecast`
per il 429 dell'API storica; su un giorno di sovrapposizione i valori sono
identici). Definizione pre-registrata di **caso stau** (solo dati t0 + NWP +
DEM): pioggia >= 0.5 mm/h su quota media >= 300 m con >= 500 px, media di
`upslope850` >= 0.05 m/s e media RH850 >= 0.60 su quei pixel.

- **Selezione** (40 ancore, 33 informative, 2 casi stau: 2026-11-04 e
  2026-11-15): 5 configurazioni pre-dichiarate; scelta `V3_growth060`
  (growth 0.60/h, max_growth 1.6) con ΔCSI5 +0.00164 a +30 e +0.00223 a +60;
  nessuna raggiunge +0.01. Sui 2 casi stau: ΔCSI5@30 +0.00679, @60 -0.00290
  (n=2, non conclusivo). Sign test 12 vittorie/9 sconfitte/7 pari (p 0.664)
  a +30.
- **Confirm** (20 ancore, 14 informative, **0 casi stau**): `V3_growth060`
  ΔCSI5 a +30 **+0.00044** IC90 [-0.00208; +0.00275], a +60 **+0.00099**
  IC90 [-0.00042; +0.00217]; ΔFSS15 a +30 -0.00011, a +60 +0.00088; bias 5
  mm/h a +60 1.0098 contro 0.9469 baseline; sign test 6/5/2 (p 1.0; Bonferroni
  m=5 1.0). Criteri pre-registrati: g1 (ΔCSI5 >= +0.01 con IC90 > 0) **NO**;
  g2 (FSS15 >= -0.01) si'; g3 (bias) si'; g4 (ΔCSI5 sui casi stau) **NO**
  (nessun caso stau in confirm); g5 (controlli non-stau >= -0.01) si';
  g6 (numerosita' >= 5 gg e >= 1 caso stau) **NO**.
- **Verdetto**: **NON VALIDATO / BLOCCATO DA DATI MANCANTI**: il campione
  confirm non contiene casi stau identificabili con la regola pre-registrata
  e, anche su tutta la selezione, il guadagno e' di due ordini di grandezza
  sotto la soglia pre-registrata (+0.0016 contro +0.01 a +30). Effetto medio:
  ~2.100-2.900 pixel cresciuti e ~2.100-2.900 decaduti per giornata, tetto di
  massa mai raggiunto; delta medio sui pixel cambiati 0.03-0.24 mm/h.

Tabelle complete (per lead x soglia, casi stau/controllo, montagna/pianura,
selezione e confirm, baseline/stau/persistenza): `work_stau_oro/results/
tables.md`, `results/summary.json`, `work_stau_oro/REPORT.md`.

## 7. Decisione e limiti

**Non abilitare in produzione**: `orographic_stau.enabled` resta `false`.
Il modulo e' reversibile e pronto per una misura prospettica
(`nowcast_verify --stau-ab`) o per un campione con casi stau veri (vento
850/925 hPa sostenuto contro il rilievo). Limiti dichiarati: NWP `best_match`
storico a 86 punti e una sola ora al giorno (non osservato); griglia 2 km del
backtest con costanti in pixel della produzione; 60 ancore mag-ago-nov 2026,
nessuna climatologia invernale; verita' = mosaico SRI DPC; definizione di
caso stau = proxy (t0 + NWP + DEM), con soli 2 casi in selezione e 0 in
confirm; i tassi/soglie non sono calibrati. L'enhancement orografico
additivo (`orographic_enhancement`) resta spento e separato.
