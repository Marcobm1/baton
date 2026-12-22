"""HX-90: what an agent's command printed, made taller or shorter; and the new keys of the open conversation."""

from __future__ import annotations

import re

import pytest

from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401
from test_hx23_terminal import _app

from baton import web

LONG = "\n".join(f"line {i} of what the command printed" for i in range(120))


@pytest.fixture
def huo(tmp_path, monkeypatch):
    # The conversation is of an agent that is there, whatever this computer has installed.
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: {"gpt-6.2-astra": {"label": "Astra", "efforts": ["high"]}} if agent == "codex" else {})
    app = _app(tmp_path, monkeypatch)
    history = app.state.ctx.chat_history
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch", folder_label="scratch", title="Uno")["id"]
    history.append_message(tid, "user", "run it")
    history.append_message(tid, "assistant", "Done.", tools=[
        {"id": "t1", "kind": "execute", "title": "npm test", "status": "completed", "output": LONG},
        {"id": "t2", "kind": "execute", "title": "git status", "status": "completed", "output": "clean"}])
    with chat_site(app) as base:
        yield app, f"{base}/chat?agent=codex&thread={tid}", tid


@pytest.fixture(params=[1280, 390])
def page(request, chromium):  # noqa: F811
    browser, _ = chromium
    context = browser.new_context(viewport={"width": request.param, "height": 800}, has_touch=request.param < 500, permissions=["clipboard-read", "clipboard-write"], reduced_motion="reduce")
    tab = context.new_page()
    tab.faults, tab.wide = [], request.param > 500
    tab.set_default_timeout(8000)
    tab.on("pageerror", lambda e: tab.faults.append(str(e)))
    yield tab
    context.close()


def test_what_a_command_printed_is_made_taller_and_shorter(chromium, huo, page):  # noqa: F811
    expect = chromium[1]
    page.goto(huo[1])
    page.locator(".ag-turn-fold").click()
    page.locator(".ag-tool summary").filter(has_text="git status").click()
    expect(page.locator(".ag-tool", has_text="git status").locator(".grip")).to_have_count(0)          # one line needs none
    page.locator(".ag-tool summary").filter(has_text="npm test").click()
    out, grip = page.locator(".ag-block pre").filter(has_text="line 1 of"), page.get_by_role("separator", name="Taller or shorter")
    tall = lambda: out.evaluate("el => el.offsetHeight")  # noqa: E731
    grip.hover()                                                                # it is there and the page has stopped moving
    first = tall()
    box = grip.bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 5)
    page.mouse.down()
    page.mouse.move(box["x"] + 20, box["y"] - 95)
    page.mouse.up()
    assert abs(first - 100 - tall()) <= 1
    page.mouse.move(box["x"] + 20, box["y"] + 200)                              # let go: it does not follow any more
    assert abs(first - 100 - tall()) <= 1
    grip.focus()
    page.keyboard.press("ArrowDown")
    assert abs(first - 68 - tall()) <= 1
    expect(grip).to_have_attribute("aria-valuenow", str(tall()))
    page.keyboard.press("Home")
    assert tall() == 48
    page.keyboard.press("ArrowUp")
    assert tall() == 48
    page.keyboard.press("End")
    assert tall() == 640                                                        # as much as the window lets it
    grip.dblclick()
    assert tall() == first and page.faults == []


def test_the_new_keys_of_the_open_conversation(chromium, huo, page, monkeypatch):  # noqa: F811
    expect = chromium[1]
    app, address, tid = huo
    app.state.ctx.namer.runner = lambda entry, text, **more: "Tests of the preview"
    pulls = [None]
    page.route("**/api/workbench/git?*", lambda route: route.fulfill(json={"git": False, "pull": pulls[0]}))
    page.goto(address)
    page.locator(".msg-user").wait_for()
    page.wait_for_function("window.HuoRow")
    copied = lambda: page.evaluate("navigator.clipboard.readText()")  # noqa: E731
    page.keyboard.press("Alt+Shift+KeyC")
    expect(page.locator(".notify").last).to_contain_text("Copied")
    assert copied() == str(app.state.ctx.agent_chats.scratch if hasattr(app.state.ctx.agent_chats, "scratch") else app.state.ctx.settings.chat_scratch)
    page.keyboard.press("Alt+Shift+KeyK")
    expect(page.locator(".notify").last).to_contain_text("no open pull request")
    pulls[0] = {"number": 41, "url": "https://github.com/u/repo/pull/41"}
    page.keyboard.press("Alt+Shift+KeyK")
    page.wait_for_function("navigator.clipboard.readText().then(t => t === '#41')")
    with page.expect_popup() as popup:
        page.keyboard.press("Alt+Shift+KeyO")
    assert tid in popup.value.url
    popup.value.close()
    page.bring_to_front()
    page.keyboard.press("Shift+F2")
    expect(page.locator("[data-chat-title]")).to_have_text("Tests of the preview")
    assert re.sub(r"\s+", " ", app.state.ctx.chat_history.get_thread(tid)["title"]) == "Tests of the preview" and page.faults == []
    page.keyboard.press("Control+/")
    said = {row.locator("dt").text_content(): "+".join(row.locator("kbd").all_text_contents()) for row in page.locator(".keys-dialog dl > div").all()}
    assert {said[k] for k in ("Another name, by the model", "Open it in its own window", "Copy where its folder is", "Copy the number of its pull request")} == {"Shift+F2", "Alt+Shift+O", "Alt+Shift+C", "Alt+Shift+K"}
