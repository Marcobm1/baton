"""HF-25. Exercise the signed-in Git pilot entirely inside the disposable profile."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import re

import pytest
from starlette.testclient import TestClient

from hf22_server import rehearsal
from hf25_fixture import _git
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/git"
GUIDE, SOURCE = "docs/guide.md", "src/atlas.ts"


@pytest.fixture
def site(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, git=True)
    root = app.state.hf25_root
    assert root.is_relative_to(tmp_path) and preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        headers = {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"],
                   "Origin": BASE, "X-Baton-CSRF": app.state.ctx.csrf_token}
        yield client, headers, root, preview


def read(site, project="atlas"):
    client, headers, root, _ = site
    pin = {key: headers[key] for key in ("X-Huo-Pilot", "X-Huo-Build")}
    response = client.get(API, params={"project": project}, headers=pin)
    assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    assert all(response.headers[key] == value for key, value in pin.items())
    assert str(root).replace("\\", "\\\\") not in response.text and "sample/" not in response.text
    state = response.json()
    assert set(state) == {"project", "revision", "local", "copy", "setup", "checks"}
    assert state["project"] == project and re.fullmatch("[0-9a-f]{64}", state["revision"])
    for checkout in (state["local"], state["copy"]):
        if checkout is not None:
            assert set(checkout) == {"branch", "head", "branches", "files", "subject"}
            assert re.fullmatch("[0-9a-f]{40}(?:[0-9a-f]{24})?", checkout["head"])
            assert checkout["branch"] in checkout["branches"] and checkout["subject"]
    return state


def action(site, state, action, target="local", *, status=200, **extra):
    client, headers, _, _ = site
    body = dict(project=state["project"], revision=state["revision"], target=target, action=action, **extra)
    response = client.post(API, json=body, headers=headers)
    assert response.status_code == status, response.text
    if status == 200:
        updated = response.json()
        assert updated["revision"] != state["revision"] and updated["project"] == state["project"]
        assert response.headers["X-Huo-Pilot"] == headers["X-Huo-Pilot"]
        assert response.headers["X-Huo-Build"] == headers["X-Huo-Build"]
        return updated


def test_git_is_opt_in(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, review=True)
    assert preview.activate(*bundle) and not hasattr(app.state, "hf25_root")
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        assert "huo-git" not in client.get("/pilot/").text
        assert client.get(API, headers={"X-Huo-Pilot": bundle[1]}).status_code == 404
        assert client.post(API, headers={"X-Huo-Pilot": bundle[1]}).status_code == 405


def test_inventory_local_branches_and_project_isolation(site):
    client, headers, root, preview = site
    entry = client.get("/pilot/")
    assert entry.text.count(f'<meta name="huo-git" content="{headers["X-Baton-CSRF"]}">') == 1
    assert b"huo-git" not in preview.active.files["index.html"]
    atlas, beacon, plain = [read(site, name) for name in ("atlas", "beacon", "folder")]
    for state in (atlas, beacon, plain):
        assert state["setup"] == "none" and state["checks"] == 0 and state["copy"] is None
    assert plain["local"] is None and not (root / "folder/.git").exists()
    action(site, plain, "script", status=400)
    action(site, plain, "copy", branch="maps", base="main", status=400)
    assert atlas["local"]["branch"] == "layout"
    assert atlas["local"]["branches"] == ["layout", "main", "release/atlas"]
    assert atlas["local"]["files"] == [{"path": p, "status": "modified"} for p in (GUIDE, SOURCE)]
    assert beacon["local"]["branch"] == "arrivals" and beacon["local"]["files"] == []
    assert beacon["local"]["branches"] == ["arrivals", "main"]
    action(site, {**beacon, "revision": atlas["revision"]}, "script", status=409)
    action(site, atlas, "switch", branch="main", status=400)
    action(site, atlas, "create", branch="new", status=400)
    switched = action(site, beacon, "switch", branch="main")
    assert switched["local"]["branch"] == "main"
    created = action(site, switched, "create", branch="Team/flight_v2.0-1")
    assert created["local"]["head"] == switched["local"]["head"]
    assert _git(root / "beacon", "branch", "--show-current") == "Team/flight_v2.0-1"
    assert read(site) == atlas and read(site, "folder") == plain


def test_selected_commit_keeps_staged_files_and_detects_a_second_edit(site):
    _, _, root, _ = site
    folder = root / "atlas"
    _git(folder, "add", "--", SOURCE)
    before = read(site)
    (folder / GUIDE).write_bytes(b"Newer draft\n")
    action(site, before, "commit", paths=[GUIDE], message="Old tab", status=409)
    current = read(site)
    assert current["local"]["files"] == before["local"]["files"]
    for paths in ([], [GUIDE, GUIDE], ["../guide.md"], [".env"], [".git/config"], ["src/shortcuts.ts"], ["*"]):
        action(site, current, "commit", paths=paths, message="Refused", status=400)
    for text in ("", "a" * 201, "first\nsecond", "\tmessage", "x\x7f", "bad\0"):
        action(site, current, "commit", paths=[GUIDE], message=text, status=400)
    message = "Update guide & keep maps"
    updated = action(site, current, "commit", paths=[GUIDE], message=message)
    assert updated["local"]["subject"] == message and updated["local"]["head"] != current["local"]["head"]
    assert updated["local"]["files"] == [{"path": SOURCE, "status": "modified"}]
    assert _git(folder, "show", "HEAD:" + GUIDE) == "Newer draft"
    assert _git(folder, "diff", "--cached", "--name-only") == SOURCE
    assert _git(folder, "log", "-1", "--format=%an %ae") == "Pilot pilot@example.invalid"
    action(site, current, "commit", paths=[SOURCE], message="Stale", status=409)
    assert read(site) == updated
    copied = action(site, updated, "copy", branch="from-main", base="main")
    assert copied["copy"]["head"] == before["local"]["head"] != updated["local"]["head"]
    assert (root / "atlas-copy" / GUIDE).read_bytes() == b"# Atlas\n"


def test_dirty_local_copy_has_its_own_files_and_setup_and_keeps_its_branch(site):
    _, _, root, _ = site
    local, copy = root / "atlas", root / "atlas-copy"
    before = read(site)
    saved = (local / GUIDE).read_bytes()
    state = action(site, before, "copy", branch="change/map", base="release/atlas")
    assert state["setup"] == "pending" and state["checks"] == 0
    assert state["copy"]["branch"] == "change/map" and state["copy"]["files"] == []
    assert state["copy"]["branches"] == state["local"]["branches"]
    assert state["copy"]["head"] == _git(local, "rev-parse", "release/atlas")
    assert (copy / ".git").is_file() and (copy / GUIDE).read_bytes() != saved
    assert state["local"]["files"] == before["local"]["files"]
    action(site, state, "copy", base="main", branch="other", status=400)
    action(site, state, "script", "copy", status=400)
    failed = action(site, state, "setup", "copy")
    assert failed["setup"] == "failed" and failed["checks"] == 0
    action(site, failed, "script", "copy", status=400)
    ready = action(site, failed, "setup", "copy")
    assert ready["setup"] == "ready" and ready["checks"] == 0
    files = {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in root.rglob("*") if f.is_file()}
    checked = action(site, ready, "script", "copy")
    assert checked == {**ready, "checks": 1, "revision": checked["revision"]}
    assert {f: (f.read_bytes(), f.stat().st_mtime_ns) for f in root.rglob("*") if f.is_file()} == files
    (copy / GUIDE).unlink()
    (copy / "src/shortcuts.ts").write_bytes(b"export const key = 1;\n")
    dirty = read(site)
    assert dirty["copy"]["files"] == [{"path": GUIDE, "status": "deleted"},
                                     {"path": "src/shortcuts.ts", "status": "added"}]
    action(site, dirty, "remove", "copy", status=400)
    committed = action(site, dirty, "commit", "copy", paths=[GUIDE, "src/shortcuts.ts"], message="Change copy")
    assert committed["copy"]["files"] == [] and committed["local"] == checked["local"]
    removed = action(site, committed, "remove", "copy")
    assert removed["copy"] is None and removed["setup"] == "none" and not copy.exists()
    assert "change/map" in removed["local"]["branches"] and (local / GUIDE).read_bytes() == saved
    assert _git(local, "rev-parse", "change/map") == committed["copy"]["head"]


def test_beacon_refuses_held_branch_locked_or_redirected_copy(site):
    _, _, root, _ = site
    repo, copy = root / "beacon", root / "beacon-copy"
    state = action(site, read(site, "beacon"), "copy", base="main", branch="gate")
    action(site, state, "switch", branch="gate", status=400)
    action(site, state, "create", branch="GATE", status=400)
    ready = action(site, state, "setup", "copy")
    assert ready["setup"] == "ready" and ready["checks"] == 0
    ready = action(site, ready, "script", "copy")
    assert ready["checks"] == 1 and read(site)["checks"] == 0
    _git(repo, "worktree", "lock", str(copy))
    action(site, ready, "remove", "copy", status=400)
    assert copy.is_dir()
    _git(repo, "worktree", "unlock", str(copy))
    pointer = copy / ".git"
    # Git for Windows hides this file. Open the existing file without O_CREAT.
    with pointer.open("r+b") as stream:
        stream.write(b"gitdir: ../atlas/.git\n")
        stream.truncate()
    action(site, ready, "remove", "copy", status=400)
    assert (copy / GUIDE).exists() and read(site)["local"]["branch"] == "layout"


def test_session_pins_origin_and_csrf(site):
    client, headers, _, preview = site
    state = read(site)
    body = dict(project="atlas", revision=state["revision"], target="local", action="script")
    for key, status in (("X-Huo-Pilot", 409), ("X-Huo-Build", 409), ("Origin", 403), ("X-Baton-CSRF", 403)):
        without = {k: v for k, v in headers.items() if k != key}
        for bad in (without, {**headers, key: "invalid"}):
            assert client.post(API, json=body, headers=bad).status_code == status
            if key.startswith("X-Huo"):
                assert client.get(API + "?project=atlas", headers=bad).status_code == status
    for extra in ({"Origin": BASE + ":8080"}, {"Sec-Fetch-Site": "cross-site"}):
        bad = {**headers, **extra}
        assert client.get(API + "?project=atlas", headers=bad).status_code == 403
        assert client.post(API, json=body, headers=bad).status_code == 403
    assert read(site) == state
    assert client.post("/logout", data={"csrf": headers["X-Baton-CSRF"]}).status_code == 303
    assert client.get(API + "?project=atlas", headers=headers).status_code == 303
    assert client.post(API, json=body, headers=headers).status_code == 401
    login(client, client.app.state.ctx)
    preview.rollback()
    assert client.post(API, json=body, headers=headers).status_code == 409


def test_exact_schema_and_local_names_only(site):
    client, headers, _, _ = site
    state = read(site, "beacon")
    body = dict(project="beacon", revision=state["revision"], target="local", action="script")
    for query in ("", "?project=atlas&project=beacon", "?project=atlas&path=.", "?project=sample/atlas", "?project=../"):
        assert client.get(API + query, headers=headers).status_code in (400, 422)
    assert client.post(API + "?project=atlas", headers=headers, json=body).status_code == 422
    assert client.post(API, headers=headers, data=body).status_code == 415
    assert client.post(API, headers=headers, content=json.dumps(body)).status_code == 415
    raw = '{"project":"atlas",' + json.dumps(body)[1:]
    assert client.post(API, headers={**headers, "Content-Type": "application/json"}, content=raw).status_code == 400
    for bad in ({"path": "."}, {"key": "sample/atlas"}, {"command": "run"}, {"action": "push"}, {"target": "other"},
                {"action": "setup"}, {"action": "remove"}, {"action": "copy"}, {"action": []}, {"project": None},
                {"action": "commit", "message": "test", "paths": [[]]}, {"revision": "A" * 64}):
        assert client.post(API, headers=headers, json={**body, **bad}).status_code == 400
    for name in ("", "-b", "HEAD", "head", "a..b", "a.b.", "a.lock", "a.lock/ok", "/x", "x/", "a//b",
                 "one/_two", "a\\b", "a b", "a~1", "é", "a\n", "a" * 81):
        action(site, state, "create", branch=name, status=400)
    action(site, state, "copy", base="main~1", branch="test", status=400)
    action(site, state, "copy", "copy", base="main", branch="test", status=400)
    assert read(site, "beacon") == state


def test_two_tabs_cannot_repeat_the_same_action(site):
    client, headers, _, _ = site
    state = read(site)
    body = dict(project="atlas", revision=state["revision"], target="local", action="script")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(API, json=body, headers=headers).status_code, range(2)))
    assert sorted(results) == [200, 409] and read(site)["checks"] == 1


def test_unknown_files_links_and_repository_config_are_refused(site):
    client, headers, root, _ = site
    local = root / "atlas"
    before = read(site)
    unknown = local / ".env"
    unknown.write_bytes(b"private-marker")
    result = client.get(API + "?project=atlas", headers=headers)
    assert result.status_code == 400 and "private-marker" not in result.text and ".env" not in result.text
    unknown.unlink()
    guide = local / GUIDE
    original = guide.read_bytes()
    guide.unlink()
    guide.hardlink_to(root / "beacon" / GUIDE)
    action(site, before, "commit", paths=[GUIDE], message="Unsafe link", status=400)
    guide.unlink()
    guide.write_bytes(original)
    _git(local, "config", "--local", "filter.demo.clean", "unexpected")
    action(site, before, "commit", paths=[GUIDE], message="Unsafe config", status=400)
    assert guide.read_bytes() == original
