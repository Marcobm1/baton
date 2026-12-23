"""GN-151: a slow link says so.

Tap feedback (static/pending.js), a grace period before the dot changes, the
"Why can't I reach Huo?" sheet and a refresh that slows down (static/live.js).
The first tests read the markup and the scripts; the browser tests (opt-in,
BATON_VISUAL_SMOKE=1) check the behaviour on a phone-sized page.
"""
import os
import re
from pathlib import Path

import pytest

from test_queue import _task, _web

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "baton" / "static"
LIVE_JS = (STATIC / "live.js").read_text(encoding="utf-8")
PENDING_JS = (STATIC / "pending.js").read_text(encoding="utf-8")
STYLE = (STATIC / "style.css").read_text(encoding="utf-8")


@pytest.mark.parametrize("lang, title, waiting", [
    ("en", "Why can't I reach Huo?", "Still waiting for Huo…"),
    ("es", "¿Por qué no llego a Huo?", "Huo aún no responde…"),
])
def test_every_page_has_the_sheet_the_dot_button_and_the_tap_script(tmp_path, monkeypatch, lang, title, waiting):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang=lang)
    for path in ("/", "/tasks", "/quotas", "/chat", "/machines"):
        html = c.get(path).text
        assert html.count('<dialog id="conn-sheet"') == 1, path
        assert html.count("data-conn-open") == 2, path          # sidebar and phone top bar
        assert 'aria-controls="conn-sheet"' in html
        assert '<script src="/static/pending.js' in html
        assert title.replace("'", "&#39;") in html, path
        assert waiting in html, path
        for name in ("device", "health", "contact", "refresh"):
            assert f'data-why="{name}"' in html, (path, name)
        for action in ("data-why-retry", "data-why-copy", "data-why-close"):
            assert action in html, (path, action)


def test_the_sheet_is_honest_about_what_it_cannot_tell():
    from baton.i18n import strings

    for lang in ("en", "es"):
        t = strings(lang)
        assert "Tailscale" in t["conn_why_honest"]
        assert "PC" in t["conn_why_try_pc"]
        for key in ("conn_why_ok", "conn_why_timeout", "conn_why_http", "conn_why_every", "conn_why_slowed"):
            assert "%s" in t[key], (lang, key)


def test_the_dot_waits_out_a_grace_before_it_changes():
    assert "GRACE_MS = 15000" in LIVE_JS and "ERROR_AFTER = 45000" in LIVE_JS
    assert 'if (inGrace()) return "connected"' in LIVE_JS
    # The device saying it is offline is not a blip: it shows at once.
    state = LIVE_JS[LIVE_JS.index("function connState()"):]
    assert state.index('if (offline) return "error"') < state.index("inGrace()")
    # The "Could not update" line waits for the same grace.
    assert "var shown = failed && (offline || !inGrace())" in LIVE_JS


def test_the_refresh_slows_down_up_to_a_minute_with_jitter():
    assert "MAX_EVERY = 60000" in LIVE_JS and "SLOW_ANSWER = 4000" in LIVE_JS
    assert "Math.random()" in LIVE_JS
    assert "next = pace()" in LIVE_JS
    assert "backoff(Math.min(every(), FAILED_RETRY), failStreak)" in LIVE_JS
    assert "backoff(PROBE_RETRY_MS, failures)" in LIVE_JS
    # A timeout counts as slow; the wait for an answer grows with the pace.
    assert 'err.name === "AbortError") slowLevel' in LIVE_JS
    assert "timeoutMs()" in LIVE_JS


def test_tap_feedback_never_sends_a_post_twice():
    assert "SLOW_MS = 8000" in PENDING_JS
    assert "event.defaultPrevented" in PENDING_JS           # forms a page script took over
    assert "window.stop()" in PENDING_JS                    # Retry on a post stops waiting
    post = PENDING_JS[PENDING_JS.index('method === "post"'):PENDING_JS.index(": function () {\n            reset();")]
    assert "requestSubmit" not in post and ".submit()" not in post
    assert 'addEventListener("submit", function (event) {\n    if (posting && event.target === posting) event.preventDefault();' in PENDING_JS
    assert "data-no-pending" in PENDING_JS and 'hasAttribute("download")' in PENDING_JS


def test_progress_bar_and_sheet_styles():
    assert re.search(r"\.nav-progress \{[^}]*height: 2px", STYLE)
    assert "@keyframes nav-progress" in STYLE
    assert re.search(r"prefers-reduced-motion: reduce\) \{ \.nav-progress\.is-on", STYLE)
    assert ".conn-sheet::backdrop" in STYLE
    assert re.search(r"\.conn-open \{[^}]*background: transparent", STYLE)


def test_healthz_stays_public_and_tiny(tmp_path, monkeypatch):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    r = c.get("/healthz")
    assert r.status_code == 200 and r.json() == {"ok": True}


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
def test_phone_sheet_says_what_it_sees_and_the_dot_waits_for_the_grace(tmp_path, monkeypatch):
    import test_chat_browser as visual
    from test_live_updates_browser import _serve_on, _stop_server

    pw = pytest.importorskip("playwright.sync_api")
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    runner = app.state.ctx.runner
    runner.set_overheated(True)
    runner.store.save_many([_task("a", created=0)])
    server, worker, sock = _serve_on(app)
    port = sock.getsockname()[1]
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        except pw.Error as error:
            pytest.skip(f"Chromium not available: {error}")
        context = browser.new_context(viewport={"width": 360, "height": 800}, has_touch=True, is_mobile=True)
        try:
            page = context.new_page()
            page.clock.install()
            page.goto(f"http://127.0.0.1:{port}/tasks")
            conn = page.locator('[data-conn-status="mobile"]')
            sheet = page.locator("#conn-sheet")
            pw.expect(conn).to_have_attribute("data-state", "connected")

            # Connected: the sheet opens from the dot and finds Huo.
            conn.locator("[data-conn-open]").click()
            pw.expect(sheet).to_be_visible()
            pw.expect(sheet.locator('[data-why="device"]')).to_have_text("Yes")
            pw.expect(sheet.locator('[data-why="health"]')).to_contain_text(re.compile(r"Yes, in \d+ ms"))
            pw.expect(sheet.locator('[data-why="refresh"]')).to_have_text("every 10 s")
            sheet.locator("[data-why-close]").click()
            pw.expect(sheet).to_be_hidden()

            # Huo stops: still green through the grace, amber after it.
            _stop_server(server, worker, sock)
            server = worker = sock = None
            page.clock.run_for(11_000)
            pw.expect(conn).to_have_attribute("data-state", "connected")
            pw.expect(page.locator("[data-live-status]")).not_to_contain_text("Could not update")
            page.clock.run_for(15_000)
            pw.expect(conn).to_have_attribute("data-state", "reconnecting")
            pw.expect(page.locator("[data-live-status]")).to_contain_text("Could not update")

            conn.locator("[data-conn-open]").click()
            pw.expect(sheet.locator('[data-why="health"]')).to_contain_text("No")
            pw.expect(sheet).to_contain_text("Tailscale")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            visual.ARTIFACTS.mkdir(exist_ok=True)
            page.screenshot(path=visual.ARTIFACTS / "gn151-why-sheet-360.png")
        finally:
            context.close()
            browser.close()
            _stop_server(server, worker, sock)


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
def test_a_post_disables_its_button_and_says_still_waiting(tmp_path, monkeypatch):
    from test_live_updates_browser import _serve_on, _stop_server

    pw = pytest.importorskip("playwright.sync_api")
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    server, worker, sock = _serve_on(app)
    port = sock.getsockname()[1]
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        except pw.Error as error:
            pytest.skip(f"Chromium not available: {error}")
        context = browser.new_context(viewport={"width": 360, "height": 800}, has_touch=True, is_mobile=True)
        try:
            page = context.new_page()
            page.clock.install()
            page.goto(f"http://127.0.0.1:{port}/quotas")
            # A submit event without a real post (Playwright cannot look inside a page whose
            # navigation is pending): pending.js sees what a real submit shows it.
            page.evaluate("""() => {
                const f = document.createElement('form');
                f.method = 'post'; f.action = '/slow-post';
                f.innerHTML = '<button id="go" type="submit" name="x" value="1">Go</button>';
                document.querySelector('main').prepend(f);
                const go = document.getElementById('go');
                window.__submit = () => f.dispatchEvent(new SubmitEvent('submit', {bubbles: true, cancelable: true, submitter: go}));
            }""")
            assert page.evaluate("__submit()") is True                  # the first one goes
            page.clock.run_for(100)
            pw.expect(page.locator("#go")).to_be_disabled()
            pw.expect(page.locator("[data-nav-progress]")).to_have_class(re.compile("is-on"))
            assert page.evaluate("__submit()") is False                 # a second tap is held back
            page.clock.run_for(8_000)
            toast = page.locator("[data-notify]")
            pw.expect(toast).to_contain_text("Still waiting for Huo")
            toast.locator(".notify-action").click()                     # Retry on a post: stop waiting
            pw.expect(page.locator("#go")).to_be_enabled()
            pw.expect(page.locator("[data-notify]")).to_contain_text("Stopped waiting")
            pw.expect(page.locator("[data-nav-progress]")).not_to_have_class(re.compile("is-on"))
            assert page.evaluate("location.pathname") == "/quotas"       # nothing was sent again
        finally:
            context.close()
            browser.close()
            _stop_server(server, worker, sock)
