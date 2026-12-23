"""HX-10, HX-11 and HX-14: pinned and archived conversations, the older ones past the first
page, and a list that says in words what each chat is doing and what waits for the owner."""

from __future__ import annotations

import sqlite3

import pytest

from baton import db, i18n
from baton.chat_history import ChatHistory
from test_chat_layout_browser import chromium, pytestmark as browser_only, server  # noqa: F401
from test_chat_mode_switch import _start, env  # noqa: F401


def _ids(history, **kw):
    return [t["title"] for t in history.list_threads(**kw)]


def _make(history, *titles, agent="codex"):
    return [history.create_thread(agent=agent, folder_key="scratch", title=t)["id"] for t in titles]


# ------------------------------------------------------------------ the store

def test_pinned_come_first_and_archived_leave_the_list_but_not_the_search(tmp_path):
    history = ChatHistory(tmp_path)
    a, b, c = _make(history, "one", "two", "three")
    before = {t["id"]: t["updated_at"] for t in history.list_threads()}
    assert history.set_place(a, pinned=True) and history.set_place(b, archived=True)
    assert _ids(history) == ["one", "three"]
    assert _ids(history, archived=True) == ["two"] and len(_ids(history, archived=None)) == 3
    found = history.list_threads(query="two")
    assert [(t["title"], t["archived"], t["pinned"]) for t in found] == [("two", True, False)]
    assert history.count_threads() == {"kept": 2, "archived": 1, "done": 0}
    # Putting a chat somewhere is not activity.
    assert {t["id"]: t["updated_at"] for t in history.list_threads(archived=None)} == before
    # A pinned one is listed however old it is.
    assert _ids(history, limit=1) == ["one"]
    # Archiving takes the pin off; writing in an archived chat brings it back.
    history.set_place(a, archived=True)
    history.append_message(a, "assistant", "late answer")
    assert "one" not in _ids(history)
    history.append_message(a, "user", "go on")
    assert [(t["title"], t["pinned"]) for t in history.list_threads()][0] == ("one", False)
    assert history.set_place("nope", pinned=True) is False and history.set_place(c) is False


def test_a_database_from_before_gets_the_columns(tmp_path):
    history = ChatHistory(tmp_path)
    [tid] = _make(history, "old")
    with sqlite3.connect(db.db_path(tmp_path)) as conn:
        conn.execute("ALTER TABLE chat_threads DROP COLUMN pinned_at")
        conn.execute("ALTER TABLE chat_threads DROP COLUMN archived_at")
    db._initialized.clear()
    assert [(t["pinned"], t["archived"]) for t in history.list_threads()] == [(False, False)]
    assert history.set_place(tid, pinned=True)


# ------------------------------------------------------------------ the routes

def test_the_route_saves_a_place_and_refuses_a_busy_chat(env, monkeypatch):  # noqa: F811
    client, headers, history = env["client"], env["headers"], env["app"].state.ctx.chat_history
    tid = _start(env)["thread_id"]
    url = f"/api/chat-threads/{tid}"
    assert client.patch(url, json={"pinned": True}).status_code == 403
    assert client.patch(url, json={"pinned": "yes"}, headers=headers).status_code == 400
    assert client.patch(url, json={"pinned": True}, headers=headers).json() == {"ok": True, "pinned": True}
    assert client.patch("/api/chat-threads/nope", json={"archived": True}, headers=headers).status_code == 404

    chat = env["app"].state.ctx.agent_chats.for_thread(tid)
    monkeypatch.setattr(chat, "busy", True)
    busy = client.patch(url, json={"archived": True}, headers=headers)
    assert busy.status_code == 409 and "still working" in busy.json()["detail"]
    monkeypatch.undo()
    assert client.patch(url, json={"archived": True}, headers=headers).is_success
    listed = client.get("/api/chat-threads").json()
    assert (listed["threads"], listed["total"], listed["archived"]) == ([], 0, 1)
    put_away = client.get("/api/chat-threads?archived=true").json()
    assert [t["id"] for t in put_away["threads"]] == [tid] and put_away["total"] == 1
    assert history.get_thread(tid) is not None
    # A title still renames, and nothing else does.
    assert client.patch(url, json={"title": "New name"}, headers=headers).json()["title"] == "New name"
    assert client.patch(url, json={}, headers=headers).status_code == 400


def test_strings_exist_in_both_languages():
    keys = ("word_running", "word_approval", "word_failed", "group_needs", "group_pinned", "pin", "unpin", "archive",
            "unarchive", "archived_done", "archive_busy", "place_failed", "older", "archived_empty", "archived_tag",
            "row_menu")
    for lang in ("en", "es"):
        assert all(i18n.strings(lang)["chat_" + k] for k in keys)


# ------------------------------------------------------------------ the page

def _open(browser, base, width, path="/chat?agent=codex"):
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.set_default_timeout(5000)
    assert page.goto(base + path).ok
    if width < 960:
        page.locator(".sidebar-toggle").click()
    return page


def _menu(page, tid, item):
    row = page.locator(f'.thread-item[data-thread-id="{tid}"]')
    row.hover()
    row.locator(".thread-act").click()
    page.locator("#row-menu").get_by_role("menuitem", name=item, exact=True).click()


@browser_only
@pytest.mark.parametrize("width", [360, 1280])
def test_pin_archive_undo_and_the_archive_view(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    a, b, c = _make(history, "Uno", "Dos", "Tres")
    page = _open(browser, base, width)
    try:
        titles = page.locator(".thread-title")
        expect(titles).to_have_text(["Tres", "Dos", "Uno"])
        _menu(page, a, "Fijar")
        expect(titles).to_have_text(["Uno", "Tres", "Dos"])
        expect(page.locator(".thread-group").first).to_have_text("Fijadas")

        _menu(page, a, "Archivar")
        expect(titles).to_have_text(["Tres", "Dos"])
        page.get_by_text("Deshacer", exact=True).click()
        expect(titles).to_have_text(["Uno", "Tres", "Dos"])          # pinned again too
        _menu(page, b, "Archivar")
        expect(titles).to_have_text(["Uno", "Tres"])

        view = page.locator("[data-history-view]")
        view.select_option("archived")
        expect(titles).to_have_text(["Dos"])
        page.reload()
        expect(view).to_have_value("date")                           # a visit, not a view he comes back to
        if width < 960:
            page.locator(".sidebar-toggle").click()
        page.locator("[data-thread-search]").fill("Dos")
        expect(titles).to_have_text(["Dos"])
        expect(page.locator(".thread-meta")).to_contain_text("Archivada")
        _menu(page, b, "Volver al historial")
        page.locator("[data-thread-search]").fill("")
        expect(titles).to_have_text(["Uno", "Tres", "Dos"])
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # From the keyboard: the menu opens on its first item, arrows move, Escape gives the focus back.
        button = page.locator(f'.thread-item[data-thread-id="{c}"] .thread-act')
        button.focus()
        page.keyboard.press("Enter")
        expect(page.locator("#row-menu button").first).to_be_focused()
        page.keyboard.press("ArrowUp")
        expect(page.locator("#row-menu button").last).to_be_focused()
        page.keyboard.press("Escape")
        expect(button).to_be_focused()
    finally:
        page.close()


@browser_only
def test_older_conversations_are_one_tap_away_and_counted(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    _make(history, *(f"Chat {i}" for i in range(75)))
    page = _open(browser, base, 1280)
    try:
        expect(page.locator(".thread-item")).to_have_count(60)
        older = page.locator(".thread-more")
        expect(older).to_have_text("Ver más antiguas (15)")
        older.click()
        expect(page.locator(".thread-item")).to_have_count(75)
        expect(older).to_have_count(0)
    finally:
        page.close()


@browser_only
def test_a_failure_waits_first_until_he_opens_it(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    bad, _ok = _make(history, "Roto", "Bien")
    history.set_failed(bad, True)
    page = browser.new_page(viewport={"width": 390, "height": 800})
    page.set_default_timeout(5000)
    try:
        page.goto(base + "/chat?agent=codex")
        toggle = page.locator(".sidebar-toggle")
        expect(toggle).to_have_class("btn ghost small sidebar-toggle has-news")   # said with the list closed
        toggle.click()
        expect(page.locator(".thread-title")).to_have_text(["Roto", "Bien"])
        expect(page.locator(".thread-time").first).to_have_text("Falló")
        page.locator(".thread-link").first.click()
        toggle.click()
        expect(page.locator(".thread-title")).to_have_text(["Bien", "Roto"])
        expect(page.locator(".thread-dot")).to_have_count(0)
        expect(toggle).not_to_have_class("btn ghost small sidebar-toggle has-news")
    finally:
        page.close()
