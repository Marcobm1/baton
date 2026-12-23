"""HX-08: tasks that look like the same one, on the map and while he writes a new one."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from baton import similar
from baton.config import Settings
from baton.github import Hub
from baton.task_store import Task
from baton.web import create_app
from browser_proxy import serve_from
from test_task_map import _make_project

STATUS = """---
name: Demo
status: active
priority: high
summary: Sample project.
next: Search
updated: 2026-12-20
updated_by: x
---

## Next
### Reader (RD)
- [ ] [RD-01] Search inside the text of an article
- [x] [RD-02] 2026-12-01 Search in the text of articles
- [ ] [RD-03] Dark theme for the reader
- [ ] [RD-04] Live check: export the notes
- [ ] [RD-05] Live check: open a page offline
### Sync (SY)
- [ ] [SY-01] Queue the changes made offline
- [ ] [SY-02] Queue changes made while offline (after: SY-01)
"""
ARCHIVE = "- [x] [RD-90] 2026-11-02 Reading position of each article ([docs](docs/x.md))\n- [x] 2026-11-03 First version\n"


def _tasks(*rows):
    return [SimpleNamespace(id=i, title=title, done=done, deps=list(deps)) for i, title, done, deps in rows]


def test_titles_match_by_meaning_words_in_both_languages():
    assert similar.words("Las conversaciones más LARGAS") == {"conver", "larga"} and similar.words("textos") == similar.words("texto")
    assert similar.words("Fix the search of articles") == {"fix", "search", "articl"}
    rows = _tasks(("A", "Buscar dentro del texto", False, ()), ("B", "Búsqueda dentro de textos", False, ()),
                  ("C", "Buscar dentro del texto del artículo", True, ()), ("D", "Tema oscuro", False, ()))
    assert ("A", "C") in similar.pairs(rows)
    assert all("D" not in pair for pair in similar.pairs(rows))


def test_steps_of_one_thing_and_finished_pairs_are_not_copies():
    same = "Queue the changes made offline"
    assert similar.pairs(_tasks(("A", same, False, ()), ("B", same, False, ("A",)))) == []       # B waits for A
    assert similar.pairs(_tasks(("A", same, True, ()), ("B", same, True, ()))) == []             # nothing left to do
    assert similar.pairs(_tasks(("A", same, False, ()), ("B", same, True, ()))) == [("A", "B")]
    assert similar.pairs(_tasks(("A", same, False, ()), ("B", same, True, ())), {("A", "B")}) == []
    # Words that half the project shares are not what makes two tasks the same.
    live = _tasks(*[(f"L{n}", f"Live check: {what}", False, ()) for n, what in enumerate(
        ("export the notes", "open a page offline", "sign in again", "a long upload", "print a page", "the phone layout"))])
    assert similar.pairs(live) == []


def test_finished_tasks_are_read_from_the_archive():
    assert similar.finished(ARCHIVE) == [similar.Known("RD-90", "Reading position of each article", True), similar.Known("", "First version", True)]
    known = similar.finished(ARCHIVE)
    assert similar.like("Keep the reading position of each article", known) == [known[0]]
    assert similar.like("Reading", known) == [] and similar.like("", known) == []


@pytest.fixture
def served(tmp_path, monkeypatch):
    project = _make_project(STATUS)
    project.status.archive = ARCHIVE

    async def projects(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", projects)
    app = create_app(Settings(data_dir=tmp_path, lang="en", owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: dict.fromkeys(("claude-code", "codex", "gemini", "opencode"), ""))
    monkeypatch.setattr(ctx, "opencode_models_fn", lambda: ["local/a"])
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {"opus": {"efforts": ["medium"]}})
    return TestClient(app), ctx, project


def test_the_map_suggests_a_pair_until_he_says_it_is_not_one(served):
    client, ctx, project = served
    path = f"/api/projects/{project.id}/map"
    assert client.get(path).json()["similar"] == [["RD-01", "RD-02"]]
    head = {"X-Baton-CSRF": ctx.csrf_token}
    assert client.post(path + "/apart", json={"a": "RD-01", "b": "RD-02"}).status_code == 403
    for bad in ({"a": "RD-01", "b": "RD-01"}, {"a": "RD-01", "b": "XX-99"}, {}, []):
        assert client.post(path + "/apart", json=bad, headers=head).status_code == 400
    assert client.post("/api/projects/me/nope/map/apart", json={"a": "RD-01", "b": "RD-02"}, headers=head).status_code == 404
    assert client.post(path + "/apart", json={"a": "RD-02", "b": "RD-01"}, headers=head).status_code == 200
    assert client.get(path).json()["similar"] == []


def test_a_new_task_says_what_is_there_already(served):
    client, ctx, project = served
    ctx.store.save(Task("t-1", project.repo, "Print an article on paper", "", "codex", "local", 1.0, status="queued"))
    ctx.store.save(Task("t-2", project.repo, "Print an article on paper", "", "codex", "local", 1.0, status="failed"))

    def ask(title, **more):
        return [(one["id"], one["done"], one["url"]) for one in client.get(
            "/api/similar-tasks", params={"repo": project.repo, "title": title, **more}).json()["tasks"]]
    assert ("RD-01", False, f"/p/{project.id}?tab=map#RD-01") in ask("Search inside an article text")
    assert "RD-01" not in {row[0] for row in ask("Search inside an article text", skip="RD-01")}
    assert ask("Reading position of each article") == [("RD-90", True, f"/p/{project.id}?tab=done")]
    assert ask("Print the article on paper") == [("", False, "/tasks/t-1")]          # the failed one is not on its way
    assert ask("Something else entirely") == [] and ask("") == []
    assert client.get("/api/similar-tasks", params={"repo": "me/other", "title": "Search inside an article text"}).json() == {"tasks": []}


def test_on_the_page(served, tmp_path):
    pw = pytest.importorskip("playwright.sync_api")
    client, _ctx, project = served
    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        for width in (1280, 390):
            page = browser.new_page(viewport={"width": width, "height": 800})
            page.add_init_script("window.EventSource = undefined")
            page.route("http://testserver/**", serve_from(client))
            page.goto(f"http://testserver/p/{project.id}?tab=map")
            chip = page.locator("#tm-similar")
            pw.expect(chip).to_have_text("1 pair looks alike")
            chip.click()
            pw.expect(page.locator("#tm-p-title")).to_have_value("Search inside the text of an article")
            page.locator('[data-similar-go="RD-02"]').click()
            pw.expect(page.locator("#tm-p-title")).to_have_value("Search in the text of articles")

            page.goto(f"http://testserver/tasks/new?repo={project.repo}")
            hint = page.locator("#similar-tasks")
            pw.expect(hint).to_be_hidden()
            page.locator('input[name="title"]').fill("Dark theme of the reader")
            pw.expect(hint).to_contain_text("RD-03 Dark theme for the reader")
            page.locator('input[name="title"]').fill("Another thing")
            pw.expect(hint).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.goto(f"http://testserver/p/{project.id}?tab=map")
        page.locator("#tm-similar").click()
        page.locator('[data-similar-apart="RD-02"]').click()
        pw.expect(page.locator("#tm-similar")).to_have_count(0)
        browser.close()
