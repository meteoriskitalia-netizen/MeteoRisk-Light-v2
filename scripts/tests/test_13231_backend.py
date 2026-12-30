# -*- coding: utf-8 -*-
"""Test 1.3.2.40 (BUILD 303) - formulazione chiara della completezza dataset NWP
(non del punto selezionato) in reliability.py e coerenza del documento rigenerato.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from scripts.quality import reliability as R


def test_completeness_reason_is_dataset_scoped_and_numbered():
    src = {
        "checks": [
            {
                "id": "completeness.hourly",
                "category": "completeness",
                "status": "WARN",
                "message": "serie orarie forecast",
                "metrics": {
                    "series": 104,
                    "cells": 2291328,
                    "nulls": 752262,
                    "null_pct": 32.83,
                    "all_null_series": 34,
                    "cells_in_all_null_series": 749088,
                    "partial_null_series": 1,
                    "partial_null_top": [{"name": "ecmwf_ifs:convective_inhibition", "nulls": 3174}],
                },
            }
        ]
    }
    comp = R._eval_completeness(src)
    reason = comp["reason"]
    assert comp["level"] == "LIMITATA"
    assert "completezza serie orarie del dataset NWP (non del punto selezionato)" in reason
    assert "67.17% dei valori presenti" in reason
    assert "32.83% celle nulle (752262/2291328)" in reason
    assert "34/104 serie mancanti (32.69%, 749088 celle)" in reason
    assert "1 serie parziale (ecmwf_ifs:convective_inhibition: 3174 nulli)" in reason


def test_docs_reliability_matches_source_status_metrics():
    rel = json.load(open(os.path.join(ROOT, "docs", "DATA_RELIABILITY_STATUS.json"), encoding="utf-8"))
    src = json.load(open(os.path.join(ROOT, "docs", "DATA_SOURCE_STATUS.json"), encoding="utf-8"))
    row = [s for s in rel["sources"] if s["id"] == "forecast_openmeteo"][0]
    srow = [s for s in src["sources"] if s["id"] == "forecast_openmeteo"][0]
    m = [c for c in srow["checks"] if c["id"] == "completeness.hourly"][0]["metrics"]
    cm = row["components"]["completeness"]["metrics"]
    assert cm["cells"] == m["cells"] == 2291328
    assert cm["nulls"] == m["nulls"] == 752262
    assert cm["series"] == m["series"] == 104
    assert cm["all_null_series"] == m["all_null_series"] == 34
    assert row["reasons"][0].startswith("completezza serie orarie del dataset NWP (non del punto selezionato):")
    assert "752262/2291328" in row["reasons"][0]
    assert "749088" in row["reasons"][0]
    assert "3174" in row["reasons"][0]
    assert row["reasons"][0] == row["components"]["completeness"]["reason"]
