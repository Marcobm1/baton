"""Optional task map smoke test. Install Playwright and Chromium or set
PLAYWRIGHT_CHANNEL to an installed Chromium channel (e.g. msedge).
"""
import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton.config import Settings
from baton.github import Hub
from baton.web import create_app
from test_task_map import MAP_STATUS, _make_project


def test_graph_and_board(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    project = _make_project(MAP_STATUS)

    async def projects(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="en", owner_tag="(Marco)", self_update=False)))
    ctx = client.app.state.ctx
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {"claude-code": ""})
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {"opus": {"efforts": ["medium"]}})
    # Serve the real read-only template and assets without starting background
    # workers or connecting to GitHub. SSE has separate route coverage.
    def serve(route):
        res = client.request(route.request.method, route.request.url, content=route.request.post_data,
                             headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers["content-type"], body=res.content)

    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.add_init_script("window.EventSource = undefined")
        page.route("http://testserver/**", serve)
        page.goto("http://testserver/p/me/demo?tab=map#AP-01")
        pw.expect(page.locator("#tm-graph")).to_be_visible()
        page.keyboard.press("ArrowRight")
        assert page.url.endswith("#AP-02")
        page.keyboard.press("Enter")
        pw.expect(page.locator("#tm-p-close")).to_be_focused()
        page.keyboard.press("Escape")
        page.keyboard.press("?")
        pw.expect(page.locator("#tm-help")).to_be_visible()
        page.keyboard.press("Escape")

        page.locator('#tm-graph .tm-card[data-id="RL-01"]').click(button="right")
        page.get_by_text("Queue up to here", exact=True).filter(visible=True).click()
        dialog = page.locator("#tm-chain")
        pw.expect(dialog).to_be_visible()
        pw.expect(dialog.locator("li")).to_have_count(1)
        pw.expect(dialog.locator("li")).to_contain_text("[AP-02] Implement handlers")
        pw.expect(dialog.locator("p")).to_contain_text("RL-01 Approve release")
        page.screenshot(path=tmp_path / "chain-preview.png")
        page.keyboard.press("Escape")
        pw.expect(dialog).to_be_hidden()
        assert ctx.store.all() == []

        page.locator('[data-view="board"]').click()
        board = page.locator("#tm-board")
        columns = board.locator(".tm-column")
        pw.expect(columns).to_have_count(5)
        for state, tid in (("ready", "AP-02"), ("blocked", "RL-01"), ("done", "AP-01")):
            pw.expect(board.locator(f'[data-state="{state}"] [data-id="{tid}"]')).to_be_visible()
        assert len(set(columns.evaluate_all("els => els.map(e => e.offsetTop)"))) == 1
        page.locator("#tm-md").click()
        assert page.locator("#tm-md-text").evaluate("el => el.readOnly")
        pw.expect(page.locator("#tm-md-apply")).to_be_hidden()
        page.keyboard.press("Escape")

        page.set_viewport_size({"width": 390, "height": 844})
        page.reload()
        pw.expect(board).to_be_visible()
        assert len(set(columns.evaluate_all("els => els.map(e => e.offsetLeft)"))) == 1
        assert board.evaluate("el => el.scrollWidth === el.clientWidth")
        board.locator('[data-id="RL-01"]').click()
        pw.expect(page.locator("#tm-p-title")).to_have_value("Approve release")
        page.set_viewport_size({"width": 640, "height": 844})
        pw.expect(page.locator("#tm-graph")).to_be_visible()
        browser.close()


KANVAS_STATUS = """---
name: Demo
status: active
priority: high
summary: Sample project.
next: Build the API
updated: 2026-11-30
updated_by: human
---

## Next

### API (AP)
- [x] [AP-01] 2026-11-29 Define endpoints
- [ ] [AP-02] Build the API (after: AP-01)
- [ ] [AP-03] Document the API (after: AP-02)

### Design (DS)
- [ ] [DS-01] Draw the screens

### Interface (UI)
- [ ] [UI-01] Wire the screens (after: AP-03, DS-01)
- [ ] [UI-02] (Marco) Approve the screens (after: UI-01)

## Log
- 2026-11-30 (human): sample
"""

# Points sampled along every arrow must stay outside every card except the two
# it joins (with 2 px of slack for the arrow head and the stroke).
CROSSINGS_JS = """() => {
  const cards = [...document.querySelectorAll('#tm-cards .tm-card')].map(c => ({
    id: c.dataset.id, x: c.offsetLeft, y: c.offsetTop, w: c.offsetWidth, h: c.offsetHeight}));
  const hits = [];
  for (const p of document.querySelectorAll('#tm-edges path.tm-edge')) {
    const len = p.getTotalLength();
    for (let s = 0; s <= len; s += 4) {
      const pt = p.getPointAtLength(s);
      for (const c of cards) {
        if (c.id === p.dataset.from || c.id === p.dataset.to) continue;
        if (pt.x > c.x + 2 && pt.x < c.x + c.w - 2 && pt.y > c.y + 2 && pt.y < c.y + c.h - 2) {
          hits.push(p.dataset.from + '->' + p.dataset.to + ' crosses ' + c.id);
        }
      }
    }
  }
  return [...new Set(hits)];
}"""


def test_kanvas_ideas_highlight_filters_and_routing(tmp_path, monkeypatch):
    """GN-56: upstream/downstream highlighting, group and state filters, and
    long arrows routed around the cards in between."""
    pw = pytest.importorskip("playwright.sync_api")
    project = _make_project(KANVAS_STATUS)

    async def projects(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="en", owner_tag="(Marco)", self_update=False)))

    def serve(route):
        res = client.request(route.request.method, route.request.url, content=route.request.post_data,
                             headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers["content-type"], body=res.content)

    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        page = browser.new_page(viewport={"width": 1400, "height": 900})
        page.add_init_script("window.EventSource = undefined; localStorage.clear()")
        page.route("http://testserver/**", serve)
        page.goto("http://testserver/p/me/demo?tab=map")
        graph = page.locator("#tm-graph")
        pw.expect(graph).to_be_visible()
        card = lambda tid: graph.locator(f'.tm-card[data-id="{tid}"]')  # noqa: E731

        # Routing: DS-01 (level 0) -> UI-01 (level 3) skips two levels.
        long_edge = page.locator('#tm-edges path.tm-edge[data-from="DS-01"][data-to="UI-01"]')
        pw.expect(long_edge).to_have_count(1)
        assert " L" in long_edge.get_attribute("d")
        assert page.evaluate(CROSSINGS_JS) == []
        page.keyboard.press("l")  # top-to-bottom
        pw.expect(page.locator(".tm-dir-tb")).to_have_count(1)
        assert page.evaluate(CROSSINGS_JS) == []
        page.keyboard.press("l")
        page.screenshot(path=tmp_path / "routing.png")

        # Highlighting: AP-03 waits for AP-02 and AP-01, and UI-01 and UI-02 wait for it.
        card("AP-03").click()
        for tid in ("AP-01", "AP-02"):
            pw.expect(card(tid)).to_have_class(re.compile(r"\bup\b"))
        for tid in ("UI-01", "UI-02"):
            pw.expect(card(tid)).to_have_class(re.compile(r"\bdown\b"))
        pw.expect(card("DS-01")).to_have_class(re.compile(r"\bdim\b"))
        pw.expect(page.locator('#tm-edges path.tm-edge[data-from="AP-02"][data-to="AP-03"]')).to_have_class(re.compile(r"\bup\b"))
        pw.expect(page.locator('#tm-edges path.tm-edge[data-from="AP-03"][data-to="UI-01"]')).to_have_class(re.compile(r"\bdown\b"))
        pw.expect(page.locator("#tm-legend")).to_have_text(re.compile(r"2 before.*2 after"))
        page.screenshot(path=tmp_path / "highlight.png")
        page.keyboard.press("Escape")
        pw.expect(page.locator("#tm-legend")).to_have_count(0)

        # State filter: only blocked tasks (AP-03, UI-01 and UI-02 wait on open work).
        page.locator('#tm-bar [data-st="blocked"]').click()
        pw.expect(page.locator('#tm-bar [data-st="blocked"]')).to_have_attribute("aria-pressed", "true")
        pw.expect(graph.locator(".tm-card")).to_have_count(3)
        pw.expect(graph.locator(".tm-lane")).to_have_count(2)  # Design has nothing blocked
        page.locator('#tm-bar [data-st="ready"]').click()
        pw.expect(graph.locator(".tm-card")).to_have_count(5)
        page.locator("#tm-clear-filters").click()
        pw.expect(graph.locator(".tm-card")).to_have_count(6)

        # Group filter: "Only" Design, then hide it too and clear from the empty map.
        page.locator("#tm-groups").click()
        page.locator('.tm-groups-pop [data-only="DS"]').click()
        pw.expect(graph.locator(".tm-card")).to_have_count(1)
        pw.expect(page.locator("#tm-groups")).to_contain_text("1/3")
        pw.expect(page.locator('#tm-bar [data-st="done"] b')).to_have_text("0")
        page.locator('.tm-groups-pop [data-gf="DS"]').uncheck()
        pw.expect(page.locator(".tm-empty-filter")).to_be_visible()
        page.locator('.tm-empty-filter [data-act="clear-filters"]').click()
        pw.expect(graph.locator(".tm-card")).to_have_count(6)

        # The board keeps the group filter; a deep link shows a hidden task's group again.
        page.locator("#tm-groups").click()
        page.locator('.tm-groups-pop [data-only="UI"]').click()
        page.locator('[data-view="board"]').click()
        pw.expect(page.locator("#tm-board .tm-card")).to_have_count(2)
        page.evaluate("location.hash = 'AP-02'")
        pw.expect(page.locator('#tm-board .tm-card[data-id="AP-02"]')).to_be_visible()
        browser.close()
