"""DS-02 in a real browser: Paper and Night on every page of Huo, at 380 and 1280 px.

Every page in both modes: Paper's or Night's ground, no sideways scroll (also at 320 px),
the body and the page title in Inter, and every piece of text measured against
the background it is drawn on (4.5:1 or more, the sweep of the LE-12 test). Then the
offline page and the login page, which do not use base.html. Runs in CI's browser job;
skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from baton import github, pwa, runner as runner_mod, web
from baton.config import Settings
from baton.i18n import strings
from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_shell_browser import SWEEP
from test_task_map import MAP_STATUS, _make_project
from test_task_rows import _stamp, _task

BASE = "http://testserver"
PAGES = ["/", "/p/me/demo", "/p/me/demo?tab=map", "/tasks", "/tasks/run", "/tasks/failed", "/tasks/new",
         "/chat", "/townhall", "/quotas", "/models", "/machines", "/settings", "/ranking", "/tools", "/notes"]
GROUND = {"light": pwa.mode_colours()["light"]["ground"], "dark": pwa.mode_colours()["dark"]["ground"]}


def _rgb(hex_colour: str) -> str:
    h = hex_colour.lstrip("#")
    return "rgb(%d, %d, %d)" % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _fill(store):
    now = time.time()
    store.save_many([
        _task("failed", repo="me/demo", title="Make the importer handle very large spreadsheets", status="failed",
              started_at=now - 3900, finished_at=now - 300, message="The agent took longer than 60 minutes and was stopped."),
        _task("done", repo="me/demo", title="Add the login page", status="done", started_at=now - 900,
              finished_at=now - 660, pr_url="https://github.com/me/demo/pull/7", message="Done: review the pull request.",
              diff_stat={"files": 3, "insertions": 120, "deletions": 8},
              summary="Summary: Added the login page.\nChanges:\n- login.html\nChecks:\n- pytest -q"),
        _task("queued", repo="me/demo", title="Translate the settings page", status="queued"),
        _task("nochange", repo="me/demo", title="Check the cache headers", status="no-changes", started_at=now - 90400,
              finished_at=now - 90000, message="The agent finished without changing anything."),
        _task("run", repo="me/demo", title="Refactor the runner's clean-up", status="running", started_at=now - 1500,
              steps=[f"{_stamp(now - 1400)} Running Claude Code…"]),
    ])


@pytest.fixture
def served(tmp_path, monkeypatch):
    project = _make_project(MAP_STATUS)

    async def projects(self, force=False):
        return [project], []

    monkeypatch.setattr(github.Hub, "load", projects)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", owner_tag="(Marco)", self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: {a: "" for a in runner_mod.AGENTS})
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {"opus": {"efforts": ["medium"]}})
    ctx.runner.set_overheated(True)          # keeps the queued task waiting
    _fill(ctx.store)
    return serve_from(TestClient(app))


def _context(browser, width: int, scheme: str):
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 860}, is_mobile=phone, has_touch=phone,
                                  color_scheme=scheme, reduced_motion="reduce")
    context.add_init_script("window.EventSource = undefined")
    return context


def _check(page, where: str, scheme: str, width: int) -> int:
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == _rgb(GROUND[scheme]), where
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), (width, scheme, where)
    result = page.evaluate(SWEEP)
    assert not result["failing"], (width, scheme, where, result["failing"])
    return result["checked"]


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_every_page_of_huo_fits_and_every_text_reaches_4_5_to_1(chromium, served, width, scheme):  # noqa: F811
    browser, _ = chromium
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", served)
        page = context.new_page()
        checked = 0
        for path in PAGES:
            response = page.goto(BASE + path)
            assert response and response.ok, path
            checked += _check(page, path, scheme, width)
            fonts = page.evaluate("""() => ({body: getComputedStyle(document.body).fontFamily,
                h: [...document.querySelectorAll('main h1, main h2')].map((h) => getComputedStyle(h).fontFamily)})""")
            assert fonts["body"].split(",")[2].strip(" \"") == "Inter", (path, fonts)
            assert all(f == fonts["body"] for f in fonts["h"]), (path, fonts)
        assert checked > 600
        # A phone at 320 px: still no sideways scroll.
        if width == 380:
            page.set_viewport_size({"width": 320, "height": 760})
            for path in PAGES:
                page.goto(BASE + path)
                assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), (320, scheme, path)
    finally:
        context.close()


@pytest.mark.parametrize("choice,ground", [("light", "light"), ("dark", "dark")])
def test_the_chosen_mode_wins_over_the_system_before_the_first_paint(chromium, served, choice, ground):  # noqa: F811
    # Paper chosen on a dark system, Night chosen on a light one: the stored "baton-theme"
    # Learn uses, set by the inline script, so the first paint is already right.
    browser, _ = chromium
    other = "dark" if choice == "light" else "light"
    context = _context(browser, 1280, other)
    try:
        context.add_init_script(f'localStorage.setItem("baton-theme", "{choice}")')
        context.route(f"{BASE}/**", served)
        page = context.new_page()
        page.goto(BASE + "/tasks")
        _check(page, "/tasks chosen", ground, 1280)
        # The cycle button goes Auto, Paper, Night with his words.
        label = page.locator(".sidebar [data-theme-cycle]").get_attribute("aria-label")
        assert label == "Modo: " + ("Papel" if choice == "light" else "Noche")
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_login_and_offline_pages(chromium, tmp_path, monkeypatch, width, scheme):  # noqa: F811
    async def nothing(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", nothing)
    browser, _ = chromium
    app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False, access_key="secret-k"))
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", serve_from(TestClient(app)))
        page = context.new_page()
        page.goto(BASE + "/login")
        _check(page, "/login", scheme, width)
        page.set_content(pwa.offline_document(strings("es", "Huo"), "Huo", "es"))
        _check(page, "offline", scheme, width)
    finally:
        context.close()
