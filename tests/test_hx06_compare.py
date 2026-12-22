"""HX-06: one question to two agents, read without names (`chat_compare.py`), with the fake CLIs."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from baton import chat_compare, chat_fork, chat_handover, i18n
from baton.chat_claude import claude_chat_command, fork_flags
from test_agents_phase2 import _make_app, _wait
from test_gn164_fork_and_aside import _ask, _flush, _page

PAIR = [{"agent": "claude-code", "model": "claude-opus-4-6", "effort": "high"}, {"agent": "codex", "model": "gpt-6.2-sol"}]
NAMES = ("claude", "codex", "opus", "sonnet", "gpt", "sol")


def _start(client, headers, **body):
    return client.post("/api/chat-compares", headers=headers, json={"question": "which queue?", "sides": PAIR,
                       "folder": "scratch", "mode": "host", **body})


def _read(client, one):
    """Read it as the page does, until both have ended."""
    got = {}

    def ended():
        got.update(client.get(f"/api/chat-compares/{one['id']}").json())
        return got["state"] == "ready"
    _wait(ended)
    return got


def _chat(app, client, headers, *said):
    r = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low",
                                         "folder": "scratch", "mode": "host"}, headers=headers)
    chat = app.state.agent_chats.get(r.json()["id"])
    for text in said:
        _ask(client, headers, chat, text)
        _flush(client, chat)
    return r.json()["thread_id"]


def test_a_side_with_no_session_before_it_saves_nothing_and_cannot_change_anything():
    assert fork_flags(False, True, resumed=False) == ["--no-session-persistence", "--permission-mode", "plan"]
    cmd = claude_chat_command("opus", "high", "", binary="claude", mode="full", aside=True)
    assert "--resume" not in cmd and "--fork-session" not in cmd and "--dangerously-skip-permissions" not in cmd
    assert "--no-session-persistence" in cmd and [cmd[i + 1] for i, a in enumerate(cmd) if a == "--permission-mode"][-1] == "plan"
    assert "--no-session-persistence" not in claude_chat_command("opus", "high", "", binary="claude")


@pytest.mark.parametrize("agent,model,ask", [("claude-code", "claude-opus-4-6", "write no.txt x"), ("codex", "gpt-6.2-sol", "edit no.txt x")])
def test_what_a_side_asks_permission_for_is_declined(tmp_path, monkeypatch, agent, model, ask):
    app, scratch = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers = _page(client, agent)
        scratch.mkdir(exist_ok=True)
        side = app.state.agent_chats.create(scratch, "scratch", model, "default", "host", agent, folder_key="scratch", aside=True)
        said = _ask(client, headers, side, ask)
        assert "Not written." in said or "Edit declined." in said
        assert not (scratch / "no.txt").exists() and not side.pending


def test_both_get_the_same_text_with_the_conversation_and_no_names_and_no_notes(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        tid = _chat(app, client, headers, "remember apple", "second thing")
        ctx.notes.save("global", "SECRET NOTE about me")
        before = ctx.chat_history.get_thread(tid)["messages"]
        r = _start(client, headers, thread=tid)
        assert r.status_code == 201, r.text
        one = ctx.compares.get(r.json()["id"])
        sent = [next(e["text"] for e in s.chat.events if e["type"] == "user") for s in one.sides]
        assert sent[0] == sent[1]
        assert "[Owner]\nremember apple" in sent[0] and "[Agent]\nRemembered apple." in sent[0]
        assert sent[0].endswith("The question:\nwhich queue?") and "SECRET NOTE" not in sent[0]
        # Each in a session of its own, neither of them the chat's.
        assert len({s.chat.id for s in one.sides}) == 2 and all(s.chat.read_only for s in one.sides)
        _read(client, r.json())
        assert ctx.chat_history.get_thread(tid)["messages"] == before        # asking left the chat as it was


def test_the_page_is_never_told_whose_answer_it_is_before_he_chooses(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        first = _start(client, headers).json()
        ready = _read(client, first)
        for told in (first, ready):
            # The fake CLIs say their name in what they write; nothing else says it.
            bare = {**told, "sides": [{**s, "text": ""} for s in told["sides"]]}
            assert not [n for n in NAMES if n in json.dumps(bare).lower()]
            assert {k for s in told["sides"] for k in s} == {"letter", "state", "text"}
        assert [s["state"] for s in ready["sides"]] == ["done", "done"] and "which queue?" in ready["sides"][0]["text"]
        # Both processes ended with their turn: only the text is left.
        assert all(s.chat is None for s in app.state.ctx.compares.get(first["id"]).sides)
        assert not [c for c in app.state.agent_chats.open_chats() if getattr(c, "_compare", False)]


def test_the_letters_are_drawn_at_random(monkeypatch):
    sides = [chat_compare.Side("claude-code", "a", ""), chat_compare.Side("codex", "b", "")]
    monkeypatch.setattr(chat_compare.secrets, "randbelow", lambda n: 1)
    assert [s.agent for s in chat_compare.new("q", sides).sides] == ["codex", "claude-code"]
    monkeypatch.setattr(chat_compare.secrets, "randbelow", lambda n: 0)
    assert [s.agent for s in chat_compare.new("q", sides).sides] == ["claude-code", "codex"]


def test_the_chosen_answer_starts_a_chat_of_its_agent_and_the_other_is_kept(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    history = app.state.ctx.chat_history
    monkeypatch.setattr(chat_compare.secrets, "randbelow", lambda n: 1)         # A is Codex, B is Claude Code
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        tid = _chat(app, client, headers, "remember apple")
        one = _start(client, headers, thread=tid).json()
        _read(client, one)
        assert client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "A"}).status_code == 403
        told = client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "A"}, headers=headers).json()
        assert [s["agent"] for s in told["sides"]] == ["codex", "claude-code"] and told["chosen"] == "A"
        assert told["sides"][0]["label"].endswith("GPT-6.2 Sol")
        assert told["href"] == f"/chat?agent=codex&thread={told['thread']}"
        new = history.get_thread(told["thread"])
        assert (new["agent"], new["model"], new["mode"]) == ("codex", "gpt-6.2-sol", "host")
        assert [m["content"] for m in new["messages"] if m["role"] == "user"] == ["remember apple", "which queue?"]
        assert new["messages"][-3]["content"] == told["sides"][0]["text"]
        assert [m["meta"] for m in new["messages"][-2:]] == ["forked-from", "compared"]
        assert history.get_thread(tid)["messages"][-1]["meta"] == "forked-to"
        # It can be read again, with the names, from the new chat.
        assert chat_compare.mark(new) == one["id"]
        kept = client.get(f"/api/chat-compares/{one['id']}").json()
        assert [s["text"] for s in kept["sides"]] == [s["text"] for s in told["sides"]] and kept["chosen"] == "A"
        # Chosen once.
        assert client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "B"}, headers=headers).status_code == 404

        # Its first message carries the conversation, the question and the answer he chose; not the other one.
        r = client.post("/api/agents", json={"agent": "codex", "model": "gpt-6.2-sol", "effort": "default", "folder": "scratch",
                                             "mode": "host", "thread_id": told["thread"]}, headers=headers)
        chat = app.state.agent_chats.get(r.json()["id"])
        _ask(client, headers, chat, "go on")
        sent = next(e["text"] for e in chat.events if e["type"] == "user")
        carried = client.get("/api/workbench/context", params={"agent": "codex", "folder": "scratch", "thread": told["thread"]}).json()
        block = next(p["text"] for p in carried["pieces"] if p["id"] == "before")
        assert block in sent and "chose the last answer below, which is yours" in block and "[Owner]\nwhich queue?" in block
        # Deleting the new chat takes the comparison with it.
        history.delete_thread(told["thread"])
        assert client.get(f"/api/chat-compares/{one['id']}").status_code == 404


def test_from_before_one_of_his_messages_and_from_a_new_chat(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        tid = _chat(app, client, headers, "remember apple", "second thing")
        his = [m for m in ctx.chat_history.get_thread(tid)["messages"] if m["role"] == "user"]
        for message, given in ((his[1]["id"], ["remember apple", "Remembered apple."]), (his[0]["id"], [])):
            one = _start(client, headers, thread=tid, before=message, question="second thing").json()
            assert [m["content"] for m in ctx.compares.get(one["id"]).messages] == given
            _read(client, one)
            assert client.post(f"/api/chat-compares/{one['id']}/close", json={}, headers=headers).json() == {"ok": True}
            assert client.get(f"/api/chat-compares/{one['id']}").status_code == 404

        one = _start(client, headers).json()
        _read(client, one)
        told = client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "B"}, headers=headers).json()
        new = ctx.chat_history.get_thread(told["thread"])
        assert new["title"] == "which queue?" and [m["role"] for m in new["messages"]] == ["user", "assistant", "system"]
        assert chat_fork.pending(new) == {"agent": "", "thread": "", "title": "", "session": ""}
        assert len(chat_fork.before_link(new)) == 2


def test_neither_keeps_both_answers_and_makes_no_chat(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    with TestClient(app) as client:
        headers = _page(client, "codex")
        one = _start(client, headers).json()
        _read(client, one)
        before = len(ctx.chat_history.list_threads())
        told = client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": ""}, headers=headers).json()
        assert told["chosen"] == "" and told["href"] == "" and {s["agent"] for s in told["sides"]} == {"claude-code", "codex"}
        assert len(ctx.chat_history.list_threads()) == before


def test_what_is_refused(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        assert client.post("/api/chat-compares", json={}).status_code == 403        # the page's token
        same = [PAIR[0], PAIR[0]]
        other = [PAIR[0], {"agent": "gemini", "model": "x"}]
        for body, status in (({"question": " "}, 400), ({"sides": same}, 400), ({"sides": other}, 400), ({"sides": PAIR[:1]}, 400),
                             ({"sides": [PAIR[0], {"agent": "codex", "model": "nope"}]}, 400), ({"folder": "nowhere"}, 400),
                             ({"thread": "missing"}, 404)):
            assert _start(client, headers, **body).status_code == status, body
        assert app.state.agent_chats.open_chats() == []
        form = client.get("/api/chat-compares/form").json()
        assert [c["agent"] for c in form["choices"]] == ["claude-code", "codex"]


def test_if_one_cannot_start_the_other_is_closed(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    app.state.agent_chats.codex_command = lambda: ["/nowhere/codex"]
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        assert _start(client, headers).status_code == 502
        assert app.state.agent_chats.open_chats() == []


def test_the_oldest_make_room_and_the_words_are_translated():
    held = chat_compare.Compares()
    ones = [chat_compare.Compare(str(n), "q", [], at=n) for n in range(chat_compare.MAX_OPEN + 1)]
    gone = [old.id for one in ones for old in held.add(one)]
    assert gone == ["0"] and held.get("0") is None and held.get("1") is ones[1]
    en, es = i18n.strings("en"), i18n.strings("es")
    keys = [k for k in en if k.startswith(("cmp_", "wb_cmp_"))]
    assert len(keys) > 30 and all(es[k] and es[k] != en[k] for k in keys)
    assert chat_handover.evidence([], "x") == "" and chat_handover.compared([], "x") == ""
