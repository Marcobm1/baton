"""GN-166: "Continue in…" another agent with a handoff, and "Compact first, then send".

The source chat here is a saved Claude Code thread (no Claude needed); the chat that
carries it on is the fake ACP agent behind OpenCode, which repeats what it was sent,
as in test_chat_mode_switch.py.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from baton import chat_continue, chat_handover, i18n
from baton.chat_queue import PromptQueue
from test_chat_mode_switch import _say, _start, env  # noqa: F401  (the fake ACP agent)

ROOT = Path(__file__).resolve().parents[1]


def _source(env, folder_key="scratch", folder_label="scratch (Baton)"):   # noqa: F811
    """A Claude Code chat that hit its limit: two exchanges, a settings line and the limit."""
    history = env["app"].state.ctx.chat_history
    th = history.create_thread(agent="claude-code", model="opus", folder_key=folder_key,
                               folder_label=folder_label, title="Fix the login bug")
    history.append_message(th["id"], "user", "the login fails with a 500")
    history.append_message(th["id"], "assistant", "It is the session cookie: SameSite is missing.")
    history.append_message(th["id"], "system", "opus high", meta="settings")
    history.append_message(th["id"], "user", "fix it")
    history.append_message(th["id"], "system", "Claude AI usage limit reached", meta="usage-limit")
    return th["id"]


# ------------------------------------------------------------------ the handoff text

def test_the_handoff_names_the_other_agent_and_keeps_only_what_was_said():
    messages = [
        {"role": "user", "content": "the login fails"},
        {"role": "assistant", "content": "It is the cookie."},
        {"role": "system", "content": "opus high", "meta": "settings"},
        {"role": "assistant", "content": "   "},
    ]
    text = chat_handover.handoff(messages, "Claude Code", "baton")
    assert text.startswith("<earlier-conversation>") and text.endswith("</earlier-conversation>")
    assert "another coding agent, Claude Code, in this same folder (baton)" in text
    assert "[Owner]\nthe login fails" in text and "[Claude Code]\nIt is the cookie." in text
    # Its answers are not this agent's own words, and Baton's lines are left out.
    assert "[You]" not in text and "opus high" not in text
    assert chat_handover.handoff([{"role": "system", "content": "x"}], "Codex", "") == ""
    # The mode switch (GN-46) reads as before.
    same = chat_handover.transcript(messages, "confirm", "full")
    assert "[You]\nIt is the cookie." in same and "earlier session of the same chat" in same


def test_a_long_conversation_loses_its_oldest_messages_but_the_first():
    messages = [{"role": "user", "content": f"message {i} " + "x" * 3000} for i in range(20)]
    text = chat_handover.handoff(messages, "Codex", "repo")
    assert "message 19" in text and "message 1 " not in text and "were left out" in text
    assert "message 0 " in text              # what he asked for first always goes (HX-92)
    assert len(text) < chat_handover.MAX_TOTAL_CHARS + 2000


# ------------------------------------------------------------------ links and targets

def test_link_lines_round_trip_and_odd_ones_are_ignored():
    line = chat_continue.link_text("codex", "abc_DEF-123", "  Fix\nthe   bug ")
    assert line == "codex abc_DEF-123 Fix the bug"
    assert chat_continue.parse_link(line) == {"agent": "codex", "thread": "abc_DEF-123", "title": "Fix the bug"}
    assert chat_continue.parse_link("codex abc") == {"agent": "codex", "thread": "abc", "title": ""}
    for bad in ("", "nobody abc", "codex ../../etc", "codex"):
        assert chat_continue.parse_link(bad) is None


def test_the_handoff_waits_for_the_first_message_only():
    link = {"role": "system", "meta": chat_continue.FROM_META, "content": "claude-code src1 Title"}
    assert chat_continue.source_link({"messages": [link]})["thread"] == "src1"
    assert chat_continue.source_link({"messages": [link, {"role": "user", "content": "hi"}]}) is None
    assert chat_continue.source_link({"messages": []}) is None and chat_continue.source_link(None) is None


def test_targets_are_ranked_by_quota_left_and_a_work_folder_takes_fewer():
    available = {"claude-code": "", "codex": "", "gemini": "", "opencode": ""}
    windows = [
        {"provider": "codex", "kind": "5h", "left": 30.0, "verdict": "ok"},
        {"provider": "gemini", "kind": "day", "left": 80.0, "verdict": "ok"},
        {"provider": "claude", "kind": "5h", "left": 0.0, "verdict": "exhausted"},
    ]
    got = chat_continue.targets("claude-code", "baton", available, windows)
    # Most left first; no reading after the readings; the source is not offered.
    assert [t["agent"] for t in got] == ["gemini", "codex", "opencode"]
    assert got[0] == {"agent": "gemini", "label": "Gemini", "left": 80.0}
    # A work folder takes only the agents that may work there without a review.
    assert [t["agent"] for t in chat_continue.targets("codex", "folder:desk", available, windows)] == ["gemini"]
    # An agent that is not installed, or whose quota is used up, is not offered.
    assert [t["agent"] for t in chat_continue.targets("codex", "baton", {**available, "gemini": "missing"},
                                                       windows)] == ["opencode"]


def test_check_refuses_what_cannot_be_carried_on():
    agents = ("opencode", "gemini", "claude-code", "codex")
    said = [{"role": "user", "content": "hi"}]
    ok = {"agent": "claude-code", "folder_key": "baton", "messages": said}

    def refused(source, target):
        try:
            chat_continue.check(source, target, agents)
        except chat_continue.ContinueError as exc:
            return exc.key
        return ""

    assert refused(ok, "codex") == ""
    assert refused(None, "codex") == "cont_err_thread"
    assert refused({**ok, "agent": "local"}, "codex") == "cont_err_source"
    assert refused({**ok, "folder_key": ""}, "codex") == "cont_err_source"
    assert refused(ok, "claude-code") == "cont_err_agent" and refused(ok, "local") == "cont_err_agent"
    assert refused({**ok, "folder_key": "folder:desk"}, "opencode") == "cont_err_folder"
    assert refused({**ok, "messages": [{"role": "system", "content": "x"}]}, "codex") == "cont_err_empty"


# ------------------------------------------------------------------ the routes

def test_continue_in_makes_a_linked_chat_whose_first_message_carries_the_conversation(env):  # noqa: F811
    client, headers, history = env["client"], env["headers"], env["app"].state.ctx.chat_history
    src = _source(env)

    targets = client.get(f"/api/chat-threads/{src}/continue").json()["targets"]
    assert "opencode" in [t["agent"] for t in targets] and "claude-code" not in [t["agent"] for t in targets]

    # Every change needs the page's token; the same agent or an unknown chat is refused.
    assert client.post(f"/api/chat-threads/{src}/continue", json={"agent": "opencode"}).status_code == 403
    same = client.post(f"/api/chat-threads/{src}/continue", json={"agent": "claude-code"}, headers=headers)
    assert same.status_code == 400 and "another chat agent" in same.json()["detail"]
    assert client.post("/api/chat-threads/nope/continue", json={"agent": "opencode"},
                       headers=headers).status_code == 404

    r = client.post(f"/api/chat-threads/{src}/continue", json={"agent": "opencode"}, headers=headers)
    assert r.status_code == 201, r.text
    made = r.json()
    new = made["thread"]
    assert made["agent"] == "opencode" and made["href"] == f"/chat?agent=opencode&thread={new}"

    # Linked both ways, in the same folder and with the same title; nothing was sent.
    target = history.get_thread(new)
    assert (target["agent"], target["folder_key"], target["title"]) == ("opencode", "scratch", "Fix the login bug")
    assert [(m["role"], m["meta"], m["content"]) for m in target["messages"]] == [
        ("system", "continued-from", f"claude-code {src} Fix the login bug")]
    back = history.get_thread(src)["messages"][-1]
    assert (back["meta"], back["content"]) == ("continued-to", f"opencode {new} Fix the login bug")

    # The page cannot write those links itself.
    forged = client.post(f"/api/chat-threads/{new}/messages", headers=headers,
                         json={"role": "system", "content": f"claude-code {src}", "meta": "continued-from"})
    assert forged.status_code == 400

    # The owner's first message there takes the conversation along, once.
    started = _start(env, thread_id=new)
    assert started["thread_id"] == new
    reply = _say(env, started["id"], "go on")
    assert "<earlier-conversation>" in reply and "another coding agent, Claude Code" in reply
    assert "[Owner]\nthe login fails with a 500" in reply
    assert "[Claude Code]\nIt is the session cookie" in reply
    assert "usage limit" not in reply and "opus high" not in reply
    assert "earlier-conversation" not in _say(env, started["id"], "and now?").split("(previous:")[0]
    # Saved as typed: the block never shows as the owner's words.
    saved = [m["content"] for m in history.get_thread(new)["messages"] if m["role"] == "user"]
    assert saved == ["go on", "and now?"]


def test_a_work_folder_chat_is_not_carried_to_an_agent_that_cannot_work_there(env):  # noqa: F811
    src = _source(env, folder_key="folder:desk", folder_label="Desk")
    r = env["client"].post(f"/api/chat-threads/{src}/continue", json={"agent": "opencode"}, headers=env["headers"])
    assert r.status_code == 400 and "work folder" in r.json()["detail"]
    assert all(t["agent"] != "opencode"
               for t in env["client"].get(f"/api/chat-threads/{src}/continue").json()["targets"])


def test_a_thread_started_again_is_told_what_was_said_in_both(env):  # noqa: F811
    """HX-83: an agent that keeps no session knows nothing when it is opened again (until then, nobody said so)."""
    client, headers = env["client"], env["headers"]
    src = _source(env)
    new = client.post(f"/api/chat-threads/{src}/continue", json={"agent": "opencode"}, headers=headers).json()["thread"]
    first = _start(env, thread_id=new)
    _say(env, first["id"], "hello")
    client.post(f"/api/agents/{first['id']}/close", headers=headers)
    again = _start(env, thread_id=new)
    told = _say(env, again["id"], "again")
    assert "goes on after a pause" in told and "[Owner]\nhello" in told
    assert "another coding agent" in told.split("goes on after a pause")[0]
    client.post(f"/api/agents/{again['id']}/close", headers=headers)
    client.post(f"/api/chat-threads/{new}/fresh", headers=headers)               # he starts over: neither
    assert "earlier-conversation" not in _say(env, _start(env, thread_id=new)["id"], "third")


# ------------------------------------------------------------------ compact first, then send

class _Chat(PromptQueue):
    def __init__(self, events):
        self.cond = threading.Condition()
        self.events = events
        self._queue_init()


def test_a_compaction_the_agent_never_confirmed_holds_the_message_behind_it():
    assert _Chat([{"type": "compact"}, {"type": "compacted"}, {"type": "done"}])._turn_ended_well() is True
    assert _Chat([{"type": "compact"}, {"type": "done"}])._turn_ended_well() is False
    assert _Chat([{"type": "compact"}, {"type": "error"}, {"type": "done"}])._turn_ended_well() is False
    # An ordinary turn reads as before.
    assert _Chat([{"type": "user"}, {"type": "done"}])._turn_ended_well() is True
    assert _Chat([{"type": "compact"}, {"type": "compacted"}, {"type": "done"},
                  {"type": "user"}, {"type": "done"}])._turn_ended_well() is True


def test_compact_first_then_send_compacts_then_delivers_the_message(env):  # noqa: F811
    client, headers = env["client"], env["headers"]
    made = _start(env)
    cid = made["id"]
    _say(env, cid, "hola")
    # The page's two taps in a row: compact, then the message, which waits for it.
    assert client.post(f"/api/agents/{cid}/compact", headers=headers).status_code == 202
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": "next"}, headers=headers).status_code == 202
    chat = env["chats"].get(cid)
    deadline = time.time() + 15
    while time.time() < deadline and (chat.busy or chat.queue):
        time.sleep(0.02)
    kinds = [e["type"] for e in chat.events]
    assert kinds.index("compacted") < max(i for i, k in enumerate(kinds) if k == "user")
    replies = "".join(e.get("text", "") for e in chat.events if e["type"] == "text")
    assert "next" in replies and not chat.queue


# ------------------------------------------------------------------ the page

def test_strings_exist_in_both_languages():
    keys = ("cont_menu", "cont_title", "cont_loading", "cont_none", "cont_no_reading", "cont_help", "cont_from",
            "cont_to", "cont_first", "cont_err_thread", "cont_err_source", "cont_err_agent", "cont_err_folder",
            "cont_err_empty", "cont_err_missing", "limit_continue", "ctx_send_title", "ctx_send_compact",
            "ctx_send_anyway", "ctx_send_cancel", "ctx_send_help")
    for lang in ("en", "es"):
        for key in keys:
            assert i18n.STRINGS[lang][key], (lang, key)


def test_the_page_offers_continue_in_and_compact_first(env):  # noqa: F811
    html = (ROOT / "baton" / "templates" / "chat.html").read_text(encoding="utf-8")
    block = html.split("data-continue-in")[0].rsplit("{% if", 1)[1]
    assert block.lstrip().startswith("is_agent")
    page = env["client"].get("/chat?agent=opencode").text
    assert "data-continue-in hidden" in page and '"limit_continue":' in page and '"agent_labels":' in page
    agents = (ROOT / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    assert "offerCompact(content, imgs, docs, files)" in agents and "continueIn: threadId ? continueIn : null" in agents
    assert '"/continue"' in agents and "cont_first" in agents
    common = (ROOT / "baton" / "static" / "chat-common.js").read_text(encoding="utf-8")
    assert "createContinueCard" in common and "opts.continueIn(other.agent" in common
