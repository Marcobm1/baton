"""HF-23. Exercise the file contract without starting lifespan, a server or an agent."""

from contextlib import closing
import hashlib
import os

import pytest
from starlette.testclient import TestClient

from baton import text_search, workbench
from hf22_server import rehearsal
from test_hf22_package import build, bundle  # noqa: F401
from test_hf22_session import login

BASE = "http://127.0.0.1"
API = "/pilot/api/files/"
GUIDE = "docs/guide.md"


@pytest.fixture
def site(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path, files=True)
    assert preview.activate(*bundle)
    assert app.state.hf23_root.is_relative_to(tmp_path)
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        headers = {"X-Huo-Pilot": bundle[1], "X-Huo-Build": preview.baseline["server"],
                   "Origin": BASE, "X-Baton-CSRF": app.state.ctx.csrf_token}
        yield client, app.state.hf23_root, headers, preview


def read(client, headers, path):
    result = client.get(API + "read", params={"path": path}, headers={"X-Huo-Pilot": headers["X-Huo-Pilot"]})
    assert result.status_code == 200
    assert result.headers["X-Huo-Pilot"] == headers["X-Huo-Pilot"]
    assert result.headers["X-Huo-Build"] and "no-store" in result.headers["cache-control"]
    item = result.json()
    assert set(item) == {"path", "kind", "text", "size", "cut", "mark"} and item["path"] == path
    return item


def test_default_rehearsal_never_enables_files(tmp_path, bundle):  # noqa: F811
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*bundle)
    assert not hasattr(app.state, "hf23_root")
    with closing(TestClient(app, base_url=BASE, follow_redirects=False)) as client:
        login(client, app.state.ctx)
        assert "huo-files" not in client.get("/pilot/").text
        pin = {"X-Huo-Pilot": bundle[1]}
        assert client.get(API + "tree", headers=pin).status_code == 404
        assert client.post(API + "save", headers=pin).status_code == 405


def test_tree_and_open_files_match_the_pilot(site, monkeypatch):
    client, root, headers, preview = site
    monkeypatch.setenv("PATH", "")
    entry = client.get("/pilot/")
    assert entry.text.count(f'<meta name="huo-files" content="{headers["X-Baton-CSRF"]}">') == 1
    assert "no-store" in entry.headers["cache-control"]
    assert b"huo-files" not in preview.active.files["index.html"]
    listing = client.get(API + "tree?path=", headers=headers)
    assert listing.json() == {"path": "", "more": False, "entries": [
        {"name": name, "dir": True, "ignored": False} for name in ("data", "docs", "src")]}
    assert listing.headers["X-Huo-Build"] == preview.baseline["server"]
    assert listing.headers["X-Huo-Pilot"] == headers["X-Huo-Pilot"]
    assert "no-store" in listing.headers["cache-control"]
    assert client.get(API + "tree?path=docs", headers=headers).json() == {
        "path": "docs", "more": False, "entries": [
            {"name": name, "dir": False, "ignored": False} for name in ("guide.md", "long.md", "navigation.md")]}
    excerpts = client.get("/pilot/api/pilot-resources", headers=headers).json()["files"]
    for excerpt in excerpts:
        item = read(client, headers, excerpt["path"])
        assert item["text"] == excerpt["excerpt"]
        assert item["kind"] == "text" and not item["cut"] and item["mark"]
        assert item["size"] == (root / item["path"]).stat().st_size
    long = read(client, headers, "docs/long.md")
    assert len(long["text"].splitlines()) == 200 and long["mark"]
    assert long["text"].splitlines()[179] == "Waypoint 180"
    assert "ready" in read(client, headers, "src/atlas.ts")["text"].splitlines()[1]


def test_search_is_literal_bounded_and_reads_the_live_files(site, monkeypatch):
    client, root, headers, _ = site
    monkeypatch.setenv("PATH", "")

    def search(q):
        return client.get(API + "search", params={"q": q}, headers=headers)

    assert search("NAVIGATION").json() == {"more": False, "hits": [
        {"path": "docs/navigation.md", "line": 0, "text": "docs/navigation.md"},
        {"path": "docs/navigation.md", "line": 1, "text": "# Navigation"}]}
    assert search(".*").json() == {"more": False, "hits": []}
    assert search("Ctrl+K").json()["hits"][0]["line"] == 2
    assert search("Waypoint 180").json() == {"more": False, "hits": [
        {"path": "docs/long.md", "line": 180, "text": "Waypoint 180"}]}
    page = search("waypoint").json()
    assert page["more"] and len(page["hits"]) == text_search.EACH
    assert not any(hit["path"] == "data/sample.bin" for hit in search("Atlas").json()["hits"])
    (root / GUIDE).write_text("x" * 800 + "needle" + "y" * 800, encoding="utf-8")
    hit, = search("needle").json()["hits"]
    assert hit["line"] == 1 and "needle" in hit["text"] and len(hit["text"]) <= text_search.WIDE
    for invalid in ("", " ", "two\nlines", "a" * 201):
        assert search(invalid).status_code == 422


def test_save_preserves_encoding_and_rejects_stale_edits(site):
    client, root, headers, preview = site
    target = root / GUIDE
    target.write_bytes(b"\xef\xbb\xbfFirst\r\nSecond\r\n")
    edit = {"path": GUIDE, "mark": read(client, headers, GUIDE)["mark"], "text": "First\nNew\n"}
    result = client.post(API + "save", headers=headers, json=edit)
    assert result.status_code == 200
    assert result.headers["X-Huo-Build"] == preview.baseline["server"]
    assert result.headers["X-Huo-Pilot"] == headers["X-Huo-Pilot"] and "no-store" in result.headers["cache-control"]
    assert target.read_bytes() == b"\xef\xbb\xbfFirst\r\nNew\r\n"
    assert result.json() == {"mark": read(client, headers, GUIDE)["mark"]}
    assert result.json()["mark"] != edit["mark"]
    too_many_lines = {**edit, **result.json(), "text": "\n" * (workbench.MAX_TEXT // 2)}
    assert client.post(API + "save", headers=headers, json=too_many_lines).status_code == 413
    assert target.read_bytes() == b"\xef\xbb\xbfFirst\r\nNew\r\n"
    assert client.post(API + "save", headers=headers, json=edit).status_code == 409
    target.write_bytes(b"Changed outside the browser")
    response = client.post(API + "save", headers=headers, json={**edit, **result.json()})
    assert response.status_code == 409 and response.json()["detail"] == "changed"
    assert target.read_bytes() == b"Changed outside the browser"


def test_session_digest_build_origin_and_csrf_are_all_required(site):
    client, root, headers, _ = site
    before = (root / GUIDE).read_bytes()
    edit = {"path": GUIDE, "text": "forbidden", "mark": read(client, headers, GUIDE)["mark"]}
    for key in ("X-Huo-Pilot", "X-Huo-Build", "X-Baton-CSRF", "Origin"):
        other = headers.copy()
        del other[key]
        for bad in (other, {**other, key: "invalid"}):
            expected = 409 if key in ("X-Huo-Pilot", "X-Huo-Build") else 403
            assert client.post(API + "save", headers=bad, json=edit).status_code == expected
    for key in ("X-Huo-Pilot", "X-Huo-Build"):
        duplicate = [*headers.items(), (key, "stale")]
        assert client.post(API + "save", headers=duplicate, json=edit).status_code == 409
    for origin in ("https://127.0.0.1", "http://127.0.0.1:8000", "http://outside.invalid"):
        bad = {**headers, "Origin": origin, "X-Forwarded-Host": "outside.invalid"}
        assert client.post(API + "save", headers=bad, json=edit).status_code == 403
        assert client.get(API + "tree", headers=bad).status_code == 403
    assert client.post("/api/workbench/file", headers=headers, json=edit).status_code == 405
    assert client.post("/api/chat-threads", headers=headers, json=edit).status_code == 405
    assert client.get(API + "tree").status_code == 409
    assert client.post("/logout", data={"csrf": headers["X-Baton-CSRF"]}).status_code == 303
    assert client.post(API + "save", headers=headers, json=edit).status_code == 401
    for url in ("/pilot/", API + "tree", API + "read?path=" + GUIDE, API + "search?q=atlas"):
        result = client.get(url, headers={} if url == "/pilot/" else headers)
        assert result.status_code == 303 and result.headers["location"].startswith("/login?")
        assert headers["X-Baton-CSRF"] not in result.text
    assert (root / GUIDE).read_bytes() == before


def test_rollback_blocks_a_tab_that_still_has_the_token(site):
    client, root, headers, preview = site
    before = (root / GUIDE).read_bytes()
    edit = {"path": GUIDE, "mark": read(client, headers, GUIDE)["mark"], "text": "too late"}
    preview.rollback()
    assert client.get("/pilot/").headers["location"] == "/chat"
    for path in ("tree", "read?path=" + GUIDE, "search?q=ready"):
        assert client.get(API + path, headers=headers).status_code == 409
    assert client.post(API + "save", headers=headers, json=edit).status_code == 409
    assert (root / GUIDE).read_bytes() == before


def test_hidden_paths_and_external_files_never_enter_the_contract(site):
    client, root, headers, _ = site
    outside = root.parent / "outside.txt"
    for target in (outside, root / ".env", root / "docs/private.key", root / "docs/extra.md"):
        target.write_bytes(b"hidden-marker")
    for path in (str(outside), "../outside.txt", r"..\outside.txt", "/docs/guide.md", "docs/../docs/guide.md",
                 ".git/config", ".env", "docs/private.key", "docs/extra.md", "docs/guide.md:stream", "docs/guide.md."):
        assert client.get(API + "read", params={"path": path}, headers=headers).status_code == 404
        assert client.get(API + "tree", params={"path": path}, headers=headers).status_code == 404
        edit = {"path": path, "text": "forbidden", "mark": hashlib.sha256(b"hidden-marker").hexdigest()}
        assert client.post(API + "save", headers=headers, json=edit).status_code == 404
    assert "private.key" not in client.get(API + "tree?path=docs", headers=headers).text
    assert not client.get(API + "search?q=hidden-marker", headers=headers).json()["hits"]
    assert outside.read_bytes() == b"hidden-marker"


def test_replaced_files_cannot_follow_links(site):
    client, root, headers, _ = site
    outside = root.parent / "outside.txt"
    outside.write_bytes(b"link-marker")
    target = root / GUIDE
    target.unlink()
    target.hardlink_to(outside)
    edit = {"path": GUIDE, "text": "forbidden", "mark": hashlib.sha256(outside.read_bytes()).hexdigest()}

    def denied():
        assert client.get(API + "read?path=" + GUIDE, headers=headers).status_code == 404
        assert client.post(API + "save", headers=headers, json=edit).status_code == 404
        assert "guide.md" not in client.get(API + "tree?path=docs", headers=headers).text
        assert not client.get(API + "search?q=link-marker", headers=headers).json()["hits"]
        assert outside.read_bytes() == b"link-marker"

    denied()
    target.unlink()
    if os.name != "nt":
        for destination in (outside, root / "docs/long.md"):
            target.symlink_to(destination)
            denied()
            target.unlink()

    redirected = root.parent / "redirected"
    redirected.mkdir()
    (redirected / "guide.md").write_bytes(outside.read_bytes())
    docs = root / "docs"
    docs.rename(root / "original")
    if os.name == "nt":
        import _winapi  # Directory junctions need no Developer Mode.

        _winapi.CreateJunction(str(redirected), str(docs))
    else:
        docs.symlink_to(redirected, target_is_directory=True)
    assert client.get(API + "tree?path=docs", headers=headers).status_code == 404
    denied()
    assert (redirected / "guide.md").read_bytes() == b"link-marker"


def test_read_only_types_cannot_be_overwritten_even_with_the_disk_hash(site):
    client, root, headers, _ = site
    (root / GUIDE).write_bytes(b"unexpected\0binary")
    (root / "docs/long.md").write_bytes(b"a" * (workbench.MAX_TEXT + 1))
    for path in ("data/large.txt", "data/sample.bin", GUIDE, "docs/long.md"):
        before = (root / path).read_bytes()
        item = read(client, headers, path)
        assert item["mark"] == "" and item["size"] == len(before)
        if path in {"data/large.txt", "docs/long.md"}:
            assert item["cut"] and item["kind"] == "text" and len(item["text"]) == workbench.MAX_TEXT
        else:
            assert item["kind"] == "binary" and item["text"] == "" and not item["cut"]
        edit = {"path": path, "text": "forbidden", "mark": hashlib.sha256(before).hexdigest()}
        assert client.post(API + "save", headers=headers, json=edit).status_code == 403
        assert (root / path).read_bytes() == before


def test_invalid_edits_leave_disk_untouched(site):
    client, root, headers, _ = site
    before = (root / GUIDE).read_bytes()
    edit = {"path": GUIDE, "text": "new", "mark": read(client, headers, GUIDE)["mark"]}
    for bad in ({}, {"mark": ""}, {"text": "x\0"}, {"path": None}, {"folder": "elsewhere"}):
        body = {**edit, **bad} if bad else {}
        assert client.post(API + "save", headers=headers, json=body).status_code == 400
    assert client.post(API + "save", headers=headers, data=edit).status_code == 415
    edit["text"] = "é" * (workbench.MAX_TEXT // 2 + 1)
    assert client.post(API + "save", headers=headers, json=edit).status_code == 413
    assert (root / GUIDE).read_bytes() == before
