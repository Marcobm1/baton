"""HX-24: a page of this computer, open in its own browser and used from another device."""

from __future__ import annotations

import base64
import http.server
import json
import os
import threading
import time
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor

import psutil
import pytest

from baton import web_view
from baton.web_view import WebError, WebViews
from fastapi.testclient import TestClient
from test_chat_layout_browser import chromium, pytestmark as browser_only  # noqa: F401
from test_hx23_terminal import _app, _sign_in

PAGE = """<!doctype html><meta charset=utf-8><title>Site</title><meta name=viewport content="width=device-width">
<style>body{margin:0;height:3000px}input,button,a{position:absolute;left:20px;width:200px;height:40px}</style>
<input id=i style="top:20px"><button style="top:80px" onclick="alert('hi '+i.value)">Say</button>
<a style="top:140px" target=_blank href="/other">other</a>"""


@pytest.fixture
def site():
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE.encode())

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1], seen
    server.shutdown()


@pytest.fixture
def browser_here(monkeypatch):
    """The computer's browser, or the one Playwright downloaded for the other tests."""
    if not web_view.find_browser():
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                path = p.chromium.executable_path
        except Exception as exc:
            pytest.skip(f"no browser on this computer ({type(exc).__name__})")
        if not os.path.isfile(path):
            pytest.skip("no browser on this computer")
        monkeypatch.setenv("BATON_BROWSER_BIN", path)


class Watch:
    """Reads a page as the route does."""

    def __init__(self, page):
        self.page, self.turn, self.frame, self.notes, self.data = page, 0, "", [], {}

    def until(self, what, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            self.turn, self.data = self.page.next(self.turn, .2)
            self.frame = self.data.get("frame") or self.frame
            if self.data["note"]:
                self.notes.append(self.data["note"])
            if what(self):
                return self
        raise AssertionError(f"it did not happen: {self.data.get('url')} {self.notes}")


# ------------------------------------------------------------------ without a browser

def test_what_he_writes_becomes_a_web_address():
    good = {"5173": "http://localhost:5173", "localhost:3000/x": "http://localhost:3000/x", "127.0.0.1:80": "http://127.0.0.1:80",
            "example.com": "https://example.com", "http://a.b/c?d=e": "http://a.b/c?d=e", "app.localhost:1": "http://app.localhost:1"}
    assert {k: web_view.address(k) for k in good} == good
    for bad in ("", "file:///etc/passwd", "javascript:alert(1)", "chrome://version", "http://", "a b", "http://u:p@host", None,
                "http://host:99999", "data:text/html,x"):
        with pytest.raises(WebError, match="web_address"):
            web_view.address(bad)


def test_the_servers_of_his_folder_come_first(tmp_path, monkeypatch):
    Address, Conn = namedtuple("Address", "ip port"), namedtuple("Conn", "laddr status pid")
    here, far = tmp_path / "repo", tmp_path / "far"
    names = {11: ("node", far), 12: ("python3.13", here / "web"), 13: ("sshd", here), 14: ("node.exe", here), 15: ("node", None)}

    class Process:
        def __init__(self, pid):
            if pid == 99:
                raise psutil.NoSuchProcess(pid)
            self.pid = pid

        def name(self):
            return names[self.pid][0]

        def cwd(self):
            if names[self.pid][1] is None:
                raise psutil.AccessDenied(self.pid)
            return str(names[self.pid][1])

    monkeypatch.setattr(web_view.psutil, "Process", Process)
    listen = psutil.CONN_LISTEN
    found = web_view.servers(here, connections=lambda: [
        Conn(Address("127.0.0.1", 3000), listen, 11), Conn(Address("::", 5173), listen, 12), Conn(Address("0.0.0.0", 22), listen, 13),
        Conn(Address("192.168.1.5", 8080), listen, 14), Conn(Address("127.0.0.1", 4000), listen, 15),
        Conn(Address("127.0.0.1", 5000), listen, 99), Conn(Address("127.0.0.1", 6000), "ESTABLISHED", 11),
        Conn(Address("127.0.0.1", 7000), listen, os.getpid())])
    assert [(s["port"], s["here"]) for s in found] == [(5173, True), (3000, False), (4000, False)]


def test_without_a_browser_it_says_so(monkeypatch, tmp_path):
    monkeypatch.setenv("BATON_BROWSER_BIN", str(tmp_path / "none"))
    with pytest.raises(WebError, match="web_missing"):
        WebViews().open("5173", 390, 800, 1, True)


# ------------------------------------------------------------------ what a visit leaves (HX-119)

class Answers:
    """A browser that says yes to everything, and whose events the test writes."""

    def __init__(self, argv, env):
        self.read, self.out = os.pipe()
        self.asked, self.write = os.pipe()
        self.pid = 2 ** 30                       # nobody's
        threading.Thread(target=self._answer, daemon=True).start()

    def _answer(self):
        rest = b""
        while data := os.read(self.asked, 65536):
            *whole, rest = (rest + data).split(b"\0")
            for raw in whole:
                self.say({"id": json.loads(raw)["id"], "result": {}})
        os.close(self.asked)
        os.close(self.out)

    def say(self, msg):
        os.write(self.out, json.dumps(msg).encode() + b"\0")

    def wait(self):
        pass


def test_an_event_that_fails_does_not_leave_the_visit_behind(monkeypatch):
    monkeypatch.setattr(web_view, "find_browser", lambda: "browser")
    monkeypatch.setattr(web_view, "WindowsProcess", Answers)
    monkeypatch.setattr(web_view, "PosixProcess", Answers)
    ended, seen = threading.Event(), threading.Event()
    browser = web_view.Browser(ended.set)

    def closed(method, params):
        raise WebError("web_ended", 410)         # what `send` says when it is being closed

    browser.listeners.update(closing=closed, odd=lambda method, params: params["not there"], fine=lambda method, params: seen.set())
    assert browser.profile.is_dir() and browser.profile.name.startswith(f"huo-web-{os.getpid()}-")
    for session in ("closing", "odd", "fine"):
        browser.proc.say({"method": "Page.frameStoppedLoading", "params": {}, "sessionId": session})
    assert seen.wait(20)
    browser.close()
    assert ended.wait(20)
    end = time.time() + 20
    while browser.profile.exists() and time.time() < end:
        time.sleep(.05)
    assert not browser.profile.exists()


def test_the_next_huo_deletes_what_one_that_was_ended_left(tmp_path):
    long_ago = time.time() - 2 * 86400
    names = {"mine": f"huo-web-{os.getpid()}-abcd1234", "ended": f"huo-web-{2 ** 29}-abcd1234", "reused": f"huo-web-{os.getpid()}-zzzz9999",
             "old": "huo-web-abcd1234", "new": "huo-web-wxyz_789", "other": "huo-web-notes.of.his", "else": "something"}
    for name in names.values():
        (tmp_path / name / "Default").mkdir(parents=True)
        (tmp_path / name / "Default" / "Cookies").write_text("x", encoding="utf-8")
    for old in ("reused", "old", "other", "else"):
        os.utime(tmp_path / names[old], (long_ago, long_ago))
    (tmp_path / "huo-web-afile123").write_text("x", encoding="utf-8")
    assert web_view.sweep(tmp_path) == 3
    left = {key for key, name in names.items() if (tmp_path / name).exists()}
    assert left == {"mine", "new", "other", "else"} and (tmp_path / "huo-web-afile123").exists()


# ------------------------------------------------------------------ the real one

def test_a_page_is_seen_and_used(browser_here, site):
    port, seen = site
    views = WebViews()
    try:
        page = views.open(str(port), 390, 700, 2, True)
        profile, pid = views._browser.profile, views._browser.proc.pid
        look = Watch(page).until(lambda w: w.frame and not w.data["loading"])
        assert base64.b64decode(look.frame)[:3] == b"\xff\xd8\xff" and look.data["url"] == f"http://localhost:{port}/"
        assert page.act({"do": "tap", "x": 60, "y": 40}) == {"typing": True}
        page.act({"do": "text", "text": "ñuu"})
        page.act({"do": "key", "key": "Backspace"})
        page.act({"do": "tap", "x": 60, "y": 100})
        look.until(lambda w: w.notes == ["hi ñu"])                             # an alert never blocks it
        page.act({"do": "tap", "x": 40, "y": 160})                             # a link to a new window stays here
        look.until(lambda w: w.data["url"].endswith("/other") and not w.data["loading"])
        page.act({"do": "back"})
        look.until(lambda w: w.data["url"].endswith(f"{port}/"))
        page.resize(1280, 800, 1, False)
        page.go("http://127.0.0.1:9/")
        look.until(lambda w: w.data["failed"] == "web_unreachable" and w.data["url"] == "http://127.0.0.1:9/")
        for bad in ({"do": "tap", "x": "1", "y": 2}, {"do": "key", "key": "F5"}, {"do": "eval"}, {"do": "text", "text": 5}, None):
            with pytest.raises(WebError, match="web_input"):
                page.act(bad)
        assert "/other" in seen
    finally:
        views.close_all()
    look.until(lambda w: w.data["closed"])
    end = time.time() + 20
    while (profile.exists() or psutil.pid_exists(pid)) and time.time() < end:
        time.sleep(.1)
    assert not profile.exists() and not psutil.pid_exists(pid)                 # nothing of the visit is left
    with pytest.raises(WebError, match="web_ended"):
        views.get(page.id)


def test_a_press_that_leaves_the_page_is_not_a_failure(browser_here, site, monkeypatch):
    views = WebViews()
    try:
        page = views.open(str(site[0]), 390, 700, 1, True)
        Watch(page).until(lambda w: w.frame and not w.data["loading"])
        call = page._call
        monkeypatch.setattr(page, "_call", lambda method, params=None: call("Runtime.nothing") if method == "Runtime.evaluate"
                            else call(method, params))
        assert page.act({"do": "tap", "x": 40, "y": 160}) == {"typing": False}
    finally:
        views.close_all()


def test_what_nobody_looks_at_closes(browser_here, site, monkeypatch):
    views = WebViews()
    try:
        first = views.open(str(site[0]), 390, 700, 1, True)
        for _ in range(web_view.MAX_PAGES):
            views.open(str(site[0]), 390, 700, 1, True)
        assert first.closed and len(views._pages) == web_view.MAX_PAGES        # the oldest makes room
        monkeypatch.setattr(web_view, "IDLE", -1)
        assert views.tidy()
    finally:
        views.close_all()


# ------------------------------------------------------------------ routes and page

def test_the_routes_are_for_his_session(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    with TestClient(app) as client:
        assert client.get("/api/web/servers", params={"folder": "scratch"}).status_code == 401
        headers = _sign_in(client)
        assert client.get("/api/web/servers", params={"folder": "scratch"}).json().keys() == {"servers"}
        assert client.post("/api/web", json={"url": "5173"}).status_code == 403
        assert client.post("/api/web", json={"url": "file:///x"}, headers=headers).status_code == 400
        assert client.get("/api/web/none/events").status_code == 410
        assert client.post("/api/web/none/do", json={"events": [{}] * 201}, headers=headers).status_code == 400


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_he_uses_a_page_of_the_pc_from_the_chat(chromium, browser_here, site, tmp_path, monkeypatch, width):  # noqa: F811
    from test_chat_layout_browser import chat_site
    browser, expect = chromium
    port, _ = site
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    views, touch = app.state.ctx.web_views, width < 600
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 820}, has_touch=touch, is_mobile=touch)
        page = context.new_page()
        page.set_default_timeout(20000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
            page.locator("input[type=password]").fill("k-1")
            page.keyboard.press("Enter")
            page.wait_for_url("**/chat?agent=opencode")
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            page.locator("[data-text]").click()
            page.keyboard.type("/web")
            page.keyboard.press("Enter")
            field = page.get_by_label("Address, or a port of the PC")
            field.fill(str(port))
            page.keyboard.press("Enter")
            expect(field).to_have_value(f"http://localhost:{port}/", timeout=30000)       # a second browser starts here
            canvas = page.locator(".wb-web-page")
            page.wait_for_function("() => { const c = document.querySelector('.wb-web-page'); return !c.hidden && c.width > 300 &&"
                                   " !document.querySelector('.wb-web-bar').classList.contains('is-loading'); }")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            press = canvas.tap if touch else canvas.click
            press(position={"x": 60, "y": 40})
            page.wait_for_function("document.activeElement.classList.contains('wb-web-keys')")
            page.keyboard.type("Marcoo")
            page.keyboard.press("Backspace")
            time.sleep(.5)
            press(position={"x": 60, "y": 100})
            expect(page.locator(".wb-web-note")).to_have_text("hi Marco")
            page.get_by_role("button", name="Add a picture of it to the message").click()
            expect(page.locator("[data-attach-bar] img")).to_have_count(1)
            assert len(views._pages) == 1 and not errors
        finally:
            context.close()
            views.close_all()


def test_a_stream_that_waits_holds_no_thread():
    import asyncio

    from baton.sse import Bell

    async def run():
        bell, heard = Bell(), []

        async def stream(n):
            with bell.listen() as ear:
                heard.append((n, await ear.wait(20)))

        many = [asyncio.create_task(stream(n)) for n in range(100)]
        await asyncio.sleep(.05)
        before = threading.active_count()
        await asyncio.to_thread(bell.ring)                                     # from another thread, as the readers do
        await asyncio.wait_for(asyncio.gather(*many), 10)
        with bell.listen() as ear:
            assert not await ear.wait(.01)
        return before, heard, bell._ears

    with ThreadPoolExecutor(1) as other:         # Playwright's own loop may be running in this thread
        before, heard, left = other.submit(asyncio.run, run()).result(30)
    assert len(heard) == 100 and all(rang for _, rang in heard) and not left and before < 50
