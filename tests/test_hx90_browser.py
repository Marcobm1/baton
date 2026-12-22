"""HX-90 in a browser: the cleaning rules and the place of the copies in the storage page."""

from __future__ import annotations

import os
import time

import pytest

from baton import chat_copies, copy_rules, db, web
from baton.config import Settings
from test_chat_layout_browser import chat_site
from test_hx21_git_actions import his  # noqa: F401
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401
from test_hx90_rules import NAME, repo  # noqa: F401


@pytest.fixture
def huo(tmp_path, repo):  # noqa: F811
    app = web.create_app(Settings(data_dir=tmp_path / "data", local_paths=f"{NAME}={repo}", self_update=False))
    with chat_site(app) as base:
        yield app.state.ctx, base


@browser_only
def test_the_rules_say_what_would_go_and_the_second_press_deletes_it(chromium, huo, repo, tmp_path, monkeypatch):  # noqa: F811
    browser, expect = chromium
    ctx, base = huo
    data, old = ctx.settings.data_dir, time.time() - 9 * 86400
    goes, stays = (chat_copies.create(data, NAME, repo) for _ in range(2))
    (stays["path"] / "mine.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(copy_rules, "about", lambda data_dir, copy: {"threads": [], "used": old})
    with db.connect(data) as conn:
        conn.execute("UPDATE chat_copies SET created_at = ?", (old,))
    (data / "tasks").mkdir(exist_ok=True)
    log = data / "tasks/old.log"
    log.write_text("x" * 5000, encoding="utf-8")
    os.utime(log, (old - 40 * 86400,) * 2)
    tab = browser.new_page(viewport={"width": 1280, "height": 900})
    errors: list[str] = []
    tab.on("pageerror", lambda e: errors.append(str(e)))
    try:
        tab.goto(f"{base}/settings#s-storage")
        look = tab.get_by_role("button", name="See what would go")
        expect(look).to_be_disabled()                           # no rule is on
        expect(tab.locator("[data-clean-said]")).to_have_text("No rule is on.")
        tab.locator("#own-clean_own [role=switch]").check()
        tab.wait_for_url("**own=clean_own**")
        look.click()
        would = tab.locator(".cl-report")
        expect(would).to_contain_text(goes["branch"])
        expect(would).to_contain_text("files not committed: 1")
        tab.get_by_role("button", name="Delete these copies").click()
        assert goes["path"].is_dir()                            # the first press only asks
        tab.get_by_role("button", name="Sure? Delete them").click()
        expect(tab.locator(".cl-title")).to_contain_text("Last time")
        assert not goes["path"].exists() and stays["path"].is_dir()
        # The old log: how much first, and gone with the second press.
        button = tab.locator("[data-old-do]")
        expect(button).to_have_text("Delete 5 KB")
        button.press("Enter")
        expect(button).to_have_text("Sure? Delete them")
        tab.locator("[data-place-now]").focus()                 # he went to another thing
        expect(button).to_have_text("Delete 5 KB")
        button.press("Enter")
        button.press("Enter")
        expect(button).to_be_hidden()
        assert not log.exists()
        # Where the new ones go.
        field = tab.locator("[data-place-now]")
        field.fill("copies")
        field.press("Enter")
        expect(tab.locator("[data-place-said]")).to_have_text("Write the whole address of a folder, from the disk on.")
        field.fill(str(tmp_path / "elsewhere"))
        field.press("Enter")
        expect(tab.locator("[data-place-said]")).to_have_text("The new copies will go there.")
        assert chat_copies.chosen(data) == str((tmp_path / "elsewhere").resolve())
        tab.get_by_role("button", name="Use the usual one").click()
        expect(field).to_have_value(str(chat_copies.usual(data)))
        assert errors == []
    finally:
        tab.close()
