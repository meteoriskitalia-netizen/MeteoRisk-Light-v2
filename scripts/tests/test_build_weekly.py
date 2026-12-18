# -*- coding: utf-8 -*-
"""Contratto di data/latest/weekly.json e del builder `scripts/build_weekly.py`.

1.3.1.19 - unificazione 3 giorni <-> 7 giorni: il builder NON fa richieste di
rete, legge il dataset pubblicato (meteorisk-provinces.json, meteorisk-points.json,
hourly_extended.json, metadata.json) e costruisce weekly.json con:
  - lo STESSO PUNTO della scheda Provincia (selected_point.id, worst-point
    convettivo best_match) e non il capoluogo;
  - lo STESSO MODELLO (best_match);
  - la STESSA METRICA oraria 24 h di tdsBuildDay (tmax/tmin/prcp/pprob/wind/
    gust/code=moda weathercode), ore 0..71 + 72..167 (hourly_extended).
I test usano un dataset sintetico deterministico (nessuna rete):
  - schema/forma compatta, 7 giorni, 107/2 province, point_rule/run_key/point_ids;
  - il punto usato e' selected_point (un punto "capoluogo" con valori diversi
    non deve entrare nel weekly);
  - metriche giorno 0-2 = massimo/minimo/somma/moda sulle 24 ore del punto;
  - giorni 3-7 dalle ore 72..167 dell'estensione;
  - gust omesso per i giorni 4-7 (assente nell'estensione), et0 dichiarato assente;
  - guardia: nessuna chiave del dataset orario;
  - errori incoerenti (point_id, giorno 0, ore) -> WeeklyError, file non toccato;
  - budget gzip (120 KB), LF, nessun CR, nessun BOM.
"""
import datetime as _dt
import gzip
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPTS = os.path.join(ROOT, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import common  # noqa: E402
import build_weekly  # noqa: E402

BUDGET_GZIP = 120 * 1024
DAY0 = "2026-12-18"


def _temp(h):
    return round(10.0 + (h % 24) * 0.2, 1)


def _prec(h):
    return round(0.1 * (h % 5), 1)


def _prob(h):
    return int(h % 101)


def _wind(h):
    return round(5.0 + (h % 12) * 1.5, 1)


def _gust(h):
    return round(12.0 + (h % 9) * 2.0, 1)


def _code(h):
    return [0, 1, 2, 3, 80, 95][h % 6]


def _hourly_72(offset=0, temp_shift=0.0):
    return {
        "temperature_2m": [round(_temp(h + offset) + temp_shift, 1) for h in range(72)],
        "precipitation": [_prec(h + offset) for h in range(72)],
        "precipitation_probability": [_prob(h + offset) for h in range(72)],
        "windspeed_10m": [_wind(h + offset) for h in range(72)],
        "windgusts_10m": [_gust(h + offset) for h in range(72)],
        "weathercode": [_code(h + offset) for h in range(72)],
        "cape": [max(0, 200 - h) for h in range(72)],
    }


def _ext_rows(offset=100):
    rows = []
    for k in range(96):
        h = 72 + k + offset
        rows.append([_temp(h), _prec(h), _prob(h), _wind(h), _code(h)])
    return rows


def _dataset(day0=DAY0):
    ext_hours = [(_dt.date.fromisoformat(day0) + _dt.timedelta(days=3)).isoformat()
                 + "T%02d:00" % (k % 24) for k in range(96)]
    # ricalcola le ore in modo che siano consecutive (00..23 per 4 giorni)
    start = _dt.datetime.combine(_dt.date.fromisoformat(day0) + _dt.timedelta(days=3),
                                 _dt.time())
    ext_hours = [(start + _dt.timedelta(hours=k)).strftime("%Y-%m-%dT%H:%M")
                 for k in range(96)]
    points = {
        "points": [
            # AA: capoluogo id 11 (coordIdx 0) con valori DIVERSI; selected = 10
            {"id": 11, "provinceIdx": 0, "sigla": "AA", "coordIdx": 0,
             "lat": 40.0, "lon": 10.0, "elevation": 100,
             "models": {"best_match": {"hourly": _hourly_72(offset=500, temp_shift=20.0)}}},
            {"id": 10, "provinceIdx": 0, "sigla": "AA", "coordIdx": 1,
             "lat": 40.1, "lon": 10.1, "elevation": 200,
             "models": {"best_match": {"hourly": _hourly_72(offset=0)}}},
            {"id": 20, "provinceIdx": 1, "sigla": "BB", "coordIdx": 0,
             "lat": 45.0, "lon": 9.0, "elevation": 150,
             "models": {"best_match": {"hourly": _hourly_72(offset=3, temp_shift=5.0)}}},
        ]
    }
    provinces = {
        "province_count": 2,
        "provinces": [
            {"idx": 0, "sigla": "AA", "selected_point": {"id": 10, "score": 500.0}},
            {"idx": 1, "sigla": "BB", "selected_point": {"id": 20, "score": 100.0}},
        ],
    }
    ext = {
        "schema": "meteorisk.hourly-ext/1",
        "day0": day0,
        "hours": ext_hours,
        "provinces": {
            "AA": {"points": [
                {"model": "best_match", "point_id": 10, "h": _ext_rows(offset=100)},
                {"model": "ecmwf_ifs", "point_id": 10, "h": _ext_rows(offset=200)},
            ]},
            "BB": {"points": [
                {"model": "best_match", "point_id": 20, "h": _ext_rows(offset=300)},
            ]},
        },
    }
    metadata = {
        "day0": day0,
        "generated_at": "2026-12-18T02:05:16+00:00",
        "run_info": {"run_key": "1797530400", "fetched_at": "2026-12-18T02:05:16+00:00"},
    }
    return provinces, points, ext, metadata


def _payload(**kw):
    prov, pts, ext, meta = _dataset(**kw)
    return build_weekly.build_payload(prov, pts, ext, meta)


def test_schema_point_rule_and_compact_shape():
    payload = _payload()
    assert payload["version"] == "meteorisk.weekly/1"
    assert payload["source"] == "best_match"
    assert payload["provider"] == "Open-Meteo"
    assert "Open-Meteo" in payload["attribution"] and "CC BY 4.0" in payload["attribution"]
    assert payload["timezone"] == "Europe/Rome"
    assert payload["forecast_days"] == 7
    assert payload["count"] == 2
    assert payload["days"] == [(_dt.date.fromisoformat(DAY0) + _dt.timedelta(days=i)).isoformat()
                               for i in range(7)]
    assert "selected_point.id" in payload["point_rule"]
    assert payload["run_key"] == "1797530400"
    assert payload["point_ids"] == {"AA": 10, "BB": 20}
    assert payload["province_fields"] == ["sigla", "days"]
    assert payload["generated_at"] == "2026-12-18T02:05:16+00:00"
    assert set(payload["fields"]) == {"tmax", "tmin", "prcp", "pprob", "wind", "gust", "code"}
    assert "et0" not in payload["fields"]
    assert "et0" in payload["unavailable_fields"]
    assert "gust" in payload["unavailable_fields"]
    assert len(payload["provinces"]) == 2
    for sigla, records in payload["provinces"]:
        assert isinstance(sigla, str) and sigla
        assert len(records) == 7
        assert all(isinstance(rec, dict) for rec in records)


def test_uses_selected_point_not_capoluogo():
    payload = _payload()
    by_sigla = {s: recs for s, recs in payload["provinces"]}
    # Giorno 0 di AA: massima = max(_temp(h) per h 0..23) = 10 + 23*0.2 = 14.6
    assert by_sigla["AA"][0]["tmax"] == 14.6
    # il capoluogo (id 11, shift +20 C) avrebbe un valore molto diverso
    cap_max = max(_temp(h + 500) + 20.0 for h in range(24))
    assert by_sigla["AA"][0]["tmax"] != cap_max
    # BB (offset 3) ha una massima diversa da AA
    assert by_sigla["BB"][0]["tmax"] != by_sigla["AA"][0]["tmax"]


def test_same_metric_as_three_day_card():
    payload = _payload()
    by_sigla = {s: recs for s, recs in payload["provinces"]}
    for sigla, offset, shift in (("AA", 0, 0.0), ("BB", 3, 5.0)):
        for d in range(3):
            s, e = d * 24, d * 24 + 24
            rec = by_sigla[sigla][d]
            assert rec["tmax"] == round(max(_temp(h + offset) + shift for h in range(s, e)), 1)
            assert rec["tmin"] == round(min(_temp(h + offset) + shift for h in range(s, e)), 1)
            assert rec["prcp"] == round(sum(_prec(h + offset) for h in range(s, e)), 2)
            assert rec["pprob"] == max(_prob(h + offset) for h in range(s, e))
            assert rec["wind"] == round(max(_wind(h + offset) for h in range(s, e)), 1)
            assert rec["gust"] == round(max(_gust(h + offset) for h in range(s, e)), 1)
            # code = moda delle 24 ore (prima occorrenza in caso di parita')
            vals = [_code(h + offset) for h in range(s, e)]
            freq = {}
            for v in vals:
                freq[v] = freq.get(v, 0) + 1
            best, bc = None, 0
            for k2, v2 in freq.items():
                if v2 > bc:
                    bc, best = v2, k2
            assert rec["code"] == best


def test_days_3_to_6_come_from_hourly_extended_and_gust_omitted():
    payload = _payload()
    by_sigla = {s: recs for s, recs in payload["provinces"]}
    recs = by_sigla["AA"]
    # giorni 0-2: gust presente; giorni 3-6: gust assente (estensione senza windgusts)
    for d in range(3):
        assert "gust" in recs[d]
    for d in range(3, 7):
        assert "gust" not in recs[d]
        assert "tmax" in recs[d] and "tmin" in recs[d] and "prcp" in recs[d]
        assert "pprob" in recs[d] and "wind" in recs[d] and "code" in recs[d]
    # i valori dei giorni 3-6 vengono dalle righe dell'estensione (offset 100)
    for d in range(3, 7):
        k0 = (d - 3) * 24
        ext_t = [_temp(72 + k + 100) for k in range(k0, k0 + 24)]
        assert recs[d]["tmax"] == round(max(ext_t), 1)
        assert recs[d]["tmin"] == round(min(ext_t), 1)


def test_no_null_values_and_no_hourly_fields():
    payload = _payload()
    for _sigla, records in payload["provinces"]:
        for rec in records:
            assert None not in rec.values()
    forbidden = set(common.HOURLY_FIELDS) | {"hourly", "models", "points", "provinceIdx", "coordIdx"}
    keys = build_weekly._all_keys(payload, set())
    assert not (keys & forbidden), sorted(keys & forbidden)
    # nessuna serie oraria: i valori sono scalari
    for _sigla, records in payload["provinces"]:
        for rec in records:
            for v in rec.values():
                assert isinstance(v, (int, float)) and not isinstance(v, bool)


def test_serialize_lf_no_bom_gzip_budget():
    payload = _payload()
    data = build_weekly.serialize(payload)
    assert isinstance(data, bytes)
    assert not data.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in data
    assert data.endswith(b"\n")
    data.decode("utf-8")
    gz = gzip.compress(data, 9)
    assert len(gz) <= BUDGET_GZIP
    info = build_weekly.validate_payload(payload, data=data, expected_provinces=2)
    assert info["gzip_bytes"] == len(gz)
    assert info["provinces"] == 2
    assert info["fields"] == 7


def test_errors_on_incoherent_dataset():
    prov, pts, ext, meta = _dataset()
    # point_id sbagliato nell'estensione
    ext2 = json.loads(json.dumps(ext))
    ext2["provinces"]["AA"]["points"][0]["point_id"] = 11
    with pytest.raises(build_weekly.WeeklyError):
        build_weekly.build_payload(prov, pts, ext2, meta)
    # giorno 0 incoerente
    meta2 = dict(meta, day0="2026-12-19")
    with pytest.raises(build_weekly.WeeklyError):
        build_weekly.build_payload(prov, pts, ext, meta2)
    # ore estensione non allineate al giorno 0
    ext3 = json.loads(json.dumps(ext))
    ext3["hours"][0] = "2026-12-22T00:00"
    with pytest.raises(build_weekly.WeeklyError):
        build_weekly.build_payload(prov, pts, ext3, meta)
    # selected_point assente
    prov2 = json.loads(json.dumps(prov))
    prov2["provinces"][0]["selected_point"] = None
    with pytest.raises(build_weekly.WeeklyError):
        build_weekly.build_payload(prov2, pts, ext, meta)
    # estensione mancante per la provincia
    ext4 = json.loads(json.dumps(ext))
    del ext4["provinces"]["BB"]
    with pytest.raises(build_weekly.WeeklyError):
        build_weekly.build_payload(prov, pts, ext4, meta)


def test_validate_rejects_hourly_key():
    payload = _payload()
    payload["provinces"][0][1][0]["temperature_2m"] = 1.0
    with pytest.raises(build_weekly.WeeklyError):
        build_weekly.validate_payload(payload)


def _write_dataset(tmp_path):
    prov, pts, ext, meta = _dataset()
    for name, doc in (("provinces.json", prov), ("points.json", pts),
                      ("extended.json", ext), ("metadata.json", meta)):
        (tmp_path / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def test_main_writes_only_weekly_file(tmp_path):
    ds = _write_dataset(tmp_path)
    out = tmp_path / "weekly.json"
    rc = build_weekly.main([
        "--out", str(out),
        "--provinces", str(ds / "provinces.json"),
        "--points", str(ds / "points.json"),
        "--extended", str(ds / "extended.json"),
        "--metadata", str(ds / "metadata.json"),
    ])
    assert rc == 0
    assert sorted(os.listdir(str(tmp_path))) == ["extended.json", "metadata.json",
                                                  "points.json", "provinces.json", "weekly.json"]
    raw = out.read_bytes()
    assert b"\r" not in raw and not raw.startswith(b"\xef\xbb\xbf") and raw.endswith(b"\n")
    doc = json.loads(raw.decode("utf-8"))
    info = build_weekly.validate_payload(doc, data=raw, expected_provinces=2)
    assert info["raw_bytes"] == len(raw)


def test_dry_run_does_not_write(tmp_path):
    ds = _write_dataset(tmp_path)
    out = tmp_path / "weekly.json"
    rc = build_weekly.main([
        "--dry-run", "--out", str(out),
        "--provinces", str(ds / "provinces.json"),
        "--points", str(ds / "points.json"),
        "--extended", str(ds / "extended.json"),
        "--metadata", str(ds / "metadata.json"),
    ])
    assert rc == 0
    assert not out.exists()


def test_missing_or_failure_does_not_touch_existing_file(tmp_path):
    out = tmp_path / "weekly.json"
    out.write_text("SENTINEL", encoding="utf-8")
    # file dataset mancanti -> rc 2, file esistente intatto
    rc = build_weekly.main([
        "--out", str(out),
        "--provinces", str(tmp_path / "nope.json"),
        "--points", str(tmp_path / "nope2.json"),
        "--extended", str(tmp_path / "nope3.json"),
        "--metadata", str(tmp_path / "nope4.json"),
    ])
    assert rc == 2
    assert out.read_text(encoding="utf-8") == "SENTINEL"
    # dataset incoerente -> rc 2, file esistente intatto
    ds = _write_dataset(tmp_path)
    ext = json.loads((ds / "extended.json").read_text(encoding="utf-8"))
    ext["hours"][0] = "2020-01-01T00:00"
    (ds / "extended.json").write_text(json.dumps(ext), encoding="utf-8")
    rc = build_weekly.main([
        "--out", str(out),
        "--provinces", str(ds / "provinces.json"),
        "--points", str(ds / "points.json"),
        "--extended", str(ds / "extended.json"),
        "--metadata", str(ds / "metadata.json"),
    ])
    assert rc == 2
    assert out.read_text(encoding="utf-8") == "SENTINEL"


def test_committed_weekly_file_if_present():
    path = os.path.join(ROOT, "data", "latest", "weekly.json")
    if not os.path.exists(path):
        pytest.skip("data/latest/weekly.json non ancora generato")
    with open(path, "rb") as fh:
        raw = fh.read()
    doc = json.loads(raw.decode("utf-8"))
    if "point_rule" not in doc:
        pytest.skip("weekly.json in formato precedente (in attesa di rigenerazione dal workflow)")
    info = build_weekly.validate_payload(doc, data=raw, expected_provinces=107)
    assert info["provinces"] == 107
    assert len(doc["days"]) == 7
    prov_path = os.path.join(ROOT, "data", "latest", "meteorisk-provinces.json")
    meta_path = os.path.join(ROOT, "data", "latest", "metadata.json")
    if os.path.exists(prov_path) and os.path.exists(meta_path):
        prov = json.loads(open(prov_path, encoding="utf-8").read())
        meta = json.loads(open(meta_path, encoding="utf-8").read())
        assert doc["days"][0] == meta["day0"]
        selected = {p["sigla"]: p["selected_point"]["id"] for p in prov["provinces"]}
        assert doc["point_ids"] == selected
        by_sigla = {s: recs for s, recs in doc["provinces"]}
        for sigla, recs in by_sigla.items():
            for d in range(7):
                for k in ("tmax", "tmin", "prcp", "pprob", "wind", "code"):
                    assert k in recs[d], (sigla, d, k)
            for d in range(3):
                assert "gust" in recs[d], (sigla, d)
            for d in range(3, 7):
                assert "gust" not in recs[d], (sigla, d)
            for rec in recs:
                if "tmax" in rec and "tmin" in rec:
                    assert rec["tmax"] >= rec["tmin"], sigla
                if "pprob" in rec:
                    assert 0 <= rec["pprob"] <= 100, (sigla, rec["pprob"])
                for key in ("prcp", "wind", "gust"):
                    if key in rec:
                        assert rec[key] >= 0, (sigla, key, rec[key])


def test_rebuild_real_dataset_matches_committed_if_new_format():
    latest = os.path.join(ROOT, "data", "latest")
    files = ["meteorisk-provinces.json", "meteorisk-points.json",
             "hourly_extended.json", "metadata.json", "weekly.json"]
    if not all(os.path.exists(os.path.join(latest, f)) for f in files):
        pytest.skip("dataset latest incompleto nella copia di build")
    committed = json.loads(open(os.path.join(latest, "weekly.json"), encoding="utf-8").read())
    if "point_rule" not in committed:
        pytest.skip("weekly.json in formato precedente (in attesa di rigenerazione dal workflow)")
    docs = {f: json.loads(open(os.path.join(latest, f), encoding="utf-8").read())
            for f in files[:-1]}
    rebuilt = build_weekly.build_payload(docs["meteorisk-provinces.json"],
                                         docs["meteorisk-points.json"],
                                         docs["hourly_extended.json"],
                                         docs["metadata.json"])
    assert build_weekly.serialize(rebuilt) == build_weekly.serialize(committed), \
        "weekly.json non deterministico rispetto al dataset"
