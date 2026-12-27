"""HF-12. Verify formatted chat output in both read-only clients."""

from contextlib import closing
import json
import os
from pathlib import Path

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls, viewport  # noqa: F401
from hf11_browser import _at_end, _button, _click, _settle
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _reveal(page, locator):
    locator.evaluate("e=>e.scrollIntoView({block:'center'})")
    _settle(page)


def _diagram(page, expect):
    figure = page.locator("[data-diagram]")
    _reveal(page, figure)
    image = figure.locator("img")
    expect(image).to_be_visible()
    image.evaluate("async e=>await e.decode()")
    assert image.evaluate("e=>e.src.startsWith('data:image/svg+xml') && e.naturalWidth>0")
    expect(page.locator("iframe.drawing-engine")).to_have_count(0)
    return figure


def test_output_controls_and_local_links(controls):  # noqa: F811
    page, expect, base, phone = controls
    page.add_init_script("""
        Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.copied=text}}});
    """)
    page.goto(base + "#chat/pilot-b")
    _at_end(page)
    md = page.locator(".chat-markdown")
    expect(md.locator("strong")).to_have_text("All 160 maps passed")
    expect(md.locator("table tbody tr")).to_have_count(2)
    expect(md.locator("math mfrac")).to_have_count(1)
    expect(md.locator("[data-token=delete]")).to_have_text("-const maps = 159;")
    expect(md.locator("[data-token=add]")).to_have_text("+const maps = 160;")
    fence = md.locator('[data-language="ts"]')
    _reveal(page, fence)
    expect(fence.locator('[data-token=keyword]').first).to_have_text("export")
    _capture(page, "rich-code")
    wrap = _button(fence, "Wrap lines")
    _click(wrap, phone)
    expect(fence).to_have_attribute("data-wrap", "false")
    _click(_button(fence, "Copy code"), phone)
    expect(fence.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate("copied") == fence.locator("code").text_content()
    assert "export const ready" in page.evaluate("copied")
    _click(wrap, phone)
    expect(fence).to_have_attribute("data-wrap", "true")
    link = md.locator('[data-file-target="docs/guide.md#L2"]')
    _reveal(page, link)
    link.tap() if phone else link.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("docs/guide.md")
    expect(dialog.locator("[data-selected=true]")).to_contain_text("Check every map")
    _capture(page, "rich-file")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    if not phone:
        expect(link).to_be_focused()

    diagram = _diagram(page, expect)
    mermaid = md.locator("[data-language=mermaid]")
    _click(_button(mermaid, "Show code"), phone)
    expect(mermaid.locator("pre")).to_contain_text("flowchart LR")
    expect(diagram).to_have_count(0)
    _click(_button(mermaid, "Show diagram"), phone)
    _diagram(page, expect)
    html = md.locator("[data-language=html]")
    expect(html.locator("iframe")).to_have_count(0)
    _reveal(page, html)
    _click(_button(html, "Preview HTML"), phone)
    expect(html.locator("iframe")).to_have_attribute("sandbox", "")
    expect(html.frame_locator("iframe").locator("h2")).to_have_text("Atlas field guide")
    _capture(page, "rich-preview")
    _click(_button(html, "Show code"), phone)
    expect(html.locator("iframe")).to_have_count(0)

    picture = md.locator(".answer-media")
    _reveal(page, picture)
    _click(picture, phone)
    expect(dialog.locator("img")).to_have_attribute("alt", "Coast and headlands")
    assert dialog.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    assert md.evaluate("e=>e.scrollWidth<=e.clientWidth+1")


def test_markup_cannot_create_host_controls_or_access_the_network(controls):  # noqa: F811
    page, expect, base, _ = controls
    payload = """**Literal output**

<img src="https://invalid.example/test.png" onerror="parent.unsafe=true">

[External](https://invalid.example/out) [Local](../../private.txt) [Bad](javascript:alert)

![Remote](https://invalid.example/picture.png)

```html
<h2>Static title</h2>
<script>parent.unsafe=true</script>
<iframe src="https://invalid.example"></iframe>
<form action="https://invalid.example"><input></form>
<meta http-equiv="refresh" content="0;url=https://invalid.example">
<svg onload="parent.unsafe=true"></svg>
```

```txt
<button>Not a button</button>
```
"""
    page.add_init_script("""
      window.unsafe=false;
      const get = window.fetch.bind(window);
      window.fetch = async (target,options)=>{
        const res = await get(target,options);
        if (target !== '/api/chat-threads/pilot-b') return res;
        const data = await res.json();
        data.messages[1].content = """ + json.dumps(payload) + """;
        data.messages[1].tools = [{id:'tool',kind:'execute',title:'echo',exitCode:1,
          output:'<strong>Text only</strong>'}];
        return Response.json(data);
      };
    """)
    page.goto(base + "#chat/pilot-b")
    md = page.locator(".chat-markdown")
    expect(md).to_contain_text('<img src="https://invalid.example/test.png"')
    expect(md.locator("img,a,iframe,form,[data-file-target]")).to_have_count(0)
    expect(md.locator("[data-language=txt] pre")).to_have_text("<button>Not a button</button>")
    command = page.locator("[data-work-toggle=command]")
    _reveal(page, command)
    command.press("Enter")
    expect(page.locator("[data-work-output]")).to_have_text("<strong>Text only</strong>")
    expect(page.locator("[data-work-output] strong")).to_have_count(0)
    expect(page.locator("[data-work-exit]")).to_have_attribute("data-work-exit", "1")
    preview = _button(md, "Preview HTML")
    _reveal(page, preview)
    preview.press("Enter")
    frame = md.frame_locator("iframe")
    expect(frame.locator("h2")).to_have_text("Static title")
    expect(frame.locator("script,img,form,iframe,svg,input,meta[http-equiv=refresh]")).to_have_count(0)
    expect(md.locator("iframe")).to_have_attribute("sandbox", "")
    assert md.locator("iframe").evaluate("e=>e.contentDocument===null")
    assert not page.evaluate("window.unsafe")


def test_portable_output_has_no_network_or_external_frames(chromium):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", viewport={"width": 320, "height": 700},
                                     is_mobile=True, has_touch=True)) as context:
        page = context.new_page()
        page.add_init_script("""
          if (window===window.top) localStorage.setItem('huo-client:appearance:v1',
            JSON.stringify({ui:'xl',contrast:'more'}));
        """)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda r: errors.append(r.url[:120]) if r.url.split("#")[0] != sample else None)
        page.on("console", lambda msg: errors.append(msg.text[:240]) if msg.type == "error" else None)
        page.goto(sample + "#chat/pilot-b")
        md = page.locator(".chat-markdown")
        expect(md.locator("math")).to_have_count(1)
        figure = _diagram(page, expect)
        _capture(page, "rich-small")
        figure.get_by_role("button").tap()
        dialog = page.get_by_role("dialog")
        expect(dialog.locator("img")).to_be_visible()
        assert dialog.locator(".media-scroll").evaluate("e=>e.scrollWidth>e.clientWidth")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        html = md.locator("[data-language=html]")
        _reveal(page, html)
        _button(html, "Vista previa de HTML").tap()
        expect(html.frame_locator("iframe").locator("h2")).to_have_text("Atlas field guide")
        assert md.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        assert page.evaluate("document.documentElement.scrollWidth") == 320
        assert not errors, errors
