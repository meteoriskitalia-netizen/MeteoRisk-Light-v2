#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — source_dpc.py

UNICO modulo che conosce l'infrastruttura Radar-DPC (endpoint REST, formati di
richiesta/risposta, pre-signed URL, codice prodotto). Il resto del motore è
indipendente dalla sorgente e lavora su oggetti astratti (ProductInfo, RasterData).

Riferimenti (documentazione ufficiale DPC, v. docs/RADAR_SOURCE_VERIFICATION.md):
  GET  /findLastProductByType?type=<PROD>   -> {lastProducts:[{productType,time,period}]}
  POST /downloadProduct {productType, productDate} -> {bucket,key,url,expiresSeconds}
  Parametro `origin` richiesto (sicurezza); CORS abilitato.
Solo VMI (dBZ Float32) è usato in Fase 1. WebSocket NON implementato (by design,
Fase 1 = polling findLastProductByType).
"""

import datetime as _dt
import http.client
import json
import os
import re
import struct
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from . import models

KEY_FILENAME_RE = re.compile(
    r"(?P<day>\d{2})-(?P<month>\d{2})-(?P<year>\d{4})-(?P<hh>\d{2})-(?P<mm>\d{2})\.tif$"
)

_CT_JSON = {"Content-Type": "application/json"}

# 2026-12-28 — CACHE STALE DI findLastProductByType (misurato il 24-27/12/2026).
# L'API DPC e' dietro Akamai: in ~38% dei run di radar-engine (52/137 il 27/12,
# 58/144 il 26/12, 34/75 il 24/12) ha restituito un timestamp FERMO a giorni
# prima (2026-12-14T21:10Z per VMI, 2026-12-15T06:00Z per SRI, in un caso
# 2026-12-22T01:35Z). Il motore pianificava 18 slot su quell'ancora vecchia,
# tutti non scaricabili (S3 5xx/errore), e usciva rc 4; il gate del nowcast
# diceva needed=false (source_slot 21:30 >= 15/12) e restava fermo.
# Qui l'ancora si VALIDA contro l'orologio SOLO come controllo di freschezza
# (mai per inventare lo slot: il timestamp resta quello dell'API) e si ritenta
# con `Cache-Control: no-cache` + cache-buster `&_=<epoch_ms>` sull'URL.
LATEST_MAX_AGE_MIN = 120.0
LATEST_RETRIES = 3
LATEST_RETRY_WAIT_S = 1.0


def _iso_utc_ms(ms):
    return _dt.datetime.fromtimestamp(
        int(ms) / 1000.0, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _http_bytes(url, timeout_s, headers=None, method="GET", body=None):
    """GET/POST -> byte del corpo. Solleva SourceError su errori HTTP/rete."""
    req = urllib.request.Request(url, method=method, headers=headers or {})
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        req.add_header("Content-Type", "application/json")
        req.data = payload
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise models.SourceError("not_found") from exc
        raise models.SourceError(f"http_{exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError,
            http.client.HTTPException) as exc:
        raise models.SourceError(f"network:{exc.__class__.__name__}") from exc


def _http_json(url, timeout_s, headers=None, method="GET", body=None):
    """GET/POST JSON con urllib (stdlib). Solleva SourceError su errori HTTP/rete."""
    raw = _http_bytes(url, timeout_s, headers, method, body)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise models.SourceError("invalid_json") from exc


# Codici/messaggi che significano "prodotto non ancora pubblicato, riprova":
# misurato il 2026-10-23 — un POST su uno slot non ancora pubblicato risponde
# HTTP 500 con corpo S3 ("HeadObject ... Forbidden"), NON 404. Trattarlo come
# "assente definitivo" perderebbe ogni slot corrente.
_NOT_PUBLISHED_PREFIXES = ("http_500", "http_502", "http_503", "http_504")


def is_not_published_error(exc):
    """True se l'errore puo' significare 'non ancora pubblicato' (5xx/404)."""
    msg = str(exc)
    return msg == "not_found" or msg.startswith(_NOT_PUBLISHED_PREFIXES)


def is_transient_error(exc):
    """True per errori transitori (rete, 5xx, download): vale un nuovo tentativo."""
    msg = str(exc)
    return (is_not_published_error(exc) or msg.startswith("network:")
            or msg.startswith("download_failed"))


def parse_iso_period(period):
    """ISO-8601 duration 'PT5M'/'PT1H' -> secondi interi (solo minuti/ore)."""
    if not period:
        raise models.SourceError("missing_period")
    m = re.fullmatch(r"PT(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?", period)
    if not m:
        raise models.SourceError(f"unsupported_period:{period}")
    h = int(m.group("h") or 0)
    mins = int(m.group("m") or 0)
    if h and mins:
        raise models.SourceError(f"unsupported_period:{period}")
    return (h * 60 + mins) * 60


def round_down_to_step(ts_ms, step_s):
    return (ts_ms // (step_s * 1000)) * (step_s * 1000)


def _parse_latest_payload(data, product_type):
    """(productType, time, period) -> ProductInfo. Solleva SourceError."""
    items = (data or {}).get("lastProducts") or []
    if not items:
        raise models.SourceError("no_product")
    first = items[0]
    period_s = parse_iso_period(first.get("period"))
    raw_time = first.get("time")
    if raw_time is None:
        raise models.SourceError("missing_product_time")
    try:
        time_ms = int(raw_time)
    except (TypeError, ValueError) as exc:
        raise models.SourceError(
            f"invalid_product_time:{raw_time!r}") from exc
    return models.ProductInfo(
        product_type=first.get("productType") or product_type,
        time_ms=time_ms,
        period_s=period_s,
    )


def get_latest_product(product_type="VMI", api_base=None, origin=None,
                       timeout_s=30, max_age_min=None, retries=None,
                       retry_wait_s=None, now_ms=None, sleeper=None):
    """findLastProductByType -> ProductInfo (tempo EPOCH ms + periodo ISO-8601).

    Solleva SourceError se il prodotto non esiste / API non risponde / l'unica
    risposta ottenuta e' un'ancora STALE (piu' vecchia di `max_age_min`).

    Il tempo restituito e' quello REALE del prodotto radar (mai orologio di
    sistema per inventarlo). L'orologio serve SOLO come controllo di
    freschezza: l'API DPC (dietro Akamai) puo' restituire dalla cache una
    risposta ferma a giorni prima; in quel caso si ritenta (max `retries`
    tentativi, attesa crescente `retry_wait_s * attempt`) con header
    no-cache e cache-buster `&_=<epoch_ms>` che cambia la chiave di cache.
    Con `max_age_min <= 0` il controllo e' disattivato (test/replay).
    """
    base = api_base or "https://radar-api.protezionecivile.it"
    attempts = max(1, int(LATEST_RETRIES if retries is None else retries))
    wait_s = max(0.0, float(LATEST_RETRY_WAIT_S
                            if retry_wait_s is None else retry_wait_s))
    wait_fn = sleeper or time.sleep
    max_age = (LATEST_MAX_AGE_MIN if max_age_min is None
               else float(max_age_min))
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    last_err = None
    for attempt in range(attempts):
        url = f"{base}/findLastProductByType?type={urllib.parse.quote(product_type)}"
        if attempt:
            url += "&_=%d" % (now + attempt * 1000
                              + int(time.time() * 1000) % 1000)
        headers = {"Accept": "application/json",
                   "Cache-Control": "no-cache", "Pragma": "no-cache"}
        if origin:
            headers["Origin"] = origin
        try:
            data = _http_json(url, timeout_s, headers, method="GET")
            info = _parse_latest_payload(data, product_type)
        except models.SourceError as exc:
            last_err = exc
            if attempt + 1 < attempts and wait_s > 0:
                wait_fn(wait_s * (attempt + 1))
            continue
        age_min = (now - info.time_ms) / 60000.0
        if max_age > 0 and age_min > max_age:
            last_err = models.SourceError(
                "stale_latest_product:%s (age %.1f min > %.1f)"
                % (_iso_utc_ms(info.time_ms), age_min, max_age))
            if attempt + 1 < attempts and wait_s > 0:
                wait_fn(wait_s * (attempt + 1))
            continue
        return info
    raise last_err or models.SourceError("latest_product_unavailable")


def _is_transient_post_error(exc):
    """True per 5xx/errore di rete sul POST /downloadProduct.

    404 (`not_found`) NON e' transitorio: uno slot assente e' un buco certo.
    """
    msg = str(exc)
    return msg.startswith(("http_500", "http_502", "http_503", "http_504",
                           "network:"))


def download_product(product_info, api_base=None, origin=None, timeout_s=30,
                     download_timeout_s=60, retries=2, retry_wait_s=0.5,
                     sleeper=None):
    """POST /downloadProduct -> (s3_key, bytes). Orientato ai prodotti VMI-like.

    Scarica subito la pre-signed URL (validità osservata ~300 s). Ogni
    tentativo e' un ciclo POST -> GET: su errore transitorio del POST (5xx/rete)
    o del download si riottiene una NUOVA URL pre-firmata e si riscarica, con
    attesa breve (`retry_wait_s * attempt`). Prima il POST non veniva mai
    ritentato e il GET riprovava la stessa URL. Solleva SourceError; il
    messaggio del download include lo status HTTP (`download_failed:http_503`)
    per la diagnosi."""
    base = api_base or "https://radar-api.protezionecivile.it"
    url = f"{base}/downloadProduct"
    headers = {"Accept": "*/*", "Origin": origin} if origin else {"Accept": "*/*"}
    body = {
        "productType": product_info.product_type,
        "productDate": int(product_info.time_ms),
    }
    attempts = 1 + max(0, int(retries))
    wait_s = max(0.0, float(retry_wait_s or 0.0))
    wait_fn = sleeper or time.sleep
    last_err = None
    for attempt in range(attempts):
        if attempt and wait_s > 0:
            wait_fn(wait_s * attempt)
        try:
            resp = _http_json(url, timeout_s, headers, method="POST", body=body)
        except models.SourceError as exc:
            last_err = exc
            if _is_transient_post_error(exc):
                continue
            raise
        s3_url = resp.get("url")
        s3_key = resp.get("key")
        if not s3_url or not s3_key:
            raise models.SourceError("missing_presigned_url")
        try:
            req = urllib.request.Request(s3_url, method="GET")
            with urllib.request.urlopen(req, timeout=download_timeout_s) as rr:
                content = rr.read()
            return s3_key, content
        except urllib.error.HTTPError as exc:
            last_err = models.SourceError(f"download_failed:http_{exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError,
                http.client.HTTPException) as exc:
            last_err = models.SourceError(
                f"download_failed:{exc.__class__.__name__}")
    raise last_err or models.SourceError("download_failed:unknown")


def download_product_payload(product_type, time_ms, api_base=None, origin=None,
                             timeout_s=30, download_timeout_s=60, retries=2):
    """POST /downloadProduct -> corpo GREZZO (bytes), senza interpretarlo.

    Perche' esiste (MISURATO il 2026-12-01): il prodotto HRD non e' un GeoTIFF
    ma uno **ZIP in base64** e il corpo ha `Content-Type: application/zip`.
    `_http_json` / `download_product` fallirebbero sul JSON.

    Se l'API risponde JSON con una URL pre-firmata (comportamento dei prodotti
    VMI-like) il corpo viene scaricato e ritornato; altrimenti si ritorna il
    corpo cosi' com'e' (e' `hrd.parse_hrd_zip` a decodificare base64/ZIP).
    Solleva `models.SourceError` su errori HTTP/rete/download."""
    base = api_base or "https://radar-api.protezionecivile.it"
    url = f"{base}/downloadProduct"
    headers = {"Accept": "*/*", "Origin": origin} if origin else {"Accept": "*/*"}
    body = {"productType": str(product_type), "productDate": int(time_ms)}
    raw = _http_bytes(url, timeout_s, headers, method="POST", body=body)
    stripped = raw.strip()
    if stripped[:1] == b"{":
        try:
            data = json.loads(stripped.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
        s3_url = (data or {}).get("url") if isinstance(data, dict) else None
        if s3_url:
            last_err = None
            for _attempt in range(1 + retries):
                try:
                    req = urllib.request.Request(s3_url, method="GET")
                    with urllib.request.urlopen(
                            req, timeout=download_timeout_s) as rr:
                        return rr.read()
                except (urllib.error.URLError, TimeoutError, OSError,
                        http.client.HTTPException) as exc:
                    last_err = exc
            raise models.SourceError(
                f"download_failed:{last_err.__class__.__name__}")
    return raw


def parse_key_timestamp(s3_key):
    """Estrae il timestamp REALE del prodotto dal nome file (DD-MM-YYYY-HH-MM.tif).

    ValueError se il nome non è del formato atteso (mai inventare time)."""
    name = os.path.basename(s3_key)
    m = KEY_FILENAME_RE.search(name)
    if not m:
        raise ValueError(f"unparseable_product_key:{name}")
    dt = _dt.datetime(int(m.group("year")), int(m.group("month")),
                      int(m.group("day")), int(m.group("hh")), int(m.group("mm")),
                      tzinfo=_dt.timezone.utc)
    return int(dt.timestamp() * 1000)


def validate_download(path):
    """Valida il file scaricato (magic TIFF + apertura raster) PRIMA del uso.

    Ritorna (rows, cols, dtype, bands). Solleva ValidationError."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
    except OSError as exc:
        raise models.ValidationError(f"unreadable:{exc}") from exc
    if len(head) < 8 or head[:4] not in (b"II*\x00", b"MM\x00*"):
        raise models.ValidationError("not_a_tiff")
    try:
        import rasterio
    except ImportError as exc:  # pragma: no cover
        raise models.ValidationError("rasterio_missing") from exc
    try:
        with rasterio.open(path) as ds:
            rows, cols = ds.height, ds.width
            dtype = ds.dtypes[0] if ds.count else "?"
            bands = ds.count
    except Exception as exc:
        raise models.ValidationError(f"raster_corrupted:{exc}") from exc
    if bands != 1 or dtype != "float32":
        raise models.ValidationError(f"unsupported_raster:bands={bands},dtype={dtype}")
    return rows, cols, dtype, bands