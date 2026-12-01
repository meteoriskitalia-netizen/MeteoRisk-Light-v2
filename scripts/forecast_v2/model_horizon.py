#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orizzonte del MODELLO in frame, per dominio forecast_v2.

Perche' esiste questo modulo (e non una costante dentro il motore): lo usano
tre consumatori diversi e devono leggere lo STESSO numero:

  * ``forecast_v2_engine.py``  -> ``expected_frames`` nel manifest del run;
  * ``render_fm_webp.py``      -> ``expected_frames``/``complete``/``pct``
                                  nell'``index.json`` e nei manifest WebP;
  * ``build_timeline_index.py``-> ``expected_frames``/``completed`` nel
                                  ``timeline.json``;
  * ``check_source.py``        -> il check leggero del polling.

Il difetto che il modulo corregge (MISURATO il 2026-12-01 sul payload
pubblicato, branch ``fm2-rendered``): run ECMWF ``20261130T120000Z`` con
``expected_frames=50, frames_available=50, completion_pct=100.0`` quando
l'orizzonte del modello e' 85 frame -> il run e' 50/85 = 58,8%, non 100%.

I valori sono il numero di ``valid_times`` del ``meta.json`` di run COMPLETATI
letti da Open-Meteo S3 il 2026-12-01 (non stimati e non presi dai run nostri):

    dwd_icon                     113  (2026-11-30 00Z e 12Z)
    dwd_icon_eu                   93  (2026-11-30 00Z e 12Z)
    dwd_icon_d2                   49  (2026-11-30 00Z e 12Z)
    ecmwf_ifs025                  85  (2026-11-30 12Z, 2026-12-01 00Z)
    ncep_gfs025 / ncep_gfs013    209  (2026-11-30 00Z/12Z/18Z)
    meteofrance_arpege_world025   67  (2026-11-30 00Z/12Z/18Z)

La tabella e' un PAVIMENTO, non un tetto: se la sorgente dichiara piu' frame
(modello esteso), vince la sorgente. Un dominio senza voce NON inventa un
orizzonte: i consumatori ricadono sul conteggio storico dei frame trovati.
"""

MODEL_HORIZON_FRAMES = {
    "dwd_icon": 113,
    "dwd_icon_eu": 93,
    "dwd_icon_d2": 49,
    "ecmwf_ifs025": 85,
    "ncep_gfs025": 209,
    "ncep_gfs013": 209,
    "meteofrance_arpege_world025": 67,
}


def model_horizon_frames(domain):
    """Frame dell'orizzonte del MODELLO per ``domain``, o ``None`` se ignoto."""
    return MODEL_HORIZON_FRAMES.get(domain)


def expected_frames_for(domain, declared=None):
    """Orizzonte atteso: pavimento di modello, mai sotto ``declared``.

    ``declared`` e' il numero di ``valid_times`` che la sorgente dichiara in
    questo momento (per un run in pubblicazione e' un PREFISSO). Il risultato
    e' ``max(tabella, declared)``; se il dominio non e' in tabella e
    ``declared`` e' assente, torna ``None`` (comportamento storico).
    """
    horizon = MODEL_HORIZON_FRAMES.get(domain)
    try:
        declared_n = int(declared) if declared is not None else None
    except (TypeError, ValueError):
        declared_n = None
    values = [v for v in (horizon, declared_n) if v is not None]
    return max(values) if values else None
