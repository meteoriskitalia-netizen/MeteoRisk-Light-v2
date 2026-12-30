# Convergenza dei venti a bassa quota e nowcast: nascita e dissipazione della pioggia

Stato: **STUDIO PRE-REGISTRATO, NESSUN SEGNALE CONFERMATO — nessuna modifica
alla produzione, nessun flag/modulo nuovo**. Data: **2026-12-30**.
Evidenze complete: `work_nc_conv/PROTOCOL.md`, `work_nc_conv/REPORT.md`,
`work_nc_conv/results/` (non pubblicati sul repo; questo documento e' il
riferimento pubblico).

## 1. Domanda

La **divergenza orizzontale del vento a bassa quota** (850/925 hPa, 10 m),
con eventuale umidita' (RH850), e' un precursore di:
- **H1 nascita**: comparsa di pioggia (>= 0,5 mm/h) dove il radar SRI non
  aveva pioggia negli ultimi 3 frame (t-10, t-5, t0 minuti);
- **H2 dissipazione**: scomparsa o perdita >= 50% della pioggia presente
  negli ultimi 3 frame, favorita da divergenza/secchezza.

Non e' il modulatore di convergenza di vapore gia' fallito
(`cases/t1_rainrate_20261202`: parziale M|R -0,033..+0,017, IC90 sempre
attraverso lo zero) ne' lo stau orografico (`docs/NOWCAST_STAU_ORO.md`):
qui il predittore e' la divergenza del vento stesso, applicata a nascita e
dissipazione.

## 2. Dati e limiti (misurati)

| dato | copertura | note |
| :--- | :--- | :--- |
| SRI DPC 2 km, 37 frame (-90..+90 min) alle 12:00 UTC | **60/60 giornate**, 0 buchi | cache `work_evostau` (48 gg) + `work_transport` (12 gg); split congelato **40 selezione / 20 confirm** |
| vento NWP 12Z, **86 punti** | 60/60 gg | 850/925 hPa (m/s), RH850, T850/T500, CAPE, LI, PWAT; spaziatura mediana 34,7 km; 86 = ogni 3o dei 257 punti di produzione |
| vento NWP 12Z, **257 punti** | **26/60 gg** (20 sel / 6 conf) | 10 m/850/700 hPa; 20 file in km/h (divisi per 3,6), 10 file in m/s; RH850 solo su 14 gg |
| non disponibile | — | 925 hPa nella rete 257; vento a piu' ore (radar solo ±90 min); profili 3D; osservazioni di vento |

Il campo di divergenza e' un **proxy NWP orizzontale a 12Z tenuto costante
sull'orizzonte**, non una misura: `u=-speed*sin(dir)`, `v=-speed*cos(dir)`,
IDW 8 vicini p=2 cutoff 200 km, gaussiana **sigma 12 px = 24 km**, differenze
centrali 2 km (`div = du/dx + dv/dy`; div<0 = convergenza). Deviazione
standard di div850 (60 gg): 1,83 x 10^-5 s^-1. Correlazione spaziale fra il
campo 86 punti e il campo 257 punti sugli stessi 26 giorni: mediana **0,637**
(p10 0,517, p90 0,721). Sotto i 24 km la rete non risolve: la scala
effettiva e' ~60-100 km.

## 3. Protocollo (pre-registrato)

Soglie di divergenza = quantili della sola distribuzione marginale di
**selezione** del campo (nessun esito), applicati a selezione e confirm:

| campo (10^-5 s^-1) | q10 | q30 | q70 | q90 |
| :--- | ---: | ---: | ---: | ---: |
| **div850, 86 pt, sigma 12 (primario)** | **-1,756** | **-0,484** | **+0,974** | **+2,286** |
| div925, 86 pt | -2,277 | -0,742 | +0,837 | +2,231 |
| div850, 257 pt | -2,143 | -0,590 | +1,109 | +2,557 |
| div10m, 257 pt | -3,772 | -1,291 | +0,829 | +2,492 |

Strati: **Q1** forte convergenza (div <= q10), Q2, Q3, Q4, **Q5** forte
divergenza (div > q90). RH850: umido >= 0,70, secco < 0,60.

- **Nascita**: pixel asciutto in t-10/t-5/t0 (R < 0,5) che a +30/+60 ha
  R >= 0,5 e appartiene a una componente 8-connessa di candidati con area
  >= 4 px (16 km^2). Tasso = eventi / pixel idonei asciutti.
- **Dissipazione primaria**: pixel con R >= 0,5 in t-10/t-5/t0 che a +30/+60
  scende sotto 0,5. Secondarie: perdita >= 50% e >= 75% rispetto a R(t0);
  endpoint a oggetti (componenti >= 4 px).
- **Metriche**: tassi per 1000 pixel idonei, RD e RR fra Q1 e Q5 (H1:
  Q1-Q5; H2: Q5-Q1); IC90 bootstrap per giornata (10.000 repliche, seed
  20261230); sign test esatto per giornata (>= 100 px idonei in entrambi gli
  strati); Spearman tasso vs strato 1..5; controllo nullo con 16 shift
  spaziali (np.roll ±30/±60 px = ±60/±120 km).
- **Gate di PASS (confirm)**: H1 e H2, ciascuno con (1) RD > 0 con IC90 > 0
  e RR >= 1,10 sia a +30 sia a +60; (2) dose-risposta con Spearman <= -0,80
  (H1) o >= +0,80 (H2); (3) p_null <= 0,0625; (4) >= 15 giornate
  informative. I due test primari hanno Holm (m=2); il resto e' esplorativo.

## 4. Risultati

### Selezione (40 giornate) — ipotesi generata

Nascita R >= 0,5, campo primario:

| lead | Q1 | Q2 | Q3 | Q4 | Q5 | RD/1000 [IC90] | RR [IC90] | rho | gg inf W/L/T | p sign |
| ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | :---: | ---: |
| +30 | 23,09 | 9,50 | 8,05 | 7,27 | 7,26 | 15,83 [8,20; 24,55] | 3,18 [2,35; 4,16] | -1,00 | 40 — 22/7/11 | 0,008 |
| +60 | 31,80 | 13,03 | 12,00 | 10,63 | 8,08 | 23,72 [11,86; 37,48] | 3,94 [2,60; 5,56] | -1,00 | 40 — 20/9/11 | 0,061 |

Dissipazione primaria: +30 Q1 256,4 vs Q5 401,8 per 1000, RD 145,4
[-53,6; 212,2], RR 1,57 [0,89; 2,04] (9 gg informative); +60 RD 235,8
[-11,5; 349,0], RR 1,59 [0,98; 2,05] (9 gg). Shift nulli selezione: nascita
p_null 0,0588 a +30 e +60.

### Confirm (20 giornate) — verifica

Nascita R >= 0,5, campo primario:

| lead | Q1 | Q2 | Q3 | Q4 | Q5 | RD/1000 [IC90] | RR [IC90] | rho | gg inf W/L/T | p sign |
| ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | :---: | ---: |
| +30 | 28,28 | 14,84 | 9,25 | 9,24 | 15,54 | 12,75 [2,85; 23,31] | 1,82 [1,14; 3,34] | **-0,40** | 20 — 10/5/5 | 0,302 |
| +60 | 41,18 | 22,26 | 12,25 | 16,41 | 17,50 | 23,67 [11,55; 39,45] | 2,35 [1,59; 4,16] | **-0,60** | 20 — 12/4/4 | 0,077 |

- **Contrasto binario** Q1 vs Q5 positivo e con IC90 > 1 a +30 e +60.
- **Dose-risposta non rispettata**: in confirm Q5 (divergenza forte) ha il
  secondo tasso piu' alto (15,5 per 1000 a +30), rho -0,40/-0,60 invece di
  <= -0,80.
- **Controllo nullo fallito**: nascita +30 RD osservato 12,75 contro max
  16 shift 15,80 (p_null 0,353); +60 23,67 contro 26,00 (p_null 0,118).
- Segno per giornata non significativo (10/5/5 a +30; 12/4/4 a +60). Il
  contrasto a +30 e' trascinato da poche giornate (11-10 +89,5; 07-01 +56,0;
  07-21 +35,0 per 1000) con 5 giornate negative.

Dissipazione primaria in confirm: +30 Q1 284,3 vs Q5 280,6 per 1000, RD
**-3,7** [-192,3; 205,8], RR **0,99** [0,52; 1,82], rho -0,40; +60 Q1 368,6
vs Q5 467,1, RD 98,5 [-117,3; 280,0], RR 1,27 [0,78; 1,90], rho +0,10.
Solo **7/20 giornate informative** (soglia 15): dati insufficienti.

Controlli:
- **Montagna** (media 3x3 H >= 300 m): nascita +30 RR 2,50 [1,47; 4,94],
  +60 3,84 [2,52; 6,76]; **pianura/costa**: +30 RR 1,45 [0,81; 2,77], +60
  1,65 [0,99; 3,27]: il segnale binario e' piu' forte in montagna, non
  significativo in pianura.
- **RH850**: umido >= 0,70 +30 RR 1,79 [1,11; 3,77]; secco < 0,60 RR 1,59
  [0,71; 6,96] ma RD assoluto 3,8 [-3,0; 9,7] contro 26,7 [4,4; 58,8]:
  il tasso assoluto di nascita e' molto piu' alto dove c'e' umidita'.
- **Campi secondari** (esplorativi): il contrasto binario Q1-Q5 per la
  nascita si ripete a 925 hPa (RR 1,98 a +30; 2,69 a +60), 257 punti 850
  (6 gg: 2,34; 1,89), 10 m (1,65; 2,57), sigma 8 (1,60; 1,80), sigma 20
  (3,22; 4,65); nessuno raggiunge stabilmente rho <= -0,80. Per la
  dissipazione i secondari sono incoerenti (257 pt 850 RR 0,79-0,88; 925
  hPa +60 perdita >= 50% RR 1,42 ma dose-risposta assente).

### Gate

| gate | cond. 1 contrasto | cond. 2 dose-risposta | cond. 3 nullo | G4 numerosita' | esito |
| :--- | :--- | :--- | :--- | :--- | :--- |
| G1 nascita | PASS (+30 1,82; +60 2,35) | FAIL (-0,40; -0,60) | FAIL (0,353; 0,118) | PASS (20) | **NON PASSA** |
| G2 dissipazione | FAIL (+30 RR 0,99; +60 CI include 0) | FAIL (-0,40; +0,10) | FAIL (0,824; 0,588) | FAIL (7) | **NON PASSA** |

Holm sui due sign test primari a +30: p = 0,604 entrambi.

## 5. Verdetto e decisione

**NESSUN SEGNALE CONFERMATO.**

- **H1 (nascita)**: il contrasto binario Q1-Q5 e' un'ipotesi interessante
  (RR 1,82-2,35 in confirm, riprodotto su 925/257/10 m), ma **non supera il
  gate pre-registrato**: dose-risposta non monotona, segno per giornata non
  significativo, contrasto non distinto dallo shift spaziale (segno di
  componente regionale/climatologica), effetto ridotto dalla selezione
  (RR 3,18 -> 1,82). **NON VALIDATO.**
- **H2 (dissipazione)**: nessuna conferma (RR 0,99 a +30) e solo 7/20
  giornate informative: **NON VALIDATA / BLOCCATA DA DATI INSUFFICIENTI.**
- **Produzione invariata**: nessun `nowcast_convergence.py`, nessun flag
  `wind_convergence`, nessun hook in `nowcast_field.py`/`config.py`, nessun
  test di produzione nuovo. Il protocollo pre-registrato prevedeva di non
  abilitare nulla in assenza di PASS; gli script di studio sono in
  `work_nc_conv/tools/`.

## 6. Limiti e cosa servirebbe

- Divergenza NWP a 12Z tenuta costante, rete 86 punti (~35 km) + lisciamento
  24 km: non risolve outflow, fronti mesoscala o celle; la rete 257 punti
  copre solo 26/60 giorni (6 confirm).
- "Nascita" = nuovo pixel dopo 3 frame asciutti con filtro area >= 4 px:
  include avvezione di eco da fuori area, non solo innesco convettivo.
- Il controllo nullo a shift 60-120 km conserva la struttura a grande scala;
  per separare il segnale locale dalla climatologia servono controlli piu'
  severi (climatologia per pixel, coppie entro celle 1°x1°, distanza dalla
  pioggia esistente, shift > 300 km) e un'ora radar con divergenza NWP
  oraria.
- Campione: 60 giornate maggio-novembre 2026, una sola ora al giorno, non
  climatologico; 40/20 congelato; H1 e H2 pre-registrati e corretti con Holm.

## 7. Prossimi passi suggeriti (non eseguiti)

1. Test prospettico 2027 pre-registrato sul contrasto Q1 vs Q2-Q4 (non Q5),
   con controllo per distanza dalla pioggia esistente e climatologia
   geografica fissa, e con una misura di dose-risposta a soglie fisiche.
2. Se il segnale sopravvive, tradurlo in probabilita' di nascita (non in un
   campo deterministico che stimola falsi allarmi) e confrontarlo con il
   nowcast 1.3.2.39 via `nowcast_verify`.
3. Raccogliere vento 257/306 punti e RH850 su tutte le 60+ giornate e, se
   possibile, divergenza NWP oraria (non solo 12Z).
