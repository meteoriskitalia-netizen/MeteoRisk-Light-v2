#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Satellite Engine (satellite_engine.py): scarica i frame satellitari EUMETSAT
(WMS view.eumetsat.int) e mantiene una finestra rolling di 25 slot per sorgente
(2 ore a passo di 5 minuti) in satellite/<sourceId>/<slotISO>.webp.

I frame GetMap (PNG) vengono ri-codificati in WebP (quality 80, method 6) con
risoluzione INVARIATA rispetto alla GetMap (Europa 2048px dal 2026-11-24, Italia
1024px): stessa identita' del frame, dimensioni su disco/Pages molto piu' piccole.
I vecchi frame PNG gia' presenti su disco vengono migrati localmente senza nuove
richieste al WMS.

Faithful port della logica dell'app (mri-light-1.2.3.1.html):
  - buildEumetsatLiveGetMap: GetMap EPSG:3857 su SATELLITE_EUROPE_BOUNDS
    [[22,-28],[72,55]] (width FRAME_WIDTH = 2048, height proporzionale, stessa
    sequenza di parametri layers/styles/format/transparent/version/time/width/height/srs/bbox);
  - frame Italia: stessa formula su SATELLITE_ITALY_BOUNDS [[36.5,6.6],[47.2,18.8]]
    con ITALY_FRAME_WIDTH = 1024;
  - buildSyncTimeline + EUMETSAT_DATA_LAG_MS: time = ora corrente - 15 minuti,
    floor a 5 minuti (setUTCMinutes(floor(m/5)*5, 0, 0)), formato .000Z.

6 sorgenti: 3 Europa (2048px, ~4,2 MP per frame) + 3 Italia (1024px, ~1,3 MP
per frame).

Backfill: ogni run scarica tutti gli slot mancanti della finestra di 2 ore
(25 slot x 6 sorgenti), dallo slot corrente al piu' vecchio, su MAX_WORKERS
thread paralleli:
  - 0 richieste se la finestra e' gia' tutta presente e valida;
  - steady-state 0-6 richieste (0 con la finestra piena, fino a 6 quando manca
    solo lo slot corrente);
  - fino a 150 richieste al primo run (25 slot x 6 sorgenti).

Output:
  satellite/<sourceId>/<slotISO>.webp  slotISO = 2026-10-06T19-45-00Z
  satellite/manifest.json              generated_at + slot + sorgenti -> slot ISO
  - idempotente: frame gia' presente e valido -> skip (nessun download);
  - pruning: restano solo gli ultimi 25 slot per sorgente, i non-WebP sono
    rimossi (come anche i .png legacy una volta migrati);
  - il download e' indipendente per sorgente (un errore NON blocca le altre);
  - i fallimenti sugli slot di backfill sono loggati e conteggiati ma non
    influenzano l'exit code (uno slot storico morto non fa fallire la run).

Exit codes (valutati sullo slot corrente):
   0 = tutte e 6 le sorgenti dello slot corrente scaricate o gia' presenti
   3 = degradato: sullo slot corrente almeno una sorgente OK e almeno una in errore
   4 = errore: sullo slot corrente nessuna sorgente disponibile (run visibilmente
       fallita)
"""

import argparse
import datetime as _dt
import hashlib
import io
import json
import math
import os
import random
import re
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
from quality import status_contract as _status_contract  # noqa: E402
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

WMS_ENDPOINT = "https://view.eumetsat.int/geoserver/wms"
EU_WEST, EU_EAST = -28.0, 55.0
EU_SOUTH, EU_NORTH = 22.0, 72.0
IT_WEST, IT_EAST = 6.6, 18.8
IT_SOUTH, IT_NORTH = 36.5, 47.2
WORLD_M = 40075016.685578488
# Risoluzione Europa. 2026-11-24 - 1024 -> 2048: il client chiedeva GIA' 2048 px in
# WMS e la serie statica (static-first) consegnava 1024, cioe' la vista ampia aveva
# la STESSA larghezza dell'Italia (12,2 gradi su 1024 px = 1,33 km/px contro 83
# gradi su 1024 px = 9,02 km/px di proiezione, ~6,2 km/px al suolo a 47N).
# MISURATO il 2026-11-24 sulla WMS reale (ir105_hrfi, GetMap 83 gradi, PNG):
#   1024 px = 362.578 B / 3,1 s; 1600 px = 963.023 B / 8,8 s;
#   2048 px = 1.275.498 B / 10,4 s; 4096 px = 4.320.988 B / 17,5 s (risponde).
# 2048 porta la serie statica a 3,80 km/px di proiezione (2,45 km/px al suolo a 50N)
# e coincide con EUMETSAT_FRAME_WIDTH del client: nessun doppio regime.
# Costo: il commento storico del 2026-10-26 misurava 25 slot x 6 sorgenti = 6031 s a
# 2048; qui solo le 3 sorgenti Europa salgono a 2048 (l'Italia resta 1024), quindi il
# backfill completo resta ben dentro la finestra e in steady-state si scarica UN solo
# slot per sorgente a run (max ~166 s per rgb_geocolour, sotto la cadenza di 10 min).
FRAME_WIDTH = 2048
ITALY_FRAME_WIDTH = 1024
SOURCES = {
    "eumetsat_italy":           {"layer": "mtg_fd:ir105_hrfi",   "bounds": (IT_WEST, IT_EAST, IT_SOUTH, IT_NORTH), "width": ITALY_FRAME_WIDTH},
    "eumetsat_airmass_italy":   {"layer": "msg_fes:rgb_airmass", "bounds": (IT_WEST, IT_EAST, IT_SOUTH, IT_NORTH), "width": ITALY_FRAME_WIDTH},
    "eumetsat_geocolour_italy": {"layer": "mtg_fd:rgb_geocolour","bounds": (IT_WEST, IT_EAST, IT_SOUTH, IT_NORTH), "width": ITALY_FRAME_WIDTH},
    "eumetsat":                 {"layer": "mtg_fd:ir105_hrfi",   "bounds": (EU_WEST, EU_EAST, EU_SOUTH, EU_NORTH), "width": FRAME_WIDTH},
    "eumetsat_airmass":         {"layer": "msg_fes:rgb_airmass", "bounds": (EU_WEST, EU_EAST, EU_SOUTH, EU_NORTH), "width": FRAME_WIDTH},
    "eumetsat_geocolour":       {"layer": "mtg_fd:rgb_geocolour","bounds": (EU_WEST, EU_EAST, EU_SOUTH, EU_NORTH), "width": FRAME_WIDTH},
}
EUMETSAT_DATA_LAG_MS = 15 * 60 * 1000
SLOT_MINUTES = 5
WINDOW_SLOTS = 25
SLOT_STEP_S = SLOT_MINUTES * 60
HTTP_TIMEOUT_S = 60
RETRY_ATTEMPTS = 4
RETRY_BACKOFF_BASE_S = 5.0
RETRY_JITTER_MAX_S = 1.5
# 8 thread: la WMS regge (4 gia' usati senza throttling osservato) e con 4
# il backfill completo a 1024 px resta sopra i 10 minuti.
MAX_WORKERS = 8
USER_AGENT = common.APP_NAME + "/satellite-engine (non-commercial)"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
EXT = ".webp"
WEBP_MAGIC = b"RIFF"
WEBP_HEADER = b"WEBP"
# Qualita'/costo della ri-codifica: quality 80 + method 6 (il piu' lento e'
# compresso di Pillow) - i frame restano a risoluzione piena.
WEBP_QUALITY = 80
WEBP_METHOD = 6

# 1.3.0.45 — AFA (MTG-I LI) come sorgente AUSILIARIA: NON entra in SOURCES.
# Le 6 sorgenti restano 6, `failed = len(SOURCES) - ok` e l'exit code restano
# invariati: un fallimento AFA non puo' far arrossire la run. Il WMS resta
# lato workflow (qui), il client legge solo i WebP pubblicati dal manifest.
AFA_SOURCE_ID = "afa"
AFA_LAYER = "mtg_fd:li_afa"
AFA_LICENSE = "CC BY 4.0"
AFA_TOLERANCE_MIN = 10  # documentale: il client accetta lo slot entro 10 minuti

_LOG_LOCK = threading.Lock()


def _log(msg):
    """print con lock: i download girano su thread concorrenti."""
    with _LOG_LOCK:
        print(msg)


def compute_slot(now=None):
    """Slot corrente: ora - EUMETSAT_DATA_LAG_MS, floor a 5 minuti UTC
    (buildSyncTimeline: setUTCMinutes(Math.floor(m/5)*5, 0, 0))."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    lagged = now - _dt.timedelta(milliseconds=EUMETSAT_DATA_LAG_MS)
    epoch = int(lagged.timestamp())
    epoch -= epoch % SLOT_STEP_S
    return _dt.datetime.fromtimestamp(epoch, tz=_dt.timezone.utc)


def window_slots(slot):
    """Finestra di WINDOW_SLOTS slot: dal corrente indietro di SLOT_STEP_S
    (slot corrente per primo, poi dal piu' recente al piu' vecchio)."""
    return [slot - _dt.timedelta(seconds=SLOT_STEP_S * i)
            for i in range(WINDOW_SLOTS)]


def slot_name(slot):
    """Nome filesystem-safe, identico per tutte le sorgenti (frame allineati)."""
    return slot.strftime("%Y-%m-%dT%H-%M-%SZ")


def slot_time(slot):
    return slot.strftime("%Y-%m-%dT%H:%M:%S") + ".000Z"


def _q(value):
    return urllib.parse.quote(value, safe="!*'()")


def build_getmap_url(layer, iso, width=FRAME_WIDTH, bounds=None):
    if bounds is None:
        bounds = (EU_WEST, EU_EAST, EU_SOUTH, EU_NORTH)
    west, east, south, north = bounds
    x0 = (west / 360.0) * WORLD_M
    x1 = (east / 360.0) * WORLD_M
    radius = WORLD_M / (2.0 * math.pi)
    y0 = radius * math.log(math.tan(math.pi / 4.0 + south * math.pi / 360.0))
    y1 = radius * math.log(math.tan(math.pi / 4.0 + north * math.pi / 360.0))
    height = max(64, int(round(width * (y1 - y0) / (x1 - x0))))
    bbox = ",".join(repr(v) for v in (x0, y0, x1, y1))
    return (WMS_ENDPOINT + "?&service=WMS&request=GetMap"
            + "&layers=" + _q(layer)
            + "&styles="
            + "&format=" + _q("image/png")
            + "&transparent=true&version=1.1.0"
            + "&time=" + _q(iso)
            + "&width=" + str(width) + "&height=" + str(height)
            + "&srs=" + _q("EPSG:3857")
            + "&bbox=" + bbox)


def is_png(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(8) == PNG_MAGIC
    except OSError:
        return False


# L5: la validazione è BEST-EFFORT su magic bytes (12-byte header), NON un
# decode completo: è un guard rapido per decidere se scaricare/saltare uno
# slot. Un file webp reale ma con header inatteso non esiste in pratica dai
# server DPC/GWC (sempre RIFF..WEBP); al massimo si scarica di nuovo inutilmente.
def is_webp(body):
    """True se `body` (bytes) e' un WebP: RIFF in testa e 'WEBP' in byte 8:11."""
    return (len(body) >= 12 and body[:4] == WEBP_MAGIC
            and body[8:12] == WEBP_HEADER)


def is_webp_file(path):
    """is_webp su file su disco (header di 12 byte); False se illeggibile."""
    try:
        with open(path, "rb") as fh:
            return is_webp(fh.read(12))
    except OSError:
        return False


def png_to_webp(body):
    """Ri-codifica un PNG (bytes) in WebP (bytes), risoluzione INVARIATA.

    Niente ridimensionamento: si conservano le dimensioni originali del frame
    (Europa 2048px, Italia 1024px). La palette va preservata convertendo in
    RGBA quando c'e' trasparenza (P con transparency, LA, RGBA), altrimenti in
    RGB (o lasciando RGB gia' pronto per l'encode).
    """
    with Image.open(io.BytesIO(body)) as src:
        if src.mode in ("RGBA", "LA") or (src.mode == "P" and "transparency" in src.info):
            image = src.convert("RGBA")
        elif src.mode != "RGB":
            image = src.convert("RGB")
        else:
            image = src
        out = io.BytesIO()
        image.save(out, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)
    return out.getvalue()


# ---------------------------------------------------------------------------
# 1.3.0.55 — AFA CON CROCETTE (texture di lettura, server-side)
# ---------------------------------------------------------------------------
# Il giallo pallido dell'area a emissione ottica si confonde con il giallo delle
# precipitazioni. Prima della conversione in WebP si sovrappone una texture di
# CROCETTE scure (non fulmini: le crocette sono una texture di lettura, non la
# posizione delle scariche) sui SOLI pixel attivi:
#   - l'alpha del frame non cambia MAI (fuori dalla macchia resta 0, dentro resta
#     quello originale), quindi afa_frame_stats continua a contare gli stessi
#     pixel attivi e i buchi non vengono riempiti;
#   - cambia solo l'RGB dei pixel dove la crocetta cade DENTRO la macchia
#     (~78% verso (20,25,45), cioe' resta leggibile a opacita' 0,85);
#   - PIL puro (ImageDraw + Image.composite): nessuna nuova dipendenza.
AFA_TEXTURE_VERSION = 1
AFA_TEXTURE_STEP_PX = 14        # passo della griglia di crocette
AFA_TEXTURE_ARM_PX = 3          # braccio: croce di 7 px (x-3..x+3)
AFA_TEXTURE_WIDTH_PX = 2        # spessore del tratto
AFA_TEXTURE_COLOR = (20, 25, 45)
AFA_TEXTURE_ALPHA = 200         # opacita' del tratto (0-255) prima del blend


def apply_afa_texture(image):
    """Sovrappone le crocette ai soli pixel attivi (alpha>0) e ritorna RGBA.

    `image` puo' essere in qualunque modalita' Pillow: viene convertita in RGBA.
    L'alpha del risultato e' ESATTAMENTE quello in ingresso (putalpha finale):
    la texture non aggiunge pixel attivi e non toglie quelli esistenti.
    """
    img = image.convert("RGBA")
    w, h = img.size
    if w == 0 or h == 0:
        return img
    alpha = img.getchannel("A")
    active = alpha.point(lambda a: 255 if a > 0 else 0)
    overlay = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(overlay)
    half = AFA_TEXTURE_ARM_PX
    start = AFA_TEXTURE_STEP_PX // 2
    for x in range(start, w, AFA_TEXTURE_STEP_PX):
        for y in range(start, h, AFA_TEXTURE_STEP_PX):
            draw.line([(x - half, y), (x + half, y)],
                      fill=AFA_TEXTURE_ALPHA, width=AFA_TEXTURE_WIDTH_PX)
            draw.line([(x, y - half), (x, y + half)],
                      fill=AFA_TEXTURE_ALPHA, width=AFA_TEXTURE_WIDTH_PX)
    # Fuori dalla macchia l'overlay vale 0: nessun pixel trasparente viene toccato.
    overlay = ImageChops.multiply(overlay, active)
    if overlay.getbbox() is None:
        return img
    dark = Image.new("RGB", (w, h), AFA_TEXTURE_COLOR)
    blended = Image.composite(dark, img.convert("RGB"), overlay)
    out = blended.convert("RGBA")
    out.putalpha(alpha)  # alpha invariato, pixel per pixel
    return out


def afa_to_webp(body):
    """Ri-codifica un frame AFA (PNG o WebP) in WebP applicando la texture."""
    with Image.open(io.BytesIO(body)) as src:
        textured = apply_afa_texture(src)
    out = io.BytesIO()
    textured.save(out, "WEBP", quality=WEBP_QUALITY, method=WEBP_METHOD)
    return out.getvalue()


def afa_frame_stats(body):
    """(pixel con alpha>0, has_signal) da un frame WebP/PNG in bytes.

    `alpha>0 = 0` con HTTP 200 e' un'osservazione VALIDA: il frame va pubblicato
    con `has_signal: false`, non va omesso ne' trasformato in errore.
    """
    with Image.open(io.BytesIO(body)) as src:
        alpha = src.convert("RGBA").getchannel("A")
        active = sum(alpha.histogram()[1:])
    return active, active > 0


def _warning_iso(warning):
    """Estrae l'ISO del frame servito dall'header Warning del WMS, se presente."""
    if not warning:
        return None
    found = re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z",
                      str(warning))
    return found.group(0) if found else None


def fetch_afa_png(url):
    """UN solo GET senza retry (AFA e' ausiliario: 1 GET in steady-state).

    Ritorna ``(body, warning)`` oppure ``None``. HTTP 500/502/503/504,
    ServiceException e risposte non-immagine -> None: il file NON viene scritto,
    lo slot viene omesso dal manifest e l'evento e' solo loggato.
    """
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "image/png"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
            body = resp.read()
            warning = resp.headers.get("Warning") or None
    except urllib.error.HTTPError as exc:
        if exc.code in (500, 502, 503, 504):
            _log("[satellite_engine] afa status=errore-http code=%d" % exc.code)
            return None
        _log("[satellite_engine] afa status=errore-http code=%s" % exc.code)
        return None
    except Exception as exc:  # noqa: BLE001
        _log("[satellite_engine] afa status=errore-rete motivo=%s" % exc)
        return None
    if b"ServiceException" in body[:4096] or not (body.startswith(PNG_MAGIC) or is_webp(body)):
        _log("[satellite_engine] afa status=risposta-non-immagine bytes=%d" % len(body))
        return None
    return body, warning


def process_afa_source(slot, out_root, prev_meta=None):
    """Scarica (o riusa) UN slot AFA e ne ritorna i metadati additivi.

    Il path e' `satellite/afa/<slot_name>.webp`, identico a quello usato dal
    client via `satStaticUrl('afa', iso)`. I frame gia' presenti e validi non
    generano richieste (steady-state: 1 GET solo per lo slot mancante).
    """
    src_dir = out_root / AFA_SOURCE_ID
    src_dir.mkdir(parents=True, exist_ok=True)
    name = slot_name(slot)
    target = src_dir / (name + EXT)
    served = None
    if is_webp_file(target):
        body = target.read_bytes()
        prev = (prev_meta or {}).get(name) or {}
        served = prev.get("served_iso")
        # 1.3.0.55 - slot pubblicato PRIMA della texture: si rielabora il file
        # GIA' su disco (nessuna richiesta di rete) e si riscrive, cosi' la
        # finestra di 25 slot si converte senza aspettare il backfill.
        if prev.get("texture_version") != AFA_TEXTURE_VERSION:
            body = afa_to_webp(body)
            with open(target, "wb") as fh:
                fh.write(body)
    else:
        url = build_getmap_url(AFA_LAYER, slot_time(slot), ITALY_FRAME_WIDTH,
                               (IT_WEST, IT_EAST, IT_SOUTH, IT_NORTH))
        fetched = fetch_afa_png(url)
        if fetched is None:
            return None
        raw, warning = fetched
        served = _warning_iso(warning)
        # Texture PRIMA dell'encode WebP (vale anche se la WMS ha risposto WebP).
        body = afa_to_webp(raw)
        with open(target, "wb") as fh:
            fh.write(body)
    active, has_signal = afa_frame_stats(body)
    _log("[satellite_engine] afa slot=%s status=ok bytes=%d active_pixels=%d has_signal=%s"
         % (name, len(body), active, has_signal))
    return {
        "requested_iso": slot_time(slot),
        "served_iso": served,
        "active_pixels": active,
        "has_signal": has_signal,
        "texture_version": AFA_TEXTURE_VERSION,
        "sha256": hashlib.sha256(body).hexdigest(),
        "bytes": len(body),
        "layer": AFA_LAYER,
        "license": AFA_LICENSE,
    }


# L5: cache in-memory delle directory già sottoposte a migrazione legacy
# (una sola chiamata a migrate_legacy_png per cartella, anche se process_source
# gira per-slot). Resettare all'avvio = sempre coerente col disco.
_MIGRATED_LEGACY_DIRS = set()


def migrate_legacy_png(src_dir):
    """Converte in situ i frame legacy <slot>.png in <slot>.webp.

    Serve a non far scattare un re-download dal WMS per gli slot che hanno
    gia' un PNG su disco (finestra ripristinata da satellite-cache, upgrade da
    una release precedente). Ritorna il numero di frame migrati; se il .webp
    esiste gia' il .png superfluo viene solo eliminato.
    """
    src_dir = Path(src_dir)
    if not src_dir.is_dir():
        return 0
    migrated = 0
    for legacy in sorted(src_dir.glob("*.png")):
        target = legacy.with_name(legacy.stem + EXT)
        if is_webp_file(target):
            legacy.unlink()
            continue
        body = png_to_webp(legacy.read_bytes())
        with open(target, "wb") as fh:
            fh.write(body)
        legacy.unlink()
        migrated += 1
        _log("[satellite_engine] source=%s status=migrato file=%s bytes=%d"
             % (src_dir.name, target.name, len(body)))
    return migrated


def fetch_png(url):
    last_err = None
    for attempt in range(RETRY_ATTEMPTS):
        if attempt:
            delay = RETRY_BACKOFF_BASE_S * (2 ** (attempt - 1)) + random.uniform(0.0, RETRY_JITTER_MAX_S)
            _log("[satellite_engine] retry %d/%d tra %.1fs: %s"
                 % (attempt, RETRY_ATTEMPTS - 1, delay, last_err))
            time.sleep(delay)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                       "Accept": "image/png"})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_S) as resp:
                body = resp.read()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            continue
        # GetMap e' chiesto in image/png, ma un body WebP gia' pronto viene
        # accettato e salvato tal quale (nessuna doppia codifica).
        if not (body.startswith(PNG_MAGIC) or is_webp(body)):
            last_err = "risposta non-PNG/WebP (%d byte): %r" % (len(body), body[:160])
            continue
        return body
    raise RuntimeError("download fallito dopo %d tentativi: %s" % (RETRY_ATTEMPTS, last_err))


def process_source(source_id, src, slot, out_root):
    src_dir = out_root / source_id
    src_dir.mkdir(parents=True, exist_ok=True)
    name = slot_name(slot)
    target = src_dir / (name + EXT)
    if is_webp_file(target):
        size = target.stat().st_size
        _log("[satellite_engine] slot=%s source=%s status=skip bytes=%d"
             % (name, source_id, size))
        return {"status": "skip", "bytes": size}
    url = build_getmap_url(src["layer"], slot_time(slot), src["width"], src["bounds"])
    legacy = src_dir / (name + ".png")
    body = None
    if legacy.exists():
        # Frame legacy PNG su disco: migrazione locale in WebP, zero richieste
        # al WMS. La migrazione converte TUTTI i PNG della cartella, quindi va
        # eseguita UNA volta per cartella (cache _MIGRATED_LEGACY_DIRS). Se la
        # conversione fallisce (file corrotto) il legacy viene eliminato e lo
        # slot ricade sul download come un frame nuovo.
        src_key = str(src_dir.resolve())
        if src_key not in _MIGRATED_LEGACY_DIRS:
            try:
                migrate_legacy_png(src_dir)
            except Exception as exc:  # noqa: BLE001
                _log("[satellite_engine] slot=%s source=%s status=migrazione-fallita motivo=%s"
                     % (name, source_id, exc))
                if legacy.exists():
                    legacy.unlink()
            _MIGRATED_LEGACY_DIRS.add(src_key)
        if is_webp_file(target):
            body = target.read_bytes()
    if body is None:
        try:
            raw = fetch_png(url)
            # Risposta gia' WebP -> salva tal quale; PNG -> ri-codifica WebP
            # a risoluzione invariata. Nessun frame PNG nuovo viene scritto.
            body = raw if is_webp(raw) else png_to_webp(raw)
            with open(target, "wb") as fh:
                fh.write(body)
        except Exception as exc:  # noqa: BLE001
            if target.exists() and not is_webp_file(target):
                target.unlink()
            _log("[satellite_engine] slot=%s source=%s status=errore bytes=0 url=%s motivo=%s"
                 % (name, source_id, url, exc))
            return {"status": "errore", "bytes": 0, "detail": str(exc)}
    _log("[satellite_engine] slot=%s source=%s status=ok bytes=%d"
         % (name, source_id, len(body)))
    return {"status": "ok", "bytes": len(body)}


def prune_source(source_id, out_root):
    src_dir = out_root / source_id
    if not src_dir.is_dir():
        return
    valid, invalid = [], []
    for path in sorted(src_dir.glob("*" + EXT)):
        (valid if is_webp_file(path) else invalid).append(path)
    for path in invalid:
        path.unlink()
        _log("[satellite_engine] source=%s status=rimosso file=%s motivo=non-WebP"
             % (source_id, path.name))
    window_stems = {p.stem for p in valid[-WINDOW_SLOTS:]}
    for path in valid[:-WINDOW_SLOTS]:
        path.unlink()
        _log("[satellite_engine] source=%s status=pruned file=%s" % (source_id, path.name))
    # Legacy .png: eliminati quando lo slot .webp corrispondente esiste gia'
    # (migrato) o quando lo slot e' fuori dalla finestra rolling -> niente
    # accumulo di PNG accanto ai WebP.
    for path in sorted(src_dir.glob("*.png")):
        if (src_dir / (path.stem + EXT)).exists() or path.stem not in window_stems:
            path.unlink()
            _log("[satellite_engine] source=%s status=rimosso file=%s motivo=legacy-PNG"
                 % (source_id, path.name))


def write_manifest(out_root, slot, generated_at, afa_meta=None):
    sources = {}
    for source_id in SOURCES:
        src_dir = out_root / source_id
        slots = []
        if src_dir.is_dir():
            slots = sorted(p.stem for p in src_dir.glob("*" + EXT) if is_webp_file(p))
        sources[source_id] = slots
    # 1.3.0.45 — AFA ADDITIVA: `sources.afa` ha la stessa forma delle altre
    # sorgenti, quindi il client puo' usare satStaticUrl('afa', iso) senza
    # modifiche. `afa_meta` e' una chiave NUOVA, separata dalle 6 sorgenti.
    afa_dir = out_root / AFA_SOURCE_ID
    sources[AFA_SOURCE_ID] = (sorted(p.stem for p in afa_dir.glob("*" + EXT)
                                     if is_webp_file(p)) if afa_dir.is_dir() else [])
    manifest = {"generated_at": generated_at, "slot": slot_name(slot), "sources": sources}
    if afa_meta is not None:
        manifest["afa_meta"] = {k: v for k, v in afa_meta.items()
                                if k in sources[AFA_SOURCE_ID]}
    _kinds = list(SOURCES) + [AFA_SOURCE_ID]
    _nonempty = sum(1 for _k in _kinds if sources.get(_k))
    _st = ("UNAVAILABLE" if _nonempty == 0 else ("DEGRADED" if _nonempty < len(_kinds) else "OK"))
    # 1.3.2.30 - G3/G4: contratto data_status + fallback (additivo, nessun livello inventato).
    manifest["fallback"] = _status_contract.build_fallback(False)
    manifest["data_status"] = _status_contract.build_data_status(
        "satellite_engine", source_status=_st, evaluated_at=generated_at,
        fallback_active=False, source_slot=manifest.get("slot"),
        reliability_doc=_status_contract.load_reliability())
    with open(out_root / "manifest.json", "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return manifest


def parse_now(value, parser):
    if not value:
        return _dt.datetime.now(_dt.timezone.utc)
    try:
        parsed = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        parser.error("--now non è un ISO-8601 valido: %s" % value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    return parsed.astimezone(_dt.timezone.utc)


def main():
    parser = argparse.ArgumentParser(
        description="Frame EUMETSAT (WMS) + backfill finestra rolling 25 slot per sorgente.")
    parser.add_argument("--out-dir", default=None,
                        help="Directory output (default: <repo>/satellite).")
    parser.add_argument("--now", default=None,
                        help="Istante di riferimento ISO-8601 UTC (default: ora corrente).")
    parser.add_argument("--print-slot", action="store_true",
                        help="Stampa lo slot calcolato ed esce (nessuna richiesta di rete).")
    args = parser.parse_args()

    now = parse_now(args.now, parser)
    slot = compute_slot(now)
    if args.print_slot:
        print(slot_name(slot))
        return 0

    out_root = Path(args.out_dir) if args.out_dir else (common.REPO_ROOT / "satellite")
    out_root.mkdir(parents=True, exist_ok=True)
    slots = window_slots(slot)
    _log("[satellite_engine] slot=%s time=%s out=%s backfill=%d slot x %d sorgenti"
         % (slot_name(slot), slot_time(slot), out_root, len(slots), len(SOURCES)))

    # UN SOLO pool, con lo slot corrente accodato per primo. Prima le due fasi
    # erano separate: il backfill partiva solo dopo che TUTTE le 6 sorgenti
    # dello slot corrente avevano finito, quindi una sorgente che esauriva i 4
    # tentativi (4 x HTTP_TIMEOUT_S 60 s + backoff = fino a 275 s) teneva 3
    # worker su 4 FERMI. Misurato sulle run del 2026-10-25: run 704 = 1.194 s
    # di step di download con 563 s di retry/timeout (9 retry, 4 timeout, 4
    # IncompleteRead, 2 HTTP 500) e i download del backfill completati solo alla
    # fine; run 709 (0 retry) = 414 s, cioe' ~122 kB/s di trasferimento puro.
    # Accodando anche il backfill i worker liberi continuano a scaricare: stesso
    # carico (MAX_WORKERS invariato), nessuna richiesta in piu', nessuna
    # modifica alla finestra rolling (25 slot) ne' all'exit code.
    # 1.3.0.45: gli slot AFA entrano nello STESSO pool (MAX_WORKERS invariato),
    # ma come kind "afa": i loro esiti NON entrano in `results`, quindi non
    # toccano `failed` ne' l'exit code (6 sorgenti, non 7).
    prev_meta = {}
    try:
        with open(out_root / "manifest.json", encoding="utf-8") as fh:
            prev_meta = (json.load(fh) or {}).get("afa_meta") or {}
    except (OSError, ValueError):
        pass

    tasks = [("current", source_id, slot, src) for source_id, src in SOURCES.items()]
    tasks += [("backfill", source_id, s, src)
              for s in slots[1:] for source_id, src in SOURCES.items()]
    tasks += [("afa", AFA_SOURCE_ID, s, None) for s in slots]
    results = {}
    afa_meta = {}
    backfill = {"ok": 0, "skip": 0, "errore": 0}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        pending = {}
        for kind, source_id, s, src in tasks:
            if kind == "afa":
                future = pool.submit(process_afa_source, s, out_root, prev_meta)
            else:
                future = pool.submit(process_source, source_id, src, s, out_root)
            pending[future] = (kind, source_id, slot_name(s))
        for future in as_completed(pending):
            kind, source_id, name = pending[future]
            res = future.result()
            if kind == "current":
                results[source_id] = res
            elif kind == "afa":
                if res is not None:
                    afa_meta[name] = res
            else:
                backfill[res["status"]] += 1
    for source_id in SOURCES:
        prune_source(source_id, out_root)
    prune_source(AFA_SOURCE_ID, out_root)

    generated_at = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    merged_afa = dict(prev_meta)
    merged_afa.update(afa_meta)
    manifest = write_manifest(out_root, slot, generated_at, merged_afa)

    counts = {"ok": 0, "skip": 0, "errore": 0}
    for res in results.values():
        counts[res["status"]] += 1
    ok = counts["ok"] + counts["skip"]
    failed = len(SOURCES) - ok
    _log("[satellite_engine] esito slot=%s ok=%d fallite=%d frame=%s"
         % (slot_name(slot), ok, failed,
            {k: len(v) for k, v in manifest["sources"].items()}))
    _log("[satellite_engine] run: ok=%d skip=%d falliti=%d (slot corrente) | "
         "backfill slot=%d: ok=%d skip=%d falliti=%d"
         % (counts["ok"], counts["skip"], counts["errore"], len(slots) - 1,
            backfill["ok"], backfill["skip"], backfill["errore"]))

    _log("[satellite_engine] AFA (ausiliario): slot=%d pubblicati=%d con-segnale=%d "
         "(non influisce su failed/exit code)"
         % (len(slots), len(manifest["sources"][AFA_SOURCE_ID]),
            sum(1 for m in manifest.get("afa_meta", {}).values() if m.get("has_signal"))))

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        lines = ["## Meteorisk Satellite Engine — EUMETSAT WMS", "",
                 "slot: `%s` — time WMS: `%s`" % (slot_name(slot), slot_time(slot)), ""]
        for source_id, src in SOURCES.items():
            res = results[source_id]
            lines.append("- `%s` (%s): **%s** — %d byte — %d frame nella finestra"
                         % (src["layer"], source_id, res["status"], res["bytes"],
                            len(manifest["sources"][source_id])))
        lines.append("- `%s` (%s, AUSILIARIO — non conteggiato nelle 6 sorgenti): "
                     "%d frame nella finestra, %d con segnale"
                     % (AFA_LAYER, AFA_SOURCE_ID,
                        len(manifest["sources"][AFA_SOURCE_ID]),
                        sum(1 for m in manifest.get("afa_meta", {}).values()
                            if m.get("has_signal"))))
        lines.append("")
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    if failed == 0:
        return 0
    if ok:
        _log("[satellite_engine] DEGRADATO: %d sorgenti OK, %d in errore (run comunque valida)."
             % (ok, failed))
        return 3
    _log("[satellite_engine] ERRORE: nessuna sorgente disponibile per lo slot %s."
         % slot_name(slot))
    return 4


if __name__ == "__main__":
    sys.exit(main())
