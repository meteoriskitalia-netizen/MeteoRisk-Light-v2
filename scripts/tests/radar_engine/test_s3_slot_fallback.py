#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-29 — Fallback di discovery dello slot SRI/VMI/SRT1 dal bucket webp
DPC quando findLastProductByType e' stale o in errore (misurato 28-29/12:
ancora ferma a 2026-12-28T10:10Z; cache-buster &_= e downloadProduct per gli
slot successivi -> Akamai 503).

Il bucket webp DPC non consente ListObjectsV2 (403 AccessDenied su 4 origin,
misurato): la discovery usa HEAD sul tile deterministico
<PROD>/<YYYY>/<MM>/<DD>/<HHMM>/6/34/23/<file>.webp (200 = slot pubblicato,
Last-Modified = verifica; 403/404 = assente).

Copre:
  - discover_latest_slot_via_s3: slot trovato entro la finestra; casi vuoti /
    malformati; Last-Modified invalido (anteriore allo slot) rifiutato;
    prodotto non supportato; limite max_age;
  - probe_tile_slot: 403 singolo origin (assente, nessun failover), failover
    su errore rete con parsing Last-Modified, header malformato -> None,
    tutti gli origin in errore -> SourceError;
  - get_latest_product: HTTP stale -> fallback S3 con source/reason;
    HTTP ok -> nessun probe S3; HTTP stale/503 + S3 vuoto -> errore combinato;
  - nowcast_frame.latest_sri_slot_ms: HTTP stale -> fallback S3; HTTP ok ->
    nessun fallback; entrambi falliti -> errore combinato;
  - gate --gate-only: fallback S3 -> needed=true new_sri_slot;
  - gate inline in .github/workflows/nowcast-frame.yml: compila e, eseguito
    con rete finta (HTTP stale + S3 200), produce needed=true senza fail-open.
"""

import datetime as dt
import io
import json
import os
import re
import sys
import textwrap
import time
import urllib.error

import pytest

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(os.path.dirname(_TESTS_DIR))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from radar_engine import models          # noqa: E402
from radar_engine import nowcast_frame as nfrm  # noqa: E402
from radar_engine import source_dpc      # noqa: E402

NOW = 1_798_568_400_000          # 2026-12-29T18:20:00Z (multiplo di 300000)
STEP = 300_000
STALE = NOW - 20 * 86400 * 1000  # 20 giorni prima


def _payload(ts, product="SRI"):
    return {"lastProducts": [{"productType": product, "time": ts,
                              "period": "PT5M"}]}


class _Resp(object):
    def __init__(self, raw=b"", headers=None, status=200):
        self._raw = raw
        self.headers = headers or {}
        self.status = status

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _FakeProbe(object):
    """Simula il bucket webp: 200 solo per gli slot in `found`."""

    def __init__(self, found, lm_delta_ms=7 * 60_000):
        # found: {slot_ms: last_modified_ms | None} ; lm_delta per default
        self.found = dict(found)
        self.lm_delta_ms = lm_delta_ms
        self.calls = []

    def __call__(self, slot_ms, product="SRI", **kwargs):
        self.calls.append((int(slot_ms), product))
        if int(slot_ms) in self.found:
            lm = self.found[int(slot_ms)]
            if lm == "default":
                lm = int(slot_ms) + self.lm_delta_ms
            return {"found": True, "status": 200, "origin": "https://s3.invalid",
                    "url": "https://s3.invalid/%d.webp" % slot_ms,
                    "last_modified_ms": lm}
        return {"found": False, "status": 403, "origin": "https://s3.invalid",
                "url": "https://s3.invalid/%d.webp" % slot_ms,
                "last_modified_ms": None}


# ---------------------------------------------------------------------------
# discover_latest_slot_via_s3 / s3_tile_path
# ---------------------------------------------------------------------------
def test_s3_tile_path_format():
    assert source_dpc.s3_tile_path("SRI", NOW) == \
        "SRI/2026/12/29/1820/6/34/23/sri.webp"
    assert source_dpc.s3_tile_path("VMI", NOW).endswith("/vmi.webp")
    assert source_dpc.s3_tile_path("SRT1", NOW).endswith("/srt1.webp")


def test_discover_latest_slot_finds_recent_slot():
    found = NOW - 2 * STEP
    probe = _FakeProbe({found: "default"})
    disc = source_dpc.discover_latest_slot_via_s3(
        "SRI", now_ms=NOW, probe=probe)
    assert disc["time_ms"] == found
    assert disc["period_s"] == 300
    assert disc["source"] == "s3_tile_probe"
    assert disc["probes"] == 3
    assert disc["last_modified_ms"] == found + 7 * 60_000
    assert disc["slot_age_min"] == 10.0
    assert [c[0] for c in probe.calls] == [NOW, NOW - STEP, NOW - 2 * STEP]
    assert all(c[1] == "SRI" for c in probe.calls)


def test_discover_latest_slot_empty_and_malformed_raises():
    # nessuno slot trovato (tutti 403): 24 probe nella finestra di 120'
    probe = _FakeProbe({})
    with pytest.raises(models.SourceError) as exc:
        source_dpc.discover_latest_slot_via_s3("SRI", now_ms=NOW, probe=probe)
    assert str(exc.value).startswith("s3_fallback_no_fresh_slot:SRI probes=24")
    assert len(probe.calls) == 24

    # risultati malformati (None / dict vuoto) = assenti, mai un crash
    calls = []

    def _weird(slot_ms, **kwargs):
        calls.append(slot_ms)
        return None if len(calls) == 1 else {}

    with pytest.raises(models.SourceError):
        source_dpc.discover_latest_slot_via_s3("SRI", now_ms=NOW,
                                               probe=_weird, max_probes=2)
    assert len(calls) == 2


def test_discover_latest_slot_accepts_missing_last_modified_header():
    found = NOW - STEP
    probe = _FakeProbe({found: None})       # header assente/vuoto
    disc = source_dpc.discover_latest_slot_via_s3(
        "SRI", now_ms=NOW, probe=probe)
    assert disc["time_ms"] == found
    assert disc["last_modified_ms"] is None


def test_discover_latest_slot_rejects_last_modified_before_slot():
    bad = NOW
    good = NOW - STEP
    probe = _FakeProbe({bad: bad - 10 * 60_000, good: "default"})
    disc = source_dpc.discover_latest_slot_via_s3(
        "SRI", now_ms=NOW, probe=probe)
    assert disc["time_ms"] == good
    assert disc["probes"] == 2


def test_discover_latest_slot_rejects_if_all_last_modified_invalid():
    probe = _FakeProbe({NOW: NOW - 10 * 60_000})
    with pytest.raises(models.SourceError) as exc:
        source_dpc.discover_latest_slot_via_s3(
            "SRI", now_ms=NOW, probe=probe, max_probes=1)
    assert "last_modified_before_slot" in str(exc.value)


def test_discover_latest_slot_max_age_window():
    probe = _FakeProbe({})
    with pytest.raises(models.SourceError):
        source_dpc.discover_latest_slot_via_s3(
            "SRI", now_ms=NOW, probe=probe, max_age_min=10.0)
    # 0, 5, 10 min dentro la finestra (10 non e' > 10); 15 min fuori
    assert [c[0] for c in probe.calls] == [NOW, NOW - STEP, NOW - 2 * STEP]


def test_discover_latest_slot_unsupported_product():
    with pytest.raises(models.SourceError) as exc:
        source_dpc.discover_latest_slot_via_s3(
            "CAPPI_2", now_ms=NOW, probe=_FakeProbe({}))
    assert str(exc.value).startswith("s3_fallback_unsupported_product:CAPPI_2")


# ---------------------------------------------------------------------------
# probe_tile_slot (HEAD sul tile)
# ---------------------------------------------------------------------------
def test_probe_tile_slot_403_is_absent_single_origin(monkeypatch):
    calls = []

    def _fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", _fake_urlopen)
    res = source_dpc.probe_tile_slot(NOW, "SRI")
    assert res["found"] is False
    assert res["status"] == 403
    assert len(calls) == 1          # 403 e' del bucket: nessun failover
    assert "/SRI/2026/12/29/1820/6/34/23/sri.webp" in calls[0]


def test_probe_tile_slot_failover_and_last_modified(monkeypatch):
    calls = []

    def _fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise urllib.error.URLError("rete")
        assert req.get_method() == "HEAD"
        return _Resp(headers={"Last-Modified": "Tue, 29 Dec 2026 18:22:24 GMT"})

    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", _fake_urlopen)
    res = source_dpc.probe_tile_slot(NOW, "SRI")
    assert res["found"] is True
    assert res["status"] == 200
    assert res["origin"] == source_dpc.S3_TILE_ORIGINS[1]
    assert len(calls) == 2
    want = int(dt.datetime(2026, 12, 29, 18, 22, 24,
                           tzinfo=dt.timezone.utc).timestamp() * 1000)
    assert res["last_modified_ms"] == want


def test_probe_tile_slot_malformed_last_modified_is_none(monkeypatch):
    def _fake_urlopen(req, timeout=None):
        return _Resp(headers={"Last-Modified": "non-una-data"})

    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", _fake_urlopen)
    res = source_dpc.probe_tile_slot(NOW, "SRI")
    assert res["found"] is True
    assert res["last_modified_ms"] is None


def test_probe_tile_slot_all_origins_network_error_raises(monkeypatch):
    def _fake_urlopen(req, timeout=None):
        raise urllib.error.URLError("giu")

    monkeypatch.setattr(source_dpc.urllib.request, "urlopen", _fake_urlopen)
    with pytest.raises(models.SourceError) as exc:
        source_dpc.probe_tile_slot(NOW, "SRI")
    assert str(exc.value).startswith("s3_probe_network:URLError")


# ---------------------------------------------------------------------------
# get_latest_product: HTTP primaria, S3 fallback
# ---------------------------------------------------------------------------
def test_get_latest_product_http_stale_uses_s3_fallback(monkeypatch, capsys):
    http_calls = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        http_calls.append(url)
        return _payload(STALE)

    found = NOW - 2 * STEP
    probe = _FakeProbe({found: "default"})
    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc, "probe_tile_slot", probe)
    info = source_dpc.get_latest_product(
        "SRI", now_ms=NOW, retries=2, retry_wait_s=0, sleeper=lambda *_: None)
    assert info.time_ms == found
    assert info.period_s == 300
    assert info.source == "s3_tile_probe"
    assert info.http_fallback_reason == "http_stale"
    assert info.s3_probes == 3
    assert info.s3_last_modified_ms == found + 7 * 60_000
    assert len(http_calls) == 2
    out = capsys.readouterr().out
    assert "source: s3_tile_probe" in out
    assert "reason: http_stale" in out


def test_get_latest_product_http_ok_skips_s3_probe(monkeypatch):
    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        return _payload(NOW - 60_000)

    def _must_not_probe(*a, **k):
        raise AssertionError("probe S3 non deve essere chiamato con HTTP fresco")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc, "probe_tile_slot", _must_not_probe)
    info = source_dpc.get_latest_product(
        "SRI", now_ms=NOW, retries=3, retry_wait_s=0, sleeper=lambda *_: None)
    assert info.time_ms == NOW - 60_000
    assert info.source == "http_findLastProductByType"
    assert info.http_fallback_reason is None


def test_get_latest_product_stale_and_s3_empty_raises_combined(monkeypatch):
    monkeypatch.setattr(source_dpc, "_http_json",
                        lambda *a, **k: _payload(STALE))
    probe = _FakeProbe({})
    monkeypatch.setattr(source_dpc, "probe_tile_slot", probe)
    with pytest.raises(models.SourceError) as exc:
        source_dpc.get_latest_product("SRI", now_ms=NOW, retries=2,
                                      retry_wait_s=0,
                                      sleeper=lambda *_: None)
    msg = str(exc.value)
    assert msg.startswith("stale_latest_product:")
    assert "s3_fallback:s3_fallback_no_fresh_slot:SRI probes=24" in msg
    assert len(probe.calls) == 24


def test_get_latest_product_http_503_and_s3_empty_mentions_both(monkeypatch):
    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        raise models.SourceError("http_503")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc, "probe_tile_slot", _FakeProbe({}))
    with pytest.raises(models.SourceError) as exc:
        source_dpc.get_latest_product("SRI", now_ms=NOW, retries=2,
                                      retry_wait_s=0,
                                      sleeper=lambda *_: None)
    msg = str(exc.value)
    assert msg.startswith("http_503")
    assert "s3_fallback:s3_fallback_no_fresh_slot" in msg


def test_get_latest_product_stale_then_503_preserves_both_reasons(monkeypatch):
    calls = []

    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        calls.append(url)
        if len(calls) == 1:
            return _payload(STALE)
        raise models.SourceError("http_503")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc, "probe_tile_slot", _FakeProbe({}))
    with pytest.raises(models.SourceError) as exc:
        source_dpc.get_latest_product("SRI", now_ms=NOW, retries=2,
                                      retry_wait_s=0,
                                      sleeper=lambda *_: None)
    msg = str(exc.value)
    assert msg.startswith("stale_latest_product:")
    assert "http_503" in msg
    assert "s3_fallback:" in msg


def test_get_latest_product_s3_fallback_unsupported_for_cappi(monkeypatch):
    def fake_http_json(url, timeout_s, headers=None, method="GET", body=None):
        raise models.SourceError("http_503")

    def _must_not_probe(*a, **k):
        raise AssertionError("probe S3 non deve partire per CAPPI_2 (auto)")

    monkeypatch.setattr(source_dpc, "_http_json", fake_http_json)
    monkeypatch.setattr(source_dpc, "probe_tile_slot", _must_not_probe)
    # default (s3_fallback=None): il fallback vale solo per SRI/VMI/SRT1
    with pytest.raises(models.SourceError) as exc:
        source_dpc.get_latest_product("CAPPI_2", now_ms=NOW, retries=1,
                                      retry_wait_s=0, sleeper=lambda *_: None)
    assert str(exc.value) == "http_503"
    # forzato: il fallback dichiara il prodotto non supportato
    with pytest.raises(models.SourceError) as exc:
        source_dpc.get_latest_product("CAPPI_2", now_ms=NOW, retries=1,
                                      retry_wait_s=0, sleeper=lambda *_: None,
                                      s3_fallback=True)
    msg = str(exc.value)
    assert msg.startswith("http_503")
    assert "s3_fallback_unsupported_product:CAPPI_2" in msg


# ---------------------------------------------------------------------------
# nowcast_frame.latest_sri_slot_ms / gate
# ---------------------------------------------------------------------------
def _stale_urlopen_factory(calls):
    def _fake_urlopen(req, timeout=None):
        calls.append(req.full_url)
        return _Resp(json.dumps(_payload(STALE)).encode("utf-8"))
    return _fake_urlopen


def test_nowcast_latest_sri_slot_http_stale_uses_s3(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(nfrm.urllib.request, "urlopen",
                        _stale_urlopen_factory(calls))
    seen = {}

    def _fake_s3(now_ms, max_age_min=120.0):
        seen["now_ms"] = now_ms
        seen["max_age_min"] = max_age_min
        return {"time_ms": NOW - 2 * STEP, "period_s": 300,
                "source": "s3_tile_probe", "probes": 3,
                "last_modified_ms": NOW - 2 * STEP + 7 * 60_000}

    monkeypatch.setattr(nfrm, "_discover_sri_slot_via_s3", _fake_s3)
    got = nfrm.latest_sri_slot_ms(now_ms=NOW, retry_wait_s=0)
    assert got == NOW - 2 * STEP
    assert len(calls) == 3
    assert seen == {"now_ms": NOW, "max_age_min": 120.0}
    assert "source: s3_tile_probe" in capsys.readouterr().out


def test_nowcast_latest_sri_slot_http_ok_skips_s3(monkeypatch):
    def _fake_urlopen(req, timeout=None):
        return _Resp(json.dumps(_payload(NOW - 60_000)).encode("utf-8"))

    def _must_not_call(*a, **k):
        raise AssertionError("fallback S3 non deve essere chiamato con HTTP ok")

    monkeypatch.setattr(nfrm.urllib.request, "urlopen", _fake_urlopen)
    monkeypatch.setattr(nfrm, "_discover_sri_slot_via_s3", _must_not_call)
    assert nfrm.latest_sri_slot_ms(now_ms=NOW, retry_wait_s=0) == NOW - 60_000


def test_nowcast_latest_sri_slot_stale_and_s3_error_raises_combined(monkeypatch):
    calls = []
    monkeypatch.setattr(nfrm.urllib.request, "urlopen",
                        _stale_urlopen_factory(calls))

    def _s3_boom(*a, **k):
        raise models.SourceError("s3_fallback_no_fresh_slot:SRI probes=24")

    monkeypatch.setattr(nfrm, "_discover_sri_slot_via_s3", _s3_boom)
    with pytest.raises(ValueError) as exc:
        nfrm.latest_sri_slot_ms(now_ms=NOW, retry_wait_s=0)
    msg = str(exc.value)
    assert "stale_latest_product" in msg
    assert "s3_fallback:s3_fallback_no_fresh_slot:SRI probes=24" in msg
    assert len(calls) == 3


def test_gate_only_stale_http_s3_fallback_new_slot(tmp_path, monkeypatch):
    out = tmp_path / "out"
    out.mkdir()
    path = out / "nowcast.json"
    path.write_text(json.dumps({
        "available": True, "source_slot": "2026-12-28T09:55:00Z"}),
        encoding="utf-8")
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    calls = []
    monkeypatch.setattr(nfrm.urllib.request, "urlopen",
                        _stale_urlopen_factory(calls))
    monkeypatch.setattr(nfrm, "_discover_sri_slot_via_s3",
                        lambda *a, **k: {"time_ms": NOW - 2 * STEP,
                                         "period_s": 300, "probes": 3,
                                         "last_modified_ms": None})
    assert nfrm.main(["--gate-only", "--nowcast-json", str(path)]) == 0
    vals = _read_kv(gh)
    assert vals["needed"] == "true"
    assert vals["gate_reason"] == "new_sri_slot"
    assert vals["latest_sri_slot"] == nfrm.iso_from_ms(NOW - 2 * STEP)
    assert vals["published_source_slot"] == "2026-12-28T09:55:00Z"


def _read_kv(path):
    vals = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if "=" in line:
                k, v = line.split("=", 1)
                vals[k] = v
    return vals


# ---------------------------------------------------------------------------
# gate inline nel workflow nowcast-frame.yml
# ---------------------------------------------------------------------------
def _workflow_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(_TESTS_DIR)))
    return os.path.join(root, ".github", "workflows", "nowcast-frame.yml")


def _extract_inline_gate_script():
    with open(_workflow_path(), encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"python3 - <<'PY'\n(.*?)\n\s*PY\s*\n", text, re.S)
    assert m, "blocco gate inline non trovato in nowcast-frame.yml"
    return textwrap.dedent(m.group(1))


def test_workflow_inline_gate_compiles_and_has_s3_fallback():
    script = _extract_inline_gate_script()
    compile(script, "nowcast-frame-gate", "exec")
    assert "findLastProductByType?type=SRI" in script
    assert "method=\"HEAD\"" in script
    assert "SRI/%04d/%02d/%02d/%02d%02d/6/34/23/sri.webp" in script
    assert "source: s3_tile_probe" in script
    assert "s3_fallback:" in script
    # stessi 4 origin del modulo (nessuna divergenza silenziosa)
    for origin in source_dpc.S3_TILE_ORIGINS:
        assert origin in script


def _run_inline_gate(monkeypatch, tmp_path, urlopen_fake):
    script = _extract_inline_gate_script()
    gh = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    monkeypatch.setenv("GITHUB_REPOSITORY",
                       "meteoriskitalia-netizen/MeteoRisk-Light-v2")
    monkeypatch.setenv("GH_TOKEN", "")
    monkeypatch.setattr(time, "time", lambda: NOW / 1000.0)
    monkeypatch.setattr(time, "sleep", lambda *_: None)
    monkeypatch.setattr("urllib.request.urlopen", urlopen_fake)
    ns = {"__name__": "__main__"}
    exec(compile(script, "nowcast-frame-gate", "exec"), ns)
    return _read_kv(gh)


def _gate_fake_urlopen(published, http_mode, s3_found_slot, s3_last_modified):
    calls = []

    def _fake(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        calls.append(url)
        if "api.github.com" in url:
            body = json.dumps(published).encode("utf-8")
            return _Resp(body)
        if "radar-api.protezionecivile.it" in url:
            if http_mode == "stale":
                return _Resp(json.dumps(_payload(STALE)).encode("utf-8"))
            if http_mode == "503":
                raise urllib.error.HTTPError(url, 503, "Service Unavailable",
                                             {}, None)
            return _Resp(json.dumps(_payload(NOW - 60_000)).encode("utf-8"))
        if "s3-prod-dpc-radar-webp-cache" in url or "s3.eu-south-1" in url:
            assert req.get_method() == "HEAD"
            m = re.search(r"/(\d{4})/(\d{2})/(\d{2})/(\d{2})(\d{2})/6/34/23/sri\.webp$", url)
            assert m, url
            slot = int(dt.datetime(int(m.group(1)), int(m.group(2)),
                                   int(m.group(3)), int(m.group(4)),
                                   int(m.group(5)), tzinfo=dt.timezone.utc)
                       .timestamp() * 1000)
            if s3_found_slot is not None and slot == s3_found_slot:
                return _Resp(headers={"Last-Modified": s3_last_modified})
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
        raise AssertionError("URL inatteso nel gate: " + url)

    return _fake, calls


def test_inline_gate_http_stale_s3_finds_slot(tmp_path, monkeypatch, capsys):
    published = {"available": True, "source_slot": "2026-12-28T09:55:00Z"}
    found = NOW - 2 * STEP
    lm = "Tue, 29 Dec 2026 18:17:19 GMT"
    fake, calls = _gate_fake_urlopen(published, "stale", found, lm)
    vals = _run_inline_gate(monkeypatch, tmp_path, fake)
    assert vals["needed"] == "true"
    assert vals["reason"] == "new_sri_slot"
    out = capsys.readouterr().out
    assert "source: s3_tile_probe" in out
    assert "reason: http_stale" in out
    s3_calls = [u for u in calls if "sri.webp" in u]
    assert len(s3_calls) == 3
    assert s3_calls[0].endswith("/2026/12/29/1820/6/34/23/sri.webp")


def test_inline_gate_http_fresh_never_probes_s3(tmp_path, monkeypatch):
    published = {"available": True, "source_slot": "2026-12-28T09:55:00Z"}
    fake, calls = _gate_fake_urlopen(published, "fresh", None, None)
    vals = _run_inline_gate(monkeypatch, tmp_path, fake)
    # HTTP fresco (NOW-60s) vs pubblicato 28/12 -> new_sri_slot, nessun HEAD
    assert vals["needed"] == "true"
    assert vals["reason"] == "new_sri_slot"
    assert not [u for u in calls if "sri.webp" in u]


def test_inline_gate_both_fail_fail_open(tmp_path, monkeypatch, capsys):
    published = {"available": True, "source_slot": "2026-12-28T09:55:00Z"}
    fake, calls = _gate_fake_urlopen(published, "503", None, None)
    vals = _run_inline_gate(monkeypatch, tmp_path, fake)
    assert vals["needed"] == "true"          # fail-open
    assert vals["reason"].startswith("gate_error:")
    out = capsys.readouterr().out
    assert "s3_fallback:" in out
    assert "503" in out
