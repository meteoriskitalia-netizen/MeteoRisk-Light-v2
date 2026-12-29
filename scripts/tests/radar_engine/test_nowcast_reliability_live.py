# -*- coding: utf-8 -*-
"""Test del riassunto compatto della verifica operativa del nowcast (8b).

Fixture di serie sintetica con hits/misses/false alarms noti -> POD/FAR/CSI/
bias attesi; schema, determinismo, limiti dichiarati, citazione del backtest,
CLI con scrittura atomica LF, casi vuoti/manifest mancante.
"""

import json
import os
import sys

from radar_engine import nowcast_field as nf
from radar_engine import nowcast_reliability_live as rl

_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(os.path.dirname(_HERE))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)


def _row(slot, lead, thr, hits, misses, fa, cn,
         hp=0, mp=0, fp=0, cnp=0, variant="no_orog",
         status="verified", valid=None):
    return {
        "source_slot": slot,
        "lead_min": lead,
        "threshold_mmh": thr,
        "variant": variant,
        "status": status,
        "valid_time": valid or slot.replace(":00:00Z", ":30:00Z"),
        "hits": hits, "misses": misses, "false_alarms": fa,
        "correct_negatives": cn,
        "hits_persistenza": hp, "misses_persistenza": mp,
        "false_alarms_persistenza": fp,
        "correct_negatives_persistenza": cnp,
    }


def _series_doc():
    a = "2026-12-29T10:00:00Z"
    b = "2026-12-29T10:10:00Z"
    rows = [
        # lead 30, soglia 0.5, variante primaria: due slot
        _row(a, 30, 0.5, 8, 2, 1, 9, 6, 4, 2, 8,
             valid="2026-12-29T10:30:00Z"),
        _row(b, 30, 0.5, 4, 2, 2, 2, 3, 3, 3, 1,
             valid="2026-12-29T10:40:00Z"),
        # variante orog dello stesso caso: NON deve entrare nel riassunto
        _row(a, 30, 0.5, 1, 9, 9, 1, 1, 9, 9, 1, variant="orog"),
        # stato non informativo: escluso dalle metriche, contato nel campione
        _row(a, 30, 0.5, None, None, None, None,
             variant="no_orog", status="not_informative"),
        # lead 60, soglia 5.0
        _row(a, 60, 5.0, 5, 5, 0, 90, 2, 8, 1, 89,
             valid="2026-12-29T11:00:00Z"),
        # lead 15, soglia 2.0: denominatori definiti
        _row(a, 15, 2.0, 1, 1, 1, 1, 0, 0, 0, 4,
             valid="2026-12-29T10:15:00Z"),
        # lead 15, soglia 0.5: tutti verdi (zero positivi) -> punteggi null
        _row(a, 15, 0.5, 0, 0, 0, 10, 0, 0, 0, 10,
             valid="2026-12-29T10:15:00Z"),
        # riga non verificabile (variant None): solo conteggiata
        {"source_slot": a, "lead_min": 15, "threshold_mmh": 0.5,
         "variant": None, "status": "not_verifiable",
         "null_reason": "observed_missing", "valid_time": "2026-12-29T10:15:00Z"},
    ]
    doc = {
        "schema": "meteorisk.nowcast_verification/2",
        "generated_at": "2026-12-29T12:00:00Z",
        "series": {
            "schema": "meteorisk.nowcast_verification_series/1",
            "generated_at": "2026-12-29T12:00:00Z",
            "retention_days": 7,
            "thresholds_mmh": [0.5, 2.0, 5.0],
            "leads_min": [15, 30, 60],
            "rows": rows,
        },
    }
    bt = {
        "schema": "meteorisk.nowcast_reliability/1",
        "measured_on": "2026-11-25",
        "cases": 24, "days": 12,
        "method": "backtest di prova",
        "horizons": {
            "30": {"lead_min": 30, "cases": 24, "nowcast_csi": 0.55,
                   "persistence_csi": 0.46, "csi_delta": 0.09,
                   "nowcast_beats_persistence": True,
                   "low_reliability": False},
            "60": {"lead_min": 60, "cases": 24, "nowcast_csi": 0.42,
                   "persistence_csi": 0.34, "csi_delta": 0.08,
                   "nowcast_beats_persistence": True,
                   "low_reliability": False},
            "90": {"lead_min": 90, "cases": 24, "nowcast_csi": 0.35,
                   "persistence_csi": 0.29, "csi_delta": 0.06,
                   "nowcast_beats_persistence": True,
                   "low_reliability": False},
            "180": {"lead_min": 180, "cases": 24, "nowcast_csi": 0.23},
        },
    }
    return doc, bt


def test_metrics_pod_far_csi_bias_from_known_contingency():
    doc, bt = _series_doc()
    out = rl.build_summary(doc, bt)

    assert out["schema"] == rl.SCHEMA == "meteorisk.nowcast_reliability_live/1"
    assert out["generated_at"] == "2026-12-29T12:00:00Z"
    assert out["measured_on"] == "2026-12-29"
    assert out["cases"] == 2          # slot A e B con righe verificate
    assert out["days"] == 1
    assert out["thresholds_mmh"] == [0.5, 2.0, 5.0]
    assert out["leads_official_min"] == [15, 30, 60]
    assert out["variant"] == "no_orog"
    assert out["sample"]["rows"] == 8
    assert out["sample"]["rows_verified"] == 5   # 2 (30/0.5) + 1 (60) + 2 (15)
    assert out["sample"]["rows_primary_variant"] == 6
    assert out["sample"]["rows_not_informative"] == 1
    assert out["sample"]["rows_not_verifiable"] == 1
    assert out["sample"]["retention_days"] == 7

    # lead 30, soglia 0.5: H=12, M=4, FA=3, CN=11
    c = out["horizons"]["30"]["thresholds"]["0.5"]
    assert c["cases"] == 2 and c["verified_rows"] == 2
    nc = c["nowcast"]
    assert nc["hits"] == 12 and nc["misses"] == 4
    assert nc["false_alarms"] == 3 and nc["correct_negatives"] == 11
    assert nc["pod"] == 0.75                 # 12/16
    assert nc["far"] == 0.2                  # 3/15
    assert nc["csi"] == 0.6316               # 12/19
    assert nc["bias"] == 0.9375              # (12+3)/(12+4)
    pe = c["persistence"]
    assert pe["hits"] == 9 and pe["misses"] == 7
    assert pe["false_alarms"] == 5 and pe["correct_negatives"] == 9
    assert pe["pod"] == 0.5625               # 9/16
    assert pe["far"] == 0.3571               # 5/14
    assert pe["csi"] == 0.4286               # 9/21
    assert pe["bias"] == 0.875               # (9+5)/(9+7)
    assert c["beats_persistence"] is True
    assert c["null_reason"] is None

    # la variante orog NON entra: i totali sono solo quelli no_orog
    assert out["horizons"]["30"]["cases"] == 2
    assert out["horizons"]["30"]["days"] == 1

    # lead 60, soglia 5.0
    c60 = out["horizons"]["60"]["thresholds"]["5.0"]
    assert c60["nowcast"]["pod"] == 0.5
    assert c60["nowcast"]["far"] == 0.0
    assert c60["nowcast"]["csi"] == 0.5
    assert c60["nowcast"]["bias"] == 0.5     # (5+0)/(5+5)
    assert c60["persistence"]["csi"] == 0.1818   # 2/11
    assert c60["persistence"]["bias"] == 0.3     # 3/10
    assert c60["beats_persistence"] is True

    # soglie senza righe verificate: celle presenti, valori null + motivo
    empty = out["horizons"]["60"]["thresholds"]["0.5"]
    assert empty["cases"] == 0 and empty["verified_rows"] == 0
    assert empty["null_reason"] == "no_verified_rows"
    assert empty["nowcast"]["pod"] is None and empty["nowcast"]["csi"] is None
    assert empty["nowcast"]["bias"] is None
    assert empty["persistence"]["csi"] is None
    assert empty["beats_persistence"] is None


def test_zero_denominators_are_null_not_zero():
    doc, _bt = _series_doc()
    out = rl.build_summary(doc, None)
    c = out["horizons"]["15"]["thresholds"]["0.5"]
    assert c["verified_rows"] == 1   # una riga verified (lead 15 / 0.5)
    assert c["null_reason"] is None
    nc = c["nowcast"]
    assert nc["hits"] == 0 and nc["misses"] == 0
    assert nc["false_alarms"] == 0 and nc["correct_negatives"] == 10
    assert nc["pod"] is None and nc["far"] is None
    assert nc["csi"] is None and nc["bias"] is None
    assert c["beats_persistence"] is None


def test_bias_matches_nowcast_field_bias_by_lead():
    doc, _bt = _series_doc()
    out = rl.build_summary(doc, None)
    rows = [r for r in doc["series"]["rows"]
            if r.get("status") == "verified"
            and (r.get("variant") or "no_orog") == "no_orog"]
    ref = nf.bias_by_lead({"rows": rows}, leads=(30,), threshold=0.5)
    assert out["horizons"]["30"]["thresholds"]["0.5"]["nowcast"]["bias"] == \
        ref["by_lead"]["30"]["bias"]


def test_lead_90_declared_null_and_backtest_cited():
    doc, bt = _series_doc()
    out = rl.build_summary(doc, bt)
    h90 = out["horizons"]["90"]
    assert h90["official"] is False
    assert h90["thresholds"] == {}
    assert h90["null_reason"] == "lead_not_in_official_verification_leads"
    assert h90["cases"] == 0
    rb = out["reliability_backtest"]
    assert rb["null_reason"] is None
    assert rb["measured_on"] == "2026-11-25"
    assert rb["cases"] == 24 and rb["days"] == 12
    assert sorted(rb["by_lead"]) == ["30", "60", "90"]
    assert rb["by_lead"]["90"]["nowcast_csi"] == 0.35
    assert rb["by_lead"]["90"]["persistence_csi"] == 0.29
    assert "180" not in rb["by_lead"]       # fuori dagli orizzonti del prodotto
    # backtest assente: null con motivo, il resto resta valido
    out2 = rl.build_summary(doc, None)
    assert out2["reliability_backtest"]["by_lead"] is None
    assert out2["reliability_backtest"]["null_reason"] == \
        "reliability_backtest_missing"


def test_definitions_and_limits_declared():
    doc, bt = _series_doc()
    out = rl.build_summary(doc, bt)
    assert out["definitions"]["POD"] == "H/(H+M)"
    assert out["definitions"]["FAR"] == "FA/(H+FA)"
    assert out["definitions"]["CSI"] == "H/(H+M+FA)"
    assert out["definitions"]["bias"] == "(H+FA)/(H+M) (frequency bias)"
    assert out["definitions"]["persistence"]
    text = " ".join(out["limits"]).lower()
    assert "retention 7 giorni" in text
    assert "lead ufficiali 15/30/60" in text
    assert "no_orog" in text
    assert "not_informative" in text
    assert "non sono indipendenti" in text
    assert out["source"] and out["method"]


def test_deterministic_and_compact_no_time_dependency():
    doc, bt = _series_doc()
    a = rl.render(rl.build_summary(doc, bt))
    b = rl.render(rl.build_summary(doc, bt))
    assert a == b
    assert "\r" not in a
    assert a.endswith("\n") and a.count("\n") == 1
    assert len(a.encode("utf-8")) < 20000
    # un file piu' grande (stesse metriche, righe duplicate su piu' slot) non
    # fa crescere il riassunto in modo significativo: aggregazione, non serie
    big = json.loads(json.dumps(doc))
    for k in range(200):
        r = dict(big["series"]["rows"][0])
        r["source_slot"] = "2026-12-%02dT%02d:%02d:00Z" % (
            20 + (k % 9), k % 24, k % 60)
        big["series"]["rows"].append(r)
    big_text = rl.render(rl.build_summary(big, bt))
    assert len(big_text.encode("utf-8")) < 20000
    assert abs(len(big_text) - len(a)) < 200


def test_empty_or_missing_verification_is_declared_not_crash():
    out = rl.build_summary({}, None)
    assert out["schema"] == rl.SCHEMA
    assert out["null_reason"] == "verification_series_missing"
    assert out["cases"] == 0 and out["days"] == 0
    assert out["measured_on"] is None
    assert out["sample"]["first_valid_time"] is None
    for lead in ("15", "30", "60"):
        assert out["horizons"][lead]["cases"] == 0
        assert out["horizons"][lead]["null_reason"] == "no_verified_rows"
        assert out["horizons"][lead]["thresholds"]["0.5"]["null_reason"] == \
            "no_verified_rows"
    # anche una serie presente ma senza righe verificate
    doc = {"generated_at": "2026-12-29T12:00:00Z",
           "series": {"rows": []}}
    out2 = rl.build_summary(doc, None)
    assert out2["generated_at"] == "2026-12-29T12:00:00Z"
    assert out2["measured_on"] is None
    assert out2["cases"] == 0


def test_cli_writes_atomic_lf_json_and_tolerates_missing_file(tmp_path):
    doc, bt = _series_doc()
    vpath = tmp_path / "nowcast_verification.json"
    bpath = tmp_path / "nowcast_reliability.json"
    opath = tmp_path / "out" / "nowcast_reliability_live.json"
    vpath.write_text(json.dumps(doc), encoding="utf-8")
    bpath.write_text(json.dumps(bt), encoding="utf-8")
    rc = rl.main(["--verification", str(vpath), "--out", str(opath),
                  "--backtest-reliability", str(bpath)])
    assert rc == 0
    raw = opath.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")
    parsed = json.loads(raw.decode("utf-8"))
    assert parsed["schema"] == rl.SCHEMA
    assert parsed["cases"] == 2
    assert parsed["horizons"]["30"]["thresholds"]["0.5"]["nowcast"]["csi"] == 0.6316
    assert len(raw) < 20000
    # file di verifica mancante (in una cartella senza backtest accanto):
    # exit 0, JSON valido con null_reason
    sub = tmp_path / "vuota"
    sub.mkdir()
    missing = sub / "assente.json"
    out2 = tmp_path / "out2.json"
    rc2 = rl.main(["--verification", str(missing), "--out", str(out2)])
    assert rc2 == 0
    parsed2 = json.loads(out2.read_text(encoding="utf-8"))
    assert parsed2["null_reason"] == "verification_file_missing"
    assert parsed2["reliability_backtest"]["null_reason"] == \
        "reliability_backtest_missing"
