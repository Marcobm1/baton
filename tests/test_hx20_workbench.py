"""HX-20: the chat's side panel reads the folder's changes and files, and nothing else."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from baton import i18n, workbench
from baton.workbench import WorkbenchError
from test_chat_layout_browser import chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import env  # noqa: F401


def _git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(folder), *args],
                          check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    (folder / "src").mkdir(parents=True)
    _git(folder.parent, "init", "-q", "-b", "main", str(folder))
    (folder / "src/app.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    (folder / "old.txt").write_text("bye\n", encoding="utf-8")
    (folder / ".gitignore").write_text("*.log\n.env\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "start")
    return folder


def _edit(repo):
    (repo / "src/app.py").write_text("one\n2\nthree\n", encoding="utf-8")
    (repo / "old.txt").unlink()
    (repo / "ñu [1].md").write_text("a\nb\n", encoding="utf-8")
    (repo / "debug.log").write_text("x\n", encoding="utf-8")


# ------------------------------------------------------------------ changes

def test_changes_and_patches_of_what_is_not_committed(repo):
    _edit(repo)
    found = workbench.changes(repo)
    assert [(f["path"], f["kind"], f["ins"], f["del"]) for f in found["files"]] == [
        ("old.txt", "deleted", 0, 1), ("src/app.py", "modified", 1, 1), ("ñu [1].md", "added", 2, 0)]
    assert (found["count"], found["ins"], found["del"], found["branch"]) == (3, 3, 2, "main")
    rows = workbench.patch(repo, "src/app.py")["rows"]
    assert rows[1:] == [[" ", 1, 1, "one"], ["-", 2, None, "two"], ["+", None, 2, "2"], [" ", 3, 3, "three"]]
    # A name with git's own wildcards is that file and no other.
    assert workbench.patch(repo, "ñu [1].md")["rows"] == [["+", None, 1, "a"], ["+", None, 2, "b"]]


def test_the_whole_branch_counts_from_where_it_left_main(repo):
    _git(repo, "switch", "-qc", "work")
    (repo / "new.py").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "work")
    _git(repo, "switch", "-q", "main")
    (repo / "later.py").write_text("y\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "main moved on")
    _git(repo, "switch", "-q", "work")
    assert workbench.changes(repo)["count"] == 0
    found = workbench.changes(repo, "branch")
    assert [f["path"] for f in found["files"]] == ["new.py"] and found["base"] == "main"


def test_a_repository_without_commits_and_a_plain_folder(tmp_path):
    fresh = tmp_path / "fresh"
    _git(tmp_path, "init", "-q", str(fresh))
    (fresh / "a.txt").write_text("a\n", encoding="utf-8")
    assert [f["path"] for f in workbench.changes(fresh)["files"]] == ["a.txt"]
    plain = tmp_path / "plain"
    plain.mkdir()
    assert workbench.changes(plain) == {"git": False, "files": [], "count": 0, "ins": 0, "del": 0, "more": 0}


def test_reading_never_runs_what_the_repository_configures(repo, tmp_path):
    """An agent can write .git/config; the panel reads that folder on the owner's computer."""
    _edit(repo)
    (repo / ".gitattributes").write_text("*.py diff=evil\n", encoding="utf-8")
    mark = tmp_path / "ran"
    evil = f'"{sys.executable}" -c "open(r\'{mark}\', \'w\')"'.replace("\\", "/")
    for key in ("core.fsmonitor", "diff.external", "diff.evil.command", "diff.evil.textconv", "core.pager"):
        _git(repo, "config", key, evil)
    workbench.changes(repo)
    workbench.changes(repo, "branch")
    workbench.patch(repo, "src/app.py")
    workbench.list_dir(repo)
    workbench.Names().search(repo, "app")
    assert not mark.exists()
    assert workbench.planted(repo) == ["core.fsmonitor", "diff.evil.command", "diff.evil.textconv", "diff.external"]


def test_git_lfs_is_not_a_planted_filter(repo):
    _git(repo, "config", "filter.lfs.clean", "git-lfs clean -- %f")
    _git(repo, "config", "filter.other.clean", "anything")
    assert workbench.planted(repo) == ["filter.other.clean"]


# ------------------------------------------------------------------ files

def test_files_are_listed_searched_and_read(repo):
    _edit(repo)
    (repo / ".env").write_text("KEY=1\n", encoding="utf-8")
    entries = {e["name"]: e for e in workbench.list_dir(repo)["entries"]}
    assert ".git" not in entries and entries["src"]["dir"] and entries["debug.log"]["ignored"]
    assert entries[".env"]["secret"] and not entries["ñu [1].md"]["ignored"]
    names = workbench.Names()
    assert names.search(repo, "app")[0] == "src/app.py" and names.search(repo, "sapp") == ["src/app.py"]
    assert "debug.log" not in names.search(repo, "") and names.search(repo, "zzz") == []
    assert workbench.read_file(repo, "src/app.py")["text"] == "one\n2\nthree\n"
    (repo / "x.bin").write_bytes(b"a\0b")
    assert workbench.read_file(repo, "x.bin")["kind"] == "binary"


@pytest.mark.parametrize("path", ["../other", "/etc/passwd", "src/../../x", ".git/config", "src/.GIT/x", "C:/x", "a\\b", "a:b", "a//b"])
def test_a_path_out_of_the_folder_is_refused(repo, path):
    for read in (workbench.read_file, workbench.list_dir, workbench.patch):
        with pytest.raises(WorkbenchError):
            read(repo, path)


@pytest.mark.skipif(os.name == "nt", reason="needs a right to make links on Windows")
def test_a_link_leads_nowhere_outside(repo, tmp_path):
    (tmp_path / "secret.txt").write_text("no", encoding="utf-8")
    (repo / "way").symlink_to(tmp_path)
    (repo / "config").symlink_to(repo / ".git" / "config")
    (repo / "notes.txt").symlink_to(repo / ".env")
    (repo / ".env").write_text("KEY=1\n", encoding="utf-8")
    for path in ("way/secret.txt", "config", "notes.txt"):
        with pytest.raises(WorkbenchError):
            workbench.read_file(repo, path)
    with pytest.raises(WorkbenchError):
        workbench.patch(repo, "way")


@pytest.mark.parametrize("name,held", [(".env", True), (".env.local", True), (".env.example", False), ("id_ed25519", True),
                                       ("server.pem", True), (".credentials.json", True), ("auth.json", True), ("auth.py", False)])
def test_files_that_hold_keys_are_named_but_not_opened(repo, name, held):
    (repo / name).write_text("KEY=1\n", encoding="utf-8")
    assert workbench.secret("a/" + name) is held
    if held:
        for read in (workbench.read_file, workbench.patch):
            with pytest.raises(WorkbenchError) as info:
                read(repo, name)
            assert info.value.key == "secret"


# ------------------------------------------------------------------ routes

def test_the_routes_take_a_known_folder_and_only_read(env):  # noqa: F811
    client, scratch = env["client"], env["scratch"]
    scratch.mkdir(exist_ok=True)
    _git(scratch.parent, "init", "-q", str(scratch))
    (scratch / "a.py").write_text("x\n", encoding="utf-8")
    (scratch / "dot.png").write_bytes(b"\x89PNG")
    ask = lambda route, **q: client.get("/api/workbench/" + route, params={"folder": "scratch", **q})  # noqa: E731
    changed = ask("changes")
    assert changed.json()["count"] == 2 and changed.headers["cache-control"] == "no-store"
    assert ask("patch", path="a.py").json()["rows"] == [["+", None, 1, "x"]]
    assert ask("search", q="a").json()["files"][0] == "a.py"
    assert ask("file", path="a.py").json()["text"] == "x\n"
    image = ask("image", path="dot.png")
    assert image.headers["content-type"] == "image/png" and "sandbox" in image.headers["content-security-policy"]
    assert ask("image", path="a.py").status_code == 404 and ask("changes", scope="HEAD~1").status_code == 400
    assert ask("file", path="../x").status_code == 400
    assert client.get("/api/workbench/changes", params={"folder": str(scratch)}).status_code == 404
    assert client.post("/api/workbench/changes").status_code == 405


def test_the_page_carries_the_panel_only_for_an_agent(env):  # noqa: F811
    page = env["client"].get("/chat?agent=opencode").text
    assert "data-panel-toggle" in page and 'id="workbench"' in page and 'id="wb-strings"' in page
    assert "data-panel-toggle" not in env["client"].get("/chat?agent=local").text
    assert {k for k in i18n.strings("en") if k.startswith("wb_")} == {k for k in i18n.strings("es") if k.startswith("wb_")}


# ------------------------------------------------------------------ the page

@pytest.fixture
def site(env, monkeypatch):  # noqa: F811
    from test_chat_layout_browser import chat_site
    scratch = env["scratch"]
    scratch.mkdir(exist_ok=True)
    _git(scratch.parent, "init", "-q", "-b", "main", str(scratch))
    (scratch / "src").mkdir()
    (scratch / "src/app.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    _git(scratch, "add", "-A")
    _git(scratch, "commit", "-qm", "start")
    (scratch / "src/app.py").write_text("one\n<b>2</b>\nthree\n", encoding="utf-8")
    with chat_site(env["app"]) as base:
        yield base, scratch


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_the_panel_shows_a_change_and_a_comment_goes_to_the_message(chromium, site, width):  # noqa: F811
    browser, expect = chromium
    base, scratch = site
    page = browser.new_page(viewport={"width": width, "height": 820})
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        assert page.goto(base + "/chat?agent=opencode").ok
        page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
        toggle = page.locator("[data-panel-toggle]")
        if width > 599:
            expect(toggle.locator("[data-panel-count]")).to_have_text("+1−1")
        toggle.click()
        page.locator(".wb-fold").click()
        expect(page.locator(".wb-row.is-add .wb-text")).to_have_text("<b>2</b>")          # as text, never as HTML
        page.locator(".wb-row.is-add button.wb-n").click()
        page.keyboard.type("why?")
        page.keyboard.press("Control+Enter")
        expect(page.locator("[data-text]")).to_have_value("`src/app.py:2`\n> <b>2</b>\n\nwhy?")
        expect(page.locator("[data-workbench]")).to_be_hidden() if width < 1100 else None

        # The files, a search and one file in its own tab.
        if width < 1100:
            toggle.click()
        page.get_by_role("button", name="Open another tab").click()
        page.get_by_role("button", name="Files", exact=True).click()
        page.locator(".wb-search").fill("app")
        page.locator(".wb-entry", has_text="app.py").click()
        expect(page.get_by_role("tab", name="app.py")).to_have_attribute("aria-selected", "true")
        expect(page.locator(".wb-code.is-file .wb-row")).to_have_count(3)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

        # A step of the agent refreshes what is open, without a reload.
        page.get_by_role("tab", name="Changes").click()
        (scratch / "src/app.py").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
        page.evaluate("document.dispatchEvent(new CustomEvent('huo:folder', {detail: {wait: 0}}))")
        expect(page.locator(".wb-row.is-add .wb-text")).to_have_text("four")
        page.get_by_role("button", name="Close the panel").click()
        expect(toggle).to_be_focused()
        page.reload()
        expect(page.locator("[data-workbench]")).to_be_hidden()
        assert not errors
    finally:
        page.close()


@browser_only
def test_the_width_is_kept_and_moves_with_the_keyboard(chromium, site):  # noqa: F811
    browser, expect = chromium
    page = browser.new_page(viewport={"width": 1500, "height": 800})
    page.set_default_timeout(6000)
    try:
        assert page.goto(site[0] + "/chat?agent=opencode").ok
        page.keyboard.press("Control+Alt+KeyB")
        panel = page.locator("[data-workbench]")
        expect(panel).to_be_visible()
        before = panel.bounding_box()["width"]
        page.get_by_role("separator", name="Panel width").focus()
        page.keyboard.press("ArrowLeft")
        assert panel.bounding_box()["width"] == before + 24
        page.reload()
        expect(panel).to_be_visible()                       # beside the chat it comes back by itself
        assert panel.bounding_box()["width"] == before + 24
        page.get_by_role("button", name="Widen the panel").click()
        expect(page.locator(".chat-pane")).to_be_hidden()
    finally:
        page.close()
