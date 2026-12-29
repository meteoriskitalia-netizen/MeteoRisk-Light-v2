#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-28 — Resilienza API DPC: cache stale di findLastProductByType e
retry del download.

MISURATO il 24-27/12/2026: l'API DPC (dietro Akamai) ha restituito in ~38%
dei run di radar-engine un timestamp FERMO a giorni prima
(2026-12-14T21:10Z per VMI, 2026-12-15T06:00Z per SRI). Il motore pianificava
18 slot su quell'ancora vecchia e usciva rc 4; il gate nowcast diceva
needed=false e il nowcast restava fermo ~18 min.

Copre:
  - get_latest_product: ancora stale -> retry con no-cache + cache-buster
    `&_=`; se resta stale solleva SourceError (non inventa lo slot);
  - get_latest_product: 5xx transitorio -> retry; risposta fresca -> ok;
  - download_product: POST 5xx -> nuovo POST; GET fallito (HTTP 403) -> nuovo
    POST con NUOVA URL pre-firmata; 404 non viene ritentato;
  - messaggio d'errore download con status HTTP (http_403).

2026-12-29: il fallback S3 (bucket webp DPC) e i casi HTTP stale/503 + S3
sono coperti in test_s3_slot_fallback.py; qui il percorso HTTP puro si isola
con s3_fallback=False dove serve.
"""
import json
import os
import sys
import urllib.error

import pytest

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(os.path.dirname(_TESTS_DIR))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from radar_engine import models          # noqa: E402
from radar_engine import source_dpc      # noqa: E402

NOW = 1_798_411_500_000        # 2026-12-27T22:45:00Z
STALE = 1_797_282_600_000      # 2026-12-14T21:10:00Z (valore stale osservato)
STEP = 300_000


def _payload(ts, product="VMI"):
    return {"lastProducts": [{"productType": product, "time": ts,
                              "period": "PT5M"}]}


class _Resp(object):
    def __init__(self, raw):
        self._raw = raw

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# ---------------------------------------------------------------------------
# get_latest_product
# ---------------------------------------------------------------------------
def test_get_latest_product_retries_stale_with_cache_buster(monkeypatch):
    calls = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        calls.append({"url": url, "headers": dict(headers or {}),
                      "method": method})
        return _payload(STALE if len(calls) == 1 else NOW)

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    sleeps = []
    info = source_dpc.get_latest_product(
        "VMI", now_ms=NOW + STEP, retries=3, retry_wait_s=0.5,
        sleeper=sleeps.append)
    assert info.time_ms == NOW
    assert len(calls) == 2
    assert calls[0]["url"].endswith("/findLastProductByType?type=VMI")
    assert "&_=" not in calls[0]["url"]
    assert "&_=" in calls[1]["url"]
    for c in calls:
        assert c["headers"].get("Cache-Control") == "no-cache"
        assert c["headers"].get("Pragma") == "no-cache"
        assert c["method"] == "GET"
    assert sleeps == [0.5]


def test_get_latest_product_all_stale_raises_source_error(monkeypatch):
    calls = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        calls.append(url)
        return _payload(STALE)

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    # 2026-12-29: il fallback S3 e' attivo di default per SRI/VMI/SRT1; qui si
    # isola il solo percorso HTTP (il fallback ha i suoi test dedicati).
    with pytest.raises(models.SourceError) as exc:
        source_dpc.get_latest_product("VMI", now_ms=NOW,
                                      retries=3, retry_wait_s=0,
                                      sleeper=lambda *_: None,
                                      s3_fallback=False)
    msg = str(exc.value)
    assert msg.startswith("stale_latest_product:")
    assert "2026-12-14T21:10:00Z" in msg
    assert len(calls) == 3


def test_get_latest_product_retries_transient_5xx_then_ok(monkeypatch):
    calls = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        calls.append(url)
        if len(calls) == 1:
            raise models.SourceError("http_503")
        return _payload(NOW - STEP)

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    info = source_dpc.get_latest_product(
        "SRI", now_ms=NOW, retries=3, retry_wait_s=0,
        sleeper=lambda *_: None)
    assert info.time_ms == NOW - STEP
    assert info.period_s == 300
    assert len(calls) == 2


def test_get_latest_product_fresh_first_try_single_call(monkeypatch):
    calls = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        calls.append(url)
        return _payload(NOW - 60_000)

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    info = source_dpc.get_latest_product(
        "VMI", now_ms=NOW, retries=3, retry_wait_s=5,
        sleeper=lambda *_: (_ for _ in ()).throw(AssertionError("sleep")))
    assert info.time_ms == NOW - 60_000
    assert len(calls) == 1


def test_get_latest_product_max_age_zero_disables_check(monkeypatch):
    monkeypatch.setattr(source_dpc, "_http_json",
                        lambda *a, **k: _payload(STALE))
    info = source_dpc.get_latest_product(
        "VMI", now_ms=NOW, max_age_min=0, retries=3, retry_wait_s=0,
        sleeper=lambda *_: None)
    assert info.time_ms == STALE


# ---------------------------------------------------------------------------
# download_product
# ---------------------------------------------------------------------------
def test_download_product_retries_post_5xx_then_ok(monkeypatch):
    posts = []
    gets = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        posts.append(body)
        if len(posts) == 1:
            raise models.SourceError("http_503")
        return {"url": "https://s3.invalid/VMI/a.tif?X-Amz=1",
                "key": "VMI/27-12-2026-22-45.tif"}

    def fake_urlopen(req, timeout=None):
        gets.append(req.full_url)
        return _Resp(b"II*\x00payload")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", fake_urlopen)
    probe = models.ProductInfo("VMI", NOW, 300)
    key, content = source_dpc.download_product(
        probe, retries=2, retry_wait_s=0, sleeper=lambda *_: None)
    assert key == "VMI/27-12-2026-22-45.tif"
    assert content.startswith(b"II*")
    assert len(posts) == 2 and len(gets) == 1


def test_download_product_get_http_error_renegotiates_new_url(monkeypatch):
    posts = []
    gets = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        posts.append(int((body or {}).get("productDate") or 0))
        return {"url": "https://s3.invalid/VMI/a.tif?attempt=%d" % len(posts),
                "key": "VMI/27-12-2026-22-45.tif"}

    def fake_urlopen(req, timeout=None):
        gets.append(req.full_url)
        if len(gets) == 1:
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
        return _Resp(b"II*\x00ok")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", fake_urlopen)
    probe = models.ProductInfo("VMI", NOW, 300)
    key, content = source_dpc.download_product(
        probe, retries=2, retry_wait_s=0, sleeper=lambda *_: None)
    assert content == b"II*\x00ok"
    assert len(posts) == 2            # nuovo POST -> NUOVA URL pre-firmata
    assert len(gets) == 2
    assert gets[0] != gets[1]


def test_download_product_get_status_in_error_message(monkeypatch):
    monkeypatch.setattr(
        source_dpc, "_http_json",
        lambda *a, **k: {"url": "https://s3.invalid/x.tif",
                         "key": "VMI/27-12-2026-22-45.tif"})

    def fake_urlopen(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", fake_urlopen)
    probe = models.ProductInfo("VMI", NOW, 300)
    with pytest.raises(models.SourceError) as exc:
        source_dpc.download_product(probe, retries=1, retry_wait_s=0,
                                    sleeper=lambda *_: None)
    assert str(exc.value) == "download_failed:http_403"


def test_download_product_404_post_not_retried(monkeypatch):
    posts = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        posts.append(1)
        raise models.SourceError("not_found")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    probe = models.ProductInfo("VMI", NOW, 300)
    with pytest.raises(models.SourceError) as exc:
        source_dpc.download_product(probe, retries=2, retry_wait_s=0,
                                    sleeper=lambda *_: None)
    assert str(exc.value) == "not_found"
    assert len(posts) == 1
