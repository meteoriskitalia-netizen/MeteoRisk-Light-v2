#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Nuvole IR come CONTESTO del nowcast (2026-11-27).

Perche' esiste
--------------
Il nowcast parte dall'eco radar: una nube che cresce ma non piove ancora non
compare. Il prodotto DPC `IR_108` (GeoTIFF Float32, °C, 1200x1400 a 1 km,
stessa griglia TM della VMI/SRI) vede quella nube. Qui si costruisce un
INDICE DI NUVOLOSITA' a 3 classi e una WebP con una scala SEPARATA da quella
della pioggia (grigio-blu, mai verde/giallo/rosso/ciano).

Onesta'
-------
`role: "context"`: una nube alta e fredda puo' non piovere. Il campo NON e'
una previsione di pioggia e non viene mai sommato all'intensita' prevista.
Se IR_108 non e' disponibile il campo e' null con motivo; il nowcast resta.

Fonte misurata (2026-11-27):
- DPC IR_108, canale IR 10.8 um (MSG SEVIRI), 1 km, °C;
- slot 15:45Z disponibile alle 15:53Z -> latenza 8,1 min (misurata, non
  dichiarata dal fornitore);
- l'alternativa EUMETSAT (mtg_fd:ir105_hrfi) e' un WebP COLORATO, non un
  campo °C: non consente le soglie -20/-40 °C ed e' stata scartata per
  questo strato (manifest 15:25Z, generato 15:45Z: 28 min di ritardo).

Slot precedente (2026-12-01)
----------------------------
L'IR arriva 7,7-9,7 min dopo lo slot, mentre la SRI e' piu' veloce: allo
slot della SRI l'IR dello STESSO slot non e' ancora pubblicato. Il campo
usa allora lo slot IR precedente piu' recente entro
`fallback_max_age_min` (default 30 min, passo 5 min). Nel payload:
`slot` = slot IR usato, `reference_slot` = slot della SRI,
`age_min` = `slot_offset_min` = eta' in minuti rispetto alla SRI,
`fallback` = True quando lo slot non e' quello esatto. Se nessuno slot
entro 30 min e' disponibile: `available:false` con
`ir108_unavailable_30min`. L'eta' e' relativa allo slot del nowcast; la
`latency_min` resta relativa all'orologio.
Riattivazione per-lead (2026-12-19)
----------------------------------
Il layer si chiama "Nuvole IR": si usa IR_108 sia di GIORNO sia di NOTTE
(`day_mode: "ir"`, default). La GeoColour RGB resta solo come modalita'
legacy opt-in (`day_mode: "geocolour"`, una immagine ferma) e NON e' un
fallback automatico se IR manca: in quel caso `available:false` con motivo
e il nowcast pioggia resta. Con `per_lead: true` (default) `build()`
restituisce `temp`/`valid` e `single:false`: `write_products` produce i 18
`nowcast_clouds_leadNNN.webp` advetti col moto del nowcast e
`images_by_lead`. Con `per_lead: false` resta la singola `nowcast_clouds.webp`.
"""

import numpy as np

SCHEMA = "meteorisk.nowcast_clouds/1"
SOURCE = "DPC_IR_108"
CHANNEL = "IR 10.8 um (MSG SEVIRI)"
RESOLUTION_M = 1000
ROLE = "context"
THRESHOLDS_C = (-20.0, -32.0, -44.0)
CLASSES = (
    {"id": 1, "min_c": -32.0, "max_c": -20.0, "label": "nube alta",
     "rgb": (170, 190, 210), "alpha": 90},
    {"id": 2, "min_c": -44.0, "max_c": -32.0, "label": "nube fredda",
     "rgb": (135, 160, 190), "alpha": 120},
    {"id": 3, "min_c": -90.0, "max_c": -44.0,
     "label": "nube molto fredda (convettiva)",
     "rgb": (100, 125, 165), "alpha": 150},
)
OPACITY = 1.0
NOTE = (
    "Nuvole IR (contesto estrapolato col moto del nowcast): una nube alta "
    "e fredda puo' non piovere. Non e' una previsione di pioggia ne' della "
    "nuvola e non modifica l'intensita' prevista."
)
IMAGE_NAME = "nowcast_clouds.webp"
IMAGE_LEAD_NAME = "nowcast_clouds_lead%03d.webp"
# Slot IR precedente (2026-12-01): l'IR e' piu' lento della SRI di 7,7-9,7
# min. Si accetta uno slot precedente entro 30 min, a passi di 5.
IR_FALLBACK_MAX_AGE_MIN = 30
IR_FALLBACK_STEP_MIN = 5


def image_name_for(lead):
    return IMAGE_LEAD_NAME % int(lead)


def classify(temp_c, valid, thresholds=THRESHOLDS_C):
    """°C -> classi 0/1/2/3 (0 = nessuna nube, fuori soglia o non valido)."""
    t = np.asarray(temp_c, np.float32)
    v = np.asarray(valid, bool) & np.isfinite(t)
    c = np.zeros(t.shape, np.uint8)
    c[v & (t < thresholds[0])] = 1
    c[v & (t < thresholds[1])] = 2
    c[v & (t < thresholds[2])] = 3
    return c


def _smoothstep(edge0, edge1, x):
    t = np.clip((np.asarray(x, np.float32) - float(edge0)) /
                (float(edge1) - float(edge0)), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def rgba_from_classes(classes):
    """Classi discrete -> RGBA (la resa VECCHIA, tenuta per confronto/test)."""
    c = np.asarray(classes, np.uint8)
    out = np.zeros(c.shape + (4,), np.uint8)
    for cls in CLASSES:
        m = c == int(cls["id"])
        if not bool(m.any()):
            continue
        out[m, 0], out[m, 1], out[m, 2] = cls["rgb"]
        out[m, 3] = int(cls["alpha"])
    return out


def rgba_from_temp(temp_c, valid, blend_c=2.0, blur_px=0.7):
    """°C -> RGBA con TRANSIZIONI MORBIDE fra le classi.

    Il bordo netto di una classificazione a soglie produce gradini visibili
    (e il nearest li rende blocchi). Qui:
      - l'alpha sale con smoothstep su 2 °C attorno a -20 °C;
      - il colore passa da classe 1 a 2 a 3 con smoothstep su 2 °C attorno
        a -32 e -44 °C;
      - un blur leggero (default 0,7 px) viene applicato SOLO a questa
        immagine (premultiplied, niente aloni), non alla pioggia.
    """
    t = np.asarray(temp_c, np.float32)
    v = np.asarray(valid, bool) & np.isfinite(t)
    cold = -t
    h = max(float(blend_c), 0.1) / 2.0
    w0 = _smoothstep(20.0 - h, 20.0 + h, cold)
    w2 = _smoothstep(32.0 - h, 32.0 + h, cold)
    w3 = _smoothstep(44.0 - h, 44.0 + h, cold)
    c1 = np.array(CLASSES[0]["rgb"], np.float32)
    c2 = np.array(CLASSES[1]["rgb"], np.float32)
    c3 = np.array(CLASSES[2]["rgb"], np.float32)
    # COLORE A 3 CLASSI (palette separata, peso contenuto): la sfumatura
    # vera sta nell'ALPHA, che e' cio' che fa vedere il bordo morbido. Con il
    # colore interpolato su 256 livelli il WebP passava da 6 kB a 63 kB.
    rgb = np.empty(t.shape + (3,), np.float32)
    rgb[:, :] = c1
    rgb[w2 > 0.5] = c2
    rgb[w3 > 0.5] = c3
    alpha = 90.0 * w0 + 30.0 * w2 + 30.0 * w3
    alpha = np.clip(alpha, 0.0, 150.0)
    alpha[~v] = 0.0
    rgb[~v] = 0.0
    if float(blur_px) > 0:
        from scipy.ndimage import gaussian_filter
        alpha = np.clip(gaussian_filter(alpha.astype(np.float32),
                                        float(blur_px)), 0.0, 150.0)
    # 10 livelli di alpha (passo 16): con 150 livelli il canale alpha del
    # WebP faceva 66 kB; a 10 livelli il bordo resta sfumato a opacita' bassa
    # e il file torna piccolo.
    alpha = np.round(alpha / 16.0) * 16.0
    out = np.zeros(rgb.shape[:2] + (4,), np.uint8)
    out[:, :, :3] = np.clip(rgb + 0.5, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(alpha + 0.5, 0, 255).astype(np.uint8)
    return out


def quantize_rgba(rgba, alpha_step=0, tone_levels=0):
    """Quantizza l'RGBA delle nuvole per WebP per-lead compatte (2026-12-19).

    Misurato sullo slot IR reale 2026-12-19T10:30Z: scala continua completa
    (243 alpha x 52 toni) = 84-90 kB per file a ds2; alpha a passi di 112
    (0/112/224) + tono bianco fisso a ds4 = 6,4 kB/file. Il colore e'
    bianco, l'alpha porta la scala; la quantizzazione e' dichiarata nel
    payload (`clouds.webp`). `alpha_step<=1`/`tone_levels<=0` = invariato.
    """
    if int(alpha_step or 0) <= 1 and int(tone_levels or 0) <= 0:
        return np.asarray(rgba, np.uint8)
    out = np.array(rgba, np.uint8, copy=True)
    if out.ndim != 3 or out.shape[2] != 4:
        return out
    st = int(alpha_step or 0)
    if st > 1:
        a = out[:, :, 3].astype(np.int32)
        out[:, :, 3] = ((a + st // 2) // st * st).clip(
            0, 255).astype(np.uint8)
    tl = int(tone_levels or 0)
    if tl == 1:
        out[:, :, 0] = 255
        out[:, :, 1] = 255
        out[:, :, 2] = 255
    elif tl == 2:
        t = out[:, :, 1].astype(np.int32)
        g = np.where(t < 235, 205, 255).astype(np.uint8)
        out[:, :, 0] = g
        out[:, :, 1] = g
        out[:, :, 2] = g
    return out


def rgba_ir_continuous(temp_c, valid, t_min=-70.0, t_max=30.0,
                       t_warm_cut=3.0, gamma=0.6):
    """IR 10.8 -> bianco/grigio, TUTTE le nuvole (giorno e notte).

    Il grigio chiaro al 21% era invisibile sulla mappa verde/beige. Qui:
    - alpha minimo 150 per ogni pixel nuvola, 255 a -70 °C;
    - colore BIANCO per le sommita' fredde (<-50 °C), grigio via via piu'
      scuro verso +3 °C (scala del satellite visibile);
    - opacita' layer 0,85: l'effettiva mediana supera il 60%.
    Il taglio a +3 °C evita di colorare il suolo caldo.
    """
    t = np.asarray(temp_c, np.float32)
    # Sentinelle e valori fuori scala NON sono nuvole: senza questo filtro
    # -9999 finisce nel ramo freddo e diventa bianco pieno.
    v = (np.asarray(valid, bool) & np.isfinite(t) &
         (t > -100.0) & (t < 80.0))
    x = np.clip((float(t_warm_cut) - t) /
                max(float(t_warm_cut) - float(t_min), 1.0), 0.0, 1.0)
    # alpha: minimo 150, saturazione 255; piu' contrasto sulle nubi fredde
    a = np.clip((200.0 + 55.0 * np.power(x, float(gamma))) / 255.0,
                0.0, 1.0)
    # Riscalatura richiesta: sotto 0,15 -> 0; sopra -> stira; pavimento
    # 0,45 per i pixel visibili (niente nuvole quasi trasparenti).
    a = np.clip((a - 0.15) / 0.85, 0.0, 1.0)
    a = np.where(a > 0.0, np.maximum(a, 0.45), 0.0)
    alpha = np.where(v & (t < float(t_warm_cut)),
                     np.clip(a * 255.0, 0, 255), 0).astype(np.uint8)
    # tono: bianco freddo (<-30), grigio chiaro caldo
    tt = np.where(v, t, 3.0)
    tone = np.interp(tt, [-70.0, -30.0, 0.0, 3.0],
                     [255.0, 255.0, 215.0, 205.0]).astype(np.uint8)
    out = np.zeros(t.shape + (4,), np.uint8)
    out[:, :, 0] = tone
    out[:, :, 1] = tone
    out[:, :, 2] = tone
    out[:, :, 3] = alpha
    out[~v, :3] = 0
    return out


def palette_payload():
    return [dict(x) for x in CLASSES]


def _info_base():
    return {
        "schema": SCHEMA, "available": False, "null_reason": None,
        "source": SOURCE, "channel": CHANNEL, "resolution_m": RESOLUTION_M,
        "role": ROLE, "not_a_rain_forecast": True, "note": NOTE,
        "thresholds_c": list(THRESHOLDS_C), "classes": palette_payload(),
        "image": None, "image_crs": "EPSG:3857", "opacity": OPACITY,
        "under_rain": True, "slot": None, "latency_s": None,
        "latency_min": None, "published_pixels": None,
        # SLOT PRECEDENTE (2026-12-01): l'IR puo' non essere ancora
        # pubblicato per lo slot della SRI. `slot` e' lo slot IR usato;
        # `reference_slot` lo slot del nowcast; `age_min`/`slot_offset_min`
        # l'eta' in minuti; `fallback` dichiara lo scarto.
        "reference_slot": None, "age_min": None, "slot_offset_min": None,
        "fallback": False, "fallback_tried_slots": 0,
        # SCALA CONTINUA IR (2026-11-28): tutte le nuvole, non solo T<-20.
        "mode": "ir_gray_continuous",
        "transfer": {"t_min_c": -70.0, "t_max_c": 30.0,
                     "t_warm_cut_c": 3.0, "gamma": 0.5,
                     "note": ("alpha non lineare -70..+3 °C; il suolo >3 °C "
                              "non viene colorato")},
        "t_range_c": [-70.0, 30.0], "t_warm_cut_c": 3.0,
        # RESA MORBIDA (2026-11-27): scala continua, resampling bilineare,
        # blur leggero solo sul canale nuvole. Dichiarati nel payload.
        "resampling": "bilinear", "blend_c": 2.0, "blur_px": 0.7,
        "downsample": 2, "image_size": None,
        # ADVECTED (2026-11-27): una immagine per lead, traslata con lo
        # STESSO campo di moto del nowcast. E' un'estrapolazione dichiarata,
        # non una previsione della nuvola.
        "method": "advected",
        "advection": {
            "transport": "coarse_warp_temperature",
            "speed_factor": None,
            "lead_min": [],
            "note": ("Nuvole traslate col moto del nowcast: contesto "
                     "estrapolato, non previsione di pioggia ne' della "
                     "nuvola."),
        },
        "images_by_lead": {},
    }


def _from_bundle(bundle, slot_ms):
    entries = (getattr(bundle, "dpc_bundle", None) or {}).get("entries") or {}
    for _slot, by in entries.items():
        for key in ("ir108", "ir_108", "IR_108"):
            e = (by or {}).get(key)
            rd = (e or {}).get("raster")
            if rd is not None and int(rd.time_ms) == int(slot_ms):
                return rd
    return None


def _from_bundle_nearest(bundle, slot_ms, max_age_ms):
    """Slot IR piu' recente nel bundle entro `max_age_ms` dalla SRI.

    L'IR dello slot esatto puo' mancare (pubblicato 7,7-9,7 min dopo); il
    bundle puo' contenere uno slot precedente gia' scaricato per il nowcast.
    """
    entries = (getattr(bundle, "dpc_bundle", None) or {}).get("entries") or {}
    best = None
    for _slot, by in entries.items():
        for key in ("ir108", "ir_108", "IR_108"):
            e = (by or {}).get(key)
            rd = (e or {}).get("raster")
            if rd is None:
                continue
            age_ms = int(slot_ms) - int(rd.time_ms)
            if age_ms < 0 or age_ms > int(max_age_ms):
                continue
            if best is None or int(rd.time_ms) > int(best.time_ms):
                best = rd
    return best


def _fetch_slot(config, slot_ms, warnings):
    """Scarica un singolo slot IR. Ritorna RasterData o None (mai solleva)."""
    from . import fetch as fetch_mod
    frames, fwarn, _ts = fetch_mod.fetch_frames(
        dict(config or {}), product="IR_108", max_frames=1,
        anchor_ms=int(slot_ms))
    warnings.extend(w for w in (fwarn or []) if w)
    return frames[-1] if frames else None


def _slot_fields(info, rd, latest_ts):
    """Campi dichiarati dello slot IR usato (eta' rispetto alla SRI)."""
    age_ms = int(latest_ts) - int(rd.time_ms)
    age_min = round(age_ms / 60000.0, 1)
    info.update({
        "slot": _iso(int(rd.time_ms)),
        "reference_slot": _iso(int(latest_ts)),
        "age_min": age_min,
        "slot_offset_min": age_min,
        "fallback": bool(age_ms > 0),
    })


def phase_vector(frames):
    """Vettore globale da phase correlation fra due IR (px per 5 min)."""
    import numpy as np
    if len(frames) < 2:
        return None
    a = np.asarray(frames[0].data, np.float32)
    b = np.asarray(frames[-1].data, np.float32)
    if a.shape != b.shape:
        return None
    av = np.asarray(getattr(frames[0], "valid_mask", np.isfinite(a)), bool)
    bv = np.asarray(getattr(frames[-1], "valid_mask", np.isfinite(b)), bool)
    v = (av & bv & np.isfinite(a) & np.isfinite(b) &
         (a > -100.0) & (a < 80.0) & (b > -100.0) & (b < 80.0))
    if v.sum() < 1000:
        return None
    # finestra di Hann + rimozione della media: la correlazione di fase
    # funziona sul gradiente, non sulla temperatura assoluta.
    aa = np.where(v, a, np.nanmean(a[v])).astype(np.float32)
    bb = np.where(v, b, np.nanmean(b[v])).astype(np.float32)
    h, w = aa.shape
    win = np.outer(np.hanning(h), np.hanning(w)).astype(np.float32)
    # High-pass: il segnale che si muove e' la TEXTURE delle nuvole, non
    # il campo di temperatura assoluto (dominato dal suolo fermo).
    try:
        from scipy import ndimage as _ndi
        aa = aa - _ndi.gaussian_filter(aa, 8.0)
        bb = bb - _ndi.gaussian_filter(bb, 8.0)
    except Exception:
        pass
    aa = (aa - aa.mean()) * win
    bb = (bb - bb.mean()) * win
    f1 = np.fft.rfft2(aa)
    f2 = np.fft.rfft2(bb)
    cross = f1 * np.conj(f2)
    mag = np.abs(cross)
    cross = np.divide(cross, mag, out=np.zeros_like(cross),
                      where=mag > 1e-9)
    corr = np.fft.irfft2(cross, s=aa.shape)
    peak = np.unravel_index(int(np.argmax(corr)), corr.shape)
    dy = peak[0] if peak[0] <= h // 2 else peak[0] - h
    dx = peak[1] if peak[1] <= w // 2 else peak[1] - w
    dt_min = (int(frames[-1].time_ms) - int(frames[0].time_ms)) / 60000.0
    if dt_min <= 0:
        return None
    return {"shift_px": [int(dx), int(dy)],
            "dt_min": round(float(dt_min), 1),
            "px_per_5min": [round(float(dx) * 5.0 / dt_min, 3),
                            round(float(dy) * 5.0 / dt_min, 3)],
            "algorithm": "fft_phase_correlation_ir108"}


def _day_geocolour(config, sri_rd, ts_ms):
    """Geo Colour WMS -> RGBA Ricetta B (una sola immagine)."""
    import datetime as _dt
    import io
    import math
    import urllib.parse
    import urllib.request
    from pyproj import Transformer
    from rasterio.transform import xy
    _aff = sri_rd.transform
    _l, _t = _aff * (0, 0)
    _r, _b = _aff * (sri_rd.cols, sri_rd.rows)
    b = (min(_l, _r), min(_t, _b), max(_l, _r), max(_t, _b))
    tr = Transformer.from_crs(sri_rd.crs, "EPSG:4326", always_xy=True)
    lon0, lat0 = tr.transform((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    now = _dt.datetime.fromtimestamp(int(ts_ms) / 1000.0, _dt.timezone.utc)
    doy = now.timetuple().tm_yday
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + doy) / 365)
    ha = math.radians(((now.hour + now.minute / 60) + lon0 / 15 - 12) * 15)
    cz = (math.sin(math.radians(lat0)) * math.sin(decl) +
          math.cos(math.radians(lat0)) * math.cos(decl) * math.cos(ha))
    zen = math.degrees(math.acos(max(-1, min(1, cz))))
    if zen >= 85.0:
        return None, {"mode": "night", "solar_zenith_deg": round(zen, 1)}
    tr2 = Transformer.from_crs(sri_rd.crs, "EPSG:3857", always_xy=True)
    xs, ys = [], []
    for x, y in ((b[0], b[1]), (b[2], b[1]), (b[0], b[3]), (b[2], b[3])):
        xx, yy = tr2.transform(x, y); xs.append(xx); ys.append(yy)
    width = int((config.get("nowcast_clouds") or {}).get("width") or 768)
    height = max(1, int(round(width * sri_rd.rows / sri_rd.cols)))
    params = {"service": "WMS", "version": "1.3.0", "request": "GetMap",
              "layers": "mtg_fd:rgb_geocolour", "styles": "",
              "crs": "EPSG:3857",
              "bbox": "%.3f,%.3f,%.3f,%.3f" % (min(xs), min(ys),
                                                max(xs), max(ys)),
              "width": str(width), "height": str(height),
              "format": "image/png", "transparent": "false"}
    url = "https://view.eumetsat.int/geoserver/wms?" + urllib.parse.urlencode(
        params)
    with urllib.request.urlopen(url, timeout=45) as r:
        png = r.read()
    from PIL import Image
    img = Image.open(io.BytesIO(png)).convert("RGB")
    rgb = np.asarray(img, np.float32)
    mx = rgb.max(2); mn = rgb.min(2)
    sat = np.divide(mx - mn, np.maximum(mx, 1.0))
    t = np.clip((mn / 255.0 - 0.50) / 0.30, 0, 1)
    a = (t * t * (3 - 2 * t)) * (1 - 0.6 * sat)
    alpha = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    col = np.clip(rgb * 0.75 + 255 * 0.25, 0, 255).astype(np.uint8)
    return np.dstack([col, alpha]), {
        "mode": "day_geocolour", "solar_zenith_deg": round(zen, 1),
        "png_bytes": len(png), "image_size": [width, height],
        "alpha_p50": int(np.percentile(alpha, 50)),
        "visible_fraction": round(float((alpha > 128).mean()), 4),
    }


def build(bundle, config, clock, latest_ts, sri_rd, warnings=None):
    """Legge IR_108, costruisce le classi di nuvole e il blocco `clouds`.

    Ritorna {"classes", "valid", "rd", "info"} oppure {"info": ...} con
    `available:false` e motivo. Non solleva: il nowcast resta.
    """
    warnings = warnings if warnings is not None else []
    info = _info_base()
    cfg = dict((config or {}).get("nowcast_clouds") or {})
    _per_lead = bool(cfg.get("per_lead", True))
    _day_mode = str(cfg.get("day_mode") or (
        "geocolour" if cfg.get("day_geocolour") else "ir")).strip().lower()
    _hist = None
    try:
        try:
            max_age_min = float(cfg.get("fallback_max_age_min",
                                        IR_FALLBACK_MAX_AGE_MIN))
        except (TypeError, ValueError):
            max_age_min = float(IR_FALLBACK_MAX_AGE_MIN)
        max_age_min = max(0.0, min(max_age_min, 120.0))
        try:
            step_min = int(cfg.get("fallback_step_min")
                           or IR_FALLBACK_STEP_MIN)
        except (TypeError, ValueError):
            step_min = IR_FALLBACK_STEP_MIN
        step_min = max(1, step_min)
        max_age_ms = int(round(max_age_min * 60000.0))
        # 1) bundle (esatto o slot precedente gia' scaricato)
        rd = _from_bundle_nearest(bundle, int(latest_ts), max_age_ms)
        # 2) slot esatto via rete
        if rd is None:
            rd = _fetch_slot(config, latest_ts, warnings)
            info["fallback_tried_slots"] = 1
        # 3) slot precedenti a passi di 5 min, fino a 30
        if rd is None and max_age_min > 0:
            for _age in range(step_min, int(max_age_min) + 1, step_min):
                info["fallback_tried_slots"] += 1
                rd = _fetch_slot(config, int(latest_ts) - _age * 60000,
                                 warnings)
                if rd is not None:
                    warnings.append(
                        "clouds: IR_108 slot esatto assente, uso -%d min"
                        % _age)
                    break
        if rd is None:
            info["null_reason"] = "ir108_unavailable_30min"
            info["reference_slot"] = _iso(int(latest_ts))
            return {"info": info}
        age_ms = int(latest_ts) - int(rd.time_ms)
        if age_ms < -30000 or age_ms > max_age_ms:
            info["null_reason"] = "ir108_out_of_range"
            info["reference_slot"] = _iso(int(latest_ts))
            info["slot"] = _iso(int(rd.time_ms))
            info["age_min"] = round(age_ms / 60000.0, 1)
            return {"info": info}
        _slot_fields(info, rd, latest_ts)
        _day_rgba, _dinfo = (None, {})
        # GeoColour solo legacy opt-in: di giorno il default e' IR_108
        # (layer "Nuvole IR", stesso campo per-lead giorno e notte).
        if _day_mode == "geocolour":
            try:
                _day_rgba, _dinfo = _day_geocolour(
                    cfg, sri_rd, int(latest_ts))
            except Exception:
                _day_rgba, _dinfo = (None, {})
        if _day_rgba is not None:
            from PIL import Image
            import os as _os
            path = _os.path.join(_os.environ.get("NOWCAST_OUT", "."),
                                 "nowcast_clouds.webp")
            # il chiamante passa out_dir a write_products; qui salviamo
            # nella stessa directory usando un attributo sul raster e'
            # fragile: il file viene scritto da write_products.
            info.update({
                "available": True, "null_reason": None,
                "source": "EUMETSAT_rgb_geocolour",
                "mode": "day_geocolour", "role": "context",
                "opacity": 1.0, "alpha_method": "per_pixel_ricetta_b",
                "image": "nowcast_clouds.webp", "single": True,
                "slot": _iso(int(latest_ts)),
                "reference_slot": _iso(int(latest_ts)),
                "age_min": 0.0, "slot_offset_min": 0.0, "fallback": False,
                "alpha_p50": _dinfo["alpha_p50"],
                "visible_fraction": _dinfo["visible_fraction"],
                "solar_zenith_deg": _dinfo["solar_zenith_deg"],
                "png_bytes": _dinfo["png_bytes"],
                "image_size": _dinfo["image_size"],
                "note": ("Geo Colour di giorno, alpha per-pixel; "
                         "contesto, non previsione di pioggia."),
            })
            return {"rgba": _day_rgba, "info": info, "single": True,
                    "rd": sri_rd}
        if cfg.get("history_enabled", True) and cfg.get("phase_correlation", True):
            try:
                _pf, _pw, _pt = fetch_mod.fetch_frames(
                    config or {}, product="IR_108", max_frames=7,
                    anchor_ms=int(latest_ts))
                _pv = phase_vector(_pf)
                if _pv:
                    info["phase_vector"] = _pv
                info["history_slots"] = len(_pf)
                _hist = _pf
            except Exception as exc:
                info["phase_vector_error"] = exc.__class__.__name__
        temp = np.asarray(rd.data, np.float32)
        valid = np.asarray(getattr(rd, "valid_mask", np.isfinite(temp)),
                           bool) & np.isfinite(temp) & (temp > -100.0) & (
            temp < 80.0)
        valid = np.asarray(valid, bool)
        if temp.shape != (int(sri_rd.rows), int(sri_rd.cols)):
            info["null_reason"] = "ir108_grid_mismatch"
            info["slot"] = _iso(int(rd.time_ms))
            return {"info": info}
        classes = classify(temp, valid)
        if str(info.get("mode") or "") == "ir_gray_continuous":
            # La scala continua colora tutte le nuvole sotto il taglio suolo
            # (default +3 °C): il gate delle classi (-20 °C) nasconderebbe
            # le nuvole medie/basse diurne.
            try:
                _warm_cut = float(cfg.get(
                    "t_warm_cut_c",
                    (cfg.get("transfer") or {}).get("t_warm_cut_c", 3.0)))
            except (TypeError, ValueError):
                _warm_cut = 3.0
            _has_cloud = bool((valid & (temp < _warm_cut)).any())
        else:
            _has_cloud = bool((classes > 0).any())
        if not _has_cloud:
            info["null_reason"] = "no_cloud_below_threshold"
            info["slot"] = _iso(int(rd.time_ms))
            return {"info": info}
        latency_s = max(0.0, (clock.now_ms() - int(rd.time_ms)) / 1000.0)
        _cfg = dict((config or {}).get("nowcast_clouds") or {})
        _blend = float(_cfg.get("blend_c")
                       if _cfg.get("blend_c") is not None else 2.0)
        _blur = float(_cfg.get("blur_px")
                      if _cfg.get("blur_px") is not None else 0.7)
        _down = int(_cfg.get("downsample")
                    if _cfg.get("downsample") is not None else 2)
        _astep = int(_cfg.get("alpha_step")
                     if _cfg.get("alpha_step") is not None else 0)
        _tlev = int(_cfg.get("tone_levels")
                    if _cfg.get("tone_levels") is not None else 0)
        info.update({
            "available": True, "null_reason": None,
            "latency_s": round(latency_s, 1),
            "latency_min": round(latency_s / 60.0, 1),
            "image": IMAGE_NAME,
            "cloud_pixels": int((classes > 0).sum()),
            "cold_pixels": int((classes >= 3).sum()),
            "resampling": "bilinear",
            "blend_c": round(_blend, 2),
            "blur_px": round(_blur, 2),
            "downsample": max(1, _down),
            # 2026-12-19: quantizzazione dichiarata (alpha a passi, toni)
            "alpha_step": int(_astep),
            "tone_levels": int(_tlev),
        })
        # 2026-12-19: per-lead riattivato (default): single=False cosi'
        # write_products scrive i 12 frame (5..60, 1.3.2.38) e images_by_lead. single=True
        # resta solo per il legacy opt-in per_lead=False.
        info["single"] = bool(not _per_lead)
        return {"classes": classes, "temp": temp, "valid": valid, "rd": rd,
                "history": _hist, "info": info,
                "single": bool(not _per_lead)}
    except Exception as exc:
        warnings.append("clouds: build failed ({}:{})".format(
            exc.__class__.__name__, exc))
        info["null_reason"] = "build_error:{}".format(
            exc.__class__.__name__)
        return {"info": info}


def write_webp(path, data, quality=80):
    """Classi 0/1/2/3 oppure RGBA -> WebP RGBA lossless.

    Le classi discrete servono ai test e al confronto "prima"; la produzione
    passa un RGBA gia' sfumato (`rgba_from_temp`).
    """
    from PIL import Image
    arr = np.asarray(data)
    out = rgba_from_classes(arr) if arr.ndim == 2 else arr.astype(np.uint8)
    img = Image.fromarray(np.ascontiguousarray(out), "RGBA")
    # lossless: le classi/gli RGB devono restare esatti (4 colori piatti o
    # sfumatura controllata; il file resta piccolo). Con lossy l'alpha
    # veniva alterato.
    img.save(path, "WEBP", lossless=True, method=6)
    return int(__import__("os").path.getsize(path))


def write_rgba_webp(path, rgba, quality=82, downsample=1):
    """RGBA sfumato -> WebP lossless, con downsample opzionale.

    Con il colore interpolato su 256 livelli il lossless esplodeva (63-78
    kB contro 6 kB). Con 3 colori + alpha quantizzato a 16 livelli e
    downsample 2 il file e' 18 kB (misurato 2026-11-27) e resta senza
    perdita. Il client stira il layer (~3 km) con interpolazione.
    """
    from PIL import Image
    arr = np.asarray(rgba, np.uint8)
    img = Image.fromarray(np.ascontiguousarray(arr), "RGBA")
    d = max(1, int(downsample))
    if d > 1:
        img = img.resize((max(1, img.width // d), max(1, img.height // d)),
                         Image.BOX)
    # 10 livelli di alpha + 3 colori: il lossless ora comprime bene e non
    # altera il bordo. Se cresce, si torna a lossy (dichiarato nel report).
    img.save(path, "WEBP", lossless=True, method=6)
    return int(__import__("os").path.getsize(path))


def payload(state):
    info = dict((state or {}).get("info") or _info_base())
    return info


def disabled_info(reason="disabled_by_config"):
    info = _info_base()
    info["null_reason"] = reason
    return info


def _iso(ms):
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(ms) / 1000.0,
                                      _dt.timezone.utc).strftime(
                                          "%Y-%m-%dT%H:%M:%SZ")
