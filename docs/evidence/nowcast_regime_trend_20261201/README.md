# Trend per regime — evidenze (2026-12-01)

Script: `scripts/validation/nowcast_regime_trend.py`.
Dati: `nowcast_regime_trend.json` (7 ancore, 375 righe regione×ancora),
`regime_trend_part1.json` e `regime_trend_part2.json` (shard grezzi).

## Metodo (dichiarato prima del run)

- 37 frame SRI (3 h a 5 min) + 19 frame futuri (fino a +60 min) per ancora.
- Regioni = componenti connesse del campo >= 0,5 mm/h sull'ultimo frame,
  area >= 2 px. Classificazione dal massimo sulla storia allineata:
  convettivo >= 12 mm/h, stratiforme 0,5-12 mm/h.
- Allineamento: **una sola interpolazione per frame** con lo spostamento
  cumulativo `-u*steps`. Il vecchio `semi_lagrangian` riscrive il frame
  `steps` volte (fino a 36): la diffusione bilineare allarga la maschera
  >= 0,5 all'indietro e fabbrica un trend d'area negativo. Misura sul
  2026-11-26: 164 regioni stratiformi con le riscritture, 140 con una sola
  interpolazione (area >= 2), 14 convettive contro 38. Il conteggio 55/498
  del contesto usa le riscritture: **non e' riprodotto per costruzione**.
- Trend: fit di log(area) e log(intensita') sui soli frame in cui la regione
  esiste, finestra 180 min (stratiforme) / 90 min (convettivo), minimo
  5 frame. Analisi: area >= 20 px (45 km2).
- Futuro: la maschera della regione viene spostata AVANTI con lo stesso
  moto per pixel della storia e si legge il campo osservato grezzo.
- Modelli: lineare su log; logistico `K/(1+exp(-r(t-t0)))` con K sopra il
  massimo osservato. Confronto su Spearman (primario) e Pearson.

## Numerosità

7 ancore. Regioni area >= 2 px: **215 convettive, 501 stratiformi**.
Analizzate (area >= 20 px, >= 5 frame): **168 convettive, 207 stratiformi**.

| ancora | conv | strat | analizzate conv | analizzate strat |
| :--- | ---: | ---: | ---: | ---: |
| 2026-11-26T13:25Z | 38 | 140 | 30 | 57 |
| 2026-11-01T16:00Z | 64 | 84 | 54 | 40 |
| 2026-10-20T16:00Z | 39 | 64 | 28 | 23 |
| 2026-09-10T12:00Z | 40 | 84 | 27 | 35 |
| 2026-11-09T16:00Z | 9 | 79 | 8 | 33 |
| 2026-05-29T12:00Z | 23 | 40 | 20 | 16 |
| 2026-08-29T16:00Z | 2 | 10 | 1 | 3 |

## Esito

Stratiforme (3 h), 207 regioni:
- area lineare: ρ +30 **-0.205**, +60 **-0.335** (media -0.270);
- area logistico: ρ +30 **-0.148**, +60 **-0.060** (media -0.104);
- il logistico batte il lineare di **+0.166** (sopra 0.05), ma resta
  sotto 0 e lontano da +0.3. **Il trend non e' utilizzabile in nessuna
  delle due forme**; il lineare e' anti-predittivo (chi e' cresciuto
  nelle 3 h precedenti tende a calare).
- La negatività e' consistente: 6 ancore su 6 con ρ+60 negativo
  (-0.181, -0.402, -0.602, -0.209, -0.502, -0.612); la settima ha 3
  regioni e non e' calcolabile. Con area >= 50 px il ρ lineare a +60
  peggiora a -0.453.

Convettivo (90 min), 168 regioni:
- area lineare: ρ +30 +0.038, +60 -0.052 (media -0.007);
- area logistico: -0.047 / -0.021 (media -0.034, delta -0.027);
- nessun segnale utilizzabile; il logistico non batte il lineare.

Sensibilità sul campione a riscritture (11-26, 164 stratiformi):
ρ lineare 0.020 / -0.209, logistico 0.231 / -0.091: anche qui il criterio
0.3 non e' raggiunto (il logistico a +30 arriva a 0.231).

## Limiti

- 7 giornate, nessuna climatologia; i casi della stessa giornata non sono
  indipendenti (30-60 min di distanza). La consistenza per ancora e' il
  controllo principale, non un IC.
- La verità e' SRI DPC; il moto e' quello stimato sulla finestra, non una
  verità di moto.
- Le regioni sono definite sull'ultimo frame e la loro area nella storia e'
  letta nella maschera fissa: split/merge non sono tracciati come oggetti.
- Il fit logistico ha `t0` libero e `K` stimato: non e' una curva ancorata
  al valore corrente, quindi il confronto e' una sensitivity, non una
  calibrazione.
- L'analisi ha portato alla decisione del 2026-12-01: `nowcast_trend`
  **SPENTO in produzione** (`enabled: false`,
  `disabled_reason: "trend_not_predictive_measured"`), area e intensita',
  tutti i regimi. Il modulo resta come riferimento storico e non viene
  applicato; per riaccenderlo serve una nuova misura > +0,3 con una sola
  interpolazione per frame.
