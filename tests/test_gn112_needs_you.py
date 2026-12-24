"""GN-112: the "Needs you" badge on Tasks, its seen state and "Mark all seen".

The badge counts exactly what the rows call "Your turn" (task_card.needs_owner).
The server draws the full count; static/needs-you.js leaves out what this browser
has seen. The route tests check the server half; the opt-in browser test
(BATON_VISUAL_SMOKE=1) checks the seen state at 360 px, light/dark, EN/ES.
"""
import html
import os
import re
import time

import pytest

from baton import task_card
from test_task_rows import EN, ES, _row, _task, app  # noqa: F401  (app is a fixture)

PR = "https://github.com/u/demo/pull/7"
GATE = "Waiting at an owner checkpoint: approve the plan."


def _fill(store):
    now = time.time()
    store.save_many([
        _task("openpr", status="done", started_at=now - 900, finished_at=now - 660, pr_url=PR),
        _task("merged", status="done", finished_at=now - 600, merged=True, pr_url="https://github.com/u/demo/pull/8"),
        _task("nopr", status="done", finished_at=now - 500),
        _task("failpr", status="failed", finished_at=now - 400, pr_url="https://github.com/u/demo/pull/9"),
    ])


def _badges(page):
    """The two Tasks badges (sidebar, tab bar) as (classes, hidden, count)."""
    found = re.findall(r'<span class="([^"]*needs-badge)" data-needs-badge="tasks" title="[^"]*"( hidden)?>(\d+)</span>', page)
    return [(cls, bool(hidden), int(n)) for cls, hidden, n in found]


# ------------------------------------------------------------------ keys

def test_keys_follow_your_turn():
    pr = _task("a", status="done", pr_url=PR)
    gate = _task("b", status="queued", message=GATE)
    assert task_card.needs_owner_key(pr) == "a:pr"
    assert task_card.needs_owner_key(gate) == "b:checkpoint"
    others = [_task("c", status="done", pr_url=PR, merged=True), _task("d", status="done"),
              _task("e", status="queued"), _task("f", status="failed", pr_url=PR), _task("g", status="running")]
    assert task_card.needs_owner_keys([pr, *others, gate]) == ["a:pr", "b:checkpoint"]
    for x in [pr, gate, *others]:
        assert bool(task_card.needs_owner_key(x)) == task_card.needs_owner(x)
    # The row says "Your turn" and carries the same key.
    assert task_card.card(pr, time.time(), EN)["needs_key"] == "a:pr"
    assert task_card.card(others[0], time.time(), EN)["needs_key"] == ""


def test_store_prefilter_agrees_with_needs_owner(tmp_path):
    from baton.task_store import TaskStore
    store = TaskStore(tmp_path)
    now = time.time()
    tasks = [
        _task("pr", status="done", pr_url=PR, created_at=now - 10),
        _task("gate", status="queued", message=GATE, created_at=now - 5),
        _task("merged", status="done", pr_url=PR, merged=True),
        _task("plain", status="done"),
        _task("queued", status="queued", message="Waiting for GN-1"),
        _task("failpr", status="failed", pr_url=PR),
    ]
    store.save_many(tasks)
    picked = store.maybe_waiting_on_owner()
    assert [x.id for x in picked] == ["gate", "pr"]                        # newest first
    assert task_card.needs_owner_keys(picked) == task_card.needs_owner_keys(store.all())


# ------------------------------------------------------------------ routes

def test_tasks_page_draws_the_badge_rows_and_bar(app):  # noqa: F811
    client, store = app("en")
    _fill(store)
    page = client.get("/tasks").text
    assert _badges(page) == [("nav-badge needs-badge", False, 1), ("tab-badge needs-badge", False, 1)]
    assert 'data-needs-you="openpr:pr"' in page
    assert 'data-needs-fmt="Needs you: %s"' in page
    assert html.unescape(page).count('aria-label="Tasks, Needs you: 1"') == 2      # sidebar and tab bar
    assert page.count('data-needs-label="Tasks"') == 2
    # The bar is for scripts only; it carries the fresh keys for live updates.
    bar = page[page.index('<div class="needs-bar"'):]
    bar = bar[:bar.index("</div>")]
    assert 'data-needs-you-live="openpr:pr"' in bar and " hidden>" in bar and "Mark all seen" in bar
    assert '"%s new for you"' in html.unescape(bar)
    # Only the "Your turn" row carries a key and a (hidden) "New" mark.
    row = _row(page, "Task openpr")
    assert 'data-needs-key="openpr:pr"' in row and '<span class="needs-new" hidden>New</span>' in row
    for other in ("Task merged", "Task nopr", "Task failpr"):
        assert "data-needs-key" not in _row(page, other) and "needs-new" not in _row(page, other)
    assert '/static/needs-you.js?v=' in page


def test_every_page_has_the_badge(app):  # noqa: F811
    client, store = app("en")
    store.save(_task("openpr", status="done", pr_url=PR))
    client.app.state.ctx.runner.set_overheated(True)                         # keeps the checkpoint queued
    store.save(_task("gate", status="queued", message=GATE))
    for path in ("/", "/quotas", "/tasks/openpr"):
        page = client.get(path).text
        assert [n for _, _, n in _badges(page)] == [2, 2], path
        assert re.search(r'data-needs-you="(gate:checkpoint openpr:pr|openpr:pr gate:checkpoint)"', page), path


def test_no_badge_when_nothing_waits(app):  # noqa: F811
    client, store = app("en")
    store.save(_task("merged", status="done", pr_url=PR, merged=True))
    page = client.get("/tasks").text
    assert _badges(page) == [("nav-badge needs-badge", True, 0), ("tab-badge needs-badge", True, 0)]
    assert 'aria-label="Tasks"' in page and 'data-needs-you=""' in page


def test_task_page_marks_its_key_seen(app):  # noqa: F811
    client, store = app("en")
    _fill(store)
    assert 'data-needs-seen="openpr:pr"' in client.get("/tasks/openpr").text
    assert 'data-needs-seen="merged:done"' in client.get("/tasks/merged").text          # HX-127: it is in the inbox until he opens it


def test_spanish_badge(app):  # noqa: F811
    client, store = app("es")
    _fill(store)
    page = html.unescape(client.get("/tasks").text)
    assert 'aria-label="Tareas, Te necesitan: 1"' in page
    assert "Marcar todo como visto" in page and '"%s nuevas para ti"' in page
    assert '<span class="needs-new" hidden>Nueva</span>' in page
    for key in ("needs_you_badge", "needs_you_new", "needs_new", "needs_mark_all"):
        assert EN[key] and ES[key] and EN[key] != ES[key]


# ------------------------------------------------------------------ browser (opt-in)

@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_seen_state_at_360px(tmp_path, monkeypatch, theme, lang):
    import test_chat_browser as visual
    from test_queue import _web
    from test_queue_edits_browser import _serve

    pw = pytest.importorskip("playwright.sync_api")
    web_app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang=lang).app
    runner = web_app.state.ctx.runner
    runner.set_overheated(True)
    now = time.time()
    runner.store.save_many([
        _task("openpr", title="Add the login page", status="done", started_at=now - 900, finished_at=now - 660,
              pr_url=PR),
        _task("second", title="Translate the settings page into Spanish and check every label", status="done",
              finished_at=now - 300, pr_url="https://github.com/u/demo/pull/10"),
        _task("merged", title="Explain the queue", status="done", finished_at=now - 200, merged=True, pr_url=PR),
        _task("gate", title="Approve the release plan", status="queued", message=GATE),
    ])
    t = EN if lang == "en" else ES
    server, _worker, sock = _serve(web_app)
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        context = browser.new_context(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True,
                                      color_scheme=theme)
        try:
            page = context.new_page()
            base = f"http://127.0.0.1:{sock.getsockname()[1]}"
            page.goto(base + "/tasks")
            expect = pw.expect
            tab = page.locator(".tab-bar [data-needs-badge=tasks]")
            expect(tab).to_have_text("3")
            expect(tab).to_be_visible()
            bar = page.locator("[data-needs-bar]")
            expect(bar).to_be_visible()
            expect(bar).to_contain_text(t["needs_you_new"] % 3)
            expect(page.locator(".task-card.is-new")).to_have_count(3)
            expect(page.locator(".needs-new:visible")).to_have_count(3)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            visual.ARTIFACTS.mkdir(exist_ok=True)
            page.screenshot(path=visual.ARTIFACTS / f"needs-you-360-{theme}-{lang}.png")

            # Opening a task counts as seeing it.
            page.goto(base + "/tasks/openpr")
            expect(page.locator(".tab-bar [data-needs-badge=tasks]")).to_have_text("2")
            page.goto(base + "/tasks")
            expect(page.locator(".task-card.is-new")).to_have_count(2)
            assert "is-new" not in (page.locator('[data-needs-key="openpr:pr"]').get_attribute("class") or "")

            # "Mark all seen": the badge and the bar go, the rows still say "Your turn"; it survives a reload.
            page.locator("[data-needs-mark-all]").click()
            expect(page.locator(".tab-bar [data-needs-badge=tasks]")).to_be_hidden()
            expect(bar).to_be_hidden()
            expect(page.locator(".task-card.is-new")).to_have_count(0)
            expect(page.locator(".tab-bar a[data-needs-for=tasks]")).to_have_attribute("aria-label", t["tasks_nav"])
            page.reload()
            expect(page.locator(".tab-bar [data-needs-badge=tasks]")).to_be_hidden()
            expect(page.locator(".st-turn")).to_have_count(3)
            page.screenshot(path=visual.ARTIFACTS / f"needs-you-seen-360-{theme}-{lang}.png")

            # A new task waiting on the owner shows up again.
            runner.store.save(_task("third", title="Fix the footer", status="done", finished_at=time.time(),
                                    pr_url="https://github.com/u/demo/pull/11"))
            page.goto(base + "/")
            expect(page.locator(".tab-bar [data-needs-badge=tasks]")).to_have_text("1")
        finally:
            context.close()
            browser.close()
            server.should_exit = True
