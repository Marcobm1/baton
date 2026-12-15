"""TC-04: restart, manual approval and recovery through Huo's real routes."""

import threading
from contextlib import nullcontext
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from townhall import CallableAdapter, DemoAdapter, TownHallEngine

from test_townhall import _make_app, _wait
from test_townhall_updates import _config


def interrupted(service, cfg, *, demo=False, legacy=False):
    # Model a process exit after only two parallel replies were committed.
    original = TownHallEngine(DemoAdapter()).run(cfg)
    stub = replace(original, status="running", finished_at=0, conclusion=None, turns=original.turns[:2])
    service.store.save(stub)
    if not legacy:
        service.recovery.remember(stub.id, cfg, demo, "", "")
    assert service.recover_interrupted() == [stub.id]
    return service.store.get(stub.id)


@pytest.mark.parametrize("mode", ["council", "open_floor"])
def test_continue_from_saved_turns_without_repeating_calls(tmp_path, monkeypatch, mode):
    app = _make_app(tmp_path, monkeypatch)
    client = TestClient(app, follow_redirects=False)
    ctx = app.state.ctx
    svc = ctx.townhall
    cfg = replace(_config(), mode=mode, max_turns=4, debate_rounds=0)
    old = interrupted(svc, cfg)
    url = f"/townhall/{old.id}"
    assert "Reanudar debate" in client.get(url).text
    target = url + "/resume"
    form = {"csrf": ctx.csrf_token, "interrupted_at": old.finished_at}
    calls = []
    waiting, release = threading.Event(), threading.Event()

    def reply(req):
        calls.append((req.phase, req.round_num, req.participant.id))
        waiting.set()
        release.wait(10)
        return "ok"

    svc._custom_adapter = CallableAdapter(reply)
    assert client.post(target, data=form).status_code == 400
    form["approved"] = "1"
    assert client.post(target, data={**form, "csrf": "invalid"}).status_code == 403
    assert client.post(target, data={**form, "interrupted_at": 1}).status_code == 409
    with monkeypatch.context() as m:
        m.setattr(svc, "_admission", lambda: nullcontext(False))
        assert client.post(target, data=form).status_code == 503
    assert not calls and svc.store.get(old.id) == old
    try:
        assert client.post(target, data=form).status_code == 303
        assert waiting.wait(10)
        assert svc.active_count() == 1
        assert client.post(target, data=form).status_code == 409
    finally:
        release.set()
    _wait(lambda: svc.get_active(old.id).done)
    final = svc.store.get(old.id)
    assert final.status == "completed" and final.started_at == old.started_at
    assert final.turns[:2] == old.turns
    assert calls == [(t.phase, t.round_num, t.participant_id) for t in final.turns[2:]]
    assert len(calls) == (2 if mode == "council" else 3)
    assert client.post(target, data=form).status_code == 409


def test_old_sessions_and_removed_workspaces_cannot_resume(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    svc = app.state.ctx.townhall
    client = TestClient(app)
    for cfg, legacy in [(_config(), True), (replace(_config(), workspace=str(tmp_path)), False)]:
        old = interrupted(svc, cfg, legacy=legacy)
        url = f"/townhall/{old.id}"
        assert "Reanudar debate" not in client.get(url).text
        data = {"csrf": app.state.ctx.csrf_token, "interrupted_at": old.finished_at, "approved": "1"}
        assert client.post(url + "/resume", data=data).status_code == 409
        assert svc.store.get(old.id) == old


def test_demo_stays_offline_and_claim_is_exclusive(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    svc = app.state.ctx.townhall
    cfg = replace(_config(), isolate_workspace=False)
    old = interrupted(svc, cfg, demo=True)
    calls = []
    svc._custom_adapter = CallableAdapter(lambda req: calls.append(req) or "real call")
    svc.resume_session(old.id, old.finished_at, approved=True, workspaces=set())
    _wait(lambda: svc.get_active(old.id).done)
    assert not calls and svc.store.get(old.id).status == "completed"
    with pytest.raises(ValueError):
        svc.recovery.claim(old.id, old.finished_at)


def test_saved_turns_stream_once_without_votes_or_synthesis(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch)
    svc = app.state.ctx.townhall
    sid = svc.start_session(replace(_config(), guest_pool=["guest-x", "guest-y"]), demo=True)
    live = svc.get_active(sid)
    _wait(lambda: live.done)
    replies = [e["payload"] for e in live.events if e["type"] == "turn_saved"]
    record = svc.store.get(sid)
    assert len(replies) == len([t for t in record.turns if t.phase in ("independent", "debate")])
    assert replies and all(r["phase"] in ("independent", "debate") for r in replies)
    assert all(r["content"] for r in replies)
    assert live.events[-1]["type"] == "session_completed"
