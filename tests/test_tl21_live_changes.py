"""TL-21: "4 files · +60 −9 so far" on a running task, read from its own worktree."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

from baton import live_changes
from baton.live_changes import LiveChanges

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    _git(path, "init", "-q")
    (path / "app.py").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
    (path / "gone.txt").write_text("old\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "start")
    return path


def _edit(path: Path) -> None:
    (path / "app.py").write_text("a = 1\nb = 20\nc = 3\nd = 4\n", encoding="utf-8")   # +2 −1
    (path / "gone.txt").unlink()                                                        # −1
    (path / "pkg").mkdir()
    (path / "pkg" / "new.py").write_text("x = 1\ny = 2\nz = 3", encoding="utf-8")       # new, 3 lines
    (path / ".baton-artifacts").mkdir()
    (path / ".baton-artifacts" / "shot.png").write_bytes(b"\x89PNG\0\0")                # never listed


@needs_git
def test_an_edited_temporary_repository_reads_as_files_and_lines(tmp_path):
    wt = _repo(tmp_path / "wt")
    assert live_changes.read(wt) == {"files": 0, "insertions": 0, "deletions": 0, "paths": [], "more": 0}
    _edit(wt)
    got = live_changes.read(wt)
    assert got["files"] == 3
    assert (got["insertions"], got["deletions"]) == (5, 2)
    by_path = {p["path"]: p for p in got["paths"]}
    assert by_path["app.py"] == {"path": "app.py", "ins": 2, "del": 1, "binary": False, "new": False}
    assert by_path["gone.txt"]["del"] == 1
    assert by_path["pkg/new.py"] == {"path": "pkg/new.py", "ins": 3, "del": 0, "binary": False, "new": True}
    assert not any(p.startswith(".baton-artifacts") for p in by_path)
    # Reading never leaves git's index lock behind or touches the index (--no-optional-locks).
    assert not (wt / ".git" / "index.lock").exists()


def test_parse_skips_the_old_path_of_a_rename_and_caps_the_list():
    status = "R  new.txt\0old.txt\0?? fresh.bin\0"
    got = live_changes.parse("", status)
    assert [p["path"] for p in got["paths"]] == ["fresh.bin"]
    many = "".join(f"1\t0\tf{i}.txt\0" for i in range(live_changes.MAX_PATHS + 7))
    got = live_changes.parse(many, "")
    assert got["files"] == live_changes.MAX_PATHS + 7
    assert len(got["paths"]) == live_changes.MAX_PATHS and got["more"] == 7
    assert live_changes.parse("-\t-\timg.png\0", "")["paths"][0]["binary"] is True


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_one_reading_every_15_seconds_and_a_slow_one_skips_a_round(tmp_path):
    clock = _Clock()
    calls = []

    def git(wt, args):
        calls.append(args[0])
        if args[0] == "diff":
            clock.now += slow[0]          # the reading takes this long
            return "1\t0\ta.py\0"
        return ""

    slow = [0.1]
    live = LiveChanges(git=git, clock=clock)
    first = live.get("t1", tmp_path)
    assert first["files"] == 1 and calls == ["diff", "status"]
    clock.now += 14
    assert live.get("t1", tmp_path) == first
    assert len(calls) == 2, "a second page within 15 s shares the reading"
    clock.now += 1.5
    live.get("t1", tmp_path)
    assert len(calls) == 4

    slow[0] = 2.5                          # over 2 s: the next round is skipped
    clock.now += 16
    live.get("t1", tmp_path)
    assert len(calls) == 6
    clock.now += 16
    live.get("t1", tmp_path)
    assert len(calls) == 6, "the round after a slow reading is skipped"
    clock.now += 15
    live.get("t1", tmp_path)
    assert len(calls) == 8
    assert live.readings == 4


def test_a_failed_git_keeps_the_last_reading(tmp_path):
    answers = iter(["1\t1\ta.py\0", "", None])
    live = LiveChanges(git=lambda wt, args: next(answers), interval=0)
    assert live.get("t", tmp_path)["files"] == 1
    assert live.get("t", tmp_path)["files"] == 1, "git failing does not blank the page"


# --- The task page's live stream ------------------------------------------------------


def _running(tmp_path, monkeypatch, *, worktree: bool):
    from test_queue import _task, _web

    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    ctx = c.app.state.ctx
    ctx.task_sse_keepalive = 0
    ctx.task_sse_poll = 0.02
    ctx.runner.set_overheated(True)          # the runner starts nothing; the test plays the run
    task = _task("live1")
    task.status = "running"
    task.started_at = time.time()
    if worktree:
        from baton.worktree import task_worktree_path
        wt = task_worktree_path(ctx.store.dir, task)
        _repo(wt)
        _edit(wt)
        task.worktree = str(wt)
    ctx.store.save(task)
    return c, ctx, task


def _finish_soon(ctx, task, after=0.6):
    def finish():
        time.sleep(after)
        task.status = "failed"
        ctx.store.save(task)
    threading.Thread(target=finish, daemon=True).start()


def _updates(body: str) -> list[dict]:
    return [json.loads(frame.split("data: ", 1)[1]) for frame in body.split("\n\n")
            if frame.startswith("event: update")]


@needs_git
def test_the_stream_of_a_watched_running_task_sends_its_changes(tmp_path, monkeypatch):
    c, ctx, task = _running(tmp_path, monkeypatch, worktree=True)
    _finish_soon(ctx, task, after=3)         # git answers late on a slow computer
    body = c.get(f"/api/tasks/{task.id}/events").text
    changes = [u["changes"] for u in _updates(body) if "changes" in u]
    assert len(changes) == 1, "an unchanged reading is not sent again"
    assert changes[0]["files"] == 3 and changes[0]["insertions"] == 5
    assert ctx.live_changes.readings == 1, "one reading per 15 s, however often the stream polls"


@needs_git
def test_no_git_call_happens_without_a_watcher(tmp_path, monkeypatch):
    c, ctx, task = _running(tmp_path, monkeypatch, worktree=True)
    calls = []
    real = ctx.live_changes.git
    ctx.live_changes.git = lambda wt, args: calls.append(args) or real(wt, args)

    # The page itself never runs git: the first reading comes with its stream.
    page = c.get(f"/tasks/{task.id}")
    assert page.status_code == 200 and 'id="task-changes"' in page.text
    time.sleep(0.2)
    assert calls == []

    # A tab in the background (?hidden=1) is not watching either.
    _finish_soon(ctx, task, after=0.3)
    body = c.get(f"/api/tasks/{task.id}/events?hidden=1").text
    assert "event: done" in body
    assert calls == [] and not any("changes" in u for u in _updates(body))


def test_a_task_without_its_own_worktree_never_runs_git(tmp_path, monkeypatch):
    c, ctx, task = _running(tmp_path, monkeypatch, worktree=False)
    calls = []
    ctx.live_changes.git = lambda wt, args: calls.append(args)
    _finish_soon(ctx, task, after=0.3)
    c.get(f"/api/tasks/{task.id}/events")
    assert calls == [], "no worktree folder yet: nothing to read"


@needs_git
def test_in_chromium_the_page_shows_the_count_and_folds_out_the_files(tmp_path, monkeypatch, chromium):  # noqa: F811
    from test_tl07_stream import _serve

    browser, expect = chromium
    c, ctx, task = _running(tmp_path, monkeypatch, worktree=True)
    server, worker, listener = _serve(c.app)
    page = browser.new_page()
    try:
        page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}/tasks/{task.id}")
        box = page.locator("#task-changes")
        expect(box).to_be_visible(timeout=10000)
        expect(box.locator("summary")).to_have_text("3 files · +5 −2 so far")
        box.locator("summary").click()
        expect(box).to_have_attribute("open", "")
        rows = box.locator("li")
        expect(rows.first).to_be_visible()
        expect(rows).to_have_count(3)
        expect(box.locator("li", has_text="pkg/new.py")).to_contain_text("new")
        expect(box.locator("li", has_text="app.py")).to_contain_text("+2 −1")
        shot = Path(__import__("os").environ.get("TL21_SHOT", ""))
        if shot.name:            # visual proof for the report: let the fold-out animation end
            page.wait_for_timeout(600)
            page.screenshot(path=str(shot), full_page=False)
    finally:
        page.close()
        task.status = "failed"
        ctx.store.save(task)
        server.should_exit = True
        worker.join(10)
