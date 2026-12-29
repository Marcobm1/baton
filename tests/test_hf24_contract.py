"""HF-24. Signed-in review of invented Atlas changes without a server or lifespan."""

from contextlib import closing
import re
from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

import hf24_fixture
from baton import self_update, workbench
from hf22_server import rehearsal
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/review/"
ATLAS = "src/atlas.ts"
BINARY = "data/sample.bin"
META = '<meta name="huo-review" content="1">'


@pytest.fixture
def site(tmp_path, bundle, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("Review must never call Git")

    monkeypatch.setattr(self_update, "command", forbidden)
    monkeypatch.setattr(workbench, "git", forbidden)
    app, preview = rehearsal(tmp_path, review=True)
    assert preview.activate(*bundle)
    assert not hasattr(app.state, "hf23_root")
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        yield client, {"X-Huo-Pilot": bundle[1]}, preview


def read(site, route, **params):
    client, pin, preview = site
    response = client.get(API + route, params=params, headers=pin)
    assert response.status_code == 200
    assert response.headers["X-Huo-Pilot"] == pin["X-Huo-Pilot"]
    assert response.headers["X-Huo-Build"] == preview.baseline["server"]
    assert "private" in response.headers["cache-control"] and "no-store" in response.headers["cache-control"]
    return response.json()


def listing(site, source):
    result = read(site, "list", source=source)
    assert set(result) == {"source", "revision", "files"} and result["source"] == source
    assert re.fullmatch("[0-9a-f]{64}", result["revision"])
    return result


def lines(site, inventory, path=ATLAS):
    params = {"source": inventory["source"], "revision": inventory["revision"], "path": path}
    result = read(site, "patch", **params)
    rows = result.pop("lines")
    assert result == params
    return rows


def test_review_requires_opt_in_even_with_files(tmp_path, bundle, monkeypatch):  # noqa: F811
    monkeypatch.setattr(self_update.SelfUpdate, "git", lambda *_: "")
    app, preview = rehearsal(tmp_path, files=True)
    assert preview.activate(*bundle)
    assert not hasattr(app.state, "hf24_advance")
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        assert "huo-review" not in client.get("/pilot/").text
        for route in ("list", "patch"):
            assert client.get(API + route, headers={"X-Huo-Pilot": bundle[1]}).status_code == 404


def test_entry_and_lists_are_lazy(site):
    client, _, preview = site
    with patch.object(hf24_fixture, "_lines", wraps=hf24_fixture._lines) as render:
        entry = client.get("/pilot/?thread=pilot-a")
        assert entry.text.count(META) == 1 and "huo-files" not in entry.text
        assert "no-store" in entry.headers["cache-control"]
        assert b"huo-review" not in preview.active.files["index.html"]
        task = listing(site, "task")
        turn = listing(site, "turn")
        assert len(task["files"]) == 100 and len(turn["files"]) == 3
        paths = [item["path"] for item in task["files"]]
        assert len(set(paths)) == 100 and all("\t" not in path for path in paths)
        assert paths[:4] == [ATLAS, "docs/guide.md", "src/shortcuts.ts", BINARY]
        assert [item["path"] for item in turn["files"]] == paths[:3]
        assert task["revision"] != turn["revision"]
        render.assert_not_called()
        assert lines(site, turn)
        render.assert_called_once_with("turn", 0, ATLAS)


def test_all_patches_match_inventory_and_line_numbers(site):
    for source in ("task", "turn"):
        inventory = listing(site, source)
        for item in inventory["files"]:
            assert set(item) == {"path", "status", "added", "removed"}
            rows = lines(site, inventory, item["path"])
            added = sum(row["kind"] == "add" for row in rows)
            removed = sum(row["kind"] == "remove" for row in rows)
            assert (item["added"], item["removed"]) == (added, removed)
            if item["path"] == BINARY:
                assert item["status"] == "binary" and rows == []
                continue
            assert item["status"] == ("modified" if added and removed else "added" if added else "deleted")
            assert rows[0]["kind"] == "hunk"
            for row in rows:
                assert set(row) == {"kind", "old", "new", "text"}
                kind = row["kind"]
                if kind == "hunk":
                    assert row["old"] == row["new"] == 0
                    header = re.fullmatch(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", row["text"])
                    assert header
                    old, new = map(int, header.groups())
                    continue
                assert kind in ("context", "remove", "add")
                assert not row["text"].startswith(("+", "-"))
                assert row["old"] == (0 if kind == "add" else old)
                assert row["new"] == (0 if kind == "remove" else new)
                old += kind != "add"
                new += kind != "remove"
    assert {item["status"] for item in listing(site, "task")["files"]} == {"added", "deleted", "modified", "binary"}


def test_task_and_last_turn_have_distinct_bases_and_one_whitespace_pair(site):
    for source, threshold in (("task", ">= 96"), ("turn", ">= 160")):
        rows = lines(site, listing(site, source))
        assert sum(row["kind"] == "hunk" for row in rows) == 2
        pairs = [(left["text"], right["text"]) for left, right in zip(rows, rows[1:], strict=False)
                 if left["kind"] == "remove" and right["kind"] == "add"]
        assert len(pairs) == 3
        assert threshold in pairs[0][0] and "=== 160" in pairs[0][1]
        assert [(a, b) for a, b in pairs if a != b and a.strip() == b.strip()] == [
            ("    name: string;", "  name: string;")]
        assert "layer.maps === layer.checked" in pairs[-1][1]


@pytest.mark.parametrize("source,other", [("task", "turn"), ("turn", "task")])
def test_external_change_invalidates_only_one_comparison(site, source, other):
    client, pin, _ = site
    initial, untouched = listing(site, source), listing(site, other)
    original, stable = lines(site, initial), lines(site, untouched)
    client.app.state.hf24_advance(source)
    current = listing(site, source)
    assert current["revision"] != initial["revision"]
    assert lines(site, current) != original
    assert listing(site, other) == untouched and lines(site, untouched) == stable
    for revision in (initial["revision"], untouched["revision"]):
        for path in (ATLAS, "docs/guide.md"):
            params = {"source": source, "revision": revision, "path": path}
            stale = client.get(API + "patch", headers=pin, params=params)
            assert stale.status_code == 409 and "lines" not in stale.json()
            assert "no-store" in stale.headers["cache-control"]


def test_rehearsals_and_edits_do_not_share_state(site, tmp_path, bundle):  # noqa: F811
    client, pin, _ = site
    initial = listing(site, "task")
    original = lines(site, initial)
    client.app.state.hf24_advance("task")
    app, preview = rehearsal(tmp_path, review=True, files=True)
    assert preview.activate(*bundle)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as second:
        login(second, app.state.ctx)
        entry = second.get("/pilot/")
        assert META in entry.text and "huo-files" in entry.text
        (app.state.hf23_root / ATLAS).write_text("Private local edit", encoding="utf-8")
        isolated = second, pin, preview
        assert listing(isolated, "task") == initial
        assert lines(isolated, initial) == original


def test_only_fixed_sources_and_exact_paths_are_accepted(site):
    client, pin, _ = site
    turn = listing(site, "turn")
    params = {"source": "turn", "revision": turn["revision"], "path": ATLAS}
    for path in (BINARY, ".env", ".git/config", "../src/atlas.ts", r"src\atlas.ts", "src/atlas.ts\t",
                 "/src/atlas.ts", "src/./atlas.ts", "src/atlas.ts:stream", "src/atlas.ts\0", "x" * 2048):
        result = client.get(API + "patch", headers=pin, params={**params, "path": path})
        assert result.status_code == 404 and path not in result.text
    for route, fields in (("list", {"source": "task"}), ("patch", params)):
        for bad in ({}, {**fields, "source": "branch"}, {**fields, "source": ["task", "turn"]},
                    {**fields, "thread": "pilot-b"}, {**fields, "annotation": "private"}):
            result = client.get(API + route, headers=pin, params=bad)
            assert result.status_code == 422 and "private" not in result.text
        for method in ("HEAD", "POST", "PUT", "DELETE", "PATCH"):
            assert client.request(method, API + route, headers=pin, params=fields).status_code == 405
    assert client.post(API + "advance", headers=pin).status_code == 405
    assert client.get(API + "annotations", headers=pin).status_code == 404
    assert listing(site, "turn") == turn


@pytest.mark.parametrize("rollback", [True, False])
def test_session_release_build_and_origin(site, rollback):
    client, pin, preview = site
    revision = listing(site, "task")["revision"]
    routes = [(API + "list", {"source": "task"}),
              (API + "patch", {"source": "task", "revision": revision, "path": ATLAS})]
    for url, params in routes:
        valid = {**pin, "Origin": BASE, "Sec-Fetch-Site": "same-origin", "X-Huo-Build": preview.baseline["server"]}
        assert client.get(url, params=params, headers=valid).status_code == 200
        for bad, status in [({}, 409), ({"X-Huo-Pilot": "other"}, 409), ({**pin, "X-Huo-Build": "old"}, 409),
                            ({**pin, "Origin": "https://127.0.0.1"}, 403), ({**pin, "Origin": BASE + ":8888"}, 403),
                            ({**pin, "Origin": "null"}, 403), ({**pin, "Sec-Fetch-Site": "cross-site"}, 403),
                            ({**pin, "Host": "outside.invalid"}, 400)]:
            assert client.get(url, params=params, headers=bad).status_code == status
    if rollback:
        preview.rollback()
        assert client.get("/pilot/").headers["location"] == "/chat"
    else:
        assert client.post("/logout", data={"csrf": client.app.state.ctx.csrf_token}).status_code == 303
    for url, params in routes:
        result = client.get(url, params=params, headers=pin)
        if rollback:
            assert result.status_code == 409
        else:
            assert result.status_code == 303 and result.headers["location"].startswith("/login?")
        assert ATLAS not in result.text
