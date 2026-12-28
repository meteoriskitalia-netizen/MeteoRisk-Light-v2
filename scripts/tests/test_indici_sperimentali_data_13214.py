# -*- coding: utf-8 -*-
"""1.3.2.14 - PWAT / acqua precipitabile nel fetch e nel dataset punti.

Variabile Open-Meteo `total_column_integrated_water_vapour` (kg/m2 = mm),
MISURATA il 2026-12-28 su best_match ed ecmwf_ifs (24/24 valori, unita' kg/m2
con U+00B2). Contratto: OPZIONALE in coda (dopo i 49 storici e i 3 opzionali
del 2026-11-10); i 48 campi obbligatori non cambiano; se un modello non la
espone (tutta null o unita' non ammessa) viene OMESSA, mai pubblicata come
serie di null.
"""
import io
import json
import os
import sys
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(TESTS_DIR)
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, TESTS_DIR)

import common  # noqa: E402
import build_meteorisk_dataset as builder  # noqa: E402
import fetch_source_data  # noqa: E402
import gen_fixture_raw  # noqa: E402
import validate_dataset  # noqa: E402

PWAT = "total_column_integrated_water_vapour"


def test_pwat_in_coda_come_opzionale_con_unita_kg_m2():
    assert common.HOURLY_FIELDS[-1] == PWAT
    assert common.HOURLY_PARAMS.rstrip().endswith(PWAT)
    assert common.HOURLY_PARAMS.rstrip().split(",")[-1] == PWAT
    assert PWAT in common.HOURLY_OPTIONAL_PARAMS
    assert common.HOURLY_OPTIONAL_PARAMS[-1] == PWAT
    assert common.HOURLY_OPTIONAL_UNITS[PWAT] == ("kg/m\u00b2",)
    assert PWAT in common.HOURLY_OPTIONAL_SET
    assert PWAT not in common.HOURLY_FIELDS_REQUIRED
    assert PWAT not in common.HOURLY_PARAMS_REQUIRED
    assert len(common.HOURLY_FIELDS) == 52
    assert len(common.HOURLY_FIELDS_REQUIRED) == 48
    # i 4 opzionali sono tutti IN CODA, nell'ordine storico + PWAT
    assert common.HOURLY_OPTIONAL_PARAMS == (
        "visibility", "cloud_cover", "snowfall_water_equivalent", PWAT)


def _payload(**over):
    h = {f: [10.0] * 72 for f in common.HOURLY_FIELDS}
    h.update(over)
    return h


def _units(**over):
    u = {f: vals[0] for f, vals in common.HOURLY_OPTIONAL_UNITS.items()}
    u.update(over)
    return u


def test_pwat_popolato_viene_pubblicato():
    h = _payload(**{PWAT: [23.4] * 72})
    fields, dropped = common.hourly_record_fields(h, _units())
    assert dropped == []
    assert list(fields)[-1] == PWAT
    assert fields[PWAT][:3] == [23.4, 23.4, 23.4]


def test_pwat_tutta_null_viene_omessa():
    h = _payload(**{PWAT: [None] * 72})
    fields, dropped = common.hourly_record_fields(h, _units())
    assert PWAT not in fields
    assert dropped == [PWAT]
    assert list(fields) == [f for f in common.HOURLY_FIELDS if f != PWAT]


def test_pwat_unita_non_ammessa_viene_omessa():
    for bad in ("undefined", "m", "mm"):
        h = _payload(**{PWAT: [20.0] * 72})
        fields, dropped = common.hourly_record_fields(
            h, _units(**{PWAT: bad}))
        assert PWAT not in fields, bad
        assert dropped == [PWAT], bad


def test_pwat_zero_e_un_valore():
    h = _payload(**{PWAT: [0.0] * 72})
    fields, dropped = common.hourly_record_fields(h, _units())
    assert dropped == []
    assert fields[PWAT] == [0.0] * 72


def test_ecmwf_senza_pwat_non_produce_buchi_nel_record():
    # Risposta ecmwf_ifs con PWAT tutta null e unit "undefined": il record
    # perde solo PWAT, gli altri 51 campi restano.
    h = _payload(**{PWAT: [None] * 72})
    fields, dropped = common.hourly_record_fields(
        h, _units(**{PWAT: "undefined"}))
    assert PWAT not in fields
    assert dropped == [PWAT]
    assert len(fields) == 51


def test_fetch_batch_pubblica_pwat_sui_due_modelli():
    batch = {"batch": 0, "global_start": 0, "locations": 1,
             "lats": [45.46], "lons": [9.19]}
    h = {f: [1.0] * 72 for f in common.HOURLY_FIELDS}
    h["time"] = ["2026-12-28T%02d:00" % (i % 24) for i in range(72)]
    h[PWAT] = [15.2] * 72
    daily = {"time": ["2026-12-28", "2026-12-29", "2026-12-30"]}
    for f in common.DAILY_FIELDS:
        daily[f] = [1.0, 1.0, 1.0]
    el = {"elevation": 120.0, "hourly": h, "daily": daily,
          "hourly_units": _units()}
    with mock.patch.object(common, "fetch_source_batch",
                           lambda *a, **k: [el]):
        records, err = fetch_source_data.fetch_batch(batch)
    assert err is None
    for model in ("best_match", "ecmwf_ifs"):
        hh = records[0][model]["hourly"]
        assert list(hh)[-1] == PWAT
        assert hh[PWAT][0] == 15.2


def _http_error(code, message):
    return urllib.error.HTTPError("https://api.open-meteo.com/v1/forecast",
                                  code, "err", {},
                                  io.BytesIO(message.encode("utf-8")))


def test_400_su_pwat_ripete_senza_opzionali():
    calls = []

    def fake(url, timeout_s=None):
        calls.append(url)
        if len(calls) == 1:
            raise _http_error(400, "Cannot initialize Parameter '%s'" % PWAT)
        return {"latitude": [41.0], "hourly": {"time": []}}

    with mock.patch.object(common, "_http_json", side_effect=fake), \
         mock.patch.object(common, "_pace_next_request", lambda: None), \
         mock.patch.object(common.time, "sleep", lambda s: None):
        data = common.fetch_source_batch([41.0], [12.0], models="best_match")
    assert data["latitude"] == [41.0]
    assert len(calls) == 2
    q1 = urllib.parse.parse_qs(urllib.parse.urlparse(calls[0]).query)
    q2 = urllib.parse.parse_qs(urllib.parse.urlparse(calls[1]).query)
    assert PWAT in q1["hourly"][0].split(",")
    assert PWAT not in q2["hourly"][0].split(",")
    assert q2["hourly"][0] == common.HOURLY_PARAMS_REQUIRED


# ---------------------------------------------------------------------------
# End-to-end build + validate sul fixture sintetico (PWAT presente / assente)
# ---------------------------------------------------------------------------
def _raw_payload(points, with_pwat):
    out = {"fetched_at": "2026-12-28T06:00:00Z", "forecast_days": 3,
           "timezone": "Europe/Rome", "driver_model": "ecmwf_ifs",
           "models": ["best_match", "ecmwf_ifs"],
           "hourly_optional": {
               "params": list(common.HOURLY_OPTIONAL_PARAMS),
               "units": {k: list(v) for k, v in common.HOURLY_OPTIONAL_UNITS.items()},
               "coverage": {},
           },
           "points": []}
    for p in points:
        elev = (abs(p["lat"] - 46.5) * 120) + (abs(p["lon"] - 11.3) * 60)
        rec = gen_fixture_raw.synth_point(p["lat"], p["lon"], elev)
        if not with_pwat:
            for model in ("best_match", "ecmwf_ifs"):
                rec[model]["hourly"].pop(PWAT, None)
        out["points"].append([p["index"], rec])
    return out


def _build_e_valida(tmp_path, with_pwat):
    root = Path(tmp_path) / ("con_pwat" if with_pwat else "senza_pwat")
    staging = root / "staging"
    work = root / "workdir"
    staging.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    points = common.generate_real_points()
    raw = _raw_payload(points, with_pwat)
    raw_path = work / "raw.json"
    raw_path.write_text(json.dumps(raw, separators=(",", ":")), encoding="utf-8")
    points_path = work / "points.json"
    points_path.write_text(json.dumps(points), encoding="utf-8")
    state_path = work / "last_model_run.json"
    state_path.write_text(json.dumps({
        "run_key": "test_pwat_13214", "driver_model": "ecmwf_ifs",
        "run_init_ts": 1766901600, "run_available_ts": 1766905200,
        "checked_at": "2026-12-28T05:00:00Z", "status": "live",
    }), encoding="utf-8")
    with mock.patch.object(common, "DATA_STAGING", staging), \
         mock.patch.object(common, "DATA_WORK", work), \
         mock.patch.object(common, "LAST_MODEL_RUN", state_path), \
         mock.patch.object(sys, "argv", [
             "build_meteorisk_dataset.py", "--raw-json", str(raw_path),
             "--points-json", str(points_path)]):
        rc_build = builder.main()
    with mock.patch.object(common, "DATA_STAGING", staging), \
         mock.patch.object(common, "DATA_WORK", work), \
         mock.patch.object(sys, "argv", [
             "validate_dataset.py", "--dir", str(staging)]):
        rc_validate = validate_dataset.main()
    dataset = json.loads((staging / "meteorisk-points.json").read_text(encoding="utf-8"))
    return rc_build, rc_validate, dataset


def test_end_to_end_pwat_pubblicato_e_validato(tmp_path):
    rc_build, rc_validate, dataset = _build_e_valida(tmp_path, True)
    assert rc_build == 0 and rc_validate == 0
    assert dataset["hourly_optional"]["params"][-1] == PWAT
    for punto in dataset["points"]:
        for model in ("best_match", "ecmwf_ifs"):
            h = punto["models"][model]["hourly"]
            assert list(h)[-1] == PWAT
            assert len(h) == 52
            vals = [v for v in h[PWAT] if v is not None]
            assert vals, "PWAT tutta null nel dataset pubblicato"
            assert 5.0 <= min(vals) <= max(vals) <= 32.0


def test_end_to_end_senza_pwat_resta_valido(tmp_path):
    rc_build, rc_validate, dataset = _build_e_valida(tmp_path, False)
    assert rc_build == 0 and rc_validate == 0
    for punto in dataset["points"]:
        for model in ("best_match", "ecmwf_ifs"):
            h = punto["models"][model]["hourly"]
            assert PWAT not in h
            assert len(h) == 51
