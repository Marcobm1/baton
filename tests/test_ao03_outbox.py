"""AO-03: a running task reports progress, decisions and milestones with `baton say`.

Good and hostile files in a temporary outbox, `baton say` with a fake environment, a real
run whose fake agent calls the real CLI (the folder never reaches the commit), the page and
the Telegram notice (which never carries the text)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from baton import outbox
from baton import runner as runner_mod
from baton.__main__ import main
from baton.agents import PROGRESS_RULE, build_prompt
from baton.notify_report import build_task_html
from baton.routes.tasks import _task_snapshot
from baton.runner import LocalRepos, Runner, Task, TaskStore

from test_gn226_quota_hold import make_repo, wait
from test_gn228_subagents import _app

ROOT = Path(__file__).resolve().parents[1]


def _task(**kw) -> Task:
    base = dict(id="t1", repo="x/demo", title="T", details="", agent="claude-code", where="local", created_at=1.0)
    return Task(**{**base, **kw})


def _drop(folder: Path, name: str, value) -> None:
    data = value if isinstance(value, bytes) else json.dumps(value).encode("utf-8")
    (folder / name).write_bytes(data)


def _name(i: int) -> str:
    return f"{1000 + i}-0000000{i % 10}.json"


# ------------------------------------------------------------------ hostile text

def test_text_is_one_line_without_links_controls_or_secrets_and_cut():
    text = "Chose\nSQLite\t‮evil\u0000 see https://evil.example/x and www.evil.example, javascript:alert(1)"
    clean = outbox.clean_text(text + " key=sk-ant-abcdefghijklmnopqrstuv")
    assert "\n" not in clean and "‮" not in clean and "\x00" not in clean
    assert "evil.example" not in clean and "javascript" not in clean and clean.count(outbox.LINK) == 3
    assert "sk-ant-" not in clean and "[hidden]" in clean
    assert clean.startswith("Chose SQLite evil")
    long = outbox.clean_text("é" * 5000)
    assert len(long.encode("utf-8")) <= outbox.TEXT_MAX + 3 and long.endswith("…")


@pytest.mark.parametrize("raw", [
    b"not json", b"\xff\xfe", b"[1, 2]", json.dumps({"kind": "order", "text": "x"}).encode(),
    json.dumps({"kind": "decision", "text": 5}).encode(), json.dumps({"kind": "decision", "text": " \n "}).encode(),
    json.dumps({"kind": "decision", "text": "x" * 5000}).encode(),
])
def test_bad_files_give_no_report(raw):
    assert outbox.parse(raw) is None


def test_pct_only_for_progress_and_only_a_real_0_to_100():
    assert outbox.parse(b'{"kind": "progress", "text": "a", "pct": 40}') == {"kind": "progress", "text": "a", "pct": 40}
    for pct in ("40", True, 101, -1, 4.5):
        assert "pct" not in outbox.parse(json.dumps({"kind": "progress", "text": "a", "pct": pct}).encode())
    assert outbox.parse(b'{"kind": "decision", "text": "a", "pct": 40}') == {"kind": "decision", "text": "a"}


# ------------------------------------------------------------------ the follower

def test_good_and_hostile_files_in_a_temporary_outbox(tmp_path):
    task, saved, notes = _task(), [], []
    _drop(tmp_path, _name(1), {"kind": "progress", "text": "Reading the code", "pct": 10, "at": 1})
    _drop(tmp_path, _name(2), {"kind": "decision", "text": "Use <b>SQLite</b>, not JSON"})
    _drop(tmp_path, _name(3), b"{broken")
    _drop(tmp_path, "notes.json", {"kind": "decision", "text": "wrong name"})
    _drop(tmp_path, _name(4), b" " * (outbox.FILE_MAX + 1))
    _drop(tmp_path, ".gitignore", b"*\n")
    _drop(tmp_path, f".{_name(5)}.tmp", {"kind": "decision", "text": "still being written"})
    (tmp_path / _name(6)).mkdir()
    follower = outbox.Follower(tmp_path, task, saved.append, notes.append, interval=60)
    assert follower.read() == 2
    assert [r["kind"] for r in task.reports] == ["progress", "decision"]
    assert task.reports[1]["text"] == "Use <b>SQLite</b>, not JSON"     # escaped by the page
    assert task.reports[0]["at"] > 1000                                   # Baton's clock, not the file's
    assert saved == [task] and follower.ignored == 4
    _drop(tmp_path, _name(7), {"kind": "milestone", "text": "Tests pass"})
    assert follower.read() == 1 and follower.read() == 0                  # each file read once
    follower.finish()
    assert notes == ["== Agent reports: 4 file(s) in the outbox were not valid and were ignored"]
    assert outbox.progress_line(task.reports) == "Tests pass"
    assert [d["text"] for d in outbox.decisions(task.reports)] == ["Use <b>SQLite</b>, not JSON"]


def test_two_hundred_reports_a_task(tmp_path):
    task, notes = _task(), []
    task.reports = [{"kind": "progress", "text": "old", "at": 1.0}] * 195
    for i in range(10):
        _drop(tmp_path, f"{2000 + i}-abcdef01.json", {"kind": "progress", "text": f"n{i}"})
    follower = outbox.Follower(tmp_path, task, lambda t: None, notes.append, interval=60)
    assert follower.read() == 5 and len(task.reports) == outbox.TASK_MAX
    _drop(tmp_path, "3000-abcdef01.json", {"kind": "progress", "text": "late"})
    assert follower.read() == 0 and task.reports[-1]["text"] == "n4"
    assert notes == [f"== Agent reports: the limit of {outbox.TASK_MAX} was reached; later ones are ignored"]


def test_a_replaced_folder_is_not_followed(tmp_path):
    root, elsewhere = tmp_path / "outbox", tmp_path / "elsewhere"
    root.mkdir()
    elsewhere.mkdir()
    _drop(elsewhere, _name(1), {"kind": "decision", "text": "from outside"})
    task, notes = _task(), []
    follower = outbox.Follower(root, task, lambda t: None, notes.append, interval=60)
    root.rmdir()
    try:
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(elsewhere), str(root))
        else:
            root.symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("cannot make a link here")
    assert follower.read() == 0 and task.reports == []
    assert "replaced" in notes[0]
    outbox.remove(root)
    assert not root.exists() and (elsewhere / _name(1)).is_file()      # the link went, never its target


def test_save_failing_never_reaches_the_task(tmp_path):
    def save(_task):
        raise RuntimeError("database locked")
    task = _task()
    _drop(tmp_path, _name(1), {"kind": "decision", "text": "ok"})
    assert outbox.Follower(tmp_path, task, save, interval=60).read() == 1 and len(task.reports) == 1


# ------------------------------------------------------------------ baton say

def test_baton_say_writes_one_file_and_nothing_else(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(outbox.ENV, str(tmp_path))
    assert main(["say", "progress", "Half", "way", "--pct", "40"]) == 0
    assert main(["say", "decision", "Use SQLite"]) == 0
    files = sorted(tmp_path.iterdir())
    assert len(files) == 2 and all(outbox._NAME.fullmatch(f.name) for f in files)
    assert [outbox.parse(f.read_bytes()) for f in files] == [
        {"kind": "progress", "text": "Half way", "pct": 40}, {"kind": "decision", "text": "Use SQLite"}]
    assert "Reported progress" in capsys.readouterr().out
    assert main(["say", "progress", "x", "--pct", "140"]) == 2
    monkeypatch.setenv(outbox.ENV, str(tmp_path / "missing"))
    assert main(["say", "milestone", "x"]) == 2
    monkeypatch.delenv(outbox.ENV)
    assert main(["say", "milestone", "x"]) == 2
    assert "only works inside a Baton task" in capsys.readouterr().err
    assert len(list(tmp_path.iterdir())) == 2


def test_the_session_folder_is_ignored_by_git_and_removed(tmp_path):
    work = make_repo(tmp_path)
    task = _task()
    with outbox.session({"PATH": "x"}, work, task, lambda t: None, interval=60) as env:
        root = Path(env[outbox.ENV])
        assert root.parent == work and root.name.startswith(outbox.PREFIX) and env["PATH"] == "x"
        outbox.write("decision", "kept out of git", folder=str(root))
        status = subprocess.run(["git", "-C", str(work), "status", "--porcelain", "-uall"],
                                capture_output=True, text=True, check=True).stdout
        assert status == ""
    assert not root.exists() and task.reports[0]["text"] == "kept out of git"


# ------------------------------------------------------------------ which tasks

def test_only_plain_local_tasks_get_an_outbox_and_the_sentence():
    assert outbox.allowed(_task())
    assert not outbox.allowed(_task(untrusted=True))                 # inbox: Docker sandbox
    assert not outbox.allowed(_task(policy_key="k"))                 # managed: sandboxed
    assert not outbox.allowed(_task(repo="folder:Notes"))            # the owner's own folder
    assert not outbox.allowed(_task(where="cloud"))
    with_say = build_prompt(_task(), say="baton")
    assert 'baton say progress "…" --pct 40' in with_say and PROGRESS_RULE not in with_say
    assert PROGRESS_RULE in build_prompt(_task())
    command = outbox.say_command()
    assert "baton" in command and "\\" not in command


def test_runner_prompt_names_baton_say_only_when_allowed(tmp_path):
    r = Runner(TaskStore(tmp_path), LocalRepos(str(tmp_path), ""), timeout=60, local_model="",
               local_provider="ollama", git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "")
    r.model_choices = lambda: ""
    assert " say decision " in r._prompt(_task())
    assert " say decision " not in r._prompt(_task(untrusted=True))


# ------------------------------------------------------------------ a real run

FAKE_AGENT = r"""
import os, subprocess, sys, time
root = sys.argv[1]
env = {**os.environ, "PYTHONPATH": root}
def say(*args):
    subprocess.run([sys.executable, "-m", "baton", "say", *args], env=env, check=True)
say("progress", "Reading the code", "--pct", "20")
time.sleep(0.4)
say("decision", "Keep JSON, no database")
open(os.path.join(os.environ["BATON_OUTBOX_DIR"], "99-zz.json"), "w").write("{not json")
open("hello.txt", "w").write("hi")
say("milestone", "File written")
print("BATON_SUMMARY_BEGIN\nSummary: wrote hello\nBATON_SUMMARY_END")
"""


def test_a_run_reports_and_the_outbox_never_reaches_the_commit(tmp_path, monkeypatch):
    work = make_repo(tmp_path)
    origin = tmp_path / "origin.git"
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "https://github.com/x/demo/pull/3")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    r.outbox_poll = 0.05
    script = tmp_path / "fake_agent.py"
    script.write_text(FAKE_AGENT, encoding="utf-8")
    seen_running = []
    real_save = store.save

    def save(task):
        if task.status == "running" and task.reports:
            seen_running.append(len(task.reports))
        real_save(task)

    store.save = save
    r._agent_cmd = lambda task, wt: [sys.executable, str(script), str(ROOT)]
    r.submit(Task("ob", "x/demo", "Reports", "", "codex", "local", time.time(), branch="baton/ob", base="main"))
    done = wait(store, "ob")
    assert done.status == "done", done.message
    assert [(x["kind"], x["text"]) for x in done.reports] == [
        ("progress", "Reading the code"), ("decision", "Keep JSON, no database"), ("milestone", "File written")]
    assert done.reports[0]["pct"] == 20
    assert seen_running and seen_running[0] < 3                       # read while it ran
    files = subprocess.run(["git", "-C", str(origin), "ls-tree", "-r", "--name-only", "baton/ob"],
                           capture_output=True, text=True, check=True).stdout.split()
    assert "hello.txt" in files and not any(".baton-outbox" in f for f in files)
    if done.worktree and Path(done.worktree).is_dir():
        assert not any(p.name.startswith(outbox.PREFIX) for p in Path(done.worktree).iterdir())
    assert "1 file(s) in the outbox were not valid" in store.read_log("ob")
    assert not any("Keep JSON" in s for s in done.steps)


# ------------------------------------------------------------------ the page and Telegram

REPORTS = [{"kind": "progress", "text": "Halfway", "pct": 50, "at": 1.0},
           {"kind": "decision", "text": "<script>alert(1)</script> Use SQLite", "at": 2.0}]


def test_task_page_shows_progress_and_decisions_escaped(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    store.save(Task("run", "u/one", "Running", "", "claude-code", "local", 1.0, status="running",
                    started_at=time.time(), reports=REPORTS))
    assert store.get("run").reports == REPORTS
    page = client.get("/tasks/run").text
    assert "50 % · Halfway" in page and 'id="task-decisions"' in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; Use SQLite" in page and "<script>alert(1)" not in page
    assert "from the agent, unchecked" in page
    snap = _task_snapshot(app.state.ctx, store.get("run"), None, "log progress")
    assert snap["progress"] == "50 % · Halfway" and snap["agent_decisions"][0]["text"].endswith("Use SQLite")
    store.save(Task("plain", "u/one", "Plain", "", "codex", "local", 1.0, status="done", finished_at=2.0))
    assert 'id="task-decisions"' not in client.get("/tasks/plain").text
    assert _task_snapshot(app.state.ctx, store.get("plain"), None, "log progress")["progress"] == "log progress"


def test_telegram_never_carries_the_reports():
    task = _task(status="failed", message="boom", steps=["10:00:00 Running Codex…"], reports=REPORTS,
                 finished_at=2.0, started_at=1.0)
    html = build_task_html(task)
    assert "Halfway" not in html and "SQLite" not in html
