"""GN-159: line notes on the PR's patch sent as a follow-up, "Code only" and the change breakdown."""

from __future__ import annotations

import html as html_lib
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from baton import pr_patch
from baton.i18n import strings
from test_next_step import _app, task
from test_pr_patch import HEAD, FakeGitHub, _setup

# ------------------------------------------------------------------ line numbers


def test_patch_lines_carry_new_side_numbers_across_hunks():
    patch = ("@@ -1,3 +1,4 @@\n import os\n-x = 1\n+x = 2\n+y = 3\n"
             "@@ -40,2 +41,2 @@ def f():\n ctx\n-old\n+new\n\\ No newline at end of file")
    got = [(k, n) for k, _, n in pr_patch.patch_lines(patch)]
    assert got == [
        ("hunk", None), ("ctx", 1), ("del", None), ("add", 2), ("add", 3),
        ("hunk", None), ("ctx", 41), ("del", None), ("add", 42), ("meta", None),
    ]
    # A one-line hunk header without counts, and text before any header, still work.
    assert [n for _, _, n in pr_patch.patch_lines("@@ -0,0 +7 @@\n+only")] == [None, 7]
    assert [n for _, _, n in pr_patch.patch_lines(" stray\n+line")] == [None, None]


# ------------------------------------------------------------------ file kinds


@pytest.mark.parametrize("path,kind", [
    ("baton/app.py", "code"),
    ("baton/static/pr-patch.js", "code"),
    ("pyproject.toml", "code"),
    ("tests/test_app.py", "test"),
    ("pkg/thing_test.go", "test"),
    ("web/src/__tests__/a.tsx", "test"),
    ("web/src/button.test.ts", "test"),
    ("web/src/button.spec.js", "test"),
    ("conftest.py", "test"),
    ("docs/guide.html", "docs"),
    ("README.md", "docs"),
    ("STATUS.md", "docs"),
    ("LICENSE", "docs"),
    ("notes/todo.txt", "docs"),
    ("tests/fixtures/data.md", "test"),     # a test folder wins over the extension
    ("", "code"),
])
def test_changed_file_kind_by_name(path, kind):
    assert pr_patch.changed_file_kind(path) == kind


def test_breakdown_sums_lines_per_kind_in_a_fixed_order():
    files = [{"path": "docs/a.md", "additions": 6, "deletions": 0},
             {"path": "baton/a.py", "additions": 50, "deletions": 10},
             {"path": "tests/test_a.py", "additions": 120, "deletions": 0},
             {"path": "baton/b.py", "additions": 30, "deletions": 0}]
    assert pr_patch.change_breakdown(files) == [
        {"kind": "code", "files": 2, "additions": 80, "deletions": 10},
        {"kind": "test", "files": 1, "additions": 120, "deletions": 0},
        {"kind": "docs", "files": 1, "additions": 6, "deletions": 0},
    ]
    assert pr_patch.change_breakdown([]) == []
    assert pr_patch.trim_files([{"filename": "tests/test_x.py"}])[0]["kind"] == "test"


# ------------------------------------------------------------------ notes to text


def test_review_notes_are_validated_sorted_and_capped():
    raw = json.dumps([
        {"path": "b.py", "line": 9, "quote": "y = 2", "note": "Rename y"},
        {"path": "a.py", "line": 30, "quote": "x\u0007 = 1", "note": "  Use a constant\r\nhere  "},
        {"path": "a.py", "line": 3, "quote": "q" * 500, "note": "n" * 5000},
        {"path": "", "line": 1, "note": "no path"},
        {"path": "c.py", "line": "4", "note": "line as text"},
        {"path": "c.py", "line": True, "note": "line as a bool"},
        {"path": "c.py", "line": 0, "note": "line zero"},
        {"path": "c.py", "line": 5, "note": "   "},
        "not a dict",
    ])
    notes = pr_patch.parse_review_notes(raw)
    assert [(n["path"], n["line"]) for n in notes] == [("a.py", 3), ("a.py", 30), ("b.py", 9)]
    assert notes[1]["note"] == "Use a constant\nhere" and notes[1]["quote"] == "x = 1"
    assert len(notes[0]["quote"]) == pr_patch.QUOTE_MAX_CHARS
    assert len(notes[0]["note"]) == pr_patch.NOTE_MAX_CHARS
    many = json.dumps([{"path": "a.py", "line": i, "note": "x"} for i in range(1, 200)])
    assert len(pr_patch.parse_review_notes(many)) == pr_patch.NOTES_MAX
    for bad in ("", "{", "{}", "null", "[1, 2]"):
        assert pr_patch.parse_review_notes(bad) == []


@pytest.mark.parametrize("lang", ["en", "es"])
def test_review_notes_text(lang):
    t = strings(lang)
    notes = pr_patch.parse_review_notes(json.dumps([
        {"path": "baton/app.py", "line": 2, "quote": "x = 2", "note": "Why 2?\nUse a constant."},
        {"path": "docs/a.md", "line": 5, "quote": "", "note": "Typo"},
    ]))
    text = pr_patch.review_notes_text(notes, HEAD, t)
    assert text == (
        t["pr_notes_followup_head"].format(sha=HEAD[:7]) + "\n\n"
        "1. `baton/app.py:2`\n   > x = 2\n   Why 2?\n   Use a constant.\n\n"
        "2. `docs/a.md:5`\n   Typo\n"
    )
    assert pr_patch.review_notes_text([], HEAD, t) == ""
    assert "?" in pr_patch.review_notes_text(notes, "not-a-sha", t).split("\n", 1)[0]


# ------------------------------------------------------------------ the pages


@pytest.mark.parametrize("lang", ["en", "es"])
def test_files_fragment_has_breakdown_filter_and_notes_bar(tmp_path, monkeypatch, lang):
    t = strings(lang)
    fake = FakeGitHub()
    fake.files.append({"filename": "tests/test_app.py", "status": "added", "additions": 120, "deletions": 0,
                       "patch": "@@ -0,0 +1 @@\n+def test(): pass"})
    client, _store = _setup(tmp_path, monkeypatch, fake, lang=lang)
    html = client.get(f"/tasks/t-pr/pr-files?sha={HEAD}").text
    text = html_lib.unescape(re.sub(r"<[^>]+>", "", html))
    # Code: app.py, logo.png, new.py; Docs: the .md file and big.txt (by extension).
    assert f"{t['pr_kind_code']} +2 −1 · {t['pr_kind_test']} +120 · {t['pr_kind_docs']} +2001" in text
    assert 'class="pr-filter" role="group"' in html and t["pr_filter_code"] in html
    assert html.count('<li data-kind="code">') == 3 and '<li data-kind="test">' in html
    assert f'data-notes-key="baton.pr-notes:t-pr:{HEAD}"' in html
    assert 'class="pr-notes-bar small"' in html and t["pr_notes_ask"] in html
    assert f"/tasks/new?followup=t-pr&amp;review_sha={HEAD}" in html


def test_no_filter_when_only_one_kind_and_no_ask_before_the_task_ends(tmp_path, monkeypatch):
    t = strings("en")
    fake = FakeGitHub(files=[{"filename": "a.py", "status": "added", "additions": 1, "deletions": 0,
                              "patch": "@@ -0,0 +1 @@\n+x"}])
    client, _store = _setup(tmp_path, monkeypatch, fake, status="running", finished_at=None)
    html = client.get(f"/tasks/t-pr/pr-files?sha={HEAD}").text
    assert 'class="pr-filter"' not in html
    assert "pr-notes-ask" not in html and t["pr_notes_wait"] in html


def test_patch_lines_are_numbered_with_note_buttons(tmp_path, monkeypatch):
    t = strings("en")
    client, _store = _setup(tmp_path, monkeypatch, FakeGitHub())
    body = client.get("/tasks/t-pr/pr-files/patch", params={"sha": HEAD, "path": "baton/app.py"}).text
    assert 'data-path="baton/app.py"' in body
    assert '<span class="pl pl-ctx" data-line="1"><button type="button" class="pl-n"' in body
    assert f'aria-label="{t["pr_note_line"].format(n=3)}">3</button>' in body
    assert body.count('class="pl-n"') == 4            # ctx 1, add 2, add 3, and the deleted line's blank gutter
    assert body.count("<button") == 3


def _review_link(notes: list[dict]) -> str:
    q = json.dumps(notes)
    return f"/tasks/new?followup=t1&review_sha={HEAD}&review=" + q


@pytest.mark.parametrize("lang", ["en", "es"])
def test_new_task_is_prefilled_with_the_notes_and_never_sent(tmp_path, monkeypatch, lang):
    t = strings(lang)
    client, store = _app(tmp_path, monkeypatch, lang=lang)
    store.save(task(finished_at=2.0))
    notes = [{"path": "baton/app.py", "line": 2, "quote": "x = 2", "note": "Use <b>a</b> constant"}]
    res = client.get("/tasks/new", params={"followup": "t1", "review_sha": HEAD, "review": json.dumps(notes)})
    assert res.status_code == 200
    page = html_lib.unescape(res.text)
    assert f'value="{t["pr_notes_followup_title"]}: Export the report"' in page
    details = re.search(r'<textarea name="details"[^>]*>(.*?)</textarea>', page, re.S)[1]
    assert t["pr_notes_followup_head"].format(sha=HEAD[:7]) in details
    assert "1. `baton/app.py:2`\n   > x = 2\n   Use <b>a</b> constant" in details
    assert "<b>a</b>" not in res.text                      # escaped in the form
    assert 'name="followup" value="t1"' in page
    assert len(store.all()) == 1                           # nothing was queued


def test_bad_or_missing_notes_leave_a_plain_follow_up(tmp_path, monkeypatch):
    t = strings("en")
    client, store = _app(tmp_path, monkeypatch)
    store.save(task(finished_at=2.0))
    plain = html_lib.unescape(client.get("/tasks/new?followup=t1").text)
    for review in ("not json", "[]", json.dumps([{"path": "a.py", "line": -1, "note": "x"}])):
        page = html_lib.unescape(client.get("/tasks/new", params={"followup": "t1", "review": review}).text)
        assert t["pr_notes_followup_title"] not in page
        assert page.count("<textarea") == plain.count("<textarea")
    # Without a follow-up the notes are ignored entirely.
    page = client.get("/tasks/new", params={"review": json.dumps([{"path": "a.py", "line": 1, "note": "x"}])}).text
    assert t["pr_notes_followup_title"] not in html_lib.unescape(page)


# ------------------------------------------------------------------ in a browser


def test_notes_filter_and_follow_up_link_in_a_browser_at_360px(tmp_path, monkeypatch):
    """Tap a line number, write a note, see it counted, survive a reload, and get a prefilled link."""
    pw = pytest.importorskip("playwright.sync_api")
    fake = FakeGitHub()
    fake.files.append({"filename": "tests/test_app.py", "status": "added", "additions": 1, "deletions": 0,
                       "patch": "@@ -0,0 +1 @@\n+def test(): pass"})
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
            page.locator("details.pr-file").first.wait_for()

            # "Code only" hides the test, docs-by-name rows; "All" brings them back.
            assert page.locator(".pr-filter").is_visible()
            assert page.locator(".pr-notes-bar").is_hidden()
            page.locator("button.pr-filter-btn[data-filter=code]").click()
            visible = [d.get_attribute("data-path") for d in page.locator("details.pr-file").all() if d.is_visible()]
            assert visible == ["baton/app.py", "img/logo.png", "src/new.py"]
            page.locator("button.pr-filter-btn[data-filter=all]").click()
            assert page.locator("details.pr-file:visible").count() == 6

            first = page.locator("details.pr-file").first
            first.locator("summary").click()
            page.locator("pre.patch button.pl-n").first.wait_for()
            page.locator('pre.patch .pl[data-line="2"] button.pl-n').click()
            page.locator(".pr-note-edit textarea").fill("Use a constant")
            page.locator("button.pr-note-save").click()
            assert page.locator(".pr-note .pr-note-text").inner_text() == "Use a constant"
            assert page.locator(".pr-notes-count").inner_text() == "1 note"

            # A second note, then cancel an edit: nothing changes.
            page.locator('pre.patch .pl[data-line="3"] button.pl-n').click()
            page.locator(".pr-note-edit textarea").fill("Escape this")
            page.locator("button.pr-note-save").click()
            assert page.locator(".pr-notes-count").inner_text() == "2 notes"
            page.locator(".pr-note-edit-btn").first.click()
            page.locator("button.pr-note-cancel").click()
            assert page.locator(".pr-note").count() == 2

            href = page.locator("a.pr-notes-ask").get_attribute("href")
            q = parse_qs(urlsplit(href).query)
            assert q["followup"] == ["t-pr"] and q["review_sha"] == [HEAD]
            sent = json.loads(q["review"][0])
            assert [(n["path"], n["line"], n["note"]) for n in sent] == [
                ("baton/app.py", 2, "Use a constant"), ("baton/app.py", 3, "Escape this")]
            assert sent[0]["quote"] == "x = 2"
            assert not page.evaluate("document.documentElement.scrollWidth > innerWidth + 2")

            # Notes survive a reload and show again once the patch loads.
            page.reload()
            page.locator("details.pr-files > summary").click()
            page.locator("details.pr-file").first.wait_for()
            assert page.locator(".pr-notes-count").inner_text() == "2 notes"
            page.locator("details.pr-file").first.locator("summary").click()
            page.locator(".pr-note").first.wait_for()
            assert page.locator(".pl.has-note").count() == 2

            # Deleting one note, then clearing the rest with two taps.
            page.locator(".pr-note-edit-btn").first.click()
            page.locator("button.pr-note-delete").click()
            assert page.locator(".pr-notes-count").inner_text() == "1 note"
            page.locator("button.pr-notes-clear").click()
            assert page.locator(".pr-notes-count").inner_text() == "1 note"   # first tap only arms it
            page.locator("button.pr-notes-clear").click()
            assert page.locator(".pr-notes-bar").is_hidden()
            assert page.locator(".pr-note").count() == 0
            assert not errors, errors
        finally:
            browser.close()
