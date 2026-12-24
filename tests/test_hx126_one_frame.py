"""HX-126: one frame for every page. The strip of his places and the list of his conversations are the same everywhere
but in Learn, so to read a chat he no longer leaves the page's own menu, nor the other way round."""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.i18n import strings
from baton.routes import chat as chat_routes
from baton.townhall_bridge import LiveTownHallStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401
from test_hx37_keys_browser import _threads
from test_tc13_debate_browser import PEOPLE, SessionRecord

STATIC = Path(web.__file__).with_name("static")
SCRIPTS = ("thread-list.js", "chat-list.js", "chat-recent.js")
# What the list asks for that is not a word: the agent's moments come from the server's answer.
NOT_WORDS = {"moments", "ans", "ls"}


def _asked() -> set[str]:
    code = "\n".join((STATIC / name).read_text(encoding="utf-8") for name in SCRIPTS)
    words = set(re.findall(r"\bT\.([a-z_]+)", code)) | set(re.findall(r'\bstr\("([a-z_]+)"', code))
    named = re.search(r"var WORD = \{([^}]*)\}", code)
    assert named, "the words of a row's state moved: tell this test where"
    return (words | set(re.findall(r'"([a-z_]+)"', named[1])) | {"waits_checks", "waits_helpers", "waits_tasks"}) - NOT_WORDS


@pytest.mark.parametrize("lang", ["en", "es"])
def test_every_word_the_list_asks_for_travels_to_the_pages_without_a_chat(lang):
    """A word that is missing here is English on a Spanish page, or a list that is not drawn at all."""
    said = chat_routes.list_words(strings(lang), lang)
    assert sorted(_asked() - said.keys()) == []
    assert said["ls"]["icons"] and said["ans"]["copy_path"]
    assert all(said[key] for key in _asked())


@pytest.fixture
def client(tmp_path):
    with TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, chat_scratch=str(tmp_path / "s")))) as c:
        yield c


@pytest.mark.parametrize("path", ["/tasks", "/tasks/new", "/tasks/workflows", "/townhall", "/townhall/history", "/quotas", "/settings",
                                  "/notes", "/ranking", "/models", "/tools", "/helpers", "/machines", "/chat?agent=codex"])
def test_the_frame_is_on_the_page_once(client, path):
    page = client.get(path)
    assert page.status_code == 200
    for part in ('id="side-nav"', 'id="chat-sidebar"', "data-thread-list>", "data-thread-search", "/static/thread-list.js", "/static/thread-list.css"):
        assert page.text.count(part) == 1, (path, part)
    # The chat has its own words, and only one of the two goes with the page.
    assert ('id="list-strings"' in page.text) is (not path.startswith("/chat"))


def test_learn_keeps_its_own(client):
    page = client.get("/learn").text
    assert 'id="chat-sidebar"' not in page and "thread-list.js" not in page


@pytest.fixture
def tab(chromium, server):  # noqa: F811
    context = chromium[0].new_context(viewport={"width": 1400, "height": 860}, service_workers="block")
    page = context.new_page()
    page.faults = []
    page.on("pageerror", lambda e: page.faults.append(str(e)))
    page.on("console", lambda m: page.faults.append(m.text) if "was not drawn" in m.text else None)
    yield page
    assert page.faults == []
    context.close()


def test_the_list_is_drawn_on_the_pages_with_words_of_their_own(chromium, server, tab):  # noqa: F811
    """/pulls and a debate have a small set of chat words for their composer: the list must not take them for its own."""
    _, expect = chromium
    base, history = server
    newest = _threads(history, 3)[0]
    LiveTownHallStore(history.data_dir / "townhall.sqlite3", lambda _sid: None).save(SessionRecord(
        id="hecho1", topic="¿Índice?", mode="council", status="completed", workspace="", language="es", participants=PEOPLE,
        started_at=1.0, finished_at=60.0, turns=[]))
    for path in ("/pulls", "/townhall/hecho1", "/tasks", "/settings"):
        tab.goto(base + path)
        expect(tab.locator(".thread-item")).to_have_count(3)
        expect(tab.locator(".thread-item.is-active")).to_have_count(0)
    tab.locator(f'[data-thread-id="{newest}"] a').first.click()
    tab.wait_for_url(re.compile(newest))
    expect(tab.locator(".msg-user")).to_contain_text("Hola")
    expect(tab.locator(f'[data-thread-id="{newest}"]')).to_have_class(re.compile("is-active"))


def test_folded_on_one_page_is_folded_on_the_next(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, history = server
    _threads(history, 2)
    tab.goto(f"{base}/tasks")
    column, button = tab.locator("#chat-sidebar"), tab.locator(".rail-list")
    expect(column).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")
    tab.keyboard.press("Control+KeyB")
    expect(column).to_be_hidden()
    expect(button).to_have_attribute("aria-expanded", "false")
    main = tab.locator("main").bounding_box()
    assert main["x"] < 60, main                              # the page takes the place of the list
    tab.goto(f"{base}/chat?agent=codex")
    expect(column).to_be_hidden()
    button.click()
    expect(column).to_be_visible()
    tab.goto(f"{base}/quotas")
    expect(column).to_be_visible()


def test_the_rows_are_there_before_the_server_answers(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, history = server
    _threads(history, 3)
    tab.goto(f"{base}/chat?agent=codex&thread={history.list_threads()[0]['id']}")
    expect(tab.locator(".thread-item.is-active")).to_have_count(1)
    held = []
    tab.route("**/api/chat-threads?*", lambda route: held.append(route))
    tab.route("**/api/chat-threads", lambda route: held.append(route))
    tab.goto(f"{base}/tasks")
    expect(tab.locator(".thread-item")).to_have_count(3)
    expect(tab.locator(".thread-item.is-active")).to_have_count(0)   # nothing of the page before stays marked
    until = time.time() + 10
    while not held and time.time() < until:
        tab.wait_for_timeout(50)
    assert held, "the list never asked for its rows"
    for route in held:
        route.continue_()


def test_on_a_phone_it_is_a_drawer_over_any_page(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    newest = _threads(history, 2)[0]
    context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, service_workers="block")
    try:
        page = context.new_page()
        page.goto(f"{base}/tasks")
        drawer = page.locator("#chat-sidebar")
        expect(page.locator("#side-nav")).to_be_hidden()
        expect(drawer).not_to_be_in_viewport()
        page.locator(".mobile-top [data-sidebar-toggle]").click()
        expect(drawer).to_be_in_viewport()
        expect(page.locator(".thread-item")).to_have_count(2)
        page.keyboard.press("Escape")                        # as Android's Back does (static/back.js): it closes, the page stays
        expect(drawer).not_to_be_in_viewport()
        assert page.url.endswith("/tasks")
        page.locator(".mobile-top [data-sidebar-toggle]").click()
        page.locator(f'[data-thread-id="{newest}"] a').first.click()
        page.wait_for_url(re.compile(newest))
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()


def test_the_place_he_is_in_is_marked_and_each_one_says_its_name(chromium, server, tab):  # noqa: F811
    _, expect = chromium
    base, _history = server
    tab.goto(f"{base}/quotas")
    here = tab.locator('#side-nav [aria-current="page"]')
    expect(here).to_have_count(1)
    expect(here).to_have_attribute("href", "/quotas")
    names = tab.locator("#side-nav > a:visible, #side-nav .rail-end > a:visible, #side-nav button.rail-btn:visible").evaluate_all(
        "all => all.map(el => [el.getAttribute('aria-label') || el.textContent.trim(), el.dataset.tip || ''])")
    assert len(names) > 8 and all(label and tip for label, tip in names), names
    tab.goto(f"{base}/ranking")                               # one of those behind "More"
    expect(tab.locator('[popovertarget="rail-more"]')).to_have_attribute("data-here", "")
    tab.locator('[popovertarget="rail-more"]').click()
    expect(tab.locator('#rail-more [aria-current="page"]')).to_have_attribute("href", "/ranking")
    tab.keyboard.press("Escape")
    expect(tab.locator("#rail-more")).to_be_hidden()


def test_the_header_of_the_chat_no_longer_says_where_it_runs(chromium, server, tab):  # noqa: F811
    """His decision of 2026-12-24: the box he writes in already says it."""
    _, expect = chromium
    base, _history = server
    tab.goto(f"{base}/chat?agent=codex")
    expect(tab.locator("[data-composer], [data-form]").first).to_be_visible()
    assert "En este ordenador" not in tab.locator("[data-chat-topbar]").inner_text()
    assert "ag_host_badge" not in strings("es")


def test_the_picture_of_the_list_takes_no_press_until_the_list_is_there(chromium, server, tab):  # noqa: F811
    """The next page shows the same rows while it asks for its own. Their buttons do nothing yet, and say so: a press on one
    was lost, and "Delete" waited for a menu that never came."""
    _, expect = chromium
    base, history = server
    _threads(history, 2)
    tab.goto(f"{base}/tasks")
    expect(tab.locator(".thread-item")).to_have_count(2)
    waiting, let = [], []
    tab.route("**/api/chat-threads?*", lambda route: route.continue_() if let else waiting.append(route))
    tab.goto(f"{base}/settings")
    expect(tab.locator(".thread-item")).to_have_count(2)
    press = tab.locator(".thread-item .thread-act").first
    expect(press).to_be_disabled()
    expect(tab.locator(".thread-item a").first).to_have_attribute("href", re.compile(r"/chat\?"))       # the links do work
    let.append(True)
    for route in waiting:
        route.continue_()
    expect(press).to_be_enabled()
    tab.locator(".thread-item").first.hover()
    press.click()
    expect(tab.locator("#row-menu")).to_be_visible()
