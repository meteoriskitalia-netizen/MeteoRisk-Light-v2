#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit dei deliverable del disciplinare tecnico-scientifico e della coerenza documentale.

Verifica (sola lettura):
  - i 25 deliverable nominali richiesti dal disciplinare (§1-§11) in docs/;
  - i 9 JSON di audit aggiuntivi e i documenti di chiusura (§12-§14);
  - che docs/README.md elenchi tutti i deliverable;
  - la coerenza dei numeri chiave fra i JSON di stato/audit e i documenti;
  - che il report §14 usi solo gli stati ammessi e copra i 12 interventi;
  - che il documento §12 contenga gli 8 anelli della catena e i 6 passi
    dell'esempio «radar obsoleto».

Uso:
  python -m scripts.quality.disciplinare_audit --root .
  python -m scripts.quality.disciplinare_audit --root . --out docs/DISCIPLINARE_AUDIT.json
  python -m scripts.quality.disciplinare_audit --root . --check

Exit code: 0 se tutti i controlli passano; 1 se --check e almeno un controllo fallisce;
2 errore d'uso/scrittura.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from typing import Any

SCHEMA = "meteorisk.disciplinare_audit/1"
TOOL = "scripts/quality/disciplinare_audit.py"

# 25 deliverable nominali richiesti dal disciplinare (sezione -> file).
NOMINAL: dict[str, list[str]] = {
    "1": ["SCIENTIFIC_INDEX_AUDIT.md", "INDEX_FORMULAS.md", "INDEX_VALIDATION_REPORT.md"],
    "2": ["NOWCAST_VERIFICATION.md", "NOWCAST_ARCHIVE_SPEC.md", "NOWCAST_PERFORMANCE.json"],
    "3": ["SOI_CALIBRATION.md", "MESH_VALIDATION.md", "SOI_MESH_COMPARISON.md"],
    "4": ["DATA_QUALITY_ENGINE.md", "DATASET_AUDIT.md", "DATA_SOURCE_STATUS.json"],
    "5": ["DATA_RELIABILITY_ENGINE.md", "RELIABILITY_THRESHOLDS.md"],
    "6": ["RISK_ENGINE.md", "RISK_METHODOLOGY.md"],
    "7": ["MODEL_COMPARISON.md"],
    "8": ["TRACKING_ENGINE.md", "TRACKING_VALIDATION.md"],
    "9": ["UNCERTAINTY_FRAMEWORK.md", "UNCERTAINTY_VISUALIZATION.md"],
    "10": ["SNOW_PROFILE_ENGINE.md", "PRECIPITATION_PHASE_METHOD.md"],
    "11": ["MOBILE_UX_AUDIT.md", "RESPONSIVE_TESTS.md"],
}

# JSON di audit aggiuntivi prodotti dagli interventi.
EXTRA: dict[str, str] = {
    "DATA_RELIABILITY_STATUS.json": "meteorisk.data_reliability_status/1",
    "SOI_MESH_AUDIT.json": "meteorisk.soi_mesh_audit/1",
    "RISK_METHODOLOGY.json": "meteorisk.risk_methodology/1",
    "MODEL_COMPARISON.json": "meteorisk.model_comparison/1",
    "MODEL_COMPARISON_FM2_LIVE.json": None,  # snapshot live, nessuno schema proprio
    "TRACKING_AUDIT.json": "meteorisk.tracking_audit/1",
    "UNCERTAINTY_AUDIT.json": "meteorisk.uncertainty_audit/1",
    "SNOW_PROFILE_AUDIT.json": "meteorisk.snow_profile_audit/1",
    "MOBILE_UX_AUDIT.json": "meteorisk.mobile_ux_audit/1",
}

CLOSING = ["INTEGRAZIONE_INTERVENTI.md", "DISCIPLINARE_REPORT.md", "DISCIPLINARE_AUDIT.json"]

# 34 deliverable del Master «Scientific Validation & Quality Assurance»
# (sezioni §3-§14 + §21). I 24 preesistenti + i 10 prodotti il 2026-12-30.
SCIENTIFIC: dict[str, list[str]] = {
    "3": ["SCIENTIFIC_INDEX_AUDIT.md", "INDEX_FORMULAS.md", "INDEX_VALIDATION_REPORT.md"],
    "4": ["NOWCAST_VERIFICATION.md", "NOWCAST_ARCHIVE_SPEC.md", "NOWCAST_PERFORMANCE.json"],
    "5": ["SOI_CALIBRATION.md", "SOI_VALIDATION_REPORT.md", "SOI_VERSION_COMPARISON.md"],
    "6": ["MESH_VALIDATION.md", "MESH_DATA_QUALITY.md", "MESH_COMPARISON.json"],
    "7": ["DATA_QUALITY_ENGINE.md", "DATASET_AUDIT.md", "DATA_SOURCE_STATUS.json"],
    "8": ["DATA_RELIABILITY_ENGINE.md", "RELIABILITY_THRESHOLDS.md"],
    "9": ["RISK_ENGINE.md", "RISK_METHODOLOGY.md"],
    "10": ["MODEL_COMPARISON.md", "MODEL_DATA_COVERAGE.md"],
    "11": ["TRACKING_ENGINE.md", "TRACKING_VALIDATION.md"],
    "12": ["UNCERTAINTY_FRAMEWORK.md", "UNCERTAINTY_VISUALIZATION.md"],
    "13": ["SNOW_PROFILE_ENGINE.md", "PRECIPITATION_PHASE_METHOD.md"],
    "14": ["MOBILE_UX_AUDIT.md", "RESPONSIVE_TESTS.md"],
    "21": ["METEORISK_FINAL_AUDIT.md", "CHANGELOG.md", "REGRESSION_TEST_REPORT.md",
           "SCIENTIFIC_VALIDATION_STATUS.json", "FEATURE_PRESERVATION_REPORT.md"],
}

SCIENTIFIC_JSON_SCHEMAS = {
    "MESH_COMPARISON.json": "meteorisk.mesh_comparison/1",
    "SCIENTIFIC_VALIDATION_STATUS.json": "meteorisk.scientific_validation_status/1",
}

SCIENTIFIC_STATES = ["VALIDATO", "IMPLEMENTATO NON VALIDATO", "SPERIMENTALE", "NON DISPONIBILE"]

STATES = [
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
]

LEVELS = ["OTTIMA", "BUONA", "LIMITATA", "INSUFFICIENTE", "NON DISPONIBILE"]

CHAIN_LINKS = [
    "Anello 1 — Controllo qualità",
    "Anello 2 — Affidabilità del dato",
    "Anello 3 — Elaborazione meteorologica",
    "Anello 4 — Indici e algoritmi",
    "Anello 5 — Incertezza",
    "Anello 6 — Prodotti previsionali",
    "Anello 7 — Mappe di pericolo",
    "Anello 8 — Interfaccia",
]

RADAR_STEPS = [
    "Il controllo qualità identifica il ritardo",
    "L'indicatore di affidabilità segnala una limitazione",
    "Il nowcasting riceve l'informazione sulla qualità della sorgente",
    "Il tracking segnala la possibile perdita di affidabilità",
    "La mappa continua a funzionare, ma visualizza l'avvertenza",
    "L'utente non riceve una falsa impressione di precisione",
]


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _load_json(path: str) -> tuple[Any, str | None]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None
    except Exception as exc:  # noqa: BLE001 - errore riportato nel report
        return None, "%s: %s" % (type(exc).__name__, exc)


def _file_info(docs: str, name: str, section: str | None = None, readme: str = "") -> dict[str, Any]:
    path = os.path.join(docs, name)
    exists = os.path.isfile(path)
    info: dict[str, Any] = {
        "file": name,
        "path": "docs/" + name,
        "exists": exists,
        "bytes": None,
        "lines": None,
        "sha256": None,
        "readme_listed": name in readme,
        "first_line": None,
    }
    if section is not None:
        info["section"] = section
    if not exists:
        return info
    raw = open(path, "rb").read()
    info["bytes"] = len(raw)
    info["lines"] = raw.count(b"\n")
    info["sha256"] = _sha(raw)
    info["has_bom"] = raw.startswith(b"\xef\xbb\xbf")
    info["has_cr"] = b"\r" in raw
    try:
        info["first_line"] = raw.decode("utf-8", "replace").splitlines()[0][:160]
    except IndexError:
        info["first_line"] = ""
    if name.endswith(".json"):
        data, err = _load_json(path)
        info["json_valid"] = err is None
        info["json_error"] = err
        info["schema"] = data.get("schema") if isinstance(data, dict) else None
    return info


def audit(root: str) -> dict[str, Any]:
    docs = os.path.join(root, "docs")
    readme = ""
    readme_path = os.path.join(docs, "README.md")
    if os.path.isfile(readme_path):
        readme = open(readme_path, encoding="utf-8", errors="replace").read()

    nominal_files: list[dict[str, Any]] = []
    by_section: dict[str, Any] = {}
    missing_nominal: list[str] = []
    expected_total = 0
    for sec, files in NOMINAL.items():
        expected_total += len(files)
        present, missing = [], []
        for name in files:
            info = _file_info(docs, name, sec, readme)
            nominal_files.append(info)
            (present if info["exists"] else missing).append(name)
            if not info["exists"]:
                missing_nominal.append(name)
        by_section[sec] = {"expected": files, "present": present, "missing": missing}

    extra_files = [_file_info(docs, name, "extra", readme) for name in EXTRA]
    closing_files = [_file_info(docs, name, "closing", readme) for name in CLOSING]
    for info in closing_files:
        if info["file"] == "DISCIPLINARE_AUDIT.json":
            # auto-riferimento: niente hash/byte (cambierebbero a ogni scrittura del file)
            info["self_reference"] = True
            info["bytes"] = None
            info["lines"] = None
            info["sha256"] = None
            info["has_bom"] = False
            info["has_cr"] = False
    missing_extra = [f["file"] for f in extra_files if not f["exists"]]
    missing_closing = [f["file"] for f in closing_files if not f["exists"]]

    # --- deliverable del Master Scientific Validation (§3-§14 + §21) --------
    scientific_files: list[dict[str, Any]] = []
    scientific_missing: list[str] = []
    scientific_readme_missing: list[str] = []
    scientific_bad_fmt: list[str] = []
    scientific_bad_json: list[str] = []
    for sec, files in SCIENTIFIC.items():
        for name in files:
            info = _file_info(docs, name, sec, readme)
            scientific_files.append(info)
            if not info["exists"] or not info.get("bytes"):
                scientific_missing.append(name)
                continue
            if not info.get("readme_listed"):
                scientific_readme_missing.append(name)
            if info.get("has_cr") or info.get("has_bom"):
                scientific_bad_fmt.append(name)
            if name.endswith(".json") and info.get("json_valid") is not True:
                scientific_bad_json.append(name)

    checks: list[dict[str, Any]] = []

    def chk(cid: str, ok: bool, detail: str) -> None:
        checks.append({"id": cid, "ok": bool(ok), "detail": detail})

    # --- presenza e formato -------------------------------------------------
    chk("nominal_25_presenti", expected_total == 25 and not missing_nominal,
        "presenti %d/%d; mancanti=%s" % (expected_total - len(missing_nominal), expected_total, missing_nominal))
    bad_json = [f["file"] for f in nominal_files + extra_files if f.get("exists") and f["file"].endswith(".json") and f.get("json_valid") is False]
    chk("json_validi", not bad_json, "json non validi=%s" % bad_json)
    empty = [f["file"] for f in nominal_files + extra_files + closing_files
             if f["exists"] and not f.get("self_reference") and (f["bytes"] or 0) == 0]
    chk("file_non_vuoti", not empty, "file vuoti=%s" % empty)
    chk("extra_9_presenti", not missing_extra, "extra presenti %d/9; mancanti=%s" % (9 - len(missing_extra), missing_extra))
    chk("chiusura_presente", not missing_closing, "file di chiusura mancanti=%s" % missing_closing)
    crlf = [f["file"] for f in nominal_files + extra_files + closing_files
            if f["exists"] and not f.get("self_reference") and (f.get("has_cr") or f.get("has_bom"))]
    chk("eol_lf_senza_bom", not crlf, "file con CR o BOM=%s" % crlf)

    # --- README -------------------------------------------------------------
    not_in_readme = [f["file"] for f in nominal_files if f["exists"] and not f["readme_listed"]]
    not_in_readme += [f["file"] for f in extra_files if f["exists"] and not f["readme_listed"]]
    not_in_readme += [f["file"] for f in closing_files if f["exists"] and not f["readme_listed"]]
    chk("readme_elenca_deliverable", not not_in_readme, "non elencati in docs/README.md=%s" % not_in_readme)

    # --- coerenza JSON ------------------------------------------------------
    qc_path = os.path.join(docs, "DATA_SOURCE_STATUS.json")
    rel_path = os.path.join(docs, "DATA_RELIABILITY_STATUS.json")
    now_path = os.path.join(docs, "NOWCAST_PERFORMANCE.json")
    mob_path = os.path.join(docs, "MOBILE_UX_AUDIT.json")
    qc, _ = _load_json(qc_path) if os.path.isfile(qc_path) else (None, None)
    rel, _ = _load_json(rel_path) if os.path.isfile(rel_path) else (None, None)
    nowp, _ = _load_json(now_path) if os.path.isfile(now_path) else (None, None)
    mob, _ = _load_json(mob_path) if os.path.isfile(mob_path) else (None, None)

    qc_ok = False
    if isinstance(qc, dict):
        s = qc.get("summary") or {}
        by_s = s.get("by_status") or {}
        by_c = s.get("checks_by_status") or {}
        qc_ok = (
            qc.get("schema") == "meteorisk.data_quality_status/1"
            and s.get("sources_total") == 19
            and s.get("checks_total") == 265
            and sum(by_s.values()) == 19
            and sum(by_c.values()) == 265
            and set(by_s) == {"OK", "DEGRADED", "STALE", "INVALID", "MISSING", "REFERENCE", "NOT_COLLECTED"}
        )
    chk("qc_schema_conteggi", bool(qc_ok), "19 sorgenti, 265 check, somme 19/265, stati ammessi")

    rel_ok = False
    if isinstance(rel, dict):
        rs = rel.get("summary") or {}
        by_l = rs.get("by_level") or {}
        srcs = rel.get("sources") or []
        rel_ok = (
            rel.get("schema") == "meteorisk.data_reliability_status/1"
            and rs.get("sources_total") == 19
            and sum(by_l.values()) == 19
            and set(by_l) == set(LEVELS)
            and len(srcs) == 19
            and all(s.get("level") in LEVELS and s.get("reasons") for s in srcs)
        )
    chk("reliability_schema_livelli_motivi", bool(rel_ok), "19 sorgenti, 5 livelli, somme 19, reasons non vuoti")

    emb_ok = False
    if isinstance(qc, dict) and isinstance(rel, dict):
        emb = qc.get("reliability") or {}
        emb_ok = (
            emb.get("summary") == (rel.get("summary") or {})
            and set((emb.get("by_source") or {})) == {s.get("id") for s in (rel.get("sources") or [])}
        )
    chk("qc_reliability_incorporata_coerente", bool(emb_ok), "sezione reliability di DATA_SOURCE_STATUS == documento completo")

    pal_ok = False
    if isinstance(rel, dict):
        pal = rel.get("palette") or {}
        pal_ok = pal.get("green_used") is False and pal.get("risk_palette_distinct") is True
    chk("reliability_palette_separata", bool(pal_ok), "green_used=false, risk_palette_distinct=true")

    now_ok = False
    now_detail = "NOWCAST_PERFORMANCE.json assente o malformato"
    if isinstance(nowp, dict):
        ol = nowp.get("operational_ledger") or {}
        leads = ol.get("leads") or {}
        sample = (ol.get("sample") or {}).get("by_lead") or {}
        csi = (((leads.get("15") or {}).get("thresholds") or {}).get("0.5") or {}).get("csi")
        now_ok = (
            nowp.get("schema") == "meteorisk.nowcast_performance/1"
            and (ol.get("period") or {}).get("days") == 37
            and (ol.get("sample") or {}).get("files") == 37
            and (ol.get("sample") or {}).get("records") == 5390
            and sample.get("15", {}).get("verified_cases") == 4724
            and sample.get("30", {}).get("verified_cases") == 4690
            and sample.get("60", {}).get("verified_cases") == 4693
            and csi == 0.6536
            and (nowp.get("lead_45") or {}).get("status") == "VALIDAZIONE NON DISPONIBILE"
            and (nowp.get("mae_rmse") or {}).get("status") == "VALIDAZIONE NON DISPONIBILE"
        )
        now_detail = "37 giorni/file, 5.390 record, casi 4724/4690/4693, CSI 0,6536, +45 e MAE/RMSE non disponibili"
    chk("nowcast_performance_coerenza", bool(now_ok), now_detail)

    mob_ok = False
    mob_detail = "MOBILE_UX_AUDIT.json assente o malformato"
    if isinstance(mob, dict):
        sbp = mob.get("summary_by_page") or {}
        pro = (sbp.get("pro") or {}).get("scenarios_measured")
        simple = (sbp.get("simple") or {}).get("scenarios_measured")
        mare = (sbp.get("mare") or {}).get("scenarios_measured")
        ov = len((sbp.get("mare") or {}).get("scenarios_with_overflow") or [])
        mob_ok = (mob.get("schema") == "meteorisk.mobile_ux_audit/1" and pro == 91 and simple == 64
                  and mare == 32 and pro + simple + mare == 187 and ov == 5)
        mob_detail = "91+64+32=187 misure; overflow Mare 5/32"
    chk("mobile_ux_coerenza", bool(mob_ok), mob_detail)

    extra_schema_bad = []
    for name, expected in EXTRA.items():
        if not expected:
            continue
        p = os.path.join(docs, name)
        if not os.path.isfile(p):
            extra_schema_bad.append(name + ":assente")
            continue
        data, err = _load_json(p)
        if err or not isinstance(data, dict) or data.get("schema") != expected:
            extra_schema_bad.append(name)
    chk("extra_schema_atteso", not extra_schema_bad, "schema mancante/errato=%s" % extra_schema_bad)

    # --- documenti §12 e §14 ------------------------------------------------
    integ_path = os.path.join(docs, "INTEGRAZIONE_INTERVENTI.md")
    report_path = os.path.join(docs, "DISCIPLINARE_REPORT.md")
    integ = open(integ_path, encoding="utf-8").read() if os.path.isfile(integ_path) else ""
    report = open(report_path, encoding="utf-8").read() if os.path.isfile(report_path) else ""

    chain_missing = [c for c in CHAIN_LINKS if c not in integ]
    chk("integrazione_8_anelli", not chain_missing, "anelli mancanti nel documento §12=%s" % chain_missing)
    steps_missing = [s for s in RADAR_STEPS if s not in integ]
    chk("integrazione_6_passi_radar", not steps_missing, "passi mancanti nell'esempio radar=%s" % steps_missing)
    proposals_missing = [g for g in ["G%d" % i for i in range(1, 11)] if g not in integ]
    chk("integrazione_proposte_G1_G10", not proposals_missing, "proposte mancanti=%s" % proposals_missing)

    rows = []
    for m in re.finditer(r"^\|\s*(\d+)\s*\|\s*§([^|]+)\|.*\|\s*\*\*([A-Z ]+)\*\*\s*\|", report, re.M):
        rows.append((int(m.group(1)), m.group(3).strip()))
    state_set = {st for _, st in rows}
    row_nums = sorted(n for n, _ in rows)
    chk("report_12_interventi_stati", row_nums == list(range(1, 13)) and state_set <= set(STATES),
        "righe trovate=%s; stati usati=%s" % (row_nums, sorted(state_set)))
    sections = ["## %d." % i for i in range(1, 10)]
    missing_sec = [s for s in sections if s not in report]
    chk("report_sezioni_1_9", not missing_sec, "sezioni mancanti=%s" % missing_sec)
    per_int = ["### 2.%d Intervento %d" % (i, i) for i in range(1, 13)]
    missing_int = [s for s in per_int if s not in report]
    chk("report_schede_12_interventi", not missing_int, "schede mancanti=%s" % missing_int)
    all25_names = [f["file"] for f in nominal_files]
    missing_names_report = [n for n in all25_names if n not in report]
    chk("report_cita_25_deliverable", not missing_names_report, "deliverable non citati nel report=%s" % missing_names_report)

    # --- Master Scientific Validation: 34 deliverable -----------------------
    expected_scientific = sum(len(v) for v in SCIENTIFIC.values())
    sci_names = [f["file"] for f in scientific_files]
    chk("scientific_34_presenti",
        expected_scientific == 34 and len(set(sci_names)) == 34 and not scientific_missing,
        "presenti %d/%d; mancanti=%s" % (expected_scientific - len(scientific_missing),
                                         expected_scientific, scientific_missing))
    chk("scientific_readme_elenca", not scientific_readme_missing,
        "non elencati in docs/README.md=%s" % scientific_readme_missing)
    chk("scientific_eol_lf_senza_bom", not scientific_bad_fmt,
        "file con CR o BOM=%s" % scientific_bad_fmt)
    chk("scientific_json_validi", not scientific_bad_json,
        "json non validi=%s" % scientific_bad_json)
    sci_schema_bad = []
    for name, want_schema in SCIENTIFIC_JSON_SCHEMAS.items():
        p = os.path.join(docs, name)
        data, err = _load_json(p) if os.path.isfile(p) else (None, "assente")
        if err or not isinstance(data, dict) or data.get("schema") != want_schema:
            sci_schema_bad.append(name)
    chk("scientific_json_schema", not sci_schema_bad,
        "schema mancante/errato=%s" % sci_schema_bad)
    svs_states_bad: list[str] = []
    svs_areas = 0
    svs_path = os.path.join(docs, "SCIENTIFIC_VALIDATION_STATUS.json")
    if os.path.isfile(svs_path):
        svs, _ = _load_json(svs_path)
        if isinstance(svs, dict):
            areas = svs.get("areas") or []
            svs_areas = len(areas) if isinstance(areas, list) else 0
            for a in areas if isinstance(areas, list) else []:
                if not isinstance(a, dict) or a.get("state") not in SCIENTIFIC_STATES or not a.get("evidence"):
                    svs_states_bad.append(str(a.get("id") if isinstance(a, dict) else a))
        else:
            svs_states_bad.append("documento non oggetto")
    else:
        svs_states_bad.append("assente")
    chk("scientific_validation_status", not svs_states_bad and svs_areas > 0,
        "aree=%d; stati/evidenze non ammessi=%s" % (svs_areas, svs_states_bad))

    failed = [c["id"] for c in checks if not c["ok"]]
    return {
        "schema": SCHEMA,
        "tool": TOOL,
        "scope": "disciplinare tecnico-scientifico degli interventi prioritari (§1-§16) + Master Scientific Validation & QA (§3-§14, §21)",
        "nominal_deliverables": {
            "expected_total": expected_total,
            "present_total": expected_total - len(missing_nominal),
            "missing": missing_nominal,
            "by_section": by_section,
            "files": nominal_files,
        },
        "extra_deliverables": extra_files,
        "closing_deliverables": closing_files,
        "scientific_deliverables": {
            "expected_total": expected_scientific,
            "present_total": expected_scientific - len(scientific_missing),
            "missing": scientific_missing,
            "by_section": SCIENTIFIC,
            "files": scientific_files,
            "allowed_states": SCIENTIFIC_STATES,
        },
        "readme": {"listed_missing": not_in_readme},
        "coherence": {"checks": checks},
        "documents": {
            "integrazione": {"present": bool(integ), "chain_links_missing": chain_missing,
                             "radar_steps_missing": steps_missing, "proposals_missing": proposals_missing},
            "report": {"present": bool(report), "sections_missing": missing_sec,
                       "intervention_rows": [{"n": n, "state": st} for n, st in rows],
                       "allowed_states": STATES},
        },
        "summary": {
            "ok": not failed,
            "checks_total": len(checks),
            "checks_passed": len(checks) - len(failed),
            "checks_failed": len(failed),
            "failed": failed,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Audit deliverable e coerenza del disciplinare")
    ap.add_argument("--root", default=".", help="radice del repo")
    ap.add_argument("--out", default=None, help="file JSON di output (es. docs/DISCIPLINARE_AUDIT.json)")
    ap.add_argument("--check", action="store_true", help="exit 1 se almeno un controllo fallisce")
    args = ap.parse_args(argv)
    try:
        res = audit(args.root)
    except Exception as exc:  # noqa: BLE001
        print("[ERRORE] audit fallito: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    if args.out:
        out_path = args.out if os.path.isabs(args.out) else os.path.join(args.root, args.out)
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False)
            fh.write("\n")
    s = res["summary"]
    print("disciplinare_audit: %d/%d check OK; nominali %d/%d; mancanti=%s; failed=%s" % (
        s["checks_passed"], s["checks_total"],
        res["nominal_deliverables"]["present_total"], res["nominal_deliverables"]["expected_total"],
        res["nominal_deliverables"]["missing"], s["failed"]))
    if args.check and not s["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
