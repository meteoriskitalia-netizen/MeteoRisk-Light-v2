# -*- coding: utf-8 -*-
"""Intervento 4 (sezione 2 del disciplinare): metriche storiche del nowcast.

Test puri e deterministici (nessuna rete): metriche da contingenze note,
FSS multi-scala dal ledger sintetico, soglie su bordo vs intervallo, lead
45/90 non disponibili, coerenza con nowcast_reliability_live, MAE/RMSE
(pesati sui pixel e su scores_row), algorithm_version nell'archivio, CLI.
"""
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

_TESTS = Path(__file__).resolve().parent
_SCRIPTS = _TESTS.parent
_ROOT = _SCRIPTS.parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from radar_engine import nowcast_archive as na          # noqa: E402
from radar_engine import nowcast_field as nf            # noqa: E402
from radar_engine import nowcast_ledger as nl           # noqa: E402
from radar_engine import nowcast_reliability_live as rl  # noqa: E402
from radar_engine import nowcast_verify as nv           # noqa: E402
from scripts.quality import nowcast_performance as npf  # noqa: E402

SLOT0 = nl.parse_iso_ms("2026-12-01T10:00:00Z")
SLOT1 = nl.parse_iso_ms("2026-12-01T10:10:00Z")
SLOT2 = nl.parse_iso_ms("2026-12-01T10:20:00Z")


# ---------------------------------------------------------------------------
# fixture: ledger sintetico con contingenze note
# ---------------------------------------------------------------------------
def _fields():
    obs = np.zeros((80, 80), dtype=np.float32)
    obs[10:30, 10:20] = 1.0     # 200 px >= 0.5
    obs[40:50, 40:50] = 3.0     # 100 px >= 0.5 e >= 2.0
    obs[60:65, 60:65] = 6.0     # 25 px >= 0.5, 2.0 e 5.0
    pred = np.zeros((80, 80), dtype=np.float32)
    pred[12:32, 10:20] = 1.0    # shift di 2 righe
    pred[40:50, 42:52] = 3.0
    pred[60:65, 61:66] = 6.0
    pred[0:5, 70:75] = 0.7      # falsi allarmi sotto 2 mm/h
    dom = np.ones((80, 80), dtype=bool)
    return pred, obs, dom


def _write_ledger(root, slots=(SLOT0, SLOT1), min_rain=True):
    pred, obs, dom = _fields()
    conf = {"15": {}, "30": {}, "60": {}}
    for slot_ms in slots:
        preds, obss, doms, valid = {}, {}, {}, {}
        for lead in (15, 30, 60):
            vms = slot_ms + lead * 60000
            valid[lead] = vms
            preds[lead] = pred.copy()
            obss[lead] = obs.copy()
            doms[lead] = dom.copy()
        nl.append_slot(str(root), slot_ms, preds, obss, doms, valid,
                       generated_ms=slot_ms, grid=(80, 80))
    return pred, obs, dom


def _synthetic_verification(n=2):
    """Serie schema 2 con 2 slot, 2 varianti, lead 15/30/60 x 3 soglie."""
    rows = []
    for slot in ("2026-12-29T10:00:00Z", "2026-12-29T10:10:00Z"):
        for lead in (15, 30, 60):
            for thr in (0.5, 2.0, 5.0):
                for variant, k in (("no_orog", 1), ("orog", 2)):
                    rows.append({
                        "source_slot": slot, "lead_min": lead,
                        "threshold_mmh": thr, "variant": variant,
                        "status": "verified",
                        "valid_time": slot.replace(":00:00Z", ":30:00Z"),
                        "hits": 8 * k, "misses": 2, "false_alarms": 1,
                        "correct_negatives": 9,
                        "hits_persistenza": 6, "misses_persistenza": 4,
                        "false_alarms_persistenza": 2,
                        "correct_negatives_persistenza": 8,
                    })
        rows.append({
            "source_slot": slot, "lead_min": 15, "threshold_mmh": 0.5,
            "variant": None, "status": "not_verifiable",
            "null_reason": "observed_missing",
            "valid_time": slot.replace(":00:00Z", ":15:00Z"),
        })
    return {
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


def _synthetic_backtest():
    return {
        "schema": "meteorisk.nowcast_reliability/1",
        "measured_on": "2026-11-25", "cases": 24, "days": 12,
        "fss_side_km": 15, "csi_thresholds_mmh": [0.5, 2.0, 5.0],
        "method": "backtest di prova",
        "horizons": {
            "30": {"lead_min": 30, "cases": 24, "nowcast_csi": 0.55},
            "60": {"lead_min": 60, "cases": 24, "nowcast_csi": 0.42},
            "90": {"lead_min": 90, "cases": 24, "nowcast_csi": 0.35,
                   "persistence_csi": 0.29, "nowcast_fss": 0.40,
                   "persistence_fss": 0.35, "nowcast_beats_persistence": True,
                   "low_reliability": False},
        },
    }


# ---------------------------------------------------------------------------
# metriche di base
# ---------------------------------------------------------------------------
def test_metrics_from_counts_known_values():
    m = npf.metrics_from_counts(12, 4, 3, 11)
    assert m["contingency"] == {"hits": 12, "misses": 4,
                                "false_alarms": 3, "correct_negatives": 11}
    assert m["pod"] == 0.75                 # 12/16
    assert m["far"] == 0.2                  # 3/15
    assert m["csi"] == 0.6316               # 12/19
    assert m["bias"] == 0.9375              # (12+3)/(12+4)
    z = npf.metrics_from_counts(0, 0, 0, 10)
    assert z["pod"] is None and z["far"] is None
    assert z["csi"] is None and z["bias"] is None


def test_fss_stats_basic_and_nan_ignored():
    s = npf.fss_stats([0.2, float("nan"), 0.4, 0.6, 0.8])
    assert s["n"] == 4
    assert s["mean"] == 0.5
    assert s["median"] == 0.5
    assert s["min"] == 0.2 and s["max"] == 0.8
    assert s["p10"] < s["median"] < s["p90"]
    assert npf.fss_stats([])["n"] == 0
    assert npf.fss_stats([])["mean"] is None


def test_threshold_key_formatting():
    assert npf._threshold_key(0.5) == "0.5"
    assert npf._threshold_key(2.0) == "2.0"
    assert npf._threshold_key(5.0) == "5.0"
    assert npf._threshold_key(0.25) == "0.25"


# ---------------------------------------------------------------------------
# ledger: estrazione, filtri, FSS multi-scala, soglie
# ---------------------------------------------------------------------------
def test_aggregate_ledger_matches_direct_contingency_and_fss(tmp_path):
    pred, obs, dom = _write_ledger(tmp_path)
    out = npf.aggregate_ledger(str(tmp_path), leads=npf.DEFAULT_LEADS)
    assert out["status"] == "CALCOLATO"
    assert out["period"]["days"] == 1
    assert out["sample"]["records"] == 2
    assert out["sample"]["by_lead"]["15"] == {
        "computed_cases": 2, "verified_cases": 2,
        "not_informative_cases": 0}
    for lead in (15, 30, 60):
        entry = out["leads"][str(lead)]
        assert entry["status"] == "CALCOLATO"
        for thr in (0.5, 2.0, 5.0):
            cell = entry["thresholds"][npf._threshold_key(thr)]
            # conteggi diretti su 1 record x 2 slot
            h = int(np.sum((pred >= thr) & (obs >= thr) & dom))
            m = int(np.sum((pred < thr) & (obs >= thr) & dom))
            fa = int(np.sum((pred >= thr) & (obs < thr) & dom))
            cn = int(np.sum((pred < thr) & (obs < thr) & dom))
            assert cell["exact"] is True
            assert cell["cases"] == 2
            assert cell["contingency"] == {
                "hits": 2 * h, "misses": 2 * m,
                "false_alarms": 2 * fa, "correct_negatives": 2 * cn}
            assert cell["csi"] == round(
                (2 * h) / float(2 * (h + m + fa)), 4)
            assert cell["pod"] == round((2 * h) / float(2 * (h + m)), 4)
            assert cell["far"] == round((2 * fa) / float(2 * (h + fa)), 4)
            assert cell["bias"] == round((2 * (h + fa)) / float(2 * (h + m)), 4)
            # FSS: stesso valore archiviato dal ledger, media su 2 slot
            direct = nl.fss_block(pred, obs, dom)[thr]
            for side in (9, 25, 49):
                f = cell["fss"][str(side)]
                assert f["side_px"] == side
                assert f["side_km"] == float(side)
                assert f["n"] == 2
                expected = float(np.float32(direct[side]))
                assert abs(f["mean"] - round(expected, 4)) <= 1e-4
    # lead 45/90 non sono nello schema del ledger
    assert out["leads"]["45"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert out["leads"]["45"]["reason"] == "lead_not_in_ledger_schema"
    assert out["leads"]["90"]["status"] == npf.VALIDATION_UNAVAILABLE


def test_aggregate_ledger_min_rain_pixels_filter(tmp_path):
    # osservato con meno di 100 px >= 0.5 -> not_informative, escluso
    obs = np.zeros((80, 80), dtype=np.float32)
    obs[0:5, 0:5] = 1.0                 # 25 px < 100
    pred = obs.copy()
    dom = np.ones((80, 80), dtype=bool)
    nl.append_slot(str(tmp_path), SLOT0, {15: pred}, {15: obs},
                   {15: dom}, {15: SLOT0 + 15 * 60000}, grid=(80, 80))
    out = npf.aggregate_ledger(str(tmp_path), leads=(15,))
    assert out["status"] == "CALCOLATO"
    assert out["sample"]["by_lead"]["15"]["verified_cases"] == 0
    assert out["sample"]["by_lead"]["15"]["not_informative_cases"] == 1
    assert out["leads"]["15"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert out["leads"]["15"]["reason"] == "no_verified_cases_in_window"


def test_threshold_edge_exact_and_non_edge_interval(tmp_path):
    pred, obs, dom = _write_ledger(tmp_path)
    out = npf.aggregate_ledger(
        str(tmp_path), thresholds=(1.0, 3.0), neighborhoods=(9, 5),
        leads=(15,))
    entry = out["leads"]["15"]["thresholds"]
    # 1.0 e' un bordo dell'istogramma -> esatto e uguale al calcolo diretto
    c1 = entry["1.0"]
    assert c1["exact"] is True
    h1 = int(np.sum((pred >= 1.0) & (obs >= 1.0)))
    assert c1["contingency"]["hits"] == 2 * h1
    # 3.0 e' interna al bin [2, 5) -> nessun numero puntuale, solo intervallo
    c3 = entry["3.0"]
    assert c3["exact"] is False
    assert c3["status"] == npf.VALIDATION_UNAVAILABLE
    assert c3["reason"] == "threshold_not_on_histogram_edge"
    h3 = 2 * int(np.sum((pred >= 3.0) & (obs >= 3.0)))
    lo, hi = c3["bounds"]["hits"]
    assert lo <= h3 <= hi
    assert c3["score_bounds"]["csi"] is not None
    # FSS non archiviato per una soglia diversa da 0.5/2/5
    assert c1["fss"]["9"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert c1["fss"]["9"]["reason"] == "fss_not_archived_for_threshold"
    # intorno 5 non previsto dallo schema del ledger
    assert c1["fss"]["5"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert c1["fss"]["5"]["reason"] == "neighborhood_not_in_ledger_schema"


def test_aggregate_ledger_missing_or_empty(tmp_path):
    out = npf.aggregate_ledger(str(tmp_path / "nope"))
    assert out["status"] == npf.VALIDATION_UNAVAILABLE
    assert out["reason"] == "ledger_dir_missing"
    empty = tmp_path / "empty"
    empty.mkdir()
    out2 = npf.aggregate_ledger(str(empty))
    assert out2["status"] == npf.VALIDATION_UNAVAILABLE
    assert out2["reason"] == "ledger_empty"
    assert out2["sample"]["records"] == 0


def test_aggregate_ledger_valid_time_filter(tmp_path):
    _write_ledger(tmp_path, slots=(SLOT0, SLOT1, SLOT2))
    full = npf.aggregate_ledger(str(tmp_path), leads=(15,))
    assert full["sample"]["by_lead"]["15"]["verified_cases"] == 3
    cutoff = SLOT1 + 15 * 60000
    part = npf.aggregate_ledger(str(tmp_path), leads=(15,),
                                valid_from_ms=cutoff)
    assert part["sample"]["by_lead"]["15"]["verified_cases"] == 2
    assert part["period"]["filter_valid_from"] == nl.iso_from_ms(cutoff)


# ---------------------------------------------------------------------------
# serie operativa: persistenza, coerenza con live, MAE/RMSE
# ---------------------------------------------------------------------------
def test_series_and_compare_with_live():
    doc = _synthetic_verification()
    agg = npf.aggregate_series(doc)
    assert agg["status"] == "CALCOLATO"
    assert agg["period"]["days"] == 1
    lead = agg["leads"]["30"]["thresholds"]["0.5"]
    # variant no_orog: 2 slot x (H=8,M=2,FA=1,CN=9)
    assert lead["contingency"] == {"hits": 16, "misses": 4,
                                   "false_alarms": 2, "correct_negatives": 18}
    assert lead["cases"] == 2
    assert lead["persistence"]["contingency"]["hits"] == 12
    assert lead["persistence"]["csi"] == round(12 / float(12 + 8 + 4), 4)
    assert lead["beats_persistence"] is True
    # variante orog esclusa dai totali
    live = rl.build_summary(doc, _synthetic_backtest())
    cmp_ = npf.compare_with_live(agg, live)
    assert cmp_["status"] == "CALCOLATO"
    assert cmp_["cells_compared"] == 9
    assert cmp_["cells_match"] == 9
    assert cmp_["all_match"] is True
    # modifica di un contatore -> non coincide piu'
    bad = json.loads(json.dumps(doc))
    for r in bad["series"]["rows"]:
        if (r.get("variant") == "no_orog" and r.get("lead_min") == 15
                and r.get("threshold_mmh") == 0.5
                and r.get("status") == "verified"):
            r["hits"] += 1
            break
    cmp_bad = npf.compare_with_live(npf.aggregate_series(bad), live)
    assert cmp_bad["all_match"] is False
    assert len(cmp_bad["mismatches"]) == 1
    # lead 45/90 non presenti nelle righe
    assert agg["leads"]["45"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert agg["leads"]["45"]["reason"] == "lead_not_in_series_rows"


def test_compare_with_live_missing():
    out = npf.compare_with_live({"status": "CALCOLATO", "leads": {}}, {})
    assert out["status"] == npf.VALIDATION_UNAVAILABLE
    assert out["reason"] == "live_summary_missing"
    out2 = npf.compare_with_live(
        {"status": npf.VALIDATION_UNAVAILABLE, "reason": "x"},
        _synthetic_backtest())
    assert out2["reason"] == "aggregate_unavailable"


def test_mae_rmse_from_series_weighted_and_unavailable():
    doc = _synthetic_verification()
    out = npf.mae_rmse_from_series(doc)
    assert out["status"] == npf.VALIDATION_UNAVAILABLE
    assert out["rows_with_mae_rmse"] == 0
    assert "no_stored_mae_rmse" in out["reason"]
    # aggiungi mae/rmse a due righe no_orog (lead 15, soglia 0.5)
    rows = [r for r in doc["series"]["rows"]
            if r.get("status") == "verified"
            and r.get("variant") == "no_orog" and r.get("lead_min") == 15
            and r.get("threshold_mmh") == 0.5]
    rows[0].update({"mae_mmh": 0.2, "rmse_mmh": 0.4, "domain_pixels": 100})
    rows[1].update({"mae_mmh": 0.6, "rmse_mmh": 1.0, "domain_pixels": 300})
    out2 = npf.mae_rmse_from_series(doc)
    assert out2["status"] == "CALCOLATO"
    cell = out2["by_lead"]["15"]["0.5"]
    assert cell["rows"] == 2 and cell["pixels"] == 400
    assert cell["mae_mmh"] == round((0.2 * 100 + 0.6 * 300) / 400.0, 4)
    assert cell["rmse_mmh"] == round(
        math.sqrt((0.4 ** 2 * 100 + 1.0 ** 2 * 300) / 400.0), 4)


def test_scores_row_adds_mae_and_rmse():
    class _RD:
        def pixel_to_lonlat(self, r, c):
            return (10.0 + 0.01 * c, 40.0 + 0.01 * r)

    pred = np.zeros((30, 30), dtype=np.float32)
    obs = np.zeros((30, 30), dtype=np.float32)
    pred[2:12, :] = 1.0
    obs[0:10, :] = 1.0
    pers = obs.copy()
    dom = np.ones((30, 30), dtype=bool)
    row = nv.scores_row("2026-12-01T10:00:00Z", 15,
                        "2026-12-01T10:15:00Z", 0.5, pred, pers, obs, dom,
                        _RD())
    assert row["status"] == "verified"
    assert row["hits"] == 240 and row["misses"] == 60
    assert row["false_alarms"] == 60 and row["correct_negatives"] == 540
    assert row["mae_mmh"] == round(120.0 / 900.0, 4)
    assert row["rmse_mmh"] == round(math.sqrt(120.0 / 900.0), 4)
    # not_informative: campi presenti ma null
    obs2 = np.zeros((30, 30), dtype=np.float32)
    obs2[0:2, 0:2] = 1.0
    r2 = nv.scores_row("2026-12-01T10:00:00Z", 15,
                       "2026-12-01T10:15:00Z", 0.5, pred, pers, obs2, dom,
                       _RD())
    assert r2["status"] == "not_informative"
    assert r2["mae_mmh"] is None and r2["rmse_mmh"] is None
    nv_rows = nv.not_verifiable_rows("2026-12-01T10:00:00Z", 15,
                                     "2026-12-01T10:15:00Z", "observed_missing")
    assert all(r["mae_mmh"] is None and r["rmse_mmh"] is None
               for r in nv_rows)


# ---------------------------------------------------------------------------
# documento: backtest, non disponibili, archivio
# ---------------------------------------------------------------------------
def test_build_performance_blocks(tmp_path):
    _write_ledger(tmp_path)
    doc = npf.build_performance(
        ledger_dir=str(tmp_path), verification_doc=_synthetic_verification(),
        live_doc=None, backtest_doc=_synthetic_backtest(),
        generated_at="2026-12-29T12:00:00Z", ledger_commit="abc123")
    assert doc["schema"] == npf.SCHEMA
    assert doc["generated_at"] == "2026-12-29T12:00:00Z"
    assert doc["sources"]["ledger"]["commit"] == "abc123"
    assert doc["operational_ledger"]["status"] == "CALCOLATO"
    assert doc["recent_7d"]["status"] == "CALCOLATO"
    # lead 45: non disponibile, nessun backtest
    l45 = doc["operational_ledger"]["leads"]["45"]
    assert l45["status"] == npf.VALIDATION_UNAVAILABLE
    assert doc["lead_45"]["status"] == npf.VALIDATION_UNAVAILABLE
    # lead 90: non disponibile nella serie, backtest statico citato
    l90 = doc["operational_ledger"]["leads"]["90"]
    assert l90["status"] == npf.VALIDATION_UNAVAILABLE
    bt = l90["backtest_statico"]
    assert bt["status"].startswith("DISPONIBILE")
    assert bt["values"]["nowcast_csi"] == 0.35
    assert bt["cases"] == 24
    assert doc["lead_90_operational"]["status"] == npf.VALIDATION_UNAVAILABLE
    # MAE/RMSE e geografia: non disponibili con motivo
    assert doc["mae_rmse"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert doc["mae_rmse"]["reason"]
    assert doc["geographic_breakdown"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert doc["geographic_breakdown"]["reason"]
    # sweep soglie sui bordi dell'istogramma
    assert doc["threshold_sweep"]["thresholds_mmh"] == \
        list(npf.SWEEP_THRESHOLDS)
    assert doc["threshold_sweep"]["leads"]["15"]["0.5"]["exact"] is True
    # consistenza non calcolabile senza live: dichiarata
    assert doc["consistency"]["ledger_vs_live_summary"]["status"] == \
        npf.VALIDATION_UNAVAILABLE
    # render deterministico e JSON valido
    t1 = npf.render(doc)
    t2 = npf.render(json.loads(t1))
    assert t1 == t2
    assert "NaN" not in t1 and "Infinity" not in t1


def test_build_performance_missing_ledger(tmp_path):
    doc = npf.build_performance(
        ledger_dir=str(tmp_path / "assente"),
        verification_doc=_synthetic_verification(), live_doc=None,
        backtest_doc=None)
    assert doc["operational_ledger"]["status"] == npf.VALIDATION_UNAVAILABLE
    assert doc["operational_ledger"]["reason"] == "ledger_dir_missing"
    assert doc["recent_7d"]["status"] == "CALCOLATO"
    assert doc["lead_90_operational"]["backtest_statico"]["status"] == \
        npf.VALIDATION_UNAVAILABLE
    assert doc["generated_at"] == "2026-12-29T12:00:00Z"


def test_archive_record_has_algorithm_version_and_parameters(tmp_path):
    payload = {
        "schema": nf.SCHEMA, "available": True, "null_reason": None,
        "source": nf.SOURCE, "source_slot": "2026-12-01T10:00:00Z",
        "generated_at": "2026-12-01T10:02:00Z", "unit": "mm/h",
        "motion": "optical_flow", "motion_algorithm": nf.MOTION_ALGORITHM,
        "motion_scale": "sm20", "motion_scale_sigma_px": 8.0,
        "motion_speed_factor": 0.8, "transport_mode": "single",
        "hf_restore": {"enabled": True, "method": "unsharp"},
        "truncation": {"max_lead_min": 90},
        "decay": {"enabled": True, "method": "rear_erosion"},
        "ensemble": {"enabled": True, "members": 20},
        "reanchor": {"window_min": 30},
        "official_leads": [15, 30, 60], "leads_total": 18,
        "leads": [], "grid": {"crs": "EPSG:3857", "bounds": [0, 0, 1, 1],
                              "width": 10, "height": 10,
                              "resolution_m": 1500},
        "output_bytes": {"images": {}},
    }
    rec = na.compact(payload)
    av = na._algorithm_version()
    assert av is not None and av.startswith("sha256:")
    assert len(av) == len("sha256:") + 64
    assert rec["algorithm_version"] == av
    p = rec["parameters"]
    assert p["motion_scale"] == "sm20"
    assert p["motion_speed_factor"] == 0.8
    assert p["transport_mode"] == "single"
    assert p["truncation_max_lead_min"] == 90
    assert p["decay_enabled"] is True
    assert p["ensemble_enabled"] is True
    assert p["ensemble_members"] == 20
    assert p["reanchor_window_min"] == 30
    assert p["official_leads"] == [15, 30, 60]
    # il record resta JSON serializzabile e senza BOM/CR
    text = json.dumps(rec, ensure_ascii=False, allow_nan=False)
    assert "algorithm_version" in text and "parameters" in text


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def test_cli_deterministic_and_consistency(tmp_path):
    ledger_root = tmp_path / "nowcast_ledger"
    _write_ledger(ledger_root, slots=(SLOT0, SLOT1))
    # verifica e live derivati dalle stesse righe (consistenza 9/9)
    doc = _synthetic_verification()
    live = rl.build_summary(doc, _synthetic_backtest())
    ver_path = tmp_path / "verification.json"
    live_path = tmp_path / "live.json"
    bt_path = tmp_path / "backtest.json"
    ver_path.write_text(json.dumps(doc), encoding="utf-8")
    live_path.write_text(json.dumps(live), encoding="utf-8")
    bt_path.write_text(json.dumps(_synthetic_backtest()), encoding="utf-8")
    out1 = tmp_path / "out1.json"
    out2 = tmp_path / "out2.json"
    common = [
        "--ledger-dir", str(ledger_root), "--ledger-commit", "deadbeef",
        "--verification", str(ver_path), "--live", str(live_path),
        "--backtest", str(bt_path), "--generated-at", "2026-12-29T12:00:00Z",
    ]
    assert npf.main(common + ["--out", str(out1)]) == 0
    assert npf.main(common + ["--out", str(out2)]) == 0
    b1 = Path(out1).read_bytes()
    b2 = Path(out2).read_bytes()
    assert b1 == b2
    assert b"\r" not in b1 and not b1.startswith(b"\xef\xbb\xbf")
    doc_out = json.loads(b1.decode("utf-8"))
    assert doc_out["schema"] == npf.SCHEMA
    assert doc_out["sources"]["ledger"]["commit"] == "deadbeef"
    assert doc_out["sources"]["verification_series"]["sha256"]
    assert doc_out["operational_ledger"]["sample"]["records"] == 2
    # la finestra di 7 giorni del live e' confrontata col ledger (sintetico:
    # verifica e ledger hanno numeri diversi -> cells_compared 9, all_match
    # False ma il confronto e' avvenuto)
    cv = doc_out["consistency"]["ledger_vs_live_summary"]
    assert cv["status"] == "CALCOLATO"
    assert cv["cells_compared"] == 9
    assert doc_out["consistency"]["series_vs_live_summary"]["all_match"] is True
