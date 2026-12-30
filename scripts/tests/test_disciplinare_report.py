# -*- coding: utf-8 -*-
"""Test dell'audit dei deliverable del disciplinare (§12-§16).

Verifica:
  - 25 deliverable nominali presenti, univoci, non vuoti, JSON validi;
  - 9 JSON di audit extra e 3 file di chiusura presenti;
  - docs/README.md elenca tutti i deliverable;
  - coerenza dei numeri chiave QC/affidabilità/nowcast/mobile;
  - documento §12 con 8 anelli, 6 passi radar e proposte G1-G10;
  - report §14 con 12 righe di stato negli stati ammessi e sezioni 1-9;
  - il rilevatore di mancanze funziona (test negativo su copia docs/).
"""
from __future__ import annotations

import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.quality import disciplinare_audit as da  # noqa: E402


def test_elenco_nominale_e_25_univoco():
    files = [f for sec in da.NOMINAL.values() for f in sec]
    assert len(files) == 25
    assert len(set(files)) == 25
    assert sorted(da.NOMINAL, key=int) == [str(i) for i in range(1, 12)]
    assert len(da.EXTRA) == 9
    assert len(da.CLOSING) == 3


def test_audit_repo_reale_tutto_ok():
    res = da.audit(ROOT)
    s = res["summary"]
    assert s["ok"] is True, s["failed"]
    assert s["checks_failed"] == 0
    assert res["schema"] == "meteorisk.disciplinare_audit/1"
    nd = res["nominal_deliverables"]
    assert nd["expected_total"] == 25 and nd["present_total"] == 25
    assert nd["missing"] == []
    for f in nd["files"]:
        assert f["exists"] is True, f["file"]
        assert f["bytes"] > 0, f["file"]
        assert f["readme_listed"] is True, f["file"]
        assert f["has_bom"] is False and f["has_cr"] is False, f["file"]
        if f["file"].endswith(".json"):
            assert f["json_valid"] is True, f["file"]
    assert res["readme"]["listed_missing"] == []
    missing_extra = [f["file"] for f in res["extra_deliverables"] if not f["exists"]]
    missing_closing = [f["file"] for f in res["closing_deliverables"] if not f["exists"]]
    assert missing_extra == [] and missing_closing == []


def test_coerenza_numeri_chiave():
    res = da.audit(ROOT)
    by_id = {c["id"]: c for c in res["coherence"]["checks"]}
    for cid in ("qc_schema_conteggi", "reliability_schema_livelli_motivi",
                "qc_reliability_incorporata_coerente", "reliability_palette_separata",
                "nowcast_performance_coerenza", "mobile_ux_coerenza",
                "extra_schema_atteso", "eol_lf_senza_bom"):
        assert by_id[cid]["ok"] is True, (cid, by_id[cid]["detail"])


def test_documento_integrazione_contenuti():
    res = da.audit(ROOT)
    doc = res["documents"]["integrazione"]
    assert doc["present"] is True
    assert doc["chain_links_missing"] == []
    assert doc["radar_steps_missing"] == []
    assert doc["proposals_missing"] == []
    txt = open(os.path.join(ROOT, "docs", "INTEGRAZIONE_INTERVENTI.md"), encoding="utf-8").read()
    for token in ("DATA_RELIABILITY", "404", "#stale-banner", "#stale-badge", "#stale-chip",
                  "BANNER_THRESHOLDS_MIN", "low_reliability_over_min", "20,8%", "96,4%",
                  "PARZIALMENTE IMPLEMENTATO"):
        assert token in txt, token
    # nessuna modifica dichiarata a HTML/VERSION/sw.js in questo intervento
    assert "Nessuna di queste proposte è applicata" in txt


def test_report_conclusivo_tracciabile():
    res = da.audit(ROOT)
    rep = res["documents"]["report"]
    assert rep["present"] is True
    assert rep["sections_missing"] == []
    rows = rep["intervention_rows"]
    assert [r["n"] for r in rows] == list(range(1, 13))
    assert all(r["state"] in da.STATES for r in rows)
    assert {r["state"] for r in rows} <= set(da.STATES)
    by_n = {r["n"]: r["state"] for r in rows}
    assert by_n[1] == "COMPLETATO E VERIFICATO"
    assert by_n[2] == "PARZIALMENTE IMPLEMENTATO"
    assert by_n[12] == "PARZIALMENTE IMPLEMENTATO"
    txt = open(os.path.join(ROOT, "docs", "DISCIPLINARE_REPORT.md"), encoding="utf-8").read()
    for token in ("25/25", "187", "265", "19", "COMPLETATO E VERIFICATO",
                  "IMPLEMENTATO MA NON VALIDATO", "PARZIALMENTE IMPLEMENTATO",
                  "BLOCCATO DA DATI MANCANTI", "NON IMPLEMENTATO"):
        assert token in txt, token


def test_rileva_deliverable_mancante(tmp_path):
    dst = tmp_path / "docs"
    shutil.copytree(os.path.join(ROOT, "docs"), dst)
    os.remove(dst / "INDEX_FORMULAS.md")
    res = da.audit(str(tmp_path))
    assert res["summary"]["ok"] is False
    assert "INDEX_FORMULAS.md" in res["nominal_deliverables"]["missing"]
    assert res["nominal_deliverables"]["present_total"] == 24
    assert "nominal_25_presenti" in res["summary"]["failed"]


def test_rileva_json_corrotto_e_readme_incompleto(tmp_path):
    dst = tmp_path / "docs"
    shutil.copytree(os.path.join(ROOT, "docs"), dst)
    with open(dst / "NOWCAST_PERFORMANCE.json", "w", encoding="utf-8") as fh:
        fh.write("{ non json")
    readme = (dst / "README.md").read_text(encoding="utf-8").replace("MOBILE_UX_AUDIT.md", "MOBILE_UX_AUDIT_OLD.md")
    (dst / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    res = da.audit(str(tmp_path))
    assert res["summary"]["ok"] is False
    assert "json_validi" in res["summary"]["failed"]
    assert "nowcast_performance_coerenza" in res["summary"]["failed"]
    assert "readme_elenca_deliverable" in res["summary"]["failed"]
    assert "MOBILE_UX_AUDIT.md" in res["readme"]["listed_missing"]


def test_rileva_stato_non_ammesso(tmp_path):
    dst = tmp_path / "docs"
    shutil.copytree(os.path.join(ROOT, "docs"), dst)
    p = dst / "DISCIPLINARE_REPORT.md"
    txt = p.read_text(encoding="utf-8").replace("**COMPLETATO E VERIFICATO**", "**COMPLETATO**", 1)
    p.write_text(txt, encoding="utf-8", newline="\n")
    res = da.audit(str(tmp_path))
    assert res["summary"]["ok"] is False
    assert "report_12_interventi_stati" in res["summary"]["failed"]


def test_scientific_34_deliverable():
    files = [f for sec in da.SCIENTIFIC.values() for f in sec]
    assert len(files) == 34
    assert len(set(files)) == 34
    assert sorted(da.SCIENTIFIC, key=int) == [str(i) for i in range(3, 15)] + ["21"]
    assert set(da.SCIENTIFIC_JSON_SCHEMAS) == {"MESH_COMPARISON.json", "SCIENTIFIC_VALIDATION_STATUS.json"}
    assert da.SCIENTIFIC_STATES == ["VALIDATO", "IMPLEMENTATO NON VALIDATO", "SPERIMENTALE", "NON DISPONIBILE"]
    res = da.audit(ROOT)
    sd = res["scientific_deliverables"]
    assert sd["expected_total"] == 34 and sd["present_total"] == 34
    assert sd["missing"] == []
    for f in sd["files"]:
        assert f["exists"] is True and f["bytes"] > 0, f["file"]
        assert f["readme_listed"] is True, f["file"]
        assert f["has_bom"] is False and f["has_cr"] is False, f["file"]
    by_id = {c["id"]: c for c in res["coherence"]["checks"]}
    for cid in ("scientific_34_presenti", "scientific_readme_elenca",
                "scientific_eol_lf_senza_bom", "scientific_json_validi",
                "scientific_json_schema", "scientific_validation_status"):
        assert by_id[cid]["ok"] is True, (cid, by_id[cid]["detail"])
    svs = json.loads(open(os.path.join(ROOT, "docs", "SCIENTIFIC_VALIDATION_STATUS.json"), encoding="utf-8").read())
    assert svs["schema"] == "meteorisk.scientific_validation_status/1"
    assert len(svs["areas"]) >= 20
    assert all(a["state"] in da.SCIENTIFIC_STATES for a in svs["areas"])
    mesh = json.loads(open(os.path.join(ROOT, "docs", "MESH_COMPARISON.json"), encoding="utf-8").read())
    assert mesh["schema"] == "meteorisk.mesh_comparison/1"
    assert mesh["italy_validation"]["status_17"] == "SPERIMENTALE"


def test_scientific_rileva_mancante(tmp_path):
    dst = tmp_path / "docs"
    shutil.copytree(os.path.join(ROOT, "docs"), dst)
    os.remove(dst / "SOI_VALIDATION_REPORT.md")
    res = da.audit(str(tmp_path))
    assert res["summary"]["ok"] is False
    assert "SOI_VALIDATION_REPORT.md" in res["scientific_deliverables"]["missing"]
    assert res["scientific_deliverables"]["present_total"] == 33
    assert "scientific_34_presenti" in res["summary"]["failed"]


def test_cli_check_e_out(tmp_path):
    out = tmp_path / "audit.json"
    rc = da.main(["--root", ROOT, "--out", str(out), "--check"])
    assert rc == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["ok"] is True
    assert out.read_bytes().count(b"\r") == 0
