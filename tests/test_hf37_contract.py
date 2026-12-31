"""HF-37. Exercise prices and human ratings without reading usage or running models."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
from threading import Barrier
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import agent_chat, quotas, usage_history, web
from baton.auth import COOKIE_NAME, make_session_token
from hf22_server import rehearsal
import hf37_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/usage"
RATINGS = {
    "j1": {"fulfillment": 9, "correctness": 8, "rework": 10, "comment": ""},
    "j4": {"fulfillment": 7, "correctness": 8, "rework": 9, "comment": ""},
}
INITIAL = {"revision": 0, "prices": {}, "ratings": RATINGS}
READ = {"action": "read"}
PRICE = {"action": "price", "revision": 0, "model": "Astra", "input": 0, "output": 10000}
RESET = {"action": "reset", "revision": 0, "model": "Astra"}
SCORE = {"fulfillment": 1, "correctness": 10, "rework": 3, "comment": "  A\nsecond look  "}
RATE = {"action": "rate", "revision": 0, "job": "j2", **SCORE}
PRICED = INITIAL | {"revision": 1, "prices": {"Astra": {"input": 0, "output": 10000}}}
RATED = INITIAL | {"revision": 1, "ratings": RATINGS | {"j2": SCORE}}


def signed_in(client, preview, package):
    assert preview.activate(*package)
    ctx = client.app.state.ctx
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The usage rehearsal reached host services or real usage data")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(web.project_secrets, "windows", forbidden)
    monkeypatch.setattr(agent_chat.AgentChats, "create", forbidden)
    monkeypatch.setattr(quotas, "all_windows", forbidden)
    app, preview = rehearsal(tmp_path, usage=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    for target, methods in (
        (usage_history, ("view", "known_model", "set_price", "leave_out")),
        (ctx, ("refresh_usage", "refresh_go", "refresh_gemini", "catalog_fn")),
        (ctx.models, ("overview", "active_families")),
        (ctx.ranking, ("overview", "detail", "review")),
        (ctx.store, ("evidence_history", "save")),
    ):
        for method in methods:
            monkeypatch.setattr(target, method, forbidden)
    # Keep lifespan off so no background workers start.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview


@pytest.fixture
def call(site):
    client, headers, _ = site

    def send(body=READ, status=200):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == status, (body, response.text)
        assert "no-store" in response.headers["cache-control"]
        if status != 200:
            assert not response.content
            return
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
        return response.json()

    return send


def test_opt_in_and_isolation(tmp_path, bundle, site, call):  # noqa: F811
    first, headers, _ = site
    assert call() == INITIAL
    assert call(RATE) == RATED
    app, preview = rehearsal(tmp_path, access=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        signed = signed_in(client, preview, bundle)
        assert "huo-usage" not in client.get("/pilot/").text
        assert client.get(API, headers=signed).status_code == 404
        assert client.post(API, headers=signed, json=READ).status_code == 405
    app, preview = rehearsal(tmp_path, usage=True)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as other:
        assert preview.activate(*bundle)
        other.cookies.update(first.cookies)
        assert other.post(API, headers=headers, json=READ).status_code == 401
        other.cookies.clear()
        signed = signed_in(other, preview, bundle)
        assert other.post(API, headers=signed, json=READ).json() == INITIAL
    assert call() == RATED


def test_only_the_exact_pilot_post_is_available(site, call):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/price", "/pilot/api/access", "/quotas/price", "/ranking/1"):
        assert client.post(path, headers=headers, json=PRICE).status_code == 405
    for path in ("/api/quotas", "/api/models", "/quotas", "/ranking", "/ranking/evidence"):
        assert client.get(path).status_code == 404
    assert client.post(API + "?model=Opus", headers=headers, json=PRICE).status_code == 400
    assert call() == INITIAL


def test_session_pins_origin_and_csrf_on_reads_and_writes(site, call, monkeypatch):
    client, headers, _ = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-usage" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, PRICE):
        for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
            without = {k: v for k, v in headers.items() if k != key}
            for bad in (without, {**headers, key: "wrong"}, [*headers.items(), (key, headers[key])]):
                response = client.post(API, headers=bad, json=body)
                assert response.status_code == status and not response.content
        for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                    {**headers, "Sec-Fetch-Site": "same-site"}, {**headers, "Sec-Fetch-Site": "cross-site"},
                    [*headers.items(), ("Host", "127.0.0.1"), ("Host", "127.0.0.1")],
                    [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
            assert client.post(API, headers=bad, json=body).status_code == 403
        assert client.post(API, headers={**headers, "Host": "other.test"}, json=body).status_code == 400
        assert client.post(API, headers={**headers, "Authorization": "Bearer invalid"}, json=body).status_code == 401
    guard.reset_mock()
    headers["Sec-Fetch-Site"] = "same-origin"
    assert call() == INITIAL
    assert call(PRICE) == PRICED
    assert [entry.args[1] for entry in guard.call_args_list] == [ctx.csrf_token] * 2
    cookie = client.cookies.get(COOKIE_NAME)
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    call(READ, 401)
    client.cookies.set(COOKIE_NAME, cookie)
    assert "huo-usage" not in client.get("/pilot/").text
    call(RATE | {"revision": 1}, 401)
    client.cookies.clear()
    login(client, ctx)
    assert call() == PRICED


def test_read_only_session_cannot_see_or_change_usage(site, call):
    client, headers, _ = site
    assert call(RATE) == RATED
    with closing(TestClient(client.app, base_url=BASE, follow_redirects=False)) as viewer:
        viewer.cookies.set(COOKIE_NAME, make_session_token(client.app.state.ctx.access_key, device="looksample"))
        entry = viewer.get("/pilot/")
        assert entry.status_code == 200 and "huo-usage" not in entry.text
        for body in (READ, PRICE, RESET, RATE):
            response = viewer.post(API, headers=headers, json=body)
            assert response.status_code == 403 and not response.content
    assert call() == RATED


@pytest.mark.parametrize("event,status", [("rollback", 409), ("logout", 401), ("disabled", 401), ("read", 403)])
def test_access_lost_while_parsing_cannot_read_or_commit(event, status, site, call, bundle, monkeypatch):  # noqa: F811
    client, _, preview = site
    ctx = client.app.state.ctx
    parse = fixture._body

    async def lose_access(request):
        body = await parse(request)
        if event == "rollback":
            preview.rollback()
        elif event == "disabled":
            patch.setattr(ctx, "auth_enabled", False)
        else:
            session = None if event == "logout" else replace(ctx.read_session(request), device="looksample")
            patch.setattr(ctx, "read_session", lambda _: session)
        return body

    for body in (READ, RATE):
        with monkeypatch.context() as patch:
            patch.setattr(fixture, "_body", lose_access)
            call(body, status)
        assert preview.activate(*bundle)
        assert call() == INITIAL


def test_unique_json_fields_and_byte_limit(site, call):
    client, headers, _ = site
    assert client.post(API, content=json.dumps(READ), headers=headers).status_code == 415
    signed = {**headers, "Content-Type": "application/json; charset=utf-8"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800, json.dumps(READ) * 2,
                '{"action":"read",' + json.dumps(PRICE)[1:], '{"revision":1,' + json.dumps(PRICE)[1:],
                '{"mod\\u0065l":"Opus",' + json.dumps(PRICE)[1:], '{"comment":"x",' + json.dumps(RATE)[1:],
                json.dumps(RATE | {"comment": "\ud800"}), json.dumps(RATE | {"comment": "\udfff"})):
        response = client.post(API, headers=signed, content=raw)
        assert response.status_code == 400 and not response.content
    for number in ("NaN", "Infinity", "-Infinity", "1e9999", "1e-9999", "1e999999999999999999999",
                   "0.10000000000000000001", "10000.0000000000001", "9" * 5000):
        raw = json.dumps(PRICE | {"input": "value"}).replace('"value"', number)
        assert client.post(API, headers=signed, content=raw).status_code == 400
    raw = json.dumps(PRICE).encode().ljust(32768)
    assert client.post(API, content=raw + b" ", headers=signed).status_code == 413
    assert call() == INITIAL
    assert client.post(API, content=raw, headers=signed).json() == PRICED


def test_exact_fields_and_ids_exclude_client_evidence(call):
    for body in (READ, PRICE, RESET, RATE):
        for key in body:
            call({k: v for k, v in body.items() if k != key}, 400)
        for key in ("revision", "model", "job", "agent", "evidence", "prices", "ratings", "history"):
            if key not in body:
                call(body | {key: "extra"}, 400)
    for bad in (None, {}, [], 1, "", "Read", "review", "delete"):
        call({"action": bad}, 400)
    for bad in (None, [], {}, True, False, -1, 0.0, "0", 2**53):
        call(PRICE | {"revision": bad}, 400)
    for bad in (None, [], {}, True, 1, "", "local", "astra", "Orbit\n", "__proto__"):
        call(PRICE | {"model": bad}, 400)
        call(RESET | {"model": bad}, 400)
    for bad in (None, [], {}, 1, True, "", "j0", "j01", "j1\n", "j7", "J1"):
        call(RATE | {"job": bad}, 400)
    assert call() == INITIAL


def test_price_bounds_and_sparse_overrides(call):
    for key in ("input", "output"):
        for bad in (None, [], {}, "1", True, False, -0.0001, 10000.0001, 0.00001, 4.12345):
            call(PRICE | {key: bad}, 400)
    call(RESET, 409)
    assert call(PRICE) == PRICED
    prices = PRICED["prices"].copy()
    for revision, model in enumerate(("Opus", "Neon", "Orbit", "Astra"), start=1):
        prices[model] = {"input": 0.0001, "output": 9999.9999}
        assert call(PRICE | {"revision": revision, "model": model, **prices[model]}) == INITIAL | {
            "revision": revision + 1, "prices": prices,
        }
    del prices["Astra"]
    expected = INITIAL | {"revision": 6, "prices": prices}
    assert call(RESET | {"revision": 5}) == expected
    call(RESET | {"revision": 6}, 409)
    assert call() == expected


def test_integer_scores_and_lossless_utf16_comments(call):
    for key in ("fulfillment", "correctness", "rework"):
        for bad in (None, [], {}, "1", True, False, 0, 11, 1.0, 1.5):
            call(RATE | {key: bad}, 400)
    pair = "\U0001d11e"
    for bad in (None, [], {}, 1, False, "ab\0cd", "x" * 501, "a" + pair * 250):
        call(RATE | {"comment": bad}, 400)
    assert call(PRICE) == PRICED
    ratings = RATINGS.copy()
    for revision, comment in enumerate(("", SCORE["comment"], pair * 250, "x" * 500, "\r\n", "é"), start=1):
        job = f"j{revision}"
        ratings[job] = SCORE | {"comment": comment}
        expected = PRICED | {"revision": revision + 1, "ratings": ratings}
        assert call(RATE | {"revision": revision, "job": job, "comment": comment}) == expected
        assert call() == expected


def test_two_tabs_share_one_revision_and_only_one_write_wins(site, call):
    client, headers, _ = site
    ready = Barrier(2, timeout=10)

    def send(body):
        ready.wait()
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(send, (PRICE, RATE)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert winner in (PRICED, RATED)
    for body in (PRICE, RESET, RATE):
        for revision in (0, 2, 2**53 - 1):
            call(body | {"revision": revision}, 409)
    assert call() == winner
