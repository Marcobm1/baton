"""AO-04: a running task asks the owner a question with `baton ask` and waits.

A fake answerer (a thread that answers the way the page or Telegram would) against a
real outbox session: answered, timed out with and without a default, an answer after the
task ended, the sixth question refused. Then the hostile file, Needs you, the page, the
Telegram buttons, the CLI and a real run whose fake agent calls the real `baton ask`."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest

from baton import outbox, task_card, task_questions
from baton import runner as runner_mod
from baton.__main__ import main
from baton.agents import build_prompt
from baton.notify import Notifier
from baton.routes.tasks import _task_snapshot
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.telegram_approvals import ANSWERED_HERE, IGNORED, UNKNOWN, TelegramApprovals

from test_gn226_quota_hold import make_repo, wait
from test_gn228_subagents import _app

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "123456:SECRET_BOT_TOKEN"
OWNER = "987654321"


def _task(**kw) -> Task:
    base = dict(id="t1", repo="x/demo", title="T", details="", agent="claude-code", where="local",
                created_at=1.0, status="running")
    return Task(**{**base, **kw})


@pytest.fixture
def quick(monkeypatch):
    """Short waits, so a timeout takes a fraction of a second."""
    monkeypatch.setattr(task_questions, "WAIT_MIN", 0.1)
    monkeypatch.setattr(task_questions, "GRACE", 0.05)
    monkeypatch.setattr(task_questions, "POLL", 0.02)


class Answerer(threading.Thread):
    """Waits for the task's first open question and answers it like the page would."""

    def __init__(self, task: Task, text: str, *, free: bool = False, via: str = "page"):
        super().__init__(daemon=True)
        self.task, self.text, self.free, self.via = task, text, free, via
        self.result = ""

    def run(self) -> None:
        end = time.time() + 10
        while time.time() < end:
            q = task_questions.pending(self.task.questions)
            if q is not None:
                self.result = task_questions.answer(self.task.id, q["id"], self.text, free=self.free, via=self.via)
                return
            time.sleep(0.02)


def _session(tmp_path, task, events=None):
    saved: list[int] = []
    on_event = (lambda t, q, e: events.append((e, q["state"]))) if events is not None else None
    return outbox.session({}, tmp_path, task, lambda t: saved.append(len(t.questions)),
                          interval=0.03, on_question=on_event)


# ------------------------------------------------------------------ the four cases of the check

def test_answered_on_the_page_reaches_the_agent(tmp_path):
    task, events = _task(), []
    with _session(tmp_path, task, events) as env:
        answerer = Answerer(task, "SQLite")
        answerer.start()
        got = task_questions.ask("Use SQLite or JSON?", ["SQLite", "JSON"], "JSON", 30, folder=env[outbox.ENV])
        answerer.join()
    assert got == ("answered", "SQLite") and answerer.result == task_questions.OK
    q = task.questions[0]
    assert (q["state"], q["answer"], q["via"], q["options"], q["default"]) == (
        "answered", "SQLite", "page", ["SQLite", "JSON"], "JSON")
    assert events == [("asked", "pending"), ("settled", "answered")]
    assert task.reports == []                       # a question is not a report


def test_timed_out_with_a_default_and_without_one(tmp_path, quick):
    task, events = _task(), []
    with _session(tmp_path, task, events) as env:
        started = time.monotonic()
        assert task_questions.ask("Which?", ["A", "B"], "B", 0.4, folder=env[outbox.ENV]) == ("default", "B")
        assert task_questions.ask("Free?", [], "", 0.4, folder=env[outbox.ENV]) == ("pending", "")
        assert time.monotonic() - started < 3
        end = time.time() + 10                     # a slow computer sees the second one later
        while [q["state"] for q in task.questions] != ["expired", "expired"] and time.time() < end:
            time.sleep(0.02)
        assert [q["state"] for q in task.questions] == ["expired", "expired"]
        late = task_questions.answer(task.id, task.questions[0]["id"], "A")
    assert late == task_questions.CLOSED
    assert ("settled", "expired") in events


def test_an_answer_after_the_task_ended_is_refused(tmp_path):
    task, events = _task(), []
    with _session(tmp_path, task, events) as env:
        outbox.drop({"kind": "question", "text": "Still there?", "options": ["Yes", "No"], "wait": 60},
                    env[outbox.ENV])
        end = time.time() + 5
        while not task.questions and time.time() < end:
            time.sleep(0.02)
        qid = task.questions[0]["id"]
        assert task_card.needs_owner(task)
    # The agent is gone and so is its outbox: the answer reaches nobody and nothing is written.
    assert task_questions.answer(task.id, qid, "Yes") == task_questions.GONE
    assert task.questions[0]["state"] == "ended" and events[-1] == ("settled", "ended")
    assert not task_card.needs_owner(task)


def test_the_sixth_question_is_refused_at_once(tmp_path):
    task, notes = _task(), []
    with outbox.session({}, tmp_path, task, lambda t: None, notes.append, interval=0.03) as env:
        for i in range(task_questions.TASK_MAX):
            outbox.drop({"kind": "question", "text": f"Q{i}", "wait": 60}, env[outbox.ENV])
        end = time.time() + 5
        while len(task.questions) < task_questions.TASK_MAX and time.time() < end:
            time.sleep(0.02)
        started = time.monotonic()
        how, why = task_questions.ask("Sixth?", ["A"], "A", 30, folder=env[outbox.ENV])
        assert time.monotonic() - started < 5
    assert how == "refused" and "5 questions" in why
    assert len(task.questions) == task_questions.TASK_MAX
    assert notes == ["== Agent questions: 5 asked, 0 answered, 5 without an answer, 1 refused past the limit of 5"]


# ------------------------------------------------------------------ hostile input and answers

def test_the_question_is_cleaned_like_a_report_and_a_bad_one_is_invalid():
    q = task_questions.parse({"kind": "question", "text": "Use\nhttps://evil.example key=sk-ant-abcdefghijklmnopqrstuv?",
                              "options": ["A‮", "B"], "default": "B", "wait": 99999})
    assert "evil.example" not in q["text"] and outbox.LINK in q["text"] and "sk-ant-" not in q["text"]
    assert "\n" not in q["text"] and q["options"] == ["A", "B"] and q["wait"] == task_questions.WAIT_MAX
    for bad in ({"text": "x", "options": ["A", "A"]}, {"text": "x", "options": ["A"], "default": "C"},
                {"text": "", "options": []}, {"text": "x", "options": "A"}, {"text": "x", "wait": True},
                {"text": "x", "options": [str(i) for i in range(task_questions.OPTIONS_MAX + 1)]}):
        assert task_questions.parse({"kind": "question", **bad}).get("invalid"), bad
    assert outbox.parse(json.dumps({"kind": "question", "text": "ok?"}).encode())["kind"] == "question"


def test_a_bad_question_file_is_refused_quickly(tmp_path):
    task = _task()
    with _session(tmp_path, task) as env:
        path = outbox.drop({"kind": "question", "text": "x", "options": ["A", "A"]}, env[outbox.ENV])
        reply = path.with_name(path.stem + task_questions.SUFFIX)
        end = time.time() + 5
        while not reply.exists() and time.time() < end:
            time.sleep(0.02)
        assert json.loads(reply.read_text(encoding="utf-8"))["status"] == "refused"
    assert task.questions == []


def test_telegram_needs_an_option_the_page_may_write_and_a_replaced_folder_gets_nothing(tmp_path, monkeypatch):
    task = _task()
    with _session(tmp_path, task) as env:
        outbox.drop({"kind": "question", "text": "Which?", "options": ["A", "B"], "wait": 60}, env[outbox.ENV])
        end = time.time() + 5
        while not task.questions and time.time() < end:
            time.sleep(0.02)
        qid = task.questions[0]["id"]
        assert task_questions.answer(task.id, qid, "C", free=False, via="telegram") == task_questions.INVALID
        assert task_questions.answer(task.id, qid, "   ", free=True) == task_questions.INVALID
        assert task_questions.answer(task.id, "../../x", "A") == task_questions.UNKNOWN
        assert task_questions.answer(task.id, "1-0000000a", "A") == task_questions.UNKNOWN
        monkeypatch.setattr(outbox, "_is_link", lambda path: True)        # the agent swapped the folder
        assert task_questions.answer(task.id, qid, "A") == task_questions.FAILED
        monkeypatch.undo()
        assert task_questions.answer(task.id, qid, "Neither: use YAML", free=True) == task_questions.OK
        assert task_questions.answer(task.id, qid, "A") == task_questions.CLOSED
    assert task.questions[0]["answer"] == "Neither: use YAML"


# ------------------------------------------------------------------ Needs you and the page

def _question(state="pending", text="Use SQLite or JSON?", deadline=None):
    return {"id": "1700-0000000a", "text": text, "options": ["SQLite", "JSON"], "default": "JSON",
            "asked_at": time.time() - 5, "deadline": deadline or time.time() + 300, "state": state,
            "answer": "", "answered_at": None, "via": ""}


def test_needs_you_lists_a_running_task_with_an_open_question(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_task(id="ask", title="Asking", questions=[_question()]))
    store.save(_task(id="old", title="Expired", questions=[_question(deadline=time.time() - 1)]))
    # A question text cannot pass for an open one in the cheap pre-filter.
    store.save(_task(id="sly", title="Sly", questions=[_question(state="answered", text='"state": "pending"')]))
    store.save(_task(id="calm", title="Calm"))
    waiting = {t.id: t for t in store.maybe_waiting_on_owner()}
    assert set(waiting) == {"ask", "old"}
    assert task_card.needs_owner(waiting["ask"]) and not task_card.needs_owner(waiting["old"])
    assert task_card.needs_owner_key(waiting["ask"]) == "ask:ask-1700-0000000a"
    items = task_card.next_for_you(list(waiting.values()))
    assert [x["key"] for x in items] == ["ask:ask-1700-0000000a"]
    row = task_card.card(store.get("ask"), time.time(), {"running_for": "%s", "last_step_ago": "%s"})
    assert row["line2"] == {"kind": "turn", "text": "Use SQLite or JSON?"} and row["needs_key"]


def test_the_task_page_shows_the_question_and_takes_the_answer(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    hostile = _question(text="<script>alert(1)</script> Use SQLite?")
    store.save(_task(id="run", repo="u/one", title="Running", started_at=time.time(), questions=[hostile]))
    page = client.get("/tasks/run").text
    assert 'id="task-questions"' in page and "from the agent, unchecked" in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; Use SQLite?" in page and "<script>alert(1)" not in page
    assert 'name="choice" value="SQLite"' in page and 'name="text"' in page
    assert "then: JSON" in page
    assert client.get("/api/needs").json()["keys"] == ["run:ask-1700-0000000a"]
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    url = "/tasks/run/questions/1700-0000000a"
    # Nobody runs it here: the answer could not reach an agent.
    assert client.post(url, data={"csrf": csrf, "choice": "SQLite"}, follow_redirects=False).status_code == 409
    task = store.get("run")
    folder = tmp_path / "outbox"
    folder.mkdir()
    desk = task_questions.Desk(folder, task, store.save)
    task_questions.register("run", desk)
    try:
        assert client.post(url, data={"csrf": "wrong", "choice": "SQLite"},
                           follow_redirects=False).status_code in (400, 403)
        assert client.post(url, data={"csrf": csrf, "choice": "SQLite"}, follow_redirects=False).status_code == 303
    finally:
        task_questions.unregister("run", desk)
    reply = json.loads((folder / "1700-0000000a.answer").read_text(encoding="utf-8"))
    assert reply == {"status": "answered", "answer": "SQLite"}
    done = store.get("run")
    assert done.questions[0]["state"] == "answered"
    after = client.get("/tasks/run").text
    assert "Answered" in after and 'name="choice"' not in after
    snap = _task_snapshot(app.state.ctx, done, None, "")
    assert snap["questions_sig"] == "1700-0000000a:answered"


# ------------------------------------------------------------------ Telegram

def _telegram(calls, on_answer):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        calls.append({"method": str(request.url).rsplit("/", 1)[-1], "json": body})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    return TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _c: None, on_answer=on_answer,
                             client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
                             run_async=lambda job: job())


def _press(data, chat=OWNER):
    return {"callback_query": {"id": "cb", "data": data, "from": {"id": int(chat)},
                               "message": {"message_id": 42, "chat": {"id": int(chat)}, "text": "Q"}}}


def test_telegram_has_one_button_per_option_and_a_press_answers_once():
    calls, answers = [], []
    approvals = _telegram(calls, lambda task_id, qid, choice: answers.append((task_id, qid, choice)) or "ok")
    markup = approvals.question_buttons("t1", "1700-0000000a", ["SQLite", "JSON"], time.time() + 300)
    rows = markup["inline_keyboard"]
    assert [r[0]["text"] for r in rows] == ["SQLite", "JSON"]
    assert all(len(r[0]["callback_data"]) <= 64 for r in rows)
    approvals.question_sent("t1", "1700-0000000a", 42, "Q")
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True}))) as client:
        assert approvals.handle_update(client, _press(rows[0][0]["callback_data"], chat="111")) == IGNORED
        assert approvals.handle_update(client, _press(rows[0][0]["callback_data"])) == ANSWERED_HERE
        assert approvals.handle_update(client, _press(rows[1][0]["callback_data"])) == UNKNOWN   # burnt with it
    assert answers == [("t1", "1700-0000000a", "SQLite")]
    assert approvals.waiting() == 0


def test_telegram_message_closes_when_answered_on_the_page_and_carries_the_label():
    calls = []
    approvals = _telegram(calls, lambda *a: "ok")
    approvals.question_buttons("t1", "q", ["A"], time.time() + 300)
    approvals.question_sent("t1", "q", 42, "Question text")
    assert approvals.settle_question("t1", "q", "page")
    edit = [c for c in calls if c["method"] == "editMessageText"][-1]["json"]
    assert "Answered on the page" in edit["text"] and edit["reply_markup"] == {"inline_keyboard": []}
    assert approvals.waiting() == 0
    # Settled before Telegram said it took the message: closed as soon as it does.
    approvals.settle_question("t1", "q2", "expired")
    approvals.question_sent("t1", "q2", 43, "Other")
    assert "No answer in time" in [c for c in calls if c["method"] == "editMessageText"][-1]["json"]["text"]

    notifier = Notifier(telegram_bot_token=TOKEN, telegram_chat_id=OWNER, notify_tasks=True)
    title, body = notifier.format_task_question(_task(title="Demo"), _question(), buttons=True)
    assert "From the agent, unchecked: Use SQLite or JSON?" in body and "then: JSON" in body
    assert "grants no permission" in body and "/tasks/t1" in body


def test_the_notifier_sends_buttons_and_closes_on_settle(monkeypatch):
    sent = []
    notifier = Notifier(telegram_bot_token=TOKEN, telegram_chat_id=OWNER, notify_tasks=True)
    notifier.approvals = _telegram([], lambda *a: "ok")
    monkeypatch.setattr(notifier, "send_async", lambda title, body, **kw: sent.append((title, body, kw)))
    notifier.on_task_question(_task(), _question(), "asked")
    (_title, _body, kw), = sent
    assert [r[0]["text"] for r in kw["reply_markup"]["inline_keyboard"]] == ["SQLite", "JSON"]
    kw["on_telegram_message"](42, "text")
    assert notifier.approvals.waiting() == 2
    notifier.on_task_question(_task(), {**_question(), "state": "ended"}, "settled")
    assert notifier.approvals.waiting() == 0


# ------------------------------------------------------------------ the CLI and the prompt

def test_baton_ask_prints_the_answer_or_refuses_outside_a_task(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(outbox.ENV, raising=False)
    assert main(["ask", "Which?", "--option", "A", "--wait", "5s"]) == 2
    assert "only works inside a Baton task" in capsys.readouterr().err
    assert main(["ask", "Which?", "--option", "A", "--default", "B"]) == 2
    assert main(["ask", "Which?", "--wait", "1h"]) == 2
    assert task_questions.parse_wait("8m") == 480 and task_questions.parse_wait("90s") == 90
    task = _task()
    with _session(tmp_path, task) as env:
        monkeypatch.setenv(outbox.ENV, env[outbox.ENV])
        answerer = Answerer(task, "B")
        answerer.start()
        assert main(["ask", "Which", "one?", "--option", "A", "--option", "B", "--wait", "20s"]) == 0
        answerer.join()
    assert capsys.readouterr().out.strip() == "B"
    assert task.questions[0]["text"] == "Which one?"


def test_the_prompt_names_baton_ask_only_with_an_outbox():
    with_say = build_prompt(_task(status="queued"), say="baton")
    assert 'baton ask "…" --option A --option B --default B --wait 8m' in with_say
    assert "never for a permission" in with_say
    assert "baton ask" not in build_prompt(_task(status="queued"))


# ------------------------------------------------------------------ a real run

FAKE_AGENT = r"""
import os, subprocess, sys
root = sys.argv[1]
env = {**os.environ, "PYTHONPATH": root}
out = subprocess.run([sys.executable, "-m", "baton", "ask", "Use SQLite or JSON?", "--option", "SQLite",
                      "--option", "JSON", "--default", "JSON", "--wait", "30s"],
                     env=env, capture_output=True, text=True, check=True).stdout.strip()
open("choice.txt", "w").write(out)
print("BATON_SUMMARY_BEGIN\nSummary: asked\nBATON_SUMMARY_END")
"""


def test_a_run_asks_and_uses_the_answer(tmp_path, monkeypatch):
    work = make_repo(tmp_path)
    origin = tmp_path / "origin.git"
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "https://github.com/x/demo/pull/4")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    r.outbox_poll = 0.05
    events = []
    r.on_question = lambda task, q, event: events.append(event)
    script = tmp_path / "fake_agent.py"
    script.write_text(FAKE_AGENT, encoding="utf-8")
    r._agent_cmd = lambda task, wt: [sys.executable, str(script), str(ROOT)]

    def answer_when_asked():
        end = time.time() + 30
        while time.time() < end:
            task = store.get("ak")
            q = task_questions.pending(task.questions) if task else None
            if q is not None:
                assert task_questions.answer("ak", q["id"], "SQLite", via="telegram") == task_questions.OK
                return
            time.sleep(0.05)

    answerer = threading.Thread(target=answer_when_asked, daemon=True)
    answerer.start()
    r.submit(Task("ak", "x/demo", "Asks", "", "codex", "local", time.time(), branch="baton/ak", base="main"))
    done = wait(store, "ak")
    answerer.join(timeout=5)
    assert done.status == "done", done.message
    assert done.questions[0]["state"] == "answered" and done.questions[0]["via"] == "telegram"
    assert events == ["asked", "settled"]
    content = subprocess.run(["git", "-C", str(origin), "show", "baton/ak:choice.txt"],
                             capture_output=True, text=True, check=True).stdout
    assert content.strip() == "SQLite"
    files = subprocess.run(["git", "-C", str(origin), "ls-tree", "-r", "--name-only", "baton/ak"],
                           capture_output=True, text=True, check=True).stdout.split()
    assert not any(".baton-outbox" in f or f.endswith(".answer") for f in files)
    assert "== Agent questions: 1 asked, 1 answered, 0 without an answer" in store.read_log("ak")
