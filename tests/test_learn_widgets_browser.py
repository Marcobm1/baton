"""LE-05 in a real browser: the example widget in its sandboxed frame (docs/learning.md#security).

At 380 px and 1280 px: the frame loads with ?theme= matching the page, takes the
height the widget reports and never widens the page. Then what the sandbox and
the CSP must stop: the widget cannot read the page's cookies or document, nor
fetch Huo's API; and the page ignores every message but the one shape, from its
own frame, with the height clamped.

Uses a copy of docs/learning-example. Runs in CI's browser job (GN-212); skipped
where Playwright's Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_widgets import MAX_HEIGHT, MIN_HEIGHT
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import EXAMPLE, PART1

BASE = "http://testserver"
FRAME = "iframe[data-learn-widget]"
PROBE = "/api/le05-probe"
CONTENT = "contentHeight()"     # the example widget's own measure of what it shows


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root)))
    serve = serve_from(TestClient(app), forward=("content-security-policy", "x-content-type-options"))
    seen: list[str] = []

    def handler(route):
        seen.append(route.request.url)
        serve(route)

    return handler, seen


def _open(browser, served, width: int, theme: str = "", scheme: str = "dark"):
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                                  color_scheme=scheme, reduced_motion="reduce")
    handler, _ = served
    context.route("http://testserver/**", handler)
    if theme:
        context.add_init_script(f"try {{ localStorage.setItem('baton-theme', '{theme}'); }} catch (e) {{}}")
    page = context.new_page()
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    assert page.goto(BASE + PART1).ok
    page.locator(FRAME).scroll_into_view_if_needed()
    page.wait_for_function("""(sel) => {
        const f = document.querySelector(sel);
        return f && f.style.height !== '' && f.contentWindow;
    }""", arg=FRAME)
    frame = next(f for f in page.frames if "/widget/" in f.url)
    frame.wait_for_load_state()
    return context, page, frame, errors


@pytest.mark.parametrize("width", [380, 1280])
def test_the_widget_loads_in_its_frame_and_fits(chromium, served, width):  # noqa: F811
    browser, expect = chromium
    context, page, frame, errors = _open(browser, served, width)
    try:
        assert frame.url.endswith("/widget/widgets/list-boxes.html?theme=dark"), frame.url
        assert frame.evaluate("document.documentElement.dataset.theme") == "dark"
        # The height the widget reported, clamped, replaced the block's 240.
        height = page.evaluate("(s) => parseFloat(document.querySelector(s).style.height)", FRAME)
        reported = frame.evaluate(CONTENT)
        assert height == max(MIN_HEIGHT, min(MAX_HEIGHT, reported)), (height, reported)
        assert height < 240                  # smaller than the block's starting height: it can shrink
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert frame.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        frame_box = page.locator(FRAME).bounding_box()
        prose_box = page.locator(".learn-part").bounding_box()
        assert frame_box["x"] >= prose_box["x"] - 1 and frame_box["x"] + frame_box["width"] <= prose_box["x"] + prose_box["width"] + 1
        # The widget works inside the frame.
        frame.get_by_role("button", name="slot 1").click()
        expect(frame.locator("#out")).to_contain_text("slot 1 holds a reference to the int object 20")
        # A longer answer wraps; the frame grows with it, so nothing is cut off at the bottom.
        page.wait_for_function("""([sel, h]) => parseFloat(document.querySelector(sel).style.height) === h""",
                               arg=[FRAME, frame.evaluate(CONTENT)])
        assert frame.evaluate("document.documentElement.scrollHeight <= innerHeight")
        expect(page.locator(".learn-widget-title")).to_have_text("A list is a row of references")
        page.locator(".learn-widget").screenshot(path=ARTIFACTS / f"learn-widget-{width}.png")
        assert errors == [], errors
    finally:
        context.close()


def test_the_frame_follows_the_page_theme(chromium, served):  # noqa: F811
    browser, _ = chromium
    # The page is forced light while the system is dark: the widget must be light.
    context, page, frame, _ = _open(browser, served, 380, theme="light", scheme="dark")
    try:
        assert frame.url.endswith("?theme=light"), frame.url
        assert frame.evaluate("document.documentElement.dataset.theme") == "light"
        # The theme button: light -> dark loads the widget again in the new theme.
        page.evaluate("document.documentElement.dataset.theme = 'dark'")
        page.wait_for_function("(s) => document.querySelector(s).src.endsWith('?theme=dark')", arg=FRAME)
    finally:
        context.close()


def test_the_widget_cannot_reach_the_page_its_cookies_or_the_api(chromium, served):  # noqa: F811
    browser, _ = chromium
    _, seen = served
    context, page, frame, _ = _open(browser, served, 1280)
    try:
        context.add_cookies([{"name": "le05", "value": "parent-secret", "url": BASE}])
        assert "parent-secret" in page.evaluate("document.cookie")
        result = frame.evaluate("""async (probe) => {
            const tryIt = (fn) => { try { return 'read:' + String(fn()); } catch (e) { return 'blocked:' + e.name; } };
            const out = {
                origin: self.origin,
                cookie: tryIt(() => document.cookie),
                parentDoc: tryIt(() => parent.document.cookie),
                parentLocation: tryIt(() => parent.location.href),
                storage: tryIt(() => localStorage.length),
            };
            for (const [name, url] of [['api', probe], ['absolute', 'http://testserver' + probe],
                                       ['web', 'https://example.com/']]) {
                try { await fetch(url, {credentials: 'include'}); out[name] = 'fetched'; }
                catch (e) { out[name] = 'blocked:' + e.name; }
            }
            out.img = await new Promise((resolve) => {
                const img = new Image();
                img.onload = () => resolve('loaded'); img.onerror = () => resolve('blocked');
                img.src = probe + '-img';
            });
            return out;
        }""", PROBE)
        assert result["origin"] == "null", result                  # opaque: no allow-same-origin
        for key in ("cookie", "parentDoc", "parentLocation", "storage"):
            assert result[key].startswith("blocked:"), (key, result)
        for key in ("api", "absolute", "web"):
            assert result[key] == "blocked:TypeError", (key, result)
        assert result["img"] == "blocked", result
        # The CSP stopped them before they left the browser: Huo never saw them.
        assert not [url for url in seen if "le05-probe" in url or "example.com" in url], seen
    finally:
        context.close()


def test_the_page_ignores_every_message_but_its_own_frames_height(chromium, served):  # noqa: F811
    browser, _ = chromium
    context, page, frame, _ = _open(browser, served, 1280)
    try:
        # Note the frame's height as each message is handled. This listener runs after
        # learn.js's own (added later), in the same dispatch.
        page.evaluate("""(sel) => {
            const f = document.querySelector(sel);
            window.__seen = [];
            addEventListener('message', (e) => window.__seen.push({data: JSON.stringify(e.data), height: f.style.height}));
        }""", FRAME)

        def handled(send, match: str = "") -> tuple[str, str]:
            """The frame's height before ``send`` and right after the page handled its message.

            ``match`` picks the message by its JSON when the widget may answer a
            resize with a report of its own in between."""
            before = page.evaluate("(s) => document.querySelector(s).style.height", FRAME)
            count = page.evaluate("window.__seen.length")
            send()
            found = page.wait_for_function("""([n, match]) => {
                const fresh = window.__seen.slice(n).filter((m) => !match || m.data === match);
                return fresh.length ? fresh[0].height : null;
            }""", arg=[count, match])
            return before, found.json_value()

        def from_frame(message: str):
            return lambda: frame.evaluate(f"parent.postMessage({message}, '*')")

        hostile = [
            "{type: 'resize', height: 500}",
            "{type: 'learn-widget-height', height: '500'}",
            "{type: 'learn-widget-height', height: NaN}",
            "{type: 'learn-widget-height', height: Infinity}",
            "{type: 'learn-widget-height'}",
            "{type: 'learn-widget-height', height: 500, html: '<img src=x onerror=alert(1)>'}",
            "['learn-widget-height', 500]",
            "'learn-widget-height'",
            "null",
        ]
        for message in hostile:
            before, after = handled(from_frame(message))
            assert after == before, (message, before, after)

        # The right shape from the page itself, and from another (sandboxed) frame: ignored.
        before, after = handled(lambda: page.evaluate("postMessage({type: 'learn-widget-height', height: 500}, '*')"))
        assert after == before
        before, after = handled(lambda: page.evaluate("""() => {
            const other = document.createElement('iframe');
            other.setAttribute('sandbox', 'allow-scripts');
            other.srcdoc = '<script>parent.postMessage({type: "learn-widget-height", height: 500}, "*")<\\/script>';
            document.body.appendChild(other);
        }"""))
        assert after == before

        # The one shape from its own frame: taken, and clamped.
        def valid(height: str) -> str:
            sent = from_frame(f"{{type: 'learn-widget-height', height: {height}}}")
            return handled(sent, match=f'{{"type":"learn-widget-height","height":{height}}}')[1]

        assert valid("432.2") == "433px"
        assert valid("1000000000") == f"{MAX_HEIGHT}px"
        assert valid("-5") == f"{MIN_HEIGHT}px"
    finally:
        context.close()
