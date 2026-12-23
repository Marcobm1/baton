"""HX-44: a project command marked for it runs by itself in each new copy of the repository."""

from __future__ import annotations

import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from baton import db, project_commands
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_hx21_git_actions import his, repo  # noqa: F401
from test_hx23_terminal import _app, _sign_in, _until

NAME = "u/repo"
SAID = "python -c \"open('ready.txt','w').write(str(6*7))\"" if os.name == "nt" else "echo $((6*7)) > ready.txt"


def test_a_table_from_before_gets_the_column(tmp_path):
    with sqlite3.connect(tmp_path / db.DB_NAME) as conn:
        conn.execute("CREATE TABLE project_commands (id TEXT PRIMARY KEY, folder TEXT NOT NULL, name TEXT NOT NULL, command TEXT NOT NULL, created_at REAL NOT NULL)")
        conn.execute("INSERT INTO project_commands VALUES ('a', 'u/repo', 'Tests', 'npm t', 1)")
    assert project_commands.of(tmp_path, NAME) == [{"id": "a", "name": "Tests", "command": "npm t", "on_copy": False}]
    assert project_commands.save(tmp_path, NAME, "Tests", "npm t", "a", on_copy=True)["on_copy"]
    assert project_commands.get(tmp_path, NAME, "a")["on_copy"] is True


def _with_repo(tmp_path, monkeypatch, folder, **settings):
    app = _app(tmp_path, monkeypatch, **settings)
    app.state.ctx.runner.repos.overrides[NAME] = folder
    return app


def test_the_copy_is_prepared_where_he_can_see_it(tmp_path, monkeypatch, repo):  # noqa: F811
    app = _with_repo(tmp_path, monkeypatch, repo, access_key="k-1")
    with TestClient(app) as client:
        headers = _sign_in(client)
        post = lambda path, **body: client.post(path, json=body, headers=headers)  # noqa: E731
        post("/api/project-commands", folder=NAME, name="Dev", command="echo no > no.txt")
        assert post("/api/project-commands", folder=NAME, name="Install", command=SAID, on_copy=True).json()["on_copy"] is True
        assert app.state.ctx.terminals.of(NAME) == []                      # saving it runs nothing
        made = post("/api/workbench/copies", folder=NAME).json()
        place = next(f["path"] for f in app.state.ctx.chat_folders() if f["key"] == made["key"])
        terminal, = app.state.ctx.terminals.of(made["key"])
        assert made["preparing"] == [{"id": terminal.id, "name": "Install"}] and terminal.to_dict()["name"] == "Install"
        _until(lambda: (place / "ready.txt").exists() and (place / "ready.txt").read_text(encoding="utf-8").strip() == "42")
        _until(lambda: terminal.ended and terminal.code == 0)               # HX-90: it ends with the command, so how it went is known
        post("/api/terminals", folder=made["key"])
        terminal, his_own = app.state.ctx.terminals.of(made["key"])
        assert not (place / "no.txt").exists() and not (repo / "ready.txt").exists()
        # What it would lose is said at once, terminal and files, and then it goes with both.
        asked = post("/api/workbench/copies/delete", folder=made["key"]).json()["detail"]
        assert asked["ask"] and "terminal is open" in asked["text"] and "Files not committed: 1" in asked["text"]
        assert place.exists() and app.state.ctx.terminals.of(made["key"]) == [terminal, his_own]
        assert post("/api/workbench/copies/delete", folder=made["key"], sure=True).status_code == 200
        assert not place.exists() and app.state.ctx.terminals.of(made["key"]) == [] and his_own.ended


def test_without_terminals_nothing_runs(tmp_path, monkeypatch, repo):  # noqa: F811
    app = _with_repo(tmp_path, monkeypatch, repo)
    project_commands.save(app.state.ctx.settings.data_dir, NAME, "Install", SAID, on_copy=True)
    with TestClient(app) as client:
        csrf = client.get("/chat?agent=opencode").text.split('data-csrf="')[1].split('"')[0]
        made = client.post("/api/workbench/copies", json={"folder": NAME}, headers={"X-Baton-CSRF": csrf}).json()
        assert made["preparing"] == [] and app.state.ctx.terminals.of(made["key"]) == []


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_marks_it_and_sees_it_run(chromium, tmp_path, monkeypatch, repo, width):  # noqa: F811
    browser, expect = chromium
    app = _with_repo(tmp_path, monkeypatch, repo, access_key="k-1")
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 600, is_mobile=width < 600)
        try:
            page = context.new_page()
            faults: list[str] = []
            page.on("pageerror", lambda e: faults.append(str(e)))
            page.goto(base + "/login?next=/chat%3Fagent%3Dopencode")
            page.locator("input[type=password]").fill("k-1")
            page.keyboard.press("Enter")
            page.wait_for_url("**/chat?agent=opencode")
            choose = "v => { const s = document.querySelector('[data-oc-folder]'); s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }"

            def menu():
                if width < 600:
                    page.locator("[data-chat-menu] summary").click()
                    page.locator("[data-run-item]").click()
                else:
                    page.locator("[data-run-toggle]").click()
            page.evaluate(choose, "scratch")
            menu()
            page.locator(".run-add").click()
            for name in ("Run it when a copy is made", "The agent waits until it ends"):                # scratch has no copies
                expect(page.locator(".run-each", has_text=name)).to_be_hidden()
            page.keyboard.press("Escape")
            page.evaluate(choose, NAME)
            menu()
            page.locator(".run-add").click()
            page.locator(".run-form input").nth(0).fill("Install")
            page.locator(".run-form input").nth(1).fill(SAID)
            page.get_by_role("checkbox", name="Run it when a copy is made").check()
            page.locator(".run-form [type=submit]").click()
            expect(page.locator(".run-mark")).to_have_attribute("aria-label", "Runs when a copy is made")
            page.keyboard.press("Escape")
            page.evaluate("() => { document.querySelector('[data-copy-choice] input[value=copy]').checked = true; return HuoCopy.ready('hello', 'opencode', card => document.querySelector('[data-log]').append(card), () => true); }")
            card = page.locator(".setup-card")                                  # HX-90
            expect(card).to_contain_text("Install")
            if "is-folded" in card.get_attribute("class"):                      # nobody waits for it
                card.locator(".setup-head").click()
            card.get_by_role("button", name="See its terminal: Install").click()
            expect(page.locator(".wb-term-bar .wb-tab-name")).to_have_text("Install")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
        finally:
            context.close()
