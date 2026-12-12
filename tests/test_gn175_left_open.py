"""GN-175: left-open PRs stay mergeable; the queue says when it waits on one.

GitHub is faked; git is real (a bare "origin" on disk), as in test_auto_merge.py.
"""

import subprocess
import sys
import threading
import time

from baton import runner as runner_mod
from baton.left_open import SYNC_EVERY, WAIT_ALERT, WAITING_PR, LeftOpenWatch
from baton.runner import Task

from test_auto_merge import FAILED, FakeGitHub, _runner, _start
from test_runner import git, make_repo

STATUS = """---
name: Demo
status: active
updated: 2026-12-01
updated_by: human
---

## Next
- [ ] [DM-01] First
- [ ] [DM-02] Second

## Log
- 2026-12-01 (human): start
"""

BRANCH_EDIT = (
    "import pathlib; p = pathlib.Path('STATUS.md'); s = p.read_text();"
    "s = s.replace('- [ ] [DM-01] First', '- [x] [DM-01] 2026-12-02 First');"
    "s = s.replace('## Log\\n', '## Log\\n- 2026-12-02 (codex): did DM-01\\n');"
    "p.write_text(s)"
)


def _main_moves(work, name, text):
    (work / name).write_text(text)
    git(work, "add", "-A")
    git(work, "commit", "-qm", f"edit {name}")
    git(work, "push", "-q", "origin", "main")


def _left_open(tmp_path, monkeypatch, script):
    work, origin = make_repo(tmp_path)
    (work / "STATUS.md").write_text(STATUS)
    git(work, "add", "-A")
    git(work, "commit", "-qm", "status")
    git(work, "push", "-q", "origin", "main")
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(FAILED)
    store, r, _ = _runner(tmp_path, work, gh)
    r._agent_cmd = lambda task, wt, restricted=False: [sys.executable, "-c", script]
    # Saving "done" precedes the final dispatch. Do not let that dispatch
    # consume a synthetic waiting task inserted by a test after _start returns.
    dispatched = threading.Event()
    r.on_finished = lambda task: dispatched.set()
    task = _start(r, store, "claude-code")
    assert dispatched.wait(timeout=10)
    assert task.status == "done" and not task.merged and task.message.startswith("Pull request left open")
    return work, origin, store, r, task


def _origin_file(origin, ref, name):
    return subprocess.run(["git", "-C", str(origin), "show", f"{ref}:{name}"], capture_output=True,
                          text=True, check=True).stdout


def test_status_only_conflict_is_synced(tmp_path, monkeypatch):
    work, origin, store, r, task = _left_open(tmp_path, monkeypatch, BRANCH_EDIT)
    _main_moves(work, "STATUS.md", STATUS.replace("## Log\n", "## Log\n- 2026-12-03 (human): main moved\n")
                .replace("- [ ] [DM-02] Second", "- [x] [DM-02] 2026-12-03 Second"))
    outcome = LeftOpenWatch(r).sync_all()
    assert outcome == [(task.id, "synced")]
    merged = _origin_file(origin, f"baton/{task.id}", "STATUS.md")
    assert "main moved" in merged and "did DM-01" in merged and "<<<<" not in merged
    # The branch now contains main, so GitHub can merge it.
    subprocess.run(["git", "-C", str(origin), "merge-base", "--is-ancestor", "main", f"baton/{task.id}"],
                   check=True)
    assert LeftOpenWatch(r).sync_all() == [(task.id, "current")]
    assert not (store.dir / "worktrees" / f"sync-{task.id}").exists()


def test_code_conflict_is_left_alone(tmp_path, monkeypatch):
    script = "open('README.md', 'w').write('branch\\n')"
    work, origin, store, r, task = _left_open(tmp_path, monkeypatch, script)
    before = subprocess.run(["git", "-C", str(origin), "rev-parse", f"baton/{task.id}"],
                            capture_output=True, text=True, check=True).stdout
    _main_moves(work, "README.md", "main\n")
    assert LeftOpenWatch(r).sync_all() == [(task.id, "left")]
    after = subprocess.run(["git", "-C", str(origin), "rev-parse", f"baton/{task.id}"],
                           capture_output=True, text=True, check=True).stdout
    assert before == after


def test_tick_syncs_every_thirty_minutes(tmp_path, monkeypatch):
    work, origin, store, r, task = _left_open(tmp_path, monkeypatch, BRANCH_EDIT)
    now = [1000.0]
    watch = LeftOpenWatch(r, clock=lambda: now[0])
    calls = []
    watch.sync_all = lambda: calls.append(now[0]) or []
    watch.tick()
    now[0] += 60
    watch.tick()
    now[0] += SYNC_EVERY
    watch.tick()
    assert calls == [1000.0, 1000.0 + 60 + SYNC_EVERY]


def test_wait_alert_is_sent_once_after_thirty_minutes(tmp_path, monkeypatch):
    work, origin, store, r, task = _left_open(tmp_path, monkeypatch, BRANCH_EDIT)
    store.save(Task(id="next", repo="x/demo", title="Second", details="", agent="codex", where="local",
                    created_at=time.time(), status="queued", status_project_id="x/demo",
                    status_task_id="DM-02", predecessor_runs=[task.id], message=WAITING_PR))
    sent, now = [], [5000.0]
    watch = LeftOpenWatch(r, alert=sent.append, clock=lambda: now[0])
    assert watch.check_waits(now[0]) == [] and sent == []
    now[0] += WAIT_ALERT - 1
    assert watch.check_waits(now[0]) == []
    now[0] += 1
    assert len(watch.check_waits(now[0])) == 1
    now[0] += 3600
    assert watch.check_waits(now[0]) == []
    assert len(sent) == 1 and sent[0]["pr_url"] == task.pr_url and sent[0]["item"] == "DM-02"
