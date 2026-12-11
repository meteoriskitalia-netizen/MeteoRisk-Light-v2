# Nowcast - moto a scala grande (`sm20`), C3 (1.3.1.7)
## Cosa fa
Il trasporto del nowcast usa, per i lead **fino a +60 minuti**, il moto lisciato a **20 px** (gaussiana sigma 8 px, convoluzione normalizzata sulla maschera di pioggia, stessa definizione dell'ablazione C3). Oltre +60 si torna al moto denso: a +90 l'ablazione misurava CSI5 -0,008. I pesi per livello 5/10/20 **non** sono usati: non sono validati come tali.
## Implementazione
1. `resolve_motion` (cap 110 km/h, riempimento, mediana 3x3) produce il moto risolto.
2. `smooth_motion_large_scale` applica sm20 al moto risolto, **prima** dell'estensione: applicato al moto finale (gia' esteso e regolarizzato a 100 km) il guadagno sparisce (misurato +0,0001 di CSI5 a +30).
3. Il campo sm20 passa per l'estensione a tutto il dominio, il fattore di velocita' dichiarato 0,8 e una proiezione divergence-free a **20 km** (non 100): il filtro a 100 km, tarato sul moto denso, cancellava il segnale a 20 px. A/B sull'ancora 11-12: CSI5@30 +0,0231 contro +0,0000 con 100 km; aspetto p90@60 2,47 contro 2,45 osservato.
4. Il campo denso (> +60) mantiene la regolarizzazione a 100 km, invariata.
5. `nowcast_motion_scale='off'` riproduce la 1.3.1.6 (interruttore di rollback/A-B).
## Payload
- `motion_scale`: `"sm20"` (o `"off"`).
- `motion_smoothing_px`: **20** (livello attivo); il vecchio filtro mediano 3x3 resta in `motion_median_filter_px`.
- `motion_scale_leads`: [5..60]; `motion_scale_max_lead_min`: 60.
- `motion_scale_info`: stage, extend, regularization (sigma 20 km), pixel cambiati e variazione mediana.
- `bias_by_lead`: bias di frequenza `(H+F)/(H+M)` a 5 mm/h per lead 15/30/60 dalle righe **verificate** di `nowcast_verification.json` (7 giorni). Senza serie: null con motivo.
- `bias_by_lead.warning=true` e warning nel summary se il bias a +60 supera **1,2**.
## Misura di produzione (1.3.1.7 vs 1.3.1.6)
Stesse 12 ancore, stesso codice, cambia solo `nowcast_motion_scale`. Baseline = produzione reale (coarse 3 km, HF, regolarizzazione 100 km).
| lead | casi | Delta CSI5 | Delta FSS15 | bias5 sm20 |
|---:|---:|---:|---:|---:|
| +15 | 6 | +0.0153 | +0.0073 | +1.0143 |
| +30 | 6 | +0.0139 | +0.0082 | +0.9871 |
| +60 | 8 | +0.0019 | +0.0174 | +1.1284 |
| +90 | 8 | +0.0000 | +0.0000 | +0.8777 |

L'A/B di produzione **non raggiunge** le soglie +0,02 CSI5 e +0,05 FSS15 a +30: +0,0139 e +0,0082. Passano invece CSI5 a +60 non peggiore (+0,0019), bias a +60 1,128 <= 1,2 e +90 identico 12/12. Il criterio del protocollo C3 (2026-12-11) resta +0,0253/+0,0733; la differenza e' dovuta alla baseline 1.3.1.6, gia' migliorata da coarse/HF/regolarizzazione (CSI5@30 0,3168 -> 0,3421, FSS15@30 0,7031 -> 0,7764 nell'esperimento originale). Dettaglio per ancora in `docs/evidence/nowcast_motion_scale_20261212/report.md`.
## Limiti
- 12 ancore, maggio-novembre 2026: non una climatologia.
- Per ancora la varianza e' alta: 08-20 e 07-31 perdono CSI5 a +60 (-0,0485, -0,0424), il pooled resta +0,0019.
- Il bias operativo e' quello della serie verificata, non quello delle 8 ancore dell'esperimento.
- `rotation_measurable` e `probability` restano invariati (nessun nuovo campo probabilistico).
