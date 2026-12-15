"""TC-06/07/09: page boundaries, stream sharing and refresh failure recovery."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from test_orchestration import create, make_app
from test_townhall import _make_app

from baton import orchestration, quotas


def test_independent_history_and_targeted_status(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    client = TestClient(app, follow_redirects=False)
    ctx = app.state.ctx
    store = ctx.townhall.store
    with store._connect() as db:
        db.executemany(
            "INSERT INTO sessions(id,topic,mode,status,started_at,participants_json) "
            "VALUES (?,?,'council','running',?,'[]')",
            [(str(i), f"Question {i}", i) for i in range(1000)],
        )
    ids = {create(client, ctx, goal=f"Goal {i}") for i in range(9)}
    first = client.get("/townhall").text
    second = client.get("/townhall?sp=6&op=2").text
    assert first.count("data-th-session=") == 6
    assert 'data-th-session="969"' in second and 'data-th-session="969"' not in first
    assert "?sp=7&amp;op=2#th-history" in second and "?sp=6&amp;op=1#orchestrations" in second
    assert first.count("orch-list-goal") == 8 and second.count("orch-list-goal") == 1
    assert all((oid in first) != (oid in second) for oid in ids)
    assert client.get("/townhall?op=0").status_code == 400
    assert client.get("/townhall?sp=bad").status_code == 400
    monkeypatch.setattr(store, "list_schedules", Mock(side_effect=AssertionError))
    monkeypatch.setattr(store, "list_sessions", Mock(side_effect=AssertionError))
    response = client.get("/api/townhall/status?ids=969,999,969")
    assert response.json() == {"statuses": {"969": "running", "999": "running"}}
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/api/townhall/status?ids=,").status_code == 400


def test_shared_stream_cursor_expires_and_retries(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    oid = create(TestClient(app, follow_redirects=False), ctx)
    service = ctx.orchestration
    clock = Mock(return_value=1)
    monkeypatch.setattr(orchestration, "time", SimpleNamespace(monotonic=clock))
    poll = Mock(wraps=service.journal.poll)
    monkeypatch.setattr(service.journal, "poll", poll)
    first = service.stream_poll(oid, 0)
    assert first[0] and service.stream_poll(oid, 0) == first
    assert poll.call_count == 1
    service.stream_poll(oid, 1)
    assert poll.call_count == 2
    clock.return_value = 2
    poll.side_effect = OSError
    with pytest.raises(OSError):
        service.stream_poll(oid, 0)
    poll.side_effect = None
    assert service.stream_poll(oid, 0) == first
    assert poll.call_count == 4


def test_catalog_cache_does_not_freeze_quota_or_errors(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    client = TestClient(app)
    ctx = app.state.ctx
    agents = Mock(wraps=ctx.runner.agents_available)
    monkeypatch.setattr(ctx.runner, "agents_available", agents)
    window = dict(provider="codex", age_s=3600, source="local", left=25, kind="5h")
    readings = Mock(return_value=[window])
    monkeypatch.setattr(quotas, "all_windows", readings)
    assert "dato antiguo" in client.get("/townhall").text
    window["age_s"] = 10
    assert "dato antiguo" not in client.get("/townhall").text
    assert readings.call_count == 2 and agents.call_count == 1
    ctx.townhall_catalog = (ctx.townhall_catalog[0] - 31, *ctx.townhall_catalog[1:])
    agents.side_effect = readings.side_effect = OSError
    html = client.get("/townhall").text
    assert ctx.t["th_catalog_error"] in html and ctx.t["th_quota_error"] in html
    agents.side_effect = readings.side_effect = None
    assert ctx.t["th_catalog_error"] not in client.get("/townhall").text
    assert agents.call_count == 3
