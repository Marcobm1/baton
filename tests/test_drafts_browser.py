"""Opt-in browser checks for saved drafts (GN-107, BATON_VISUAL_SMOKE=1).

Typed text in the new-task form, the chat composer and the Town Hall forms is
kept in localStorage: saved, restored with a "Draft restored · Discard" line,
discarded, cleared on submit, never put over a prefilled form, gone after 7 days.
"""
import json
import os
import socket
import time
from threading import Thread

import pytest
import uvicorn

import test_chat_browser as visual
from test_queue import _task, _web

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium
chat_server = visual.chat_server

PREFIX = "baton-draft:"
KEYS = "Object.keys(localStorage).filter(k => k.startsWith('baton-draft:'))"


@pytest.fixture
def base_url(tmp_path, monkeypatch):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    finished = _task("old")
    finished.status, finished.summary = "done", "It worked."
    app.state.ctx.store.save_many([finished])
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as sock:
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)


@pytest.fixture
def page(chromium):
    browser, _ = chromium
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        yield context.new_page()
    finally:
        context.close()


def saved(page):
    return page.evaluate(KEYS)


def wait_saved(page, count=1):
    page.wait_for_function(f"{KEYS}.length === {count}")


def test_task_form_saves_restores_and_discards(chromium, base_url, page):
    _, expect = chromium
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    note = page.locator(".draft-note")
    expect(note).to_have_count(0)                               # nothing saved yet: no line
    page.fill("input[name=title]", "Fix the footer")
    page.fill("textarea[name=details]", "It overlaps on 360 px.")
    wait_saved(page)                                            # debounce: saved without leaving
    assert saved(page) == [PREFIX + "form:task-new"]

    page.reload()
    expect(page.locator("input[name=title]")).to_have_value("Fix the footer")
    expect(page.locator("textarea[name=details]")).to_have_value("It overlaps on 360 px.")
    expect(note).to_be_visible()
    expect(note).to_contain_text("Draft restored")

    note.get_by_role("button", name="Discard").click()
    expect(page.locator("input[name=title]")).to_have_value("")
    expect(page.locator("textarea[name=details]")).to_have_value("")
    expect(note).to_be_hidden()
    assert saved(page) == []
    page.reload()
    expect(page.locator("input[name=title]")).to_have_value("")
    expect(page.locator(".draft-note")).to_have_count(0)


def test_draft_is_flushed_when_the_page_goes_away(chromium, base_url, page):
    _, expect = chromium
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    page.fill("input[name=title]", "Typed and gone in a blink")
    page.goto(f"{base_url}/tasks")                              # leaves before the 400 ms debounce
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    expect(page.locator("input[name=title]")).to_have_value("Typed and gone in a blink")


def test_task_form_clears_on_submit_and_keeps_a_failed_one(chromium, base_url, page):
    _, expect = chromium
    # The real task would start an agent; only the answer to the POST matters here.
    answer = {"to": "/tasks"}
    page.route("**/tasks", lambda route: route.fulfill(status=303, headers={"location": answer["to"]})
               if route.request.method == "POST" else route.continue_())
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    page.fill("input[name=title]", "Will be sent")
    wait_saved(page)

    # Failed: the server sends the owner back to the form with ?error=; the text is still there.
    answer["to"] = "/tasks/new?repo=x/demo&error=Nope"
    page.locator("button[type=submit]").click()
    page.wait_for_url(lambda url: "error=Nope" in url)
    expect(page.locator("input[name=title]")).to_have_value("Will be sent")
    expect(page.locator(".draft-note")).to_be_visible()

    # Worked: the next page is not the form, so the submitted draft is dropped.
    answer["to"] = "/tasks"
    page.locator("button[type=submit]").click()
    page.wait_for_url(f"{base_url}/tasks")
    assert saved(page) == []
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    expect(page.locator("input[name=title]")).to_have_value("")


@pytest.mark.parametrize("query", ["title=From+the+map", "details=Some+details", "followup=old"])
def test_prefilled_form_is_never_overwritten(chromium, base_url, page, query):
    _, expect = chromium
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    page.fill("input[name=title]", "My own draft")
    wait_saved(page)

    page.goto(f"{base_url}/tasks/new?repo=x/demo&{query}")
    expect(page.locator(".draft-note")).to_have_count(0)
    assert page.input_value("input[name=title]") != "My own draft"
    page.fill("input[name=title]", "Edited the prefill")
    page.wait_for_timeout(700)                                  # longer than the debounce
    page.goto(f"{base_url}/tasks/new?repo=x/demo")              # the saved draft is untouched
    expect(page.locator("input[name=title]")).to_have_value("My own draft")


def test_old_drafts_expire(chromium, base_url, page):
    _, expect = chromium
    page.goto(f"{base_url}/tasks/new?repo=x/demo")
    stale = json.dumps({"t": int((time.time() - 8 * 86400) * 1000), "v": {"title": "Ancient", "details": ""}})
    page.evaluate("s => localStorage.setItem('baton-draft:form:task-new', s)", stale)
    page.reload()
    expect(page.locator("input[name=title]")).to_have_value("")
    expect(page.locator(".draft-note")).to_have_count(0)
    assert saved(page) == []

    fresh = json.dumps({"t": int((time.time() - 6 * 86400) * 1000), "v": {"title": "Six days old", "details": ""}})
    page.evaluate("s => localStorage.setItem('baton-draft:form:task-new', s)", fresh)
    page.reload()
    expect(page.locator("input[name=title]")).to_have_value("Six days old")


def test_town_hall_forms_keep_their_text(chromium, base_url, page):
    _, expect = chromium
    page.goto(f"{base_url}/townhall")
    page.locator('[data-open-details="th-sched-new"]').click()  # with none yet, its form opens from its button
    page.fill("#th-topic", "Should Huo keep drafts?")
    page.fill("#sc-name", "Weekly")
    page.fill("#sc-topic", "Weekly check")
    wait_saved(page, 2)
    page.reload()
    expect(page.locator("#th-topic")).to_have_value("Should Huo keep drafts?")
    expect(page.locator("#sc-name")).to_have_value("Weekly")
    expect(page.locator("#sc-topic")).to_have_value("Weekly check")
    expect(page.locator(".draft-note")).to_have_count(2)
    page.locator(".draft-note").first.get_by_role("button", name="Discard").click()
    expect(page.locator("#th-topic")).to_have_value("")
    expect(page.locator("#sc-name")).to_have_value("Weekly")    # the other form is its own draft


def test_chat_draft_follows_the_conversation(chromium, chat_server, page):
    _, expect = chromium
    url, thread_id = chat_server
    page.goto(url)
    composer = page.locator("[data-text]")
    expect(page.locator(".draft-note")).to_have_count(0)
    composer.fill("A note for a new chat")
    wait_saved(page)
    assert saved(page) == [PREFIX + "chat:gemini:new"]

    page.goto(f"{url}&thread={thread_id}")                      # another conversation: its own text
    expect(composer).to_have_value("")
    composer.fill("A note for the saved thread")
    page.goto(url)                                              # flushed by pagehide, not the timer
    expect(composer).to_have_value("A note for a new chat")
    expect(page.locator(".draft-note")).to_contain_text("Draft restored")
    assert sorted(saved(page)) == sorted([PREFIX + "chat:gemini:" + thread_id, PREFIX + "chat:gemini:new"])

    page.locator(".draft-note").get_by_role("button", name="Discard").click()
    expect(composer).to_have_value("")
    assert saved(page) == [PREFIX + "chat:gemini:" + thread_id]
    page.goto(f"{url}&thread={thread_id}")
    expect(composer).to_have_value("A note for the saved thread")

    composer.press("Enter")                                     # sending clears the draft
    expect(page.locator(".ag-perm-actions, .msg-user").first).to_be_visible()
    expect(composer).to_have_value("")
    page.wait_for_function(f"{KEYS}.length === 0")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_restored_note_on_a_phone(chromium, base_url, theme):
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True,
                                  color_scheme=theme)
    try:
        page = context.new_page()
        page.goto(f"{base_url}/tasks/new?repo=x/demo")
        page.fill("input[name=title]", "Phone draft")
        wait_saved(page)
        page.reload()
        note = page.locator(".draft-note")
        expect(note).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert note.get_by_role("button", name="Discard").bounding_box()["height"] >= 32
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / f"draft-restored-360-{theme}.png", animations="disabled")
    finally:
        context.close()
