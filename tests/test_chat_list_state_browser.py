"""Opt-in rendered check of GN-114 (BATON_VISUAL_SMOKE=1): the chat list shows when a conversation
last moved (Today / Yesterday / Earlier and a relative time) and what it is doing (a dot for running,
waiting for approval and failed). Both chats, desktop and phone.

The list is served from a fabricated /api/chat-threads so the times and states are exact; the
server side of the states is covered by test_gn114_chat_list.py.
"""
import json
import os

import pytest

import test_chat_browser as visual
import test_local_queue_browser as local
from test_chat_browser import ARTIFACTS

chromium = visual.chromium
chat_server = visual.chat_server
queue_server = local.queue_server

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

START_OF_TODAY = "new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate()).getTime() / 1000"


def _context(browser, layout):
    phone = layout == "phone"
    return browser.new_context(viewport={"width": 360 if phone else 1280, "height": 740 if phone else 900},
                               is_mobile=phone, has_touch=phone, reduced_motion="reduce")


def _thread(n, agent, title, updated, state):
    return {"id": f"t{n}", "agent": agent, "model": "m", "effort": "", "folder_key": "", "folder_label": "scratch",
            "mode": "confirm", "session_id": "", "title": title, "created_at": updated, "updated_at": updated,
            "msg_count": 2, "failed": state == "failed", "state": state}


def _serve_fake_list(page, agent):
    start = page.evaluate(START_OF_TODAY)
    now = page.evaluate("Date.now() / 1000")
    threads = [
        _thread(1, agent, "Run the migration", now, "running"),
        _thread(2, agent, "Delete the old branch with a very long title that has to be cut", now - 20, "approval"),
        _thread(3, agent, "Fix the flaky test", start - 3600, "failed"),
        _thread(4, agent, "Plan the release", start - 3 * 86400, ""),
    ]
    body = json.dumps({"threads": threads})
    page.route("**/api/chat-threads?*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=body))
    page.evaluate("document.dispatchEvent(new CustomEvent('baton-threads-changed'))")


def _check_list(page, expect, layout, agent, shot):
    if layout == "phone":
        page.locator(".chat-topbar [data-sidebar-toggle]").click()
    _serve_fake_list(page, agent)
    items = page.locator(".thread-item")
    expect(items).to_have_count(4)

    groups = page.locator(".thread-group")
    assert [g.get_attribute("data-group") for g in groups.all()] == ["needs", "working", "earlier"]
    for g in groups.all():
        assert g.inner_text().strip()
    # What waits for him or failed comes first (HX-14), then what is working (HX-91); the others are in their day.
    assert page.locator(".thread-group[data-group=working] ~ .thread-item").first.get_attribute("data-thread-id") == "t1"

    assert [i.get_attribute("data-state") for i in items.all()] == ["approval", "failed", "running", None]
    for n, state in ((1, "running"), (2, "approval"), (3, "failed")):
        dot = page.locator(f".thread-item[data-thread-id=t{n}] .thread-dot")
        expect(dot).to_have_attribute("data-state", state)
        assert dot.get_attribute("aria-label")                    # the state is also said in words
    expect(page.locator(".thread-item[data-thread-id=t4] .thread-dot")).to_have_count(0)

    # The state in a word takes the place of the time.
    words = [page.locator(f".thread-item[data-thread-id=t{n}] .thread-time").inner_text() for n in (1, 2, 3, 4)]
    assert len(set(words[:3])) == 3 and not any(ch.isdigit() for ch in "".join(words[:3]))
    assert any(ch.isdigit() for ch in words[3])                                 # "3 d"

    # Nothing overflows the row, even with a long title and a dot and a time beside it.
    overflow = page.evaluate("""() => Array.from(document.querySelectorAll('.thread-item'))
        .filter(el => el.scrollWidth > el.clientWidth + 1).length""")
    assert overflow == 0
    ARTIFACTS.mkdir(exist_ok=True)
    page.screenshot(path=ARTIFACTS / f"{shot}-{layout}.png", animations="disabled")


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_agents_chat_list_shows_time_and_state(chromium, chat_server, layout):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        assert page.goto(url).ok
        _check_list(page, expect, layout, "gemini", "chat-list-agents")
    finally:
        context.close()


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_local_chat_list_shows_time_and_state(chromium, queue_server, layout):
    browser, expect = chromium
    base, _ = queue_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        page.add_init_script("localStorage.setItem('baton-chat-agent', 'local');")
        assert page.goto(f"{base}/chat?agent=local").ok
        _check_list(page, expect, layout, "local", "chat-list-local")
    finally:
        context.close()
