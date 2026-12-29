# Nowcast — evoluzione spettrale e rumore di banda

**Data**: 2026-12-29 (documento di ricostruzione da misure archiviate).
**Fonti**: `work_spectral/_diag/spectral_rho.py` → `rho.json`; `work_spectral/_diag/spectral_ab.py` → `spectral_ab.json`; tabella in `scripts/radar_engine/nowcast_field.py` (`SPECTRAL_BANDS_KM`, `SPECTRAL_RHO`); doc di riferimento `docs/NOWCAST_ENSEMBLE_METODO.md` §2.2 e `docs/NOWCAST_ENSEMBLE_ESITO.md` §"1.3.0.91".
**Script `_diag`**: scratch di misura, **non** parte del motore.

Due cose diverse usano la stessa misura spettrale `rho_b(n)`:

1. **Rumore di banda dell'ensemble** (ATTIVO dalla 1.3.0.91): `g_b(n) = rho_b(n)`.
2. **Evoluzione spettrale lognormale** (`nowcast_spectral`, 2026-11-27): **BOCCIATA**, spenta di default (`enabled: False`).

## 1. La misura `rho_b`

- **6 ancore archiviate**: `2026-11-01T16:00:00Z`, `2026-10-20T16:00:00Z`, `2026-09-10T16:00:00Z`, `2026-11-09T16:00:00Z`, `2026-05-29T12:00:00Z`, `2026-07-27T12:00:00Z`.
- **Coordinate lagrangiane**: l'osservato futuro (+30/+60/+90 min, SRI) viene riportato indietro con il moto di produzione (stesso `estimate_motion`/`resolve_motion`/`extend_motion`/`regularize_motion`, fattore velocità di produzione), poi si confronta con l'ultimo frame osservato.
- Campo in `log1p(max(SRI,0))`, 6 bande radiali dyadiche via FFT (cicli/km): **2-4, 4-8, 8-16, 16-32, 32-64, 64+ km**.
- `rho_b(n)` = correlazione di Pearson fra le due bande sul dominio valido (media fra le 6 ancore). **Sono medie su 6 casi, non una climatologia.**

| banda (km) | +30 min | +60 min | +90 min |
| :--- | ---: | ---: | ---: |
| 2-4 | 0.016 | 0.009 | 0.007 |
| 4-8 | 0.010 | 0.007 | 0.004 |
| 8-16 | 0.043 | 0.013 | 0.001 |
| 16-32 | 0.132 | 0.012 | 0.023 |
| 32-64 | 0.423 | 0.117 | 0.048 |
| 64-inf | 0.853 | 0.703 | 0.562 |

(le bande fini hanno correlazione ~0 già a +30 min; sopravvive la banda sinottica >64 km.)

## 2. Uso in produzione: rumore di banda dell'ensemble (1.3.0.91)

Nell'ensemble a 20 membri il rumore si costruisce nello spazio delle frequenze:

```
Y_out[k] = g_b(k) * Y[k] + sqrt(1 - g_b(k)^2) * |Y[k]| * exp(i*theta[k])
```

con `g_b(n) = rho_b(n)`, ancora `rho(0)=1`, interpolazione lineare di `-ln rho` (cioè di `sigma^2`) fra i lead misurati; `theta[k]` fase casuale. La varianza per frequenza è conservata (`g^2 + (1-g^2) = 1`); il rumore è limitato alla maschera dell'eco. Si applica solo su griglia ~1 km/px (altrimenti `noise.applied=false` con motivo). L'A/B appaiato (2 giornate, 2 casi, lead 15/30/60) e la lettura onesta sono in `docs/NOWCAST_ENSEMBLE_ESITO.md` §1.3.0.91: CRPS −4,2% e RMSE −13,0%, BSS leggermente peggiore (−0,044 il caso peggiore, 2 mm/h +15), spread medio 1,36 → 0,98 mm/h — **compromesso dichiarato, non guadagno netto**.

## 3. Evoluzione spettrale lognormale (`nowcast_spectral`) — non in produzione

Implementazione: `spectral_evolve` in `scripts/radar_engine/nowcast_field.py` (commento "EVOLUZIONE SPETTRALE LOGNORMALE (2026-11-27)"); default in `config.py`: `nowcast_spectral.enabled = False`, `sigma_model = 0.0`, `epsilon_corr_mult = 3.0`, `m_intensity = 0.0`, `rho = {}`, `bands_km` = le 6 bande della tabella. Il payload espone `spectral_evolution` con `enabled/applied/method: "spectral_lognormal"/null_reason` (`disabled_by_config`).

Formula, per banda `b`:

```
sigma_b^2 = -2 * ln(rho_b(lead)) + sigma_model^2        (cappato a sigma_max, default 1.5)
G_b(x)    = exp(m - sigma_b^2/2 + sigma_b * eps_b(x))
m         = m_area + m_intensity                         (m_area = 0 per costruzione)
```

- `eps_b` è un gaussiano standardizzato spazialmente correlato via FFT, con lunghezza di correlazione `epsilon_corr_mult × sqrt(lo × min(hi,128))` km (default 3,0).
- realizzazione rinormalizzata sul dominio in modo che `E[G] ≈ exp(m)` (senza, una singola estrazione con `sigma` alto spostava l'energia media: bias 5 mm/h 5,4 a +15).
- campo di uscita: `out = expm1(log1p(field) + Σ_b banda_b · G_b)`; i pixel asciutti restano 0 (`a > RAIN_MIN_MMH`), nessuna pioggia creata dal nulla.

### A/B misurato (`spectral_ab.json`)

6 ancore (stesse), codice di produzione, `off` vs `on` (`enabled=True, sigma_max=1.5, sigma_model=0.0, m_intensity=0.0, epsilon_corr_mult=3.0`), `decay` e `hf_restore` attivi in entrambi; lead 15/30/60/90, soglie 0.5 e 5 mm/h, `n=6` per cella.

| lead | soglia | IoU off → on | FSS15 off → on | coverage off → on | bias off → on |
| ---: | ---: | :--- | :--- | :--- | :--- |
| +15 | 0.5 | 0.5968 → 0.4693 | 0.9104 → 0.8286 | 0.7177 → 0.5456 | 1.1379 → 0.8053 |
| +15 | 5.0 | 0.3450 → 0.2203 | 0.8887 → 0.6521 | 0.4713 → 0.3545 | 0.8795 → 1.2927 |
| +30 | 0.5 | 0.4890 → 0.4192 | 0.8462 → 0.7511 | 0.6004 → 0.4941 | 0.9500 → 0.7205 |
| +30 | 5.0 | 0.2430 → 0.1741 | 0.6393 → 0.4727 | 0.3509 → 0.3042 | 0.9210 → 1.3099 |
| +60 | 0.5 | 0.3777 → 0.3106 | 0.7270 → 0.6386 | 0.4895 → 0.3683 | 0.9199 → 0.6440 |
| +60 | 5.0 | 0.1533 → 0.1409 | 0.4757 → 0.3920 | 0.2338 → 0.2096 | 0.7792 → 1.0278 |
| +90 | 0.5 | 0.3029 → 0.2087 | 0.6235 → 0.4578 | 0.4205 → 0.2533 | 0.8759 → 0.4568 |
| +90 | 5.0 | 0.0924 → 0.0587 | 0.3341 → 0.1968 | 0.1605 → 0.0989 | 0.7342 → 0.5450 |

**Esito: `on` peggiora in tutte le metriche** (IoU, FSS15, coverage; bias peggiora a 5 mm/h e, in sottostima, a 0.5 mm/h). Per questo `nowcast_spectral` resta **spento** (`enabled: False`) e non è in produzione. È la stessa famiglia di rumore moltiplicativo per banda già scartata il 2026-11-26 per l'aspetto visivo («retino da Nyquist», CSI@30 0,516 contro 0,552; `docs/NOWCAST_EVOLUTION.md` §3), sostituita dall'unsharp deterministico HF.

## 4. Limiti dichiarati

- 6 ancore archiviate, un solo archivio SRI, orizzonti +30/+60/+90: medie, non climatologia; l'A/B spettrale è uno scratch («non è la verifica ≥200 casi: serve a vedere il segno»), n=6 per lead.
- L'evoluzione spettrale non è stata ri-provata dopo la sostituzione del trasporto (3 km + unsharp HF) né su giornate di conferma: `enabled: False` è lo stato corrente, non un verdetto definitivo sulla famiglia.
- La banda 64+ km include lunghezze d'onda arbitrariamente grandi (cappate solo dal dominio).
- Il rumore di banda in produzione resta un compromesso (spread ridotto, BSS non migliorato): vedi `docs/NOWCAST_ENSEMBLE_ESITO.md`.
