"""HX-91 in the browser: done, groups, the order by hand, the projects of the list, moving one, the moments, back and forward."""

from __future__ import annotations

import json
import re

import pytest

from baton import diagnostics
from baton.i18n import STRINGS
from test_chat_layout_browser import chat_site
from test_hx21_git_actions import his  # noqa: F401
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx58_list import make, menu
from test_hx68_projects import place, repo_of  # noqa: F401

pytestmark = browser_only
EN = STRINGS["en"]
CHAT = "/chat?agent=claude-code"


@pytest.fixture
def desk(chromium, huo):  # noqa: F811
    """desk(width, path, …) → (page, expect). It fails if the page had an error of its own."""
    browser, expect = chromium
    opened, errors = [], []
    with chat_site(huo[0]) as base:
        def go(width=1280, path=CHAT, before="", **how):
            context = browser.new_context(viewport={"width": width, "height": 860}, timezone_id="Europe/Madrid", has_touch=width < 700, **how)
            page = context.new_page()
            page.set_default_timeout(8000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            if before:
                page.add_init_script(before)
            page.goto(base + path)
            opened.append(context)
            return page, expect
        yield go
        for context in opened:
            context.close()
    assert not errors


def row(page, name):
    return page.locator(".thread-item", has_text=name)


def shown(page):
    return [text.strip() for text in page.locator(".thread-item .thread-title").all_inner_texts()]


def test_one_is_done_and_it_can_be_taken_back(desk, huo):  # noqa: F811
    history = huo[0].state.ctx.chat_history
    for name in ("Una", "Dos", "Tres"):
        make(history, name)
    page, expect = desk()
    row(page, "Una").hover()
    page.get_by_role("button", name=f"{EN['ls_done']}: Una").click()
    expect(row(page, "Una")).to_have_count(0)
    head = page.locator('.thread-group[data-group="done"] button')
    expect(head).to_have_text(EN["ls_done_group"] + "1")
    page.keyboard.press("Control+z")
    expect(row(page, "Una")).to_have_count(1)
    expect(head).to_have_count(0)
    menu(page, "Una", EN["ls_done"])
    head.click()
    expect(head).to_have_attribute("aria-expanded", "true")
    menu(page, "Una", EN["ls_reopen"])
    expect(head).to_have_count(0)
    menu(page, "Una", "Select")
    row(page, "Dos").locator(".thread-link").click()
    page.get_by_role("toolbar", name="The selected conversations").get_by_role("button", name=EN["ls_done"]).click()
    expect(page.locator(".thread-item:not([data-zone=done])")).to_have_count(1)
    assert {t["title"] for t in history.list_threads(done=True)} == {"Una", "Dos"}


def test_a_group_with_the_keys_and_with_the_mouse(desk, huo):  # noqa: F811
    ctx = huo[0].state.ctx
    for name in ("Una", "Dos", "Tres"):
        make(ctx.chat_history, name)
    page, expect = desk()
    menu(page, "Una", EN["ls_group"], EN["ls_group_new"])
    box = page.get_by_role("dialog", name=EN["ls_group_new"].rstrip("…"))
    expect(box.get_by_label(EN["ls_group_name"])).to_be_focused()
    page.keyboard.type("Lanzamiento")
    box.get_by_role("radio", name="rocket").check()
    page.keyboard.press("Enter")
    expect(box).to_have_count(0)
    group = page.locator(".thread-folder[data-group]")
    expect(group.locator("summary")).to_contain_text("Lanzamiento")
    expect(group.locator(".thread-item")).to_have_count(1)
    row(page, "Dos").drag_to(group.locator("summary"))
    expect(group.locator(".thread-item")).to_have_count(2)
    row(page, "Dos").drag_to(page.locator('.thread-group[data-group="today"]'))
    expect(group.locator(".thread-item")).to_have_count(1)
    # A name that exists is that group; another group cannot take it, and what he wrote stays.
    menu(page, "Tres", EN["ls_group"], EN["ls_group_new"])
    page.get_by_role("dialog").get_by_label(EN["ls_group_name"]).fill("lanzamiento")
    page.keyboard.press("Enter")
    expect(group).to_have_count(1)
    expect(group.locator(".thread-item")).to_have_count(2)
    menu(page, "Tres", EN["ls_group"], EN["ls_group_new"])
    page.get_by_role("dialog").get_by_label(EN["ls_group_name"]).fill("Otro")
    page.keyboard.press("Enter")
    expect(group).to_have_count(2)
    expect(group.first.locator("summary")).to_contain_text("Otro")             # the new one first
    group.first.locator("summary").hover()
    group.first.locator("summary button").click()
    page.get_by_role("menuitem", name=EN["ls_group_change"]).click()
    page.get_by_role("dialog").get_by_label(EN["ls_group_name"]).fill("lanzamiento")
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog").get_by_role("alert")).to_have_text(EN["ls_err_taken"])
    expect(page.get_by_role("dialog").get_by_label(EN["ls_group_name"])).to_have_value("lanzamiento")
    page.keyboard.press("Escape")
    # Up and down by the menu, and the group in front of the other.
    group.nth(1).locator("summary").hover()
    group.nth(1).locator("summary button").click()
    page.get_by_role("menuitem", name=EN["ls_up"]).click()
    expect(group.first.locator("summary")).to_contain_text("Lanzamiento")
    group.nth(1).locator("summary").drag_to(group.first.locator("summary"), target_position={"x": 40, "y": 3})
    expect(group.first.locator("summary")).to_contain_text("Otro")
    group.nth(1).locator("summary").drag_to(group.first.locator("summary"), target_position={"x": 40, "y": 3})
    expect(group.first.locator("summary")).to_contain_text("Lanzamiento")
    group.first.locator("summary").hover()
    group.first.locator("summary button").click()
    page.get_by_role("menuitem", name=EN["ls_group_undo"]).click()
    expect(group).to_have_count(1)
    assert sorted(shown(page)) == ["Dos", "Tres", "Una"]


def test_the_pinned_go_where_he_drops_them(desk, huo):  # noqa: F811
    history = huo[0].state.ctx.chat_history
    ids = [make(history, name) for name in ("Una", "Dos", "Tres", "Cuatro")]
    for one in ids[:3]:
        history.set_place(one, pinned=True)
    page, expect = desk()
    pinned = page.locator('.thread-item[data-zone="pinned"] .thread-title')
    expect(pinned).to_have_count(3)
    first, last = pinned.first.inner_text(), pinned.nth(2).inner_text()
    row(page, last).drag_to(row(page, first), target_position={"x": 60, "y": 3})
    expect(pinned.first).to_have_text(last)
    menu(page, last, EN["ls_down"])
    expect(pinned.nth(1)).to_have_text(last)
    row(page, "Cuatro").drag_to(row(page, last), target_position={"x": 60, "y": 3})
    expect(pinned).to_have_text([first, "Cuatro", last, re.compile(".")])
    page.reload()
    expect(pinned).to_have_text([first, "Cuatro", last, re.compile(".")])


def test_only_some_projects_the_last_searches_and_the_way_back(desk, huo):  # noqa: F811
    history = huo[0].state.ctx.chat_history
    for name, folder in (("Una", "u/uno"), ("Dos", "u/dos"), ("Tres", "u/tres")):
        make(history, name, folder=folder)
    page, expect = desk()
    page.get_by_role("button", name=EN["ls_filter"]).click()
    panel = page.get_by_role("group", name=EN["ls_filter"])
    panel.get_by_role("checkbox").nth(0).check()
    expect(page.locator(".thread-item")).to_have_count(1)
    panel.get_by_role("checkbox").nth(1).check()
    expect(page.locator(".thread-item")).to_have_count(2)
    page.keyboard.press("Escape")
    chip = page.locator(".thread-only")
    expect(chip).to_have_text(EN["ls_filter_n"].format(n=2))
    page.reload()
    expect(page.locator(".thread-item")).to_have_count(2)
    chip.click()
    expect(page.locator(".thread-item")).to_have_count(3)
    # What he looked for, offered again.
    find = page.locator("[data-thread-search]")
    find.fill("tres")
    page.keyboard.press("Enter")
    expect(page.locator(".thread-item")).to_have_count(1)
    find.fill("")
    past = page.get_by_role("group", name=EN["ls_recent"])
    page.keyboard.press("ArrowDown")
    expect(past.get_by_role("button", name="tres")).to_be_focused()
    page.keyboard.press("Enter")
    expect(find).to_have_value("tres")
    find.fill("")
    past.get_by_role("button", name=EN["ls_recent_clear"]).click()
    expect(past).to_have_count(0)
    # From one to another, and back with the browser's own keys.
    title = page.locator("[data-chat-title]")
    row(page, "Una").locator(".thread-link").click()
    expect(title).to_have_text("Una")
    row(page, "Dos").locator(".thread-link").click()
    expect(title).to_have_text("Dos")
    page.go_back()
    expect(title).to_have_text("Una")
    page.go_forward()
    expect(title).to_have_text("Dos")


def test_one_goes_to_another_project(desk, place):  # noqa: F811
    app, _client, _headers, root, _disk = place
    ctx = app.state.ctx
    repo_of(root / "uno", "u/uno")
    repo_of(root / "dos", "u/dos")
    ctx.runner.repos.forget()
    tid = make(ctx.chat_history, "Viaja", folder="u/uno", said="mira el login")
    page, expect = desk(path=f"{CHAT}&thread={tid}")
    menu(page, "Viaja", EN["ls_move_menu"])
    box = page.get_by_role("dialog", name=EN["ls_move_title"])
    box.get_by_role("radio", name="dos").check()
    box.get_by_role("button", name=EN["ls_move_ok"]).click()
    expect(box).to_have_count(0)
    expect(page.get_by_role("separator", name=EN["ls_moved_line"].replace("{from}", "uno").replace("{to}", "dos"))).to_be_visible()
    assert ctx.chat_history.get_thread(tid)["folder_key"] == "u/dos"


def test_his_moments_are_in_the_menu(desk, huo):  # noqa: F811
    make(huo[0].state.ctx.chat_history, "Una")
    page, expect = desk(path="/settings#s-chats")
    own = page.locator("#own-chat_snooze")
    lines = own.locator(".st-moment")
    expect(lines).to_have_count(4)
    lines.first.get_by_label(EN["ls_m_n"]).fill("90")
    lines.first.get_by_label(EN["ls_m_unit"]).select_option("minute")
    own.get_by_role("button", name=EN["ls_m_add"]).click()
    lines.nth(4).get_by_label(EN["ls_m_at"]).fill("07:15")
    lines.nth(4).get_by_label(EN["ls_m_at"]).blur()
    lines.nth(1).get_by_role("button", name=EN["ls_m_out"]).click()
    expect(own.get_by_role("status")).to_have_text(EN["ls_m_saved"])
    expect(lines).to_have_count(4)
    page.wait_for_load_state("networkidle")
    page, expect = desk()
    menu(page, "Una", "Put off")
    items = page.get_by_role("menuitem")
    expect(items.filter(has_text="07:15")).to_have_count(1)
    expect(items.filter(has_text="90")).to_have_count(1)
    page.get_by_role("menuitem", name=EN["ls_forever"]).click()
    expect(page.get_by_text(EN["ls_forever_done"])).to_be_visible()
    page.locator('.thread-group[data-group="away"] button').click()
    expect(row(page, "Una")).to_contain_text(EN["ls_forever_short"])


def test_a_computer_with_too_much_on_it_says_so_until_he_hides_it(desk, huo, monkeypatch):  # noqa: F811
    from baton.routes import chat as routes
    monkeypatch.setattr(routes, "_strain", lambda ctx: [{"what": "memory", "value": 96}])
    monkeypatch.setattr(diagnostics, "heaviest", lambda ctx: [{"kind": "chat", "id": "x", "name": "Una", "href": "/chat", "memory": 2_100_000_000}])
    make(huo[0].state.ctx.chat_history, "Una")
    page, expect = desk()
    bell = page.locator(".ls-strain")
    expect(bell).to_have_attribute("aria-label", f"{EN['ls_strain']}: {EN['ls_strain_memory'].format(n=96)}")
    bell.click()
    expect(page.get_by_role("menuitem", name="Una")).to_contain_text("2.1 GB")
    page.get_by_role("menuitem", name=EN["ls_strain_hide"]).click()
    page.get_by_role("menuitem", name=EN["ls_strain_hour"]).click()
    expect(bell).to_have_count(0)
    page.reload()
    expect(row(page, "Una")).to_be_visible()
    expect(bell).to_have_count(0)


@pytest.mark.parametrize("width", [390, 1440])
def test_it_fits(desk, huo, width):  # noqa: F811
    app, client, headers = huo
    history = app.state.ctx.chat_history
    ids = [make(history, f"Una conversación con un nombre bastante largo {n}", folder=f"usuario/proyecto-de-nombre-largo-{n % 3}") for n in range(6)]
    client.post("/api/chat-groups", headers=headers, json={"do": "make", "name": "Un grupo con un nombre que no cabe en la lista", "icon": "rocket", "threads": ids[:2]})
    history.set_place(ids[5], done=True)
    page, expect = desk(width)
    if width < 700:
        page.locator(".chat-topbar [data-sidebar-toggle]").click()
    expect(page.locator(".thread-folder[data-group]")).to_be_visible()
    page.get_by_role("button", name=EN["ls_filter"]).click()
    page.get_by_role("group", name=EN["ls_filter"]).get_by_role("checkbox").first.check()
    expect(page.locator(".thread-only")).to_be_visible()
    small = page.evaluate("""() => [...document.querySelectorAll('.ls-filter-row, .ls-filter-all')].filter(n => n.getBoundingClientRect().height < 44).map(n => n.className)""")
    assert width > 700 or small == [], json.dumps(small)
    wide = page.evaluate("""() => [...document.querySelectorAll('.ls-filter, .ls-filter-row, .thread-folder summary, .thread-only, .thread-item')]
        .filter(n => n.getBoundingClientRect().right > document.documentElement.clientWidth + 1 || n.getBoundingClientRect().left < -1).map(n => n.className)""")
    assert wide == [] and page.evaluate("document.documentElement.scrollWidth") <= width
    page.keyboard.press("Escape")                                            # only the filter: the list stays
    expect(page.locator(".ls-filter")).to_have_count(0)
    expect(page.get_by_role("button", name=EN["ls_filter_n"].format(n=1), exact=True).first).to_be_focused()
    expect(page.locator(".thread-only")).to_be_in_viewport()
