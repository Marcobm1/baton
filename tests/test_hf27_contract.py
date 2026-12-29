"""HF-27. Exercise the signed-in, synchronous terminal contract entirely in process."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import re

from fastapi import HTTPException
import pytest
from starlette.testclient import TestClient

from hf22_server import rehearsal
from hf27_fixture import Workspace
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/terminals"
OPEN = {"action": "open", "cols": 80, "rows": 24}
BANNER = "Atlas · sandbox\nType help for commands."
PINS = ("X-Huo-Pilot", "X-Huo-Build")


@pytest.fixture
def site(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, terminal=True)
    ctx = app.state.ctx
    assert not ctx.terminal_ready and not ctx.settings.github_token and preview.activate(*bundle)
    # Entering TestClient as a context manager would run the real background jobs.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, ctx)
        yield client, {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"],
                       "Origin": BASE, "X-Baton-CSRF": ctx.csrf_token}, preview


def snapshot(response, headers, thread):
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    assert all(response.headers[key] == headers[key] for key in PINS)
    state = response.json()
    assert set(state) == {"thread", "revision", "terminals"} and state["thread"] == thread
    assert re.fullmatch("[0-9a-f]{64}", state["revision"])
    entries = state["terminals"]
    assert len({t["id"] for t in entries}) == len({t["number"] for t in entries}) == len(entries) <= 4
    for item in entries:
        assert set(item) == {"id", "number", "cols", "rows", "ended", "code", "text", "history"}
        assert re.fullmatch("[a-zA-Z0-9_-]{16}", item["id"]) and 1 <= item["number"] <= 4
        assert 20 <= item["cols"] <= 500 and 4 <= item["rows"] <= 300
        assert (item["ended"] is True and item["code"] == 0) or (item["ended"] is False and item["code"] is None)
        assert len(item["text"].encode("utf-16-le")) <= 65536
        assert not re.search(r"[\x00-\x09\x0b-\x1f\x7f]", item["text"])
        assert len(item["history"]) <= 50
    return state


def read(site, thread="pilot-a"):
    client, headers, _ = site
    response = client.get(API, params={"thread": thread}, headers={key: headers[key] for key in PINS})
    return snapshot(response, headers, thread)


def stamp(state):
    return {"thread": state["thread"], "revision": state["revision"]}


def act(site, before, *, status=200, **action):
    client, headers, _ = site
    response = client.post(API, headers=headers, json={**stamp(before), **action})
    assert response.status_code == status, response.text
    if status == 200:
        updated = snapshot(response, headers, before["thread"])
        assert updated["revision"] != before["revision"]
        return updated


def test_terminal_requires_explicit_opt_in(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        pins = {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"]}
        assert "huo-terminal" not in client.get("/pilot/").text
        assert client.get(API + "?thread=pilot-a", headers=pins).status_code == 404
        assert client.post(API, headers=pins).status_code == 405


def test_rehearsals_never_share_sessions_or_revisions(site, tmp_path, bundle):  # noqa: F811
    first = act(site, read(site), **OPEN)
    app, preview = rehearsal(tmp_path, terminal=True)
    assert preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        other = client, {**site[1], "X-Baton-CSRF": app.state.ctx.csrf_token}, preview
        empty = read(other)
        assert not empty["terminals"] and first["revision"] != empty["revision"]
        act(other, first, status=409, **OPEN)
        act(other, empty, status=404, action="close", id=first["terminals"][0]["id"])
        assert read(other) == empty and read(site) == first


def test_only_signed_in_same_origin_requests_with_both_pins(site):
    client, headers, preview = site
    assert f'<meta name="huo-terminal" content="{headers["X-Baton-CSRF"]}">' in client.get("/pilot/").text
    state = read(site)
    body = {**stamp(state), **OPEN}
    path = API + "?thread=pilot-a"
    for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
        without = {k: v for k, v in headers.items() if k != key}
        for bad in (without, {**headers, key: "invalid"}, [*headers.items(), (key, headers[key])]):
            assert client.post(API, headers=bad, json=body).status_code == status
            if key in PINS:
                assert client.get(path, headers=bad).status_code == status
    for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                {**headers, "Sec-Fetch-Site": "cross-site"}, [*headers.items(), ("Origin", BASE)],
                [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
        assert client.get(path, headers=bad).status_code == 403
        assert client.post(API, headers=bad, json=body).status_code == 403
    assert read(site) == state
    assert client.post("/logout", data={"csrf": headers["X-Baton-CSRF"]}).status_code == 303
    assert client.get(path, headers=headers).status_code == 303
    assert client.post(API, headers=headers, json=body).status_code == 401
    assert "huo-terminal" not in client.get("/pilot/").text
    login(client, client.app.state.ctx)
    assert read(site) == state
    preview.rollback()
    assert client.get(path, headers=headers).status_code == 409
    assert client.post(API, headers=headers, json=body).status_code == 409


def test_only_exact_path_thread_and_json(site):
    client, headers, _ = site
    state = read(site)
    for query in ("", "thread=", "thread=pilot-archive", "thread=pilot-a&thread=pilot-a",
                  "thread=pilot-a&thread=pilot-b", "thread=pilot-a&folder=atlas"):
        assert client.get(API + "?" + query, headers=headers).status_code == 422
    for path in ("/api/terminals", "/api/terminals/events", API + "/events"):
        assert client.get(path, headers=headers if path.startswith("/pilot") else {}).status_code == 404
        assert client.post(path, headers=headers).status_code == 405
    assert client.delete(API, headers=headers).status_code == 405
    valid = {**stamp(state), **OPEN}
    assert client.request("GET", API + "?thread=pilot-a", json=valid, headers=headers).status_code == 400
    assert client.post(API + "?thread=pilot-a", json=valid, headers=headers).status_code == 422
    assert client.post(API, data=valid, headers=headers).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(valid), headers=duplicate).status_code == 415
    assert client.post(API, content=" " * 65537, headers=signed).status_code == 413
    for raw in ("[]", "null", "{", b"\xff", '{"action":"open",' + json.dumps(valid)[1:],
                '{"thread":"pilot-b",' + json.dumps(valid)[1:], "[" * 2000 + "]" * 2000):
        assert client.post(API, content=raw, headers=signed).status_code == 400
    for field in valid:
        missing = {k: v for k, v in valid.items() if k != field}
        assert client.post(API, json=missing, headers=headers).status_code == 400
    for extra in ({"thread": []}, {"thread": "pilot-archive"}, {"action": []}, {"action": "exec"},
                  {"revision": "A" * 64}, {"revision": []}, {"revision": "f" * 63}, {"shell": "cmd"},
                  {"folder": "atlas"}, {"id": "a" * 16}, {"cols": 19}, {"cols": 501}, {"cols": 80.0},
                  {"rows": 3}, {"rows": 301}, {"rows": True}, {"rows": "24"}, {"cols": None}):
        act(site, state, status=400, **{**OPEN, **extra})
    assert read(site) == state


def test_command_boundaries_replay_and_clear_after_exit(site):
    state = read(site)
    assert state["terminals"] == []
    state = act(site, state, action="open", cols=20, rows=4)
    id_ = state["terminals"][0]["id"]
    entry = {"id": id_, "number": 1, "ended": False, "code": None, "history": [], "text": BANNER,
             "cols": 20, "rows": 4}
    assert state["terminals"] == [entry]
    state = act(site, state, action="size", id=id_, cols=500, rows=300)
    entry.update(cols=500, rows=300)
    assert state["terminals"] == [entry]
    for line, output in (("help", "help  pwd  ls  git status  clear  exit"), (" pwd ", "/workspace/atlas"),
                         ("ls", "README.md  src  tests"), ("git status", "On branch main\nWorking tree clean"),
                         ("exit; pwd", "Unknown command. Type help."), ("<b>ls</b>", "Unknown command. Type help.")):
        state = act(site, state, action="input", id=id_, text=line)
        entry["history"].append(line)
        entry["text"] += f"\n$ {line}\n{output}"
        assert state["terminals"] == [entry]
    assert read(site) == state
    state = act(site, state, action="clear", id=id_)
    assert state["terminals"] == [{**entry, "text": ""}]
    state = act(site, state, action="input", id=id_, text="ls")
    assert state["terminals"][0]["text"] == "\n$ ls\nREADME.md  src  tests"
    state = act(site, state, action="input", id=id_, text=" clear ")
    entry["history"].extend(["ls", " clear "])
    assert state["terminals"] == [{**entry, "text": ""}]
    state = act(site, state, action="input", id=id_, text="exit")
    entry["history"].append("exit")
    entry.update(ended=True, code=0, text="\n$ exit\nProcess exited (0)")
    assert read(site) == state and state["terminals"] == [entry]
    act(site, state, status=422, action="input", id=id_, text="pwd")
    act(site, state, status=422, action="size", id=id_, rows=8, cols=80)
    assert read(site) == state
    state = act(site, state, action="clear", id=id_)
    assert state["terminals"] == [{**entry, "text": ""}]
    state = act(site, state, action="close", id=id_)
    assert read(site) == state and not state["terminals"]
    act(site, state, status=404, action="clear", id=id_)


def test_isolated_threads_reuse_numbers_in_creation_order(site):
    first, other = read(site), read(site, "pilot-b")
    assert first["revision"] != other["revision"] and not other["terminals"]
    for _ in range(4):
        first = act(site, first, **OPEN)
    ids = [t["id"] for t in first["terminals"]]
    first = act(site, first, action="input", id=ids[0], text="exit")
    act(site, first, status=422, **OPEN)
    assert read(site, "pilot-b") == other
    other = act(site, other, **OPEN)
    assert other["terminals"][0]["number"] == 1 and other["terminals"][0]["id"] not in ids
    act(site, other, revision=first["revision"], status=409, **OPEN)
    for action in ({"action": "close"}, {"action": "clear"}, {"action": "input", "text": "pwd"},
                   {"action": "size", "cols": 100, "rows": 30}):
        act(site, other, status=404, id=ids[1], **action)
    assert read(site) == first and read(site, "pilot-b") == other
    first = act(site, first, action="close", id=ids[1])
    first = act(site, first, **OPEN)
    assert [t["number"] for t in first["terminals"]] == [1, 3, 4, 2]
    assert [t["id"] for t in first["terminals"][:-1]] == [ids[0], ids[2], ids[3]]
    assert first["terminals"][-1]["id"] not in ids


def test_generated_id_collision_cannot_replace_or_share_a_session():
    workspace = Workspace()
    workspace.open("pilot-a", 80, 24, "z" * 16)
    for thread in ("pilot-a", "pilot-b"):
        before = workspace.snapshot(thread)
        with pytest.raises(HTTPException) as error:
            workspace.open(thread, 120, 35, "z" * 16)
        assert error.value.status_code == 409 and workspace.snapshot(thread) == before


def test_racing_tabs_and_lost_replies_do_not_repeat_any_action(site):
    client, headers, _ = site
    state = read(site)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(client.post, API, headers=headers, json={**stamp(state), **OPEN}) for _ in range(2)]
        replies = [result.result() for result in results]
    assert sorted(r.status_code for r in replies) == [200, 409]
    act(site, state, status=409, **OPEN)
    state = read(site)
    assert next(r.json() for r in replies if r.status_code == 200) == state and len(state["terminals"]) == 1
    id_ = state["terminals"][0]["id"]
    for action in ({"action": "input", "text": "pwd"}, {"action": "size", "cols": 80, "rows": 24},
                   {"action": "clear"}, {"action": "clear"}, {"action": "close"}):
        before = state
        state = act(site, before, id=id_, **action)
        act(site, before, id=id_, status=409, **action)
        assert read(site) == state


def test_invalid_actions_never_change_a_terminal(site):
    state = act(site, read(site), **OPEN)
    id_ = state["terminals"][0]["id"]
    for bad in ([], "", "a" * 15, "a" * 17, "a" * 15 + "/", id_ + "\n"):
        act(site, state, action="close", id=bad, status=400)
    for action in ({"action": "input"}, {"action": "clear", "text": "ls"}, {"action": "close", "code": 0},
                   {"action": "size", "rows": 24}, {"action": "size", "rows": 0, "cols": 80},
                   {"action": "size", "rows": 24, "cols": 500.1}):
        act(site, state, id=id_, status=400, **action)
    for text in ([], 0, "", "   ", "\ufeff", "x\n", "a\rb", "x\t", "x\0", "\x1b[31m", "x\x7f",
                 "x" * 513, "\U0001f5fa" * 256 + "x"):
        act(site, state, action="input", id=id_, text=text, status=400)
    client, headers, _ = site
    raw = json.dumps({**stamp(state), "action": "input", "id": id_, "text": "\ud800"})
    assert client.post(API, content=raw, headers={**headers, "Content-Type": "application/json"}).status_code == 400
    assert read(site) == state


def test_history_and_transcript_have_independent_utf16_bounds(site):
    state = act(site, read(site), **OPEN)
    id_ = state["terminals"][0]["id"]
    lines = [f"{i:02}" + "\U0001f5fa" * 255 for i in range(65)]
    transcript = BANNER
    # One shorter line shifts the left edge into the middle of a surrogate pair.
    for line in [*lines, lines[-1], lines[-2], "ok"]:
        state = act(site, state, action="input", id=id_, text=line)
        transcript += f"\n$ {line}\nUnknown command. Type help."
    entry = state["terminals"][0]
    assert entry["history"] == [*lines[-48:], lines[-2], "ok"]
    assert transcript.endswith(entry["text"]) and len(entry["text"].encode("utf-16-le")) == 65534
    assert read(site) == state
    cleared = act(site, state, action="clear", id=id_)
    assert read(site) == cleared and cleared["terminals"] == [{**entry, "text": ""}]
