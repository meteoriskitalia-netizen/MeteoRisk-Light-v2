# Nowcast - moto a scala grande (`sm20`), C3 (1.3.1.7) e trattamento 1.3.2.37
## Cosa fa
Il trasporto del nowcast usa il moto lisciato a **20 px** (gaussiana sigma 8 px,
convoluzione normalizzata sulla maschera di pioggia, stessa definizione
dell'ablazione C3) fino a **+60 minuti**. Dal 1.3.2.37 il passaggio al moto
denso NON e' piu' uno switch netto a +65: il moto e' un **blend lineare
sm20 -> denso sui lead 60..80** (peso del denso: 0 fino a +60, 1/4 a +65, 1/2
a +70, 3/4 a +75, 1 da +80; +85/+90 identici al denso della 1.3.2.36). Il
vecchio switch netto resta riproducibile con
`nowcast_motion_scale_blend_leads = [60, 60]` (A/B) ed e' il comportamento del
path legacy `steps`. I pesi per livello 5/10/20 **non** sono usati: non sono
validati come tali.
## Implementazione
1. `resolve_motion` (cap 110 km/h, riempimento, mediana 3x3) produce il moto risolto.
2. `smooth_motion_large_scale` applica sm20 al moto risolto, **prima** dell'estensione: applicato al moto finale (gia' esteso e regolarizzato a 100 km) il guadagno sparisce (misurato +0,0001 di CSI5 a +30).
3. Il campo sm20 passa per l'estensione a tutto il dominio, il fattore di velocita' dichiarato 0,8 e una proiezione divergence-free a **35 km** (era 20 km fino alla 1.3.2.36). Il moto denso (> +80) mantiene la regolarizzazione a 100 km, invariata.
4. `nowcast_motion_scale='off'` riproduce la 1.3.1.6 (interruttore di rollback/A-B).
5. **HF neutro sulla massa (F1, 1.3.2.37)**: dopo `restore_hf` il campo viene
   riscalato alla massa PRE-HF dentro il dominio (`mass_before`/`mass_after`/
   `mass_scale` nel payload; massa post/pre = 1,000 su 22 ancore).
## Payload
- `motion_scale`: `"sm20"` (o `"off"`).
- `motion_smoothing_px`: **20** (livello attivo); il vecchio filtro mediano 3x3 resta in `motion_median_filter_px`.
- `motion_scale_leads`: lead con peso sm20 > 0 ([5..75]); `motion_scale_max_lead_min`: 60 (sm20 pieno); `motion_scale_blend_leads`: [60.0, 80.0]; `motion_scale_blend`: `"linear_sm20_to_dense"` (o `"hard_switch"` con [60,60]).
- `motion_scale_info`: stage, extend, regularization (sigma 35 km), pixel cambiati e variazione mediana.
- `hf_restore.per_lead.*.mass_before / mass_after / mass_scale / mass_neutral`.
- `bias_by_lead`: bias di frequenza `(H+F)/(H+M)` a 5 mm/h per lead 15/30/60 dalle righe **verificate** di `nowcast_verification.json` (7 giorni). Senza serie: null con motivo.
- `bias_by_lead.warning=true` e warning nel summary se il bias a +60 supera **1,2**.
## Misura di produzione 1.3.1.7 (storico, sm20 vs off)
Stesse 12 ancore, stesso codice, cambia solo `nowcast_motion_scale`. Baseline = produzione reale (coarse 3 km, HF, regolarizzazione 100 km).
| lead | casi | Delta CSI5 | Delta FSS15 | bias5 sm20 |
|---:|---:|---:|---:|---:|
| +15 | 6 | +0.0153 | +0.0073 | +1.0143 |
| +30 | 6 | +0.0139 | +0.0082 | +0.9871 |
| +60 | 8 | +0.0019 | +0.0174 | +1.1284 |
| +90 | 8 | +0.0000 | +0.0000 | +0.8777 |

## Trattamento 1.3.2.37 (F1+F2+F3) - A/B misurato
- **10 ancore work_enscal** (1 km, ore 11:00Z, maggio-novembre 2026), **12
  ancore NOWCAST_MOTION_SCALE** (ore 12:00Z, maggio-novembre 2026; stesse
  ancore del report C3): 22 ancore totali, 16-18 casi per lead con >=10.000
  pixel di pioggia osservata. Baseline = codice 1.3.2.36 (sm20 sigma 20,
  switch netto a +65, HF non neutro).
- Configurazione finale (`b60_80_35`): blend 60..80, Helmholtz sm20 35 km,
  HF neutro sulla massa.
| lead | CSI5 base | CSI5 nuovo | Delta CSI5 | Delta CSI2 | Delta CSI0.5 | Delta FSS15(5) | Delta bias5 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| +15 | 0.4256 | 0.4229 | -0.0026 | -0.0011 | -0.0013 | -0.0004 | -0.023 |
| +30 | 0.2779 | 0.2739 | -0.0039 | -0.0018 | -0.0020 | -0.0038 | -0.027 |
| +60 | 0.1326 | 0.1307 | -0.0019 | -0.0025 | -0.0018 | -0.0115 | -0.037 |
| +90 | 0.0836 | 0.0827 | -0.0009 | -0.0003 | -0.0002 | -0.0054 | -0.026 |
- **F1 da sola** (10 ancore enscal, HF neutro senza blend/sigma): Delta CSI5
  +0.0002/+30 -0.0007/+60 -0.0010/+90 -0.0014; massa post/pre = 1,000 su
  40/40 lead; MAE/RMSE in calo a +15/+30/+60.
- **F3 sigma 35 vs sigma 20** (22 ancore): Delta CSI5 -0.0038/+15, -0.0056/+30,
  -0.0033/+60, -0.0017/+90; Delta FSS15 -0.0013/-0.0022/-0.0044/-0.0008.
  **Compromesso dichiarato**: sigma 35 costa ~0,004-0,006 di CSI5; e' il
  valore minimo che porta stretch60 p95 <= 1,5 (vedi sotto) e toglie il caso
  outlier 2,89 di sigma 20. Sigma 50 peggiora ancora (Delta CSI5 -0.0056/+15,
  -0.0049/+30, -0.0059/+60 vs baseline sulle 10 ancore enscal) ed e' scartato.
- **Forma / artefatti**: stretch60 p95 medio 1,525 -> 1,395 (enscal 1,669 ->
  1,498; C3 1,405 -> 1,309); caso 14:30Z nativo 1 km: 1,845 -> 1,466 (max
  2,086 -> 1,605). Salto del baricentro 60->65 (10 ancore, tutti i 18 lead):
  mediana 10,66 px -> 2,34 px, p95 23,57 -> 6,83 px; rapporto salto/mediana
  del passo 3,63x -> 0,96x (<=1,5x). Split/ri-fusione a +60/+65 sul caso
  14:30Z: baseline big 526 -> 872, nuovo 648 -> 676 -> 733 -> 803 -> 901
  (crescita regolare, nessuno split).
- **F5**: fascia 0,3-0,5 alpha 70; sul caso 14:30Z a +60 la componente >=0,3
  piu' grande e' 1945 px contro 648 px >=0,5 (il ponte fra i lobi e' visibile
  come traccia leggera; il campo numerico non cambia).
## Limiti
- 10 ancore work_enscal + 12 ancore C3 (maggio-novembre 2026, una per
  giornata): non una climatologia; per ancora la varianza e' alta.
- Il blend 60..80 e' una scelta ingegneristica (continuita' del moto), non una
  legge fisica.
- F3 e' un compromesso dichiarato: CSI5 leggermente sotto la 1.3.2.36 a +30
  (-0,004 pooled) a fronte di stretch60 <= 1,5 e nessuno split.
- La massa neutra HF (F1) porta il bias5 a +60 (pooled 22 ancore) da 1,029 a
  0,992 (|Delta| <= 0,037 sul campione a 5 mm/h, dentro il limite di 1,2).
- `rotation_measurable` e `probability` restano invariati (nessun nuovo campo
  probabilistico).
