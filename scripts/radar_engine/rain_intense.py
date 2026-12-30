#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — rain_intense.py (dicembre 2026, 1.3.1.22)

PIOGGIA INTENSA (STIMA da radar SRI) — **non osservazione al suolo**.

Perche' esiste
--------------
Il prodotto DPC `SRI` (Surface Rainfall Intensity) e' un campo continuo in
mm/h (griglia 1200x1400 a 1 km, Transverse Mercator). Il payload del motore
non aveva un ELENCO di eventi di pioggia intensa: solo `rain.sri_max_mmh` per
le strutture convettive candidate. Questo modulo produce un elenco leggero e
dichiarato: le AREE CONNESSE (8-conn) con SRI >= soglia sul frame SRI piu'
recente, con centroide, SRI massimo/medio, area e bbox.

Soglia
------
`THRESHOLD_MMH = 30.0` — **SCELTA INGEGNERISTICA** (soglia di prodotto), NON
calibrata sull'Italia: 30 mm/h e' la soglia operativa comune di "rovescio
intenso" (30 mm in un'ora); cade nella fascia 20-50 mm/h della rampa SRI DPC
1/5/10/20/50/100 mm/h (anch'essa dichiarata scelta ingegneristica non tarata).
Non e' un'allerta e non e' un accumulo: SRI e' intensita' istantanea stimata
dal radar (Z-R di pioggia), non pioggia misurata al suolo.

Sorgenti e costo
----------------
* Bundle DPC gia' scaricato da `phase2` (SRI trattenuto su tutti gli slot:
  `retain_non_reference`): costo di rete ZERO nel run normale.
* Fallback (bundle assente, es. phase2 senza candidati): UNA richiesta SRI
  (ultimo frame) con il downloader esistente del motore (`fetch.fetch_frames`).
* Il modulo non solleva mai: un dato assente diventa `available: false` con
  `null_reason` esplicito; nessun evento inventato.

Uscita
------
`data/radar/rain_intense.json` (schema `meteorisk.rain_intense/1`), scritto da
`output.write_outputs` e committato dal workflow radar-engine.
"""

import argparse
import datetime as _dt
import json
import os
import sys

import numpy as np

if __package__ in (None, ""):  # eseguito come script
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from radar_engine import fetch, source_dpc
else:
    from . import fetch, source_dpc
try:
    from quality import status_contract as _status_contract
except Exception:  # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from quality import status_contract as _status_contract

SCHEMA = "meteorisk.rain_intense/1"
OUT_JSON = "rain_intense.json"
THRESHOLD_MMH = 30.0
MIN_PIXELS = 1
UNIT = "mm/h"
CONNECTIVITY = 8
LABEL = "STIMA \u2014 da radar SRI, non osservato"
SOURCE = "Radar-DPC SRI (Surface Rainfall Intensity, mm/h)"
THRESHOLD_BASIS = (
    "SCELTA INGEGNERISTICA (soglia di prodotto, non calibrata sull'Italia): "
    "30 mm/h = soglia operativa comune di rovescio intenso (30 mm in un'ora), "
    "dentro la fascia 20-50 mm/h della rampa SRI DPC 1/5/10/20/50/100 mm/h "
    "(scelta ingegneristica non tarata); non e' un'allerta"
)
METHOD = (
    "componenti connesse 8-conn (scipy.ndimage.label) sui pixel validi con "
    "SRI >= soglia; nessun filtro di area (min_pixels=1); centroide = media "
    "dei centri pixel della componente; area = pixel * area_pixel"
)
DISCLAIMER = (
    "STIMA da radar SRI, NON osservazione: SRI e' intensita' istantanea di "
    "pioggia stimata dal radar (mm/h, Z-R di pioggia), non un accumulo "
    "misurato, non un'alluvione osservata e non un'allerta; soglia 30 mm/h "
    "= scelta ingegneristica non calibrata sull'Italia; nessuna validazione "
    "italiana (POD/FAR non misurati)"
)
REFERENCE = (
    "Radar-DPC SRI (mm/h); soglia di prodotto 30 mm/h = SCELTA INGEGNERISTICA "
    "(fascia 20-50 mm/h della rampa SRI DPC non tarata)"
)
LIMITS = [
    "STIMA da radar SRI, non osservazione diretta di pioggia intensa o allagamento.",
    "SRI e' mm/h istantaneo (Z-R di pioggia del DPC): non e' un accumulo misurato.",
    "Soglia 30 mm/h = SCELTA INGEGNERISTICA non calibrata sull'Italia.",
    "Aree connesse 8-conn: nessun filtro di area; un pixel isolato >= 30 mm/h e' un evento.",
    "Nessuna validazione statistica POD/FAR: il layer e' un proxy sperimentale.",
]

_ISO = "%Y-%m-%dT%H:%M:%SZ"
_UTC = _dt.timezone.utc


def _utcnow_iso(now=None):
    if now is None:
        now = _dt.datetime.now(_UTC)
    elif isinstance(now, str):
        txt = now.strip()
        if txt.endswith("Z"):
            txt = txt[:-1]
        now = _dt.datetime.fromisoformat(txt[:19]).replace(tzinfo=_UTC)
    return now.astimezone(_UTC).strftime(_ISO)


def _iso(ms):
    if ms is None:
        return None
    return _dt.datetime.fromtimestamp(int(ms) / 1000.0, _UTC).strftime(_ISO)


def _round(v, ndigits):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(f):
        return None
    return round(f, ndigits)


def _threshold(threshold_mmh):
    try:
        t = float(threshold_mmh)
    except (TypeError, ValueError):
        t = THRESHOLD_MMH
    return t if np.isfinite(t) else THRESHOLD_MMH


def _mask_from(field, valid_mask):
    data = np.asarray(field, dtype=np.float64)
    if valid_mask is None:
        valid = np.isfinite(data)
    else:
        valid = np.asarray(valid_mask, dtype=bool) & np.isfinite(data)
    return data, valid


def coverage_from_grid(field, valid_mask, threshold_mmh=THRESHOLD_MMH):
    """Conteggi di copertura del frame SRI (validi, >= soglia, max)."""
    data, valid = _mask_from(field, valid_mask)
    if not valid.any():
        return {"valid_pixels": 0, "pixels_ge_threshold": 0,
                "sri_max_mmh": None}
    thr = _threshold(threshold_mmh)
    vals = data[valid]
    return {
        "valid_pixels": int(valid.sum()),
        "pixels_ge_threshold": int((vals >= thr).sum()),
        "sri_max_mmh": _round(vals.max(), 2),
    }


def events_from_grid(field, valid_mask, transform_fn, pixel_area_km2,
                     threshold_mmh=THRESHOLD_MMH, min_pixels=MIN_PIXELS):
    """Aree connesse (8-conn) con SRI >= soglia -> elenco eventi ordinato.

    `transform_fn(row, col)` deve restituire `(lon, lat)` del pixel.
    Ritorna una lista di dict con rank/event_id/centroid/max_mmh/mean_mmh/
    area_km2/pixels/bbox_lonlat. Ordine: max_mmh decrescente, poi area,
    poi coordinte (deterministico). Nessuna eccezione sui dati mancanti.
    """
    from scipy import ndimage
    data, valid = _mask_from(field, valid_mask)
    thr = _threshold(threshold_mmh)
    try:
        min_px = max(1, int(min_pixels))
    except (TypeError, ValueError):
        min_px = MIN_PIXELS
    mask = valid & (data >= thr)
    if not mask.any():
        return []
    try:
        area_px = float(pixel_area_km2)
    except (TypeError, ValueError):
        area_px = 1.0
    if not np.isfinite(area_px) or area_px <= 0:
        area_px = 1.0
    labels, n = ndimage.label(mask, structure=np.ones((3, 3), dtype=np.int8))
    raw = []
    for k in range(1, int(n) + 1):
        sel = labels == k
        cnt = int(sel.sum())
        if cnt < min_px:
            continue
        vals = data[sel]
        rows, cols = np.nonzero(sel)
        try:
            lon, lat = transform_fn(float(rows.mean()), float(cols.mean()))
            lon1, lat1 = transform_fn(float(rows.min()), float(cols.min()))
            lon2, lat2 = transform_fn(float(rows.max()), float(cols.max()))
        except Exception:
            continue
        if not (np.isfinite(lon) and np.isfinite(lat)):
            continue
        bbox = None
        if all(np.isfinite(v) for v in (lon1, lat1, lon2, lat2)):
            bbox = [_round(min(lon1, lon2), 5), _round(min(lat1, lat2), 5),
                    _round(max(lon1, lon2), 5), _round(max(lat1, lat2), 5)]
        raw.append({
            "centroid": [_round(lon, 5), _round(lat, 5)],
            "max_mmh": _round(float(vals.max()), 2),
            "mean_mmh": _round(float(vals.mean()), 2),
            "area_km2": _round(cnt * area_px, 2),
            "pixels": cnt,
            "bbox_lonlat": bbox,
        })
    raw.sort(key=lambda e: (-(e["max_mmh"] or 0.0), -(e["area_km2"] or 0.0),
                            e["centroid"][0], e["centroid"][1]))
    out = []
    for i, ev in enumerate(raw, start=1):
        rec = {"event_id": "RI-%02d" % i, "rank": i}
        rec.update(ev)
        out.append(rec)
    return out


def build_payload(*, available, null_reason, generated_at, slot_ms, slot_iso,
                  events, coverage, threshold_mmh=THRESHOLD_MMH,
                  min_pixels=MIN_PIXELS, fetch_source=None):
    """Payload `meteorisk.rain_intense/1` (stessa forma con 0 o N eventi)."""
    thr = _threshold(threshold_mmh)
    evs = list(events or [])
    cov = dict(coverage or {})
    if not cov:
        cov = {"valid_pixels": 0, "pixels_ge_threshold": 0,
               "sri_max_mmh": None}
    return {
        "schema": SCHEMA,
        "available": bool(available),
        "null_reason": null_reason,
        "generated_at": generated_at,
        "radar_timestamp": slot_iso,
        "slot_iso": slot_iso,
        "slot_ms": slot_ms,
        "source": SOURCE,
        "unit": UNIT,
        "label": LABEL,
        "disclaimer": DISCLAIMER,
        "reference": REFERENCE,
        "threshold_mmh": thr,
        "threshold_basis": THRESHOLD_BASIS,
        "method": METHOD,
        "min_pixels": int(min_pixels),
        "connectivity": CONNECTIVITY,
        "nwp_influence": "none",
        "limits": list(LIMITS),
        "count": len(evs),
        "events": evs,
        "coverage": cov,
        "fetch_source": fetch_source,
    "fallback": _status_contract.build_fallback(
        "fetch_frames_fallback" in str(fetch_source or ""),
        ("fetch_frames_fallback" if "fetch_frames_fallback" in str(fetch_source or "") else None),
        None),
    "data_status": _status_contract.build_data_status(
        "radar_derived_products",
        source_status=("OK" if available else "UNAVAILABLE"),
        evaluated_at=generated_at,
        fallback_active="fetch_frames_fallback" in str(fetch_source or ""),
        fallback_reason=("fetch_frames_fallback" if "fetch_frames_fallback" in str(fetch_source or "") else None),
        source_slot=slot_iso,
        reliability_doc=_status_contract.load_reliability(),
    ),
    }


def unavailable_payload(reason, generated_at=None, slot_ms=None,
                        slot_iso=None, threshold_mmh=THRESHOLD_MMH,
                        fetch_source=None):
    """Payload dichiarato non disponibile (nessun evento inventato)."""
    return build_payload(
        available=False, null_reason=reason,
        generated_at=generated_at or _utcnow_iso(),
        slot_ms=slot_ms, slot_iso=slot_iso,
        events=[], coverage=None, threshold_mmh=threshold_mmh,
        fetch_source=fetch_source)


def build_from_raster(raster, slot_ms=None, slot_iso=None, generated_at=None,
                      threshold_mmh=THRESHOLD_MMH, min_pixels=MIN_PIXELS,
                      fetch_source="dpc_bundle"):
    """Payload dal raster SRI (RasterData del motore) o unavailable."""
    generated_at = generated_at or _utcnow_iso()
    if raster is None:
        return unavailable_payload(
            "sri_raster_missing", generated_at=generated_at,
            slot_ms=slot_ms, slot_iso=slot_iso, threshold_mmh=threshold_mmh,
            fetch_source=fetch_source)
    try:
        data = getattr(raster, "data", None)
        if data is None:
            return unavailable_payload(
                "sri_raster_missing", generated_at=generated_at,
                slot_ms=slot_ms, slot_iso=slot_iso,
                threshold_mmh=threshold_mmh, fetch_source=fetch_source)
        valid = getattr(raster, "valid_mask", None)
        transform_fn = getattr(raster, "pixel_to_lonlat", None)
        if not callable(transform_fn):
            return unavailable_payload(
                "sri_georef_missing", generated_at=generated_at,
                slot_ms=slot_ms, slot_iso=slot_iso,
                threshold_mmh=threshold_mmh, fetch_source=fetch_source)
        area_px = getattr(raster, "pixel_area_km2", None)
        events = events_from_grid(
            data, valid, transform_fn, area_px if area_px is not None else 1.0,
            threshold_mmh=threshold_mmh, min_pixels=min_pixels)
        coverage = coverage_from_grid(data, valid, threshold_mmh=threshold_mmh)
        return build_payload(
            available=True, null_reason=None, generated_at=generated_at,
            slot_ms=slot_ms, slot_iso=slot_iso, events=events,
            coverage=coverage, threshold_mmh=threshold_mmh,
            min_pixels=min_pixels, fetch_source=fetch_source)
    except Exception as exc:  # degradazione dichiarata, mai crash
        return unavailable_payload(
            "rain_intense_error:%s" % exc.__class__.__name__,
            generated_at=generated_at, slot_ms=slot_ms, slot_iso=slot_iso,
            threshold_mmh=threshold_mmh, fetch_source=fetch_source)


def _bundle_sri_entry(bundle):
    """Entry SRI del bundle DPC allo slot di riferimento (None se assente)."""
    db = getattr(bundle, "dpc_bundle", None)
    if not isinstance(db, dict):
        return None, None
    slot = getattr(bundle, "radar_timestamp_ms", None)
    if slot is None:
        frames = getattr(bundle, "frames", None) or []
        if frames:
            slot = int(frames[-1].time_ms)
    if slot is None:
        return None, None
    try:
        slot = int(slot)
    except (TypeError, ValueError):
        return None, None
    entries = db.get("entries") or {}
    return ((entries.get(slot) or {}).get("sri")), slot


def _fallback_fetch_sri(config, clock):
    """UNA richiesta SRI (ultimo frame) col downloader del motore."""
    period_s = int((config.get("source") or {}).get("period_s") or 300)
    anchor = None
    if clock is not None and getattr(clock, "replay", False) \
            and hasattr(clock, "anchor_ms"):
        try:
            anchor = clock.anchor_ms(period_s)
        except Exception:
            anchor = None
    rasters, _fwarn, _ts = fetch.fetch_frames(
        config, product="SRI", max_frames=1, anchor_ms=anchor)
    return (rasters[-1] if rasters else None)


def build_from_bundle(bundle, config=None, clock=None, warnings=None,
                      generated_at=None, threshold_mmh=THRESHOLD_MMH):
    """Entry point del motore: SRI dal bundle DPC (o UNA richiesta fallback).

    Non solleva mai per dati mancanti: `available:false` + `null_reason`.
    """
    generated_at = (generated_at
                    or getattr(bundle, "generated_at_iso", None)
                    or _utcnow_iso())
    slot_ms = getattr(bundle, "radar_timestamp_ms", None)
    slot_iso = getattr(bundle, "radar_timestamp_iso", None)
    if slot_ms is None:
        frames = getattr(bundle, "frames", None) or []
        if frames:
            slot_ms = int(frames[-1].time_ms)
            slot_iso = slot_iso or getattr(frames[-1], "time_iso", None) \
                or _iso(slot_ms)
    try:
        entry, ref_slot = _bundle_sri_entry(bundle)
    except Exception:
        entry, ref_slot = None, None
    if entry is not None:
        e_slot_ms = entry.get("valid_time_ms") or ref_slot or slot_ms
        e_slot_iso = (entry.get("valid_time_iso")
                      or _iso(e_slot_ms) or slot_iso)
        if entry.get("stale_for_frame"):
            return unavailable_payload(
                "sri_stale_for_frame:skew_s=%s" % entry.get("skew_s"),
                generated_at=generated_at, slot_ms=e_slot_ms,
                slot_iso=e_slot_iso, threshold_mmh=threshold_mmh,
                fetch_source="dpc_bundle")
        raster = entry.get("raster")
        if raster is None:
            return unavailable_payload(
                "sri_unavailable_at_reference_slot:%s"
                % (entry.get("error") or "not_retained"),
                generated_at=generated_at, slot_ms=e_slot_ms,
                slot_iso=e_slot_iso, threshold_mmh=threshold_mmh,
                fetch_source="dpc_bundle")
        return build_from_raster(
            raster, slot_ms=e_slot_ms, slot_iso=e_slot_iso,
            generated_at=generated_at, threshold_mmh=threshold_mmh,
            fetch_source="dpc_bundle")
    # Nessuna entry dal bundle: fallback UNA richiesta SRI (solo con config).
    if config is not None:
        try:
            raster = _fallback_fetch_sri(config, clock)
        except Exception as exc:
            if warnings is not None:
                warnings.append("rain_intense: SRI fetch failed (%s:%s)"
                                % (exc.__class__.__name__, str(exc)[:120]))
            return unavailable_payload(
                "sri_fetch_failed:%s" % exc.__class__.__name__,
                generated_at=generated_at, slot_ms=slot_ms,
                slot_iso=slot_iso, threshold_mmh=threshold_mmh,
                fetch_source="fetch_frames_fallback")
        if raster is None:
            return unavailable_payload(
                "sri_unavailable_at_reference_slot:not_published",
                generated_at=generated_at, slot_ms=slot_ms,
                slot_iso=slot_iso, threshold_mmh=threshold_mmh,
                fetch_source="fetch_frames_fallback")
        f_slot_ms = getattr(raster, "time_ms", None) or slot_ms
        f_slot_iso = getattr(raster, "time_iso", None) or _iso(f_slot_ms) \
            or slot_iso
        return build_from_raster(
            raster, slot_ms=f_slot_ms, slot_iso=f_slot_iso,
            generated_at=generated_at, threshold_mmh=threshold_mmh,
            fetch_source="fetch_frames_fallback")
    return unavailable_payload(
        "sri_bundle_unavailable",
        generated_at=generated_at, slot_ms=slot_ms, slot_iso=slot_iso,
        threshold_mmh=threshold_mmh, fetch_source=None)


def _atomic_write_json(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(payload, fh, ensure_ascii=False, allow_nan=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# CLI (standalone: prova/riproduzione senza far girare il motore)
# ---------------------------------------------------------------------------
def build_from_file(sri_file, slot_iso=None, generated_at=None,
                    threshold_mmh=THRESHOLD_MMH):
    """Legge un GeoTIFF SRI e costruisce il payload (senza bundle)."""
    import rasterio
    from pyproj import Transformer
    with rasterio.open(sri_file) as ds:
        arr = ds.read(1).astype(np.float32)
        valid = np.isfinite(arr) & (arr > -9000.0)
        transform = ds.transform
        area_px = abs(transform.a * transform.e) / 1e6
        tr = Transformer.from_crs(ds.crs, "EPSG:4326", always_xy=True)
    slot_ms = None
    if slot_iso:
        dt = _dt.datetime.strptime(slot_iso[:19], _ISO).replace(tzinfo=_UTC)
        slot_ms = int(dt.timestamp() * 1000)
    else:
        import re
        m = re.search(r"(\d{2})-(\d{2})-(\d{4})-(\d{2})-(\d{2})\.tif$",
                      os.path.basename(sri_file))
        if m:
            dt = _dt.datetime(int(m.group(3)), int(m.group(2)),
                              int(m.group(1)), int(m.group(4)),
                              int(m.group(5)), tzinfo=_UTC)
            slot_ms = int(dt.timestamp() * 1000)
            slot_iso = _iso(slot_ms)

    def _xf(row, col):
        x, y = transform @ (float(col) + 0.5, float(row) + 0.5)
        lon, lat = tr.transform(x, y)
        return float(lon), float(lat)

    events = events_from_grid(arr, valid, _xf, area_px,
                              threshold_mmh=threshold_mmh)
    coverage = coverage_from_grid(arr, valid, threshold_mmh=threshold_mmh)
    return build_payload(
        available=True, null_reason=None,
        generated_at=generated_at or _utcnow_iso(),
        slot_ms=slot_ms, slot_iso=slot_iso, events=events,
        coverage=coverage, threshold_mmh=threshold_mmh,
        fetch_source="cli_sri_file")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pioggia intensa (STIMA da radar SRI) — aree >= soglia")
    ap.add_argument("--out-dir", default="data/radar")
    ap.add_argument("--sri-file", default=None, help="GeoTIFF SRI locale")
    ap.add_argument("--slot-iso", default=None)
    ap.add_argument("--threshold-mmh", type=float, default=THRESHOLD_MMH)
    args = ap.parse_args(argv)
    os.makedirs(args.out_dir, exist_ok=True)
    try:
        if args.sri_file:
            payload = build_from_file(
                args.sri_file, slot_iso=args.slot_iso,
                threshold_mmh=args.threshold_mmh)
        else:
            info = source_dpc.get_latest_product("SRI", timeout_s=30)
            key, content = source_dpc.download_product(
                info, timeout_s=30, download_timeout_s=60, retries=1)
            tmp = os.path.join(args.out_dir, ".sri_latest.tif")
            with open(tmp, "wb") as fh:
                fh.write(content)
            try:
                slot_ms = getattr(info, "time_ms", None)
                slot_iso = args.slot_iso
                if slot_ms is not None and not slot_iso:
                    slot_iso = _iso(slot_ms)
                payload = build_from_file(
                    tmp, slot_iso=slot_iso,
                    threshold_mmh=args.threshold_mmh)
                payload["fetch_source"] = "cli_dpc_download"
                payload["downloaded_key"] = key
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    except Exception as exc:
        payload = unavailable_payload(
            "cli_error:%s:%s" % (exc.__class__.__name__, str(exc)[:120]),
            threshold_mmh=args.threshold_mmh)
    path = os.path.join(args.out_dir, OUT_JSON)
    _atomic_write_json(path, payload)
    print(json.dumps({"path": path, "available": payload["available"],
                      "count": payload["count"],
                      "threshold_mmh": payload["threshold_mmh"],
                      "slot_iso": payload["slot_iso"],
                      "null_reason": payload["null_reason"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
