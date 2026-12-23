"""HX-42: a mermaid block of an answer is drawn, in a frame that can reach nothing of Huo."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from test_chat_layout_browser import chromium, pytestmark as browser_only, server  # noqa: F401
from test_chat_mode_switch import env  # noqa: F401

STATIC = Path(__file__).parents[1] / "baton/static"
FLOW = "```mermaid\nflowchart LR\n  A[Página] --> B{¿Sesión?}\n  B -- sí --> C[Chat]\n```"
# What an agent, or a page it read, could put in a diagram.
BAD = """```mermaid
%%{init: {"securityLevel": "loose", "htmlLabels": true, "flowchart": {"htmlLabels": true}, "themeCSS": "@import url(https://evil.example/a.css);"}}%%
flowchart LR
  A["<img src=https://evil.example/x.png onerror=top.owned=1><script>top.owned=1</script>hola"] --> B[dos]
  click A href "javascript:top.owned=1" "x"
  click B call owned()
```"""


def test_the_library_is_the_published_one():
    listed = dict(re.findall(r"\| `(mermaid-[\d.]+\.min\.js)` .*`([0-9a-f]{64})` \|", (STATIC.parents[1] / "docs/dependencies.md").read_text(encoding="utf-8")))
    files = [p for p in STATIC.glob("mermaid-*.js")]
    assert [p.name for p in files] == list(listed)
    data = files[0].read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == listed[files[0].name]
    assert files[0].name in (STATIC.parent / "templates/diagram_frame.html").read_text(encoding="utf-8")


def test_the_frame_has_no_origin_and_no_network(env):  # noqa: F811
    answer = env["client"].get("/diagram-frame")
    policy = answer.headers["content-security-policy"]
    assert answer.status_code == 200 and answer.headers["x-frame-options"] == "SAMEORIGIN"
    assert "default-src 'none'" in policy and "script-src 'self';" in policy and policy.endswith("sandbox allow-scripts")
    assert "connect-src" not in policy and "img-src" not in policy and "frame-ancestors 'self'" in policy
    assert "base.html" not in answer.text and "csrf" not in answer.text


def _open(browser, base, history, *answers, width=1280, theme="light"):
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch", title="Diagramas")["id"]
    history.append_message(tid, "user", "Dibújalo")
    for text in answers:
        history.append_message(tid, "assistant", text)
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500, color_scheme=theme)
    page = context.new_page()
    page.seen, page.faults = [], []
    page.on("request", lambda r: page.seen.append(r.url))
    page.on("pageerror", lambda e: page.faults.append(str(e)))
    page.goto(f"{base}/chat?agent=codex&thread={tid}")
    return context, page


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_a_diagram_is_drawn_and_its_code_stays(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    context, page = _open(browser, *server, f"Así:\n\n{FLOW}\n\nY esto no:\n\n```mermaid\nno vale {{{{\n```\n\n```python\nx = 1\n```", width=width)
    try:
        drawn = page.locator(".code-block.is-drawn")
        expect(drawn).to_have_count(1, timeout=20000)
        image = drawn.locator(".diagram img")
        assert image.evaluate("i => i.decode().then(() => i.naturalWidth > 100 && i.src.startsWith('data:image/svg+xml'))")
        assert "Página" in image.evaluate("i => decodeURIComponent(i.src)")
        expect(drawn.locator("pre")).to_be_hidden()
        drawn.locator(".diagram-turn").click()
        expect(page.locator(".code-block pre").first).to_be_visible()
        expect(page.locator(".code-block pre").first).to_contain_text("flowchart LR")
        page.locator(".diagram-turn").click()
        image.click()
        expect(page.locator(".diagram-box img")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".diagram-box")).to_have_count(0)
        # The other two are read as they were written, and the library came once.
        expect(page.locator(".code-block:not(.is-drawn) pre")).to_have_count(2)
        assert sum("mermaid-" in url for url in page.seen) == 1
        before = image.get_attribute("src")
        page.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
        page.wait_for_function("was => document.querySelector('.diagram img').src !== was", arg=before)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and page.faults == []
    finally:
        context.close()


@browser_only
def test_what_an_agent_writes_in_it_runs_nothing(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _open(browser, *server, BAD)
    try:
        page.wait_for_function("document.querySelector('.code-block').dataset.diagram", timeout=20000)
        page.wait_for_timeout(2500)
        assert page.evaluate("[window.owned, document.querySelector('.diagram-frame').contentDocument]") == [None, None]
        assert not [url for url in page.seen if "evil.example" in url]
        # What he sees is the text, written as text: no element or address of it is in the drawing.
        found = page.evaluate("""() => {
            const image = document.querySelector('.diagram img');
            if (!image) return null;
            const svg = new DOMParser().parseFromString(decodeURIComponent(image.src.split(',').slice(1).join(',')), 'image/svg+xml');
            const all = [...svg.querySelectorAll('*')];
            return {names: [...new Set(all.map(e => e.localName))], on: all.flatMap(e => [...e.attributes]).filter(a => /^on/i.test(a.name) || /javascript:|evil/.test(a.value)).length,
                    style: all.filter(e => e.localName === 'style').map(e => e.textContent).join('')};
        }""")
        assert found and not {"script", "image", "img", "foreignObject", "iframe"} & set(found["names"]), found
        assert found["on"] == 0 and "evil" not in found["style"] and "@import" not in found["style"]
    finally:
        context.close()


FRAME = """addEventListener('message', event => {
  const {id, text} = event.data;
  if (!text.includes('never')) parent.postMessage({id, svg: '<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"></svg>', width: 9, height: 9}, '*');
});
parent.postMessage({ready: true}, '*');"""


@browser_only
def test_one_that_never_ends_does_not_stop_the_others(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _open(browser, *server, "\n\n".join(f"```mermaid\ngraph TD; {name}-->B\n```" for name in ("one", "never", "two", "three")))
    try:
        page.route("**/static/diagram-frame.js*", lambda route: route.fulfill(body=FRAME, content_type="text/javascript"))
        page.clock.install()
        page.reload()
        expect(page.locator(".diagram img")).to_have_count(1)
        page.clock.run_for(15500)
        expect(page.locator(".diagram img")).to_have_count(3)
        blocks = page.locator(".code-block[data-diagram]")
        assert [b.locator(".diagram").count() for b in blocks.all()] == [1, 0, 1, 1]
        expect(blocks.nth(1).locator("pre")).to_be_visible()
    finally:
        context.close()


@browser_only
def test_an_answer_without_one_brings_nothing(chromium, server):  # noqa: F811
    browser, expect = chromium
    context, page = _open(browser, *server, "```python\nx = 1\n```")
    try:
        expect(page.locator(".code-block")).to_have_count(1)
        page.wait_for_timeout(600)
        assert not [url for url in page.seen if "mermaid" in url or "diagram-frame" in url]
    finally:
        context.close()
