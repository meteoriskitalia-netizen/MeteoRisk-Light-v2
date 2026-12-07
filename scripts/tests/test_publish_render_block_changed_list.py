# -*- coding: utf-8 -*-
"""Test del DELTA passato dal renderer al publisher (FM2_RENDER_BLOCK_FILES).

Il publisher riceve i soli WebP scritti dopo l'ultimo blocco riuscito: il tree
di base ha gia' i file precedenti. La lista non puo' allargare lo scope del
commit: un path fuori da ``<out>/<regione>/<dominio>/`` deve fallire.
"""
import importlib.util
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MODULE_PATH = os.path.join(REPO_ROOT, "scripts", "forecast_v2",
                           "publish_fm2_render_block.py")


def _load_module():
    spec = importlib.util.spec_from_file_location("publish_render_block_test",
                                                  MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


P = _load_module()
OUT = "data/fm2-rendered"
REGIONS = ["italia", "europa"]
DOMAIN = "testdom"


def _touch(repo, rel, data=b"x"):
    full = os.path.join(repo, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as fh:
        fh.write(data)
    return rel


def _write_list(path, rels):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for rel in rels:
            fh.write(rel + "\n")
    return path


def test_delta_valido_viene_letto_dedup_e_file_mancanti_saltati(tmp_path):
    repo = str(tmp_path / "repo")
    a = _touch(repo, "%s/italia/%s/runs/R/var/a.webp" % (OUT, DOMAIN))
    b = _touch(repo, "%s/europa/%s/runs/R/var/b.webp" % (OUT, DOMAIN))
    missing = "%s/italia/%s/runs/R/var/missing.webp" % (OUT, DOMAIN)
    lst = _write_list(tmp_path / "delta.txt", [a, b, a, missing, ""])
    got = P.read_changed_list(repo, lst, OUT, REGIONS, DOMAIN)
    assert got == [a, b]


def test_delta_fuori_scope_solleva(tmp_path):
    repo = str(tmp_path / "repo")
    _touch(repo, "%s/italia/%s/runs/R/var/a.webp" % (OUT, DOMAIN))
    bad = _touch(repo, "%s/italia/otherdom/runs/R/var/a.webp" % (OUT,))
    lst = _write_list(tmp_path / "delta.txt", [bad])
    with pytest.raises(RuntimeError, match="fuori scope"):
        P.read_changed_list(repo, lst, OUT, REGIONS, DOMAIN)


def test_delta_assoluto_solleva(tmp_path):
    repo = str(tmp_path / "repo")
    _touch(repo, "%s/italia/%s/runs/R/var/a.webp" % (OUT, DOMAIN))
    abs_path = os.path.join(repo, OUT, "italia", DOMAIN, "runs", "R", "var",
                            "a.webp")
    lst = _write_list(tmp_path / "delta.txt", [abs_path])
    with pytest.raises(RuntimeError, match="fuori scope"):
        P.read_changed_list(repo, lst, OUT, REGIONS, DOMAIN)
