"""HX-58: the list of conversations: put off, several at once, states, projects, the last ones."""

from __future__ import annotations

import time

import pytest

from baton import own_settings
from baton.chat_history import ChatHistory
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401


def make(history, title, *, folder="scratch", agent="claude-code", said="hola", days=0):
    tid = history.create_thread(agent=agent, folder_key=folder, folder_label=folder, title=title)["id"]
    history.append_message(tid, "user", said)
    history.append_message(tid, "assistant", f"Respuesta de {title}")
    if days:
        from baton import db
        with db.connect(history.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (time.time() - days * 86400, tid))
    return tid


def test_one_put_off_leaves_the_list_and_comes_back_first(tmp_path):
    history = ChatHistory(tmp_path)
    old, new = make(history, "Vieja", days=3), make(history, "Nueva")
    names = lambda **how: [t["title"] for t in history.list_threads(**how)]  # noqa: E731
    assert history.set_place(old, snoozed_until=time.time() + 60)
    assert names(snoozed=False) == ["Nueva"] and names(snoozed=True) == ["Vieja"] and names() == ["Nueva", "Vieja"]
    assert names(query="vieja", snoozed=False) == ["Vieja"]                 # a search finds it anyway
    history.set_place(old, snoozed_until=time.time() + 0.05)
    time.sleep(0.1)
    back = history.list_threads(snoozed=False)
    assert [(t["title"], t["back"]) for t in back] == [("Vieja", True), ("Nueva", False)]
    history.set_place(new, snoozed_until=time.time() + 600)
    history.append_message(new, "user", "sigo")                              # writing in it brings it back
    assert names(snoozed=True) == []


def test_old_ones_are_archived_but_not_what_he_keeps(tmp_path):
    history = ChatHistory(tmp_path)
    ids = {name: make(history, name, days=20) for name in ("vieja", "fijada", "pospuesta", "trabaja")}
    make(history, "nueva")
    history.set_place(ids["fijada"], pinned=True)
    history.set_place(ids["pospuesta"], snoozed_until=time.time() + 600)
    assert history.tidy(14, {ids["trabaja"]}) == 1
    assert [t["title"] for t in history.list_threads(archived=True)] == ["vieja"]
    assert own_settings.get(tmp_path, "chat_tidy") == "never"                # only if he asks for it


def test_the_routes(huo):  # noqa: F811
    app, client, headers = huo
    history = app.state.ctx.chat_history
    one, two = make(history, "Una"), make(history, "Dos")
    history.append_message(two, "system", "until 3", meta="usage-limit")
    history.set_failed(two, True)
    change = lambda tid, **body: client.patch(f"/api/chat-threads/{tid}", headers=headers, json=body)  # noqa: E731
    for bad in (True, -5, 1, "x", time.time() + 400 * 86400):
        assert change(one, snoozed_until=bad).status_code == 400
    assert change(one, snoozed_until=time.time() + 600).status_code == 200
    got = client.get("/api/chat-threads").json()
    assert [t["title"] for t in got["snoozed"]] == ["Una"] and got["total"] == 1
    assert {t["title"]: t["state"] for t in got["threads"]} == {"Dos": "limit"}
    assert client.get(f"/api/chat-threads/{two}/card").json() == {"said": {"role": "assistant", "text": "Respuesta de Dos"}, "pulls": []}
    pin = lambda **body: client.post("/api/chat-projects", headers=headers, json=body)  # noqa: E731
    assert pin(key="u/a", pinned=True).status_code == pin(key="u/b", pinned=True).status_code == 200
    assert pin(key="u/a", pinned=False).json()["pinned_projects"] == ["u/b"] == client.get("/api/chat-threads").json()["pinned_projects"]
    assert pin(key="", pinned=True).status_code == pin(key="x").status_code == 400


def test_what_a_live_one_is_doing(huo):  # noqa: F811
    app, client, _headers = huo
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    tid = chat._thread_id
    app.state.ctx.chat_history.append_message(tid, "user", "x")
    row = lambda: next(t for t in client.get("/api/chat-threads").json()["threads"] if t["id"] == tid)  # noqa: E731
    chat.pending["q"] = object()
    chat._questions["q"] = [{}]
    assert row()["state"] == "question"
    chat.pending["p"] = object()
    assert row()["state"] == "approval"
    chat.pending.clear()
    chat._questions.clear()
    chat.busy, chat.goal = True, {"state": "active", "used": 2, "max": 5}
    assert row()["state"] == "running" and row()["goal"] == "2/5"
    app.state.ctx.chat_history.set_place(tid, snoozed_until=time.time() + 600)
    assert row()["state"] == "running"                                       # one at work is not away
    chat.busy, chat.goal = False, None


@pytest.fixture
def page(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        context = browser.new_context(viewport={"width": 1280, "height": 860}, permissions=["clipboard-read", "clipboard-write"], timezone_id="Europe/Madrid")
        tab = context.new_page()
        tab.set_default_timeout(8000)
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        yield tab, base, expect
        assert not errors
        context.close()


def menu(page, name, *items):
    page.locator(".thread-item", has_text=name).hover()
    page.locator(".thread-item", has_text=name).locator(".thread-act").click()
    for item in items:
        page.get_by_role("menuitem", name=item, exact=True).click()


@browser_only
def test_he_puts_one_off_and_takes_it_back(page, huo):  # noqa: F811
    tab, base, expect = page
    history = huo[0].state.ctx.chat_history
    make(history, "Una")
    make(history, "Dos")
    tab.goto(base + "/chat?agent=claude-code")
    menu(tab, "Una", "Put off")
    tab.get_by_role("menuitem", name="In an hour").click()
    expect(tab.locator(".thread-item", has_text="Una")).to_have_count(0)
    away = tab.locator('.thread-group[data-group="away"] button')
    expect(away).to_have_text("Put off1")
    away.click()
    expect(tab.locator(".thread-item", has_text="Una")).to_be_visible()
    tab.keyboard.press("Control+z")                          # its Undo is still there
    expect(away).to_have_count(0)
    expect(tab.locator(".thread-item", has_text="Una")).to_be_visible()
    menu(tab, "Dos", "Put off", "Choose the time…")
    tab.locator(".sn-dialog input").fill("2099-01-01T10:00")
    tab.get_by_role("button", name="Put off").last.click()
    expect(tab.get_by_text("Choose a time from now")).to_be_visible()


@browser_only
def test_several_at_once(page, huo):  # noqa: F811
    tab, base, expect = page
    history = huo[0].state.ctx.chat_history
    for name in ("Uno", "Dos", "Tres", "Cuatro"):
        make(history, name)
    tab.goto(base + "/chat?agent=claude-code")
    menu(tab, "Cuatro", "Select")
    tab.locator(".thread-item", has_text="Dos").locator(".thread-link").click(modifiers=["Shift"])
    bar = tab.get_by_role("toolbar", name="The selected conversations")
    expect(bar).to_contain_text("3 selected")
    bar.get_by_role("button", name="Archive").click()
    expect(tab.locator(".thread-item")).to_have_count(1)
    tab.keyboard.press("Control+z")
    expect(tab.locator(".thread-item")).to_have_count(4)
    menu(tab, "Uno", "Select")
    tab.locator(".thread-item", has_text="Tres").locator(".thread-link").click()
    bar.get_by_role("button", name="Delete").click()
    bar.get_by_role("button", name="Delete").click()
    expect(tab.locator(".thread-item")).to_have_count(2)
    expect(bar).to_have_count(0)
    assert {t["title"] for t in history.list_threads()} == {"Dos", "Cuatro"}


@browser_only
def test_projects_drafts_and_the_last_ones(page, huo):  # noqa: F811
    tab, base, expect = page
    history = huo[0].state.ctx.chat_history
    a, b = make(history, "Primera", folder="u/uno"), make(history, "Segunda", folder="u/dos")
    tab.goto(base + f"/chat?agent=claude-code&thread={a}")
    tab.locator("[data-text]").fill("a medias")
    tab.locator(".thread-item", has_text="Segunda").locator(".thread-link").click()
    expect(tab.locator("[data-chat-title]")).to_have_text("Segunda")
    expect(tab.locator(".thread-item", has_text="Primera").locator(".thread-time")).to_have_text("Draft")
    # Alt and the key to the left of 1: the one before.
    tab.keyboard.down("Alt")
    tab.keyboard.press("Backquote")
    expect(tab.get_by_role("listbox", name="Recent conversations").get_by_role("option", selected=True)).to_contain_text("Primera")
    tab.keyboard.up("Alt")
    expect(tab.locator("[data-chat-title]")).to_have_text("Primera")
    expect(tab.locator("[data-text]")).to_have_value("a medias")
    # A glance, and what it copies.
    tab.locator(".thread-item", has_text="Segunda").hover()
    expect(tab.locator(".thread-glance")).to_contain_text("Respuesta de Segunda")
    menu(tab, "Segunda", "Copy", "Its link")
    assert tab.evaluate("navigator.clipboard.readText()") == f"{base}/chat?agent=claude-code&thread={b}"
    tab.locator("[data-history-view]").select_option("project")
    heads = tab.locator(".thread-folder summary > span:first-child")
    expect(heads).to_have_count(2)
    before = heads.all_inner_texts()
    last = tab.locator(".thread-folder", has_text=before[-1])
    last.locator("summary").hover()
    assert last.locator("summary a").get_attribute("href").endswith("folder=" + before[-1].replace("/", "%2F"))
    last.locator("summary button").click()
    tab.get_by_role("menuitem", name="Keep this project first").click()
    expect(heads.first).to_have_text(before[-1])
    last = tab.locator(".thread-folder", has_text=before[-1])
    last.locator("summary").hover()
    last.locator("summary button").click()
    tab.get_by_role("menuitem", name="Show only this project").click()
    expect(tab.locator(".thread-item")).to_have_count(1)
    tab.get_by_role("button", name=before[-1].split("/")[-1], exact=True).click()
    expect(tab.locator(".thread-item")).to_have_count(2)


@browser_only
def test_another_device_sees_it_at_once(page, huo):  # noqa: F811
    tab, base, expect = page
    history = huo[0].state.ctx.chat_history
    one = make(history, "Una")
    tab.goto(base + "/chat?agent=claude-code")
    expect(tab.locator(".thread-item")).to_have_count(1)
    tab.wait_for_timeout(900)
    history.rename_thread(one, "Otra")
    expect(tab.locator(".thread-title")).to_have_text("Otra", timeout=12000)
    history.set_place(one, snoozed_until=time.time() + 4)
    expect(tab.locator('.thread-group[data-group="away"]')).to_be_visible(timeout=12000)
    expect(tab.locator('.thread-group[data-group="needs"]')).to_be_visible(timeout=15000)
    expect(tab.locator(".thread-time")).to_have_text("Back")
    tab.locator(".thread-link").click()
    _wait(lambda: not history.list_threads()[0]["back"])


def test_a_glance_reads_as_words():
    from baton.chat_history import plain_words
    said = plain_words("## Hecho\n\n- `auth/session.py`: **bien**, [la PR](https://x)\n\n| a | b |\n|---|---|\n\n```py\nx = 1\n```\nfin 2 * 3")
    assert said.split() == "Hecho auth/session.py: bien, la PR fin 2 * 3".split()


@browser_only
def test_an_older_list_never_covers_a_newer_one(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    tid = make(app.state.ctx.chat_history, "Primero")
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1280, "height": 820})
        page.set_default_timeout(8000)
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={tid}")
            title, late = page.locator(".thread-title").first, []
            expect(title).to_have_text("Primero")
            page.route("**/api/chat-threads?*", lambda route: late.append((route, route.fetch())) if not late else route.continue_())
            page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
            _wait(lambda: late or page.wait_for_timeout(20))
            app.state.ctx.chat_history.rename_thread(tid, "Segundo")
            page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
            expect(title).to_have_text("Segundo")
            page.evaluate("""() => { window.shown = []; new MutationObserver(() => shown.push(document.querySelector('.thread-title').textContent))
                .observe(document.querySelector('.thread-title').closest('nav, ul, [data-thread-list]') || document.body, { childList: true, subtree: true }); }""")
            late[0][0].fulfill(response=late[0][1])
            page.wait_for_timeout(300)
            assert "Primero" not in page.evaluate("shown") and title.inner_text() == "Segundo"
            # And it does not take away the menu he has open: it waits until it closes.
            page.locator(".thread-act").first.click()
            app.state.ctx.chat_history.rename_thread(tid, "Tercero")
            page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
            page.wait_for_timeout(300)
            expect(page.get_by_role("menuitem", name="Rename")).to_be_visible()
            page.keyboard.press("Escape")
            expect(title).to_have_text("Tercero")
        finally:
            page.close()
