"""HF-20. Exercise the synthetic debate contract through the isolated HTTP server."""

from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4

import pytest

from hf04_server import pilot_server
from hf16_fixture import LiveReplay
from hf18_fixture import TurnReplay
from hf20_fixture import DebateReplay
from test_hf04_contract import _stream
from test_hf17_contract import _request
from test_hf18_contract import _get, _perform


_PATH = "/api/pilot-debates/"
_A = _PATH + "pilot-a"
_B = _PATH + "pilot-b"
_EMPTY = _PATH + "pilot-empty"
_ASTRA = {"provider": "codex", "model": "Astra", "effort": "xhigh"}
_OPUS = {"provider": "claude-code", "model": "Opus", "effort": ""}
_PAID = {"provider": "opencode", "model": "ollama/local", "effort": ""}


def _command(view, action="start", **changes):
    body = {"branch": view["branch"], "revision": view["revision"], "action": action, "once": str(uuid4())}
    if action == "start":
        body.update(agent=view["agent"], topic="Where should the key go?", people=[_ASTRA, _OPUS],
                    moderator=0, mode="council", rounds=0, turns=6, confirm_cost=False)
    return {**body, **changes}


def _post(base, view, body, *, status=200, path=None, **headers):
    code, response, data = _request(base, path or _PATH + view["thread"], data=body, headers={
        "Origin": base, "X-Baton-CSRF": view["csrf"], "Content-Type": "application/json", **headers,
    })
    assert code == status, data
    if code == 200:
        assert "no-store" in response["Cache-Control"]
        return json.loads(data)


@pytest.fixture
def workspace(tmp_path):
    debates = DebateReplay(write=True)
    with pilot_server(tmp_path, live=LiveReplay(), turns=TurnReplay(write=True), debates=debates) as base:
        yield base, debates


def test_separate_capability_and_read_only_device(tmp_path):
    with pilot_server(tmp_path, live=LiveReplay(), turns=TurnReplay(write=True)) as base:
        assert "X-Huo-Pilot-Debates" not in _request(base, "/api/chat-threads")[1]
        assert _request(base, _A)[0] == _request(base, _A, data={})[0] == 404
    with pilot_server(tmp_path, live=LiveReplay(), turns=TurnReplay(write=True), debates=DebateReplay()) as base:
        assert _request(base, "/api/chat-threads")[1]["X-Huo-Pilot-Debates"] == "1"
        assert _request(base, _PATH + "pilot-archive")[0] == 404
        for path in ("/api/chat-debates", "/api/chat-debates/prepare", "/api/townhall"):
            assert _request(base, path, data={})[0] == 404
        view = _get(base, _A)
        assert not view["write"]
        _post(base, view, _command(view), status=403)
        _post(base, view, _command(view, "prepare", words="Question"), status=403)


def test_guard_and_strict_envelope_on_every_action(workspace):
    base, debates = workspace
    view = _get(base, _A)
    start = _command(view)
    for body in (start, _command(view, "prepare", words="Atlas"), _command(view, "stop", id="debate-1"),
                 _command(view, "retry", id="debate-1")):
        _post(base, view, body, status=403, Origin="https://invalid.example")
        _post(base, view, body, status=403, **{"X-Baton-CSRF": "invalid"})
        _post(base, view, {**body, "folder": "sample/atlas"}, status=400)
    duplicate = json.dumps(start)[:-1] + ', "confirm_cost": true}'
    assert _request(base, _A, raw=duplicate, headers={
        "Origin": base, "X-Baton-CSRF": view["csrf"], "Content-Type": "application/json",
    })[0] == 400
    _post(base, view, start, status=400, path=_A + "?write=true")
    _post(base, view, start, status=400, **{"Content-Type": "text/plain"})
    for changes in ({"action": "execute"}, {"agent": "gemini"}, {"revision": True}, {"branch": None},
                    {"once": "invalid"}, {"topic": "  "}, {"topic": "\ud800"}, {"topic": "x" * 12001},
                    {"confirm_cost": 1}, {"mode": "host"}, {"rounds": 4}, {"turns": 31}, {"turns": "2"},
                    {"moderator": 2}, {"people": [_ASTRA]}, {"people": [_ASTRA] * 5},
                    {"people": [_ASTRA, {**_OPUS, "fast": True}]}):
        _post(base, view, {**start, **changes}, status=400)
    assert _get(base, _A) == view and not debates.accepted


def test_prepare_uses_huo_parser_and_never_starts_or_advances(workspace):
    base, debates = workspace
    view = _get(base, _EMPTY)
    assert view["agent"] == "gemini"
    proposal = _post(base, view, _command(view, "prepare", words="2 rounds with Astra and Opus about offline maps"))
    assert proposal["complete"] and proposal["topic"] == "offline maps"
    assert proposal["settings"] == {"mode": "council", "rounds": 2}
    assert [person["model"] for person in proposal["people"]] == ["Astra", "Opus"]
    for words in ("with Codex and Opus about maps", "Astra, Astra: Maps", "Astra, Opus: Maps tomorrow",
                  "Astra, Opus: This chat", "Astra Preview, Opus: Maps", "Astra, ollama/local: Maps"):
        assert not _post(base, view, _command(view, "prepare", words=words))["complete"]
    assert _get(base, _EMPTY) == view and not debates.accepted
    started = _post(base, view, _command(view))
    _post(base, started, _command(started, "prepare", words="Maps"))
    assert _get(base, _EMPTY) == started
    assert _get(base, "/api/chat-threads/pilot-empty")["messages"] == []


def test_eligibility_cost_and_update_gate(workspace):
    base, debates = workspace
    view = _get(base, _A)
    for person in ({**_ASTRA, "effort": "low"}, {**_ASTRA, "model": "Astra-preview", "effort": ""},
                   {**_OPUS, "effort": "xhigh"}, {**_OPUS, "model": "Unknown"}, _PAID):
        _post(base, view, _command(view, people=[_ASTRA, person]), status=409)
    paid = _command(view, confirm_cost=True, people=[_PAID, {"provider": "local", "model": "ember:7b", "effort": ""}])
    debates.updating = True
    _post(base, view, paid, status=503)
    assert _get(base, _A) == view and not debates.accepted
    debates.updating = False
    started = _post(base, view, paid)
    assert started["runs"][0]["people"] == paid["people"]
    _post(base, started, _command(started), status=409)
    debates.write = False
    _post(base, view, paid, status=403)
    assert not _get(base, _A)["write"]


def test_two_tabs_lost_ack_and_stale_stop(workspace):
    base, debates = workspace
    view = _get(base, _A)
    start = _command(view)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.map(lambda _: _post(base, view, start), range(2))
    assert first == second and len(first["runs"]) == 1
    run = first["runs"][0]
    assert run["once"] == start["once"] and run["state"] == "running"
    _post(base, view, {**start, "topic": "Different"}, status=409)
    _post(base, view, {**start, "confirm_cost": 0}, status=409)
    _post(base, view, _command(view), status=409)
    _post(base, view, start, status=409, path=_B)
    stop = _command(first, "stop", id=run["id"])
    debates.advance("pilot-a", "Place it below the map.")
    _post(base, first, stop, status=409)
    current = _get(base, _A)
    assert _post(base, view, start) == current
    assert debates.accepted == [start]
    stop = _command(current, "stop", id=run["id"])
    debates.updating = True
    stopped = _post(base, current, stop)
    assert stopped["runs"][0]["state"] == "stopped"
    assert stopped["runs"][0]["entries"] == [{"speaker": 0, "text": "Place it below the map."}]
    debates.updating = False
    another = _post(base, stopped, _command(stopped))
    assert _post(base, current, stop) == another
    assert [r["state"] for r in another["runs"]] == ["running", "stopped"]
    assert _get(base, _B)["runs"] == []


def test_synthesis_retry_preserves_turns_and_notifies_the_workspace(workspace):
    base, debates = workspace
    view = _get(base, _B)
    original = _get(base, "/api/chat-threads/pilot-b")
    with _stream(base, "/api/workspace/events") as frame:
        assert frame() == ["data: ready"]
        started = _post(base, view, _command(view, mode="open_floor", turns=3, moderator=1))
        assert frame() == ["data: chats"]
        ident = started["runs"][0]["id"]
        for answer in ("South", "North", "South"):
            debates.advance("pilot-b", answer)
            assert frame() == ["data: chats"]
        ready = _get(base, _B)
        entries = ready["runs"][0]["entries"]
        assert [row["speaker"] for row in entries] == [0, 1, 0]
        assert ready["runs"][0]["state"] == "synthesizing"
        debates.advance("pilot-b", "", fail=True)
        assert frame() == ["data: chats"]
        failed = _get(base, _B)
        assert failed["runs"][0]["state"] == "failed"
        retry = _command(failed, "retry", id=ident)
        debates.updating = True
        _post(base, failed, retry, status=503)
        debates.updating = False
        assert _post(base, failed, retry)["runs"] == ready["runs"]
        assert frame() == ["data: chats"]
        debates.advance("pilot-b", "Try the southern edge.")
        assert frame() == ["data: chats"]
    done = _get(base, _B)
    assert done["runs"] == [{**ready["runs"][0], "state": "done", "summary": "Try the southern edge."}]
    assert _post(base, failed, retry) == done
    _post(base, done, _command(done, "retry", id=ident), status=409)
    assert _get(base, "/api/chat-threads/pilot-b") == original


def test_fork_has_separate_history_and_stale_requests_cannot_cross_branches(workspace):
    base, debates = workspace
    view = _get(base, _A)
    started = _post(base, view, _command(view))
    ident = started["runs"][0]["id"]
    stale = _command(started, "stop", id=ident)
    fork = _perform(base, "fork")
    other = _get(base, _A)
    assert other["branch"] == fork["branch"] != "main" and other["runs"] == []
    _post(base, started, stale, status=409)
    _post(base, other, _command(other, "stop", id=ident), status=409)
    _post(base, other, _command(other))
    debates.advance("pilot-a", "A")
    debates.advance("pilot-a", "B")
    synthesizing = _get(base, _A)
    stop = _command(synthesizing, "stop", id=synthesizing["runs"][0]["id"])
    assert _post(base, synthesizing, stop)["runs"][0]["state"] == "stopped"
    _perform(base, "switch", target="main")
    restored = _get(base, _A)
    assert restored["runs"] == started["runs"]
    _post(base, restored, stale, status=409)
