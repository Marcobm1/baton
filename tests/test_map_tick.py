"""GN-80: a map task that ran (and merged) in another repository is ticked in its own project.

Town Hall's HU-03 ran in Marcobm1/baton, merged, but stayed unticked in Town Hall's STATUS.md,
so it ran three times. Here GitHub is faked: `FakeRepo` is the second repository (the project's
own), with its commits, files and branch, so the tick, its archive and a failed write are checked
for real. The relaunch guard refuses a map task whose earlier run merged, unless "Run again".
"""

from __future__ import annotations

import json
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import runner as runner_mod
from baton.config import Settings
from baton.github import API, GitHubError, Hub, Project
from baton.review_merge import tick_in_project
from baton.runner import LocalRepos, Runner
from baton.status import parse as parse_status
from baton.task_map import parse_status_map
from baton.task_store import Task, TaskStore
from baton.web import create_app

HALL = """---
name: Hall
status: active
priority: high
summary: Town Hall.
next: Map of the hall
updated: 2026-11-30
updated_by: claude-code
---

## Done recently
- 2026-11-30: started.

## Next
### Hall (HU)
- [x] [HU-02] 2026-11-30 Rooms
- [ ] [HU-03] Map of the hall (after: HU-02)
  Draw it.
  Repo: x/demo
- [ ] [HU-04] Doors (after: HU-03)
  Repo: x/demo

## Log
- 2026-11-30 (claude-code): started.
"""
PR = "https://github.com/x/demo/pull/9"


class FakeRepo:
    """The project's own repository on a fake GitHub: commits of files and a `main` branch."""

    def __init__(self, files: dict[str, str], *, protected: bool = False, race: bool = False,
                 source_private: bool = False):
        self.source_private = source_private      # is x/demo, where the PR merged, private?
        self.commits = {"c0": {"files": dict(files), "parent": None, "message": "init"}}
        self.trees: dict[str, dict[str, str]] = {}
        self.head, self.protected, self.race = "c0", protected, race

    def push(self, files: dict[str, str], message: str = "someone else") -> None:
        sha = f"c{len(self.commits)}"
        self.commits[sha] = {"files": {**self.files, **files}, "parent": self.head, "message": message}
        self.head = sha

    @property
    def files(self) -> dict[str, str]:
        return self.commits[self.head]["files"]

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/x/demo":
            return httpx.Response(200, json={"private": self.source_private})
        path, method = request.url.path.removeprefix("/repos/x/hall"), request.method
        if method == "GET" and path == "":
            return httpx.Response(200, json={"default_branch": "main"})
        if method == "GET" and path == "/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": self.head}})
        if method == "GET" and path.startswith("/git/commits/"):
            return httpx.Response(200, json={"tree": {"sha": "t-" + path.rsplit("/", 1)[1]}})
        if method == "GET" and path.startswith("/contents/"):
            text = self.commits[request.url.params["ref"]]["files"].get(path.removeprefix("/contents/"))
            return httpx.Response(200, text=text) if text is not None else httpx.Response(404)
        body = json.loads(request.content or b"{}")
        if method == "POST" and path == "/git/trees":
            base = self.commits[body["base_tree"].removeprefix("t-")]["files"]
            sha = f"t{len(self.trees)}"
            self.trees[sha] = {**base, **{e["path"]: e["content"] for e in body["tree"]}}
            return httpx.Response(201, json={"sha": sha})
        if method == "POST" and path == "/git/commits":
            sha = f"c{len(self.commits)}"
            self.commits[sha] = {"files": self.trees[body["tree"]], "parent": body["parents"][0],
                                 "message": body["message"]}
            return httpx.Response(201, json={"sha": sha})
        if method == "PATCH" and path == "/git/refs/heads/main":
            assert body["force"] is False
            if self.race:                        # someone pushes while Baton writes
                self.race = False
                self.push({"README.md": "moved"})
            if self.protected:
                return httpx.Response(422, json={"message": "Cannot update this protected ref."})
            if self.commits[body["sha"]]["parent"] != self.head:
                return httpx.Response(422, json={"message": "Update is not a fast forward"})
            self.head = body["sha"]
            return httpx.Response(200, json={})
        return httpx.Response(404)


def _hub(monkeypatch, repo: FakeRepo, tmp_path) -> Hub:
    monkeypatch.setattr(Hub, "_sync_client", lambda self: httpx.Client(
        base_url=API, transport=httpx.MockTransport(repo.handler)))
    return Hub(Settings(github_token="t", owner_tag="(Marco)", data_dir=tmp_path, codex_home=tmp_path))


def _merged_run(**kw) -> Task:
    fields = dict(id="hu03", repo="x/demo", title="[HU-03] Map of the hall", details="", agent="codex",
                  where="local", created_at=time.time(), status="done", pr_url=PR, merged=True,
                  status_project_id="x/hall", status_task_id="HU-03")
    return Task(**(fields | kw))


def test_tick_in_another_repo_ticks_links_and_archives_in_one_commit(tmp_path, monkeypatch):
    repo = FakeRepo({"STATUS.md": HALL}, race=True)
    hub = _hub(monkeypatch, repo, tmp_path)
    assert hub.tick_map_task("x/hall", "HU-03", PR, "Done by Baton.") is True
    # The first write lost a race with another push: Baton read the new head and wrote again on top.
    commit = repo.commits[repo.head]
    assert repo.commits[commit["parent"]]["message"] == "someone else" and repo.files["README.md"] == "moved"
    assert commit["message"] == f"Mark done in STATUS.md: [HU-03] Map of the hall\n\nDone by Baton.\n\nMerged in {PR}"
    status, archive = repo.files["STATUS.md"], repo.files["docs/tasks-done.md"]
    # Ticked like "Mark done" (date after the ID, link before the dependency), then archived.
    assert "[HU-03]" not in status
    line = next(x for x in archive.splitlines() if "HU-03" in x)
    assert line.startswith("- [x] [HU-03] ") and f"Map of the hall ([x/demo#9]({PR})) (after: HU-02)" in line
    assert "next: Doors" in status and "updated_by: baton" in status and "docs/tasks-done.md" in status
    parsed = parse_status_map(status, owner_tag="(Marco)", archived=parse_status(
        status, owner_tag="(Marco)", archive=archive).archived_ids)
    assert not parsed.problems and [t.id for t in parsed.tasks if not t.done] == ["HU-04"]
    # Already ticked: nothing to write.
    head = repo.head
    assert hub.tick_map_task("x/hall", "HU-03", PR, "") is False and repo.head == head


def test_a_private_source_repo_is_not_linked(tmp_path, monkeypatch):
    """As in GN-69's review: the project's readers may not be the private repository's."""
    repo = FakeRepo({"STATUS.md": HALL}, source_private=True)
    assert _hub(monkeypatch, repo, tmp_path).tick_map_task("x/hall", "HU-03", PR, "Done by Baton.") is True
    line = next(x for x in repo.files["docs/tasks-done.md"].splitlines() if "HU-03" in x)
    assert line.startswith("- [x] [HU-03] 20") and line.endswith(" Map of the hall (after: HU-02)") and "](" not in line
    assert "x/demo" not in repo.commits[repo.head]["message"]


def test_merge_in_another_repo_ticks_its_project(tmp_path, monkeypatch):
    """The whole run: agent, PR, tests, merge in x/demo, then HU-03 ticked in x/hall."""
    from test_auto_merge import PASSED, FakeGitHub
    from test_runner import make_repo

    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    hall = FakeRepo({"STATUS.md": HALL})
    hub = _hub(monkeypatch, hall, tmp_path)

    class GitHub(FakeGitHub):
        map_source = staticmethod(lambda pid: hall.files["STATUS.md"])
        map_archive = staticmethod(lambda pid: hall.files.get("docs/tasks-done.md", ""))
        tick_map_task = staticmethod(hub.tick_map_task)

    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: PR,
               github=GitHub(PASSED), auto_merge=True, quota_left=lambda agent: None)
    r.ci_poll, r.ci_grace = 0.01, 0.05
    r.agents_available = lambda: {a: "" for a in runner_mod.AGENTS}
    r._agent_cmd = lambda task, wt, restricted=False: [sys.executable, "-c", "open('DONE.md','w').write('x')"]
    r.submit(Task(id="hu03", repo="x/demo", title="[HU-03] Map of the hall", details="", agent="codex",
                  where="local", created_at=time.time(), branch="baton/hu03", base="main",
                  status_project_id="x/hall", status_task_id="HU-03"))
    for _ in range(400):
        task = store.get("hu03")
        if task.finished:
            break
        time.sleep(0.05)
    assert task.status == "done" and task.merged, task.message
    assert "Ticked HU-03 in the STATUS.md of x/hall." in task.message
    assert "[x] [HU-03]" in hall.files["docs/tasks-done.md"]
    assert "Ticked HU-03" in store.read_log("hu03")


def test_same_repo_tasks_tick_themselves():
    calls = []
    github = type("G", (), {"tick_map_task": lambda self, *a: calls.append(a) or True})()
    task = _merged_run(status_project_id="x/demo")
    assert tick_in_project(github, task, lambda text: None) == "" and calls == []


def _app(tmp_path, monkeypatch, hall_source=HALL):
    hall = Project(id="x/hall", repo="x/hall", path="STATUS.md", branch="main", private=False,
                   html_url="https://github.com/x/hall", pushed_at=None,
                   status=parse_status(hall_source, fallback_name="Hall", owner_tag="(Marco)"))
    demo = Project(id="x/demo", repo="x/demo", path="STATUS.md", branch="main", private=False,
                   html_url="https://github.com/x/demo", pushed_at=None,
                   status=parse_status("---\nname: Demo\n---\n## Next\n", owner_tag="(Marco)"))

    async def load(self, force=False):
        return [hall, demo], []

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "map_source", lambda self, pid: hall_source)
    app = create_app(Settings(data_dir=tmp_path, github_token="t", owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    ctx.runner.set_overheated(True)          # keep launched runs queued
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {
        "codex": "", "opencode": "missing", "claude-code": "missing", "gemini": "missing", "local": "missing"})
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {})
    return app, ctx, hall


def test_failed_tick_keeps_mark_done_and_says_why(tmp_path, monkeypatch):
    repo = FakeRepo({"STATUS.md": HALL}, protected=True)
    _hub(monkeypatch, repo, tmp_path)
    app, ctx, hall = _app(tmp_path, monkeypatch)
    # Merged by hand after Baton left the PR open: the task page discovers it and tries to tick.
    ctx.store.save(_merged_run(merged=False, message="Pull request left open: tests failed."))
    monkeypatch.setattr(Hub, "pr_merged", lambda self, repo_, number: True)
    page = TestClient(app).get("/tasks/hu03").text
    task = ctx.store.get("hu03")
    assert task.merged and repo.head == "c0"
    assert "Could not tick HU-03 in the STATUS.md of x/hall" in task.message
    assert "Cannot update this protected ref." in task.message and "Use Mark done." in task.message
    assert "protected ref" in page and 'action="/p/x/hall/check"' in page
    assert "Could not tick HU-03" in ctx.store.read_log("hu03")


def test_tick_errors_are_reported_not_raised():
    def broken(*a):
        raise GitHubError("GitHub could not read the repository in x/hall (404).")
    github = type("G", (), {"tick_map_task": staticmethod(broken)})()
    logged = []
    note = tick_in_project(github, _merged_run(), logged.append)
    assert note == (" Could not tick HU-03 in the STATUS.md of x/hall: GitHub could not read the repository"
                    " in x/hall (404). Use Mark done.")
    assert "GitHubError" in logged[0]


@pytest.mark.parametrize("merged", [True, False])
def test_relaunching_a_merged_map_task_needs_run_again(tmp_path, monkeypatch, merged):
    app, ctx, hall = _app(tmp_path, monkeypatch)
    client = TestClient(app)
    ctx.store.save(_merged_run(merged=False))
    monkeypatch.setattr(Hub, "pr_merged", lambda self, repo_, number: merged)
    binding = {"status_project_id": "x/hall", "status_task_id": "HU-03"}
    page = client.get("/tasks/new", params=binding | {"repo": "x/demo"}).text
    assert ('name="run_again"' in page) is merged and (PR in page) is merged
    form = binding | {"repo": "x/demo", "title": "[HU-03] Again", "csrf": ctx.csrf_token, "where": "local:codex"}
    response = client.post("/tasks", data=form, follow_redirects=False)
    if merged:
        assert response.status_code == 409 and PR in response.json()["detail"]
        assert len(ctx.store.all()) == 1
        response = client.post("/tasks", data=form | {"run_again": "1"}, follow_redirects=False)
    assert response.status_code == 303
    assert len(ctx.store.all()) == 2


def test_map_chain_asks_run_again_for_merged_work(tmp_path, monkeypatch):
    app, ctx, hall = _app(tmp_path, monkeypatch)
    client = TestClient(app)
    ctx.store.save(_merged_run())
    url = f"/api/projects/x/hall/map/chain?target=HU-04&sha={hall.status_sha}"
    headers = {"X-Baton-CSRF": ctx.csrf_token}
    plan = client.post(url, headers=headers).json()
    assert [(s["title"][:7], s.get("merged")) for s in plan["tasks"]] == [("[HU-03]", PR), ("[HU-04]", None)]
    refused = client.post(url + "&confirm=true", headers=headers, json=plan)
    assert refused.status_code == 409 and PR in refused.json()["detail"]
    assert len(ctx.store.all()) == 1
    assert client.post(url + "&confirm=true&run_again=true", headers=headers, json=plan).status_code == 200
    assert {t.status_task_id for t in ctx.store.all() if t.status == "queued"} == {"HU-03", "HU-04"}


def _failed_run(ctx) -> Task:
    """HU-03's first run, which failed: the owner presses "Continue" on it (GN-97)."""
    run = _merged_run(merged=False, pr_url="", status="failed", summary="Tests failed.")
    ctx.store.save(run)
    return run


def test_continue_on_a_map_task_keeps_its_map_link(tmp_path, monkeypatch):
    app, ctx, hall = _app(tmp_path, monkeypatch)
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {
        "codex": "", "claude-code": "", "opencode": "missing", "gemini": "missing", "local": "missing"})
    client = TestClient(app)
    _failed_run(ctx)
    form = client.get("/tasks/new", params={"followup": "hu03"}).text
    assert 'name="status_project_id" value="x/hall"' in form and 'name="status_task_id" value="HU-03"' in form
    assert 'href="/p/x/hall?tab=map#HU-03"' in form and "map-link-dropped" not in form
    assert 'value="local:codex" checked' in form and 'value="local:claude-code"' in form
    # The owner picks another agent for the follow-up; the link stays.
    response = client.post("/tasks", data={
        "csrf": ctx.csrf_token, "followup": "hu03", "repo": "x/demo", "title": "Follow-up: [HU-03] Map",
        "details": "Fix the tests.", "where": "local:claude-code",
        "status_project_id": "x/hall", "status_task_id": "HU-03"}, follow_redirects=False)
    assert response.status_code == 303
    follow = ctx.store.get(response.headers["location"].split("/")[-1])
    assert (follow.agent, follow.status, follow.repo) == ("claude-code", "queued", "x/demo")
    assert (follow.status_project_id, follow.status_task_id) == ("x/hall", "HU-03")
    # The map sees it running, and "Queue after" HU-04 reuses it instead of starting HU-03 again.
    assert client.get("/api/projects/x/hall/map").json()["running"]["HU-03"]["id"] == follow.id
    url = f"/api/projects/x/hall/map/chain?target=HU-04&sha={hall.status_sha}"
    plan = client.post(url, headers={"X-Baton-CSRF": ctx.csrf_token}).json()
    assert plan["tasks"][0]["existing"] == follow.id and plan["tasks"][1]["title"].startswith("[HU-04]")
    # A second follow-up while this one is queued is refused, like a second map launch.
    again = client.post("/tasks", data={
        "csrf": ctx.csrf_token, "followup": "hu03", "repo": "x/demo", "title": "Again", "where": "local:codex",
        "status_project_id": "x/hall", "status_task_id": "HU-03"}, follow_redirects=False)
    assert again.status_code == 409 and "already queued or running" in again.json()["detail"]
    # When it merges, GN-80 ticks HU-03 in its own project.
    calls = []
    github = type("G", (), {"tick_map_task": lambda self, *a: calls.append(a) or True})()
    follow.status, follow.merged, follow.pr_url = "done", True, PR
    assert tick_in_project(github, follow, lambda text: None) == " Ticked HU-03 in the STATUS.md of x/hall."
    assert calls and calls[0][:3] == ("x/hall", "HU-03", PR)


def test_continue_on_a_finished_map_item_runs_unbound(tmp_path, monkeypatch):
    app, ctx, hall = _app(tmp_path, monkeypatch, HALL.replace("- [ ] [HU-03]", "- [x] [HU-03] 2026-12-01"))
    client = TestClient(app)
    _failed_run(ctx)
    form = client.get("/tasks/new", params={"followup": "hu03"}).text
    assert 'name="status_task_id"' not in form and "back-to-map" not in form
    assert "HU-03 is no longer open on its project&#39;s map" in form
    response = client.post("/tasks", data={
        "csrf": ctx.csrf_token, "followup": "hu03", "repo": "x/demo", "title": "Follow-up: [HU-03] Map",
        "where": "local:codex"}, follow_redirects=False)
    assert response.status_code == 303
    follow = ctx.store.get(response.headers["location"].split("/")[-1])
    assert (follow.status_project_id, follow.status_task_id) == ("", "")
