"""Test di build_daily_series.py con clock simulato (--now-ms / build()).

Eseguito con:
  & 'C:\\Users\\aless\\AppData\\Local\\Python\\bin\\python.exe' -m pytest \
      'C:\\Users\\aless\\Desktop\\meteorisk\\work_13\\series_fix\\scripts\\tests\\test_build_daily_series.py' -q
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SCRIPT = ROOT / "stations" / "build_daily_series.py"
FIXTURE = HERE / "fixtures" / "latest_3obs.json"

spec = importlib.util.spec_from_file_location("build_daily_series", SCRIPT)
bds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bds)


def ms(y, mo, d, h, mi, s=0) -> int:
    return int(round(datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).timestamp() * 1000))


def station(obs_utc: str, temp: float = 10.0) -> dict:
    return {
        "id": "IT001", "lat": 41.9, "lon": 12.49, "name": "Roma Test", "network": "TEST",
        "obs_time": obs_utc, "temperature_2m": temp, "relative_humidity_2m": 68,
        "wind_speed_10m": 3.6, "wind_direction_10m": 210,
        "precipitation": 1.0, "precipitation_period_s": 900,
        "dew_point_2m": 4.2, "station_pressure_hPa": 1008.3,
        "wind_gust_10m": 8.1, "snow_depth_m": 0.0,
    }


def latest(*obs) -> dict:
    return {"schema": "stations/objects", "generated_at": "2026-11-18T07:25:00Z",
            "stations": list(obs)}


# --------------------------------------------------------------------------- #
def test_fixture_three_points_accumulate(tmp_path):
    """(a) 3 osservazioni alle 08:00/08:10/08:20 locali -> 3 punti, 3 ore distinte."""
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out = tmp_path / "daily_series.json"
    prev = None
    # 08:00 / 08:10 / 08:20 Europe/Rome = 07:00 / 07:10 / 07:20 UTC (CET, +1)
    for h, mi in ((7, 0), (7, 10), (7, 20)):
        one = latest(station(f"2026-11-18T{h:02d}:{mi:02d}:00Z"))
        doc = bds.build(one, prev, ms(2026, 11, 18, h, mi))
        prev = doc
    pts = prev["stations"]["IT001"]["pts"]
    assert prev["day"] == "2026-11-18"
    assert len(pts) == 3
    assert len({p[0] for p in pts}) == 3
    assert [p[0] for p in pts] == sorted(p[0] for p in pts)
    assert all(len(p) == 11 for p in pts)
    # la tupla e' quella del client: index 5 = mm/h = 1*3600/900 = 4.0
    assert pts[0][5] == 4.0

    # Stesso scenario via CLI sul fixture (3 stazioni -> una con 3 punti).
    subprocess.run(
        [sys.executable, str(SCRIPT), "--latest", str(FIXTURE), "--out", str(out),
         "--now-ms", str(ms(2026, 11, 18, 7, 20)), "--quiet"],
        check=True,
    )
    disk = json.loads(out.read_text(encoding="utf-8"))
    assert disk["day"] == "2026-11-18"
    assert len(disk["stations"]["IT001"]["pts"]) == 3


def test_midnight_reset(tmp_path):
    """(c) 4 punti il 18, aggiornamento alle 00:01 del 19 -> 1 punto e day cambiato."""
    prev = None
    steps = [
        ("2026-11-18T07:00:00Z", ms(2026, 11, 18, 7, 0)),    # 08:00 locali
        ("2026-11-18T07:10:00Z", ms(2026, 11, 18, 7, 10)),   # 08:10
        ("2026-11-18T07:20:00Z", ms(2026, 11, 18, 7, 20)),   # 08:20
        ("2026-11-18T22:50:00Z", ms(2026, 11, 18, 22, 50)),  # 23:50
    ]
    for obs_utc, now in steps:
        prev = bds.build(latest(station(obs_utc)), prev, now)
    assert len(prev["stations"]["IT001"]["pts"]) == 4
    assert prev["day"] == "2026-11-18"

    # 00:01 locali del 19 = 23:01Z del 18: giorno locale nuovo -> azzera, poi
    # aggancia la prima osservazione del nuovo giorno (1 punto, non 5).
    now_next = ms(2026, 11, 18, 23, 1)
    doc = bds.build(latest(station("2026-11-18T23:01:00Z")), prev, now_next)
    assert doc["day"] == "2026-11-19"
    assert len(doc["stations"]["IT001"]["pts"]) == 1
    assert doc["stations"]["IT001"]["pts"][0][0] == now_next


def test_midnight_no_observation_yet(tmp_path):
    """A mezzanotte, senza osservazioni del nuovo giorno -> 0 punti (onesto).

    La stazione resta nel blob se ha la coda di ieri (`*_prev`), cosi' la
    finestra di 24 h non sparisce: e' un limite inferiore dichiarato, non un
    punto inventato.
    """
    prev = bds.build(latest(station("2026-11-18T22:50:00Z")), None, ms(2026, 11, 18, 22, 50))
    now_next = ms(2026, 11, 18, 23, 1)
    doc = bds.build(latest(station("2026-11-18T22:50:00Z")), prev, now_next)
    assert doc["day"] == "2026-11-19"
    rec = doc["stations"]["IT001"]
    assert rec["pts"] == []
    assert rec["rh_24h_pct"] == 68.0
    assert rec["rh_24h_partial"] is True
    assert "rain_24h_mm" not in rec


def test_dedup_same_obs_time():
    """(d) doppio aggiornamento con lo stesso obs_time -> conteggio invariato, valore aggiornato."""
    prev = None
    prev = bds.build(latest(station("2026-11-18T07:00:00Z", 10.0)), prev, ms(2026, 11, 18, 7, 0))
    prev = bds.build(latest(station("2026-11-18T07:00:00Z", 11.5)), prev, ms(2026, 11, 18, 7, 5))
    pts = prev["stations"]["IT001"]["pts"]
    assert len(pts) == 1
    assert pts[0][1] == 11.5  # sostituita, non agganciata
    assert pts[0][0] == ms(2026, 11, 18, 7, 0)


def test_preserves_stations_not_republished():
    """Una stazione non ripubblicata in questo run non perde i punti di oggi."""
    prev = bds.build(latest(station("2026-11-18T07:00:00Z")), None, ms(2026, 11, 18, 7, 0))
    other = station("2026-11-18T07:00:00Z")
    other["id"] = "IT002"
    prev = bds.build(latest(other), prev, ms(2026, 11, 18, 7, 10))
    pts = prev["stations"]["IT001"]["pts"]
    assert len(pts) == 1  # IT001 non era in latest, ma il punto di oggi resta


def test_dst_and_fallback():
    """Giorno Europe/Rome corretto d'inverno e d'estate, con e senza zoneinfo."""
    # 2026-07-01 22:30Z -> 00:30 del 2 luglio (CEST, +2)
    assert bds.rome_day(ms(2026, 7, 1, 22, 30)) == "2026-07-02"
    # 2026-11-18 22:30Z -> 23:30 del 18 (CET, +1)
    assert bds.rome_day(ms(2026, 11, 18, 22, 30)) == "2026-11-18"
    old = bds._ROME
    try:
        bds._ROME = None
        assert bds.rome_day(ms(2026, 7, 1, 22, 30)) == "2026-07-02"
        assert bds.rome_day(ms(2026, 11, 18, 22, 30)) == "2026-11-18"
    finally:
        bds._ROME = old


def test_cli_refuses_empty_latest(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"stations": []}), encoding="utf-8")
    out = tmp_path / "daily_series.json"
    r = subprocess.run(
        [sys.executable, str(SCRIPT), "--latest", str(empty), "--out", str(out)],
        capture_output=True, text=True,
    )
    assert r.returncode == 4
    assert not out.exists()


# --------------------------------------------------------------------------- #
# 1.3.0.91 - DELTA TERMICO OGGI - IERI
# --------------------------------------------------------------------------- #
def _blob(day: str, prev_day: str | None, record: dict) -> dict:
    return {
        "schema": bds.SCHEMA, "generated_at": "2026-11-18T00:00:00Z", "day": day,
        "prev_day": prev_day, "stations": {"IT001": record},
    }


def _triplet(mean: float) -> list:
    return [round(mean, 1), round(mean - 1.0, 1), round(mean + 1.0, 1)]


def test_pruning_keeps_last_complete_hour():
    """B: `th_prev` trattiene l'ultima ora COMPLETA di ieri (current_hour - 1)."""
    th_prev = {str(hour): _triplet(5.0) for hour in range(18, 24)}
    prev = _blob("2026-11-18", "2026-11-17",
                 {"name": "Roma Test", "pts": [], "th": {}, "th_prev": dict(th_prev)})
    # 20:11 locali = 19:11 UTC: current_hour 20, ancora 19.
    doc = bds.build(latest(), prev, ms(2026, 11, 18, 19, 11))
    kept = sorted(int(hour) for hour in doc["stations"]["IT001"]["th_prev"])
    assert kept == [19, 20, 21, 22, 23]
    assert 18 not in kept


def test_rollover_persists_prev_day_extremes_and_series():
    """C: al cambio giorno estremi, copertura e serie oraria di ieri."""
    th = {str(hour): _triplet(10.0 + hour / 10.0) for hour in range(24)}
    prev = _blob("2026-11-17", "2026-11-16",
                 {"name": "Roma Test", "pts": [], "th": th})
    # 00:30 locali del 18 = 23:30Z del 17.
    doc = bds.build(latest(), prev, ms(2026, 11, 17, 23, 30))
    rec = doc["stations"]["IT001"]
    assert rec["temp_prev_day_coverage_frac"] == 1.0
    assert rec["temp_prev_day_partial"] is False
    assert rec["temp_min_prev_day_c"] == 9.0      # ora 0: 10,0 - 1,0
    assert rec["temp_max_prev_day_c"] == 13.3     # ora 23: 12,3 + 1,0
    assert rec["temp_max_prev_day_hour"] == "23"
    assert rec["temp_mean_prev_day_c"] == 11.2    # media delle medie orarie
    assert len(rec["th_prev_day"]) == 24
    assert rec["th_prev_day"][0] == 10.0 and rec["th_prev_day"][23] == 12.3
    # 1.3.0.92 - estremi ORARI di ieri per il delta max/min sulla finestra.
    assert len(rec["th_prev_day_extremes"]) == 24
    assert rec["th_prev_day_extremes"][0] == [9.0, 11.0]
    assert rec["th_prev_day_extremes"][23] == [11.3, 13.3]


def test_delta_1h_is_today_minus_yesterday_at_same_hour():
    """Il delta 1 h e' la sottrazione dei valori grezzi, ancorata all'ora completa."""
    th = {str(hour): _triplet(10.0) for hour in range(0, 15)}
    th["14"] = [15.0, 14.0, 15.5]
    series = [round(10.0 + hour / 10.0, 1) if hour <= 14 else None for hour in range(24)]
    extremes = [[round(v - 1.0, 1), round(v + 1.0, 1)] if v is not None else None
                for v in series]
    prev = _blob("2026-11-18", "2026-11-17", {
        "name": "Roma Test", "pts": [],
        "th": th, "th_prev": {"14": _triplet(4.0)},
        "th_prev_day": series, "th_prev_day_extremes": extremes,
        "temp_max_prev_day_c": 12.0, "temp_min_prev_day_c": 9.0,
        "temp_mean_prev_day_c": 11.0, "temp_prev_day_coverage_frac": 1.0,
        "temp_prev_day_partial": False,
    })
    # 15:11 locali = 14:11 UTC: ancora 14 (ultima ora completa).
    doc = bds.build(latest(), prev, ms(2026, 11, 18, 14, 11))
    rec = doc["stations"]["IT001"]
    expected = round(15.0 - series[14], 1)
    assert rec["temp_delta_1h_c"] == expected == 3.6
    assert rec["temp_delta_1h_coverage_frac"] == 1.0
    # 1.3.0.92: massima/minima sulla STESSA finestra (0..14 oggi contro 0..14
    # ieri), non piu' giornata in corso contro giornata intera.
    assert rec["temp_delta_max_day_c"] == 3.1   # 15,5 - 12,4
    assert rec["temp_delta_min_day_c"] == 0.0   # 9,0 - 9,0
    assert rec["temp_delta_max_1h_c"] == 3.1    # 15,5 - 12,4 (ora 14)
    assert rec["temp_delta_min_1h_c"] == 3.6    # 14,0 - 10,4
    assert rec["temp_delta_max_1h_coverage_frac"] == 1.0
    # Il blocco in testa al blob dichiara ancora e conteggi.
    assert doc["delta"]["anchor_hour"] == 14
    assert doc["delta"]["gate_coverage_frac"] == 0.5
    assert doc["delta"]["windows"]["1h"]["stations_with_delta"] == 1
    assert doc["delta"]["extreme_windows"]["max"]["1h"]["stations_with_delta"] == 1
    assert doc["delta"]["extreme_windows"]["min"]["day"]["stations_with_delta"] == 1


def test_delta_max_1h_does_not_compare_whole_previous_day():
    """A ora 0 il delta massima usa 00-01 di entrambi i giorni, non la giornata.

    E' il difetto misurato il 2026-12-02: alle 01:00 il client dava -10,1 C
    perche' confrontava la massima di oggi fino a quell'ora con la massima
    dell'INTERA giornata di ieri.
    """
    th = {"0": [3.0, 2.5, 3.2]}
    series = [2.0, 20.0, 20.0, 20.0] + [20.0] * 20
    extremes = [[1.0, 2.0], [19.0, 20.0]] + [[19.0, 20.0]] * 22
    prev = _blob("2026-11-18", "2026-11-17", {
        "name": "Roma Test", "pts": [], "th": th,
        "th_prev": {"0": [2.0, 1.0, 2.0]},
        "th_prev_day": series, "th_prev_day_extremes": extremes,
        # descrittivo: NON deve entrare nel delta (era il riferimento vecchio)
        "temp_max_prev_day_c": 20.0, "temp_min_prev_day_c": 1.0,
        "temp_prev_day_coverage_frac": 1.0, "temp_prev_day_partial": False,
    })
    # 01:11 locali = 00:11 UTC: ancora 0 (ultima ora completa).
    doc = bds.build(latest(), prev, ms(2026, 11, 18, 0, 11))
    rec = doc["stations"]["IT001"]
    assert rec["temp_delta_max_1h_c"] == 1.2      # 3,2 - 2,0 (non -16,8)
    assert rec["temp_delta_min_1h_c"] == 1.5      # 2,5 - 1,0
    assert rec["temp_delta_max_day_c"] == 1.2     # a ora 0 la giornata e' 1 h
    assert rec["temp_delta_min_day_c"] == 1.5
    assert rec["temp_delta_max_24h_c"] is None
    assert rec["temp_delta_max_24h_null_reason"] == "yesterday_coverage_below_50"


def test_delta_max_window_gate_uses_yesterday_coverage():
    """Sotto il 50% della finestra di ieri il delta max/min e' null con motivo."""
    th = {str(hour): _triplet(10.0) for hour in range(0, 4)}
    series = [10.0] * 24
    # Solo l'ora 3 di ieri ha gli estremi: la finestra 3 h copre 1/3.
    extremes = [None] * 3 + [[10.0, 12.0]] + [None] * 20
    prev = _blob("2026-11-18", "2026-11-17", {
        "name": "Roma Test", "pts": [], "th": th,
        "th_prev": {"3": _triplet(10.0)},
        "th_prev_day": series, "th_prev_day_extremes": extremes,
    })
    doc = bds.build(latest(), prev, ms(2026, 11, 18, 3, 11))
    rec = doc["stations"]["IT001"]
    assert rec["temp_delta_max_1h_c"] == -1.0      # 11,0 - 12,0
    assert rec["temp_delta_min_1h_c"] == -1.0      # 9,0 - 10,0
    assert rec["temp_delta_max_3h_c"] is None
    assert rec["temp_delta_max_3h_coverage_frac"] == round(1 / 3, 3)
    assert rec["temp_delta_max_3h_null_reason"] == "yesterday_coverage_below_50"
    assert doc["delta"]["extreme_windows"]["max"]["3h"]["null_reasons"][
        "yesterday_coverage_below_50"] == 1


def test_delta_gate_nulls_short_yesterday_with_reason():
    """Sotto il 50% delle ore il delta e' null con il motivo, mai 0."""
    th = {str(hour): _triplet(10.0) for hour in range(0, 15)}
    series = [10.0 if hour == 14 else None for hour in range(24)]
    prev = _blob("2026-11-18", "2026-11-17", {
        "name": "Roma Test", "pts": [],
        "th": th, "th_prev": {"14": _triplet(4.0)},
        "th_prev_day": series, "temp_prev_day_coverage_frac": 0.3,
    })
    doc = bds.build(latest(), prev, ms(2026, 11, 18, 14, 11))
    rec = doc["stations"]["IT001"]
    assert rec["temp_delta_3h_c"] is None
    assert rec["temp_delta_3h_null_reason"] == "yesterday_coverage_below_50"
    assert rec["temp_delta_1h_c"] == 0.0            # 1 h: 10,0 - 10,0
    assert rec["temp_delta_3h_coverage_frac"] == round(1 / 3, 3)
    assert doc["delta"]["windows"]["3h"]["stations_with_delta"] == 0
    assert doc["delta"]["windows"]["3h"]["null_reasons"]["yesterday_coverage_below_50"] == 1


def test_delta_max_missing_without_any_prev_day_extreme():
    """Senza NESSUN estremo di ieri il delta e' null con il motivo dichiarato."""
    th = {str(hour): _triplet(10.0) for hour in range(0, 15)}
    prev = _blob("2026-11-18", "2026-11-17", {
        "name": "Roma Test", "pts": [],
        "th": th, "th_prev": {},
    })
    doc = bds.build(latest(station("2026-11-18T14:00:00Z")), prev, ms(2026, 11, 18, 14, 11))
    rec = doc["stations"]["IT001"]
    assert rec["temp_delta_max_day_c"] is None
    assert rec["temp_delta_max_day_null_reason"] == "prev_day_extremes_missing"
    assert rec["temp_delta_min_1h_c"] is None
    assert rec["temp_delta_min_1h_null_reason"] == "prev_day_extremes_missing"


def test_delta_max_uses_tail_when_full_extreme_series_missing():
    """Primo giorno senza `th_prev_day_extremes`: si usa la coda, con copertura.

    A 15:11 la coda di `th_prev` contiene solo l'ora 14: la finestra 1 h ha
    copertura 1, la finestra 3 h ha 1/3 e resta null con
    `yesterday_coverage_below_50`. Nessun valore inventato.
    """
    th = {str(hour): _triplet(10.0) for hour in range(0, 15)}
    prev = _blob("2026-11-18", "2026-11-17", {
        "name": "Roma Test", "pts": [],
        "th": th, "th_prev": {"14": [4.0, 3.0, 5.0]},
    })
    doc = bds.build(latest(), prev, ms(2026, 11, 18, 14, 11))
    rec = doc["stations"]["IT001"]
    assert rec["temp_delta_max_1h_c"] == 6.0      # 11,0 - 5,0
    assert rec["temp_delta_max_3h_c"] is None
    assert rec["temp_delta_max_3h_null_reason"] == "yesterday_coverage_below_50"

