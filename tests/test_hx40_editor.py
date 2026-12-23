"""HX-40: the chat's folder, or a file of it, in his own editor; offered only on the computer that has it."""

from __future__ import annotations

import os
import re
import socket
from types import SimpleNamespace

import pytest

from baton import same_computer
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import env  # noqa: F401


def test_who_is_on_this_computer(monkeypatch):
    cards = {"eth": [SimpleNamespace(address=a) for a in ("192.168.1.5", "fe80::1%eth0", "00:11:22:33:44:55")], "tailscale0": [SimpleNamespace(address="100.64.0.7")]}
    monkeypatch.setattr(same_computer.psutil, "net_if_addrs", lambda: cards)
    monkeypatch.setattr(same_computer, "_known", (0.0, frozenset()))
    for client in ("127.0.0.1", "127.0.0.9", "::1", "::ffff:127.0.0.1", "192.168.1.5", "100.64.0.7", "fe80::1%wlan0"):
        assert same_computer.is_here(client), client
    for client in ("192.168.1.6", "100.64.0.8", "", "testclient", "00:11:22:33:44:55"):
        assert not same_computer.is_here(client), client
    # Tailscale Serve connects from this computer and says who asks: the last address is the one it wrote.
    assert not same_computer.is_here("127.0.0.1", "127.0.0.1, 100.64.0.8") and same_computer.is_here("127.0.0.1", "100.64.0.7")
    assert not same_computer.is_here("127.0.0.1", "nonsense") and not same_computer.is_here("100.64.0.8", "127.0.0.1")


def test_the_path_is_only_for_this_computer_and_inside_the_folder(env, monkeypatch):  # noqa: F811
    env["scratch"].mkdir(exist_ok=True)
    (env["scratch"] / "a.py").write_text("x", encoding="utf-8")
    ask = lambda **q: env["client"].get("/api/workbench/editor", params={"folder": "scratch", **q})  # noqa: E731
    assert ask().status_code == 404 and "chat-editor.js" not in env["client"].get("/chat?agent=opencode").text
    monkeypatch.setattr("baton.same_computer.is_here", lambda *a: True)
    assert "chat-editor.js" in env["client"].get("/chat?agent=opencode").text
    assert ask().json()["path"] == str(env["scratch"])
    assert os.path.samefile(ask(path="a.py").json()["path"], env["scratch"] / "a.py")
    assert ask(path="../secret").status_code in (400, 403) and ask(folder="nowhere").status_code == 404


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_opens_it_from_the_card_and_the_keyboard(chromium, env, width):  # noqa: F811
    browser, expect = chromium
    env["scratch"].mkdir(exist_ok=True)
    (env["scratch"] / "a #1.py").write_text("x\n", encoding="utf-8")
    with chat_site(env["app"]) as base:
        context = browser.new_context(viewport={"width": width, "height": 860})
        try:
            page = context.new_page()
            faults: list[str] = []
            page.on("pageerror", lambda e: faults.append(str(e)))
            page.add_init_script("window.went = []; const click = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () { /^[a-z-]+:\\/\\/file\\//.test(this.href) ? went.push(this.href) : click.call(this); };")
            page.goto(f"{base}/chat?agent=opencode")
            page.evaluate("() => { const s = document.querySelector('[data-oc-folder]'); s.value = 'scratch'; s.dispatchEvent(new Event('change', {bubbles: true})); }")
            went = lambda n: page.wait_for_function("n => went.length === n", arg=n) and page.evaluate("went.at(-1)")  # noqa: E731
            page.keyboard.press("Control+o")
            where = "vscode://file/" + str(env["scratch"]).replace("\\", "/").lstrip("/")
            assert went(1) == where
            page.evaluate("HuoEditor.open('a #1.py', 7)")
            assert went(2) == where + "/a%20%231.py:7"
            if width > 1000:
                page.locator("[data-card-toggle]").click()
                expect(page.locator(".tc-pair")).to_contain_text("Open in VS Code")
                page.get_by_role("button", name="Choose the editor").click()
                expect(page.get_by_role("menuitemradio", name="VS Code", exact=True)).to_have_attribute("aria-checked", "true")
                page.get_by_role("menuitemradio", name="Cursor").click()
                assert went(3) == where.replace("vscode:", "cursor:")
                expect(page.locator(".tc-pair")).to_contain_text("Open in Cursor")
                expect(page.get_by_role("button", name="Choose the editor")).to_be_focused()
                page.reload()
                expect(page.locator(".tc-pair")).to_contain_text("Open in Cursor")
                page.keyboard.press("Control+/")
                expect(page.locator(".keys-dialog")).to_contain_text(re.compile("Open in the editor.*Ctrl.*O"))
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
        finally:
            context.close()


def test_this_computers_own_name_counts():
    try:
        own = socket.gethostbyname(socket.gethostname())
    except OSError:
        pytest.skip("this computer does not know its own name")
    assert same_computer.is_here(own)
