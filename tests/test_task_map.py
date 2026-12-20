"""Tests for the per-project interactive task map (parser, validator, routes, and STATUS.md integration)."""

from __future__ import annotations

import base64
import json
from copy import deepcopy

import httpx
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from baton import task_map
from baton.config import Settings
from baton.github import Hub, Project
from baton.project_detail import sections
from baton.status import parse as parse_status
from baton.task_store import Task
from baton.web import create_app

LEGACY_STATUS = """---
name: Demo
status: active
priority: high
summary: Sample project.
next: Implement handlers
updated: 2026-11-20
updated_by: human
---

## Done recently
- 2026-11-19: initial setup

## Next
- [x] 2026-11-20 Define endpoints
  - [x] OpenAPI draft
  - [x] Naming review
- [ ] Implement handlers
  Add REST routes with validation.
  Recommended: claude-code, opus, medium
  - [x] GET /tasks
  - [ ] POST /tasks
- [ ] (Marco) Approve release

## Blockers
- Waiting on review

## Decisions
- Keep STATUS.md as single source of truth.

## Log
- 2026-11-20 (human): started.
"""

MAP_STATUS = """---
name: Demo
status: active
priority: high
summary: Sample project.
next: Implement handlers
updated: 2026-11-20
updated_by: human
---

## Done recently
- 2026-11-19: initial setup

## Next

### API (AP)
- [x] [AP-01] 2026-11-20 Define endpoints
  - [x] OpenAPI draft
- [ ] [AP-02] Implement handlers (after: AP-01)
  Add REST routes.
  Recommended: claude-code, opus, medium
  - [x] GET /tasks
  - [ ] POST /tasks

### Release (RL)
- [ ] [RL-01] (Marco) Approve release (after: AP-02)

## Blockers
- None

## Log
- 2026-11-20 (human): enabled map.
"""


def test_parse_legacy_status_preview_and_progress_excludes_subtasks():
    parsed = task_map.parse_status_map(LEGACY_STATUS, owner_tag="Marco")
    assert parsed.enabled is False
    assert [(g.id, g.name) for g in parsed.groups] == [("GN", "General")]
    assert [t.id for t in parsed.tasks] == ["GN-01", "GN-02", "GN-03"]
    assert parsed.tasks[0].done is True and parsed.tasks[0].date == "2026-11-20"
    assert len(parsed.tasks[0].subs) == 2
    assert parsed.tasks[1].recommended == {"agent": "claude-code", "model": "opus", "effort": "medium"}
    assert [(s.text, s.done) for s in parsed.tasks[1].subs] == [("GET /tasks", True), ("POST /tasks", False)]
    assert parsed.tasks[2].owner is True and parsed.tasks[2].title == "Approve release"

    # Top-level progress counts only the 3 top-level tasks (1 done), NOT the 4 indented subtasks.
    st = parse_status(LEGACY_STATUS, owner_tag="Marco")
    assert (st.tasks_done, st.tasks_total, st.progress) == (1, 3, 33)


def test_parse_map_status_and_sections_compatibility():
    parsed = task_map.parse_status_map(MAP_STATUS, owner_tag="Marco")
    assert parsed.enabled is True
    assert [(g.id, g.name) for g in parsed.groups] == [("AP", "API"), ("RL", "Release")]
    assert [(t.id, t.group, t.deps, t.owner, t.done) for t in parsed.tasks] == [
        ("AP-01", "AP", [], False, True),
        ("AP-02", "AP", ["AP-01"], False, False),
        ("RL-01", "RL", ["AP-02"], True, False),
    ]
    assert parsed.problems == []

    # project_detail.sections() must still read all items across ### group headings.
    body = MAP_STATUS.split("---", 2)[-1]
    sec = sections(body, owner_tag="Marco")
    assert [(x.task_id, x.title, x.deps, x.owner_action, x.checked) for x in sec.checklist] == [
        ("AP-01", "2026-11-20 Define endpoints", [], False, True),
        ("AP-02", "Implement handlers", ["AP-01"], False, False),
        ("RL-01", "(Marco) Approve release", ["AP-02"], True, False),
    ]
    assert [x.display_title for x in sec.owner_actions] == ["Approve release"]
    assert [x.title for x in sec.upcoming] == ["Implement handlers"]
    assert sec.log == ["2026-11-20 (human): enabled map."]


def test_round_trip_preserves_other_sections_spanish_heading_and_code_fences():
    src = (
        "---\nname: Prueba\nstatus: active\nnext: Viejo\nupdated: 2026-11-01\n---\n\n"
        "## Hecho recientemente\n- Algo\n\n"
        "```markdown\n## Next\n- [ ] Fake inside code block\n```\n\n"
        "## Siguiente\n"
        "- [ ] Primera tarea\n\n"
        "## Bloqueos\n- Ninguno\n"
    )
    parsed = task_map.parse_status_map(src, owner_tag="Marco")
    assert parsed.enabled is False
    assert [t.title for t in parsed.tasks] == ["Primera tarea"]

    out = task_map.apply_map_to_source(
        src, parsed.groups, parsed.tasks, owner_tag="Marco", today="2026-11-27"
    )
    assert "## Siguiente\n" in out
    assert "```markdown\n## Next\n- [ ] Fake inside code block\n```" in out
    assert "## Bloqueos\n- Ninguno\n" in out
    assert "updated: 2026-11-27" in out
    assert "updated_by: human" in out
    assert "next: Primera tarea" in out

    reparsed = task_map.parse_status_map(out, owner_tag="Marco")
    assert reparsed.enabled is True
    assert [(t.id, t.title) for t in reparsed.tasks] == [("GN-01", "Primera tarea")]


def test_crlf_and_frontmatter_next_picks_first_ready_task():
    crlf_src = MAP_STATUS.replace("\n", "\r\n")
    parsed = task_map.parse_status_map(crlf_src, owner_tag="Marco")
    # Put blocked task first, ready task second: frontmatter `next:` should pick the ready one.
    reordered = [parsed.tasks[0], parsed.tasks[2], parsed.tasks[1]]
    out = task_map.apply_map_to_source(
        crlf_src, parsed.groups, reordered, owner_tag="Marco", today="2026-11-27"
    )
    assert "\r\n" in out
    assert "next: Implement handlers\r\n" in out


def test_validate_map_payload_rejects_cycles_and_invalid_inputs():
    groups = [{"id": "AP", "name": "API"}]
    with pytest.raises(ValueError, match="cycle"):
        task_map.validate_map_payload(groups, [
            {"id": "AP-01", "group": "AP", "title": "A", "deps": ["AP-02"]},
            {"id": "AP-02", "group": "AP", "title": "B", "deps": ["AP-01"]},
        ])
    with pytest.raises(ValueError, match="itself"):
        task_map.validate_map_payload(groups, [
            {"id": "AP-01", "group": "AP", "title": "A", "deps": ["AP-01"]},
        ])
    with pytest.raises(ValueError, match="unknown task"):
        task_map.validate_map_payload(groups, [
            {"id": "AP-01", "group": "AP", "title": "A", "deps": ["AP-99"]},
        ])
    with pytest.raises(ValueError, match="unknown group"):
        task_map.validate_map_payload(groups, [
            {"id": "AP-01", "group": "NOPE", "title": "A", "deps": []},
        ])
    with pytest.raises(ValueError, match="Invalid group prefix"):
        task_map.validate_map_payload([{"id": "1BAD", "name": "Bad"}], [])


def test_hand_edited_cycle_does_not_crash_parse():
    bad = (
        "---\nname: Bad\nstatus: active\nupdated: 2026-11-27\n---\n\n"
        "## Next\n### A (A)\n"
        "- [ ] [A-01] First (after: A-02)\n"
        "- [ ] [A-02] Second (after: A-01)\n"
    )
    parsed = task_map.parse_status_map(bad)
    assert any("cycle" in p.lower() for p in parsed.problems)
    assert task_map._find_cycle(parsed.tasks) == []


def test_match_running_tasks():
    parsed = task_map.parse_status_map(MAP_STATUS, owner_tag="Marco")
    t_queued = Task(
        id="q1", repo="me/demo", title="[AP-02] Implement handlers",
        details="", agent="codex", where="local", created_at=1.0, status="queued",
    )
    t_running = Task(
        id="r1", repo="me/demo", title="[AP-02] Implement handlers",
        details="", agent="codex", where="local", created_at=2.0, status="running",
    )
    t_by_title = Task(
        id="r2", repo="me/demo", title="Approve release",
        details="", agent="codex", where="local", created_at=3.0, status="queued",
    )
    matched = task_map.match_running_tasks(parsed.tasks, [t_queued, t_running, t_by_title])
    assert matched["AP-02"]["id"] == "r1" and matched["AP-02"]["status"] == "running"
    assert matched["RL-01"]["id"] == "r2" and matched["RL-01"]["status"] == "queued"


def test_transitive_edges_detection():
    # A -> B -> C and redundant A -> C; plus diamond A -> D -> E, A -> E (redundant), and unrelated X -> Y.
    tasks = [
        task_map.MapTask(id="AP-01", group="AP", title="A", deps=[]),
        task_map.MapTask(id="AP-02", group="AP", title="B", deps=["AP-01"]),
        task_map.MapTask(id="AP-03", group="AP", title="C", deps=["AP-01", "AP-02"]),
        task_map.MapTask(id="AP-04", group="AP", title="D", deps=["AP-01"]),
        task_map.MapTask(id="AP-05", group="AP", title="E", deps=["AP-01", "AP-03", "AP-04"]),
        task_map.MapTask(id="UI-01", group="UI", title="X", deps=[]),
        task_map.MapTask(id="UI-02", group="UI", title="Y", deps=["UI-01"]),
    ]
    redundant = set(task_map.transitive_edges(tasks))
    assert redundant == {("AP-01", "AP-03"), ("AP-01", "AP-05")}
    # Essential edges are never flagged.
    assert ("AP-01", "AP-02") not in redundant
    assert ("AP-02", "AP-03") not in redundant
    assert ("AP-03", "AP-05") not in redundant
    assert ("AP-04", "AP-05") not in redundant
    assert ("UI-01", "UI-02") not in redundant


def _make_project(source: str, owner_tag: str = "Marco") -> Project:
    return Project(
        id="me/demo",
        repo="me/demo",
        path="STATUS.md",
        branch="main",
        private=False,
        html_url="https://github.com/me/demo",
        pushed_at=None,
        status=parse_status(source, fallback_name="Demo", owner_tag=owner_tag),
    )


def test_merge_preserves_order_insertions_and_group_edits():
    base = task_map.parse_status_map(MAP_STATUS, owner_tag="Marco")
    local, remote = deepcopy(base), deepcopy(base)
    local.tasks[0], local.tasks[1] = local.tasks[1], local.tasks[0]
    local.groups[1].name = "Ship"
    remote.tasks.insert(0, task_map.MapTask("AP-03", "AP", "New first task"))
    remote.tasks[-1].title = "Publish"
    merged = task_map.merge_task_maps(base, local, remote)
    assert [t.id for t in merged.tasks] == ["AP-03", "AP-02", "AP-01", "RL-01"]
    assert merged.groups[1].name == "Ship"
    assert merged.tasks[-1].title == "Publish"


def test_merge_rejects_delete_vs_edit_and_combined_cycle():
    base = task_map.parse_status_map(MAP_STATUS)
    local, remote = deepcopy(base), deepcopy(base)
    local.tasks.pop()
    remote.tasks[-1].title = "New release title"
    with pytest.raises(ValueError, match="RL-01"):
        task_map.merge_task_maps(base, local, remote)

    base.tasks[-1].deps = []
    local, remote = deepcopy(base), deepcopy(base)
    local.tasks[-1].deps = ["AP-01"]
    remote.tasks[0].deps = ["RL-01"]
    with pytest.raises(ValueError, match="cycle"):
        task_map.merge_task_maps(base, local, remote)


@pytest.mark.parametrize("race", ["disjoint", "same_task", "retry_raced"])
def test_save_after_github_conflict(tmp_path, monkeypatch, race):
    initial = _make_project(MAP_STATUS)
    title = "Implement handlers" if race == "same_task" else "Define endpoints"
    remote_source = MAP_STATUS.replace(title, "Agent edit").replace("## Blockers\n- None", "## Blockers\n- Keep this")
    remote = _make_project(remote_source)
    attempts = []
    latest = initial

    async def load(self, force=False):
        nonlocal latest
        if force:
            latest = remote
        return [latest], []

    def github(request):
        body = json.loads(request.content)
        attempts.append(body)
        if len(attempts) == 1 or race == "retry_raced":
            return httpx.Response(409)
        return httpx.Response(200)

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "_client", lambda self: httpx.AsyncClient(
        base_url="https://api.github.com", transport=httpx.MockTransport(github)))
    app = create_app(Settings(data_dir=tmp_path, github_token="tok", owner_tag="Marco", self_update=False))
    client = TestClient(app)
    url = "/api/projects/me/demo/map"
    base = client.get(url).json()
    tasks = deepcopy(base["tasks"])
    tasks[1]["title"] = "Browser edit"
    original_remote_sha = remote.status_sha
    result = client.post(url, headers={"X-Baton-CSRF": app.state.ctx.csrf_token}, json={
        "sha": base["sha"], "base": {"groups": base["groups"], "tasks": base["tasks"]},
        "groups": base["groups"], "tasks": tasks,
    })
    if race == "same_task":
        assert result.status_code == 409
        assert "AP-02" in result.json()["detail"]
        assert len(attempts) == 1
    else:
        assert [a["sha"] for a in attempts] == [initial.status_sha, original_remote_sha]
        if race == "retry_raced":
            assert result.status_code == 409
            assert result.json()["map"]["sha"] == original_remote_sha
        else:
            assert result.status_code == 200
            content = base64.b64decode(attempts[1]["content"]).decode()
            assert "[AP-02] Browser edit" in content and "Agent edit" in content
            assert "## Blockers\n- Keep this" in content
            # Another edit was typed while the first save was in flight. Its
            # base predates the merge even though the client now has its SHA.
            followup = deepcopy(tasks)
            followup[1]["title"] = "Typed while saving"
            again = client.post(url, headers={"X-Baton-CSRF": app.state.ctx.csrf_token}, json={
                "sha": result.json()["sha"], "base": {"groups": base["groups"], "tasks": tasks},
                "groups": base["groups"], "tasks": followup,
            })
            assert again.status_code == 200
            assert [t["title"] for t in again.json()["tasks"][:2]] == ["Agent edit", "Typed while saving"]


def test_map_stream_emits_status_transitions_and_sha(tmp_path, monkeypatch):
    project = _make_project(MAP_STATUS)
    original_sha = project.status_sha

    async def load(self, force=False):
        assert not force
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    app = create_app(Settings(data_dir=tmp_path, self_update=False))
    ctx = app.state.ctx
    ctx.task_sse_poll = 0.02
    task = Task("run", "ME/Demo", "[AP-02] Build it", "", "codex", "local", 1)
    other = Task("elsewhere", "me/other", "[AP-02] Build it", "", "codex", "local", 1)
    ctx.store.save(other)
    changes = iter(["initial", "queued", "unchanged", "running", "done", "sha", "disconnect"])

    async def disconnected(request):
        step = next(changes)
        if step in ("queued", "running", "done"):
            task.status = step
            ctx.store.save(task)
        if step == "sha":
            project.status = parse_status(MAP_STATUS.replace("Define endpoints", "Define API"))
        return step == "disconnect"

    monkeypatch.setattr(Request, "is_disconnected", disconnected)
    client = TestClient(app)
    assert client.get("/api/projects/unknown/map/stream").status_code == 404
    res = client.get("/api/projects/me/demo/map/stream")
    assert res.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(event.removeprefix("event: status\ndata: "))
              for event in res.text.strip().split("\n\n")]
    assert [e["running"].get("AP-02", {}).get("status") for e in events] == [
        None, "queued", "running", None, None,
    ]
    assert [e["sha"] for e in events] == [original_sha] * 4 + [project.status_sha]
    assert project.status_sha != original_sha


@pytest.mark.parametrize("refresh_raises", [False, True], ids=["missing-project", "load-error"])
def test_map_stream_keeps_last_project_during_refresh_failure(tmp_path, monkeypatch, refresh_raises):
    original = _make_project(MAP_STATUS)
    recovered = _make_project(MAP_STATUS.replace("Define endpoints", "Define API"))
    refreshes = iter([original, None, None, recovered, recovered])

    async def load(self, force=False):
        project = next(refreshes)
        if project is None:
            if refresh_raises:
                raise httpx.ReadTimeout("GitHub timed out")
            return [], ["GitHub timed out"]
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    app = create_app(Settings(data_dir=tmp_path, self_update=False))
    ctx = app.state.ctx
    ctx.task_sse_poll = 0.02
    ctx.task_sse_keepalive = 0
    steps = iter(["initial", "queued", "idle", "recovered", "disconnect"])

    async def disconnected(request):
        step = next(steps)
        if step == "queued":
            task = Task("run", "me/demo", "[AP-02] Implement handlers", "", "codex", "local", 1)
            ctx.store.save(task)
        return step == "disconnect"

    monkeypatch.setattr(Request, "is_disconnected", disconnected)
    response = TestClient(app).get("/api/projects/me/demo/map/stream")
    assert response.status_code == 200
    initial, queued, keepalive, refreshed = response.text.strip().split("\n\n")
    assert keepalive == "event: ping\ndata: {}"       # TL-07: a frame the page's watchdog sees
    events = [json.loads(event.removeprefix("event: status\ndata: "))
              for event in (initial, queued, refreshed)]
    assert [e["sha"] for e in events] == [original.status_sha, original.status_sha, recovered.status_sha]
    assert events[0]["running"] == {}
    assert events[1]["running"]["AP-02"]["status"] == "queued"
    assert events[2]["running"] == events[1]["running"]


def test_map_tab_and_enable_and_save_endpoints(tmp_path, monkeypatch):
    historical_title = "Define endpoints " + "and publish their specifications " * 7
    historical_title = historical_title.rstrip()
    current_source = [LEGACY_STATUS.replace("Define endpoints", historical_title)]
    writes: list[dict] = []
    project = _make_project(current_source[0])

    async def fake_load(self, force=False):
        if force:
            project.status = parse_status(current_source[0], fallback_name="Demo", owner_tag="Marco")
        return [project], []

    def fake_github(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT" and request.url.path == "/repos/me/demo/contents/STATUS.md":
            body = json.loads(request.content)
            if body["sha"] != project.status_sha:
                return httpx.Response(409, json={"message": "sha mismatch"})
            writes.append(body)
            current_source[0] = base64.b64decode(body["content"]).decode("utf-8")
            return httpx.Response(200, json={"content": {"sha": "ok"}})
        return httpx.Response(404)

    monkeypatch.setattr(Hub, "load", fake_load)
    monkeypatch.setattr(Hub, "_client", lambda self: httpx.AsyncClient(
        base_url="https://api.github.com", transport=httpx.MockTransport(fake_github)
    ))

    app = create_app(Settings(
        data_dir=tmp_path, github_token="tok", lang="es", owner_tag="Marco", self_update=False
    ))
    csrf = app.state.ctx.csrf_token
    client = TestClient(app)

    # 1. Page renders the Map tab without meta-refresh, with embedded JSON and assets.
    page = client.get("/p/me/demo?tab=map")
    assert page.status_code == 200
    assert 'http-equiv="refresh"' not in page.text
    assert "/static/task-map.css" in page.text
    assert "/static/task-map.js" in page.text
    assert 'id="task-map-data"' in page.text

    # 2. GET API returns preview mode before enable.
    r = client.get("/api/projects/me/demo/map")
    assert r.status_code == 200
    data = r.json()
    assert data["enabled"] is False
    assert data["can_write"] is True
    assert [t["id"] for t in data["tasks"]] == ["GN-01", "GN-02", "GN-03"]
    assert "## Next\n- [x] 2026-11-20 Define endpoints" in data["next_markdown"]
    assert "## Blockers" not in data["next_markdown"]

    # 3. CSRF is strictly enforced.
    assert client.post("/api/projects/me/demo/map/enable", json={"sha": data["sha"]}).status_code == 403

    # 4. Enable map writes one commit converting legacy STATUS.md.
    r_en = client.post(
        "/api/projects/me/demo/map/enable",
        headers={"X-Baton-CSRF": csrf},
        json={"sha": data["sha"]},
    )
    assert r_en.status_code == 200
    en_data = r_en.json()
    assert en_data["enabled"] is True
    assert en_data["sha"] != data["sha"]
    assert "### General (GN)" in current_source[0]
    assert "- [ ] [GN-02] Implement handlers" in current_source[0]
    assert "## Blockers\n- Waiting on review" in current_source[0]

    # 5. Save an edit (link GN-01 -> GN-02 and GN-01/GN-02 -> GN-03) immediately.
    new_groups = en_data["groups"] + [{"id": "RL", "name": "Release"}]
    new_tasks = list(en_data["tasks"])
    new_tasks[1]["deps"] = ["GN-01"]
    new_tasks[2]["group"] = "RL"
    new_tasks[2]["deps"] = ["GN-01", "GN-02"]
    r_save = client.post(
        "/api/projects/me/demo/map",
        headers={"X-Baton-CSRF": csrf},
        json={
            "sha": en_data["sha"],
            "message": "Link GN-01 -> GN-02",
            "groups": new_groups,
            "tasks": new_tasks,
        },
    )
    assert r_save.status_code == 200
    saved = r_save.json()
    assert "(after: GN-01)" in current_source[0]
    assert "### Release (RL)" in current_source[0]
    assert saved["transitive_edges"] == [["GN-01", "GN-03"]]
    assert len(writes) == 2

    # 6. Cycle submission is rejected with 400 and does not write to GitHub.
    bad_tasks = json.loads(json.dumps(saved["tasks"]))
    bad_tasks[0]["deps"] = ["GN-02"]  # GN-01 -> GN-02 -> GN-01 cycle
    r_cyc = client.post(
        "/api/projects/me/demo/map",
        headers={"X-Baton-CSRF": csrf},
        json={"sha": saved["sha"], "groups": saved["groups"], "tasks": bad_tasks},
    )
    assert r_cyc.status_code == 400
    assert len(writes) == 2

    # 7. Stale SHA returns 409 with fresh map payload so the browser can recover cleanly.
    r_409 = client.post(
        "/api/projects/me/demo/map",
        headers={"X-Baton-CSRF": csrf},
        json={"sha": "stale-sha", "groups": saved["groups"], "tasks": saved["tasks"]},
    )
    assert r_409.status_code == 409
    conflict = r_409.json()
    assert conflict["conflict"] is True
    assert conflict["map"]["sha"] == saved["sha"]

    # Markdown Apply uses the same protected save route. Invalid drafts never
    # commit a partially parsed section, even when the read parser could repair it.
    def apply_markdown(markdown):
        return client.post(
            "/api/projects/me/demo/map", headers={"X-Baton-CSRF": csrf},
            json={"sha": saved["sha"], "next_markdown": markdown,
                  "base": {k: saved[k] for k in ("groups", "tasks")}},
        )

    section = saved["next_markdown"]
    for invalid in (
        "\n  ## Next" + section.removeprefix("## Next"),
        "\nDraft preface\n" + section,
        "\n" + section + "\n## Blockers\n- Remove this section",
        section.replace("## Next", "## Log"),
        section + "\nText outside a task",
        section + "\n- [ ] [GN-02] Duplicate ID",
        section.replace(historical_title, historical_title + " again"),
        section + "\n- [ ] [RL-04] Missing dependency (after: XX-99)",
        section + "\n- [ ] [RL-04] Cycle (after: RL-05)\n- [ ] [RL-05] Cycle (after: RL-04)",
    ):
        assert apply_markdown(invalid).status_code == 400
        assert len(writes) == 2
    draft = "\n \t\r\n\r\n" + section.replace("Implement handlers", "Implement routes")
    result = apply_markdown(draft)
    assert result.status_code == 200
    assert "[GN-02] Implement routes" in current_source[0]
    assert historical_title in current_source[0]
    assert "(Marco) Approve release" in current_source[0]
    assert "## Blockers\n- Waiting on review" in current_source[0]
    assert len(writes) == 3


def test_map_api_requires_auth_when_access_key_is_set(tmp_path, monkeypatch):
    project = _make_project(MAP_STATUS)

    async def fake_load(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", fake_load)
    app = create_app(Settings(data_dir=tmp_path, access_key="secret", self_update=False))
    client = TestClient(app)
    assert client.get("/api/projects/me/demo/map").status_code == 401
    assert client.get("/api/projects/me/demo/map/stream").status_code == 401
    assert client.post("/api/projects/me/demo/map", json={}).status_code == 401


def test_complete_item_keeps_id_before_date(tmp_path, monkeypatch):
    project = _make_project(MAP_STATUS)
    written: list[str] = []

    async def fake_load(self, force=False):
        return [project], []

    def fake_github(request: httpx.Request) -> httpx.Response:
        if request.method == "PUT":
            body = json.loads(request.content)
            written.append(base64.b64decode(body["content"]).decode("utf-8"))
            return httpx.Response(200, json={})
        return httpx.Response(404)

    monkeypatch.setattr(Hub, "load", fake_load)
    monkeypatch.setattr(Hub, "_client", lambda self: httpx.AsyncClient(
        base_url="https://api.github.com", transport=httpx.MockTransport(fake_github)
    ))
    app = create_app(Settings(data_dir=tmp_path, github_token="tok", owner_tag="Marco", self_update=False))
    csrf = app.state.ctx.csrf_token
    client = TestClient(app)
    item = project.status.sections.upcoming[0]
    res = client.post(
        "/p/me/demo/check",
        data={"csrf": csrf, "line": item.line, "sha": project.status_sha},
        follow_redirects=False,
    )
    assert res.status_code == 303
    assert written
    # Canonical `- [x] [AP-02] YYYY-MM-DD Implement handlers (after: AP-01)`
    assert "- [x] [AP-02] " in written[0]
    reparsed = task_map.parse_status_map(written[0], owner_tag="Marco")
    ap02 = next(t for t in reparsed.tasks if t.id == "AP-02")
    assert ap02.done is True and ap02.date is not None


@pytest.mark.parametrize("failure", ["failed", "cancelled"])
def test_chain_confirmation_checkpoint_and_descendant_cancellation(tmp_path, monkeypatch, failure):
    source = MAP_STATUS.replace("[x] [AP-01] 2026-11-20", "[ ] [AP-01]").replace(
        "### Release (RL)", "- [ ] [AP-03] Package (after: AP-02)\n\n### Release (RL)"
    ).replace("(after: AP-02)\n\n## Blockers", "(after: AP-03)\n- [ ] [RL-02] Ship (after: RL-01)\n\n## Blockers")
    project = _make_project(source)
    async def load(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    app = create_app(Settings(data_dir=tmp_path, owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {"codex": "", "claude-code": ""})
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {"opus": {"efforts": ["medium"]}})
    ctx.runner.set_overheated(True)
    monkeypatch.setattr(Hub, "map_source", lambda self, pid: source)
    client = TestClient(app)
    url = f"/api/projects/me/demo/map/chain?target=RL-02&sha={project.status_sha}"
    headers = {"X-Baton-CSRF": ctx.csrf_token}
    assert client.post(url).status_code == 403
    plan = client.post(url, headers=headers).json()
    assert [t["title"][:7] for t in plan["tasks"]] == ["[AP-01]", "[AP-02]", "[AP-03]"]
    assert plan["checkpoint"].startswith("RL-01")
    assert ctx.store.all() == []
    assert client.post(url + "&confirm=true", headers=headers, json={}).status_code == 409
    monkeypatch.setattr(Hub, "map_source", lambda self, pid: source + "\n")
    assert client.post(url + "&confirm=true", headers=headers, json=plan).status_code == 409
    assert not ctx.store.all()
    monkeypatch.setattr(Hub, "map_source", lambda self, pid: source)
    first_url = url.replace("target=RL-02", "target=AP-01")
    first_plan = client.post(first_url, headers=headers).json()
    assert client.post(first_url + "&confirm=true", headers=headers, json=first_plan).status_code == 200
    assert client.post(url + "&confirm=true", headers=headers, json=plan).status_code == 409
    plan = client.post(url, headers=headers).json()
    assert plan["tasks"][0]["existing"] == ctx.store.all()[0].id
    assert client.post(url + "&confirm=true", headers=headers, json=plan).status_code == 200
    assert client.post(url + "&confirm=true", headers=headers, json=plan).status_code == 409
    runs = {t.status_task_id: t for t in ctx.store.all()}
    assert set(runs) == {"AP-01", "AP-02", "AP-03"}
    assert all(t.status_project_id == project.id and t.status == "queued" for t in runs.values())
    root = runs["AP-01"]
    if failure == "failed":
        root.status = failure
        ctx.store.save(root)
        ctx.runner.dispatch()
    else:
        assert ctx.runner.cancel(root.id)
    for item in ("AP-02", "AP-03"):
        run = ctx.store.get(runs[item].id)
        assert run.status == "cancelled" and run.started_at is None
        assert root.status_task_id in run.message and failure in run.message


def test_map_form_binding_and_completion_banner(tmp_path, monkeypatch):
    project = _make_project(MAP_STATUS)

    async def load(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "map_source", lambda self, pid: MAP_STATUS)
    app = create_app(Settings(data_dir=tmp_path, owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    ctx.runner.set_overheated(True)
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {
        "codex": "", "opencode": "missing", "claude-code": "missing", "gemini": "missing", "local": "missing",
    })
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {})
    client = TestClient(app)
    binding = {"status_project_id": project.id, "status_task_id": "AP-02"}
    page = client.get("/tasks/new", params=binding).text
    assert 'name="status_task_id" value="AP-02"' in page
    assert 'name="status_project_id" value="me/demo"' in page
    assert 'value="cloud"' not in page
    form = {**binding, "repo": project.repo, "title": "Renamed run", "csrf": ctx.csrf_token, "where": "local:codex"}
    for overrides in [{"status_task_id": "RL-01"}, {"where": "cloud"}, {"status_task_id": "AP-01"}]:
        assert client.post("/tasks", data=form | overrides).status_code in (400, 409)
    assert not ctx.store.all()
    response = client.post("/tasks", data=form, follow_redirects=False)
    assert response.status_code == 303
    run, = ctx.store.all()
    assert run.status_task_id == "AP-02" and run.status_project_id == project.id
    assert client.get("/api/projects/me/demo/map").json()["running"]["AP-02"]["id"] == run.id
    run.status, run.pr_url = "done", "https://github.com/me/demo/pull/1"
    ctx.store.save(run)
    monkeypatch.setattr(Hub, "pr_merged", lambda self, repo, number: False)
    assert client.get("/api/projects/me/demo/map").json()["merged_items"] == []
    monkeypatch.setattr(Hub, "pr_merged", lambda self, repo, number: True)
    assert client.get("/api/projects/me/demo/map").json()["merged_items"] == ["AP-02"]
    assert ctx.store.get(run.id).merged
    assert 'action="/p/me/demo/check"' in client.get(response.headers["location"]).text
    assert client.get("/api/projects/me/demo/map").json()["merged_items"] == ["AP-02"]


def test_checked_intermediate_cannot_hide_an_owner_checkpoint():
    source = MAP_STATUS.replace("## Blockers", "- [x] [RL-02] Package (after: RL-01)\n"
                                "- [ ] [RL-03] Ship (after: RL-02)\n\n## Blockers")
    items = task_map.execution_items(source, "(Marco)")
    order = task_map.execution_order(items, "RL-03")
    assert [item.id for item in order if not item.done] == ["AP-02", "RL-01", "RL-03"]
    assert next(item.id for item in order if item.owner and not item.done) == "RL-01"


def test_queue_after_needs_every_unchecked_prerequisite_queued_or_running():
    def tasks(*specs):
        return [task_map.MapTask(tid, "GN", tid, done=done, owner=owner, deps=list(deps))
                for tid, done, owner, deps in specs]

    simple = tasks(("A", False, False, []), ("B", False, False, ["A"]), ("C", False, False, ["B"]))
    assert task_map.queue_after(simple, set()) == {}
    assert task_map.queue_after(simple, {"A"}) == {"B": ["A"]}
    assert task_map.queue_after(simple, {"A", "B"}) == {"C": ["B"]}
    # Only unchecked prerequisites are named; a done one needs no run.
    mixed = tasks(("A", False, False, []), ("D", True, False, []), ("B", False, False, ["D", "A"]))
    assert task_map.queue_after(mixed, {"A"}) == {"B": ["A"]}
    # One prerequisite with no run: the chain would start it, so no offer.
    split = tasks(("A", False, False, []), ("X", False, False, []), ("B", False, False, ["A", "X"]))
    assert task_map.queue_after(split, {"A"}) == {}
    # An unchecked owner action above a checked step still blocks, as in the chain preview.
    hidden = tasks(("W", False, True, []), ("Y", True, False, ["W"]), ("V", False, False, []),
                   ("Z", False, False, ["Y", "V"]))
    assert task_map.queue_after(hidden, {"V"}) == {}
    # Owner actions and done tasks are never offered.
    owner = tasks(("A", False, False, []), ("O", False, True, ["A"]), ("F", True, False, ["A"]))
    assert task_map.queue_after(owner, {"A"}) == {}


CHAIN4_STATUS = MAP_STATUS.replace("## Blockers", """### Chain (CH)
- [ ] [CH-01] Start
- [ ] [CH-02] Second (after: CH-01)
- [ ] [CH-03] Third (after: CH-02)
- [ ] [CH-04] Fourth (after: CH-03)
- [ ] [CH-05] Side (after: CH-01, CH-06)
- [ ] [CH-06] Not started yet

## Blockers""")


def test_queue_after_down_a_chain_of_four(tmp_path, monkeypatch):
    """GN-79: a blocked task whose prerequisites run waits behind them, one link at a time."""
    project = _make_project(CHAIN4_STATUS, owner_tag="(Marco)")

    async def load(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "map_source", lambda self, pid: CHAIN4_STATUS)
    app = create_app(Settings(data_dir=tmp_path, owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {"codex": "", "claude-code": ""})
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {})
    ctx.runner.set_overheated(True)  # nothing starts: the test only reads the queue
    client = TestClient(app)
    headers = {"X-Baton-CSRF": ctx.csrf_token}

    def map_state():
        return client.get("/api/projects/me/demo/map").json()

    def chain(target, confirm=False, plan=None):
        url = f"/api/projects/me/demo/map/chain?target={target}&sha={project.status_sha}"
        if confirm:
            return client.post(url + "&confirm=true", headers=headers, json=plan)
        return client.post(url, headers=headers)

    assert map_state()["queue_after"] == {}
    # A run with the ID only in its title is not bound to this map: /map/chain would not reuse it.
    stray = Task(id="stray", repo=project.repo, title="[CH-06] Not started yet", details="",
                 agent="codex", where="local", status="running", created_at=1.0, started_at=1.0)
    first = Task(id="ch01-run", repo=project.repo, title="[CH-01] Start", details="", agent="codex",
                 where="local", status="running", created_at=2.0, started_at=2.0,
                 status_project_id=project.id, status_task_id="CH-01")
    ctx.store.save_many([stray, first])
    state = map_state()
    assert set(state["running"]) >= {"CH-01", "CH-06"}
    assert state["queue_after"] == {"CH-02": ["CH-01"]}

    runs = {"CH-01": first.id}
    for previous, target in (("CH-01", "CH-02"), ("CH-02", "CH-03"), ("CH-03", "CH-04")):
        plan = chain(target).json()
        assert [(step["title"][:7], step.get("existing")) for step in plan["tasks"]] == [
            *[(f"[{tid}]", runs[tid]) for tid in runs], (f"[{target}]", None)]
        assert plan["checkpoint"] is None
        assert chain(target, confirm=True, plan=plan).status_code == 200
        run = next(t for t in ctx.store.all() if t.status_task_id == target)
        assert run.status == "queued" and run.status_project_id == project.id
        # It waits for every run before it, so it starts only after they finish and merge.
        assert run.predecessor_runs == list(runs.values())
        runs[target] = run.id
        state = map_state()
        assert state["running"][target]["status"] == "queued"
        assert previous not in state["queue_after"] and target not in state["queue_after"]
        nxt = f"CH-0{int(target[-1]) + 1}"
        assert state["queue_after"] == ({nxt: [target]} if nxt != "CH-05" else {})
    # CH-05 waits for CH-06 too, which only has an unbound run: still blocked, no offer.
    assert "CH-05" not in map_state()["queue_after"]
    # The queued runs wait for their predecessors instead of starting.
    ctx.runner.set_overheated(False)
    ctx.runner.dispatch()
    for tid in ("CH-02", "CH-03", "CH-04"):
        assert ctx.store.get(runs[tid]).status == "queued"


def test_map_stream_sends_queue_after(tmp_path, monkeypatch):
    project = _make_project(CHAIN4_STATUS, owner_tag="(Marco)")

    async def load(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", load)
    app = create_app(Settings(data_dir=tmp_path, owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    ctx.task_sse_poll = 0.02
    ctx.store.save(Task("ch01-run", project.repo, "[CH-01] Start", "", "codex", "local", 1, status="running",
                        status_project_id=project.id, status_task_id="CH-01"))
    steps = iter([False, True])

    async def disconnected(request):
        return next(steps)

    monkeypatch.setattr(Request, "is_disconnected", disconnected)
    text = TestClient(app).get("/api/projects/me/demo/map/stream").text.strip()
    event = json.loads(text.removeprefix("event: status\ndata: "))
    assert event["queue_after"] == {"CH-02": ["CH-01"]}
