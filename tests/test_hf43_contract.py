"""Exercise an explicit, reversible owner choice without touching a running installation."""

from contextlib import closing
from urllib.parse import urlencode

import pytest
from starlette.testclient import TestClient

from baton.auth import COOKIE_NAME, make_session_token
from baton.devices import new_id
from hf42_release import build, bundle, candidate  # noqa: F401
from hf43_owner import owner_app
from test_hf22_session import login

BASE = "http://127.0.0.1"
PANEL = "/review"
START = PANEL + "/start"
STOP = PANEL + "/stop"
PILOT = "/pilot/?thread=pilot-b"
CLASSIC = "/chat?thread=pilot-b"
HISTORY = "/api/chat-threads/pilot-b"


@pytest.fixture
def site(tmp_path, candidate):  # noqa: F811
    app, preview = owner_app(tmp_path, *candidate)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, app.state.ctx, preview


def choose(client, ctx, action=START, epoch=0, thread="pilot-b", **kwargs):
    return client.post(action, headers={"Origin": BASE}, data={
        "csrf": ctx.csrf_token, "epoch": str(epoch), "thread": thread, **kwargs,
    })


def test_no_automatic_activation_and_one_authenticated_history(site):
    client, ctx, preview = site
    assert preview.active is None
    for url in (PANEL, PANEL + "/state", PILOT, HISTORY, "/review/review.js"):
        assert client.get(url).status_code == 401
    assert choose(client, ctx).status_code == 401
    login(client, ctx)
    panel = client.get(PANEL)
    assert panel.status_code == 200 and ctx.t["owner_data"] in panel.text
    assert "no-store" in panel.headers["cache-control"]
    assert "frame-ancestors 'none'" in panel.headers["content-security-policy"]
    assert ctx.access_key not in panel.text
    assert client.get(PILOT).headers["location"] == CLASSIC
    assert 'href="/pilot/' not in client.get(CLASSIC).text
    before = client.get(HISTORY).json()
    assert before["id"] == "pilot-b"
    started = choose(client, ctx)
    assert started.status_code == 303 and started.headers["location"] == PILOT
    assert client.get("/review/state").json() == {"active": True, "epoch": 1}
    pin = {"X-Huo-Pilot": preview.active.digest}
    assert client.get(HISTORY, headers=pin).json() == before
    assert 'href="/pilot/?thread=pilot-b"' in client.get(CLASSIC).text
    assert f'<a href="{CLASSIC}">' in client.get(PILOT).text
    for url in ("/api/agents", HISTORY, "/api/chat-threads", "/pilot/api/files/save", "/pilot/api/tasks"):
        assert client.post(url, headers=pin).status_code == 405
    assert choose(client, ctx, STOP).status_code == 409
    assert preview.active is not None
    assert choose(client, ctx, STOP, 1).status_code == 303
    assert client.get("/review/state").json() == {"active": False, "epoch": 2}
    assert choose(client, ctx, START, 1).status_code == 409
    assert client.get(HISTORY, headers=pin).status_code == 409
    assert client.get(PILOT).headers["location"] == CLASSIC
    assert client.get(HISTORY).json() == before
    assert choose(client, ctx, START, 2).status_code == 303
    assert client.get(HISTORY).json() == before


def test_reject_bad_choices_before_loading_any_assets(site):
    client, ctx, preview = site
    login(client, ctx)
    assert client.get(PANEL, headers={"Host": "foreign.invalid"}).status_code == 400
    for url in ("/chat?thread=outside", "/chat?agent=other", "/chat?thread=pilot-a&thread=pilot-b"):
        assert client.get(url).status_code == 400
    assert client.get(START).status_code == 405
    assert client.post(PANEL, data={}).status_code == 405
    for action in (START, STOP):
        assert choose(client, ctx, action, csrf="bad").status_code == 403
        assert choose(client, ctx, action, thread="//example.invalid").status_code == 400
        assert choose(client, ctx, action, path="other").status_code == 400
        form = {"csrf": ctx.csrf_token, "epoch": "0", "thread": "pilot-b"}
        for headers in ({}, {"Origin": "https://foreign.invalid"},
                        {"Origin": BASE, "Sec-Fetch-Site": "cross-site"}):
            assert client.post(action, data=form, headers=headers).status_code == 403
        headers = {"origin": BASE, "content-type": "application/x-www-form-urlencoded"}
        assert client.post(action, content=urlencode(form) + "&epoch=1", headers=headers).status_code == 400
        assert client.post(action, content="x" * 1025, headers=headers).status_code == 413
        assert client.post(action + "?thread=pilot-b", data=form, headers={"origin": BASE}).status_code == 403
    assert preview.active is None


def test_view_only_device_and_old_session_cannot_open_an_active_review(site):
    client, ctx, preview = site
    login(client, ctx)
    assert choose(client, ctx).status_code == 303
    asset = f"/pilot/{preview.active.digest}/assets/client.js"
    assert client.get(asset).status_code == 200
    old = client.cookies.get(COOKIE_NAME)
    assert client.post("/logout", headers={"Origin": BASE}, data={"csrf": ctx.csrf_token}).status_code == 303
    for cookie, code in ((old, 401), (make_session_token(ctx.access_key, device=new_id(looks=True)), 403)):
        client.cookies.clear()
        client.cookies.set(COOKIE_NAME, cookie)
        for url in (PANEL, "/review/state", asset, PILOT, CLASSIC, HISTORY):
            assert client.get(url).status_code == code
        assert choose(client, ctx, STOP, 1).status_code == code


def test_unavailable_package_leaves_a_working_classic_link(tmp_path):
    app, preview = owner_app(tmp_path, tmp_path / "missing", "0" * 64, "en")
    ctx = app.state.ctx
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, ctx)
        response = choose(client, ctx)
        assert response.status_code == 503 and ctx.t["owner_rejected"] in response.text
        assert f'href="{CLASSIC}"' in response.text
        assert client.get(CLASSIC).status_code == 200
        assert preview.active is None
