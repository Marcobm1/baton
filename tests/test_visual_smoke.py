"""Optional visual smoke test of every page (UI-7).

Renders the real templates and assets in a browser and checks what a person
would see, which string checks on the CSS cannot: no script errors, no sideways
scrolling on a phone, and every visible button readable in both themes.

Needs Playwright with Chromium, or PLAYWRIGHT_CHANNEL set to an installed
browser (msedge, chrome). Skipped otherwise.
"""
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton.config import Settings
from baton.github import Hub
from baton.task_store import Task
from baton.web import create_app
from test_task_map import MAP_STATUS, _make_project

PAGES = ("/", "/p/me/demo", "/p/me/demo?tab=map", "/tasks", "/tasks/new", "/tasks/demo-failed",
         "/quotas", "/models", "/tools", "/machines", "/chat", "/notes", "/ranking", "/townhall")

# Lowest contrast of the text inside each visible button against the first
# opaque background behind it (WCAG relative luminance). 3:1 is the floor for
# bold or large UI text. The text may sit in child elements with their own
# colour (map cards), and backgrounds built with color-mix() are reported by
# the browser as `color(srgb r g b)` with channels from 0 to 1.
LOW_CONTRAST_BUTTONS = """() => {
  const rgb = c => { const n = c.match(/-?[\\d.]+/g).map(Number);
    return c.startsWith('color(') ? [n[0] * 255, n[1] * 255, n[2] * 255, n[3] ?? 1] : [n[0], n[1], n[2], n[3] ?? 1]; };
  const lum = c => { const f = x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4;
    return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]); };
  const backdrop = el => { for (; el; el = el.parentElement) {
      const c = rgb(getComputedStyle(el).backgroundColor); if (c[3] > .5) return c; }
    return matchMedia('(prefers-color-scheme: dark)').matches ? [0, 0, 0, 1] : [255, 255, 255, 1]; };
  const ownText = el => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const ratio = el => { const l = [lum(rgb(getComputedStyle(el).color)), lum(backdrop(el))].sort((x, y) => y - x);
    return +((l[0] + .05) / (l[1] + .05)).toFixed(2); };
  return [...document.querySelectorAll('button, .btn')]
    .filter(b => b.offsetParent && b.textContent.trim() && !b.disabled)
    .map(b => { const parts = [b, ...b.querySelectorAll('*')].filter(e => e.offsetParent && ownText(e));
      return [String(b.className || b.tagName), b.textContent.trim().slice(0, 30), Math.min(...parts.map(ratio))]; })
    .filter(r => r[2] < 3); }"""


def test_every_page_renders_cleanly(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    project = _make_project(MAP_STATUS)

    async def projects(self, force=False):
        return [project], []

    monkeypatch.setattr(Hub, "load", projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="es", owner_tag="(Marco)", self_update=False)))
    ctx = client.app.state.ctx
    agents = {name: "" if name == "claude-code" else "not installed" for name in ctx.runner.agents_available()}
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: agents)
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: tmp_path)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {"opus": {"efforts": ["medium"]}})
    now = time.time()
    ctx.store.save_many([
        Task(id="demo-failed", repo="me/demo", title="Failed task", details="d", agent="codex", where="local",
             created_at=now - 600, status="failed", message="The agent stopped with exit code 1.", finished_at=now - 60),
        Task(id="demo-done", repo="me/demo", title="Done task", details="d", agent="claude-code", where="local",
             created_at=now - 900, status="done", merged=True, pr_url="https://github.com/me/demo/pull/1",
             finished_at=now - 300),
    ])

    def serve(route):
        res = client.request(route.request.method, route.request.url, content=route.request.post_data,
                             headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers.get("content-type", "text/plain"),
                      body=res.content)

    problems = []
    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        for scheme, width, height in (("dark", 1440, 900), ("light", 1440, 900), ("dark", 390, 844)):
            page = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
            page.add_init_script("window.EventSource = undefined")
            page.route("http://testserver/**", serve)
            errors = []
            page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)[:200]))
            page.on("console", lambda msg, errors=errors: errors.append(msg.text[:200]) if msg.type == "error" else None)
            for path in PAGES:
                errors.clear()
                response = page.goto("http://testserver" + path)
                page.wait_for_timeout(150)
                where = f"{path} [{scheme} {width}px]"
                if response.status != 200:
                    problems.append(f"{where}: HTTP {response.status}")
                    continue
                problems += [f"{where}: script error: {e}" for e in errors]
                if page.evaluate("document.documentElement.scrollWidth > innerWidth + 2"):
                    problems.append(f"{where}: page scrolls sideways")
                problems += [f"{where}: unreadable button {b}" for b in page.evaluate(LOW_CONTRAST_BUTTONS)]
            page.close()
        browser.close()
    assert not problems, "\n".join(problems)
