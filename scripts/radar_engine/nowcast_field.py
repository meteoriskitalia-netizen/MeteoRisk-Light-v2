#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — nowcast_field.py (novembre 2026)

NOWCAST DEL CAMPO DI PIOGGIA — non e' un'estensione di `forecast.py`.

Perche' esiste
--------------
`forecast.py` sposta il CONTORNO di una struttura convettiva e per farlo
dipende dal moto della cella (tracking). Il 2026-11-24 le strutture erano 0:
senza un oggetto da tracciare quel layer non produce nulla. Questo modulo
sposta il CAMPO DI PIOGGIA (SRI, mm/h) e non da' un nome a nessuna cella:
l'ingresso e' la griglia, l'uscita e' la stessa griglia trasportata.

Vincoli rispettati (dichiarati anche nell'output)
-------------------------------------------------
- NON usa il VMI convertito con una Z-R: la sorgente e' il prodotto DPC SRI
  (Surface Rainfall Intensity, mm/h Float32, stessa griglia 1200x1400 a 1 km).
- NON usa ICON-2I / `nwp_motion.py`.
- NON usa il tracking ungherese / `tracking.py`: nessuna dipendenza dal
  risultato di `tracking.py`, nessuna identita' di cella.
- NESSUNA crescita di intensita': solo trasporto (semi-Lagrangiano). Il
  campionamento bilineare e' una combinazione convessa, quindi il massimo del
  campo previsto non puo' superare il massimo del campo osservato.
- Un vettore sopra `SPEED_CAP_KMH` (110 km/h) NON viene azzerato: viene
  SOSTITUITO con la mediana del vicinato dei vettori sotto cap (0 solo se non
  esiste nessun vicino valido, e il caso e' contato). Un moto non fisico non
  viene passato al trasporto e non ferma la pioggia.

Flusso ottico
-------------
Implementazione PROPRIA e deterministica di Lucas-Kanade piramidale denso
(numpy + scipy.ndimage), perche' nel runner NON sono installati ne' pySTEPS ne'
OpenCV (`scripts/radar_engine/requirements.txt` = numpy/rasterio/scipy/pyproj/
h5py/matplotlib) e aggiungere OpenCV sarebbe una dipendenza binaria pesante
proprio sul percorso del run radar. Il prompt ammette Lucas-Kanade: qui e'
Lucas-Kanade con finestra gaussiana e piramide (2x, 4x), risolto a 2 km e
interpolato a 1 km. Costo misurato nel report; nessun peso da scaricare.

Il flusso e' stimato fra frame CONSECUTIVI (passo 5 min) sulle ultime
`FLOW_PAIRS` coppie e combinato con la MEDIANA per componente (robusta a una
coppia anomala). Una coppia che non riesce a stimare un vettore (fuori dalla
`texture`, cioe' nessun gradiente: l'eco e' comparsa dopo) vale NaN, NON 0:
con la mediana di (0, 0, x) il risultato sarebbe 0 e quel pezzo di pioggia
non si muoverebbe mai. I buchi residui vengono riempiti con la mediana del
vicinato (`fill_motion`) e i pixel senza nessun vicino valido restano fermi
ma sono contati e dichiarati (`no_neighbor_motion`).

Ingresso
--------
Ultimi `FRAMES_WANTED` (6) fotogrammi SRI, passo 5 minuti. I raster sono
riusati dal bundle DPC gia' scaricato da `fetch.fetch_product_bundle`
(`bundle.dpc_bundle`, SRI trattenuto su tutti gli slot: costo aggiuntivo ZERO).
Se il bundle non e' disponibile si usa `fetch.fetch_frames(product="SRI")`,
che passa da `source_dpc.get_latest_product` / `download_product`: nessun
secondo downloader.

Se i fotogrammi utili sono < 3 il file viene scritto lo stesso con
`available: false` e `null_reason` (`sri_unavailable` se il fetch e' fallito,
`sri_frames_lt_3` se ne sono arrivati meno di 3). Il run del radar NON fallisce
mai per questo modulo: `main.py` lo chiama dentro try/except.

Uscita
------
`data/radar/nowcast.json` (schema `meteorisk.nowcast_field/1`) + **12 WebP**
georeferenziati in EPSG:3857 a PASSO UNIFORME di 5 minuti: +5..+60
(`nowcast_lead005.webp` ... `nowcast_lead060.webp`), con alpha=0 fuori dal
dominio radar. I frame sono CUMULATIVI: il +60 e' il +5 avanzato 11 volte
(semi-Lagrangiano a passi di 5 minuti), non un trasporto indipendente ne' un
salto secco. Il prodotto si ferma a +60 minuti (release 1.3.2.38): oltre +60
non viene pubblicato nulla. I tre lead **ufficiali di verifica** restano
15/30/60 e portano `official: true`; gli altri servono al player e sono
dichiarati come tali. Ogni lead porta il suo `step_min` (passo pubblicato) e
`reliability` dall'affidabilita' MISURATA.

Il JSON porta bbox/risoluzione delle immagini e la legenda in mm/h. Il WebP e'
stato scelto DOPO aver misurato il JSON con i campi grezzi: 15 campi float su
1200x1400 sarebbero ~100 MB per run, le immagini costano ~125 kB in totale
sullo stesso caso (misurato, v. report).

La maschera del dominio e' `valid_mask` del frame SRI piu' recente (la stessa
usata dal resto del motore: -9999 = fuori copertura). Il campo non viene mai
esteso fuori da quella maschera: nessuna geometria inventata sopra il mare.
"""

import datetime as _dt
import json
import math
import os
import tempfile
import warnings

import numpy as np

from . import clock as clock_mod
from . import fetch as fetch_mod
from . import models
from . import nowcast_background as background_mod
from . import nowcast_clouds as clouds_mod
from . import nowcast_cloudtype as cloudtype_mod
from . import nowcast_decay as decay_mod
from . import nowcast_ensemble as ensemble_mod
from . import nowcast_trend as trend_mod
from . import nowcast_stau as stau_mod
from . import orography as orography_mod
try:
    from quality import status_contract as _status_contract
except Exception:  # pragma: no cover - import difensivo
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
    from quality import status_contract as _status_contract

SCHEMA = "meteorisk.nowcast_field/1"
SOURCE = "DPC_SRI"
PRODUCT_TYPE = "SRI"

FRAMES_WANTED = 6               # ultimi 6 fotogrammi (25 minuti di storia)
STEP_MIN = 5                    # cadenza misurata del prodotto SRI (PT5M)
# 12 FRAME A PASSO UNIFORME DI 5 MINUTI FINO A +60 (release 1.3.2.38,
# 2026-12-30): 5,10,...,60. Il prodotto si ferma a +60 minuti per scelta di
# usabilita': oltre +60 il nowcast non e' utilizzabile (richiesta utente del
# 2026-12-30). La 1.3.2.37 pubblicava 18 frame fino a +90; i lead > +60 non
# esistono piu' ne' nel payload ne' come immagini. Restano fuori anche i
# vecchi +120/+150/+180 (rimossi dal 2026-11-26: rapporto d'aspetto p90 delle
# strutture previste 1,65x l'osservato a +120 con il trasporto a 3 km: 5,81
# contro 3,53; 1,91x a +180; a +90 era 1,09x). Il taglio e' dichiarato nel
# payload (`truncation`).
LEADS_MIN = tuple(range(5, 61, 5))
TRUNCATION_MAX_LEAD_MIN = 60
TRUNCATION_ASPECT_LIMIT = 1.5
TRUNCATION_BASIS = "product_horizon_60min_usability"
TRUNCATION_ASPECT_STUDY_BASIS = "aspect_ratio_p90_structures_vs_observed"
TRUNCATION_MEASURED_EXCEEDANCE_LEAD_MIN = 120
TRUNCATION_MEASURED_RATIO_AT_EXCEEDANCE = 1.65
TRUNCATION_MEASURED_RATIO_AT_90 = 1.09
# Passo pubblicato di ogni frame = distanza dal frame precedente.
# 1.3.2.38: uniforme a 5 minuti su 12 lead (5..60).
STEP_MIN_BY_LEAD = {lead: 5 for lead in LEADS_MIN}
# Verifica ufficiale: solo questi tre (invariata rispetto alla 1.3.0.71).
# I frame 5..60 non ufficiali sono per il player e NON entrano nel verdetto.
OFFICIAL_LEADS = (15, 30, 60)
# Oltre questo orizzonte il frame sarebbe etichettato "affidabilita' bassa"
# nel client. Con il troncamento a +60 nessun frame pubblicato lo supera.
LOW_RELIABILITY_OVER_MIN = 60
# RESET A +30 (B3, 1.3.2.22): la finestra di "previsione" del run corrente e'
# +30 min. Oltre, il campo mostrato e' l'aggiornamento dell'osservazione piu'
# recente disponibile (<= valid_time - 30): a ogni nuovo slot SRI il nowcast
# viene ricalcolato e il lead effettivo per lo stesso valid_time scende.
# Misura: work_smallwins/REPORT_SMALLWINS.md (protocollo 2026-12-12, punto 2),
# riassunta in docs/NOWCAST_REANCHOR.md.
REANCHOR_WINDOW_MIN = 30
REANCHOR_POLICY = "latest_available_observation"
REANCHOR_REFERENCE = "docs/NOWCAST_REANCHOR.md"
REANCHOR_MEASURED = {
    "protocol": "work_smallwins/PROTOCOL.md (2026-12-12)",
    "anchors": 20,
    "informative": 19,
    "config": "sm20 produzione 1.3.1.7",
    "metric": "CSI 0.5 mm/h",
    "targets": {
        "45": {"continuous": 0.4019, "reset": 0.6308, "delta": 0.2289,
               "ci90": [0.2057, 0.2585]},
        "60": {"continuous": 0.3148, "reset": 0.4641, "delta": 0.1493,
               "ci90": [0.1317, 0.1678]},
    },
    "note": ("reset = nowcast ricalcolato a T-30 sui 6 frame fino a T-30, "
             "campo al lead 15/30/45/60 per i target +45/+60 (la 1.3.2.37 "
             "riportava anche +75/+90, ora fuori dall'orizzonte di prodotto "
             "+60); verita' = SRI DPC; 19/20 ancore informative (2026-05-22 "
             "senza pioggia osservata)"),
}
FLOW_PAIRS = 3                  # coppie VALIDE usate per il flusso
# INTERVALLI REALI (2026-11-27): la cadenza nominale e' 5 min, ma il codice
# NON deve assumerla. Il moto e' normalizzato all'intervallo di riferimento
# `MOTION_REF_S` usando il dt REALE della coppia; le coppie fuori banda sono
# SCARTATE (non riscalate di nascosto). `PAIR_MAX_CANDIDATES` fa scandire le
# ultime coppie disponibili per sostituire quella anomala con una valida.
MOTION_REF_S = STEP_MIN * 60.0  # 300 s: unita' del vettore u,v
PAIR_DT_BAND_S = (240.0, 360.0)  # 4-6 min: banda dichiarata
PAIR_MAX_CANDIDATES = 6
SPEED_CAP_KMH = 110.0           # sopra: vettore SOSTITUITO dal vicinato
MOTION_FILL_MAX_RADIUS = 10     # px - raggio massimo del riempimento
MOTION_SMOOTH_PX = 3            # mediana 3x3 dentro la pioggia (0 = spenta)
# C3 (1.3.1.7): MOTO A SCALA GRANDE (`sm20`). L'ablazione del protocollo
# `work_variants/PROTOCOL.md` (2026-12-11, 8 ancore informate) ha misurato che
# l'ingrediente attivo e' il SOLO smoothing del moto a 20 px (gaussiana
# sigma 8, convoluzione normalizzata sulla maschera di pioggia), NON i pesi
# 5/10/20 (non validati come tali e qui NON introdotti):
#   +30: CSI5 +0,0253, FSS15 +0,0733;
#   +60: CSI5 +0,0078, FSS15 +0,1394;
#   centroide +60: 57,7 -> 20,4 km (11-20), 41,8 -> 11,3 km (06-21).
# A +90 il CSI5 cala di -0,008: il moto a scala grande si applica SOLO ai
# lead <= +60; oltre si torna al moto denso di produzione.
MOTION_SCALE = "sm20"
MOTION_SCALE_MODES = ("sm20", "off")
MOTION_SCALE_SMOOTHING_PX = 20       # livello nominale (5/10/20 px di STEPS)
MOTION_SCALE_SIGMA_PX = 8.0          # 20 px nominali -> gaussiana sigma 8
MOTION_SCALE_MAX_LEAD_MIN = 60       # sm20 pieno fino a +60
# F2 (1.3.2.37): NIENTE SALTO a +65. Il moto passa da sm20 a denso con un
# blend LINEARE sui lead [start, end] (default 60..80): fino a +60 sm20
# pieno (skill invariata), a +65 peso denso 1/4, +70 1/2, +75 3/4, +80 1.
# Oltre +80 resta il moto denso (a +90 identico alla 1.3.2.36). [60, 60] =
# vecchio switch netto (A/B).
MOTION_SCALE_BLEND_LEADS = (60.0, 80.0)
MOTION_SCALE_BASIS = "work_variants/PROTOCOL.md addendum 2026-12-11"
MOTION_SCALE_METHOD = "gaussian_normalized_on_rain_mask"
# Il campo sm20 e' liscio a 8 px: la proiezione divergence-free a 100 km,
# tarata sul moto denso, ne cancella il segnale (misurato: il guadagno C3
# sparisce, +0,0001 CSI5 a +30). Per il solo campo sm20 la proiezione e' a
# 20 km: rimuove la divergenza di cella e conserva il moto a scala grande.
# A/B sulla stessa ancora: CSI5@30 +0,0231 (vs +0,0000 con 100 km), aspetto
# p90@60 2,47 contro 2,45 osservato. Il campo denso (> +60) resta a 100 km.
MOTION_SCALE_DIVERGENCE_SIGMA_KM = 35.0   # F3 (1.3.2.37): 20 -> 35 km (A/B)
# Monitor del bias di frequenza a 5 mm/h: (H+F)/(H+M) pooled sulle righe
# VERIFICATE della serie operativa (`nowcast_verification.json`, 7 giorni).
# La misura C3 dava 1,13 a +60; sopra 1,2 il run logga un warning.
MOTION_SCALE_BIAS_LIMIT = 1.2
MOTION_SCALE_BIAS_THRESHOLD_MMH = 5.0
MOTION_SCALE_BIAS_LEADS = (15, 30, 60)
RAIN_MIN_MMH = 0.05             # sotto: nessuna pioggia disegnata (0.0 e' valido)
DOMAIN_MASK_SOURCE = "latest_sri_valid_mask"
# 1.3.0.95 - ASSET DELLA MASCHERA. La `valid_mask` del frame SRI piu' recente
# era gia' calcolata in memoria ma non pubblicata: il payload portava solo la
# STRINGA `latest_sri_valid_mask` e nessun file esisteva su main (zero
# `*valid_mask*`). Qui la si scrive come PNG 1-bit sulla STESSA griglia
# EPSG:3857 dei WebP del nowcast (`_output_grid`), con polarita' dichiarata
# bianco = coperto. Il client la usa per forare il tratteggio SOLO dove il
# dato esiste davvero (non la geometria statica dei 26 siti).
COVERAGE_MASK_NAME = "nowcast_coverage_mask.png"
COVERAGE_MASK_MAX_BYTES = 100 * 1024       # soglia dichiarata
COVERAGE_MASK_SCALES = (1, 2, 4)           # px di griglia per px di PNG
COVERAGE_MASK_ENCODING = "1bit_png"
COVERAGE_MASK_POLARITY = "white=covered"
MOTION = "optical_flow"
MOTION_ALGORITHM = "lucas_kanade_pyramidal"
# ESTENSIONE DEL MOTO A TUTTO IL DOMINIO (fix del "muro", 2026-11-25).
# Il trasporto campiona il campo NEL PUNTO DI ARRIVO (`_warp(out, -u, -v)`):
# un vettore 0 fuori dall'eco congela il bordo d'attacco e cancella ogni eco
# piu' piccola dello spostamento (misurato: area al 65% a +60 min, fronte
# fermo a +0,0 km). Il moto viene quindi esteso al pixel VALIDO PIU' VICINO e
# poi levigato (la divergenza del campo esteso duplica massa nel
# ricampionamento: senza smoothing +14% in 60 min). La maschera del dominio
# resta applicata SOLO all'output, non al moto.
MOTION_EXTEND_SIGMA_PX = 25
MOTION_EXTEND_METHOD = "nearest_valid_gaussian"
# TARATURA DICHIARATA (NON una calibrazione): il flusso ottico misura la
# velocita' del PATTERN, piu' alta di quella della massa. Su 3 ancore reali
# (2026-11-24T19:55Z, 2026-11-25T09:30Z, 2026-11-25T15:00Z) lo spostamento
# misurato del centroide e' 25-33% sotto il vettore stimato; il fattore 0,8 e'
# stato fissato SU QUELLE 3 ANCORE e poi confermato sui 24 casi del backtest
# (12 giornate x 2 ancore, campione DISGIUNTO): CSI@60 0,4108 -> 0,4228,
# FAR@60 0,348 -> 0,335. Non e' una calibrazione fisica: un fattore unico per
# tutti i regimi. Da rivedere quando ci sara' un campione piu' ampio.
MOTION_SPEED_FACTOR = 0.8
# REGOLARIZZAZIONE DEL MOTO (2026-11-26): la componente divergente del flusso
# ottico a piccola scala NON e' un moto misurato, e' l'effetto combinato di
# crescita/decadimento e rumore della stima. Applicata al trasporto, deforma
# il campo in modo non rigido: misurato sull'ancora 2026-11-26T17:35Z, una
# cella con aspetto 3,12 a +15 diventa 5,98 a +60 (area 841 -> 1265 px) con
# divergenza mediana +0,021 per passo e p95 +0,076 (fattore d'area 1,25-1,90
# in 60 min). La regolarizzazione proietta il campo sulla parte
# DIVERGENCE-FREE (Helmholtz) e reinserisce solo la divergenza a scala
# >= `MOTION_DIVERGENCE_SIGMA_KM`: la traslazione e la rotazione restano, la
# deformazione a scala di cella sparisce. A/B su 3 ancore reali:
# aspetto@60 3,22 -> 2,25 (osservato 2,31), CSI@2 0,360 -> 0,361,
# CSI@5 0,223 -> 0,261. Sulla cometa del 17:35Z: aspetto 5,98 -> 3,23,
# area 1265 -> 872 (l'input a +15 era 841), CSI@2 0,221 -> 0,208.
# E' una regolarizzazione NUMERICA dichiarata, non una legge fisica: la
# divergenza a scala sinottica resta nel campo.
MOTION_DIVERGENCE_SIGMA_KM = 100.0
MOTION_DIVERGENCE_PAD_PX = 128
MOTION_DIVERGENCE_TAPER_PX = 60
MOTION_DIVERGENCE_METHOD = "helmholtz_divergence_free_lowpass"
# TRASPORTO A 3 KM (2026-11-26): il trasporto per pixel a 1 km applicato al
# raster produce bordi frastagliati e, ai lead lunghi, strutture a nastro.
# Il campo e il moto vengono mediati su blocchi 3x3 (3 km), trasportati a
# quella risoluzione e riportati a 1 km con interpolazione bilineare.
# A/B sullo stesso caso (2026-11-26T13:25Z): CSI@30 0,5718 -> 0,5871,
# CSI@60 0,4517 -> 0,4596, aspetto p90 a +60 4,58 -> 3,30 (osservato 3,45).
# 0 = spento (trasporto per pixel, A/B).
TRANSPORT_COARSE_FACTOR = 1   # C: nessuna riduzione a blocchi (dettaglio)
TRANSPORT_COARSE_METHOD = "block_mean_warp_upsample_bilinear"
# RIPRISTINO HF (2026-11-26): il trasporto a 3 km perde dettaglio fine.
# Un unsharp deterministico riporta la varianza alto-pass (<~4 px) al
# 70% di quella dell'analisi con crescita 20% su 90 min: NIENTE rumore,
# quindi niente stipple e niente pioggia creata dal nulla. Misurato sul
# caso 2026-11-26T13:25Z con il codice di produzione:
# HF 0,108/0,109/0,111/0,114 a +15/+30/+60/+90 (crescente), CSI@30 0,5517,
# CSI@60 0,4332. La variante stocastica (rumore STEPS moltiplicativo) e'
# stata scartata: produceva un retino da Nyquist visibile.
HF_RESTORE_SIGMA_PX = 4.0
HF_RESTORE_LEVEL = 0.70
HF_RESTORE_GROWTH_PER_90MIN = 0.20
HF_RESTORE_METHOD = "deterministic_unsharp_to_analysis_hf"

OUTPUT_CRS = "EPSG:3857"
OUTPUT_RES_M = 1500             # risoluzione delle immagini (misurata: v. report)
WEBP_QUALITY = 80
IMAGE_NAMES = {lead: "nowcast_lead%03d.webp" % lead for lead in LEADS_MIN}
VERIFICATION_FILE = "nowcast_verification.json"
# Affidabilita' per orizzonte: MISURATA dal backtest
# `scripts/validation/nowcast_reliability_backtest.py` e scritta accanto al
# nowcast. Il motore la incorpora in `nowcast.json` (reliability_by_lead) senza
# ricalcolare nulla: un file assente -> null con motivo, niente numeri inventati.
RELIABILITY_FILE = "nowcast_reliability.json"

# Legenda (mm/h -> colore) A FASCE (1.3.2.36, 2026-12-30).
# PERCHE': con la rampa continua 0,15..1,5 il 51-60% dei pixel bagnati stava
# in 0,15-0,5 mm/h (alpha 10-94/255, RGB piatto (0,85,136)): un velo
# bluastro senza contorni; il +5 full-alpha rendeva opachi TUTTI i pixel
# >0 (28.898 px contro 4.424 km2 >=0,5). Ora:
#   - soglia di disegno 0,5 mm/h: sotto -> trasparente (alpha 0, RGB 0);
#   - fasce DISCRETE (colore costante in [soglia_i, soglia_{i+1})) leggibili
#     a 0,5 / 1 / 2 / 5 / 10 / 20 / 50 / 100 mm/h;
#   - alpha 165/235 (70%) nella fascia 0,5-1 mm/h, PIENO (235/255) da 1 mm/h;
#   - 0,5 e 2 mm/h sono gradazioni coerenti della rampa DPC_SRI_STOPS
#     (1 -> (0,85,136), 5 -> (0,163,224)): 0,5 piu' scuro, 2 intermedio.
# La lista va nel JSON (`legend`) e il client la usa per legenda e
# decodifica: previsto e osservato restano confrontabili.
PALETTE = (
    (0.3, (0, 40, 80)),
    (0.5, (0, 55, 100)),
    (1.0, (0, 85, 136)),
    (2.0, (0, 124, 180)),
    (5.0, (0, 163, 224)),
    (10.0, (136, 221, 238)),
    (20.0, (255, 238, 0)),
    (50.0, (255, 170, 0)),
    (100.0, (193, 0, 0)),
)
# ALPHA A FASCE (1.3.2.37): 0 sotto 0,3; 70 (27%) in 0,3-0,5 (traccia
# leggera del ponte fra lobi), 165 (70%) in 0,5-1; 235 da 1. Non si torna al
# velo 0,15-0,5: la fascia 0,3-0,5 e' visibile solo dove il campo NUMERICO
# supera 0,3 e il campo numerico non viene toccato.
ALPHA_FLOOR_MMH = 0.3           # sotto: trasparente
ALPHA_VEIL_MMH = 0.5            # da qui: fascia 0,5-1 (alpha 165)
ALPHA_VEIL_ALPHA = 70           # alpha della fascia 0,3-0,5 (27% di 235)
ALPHA_LOW_MMH = 1.0             # da qui in su alpha pieno (235/255)
ALPHA_LOW_ALPHA = 165           # alpha della fascia 0,5-1 mm/h (70% di 235)
ALPHA_FULL_MMH = 1.0            # alias storico: alpha pieno da 1 mm/h
ALPHA_MAX = 235

# Soglie di valutazione (CSI/POD/FAR) e regola di decisione dichiarata.
VERIFY_THRESHOLDS_MMH = (0.5, 2.0, 5.0)
VERIFY_DECISION_LEADS = (15, 30, 60)
VERIFY_DECISION_THRESHOLDS = (0.5, 2.0)
VERIFY_MIN_CASES = 5            # sotto: beats_persistence = null
VERIFY_PUBLISH_MIN_CASES = 20   # sotto: nessun punteggio pubblicato
VERIFY_MIN_RAIN_PIXELS = 10000  # pixel di pioggia osservata accumulati

LIMITS = (
    "Trasporto puro: nessuna crescita/decadimento fisico dell'intensita'. Il "
    "flusso ottico stima il moto a 2 km; il trasporto avviene su una griglia "
    "di 3 km (media a blocchi) e viene riportato a 1 km, per non produrre "
    "bordi frastagliati e nastri. Il dettaglio fine (<4 km) viene ripristinato "
    "con un unsharp DETERMINISTICO alla varianza alto-pass dell'analisi: non "
    "e' rumore e non crea pioggia dove il trasporto e' asciutto. Il nowcast "
    "si ferma a +60 minuti (orizzonte di prodotto, 1.3.2.38): oltre +60 non "
    "viene pubblicato nulla. Lo studio del rapporto d'aspetto delle strutture "
    "supera 1,5x l'osservato a +120 (misurato 1,65x, 1,73x nella misura "
    "precedente; a +90 era 1,09x): il taglio a +60 e' piu' conservativo ed e' "
    "una scelta di usabilita' dichiarata. Il moto e' regolarizzato "
    "togliendo la componente divergente sotto 100 km (Helmholtz + low-pass): "
    "traslazione e rotazione restano, la deformazione a scala di cella no. La "
    "massa totale non cresce (la crescita numerica del ricampionamento viene "
    "rimossa; il decadimento reale non e' modellato). La maschera e' quella "
    "del dominio radar: fuori non viene disegnato nulla."
)


# ---------------------------------------------------------------------------
# utilita' di base
# ---------------------------------------------------------------------------
def reanchor_window_min(config):
    """Finestra (min) entro cui il frame e' una previsione del run corrente."""
    raw = (config or {}).get("nowcast_reanchor_window_min")
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return REANCHOR_WINDOW_MIN
    return val if val > 0 else REANCHOR_WINDOW_MIN


def reanchor_payload(leads, anchor_ms, window_min):
    """Blocco `reanchor` del payload: regola + misure dichiarate."""
    seq = [int(l) for l in (leads or [])]
    return {
        "window_min": int(window_min),
        "applied": True,
        "policy": REANCHOR_POLICY,
        "anchor": _iso(anchor_ms) if anchor_ms is not None else None,
        "standard_leads": [l for l in seq if l <= window_min],
        "reanchored_leads": [l for l in seq if l > window_min],
        "rule": (
            "lead <= window_min: previsione dal run corrente (ancora = "
            "source_slot). lead > window_min: il campo mostrato e' "
            "l'aggiornamento dell'osservazione piu' recente disponibile "
            "(<= valid_time - window_min); a ogni nuovo slot SRI (5 min) il "
            "nowcast viene ricalcolato e il lead effettivo per lo stesso "
            "valid_time scende. anchored_at = ancora del campo mostrato; "
            "reset_anchor_at = valid_time - window_min (l'osservazione a cui "
            "l'orario sara' ri-ancorato quando sara' disponibile)."),
        "measured": dict(REANCHOR_MEASURED),
        "reference": REANCHOR_REFERENCE,
    }


def _iso(ms):
    if ms is None:
        return None
    return _dt.datetime.fromtimestamp(int(ms) / 1000.0,
                                      _dt.timezone.utc).strftime(
                                          "%Y-%m-%dT%H:%M:%SZ")


def _domain_mask_unavailable(reason):
    """Blocco `domain_mask` ONESTO quando l'asset non c'e' (1.3.0.95).

    Il client distingue l'oggetto (usa il PNG) dalla vecchia stringa (fallback
    geometrico). `available:false` + `null_reason` dicono perche' non c'e'.
    """
    return {
        "available": False,
        "source": DOMAIN_MASK_SOURCE,
        "file": None,
        "null_reason": str(reason),
    }


def _atomic_write_text(path, text):
    """Scrittura atomica (tmp nella stessa dir + os.replace), JSON validato."""
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    json.loads(text)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".nowcast-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _rain_array(rd):
    """(campo float32 con 0 fuori dominio, maschera dominio bool).

    SRI: 0.0 = assenza di pioggia VALIDA, -9999 = fuori copertura. Il dominio
    e' esattamente `valid_mask` (la maschera gia' usata dal resto del motore):
    qui non si aggiunge nessuna geometria."""
    data = np.asarray(rd.data, dtype=np.float32)
    valid = np.asarray(rd.valid_mask, dtype=bool)
    out = np.where(valid, data, 0.0).astype(np.float32)
    out[~np.isfinite(out)] = 0.0
    np.maximum(out, 0.0, out=out)
    return out, valid


def _intensity(field):
    """Trasformazione per il flusso ottico: sqrt(mm/h).

    La pioggia e' molto asimmetrica (0.05 .. 70 mm/h): la radice comprime il
    range e mantiene il contrasto sui nuclei deboli, senza inventare valori.
    """
    return np.sqrt(field, dtype=np.float32)


# ---------------------------------------------------------------------------
# flusso ottico denso (Lucas-Kanade piramidale)
# ---------------------------------------------------------------------------
def _downsample(a, w):
    """Media 2x2 pesata sui pixel validi -> (array, maschera)."""
    h, wd = a.shape
    H = (h // 2) * 2
    W = (wd // 2) * 2
    if H < 2 or W < 2:
        return a, w
    aa = a[:H, :W].reshape(H // 2, 2, W // 2, 2)
    ww = w[:H, :W].reshape(H // 2, 2, W // 2, 2).astype(np.float32)
    num = (aa * ww).sum(axis=(1, 3), dtype=np.float32)
    den = ww.sum(axis=(1, 3), dtype=np.float32)
    out = np.zeros_like(num, dtype=np.float32)
    np.divide(num, den, out=out, where=den > 0)
    return out, den > 0.5


def _gauss(a, sigma):
    from scipy import ndimage
    return ndimage.gaussian_filter(a, sigma, mode="nearest", truncate=3.0)


def _warp(a, u, v, order=1, prefilter=True):
    """Campionamento di `a` in (r+v, c+u). Ritorna (out, inside).

    `order=1` e' il bilineare usato dal flusso ottico (combinazione convessa:
    nessun overshoot). `order=3` e' il cubico, disponibile per il trasporto
    a spostamento composto (una sola interpolazione per lead).
    `prefilter=False` quando `a` sono gia' i coefficienti di spline: il
    pre-filtro si fa UNA volta per tutti i lead (misurato: 15 campionamenti
    cubici 10,9 s -> 8,5 s sull'intera griglia DPC)."""
    from scipy import ndimage
    h, w = a.shape
    rr = np.arange(h, dtype=np.float32)[:, None] + v
    cc = np.arange(w, dtype=np.float32)[None, :] + u
    out = ndimage.map_coordinates(a, [rr, cc], order=int(order),
                                  mode="constant", cval=0.0,
                                  prefilter=bool(prefilter)).astype(np.float32)
    if int(order) > 1:
        # il cubico ha lobi negativi: un'intensita' negativa non esiste.
        np.maximum(out, 0.0, out=out)
    inside = (rr >= 0) & (rr <= h - 1) & (cc >= 0) & (cc <= w - 1)
    return out, inside


def _lk_level(i0, i1, valid, u, v, sigma, iters, max_inc):
    """Un livello della piramide: itera Lucas-Kanade con warp incrementale."""
    u = u.copy()
    v = v.copy()
    gy, gx = np.gradient(i0)
    for _ in range(int(iters)):
        i1w, inside = _warp(i1, u, v)
        vw, _ = _warp(valid.astype(np.float32), u, v)
        ok = valid & inside & (vw > 0.99)
        it = (i1w - i0) * ok
        gxx = _gauss((gx * gx) * ok, sigma)
        gyy = _gauss((gy * gy) * ok, sigma)
        gxy = _gauss((gx * gy) * ok, sigma)
        gxt = _gauss((gx * it), sigma)
        gyt = _gauss((gy * it), sigma)
        det = gxx * gyy - gxy * gxy
        good = det > 1e-6
        du = np.zeros_like(det, dtype=np.float32)
        dv = np.zeros_like(det, dtype=np.float32)
        np.divide(-(gyy * gxt - gxy * gyt), det, out=du, where=good)
        np.divide(-(gxx * gyt - gxy * gxt), det, out=dv, where=good)
        np.clip(du, -max_inc, max_inc, out=du)
        np.clip(dv, -max_inc, max_inc, out=dv)
        u += du
        v += dv
    return u, v


def _upsample_flow(u, v, shape):
    """Riporta (u, v) alla forma `shape` (bilineare), SCALANDO i valori.

    Il vettore e' espresso in PIXEL della griglia corrente: passando a una
    griglia piu' fine lo stesso spostamento fisico vale `ratio` volte piu'
    pixel. Senza questo fattore il moto risulta diviso per 4 (misurato sul
    test sintetico: 6 px -> 1,45 px)."""
    from scipy import ndimage
    sy = float(shape[0]) / u.shape[0]
    sx = float(shape[1]) / u.shape[1]
    uu = ndimage.zoom(u, (sy, sx), order=1, mode="nearest") * np.float32(sx)
    vv = ndimage.zoom(v, (sy, sx), order=1, mode="nearest") * np.float32(sy)
    # ritaglio/padding esatto (zoom puo' sbagliare di 1 px per arrotondamento)
    out = []
    for a in (uu, vv):
        b = np.zeros(shape, dtype=np.float32)
        h = min(shape[0], a.shape[0])
        w = min(shape[1], a.shape[1])
        b[:h, :w] = a[:h, :w]
        out.append(b)
    return out[0], out[1]


def estimate_flow(prev, curr, valid, smooth_sigma=2.0):
    """Flusso denso (u, v) in PIXEL per frame da `prev` a `curr`.

    `prev`/`curr` sono campi mm/h (non negativi); `valid` il dominio comune.
    Ritorna (u, v) float32 alla risoluzione piena. Zero dove il dato non
    permette una stima (nessun gradiente / fuori dominio): nessun vettore
    inventato.
    """
    i0 = _intensity(prev)
    i1 = _intensity(curr)
    # piramide 4x, 2x (il livello pieno non serve: il campo e' liscio a 1 km)
    levels = []
    a0, a1, mask = i0, i1, np.asarray(valid, dtype=bool)
    for _ in range(2):
        a0, m0 = _downsample(a0, mask)
        a1, m1 = _downsample(a1, mask)
        mask = m0 & m1
        levels.append((a0, a1, mask))
    # levels: [quarter, half] (dal piu' grossolano al piu' fine)
    a0c, a1c, wc = levels[0]
    u = np.zeros_like(a0c, dtype=np.float32)
    v = np.zeros_like(a0c, dtype=np.float32)
    u, v = _lk_level(a0c, a1c, wc, u, v, sigma=4.0, iters=8, max_inc=2.0)
    a0h, a1h, wh = levels[1]
    u, v = _upsample_flow(u, v, a0h.shape)
    u, v = _lk_level(a0h, a1h, wh, u, v, sigma=3.0, iters=5, max_inc=1.5)
    u, v = _upsample_flow(u, v, prev.shape)
    if smooth_sigma:
        u = _gauss(u, float(smooth_sigma))
        v = _gauss(v, float(smooth_sigma))
    u = np.where(valid, u, 0.0).astype(np.float32)
    v = np.where(valid, v, 0.0).astype(np.float32)
    return u, v


def _median_stack(arrays):
    """Mediana per componente su una lista di array (robusta a 1 coppia).

    Tenuta per compatibilita': il moto usa `_nan_median_stack`, che ignora le
    non-stime invece di farle votare 0."""
    if len(arrays) == 1:
        return arrays[0]
    return np.median(np.stack(arrays, axis=0), axis=0).astype(np.float32)


def _nan_median_stack(arrays):
    """Mediana per componente con le non-stime come NaN.

    Il risultato e' NaN solo se TUTTE le coppie mancano: e' il marcatore
    "vettore mancante" (da riempire), NON uno zero (che ferma la pioggia)."""
    if len(arrays) == 1:
        return np.asarray(arrays[0], dtype=np.float32).copy()
    stack = np.stack([np.asarray(a, dtype=np.float32) for a in arrays], axis=0)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        med = np.nanmedian(stack, axis=0)
    return med.astype(np.float32)


def estimate_motion(frames, warnings, band_s=None, ref_s=None,
                    max_pairs=None, max_candidates=None):
    """Moto (u, v) normalizzato a `ref_s` usando il dt REALE di ogni coppia.

    Le coppie con dt fuori dalla banda dichiarata (`band_s`, default 4-6 min)
    vengono SCARTATE, non riscalate: un intervallo anomalo non e' un moto noto
    a meta'. Si scandiscono fino a `max_candidates` coppie recenti e si tengono
    le ultime `max_pairs` VALIDE, cosi' un buco non azzera il moto.

    Una coppia che non riesce a stimare un vettore vale NaN (non 0): la
    mediana di (0, 0, x) sarebbe 0 e il pixel non si muoverebbe mai. Il
    risultato e' NaN dove NESSUNA coppia ha una stima; il riempimento dal
    vicinato lo fa `compute` con `fill_motion`, sulla maschera di pioggia.
    """
    band = tuple(band_s or PAIR_DT_BAND_S)
    if len(band) != 2:
        band = PAIR_DT_BAND_S
    band = (float(min(band)), float(max(band)))
    ref = float(ref_s if ref_s is not None else MOTION_REF_S)
    want = int(max_pairs if max_pairs is not None else FLOW_PAIRS)
    cand = int(max_candidates if max_candidates is not None
               else PAIR_MAX_CANDIDATES)
    cand = max(1, min(cand, len(frames) - 1))
    us, vs, used, dts = [], [], 0, []
    discarded = 0
    for k in range(1, cand + 1):
        prev, vprev, tprev = frames[-1 - k]
        curr, vcurr, tcurr = frames[-k]
        dt_s = (int(tcurr) - int(tprev)) / 1000.0
        if dt_s < band[0] or dt_s > band[1]:
            # buco o passo anomalo: la coppia NON si assume a 5 min
            warnings.append(
                "nowcast: coppia a {:.0f} s scartata (banda {:.0f}-{:.0f} s)"
                .format(dt_s, band[0], band[1]))
            discarded += 1
            continue
        both = vprev & vcurr
        # il flusso si stima dove almeno uno dei due frame ha pioggia:
        # sulle aree secche il gradiente e' nullo e non c'e' nulla da muovere.
        texture = both & ((prev > 0.02) | (curr > 0.02))
        if float(texture.sum()) < 50:
            warnings.append("nowcast: coppia senza pioggia, esclusa dal moto")
            discarded += 1
            continue
        u, v = estimate_flow(prev, curr, texture)
        # non-stima = NaN; in pioggia il moto vero non e' mai 0 e lo 0
        # fermerebbe l'eco (era il 71% dei pixel fermi misurati il 24/11).
        measured = np.isfinite(u) & np.isfinite(v) & ((u != 0.0) | (v != 0.0))
        # normalizza all'intervallo di RIFERIMENTO (300 s) col dt REALE
        scale = ref / float(dt_s)
        us.append(np.where(measured, u * scale, np.nan).astype(np.float32))
        vs.append(np.where(measured, v * scale, np.nan).astype(np.float32))
        dts.append(dt_s)
        used += 1
        if used >= want:
            break
    if not used:
        warnings.append("nowcast: nessuna coppia nella banda {:.0f}-{:.0f} s"
                        .format(band[0], band[1]))
        return None
    return {
        "u": _nan_median_stack(us),
        "v": _nan_median_stack(vs),
        "pairs": used,
        "pair_dt_s": sorted(set(dts)),
        "pairs_discarded": discarded,
        "pair_dt_band_s": [band[0], band[1]],
        "reference_s": ref,
        "algorithm": MOTION_ALGORITHM,
    }


# ---------------------------------------------------------------------------
# cap 110 km/h e trasporto semi-Lagrangiano
# ---------------------------------------------------------------------------
def pixel_speed_kmh(u, v, pixel_km, step_s):
    """Modulo della velocita' (km/h) di un vettore in pixel/step."""
    px_km = np.hypot(np.asarray(u, dtype=np.float32),
                     np.asarray(v, dtype=np.float32)) * float(pixel_km)
    return px_km * 3600.0 / float(step_s)


def _window_median(u, v, rows, cols, size):
    """Mediana nan-aware di (u, v) nella finestra size x size attorno a
    (rows, cols). NaN dove la finestra non contiene nessun valore finito."""
    k = int(size) // 2
    out = []
    for a in (u, v):
        ap = np.pad(np.asarray(a, dtype=np.float32), k, mode="constant",
                    constant_values=np.nan)
        vals = [ap[rows + dy, cols + dx]
                for dy in range(int(size)) for dx in range(int(size))]
        stack = np.stack(vals, axis=0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            out.append(np.nanmedian(stack, axis=0).astype(np.float32))
    return out[0], out[1]


def fill_motion(u, v, missing, valid, max_radius=MOTION_FILL_MAX_RADIUS):
    """Riempie `missing` con la MEDIANA del vicinato di `valid`.

    Il raggio cresce di 1 px per passo fino a `max_radius` (~10 px). I pixel
    che restano senza nessun vicino valido diventano NaN (marcatore
    "mancante"), NON 0: lo zero fermerebbe la pioggia e non e' distinguibile
    da un moto nullo. Ritorna (u, v, {"filled", "unfilled"})."""
    u = np.array(u, dtype=np.float32, copy=True)
    v = np.array(v, dtype=np.float32, copy=True)
    known = np.asarray(valid, dtype=bool) & np.isfinite(u) & np.isfinite(v)
    todo = np.asarray(missing, dtype=bool).copy() & ~known
    filled = 0
    radius = 1
    while todo.any() and radius <= int(max_radius):
        rr, cc = np.nonzero(todo)
        if rr.size == 0:
            break
        mu, mv = _window_median(np.where(known, u, np.nan),
                                np.where(known, v, np.nan), rr, cc,
                                2 * radius + 1)
        ok = np.isfinite(mu) & np.isfinite(mv)
        if ok.any():
            u[rr[ok], cc[ok]] = mu[ok]
            v[rr[ok], cc[ok]] = mv[ok]
            got = np.zeros(todo.shape, dtype=bool)
            got[rr[ok], cc[ok]] = True
            known |= got
            todo &= ~got
            filled += int(ok.sum())
        radius += 1
    if todo.any():
        u[todo] = np.nan
        v[todo] = np.nan
    return u, v, {"filled": filled, "unfilled": int(todo.sum())}


def cap_and_replace(u, v, pixel_km, step_s, cap_kmh=SPEED_CAP_KMH, rain=None):
    """Vettori sopra `cap_kmh` -> MEDIANA del vicinato (non 0).

    `rain` limita i vicini accettati ai pixel che trasportano pioggia: un
    vettore sopra cap sul bordo dell'eco non viene "aggiustato" con lo zero
    di un'area secca. I pixel sopra cap senza nessun vicino valido restano
    NaN (il chiamante li conta e li dichiara). Ritorna
    (u, v, {"over_cap", "replaced", "unfilled", "over_mask"})."""
    u = np.asarray(u, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    speed = pixel_speed_kmh(u, v, pixel_km, step_s)
    finite = np.isfinite(u) & np.isfinite(v)
    over = finite & (speed > float(cap_kmh))
    info = {"over_cap": int(over.sum()), "replaced": 0, "unfilled": 0,
            "over_mask": over}
    if not info["over_cap"]:
        return u, v, info
    valid = finite & ~over & ((u != 0.0) | (v != 0.0))
    if rain is not None:
        valid = valid & np.asarray(rain, dtype=bool)
    cu, cv, fill = fill_motion(u, v, missing=over, valid=valid)
    info["replaced"] = int(fill["filled"])
    info["unfilled"] = int(fill["unfilled"])
    return cu, cv, info


def cap_speed(u, v, pixel_km, step_s, cap_kmh=SPEED_CAP_KMH):
    """Compatibilita': sostituisce i vettori sopra cap e ritorna
    (u, v, n_over_cap). 0 solo se non esiste nessun vicino valido.

    `n_over_cap` e' il numero di vettori che superavano il cap (non piu'
    "azzerati": il nome del vecchio contatore resta nel JSON per i lettori)."""
    cu, cv, info = cap_and_replace(u, v, pixel_km, step_s, cap_kmh)
    return (np.nan_to_num(cu, nan=0.0), np.nan_to_num(cv, nan=0.0),
            info["over_cap"])


def semi_lagrangian(field, u, v, steps, domain):
    """Trasporto puro: `field(x) <- field(x - u)` per `steps` passi.

    Il campionamento e' bilineare (combinazione convessa: nessun overshoot) e
    il risultato fuori dominio e' 0. Nessun termine di crescita/decadimento."""
    out = np.asarray(field, dtype=np.float32).copy()
    for _ in range(int(steps)):
        smp, inside = _warp(out, -u, -v)
        out = np.where(inside & domain, smp, 0.0).astype(np.float32)
    return out


# ---------------------------------------------------------------------------
# ingresso: ultimi 6 fotogrammi SRI
# ---------------------------------------------------------------------------
def frames_from_bundle(bundle):
    """Raster SRI (slot, campo, maschera) gia' scaricati dal bundle DPC.

    `fetch.fetch_product_bundle` trattiene SRI su TUTTI gli slot
    (`retain_non_reference`): qui non si scarica nulla. Un bundle senza SRI
    (fase 2 disabilitata/fallita) ritorna [] e il chiamante fa il fallback.
    """
    bundle = bundle or {}
    entries = bundle.get("entries") or {}
    out = {}
    for slot, by_name in entries.items():
        e = (by_name or {}).get("sri")
        rd = (e or {}).get("raster")
        if rd is None:
            continue
        data, valid = _rain_array(rd)
        ts = int(rd.time_ms if rd.time_ms is not None else slot)
        out[ts] = (data, valid, slot)
    frames = []
    for ts in sorted(out):
        data, valid, slot = out[ts]
        frames.append((data, valid, ts))
    return frames[-FRAMES_WANTED:]


def fetch_sri_frames(config, clock, warnings):
    """Fallback: ultimi 6 SRI con il downloader ESISTENTE del motore.

    Passa da `fetch.fetch_frames` -> `source_dpc.get_latest_product` /
    `download_product`: nessun secondo downloader. Non solleva: un guasto di
    rete e' `[]` + warning (il modulo scrive available:false)."""
    period_s = int((config.get("source") or {}).get("period_s") or 300)
    try:
        rasters, fwarn, _ts = fetch_mod.fetch_frames(
            config, product=PRODUCT_TYPE, max_frames=FRAMES_WANTED,
            anchor_ms=clock.anchor_ms(period_s))
    except models.SourceError as exc:
        warnings.append(f"nowcast: SRI fetch failed ({exc})")
        return []
    except Exception as exc:                    # rete/parsing imprevisto
        warnings.append("nowcast: SRI fetch failed ({}:{})".format(
            exc.__class__.__name__, exc))
        return []
    warnings.extend(w for w in (fwarn or []) if w)
    frames = []
    for rd in rasters:
        data, valid = _rain_array(rd)
        frames.append((data, valid, int(rd.time_ms)))
    frames.sort(key=lambda f: f[2])
    return frames[-FRAMES_WANTED:]


def collect_frames(bundle, config, clock, warnings):
    """(frames, origine). Prima il bundle (costo zero), poi il fallback."""
    frames = frames_from_bundle(getattr(bundle, "dpc_bundle", None))
    if len(frames) >= 3:
        return frames, "dpc_bundle"
    fallback = fetch_sri_frames(config, clock, warnings)
    if len(fallback) > len(frames):
        return fallback, "fetch_frames"
    return frames, "dpc_bundle"


# ---------------------------------------------------------------------------
# griglia: riproiezione EPSG:3857 + immagini
# ---------------------------------------------------------------------------
def _output_grid(rd, res_m=OUTPUT_RES_M):
    """Griglia EPSG:3857 (rettangolo) che contiene il dominio del raster.

    Il GeoTIFF SRI e' una Transverse Mercator: i suoi bordi NON sono un
    rettangolo lon/lat (misurato: 14 gradi di larghezza a sud, 16 a nord).
    Un overlay Leaflet con un bbox lon/lat sarebbe sbagliato di decine di km,
    quindi le immagini sono riproiettate in Mercator e il JSON dichiara bounds
    e risoluzione in EPSG:3857."""
    from pyproj import Transformer
    from rasterio.transform import from_origin

    rows, cols = int(rd.rows), int(rd.cols)
    # non bastano i 4 angoli: in Transverse Mercator i meridiani sono curvi e
    # il bordo puo' sporgere di qualche pixel a meta' lato. Si campionano i
    # bordi ogni 5% (84 punti) per un envelope corretto.
    pts = []
    for i in range(21):
        r = (rows - 1) * i / 20.0
        c = (cols - 1) * i / 20.0
        pts.extend([(r, 0), (r, cols - 1), (0, c), (rows - 1, c)])
    lonlat = [rd.pixel_to_lonlat(r, c) for r, c in pts]
    tr = Transformer.from_crs("EPSG:4326", OUTPUT_CRS, always_xy=True)
    xs, ys = tr.transform([p[0] for p in lonlat], [p[1] for p in lonlat])
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    res = float(res_m)
    width = max(1, int(math.ceil((maxx - minx) / res)))
    height = max(1, int(math.ceil((maxy - miny) / res)))
    dst_transform = from_origin(minx, maxy, res, res)
    return {
        "crs": OUTPUT_CRS,
        "bounds": [round(minx, 3), round(miny, 3),
                   round(maxx, 3), round(maxy, 3)],
        "width": width, "height": height, "resolution_m": res,
        "dst_transform": dst_transform,
        "bbox_lonlat": [round(min(p[0] for p in lonlat), 5),
                        round(min(p[1] for p in lonlat), 5),
                        round(max(p[0] for p in lonlat), 5),
                        round(max(p[1] for p in lonlat), 5)],
    }


def reproject_to_grid(field, valid, rd, grid, resampling="bilinear",
                      clamp_min=0.0):
    """Campo sulla griglia EPSG:3857; fuori dominio -> NaN.

    `resampling="nearest"` e `clamp_min=None` servono alle CLASSI di nuvole:
    non vanno interpolate (mescolerebbero le classi) ne' portate a 0.
    """
    from rasterio.warp import reproject, Resampling
    src = np.where(valid, field, np.nan).astype(np.float32)
    dst = np.full((grid["height"], grid["width"]), np.nan, dtype=np.float32)
    rs = (Resampling.nearest if str(resampling).lower() == "nearest"
          else Resampling.bilinear)
    reproject(source=src, destination=dst,
              src_transform=rd.transform, src_crs=rd.crs,
              dst_transform=grid["dst_transform"], dst_crs=grid["crs"],
              src_nodata=np.nan, dst_nodata=np.nan,
              resampling=rs)
    dst[~np.isfinite(dst)] = np.nan
    if clamp_min is not None:
        dst[dst < float(clamp_min)] = float(clamp_min)
    return dst


def _rgba(field):
    """mm/h -> RGBA A FASCE (1.3.2.37): 0 sotto 0,3; 70 in 0,3-0,5; 165 in
    0,5-1; 235 da 1.

    Colore = nodo PALETTE piu' alto con soglia <= valore (fasce discrete:
    0,3 / 0,5 / 1 / 2 / 5 / 10 / 20 / 50 / 100 mm/h). La fascia 0,3-0,5 e'
    una traccia leggera (alpha 70) del ponte fra lobi; sotto 0,3 trasparente
    (niente velo 0,15-0,3). La maschera del dato non viene toccata: `_rgba`
    legge soltanto e non colora pixel asciutti.
    """
    v = np.asarray(field, dtype=np.float32)
    shape = v.shape
    vv = np.where(np.isfinite(v), v, 0.0)
    out = np.zeros((shape[0], shape[1], 4), dtype=np.uint8)
    nodes = np.array([p[0] for p in PALETTE], dtype=np.float32)
    cols = np.array([p[1] for p in PALETTE], dtype=np.uint8)
    wet = np.isfinite(v) & (vv >= ALPHA_FLOOR_MMH)
    # fascia i = nodo con soglia piu' alta <= v (searchsorted right - 1)
    idx = np.searchsorted(nodes, vv, side="right") - 1
    idx = np.clip(idx, 0, len(PALETTE) - 1)
    for ch in range(3):
        out[:, :, ch] = np.where(wet, cols[idx, ch], 0).astype(np.uint8)
    alpha = np.zeros(shape, dtype=np.uint8)
    alpha[wet] = ALPHA_VEIL_ALPHA
    alpha[wet & (vv >= ALPHA_VEIL_MMH)] = ALPHA_LOW_ALPHA
    alpha[wet & (vv >= ALPHA_LOW_MMH)] = ALPHA_MAX
    out[:, :, 3] = alpha
    return out


# ---------------------------------------------------------------------------
# NWP sui 257 punti: UN solo parse del file per processo.
#
# Misurato il 2026-12-01 sul run con neve (allora 18 lead; dal 1.3.2.38 i
# lead sono 12, 5..60):
# il file da 9.540.316 byte veniva aperto e parsato 19 volte, 5,2 s per
# chiamata (98,7 s su 390,3 s di run). Il costo non era il JSON (0,64 s) ma
# la proiezione della griglia (4,1 s) e il k-d tree (3,2 s) rifatti a ogni
# lead. Qui si tiene in memoria il documento, la tabella oraria per variabile
# e la base geometrica della griglia (proiezione + 4 vicini): il lead cambia
# solo la colonna oraria e l'IDW.
# ---------------------------------------------------------------------------
_POINTS_DOC_CACHE = {"key": None, "doc": None, "loads": 0}
_POINTS_TABLE_CACHE = {}
_GRID_LONLAT_CACHE = {}
_GRID_NEIGHBOURS_CACHE = {}


def _points_path(config):
    return ((config.get("nowcast_snow") or {}).get("t2m_path")
            or config.get("nowcast_snow_t2m_path")
            or os.path.join("data", "latest", "meteorisk-points.json"))


def _points_doc(path):
    """Documento JSON dei 257 punti, letto una volta (mtime+size = chiave)."""
    st = os.stat(path)
    key = (os.path.realpath(path), int(st.st_mtime_ns), int(st.st_size))
    if _POINTS_DOC_CACHE.get("key") != key:
        with open(path, encoding="utf-8") as fh:
            _POINTS_DOC_CACHE["doc"] = json.load(fh)
        _POINTS_DOC_CACHE["key"] = key
        _POINTS_DOC_CACHE["loads"] = int(_POINTS_DOC_CACHE.get("loads") or 0) + 1
        _POINTS_TABLE_CACHE.clear()
        _GRID_NEIGHBOURS_CACHE.clear()
    return _POINTS_DOC_CACHE["doc"], key


def _hourly_table(config, variable, model="best_match", fallback=None):
    """Tabella [punto, ora] della variabile, costruita una volta per processo.

    Mantiene la semantica del codice precedente: per ogni punto si usa il
    modello richiesto, con fallback DICHIARATO; le ore oltre la lunghezza
    dell'array vengono clampate all'ultimo valore disponibile.
    """
    path = _points_path(config)
    try:
        doc, doc_key = _points_doc(path)
    except (OSError, ValueError) as exc:
        return None, "points_load_error:%s" % exc.__class__.__name__
    key = (doc_key, variable, model, fallback)
    cached = _POINTS_TABLE_CACHE.get(key)
    if cached is not None:
        return cached, None
    pts = doc.get("points") or []
    lats, lons, rows, lengths = [], [], [], []
    for p in pts:
        models = p.get("models") or {}
        hourly = (models.get(model) or {}).get("hourly") or {}
        if not hourly and fallback:
            # stesso `or` del codice precedente: il fallback scatta solo se
            # l'ora del modello richiesto e' assente, non se manca la singola
            # variabile dentro un blocco hourly presente.
            hourly = (models.get(fallback) or {}).get("hourly") or {}
        arr = hourly.get(variable)
        if not isinstance(arr, list) or not arr:
            continue
        try:
            lat = float(p["lat"]); lon = float(p["lon"])
        except (TypeError, ValueError, KeyError):
            continue
        vals = np.full(len(arr), np.nan, np.float32)
        for j, v in enumerate(arr):
            if v is None:
                continue
            try:
                vals[j] = float(v)
            except (TypeError, ValueError):
                continue
        lats.append(lat); lons.append(lon)
        rows.append(vals); lengths.append(len(vals))
    if not rows:
        return None, "points_empty"
    nmax = max(lengths)
    values = np.full((len(rows), nmax), np.nan, np.float32)
    for i, row in enumerate(rows):
        values[i, :row.size] = row
    table = {
        "lats": np.asarray(lats, np.float64),
        "lons": np.asarray(lons, np.float64),
        "values": values,
        "lengths": np.asarray(lengths, np.int64),
        "day0": doc.get("day0"),
    }
    _POINTS_TABLE_CACHE[key] = table
    return table, None


def _hour_index(day0_value, ts_ms):
    day0 = _dt.date.fromisoformat(str(day0_value)[:10])
    now = _dt.datetime.utcfromtimestamp(int(ts_ms) / 1000.0)
    return int((now.date() - day0).days * 24 + now.hour)


def _hour_column(table, hour):
    """Colonna oraria della tabella, con clamp per punto (come prima)."""
    i = np.minimum(np.maximum(int(hour), 0), table["lengths"] - 1)
    vals = table["values"][np.arange(len(i)), i]
    ok = np.isfinite(vals)
    return vals[ok], table["lats"][ok], table["lons"][ok]


def _grid_lonlat(grid):
    """Base EPSG:3857 -> lon/lat della griglia, calcolata una volta."""
    b = grid["bounds"]
    key = (round(float(b[0]), 3), round(float(b[1]), 3),
           round(float(b[2]), 3), round(float(b[3]), 3),
           int(grid["width"]), int(grid["height"]),
           float(grid["resolution_m"]))
    cached = _GRID_LONLAT_CACHE.get(key)
    if cached is not None:
        return cached
    from pyproj import Transformer
    w = int(grid["width"]); h = int(grid["height"])
    res = float(grid["resolution_m"])
    xs = b[0] + (np.arange(w) + 0.5) * res
    ys = b[3] - (np.arange(h) + 0.5) * res
    xx, yy = np.meshgrid(xs, ys)
    tr = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True)
    lon, lat = tr.transform(xx, yy)
    out = (h, w, np.asarray(lon, np.float64).ravel(),
           np.asarray(lat, np.float64).ravel(), key)
    _GRID_LONLAT_CACHE[key] = out
    return out


def _grid_neighbours(grid, lats, lons):
    """4 punti piu' vicini per ogni pixel: k-d tree una volta per griglia."""
    h, w, lon_flat, lat_flat, gkey = _grid_lonlat(grid)
    import hashlib
    coord_key = hashlib.sha1(
        np.ascontiguousarray(lats, np.float64).tobytes() +
        np.ascontiguousarray(lons, np.float64).tobytes()).hexdigest()
    key = (gkey, coord_key)
    cached = _GRID_NEIGHBOURS_CACHE.get(key)
    if cached is not None:
        return cached, h, w
    from scipy.spatial import cKDTree
    tree = cKDTree(np.column_stack([lats, lons]))
    dist, idx = tree.query(np.column_stack([lat_flat, lon_flat]), k=4)
    dist = np.maximum(np.asarray(dist, np.float64), 1e-6)
    idx = np.asarray(idx, int)
    _GRID_NEIGHBOURS_CACHE[key] = (dist, idx)
    return (dist, idx), h, w


def _idw_on_grid(vals, lats, lons, grid, cutoff_km=100.0):
    (dist, idx), h, w = _grid_neighbours(grid, lats, lons)
    v = np.asarray(vals, np.float64)
    wgt = 1.0 / (dist ** 2)
    out = (v[idx] * wgt).sum(axis=1) / wgt.sum(axis=1)
    # fuori copertura (punto piu' vicino > cutoff): niente valore
    out = np.where(dist[:, 0] <= float(cutoff_km), out, np.nan)
    return out.reshape(h, w).astype(np.float32)


def _load_t2m_field(config, ts_ms, grid):
    """T2m NWP (257 punti, orario) interpolata IDW sulla griglia output.

    Ritorna (field, meta). Se il file manca o non ha temperature: (None,
    motivo). La risoluzione dichiarata e' quella dei punti (~30 km), non
    quella della griglia: l'IDW non inventa dettaglio.
    """
    path = _points_path(config)
    try:
        table, err = _hourly_table(config, "temperature_2m",
                                   fallback="ecmwf_ifs")
        if table is None:
            return None, ("t2m_file_empty" if err == "points_empty"
                          else err or "t2m_file_empty")
        day0 = table.get("day0")
        hour = _hour_index(day0, ts_ms)
        vals, lats, lons = _hour_column(table, hour)
        if len(vals) < 10:
            return None, "t2m_points_lt_10"
        t = _idw_on_grid(vals, lats, lons, grid)
        return t.astype(np.float32), {
            "source": "data/latest/meteorisk-points.json (best_match hourly)",
            "points": len(vals), "approx_resolution_km": 30,
            "hour_index": int(hour), "day0": str(day0)[:10],
            "interpolation": "IDW k=4, cutoff 100 km",
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, "t2m_load_error:%s" % exc.__class__.__name__


def _load_nwp_cloud_cover(config, ts_ms, grid):
    """cloud_cover NWP (0-100) -> 0..1 sulla griglia output, IDW k=4.

    Nei 257 punti sono presenti SOLO `cloud_cover` totale; low/mid/high sono
    assenti (misurato 2026-11-29). Il limite e' dichiarato nel payload.
    """
    try:
        table, err = _hourly_table(config, "cloud_cover")
        if table is None:
            return None, ("cloud_cover_points_lt_10"
                          if err == "points_empty" else err or
                          "cloud_cover_points_lt_10")
        day0 = table.get("day0")
        hour = _hour_index(day0, ts_ms)
        vals, lats, lons = _hour_column(table, hour)
        if len(vals) < 10:
            return None, "cloud_cover_points_lt_10"
        cc = _idw_on_grid(vals / 100.0, lats, lons, grid)
        return cc.astype(np.float32), {
            "source": "meteorisk-points.json best_match hourly cloud_cover",
            "field": "cloud_cover", "points": len(vals),
            "approx_resolution_km": 30, "hour_index": int(hour),
            "interpolation": "IDW k=4, cutoff 100 km",
            "low_mid_high_available": False,
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, "cloud_cover_load_error:%s" % exc.__class__.__name__


def _plausibility(cc, mode="smoothstep", lo=0.10, hi=0.80):
    c = np.clip(np.asarray(cc, np.float32), 0.0, 1.0)
    t = np.clip((c - float(lo)) / max(float(hi) - float(lo), 1e-6), 0, 1)
    if mode == "hard":
        return (c >= float(hi)).astype(np.float32)
    if mode == "linear":
        return t
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def _load_steering_wind(config, ts_ms, grid):
    """Vento di guida 850/700 hPa dai 257 punti NWP (px/5 min)."""
    path = _points_path(config)
    try:
        doc, _key = _points_doc(path)
        pts = doc.get("points") or []
        day0 = _dt.date.fromisoformat(str(doc.get("day0"))[:10])
        now = _dt.datetime.utcfromtimestamp(int(ts_ms) / 1000.0)
        hour = int((now.date() - day0).days * 24 + now.hour)
        uu, vv, sp = [], [], []
        for p in pts:
            h = ((p.get("models") or {}).get("best_match") or {}).get(
                "hourly") or {}
            for lev in ("850hPa", "700hPa"):
                sa = h.get("wind_speed_" + lev)
                da = h.get("wind_direction_" + lev)
                if not isinstance(sa, list) or not isinstance(da, list):
                    continue
                i = min(max(hour, 0), min(len(sa), len(da)) - 1)
                s, d = sa[i], da[i]
                if s is None or d is None:
                    continue
                rad = math.radians(float(d))
                uu.append(-float(s) * math.sin(rad))
                vv.append(-float(s) * math.cos(rad))
                sp.append(float(s))
        if len(uu) < 10:
            return None, "wind_points_lt_10"
        u_kmh = float(np.mean(uu))
        v_kmh = float(np.mean(vv))
        speed = float(np.hypot(u_kmh, v_kmh))
        res_km = max(0.5, float((grid or {}).get("resolution_m") or 1500.0)
                     / 1000.0)
        cu = u_kmh * (5.0 / 60.0) / res_km
        cv = -v_kmh * (5.0 / 60.0) / res_km
        return (float(cu), float(cv)), {
            "source": "meteorisk-points.json best_match hourly 850/700 hPa",
            "points": len(uu) // 2, "hour_index": int(hour),
            "speed_kmh": round(speed, 1),
            "direction_deg": round(float((math.degrees(
                math.atan2(-u_kmh, -v_kmh)) + 360.0) % 360.0), 1),
            "px_per_5min": [round(cu, 3), round(cv, 3)],
            "levels": ["850hPa", "700hPa"],
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, "wind_load_error:%s" % exc.__class__.__name__


def cloud_evolution_trend(history, cu, cv, shape):
    """dT/dt e d(area fredda)/dt per blocchi 20x20 in coordinate lagrangiane."""
    if not history or len(history) < 4:
        return None
    try:
        from scipy import ndimage as ndi
        use = history[-8:]
        base = np.asarray(use[-1].data, np.float32)
        valid = (np.isfinite(base) & (base > -100.0) & (base < 80.0))
        h, w = base.shape
        block = 20
        dt = np.full((h, w), np.nan, np.float32)
        da = np.full((h, w), np.nan, np.float32)
        for i in range(0, h - block + 1, block):
            for j in range(0, w - block + 1, block):
                ts, tt, aa = [], [], []
                for k, rd in enumerate(use):
                    steps = len(use) - 1 - k
                    f = np.asarray(rd.data, np.float32)
                    v = np.isfinite(f) & (f > -100.0) & (f < 80.0)
                    if cu or cv:
                        f = ndi.shift(f, shift=(cv * steps, cu * steps),
                                      order=1, mode="nearest")
                        v = ndi.shift(v.astype(np.float32),
                                      shift=(cv * steps, cu * steps),
                                      order=0, mode="nearest") > 0.5
                    fb = f[i:i + block, j:j + block]
                    vb = v[i:i + block, j:j + block]
                    cold = vb & np.isfinite(fb) & (fb < -20.0)
                    ts.append((k - (len(use) - 1)) * 5.0)
                    tt.append(float(np.mean(fb[cold])) if cold.any()
                              else float(np.mean(fb[vb])) if vb.any()
                              else np.nan)
                    aa.append(float(cold.mean()))
                good = np.isfinite(tt) & np.isfinite(aa)
                if good.sum() < 4:
                    continue
                t = np.asarray(ts)[good]
                dtv = float(np.polyfit(t, np.asarray(tt)[good], 1)[0])
                dav = float(np.polyfit(t, np.asarray(aa)[good], 1)[0])
                dt[i:i + block, j:j + block] = dtv
                da[i:i + block, j:j + block] = dav
        return {"dt": dt, "da": da, "blocks": block,
                "history_slots": len(use),
                "method": "lagrangian_block_20px_Ttop_area"}
    except Exception:
        return None


def _tint_snow(rgba, field, t2m, threshold_c):
    """Cambia SOLO il colore dei pixel con pioggia >0,1 e T2m bassa."""
    out = np.array(rgba, copy=True)
    if t2m is None:
        return out, 0, 0
    wet = np.asarray(field, np.float32) > 0.1
    tt = np.asarray(t2m, np.float32)
    snow = wet & np.isfinite(tt) & (tt < float(threshold_c))
    mixed = wet & np.isfinite(tt) & (tt >= 0.0) & (tt < min(2.0, float(threshold_c)))
    out[snow, 0] = 145; out[snow, 1] = 60; out[snow, 2] = 190
    out[mixed, 0] = 205; out[mixed, 1] = 120; out[mixed, 2] = 205
    return out, int(snow.sum()), int(mixed.sum())


def write_webp(path, field, quality=WEBP_QUALITY, t2m=None,
               snow_threshold_c=None, full_alpha=False):
    """Scrive il campo come WebP RGBA. Ritorna i byte scritti.

    1.3.2.36: `full_alpha=True` (lead +5, osservato) NON rende piu' opachi
    tutti i pixel >0: usa la STESSA rampa a fasce delle altre immagini
    (trasparente sotto 0,5; alpha 165 in 0,5-1; 235 da 1), azzera RGB e
    alpha dove il valore e' < 0,5 mm/h (niente alone nei preview che
    ignorano l'alpha) e salva lossless. Prima: 28.898 px opachi (0,85,136)
    contro 4.424 km2 >=0,5 -> macchia solida.
    """
    try:
        from PIL import Image
    except ImportError as exc:      # dichiarato, non silenzioso
        raise RuntimeError("pillow_missing") from exc
    rgba = _rgba(field)
    if full_alpha:
        f = np.asarray(field, np.float32)
        wet = np.isfinite(f) & (f >= ALPHA_FLOOR_MMH)
        # RGB e alpha a zero sotto la soglia di disegno: non basta l'alpha,
        # perche' alcuni viewer/preview ignorano il canale alpha.
        rgba[~wet] = 0
    snow_px = mixed_px = 0
    if t2m is not None and snow_threshold_c is not None:
        rgba, snow_px, mixed_px = _tint_snow(
            rgba, field, t2m, snow_threshold_c)
    img = Image.fromarray(np.ascontiguousarray(rgba))
    tmp = path + ".tmp"
    if full_alpha:
        # lossless: i pixel asciutti devono restare RGB 0/alpha 0 anche
        # nei preview che ignorano l'alpha (il lossy li tinge di ciano).
        img.save(tmp, format="WEBP", lossless=True, method=4)
    else:
        img.save(tmp, format="WEBP", quality=int(quality), method=4)
    os.replace(tmp, path)
    if t2m is not None and snow_threshold_c is not None:
        return os.path.getsize(path), snow_px, mixed_px
    return os.path.getsize(path)


# ---------------------------------------------------------------------------
# calcolo
# ---------------------------------------------------------------------------
def _lead_stats(field, valid, pixel_km):
    """Statistiche pubblicabili del campo previsto (mm/h)."""
    if field is None:
        return None
    f = np.asarray(field, dtype=np.float32)
    ok = np.isfinite(f) & np.asarray(valid, dtype=bool)
    if not ok.any():
        return {"max_mmh": None, "mean_mmh": None, "rain_pixels": 0,
                "rain_area_km2": 0.0, "area_by_threshold_km2": {}}
    vals = f[ok]
    area = float(pixel_km) ** 2
    return {
        "max_mmh": round(float(vals.max()), 2),
        "mean_mmh": round(float(vals.mean()), 4),
        "rain_pixels": int((vals > RAIN_MIN_MMH).sum()),
        "rain_area_km2": round(float((vals > RAIN_MIN_MMH).sum()) * area, 1),
        "area_by_threshold_km2": {
            str(t): round(float((vals >= t).sum()) * area, 1)
            for t in VERIFY_THRESHOLDS_MMH},
    }


def _pixel_km(rd):
    """Lato del pixel in km dal transform (|a|, |e| in metri)."""
    try:
        px = math.sqrt(abs(float(rd.transform.a) * float(rd.transform.e))) / 1000.0
    except (AttributeError, TypeError, ValueError):
        return 1.0
    return px if px > 0 else 1.0


def _unavailable(reason, clock, extra=None):
    payload = {
        "schema": SCHEMA,
        "available": False,
        "null_reason": reason,
        "source": SOURCE,
        "source_slot": None,
        "generated_at": clock.now_iso(),
        "unit": "mm/h",
        "motion": MOTION,
        "motion_algorithm": MOTION_ALGORITHM,
        "speed_cap_kmh": SPEED_CAP_KMH,
        "speed_cap_mode": "replaced_by_neighbor_median",
        "vectors_zeroed_by_cap": None,
        "vectors_over_cap_total": None,
        "vectors_replaced_by_cap": None,
        "vectors_unfilled_by_cap": None,
        "motion_filled_pixels": None,
        "motion_unfilled_pixels": None,
        "motion_null_reason": None,
        # C3 (1.3.1.7): il nowcast non e' disponibile, ma la CONFIGURAZIONE
        # del moto a scala grande resta dichiarata (nessun numero inventato).
        "motion_smoothing_px": MOTION_SCALE_SMOOTHING_PX,
        "motion_median_filter_px": MOTION_SMOOTH_PX,
        "motion_scale": MOTION_SCALE,
        "motion_scale_applied": False,
        "motion_scale_max_lead_min": MOTION_SCALE_MAX_LEAD_MIN,
        "motion_scale_sigma_px": MOTION_SCALE_SIGMA_PX,
        "motion_scale_info": {"applied": False,
                              "null_reason": "nowcast_unavailable"},
        "bias_by_lead": {"by_lead": None, "warning": False,
                         "null_reason": "nowcast_unavailable",
                         "threshold_mmh": MOTION_SCALE_BIAS_THRESHOLD_MMH,
                         "limit": MOTION_SCALE_BIAS_LIMIT},
        "motion_extended": False,
        "motion_extended_method": MOTION_EXTEND_METHOD,
        "motion_extended_sigma_px": MOTION_EXTEND_SIGMA_PX,
        "motion_pixels_known": None,
        "motion_pixels_from_zero": None,
        "motion_extend_null_reason": None,
        "motion_speed_factor": MOTION_SPEED_FACTOR,
        "mass_growth_capped": True,
        "mass_cap_steps": None,
        "frames_used": 0,
        "leads": [],
        "beats_persistence": None,
        "reliability_by_lead": None,
        "low_reliability_over_min": LOW_RELIABILITY_OVER_MIN,
        # B3 (1.3.2.22): il blocco esiste anche senza nowcast (applied False).
        "reanchor": {
            "window_min": REANCHOR_WINDOW_MIN,
            "applied": False,
            "null_reason": reason,
            "policy": REANCHOR_POLICY,
            "anchor": None,
            "standard_leads": [],
            "reanchored_leads": [],
            "rule": "nowcast_unavailable",
            "measured": dict(REANCHOR_MEASURED),
            "reference": REANCHOR_REFERENCE,
        },
        "verification": {"status": "not_evaluated",
                         "beats_persistence": None,
                         "null_reason": "nowcast_unavailable"},
        # Anche senza nowcast il blocco esiste: il client sa che le nuvole
        # non sono disponibili e perche' (nessun campo inventato).
        "clouds": clouds_mod.disabled_info("nowcast_unavailable"),
        "domain_mask": _domain_mask_unavailable(reason),
        "snow": {"method": "temperature_threshold", "available": False,
                 "null_reason": "nowcast_unavailable", "threshold_c": 1.5,
                 "note": ("stima da temperatura 2 m, non classificazione di "
                          "fase.")},
        "limits": LIMITS,
    }
    if extra:
        payload.update(extra)
    return payload


def bias_by_lead(series, leads=MOTION_SCALE_BIAS_LEADS,
                 threshold=MOTION_SCALE_BIAS_THRESHOLD_MMH,
                 limit=MOTION_SCALE_BIAS_LIMIT):
    """Bias di frequenza `(H+F)/(H+M)` per lead dalle righe VERIFICATE.

    Fonte: `series.rows` di `nowcast_verification.json` (schema 2, retention
    7 giorni). Il bias non e' inventato ne' stimato dal run corrente: se la
    serie non c'e' il blocco e' null con motivo. La soglia del monitor e'
    5 mm/h, come il bias 1,13 misurato dall'ablazione C3 a +60.
    """
    rows = []
    if isinstance(series, dict):
        rows = series.get("rows") or []
    by_lead = {}
    for lead in leads:
        sel = []
        for r in rows:
            if not isinstance(r, dict) or r.get("status") != "verified":
                continue
            try:
                if int(r.get("lead_min")) != int(lead):
                    continue
                if abs(float(r.get("threshold_mmh"))
                       - float(threshold)) > 1e-6:
                    continue
            except (TypeError, ValueError):
                continue
            sel.append(r)
        h = sum(int(r.get("hits") or 0) for r in sel)
        m = sum(int(r.get("misses") or 0) for r in sel)
        f = sum(int(r.get("false_alarms") or 0) for r in sel)
        den = h + m
        bias = round((h + f) / float(den), 4) if den > 0 else None
        row = {"bias": bias, "hits": h, "misses": m,
               "false_alarms": f, "n_rows": len(sel)}
        if bias is None:
            row["null_reason"] = "no_observed_events"
        by_lead[str(int(lead))] = row
    b60 = (by_lead.get("60") or {}).get("bias")
    warning = bool(b60 is not None and float(b60) > float(limit))
    return {
        "metric": "frequency_bias",
        "formula": "(H+F)/(H+M)",
        "threshold_mmh": float(threshold),
        "limit": float(limit),
        "leads": [int(x) for x in leads],
        "by_lead": by_lead,
        "warning": warning,
        "warning_lead_min": 60 if warning else None,
        "null_reason": None if rows else "verification_series_missing",
        "source": "nowcast_verification.json:series",
    }


def load_verification(out_dir):
    """Risultato del replay (file piccolo, scritto dallo script di validazione).

    Se il file non c'e' il verdetto resta null con motivo: NON si inventa un
    `beats_persistence`."""
    path = os.path.join(out_dir, VERIFICATION_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"status": "not_evaluated", "beats_persistence": None,
                "null_reason": "verification_file_missing",
                "expected_file": VERIFICATION_FILE,
                "bias_by_lead": bias_by_lead(None)}
    if not isinstance(data, dict):
        return {"status": "not_evaluated", "beats_persistence": None,
                "null_reason": "verification_file_invalid",
                "bias_by_lead": bias_by_lead(None)}
    data = dict(data)
    # Schema 2 (archivio/verifica): la SERIE completa (una riga per slot x lead
    # x soglia) resta nel file su disco. Incorporarla in nowcast.json, che viene
    # committato ogni 10 minuti, lo farebbe crescere con la serie (misurato:
    # 67 kB al primo run, fino a ~9 MB con la retention di 7 giorni). Qui si
    # tiene solo il riassunto che serve al client (beats + conteggi) e il bias
    # per lead (poche righe).
    series = data.get("series")
    data["bias_by_lead"] = bias_by_lead(series)
    if isinstance(series, dict):
        data.pop("series", None)
        counts = series.get("counts") or {}
        data["series_summary"] = {
            "rows": counts.get("rows"),
            "slots": counts.get("slots"),
            "retention_days": series.get("retention_days"),
            "full_series_in": VERIFICATION_FILE,
        }
    return data


def resolve_motion(motion, latest, domain, pixel_km, step_s):
    """Campo di moto EFFETTIVO applicato al trasporto.

    (1) vettori sopra cap -> mediana del vicinato (mai 0 se esiste un vicino
    valido, cercato dentro la pioggia); (2) buchi dentro la pioggia ->
    mediana del vicinato, raggio fino a `MOTION_FILL_MAX_RADIUS`; (3) mediana
    `MOTION_SMOOTH_PX` x `MOTION_SMOOTH_PX` dentro la pioggia; (4) gli
    isolati restano 0 ma sono contati e dichiarati (`no_neighbor_motion`).

    Ritorna (u, v, info); `info` contiene i contatori pubblicati nel JSON."""
    rain = np.asarray(domain, dtype=bool) & (
        np.asarray(latest, dtype=np.float32) > RAIN_MIN_MMH)
    u, v, cap_info = cap_and_replace(motion["u"], motion["v"], pixel_km,
                                     step_s, rain=rain)
    over_rain = cap_info["over_mask"] & rain
    known = rain & np.isfinite(u) & np.isfinite(v)
    u, v, fill_info = fill_motion(u, v, missing=rain & ~known, valid=known)
    if MOTION_SMOOTH_PX >= 3:
        rr, cc = np.nonzero(rain)
        if rr.size:
            mu, mv = _window_median(np.where(rain, u, np.nan),
                                    np.where(rain, v, np.nan), rr, cc,
                                    MOTION_SMOOTH_PX)
            ok = np.isfinite(mu) & np.isfinite(mv)
            u[rr[ok], cc[ok]] = mu[ok]
            v[rr[ok], cc[ok]] = mv[ok]
    replaced_cap = int((over_rain & np.isfinite(u) & np.isfinite(v)).sum())
    unfilled = rain & ~(np.isfinite(u) & np.isfinite(v))
    info = {
        "rain_pixels": int(rain.sum()),
        "over_cap_total": int(cap_info["over_cap"]),
        "over_cap_rain": int(over_rain.sum()),
        "replaced_by_cap": replaced_cap,
        "unfilled_by_cap": int(over_rain.sum()) - replaced_cap,
        "filled": int(fill_info["filled"]),
        "unfilled": int(unfilled.sum()),
        "smooth_px": int(MOTION_SMOOTH_PX),
    }
    u = np.where(np.isfinite(u), u, 0.0).astype(np.float32)
    v = np.where(np.isfinite(v), v, 0.0).astype(np.float32)
    return u, v, info


def motion_scale_mode(config):
    """Modalita' del moto a scala grande: `sm20` (default) o `off` (A/B).

    `off` esiste SOLO per l'A/B appaiato e per i test: la produzione usa
    `sm20`. Un valore sconosciuto ricade sul default, non su un moto diverso
    in silenzio.
    """
    raw = str((config or {}).get("nowcast_motion_scale")
              or MOTION_SCALE).strip().lower()
    return raw if raw in MOTION_SCALE_MODES else MOTION_SCALE


def smooth_motion_large_scale(u, v, rain, sigma_px=MOTION_SCALE_SIGMA_PX):
    """Moto a scala grande (`sm20`): gaussiana normalizzata sulla pioggia.

    Stessa definizione dell'ablazione C3: convoluzione gaussiana di `u,v`
    pesata sulla maschera di pioggia e normalizzata per la sola pioggia
    (`gaussian(u*w) / gaussian(w)`), cosi' i pixel asciutti non trascinano il
    vettore verso 0. Dove la normalizzazione e' sotto 1e-6 (lontano dall'eco)
    si usa la mediana del moto dentro la pioggia: il campo resta definito su
    tutto il dominio e il trasporto, che campiona il vettore nel punto di
    arrivo, non trova buchi.

    Ritorna (u_sm, v_sm, info). Non solleva: maschera vuota o sigma <= 0
    lasciano il moto invariato con un motivo esplicito.
    """
    u = np.asarray(u, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    mask = np.asarray(rain, dtype=bool) & np.isfinite(u) & np.isfinite(v)
    info = {
        "applied": False,
        "mode": MOTION_SCALE,
        "level_px": int(MOTION_SCALE_SMOOTHING_PX),
        "sigma_px": round(float(sigma_px), 3),
        "method": MOTION_SCALE_METHOD,
        "rain_pixels": int(mask.sum()),
        "pixels_changed": 0,
        "median_abs_change_px": None,
        "p95_abs_change_px": None,
        "null_reason": None,
    }
    if sigma_px <= 0:
        info["null_reason"] = "sigma_zero"
        return u.copy(), v.copy(), info
    if not bool(mask.any()):
        info["null_reason"] = "no_rain_pixels"
        return u.copy(), v.copy(), info
    from scipy import ndimage

    w = mask.astype(np.float32)
    den = ndimage.gaussian_filter(w, float(sigma_px), mode="constant",
                                  cval=0.0)
    out = []
    for a in (u, v):
        num = ndimage.gaussian_filter(
            np.where(mask, a, 0.0).astype(np.float32), float(sigma_px),
            mode="constant", cval=0.0)
        sm = np.where(den > 1e-6, num / np.maximum(den, 1e-6), np.nan)
        fill = float(np.nanmedian(sm[mask]))
        out.append(np.where(np.isfinite(sm), sm, fill).astype(np.float32))
    du = out[0] - u
    dv = out[1] - v
    mag = np.hypot(du, dv)[mask]
    info.update({
        "applied": True,
        "pixels_changed": int((np.abs(du) + np.abs(dv) > 1e-6).sum()),
        "median_abs_change_px": round(float(np.median(mag)), 4),
        "p95_abs_change_px": round(float(np.percentile(mag, 95)), 4),
    })
    return out[0], out[1], info


def extend_motion(u, v, domain, sigma=MOTION_EXTEND_SIGMA_PX):
    """Estende il moto a TUTTO il dominio (il trasporto lo campiona a valle).

    `semi_lagrangian` usa il vettore del pixel di DESTINAZIONE: con 0 fuori
    dall'eco il bordo d'attacco non puo' avanzare e le eco piccole spariscono.
    Qui ogni pixel prende il vettore del pixel valido piu' vicino (trasformata
    di distanza euclidea) e poi il campo viene levigato con una gaussiana:
    la divergenza di un campo a gradini duplica massa nel ricampionamento.

    La maschera del dominio resta applicata all'output dal trasporto: qui
    serve solo a delimitare dove il moto ha senso (fuori il campo e' 0).

    Ritorna (u, v, info) con i contatori pubblicati nel JSON."""
    from scipy import ndimage

    u = np.asarray(u, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    dom = np.asarray(domain, dtype=bool)
    known = ((u != 0.0) | (v != 0.0)) & dom
    n_known = int(known.sum())
    if n_known == 0:
        return u, v, {"extended": False, "method": MOTION_EXTEND_METHOD,
                      "sigma_px": int(sigma), "pixels_known": 0,
                      "pixels_from_zero": 0,
                      "null_reason": "no_known_motion"}
    if n_known == int(dom.sum()):
        return u, v, {"extended": False, "method": MOTION_EXTEND_METHOD,
                      "sigma_px": int(sigma), "pixels_known": n_known,
                      "pixels_from_zero": 0,
                      "null_reason": "motion_already_dense"}
    idx = ndimage.distance_transform_edt(~known, return_distances=False,
                                         return_indices=True)
    ue = ndimage.gaussian_filter(u[tuple(idx)].astype(np.float32),
                                 float(sigma), mode="nearest", truncate=3.0)
    ve = ndimage.gaussian_filter(v[tuple(idx)].astype(np.float32),
                                 float(sigma), mode="nearest", truncate=3.0)
    info = {"extended": True, "method": MOTION_EXTEND_METHOD,
            "sigma_px": int(sigma), "pixels_known": n_known,
            "pixels_from_zero": int((dom & ~known).sum()),
            "null_reason": None}
    return ue.astype(np.float32), ve.astype(np.float32), info


def _divergence_stats(u, v):
    """Statistiche di divergenza per il JSON (p5/p95/media assoluta)."""
    uy, ux = np.gradient(np.asarray(u, dtype=np.float32))
    vy, vx = np.gradient(np.asarray(v, dtype=np.float32))
    div = ux + vy
    fin = np.isfinite(div)
    if not bool(fin.any()):
        return {"p5": None, "p95": None, "mean_abs": None}
    d = div[fin]
    return {
        "p5": round(float(np.percentile(d, 5)), 5),
        "p95": round(float(np.percentile(d, 95)), 5),
        "mean_abs": round(float(np.abs(d).mean()), 5),
    }


def _fft_gaussian_lowpass(a, sigma_px):
    """Low-pass gaussiano su griglia periodica (equivalente a un filtro
    spaziale di sigma `sigma_px`, ma ~20x piu' veloce a sigma grandi).

    La trasformata di una gaussiana e' una gaussiana: si moltiplica lo
    spettro per exp(-0,5*sigma^2*k^2). Il modo k=0 resta invariato (media
    conservata)."""
    a = np.asarray(a, dtype=np.float32)
    ky = 2.0 * np.pi * np.fft.fftfreq(a.shape[0])[:, None]
    kx = 2.0 * np.pi * np.fft.fftfreq(a.shape[1])[None, :]
    transfer = np.exp(-0.5 * float(sigma_px) ** 2 * (kx * kx + ky * ky))
    return np.fft.ifft2(np.fft.fft2(a) * transfer).real.astype(np.float32)


def regularize_motion(u, v, sigma_px,
                      pad_px=MOTION_DIVERGENCE_PAD_PX,
                      taper_px=MOTION_DIVERGENCE_TAPER_PX):
    """Rimuove la divergenza a piccola scala dal campo di moto.

    Decomposizione di Helmholtz su griglia periodica (padding reflect +
    taper verso la media ai bordi): `u = grad(phi) + rot(psi)`. Si tiene
    `rot(psi)` (traslazione media + rotazione, divergence-free) e si
    reinserisce `grad(phi)` solo dopo un low-pass gaussiano di
    `sigma_px`: la divergenza a scala >= sigma resta, quella a scala di
    cella (che deformerebbe il campo in modo non rigido) viene rimossa.
    `sigma_px <= 0` -> nessuna modifica (A/B).

    Ritorna (u_reg, v_reg, info) con le statistiche di divergenza PRIMA e
    DOPO, pubblicate nel JSON. Non solleva: un campo degenere lascia il
    moto invariato con `applied: false` e un motivo esplicito.
    """
    u = np.asarray(u, dtype=np.float32)
    v = np.asarray(v, dtype=np.float32)
    info = {
        "method": MOTION_DIVERGENCE_METHOD,
        "applied": False,
        "sigma_px": round(float(sigma_px), 3),
        "pad_px": int(pad_px),
        "taper_px": int(taper_px),
        "divergence_before": _divergence_stats(u, v),
        "divergence_after": None,
        "null_reason": None,
    }
    if sigma_px <= 0:
        info["null_reason"] = "sigma_zero"
        return u, v, info
    h, w = u.shape
    if h < 16 or w < 16:
        info["null_reason"] = "grid_too_small"
        return u, v, info
    if not (np.isfinite(u).all() and np.isfinite(v).all()):
        # un NaN non deve fermare il nowcast: si sostituisce con 0 e si
        # dichiara; il chiamante ha gia' riempito i buchi, questo e' una
        # cintura di sicurezza.
        u = np.where(np.isfinite(u), u, 0.0).astype(np.float32)
        v = np.where(np.isfinite(v), v, 0.0).astype(np.float32)
        info["null_reason"] = "non_finite_replaced"
    pad = max(8, min(int(pad_px), min(h, w) // 4))
    taper = max(4, min(int(taper_px), min(h, w) // 8))
    uu = np.pad(u, ((pad, pad), (pad, pad)), mode="reflect")
    vv = np.pad(v, ((pad, pad), (pad, pad)), mode="reflect")
    yy, xx = np.mgrid[0:uu.shape[0], 0:uu.shape[1]]
    wy = np.minimum(yy, uu.shape[0] - 1 - yy) / float(taper)
    wx = np.minimum(xx, uu.shape[1] - 1 - xx) / float(taper)
    wgt = np.clip(np.minimum(wy, wx), 0.0, 1.0)
    wgt = 0.5 - 0.5 * np.cos(np.pi * wgt)
    mu = float(np.mean(u))
    mv = float(np.mean(v))
    u0 = (uu - mu) * wgt
    v0 = (vv - mv) * wgt
    ky = 2.0 * np.pi * np.fft.fftfreq(u0.shape[0])[:, None]
    kx = 2.0 * np.pi * np.fft.fftfreq(u0.shape[1])[None, :]
    k2 = kx * kx + ky * ky
    k2[0, 0] = np.inf
    uh = np.fft.fft2(u0)
    vh = np.fft.fft2(v0)
    # vorticity zeta = dv/dx - du/dy; la streamfunction risolve
    # lap(psi) = zeta, con u = -dpsi/dy e v = +dpsi/dx.
    zeta_h = 1j * kx * vh - 1j * ky * uh
    psi_h = -zeta_h / k2
    ud_full = np.fft.ifft2(-1j * ky * psi_h).real + mu
    vd_full = np.fft.ifft2(1j * kx * psi_h).real + mv
    # il residuo (componente divergente) e' low-passato sulla griglia
    # padded: il filtro FFT evita il costo O(sigma) del filtro spaziale a
    # sigma 100 (misurato: 17,8 s -> ~1 s) e non introduce wrap.
    res_u_pad = uu - ud_full
    res_v_pad = vv - vd_full
    fu_full = ud_full + _fft_gaussian_lowpass(res_u_pad, sigma_px)
    fv_full = vd_full + _fft_gaussian_lowpass(res_v_pad, sigma_px)
    fu = fu_full[pad:pad + h, pad:pad + w]
    fv = fv_full[pad:pad + h, pad:pad + w]
    info["applied"] = True
    info["divergence_after"] = _divergence_stats(fu, fv)
    if info["divergence_before"]["mean_abs"] is not None and \
            info["divergence_after"]["mean_abs"] is not None:
        before = info["divergence_before"]["mean_abs"]
        after = info["divergence_after"]["mean_abs"]
        info["divergence_reduction"] = (
            round(1.0 - after / before, 4) if before > 0 else None)
    return fu, fv, info


# ---------------------------------------------------------------------------
# trasporto a 3 km + ripristino HF deterministico (2026-11-26)
# ---------------------------------------------------------------------------
def _block_mean(a, factor, pad_mode="edge"):
    """Media su blocchi factor x factor, con padding ai bordi."""
    a = np.asarray(a, np.float32)
    h, w = a.shape
    hp = int(math.ceil(h / float(factor))) * factor
    wp = int(math.ceil(w / float(factor))) * factor
    b = np.pad(a, ((0, hp - h), (0, wp - w)), mode=pad_mode)
    return b.reshape(hp // factor, factor, wp // factor, factor).mean(
        axis=(1, 3)).astype(np.float32)


def coarse_warp(field, domain, u, v, lead_min, factor=TRANSPORT_COARSE_FACTOR,
                order=3):
    """Trasporto a 3 km: media a blocchi, warp, upsample bilineare.

    Ritorna (campo, mass_scale). Il moto e' diviso per `factor` (pixel
    grossolani per passo); lo spostamento totale e' `u/factor * lead/5`.
    """
    from scipy import ndimage as ndi
    factor = int(factor)
    if factor < 2:
        raise ValueError("coarse_factor_lt_2")
    src = np.asarray(field, np.float32)
    h, w = src.shape
    hp = int(math.ceil(h / float(factor))) * factor
    wp = int(math.ceil(w / float(factor))) * factor
    co = _block_mean(src, factor, "constant")
    cdom = _block_mean(np.asarray(domain, np.float32), factor, "edge") > 0.5
    cu = _block_mean(np.asarray(u, np.float32), factor, "edge") / factor
    cv = _block_mean(np.asarray(v, np.float32), factor, "edge") / factor
    # niente troncamento: lo spostamento e' lead/300 in unita' frazionarie
    steps = float(lead_min) / float(STEP_MIN)
    tot_u = (cu * np.float32(steps)).astype(np.float32)
    tot_v = (cv * np.float32(steps)).astype(np.float32)
    if order == 3:
        co = ndi.spline_filter(co, order=3, mode="mirror")
        pre = False
    else:
        pre = True
    smp, inside = _warp(co, -tot_u, -tot_v, order=order, prefilter=pre)
    cw = np.where(inside & cdom, smp, 0.0).astype(np.float32)
    up = ndi.zoom(cw, float(factor), order=1)[:h, :w]
    out = np.where(domain, up, 0.0).astype(np.float32)
    np.maximum(out, 0.0, out=out)
    before = float(np.asarray(src, np.float64)[domain].sum())
    cur = float(out.sum())
    mass_scale = 1.0
    if cur > before > 0.0:
        mass_scale = before / cur
        out *= np.float32(mass_scale)
    return out, float(mass_scale)


def global_cloud_motion(u, v, domain):
    """UN vettore globale per le nuvole: la mediana del moto valido.

    Il moto per pixel e' definito solo dentro il radar e fuori e' zero o
    propagato: applicarlo alle nuvole le deforma a forma del dominio.
    """
    m = (np.asarray(domain, bool) & np.isfinite(u) & np.isfinite(v) &
         ((u * u + v * v) > 1e-6))
    if int(m.sum()) < 10:
        return 0.0, 0.0, 0
    # Esclude i vettori quasi nulli (zone senza eco) che dominavano la
    # mediana: il vettore deve essere almeno ~2,4 km/h.
    sp = np.sqrt(np.asarray(u, np.float64) ** 2 +
                 np.asarray(v, np.float64) ** 2)
    strong = m & (sp > 0.4)
    if int(strong.sum()) >= 10:
        m = strong
    return (float(np.median(np.asarray(u, np.float64)[m])),
            float(np.median(np.asarray(v, np.float64)[m])), int(m.sum()))


def coarse_advect(field, domain, u, v, lead_min,
                  factor=TRANSPORT_COARSE_FACTOR, order=1):
    """Advezione a blocchi SENZA mass-cap e SENZA clip a zero.

    Serve alle NUVOLE (temperatura IR in °C, valori negativi): il
    `coarse_warp` della pioggia applica `np.maximum(out, 0)` e il cap di
    massa, che su una temperatura distruggerebbe il campo. Qui si fa la
    stessa media a blocchi + warp + upsample, ma il campo resta continuo.
    """
    from scipy import ndimage as ndi
    factor = int(factor)
    if factor < 2:
        return semi_lagrangian(field, u, v,
                               float(lead_min) / float(STEP_MIN), domain)
    src = np.asarray(field, np.float32)
    h, w = src.shape
    co = _block_mean(src, factor, "edge")
    cdom = _block_mean(np.asarray(domain, np.float32), factor, "edge") > 0.5
    cu = _block_mean(np.asarray(u, np.float32), factor, "edge") / factor
    cv = _block_mean(np.asarray(v, np.float32), factor, "edge") / factor
    steps = float(lead_min) / float(STEP_MIN)
    tot_u = (cu * np.float32(steps)).astype(np.float32)
    tot_v = (cv * np.float32(steps)).astype(np.float32)
    smp, inside = _warp(co, -tot_u, -tot_v, order=order, prefilter=True)
    cw = np.where(inside & cdom, smp, np.nan).astype(np.float32)
    up = ndi.zoom(cw, float(factor), order=1)[:h, :w]
    out = np.where(np.isfinite(up) & domain, up, np.nan).astype(np.float32)
    return out


def advect_cloud_temperature(field, domain, u, v, lead_min,
                             coarse_factor=1, transport_mode="single"):
    """Advezione rigida del campo °C continuo (nuvole).

    Stessa logica del trasporto pioggia (foto singola allo spostamento
    totale quando `transport_mode="single"`, altrimenti blocchi a 3 km);
    sempre BILINEARE (order=1): il cubico di `_warp` taglia a 0 le
    temperature negative, quindi non si usa per l'IR. Senza mass-cap.
    2026-12-19: con il default `coarse_factor=1` la vecchia chiamata
    `coarse_advect` faceva `lead/5` passi (171 warp fino a +90 = decine di
    secondi sul raster 1400x1200); ora e' UN warp per lead.
    """
    steps = float(lead_min) / float(STEP_MIN)
    cf = int(coarse_factor)
    if cf >= 2:
        return coarse_advect(field, domain, u, v, lead_min, factor=cf,
                             order=1)
    if str(transport_mode).lower() == "single":
        tot_u = (np.asarray(u, np.float32) *
                 np.float32(steps)).astype(np.float32)
        tot_v = (np.asarray(v, np.float32) *
                 np.float32(steps)).astype(np.float32)
        smp, inside = _warp(field, -tot_u, -tot_v, order=1,
                            prefilter=False)
        return np.where(inside & domain, smp, np.nan).astype(np.float32)
    return coarse_advect(field, domain, u, v, lead_min,
                         factor=TRANSPORT_COARSE_FACTOR, order=1)


# ---------------------------------------------------------------------------
# EVOLUZIONE SPETTRALE LOGNORMALE (2026-11-27)
# ---------------------------------------------------------------------------
# Bande radiali dyadiche [km]. La misura rho_b(n) e' in
# `docs/NOWCAST_SPECTRAL.md`: 6 ancore archiviate, coordinate lagrangiane,
# osservazioni +30/+60/+90. I valori sono MEDIE, non una climatologia.
SPECTRAL_BANDS_KM = ((2.0, 4.0), (4.0, 8.0), (8.0, 16.0), (16.0, 32.0),
                     (32.0, 64.0), (64.0, 1e9))
SPECTRAL_RHO = {
    "2-4": {30: 0.016, 60: 0.009, 90: 0.007},
    "4-8": {30: 0.010, 60: 0.007, 90: 0.004},
    "8-16": {30: 0.043, 60: 0.013, 90: 0.001},
    "16-32": {30: 0.132, 60: 0.012, 90: 0.023},
    "32-64": {30: 0.423, 60: 0.117, 90: 0.048},
    "64-inf": {30: 0.853, 60: 0.703, 90: 0.562},
}


def _spectral_key(lo, hi):
    return "%g-%s" % (lo, "inf" if hi >= 1e8 else "%g" % hi)


def _rho_at(table, lo, hi, lead):
    """rho_b(n) interpolata in log-sigma fra i lead misurati."""
    key = _spectral_key(lo, hi)
    row = (table or {}).get(key) or {}
    pts = sorted((int(k), float(v)) for k, v in row.items()
                 if v is not None and float(v) > 0)
    if not pts:
        return None
    if lead <= pts[0][0]:
        return pts[0][1]
    if lead >= pts[-1][0]:
        return pts[-1][1]
    for (n0, r0), (n1, r1) in zip(pts, pts[1:]):
        if n0 <= lead <= n1:
            # interpolazione lineare di -ln rho (cioe' di sigma^2)
            s0 = -np.log(max(r0, 1e-6))
            s1 = -np.log(max(r1, 1e-6))
            w = (lead - n0) / float(n1 - n0)
            return float(np.exp(-(s0 + w * (s1 - s0))))
    return None


# ---------------------------------------------------------------------------
# RUMORE DI BANDA SENZA CASCATA (1.3.0.91)
# ---------------------------------------------------------------------------
# La cascata dyadica non e' piu' nel motore, ma il rumore per banda di
# `nowcast_ensemble.band_gain_arrays` richiede SOLO un guadagno g_b per banda e
# per lead e la forma del dominio: si costruisce direttamente da rho_b(n), la
# tabella MISURATA (6 ancore, +30/+60/+90 min, `docs/NOWCAST_SPECTRAL.md`).
# `g_b(n) = rho_b(n)` e' la frazione di ampiezza che resta coerente: la parte
# impredicibile diventa rumore con lo stesso spettro (potenza conservata).
#
# ORDINE: `nowcast_ensemble._half_band_index` indicizza 0 = lunghezza d'onda
# piu' LUNGA (>=64 px) ... ultima = 2-4 px. Con griglia 1 km/px le 6 bande
# coincidono con SPECTRAL_BANDS_KM. Se la griglia non e' ~1 km il rumore NON si
# applica (motivo dichiarato): le bande in km non sarebbero piu' quelle.
_BAND_ORDER_FOR_GAINS = ((64.0, 1e8), (32.0, 64.0), (16.0, 32.0),
                         (8.0, 16.0), (4.0, 8.0), (2.0, 4.0))


def _rho_band_at(table, lo, hi, lead):
    """rho_b(n) con l'ancora rho(0)=1 e interpolazione in log-sigma.

    Perche' l'ancora: la tabella misura solo +30/+60/+90. Usare rho(30) al lead
    5 (comportamento di `_rho_at`) decorrelerebbe subito tutta la banda fine,
    che a 5 minuti e' ancora coerente. L'ancora rho(0)=1 e' l'unica scelta non
    arbitraria: a lead 0 il campo e' quello osservato.
    """
    key = _spectral_key(lo, hi)
    row = (table or {}).get(key) or {}
    pts = sorted((int(k), float(v)) for k, v in row.items()
                 if v is not None and float(v) > 0)
    if not pts:
        return None
    pts = [(0, 1.0)] + pts
    lead = float(lead)
    if lead <= 0.0:
        return 1.0
    if lead >= pts[-1][0]:
        return pts[-1][1]
    for (n0, r0), (n1, r1) in zip(pts, pts[1:]):
        if n0 <= lead <= n1:
            s0 = -np.log(max(r0, 1e-6))
            s1 = -np.log(max(r1, 1e-6))
            w = (lead - n0) / float(n1 - n0)
            return float(np.exp(-(s0 + w * (s1 - s0))))
    return None


def _band_gains_by_lead(rho_table, leads):
    """{lead: [g_b]} per `ensemble_mod.band_state_from_gains`, o {}."""
    out = {}
    for lead in leads:
        row = []
        for lo, hi in _BAND_ORDER_FOR_GAINS:
            g = _rho_band_at(rho_table, lo, hi, lead)
            if g is None:
                row = None
                break
            row.append(round(float(min(1.0, max(0.0, g))), 6))
        if row is not None:
            out[int(lead)] = row
    return out


def spectral_bandpass(field, pixel_km, lo, hi):
    """Banda radiale dyadica via FFT (cicli/km)."""
    f = np.asarray(field, np.float32)
    F = np.fft.rfft2(f)
    ny, nx = f.shape
    ky = np.fft.fftfreq(ny, d=pixel_km)[:, None]
    kx = np.fft.rfftfreq(nx, d=pixel_km)[None, :]
    k = np.sqrt(kx * kx + ky * ky)
    m = (k >= 1.0 / float(hi)) & (k < 1.0 / float(lo))
    return np.fft.irfft2(F * m, s=f.shape).astype(np.float32)


def _spectral_noise(rng, shape, pixel_km, corr_km, domain):
    """Gaussiano spazialmente correlato via FFT (nessun filtro a 384 px).

    Il filtro spaziale gaussiano con sigma fino a 3*128 km costava secondi
    per banda; lo shaping in k-space costa un FFT e la stessa correlazione.
    """
    ny, nx = shape
    z = rng.standard_normal(shape).astype(np.float32)
    ky = np.fft.fftfreq(ny, d=float(pixel_km))[:, None]
    kx = np.fft.rfftfreq(nx, d=float(pixel_km))[None, :]
    k = np.sqrt(kx * kx + ky * ky)
    f = 1.0 / max(float(corr_km), 1e-6)
    F = np.fft.rfft2(z) * np.exp(-0.5 * (k / f) ** 2)
    out = np.fft.irfft2(F, s=shape).astype(np.float32)
    d = np.asarray(domain, bool) & np.isfinite(out)
    if int(d.sum()) > 10:
        out = (out - float(out[d].mean())) / max(float(out[d].std()), 1e-6)
    return np.where(d, out, 0.0).astype(np.float32)


def spectral_evolve(field, domain, lead, pixel_km, cfg, rng):
    """G_b = exp(m - sigma^2/2 + sigma*eps), applicato per banda in log.

    m_area = 0 (nessun trend d'area). m_intensity e' un valore scalare
    dichiarato in config (default 0): la versione condizionata per cella
    richiede il trend per regione e non viene inventata qui.
    """
    a = np.clip(np.asarray(field, np.float32), 0.0, None)
    dom = np.asarray(domain, bool)
    base = np.log1p(a).astype(np.float32)
    rho_table = dict(SPECTRAL_RHO)
    rho_table.update(cfg.get("rho") or {})
    sigma_model = float(cfg.get("sigma_model") or 0.0)
    sigma_max = float(cfg.get("sigma_max") or 1.5)
    corr_mult = float(cfg.get("epsilon_corr_mult") or 3.0)
    normalize_gain = bool(cfg.get("normalize_gain", True))
    _m_by_lead = cfg.get("m_intensity_by_lead") or {}
    m_int = float(_m_by_lead.get(str(lead), cfg.get("m_intensity") or 0.0))
    m_area = 0.0
    out = base.copy()
    bands = []
    _bands = cfg.get("bands_km") or SPECTRAL_BANDS_KM
    for i, _pair in enumerate(_bands):
        lo = float(_pair[0])
        hi = 1e9 if (_pair[1] is None or float(_pair[1]) >= 1e8) else float(
            _pair[1])
        rho = _rho_at(rho_table, lo, hi, lead)
        if rho is None:
            continue
        sig2 = -2.0 * float(np.log(max(rho, 1e-6))) + sigma_model ** 2
        sigma_raw = float(np.sqrt(max(sig2, 0.0)))
        sigma = min(sigma_raw, max(0.0, sigma_max))
        if sigma <= 0:
            continue
        mid = float(np.sqrt(lo * min(hi, 128.0)))
        eps = _spectral_noise(rng, a.shape, pixel_km,
                              corr_mult * mid, dom)
        gain = m_area + m_int - 0.5 * sigma ** 2 + sigma * eps
        # Normalizzazione della realizzazione: E[G] ~ exp(m) sul dominio.
        # Senza, una singola estrazione lognormale con sigma alto puo'
        # spostare l'energia media (misurato: bias 5 mm/h 5,4 a +15).
        if normalize_gain and bool(dom.any()):
            _gm = float(np.mean(np.exp(np.clip(gain[dom], -20, 20))))
            if _gm > 1e-6:
                gain = gain - float(np.log(_gm)) + m_area + m_int
        b = spectral_bandpass(base, pixel_km, lo, hi)
        out += b * gain
        bands.append({
            "band_km": [lo, (None if hi >= 1e8 else hi)],
            "rho": round(float(rho), 4),
            "sigma": round(sigma, 4),
            "sigma_raw": round(sigma_raw, 4),
            "m": round(m_area + m_int, 5),
        })
    # L'evoluzione non CREA pioggia dal nulla: i pixel asciutti restano 0.
    active = dom & (a > RAIN_MIN_MMH)
    out = np.where(active & np.isfinite(out), np.expm1(out), 0.0)
    out = np.clip(out, 0.0, None).astype(np.float32)
    info = {
        "applied": True, "method": "spectral_lognormal",
        "bands": bands, "rho_source": "measured_6_anchors",
        "m_area": 0.0, "m_intensity": round(m_int, 5),
        "sigma_model": sigma_model,
        "note": ("G=exp(m-sigma^2/2+sigma*eps) per banda; m_area=0; "
                 "E[G]=exp(m)."),
    }
    return out, info


def hf_stats(field, domain, sigma_px=HF_RESTORE_SIGMA_PX):
    """(varianza alto-pass, varianza totale) sul nucleo dell'eco."""
    from scipy import ndimage as ndi
    a = np.asarray(field, np.float32)
    d = np.asarray(domain, bool) & np.isfinite(a) & (a > RAIN_MIN_MMH)
    core = ndi.binary_erosion(d, iterations=2)
    if int(core.sum()) < 100:
        core = d
    if int(core.sum()) < 100:
        return None, None
    hp = a - ndi.gaussian_filter(a, float(sigma_px), mode="nearest")
    return float(np.var(hp[core])), float(np.var(a[core]))


def restore_hf(field, ref_var, lead_min, domain,
               level=HF_RESTORE_LEVEL,
               growth=HF_RESTORE_GROWTH_PER_90MIN,
               sigma_px=HF_RESTORE_SIGMA_PX):
    """Unsharp deterministico che riporta l'HF al livello dell'analisi.

    `out = field + lam*(field - smooth)`, `lam` risolto per
    `var_hp(out) = level * ref_var * (1 + growth*lead/90)`. Nessun rumore:
    non crea pioggia dal nulla e non introduce stipple. Ritorna (campo, info).
    """
    from scipy import ndimage as ndi
    a = np.asarray(field, np.float32)
    d = np.asarray(domain, bool)
    info = {"applied": False, "null_reason": None, "lambda": 0.0,
            "level": round(float(level), 4),
            "growth_per_90min": round(float(growth), 4),
            "sigma_px": round(float(sigma_px), 3),
            "hf_before": None, "hf_after": None,
            "mass_before": None, "mass_after": None,
            "mass_scale": 1.0, "mass_neutral": True}
    cur, _tot = hf_stats(a, d, sigma_px)
    if cur is None or ref_var is None or float(ref_var) <= 0.0:
        info["null_reason"] = "hf_reference_unavailable"
        return a, info
    info["hf_before"] = round(cur, 8)
    target = (float(ref_var) * float(level)
              * (1.0 + float(growth) * float(lead_min) / 90.0))
    if cur >= target:
        info["null_reason"] = "already_above_target"
        info["hf_after"] = info["hf_before"]
        return a, info
    hp = a - ndi.gaussian_filter(a, float(sigma_px), mode="nearest")
    core = ndi.binary_erosion(d & (a > RAIN_MIN_MMH), iterations=2)
    if int(core.sum()) < 100:
        core = d & (a > RAIN_MIN_MMH)
    if int(core.sum()) < 100:
        info["null_reason"] = "rain_core_too_small"
        return a, info

    def hf_of(lam):
        out = a + np.float32(lam) * hp
        out = np.where(d, out, 0.0)
        o2 = out - ndi.gaussian_filter(out, float(sigma_px),
                                       mode="nearest")
        return float(np.var(o2[core]))

    lo, hi = 0.0, 8.0
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        if hf_of(mid) < target:
            lo = mid
        else:
            hi = mid
    lam = 0.5 * (lo + hi)
    out = a + np.float32(lam) * hp
    out = np.where(d, out, 0.0)
    np.maximum(out, 0.0, out=out)
    # F1 (1.3.2.37): HF NEUTRO SULLA MASSA. L'unsharp (e il clip a 0) puo'
    # aggiungere massa dopo il mass-cap del trasporto: il campo viene
    # riscalato alla massa PRE-HF dentro il dominio (massa post/pre = 1).
    pre_mass = float(np.asarray(a, np.float64)[d].sum())
    post_mass = float(np.asarray(out, np.float64)[d].sum())
    mass_scale = 1.0
    if pre_mass > 0.0 and post_mass > 0.0 and post_mass != pre_mass:
        mass_scale = pre_mass / post_mass
        out *= np.float32(mass_scale)
    info["applied"] = True
    info["lambda"] = round(float(lam), 6)
    info["hf_after"] = round(hf_of(lam), 8)
    info["mass_before"] = round(pre_mass, 4)
    info["mass_after"] = round(float(np.asarray(out, np.float64)[d].sum()), 4)
    info["mass_scale"] = round(float(mass_scale), 8)
    return out.astype(np.float32), info


def compute(bundle, config, clock, warnings, out_dir=None, orographic=None,
            stau=None):
    """Calcola il nowcast. Ritorna (payload, campi_nativi).

    `campi_nativi` = {lead_min: ndarray mm/h} piu' `_domain`, `_grid`, `_rd`
    per la validazione offline (nessun secondo calcolo).

    `orographic=None` -> si usa il flag `orographic_enhancement.enabled` della
    config; True/False lo forzano (usato dall'A/B di `nowcast_verify`).
    `stau=None` -> si usa il flag `orographic_stau.enabled` della config
    (SPERIMENTALE, default False); True/False lo forzano per test/backtest.
    """
    leads = leads_min(config)
    reanchor_min = reanchor_window_min(config)
    frames, origin = collect_frames(bundle, config, clock, warnings)
    if not frames:
        return _unavailable("sri_unavailable", clock,
                            {"frames_origin": origin}), None
    if len(frames) < 3:
        return _unavailable("sri_frames_lt_3", clock,
                            {"frames_origin": origin,
                             "frames_used": len(frames)}), None

    latest, domain, latest_ts = frames[-1]
    if float((latest > RAIN_MIN_MMH).sum()) == 0:
        # Trasporto puro: se l'ultimo campo e' asciutto non c'e' nulla da
        # spostare (il nowcast non genera pioggia). Le NUVOLE restano un
        # CONTESTO utile proprio qui: si costruiscono lo stesso, con il
        # raster SRI della griglia (non serve il moto).
        _rd0 = _bundle_raster(bundle, latest_ts)
        if _rd0 is None:
            _rd0 = _fallback_raster(config, clock, latest_ts, warnings)
        _cloud_cfg = dict(config.get("nowcast_clouds") or {})
        if _rd0 is not None and bool(_cloud_cfg.get("enabled", True)):
            _cloud0 = clouds_mod.build(bundle, config, clock, latest_ts,
                                       _rd0, warnings)
        else:
            _cloud0 = {"info": clouds_mod.disabled_info(
                "sri_grid_unavailable" if _rd0 is None else
                "disabled_by_config")}
        _extra = {"frames_origin": origin, "frames_used": len(frames),
                  "clouds": clouds_mod.payload(_cloud0)}
        _native0 = None
        if _rd0 is not None:
            _grid0 = _output_grid(_rd0)
            _extra["grid"] = {k: v for k, v in _grid0.items()
                              if k != "dst_transform"}
            _native0 = {"_clouds": _cloud0, "_rd": _rd0, "_grid": _grid0,
                        "_domain": domain, "_slot": _iso(latest_ts)}
        return _unavailable("no_rain_in_latest_frame", clock, _extra), _native0

    # BANDA DEGLI INTERVALLI (2026-11-27): il moto usa il dt REALE; le coppie
    # fuori banda sono scartate. Configurabile se un fornitore cambia cadenza.
    _band = config.get("nowcast_pair_dt_band_s") or PAIR_DT_BAND_S
    try:
        _band = (float(_band[0]), float(_band[1]))
    except (TypeError, ValueError, IndexError):
        _band = PAIR_DT_BAND_S
    motion = estimate_motion(frames, warnings, band_s=_band)
    if motion is None:
        # anche senza moto i buchi vanno DICHIARATI, non solo loggati
        _slots0 = [int(f[2]) for f in frames]
        _int0 = [round((_slots0[i + 1] - _slots0[i]) / 60000.0, 2)
                 for i in range(len(_slots0) - 1)]
        return _unavailable("motion_unavailable", clock,
                            {"frames_origin": origin,
                             "frames_used": len(frames),
                             "frame_intervals_min": _int0,
                             "gap_minutes": [x for x in _int0
                                             if x > float(_band[1]) / 60.0],
                             "motion_pair_dt_band_s": list(_band),
                             "lead_origin": "source_slot"}), None

    rd = None
    # il raster SRI piu' recente serve per griglia/CRS (il tuple non lo porta)
    for slot, by_name in ((getattr(bundle, "dpc_bundle", None) or {})
                          .get("entries") or {}).items():
        e = (by_name or {}).get("sri")
        if (e or {}).get("raster") is not None and \
                int(e["raster"].time_ms) == latest_ts:
            rd = e["raster"]
            break
    if rd is None:
        rd = _fallback_raster(config, clock, latest_ts, warnings)
    if rd is None:
        return _unavailable("sri_grid_unavailable", clock,
                            {"frames_origin": origin,
                             "frames_used": len(frames)}), None

    pixel_km = _pixel_km(rd)
    step_s = STEP_MIN * 60
    u0, v0, motion_info = resolve_motion(motion, latest, domain, pixel_km,
                                         step_s)
    rain = domain & (latest > RAIN_MIN_MMH)
    # C3 (1.3.1.7): MOTO A SCALA GRANDE (`sm20`). Lo smoothing e' applicato
    # al moto RISOLTO (cap + riempimento + mediana), PRIMA dell'estensione:
    # applicato al moto finale (gia' esteso e regolarizzato a 100 km) non
    # cambia nulla (misurato: +0,0001 di CSI5 a +30). Il campo sm20 passa poi
    # per estensione, fattore di velocita' e una proiezione divergence-free a
    # 20 km, cosi' il segnale a 20 px non viene filtrato via. Si usa SOLO per
    # i lead <= +60; a +65..+90 resta il moto denso invariato (a +90
    # l'ablazione perdeva -0,008 di CSI5). `off` riproduce la 1.3.1.6.
    scale_mode = motion_scale_mode(config)
    if scale_mode == MOTION_SCALE:
        us0, vs0, scale_info = smooth_motion_large_scale(u0, v0, rain)
    else:
        us0, vs0 = u0.copy(), v0.copy()
        scale_info = {
            "applied": False, "mode": "off",
            "level_px": int(MOTION_SCALE_SMOOTHING_PX),
            "sigma_px": float(MOTION_SCALE_SIGMA_PX),
            "method": MOTION_SCALE_METHOD,
            "rain_pixels": int(rain.sum()), "pixels_changed": 0,
            "median_abs_change_px": None, "p95_abs_change_px": None,
            "null_reason": "disabled_by_config",
        }
    u, v, extend_info = extend_motion(u0, v0, domain)
    if scale_info.get("applied"):
        us, vs, scale_extend = extend_motion(us0, vs0, domain)
    else:
        us, vs = us0, vs0
        scale_extend = {"extended": False, "method": MOTION_EXTEND_METHOD,
                        "sigma_px": int(MOTION_EXTEND_SIGMA_PX),
                        "pixels_known": 0, "pixels_from_zero": 0,
                        "null_reason": "not_applied"}
    # FATTORE DI VELOCITA' (taratura dichiarata): vedi MOTION_SPEED_FACTOR.
    # Override per il motore di ricerca `nowcast_motion_speed_factor`.
    try:
        speed_factor = float(config.get("nowcast_motion_speed_factor")
                             if config.get("nowcast_motion_speed_factor")
                             is not None else MOTION_SPEED_FACTOR)
    except (TypeError, ValueError):
        speed_factor = MOTION_SPEED_FACTOR
    if speed_factor != 1.0:
        u = u * np.float32(speed_factor)
        v = v * np.float32(speed_factor)
        if scale_info.get("applied"):
            us = us * np.float32(speed_factor)
            vs = vs * np.float32(speed_factor)
    # REGOLARIZZAZIONE DEL MOTO: rimuove la divergenza a scala di cella
    # (vedi `regularize_motion`). `nowcast_motion_divergence_sigma_km = 0`
    # disattiva (A/B); il default e' la costante dichiarata.
    sigma_km = config.get("nowcast_motion_divergence_sigma_km",
                          MOTION_DIVERGENCE_SIGMA_KM)
    try:
        sigma_km = float(sigma_km)
    except (TypeError, ValueError):
        sigma_km = MOTION_DIVERGENCE_SIGMA_KM
    sigma_px = (sigma_km / pixel_km) if sigma_km > 0 else 0.0
    u, v, reg_info = regularize_motion(u, v, sigma_px)
    reg_info["sigma_km"] = round(float(sigma_km), 3)
    # Proiezione divergence-free del campo sm20: 20 km (non 100), perche' il
    # filtro a 100 km cancellava il segnale a 20 px (misurato, v. costante).
    scale_sigma_km = config.get("nowcast_motion_scale_divergence_sigma_km",
                                MOTION_SCALE_DIVERGENCE_SIGMA_KM)
    try:
        scale_sigma_km = float(scale_sigma_km)
    except (TypeError, ValueError):
        scale_sigma_km = MOTION_SCALE_DIVERGENCE_SIGMA_KM
    if scale_info.get("applied") and scale_sigma_km > 0:
        us, vs, scale_reg = regularize_motion(
            us, vs, scale_sigma_km / pixel_km)
    else:
        scale_reg = {"method": MOTION_DIVERGENCE_METHOD, "applied": False,
                     "null_reason": ("not_applied"
                                     if not scale_info.get("applied")
                                     else "sigma_zero"),
                     "divergence_before": None, "divergence_after": None}
    scale_reg["sigma_km"] = round(float(scale_sigma_km), 3)
    scale_info["stage"] = "after_resolve_before_extend"
    scale_info["extend"] = scale_extend
    scale_info["regularization"] = scale_reg
    try:
        _blend_cfg = config.get("nowcast_motion_scale_blend_leads")
        if _blend_cfg is None:
            blend_start, blend_end = MOTION_SCALE_BLEND_LEADS
        else:
            blend_start, blend_end = float(_blend_cfg[0]), float(_blend_cfg[1])
    except (TypeError, ValueError, IndexError):
        blend_start, blend_end = MOTION_SCALE_BLEND_LEADS
    blend_hard = bool(blend_end <= blend_start)

    def _scale_weight(lead_min):
        """Peso del moto DENSO (0 = sm20, 1 = denso) al lead dato."""
        if not scale_used:
            return 0.0
        if blend_hard:
            return 0.0 if int(lead_min) <= blend_start else 1.0
        if float(lead_min) <= blend_start:
            return 0.0
        if float(lead_min) >= blend_end:
            return 1.0
        return ((float(lead_min) - blend_start)
                / (blend_end - blend_start))

    def _lead_motion(lead_min):
        w = _scale_weight(lead_min)
        if w <= 0.0:
            return u_scale, v_scale, 0.0
        if w >= 1.0:
            return u, v, 1.0
        lu = (u_scale * np.float32(1.0 - w)
              + u * np.float32(w)).astype(np.float32)
        lv = (v_scale * np.float32(1.0 - w)
              + v * np.float32(w)).astype(np.float32)
        return lu, lv, float(w)

    scale_used = bool(scale_info.get("applied"))
    if scale_used:
        u_scale, v_scale = us, vs
    else:
        u_scale, v_scale = u, v
    scale_leads = tuple(int(l) for l in leads
                        if _scale_weight(l) < 1.0)
    # `speed` e' il moto EFFETTIVO denso applicato ai lead > +60 (e il
    # riferimento per il monitor): resta invariato.
    speed = pixel_speed_kmh(u, v, pixel_km, step_s)
    speed_scale = (pixel_speed_kmh(u_scale, v_scale, pixel_km, step_s)
                   if scale_used else None)
    grid = _output_grid(rd)
    # TREND PER CELLE CONVETTIVE (V-a) — SPENTO IN PRODUZIONE DAL 2026-12-01:
    # con UNA sola interpolazione per frame il rho d'area e' negativo in tutti
    # i regimi (vedi config.nowcast_trend e docs/NOWCAST_TREND.md). Il ramo
    # resta solo per i test storici del modulo: non riaccendere.
    trend_cfg = dict(config.get("nowcast_trend") or {})
    trend_state = None
    trend_lead_info = {}
    if bool(trend_cfg.get("enabled")):
        try:
            trend_state = trend_mod.prepare(frames, u, v, domain, trend_cfg)
        except Exception as exc:      # layer additivo: il nowcast resta
            warnings.append("nowcast trend: prepare failed ({}:{})".format(
                exc.__class__.__name__, exc))
            trend_state = None
    else:
        trend_state = {
            "info": trend_mod.disabled_info(
                str(trend_cfg.get("disabled_reason")
                    or "disabled_by_config"), trend_cfg),
            "labels": None, "regions": {}}
        trend_state["info"]["per_lead"] = {}
    # EROSIONE DEL NUCLEO (V4, 2026-11-27): applicata DOPO HF, altrimenti il
    # ripristino HF riporterebbe sopra 5 i pixel erosi. Tocca solo >5 mm/h.
    decay_cfg = dict(config.get("nowcast_decay") or {})
    decay_enabled = bool(decay_cfg.get("enabled", True))
    decay_lead_info = {}
    # RIPRISTINO HF: riferimento = varianza alto-pass dell'ANALISI (raster
    # nativo, stesso dominio). Se il riferimento non e' calcolabile il
    # ripristino e' spento con motivo, non simula nulla.
    spectral_cfg = dict(config.get("nowcast_spectral") or {})
    spectral_enabled = bool(spectral_cfg.get("enabled", False))
    spectral_lead_info = {}
    transport_base = {}
    _spectral_counter = [0]

    def _spectral_post(field, lead):
        """Gain spettrale per membro dell'ensemble (una estrazione)."""
        if not spectral_enabled:
            return field
        _spectral_counter[0] += 1
        rng = np.random.default_rng(
            int(latest_ts) // 60000 * 1000003 + _spectral_counter[0] * 7919)
        out, _info = spectral_evolve(field, domain, lead, pixel_km,
                                     spectral_cfg, rng)
        return out

    hf_cfg = dict(config.get("nowcast_hf_restore") or {})
    hf_enabled = bool(hf_cfg.get("enabled", True))
    hf_sigma = float(hf_cfg.get("sigma_px") or HF_RESTORE_SIGMA_PX)
    hf_level = float(hf_cfg.get("level") or HF_RESTORE_LEVEL)
    hf_growth = float(hf_cfg.get("growth_per_90min")
                      if hf_cfg.get("growth_per_90min") is not None
                      else HF_RESTORE_GROWTH_PER_90MIN)
    ref_hf, _ref_tot = hf_stats(latest, domain, hf_sigma)
    hf_lead_info = {}
    hf_null_reason = None
    if not hf_enabled:
        hf_null_reason = "disabled_by_config"
    elif ref_hf is None:
        hf_null_reason = "hf_reference_unavailable"
        hf_enabled = False

    native = {}
    # NUVOLE IR (contesto, non pioggia): con nowcast_clouds.per_lead (default
    # dal 2026-12-19) il campo °C viene advetto a ogni lead come la pioggia;
    # `per_lead:false` resta la singola immagine ferma legacy.
    cloud_cfg = dict(config.get("nowcast_clouds") or {})
    if bool(cloud_cfg.get("enabled", True)):
        cloud_state = clouds_mod.build(bundle, config, clock, latest_ts, rd,
                                       warnings)
    else:
        cloud_state = {"info": clouds_mod.disabled_info("disabled_by_config")}
    if (cloud_state.get("info") or {}).get("available"):
        native["_clouds"] = cloud_state
        _ctemp = np.asarray(cloud_state.get("temp"), np.float32)
        _cvalid = np.asarray(cloud_state.get("valid"), bool)
        if _ctemp.shape == domain.shape:
            cloud_state["temp_native"] = np.where(_cvalid, _ctemp, 0.0).astype(
                np.float32)
            cloud_state["frames"] = {}
            _ci = cloud_state.get("info") or {}
            _ci["method"] = "advected"
            _ci.setdefault("advection", {})
            _ci["advection"].update({
                "transport": "coarse_warp_temperature",
                "kernel": "bilinear",
                "one_warp_per_lead": True,
                "speed_factor": float(speed_factor),
                "lead_min": [int(x) for x in leads],
                "vector_frame": "output_grid",
                "output_resolution_m": float(
                    grid.get("resolution_m") or 1500.0),
                "note": ("Nuvole traslate col moto del nowcast: contesto "
                         "estrapolato, non previsione di pioggia ne' della "
                         "nuvola."),
            })
            # 2026-12-19: advezione sulla GRIGLIA OUTPUT (una sola
            # reproiezione della base invece di 18): risparmio misurato
            # ~10 s CPU sul caso reale 2026-12-19T10:30Z.
            try:
                _tp = reproject_to_grid(
                    np.asarray(cloud_state.get("temp"), np.float32),
                    _cvalid, cloud_state.get("rd") or rd, grid,
                    resampling="bilinear", clamp_min=None)
                cloud_state["temp_pub"] = _tp
                cloud_state["domain_pub"] = reproject_to_grid(
                    np.asarray(domain, np.float32),
                    np.asarray(domain, bool), rd, grid,
                    resampling="nearest", clamp_min=None) >= 0.5
                cloud_state["frames_on_output_grid"] = True
                cloud_state["_adv_temp"] = np.where(
                    np.isfinite(_tp), _tp, 0.0).astype(np.float32)
                cloud_state["_adv_domain"] = cloud_state["domain_pub"]
            except Exception as exc:
                warnings.append(
                    "clouds: output-grid prep failed ({}:{})".format(
                        exc.__class__.__name__, exc))
                cloud_state["frames_on_output_grid"] = False
    stepped = latest.copy()
    # C3: seconda traiettoria solo per lo stato incrementale (`steps`); nel
    # path di produzione (`single`/`coarse`) ogni lead e' indipendente.
    stepped_scale = latest.copy() if scale_used else None
    done = 0
    mass_capped = 0
    mass_scale = 1.0
    mass_scale_scale = 1.0
    mass_scale_by_lead = {}
    # TRASPORTO A SPOSTAMENTO COMPOSTO (default): un solo campionamento per
    # lead sullo spostamento TOTALE (v * lead), invece di `lead/5` passi
    # semi-Lagrangiani da 5 minuti ognuno con il proprio ricampionamento
    # (Germann & Zawadzki 2002/2003, "interpolate once"). Il vecchio schema
    # applica lo stesso filtro 6 volte a +30 e 12 a +60: misurato su un campo
    # sintetico a banda limitata, l'energia HF residua e' 0,18/0,13 contro
    # 0,88/0,71 del warp unico cubico, e la banda di Nyquist si svuota.
    # `nowcast_transport_mode="steps"` riproduce il vecchio schema per l'A/B.
    transport_mode = str(config.get("nowcast_transport_mode")
                         or "single").lower()
    if transport_mode not in ("single", "steps"):
        transport_mode = "single"
    transport_order = int(config.get("nowcast_transport_order") or 3)
    if transport_order not in (1, 3):
        transport_order = 3
    try:
        coarse_factor = int(config.get("nowcast_transport_coarse")
                            if config.get("nowcast_transport_coarse")
                            is not None else TRANSPORT_COARSE_FACTOR)
    except (TypeError, ValueError):
        coarse_factor = TRANSPORT_COARSE_FACTOR
    if coarse_factor < 1:
        coarse_factor = 0
    # Il PRIMO lead e' l'osservato (nessun coarse, nessun HF): il passaggio
    # dall'ultimo frame radar al primo nowcast non deve cambiare il dettaglio.
    first_lead_observed = bool(config.get("nowcast_first_lead_observed", True))
    transport_source = latest
    if (transport_mode == "single" and transport_order == 3
            and coarse_factor < 2):
        # pre-filtro di spline UNA volta: i lead differiscono solo per lo
        # spostamento, non per il campo di partenza
        from scipy import ndimage as _ndi
        transport_source = _ndi.spline_filter(
            np.asarray(latest, dtype=np.float32), order=3, mode="mirror")

    # ENHANCEMENT OROGRAFICO: precalcolato UNA volta sul raster nativo (la
    # quota e il vento NWP non dipendono dal lead), applicato a ogni frame
    # TRASPORTATO prima delle statistiche e della rampa alpha. Se la quota o
    # l'ambiente mancano, `ctx["applied"]` e' False con un motivo esplicito e
    # il campo resta il trasporto puro.
    oro_cfg = orography_mod.config_for(config)
    if orographic is not None:
        oro_cfg = dict(oro_cfg)
        oro_cfg["enabled"] = bool(orographic)
    oro_ctx = None
    try:
        oro_ctx = orography_mod.prepare(
            rd, {"orographic_enhancement": oro_cfg}, latest_ts, warnings)
    except Exception as exc:  # layer additivo: il nowcast resta il trasporto
        warnings.append("orographic: prepare failed (%s)" % exc)
        oro_ctx = {"schema": orography_mod.SCHEMA,
                   "enabled": bool(oro_cfg["enabled"]), "applied": False,
                   "null_reason": "prepare_error:%s" % exc.__class__.__name__}
    oro_lead_stats = {}
    # STAU OROGRAFICO SPERIMENTALE A PASSI (nowcast_stau.py): flag separato,
    # OFF di default; se spento prepare() esce subito senza leggere DEM/NWP.
    stau_cfg = stau_mod.config_for(config)
    if stau is not None:
        stau_cfg = dict(stau_cfg)
        stau_cfg["enabled"] = bool(stau)
    stau_ctx = None
    try:
        stau_ctx = stau_mod.prepare(
            rd, {"orographic_stau": stau_cfg}, latest_ts, warnings)
    except Exception as exc:  # layer sperimentale: il nowcast resta il trasporto
        warnings.append("orographic_stau: prepare failed (%s)" % exc)
        stau_ctx = {"schema": stau_mod.SCHEMA,
                    "enabled": bool(stau_cfg["enabled"]), "applied": False,
                    "null_reason": "prepare_error:%s" % exc.__class__.__name__,
                    "status": stau_mod.STATUS}
    stau_state = stau_mod.init_state()
    stau_lead_stats = {}
    _cloud_wind = None

    for lead in leads:
        # niente troncamento: u,v sono per 300 s, lo spostamento e' lead/300
        # in unita' frazionarie (i lead di produzione sono multipli di 5).
        steps_f = float(lead) / float(STEP_MIN)
        steps_i = int(round(steps_f))
        # C3: il moto a scala grande vale SOLO fino a +60. Oltre si torna al
        # moto denso, quindi il frame +65..+90 e' identico alla 1.3.1.6.
        # F2: nel trasporto single/coarse il moto e' il blend sm20->denso
        # del lead; nel path legacy `steps` resta lo switch netto a +60.
        use_scale = bool(scale_used
                         and int(lead) <= MOTION_SCALE_MAX_LEAD_MIN)
        if transport_mode == "steps":
            lead_u = u_scale if use_scale else u
            lead_v = v_scale if use_scale else v
        else:
            lead_u, lead_v, _lead_w = _lead_motion(lead)
        if first_lead_observed and int(lead) == 5:
            # Primo frame = osservato esatto: nessun coarse, nessun HF,
            # nessuna erosione. Il player non deve mostrare un salto.
            stepped = np.asarray(latest, np.float32).copy()
            mass_scale = 1.0
            stepped_for_lead = stepped
            mass_scale_for_lead = 1.0
            mass_scale_by_lead[lead] = 1.0
        elif coarse_factor >= 2:
            # TRASPORTO A 3 KM (media a blocchi + warp + upsample): niente
            # bordi frastagliati e niente nastri. Il mass cap e' dentro.
            stepped_for_lead, mass_scale_for_lead = coarse_warp(
                latest, domain, lead_u, lead_v, lead, factor=coarse_factor,
                order=transport_order)
            if mass_scale_for_lead < 1.0:
                mass_capped += 1
            mass_scale_by_lead[lead] = round(float(mass_scale_for_lead), 8)
        elif transport_mode == "single":
            # spostamento TOTALE in pixel: u,v sono per STEP_MIN (5 min)
            tot_u = (lead_u * np.float32(steps_f)).astype(np.float32)
            tot_v = (lead_v * np.float32(steps_f)).astype(np.float32)
            smp, inside = _warp(transport_source, -tot_u, -tot_v,
                                order=transport_order,
                                prefilter=(transport_source is latest))
            stepped_for_lead = np.where(inside & domain, smp,
                                        0.0).astype(np.float32)
            before = float(latest[domain].sum())
            cur = float(stepped_for_lead.sum())
            # CAP DELLA SOLA CRESCITA, come nel path a passi: il cubico ha
            # lobi negativi e puo' aggiungere massa. Il calo (pioggia che esce
            # dal dominio) resta: non viene re-inflazza.
            mass_scale_for_lead = 1.0
            if cur > before > 0.0:
                mass_scale_for_lead = before / cur
                stepped_for_lead *= np.float32(mass_scale_for_lead)
                mass_capped += 1
            mass_scale_by_lead[lead] = round(float(mass_scale_for_lead), 8)
        else:
            while done < steps_i:
                before = float(stepped.sum())
                stepped = semi_lagrangian(stepped, u, v, 1, domain)
                # CAP DELLA SOLA CRESCITA (solo guadagno): il trasporto puro
                # non crea massa, lo schema di ricampionamento con un campo di
                # moto non divergenza-free invece la duplica. Il calo (pioggia
                # che esce dal dominio) resta: non viene re-inflazza.
                cur = float(stepped.sum())
                if cur > before > 0.0:
                    stepped *= np.float32(before / cur)
                    mass_scale *= before / cur
                    if not use_scale:
                        mass_capped += 1
                if stepped_scale is not None:
                    before_s = float(stepped_scale.sum())
                    stepped_scale = semi_lagrangian(
                        stepped_scale, u_scale, v_scale, 1, domain)
                    cur_s = float(stepped_scale.sum())
                    if cur_s > before_s > 0.0:
                        stepped_scale *= np.float32(before_s / cur_s)
                        mass_scale_scale *= before_s / cur_s
                        if use_scale:
                            mass_capped += 1
                done += 1
            if use_scale:
                stepped_for_lead = stepped_scale
                mass_scale_for_lead = mass_scale_scale
            else:
                stepped_for_lead = stepped
                mass_scale_for_lead = mass_scale
            mass_scale_by_lead[lead] = round(float(mass_scale_for_lead), 8)
        if trend_state is not None and \
                bool((trend_state.get("info") or {}).get("enabled")):
            stepped_for_lead, _trend_info = trend_mod.apply(
                stepped_for_lead, lead, trend_state, u, v, domain)
            trend_lead_info[lead] = _trend_info
        if oro_ctx and oro_ctx.get("applied"):
            corrected, st = orography_mod.apply(stepped_for_lead, oro_ctx,
                                                oro_cfg)
            native[lead] = corrected
            oro_lead_stats[lead] = st
        else:
            native[lead] = stepped_for_lead
        # NUVOLE: stessa advezione del nowcast, sul campo °C continuo.
        # `method: advected` nel payload: e' un'estrapolazione dichiarata,
        # non una previsione della nuvola.
        if native.get("_clouds") is not None and \
                (native["_clouds"].get("info") or {}).get("available") and \
                native["_clouds"].get("temp_native") is not None:
            # TRASLAZIONE RIGIDA: un solo vettore globale, non u,v per pixel.
            # Il vento di guida si legge UNA volta (stesso valore per tutti i lead).
            if _cloud_wind is None:
                _cloud_wind = _load_steering_wind(
                    config or {}, int(latest_ts), grid)
            _wind, _wmeta = _cloud_wind
            _safe_i = native.get("_clouds") or {}
            _pv = (_safe_i.get("info") or {}).get("phase_vector") or {}
            _pp = _pv.get("px_per_5min") if isinstance(_pv, dict) else None
            # Campo e dominio su cui si advetta: griglia output se pronta
            # (default), altrimenti sorgente. `_to_out` converte i vettori
            # di fallback da px sorgente a px griglia output.
            _cadv_f = _safe_i.get("_adv_temp")
            _cadv_d = _safe_i.get("_adv_domain")
            if _cadv_f is None:
                _cadv_f = _safe_i.get("temp_native")
                _cadv_d = domain
            if "_to_out" not in _safe_i:
                try:
                    _skm = _pixel_km(_safe_i.get("rd") or rd)
                except Exception:
                    _skm = 1.0
                _dkm = float(grid.get("resolution_m") or 1500.0) / 1000.0
                _safe_i["_to_out"] = (_skm / _dkm) if _dkm > 0 else 1.0
            _to_out = float(_safe_i.get("_to_out") or 1.0)
            if _wind:
                _cu, _cv, _cn = _wind[0], _wind[1], -2
                _src = "nwp_wind_850_700hPa"
            elif _pp and (abs(float(_pp[0])) + abs(float(_pp[1]))) > 0.1:
                _cu = float(_pp[0]) * _to_out
                _cv = float(_pp[1]) * _to_out
                _cn = -1
                _src = "phase_correlation_ir"
            else:
                _gu, _gv, _cn = global_cloud_motion(u, v, domain)
                _cu, _cv = _gu * _to_out, _gv * _to_out
                _src = "rain_motion_median_filtered"
            _U = np.full(_cadv_f.shape, _cu, dtype=np.float32)
            _V = np.full(_cadv_f.shape, _cv, dtype=np.float32)
            _adv = advect_cloud_temperature(
                _cadv_f, _cadv_d, _U, _V, lead,
                coarse_factor=(coarse_factor if coarse_factor >= 2 else 1),
                transport_mode=transport_mode)
            _hist = native["_clouds"].get("history")
            if "_etrend" not in native["_clouds"]:
                native["_clouds"]["_etrend"] = cloud_evolution_trend(
                    _hist, _cu, _cv, _adv.shape)
            _etr = native["_clouds"].get("_etrend")
            if _etr:
                _corr = np.nan_to_num(
                    _etr["dt"] * float(lead) -
                    _etr["da"] * float(lead) * 10.0,
                    nan=0.0, posinf=0.0, neginf=0.0)
                _corr = np.clip(_corr, -6.0, 6.0)
                if _corr.shape != _adv.shape:
                    from scipy import ndimage as _ndi2
                    _corr = _ndi2.zoom(
                        _corr,
                        (float(_adv.shape[0]) / _corr.shape[0],
                         float(_adv.shape[1]) / _corr.shape[1]), order=1)
                    _corr = _corr[:_adv.shape[0], :_adv.shape[1]]
                _adv = _adv + _corr
                native["_clouds"]["info"]["evolution"] = {
                    "applied": True, "method": _etr["method"],
                    "history_slots": _etr["history_slots"],
                    "max_dt_c": round(float(np.nanmax(_etr["dt"])), 4),
                    "min_dt_c": round(float(np.nanmin(_etr["dt"])), 4),
                    "max_da_frac": round(float(np.nanmax(_etr["da"])), 5),
                    "limit_c": 6.0,
                }
                # Il blocco evolution viene copiato nel payload da run()
                # (qui non esiste la variabile locale payload).
            native["_clouds"].setdefault("frames", {})[lead] = _adv
            native["_clouds"]["info"]["advection"]["motion"] = "rigid_global"
            native["_clouds"]["info"]["advection"]["vector_source"] = _src
            native["_clouds"]["info"]["advection"]["wind_meta"] = _wmeta
            native["_clouds"]["info"]["advection"]["global_vector"] = [
                round(_cu, 4), round(_cv, 4)]
            native["_clouds"]["info"]["advection"]["pixels_used"] = _cn
        if hf_enabled:
            native[lead], _hfi = restore_hf(
                native[lead], ref_hf, lead, domain, level=hf_level,
                growth=hf_growth, sigma_px=hf_sigma)
            hf_lead_info[lead] = _hfi
        if decay_enabled:
            native[lead], _din = decay_mod.apply(
                native[lead], lead, u, v, domain, decay_cfg)
            decay_lead_info[lead] = _din
        # STAU OROGRAFICO SPERIMENTALE: un passo per lead (fattore cumulato),
        # sul campo gia' trasportato/HF/decay. Il primo lead osservato (+5)
        # resta intatto; il blocco e' no-op quando il flag e' OFF.
        try:
            native[lead], _stau_step = stau_mod.step(
                native[lead], domain, int(lead), stau_state, stau_ctx,
                stau_cfg,
                skip=bool(first_lead_observed and int(lead) == 5))
            stau_lead_stats[int(lead)] = _stau_step
        except Exception as exc:
            warnings.append("orographic_stau: step failed (%s)" % exc)
            stau_lead_stats[int(lead)] = {
                "applied": False,
                "null_reason": "step_error:%s" % exc.__class__.__name__}
        # EVOLUZIONE SPETTRALE LOGNORMALE: il campo deterministico prende
        # una estrazione; l'ensemble (sotto) riceve una estrazione per
        # membro sui trasporti PRE-spettrali, per non contare due volte.
        transport_base[lead] = np.asarray(native[lead], np.float32).copy()
        if spectral_enabled:
            _rng = np.random.default_rng(
                int(latest_ts) // 60000 * 1000003 + int(lead) * 104729)
            native[lead], _sinfo = spectral_evolve(
                native[lead], domain, lead, pixel_km, spectral_cfg, _rng)
            spectral_lead_info[lead] = _sinfo
        if first_lead_observed and int(lead) == 5:
            # Override finale: qualunque correzione (oro, HF, erosione,
            # spettrale) NON tocca il primo frame.
            native[lead] = np.asarray(latest, np.float32).copy()
            hf_lead_info[lead] = {"applied": False,
                                  "null_reason": "first_lead_observed"}
            decay_lead_info[lead] = {"applied": False,
                                     "null_reason": "first_lead_observed"}

    oro_block = orography_mod.summarize(oro_ctx)
    stau_block = stau_mod.summarize(stau_ctx, stau_lead_stats)
    reliability = reliability_for(bundle, config, out_dir)
    if oro_block.get("applied") and oro_lead_stats:
        off = [oro_lead_stats[l] for l in OFFICIAL_LEADS if l in oro_lead_stats]
        if off:
            oro_block["delta_mean_mm_h"] = round(
                float(np.mean([s["delta_mean_mm_h"] for s in off])), 4)
            oro_block["delta_max_mm_h"] = round(
                float(np.max([s["delta_max_mm_h"] for s in off])), 4)
            oro_block["pixels_changed_max"] = int(
                max(s["pixels_changed"] for s in off))
            # nomi espliciti richiesti dal contratto del layer
            oro_block["cells_corrected"] = oro_block["pixels_changed_max"]
            oro_block["upslope_mean_ms"] = (oro_block.get("upslope_ms") or {}).get("mean")
            oro_block["delta_mean_scope"] = (
                "media del delta sui soli pixel cambiati, mediata sui lead "
                "ufficiali 15/30/60; delta_max_mm_h = massimo sui lead ufficiali")
        oro_block["per_lead"] = {
            str(k): {kk: vv for kk, vv in v.items() if kk != "applied"}
            for k, v in sorted(oro_lead_stats.items())}
        oro_block["env_time"] = _iso(latest_ts)
        oro_block["env_held_constant_over_horizon"] = True

    # INTERVALLI REALI fra i frame usati (non il passo nominale). Un buco e'
    # un intervallo sopra la banda dichiarata: viene pubblicato, non nascosto.
    _slots = [int(f[2]) for f in frames]
    _intervals = [round((_slots[i + 1] - _slots[i]) / 60000.0, 2)
                  for i in range(len(_slots) - 1)]
    _gap_limit = float(_band[1]) / 60.0
    _gaps = [x for x in _intervals if x > _gap_limit]
    for _g in _gaps:
        warnings.append(
            "nowcast: buco di {:.0f} min tra frame (dichiarato in "
            "gap_minutes)".format(_g))
    _now_ms = int(clock.now_ms())
    payload = {
        "schema": SCHEMA,
        "available": True,
        "null_reason": None,
        "source": SOURCE,
        "source_slot": _iso(latest_ts),
        "generated_at": clock.now_iso(),
        # CONVENZIONE DEI LEAD (dichiarata): dal frame piu' recente, non
        # dall'orologio. Il client mostra il valid_time, coerente con questa.
        "lead_origin": "source_slot",
        "lead_origin_note": (
            "I lead sono contati dallo slot del frame piu' recente "
            "(source_slot), non dall'ora corrente: valid_time = source_slot "
            "+ lead. Se il frame e' in ritardo, il +15 resta 15 minuti dopo "
            "il frame e non dopo l'orologio."),
        "frame_intervals_min": _intervals,
        "gap_minutes": _gaps,
        "unit": "mm/h",
        "motion": MOTION,
        "motion_algorithm": MOTION_ALGORITHM,
        "motion_pairs": motion["pairs"],
        "motion_pairs_discarded": int(motion.get("pairs_discarded") or 0),
        "motion_pair_dt_band_s": list(motion.get("pair_dt_band_s") or _band),
        "motion_reference_s": float(motion.get("reference_s")
                                    or MOTION_REF_S),
        "speed_cap_kmh": SPEED_CAP_KMH,
        "speed_cap_mode": "replaced_by_neighbor_median",
        # contato sui pixel che TRASPORTANO PIOGGIA (prima era su tutto il
        # dominio: 6.712 contro 3.597 reali). Non sono piu' azzerati: sono
        # sostituiti dalla mediana del vicinato.
        "vectors_zeroed_by_cap": motion_info["over_cap_rain"],
        "vectors_over_cap_total": motion_info["over_cap_total"],
        "vectors_replaced_by_cap": motion_info["replaced_by_cap"],
        "vectors_unfilled_by_cap": motion_info["unfilled_by_cap"],
        "motion_filled_pixels": motion_info["filled"],
        "motion_unfilled_pixels": motion_info["unfilled"],
        "motion_null_reason": ("no_neighbor_motion"
                               if motion_info["unfilled"] else None),
        # C3 (1.3.1.7): moto a scala grande (`sm20`, gaussiana sigma 8 =
        # livello 20 px) applicato ai soli lead <= +60. `motion_smoothing_px`
        # dichiara il livello ATTIVO; il vecchio filtro mediano 3x3 resta in
        # `motion_median_filter_px` (nome esplicito, stesso valore di prima).
        "motion_smoothing_px": (MOTION_SCALE_SMOOTHING_PX
                                if scale_used else MOTION_SMOOTH_PX),
        "motion_median_filter_px": motion_info["smooth_px"],
        "motion_scale": (MOTION_SCALE if scale_used else "off"),
        "motion_scale_applied": bool(scale_used),
        "motion_scale_max_lead_min": int(MOTION_SCALE_MAX_LEAD_MIN),
        "motion_scale_blend_leads": [round(float(blend_start), 2),
                                      round(float(blend_end), 2)],
        "motion_scale_blend": ("hard_switch" if blend_hard
                                else "linear_sm20_to_dense"),
        "motion_scale_sigma_px": float(MOTION_SCALE_SIGMA_PX),
        "motion_scale_leads": list(scale_leads),
        "motion_scale_basis": MOTION_SCALE_BASIS,
        "motion_scale_info": scale_info,
        "motion_scale_speed_kmh": ({
            "median": round(float(np.median(speed_scale[rain])), 2),
            "p95": round(float(np.percentile(speed_scale[rain], 95)), 2),
            "median_dense": round(float(np.median(speed[rain])), 2),
        } if scale_used else None),
        # estensione del moto a tutto il dominio (fix "muro"): senza, il
        # bordo d'attacco resta fermo e le eco piccole spariscono.
        "motion_extended": bool(extend_info["extended"]),
        "motion_extended_method": extend_info["method"],
        "motion_extended_sigma_px": extend_info["sigma_px"],
        "motion_pixels_known": extend_info["pixels_known"],
        "motion_pixels_from_zero": extend_info["pixels_from_zero"],
        "motion_extend_null_reason": extend_info["null_reason"],
        "motion_speed_factor": speed_factor,
        # regolarizzazione divergence-free a scala >= sigma_km (dichiarata:
        # e' numerica, non una legge fisica)
        "motion_regularization": reg_info,
        "mass_growth_capped": True,
        "mass_cap_steps": mass_capped,
        "transport_mode": transport_mode,
        "transport_order": transport_order,
        "transport_warps_per_lead": (1 if transport_mode == "single"
                                     else None),
        # trasporto a 3 km (media a blocchi + warp + upsample bilineare)
        "transport_coarse_factor": int(coarse_factor),
        "transport_coarse_method": (TRANSPORT_COARSE_METHOD
                                    if coarse_factor >= 2
                                    else "single_cubic_warp"),
        # troncamento dichiarato (1.3.2.38): il prodotto si ferma a +60 minuti.
        "truncation": {
            "applied": True,
            "max_lead_min": int(TRUNCATION_MAX_LEAD_MIN),
            "removed_leads": [65, 70, 75, 80, 85, 90, 120, 150, 180],
            "aspect_ratio_limit": float(TRUNCATION_ASPECT_LIMIT),
            "basis": TRUNCATION_BASIS,
            "cutoff_lead_min": 60,
            "aspect_study_basis": TRUNCATION_ASPECT_STUDY_BASIS,
            "measured_exceedance_lead_min": int(
                TRUNCATION_MEASURED_EXCEEDANCE_LEAD_MIN),
            "measured_ratio_at_exceedance": float(
                TRUNCATION_MEASURED_RATIO_AT_EXCEEDANCE),
            "measured_ratio_at_90": float(TRUNCATION_MEASURED_RATIO_AT_90),
            "measured_ratio_at_cutoff": None,
            "measured_ratio_at_cutoff_null_reason": (
                "cutoff_60_is_product_usability_not_aspect_ratio;"
                "aspect_ratio_was_measured_at_90_1.09"),
            "reference": "docs/NOWCAST_EVOLUTION.md",
            "first_lead_observed": bool(first_lead_observed),
            "first_lead_mode": ("observed_latest" if first_lead_observed
                                else "transported"),
        },
        # ripristino HF deterministico (nessun rumore): dettaglio <4 km
        "hf_restore": {
            "enabled": bool(hf_enabled),
            "applied": bool(hf_lead_info),
            "null_reason": hf_null_reason,
            "method": HF_RESTORE_METHOD,
            "sigma_px": round(float(hf_sigma), 3),
            "level": round(float(hf_level), 4),
            "growth_per_90min": round(float(hf_growth), 4),
            "reference_hf_variance": (round(float(ref_hf), 8)
                                      if ref_hf is not None else None),
            "per_lead": {str(k): v for k, v in sorted(hf_lead_info.items())},
        },
        "frames_used": len(frames),
        "frames_origin": origin,
        "frames_slots": [_iso(f[2]) for f in frames],
        "domain_mask": _domain_mask_unavailable("mask_not_written"),
        "leads_total": len(leads),
        "official_leads": list(OFFICIAL_LEADS),
        # B3 (1.3.2.22) - RESET A +30: regola, lead standard/ri-ancorati e
        # misure dichiarate. Per ogni lead > window: reanchored=true,
        # anchored_at = ancora del campo mostrato (source_slot),
        # reset_anchor_at = valid_time - window (l'osservazione a cui
        # l'orario sara' ri-ancorato quando disponibile).
        "reanchor": reanchor_payload(leads, latest_ts, reanchor_min),
        "leads": [
            {
                "lead_min": lead,
                "step_min": step_min_for(lead, leads),
                "valid_time": _iso(latest_ts + lead * 60000),
                # quanto il valid_time e' lontano dall'orologio del run
                # (negativo = istante gia' passato). Dichiarato, non usato
                # per spostare i lead: la convenzione e' source_slot.
                "lead_from_now_min": round(
                    (latest_ts + lead * 60000 - _now_ms) / 60000.0, 1),
                "unit": "mm/h",
                "image": IMAGE_NAMES.get(lead),
                "image_crs": OUTPUT_CRS,
                # ufficiale = entra nella verifica contro la persistenza;
                # gli altri frame sono per il player (dichiarato).
                "official": lead in OFFICIAL_LEADS,
                # B3 (1.3.2.22): oltre +30 min il frame e' un aggiornamento
                # ri-ancorato all'osservazione piu' recente disponibile.
                "reanchored": bool(lead > reanchor_min),
                "anchored_at": (_iso(latest_ts) if lead > reanchor_min
                                else None),
                "reset_anchor_at": (
                    _iso(latest_ts + (lead - reanchor_min) * 60000)
                    if lead > reanchor_min else None),
                # affidabilita' MISURATA per orizzonte (null se non misurato)
                "reliability": _reliability_entry(lead, reliability),
                "hf_restore": hf_lead_info.get(lead),
                "stats": _lead_stats(native[lead], domain, pixel_km),
            }
            for lead in leads
        ],
        "grid": {k: v for k, v in grid.items() if k != "dst_transform"},
        "legend": [{"mmh": p[0], "rgb": list(p[1])} for p in PALETTE],
        "motion_pair_dt_s": motion.get("pair_dt_s"),
        "motion_stats": {
            "median_speed_kmh": round(float(np.median(speed[rain])), 2)
            if bool(rain.any()) else None,
            "p95_speed_kmh": round(float(np.percentile(speed[rain], 95)), 2)
            if bool(rain.any()) else None,
            "pixels_over_cap": motion_info["over_cap_rain"],
            "pixels_over_cap_total": motion_info["over_cap_total"],
        },
        "limits": LIMITS,
        # TREND CONVETTIVO (V-a): blocco dichiarato, con la calibrazione
        # misurata e i pixel cambiati per lead. Se non applicato, il motivo.
        "evolution": dict(
            trend_mod.summarize(trend_state),
            applied=any(bool(v.get("applied"))
                        for v in trend_lead_info.values()),
            per_lead={str(k): v for k, v in sorted(trend_lead_info.items())},
        ),
        # EROSIONE DEL NUCLEO (V4): misura V1-V5, variante scelta.
        "decay": decay_mod.summarize(decay_lead_info, decay_enabled,
                                     decay_cfg),
        # EVOLUZIONE SPETTRALE LOGNORMALE per banda.
        "spectral_evolution": {
            "enabled": bool(spectral_enabled),
            "applied": bool(spectral_lead_info),
            "method": "spectral_lognormal",
            "bands_km": [list(b) if b[1] < 1e8 else [b[0], None]
                         for b in SPECTRAL_BANDS_KM],
            "rho_source": ("measured_6_anchors"
                           if spectral_enabled else None),
            "null_reason": (None if spectral_enabled
                            else "disabled_by_config"),
            "m_area": 0.0,
            "m_intensity": float(spectral_cfg.get("m_intensity") or 0.0),
            "per_lead": {str(k): v for k, v in sorted(
                spectral_lead_info.items())},
        },
        # NUVOLE IR: CONTESTO, non previsione di pioggia.
        "clouds": clouds_mod.payload(cloud_state),
        "snow": {"method": "temperature_threshold", "available": False,
                 "null_reason": "not_written", "threshold_c": 1.5,
                 "note": ("stima da temperatura 2 m, non classificazione di "
                          "fase.")},
        "orographic_enhancement": oro_block,
        "orographic_stau": stau_block,
    }

    # ------------------------------------------------------------------
    # ENSEMBLE PROBABILISTICO (additivo, `ensemble.enabled`). Base: il
    # campo deterministico gia' corretto (moto esteso, cap di massa,
    # orografia). Nessuna fisica nuova: moto perturbato per membro,
    # rasatura dell'eco, fattore d'intensita' e di coda, massa conservata.
    # RUMORE DI BANDA (1.3.0.91): applicato con i guadagni g_b(n)=rho_b(n)
    # della tabella MISURATA, senza la cascata (non serve: band_gain_arrays
    # usa solo i guadagni). Se rho manca o la griglia non e' 1 km il payload
    # dichiara `noise.applied=false` e il metodo diventa SOLO moto.
    # ------------------------------------------------------------------
    _ens_cfg = dict(config.get("ensemble") or {})
    _band_state = None
    _band_reason = "disabled_by_config"
    if bool(_ens_cfg.get("band_noise", True)):
        if abs(float(pixel_km) - 1.0) > 0.05:
            _band_reason = "band_noise_requires_1km_grid"
        else:
            _rho_table = dict(SPECTRAL_RHO)
            _rho_table.update(_ens_cfg.get("rho") or {})
            _gains = _band_gains_by_lead(
                _rho_table,
                tuple(int(x) for x in (_ens_cfg.get("leads_min")
                                       or OFFICIAL_LEADS)))
            if _gains:
                _band_state = ensemble_mod.band_state_from_gains(
                    _gains, domain)
                _ens_cfg["band_gains_source"] = "measured_rho_6_anchors"
                _band_reason = None
            else:
                _band_reason = "rho_table_unavailable"
    _ens_cfg["band_noise_null_reason"] = _band_reason
    _ens_payload = ensemble_mod.disabled_payload("disabled_by_config", _ens_cfg)
    _ens_fields = {}
    if bool(_ens_cfg.get("enabled")):
        _ens_leads = tuple(int(x) for x in
                           (_ens_cfg.get("leads_min") or OFFICIAL_LEADS))
        _ens_leads = tuple(l for l in _ens_leads if l in native)
        _prob_thr = float(_ens_cfg.get("prob_image_threshold_mmh") or 0.5)
        _img_thrs = tuple(float(x) for x in
                          (_ens_cfg.get("image_thresholds_mmh") or (_prob_thr,)))
        _img_leads = tuple(int(x) for x in
                           (_ens_cfg.get("image_leads") or _ens_leads))
        _per_lead = {}
        _t_ens = 0.0
        _mass_target = None
        if bool(_ens_cfg.get("mass_conservation", True)):
            _mass_target = {
                int(l): float(np.asarray(native[l], dtype=np.float64)[domain]
                              .sum()) for l in _ens_leads}
        try:
            _blocks, _fields = ensemble_mod.run_leads(
                {l: transport_base.get(l, native[l]) for l in _ens_leads},
                u, v, domain, _ens_leads,
                _band_state, _ens_cfg, pixel_km, step_s, latest_ts,
                latest=latest,
                post=(_spectral_post if spectral_enabled else None),
                rain_mask=(domain & (latest > RAIN_MIN_MMH)),
                mass_target=_mass_target)
        except Exception as exc:      # layer additivo: mai rompere il nowcast
            _blocks, _fields = {}, {}
            warnings.append("nowcast: ensemble failed ({}:{})".format(
                exc.__class__.__name__, exc))
        for _lead in _ens_leads:
            _blk = _blocks.get(int(_lead))
            if _blk is None:
                _per_lead[str(_lead)] = {"applied": False,
                                         "null_reason": "ensemble_failed"}
                continue
            _t_ens += float(_blk["cost_seconds"]["total"])
            _blk["images"] = {}
            if int(_lead) in _img_leads:
                for _thr_img in _img_thrs:
                    _key = "prob_%s" % ensemble_mod._thr_key(_thr_img)
                    if _key not in _fields[int(_lead)]["probabilities"]:
                        continue
                    # 1.3.0.93 - soglia di default -> nome nudo (vista prob
                    # primaria); le altre soglie -> suffisso _t2/_t5/_t10/_t20.
                    _name = ensemble_mod.prob_image_name(
                        _lead, _thr_img, default_thr=_prob_thr)
                    if _name:
                        _blk["images"][_key] = _name
            # VERIFICA DI RIDONDANZA (nessuna verita' futura): la mappa di
            # probabilita' a 0,5 mm/h e' confrontata con la maschera
            # dell'intensita' deterministica dello STESSO lead. IoU alto
            # (>0,8) = la probabilita' non aggiunge informazione; questi
            # numeri sono pubblicati, non stimati a posteriori.
            try:
                _p05 = (_fields[int(_lead)].get("probabilities") or {}).get(
                    "prob_0p5")
                if _p05 is not None:
                    _det = np.asarray(native[int(_lead)], np.float32)
                    _ok = (domain & np.isfinite(_p05) & np.isfinite(_det))
                    _pp = _p05[_ok] >= 0.5
                    _dd = _det[_ok] >= 0.5
                    _union = int(np.sum(_pp | _dd))
                    _inter = int(np.sum(_pp & _dd))
                    _iou = (round(float(_inter) / _union, 4)
                            if _union else None)
                    try:
                        from scipy.stats import spearmanr
                        _rho_raw = float(spearmanr(_p05[_ok],
                                                   _det[_ok]).statistic)
                        # 1.3.0.93 - un campo COSTANTE (run asciutto o lead
                        # senza eco) da' rho = NaN: NaN non e' JSON e faceva
                        # fallire l'INTERO nowcast.json. Si pubblica null,
                        # non un numero non serializzabile.
                        _rho = round(_rho_raw, 4) if math.isfinite(_rho_raw) \
                            else None
                    except Exception:
                        _rho = None
                    _blk["redundancy"] = {
                        "versus": "deterministic_intensity_same_lead",
                        "threshold_mmh": 0.5,
                        "iou_prob_mask": _iou,
                        "spearman_prob_intensity": _rho,
                        "equivalent": (bool(_iou is not None and _iou > 0.8)),
                    }
            except Exception:
                _blk["redundancy"] = None
            _blk["prob_image_threshold_mmh"] = _prob_thr
            _blk["image_thresholds_mmh"] = list(_img_thrs)
            # la mappa si disegna da un campo smussato (solo immagine):
            # dichiarato qui accanto ai nomi dei file.
            _blk["image_smoothing_px"] = float(
                ensemble_mod.PROB_IMAGE_SMOOTH_PX)
            _per_lead[str(_lead)] = _blk
            _ens_fields[int(_lead)] = _fields[int(_lead)]
        _ens_payload = ensemble_mod.disabled_payload(
            "ensemble_not_applied", _ens_cfg)
        _noise_any = any(bool((b.get("noise") or {}).get("applied"))
                         for b in _per_lead.values())
        _ens_payload.update({
            "enabled": True,
            "applied": bool(_ens_fields),
            "null_reason": (None if _ens_fields else
                            "ensemble_not_applied_on_any_lead"),
            "members": int(_ens_cfg.get("members") or ensemble_mod.MEMBERS),
            "method": (ensemble_mod.METHOD_FULL if _noise_any
                       else ensemble_mod.METHOD_MOTION),
            # Composizione DICHIARATA: senza rumore non si scrive il metodo
            # completo (20 membri + rumore). `band_noise` porta il perche'.
            "composition": ("motion_perturbation+band_noise" if _noise_any
                            else "motion_perturbation"),
            "band_noise": {
                "enabled": bool(_ens_cfg.get("band_noise", True)),
                "applied": bool(_noise_any),
                "gain_model": "g_b(lead) = rho_b(lead)",
                "gains_source": _ens_cfg.get("band_gains_source"),
                "rho_table": dict(_rho_table) if _band_state is not None else None,
                "bands_km": [[lo, (None if hi >= 1e8 else hi)]
                             for lo, hi in _BAND_ORDER_FOR_GAINS][::-1],
                "gains_interpolation": ("log-sigma con ancora rho(0)=1; ancore "
                                        "MISURATE a +30/+60/+90 min"),
                "null_reason": (None if _noise_any
                                else (_band_reason
                                      or "ensemble_not_applied_on_any_lead")),
            },
            "thresholds_mmh": [float(x) for x in
                               (_ens_cfg.get("thresholds_mmh")
                                or ensemble_mod.THRESHOLDS_MMH)],
            "prob_decimals": ensemble_mod.PROB_DECIMALS,
            "prob_image_threshold_mmh": _prob_thr,
            "image_thresholds_mmh": [float(x) for x in _img_thrs],
            "image_smoothing_px": float(ensemble_mod.PROB_IMAGE_SMOOTH_PX),
            "legend": ensemble_mod.legend_payload(),
            "legend_ticks": list(ensemble_mod.PROB_LEGEND_TICKS),
            "legend_unit": "probability 0-1",
            "leads": _per_lead,
            "cost_seconds": {"total": round(_t_ens, 3)},
            "reference": ensemble_mod.REFERENCE,
            "limits": ensemble_mod.LIMITS,
        })
        if _ens_fields and _per_lead:
            _first = _per_lead[str(next(iter(_ens_fields)))]
            _ens_payload["motion_perturbation"] = _first.get(
                "motion_perturbation")
            _ens_payload["noise"] = _first.get("noise")
        native["_ensemble"] = _ens_fields
    payload["ensemble"] = _ens_payload

    verification = verification_for(bundle, config, out_dir)
    if not isinstance(verification, dict):
        verification = {"status": "not_evaluated",
                        "null_reason": "verification_invalid"}
    bias = verification.get("bias_by_lead")
    if not isinstance(bias, dict):
        bias = bias_by_lead(verification.get("series"))
    payload["verification"] = verification
    payload["beats_persistence"] = verification.get("beats_persistence")
    payload["bias_by_lead"] = bias
    if bias.get("warning"):
        warnings.append(
            "nowcast C3: bias@+60={:.3f} oltre il limite {:.2f} "
            "(sovra-copertura a {:.1f} mm/h)".format(
                float(((bias.get("by_lead") or {}).get("60") or {})
                      .get("bias")),
                float(bias.get("limit") or MOTION_SCALE_BIAS_LIMIT),
                float(bias.get("threshold_mmh")
                      or MOTION_SCALE_BIAS_THRESHOLD_MMH)))
    payload["reliability_by_lead"] = reliability
    payload["low_reliability_over_min"] = LOW_RELIABILITY_OVER_MIN
    ab = verification.get("orography_ab") or {}
    payload["beats_persistence_no_orog"] = ab.get("beats_persistence_no_orog")
    payload["beats_persistence_orog"] = ab.get("beats_persistence_orog")
    native["_domain"] = domain
    native["_grid"] = grid
    native["_rd"] = rd
    native["_slot"] = payload.get("source_slot")
    native["_motion"] = (u, v)
    # C3 (1.3.1.7): campo a scala grande usato per i lead <= +60 (per A/B e
    # test; `_motion` resta il moto denso, invariato per i consumatori).
    native["_motion_scale"] = (u_scale, v_scale)
    # Scala cumulata del cap di massa per lead: i frame restano CUMULATIVI
    # (f_L = scala_L/scala_prev * trasporto(f_prev)) e la scala e' dichiarata.
    native["_mass_scale"] = mass_scale_by_lead
    return payload, native


def verification_for(bundle, config, out_dir=None):
    """Verifica dal file accanto all'out_dir (o iniettata nel bundle, test)."""
    ver = getattr(bundle, "_nowcast_verification", None)
    if isinstance(ver, dict):
        return ver
    if out_dir:
        return load_verification(out_dir)
    return load_verification(
        (config.get("output") or {}).get("out_dir") or ".")


def leads_min(config):
    """Orizzonti del nowcast: default `LEADS_MIN`.

    Una lista diversa (`config['nowcast_leads_min']`) esiste SOLO per i
    backtest: la produzione, `IMAGE_NAMES` e il client usano i 12 frame del
    contratto (5..60 a passo 5). Con la lista di default il payload non
    cambia di forma. Il troncamento a `nowcast_truncation.max_lead_min` si
    applica anche alle liste esplicite (salvo `enabled: false`).
    """
    raw = (config or {}).get("nowcast_leads_min")
    if not raw:
        return LEADS_MIN
    try:
        out = tuple(sorted({int(x) for x in raw if int(x) > 0}))
    except (TypeError, ValueError):
        return LEADS_MIN
    trunc = (config or {}).get("nowcast_truncation") or {}
    if trunc.get("enabled", True):
        max_lead = int(trunc.get("max_lead_min") or TRUNCATION_MAX_LEAD_MIN)
        out = tuple(l for l in out if l <= max_lead)
    return out or LEADS_MIN


def step_min_for(lead, leads=None):
    """Passo pubblicato del frame: distanza dal lead precedente.

    Con il contratto di produzione: 5 min per OGNI frame (5..60, 12 frame).
    Per il primo frame il passo e' 5 min (non c'e' un precedente pubblicato).
    Il TRASPORTO sottostante resta a 5 minuti. I lead oltre +60 non sono
    pubblicati (troncamento dichiarato nel payload).
    Con `leads` esplicito la tabella non si usa: il passo si ricava dalla
    lista data (e' il caso dei backtest con orizzonti diversi).
    """
    lead = int(lead)
    if leads is None:
        return STEP_MIN_BY_LEAD.get(lead, STEP_MIN)
    seq = sorted(int(x) for x in leads)
    if lead in seq:
        i = seq.index(lead)
        return int(lead - seq[i - 1]) if i > 0 else STEP_MIN
    prev = [x for x in seq if x < lead]
    return int(lead - prev[-1]) if prev else STEP_MIN


def load_reliability(out_dir):
    """Affidabilita' per orizzonte dal file scritto dal backtest.

    File assente o invalido -> `None`: il payload non dichiara numeri che non
    esistono. Il file e' piccolo (una voce per orizzonte) e viene incorporato
    per intero in `nowcast.json` (`reliability_by_lead`).
    """
    path = os.path.join(out_dir or ".", RELIABILITY_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(
            data.get("horizons"), dict):
        return None
    return data


def reliability_for(bundle, config, out_dir=None):
    """Affidabilita' iniettata nel bundle (test) o letta accanto all'output."""
    injected = getattr(bundle, "_nowcast_reliability", None)
    if isinstance(injected, dict):
        return injected
    if out_dir:
        return load_reliability(out_dir)
    return load_reliability(
        (config.get("output") or {}).get("out_dir") or ".")


def _reliability_entry(lead, doc):
    """Voce compatta per un lead (None se quell'orizzonte non e' misurato)."""
    if not isinstance(doc, dict):
        return None
    horizons = doc.get("horizons") or {}
    row = horizons.get(str(int(lead)))
    if not isinstance(row, dict):
        return None
    keys = ("lead_min", "cases", "level", "nowcast_csi", "persistence_csi",
            "csi_delta", "nowcast_fss", "persistence_fss", "fss_delta",
            "nowcast_beats_persistence", "low_reliability")
    out = {k: row.get(k) for k in keys if k in row}
    return out or None


def _bundle_raster(bundle, slot_ms, name="sri"):
    """Raster del bundle per lo slot (None se assente)."""
    entries = (getattr(bundle, "dpc_bundle", None) or {}).get("entries") or {}
    for _slot, by in entries.items():
        e = (by or {}).get(name)
        rd = (e or {}).get("raster")
        if rd is not None and int(rd.time_ms) == int(slot_ms):
            return rd
    return None


def _fallback_raster(config, clock, ts, warnings):
    """Raster di georeferenziazione quando il bundle non c'e' (raro)."""
    try:
        rasters, _w, _ts = fetch_mod.fetch_frames(
            config, product=PRODUCT_TYPE, max_frames=1,
            anchor_ms=int(ts))
    except Exception as exc:
        warnings.append(f"nowcast: grid raster unavailable ({exc})")
        return None
    return rasters[-1] if rasters else None


# ---------------------------------------------------------------------------
# scrittura
# ---------------------------------------------------------------------------
def write_coverage_mask(out_dir, native, payload, domain_on_grid=None):
    """Scrive la maschera di copertura del dato come PNG (1.3.0.95).

    La maschera e' `valid_mask` del frame SRI piu' recente RIPROIETTATA sulla
    stessa griglia EPSG:3857 dei WebP (`native["_grid"]`), la stessa gia' usata
    per `clouds.outside_domain_pixels`. Non e' una geometria inventata: e' il
    dato che il motore usa per decidere dove il nowcast puo' esistere.

    Formato: PNG 1-bit, bianco = coperto, nero = fuori copertura. Il PNG e'
    scritto alla risoluzione della griglia; se supera `COVERAGE_MASK_MAX_BYTES`
    si riduce di 2 o 4 volte e il fattore viene DICHIARATO in `scale`.

    Ritorna il blocco `domain_mask` scritto nel payload, o None.
    """
    nat = native or {}
    grid = nat.get("_grid")
    dom = np.asarray(domain_on_grid, dtype=bool) \
        if domain_on_grid is not None else None
    if grid is None or dom is None or dom.ndim != 2 or dom.size == 0:
        cur = payload.get("domain_mask")
        if not isinstance(cur, dict) or cur.get("available") is not True:
            if not isinstance(cur, dict) or \
                    cur.get("null_reason") in (None, "mask_not_written"):
                payload["domain_mask"] = _domain_mask_unavailable(
                    "domain_mask_unavailable")
        return None
    if dom.shape != (int(grid["height"]), int(grid["width"])):
        payload["domain_mask"] = _domain_mask_unavailable(
            "domain_mask_grid_mismatch")
        return None

    os.makedirs(out_dir, exist_ok=True)
    valid_fraction = round(float(dom.mean()), 6)
    path = os.path.join(out_dir, COVERAGE_MASK_NAME)
    try:
        from PIL import Image
        chosen = None
        for scale in COVERAGE_MASK_SCALES:
            w = max(1, int(math.ceil(grid["width"] / float(scale))))
            h = max(1, int(math.ceil(grid["height"] / float(scale))))
            arr = np.where(dom, 255, 0).astype(np.uint8)
            img = Image.fromarray(arr, mode="L")
            if (w, h) != (int(grid["width"]), int(grid["height"])):
                img = img.resize((w, h), Image.Resampling.BOX)
            img = img.convert("1", dither=Image.Dither.NONE)
            fd, tmp = tempfile.mkstemp(dir=out_dir, prefix=".coverage-mask-",
                                       suffix=".tmp")
            os.close(fd)
            try:
                img.save(tmp, format="PNG", optimize=True)
                size = int(os.path.getsize(tmp))
                if size <= COVERAGE_MASK_MAX_BYTES or \
                        scale == COVERAGE_MASK_SCALES[-1]:
                    os.replace(tmp, path)
                    chosen = (int(scale), int(w), int(h), size)
                    break
            except OSError:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            if os.path.exists(tmp):
                os.unlink(tmp)
        if chosen is None:
            payload["domain_mask"] = _domain_mask_unavailable(
                "domain_mask_write_failed")
            return None
        scale, w, h, size = chosen
        with Image.open(path) as _im:
            _px = np.asarray(_im.convert("L"), dtype=np.uint8)
        png_valid = float(_px.mean()) / 255.0
        info = {
            "available": True,
            "source": DOMAIN_MASK_SOURCE,
            "file": COVERAGE_MASK_NAME,
            "encoding": COVERAGE_MASK_ENCODING,
            "polarity": COVERAGE_MASK_POLARITY,
            "width": w,
            "height": h,
            "grid_width": int(grid["width"]),
            "grid_height": int(grid["height"]),
            "scale": scale,
            "crs": grid["crs"],
            "bounds": list(grid["bounds"]),
            "slot": nat.get("_slot") or payload.get("source_slot"),
            "valid_fraction": valid_fraction,
            "valid_pixels": int(dom.sum()),
            "total_pixels": int(dom.size),
            "png_valid_fraction": round(float(png_valid), 6),
            "bytes": size,
            "max_bytes": COVERAGE_MASK_MAX_BYTES,
            "over_budget": bool(size > COVERAGE_MASK_MAX_BYTES),
            "null_reason": None,
        }
        payload["domain_mask"] = info
        return info
    except Exception as exc:
        payload["domain_mask"] = _domain_mask_unavailable(
            "domain_mask_write_failed:{}".format(exc.__class__.__name__))
        return None


def write_products(out_dir, payload, native, config=None):
    """Scrive i WebP dei lead pubblicati. Ritorna il dizionario delle misure
    (il JSON lo scrive `run` DOPO aver inserito le misure: un solo file).

    Un frame che non si riesce a scrivere NON annulla gli altri: il lead
    corrispondente resta con `image: null` e `image_error`, cosi' il player puo'
    saltare quel frame senza rompersi (lacuna dichiarata, non silenziosa)."""
    os.makedirs(out_dir, exist_ok=True)
    measured = {"images": {}, "image_errors": {}, "json_bytes": 0}
    # NUVOLE IR (contesto): si scrivono ANCHE se il nowcast pioggia non e'
    # disponibile (caso "nessuna pioggia": la nube c'e' lo stesso). UNA
    # immagine per slot, classi nearest.
    _nat = native or {}
    _clouds = _nat.get("_clouds")
    _cgrid = _nat.get("_grid")
    # 1.3.0.95 - MASCHERA DI COPERTURA PUBBLICATA. La valid_mask SRI e' gia'
    # in memoria; la si riproietta UNA volta sulla griglia dei WebP e si scrive
    # il PNG. Vale anche per il ramo "nessuna pioggia": la copertura del radar
    # non dipende dal fatto che piova.
    _dom_mask = None
    if _cgrid is not None and _nat.get("_domain") is not None and \
            _nat.get("_rd") is not None:
        try:
            if (_clouds or {}).get("domain_pub") is not None:
                _dom_mask = np.asarray(_clouds["domain_pub"], bool)
            else:
                _dom_src = np.asarray(_nat["_domain"], bool)
                _dom_mask = reproject_to_grid(
                    _dom_src.astype(np.float32), _dom_src, _nat["_rd"],
                    _cgrid, resampling="nearest", clamp_min=None) >= 0.5
        except Exception:
            _dom_mask = None
    _mask_info = write_coverage_mask(out_dir, native, payload, _dom_mask)
    if _mask_info:
        measured["coverage_mask"] = {COVERAGE_MASK_NAME: _mask_info["bytes"]}
    _bg = {"enabled": False, "available": False,
           "null_reason": "no_grid"}
    if _cgrid is not None:
        try:
            _ts_ms = clock_mod.parse_iso8601_utc(
                payload.get("source_slot"))[0]
        except Exception:
            _ts_ms = int(_dt.datetime.now(_dt.timezone.utc).timestamp() * 1000)
        _bg = background_mod.build(
            config or {}, _cgrid, int(_ts_ms), out_dir,
            ir_temp=(_clouds or {}).get("temp"),
            ir_valid=(_clouds or {}).get("valid"))
        payload["background"] = _bg
        if _bg.get("available"):
            # La base satellite sostituisce il layer nuvole IR: niente
            # doppio conteggio. Conserva pero' il blocco evolution.
            _ci = (_clouds or {}).get("info") or {}
            if _ci.get("evolution"):
                payload["clouds"]["evolution"] = dict(_ci["evolution"])
            _clouds = None
            payload["clouds"]["available"] = False
            payload["clouds"]["image"] = None
            payload["clouds"]["null_reason"] = "satellite_background"
    _dom_pub = None
    _feather = None
    if _clouds and _cgrid and _dom_mask is not None:
        _dom_pub = _dom_mask
        _fkm = float((config or {}).get("nowcast_clouds", {}).get(
            "domain_feather_km") or 27.0)
        if _fkm > 0:
            from scipy import ndimage as _ndi
            _rpx = max(1.0, _fkm * 1000.0 / float(_cgrid["resolution_m"]))
            _dist = _ndi.distance_transform_edt(_dom_pub)
            _feather = np.clip(_dist / _rpx, 0.0, 1.0).astype(np.float32)
            _feather = _feather * _feather * (3.0 - 2.0 * _feather)
    # CLOUD TYPE RGB: prodotto EUMETSAT gia' composto, alpha = luminanza.
    # Se disponibile sostituisce del tutto IR/fusioni (nessun nwp_mask).
    _ct = None
    if _cgrid is not None and (config or {}).get("nowcast_cloudtype", {}).get(
            "enabled", True):
        _ctcfg = (config or {}).get("nowcast_cloudtype") or {}
        _ct = cloudtype_mod.build(
            _cgrid, out_dir, width=int(_ctcfg.get("width") or 512),
            timeout_s=int(_ctcfg.get("timeout_s") or 45))
        if _ct.get("available"):
            payload["clouds"] = {
                "available": True, "null_reason": None,
                "source": "mtg_fd:rgb_cloudtype",
                "alpha_method": "luminance", "role": "context",
                "not_a_rain_forecast": True,
                "image": _ct["image"],
                "images_by_lead": {}, "method": "product_rgb",
                "opacity": 0.80, "under_rain": True,
                "png_bytes": _ct.get("png_bytes"),
                "fetch_s": _ct.get("fetch_s"),
                "output_bytes": _ct.get("output_bytes"),
                "image_size": _ct.get("image_size"),
                "cloud_fraction": _ct.get("cloud_fraction"),
                "note": _ct.get("note"),
            }
            _clouds = None
    _cc = None
    _ccmeta = None
    _ct_ok = bool(_ct and _ct.get("available"))
    _nwp_ok = bool((config or {}).get("nowcast_clouds", {}).get("nwp_mask"))
    if _cgrid is not None and not _ct_ok and _nwp_ok:
        _cc, _ccmeta = _load_nwp_cloud_cover(
            config or {}, int(_ts_ms), _cgrid)
        payload.setdefault("clouds", {})["nwp_mask"] = {
            "applied": _cc is not None,
            "field": "cloud_cover",
            "source": (_ccmeta.get("source") if isinstance(_ccmeta, dict)
                       else None),
            "points": (_ccmeta.get("points") if isinstance(_ccmeta, dict)
                       else None),
            "resolution_km": (_ccmeta.get("approx_resolution_km")
                              if isinstance(_ccmeta, dict) else None),
            "null_reason": (None if _cc is not None else _ccmeta),
            "plausibility": "smoothstep(0.10,0.80)",
            "low_mid_high_available": False,
        }
    if _clouds and _clouds.get("rgba") is not None:
        try:
            _path = os.path.join(out_dir, "nowcast_clouds.webp")
            _sz = clouds_mod.write_rgba_webp(
                _path, _clouds["rgba"],
                downsample=int((payload.get("clouds") or {}).get(
                    "downsample") or 1))
            payload["clouds"]["output_bytes"] = _sz
        except Exception as _exc:
            payload["clouds"]["output_bytes"] = None
        _clouds = None
    if _clouds and _clouds.get("single") and _clouds.get("temp") is not None:
        try:
            _cl1 = payload.get("clouds") or {}
            if _cl1.get("mode") == "ir_gray_continuous":
                _rgba1 = clouds_mod.rgba_ir_continuous(
                    _clouds["temp"], _clouds["valid"])
            else:
                _rgba1 = clouds_mod.rgba_from_temp(
                    _clouds["temp"], _clouds["valid"],
                    blend_c=float(_cl1.get("blend_c") or 2.0),
                    blur_px=float(_cl1.get("blur_px") or 0.7))
            _astep1 = int(_cl1.get("alpha_step") or 0)
            _tlev1 = int(_cl1.get("tone_levels") or 0)
            if _astep1 > 1 or _tlev1 > 0:
                _rgba1 = clouds_mod.quantize_rgba(
                    _rgba1, _astep1, _tlev1)
            _path1 = os.path.join(out_dir, "nowcast_clouds.webp")
            _sz1 = clouds_mod.write_rgba_webp(
                _path1, _rgba1,
                downsample=int((payload.get("clouds") or {}).get("downsample") or 1))
            payload["clouds"]["output_bytes"] = _sz1
            payload["clouds"]["single"] = True
            payload["clouds"]["webp"] = {
                "lossless": True,
                "downsample": int((payload.get("clouds") or {}).get(
                    "downsample") or 1),
                "alpha_step": int(_astep1), "tone_levels": int(_tlev1),
            }
            measured.setdefault("clouds", {})["nowcast_clouds.webp"] = _sz1
        except Exception:
            payload["clouds"]["output_bytes"] = None
        _clouds = None
    if _clouds and _cgrid and (payload.get("clouds") or {}).get("available"):
        try:
            _cl = payload.get("clouds") or {}
            _temp = _clouds.get("temp")
            if _temp is not None:
                # BILINEARE sulla TEMPERATURA: il campo resta continuo e la
                # soglia non viene applicata prima del resampling (era la
                # causa dei blocchi). La sfumatura e' fatta dopo, a 1,5 km.
                if _clouds.get("temp_pub") is not None:
                    _pub_t = _clouds["temp_pub"]
                    _pub_v = np.isfinite(_pub_t)
                else:
                    _pub_t = reproject_to_grid(
                        _temp, _clouds["valid"], _clouds["rd"], _cgrid,
                        resampling="bilinear", clamp_min=None)
                    _pub_v = np.isfinite(_pub_t)
                if _cl.get("mode") == "ir_gray_continuous":
                    _rgba = clouds_mod.rgba_ir_continuous(_pub_t, _pub_v)
                else:
                    _rgba = clouds_mod.rgba_from_temp(
                        _pub_t, _pub_v,
                        blend_c=float(_cl.get("blend_c") or 2.0),
                        blur_px=float(_cl.get("blur_px") or 0.7))
            else:
                # fallback dichiarato: classi nearest (resa vecchia)
                _pub = reproject_to_grid(
                    _clouds["classes"], _clouds["valid"], _clouds["rd"],
                    _cgrid, resampling="nearest", clamp_min=None)
                _pub = np.where(np.isfinite(_pub), _pub, 0).astype(np.uint8)
                _rgba = clouds_mod.rgba_from_classes(_pub)
            if _feather is not None:
                _rgba[:, :, 3] = (
                    _rgba[:, :, 3].astype(np.float32) * _feather
                ).astype(np.uint8)
            if _cc is not None:
                _rgba[:, :, 3] = (
                    _rgba[:, :, 3].astype(np.float32) *
                    _plausibility(_cc)).astype(np.uint8)
                payload["clouds"]["nwp_mask"]["fraction_cc_gt_10"] = round(
                    float((_cc > 0.10).mean()), 4)
                payload["clouds"]["nwp_mask"]["fraction_cc_gt_80"] = round(
                    float((_cc > 0.80).mean()), 4)
            _path = os.path.join(out_dir, clouds_mod.IMAGE_NAME)
            _down = int(_cl.get("downsample") or 1)
            _astep = int(_cl.get("alpha_step") or 0)
            _tlev = int(_cl.get("tone_levels") or 0)
            if _astep > 1 or _tlev > 0:
                _rgba = clouds_mod.quantize_rgba(_rgba, _astep, _tlev)
            _size = clouds_mod.write_rgba_webp(_path, _rgba,
                                               downsample=_down)
            payload["clouds"]["image"] = clouds_mod.IMAGE_NAME
            payload["clouds"]["output_bytes"] = _size
            payload["clouds"]["image_size"] = [
                max(1, _rgba.shape[1] // _down),
                max(1, _rgba.shape[0] // _down)]
            payload["clouds"]["published_pixels"] = int(
                (_rgba[:, :, 3] > 0).sum())
            measured["clouds"] = {clouds_mod.IMAGE_NAME: _size}
            # ADVECTED: una immagine per lead, con la STESSA advezione
            # della pioggia. Il costo misurato e' ~18 x 16 kB.
            _frames = _clouds.get("frames") or {}
            _by_lead = {}
            _tot = _size
            _pub = 0
            for _lead in sorted(_frames):
                _ct = _frames[_lead]
                if _clouds.get("frames_on_output_grid") and \
                        _ct.shape == _rgba.shape[:2]:
                    _pt = _ct
                else:
                    _pt = reproject_to_grid(
                        _ct, np.isfinite(_ct), _clouds["rd"], _cgrid,
                        resampling="bilinear", clamp_min=None)
                if _cl.get("mode") == "ir_gray_continuous":
                    _rgba_l = clouds_mod.rgba_ir_continuous(
                        _pt, np.isfinite(_pt))
                else:
                    _rgba_l = clouds_mod.rgba_from_temp(
                        _pt, np.isfinite(_pt),
                        blend_c=float(_cl.get("blend_c") or 2.0),
                        blur_px=float(_cl.get("blur_px") or 0.7))
                if _feather is not None:
                    _rgba_l[:, :, 3] = (
                        _rgba_l[:, :, 3].astype(np.float32) * _feather
                    ).astype(np.uint8)
                if _cc is not None:
                    _rgba_l[:, :, 3] = (
                        _rgba_l[:, :, 3].astype(np.float32) *
                        _plausibility(_cc)).astype(np.uint8)
                if _astep > 1 or _tlev > 0:
                    _rgba_l = clouds_mod.quantize_rgba(
                        _rgba_l, _astep, _tlev)
                _name = clouds_mod.image_name_for(_lead)
                _sz = clouds_mod.write_rgba_webp(
                    os.path.join(out_dir, _name), _rgba_l,
                    downsample=_down)
                _by_lead[str(int(_lead))] = _name
                _tot += _sz
                _pub += int((_rgba_l[:, :, 3] > 0).sum())
                measured.setdefault("clouds", {})[_name] = _sz
            payload["clouds"]["images_by_lead"] = _by_lead
            # 2026-12-19: 18 file per-lead -> single:false. Resta true solo
            # se non ci sono frame (es. ramo senza pioggia / niente moto).
            payload["clouds"]["single"] = not bool(_by_lead)
            payload["clouds"]["webp"] = {
                "lossless": True, "downsample": int(_down),
                "alpha_step": int(_astep), "tone_levels": int(_tlev),
                "note": ("WebP RGBA lossless quantizzate per il per-lead: "
                         "colore bianco, alpha a passi; la temperatura "
                         "continua e' a monte, non nel file."),
            }
            payload["clouds"]["output_bytes"] = _tot
            payload["clouds"]["published_pixels"] = _pub
            payload["clouds"]["domain_mask"] = (
                "radar_domain_feather_27km" if _feather is not None else None)
            if _dom_pub is not None:
                payload["clouds"]["outside_domain_pixels"] = int(
                    np.asarray(_rgba[:, :, 3] > 0)[
                        np.logical_not(_dom_pub)].sum())
        except Exception as _exc:
            _reason = "{}:{}".format(_exc.__class__.__name__, _exc)
            payload["clouds"]["available"] = False
            payload["clouds"]["image"] = None
            payload["clouds"]["null_reason"] = (
                "image_write_failed:{}".format(_exc.__class__.__name__))
            measured["clouds_error"] = _reason
    if payload.get("available") and native:
        _scfg = dict((config or {}).get("nowcast_snow") or {})
        _sthr = float(_scfg.get("threshold_c") or 1.5)
        try:
            _slot_ms = int(native.get("_latest_ts") or
                           clock_mod.parse_iso8601_utc(
                               payload.get("source_slot"))[0])
        except Exception:
            _slot_ms = None
        _t2m, _tmeta = (
            _load_t2m_field(config or {}, _slot_ms, _cgrid)
            if _slot_ms is not None else (None, "slot_missing"))
        payload["snow"] = {
            "method": "temperature_threshold",
            "phase_recomputed_per_lead": True,
            "lead_hours": {},
            "available": _t2m is not None,
            "null_reason": (None if _t2m is not None else _tmeta),
            "t2m_source": (_tmeta.get("source") if isinstance(_tmeta, dict)
                           else None),
            "t2m_meta": _tmeta if isinstance(_tmeta, dict) else None,
            "threshold_c": _sthr,
            "threshold_tested_c": [1.0, 1.5, 2.0],
            "threshold_counts": {},
            "note": ("stima da temperatura 2 m, non classificazione di fase: "
                     "la fase dipende dal profilo verticale."),
            "snow_pixels": {},
            "mixed_pixels": {},
        }
        rd = native["_rd"]
        grid = native["_grid"]
        for entry in (payload.get("leads") or []):
            lead = int(entry["lead_min"])
            name = entry.get("image") or IMAGE_NAMES.get(lead)
            if not name:
                continue
            try:
                field = reproject_to_grid(native[lead], native["_domain"],
                                          rd, grid)
                _lead_t2m = _t2m
                _lead_hour = None
                if _slot_ms is not None:
                    _lead_ms = _slot_ms + int(lead) * 60000
                    _lead_t2m, _lead_meta = _load_t2m_field(
                        config or {}, _lead_ms, grid)
                    if _lead_t2m is not None:
                        _lead_hour = (_lead_meta or {}).get("hour_index")
                path = os.path.join(out_dir, name)
                payload["snow"]["lead_hours"][str(lead)] = _lead_hour
                _res = write_webp(
                    path, field,
                    t2m=(None if int(lead) == 5 else _lead_t2m),
                    snow_threshold_c=_sthr,
                    full_alpha=(int(lead) == 5))
                if isinstance(_res, tuple):
                    size, _spx, _mpx = _res
                    payload["snow"]["snow_pixels"][str(lead)] = _spx
                    payload["snow"]["mixed_pixels"][str(lead)] = _mpx
                else:
                    size = _res
                measured["images"][name] = size
                if int(lead) == 30 and _t2m is not None:
                    _wet = np.asarray(field, np.float32) > 0.1
                    for _th in (1.0, 1.5, 2.0):
                        payload["snow"]["threshold_counts"][
                            "%.1f" % _th] = int(
                                (_wet & np.isfinite(_t2m) &
                                 (_t2m < _th)).sum())
                # statistiche sulla griglia pubblicata (non su quella nativa)
                entry["stats"]["published_pixels"] = int(
                    np.isfinite(field).sum())
            except Exception as exc:
                reason = "{}:{}".format(exc.__class__.__name__, exc)
                measured["image_errors"][name] = reason
                entry["image"] = None
                entry["image_error"] = reason
        # immagini di PROBABILITA' (colore = probabilita', legenda 0-100%):
        # una per ogni soglia del selettore client, per i lead ufficiali.
        _ens = (payload.get("ensemble") or {})
        for _lead_key, _blk in (_ens.get("leads") or {}).items():
            try:
                _lead = int(_lead_key)
            except (TypeError, ValueError):
                continue
            _fields = (native.get("_ensemble") or {}).get(_lead) or {}
            for _prob_key, _name in (_blk.get("images") or {}).items():
                _prob = (_fields.get("probabilities") or {}).get(_prob_key)
                if _prob is None or not _name:
                    continue
                try:
                    _pub = reproject_to_grid(_prob, native["_domain"], rd,
                                             grid)
                    _size = ensemble_mod.write_prob_webp(
                        os.path.join(out_dir, _name), _pub)
                    measured.setdefault("probability_images", {})[_name] = _size
                    _blk.setdefault("published", {})[_prob_key] = {
                        "pixels": int(np.isfinite(_pub).sum()),
                        "max": (round(float(np.nanmax(_pub)), 4)
                                if np.isfinite(_pub).any() else None),
                    }
                except Exception as _exc:
                    _reason = "{}:{}".format(_exc.__class__.__name__, _exc)
                    measured.setdefault("probability_errors", {})[_name] = _reason
    return measured


def run(bundle, config, out_dir, clock=None, warnings=None):
    """Entry point chiamato da main.py: calcola e scrive, non solleva mai
    per condizioni attese (dato assente -> available:false)."""
    clock = clock if isinstance(clock, clock_mod.Clock) else \
        clock_mod.from_config(config)
    warnings = warnings if warnings is not None else \
        getattr(bundle, "warnings", [])
    payload, native = compute(bundle, config, clock, warnings, out_dir=out_dir)
    try:
        measured = write_products(out_dir, payload, native, config)
    except Exception as exc:
        # un encoder che manca non deve lasciare il prodotto a meta': si
        # degrada a `available:false` DICHIARATO e si scrive comunque il JSON.
        warnings.append("nowcast: image write failed ({}:{})".format(
            exc.__class__.__name__, exc))
        payload = dict(payload, available=False,
                       null_reason="image_write_failed:{}".format(
                           exc.__class__.__name__),
                       leads=[])
        measured = {"images": {}, "image_errors": {}}
    payload["output_bytes"] = {"images": measured["images"]}
    if measured.get("clouds"):
        payload["output_bytes"]["clouds"] = measured["clouds"]
    if measured.get("coverage_mask"):
        payload["output_bytes"]["coverage_mask"] = measured["coverage_mask"]
    if measured.get("clouds_error"):
        payload["output_bytes"]["clouds_error"] = measured["clouds_error"]
    if measured.get("image_errors"):
        payload["output_bytes"]["image_errors"] = measured["image_errors"]
        warnings.append(
            "nowcast: {} frame su {} non scritti (il player li salta)".format(
                len(measured["image_errors"]), len(LEADS_MIN)))
        if not measured["images"]:
            # nessun frame utilizzabile: il prodotto non e' mostrabile. Lo si
            # dichiara (available:false) invece di lasciare un layer vuoto.
            payload = dict(payload, available=False,
                           null_reason="image_write_failed:all_frames")
            warnings.append("nowcast: 0 frame su {} -> available:false".format(
                len(LEADS_MIN)))
    _fb_active, _fb_reason = _status_contract.fallback_from_warnings(warnings)
    payload["fallback"] = _status_contract.build_fallback(_fb_active, _fb_reason, None)
    payload["data_status"] = _status_contract.build_data_status(
        "radar_nowcast",
        source_status=("OK" if payload.get("available") else "UNAVAILABLE"),
        evaluated_at=payload.get("generated_at"),
        fallback_active=_fb_active,
        fallback_reason=_fb_reason,
        source_slot=payload.get("source_slot"),
        reliability_doc=_status_contract.load_reliability(),
    )
    path = os.path.join(out_dir, "nowcast.json")
    _atomic_write_text(path, json.dumps(payload, ensure_ascii=False,
                                        allow_nan=False))
    # la dimensione del JSON si conosce solo dopo la scrittura: resta nella
    # riga di log e nel bundle (non si riscrive il file per un contatore).
    measured["json_bytes"] = os.path.getsize(path)
    bundle.nowcast = payload
    bundle.nowcast_measured = measured
    return payload


# ---------------------------------------------------------------------------
# valutazione (usata dallo script di replay, non dal run operativo)
# ---------------------------------------------------------------------------
def contingency(pred, obs, domain, threshold):
    """(hits, misses, false_alarms, correct_negatives) su dominio valido."""
    ok = np.isfinite(pred) & np.isfinite(obs) & np.asarray(domain, dtype=bool)
    p = np.asarray(pred)[ok] >= threshold
    o = np.asarray(obs)[ok] >= threshold
    hits = int(np.sum(p & o))
    misses = int(np.sum((~p) & o))
    fa = int(np.sum(p & (~o)))
    cn = int(np.sum((~p) & (~o)))
    return hits, misses, fa, cn


def scores(counts):
    """CSI / POD / FAR da (hits, misses, fa, cn); None se non definito."""
    hits, misses, fa, cn = [int(x) for x in counts]
    pod = (hits / float(hits + misses)) if (hits + misses) else None
    far = (fa / float(hits + fa)) if (hits + fa) else None
    csi = (hits / float(hits + misses + fa)) if (hits + misses + fa) else None
    return {"csi": csi, "pod": pod, "far": far,
            "hits": hits, "misses": misses, "false_alarms": fa,
            "correct_negatives": cn}
