# -*- coding: utf-8 -*-
"""Release 1.3.2.38: il nowcast si ferma a +60 minuti (12 lead 5..60).

Verifica i punti del contratto di prodotto lato motore:
- LEADS_MIN 5..60 (12 lead), nessun lead/image oltre +60;
- config: ensemble 12 lead x 5 soglie = 60 WebP, truncation max_lead_min 60;
- leads_min(): default 12 lead; liste esplicite troncate a 60 salvo
  truncation.enabled=false (backtest interni);
- reanchor: standard 5..30, ri-ancorati 35..60;
- nowcast_ensemble.PROB_IMAGE_NAMES: 12 lead, nessun 65..90.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))))

from radar_engine import nowcast_ensemble as ne  # noqa: E402
from radar_engine import nowcast_field as nf  # noqa: E402
from radar_engine.config import load_config  # noqa: E402


def test_leads_min_is_5_to_60_twelve_leads():
    assert nf.LEADS_MIN == tuple(range(5, 61, 5))
    assert len(nf.LEADS_MIN) == 12
    assert nf.LEADS_MIN[0] == 5 and nf.LEADS_MIN[-1] == 60
    assert nf.TRUNCATION_MAX_LEAD_MIN == 60
    assert nf.LOW_RELIABILITY_OVER_MIN == 60
    assert sorted(nf.IMAGE_NAMES) == list(range(5, 61, 5))
    assert 65 not in nf.IMAGE_NAMES and 90 not in nf.IMAGE_NAMES
    assert nf.IMAGE_NAMES[60] == "nowcast_lead060.webp"


def test_config_declares_60_images_and_truncation_60():
    cfg = load_config()
    ens = cfg["ensemble"]
    leads = list(range(5, 61, 5))
    assert [int(x) for x in ens["image_leads"]] == leads
    assert [int(x) for x in ens["leads_min"]] == leads
    assert len(ens["image_thresholds_mmh"]) == 5
    assert int(cfg["nowcast_truncation"]["max_lead_min"]) == 60
    assert cfg["nowcast_truncation"]["enabled"] is True


def test_leads_min_truncates_explicit_lists_to_60():
    assert tuple(nf.leads_min({})) == tuple(range(5, 61, 5))
    out = nf.leads_min({"nowcast_leads_min": list(range(5, 91, 5))})
    assert out == tuple(range(5, 61, 5))
    assert 65 not in out and 90 not in out
    # i backtest interni possono disattivare il troncamento
    out2 = nf.leads_min({
        "nowcast_leads_min": list(range(5, 91, 5)),
        "nowcast_truncation": {"enabled": False},
    })
    assert out2 == tuple(range(5, 91, 5))


def test_reanchor_lists_stop_at_60():
    ra = nf.reanchor_payload(nf.LEADS_MIN, 1767000000000, 30)
    assert ra["standard_leads"] == [5, 10, 15, 20, 25, 30]
    assert ra["reanchored_leads"] == [35, 40, 45, 50, 55, 60]
    assert 65 not in ra["reanchored_leads"] and 90 not in ra["reanchored_leads"]
    assert sorted(ra["measured"]["targets"]) == ["45", "60"]


def test_probability_image_names_cover_5_to_60_only():
    assert sorted(ne.PROB_IMAGE_NAMES) == list(range(5, 61, 5))
    assert len(ne.PROB_IMAGE_NAMES) == 12
    assert 65 not in ne.PROB_IMAGE_NAMES and 90 not in ne.PROB_IMAGE_NAMES
    # 12 lead x 5 soglie = 60 nomi distinti
    names = []
    for lead in range(5, 61, 5):
        for thr in (0.5, 2.0, 5.0, 10.0, 20.0):
            names.append(ne.prob_image_name(lead, thr, default_thr=0.5))
    assert len(names) == 60 and len(set(names)) == 60
