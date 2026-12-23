"""Opt-in rendered check of GN-115 (BATON_VISUAL_SMOKE=1): chat polish.

Delete with a five-second Undo, rename in place, fold long messages, a send button that says
whether it sends, queues or stops, and Quote. Both chats, desktop and phone.
"""
import os

import pytest

import test_chat_browser as visual
import test_local_queue_browser as local
from test_chat_browser import ARTIFACTS

chromium = visual.chromium
chat_server = visual.chat_server      # the agents chat, with a fake Gemini and one saved conversation
queue_server = local.queue_server     # the local chat, with a fake model server


def _from_menu(page, name):
    """An action of the only conversation in the list, from its menu (HX-10)."""
    row = page.locator(".thread-item")
    row.hover()
    row.locator(".thread-act").click()
    page.locator("#row-menu").get_by_role("menuitem", name=name, exact=True).click()

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

THREADS = "fetch('/api/chat-threads').then(r => r.json()).then(d => d.threads"


def _wait_threads(page, check, timeout=12000):
    """Polls the server's list of conversations until `check` (a JS expression on `threads`) holds."""
    script = ("fetch('/api/chat-threads').then(r => r.json())"
              f".then(d => {{ const threads = d.threads; return {check}; }})")
    waited = 0
    while not page.evaluate(script):
        assert waited < timeout, f"the conversations never matched: {check}"
        page.wait_for_timeout(200)
        waited += 200


LONG = "\n".join(f"log line {n}: something happened here" for n in range(1, 31))


def _context(browser, layout, theme="light"):
    phone = layout == "phone"
    return browser.new_context(viewport={"width": 360 if phone else 1280, "height": 740 if phone else 900},
                               is_mobile=phone, has_touch=phone, color_scheme=theme, reduced_motion="reduce")


def _open_history(page, layout):
    if layout == "phone":
        page.wait_for_load_state()                # after an Undo the page is a new one: its button does nothing until its scripts are here
        page.locator(".chat-topbar [data-sidebar-toggle]").click()


def _dialogs(page):
    seen = []
    page.on("dialog", lambda dialog: (seen.append(dialog.message), dialog.dismiss()))
    return seen


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_delete_waits_five_seconds_and_can_be_undone(chromium, chat_server, layout):
    browser, expect = chromium
    url, thread_id = chat_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        dialogs = _dialogs(page)
        assert page.goto(f"{url}&thread={thread_id}").ok
        _open_history(page, layout)
        item = page.locator(".thread-item")
        expect(item).to_have_count(1)

        _from_menu(page, "Delete")
        bar = page.locator("[data-notify]")
        expect(bar).to_be_visible()
        expect(bar).to_contain_text("deleted")
        expect(page.locator(".thread-item")).to_have_count(0)
        # Nothing was sent yet: the conversation is still on the server.
        assert page.evaluate(THREADS + ".length)") == 1
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"chat-undo-{layout}.png", animations="disabled")

        bar.get_by_role("button", name="Undo").click()
        expect(bar).to_have_count(0)
        expect(page).to_have_url(f"{url}&thread={thread_id}".replace("/chat?", "/chat?"), timeout=5000)
        _open_history(page, layout)
        expect(page.locator(".thread-item")).to_have_count(1)
        assert page.evaluate(THREADS + ".length)") == 1

        # Without Undo the delete goes through after five seconds.
        _from_menu(page, "Delete")
        expect(page.locator("[data-notify]")).to_be_visible()
        _wait_threads(page, "threads.length === 0")
        expect(page.locator("[data-notify]")).to_have_count(0)
        assert dialogs == []                      # no confirm() box
    finally:
        context.close()


def test_leaving_the_page_finishes_the_delete(chromium, chat_server):
    browser, expect = chromium
    url, thread_id = chat_server
    context = _context(browser, "desktop")
    try:
        page = context.new_page()
        assert page.goto(f"{url}&thread={thread_id}").ok
        _from_menu(page, "Delete")
        expect(page.locator("[data-notify]")).to_be_visible()
        other = context.new_page()
        assert other.goto(url).ok
        page.goto("about:blank")                  # leaving before the five seconds are up
        _wait_threads(other, "threads.length === 0", 5000)
    finally:
        context.close()


def test_leaving_with_the_service_worker_in_control_finishes_the_delete(chromium, chat_server):
    """In daily use every page is controlled by the worker; a request of a closing page died with it."""
    browser, expect = chromium
    url, thread_id = chat_server
    context = _context(browser, "desktop")
    try:
        page = context.new_page()
        assert page.goto(f"{url}&thread={thread_id}").ok
        page.wait_for_function("!!navigator.serviceWorker.controller")
        _from_menu(page, "Delete")
        expect(page.locator("[data-notify]")).to_be_visible()
        other = context.new_page()
        assert other.goto(url.split("/chat")[0] + "/notes").ok         # not a chat: it finishes nothing
        page.goto("about:blank")
        _wait_threads(other, "threads.length === 0", 3000)
    finally:
        context.close()


def test_a_delete_the_browser_dropped_is_finished_by_the_next_chat_page(chromium, chat_server):
    browser, expect = chromium
    url, thread_id = chat_server
    context = _context(browser, "desktop")
    try:
        page = context.new_page()
        assert page.goto(f"{url}&thread={thread_id}").ok
        page.route("**/api/chat-threads/*", lambda r: r.abort() if r.request.method == "DELETE" else r.continue_())
        _from_menu(page, "Delete")
        expect(page.locator("[data-notify]")).to_be_visible()
        page.evaluate("window.addEventListener('pagehide', e => e.stopImmediatePropagation(), true)")
        left = page.evaluate("localStorage.getItem('huo-chat-delete')")
        page.goto("about:blank")
        page.unroute("**/api/chat-threads/*")
        other = context.new_page()
        assert other.goto(url).ok
        other.evaluate("v => localStorage.setItem('huo-chat-delete', v)", left)
        assert other.reload().ok
        expect(other.locator(".thread-item")).to_have_count(0)
        _wait_threads(other, "threads.length === 0", 9000)
        other.wait_for_function("localStorage.getItem('huo-chat-delete') === null")
    finally:
        context.close()


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_rename_in_place_from_the_history_and_the_header(chromium, chat_server, layout):
    browser, expect = chromium
    url, thread_id = chat_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        dialogs = _dialogs(page)
        assert page.goto(f"{url}&thread={thread_id}").ok
        _open_history(page, layout)
        item = page.locator(".thread-item")
        _from_menu(page, "Rename")
        field = page.locator(".thread-item .rename-input")
        expect(field).to_be_focused()
        expect(field).to_have_value("Update the preview settings")
        field.fill("Cancelled name")
        field.press("Escape")                     # Esc leaves the name as it was
        expect(page.locator(".thread-item .rename-input")).to_have_count(0)
        expect(item.locator(".thread-title")).to_have_text("Update the preview settings")

        _from_menu(page, "Rename")
        field = page.locator(".thread-item .rename-input")
        field.fill("Preview timeout")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"chat-rename-{layout}.png", animations="disabled")
        field.press("Enter")
        expect(item.locator(".thread-title")).to_have_text("Preview timeout")
        expect(page.locator("[data-chat-title]")).to_have_text("Preview timeout")
        assert page.evaluate(THREADS + "[0].title)") == "Preview timeout"

        # The same from the header menu: the title itself becomes the field.
        if layout == "phone":
            page.keyboard.press("Escape")                         # close the drawer
        page.locator("[data-chat-menu] summary").click()
        page.locator("[data-thread-rename]").click()
        header_field = page.locator(".chat-topbar-main .rename-input")
        expect(header_field).to_be_focused()
        header_field.fill("Header name")
        header_field.press("Enter")
        expect(page.locator("[data-chat-title]")).to_have_text("Header name")
        _wait_threads(page, "threads[0].title === 'Header name'", 5000)
        assert dialogs == []                      # no prompt() box
    finally:
        context.close()


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_agents_chat_folds_a_long_message(chromium, chat_server, layout):
    browser, expect = chromium
    url, _ = chat_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        assert page.goto(url).ok
        composer = page.locator("[data-text]")
        composer.fill(LONG)
        composer.press("Control+Enter")
        body = page.locator(".msg-user .msg-body")
        expect(body).to_have_class("msg-body is-folded")
        assert page.evaluate("document.querySelector('.msg-user .msg-body').clientHeight") < 200
        fold = page.locator(".msg-user .msg-fold")
        expect(fold).to_have_text("Show more")
        expect(fold).to_have_attribute("aria-expanded", "false")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"chat-fold-{layout}.png", animations="disabled")
        fold.click()
        expect(body).not_to_have_class("msg-body is-folded")
        expect(fold).to_have_text("Show less")
        assert page.evaluate("document.querySelector('.msg-user .msg-body').clientHeight") > 400
    finally:
        context.close()


@pytest.mark.parametrize("layout", ["desktop", "phone"])
def test_local_chat_send_queue_stop_labels_fold_and_quote(chromium, queue_server, layout):
    browser, expect = chromium
    base, _ = queue_server
    context = _context(browser, layout)
    try:
        page = context.new_page()
        page.add_init_script("localStorage.setItem('baton-chat-agent', 'local');")
        assert page.goto(f"{base}/chat?agent=local").ok
        composer, send = page.locator("[data-text]"), page.locator("[data-send]")
        expect(send).to_have_attribute("data-mode", "send")
        expect(send).to_have_attribute("aria-label", "Enviar")

        # A short message: send. While it works: Stop, and with something written: Queue.
        composer.fill("slow one")
        composer.press("Control+Enter")
        expect(send).to_have_attribute("data-mode", "stop")
        expect(send).to_have_attribute("aria-label", "Parar")
        expect(send.locator(".cc-send-text")).to_be_visible()
        composer.fill("next thing")
        expect(send).to_have_attribute("data-mode", "queue")
        expect(send.locator(".cc-send-text")).to_have_text("En cola")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"chat-send-queue-{layout}.png", animations="disabled")
        composer.fill("")
        expect(send).to_have_attribute("data-mode", "stop")
        send.click()                                # stop
        expect(send).to_have_attribute("data-mode", "send", timeout=8000)

        # Quote: the answer goes into the composer as a Markdown quote.
        composer.fill("hello")
        composer.press("Control+Enter")
        answer = page.locator(".msg-assistant").last
        expect(answer.locator("[data-msg-copy]")).to_be_visible(timeout=8000)
        composer.fill("my thought")
        answer.get_by_role("button", name="Citar").click()
        expect(composer).to_have_value("my thought\n\n> answer to: hello\n\n")
        expect(composer).to_be_focused()

        # A long message folds in this chat too.
        composer.fill(LONG)
        composer.press("Control+Enter")
        long_message = page.locator(".msg-user").last
        expect(long_message.locator(".msg-body")).to_have_class("msg-body is-folded")
        expect(long_message.locator(".msg-fold")).to_have_text("Ver más")
    finally:
        context.close()
