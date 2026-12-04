#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contratto statico del workflow radar per l'asset della maschera (1.3.0.95).

Il PNG `data/radar/nowcast_coverage_mask.png` deve essere:
  1) nella lista ESPLICITA di `git add` del job che committa i derivati radar;
  2) servito da Pages: il build copia TUTTA `data/radar`, senza allowlist.

Non e' un test di rete: e' il controllo che il file prodotto dal motore non
resti fuori dal commit (il difetto della 1.3.0.94 era proprio un payload che
puntava a un asset mai pubblicato).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "radar-engine.yml"


def _text():
    return WORKFLOW.read_text(encoding="utf-8")


def test_mask_is_in_the_explicit_git_add_list():
    text = _text()
    m = re.search(r"for f in ([\s\S]*?); do\s*\n\s*"
                  r"if \[ -f \"data/radar/\$f\" \]; then git add", text)
    assert m, "blocco `for f in ... git add data/radar/$f` non trovato"
    names = m.group(1).replace("\\", " ").split()
    assert "nowcast.json" in names
    assert "nowcast_coverage_mask.png" in names, names
    # Il loop antepone `data/radar/`: il nome non deve essere un path assoluto.
    assert not any(n.startswith("data/") for n in names)


def test_pages_build_copies_the_whole_radar_directory():
    text = _text()
    assert "cp -R data/radar _site/data/radar" in text
