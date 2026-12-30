# -*- coding: utf-8 -*-
"""Test del motore centralizzato di controllo qualita' (scripts/quality).

Casi sintetici per ogni controllo + verifica di aggregazione, CLI su repo
vuoto, satellite NOT_COLLECTED, e smoke test strutturale sul repo reale.
Nessuna rete, nessuna scrittura fuori da tmp_path.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.quality import checks as C
from scripts.quality import catalog
from scripts.quality.audit import main as audit_main, run_audit
from scripts.quality.coherence import (
    check_array_lengths,
    check_completeness,
    check_equal,
    check_nulls_have_reason,
    check_schema,
)
from scripts.quality.physical import check_relation, check_units, check_values
from scripts.quality.spatial import check_coordinates
from scripts.quality.temporal import (
    age_minutes,
    check_epoch_pair,
    check_freshness,
    check_timestamp_list,
    check_validity_not_after_generation,
    parse_timestamp,
)

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 29, 22, 40, 0, tzinfo=UTC)


# ---------------------------------------------------------------------------
# temporal
# ---------------------------------------------------------------------------
def test_parse_timestamp_formati_e_epoch():
    assert parse_timestamp("2026-12-29T22:40:00Z") == NOW
    assert parse_timestamp("2026-12-29T23:40:00+01:00") == NOW
    assert parse_timestamp("2026-12-29T22:40:00") == NOW  # naive assunto UTC
    assert parse_timestamp("2026-12-29") == dt.datetime(2026, 12, 29, tzinfo=UTC)
    assert parse_timestamp(1798584000) == NOW  # epoch s
    assert parse_timestamp(1798584000000) == NOW  # epoch ms
    assert parse_timestamp(1798584000.0) == NOW
    # epoch ms storico (1950-01-01) e 1970: serve l'hint esplicito
    assert parse_timestamp(-631152000000, unit_hint="ms") == dt.datetime(1950, 1, 1, tzinfo=UTC)
    assert parse_timestamp(2678400000, unit_hint="ms") == dt.datetime(1970, 2, 1, tzinfo=UTC)
    assert parse_timestamp("non-una-data") is None
    assert parse_timestamp(None) is None
    assert parse_timestamp(True) is None
    assert parse_timestamp(float("nan")) is None


def test_age_minutes_e_arrotondamento():
    assert age_minutes(NOW, "2026-12-29T22:25:00Z") == 15.0
    assert age_minutes(NOW, "2026-12-29T22:40:30Z") == -0.5
    assert age_minutes(NOW, None) is None


def test_check_freshness_pass_stale_futuro_mancante():
    ok = check_freshness("f", NOW, "2026-12-29T22:25:00Z", 45.0, "generated_at")
    assert ok.status == C.CHECK_PASS and ok.freshness is True
    assert ok.metrics["age_min"] == 15.0

    stale = check_freshness("f", NOW, "2026-12-29T20:00:00Z", 45.0, "generated_at")
    assert stale.status == C.CHECK_FAIL and stale.freshness is True
    assert stale.metrics["age_min"] == 160.0
    assert C.aggregate_status([stale]) == C.SOURCE_STALE

    future = check_freshness("f", NOW, "2026-12-29T22:45:00Z", 45.0, "generated_at")
    assert future.status == C.CHECK_FAIL and future.freshness is True
    assert C.aggregate_status([future]) == C.SOURCE_STALE

    # piccolo scarto di orologio (<= 120 s) tollerato
    clock = check_freshness("f", NOW, "2026-12-29T22:41:00Z", 45.0, "generated_at")
    assert clock.status == C.CHECK_PASS

    missing = check_freshness("f", NOW, None, 45.0, "generated_at")
    assert missing.status == C.CHECK_FAIL and missing.freshness is False
    assert C.aggregate_status([missing]) == C.SOURCE_INVALID


def test_check_timestamp_list_ordine_duplicati_buchi():
    ordered = ["2026-12-29T22:00:00Z", "2026-12-29T22:05:00Z", "2026-12-29T22:10:00Z"]
    r = check_timestamp_list("t", ordered, expected_step_s=300, tolerance_s=1.0)
    assert r.status == C.CHECK_PASS and r.metrics["gaps"] == 0

    dup = check_timestamp_list("t", ["2026-12-29T22:00:00Z", "2026-12-29T22:00:00Z"])
    assert dup.status == C.CHECK_FAIL and dup.metrics["duplicates"] == 1
    dup_ok = check_timestamp_list("t", ["2026-12-29T22:00:00Z", "2026-12-29T22:00:00Z"], allow_duplicates=True)
    assert dup_ok.status == C.CHECK_INFO

    disorder = check_timestamp_list("t", ["2026-12-29T22:05:00Z", "2026-12-29T22:00:00Z"])
    assert disorder.status == C.CHECK_FAIL and disorder.metrics["out_of_order"] == 1

    gap = check_timestamp_list("t", ["2026-12-29T22:00:00Z", "2026-12-29T22:15:00Z"], expected_step_s=300)
    assert gap.status == C.CHECK_WARN and gap.metrics["gaps"] == 1

    bad = check_timestamp_list("t", ["2026-12-29T22:00:00Z", "boh"])
    assert bad.status == C.CHECK_FAIL and bad.metrics["invalid"] == 1

    assert check_timestamp_list("t", []).status == C.CHECK_NA


def test_check_epoch_pair_e_validita():
    ok = check_epoch_pair("e", "2026-12-29T22:25:00Z", 1798583100000)
    assert ok.status == C.CHECK_PASS
    bad = check_epoch_pair("e", "2026-12-29T22:25:00Z", 1798583100000 + 5000)
    assert bad.status == C.CHECK_FAIL
    # radar_timestamp 22:25 non puo' essere dopo generated_at 22:20
    ko = check_validity_not_after_generation("v", "2026-12-29T22:20:00Z", "2026-12-29T22:25:00Z",
                                             allow_future_validity=False)
    assert ko.status == C.CHECK_FAIL
    ok2 = check_validity_not_after_generation("v", "2026-12-29T22:37:00Z", "2026-12-29T22:25:00Z",
                                              allow_future_validity=False)
    assert ok2.status == C.CHECK_PASS


# ---------------------------------------------------------------------------
# physical
# ---------------------------------------------------------------------------
def test_check_values_range_estremi_non_finiti():
    ok = check_values("v", [1.0, 2.0, None, 3.0], unit="m", lo=0.0, hi=10.0, extreme_hi=8.0)
    assert ok.status == C.CHECK_PASS and ok.metrics["n_numeric"] == 3

    out = check_values("v", [1.0, 11.0, -1.0], unit="m", lo=0.0, hi=10.0)
    assert out.status == C.CHECK_FAIL
    assert out.metrics["out_of_plausible"] == 2
    assert [s["value"] for s in out.metrics["out_samples"]] == [11.0, -1.0]

    extreme = check_values("v", [1.0, 9.0, 9.5], unit="m", lo=0.0, hi=10.0, extreme_hi=8.0)
    assert extreme.status == C.CHECK_WARN
    assert extreme.metrics["extreme_flagged"] == 2
    assert extreme.metrics["out_of_plausible"] == 0  # WARN: nessun valore rimosso

    nan = check_values("v", [1.0, float("nan")], unit="m", lo=0.0, hi=10.0)
    assert nan.status == C.CHECK_FAIL and nan.metrics["nonfinite"] == 1

    nonnum = check_values("v", [1.0, "x"], unit="m", lo=0.0, hi=10.0)
    assert nonnum.status == C.CHECK_FAIL and nonnum.metrics["nonnumeric"] == 1

    # limite inferiore estremo
    low = check_values("v", [50.0, 120.0], unit="m", lo=0.0, hi=1000.0, extreme_lo=100.0)
    assert low.status == C.CHECK_WARN and low.metrics["extreme_flagged"] == 1
    assert check_values("v", [None, None], unit="m", lo=0.0, hi=1.0).status == C.CHECK_NA


def test_check_values_accetta_generatori():
    gen = (x for x in [1.0, 2.0, 12.0])
    r = check_values("v", gen, unit="m", lo=0.0, hi=10.0)
    assert r.metrics["n_numeric"] == 3 and r.metrics["out_of_plausible"] == 1


def test_check_units_alias_e_incoerenze():
    ok = check_units("u", {"t": "C", "w": "km/h", "rh": "%", "sst": "degC"}, {"t": "degC", "w": "km/h", "rh": "%", "sst": "C"})
    assert ok.status == C.CHECK_PASS
    bad = check_units("u", {"w": "m/s"}, {"w": "km/h"})
    assert bad.status == C.CHECK_FAIL and bad.metrics["mismatches"] == 1
    missing = check_units("u", {"w": "km/h"}, {"w": "km/h", "t": "degC"})
    assert missing.status == C.CHECK_FAIL and missing.metrics["missing"] == 1
    assert check_units("u", None, {"w": "km/h"}).status == C.CHECK_FAIL
    assert check_units("u", {}, {}).status == C.CHECK_NA


def test_check_relation_gust_ge_wind():
    pass_r = check_relation("r", [(8.0, 10.0), (5.0, 5.0), (None, 3.0)], "le", label="test")
    assert pass_r.status == C.CHECK_PASS and pass_r.metrics["n_pairs"] == 2
    viol = check_relation("r", [(14.0, 19.8), (10.0, 9.0)], "ge", label="gust>=wind", tolerance=0.01)
    assert viol.status == C.CHECK_WARN
    assert viol.metrics["violations"] == 1
    assert viol.metrics["max_deficit"] == pytest.approx(5.79)
    assert viol.metrics["samples"][0]["left"] == 14.0
    strict = check_relation("r", [(14.0, 19.8)], "ge", label="x", severity=C.CHECK_FAIL)
    assert strict.status == C.CHECK_FAIL
    with pytest.raises(ValueError):
        check_relation("r", [], "boh", label="x")


# ---------------------------------------------------------------------------
# spatial
# ---------------------------------------------------------------------------
def test_check_coordinates_bbox_duplicati():
    pts = [{"id": "a", "lat": 45.0, "lon": 9.0}, {"id": "b", "lat": 41.0, "lon": 12.0}]
    ok = check_coordinates("s", pts, bbox=(35.0, 6.0, 48.5, 19.5))
    assert ok.status == C.CHECK_PASS

    outside = check_coordinates("s", pts + [{"id": "c", "lat": 10.0, "lon": 9.0}], bbox=(35.0, 6.0, 48.5, 19.5))
    assert outside.status == C.CHECK_FAIL and outside.metrics["outside_bbox"] == 1

    dup_id = check_coordinates("s", pts + [{"id": "a", "lat": 44.0, "lon": 9.0}], bbox=(35.0, 6.0, 48.5, 19.5))
    assert dup_id.status == C.CHECK_FAIL and dup_id.metrics["duplicate_ids"] == 1

    dup_pos = check_coordinates("s", pts + [{"id": "c", "lat": 45.0, "lon": 9.0}], bbox=(35.0, 6.0, 48.5, 19.5))
    assert dup_pos.status == C.CHECK_WARN and dup_pos.metrics["duplicate_positions"] == 1

    bad = check_coordinates("s", [{"id": "a", "lat": 120.0, "lon": 9.0}], bbox=(35.0, 6.0, 48.5, 19.5))
    assert bad.status == C.CHECK_FAIL and bad.metrics["invalid"] == 1

    missing = check_coordinates("s", [{"id": "a", "lat": None, "lon": 9.0}], bbox=(35.0, 6.0, 48.5, 19.5))
    assert missing.status == C.CHECK_FAIL and missing.metrics["missing_or_non_numeric"] == 1

    empty = check_coordinates("s", [], bbox=(35.0, 6.0, 48.5, 19.5))
    assert empty.status == C.CHECK_FAIL


# ---------------------------------------------------------------------------
# coherence
# ---------------------------------------------------------------------------
def test_check_schema_equal_lengths():
    assert check_schema("s", {"schema": "a/1"}, "a/1").status == C.CHECK_PASS
    assert check_schema("s", {"schema": "b"}, "a/1").status == C.CHECK_FAIL
    assert check_schema("s", [], "a/1").status == C.CHECK_FAIL
    assert check_schema("s", {"v": 2}, None, field="v", allowed=[1, 2]).status == C.CHECK_PASS

    assert check_equal("e", {"a": "x", "b": "x"}).status == C.CHECK_PASS
    eq = check_equal("e", {"a": "x", "b": "y"})
    assert eq.status == C.CHECK_FAIL and "b" in eq.metrics["mismatches"]
    assert check_equal("e", {}).status == C.CHECK_NA

    ok = check_array_lengths("l", {"a": [1, 2], "b": ["x", "y"]}, 2)
    assert ok.status == C.CHECK_PASS
    bad = check_array_lengths("l", {"a": [1, 2], "b": [1]}, 2)
    assert bad.status == C.CHECK_FAIL and bad.metrics["offender_samples"]["b"] == 1


def test_check_completeness_serie_tutte_nulle():
    ok = check_completeness("c", [("a", [1, 2]), ("b", [3, 4])])
    assert ok.status == C.CHECK_PASS and ok.metrics["nulls"] == 0
    warn = check_completeness("c", [("a", [None, None]), ("b", [1, None]), ("c", [2, 3])])
    assert warn.status == C.CHECK_WARN
    assert warn.metrics["all_null_series"] == 1
    assert warn.metrics["nulls"] == 3
    assert warn.metrics["all_null_samples"] == ["a"]
    # parziali: INFO di default, WARN su richiesta
    partial = check_completeness("c", [("a", [1, None])])
    assert partial.status == C.CHECK_INFO
    assert check_completeness("c", [("a", [1, None])], warn_partial_null=True).status == C.CHECK_WARN
    nonfinite = check_completeness("c", [("a", [1.0, float("inf")])])
    assert nonfinite.status == C.CHECK_FAIL and nonfinite.metrics["nonfinite"] == 1
    assert check_completeness("c", []).status == C.CHECK_NA


def test_check_nulls_have_reason():
    items = [{"value": None, "null_reason": "x"}, {"value": None, "null_reason": None}, {"value": 1}]
    r = check_nulls_have_reason("n", items)
    assert r.status == C.CHECK_FAIL and r.metrics["nulls"] == 2 and r.metrics["missing_reason"] == 1
    assert check_nulls_have_reason("n", items[:1]).status == C.CHECK_PASS


# ---------------------------------------------------------------------------
# aggregazione e stato
# ---------------------------------------------------------------------------
def test_aggregate_status_priorita():
    p = C.passed("p", "schema", "ok")
    w = C.warned("w", "physical", "estremo")
    f = C.failed("f", "schema", "rotto")
    stale = check_freshness("fresh", NOW, "2026-12-29T20:00:00Z", 45.0, "g")
    info = C.info("i", "coherence", "info")
    na = C.not_applicable("n", "schema", "n/d")

    assert C.aggregate_status([p, info, na], realtime=True) == C.SOURCE_OK
    assert C.aggregate_status([p, w, info]) == C.SOURCE_DEGRADED
    assert C.aggregate_status([w, stale]) == C.SOURCE_STALE
    assert C.aggregate_status([p, stale, f]) == C.SOURCE_INVALID
    assert C.aggregate_status([p, w], realtime=False) == C.SOURCE_REFERENCE
    assert C.aggregate_status([f], realtime=False) == C.SOURCE_INVALID


def test_summarize_checks():
    rows = [C.passed("a", "schema", "x").as_dict(), C.failed("b", "schema", "y").as_dict(),
            C.info("c", "schema", "z").as_dict()]
    s = C.summarize_checks(iter(rows))
    assert s["total"] == 3 and s["PASS"] == 1 and s["FAIL"] == 1 and s["INFO"] == 1


# ---------------------------------------------------------------------------
# satellite e CLI su repo vuoto
# ---------------------------------------------------------------------------
def _sat_manifest(now=NOW, active=0):
    last_dt = (now - dt.timedelta(minutes=25)).replace(second=0, microsecond=0)

    def slot_iso(i):
        moment = last_dt - dt.timedelta(minutes=5 * (24 - i))
        return moment.strftime("%Y-%m-%dT%H-%M-00Z")

    slots = [slot_iso(i) for i in range(25)]
    last = slots[-1]
    sources = {name: list(slots) for name in ("afa", "eumetsat", "eumetsat_italy", "eumetsat_airmass",
                                              "eumetsat_airmass_italy", "eumetsat_geocolour", "eumetsat_geocolour_italy")}
    afa_meta = {}
    for i, s in enumerate(slots):
        afa_meta[s] = {
            "requested_iso": s, "served_iso": None, "active_pixels": active if i == 0 else 0,
            "has_signal": bool(active and i == 0), "sha256": ("a" if active == 0 else "b%d" % i) * 64,
            "bytes": 2368, "layer": "mtg_fd:li_afa",
        }
    return {"generated_at": (now - dt.timedelta(minutes=6)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "slot": last, "sources": sources, "afa_meta": afa_meta}


def _minimal_manifest_path(tmp_path, manifest):
    p = tmp_path / "manifest.json"
    p.write_text(json.dumps(manifest), encoding="utf-8")
    return str(p)


def test_satellite_not_collected_e_manifest(tmp_path):
    spec = catalog.SOURCES_BY_ID["satellite_engine"]
    empty = catalog.Context(str(tmp_path), NOW)
    res = catalog.evaluate_source(empty, spec)
    assert res["status"] == C.SOURCE_NOT_COLLECTED
    assert res["checks"][0]["status"] == C.CHECK_INFO

    manifest = _sat_manifest()
    ctx = catalog.Context(str(tmp_path), NOW, satellite_manifest=_minimal_manifest_path(tmp_path, manifest))
    res = catalog.evaluate_source(ctx, spec)
    assert res["status"] == C.SOURCE_DEGRADED  # AFA 25 frame identici senza segnale
    ids = {c["id"]: c for c in res["checks"]}
    assert ids["freshness.primary"]["status"] == C.CHECK_PASS
    assert ids["freshness.slot"]["status"] == C.CHECK_PASS
    assert ids["afa.no_signal_identical_frames"]["status"] == C.CHECK_WARN
    assert ids["coherence.slots_25"]["status"] == C.CHECK_PASS

    # con segnale AFA (e sha distinti) il warning AFA sparisce
    manifest2 = _sat_manifest(active=5)
    ctx2 = catalog.Context(str(tmp_path), NOW, satellite_manifest=_minimal_manifest_path(tmp_path, manifest2))
    res2 = catalog.evaluate_source(ctx2, spec)
    assert res2["status"] == C.SOURCE_OK
    assert all(c["id"] != "afa.no_signal_identical_frames" for c in res2["checks"])


def test_sorgente_mancante_e_cli_su_repo_vuoto(tmp_path, capsys):
    ctx = catalog.Context(str(tmp_path), NOW)
    res = catalog.evaluate_source(ctx, catalog.SOURCES_BY_ID["snow_metar"])
    assert res["status"] == C.SOURCE_MISSING
    assert res["checks"][0]["id"] == "file_presence"

    out = tmp_path / "status.json"
    rc = audit_main(["--root", str(tmp_path), "--now", "2026-12-29T22:40:00Z", "--out", str(out), "--quiet"])
    assert rc == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["schema"] == C.STATUS_SCHEMA
    assert doc["summary"]["sources_total"] == len(catalog.SOURCES)
    assert doc["summary"]["by_status"]["MISSING"] == len(catalog.SOURCES) - 1
    assert doc["summary"]["by_status"]["NOT_COLLECTED"] == 1
    assert doc["summary"]["checks_by_status"]["FAIL"] == len(catalog.SOURCES) - 1
    # --strict: INVALID o MISSING -> exit 2
    rc_strict = audit_main(["--root", str(tmp_path), "--now", "2026-12-29T22:40:00Z",
                            "--out", str(out), "--quiet", "--strict"])
    assert rc_strict == 2
    # file scritto con LF, senza BOM
    raw = out.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw


def test_now_non_valido(tmp_path):
    with pytest.raises(SystemExit):
        audit_main(["--root", str(tmp_path), "--now", "ieri", "--out", str(tmp_path / "x.json"), "--quiet"])


# ---------------------------------------------------------------------------
# limite di freschezza del dataset forecast (catalogo, 2026-12-30)
# ---------------------------------------------------------------------------
def test_catalogo_freschezza_forecast_190_min(tmp_path):
    # Misura 2026-12-30: 600 pubblicazioni, 599 intervalli fra generated_at
    # (p50 39,98 / p95 79,93 / p99 100,05 / max 180,06 min; 198/599 > 45 min).
    assert catalog.FORECAST_FRESHNESS_MAX_AGE_MIN == 190.0
    fc = catalog.SOURCES_BY_ID["forecast_openmeteo"]
    der = catalog.SOURCES_BY_ID["derived_forecast_products"]
    assert fc.max_age_min == 190.0
    assert der.max_age_min == 190.0
    # snow_metar ha un altro ciclo di pubblicazione: il suo limite resta 45 min
    assert catalog.SOURCES_BY_ID["snow_metar"].max_age_min == 45.0

    # 106,55 min e' l'eta' reale del dataset nello snapshot 2026-12-30T17:11:33Z
    # (allora STALE con limite 45): con 190 min e' fresco.
    ts = "2026-12-29T20:53:27Z"  # NOW - 106,55 min
    fresh = check_freshness("freshness.primary", NOW, ts, 190.0, "metadata.generated_at")
    assert fresh.status == C.CHECK_PASS and fresh.freshness is True
    assert fresh.metrics["age_min"] == 106.55
    assert fresh.metrics["max_age_min"] == 190.0
    old = check_freshness("freshness.primary", NOW, ts, 45.0, "metadata.generated_at")
    assert old.status == C.CHECK_FAIL and old.freshness is True

    # boundary: 190,0 min passa, 190,5 min e' STALE (FAIL freshness)
    at_limit = check_freshness("f", NOW, "2026-12-29T19:30:00Z", 190.0, "g")
    assert at_limit.metrics["age_min"] == 190.0 and at_limit.status == C.CHECK_PASS
    over = check_freshness("f", NOW, "2026-12-29T19:29:30Z", 190.0, "g")
    assert over.metrics["age_min"] == 190.5 and over.status == C.CHECK_FAIL

    # gli evaluator usano il limite del catalogo (non un 45.0 letterale)
    meta_dir = tmp_path / "data" / "latest"
    meta_dir.mkdir(parents=True)
    (meta_dir / "metadata.json").write_text(json.dumps({
        "dataset_type": "derived_meteorological_risk_data",
        "status": "live",
        "generated_at": ts,
    }), encoding="utf-8")
    ctx = catalog.Context(str(tmp_path), NOW)
    res_fc = catalog.evaluate_source(ctx, fc)
    prim = [c for c in res_fc["checks"] if c["id"] == "freshness.primary"][0]
    assert prim["status"] == C.CHECK_PASS and prim["metrics"]["max_age_min"] == 190.0

    (meta_dir / "hourly_extended.json").write_text(json.dumps({
        "generated_at": ts,
    }), encoding="utf-8")
    res_der = catalog.evaluate_source(ctx, der)
    prim_d = [c for c in res_der["checks"] if c["id"] == "freshness.primary"][0]
    assert prim_d["status"] == C.CHECK_PASS and prim_d["metrics"]["max_age_min"] == 190.0


# ---------------------------------------------------------------------------
# smoke test sul repository reale (struttura, non valori)
# ---------------------------------------------------------------------------
def test_smoke_repo_reale_struttura():
    if not os.path.isfile(os.path.join(ROOT, "data", "latest", "metadata.json")):
        pytest.skip("dati del repository assenti in questa copia")
    doc = run_audit(ROOT, now=NOW, out_path=None)
    assert doc["schema"] == C.STATUS_SCHEMA
    assert doc["summary"]["sources_total"] == len(catalog.SOURCES) == 19
    assert len(doc["sources"]) == 19
    assert sum(doc["summary"]["by_status"].values()) == 19
    allowed = set(C.SOURCE_STATUSES)
    check_allowed = set(C.CHECK_STATUSES)
    for src in doc["sources"]:
        assert src["status"] in allowed
        assert src["id"] == catalog.SOURCES_BY_ID[src["id"]].id
        assert isinstance(src["checks"], list) and src["checks"]
        for c in src["checks"]:
            assert c["status"] in check_allowed
        cs = src["check_summary"]
        assert cs["total"] == len(src["checks"])
        assert sum(cs[k] for k in C.CHECK_STATUSES) == cs["total"]
        # ogni sorgente senza manifest satellite e' l'unica NOT_COLLECTED
        if src["id"] == "satellite_engine":
            assert src["status"] == C.SOURCE_NOT_COLLECTED
    # il documento deve essere serializzabile e ritornare identico
    blob = json.dumps(doc, ensure_ascii=False, allow_nan=False)
    assert json.loads(blob)["summary"]["sources_total"] == 19
