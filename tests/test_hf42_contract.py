"""Exercise the sealed candidate without activating a real updater or opening a port."""

from contextlib import closing
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

from baton import db, web
from hf22_package import CLIENT_REVISION, CONTRACT
from hf22_server import Profile, rehearsal
from hf42_release import build, bundle, candidate  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
ENTRY = "/pilot/?thread=pilot-b"
CLASSIC = "/chat?thread=pilot-b"
HISTORY = "/api/chat-threads/pilot-b"
FILE = "docs/guide.md"


def connect(app):
    # TestClient's own context manager would start the background workers.
    return closing(TestClient(app, base_url=BASE, follow_redirects=False))


def schema(data):
    with db.connect(data) as connection:
        return [tuple(row) for row in connection.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name"
        )]


def classic(client, digest):
    response = client.get(ENTRY)
    assert response.status_code == 303 and response.headers["location"] == CLASSIC
    assert "no-store" in response.headers["cache-control"]
    page = client.get(CLASSIC)
    assert page.status_code == 200 and "chat-bootstrap" in page.text and "/pilot/" not in page.text
    assert client.get("/pilot/status", headers={"X-Huo-Pilot": digest}).status_code == 409
    assert client.get(f"/pilot/{digest}/assets/client.js").status_code == 404


def test_reopen_the_same_profile_without_installation_or_migration(tmp_path, candidate, monkeypatch):  # noqa: F811
    profile = Profile(tmp_path)
    root, digest = candidate
    app, preview = rehearsal(tmp_path, profile=profile, revision="a" * 40, files=True, mobile=True)
    ctx = app.state.ctx
    data = ctx.settings.data_dir
    previous = preview.baseline.copy()
    assert previous == {"client": "jinja", "server": ctx.templates.env.globals["build_id"], "entry": "/chat"}
    first_schema = schema(data)
    # A cold restart is safe only once the work has ended. Preserve this
    # specific result to catch accidental reseeding or a second dispatch.
    job = replace(ctx.runner.store.get("pilot-access"), status="done", summary="Completed before restart")
    ctx.runner.store.save(job)
    with connect(app) as client:
        login(client, ctx)
        classic(client, digest)
        before = client.get(HISTORY).json()
        assert preview.activate(root, digest)
        assert f"/pilot/{digest}/assets/client.js" in client.get(ENTRY).text
        headers = {"X-Huo-Pilot": digest, "X-Huo-Build": previous["server"],
                   "X-Baton-CSRF": ctx.csrf_token, "Origin": BASE}
        read = client.get("/pilot/api/files/read", params={"path": FILE}, headers=headers)
        edit = {"path": FILE, "mark": read.json()["mark"], "text": "Survives a restart"}
        saved = client.post("/pilot/api/files/save", headers=headers, json=edit)
        assert saved.status_code == 200
        cookies = client.cookies
    assert schema(data) == first_schema

    # Drop this test database from the process cache, just as on a new launch.
    monkeypatch.delitem(db._initialized, db.db_path(data).resolve())
    app, fresh = rehearsal(tmp_path, profile=profile, revision="b" * 40, files=True, mobile=True)
    assert fresh.active is None and fresh.baseline["server"] != previous["server"]
    assert app.state.ctx.settings.data_dir == data
    assert app.state.ctx.runner.store.get(job.id) == job
    assert schema(data) == first_schema
    with connect(app) as client:
        client.cookies.update(cookies)
        classic(client, digest)
        assert client.get(HISTORY).json() == before
        assert fresh.activate(root, digest)
        # Reusing the same web artifact after a server update must not allow
        # an already open editor to overwrite the file with its old headers.
        later = {**edit, "mark": saved.json()["mark"], "text": "New revision"}
        denied = client.post("/pilot/api/files/save", headers=headers, json=later)
        assert denied.status_code == 409
        assert (app.state.hf23_root / FILE).read_text(encoding="utf-8") == edit["text"]
        current = {**headers, "X-Huo-Build": fresh.baseline["server"]}
        assert client.post("/pilot/api/files/save", headers=current, json=later).status_code == 200
        fresh.rollback()
        classic(client, digest)
        assert (app.state.hf23_root / FILE).read_text(encoding="utf-8") == later["text"]
        assert client.get(HISTORY).json() == before

    # An ordinary app opening the same data must ignore a staged candidate.
    with patch.object(web.SelfUpdate, "git", return_value="b" * 40), patch.object(
        web.project_secrets, "windows", return_value=None
    ):
        ordinary = web.create_app(ctx.settings)
    assert not any(getattr(r, "path", "").startswith("/pilot/") for r in ordinary.routes)
    # Give the normal app the same invented project catalogue, never the host's folders.
    ordinary.state.ctx.chat_folders = ctx.chat_folders
    with connect(ordinary) as client:
        client.cookies.update(cookies)
        assert client.get(ENTRY).status_code == 404
        assert client.get(HISTORY).json() == before
    assert schema(data) == first_schema
    assert ordinary.state.ctx.runner.store.get(job.id) == job

    if os.environ.get("HF22_PACKAGE") and (folder := os.environ.get("HF04_OUTPUT")):
        report = {"previous": previous, "candidate": {"revision": CLIENT_REVISION, "contract": CONTRACT,
                  "manifest_sha256": digest}, "restart": fresh.baseline, "ordinary": "jinja"}
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)
        (path / "hf42-release.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize("failure", ["missing", "damaged", "wrong-pin", "manual"])
def test_failed_replacement_needs_no_previous_bundle_or_download(tmp_path, candidate, failure):  # noqa: F811
    root, digest = candidate
    app, preview = rehearsal(tmp_path, mobile=True)
    with connect(app) as client:
        login(client, app.state.ctx)
        assert preview.activate(root, digest)
        before = client.get(HISTORY).json()
        if failure == "manual":
            preview.rollback()
        elif failure == "missing":
            assert not preview.activate(tmp_path / "unavailable", digest)
        elif failure == "wrong-pin":
            assert not preview.activate(root, "0" * 64)
        else:
            damaged = shutil.copytree(root, tmp_path / "damaged")
            (damaged / "assets/client.js").write_bytes(b"partial")
            assert not preview.activate(damaged, digest)
        classic(client, digest)
        assert client.get(HISTORY).json() == before
        launch = client.get("/manifest.webmanifest").json()["start_url"]
        redirect = client.get(launch)
        assert redirect.status_code == 303 and redirect.headers["location"] == "/chat"
        shared = client.get("/pilot/?thread=pilot-empty&shared=1")
        assert shared.status_code == 303 and shared.headers["location"] == "/chat?shared=1"
        assert client.get("/chat?shared=1").status_code == 200
        assert client.post("/api/workspace/marks").status_code == 405
        assert client.get("/chat?shared=1&thread=pilot-b").status_code == 400
        assert client.get("/?redirect=foreign").status_code == 404
        assert preview.activate(root, digest)
        assert client.get("/pilot/status", headers={"X-Huo-Pilot": digest}).status_code == 204


def test_classic_and_old_tabs_have_separate_access(tmp_path, candidate):  # noqa: F811
    app, preview = rehearsal(tmp_path, desktop=True)
    root, digest = candidate
    old = "1" * 64
    with connect(app) as client:
        login(client, app.state.ctx)
        before = client.get(HISTORY).json()
        assert preview.activate(root, digest)
        assert client.get(HISTORY).json() == before
        for path in (HISTORY, "/pilot/status", "/pilot/api/pilot-resources"):
            for pins in ([old], [digest, old]):
                rejected = client.get(path, headers=[("X-Huo-Pilot", pin) for pin in pins])
                assert rejected.status_code == 409 and "no-store" in rejected.headers["cache-control"]
            current = client.get(path, headers={"X-Huo-Pilot": digest})
            assert current.status_code == (204 if path == "/pilot/status" else 200)
            assert current.headers["X-Huo-Build"] == preview.baseline["server"]
            assert current.headers["X-Huo-Pilot"] == digest
        assert client.get(f"/pilot/{old}/assets/client.js").status_code == 404
        preview.rollback()
        classic(client, digest)
        assert client.get(HISTORY).json() == before
