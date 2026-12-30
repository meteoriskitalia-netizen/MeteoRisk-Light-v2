# -*- coding: utf-8 -*-
"""Test unitari dell'archivio giornaliero mare (scripts/marine/archive_marine_history.py).

Tutti i casi sono sintetici e deterministici: nessuna rete.
"""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts", "marine"))

import archive_marine_history as AH  # noqa: E402


def _series(n, val=0.5, none_at=None):
    arr = [val] * n
    for i in (none_at or []):
        arr[i] = None
    return arr


def _marine():
    n = 48
    start = "2026-12-29T23:00:00Z"
    hs0 = _series(n, 0.8)
    hs0[5] = 4.2                      # picco 06:00 locale (indice 5 = 04:00Z = 05:00 CET? vedi test)
    hs0[6] = None
    hs1 = _series(n, None)            # punto senza dati
    hs1[10] = 2.6
    return {
        "time_start": start,
        "time_end": "2026-12-31T22:00:00Z",
        "hours": n,
        "generated_at": "2026-12-30T12:00:00Z",
        "source": "test",
        "points": [
            {"id": 0, "name": "P0", "zone": "z1", "lat": 44.0, "lon": 9.0,
             "hs": hs0, "hdir": [200] * n, "hp": [7.5] * n,
             "sst": [15.5] * n, "sl": [-0.5] * n},
            {"id": 1, "name": "P1", "zone": "z1", "lat": 44.1, "lon": 9.1,
             "hs": hs1, "hdir": [180] * n, "hp": [5.0] * n,
             "sst": [_series(n, 16.0)[i] if i != 3 else None for i in range(n)],
             "sl": [_series(n, 0.2)[i] if i != 4 else None for i in range(n)]},
        ],
        "zones": [{"id": "z1", "name": "Zona 1", "points": [0, 1]}],
    }


def test_day_indices_europe_rome():
    m = _marine()
    idx = AH.day_indices(m, "2026-12-30")
    assert idx == list(range(0, 24))
    assert AH.day_indices(m, "2026-12-31") == list(range(24, 48))
    assert AH.day_indices(m, "2027-01-01") == []
    # indice 0 = 23:00Z del 29/12 = 00:00 CET del 30/12; indice 5 = 04:00Z = 05:00 CET
    assert AH.local_hour(AH.ML.parse_iso_utc(m["time_start"]) + 5 * 3600) == 5


def test_build_day_record_point_and_zone():
    m = _marine()
    rec = AH.build_day_record(m, "2026-12-30")
    assert rec["schema"] == "meteorisk.marine_history/1"
    assert rec["date"] == "2026-12-30" and rec["hours_in_day"] == 24
    assert rec["point_fields"] == AH.POINT_FIELDS
    assert rec["zone_fields"] == AH.ZONE_FIELDS
    p0 = rec["points"]["0"]
    assert len(p0) == 8
    assert p0[0] == 4.2                    # hs_max
    assert p0[2] == 5                      # peak_h locale (indice 5 -> 05:00 CET)
    assert p0[3] == 200 and p0[4] == 7.5   # hdir, hp al picco
    assert p0[5] == 15.5 and p0[6] == -0.5 and p0[7] == -0.5
    # punto 1: un solo valore non nullo (indice 10 -> 2.6), niente zero inventato
    p1 = rec["points"]["1"]
    assert p1[0] == 2.6 and p1[1] == 2.6 and p1[2] == 10
    # SST media 16.0 con un nullo (23 valori) e sl min/max 0.2
    assert p1[5] == 16.0 and p1[6] == 0.2 and p1[7] == 0.2
    z = rec["zones"]["z1"]
    assert len(z) == 8
    assert z[0] == 4.2 and z[7] == 0          # hs_max e punto del massimo
    assert z[6] == 2                           # n_points con almeno un valore hs
    assert z[2] is not None and z[1] is not None


def test_build_day_record_no_data_is_null_not_zero():
    m = _marine()
    m["points"][0]["hs"] = [None] * 48
    m["points"][1]["hs"] = [None] * 48
    rec = AH.build_day_record(m, "2026-12-30")
    assert rec["points"]["0"][:5] == [None, None, None, None, None]
    z = rec["zones"]["z1"]
    assert z[0] is None and z[1] is None and z[2] is None and z[6] == 0 and z[7] is None
    assert rec["points"]["1"][5] == 16.0 or rec["points"]["1"][5] is not None


def test_build_day_record_outside_window_raises():
    with pytest.raises(ValueError):
        AH.build_day_record(_marine(), "2027-01-05")


def test_upsert_preserves_other_days_and_is_idempotent(tmp_path):
    m = _marine()
    hist = tmp_path / "mare_storico"
    p = hist / "2026-12.jsonl"
    r30 = AH.build_day_record(m, "2026-12-30")
    r31 = AH.build_day_record(m, "2026-12-31")
    AH.upsert_day(str(p), r30)
    AH.upsert_day(str(p), r31)
    lines = p.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert [json.loads(x)["date"] for x in lines] == ["2026-12-30", "2026-12-31"]
    raw31 = lines[1]
    # ri-upsert dello stesso giorno con valore cambiato: la riga 31 resta identica
    r30b = dict(r30)
    r30b["points"] = dict(r30["points"])
    r30b["points"]["0"] = list(r30b["points"]["0"])
    r30b["points"]["0"][0] = 9.99
    AH.upsert_day(str(p), r30b)
    lines2 = p.read_text(encoding="utf-8").splitlines()
    assert len(lines2) == 2
    assert lines2[1] == raw31
    assert json.loads(lines2[0])["points"]["0"][0] == 9.99


def test_cli_writes_month_file_and_rejects_bad_date(tmp_path):
    mpath = tmp_path / "marine.json"
    mpath.write_text(json.dumps(_marine()), encoding="utf-8")
    hdir = tmp_path / "storico"
    rc = AH.main(["--marine", str(mpath), "--history-dir", str(hdir), "--date", "2026-12-30"])
    assert rc == 0
    f = hdir / "2026-12.jsonl"
    assert f.exists()
    rec = json.loads(f.read_text(encoding="utf-8").splitlines()[0])
    assert rec["date"] == "2026-12-30" and len(rec["points"]) == 2
    rc_bad = AH.main(["--marine", str(mpath), "--history-dir", str(hdir), "--date", "2027-01-05"])
    assert rc_bad == 2
    rc_missing = AH.main(["--marine", str(tmp_path / "nope.json"), "--history-dir", str(hdir)])
    assert rc_missing == 2
    # default date = giorno Europe/Rome di generated_at (2026-12-30T12:00Z -> 30/12)
    hdir2 = tmp_path / "storico2"
    rc2 = AH.main(["--marine", str(mpath), "--history-dir", str(hdir2)])
    assert rc2 == 0 and (hdir2 / "2026-12.jsonl").exists()
