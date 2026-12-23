"""HX-118: answers that arrive late do not undo what the page already shows (docs/agents-chat.md).

The server's answers are held back here, so the order that a slow phone gives once in a while
is the order of every run."""
from __future__ import annotations

import pytest

from baton.chat_queue import PromptQueue
from test_chat_browser import chat_server, chromium, pytestmark as browser_only  # noqa: F401

SAVED = """key => { const kept = localStorage.getItem('baton-draft:chat:gemini:' + key); return kept ? JSON.parse(kept).v.text : ''; }"""


class Held:
    """The first answer to a request whose address ends in ``end``: made at once, given when the test says."""

    def __init__(self, page, end: str):
        self.page, self.route, self.answer = page, None, None
        page.route(lambda url: url.split("?")[0].endswith(end), self._hold)

    def _hold(self, route):
        if self.route is not None:
            route.continue_()
            return
        self.answer = route.fetch()
        self.route = route

    def wait(self) -> None:
        for _ in range(400):
            if self.answer is not None:
                return
            self.page.wait_for_timeout(25)
        raise AssertionError("the request was not made")

    def give(self) -> None:
        """Give it, and wait until the page has read it."""
        with self.page.expect_event("requestfinished", lambda request: request == self.route.request):
            self.route.fulfill(response=self.answer)
        self.page.evaluate("() => new Promise(done => requestAnimationFrame(() => setTimeout(done, 30)))")


@pytest.fixture
def opened(chromium, chat_server):  # noqa: F811
    browser, expect = chromium
    url, thread = chat_server
    context = browser.new_context(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    page = context.new_page()
    assert page.goto(f"{url}&thread={thread}").ok
    try:
        yield page, expect, thread
    finally:
        context.close()


def one_waits(page, expect) -> None:
    """A turn that asks for permission, and a message behind it."""
    box = page.locator("[data-text]")
    box.fill("run echo Preview ready")
    box.press("Control+Enter")
    expect(page.locator(".ag-perm-actions")).to_be_visible()
    box.fill("Also bump the retry count")
    box.press("Control+Enter")
    expect(page.locator(".cc-queue-item")).to_have_count(1)
    expect(box).to_have_value("")          # the queue is told by an event: until its answer is here too, the button is not "Stop"


@browser_only
def test_a_late_answer_to_stop_does_not_bring_back_what_was_sent(opened):
    page, expect, _ = opened
    one_waits(page, expect)
    stop = Held(page, "/cancel")
    page.locator("[data-send]").click()
    expect(page.locator(".cc-queue.is-held")).to_be_visible()       # told by the event; the answer is still to come
    stop.wait()
    page.locator(".cc-queue-now").click()
    expect(page.locator(".cc-queue")).to_be_hidden()
    stop.give()
    expect(page.locator(".cc-queue")).to_be_hidden()
    assert page.locator(".cc-queue-item").count() == 0
    expect(page.locator("[data-log]")).to_contain_text("Also bump the retry count (previous: run echo Preview ready")


@browser_only
def test_the_same_queue_told_twice_keeps_its_buttons(opened):
    """Drawn again, the button would go from under the pointer, and his click with it."""
    page, expect, _ = opened
    one_waits(page, expect)
    stop = Held(page, "/cancel")
    page.locator("[data-send]").click()
    expect(page.locator(".cc-queue.is-held")).to_be_visible()
    stop.wait()
    button = page.locator(".cc-queue-now").element_handle()
    button.focus()
    stop.give()
    assert button.evaluate("one => one.isConnected && document.activeElement === one")
    button.click()
    expect(page.locator(".cc-queue")).to_be_hidden()


@browser_only
def test_a_queue_action_that_fails_gives_the_buttons_back(opened):
    page, expect, _ = opened
    one_waits(page, expect)
    page.route("**/queue/*/remove", lambda route: route.fulfill(status=500, json={"detail": "no"}))
    page.locator(".cc-queue-actions button").last.click()
    expect(page.locator("[data-log]")).to_contain_text("no")
    expect(page.locator(".cc-queue-now")).to_be_enabled()


@browser_only
@pytest.mark.parametrize("busy", [False, True], ids=["a turn begins", "it waits in the queue"])
def test_what_he_writes_in_another_conversation_stays_when_the_message_of_the_first_lands(opened, busy):
    page, expect, thread = opened
    box = page.locator("[data-text]")
    if busy:
        box.fill("run echo Preview ready")
        box.press("Control+Enter")
        expect(page.locator(".ag-perm-actions")).to_be_visible()
    sent = Held(page, "/prompt")
    box.fill("Read the photo")
    box.press("Control+Enter")
    sent.wait()
    page.locator("[data-new]").first.dispatch_event("click")
    expect(box).to_have_value("")
    box.fill("Something else")
    sent.give()
    expect(box).to_have_value("Something else")
    assert page.evaluate(SAVED, thread) == ""                       # it went: it is no draft of the first any more


# --- the server ---------------------------------------------------------------------------------

def test_each_telling_of_the_queue_is_later_than_the_one_before():
    class Chat(PromptQueue):
        def __init__(self):
            from threading import Condition
            self.cond, self.busy, self.alive, self.events, self.told = Condition(), True, True, [], []
            self._queue_init()

        def emit(self, kind, **what):
            self.told.append(what)

    chat = Chat()
    for word in ("one", "two"):
        assert chat.submit(word) == "queued"
    chat.queue_remove(chat.queue[0]["id"])
    revs = [one["rev"] for one in chat.told] + [chat.queue_state()["rev"]]
    assert revs == sorted(set(revs)) and len(revs) == 4
