#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Guardia statica del fix race Pages (2026-12-30).

Contesto misurato: una run vecchia di nowcast-frame.yml (trigger workflow_run)
partita PRIMA di una release pubblicava dopo la release un artefatto _site
costruito con la VECCHIA definizione del workflow (lista di copia inline del
commit dell'evento) e sovrascriveva Pages (1.3.2.41: rimossi i JSON di
affidabilita'; 1.3.2.41: rimosso model_comparison.json; in un caso anche
l'albero vecchio perche' il checkout era sullo SHA dell'evento).

Fix verificato qui:
  1. tutti i 4 workflow che pubblicano Pages (deploy-pages.yml, radar-engine.yml,
     update-weather-data.yml, nowcast-frame.yml) hanno il job di deploy nel
     concurrency group condiviso `pages-deploy-2`, cancel-in-progress: false;
  2. DENTRO quel job (quindi serializzato) fanno checkout di `main`
     (actions/checkout pinnato, ref: main, fetch-depth: 1), allineano a
     origin/main con `git reset --hard origin/main`, eseguono lo script
     canonico `scripts/deploy/build_pages_site.sh`, poi upload-pages-artifact
     e deploy-pages (azioni pinnate a SHA, invariate);
  3. il build inline e' stato rimosso dai job pipeline: la lista di copia vive
     SOLO nello script canonico, quindi una run partita prima di una release
     esegue lo script del main corrente (niente piu' _site incompleti);
  4. lo script canonico contiene TUTTE le copie/restore della catena
     (app, sw, manifest, offline, client nowcast, simple, mare, icone,
     data/latest, JSON affidabilita'/sorgenti/modello, JSON diagnostica scientifica
     (scientific_validation_status, soi_mesh_audit, tracking_audit, nowcast_performance),
     geography, climate,
     stations, hydro, radar-history, phenomena, satellite-cache, mare-map,
     daily_series) e non tocca il compatto nowcast_reliability_live.json.
"""
import os
import re

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WF_DIR = os.path.join(ROOT, ".github", "workflows")
SCRIPT_REL = "scripts/deploy/build_pages_site.sh"
SCRIPT = os.path.join(ROOT, "scripts", "deploy", "build_pages_site.sh")

CHECKOUT_SHA = "11d5960a326750d5838078e36cf38b85af677262"
UPLOAD_SHA = "7b1f4a764d45c48632c6b24a0339c27f5614fb0b"
DEPLOY_SHA = "d6db90164ac5ed86f2b6aed7e0febac5b3c0c03e"
WORKFLOWS = ["deploy-pages.yml", "radar-engine.yml", "update-weather-data.yml", "nowcast-frame.yml"]


def _load(name):
    with open(os.path.join(WF_DIR, name), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _text(name):
    with open(os.path.join(WF_DIR, name), encoding="utf-8") as fh:
        return fh.read()


def _script_text():
    with open(SCRIPT, encoding="utf-8") as fh:
        return fh.read()


def _deploy_job(wf):
    jobs = wf["jobs"]
    for name, job in jobs.items():
        for s in job.get("steps", []):
            if "uses" in s and str(s["uses"]).startswith("actions/deploy-pages@"):
                return name, job
    raise AssertionError("job con actions/deploy-pages non trovato")


def test_due_workflow_pubblicano_pages():
    found = set()
    for fn in sorted(os.listdir(WF_DIR)):
        if not fn.endswith(".yml"):
            continue
        try:
            wf = _load(fn)
        except Exception:
            continue
        for job in (wf.get("jobs") or {}).values():
            for s in job.get("steps", []) or []:
                u = str(s.get("uses") or "")
                if u.startswith("actions/deploy-pages@") or u.startswith("actions/upload-pages-artifact@"):
                    found.add(fn)
    assert found == set(WORKFLOWS), sorted(found)


def test_script_canonico_lf_senza_bom():
    raw = open(SCRIPT, "rb").read()
    assert raw.startswith(b"#!/usr/bin/env bash")
    assert b"\r" not in raw and not raw.startswith(b"\xef\xbb\xbf")
    txt = raw.decode("utf-8")
    assert "set -euo pipefail" in txt


def test_script_canonico_contiene_tutte_le_copie_e_restore():
    s = _script_text()
    must = [
        # app + asset
        "APP_FILE=\"$(grep -m1 '^APP_FILE=' VERSION | cut -d= -f2)\"",
        'cp "$APP_FILE" _site/index.html',
        "cp sw.js _site/sw.js",
        "cp manifest.webmanifest _site/manifest.webmanifest",
        "cp offline.html _site/offline.html",
        "mkdir -p _site/client",
        "cp client/nowcast-core.js _site/client/nowcast-core.js",
        "cp client/nowcast-worker.js _site/client/nowcast-worker.js",
        "cp simple/index.html _site/simple/index.html",
        "cp mare/index.html _site/mare/index.html",
        "cp icons/icon-192.png _site/icons/icon-192.png",
        "cp icons/icon-512.png _site/icons/icon-512.png",
        # dati + JSON stato
        "cp -R data/latest/. _site/data/latest/",
        "cp docs/DATA_RELIABILITY_STATUS.json _site/data/latest/data_reliability.json",
        "cp docs/DATA_SOURCE_STATUS.json _site/data/latest/data_source_status.json",
        "cp docs/MODEL_COMPARISON.json _site/data/latest/model_comparison.json",
        "cp docs/SCIENTIFIC_VALIDATION_STATUS.json _site/data/latest/scientific_validation_status.json",
        "cp docs/SOI_MESH_AUDIT.json _site/data/latest/soi_mesh_audit.json",
        "cp docs/TRACKING_AUDIT.json _site/data/latest/tracking_audit.json",
        "cp docs/NOWCAST_PERFORMANCE.json _site/data/latest/nowcast_performance.json",
        "cp -R data/geography _site/data/geography",
        "cp -R data/climate _site/data/climate",
        "cp -R data/stations _site/data/stations",
        "cp -R data/hydro _site/data/hydro",
        # restore branch dedicati
        'git fetch --depth 1 origin "+radar-history:refs/heads/radar-history-base"',
        "--source radar-history-base --worktree -- data/radar/history",
        "[ ! -f _site/data/radar/history/index.json ]",
        'git fetch --depth 1 origin "+satellite-cache:refs/heads/satellite-cache-base"',
        "--source satellite-cache-base --worktree -- satellite",
        'git fetch --depth 1 origin "+mare-map:refs/heads/mare-map-base"',
        "--source mare-map-base --worktree -- data/mare",
        'stations-daily-base:data/stations/daily_series.json',
        # F06
        "rm -f _site/data/radar/nowcast_verification.json",
        # phenomena
        "cp -R data/phenomena _site/data/phenomena",
    ]
    missing = [m for m in must if m not in s]
    assert not missing, missing
    assert "nowcast_reliability_live.json" not in s
    assert "cp -R data/fm2" not in s  # mai fm2/fm2-rendered nell'artifact


def test_ogni_workflow_ha_un_solo_upload_e_deploy_nel_job_serializzato():
    for fn in WORKFLOWS:
        wf = _load(fn)
        deploy_name, deploy_job = _deploy_job(wf)
        # group condiviso, cancel-in-progress false
        conc = deploy_job.get("concurrency")
        assert isinstance(conc, dict), (fn, conc)
        assert conc["group"] == "pages-deploy-2", (fn, conc)
        assert conc["cancel-in-progress"] is False, (fn, conc)
        # nessun altro job del workflow usa pages-deploy-2
        for jname, job in wf["jobs"].items():
            if jname != deploy_name:
                c = job.get("concurrency") or {}
                assert not (isinstance(c, dict) and c.get("group") == "pages-deploy-2"), (fn, jname)
        # upload + deploy solo nel job di deploy, ciascuno una volta
        for other, job in wf["jobs"].items():
            for s in job.get("steps", []) or []:
                u = str(s.get("uses") or "")
                if u.startswith("actions/upload-pages-artifact@"):
                    assert other == deploy_name, (fn, other, u)
                if u.startswith("actions/deploy-pages@"):
                    assert other == deploy_name, (fn, other, u)
        ups = [s for s in deploy_job["steps"] if str(s.get("uses", "")).startswith("actions/upload-pages-artifact@")]
        des = [s for s in deploy_job["steps"] if str(s.get("uses", "")).startswith("actions/deploy-pages@")]
        assert len(ups) == 1 and len(des) == 1, (fn, len(ups), len(des))
        assert ups[0]["uses"] == "actions/upload-pages-artifact@" + UPLOAD_SHA
        assert des[0]["uses"] == "actions/deploy-pages@" + DEPLOY_SHA
        assert des[0].get("timeout-minutes") in (None, 5)


def test_deploy_job_checkout_main_prima_del_build():
    for fn in WORKFLOWS:
        wf = _load(fn)
        _, job = _deploy_job(wf)
        steps = job["steps"]
        idx_co = [i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/checkout@")]
        assert len(idx_co) == 1, (fn, idx_co)
        co = steps[idx_co[0]]
        assert co["uses"] == "actions/checkout@" + CHECKOUT_SHA
        assert co.get("with", {}).get("ref") == "main", (fn, co.get("with"))
        assert co.get("with", {}).get("fetch-depth") == 1
        idx_reset = [i for i, s in enumerate(steps) if "git reset --hard origin/main" in str(s.get("run", ""))]
        assert len(idx_reset) == 1, (fn, idx_reset)
        assert idx_reset[0] > idx_co[0]
        assert 'git fetch --depth 1 origin "+refs/heads/main:refs/remotes/origin/main"' in steps[idx_reset[0]]["run"]
        idx_build = [i for i, s in enumerate(steps) if "bash scripts/deploy/build_pages_site.sh" in str(s.get("run", ""))]
        assert len(idx_build) == 1, (fn, idx_build)
        assert idx_build[0] > idx_reset[0]
        b = steps[idx_build[0]]
        assert b.get("env", {}).get("GH_TOKEN") == "${{ github.token }}"
        # ordine: reset -> build -> upload -> deploy
        idx_upload = [i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/upload-pages-artifact@")][0]
        idx_deploy = [i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/deploy-pages@")][0]
        assert idx_reset[0] < idx_build[0] < idx_upload < idx_deploy, (fn, idx_reset, idx_build, idx_upload, idx_deploy)
        assert job.get("timeout-minutes", 0) >= 20, (fn, job.get("timeout-minutes"))


def test_build_inline_rimosso_dai_workflow():
    # La lista di copia non deve piu' vivere inline nei workflow (altrimenti
    # una run vecchia esegue la vecchia lista). Unico posto: lo script.
    for fn in WORKFLOWS:
        # solo righe non-commento: i commenti possono citare i vecchi comandi
        t = "\n".join(l for l in _text(fn).splitlines() if not l.lstrip().startswith("#"))
        assert 'cp "$APP_FILE" _site/index.html' not in t, fn
        assert "cp -R data/radar _site/data/radar" not in t, fn
        assert "cp docs/MODEL_COMPARISON.json" not in t, fn
        assert "cp docs/DATA_RELIABILITY_STATUS.json" not in t, fn
        assert "cp client/nowcast-core.js" not in t, fn
        assert "rm -f _site/data/radar/nowcast_verification.json" not in t, fn
        assert "bash scripts/deploy/build_pages_site.sh" in t, fn


def test_azioni_pinnate_a_sha_nei_workflow_toccati():
    for fn in WORKFLOWS:
        for line in _text(fn).splitlines():
            m = re.search(r"uses:\s*([^\s#]+)", line)
            if not m:
                continue
            ref = m.group(1)
            assert "@" in ref, (fn, ref)
            sha = ref.rsplit("@", 1)[1]
            assert re.fullmatch(r"[0-9a-f]{40}", sha), (fn, ref)


def test_deploy_pages_mantiene_gate_sintassi_js_prima_del_build():
    t = _text("deploy-pages.yml")
    i_reset = t.index("git reset --hard origin/main")
    i_gate = t.index("test_html_js_syntax.py")
    i_build = t.index("bash scripts/deploy/build_pages_site.sh")
    assert i_reset < i_gate < i_build
    for needle in ("test_simple_html_js_syntax.py", "test_mare_html_js_syntax.py",
                   "actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020",
                   "actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065"):
        assert needle in t


def test_nowcast_deploy_job_puo_fare_checkout():
    wf = _load("nowcast-frame.yml")
    _, job = _deploy_job(wf)
    perms = job.get("permissions") or wf.get("permissions") or {}
    assert "contents" in perms and perms["contents"] in ("read", "write"), perms
    assert perms.get("pages") == "write" and perms.get("id-token") == "write"


def test_deploy_job_condition_originali_preservate():
    # i gate di deploy esistenti restano (nessun deploy in piu' ne' in meno)
    wf = _load("nowcast-frame.yml")
    _, job = _deploy_job(wf)
    assert job["needs"] == "nowcast-frame"
    assert job["if"] == "needs.nowcast-frame.outputs.changed == 'true'"
    wf = _load("update-weather-data.yml")
    _, job = _deploy_job(wf)
    assert job["needs"] == "pipeline"
    assert "needs.pipeline.result == 'success'" in job["if"]
    assert "needs.pipeline.outputs.new_dataset == 'true'" in job["if"]
    assert "inputs.force_deploy == 'true'" in job["if"]
    wf = _load("radar-engine.yml")
    _, job = _deploy_job(wf)
    assert job["needs"] == "radar-engine"
    assert set(wf["jobs"]) == {"radar-engine", "radar-3d", "deploy-pages"}
