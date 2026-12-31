"""HF-40. Only the dedicated temporary origin can rehearse mobile delivery."""

from contextlib import closing
import re

import pytest
from starlette.testclient import TestClient

from baton.auth import COOKIE_NAME, make_session_token
from hf22_server import rehearsal
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
PATH = "/pilot/api/mobile-receipt"
MARKER = 'name="huo-mobile"'
ONCE = "a" * 32
BODY = "pilot-b:" + ONCE


@pytest.fixture
def site(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, mobile=True)
    ctx = app.state.ctx
    assert not ctx.settings.self_update and ctx.settings.data_dir.is_relative_to(tmp_path)
    assert preview.activate(*bundle)
    headers = {"origin": BASE, "x-huo-pilot": bundle[1], "x-huo-build": preview.baseline["server"],
               "x-baton-csrf": ctx.csrf_token, "content-type": "text/plain"}
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, ctx, preview, headers


def receipt_scope(client):
    entry = client.get("/pilot/")
    assert entry.status_code == 200 and "no-store" in entry.headers["cache-control"]
    match = re.search(r'<meta name="huo-receipt-scope" content="([a-f0-9]{32})">', entry.text)
    assert match
    return match[1]


def test_no_mobile_capability_by_default(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        assert MARKER not in client.get("/pilot/").text
        assert client.get("/chat?thread=pilot-b").status_code == 200
        assert client.get("/sw.js").status_code == 404
        assert client.post(PATH).status_code == 405


def test_pair_and_launch_only_on_the_temporary_origin(site):
    client, ctx, preview, _ = site
    assert client.get("/pair").status_code == 200
    code, _ = ctx.devices.offer(False)
    form = {"code": code, "csrf": ctx.login_csrf}
    assert client.post("/pair", data={**form, "csrf": "wrong"}).status_code == 403
    paired = client.post("/pair", data=form, headers={"origin": BASE})
    assert paired.status_code == 303 and paired.headers["location"] == "/"
    assert client.get("/").headers["location"] == "/pilot/"
    assert client.post("/pair", data=form).status_code == 401
    page = client.get("/pilot/")
    assert MARKER in page.text and 'rel="manifest"' in page.text
    assert "form-action http://127.0.0.1/share" in page.headers["content-security-policy"]
    assert client.get("/manifest.webmanifest").json()["share_target"]["action"] == "/share"
    assert "huo-shared" in client.get("/sw.js").text
    assert client.post("/share", data={"text": "No worker"}).status_code == 405
    assert client.get("/api/app/feed").status_code == 200
    assert client.post("/api/devices/offer").status_code == 405
    assert client.get("/chat?shared=1").headers["location"] == "/pilot/?thread=pilot-empty&shared=1"
    assert client.get("/chat?thread=pilot-b").headers["location"] == "/pilot/?thread=pilot-b"
    assert client.get("/chat?thread=pilot-b&classic=1").status_code == 200
    assert client.get("/chat?thread=pilot-b&thread=pilot-a").status_code != 303
    assert client.get("/chat?thread=https://external.invalid").status_code != 303
    assert client.get("/chat?shared=1&thread=pilot-b").status_code == 400
    preview.rollback()
    assert client.get("/sw.js").status_code == 404
    assert client.get("/pilot/?thread=pilot-b").headers["location"] == "/chat?thread=pilot-b"
    assert client.get("/chat?thread=pilot-b").status_code == 200


def test_only_full_session_can_acknowledge_once(site):
    client, ctx, preview, headers = site
    assert client.post(PATH, headers=headers, content=BODY).status_code == 401
    client.cookies.set(COOKIE_NAME, make_session_token(ctx.access_key, device="looksample"))
    assert MARKER not in client.get("/pilot/").text
    assert client.post(PATH, headers=headers, content=BODY).status_code == 403
    client.cookies.clear()
    login(client, ctx)
    headers["x-huo-receipt-scope"] = receipt_scope(client)
    for first in (True, False):
        sent = client.post(PATH, headers=headers, content=BODY)
        assert sent.json() == {"once": ONCE, "first": first}
        assert "no-store" in sent.headers["cache-control"]
    assert client.post(PATH, headers=headers, content="pilot-a:" + ONCE).status_code == 409
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert client.post(PATH, headers=headers, content=BODY).status_code == 401
    preview.rollback()
    assert client.post(PATH, headers=headers, content=BODY).status_code == 409


@pytest.mark.parametrize("changes,body,status", [
    ({"origin": "http://other.invalid"}, BODY, 403), ({"sec-fetch-site": "cross-site"}, BODY, 403),
    ({"x-baton-csrf": "wrong"}, BODY, 403), ({"x-huo-build": "old"}, BODY, 409),
    ({"x-huo-receipt-scope": "expired"}, BODY, 409),
    ({"x-huo-pilot": "old"}, BODY, 409), ({"content-type": "application/json"}, BODY, 400),
    ({}, "other:" + ONCE, 400), ({}, BODY + "more", 400), ({}, "pilot-b:words", 400),
    ({}, "x" * 65, 413),
])
def test_bad_delivery_never_reserves_the_id(site, changes, body, status):
    client, ctx, _, headers = site
    login(client, ctx)
    headers["x-huo-receipt-scope"] = receipt_scope(client)
    assert client.post(PATH, headers={**headers, **changes}, content=body).status_code == status
    assert client.post(PATH, headers=headers, content=BODY).json()["first"] is True


def test_pending_receipt_cannot_cross_a_session_or_reactivation(site, bundle):  # noqa: F811
    client, ctx, preview, headers = site
    login(client, ctx)
    old = receipt_scope(client)
    assert receipt_scope(client) == old
    assert client.post(PATH, headers=headers, content=BODY).status_code == 409
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, make_session_token(ctx.access_key, device="another"))
    other = receipt_scope(client)
    assert other != old
    headers["x-huo-receipt-scope"] = old
    assert client.post(PATH, headers=headers, content=BODY).status_code == 409
    preview.rollback()
    assert preview.activate(*bundle)
    headers["x-huo-receipt-scope"] = other
    assert client.post(PATH, headers=headers, content=BODY).status_code == 409
    headers["x-huo-receipt-scope"] = receipt_scope(client)
    assert client.post(PATH, headers=headers, content=BODY).json()["first"] is True
