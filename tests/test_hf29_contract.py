"""HF-29. Exercise the signed-in project contract without host projects, keys or agents."""

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import logging
from unittest.mock import Mock

import pytest
from starlette.testclient import TestClient

from baton import db, project_secrets, projects, web
from hf22_server import rehearsal
import hf29_fixture as fixture
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/projects"
EMPTY = {"agent": "", "model": "", "effort": "", "place": ""}
CHOICE = {"agent": "codex", "model": "Astra", "effort": "high", "place": "copy"}
READ = {"repo": "atlas", "action": "read"}
CREATE = {"repo": "atlas", "action": "create", "revision": 0, "name": "DEMO_MAP"}
SAVE = {"repo": "atlas", "action": "defaults", "revision": 0, "defaults": CHOICE}


def snapshot(revision=0, *, repo="atlas", defaults=EMPTY, **keys):
    return {"repo": repo, "revision": revision, "defaults": defaults,
            "keys": [{"name": name, "version": version} for name, version in sorted(keys.items())]}


def signed_in(client, preview, package):
    ctx = client.app.state.ctx
    assert preview.activate(*package)
    login(client, ctx)
    return {"Origin": BASE, "X-Baton-CSRF": ctx.csrf_token, "X-Huo-Pilot": package[1],
            "X-Huo-Build": preview.baseline["server"]}


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected host access or task handoff")

    monkeypatch.setattr(web.SelfUpdate, "git", forbidden)
    monkeypatch.setattr(project_secrets, "windows", forbidden)
    monkeypatch.setattr(project_secrets.ProjectSecrets, "given", forbidden)
    monkeypatch.setattr(projects, "roots", forbidden)
    app, preview = rehearsal(tmp_path, projects=True)
    ctx = app.state.ctx
    assert ctx.auth_enabled and not ctx.terminal_ready and not ctx.settings.github_token
    assert not ctx.project_secrets.ready and ctx.settings.data_dir.is_relative_to(tmp_path)
    # Entering TestClient would start Baton's background workers.
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        yield client, signed_in(client, preview, bundle), preview


def test_projects_require_explicit_opt_in(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(web.SelfUpdate, "git", lambda *_: "")
    monkeypatch.setattr(project_secrets, "windows", lambda: None)
    app, preview = rehearsal(tmp_path)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        headers = signed_in(client, preview, bundle)
        assert "huo-projects" not in client.get("/pilot/").text
        assert client.get(API, headers=headers).status_code == 404
        assert client.post(API, headers=headers, json=CREATE).status_code == 405


def test_session_pins_origin_and_real_post_guard_on_reads_and_writes(site, monkeypatch):
    client, headers, preview = site
    ctx = client.app.state.ctx
    guard = Mock(wraps=ctx.check_post)
    monkeypatch.setattr(ctx, "check_post", guard)
    assert f'<meta name="huo-projects" content="{ctx.csrf_token}">' in client.get("/pilot/").text
    for body in (READ, CREATE):
        for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
            without = {k: v for k, v in headers.items() if k != key}
            for bad in (without, {**headers, key: "wrong"}, [*headers.items(), (key, headers[key])]):
                assert client.post(API, headers=bad, json=body).status_code == status
        for bad in ({**headers, "Origin": BASE + ":8080"}, {**headers, "Origin": "https://127.0.0.1"},
                    {**headers, "Origin": "http://other.test", "X-Forwarded-Host": "other.test"},
                    {**headers, "Sec-Fetch-Site": "same-site"}, {**headers, "Sec-Fetch-Site": "cross-site"},
                    [*headers.items(), ("Host", "127.0.0.1"), ("Host", "127.0.0.1")],
                    [*headers.items(), ("Sec-Fetch-Site", "same-origin"), ("Sec-Fetch-Site", "same-origin")]):
            assert client.post(API, headers=bad, json=body).status_code == 403
        assert client.post(API, headers={**headers, "Host": "other.test"}, json=body).status_code == 400
        assert client.post(API, headers={**headers, "Authorization": "Bearer invalid"}, json=body).status_code == 401
    guard.reset_mock()
    for body, expected in ((READ, snapshot()), (CREATE, snapshot(1, DEMO_MAP=1))):
        response = client.post(API, headers={**headers, "Sec-Fetch-Site": "same-origin"}, json=body)
        assert response.status_code == 200 and response.json() == expected
        assert "no-store" in response.headers["cache-control"]
        assert all(response.headers[key] == headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build"))
    assert [call.args[1] for call in guard.call_args_list] == [ctx.csrf_token] * 2
    assert client.post("/logout", data={"csrf": ctx.csrf_token}).status_code == 303
    assert "huo-projects" not in client.get("/pilot/").text
    for body in (READ, SAVE):
        assert client.post(API, headers=headers, json=body).status_code == 401
    login(client, ctx)
    preview.rollback()
    assert client.post(API, headers=headers, json=READ).status_code == 409


def test_only_post_and_one_bounded_json_object(site):
    client, headers, _ = site
    for method in ("get", "put", "patch", "delete"):
        assert client.request(method, API, headers=headers).status_code == 405
    for path in (API + "/", API + "/atlas", "/api/projects", "/api/chat-projects", "/api/chat-projects/secrets",
                 "/pilot/api/browser", "/api/chat"):
        assert client.post(path, headers=headers, json=CREATE).status_code == 405
    assert client.post(API + "?name=x", headers=headers, json=CREATE).status_code == 422
    assert client.post(API, headers=headers, content=json.dumps(READ)).status_code == 415
    signed = {**headers, "Content-Type": "application/json"}
    duplicate = [*signed.items(), ("Content-Type", "application/json")]
    assert client.post(API, content=json.dumps(READ), headers=duplicate).status_code == 415
    assert client.post(API, content=" " * 4097, headers=signed).status_code == 413
    for raw in (b"\xff", "{", "null", "[]", "[" * 1800 + "]" * 1800,
                '{"repo":"beacon",' + json.dumps(CREATE)[1:],
                json.dumps(SAVE).replace('"agent":', '"agent":"gemini","agent":')):
        assert client.post(API, headers=signed, content=raw).status_code == 400
    assert client.post(API, headers=headers, json=READ).json() == snapshot()


def test_rollback_while_reading_a_write_cannot_save_it(site, monkeypatch):
    client, headers, preview = site
    parse = fixture._body

    async def rollback(request):
        body = await parse(request)
        preview.rollback()
        return body

    monkeypatch.setattr(fixture, "_body", rollback)
    assert client.post(API, headers=headers, json=SAVE).status_code == 409
    assert projects.rows(client.app.state.ctx.settings.data_dir)["sample/atlas"]["start"] == {}


def test_no_extra_missing_aliased_or_privileged_fields(site):
    client, headers, _ = site

    def reject(body):
        response = client.post(API, headers=headers, json=body)
        assert response.status_code == 400 and response.json() == {"detail": "Invalid project request"}

    for body in (READ, SAVE, CREATE, {**CREATE, "action": "rotate"}, {**CREATE, "action": "remove"}):
        for key in body:
            reject({k: v for k, v in body.items() if k != key})
        for extra in ({"value": "invented-input"}, {"mode": "host"}, {"sure": True}, {"path": "/tmp"}):
            reject(body | extra)
    for extra in ({"revision": 0}, {"repo": []}, {"repo": "Atlas"}, {"repo": "sample/atlas"}, {"repo": "../beacon"},
                  {"repo": "atlas "}, {"action": []}, {"action": "list"}, {"name": "DEMO_MAP"}):
        reject(READ | extra)
    for revision in (None, False, True, 0.0, -1, 2**53, "0", {}):
        reject(CREATE | {"revision": revision})
    for name in ("", "demo_map", "DEMO_MAP\n", "OPENAI_API_KEY", "PATH", "DEMO_OTHER", [], None):
        reject(CREATE | {"name": name})
    for key in CHOICE:
        reject(SAVE | {"defaults": {k: v for k, v in CHOICE.items() if k != key}})
        reject(SAVE | {"defaults": CHOICE | {key: []}})
    for extra in ({"mode": "full"}, {"asks": "auto"}, {"sure": True}, {"permissions": "host"},
                  {"agent": "gemini"}, {"agent": ""}, {"agent": "opencode"}, {"model": "Astra "},
                  {"model": ""}, {"effort": "xhigh"}, {"place": "host"}):
        reject(SAVE | {"defaults": CHOICE | extra})
    for bad in (None, [], EMPTY | {"effort": "low"}):
        reject(SAVE | {"defaults": bad})
    assert client.post(API, headers=headers, json=READ).json() == snapshot()


def test_defaults_use_baton_and_can_be_cleared_without_changing_permissions(site, monkeypatch):
    client, headers, _ = site
    data = client.app.state.ctx.settings.data_dir
    for revision, defaults in enumerate((CHOICE, dict(agent="gemini", model="Neon", effort="medium", place="folder"),
                                         dict(agent="claude-code", model="Opus", effort="low", place=""),
                                         CHOICE | {"effort": ""}, EMPTY | {"place": "copy"}, EMPTY)):
        response = client.post(API, headers=headers, json=SAVE | {"defaults": defaults, "revision": revision})
        assert response.json() == snapshot(revision + 1, defaults=defaults)
        assert projects.rows(data)["sample/atlas"]["start"] == {k: v for k, v in defaults.items() if v}
        assert client.post(API, headers=headers, json=READ).json() == response.json()
        assert client.post(API, headers=headers, json=READ | {"repo": "beacon"}).json() == snapshot(repo="beacon")
    monkeypatch.setattr(projects, "start", lambda raw: raw | {"mode": "full"})
    assert client.post(API, headers=headers, json=SAVE | {"revision": 6}).status_code == 403
    assert projects.rows(data)["sample/atlas"]["start"] == {}


def test_key_lifecycle_and_revisions_are_per_project(site):
    client, headers, _ = site

    def call(body, expected):
        response = client.post(API, headers=headers, json=body)
        if isinstance(expected, int):
            assert response.status_code == expected
        else:
            assert response.status_code == 200 and response.json() == expected

    beacon = {"repo": "beacon"}
    call(CREATE, snapshot(1, DEMO_MAP=1))
    call(CREATE | beacon | {"action": "rotate"}, 404)
    call(CREATE | beacon | {"action": "remove"}, 404)
    call(CREATE | beacon, snapshot(1, repo="beacon", DEMO_MAP=1))
    for stale in (SAVE, CREATE, CREATE | {"action": "rotate"}, CREATE | {"action": "remove"}, SAVE | {"revision": 2}):
        call(stale, 409)
    call(CREATE | {"revision": 1}, 409)
    call(CREATE | {"revision": 1, "action": "rotate"}, snapshot(2, DEMO_MAP=2))
    call(SAVE | {"revision": 2}, snapshot(3, defaults=CHOICE, DEMO_MAP=2))
    call(CREATE | {"revision": 3, "name": "DEMO_BUILD"}, snapshot(4, defaults=CHOICE, DEMO_BUILD=1, DEMO_MAP=2))
    call(CREATE | {"revision": 4, "action": "remove"}, snapshot(5, defaults=CHOICE, DEMO_BUILD=1))
    call(CREATE | {"revision": 5, "action": "remove"}, 404)
    call(CREATE | {"revision": 5}, snapshot(6, defaults=CHOICE, DEMO_BUILD=1, DEMO_MAP=1))
    call(READ | beacon, snapshot(1, repo="beacon", DEMO_MAP=1))
    call(READ, snapshot(6, defaults=CHOICE, DEMO_BUILD=1, DEMO_MAP=1))


def test_two_tabs_cannot_both_spend_one_revision(site):
    client, headers, _ = site

    def send(body):
        return client.post(API, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, [CREATE, SAVE]))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result.json() for result in results if result.status_code == 200)
    assert winner in (snapshot(1, DEMO_MAP=1), snapshot(1, defaults=CHOICE))
    assert send(READ).json() == winner


def test_generated_values_never_reach_responses_chat_logs_or_disk(site, monkeypatch, caplog):
    client, headers, _ = site
    data = client.app.state.ctx.settings.data_dir
    generated = []
    real_seal = fixture._MemorySealer.seal

    def observe(self, value, about):
        generated.append(value)
        return real_seal(self, value, about)

    monkeypatch.setattr(fixture._MemorySealer, "seal", observe)
    caplog.set_level(logging.DEBUG)
    typed = "rejected-typed-marker"
    responses = []
    for action, expected in ((CREATE | {"value": typed}, 400), (CREATE, 200),
                             (CREATE | {"revision": 1, "action": "rotate"}, 200),
                             (CREATE | {"repo": "beacon"}, 200),
                             (CREATE | {"name": "DEMO_REPORTS", "revision": 2}, 200)):
        response = client.post(API, headers=headers, json=action)
        assert response.status_code == expected
        responses.append(response)
    assert len(generated) == len(set(generated)) == 4
    for path in ("/api/chat-threads", "/api/chat-threads/pilot-a", "/api/chat-threads/pilot-b",
                 "/pilot/api/pilot-resources", "/pilot/api/pilot-details/pilot-a"):
        response = client.get(path, headers=headers)
        assert response.status_code == 200 and "DEMO_" not in response.text
        responses.append(response)
    surfaces = [r.content + repr(r.headers).encode() for r in responses]
    surfaces.extend(path.read_bytes() for path in data.rglob("*") if path.is_file())
    surfaces.append(caplog.text.encode())
    for marker in [*generated, typed.encode()]:
        for form in (marker, base64.b64encode(marker), marker.decode().encode("utf-16-le")):
            assert all(form not in surface for surface in surfaces)


def test_swapped_handles_and_modified_defaults_fail_closed(site):
    client, headers, _ = site
    data = client.app.state.ctx.settings.data_dir
    for repo in ("atlas", "beacon"):
        assert client.post(API, headers=headers, json=CREATE | {"repo": repo}).status_code == 200
    with db.connect(data) as conn:
        rows = conn.execute("SELECT repo, name, sealed FROM project_secrets ORDER BY repo").fetchall()
        assert [(row["repo"], row["name"]) for row in rows] == [("sample/atlas", "DEMO_MAP"), ("sample/beacon", "DEMO_MAP")]
        assert rows[0]["sealed"] != rows[1]["sealed"]
        conn.execute("UPDATE project_secrets SET sealed = ? WHERE repo = 'sample/beacon'", (rows[0]["sealed"],))
    assert client.post(API, headers=headers, json=READ).json() == snapshot(1, DEMO_MAP=1)
    projects.change(data, "sample/atlas", start={"mode": "host", "model": "untrusted"})
    for repo in ("atlas", "beacon"):
        for body in (READ, SAVE | {"revision": 1}):
            refused = client.post(API, headers=headers, json=body | {"repo": repo})
            assert refused.status_code == 409 and refused.json() == {"detail": "Project unavailable"}
