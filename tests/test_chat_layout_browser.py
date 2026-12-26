"""Opt-in rendered check (BATON_VISUAL_SMOKE=1): a long conversation list stays in
its own scroll area.

The chat's grid had no row size, so its one row grew to the height of the list.
With more conversations than fit, the composer went below the screen, the list
had nothing to scroll and the welcome text moved as conversations were deleted
(seen on Marco's PC, 2026-11-30).
"""
from contextlib import contextmanager
import os
import socket
from threading import Thread

import pytest
import uvicorn

from baton import web
from baton.config import Settings
import test_chat_browser as visual

chromium = visual.chromium   # the same browser fixture as the chat's visual checks

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low"]}}
                        if agent == "codex" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    with chat_site(app) as base:
        yield base, ctx.chat_history


@contextmanager
def chat_site(app):
    # Windows can leave asyncio.Server.wait_closed pending even with no connections or tasks.
    # Bound shutdown as Huo does, so a closed tab cannot leave the server and its pools in the next test.
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False,
                                            timeout_graceful_shutdown=1))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive(), "The chat test server did not shut down"


def _layout(page):
    return page.evaluate("""() => {
        const r = s => document.querySelector(s).getBoundingClientRect();
        const list = document.querySelector('.thread-list');
        return {vh: innerHeight, composer: r('[data-form]').bottom, empty: r('[data-empty]').top,
                listH: list.clientHeight, listSH: list.scrollHeight};
    }""")


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1000)])
def test_a_long_list_scrolls_by_itself(chromium, server, width, height):
    browser, expect = chromium
    base, history = server
    ids = [history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch",
                                 title=f"Conversación de prueba {i}")["id"] for i in range(3)]
    context = browser.new_context(viewport={"width": width, "height": height})
    try:
        page = context.new_page()
        assert page.goto(f"{base}/chat?agent=codex").ok
        expect(page.locator(".thread-item")).to_have_count(3)
        few = _layout(page)
        ids += [history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch",
                                      title=f"Conversación de prueba {i}")["id"] for i in range(3, 60)]
        page.reload()
        expect(page.locator(".thread-item")).to_have_count(60)
        many = _layout(page)
        # The composer stays on screen and the welcome text stays where it was.
        assert many["composer"] <= many["vh"] + 1, many
        assert abs(many["empty"] - few["empty"]) <= 1, (few, many)
        # The list scrolls inside its own area.
        assert many["listSH"] > many["listH"] and many["listH"] < many["vh"]
        page.locator(".thread-list").hover()
        page.mouse.wheel(0, 2000)
        page.wait_for_function("document.querySelector('.thread-list').scrollTop > 0")
    finally:
        context.close()


def test_chat_owns_the_viewport_and_history_collapses(chromium, server):
    browser, expect = chromium
    base, _ = server
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    try:
        assert page.goto(f"{base}/chat?agent=codex").ok
        toggle = page.locator("[data-sidebar-toggle]:visible")     # HX-126: one, on the rail, whether it is folded or not
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(page.locator(".tab-bar, .mobile-top")).to_have_count(0)
        toggle.click()
        expect(page.locator("#chat-sidebar")).to_be_hidden()
        expect(toggle).to_be_focused()
        expect(page.locator("button[data-new]")).to_be_visible()
        assert page.locator(".chat-pane").bounding_box()["width"] == 1280 - 52
        page.set_viewport_size({"width": 390, "height": 700})
        header_toggle = page.locator(".sidebar-toggle")
        expect(header_toggle).to_have_attribute("aria-expanded", "false")
        header_toggle.click()
        expect(page.locator("[data-sidebar-new]")).to_be_focused()
        page.keyboard.press("Escape")
        expect(header_toggle).to_be_focused()
        page.set_viewport_size({"width": 1280, "height": 800})
        toggle.click()
        expect(page.locator("#chat-sidebar")).to_be_visible()
        expect(page.locator("[data-form]")).to_be_in_viewport(ratio=1)
    finally:
        page.close()


@pytest.mark.parametrize("width", [360, 1280])
def test_chat_options_keep_draft_and_scope(chromium, server, width):
    browser, expect = chromium
    page = browser.new_page(viewport={"width": width, "height": 720})
    try:
        assert page.goto(server[0] + "/chat?agent=codex").ok
        options = page.locator("[data-chat-options]")
        goal = page.locator('[data-cc-chip="goal"]')
        draft = page.locator("[data-text]")
        expect(goal).to_be_hidden()
        expect(page.locator("[data-suggest]").first).to_be_hidden()
        page.locator(".chat-ideas summary").click()
        idea = page.locator("[data-suggest]").first
        prompt = idea.get_attribute("data-suggest")
        idea.click()
        expect(idea).to_be_hidden()
        expect(draft).to_have_value(prompt)
        options.click()
        expect(options).to_have_attribute("aria-expanded", "true")
        expect(goal).to_be_visible()
        goal.focus()
        page.keyboard.press("Escape")
        expect(options).to_be_focused()
        expect(goal).to_be_hidden()
        expect(draft).to_have_value(prompt)
        where = '[data-cc-chip="folder"]' if width > 960 else "[data-empty-folder]"      # HX-30: in the question
        for what in (where, '[data-cc-chip="mode"]'):
            expect(page.locator(what)).to_be_in_viewport(ratio=1)
        expect(page.locator("[data-send]")).to_be_in_viewport(ratio=1)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        page.close()


@pytest.mark.parametrize("width", [390, 1280])
def test_project_history(chromium, server, width):
    browser, expect = chromium
    base, history = server
    for i in range(5):
        history.create_thread(agent="codex", folder_key="one/demo", folder_label="Demo", title=f"Panel {i}")
    history.create_thread(agent="gemini", folder_key="two/demo", folder_label="Demo", title="Panel 0")
    history.create_thread(agent="local", title="Unassigned")
    page = browser.new_page(viewport={"width": width, "height": 800})
    try:
        assert page.goto(base + "/chat?agent=codex").ok
        if width < 960:
            page.locator(".sidebar-toggle").click()
        view = page.locator("[data-history-view]")
        expect(view).to_have_value("date")
        view.select_option("project")
        expect(page.locator(".thread-folder")).to_have_count(3)
        expect(page.locator(".thread-folder summary > span:first-child")).to_have_text(["Sin proyecto", "two/demo", "one/demo"])
        group = page.locator(".thread-folder").last
        rows = group.locator(".thread-item:visible")
        expect(rows).to_have_count(3)
        rows.first.hover()
        options = rows.first.locator(".thread-act")
        options.click()
        expect(page.locator("#row-menu")).to_be_visible()
        page.keyboard.press("Escape")
        expect(options).to_be_focused()
        expect(page.locator("#row-menu")).to_be_hidden()
        group.locator(".thread-more").click()
        expect(rows).to_have_count(5)
        group.locator("summary").click()
        expect(rows).to_have_count(0)
        page.locator("[data-thread-search]").fill("Panel 0")
        expect(page.locator(".thread-item:visible")).to_have_count(2)
        page.reload()
        expect(view).to_have_value("project")
        if width < 960:
            page.locator(".sidebar-toggle").click()
        view.select_option("date")
        expect(page.locator(".thread-item")).to_have_count(7)
        expect(page.locator(".thread-folder")).to_have_count(0)
    finally:
        page.close()
