# -*- coding: utf-8 -*-
"""Test guardrail rate limit (E#10) e merge helper (2026-12-20)."""
import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2]
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import common  # noqa: E402
from radar_engine.phase2 import environment  # noqa: E402


def test_common_usage_has_http_429_and_environment_fields(tmp_path, monkeypatch):
    p = tmp_path / "api_usage.json"
    p.write_text(json.dumps({"days": {}}), encoding="utf-8")
    monkeypatch.setattr(common, "API_USAGE_JSON", p)
    monkeypatch.setattr(common, "_API_USAGE_PENDING", {})
    monkeypatch.setattr(common, "_API_USAGE_PENDING_N", 0)
    common.record_api_usage(requests=3, successful=2, failed=1,
                            environment=2, http_429=1, day="2099-01-01")
    u = common.usage_today("2099-01-01")
    assert u["requests"] == 3
    assert u["environment_requests"] == 2
    assert u["http_429"] == 1
    st = json.loads(p.read_text(encoding="utf-8"))
    assert st["days"]["2099-01-01"]["http_429"] == 1
    assert st["days"]["2099-01-01"]["environment_requests"] == 2


def test_environment_http_json_counts_requests_success_and_429(monkeypatch):
    environment.reset_usage_counters()

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"{}"

    monkeypatch.setattr(environment.urllib.request, "urlopen", lambda *a, **k: _Resp())
    assert environment._http_json("https://example.invalid/x") == {}
    c = environment.usage_counters()
    assert c == {"requests": 1, "successful": 1, "failed": 0, "http_429": 0}

    def _boom(*a, **k):
        raise environment.urllib.error.HTTPError("https://example.invalid/x", 429, "Too Many", {}, None)

    monkeypatch.setattr(environment.urllib.request, "urlopen", _boom)
    with pytest.raises(environment.EnvironmentFetchError):
        environment._http_json("https://example.invalid/x")
    c = environment.usage_counters()
    assert c["requests"] == 2
    assert c["failed"] == 1
    assert c["http_429"] == 1
    environment.reset_usage_counters()


def test_merge_api_usage_takes_max_per_day(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("merge_api_usage", SCRIPTS / "state" / "merge_api_usage.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    other = {"days": {"2026-12-20": {"requests": 10, "http_429": 0}},
             "last_update": "2026-12-20T10:00:00+00:00",
             "api_usage_guardrails": {"daily_safety_ceiling": 10000}}
    current = {"days": {"2026-12-20": {"requests": 7, "http_429": 2, "environment_requests": 2}},
               "last_update": "2026-12-20T10:05:00+00:00"}
    m = mod.merge_usage(other, current)
    assert m["days"]["2026-12-20"]["requests"] == 10
    assert m["days"]["2026-12-20"]["http_429"] == 2
    assert m["days"]["2026-12-20"]["environment_requests"] == 2
    assert m["last_update"] == "2026-12-20T10:05:00+00:00"
    assert m["api_usage_guardrails"]["daily_safety_ceiling"] == 10000


def test_merge_predictions_register_applies_30_day_rotation(tmp_path):
    import importlib.util
    import datetime as dt
    spec = importlib.util.spec_from_file_location(
        "merge_predictions_register", SCRIPTS / "state" / "merge_predictions_register.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    now = dt.datetime(2026, 12, 20, 12, 0, tzinfo=dt.timezone.utc)
    old = json.dumps({"ts": "2026-10-23T21:00:00Z", "cell_id": "old"})
    mid = json.dumps({"ts": "2026-12-10T10:00:00Z", "cell_id": "mid"})
    new = json.dumps({"ts": "2026-12-20T11:00:00Z", "cell_id": "new"})
    main_p = tmp_path / "main.jsonl"
    cur_p = tmp_path / "cur.jsonl"
    main_p.write_text("\n".join([old, mid]) + "\n", encoding="utf-8")
    cur_p.write_text("\n".join([old, mid, new]) + "\n", encoding="utf-8")
    rep = mod.merge_register(str(main_p), str(cur_p), 30, now=now)
    assert rep["dropped_old"] == 1
    assert rep["kept"] == 2
    assert rep["changed"] is True
    lines = cur_p.read_text(encoding="utf-8").splitlines()
    assert lines == [mid, new]
    rep2 = mod.merge_register(str(main_p), str(cur_p), 30, now=now)
    assert rep2["changed"] is False
