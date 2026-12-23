"""Coverage for the history snapshot, attention overflow and workspace navigation."""
import os
import time

import pytest

from baton import ranking_view, task_filter
from baton.task_store import Task, TaskStore

from test_chat_browser import chromium as chromium
from test_queue import _web
from test_queue_edits_browser import _serve


def test_history_matches_python_reference(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([
        Task(str(i), f"x/{i % 3}", "Straße" if i % 2 else "A%_", "", "codex",
             "cloud" if i % 4 == 0 else "local", float(i),
             status=["queued", "running", "done", "cancelled", "sent", "failed", "no-changes"][i % 7],
             summary="x" * 2000 + "outside", pr_url="pr" if i % 3 else "", merged=i % 5 == 0)
        for i in range(75)])
    tasks = store.all()
    history = [t for t in tasks if t.status not in ("queued", "running")]
    for q, repo, agent, pr, status in [
        ("", "", "", False, "all"), ("STRASSE", "x/1", "", True, "failed"),
        ("A%_", "", "cloud", False, "all"), ("outside", "", "", False, "all"),
        ("x/1 strasse", "", "codex", False, "done"), ("", "", "", True, "cancelled"),
    ]:
        predicates = task_filter.predicates(query=q, repo=repo, agent=agent, pr=pr, status=status)
        for n in (1, 2, 100):
            active, page, facets, *_ = store.history_page(
                query=q, repo=repo, agent=agent, pr=pr, status=status, page_number=n)
            assert active == [t for t in tasks if t not in history]
            assert page == ranking_view.paginate(task_filter.apply(history, predicates), n, ranking_view.PER_PAGE_TASKS)
            assert facets == task_filter.facets(history, predicates)


def test_the_history_goes_by_when_a_task_ended(tmp_path):
    """HX-125: a row shows how long ago it ended; in the order they were made, the ages went up and down."""
    store = TaskStore(tmp_path)
    store.save_many([
        Task("long", "x/a", "Made first, ended last", "", "codex", "local", 10.0, status="done", finished_at=90.0),
        Task("short", "x/a", "Made last, ended first", "", "codex", "local", 50.0, status="done", finished_at=60.0),
        Task("sent", "x/a", "Never says when it ended", "", "claude", "cloud", 70.0, status="sent")])
    page = store.history_page(query="", repo="", agent="", pr=False, status="all", page_number=1)[1]
    assert [t.id for t in page["items"]] == ["long", "sent", "short"]


def test_overview_keeps_recent_failure_and_newer_delivery(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([Task(str(i), "x/Demo" if i % 2 else "x/demo", "Task", "", "codex", "local",
                          float(i), status=status) for i, status in enumerate(
                              ["done", "failed", "no-changes", "sent", "queued", "running"])])
    assert [t.id for t in store.project_overview()] == ["5", "4", "2", "1"]


def workspace(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    client.app.state.ctx.store.save_many([
        Task(f"test{i}", f"x/repo{i}", f"Build {i}", "private details", "codex", "local",
             float(i), status="failed", status_task_id=f"GN-{100 + i}") for i in range(12)])
    return client


def test_jump_and_attention(tmp_path, monkeypatch):
    client = workspace(tmp_path, monkeypatch)
    home = client.get("/").text
    assert 'data-snooze-count>12<' in home
    assert home.count('class="attn-row"') == 12
    response = client.get("/api/workspace-search?q=GN-109")
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["tasks"] == [{"id": "test9", "title": "Build 9", "repo": "x/repo9", "agent": "codex"}]
    assert client.get("/api/workspace-search?q=demo").json()["projects"][0]["id"] == "x/demo"
    assert not client.get("/api/workspace-search?q=private").json()["tasks"]
    assert client.get("/api/workspace-search?q=" + "a" * 101).status_code == 422


@pytest.mark.parametrize("path,region", [("/", "projects-live"), ("/tasks", "tasks-live")])
def test_refresh_returns_just_the_region_and_revalidates(tmp_path, monkeypatch, path, region):
    client = workspace(tmp_path, monkeypatch)
    full = client.get(path)
    headers = {"X-Huo-Live": "1"}
    partial = client.get(path, headers=headers)
    assert partial.status_code == 200 and f'id="{region}"' in partial.text
    assert "<html" in full.text and "<html" not in partial.text and "<script" not in partial.text
    assert len(partial.content) < len(full.content)
    headers["If-None-Match"] = partial.headers["etag"]
    unchanged = client.get(path, headers=headers)
    assert unchanged.status_code == 304 and not unchanged.content
    now = time.time
    monkeypatch.setattr(time, "time", lambda: now() + 5)          # older by some seconds is not another page
    assert client.get(path, headers=headers).status_code == 304
    client.app.state.ctx.store.save(Task("changed", "x/change", "Fresh task", "", "codex", "local",
                                         100.0, status="failed"))
    updated = client.get(path, headers=headers)
    assert updated.status_code == 200 and "Fresh task" in updated.text
    assert updated.headers["etag"] != partial.headers["etag"]


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
@pytest.mark.parametrize("width", [360, 1280])
def test_jump_browser(tmp_path, monkeypatch, chromium, width):
    app = workspace(tmp_path, monkeypatch).app
    server, worker, sock = _serve(app)
    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 780})
    try:
        page = context.new_page()
        page.set_default_timeout(4000)
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/")
        rows = page.locator(".attn-row:visible")
        expect(rows).to_have_count(8)
        page.locator("[data-attention-expand]").click()
        expect(rows).to_have_count(12)
        page.evaluate("window.BatonLive.refresh()")
        expect(rows).to_have_count(12)
        page.locator("[data-attention-expand]").click()
        expect(rows).to_have_count(8)
        if width == 360:
            page.locator("[data-jump]:visible").click()
        else:
            page.keyboard.press("Control+k")
        field = page.locator("#workspace-jump input")
        expect(field).to_be_focused()
        field.fill("GN-109")
        expect(page.locator("#jump-list a").first).to_contain_text("Build 9")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.keyboard.press("ArrowDown")
        expect(field).to_have_attribute("aria-activedescendant", "jump-1")
        page.keyboard.press("Escape")
        expect(field).to_be_hidden()
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()
