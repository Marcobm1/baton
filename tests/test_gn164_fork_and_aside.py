"""GN-164: "Fork from here" and "Ask aside".

Forks of OpenCode chats (no session of their own) carry the conversation as text: the
fake ACP agent behind OpenCode repeats what it was sent, as in test_chat_mode_switch.py.
Claude Code and Codex fork their own sessions: their fakes copy the forked session's
memory ("remember" / "recall") into the new one and leave the old one as it was.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from baton import chat_fork, chat_handover, db, i18n
from baton.chat_claude import claude_chat_command, fork_flags
from test_agents_phase2 import _make_app, _wait
from test_chat_mode_switch import _say, _start, env  # noqa: F401  (the fake ACP agent)

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("opencode", "gemini", "claude-code", "codex")


def _thread(messages, **extra):
    return {"agent": "claude-code", "folder_key": "baton", "messages": messages, **extra}


SAID = [
    {"id": 1, "role": "user", "content": "the login fails"},
    {"id": 2, "role": "assistant", "content": "It is the cookie."},
    {"id": 3, "role": "system", "content": "codex t1 Fix", "meta": "continued-to"},
    {"id": 4, "role": "user", "content": "fix it"},
    {"id": 5, "role": "assistant", "content": "Fixed."},
    {"id": 6, "role": "system", "content": "Claude AI usage limit reached", "meta": "usage-limit"},
]


# ------------------------------------------------------------------ what a fork takes

def test_the_fork_point_is_an_answer_and_empty_means_the_last_one():
    def refused(source, message):
        try:
            chat_fork.point(source, message, AGENTS)
        except chat_fork.ForkError as exc:
            return exc.key
        return ""

    assert chat_fork.point(_thread(SAID), "", AGENTS) == 4
    assert chat_fork.point(_thread(SAID), 2, AGENTS) == 1 and chat_fork.point(_thread(SAID), "2", AGENTS) == 1
    assert refused(_thread(SAID), 1) == "fork_err_point"        # the owner's message, not an answer
    assert refused(_thread(SAID), 99) == "fork_err_point"
    assert refused(None, "") == "fork_err_thread"
    assert refused(_thread(SAID, agent="local"), "") == "fork_err_source"
    assert refused(_thread(SAID, folder_key=""), "") == "fork_err_source"
    assert refused(_thread([{"role": "user", "content": "hi"}]), "") == "fork_err_empty"


def test_the_copy_stops_at_the_answer_and_leaves_the_source_links_out():
    first = chat_fork.copied(SAID, 1)
    assert [(m["role"], m["content"]) for m in first] == [("user", "the login fails"), ("assistant", "It is the cookie.")]
    every = chat_fork.copied(SAID, 5)
    assert [m["meta"] for m in every if m["role"] == "system"] == []
    assert "id" not in every[0]


def test_only_the_last_answer_of_an_idle_claude_or_codex_session_forks_natively():
    src = _thread(SAID, session_id="sess-1")
    assert chat_fork.native_session(src, 4, busy=False) == "sess-1"
    assert chat_fork.native_session(src, 1, busy=False) == ""        # an earlier answer: as text
    assert chat_fork.native_session(src, 4, busy=True) == ""         # a turn is running
    assert chat_fork.native_session({**src, "agent": "opencode"}, 4, busy=False) == ""
    assert chat_fork.native_session({**src, "session_id": ""}, 4, busy=False) == ""


def test_a_fork_waits_for_its_first_message_only():
    link = {"role": "system", "meta": "forked-from", "content": "claude-code src1 Fix"}
    copied = [{"role": "user", "content": "old"}, {"role": "assistant", "content": "answer"}]
    session = {"role": "system", "meta": "fork-session", "content": "sess-1"}
    assert chat_fork.pending({"messages": [*copied, session, link]}) == {
        "agent": "claude-code", "thread": "src1", "title": "Fix", "session": "sess-1"}
    assert chat_fork.pending({"messages": [*copied, link]})["session"] == ""
    assert chat_fork.pending({"messages": [*copied, link, {"role": "user", "content": "go"}]}) is None
    assert chat_fork.pending({"messages": copied}) is None and chat_fork.pending(None) is None
    assert chat_fork.before_link({"messages": [*copied, link, {"role": "user", "content": "go"}]}) == copied


def test_the_title_says_fork_and_the_text_block_is_the_agents_own_conversation():
    assert chat_fork.title("Fix the login bug") == "Fix the login bug (fork)"
    assert chat_fork.title("") == "Fork"
    assert len(chat_fork.title("x" * 500)) <= 120
    text = chat_handover.forked([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "Hello."}], "baton")
    assert text.startswith("<earlier-conversation>") and "forked this chat" in text
    assert "[Owner]\nhi" in text and "[You]\nHello." in text and "(baton)" in text
    assert chat_handover.forked([], "baton") == ""


def test_claude_forks_with_fork_session_and_an_aside_never_skips_a_question():
    fork = claude_chat_command("opus", "high", "sess-1", binary="claude", fork=True)
    assert fork[fork.index("--resume") + 1] == "sess-1" and "--fork-session" in fork
    assert "--no-session-persistence" not in fork
    aside = claude_chat_command("opus", "high", "sess-1", binary="claude", mode="full", aside=True)
    assert "--dangerously-skip-permissions" not in aside
    assert {"--fork-session", "--no-session-persistence"} <= set(aside)
    # The last --permission-mode wins, so plan mode holds after a command that set one.
    modes = [aside[i + 1] for i, a in enumerate(aside) if a == "--permission-mode"]
    assert modes[-1] == "plan"
    assert fork_flags(False, False) == [] and "--fork-session" not in claude_chat_command("o", "low", "s", binary="c")


def test_every_new_text_is_translated_and_reaches_the_page():
    en, es = i18n.strings("en"), i18n.strings("es")
    for key in ("fork_btn", "fork_from", "fork_to", "fork_first", "aside_menu", "aside_add", "aside_close",
                "aside_declined", "fork_err_point", "aside_err_session"):
        assert en[key] and es[key] and en[key] != es[key]
    js = (ROOT / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    for hook in ("data-msg-fork", "/fork", "/aside", "data-aside-add", "forked-from", "fork-session"):
        assert hook in js


# ------------------------------------------------------------------ forks as text (OpenCode)

def test_a_fork_from_an_earlier_answer_starts_with_the_conversation_up_to_it(env):  # noqa: F811
    client, headers, history = env["client"], env["headers"], env["app"].state.ctx.chat_history
    first = _start(env)
    tid = first["thread_id"]
    for word in ("apple", "pear"):
        _say(env, first["id"], word)
        client.get(f"/api/agents/{first['id']}/events?after=0")  # saves the finished turn, as the page does
    saved = history.get_thread(tid)["messages"]
    answers = [m for m in saved if m["role"] == "assistant"]
    assert len(answers) == 2

    # Every change needs the page's token; a message that is not an answer is refused.
    assert client.post(f"/api/chat-threads/{tid}/fork", json={}).status_code == 403
    owner = next(m for m in saved if m["role"] == "user")
    bad = client.post(f"/api/chat-threads/{tid}/fork", json={"message": owner["id"]}, headers=headers)
    assert bad.status_code == 400 and "answers" in bad.json()["detail"]
    assert client.post("/api/chat-threads/nope/fork", json={}, headers=headers).status_code == 404

    r = client.post(f"/api/chat-threads/{tid}/fork", json={"message": answers[0]["id"]}, headers=headers)
    assert r.status_code == 201, r.text
    made = r.json()
    new = made["thread"]
    assert made["native"] is False and made["href"] == f"/chat?agent=opencode&thread={new}"

    fork = history.get_thread(new)
    assert (fork["agent"], fork["folder_key"], fork["model"]) == ("opencode", "scratch", "local-inkling/inkling-2-mini")
    assert fork["title"].endswith("(fork)")
    assert [m["role"] for m in fork["messages"]] == ["user", "assistant", "system"]
    assert fork["messages"][-1]["meta"] == "forked-from"
    assert fork["messages"][0]["content"] == "apple"
    back = history.get_thread(tid)["messages"][-1]
    assert (back["meta"], back["content"].split(" ")[1]) == ("forked-to", new)

    # The page cannot write a fork's lines itself.
    for meta in ("forked-from", "forked-to", "fork-session"):
        forged = client.post(f"/api/chat-threads/{new}/messages", headers=headers,
                             json={"role": "system", "content": "claude-code x", "meta": meta})
        assert forged.status_code == 400

    # The first message there takes the conversation up to that answer, once; not "pear".
    started = _start(env, thread_id=new)
    assert started["thread_id"] == new
    reply = _say(env, started["id"], "go on")
    assert "<earlier-conversation>" in reply and "forked this chat" in reply
    assert "[Owner]\napple" in reply and "pear" not in reply
    assert "earlier-conversation" not in _say(env, started["id"], "and now?").split("(previous:")[0]


# ------------------------------------------------------------------ Claude Code and Codex

def _page(client: TestClient, agent: str) -> dict:
    page = client.get(f"/chat?agent={agent}").text
    return {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}


def _ask(client, headers, chat, text):
    r = client.post(f"/api/agents/{chat.id}/prompt", json={"text": text}, headers=headers)
    assert r.status_code == 202, r.text
    _wait(lambda: not chat.busy)
    start = max(i for i, e in enumerate(chat.events) if e["type"] == "user")
    return "".join(e.get("text", "") for e in chat.events[start + 1:] if e["type"] == "text")


def _flush(client, chat):
    """Read the events once, as the page does: that saves the finished turns."""
    client.get(f"/api/agents/{chat.id}/events?after=0")


def test_claude_forks_its_own_session_from_the_last_answer(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    history = app.state.ctx.chat_history
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        r = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6",
                                             "effort": "low", "folder": "scratch", "mode": "host"}, headers=headers)
        main = app.state.agent_chats.get(r.json()["id"])
        tid = r.json()["thread_id"]
        assert "Remembered apple." in _ask(client, headers, main, "remember apple")
        _flush(client, main)
        source_sid = main.session_id

        made = client.post(f"/api/chat-threads/{tid}/fork", json={"message": ""}, headers=headers).json()
        assert made["native"] is True
        fork_thread = history.get_thread(made["thread"])
        assert [m["content"] for m in fork_thread["messages"] if m["meta"] == "fork-session"] == [source_sid]

        r2 = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low",
                                              "folder": "scratch", "mode": "host", "thread_id": made["thread"]},
                         headers=headers)
        assert r2.status_code == 200, r2.text
        forked = app.state.agent_chats.get(r2.json()["id"])
        assert forked.resumed is False and forked.session_id == ""
        assert any(e["type"] == "notice" and e["key"] == "ag_forked" for e in forked.events)
        # It knows what the source knew, in a session of its own; the source is left as it was.
        assert "Recalled: apple." in _ask(client, headers, forked, "recall")
        assert forked.session_id.startswith("claude-fork-") and forked.session_id != source_sid
        _ask(client, headers, forked, "remember pear")
        assert "Recalled: apple." in _ask(client, headers, main, "recall")
        _flush(client, forked)
        assert history.get_thread(made["thread"])["session_id"] == forked.session_id
        # No text block went with it: the session itself carried the conversation.
        first = next(e for e in forked.events if e["type"] == "user")
        assert "earlier-conversation" not in first["text"]


def test_ask_aside_is_a_read_only_throwaway_copy_of_the_running_session(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    history = app.state.ctx.chat_history
    with TestClient(app) as client:
        headers = _page(client, "claude-code")
        r = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6",
                                             "effort": "low", "folder": "scratch", "mode": "host"}, headers=headers)
        main = app.state.agent_chats.get(r.json()["id"])
        tid = r.json()["thread_id"]
        # Before the first answer there is no session to copy.
        early = client.post(f"/api/agents/{main.id}/aside", headers=headers)
        assert early.status_code == 400 and "no session" in early.json()["detail"]
        _ask(client, headers, main, "remember apple")
        _flush(client, main)
        saved_before = len(history.get_thread(tid)["messages"])

        assert client.post(f"/api/agents/{main.id}/aside").status_code == 403       # the page's token
        res = client.post(f"/api/agents/{main.id}/aside", headers=headers)
        assert res.status_code == 201, res.text
        aside = app.state.agent_chats.get(res.json()["id"])
        assert res.json()["aside_of"] == main.id and aside.read_only is True
        assert "Recalled: apple." in _ask(client, headers, aside, "recall")

        # Read-only: an edit is declined at once, with no card for the owner.
        assert "Not written." in _ask(client, headers, aside, "write aside.txt nope")
        assert not (scratch / "aside.txt").exists()
        assert not [e for e in aside.events if e["type"] == "permission"] and not aside.pending
        assert any(e["type"] == "notice" and e.get("key") == "aside_declined" for e in aside.events)
        # An aside has no aside of its own.
        assert client.post(f"/api/agents/{aside.id}/aside", headers=headers).status_code == 400

        # Nothing of it is saved: not in the chat's history, not as a session to resume.
        _flush(client, aside)
        assert len(history.get_thread(tid)["messages"]) == saved_before
        sessions = [s["session_id"] for s in db.list_chat_sessions(tmp_path / "data", "claude-code")]
        assert sessions == [main.session_id]
        assert not list(scratch.glob(f".fake-claude-{aside.session_id}.txt"))

        # Closing the main chat closes its asides.
        assert client.post(f"/api/agents/{main.id}/close", headers=headers).status_code == 200
        assert app.state.agent_chats.get(aside.id) is None


def test_codex_forks_with_thread_fork_and_an_aside_is_ephemeral(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers = _page(client, "codex")
        r = client.post("/api/agents", json={"agent": "codex", "model": "gpt-6.2-sol",
                                             "effort": "high", "folder": "scratch", "mode": "host"}, headers=headers)
        main = app.state.agent_chats.get(r.json()["id"])
        tid = r.json()["thread_id"]
        _ask(client, headers, main, "remember apple")
        _flush(client, main)

        res = client.post(f"/api/agents/{main.id}/aside", headers=headers)
        assert res.status_code == 201, res.text
        aside = app.state.agent_chats.get(res.json()["id"])
        assert "apple" in _ask(client, headers, aside, "recall")
        assert "Edit declined." in _ask(client, headers, aside, "edit nope.txt body")
        assert not (scratch / "nope.txt").exists() and not aside.pending

        made = client.post(f"/api/chat-threads/{tid}/fork", json={}, headers=headers).json()
        assert made["native"] is True
        r2 = client.post("/api/agents", json={"agent": "codex", "model": "gpt-6.2-sol", "effort": "high",
                                              "folder": "scratch", "mode": "host", "thread_id": made["thread"]},
                         headers=headers)
        forked = app.state.agent_chats.get(r2.json()["id"])
        assert forked.session_id.startswith("codex-fork-") and forked.session_id != main.session_id
        assert "apple" in _ask(client, headers, forked, "recall")

        forks = (scratch / ".fake-codex-forks.txt").read_text(encoding="utf-8").splitlines()
        assert [line.split(" ")[2:] for line in forks] == [["ephemeral=True", "untrusted"],
                                                          ["ephemeral=False", "untrusted"]]
        assert all(line.split(" ")[0] == main.session_id for line in forks)
        assert "SECRET_CODEX" not in json.dumps(aside.events)


def test_ask_aside_is_for_claude_and_codex_only(env):  # noqa: F811
    first = _start(env)
    _say(env, first["id"], "hello")
    r = env["client"].post(f"/api/agents/{first['id']}/aside", headers=env["headers"])
    assert r.status_code == 400 and "Claude Code and Codex" in r.json()["detail"]
