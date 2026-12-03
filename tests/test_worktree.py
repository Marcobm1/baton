from baton.__main__ import main
from baton.runner import LocalRepos, Runner, Task, TaskStore
from test_runner import git, make_repo


def test_prune_worktrees_previews_then_removes_only_clean_finished_tasks(tmp_path, monkeypatch, capsys):
    repo, _ = make_repo(tmp_path)
    other_repo, _ = make_repo(tmp_path / "other")
    store = TaskStore(tmp_path / "data")
    root = store.dir / "worktrees"
    root.mkdir(parents=True)
    (repo / ".git" / "info" / "exclude").write_text("ignored.txt\n", encoding="utf-8")

    def add(task_id, status, *, recorded=True, registered_branch=None, clone=repo, path=None):
        wt = path or root / f"demo-{task_id}"
        branch = f"baton/{task_id}"
        git(clone, "worktree", "add", "-b", registered_branch or branch, str(wt), "main")
        store.save(Task(task_id, "x/demo", task_id, "", "codex", "local", 0, status=status,
                        branch=branch, worktree=str(wt) if recorded else ""))
        return wt

    clean = add("clean", "done")
    (clean / "committed.txt").write_text("committed locally", encoding="utf-8")
    git(clean, "add", "committed.txt")
    git(clean, "commit", "-m", "Local task result")
    git(clean, "push", "origin", "HEAD")
    legacy = add("legacy", "no-changes", recorded=False)
    failed = add("failed", "failed")
    cancelled = add("cancelled", "cancelled")
    changed_after_preview = add("later", "done")
    active = add("active", "running")
    queued = add("queued", "queued")
    tracked = add("tracked", "failed")
    (tracked / "README.md").write_text("unfinished", encoding="utf-8")
    git(tracked, "add", "README.md")
    untracked = add("untracked", "cancelled")
    (untracked / "new.txt").touch()
    ignored = add("ignored", "done")
    (ignored / "ignored.txt").touch()
    locked = add("locked", "done")
    git(repo, "worktree", "lock", str(locked))
    wrong_branch = add("branch", "done", registered_branch="unrelated")
    wrong_repo = add("other", "done", clone=other_repo)
    outside = add("outside", "done", path=tmp_path / "outside")
    unknown = root / "demo-unknown"
    git(repo, "worktree", "add", "-b", "baton/unknown", str(unknown), "main")
    ordinary = root / "demo-ordinary"
    ordinary.mkdir()
    store.save(Task("ordinary", "x/demo", "Ordinary folder", "", "codex", "local", 0,
                    status="done", branch="baton/ordinary", worktree=str(ordinary)))
    folder = root / "demo-folder"
    git(repo, "worktree", "add", "-b", "baton/folder", str(folder), "main")
    store.save(Task("folder", "folder:demo", "Work folder", "", "codex", "local", 0,
                    status="done", branch="baton/folder", worktree=str(folder)))

    monkeypatch.setenv("BATON_DATA_DIR", str(store.dir))
    monkeypatch.setenv("BATON_LOCAL_ROOT", "")
    monkeypatch.setenv("BATON_LOCAL_PATHS", f"x/demo={repo}")
    monkeypatch.setenv("BATON_ENV_FILE", str(tmp_path / "absent.env"))

    eligible = (clean, legacy, failed, cancelled)
    kept = (active, queued, tracked, untracked, ignored, locked, wrong_branch, wrong_repo,
            outside, unknown, ordinary, folder)
    assert main(["prune-worktrees"]) == 0
    preview = capsys.readouterr().out
    assert preview.count("Would remove") == len(eligible) + 1
    assert "ignored: Kept" in preview and "locked: Kept" in preview
    assert all(wt.is_dir() for wt in (*eligible, *kept, changed_after_preview))
    assert store.get("clean").worktree == str(clean)

    (changed_after_preview / "new.txt").touch()
    assert main(["prune-worktrees", "--apply"]) == 0
    applied = capsys.readouterr().out
    assert applied.count(": Removed") == len(eligible) and "later: Kept" in applied
    assert all(not wt.exists() for wt in eligible)
    assert all(wt.is_dir() for wt in (*kept, changed_after_preview))
    for task_id in ("clean", "legacy", "failed", "cancelled"):
        assert store.get(task_id).worktree == ""
        git(repo, "show-ref", "--verify", f"refs/heads/baton/{task_id}")
    git(repo, "cat-file", "-e", "baton/clean:committed.txt")
    assert store.get("tracked").worktree == str(tracked)
    assert main(["prune-worktrees", "--apply"]) == 0
    assert ": Removed" not in capsys.readouterr().out


def test_prune_worktrees_can_clean_a_task_interrupted_by_restart(tmp_path, monkeypatch, capsys):
    repo, _ = make_repo(tmp_path)
    store = TaskStore(tmp_path / "data")
    wt = store.dir / "worktrees" / "demo-interrupted"
    wt.parent.mkdir(parents=True)
    git(repo, "worktree", "add", "-b", "baton/interrupted", str(wt), "main")
    store.save(Task("interrupted", "x/demo", "Interrupted", "", "codex", "local", 0,
                    status="running", branch="baton/interrupted", worktree=str(wt)))
    repos = LocalRepos("", f"x/demo={repo}")
    runner = Runner(store, repos, timeout=1, local_model="", local_provider="ollama",
                    git_name="T", git_email="t@example.com", open_pr=lambda *args: "")
    runner.recover()

    monkeypatch.setenv("BATON_DATA_DIR", str(store.dir))
    monkeypatch.setenv("BATON_LOCAL_PATHS", f"x/demo={repo}")
    monkeypatch.setenv("BATON_LOCAL_ROOT", "")
    monkeypatch.setenv("BATON_ENV_FILE", str(tmp_path / "absent.env"))
    assert main(["prune-worktrees", "--apply"]) == 0
    assert "interrupted: Removed" in capsys.readouterr().out
    task = store.get("interrupted")
    assert task.status == "failed" and task.finished_at and not task.worktree
    assert not wt.exists()
