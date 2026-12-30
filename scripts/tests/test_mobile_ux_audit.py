#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test dell'audit mobile / responsive (Intervento 11, sez. 11).

Copre, senza browser e senza rete:
- schema e metadati di docs/MOBILE_UX_AUDIT.json (meteorisk.mobile_ux_audit/1);
- completezza della matrice: 3 pagine x 8 viewport x scenari previsti;
- coerenza summary_by_page <-> matrix (max overflow, touch, font, contrasto);
- finding misurati chiave (overflow Mare 360/390, Pro/Simple 0, touch, help,
  intro, stale, focus, a11y statica);
- documenti MOBILE_UX_AUDIT.md e RESPONSIVE_TESTS.md: sezioni richieste da
  sez. 11 (11.1..11.7, Risultato richiesto), tabelle allineate al JSON;
- harness riproducibile (scripts/quality/mobile_audit*.py|js): sintassi;
- versione app NON modificata da questo intervento (1.3.2.40 BUILD 303).
"""
from __future__ import annotations

import hashlib
import json
import py_compile
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
DOCS = ROOT / "docs"
AUDIT_JSON = DOCS / "MOBILE_UX_AUDIT.json"
MD_AUDIT = DOCS / "MOBILE_UX_AUDIT.md"
MD_TESTS = DOCS / "RESPONSIVE_TESTS.md"
HARNESS = ROOT / "scripts" / "quality" / "mobile_audit.py"
HARNESS_JS = ROOT / "scripts" / "quality" / "mobile_audit_collect.js"
SUMMARY = ROOT / "scripts" / "quality" / "mobile_audit_summary.py"

VIEWPORTS = ["360x640", "360x800", "390x844", "430x932", "768x1024", "1024x768", "1366x768", "1440x950"]
SCENARIOS = {
    "pro": ["home", "help", "prod_forecast-maps", "prod_radar-player", "prod_nowcast", "prod_forecast",
            "prod_live", "prod_sources", "prod_teleconn", "prod_indici", "intro", "stale"],
    "simple": ["home", "card", "card_hour", "layer_live", "layer_radar", "layer_hydro", "layer_stations", "search"],
    "mare": ["tab_mareggiate", "mareggiate_method_open", "tab_coste", "tab_mappa"],
}
BASE_SCEN = {"pro": "home", "simple": "home", "mare": "tab_mareggiate"}

ALLOWED_STATES = {
    "COMPLETATO E VERIFICATO",
    "IMPLEMENTATO MA NON VALIDATO",
    "PARZIALMENTE IMPLEMENTATO",
    "BLOCCATO DA DATI MANCANTI",
    "NON IMPLEMENTATO",
}


@pytest.fixture(scope="module")
def audit():
    return json.loads(AUDIT_JSON.read_text(encoding="utf-8"))


def _row(audit, page, vp, scn):
    for r in audit["matrix"]:
        if r["page"] == page and r["viewport"] == vp and r["scenario"] == scn:
            return r
    raise AssertionError("riga mancante: %s %s %s" % (page, vp, scn))


def _base_row_str(r):
    """Riga canonica della tabella base in RESPONSIVE_TESTS.md."""
    mp = "-"
    if r.get("map_rect"):
        mp = "%d×%d a y=%d · visibili %d px · controlli %s%%" % (
            r["map_rect"][2], r["map_rect"][3], r["map_rect"][1], r["map_visible_h"], r["map_covered_pct"])
    return "| %s | %d | %d | %d | %d | %d | %d | %d/%d | %s |" % (
        r["viewport"], r["overflow_x"], r["overflow_unclipped"], r["touch_lt44"], r["touch_lt32"],
        r["font_lt11"], r["font_lt10"], r["contrast_fail"], r["contrast_eval"], mp)


def _scn_row_str(r):
    return "| %s | %d | %d (%d) | %d (%d) | %d/%d |" % (
        r["scenario"], r["overflow_x"], r["touch_lt44"], r["touch_lt32"], r["font_lt11"], r["font_lt10"],
        r["contrast_fail"], r["contrast_eval"])


def test_schema_and_meta(audit):
    assert audit["schema"] == "meteorisk.mobile_ux_audit/1"
    g = audit["generated_from"]
    assert g["app_version"] == "1.3.2.27" and g["app_build"] == 290
    assert g["app_file"] == "mri-light-1.3.2.27.html"
    assert re.fullmatch(r"[0-9a-f]{40}", g["main_sha"])
    assert g["viewports"] == VIEWPORTS
    assert g["pages"] == {"pro": "/", "simple": "/simple/", "mare": "/mare/"}
    assert "rete esterna bloccata" in g["method"] and "details" in g["method"].lower()
    for page in ("pro", "simple", "mare"):
        assert re.fullmatch(r"[0-9a-f]{64}", audit["raw_evidence_sha256"][page])
        assert g["proxy_misses"][page] >= 0


def test_matrix_completeness(audit):
    seen = {}
    for r in audit["matrix"]:
        assert "error" not in r, r
        seen.setdefault(r["page"], {}).setdefault(r["viewport"], []).append(r["scenario"])
        assert isinstance(r["overflow_x"], int) and r["overflow_x"] >= 0
        assert r["pageerrors"] == 0, r
        assert r["local_4xx"] == 0, r
        assert r["local_failed"] == 0, r
    for page in ("pro", "simple", "mare"):
        assert sorted(seen[page].keys()) == sorted(VIEWPORTS), page
        for vp in VIEWPORTS:
            got = seen[page][vp]
            expected = list(SCENARIOS[page])
            if page == "pro" and vp not in ("360x640", "390x844", "1440x950"):
                expected.remove("stale")
            assert sorted(got) == sorted(expected), (page, vp, got)
    # 11 scenari Pro x 8 + 3 stale + 8 Simple x 8 + 4 Mare x 8 = 187
    assert len(audit["matrix"]) == 11 * 8 + 3 + 8 * 8 + 4 * 8 == 187


def test_summary_consistency(audit):
    for page in ("pro", "simple", "mare"):
        rows = [r for r in audit["matrix"] if r["page"] == page]
        s = audit["summary_by_page"][page]
        assert s["scenarios_measured"] == len(rows)
        assert s["max_overflow_x"] == max(r["overflow_x"] for r in rows)
        assert s["max_touch_lt44"] == max(r["touch_lt44"] for r in rows)
        assert s["max_touch_lt32"] == max(r["touch_lt32"] for r in rows)
        assert s["max_font_lt11"] == max(r["font_lt11"] for r in rows)
        assert s["max_contrast_fail"] == max(r["contrast_fail"] for r in rows)
        assert s["pageerrors_total"] == 0
        over = [(r["viewport"], r["scenario"], r["overflow_x"]) for r in rows if r["overflow_x"] > 0]
        assert sorted((o["viewport"], o["scenario"], o["overflow_x"]) for o in s["scenarios_with_overflow"]) == sorted(over)


def test_overflow_findings(audit):
    # Pro e Simple: zero overflow orizzontale in tutti gli scenari e viewport.
    assert audit["summary_by_page"]["pro"]["max_overflow_x"] == 0
    assert audit["summary_by_page"]["simple"]["max_overflow_x"] == 0
    # Mare: unico caso con overflow di pagina reale (tabelle dentro details/tab).
    mare_over = {(o["viewport"], o["scenario"]): o["overflow_x"]
                 for o in audit["summary_by_page"]["mare"]["scenarios_with_overflow"]}
    assert mare_over == {
        ("360x640", "mareggiate_method_open"): 35,
        ("360x800", "mareggiate_method_open"): 35,
        ("390x844", "mareggiate_method_open"): 5,
        ("360x640", "tab_coste"): 19,
        ("360x800", "tab_coste"): 19,
    }
    assert _row(audit, "mare", "360x640", "tab_mareggiate")["overflow_x"] == 0
    assert _row(audit, "mare", "430x932", "mareggiate_method_open")["overflow_x"] == 0


def test_mobile_measurements(audit):
    # Pro home 390x844: touch target, font, contrasto misurati.
    r = _row(audit, "pro", "390x844", "home")
    assert r["touch_total"] == 31 and r["touch_lt44"] == 25 and r["touch_lt32"] == 13
    assert r["font_lt11"] == 145 and r["font_lt10"] == 4
    assert r["contrast_fail"] == 22 and r["contrast_eval"] == 228
    assert r["map_covered_pct"] > 0 and r["map_visible_h"] > 0
    assert r["overflow_x"] == 0 and r["pageerrors"] == 0
    # Mare mareggiate 360: 322 dt a 10 px, contrasto 323/1035; 55 target <44 (tutti <32).
    r = _row(audit, "mare", "360x640", "tab_mareggiate")
    assert r["touch_total"] == 78 and r["touch_lt44"] == 55 and r["touch_lt32"] == 55
    assert r["font_lt11"] == 322 and r["font_lt10"] == 0 and r["contrast_fail"] == 323
    # Simple: 8 target <44 su home (tutti <32), 0 overflow, 39 font <11, 20 contrast fail.
    r = _row(audit, "simple", "390x844", "home")
    assert r["overflow_x"] == 0 and r["touch_total"] == 16 and r["touch_lt44"] == 8 and r["touch_lt32"] == 8
    assert r["font_lt11"] == 39 and r["contrast_fail"] == 20
    # Perf: meteorisk-points.json domina il boot Pro (11595 KB su 12024 KB).
    perf = audit["landmarks_home"]["pro"]["390x844"]["perf"]
    assert perf["topResources"][0]["path"] == "/data/latest/meteorisk-points.json"
    assert perf["topResources"][0]["kb"] == 11595 and perf["transferKB"] == 12024
    # Mappa spostata dai pannelli in flusso a 390x844.
    assert _row(audit, "pro", "390x844", "prod_live")["map_rect"][1] == 738
    assert _row(audit, "pro", "390x844", "prod_radar-player")["map_rect"][1] == 697


def test_help_intro_stale(audit):
    for vp in ("360x640", "390x844", "430x932", "768x1024", "1024x768", "1366x768", "1440x950"):
        h = audit["help_modal"][vp]
        assert h["help"]["hidden"] is False
        assert h["help"]["modal"]["w"] == int(vp.split("x")[0])
        assert h["help"]["card"]["w"] <= h["help"]["modal"]["w"]
        assert h["help"]["body"]["scrollable"] is True
        assert h["help"]["close"]["w"] == 34 and h["help"]["close"]["h"] == 34
        assert h["esc_closes"] is True and h["close_btn_closes"] is True
        assert h["help"]["role"] == "dialog" and h["help"]["ariaModal"] == "true"
    for vp, it in audit["intro_banner"].items():
        w, hh = int(vp.split("x")[0]), int(vp.split("x")[1])
        assert it["hidden"] is False
        assert it["rect"][0] >= 0 and it["rect"][0] + it["rect"][2] <= w
        assert it["rect"][1] >= 0 and it["rect"][1] + it["rect"][3] <= hh
        assert all(b["w"] <= w and b["h"] >= 36 for b in it["buttons"])
    assert set(audit["stale"].keys()) == {"360x640", "390x844", "1440x950"}
    for vp, st in audit["stale"].items():
        assert st["banner"]["hidden"] is False and st["banner"]["level"] in ("red", "amber")
        assert st["banner"]["rect"][0] >= 0
        assert st["badge"]["display"] != "none"


def test_a11y_and_focus(audit):
    pro = audit["a11y"]["pro"]
    simple = audit["a11y"]["simple"]
    mare = audit["a11y"]["mare"]
    for a in (pro, simple, mare):
        assert a["unnamedCount"] == 0
        assert a["lang"] == "it"
        assert a["headings"].get("h1") == 1
    assert pro["landmarks"] == {} and pro["skipLink"] is False
    assert simple["landmarks"].get("header") == 1 and simple["landmarks"].get("footer") == 1
    assert mare["landmarks"].get("nav") == 1 and mare["landmarks"].get("main") == 1 and mare["skipLink"] is True
    # Focus da tastiera: Pro ha controlli senza outline visibile; Mare tutti con outline.
    pro_focus = audit["focus"]["pro"]["390x844"]
    assert len(pro_focus) == 14
    missing = [x["sel"] for x in pro_focus if not x["indicator"]]
    assert "select#app-mode-select" in missing
    assert all(x["visible"] for x in pro_focus if x["sel"] != "input#switch-riskbadges")
    mare_focus = audit["focus"]["mare"]["390x844"]
    assert len(mare_focus) == 14 and all(x["indicator"] for x in mare_focus)
    simple_focus = audit["focus"]["simple"]["390x844"]
    assert len(simple_focus) == 14 and all(x["indicator"] for x in simple_focus)


def test_docs_required_sections():
    a = MD_AUDIT.read_text(encoding="utf-8")
    t = MD_TESTS.read_text(encoding="utf-8")
    for token in ("11.1", "11.2", "11.3", "11.4", "11.5", "11.6", "11.7",
                  "MOBILE_UX_AUDIT.md", "RESPONSIVE_TESTS.md",
                  "COMPLETATO E VERIFICATO", "PARZIALMENTE IMPLEMENTATO", "NON IMPLEMENTATO"):
        assert token in a, token
    for token in ("Mappa dei rischi", "Radar Player", "Nowcast pioggia", "Pannello LIVE",
                  "Piano", "priorità", "Proposta"):  # sezione navigazione dedicata / proposta
        assert token.lower() in a.lower(), token
    for vp in VIEWPORTS:
        assert vp in t, vp
    for token in ("/simple/", "/mare/", "mri-light-1.3.2.27.html",
                  "python scripts/quality/mobile_audit.py", "mobile_audit_summary.py",
                  "mobile_audit_collect.js", "work_next_11_mobile"):
        assert token in t, token


def test_docs_tables_match_json(audit):
    t = MD_TESTS.read_text(encoding="utf-8")
    for page in ("pro", "simple", "mare"):
        for vp in VIEWPORTS:
            r = _row(audit, page, vp, BASE_SCEN[page])
            assert _base_row_str(r) in t, (page, vp, _base_row_str(r))
        for r in [x for x in audit["matrix"] if x["page"] == page and x["viewport"] == "390x844"]:
            assert _scn_row_str(r) in t, (page, r["scenario"], _scn_row_str(r))
    # numeri chiave citati nel documento di audit (coerenti col JSON)
    a = MD_AUDIT.read_text(encoding="utf-8")
    pro390 = _row(audit, "pro", "390x844", "home")
    for s in ("35 px", "19 px", "55/78", "25/31", "145", "2,36", "3,58", "11595 KB", "12024 KB",
              str(pro390["contrast_fail"]) + "/" + str(pro390["contrast_eval"])):
        assert s in a, s
    assert "88 misure" not in a and "184 misure" not in a and "184 righe" not in t


def test_docs_readme_lists_files():
    readme = (DOCS / "README.md").read_text(encoding="utf-8")
    for f in ("MOBILE_UX_AUDIT.md", "RESPONSIVE_TESTS.md", "MOBILE_UX_AUDIT.json"):
        assert f in readme, f


def test_harness_syntax():
    py_compile.compile(str(HARNESS), doraise=True)
    py_compile.compile(str(SUMMARY), doraise=True)
    py_compile.compile(str(Path(__file__)), doraise=True)
    js = HARNESS_JS.read_text(encoding="utf-8")
    assert js.lstrip().startswith("() => {")
    for token in ("touch", "contrast", "map: mapMeta", "overflowX", "a11y", "topResources"):
        assert token in js, token
    node = shutil.which("node")
    if node:
        res = subprocess.run([node, "--check", str(HARNESS_JS)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr
    src = HARNESS.read_text(encoding="utf-8")
    for token in ("--root", "--out", "--vp", "is_mobile", "fresh_mode", "data/radar/latest.json"):
        assert token in src, token


def test_app_version_unchanged():
    # 1.3.2.40: il vincolo "versione invariata" dell'audit 1.3.2.39 e' superato
    # dalla release 1.3.2.40 (BUILD 303); si verifica la release attiva coerente.
    version = (ROOT / "VERSION").read_text(encoding="utf-8", errors="replace").splitlines()
    assert version[0] == "VERSION=1.3.2.40"
    assert "BUILD=303" in version[:5]
    assert "APP_FILE=mri-light-1.3.2.40.html" in version[:5]
    assert (ROOT / "mri-light-1.3.2.40.html").is_file()
    sw = (ROOT / "sw.js").read_text(encoding="utf-8")
    assert "CACHE_NAME = 'mri-1.3.2.40'" in sw
    assert not (ROOT / "mri-light-1.3.2.39.html").exists()


def test_report_states_allowed():
    rep = ROOT.parent / "REPORT.md"
    if not rep.is_file():
        pytest.skip("REPORT.md non presente nel checkout (solo workspace locale)")
    txt = rep.read_text(encoding="utf-8", errors="replace")
    states = set(re.findall(r"\*\*([A-ZÀ-Ü][A-ZÀ-Ü ]+)\*\*", txt))
    found = {s.strip() for s in states if s.strip() in ALLOWED_STATES}
    assert found, "nessuno stato §14 trovato nel REPORT.md"
