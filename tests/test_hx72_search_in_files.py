"""HX-72: search the text inside the files of a chat's folder."""

from __future__ import annotations

import os
import subprocess
import threading
import time

import httpx
import pytest

from baton import text_search, workbench
from test_chat_layout_browser import chat_site
from test_gn234_safe_reads import _plant
from test_hx21_git_actions import his, repo  # noqa: F401
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401


@pytest.fixture(params=["git", "folder", "git without PCRE"])
def place(request, tmp_path, monkeypatch):
    """The same files in a repository, in a plain folder, and where git cannot read his expressions."""
    root = tmp_path / "place"
    (root / "src/deep").mkdir(parents=True)
    (root / "node_modules").mkdir()
    (root / "src/a.py").write_bytes("def año(x):\r\n    return ano(x) + 1\r\n".encode())
    (root / "src/deep/b.js").write_text("const x = AÑO(1); año(2)\n" + "y\n" * 40 + "z" * 500 + " año fin\n", encoding="utf-8")
    (root / "ñ.md").write_text("# Un año\n\x1b[31mrojo\x1b[m <b>año</b>\n", encoding="utf-8")
    (root / ".env").write_text("K=año\n", encoding="utf-8")
    (root / "node_modules/c.js").write_text("año\n", encoding="utf-8")
    (root / "bin.dat").write_bytes("año".encode() + b"\0\1")
    (root / "big.txt").write_bytes("año\n".encode() + b"x" * text_search.MAX_FULL)
    if request.param != "folder":
        (root / ".gitignore").write_text("node_modules\n")
        subprocess.run(["git", "init", "-q", str(root)], check=True)
    if request.param == "git without PCRE":
        monkeypatch.setattr(text_search.TextSearch, "_git", lambda *a: None)
    return root


def found(root, query, **how):
    got = text_search.TextSearch(workbench.Names()).run(root, query, **how)
    return {f["path"]: [n for n, _ in f["lines"]] for f in got["files"]}


def test_what_is_found_and_what_never_is(place):
    everywhere = {"src/a.py": [1], "src/deep/b.js": [1, 42], "ñ.md": [1, 2]}
    assert found(place, "año") == everywhere                                  # ignored, binary, huge and with keys: never
    assert found(place, "AÑO", case=True) == {"src/deep/b.js": [1]}
    assert found(place, "an", word=True) == {} and found(place, "ano", word=True) == {"src/a.py": [2]}
    assert found(place, "a", word=True) == {} and found(place, "ano(", word=True) == {"src/a.py": [2]}     # ñ is a letter too
    assert found(place, r"a[ñn]o\((\d)", regex=True) == {"src/deep/b.js": [1]}
    assert found(place, r"1$", regex=True) == {"src/a.py": [2]}               # CRLF is the end of a line
    assert found(place, "a.o") == {} and found(place, "  ") == {}
    # Where: a folder or a pattern at any depth, or from the top.
    assert list(found(place, "año", only="*.js")) == ["src/deep/b.js"] and list(found(place, "año", only="deep/, *.md")) == ["src/deep/b.js", "ñ.md"]
    assert list(found(place, "año", only="/src", skip="b.*")) == ["src/a.py"] and found(place, "año", only="/deep") == {}
    with pytest.raises(workbench.WorkbenchError, match="path"):
        found(place, "año", only="../otro")
    with pytest.raises(workbench.WorkbenchError, match="find_regex") as said:
        found(place, "(", regex=True)
    assert said.value.status == 400


def test_a_line_comes_in_pieces_and_a_long_one_around_what_was_found(place):
    got = text_search.TextSearch(workbench.Names()).run(place, "año")
    lines = {(f["path"], n): parts for f in got["files"] for n, parts in f["lines"]}
    assert lines["src/deep/b.js", 1] == ["const x = ", "AÑO", "(1); ", "año", "(2)"]
    assert lines["src/deep/b.js", 42] == ["…" + "z" * 59 + " ", "año", " fin"]
    assert lines["ñ.md", 2] == ["\x1b[31mrojo\x1b[m <b>", "año", "</b>"]
    assert (got["count"], got["more"], got["slow"]) == (5, False, False)


def test_it_stops_at_its_limits_and_when_he_goes(place, monkeypatch):
    (place / "many.txt").write_text("uno\n" * 5000)
    for n in range(8):
        (place / f"m{n}.txt").write_text("uno\n" * 500)
    got = text_search.TextSearch(workbench.Names()).run(place, "uno")
    assert got["count"] == text_search.MOST and got["more"] and max(len(f["lines"]) for f in got["files"]) == text_search.EACH
    # One that never ends, in both engines: a process is stopped, and Huo goes on meanwhile.
    slow = "((?:a|a)*)*b"
    (place / "slow.txt").write_text(("a" * 60 + "\n") * 3)
    monkeypatch.setattr(text_search, "SECONDS", 1.0)
    began = time.monotonic()
    try:
        got = text_search.TextSearch(workbench.Names()).run(place, slow, regex=True, only="slow.txt")
        assert not got["files"]
    except workbench.WorkbenchError as exc:                                    # PCRE counts its own steps and gives up
        assert exc.key == "find_slow"
    assert time.monotonic() - began < 8
    monkeypatch.setattr(text_search.TextSearch, "_git", lambda *a: None)
    monkeypatch.setattr(text_search, "SECONDS", 60.0)
    stop = threading.Event()
    threading.Timer(.3, stop.set).start()
    began = time.monotonic()
    with pytest.raises(workbench.WorkbenchError, match="find_left"):
        text_search.TextSearch(workbench.Names()).run(place, slow, regex=True, only="slow.txt", stop=stop)
    assert time.monotonic() - began < 8


@pytest.mark.skipif(os.name == "nt", reason="needs symbolic links")
def test_nothing_out_of_the_folder_and_nothing_of_the_repository_runs(repo, tmp_path):  # noqa: F811
    mark, out = tmp_path / "mark", tmp_path / "out"
    out.mkdir()
    (out / "k.txt").write_text("fuera\n")
    subprocess.run(["git", "-C", str(repo), "config", "core.worktree", str(out)], check=True)
    _plant(repo, mark)
    (repo / "link").symlink_to(out)
    (repo / "l.txt").symlink_to(out / "k.txt")
    (repo / "in.txt").write_text("fuera\n")
    assert found(repo, "fuera") == {"in.txt": [1]} and not mark.exists()


def test_the_route(huo):  # noqa: F811
    app, client, _headers = huo
    ask = lambda **q: client.get("/api/workbench/find", params={"folder": "scratch", **q})  # noqa: E731
    got = ask(q="X", only="*.py")
    assert got.status_code == 200 and got.headers["cache-control"] == "no-store"
    assert [f["path"] for f in got.json()["files"]] == ["src/auth/session.py", "src/main.py"]
    assert ask(q="(", regex=True).status_code == 400
    assert ask(q="x" * 201).status_code == 422 and ask(q="x", folder="nope").status_code == 404


def test_a_page_that_goes_stops_the_search(huo, monkeypatch):  # noqa: F811
    gone = threading.Event()

    def run(self, *args, stop, **how):
        if stop.wait(20):
            gone.set()
        return {}

    monkeypatch.setattr(text_search.TextSearch, "run", run)
    with chat_site(huo[0]) as base:
        with pytest.raises(httpx.ReadTimeout):
            httpx.get(base + "/api/workbench/find", params={"folder": "scratch", "q": "x"}, timeout=.6)
        assert gone.wait(5)


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_the_panel_searches(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    (chat.folder / "notas.md").write_text("# Uno\n\n" + "línea\n" * 60 + "aquí <b>hola</b> y Hola\n", encoding="utf-8")
    (chat.folder / "otro.py").write_text("def hola():\n    return 'hola'\n")
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
            page.wait_for_function("window.HuoPanel && window.HuoKeys")
            page.keyboard.press("Control+Shift+F")
            view = page.locator("[data-workbench] .wb-surface:not([hidden])")
            box = view.get_by_role("textbox", name="Search in files")
            expect(box).to_be_focused()
            box.fill("hola")
            expect(view.get_by_role("status")).to_have_text("3 results in 2 files")
            expect(view.locator("mark")).to_have_text(["hola", "Hola", "hola", "hola"])
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            view.get_by_role("button", name="Match case").click()
            expect(view.locator("mark")).to_have_text(["hola", "hola", "hola"])
            view.get_by_role("button", name="Regular expression").click()
            box.fill("hola(")
            expect(view.get_by_role("alert")).to_contain_text("not valid")
            box.fill(r"hola\b")
            view.get_by_role("button", name="Choose where to look").click()
            view.get_by_role("textbox", name="Only in").fill("*.md")
            expect(view.get_by_role("status")).to_have_text("1 result in 1 file")
            # From the keyboard: to the list, to its button, and the file at that line.
            box.press("Enter")
            expect(view.get_by_role("button", name="Line 63: aquí")).to_be_focused()
            page.keyboard.press("ArrowRight")
            page.keyboard.press("Enter")
            text = page.locator("[data-chat-root] [data-text]")
            expect(text).to_have_value("`notas.md:63`\n> aquí <b>hola</b> y Hola\n\n")
            page.keyboard.press("Control+Shift+F")
            expect(box).to_have_value(r"hola\b")                               # as he left it
            view.get_by_role("button", name="Line 63: aquí").click()
            expect(view.locator(".wb-row.is-said")).to_contain_text("aquí")
            expect(view.locator(".wb-row.is-said")).to_be_in_viewport()
            # Ctrl+K offers it with what he wrote there.
            page.keyboard.press("Control+K")
            page.locator("#workspace-jump input").fill("def hola")
            page.get_by_role("option", name="Search in files · def hola").click()
            expect(box).to_have_value("def hola")
            expect(view.get_by_role("status")).to_have_text("Nothing found.")      # still only in *.md
            view.get_by_role("textbox", name="Only in").fill("")
            expect(view.get_by_role("status")).to_have_text("1 result in 1 file")
            assert not errors
        finally:
            page.close()
