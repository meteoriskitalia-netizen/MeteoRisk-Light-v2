# -*- coding: utf-8 -*-
"""Sintassi JavaScript degli script inline di `mare/index.html` (dominio mare).

Gemello di `test_html_js_syntax.py` (Pro) e `test_simple_html_js_syntax.py`
(Simple): la pagina /mare/ e' la terza pagina pubblicata su Pages e ha due
blocchi inline (`mare-core` con le funzioni pure e `mare-app` con DOM/Leaflet).
Un apostrofo non escapato renderebbe l'intero blocco un SyntaxError senza che
nessun test Python lo veda. Se `node` non e' nel PATH il test viene SALTATO
(dichiarato), mai finto verde.
"""
import os
import re
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MARE_HTML = os.path.join(ROOT, "mare", "index.html")


def _inline_scripts(html):
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html,
                      re.S | re.I)


def test_mare_file_exists():
    assert os.path.exists(MARE_HTML), "mare/index.html mancante"


def test_mare_inline_scripts_are_valid_javascript():
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile: controllo sintassi JS non eseguibile")
    with open(MARE_HTML, "r", encoding="utf-8", errors="replace") as fh:
        html = fh.read()
    blocks = _inline_scripts(html)
    assert len(blocks) >= 2, "attesi 2 blocchi <script> inline (mare-core e mare-app)"
    tmp = tempfile.mkdtemp(prefix="mri-mare-jscheck-")
    failures = []
    for i, body in enumerate(blocks):
        path = os.path.join(tmp, "block_%02d.js" % i)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(body)
        proc = subprocess.run([node, "--check", path], capture_output=True, text=True)
        if proc.returncode != 0:
            failures.append((i, (proc.stderr or proc.stdout or "").strip()))
    assert not failures, "script inline con SyntaxError: %s" % (
        [(i, msg.splitlines()[:4]) for i, msg in failures],)


def test_mare_uses_local_leaflet_and_no_service_worker():
    with open(MARE_HTML, "r", encoding="utf-8", errors="replace") as fh:
        html = fh.read()
    # Leaflet LOCALE (niente CDN obbligatoria): path relativo a data/geography/leaflet.
    assert 'href="../data/geography/leaflet/leaflet.css"' in html
    assert 'src="../data/geography/leaflet/leaflet.js"' in html
    # Nessun altro script esterno.
    assert not re.search(r'<script[^>]+src="(https?:)?//', html)
    # La pagina non registra un Service Worker (dichiarato nel footer).
    assert "serviceWorker.register" not in html
    assert "non registra un Service Worker" in html
    # Link di ritorno all'app e disclaimer obbligatorio.
    assert 'href="../index.html"' in html
    assert "NON è un bollettino di allerta" in html
