"""AO-07: plan first, approve on the phone, then run.

A fake CLI records its arguments and standard input: stage one runs read-only and
writes nothing; stage two does not start before Approve and resumes the plan's
session with the usual permissions; Change gives a second plan in the same session;
a write in stage one, Cancel and no answer in time all stop the task with nothing
run past stage one. Plus the parsing, the page, Needs you and Telegram."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import pytest

from baton import agent_session, restart_continue, task_card, task_plan
from baton import runner as runner_mod
from baton.agents import build_resume_cmd
from baton.i18n import STRINGS
from baton.notify import Notifier
from baton.routes.tasks import _task_snapshot
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.telegram_approvals import ANSWERED_HERE, UNKNOWN, TelegramApprovals

from test_gn226_quota_hold import make_repo, wait
from test_gn228_subagents import _app

SID = "11111111-2222-4333-8444-555555555555"
TOKEN = "123456:SECRET_BOT_TOKEN"
OWNER = "987654321"


def _task(**kw) -> Task:
    base = dict(id="pf", repo="x/demo", title="T", details="", agent="claude-code", where="local",
                created_at=1.0, branch="baton/pf", base="main", plan_first=True)
    return Task(**{**base, **kw})


# ------------------------------------------------------------------ a fake CLI, real runs

FAKE_CLI = r"""
import json, os, sys, uuid
sys.stdout.reconfigure(encoding="utf-8")
record, agent, *argv = sys.argv[1:]
stdin = sys.stdin.read()
with open(record, "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": argv, "stdin": stdin}) + "\n")
n = len(open(record, encoding="utf-8").readlines())
planning = ("--permission-mode" in argv and "plan" in argv) or "read-only" in argv or 'sandbox_mode="read-only"' in argv
resuming = "--resume" in argv or "resume" in argv
if agent == "codex":
    sid = argv[-2] if resuming else str(uuid.UUID(int=n))
    # Codex prints its prompt back in its header: the markers in the rules must not count.
    print(f"OpenAI Codex v0.171.0\n--------\nsession id: {sid}\n--------\nuser\n{stdin}")
else:
    sid = argv[argv.index("--resume") + 1] if resuming else str(uuid.UUID(int=n))
    print(json.dumps({"type": "system", "subtype": "init", "session_id": sid}))
if planning:
    if os.path.exists(record + ".write"):
        open("sneaky.txt", "w").write("written while planning")
    plan = f"Plan {n}: change `work.txt` and add tests/test_work.py"
    if agent == "codex":
        print("codex\nBATON_PLAN_BEGIN\n" + plan + "\nBATON_PLAN_END")
    else:
        print(json.dumps({"type": "assistant", "session_id": sid, "message": {"content": [
            {"type": "tool_use", "id": "tu1", "name": "ExitPlanMode", "input": {"plan": plan}}]}}))
        print(json.dumps({"type": "result", "subtype": "success", "session_id": sid, "result": "Presented."}))
    raise SystemExit(0)
open("work.txt", "w").write("run %d" % n)
open("extra.txt", "w").write("not in the plan")
print("BATON_SUMMARY_BEGIN\nSummary: run %d\nBATON_SUMMARY_END" % n)
if agent != "codex":
    print(json.dumps({"type": "result", "subtype": "success", "session_id": sid}))
"""


def _runner(tmp_path, monkeypatch, agent):
    work = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "https://github.com/x/demo/pull/3")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: "WHOLE PROMPT\n" + task.details
    r.model_choices = lambda: ""
    r.plan_poll = 0.02
    script = tmp_path / "fake_cli.py"
    script.write_text(FAKE_CLI, encoding="utf-8")
    record = tmp_path / "calls.jsonl"
    fake = [sys.executable, str(script), str(record), agent]
    r._agent_cmd = lambda task, wt: [*fake, "full"]
    r._resume_cmd = lambda task, wt, sid: [*fake, *build_resume_cmd(task, sid, claude_bin=lambda: "claude",
                                                                     codex_bin=lambda: "codex")[1:]]
    r._plan_cmd = lambda task, wt, sid: [*fake, *task_plan.plan_cmd(task, wt, sid, claude_bin=lambda: "claude",
                                                                    codex_bin=lambda: "codex")[1:]]
    events = []
    r.on_plan = lambda task, plan, event: events.append((event, plan["round"], plan.get("how", "")))
    return r, store, record, events


def _calls(record: Path) -> list[dict]:
    if not record.exists():
        return []
    return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]


def _until(store, task_id, check, what):
    for _ in range(400):
        task = store.get(task_id)
        if task and check(task):
            return task
        time.sleep(0.025)
    raise AssertionError(f"timed out waiting for {what}: {store.get(task_id)}")


def _waiting(store, task_id, number=1):
    return _until(store, task_id, lambda t: t.plan.get("state") == "waiting" and len(t.plan["rounds"]) == number,
                  f"plan {number}")


def _submit(r, agent, **kw):
    r.submit(Task("pf", "x/demo", "Add work", "THE DETAILS", agent, "local", time.time(),
                  branch="baton/pf", base="main", plan_first=True, **kw))


def _read_only(agent, argv):
    if agent == "claude-code":
        return "--permission-mode" in argv and "plan" in argv and "--dangerously-skip-permissions" not in argv
    return ("read-only" in argv or 'sandbox_mode="read-only"' in argv) and not any("dangerously" in a for a in argv)


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_stage_two_waits_for_approve_and_resumes_the_plans_session(tmp_path, monkeypatch, agent):
    r, store, record, events = _runner(tmp_path, monkeypatch, agent)
    _submit(r, agent)
    waiting = _waiting(store, "pf")
    [first] = _calls(record)
    assert _read_only(agent, first["argv"]) and "full" not in first["argv"]
    assert first["stdin"].startswith("Plan first: this is stage one") and "WHOLE PROMPT\nTHE DETAILS" in first["stdin"]
    # Stage one wrote nothing in the worktree.
    assert runner_mod.git_run(Path(waiting.worktree), "status", "--porcelain") == ""
    assert waiting.plan["rounds"][0]["text"] == "Plan 1: change `work.txt` and add tests/test_work.py"
    assert task_card.needs_owner(waiting) and task_card.needs_owner_key(waiting) == "pf:plan-1"
    assert events == [("waiting", 1, "")]
    time.sleep(0.4)
    assert len(_calls(record)) == 1 and store.get("pf").status == "running"      # nothing before Approve

    assert r.plan_decide("pf", 1, "approve") == task_plan.OK
    done = wait(store, "pf")
    assert done.status == "done", done.message
    calls = _calls(record)
    assert len(calls) == 2
    second = calls[1]
    assert agent_session.valid(waiting.agent_session) and waiting.agent_session in second["argv"]
    assert ("--dangerously-skip-permissions" if agent == "claude-code"
            else "--dangerously-bypass-approvals-and-sandbox") in second["argv"]
    assert "The owner approved your plan" in second["stdin"] and "WHOLE PROMPT" not in second["stdin"]
    assert done.plan["state"] == "approved" and done.plan["via"] == "page"
    assert done.plan["outside"] == ["extra.txt"]          # work.txt is named in the plan
    assert any(s.endswith("running " + ("Claude Code" if agent == "claude-code" else "Codex")
                          + " with the usual permissions (stage two)") for s in done.steps)
    assert ("settled", 1, "approved") in events
    assert r.plan_decide("pf", 1, "approve") == task_plan.GONE               # nothing waits any more


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_change_gives_a_second_plan_in_the_same_session(tmp_path, monkeypatch, agent):
    r, store, record, events = _runner(tmp_path, monkeypatch, agent)
    _submit(r, agent)
    first = _waiting(store, "pf")
    assert r.plan_decide("pf", 1, "change", "") == task_plan.INVALID         # a change needs a note
    assert r.plan_decide("pf", 1, "change", "Also update the README") == task_plan.OK
    second = _waiting(store, "pf", 2)
    calls = _calls(record)
    assert len(calls) == 2
    again = calls[1]
    assert _read_only(agent, again["argv"]) and first.agent_session in again["argv"]
    assert "Also update the README" in again["stdin"] and "WHOLE PROMPT" not in again["stdin"]
    assert second.plan["rounds"][1]["note"] == "Also update the README"
    assert second.plan["rounds"][1]["text"].startswith("Plan 2:")
    assert task_card.needs_owner_key(second) == "pf:plan-2"
    # A decision for the first plan can never approve the second one.
    assert r.plan_decide("pf", 1, "approve") == task_plan.CLOSED
    assert len(_calls(record)) == 2
    assert r.plan_decide("pf", 2, "approve") == task_plan.OK
    done = wait(store, "pf")
    assert done.status == "done", done.message
    assert len(_calls(record)) == 3 and ("settled", 1, "changed") in events


def test_a_write_in_stage_one_stops_the_task(tmp_path, monkeypatch):
    r, store, record, events = _runner(tmp_path, monkeypatch, "claude-code")
    Path(str(record) + ".write").write_text("", encoding="utf-8")
    _submit(r, "claude-code")
    done = wait(store, "pf")
    assert done.status == "failed" and "plan run changed files" in done.message
    assert len(_calls(record)) == 1 and done.plan["state"] == "cancelled" and events == []
    assert not done.pr_url


def test_cancel_while_the_plan_waits(tmp_path, monkeypatch):
    r, store, record, events = _runner(tmp_path, monkeypatch, "codex")
    _submit(r, "codex")
    _waiting(store, "pf")
    assert r.plan_decide("pf", 2, "cancel") == task_plan.CLOSED              # not the round that waits
    assert r.plan_decide("pf", 1, "cancel", via="telegram") == task_plan.OK
    done = wait(store, "pf")
    assert done.status == "cancelled" and len(_calls(record)) == 1
    assert done.plan["state"] == "cancelled" and done.plan["via"] == "telegram"
    assert ("settled", 1, "cancelled") in events


def test_no_answer_in_time_stops_the_task_unchanged(tmp_path, monkeypatch):
    r, store, record, events = _runner(tmp_path, monkeypatch, "claude-code")
    r.plan_wait = 0.3
    _submit(r, "claude-code")
    done = wait(store, "pf")
    assert done.status == "cancelled" and "without an answer" in done.message and "nothing was changed" in done.message
    assert done.plan["state"] == "expired" and len(_calls(record)) == 1
    assert ("settled", 1, "expired") in events


def test_no_plan_in_the_output_fails_the_task(tmp_path, monkeypatch):
    r, store, record, _ = _runner(tmp_path, monkeypatch, "codex")
    r._plan_cmd = lambda task, wt, sid: [sys.executable, "-c", "print('thinking, but no plan')"]
    _submit(r, "codex")
    done = wait(store, "pf")
    assert done.status == "failed" and "without a plan" in done.message


def test_a_task_without_the_box_runs_as_before(tmp_path, monkeypatch):
    r, store, record, _ = _runner(tmp_path, monkeypatch, "claude-code")
    r.submit(Task("plain", "x/demo", "Add", "", "claude-code", "local", time.time(), branch="baton/plain",
                  base="main"))
    done = wait(store, "plain")
    assert done.status == "done" and not done.plan
    [call] = _calls(record)
    assert "full" in call["argv"] and call["stdin"].startswith("WHOLE PROMPT")


# ------------------------------------------------------------------ the parts

def test_plan_commands_are_read_only():
    claude = task_plan.plan_cmd(_task(model="opus", effort="high"), "C:\\wt", claude_bin=lambda: "claude",
                                codex_bin=lambda: "codex")
    assert claude == ["claude", "-p", "--permission-mode", "plan", "--model", "opus", "--effort", "high"]
    again = task_plan.plan_cmd(_task(), "C:\\wt", SID, claude_bin=lambda: "claude", codex_bin=lambda: "codex")
    assert again == ["claude", "-p", "--permission-mode", "plan", "--resume", SID]
    codex = task_plan.plan_cmd(_task(agent="codex", model="gpt-6-sol"), "C:\\wt", claude_bin=lambda: "claude",
                               codex_bin=lambda: "codex")
    assert codex == ["codex", "exec", "-s", "read-only", "--color", "never", "-C", "C:\\wt", "-m", "gpt-6-sol", "-"]
    resumed = task_plan.plan_cmd(_task(agent="codex"), "C:\\wt", SID, claude_bin=lambda: "claude",
                                 codex_bin=lambda: "codex")
    assert resumed == ["codex", "exec", "resume", "-c", 'sandbox_mode="read-only"', SID, "-"]
    for cmd in (claude, again, codex, resumed):
        assert not any("dangerously" in part for part in cmd)
    with pytest.raises(ValueError):
        task_plan.plan_cmd(_task(agent="gemini"), "C:\\wt", claude_bin=lambda: "", codex_bin=lambda: "")


def test_only_trusted_claude_and_codex_repository_tasks_plan_first():
    assert task_plan.applies(_task()) and task_plan.applies(_task(agent="codex"))
    assert not task_plan.applies(_task(plan_first=False))
    for other in (_task(agent="gemini"), _task(agent="opencode"), _task(untrusted=True), _task(policy_key="k"),
                  _task(repo="folder:notes"), _task(where="cloud")):
        assert not task_plan.applies(other)


def test_the_plan_is_read_from_exit_plan_mode_or_the_markers():
    plan_call = json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "ExitPlanMode", "input": {"plan": "1. Edit a.py"}}]}})
    assert task_plan.extract("claude-code", plan_call + "\n" + json.dumps({"type": "result", "result": "x"})) \
        == "1. Edit a.py"
    marked = json.dumps({"type": "assistant", "message": {"content": [
        {"type": "text", "text": "BATON_PLAN_BEGIN\n2. Edit b.py\nBATON_PLAN_END"}]}})
    assert task_plan.extract("claude-code", marked) == "2. Edit b.py"
    assert task_plan.extract("claude-code", json.dumps({"type": "result", "result": "3. Edit c.py"})) == "3. Edit c.py"
    echoed = task_plan.plan_prompt("WHOLE") + "\n" + task_plan.change_prompt("note")
    assert task_plan.extract("codex", echoed) == ""                           # rules echoed back are no plan
    assert task_plan.extract("codex", echoed + "\nBATON_PLAN_BEGIN\n4. Edit d.py\nBATON_PLAN_END\n") == "4. Edit d.py"
    assert len(task_plan.extract("codex", "BATON_PLAN_BEGIN\n" + "x" * 30000 + "\nBATON_PLAN_END")) \
        == task_plan.TEXT_MAX


def test_files_not_in_the_plan():
    plan = "Change `baton/runner.py` and task_plan.py, add tests/ for it, and docs\\agents-plan.md."
    paths = ["baton/runner.py", "baton/task_plan.py", "tests/test_ao07.py", "docs/agents-plan.md", "STATUS.md",
             "baton/web.py", "README.md"]
    assert task_plan.outside(plan, paths) == ["baton/web.py", "README.md"]
    assert task_plan.outside("", ["STATUS.md"]) == []


def test_the_cold_prompts_carry_the_plan_without_its_markers():
    text = task_plan.approved_cold_prompt("WHOLE", "BATON_PLAN_BEGIN\nDo X\nBATON_PLAN_END")
    assert text.startswith("WHOLE") and "Do X" in text and "the owner approved it" in text
    assert "BATON_PLAN_BEGIN\n" not in text
    change = task_plan.change_cold_prompt("WHOLE", "Do X", "Also Y")
    assert "Do X" in change and "Also Y" in change and "WHOLE" in change
    assert task_plan.extract("codex", change) == ""


def test_the_reviewer_gets_the_approved_plan_only():
    approved = _task(plan={"state": "approved", "rounds": [{"text": "Edit a.py", "at": 1, "note": ""}]})
    note = task_plan.review_note(approved)
    assert "Edit a.py" in note and "Departs from the plan:" in note
    assert task_plan.review_note(_task(plan={"state": "waiting", "rounds": [{"text": "Edit a.py"}]})) == ""
    assert task_plan.review_note(_task(plan_first=False)) == ""


def test_a_session_that_only_planned_is_never_resumed_without_approval():
    parent = _task(id="t1", branch="baton/t1", agent_session=SID,
                   plan={"state": "ended", "rounds": [{"text": "P"}]})
    child = _task(id="t2", branch="baton/t2", plan_first=False, start_from="interrupted:t1")
    assert not agent_session.can_resume(child, parent)
    assert agent_session.can_resume(child, _task(id="t1", branch="baton/t1", agent_session=SID,
                                                 plan={"state": "approved", "rounds": [{"text": "P"}]}))
    assert task_plan.inherits(parent) and not task_plan.inherits(_task(plan={"state": "approved"}))
    assert not task_plan.inherits(_task(plan_first=False))


def test_a_continuation_after_a_restart_plans_again(tmp_path):
    cut = _task(id="cut", status="failed", plan={"state": "ended", "rounds": [{"text": "P"}]})
    cont = restart_continue.build(cut, "context\n", STRINGS["en"], time.time(), None)
    assert cont.plan_first and cont.start_from == "interrupted:cut"
    ran = _task(id="ran", status="failed", plan={"state": "approved", "rounds": [{"text": "P"}]})
    assert not restart_continue.build(ran, "context\n", STRINGS["en"], time.time(), None).plan_first


def test_recover_ends_a_waiting_plan(tmp_path, monkeypatch):
    r, store, _, _ = _runner(tmp_path, monkeypatch, "claude-code")
    store.save(_task(status="running", plan={"state": "waiting", "rounds": [{"text": "P", "at": 1}],
                                              "deadline": time.time() + 99}))
    [old] = r.recover()
    assert old.plan["state"] == "ended" and not task_card.needs_owner(store.get("pf"))


def test_the_desk_binds_a_decision_to_its_round_and_limits_changes():
    desk = task_plan.Desk()
    assert desk.decide("t", 1, "approve") == task_plan.GONE
    desk.open("t", 4, False)
    assert desk.decide("t", 4, "change", "more") == task_plan.LIMIT
    assert desk.decide("t", 3, "approve") == task_plan.CLOSED
    assert desk.decide("t", 4, "merge") == task_plan.INVALID
    assert desk.decide("t", 4, "approve", via="telegram") == task_plan.OK
    assert desk.decide("t", 4, "approve") == task_plan.CLOSED and desk.round("t") == 0
    assert desk.take("t") == ("approve", "", "telegram")
    desk.close("t")
    assert desk.take("t") is None


# ------------------------------------------------------------------ the page and Needs you

def _waiting_plan(text="Edit `a.py`", number=1, deadline=None):
    rounds = [{"text": f"Plan {i + 1}", "at": 1700000000.0, "note": "" if i == 0 else "more"} for i in range(number - 1)]
    rounds.append({"text": text, "at": 1700000000.0, "note": "Also b.py" if number > 1 else ""})
    return {"state": "waiting", "rounds": rounds, "deadline": deadline or time.time() + 3600, "via": "",
            "decided_at": None}


def test_needs_you_lists_a_plan_to_approve(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_task(id="wait", status="running", plan=_waiting_plan()))
    # A plan's text cannot pass for a waiting one in the cheap pre-filter.
    store.save(_task(id="sly", status="running", plan={"state": "approved", "rounds": [{"text": '"state": "waiting"'}]}))
    store.save(_task(id="late", status="running", plan=_waiting_plan(deadline=time.time() - 1)))
    found = {t.id: t for t in store.maybe_waiting_on_owner()}
    assert set(found) == {"wait", "late"}
    assert task_card.needs_owner(found["wait"]) and not task_card.needs_owner(found["late"])
    row = task_card.card(store.get("wait"), time.time(), {"running_for": "%s", "last_step_ago": "%s",
                                                           "plan_waiting": "Plan to approve"})
    assert row["line2"] == {"kind": "turn", "text": "", "label": "Plan to approve"} and row["needs_key"] == "wait:plan-1"


def test_the_task_page_shows_the_plan_and_takes_a_decision(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    store.save(_task(id="run", repo="u/one", status="running", started_at=time.time(),
                     plan=_waiting_plan("<script>alert(1)</script> Edit `a.py`", number=2)))
    page = client.get("/tasks/run").text
    assert 'id="task-plan"' in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page and "<script>alert(1)" not in page
    assert 'name="round" value="2"' in page and 'value="approve"' in page and 'value="change"' in page
    assert "Your note" in page and "Also b.py" in page and "Earlier plans (1)" in page
    assert client.get("/api/needs").json()["keys"] == ["run:plan-2"]
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    # Nothing waits in this process: the decision cannot reach a run.
    assert client.post("/tasks/run/plan", data={"csrf": csrf, "action": "approve", "round": "2"},
                       follow_redirects=False).status_code == 409
    plans = app.state.ctx.runner.plans
    plans.open("run", 2, True)
    assert client.post("/tasks/run/plan", data={"csrf": csrf, "action": "approve", "round": "1"},
                       follow_redirects=False).status_code == 409                # an older page
    assert client.post("/tasks/run/plan", data={"csrf": csrf, "action": "change", "round": "2", "note": " "},
                       follow_redirects=False).status_code == 400
    assert client.post("/tasks/run/plan", data={"csrf": csrf, "action": "approve", "round": "2"},
                       follow_redirects=False).status_code == 303
    assert plans.take("run") == ("approve", "", "page")
    snap = _task_snapshot(app.state.ctx, store.get("run"), None, "")
    assert snap["plan_sig"] == "2:waiting"


def test_the_task_page_after_approval_lists_files_not_in_the_plan(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    plan = {**_waiting_plan(), "state": "approved", "decided_at": 1700000100.0, "via": "telegram",
            "outside": ["extra.txt"]}
    store.save(_task(id="ok", repo="u/one", status="done", finished_at=2.0, plan=plan))
    page = client.get("/tasks/ok").text
    assert "Approved" in page and "Telegram" in page and "Files not in the plan" in page
    assert "<code>extra.txt</code>" in page and 'value="approve"' not in page


def test_new_task_has_the_box_and_refuses_it_for_other_agents(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    page = client.get("/tasks/new?repo=u/one").text
    assert 'name="plan_first"' in page and 'data-agents="claude-code,codex"' in page
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    refused = client.post("/tasks", data={"csrf": csrf, "repo": "u/one", "where": "local:gemini", "title": "X",
                                          "plan_first": "1"}, follow_redirects=False)
    assert refused.status_code == 303 and "error=" in refused.headers["location"]
    assert not store.all()


# ------------------------------------------------------------------ Telegram

def _telegram(calls, on_plan):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode()) if request.content else {}
        calls.append({"method": str(request.url).rsplit("/", 1)[-1], "json": body})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    return TelegramApprovals(bot_token=TOKEN, chat_id=OWNER, find_chat=lambda _c: None, on_plan=on_plan,
                             client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
                             run_async=lambda job: job())


def _press(data, chat=OWNER):
    return {"callback_query": {"id": "cb", "data": data, "from": {"id": int(chat)},
                               "message": {"message_id": 42, "chat": {"id": int(chat)}, "text": "P"}}}


def test_telegram_approve_and_cancel_are_bound_to_one_round():
    calls, decided = [], []
    approvals = _telegram(calls, lambda task_id, rid, action: decided.append((task_id, rid, action)) or "ok")
    markup = approvals.plan_buttons("t1", "plan-1", time.time() + 4 * 3600)
    [[approve, cancel]] = markup["inline_keyboard"]
    assert approve["text"].endswith("Approve") and cancel["text"].endswith("Cancel")
    assert approve["callback_data"].startswith("p:") and len(approve["callback_data"]) <= 64
    approvals.question_sent("t1", "plan-1", 42, "P")
    sent = []
    with httpx.Client(transport=httpx.MockTransport(
            lambda r: sent.append(json.loads(r.content.decode())) or httpx.Response(200, json={"ok": True}))) as client:
        # A plan button pressed as a question option is refused, and the other way round.
        assert approvals.handle_update(client, _press("q:" + approve["callback_data"][2:])) == UNKNOWN
        assert approvals.handle_update(client, _press(approve["callback_data"])) == ANSWERED_HERE
        assert approvals.handle_update(client, _press(cancel["callback_data"])) == UNKNOWN   # burnt with it
    assert decided == [("t1", "plan-1", "approve")]
    assert any("Approved" in str(body.get("text", "")) for body in sent)
    assert approvals.waiting() == 0


def test_telegram_plan_message_closes_when_decided_on_the_page():
    calls = []
    approvals = _telegram(calls, lambda *a: "ok")
    approvals.plan_buttons("t1", "plan-2", time.time() + 600)
    approvals.question_sent("t1", "plan-2", 42, "Plan text")
    assert approvals.settle_question("t1", "plan-2", "changed")
    edit = [c for c in calls if c["method"] == "editMessageText"][-1]["json"]
    assert "Changes asked on the page" in edit["text"] and edit["reply_markup"] == {"inline_keyboard": []}
    assert approvals.waiting() == 0


def test_the_notifier_sends_the_plan_with_buttons(monkeypatch):
    sent = []
    notifier = Notifier(telegram_bot_token=TOKEN, telegram_chat_id=OWNER, notify_tasks=True)
    notifier.approvals = _telegram([], lambda *a: "ok")
    monkeypatch.setattr(notifier, "send_async", lambda title, body, **kw: sent.append((title, body, kw)))
    task = _task(id="t1", title="Demo", status="running")
    plan = {"round": 2, "text": "x" * 5000, "deadline": time.time() + 600, "how": ""}
    notifier.on_task_plan(task, plan, "waiting")
    (title, body, kw), = sent
    assert "Plan to approve" in title and title.endswith("· 2")
    assert "unchecked" in body and "the rest is on the page" in body and "/tasks/t1" in body
    assert len(body) < 3500 and "write a note at" in body
    kw["on_telegram_message"](42, body)
    assert notifier.approvals.waiting() == 2
    notifier.on_task_plan(task, {**plan, "how": "approved"}, "settled")
    assert notifier.approvals.waiting() == 0
