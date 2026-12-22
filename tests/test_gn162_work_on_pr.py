"""GN-162: "Work on this PR" for any open pull request on the project page.

A task starts from the PR's head branch (also Dependabot or hand-made ones); a fork's
branch is never fetched, and Baton only ever deletes `baton/` branches."""

import asyncio
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from baton import runner as runner_mod, web
from baton.agents import build_prompt, review_start_note
from baton.config import Settings
from baton.github import Hub, Project
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse
from baton.task_store import is_pr_branch

AVAILABLE = {"claude-code": "", "codex": "", "opencode": "", "local": "no model"}
CATALOGS = {"codex": {"gpt-a": {"label": "GPT A", "efforts": ["low", "high"]}}}
DEP_BRANCH = "dependabot/pip/httpx-0.28.1"


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


# --- branch names -------------------------------------------------------------------

def test_pr_head_branches_baton_may_start_from():
    for good in (DEP_BRANCH, "dependabot/npm_and_yarn/@types/node-20.1.0", "fix-typo", "marco/readme",
                 "baton/20261208-gn-162", "renovate/major-v2", "feature/a+b"):
        assert is_pr_branch(good), good


def test_names_that_never_reach_git_fetch():
    for bad in ("", "-x", "--upload-pack=x", "a..b", "a:b", "refs/heads/main", "HEAD", "a b", "x.lock",
                "x.", ".hidden", "a/.b", "a//b", "a/", "/a", "a@{1}", "a\\b", "x" * 201, "ñ"):
        assert not is_pr_branch(bad), bad


# --- GitHub answers -------------------------------------------------------------------

def _hub_with(monkeypatch, handler) -> Hub:
    hub = Hub(Settings(github_token="test", lang="en"))
    real = httpx.AsyncClient
    monkeypatch.setattr(hub, "_client", lambda: real(base_url="https://api.github.com",
                                                      transport=httpx.MockTransport(handler)))
    return hub


def test_open_pulls_carry_the_head_branch_and_fork(monkeypatch):
    def handler(request):
        assert "headRefName" in request.content.decode()
        nodes = [{"number": 3, "title": "Bump httpx", "headRefName": DEP_BRANCH, "isCrossRepository": False,
                  "commits": {"nodes": []}},
                 {"number": 4, "title": "From a fork", "headRefName": "main", "isCrossRepository": True,
                  "commits": {"nodes": []}}]
        return httpx.Response(200, json={"data": {"repository": {"pullRequests": {
            "nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})

    pulls = asyncio.run(_hub_with(monkeypatch, handler).open_pulls("u/demo"))
    assert [(p["number"], p["head"], p["fork"]) for p in pulls] == [(3, DEP_BRANCH, False), (4, "main", True)]


def test_pull_state_names_the_head_branch_and_a_fork(monkeypatch):
    head_repo = {"full_name": "U/Demo"}

    def handler(request):
        if request.url.path.endswith("/pulls/3"):
            return httpx.Response(200, json={"state": "open", "title": "Bump httpx", "mergeable": True,
                                             "head": {"sha": "", "ref": DEP_BRANCH, "repo": head_repo}})
        return httpx.Response(404)

    hub = _hub_with(monkeypatch, handler)
    live = asyncio.run(hub.pull_state("u/demo", 3))
    assert (live["head_ref"], live["fork"], live["title"]) == (DEP_BRANCH, False, "Bump httpx")
    head_repo["full_name"] = "someone/demo"
    assert asyncio.run(hub.pull_state("u/demo", 3))["fork"] is True
    head_repo.clear()          # the fork was deleted: GitHub answers `repo: null`-like data
    assert asyncio.run(hub.pull_state("u/demo", 3))["fork"] is True


# --- project page and the New task form -------------------------------------------------

def _app(tmp_path, monkeypatch, live):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))
    calls = []

    async def load(self, force=False):
        return [project], []

    async def open_pulls(self, repo):
        return [{"number": 3, "title": "Bump httpx", "checks": "passed", "head": DEP_BRANCH, "fork": False},
                {"number": 4, "title": "Fork work", "checks": "none", "head": "main", "fork": True}]

    async def pull_state(self, repo, number):
        calls.append((repo, number))
        return None if live is None else {"number": number, **live}

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "open_pulls", open_pulls)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(web.Runner, "agents_available", lambda self: AVAILABLE)
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOGS.get(agent, {}))
    monkeypatch.setattr(web, "opencode_models", lambda: [])
    monkeypatch.setattr(web.LocalRepos, "get", lambda self, repo: tmp_path)
    store = runner_mod.TaskStore(tmp_path)
    monkeypatch.setattr(web.Runner, "submit", lambda self, task: store.save(task))
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang="en", github_token="test")))
    return client, store, calls


OPEN = {"state": "open", "title": "Bump httpx", "head_ref": DEP_BRANCH, "fork": False}


def test_project_page_offers_work_on_this_pr_except_for_forks(tmp_path, monkeypatch):
    client, _, _ = _app(tmp_path, monkeypatch, OPEN)
    page = client.get("/p/u/demo").text
    assert 'href="/tasks/new?repo=u/demo&amp;pr=3">Work on this PR' in page
    assert "pr=4" not in page and "From a fork: skipped" in page


def _post(client, pr="3"):
    form = client.get(f"/tasks/new?repo=u/demo&pr={pr}").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', form)[1]
    response = client.post("/tasks", data={"csrf": csrf, "repo": "u/demo", "pr": pr, "where": "local:codex",
                                           "model": "gpt-a", "title": "Fix the bump", "details": ""},
                           follow_redirects=False)
    assert response.status_code == 303
    return form, response.headers["location"]


def test_work_on_an_open_pr_starts_from_its_head_branch(tmp_path, monkeypatch):
    client, store, calls = _app(tmp_path, monkeypatch, OPEN)
    form, location = _post(client)
    assert "starts from the head of pull request https://github.com/u/demo/pull/3" in form
    assert 'name="pr" value="3"' in form and 'value="PR #3: Bump httpx"' in form
    assert f"branch `{DEP_BRANCH}`" in form
    saved = store.get(location.split("/")[-1])
    assert saved.start_from == DEP_BRANCH and saved.base == "main"
    # The task works on its own branch: the only kind Baton ever deletes.
    assert saved.branch.startswith("baton/") and saved.branch != DEP_BRANCH
    assert calls == [("u/demo", 3), ("u/demo", 3)]      # asked live on the form and on submit


def test_a_fork_closed_or_unreadable_pr_is_refused(tmp_path, monkeypatch):
    cases = (({**OPEN, "fork": True}, "comes from a fork"), ({"state": "closed"}, "was closed"),
             ({"state": "merged"}, "already merged"), (None, "could not read pull request"),
             ({**OPEN, "head_ref": "a..b"}, "does not pass to git"))
    for i, (live, why) in enumerate(cases):
        client, store, _ = _app(tmp_path / str(i), monkeypatch, live)
        form, location = _post(client)
        assert why in form and 'name="pr"' not in form, why
        assert location.startswith("/tasks/new?repo=u/demo&error=") and store.all() == [], why


def test_prompt_says_the_task_works_on_an_open_pr():
    task = Task("t", "u/demo", "Fix", "", "codex", "local", 1, branch="baton/t", base="main",
                start_from=DEP_BRANCH)
    assert "an open pull request the owner asked you to work on" in build_prompt(task)
    assert "belong to the pull request, still open" in review_start_note(task)
    assert f"git diff origin/{DEP_BRANCH}...HEAD" in review_start_note(task)


# --- the runner, for real on disk --------------------------------------------------------

SCRIPT = ("import os, sys; sys.stdin.read(); "
          "open('SEEN.md', 'w').write('yes' if os.path.exists('BUMP.md') else 'no')")


def test_the_worktree_starts_from_a_dependabot_branch_and_leaves_it_alone(tmp_path, monkeypatch):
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
    git(work, "checkout", "-q", "-b", DEP_BRANCH)
    (work / "BUMP.md").write_text("bump\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "Bump httpx")
    git(work, "push", "-q", "origin", DEP_BRANCH)
    git(work, "checkout", "-q", "main")
    pr_head = git(origin, "rev-parse", DEP_BRANCH)

    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: "https://github.com/x/demo/pull/9")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", SCRIPT]
    r.submit(Task(id="onpr", repo="x/demo", title="Fix", details="", agent="codex", where="local",
                  created_at=time.time(), branch="baton/onpr", base="main", start_from=DEP_BRANCH))
    for _ in range(1200):
        t = store.get("onpr")
        if t and t.status not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert t.status == "done", t.message
    assert t.start_from == DEP_BRANCH and any(f"from origin/{DEP_BRANCH}" in s for s in t.steps)
    assert git(origin, "show", "baton/onpr:SEEN.md") == "yes"
    assert git(origin, "merge-base", DEP_BRANCH, "baton/onpr") == pr_head
    assert git(origin, "rev-parse", DEP_BRANCH) == pr_head      # the PR's own branch is untouched


def test_a_bad_branch_name_in_start_from_falls_back_to_the_base(tmp_path):
    store = TaskStore(tmp_path)
    r = Runner(store, LocalRepos(str(tmp_path), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "")
    task = Task("t", "x/demo", "T", "", "codex", "local", 1, branch="baton/t", base="main",
                start_from="--upload-pack=x")
    store.save(task)
    assert r._start_ref(task, Path(tmp_path)) == "origin/main" and task.start_from == ""
