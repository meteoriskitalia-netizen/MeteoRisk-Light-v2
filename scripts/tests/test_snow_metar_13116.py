#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test 1.3.1.16 — snapshot «Neve in atto (METAR/SPECI)» e pubblicazione.

Copre:
  * parsing WMO per token del tempo presente (RESN non e' SN; RASN = mista;
    SHSN, -SN, +SN, SG; BLSN/VCSH esclusi);
  * QC wet-bulb (Stull 2011): LIRQ -SN a 11 C e LIPE/LIMZ a 5 C scartati
    (`wet_bulb_gt_2,5`); LIVP a -1 C tenuto con quota 2129 m; T<=2 C senza
    umidita' -> qc partial; bollettino vecchio -> stale;
  * build_snapshot: 0 stazioni e' uno stato valido (stations=[], snow=0),
    scartati elencati in qc_rejected;
  * verify_snow_metar: schema, generated_at, stations_total; stations vuota ok;
  * publish_stations.py --snow-metar: committa snow_metar.json insieme alle
    centraline; se il file e' invalido NON lo committa (ultimo valido intatto).
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
PUBLISH = SCRIPTS / "stations" / "publish_stations.py"

from stations import fetch_snow_metar as fm  # noqa: E402


def _row(station, raw, valid, tmpf=None, dwpf=None, relh=None, vsby=6.21,
         name=None, lat=None, lon=None):
    return {
        "station": station, "name": name or station, "utc_valid": valid,
        "tmpf": tmpf, "dwpf": dwpf, "relh": relh, "vsby": vsby,
        "raw": raw, "wxcodes": "", "lat": lat, "lon": lon,
    }


def test_present_wx_tokens_excludes_recent():
    toks = fm.metar_present_wx(
        "LIPO 120550Z AUTO 05005KT 0050 R32/0350N FG VV001 M01/M01 Q1015 RESN")
    assert "FG" in toks and "RESN" not in toks
    assert fm.classify_snow_tokens(toks) == []
    toks = fm.metar_present_wx(
        "LIRQ 172250Z AUTO 00000KT 9999 -SN 11/10 Q1003 RERA")
    assert "-SN" in toks and "RERA" not in toks
    c = fm.classify_snow_tokens(toks)
    assert len(c) == 1 and c[0]["phenomenon"] == "-SN"
    assert c[0]["kind"] == "pure" and c[0]["intensity"] == "light"
    assert c[0]["label"] == "Neve debole"


def test_classify_snow_tokens_labels():
    c = fm.classify_snow_tokens(["SN", "FG"])
    assert c[0]["phenomenon"] == "SN" and c[0]["intensity"] == "moderate"
    assert c[0]["label"] == "Neve"
    c = fm.classify_snow_tokens(["+SN"])
    assert c[0]["intensity"] == "heavy" and c[0]["label"] == "Neve forte"
    c = fm.classify_snow_tokens(["SHSN"])
    assert c[0]["kind"] == "pure" and c[0]["intensity"] == "moderate"
    assert "Rovescio" in c[0]["label"]
    c = fm.classify_snow_tokens(["-RASN", "FG"])
    assert c[0]["kind"] == "mixed" and c[0]["intensity"] == "light"
    assert c[0]["label"] == "Pioggia e neve debole"
    c = fm.classify_snow_tokens(["SG"])
    assert c[0]["kind"] == "pure" and c[0]["label"] == "Neve tonda"
    # neve sollevata / in vicinanza NON sono neve in caduta sulla stazione
    assert fm.classify_snow_tokens(["BLSN"]) == []
    assert fm.classify_snow_tokens(["VCSN"]) == []
    assert fm.classify_snow_tokens(["PL", "GS", "GR"]) == []


def test_stull_and_humidity_match_radar_module():
    from radar_engine import snow_estimate as se
    for t, rh in [(-1.0, 100.0), (5.0, 80.0), (11.0, 94.0), (10.0, 50.0)]:
        a = fm.stull_wet_bulb(t, rh)
        b = float(se.stull_wet_bulb(t, rh))
        assert a == pytest.approx(round(b, 2), abs=0.011)
    assert fm.relative_humidity_from_t_td(10.0, 5.0) == pytest.approx(71.09, abs=0.2)


def test_qc_accepts_livp_and_rejects_warm_false_positives():
    elev = fm.load_elevations()
    assert elev["LIVP"]["elev_m"] == 2129.0
    now = fm._utcnow("2026-12-17T22:30:00Z")
    # LIVP Paganella: SN FG, -1/-1 C -> Tw ~ -1.14, quota 2129, vis 200 m
    livp = _row("LIVP", "LIVP 172155Z AUTO 20005KT 0200 SN FG VV002 M01/M01 Q0995",
                "2026-12-17T21:55:00Z", tmpf=30.2, dwpf=30.2, relh=100.0)
    rec, rej, skip = fm.build_station_record(livp, elev, now)
    assert not skip and rej is None and rec is not None
    assert rec["id"] == "LIVP" and rec["phenomenon"] == "SN"
    assert rec["kind"] == "pure" and rec["intensity"] == "moderate"
    assert rec["elevation_m"] == 2129
    assert rec["tw_c"] == pytest.approx(-1.14, abs=0.05)
    assert rec["visibility_m"] == 200
    assert rec["age_min"] == 35.0 and rec["qc"] == "ok"

    # LIRQ: -SN a 11 C (falso positivo misurato) -> SCARTATO dal QC
    lirq = _row("LIRQ", "LIRQ 172250Z AUTO 00000KT 9999 -SN 11/10 Q1003 RERA",
                "2026-12-17T22:20:00Z", tmpf=51.8, dwpf=50.0, relh=94.0)
    rec, rej, skip = fm.build_station_record(lirq, elev, now)
    assert not skip and rec is None and rej is not None
    assert rej["qc"] == "rejected" and rej["qc_reason"].startswith("wet_bulb_gt_2")
    assert rej["tw_c"] > 2.5

    # LIPE: -SN a 5 C -> SCARTATO
    lipe = _row("LIPE", "LIPE 172250Z AUTO 00000KT 0100 -SN FG VV001 05/05 Q1013",
                "2026-12-17T22:20:00Z", tmpf=41.0, dwpf=41.0, relh=100.0)
    rec, rej, skip = fm.build_station_record(lipe, elev, now)
    assert rec is None and rej is not None
    assert rej["qc_reason"].startswith("wet_bulb_gt_2")

    # bollettino vecchio (> 90 min) -> stale
    old = _row("LIVP", "LIVP 171855Z AUTO 20005KT 0200 SN FG M01/M01 Q0995",
               "2026-12-17T18:55:00Z", tmpf=30.2, dwpf=30.2, relh=100.0)
    rec, rej, skip = fm.build_station_record(old, elev, now)
    assert rec is None and rej is not None and rej["qc_reason"] == "stale_gt_90min"


def test_qc_partial_without_dewpoint_but_cold():
    elev = fm.load_elevations()
    now = fm._utcnow("2026-12-18T01:00:00Z")
    # T = -2 C, Td assente (M02///), umidita' assente -> qc partial, tenuto
    row = _row("LIVP", "LIVP 180055Z AUTO 20005KT 0100 SN M02/// Q0996",
               "2026-12-17T23:55:00Z", tmpf=28.4, dwpf=None, relh=None)
    rec, rej, skip = fm.build_station_record(row, elev, now)
    assert rec is not None and rej is None
    assert rec["qc"] == "partial" and rec["qc_reason"] == "no_humidity_t_le_2"
    assert rec["tw_c"] is None and rec["temp_c"] == -2.0
    # nessuna temperatura -> scartato
    row2 = _row("LIVP", "LIVP 180055Z AUTO 20005KT 0100 SN Q0996",
                "2026-12-17T23:55:00Z", tmpf=None, dwpf=None, relh=None)
    rec, rej, skip = fm.build_station_record(row2, elev, now)
    assert rec is None and rej["qc_reason"] == "no_temperature"


def test_build_snapshot_zero_stations_is_valid():
    now = fm._utcnow("2026-12-18T00:50:00Z")
    doc = {"data": [
        _row("LIRF", "LIRF 180020Z 09004KT 9999 SCT030 08/07 Q1029",
             "2026-12-18T00:20:00Z", tmpf=46.4, dwpf=44.6, relh=93.4),
        _row("LIPE", "LIPE 180020Z AUTO 00000KT 0100 -SN FG 05/05 Q1013",
             "2026-12-18T00:20:00Z", tmpf=41.0, dwpf=41.0, relh=100.0),
    ]}
    snap = fm.build_snapshot(doc, fm.load_elevations(), now)
    assert snap["schema"] == "meteorisk.snow_metar/1"
    assert snap["stations_total"] == 2
    assert snap["stations_snow"] == 0 and snap["stations"] == []
    assert snap["stations_rejected_qc"] == 1
    assert snap["qc_rejected"][0]["id"] == "LIPE"
    assert snap["qc_rejected"][0]["qc_reason"].startswith("wet_bulb_gt_2")
    # il payload con 0 stazioni supera la verifica di pubblicazione
    from stations import publish_stations as ps
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "snow_metar.json"
        p.write_text(json.dumps(snap), encoding="utf-8")
        assert ps.verify_snow_metar(Path(td), "snow_metar.json") == []


def test_build_snapshot_with_snow_and_qc_rejected():
    now = fm._utcnow("2026-12-18T00:50:00Z")
    doc = {"data": [
        _row("LIVP", "LIVP 172355Z AUTO 17012KT 0100 -SN FZFG M02/M02 Q1016",
             "2026-12-17T23:55:00Z", tmpf=28.4, dwpf=28.4, relh=100.0,
             name="Paganella", lat=46.1434, lon=11.0376),
        _row("LIRQ", "LIRQ 172350Z AUTO 00000KT 9999 -SN 11/10 Q1003",
             "2026-12-17T23:50:00Z", tmpf=51.8, dwpf=50.0, relh=94.0),
    ]}
    snap = fm.build_snapshot(doc, fm.load_elevations(), now)
    assert snap["stations_snow"] == 1 and snap["stations_pure"] == 1
    assert snap["stations_mixed"] == 0
    st = snap["stations"][0]
    assert st["id"] == "LIVP" and st["elevation_m"] == 2129
    assert st["phenomenon"] == "-SN" and st["label"] == "Neve debole"
    assert st["tw_c"] == pytest.approx(-2.15, abs=0.05)
    assert st["visibility_m"] == 100
    assert snap["stations_rejected_qc"] == 1
    assert snap["qc_rejected"][0]["id"] == "LIRQ"


def test_verify_snow_metar_rejects_bad_docs(tmp_path):
    from stations import publish_stations as ps
    p = tmp_path / "snow_metar.json"
    p.write_text(json.dumps({"schema": "sbagliato"}), encoding="utf-8")
    probs = ps.verify_snow_metar(tmp_path, "snow_metar.json")
    assert any("schema" in x for x in probs)
    assert any("generated_at" in x for x in probs)
    assert any("stations" in x for x in probs)
    # stations > stations_total
    p.write_text(json.dumps({
        "schema": ps.SNOW_METAR_SCHEMA, "generated_at": "2026-12-18T00:00:00Z",
        "stations": [{"id": "X"}], "stations_total": 0}), encoding="utf-8")
    probs = ps.verify_snow_metar(tmp_path, "snow_metar.json")
    assert any("stations_total" in x or "stations (" in x for x in probs)
    assert ps.verify_snow_metar(tmp_path, "assente.json")


def _find_git():
    g = shutil.which("git")
    if g:
        return g
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "GitHubDesktop"
    for exe in base.glob("app-*/resources/app/git/cmd/git.exe"):
        return str(exe)
    return None


def test_publish_commits_snow_metar_with_stations(tmp_path):
    git = _find_git()
    if not git:
        pytest.skip("git non disponibile")
    env = dict(os.environ)
    env["PATH"] = str(Path(git).parent) + os.pathsep + env.get("PATH", "")

    def run(repo, *args):
        return subprocess.run([git, *args], cwd=str(repo), capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              check=False)

    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    origin.mkdir()
    run(origin, "init", "--bare", "-b", "main", ".")
    run(tmp_path, "clone", str(origin), str(work))
    run(work, "config", "user.name", "tester")
    run(work, "config", "user.email", "tester@example.test")
    run(work, "config", "core.autocrlf", "false")

    def write_pair(gen, n=2):
        stations = [{"id": f"S{i}", "lat": 45.0, "lon": 9.0} for i in range(n)]
        latest = {"generated_at": gen, "stations": stations}
        index = {"schema": "stations-index/1", "count": n, "stations": stations}
        for rel, obj in (("data/stations/latest.json", latest),
                         ("data/stations/index.json", index)):
            fp = work / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(json.dumps(obj), encoding="utf-8", newline="\n")

    write_pair("2026-12-18T00:00:00Z")
    run(work, "add", "--", "data/stations/latest.json", "data/stations/index.json")
    run(work, "commit", "-m", "seed")
    run(work, "push", "-u", "origin", "main")

    # nuovo snapshot neve valido (0 stazioni) + nuovo latest/index
    write_pair("2026-12-18T00:10:00Z", n=3)
    snow = {"schema": "meteorisk.snow_metar/1",
            "generated_at": "2026-12-18T00:10:00Z",
            "stations_total": 74, "stations": []}
    sp = work / "data/latest/snow_metar.json"
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(snow), encoding="utf-8", newline="\n")
    res = subprocess.run(
        [sys.executable, str(PUBLISH), "--root", str(work),
         "--message", "chore(stations): test snow",
         "--snow-metar", "data/latest/snow_metar.json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, check=False)
    assert res.returncode == 0, res.stderr + res.stdout
    files = run(work, "show", "--name-only", "--format=", "HEAD").stdout.split()
    assert "data/latest/snow_metar.json" in files
    assert "data/stations/latest.json" in files
    remote_show = run(work, "show", "HEAD:data/latest/snow_metar.json").stdout
    assert json.loads(remote_show)["schema"] == "meteorisk.snow_metar/1"

    # file snow invalido: NON deve essere committato, il resto si
    write_pair("2026-12-18T00:20:00Z", n=4)
    sp.write_text("{rotto", encoding="utf-8")
    res2 = subprocess.run(
        [sys.executable, str(PUBLISH), "--root", str(work),
         "--message", "chore(stations): test invalid snow",
         "--snow-metar", "data/latest/snow_metar.json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, check=False)
    assert res2.returncode == 0, res2.stderr + res2.stdout
    assert "snow_metar non pubblicato" in (res2.stderr + res2.stdout)
    files2 = run(work, "show", "--name-only", "--format=", "HEAD").stdout.split()
    assert "data/stations/latest.json" in files2
    assert "data/latest/snow_metar.json" not in files2
    # lo snapshot valido precedente e' rimasto su main
    remote_show = run(work, "show", "HEAD:data/latest/snow_metar.json").stdout
    assert json.loads(remote_show)["schema"] == "meteorisk.snow_metar/1"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
