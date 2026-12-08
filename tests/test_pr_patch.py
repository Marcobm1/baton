"""GN-84: read-only patch view of a task's pull request, pinned to one commit."""

from __future__ import annotations

import os
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from baton import pr_patch
from baton.config import Settings
from baton.github import API, Hub
from baton.i18n import strings
from baton.task_store import Task, TaskStore
from baton.web import create_app

HEAD = "a" * 40
BASE = "b" * 40
NEWER = "c" * 40


def _files() -> list[dict]:
    return [
        {"filename": "baton/app.py", "status": "modified", "additions": 2, "deletions": 1,
         "patch": "@@ -1,3 +1,4 @@\n import os\n-x = 1\n+x = 2\n+y = '<script>alert(1)</script>'\n\\ No newline at end of file"},
        {"filename": "docs/new & odd #name.md", "status": "added", "additions": 1, "deletions": 0,
         "patch": "@@ -0,0 +1 @@\n+hello"},
        {"filename": "img/logo.png", "status": "added", "additions": 0, "deletions": 0},
        {"filename": "src/new.py", "previous_filename": "src/old.py", "status": "renamed",
         "additions": 0, "deletions": 0},
        {"filename": "big.txt", "status": "modified", "additions": 2000, "deletions": 0,
         "patch": "@@ -0,0 +1,2000 @@\n" + "\n".join("+line" for _ in range(2000))},
    ]


class FakeGitHub:
    """PR and compare endpoints; `head` is the PR's current head commit."""

    def __init__(self, *, head: str = HEAD, compare_status: int = 200, pr_status: int = 200, files=None):
        self.head = head
        self.compare_status = compare_status
        self.pr_status = pr_status
        self.files = _files() if files is None else files
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(path)
        if "/compare/" in path:
            if self.compare_status != 200:
                return httpx.Response(self.compare_status, json={"message": "nope"})
            return httpx.Response(200, json={"files": self.files})
        if path.endswith("/check-runs"):
            return httpx.Response(200, json={"check_runs": []})
        if path.endswith("/status"):
            return httpx.Response(200, json={"statuses": []})
        if "/pulls/" in path:
            if self.pr_status != 200:
                return httpx.Response(self.pr_status, json={"message": "nope"})
            return httpx.Response(200, json={
                "state": "open", "merged": False, "draft": False, "mergeable": True,
                "mergeable_state": "clean", "head": {"sha": self.head}, "base": {"sha": BASE},
            })
        return httpx.Response(404)


def _setup(tmp_path, monkeypatch, fake: FakeGitHub, *, lang="en", token="ghp_test_token", **task_kw):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", no_projects)
    monkeypatch.setattr(Hub, "_client", lambda self: httpx.AsyncClient(
        base_url=API, transport=httpx.MockTransport(fake.handler)))
    app = create_app(Settings(data_dir=tmp_path, github_token=token, lang=lang, self_update=False))
    store = TaskStore(tmp_path)
    fields = dict(id="t-pr", repo="u/demo", title="Patch view", details="", agent="codex", where="local",
                  created_at=1.0, finished_at=2.0, status="done", merged=False,
                  pr_url="https://github.com/u/demo/pull/42")
    store.save(Task(**(fields | task_kw)))
    return TestClient(app), store


def _patch_url(page: str, name: str) -> str:
    urls = re.findall(r'data-patch="([^"]+)"', page)
    match = next(u for u in urls if u.endswith("path=" + name))
    return match.replace("&amp;", "&")


def test_trim_files_applies_limits_and_reasons():
    files = pr_patch.trim_files(_files() + [{"status": "added"}])   # no filename: dropped
    by = {f["path"]: f for f in files}
    assert list(by) == ["baton/app.py", "docs/new & odd #name.md", "img/logo.png", "src/new.py", "big.txt"]
    assert by["baton/app.py"]["missing"] == "" and by["baton/app.py"]["patch"]
    assert by["img/logo.png"]["missing"] == "no_diff"
    assert by["src/new.py"]["previous_path"] == "src/old.py"
    assert by["big.txt"]["missing"] == "too_large" and by["big.txt"]["patch"] is None
    assert by["big.txt"]["lines"] == 2001


def test_trim_files_stops_keeping_patches_past_the_total_limit():
    chunk = "@@ -0,0 +1 @@\n+" + "x" * 100_000
    raw = [{"filename": f"f{i}.txt", "status": "added", "additions": 1, "deletions": 0, "patch": chunk}
           for i in range(30)]
    files = pr_patch.trim_files(raw)
    kept = [f for f in files if f["patch"]]
    assert 0 < len(kept) < 30
    assert sum(len(f["patch"]) for f in kept) <= pr_patch.TOTAL_MAX_BYTES
    assert all(f["missing"] == "too_large" for f in files if not f["patch"])


def test_patch_lines_kinds():
    kinds = [k for k, _, _ in pr_patch.patch_lines("@@ -1 +1 @@\n ctx\n-old\n+new\n\\ No newline at end of file")]
    assert kinds == ["hunk", "ctx", "del", "add", "meta"]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_page_offers_the_pr_files_at_the_shown_commit_without_extra_calls(tmp_path, monkeypatch, lang):
    fake = FakeGitHub()
    client, _store = _setup(tmp_path, monkeypatch, fake, lang=lang,
                            diff_stat={"files": 1, "insertions": 2, "deletions": 1,
                                       "paths": [{"path": "baton/app.py", "ins": 2, "del": 1, "binary": False}]})
    t = strings(lang)
    page = client.get("/tasks/t-pr").text
    assert f'data-src="/tasks/t-pr/pr-files?sha={HEAD}"' in page
    assert t["pr_files_title"] in page
    assert "/static/pr-patch.js" in page
    assert "<code>baton/app.py</code>" in page          # the recorded list stays without scripts
    # GN-85's calls only: the files are read when the list opens, not with the page.
    assert not any("/compare/" in c for c in fake.calls)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_files_list_and_patches_on_demand(tmp_path, monkeypatch, lang):
    fake = FakeGitHub()
    client, _store = _setup(tmp_path, monkeypatch, fake, lang=lang)
    t = strings(lang)

    res = client.get(f"/tasks/t-pr/pr-files?sha={HEAD}")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    html = res.text
    assert t["pr_files_at"].format(n=5) in html and f"<code>{HEAD[:7]}</code>" in html
    assert t["pr_files_pushed"] not in html
    assert "src/old.py → src/new.py" in html
    assert t["pr_file_added"] in html and t["pr_file_renamed"] in html
    assert "https://github.com/u/demo/pull/42/files" in html
    assert "docs/new &amp; odd #name.md" in html
    assert 'path=docs/new%20%26%20odd%20%23name.md' in html   # quoted inside the patch URL
    assert "@@ -1,3" not in html                             # patches are not in the list
    assert fake.calls[-1] == f"/repos/u/demo/compare/{BASE}...{HEAD}"

    calls = len(fake.calls)
    patch = client.get(_patch_url(html, "baton/app.py"))
    assert patch.status_code == 200
    assert "private" in patch.headers["cache-control"]
    body = patch.text
    assert '<pre class="patch"' in body
    assert '<span class="pl pl-hunk"><span class="pl-t">@@ -1,3 +1,4 @@</span></span>' in body
    assert '<span class="pl-n" aria-hidden="true"></span><span class="pl-t">-x = 1</span>' in body
    assert '<span class="pl pl-add" data-line="2">' in body and '<span class="pl-t">+x = 2</span>' in body
    assert "<script>alert(1)</script>" not in body and "&lt;script&gt;" in body
    assert '<span class="pl pl-meta">' in body
    assert len(fake.calls) == calls                          # served from the commit's cache

    odd = client.get(_patch_url(html, "docs/new%20%26%20odd%20%23name.md"))
    assert '<span class="pl-t">+hello</span>' in odd.text

    big = client.get(_patch_url(html, "big.txt")).text
    assert t["pr_patch_too_large"].format(n=2001) in big and "pl-add" not in big
    assert t["pr_patch_none"] in client.get(_patch_url(html, "img/logo.png")).text


@pytest.mark.parametrize("lang", ["en", "es"])
def test_a_new_push_keeps_the_shown_commit_and_says_so(tmp_path, monkeypatch, lang):
    fake = FakeGitHub(head=NEWER)
    client, _store = _setup(tmp_path, monkeypatch, fake, lang=lang)
    t = strings(lang)
    html = client.get(f"/tasks/t-pr/pr-files?sha={HEAD}").text
    assert t["pr_files_pushed"] in html and t["pr_files_reload"] in html
    assert f"<code>{HEAD[:7]}</code>" in html
    assert fake.calls[-1] == f"/repos/u/demo/compare/{BASE}...{HEAD}"
    assert f"sha={HEAD}&amp;path=" in html


def test_without_a_shown_commit_the_current_head_is_used(tmp_path, monkeypatch):
    """A merged task's page reads no PR state on open; its list uses the PR's head."""
    fake = FakeGitHub()
    client, _store = _setup(tmp_path, monkeypatch, fake, merged=True)
    page = client.get("/tasks/t-pr").text
    assert 'data-src="/tasks/t-pr/pr-files"' in page
    assert fake.calls == []
    html = client.get("/tasks/t-pr/pr-files?sha=not-a-sha").text
    assert f"<code>{HEAD[:7]}</code>" in html
    assert strings("en")["pr_files_pushed"] not in html


def test_patch_cache_miss_reads_the_commit_again(tmp_path, monkeypatch):
    fake = FakeGitHub()
    client, _store = _setup(tmp_path, monkeypatch, fake)
    res = client.get("/tasks/t-pr/pr-files/patch", params={"sha": HEAD, "path": "baton/app.py"})
    assert res.status_code == 200 and "pl-add" in res.text
    assert fake.calls == ["/repos/u/demo/pulls/42", f"/repos/u/demo/compare/{BASE}...{HEAD}"]
    missing = client.get("/tasks/t-pr/pr-files/patch", params={"sha": HEAD, "path": "nope.py"})
    assert missing.status_code == 404


def test_patch_needs_a_full_commit_sha(tmp_path, monkeypatch):
    fake = FakeGitHub()
    client, _store = _setup(tmp_path, monkeypatch, fake)
    for sha in ("", "abc", "A" * 40, "../" + "a" * 37):
        assert client.get("/tasks/t-pr/pr-files/patch", params={"sha": sha, "path": "x"}).status_code == 400
    assert fake.calls == []


def test_github_errors_show_a_message_and_log_the_status(tmp_path, monkeypatch, caplog):
    fake = FakeGitHub(compare_status=500)
    client, _store = _setup(tmp_path, monkeypatch, fake)
    t = strings("en")
    html = client.get(f"/tasks/t-pr/pr-files?sha={HEAD}").text
    assert str(escape(t["pr_files_error"])) in html and 'role="alert"' in html
    assert "HTTP 500" in caplog.text
    patch = client.get("/tasks/t-pr/pr-files/patch", params={"sha": HEAD, "path": "baton/app.py"})
    assert patch.status_code == 200 and t["pr_patch_error"] in patch.text


def test_no_view_without_a_token_or_a_pr(tmp_path, monkeypatch):
    fake = FakeGitHub()
    client, store = _setup(tmp_path, monkeypatch, fake, token="")
    assert "data-src=" not in client.get("/tasks/t-pr").text
    assert client.get("/tasks/t-pr/pr-files").status_code == 404

    client, store = _setup(tmp_path, monkeypatch, fake, pr_url="")
    assert "pr-files" not in client.get("/tasks/t-pr").text
    assert client.get("/tasks/t-pr/pr-files").status_code == 404
    assert client.get("/tasks/missing/pr-files").status_code == 404


def test_hub_keeps_only_a_few_commits(monkeypatch):
    hub = Hub(Settings(github_token="x", self_update=False))
    for i in range(6):
        hub._remember_files(("u/demo", 1, f"{i:040x}"), [{"path": "a", "patch": None}])
    assert len(hub._pr_files) == 4
    assert ("u/demo", 1, f"{0:040x}") not in hub._pr_files
    assert hub.cached_pull_file("U/Demo", 1, f"{5:040x}", "a") == {"path": "a", "patch": None}


def test_patch_view_in_a_browser_at_360px(tmp_path, monkeypatch):
    """Open the list and one file's patch on a phone-wide page: no sideways scroll, no script errors."""
    pw = pytest.importorskip("playwright.sync_api")
    fake = FakeGitHub()
    long_line = "+" + "very_long_identifier_" * 20
    fake.files[0]["patch"] += "\n" + long_line
    client, _store = _setup(tmp_path, monkeypatch, fake)

    def serve(route):
        res = client.request(route.request.method, route.request.url, headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers.get("content-type", "text/plain"),
                      body=res.content)

    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        try:
            for scheme in ("light", "dark"):
                page = browser.new_page(viewport={"width": 360, "height": 780}, color_scheme=scheme)
                page.add_init_script("window.EventSource = undefined")
                page.route("http://testserver/**", serve)
                errors: list[str] = []
                page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)[:200]))
                page.goto("http://testserver/tasks/t-pr")
                compares = sum("/compare/" in c for c in fake.calls)
                page.locator("details.pr-files > summary").click()
                page.locator("details.pr-file").first.wait_for()
                assert page.locator("details.pr-file").count() == 5
                page.locator("details.pr-file").first.locator("summary").click()
                page.locator("pre.patch .pl-add").first.wait_for()
                assert page.locator("pre.patch .pl").count() == 7
                assert sum("/compare/" in c for c in fake.calls) == compares + (1 if scheme == "light" else 0)
                height = page.locator("details.pr-file").first.locator("summary").evaluate(
                    "el => el.getBoundingClientRect().height")
                assert height >= 44
                assert not page.evaluate("document.documentElement.scrollWidth > innerWidth + 2")
                assert not page.locator("pre.patch").evaluate("el => el.scrollWidth > el.clientWidth + 2")
                assert not errors, errors
                page.close()
        finally:
            browser.close()


def test_files_fragment_has_viewed_marks_and_a_storage_key(tmp_path, monkeypatch):
    """GN-120: each row carries its path and a Viewed button; the list key names the task and the commit."""
    client, _store = _setup(tmp_path, monkeypatch, FakeGitHub())
    html = client.get(f"/tasks/t-pr/pr-files?sha={HEAD}").text
    assert f'data-viewed-key="baton.pr-viewed:t-pr:{HEAD}"' in html
    assert html.count('class="pr-viewed"') == 5 and html.count("hidden>") >= 5   # shown only once scripts run
    assert 'data-path="baton/app.py"' in html
    assert strings("en")["pr_viewed_count"] in html
    es = _setup(tmp_path / "es", monkeypatch, FakeGitHub(), lang="es")[0]
    assert strings("es")["pr_viewed"] in es.get(f"/tasks/t-pr/pr-files?sha={HEAD}").text


def test_viewed_marks_and_sticky_header_in_a_browser_at_360px(tmp_path, monkeypatch):
    """GN-120: the file header stays pinned, the patch is not a nested scroller, Viewed folds and survives a reload."""
    pw = pytest.importorskip("playwright.sync_api")
    fake = FakeGitHub()
    fake.files[0]["patch"] = "@@ -1,80 +1,80 @@\n" + "\n".join(f"+line number {i}" for i in range(80))
    client, _store = _setup(tmp_path, monkeypatch, fake)

    def serve(route):
        res = client.request(route.request.method, route.request.url, headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers.get("content-type", "text/plain"),
                      body=res.content)

    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        try:
            page = browser.new_page(viewport={"width": 360, "height": 780})
            page.add_init_script("window.EventSource = undefined")
            page.route("http://testserver/**", serve)
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)[:200]))
            page.goto("http://testserver/tasks/t-pr")
            page.locator("details.pr-files > summary").click()
            first = page.locator("details.pr-file").first
            first.wait_for()
            assert page.locator(".pr-viewed-count").inner_text() == "0 of 5 viewed"
            first.locator("summary").click()
            page.locator("pre.patch .pl-add").first.wait_for()
            # No nested scroller: the page scrolls, not the patch box.
            assert page.locator("pre.patch").evaluate("el => el.scrollHeight <= el.clientHeight + 2")
            # Sticky: after scrolling into the middle of the patch the header is still on screen.
            page.locator("pre.patch .pl").nth(60).scroll_into_view_if_needed()
            top = first.locator("summary").evaluate("el => el.getBoundingClientRect().top")
            assert 0 <= top < 120, top
            # Viewed folds the file, marks the row and keeps the count.
            first.locator("button.pr-viewed").click()
            assert first.get_attribute("open") is None
            assert first.locator("button.pr-viewed").get_attribute("aria-pressed") == "true"
            assert page.locator(".pr-viewed-count").inner_text() == "1 of 5 viewed"
            # It survives a reload, and the owner can still open a viewed file.
            page.reload()
            page.locator("details.pr-files > summary").click()
            page.locator("details.pr-file").first.wait_for()
            assert page.locator("details.pr-file.is-viewed").count() == 1
            assert page.locator(".pr-viewed-count").inner_text() == "1 of 5 viewed"
            page.locator("details.pr-file").first.locator("summary").click()
            page.locator("pre.patch .pl-add").first.wait_for()
            assert page.locator("details.pr-file").first.locator("button.pr-viewed").get_attribute("aria-pressed") == "true"
            # Un-marking works.
            page.locator("details.pr-file").first.locator("button.pr-viewed").click()
            assert page.locator("details.pr-file.is-viewed").count() == 0
            assert not errors, errors
        finally:
            browser.close()
