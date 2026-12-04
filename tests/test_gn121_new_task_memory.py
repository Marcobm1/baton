"""GN-121: New task starts from the last repository and priority, and can reuse a recent task."""
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from baton import github, runner as runner_mod, task_defaults, web
from baton.config import Settings
from baton.github import Project
from baton.runner import Task
from baton.status import parse

AVAILABLE = {"claude-code": "", "codex": "", "opencode": "", "local": "no model"}
PRIORITIES = ("high", "normal", "low")


def fake(repo="u/a", title="T", at=1.0, priority="normal", where="local", details="", agent="codex",
         model="", effort=""):
    return SimpleNamespace(id=f"{title}-{at}", repo=repo, title=title, created_at=at, priority=priority,
                           where=where, details=details, agent=agent, model=model, effort=effort)


# --- the pure helpers ----------------------------------------------------------

def test_last_repo_is_the_newest_task_still_on_the_list():
    tasks = [fake("u/a", at=1), fake("u/b", at=5), fake("u/gone", at=9)]
    assert task_defaults.last_repo(tasks, {"u/a", "u/b"}) == "u/b"      # u/gone left the list
    assert task_defaults.last_repo(tasks, {"u/gone"}) == "u/gone"
    assert task_defaults.last_repo(tasks, set()) == ""
    assert task_defaults.last_repo([], {"u/a"}) == ""


def test_last_priority_is_the_newest_tasks_or_normal():
    assert task_defaults.last_priority([], PRIORITIES) == "normal"
    tasks = [fake(at=1, priority="low"), fake(at=7, priority="high")]
    assert task_defaults.last_priority(tasks, PRIORITIES) == "high"
    assert task_defaults.last_priority([fake(priority="urgent")], PRIORITIES) == "normal"


def test_recent_tasks_are_this_repos_newest_distinct_local_ones():
    tasks = [fake("u/a", "Old", 1), fake("u/a", "Same", 2), fake("u/a", "same", 6),
             fake("u/b", "Other repo", 7), fake("u/a", "Cloud", 8, where="cloud"),
             fake("u/a", "Huge", 9, details="x" * 5001), fake("u/a", " ", 10)]
    got = task_defaults.recent_for_repo(tasks, "u/a")
    assert [t["title"] for t in got] == ["same", "Old"]                 # one per title, newest wins
    assert set(got[0]) == {"id", "title", "details", "agent", "model", "effort"}
    many = [fake("u/a", f"t{i}", i) for i in range(20)]
    assert [t["title"] for t in task_defaults.recent_for_repo(many, "u/a")] == ["t19", "t18", "t17", "t16", "t15"]


# --- the form and the endpoint -------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    projects = [Project(r, r, "STATUS.md", "main", False, "", None, parse("")) for r in ("u/a", "u/b")]

    async def load(self, force=False):
        return projects, []

    monkeypatch.setattr(github.Hub, "load", load)
    monkeypatch.setattr(web.Runner, "agents_available", lambda self: AVAILABLE)
    monkeypatch.setattr(web, "catalog", lambda agent: {})
    monkeypatch.setattr(web, "opencode_models", lambda: [])
    app = TestClient(web.create_app(Settings(data_dir=tmp_path, lang="en", self_update=False)))
    app.store = runner_mod.TaskStore(tmp_path)
    return app


def add(client, id, repo, title, at, **fields):
    client.store.save(Task(id=id, repo=repo, title=title, details=fields.pop("details", ""),
                           agent=fields.pop("agent", "codex"), where=fields.pop("where", "local"),
                           created_at=at, **fields))


def selected(page, name):
    return re.search(rf'<select name="{name}".*?</select>', page, re.S)[0]


def test_the_form_starts_from_the_last_repository_and_priority(client):
    first = client.get("/tasks/new").text
    assert 'value="u/a" selected' not in first and 'value="low" selected' not in first
    assert 'value="normal" selected' in first                            # nothing to remember yet

    add(client, "t1", "u/b", "Fix login", 10.0, priority="low")
    page = client.get("/tasks/new").text
    assert 'value="u/b" selected' in page and 'value="low" selected' in page
    assert 'value="normal" selected' not in page

    # An address that names a repository wins over the memory, and the priority still follows.
    named = client.get("/tasks/new?repo=u/a").text
    assert 'value="u/a" selected' in named and 'value="u/b" selected' not in named
    assert 'value="low" selected' in named


def test_a_repository_that_left_the_list_is_not_selected(client):
    add(client, "t1", "u/removed", "Old", 10.0)
    page = client.get("/tasks/new").text
    assert "selected" not in selected(page, "repo")


def test_a_follow_up_keeps_its_own_repository_and_has_no_reuse_list(client):
    add(client, "t1", "u/a", "Done one", 1.0, status="done", finished_at=2.0)
    add(client, "t2", "u/b", "Later", 5.0)
    page = client.get("/tasks/new?followup=t1").text
    assert 'value="u/a" selected' in page and 'id="recent-tasks"' not in page
    assert 'id="recent-tasks"' in client.get("/tasks/new").text


def test_the_recent_tasks_endpoint(client):
    add(client, "t1", "u/a", "Export CSV", 1.0, details="Write it.", model="gpt-a", effort="high")
    add(client, "t2", "u/a", "Fix login", 2.0, agent="claude-code")
    add(client, "t3", "u/b", "Elsewhere", 3.0)
    r = client.get("/api/recent-tasks?repo=u/a")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    tasks = r.json()["tasks"]
    assert [t["title"] for t in tasks] == ["Fix login", "Export CSV"]
    assert tasks[1] == {"id": "t1", "title": "Export CSV", "details": "Write it.", "agent": "codex",
                        "model": "gpt-a", "effort": "high"}
    assert client.get("/api/recent-tasks").json() == {"tasks": []}
    assert client.get("/api/recent-tasks?repo=u/none").json() == {"tasks": []}


def test_the_endpoint_needs_a_session(tmp_path):
    guarded = TestClient(web.create_app(Settings(data_dir=tmp_path, access_key="k", self_update=False)),
                         follow_redirects=False)
    assert guarded.get("/api/recent-tasks?repo=u/a").status_code in (303, 401)


def test_texts_exist_in_both_languages():
    from baton.i18n import STRINGS
    for lang in STRINGS.values():
        for key in ("reuse_recent", "reuse_error", "reuse_filled"):
            assert lang[key]
