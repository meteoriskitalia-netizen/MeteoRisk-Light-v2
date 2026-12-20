#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — convective_structure.py (DESCRITTORE, non diagnosi)

structural_organization_index (SOI, 0-100) per una track radar. NON e' una
diagnosi meteorologica e NON e' una probabilita': il dato di partenza e' il
mosaico Radar-DPC VMI a SINGOLA RIFLETTIVITA' (nessun Doppler). Senza un campo
di velocita' radiale lo shear azimutale non e' DEFINITO: la rotazione
mesociclonica non e' misurabile con una soglia piu' o meno severa, e' una
grandezza assente dal dato (docs/METODI_VALIDATI_SEVERO.md, sez. 1.0 e 1.9).
Per questo ogni record emette `rotation_measurable: false` con la motivazione
esplicita, e nessun campo porta il nome della diagnosi che il dato non contiene
(ne' quello della struttura rotante, ne' quello del suo sinonimo da manuale).

Il SOI combina cinque descrittori GIA' calcolati dalla pipeline (cella +
tracking + Organization Score). I pesi sono quelli storici del layer, non
calibrati su un dataset etichettato:

    intensity_core    -> 25%  (core convettivo: max e media dBZ della track)
    organization      -> 30%  (Organization Score, banda Organized)
    core_morphology   -> 10%  (solidita' e compattezza: core coeso, NON a linee)
    persistence       -> 15%  (n frame nella finestra di analisi)
    growth_sustained  -> 20%  (crescita area + mantenimento intensita')

Livelli (descrittivi, non categorie meteorologiche):
    0-49   unorganized   SOI sotto 50: NESSUNA affermazione sull'assenza di
                         organizzazione (l'indice misura solo cio' che vede)
    50-64  organized
    65-79  strong
    80-100 intense

Il flag `candidate=True` richiede GATE espliciti PRIMA di ogni record:
intensita' reale (max_dbz >= soglia), frame minimi, Organization Score sopra
il floor della banda "Organized" e SOI >= candidate_soi. Il gate NON dichiara
una rotazione: dichiara che i descrittori disponibili superano le soglie.

`confidence` e' DERIVATA (mai una costante): vedi derive_confidence() per la
formula, i pesi e il cap applicato quando la copertura dati non e' ancora nota.

COMPOSIZIONE PUBBLICATA (2026-11-11): ogni record porta `cell_count` (celle
della maschera dell'ultimo frame), `area_km2` (area dell'ultimo frame),
`distance_km` (lunghezza del percorso), `track_points` (punti usati),
`track_coherent`, `motion_reliable` (bool) e `motion_null_reason` (motivo
esplicito quando il moto non e' pubblicabile). Dal 2026-11-11 il record porta
anche il CONTORNO della struttura alla posizione attuale (`outline`, GeoJSON
Polygon, piu' `outline_null_reason`, `outline_source`, `outline_pixel_count`,
`outline_area_km2`, `outline_polygon_area_km2`, `outline_coverage_pct`,
`outline_vertices`, `outline_holes`, `outline_holes_dropped`,
`outline_components_dropped`): il contorno viene risolto da forecast.py sulla
maschera del footprint e pubblicato ANCHE quando `forecast` e' null (moto non
affidabile), perche' e' un dato della struttura, non del cono. `track_coherent`
e' True solo
con almeno 4 punti e nessun segmento oltre il gate di continuita' delle celle
(110 km/h, forecast.SPEED_RANGE_KMH[1]): se e' False il record NON puo'
dichiarare `motion_quality="reliable"` - `velocity_kmh` e' null con
`motion_null_reason="track_not_coherent"`.

FILTRO DI PUBBLICAZIONE (2026-11-11): `split_publishable()` esclude da
`convective_structures.json` i record con `track_coherent=False` e ne dichiara
il numero (`skipped_incoherent`). Il filtro NON tocca il calcolo: il record
resta in `bundle.convective_structures` (e quindi in
`tracks.json`/`storm_tracks.json`) per l'audit. Se tutte le strutture vengono
scartate il file pubblicato resta valido con `structures: []`.
"""

from . import forecast as forecast_mod
from .tracking import haversine_km, is_latest_frame

import numpy as np

DATA_LIMITS_NOTE = (
    "Radar-DPC VMI a singola riflettivita' (nessun Doppler): rotazione "
    "mesociclonica NON misurabile (rotation_measurable=false). SOI = "
    "descrittore morfologico composito 0-100, NON una diagnosi e NON una "
    "probabilita'."
)

# Etichetta del motivo per cui la rotazione non e' misurabile (costante, cosi'
# che client e test leggano lo stesso valore).
ROTATION_NULL_REASON = "no_radial_velocity_in_dpc_2d_mosaic"

_DEF_BANDS = [
    (0.0, 49.0, "unorganized"),
    (50.0, 64.0, "organized"),
    (65.0, 79.0, "strong"),
    (80.0, 100.0, "intense"),
]

_DEF_WEIGHTS = {
    "intensity_core": 0.25,
    "organization": 0.30,
    "core_morphology": 0.10,
    "persistence": 0.15,
    "growth_sustained": 0.20,
}

# L7 — normalizzazione della MEDIA dBZ (mean core): estremi NOMINATI (non magic).
_DBZ_MEAN_NORM_LO = 20.0   # dBZ floor per la normalizzazione della media
_DBZ_MEAN_NORM_HI = 45.0   # dBZ ceiling per la normalizzazione della media

# Pesi della confidenza derivata (somma 1.0 quando tutti e tre i termini sono
# disponibili). Vedi derive_confidence().
CONF_WEIGHTS = {"gates": 0.50, "persistence": 0.30, "coverage": 0.20}
CONF_BANDS = [
    (0.00, 0.34, "very_low"),
    (0.34, 0.55, "low"),
    (0.55, 0.75, "medium"),
    (0.75, 1.01, "high"),
]


def _cfg_defaults():
    """Blocco convective_structure di default (riflette config.CONFIG)."""
    from . import config as _cfg
    return _cfg.CONFIG["convective_structure"]


def _organized_floor(cfg):
    """Soglia minima dell'Organization Score per il gate 'organization_organized'.

    R1: NON un magic number. E' il floor della banda 'Organized Convective Cell'
    in scoring.bands (fonte unica); override opzionale con cfg
    ['organization_organized']. Fallback 56.0 solo se la banda e' assente."""
    override = cfg.get("organization_organized")
    if override is not None:
        return float(override)
    from . import config as _cfg
    for lo, _hi, name in _cfg.CONFIG["scoring"]["bands"]:
        if name == "Organized Convective Cell":
            return float(lo)
    return 56.0


def _clamp01(x):
    return max(0.0, min(1.0, x))


def _norm(x, lo, hi):
    return _clamp01((x - lo) / max(hi - lo, 1e-9))


def _track_values(track):
    """max/mean dBZ e attributi morfologici medi dai punti della track.

    I TrackPoint/StormTrackPoint espongono max_dbz, mean_dbz, solidity e
    compactness (NON p90/eccentricita': non propagati a livello di track)."""
    maxes = [p.max_dbz for p in track.points]
    means = [p.mean_dbz for p in track.points]
    solidity = getattr(track.motion, "get", lambda _k, _d: None)("_avg_solidity", None)
    compactness = getattr(track.motion, "get", lambda _k, _d: None)("_avg_compactness", None)
    if solidity is None:
        solidity = sum(p.solidity for p in track.points) / max(len(track.points), 1)
    if compactness is None:
        compactness = sum(p.compactness for p in track.points) / max(len(track.points), 1)
    return maxes, means, float(solidity), float(compactness)


def _components(track, cfg):
    """Componenti 0..1 del SOI per una track (>=2 punti)."""
    n = len(track.points)
    maxes, means, sol, comp = _track_values(track)
    ref_hi = float(cfg["intensity_ref_dbz"][1])
    ref_lo = float(cfg["intensity_ref_dbz"][0])

    max_dbz_max = max(maxes) if maxes else 0.0
    mean_dbz_mean = sum(means) / len(means) if means else 0.0
    intensity_core = 0.6 * _norm(max_dbz_max, ref_lo, ref_hi) + \
        0.4 * _norm(mean_dbz_mean, _DBZ_MEAN_NORM_LO, _DBZ_MEAN_NORM_HI)

    org = track.motion.get("organization_score", 0) or 0
    organization = _clamp01(float(org) / 100.0)

    # core_morphology: core COESO (solidita' alta) e COMPATTO (compattezza bassa);
    # penalizza l'eco a linea (compactness molto alta) e le celle fragili.
    sol_comp = _clamp01((sol - 0.5) / 0.4)
    comp_ref = float(cfg.get("compactness_ref", 8.0))
    inv_comp = 1.0 - _clamp01((comp - 1.0) / max(comp_ref - 1.0, 1e-9))
    core_morphology = 0.5 * sol_comp + 0.5 * inv_comp

    persistence = _clamp01(n / float(cfg.get("persistence_ref_frames", 5)))

    areas = [p.area_km2 for p in track.points]
    if areas[-1] > areas[0] and areas[0] > 0:
        growth = _clamp01((areas[-1] - areas[0]) / max(areas[0], 1e-9) / 2.0)
    else:
        growth = 0.0
    intensity_kept = 1.0 - _clamp01((maxes[0] - maxes[-1]) / max(maxes[0], 1e-9)) \
        if maxes and maxes[0] > 0 else 1.0
    growth_sustained = 0.6 * growth + 0.4 * intensity_kept

    return {
        "intensity_core": round(intensity_core, 4),
        "organization": round(organization, 4),
        "core_morphology": round(core_morphology, 4),
        "persistence": round(persistence, 4),
        "growth_sustained": round(growth_sustained, 4),
    }


def _gates(track, cfg):
    """Gate espliciti (prima di qualunque record pubblicato)."""
    max_dbz_max = max((p.max_dbz for p in track.points), default=0.0)
    org = track.motion.get("organization_score", 0) or 0
    return {
        "intensity_core_dbz": max_dbz_max >= float(cfg["intensity_core_dbz"]),
        "min_frames": len(track.points) >= int(cfg.get("min_frames", 2)),
        "organization_organized": float(org) >= _organized_floor(cfg),
    }


def classify_level(soi, cfg=None):
    """Banda di livello per il SOI (0-100)."""
    cfg = cfg or _cfg_defaults()
    bands = cfg.get("bands", _DEF_BANDS)
    for lo, hi, name in bands:
        if lo <= soi <= hi:
            return name
    return "unorganized"


def _level_band(value, bands, fallback):
    for lo, hi, name in bands:
        if lo <= value < hi:
            return name
    return fallback


def derive_confidence(gates=None, n_points=0, coverage=None, cfg=None):
    """Confidenza DERIVATA (0-1) + livello, con la formula scritta qui.

    FORMULA (documentata, non calibrata su un dataset etichettato):

        conf = 0.50 * G + 0.30 * P + 0.20 * C

        G = gate superati / gate totali          (0, 1/3, 2/3, 1)
        P = clamp01((n_points - 1) / (persistence_ref_frames - 1))
            persistenza osservata: 1.0 a `persistence_ref_frames` frame
        C = descrittori dell'OSSERVAZIONE disponibili / 4
            (hook, structure, ot, lightning). DAL 2026-11-21 il chiamante
            Fase 2 (main.py) esclude `env`: e' il contesto NWP previsto e non
            puo' aumentare la confidenza del radar. `env` resta un descrittore
            SEPARATO in soi_v2 (aggregate.DEFAULT_WEIGHTS["env"] = 0.08).

    C e' ignoto quando la confidenza viene emessa dalla Fase 1 (la Fase 2 gira
    dopo, per candidato): in quel caso i pesi di G e P si RINORMALIZZANO sulla
    loro somma (0.80) e il risultato e' LIMITATO a "medium" — senza copertura
    dati non si dichiara "high". La Fase 2 richiama questa funzione con C noto
    e sovrascrive il valore (`confidence_detail.terms` mostra i tre termini).

    Ritorna dict: confidence, score, terms, bands, capped (bool).
    """
    cfg = cfg or _cfg_defaults()
    gates = gates or {}
    total = len(gates)
    passed = sum(1 for v in gates.values() if v)
    g = (passed / float(total)) if total else 0.0

    ref_frames = max(int(cfg.get("persistence_ref_frames", 5)), 2)
    p = _clamp01((max(int(n_points), 0) - 1) / float(ref_frames - 1))

    capped = coverage is None
    if coverage is None:
        wsum = CONF_WEIGHTS["gates"] + CONF_WEIGHTS["persistence"]
        score = (CONF_WEIGHTS["gates"] * g + CONF_WEIGHTS["persistence"] * p) / wsum
        c = None
        terms = {"gates": round(g, 4), "persistence": round(p, 4),
                 "coverage": None, "weights_effective": {
                     "gates": round(CONF_WEIGHTS["gates"] / wsum, 4),
                     "persistence": round(CONF_WEIGHTS["persistence"] / wsum, 4),
                     "coverage": 0.0}}
    else:
        c = _clamp01(float(coverage))
        score = (CONF_WEIGHTS["gates"] * g + CONF_WEIGHTS["persistence"] * p
                 + CONF_WEIGHTS["coverage"] * c)
        terms = {"gates": round(g, 4), "persistence": round(p, 4),
                 "coverage": round(c, 4),
                 "weights_effective": dict(CONF_WEIGHTS)}

    level = _level_band(round(score, 6), CONF_BANDS, "very_low")
    if capped and level == "high":
        level = "medium"
    return {"confidence": level, "score": round(score, 4), "terms": terms,
            "bands": CONF_BANDS, "capped": capped}


def _integral_soi(track, cfg):
    """SOI (0-100) + livello + componenti + gate. Richiede >=2 punti."""
    if len(track.points) < 2:
        return 0, "unorganized", False, {}, {}, {}
    components = _components(track, cfg)
    weights = cfg.get("weights", _DEF_WEIGHTS)
    soi = 0.0
    for key, comp in components.items():
        soi += comp * float(weights.get(key, 0.0))
    soi = int(round(100.0 * max(0.0, min(1.0, soi))))
    level = classify_level(soi, cfg)
    gates = _gates(track, cfg)
    candidate = (soi >= float(cfg.get("candidate_soi", 65.0))
                 and gates["intensity_core_dbz"] and gates["min_frames"]
                 and gates["organization_organized"])
    return soi, level, candidate, gates, components, weights


def structural_organization_index(track, cfg=None):
    """API pubblica: (soi, level, candidate, gates, components)."""
    cfg = cfg or _cfg_defaults()
    soi, level, candidate, gates, components, _w = _integral_soi(track, cfg)
    return soi, level, candidate, gates, components


def _system_key(bundle, track, track_type, cfg):
    """(chiave di sistema, nome sistema, merged_from) per il dedup.

    Chiave = identita' dello storm object che contiene l'ultimo punto della
    track (se risolvibile) + finestra temporale (ora UTC del last_seen).
    Una cella e lo storm object che la contiene finiscono cosi' sulla STESSA
    chiave e producono UN solo record, con `merged_from` che dichiara le due
    sorgenti (docs/STUDIO_SUPERCELLE_RADAR.md, difetto 7)."""
    obs_src = [p for p in track.points
               if getattr(p, "observed", True)
               and getattr(p, "position_source", None)
               != "coasted"] or track.points
    last = obs_src[-1]
    window = (last.timestamp_iso or "")[:13]        # YYYY-MM-DDTHH
    if track_type == "storm_object":
        return ("storm_object:{}".format(track.track_id), "storm_object", window)
    frame = int(getattr(last, "frame_index", -1))
    cell_id = getattr(last, "cell_id", None)
    objs = getattr(bundle, "storm_objects_by_frame", None) or []
    if cell_id is not None and 0 <= frame < len(objs):
        for obj in objs[frame] or []:
            if cell_id in (getattr(obj, "cell_ids", None) or []):
                sid = getattr(obj, "track_id", None)
                if sid is not None:
                    return ("storm_object:{}".format(sid), "cell", window)
    return ("cell:{}".format(track.track_id), "cell", window)


def _track_coherence(points):
    """(coerente, velocita' massima segmentale) sul gate di continuita' 110.

    Fonte unica del valore: forecast.SPEED_RANGE_KMH[1], la stessa usata dal
    tracker delle celle. Un segmento con dt <= 0 rende il track NON coerente
    (la velocita' implicita non e' definita, non si assume nulla). Un track
    con meno di 4 punti e' NON coerente: troppo corto per un moto
    pubblicabile, anche se i suoi segmenti sono lenti."""
    worst = None
    if len(points) < 4:
        return False, worst
    max_speed = float(forecast_mod.SPEED_RANGE_KMH[1])
    for a, b in zip(points, points[1:]):
        dt_h = (b.timestamp_ms - a.timestamp_ms) / 3600000.0
        if dt_h <= 0:
            return False, worst
        speed = haversine_km(a.lonlat, b.lonlat) / dt_h
        if worst is None or speed > worst:
            worst = speed
        if speed > max_speed:
            return False, worst
    return True, worst


def _align_cell_count(rec):
    """1.3.1.17 — allinea `cell_count` ai nuclei >=35 dBZ per il layer cella.

    Il layer cella ha `cell_count`=1 per costruzione (un blob 20 dBZ), mentre
    `system_type` e `morphology_class` usano i nuclei >=35 dBZ dell'outline
    (`outline_core_count`). Per togliere la contraddizione «1 cella» vs
    «Sistema multicella» (es. cel138: 1 cella registrata, 2 nuclei), per
    `track_type='cell'` il `cell_count` pubblicato diventa
    `max(cell_count, outline_core_count)` e l'originale resta in
    `cell_count_recorded` (audit). `storm_object` non viene toccato
    (cell_count e' il numero di celle dello storm object)."""
    if not isinstance(rec, dict) or rec.get("track_type") != "cell":
        return rec
    recorded = rec.get("cell_count")
    if recorded is not None and "cell_count_recorded" not in rec:
        rec["cell_count_recorded"] = recorded
    cores = rec.get("outline_core_count")
    try:
        cores_n = int(cores) if cores is not None and float(cores) > 0 else 0
    except (TypeError, ValueError):
        cores_n = 0
    try:
        cur_n = int(recorded) if recorded is not None else 1
    except (TypeError, ValueError):
        cur_n = 1
    if cores_n > cur_n:
        rec["cell_count"] = cores_n
    return rec


def _candidate_dict(bundle, track, track_type, cfg, soi,
                    level, candidate, gates, components):
    """Rappresentazione JSON (solo track candidate)."""
    n = len(track.points)
    last = track.points[-1]
    # Il punto COASTED e' una STIMA: non porta `cell_id`/`storm_object_id` e
    # non ha una maschera osservata. La geometria va risolta sull'ultima
    # OSSERVAZIONE (altrimenti il poligono resta `cell_not_found` anche se la
    # struttura e' stata vista pochi minuti prima).
    observed = [p for p in track.points
                if getattr(p, "observed", True)
                and int(getattr(p, "frame_index", -1)) >= 0]
    last_obs = observed[-1] if observed else last
    coherent, _max_seg_speed = _track_coherence(track.points)
    # Track CORTA ma geometricamente SANA: <4 punti non bastano per un moto
    # pubblicabile, ma la struttura e' un'osservazione reale. Il filtro di
    # pubblicazione scartava anche queste e nascondeva eventi al suolo
    # (misurato: LIML 2026-07-18T19:50Z, storm track da 3 punti a 19:35 con
    # l'eco sulla stazione). Si pubblicano SOLO se nessun segmento supera il
    # gate 110 km/h; un salto impossibile resta scartato.
    short_safe = False
    coherence_reason = None
    if not coherent:
        if n < 4:
            short_safe = True
            max_speed = float(forecast_mod.SPEED_RANGE_KMH[1])
            for a, b in zip(track.points, track.points[1:]):
                dt_h = (b.timestamp_ms - a.timestamp_ms) / 3600000.0
                if dt_h <= 0 or (haversine_km(a.lonlat, b.lonlat) / dt_h
                                 > max_speed):
                    short_safe = False
                    break
            coherence_reason = ("insufficient_points_safe" if short_safe
                                else "insufficient_points_jump")
        else:
            coherence_reason = "speed_gate"
    dist = track.motion.get("distance_km")
    if dist is None:
        dist = sum(haversine_km(a.lonlat, b.lonlat)
                   for a, b in zip(track.points, track.points[1:]))
    motion_quality = track.motion.get("motion_quality")
    motion_null_reason = track.motion.get("motion_null_reason")
    velocity = track.motion.get("velocity_kmh")
    if not coherent:
        # Un track con un salto impossibile non e' utilizzabile per il moto:
        # nessuna velocity pubblicata e nessuna qualita' "reliable".
        velocity = None
        motion_quality = "unreliable"
        motion_null_reason = "track_not_coherent"
    elif velocity is None:
        if motion_quality == "reliable":
            motion_quality = "unreliable"
        motion_null_reason = motion_null_reason or "velocity_unavailable"
    # REGOLA UNICA (tracking.is_latest_frame): len(cells_by_frame)-1, anche con
    # frame vuoti intercalati. Stessa funzione usata da forecast.py.
    # 1.3.1.12 — on_latest/status/forecast dall'ultima OSSERVAZIONE, non dal
    # punto coasted (stima): un track morto o con ultimo punto stimato non
    # puo' essere pubblicato come active/on_latest.
    on_latest = is_latest_frame(
        getattr(last_obs, "frame_index", None),
        getattr(bundle, "cells_by_frame", None))
    phase = "birth" if candidate and n <= int(cfg.get("birth_frames", 3)) else \
        ("sustained" if candidate else "n/a")
    max_dbz_max = max(p.max_dbz for p in track.points)
    mean_dbz_mean = sum(p.mean_dbz for p in track.points) / max(n, 1)
    last_pt_observed = bool(
        getattr(last, "observed", True)
        and getattr(last, "position_source", None) != "coasted")
    if on_latest:
        status = "active"
    elif last_pt_observed:
        status = track.status
    elif track.status == "active":
        # Track ancora "active" nel tracker ma l'ultimo punto e' una stima:
        # non e' un'osservazione corrente e non riceve forecast.
        status = "coasting"
    else:
        status = track.status
    last_estimated = None
    if not last_pt_observed:
        last_estimated = {
            "timestamp": last.timestamp_iso,
            "frame_index": int(getattr(last, "frame_index", -1)),
            "position": [round(last.lonlat[0], 5), round(last.lonlat[1], 5)],
            "distance_from_last_observed_km": round(
                haversine_km(last.lonlat, last_obs.lonlat), 2),
        }
    conf = derive_confidence(gates=gates, n_points=n,
                             coverage=None, cfg=cfg)
    key, origin, window = _system_key(bundle, track, track_type, cfg)
    # TREND D'AREA/INTENSITA' (2026-11-29, finestra estesa a 18 frame).
    # Coordinate lagrangiane: i punti del track sono gia' la storia della
    # cella; la pendenza e' per minuto. Limite dichiarato, non fisica.
    _pts = [p for p in track.points if getattr(p, "area_km2", None)]
    _area_slope = _int_slope = None
    if len(_pts) >= 3:
        try:
            _t = np.asarray([float(p.timestamp_ms) / 60000.0 for p in _pts])
            _a = np.log(np.maximum(
                np.asarray([float(p.area_km2) for p in _pts]), 1.0))
            _i = np.asarray([float(p.max_dbz) for p in _pts])
            _area_slope = float(np.polyfit(_t - _t[-1], _a, 1)[0])
            _int_slope = float(np.polyfit(_t - _t[-1], _i, 1)[0])
        except Exception:
            _area_slope = _int_slope = None
    _age = max(0, n - 1) * 5
    if n <= int(cfg.get("birth_frames", 3)):
        _life = "birth"
    elif _area_slope is not None and _area_slope > 0.004:
        _life = "growth"
    elif _area_slope is not None and _area_slope < -0.004:
        _life = "decay"
    else:
        _life = "mature"
    return {
        # 1.3.2.3 — stessa ancora di `_system_key`/`last_seen` (ultima
        # OSSERVAZIONE; un punto stimato non sposta l'ora del record).
        "structure_id": "CS-{}-{}{:03d}".format(
            (last_obs.timestamp_iso or "")[:13], track_type[:3],
            int(track.track_id)),
        "system_key": key,
        "time_window": window,
        "track_id": track.track_id,
        "track_type": track_type,
        # Identita' della geometria: ultima OSSERVAZIONE (fallback sull'ultimo
        # punto solo se non esiste alcun punto osservato).
        "cell_id": getattr(last_obs, "cell_id", None) or getattr(last, "cell_id", None),
        "storm_object_id": (getattr(last_obs, "storm_object_id", None)
                            or getattr(last, "storm_object_id", None)),
        "soi": soi,
        "n_points": n,
        # Composizione della struttura (2026-11-11): celle della maschera,
        # area e percorso dell'ultimo frame, punti usati, utilizzabilita'.
        "cell_count": int(getattr(last_obs, "cell_count", 1) or 1),
        "area_km2": round(float(last_obs.area_km2), 2),
        "distance_km": round(float(dist), 2) if dist is not None else None,
        "track_points": n,
        "track_coherent": coherent,
        # 1.3.0.87 — track corta ma senza salti: pubblicabile con moto nullo.
        # `track_short_safe` e' True solo con <4 punti e nessun segmento
        # oltre il gate 110 km/h; `track_coherence_reason` lo dichiara.
        "track_short_safe": bool(short_safe),
        "track_coherence_reason": coherence_reason,
        # Moto pubblicabile: stessa decisione del blocco `motion`, esposta al
        # livello superiore per il pannello (che non deve ricostruirla).
        "motion_reliable": bool(coherent and velocity is not None
                                and motion_quality == "reliable"),
        "motion_null_reason": motion_null_reason,
        "level": level,
        "candidate": candidate,
        "phase": phase,
        # Evoluzione (2026-11-29): trend per minuto in coordinate
        # lagrangiane (punti del track) + fase del ciclo di vita.
        "area_trend_per_min": (round(_area_slope, 6)
                               if _area_slope is not None else None),
        "intensity_trend_dbz_per_min": (round(_int_slope, 5)
                                        if _int_slope is not None else None),
        "lifecycle_phase": _life,
        "lifecycle_basis": {
            "age_min": int(_age), "track_points": int(n),
            "area_slope_log_per_min": (round(_area_slope, 6)
                                       if _area_slope is not None else None),
            "intensity_slope_dbz_per_min": (round(_int_slope, 5)
                                            if _int_slope is not None else None),
            "thresholds": {"growth_gt": 0.004, "decay_lt": -0.004},
            "note": ("fase descrittiva da eta'+area+trend, non una "
                     "classificazione meteorologica"),
        },
        "status": status,
        "track_status_raw": track.status,
        "on_latest_frame": on_latest,
        "rotation_measurable": False,
        "rotation_null_reason": ROTATION_NULL_REASON,
        "first_seen": track.points[0].timestamp_iso,
        # 1.3.1.12 — last_seen = ultima OSSERVAZIONE (stesso istante del
        # poligono pubblicato); l'eventuale punto stimato e' separato in
        # `last_estimated` (None se l'ultimo punto e' osservato).
        "last_seen": last_obs.timestamp_iso,
        "last_estimated": last_estimated,
        # Tempo dell'ultima OSSERVAZIONE: e' l'istante a cui appartiene il
        # poligono pubblicato (il punto coasted non ha una maschera).
        "last_observed": last_obs.timestamp_iso,
        "last_observed_frame": int(getattr(last_obs, "frame_index", -1)),
        "observed_points": len(observed),
        "coasted_points": int(n - len(observed)),
        "last_observed_position": [round(last_obs.lonlat[0], 5),
                                   round(last_obs.lonlat[1], 5)],
        "position": [round(last_obs.lonlat[0], 5),
                     round(last_obs.lonlat[1], 5)],
        "intensity": {
            "max_dbz": round(max_dbz_max, 2),
            "mean_dbz": round(mean_dbz_mean, 2),
            "delta_dbz": track.motion.get("intensity_delta_dbz"),
        },
        "organization": {
            "organization_score": track.motion.get("organization_score"),
            "classification": track.motion.get("classification"),
        },
        "motion": {
            "velocity_kmh": round(velocity, 1) if velocity is not None else None,
            # Qualita' del moto (2026-11-10): "reliable" | "unreliable".
            # Quando `velocity_kmh` e' null il motivo e' in
            # `motion_null_reason` (fit_residual_too_high / fit_not_used /
            # non_positive_duration / insufficient_points /
            # track_not_coherent). `motion_source` dice se il valore viene dal
            # fit pesato o e' un fallback.
            # 2026-11-11: `reliable` e' VIETATO quando `track_coherent` e'
            # False (vedi _track_coherence).
            "motion_quality": motion_quality,
            "motion_null_reason": motion_null_reason,
            "motion_source": track.motion.get("motion_source"),
            "direction_toward_deg": track.motion.get("direction_toward_deg"),
            "distance_km": track.motion.get("distance_km"),
            "duration_min": track.motion.get("duration_min"),
            "area_growth_pct": track.motion.get("area_growth_pct"),
        },
        "components": components,
        "gates": gates,
        "confidence": conf["confidence"],
        "confidence_detail": conf,
        "merged_from": [origin],
    }


def _evaluated_tracks(bundle):
    """Lista (track, track_type) da valutare (layer cella + storm object)."""
    out = [(t, "cell") for t in getattr(bundle, "tracks", [])]
    out += [(t, "storm_object") for t in getattr(bundle, "storm_tracks", [])]
    return out


def dedup_records(records):
    """UN record per sistema (chiave: sistema + finestra temporale).

    Regola di fusione DETERMINISTICA: lo storm object e' l'identita' aggregata
    e resta la base del record; il record cella viene allegato in
    `merged_cell` (stesso `first_seen` implica stesso oggetto: nessuna cella
    viene fusa su un sistema diverso). `merged_from` elenca le sorgenti.
    L'ordine di uscita e' stabile: (-soi, track_type, track_id)."""
    merged = {}
    order = []
    for rec in records:
        key = (rec.get("system_key"), rec.get("time_window"))
        if key not in merged:
            merged[key] = dict(rec)
            merged[key]["merged_from"] = list(rec.get("merged_from") or [])
            order.append(key)
            continue
        base = merged[key]
        incoming = dict(rec)
        if base.get("track_type") == "storm_object":
            base["merged_cell"] = {
                "track_id": incoming.get("track_id"),
                "structure_id": incoming.get("structure_id"),
                "soi": incoming.get("soi"),
                "level": incoming.get("level"),
                "first_seen": incoming.get("first_seen"),
                "last_seen": incoming.get("last_seen"),
            }
            base["merged_from"] = ["cell", "storm_object"]
        else:
            # base = cella: promuove lo storm object a base (identita' aggregata)
            obj = dict(rec)
            cell = base
            obj["merged_from"] = ["cell", "storm_object"]
            obj["merged_cell"] = {
                "track_id": cell.get("track_id"),
                "structure_id": cell.get("structure_id"),
                "soi": cell.get("soi"),
                "level": cell.get("level"),
                "first_seen": cell.get("first_seen"),
                "last_seen": cell.get("last_seen"),
            }
            merged[key] = obj
    out = []
    for key in order:
        rec = merged[key]
        rec["merged_from"] = sorted(set(rec.get("merged_from") or []),
                                    key=lambda s: (s != "cell", s))
        out.append(rec)
    out.sort(key=lambda r: (-int(r.get("soi") or 0),
                            str(r.get("track_type") or ""),
                            int(r.get("track_id") or 0)))
    return out


def split_publishable(records):
    """(record pubblicabili, numero scartati) per convective_structures.json.

    Regola di PUBBLICAZIONE (2026-11-11), applicata DOPO `_track_coherence`:
    un record con `track_coherent=False` non viene pubblicato perche' il suo
    moto non e' determinabile (una riga "Moto non determinabile" per 6
    strutture su 7 e' rumore, non informazione). Non e' un filtro di calcolo:
    il record resta in `bundle.convective_structures` e quindi in
    `tracks.json`/`storm_tracks.json` per l'audit.

    Nessun secondo criterio: un record coerente (e gia' candidato, cioe' con
    SOI >= candidate_soi) viene pubblicato. Un record senza il campo
    `track_coherent` (chiamanti storici che costruiscono il payload a mano)
    NON viene scartato: il filtro scatta solo su `False` esplicito.
    """
    publishable = []
    skipped = 0
    for rec in records or []:
        if rec.get("track_coherent") is False:
            # 1.3.0.87: una track CORTA ma senza salti (track_short_safe) e'
            # un'osservazione reale: si pubblica con moto non affidabile e
            # forecast nullo. Solo i salti impossibili restano scartati.
            if rec.get("track_short_safe") is True:
                rec["short_track_published"] = True
                publishable.append(rec)
                continue
            skipped += 1
            continue
        publishable.append(rec)
    return publishable, skipped


# Campi del contorno pubblicati a livello di RECORD (fuori dal blocco
# `forecast`): (chiave record, chiave meta di forecast.build_outline).
_OUTLINE_FIELDS = (
    ("outline", "geometry"),
    ("outline_null_reason", "null_reason"),
    ("outline_source", "source"),
    ("outline_pixel_count", "pixel_count"),
    ("outline_area_km2", "area_km2"),
    ("outline_polygon_area_km2", "polygon_area_km2"),
    ("outline_coverage_pct", "coverage_pct"),
    ("outline_vertices", "vertices"),
    ("outline_holes", "holes"),
    ("outline_holes_dropped", "holes_dropped"),
    ("outline_components_dropped", "components_dropped"),
    # 1.3.0.87 — geometria a NUCLEI (MultiPolygon di tutti i core >= core_dbz).
    ("outline_envelope_area_km2", "envelope_area_km2"),
    ("outline_core_area_km2", "core_area_km2"),
    ("outline_core_dbz", "core_dbz"),
    ("outline_core_basis", "core_basis"),
    ("outline_core_fallback", "core_fallback"),
    ("outline_buffer_km", "buffer_km"),
    ("outline_core_count", "core_count"),
    ("outline_cores", "cores"),
    ("outline_frame_iso", "frame_iso"),
)


def _copy_outline(rec, block, meta):
    """Sposta il contorno dal blocco forecast al record (o dal meta).

    `block` non None: i campi `outline_*` sono gia' nel blocco e vengono
    rimossi da li' (una sola copia nel JSON pubblicato). `block` None: il
    contorno viene dal meta di forecast.build_outline (record senza forecast).
    """
    if block is not None:
        for rec_key, _meta_key in _OUTLINE_FIELDS:
            rec[rec_key] = block.pop(rec_key, None)
        return
    for rec_key, meta_key in _OUTLINE_FIELDS:
        rec[rec_key] = (meta or {}).get(meta_key)


# Campi della triangolazione NWP pubblicati a livello di RECORD (fuori dal
# blocco `forecast`), come per il contorno: (chiave record).
_MOTION_FIELDS = (
    "nwp_motion", "nwp_motion_null_reason", "nwp_motion_detail",
    "motion_blend", "motion_weights", "motion_blend_components",
    "ensemble", "ensemble_basis", "ensemble_null_reason",
    "ensemble_members", "ensemble_mean", "ensemble_spread_km",
    # Mistura di ipotesi (2026-11-11): composizione verificabile a livello
    # record, come gli altri campi dell'ensemble.
    "ensemble_hypotheses", "ensemble_member_hypothesis",
)


def _copy_motion(rec, block, meta):
    """Sposta i campi NWP/ensemble dal blocco forecast al record.

    `block` non None: le chiavi sono gia' nel blocco e vengono rimosse da li'
    (una sola copia nel JSON). `block` None: i campi vengono dal meta di
    forecast.build_motion (record senza cono, ensemble ancora possibile se
    motion_nwp e' valido)."""
    if block is not None:
        for key in _MOTION_FIELDS:
            rec[key] = block.pop(key, None)
        return
    for key in _MOTION_FIELDS:
        rec[key] = (meta or {}).get(key)


def outline_frame_indices(bundle, cfg=None):
    """Indici timeline dell'ultima OSSERVAZIONE delle track candidate.

    1.3.1.12 — con il fetch incrementale i frame vecchi sono ricostruiti
    dall'archivio celle (nessun raster in memoria): il chiamante puo'
    scaricare il solo raster VMI di questi slot per calcolare outline e
    elongazione anche dei track morti. Stessa selezione di `evaluate`.
    """
    cfg = cfg or _cfg_defaults()
    out = set()
    for track, _track_type in _evaluated_tracks(bundle):
        if len(track.points) < 2:
            continue
        try:
            _soi, _level, candidate, _gates, _comp, _w = _integral_soi(
                track, cfg)
        except Exception:
            continue
        if not candidate:
            continue
        obs = [p for p in track.points
               if getattr(p, "observed", True)
               and int(getattr(p, "frame_index", -1)) >= 0]
        if not obs:
            continue
        idx = int(getattr(obs[-1], "frame_index", -1))
        if idx >= 0:
            out.add(idx)
    return sorted(out)


def evaluate(bundle, cfg=None):
    """Valuta tutte le track (cella + storm object) e popola
    bundle.convective_structures (solo candidati, DEDUP per sistema) e
    bundle.structure_tracks_evaluated.

    Layer ADDITIVO: mai fallisce il run (errori -> warning in main.py).
    Ritorna la lista dei record. Ogni record riceve la chiave `forecast`
    (forecast.py, blocco <=2h o None se non computabile) e
    `forecast_null_reason` (None se il blocco esiste; altrimenti il motivo:
    `fit_not_used`, `velocity_missing`, `motion_unreliable` o un motivo di
    non computabilita')."""
    cfg = cfg or _cfg_defaults()
    raw = []
    for track, track_type in _evaluated_tracks(bundle):
        if len(track.points) < 2:
            continue
        soi, level, candidate, gates, components, _w = _integral_soi(track, cfg)
        if not candidate:
            continue
        raw.append(_candidate_dict(
            bundle, track, track_type, cfg, soi, level,
            candidate, gates, components))
    records = dedup_records(raw)
    for rec in records:
        track = _track_by_key(bundle, rec)
        if track is None:
            rec["forecast"] = None
            rec["forecast_null_reason"] = "no_track"
            _copy_outline(rec, None, forecast_mod.build_outline(rec, bundle))
            _copy_motion(rec, None, forecast_mod.build_motion(rec, bundle))
            continue
        # 2026-11-11: il forecast viene emesso SOLO su moto affidabile
        # (fit usato + velocity pubblicata + motion_quality "reliable").
        # Il motivo del null viaggia nel record (`forecast_null_reason`).
        block, reason = forecast_mod.build_forecast_with_reason(
            {**rec, "track": track}, bundle)
        rec["forecast"] = block
        rec["forecast_null_reason"] = None if block is not None else reason
        # Il contorno e' un dato della STRUTTURA, non del solo forecast:
        # viene spostato sul record (una sola copia nel JSON). Se il forecast
        # e' null (moto non affidabile) il contorno viene risolto lo stesso.
        meta = (None if block is not None
                else forecast_mod.build_outline({**rec, "track": track},
                                                bundle))
        _copy_outline(rec, block, meta)
        motion_meta = (None if block is not None
                       else forecast_mod.build_motion({**rec, "track": track},
                                                      bundle))
        _copy_motion(rec, block, motion_meta)
    for rec in records:
        _align_cell_count(rec)
    bundle.convective_structures = records
    bundle.structure_tracks_evaluated = len(_evaluated_tracks(bundle))
    return records


def _track_by_key(bundle, record):
    """Track usata per il forecast (identita' del record, non un'altra)."""
    track_type = record.get("track_type")
    pool = (getattr(bundle, "storm_tracks", None) if track_type == "storm_object"
            else getattr(bundle, "tracks", None)) or []
    for trk in pool:
        if int(getattr(trk, "track_id", -1)) == int(record.get("track_id", -2)):
            return trk
    return None


# Alias storici: mantenuti per i chiamanti esistenti (stessa funzione).
supercell_signature_index = structural_organization_index
