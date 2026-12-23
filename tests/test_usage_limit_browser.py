"""Opt-in rendered check of GN-116 (BATON_VISUAL_SMOKE=1): the usage-limit card in an agent chat, on
desktop and phone. A saved conversation ends in a limit line, so the card is drawn from history; the
reset time and the other agents come from a fabricated /api/chat-limit, and the two server calls the
buttons make are answered by the test. The server side (detection, reset time, the timer, the routes)
is covered by test_gn116_usage_limit.py.
"""
import json
import os
import time

import pytest

import test_chat_browser as visual
from test_chat_browser import ARTIFACTS

chromium = visual.chromium
chat_server = visual.chat_server

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

LINE = "You've hit your usage limit"
MESSAGE = "Refactor the parser"
SEED = """async ([csrf, messages]) => {
    const headers = {"Content-Type": "application/json", "X-Baton-CSRF": csrf};
    const made = await fetch("/api/chat-threads", {method: "POST", headers, body: JSON.stringify(
        {agent: "gemini", model: "gemini-3.8-flash", title: "Limit demo", folder_key: "scratch"})});
    const thread = await made.json();
    for (const [role, content, meta] of messages) {
        await fetch(`/api/chat-threads/${thread.id}/messages`, {method: "POST", headers,
                                                                 body: JSON.stringify({role, content, meta})});
    }
    return thread.id;
}"""


def _context(browser, layout):
    phone = layout == "phone"
    return browser.new_context(viewport={"width": 360 if phone else 1280, "height": 740 if phone else 900},
                               is_mobile=phone, has_touch=phone, reduced_motion="reduce")


def _seed(page, messages):
    csrf = page.locator("[data-agents]").get_attribute("data-csrf")
    return page.evaluate(SEED, [csrf, messages])


def _fake_server_answers(page, resets_at):
    info = {"agent": "gemini", "label": "Claude Code", "resets_at": resets_at, "resets_in_s": resets_at - time.time(),
            "source": "quotas", "scheduled": None, "can_resend": True,
            "others": [{"agent": "codex", "label": "Codex", "left": 62.0},
                       {"agent": "opencode", "label": "OpenCode", "left": None}]}

    def answer(route, body):
        route.fulfill(status=200 if "chat-limit" in route.request.url else 202,
                      content_type="application/json", body=json.dumps(body))

    page.route("**/api/chat-limit*", lambda route: answer(route, info))
    page.route("**/resend", lambda route: answer(route, {**info, "scheduled": resets_at}))
    page.route("**/resend/cancel", lambda route: answer(route, {"cancelled": True}))


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_the_limit_card_offers_send_at_reset_and_switch_agent(chromium, chat_server, layout):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        assert page.goto(url).ok
        thread_id = _seed(page, [("user", MESSAGE, ""), ("system", LINE, "usage-limit")])
        _fake_server_answers(page, time.time() + 2 * 3600 + 10 * 60 + 30)
        assert page.goto(f"{url}&thread={thread_id}").ok

        card = page.locator(".limit-card")
        expect(card).to_have_count(1)
        expect(card).to_have_attribute("data-state", "open")
        expect(card.locator(".limit-when")).to_contain_text("2h 1")              # "in 2h 10m", whatever the language
        expect(card.locator(".limit-cli")).to_have_text(LINE)
        expect(card.locator(".limit-send")).to_be_visible()
        expect(card.locator(".limit-switch")).to_have_count(2)
        assert card.locator(".limit-switch").first.get_attribute("data-agent") == "codex"
        card.scroll_into_view_if_needed()
        # Nothing spills out of the card or the page, with two switch links and a long button beside it.
        assert page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"usage-limit-open-{layout}.png", animations="disabled")

        # Send at reset: the card says when it will go and offers Cancel instead.
        card.locator(".limit-send").click()
        expect(card).to_have_attribute("data-state", "scheduled")
        expect(card.locator(".limit-cancel")).to_be_visible()
        expect(card.locator(".limit-send")).to_have_count(0)
        page.screenshot(path=ARTIFACTS / f"usage-limit-scheduled-{layout}.png", animations="disabled")
        card.locator(".limit-cancel").click()
        expect(card).to_have_attribute("data-state", "open")
        expect(card.locator(".limit-status")).to_be_visible()
        expect(card.locator(".limit-send")).to_be_visible()

        # Continue in Codex (GN-166): the server says it cannot, and the card says why.
        said = {"status": 409, "body": {"detail": "That agent is not installed on this computer."}}
        page.route("**/api/chat-threads/*/continue", lambda route: route.fulfill(
            status=said["status"], content_type="application/json", body=json.dumps(said["body"])))
        card.locator(".limit-switch[data-agent=codex]").click()
        expect(card).to_contain_text("not installed")
        # Then it can: a new chat with the other agent, with the last message waiting as a draft.
        said.update(status=200, body={"agent": "codex", "thread": "t9", "href": "/chat?agent=codex&thread=t9"})
        card.locator(".limit-switch[data-agent=codex]").click()
        page.wait_for_url(lambda url: "agent=codex" in url)
        draft = json.loads(page.evaluate("() => localStorage.getItem('baton-draft:chat:codex:t9')"))
        assert draft["v"]["text"] == MESSAGE
    finally:
        context.close()


def test_an_older_limit_line_is_only_history_and_a_failed_send_says_so(chromium, chat_server):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, "desktop")
    try:
        page = context.new_page()
        assert page.goto(url).ok
        thread_id = _seed(page, [("user", MESSAGE, ""), ("system", LINE, "usage-limit"),
                                 ("user", "Try something else", ""), ("assistant", "Done.", "")])
        assert page.goto(f"{url}&thread={thread_id}").ok
        expect(page.locator(".msg-user")).to_have_count(2)
        expect(page.locator(".limit-card")).to_have_count(0)           # only the last message can still be acted on
        expect(page.locator(".warn").filter(has_text=LINE)).to_have_count(1)

        last = _seed(page, [("user", MESSAGE, ""), ("system", LINE, "usage-limit")])
        page.route("**/api/chat-limit*", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(
                {"agent": "gemini", "label": "Gemini", "resets_at": time.time() + 600, "resets_in_s": 600,
                 "source": "quotas", "scheduled": None, "can_resend": True, "others": []})))
        page.route("**/resend", lambda route: route.fulfill(
            status=409, content_type="application/json", body=json.dumps({"detail": "Cannot send"})))
        assert page.goto(f"{url}&thread={last}").ok
        card = page.locator(".limit-card")
        expect(card.locator(".limit-switch")).to_have_count(0)         # nowhere else to go
        card.locator(".limit-send").click()
        expect(card.locator(".limit-status")).to_contain_text("Cannot send")
        expect(card.locator(".limit-send")).to_be_enabled()            # still there to try again
    finally:
        context.close()
