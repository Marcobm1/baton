"""GN-86: "Continue" on a task whose PR is still open starts from the PR's head."""

import re
import subprocess
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from baton import runner as runner_mod, web
from baton.agents import build_prompt, review_start_note
from baton.config import Settings
from baton.github import Hub, Project
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse
from baton.task_store import is_task_branch

AVAILABLE = {"claude-code": "", "codex": "", "opencode": "", "local": "no model"}
CATALOGS = {"codex": {"gpt-a": {"label": "GPT A", "efforts": ["low", "high"]}}}
PR_URL = "https://github.com/u/demo/pull/7"


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def make_repo_with_open_pr(tmp_path: Path) -> tuple[Path, Path]:
    """An origin with `main` and the branch of an earlier task whose PR is still open."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work = tmp_path / "root" / "demo"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "config", "commit.gpgsign", "false")
    (work / "README.md").write_text("hi\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "-u", "origin", "main")
    git(work, "checkout", "-q", "-b", "baton/first")
    (work / "PR.md").write_text("the open PR's work\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "PR work")
    git(work, "push", "-q", "origin", "baton/first")
    git(work, "checkout", "-q", "main")
    return work, origin


# The fake agent records whether the open PR's file was in its worktree, then changes something.
SCRIPT = ("import os, sys; sys.stdin.read(); "
          "open('SEEN.md', 'w').write('yes' if os.path.exists('PR.md') else 'no')")


def _runner(tmp_path, work):
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: "https://github.com/x/demo/pull/2")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", SCRIPT]
    return store, r


def _run(store, r, task_id, start_from):
    r.submit(Task(id=task_id, repo="x/demo", title="Fix it", details="", agent="codex", where="local",
                  created_at=time.time(), branch=f"baton/{task_id}", base="main", start_from=start_from))
    for _ in range(1200):
        t = store.get(task_id)
        if t and t.status not in ("queued", "running"):
            assert t.status == "done", t.message
            return t
        time.sleep(0.05)
    raise AssertionError("task did not finish")


def test_followup_worktree_starts_from_the_open_prs_head(tmp_path, monkeypatch):
    work, origin = make_repo_with_open_pr(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store, r = _runner(tmp_path, work)
    pr_head = git(origin, "rev-parse", "baton/first")

    done = _run(store, r, "second", "baton/first")
    assert done.start_from == "baton/first"
    assert any("from origin/baton/first" in s for s in done.steps)
    # The worktree had the PR's commit: the agent saw its file, and its branch builds on it.
    assert git(origin, "show", "baton/second:SEEN.md") == "yes"
    assert git(origin, "merge-base", "baton/first", "baton/second") == pr_head

    # The PR's branch was deleted (closed or merged) while the follow-up waited: start from main.
    git(work, "push", "-q", "origin", "--delete", "baton/first")
    gone = _run(store, r, "third", "baton/first")
    assert gone.start_from == "" and any("from origin/main" in s for s in gone.steps)
    assert git(origin, "show", "baton/third:SEEN.md") == "no"


def test_a_pr_already_merged_into_the_base_starts_from_the_base(tmp_path, monkeypatch):
    work, origin = make_repo_with_open_pr(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    git(work, "merge", "-q", "--no-ff", "-m", "Merge PR", "baton/first")
    git(work, "push", "-q", "origin", "main")
    store, r = _runner(tmp_path, work)
    done = _run(store, r, "second", "baton/first")
    # Its work arrives through main, once; the task no longer claims to build on the PR.
    assert done.start_from == "" and any("from origin/main" in s for s in done.steps)
    assert git(origin, "show", "baton/second:SEEN.md") == "yes"


def test_only_task_branches_are_fetched():
    assert is_task_branch("baton/20261202-132903-gn-86-continue")
    for bad in ("main", "baton/", "baton/../main", "--upload-pack=x", "baton/a b", "refs/heads/baton/x",
                "baton/x:refs/heads/main", "baton/a..b"):
        assert not is_task_branch(bad), bad


def test_prompts_say_the_work_starts_from_the_pr():
    task = Task("second", "u/demo", "Fix", "", "codex", "local", 1, branch="baton/second", base="main",
                start_from="baton/first")
    assert "still-open pull request branch `baton/first`" in build_prompt(task)
    assert "git diff origin/baton/first...HEAD" in review_start_note(task)
    task.start_from = ""
    assert "still-open" not in build_prompt(task) and review_start_note(task) == ""


def _app(tmp_path, monkeypatch, state, calls):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        calls.append((repo, number))
        return None if state is None else {"number": number, "state": state}

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(web.Runner, "agents_available", lambda self: AVAILABLE)
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOGS.get(agent, {}))
    monkeypatch.setattr(web, "opencode_models", lambda: [])
    monkeypatch.setattr(web.LocalRepos, "get", lambda self, repo: tmp_path)
    store = runner_mod.TaskStore(tmp_path)
    monkeypatch.setattr(web.Runner, "submit", lambda self, task: store.save(task))
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang="en", github_token="test")))
    store.save(Task("first", "u/demo", "Export", "", "codex", "local", 1, status="done", model="gpt-a",
                    branch="baton/first", base="main", pr_url=PR_URL))
    return client, store


def _continue(client, store) -> tuple[str, Task]:
    form = client.get("/tasks/new?followup=first").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', form)[1]
    response = client.post("/tasks", data={"csrf": csrf, "followup": "first", "repo": "u/demo",
                           "where": "local:codex", "model": "gpt-a", "title": "Follow up", "details": "More"},
                           follow_redirects=False)
    assert response.status_code == 303
    return form, store.get(response.headers["location"].split("/")[-1])


def test_continue_on_an_open_pr_starts_from_its_branch(tmp_path, monkeypatch):
    calls = []
    client, store = _app(tmp_path, monkeypatch, "open", calls)
    form, saved = _continue(client, store)
    assert "is still open: this follow-up starts from its head" in form and PR_URL in form
    assert saved.start_from == "baton/first" and saved.base == "main"
    # Asked live on the form and again on submit, never cached.
    assert calls == [("u/demo", 7), ("u/demo", 7)]


def test_continue_on_a_closed_merged_or_unknown_pr_starts_from_the_base(tmp_path, monkeypatch):
    for state, notice in (("closed", "was closed without merging"), (None, "could not check"),
                          ("error", "could not check")):
        calls = []
        client, store = _app(tmp_path / str(state), monkeypatch, state, calls)
        form, saved = _continue(client, store)
        assert notice in form and saved.start_from == "", state
    # Merged: no notice needed, and once Baton knows it merged it does not even ask GitHub.
    calls = []
    client, store = _app(tmp_path / "merged", monkeypatch, "open", calls)
    first = store.get("first")
    first.merged = True
    store.save(first)
    form, saved = _continue(client, store)
    assert saved.start_from == "" and calls == [] and "followup-from-pr" not in form


def test_start_from_survives_a_restart(tmp_path):
    store = TaskStore(tmp_path)
    store.save(Task("t", "u/demo", "T", "", "codex", "local", 1, start_from="baton/first"))
    assert TaskStore(tmp_path).get("t").start_from == "baton/first"
