import datetime as dt
import logging
import time

from fastapi.testclient import TestClient

from baton.config import Settings
from baton.task_store import Task
from baton.web import create_app
from baton.worktree_cleanup import DAY_SECONDS, WorktreeCleanup
from test_runner import git, make_repo


def _add_task(store, repo, task_id, finished_at, *, status="done", start_from=""):
    branch = f"baton/{task_id}"
    path = store.dir / "worktrees" / f"demo-{task_id}"
    path.parent.mkdir(parents=True, exist_ok=True)
    git(repo, "worktree", "add", "-b", branch, str(path), "main")
    store.save(Task(task_id, "x/demo", task_id, "", "codex", "local", 1, status=status,
                    branch=branch, worktree=str(path), finished_at=finished_at, start_from=start_from))
    return path


def test_machines_preview_and_clean_recheck_guards(tmp_path, monkeypatch, caplog):
    repo, _ = make_repo(tmp_path)
    data = tmp_path / "data"
    protected = data / "worktrees" / "demo-protected"
    app = create_app(Settings(data_dir=data, local_paths=f"x/demo={repo}", self_update=False,
                              work_folders=[("Protected", str(protected))]))
    ctx = app.state.ctx
    store = ctx.store
    monkeypatch.setattr(ctx.machines, "list_machines", lambda: [])
    now = time.time()
    old = now - 8 * DAY_SECONDS
    clean = _add_task(store, repo, "clean", old)
    later_dirty = _add_task(store, repo, "later", old)
    unpushed = _add_task(store, repo, "unpushed", old)
    (unpushed / "local.txt").write_text("Local result", encoding="utf-8")
    git(unpushed, "add", "local.txt")
    git(unpushed, "commit", "-m", "Keep this local commit")
    parent = _add_task(store, repo, "parent", old)
    kept = [
        _add_task(store, repo, "running", None, status="running"),
        _add_task(store, repo, "queued", None, status="queued", start_from="baton/parent"),
        _add_task(store, repo, "protected", old),
        _add_task(store, repo, "recent", now - 6 * DAY_SECONDS),
        _add_task(store, repo, "unknown-age", None),
        unpushed, parent,
    ]
    assert ctx.worktree_cleanup.preferences() == (False, 7)
    count, size = ctx.worktree_cleanup.preview(7)
    assert (count, size) == (2, sum(p.stat().st_size for wt in (clean, later_dirty) for p in wt.iterdir()))
    with caplog.at_level(logging.INFO, logger="baton.worktree_cleanup"):
        # No lifespan: the route test must not dispatch the fake queued tasks.
        client = TestClient(app)
        csrf = {"csrf": ctx.csrf_token}
        assert "2 worktrees can be removed" in client.get("/machines").text
        assert clean.is_dir() and store.get("clean").worktree == str(clean)
        assert client.post("/machines/worktrees/clean").status_code == 403
        assert client.post("/machines/worktrees/clean", data=csrf,
                           headers={"Origin": "https://other.invalid"}).status_code == 403

        (later_dirty / "new.txt").touch()
        response = client.post("/machines/worktrees/clean", data=csrf)
        assert response.status_code == 200 and "1 worktree removed." in response.text
        assert "0 worktrees can be removed" in response.text
        assert not clean.exists() and store.get("clean").worktree == ""
        git(repo, "show-ref", "--verify", "refs/heads/baton/clean")
        assert all(wt.is_dir() for wt in [later_dirty, *kept])

        settings = "/machines/worktrees/settings"
        assert client.post(settings, data={"enabled": "true", "days": "9"}).status_code == 403
        assert client.post(settings, data={**csrf, "enabled": "true", "days": "0"}).status_code == 400
        assert ctx.worktree_cleanup.preferences() == (False, 7)
        response = client.post(settings, data={**csrf, "enabled": "true", "days": "9"})
        assert "Worktree cleanup settings saved." in response.text
        assert ctx.worktree_cleanup.preferences() == (True, 9)
        assert client.post(settings, data={**csrf, "days": "9"}).status_code == 200
        assert ctx.worktree_cleanup.preferences() == (False, 9)
    assert "Removed worktree for task clean (manual cleanup)" in caplog.messages


def test_daily_cleanup_is_opt_in_and_runs_once_per_date_across_restart(tmp_path, caplog):
    repo, _ = make_repo(tmp_path)
    app = create_app(Settings(data_dir=tmp_path / "data", local_paths=f"x/demo={repo}", self_update=False))
    cleanup = app.state.ctx.worktree_cleanup
    now = dt.datetime(2026, 12, 3, 10).timestamp()
    old = _add_task(cleanup.store, repo, "old", now - 7 * DAY_SECONDS)
    recent = _add_task(cleanup.store, repo, "recent", now - 6 * DAY_SECONDS)

    cleanup.tick(now=now)
    assert old.is_dir()
    cleanup.set_preferences(True, 7)
    with caplog.at_level(logging.INFO, logger="baton.worktree_cleanup"):
        cleanup.tick(now=now)
        assert not old.exists() and recent.is_dir()
        assert "Removed worktree for task old (daily cleanup)" in caplog.messages

        # A second process can see both the saved setting and that today ran.
        late = _add_task(cleanup.store, repo, "late", now - 8 * DAY_SECONDS)
        restarted = WorktreeCleanup(cleanup.store, cleanup.repos, [])
        assert restarted.preferences() == (True, 7)
        restarted.tick(now=now + 60)
        assert late.is_dir()
        restarted.tick(now=now + DAY_SECONDS)
        assert not late.exists() and not recent.exists()
