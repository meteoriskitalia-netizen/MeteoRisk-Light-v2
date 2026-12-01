# -*- coding: utf-8 -*-
"""Polling dei 5 workflow mappe: gate in testa, schedule nativo, nessun orfano.

Questi controlli sono STATICI sul YAML (nessuna rete): bloccano la regressione
dell'incidente 2026-12-01, quando un push con base stantia ha sostituito il
`probe` con il `gate` e ha rimosso lo `schedule` nativo.
"""
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
WORKFLOWS = [
    "forecast-maps-dwd.yml",
    "forecast-maps-dwdicon.yml",
    "forecast-maps-ecmwf.yml",
    "forecast-maps-meteofrance.yml",
    "forecast-maps-ncep.yml",
]


def _text(name):
    path = os.path.join(ROOT, ".github", "workflows", name)
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


@pytest.mark.parametrize("name", WORKFLOWS)
def test_schedule_nativo_ogni_10_minuti(name):
    text = _text(name)
    assert "schedule:" in text, "%s: schedule nativo assente" % name
    assert "cron: '*/10 * * * *'" in text, "%s: cron ogni 10' assente" % name


@pytest.mark.parametrize("name", WORKFLOWS)
def test_gate_in_testa_e_engine_gated(name):
    text = _text(name)
    assert "  gate:" in text, "%s: job gate assente" % name
    assert "needs: gate" in text, "%s: engine non dipende dal gate" % name
    assert "needs.gate.outputs.go" in text, "%s: il gate non pilota l'engine" % name


@pytest.mark.parametrize("name", WORKFLOWS)
def test_nessun_riferimento_al_probe_orfano(name):
    text = _text(name)
    assert "probe_fm2" not in text, "%s: riferimento a probe_fm2 (orfano)" % name
