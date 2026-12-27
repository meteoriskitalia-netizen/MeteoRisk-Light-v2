# -*- coding: utf-8 -*-
"""Test del produttore NAO CDAS osservato (CSV reale ridotto, nessuna rete)."""
import importlib.util
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MOD = ROOT / "scripts" / "climate" / "build_nao_cdas.py"
spec = importlib.util.spec_from_file_location("build_nao_cdas", MOD)
nao = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nao)

CSV = """year,month,day,nao_index_cdas
2026,11,14,-0.5
2026,11,15,0.25
2026,11,16,
2026,11,17,1.5
2026,11,18,-99.9
2026,11,19,4.0
"""


def test_parse_csv_up_to_yesterday_skips_blank_sentinel_future():
    # "oggi" = 2026-11-18 -> ieri = 17/11. 16/11 vuoto (saltato), 18/11
    # sentinel -99.9 e comunque fuori finestra, 19/11 futuro.
    pts, meta = nao.parse_nao_csv(CSV, date(2026, 11, 18))
    assert len(pts) == 3, pts
    assert [p[1] for p in pts] == [-0.5, 0.25, 1.5], pts
    assert meta["last_observation_date"] == "2026-11-17"
    assert meta["cutoff_yesterday_utc"] == "2026-11-17"
    assert meta["stats"]["dropped_future"] == 2   # 18/11 (sentinel) e 19/11: oltre ieri
    assert meta["stats"]["dropped_bad"] == 1      # 16/11 vuoto


def test_payload_is_honest_and_licensed():
    pts, meta = nao.parse_nao_csv(CSV, date(2026, 11, 18))
    p = nao.build_payload(pts, meta, "2026-11-18T00:00:00Z")
    assert p["status"] == "ok"
    assert p["kind"] == "nao_cdas_observed"
    assert p["baseline"] == "1950-2000"
    assert p["unit"] == "standardized index"
    assert p["source_url"] == ("https://ftp.cpc.ncep.noaa.gov/cwlinks/"
                               "norm.daily.nao.cdas.z500.19500101_current.csv")
    assert "public domain" in p["license"].lower()
    assert "attribution" in p["license"].lower()
    assert p["attribution"]
    assert p["is_forecast"] is False
    assert p["method"] and "500 mb" in p["method"] and "1950-2000" in p["method"]
    assert "GEFS" in p["note"] and "CDAS" in p["note"]
    assert "NAM" in p["note"]
    # Il file NAO non porta un profilo 10 hPa (non applicabile) e nessun nome NAM.
    assert "profile_10hpa" not in p
    assert "NAO" in p["display_name"].upper()
    assert "NAM" not in p["label"].upper().replace("OSCILLATION", "")


def test_failed_payload_has_no_invented_value():
    p = nao.build_payload([], {"last_observation_date": None,
                               "cutoff_yesterday_utc": "2026-11-17",
                               "stats": {}},
                          "2026-11-18T00:00:00Z", status="producer_failed",
                          null_reason="cpc_cdas_nao_unavailable",
                          reason="test")
    assert p["series"] == []
    assert p["null_reason"] == "cpc_cdas_nao_unavailable"
    assert p["last_observation_date"] is None


def test_cache_is_reused_without_network(tmp_path):
    cache = tmp_path / "nao.csv"
    cache.write_text(CSV, encoding="utf-8")
    text, from_cache = nao.fetch_csv("http://127.0.0.1:1/mai", 1.0, str(cache))
    assert from_cache is True
    assert text.startswith("year,month,day")


def test_generated_json_if_present():
    path = ROOT / "data" / "climate" / "nao_cdas.json"
    if not path.exists():
        return  # non generato in questa copia: non e' un fallimento
    d = json.loads(path.read_text(encoding="utf-8"))
    assert d["schema_version"] == 1
    assert d["kind"] == "nao_cdas_observed"
    assert d["baseline"] == "1950-2000"
    assert d["method"] and d["note"]
    assert d["status"] in ("ok", "no_observation", "producer_failed")
    assert isinstance(d["series"], list)
    if d["status"] == "ok":
        assert len(d["series"]) > 1000
        assert d["last_observation_date"] is not None
        ts = [p[0] for p in d["series"]]
        assert ts == sorted(ts)
        assert all(p[1] > -99 for p in d["series"])
