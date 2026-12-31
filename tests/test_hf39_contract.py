"""HF-39. Only an authenticated rehearsal can invite the Windows shell."""

from contextlib import closing

from starlette.testclient import TestClient

from baton.auth import COOKIE_NAME, make_session_token
from hf22_server import rehearsal
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
MARKER = '<meta name="huo-windows" content="1">'
FEED = "/api/app/feed"


def test_existing_web_and_portable_entries_have_no_windows_grant(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*bundle)
    assert MARKER.encode() not in preview.active.files["index.html"]
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        assert MARKER not in client.get("/pilot/").text
        assert client.get(FEED).status_code == 404


def test_bridge_is_scoped_to_the_pinned_full_session(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, desktop=True)
    ctx = app.state.ctx
    assert not ctx.settings.self_update and ctx.settings.data_dir.is_relative_to(tmp_path)
    assert preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        assert client.get("/pilot/").status_code == 303
        assert client.get(FEED).status_code == 401
        client.cookies.set(COOKIE_NAME, make_session_token(ctx.access_key, device="looksample"))
        viewer = client.get("/pilot/")
        assert viewer.status_code == 200 and MARKER not in viewer.text
        client.cookies.clear()
        login(client, ctx)
        page = client.get("/pilot/?thread=pilot-a")
        assert page.status_code == 200 and page.text.count(MARKER) == 1
        assert "no-store" in page.headers["cache-control"]
        assert MARKER not in client.get("/chat").text
        assert MARKER.encode() not in preview.active.files["index.html"]
        assert client.get("/pilot/", headers={"Host": "foreign.invalid"}).status_code == 400
        for path in (FEED, "/pilot/", "/api/update"):
            assert client.post(path).status_code == 405
        assert client.get("/api/update").status_code == 404
        preview.rollback()
        assert client.get(FEED).status_code == 404
        assert client.get("/pilot/?thread=pilot-a").headers["location"] == "/chat?thread=pilot-a"


def test_native_feed_uses_only_the_rehearsal_profile(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, desktop=True)
    assert preview.activate(*bundle)
    ctx = app.state.ctx
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, ctx)
        first = client.get(FEED)
        assert first.status_code == 200 and "no-store" in first.headers["cache-control"]
        assert first.json()["notices"] == []
        ctx.notifier.apps.send("Ready", "Review", link="/chat?thread=pilot-a", tag="pilot")
        response = client.get(FEED, params={"after": first.json()["last"], "wait": 0})
        assert [row["link"] for row in response.json()["notices"]] == ["/chat?thread=pilot-a"]
        assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
        assert client.get(FEED).status_code == 401
