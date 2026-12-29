# -*- coding: utf-8 -*-
"""Test STATICO del wiring della verifica nowcast separata (1.3.1.10).

Controlla i due workflow come YAML + testo (nessuna rete, nessuna esecuzione):
- `radar-engine.yml` NON contiene piu' lo step di verifica ne' il push del
  ledger: il job radar resta solo motore + commit + build + deploy;
- `nowcast-verify.yml` esiste, e' YAML valido, ha un trigger schedule +
  workflow_dispatch, concurrency group PROPRIO `nowcast-verify` (mai
  `radar-history` o `pages-deploy-2`), esegue `nowcast_verify.py` con
  `--time-budget-s`, `--catchup-hours`, `--rows-out`, `--ledger-dir`,
  pubblica il ledger sul branch orphan con force-with-lease e committa
  `data/radar/nowcast_verification.json` in autonomia con `--merge-rows`.
"""

import os

import pytest

yaml = pytest.importorskip("yaml")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RADAR = os.path.join(ROOT, ".github", "workflows", "radar-engine.yml")
VERIFY = os.path.join(ROOT, ".github", "workflows", "nowcast-verify.yml")


def _text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _load(path):
    doc = yaml.safe_load(_text(path))
    assert isinstance(doc, dict)
    return doc


def _jobs(doc):
    jobs = doc.get("jobs")
    assert isinstance(jobs, dict) and jobs
    return jobs


def _steps(job):
    return list(job.get("steps") or [])


def _runs(job):
    out = []
    for step in _steps(job):
        run = step.get("run")
        if isinstance(run, str):
            out.append(run)
    return out


def test_radar_workflow_has_no_verification_step_and_no_ledger_push():
    text = _text(RADAR)
    doc = _load(RADAR)
    jobs = _jobs(doc)
    assert set(jobs) == {"radar-engine", "radar-3d", "deploy-pages"}
    # nessuno step del workflow esegue piu' nowcast_verify.py o il ledger
    assert "scripts/radar_engine/nowcast_verify.py" not in text
    for job_name, job in jobs.items():
        for step in _steps(job):
            name = str(step.get("name") or "")
            assert not name.startswith("Verifica nowcast contro radar"), name
            assert not name.startswith("Pubblica ledger verifica"), name
            run = str(step.get("run") or "")
            assert "nowcast_verify.py" not in run
            assert "nowcast-ledger" not in run
    # il commit del job radar non elenca piu' nowcast_verification.json
    radar_run = "\n".join(_runs(jobs["radar-engine"]))
    assert "nowcast_verification.json" not in radar_run
    # strutture critiche invariate: deploy e 3d dipendono solo dal radar e la
    # concurrency del job radar resta radar-history
    assert jobs["deploy-pages"].get("needs") == "radar-engine"
    assert jobs["radar-3d"].get("needs") == "radar-engine"
    assert (jobs["radar-engine"].get("concurrency") or {}).get("group") == \
        "radar-history"
    # nessun job del workflow radar usa il gruppo nowcast-verify
    for job in jobs.values():
        assert (job.get("concurrency") or {}).get("group") != "nowcast-verify"
    assert "group: nowcast-verify" not in text


def test_nowcast_verify_workflow_is_separate_with_own_concurrency():
    doc = _load(VERIFY)
    trig = doc.get("on", doc.get(True))
    assert isinstance(trig, dict)
    assert "workflow_dispatch" in trig
    # trigger primario: al completamento del workflow radar (stesso nome
    # esatto della prima riga di radar-engine.yml), ogni ~10 minuti
    radar_name = _text(RADAR).splitlines()[0].split("name:", 1)[1].strip()
    wrun = trig.get("workflow_run")
    assert isinstance(wrun, dict)
    assert wrun.get("workflows") == [radar_name]
    assert wrun.get("types") == ["completed"]
    sched = trig.get("schedule")
    assert isinstance(sched, list) and sched and "cron" in sched[0]
    conc = doc.get("concurrency") or {}
    assert conc.get("group") == "nowcast-verify"
    assert conc.get("cancel-in-progress") is False
    text = _text(VERIFY)
    assert "group: radar-history" not in text
    assert "group: pages-deploy-2" not in text
    jobs = _jobs(doc)
    assert set(jobs) == {"nowcast-verify"}
    job = jobs["nowcast-verify"]
    assert int(job.get("timeout-minutes") or 0) >= 12
    assert doc.get("permissions", {}).get("contents") == "write"


def test_nowcast_verify_runs_script_with_budget_catchup_and_incremental_rows():
    doc = _load(VERIFY)
    job = _jobs(doc)["nowcast-verify"]
    steps = _steps(job)
    verify_steps = [s for s in steps
                    if "nowcast_verify.py" in str(s.get("run") or "")]
    assert len(verify_steps) >= 1
    step = [s for s in verify_steps
            if "--verification" in str(s.get("run") or "")][0]
    run = str(step["run"])
    assert "--archive-dir" in run
    assert "--verification data/radar/nowcast_verification.json" in run
    assert "--catchup-hours 168" in run
    assert "--time-budget-s 480" in run
    assert "--rows-out" in run
    assert "--ledger-dir" in run
    assert int(step.get("timeout-minutes") or 0) == 10
    # tutti gli step di pubblicazione girano anche se la verifica e' stata
    # fermata dal timeout (scrittura del parziale)
    commit = [s for s in steps
              if "nowcast_verification.json" in str(s.get("name") or "")
              or "--merge-rows" in str(s.get("run") or "")]
    assert commit, "step di commit di nowcast_verification.json assente"
    assert any(str(s.get("if")) == "always()" for s in commit)
    commit_run = "\n".join(str(s.get("run") or "") for s in commit)
    assert "--merge-rows" in commit_run
    assert "git push origin HEAD:main" in commit_run
    assert "git fetch origin" in commit_run
    ledger = [s for s in steps
              if "nowcast-ledger" in str(s.get("run") or "")]
    assert ledger
    lrun = "\n".join(str(s.get("run") or "") for s in ledger)
    assert "--force-with-lease=refs/heads/nowcast-ledger" in lrun
    assert "commit-tree" in lrun
    assert any(str(s.get("if")) == "always()" for s in ledger)


def test_nowcast_verify_publishes_compact_reliability_summary():
    """8b (opzione b): il workflow genera e committa il riassunto compatto
    `data/radar/nowcast_reliability_live.json` dopo la verifica, e il file
    NON e' escluso dall'artifact Pages (nome diverso dalla serie completa e
    fuori dal glob F06 `nowcast_verif*.json`)."""
    import fnmatch

    doc = _load(VERIFY)
    steps = _steps(_jobs(doc)["nowcast-verify"])
    names = [str(s.get("name") or "") for s in steps]
    runs = [str(s.get("run") or "") for s in steps]

    # 1) step generatore dedicato, dopo lo step di verifica
    idx_verify = [i for i, s in enumerate(steps)
                  if "nowcast_verify.py" in str(s.get("run") or "")
                  and "--archive-dir" in str(s.get("run") or "")]
    idx_gen = [i for i, s in enumerate(steps)
               if "scripts/radar_engine/nowcast_reliability_live.py"
               in str(s.get("run") or "")
               and "--out data/radar/nowcast_reliability_live.json"
               in str(s.get("run") or "")]
    assert idx_verify and idx_gen, names
    assert min(idx_gen) > min(idx_verify)
    gen = steps[idx_gen[0]]
    grun = str(gen.get("run") or "")
    assert "--verification data/radar/nowcast_verification.json" in grun
    assert "--backtest-reliability data/radar/nowcast_reliability.json" in grun
    assert str(gen.get("if")) == "always()"

    # 2) il commit autonomo pubblica ENTRAMBI i file su main
    commit = [s for s in steps
              if "nowcast_verification.json" in str(s.get("name") or "")
              and "nowcast_reliability_live.json" in str(s.get("name") or "")]
    assert len(commit) == 1, names
    crun = str(commit[0]["run"])
    assert 'SUMMARY="data/radar/nowcast_reliability_live.json"' in crun
    assert "nowcast_reliability_live.py" in crun
    assert '--out "$SUMMARY"' in crun
    assert 'git add "$TARGET"' in crun
    assert 'git add "$SUMMARY"' in crun
    assert "git push origin HEAD:main" in crun
    assert str(commit[0].get("if")) == "always()"

    # 3) il riepilogo del run riporta la tabella del riassunto compatto
    summary_step = [s for s in steps if "Summary" in str(s.get("name") or "")]
    assert summary_step
    srun = str(summary_step[0].get("run") or "")
    assert "data/radar/nowcast_reliability_live.json" in srun

    # 4) il nome e' distinto dal backtest statico e NON e' escluso da F06:
    #    - deploy-pages / update-weather-data / nowcast-frame rimuovono solo
    #      nowcast_verification.json;
    #    - radar-engine rimuove il glob nowcast_verif*.json, che non matcha.
    compact = "nowcast_reliability_live.json"
    backtest = "nowcast_reliability.json"
    assert compact != backtest
    assert not fnmatch.fnmatch(compact, "nowcast_verif*.json")
    for wf in ("deploy-pages.yml", "update-weather-data.yml",
               "nowcast-frame.yml"):
        wtext = _text(os.path.join(ROOT, ".github", "workflows", wf))
        assert "rm -f _site/data/radar/nowcast_verification.json" in wtext
        assert compact not in wtext          # nessuna rimozione del compatto
    radar_text = _text(RADAR)
    assert "nowcast_verif*.json" in radar_text
    assert not fnmatch.fnmatch(compact, "nowcast_verif*.json")
