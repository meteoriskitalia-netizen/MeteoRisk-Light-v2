# -*- coding: utf-8 -*-
"""Sintassi JavaScript degli script inline di `simple/index.html` (vista Simple).

Gemello di `test_html_js_syntax.py`, che valida SOLO `APP_FILE` (la Pro). La
Simple e' un secondo HTML pubblicato su Pages (`/simple/`) e non era coperta:
un apostrofo non escapato in un blocco inline aprirebbe la pagina con zero
funzioni definite, senza che nessun test Python lo veda.

Dalla Fase 3 controlla anche:
  - Leaflet LOCALE da `simple/vendor/leaflet/` (niente CDN unpkg/jsdelivr),
    licenza BSD-2-Clause inclusa;
  - Service Worker dedicato `simple/sw.js` (scope `./`, cache
    `mri-simple-2.1.3` allineata a `SIMPLE_SW_CACHE` in index.html), sintassi
    JS valida e pagina `simple/offline.html` presente.

Se `node` non e' nel PATH il test viene SALTATO (dichiarato), mai finto verde.
"""
import os
import re
import shutil
import subprocess
import tempfile

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SIMPLE_HTML = os.path.join(ROOT, "simple", "index.html")
SIMPLE_SW = os.path.join(ROOT, "simple", "sw.js")
SIMPLE_OFFLINE = os.path.join(ROOT, "simple", "offline.html")
VENDOR = os.path.join(ROOT, "simple", "vendor", "leaflet")


def _inline_scripts(html):
    return re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html,
                      re.S | re.I)


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def test_simple_file_exists():
    assert os.path.exists(SIMPLE_HTML), "simple/index.html mancante"


def test_simple_inline_scripts_are_valid_javascript():
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile: controllo sintassi JS non eseguibile")
    html = _read(SIMPLE_HTML)
    blocks = _inline_scripts(html)
    assert blocks, "nessun blocco <script> inline in simple/index.html"
    tmp = tempfile.mkdtemp(prefix="mri-simple-jscheck-")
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


def test_simple_uses_local_leaflet_vendor_no_cdn():
    html = _read(SIMPLE_HTML)
    # Leaflet 1.9.4 servito localmente (stessa origine): nessun CDN esterno.
    assert re.search(r'<link rel="stylesheet" href="vendor/leaflet/leaflet\.css">', html)
    assert re.search(r'<script src="vendor/leaflet/leaflet\.js"></script>', html)
    assert "unpkg.com" not in html, "riferimento residuo a unpkg (CDN)"
    assert "cdn.jsdelivr.net" not in html, "riferimento residuo a jsdelivr (CDN)"
    assert 'integrity="sha256-' not in html, "SRI residuo di un CDN"
    for name in ("leaflet.js", "leaflet.css", "LICENSE"):
        p = os.path.join(VENDOR, name)
        assert os.path.exists(p) and os.path.getsize(p) > 0, "manca simple/vendor/leaflet/%s" % name
    lic = _read(os.path.join(VENDOR, "LICENSE"))
    assert "BSD" in lic and "Redistribution and use in source and binary forms" in lic
    js = _read(os.path.join(VENDOR, "leaflet.js"))
    assert "Leaflet 1.9.4" in js[:400]


def test_simple_has_own_service_worker_and_cache_name():
    html = _read(SIMPLE_HTML)
    assert 'navigator.serviceWorker.register("sw.js", { scope: "./" })' in html
    sw = _read(SIMPLE_SW)
    m_html = re.search(r'SIMPLE_SW_CACHE = "([^"]+)"', html)
    m_sw = re.search(r"var CACHE_NAME = '([^']+)'", sw)
    assert m_html and m_sw, "cache name non dichiarato in index.html o sw.js"
    assert m_html.group(1) == m_sw.group(1) == "mri-simple-2.1.3"
    assert os.path.exists(SIMPLE_OFFLINE), "manca simple/offline.html"
    # Il SW di Simple non usa CDN e non elimina le cache della Pro.
    assert "unpkg" not in sw and "jsdelivr" not in sw
    assert "mri-simple-" in sw and "OWN_PREFIX" in sw
    for p in ("simple/sw.js", "simple/offline.html", "simple/index.html",
              "simple/vendor/leaflet/LICENSE"):
        raw = open(os.path.join(ROOT, p), "rb").read()
        assert not raw.startswith(b"\xef\xbb\xbf"), "BOM in %s" % p
        assert b"\r" not in raw, "CRLF in %s" % p
    node = shutil.which("node")
    if not node:
        pytest.skip("node non disponibile: node --check sw.js non eseguibile")
    proc = subprocess.run([node, "--check", SIMPLE_SW], capture_output=True, text=True)
    assert proc.returncode == 0, (proc.stderr or proc.stdout or "")[:600]
