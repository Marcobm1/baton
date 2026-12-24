"""GN-210: owner actions in GET /api/projects, and GET /api/needs for read-only tokens."""

from __future__ import annotations

from fastapi.testclient import TestClient

from baton import github
from baton import status as status_mod
from baton.api_tokens import READ_ONLY_PATHS
from baton.task_store import Task

from test_gn205_api_tokens import _app, _bearer

SECRET = "DETAIL-never-shown"

STATUS_MD = f"""---
name: Demo
status: active
next: Agent task
---

## Next
- [ ] [DM-01] Agent task
  {SECRET}
- [ ] [DM-02] (Marco) Merge the release PR (after: DM-01)
  {SECRET}
- [x] [DM-03] (Marco) Already done
- [ ] (Marco) Sign the form
"""


def _project() -> github.Project:
    # The owner tag is passed explicitly: the test never reads BATON_OWNER_TAG.
    status = status_mod.parse(STATUS_MD, "Demo", owner_tag="(Marco)")
    return github.Project(id="marcobm1-demo", repo="Marcobm1/demo", path="STATUS.md", branch="main",
                          private=False, html_url="https://github.com/Marcobm1/demo", pushed_at=None,
                          status=status)


def test_owner_actions_are_unchecked_owner_titles_only():
    data = _project().to_dict()
    assert data["owner_actions"] == ["Merge the release PR", "Sign the form"]
    assert SECRET not in str(data["owner_actions"])


def test_owner_actions_empty_without_owner_tasks():
    status = status_mod.parse("---\nname: X\n---\n\n## Next\n- [ ] Agent work\n", "X", owner_tag="(Marco)")
    assert status.to_dict()["owner_actions"] == []


def test_token_reads_owner_actions_in_api_projects(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)

    async def one_project(self, force=False):
        return [_project()], []

    monkeypatch.setattr(github.Hub, "load", one_project)
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    r = TestClient(app).get("/api/projects", headers=_bearer(raw))
    assert r.status_code == 200
    assert r.json()["projects"][0]["owner_actions"] == ["Merge the release PR", "Sign the form"]


def _task(task_id: str, status: str, created: float, **kw) -> Task:
    return Task(id=task_id, repo="Marcobm1/demo", title=f"Title {task_id}", details=SECRET,
                agent="claude-code", where="local", created_at=created, status=status,
                worktree="C:/secret/worktree", **kw)


def test_api_needs_is_a_read_only_path():
    assert "/api/needs" in READ_ONLY_PATHS


def test_token_reads_needs_with_three_fields_per_item(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    store = app.state.ctx.store
    store.save(_task("pr-open", "done", 100.0, finished_at=200.0, pr_url="https://github.com/Marcobm1/demo/pull/1"))
    store.save(_task("checkpoint", "queued", 150.0, message="Waiting at an owner checkpoint: look"))
    store.save(_task("merged", "done", 50.0, finished_at=60.0, pr_url="https://github.com/Marcobm1/demo/pull/2",
                     merged=True))
    store.save(_task("running", "running", 300.0))
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    client = TestClient(app)

    r = client.get("/api/needs", headers=_bearer(raw))
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    data = r.json()
    assert set(data) == {"keys", "items", "inbox"} and isinstance(data["inbox"], int)      # HX-127: how many, never what
    assert sorted(data["keys"]) == ["checkpoint:checkpoint", "pr-open:pr"]
    for item in data["items"]:
        assert set(item) == {"key", "href", "title"}
        assert item["href"] == f"/tasks/{item['key'].split(':')[0]}"
    assert SECRET not in r.text and "C:/secret" not in r.text


def test_needs_refuses_other_methods_and_no_token(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    client = TestClient(app)
    assert client.get("/api/needs").status_code == 401                       # no token
    for method in ("HEAD", "POST", "PUT", "PATCH", "DELETE"):
        assert client.request(method, "/api/needs", headers=_bearer(raw)).status_code == 401, method
    assert client.get("/api/needs/", headers=_bearer(raw)).status_code == 401
