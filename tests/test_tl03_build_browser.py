"""TL-03 in a real browser: an answer from another build shows "New version · Reload",
typed text survives, and the reload-once guard reloads a page only once per build.
Runs in CI's browser job; skipped where Playwright's Chromium is missing."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

BASE = "http://testserver"
NEW_BUILD = "fffffff-0000000000"

TYPE = """() => {
  const box = document.createElement("textarea");
  box.id = "half-written";
  document.querySelector("main").append(box);
  box.value = "half a sentence";
  window.__samePage = true;
}"""
ASK = """async () => { await fetch("/healthz"); return BatonLive.build.outdated(); }"""


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="en", self_update=False))
    return serve_from(TestClient(app), forward=("x-huo-build",))


def test_another_build_shows_the_pill_keeps_text_and_reloads_once(chromium, served):  # noqa: F811
    browser, expect = chromium
    # A narrow window: in a wide one the round button of the list says it (test_hx95_update_browser.py).
    context = browser.new_context(viewport={"width": 800, "height": 800})
    context.add_init_script("window.EventSource = undefined")
    context.route(f"{BASE}/**", served)
    page = context.new_page()
    try:
        assert page.goto(BASE + "/tasks").ok
        page_build = page.evaluate("BatonLive.build.page()")
        assert page_build and page_build != NEW_BUILD
        assert page.evaluate(ASK) is False   # same build: nothing to say
        expect(page.locator(".stale-code")).to_have_count(0)

        # The server now runs another build (a self-update happened behind the page).
        context.route(f"{BASE}/healthz", lambda route: route.fulfill(
            status=200, body="ok", content_type="text/plain", headers={"x-huo-build": NEW_BUILD}))
        page.evaluate(TYPE)
        assert page.evaluate(ASK) is True
        pill = page.locator(".stale-code[data-new-build]")
        expect(pill).to_have_text("New version · Reload")
        # A second answer does not add a second pill, and nothing reloads over unsent text.
        page.evaluate(ASK)
        expect(page.locator(".stale-code")).to_have_count(1)
        assert page.evaluate("BatonLive.build.reloadOnce()") is False
        assert page.evaluate("window.__samePage") is True
        assert page.input_value("#half-written") == "half a sentence"

        # Sent (field empty again): the guard reloads once for this build...
        page.evaluate('document.getElementById("half-written").value = ""')
        with page.expect_navigation():
            page.evaluate("setTimeout(() => BatonLive.build.reloadOnce(), 0)")
        assert page.evaluate("window.__samePage === undefined")
        # ...and a second mismatch on the reloaded page does not reload again.
        page.evaluate("window.__samePage = true")
        assert page.evaluate(ASK) is True
        assert page.evaluate("BatonLive.build.reloadOnce()") is False
        assert page.evaluate("window.__samePage") is True
        expect(pill).to_have_text("New version · Reload")
    finally:
        context.close()
