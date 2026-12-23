"""HX-38: his commands for a project: kept by folder, run by id in a terminal of their own."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from baton import project_commands
from baton.project_commands import CommandError
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx23_terminal import _app, _sign_in, _until, browser_only


def test_what_he_writes_is_kept_by_folder_and_is_one_line(tmp_path):
    one = project_commands.save(tmp_path, "u/a", " Pruebas ", " npm test ")
    assert project_commands.of(tmp_path, "u/a") == [{"id": one["id"], "name": "Pruebas", "command": "npm test", "on_copy": False}]
    assert project_commands.of(tmp_path, "u/b") == [] and project_commands.get(tmp_path, "u/b", one["id"]) is None
    with pytest.raises(CommandError, match="cmd_gone"):
        project_commands.save(tmp_path, "u/b", "x", "y", one["id"])
    project_commands.remove(tmp_path, "u/b", one["id"])
    assert project_commands.save(tmp_path, "u/a", "Tests", "npm t", one["id"])["name"] == "Tests"
    for name, command in (("", "x"), ("x", ""), ("x", "ls\nrm -r ."), ("x", "ls\rrm"), ("a\x1b[2J", "x"), ("n" * 41, "x"), ("x", "y" * 501), (None, 3)):
        with pytest.raises(CommandError, match="cmd_text"):
            project_commands.save(tmp_path, "u/a", name, command)
    for n in range(project_commands.MAX_COMMANDS - 1):
        project_commands.save(tmp_path, "u/a", f"c{n}", "x")
    with pytest.raises(CommandError, match="cmd_many"):
        project_commands.save(tmp_path, "u/a", "one more", "x")
    project_commands.remove(tmp_path, "u/a", one["id"])
    assert len(project_commands.of(tmp_path, "u/a")) == project_commands.MAX_COMMANDS - 1


def test_the_project_only_suggests(tmp_path):
    here = tmp_path / "p"
    here.mkdir()
    assert project_commands.suggested(here, []) == []
    (here / "package.json").write_text('{"scripts": {"zeta": "x", "test": "x", "dev": "x", "a; rm -rf ~": "x", "--flag": "x", "$(id)": "x"}}', encoding="utf-8")
    (here / "Makefile").write_text("all: dep\n\tgo\nV := 3\n.PHONY: all\nclean:\n\trm x\nall: other\n", encoding="utf-8")
    (here / "manage.py").write_text("import django\n", encoding="utf-8")
    got = project_commands.suggested(here, [{"command": "make clean"}])
    assert [c["command"] for c in got] == ["npm run dev", "npm run test", "npm run zeta", "make all", "python manage.py runserver"]
    (here / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    assert project_commands.suggested(here, [])[0]["command"] == "pnpm run dev"
    for text in ("[1]", "{", '{"scripts": [1]}', "[" * 100_000):
        (here / "package.json").write_text(text, encoding="utf-8")
        assert project_commands.suggested(here, [])[0]["source"] == "Makefile"
    if os.name != "nt":
        (tmp_path / "secret.json").write_text('{"scripts": {"out": "x"}}', encoding="utf-8")
        (here / "package.json").unlink()
        (here / "package.json").symlink_to(tmp_path / "secret.json")
        assert "out" not in {c["name"] for c in project_commands.suggested(here, [])}


def test_a_page_names_a_command_and_never_sends_one(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    with TestClient(app) as client:
        assert client.get("/api/project-commands", params={"folder": "scratch"}).status_code == 401
        headers = _sign_in(client)
        assert client.post("/api/project-commands", json={"folder": "scratch", "name": "x", "command": "echo 1"}).status_code == 403
        assert client.post("/api/project-commands", json={"folder": "nowhere", "name": "x", "command": "echo 1"}, headers=headers).status_code in (400, 404)
        assert client.post("/api/project-commands", json={"folder": "scratch", "name": "x", "command": "a\nb"}, headers=headers).status_code == 400
        said = "python -c \"print('sale-' + str(6*7))\"" if os.name == "nt" else "echo sale-$((6*7))"
        one = client.post("/api/project-commands", json={"folder": "scratch", "name": "Saludo", "command": said}, headers=headers).json()
        assert client.post("/api/terminals", json={"folder": "scratch", "command": "rm -rf"}, headers=headers).status_code == 404
        assert app.state.ctx.terminals.of("scratch") == []
        info = client.post("/api/terminals", json={"folder": "scratch", "command": one["id"]}, headers=headers).json()
        assert (info["name"], info["command"]) == ("Saludo", one["id"])
        terminal = app.state.ctx.terminals.get(info["id"])
        _until(lambda: "sale-42" in terminal.since(0, 0)[1])
        listed = client.get("/api/project-commands", params={"folder": "scratch"}).json()
        assert listed["commands"] == [{**one, "terminal": info["id"]}] and listed["suggested"] == []
        client.post(f"/api/terminals/{info['id']}/close", json={}, headers=headers)
        assert client.get("/api/project-commands", params={"folder": "scratch"}).json()["commands"][0]["terminal"] == ""
        client.post(f"/api/project-commands/{one['id']}/delete", json={"folder": "scratch"}, headers=headers)
        assert client.get("/api/project-commands", params={"folder": "scratch"}).json()["commands"] == []


def test_without_terminals_there_are_no_commands(tmp_path, monkeypatch):
    with TestClient(_app(tmp_path, monkeypatch)) as client:
        assert client.get("/api/project-commands", params={"folder": "scratch"}).status_code == 404
        page = client.get("/chat?agent=opencode").text
        assert "data-run-toggle" not in page and "data-run-item" not in page and "chat-run.js" not in page


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_he_saves_one_runs_it_and_runs_it_again(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    from test_chat_layout_browser import chat_site
    browser, expect = chromium
    # A short prompt: bash repaints a wrapped one when the window changes size, over the line above it.
    monkeypatch.setenv("HOME", str(tmp_path))
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    (tmp_path / "scratch" / "package.json").write_text('{"scripts": {"dev": "x"}}', encoding="utf-8")
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 820}, has_touch=width < 600, is_mobile=width < 600)
        page = context.new_page()
        page.set_default_timeout(30000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def menu():
            if width < 600:
                page.locator("[data-chat-menu] summary").click()
                page.locator("[data-run-item]").click()
            else:
                page.locator("[data-run-toggle]").click()
        try:
            page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
            page.locator("input[type=password]").fill("k-1")
            page.keyboard.press("Enter")
            page.wait_for_url("**/chat?agent=opencode")
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            menu()
            page.locator(".run-add").click()
            page.locator(".run-form input").nth(0).fill("<b>Uno</b>")
            page.locator(".run-form input").nth(1).fill("python -c \"print('sale-' + str(6*7))\"" if os.name == "nt" else "echo sale-$((6*7))")
            page.keyboard.press("Enter")
            expect(page.locator(".run-go .run-name")).to_have_text("<b>Uno</b>")
            page.locator(".run-list + .run-list .run-act").click()              # the project's own: added, not run
            expect(page.locator(".run-go")).to_have_count(2)
            expect(page.locator(".run-list + .run-list")).to_have_count(0)
            assert app.state.ctx.terminals.of("scratch") == []
            page.locator(".run-go").first.click()
            expect(page.locator(".xterm-rows")).to_contain_text("sale-42")
            expect(page.locator(".wb-term-bar .wb-tab-name")).to_have_text("<b>Uno</b>")
            if width < 600:
                page.reload()                                                   # the terminal covers the chat: from the start
                page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            menu()
            expect(page.locator(".run-row.is-open")).to_have_count(1)
            page.locator(".run-row.is-open .run-act").first.click()             # again, in the same terminal
            terminal = app.state.ctx.terminals.of("scratch")[0]
            _until(lambda: terminal.since(0, 0)[1].count("sale-42") >= 2)
            assert len(app.state.ctx.terminals.of("scratch")) == 1 and errors == []
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        finally:
            context.close()
