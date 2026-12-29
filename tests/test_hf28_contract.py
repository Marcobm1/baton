"""HF-28. Exercise the signed-in snapshot API and its private server without Chromium."""

import base64
from contextlib import closing
from http.client import HTTPConnection
import json
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from baton import web, web_view
from hf22_server import rehearsal
import hf28_fixture as fixture
from hf28_pages import HOME, REPORTS, page
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/browser"
BODY = {"thread": "pilot-a", "url": HOME, "width": 320, "height": 1440, "dark": False, "point": None}
FRAME = base64.b64encode(b"\xff\xd8\xff\xe0test\xff\xd9").decode()


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    # Even an unexpectedly accepted request must never launch a real browser.
    monkeypatch.setattr(web_view, "Browser", lambda *_: pytest.fail("Unexpected browser startup"))
    app, preview = rehearsal(tmp_path, browser=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert preview.activate(*bundle)
    # No lifespan, so no workers or other host services.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, ctx)
        yield client, {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"],
                       "Origin": BASE, "X-Baton-CSRF": ctx.csrf_token}, preview


def test_browser_requires_explicit_opt_in(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.SelfUpdate, "git", lambda *_: "")
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        ctx = app.state.ctx
        login(client, ctx)
        headers = {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"],
                   "Origin": BASE, "X-Baton-CSRF": ctx.csrf_token}
        assert "huo-browser" not in client.get("/pilot/").text
        assert client.get(API, headers=headers).status_code == 404
        assert client.post(API, headers=headers, json=BODY).status_code == 405


def test_session_origin_csrf_and_both_pins_are_required(site):
    client, headers, preview = site
    assert f'<meta name="huo-browser" content="{headers["X-Baton-CSRF"]}">' in client.get("/pilot/").text
    for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
        without = {k: v for k, v in headers.items() if k != key}
        for bad in (without, {**headers, key: "invalid"}, [*headers.items(), (key, headers[key])]):
            assert client.post(API, headers=bad, json=BODY).status_code == status
    for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                {**headers, "Sec-Fetch-Site": "same-site"}, {**headers, "Sec-Fetch-Site": "cross-site"},
                [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
        assert client.post(API, headers=bad, json=BODY).status_code == 403
    assert client.post(API, headers={**headers, "Host": "invalid.test"}, json=BODY).status_code == 400
    assert client.post("/logout", data={"csrf": headers["X-Baton-CSRF"]}).status_code == 303
    assert client.post(API, headers=headers, json=BODY).status_code == 401
    assert "huo-browser" not in client.get("/pilot/").text
    login(client, client.app.state.ctx)
    preview.rollback()
    assert client.post(API, headers=headers, json=BODY).status_code == 409


def test_only_post_with_one_bounded_json_object(site):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/input", "/pilot/api/terminals", "/api/web", "/api/terminals", "/api/chat"):
        assert client.post(path, headers=headers, json=BODY).status_code == 405
    assert client.post(API + "?url=x", headers=headers, json=BODY).status_code == 422
    assert client.post(API, headers=headers, content=json.dumps(BODY)).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(BODY), headers=duplicate).status_code == 415
    assert client.post(API, content=" " * 4097, headers=signed).status_code == 413
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800,
                '{"url":"http://other.invalid/",' + json.dumps(BODY)[1:],
                json.dumps(BODY).replace("null", '{"x":0,"x":1,"y":1}')):
        assert client.post(API, headers=signed, content=raw).status_code == 400


def test_invalid_fields_and_noncanonical_addresses_never_open_a_page(site):
    client, headers, _ = site
    for field in BODY:
        missing = {k: v for k, v in BODY.items() if k != field}
        assert client.post(API, headers=headers, json=missing).status_code == 400
    for url in ([], None, "", "localhost:4173", HOME[:-1], HOME + " ", HOME + "\n", HOME + "/",
                HOME + "?", HOME + "#", HOME + "%72eports", HOME + "../reports", REPORTS + "/",
                "http://127.0.0.1:4173/", "https://localhost:4173/", "http://localhost:4173@other.invalid/",
                "http://127.0.0.1:8787/chat", "data:text/html,test", "file:///test", "javascript:void(0)"):
        assert client.post(API, headers=headers, json={**BODY, "url": url}).status_code == 400
    for extra in ({"thread": []}, {"thread": "pilot-archive"}, {"action": "open"}, {"shell": "cmd"},
                  {"agent": "codex"}, {"width": 319}, {"height": 1441}, {"width": 320.0}, {"height": "320"},
                  {"dark": 1}, {"dark": None}, {"point": []}, {"point": {}}, {"point": {"x": 1}},
                  {"point": {"x": 0, "y": 2, "do": "tap"}}):
        assert client.post(API, headers=headers, json={**BODY, **extra}).status_code == 400
    for x, y in ((-1, 0), (0, -1), (320, 0), (0, 1440), (True, 1), (1, False), (1.0, 1), (1, "1")):
        assert client.post(API, headers=headers, json={**BODY, "point": {"x": x, "y": y}}).status_code == 400


@pytest.fixture
def engine(site, monkeypatch):
    """Keep WebViews.open, the navigation policy, loopback HTTP and close_all real."""
    fake = SimpleNamespace(servers=[], browsers=[], pages=[], url=HOME, start_error=None)

    class Server(fixture.ThreadingHTTPServer):
        def server_activate(self):
            super().server_activate()
            fake.servers.append(self)

    def browser(on_end):
        started = SimpleNamespace(alive=True, listeners={}, close=Mock())
        fake.browsers.append(started)
        return started

    def open_page(browser, url, width, height, scale, mobile, refuse, scheme):
        parts = urlsplit(url)
        assert parts.hostname == "127.0.0.1" and parts.port == fake.servers[-1].server_port
        assert not refuse(url, False) and not refuse(url, True)
        for other in (HOME, REPORTS, url + "?", BASE, "https://other.invalid/"):
            assert refuse(other, False) and refuse(other, True)
        for path, headers, status in ((parts.path, {}, 200), ("/", {}, 404),
                                      (parts.path + "?x", {}, 404), (parts.path, {"Host": "other.invalid"}, 404)):
            with closing(HTTPConnection("127.0.0.1", parts.port, timeout=2)) as conn:
                conn.request("GET", path, headers=headers)
                response = conn.getresponse()
                assert response.status == status
                if status == 200:
                    policy = response.getheader("Content-Security-Policy")
                    assert "default-src 'none'" in policy and "script-src 'sha256-" in policy
                    assert "script-src 'unsafe-inline'" not in policy
                    assert response.read() == page(fake.url).encode()
        if fake.start_error:
            raise fake.start_error
        state = dict(closed=False, failed="", tell=None, url=url, answered=True, loading=False, title="Atlas")
        view = Mock(id="page", size=(width, height, scale, mobile, scheme))
        view.next.return_value = (1, state)
        view.picture.return_value = FRAME
        view.listed.return_value = {"url": url, "requests": [{"url": url}], "lines": [
            {"level": "log", "text": "Atlas ready", "where": url}, {"level": "warn", "text": "Sample dataset"},
            {"level": "info", "text": "ignored"}, {"level": "error", "text": url}]}
        view.point.return_value = {"selector": "#summary", "text": "Reports", "box": [-.5, 72.3, 1500, 300],
                                   "url": url, "tag": "<h1>", "hide": []}
        fake.pages.append(view)
        fake.configure(view, state)
        return view

    fake.configure = lambda *_: None
    monkeypatch.setattr(fixture, "ThreadingHTTPServer", Server)
    monkeypatch.setattr(web_view, "Browser", browser)
    monkeypatch.setattr(web_view, "Page", open_page)
    monkeypatch.setattr(web_view, "own_addresses", frozenset)
    monkeypatch.setattr(web_view.WebViews, "_idle", lambda *_: None)
    yield fake
    assert fake.servers and all(server.fileno() == -1 for server in fake.servers)
    assert len(fake.servers) == len(fake.browsers)
    for started in fake.browsers:
        started.close.assert_called_once_with()
    for view in fake.pages:
        view.ended.assert_called_once_with()


def test_fresh_local_snapshot_per_call_with_only_public_fields(site, engine):
    client, headers, _ = site
    for body in (BODY, {**BODY, "thread": "pilot-b", "url": REPORTS, "width": 1440, "height": 320,
                       "dark": True, "point": {"x": 1439, "y": 319}}):
        engine.url = body["url"]
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
        view = engine.pages[-1]
        assert view.size == (body["width"], body["height"], 1, False, "dark" if body["dark"] else "light")
        selection = None
        if body["point"] is None:
            view.point.assert_not_called()
        else:
            view.point.assert_called_once_with({"do": "pick", **body["point"]})
            selection = {"selector": "#summary", "text": "Reports", "box": [0, 72, 1440, 248]}
        assert response.json() == {**body, "title": "Atlas", "frame": FRAME, "selection": selection, "lines": [
            {"level": "log", "text": "Atlas ready"}, {"level": "warn", "text": "Sample dataset"}]}
        assert engine.servers[-1].fileno() == -1
        engine.browsers[-1].close.assert_called_once_with()
    assert len(engine.browsers) == 2


def test_wait_for_atlas_before_taking_the_picture(site, engine):
    def configure(view, state):
        view.next.side_effect = [(1, {**state, "loading": True}), (2, {**state, "title": ""}), (3, state)]

    engine.configure = configure
    client, headers, _ = site
    response = client.post(API, headers=headers, json=BODY)
    assert response.status_code == 200 and response.json()["frame"] == FRAME
    view = engine.pages[-1]
    assert [call.args[0] for call in view.next.call_args_list] == [0, 1, 2]
    view.picture.assert_called_once_with()


def test_console_and_selection_limits_are_utf16_units(site, engine):
    def configure(view, state):
        long = "a" + "\U0001f5fa" * 300
        view.listed.return_value = {"lines": [{"level": "log", "text": long}] * 31}
        view.point.return_value = {"selector": long, "text": long, "box": [0, 0, 1, 1]}

    engine.configure = configure
    client, headers, _ = site
    result = client.post(API, headers=headers, json={**BODY, "point": {"x": 0, "y": 0}}).json()
    assert result["lines"] == [{"level": "log", "text": "a" + "\U0001f5fa" * 249}] * 30
    assert result["selection"] == {"selector": "a" + "\U0001f5fa" * 199,
                                   "text": "a" + "\U0001f5fa" * 149, "box": [0, 0, 1, 1]}


def test_no_element_or_invisible_box_returns_null(site, engine):
    client, headers, _ = site
    for picked in (web_view.WebError("web_nothing", 404), {"selector": "h1", "box": [320, 20, 50, 50]},
                   {"selector": "h1", "box": [1.1, 1.1, 0, 0]}):
        engine.configure = lambda view, state, picked=picked: setattr(view.point, "side_effect", [picked])
        response = client.post(API, headers=headers, json={**BODY, "point": {"x": 0, "y": 0}})
        assert response.status_code == 200 and response.json()["selection"] is None


def test_failed_start_load_and_capture_close_all_resources(site, engine, monkeypatch):
    client, headers, _ = site

    def refused(status):
        response = client.post(API, headers=headers, json=BODY)
        assert response.status_code == status and response.json() == {"detail": "Preview unavailable"}
        assert engine.servers[-1].fileno() == -1
        engine.browsers[-1].close.assert_called_once_with()

    engine.start_error = web_view.WebError("web_slow", 504)
    refused(504)
    engine.start_error = None
    for changed in ({"closed": True}, {"failed": "web_unreachable"}, {"url": HOME}, {"tell": {"url": HOME}}):
        engine.configure = lambda view, state, changed=changed: state.update(changed)
        refused(502)
    for frame in (None, "bad", "YWJj", "A" * 3_000_001, web_view.WebError("web_slow", 504)):
        engine.configure = lambda view, state, frame=frame: setattr(view.picture, "side_effect", [frame])
        refused(504 if isinstance(frame, web_view.WebError) else 502)
    engine.configure = lambda view, state: state.update(loading=True)
    ticks = iter([0, 1, fixture._LOAD_SECONDS])
    monkeypatch.setattr(fixture, "monotonic", lambda: next(ticks))
    refused(504)
    engine.pages[-1].next.assert_called_once_with(0, fixture._LOAD_SECONDS - 1)
    engine.pages[-1].picture.assert_not_called()


def test_rollback_during_capture_discards_the_result(site, engine):
    client, headers, preview = site
    engine.configure = lambda *_: preview.rollback()
    assert client.post(API, headers=headers, json=BODY).status_code == 409
