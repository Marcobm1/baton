"""CH-04: how full an agent's context is, and "Compact and continue" in the same session."""
from fastapi.testclient import TestClient

from baton import chat_context
from test_agents_phase2 import _events, _make_app, _wait
from test_chat_plan import ask, start
from test_work_folders import env  # noqa: F401  (a chat with the fake ACP agent)


def kinds(events, *wanted):
    return [e for e in events if e["type"] in wanted]


def compact(client, headers, app, cid, status=202):
    r = client.post(f"/api/agents/{cid}/compact", headers=headers)
    assert r.status_code == status, r.text
    chat = app.state.agent_chats.get(cid)
    _wait(lambda: not chat.busy)
    return r.json()


def test_each_agents_figures_are_read_without_keeping_anything_else():
    usage = {"input_tokens": 3, "cache_read_input_tokens": 20000, "cache_creation_input_tokens": 400,
             "output_tokens": 97, "server_tool_use": {"web_search_requests": 9}, "service_tier": "standard"}
    assert chat_context.claude_request_tokens(usage) == 20500
    assert chat_context.claude_request_tokens(None) == 0 and chat_context.claude_request_tokens({"input_tokens": "x"}) == 0
    assert chat_context.claude_window({"a": {"contextWindow": 200000, "costUSD": 1}, "b": {"contextWindow": 1000000},
                                       "c": "odd"}) == 1000000
    assert chat_context.claude_window(None) == 0 and chat_context.claude_window({"a": {}}) == 0
    assert [chat_context.tokens(v) for v in (12.7, -5, True, "9", None)] == [12, 0, 0, 0, 0]


def test_an_acp_agent_reports_its_context_and_compacts_in_the_same_session(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    made = start(client, headers, "opencode", "local-inkling/inkling-2-mini")
    cid = made["id"]
    assert made["context"]["used"] == 0 and made["context"]["compacting"] is False
    # Compacting is never something a message does: before the click, nothing was compacted.
    chat = ask(client, headers, app, cid, "hola")
    assert chat.context == {"used": 4100, "limit": 10000}
    _events(client, cid)        # the page reads the turn, which saves it, before the next message
    ask(client, headers, app, cid, "segundo")
    info = client.get(f"/api/agents/{cid}").json()
    assert info["context"] == {"used": 8200, "limit": 10000, "can_compact": True, "compacting": False}
    session = chat.session_id
    before = len(_events(client, cid))

    compact(client, headers, app, cid)
    new = _events(client, cid)[before:]
    assert [e["type"] for e in new] == ["compact", "context", "compacted", "done"]
    assert new[1] == {**new[1], "used": 600, "limit": 10000, "can_compact": True}
    assert (new[2]["before"], new[2]["after"]) == (8200, 600)
    # The same conversation, the same agent session: nothing was replaced.
    assert chat.alive and not chat.busy and not chat.compacting and chat.session_id == session
    assert app.state.agent_chats.get(cid) is chat
    answer = ask(client, headers, app, cid, "tercero")
    assert "previous: /compact" in "".join(e["text"] for e in _events(client, cid) if e["type"] == "text")
    assert answer.context["used"] == 4700

    # One continuous history: the messages, and a line where the context was compacted. Once.
    _events(client, cid)
    thread = client.get(f"/api/chat-threads/{info['thread_id']}").json()
    assert [(m["role"], m["meta"]) for m in thread["messages"]] == [
        ("user", ""), ("assistant", "end_turn"), ("user", ""), ("assistant", "end_turn"),
        ("system", "compacted"), ("user", ""), ("assistant", "end_turn")]
    assert thread["messages"][4]["content"] == "8200 600"
    # `/compact` is not a message of the owner's: only what he wrote is saved as his.
    assert [m["content"] for m in thread["messages"] if m["role"] == "user"] == ["hola", "segundo", "tercero"]
    assert thread["live"]["context"]["used"] == 4700                              # a reload shows the meter again
    page = client.get(f"/chat?agent=opencode&thread={info['thread_id']}").text
    assert "data-ctx-compact hidden" in page and '"ctx_compact_go": "Compactar y continuar"' in page


def test_compacting_needs_an_idle_agent_that_says_it_can(env):  # noqa: F811
    client, app, headers = env["client"], env["app"], env["headers"]
    cid = start(client, headers, "opencode", "local-inkling/inkling-2-mini")["id"]
    chat = ask(client, headers, app, cid, "hola")
    # Every change needs the page's token.
    assert client.post(f"/api/agents/{cid}/compact").status_code == 403
    # While a turn is running (here: waiting for an approval) it is refused, not queued.
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "write a.txt x"}, headers=headers).status_code == 202
    _wait(lambda: chat.pending)
    busy = client.post(f"/api/agents/{cid}/compact", headers=headers)
    assert busy.status_code == 409 and "todavía está respondiendo" in busy.json()["detail"]
    client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": False}, headers=headers)
    _wait(lambda: not chat.busy)
    # An agent that does not list `compact` would take "/compact" as a message: it is never sent.
    chat.commands = {"goal"}
    assert client.get(f"/api/agents/{cid}").json()["context"]["can_compact"] is False
    refused = client.post(f"/api/agents/{cid}/compact", headers=headers)
    assert refused.status_code == 409 and "no puede compactar" in refused.json()["detail"]
    assert not chat.busy and not kinds(_events(client, cid), "compact", "compacted")
    ask(client, headers, app, cid, "sigue")
    assert "previous: write a.txt x" in "".join(e["text"] for e in _events(client, cid) if e["type"] == "text")
    assert client.post("/api/agents/nope/compact", headers=headers).status_code == 404


def test_codex_reports_the_last_request_and_compacts_with_its_own_request(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        cid = start(client, headers, "codex", "gpt-6.2-sol")["id"]
        chat = app.state.agent_chats.get(cid)
        session = chat.session_id
        # A compaction that fails (here: nothing to compact yet) leaves the session as it was.
        compact(client, headers, app, cid)
        failed = _events(client, cid)
        assert [e["type"] for e in failed][-2:] == ["compact", "error"] and "nothing to compact" in failed[-1]["text"]
        assert chat.alive and not chat.busy and not chat.compacting and chat.session_id == session

        ask(client, headers, app, cid, "remember naranja")
        ask(client, headers, app, cid, "hola")
        # `last` (the latest request), not `total` (the whole thread added up).
        assert chat.context == {"used": 15738, "limit": 258400}
        ask(client, headers, app, cid, "big")
        assert client.get(f"/api/agents/{cid}").json()["context"] == {
            "used": 220000, "limit": 258400, "can_compact": True, "compacting": False}
        before = len(_events(client, cid))
        compact(client, headers, app, cid)
        new = _events(client, cid)[before:]
        assert [e["type"] for e in new] == ["compact", "context", "compacted", "done"]
        assert (new[2]["before"], new[2]["after"]) == (220000, 16000)
        assert chat.session_id == session and chat.context["used"] == 16000
        ask(client, headers, app, cid, "recall")
        assert "Recalled: naranja." in "".join(e["text"] for e in _events(client, cid) if e["type"] == "text")
        tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
        thread = client.get(f"/api/chat-threads/{tid}").json()
        assert [m["role"] for m in thread["messages"]].count("system") == 1
        assert "SECRET" not in str(_events(client, cid)) + str(thread)


def test_claude_code_counts_its_own_requests_and_compacts_with_its_command(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        cid = start(client, headers, "claude-code", "claude-sonnet-4-6")["id"]
        chat = ask(client, headers, app, cid, "hola")
        # The request's own figures; a subagent's (900000) and the helper model's window do not count.
        assert chat.context == {"used": 20500, "limit": 200000}
        ask(client, headers, app, cid, "big")
        assert client.get(f"/api/agents/{cid}").json()["context"]["used"] == 170500
        session, before = chat.session_id, len(_events(client, cid))

        compact(client, headers, app, cid)
        new = _events(client, cid)[before:]
        assert [e["type"] for e in new] == ["compact", "context", "compacted", "done"]
        assert (new[2]["before"], new[2]["after"]) == (170500, 3600)
        assert chat.context == {"used": 3600, "limit": 200000} and chat.session_id == session
        assert not kinds(new, "user", "text")          # `/compact` is not shown as a message, and has no answer

        # The agent answers but compacts nothing: said, not assumed. The conversation goes on.
        ask(client, headers, app, cid, "remember nocompact")
        before = len(_events(client, cid))
        compact(client, headers, app, cid)
        new = _events(client, cid)[before:]
        assert [e["type"] for e in new] == ["compact", "done", "notice"] and new[2]["key"] == "ctx_compact_failed"
        assert chat.alive and not chat.busy and not chat.compacting
        ask(client, headers, app, cid, "recall")
        events = _events(client, cid)
        assert "Recalled: nocompact." in "".join(e["text"] for e in events if e["type"] == "text")
        tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
        thread = client.get(f"/api/chat-threads/{tid}").json()
        assert [m["content"] for m in thread["messages"] if m["role"] == "system"] == ["170500 3600"]
        # Nothing else from the message that carried the window's size was kept.
        assert "SECRET" not in str(events) + str(thread) and "costUSD" not in str(events)
