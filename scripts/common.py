#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MeteoRisk Light — Centralized Derived Data Pipeline
Common module: configuration fedele all'app + client sorgenti + stato run.

Open-Meteo here is a DATA SOURCE (meteorological input data), not a dataset
to be copied and republished. The pipeline produces DERIVED MeteoRisk data.

The constants below mirror the application mri-light (APP_VERSION 1.0.0.3):
  - HOURLY_PARAMS / DAILY_PARAMS (the variables MeteoRisk actually consumes)
  - forecast_days=7 richiesti all'API, 3 giorni / 72 ore PUBBLICATI (PUBLISH_*),
    estensione oraria 72..167 in meteorisk.hourly-ext/1
  - dual model: best_match,ecmwf_ifs
  - buildProvinceSamplesV1/V2 + orography tables (faithful port)
  - getHourOrDailyData day-collapse + scorePointForProvince (faithful port)
"""

import atexit
import datetime as _dt
import hashlib
import json
import math
import os
import random
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_GEO = REPO_ROOT / "data" / "geography"
DATA_LATEST = REPO_ROOT / "data" / "latest"
DATA_STATE = REPO_ROOT / "data" / "state"
DATA_RAW = REPO_ROOT / "data" / "_raw"          # raw input, NEVER published (tmp)
DATA_STAGING = REPO_ROOT / "data" / "_staging"  # build target, validated before publish
DATA_WORK = REPO_ROOT / "data" / "_workdir"     # artifacts intermedi (non pubblicati)

LAST_MODEL_RUN = DATA_STATE / "last_model_run.json"
API_USAGE_JSON = DATA_STATE / "api_usage.json"
API_EFFICIENCY_DIR = DATA_WORK / "api_efficiency"   # report non pubblicati
METADATA_JSON = DATA_LATEST / "metadata.json"
POINTS_JSON = DATA_LATEST / "meteorisk-points.json"
PROVINCES_JSON = DATA_LATEST / "meteorisk-provinces.json"
VALIDATION_JSON = DATA_LATEST / "validation.json"

LEGACY_POINTS_JSON = DATA_LATEST / "points.json"    # not used by this design (kept for reference)
LEGACY_PROVINCES_JSON = DATA_LATEST / "provinces.json"

GEOJSON_PATH = DATA_GEO / "province_italiane.geojson"
REGIONS_PATH = DATA_GEO / "regions_data.json"

# ---------------------------------------------------------------------------
# Open-Meteo — source configuration (mirrors the app)
# ---------------------------------------------------------------------------
OPENMETEO_BASE = "https://api.open-meteo.com/v1/forecast"
OPENMETEO_META_BASE = "https://api.open-meteo.com/data/{model}/static/meta.json"
OPENMETEO_TIMEOUT_S = 30
# Open-Meteo batching: max N location per richiesta. Misurato sul campo con il
# set completo HOURLY+DAILY dual (best_match,ecmwf_ifs, 3 giorni):
#   10 coords -> URL 1.4 KB, resp 411 KB
#  100 coords -> URL 3.2 KB, resp 4.1 MB (URL resta sotto il limite ~8 KB)
# 257 coords in UNA richiesta -> 429 "Minutely API request limit exceeded".
BATCH_MAX_LOCATIONS = int(os.environ.get("METEO_RISK_BATCH_MAX_LOCATIONS", "100"))
# Pacing anti-minutely-limits: la soglia osservata è ~5 richieste/minuto. Piano
# reale (257 punti): 3 batch da 100 + 1 da 57 => 4 richieste con 30 s di
# spaziatura, ampiamente sotto la soglia e sotto il ceiling giornaliero.
API_MIN_REQUEST_INTERVAL_S = float(os.environ.get("METEO_RISK_API_MIN_INTERVAL_S", "30.0"))
# API USAGE GUARDRAILS (1.0.0.8 hardening) — unico luogo di definizione dei
# limiti: default qui + data/state/api_usage.json (config runtime centralizzata),
# MAI limite hardcodato nei singoli script.
#   - daily_safety_ceiling: HARD SAFETY LIMIT (free tier Open-Meteo 10.000/g).
#   - warn_threshold_fraction: soglia di OSSERVABILITA' (warning, NON blocca).
#   - hard_stop_enabled: oltre il ceiling il fetch è bloccato (safe skip) e il
#     canary è skippato; il rilevamento Metadata API resta solo osservato.
# NON è un razionamento preventivo "per risparmiare la riserva per dopo": il
# fetch reale (nuovo run ECMWF / Best Match cambiato / bootstrap) parte
# normalmente finché il tetto di sicurezza non è raggiunto.
API_DAILY_LIMIT = int(os.environ.get("METEO_RISK_API_DAILY_LIMIT", "10000"))
API_GUARDRAILS_DEFAULT = {
    "enabled": True,
    "daily_safety_ceiling": API_DAILY_LIMIT,
    "warn_threshold_fraction": float(os.environ.get("METEO_RISK_SAFETY_RESERVE_FRAC", "0.8")),
    "hard_stop_enabled": True,
}
# Retry: LIMITATI, esponenziali e selettivi. Al termine del primo giro vengono
# ritentati SOLO i batch falliti (mai una ripetizione integrale del piano).
RETRY_LIMIT = int(os.environ.get("METEO_RISK_RETRY_LIMIT", "3"))
RETRY_BACKOFF_BASE_S = float(os.environ.get("METEO_RISK_RETRY_BACKOFF_BASE_S", "5.0"))
# PARTE H (1.0.0.8) — ROBUSTEZZA RETE / Metadata API check (H1/H2/H3):
#   H2 timeout esplicito connect/read (ossia non ci si affida al solo timeout
#      implicito di urllib); la Metadata API non conteggiata nel ceiling resta
#      veloce a rispondere, ma il TLS/keepalive puo' bloccarsi -> timeout esplicito.
#   H1 retry AUTOMATICI per errori transienti (SSL handshake timeout, TimeoutError,
#      URLError transitorio, connection reset, HTTP 429, HTTP 5xx); tentativi
#      TOTALI METADATA_API_RETRIES (3-4): MAI retry infiniti.
#   H3 exponential backoff + jitter (RETRY_JITTER_MAX_S), evita di martellare
#      l'API durante un problema temporaneo.
OPENMETEO_METADATA_TIMEOUT_S = 15
METADATA_API_RETRIES = 4
METADATA_RETRY_BASE_S = 2.0
RETRY_JITTER_MAX_S = 1.5
# Grace period after run availability before downloading (eventual consistency).
GRACE_AFTER_AVAILABILITY_S = 10 * 60   # 10 minutes, configurable

HOURLY_PARAMS = (
    "temperature_2m,relativehumidity_2m,dew_point_2m,pressure_msl,cape,"
    "precipitation_probability,windspeed_10m,winddirection_10m,"
    "windspeed_100m,winddirection_100m,windgusts_10m,weathercode,"
    "precipitation,showers,freezing_level_height,"
    "wind_speed_1000hPa,wind_direction_1000hPa,"
    "wind_speed_975hPa,wind_direction_975hPa,"
    "wind_speed_950hPa,wind_direction_950hPa,"
    "wind_speed_925hPa,wind_direction_925hPa,"
    "wind_speed_900hPa,wind_direction_900hPa,"
    "wind_speed_850hPa,wind_direction_850hPa,"
    "wind_speed_800hPa,wind_direction_800hPa,"
    "wind_speed_700hPa,wind_direction_700hPa,"
    "wind_speed_600hPa,wind_direction_600hPa,"
    "wind_speed_500hPa,wind_direction_500hPa,"
    "temperature_850hPa,temperature_700hPa,temperature_500hPa,"
    "relative_humidity_850hPa,relative_humidity_700hPa,"
    "dew_point_850hPa,dew_point_700hPa,"
    "geopotential_height_850hPa,geopotential_height_700hPa,"
    "geopotential_height_500hPa,convective_inhibition,lifted_index,k_index,"
    # --- OPZIONALE (vedi HOURLY_OPTIONAL_PARAMS): visibilita' in METRI ------
    # MISURATO il 2026-10-27 sull'API Forecast (Milano, 72 h):
    #   best_match  -> HTTP 200, hourly_units.visibility = "m", 72/72 valori
    #                  (min 180 m, max 38.940 m);
    #   ecmwf_ifs   -> HTTP 200, unit "m", 72/72 valori;
    #   ecmwf_ifs025, meteofrance_arpege_world025, ncep_gfs013 -> HTTP 200 ma
    #                  visibility = [null x72] e hourly_units = "undefined"
    #                  (NON un 400: l'API accetta il nome e riempie di null).
    # Percio' il campo va tenuto solo dove ha ALMENO un valore non nullo e
    # unita' "m" (hourly_record_fields): niente serie di 72 null nel JSON.
    # --- OPZIONALI: sintesi in stile bollettino (cielo e neve caduta) -------
    # MISURATO il 2026-11-10 sull'API Forecast (Roma/Bolzano/Milano, 72 h,
    # best_match ed ecmwf_ifs): HTTP 200, hourly_units.cloud_cover = "%",
    # hourly_units.snowfall_water_equivalent = "mm", 72/72 valori su 3/3
    # localita' per entrambi i leg. Stesso contratto di `visibility`: se l'API
    # risponde 400 sul nome, la richiesta viene ripetuta senza opzionali; se il
    # campo torna tutto null (o con unita' non ammessa) viene OMESSO dal record
    # e dichiarato in `hourly_optional` (`dropped` di hourly_record_fields).
    # IN CODA: i 49 campi pubblicati prima di questa modifica restano nelle
    # stesse posizioni 0..48 (nessun campo rimosso, rinominato o riordinato).
    # 1.3.2.14: in coda anche PWAT / acqua precipitabile
    # (`total_column_integrated_water_vapour`, kg/m2 = mm). MISURATO il
    # 2026-12-28 su api.open-meteo.com/v1/forecast (Milano, 24 h, single model):
    #   best_match  -> hourly_units = "kg/m2" (U+00B2), 24/24 valori (13.9-17.0)
    #   ecmwf_ifs   -> hourly_units = "kg/m2", 24/24 valori
    # e' OPZIONALE come visibility/cloud_cover/snowfall_water_equivalent: un
    # modello che non lo espone restituisce [null x N] o unita' "undefined" e
    # il campo viene omesso dal record (mai una serie di null pubblicata).
    "visibility,cloud_cover,snowfall_water_equivalent,"
    "total_column_integrated_water_vapour"
)
DAILY_PARAMS = (
    "weathercode,temperature_2m_max,temperature_2m_min,"
    "precipitation_sum,windspeed_10m_max,precipitation_probability_max"
)
# ---------------------------------------------------------------------------
# ORIZZONTE TEMPORALE — fase 1 "previsioni orarie a 7 giorni" (opzione D + E)
# ---------------------------------------------------------------------------
# FORECAST_DAYS e' l'orizzonte RICHIESTO all'API (`fetch_source_batch` default,
# `fetch_source_data.py`, raw `forecast_days`). Dal 2026-11-23 vale 7 giorni:
# best_match ed ecmwf_ifs coprono ENTRAMBI >= 168 ore (MISURATO il 2026-11-23
# sull'API Forecast: 384 e 373 ore restituite). Non e' un orizzonte inventato:
# e' quello che i due leg gia' restituiscono.
#
# Il dataset BASE pubblicato resta a 3 giorni / 72 ore (PUBLISH_*): il contratto
# dei client attuali (`meteorisk-points.json`, 72 ore) NON cambia. Il canary
# Best Match continua a chiedere PUBLISH_DAYS (non FORECAST_DAYS), cosi' la sua
# fingerprint resta confrontabile con quella calcolata da publish_dataset.py
# sulle 72 ore PUBBLICATE (altrimenti cambierebbe a ogni ciclo).
FORECAST_DAYS = 7
PUBLISH_DAYS = 3
PUBLISH_HOURS = PUBLISH_DAYS * 24          # 72
EXTENDED_START_HOUR = PUBLISH_HOURS        # 72: prima ora dell'estensione
EXTENDED_HOURS = 96                        # 72 -> 167 (168 ore = 7 giorni)
# I 5 campi usati da grafico + tabella della vista Simple: le SOLE serie che
# l'estensione pubblica. Oltre l'orizzonte reale del modello: null + motivo,
# mai interpolazione.
EXTENDED_FIELDS = ("temperature_2m", "precipitation",
                   "precipitation_probability", "windspeed_10m", "weathercode")
EXTENDED_FIELD_KEYS = ("t", "p", "pp", "w", "c")
EXTENDED_UNITS = {"t": "C", "p": "mm", "pp": "%", "w": "km/h", "c": "wmo"}
EXTENDED_DECIMALS = {"temperature_2m": 1, "precipitation": 1,
                     "precipitation_probability": 0, "windspeed_10m": 1,
                     "weathercode": 0}
EXTENDED_SCHEMA = "meteorisk.hourly-ext/1"
TIMEZONE = "Europe/Rome"
# Leg modello scaricati in OGNI ciclo (coordinati col run driver ECMWF IFS).
# None di essi "comanda" il run: best_match è COORDINATO, non driver.
DUAL_MODELS = "best_match,ecmwf_ifs"

HOURLY_FIELDS = HOURLY_PARAMS.split(",")
DAILY_FIELDS = DAILY_PARAMS.split(",")

# ---------------------------------------------------------------------------
# PARAMETRI HOURLY OPZIONALI — fallback silenzioso
# ---------------------------------------------------------------------------
# Un parametro opzionale e' un campo che il NOSTRO codice vuole ma che il
# modello puo' non avere. Contratto:
#   1. la richiesta parte con TUTTI i campi (HOURLY_PARAMS);
#   2. se l'API risponde 400 per uno di questi nomi, `fetch_source_batch`
#      ripete UNA volta la richiesta con `HOURLY_PARAMS_REQUIRED` (senza gli
#      opzionali): il batch NON fallisce e il ciclo dati non si rompe;
#   3. se la risposta e' 200 ma il campo e' TUTTO null (o con unita' diversa
#      da quella attesa), il campo NON entra nel record del punto
#      (`hourly_record_fields`): meglio nessun dato che 72 null.
# MISURATO il 2026-10-27 (API Forecast, 8 modelli, Milano): oggi NESSUN modello
# risponde 400 su `visibility` — i modelli che non ce l'hanno restituiscono
# [null x72] con hourly_units.visibility = "undefined". Il ramo 400 resta come
# difesa (una versione futura dell'API puo' rifiutare il nome) ed e' coperto dal
# test dedicato.
HOURLY_OPTIONAL_PARAMS = ("visibility", "cloud_cover", "snowfall_water_equivalent",
                          "total_column_integrated_water_vapour")
HOURLY_OPTIONAL_SET = frozenset(HOURLY_OPTIONAL_PARAMS)
# Unita' ammesse per un parametro opzionale (Open-Meteo dichiara "m", "%",
# "mm" e "kg/m²" con U+00B2; per i modelli che non hanno il campo dichiara la
# stringa "undefined"). MISURATO il 2026-12-28: PWAT -> "kg/m²" su best_match
# ed ecmwf_ifs (24/24).
HOURLY_OPTIONAL_UNITS = {"visibility": ("m",),
                         "cloud_cover": ("%",),
                         "snowfall_water_equivalent": ("mm",),
                         "total_column_integrated_water_vapour": ("kg/m\u00b2",)}
# Campi OBBLIGATORI (tutti tranne gli opzionali) e stringa `hourly` ridotta:
# l'ordine storico dei campi e' PRESERVATO, gli opzionali sono IN CODA
# (visibility, cloud_cover, snowfall_water_equivalent,
#  total_column_integrated_water_vapour: 49 storici + 3 del 2026-11-10 + PWAT).
HOURLY_FIELDS_REQUIRED = [f for f in HOURLY_FIELDS
                          if f not in HOURLY_OPTIONAL_SET]
HOURLY_PARAMS_REQUIRED = ",".join(HOURLY_FIELDS_REQUIRED)

# COORDINATED SCHEDULING: ECMWF IFS e' il driver UNICO del ciclo.
# best_match NON ha un proprio run_key: e' un composito senza endpoint metadata
# e viene aggiornato COORDINATO con il run ECMWF nello stesso ciclo di fetch
# (ogni ciclo scarica entrambi i leg: best_match + ecmwf_ifs).
DRIVER_MODEL = "ecmwf_ifs"                     # run driver (metadata API)
METADATA_MODELS_TRACKED = ["ecmwf_ifs"]        # soli run rilevati

# B-MATCH CHANGE DETECTION (1.0.0.8): canary LIGHTWEIGHT su # 6 capoluoghi (= punti
# reali del dataset, coordIdx 0, coordinate identiche a quelle pubblicate) in UNA
# richiesta multi-location. Fingerprint indipendente dal generation-time: hash
# SHA-256 su day0 + weathercode/precipitation orarie best_match dei sentinel.
# Costo: 1 richiesta forecast/ciclo (144/giorno al peggio con cron */10,
# ~1,4% del ceiling giornaliero).
BEST_MATCH_SENTINEL_SIGLAS = ("MI", "VE", "RM", "PE", "LE", "PA")
BEST_MATCH_SENTINEL_AREAS = {"MI": "NW-Po", "VE": "NE", "RM": "Tirreno-centro",
                             "PE": "Adriatico", "LE": "Sud", "PA": "Isole"}
# Campi minimi del canary (poco volume di risposta, determinismo fingerprint).
BEST_MATCH_CHECK_HOURLY = "weathercode,precipitation"

APP_NAME = "MeteoRisk Light"
APP_DATA_TYPE = "derived_meteorological_risk_data"
SOURCE_NAME = "Open-Meteo"
SOURCE_LICENSE = "CC BY 4.0"
SOURCE_ROLE = "meteorological input data"

# ---------------------------------------------------------------------------
# Orography tables (faithful port of the app, buildProvinceSamplesV2)
# ---------------------------------------------------------------------------
OROGRAPHY_FACTOR = {"M2": 1.3, "H": 1.6, "L": 0.7}
OROGRAPHY_SPACING_KM = {"H": 18, "M2": 20, "M": 26, "L": 34}
_ORO_H = "AO BZ TN SO BL CN VC VB UD PN BG BS PC PR GE IM SV AQ MC AP FM PG RI IS PZ CS CZ VV KR EN NU SS OT OR OG".split()
_ORO_M2 = "CO LC MB TO AT AL NO BI VA FC RN RA TR PG AR SI GR LI PI PT PO FI LU MS RM VT FR LT BN AV SA CB FG BA BT TA BR LE RC ME CT SR RG CL AG TP PA CA CI VS LE NU".split()
_ORO_L = "MI MB LO PV CR MN VE PD TV VR RO FE BO MO RE RA FC RN PU AN TE PE CH LE LT NA CE RM".split()
# La costruzione è INTENZIONALE nell'ordine H -> M2 -> L con last-wins:
# basta riportare un codice in più elenchi per la classe "più pianeggiante".
# Esistono duplicati VOLUTI (port fedele dell'app buildProvinceSamplesV2):
#   NU in _ORO_H e _ORO_M2 -> NU == "M2"  (Sardegna, prevale M2)
#   LE in _ORO_M2 e _ORO_L -> LE == "L"   (Lecce, prevale L)
# e altri (e.g. RA, FC, RN, RM, LE, LT). N.B. MI/MB/LO compaiono sia in
# _ORO_M2 che in _ORO_L. NON riordinare: il risultato è test-pinnato.
OROGRAPHY_CLASS = {}
for _s in _ORO_H:
    OROGRAPHY_CLASS[_s] = "H"
for _s in _ORO_M2:
    OROGRAPHY_CLASS[_s] = "M2"
for _s in _ORO_L:
    OROGRAPHY_CLASS[_s] = "L"


# ---------------------------------------------------------------------------
# Geometry ports (ringsOf / ringArea / ringCentroid / pointInRing / kmBetween)
# ---------------------------------------------------------------------------
def rings_of(feature):
    """faithful port of app ringsOf()."""
    g = feature.get("geometry")
    if not g:
        return []
    t = g.get("type")
    if t == "Polygon":
        return list(g.get("coordinates") or [])
    if t == "MultiPolygon":
        out = []
        for poly in (g.get("coordinates") or []):
            out.extend(list(poly))
        return out
    return []


# L3: fattore fisso di conversione deg^2 -> km^2 usato dai sample builder
# (build_province_samples / _v2) che chiamano ring_area (che ritorna deg^2).
# Approssimazione NON latitudine-dipendente ereditata dall'app; la correzione
# lat-dipendente e' delegata a un futuro tuning. NON cambiare il valore: pinned
# dai test (scripts/tests/test_province_scoring_docs.py).
_RING_AREA_KM2_PER_DEG2 = 9250.0


def ring_area(ring):
    """faithful port of app ringArea() (shoelace, degrees^2)."""
    n = len(ring)
    a = 0.0
    for i in range(n - 1):
        a += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
    return abs(a) / 2.0


def ring_centroid(ring):
    """faithful port of app ringCentroid()."""
    n = len(ring) - 1
    a = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        cross = ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
        a += cross
        cx += (ring[i][0] + ring[i + 1][0]) * cross
        cy += (ring[i][1] + ring[i + 1][1]) * cross
    a = a / 2.0
    if a == 0:
        return {"lat": ring[0][1], "lon": ring[0][0]}
    return {"lat": cy / (6 * a), "lon": cx / (6 * a)}


def point_in_ring(p, ring):
    """faithful port of app pointInRing() (ray casting)."""
    lat = p["lat"]
    lon = p["lon"]
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def km_between(a, b):
    """Distanza equirettangolare approssimata (faithful port of app kmBetween()).

    Convenzione DISTANZA di griglia/sampling (111.32 km/grado, cos(lat) sui
    gradi di longitudine). NON è la stessa formula di
    `radar_engine.tracking.haversine_km` (geodetica, R=6371.0088 km) usata dal
    radar engine: a ~41°N la deviazione relativa tra le due è <0.5% nel range
    10–200 km (v. tests/radar_engine/test_distance_consistency).
    """
    d_lat = (b["lat"] - a["lat"]) * 111.32
    d_lon = (b["lon"] - a["lon"]) * 111.32 * math.cos((a["lat"] + b["lat"]) * math.pi / 360.0)
    return math.sqrt(d_lat * d_lat + d_lon * d_lon)


# ---------------------------------------------------------------------------
# Coordinate generation (faithful port of buildProvinceSamplesV1/V2)
# ---------------------------------------------------------------------------
def _load_regions():
    with open(REGIONS_PATH, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    # app order: idx is the array index (order preserved)
    return data


def _load_geojson():
    with open(GEOJSON_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def build_province_samples_v1(geojson, regions, sigla_map):
    """faithful port of app buildProvinceSamplesV1()."""
    out = []
    for feat in geojson.get("features", []):
        sigla = (feat.get("properties") or {}).get("SIGLA") or ""
        pidx = sigla_map.get(sigla)
        if pidx is None:
            continue
        cap = regions[pidx]
        rings = rings_of(feat)
        max_ring = None
        max_area = 0.0
        for r in rings:
            if len(r) >= 4:
                ar = ring_area(r)
                if ar > max_area:
                    max_area = ar
                    max_ring = r
        km2 = max_area * _RING_AREA_KM2_PER_DEG2 if max_ring else 0.0
        if sup_sampling() > 0:
            target = sup_sampling()
        elif not max_ring:
            target = 1
        elif km2 < 1000:
            target = 1
        elif km2 < 2500:
            target = 2
        elif km2 < 6000:
            target = 3
        else:
            target = 4
        candidates = [{"lat": cap["lat"], "lon": cap["lon"]}]
        if max_ring:
            c = ring_centroid(max_ring)
            candidates.append(c)
            lats = [p[1] for p in max_ring]
            lons = [p[0] for p in max_ring]
            min_lat, max_lat = min(lats), max(lats)
            min_lon, max_lon = min(lons), max(lons)
            h = max_lat - min_lat
            w = max_lon - min_lon
            q = {"lat": min_lat + 0.75 * h, "lon": min_lon + 0.5 * w}
            if not point_in_ring(q, max_ring):
                q = {"lat": (cap["lat"] + c["lat"]) / 2.0, "lon": (cap["lon"] + c["lon"]) / 2.0}
            candidates.append(q)
            r4 = {"lat": min_lat + 0.25 * h, "lon": min_lon + 0.5 * w}
            if not point_in_ring(r4, max_ring):
                r4 = {"lat": (cap["lat"] + min_lat + 0.75 * h) / 2.0,
                      "lon": (cap["lon"] + min_lon + 0.5 * w) / 2.0}
            candidates.append(r4)
        seen = []
        MIN_DIST = 0.03
        for p in candidates:
            dup = any(abs(s["lat"] - p["lat"]) < MIN_DIST and abs(s["lon"] - p["lon"]) < MIN_DIST for s in seen)
            if not dup and 33 <= p["lat"] <= 60 and -20 <= p["lon"] <= 30:
                seen.append(p)
        for s in range(min(len(seen), target)):
            out.append({"index": len(out), "provinceIdx": pidx, "sigla": sigla,
                        "coordIdx": s, "lat": seen[s]["lat"], "lon": seen[s]["lon"]})
    provinces_with = {p["provinceIdx"] for p in out}
    for idx, r in enumerate(regions):
        if idx not in provinces_with:
            out.append({"index": len(out), "provinceIdx": idx, "sigla": r["sigla"],
                        "coordIdx": 0, "lat": r["lat"], "lon": r["lon"]})
    return out


def build_province_samples_v2(geojson, regions, sigla_map, budget):
    """faithful port of app buildProvinceSamplesV2()."""
    out = []
    if not geojson or not geojson.get("features"):
        return out
    provs = []
    for feat in geojson.get("features", []):
        sigla = (feat.get("properties") or {}).get("SIGLA") or ""
        pidx = sigla_map.get(sigla)
        if pidx is None:
            continue
        rings = rings_of(feat)
        max_ring = None
        max_area = 0.0
        for r in rings:
            if len(r) >= 4:
                ar = ring_area(r)
                if ar > max_area:
                    max_area = ar
                    max_ring = r
        km2 = max_area * _RING_AREA_KM2_PER_DEG2
        if sup_sampling() > 0:
            base = sup_sampling()
        elif not max_ring:
            base = 1
        elif km2 < 1000:
            base = 1
        elif km2 < 2500:
            base = 2
        elif km2 < 6000:
            base = 3
        else:
            base = 4
        cls = OROGRAPHY_CLASS.get(sigla, "M")
        factor = OROGRAPHY_FACTOR.get(cls, 1)
        cap = regions[pidx]
        provs.append({"pidx": pidx, "sigla": sigla, "cap": cap, "maxRing": max_ring,
                      "cls": cls, "base": base, "factor": factor, "placed": 0, "coordOrder": 1,
                      "target": 0, "frac": 0.0, "cands": []})
    w_sum = sum(p["base"] * p["factor"] for p in provs)
    scale = (budget / max(1.0, w_sum)) if budget > 0 else 1.0
    for p in provs:
        p["frac"] = p["base"] * p["factor"] * scale
        p["target"] = max(1, int(round(p["frac"])))
    diff = (budget if budget > 0 else len(provs)) - sum(p["target"] for p in provs)

    def sort_by_frac(desc):
        # Array.sort stabile dell'app: tie (frac-target) == ordine features geojson
        provs.sort(key=lambda p: (p["frac"] - p["target"]), reverse=desc)

    if diff > 0:
        sort_by_frac(True)
        for di in range(diff):
            provs[di % len(provs)]["target"] += 1
    elif diff < 0:
        sort_by_frac(False)
        need = -diff
        for p in provs:
            if need <= 0:
                break
            if p["target"] > 1:
                p["target"] -= 1
                need -= 1
    sort_by_frac(True)
    for p in provs:
        p["cands"] = []
        ring = p["maxRing"]
        if ring:
            c = ring_centroid(ring)
            if point_in_ring(c, ring):
                p["cands"].append({"lat": c["lat"], "lon": c["lon"]})
            lats = [q[1] for q in ring]
            lons = [q[0] for q in ring]
            mn_lat, mx_lat = min(lats), max(lats)
            mn_lon, mx_lon = min(lons), max(lons)
            for gx in range(1, 12, 2):
                for gy in range(1, 12, 2):
                    q2 = {"lat": mn_lat + (mx_lat - mn_lat) * gx / 12.0,
                          "lon": mn_lon + (mx_lon - mn_lon) * gy / 12.0}
                    if point_in_ring(q2, ring):
                        p["cands"].append(q2)
        if not p["cands"] and p["cap"]:
            p["cands"].append({"lat": p["cap"]["lat"], "lon": p["cap"]["lon"]})
    for p in provs:
        out.append({"index": len(out), "provinceIdx": p["pidx"], "sigla": p["sigla"],
                    "coordIdx": 0, "lat": p["cap"]["lat"], "lon": p["cap"]["lon"]})
        p["placed"] = 1
    for _pass in range(12):
        any_added = False
        for p in provs:
            if p["placed"] >= p["target"]:
                continue
            sp_min = OROGRAPHY_SPACING_KM.get(p["cls"], 26)
            best = None
            best_min = -1.0
            for cand in p["cands"]:
                m = float("inf")
                for k in range(len(out)):
                    dk = km_between(cand, out[k])
                    if dk < m:
                        m = dk
                if m > best_min:
                    best_min = m
                    best = cand
            if best is not None and best_min >= sp_min:
                out.append({"index": len(out), "provinceIdx": p["pidx"], "sigla": p["sigla"],
                            "coordIdx": p["coordOrder"], "lat": best["lat"], "lon": best["lon"]})
                p["coordOrder"] += 1
                p["placed"] += 1
                any_added = True
            else:
                p["target"] = p["placed"]
        if not any_added:
            break
    return out


_sampling_override = 0  # Sviluppo-only in the app; pipeline uses 0 (auto)


def sup_sampling():
    return _sampling_override


def set_sampling_override(v):
    global _sampling_override
    _sampling_override = int(v)


# ---------------------------------------------------------------------------
# PUNTI DI COPERTURA DPC (187 zone di allertamento)
# ---------------------------------------------------------------------------
# Il campionamento per provincia (V2) lascia 49 delle 187 zone DPC senza alcun
# punto dentro il poligono (misurato: 138/187 coperte). Questi 49 punti stanno
# al `label_point` della zona (tutti dentro il poligono, distanza minima dal
# bordo 0,295 km), prendono la provincia che li contiene (verificata 49/49) e
# un `coordIdx` 1..k (non-zero: il validatore li tratta come non-capoluogo e
# applica il check territoriale). ID 257..305 contigui.
#
# PERSISTENZA: la lista e' QUI, non solo nel JSON finale. `generate_real_points()`
# la accoda SEMPRE: senza, il ciclo successivo rigenererebbe i soli 257 punti
# da V1/V2 e le 49 zone tornerebbero scoperte.
COVERAGE_POINTS = (
    {"index": 257, "provinceIdx": 13, "sigla": 'BL', "coordIdx": 4, "lat": 46.136830, "lon": 12.400150},
    {"index": 258, "provinceIdx": 32, "sigla": 'FC', "coordIdx": 1, "lat": 44.044390, "lon": 11.985610},
    {"index": 259, "provinceIdx": 97, "sigla": 'TV', "coordIdx": 1, "lat": 45.925310, "lon": 12.311980},
    {"index": 260, "provinceIdx": 22, "sigla": 'CE', "coordIdx": 1, "lat": 41.279480, "lon": 14.321010},
    {"index": 261, "provinceIdx": 73, "sigla": 'PV', "coordIdx": 1, "lat": 44.901970, "lon": 9.202330},
    {"index": 262, "provinceIdx": 7, "sigla": 'AR', "coordIdx": 3, "lat": 43.572170, "lon": 11.561670},
    {"index": 263, "provinceIdx": 38, "sigla": 'GE', "coordIdx": 3, "lat": 44.551680, "lon": 9.182910},
    {"index": 264, "provinceIdx": 23, "sigla": 'CH', "coordIdx": 1, "lat": 42.082190, "lon": 14.574460},
    {"index": 265, "provinceIdx": 74, "sigla": 'PZ', "coordIdx": 5, "lat": 40.950760, "lon": 15.730370},
    {"index": 266, "provinceIdx": 74, "sigla": 'PZ', "coordIdx": 6, "lat": 40.642530, "lon": 15.582830},
    {"index": 267, "provinceIdx": 57, "sigla": 'MT', "coordIdx": 2, "lat": 40.254550, "lon": 16.575280},
    {"index": 268, "provinceIdx": 27, "sigla": 'CR', "coordIdx": 1, "lat": 45.065520, "lon": 10.343990},
    {"index": 269, "provinceIdx": 54, "sigla": 'MN', "coordIdx": 1, "lat": 45.045350, "lon": 10.946720},
    {"index": 270, "provinceIdx": 82, "sigla": 'SA', "coordIdx": 3, "lat": 40.145620, "lon": 15.483500},
    {"index": 271, "provinceIdx": 34, "sigla": 'FG', "coordIdx": 4, "lat": 41.797160, "lon": 15.190460},
    {"index": 272, "provinceIdx": 95, "sigla": 'TR', "coordIdx": 2, "lat": 42.816880, "lon": 12.096770},
    {"index": 273, "provinceIdx": 66, "sigla": 'PG', "coordIdx": 4, "lat": 43.055940, "lon": 12.690320},
    {"index": 274, "provinceIdx": 103, "sigla": 'VI', "coordIdx": 2, "lat": 45.372500, "lon": 11.597890},
    {"index": 275, "provinceIdx": 102, "sigla": 'VE', "coordIdx": 2, "lat": 45.231350, "lon": 12.218250},
    {"index": 276, "provinceIdx": 33, "sigla": 'FE', "coordIdx": 2, "lat": 44.755150, "lon": 12.178290},
    {"index": 277, "provinceIdx": 75, "sigla": 'RA', "coordIdx": 1, "lat": 44.301130, "lon": 12.292570},
    {"index": 278, "provinceIdx": 46, "sigla": 'LI', "coordIdx": 1, "lat": 43.196220, "lon": 10.578780},
    {"index": 279, "provinceIdx": 13, "sigla": 'BL', "coordIdx": 5, "lat": 46.027490, "lon": 11.761800},
    {"index": 280, "provinceIdx": 51, "sigla": 'MC', "coordIdx": 4, "lat": 43.297980, "lon": 13.002920},
    {"index": 281, "provinceIdx": 15, "sigla": 'BO', "coordIdx": 1, "lat": 44.178470, "lon": 11.062320},
    {"index": 282, "provinceIdx": 55, "sigla": 'MO', "coordIdx": 1, "lat": 44.304080, "lon": 10.515430},
    {"index": 283, "provinceIdx": 32, "sigla": 'FC', "coordIdx": 2, "lat": 43.877200, "lon": 11.965170},
    {"index": 284, "provinceIdx": 40, "sigla": 'GR', "coordIdx": 3, "lat": 42.766770, "lon": 11.088990},
    {"index": 285, "provinceIdx": 102, "sigla": 'VE', "coordIdx": 3, "lat": 45.154260, "lon": 12.103790},
    {"index": 286, "provinceIdx": 64, "sigla": 'PD', "coordIdx": 1, "lat": 45.229620, "lon": 11.563160},
    {"index": 287, "provinceIdx": 97, "sigla": 'TV', "coordIdx": 2, "lat": 45.640830, "lon": 12.225230},
    {"index": 288, "provinceIdx": 55, "sigla": 'MO', "coordIdx": 2, "lat": 44.765050, "lon": 11.035850},
    {"index": 289, "provinceIdx": 97, "sigla": 'TV', "coordIdx": 3, "lat": 45.775800, "lon": 12.657870},
    {"index": 290, "provinceIdx": 81, "sigla": 'RO', "coordIdx": 1, "lat": 45.045740, "lon": 12.013310},
    {"index": 291, "provinceIdx": 77, "sigla": 'RE', "coordIdx": 1, "lat": 44.764410, "lon": 10.638380},
    {"index": 292, "provinceIdx": 77, "sigla": 'RE', "coordIdx": 2, "lat": 44.893850, "lon": 10.571220},
    {"index": 293, "provinceIdx": 104, "sigla": 'VR', "coordIdx": 2, "lat": 45.662360, "lon": 10.923420},
    {"index": 294, "provinceIdx": 97, "sigla": 'TV', "coordIdx": 4, "lat": 46.008900, "lon": 12.316390},
    {"index": 295, "provinceIdx": 97, "sigla": 'TV', "coordIdx": 5, "lat": 45.919800, "lon": 12.029940},
    {"index": 296, "provinceIdx": 71, "sigla": 'PT', "coordIdx": 1, "lat": 44.056240, "lon": 10.957480},
    {"index": 297, "provinceIdx": 67, "sigla": 'PI', "coordIdx": 3, "lat": 43.785650, "lon": 10.358640},
    {"index": 298, "provinceIdx": 49, "sigla": 'LU', "coordIdx": 2, "lat": 43.903280, "lon": 10.445360},
    {"index": 299, "provinceIdx": 34, "sigla": 'FG', "coordIdx": 5, "lat": 41.370230, "lon": 15.242600},
    {"index": 300, "provinceIdx": 82, "sigla": 'SA', "coordIdx": 4, "lat": 40.455260, "lon": 15.508430},
    {"index": 301, "provinceIdx": 66, "sigla": 'PG', "coordIdx": 5, "lat": 43.081530, "lon": 12.166540},
    {"index": 302, "provinceIdx": 82, "sigla": 'SA', "coordIdx": 5, "lat": 40.740610, "lon": 15.122320},
    {"index": 303, "provinceIdx": 35, "sigla": 'FI', "coordIdx": 3, "lat": 43.502920, "lon": 10.934280},
    {"index": 304, "provinceIdx": 4, "sigla": 'AO', "coordIdx": 4, "lat": 45.582030, "lon": 7.264210},
    {"index": 305, "provinceIdx": 7, "sigla": 'AR', "coordIdx": 4, "lat": 43.634490, "lon": 12.099280},
)


def generate_real_points():
    """Returns the list of REAL sample points the app would fetch (V2 default).

    Aggiunge SEMPRE i 49 punti di copertura DPC (ID 257..305): la lista vive
    in COVERAGE_POINTS, quindi non si perde al ciclo successivo. Con il
    campionamento V2 standard il risultato e' 306 punti (257 + 49)."""
    regions = _load_regions()
    geojson = _load_geojson()
    sigla_map = {r["sigla"]: r["idx"] for r in regions}
    v1 = build_province_samples_v1(geojson, regions, sigla_map)
    v2 = build_province_samples_v2(geojson, regions, sigla_map, len(v1)) if v1 else []
    base = v2 if v2 else v1
    return base + [dict(p) for p in COVERAGE_POINTS]


# ---------------------------------------------------------------------------
# Day collapse (faithful port of getHourOrDailyData(...,'all'))
# ---------------------------------------------------------------------------
def collapse_day(hourly, day_index):
    """Day-wide collapse for day_index (0..2), port of getHourOrDailyData(hourly, dayIndex, 'all')."""
    s = day_index * 24

    def avg(arr):
        vals = [x for x in arr[s:s + 24] if x is not None]
        return (sum(vals) / len(vals)) if vals else None

    def mx(arr):
        vals = [x for x in arr[s:s + 24] if x is not None]
        return max(vals) if vals else None

    def mode(arr):
        vals = [x for x in arr[s:s + 24] if x is not None]
        if not vals:
            return None
        freq = {}
        for v in vals:
            freq[v] = freq.get(v, 0) + 1
        best = None
        best_count = 0
        for k, v in freq.items():
            if v > best_count:
                best_count = v
                best = k
        return int(best) if best is not None else None

    def ssum(arr):
        vals = [x for x in arr[s:s + 24] if x is not None]
        return sum(vals) if vals else None

    return {
        "humidity": avg(hourly.get("relativehumidity_2m") or []),
        "pressure": avg(hourly.get("pressure_msl") or []),
        "prob": mx(hourly.get("precipitation_probability") or []),
        "wind": avg(hourly.get("windspeed_10m") or []),
        "wind100": mx(hourly.get("windspeed_100m") or []),
        "gusts": mx(hourly.get("windgusts_10m") or []),
        "code": mode(hourly.get("weathercode") or []),
        "precip": ssum(hourly.get("precipitation") or []),
        "showers": ssum(hourly.get("showers") or []),
        "cape": mx(hourly.get("cape") or []),
        "freezingLevel": mx(hourly.get("freezing_level_height") or []),
    }


# ---------------------------------------------------------------------------
# scorePointForProvince (faithful port) — worst (most convective) point
# ---------------------------------------------------------------------------
# L3: bonus euristici di ponderazione dell'app (NON basati su teoria fisica):
# +150 per ora con weathercode temporalesco (>=95), +300 per ora con grandine
# (96/99). Da rivedere con la validazione. NON cambiare i valori: pinned dai
# test (scripts/tests/test_province_scoring_docs.py).
_SCORE_STORM_HOUR_BONUS = 150
_SCORE_HAIL_HOUR_BONUS = 300


def score_point_for_province(rec):
    """Port of app scorePointForProvince(): CAPE max + storm/hail hour bonuses."""
    max_cape = 0.0
    storm_hours = 0
    hail_hours = 0
    capes = rec.get("hourly", {}).get("cape") or []
    codes = rec.get("hourly", {}).get("weathercode") or []
    for h in range(max(len(capes), len(codes))):
        cv = capes[h] if h < len(capes) else 0
        cv = cv or 0
        wc = codes[h] if h < len(codes) else 0
        wc = wc or 0
        if cv > max_cape:
            max_cape = cv
        if wc >= 95:
            storm_hours += 1
        if wc in (96, 99):
            hail_hours += 1
    return max_cape + storm_hours * _SCORE_STORM_HOUR_BONUS + hail_hours * _SCORE_HAIL_HOUR_BONUS


# ---------------------------------------------------------------------------
# Open-Meteo clients
# ---------------------------------------------------------------------------
def _http_json(url, timeout_s=OPENMETEO_TIMEOUT_S):
    req = urllib.request.Request(url, headers={"User-Agent": APP_NAME + "/centralized-pipeline (non-commercial)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # 2026-12-20 - audit E#10: ogni risposta HTTP 429 e' contata in un campo
        # DEDICATO (http_429) dei contatori giornalieri, anche per Metadata API
        # e canary (tutti passano da qui).
        if exc.code == 429:
            record_api_usage(http_429=1)
        raise


def _is_transient_error(exc):
    """Errori TRANSIENTI (rettentabili): SSL/keepalive handshake timeout,
    TimeoutError, connessione resettata/chiusa, URLError di rete/TLS/DNS,
    HTTP 429 e HTTP 5xx. NON transienti (raise immediata): HTTP 4xx."""
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or exc.code >= 500
    if isinstance(exc, (TimeoutError, ssl.SSLError, ConnectionResetError,
                        ConnectionError, BrokenPipeError)):
        return True
    if isinstance(exc, urllib.error.URLError):
        return True
    return False


def _backoff_delay(base_s, attempt):
    """Backoff esponenziale con jitter (Parte H3)."""
    return base_s * (2 ** attempt) + random.uniform(0.0, RETRY_JITTER_MAX_S)


_last_metadata_attempts = 1


def metadata_attempts():
    """Tentativi usati dall'ultima get_model_metadata (telemetria guardrails)."""
    return max(1, int(_last_metadata_attempts))


def get_model_metadata(model_id):
    """Official Metadata API (NOT counted toward API limits). PARTE H:
    - H2: timeout esplicito connect/read (OPENMETEO_METADATA_TIMEOUT_S);
    - H1: retry automatici per errori transienti, al piu' METADATA_API_RETRIES
      tentativi totali (mai infiniti);
    - H3: exponential backoff + jitter tra i tentativi;
    Al termine dei retry alza RuntimeError esplicito (il chiamante NON aggiorna
    lo state: NETWORK ERROR != NO NEW RUN, requisito H4)."""
    global _last_metadata_attempts
    url = OPENMETEO_META_BASE.format(model=urllib.parse.quote(model_id))
    last = None
    for attempt in range(METADATA_API_RETRIES):
        _last_metadata_attempts = attempt + 1
        try:
            return _http_json(url, timeout_s=OPENMETEO_METADATA_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001
            last = exc
            if not _is_transient_error(exc):
                raise  # errore NON transitorio (4xx/altro): propagare SUBITO
            if attempt + 1 >= METADATA_API_RETRIES:
                break
            delay = _backoff_delay(METADATA_RETRY_BASE_S, attempt)
            print("[common] Metadata API retry %d/%d in %.1fs: %s"
                  % (attempt + 1, METADATA_API_RETRIES, delay, exc))
            time.sleep(delay)
    raise RuntimeError("Metadata API unavailable after %d retries: %s"
                       % (METADATA_API_RETRIES, last))


# ---------------------------------------------------------------------------
# Best Match sentinel canary + fingerprint (1.0.0.8) + INITIAL BOOTSTRAP (G)
# ---------------------------------------------------------------------------
def best_match_sentinels():
    """6 capoluoghi-sentinella (aree orografiche/regime diverse). Coordinate
    IDENTICHE ai punti reali pubblicati (capoluogo, coordIdx 0 di regions_data):
    la fingerprint pubblicata e quella del canary si confrontano su stessa base."""
    regions = {r["sigla"]: r for r in _load_regions()}
    out = []
    for s in BEST_MATCH_SENTINEL_SIGLAS:
        r = regions.get(s)
        if r is None:
            continue
        out.append({"sigla": s, "area": BEST_MATCH_SENTINEL_AREAS.get(s, "?"),
                    "lat": r["lat"], "lon": r["lon"]})
    return out


def best_match_sentinel_payload(points_data, day0):
    """Estrae dal dataset derivato (o dal raw) i dati best_match SOLO dei
    capoluoghi-sentinella (coordIdx 0): base condivisa per la fingerprint."""
    by_sigla = {s: {"weathercode": [], "precipitation": []} for s in BEST_MATCH_SENTINEL_SIGLAS}
    sigla_set = set(BEST_MATCH_SENTINEL_SIGLAS)
    for p in (points_data or []):
        if not isinstance(p, dict) or p.get("coordIdx") != 0 or p.get("sigla") not in sigla_set:
            continue
        bm = (p.get("models") or {}).get("best_match") or {}
        h = bm.get("hourly") or {}
        by_sigla[p["sigla"]] = {
            "weathercode": list(h.get("weathercode") or []),
            "precipitation": list(h.get("precipitation") or []),
        }
    return {"day0": day0, "sentinels": by_sigla}


def fingerprint_best_match(payload):
    """SHA-256 deterministico sul payload sentinella (chiavi ordinate, JSON
    canonico). Indipendente da generation-time: riflette SOLO il contenuto."""

    def canon(v):
        if isinstance(v, dict):
            return {k: canon(v[k]) for k in sorted(v.keys())}
        if isinstance(v, list):
            return [canon(x) for x in v]
        return v

    blob = json.dumps(canon(payload), separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def is_bootstrap_pending():
    """PARTE G (1.0.0.8) — stato iniziale FIRST RUN / NO DATASET. Vero quando:
    state assente (no run ecmwf processato) O dataset live assente (data/latest)
    O fingerprint Best Match assente. MAI interpretato come 'no change' o
    'already processed': attiva l'INITIAL DATASET BOOTSTRAP (fetch reale)."""
    state = load_run_state()
    ecmwf = (state.get("last_model_runs") or {}).get("ecmwf_ifs") or {}
    bm = (state.get("last_model_runs") or {}).get("best_match") or {}
    has_processed = bool(state.get("last_processed_key")) and state.get("status") == "live"
    has_dataset = METADATA_JSON.exists() and POINTS_JSON.exists() and PROVINCES_JSON.exists()
    has_ecmwf_run = ecmwf.get("last_run_initialisation_time") is not None
    has_bm_fp = bool(bm.get("last_fingerprint"))
    return not (has_processed and has_dataset and has_ecmwf_run and has_bm_fp)


# ---------------------------------------------------------------------------
# API USAGE GUARDRAILS (data/state/api_usage.json) — OSSERVABILITA' + protezioni
# ---------------------------------------------------------------------------
_last_request_at = 0.0


def usage_day_key(dt=None):
    """Chiave giorno (UTC) per il conteggio del consumo API."""
    d = dt or _dt.datetime.now(_dt.timezone.utc)
    return d.strftime("%Y-%m-%d")


def load_usage_state():
    if API_USAGE_JSON.exists():
        try:
            st = json.loads(API_USAGE_JSON.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            st = {}
    else:
        st = {}
    st.setdefault("last_update", None)
    gr = st.setdefault("api_usage_guardrails", dict(API_GUARDRAILS_DEFAULT))
    for k, v in API_GUARDRAILS_DEFAULT.items():
        gr.setdefault(k, v)
    migrated = "daily_limit" in st
    if migrated:
        gr["daily_safety_ceiling"] = int(st.pop("daily_limit"))
    st.setdefault("days", {})
    if migrated:
        save_usage_state(st)
    return st


def save_usage_state(st):
    DATA_STATE.mkdir(parents=True, exist_ok=True)
    st["last_update"] = now_iso()
    with open(API_USAGE_JSON, "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


_API_USAGE_FIELDS = ("requests", "successful", "failed", "checks",
                     "canary_requests", "forecast_requests", "retries",
                     "batches", "locations", "bytes",
                     "environment_requests", "http_429")
# L6 (1.2.4.1): telemetria BUFFERIZZATA in memoria. I contatori si accumulano
# in _API_USAGE_PENDING (per giorno) e vengono flushati su: (a) apertura di una
# lettura (usage_today -> available_today/guard_planned_requests/budget_ok_for),
# (b) soglia di accumulo, (c) atexit. Prima: 1 write JSON per record; ora:
# ~1 write per ciclo batch. Tradeoff dichiarato: un crash tra un record e il
# flush successivo può perdere SOLO i contatori più recenti non ancora flushati.
# Nessun contatore è usato per bloccare (solo osservabilità + hard ceiling, che
# legge DOPO il flush via usage_today).
_API_USAGE_PENDING = {}
_API_USAGE_PENDING_N = 0
_API_USAGE_PENDING_FLUSH_THRESHOLD = 32


def _flush_api_usage_pending(day=None):
    """Scrive su stato i contatori bufferizzati in memoria. day = chiave
    giornaliera specifica; None = TUTTI i giorni pendenti (soglia e atexit).
    MAI chiamata da load_usage_state/guardrails (restano read-only)."""
    global _API_USAGE_PENDING_N
    if not _API_USAGE_PENDING:
        return
    st = load_usage_state()
    hist = st.setdefault("days", {})
    keys = [day] if day is not None else list(_API_USAGE_PENDING.keys())
    for key in keys:
        pend = _API_USAGE_PENDING.pop(key, None)
        if not pend:
            continue
        d = hist.setdefault(key, dict.fromkeys(_API_USAGE_FIELDS, 0))
        for field in _API_USAGE_FIELDS:
            add = pend.get(field, 0)
            if add:
                d[field] = d.get(field, 0) + add
    save_usage_state(st)
    _API_USAGE_PENDING_N = 0


atexit.register(_flush_api_usage_pending)


def guardrails():
    """Config guardrails attiva (dallo stato; default da API_GUARDRAILS_DEFAULT)."""
    return load_usage_state().get("api_usage_guardrails", dict(API_GUARDRAILS_DEFAULT))


def effective_budget():
    """Ceiling di sicurezza giornaliero (guardrails). Alias compatibile."""
    return int(guardrails().get("daily_safety_ceiling", API_DAILY_LIMIT))


def usage_today(day=None):
    _flush_api_usage_pending(day)
    key = day or usage_day_key()
    d = load_usage_state().get("days", {}).get(key, {})
    return {
        "requests": d.get("requests", 0),
        "successful": d.get("successful", 0),
        "failed": d.get("failed", 0),
        "checks": d.get("checks", 0),
        "canary_requests": d.get("canary_requests", 0),
        "forecast_requests": d.get("forecast_requests", 0),
        "retries": d.get("retries", 0),
        "batches": d.get("batches", 0),
        "locations": d.get("locations", 0),
        "bytes": d.get("bytes", 0),
        "environment_requests": d.get("environment_requests", 0),
        "http_429": d.get("http_429", 0),
    }


def available_today(day=None):
    """Richieste ancora sotto il ceiling (usata SOLO come guardia del canary)."""
    return max(0, effective_budget() - usage_today(day)["requests"])


def budget_ok_for(extra_requests=1):
    """FIX PIPELINE 1.0.0.8 — budget residuo per richieste AGGIUNTIVE da fare ora
    (es. un re-tentativo API): True se il tetto di sicurezza NON verrebbe
    superato. Schema: richiesta -> errore retryable -> CONTROLLO BUDGET PRIMA di
    ogni retry -> retry o stop. Nessuna prenotazione preventiva: si controlla
    SOLO al momento del retry. Guardrails disabilitati -> sempre True."""
    g = guardrails()
    if not g.get("enabled", True):
        return True
    if not g.get("hard_stop_enabled", True):
        return True
    return usage_today()["requests"] + int(extra_requests) <= effective_budget()


def record_api_usage(requests=0, failed=0, successful=0, batches=0, locations=0,
                     bytes_=0, checks=0, canary=0, forecast=0, retries=0, day=None,
                     environment=0, http_429=0):
    """OSSERVABILITA' guardrails: contatori telemetrici giornalieri separati per
    tipo (checks leggeri Metadata, canary Best Match, fetch full forecast, retry,
    failed, successful). Registra e basta — NON blocca (il blocco è del solo
    hard ceiling in guard_planned_requests).

    L6 (1.2.4.1): bufferizzato in memoria — api_usage.json viene scritto su
    lettura (usage_today), su soglia di accumulo e all'uscita, non a ogni
    record."""
    global _API_USAGE_PENDING_N
    key = day or usage_day_key()
    delta = {"requests": requests, "successful": successful, "failed": failed,
             "checks": checks, "canary_requests": canary,
             "forecast_requests": forecast, "retries": retries,
             "batches": batches, "locations": locations, "bytes": bytes_,
             "environment_requests": environment, "http_429": http_429}
    pend = _API_USAGE_PENDING.setdefault(key, {})
    for field, value in delta.items():
        if value:
            pend[field] = pend.get(field, 0) + value
    _API_USAGE_PENDING_N += 1
    if _API_USAGE_PENDING_N >= _API_USAGE_PENDING_FLUSH_THRESHOLD:
        _flush_api_usage_pending()


def guard_planned_requests(planned_requests):
    """PRE-FLIGHT GUARDRAIL (anti loop/retry infiniti/fetch duplicati/runaway/
    richieste massive accidentali): un piano parte se il tetto di sicurezza NON
    verrebbe superato (usate + pianificate <= ceiling). NON blocca per
    razionamento preventivo: consumi alti sotto il tetto producono solo WARN
    (osservabilità), il fetch reale prosegue. Schema ritornato (contratto
    stabile): {ok, planned, available, worst, reason}."""
    g = guardrails()
    used = usage_today()["requests"]
    ceiling = effective_budget()
    avail = max(0, ceiling - used)
    if not g.get("enabled", True):
        return {"ok": True, "planned": planned_requests, "available": avail,
                "worst": planned_requests * RETRY_LIMIT, "warned": False, "reason": None}
    projected = used + planned_requests
    frac = g.get("warn_threshold_fraction", 0.8) or 0.0
    warned = frac > 0.0 and used >= ceiling * frac
    if warned:
        print("[guardrails] OSSERVAZIONE (nessun blocco): usate oggi=%d >= %.0f%% "
              "del ceiling %d." % (used, frac * 100, ceiling))
    blocked = g.get("hard_stop_enabled", True) and projected > ceiling
    reason = None if not blocked else (
        "HARD SAFETY CEILING: usate oggi=%d, richieste pianificate=%d, tetto=%d. "
        "Safe skip (niente fetch oltre il tetto); retry al ciclo successivo." % (
            used, planned_requests, ceiling))
    return {"ok": not blocked, "planned": planned_requests, "available": avail,
            "worst": planned_requests * RETRY_LIMIT, "warned": warned, "reason": reason}


def ensure_api_budget(planned_requests):
    """Alias retro-compatibile di guard_planned_requests (contratto invariato)."""
    return guard_planned_requests(planned_requests)


def unique_coordinates(points, digits=4):
    """Dedup delle coordinate reali (round ~11 m). Ritorna liste
    [lat, lon, [punti indices]] ordinati per primo indice (ordine dell'app)."""
    out = []
    seen = {}
    for p in sorted(points, key=lambda x: x["index"]):
        key = (round(p["lat"], digits), round(p["lon"], digits))
        if key in seen:
            seen[key][2].append(p["index"])
        else:
            e = [key[0], key[1], [p["index"]]]
            seen[key] = e
            out.append(e)
    return out


def _pace_next_request():
    """Spaziatura minima tra richieste (anti minutely-limit)."""
    global _last_request_at
    now = time.monotonic()
    wait = (_last_request_at + API_MIN_REQUEST_INTERVAL_S) - now
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def _optional_field_ok(name, values, units):
    """True se un parametro OPZIONALE e' utilizzabile per quel punto/modello.

    Regola (misurata il 2026-10-27): serve ALMENO un valore non nullo E, se
    l'unita' e' dichiarata, una delle unita' ammesse per il campo. Un array
    [null x72] con unit "undefined" e' esattamente cio' che l'API restituisce
    per i modelli che non hanno `visibility`: non e' un dato.
    """
    if not isinstance(values, (list, tuple)) or not values:
        return False
    if all(v is None for v in values):
        return False
    allowed = HOURLY_OPTIONAL_UNITS.get(name)
    if allowed and isinstance(units, dict):
        unit = units.get(name)
        if unit is not None and unit not in allowed:
            return False
    return True


def hourly_record_fields(hourly, units=None):
    """Estrae dal blocco `hourly` di Open-Meteo i campi da PUBBLICARE.

    Ritorna (fields, dropped): `fields` contiene i campi obbligatori presenti,
    nell'ordine di `HOURLY_FIELDS`; `dropped` elenca i parametri OPZIONALI
    scartati perche' vuoti (tutti null) o con unita' non ammessa. Nessuna
    eccezione: un campo assente e' semplicemente assente (la presenza reale e'
    decisa dalla risposta), un opzionale vuoto NON entra nel JSON.
    """
    fields = {}
    dropped = []
    hourly = hourly or {}
    for name in HOURLY_FIELDS:
        if name not in hourly:
            continue
        if name in HOURLY_OPTIONAL_SET and not _optional_field_ok(
                name, hourly.get(name), units):
            dropped.append(name)
            continue
        fields[name] = hourly[name]
    return fields, dropped


def _optional_params_in_error(msg):
    """Nomi di HOURLY_OPTIONAL_PARAMS citati in un messaggio d'errore 400.

    Se il messaggio non nomina nessun parametro ma parla di `hourly` non
    valido, si considera responsabile l'INSIEME degli opzionali (e' l'unica
    differenza rispetto alla richiesta storica). Ritorna una tupla
    (eventualmente vuota: in quel caso l'errore NON e' nostro e va propagato).
    """
    text = (msg or "").lower()
    named = tuple(p for p in HOURLY_OPTIONAL_PARAMS if p.lower() in text)
    if named:
        return named
    if "hourly" in text and ("invalid" in text or "not available" in text
                             or "unknown" in text):
        return tuple(HOURLY_OPTIONAL_PARAMS)
    return ()


def fetch_source_batch(lats, lons, models=DUAL_MODELS, forecast_days=FORECAST_DAYS,
                       hourly=None):
    """One batched multi-location request (<=BATCH_MAX_LOCATIONS locations),
    pace-limited, with LIMITED exponential backoff. Only THIS batch is retried.

    `hourly` (default `HOURLY_PARAMS`) e' la lista dei campi orari; serve ai
    test per forzare la forma storica.

    FALLBACK OPZIONALE (silenzioso per il ciclo): se l'API risponde 400 citando
    un parametro di `HOURLY_OPTIONAL_PARAMS`, la richiesta viene ripetuta UNA
    volta con `HOURLY_PARAMS_REQUIRED` e il batch prosegue senza quel campo.
    Un 400 su un campo OBBLIGATORIO non viene ritentato: si propaga.

    Returns the parsed response. Raises RuntimeError with the API reason on
    hard failures (e.g. 429 after retries, 5xx after retries)."""
    params = {
        "latitude": ",".join(str(x) for x in lats),
        "longitude": ",".join(str(x) for x in lons),
        "hourly": hourly or HOURLY_PARAMS,
        "daily": DAILY_PARAMS,
        "timezone": "Europe/Rome",
        "forecast_days": str(forecast_days),
    }
    if models:
        params["models"] = models
    url = OPENMETEO_BASE + "?" + urllib.parse.urlencode(params)
    last_err = None
    delay = 0.0
    # Il retry del fallback opzionale non passa dal gate di budget: e' la
    # STESSA richiesta corretta una volta (senza gli opzionali), non un
    # tentativo aggiuntivo su un errore transitorio.
    fallback_retry = False
    for attempt in range(RETRY_LIMIT):
        if attempt > 0 and not fallback_retry and not budget_ok_for(1):
            raise RuntimeError(
                "Open-Meteo: budget insufficiente per il retry (tetto giornaliero "
                "raggiunto, FIX 1.0.0.8: nessuna prenotazione preventiva, nessun "
                "retry oltre il tetto). Errore precedente: %r" % last_err)
        fallback_retry = False
        if delay > 0:
            time.sleep(delay)
        _pace_next_request()
        try:
            data = _http_json(url)
            if isinstance(data, dict) and data.get("error"):
                raise RuntimeError("Open-Meteo API error: " + str(data.get("reason")))
            return data
        except urllib.error.HTTPError as exc:  # HTTP status error
            last_err = exc
            body = b""
            try:
                body = exc.read()
            except Exception:  # noqa: BLE001
                pass
            msg = body.decode("utf-8", "replace")
            # FALLBACK OPZIONALE: un 400 che cita un parametro di
            # HOURLY_OPTIONAL_PARAMS non e' un guasto del ciclo. Si ripete UNA
            # volta la richiesta senza gli opzionali: il batch prosegue e la
            # copertura del campo finisce nel manifest (`hourly_optional`).
            if exc.code == 400 and params["hourly"] != HOURLY_PARAMS_REQUIRED:
                dropped = _optional_params_in_error(msg)
                if dropped:
                    params["hourly"] = HOURLY_PARAMS_REQUIRED
                    url = (OPENMETEO_BASE + "?"
                           + urllib.parse.urlencode(params))
                    delay = 0.0
                    fallback_retry = True
                    print("[openmeteo] parametro opzionale rifiutato dall'API "
                          "(%s): richiesta ripetuta senza (fallback, il ciclo "
                          "prosegue)" % ",".join(dropped))
                    continue
            if exc.code == 429 or ("limit" in msg.lower() and "minutely" in msg.lower()):
                delay = 60.0  # Open-Meteo: "try again in one minute"
            elif exc.code >= 500:
                delay = _backoff_delay(RETRY_BACKOFF_BASE_S, attempt)
            else:
                raise
        except RuntimeError as exc:  # in-body API error (transient possible)
            last_err = exc
            delay = _backoff_delay(RETRY_BACKOFF_BASE_S, attempt)
        except Exception as exc:  # noqa: BLE001  (network/JSON/timeout)
            last_err = exc
            delay = _backoff_delay(RETRY_BACKOFF_BASE_S, attempt)
    raise RuntimeError("Open-Meteo source fetch failed after %d tentativi: %s" % (RETRY_LIMIT, last_err))


def fetch_best_match_check(lats, lons):
    """Canary LEGGERO Best Match: UNA richiesta multi-location (sentinelle) con
    SOLO weathercode+precipitation orarie. Piccolo volume, stesso client con
    pacing e backoff limitato. Conteggiata 1 richiesta forecast nel ceiling.

    ORIZZONTE: PUBLISH_DAYS (72 ore), NON FORECAST_DAYS. La fingerprint del
    canary deve restare confrontabile con quella calcolata da publish_dataset.py
    sulle 72 ore PUBBLICATE (`best_match_sentinel_payload`): chiedere 168 ore
    la renderebbe diversa a ogni ciclo e il refresh Best Match partirebbe
    sempre (falso "cambiato"). 72 ore bastano come rilevatore di contenuto."""
    params = {
        "latitude": ",".join(str(x) for x in lats),
        "longitude": ",".join(str(x) for x in lons),
        "hourly": BEST_MATCH_CHECK_HOURLY,
        "timezone": TIMEZONE,
        "forecast_days": str(PUBLISH_DAYS),
        "models": "best_match",
    }
    url = OPENMETEO_BASE + "?" + urllib.parse.urlencode(params)
    last_err = None
    delay = 0.0
    for attempt in range(RETRY_LIMIT):
        if attempt > 0 and not budget_ok_for(1):
            raise RuntimeError(
                "Best Match: budget insufficiente per il retry del canary (tetto "
                "giornaliero raggiunto, FIX 1.0.0.8: nessun retry oltre il tetto). "
                "Errore precedente: %r" % last_err)
        if delay > 0:
            time.sleep(delay)
        _pace_next_request()
        try:
            data = _http_json(url)
            if isinstance(data, dict) and data.get("error"):
                raise RuntimeError("Open-Meteo API error: " + str(data.get("reason")))
            return data
        except urllib.error.HTTPError as exc:  # HTTP status error
            last_err = exc
            body = b""
            try:
                body = exc.read()
            except Exception:  # noqa: BLE001
                pass
            msg = body.decode("utf-8", "replace")
            if exc.code == 429 or ("limit" in msg.lower() and "minutely" in msg.lower()):
                delay = 60.0  # Open-Meteo: "try again in one minute"
            elif exc.code >= 500:
                delay = _backoff_delay(RETRY_BACKOFF_BASE_S, attempt)
            else:
                raise
        except RuntimeError as exc:  # in-body API error (transient possible)
            last_err = exc
            delay = _backoff_delay(RETRY_BACKOFF_BASE_S, attempt)
        except Exception as exc:  # noqa: BLE001  (network/JSON/timeout)
            last_err = exc
            delay = _backoff_delay(RETRY_BACKOFF_BASE_S, attempt)
    raise RuntimeError("Best Match sentinel check failed after %d tentativi: %s" % (RETRY_LIMIT, last_err))


def split_dual_response_element(el):
    """Extract per-model records {daily, hourly, elevation} from one response element.

    Element shapes supported:
      - element has 'best_match'/'ecmwf_ifs' sub-objects (dual, per location)
      - element has daily/hourly directly (single model)
    Returns dict model_id -> {'daily':..., 'hourly':..., 'elevation':...}
    """
    out = {}
    models = ["best_match", "ecmwf_ifs"]
    if el.get(models[0]) or el.get(models[1]):
        for m in models:
            sub = el.get(m)
            if sub and sub.get("daily") and sub.get("hourly"):
                out[m] = {
                    "daily": sub["daily"],
                    "hourly": sub["hourly"],
                    "elevation": sub.get("elevation"),
                }
    elif el.get("daily") and el.get("hourly"):
        out["best_match"] = {"daily": el["daily"], "hourly": el["hourly"],
                             "elevation": el.get("elevation")}
    return out


def response_locations(data):
    """Multiple locations -> list of elements; single location -> [element]."""
    if isinstance(data, list):
        return data
    return [data]


# ---------------------------------------------------------------------------
# Run state
# ---------------------------------------------------------------------------
def load_run_state():
    if LAST_MODEL_RUN.exists():
        try:
            return json.loads(LAST_MODEL_RUN.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_run_state(state):
    DATA_STATE.mkdir(parents=True, exist_ok=True)
    with open(LAST_MODEL_RUN, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def unix_to_iso_utc(ts):
    if ts is None:
        return None
    try:
        return _dt.datetime.fromtimestamp(int(ts), _dt.timezone.utc).isoformat()
    except Exception:  # noqa: BLE001
        return None


def mkdirs(*paths):
    for p in paths:
        Path(p).mkdir(parents=True, exist_ok=True)


def write_json_atomic(path, payload, indent=None, separators=None):
    """Scrittura JSON ATOMICA: file temporaneo nella stessa directory + os.replace.

    Usata per i payload aggiuntivi (estensione oraria) dove un file a meta'
    scrittura non deve mai essere pubblicato: os.replace e' atomico sul
    filesystem, quindi un lettore vede il file vecchio O quello nuovo.
    Ritorna (byte, sha256) del contenuto scritto, per il report del build.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=indent, separators=separators,
                      ensure_ascii=False)
    blob = text.encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + "-", suffix=".tmp",
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        os.replace(tmp, str(path))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return len(blob), hashlib.sha256(blob).hexdigest()


def r2(x, nd=2):
    """Round helper; keep ints int when the source value is integral."""
    if x is None:
        return x
    try:
        if isinstance(x, int):
            return x
        r = round(x, nd)
        if r == int(r):
            return int(r)
        return r
    except Exception:  # noqa: BLE001
        return x