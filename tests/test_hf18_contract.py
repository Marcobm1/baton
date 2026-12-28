"""HF-18. Drive actual loopback requests without launching an agent or updating SQLite."""

from concurrent.futures import ThreadPoolExecutor
from itertools import count
import json
from uuid import UUID

import pytest

from hf04_server import pilot_server
from hf16_fixture import LiveReplay
from hf18_fixture import TurnReplay
from test_hf17_contract import _request


_A = "/api/pilot-turns/pilot-a"
_B = "/api/pilot-turns/pilot-b"
_LIST = "/api/chat-threads"
_MARKS = count(1)


def _get(base, path):
    status, headers, raw = _request(base, path)
    assert status == 200 and "no-store" in headers["Cache-Control"]
    return json.loads(raw)


def _body(view, action, text="", target=""):
    return {"once": str(UUID(int=next(_MARKS), version=4)), "revision": view["revision"],
            "action": action, "text": text, "target": target}


def _post(base, view, body, *, path=_A, **overrides):
    status, _, raw = _request(base, path, data=body, headers={
        "Origin": base, "X-Baton-CSRF": view["csrf"], "Content-Type": "application/json", **overrides,
    })
    if status == 200:
        assert json.loads(raw) == {"ok": True, "once": body["once"]}
    return status


def _perform(base, action, text="", target="", *, path=_A):
    view = _get(base, path)
    endpoint = path + "/local" if target == "local" else path
    assert _post(base, view, _body(view, action, text, target), path=endpoint) == 200
    updated = _get(base, path)
    assert updated["revision"] > view["revision"]
    return updated


def _tail(base, thread="pilot-a"):
    return [m["content"] for m in _get(base, f"{_LIST}/{thread}")["messages"]]


@pytest.fixture
def workspace(tmp_path):
    live = LiveReplay()
    turns = TurnReplay(write=True)
    with pilot_server(tmp_path, live=live, turns=turns) as base:
        yield base, live, turns


def test_separate_test_capability_defaults_to_read_only(tmp_path):
    with pilot_server(tmp_path, live=LiveReplay()) as base:
        assert "X-Huo-Pilot-Turns" not in _request(base, _LIST)[1]
        assert _request(base, _A)[0] == _request(base, _A, data={})[0] == 404
    with pilot_server(tmp_path, live=LiveReplay(), turns=TurnReplay()) as base:
        _, headers, _ = _request(base, _LIST)
        assert headers["X-Huo-Pilot-Live"] == headers["X-Huo-Pilot-Turns"] == "1"
        assert "X-Huo-Pilot-Decisions" not in headers
        assert _request(base, "/api/pilot-turns/pilot-empty")[0] == 404
        for path in ("/api/agents", "/api/chat-threads/pilot-a/messages", "/api/agents/replay-1/prompt",
                     "/api/chat-threads/pilot-a/fork", "/api/chat/local"):
            assert _request(base, path, data={})[0] in (404, 405)
        view = _get(base, _A)
        assert not view["write"]
        assert _post(base, view, _body(view, "send", "Hello")) == 403
        assert _post(base, view, _body(view, "send", "Hi", "local"), path=_A + "/local") == 403


def test_guard_origin_envelope_and_selected_transport_are_enforced(workspace):
    base, _, turns = workspace
    view = _get(base, _A)
    send = _body(view, "send", "Draft")
    assert _request(base, _A, data=send)[0] == 403
    assert _post(base, view, send, **{"X-Baton-CSRF": "invalid"}) == 403
    assert _post(base, view, send, Origin="https://invalid.example") == 403
    assert _post(base, view, send, **{"Content-Type": "text/plain"}) == 400
    assert _post(base, view, send, path=_A + "?write=true") == 400
    assert _post(base, view, send, path=_A + "/local") == 400
    for changes in ({"action": "execute"}, {"target": "local"}, {"target": "host"}, {"once": "invalid"},
                    {"once": None}, {"revision": True}, {"mode": "host"}, {"agent": "codex"}, {"text": "  "},
                    {"text": "x" * 8001}, {"text": []}, {"text": "\ud800"}, {"folder": "somewhere"}):
        assert _post(base, view, {**send, **changes}) == 400
    assert _get(base, _A) == view and not turns.accepted


def test_two_tabs_lost_ack_and_stale_stop_are_bound_to_the_original_intent(workspace):
    base, _, turns = workspace
    before = _get(base, _A)
    send = _body(before, "send", "Exactly one")
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: _post(base, before, send), range(2)))
    assert statuses == [200, 200]
    assert _post(base, before, {**send, "text": "Different"}) == 409
    assert _post(base, before, _body(before, "send", "Another intent")) == 409
    busy = _get(base, _A)
    assert busy["busy"] and busy["canSteer"]
    turns.finish("pilot-a", "First answer")
    _perform(base, "send", "Second turn")
    assert _post(base, before, send) == 200
    assert _post(base, busy, _body(busy, "stop")) == 409
    assert _get(base, _A)["busy"] and not _get(base, _B)["busy"]
    assert _tail(base)[-3:] == ["Exactly one", "First answer", "Second turn"]
    assert [entry["text"] for entry in turns.accepted] == ["Exactly one", "Second turn"]
    turns.write = False
    assert _post(base, before, send) == 403


@pytest.mark.parametrize("field,value", [("host", True), ("worktree", False), ("write", False)])
def test_host_worktree_and_device_authority_are_rechecked_before_launch(workspace, field, value):
    base, _, turns = workspace
    view = _get(base, _A)
    setattr(turns, field, value)
    assert _post(base, view, _body(view, "send", "Hello")) == 403
    assert _post(base, view, _body(view, "send", "Hello", "local"), path=_A + "/local") == 403
    assert _post(base, view, _body(view, "helper", "Help")) == 403
    assert _post(base, view, _body(view, "fork")) == 403
    assert not turns.accepted and not _get(base, _A)["busy"]


def test_failed_launch_leaves_the_same_draft_retryable(workspace):
    base, _, turns = workspace
    original = _tail(base)
    view = _get(base, _A)
    send = _body(view, "send", "Keep draft")
    turns.fail_next = True
    assert _post(base, view, send) == 503
    assert _tail(base) == original and _get(base, _A) == view and not turns.accepted
    assert _post(base, view, send) == 200
    assert _tail(base).count("Keep draft") == 1
    assert turns.accepted == [send]


def test_normal_completion_advances_fifo_and_stop_holds_the_rest(workspace):
    base, live, turns = workspace
    first = _perform(base, "send", "First")
    _perform(base, "queue", "Second")
    _perform(base, "queue", "Third")
    waiting = _perform(base, "queue", "Fourth")
    assert [q["text"] for q in waiting["queue"]] == ["Second", "Third", "Fourth"]
    assert _tail(base)[-1] == "First"
    turns.finish("pilot-a", "First answer")
    second = _get(base, _A)
    assert second["chat"] != first["chat"] and second["busy"]
    assert second["queue"] == waiting["queue"][1:]
    live.emit(second["chat"], "text", text="Partial")
    stopped = _perform(base, "stop")
    assert not stopped["busy"] and stopped["canResume"] and stopped["queue"] == second["queue"]
    assert _tail(base)[-3:] == ["First answer", "Second", "Partial"]
    resumed = _perform(base, "resume")
    assert resumed["busy"] and not resumed["canResume"]
    turns.finish("pilot-a", "Continued")
    assert not _get(base, _A)["busy"] and _tail(base)[-1] == "Continued"
    third, fourth = stopped["queue"]
    assert _perform(base, "remove", target=fourth["id"])["queue"] == [third]
    now = _perform(base, "now", target=third["id"])
    assert now["busy"] and now["queue"] == []
    assert _tail(base)[-3:] == ["Partial", "Continued", "Third"]


def test_steer_and_send_now_follow_the_running_agent(workspace):
    base, _, _ = workspace
    first = _perform(base, "send", "Start")
    assert _perform(base, "steer", "Adjust")["chat"] == first["chat"]
    queued = _perform(base, "queue", "Another adjustment")
    steered = _perform(base, "now", target=queued["queue"][0]["id"])
    assert steered["chat"] == first["chat"] and not steered["queue"]
    assert _tail(base)[-3:] == ["Start", "Adjust", "Another adjustment"]
    other = _perform(base, "send", "Different agent", path=_B)
    assert not other["canSteer"]
    assert _post(base, other, _body(other, "steer", "Refuse"), path=_B) == 409
    queued = _perform(base, "queue", "Interrupt", path=_B)
    next_turn = _perform(base, "now", target=queued["queue"][0]["id"], path=_B)
    assert next_turn["busy"] and next_turn["chat"] != other["chat"] and not next_turn["queue"]
    assert _tail(base, "pilot-b")[-2:] == ["Different agent", "Interrupt"]


def test_helpers_and_local_completion_stay_separate(workspace):
    base, _, turns = workspace
    first = _perform(base, "send", "Local job", "local")
    assert first["agent"] == "local" and first["owner"] == "codex" and not first["canSteer"]
    helper = _perform(base, "helper", "Look up references")
    assert helper["chat"] == first["chat"] and len(helper["helpers"]) == 1
    assert _tail(base)[-1] == "Local job"
    ident = helper["helpers"][0]["id"]
    other = _get(base, _B)
    assert _post(base, other, _body(other, "stopHelper", target=ident), path=_B) == 409
    finished = _perform(base, "stopHelper", target=ident)
    assert finished["helpers"] == [] and finished["busy"]
    turns.finish("pilot-a", "Local answer")
    next_turn = _perform(base, "send", "Back to the branch agent")
    assert next_turn["agent"] == "codex" and next_turn["canSteer"]
    assert _tail(base)[-3:] == ["Local job", "Local answer", "Back to the branch agent"]


def test_fork_rewind_handoff_and_switch_preserve_the_original_history(workspace):
    base, _, turns = workspace
    first = _perform(base, "send", "Something to keep")
    assert not first["canFork"] and not first["canRewind"]
    assert _post(base, first, _body(first, "rewind")) == 409
    turns.finish("pilot-a", "Final answer")
    original = _get(base, _LIST + "/pilot-a")
    forked = _perform(base, "fork")
    assert forked["branch"] != "main" and not forked["busy"]
    assert _get(base, _LIST + "/pilot-a")["messages"] == original["messages"]
    _perform(base, "send", "Fork only")
    turns.finish("pilot-a", "Fork answer")
    rewound = _perform(base, "rewind")
    assert _tail(base)[-1] == "Final answer"
    assert _post(base, rewound, _body(rewound, "handoff", "Note", "codex")) == 400
    assert _post(base, rewound, _body(rewound, "handoff", "X" * 2001, "claude-code")) == 400
    handoff = _perform(base, "handoff", "Reviewed note", "claude-code")
    assert handoff["owner"] == handoff["agent"] == "claude-code" and not handoff["busy"]
    assert not handoff["canFork"]
    assert [b["action"] for b in handoff["branches"]] == ["fork", "rewind", "handoff"]
    assert _tail(base) == ["Reviewed note"]
    item = _get(base, _LIST + "/pilot-a")["messages"][0]
    assert not _get(base, _LIST + f"/pilot-a/messages?before={item['id']}")["messages"]
    old = original["messages"][0]["id"]
    assert _request(base, _LIST + f"/pilot-a/messages?before={old}")[0] == 404
    _perform(base, "switch", target=forked["branch"])
    assert _tail(base)[-2:] == ["Fork only", "Fork answer"]
    _perform(base, "switch", target="main")
    restored = _get(base, _LIST + "/pilot-a")
    assert restored["pilot_branch"] == "main" and restored["messages"] == original["messages"]
    assert restored["msg_count"] == original["msg_count"]


def test_rewind_seed_uses_an_exclusive_boundary_across_pages(workspace):
    base, _, turns = workspace
    original = _get(base, _LIST + "/pilot-a")
    rewound = _perform(base, "rewind")
    view = _get(base, _LIST + "/pilot-a")
    assert view["msg_count"] == original["msg_count"] - 2
    assert view["messages"][-1] == original["messages"][-3]
    assert view["pilot_branch"] == rewound["branch"]
    _perform(base, "send", "Replacement")
    turns.finish("pilot-a", "After rewind")
    updated = _get(base, _LIST + "/pilot-a")
    before = updated["messages"][-2]["id"]
    prior = _get(base, _LIST + f"/pilot-a/messages?before={before}")["messages"]
    assert prior[-1]["id"] == original["messages"][-3]["id"]
    listing = next(row for row in _get(base, _LIST)["threads"] if row["id"] == "pilot-a")
    assert listing["pilot_branch"] == rewound["branch"] and listing["msg_count"] == updated["msg_count"]
    empty = _perform(base, "rewind", path=_B)
    assert not empty["canFork"] and not empty["canRewind"] and not _tail(base, "pilot-b")


def test_lost_receipt_can_be_checked_after_revocation_without_another_post(workspace):
    base, _, turns = workspace
    view = _get(base, _A)
    send = _body(view, "send", "Accepted before revocation")
    assert _post(base, view, send) == 200
    turns.finish("pilot-a", "Saved reply")
    forked = _perform(base, "fork")
    turns.write = False
    headers = {"X-Huo-Pilot-Receipt": send["once"]}
    status, _, raw = _request(base, _A, headers=headers)
    assert status == 200 and json.loads(raw)["receipt"] == send and not json.loads(raw)["write"]
    assert json.loads(_request(base, _B, headers=headers)[2])["receipt"] is None
    assert "receipt" not in _get(base, _A)
    assert _request(base, _A, headers={"X-Huo-Pilot-Receipt": "bogus"})[0] == 400
    assert json.loads(raw)["branch"] == forked["branch"] and len(turns.accepted) == 2
