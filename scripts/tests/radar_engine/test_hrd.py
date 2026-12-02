#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test del lettore HRD RAW DPC (1.3.0.90).

Coprono, senza rete:
  1) ZIP binario e ZIP in base64 (il corpo reale di `/downloadProduct`);
  2) ZIP da 0 record = `empty=True`, NON un errore;
  3) i 18 campi DBF reali, con i valori numerici convertiti e `None` sui vuoti;
  4) geometria shapefile tipo 5 -> GeoJSON Polygon;
  5) match per centroide: `inside` a distanza 0, altrimenti `nearest` con
     distanza misurata (nessuna soglia inventata);
  6) stato `unavailable` con motivo quando il download o il parse falliscono.

Il DBF sintetico usa ESATTAMENTE i nomi/ordine del prodotto misurato il
2026-12-01: Name, Time, Area, HRI, SSI, SRI, VMI, VIL, POH, ETM, TOP, LGT,
Pers, SRT, SRT_3, SRT_6, Vel, Dir.
"""

import base64
import io
import struct
import zipfile

from radar_engine import hrd

FIELDS = [
    ("Name", "C", 40, 0),
    ("Time", "C", 20, 0),
    ("Area", "N", 6, 8),
    ("HRI", "N", 6, 8),
    ("SSI", "N", 6, 8),
    ("SRI", "N", 6, 8),
    ("VMI", "N", 6, 8),
    ("VIL", "N", 6, 8),
    ("POH", "N", 6, 8),
    ("ETM", "N", 6, 8),
    ("TOP", "N", 6, 8),
    ("LGT", "N", 6, 8),
    ("Pers", "N", 6, 8),
    ("SRT", "N", 6, 8),
    ("SRT_3", "N", 6, 8),
    ("SRT_6", "N", 6, 8),
    ("Vel", "N", 6, 8),
    ("Dir", "N", 6, 8),
]

VALUES = {
    "Name": "210001 Stato estero",
    "Time": "2026-11-22T21:00",
    "Area": "296.00",
    "HRI": "0.3558",
    "SSI": "0.2899",
    "SRI": "29.369",
    "VMI": "52.000",
    "VIL": "8.0000",
    "POH": "0.3070",
    "ETM": "6860.0",
    "TOP": "10520.",
    "LGT": "0.0000",
    "Pers": "375.00",
    "SRT": "24.459",
    "SRT_3": "43.169",
    "SRT_6": "60.739",
    "Vel": "7.2228",
    "Dir": "62.000",
}


def _dbf(records):
    header_len = 32 + 32 * len(FIELDS) + 1
    record_len = 1 + sum(f[2] for f in FIELDS)
    header = bytearray(32)
    header[0] = 0x03
    header[1:4] = bytes((126, 1, 1))
    struct.pack_into("<I", header, 4, len(records))
    struct.pack_into("<H", header, 8, header_len)
    struct.pack_into("<H", header, 10, record_len)
    for name, ftype, length, decimals in FIELDS:
        raw = bytearray(32)
        raw[0:len(name)] = name.encode("ascii")
        raw[11] = ord(ftype)
        raw[16] = length
        raw[17] = decimals
        header += raw
    header += b"\x0d"
    body = bytearray()
    for values in records:
        body += b" "
        for name, ftype, length, _dec in FIELDS:
            text = str(values.get(name, ""))
            body += text.encode("latin-1")[:length].rjust(length, b" ")
    return bytes(header) + bytes(body) + b"\x1a"


def _shp(polygons):
    bbox = (12.0, 45.0, 13.0, 46.0)
    content = bytearray()
    content += struct.pack("<i", 5)
    content += struct.pack("<4d", *bbox)
    for polygon in polygons:
        rings = polygon
        npoints = sum(len(r) for r in rings)
        content += struct.pack("<ii", len(rings), npoints)
        offset = 0
        for ring in rings:
            content += struct.pack("<i", offset)
            offset += len(ring)
        for ring in rings:
            for lon, lat in ring:
                content += struct.pack("<2d", lon, lat)
    header = bytearray(100)
    struct.pack_into(">i", header, 0, 9994)
    struct.pack_into(">i", header, 24, (100 + 8 + len(content)) // 2)
    struct.pack_into("<i", header, 28, 1000)
    struct.pack_into("<i", header, 32, 5)
    struct.pack_into("<4d", header, 36, *bbox)
    record = struct.pack(">ii", 1, len(content) // 2) + bytes(content)
    return bytes(header) + record


def _zip_bytes(records=None, rings=None):
    records = records or []
    rings = rings or []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("01-12-2026-20-35.shp", _shp(rings))
        archive.writestr("01-12-2026-20-35.shx", struct.pack(">i", 9994) + b"\x00" * 96)
        archive.writestr("01-12-2026-20-35.dbf", _dbf(records))
    return buffer.getvalue()


SQUARE = [[[12.0, 45.0], [13.0, 45.0], [13.0, 46.0], [12.0, 46.0],
           [12.0, 45.0]]]


def test_empty_zip_is_a_valid_state_not_an_error():
    payload = hrd.parse_hrd_zip(_zip_bytes(records=[], rings=[]))
    assert payload["empty"] is True
    assert payload["records_total"] == 0
    assert payload["fields"] == [f[0] for f in FIELDS]
    assert payload["zip_bytes"] > 0


def test_parse_real_fields_and_geometry():
    payload = hrd.parse_hrd_zip(_zip_bytes(records=[VALUES], rings=[SQUARE]))
    assert payload["empty"] is False
    assert payload["records_total"] == 1
    record = payload["records"][0]
    assert record["Name"] == "210001 Stato estero"
    assert record["Time"] == "2026-11-22T21:00"
    assert record["HRI"] == 0.3558
    assert record["SSI"] == 0.2899
    assert record["Pers"] == 375.0
    assert record["Vel"] == 7.2228
    assert record["Dir"] == 62.0
    assert record["Area"] == 296.0
    assert record["ETM"] == 6860.0
    assert record["VIL"] == 8.0
    assert record["TOP"] == 10520.0
    assert record["geometry"]["type"] == "Polygon"
    assert payload["bbox"] == [12.0, 45.0, 13.0, 46.0]


def test_base64_body_is_decoded():
    raw = _zip_bytes(records=[VALUES], rings=[SQUARE])
    encoded = base64.b64encode(raw)
    payload = hrd.parse_hrd_zip(encoded)
    assert payload["records_total"] == 1
    assert payload["records"][0]["HRI"] == 0.3558


def test_sentinel_values_become_null_not_numbers():
    values = dict(VALUES, Vel="-9999.0", Dir="-9999.0")
    payload = hrd.parse_hrd_zip(_zip_bytes(records=[values], rings=[SQUARE]))
    record = payload["records"][0]
    assert record["Vel"] is None
    assert record["Dir"] is None
    assert "Vel" in record["missing_fields"]
    assert "Dir" in record["missing_fields"]
    assert -9999.0 not in (record.get("Vel"), record.get("Dir"))


def test_point_in_polygon_and_distance():
    geometry = hrd.parse_hrd_zip(
        _zip_bytes(records=[VALUES], rings=[SQUARE]))["records"][0]["geometry"]
    assert hrd.point_in_polygon(12.5, 45.5, geometry) is True
    assert hrd.point_in_polygon(14.0, 45.5, geometry) is False
    assert hrd.distance_to_polygon_km(12.5, 45.5, geometry) == 0.0
    distance = hrd.distance_to_polygon_km(14.0, 46.0, geometry)
    assert distance is not None and 70.0 < distance < 85.0


def test_match_candidate_inside_and_nearest():
    payload = hrd.parse_hrd_zip(_zip_bytes(records=[VALUES], rings=[SQUARE]))
    payload["status"] = "ok"
    inside = hrd.match_candidate({"last_observed_position": [12.5, 45.5]},
                                 payload)
    assert inside["value"]["relation"] == "inside"
    assert inside["value"]["distance_km"] == 0.0
    assert inside["value"]["HRI"] == 0.3558
    assert inside["value"]["SSI"] == 0.2899
    assert inside["value"]["Pers"] == 375.0
    assert inside["value"]["Vel"] == 7.2228
    assert inside["value"]["Dir"] == 62.0
    assert inside["not_replacement"] is True

    nearest = hrd.match_candidate({"position": [14.0, 46.0]}, payload)
    assert nearest["value"]["relation"] == "nearest"
    assert nearest["value"]["distance_km"] > 70.0


def test_match_empty_and_unavailable_have_reasons():
    empty = hrd.empty_payload("empty", hrd.EMPTY_NULL_REASON,
                              slot_iso="2026-12-01T20:35:00Z")
    out = hrd.match_candidate({"position": [12.0, 45.0]}, empty)
    assert out["value"] is None
    assert out["null_reason"] == hrd.EMPTY_NULL_REASON

    unavailable = hrd.empty_payload("unavailable", "dpc_hrd_unavailable")
    out = hrd.match_candidate({"position": [12.0, 45.0]}, unavailable)
    assert out["value"] is None
    assert out["null_reason"] == "dpc_hrd_unavailable"

    missing = hrd.match_candidate({"position": [12.0, 45.0]}, None)
    assert missing["null_reason"] == "dpc_hrd_not_fetched"


def test_fetch_hrd_empty_and_download_error():
    empty = hrd.fetch_hrd({}, 1796157300000,
                          downloader=lambda *a, **k: _zip_bytes())
    assert empty["status"] == "empty"
    assert empty["empty"] is True
    assert empty["null_reason"] == hrd.EMPTY_NULL_REASON
    assert "non e' un errore" in empty["note"]

    def boom(*_a, **_k):
        raise RuntimeError("offline")

    warnings = []
    failed = hrd.fetch_hrd({}, 1796157300000, downloader=boom,
                           warnings=warnings)
    assert failed["status"] == "unavailable"
    assert failed["null_reason"] == hrd.UNAVAILABLE_NULL_REASON
    assert warnings


def test_output_publishes_hrd_geojson_and_latest_summary():
    """`output.build_hrd_geojson` + `_hrd_summary`: il file che arriva sul sito."""
    from types import SimpleNamespace

    from radar_engine import output

    payload = hrd.parse_hrd_zip(_zip_bytes(records=[VALUES], rings=[SQUARE]))
    payload["status"] = "ok"
    payload["slot"] = "2026-12-01T20:35:00Z"
    payload["null_reason"] = None
    bundle = SimpleNamespace(
        hrd=payload,
        generated_at_iso="2026-12-01T20:40:00Z",
        radar_timestamp_iso="2026-12-01T20:35:00Z",
    )
    fc = output.build_hrd_geojson(bundle)
    assert fc["type"] == "FeatureCollection"
    assert fc["empty"] is False
    assert len(fc["features"]) == 1
    feature = fc["features"][0]
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["properties"]["HRI"] == 0.3558
    assert feature["properties"]["SSI"] == 0.2899
    assert feature["properties"]["Vel"] == 7.2228
    assert feature["properties"]["Dir"] == 62.0
    summary = output._hrd_summary(bundle)
    assert summary["records_total"] == 1
    assert summary["status"] == "ok"
    assert summary["geojson_path"] == "data/radar/hrd.geojson"
    assert summary["detail_path"] == "data/radar/convective_structures.json#hrd"

    empty_bundle = SimpleNamespace(
        hrd=hrd.empty_payload("empty", hrd.EMPTY_NULL_REASON),
        generated_at_iso="2026-12-01T20:40:00Z",
        radar_timestamp_iso="2026-12-01T20:35:00Z",
    )
    empty_fc = output.build_hrd_geojson(empty_bundle)
    assert empty_fc["features"] == []
    assert empty_fc["empty"] is True
    assert output._hrd_summary(empty_bundle)["empty"] is True
