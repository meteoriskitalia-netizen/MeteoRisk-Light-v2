# Trend per regime — nowcast

Allineamento: **una sola interpolazione per frame** con lo spostamento cumulativo `-u*steps` (non `steps` riscritture bilineari). Futuro: la maschera della regione viene spostata avanti con lo stesso moto per pixel e si legge il campo osservato grezzo.

Ancore: **7**. Regioni (area >= 2 px): **215 convettive, 501 stratiformi**. Regioni analizzate (area >= 20 px e >= 5 frame esistenti nella finestra): **168 convettive, 207 stratiformi**.

| ancora | conv | strat | analizzate conv | analizzate strat |
| :--- | ---: | ---: | ---: | ---: |
| 2026-11-26T13:25:00Z | 38 | 140 | 30 | 57 |
| 2026-11-01T16:00:00Z | 64 | 84 | 54 | 40 |
| 2026-10-20T16:00:00Z | 39 | 64 | 28 | 23 |
| 2026-09-10T12:00:00Z | 40 | 84 | 27 | 35 |
| 2026-11-09T16:00:00Z | 9 | 79 | 8 | 33 |
| 2026-05-29T12:00:00Z | 23 | 40 | 20 | 16 |
| 2026-08-29T16:00:00Z | 2 | 10 | 1 | 3 |

## Stratiforme (finestra 3 h)

| metrica (Δlog) | lead | n | Pearson | Spearman |
| :--- | ---: | ---: | ---: | ---: |
| area lineare | +30 | 207 | -0.131 | -0.205 |
| area lineare | +60 | 207 | -0.275 | -0.335 |
| area logistico | +30 | 207 | -0.125 | -0.148 |
| area logistico | +60 | 207 | -0.076 | -0.060 |
| intensità lineare | +30 | 207 | -0.056 | -0.151 |
| intensità lineare | +60 | 207 | -0.144 | -0.232 |
| intensità logistico | +30 | 206 | -0.080 | -0.084 |
| intensità logistico | +60 | 206 | -0.020 | -0.083 |

## Convettivo (finestra 90 min)

| metrica (Δlog) | lead | n | Pearson | Spearman |
| :--- | ---: | ---: | ---: | ---: |
| area lineare | +30 | 168 | 0.073 | 0.038 |
| area lineare | +60 | 168 | -0.068 | -0.052 |
| area logistico | +30 | 168 | -0.057 | -0.047 |
| area logistico | +60 | 168 | -0.061 | -0.021 |
| intensità lineare | +30 | 168 | 0.092 | 0.016 |
| intensità lineare | +60 | 168 | -0.000 | -0.155 |
| intensità logistico | +30 | 168 | -0.106 | -0.142 |
| intensità logistico | +60 | 168 | -0.192 | -0.168 |

## Criterio dichiarato

- **stratiform**: ρ area lineare = -0.270, logistico = -0.104, Δ(logistico-lineare) = 0.166 → trend utilizzabile: **no**, usa logistico: **sì**.
- **convective**: ρ area lineare = -0.007, logistico = -0.034, Δ(logistico-lineare) = -0.027 → trend utilizzabile: **no**, usa logistico: **no**.

## Consistenza per ancora (area lineare, area >= 20 px)

| ancora | regime | ρ +30 | ρ +60 | n +30 | n +60 |
| :--- | :--- | ---: | ---: | ---: | ---: |
| 2026-11-26T13:25:00Z | stratiform | -0.091 | -0.181 | 57 | 57 |
| 2026-11-26T13:25:00Z | convective | -0.125 | -0.070 | 30 | 30 |
| 2026-11-01T16:00:00Z | stratiform | -0.185 | -0.402 | 40 | 40 |
| 2026-11-01T16:00:00Z | convective | 0.053 | -0.063 | 54 | 54 |
| 2026-10-20T16:00:00Z | stratiform | -0.030 | -0.602 | 23 | 23 |
| 2026-10-20T16:00:00Z | convective | -0.284 | -0.045 | 28 | 28 |
| 2026-09-10T12:00:00Z | stratiform | -0.153 | -0.209 | 35 | 35 |
| 2026-09-10T12:00:00Z | convective | 0.245 | 0.090 | 27 | 27 |
| 2026-11-09T16:00:00Z | stratiform | -0.358 | -0.502 | 33 | 33 |
| 2026-11-09T16:00:00Z | convective | -0.048 | 0.048 | 8 | 8 |
| 2026-05-29T12:00:00Z | stratiform | -0.732 | -0.612 | 16 | 16 |
| 2026-05-29T12:00:00Z | convective | -0.186 | -0.325 | 20 | 20 |
| 2026-08-29T16:00:00Z | stratiform | — | — | 3 | 3 |
| 2026-08-29T16:00:00Z | convective | — | — | 1 | 1 |

## Sensibilità: area minima della regione

**stratiform**

| area min (px) | n | ρ lin +30 | ρ logi +30 | ρ lin +60 | ρ logi +60 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 20 | 207 | -0.205 | -0.148 | -0.335 | -0.060 |
| 50 | 122 | -0.272 | -0.190 | -0.453 | -0.173 |
| 100 | 71 | -0.304 | -0.287 | -0.519 | -0.284 |
| 200 | 29 | -0.525 | -0.483 | -0.468 | -0.301 |
| 500 | 9 | -0.300 | -0.400 | -0.583 | -0.500 |

**convective**

| area min (px) | n | ρ lin +30 | ρ logi +30 | ρ lin +60 | ρ logi +60 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 20 | 168 | 0.038 | -0.047 | -0.052 | -0.021 |
| 50 | 130 | -0.033 | -0.091 | -0.068 | 0.007 |
| 100 | 106 | -0.097 | -0.094 | -0.097 | 0.056 |
| 200 | 80 | -0.136 | -0.088 | -0.220 | 0.061 |
| 500 | 51 | -0.093 | 0.081 | -0.236 | 0.058 |

