"""AO-02: a follow-up resumes its agent's own session.

A fake CLI records its arguments, standard input and folder: the follow-up's run
carries the first run's session id and only the new instruction; a refused resume,
a branch that is gone and an interrupted run whose worktree is gone all fall back
to the whole prompt. Plus the parsing, the command lines and the task page."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from baton import agent_session
from baton import runner as runner_mod
from baton.agents import build_resume_cmd, build_resume_prompt
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.task_store import INTERRUPTED_MESSAGE

from test_gn226_quota_hold import make_repo, wait
from test_gn228_subagents import _app

SID = "11111111-2222-4333-8444-555555555555"
NEW = "99999999-8888-4777-8666-555555555555"


def _task(**kw) -> Task:
    base = dict(id="t2", repo="x/demo", title="T", details="", agent="claude-code", where="local",
                created_at=1.0, branch="baton/t2", base="main", start_from="baton/t1")
    return Task(**{**base, **kw})


# ------------------------------------------------------------------ reading the id

def test_claude_id_comes_from_its_stream_json_events():
    out = "\n".join([
        "== Running Claude Code…",
        json.dumps({"type": "system", "subtype": "init", "cwd": "C:\\wt", "session_id": SID}),
        json.dumps({"type": "assistant", "session_id": SID, "message": {"content": []}}),
        json.dumps({"type": "result", "subtype": "success", "session_id": SID}),
    ])
    assert agent_session.find("claude-code", out) == SID
    assert agent_session.find("claude-code", "plain text, session_id " + SID) == ""


def test_codex_id_comes_from_its_header_or_its_json():
    header = f"OpenAI Codex v0.171.0\n--------\nworkdir: C:\\wt\nsession id: {SID}\n--------\nuser\nhi\n"
    assert agent_session.find("codex", header) == SID
    assert agent_session.find("codex", json.dumps({"type": "thread.started", "thread_id": SID})) == SID


@pytest.mark.parametrize("bad", ["--dangerously-skip-permissions", "not-a-uuid", SID + "x", ""])
def test_only_a_uuid_is_ever_kept(bad):
    assert not agent_session.valid(bad)
    assert agent_session.find("codex", f"session id: {bad}\n") == ""
    assert agent_session.find("claude-code", json.dumps({"type": "result", "session_id": bad})) == ""


def test_read_ends_gives_the_start_and_the_end_of_a_long_log(tmp_path):
    log = tmp_path / "log"
    log.write_text("before\n" + f"session id: {SID}\n" + "x" * 5000 + "\nlast line\n", encoding="utf-8")
    text = agent_session.read_ends(log, start=len("before\n"), size=100)
    assert "before" not in text and SID in text and "last line" in text
    assert agent_session.read_ends(tmp_path / "missing") == ""


def test_a_refused_resume_is_told_apart_from_a_failed_run():
    claude = "No conversation found with session ID: " + SID
    assert agent_session.refused("claude-code", claude)
    assert not agent_session.refused("claude-code", claude + '\n{"type":"assistant","message":{}}')
    assert agent_session.refused("codex", "Error: thread/resume: thread/resume failed: no rollout found for "
                                          f"thread id {SID} (code -32600)")
    assert not agent_session.refused("codex", "error: tests failed")
    assert not agent_session.refused("gemini", claude)


# ------------------------------------------------------------------ who may resume

def test_the_instruction_is_what_follows_my_reply():
    en = "Original task\nAdd X\n\nAgent summary\nDid X\n\nMy reply\nNow also do Y"
    es = "Encargo original\nAñade X\n\nMi respuesta\nAhora haz Y"
    fix = "Original task:\nAdd X\n\nMy reply:\nThe checks failed.\n\nBATON_CI_LOG_BEGIN\nlog\nBATON_CI_LOG_END"
    assert agent_session.instruction(en) == "Now also do Y"
    assert agent_session.instruction(es) == "Ahora haz Y"
    assert agent_session.instruction(fix).startswith("The checks failed.")
    assert "BATON_CI_LOG_END" in agent_session.instruction(fix)
    assert agent_session.instruction("Just do Z") == "Just do Z"
    assert agent_session.instruction("Add X\n\nMy reply\n  ") == "Add X\n\nMy reply"


def test_parent_comes_from_the_branch_or_the_interrupted_run():
    assert agent_session.parent_id(_task()) == "t1"
    assert agent_session.parent_id(_task(start_from="interrupted:t0")) == "t0"
    assert agent_session.parent_id(_task(start_from="dependabot/pip/x")) == ""
    assert agent_session.parent_id(_task(start_from="")) == ""


def test_only_the_same_trusted_agent_with_a_session_resumes():
    parent = _task(id="t1", branch="baton/t1", start_from="", agent_session=SID)
    assert agent_session.can_resume(_task(), parent)
    assert agent_session.can_resume(_task(agent="codex"), _task(id="t1", branch="baton/t1", agent="codex",
                                                                agent_session=SID))
    assert not agent_session.can_resume(_task(agent="codex"), parent)            # another agent
    assert not agent_session.can_resume(_task(agent="gemini"), _task(id="t1", agent="gemini", agent_session=SID))
    assert not agent_session.can_resume(_task(), _task(id="t1", branch="baton/t1"))   # no session
    assert not agent_session.can_resume(_task(untrusted=True), parent)
    assert not agent_session.can_resume(_task(policy_key="k"), parent)
    assert not agent_session.can_resume(_task(), _task(id="t1", branch="baton/t1", agent_session=SID,
                                                       untrusted=True))
    assert not agent_session.can_resume(_task(repo="x/other"), parent)
    assert not agent_session.can_resume(_task(start_from="baton/t9"), parent)       # not its branch
    assert not agent_session.can_resume(_task(), None)


# ------------------------------------------------------------------ the command and the prompt

def test_resume_commands_keep_the_task_permissions_and_put_the_id_last():
    claude = build_resume_cmd(_task(model="opus", effort="high"), SID, claude_bin=lambda: "claude")
    assert claude == ["claude", "-p", "--dangerously-skip-permissions", "--model", "opus", "--effort", "high",
                      "--resume", SID]
    codex = build_resume_cmd(_task(agent="codex", model="gpt-6-sol", effort="low"), SID, codex_bin=lambda: "codex")
    assert codex == ["codex", "--search", "exec", "resume", "--dangerously-bypass-approvals-and-sandbox",
                     "-m", "gpt-6-sol", "-c", 'model_reasoning_effort="low"', SID, "-"]
    for bad in (_task(untrusted=True), _task(agent="opencode"), _task(agent="gemini")):
        with pytest.raises(ValueError):
            build_resume_cmd(bad, SID)


def test_resume_prompt_names_the_new_folder_and_only_the_new_instruction():
    task = _task(title="Follow-up: T", details="Original task\nSECRET-OLD-TEXT\n\nMy reply\nNow do Y")
    text = build_resume_prompt(task, "C:\\wt\\t2", agent_session.instruction(task.details))
    assert "C:\\wt\\t2" in text and "`baton/t2`" in text and "Now do Y" in text
    assert "SECRET-OLD-TEXT" not in text
    assert "BATON_SUMMARY_BEGIN" in text and "Do NOT commit" in text
    assert "the earlier task this one follows up" in text      # start_note: the PR branch is here


# ------------------------------------------------------------------ real runs with a fake CLI

FAKE_CLI = r"""
import json, os, sys, uuid
sys.stdout.reconfigure(encoding="utf-8")
record, agent, *argv = sys.argv[1:]
stdin = sys.stdin.read()
with open(record, "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": argv, "stdin": stdin, "cwd": os.getcwd()}) + "\n")
resuming = "--resume" in argv or "resume" in argv
if agent == "codex":
    sid = argv[-2] if resuming else str(uuid.UUID(int=len(open(record).readlines())))
else:
    sid = argv[argv.index("--resume") + 1] if resuming else str(uuid.UUID(int=len(open(record).readlines())))
if resuming and os.path.exists(record + ".refuse"):
    if agent == "codex":
        print(f"Error: thread/resume: thread/resume failed: no rollout found for thread id {sid} (code -32600)")
    else:
        print("No conversation found with session ID: " + sid)
        print(json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True,
                          "num_turns": 0, "session_id": sid}))
    raise SystemExit(1)
if agent == "codex":
    print(f"OpenAI Codex v0.171.0\n--------\nsession id: {sid}\n--------")
else:
    print(json.dumps({"type": "system", "subtype": "init", "session_id": sid}))
n = len(open(record).readlines())
open(f"work{n}.txt", "w").write("run %d" % n)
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
    script = tmp_path / "fake_cli.py"
    script.write_text(FAKE_CLI, encoding="utf-8")
    record = tmp_path / "calls.jsonl"
    r._agent_cmd = lambda task, wt: [sys.executable, str(script), str(record), agent, "full"]
    r._resume_cmd = lambda task, wt, sid: [sys.executable, str(script), str(record), agent,
                                           *build_resume_cmd(task, sid, claude_bin=lambda: "claude",
                                                             codex_bin=lambda: "codex")[1:]]
    return r, store, record


def _calls(record: Path) -> list[dict]:
    return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]


def _first_and_followup(r, store, agent, start_from="baton/first"):
    r.submit(Task("first", "x/demo", "Add X", "ORIGINAL DETAILS", agent, "local", time.time(),
                  branch="baton/first", base="main"))
    first = wait(store, "first")
    assert first.status == "done", first.message
    details = "Original task\nAdd X\nORIGINAL DETAILS\n\nAgent summary\nrun 1\n\nMy reply\nNow also do Y"
    r.submit(Task("second", "x/demo", "Follow-up: Add X", details, agent, "local", time.time(),
                  branch="baton/second", base="main", start_from=start_from))
    return first, wait(store, "second")


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_the_follow_up_carries_the_id_and_only_the_new_instruction(tmp_path, monkeypatch, agent):
    r, store, record = _runner(tmp_path, monkeypatch, agent)
    first, second = _first_and_followup(r, store, agent)
    assert agent_session.valid(first.agent_session)
    assert second.status == "done", second.message
    calls = _calls(record)
    assert len(calls) == 2
    assert "full" in calls[0]["argv"] and calls[0]["stdin"].startswith("WHOLE PROMPT")
    resumed = calls[1]
    assert first.agent_session in resumed["argv"] and "full" not in resumed["argv"]
    assert ("--resume" if agent == "claude-code" else "resume") in resumed["argv"]
    assert "Now also do Y" in resumed["stdin"] and "ORIGINAL DETAILS" not in resumed["stdin"]
    assert Path(resumed["cwd"]).name.endswith("second") or "second" in resumed["cwd"]
    assert second.resumed_from == "first" and second.agent_session == first.agent_session
    assert any("Resuming" in s and "session of task first" in s for s in second.steps)
    # The id is only ever passed to the CLI: never in a step or the message.
    assert not any(first.agent_session in s for s in second.steps + [second.message])


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_a_refused_resume_runs_the_whole_prompt(tmp_path, monkeypatch, agent):
    r, store, record = _runner(tmp_path, monkeypatch, agent)
    Path(str(record) + ".refuse").write_text("", encoding="utf-8")
    first, second = _first_and_followup(r, store, agent)
    assert second.status == "done", second.message
    calls = _calls(record)
    assert len(calls) == 3
    assert first.agent_session in calls[1]["argv"]                  # tried to resume
    assert "full" in calls[2]["argv"] and calls[2]["stdin"].startswith("WHOLE PROMPT")
    assert "ORIGINAL DETAILS" in calls[2]["stdin"]
    assert second.resumed_from == ""
    assert agent_session.valid(second.agent_session) and second.agent_session != first.agent_session
    assert any("could not be resumed" in s for s in second.steps)


def test_a_branch_that_is_gone_runs_the_whole_prompt(tmp_path, monkeypatch):
    r, store, record = _runner(tmp_path, monkeypatch, "claude-code")
    r.submit(Task("first", "x/demo", "Add X", "", "claude-code", "local", time.time(),
                  branch="baton/first", base="main"))
    assert wait(store, "first").status == "done"
    # Its PR branch was deleted meanwhile: the worktree starts from the base, without that work.
    r.submit(Task("second", "x/demo", "Follow-up", "My reply\nY", "claude-code", "local", time.time(),
                  branch="baton/second", base="main", start_from="baton/gone"))
    second = wait(store, "second")
    assert second.status == "done", second.message
    calls = _calls(record)
    assert len(calls) == 2 and "full" in calls[1]["argv"] and "--resume" not in calls[1]["argv"]
    assert second.resumed_from == ""


def test_an_interrupted_run_whose_worktree_is_gone_runs_the_whole_prompt(tmp_path, monkeypatch):
    r, store, record = _runner(tmp_path, monkeypatch, "claude-code")
    store.save(Task("cut", "x/demo", "Cut", "", "claude-code", "local", time.time(), status="failed",
                    branch="baton/cut", base="main", message=INTERRUPTED_MESSAGE, agent_session=SID))
    r.submit(Task("cont", "x/demo", "Continue", "My reply\nGo on", "claude-code", "local", time.time(),
                  branch="baton/cont", base="main", start_from="interrupted:cut"))
    cont = wait(store, "cont")
    assert cont.status == "done", cont.message
    calls = _calls(record)
    assert len(calls) == 1 and "--resume" not in calls[0]["argv"]
    assert cont.resumed_from == ""


def test_continue_from_the_branch_resumes_the_interrupted_session(tmp_path, monkeypatch):
    from baton.worktree import task_worktree_path
    from test_gn226_quota_hold import git

    r, store, record = _runner(tmp_path, monkeypatch, "claude-code")
    cut = Task("cut", "x/demo", "Cut", "ORIGINAL DETAILS", "claude-code", "local", time.time(), status="failed",
               branch="baton/cut", base="main", message=INTERRUPTED_MESSAGE, agent_session=SID)
    old = task_worktree_path(store.dir, cut)
    old.parent.mkdir(parents=True)
    git(r.repos.overrides["x/demo"], "worktree", "add", "-q", "-b", "baton/cut", str(old), "main")
    (old / "half.txt").write_text("half", encoding="utf-8")          # the run's unfinished work
    store.save(cut)
    r.submit(Task("cont", "x/demo", "Continue", "Original task\nCut\n\nMy reply\nFinish it", "claude-code",
                  "local", time.time(), branch="baton/cont", base="main", start_from="interrupted:cut"))
    cont = wait(store, "cont")
    assert cont.status == "done", cont.message
    [call] = _calls(record)
    assert SID in call["argv"] and "Finish it" in call["stdin"] and "ORIGINAL DETAILS" not in call["stdin"]
    assert "continues an earlier run of this task" in call["stdin"]
    assert cont.resumed_from == "cut"


def test_another_agent_starts_cold(tmp_path, monkeypatch):
    r, store, record = _runner(tmp_path, monkeypatch, "claude-code")
    r.submit(Task("first", "x/demo", "Add X", "", "claude-code", "local", time.time(),
                  branch="baton/first", base="main"))
    assert wait(store, "first").status == "done"
    r._agent_cmd = lambda task, wt: [sys.executable, str(tmp_path / "fake_cli.py"), str(record), "codex", "full"]
    r.submit(Task("second", "x/demo", "Follow-up", "My reply\nY", "codex", "local", time.time(),
                  branch="baton/second", base="main", start_from="baton/first"))
    second = wait(store, "second")
    assert second.status == "done", second.message
    assert "full" in _calls(record)[1]["argv"] and second.resumed_from == ""


def test_recover_keeps_the_interrupted_runs_session_from_its_log(tmp_path, monkeypatch):
    r, store, _ = _runner(tmp_path, monkeypatch, "claude-code")
    store.save(Task("run", "x/demo", "Run", "", "claude-code", "local", time.time(), status="running",
                    branch="baton/run", base="main"))
    store.log_path("run").write_text(
        "== Running Claude Code…\n" + json.dumps({"type": "system", "subtype": "init", "session_id": SID}) + "\n",
        encoding="utf-8")
    [old] = r.recover()
    assert old.message == INTERRUPTED_MESSAGE and store.get("run").agent_session == SID


# ------------------------------------------------------------------ the task page

def test_task_page_says_resumed_session_without_the_id(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    store.save(Task("first", "x/demo", "First", "", "claude-code", "local", 1.0, status="done",
                    branch="baton/first", base="main", agent_session=SID))
    store.save(Task("second", "x/demo", "Second", "", "claude-code", "local", 2.0, status="done",
                    branch="baton/second", base="main", agent_session=SID, resumed_from="first"))
    page = client.get("/tasks/second").text
    assert "Resumed session" in page and 'href="/tasks/first"' in page
    assert SID not in page
    assert "Resumed session" not in client.get("/tasks/first").text


def test_the_columns_survive_a_save_and_a_read(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_task(agent_session=SID, resumed_from="t1"))
    again = store.get("t2")
    assert again.agent_session == SID and again.resumed_from == "t1"
