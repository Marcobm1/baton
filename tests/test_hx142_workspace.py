"""HX-142: the shared conversation list, from the first paint to the next minute."""

import json
from contextlib import closing
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from baton import db, projects, web
from baton.config import Settings
from baton.routes import chat
from baton.task_store import Task
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only, server  # noqa: F401
from test_hx10_pin_archive import _make
from test_hx20_workbench import _git
from test_hx139_projects import _projects


def test_chat_starts_with_the_same_list_as_a_refresh(tmp_path, monkeypatch):
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, chat_scratch=str(tmp_path / "scratch")))
    history = app.state.ctx.chat_history
    away, over, kept = _make(history, "Later", "Finished", "Map")
    history.set_place(away, snoozed_until=32503680000)
    history.set_place(over, done=True)
    calls = []
    count = history.count_threads

    def counted(folders=()):
        calls.append(folders)
        return count(folders)

    monkeypatch.setattr(history, "count_threads", counted)
    client = TestClient(app)
    html = client.get("/chat?agent=codex").text
    first = json.loads(html.split('id="chat-bootstrap" type="application/json">')[1].split("</script>")[0])
    assert [t["id"] for t in first["threads"]] == [kept]
    assert [t["id"] for t in first["snoozed"]] == [away]
    assert first["done_n"] == first["total"] == 1
    assert calls == [()]
    calls.clear()
    refreshed = client.get("/api/chat-threads").json()
    assert all(first[key] == value for key, value in refreshed.items())
    assert calls == [()]
    calls.clear()
    assert client.get("/api/chat-threads?in=other").json()["done_n"] == 0
    assert calls == [("other",)]


def test_one_live_lookup_per_row_even_with_all_three_sections(tmp_path, monkeypatch):
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    ctx = app.state.ctx
    kept, away, over, active = _make(ctx.chat_history, "Map", "Later", "Finished", "Resumed")
    ctx.chat_history.set_place(away, snoozed_until=32503680000)
    for tid in (over, active):
        ctx.chat_history.set_place(tid, done=True)
    live = SimpleNamespace(pending={}, busy=True)
    lookup = Mock(side_effect=lambda tid: live if tid == active else None)
    ongoing = Mock(wraps=chat._going_on)
    monkeypatch.setattr(ctx.agent_chats, "for_thread", lookup)
    monkeypatch.setattr(chat, "_going_on", ongoing)
    result = chat._whole_list(ctx, done=10)
    assert [row["id"] for row in result["threads"]] == [active, kept]
    assert [row["id"] for row in result["done"]] == [over]
    assert [row["id"] for row in result["snoozed"]] == [away]
    assert result["total"] == 2 and result["done_n"] == 1
    ongoing.assert_called_once_with(ctx)
    assert lookup.call_count == 4


@pytest.fixture
def page(chromium):  # noqa: F811
    tab = chromium[0].new_page(viewport={"width": 1440, "height": 900}, timezone_id="UTC", service_workers="block")
    faults = []
    tab.on("pageerror", lambda error: faults.append(str(error)))
    yield tab
    if not tab.is_closed():
        tab.close()
    assert not faults


@browser_only
def test_a_full_page_does_not_need_a_second_list_or_another_copy_of_the_chat(server, page, chromium):  # noqa: F811
    base, history = server
    _, expect = chromium
    away, *ids = _make(history, "Later", *(f"Trail {i}" for i in range(63)))
    history.set_place(away, snoozed_until=32503680000)
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "/api/chat-threads?" in r.url else None)
    page.add_init_script("""
        const parse = JSON.parse;
        window.reads = {"chat-bootstrap": 0, "chat-strings": 0};
        JSON.parse = function (text, ...args) {
            if (typeof text === "string" && text.length > 2000)
                for (const id of Object.keys(reads))
                    if (text === document.getElementById(id)?.textContent) reads[id]++;
            return parse(text, ...args);
        };
    """)
    page.goto(base + "/chat?agent=codex")
    expect(page.locator(".thread-item")).to_have_count(60)
    expect(page.locator(".thread-more")).to_contain_text("3")
    assert not requests
    assert page.evaluate("reads") == {"chat-bootstrap": 1, "chat-strings": 1}
    page.locator('.thread-group[data-group="away"] button').click()
    expect(page.locator('[data-zone="away"]')).to_contain_text("Later")
    page.locator(".thread-more").click()
    expect(page.locator(".thread-item")).to_have_count(len(ids) + 1)


@browser_only
def test_only_the_time_changes_until_midnight(server, page, chromium):  # noqa: F811
    base, history = server
    _, expect = chromium
    now = datetime(2026, 12, 14, 23, 58, tzinfo=timezone.utc)
    recent, away = _make(history, "Map", "Later")
    history.set_place(away, snoozed_until=32503680000)
    with db.connect(history.data_dir) as conn:
        conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (now.timestamp() - 70, recent))
    page.clock.set_fixed_time(now)
    page.goto(base + "/chat?agent=codex")
    toggle = page.locator('.thread-group[data-group="away"] button')
    toggle.click()
    toggle.focus()
    later = page.locator('[data-zone="away"] time')
    label = later.inner_text()
    time = page.locator(f'[data-thread-id="{recent}"] time')
    expect(time).to_have_text("1 min")
    time.evaluate("el => window.original = el")
    page.clock.set_fixed_time(now.replace(minute=59))
    page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
    expect(time).to_have_text("2 min")
    assert time.evaluate("el => el === window.original")
    expect(toggle).to_be_focused()
    expect(later).to_have_text(label)
    page.clock.set_fixed_time(now.replace(day=15, hour=0, minute=0))
    page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
    expect(page.locator('[data-group="yesterday"]')).to_be_visible()
    expect(time).to_have_text("3 min")


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_no_snapshot_for_an_invisible_list(server, page, width):  # noqa: F811
    base, history = server
    _make(history, "One")
    page.set_viewport_size({"width": width, "height": 820})
    page.goto(base + "/chat?agent=codex")
    if width == 1440:
        page.keyboard.press("Control+b")
        assert page.locator("#chat-sidebar").is_hidden()
    page.goto(base + "/tasks")
    assert page.evaluate("sessionStorage.getItem('huo-list-was')") is None


@browser_only
@pytest.mark.parametrize(("width", "path"), [(390, "/chat?agent=codex"), (1440, "/tasks")])
def test_search_with_the_keyboard_waits_for_matches(server, page, chromium, width, path):  # noqa: F811
    base, history = server
    _, expect = chromium
    _make(history, "Map North", "Map South", "Other")
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(base + path)
    if width == 390:
        page.locator(".chat-topbar [data-sidebar-toggle]").click()
    field, rows = page.locator("[data-thread-search]"), page.locator(".thread-link")
    expect(rows).to_have_count(3)
    field.focus()
    # A key before the search even leaves the browser must not land on "Other".
    field.evaluate("""el => {
        el.value = 'Map';
        el.dispatchEvent(new Event('input'));
        el.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', cancelable: true}));
    }""")
    expect(rows).to_have_count(2)
    expect(rows.first).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(rows.last).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(rows.first).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(field).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(rows.first).to_be_focused()
    page.keyboard.press("Escape")
    expect(field).to_be_focused()
    expect(field).to_have_value("Map")
    page.keyboard.press("Escape")
    expect(field).to_have_value("")
    expect(rows).to_have_count(3)
    expect(field).to_be_focused()
    if width == 390:
        page.keyboard.press("Escape")
        expect(field).to_be_hidden()
    else:
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        expect(page.locator("[data-chat-title]")).to_have_text("Other")


@browser_only
def test_details_follow_the_chat_and_offer_only_available_actions(server, page, chromium):  # noqa: F811
    base, history = server
    _, expect = chromium
    first, second = _make(history, "North", "South")
    page.add_init_script("""
        const get = window.fetch;
        window.fetch = function(url, ...args) {
            if (typeof url === "string" && url.endsWith("/" + FIRST + "/work")) {
                return new Promise(resolve => {
                    window.releaseWork = () => resolve(Response.json({work: [{kind: "task", title: "Old task"}]}));
                });
            }
            return get.call(window, url, ...args);
        };
    """.replace("FIRST", json.dumps(first)))
    page.goto(f"{base}/chat?agent=codex&thread={first}")
    card = page.locator("[data-thread-card]")
    page.locator("[data-card-toggle]").click()
    action = card.locator('a[href^="/tasks/new"]')
    page.wait_for_function("typeof window.releaseWork === 'function'")
    expect(action).to_have_count(0)  # Until /work says who manages this chat.
    assert not page.locator("[data-terminal-toggle]").count()
    expect(card).not_to_contain_text("terminal")
    expect(card.locator(".tc-folder")).not_to_contain_text(str(history.data_dir.parent))
    page.locator(f'[data-thread-id="{second}"] .thread-link').click()
    expect(action).to_have_attribute("href", f"/tasks/new?from_thread={second}")
    page.evaluate("() => { releaseWork(); return new Promise(requestAnimationFrame); }")
    expect(card).not_to_contain_text("Old task")
    expect(action).to_have_attribute("href", f"/tasks/new?from_thread={second}")
    page.locator("[data-sidebar-new]").click()
    expect(page.locator("[data-chat-title]")).to_have_text("Nueva conversación")
    expect(action).to_have_count(0)


@browser_only
@pytest.mark.parametrize("width", [320, 390, 1440])
def test_project_search_is_local_and_survives_new_rows(tmp_path, monkeypatch, page, chromium, width):  # noqa: F811
    _, expect = chromium
    app = _projects(tmp_path, monkeypatch)
    page.set_viewport_size({"width": width, "height": 844})
    # Close the page's event stream before the local server waits for its connections to drain.
    with chat_site(app) as base, closing(page):
        page.goto(base + "/")
        query = page.locator("[data-project-find]")
        visible = page.locator(".project-card:visible .c-name")
        query.fill("X/sítE renew")
        expect(visible).to_have_text(["Site"])
        expect(page.locator("[data-project-count]")).to_have_text("1 / 3")
        page.evaluate("""() => {
            const region = document.querySelector('#projects-live');
            for (const card of region.querySelectorAll('.project-card')) card.hidden = false;
            document.dispatchEvent(new CustomEvent('baton:live', {detail: {region}}));
        }""")
        expect(visible).to_have_text(["Site"])
        query.press("Escape")
        expect(visible).to_have_count(3)
        query.fill("Nothing matches")
        expect(page.locator("[data-project-none]")).to_be_visible()
        expect(page.locator(".project-list")).to_be_hidden()
        page.locator("[data-project-clear]").click()
        expect(query).to_be_focused()
        expect(visible).to_have_count(3)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        query.fill("X/notes")
        query.press("Enter")
        page.wait_for_url(base + "/p/x/notes")


@browser_only
def test_priorities_and_search_fit_beside_the_widest_list(tmp_path, monkeypatch, page, chromium):  # noqa: F811
    _, expect = chromium
    app = _projects(tmp_path, monkeypatch)
    app.state.ctx.store.save_many([Task("map", "x/app", "Map details", "x", "codex", "local", 100, status="done", finished_at=120)])
    page.set_viewport_size({"width": 960, "height": 844})
    with chat_site(app) as base, closing(page):
        page.goto(base + "/")
        priority = page.locator(".prio-medium .project-priority")
        expect(priority).to_have_text("Medium")
        page.evaluate("document.fonts.ready")
        for width, size in [(232, ""), (460, ""), (460, "xl")]:
            page.evaluate("""([width, size]) => {
                document.documentElement.style.setProperty("--side-width", width + "px");
                document.documentElement.dataset.typeUi = size;
            }""", [width, size])
            assert priority.evaluate("""el => {
                const text = document.createRange();
                text.selectNodeContents(el);
                return text.getClientRects().length === 1 && el.scrollWidth <= el.clientWidth;
            }"""), (width, size)
            assert page.locator(".prio-medium .bar").evaluate("el => el.clientWidth >= 16")
        expect(page.locator(".project-filter")).to_be_visible()
        expect(page.locator("[data-project-find]")).to_be_visible()
        page.evaluate("""() => {
            localStorage.setItem("huo-side-width", "460");
            localStorage.setItem("baton-type", JSON.stringify({ui:"xl"}));
        }""")
        page.goto(base + "/tasks")
        page.evaluate("document.fonts.ready")
        expect(page.locator(".page-head-actions .live-status")).to_be_visible()
        assert page.locator(".page-head-actions .btn").evaluate_all(
            "buttons => buttons.length === 2 && buttons[0].offsetTop === buttons[1].offsetTop")
        field = page.locator(".task-search-input")
        for width in (960, 320):
            page.set_viewport_size({"width": width, "height": 844})
            assert field.evaluate("""el => {
                const font = getComputedStyle(el, "::placeholder"), box = getComputedStyle(el);
                const pen = document.createElement("canvas").getContext("2d");
                pen.font = [font.fontWeight, font.fontSize, font.fontFamily].join(" ");
                return pen.measureText(el.placeholder).width <= el.clientWidth - parseFloat(box.paddingLeft) - parseFloat(box.paddingRight);
            }"""), width
            expect(page.locator(".task-search-go")).to_have_accessible_name("Search")
        expect(field).to_have_accessible_name("Search tasks")
        expect(field).to_have_accessible_description("Title, repo, branch or summary")


@browser_only
def test_project_marks_survive_live_refresh_and_keep_the_same_picture(tmp_path, monkeypatch, page, chromium):  # noqa: F811
    _, expect = chromium
    app = _projects(tmp_path, monkeypatch)
    projects.change(app.state.ctx.settings.data_dir, "X/App", icon={"kind": "letters", "text": "AP", "hue": 4})
    with chat_site(app) as base, closing(page):
        page.goto(base + "/")
        mark = page.locator('[data-repository="x/app"] .project-avatar .thread-mono')
        expect(mark).to_have_attribute("data-hue", "4")
        expect(mark).to_have_text("AP")
        mark.evaluate("el => window.original = el")
        with page.expect_response("**/api/chat-threads?*"):
            page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
        assert mark.evaluate("el => el === window.original")
        page.evaluate("""() => {
            const region = document.querySelector('#projects-live');
            for (const badge of region.querySelectorAll('.project-avatar')) badge.replaceWith(badge.cloneNode(false));
            document.dispatchEvent(new CustomEvent('baton:live', {detail: {region}}));
        }""")
        expect(mark).to_have_attribute("data-hue", "4")
        expect(page.locator('[data-repository="x/site"] .project-avatar')).to_have_text("SI")


@browser_only
@pytest.mark.parametrize("slow_chat", [False, True], ids=["normal", "deferred-chat"])
def test_details_and_panel_share_one_count(server, page, chromium, slow_chat):  # noqa: F811
    base, history = server
    _, expect = chromium
    _git(history.data_dir.parent, "init", "-q", "-b", "main", "scratch")
    thread, = _make(history, "Map")
    requests = []

    def changes(route):
        requests.append(route.request.url)
        route.fulfill(json={"scope": "working", "ins": 6, "del": 2})

    page.route("**/api/workbench/changes?*", changes)
    url = f"{base}/chat?agent=codex&thread={thread}"
    if slow_chat:
        # Let any startup timers fire before the next deferred script restores the saved folder.
        held = []
        page.clock.install()
        chat_script = "**/static/agents-chat.js?*"
        page.route(chat_script, lambda route: held.append(route))
        with page.expect_request(chat_script):
            page.goto(url, wait_until="commit")
        page.wait_for_function("() => !!window.HuoPanel")
        page.clock.fast_forward(1000)
        (script,) = held
        script.continue_()
        page.wait_for_load_state()
    else:
        page.goto(url)
    count = page.locator("[data-thread-card] .wb-stats")
    expect(page.locator("[data-panel-count]")).to_have_text("+6−2")
    expect(page.locator("[data-panel-count]")).to_be_visible()
    page.locator("[data-card-toggle]").click()
    expect(count).to_have_text("+6−2")
    page.locator("[data-card-toggle]").click()
    page.evaluate("""document.dispatchEvent(new CustomEvent("huo:changes", {detail: {scope: "working", ins: 10}}))""")
    page.locator("[data-card-toggle]").click()
    expect(count).to_have_text("+10")
    assert len(requests) == 1

    # Later work in this folder must still update both views with a single fresh read.
    page.evaluate("document.dispatchEvent(new CustomEvent('huo:folder'))")
    expect(count).to_have_text("+6−2")
    expect(page.locator("[data-panel-count]")).to_have_text("+6−2")
    assert len(requests) == 2


@browser_only
def test_area_keys_skip_closed_groups_and_the_phone_drawer(server, page, chromium):  # noqa: F811
    base, history = server
    _, expect = chromium
    thread, = _make(history, "Map")
    page.goto(f"{base}/chat?agent=codex&thread={thread}")
    new = page.locator("[data-sidebar-new]")
    assert new.get_attribute("title").count("Ctrl+Shift+O") == 1
    page.locator("[data-history-view]").select_option("project")
    group = page.locator(".thread-folder").first
    group.locator("summary").click()
    expect(group.locator(".thread-link")).to_be_hidden()
    page.locator(".rail-list").focus()
    page.keyboard.press("F6")
    expect(page.locator(".lk-brand")).to_be_focused()
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".chat-sidebar")).to_have_js_property("inert", True)
    page.locator("[data-text]").focus()
    page.keyboard.press("F6")
    expect(page.locator("[data-log]")).to_be_focused()
