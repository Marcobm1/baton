"""HX-71: the terminal: search, several together, what is pasted, the phone's keys, the shell, its name."""

from __future__ import annotations

import json
import os
import re
import time

import pytest

from baton import own_settings, terminals
from baton.terminals import TerminalError, Terminals
from fastapi.testclient import TestClient
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_hx23_terminal import ENTER, SUM, FakePty, _app, _plain_shell, _screen, _sign_in, _until  # noqa: F401


# ------------------------------------------------------------------ the shell

def test_the_shells_of_windows_are_a_fixed_list_and_only_those_that_are_there(tmp_path, monkeypatch):
    for name, value in {"SystemRoot": "win", "ProgramFiles": "pf", "ProgramFiles(x86)": "x86", "LOCALAPPDATA": "local"}.items():
        monkeypatch.setenv(name, str(tmp_path / value))
    monkeypatch.setattr(terminals.shutil, "which", lambda name: None)
    assert terminals._windows_shells() == []
    put = {"pwsh": "pf/PowerShell/7/pwsh.exe", "powershell": "win/System32/WindowsPowerShell/v1.0/powershell.exe", "cmd": "win/System32/cmd.exe",
           "gitbash": "local/Programs/Git/bin/bash.exe"}
    for path in put.values():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("")
    found = terminals._windows_shells()
    assert {s.id: os.path.normpath(s.argv[0]) for s in found} == {k: os.path.normpath(tmp_path / v) for k, v in put.items()}
    assert [s.id for s in found] == ["pwsh", "powershell", "cmd", "gitbash"] and found[3].argv[1:] == ("--login", "-i")
    # Git somewhere else: beside the git.exe of the PATH.
    (tmp_path / put["gitbash"]).unlink()
    (tmp_path / "otro/bin").mkdir(parents=True)
    (tmp_path / "otro/bin/bash.exe").write_text("")
    monkeypatch.setattr(terminals.shutil, "which", lambda name: str(tmp_path / "otro/cmd/git.exe") if name == "git.exe" else None)
    assert terminals._windows_shells()[-1].argv[0] == str(tmp_path / "otro/bin/bash.exe")
    monkeypatch.setattr(terminals, "shells", lambda: found[:2])
    assert terminals.shell().id == "pwsh" and terminals.shell("powershell").id == "powershell"
    for kind in ("cmd", "C:/evil.exe", "pwsh.exe"):
        with pytest.raises(TerminalError, match="term_no_shell"):
            terminals.shell(kind)
    assert {s.id for s in terminals.shells()} <= set(own_settings.SETTINGS["terminal_shell"].options)


def test_the_page_says_only_which_one_and_it_is_remembered(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    ctx, data = app.state.ctx, tmp_path / "data"
    opened = []
    monkeypatch.setattr(terminals, "shells", lambda: [terminals.Shell("bash", "bash", ("/x/bash", "-i")), terminals.Shell("fish", "fish", ("/x/fish",))])
    monkeypatch.setattr("baton.routes.terminals.shells", terminals.shells)

    class Fake(FakePty):
        def __init__(self, argv, *rest):
            super().__init__()
            opened.append(argv)

        def write(self, text):
            opened.append(text)

    monkeypatch.setattr(ctx.terminals, "_open", Fake)
    monkeypatch.setattr(terminals, "kill_tree", lambda pid: None)
    with TestClient(app) as client:
        headers = _sign_in(client)
        post = lambda path="", **body: client.post("/api/terminals" + path, json={"folder": "scratch", **body}, headers=headers)  # noqa: E731
        listed = client.get("/api/terminals", params={"folder": "scratch"}).json()
        assert listed["shells"] == [{"id": "bash", "name": "bash"}, {"id": "fish", "name": "fish"}] and listed["shell"] == "bash"
        for bad in ("/bin/evil", "bash -c x", "zsh"):
            assert post(shell=bad).status_code == 404
        assert opened == [] and own_settings.get(data, "terminal_shell") == "first"
        one = post(shell="fish").json()
        assert opened == [["/x/fish"]] and (one["shell"], one["name"]) == ("fish", "fish")
        assert post().json()["shell"] == "fish"                                            # the next one too
        monkeypatch.setattr(terminals, "shells", lambda: [terminals.Shell("bash", "bash", ("/x/bash",))])
        monkeypatch.setattr("baton.routes.terminals.shells", terminals.shells)
        assert post().json()["shell"] == "bash"                                            # it went away
        # Its name, and clearing it.
        path = f"/api/terminals/{one['id']}"
        assert client.post(path + "/name", json={"name": "x"}).status_code == client.post(path + "/clear", json={}).status_code == 403
        assert client.post(path + "/name", json={"name": " <b>ser\x07vidor</b> " + "x" * 90}, headers=headers).json()["title"] == ("<b>servidor</b> " + "x" * 90)[:60]
        assert client.post(path + "/name", json={"name": 3}, headers=headers).status_code == 400
        assert client.post(path + "/name", json={"name": ""}, headers=headers).json()["title"] == ""
        terminal = ctx.terminals.get(one["id"])
        _until(lambda: terminal.end == 1_200_001)
        assert client.post(path + "/clear", json={}, headers=headers).status_code == 200
        assert terminal.since(5, 0) == (terminal.end, "", False)                          # what it had said is gone, and where it is stays
        _until(lambda: "\x0c" in opened)
        assert client.post("/api/terminals/nope/clear", json={}, headers=headers).status_code == 404
    ctx.terminals.close_all()


def test_cmd_is_cleared_by_its_command_and_never_inside_a_program(tmp_path, monkeypatch):
    monkeypatch.setattr(terminals, "shells", lambda: [terminals.Shell("cmd", "cmd", ("cmd.exe",))])
    monkeypatch.setattr(terminals, "kill_tree", lambda pid: None)
    every, busy, said = Terminals(FakePty), [], []
    monkeypatch.setattr(terminals.psutil, "Process", lambda pid: type("P", (), {"children": lambda self: busy})())
    terminal = every.open("scratch", tmp_path)
    monkeypatch.setattr(terminal, "write", said.append)
    terminal.clear()
    busy.append("node")
    terminal.clear()
    assert said == ["\x1bcls\r"]
    every.close_all()


# ------------------------------------------------------------------ one stream for several

def test_one_stream_brings_what_several_print(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    every = app.state.ctx.terminals
    with TestClient(app) as client:
        assert client.get("/api/terminals/events", params={"of": "x:0"}).status_code == 401
        headers = _sign_in(client)
        ids = [client.post("/api/terminals", json={"folder": "scratch"}, headers=headers).json()["id"] for _ in range(2)]
        for id_ in ids:
            every.get(id_).write(SUM + ENTER)
            _until(lambda i=id_: "hi-42" in _screen(every.get(i)))
            every.get(id_).write("exit" + ENTER)
            _until(lambda i=id_: every.get(i).ended and every.get(i).code is not None)
        body = client.get("/api/terminals/events", params={"of": f"{ids[0]}:3,{ids[1]}:0,gone:7"}).text
        events = [dict(line.split(": ", 1) for line in e.split("\n")) for e in body.split("\n\n") if e]
        said = {json.loads(e["data"])["id"]: json.loads(e["data"]) for e in events if "event" not in e}
        ends = [json.loads(e["data"])["id"] for e in events if e.get("event") == "end"]
        assert set(said) == set(ids) and all("hi-42" in said[i]["text"] and said[i]["old"] and said[i]["at"] == every.get(i).end for i in ids)
        assert ends[0] == "gone" and sorted(ends[1:]) == sorted(ids)
        # A connection that comes back by itself says where it was in each.
        last = [e["id"] for e in events if "id" in e][-1]
        again = client.get("/api/terminals/events", params={"of": f"{ids[0]}:0"}, headers={"Last-Event-ID": last}).text
        assert "hi-42" not in again and again.count("event: end") == 2
        for bad in ("", "x", "x:-1", "x:a", ":3", ",".join(f"t{n}:0" for n in range(9))):
            assert client.get("/api/terminals/events", params={"of": bad}).status_code == 400
    every.close_all()


# ------------------------------------------------------------------ the page

def _open(browser, base, width):
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 600, is_mobile=width < 600)
    context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
    page = context.new_page()
    page.set_default_timeout(20000)
    page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
    page.locator("input[type=password]").fill("k-1")
    page.keyboard.press("Enter")
    page.wait_for_url("**/chat?agent=opencode")
    return context, page


def _here(page):
    page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")


FOCUSED = "document.activeElement?.classList.contains('xterm-helper-textarea')"


@browser_only
def test_the_split_shortcut_works_while_clear_is_still_on_the_way(chromium, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    every = app.state.ctx.terminals

    class Quiet(FakePty):
        def __init__(self, *_):
            super().__init__()
            self.out = ["first line\r\nnext line\r\n"]

        def write(self, *_):
            pass

        resize = write

    monkeypatch.setattr(every, "_open", Quiet)
    monkeypatch.setattr(terminals, "kill_tree", lambda pid: None)
    monkeypatch.setattr(terminals, "shells", lambda: [terminals.Shell("bash", "bash", ("/x/bash",))])
    monkeypatch.setattr("baton.routes.terminals.shells", terminals.shells)
    with chat_site(app) as base:
        context, page = _open(browser, base, 1440)
        pending = []
        page.route("**/api/terminals/*/clear", lambda route: pending.append(route))
        panes = page.locator(".wb-drawer .wb-pane:not([hidden])")
        try:
            _here(page)
            page.keyboard.press("Control+j")
            expect(panes.first).to_contain_text("first line")
            page.get_by_role("button", name="More of the terminal").click()
            with page.expect_request("**/api/terminals/*/clear"):
                page.get_by_role("menuitem", name="Clear").click()
            assert page.evaluate(FOCUSED)
            page.keyboard.press("Control+Shift+E")
            expect(panes).to_have_count(2)
            second = panes.nth(1).locator(".xterm-helper-textarea")
            expect(second).to_be_focused()
            pending[0].continue_()
            expect(panes.first).not_to_contain_text("first line")
            expect(second).to_be_focused()
        finally:
            context.close()
            every.close_all()


@pytest.mark.skipif(os.name == "nt", reason="types in bash")
@browser_only
def test_several_together_search_and_paste(chromium, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SHELL", "bash")
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    every = app.state.ctx.terminals
    with chat_site(app) as base:
        context, page = _open(browser, base, 1440)
        errors, streams = [], []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: streams.append(r.url) if "/api/terminals/events" in r.url else None)
        panes, bar = page.locator(".wb-drawer .wb-pane:not([hidden])"), page.locator(".wb-drawer .wb-term-bar")
        try:
            _here(page)
            page.keyboard.press("Control+j")
            page.wait_for_function(FOCUSED)
            # Before the first prompt the pty and Readline can both echo the
            # command. Keep the search token exclusively in the four results.
            expect(panes.first.locator(".xterm-rows")).to_contain_text(re.compile("[$#]"))
            page.keyboard.type("printf 'fila%s\\n' -1 -2 -3 -4\n")
            expect(panes.first).to_contain_text("fila-4")
            # Side by side: each one with its keys, and one stream for both.
            page.keyboard.press("Control+Shift+D")
            expect(panes).to_have_count(2)
            expect(panes.nth(1)).to_have_class("wb-pane is-now")
            page.wait_for_function(FOCUSED)
            expect(panes.nth(1).locator(".xterm-rows")).to_contain_text(re.compile("[$#]"))
            page.keyboard.type(SUM + "\n")
            expect(panes.nth(1)).to_contain_text("hi-42")
            assert "hi-42" not in panes.nth(0).inner_text()
            ids = [t.id for t in every.of("scratch")]
            assert all(i in streams[-1] for i in ids)
            page.keyboard.press("Control+Shift+ArrowLeft")
            expect(panes.nth(0)).to_have_class("wb-pane is-now")
            edge = page.get_by_role("separator", name="Space of each terminal")
            edge.focus()
            for _ in range(4):
                page.keyboard.press("ArrowRight")
            expect(edge).to_have_attribute("aria-valuenow", "70")
            wide = panes.nth(0).bounding_box()["width"] / panes.nth(1).bounding_box()["width"]
            assert 2.1 < wide < 2.6
            _until(lambda: page.evaluate("document.querySelector('.wb-pane.is-now .xterm-screen').getBoundingClientRect().right"
                                         " <= document.querySelector('.wb-pane.is-now').getBoundingClientRect().right"), 5)

            # Search: the newest first, and the count.
            panes.nth(0).locator(".xterm-screen").click()
            page.keyboard.press("Control+f")
            find = panes.nth(0).get_by_role("textbox", name="Find in the terminal")
            expect(find).to_be_focused()
            find.fill("fila-")
            count = panes.nth(0).get_by_role("status")
            expect(count).to_have_text("4/4")
            page.keyboard.press("Shift+Enter")
            expect(count).to_have_text("3/4")
            page.keyboard.press("Enter")
            page.keyboard.press("Enter")
            expect(count).to_have_text("1/4")
            find.fill("nada-de-esto")
            expect(count).to_have_text("Nothing")
            page.keyboard.press("Escape")
            expect(find).to_have_count(0)
            page.wait_for_function(FOCUSED)

            # Copy with a selection; what stops the program without one.
            page.keyboard.press("Control+Shift+A")
            page.keyboard.press("Control+c")
            page.wait_for_function("navigator.clipboard.readText().then(t => t.includes('fila-2') && !t.includes('^C'))")
            page.keyboard.type("sleep 60\n")
            page.keyboard.press("Control+c")
            expect(panes.nth(0)).to_contain_text("^C")

            # Several lines: as one text where the shell takes them so; elsewhere he is asked.
            paste = lambda text: (page.evaluate("t => navigator.clipboard.writeText(t)", text), page.keyboard.press("Control+v"))  # noqa: E731
            page.keyboard.type("bind 'set enable-bracketed-paste off'; PS1='> '\n")
            expect(panes.first.locator(".xterm-rows > div").filter(has_text=re.compile(r"^>\s*$"))).to_be_visible()
            paste("echo uno-$((1+1))\necho dos-$((1+1))\n")
            asks = panes.nth(0).get_by_role("alertdialog", name="Paste 2 lines?")
            expect(asks).to_contain_text("echo uno-$((1+1))")
            page.keyboard.press("Escape")
            expect(asks).to_have_count(0)
            assert "uno-" not in panes.nth(0).inner_text()
            paste("echo uno-$((1+1))\necho dos-$((1+1))\n")
            page.get_by_role("button", name="Paste", exact=True).click()
            expect(panes.nth(0)).to_contain_text("uno-2")
            page.keyboard.press("Enter")
            expect(panes.nth(0)).to_contain_text("dos-2")
            # A single line loses the trailing newline before reaching the shell.
            with page.expect_request(lambda r: r.url.endswith("/input") and "tres-" in (r.post_data or "")) as typed:
                paste("echo tres-$((1+2))\n")
            assert typed.value.post_data_json["text"] == "echo tres-$((1+2))"
            expect(panes.nth(0)).to_contain_text("echo tres-")
            assert "tres-3" not in panes.nth(0).inner_text()
            page.keyboard.press("Enter")
            expect(panes.nth(0)).to_contain_text("tres-3")

            # Its name and the size of the letters; all as it was after coming back.
            bar.locator(".wb-tab.is-active .wb-tab-name").dblclick()
            name = page.get_by_role("textbox", name="Name of the terminal")
            name.fill("<i>servidor</i>")
            name.press("Enter")
            expect(bar.get_by_role("tab").first).to_have_text("<i>servidor</i>")
            rows = every.get(ids[0]).title, panes.nth(0).locator(".xterm-rows > div").count()
            page.wait_for_function(FOCUSED)
            page.keyboard.press("Control++")
            page.keyboard.press("Control++")
            page.wait_for_function("n => document.querySelectorAll('.wb-pane.is-now .xterm-rows > div').length < n", arg=rows[1])
            assert rows[0] == "<i>servidor</i>" and page.evaluate("localStorage.getItem('huo-terminal-size')") == "15"
            page.goto(base + "/chat?agent=opencode")
            _here(page)
            expect(panes).to_have_count(2)
            expect(bar.locator(".wb-tab-group [role=tab]")).to_have_count(2)
            expect(panes.nth(0)).to_contain_text("tres-3")
            assert 2.1 < panes.nth(0).bounding_box()["width"] / panes.nth(1).bounding_box()["width"] < 2.6

            # Clear: what comes back later starts there too.
            bar.get_by_role("tab").first.click()
            bar.get_by_role("button", name="More of the terminal").click()
            page.get_by_role("menuitem", name="Clear").click()
            _until(lambda: "tres-3" not in panes.nth(0).inner_text() and "tres-3" not in _screen(every.get(ids[0])), 8)

            # Up to four; out of the split; ending one gives its place to the others.
            page.keyboard.press("Control+Shift+E")
            expect(panes).to_have_count(3)
            assert panes.nth(1).bounding_box()["y"] > panes.nth(0).bounding_box()["y"] + 20
            page.wait_for_function(FOCUSED)
            page.keyboard.press("Control+Shift+E")
            expect(panes).to_have_count(4)
            expect(bar.get_by_role("button", name="Split side by side")).to_be_disabled()
            bar.get_by_role("tab").first.click(button="right")
            page.get_by_role("menuitem", name="Take out of the split").click()
            expect(panes).to_have_count(1)
            bar.get_by_role("tab").nth(1).click()
            expect(panes).to_have_count(3)
            bar.get_by_role("button", name="End bash 3").click()
            expect(panes).to_have_count(2)
            _until(lambda: len([t for t in every.of("scratch") if not t.ended]) == 3)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and not errors
        finally:
            context.close()
            every.close_all()


@pytest.mark.skipif(os.name == "nt", reason="types in bash")
@browser_only
def test_on_a_phone_one_at_a_time_and_the_keys_it_has_not(chromium, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SHELL", "bash")
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    every = app.state.ctx.terminals
    with chat_site(app) as base:
        context, page = _open(browser, base, 390)
        try:
            _here(page)
            page.locator("[data-terminal-toggle]").click()
            panes = page.locator(".wb-pane:not([hidden])")
            page.wait_for_function(FOCUSED)
            expect(page.get_by_role("button", name="Split side by side")).to_have_count(0)
            key = lambda name: page.locator(".wb-key", has_text=name).first.tap()  # noqa: E731
            page.keyboard.type("cat -v\n")
            time.sleep(.4)
            key("Alt")
            page.keyboard.type("b")
            key("Ctrl")
            key("←")
            key("Home")
            page.keyboard.type("\n")
            expect(panes).to_contain_text("^[b^[[1;5D^[[H")
            key("Ctrl")
            expect(page.locator(".wb-key", has_text="Ctrl")).to_have_attribute("aria-pressed", "true")
            page.keyboard.type("c")
            expect(page.locator(".wb-key", has_text="Ctrl")).to_have_attribute("aria-pressed", "false")
            expect(panes).to_contain_text("^C")
            page.evaluate("navigator.clipboard.writeText('echo pegado-$((2+2))')")
            key("Paste")
            expect(panes).to_contain_text("echo pegado")
            page.keyboard.type("\n")
            expect(panes).to_contain_text("pegado-4")
            page.get_by_role("button", name="New terminal").click()
            expect(page.get_by_role("tab", name="bash 2")).to_have_attribute("aria-selected", "true")
            expect(panes).to_have_count(1)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            sizes = page.locator(".wb-term-bar button:visible, .wb-key:visible").evaluate_all("all => all.map(b => b.getBoundingClientRect().height)")
            assert min(sizes) >= 42
        finally:
            context.close()
            every.close_all()
