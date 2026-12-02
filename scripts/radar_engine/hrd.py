#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Meteorisk Radar Engine — hrd.py (1.3.0.90)

Lettore del prodotto RAW **Heavy Rain Detection (HRD)** del Radar-DPC.

Perche' esiste (MISURATO il 2026-12-01):
  - `findLastProductByType?type=HRD` -> HTTP **404**: il prodotto non e'
    annunciato dall'API, quindi non e' raggiungibile con il polling usato per
    VMI/VIL/ETM.
  - `POST /downloadProduct {"productType":"HRD","productDate":<slot>}` -> HTTP
    **200** con corpo TEXT che e' uno **ZIP in base64** contenente
    `.shp` + `.shx` + `.dbf`.
  - con pioggia intensa assente il ZIP e' di **521 byte** e il DBF ha **0
    record**: NON e' un errore, e' "nessun poligono HRD in questo slot".
  - campi DBF (ordine reale misurato): `Name, Time, Area, HRI, SSI, SRI, VMI,
    VIL, POH, ETM, TOP, LGT, Pers, SRT, SRT_3, SRT_6, Vel, Dir`.
  - geometria: shapefile **tipo 5 (Polygon)**, coordinate **lon/lat WGS84**
    (bbox 7,83-14,42 E / 39,40-45,64 N sui 4 campioni non vuoti esaminati).

Questo dato e' **AFFIANCATO** allo stack severo del motore: `HRI` e `SSI` sono
indici gia' calcolati da DPC, NON sostituiscono il nostro SOI/severe_stack e
non vengono usati per cambiare nessun campo esistente.
"""

import base64
import binascii
import io
import math
import struct
import zipfile

SCHEMA = "meteorisk.dpc_hrd/1"
SOURCE = "Radar-DPC HRD (raw shapefile ZIP via /downloadProduct)"
REFERENCE = (
    "DPC HRD — Heavy Rain Detection: HRI/SSI sono indici GIA' CALCOLATI da "
    "DPC sul poligono; pubblicati come CONFRONTO, non sostituiscono lo stack "
    "severo del motore (SOI/severe_stack). Persistenza, moto e direzione sono "
    "quelli dichiarati dal prodotto DPC."
)
EMPTY_NULL_REASON = "dpc_hrd_empty_no_heavy_rain"
UNAVAILABLE_NULL_REASON = "dpc_hrd_unavailable"

LIMITS = [
    "Le unita' dei campi DBF sono DEDOTTE dai valori e dal nome (Area km2, "
    "Vel m/s, Dir gradi, Pers min): il pacchetto DPC non allega un dizionario.",
    "La convenzione di Dir (da dove viene / verso dove va) NON e' documentata "
    "nel prodotto: il valore e' pubblicato senza interpretazione.",
    "LGT non ha una descrizione DPC verificata in questa sede: resta il valore "
    "grezzo del DBF.",
    "ZIP da 0 record = nessuna pioggia intensa rilevata in quello slot, non un "
    "guasto.",
]

# Nomi DBF -> chiavi pubblicate (stessi nomi del prodotto: nessuna rinomina
# che nasconda la provenienza). I valori numerici restano float o None.
FIELD_ORDER = (
    "Name", "Time", "Area", "HRI", "SSI", "SRI", "VMI", "VIL", "POH", "ETM",
    "TOP", "LGT", "Pers", "SRT", "SRT_3", "SRT_6", "Vel", "Dir",
)

FIELD_UNITS = {
    "Area": "km2",
    "HRI": "indice DPC (0-1)",
    "SSI": "indice DPC (0-1)",
    "SRI": "mm/h",
    "VMI": "dBZ",
    "VIL": "kg/m2",
    "POH": "frazione (0-1)",
    "ETM": "m",
    "TOP": "m",
    "LGT": "valore grezzo DPC",
    "Pers": "min",
    "SRT": "mm",
    "SRT_3": "mm",
    "SRT_6": "mm",
    "Vel": "m/s",
    "Dir": "gradi",
}

# Sentinelle osservate nei DBF reali (es. Vel=-9999 e Dir=-9999 quando DPC non
# calcola il moto del poligono). Pubblicarle come numeri sarebbe un valore
# inventato: diventano None e finiscono in `missing_fields` del record.
SENTINEL_VALUES = (-9999.0, -999.0)


def _to_float(text):
    text = (text or "").strip()
    if not text or text in (".", "-", "N/A"):
        return None
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value in SENTINEL_VALUES:
        return None
    return value


def decode_zip_bytes(payload):
    """Ritorna i byte dello ZIP da un corpo che puo' essere base64 o binario.

    MISURATO: `/downloadProduct` per HRD risponde `application/zip` ma il corpo
    e' **testo base64** (comincia con `UEsDBBQ`). Accettare anche il binario
    rende il lettore robusto a un cambio di content-type lato DPC.
    """
    if isinstance(payload, str):
        payload = payload.encode("ascii", "strict")
    raw = bytes(payload or b"")
    stripped = raw.strip()
    if stripped[:4] == b"PK\x03\x04" or stripped[:4] == b"PK\x05\x06":
        return stripped
    try:
        decoded = base64.b64decode(stripped, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("hrd_payload_not_base64_zip") from exc
    if decoded[:4] not in (b"PK\x03\x04", b"PK\x05\x06"):
        raise ValueError("hrd_payload_not_zip")
    return decoded


def _parse_dbf(data):
    """DBF dBase III -> (fields, records). Nessuna dipendenza esterna."""
    if len(data) < 32:
        raise ValueError("dbf_truncated_header")
    nrec = struct.unpack("<I", data[4:8])[0]
    header_len = struct.unpack("<H", data[8:10])[0]
    record_len = struct.unpack("<H", data[10:12])[0]
    if header_len < 33 or record_len < 1:
        raise ValueError("dbf_invalid_header")
    fields = []
    pos = 32
    while pos + 32 <= header_len and data[pos] != 0x0D:
        name = data[pos:pos + 11].split(b"\x00", 1)[0].decode(
            "ascii", "replace").strip()
        ftype = chr(data[pos + 11])
        flen = data[pos + 16]
        fdec = data[pos + 17]
        fields.append({"name": name, "type": ftype,
                       "length": int(flen), "decimals": int(fdec)})
        pos += 32
    if not fields:
        raise ValueError("dbf_no_fields")
    records = []
    off = header_len
    for _ in range(nrec):
        rec = data[off:off + record_len]
        off += record_len
        if len(rec) < record_len:
            break
        if rec[0:1] == b"*":          # record cancellato
            continue
        values = {}
        p = 1
        for field in fields:
            raw = rec[p:p + field["length"]]
            p += field["length"]
            text = raw.decode("latin-1", "replace").strip()
            if field["type"] in ("N", "F"):
                values[field["name"]] = _to_float(text)
            elif field["type"] == "L":
                values[field["name"]] = (
                    text.upper() in ("Y", "T") if text else None)
            else:
                values[field["name"]] = text
        records.append(values)
    return fields, records


def _parse_shp(data):
    """Shapefile -> lista di geometrie GeoJSON (Polygon) o None per record."""
    if len(data) < 100:
        raise ValueError("shp_truncated_header")
    shapes = []
    off = 100
    while off + 8 <= len(data):
        _num, content_len = struct.unpack(">ii", data[off:off + 8])
        off += 8
        content = data[off:off + content_len * 2]
        off += content_len * 2
        if len(content) < 4:
            shapes.append(None)
            continue
        shape_type = struct.unpack("<i", content[:4])[0]
        if shape_type == 0:
            shapes.append(None)
            continue
        if shape_type not in (5, 15, 25):
            raise ValueError("shp_unsupported_shape_type:%s" % shape_type)
        if len(content) < 44:
            shapes.append(None)
            continue
        nparts, npoints = struct.unpack("<ii", content[36:44])
        if nparts < 0 or npoints < 0:
            raise ValueError("shp_invalid_parts")
        parts_off = 44
        points_off = parts_off + 4 * nparts
        if len(content) < points_off + 16 * npoints:
            raise ValueError("shp_truncated_points")
        parts = list(struct.unpack("<%di" % nparts,
                                   content[parts_off:points_off])) \
            if nparts else [0]
        points = [struct.unpack("<2d", content[points_off + 16 * j:
                                               points_off + 16 * j + 16])
                  for j in range(npoints)]
        rings = []
        for k, start in enumerate(parts):
            end = parts[k + 1] if k + 1 < len(parts) else npoints
            ring = [[round(float(x), 6), round(float(y), 6)]
                    for x, y in points[start:end]]
            if len(ring) < 3:
                continue
            if ring[0] != ring[-1]:
                ring.append(list(ring[0]))
            rings.append(ring)
        shapes.append({"type": "Polygon", "coordinates": rings}
                      if rings else None)
    return shapes


def _geometry_bbox(geom):
    if not isinstance(geom, dict):
        return None
    xs = []
    ys = []
    for ring in geom.get("coordinates") or []:
        for point in ring:
            xs.append(float(point[0]))
            ys.append(float(point[1]))
    if not xs or not ys:
        return None
    return [min(xs), min(ys), max(xs), max(ys)]


def parse_hrd_zip(payload):
    """ZIP HRD (base64 o binario) -> payload pubblico `meteorisk.dpc_hrd/1`.

    Non solleva per uno ZIP vuoto: 0 record e' uno stato valido (`empty=True`).
    Solleva ValueError se il payload non e' uno ZIP o manca DBF/SHP.
    """
    raw = decode_zip_bytes(payload)
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ValueError("hrd_zip_corrupt") from exc
    names = archive.namelist()
    dbf_name = next((n for n in names if n.lower().endswith(".dbf")), None)
    shp_name = next((n for n in names if n.lower().endswith(".shp")), None)
    if dbf_name is None or shp_name is None:
        raise ValueError("hrd_zip_missing_dbf_or_shp")
    fields, raw_records = _parse_dbf(archive.read(dbf_name))
    shapes = _parse_shp(archive.read(shp_name))

    records = []
    for index, values in enumerate(raw_records):
        geometry = shapes[index] if index < len(shapes) else None
        record = {"id": index}
        for key in FIELD_ORDER:
            record[key] = values.get(key)
        # Campi DBF non previsti da FIELD_ORDER: nessuno scarto silenzioso.
        for key, value in values.items():
            record.setdefault(key, value)
        record["missing_fields"] = [
            key for key in FIELD_ORDER
            if key not in ("Name", "Time") and record.get(key) is None]
        record["geometry"] = geometry
        record["bbox"] = _geometry_bbox(geometry)
        records.append(record)

    bbox = None
    for record in records:
        box = record.get("bbox")
        if not box:
            continue
        if bbox is None:
            bbox = list(box)
        else:
            bbox = [min(bbox[0], box[0]), min(bbox[1], box[1]),
                    max(bbox[2], box[2]), max(bbox[3], box[3])]

    return {
        "schema": SCHEMA,
        "source": SOURCE,
        "reference": REFERENCE,
        "empty": len(records) == 0,
        "records_total": len(records),
        "records": records,
        "fields": [f["name"] for f in fields],
        "field_units": dict(FIELD_UNITS),
        "sentinel_values": list(SENTINEL_VALUES),
        "bbox": bbox,
        "zip_bytes": len(raw),
        "zip_files": names,
        "limits": list(LIMITS),
    }


def empty_payload(status, null_reason, slot_iso=None, zip_bytes=None):
    """Payload senza poligoni, con motivo esplicito (mai un buco silenzioso)."""
    return {
        "schema": SCHEMA,
        "status": status,
        "source": SOURCE,
        "reference": REFERENCE,
        "slot": slot_iso,
        # `empty` descrive il PRODOTTO (0 poligoni), non l'esito del download:
        # uno stato "unavailable" non e' un prodotto vuoto.
        "empty": status == "empty",
        "records_total": 0,
        "records": [],
        "fields": list(FIELD_ORDER),
        "field_units": dict(FIELD_UNITS),
        "sentinel_values": list(SENTINEL_VALUES),
        "bbox": None,
        "zip_bytes": zip_bytes,
        "null_reason": null_reason,
        "limits": list(LIMITS),
    }


def fetch_hrd(config, slot_ms, downloader=None, warnings=None):
    """Scarica e legge l'HRD per uno slot ESPLICITO.

    Il prodotto NON e' annunciato da `findLastProductByType` (404), quindi lo
    slot si chiede direttamente a `downloadProduct`: il chiamante passa il
    timestamp del frame di riferimento.

    Non solleva MAI: un errore diventa `status="unavailable"` con motivo.
    Un run senza pioggia intensa diventa `status="empty"`, che NON degrada il
    run (e' lo stato normale del prodotto).
    """
    from . import source_dpc as _source

    warnings = warnings if warnings is not None else []
    slot_iso = None
    try:
        import datetime as _dt
        slot_iso = _dt.datetime.fromtimestamp(
            int(slot_ms) / 1000.0, _dt.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OSError):
        slot_iso = None
    try:
        src = (config or {}).get("source") or {}
        fn = downloader or _source.download_product_payload
        payload_bytes = fn(
            "HRD", int(slot_ms),
            api_base=src.get("api_base"),
            origin=src.get("origin_header"),
            timeout_s=src.get("http_timeout_s", 30),
            download_timeout_s=src.get("download_timeout_s", 60),
            retries=src.get("max_download_retries", 2),
        )
    except Exception as exc:
        reason = "{}:{}".format(exc.__class__.__name__, exc)
        if warnings is not None and reason not in warnings:
            warnings.append("hrd: download fallito (%s)" % reason)
        return empty_payload("unavailable", UNAVAILABLE_NULL_REASON,
                             slot_iso=slot_iso)
    try:
        parsed = parse_hrd_zip(payload_bytes)
    except ValueError as exc:
        reason = "parse:%s" % exc
        if warnings is not None and reason not in warnings:
            warnings.append("hrd: %s" % reason)
        return empty_payload("unavailable",
                             "dpc_hrd_parse_error:%s" % exc,
                             slot_iso=slot_iso)
    parsed["status"] = "empty" if parsed["empty"] else "ok"
    parsed["slot"] = slot_iso
    parsed["null_reason"] = EMPTY_NULL_REASON if parsed["empty"] else None
    parsed["note"] = (
        "0 poligoni: nessuna pioggia intensa rilevata da DPC in questo slot "
        "(non e' un errore)." if parsed["empty"] else None)
    return parsed


def _point_in_ring(lon, lat, ring):
    """Ray casting: True se (lon, lat) e' dentro l'anello (bordo incluso)."""
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        # bordo: distanza al segmento ~ 0
        if ((xi == lon and yi == lat)
                or (xj == lon and yj == lat)):
            return True
        if ((yi > lat) != (yj > lat)):
            x_cross = (xj - xi) * (lat - yi) / (yj - yi) + xi
            if lon < x_cross:
                inside = not inside
        j = i
    return inside


def point_in_polygon(lon, lat, geometry):
    """Even-odd sui rings: gestisce anche i buchi senza fidarsi dell'orientamento."""
    if not isinstance(geometry, dict):
        return False
    rings = geometry.get("coordinates") or []
    hits = sum(1 for ring in rings if _point_in_ring(lon, lat, ring))
    return (hits % 2) == 1


def _segment_distance_km(lon, lat, a, b):
    """Distanza punto-segmento in km (equirettangolare locale, ~1e-3 rel.)."""
    lat0 = math.radians(lat)
    kx = 111.32 * math.cos(lat0)
    ky = 110.57

    ax = (float(a[0]) - lon) * kx
    ay = (float(a[1]) - lat) * ky
    bx = (float(b[0]) - lon) * kx
    by = (float(b[1]) - lat) * ky
    dx = bx - ax
    dy = by - ay
    if dx == 0.0 and dy == 0.0:
        return math.hypot(ax, ay)
    t = -(ax * dx + ay * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(ax + t * dx, ay + t * dy)


def distance_to_polygon_km(lon, lat, geometry):
    """Distanza minima dal bordo del poligono (0 se il punto e' dentro)."""
    if not isinstance(geometry, dict):
        return None
    if point_in_polygon(lon, lat, geometry):
        return 0.0
    best = None
    for ring in geometry.get("coordinates") or []:
        if len(ring) < 2:
            continue
        for i in range(1, len(ring)):
            dist = _segment_distance_km(lon, lat, ring[i - 1], ring[i])
            if best is None or dist < best:
                best = dist
    return best


def match_candidate(candidate, hrd_payload):
    """Confronto AFFIANCATO fra una struttura del motore e i poligoni HRD.

    - `relation="inside"`: il centroide della struttura cade dentro un poligono
      HRD; `distance_km=0`.
    - `relation="nearest"`: nessun poligono contiene il centroide; si pubblica
      comunque il piu' vicino con la sua distanza (nessuna soglia inventata).
    - se HRD e' vuoto/non disponibile: `value=null` con `null_reason`.

    Il valore NON entra in nessun indice del motore: e' un campo di confronto.
    """
    base = {
        "schema": SCHEMA,
        "source": SOURCE,
        "reference": REFERENCE,
        "not_replacement": True,
    }
    if not isinstance(hrd_payload, dict):
        base.update({"value": None,
                     "null_reason": "dpc_hrd_not_fetched"})
        return base
    status = hrd_payload.get("status")
    if status == "unavailable":
        base.update({"value": None,
                     "null_reason": hrd_payload.get("null_reason")
                     or UNAVAILABLE_NULL_REASON})
        return base
    if hrd_payload.get("empty"):
        base.update({"value": None,
                     "null_reason": EMPTY_NULL_REASON,
                     "slot": hrd_payload.get("slot")})
        return base
    lon = lat = None
    for key in ("last_observed_position", "position", "centroid_lonlat"):
        pos = (candidate or {}).get(key)
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            try:
                lon, lat = float(pos[0]), float(pos[1])
            except (TypeError, ValueError):
                continue
            break
    if lon is None or lat is None:
        base.update({"value": None,
                     "null_reason": "candidate_position_missing"})
        return base

    best = None
    for record in hrd_payload.get("records") or []:
        geom = record.get("geometry")
        dist = distance_to_polygon_km(lon, lat, geom)
        if dist is None:
            continue
        if best is None or dist < best[0]:
            best = (dist, record)
    if best is None:
        base.update({"value": None,
                     "null_reason": "dpc_hrd_no_usable_polygon"})
        return base
    dist, record = best
    base.update({
        "value": {
            "polygon_id": record.get("id"),
            "relation": "inside" if dist == 0.0 else "nearest",
            "distance_km": round(float(dist), 2),
            "Name": record.get("Name"),
            "Time": record.get("Time"),
            "Area": record.get("Area"),
            "HRI": record.get("HRI"),
            "SSI": record.get("SSI"),
            "SRI": record.get("SRI"),
            "VMI": record.get("VMI"),
            "VIL": record.get("VIL"),
            "POH": record.get("POH"),
            "ETM": record.get("ETM"),
            "TOP": record.get("TOP"),
            "LGT": record.get("LGT"),
            "Pers": record.get("Pers"),
            "SRT": record.get("SRT"),
            "SRT_3": record.get("SRT_3"),
            "SRT_6": record.get("SRT_6"),
            "Vel": record.get("Vel"),
            "Dir": record.get("Dir"),
        },
        "null_reason": None,
        "slot": hrd_payload.get("slot"),
    })
    return base
