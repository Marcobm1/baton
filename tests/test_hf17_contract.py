"""HF-17. Check the decision boundary directly without relying on disabled buttons."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
import json
from urllib.parse import urlsplit

import pytest

from hf04_server import pilot_server
from hf16_fixture import LiveReplay
from hf17_fixture import DecisionReplay


_A = "/api/pilot-decisions/pilot-a"
_B = "/api/pilot-decisions/pilot-b"


def _request(base, path, *, data=None, headers=None, raw=None):
    url = urlsplit(base)
    assert url.hostname == "127.0.0.1"
    with closing(HTTPConnection(url.hostname, url.port, timeout=10)) as client:
        body = json.dumps(data) if data is not None else raw
        client.request("GET" if body is None else "POST", path, body=body, headers=headers or {})
        with client.getresponse() as response:
            return response.status, response.headers, response.read()


def _read(base, path=_A):
    status, headers, raw = _request(base, path)
    assert status == 200 and "no-store" in headers["Cache-Control"]
    return json.loads(raw)


def _act(view, kind, **payload):
    ident = next((c["id"] for c in view["cards"] if c["kind"] == kind), view["chat"])
    return {"chat": view["chat"], "revision": view["revision"], "kind": kind, "id": ident, "payload": payload}


def _post(base, view, body, path=_A, **overrides):
    headers = {"Content-Type": "application/json", "X-Baton-CSRF": view["csrf"], "Origin": base, **overrides}
    status, _, raw = _request(base, path, data=body, headers=headers)
    if status == 200:
        assert json.loads(raw) == {"ok": True}
    return status


@pytest.fixture
def workspace(tmp_path):
    live = LiveReplay()
    decisions = DecisionReplay(write=True)
    with pilot_server(tmp_path, live=live, decisions=decisions) as base:
        chat = live.start("pilot-a")
        decisions.seed("pilot-a", ["permission", "question", "plan", "worker"])
        yield base, live, decisions, chat


def test_decisions_are_opt_in_and_only_the_rehearsal_accepts_a_post(tmp_path):
    with pilot_server(tmp_path, live=LiveReplay()) as base:
        assert "X-Huo-Pilot-Decisions" not in _request(base, "/api/chat-threads")[1]
        assert _request(base, _A)[0] == _request(base, _A, data={})[0] == 404

    live, decisions = LiveReplay(), DecisionReplay()
    decisions.seed("pilot-a", ["question"])
    chat = live.start("pilot-a")
    with pilot_server(tmp_path, live=live, decisions=decisions) as base:
        _, headers, _ = _request(base, "/api/chat-threads")
        assert headers["X-Huo-Pilot-Live"] == headers["X-Huo-Pilot-Decisions"] == "1"
        assert _request(base, _B)[0] == 404
        for path in ("/api/agents", f"/api/agents/{chat}/prompt", f"/api/agents/{chat}/permission",
                     f"/api/agents/{chat}/cancel", "/tasks/pilot-review/plan"):
            assert _request(base, path, data={})[0] in (404, 405)
        view = _read(base)
        assert not view["write"]
        assert _post(base, view, _act(view, "question", skip=True)) == 403
        assert _read(base) == view


def test_guard_and_device_are_checked_again_even_with_the_original_snapshot(workspace):
    base, _, decisions, _ = workspace
    view = _read(base)
    approval = _act(view, "permission", allow=True)
    assert _request(base, _A, data=approval)[0] == 403
    assert _post(base, view, approval, **{"X-Baton-CSRF": "invalid"}) == 403
    assert _post(base, view, approval, Origin="https://invalid.example") == 403
    assert _post(base, view, approval, Origin="https://invalid.example", **{"X-Forwarded-Host": "invalid.example"}) == 403
    assert _post(base, view, approval, **{"Content-Type": "text/plain"}) == 400
    assert _post(base, view, approval, path=_A + "?write=true") == 400
    assert _post(base, view, approval, Host="invalid.example") == 400
    assert _post(base, view, {**approval, "write": True}) == 400
    assert _post(base, view, {**approval, "revision": True}) == 400
    assert _post(base, view, {**approval, "payload": []}) == 400
    headers = {"Content-Type": "application/json", "X-Baton-CSRF": view["csrf"]}
    for raw in (b"{", b"[]", b" " * 32_769):
        assert _request(base, _A, raw=raw, headers=headers)[0] == 400
    assert _read(base) == view
    decisions.write = False
    for kind in ("permission", "question", "plan", "worker", "mode", "asks", "goal", "cancel"):
        assert _post(base, view, _act(view, kind)) == 403
    assert _read(base) == {**view, "write": False}
    assert not decisions.accepted


def test_cards_are_bound_to_their_session_thread_turn_and_revision(workspace):
    base, live, decisions, chat = workspace
    live.start("pilot-b")
    decisions.seed("pilot-b", ["permission"])
    view, other = _read(base), _read(base, _B)
    approval = _act(view, "permission", allow=True)
    assert _post(base, view, approval, path=_B) == 409
    assert _post(base, other, {**approval, "chat": other["chat"]}, path=_B) == 409
    assert _post(base, view, {**approval, "revision": view["revision"] + 1}) == 409
    assert _post(base, view, {**approval, "kind": "question"}) == 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _post(base, view, approval), range(2)))
    assert sorted(results) == [200, 409] and decisions.accepted == [approval]
    assert _post(base, view, _act(view, "question", skip=True)) == 409
    assert _read(base, _B) == other
    current = _read(base)
    assert current["revision"] > view["revision"] and len(current["cards"]) == 3
    live.finish(chat)
    live.resume(chat)
    assert _post(base, view, _act(view, "cancel")) == 409
    assert _post(base, current, _act(current, "question", skip=True)) == 409
    resumed = _read(base)
    assert resumed["busy"] and not resumed["cards"] and resumed["revision"] > current["revision"]
    decisions.seed("pilot-a", ["permission"])
    replacement = live.restart(chat)
    assert _post(base, resumed, _act(resumed, "cancel")) == 409
    new = _read(base)
    assert new["chat"] == replacement and not new["cards"]
    decisions.seed("pilot-a", ["plan"])
    assert _post(base, new, _act(new, "cancel")) == 200
    live.restart(replacement, active=False)
    assert _request(base, _A)[0] == 404
    assert _post(base, resumed, _act(resumed, "cancel")) == 409


def test_permission_choices_and_question_validation(workspace):
    base, _, decisions, _ = workspace
    view = _read(base)
    for payload in ({"allow": "yes"}, {"allow": True, "always": "invented"}, {"allow": False, "always": "edits"}):
        assert _post(base, view, _act(view, "permission", **payload)) == 400
    for answers in ([], [{"choices": []}], [{"choices": ["TV"]}], [{"choices": ["Phone", "Desktop"]}],
                    [{"choices": ["Phone"], "other": "both"}], [{"attached": ["unexpected"]}]):
        assert _post(base, view, _act(view, "question", answers=answers)) == 400
    question = _act(view, "question", answers=[{"choices": ["Phone"]}])
    assert _post(base, view, {**question, "kind": "permission", "payload": {"allow": True}}) == 409
    assert not decisions.accepted
    assert _post(base, view, question) == 200
    view = _read(base)
    assert _post(base, view, _act(view, "permission", allow=False, note="Skip this command")) == 200
    decisions.seed("pilot-a", ["permission", "question"])
    view = _read(base)
    offer = view["cards"][0]["offer"]["id"]
    assert _post(base, view, _act(view, "permission", allow=True, always=offer)) == 200
    decisions.seed("pilot-a", ["permission", "question"])
    view = _read(base)
    assert [c["kind"] for c in view["cards"]] == ["question"]
    assert _post(base, view, _act(view, "question", answers=[{"other": "Tablet"}])) == 200
    decisions.seed("pilot-a", ["question"])
    view = _read(base)
    assert _post(base, view, _act(view, "question", skip=True)) == 200


def test_plan_round_and_worker_cannot_be_substituted(workspace):
    base, _, decisions, _ = workspace
    view = _read(base)
    assert _post(base, view, _act(view, "plan", action="approve", round=1)) == 409
    assert _post(base, view, _act(view, "plan", action="change", round=2, note="  ")) == 400
    assert _post(base, view, _act(view, "worker", action="change")) == 400
    assert _post(base, view, _act(view, "worker", action="approve", agent="codex", model="Astra")) == 400
    assert _post(base, view, _act(view, "worker", action="approve", agent="local", model="unknown")) == 400
    assert _read(base) == view
    for plan, worker in (("change", "change"), ("approve", "approve"), ("cancel", "deny")):
        decisions.seed("pilot-a", ["plan", "worker"])
        view = _read(base)
        assert _post(base, view, _act(view, "plan", action=plan, round=2, note="Check tablet size")) == 200
        view = _read(base)
        choices = view["cards"][0]["choices"]
        assert {c["agent"] for c in choices} == {"opencode", "local"}
        fields = {"change": {"note": "Check tablet size"}, "approve": {**choices[0], "give_result": True}, "deny": {}}
        assert _post(base, view, _act(view, "worker", action=worker, **fields[worker])) == 200
        assert not _read(base)["cards"]


def test_mode_and_level_follow_the_live_session(workspace):
    base, live, _, chat = workspace
    view = _read(base)
    assert view["mode"] == "confirm" and view["levels"] == ["each", "edits"]
    assert _post(base, view, _act(view, "mode", mode="full")) == 409
    assert _post(base, view, _act(view, "asks", level="auto")) == 400
    assert _post(base, view, _act(view, "asks", level="edits")) == 200
    assert _read(base)["level"] == "edits"
    live.finish(chat)
    view = _read(base)
    assert _post(base, view, _act(view, "mode", mode="host", open_web=True)) == 400
    assert _post(base, view, _act(view, "mode", mode="host")) == 200
    view = _read(base)
    assert view["mode"] == "host" and "auto" in view["levels"]
    assert _post(base, view, _act(view, "asks", level="auto")) == 200
    view = _read(base)
    assert _post(base, view, _act(view, "mode", mode="full")) == 200
    view = _read(base)
    assert view["level"] == "each" and view["levels"] == []
    assert _post(base, view, _act(view, "asks", level="each")) == 400


def test_stop_closes_the_turn_even_after_a_concurrent_answer_and_keeps_partial_text(workspace):
    base, live, _, chat = workspace
    live.emit(chat, "text", text="Partial answer")
    for action, paused in (("pause", True), ("resume", False), ("stop", None)):
        view = _read(base)
        assert _post(base, view, _act(view, "goal", action=action)) == 200
        updated = _read(base)
        assert updated["busy"]
        assert (updated["goal"]["paused"] if updated["goal"] else None) is paused
    view = _read(base)
    assert _post(base, view, _act(view, "goal", action="resume")) == 409
    assert _post(base, view, _act(view, "permission", allow=True)) == 200
    stop = _act(view, "cancel")
    assert _post(base, view, {**stop, "payload": {"workers": True}}) == 400
    assert _post(base, view, stop) == 200
    assert _post(base, view, stop) == 409
    idle = _read(base)
    assert not idle["busy"] and not idle["cards"]
    assert _read(base, "/api/chat-threads/pilot-a")["messages"][-1]["content"] == "Partial answer"
