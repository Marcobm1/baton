"""HX-95: a row of the list says for how long its turn works, second by second, and its pull request."""

from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest

from baton import chat_list
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401

SHOTS = os.environ.get("HUO_SHOTS", "")
PULLS = {"open": 412, "draft": 413, "merged": 398, "closed": 377}


def _until(what, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.05)
    return False


@browser_only
@pytest.mark.parametrize("look,theme", [("mono", "dark"), ("", "dark"), ("", "light")])
def test_a_row_counts_its_turn_and_shows_its_pull_request(chromium, huo, look, theme):  # noqa: F811
    browser, expect = chromium
    app, client, headers = huo
    data = app.state.ctx.settings.data_dir
    history = app.state.ctx.chat_history
    rows = {}
    for state, number in PULLS.items():
        rows[state] = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch", folder_label="scratch", title=f"A long title of the conversation number {number}")["id"]
        history.append_message(rows[state], "user", "hello")
        chat_list.saw(data, rows[state], "o/r", number, state)
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    with chat_site(app) as base:
        assert client.post(f"/api/agents/{chat.id}/prompt", headers=headers, json={"text": "slow 60"}).status_code == 202
        try:
            assert _until(lambda: chat._thread_id and chat.busy)
            for width, height in ((1440, 900), (390, 820)):
                context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme, has_touch=width < 500, is_mobile=width < 500)
                page = context.new_page()
                page.add_init_script(f"localStorage.setItem('baton-look', '{look}'); localStorage.setItem('baton-theme', '{theme}')")
                page.goto(f"{base}/chat?agent=claude-code&thread={chat._thread_id}")
                clock = page.locator(f'[data-thread-id="{chat._thread_id}"] [data-since]').first
                expect(clock).to_have_text(re.compile(r"^\d+s$"), timeout=15000)
                first = clock.text_content()
                expect(clock).not_to_have_text(first, timeout=5000)                                 # it goes on alone
                for state, number in PULLS.items():
                    mark = page.locator(f'[data-thread-id="{rows[state]}"] .thread-pull')
                    expect(mark).to_have_attribute("data-how", state)
                    expect(mark).to_have_text(str(number))
                    assert mark.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                if width < 500:
                    page.locator("[data-sidebar-toggle]").locator("visible=true").first.click()
                    page.wait_for_timeout(400)
                if SHOTS:
                    Path(SHOTS).mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(Path(SHOTS) / f"rows-{look or 'huo'}-{theme}-{width}.png"))
                context.close()
        finally:
            # Wake the stream waiting for the slow turn before the test server joins its workers.
            assert client.post(f"/api/agents/{chat.id}/cancel", headers=headers, json={}).status_code == 200
