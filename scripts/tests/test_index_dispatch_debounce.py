# -*- coding: utf-8 -*-
"""Test del DEBOUNCE del dispatch dell'index-builder (publisher, leva 3).

Il publisher scrive gia' index/timeline a ogni blocco; il dispatch all'index-builder
serve solo per la ricostruzione canonica. Se un run e' gia' in corso o in coda,
un secondo dispatch verrebbe cancellato dal successivo (un solo pending per
concurrency group): il controllo qui sotto lo salta.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FORECAST = os.path.abspath(os.path.join(HERE, "..", "forecast_v2"))
if FORECAST not in sys.path:
    sys.path.insert(0, FORECAST)

import publish_fm2_render_block as P  # noqa: E402


class FakeResp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status = status

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_busy_when_queued(monkeypatch):
    monkeypatch.setattr(P.urllib.request, "urlopen",
                        lambda *a, **k: FakeResp({"workflow_runs": [
                            {"id": 11, "status": "queued"}]}))
    assert P.index_builder_busy("owner/repo", "token") is True


def test_busy_when_in_progress(monkeypatch):
    monkeypatch.setattr(P.urllib.request, "urlopen",
                        lambda *a, **k: FakeResp({"workflow_runs": [
                            {"id": 12, "status": "in_progress"}]}))
    assert P.index_builder_busy("owner/repo", "token") is True


def test_free_when_all_completed(monkeypatch):
    monkeypatch.setattr(P.urllib.request, "urlopen",
                        lambda *a, **k: FakeResp({"workflow_runs": [
                            {"id": 13, "status": "completed"},
                            {"id": 12, "status": "completed"}]}))
    assert P.index_builder_busy("owner/repo", "token") is False


def test_fail_open_on_api_error(monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("offline")
    monkeypatch.setattr(P.urllib.request, "urlopen", boom)
    assert P.index_builder_busy("owner/repo", "token") is False


def test_dispatch_skipped_when_busy(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "token")
    monkeypatch.setattr(P, "index_builder_busy", lambda *a: True)
    posted = []

    def no_post(*args, **kwargs):
        posted.append(args)
        raise AssertionError("dispatch non deve partire se l'index-builder e' attivo")

    monkeypatch.setattr(P.urllib.request, "urlopen", no_post)
    P.dispatch_index("owner/repo")
    assert posted == []


def test_dispatch_sent_when_free(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "token")
    monkeypatch.setattr(P, "index_builder_busy", lambda *a: False)
    calls = []

    def fake_post(req, *args, **kwargs):
        calls.append(req)
        return FakeResp({}, status=204)

    monkeypatch.setattr(P.urllib.request, "urlopen", fake_post)
    P.dispatch_index("owner/repo")
    assert len(calls) == 1
    assert calls[0].method == "POST"
    assert "dispatches" in calls[0].full_url
