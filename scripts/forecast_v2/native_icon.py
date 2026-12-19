#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Adattatore nativo Open-Meteo per i 3 domini DWD ICON (strada A).

CONTESTO (misurato il 18-19/12/2026, vedi work_iconbest/REPORT.md):
il 30/11/2026 DWD ha dismesso la consegna ICON su griglia regolare e
Open-Meteo ha rimosso da ``data_spatial`` i domini processati ``dwd_icon``,
``dwd_icon_eu``, ``dwd_icon_d2``. Gli stessi modelli sono pubblicati sui
domini nativi ``dwd_icon_global_native``, ``dwd_icon_eu_native``,
``dwd_icon_d2_native``:
  - frame ``.om`` con array appiattiti di forma ``(1, N)`` (N = 2.949.120
    global, 768.608 EU, 542.040 D2) e ``crs_wkt`` SENZA BBOX;
  - coordinate in ``data/<nativo>/static/coordinates.om`` (child ``lat`` e
    ``lon`` di forma ``(1, N)``).

Questo modulo NON cambia gli id dominio interni (``dwd_icon``, ``dwd_icon_eu``,
``dwd_icon_d2`` restano gli stessi per motore, manifest, workflow, branch,
renderer e client): per i 3 domini DWD traduce l'accesso alla sorgente nel
nome nativo e riporta i campi sulla STESSA griglia regolare di output di prima
(D2 1215x746 @0.02 deg, EU 881x449 @0.0625 deg, global 2879x561 @0.125 deg).
  - regridding NEAREST-NEIGHBOR con ``scipy.spatial.cKDTree`` su vettori
    unitari 3D (evita il taglio all'antimeridiano del global); gli indici
    nearest sono calcolati UNA VOLTA per run (``get_plan``);
  - maschera D2 OBBLIGATORIA: bitmap precalcolata nel repo
    (``native_icon_d2_mask.bin.gz.b64``: packbits+zlib in base64 ASCII, cosi'
    il file resta testo LF e ``* text=auto eol=lf`` non puo' corromperlo; gap
    test angolare a 12 vicini, soglia 179 gradi: 135.877 celle fuori mesh =
    14,99% della griglia, 0 celle valide del vecchio frame DWD del 30/11
    perse) applicata come NaN;
  - lettura del frame nativo LOCALE dopo il download del file intero (il
    layout ``(1, N)`` con chunk 1024 renderebbe la lettura a intervalli una
    raffica di centinaia di richieste per variabile: misurate 471 richieste
    per 1 variabile D2);
  - ``crs_wkt`` di USCITA regolare WGS84 con ``BBOX[...]`` (NON il crs nativo
    senza BBOX, che renderer/client non sanno leggere).

Dipendenze: ``numpy`` + ``omfiles`` (lettura) + ``scipy`` (solo per costruire
il piano; importata dentro ``build_plan`` cosi' il modulo resta importabile
anche dove scipy non serve). L'import di ``scipy`` e' dichiarato in
``scripts/forecast_v2/requirements.txt``.
"""
from __future__ import annotations

import base64
import hashlib
import math
import os
import time
import urllib.request
import zlib

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))

S3_HOST = "https://openmeteo.s3.amazonaws.com"
S3_STATIC_BASE = S3_HOST + "/data"

# Mappa id dominio interno -> dominio nativo Open-Meteo (data_spatial).
NATIVE_SOURCE = {
    "dwd_icon": "dwd_icon_global_native",
    "dwd_icon_eu": "dwd_icon_eu_native",
    "dwd_icon_d2": "dwd_icon_d2_native",
}
NATIVE_DOMAINS = frozenset(NATIVE_SOURCE)

# Punti della griglia nativa (verificati sulle coordinate statiche e sui frame).
NATIVE_POINTS = {
    "dwd_icon": 2949120,
    "dwd_icon_eu": 768608,
    "dwd_icon_d2": 542040,
}

# Griglie COMPLETE dei 3 domini (identiche a quelle del vecchio sorgente
# regolare DWD, vedi GRIDS nel motore): il crop di output e' calcolato da
# DOMAIN_BBOX con ``crop_indices`` (D2 1215x746, EU 881x449, global 2879x561).
FULL_GRIDS = {
    "dwd_icon_d2": {"nx": 1215, "ny": 746, "lonMin": -3.94, "latMin": 43.18,
                    "dx": 0.02, "dy": 0.02},
    "dwd_icon_eu": {"nx": 1377, "ny": 657, "lonMin": -23.5, "latMin": 29.5,
                    "dx": 0.0625, "dy": 0.0625},
    "dwd_icon": {"nx": 2879, "ny": 1441, "lonMin": -180.0, "latMin": -90.0,
                 "dx": 0.125, "dy": 0.125},
}

# Maschera fuori-mesh D2 precalcolata (packbits 113.299 B -> zlib 2.650 B ->
# base64 ASCII 3.536 B, file di testo LF: nessuna normalizzazione EOL puo'
# toccarlo). Gap test: k=12 vicini nativi, proiezione sul piano tangente, max
# gap angolare > 179 gradi = fuori mesh. Verificata sul vecchio frame DWD del
# 30/11 (T+16): 135.877 celle marcate, tutte NaN nel vecchio file, 0 celle
# valide del vecchio file perse.
MASK_FILE = "native_icon_d2_mask.bin.gz.b64"
D2_MASK_SHAPE = (746, 1215)
D2_MASK_PACKED_SHA256 = "de87ee48e8550112af2f44dc87fc94a6f53934c7d69ff653594cb75278fe4749"
D2_GAP_THRESHOLD_DEG = 179.0

R_EARTH_KM = 6371.229

_UA = "MeteoRisk-native-icon/1.0"
_PLAN_CACHE = {}


# ---------------------------------------------------------------------------
# Identita' dominio / griglie
# ---------------------------------------------------------------------------
def is_native_domain(domain):
    """True se ``domain`` e' uno dei 3 domini DWD ICON con sorgente nativa."""
    return domain in NATIVE_DOMAINS


def source_domain(domain):
    """Nome del dominio sul bucket Open-Meteo (nativo per i 3 DWD, altrimenti
    l'id stesso). Da usare in OGNI URL S3 della sorgente; lo state/manifest
    pubblicato resta sotto l'id interno ``domain``."""
    return NATIVE_SOURCE.get(domain, domain)


def native_points(domain):
    return NATIVE_POINTS[domain]


def full_grid(domain):
    """Copia del dict della griglia completa del dominio."""
    return dict(FULL_GRIDS[domain])


def crop_indices(grid, bbox):
    """Come ``forecast_v2_engine.bbox_to_indices`` ma con epsilon sul floor.

    Serve perche' per D2 ``floor((58.08 - 43.18) / 0.02)`` in virgola mobile
    da' 744 (744.9999999999999) mentre la griglia ha 746 righe (j1 = 745):
    senza epsilon il crop D2 perderebbe l'ultima riga (1215x745 invece di
    1215x746, che e' la forma pubblicata storica). L'epsilon non cambia gli
    altri due domini (EU 881x449, global 2879x561).
    """
    lat_min, lon_min, lat_max, lon_max = bbox
    dx, dy = grid["dx"], grid["dy"]
    eps = 1e-9
    i0 = int(round((lon_min - grid["lonMin"]) / dx))
    i1 = int(math.floor((lon_max - grid["lonMin"]) / dx + eps))
    j0 = int(round((lat_min - grid["latMin"]) / dy))
    j1 = int(math.floor((lat_max - grid["latMin"]) / dy + eps))
    i0 = max(0, min(grid["nx"] - 1, i0))
    i1 = max(i0, min(grid["nx"] - 1, i1))
    j0 = max(0, min(grid["ny"] - 1, j0))
    j1 = max(j0, min(grid["ny"] - 1, j1))
    out_grid = {
        "nx": i1 - i0 + 1,
        "ny": j1 - j0 + 1,
        "lonMin": round(grid["lonMin"] + i0 * dx, 10),
        "latMin": round(grid["latMin"] + j0 * dy, 10),
        "dx": dx,
        "dy": dy,
    }
    return {"i0": i0, "i1": i1, "j0": j0, "j1": j1, "out_grid": out_grid}


def output_crs_wkt(out_grid):
    """crs_wkt REGOLARE di uscita (WGS84 + BBOX della griglia di output).

    E' la stessa forma scritta nei vecchi frame pubblicati (letture di
    ``parse_bbox``/``derive_grid`` del motore e del renderer); il crs nativo
    ``ICON Native Grid`` senza BBOX non va MAI scritto nei frame di output.
    """
    bbox = (
        out_grid["latMin"], out_grid["lonMin"],
        out_grid["latMin"] + (out_grid["ny"] - 1) * out_grid["dy"],
        out_grid["lonMin"] + (out_grid["nx"] - 1) * out_grid["dx"],
    )
    return ('GEOGCRS["WGS 84",\n'
            '    DATUM["World Geodetic System 1984",\n'
            '        ELLIPSOID["WGS 84",6378137,298.257223563]],\n'
            '    CS[ellipsoidal,2],\n'
            '        AXIS["latitude",north],\n'
            '        AXIS["longitude",east],\n'
            '        ANGLEUNIT["degree",0.0174532925199433]\n'
            '    USAGE[\n'
            '        SCOPE["grid"],\n'
            '        BBOX[%.8g,%.8g,%.8g,%.8g]]]' % bbox)


def source_grid_info(domain):
    """Descrizione della griglia SORGENTE nativa per il manifest."""
    return {
        "native_domain": NATIVE_SOURCE[domain],
        "native_points": NATIVE_POINTS[domain],
        "native_layout": "unstructured (1,N)",
        "regridding": "nearest-neighbor cKDTree (unit sphere 3D)",
    }


# ---------------------------------------------------------------------------
# Coordinate statiche (cache su disco)
# ---------------------------------------------------------------------------
def coordinates_url(domain):
    return "%s/%s/static/coordinates.om" % (S3_STATIC_BASE, NATIVE_SOURCE[domain])


def coordinates_path(domain, cache_dir, frames_cache=""):
    """Percorso locale della cache delle coordinate statiche.

    Se ``frames_cache`` e' attivo (cache persistente CI) le coordinate stanno
    in ``<frames_cache>/_native_icon/``: si scaricano una volta e sopravvivono
    al run successivo. Altrimenti in ``<cache_dir>/native_icon/`` (per-run).
    """
    name = NATIVE_SOURCE[domain] + "_coordinates.om"
    if frames_cache:
        return os.path.join(frames_cache, "_native_icon", name)
    return os.path.join(cache_dir, "native_icon", name)


def _download_file(url, dest, retries=3):
    """GET -> file atomico (.part -> replace) con retry. Ritorna True/False."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=180) as r, open(part, "wb") as fh:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    fh.write(chunk)
            os.replace(part, dest)
            return True
        except Exception:  # noqa: BLE001
            try:
                os.remove(part)
            except OSError:
                pass
            if attempt < retries:
                time.sleep(3 * attempt)
    return False


def load_coordinates(path, expected_n=None):
    """Legge ``lat`` e ``lon`` (1,N) da coordinates.om. Ritorna (lat, lon)
    float64 1D. Solleva ValueError se la forma non torna."""
    from omfiles import OmFileReader

    reader = OmFileReader.from_path(path)
    try:
        out = []
        for name in ("lat", "lon"):
            child = reader.get_child_by_name(name)
            if child is None:
                raise ValueError("coordinates.om senza child '%s'" % name)
            shp = getattr(child, "shape", None)
            if shp is None or len(shp) != 2:
                raise ValueError("child '%s' con forma inattesa: %r" % (name, shp))
            arr = child.read_array((slice(0, int(shp[0])), slice(0, int(shp[1]))))
            arr = np.asarray(arr, dtype=np.float64).ravel()
            if expected_n is not None and arr.size != int(expected_n):
                raise ValueError("child '%s': %d punti, attesi %d"
                                 % (name, arr.size, int(expected_n)))
            out.append(arr)
        return out[0], out[1]
    finally:
        reader.close()


def ensure_coordinates(domain, cache_dir, frames_cache="", download_fn=None,
                       log=print):
    """Garanisce ``coordinates.om`` in cache locale e la valida. Ritorna il
    percorso. ``download_fn(url, dest) -> bool`` e' iniettabile (il motore
    passa ``download`` con log/retry propri); default download locale."""
    dst = coordinates_path(domain, cache_dir, frames_cache)
    expected_n = NATIVE_POINTS[domain]
    if os.path.isfile(dst):
        try:
            load_coordinates(dst, expected_n)
            return dst
        except Exception as exc:  # noqa: BLE001
            log("[native] coordinate in cache non valide (%s): riscarico" % exc)
    url = coordinates_url(domain)
    t0 = time.time()
    fn = download_fn or _download_file
    ok = fn(url, dst)
    if not ok:
        raise RuntimeError("download coordinate native fallito: %s" % url)
    load_coordinates(dst, expected_n)
    log("[native] coordinate %s scaricate: %dB in %.2fs -> %s"
        % (NATIVE_SOURCE[domain], os.path.getsize(dst),
           time.time() - t0, dst))
    return dst


# ---------------------------------------------------------------------------
# Maschera D2 precalcolata
# ---------------------------------------------------------------------------
def load_d2_mask():
    """Carica la bitmap D2 fuori-mesh (bool (746,1215), True = fuori mesh)."""
    path = os.path.join(_HERE, MASK_FILE)
    with open(path, "rb") as fh:
        b64 = fh.read().strip()
    raw = zlib.decompress(base64.b64decode(b64))
    digest = hashlib.sha256(raw).hexdigest()
    if digest != D2_MASK_PACKED_SHA256:
        raise ValueError("maschera D2 corrotta: sha256 %s != %s"
                         % (digest, D2_MASK_PACKED_SHA256))
    count = D2_MASK_SHAPE[0] * D2_MASK_SHAPE[1]
    bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8), count=count)
    return bits.astype(bool).reshape(D2_MASK_SHAPE)


# ---------------------------------------------------------------------------
# Piano di regridding (nearest-neighbor su sfera unitaria)
# ---------------------------------------------------------------------------
def unit_xyz(lat, lon):
    """Vettori 3D unitari da lat/lon in gradi (float64, (N,3))."""
    la = np.deg2rad(np.asarray(lat, dtype=np.float64))
    lo = np.deg2rad(np.asarray(lon, dtype=np.float64))
    c = np.cos(la)
    return np.column_stack((c * np.cos(lo), c * np.sin(lo), np.sin(la)))


def build_plan(domain, coords_path, target_lats, target_lons, log=print):
    """Costruisce il piano nearest per ``domain`` (una volta per run).

    ``target_lats`` (ny) e ``target_lons`` (nx) sono i centri-cella del crop
    di output (da ``target_latlon`` del motore). Ritorna un dict con
    ``nearest`` (int32, ny*nx, ordine riga-major = ``meshgrid(..., indexing='ij')``
    ravel) e ``mask`` (bool (ny,nx) per D2, None per EU/global).
    """
    from scipy.spatial import cKDTree

    if not is_native_domain(domain):
        raise ValueError("dominio non nativo: %r" % (domain,))
    tlat = np.asarray(target_lats, dtype=np.float64)
    tlon = np.asarray(target_lons, dtype=np.float64)
    n_points = NATIVE_POINTS[domain]

    t0 = time.time()
    slat, slon = load_coordinates(coords_path, n_points)
    src = unit_xyz(slat, slon)
    la, lo = np.meshgrid(tlat, tlon, indexing="ij")
    shape = (int(la.shape[0]), int(la.shape[1]))
    tgt = unit_xyz(la.ravel(), lo.ravel())
    tree = cKDTree(src)
    build_s = time.time() - t0

    t1 = time.time()
    chord, nearest = tree.query(tgt, k=1, workers=-1)
    query_s = time.time() - t1
    nearest = np.asarray(nearest, dtype=np.int32)
    dist_km = 2.0 * R_EARTH_KM * np.arcsin(np.clip(chord / 2.0, 0.0, 1.0))
    d_stats = {
        "nearest_km_median": round(float(np.median(dist_km)), 3),
        "nearest_km_p95": round(float(np.percentile(dist_km, 95)), 3),
        "nearest_km_max": round(float(np.max(dist_km)), 3),
    }
    del tree, src, tgt, chord, dist_km

    mask = None
    if domain == "dwd_icon_d2":
        mask = load_d2_mask()
        if mask.shape != shape:
            raise ValueError("maschera D2 %r != griglia target %r"
                             % (mask.shape, shape))
    plan = {
        "domain": domain,
        "native_domain": NATIVE_SOURCE[domain],
        "native_points": n_points,
        "shape": shape,
        "nearest": nearest,
        "mask": mask,
        "mask_cells": int(mask.sum()) if mask is not None else 0,
        "build_s": round(build_s, 2),
        "query_s": round(query_s, 2),
    }
    plan.update(d_stats)
    log("[native] piano %s: N=%d -> %dx%d (celle %d) | KDTree %.2fs query %.2fs | "
        "nearest km mediana %.2f p95 %.2f max %.2f%s"
        % (domain, n_points, shape[0], shape[1], nearest.size, build_s,
           query_s, d_stats["nearest_km_median"], d_stats["nearest_km_p95"],
           d_stats["nearest_km_max"],
           (" | maschera D2 fuori mesh %d celle" % plan["mask_cells"])
           if mask is not None else ""))
    return plan


def get_plan(domain, coords_path, target_lats, target_lons, cache=None, log=print):
    """Piano nearest in cache di processo (chiave dominio + griglia target)."""
    tlat = np.asarray(target_lats, dtype=np.float64)
    tlon = np.asarray(target_lons, dtype=np.float64)
    key = (domain, int(tlat.size), int(tlon.size),
           round(float(tlat[0]), 6), round(float(tlon[0]), 6))
    store = _PLAN_CACHE if cache is None else cache
    plan = store.get(key)
    if plan is None:
        plan = build_plan(domain, coords_path, tlat, tlon, log=log)
        store[key] = plan
    return plan


# ---------------------------------------------------------------------------
# Lettura frame nativo locale (1,N) -> array (ny,nx) sulla griglia target
# ---------------------------------------------------------------------------
def read_native_frame(path, domain, plan, read_vars, resolve_direct_fn,
                      input_names=(), log=print):
    """Legge un frame nativo LOCALE e lo mappa sulla griglia di output.

    Ritorna un dict:
      arrays: nome -> float32 (ny,nx) (pubblicate + input risolte; maschera
              D2 applicata come NaN)
      meta:   nome -> {source_domain, source_var, derived: False} (solo
              pubblicate, come ``resolve_domain_frame``)
      ref_unix: valore dello scalare ``forecast_reference_time`` o None
      shape:  (ny, nx)
      native_arrays: numero di child array nel frame nativo
    Le derivate per-frame e i warning sono applicati dal motore con le stesse
    funzioni del percorso regolare (``derive_per_frame``/``missing_published_warnings``).
    """
    from omfiles import OmFileReader

    nearest = plan["nearest"]
    shape = plan["shape"]
    mask = plan.get("mask")
    n_points = plan["native_points"]
    input_names = frozenset(input_names)

    reader = OmFileReader.from_path(path)
    try:
        names = set()
        for i in range(reader.num_children):
            c = reader.get_child_by_index(i)
            if not c.is_scalar:
                names.add(c.name)
        ref_unix = None
        try:
            refc = reader.get_child_by_name("forecast_reference_time")
            if refc is not None:
                ref_unix = int(refc.read_scalar())
        except Exception:  # noqa: BLE001
            ref_unix = None

        arrays = {}
        meta = {}
        for rv in read_vars:
            src = resolve_direct_fn(rv, names)
            if src is None:
                continue
            child = reader.get_child_by_name(src)
            if child is None:
                continue
            shp = getattr(child, "shape", None) or ()
            if len(shp) == 2:
                raw = child.read_array((slice(0, int(shp[0])),
                                        slice(0, int(shp[1]))))
            else:
                raw = child.read_array((slice(0, int(shp[0])),))
            raw = np.asarray(raw, dtype=np.float32).ravel()
            if raw.size != n_points:
                raise ValueError(
                    "frame nativo %s: array '%s' ha %d punti, attesi %d"
                    % (os.path.basename(path), src, raw.size, n_points))
            mapped = raw[nearest].reshape(shape)
            if mask is not None:
                mapped = mapped.copy()
                mapped[mask] = np.nan
            arrays[rv["name"]] = np.ascontiguousarray(mapped, dtype=np.float32)
            if rv["name"] not in input_names:
                meta[rv["name"]] = {"source_domain": domain, "source_var": src,
                                    "derived": False}
        return {"arrays": arrays, "meta": meta, "ref_unix": ref_unix,
                "shape": shape, "native_arrays": len(names)}
    finally:
        reader.close()
