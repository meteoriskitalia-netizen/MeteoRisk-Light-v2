# C3 - moto a scala grande (`sm20`) - 2026-12-12
Release **1.3.1.7 (BUILD 245)**. Questo report contiene la misura di **produzione** e il verdetto sui criteri C3.
## 1. Evidenza del protocollo (2026-12-11)
Ablazione `work_variants/PROTOCOL.md`, 8 ancore informate, stessa maschera e stesse metriche. `sm20` = gaussiana sigma 8 px (livello 20 px) normalizzata sulla maschera di pioggia. I pesi 5/10/20 NON sono stati usati.
| lead | braccio | CSI5 | FSS15 medio |
|---:|:---|---:|---:|
| +30 | solo sm20 | **+0,0253** | **+0,0733** |
| +60 | solo sm20 | **+0,0078** | **+0,1394** |
| +90 | solo sm20 | -0,008 | +0,1307 |
Centroide +60: 57,7 -> 20,4 km (11-20), 41,8 -> 11,3 km (06-21). Il criterio del protocollo e' soddisfatto.
## 2. A/B in produzione (1.3.1.6 vs 1.3.1.7)
Stesse 12 ancore, stessi frame, stesso codice 1.3.1.7: cambia **solo** `nowcast_motion_scale` (`off` = 1.3.1.6, `sm20` = 1.3.1.7). La baseline include trasporto coarse 3 km, ripristino HF e regolarizzazione 100 km, cioe' la produzione reale. `min_rain_px` primario = 10.000.
| lead | casi | CSI5 off | CSI5 sm20 | Delta CSI5 | FSS15 off | FSS15 sm20 | Delta FSS15 | bias5 off | bias5 sm20 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| +15 | 6 | +0.4498 | +0.4651 | +0.0153 | +0.8998 | +0.9071 | +0.0073 | +1.0092 | +1.0143 |
| +30 | 6 | +0.3046 | +0.3186 | +0.0139 | +0.7638 | +0.7720 | +0.0082 | +0.9765 | +0.9871 |
| +60 | 8 | +0.1511 | +0.1530 | +0.0019 | +0.4740 | +0.4914 | +0.0174 | +1.0945 | +1.1284 |
| +90 | 8 | +0.1128 | +0.1128 | +0.0000 | +0.3653 | +0.3653 | +0.0000 | +0.8777 | +0.8777 |

## 3. Criteri della consegna
| criterio | misurato | esito |
|:---|---:|:---:|
| CSI5 a +30 >= +0,02 | +0.0139 | **NON PASSA** |
| FSS15 a +30 >= +0,05 | +0.0082 | **NON PASSA** |
| CSI5 a +60 non peggiore | +0.0019 | **PASSA** |
| bias a +60 <= 1,2 | +1.1284 | **PASSA** |
| a +90 non applicato (campo identico) | 12/12 ancore | **PASSA** |

**Verdetto dell'A/B di produzione: NON PASSA.** Il criterio del protocollo (evidenza 2026-12-11) resta soddisfatto; sulla baseline 1.3.1.6 i delta sono compressi perche' la baseline ha gia' recuperato gran parte del guadagno (CSI5@30 0,3168 -> 0,3421, FSS15@30 0,7031 -> 0,7764 nell'esperimento originale).

## 4. Per ancora
| ancora | esito | Delta CSI5@30 | Delta FSS15@30 | Delta CSI5@60 | Delta FSS15@60 | +90 identico | bias@60 sm20 |
|:---|:---|---:|---:|---:|---:|---:|---:|
| 2026-11-12T12:00:00Z | ok | +0.0237 | +0.0118 | +0.0162 | +0.0113 | si' | +1.3273 |
| 2026-09-09T12:00:00Z | ok | +0.0035 | +0.0050 | -0.0048 | +0.0087 | si' | +0.9692 |
| 2026-10-07T12:00:00Z | ok | +0.0287 | +0.0158 | +0.0167 | +0.0164 | si' | +0.9329 |
| 2026-08-20T12:00:00Z | ok | -0.0120 | -0.0059 | -0.0485 | -0.0538 | si' | +1.0913 |
| 2026-06-05T12:00:00Z | ok | -0.0073 | +0.0065 | -0.0012 | +0.0174 | si' | +0.6450 |
| 2026-11-20T12:00:00Z | ok | +0.0136 | +0.0328 | +0.0231 | +0.0444 | si' | +1.1434 |
| 2026-11-24T12:00:00Z | ok | 0 | +0.1079 | 0 | +0.1975 | si' | +20.5000 |
| 2026-07-31T12:00:00Z | ok | -0.0067 | -0.0104 | -0.0424 | -0.0400 | si' | +1.1848 |
| 2026-10-11T12:00:00Z | ok | +0.0029 | +0.1351 | 0 | -0.0247 | si' | +1.1290 |
| 2026-10-19T12:00:00Z | ok | +0.0177 | +0.0335 | -0.0104 | -0.0746 | si' | +0.6182 |
| 2026-06-21T12:00:00Z | ok | +0.0984 | +0.1188 | +0.0493 | +0.1344 | si' | +0.7142 |
| 2026-07-27T12:00:00Z | ok | 0 | -0.0021 | 0 | +0.0132 | si' | +0.0000 |

## 5. Riproduzione
```
cd work_1317/measure
python measure_c3.py        # 12 ancore, sm20 vs off
```
Il codice dell'A/B e' lo stesso della release; il braccio `off` e' la 1.3.1.6 riprodotta. I file per ancora sono in `work_1317/evidence/anchors/`.

## 6. Verifiche
- `pytest scripts/tests/radar_engine -q -m "not slow"`: **1073 passed, 0 failed** (20 deselected).
- `test_nowcast_field.py` + `test_nowcast_motion_scale.py`: **63 passed**.
- `test_simple_data_contract.py`: **4 passed, 4 skipped** (187 zone nel JSON e nel GeoJSON).
- `check_regression_1317.py`: **18 lead, 187 zone, 0 errori**.
- `test_html_js_syntax.py`: **1 passed** (ogni blocco `<script>` inline compilato con `node --check`).

## 7. Limiti dichiarati
- 12 ancore (maggio-novembre 2026), una per giornata: non e' una climatologia.
- La baseline di produzione e' cambiata rispetto all'esperimento C3 (coarse 3 km, HF, regolarizzazione 100 km): i delta assoluti non sono trasferibili.
- A +60 due ancore (08-20, 07-31) perdono CSI5 (-0,0485 e -0,0424): il pooled resta positivo di +0,0019, ma la varianza per ancora e' alta.
- Il bias operativo del payload e' calcolato dalle righe verificate di `nowcast_verification.json` (7 giorni), non dalle 8 ancore dell'esperimento.
