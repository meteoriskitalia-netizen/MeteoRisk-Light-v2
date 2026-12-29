# -*- coding: utf-8 -*-
"""PUBBLICAZIONE INCREMENTALE A BLOCCHI del motore V2 (Leva A).

Cosa coprono questi test (nessuna rete: le funzioni I/O sono sostituite):

  (a) ogni N frame il motore scrive un `latest.json` di PREFISSO con
      `expected_frames` = orizzonte del MODELLO e `complete: false`, e invoca
      `--publish-command` (`FM2_BLOCK_LAST=0`);
  (b) l'ultima chiamata e' quella FINALE (`FM2_BLOCK_LAST=1`) e il manifest
      definitivo dichiara `complete` solo quando il prefisso raggiunge
      l'orizzonte;
  (c) sotto `--partial-min-frames` non si pubblica nessun blocco: la prima e
      unica chiamata e' quella finale;
  (d) un comando di pubblicazione che FALLISCE non ferma il motore: il run
      resta `ok` e il manifest finale viene scritto (il passo di commit del
      workflow e' la rete di sicurezza);
  (e) `publish_fm2_block.py`: commit ORPHAN (un solo commit raggiungibile),
      push con lease su un remote REALE (bare locale), secondo giro = NO-OP.
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("omfiles")

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
ENGINE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                           "forecast_v2_engine.py")
PUBLISH_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                            "publish_fm2_block.py")

DOMAIN = "test_domain"
WKT = ('GEOGCRS["test",DATUM["t",ELLIPSOID["e",6371229,0]],'
       'CS[ellipsoidal,2],BBOX[36,6,47,18]]')
SHAPE = (24, 24)

VALID = ["2026-10-24T12:00Z", "2026-10-24T13:00Z",
         "2026-10-24T14:00Z", "2026-10-24T15:00Z"]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENGINE = _load("forecast_v2_engine_block_ut", ENGINE_PATH)
PUBLISH = _load("publish_fm2_block_ut", PUBLISH_PATH)


def _payload(ref, valid, completed):
    return {
        "reference_time": ref,
        "valid_times": list(valid),
        "completed": completed,
        "crs_wkt": WKT,
        "last_modified_time": "2026-10-24T12:30:00Z",
        "variables": {},
    }


def _args(tmp_path, **over):
    base = {
        "valid_frames": 0,
        "force": False,
        "progress_manifest": "",
        "out": str(tmp_path / "out"),
        "no_range": False,
        "no_prune": False,
        "allow_partial_run": True,
        "partial_min_frames": 1,
        "partial_probe_hours": 12,
        "publish_every": 2,
        "publish_command": "",
        "publish_timeout": 60,
    }
    base.update(over)
    return argparse.Namespace(**base)


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(ENGINE, "probe_frame_shape", lambda *a, **k: (SHAPE, "range"))
    monkeypatch.setattr(ENGINE, "http_status", lambda *a, **k: 404)
    monkeypatch.setattr(ENGINE, "_urlopen", lambda *a, **k: (_ for _ in ()).throw(
        AssertionError("nessuna richiesta di rete attesa in questo test")))
    return ENGINE


def _install_frames(monkeypatch, present):
    by_name = {ENGINE.valid_time_to_filename(v): v for v in VALID}

    def fake_load_frame(url, domain, vname, cache_dir, frames_cache, risk_vars,
                        grid, lats, lons, idx, dl, allow_range=True,
                        expected_absent=frozenset()):
        if by_name.get(vname) not in present:
            return None
        return {"crs_frame": WKT, "arrays": {}, "meta": {}, "warnings": [],
                "mode": "range", "shape": SHAPE}

    def fake_write_frame_om(path, ordered, arrays, crs_wkt, coordinates,
                            valid_unix, ref_unix):
        with open(path, "wb") as fh:
            fh.write(b"OM")
        return (2, 1)

    monkeypatch.setattr(ENGINE, "load_frame", fake_load_frame)
    monkeypatch.setattr(ENGINE, "write_frame_om", fake_write_frame_om)


def _recorder(tmp_path):
    """Comando di pubblicazione che registra env + copia del manifest."""
    script = tmp_path / "recorder.py"
    script.write_text(
        "import json, os, shutil, sys\n"
        "out = sys.argv[1]\n"
        "src = sys.argv[2]\n"
        "rec = {k: os.environ.get(k) for k in ('FM2_DOMAIN', 'FM2_REFERENCE_TIME',\n"
        "       'FM2_BLOCK_INDEX', 'FM2_BLOCK_FRAMES', 'FM2_BLOCK_LAST')}\n"
        "try:\n"
        "    man = json.load(open(src, encoding='utf-8'))\n"
        "    rec['manifest_frames'] = len(man.get('frames') or [])\n"
        "    rec['manifest_valid_times'] = len(man.get('valid_times') or [])\n"
        "    rec['manifest_complete'] = man.get('complete')\n"
        "    rec['manifest_expected'] = man.get('expected_frames')\n"
        "    rec['block_meta'] = (man.get('partial') or {}).get('block')\n"
        "    shutil.copyfile(src, os.path.join(out + '.%s.json' % rec['FM2_BLOCK_INDEX']))\n"
        "except OSError:\n"
        "    pass\n"
        "with open(out, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(json.dumps(rec) + '\\n')\n",
        encoding="utf-8")
    calls = tmp_path / "calls.jsonl"
    cmd = '"%s" "%s" "%s" "%s"' % (sys.executable, script, calls,
                                   tmp_path / "out" / DOMAIN / "latest.json")
    return cmd, calls


def _calls(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


# ---------------------------------------------------------------------------
# (a)+(b) blocchi + chiamata finale
# ---------------------------------------------------------------------------
def test_blocchi_pubblicano_il_prefisso_e_la_finale_e_completa(engine, monkeypatch,
                                                               tmp_path):
    monkeypatch.setattr(engine, "load_manifest",
                        lambda d: _payload(VALID[0], VALID, True))
    monkeypatch.setattr(engine, "discover_partial_run", lambda *a, **k: None)
    _install_frames(monkeypatch, set(VALID))
    cmd, calls = _recorder(tmp_path)

    res = engine.process_domain(
        DOMAIN, _args(tmp_path, publish_command=cmd),
        str(tmp_path / "cache"), "", {}, False)
    assert res["status"] == "ok"
    assert res["n_frames"] == 4

    rows = _calls(calls)
    assert len(rows) == 2, rows
    block, last = rows

    # BLOCCO: prefisso di 2 frame, orizzonte del modello, non completo
    assert block["FM2_BLOCK_LAST"] == "0"
    assert block["FM2_BLOCK_FRAMES"] == "2"
    assert block["FM2_BLOCK_INDEX"] == "1"
    assert block["manifest_frames"] == 2
    assert block["manifest_valid_times"] == 2
    assert block["manifest_expected"] == 4
    assert block["manifest_complete"] is False
    assert block["block_meta"]["index"] == 1
    assert block["block_meta"]["frames"] == 2

    # FINALE: tutti i frame, completo sull'orizzonte
    assert last["FM2_BLOCK_LAST"] == "1"
    assert last["FM2_BLOCK_FRAMES"] == "4"
    assert last["manifest_frames"] == 4
    assert last["manifest_expected"] == 4
    assert last["manifest_complete"] is True
    assert last["block_meta"] is None

    man = json.loads((tmp_path / "out" / DOMAIN / "latest.json").read_text("utf-8"))
    assert man["complete"] is True
    assert man["expected_frames"] == 4
    assert len(man["valid_times"]) == len(man["frames"]) == 4


def test_run_parziale_reale_ultimo_blocco_non_e_completo(engine, monkeypatch,
                                                         tmp_path):
    """Sorgente ferma a 3 frame su 4: l'ultima pubblicazione dice complete=false."""
    monkeypatch.setattr(engine, "load_manifest",
                        lambda d: _payload(VALID[0], VALID, False))
    monkeypatch.setattr(engine, "discover_partial_run",
                        lambda *a, **k: {"source": "in-progress.json", "url": "u",
                                         "reference_time": VALID[0],
                                         "valid_times": VALID,
                                         "completed": False,
                                         "last_modified_time": None,
                                         "discovered_at": "2026-10-24T12:00:00Z"})
    _install_frames(monkeypatch, set(VALID[:3]))
    cmd, calls = _recorder(tmp_path)

    res = engine.process_domain(
        DOMAIN, _args(tmp_path, publish_command=cmd),
        str(tmp_path / "cache"), "", {}, False)
    assert res["status"] == "ok"
    assert res["n_frames"] == 3
    rows = _calls(calls)
    assert [r["FM2_BLOCK_LAST"] for r in rows] == ["0", "1"]
    assert rows[0]["manifest_frames"] == 2
    assert rows[1]["manifest_frames"] == 3
    assert rows[1]["manifest_complete"] is False
    assert rows[1]["manifest_expected"] == 4


# ---------------------------------------------------------------------------
# (c) sotto la soglia minima non si pubblica nessun blocco
# ---------------------------------------------------------------------------
def test_sotto_soglia_minima_nessun_blocco(engine, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "load_manifest",
                        lambda d: _payload(VALID[0], VALID, True))
    monkeypatch.setattr(engine, "discover_partial_run", lambda *a, **k: None)
    _install_frames(monkeypatch, set(VALID))
    cmd, calls = _recorder(tmp_path)

    res = engine.process_domain(
        DOMAIN, _args(tmp_path, publish_command=cmd, partial_min_frames=3),
        str(tmp_path / "cache"), "", {}, False)
    assert res["status"] == "ok"
    rows = _calls(calls)
    assert len(rows) == 1
    assert rows[0]["FM2_BLOCK_LAST"] == "1"
    assert rows[0]["manifest_frames"] == 4


# ---------------------------------------------------------------------------
# (d) pubblicazione fallita != motore fallito
# ---------------------------------------------------------------------------
def test_publish_command_fallito_non_ferma_il_motore(engine, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "load_manifest",
                        lambda d: _payload(VALID[0], VALID, True))
    monkeypatch.setattr(engine, "discover_partial_run", lambda *a, **k: None)
    _install_frames(monkeypatch, set(VALID))

    res = engine.process_domain(
        DOMAIN, _args(tmp_path, publish_command="exit 3"),
        str(tmp_path / "cache"), "", {}, False)
    assert res["status"] == "ok"
    man = json.loads((tmp_path / "out" / DOMAIN / "latest.json").read_text("utf-8"))
    assert man["complete"] is True
    assert len(man["frames"]) == 4


def test_senza_publish_command_nessuna_pubblicazione(engine, monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "load_manifest",
                        lambda d: _payload(VALID[0], VALID, True))
    monkeypatch.setattr(engine, "discover_partial_run", lambda *a, **k: None)
    _install_frames(monkeypatch, set(VALID))
    marker = tmp_path / "non-deve-esistere"
    res = engine.process_domain(
        DOMAIN, _args(tmp_path, publish_command="", publish_every=2),
        str(tmp_path / "cache"), "", {}, False)
    assert res["status"] == "ok"
    assert not marker.exists()
    man = json.loads((tmp_path / "out" / DOMAIN / "latest.json").read_text("utf-8"))
    assert "block" not in (man.get("partial") or {})


# ---------------------------------------------------------------------------
# (e) publish_fm2_block.py su un remote REALE
# ---------------------------------------------------------------------------
GIT = shutil.which("git")


@pytest.mark.skipif(GIT is None, reason="git assente su questo host")
def test_publish_block_commit_orphan_e_noop(tmp_path):
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run([GIT, "init", "--bare", "-q", str(origin)], check=True)
    subprocess.run([GIT, "init", "-q"], cwd=str(work), check=True)
    subprocess.run([GIT, "remote", "add", "origin", str(origin)], cwd=str(work),
                   check=True)
    domain_dir = work / "data" / "fm2" / "d"
    domain_dir.mkdir(parents=True)
    for i in range(3):
        (domain_dir / ("f%d.om" % i)).write_bytes(b"OM%d" % i)
    (domain_dir / "latest.json").write_text('{"frames": 3}', encoding="utf-8")

    env = dict(os.environ, GIT_EXE=GIT, FM2_BLOCK_INDEX="1", FM2_BLOCK_FRAMES="3",
               FM2_BLOCK_LAST="0")
    argv = ["--repo", str(work), "--branch", "fm2-test",
            "--path", "data/fm2/d", "--message", "chore(fm2): test"]
    assert PUBLISH.main(argv) == 0
    assert PUBLISH.main(argv) == 0  # stesso albero: NO-OP, nessun errore

    tip = subprocess.check_output([GIT, "rev-parse", "fm2-test"], cwd=str(origin),
                                  env=env).decode().strip()
    parents = subprocess.check_output([GIT, "rev-list", "--parents", "-n", "1", tip],
                                      cwd=str(origin), env=env).decode().split()
    assert len(parents) == 1, "il commit del branch dati deve essere ORPHAN: %s" % parents
    files = subprocess.check_output([GIT, "ls-tree", "-r", "--name-only", tip],
                                    cwd=str(origin), env=env).decode().split()
    assert "data/fm2/d/latest.json" in files
    assert "data/fm2/d/f2.om" in files
    assert all(f.startswith("data/fm2/d/") for f in files)


@pytest.mark.skipif(GIT is None, reason="git assente su questo host")
def test_publish_block_guardia_di_scope(tmp_path, monkeypatch):
    """Un path fuori da `--path` non deve MAI finire nel commit."""
    origin = tmp_path / "origin.git"
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run([GIT, "init", "--bare", "-q", str(origin)], check=True)
    subprocess.run([GIT, "init", "-q"], cwd=str(work), check=True)
    subprocess.run([GIT, "remote", "add", "origin", str(origin)], cwd=str(work),
                   check=True)
    (work / "data" / "fm2" / "d").mkdir(parents=True)
    (work / "data" / "fm2" / "d" / "a.om").write_bytes(b"OM")
    # file FUORI dal path del dominio: non deve essere toccato dal commit
    (work / "data" / "altro.txt").write_text("x", encoding="utf-8")

    env = dict(os.environ, GIT_EXE=GIT)
    assert PUBLISH.main(["--repo", str(work), "--branch", "fm2-test",
                         "--path", "data/fm2/d"]) == 0
    tip = subprocess.check_output([GIT, "rev-parse", "fm2-test"], cwd=str(origin),
                                  env=env).decode().strip()
    files = subprocess.check_output([GIT, "ls-tree", "-r", "--name-only", tip],
                                    cwd=str(origin), env=env).decode().split()
    assert files == ["data/fm2/d/a.om"], files
