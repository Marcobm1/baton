"""GN-163: Claude Code can ask the owner questions with tappable options.

`AskUserQuestion` reaches Baton as a `can_use_tool` request (seen on claude.exe
2.1.331); Baton shows a card and answers only with what the owner chose. Allow is
not an answer, and no answer in time is a denial, never a guess.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import chat_approvals, chat_claude, chat_questions
from baton.chat_claude import claude_chat_command
from baton.notify import Notifier

from test_agents_phase2 import _events, _make_app, _wait

QUESTIONS = {"questions": [
    {"question": "What is your favourite colour?", "header": "Colour", "multiSelect": False,
     "options": [{"label": "Red", "description": "Choose Red"}, {"label": "Blue", "description": "Choose Blue"}]},
    {"question": "Which fruits do you like?", "header": "Fruits", "multiSelect": True,
     "options": [{"label": "Apple", "description": ""}, {"label": "Pear", "description": ""},
                 {"label": "Plum", "description": ""}]},
]}
COLOUR, FRUITS = (q["question"] for q in QUESTIONS["questions"])


# ------------------------------------------------------------------ parsing
def test_parse_keeps_the_question_text_and_cleans_the_rest():
    qs = chat_questions.parse(QUESTIONS)
    assert [q["question"] for q in qs] == [COLOUR, FRUITS]
    assert qs[0] == {"question": COLOUR, "header": "Colour", "multi": False, "options": [
        {"label": "Red", "description": "Choose Red"}, {"label": "Blue", "description": "Choose Blue"}]}
    assert qs[1]["multi"] is True
    # A repeated label shows once; more than four questions are cut to four.
    many = {"questions": [{"question": f"Q{i}?", "options": [{"label": "A"}, {"label": "A"}]} for i in range(6)]}
    parsed = chat_questions.parse(many)
    assert len(parsed) == chat_questions.MAX_QUESTIONS and parsed[0]["options"] == [{"label": "A", "description": ""}]


@pytest.mark.parametrize("bad", [
    None, {}, {"questions": "x"}, {"questions": [1]}, {"questions": [{"question": ""}]},
    {"questions": [{"question": "Same?"}, {"question": "Same?"}]},     # answers are keyed by text
    {"questions": [{"question": "x" * 1001}]},
])
def test_parse_refuses_what_it_cannot_show(bad):
    assert chat_questions.parse(bad) == []


def test_build_answers_joins_several_choices_like_claude_code():
    qs = chat_questions.parse(QUESTIONS)
    got = chat_questions.build_answers(qs, [{"choices": ["Blue"]}, {"choices": ["Pear", "Apple"]}])
    # In the question's order, joined with ", " (what 2.1.331 reads back).
    assert got == {COLOUR: "Blue", FRUITS: "Apple, Pear"}
    got = chat_questions.build_answers(qs, [{"other": "  green \n please "}, {"choices": ["Plum"], "other": "kiwi"}])
    assert got == {COLOUR: "green please", FRUITS: "Plum, kiwi"}


@pytest.mark.parametrize("replies", [
    [{"choices": ["Blue"]}],                                       # one answer missing
    [{"choices": ["Blue", "Red"]}, {"choices": ["Plum"]}],         # two for a single choice
    [{"choices": ["Blue"], "other": "x"}, {"choices": ["Plum"]}],  # option and own words, single
    [{"choices": ["Green"]}, {"choices": ["Plum"]}],               # not an option
    [{"choices": []}, {"choices": ["Plum"]}],                      # empty
    [{"choices": "Blue"}, {"choices": ["Plum"]}],
    "Blue",
])
def test_build_answers_refuses_what_does_not_fit(replies):
    with pytest.raises(chat_questions.AnswerError):
        chat_questions.build_answers(chat_questions.parse(QUESTIONS), replies)


def test_summary_and_telegram_lines():
    qs = chat_questions.parse(QUESTIONS)
    assert chat_questions.summary(qs) == COLOUR + " (+1)"
    lines = chat_questions.notification_lines(qs)
    assert lines[0].endswith(COLOUR) and lines[1].strip() == "Red / Blue"


# ------------------------------------------------------------ the command
def test_the_tool_is_no_longer_disabled_and_full_mode_still_asks_over_stdio():
    cmd = claude_chat_command("m", binary="/usr/bin/claude")
    assert "AskUserQuestion" not in cmd and "--disallowedTools" not in cmd
    full = claude_chat_command("m", binary="/usr/bin/claude", mode="full")
    assert "--dangerously-skip-permissions" in full
    assert full[full.index("--permission-prompt-tool") + 1] == "stdio"


# ------------------------------------------------- the conversation object
class Sent:
    def __init__(self):
        self.messages: list[dict] = []

    def send(self, msg):
        self.messages.append(msg)

    def close(self):
        pass


def make_chat(timeout: float = 600.0):
    chat = chat_claude.ClaudeChat(id="c1", folder=".", folder_label="ws", model="m", effort="low",
                                  permission_timeout=timeout)
    chat.client = Sent()
    return chat


def ask(chat, tool_input=QUESTIONS, rid="r1"):
    chat._on_message({"type": "control_request", "request_id": rid, "request": {
        "subtype": "can_use_tool", "tool_name": "AskUserQuestion", "display_name": "AskUserQuestion",
        "input": tool_input, "tool_use_id": "toolu_1", "requires_user_interaction": True}})


def reply_of(chat):
    return chat.client.messages[-1]["response"]["response"]


def question_event(chat):
    return next(e for e in chat.events if e["type"] == "question")


def test_a_question_becomes_a_card_and_waits():
    chat = make_chat()
    ask(chat)
    ev = question_event(chat)
    assert ev["id"] in chat.pending and ev["tool"] == "toolu_1"
    assert [q["question"] for q in ev["questions"]] == [COLOUR, FRUITS]
    assert ev["title"] == COLOUR + " (+1)" and ev["expires"] > 0
    assert not [e for e in chat.events if e["type"] == "permission"]    # not an Allow / Deny card
    assert chat.client.messages == []                                     # nothing answered yet
    chat.close()


def test_the_owner_s_answers_go_back_in_updated_input():
    chat = make_chat()
    ask(chat)
    qid = question_event(chat)["id"]
    assert chat.reply(qid, [{"choices": ["Blue"]}, {"choices": ["Apple", "Pear"]}])
    sent = chat.client.messages[-1]["response"]
    assert sent["request_id"] == "r1"
    assert sent["response"] == {"behavior": "allow", "updatedInput": {
        **QUESTIONS, "answers": {COLOUR: "Blue", FRUITS: "Apple, Pear"}}}
    assert "updatedPermissions" not in sent["response"]
    done = [e for e in chat.events if e["type"] == "permission_done"]
    assert done == [{"seq": done[0]["seq"], "ts": done[0]["ts"], "type": "permission_done", "id": qid, "outcome": "replied",
                     "answers": {COLOUR: "Blue", FRUITS: "Apple, Pear"}}]
    assert not chat.pending and not chat._questions
    assert not chat.reply(qid, [{"choices": ["Red"]}, {"choices": ["Plum"]}])     # works once


def test_wrong_answers_change_nothing():
    chat = make_chat()
    ask(chat)
    qid = question_event(chat)["id"]
    with pytest.raises(chat_questions.AnswerError):
        chat.reply(qid, [{"choices": ["Green"]}, {"choices": ["Plum"]}])
    assert qid in chat.pending and chat.client.messages == []
    chat.close()


def test_allow_is_not_an_answer():
    chat = make_chat()
    ask(chat)
    qid = question_event(chat)["id"]
    assert not chat.answer(qid, True)
    assert qid in chat.pending and chat.client.messages == []
    chat.close()


def test_skip_timeout_and_cancel_deny_without_answers():
    chat = make_chat()
    ask(chat)
    qid = question_event(chat)["id"]
    assert chat.answer(qid, False, note="ask me later")
    assert reply_of(chat) == {"behavior": "deny", "message": "The user chose not to answer. The user's note: ask me later"}
    assert chat.events[-1]["outcome"] == "skipped"

    chat = make_chat(timeout=0.05)
    ask(chat)
    _wait(lambda: not chat.pending, 5)
    assert reply_of(chat) == {"behavior": "deny", "message": "The user did not answer in time."}
    assert chat.events[-1]["outcome"] == "timeout"

    chat = make_chat()
    ask(chat)
    chat.close()
    assert reply_of(chat) == {"behavior": "deny", "message": "Cancelled by user."}


def test_questions_baton_cannot_show_are_refused_at_once():
    chat = make_chat()
    ask(chat, {"questions": []})
    assert reply_of(chat)["behavior"] == "deny"
    assert "plain text" in reply_of(chat)["message"]
    assert not chat.pending and not [e for e in chat.events if e["type"] == "question"]


def test_the_inbox_lists_a_question_and_knows_when_it_was_answered():
    chat = make_chat()
    chat.alive = True
    ask(chat)
    qid = question_event(chat)["id"]
    [item] = chat_approvals.pending([chat])
    assert item["kind"] == "question" and item["title"] == COLOUR + " (+1)"
    assert chat_approvals.state(chat, qid) == chat_approvals.PENDING
    chat.reply(qid, [{"choices": ["Red"]}, {"choices": ["Plum"]}])
    assert chat_approvals.pending([chat]) == []
    assert chat_approvals.state(chat, qid) == chat_approvals.ANSWERED


# ------------------------------------------------------------- Telegram
def test_telegram_shows_the_question_with_no_allow_button():
    notifier = Notifier(telegram_bot_token="dummy-token", telegram_chat_id="1", lang="en")
    sent: list[tuple] = []
    notifier.send_async = lambda title, body, **kw: sent.append((title, body, kw))

    class NoButtons:
        def buttons(self, *a):
            raise AssertionError("a question never gets Allow once / Deny buttons")

    notifier.approvals = NoButtons()
    info = {"chat_id": "c1", "id": "q1", "kind": "question", "agent_label": "Claude Code", "folder": "ws",
            "title": COLOUR, "questions": chat_questions.parse(QUESTIONS)}
    notifier.notify_permission(info)
    [(title, body, kw)] = sent
    assert "Question waiting" in title and "Claude Code" in title
    assert COLOUR in body and "Red / Blue" in body and "never answered for you" in body
    assert kw.get("reply_markup") is None


# ------------------------------------------------- end to end, fake CLI
def test_end_to_end_ask_answer_and_skip(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        page = client.get("/chat?agent=claude-code").text
        headers = {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}
        r = client.post("/api/agents", json={"agent": "claude-code", "model": "claude-sonnet-4-6",
                                             "effort": "low", "folder": "scratch", "mode": "host"}, headers=headers)
        assert r.status_code == 200, r.text
        cid = r.json()["id"]
        chat = app.state.agent_chats.get(cid)

        assert client.post(f"/api/agents/{cid}/prompt", json={"text": "ask"}, headers=headers).status_code == 202
        _wait(lambda: bool(chat.pending))
        qid = next(iter(chat.pending))
        # It is in "Needs attention" as a question.
        assert "attn-question" in client.get("/").text
        # Allow through the approval endpoint is refused; wrong answers are a 400.
        assert client.post(f"/api/agents/{cid}/permission", json={"id": qid, "allow": True},
                           headers=headers).status_code == 400
        bad = client.post(f"/api/agents/{cid}/question", json={"id": qid, "answers": [{"choices": ["Green"]}]},
                          headers=headers)
        assert bad.status_code == 400 and qid in chat.pending
        ok = client.post(f"/api/agents/{cid}/question", json={"id": qid, "answers": [
            {"choices": ["Blue"]}, {"choices": ["Apple"], "other": "kiwi"}]}, headers=headers)
        assert ok.status_code == 200, ok.text
        _wait(lambda: not chat.busy)
        # Once only: a second answer says it was already answered.
        again = client.post(f"/api/agents/{cid}/question", json={"id": qid, "answers": [
            {"choices": ["Red"]}, {"choices": ["Plum"]}]}, headers=headers)
        assert again.status_code == 409
        evs = _events(client, cid)
        assert any(e["type"] == "question" for e in evs)
        text = "".join(e["text"] for e in evs if e["type"] == "text")
        assert f'"{COLOUR}"="Blue"' in text and f'"{FRUITS}"="Apple, kiwi"' in text
        tool = [e for e in evs if e["type"] == "tool" and e["name"] == "AskUserQuestion"][-1]
        assert tool["title"] == COLOUR + " (+1)" and tool["status"] == "completed"

        # Skipping tells Claude the owner chose not to answer.
        assert client.post(f"/api/agents/{cid}/prompt", json={"text": "ask"}, headers=headers).status_code == 202
        _wait(lambda: bool(chat.pending))
        qid2 = next(iter(chat.pending))
        assert client.post(f"/api/agents/{cid}/question", json={"id": qid2, "skip": True},
                           headers=headers).status_code == 200
        _wait(lambda: not chat.busy)
        text = "".join(e["text"] for e in _events(client, cid) if e["type"] == "text")
        assert "No answer: The user chose not to answer." in text
        # Unknown ids are not questions.
        assert client.post(f"/api/agents/{cid}/question", json={"id": "nope", "skip": True},
                           headers=headers).status_code == 404
        client.post(f"/api/agents/{cid}/close", headers=headers)


def test_the_page_draws_the_card_and_carries_its_words():
    from pathlib import Path
    js = (Path(chat_claude.__file__).parent / "static" / "chat-common.js").read_text(encoding="utf-8")
    assert "function onQuestion(" in js and "onQuestion: onQuestion" in js
    agents = (Path(chat_claude.__file__).parent / "static" / "agents-chat.js").read_text(encoding="utf-8")
    assert '"/question"' in agents and 'ev.type === "question"' in agents
    from baton.i18n import strings
    for lang in ("en", "es"):
        t = strings(lang)
        for key in ("title", "of", "multi", "other", "next", "back", "send", "skip", "expires", "replied"):
            assert t["ag_q_" + key]
        assert t["attn_question"]

