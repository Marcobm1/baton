"""HX-76 on the page: a turn cut by a restart of Huo goes on in the open page, and one that waits for
him has its reason, "Go on" and the messages that were behind it (BATON_VISUAL_SMOKE=1)."""
import os
import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

import pytest
import uvicorn

from baton import web
from baton.config import Settings
import test_chat_browser as visual

chromium = visual.chromium
pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks")
FAKE_CLAUDE = Path(__file__).with_name("fake_claude_chat.py")
SHOTS = Path(os.environ["BATON_HX76_SHOTS"]) if os.environ.get("BATON_HX76_SHOTS") else None


def _wait(check, seconds=20.0):
    until = time.time() + seconds
    while not check():
        assert time.time() < until, "timed out"
        time.sleep(0.05)


@contextmanager
def _huo(tmp_path, monkeypatch, port):
    """The whole app, with what it does when it starts and when it stops."""
    monkeypatch.setattr(web, "find_claude", lambda: "fake-claude")
    for name in ("find_codex", "find_agy", "find_opencode"):
        monkeypatch.setattr(web, name, lambda: None)
    monkeypatch.setattr(web, "catalog", lambda agent: {"claude-sonnet-4-6": {"label": "Sonnet", "efforts": ["low"]}} if agent == "claude-code" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en", docker_watch=False, guard_watch=False,
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    ctx.agent_chats.claude_command = lambda model, effort, resume: [sys.executable, str(FAKE_CLAUDE), "--model", model, *(["--resume", resume] if resume else [])]
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, timeout_graceful_shutdown=1))
    listener = socket.create_server(("127.0.0.1", port))
    worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    _wait(lambda: server.started)
    try:
        yield ctx
    finally:
        server.should_exit = True
        worker.join(timeout=20)
        listener.close()


def _free_port():
    with socket.create_server(("127.0.0.1", 0)) as one:
        return one.getsockname()[1]


def _begin(page, expect, url):
    assert page.goto(f"{url}/chat?agent=claude-code").ok
    page.locator('[data-cc-chip="mode"]').click()
    page.locator(".cc-pop-mode.is-warn").click()
    box = page.locator("[data-text]")
    box.fill("hello")
    box.press("Enter")
    expect(page.locator("[data-log]")).to_contain_text("Echo: hello")
    expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")
    box.fill("slow build")
    box.press("Enter")
    expect(page.locator("[data-log]")).to_contain_text("build")
    box.fill("and then this")
    box.press("Enter")
    expect(page.locator(".cc-queue-item")).to_have_count(1)


def test_an_open_page_follows_the_turn_that_goes_on_after_a_restart(chromium, tmp_path, monkeypatch):
    browser, expect = chromium
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    page = browser.new_page()
    try:
        with _huo(tmp_path, monkeypatch, port):
            _begin(page, expect, url)
        with _huo(tmp_path, monkeypatch, port) as ctx:
            log = page.locator("[data-log]")
            expect(log.locator(".kept-line")).to_contain_text("it goes on where it was", timeout=30000)
            expect(log).to_contain_text("Echo: and then this", timeout=20000)
            expect(page.locator(".msg-user")).to_have_count(3)
            expect(page.locator(".cc-queue-item")).to_have_count(0)
            expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")
            if SHOTS:
                page.screenshot(path=str(SHOTS / "hx76-went-on.png"))
            # The same after a reload.
            page.reload()
            expect(log.locator(".kept-line")).to_have_count(1)
            expect(page.locator(".msg-user")).to_have_count(3)
            assert log.inner_text().index("slow build") < log.inner_text().index("goes on where") < log.inner_text().index("and then this")
            # Half an hour later its agent is closed: the next message just works.
            for chat in ctx.agent_chats.open_chats():
                chat.last_active = 0
            assert ctx.agent_chats.reap_idle() == 1
            page.locator("[data-text]").fill("still here?")
            page.locator("[data-text]").press("Enter")
            expect(log).to_contain_text("Echo: still here?")
            expect(log.locator(".cc-notice.warn, .notice.warn")).to_have_count(0)
            assert ctx.agent_chats.open_chats()[0].resume_id
    finally:
        page.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_one_that_waits_for_him_says_why_and_goes_on_when_he_says(chromium, tmp_path, monkeypatch, width):
    browser, expect = chromium
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    page = browser.new_page(viewport={"width": width, "height": 844})
    try:
        with _huo(tmp_path, monkeypatch, port) as ctx:
            _begin(page, expect, url)
            from baton import restart_continue
            restart_continue.set_enabled(ctx.store.dir, False)
            here = page.url
        with _huo(tmp_path, monkeypatch, port) as ctx:
            card = page.locator(".kept-cut")
            expect(card).to_contain_text("off in Machines", timeout=30000)
            page.goto(here)
            expect(card).to_contain_text("this turn was cut")
            expect(page.locator(".cc-queue-item")).to_contain_text("and then this")
            expect(page.locator("[data-send]")).to_be_enabled()
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            if SHOTS:
                page.screenshot(path=str(SHOTS / f"hx76-waits-{width}.png"))
            card.get_by_role("button", name="Go on").click()
            expect(page.locator(".kept-line")).to_have_count(1)
            expect(card).to_have_count(0)
            expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")
            # What waited goes when he says, not before.
            row = page.locator(".cc-queue-item")
            expect(row).to_have_count(1)
            row.locator(".cc-queue-now").click()
            expect(page.locator("[data-log]")).to_contain_text("Echo: and then this")
            # Restart the agent, from the menu: the next message starts it again.
            before = ctx.agent_chats.open_chats()[0]
            page.locator("[data-chat-menu] summary").click()
            page.locator("[data-agent-restart]").click()
            expect(page.locator("[data-log]")).to_contain_text("Your next message starts it again")
            assert not before.alive
            page.locator("[data-text]").fill("again")
            page.locator("[data-text]").press("Enter")
            expect(page.locator("[data-log]")).to_contain_text("Echo: again")
    finally:
        page.close()
