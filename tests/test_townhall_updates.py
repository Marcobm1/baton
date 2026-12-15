"""GN-91: self-updates and restarts wait for Town Hall sessions, and a restart
that cut one anyway marks it interrupted instead of "running" forever."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from townhall import CallableAdapter, SessionConfig, SessionRecord, TownHallStore

from baton.task_store import UpdateInProgress
from baton.townhall_bridge import INTERRUPTED, INTERRUPTED_ERROR, TownHallService, build_core_participants
from test_queue import _runner
from test_townhall import NOON, _make_app, _schedule, _Slow, _wait


def _config(topic="Should we ship?"):
    return SessionConfig(topic=topic, participants=build_core_participants(), guest_pool=[])


@pytest.fixture
def bound(tmp_path):
    """A Town Hall service tied to a real runner, as `create_app` ties them."""
    _, runner = _runner(tmp_path, {}, tmp_path / "gates")
    slow = _Slow()
    svc = TownHallService(tmp_path / "svc", adapter=CallableAdapter(slow))
    svc.bind_updates(runner)
    yield svc, runner, slow
    slow.release.set()
    svc.stop_all()


def test_an_update_waits_for_a_running_session(bound):
    svc, runner, slow = bound
    woken = []
    svc.on_session_end = lambda: woken.append(True)
    sid = svc.start_session(_config())
    assert not runner.reserve_update()          # the session counts as busy
    slow.release.set()
    # The session is marked done just before the hook runs, in the session's thread: wait for the hook.
    _wait(lambda: woken == [True])              # the app wakes a waiting update here
    assert svc.get_active(sid).done
    assert runner.reserve_update()
    runner.release_update()


def test_no_session_starts_while_an_update_is_reserved(bound):
    svc, runner, _ = bound
    assert runner.reserve_update()
    with pytest.raises(UpdateInProgress):
        svc.start_session(_config())
    # Nothing half-started: not counted, not saved as running.
    assert svc.active_count() == 0
    assert svc.store.list_sessions() == []
    runner.release_update()
    assert svc.start_session(_config())


def test_a_due_schedule_starts_after_the_update(bound):
    svc, runner, _ = bound
    spec = _schedule(svc)
    assert runner.reserve_update()
    assert svc.tick_schedules(now_dt=NOON) == []
    # Not marked as run, so the next tick after the update starts it.
    assert not svc.store.get_schedule(spec.id).last_session_id
    with pytest.raises(UpdateInProgress):
        svc.trigger_schedule_now(spec.id)
    runner.release_update()
    assert len(svc.tick_schedules(now_dt=NOON)) == 1


def test_a_restart_marks_cut_sessions_interrupted(tmp_path):
    first = TownHallService(tmp_path / "svc", adapter=CallableAdapter(_Slow()))
    sid = first.start_session(_config("Cut short"))
    _wait(lambda: first.get_active(sid).events)
    done = SessionRecord(id="done1", topic="Old", mode="council", status="completed",
                         workspace="", language="en", participants=[], started_at=1.0, finished_at=2.0)
    first.store.save(done)
    # The process dies here: its thread never saves an outcome. A new Baton starts.
    second = TownHallService(tmp_path / "svc")
    assert second.recover_interrupted() == [sid]
    rec = second.store.get(sid)
    assert rec.status == INTERRUPTED and rec.error == INTERRUPTED_ERROR and rec.finished_at
    assert second.store.get("done1").status == "completed"
    assert second.recover_interrupted() == []   # once is enough
    first.stop_all()


def test_a_session_still_running_in_this_process_is_left_alone(bound):
    svc, _, _ = bound
    sid = svc.start_session(_config())
    assert svc.recover_interrupted() == []
    assert svc.store.get(sid).status == "running"


def test_the_app_marks_cut_sessions_and_refuses_new_ones_during_an_update(tmp_path, monkeypatch):
    TownHallStore(tmp_path / "data" / "townhall.sqlite3").save(SessionRecord(
        id="cut123", topic="Cut by an update", mode="council", status="running", workspace="",
        language="es", participants=build_core_participants(), started_at=time.time()))
    app = _make_app(tmp_path, monkeypatch, lang="es")
    client = TestClient(app, follow_redirects=False)
    ctx = app.state.ctx

    assert client.get("/api/townhall/cut123").json()["status"] == INTERRUPTED
    page = client.get("/townhall/cut123").text
    assert "Interrumpida" in page and "se detuvo mientras esta sesión" in page
    assert "/townhall/cut123/cancel" not in page             # nothing left to cancel
    events = client.get("/api/townhall/cut123/events").text
    assert "session_interrupted" in events

    assert ctx.runner.reserve_update()
    resp = client.post("/townhall", data={
        "csrf": ctx.csrf_token, "topic": "During the update", "folder": "u/demo",
        "mode": "council", "rounds": "1", "max_seconds": "60", "moderator": "claude",
        "guest_scope": "go", "demo_mode": "1",
    })
    assert resp.status_code == 503
    assert [s["id"] for s in ctx.townhall.store.list_sessions()] == ["cut123"]
    ctx.runner.release_update()



@pytest.mark.parametrize("failure", ["none", "terminal", "persistent"])
def test_publish_only_after_durable_terminal_save(tmp_path, monkeypatch, failure):
    import threading

    waiting, release = threading.Event(), threading.Event()
    notices = []
    svc = TownHallService(tmp_path, adapter=CallableAdapter(lambda req: "valid"),
                          on_finished=lambda rec, name: notices.append(rec.status))
    save = svc.store.save

    def delayed(record):
        if record.status == "completed":
            waiting.set()
            assert release.wait(10)
            if failure != "none":
                raise OSError("disk full")
        if record.status == "failed" and failure == "persistent":
            raise OSError("disk full")
        save(record)

    monkeypatch.setattr(svc.store, "save", delayed)
    sid = svc.start_session(_config())
    try:
        assert waiting.wait(10)
        live = svc.get_active(sid)
        assert not live.done and svc.active_count() == 1
        assert svc.store.get(sid).status == "running"
        assert not notices and not any(e["type"] == "session_completed" for e in live.events)
    finally:
        release.set()
    _wait(lambda: live.done)
    final = svc.store.get(sid)
    assert final.turns
    if failure == "persistent":
        assert live.events[-1]["type"] == "storage_error"
        assert final.status == "running" and not notices
        assert TownHallService(tmp_path).recover_interrupted() == [sid]
        assert svc.store.get(sid).turns == final.turns
    else:
        expected = "completed" if failure == "none" else "failed"
        _wait(lambda: notices)
        assert notices == [expected]
        assert final.status == expected and live.events[-1]["type"] == "session_" + expected
        assert sum(e["type"] in ("session_failed", "session_completed") for e in live.events) == 1


def test_partial_draft_and_retry_only_with_fresh_consent(tmp_path, monkeypatch):
    from baton.townhall_bridge import townhall_task_draft

    app = _make_app(tmp_path, monkeypatch)
    svc = app.state.ctx.townhall
    client = TestClient(app, follow_redirects=False)
    calls = []

    def respond(req):
        calls.append(req.phase)
        if req.phase == "synthesis" and calls.count("synthesis") == 1:
            raise RuntimeError("offline")
        return "position " + req.participant.id if req.phase != "synthesis" else "Final answer"

    svc._custom_adapter = CallableAdapter(respond)
    sid = svc.start_session(_config())
    _wait(lambda: svc.get_active(sid).done)
    old = svc.store.get(sid)
    assert old.partial and old.synthesis_failed
    draft = townhall_task_draft(old, lang="es")["details"]
    assert "Resultado parcial" in draft and "Conclusión del consejo" not in draft
    for p in old.participants:
        assert "position " + p.id in draft
    url = f"/townhall/{sid}"
    page = client.get(url).text
    assert "Resultado parcial" in page and "Reintentar solo la síntesis" in page
    retry = url + "/retry-synthesis"
    form = {"csrf": app.state.ctx.csrf_token, "expected_turns": len(old.turns)}
    before = len(calls)
    assert client.post(retry, data=form).status_code == 400
    form["approved"] = "1"
    assert client.post(retry, data={**form, "csrf": "bad"}).status_code == 403
    assert client.post(retry, data=form).status_code == 303
    assert client.post(retry, data=form).status_code == 409
    assert calls[before:] == ["synthesis"]
    final = svc.store.get(sid)
    assert not final.partial and final.turns[:-1] == old.turns
    assert "Final answer" in client.get(url).text


def test_cancel_is_visible_only_after_commit(tmp_path, monkeypatch):
    import threading

    waiting, release = threading.Event(), threading.Event()
    svc = TownHallService(tmp_path, adapter=CallableAdapter(_Slow()))
    save = svc.store.save

    def delayed(record):
        if record.status == "cancelled":
            waiting.set()
            assert release.wait(10)
        save(record)

    monkeypatch.setattr(svc.store, "save", delayed)
    sid = svc.start_session(_config())
    live = svc.get_active(sid)
    try:
        assert svc.cancel_session(sid)
        assert waiting.wait(10)
        assert not live.done and svc.store.get(sid).status == "running"
        assert not any(e["type"] == "session_cancelled" for e in live.events)
    finally:
        release.set()
    _wait(lambda: live.done)
    assert svc.store.get(sid).status == "cancelled"
    assert live.events[-1]["type"] == "session_cancelled"
