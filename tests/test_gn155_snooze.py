"""GN-155: "Later" (snooze) on what needs the owner, and "Next for you: … →".

Snoozing is per device, like the seen state (GN-112): the server only names each
item's state with a key and draws the buttons; static/needs-you.js keeps what was
put off in localStorage. Because the key names the state ("<id>:checkpoint",
"<id>:pr", "<id>:failed", "owner:<hash>"), a snoozed item comes back by itself
when it changes. The route tests check the server half; the opt-in browser test
(BATON_VISUAL_SMOKE=1) checks the behaviour at 360 px.
"""
import os
import re
import time
from pathlib import Path

import pytest

from baton import task_card
from baton.routes.projects import owner_snooze_key
from test_task_rows import EN, ES, _row, _task, app  # noqa: F401  (app is a fixture)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "baton" / "static" / "needs-you.js").read_text(encoding="utf-8")
PR = "https://github.com/u/demo/pull/7"
GATE = "Waiting at an owner checkpoint: approve the plan."


# ------------------------------------------------------------------ keys

def test_snooze_keys_name_the_state():
    assert task_card.snooze_key(_task("a", status="done", pr_url=PR)) == "a:pr"
    assert task_card.snooze_key(_task("b", status="queued", message=GATE)) == "b:checkpoint"
    assert task_card.snooze_key(_task("c", status="failed")) == "c:failed"
    # Nothing to put off: merged, plain done, running, queued, cancelled.
    for x in (_task("d", status="done", pr_url=PR, merged=True), _task("e", status="done"),
              _task("f", status="running"), _task("g", status="queued"), _task("h", status="cancelled")):
        assert task_card.snooze_key(x) == "", x.id
    # The row's card carries it.
    assert task_card.card(_task("c", status="failed"), time.time(), EN)["snooze_key"] == "c:failed"


def test_a_checkpoint_that_opens_a_pr_gets_a_new_key():
    gate = _task("a", status="queued", message=GATE)
    before = task_card.snooze_key(gate)
    gate.status, gate.pr_url, gate.message = "done", PR, ""
    assert before == "a:checkpoint" and task_card.snooze_key(gate) == "a:pr"


def test_owner_key_changes_with_the_actions():
    one = owner_snooze_key("u/demo:STATUS.md", ["Sign in"])
    assert one.startswith("owner:") and len(one) == len("owner:") + 12
    assert one == owner_snooze_key("u/demo:STATUS.md", ["Sign in"])
    assert one != owner_snooze_key("u/demo:STATUS.md", ["Sign in", "Rotate the key"])
    assert one != owner_snooze_key("u/other:STATUS.md", ["Sign in"])


def test_next_for_you_is_oldest_first_without_the_current_task():
    now = time.time()
    tasks = [
        _task("new", status="done", pr_url=PR, finished_at=now - 60),
        _task("old", status="done", pr_url="https://github.com/u/demo/pull/6", finished_at=now - 3600),
        _task("gate", status="queued", message=GATE, created_at=now - 600),
        _task("merged", status="done", pr_url=PR, merged=True, finished_at=now - 9000),
        _task("failed", status="failed", finished_at=now - 9000),
    ]
    items = task_card.next_for_you(tasks)
    assert [x["key"] for x in items] == ["old:pr", "gate:checkpoint", "new:pr"]
    assert items[0] == {"key": "old:pr", "href": "/tasks/old", "title": "Task old"}
    assert [x["key"] for x in task_card.next_for_you(tasks, exclude_id="old")] == ["gate:checkpoint", "new:pr"]
    assert len(task_card.next_for_you(tasks, limit=1)) == 1


# ------------------------------------------------------------------ routes

def _fill(store):
    now = time.time()
    store.save_many([
        _task("openpr", status="done", finished_at=now - 600, pr_url=PR),
        _task("gate", status="queued", message=GATE, created_at=now - 1200),
        _task("broken", repo="u/other", status="failed", finished_at=now - 300),
        _task("plain", status="done", finished_at=now - 200),
    ])


def test_tasks_rows_have_later_on_your_turn_and_failed(app):  # noqa: F811
    client, store = app("en")
    _fill(store)
    page = client.get("/tasks").text
    for title, key, failed in (("Task openpr", "openpr:pr", False), ("Task broken", "broken:failed", True)):
        row = _row(page, title)
        assert f'data-snooze-key="{key}"' in row
        assert "data-snooze-open" in row and 'aria-controls="snooze-menu"' in row
        assert ("data-snooze-failed" in row) is failed
        # Hidden until the script runs: without storage there is nothing to put off.
        assert re.search(r"<button [^>]*data-snooze-open[^>]* hidden>Later</button>", row)
    assert "data-snooze-key" not in _row(page, "Task plain")
    assert page.count("data-snooze-list=") >= 1


def test_every_page_has_the_later_menu(app):  # noqa: F811
    client, _store = app("en")
    page = client.get("/quotas").text
    menu = page[page.index('id="snooze-menu"'):]
    menu = menu[:menu.index("</div>")]
    assert 'role="menu"' in page and " hidden" in menu
    for how in ("hour", "tonight", "tomorrow", "change", "dismiss"):
        assert f'data-snooze-for="{how}"' in menu, how
    assert 'data-folded="Snoozed (%s)"' in menu and 'data-wake="Bring back"' in menu


def test_attention_items_carry_their_key_and_approvals_do_not(app):  # noqa: F811
    client, store = app("en")
    _fill(store)
    page = client.get("/").text
    box = page[page.index('class="attn-box"'):page.index("</section>", page.index('class="attn-box"'))]
    assert 'data-snooze-list="attention"' in box and "data-snooze-count" in box
    # One item per repo, from its newest finished task: the failure in u/other.
    assert 'data-snooze-key="broken:failed"' in box
    assert re.search(r'<button [^>]*data-snooze-open data-snooze-failed', box)
    template = (ROOT / "baton" / "templates" / "projects.html").read_text(encoding="utf-8")
    # A chat approval has no snooze_key: it is denied by itself after 10 minutes.
    assert '{% if item.snooze_key %}<button type="button" class="snooze-btn"' in template


def test_task_page_points_to_the_oldest_other_waiting_task(app):  # noqa: F811
    client, store = app("en")
    _fill(store)
    page = client.get("/tasks/openpr").text
    nav = page[page.index("data-next-for-you"):page.index("</nav>", page.index("data-next-for-you"))]
    links = re.findall(r'<a class="next-for-you-link" href="([^"]+)" data-next-key="([^"]+)"( hidden)?>', nav)
    # Only "gate" waits besides the page's own task; failures are not waiting items.
    assert links == [("/tasks/gate", "gate:checkpoint", "")]
    assert "Next for you:" in nav and "Task gate" in nav
    both = client.get("/tasks/plain").text
    links = re.findall(r'data-next-key="([^"]+)"( hidden)?', both)
    assert links == [("gate:checkpoint", ""), ("openpr:pr", " hidden")]   # oldest wait first


def test_no_next_line_when_nothing_else_waits(app):  # noqa: F811
    client, store = app("en")
    store.save(_task("only", status="done", pr_url=PR, finished_at=time.time()))
    assert "data-next-for-you" not in client.get("/tasks/only").text


def test_spanish_strings(app):  # noqa: F811
    client, store = app("es")
    _fill(store)
    page = client.get("/tasks/plain").text
    assert "Lo siguiente para ti:" in page and ">Luego</button>" not in page  # no rows on a task page
    assert ">Luego</button>" in client.get("/tasks").text
    for key in ("snooze_later", "snooze_title", "snooze_hour", "snooze_tonight", "snooze_tomorrow",
                "snooze_change", "snooze_dismiss", "snooze_folded", "snooze_wake", "next_for_you"):
        assert EN[key] and ES[key] and EN[key] != ES[key], key


def test_script_keeps_snoozes_per_device_and_wakes_them():
    assert '"baton-needs-snooze"' in SCRIPT
    # A put-off "Your turn" key leaves the badge too.
    assert "seen.indexOf(k) < 0 && !isSnoozed(k, map)" in SCRIPT
    # Timed snoozes end at their time; "until something changes" is forgotten after 60 days.
    assert "now < until" in SCRIPT and "60 * 24 * HOUR" in SCRIPT
    # Another tab, a live swap and the clock all repaint.
    assert "event.key === SNOOZE" in SCRIPT and "setInterval(paint, 60000)" in SCRIPT


# ------------------------------------------------------------------ browser (opt-in)

@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_later_and_next_at_360px(tmp_path, monkeypatch, theme, lang):
    from test_queue import _web
    from test_queue_edits_browser import _serve

    pw = pytest.importorskip("playwright.sync_api")
    web_app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang=lang).app
    runner = web_app.state.ctx.runner
    runner.set_overheated(True)
    now = time.time()
    runner.store.save_many([
        _task("openpr", title="Add the login page", status="done", finished_at=now - 3600, pr_url=PR),
        _task("second", title="Translate the settings page", status="done", finished_at=now - 300,
              pr_url="https://github.com/u/demo/pull/10"),
        _task("broken", title="Fix the footer", status="failed", finished_at=now - 100),
    ])
    t = EN if lang == "en" else ES
    artifacts = ROOT / ".baton-artifacts"
    server, _worker, sock = _serve(web_app)
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        context = browser.new_context(viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True,
                                      color_scheme=theme)
        try:
            page = context.new_page()
            base = f"http://127.0.0.1:{sock.getsockname()[1]}"
            expect = pw.expect
            page.goto(base + "/tasks")
            badge = page.locator(".tab-bar .needs-badge")
            expect(badge).to_have_text("2")
            row = page.locator('[data-snooze-key="openpr:pr"]')
            later = row.locator("[data-snooze-open]")
            expect(later).to_be_visible()

            # "Later" opens the menu; a failed row offers Dismiss instead of "until something changes".
            later.click()
            menu = page.locator("#snooze-menu")
            expect(menu).to_be_visible()
            # A delayed scroll event without any movement must not dismiss the menu.
            page.evaluate("window.dispatchEvent(new Event('scroll'))")
            expect(menu).to_be_visible()
            expect(menu.locator('[data-snooze-for="dismiss"]')).to_be_hidden()
            expect(menu.locator('[data-snooze-for="change"]')).to_be_visible()
            assert page.evaluate("(() => { const r = document.getElementById('snooze-menu')"
                                 ".getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })()")
            artifacts.mkdir(exist_ok=True)
            page.screenshot(path=artifacts / f"gn155-later-menu-{theme}-{lang}.png")
            menu.locator('[data-snooze-for="hour"]').click()
            expect(menu).to_be_hidden()

            # It leaves the list and the badge, and folds under "Snoozed (1)".
            expect(row).to_be_hidden()
            expect(badge).to_have_text("1")
            fold = page.locator("[data-snooze-fold]")
            expect(fold).to_have_text(t["snooze_folded"] % 1)
            fold.click()
            expect(row).to_be_visible()
            expect(later).to_have_text(t["snooze_wake"])
            page.screenshot(path=artifacts / f"gn155-snoozed-open-{theme}-{lang}.png")

            # Dismiss a failure.
            page.locator('[data-snooze-key="broken:failed"] [data-snooze-open]').click()
            expect(menu.locator('[data-snooze-for="change"]')).to_be_hidden()
            menu.locator('[data-snooze-for="dismiss"]').click()
            expect(fold).to_have_text(t["snooze_folded"] % 2)

            # "Next for you" skips what this device put off: from "second", nothing else is left.
            page.goto(base + "/tasks/second")
            expect(page.locator("[data-next-for-you]")).to_be_hidden()
            # Bring it back: the badge counts it again ("second" was seen by opening it, GN-112)
            # and "Next for you" points to it.
            page.goto(base + "/tasks")
            page.locator("[data-snooze-fold]").click()
            page.locator('[data-snooze-key="openpr:pr"] [data-snooze-open]').click()
            expect(badge).to_have_text("1")
            page.goto(base + "/tasks/second")
            nav_link = page.locator(".next-for-you-link:visible")
            expect(nav_link).to_contain_text("Add the login page")
            page.screenshot(path=artifacts / f"gn155-next-for-you-{theme}-{lang}.png")

            # A snooze whose time has passed wakes up; one whose key changed is never applied.
            page.evaluate("""localStorage.setItem('baton-needs-snooze', JSON.stringify({
                'openpr:pr': {until: Date.now() - 1000, at: Date.now() - 4000000, how: 'hour'},
                'second:checkpoint': {until: 0, at: Date.now(), how: 'change'},
                'broken:failed': {until: 0, at: Date.now(), how: 'dismiss'}}))""")
            page.goto(base + "/tasks")
            expect(badge).to_have_text("1")
            expect(page.locator('[data-snooze-key="openpr:pr"]')).to_be_visible()
            expect(page.locator(".is-snoozed")).to_have_count(1)   # only the dismissed failure
        finally:
            context.close()
            browser.close()
            server.should_exit = True
