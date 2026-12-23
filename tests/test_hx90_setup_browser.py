"""HX-90: the card of a copy being prepared, in the page, with a pretend agent and real shells."""

from __future__ import annotations

import re
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from baton import chat_copies, project_commands
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401
from test_chat_mode_switch import FAKE_ACP
from test_hx21_git_actions import his  # noqa: F401
from test_hx23_terminal import _app
from test_hx90_rules import NAME, repo  # noqa: F401
from test_hx90_setup import _py

PICK = "v => { const s = document.querySelector('[data-oc-folder]'); s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }"
HOST = "() => { const r = document.querySelector('[data-mode][value=host]'); r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); }"
WAITS = """import pathlib, sys, time
here = pathlib.Path(__file__).with_suffix("")
print("looking for what is missing", flush=True)
while not here.with_suffix(".go").exists():
    time.sleep(.05)
code = int(here.with_suffix(".go").read_text() or 0)
print("nothing is missing" if not code else "one thing cannot be found", flush=True)
sys.exit(code)
"""


class Program:
    """A command that waits until the test says how it ends."""

    def __init__(self, folder, name):
        self.line, self.go = _py(folder, name, WAITS), folder / f"{name}.go"

    def end(self, code=0):
        self.go.with_suffix(".part").write_text(str(code))
        self.go.with_suffix(".part").replace(self.go)


@pytest.fixture
def desk(repo, tmp_path, monkeypatch):  # noqa: F811
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    ctx = app.state.ctx
    ctx.runner.repos.overrides[NAME], ctx.agent_chats.command = repo, lambda: [sys.executable, str(FAKE_ACP)]
    data = ctx.settings.data_dir

    def save(name, **more):
        program = Program(tmp_path, name.lower())
        project_commands.save(data, NAME, name, program.line, on_copy=True, more=more)
        return program
    yield SimpleNamespace(app=app, ctx=ctx, save=save, copies=lambda: chat_copies.every(data))
    ctx.terminals.close_all()


@pytest.fixture(params=[1280, 390])
def page(request, chromium, desk):  # noqa: F811
    browser, expect = chromium
    width = request.param
    with chat_site(desk.app) as base:
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
        page, faults = context.new_page(), []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
        page.locator("input[type=password]").fill("k-1")
        page.keyboard.press("Enter")
        page.wait_for_url("**/chat?agent=opencode")
        page.expect, page.card, page.row = expect, page.locator(".setup-card"), lambda n: page.locator(".setup-stage").nth(n)
        page.evaluate(PICK, NAME)
        page.get_by_role("radio", name="A copy apart").check()
        page.evaluate(HOST)
        page.locator("[data-form] textarea").fill("hello there")
        page.locator("[data-send]").click()
        yield page
        assert faults == [] and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        context.close()


@pytest.fixture
def install(desk):
    return desk.save("Install", waits=True)


@pytest.fixture
def server(desk, install):
    return desk.save("Server")


def test_the_agent_waits_for_one_command_and_not_for_the_other(install, server, page, desk):
    expect, card = page.expect, page.card
    expect(page.row(1)).to_have_attribute("data-state", "going")
    expect(page.row(1)).to_contain_text("The agent waits for this one")
    expect(page.row(1).locator(".setup-out")).to_contain_text("looking for what is missing")
    expect(page.row(2)).to_have_attribute("data-state", "wait")
    assert desk.ctx.agent_chats.open_chats() == []
    copy, = desk.copies()
    expect(page.locator("[data-oc-folder]")).to_have_value(copy["key"])
    if page.viewport_size["width"] > 500:                                     # on a phone it covers the conversation
        page.row(1).get_by_role("button", name="See its terminal: Install").click()
        expect(page.locator(".wb-term-bar .wb-tab-name")).to_have_text("Install")
    install.end()
    expect(page.locator(".msg-assistant").first).to_be_visible(timeout=15000)
    expect(card).to_have_class(re.compile("is-folded"))                       # it is out of the way
    expect(card.locator(".setup-head")).to_contain_text("Preparing the copy")     # the other one goes on
    server.end()
    expect(card.locator(".setup-head")).to_contain_text("The copy is ready")
    card.locator(".setup-head").click()
    page.row(1).get_by_role("button", name="What it printed: Install").click()
    expect(page.row(1).locator(".setup-out.is-whole")).to_contain_text("nothing is missing")
    page.reload()
    expect(page.locator(".msg-assistant").first).to_be_visible()
    expect(page.card).to_have_count(0)                                        # all went well: nothing more to say


def test_a_failure_is_said_and_he_tries_again_or_starts_anyway(install, page, desk):
    expect, card = page.expect, page.card
    install.end(3)
    expect(card.locator(".setup-head")).to_contain_text("The copy is not ready")
    expect(page.row(1)).to_contain_text("It ended with code 3")
    expect(page.row(1).locator(".setup-out")).to_contain_text("one thing cannot be found")
    assert desk.ctx.agent_chats.open_chats() == [] and page.locator("[data-form] textarea").input_value() == "hello there"
    card.get_by_role("button", name="Try again").press("Enter")
    expect(page.row(1)).to_contain_text("It ended with code 3")
    card.get_by_role("button", name="Start without waiting").click()
    expect(page.locator(".msg-assistant").first).to_be_visible(timeout=15000)
    page.reload()
    expect(page.card.locator(".setup-stage").nth(1)).to_contain_text("It ended with code 3")      # still so, and still there
    page.card.get_by_role("button", name="Hide").click()
    expect(page.card).to_have_count(0)
    page.reload()
    expect(page.locator(".msg-assistant").first).to_be_visible()
    expect(page.card).to_have_count(0)


def test_he_cancels_and_nothing_is_left(install, page, desk):
    expect = page.expect
    expect(page.row(1)).to_have_attribute("data-state", "going")
    page.card.get_by_role("button", name="Cancel").click()
    expect(page.card).to_have_count(0)
    expect(page.locator(".notify")).to_contain_text("Your message is still in the box")
    expect(page.locator("[data-form] textarea")).to_have_value("hello there")
    expect(page.locator("[data-oc-folder]")).to_have_value(NAME)
    expect(page.locator("[data-empty]")).to_be_visible()
    expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")
    expect(page.get_by_role("radio", name="A copy apart")).to_be_checked()
    assert desk.copies() == [] and desk.ctx.agent_chats.open_chats() == [] and all(t.ended for t in desk.ctx.terminals._all.values())


def test_he_works_in_the_folder_itself(install, page, desk):
    expect = page.expect
    expect(page.row(1)).to_have_attribute("data-state", "going")
    page.card.get_by_role("button", name="Work in the folder itself").click()
    expect(page.locator(".msg-assistant").first).to_be_visible(timeout=15000)
    expect(page.card).to_have_count(0)
    expect(page.locator("[data-oc-folder]")).to_have_value(NAME)
    assert desk.copies() == [] and Path(desk.ctx.agent_chats.open_chats()[0].folder).name == "repo"




# ------------------------------------------------------------------ what else a saved command says

@pytest.mark.parametrize("width", [1280, 390])
def test_he_gives_a_command_its_icon_its_key_and_its_address(chromium, desk, width):  # noqa: F811
    browser, expect = chromium
    with socket.create_server(("127.0.0.1", 0)) as listens, chat_site(desk.app) as base:
        address = f"http://localhost:{listens.getsockname()[1]}/"
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
        try:
            page, faults = context.new_page(), []
            page.on("pageerror", lambda e: faults.append(str(e)))
            page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
            page.locator("input[type=password]").fill("k-1")
            page.keyboard.press("Enter")
            page.wait_for_url("**/chat?agent=opencode")
            page.evaluate(PICK, NAME)
            page.evaluate("() => { window.seen = []; document.addEventListener('huo:web', e => seen.push(e.detail)); }")
            if width < 500:
                page.locator("[data-chat-menu] summary").click()
                page.locator("[data-run-item]").click()
            else:
                page.locator("[data-run-toggle]").click()
            page.locator(".run-add").click()
            form = page.locator(".run-form")
            form.get_by_role("textbox", name="Name").fill("Dev")
            form.get_by_role("textbox", name="Command", exact=True).fill("echo it-runs")
            expect(form.get_by_role("checkbox", name="The agent waits until it ends")).to_be_hidden()
            form.get_by_role("checkbox", name="Run it when a copy is made").check()
            form.get_by_role("checkbox", name="The agent waits until it ends").check()
            form.locator("summary").click()
            form.get_by_role("radio", name="Tests").check()
            form.get_by_role("textbox", name="Address to open when it runs").fill(address)
            form.get_by_role("checkbox", name="Its own button at the top").check()
            key = form.locator("#run-key")
            key.click()
            page.keyboard.press("y")                                       # a letter alone is for writing
            expect(key).to_have_text("Press the keys…")
            page.keyboard.press("Control+k")
            form.get_by_role("button", name="Save").click()
            expect(page.locator(".notify")).to_contain_text("uses that key for something else")
            key.click()
            page.keyboard.press("Control+Shift+Y")
            expect(key).to_have_text("Ctrl+Shift+Y")
            form.get_by_role("button", name="Save").click()
            expect(page.locator(".run-row .run-name")).to_have_text(["Dev"])
            one, = project_commands.of(desk.ctx.settings.data_dir, NAME)
            assert {k: one[k] for k in ("on_copy", "waits", "icon", "key", "url", "main")} == {"on_copy": True, "waits": True, "icon": "flask", "key": "Ctrl+Shift+Y", "url": address, "main": True}
            expect(page.locator(".run-mark")).to_have_attribute("aria-label", "Runs when a copy is made. The agent waits for it")
            page.keyboard.press("Escape")
            if width > 500:
                expect(page.locator("[data-run-main]")).to_have_text("Dev")
                page.locator("[data-form] textarea").focus()
                page.keyboard.press("Control+Shift+Y")
            else:
                expect(page.locator("[data-run-main]")).to_be_hidden()
                page.locator("[data-chat-menu] summary").click()
                page.locator("[data-run-item]").click()
                page.locator(".run-go").click()
            page.wait_for_function("address => seen.includes(address)", arg=address)
            terminal, = desk.ctx.terminals.of(NAME)
            assert terminal.name == "Dev" and faults == [] and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        finally:
            context.close()
