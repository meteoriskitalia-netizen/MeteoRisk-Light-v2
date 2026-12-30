# -*- coding: utf-8 -*-
"""Test asset client colonnare meteorisk-points-client.json (formato mri-points-client/1).

Copertura:
- parita' valori col canonico reale live (data/latest/meteorisk-points.json):
  round-trip completo + ricostruzione canonica esatta, schema, catalogo campi
  dinamico, coverage calcolata, dimensioni raw/gzip (criteri di accettazione);
- determinismo, idempotenza (secondo run non riscrive), scrittura atomica;
- guardia: canonico mancante / JSON invalido / placeholder vuoto / lunghezze
  incoerenti -> nessuna scrittura, exit non bloccante (0) o --strict (2);
- casi sintetici: campo tutti-null omesso, campo assente (absent_fields),
  campo presente solo in alcuni punti (partial + colonna di null), campo nuovo
  dinamico, modello tutto-null;
- integrazione pipeline: update-weather-data.yml (step dopo build, prima di
  validate, non bloccante), publish_dataset.py (pubblica il client e rimuove
  un asset stantio), build_pages_site.sh (copia data/latest + guardia).
"""
import copy
import gzip
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import build_points_client as bpc  # noqa: E402

LIVE_POINTS = ROOT / "data" / "latest" / "meteorisk-points.json"


# ---------------------------------------------------------------------------
# Fixture canonico reale live (una sola lettura per sessione)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def live():
    if not LIVE_POINTS.exists():
        pytest.skip("canonico live assente: %s" % LIVE_POINTS)
    raw = LIVE_POINTS.read_bytes()
    canonical = json.loads(raw.decode("utf-8"))
    t0 = time.perf_counter()
    doc = bpc.build_client_document(canonical)
    build_ms = (time.perf_counter() - t0) * 1000.0
    blob = bpc._dump_bytes(doc)
    return {"raw": raw, "canonical": canonical, "doc": doc, "blob": blob,
            "build_ms": build_ms}


def _expected_catalog(canonical):
    """Catalogo atteso calcolato indipendentemente dal modulo (unione dinamica)."""
    models = list(canonical.get("models") or [])
    points = canonical.get("points") or []
    hourly, daily = [], []
    for m in models:
        for p in points:
            mod = (p.get("models") or {}).get(m) or {}
            for f in (mod.get("hourly") or {}):
                if f not in hourly:
                    hourly.append(f)
            for f in (mod.get("daily") or {}):
                if f not in daily:
                    daily.append(f)
    return hourly, daily


def _expected_coverage(canonical):
    """Coverage attesa calcolata indipendentemente dal modulo."""
    models = list(canonical.get("models") or [])
    points = canonical.get("points") or []
    hourly, _ = _expected_catalog(canonical)
    hours = len(next(iter((points[0]["models"].get(models[0]) or {}).get("hourly", {}).values())))
    out = {}
    for m in models:
        full, partial, missing, absent = [], [], [], []
        cells_null = 0
        for f in hourly:
            nulls = 0
            nonnull = 0
            present = False
            for p in points:
                h = ((p.get("models") or {}).get(m) or {}).get("hourly") or {}
                if f in h:
                    present = True
                    arr = h[f]
                    nulls += sum(1 for v in arr if v is None)
                    nonnull += sum(1 for v in arr if v is not None)
                else:
                    nulls += hours
            cells_null += nulls
            if nonnull == 0:
                missing.append(f)
                if not present:
                    absent.append(f)
            elif nulls == 0:
                full.append(f)
            else:
                partial.append(f)
        total = len(points) * hours * len(hourly)
        out[m] = {
            "fields_total": len(hourly),
            "fields_full": len(full),
            "fields_partial": len(partial),
            "fields_null": len(missing),
            "fields_covered": len(full) + len(partial),
            "cells_total": total,
            "cells_null": cells_null,
            "null_pct": round(100.0 * cells_null / total, 1) if total else 0.0,
            "missing_fields": missing,
            "partial_fields": partial,
            "absent_fields": absent,
        }
    return out


# ---------------------------------------------------------------------------
# Live: schema, catalogo dinamico, coverage, colonne
# ---------------------------------------------------------------------------
def test_live_schema_catalogo_e_coverage(live):
    canonical = live["canonical"]
    doc = live["doc"]
    points = canonical["points"]
    models = canonical["models"]

    assert doc["client_format"] == "mri-points-client/1"
    assert doc["source_generated_at"] == canonical["generated_at"]
    assert doc["generated_at"] == canonical["generated_at"]
    assert doc["schema_version"] == canonical["schema_version"]
    assert doc["status"] == canonical["status"]
    assert doc["timezone"] == canonical["timezone"]
    assert doc["day0"] == canonical["day0"]
    assert doc["forecast_days"] == canonical["forecast_days"]
    assert doc["models"] == models
    for k in canonical:
        if k not in ("points", "models"):
            assert doc[k] == canonical[k], "chiave di testa non copiata: %s" % k

    hours = len(next(iter(points[0]["models"][models[0]]["hourly"].values())))
    days = len(next(iter(points[0]["models"][models[0]]["daily"].values())))
    assert doc["hours"] == hours == 72
    assert doc["days"] == days == 3

    # Catalogo campi: unione dinamica, nessuna lista hardcodata.
    exp_hourly, exp_daily = _expected_catalog(canonical)
    assert doc["field_catalog"]["hourly"] == exp_hourly
    assert doc["field_catalog"]["daily"] == exp_daily
    assert len(exp_hourly) > 0 and len(exp_daily) > 0

    # Coverage calcolata: coincide con il calcolo indipendente del test.
    exp_cov = _expected_coverage(canonical)
    assert doc["coverage"] == exp_cov
    for m in models:
        cov = doc["coverage"][m]
        assert cov["fields_full"] + cov["fields_partial"] + cov["fields_null"] == cov["fields_total"]
        assert cov["fields_covered"] == cov["fields_full"] + cov["fields_partial"]
        assert cov["fields_total"] == len(exp_hourly)
        assert cov["cells_total"] == len(points) * hours * len(exp_hourly)
        assert set(cov["missing_fields"]).isdisjoint(cov["partial_fields"])

    # Punti / summary allineati e identici al canonico.
    assert len(doc["points_meta"]) == len(points)
    for i, p in enumerate(points):
        meta = {k: v for k, v in p.items() if k not in ("models", "summary")}
        assert doc["points_meta"][i] == meta
        assert doc["summary"][i] == p["summary"]

    # Colonne: campi omessi == missing_fields; lunghezze coerenti.
    cm = doc["models_columnar"]
    assert set(cm) == set(models)
    for m in models:
        assert set(cm[m]["daily"]) == set(exp_daily)
        for f, cols in cm[m]["daily"].items():
            assert len(cols) == len(points), (m, "daily", f)
            assert all(isinstance(a, list) and len(a) == days for a in cols), (m, "daily", f)
        missing = set(doc["coverage"][m]["missing_fields"])
        assert set(cm[m]["hourly"]) == set(exp_hourly) - missing
        for f, cols in cm[m]["hourly"].items():
            assert len(cols) == len(points), (m, "hourly", f)
            assert all(isinstance(a, list) and len(a) == hours for a in cols), (m, "hourly", f)
            # nessuna colonna pubblicata e' tutta null
            assert any(v is not None for a in cols for v in a), (m, "hourly", f)
        for f in missing:
            assert any(all(v is None for v in (p["models"][m]["hourly"].get(f) or [None] * hours))
                       for p in points)
        # i campi mancanti del live sono quelli del contratto attuale
    assert set(doc["coverage"]["best_match"]["missing_fields"]) == {"k_index"}
    assert len(doc["coverage"]["ecmwf_ifs"]["missing_fields"]) == 33
    assert doc["coverage"]["ecmwf_ifs"]["partial_fields"] == ["convective_inhibition"]


# ---------------------------------------------------------------------------
# Live: parita' valori (round-trip) e criteri dimensionali
# ---------------------------------------------------------------------------
def test_live_roundtrip_parita_valori(live):
    canonical = live["canonical"]
    doc = live["doc"]
    ok, detail = bpc.verify_roundtrip(doc, canonical)
    assert ok, detail
    recon = bpc.reconstruct_canonical(doc)
    # Sul live il canonico ha tutte le chiavi (presenti anche se all-null):
    # la ricostruzione deve essere ESATTAMENTE uguale al canonico.
    assert recon == canonical
    # controprova: ogni valore canonico e' presente identico nella colonna
    cm = doc["models_columnar"]
    for i, p in enumerate(canonical["points"]):
        for m in canonical["models"]:
            for f, arr in p["models"][m]["hourly"].items():
                if f in cm[m]["hourly"]:
                    assert cm[m]["hourly"][f][i] == arr
                else:
                    assert f in doc["coverage"][m]["missing_fields"]
                    assert all(v is None for v in arr)
            for f, arr in p["models"][m]["daily"].items():
                assert cm[m]["daily"][f][i] == arr


def test_live_dimensioni_raw_gzip_accettazione(live, tmp_path):
    raw = live["raw"]
    blob = live["blob"]
    gz = gzip.compress(blob, compresslevel=6, mtime=0)
    gz_canonical = gzip.compress(raw, compresslevel=6, mtime=0)
    print("live raw=%d client=%d gzip6=%d gzip6_canonico=%d build_ms=%.0f" % (
        len(raw), len(blob), len(gz), len(gz_canonical), live["build_ms"]))
    # Criteri di accettazione (studio work_p2_perf/REPORT.md, Fase 1)
    assert len(blob) <= 7_350_000
    assert len(gz) <= 1_800_000
    # riduzione reale, non solo soglia assoluta
    assert len(blob) <= int(len(raw) * 0.66)
    assert len(gz) <= int(len(gz_canonical) * 0.80)
    # JSON compatto, UTF-8, nessun BOM/CR
    assert blob[:1] == b"{" and b"\r" not in blob and not blob.startswith(b"\xef\xbb\xbf")
    assert blob == json.dumps(live["doc"], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    # idempotenza su disco: scrive, poi il secondo run NON riscrive (mtime)
    out = tmp_path / "meteorisk-points-client.json"
    rc1, info1 = bpc.run(LIVE_POINTS, out, quiet=True)
    assert rc1 == 0 and info1["ok"] and info1["written"] and not info1["unchanged"]
    assert out.read_bytes() == blob
    mtime1 = out.stat().st_mtime_ns
    rc2, info2 = bpc.run(LIVE_POINTS, out, quiet=True)
    assert rc2 == 0 and info2["ok"] and info2["unchanged"] and not info2["written"]
    assert out.stat().st_mtime_ns == mtime1
    assert out.read_bytes() == blob
    assert hashlib.sha256(blob).hexdigest() == info2["sha256"]
    # nessun file temporaneo residuo
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


# ---------------------------------------------------------------------------
# Guardia: canonico mancante/invalido -> nessuna scrittura, non bloccante
# ---------------------------------------------------------------------------
def test_guardia_canonico_mancante_invalido_non_bloccante(tmp_path):
    out = tmp_path / "client.json"
    missing = tmp_path / "nope.json"
    rc, info = bpc.run(missing, out, quiet=True)
    assert rc == 2 and info["reason"] == "canonical_missing"
    assert not out.exists()
    assert bpc.main(["--src", str(missing), "--out", str(out), "--strict"]) == 2
    assert bpc.main(["--src", str(missing), "--out", str(out)]) == 0
    assert not out.exists()

    bad = tmp_path / "bad.json"
    bad.write_text("{non-json", encoding="utf-8")
    sentinel = b'{"sentinel":true}'
    out.write_bytes(sentinel)
    rc, info = bpc.run(bad, out, quiet=True)
    assert rc == 2 and info["reason"] == "invalid_json"
    assert out.read_bytes() == sentinel  # file esistente NON toccato

    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"schema_version": 4, "status": "empty",
                                 "generated_at": "2026-12-30T00:00:00Z",
                                 "models": ["best_match", "ecmwf_ifs"], "points": []}),
                     encoding="utf-8")
    rc, info = bpc.run(empty, out, quiet=True)
    assert rc == 2 and info["reason"].startswith("invalid_canonical")
    assert out.read_bytes() == sentinel

    # lunghezze serie incoerenti -> canonico non valido
    bad_len = _mini_canonical()
    bad_len["points"][0]["models"]["best_match"]["hourly"]["temperature_2m"] = [1.0]
    bad_len["points"][1]["models"]["best_match"]["hourly"]["temperature_2m"] = [1.0, 2.0]
    p = tmp_path / "badlen.json"
    p.write_text(json.dumps(bad_len), encoding="utf-8")
    rc, info = bpc.run(p, out, quiet=True)
    assert rc == 2 and "lunghezze" in info["reason"]
    assert out.read_bytes() == sentinel


# ---------------------------------------------------------------------------
# Sintetico: all-null omessi, absent_fields, partial, campo dinamico
# ---------------------------------------------------------------------------
def _mini_canonical():
    def point(pid, sigla, bm_h, ec_h, bm_d=None, ec_d=None):
        return {
            "id": pid, "provinceIdx": pid, "sigla": sigla, "coordIdx": 0,
            "lat": 45.0 + pid, "lon": 9.0 + pid, "elevation": 100 + pid,
            "models": {
                "best_match": {
                    "daily": bm_d if bm_d is not None else {"temperature_2m_max": [10.0 + pid]},
                    "hourly": bm_h,
                },
                "ecmwf_ifs": {
                    "daily": ec_d if ec_d is not None else {"temperature_2m_max": [9.0 + pid]},
                    "hourly": ec_h,
                },
            },
            "summary": [{"day": "2026-12-30", "temp_max": 10.0 + pid}],
        }

    pts = [
        point(0, "TO",
              {"temperature_2m": [1.5, None], "k_index": [None, None],
               "solo_best": [3.0, 4.0], "nuovo_campo": [7.0, 8.0]},
              {"temperature_2m": [None, 2.0], "k_index": [None, None]}),
        point(1, "MI",
              {"temperature_2m": [None, 5.0], "k_index": [None, None],
               "nuovo_campo": [9.0, None]},
              {"temperature_2m": [1.0, None]}),
    ]
    return {
        "schema_version": 4, "status": "live",
        "generated_at": "2026-12-30T12:00:00+00:00",
        "forecast_days": 1, "timezone": "Europe/Rome",
        "models": ["best_match", "ecmwf_ifs"], "day0": "2026-12-30",
        "hourly_optional": {"params": ["nuovo_campo"]},
        "fallback": {"schema": "meteorisk.fallback/1", "active": False},
        "data_status": {"schema": "meteorisk.data_status/1", "source_status": "OK"},
        "points": pts,
    }


def test_sintetico_campi_null_missing_partial_dinamici():
    # 1) modello con un campo tutti-null presente (k_index) e uno mai presente
    #    (solo_best in ecmwf): entrambi omessi; absent_fields distingue i due.
    canonical = _mini_canonical()
    doc = bpc.build_client_document(canonical)
    assert doc["client_format"] == "mri-points-client/1"
    assert doc["hours"] == 2 and doc["days"] == 1
    assert doc["field_catalog"]["hourly"] == [
        "temperature_2m", "k_index", "solo_best", "nuovo_campo"]
    assert doc["fallback"] == canonical["fallback"]
    assert doc["data_status"] == canonical["data_status"]

    bm = doc["coverage"]["best_match"]
    ec = doc["coverage"]["ecmwf_ifs"]
    # best_match: temperature_2m parziale (null in 2 celle su 4), k_index
    # tutti-null presente, solo_best parziale (assente in punto 1, non tempo),
    # nuovo_campo parziale (null in punto 1).
    assert bm["fields_total"] == 4
    assert bm["fields_full"] == 0
    assert bm["fields_null"] == 1 and bm["missing_fields"] == ["k_index"]
    assert bm["absent_fields"] == []
    assert bm["partial_fields"] == ["temperature_2m", "solo_best", "nuovo_campo"]
    assert bm["fields_covered"] == 3
    assert bm["cells_total"] == 2 * 2 * 4
    # k_index 4 null; temp 2 null; solo_best: punto1 assente -> 2 null;
    # nuovo_campo: 1 null -> totale 9
    assert bm["cells_null"] == 9
    assert bm["null_pct"] == round(100.0 * 9 / 16, 1)

    # ecmwf: k_index tutti-null presente; solo_best mai presente -> absent;
    # nuovo_campo mai presente -> absent; temperature_2m parziale.
    assert ec["fields_total"] == 4
    assert ec["fields_covered"] == 1 and ec["fields_full"] == 0 and ec["fields_partial"] == 1
    assert ec["fields_null"] == 3
    assert ec["missing_fields"] == ["k_index", "solo_best", "nuovo_campo"]
    assert ec["absent_fields"] == ["solo_best", "nuovo_campo"]
    assert ec["cells_total"] == 16
    assert ec["cells_null"] == 14  # 4 k_index + 4 solo_best + 4 nuovo + 2 temp
    assert ec["null_pct"] == round(100.0 * 14 / 16, 1)

    cm = doc["models_columnar"]
    assert set(cm["best_match"]["hourly"]) == {"temperature_2m", "solo_best", "nuovo_campo"}
    assert "k_index" not in cm["best_match"]["hourly"]
    assert set(cm["ecmwf_ifs"]["hourly"]) == {"temperature_2m"}

    # Campo presente in un punto, assente in un altro: colonna con [None]*hours
    # per il punto mancante (stessa semantica del null).
    assert cm["best_match"]["hourly"]["solo_best"] == [[3.0, 4.0], [None, None]]
    assert cm["best_match"]["hourly"]["nuovo_campo"] == [[7.0, 8.0], [9.0, None]]
    assert cm["ecmwf_ifs"]["hourly"]["temperature_2m"] == [[None, 2.0], [1.0, None]]
    # daily sempre colonnato (anche all-null)
    assert cm["best_match"]["daily"]["temperature_2m_max"] == [[10.0], [11.0]]
    assert cm["ecmwf_ifs"]["daily"]["temperature_2m_max"] == [[9.0], [10.0]]

    # Round-trip semantico: le chiavi assenti in canonico valgono serie di null.
    ok, detail = bpc.verify_roundtrip(doc, canonical)
    assert ok, detail
    recon = bpc.reconstruct_canonical(doc)
    # k_index ripristinato come null array (era presente tutti-null);
    # absent_fields NON materializzati nel canonico ricostruito.
    assert recon["points"][0]["models"]["ecmwf_ifs"]["hourly"].get("k_index") == [None, None]
    assert "solo_best" not in recon["points"][0]["models"]["ecmwf_ifs"]["hourly"]
    assert "nuovo_campo" not in recon["points"][0]["models"]["ecmwf_ifs"]["hourly"]
    # il campo assente nel punto 1 di best_match viene materializzato null
    # (verifica semantica: verify_roundtrip tratta assente == null)
    assert recon["points"][1]["models"]["best_match"]["hourly"]["solo_best"] == [None, None]

    # determinismo: due build -> stessi byte; idempotenza su disco
    blob1 = bpc._dump_bytes(doc)
    blob2 = bpc._dump_bytes(bpc.build_client_document(copy.deepcopy(canonical)))
    assert blob1 == blob2


def test_sintetico_modello_tutto_null_e_totale(tmp_path):
    canonical = _mini_canonical()
    for p in canonical["points"]:
        for f in p["models"]["ecmwf_ifs"]["hourly"]:
            p["models"]["ecmwf_ifs"]["hourly"][f] = [None, None]
    src = tmp_path / "src.json"
    out = tmp_path / "out.json"
    src.write_text(json.dumps(canonical), encoding="utf-8")
    rc, info = bpc.run(src, out, quiet=True)
    assert rc == 0 and info["ok"] and out.exists()
    doc = info["client"]
    ec = doc["coverage"]["ecmwf_ifs"]
    assert ec["fields_covered"] == 0 and ec["fields_full"] == 0
    assert ec["fields_null"] == ec["fields_total"] == 4
    assert ec["cells_null"] == ec["cells_total"]
    assert ec["null_pct"] == 100.0
    assert doc["models_columnar"]["ecmwf_ifs"]["hourly"] == {}
    ok, detail = bpc.verify_roundtrip(doc, canonical)
    assert ok, detail


# ---------------------------------------------------------------------------
# Integrazione pipeline (statica + publish runtime su directory temporanee)
# ---------------------------------------------------------------------------
def test_integrazione_workflow_e_script_canonico():
    wf_path = ROOT / ".github" / "workflows" / "update-weather-data.yml"
    wf_text = wf_path.read_text(encoding="utf-8")
    wf = yaml.safe_load(wf_text)  # YAML valido
    steps = wf["jobs"]["pipeline"]["steps"]
    names = [s.get("name", "") for s in steps]
    idx_build = next(i for i, n in enumerate(names) if "Build dataset derivato" in n)
    idx_client = next(i for i, s in enumerate(steps)
                      if "scripts/build_points_client.py" in str(s.get("run", "")))
    idx_validate = next(i for i, n in enumerate(names) if "Valida dataset (staging)" in n)
    assert idx_build < idx_client < idx_validate
    step = steps[idx_client]
    assert step.get("if") == "steps.build.outputs.build_ok == 'true'"
    run = step["run"]
    assert "python scripts/build_points_client.py" in run
    assert "exit 0" in run  # non bloccante
    assert "meteorisk-points-client.json" in wf_text

    pub_src = (SCRIPTS / "publish_dataset.py").read_text(encoding="utf-8")
    assert "meteorisk-points-client.json" in pub_src
    sh = (SCRIPTS / "deploy" / "build_pages_site.sh").read_text(encoding="utf-8")
    assert "cp -R data/latest/. _site/data/latest/" in sh
    assert "meteorisk-points-client.json" in sh


def test_publish_dataset_pubblica_client_e_rimuove_stantio(tmp_path, monkeypatch):
    import common
    import publish_dataset

    staging = tmp_path / "staging"
    latest = tmp_path / "latest"
    work = tmp_path / "work"
    for d in (staging, latest, work):
        d.mkdir(parents=True)

    monkeypatch.setattr(common, "DATA_STAGING", staging)
    monkeypatch.setattr(common, "DATA_LATEST", latest)
    monkeypatch.setattr(common, "DATA_WORK", work)
    monkeypatch.setattr(common, "load_run_state", lambda: {})
    monkeypatch.setattr(common, "save_run_state", lambda state: None)

    meta = {"schema_version": 4, "status": "live", "generated_at": "2026-12-30T00:00:00Z",
            "point_count": 1, "day0": "2026-12-30"}
    points = {"schema_version": 4, "status": "live", "generated_at": "2026-12-30T00:00:00Z",
              "day0": "2026-12-30", "models": ["best_match", "ecmwf_ifs"], "points": []}
    provs = {"schema_version": 4, "status": "live", "generated_at": "2026-12-30T00:00:00Z",
             "province_count": 0, "provinces": []}
    validation = {"valid": True, "outcome": "OK", "dataset": {"point_count": 1}}
    client = {"client_format": "mri-points-client/1", "generated_at": "2026-12-30T00:00:00Z"}

    def write_set(client_present):
        for name, payload in (("metadata.json", meta), ("meteorisk-points.json", points),
                              ("meteorisk-provinces.json", provs), ("validation.json", validation)):
            (staging / name).write_text(json.dumps(payload), encoding="utf-8")
        (work / "validation.json").write_text(json.dumps(validation), encoding="utf-8")
        cf = staging / "meteorisk-points-client.json"
        if client_present:
            cf.write_text(json.dumps(client), encoding="utf-8")
        elif cf.exists():
            cf.unlink()

    # 1) client in staging -> pubblicato in latest
    write_set(True)
    assert publish_dataset.main() == 0
    assert (latest / "meteorisk-points-client.json").read_text(encoding="utf-8") == json.dumps(client)
    assert (latest / "meteorisk-points.json").exists()

    # 2) client assente in staging, vecchio client in latest -> RIMOSSO
    old_client = latest / "meteorisk-points-client.json"
    assert old_client.exists()
    write_set(False)
    assert publish_dataset.main() == 0
    assert not old_client.exists()
    assert (latest / "meteorisk-points.json").exists()

    # 3) errore a meta' (file richiesto mancante): rollback ripristina anche il client
    (latest / "meteorisk-points-client.json").write_text(json.dumps(client), encoding="utf-8")
    write_set(False)
    (staging / "meteorisk-provinces.json").unlink()
    prev_points = (latest / "meteorisk-points.json").read_text(encoding="utf-8")
    assert publish_dataset.main() == 1
    assert (latest / "meteorisk-points-client.json").exists()  # ripristinato dal backup
    assert (latest / "meteorisk-points.json").read_text(encoding="utf-8") == prev_points
