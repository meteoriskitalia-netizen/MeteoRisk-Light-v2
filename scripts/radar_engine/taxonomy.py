#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TASSONOMIA MULTI-ASSE AGGIUNTIVA per convective_structures.json.

Schema pubblicato: ``meteorisk.taxonomy/1``. Modulo PURO (nessuna rete, nessuna
I/O): legge SOLO descrittori radar osservati (VMI DPC 1 km/5 min, CAPPI DPC,
outline della maschera di cella) e produce campi NUOVI. Nessun campo esistente
viene modificato, nessuna classe viene mai promossa a "confirmed".

REGOLE SCIENTIFICHE (vincolo del capitolato):
  * SOLO campi radar OSSERVATI entrano nelle regole. Il contesto NWP
    (``nwp_environment_context``, ``env``, ``bunkers``, ``nwp_motion``, ...)
    resta separato e NON puo' aumentare la confidenza: è dichiarato
    ``nwp_influence: "none"`` in ogni campo.
  * Nessun campo ``probability``: ``rule_support`` (0-1) e' SUPPORTO DI REGOLE
    dichiarato (quanti gate sono soddisfatti), NON una probabilita' calibrata.
  * Ogni valore ha ``value`` / ``null_reason`` / ``source`` / ``reference`` /
    ``rule_support`` / ``confidence``. Un dato assente produce SEMPRE
    ``value=None`` con motivo esplicito (mai un valore inventato).
  * La confidenza della tassonomia e' SEPARATA dalla confidenza del tracking
    (``confidence``/``confidence_detail`` del record) ed e' al massimo
    ``medium``: non e' mai calcolata da SOI/SOI-v2/NWP.
  * Isteresi: una classe cambia solo se lo stesso gate e' soddisfatto per
    >=2 frame consecutivi; se l'ultimo dato non e' valido la classe TORNA a
    ``unknown`` (nessuna classe conservata oltre l'ultimo dato valido).
    ``valid_time`` e ``hysteresis_frames`` sono sempre dichiarati.

Le soglie 75/100 km, ratio 3 e persistenza 3 frame sono SCELTA INGEGNERISTICA
NON validata su casi italiani (dichiarato in REFERENCE e nei singoli campi).
"""
from __future__ import annotations

import math

TAXONOMY_VERSION = "1.0.0"
SCHEMA = "meteorisk.taxonomy/1"
SOURCE = "radar_engine.taxonomy (VMI/CAPPI DPC osservati; nessun NWP)"
UNKNOWN = "unknown"
CANDIDATE = "candidate"

ECHO_REGIMES = ("convective_like", "stratiform_like", "mixed", "no_echo",
                "unknown")
# 1.3.1.12 — etichetta sintetica per il pannello (campo `system_type`).
SYSTEM_TYPES = (
    "isolated_cell", "multicell_cluster", "linear_system_candidate",
    "mcs_candidate", "areal_nonlinear_system", "embedded_convection",
    "stratiform_shield", "unknown",
)
SYSTEM_TYPE_LABELS = {
    "isolated_cell": "Cella isolata",
    "multicell_cluster": "Sistema multicella",
    "linear_system_candidate": "Linea convettiva (candidato)",
    "mcs_candidate": "MCS (candidato)",
    "areal_nonlinear_system": "Sistema areale non lineare",
    "embedded_convection": "Convezione incorporata",
    "stratiform_shield": "Scudo stratiforme",
    "unknown": "Non determinato",
}
ORGANIZATION_MODES = (
    "isolated_cell_candidate", "cell_cluster", "broken_line",
    "linear_system_candidate", "embedded_convection",
    "areal_nonlinear_system", "unclassified",
)
SYSTEM_SCALES = ("cell_candidate", "cluster_candidate", "mcs_candidate",
                 "unknown")
MORPHOLOGY_TAG_NAMES = (
    "bow_echo_candidate", "radar_v_shape", "v_notch_reflectivity",
    "enhanced_V_IR", "split_candidate", "merge_candidate",
)
EVOLUTION_TAG_NAMES = ("intensification_candidate", "dissipation_candidate",
                       "steady_candidate")

# Campi che il modulo NON legge MAI (NWP / contesto). Servono solo a dichiarare
# esplicitamente il confine e a renderlo verificabile nei test.
NWP_FIELDS_IGNORED = (
    "nwp_environment_context", "nwp_motion", "nwp_motion_detail",
    "motion_blend", "motion_weights", "ensemble", "env", "env_scp",
    "bunkers", "severe_stack.hail_risk.environment",
)

RULE_SUPPORT_BASIS = (
    "gate radar soddisfatti / gate radar valutabili: SUPPORTO DI REGOLE, "
    "NON una probabilita' calibrata")
CONFIDENCE_BASIS = (
    "completezza dei SOLI descrittori radar osservati + numero di frame con "
    "gate valido; max medium; indipendente da SOI/SOI-v2/tracking/NWP")

DEFAULT_THRESHOLDS = {
    # Gate minimo convettivo: Gallus et al. 2008 (max >=30 dBZ, eco >10 dBZ
    # su area >6x6 km) e pysteps T-DaTing (minmax=41, minsize=50 px a 1 km).
    # Soglia candidata 35 dBZ / 50 km2; 41 dBZ e' la soglia di CONFERMA e NON
    # viene applicata da questo modulo.
    "convective_max_dbz": 35.0,
    "convective_min_area_km2": 50.0,
    "convective_confirm_dbz": 41.0,
    "stratiform_min_dbz": 20.0,
    "stratiform_max_dbz": 35.0,
    "no_echo_max_dbz": 10.0,
    "mixed_mean_ceiling_dbz": 35.0,
    # SCELTA INGEGNERISTICA non validata su casi italiani.
    "linear_min_length_km": 75.0,
    "mcs_min_length_km": 100.0,
    "min_aspect_ratio": 3.0,
    "min_persistence_frames": 3,
    "cell_max_area_km2": 500.0,
    "isolated_aspect_ceiling": 2.0,
    "isolated_max_duration_min": 60.0,
    "cluster_min_cell_count": 2,
    "cluster_min_area_km2": 150.0,
    "areal_min_area_km2": 1000.0,
    # 1.3.1.12 — regole del `system_type` sintetico (report audit §4.2).
    "linear_min_cell_count": 3,
    "mcs_min_area_km2": 1000.0,
    "mcs_full_min_area_km2": 5000.0,
    "mcs_min_cell_count": 4,
    "mcs_min_duration_min": 60.0,
    "mcs_min_echo_top_m": 6000.0,
    "embedded_min_area_km2": 150.0,
    "bow_min_core_dbz": 40.0,
    "bow_score_gate": 0.6,
    "bow_min_frames": 2,
    "notch_min_depth_km": 5.0,
    "vs_shape_min_upstream_frames": 3,
    "vs_shape_min_frames": 2,
    "vs_shape_min_echo_6km_dbz": 35.0,
    "lineage_min_frames": 2,
    "intensify_delta_dbz": 2.0,
    "intensify_growth_pct": 15.0,
    "dissipate_delta_dbz": -3.0,
    "dissipate_growth_pct": -40.0,
    "evolution_min_frames": 2,
    "hysteresis_consecutive_frames": 2,
}

REFERENCE = {
    "convective": (
        "Gallus, Snook & Johnson 2008, WAF 23(1) 101-113, DOI "
        "10.1175/2007WAF2006120.1 (gate evento: durata>=1 h, eco max>=30 dBZ, "
        "eco >10 dBZ su area >6x6 km); pysteps T-DaTing (BSD-3), soglie "
        "tarate per 1 km/5 min: minmax=41 dBZ, minsize=50 px=50 km2, "
        "mintrack=3 passi. Soglia candidata 35 dBZ/50 km2: SCELTA "
        "INGEGNERISTICA conservativa; 41 dBZ resta gate di CONFERMA non "
        "applicato qui."),
    "stratiform": (
        "Rigo & Llasat 2004, NHESS 4 59-68 (pixel convettivo Z>43 dBZ; area "
        "convettiva <30% = stratiforme); soglia 20 dBZ = detect.dbz_threshold "
        "del motore. SCELTA INGEGNERISTICA per il gate candidato."),
    "mixed": (
        "Parker & Johnson, MWR 128(10) 3413-3436 (TS/LS/PS: stratiforme "
        "rispetto alla linea). SCELTA INGEGNERISTICA: core >=35 dBZ con media "
        "sotto soglia nella stessa struttura; la posizione storm-relative "
        "NON e' disponibile sulla VMI 2D."),
    "linear_system": (
        "Gallus et al. 2008 WAF 23(1): linea >=75 km, rapporto lunghezza/"
        "larghezza >=3, persistenza >=2 h; Ashley, Haberlie & Strohm 2019 "
        "WAF 34(6) 1605-1631: QLCS definita da segmentazione+ML+tracking, "
        "non da soglia fissa; BAMS 105(8) E1619-E1643: asse >=100 km, "
        "durata >=3 h, riflettivita' >=40 dBZ. SCELTA INGEGNERISTICA: qui "
        "75 km / ratio 3 / 3 frame (15 min). NON validata su casi italiani; "
        "nessuna classe e' confermata."),
    "mcs": (
        "BAMS 105(8) E1619-E1643 (asse >=100 km, >=3 h) e Parker & Johnson "
        "MWR 128(10) (>=100 km, >=3 h). SCELTA INGEGNERISTICA: 100 km / "
        "ratio 3 / 3 frame. NON validata su casi italiani."),
    "scale": (
        "pysteps T-DaTing: minsize=50 px (=50 km2 a 1 km), mintrack=3 passi "
        "(=15 min). SCELTA INGEGNERISTICA per 500 km2 (cluster) e 1000 km2 "
        "(sistema areale non lineare); nessuna calibrazione locale."),
    "bow_echo_candidate": (
        "Pacey, Schultz & Garcia-Carreras 2021 WAF 36(1) 237-252: solo ~10% "
        "dei venti Estremi e' bow echo, non attendere il bow per allertare. "
        "SCELTA INGEGNERISTICA: bordo di avanguardia convesso misurato su "
        ">=2 frame consecutivi con core >=40 dBZ. SOLO geometria 2D: NON "
        "inferisce raffiche, danno, derecho o mesovortici (servono centraline/"
        "METAR per il vento e Doppler per i mesovortici)."),
    "radar_v_shape": (
        "HESS 26 627-646 2022 (HyMeX SOP1 Italia): V-shaped MCS a rigenerazione "
        "retrograda, vertice quasi stazionario, nuovi core a monte vecchi "
        "advetti a valle, impatto 10-100 km2 in 1-3 h; Khodayar et al. 2021 "
        "ACP 21 17051 e' CONTESTO, non soglia. SCELTA INGEGNERISTICA: "
        "rigenerazione a monte su >=3 frame con vertice su >=2 frame e eco "
        "confermata a 6 km dai CAPPI. NON implica alluvione ne' intensita' "
        "di pioggia senza centraline."),
    "v_notch_reflectivity": (
        "SCELTA INGEGNERISTICA: intaglio/incavo locale sul fianco posteriore "
        "del core, misurato su UN singolo frame VMI 1 km/5 min. Solo "
        "geometria 2D: NON e' back-building, NON e' grandine, NON e' vento "
        "e NON e' enhanced-V."),
    "enhanced_V_IR": (
        "Homeyer 2014, JAS 71(1) 332-348: firma termica a V sopra l'incudine; "
        "studio di MECCANISMO (cirri sopra-anvil), nessuna soglia IR "
        "numerica verificata; per soglie: Brunner et al. 2007 WAF 22:853. "
        "NON calcolabile da VMI/CAPPI: richiede immagine IR valida. Oggi "
        "assente -> null con null_reason. NON e' radar_v_shape."),
    "evolution": (
        "SCELTA INGEGNERISTICA: intensificazione/dissipazione da delta dBZ e "
        "variazione di area su >=2 frame consecutivi; NON tarato, NON una "
        "probabilita'. split/merge richiedono eventi di lineage espliciti "
        "su >=2 frame (pysteps split_frac=merge_frac=0.1 come riferimento)."),
    "hysteresis": (
        "SCELTA INGEGNERISTICA: cambiamento di classe solo dopo 2 frame "
        "consecutivi con lo stesso gate; un datum invalido azzera lo stato "
        "(nessuna classe conservata oltre l'ultimo dato valido)."),
    "system_type": (
        "SCELTA INGEGNERISTICA (report work_tracking/"
        "AUDIT_TRACKING_RADAR_2026-12-17.md §4.2; nessuna validazione "
        "locale su etichette italiane): tipo sintetico a una etichetta per "
        "il pannello, derivato SOLO da descrittori radar osservati (echo "
        "regime, area, celle/core, geometria PCA dell'outline, durata, echo "
        "top CAPPI). Ordine: MCS (area>=5000 km2, >=4 celle, durata>=60 "
        "min, echo top>=6000 m; oppure asse>=100 km, ratio>=3, area>=1000) "
        "-> linea (lunghezza>=75 km, ratio>=3, >=3 celle, >=3 frame) -> "
        "sistema areale non lineare (area>=1000 km2, ratio<3, >=3 frame) -> "
        "cluster multicella (>=2 celle, area>=150 km2) -> cella isolata "
        "(<=1 cella, area<=500 km2, ratio<2, durata<=60 min) -> convezione "
        "incorporata (max>=35 dBZ, mean<35, area>=150 km2) -> scudo "
        "stratiforme (20<=max<35 dBZ, area>=50 km2). Riferimenti: Gallus et "
        "al. 2008 WAF 23:101-113; Rigo & Llasat 2004 NHESS 4:59-68; Parker "
        "& Johnson 2000 MWR 128:3413-3436; Ashley et al. 2019 WAF "
        "34:1605-1631; BAMS 105(8) E1619-E1643; Witt et al. 1998 WAF "
        "13:286-303. Il contesto NWP resta fuori (nwp_influence=none); "
        "nessuna probabilita' calibrata; status sempre candidate. Per "
        "track_type='cell' le celle usate dalle regole sono "
        "cell_count_effective=max(cell_count, outline_core_count) (nuclei "
        ">=35 dBZ dell'outline)."),
}

# 1.3.1.17 — `system_type` a livello di TRACK (tracks.json / storm_tracks.json).
# Stesso ordine e stesse soglie di REFERENCE["system_type"], applicati ai
# descrittori del track. Limiti dichiarati nel basis e nell'evidence.
TRACK_SYSTEM_TYPE_LIMITS = (
    "track-level: elongazione proxy da eccentricita' (non PCA outline), "
    "echo_top assente, celle da join strutture per i track cella (0 se "
    "nessuna struttura) o max_cell_count per gli storm track; soglie SCELTA "
    "INGEGNERISTICA non validate su casi italiani"
)

LOGICAL_VARIABLES = (
    "echo_regime", "organization_mode", "system_scale", "morphology_tags",
    "evolution_stage", "enhanced_V_IR",
)


def _finite(value):
    """float finito o None (nessun NaN/Inf nei payload JSON)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _dbz(value):
    """dBZ finito o None: esclude le sentinelle nodata -9999/-9998."""
    f = _finite(value)
    if f is None or f in (-9999.0, -9998.0) or f < -40.0:
        return None
    return f


def _get(mapping, *path, default=None):
    cur = mapping
    for key in path:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    return default if cur is None else cur


def thresholds_from_config(cfg=None):
    """Default + override da config['taxonomy'] (solo valori finiti >=0)."""
    out = dict(DEFAULT_THRESHOLDS)
    if isinstance(cfg, dict):
        for key in out:
            if key in cfg:
                v = _finite(cfg[key])
                if v is not None and v >= 0:
                    out[key] = v
    return out


def field(value, *, null_reason=None, rule_support=0.0, confidence="low",
          reference=None, **extra):
    """Campo con value/null_reason/source/reference/rule_support/confidence.

    Un ``None`` senza motivo solleva ValueError (nessun buco silenzioso).
    ``rule_support`` e' supporto di regole in [0,1], NON probabilita'.
    La confidenza e' al massimo ``medium`` e NON dipende dal NWP.
    """
    support = _finite(rule_support)
    support = 0.0 if support is None else max(0.0, min(1.0, support))
    if value is None and not null_reason:
        raise ValueError("taxonomy_field_null_without_reason")
    if confidence not in ("low", "medium"):
        raise ValueError("taxonomy_confidence_out_of_range")
    out = {
        "value": value,
        "null_reason": null_reason,
        "source": SOURCE,
        "reference": reference,
        "rule_support": round(support, 3),
        "rule_support_basis": RULE_SUPPORT_BASIS,
        "confidence": confidence,
        "confidence_basis": CONFIDENCE_BASIS,
        "status": (CANDIDATE if value not in (None, UNKNOWN, [], ())
                   else UNKNOWN),
        "nwp_influence": "none",
    }
    out.update(extra)
    return out


def _support(passed, total):
    n = int(total)
    return round(min(1.0, max(0.0, int(passed) / n)) if n else 0.0, 3)


def _largest_ring(geom):
    """Anello esterno del poligono piu' grande (Polygon o MultiPolygon).

    L'outline pubblicato dal motore 1.3.0.87 e' un MultiPolygon (tutti i
    nuclei >=35 dBZ): usare coordinates[0] come anello leggeva una lista di
    anelli e restituiva {} (nessuna geometria). Nessun dato inventato: None
    se il poligono manca o non e' valido.
    """
    if not isinstance(geom, dict):
        return None
    polys = []
    if geom.get("type") == "Polygon":
        polys = [geom.get("coordinates") or []]
    elif geom.get("type") == "MultiPolygon":
        polys = list(geom.get("coordinates") or [])
    else:
        return None
    best = None
    best_area = -1.0
    for poly in polys:
        if not isinstance(poly, (list, tuple)) or not poly:
            continue
        ring = poly[0] if isinstance(poly[0], (list, tuple)) else None
        if not isinstance(ring, list) or len(ring) < 4:
            continue
        try:
            area = 0.0
            for (x0, y0), (x1, y1) in zip(ring, list(ring[1:]) + [ring[0]]):
                area += float(x0) * float(y1) - float(x1) * float(y0)
            area = abs(area) * 0.5
        except (TypeError, ValueError):
            continue
        if area > best_area:
            best_area = area
            best = ring
    return best


def _ring_geometry(pts, source="outline (maschera cella VMI, PCA 2D)"):
    """Length/width/aspect (km) da una lista di punti [lon,lat] (PCA 2x2)."""
    if not isinstance(pts, (list, tuple)) or len(pts) < 4:
        return {}
    clean = []
    for p in pts:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            return {}
        try:
            clean.append((float(p[0]), float(p[1])))
        except (TypeError, ValueError):
            return {}
    n = len(clean)
    if n < 4:
        return {}
    lat0 = sum(p[1] for p in clean) / n
    kx = 111.32 * max(math.cos(math.radians(lat0)), 0.01)
    ky = 110.57
    xy = [(lon * kx, lat * ky) for lon, lat in clean]
    cx = sum(x for x, _ in xy) / n
    cy = sum(y for _, y in xy) / n
    sxx = sum((x - cx) ** 2 for x, _ in xy) / n
    syy = sum((y - cy) ** 2 for _, y in xy) / n
    sxy = sum((x - cx) * (y - cy) for x, y in xy) / n
    if sxx + syy <= 0:
        return {}
    theta = 0.5 * math.atan2(2.0 * sxy, sxx - syy)
    ux, uy = math.cos(theta), math.sin(theta)
    pu = [x * ux + y * uy for x, y in xy]
    pv = [-x * uy + y * ux for x, y in xy]
    length = max(pu) - min(pu)
    width = max(max(pv) - min(pv), 0.001)
    return {"length_km": round(length, 2), "width_km": round(width, 2),
            "aspect_ratio": round(length / width, 3), "source": source}


def _geometry(record):
    """Length/aspect della componente convettiva dall'outline VMI (km).

    Proiezione locale lon/lat -> km e PCA 2x2 del poligono. Nessun dato
    inventato: senza outline valido restituisce {} e i gate che richiedono
    geometria restano null.
    """
    outline = record.get("outline") if isinstance(record, dict) else None
    if not isinstance(outline, dict):
        return {}
    ring = _largest_ring(outline)
    if not isinstance(ring, list) or len(ring) < 4:
        return {}
    return _ring_geometry(ring)


def _bow_metric(record, geometry):
    """Convessita' del bordo di avanguardia (0-1) o None se non misurabile.

    SCELTA INGEGNERISTICA: bordo suddiviso in 5 bande cross-track; il scoring
    confronta l'avanzamento della banda centrale con le due esterne. E' una
    misura su UN frame: l'isteresi a 2 frame e' gestita dai tag.
    """
    direction = _finite(_get(record, "motion", "direction_toward_deg"))
    outline = record.get("outline") if isinstance(record, dict) else None
    if direction is None or not isinstance(outline, dict):
        return None
    if not geometry:
        return None
    ring = _largest_ring(outline)
    if not isinstance(ring, list) or len(ring) < 4:
        return None
    pts = []
    for p in ring:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            return None
        try:
            pts.append((float(p[0]), float(p[1])))
        except (TypeError, ValueError):
            return None
    lat0 = sum(p[1] for p in pts) / len(pts)
    kx = 111.32 * max(math.cos(math.radians(lat0)), 0.01)
    xy = [(lon * kx, lat * 110.57) for lon, lat in pts]
    th = math.radians(direction)
    along = [x * math.cos(th) + y * math.sin(th) for x, y in xy]
    cross = [-x * math.sin(th) + y * math.cos(th) for x, y in xy]
    lo, hi = min(cross), max(cross)
    if hi - lo <= 0:
        return None
    bins = [[] for _ in range(5)]
    for c, a in zip(cross, along):
        idx = min(4, int(5.0 * (c - lo) / (hi - lo)))
        bins[idx].append(a)
    front = [max(b) for b in bins if b]
    if len(front) < 5:
        return None
    bulge = front[2] - (front[0] + front[4]) / 2.0
    if bulge <= 0:
        return 0.0
    return round(min(1.0, bulge / 10.0), 3)


def observation_from_record(record):
    """Osservazione radar-observed di un record (NON legge alcun campo NWP)."""
    rec = record if isinstance(record, dict) else {}
    geom = _geometry(rec)
    area = _finite(rec.get("area_km2"))
    if area is None:
        area = _finite(rec.get("outline_area_km2"))
    n_points = _finite(rec.get("n_points"))
    if n_points is None:
        n_points = _finite(rec.get("track_points"))
    obs = {
        "valid_time": (rec.get("last_seen") or rec.get("time_window")
                       or rec.get("generated_at")),
        "max_dbz": _dbz(_get(rec, "intensity", "max_dbz")),
        "mean_dbz": _dbz(_get(rec, "intensity", "mean_dbz")),
        "delta_dbz": _finite(_get(rec, "intensity", "delta_dbz")),
        "area_km2": area,
        "area_growth_pct": _finite(_get(rec, "motion", "area_growth_pct")),
        "persistence_frames": int(n_points or 0),
        "cell_count": _finite(rec.get("cell_count")),
        "length_km": geom.get("length_km"),
        "width_km": geom.get("width_km"),
        "aspect_ratio": geom.get("aspect_ratio"),
        "bow_score": _bow_metric(rec, geom),
        # I seguenti sono disponibili SOLO come evidenza esplicita multi-frame
        # passata dal chiamante: mai inferiti da un singolo record.
        "notch_depth_km": None,
        "upstream_regeneration_frames": None,
        "vs_anchor_frames": None,
        "echo_6km_dbz": None,
        "ir_image_valid": False,
        "enhanced_v_signature": None,
        "lineage_events": None,
    }
    obs["valid"] = obs["max_dbz"] is not None or obs["area_km2"] is not None
    return obs


def _observation_from_evidence(base, evidence):
    """Unisce un'osservazione esplicita ai descrittori radar del record."""
    out = dict(base)
    if isinstance(evidence, dict):
        for key, value in evidence.items():
            if key in out:
                out[key] = value
    for k in ("max_dbz", "mean_dbz", "delta_dbz", "area_km2",
              "area_growth_pct", "cell_count", "length_km", "width_km",
              "aspect_ratio", "bow_score", "notch_depth_km",
              "upstream_regeneration_frames", "vs_anchor_frames",
              "echo_6km_dbz"):
        out[k] = _finite(out.get(k))
    out["max_dbz"] = _dbz(out["max_dbz"])
    out["mean_dbz"] = _dbz(out["mean_dbz"])
    out["echo_6km_dbz"] = _dbz(out["echo_6km_dbz"])
    out["valid"] = out["max_dbz"] is not None or out["area_km2"] is not None
    return out


def raw_echo_regime(obs, th=None):
    """Regime eco candidato da UNA osservazione (nessuna conferma)."""
    t = th or DEFAULT_THRESHOLDS
    if not obs.get("valid"):
        return None, "no_valid_radar_datum", 0
    mx = obs.get("max_dbz")
    mean = obs.get("mean_dbz")
    area = obs.get("area_km2")
    if mx is None:
        return None, "max_dbz_missing", 0
    if mx < t["no_echo_max_dbz"]:
        return "no_echo", None, 2
    if mx >= t["convective_max_dbz"]:
        if area is None:
            return None, "area_missing_for_convective_gate", 1
        if area < t["convective_min_area_km2"]:
            return None, "convective_area_below_gate", 1
        if (mean is not None
                and mean < t["mixed_mean_ceiling_dbz"]):
            return "mixed", None, 3
        return "convective_like", None, 2
    if t["stratiform_min_dbz"] <= mx < t["stratiform_max_dbz"]:
        if area is None or area < t["convective_min_area_km2"]:
            return None, "stratiform_area_below_gate", 1
        return "stratiform_like", None, 2
    return None, "echo_regime_gate_not_satisfied", 0


def raw_organization_mode(obs, th=None):
    """Modalita' organizzativa candidata da UNA osservazione."""
    t = th or DEFAULT_THRESHOLDS
    if not obs.get("valid"):
        return None, "no_valid_radar_datum", 0
    length = obs.get("length_km")
    aspect = obs.get("aspect_ratio")
    area = obs.get("area_km2")
    cells = obs.get("cell_count")
    frames = int(obs.get("persistence_frames") or 0)
    if (length is not None and aspect is not None
            and length >= t["linear_min_length_km"]
            and aspect >= t["min_aspect_ratio"]
            and frames >= t["min_persistence_frames"]):
        return "linear_system_candidate", None, 5
    if (area is not None and aspect is not None
            and area >= t["areal_min_area_km2"]
            and aspect < t["min_aspect_ratio"]
            and frames >= t["min_persistence_frames"]):
        return "areal_nonlinear_system", None, 4
    if (aspect is not None and aspect >= t["min_aspect_ratio"]
            and frames >= t["min_persistence_frames"]):
        # Allineata ma senza evidenza esplicita di separazione fra segmenti:
        # NON viene etichettata "broken_line" (gate dedicato nei tag).
        return "unclassified", "linear_shape_without_component_gap_evidence", 1
    mx, mean = obs.get("max_dbz"), obs.get("mean_dbz")
    if (mx is not None and mean is not None
            and mx >= t["convective_max_dbz"]
            and t["stratiform_min_dbz"] <= mean < t["stratiform_max_dbz"]):
        # Prima dell'isolata: un core convettivo dentro eco stratiforme e'
        # una condizione piu' specifica di "cella compatta".
        return "embedded_convection", None, 2
    if cells is not None and cells >= t["cluster_min_cell_count"]:
        return "cell_cluster", None, 3
    if (cells is not None and cells <= 1 and area is not None
            and area <= t["cell_max_area_km2"]
            and (aspect is None or aspect < t["isolated_aspect_ceiling"])):
        return "isolated_cell_candidate", None, 3
    return "unclassified", "organization_gate_not_satisfied", 0


def raw_system_scale(obs, th=None):
    """Scala di sistema candidata da UNA osservazione."""
    t = th or DEFAULT_THRESHOLDS
    if not obs.get("valid"):
        return None, "no_valid_radar_datum", 0
    length = obs.get("length_km")
    aspect = obs.get("aspect_ratio")
    area = obs.get("area_km2")
    cells = obs.get("cell_count")
    frames = int(obs.get("persistence_frames") or 0)
    if (length is not None and aspect is not None
            and length >= t["mcs_min_length_km"]
            and aspect >= t["min_aspect_ratio"]
            and frames >= t["min_persistence_frames"]):
        return "mcs_candidate", None, 5
    if (area is not None and area >= t["convective_min_area_km2"] * 10
            and cells is not None and cells >= t["cluster_min_cell_count"]
            and frames >= t["min_persistence_frames"]):
        return "cluster_candidate", None, 4
    if (area is not None and t["convective_min_area_km2"] <= area
            <= t["cell_max_area_km2"]
            and frames >= t["min_persistence_frames"]):
        return "cell_candidate", None, 3
    return None, "scale_gate_not_satisfied", 0


class Hysteresis:
    """Isteresi per-entita': 2 frame consecutivi per cambiare classe.

    Uno stato con dato non valido (o gate non soddisfatto) azzera la classe:
    l'isteresi NON conserva una classe oltre l'ultimo dato radar valido.
    """

    def __init__(self, consecutive=2):
        self.consecutive = max(2, int(consecutive))
        self._state = {}

    def update(self, key, raw_value, valid_time, datum_valid=False):
        st = self._state.get(key)
        if raw_value is None:
            # Dato radar invalido e gate non soddisfatto sono motivi DIVERSI,
            # ma in entrambi i casi la classe NON viene conservata.
            reason = ("no_valid_datum_after_last_observation" if not datum_valid
                      else "gate_not_satisfied_on_last_frame")
            self._state[key] = {"class": UNKNOWN, "run_length": 0,
                                "valid_frames": 0, "valid_time": valid_time}
            return (UNKNOWN, reason,
                    {"hysteresis_frames": 0, "valid_time": valid_time,
                     "datum_valid": bool(datum_valid)})
        if st is None:
            st = {"class": UNKNOWN, "run_length": 0, "valid_frames": 0,
                  "valid_time": valid_time}
        if raw_value == st["class"]:
            st["run_length"] += 1
        else:
            st["class"] = raw_value
            st["run_length"] = 1
        st["valid_frames"] += 1
        st["valid_time"] = valid_time
        self._state[key] = st
        if st["run_length"] >= self.consecutive:
            return (st["class"], None,
                    {"hysteresis_frames": st["run_length"],
                     "valid_frames": st["valid_frames"],
                     "valid_time": valid_time, "datum_valid": True})
        return (UNKNOWN, "hysteresis_requires_2_consecutive_frames",
                {"hysteresis_frames": st["run_length"],
                 "valid_frames": st["valid_frames"],
                 "valid_time": valid_time, "datum_valid": True})


def _axis_field(raw_fn, observations, key, th, reference, total_gates):
    """Valuta un asse su tutta la sequenza e applica l'isteresi."""
    hyst = Hysteresis(th["hysteresis_consecutive_frames"])
    last = None
    last_null = None
    last_detail = {}
    raw_counts = {}
    for obs in observations:
        raw, why, passed = raw_fn(obs, th)
        last, last_null, last_detail = hyst.update(
            key, raw, obs.get("valid_time"),
            datum_valid=bool(obs.get("valid")))
        if raw is not None:
            raw_counts[raw] = raw_counts.get(raw, 0) + 1
    null_reason = last_null
    if null_reason is None and not observations:
        null_reason = "no_observation"
    support = _support(total_gates if last not in (None, UNKNOWN) else 0,
                       total_gates)
    confidence = "medium" if (last_detail.get("hysteresis_frames", 0) >= 2
                              and len(observations) >= 2
                              and observations[-1].get("max_dbz") is not None
                              and observations[-1].get("area_km2") is not None) else "low"
    f = field(last if last not in (None, UNKNOWN) else UNKNOWN,
              null_reason=null_reason, rule_support=support,
              confidence=confidence, reference=reference,
              raw_candidate_counts=raw_counts,
              valid_time=last_detail.get("valid_time"),
              hysteresis_frames=int(last_detail.get("hysteresis_frames") or 0),
              datum_valid=bool(last_detail.get("datum_valid")))
    return f


def _tag_entry(name, descriptor, obs, support, reference):
    return {
        "tag": name,
        "value": name,
        "status": CANDIDATE,
        "null_reason": None,
        "descriptor": descriptor,
        "valid_time": obs.get("valid_time"),
        "source": SOURCE,
        "reference": reference,
        "rule_support": round(max(0.0, min(1.0, support)), 3),
        "confidence": "low",
        "nwp_influence": "none",
    }


def evaluate_tags(observations, th=None, config=None):
    """Tag morfologici ed evolutivi candidati + motivi dei tag non emessi."""
    t = th or DEFAULT_THRESHOLDS
    last = observations[-1] if observations else {}
    tags, not_eval = [], []

    # bow echo: curvatura su >=2 frame + core >=40 dBZ; solo geometria.
    scores = [o.get("bow_score") for o in observations
              if o.get("bow_score") is not None]
    core = last.get("max_dbz")
    if (len(scores) >= t["bow_min_frames"]
            and all(s >= t["bow_score_gate"] for s in scores[-2:])
            and core is not None and core >= t["bow_min_core_dbz"]):
        tags.append(_tag_entry(
            "bow_echo_candidate",
            {"bow_score_last": scores[-1], "frames_measured": len(scores),
             "max_dbz": core,
             "note": "solo curvatura della VMI: nessuna inferenza su raffiche "
                     "o danno"}, last, _support(2, 2),
            REFERENCE["bow_echo_candidate"]))
    else:
        not_eval.append({"tag": "bow_echo_candidate",
                         "null_reason": "bow_curvature_lt_2_frames_or_no_core"})

    # v_notch: singolo frame, geometria locale; distinto da radar_v_shape.
    notch = _finite(last.get("notch_depth_km"))
    if notch is not None and notch >= t["notch_min_depth_km"]:
        tags.append(_tag_entry(
            "v_notch_reflectivity",
            {"notch_depth_km": notch, "frames": 1,
             "note": "solo incavo 2D su singolo frame; NON e' back-building "
                     "e NON e' enhanced-V"}, last, _support(1, 1),
            REFERENCE["v_notch_reflectivity"]))
    else:
        not_eval.append({"tag": "v_notch_reflectivity",
                         "null_reason": "v_notch_not_measured"})

    # radar_v_shape: rigenerazione retrograda su >=3 frame, vertice su >=2,
    # eco profonda confermata CAPPI a 6 km.
    ups = [o for o in observations
           if int(o.get("upstream_regeneration_frames") or 0)
           >= t["vs_shape_min_upstream_frames"]]
    anchors = [o for o in observations
               if int(o.get("vs_anchor_frames") or 0)
               >= t["vs_shape_min_frames"]]
    echo6 = last.get("echo_6km_dbz")
    if (len(ups) >= t["vs_shape_min_frames"] and anchors
            and echo6 is not None
            and echo6 >= t["vs_shape_min_echo_6km_dbz"]):
        tags.append(_tag_entry(
            "radar_v_shape",
            {"upstream_frames": len(ups), "anchor_frames": len(anchors),
             "echo_6km_dbz": echo6,
             "note": "rigenerazione a monte + CAPPI 6 km: NON implica "
                     "pioggia estrema senza centraline"}, last,
            _support(3, 3), REFERENCE["radar_v_shape"]))
    else:
        not_eval.append({
            "tag": "radar_v_shape",
            "null_reason": ("v_shape_requires_multiframe_upstream_regeneration_"
                            "and_6km_cappi_echo")})

    # enhanced_V_IR: SOLO con immagine IR valida (oggi assente).
    if last.get("ir_image_valid") is True and last.get("enhanced_v_signature") is True:
        tags.append(_tag_entry(
            "enhanced_V_IR",
            {"ir_image_valid": True, "signature": True,
             "note": "firma termica IR: campo SEPARATO da radar_v_shape"},
            last, _support(1, 1), REFERENCE["enhanced_V_IR"]))
    else:
        not_eval.append({"tag": "enhanced_V_IR",
                         "null_reason": "ir_image_not_available"})

    # split / merge: eventi di lineage espliciti su >=2 frame.
    for name, event in (("split_candidate", "split"), ("merge_candidate", "merge")):
        hits = [o for o in observations
                if event in (o.get("lineage_events") or [])]
        if len(hits) >= t["lineage_min_frames"]:
            tags.append(_tag_entry(
                name, {"lineage_event": event, "frames": len(hits)},
                last, _support(len(hits), t["lineage_min_frames"]),
                REFERENCE["evolution"]))
        else:
            not_eval.append({"tag": name,
                             "null_reason": event + "_events_lt_2_frames"})

    evo_tags, evo_not_eval = evaluate_evolution(observations, th)
    return tags, evo_tags, not_eval + evo_not_eval


def evaluate_evolution(observations, th=None):
    """Lista di tag di evoluzione candidati su >=2 frame consecutivi."""
    t = th or DEFAULT_THRESHOLDS
    obs = [o for o in observations
           if o.get("delta_dbz") is not None
           or o.get("area_growth_pct") is not None]
    if len(obs) < t["evolution_min_frames"]:
        return [], [{"tag": "evolution_stage",
                     "null_reason": "insufficient_consecutive_evolution_observations"}]
    out = []
    for name in EVOLUTION_TAG_NAMES:
        hits = []
        for o in obs:
            d = o.get("delta_dbz")
            g = o.get("area_growth_pct")
            if name == "intensification_candidate":
                ok = ((d is not None and d >= t["intensify_delta_dbz"])
                      or (g is not None and g >= t["intensify_growth_pct"]))
            elif name == "dissipation_candidate":
                ok = ((d is not None and d <= t["dissipate_delta_dbz"])
                      or (g is not None and g <= t["dissipate_growth_pct"]))
            else:
                ok = (d is not None and g is not None
                      and abs(d) < t["intensify_delta_dbz"]
                      and abs(g) < t["intensify_growth_pct"])
            if ok:
                hits.append(o)
        if len(hits) >= t["evolution_min_frames"]:
            out.append(_tag_entry(
                name, {"frames": len(hits),
                       "delta_dbz_last": obs[-1].get("delta_dbz"),
                       "area_growth_pct_last": obs[-1].get("area_growth_pct")},
                obs[-1], _support(len(hits), t["evolution_min_frames"]),
                REFERENCE["evolution"]))
    if not out:
        return [], [{"tag": "evolution_stage",
                     "null_reason": "evolution_gate_not_satisfied_on_2_frames"}]
    return out, []


# ---------------------------------------------------------------------------
# 1.3.1.12 — evidenze multi-frame dal bundle e tipo sintetico `system_type`
# ---------------------------------------------------------------------------
def _track_for_record(bundle, record):
    """Track (cella o storm object) del record, o None."""
    if not isinstance(record, dict):
        return None
    ttype = record.get("track_type")
    pool = (getattr(bundle, "storm_tracks", None)
            if ttype == "storm_object" else getattr(bundle, "tracks", None))
    tid = record.get("track_id")
    if tid is None:
        return None
    for trk in pool or []:
        try:
            if int(getattr(trk, "track_id", -1)) == int(tid):
                return trk
        except (TypeError, ValueError):
            continue
    return None


def _storm_obj_for_point(bundle, point):
    """StormObject del punto (stesso id, frame del punto), o None."""
    frames = getattr(bundle, "storm_objects_by_frame", None) or []
    sid = getattr(point, "storm_object_id", None)
    if sid is None:
        obj = getattr(point, "_obj", None)
        return obj if obj is not None else None
    idx = getattr(point, "frame_index", None)
    order = []
    if idx is not None and 0 <= int(idx) < len(frames):
        order.append(int(idx))
    order.extend(i for i in range(len(frames)) if i not in order)
    for i in order:
        for obj in frames[i] or []:
            if (str(getattr(obj, "storm_object_id", "")) == str(sid)
                    or str(getattr(obj, "track_id", "")) == str(sid)):
                return obj
    return None


def _point_geometry(bundle, record, point, is_last_observed):
    """Geometria (length/width/aspect) di UN frame del track.

    Per l'ultima osservazione usa l'outline pubblicato (PCA del poligono).
    Per gli altri frame: convex hull dello storm object (approssimazione) o
    eccentricita' del punto cella (ellisse equivalente). Nessun valore
    inventato: {} se non calcolabile.
    """
    if is_last_observed:
        geom = _geometry(record)
        if geom:
            return geom
    if (isinstance(record, dict)
            and record.get("track_type") == "storm_object"):
        obj = _storm_obj_for_point(bundle, point)
        hull = getattr(obj, "convex_hull_lonlat", None) if obj is not None else None
        if isinstance(hull, (list, tuple)) and len(hull) >= 3:
            ring = [list(p) for p in hull]
            ring.append(list(hull[0]))
            geom = _ring_geometry(
                ring, "storm_object.convex_hull_pca (evidenza frame)")
            if geom:
                return geom
        # storm object con 1 cella (o hull <3 punti): eccentricita' della
        # cella membro piu' grande (archiviata con il record).
        cells = list(getattr(obj, "cells", None) or []) if obj is not None else []
        cell = max(cells, key=lambda c: float(getattr(c, "area_km2", 0.0) or 0.0),
                   default=None)
        if cell is not None:
            ecc_c = _finite(getattr(cell, "eccentricity", None))
            area_c = _finite(getattr(cell, "area_km2", None))
            if (ecc_c is not None and 0.0 < ecc_c < 1.0
                    and area_c is not None and area_c > 0.0):
                aspect_c = 1.0 / math.sqrt(max(1.0 - ecc_c * ecc_c, 1e-9))
                width_c = math.sqrt(max(4.0 * area_c / (math.pi * aspect_c), 1e-6))
                return {"length_km": round(aspect_c * width_c, 2),
                        "width_km": round(width_c, 2),
                        "aspect_ratio": round(aspect_c, 3),
                        "source": ("storm_object.cell.eccentricity (ellisse "
                                   "equivalente, evidenza frame)")}
    ecc = _finite(getattr(point, "eccentricity", None))
    area = _finite(getattr(point, "area_km2", None))
    if ecc is not None and 0.0 < ecc < 1.0 and area is not None and area > 0.0:
        aspect = 1.0 / math.sqrt(max(1.0 - ecc * ecc, 1e-9))
        width = math.sqrt(max(4.0 * area / (math.pi * aspect), 1e-6))
        return {"length_km": round(aspect * width, 2),
                "width_km": round(width, 2),
                "aspect_ratio": round(aspect, 3),
                "source": ("track_point.eccentricity (ellisse equivalente, "
                           "evidenza frame)")}
    return {}


def build_frame_evidence(bundle, records):
    """Evidenze radar multi-frame per `taxonomy.attach` dai track del bundle.

    Usa SOLO punti OSSERVATI (observed=True, position_source != coasted);
    nessun punto stimato entra nelle regole. Per ogni struttura del record
    pubblica la sequenza delle osservazioni con area, dBZ, crescita,
    persistenza (numero di osservazioni cumulate), celle e geometria
    disponibile. Chiave = structure_id/system_key.
    """
    out = {}
    for rec in records or []:
        if not isinstance(rec, dict):
            continue
        key = rec.get("structure_id") or rec.get("system_key")
        if key is None:
            continue
        trk = _track_for_record(bundle, rec)
        if trk is None or not getattr(trk, "points", None):
            continue
        last_obs = rec.get("last_observed") or rec.get("last_seen")
        obs = []
        prev = None
        n_obs = 0
        for p in trk.points:
            if not getattr(p, "observed", True):
                continue
            if getattr(p, "position_source", None) == "coasted":
                continue
            try:
                if int(getattr(p, "frame_index", -1)) < 0:
                    continue
            except (TypeError, ValueError):
                continue
            ts = getattr(p, "timestamp_iso", None)
            area = _finite(getattr(p, "area_km2", None))
            mx = _dbz(getattr(p, "max_dbz", None))
            mean = _dbz(getattr(p, "mean_dbz", None))
            delta_dbz = None
            growth = None
            if prev is not None:
                pmx = _dbz(getattr(prev, "max_dbz", None))
                parea = _finite(getattr(prev, "area_km2", None))
                if mx is not None and pmx is not None:
                    delta_dbz = round(mx - pmx, 3)
                if area is not None and parea not in (None, 0.0):
                    growth = round(100.0 * (area - parea) / parea, 3)
            n_obs += 1
            geom = _point_geometry(bundle, rec, p, ts == last_obs)
            cells = _finite(getattr(p, "cell_count", None))
            if cells is None and rec.get("track_type") != "storm_object":
                cells = 1.0
            obs.append({
                "valid_time": ts,
                "max_dbz": mx,
                "mean_dbz": mean,
                "delta_dbz": delta_dbz,
                "area_km2": area,
                "area_growth_pct": growth,
                "persistence_frames": n_obs,
                "cell_count": cells,
                "length_km": geom.get("length_km"),
                "width_km": geom.get("width_km"),
                "aspect_ratio": geom.get("aspect_ratio"),
                "bow_score": None,
                "notch_depth_km": None,
                "upstream_regeneration_frames": None,
                "vs_anchor_frames": None,
                "echo_6km_dbz": None,
                "ir_image_valid": False,
                "enhanced_v_signature": None,
                "lineage_events": None,
                "valid": (mx is not None or area is not None),
            })
            prev = p
        if obs:
            out[key] = obs
    return out


def _system_type_field(value, *, basis, evidence, passed, total,
                       confidence="low"):
    """Campo `system_type` con lo stesso contratto dei campi taxonomy."""
    f = field(value, null_reason=None,
              rule_support=_support(passed, total),
              confidence=confidence, reference=REFERENCE["system_type"],
              schema="meteorisk.system_type/1",
              basis=basis, evidence=evidence,
              label=SYSTEM_TYPE_LABELS.get(value, value),
              confirmed=False)
    return f


def derive_system_type(record, taxonomy=None, observations=None, th=None, *,
                       geom_override=None, basis_note=None,
                       confidence_cap=None, evidence_extra=None):
    """Tipo di sistema sintetico a una etichetta per il pannello.

    Solo descrittori radar osservati; nessun NWP. Ogni ritorno e' un campo
    con value/basis/evidence/rule_support/confidence/null_reason/source/
    reference/nwp_influence. Ordine delle regole in REFERENCE["system_type"].

    1.3.1.17 — parametri opzionali per il livello TRACK (derive_track_system_type):
    ``geom_override`` sostituisce la geometria PCA dell'outline, ``basis_note``
    viene accodato al basis (limiti dichiarati), ``confidence_cap='low'``
    limita la confidenza e ``evidence_extra`` aggiunge chiavi all'evidence.
    Con i parametri assenti il comportamento e' identico a prima.
    """
    t = th or DEFAULT_THRESHOLDS
    rec = record if isinstance(record, dict) else {}
    obs_list = [o for o in (observations or []) if isinstance(o, dict)]
    base_obs = observation_from_record(rec)
    if geom_override is not None:
        geom = dict(geom_override) if isinstance(geom_override, dict) else {}
    else:
        geom = _geometry(rec)
        if not geom and obs_list:
            last = obs_list[-1]
            if last.get("length_km") is not None and last.get("aspect_ratio") is not None:
                geom = {"length_km": _finite(last.get("length_km")),
                        "width_km": _finite(last.get("width_km")),
                        "aspect_ratio": _finite(last.get("aspect_ratio")),
                        "source": "frame_evidence"}
    length = _finite(geom.get("length_km"))
    width = _finite(geom.get("width_km"))
    aspect = _finite(geom.get("aspect_ratio"))
    area = _finite(rec.get("area_km2"))
    if area is None:
        area = _finite(base_obs.get("area_km2"))
    max_dbz = _dbz(_get(rec, "intensity", "max_dbz"))
    mean_dbz = _dbz(_get(rec, "intensity", "mean_dbz"))
    if max_dbz is None:
        max_dbz = _dbz(base_obs.get("max_dbz"))
    if mean_dbz is None:
        mean_dbz = _dbz(base_obs.get("mean_dbz"))
    tcells = _finite(rec.get("cell_count_recorded"))
    if tcells is None:
        tcells = _finite(rec.get("cell_count"))
    if tcells is None:
        tcells = _finite(base_obs.get("cell_count"))
    core_count = _finite(rec.get("outline_core_count"))
    track_type = rec.get("track_type") or "cell"
    # Il layer cella ha SEMPRE cell_count=1 per costruzione (blob 20 dBZ):
    # per la geometria/regole si usano i nuclei >=35 dBZ dell'outline come
    # evidenza di celle multiple; il conteggio pubblicato resta quello del
    # record (non viene alterato).
    if track_type == "cell":
        cells_eff = max(tcells if tcells is not None else 0.0,
                        core_count if core_count is not None else 0.0)
    else:
        cells_eff = tcells
    duration = _finite(_get(rec, "motion", "duration_min"))
    obs_count = _finite(rec.get("observed_points"))
    if obs_count is None:
        obs_count = _finite(rec.get("n_points"))
    if obs_count is None and obs_list:
        obs_count = float(len(obs_list))
    frames = int(obs_count) if obs_count is not None else 0
    echo_top = _finite(_get(rec, "morphology_organization", "values",
                            "echo_top_m"))
    valid = (max_dbz is not None or area is not None)
    evidence = {
        "track_type": track_type,
        "area_km2": area,
        "max_dbz": max_dbz,
        "mean_dbz": mean_dbz,
        "length_km": length,
        "width_km": width,
        "aspect_ratio": aspect,
        "geometry_source": geom.get("source"),
        "cell_count_recorded": tcells,
        "outline_core_count": core_count,
        "cell_count_effective": cells_eff,
        "duration_min": duration,
        "persistence_frames": frames,
        "echo_top_m": echo_top,
        "observed_points": int(obs_count) if obs_count is not None else None,
        "echo_regime_raw": base_obs.get("max_dbz") is not None and (
            raw_echo_regime(base_obs, t)[0]),
    }
    if isinstance(evidence_extra, dict):
        evidence.update(evidence_extra)
    conf = "medium" if (frames >= 2 and max_dbz is not None
                        and area is not None and geom) else "low"
    if confidence_cap == "low":
        conf = "low"

    def _basis(text):
        return (text + " \u00b7 " + basis_note) if basis_note else text
    gates = {
        "valid": valid,
        "mcs_full": bool(track_type == "storm_object"
                         and area is not None
                         and area >= t["mcs_full_min_area_km2"]
                         and cells_eff is not None
                         and cells_eff >= t["mcs_min_cell_count"]
                         and duration is not None
                         and duration >= t["mcs_min_duration_min"]
                         and echo_top is not None
                         and echo_top >= t["mcs_min_echo_top_m"]),
        "mcs_linear": bool(track_type == "storm_object"
                           and length is not None and aspect is not None
                           and length >= t["mcs_min_length_km"]
                           and aspect >= t["min_aspect_ratio"]
                           and area is not None
                           and area >= t["mcs_min_area_km2"]
                           and cells_eff is not None
                           and cells_eff >= t["mcs_min_cell_count"]
                           and duration is not None
                           and duration >= t["mcs_min_duration_min"]
                           and echo_top is not None
                           and echo_top >= t["mcs_min_echo_top_m"]),
        "linear": bool(max_dbz is not None
                       and max_dbz >= t["convective_max_dbz"]
                       and length is not None and aspect is not None
                       and length >= t["linear_min_length_km"]
                       and aspect >= t["min_aspect_ratio"]
                       and cells_eff is not None
                       and cells_eff >= t["linear_min_cell_count"]
                       and frames >= t["min_persistence_frames"]),
        "areal": bool(max_dbz is not None
                      and max_dbz >= t["convective_max_dbz"]
                      and area is not None and area >= t["areal_min_area_km2"]
                      and (aspect is None or aspect < t["min_aspect_ratio"])
                      and frames >= t["min_persistence_frames"]),
        "cluster": bool(max_dbz is not None
                        and max_dbz >= t["convective_max_dbz"]
                        and cells_eff is not None
                        and cells_eff >= t["cluster_min_cell_count"]
                        and area is not None
                        and area >= t["cluster_min_area_km2"]),
        "isolated": bool(max_dbz is not None
                         and max_dbz >= t["convective_max_dbz"]
                         and cells_eff is not None
                         and cells_eff <= t["cluster_min_cell_count"] - 1
                         and area is not None
                         and area <= t["cell_max_area_km2"]
                         and (aspect is None
                              or aspect < t["isolated_aspect_ceiling"])),
        "embedded": bool(max_dbz is not None and max_dbz >= t["convective_max_dbz"]
                         and mean_dbz is not None
                         and t["stratiform_min_dbz"] <= mean_dbz
                         < t["mixed_mean_ceiling_dbz"]
                         and area is not None
                         and area >= t["embedded_min_area_km2"]),
        "stratiform": bool(max_dbz is not None
                           and t["stratiform_min_dbz"] <= max_dbz
                           < t["stratiform_max_dbz"]
                           and area is not None
                           and area >= t["convective_min_area_km2"]),
    }
    evidence["gates"] = gates
    if not valid:
        return field("unknown", null_reason="no_valid_radar_datum",
                     rule_support=0.0, confidence="low",
                     reference=REFERENCE["system_type"],
                     schema="meteorisk.system_type/1",
                     basis=_basis("nessun dato radar valido (max_dbz e area assenti)"),
                     evidence=evidence, label=SYSTEM_TYPE_LABELS["unknown"],
                     confirmed=False)
    if gates["mcs_full"]:
        return _system_type_field(
            "mcs_candidate",
            basis=_basis(("storm_object & area>=%.0f km2 & celle>=%d & "
                          "durata>=%.0f min & echo_top>=%.0f m")
                         % (t["mcs_full_min_area_km2"], t["mcs_min_cell_count"],
                            t["mcs_min_duration_min"], t["mcs_min_echo_top_m"])),
            evidence=evidence, passed=4, total=4, confidence=conf)
    if gates["mcs_linear"]:
        return _system_type_field(
            "mcs_candidate",
            basis=_basis(("storm_object & lunghezza>=%.0f km & ratio>=%.1f & "
                          "area>=%.0f km2 & celle>=%d & durata>=%.0f min & "
                          "echo_top>=%.0f m")
                         % (t["mcs_min_length_km"], t["min_aspect_ratio"],
                            t["mcs_min_area_km2"], t["mcs_min_cell_count"],
                            t["mcs_min_duration_min"], t["mcs_min_echo_top_m"])),
            evidence=evidence, passed=5, total=5, confidence=conf)
    if gates["linear"]:
        return _system_type_field(
            "linear_system_candidate",
            basis=_basis(("lunghezza>=%.0f km & ratio>=%.1f & celle>=%d & "
                          "frame>=%d") % (
                             t["linear_min_length_km"], t["min_aspect_ratio"],
                             t["linear_min_cell_count"], t["min_persistence_frames"])),
            evidence=evidence, passed=4, total=4, confidence=conf)
    if gates["areal"]:
        return _system_type_field(
            "areal_nonlinear_system",
            basis=_basis(("area>=%.0f km2 & ratio<%.1f (o geometria assente) & "
                          "frame>=%d") % (
                             t["areal_min_area_km2"], t["min_aspect_ratio"],
                             t["min_persistence_frames"])),
            evidence=evidence, passed=3, total=3, confidence=conf)
    if gates["isolated"]:
        return _system_type_field(
            "isolated_cell",
            basis=_basis(("celle<=1 & area<=%.0f km2 & ratio<%.1f") % (
                t["cell_max_area_km2"], t["isolated_aspect_ceiling"])),
            evidence=evidence, passed=3, total=3, confidence=conf)
    if gates["cluster"]:
        return _system_type_field(
            "multicell_cluster",
            basis=_basis(("celle>=%d & area>=%.0f km2") % (
                t["cluster_min_cell_count"], t["cluster_min_area_km2"])),
            evidence=evidence, passed=2, total=2, confidence=conf)
    if gates["embedded"]:
        return _system_type_field(
            "embedded_convection",
            basis=_basis(("max_dbz>=%.0f & %.0f<=mean<%.0f dBZ & area>=%.0f km2")
                         % (t["convective_max_dbz"], t["stratiform_min_dbz"],
                            t["mixed_mean_ceiling_dbz"], t["embedded_min_area_km2"])),
            evidence=evidence, passed=3, total=3, confidence=conf)
    if gates["stratiform"]:
        return _system_type_field(
            "stratiform_shield",
            basis=_basis(("%.0f<=max_dbz<%.0f & area>=%.0f km2")
                         % (t["stratiform_min_dbz"], t["stratiform_max_dbz"],
                            t["convective_min_area_km2"])),
            evidence=evidence, passed=2, total=2, confidence=conf)
    if max_dbz is not None and max_dbz < t["stratiform_min_dbz"]:
        return field("unknown", null_reason="no_echo_below_20dbz",
                     rule_support=0.0, confidence="low",
                     reference=REFERENCE["system_type"],
                     schema="meteorisk.system_type/1",
                     basis=_basis("max_dbz < 20 dBZ (nessun eco convettivo/stratiforme)"),
                     evidence=evidence, label=SYSTEM_TYPE_LABELS["unknown"],
                     confirmed=False)
    # Fallback dichiarato: dato valido ma fuori dai gate specifici.
    if cells_eff is not None and cells_eff >= t["cluster_min_cell_count"]:
        value, basis = "multicell_cluster", "fallback: celle>=2 senza gate superiori"
    elif area is not None and area >= t["areal_min_area_km2"]:
        value, basis = "areal_nonlinear_system", "fallback: area>=1000 km2"
    elif max_dbz is not None and max_dbz < t["convective_max_dbz"]:
        value, basis = "stratiform_shield", "fallback: max_dbz<35"
    else:
        value, basis = "isolated_cell", "fallback: nessun gate superiore"
    return _system_type_field(value, basis=_basis(basis), evidence=evidence,
                              passed=0, total=1, confidence="low")


_TRACK_EVIDENCE_KEYS = (
    "track_type", "area_km2", "max_dbz", "mean_dbz", "aspect_ratio",
    "length_km", "geometry_source", "cell_count_recorded",
    "outline_core_count", "cell_count_effective", "duration_min",
    "persistence_frames", "echo_top_m", "observed_points",
    "joined_structure", "limits",
)


def derive_track_system_type(track, track_type=None, *, structure=None, th=None):
    """Tipo di sistema sintetico per UN TRACK (tracks.json / storm_tracks.json).

    Stesse regole, stesso ordine e stesse soglie di ``derive_system_type``
    (``DEFAULT_THRESHOLDS``, nessuna soglia nuova), applicate ai descrittori
    del track. Ritorna un blocco COMPATTO (``meteorisk.system_type/1``):
    value, label, basis, confidence, null_reason, status, nwp_influence,
    confirmed, rule_support, schema, source, evidence ridotta.

    Limiti dichiarati in ``evidence.limits`` e nel ``basis``:
      * elongazione: proxy da ``eccentricity`` dell'ultimo punto osservato
        (non PCA outline); manca la lunghezza -> il gate lineare non scatta;
      * echo_top assente -> mcs_candidate non viene assegnato;
      * layer cella: cell_count=1 per costruzione; i nuclei >=35 dBZ vengono
        da ``structure`` (join per track_id) se presente;
      * storm track: celle = max_cell_count, nessuna eccentricita'.
    ``confidence`` e' limitata a ``low``: i descrittori del track sono
    incompleti (niente PCA outline/echo_top) e le soglie non sono validate.
    """
    t = th or DEFAULT_THRESHOLDS
    trk = track if isinstance(track, dict) else {}
    kind = track_type or (
        "storm_object" if trk.get("type") == "storm_object" else "cell")
    pts = [p for p in (trk.get("points") or []) if isinstance(p, dict)]

    def _is_observed(p):
        if p.get("observed") is False or p.get("position_source") == "coasted":
            return False
        fi = p.get("frame_index")
        try:
            return fi is None or int(fi) >= 0
        except (TypeError, ValueError):
            return True

    observed = [p for p in pts if _is_observed(p)]
    last = observed[-1] if observed else (pts[-1] if pts else {})
    area = _finite(last.get("area_km2"))
    max_dbz = _dbz(last.get("max_dbz"))
    mean_dbz = _dbz(last.get("mean_dbz"))
    duration = _finite(trk.get("duration_min"))
    if duration is None:
        duration = _finite(trk.get("duration_observed_min"))
    obs_count = len(observed) if observed else _finite(trk.get("n_frames"))
    frames = int(obs_count) if obs_count is not None else 0
    geom = {}
    if kind == "cell":
        ecc = _finite(last.get("eccentricity"))
        if ecc is not None and 0.0 <= ecc < 1.0:
            aspect = 1.0 / math.sqrt(max(1.0 - ecc * ecc, 1e-9))
            geom = {"length_km": None, "width_km": None,
                    "aspect_ratio": round(aspect, 3),
                    "source": "track_eccentricity_proxy (non PCA outline)"}
    rec_cells = None
    core_count = None
    extra = {"limits": TRACK_SYSTEM_TYPE_LIMITS}
    if kind == "cell":
        rec_cells = 1.0
        if isinstance(structure, dict):
            core_count = _finite(structure.get("outline_core_count"))
            extra["joined_structure"] = structure.get("structure_id")
        else:
            extra["joined_structure"] = None
    else:
        rec_cells = _finite(trk.get("max_cell_count"))
        if rec_cells is None:
            rec_cells = _finite(last.get("cell_count"))
        extra["cell_count_recorded"] = _finite(last.get("cell_count"))
        extra["cell_count_effective"] = rec_cells
        extra["max_cell_count"] = _finite(trk.get("max_cell_count"))
        extra["mean_cell_count"] = _finite(trk.get("mean_cell_count"))
        extra["joined_structure"] = None
    pseudo = {
        "track_type": kind,
        "area_km2": area,
        "intensity": {"max_dbz": max_dbz, "mean_dbz": mean_dbz},
        "motion": {"duration_min": duration},
        "cell_count": rec_cells,
        "outline_core_count": core_count,
        "observed_points": frames,
        "morphology_organization": {"values": {"echo_top_m": None}},
    }
    full = derive_system_type(
        pseudo, th=t, geom_override=geom,
        basis_note=TRACK_SYSTEM_TYPE_LIMITS, confidence_cap="low",
        evidence_extra=extra)
    ev = full.get("evidence") if isinstance(full.get("evidence"), dict) else {}
    compact_ev = {k: ev.get(k) for k in _TRACK_EVIDENCE_KEYS if k in ev}
    for k in ("max_cell_count", "mean_cell_count"):
        if k in ev:
            compact_ev[k] = ev[k]
    return {
        "schema": "meteorisk.system_type/1",
        "value": full.get("value"),
        "label": full.get("label"),
        "basis": full.get("basis"),
        "confidence": "low",
        "null_reason": full.get("null_reason"),
        "status": full.get("status"),
        "nwp_influence": "none",
        "confirmed": False,
        "rule_support": full.get("rule_support"),
        "source": "radar_engine.taxonomy (track-level)",
        "evidence": compact_ev,
    }


def annotate_records(records, *, frame_observations=None, config=None):
    """Aggiunge ``record['taxonomy']`` (schema .../1) e ``record['system_type']``
    a ogni record.

    ``frame_observations``: dizionario opzionale
    ``{structure_id: [obs_frame_1, obs_frame_2, ...]}`` con evidenze radar
    esplicite multi-frame. Se assente si usa una sola osservazione per record:
    l'isteresi lascia allora le classi a ``unknown`` con motivo dichiarato
    (nessuna promozione da un singolo frame).
    Ritorna ``(records, summary)``.
    """
    cfg = config.get("taxonomy") if isinstance(config, dict) else None
    th = thresholds_from_config(cfg)
    evidence_map = frame_observations if isinstance(frame_observations, dict) else {}
    recs = list(records or [])
    summary = {
        "schema": SCHEMA,
        "version": TAXONOMY_VERSION,
        "source": SOURCE,
        "structures_total": len(recs),
        "echo_regime_counts": {k: 0 for k in ECHO_REGIMES},
        "organization_mode_counts": {k: 0 for k in ORGANIZATION_MODES},
        "system_scale_counts": {k: 0 for k in SYSTEM_SCALES},
        "system_type_counts": {k: 0 for k in SYSTEM_TYPES},
        "morphology_tag_counts": {},
        "evolution_tag_counts": {},
        "unknown_by_axis": {k: 0 for k in LOGICAL_VARIABLES},
        "null_reason_counts": {},
        "confirmed_count": 0,
        "nwp_influence": "none",
        "rule_support_is_probability": False,
        "reference": dict(REFERENCE),
    }
    for rec in recs:
        if not isinstance(rec, dict):
            continue
        key = rec.get("structure_id") or rec.get("system_key") or id(rec)
        base = observation_from_record(rec)
        evs = evidence_map.get(key)
        observations = ([_observation_from_evidence(base, e) for e in evs]
                        if isinstance(evs, list) and evs else [base])
        echo = _axis_field(raw_echo_regime, observations,
                           "echo:" + str(key), th, REFERENCE["convective"], 3)
        org = _axis_field(raw_organization_mode, observations,
                          "org:" + str(key), th, REFERENCE["linear_system"], 5)
        scale = _axis_field(raw_system_scale, observations,
                            "scale:" + str(key), th, REFERENCE["mcs"], 5)
        tags, evo_tags, not_eval = evaluate_tags(observations, th, cfg)
        ir_null = next((d["null_reason"] for d in not_eval
                        if d["tag"] == "enhanced_V_IR"), None)
        ir_field = field(
            "enhanced_V_IR" if not ir_null else None,
            null_reason=ir_null,
            rule_support=1.0 if not ir_null else 0.0,
            confidence="low", reference=REFERENCE["enhanced_V_IR"],
            note=("firma IR separata da radar_v_shape; nessuna soglia IR "
                  "verificata in questo modulo"))
        tag_names = [d["tag"] for d in tags]
        evo_names = [d["tag"] for d in evo_tags]
        taxonomy = {
            "schema": SCHEMA,
            "version": TAXONOMY_VERSION,
            "status": CANDIDATE,
            "confirmed": False,
            "nwp_influence": "none",
            "rule_support_is_probability": False,
            "echo_regime": echo,
            "organization_mode": org,
            "system_scale": scale,
            "morphology_tags": field(
                tag_names, null_reason=(None if tag_names
                                        else "no_qualifying_morphology_tag"),
                rule_support=(max([d["rule_support"] for d in tags], default=0.0)),
                confidence="low", reference=REFERENCE["bow_echo_candidate"],
                tags=tags, not_evaluated=not_eval),
            "evolution_stage": field(
                evo_names, null_reason=(None if evo_names
                                        else "no_qualifying_evolution_tag"),
                rule_support=(max([d["rule_support"] for d in evo_tags], default=0.0)),
                confidence="low", reference=REFERENCE["evolution"],
                tags=evo_tags),
            "enhanced_V_IR": ir_field,
            "observation_count": len(observations),
            "hysteresis_consecutive_frames": th["hysteresis_consecutive_frames"],
            "nwp_fields_ignored": list(NWP_FIELDS_IGNORED),
        }
        rec["taxonomy"] = taxonomy
        sys_type = derive_system_type(
            rec, taxonomy=taxonomy, observations=observations, th=th)
        rec["system_type"] = sys_type
        st_val = sys_type.get("value")
        st_key = st_val if st_val in summary["system_type_counts"] else "unknown"
        summary["system_type_counts"][st_key] += 1

        for axis, f in (("echo_regime", echo),
                        ("organization_mode", org),
                        ("system_scale", scale)):
            v = f["value"]
            counts_key = {"echo_regime": "echo_regime_counts",
                          "organization_mode": "organization_mode_counts",
                          "system_scale": "system_scale_counts"}[axis]
            if isinstance(v, str):
                # Partizione esatta: uno stato "unknown" (non classe) viene
                # conteggiato a parte con la stessa chiave, mai saltato.
                counts = summary[counts_key]
                counts[v] = counts.get(v, 0) + 1
            if v == UNKNOWN or v is None:
                summary["unknown_by_axis"][axis] += 1
            if f.get("null_reason"):
                r = f["null_reason"]
                summary["null_reason_counts"][r] = (
                    summary["null_reason_counts"].get(r, 0) + 1)
        for d in tags:
            summary["morphology_tag_counts"][d["tag"]] = (
                summary["morphology_tag_counts"].get(d["tag"], 0) + 1)
        for d in evo_tags:
            summary["evolution_tag_counts"][d["tag"]] = (
                summary["evolution_tag_counts"].get(d["tag"], 0) + 1)
        if not tag_names:
            summary["unknown_by_axis"]["morphology_tags"] += 1
        if not evo_names:
            summary["unknown_by_axis"]["evolution_stage"] += 1
        if ir_null:
            summary["unknown_by_axis"]["enhanced_V_IR"] += 1
            summary["null_reason_counts"][ir_null] = (
                summary["null_reason_counts"].get(ir_null, 0) + 1)
    n = max(1, len(recs))
    summary["unknown_rate_echo_regime"] = round(
        summary["unknown_by_axis"]["echo_regime"] / n, 4)
    summary["unknown_rate_all_axes"] = round(
        sum(summary["unknown_by_axis"].values())
        / (n * len(LOGICAL_VARIABLES)), 4)
    return recs, summary


def resummarize_for_records(records, base_summary=None):
    """Ricalcola il summary taxonomy sui SOLI record pubblicati.

    `attach` gira sui candidati prima di `split_publishable`: pubblicando 7
    strutture su 9 il summary deve descrivere i 7 record che entrano in
    `convective_structures.json` (stesso principio del summary advanced).
    """
    base = dict(base_summary) if isinstance(base_summary, dict) else {}
    recs = [r for r in (records or []) if isinstance(r, dict)]
    summary = {
        "schema": base.get("schema") or SCHEMA,
        "version": base.get("version") or TAXONOMY_VERSION,
        "source": base.get("source") or SOURCE,
        "structures_total": len(recs),
        "echo_regime_counts": {k: 0 for k in ECHO_REGIMES},
        "organization_mode_counts": {k: 0 for k in ORGANIZATION_MODES},
        "system_scale_counts": {k: 0 for k in SYSTEM_SCALES},
        "system_type_counts": {k: 0 for k in SYSTEM_TYPES},
        "morphology_tag_counts": {},
        "evolution_tag_counts": {},
        "unknown_by_axis": {k: 0 for k in LOGICAL_VARIABLES},
        "null_reason_counts": {},
        "confirmed_count": 0,
        "nwp_influence": "none",
        "rule_support_is_probability": False,
        "reference": base.get("reference") or dict(REFERENCE),
    }
    for rec in recs:
        blk = rec.get("taxonomy") if isinstance(rec.get("taxonomy"), dict) else {}
        for axis, counts_key in (
                ("echo_regime", "echo_regime_counts"),
                ("organization_mode", "organization_mode_counts"),
                ("system_scale", "system_scale_counts")):
            f = blk.get(axis) if isinstance(blk.get(axis), dict) else {}
            v = f.get("value")
            if isinstance(v, str):
                summary[counts_key][v] = summary[counts_key].get(v, 0) + 1
            if v == UNKNOWN or v is None:
                summary["unknown_by_axis"][axis] += 1
            if f.get("null_reason"):
                r = f["null_reason"]
                summary["null_reason_counts"][r] = (
                    summary["null_reason_counts"].get(r, 0) + 1)
        mt = blk.get("morphology_tags") if isinstance(blk.get("morphology_tags"), dict) else {}
        mtags = mt.get("tags") if isinstance(mt.get("tags"), list) else []
        for d in mtags:
            if isinstance(d, dict) and d.get("tag"):
                summary["morphology_tag_counts"][d["tag"]] = (
                    summary["morphology_tag_counts"].get(d["tag"], 0) + 1)
        ev = blk.get("evolution_stage") if isinstance(blk.get("evolution_stage"), dict) else {}
        etags = ev.get("tags") if isinstance(ev.get("tags"), list) else []
        for d in etags:
            if isinstance(d, dict) and d.get("tag"):
                summary["evolution_tag_counts"][d["tag"]] = (
                    summary["evolution_tag_counts"].get(d["tag"], 0) + 1)
        if not mtags:
            summary["unknown_by_axis"]["morphology_tags"] += 1
        if not etags:
            summary["unknown_by_axis"]["evolution_stage"] += 1
        ir = blk.get("enhanced_V_IR") if isinstance(blk.get("enhanced_V_IR"), dict) else {}
        if ir.get("value") is None:
            summary["unknown_by_axis"]["enhanced_V_IR"] += 1
            if ir.get("null_reason"):
                r = ir["null_reason"]
                summary["null_reason_counts"][r] = (
                    summary["null_reason_counts"].get(r, 0) + 1)
        st = rec.get("system_type") if isinstance(rec.get("system_type"), dict) else {}
        sv = st.get("value")
        summary["system_type_counts"][sv if sv in summary["system_type_counts"]
                                      else "unknown"] += 1
    n = max(1, len(recs))
    summary["unknown_rate_echo_regime"] = round(
        summary["unknown_by_axis"]["echo_regime"] / n, 4)
    summary["unknown_rate_all_axes"] = round(
        sum(summary["unknown_by_axis"].values())
        / (n * len(LOGICAL_VARIABLES)), 4)
    return summary


def attach(bundle, config=None):
    """Wiring additivo: scrive i campi SOLO se ``config['taxonomy']['enabled']``.

    Nessun campo esistente viene toccato. Ritorna ``None`` se disabilitato.
    Se il chiamante non ha gia' popolato ``bundle.taxonomy_frame_evidence``,
    le evidenze multi-frame vengono ricostruite dai track osservati del
    bundle (solo punti observed=True, mai coasted).
    """
    cfg = config.get("taxonomy") if isinstance(config, dict) else None
    if not isinstance(cfg, dict) or not cfg.get("enabled"):
        return None
    structures = getattr(bundle, "convective_structures", None) or []
    evidence = getattr(bundle, "taxonomy_frame_evidence", None)
    if not isinstance(evidence, dict) or not evidence:
        evidence = build_frame_evidence(bundle, structures)
        bundle.taxonomy_frame_evidence = evidence
    _, summary = annotate_records(
        structures, frame_observations=evidence, config=config)
    bundle.taxonomy_summary = summary
    return structures, summary
