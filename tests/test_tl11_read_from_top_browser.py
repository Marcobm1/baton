"""TL-11 in a real browser at 360 px, against a fake Claude Code.

After a send the owner's message sits at the top of the view and stays there while a long
answer arrives below it, with "Jump to latest" shown; turned off in the ⋯ menu, the view
follows the bottom as before. A 30,000-character paste becomes a `pasted-1.txt` chip that
the agent receives as a document; "Insert as text" puts it back, the counter then says it
is over 20,000 and "As a document" makes it a chip again. Runs in CI's browser job;
skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import os
import socket
import sys
from pathlib import Path
from threading import Thread

import pytest
import uvicorn

from baton import web
from baton.config import Settings
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

FAKE_CLAUDE = Path(__file__).with_name("fake_claude_chat.py")
CATALOGS = {"claude-code": {"claude-sonnet-4-6": {"label": "Sonnet", "efforts": ["low", "medium", "high"]}}}
SHOTS = Path(os.environ["BATON_TL11_SHOTS"]) if os.environ.get("BATON_TL11_SHOTS") else None

# Where the owner's last message is, against the conversation's own scroll box.
OWN_TOP = """() => {
  const own = [...document.querySelectorAll('.msg-user')].pop();
  const box = document.querySelector('[data-chat-scroll]');
  return {
    top: own.getBoundingClientRect().top - box.getBoundingClientRect().top,
    fromBottom: box.scrollHeight - box.scrollTop - box.clientHeight,
  };
}"""

PASTE = """text => {
  const area = document.querySelector('[data-text]');
  area.focus();
  const data = new DataTransfer();
  data.setData('text/plain', text);
  const ev = new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true});
  area.dispatchEvent(ev);
  return ev.defaultPrevented;
}"""


@pytest.fixture
def claude_app(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_claude", lambda: "fake-claude")
    for name in ("find_codex", "find_agy", "find_opencode"):
        monkeypatch.setattr(web, name, lambda: None)
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOGS.get(agent, {}))
    data = tmp_path / "data"
    app = web.create_app(Settings(data_dir=data, self_update=False, lang="en",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    ctx.agent_chats.claude_command = lambda model, effort, resume: (
        [sys.executable, str(FAKE_CLAUDE), "--model", model] + (["--resume", resume] if resume else []))
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}", data
        finally:
            ctx.agent_chats.close_all()
            server.should_exit = True
            worker.join(timeout=10)


def _phone(driver, base):
    browser, expect = driver
    context = browser.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True)
    page = context.new_page()
    assert page.goto(f"{base}/chat?agent=claude-code").ok
    page.locator('[data-cc-chip="mode"]').click()
    page.locator(".cc-pop-mode.is-warn").click()
    return context, page, expect


def _send(page, expect, words, answers):
    page.locator("[data-text]").fill(words)
    page.locator("[data-send]").click()
    expect(page.locator(".msg-assistant")).to_have_count(answers)
    expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")


def test_sent_message_stays_at_the_top(chromium, claude_app):  # noqa: F811
    base, _data = claude_app
    context, page, expect = _phone(chromium, base)
    try:
        _send(page, expect, "remember apple", 1)
        _send(page, expect, "long", 2)
        expect(page.locator(".msg-assistant").last).to_contain_text("Paragraph 60 of the long answer.")
        where = page.evaluate(OWN_TOP)
        assert 0 <= where["top"] <= 24, where
        assert where["fromBottom"] > 300, where          # the answer goes on below the screen
        jump = page.locator("[data-scroll-bottom]")
        expect(jump).to_be_visible()
        if SHOTS:
            page.screenshot(path=str(SHOTS / "tl11-message-at-top.png"))
        jump.click()
        page.wait_for_function("() => { const b = document.querySelector('[data-chat-scroll]');"
                               " return b.scrollHeight - b.scrollTop - b.clientHeight < 4; }")
        expect(jump).to_be_hidden()

        # Turned off in the ⋯ menu (per device): the view follows the end of the answer.
        page.locator("[data-chat-menu] summary").click()
        box = page.locator("[data-keep-top]")
        expect(box).to_be_checked()
        box.uncheck()
        assert page.evaluate("localStorage.getItem('baton-chat-keep-top')") == "0"
        page.locator("[data-chat-menu] summary").click()
        _send(page, expect, "long", 3)
        # A newly inserted bubble is already at the bottom before its streamed text is drawn.
        expect(page.locator(".msg-assistant").last).to_contain_text("Paragraph 60 of the long answer.")
        page.wait_for_function("() => { const b = document.querySelector('[data-chat-scroll]');"
                               " return b.scrollHeight - b.scrollTop - b.clientHeight < 4; }")
        assert page.evaluate(OWN_TOP)["top"] < 0          # his message went up out of view
    finally:
        context.close()


def test_big_paste_becomes_a_document(chromium, claude_app):  # noqa: F811
    base, data = claude_app
    context, page, expect = _phone(chromium, base)
    try:
        pasted = "\n".join(f"log line {n:05d} " + "x" * 40 for n in range(2200))   # over the 120,000 a message takes
        assert len(pasted) > 120_000
        # A small paste stays text.
        assert page.evaluate(PASTE, "short text") is False

        assert page.evaluate(PASTE, pasted) is True
        area = page.locator("[data-text]")
        expect(area).to_have_value("")
        chip = page.locator("[data-attach-bar] .attach-doc")
        expect(chip).to_have_count(1)
        expect(chip.locator(".attach-doc-name")).to_have_text("pasted-1.txt")
        expect(chip).not_to_have_class("attach-doc is-pending")
        expect(chip.locator(".attach-doc-meta")).to_contain_text("tokens")
        if SHOTS:
            page.screenshot(path=str(SHOTS / "tl11-paste-chip.png"))

        # Insert as text: the chip goes, the text comes back, and the counter says it is too long.
        chip.locator(".attach-doc-insert").click()
        expect(chip).to_have_count(0)
        assert page.evaluate("document.querySelector('[data-text]').value.length") == len(pasted)
        count = page.locator("[data-char-count]")
        expect(count).to_be_visible()
        expect(count).to_have_class("cc-count is-over")
        expect(count.locator(".cc-count-num")).to_have_text(f"{len(pasted):,} / 120,000")
        if SHOTS:
            page.screenshot(path=str(SHOTS / "tl11-counter-over.png"))
        count.locator(".cc-count-doc").click()
        expect(area).to_have_value("")
        expect(count).to_be_hidden()
        expect(chip.locator(".attach-doc-name")).to_have_text("pasted-2.txt")
        expect(chip.locator(".attach-doc-meta")).to_contain_text("tokens")

        # From 90 % of the limit the counter shows, under it in the warning colour.
        area.fill("a" * 110_500)
        expect(count).to_be_visible()
        expect(count).to_have_class("cc-count")
        expect(count.locator(".cc-count-num")).to_have_text("110,500 / 120,000")
        expect(count.locator(".cc-count-doc")).to_be_hidden()
        area.fill("hello")
        expect(count).to_be_hidden()

        # The agent gets the document: its text saved for it, its path in the message.
        page.locator("[data-send]").click()
        expect(page.locator(".msg-assistant").last).to_contain_text("Attached document")
        saved = list((data / "chat-uploads").glob("*/doc_*_pasted-2.txt"))
        assert len(saved) == 1
        assert saved[0].read_text(encoding="utf-8") == pasted
        expect(page.locator("[data-attach-bar] .attach-doc")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()
