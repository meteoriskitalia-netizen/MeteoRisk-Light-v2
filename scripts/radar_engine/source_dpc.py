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
import email.utils as _email_utils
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

# 2026-12-29 — FALLBACK DI DISCOVERY SLOT DAL BUCKET WEBP DPC (SRI/VMI/SRT1).
# MISURATO il 28-29/12/2026: findLastProductByType e' rimasta ferma a
# 2026-12-28T10:10Z (SRI/VMI/ETM/SRT1; VIL 09:15Z; IR_108 21/12 23:30Z) e ogni
# variante dell'URL (cache-buster &_=) o downloadProduct per slot > 10:10Z
# risponde HTTP 503 Akamai; nel frattempo il bucket pubblico dei tile webp DPC
# pubblica regolarmente SRI/VMI/SRT1 (misurato: tile 2026-12-29 18:15Z con
# Last-Modified 18:22:24Z; il WebSocket radar-wss annuncia CAPPI/CUM alle
# 18:10Z). Il bucket webp NON consente ListObjectsV2 (misurato: HTTP 403
# AccessDenied su 4 origin, virtual-hosted e path-style) -> la discovery si fa
# con HEAD su un tile SEMPRE in copertura (z6 x=34 y=23, Italia centrale):
#   <origin>/<PROD>/<YYYY>/<MM>/<DD>/<HHMM>/6/34/23/<file>.webp
# 200 = slot pubblicato (Last-Modified = verifica), 403/404 = slot assente.
# 1 HEAD costa ~0,2-0,4 s e 0 byte di corpo (nessuna paginazione, nessun
# listing): si parte dallo slot corrente arrotondato al passo e si scende
# nella finestra di freschezza (max_age_min).
S3_TILE_ORIGINS = (
    "https://s3-prod-dpc-radar-webp-cache.s3.eu-south-1.amazonaws.com",
    "https://s3-prod-dpc-radar-webp-cache.s3.dualstack.eu-south-1.amazonaws.com",
    "https://s3.eu-south-1.amazonaws.com/s3-prod-dpc-radar-webp-cache",
    "https://s3.dualstack.eu-south-1.amazonaws.com/s3-prod-dpc-radar-webp-cache",
)
S3_TILE_FILES = {"SRI": "sri", "VMI": "vmi", "SRT1": "srt1"}
S3_TILE_PROBE_ZOOM = 6
S3_TILE_PROBE_XY = (34, 23)
S3_PROBE_TIMEOUT_S = 8.0
S3_PROBE_MAX_SLOTS = 24          # 24 slot x 5' = 120' (stessa finestra di LATEST_MAX_AGE_MIN)
S3_PROBE_DEFAULT_STEP_S = 300
S3_LM_TOLERANCE_MS = 60_000      # Last-Modified non puo' precedere lo slot di > 1 min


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


def s3_tile_path(product, slot_ms, zoom=None, x=None, y=None):
    """Path relativo al bucket webp DPC del tile di verifica per `slot_ms`.

    Forma misurata sul client (`client/nowcast-worker.js`, `sw.js` e sito
    DPC): `<PROD>/<YYYY>/<MM>/<DD>/<HHMM>/<z>/<x>/<y>/<file>.webp` con
    file = product.lower() (SRI->sri, VMI->vmi, SRT1->srt1).
    """
    dt = _dt.datetime.fromtimestamp(int(slot_ms) / 1000.0, _dt.timezone.utc)
    z = S3_TILE_PROBE_ZOOM if zoom is None else int(zoom)
    xx, yy = S3_TILE_PROBE_XY if x is None else (int(x), int(y))
    fname = S3_TILE_FILES.get(product, str(product).lower())
    return "%s/%04d/%02d/%02d/%02d%02d/%d/%d/%d/%s.webp" % (
        product, dt.year, dt.month, dt.day, dt.hour, dt.minute,
        z, xx, yy, fname)


def _parse_last_modified_ms(value):
    """Header Last-Modified (RFC 7231) -> epoch ms UTC, None se assente/illeggibile."""
    if not value:
        return None
    try:
        parsed = _email_utils.parsedate_to_datetime(str(value))
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    return int(parsed.timestamp() * 1000)


def probe_tile_slot(slot_ms, product="SRI", origins=None, timeout_s=None,
                    zoom=None, x=None, y=None):
    """HEAD sul tile deterministico di `slot_ms` -> dict.

    Ritorna {"found": bool, "status": int, "origin": str, "url": str,
             "last_modified_ms": int|None}. 403/404 = slot non pubblicato
    (S3 risponde AccessDenied anche per chiavi assenti quando ListBucket non
    e' concesso): non si provano gli altri origin, lo stato e' del bucket.
    Su errore di rete/5xx di un origin si passa al successivo; se TUTTI gli
    origin falliscono per rete/5xx solleva SourceError("s3_probe_unavailable:...")
    (assenza di risposta != slot assente).
    """
    origin_list = tuple(origins or S3_TILE_ORIGINS)
    timeout = S3_PROBE_TIMEOUT_S if timeout_s is None else max(0.5, float(timeout_s))
    rel = s3_tile_path(product, slot_ms, zoom=zoom, x=x, y=y)
    last_err = None
    for origin in origin_list:
        url = origin.rstrip("/") + "/" + rel
        req = urllib.request.Request(url, method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = int(getattr(resp, "status", 200) or 200)
                headers = resp.headers if resp is not None else {}
                lm_raw = headers.get("Last-Modified") if headers else None
                return {"found": status == 200, "status": status,
                        "origin": origin, "url": url,
                        "last_modified_ms": _parse_last_modified_ms(lm_raw),
                        "last_modified_raw": lm_raw}
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):
                return {"found": False, "status": int(exc.code),
                        "origin": origin, "url": url,
                        "last_modified_ms": None, "last_modified_raw": None}
            last_err = "s3_probe_http_%d" % int(exc.code)
            continue
        except (urllib.error.URLError, TimeoutError, OSError,
                http.client.HTTPException) as exc:
            last_err = "s3_probe_network:%s" % exc.__class__.__name__
            continue
    raise models.SourceError(last_err or "s3_probe_unavailable")


def discover_latest_slot_via_s3(product="SRI", now_ms=None, max_age_min=None,
                                step_s=None, max_probes=None, origins=None,
                                timeout_s=None, zoom=None, x=None, y=None,
                                probe=None):
    """Discovery dello slot recente dal bucket webp DPC (fallback all'API HTTP).

    Ordine: dal piu' recente (`now` arrotondato per difetto al passo) verso il
    passato, al massimo `max_probes` slot e mai oltre `max_age_min` minuti da
    `now`. Primo HEAD 200 con Last-Modified valido (>= slot - 60 s; un oggetto
    scritto prima dello slot non e' una prova credibile) = slot corrente.
    Solleva SourceError("s3_fallback_no_fresh_slot:...") se nessuno slot nella
    finestra risponde 200. Il tempo restituito e' lo slot del path del tile,
    validato contro l'orologio (mai inventato dall'orologio).
    """
    if product not in S3_TILE_FILES:
        raise models.SourceError("s3_fallback_unsupported_product:%s" % product)
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    max_age = LATEST_MAX_AGE_MIN if max_age_min is None else float(max_age_min)
    step = int(step_s or S3_PROBE_DEFAULT_STEP_S)
    limit = int(S3_PROBE_MAX_SLOTS if max_probes is None else max_probes)
    step_ms = step * 1000
    floor_ms = round_down_to_step(now, step)
    probe_fn = probe or probe_tile_slot
    probes = 0
    last_reject = None
    for k in range(max(0, limit)):
        cand = floor_ms - k * step_ms
        if max_age > 0 and (now - cand) / 60000.0 > max_age:
            break
        res = probe_fn(cand, product=product, origins=origins,
                       timeout_s=timeout_s, zoom=zoom, x=x, y=y)
        probes += 1
        if not res or not res.get("found"):
            continue
        lm_ms = res.get("last_modified_ms")
        if lm_ms is not None and int(lm_ms) < cand - S3_LM_TOLERANCE_MS:
            last_reject = ("last_modified_before_slot:%s" %
                           _iso_utc_ms(lm_ms))
            continue
        return {
            "time_ms": int(cand),
            "period_s": step,
            "source": "s3_tile_probe",
            "origin": res.get("origin"),
            "url": res.get("url"),
            "last_modified_ms": lm_ms,
            "probes": probes,
            "slot_age_min": round((now - cand) / 60000.0, 2),
        }
    raise models.SourceError(
        "s3_fallback_no_fresh_slot:%s probes=%d%s" % (
            product, probes,
            (" " + last_reject) if last_reject else ""))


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
                       retry_wait_s=None, now_ms=None, sleeper=None,
                       s3_fallback=None, s3_timeout_s=None,
                       s3_max_probes=None, s3_origins=None):
    """findLastProductByType -> ProductInfo (tempo EPOCH ms + periodo ISO-8601).

    Ordine (2026-12-29):
      1) HTTP `findLastProductByType` (primaria) con cache-buster `&_=` sui
         retry; se l'ancora e' fresca si usa quella;
      2) se DOPO tutti i tentativi HTTP l'ancora e' stale/errore, e il
         prodotto ha un tile webp pubblico (SRI/VMI/SRT1), si prova la
         discovery dal bucket webp DPC (`discover_latest_slot_via_s3`:
         HEAD sul tile deterministico, Last-Modified come verifica). Il
         ProductInfo ritornato porta `source="s3_tile_probe"`,
         `http_fallback_reason=...`, `s3_last_modified_ms`, `s3_probes`;
      3) se anche il fallback non trova uno slot fresco valido -> SourceError
         con la concatenazione dei motivi (stale, ultimo errore HTTP, S3).

    Solleva SourceError se il prodotto non esiste / API non risponde / nessuna
    delle fonti da' un'ancora fresca (piu' recente di `max_age_min`).

    Il tempo restituito e' quello REALE del prodotto radar (mai orologio di
    sistema per inventarlo). L'orologio serve SOLO come controllo di
    freschezza: l'API DPC (dietro Akamai) puo' restituire dalla cache una
    risposta ferma a giorni prima (24-27/12) oppure 503 sull'URL non in cache
    (28-29/12: ancora ferma a 2026-12-28T10:10Z). Con `max_age_min <= 0` il
    controllo e' disattivato (test/replay). `s3_fallback=False` disattiva (2);
    default: attivo solo per i prodotti in S3_TILE_FILES.
    """
    base = api_base or "https://radar-api.protezionecivile.it"
    attempts = max(1, int(LATEST_RETRIES if retries is None else retries))
    wait_s = max(0.0, float(LATEST_RETRY_WAIT_S
                            if retry_wait_s is None else retry_wait_s))
    wait_fn = sleeper or time.sleep
    max_age = (LATEST_MAX_AGE_MIN if max_age_min is None
               else float(max_age_min))
    now = int(time.time() * 1000) if now_ms is None else int(now_ms)
    use_s3 = ((product_type in S3_TILE_FILES) if s3_fallback is None
              else bool(s3_fallback))
    last_err = None
    stale_err = None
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
            stale_err = models.SourceError(
                "stale_latest_product:%s (age %.1f min > %.1f)"
                % (_iso_utc_ms(info.time_ms), age_min, max_age))
            last_err = stale_err
            if attempt + 1 < attempts and wait_s > 0:
                wait_fn(wait_s * (attempt + 1))
            continue
        info.source = "http_findLastProductByType"
        info.http_fallback_reason = None
        return info

    if use_s3:
        http_reason = ("http_stale" if stale_err is not None
                       else str(last_err or "http_error"))
        try:
            disc = discover_latest_slot_via_s3(
                product_type, now_ms=now, max_age_min=max_age,
                step_s=None, max_probes=s3_max_probes,
                origins=s3_origins, timeout_s=s3_timeout_s)
        except models.SourceError as s3_exc:
            parts = []
            if stale_err is not None and str(stale_err) not in parts:
                parts.append(str(stale_err))
            if last_err is not None and str(last_err) not in parts:
                parts.append(str(last_err))
            if not parts:
                parts.append("latest_product_unavailable")
            parts.append("s3_fallback:%s" % s3_exc)
            raise models.SourceError(" | ".join(parts)) from None
        info = models.ProductInfo(product_type, disc["time_ms"],
                                  disc["period_s"])
        info.source = "s3_tile_probe"
        info.http_fallback_reason = http_reason
        info.s3_origin = disc.get("origin")
        info.s3_url = disc.get("url")
        info.s3_last_modified_ms = disc.get("last_modified_ms")
        info.s3_probes = disc.get("probes")
        print(
            "[INFO] source_dpc: latest %s slot %s from s3_tile_probe "
            "(source: s3_tile_probe, reason: %s, probes=%s, "
            "last_modified=%s, origin=%s)"
            % (product_type, _iso_utc_ms(disc["time_ms"]), http_reason,
               disc.get("probes"),
               _iso_utc_ms(disc["last_modified_ms"])
               if disc.get("last_modified_ms") is not None else "n/a",
               disc.get("origin")))
        return info

    parts = []
    if stale_err is not None and str(stale_err) not in parts:
        parts.append(str(stale_err))
    if last_err is not None and str(last_err) not in parts:
        parts.append(str(last_err))
    raise models.SourceError(" | ".join(parts) if parts
                             else "latest_product_unavailable")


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