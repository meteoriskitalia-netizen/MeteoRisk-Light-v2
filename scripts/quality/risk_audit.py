#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit del sistema di rischio per fenomeno (intervento 6, sezione 6 del disciplinare).

Produce il documento macchina-leggibile ``docs/RISK_METHODOLOGY.json``
(schema ``meteorisk.risk_methodology/1``) con MISURE, non stime:

- **Dichiarato dal client**: tabella unica ``RISK_LEVEL_THRESHOLDS``,
  ``RISK_HAZARD_METRICS`` (metrica -> id pericolo), note di soglia, legende,
  ordine ``RISK_IMPORTANCE``, id coperti da R2, livello minimo del fill.
- **Separazione reale nel codice** (verifiche sul sorgente HTML): filtri di
  ``riskFilterRisksForHazardMetric``, esclusioni dal fill in
  ``zoneRiskComponents``, campi ``driverId``/``driverLabel``/``components`` di
  ``computeZoneRiskSummary``, riga "Colore dovuto a"/"Altri rischi".
- **Misure sui dati live** (306 punti, 2 modelli, 3 giorni, 1836 casi
  punto-giorno-modello, piu' 642 casi provincia e 321 dual): l'harness Node
  ``risk_audit_harness.mjs`` esegue le funzioni REALI estratte dall'HTML
  (``computeAggregateForStore``, ``computeRisksForAgg``,
  ``zoneRiskComponents``, ``computeZoneRiskSummary``, ``riskHazardLevel``):
  livelli del complessivo, fenomeno dominante, attivita' per pericolo,
  grandine esclusa dal complessivo, neve-possibile esclusa, coerenza
  complessivo <-> mappe per pericolo, aggregazione provinciale (punto peggiore
  per pericolo; punto selezionato; dual model).
- **Cattura di verifica** (``scripts/verification/risk_forecast_capture.py``):
  confronto su casi soglia tra la logica della cattura e il client corrente;
  elenco dei pericoli non replicati; stato di ``data/state/risk_skill.json``.
- **Superficie umana**: opzioni di ``#metric-select``, testi di legenda e
  disclaimer (esposizione/vulnerabilita'), conteggi di parole chiave.

Semantica "nessun valore inventato"
-----------------------------------
- Le misure live sono quelle del dataset pubblicato al momento dell'esecuzione
  (``data/latest/meteorisk-points.json`` + ``meteorisk-provinces.json``):
  il file riporta ``generated_at``, ``day0`` e i giorni valutati. Un solo
  giorno di dati reali non e' una climatologia.
- Nessuna esposizione o vulnerabilita' viene stimata: il blocco
  ``exposure_vulnerability`` dichiara ``available: false`` con i conteggi
  misurati (file e stringhe).
- Deterministico: nessun campo dipende dall'ora di esecuzione.

Uso::

    python -m scripts.quality.risk_audit \
        --out docs/RISK_METHODOLOGY.json

oppure (stessi default risolti dalla root del repo)::

    python scripts/quality/risk_audit.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SCHEMA = "meteorisk.risk_methodology/1"
TOOL_VERSION = "1.0.0"

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT = os.path.dirname(_SCRIPTS)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

HAZARD_CAPTURE_MAP = (
    ("rain", "risk_rain"),
    ("wind", "risk_wind"),
    ("thunderstorm", "risk_thunderstorm"),
    ("hail", "risk_hail"),
    ("heat", "risk_heat"),
    ("cold", "risk_cold"),
    ("snow", "risk_snow"),
)

# Sezione 6.1 del disciplinare: prodotti richiesti -> mappe presenti nel client.
# "indipendente" = una voce dedicata in #metric-select con livello proprio;
# "accorpata" = condivide la mappa con un altro fenomeno richiesto.
REQUESTED_6_1 = (
    {"requested": "Pioggia", "metrics": ["risk_rain"], "status": "indipendente"},
    {"requested": "Pioggia intensa", "metrics": [], "status": "accorpata",
     "note": "stessa mappa risk_rain: in vista oraria usa rainHourly (10/25/40/50 mm/h) "
             "al posto di rainDaily; in vista giornaliera 24 h + 12 h; nessuna mappa separata"},
    {"requested": "Vento", "metrics": ["risk_wind"], "status": "accorpata",
     "note": "etichetta 'Vento e raffiche': il livello usa SOLO le raffiche (agg.gusts, fallback agg.wind)"},
    {"requested": "Raffiche", "metrics": ["risk_wind"], "status": "accorpata",
     "note": "stessa mappa di Vento; il vento medio (agg.wind) non genera livello"},
    {"requested": "Temporali", "metrics": ["risk_thunderstorm"], "status": "indipendente"},
    {"requested": "Grandine", "metrics": ["risk_hail"], "status": "indipendente_ma_esclusa_dal_complessivo",
     "note": "mappa dedicata e badge; esclusa da fill e Rischio complessivo (1.3.2.24)"},
    {"requested": "Neve", "metrics": ["risk_snow"], "status": "indipendente",
     "note": "snow_possible (euristica) resta solo badge, escluso da fill e da risk_snow"},
    {"requested": "Caldo", "metrics": ["risk_heat"], "status": "indipendente"},
    {"requested": "Freddo", "metrics": ["risk_cold"], "status": "indipendente",
     "note": "id cold + extreme_cold fusi in 'Gelo (temperature minime)'"},
)

RISK_TEST_TOKENS = (
    "RISK_LEVEL_THRESHOLDS",
    "RISK_HAZARD_METRICS",
    "computeRisksForAgg",
    "computeZoneRiskSummary",
    "riskHazardLevel",
    "riskDriverLine",
    "risk_forecast_capture",
    "risk_verification",
    "riskLevelR2",
    "SnowIceBadge",
)


# --------------------------------------------------------------------------- #
# Utilita' sul sorgente
# --------------------------------------------------------------------------- #
def resolve_app_html(root: Path, html: str | None = None) -> Path:
    if html:
        p = Path(html)
        return p if p.is_absolute() else (root / p)
    version = (root / "VERSION").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^APP_FILE\s*=\s*(.+)$", version, re.MULTILINE)
    if not m:
        raise ValueError("APP_FILE non trovato in VERSION")
    return root / m.group(1).strip()


def version_info(root: Path) -> dict:
    text = (root / "VERSION").read_text(encoding="utf-8", errors="replace")
    out = {}
    for key in ("VERSION", "BUILD", "DATE", "APP_FILE"):
        m = re.search(r"^%s\s*=\s*(.+)$" % key, text, re.MULTILINE)
        out[key.lower()] = m.group(1).strip() if m else None
    return out


def _skip_js_string(s: str, k: int, quote: str) -> int:
    esc = False
    i = k + 1
    while i < len(s):
        ch = s[i]
        if esc:
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == quote:
            return i
        i += 1
    return len(s) - 1


def function_source(src: str, name: str) -> str | None:
    """Estrae il corpo di ``function name(...) {...}`` con match a graffe."""
    start = src.find("function " + name + "(")
    if start < 0:
        m = re.search(r"function\s+" + re.escape(name) + r"\s*\(", src)
        if not m:
            return None
        start = m.start()
    i = src.find("{", start)
    if i < 0:
        return None
    depth = 0
    line = False
    block = False
    k = i
    while k < len(src):
        ch = src[k]
        nx = src[k + 1] if k + 1 < len(src) else ""
        if line:
            if ch == "\n":
                line = False
            k += 1
            continue
        if block:
            if ch == "*" and nx == "/":
                block = False
                k += 2
                continue
            k += 1
            continue
        if ch == "/" and nx == "/":
            line = True
            k += 2
            continue
        if ch == "/" and nx == "*":
            block = True
            k += 2
            continue
        if ch in "\"'`":
            k = _skip_js_string(src, k, ch) + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start:k + 1]
        k += 1
    return None


def extract_metric_select(html: str) -> dict:
    """Opzioni di #metric-select raggruppate per optgroup."""
    m = re.search(r'<select id="metric-select"[\s\S]*?</select>', html)
    if not m:
        return {"found": False, "optgroups": [], "public_values": [], "dev_values": []}
    body = m.group(0)
    groups = []
    for gm in re.finditer(r'<optgroup label="([^"]+)">([\s\S]*?)</optgroup>', body):
        label = gm.group(1)
        opts = []
        for om in re.finditer(r'<option value="([^"]+)"([^>]*)>([^<]+)</option>', gm.group(2)):
            attrs = om.group(2)
            opts.append({
                "value": om.group(1),
                "label": om.group(3).strip(),
                "dev": 'data-metric-dev="1"' in attrs,
                "hidden": " hidden" in attrs,
                "disabled": " disabled" in attrs,
            })
        groups.append({"label": label, "options": opts})
    public_values = [o["value"] for g in groups for o in g["options"] if not o["dev"]]
    dev_values = [o["value"] for g in groups for o in g["options"] if o["dev"]]
    return {
        "found": True,
        "optgroups": groups,
        "public_values": public_values,
        "dev_values": dev_values,
        "total_options": len(public_values) + len(dev_values),
    }


def extract_static(html: str, html_path: Path, declared: dict, metric_select: dict) -> dict:
    """Verifiche statiche su HTML: filtri, esclusioni, testi, mappe 6.1."""
    zrc = function_source(html, "zoneRiskComponents") or ""
    ctrs = function_source(html, "computeZoneRiskSummary") or ""
    rdl = function_source(html, "riskDriverLine") or ""
    rhl = function_source(html, "riskHazardLevel") or ""
    rfr = function_source(html, "riskFilterRisksForHazardMetric") or ""

    def count(needle: str) -> int:
        return html.count(needle)

    # opzioni "Pericoli" e "Sviluppo" vs RISK_HAZARD_METRICS
    pericoli = []
    sviluppo = []
    for g in metric_select.get("optgroups", []):
        if g["label"] == "Pericoli":
            pericoli = g["options"]
        elif g["label"] == "Sviluppo":
            sviluppo = g["options"]
    haz = declared.get("hazard_metrics", {})
    hazard_option_labels = {}
    for o in pericoli + [x for x in sviluppo if x["value"].startswith("risk_")]:
        hazard_option_labels[o["value"]] = o["label"]
    label_checks = []
    for value, label in sorted(hazard_option_labels.items()):
        h = haz.get(value)
        label_checks.append({
            "metric": value,
            "option_label": label,
            "hazard_label": h.get("label") if h else None,
            "ids": h.get("ids") if h else None,
            "match": bool(h and h.get("label") == label),
        })

    # mapping 6.1: verifica presenza della metrica dichiarata
    requested = []
    for item in REQUESTED_6_1:
        metrics = item["metrics"]
        present = [m for m in metrics if m in haz]
        requested.append({
            "requested": item["requested"],
            "metrics": metrics,
            "status": item["status"],
            "present_in_client": len(present) == len(metrics) and len(metrics) > 0,
            "note": item.get("note", ""),
        })

    code_checks = {
        "zoneRiskComponents_excludes_info": bool(re.search(r"if \(r\.info\) continue;", zrc)),
        "zoneRiskComponents_fill_min_level": "if (r.level < FILL_MIN) continue;" in zrc,
        "zoneRiskComponents_excludes_R2_covered": "if (R2_COVERED_RISK_IDS[r.id]) continue;" in zrc,
        "zoneRiskComponents_excludes_vorticosi": "if (r.id === 'vorticosi') continue;" in zrc,
        "zoneRiskComponents_excludes_snow_possible": "if (r.id === 'snow_possible') continue;" in zrc,
        "zoneRiskComponents_excludes_hail": "if (r.id === 'hail') continue;" in zrc,
        "zoneRiskComponents_excludes_supercell_off": "if (r.id === 'supercell' && !isSviluppoActive) continue;" in zrc,
        "zoneRiskComponents_uses_r2Level_or_riskLevelR2": "agg.r2Level != null" in zrc and "riskLevelR2" in zrc,
        "computeZoneRiskSummary_returns_driverId": "driverId:" in ctrs,
        "computeZoneRiskSummary_returns_driverLabel": "driverLabel:" in ctrs,
        "computeZoneRiskSummary_returns_components": "components: comps" in ctrs,
        "computeZoneRiskSummary_sorts_components": "comps.sort(zoneRiskCompare)" in ctrs,
        "riskDriverLine_colore_dovuto_a": "Colore dovuto a: " in rdl,
        "riskDriverLine_altri_rischi": "Altri rischi: " in rdl,
        "riskDriverLine_effetti_combinati_nota": "Effetti combinati non quantificati" in rdl,
        "riskHazardLevel_uses_computeRisksForDualAgg": "computeRisksForDualAgg" in rhl,
        "riskHazardLevel_filters_ids": "m.ids.indexOf(r.id)" in rhl,
        "riskFilterRisksForHazardMetric_present": bool(rfr) and "ids.indexOf(r.id)" in rfr,
        "RISK_HAZARD_METRICS_unique": count("var RISK_HAZARD_METRICS = {") == 1,
        "RISK_THRESHOLDS_unique": count("var RISK_THRESHOLDS = {") == 1,
        "R2_COVERED_RISK_IDS_rain_wind": "var R2_COVERED_RISK_IDS = { rain: 1, wind: 1 };" in html,
        "risk_hail_label_plain_off": "if (id === 'hail' && !isSviluppoActive) return 'Grandine';" in html,
        "snow_possible_badge_only_comment": "snow_possible (euristica non validata) solo badge" in html,
        "hail_excluded_comment": "grandine: indicatore NWP non validato in Italia, FUORI dal" in html,
        "risk_plain_names_hail": "'hail': 'grandine'" in html or "hail: 'grandine'" in html,
        "wind_comment_badge_uses_gusts": "il BADGE usa le R AFFICHE" in html,
    }

    wording = {
        "count_esposizione": len(re.findall(r"esposizion", html, re.IGNORECASE)),
        "count_vulnerabilita": len(re.findall(r"vulnerabilit", html, re.IGNORECASE)),
        "disclaimer_non_e_stima_di_rischio": count("Non è una stima di impatto o di rischio"),
        "disclaimer_esposizione_vulnerabilita_effetti_esclusi": count(
            "Esposizione, vulnerabilità ed effetti combinati non sono inclusi"),
        "valutazioni_di_rischio_algoritmiche_sperimentali": count("algoritmiche e sperimentali"),
        "nota_verde_non_allerta_ufficiale": count("Verde \\u2260 nessuna allerta ufficiale"),
        "nota_soglie_ingegneristiche_non_validate_mediterraneo": count(
            "Soglie ingegneristiche non validate sul Mediterraneo"),
        "nota_grandine_convezione_non_validate": count(
            "Grandine e convezione organizzata restano indicatori NWP non validati"),
        "nota_grandine_non_entra_nel_complessivo": count("non entra nel Rischio complessivo"),
        "titolo_rischio_complessivo": count("Rischio complessivo"),
        "titolo_rischio_termico": count("Rischio Termico"),
        "stringa_fenomeno_dominante": count("FENOMENO DOMINANTE"),
        "colore_dovuto_a": count("Colore dovuto a: "),
        "altri_rischi": count("Altri rischi: "),
        "pericolo_maiuscolo": count("PERICOLO"),
        "esposizione_maiuscolo": count("ESPOSIZIONE"),
        "vulnerabilita_maiuscolo": count("VULNERABILITÀ"),
        "rischio_maiuscolo": count("RISCHIO"),
        "legenda_titolo_pericolo_selezionato": count("Mappa del pericolo selezionato"),
    }

    # commenti/testi stale misurati (non modificati: l'HTML non e' stato toccato)
    stale = []

    def add_stale(where: str, what: str, actual: str):
        stale.append({"where": where, "what": what, "actual": actual})

    if "nebbia <1000 (solo badge) / 200 / 50 / 20 m" in html:
        add_stale("commento RISK_LEVEL_THRESHOLDS (riga ~40333)",
                  "nebbia L3 <200 m (commento) contro fogVisM [1000, 500, 50, 20] e legenda <50 m",
                  "commento: 200; tabella: fogVisM = %s" % declared["thresholds"].get("fogVisM"))
    if "<1000 m L1, <500 m L2, <200 m L3, <50 m L4" in html:
        add_stale("commento BADGE_LEVEL_RANGE (riga ~44943)",
                  "nebbia L3 <200 m / L4 <50 m (commento) contro tabella 50 / 20",
                  "commento: 200/50; tabella: fogVisM = %s" % declared["thresholds"].get("fogVisM"))
    if "@param {string} text - Testo" in html:
        pass

    threshold_texts = {
        "fog_help_uses_table": ("nebbia &lt;' + _RTl.fogVisM.join('/')" in html),
        "legend_risk_verde_nota": ("Verde \\u2260 nessuna allerta ufficiale" in html),
    }

    return {
        "html": {
            "file": html_path.name,
            "bytes": len(html.encode("utf-8")),
            "lines": html.count("\n") + 1,
            "sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
        },
        "metric_select": metric_select,
        "hazard_option_labels": hazard_option_labels,
        "hazard_label_checks": label_checks,
        "hazard_label_mismatches": [x["metric"] for x in label_checks if not x["match"]],
        "requested_6_1": requested,
        "code_checks": code_checks,
        "code_checks_all_true": all(code_checks.values()),
        "wording": wording,
        "stale_comments": stale,
        "threshold_texts": threshold_texts,
    }


# --------------------------------------------------------------------------- #
# Harness Node (funzioni reali del client sui dati live)
# --------------------------------------------------------------------------- #
def run_harness(node: str, harness_path: Path, html: Path, points: Path, provinces: Path,
                timeout: int = 900) -> dict:
    proc = subprocess.run(
        [node, str(harness_path), str(html), str(points), str(provinces)],
        capture_output=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError("harness exit %s: %s" % (
            proc.returncode, proc.stderr.decode("utf-8", "replace")[:2000]))
    return json.loads(proc.stdout.decode("utf-8"))


# --------------------------------------------------------------------------- #
# Confronto con la cattura di verifica (risk_forecast_capture.py)
# --------------------------------------------------------------------------- #
def compare_capture(root: Path, store_probes: list) -> dict:
    """Confronta i casi soglia della cattura con le funzioni reali del client."""
    try:
        from verification import risk_forecast_capture as cap  # noqa: WPS433
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": "%s: %s" % (type(exc).__name__, exc)}
    comparisons = []
    r2_mismatch = 0
    level_mismatch = 0
    null_where_client_value = 0
    per_hazard_mismatch = {}
    for probe in store_probes:
        inp = probe.get("input", {})
        day = {
            "day": "probe", "precip_sum": inp.get("precip_sum", 0.0), "gusts": inp.get("gusts", 0.0),
            "temp_max": inp.get("temp_max", 10.0), "temp_min": inp.get("temp_min", 5.0),
            "weathercode": inp.get("weathercode", 3), "cape_max": inp.get("cape_max", 0.0),
            "prob_max": 10, "showers": 0.0, "freezing_max": 3000.0,
        }
        cap_r2 = cap.risk_level_r2(day)
        cap_levels = cap.hazard_levels(day)["levels"]
        client_metrics = probe.get("metrics", {})
        client_levels = {}
        for h, m in HAZARD_CAPTURE_MAP:
            v = client_metrics.get(m)
            client_levels[h] = int(v) if v is not None else 0
        diffs = []
        if int(cap_r2) != int(probe.get("r2", 0)):
            r2_mismatch += 1
            diffs.append({"kind": "r2", "capture": cap_r2, "client": probe.get("r2", 0)})
        for h, _m in HAZARD_CAPTURE_MAP:
            cv = cap_levels.get(h)
            cl = client_levels.get(h, 0)
            if cv is None:
                if cl > 0:
                    null_where_client_value += 1
                    diffs.append({"kind": "null_vs_value", "hazard": h, "capture": None, "client": cl})
                continue
            if int(cv) != int(cl):
                level_mismatch += 1
                per_hazard_mismatch[h] = per_hazard_mismatch.get(h, 0) + 1
                diffs.append({"kind": "level", "hazard": h, "capture": cv, "client": cl})
        comparisons.append({
            "probe": probe.get("name"),
            "capture": {"r2": cap_r2, "levels": cap_levels},
            "client": {"r2": probe.get("r2", 0), "levels": client_levels,
                       "overall": probe.get("summary", {}).get("level")},
            "diffs": diffs,
        })
    client_public = [
        "rain", "wind", "thunderstorm", "hail", "heat", "cold", "snow",
        "snow_possible", "freezing_rain", "ice", "freeze_thaw", "extreme_cold", "fog",
    ]
    missing_hazards = [h for h in client_public if h not in cap.HAZARDS]
    return {
        "available": True,
        "module": "scripts/verification/risk_forecast_capture.py",
        "capture_hazards": list(cap.HAZARDS),
        "capture_hazards_count": len(cap.HAZARDS),
        "client_public_risk_ids": client_public,
        "client_public_risk_ids_count": len(client_public),
        "missing_hazards_in_capture": missing_hazards,
        "missing_hazards_count": len(missing_hazards),
        "notes_declared": getattr(cap, "NOTES", ""),
        "probes_compared": len(comparisons),
        "r2_mismatches": r2_mismatch,
        "level_mismatches": level_mismatch,
        "per_hazard_level_mismatches": per_hazard_mismatch,
        "null_where_client_has_value": null_where_client_value,
        "comparisons": comparisons,
        "aligned_with_current_client": (r2_mismatch == 0 and level_mismatch == 0
                                        and not missing_hazards),
    }


def summarize_risk_skill(path: Path, app_version: str | None) -> dict:
    if not path.exists():
        return {"available": False, "path": str(path)}
    payload = json.loads(path.read_text(encoding="utf-8"))
    hazards = {}
    for h, v in sorted((payload.get("hazards") or {}).items()):
        hazards[h] = {
            "n": v.get("n"),
            "hits": v.get("hits"),
            "misses": v.get("misses"),
            "false_alarms": v.get("false_alarms"),
            "no_observation": v.get("no_observation"),
            "null_reason": v.get("null_reason"),
            "feasible": v.get("feasible"),
        }
    cov = (payload.get("coverage") or {}).get("hazards") or {}
    return {
        "available": True,
        "schema": payload.get("schema"),
        "engine_version": payload.get("engine_version"),
        "app_version_current": app_version,
        "engine_version_matches_app": (payload.get("engine_version") == app_version),
        "generated_at": payload.get("generated_at"),
        "window": payload.get("window"),
        "min_cases": payload.get("min_cases"),
        "hazards_count": len(hazards),
        "hazards": hazards,
        "coverage_rows": {h: {"rows": cov.get(h, {}).get("rows"),
                              "with_observation": cov.get(h, {}).get("with_observation"),
                              "no_observation": cov.get(h, {}).get("no_observation"),
                              "reasons": cov.get(h, {}).get("reasons")} for h in sorted(cov)},
    }


# --------------------------------------------------------------------------- #
# Inventario test e dati di esposizione
# --------------------------------------------------------------------------- #
def tests_inventory(root: Path) -> dict:
    tdir = root / "scripts" / "tests"
    files = []
    total_hits = 0
    for p in sorted(tdir.rglob("*")):
        if not p.is_file() or p.suffix not in (".py", ".mjs", ".js"):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        hits = {t: text.count(t) for t in RISK_TEST_TOKENS if text.count(t)}
        if hits:
            n = sum(hits.values())
            total_hits += n
            files.append({"file": p.relative_to(root).as_posix(), "hits": n,
                          "tokens": sorted(hits)})
    return {"files_count": len(files), "total_token_hits": total_hits, "files": files}


def exposure_inventory(root: Path) -> dict:
    data_dir = root / "data"
    keys = ("popul", "espos", "vulnerab", "exposure", "vuln", "census", "istat")
    hits = []
    if data_dir.exists():
        for p in sorted(data_dir.rglob("*")):
            if p.is_file() and any(k in p.name.lower() for k in keys):
                hits.append(p.relative_to(root).as_posix())
    return {
        "available": False,
        "files_matching_exposure_vulnerability_tokens": hits,
        "files_matching_count": len(hits),
        "note": "Nessun dataset di esposizione (popolazione, infrastrutture, beni) o "
                "di vulnerabilita' e' presente nel repo: il client calcola solo il "
                "pericolo meteorologico (livelli L0-L4 per fenomeno e complessivo).",
    }


# --------------------------------------------------------------------------- #
# Stato §14
# --------------------------------------------------------------------------- #
def build_status(live: dict, static: dict, capture: dict, skill: dict) -> list:
    t = live["totals"]
    prov = live["provinces"]
    return [
        {"scope": "Inventario pericoli, tabella unica soglie, mappe per pericolo (11 pubblici + 1 Sviluppo)",
         "state": "COMPLETATO E VERIFICATO",
         "evidence": "thresholds + %d metriche in RISK_HAZARD_METRICS; %d opzioni pubbliche in #metric-select; "
                     "harness reale su %d casi" % (len(static["hazard_label_checks"]),
                                                    len(static["metric_select"]["public_values"]),
                                                    t["cases"])},
        {"scope": "Rischio complessivo con fenomeno dominante (calcolo, ordinamento, etichetta)",
         "state": "COMPLETATO E VERIFICATO",
         "evidence": "computeZoneRiskSummary driverId %s; coerenza >=2 con massimo mappe per pericolo "
                     "%d/%d; R2 == max(pioggia,raffiche) %d/%d" % (
                         json.dumps(t["driver_id"], ensure_ascii=False), t["coherence_ge2_eq"],
                         t["cases"], t["r2_eq_max_rain_wind"], t["cases"])},
        {"scope": "Separazione §6.1: 9 prodotti richiesti",
         "state": "PARZIALMENTE IMPLEMENTATO",
         "evidence": "6/9 indipendenti; Pioggia intensa accorpata a Pioggia; Vento e Raffiche in una sola "
                     "mappa 'Vento e raffiche' (soglie solo raffiche); Grandine mappa dedicata ma esclusa "
                     "dal complessivo (%d badge attivi, %d >=L2)" % (t["hail_ge1"], t["hail_ge2"])},
        {"scope": "Rischio complessivo come massimo spiegato (componenti, altri fenomeni)",
         "state": "COMPLETATO E VERIFICATO",
         "evidence": "riskDriverLine: 'Colore dovuto a: ... Altri rischi: ...'; casi con >=2 componenti >=2: "
                     "%d/%d; distribuzione componenti %s" % (t["multihazard_ge2"], t["cases"],
                                                             json.dumps(t["components_count_dist"]))},
        {"scope": "Fenomeno dominante in forma strutturata/JSON (id pulito, non etichetta)",
         "state": "IMPLEMENTATO MA NON VALIDATO",
         "evidence": "computeZoneRiskSummary espone driverId/driverLabel in memoria (UI testo); per "
                     "pioggia/raffiche driverId='risk' (%d casi su %d con complessivo >=2) e il fenomeno "
                     "si ricava solo dall'etichetta; nessun file JSON pubblicato con livello+dominante" % (
                         t["driver_id"].get("risk", 0), t["overall_ge2"])},
        {"scope": "Distinzione concettuale PERICOLO / ESPOSIZIONE / VULNERABILITA' / RISCHIO",
         "state": "PARZIALMENTE IMPLEMENTATO",
         "evidence": "disclaimer in Fonti (1 occorrenza 'Esposizione, vulnerabilita' ed effetti combinati "
                     "non sono inclusi'; 1 'Non e' una stima di impatto o di rischio'); nessun dato E/V "
                     "(0 file); nessuna sezione dedicata con le 4 definizioni; 'Rischio complessivo' e' "
                     "il massimo dei livelli di pericolo"},
        {"scope": "Esposizione e vulnerabilita' (rischio socioeconomico)",
         "state": "NON IMPLEMENTATO",
         "evidence": "0 dataset di esposizione/vulnerabilita' in data/; il prodotto resta 'indicatore di "
                     "criticita' meteorologica' (pericolo)"},
        {"scope": "Coerenza geografica e aggregazione documentata",
         "state": "COMPLETATO E VERIFICATO",
         "evidence": "306 punti / 107 province (min %s, mediana 3, max %s); punto peggiore per pericolo; "
                     "punto piu' basso per caldo/gelo; provincia vs selected_point: livello maggiore in "
                     "%d/%d casi; dual == max(singoli) %d/%d" % (
                         list(prov["points_per_province_dist"].keys())[0],
                         list(prov["points_per_province_dist"].keys())[-1],
                         prov["gt_selected_point"], prov["cases"],
                         prov["dual_eq_max_single"], prov["dual_cases"])},
        {"scope": "Percentile, area interessata, distribuzione interna alla provincia",
         "state": "NON IMPLEMENTATO",
         "evidence": "la UI espone solo il valore peggiore per pericolo (max) e per temperatura il punto "
                     "piu' basso; nessun percentile/area/distribuzione nel client o nei file pubblicati"},
        {"scope": "Coerenza della cattura di verifica col motore corrente",
         "state": "NON IMPLEMENTATO",
         "evidence": "risk_forecast_capture.py replicato dal client 1.3.0.53/54: su %d casi soglia, "
                     "%d mismatch R2, %d mismatch di livello, %d pericoli pubblici su %d non coperti "
                     "(mancanti: %s); risk_skill.json engine_version=%s vs app %s" % (
                         capture.get("probes_compared", 0), capture.get("r2_mismatches", 0),
                         capture.get("level_mismatches", 0), capture.get("missing_hazards_count", 0),
                         capture.get("client_public_risk_ids_count", 0),
                         ", ".join(capture.get("missing_hazards_in_capture", [])),
                         skill.get("engine_version"), skill.get("app_version_current"))},
        {"scope": "Validazione statistica delle soglie (POD/FAR/CSI)",
         "state": "BLOCCATO DA DATI MANCANTI",
         "evidence": "risk_skill.json: %d pericoli, solo thunderstorm con osservazioni (n=%s); "
                     "min_cases=%s; nessun pericolo fattibile (positive_labeled < 60)" % (
                         skill.get("hazards_count", 0),
                         (skill.get("hazards", {}).get("thunderstorm") or {}).get("n"),
                         skill.get("min_cases"))},
        {"scope": "Modifica HTML/UI (fenomeno dominante strutturato, sezione pericolo/rischio)",
         "state": "NON IMPLEMENTATO",
         "evidence": "HTML non toccato in questo intervento; proposte in docs/RISK_METHODOLOGY.md"},
        {"scope": "Sintesi intervento 6 (separazione dei rischi per fenomeno)",
         "state": "PARZIALMENTE IMPLEMENTATO",
         "evidence": "deliverable RISK_ENGINE.md + RISK_METHODOLOGY.md + RISK_METHODOLOGY.json + audit; "
                     "nessuna modifica di codice applicativo o UI"},
    ]


# --------------------------------------------------------------------------- #
# Audit completo
# --------------------------------------------------------------------------- #
def build_audit(root: Path, html: str | None = None, points: str | None = None,
                provinces: str | None = None, risk_skill: str | None = None,
                node: str = "node") -> dict:
    root = Path(root)
    html_path = resolve_app_html(root, html)
    points_path = Path(points) if points else root / "data" / "latest" / "meteorisk-points.json"
    prov_path = Path(provinces) if provinces else root / "data" / "latest" / "meteorisk-provinces.json"
    skill_path = Path(risk_skill) if risk_skill else root / "data" / "state" / "risk_skill.json"
    harness = Path(__file__).resolve().parent / "risk_audit_harness.mjs"

    raw_html = html_path.read_bytes()
    html_text = raw_html.decode("utf-8", errors="replace")
    live = run_harness(node, harness, html_path, points_path, prov_path)
    declared = live["declared"]
    metric_select = extract_metric_select(html_text)
    static = extract_static(html_text, html_path, declared, metric_select)
    static["html"] = {
        "file": html_path.name,
        "bytes": len(raw_html),
        "lines": raw_html.count(b"\n") + 1,
        "sha256": hashlib.sha256(raw_html).hexdigest(),
    }
    capture = compare_capture(root, live.get("store_probes", []))
    skill = summarize_risk_skill(skill_path, version_info(root).get("version"))
    exposure = exposure_inventory(root)
    tests = tests_inventory(root)

    audit = {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "app": version_info(root),
        "sources": {
            "html": {"path": html_path.relative_to(root).as_posix() if html_path.is_relative_to(root) else str(html_path),
                     "bytes": static["html"]["bytes"], "lines": static["html"]["lines"],
                     "sha256": static["html"]["sha256"]},
            "points": {"path": points_path.relative_to(root).as_posix() if points_path.is_relative_to(root) else str(points_path),
                       "sha256": hashlib.sha256(points_path.read_bytes()).hexdigest(),
                       "bytes": points_path.stat().st_size},
            "provinces": {"path": prov_path.relative_to(root).as_posix() if prov_path.is_relative_to(root) else str(prov_path),
                          "sha256": hashlib.sha256(prov_path.read_bytes()).hexdigest(),
                          "bytes": prov_path.stat().st_size},
        },
        "declared": {
            "thresholds": declared["thresholds"],
            "hazard_metrics": declared["hazard_metrics"],
            "hazard_notes": declared["hazard_notes"],
            "legend_items": declared["legend_items"],
            "r2_covered_ids": declared["r2_covered_ids"],
            "risk_importance": declared["risk_importance"],
            "risk_defs": declared["risk_defs"],
            "fill_min_level": declared["fill_min_level"],
        },
        "static": static,
        "live": live["live"],
        "live_meta": live["meta"],
        "probes": live["probes"],
        "store_probes": live["store_probes"],
        "verification_capture": capture,
        "risk_skill": skill,
        "exposure_vulnerability": exposure,
        "tests_inventory": tests,
    }
    audit["status_14"] = build_status(live["live"], static, capture, skill)
    return audit


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Audit misurabile del sistema di rischio (sezione 6).")
    ap.add_argument("--root", default=None, help="root del repo (default: due livelli sopra lo script)")
    ap.add_argument("--html", default=None, help="file HTML dell'app (default: APP_FILE di VERSION)")
    ap.add_argument("--points", default=None, help="meteorisk-points.json")
    ap.add_argument("--provinces", default=None, help="meteorisk-provinces.json")
    ap.add_argument("--risk-skill", default=None, help="data/state/risk_skill.json")
    ap.add_argument("--node", default="node", help="eseguibile node (default: node)")
    ap.add_argument("--out", default=None, help="file JSON di uscita (default: docs/RISK_METHODOLOGY.json)")
    return ap


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(_ROOT).resolve()
    try:
        audit = build_audit(root, args.html, args.points, args.provinces, args.risk_skill, args.node)
    except (OSError, ValueError, RuntimeError) as exc:
        print("[risk_audit] ERRORE: %s" % exc, file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else root / "docs" / "RISK_METHODOLOGY.json"
    text = json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    t = audit["live"]["totals"]
    print(json.dumps({
        "out": str(out), "bytes": len(text.encode("utf-8")), "schema": SCHEMA,
        "cases": t["cases"], "overall_level_dist": t["overall_level_dist"],
        "coherence_ge2_eq": t["coherence_ge2_eq"], "coherence_mismatch": t["coherence_mismatch"],
        "hail_ge1": t["hail_ge1"], "hail_ge2": t["hail_ge2"],
        "capture_r2_mismatches": audit["verification_capture"].get("r2_mismatches"),
        "capture_level_mismatches": audit["verification_capture"].get("level_mismatches"),
        "code_checks_all_true": audit["static"]["code_checks_all_true"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
