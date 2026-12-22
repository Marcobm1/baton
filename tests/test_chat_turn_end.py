"""The end of a turn reaches the page a moment after the server has it. What he does in between, and
what the page asked for before it, must not leave the conversation in a state that is not its own."""
import os

import pytest

from test_gn166_continue_browser import chromium, two_agents  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks")

LATE_END = """(() => {
  const listen = EventSource.prototype.addEventListener;
  EventSource.prototype.addEventListener = function (type, run, ...rest) {
    return listen.call(this, type, type === "idle" ? e => setTimeout(() => run(e), 1500) : run, ...rest);
  };
})()"""


def _open(page, url):
    assert page.goto(f"{url}/chat?agent=claude-code").ok
    page.locator('[data-cc-chip="mode"]').click()
    page.locator(".cc-pop-mode.is-warn").click()


def test_a_message_sent_before_the_page_knows_the_turn_ended_is_answered(chromium, two_agents):  # noqa: F811
    browser, expect = chromium
    page = browser.new_page()
    try:
        page.add_init_script(LATE_END)
        _open(page, two_agents)
        page.locator("[data-text]").fill("one")
        page.locator("[data-send]").click()
        expect(page.locator("[data-log]")).to_contain_text("Echo: one")
        page.wait_for_timeout(300)              # the server has ended it; the page does not know
        page.locator("[data-text]").fill("two")
        page.locator("[data-text]").press("Enter")
        expect(page.locator("[data-log]")).to_contain_text("Echo: two")
        expect(page.locator(".msg-user")).to_have_count(2)
        expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")
    finally:
        page.close()


def test_a_list_asked_for_during_the_turn_does_not_make_it_busy_again(chromium, two_agents):  # noqa: F811
    browser, expect = chromium
    page = browser.new_page()
    try:
        _open(page, two_agents)
        page.locator("[data-text]").fill("one")
        page.locator("[data-send]").click()
        expect(page.locator("[data-log]")).to_contain_text("Echo: one")
        expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")

        def at_work(route):
            answer = route.fetch()
            body = answer.json()
            for thread in body["threads"]:
                thread["at_work"] = True        # as it was when it was asked
            route.fulfill(response=answer, json=body)

        page.route("**/api/chat-threads?*", at_work)
        page.evaluate("""() => { window.states = []; new MutationObserver(() => states.push(document.querySelector("[data-send]").dataset.mode))
            .observe(document.querySelector("[data-send]"), {attributes: true}); }""")
        with page.expect_response("**/api/chat-threads?*"):
            page.locator("[data-text]").fill("two")
            page.locator("[data-send]").click()
        expect(page.locator("[data-log]")).to_contain_text("Echo: two")
        expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")
        page.wait_for_timeout(500)
        page.evaluate("states.length = 0")
        with page.expect_response("**/api/chat-threads?*"):
            page.evaluate("document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('focus'))")
        page.wait_for_timeout(500)
        assert "stop" not in page.evaluate("states")
    finally:
        page.close()
