"""HX-23: a real shell of this computer behind the chat's terminal (Windows and Linux in CI)."""

from __future__ import annotations

import ctypes
import dataclasses
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import psutil
import pytest

from baton import github, i18n, terminals, web
from baton.config import Settings
from baton.terminals import TerminalError, Terminals
from baton.web import create_app
from fastapi.testclient import TestClient
from test_chat_layout_browser import chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import MODELS

SUM = 'echo "hi-$(40+2)"' if os.name == "nt" else "echo hi-$((40+2))"      # its echo is not its answer
ENTER = "\r"


@pytest.fixture(autouse=True)
def _plain_shell(monkeypatch):
    """Huo runs these on his computer before an update: not with his PowerShell profile."""
    real = terminals.shells
    if os.name == "nt":
        monkeypatch.setattr(terminals, "shells", lambda: [
            dataclasses.replace(s, argv=(*s.argv, "-NoProfile")) if s.id in ("pwsh", "powershell") else s for s in real()])


def _until(what, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if found := what():
            return found
        time.sleep(.05)
    raise AssertionError("it did not happen")


def _quiet(terminal, seconds=1.0):
    """Wait for the prompt: PowerShell drops what is typed while it deals with a Ctrl+C."""
    last, since = terminal.end, time.time()
    while time.time() - since < seconds:
        time.sleep(.05)
        if terminal.end != last:
            last, since = terminal.end, time.time()


def _screen(terminal):
    return terminal.since(0, 0)[1]


@pytest.fixture
def every():
    found = Terminals()
    yield found
    found.close_all()


# ------------------------------------------------------------------ the shell

def test_a_shell_answers_keeps_what_it_said_and_says_how_it_ended(every, tmp_path):
    terminal = every.open("scratch", tmp_path)
    terminal.write(SUM + ENTER)
    _until(lambda: "hi-42" in _screen(terminal))
    _until(lambda: tmp_path.name in _screen(terminal) or os.name != "nt")
    start, text, ended = terminal.since(terminal.end - 5, 0)                   # a page that comes back
    assert (start, len(text), ended) == (terminal.end - 5, 5, False)
    terminal.resize(60, 20)
    terminal.write("exit 3" + ENTER)
    _until(lambda: terminal.ended)
    assert _until(lambda: terminal.code) == 3 and "hi-42" in _screen(terminal)
    with pytest.raises(TerminalError, match="term_ended"):
        terminal.write("x")
    assert every.of("scratch") == [terminal] and every.of("other") == []


def test_ctrl_c_stops_a_program_and_closing_stops_all_it_started(every, tmp_path):
    if os.name == "nt":                          # as in a Huo that a service or a background shell started
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, True)
    script = tmp_path / "wait.py"
    script.write_text("import os, time\nprint('pid', os.getpid(), 'end', flush=True)\ntime.sleep(300)\n", encoding="utf-8")
    run = f'{"& " if os.name == "nt" else ""}"{sys.executable}" "{script}"'
    terminal = every.open("scratch", tmp_path)

    def pid_after(position):
        def found():
            said = terminal.since(position, 0)[1].split("pid ")
            return int(said[-1].split()[0]) if len(said) > 1 and " end" in said[-1] else 0
        return found

    terminal.write(run + ENTER)
    first = _until(pid_after(0))
    terminal.write("\x03")
    _until(lambda: not psutil.pid_exists(first))
    if os.name == "nt":                          # what the program says as it stops can take longer than a quiet second: the prompt comes after it
        _until(lambda: "PS " in _screen(terminal).partition("KeyboardInterrupt")[2])
    _quiet(terminal)
    at = terminal.end
    terminal.write(run + ENTER)
    try:
        second = _until(pid_after(at))
    except AssertionError as exc:
        raise AssertionError(repr(_screen(terminal)[-1500:])) from exc
    assert not terminal.ended and every.in_use()
    every.close(terminal.id)
    _until(lambda: not psutil.pid_exists(second))
    assert not every.in_use() and every.of("scratch") == []
    with pytest.raises(TerminalError, match="term_gone"):
        every.get(terminal.id)


def test_the_shell_does_not_get_huo_s_keys(every, tmp_path, monkeypatch):
    monkeypatch.setenv("BATON_ACCESS_KEY", "secret-of-huo")
    monkeypatch.setenv("GITHUB_TOKEN", "secret-of-huo")
    env = terminals.environment()
    assert "secret-of-huo" not in env.values() and env["TERM"] == "xterm-256color" and "VIRTUAL_ENV" not in env


class FakePty:
    """Prints what it is told to and never ends by itself."""

    def __init__(self, *_):
        self.pid, self.out, self.over = 2**22 + 7, ["a" * 600_000, "b" * 600_000, "c"], False

    def read(self):
        return self.out.pop(0) if self.out else (None if self.over else "")

    def write(self, text):
        time.sleep(30)

    def exit_code(self):
        return 0 if self.over else None

    def done(self):
        self.over = True

    def free(self):
        pass

    resize = write


def test_the_limits(tmp_path, monkeypatch):
    every = Terminals(FakePty)
    terminal = every.open("scratch", tmp_path)
    _until(lambda: terminal.end == 1_200_001)
    start, text, _ = terminal.since(10, 0)                                     # the oldest was let go
    assert start == 600_000 and len(text) == 600_001
    with pytest.raises(TerminalError, match="term_input"):
        terminal.write("x" * (terminals.MAX_WRITE + 1))
    with pytest.raises(TerminalError, match="term_input"):
        terminal.resize("80", 20)
    with pytest.raises(TerminalError, match="term_full"):                      # nobody reads: it says so, never hangs
        for _ in range(terminals.MAX_QUEUED + 2):
            terminal.write("x")
    assert [every.open("scratch", tmp_path).number for _ in range(7)] == list(range(2, 9))
    with pytest.raises(TerminalError, match="term_many"):
        every.open("other", tmp_path)
    every.close_all()


# ------------------------------------------------------------------ routes

def _app(tmp_path, monkeypatch, **settings):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return create_app(Settings(data_dir=tmp_path / "data", lang="en", self_update=False, chat_scratch=str(scratch),
                               **settings))


def _sign_in(client):
    page = client.get("/login").text
    token = page.split('name="csrf" value="')[1].split('"')[0]
    assert client.post("/login", data={"key": "k-1", "csrf": token}, follow_redirects=False).status_code == 303
    return {"X-Baton-CSRF": client.get("/chat?agent=opencode").text.split('data-csrf="')[1].split('"')[0]}


@pytest.mark.parametrize("settings", [{}, {"access_key": "k-1", "terminal": False}])
def test_no_terminal_without_an_access_key_or_when_he_turns_it_off(tmp_path, monkeypatch, settings):
    with TestClient(_app(tmp_path, monkeypatch, **settings)) as client:
        headers = _sign_in(client) if settings else {}
        assert "data-terminal-toggle" not in client.get("/chat?agent=opencode").text
        assert client.get("/api/terminals", params={"folder": "scratch"}).status_code == 404
        assert client.post("/api/terminals", json={"folder": "scratch"}, headers=headers).status_code == 404


def test_the_routes_are_for_his_session_and_stream_from_where_the_page_was(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    with TestClient(app) as client:
        assert client.get("/api/terminals", params={"folder": "scratch"}).status_code == 401
        headers = _sign_in(client)
        assert "data-terminal-toggle" in client.get("/chat?agent=opencode").text
        assert client.post("/api/terminals", json={"folder": "scratch"}).status_code == 403          # no click of his
        assert client.post("/api/terminals", json={"folder": str(tmp_path)}, headers=headers).status_code == 404
        info = client.post("/api/terminals", json={"folder": "scratch", "cols": 90, "rows": 20}, headers=headers).json()
        path = f"/api/terminals/{info['id']}"
        assert client.post(path + "/input", json={"text": SUM + ENTER}, headers=headers).status_code == 200
        assert client.post(path + "/input", json={"text": 5}, headers=headers).status_code == 400
        assert client.post(path + "/input", json={"text": "x"}).status_code == 403
        terminal = app.state.ctx.terminals.get(info["id"])
        _until(lambda: "hi-42" in _screen(terminal))
        assert client.post(path + "/size", json={"cols": 70, "rows": 20}, headers=headers).status_code == 200
        terminal.write("exit" + ENTER)
        _until(lambda: terminal.ended and terminal.code is not None)
        listen = lambda at: client.get("/api/terminals/events", params={"of": f"{info['id']}:{at}"})  # noqa: E731
        body = listen(3).text                                                  # it ended, so the stream does too
        events = [e for e in body.split("\n\n") if e]
        first = json.loads(events[0].split("data: ")[1])
        assert first["old"] and not first["reset"] and "hi-42" in first["text"]
        assert events[0].startswith(f"id: {info['id']}:{terminal.end}\n") and events[-1].startswith("event: end")
        far = listen(10**9).text
        assert json.loads(far.split("data: ")[1].split("\n")[0])["reset"]
        assert client.get("/api/terminals", params={"folder": "scratch"}).json()["terminals"][0]["ended"]
        assert client.post(path + "/close", json={}, headers=headers).status_code == 200
        assert listen(0).text == f'event: end\ndata: {{"id": "{info["id"]}", "code": null}}\n\n'


def test_an_update_of_huo_waits_while_he_types(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.terminals, "in_use", lambda: True)
    guards = ctx.runner._update_guards
    assert any(getattr(g, "__self__", None) is ctx.terminals for g in guards)


def test_xterm_is_the_published_file_and_the_texts_match():
    static = Path(web.__file__).parent / "static"
    doc = (static.parents[1] / "docs/dependencies.md").read_text(encoding="utf-8")
    files = sorted(p for p in static.glob("xterm-*") if p.suffix != ".txt")
    assert len(files) == 5
    for file in files:
        # Git may give the files Windows' line ends; what was published has not.
        digest = hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        assert f"`{file.name}`" in doc and digest in doc, file.name
    for lang in ("en", "es"):
        texts = i18n.strings(lang)
        for key in ("off", "shell", "missing", "input", "ended", "full", "many", "gone", "no_shell"):
            assert texts["wb_err_term_" + key]


# ------------------------------------------------------------------ the page

@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_he_types_leaves_and_comes_back(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    from test_chat_layout_browser import chat_site
    browser, expect = chromium
    # A short prompt: bash repaints a wrapped one when the window changes size, over the line above it.
    monkeypatch.setenv("HOME", str(tmp_path))
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 820}, has_touch=width < 600, is_mobile=width < 600)
        page = context.new_page()
        page.set_default_timeout(30000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
            page.locator("input[type=password]").fill("k-1")
            page.keyboard.press("Enter")
            page.wait_for_url("**/chat?agent=opencode")
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            if width > 600:
                page.keyboard.press("Control+j")
            else:
                page.locator("[data-terminal-toggle]").click()
            rows = page.locator(".xterm-rows")
            expect(rows).to_be_visible()
            page.wait_for_function("document.activeElement?.classList.contains('xterm-helper-textarea')")
            page.keyboard.type(SUM)
            page.keyboard.press("Enter")
            expect(rows).to_contain_text("hi-42")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            # The last column is inside: the margin counts when the width is turned into columns.
            assert page.evaluate("document.querySelector('.xterm-screen').getBoundingClientRect().right"
                                 " <= document.querySelector('.wb-term').getBoundingClientRect().right")
            if width < 600:
                page.locator(".wb-key", has_text="^C").tap()
                expect(rows).to_contain_text("^C" if os.name != "nt" else "hi-42")
            page.goto(base + "/chat?agent=opencode")
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            if width < 600:
                page.locator("[data-terminal-toggle]").click()
            expect(page.locator(".xterm-rows")).to_contain_text("hi-42")       # the same shell, still there
            assert len(app.state.ctx.terminals.of("scratch")) == 1
            page.locator(".wb-term-bar .wb-tab .wb-icon").click()
            _until(lambda: not app.state.ctx.terminals.of("scratch"))
            assert not errors
        finally:
            context.close()
