"""Exercise the HF-27 drawer with no host terminal, machine clipboard or provider."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


@pytest.fixture
def workspace(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, terminal=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx


def button(scope, name):
    return scope.get_by_role("button", name=name, exact=True)


def idle(page):
    # Wait for the browser to measure the new panes and the server to accept all sizes.
    page.wait_for_function("""() => {
        const drawer=document.querySelector('[data-thread-terminal-drawer]')
        return drawer?.ariaBusy==='false' && [...drawer.querySelectorAll('.term-pane')].every(p=>{
            if (p.dataset.ended==='true') return true
            const el=p.querySelector('pre'), cell=p.querySelector('.term-cell').getBoundingClientRect()
            const cols=Math.max(20,Math.min(500,Math.floor(el.clientWidth/(cell.width/10))))
            const rows=Math.max(4,Math.min(300,Math.floor(el.clientHeight/cell.height)))
            return p.querySelector('.term-dimensions').textContent===cols+' × '+rows
        })
    }""")


def capture(page, theme, name):
    assert page.evaluate("""() => [...document.querySelectorAll(
        'html,header,.term-container,.term-drawer,.term-pane,.term-caption,.term-heading,.term-line,.term-main')]
        .every(el=>el.scrollWidth <= el.clientWidth+1)""")
    if folder := os.environ.get("HF04_OUTPUT"):
        path = Path(folder)
        path.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=path / f"{page.viewport_size['width']}-{theme}-term-{name}.png",
                        animations="disabled")


@pytest.mark.parametrize("width,theme", [(w, t) for w in (390, 1440) for t in ("dark", "light")])
def test_drawer(workspace, chromium, width, theme):  # noqa: F811
    base, ctx = workspace
    browser, expect = chromium
    phone = width == 390
    actions, errors = [], []
    with closing(browser.new_context(
        viewport={"width": width, "height": 844 if phone else 900}, color_scheme=theme,
        is_mobile=phone, has_touch=phone, locale="en-US", service_workers="block", reduced_motion="reduce",
    )) as context:
        page = context.new_page()
        page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
            writeText:async text=>{window.copied=text}
        }})""")

        def record(request):
            if not request.url.startswith(base + "/") or "/api/terminals" in request.url and "/pilot/" not in request.url:
                errors.append("Unexpected request")
            if request.method == "POST" and request.url.endswith("/pilot/api/terminals"):
                actions.append(request.post_data_json)

        page.on("request", record)
        page.on("pageerror", lambda error: errors.append(str(error)))
        signed_in(page, base, ctx)
        fill_draft(composer(page), "Unsent chat draft")
        drawer = page.locator("[data-thread-terminal-drawer]")
        panes = page.locator(".term-pane")
        if phone:
            button(page, "Show terminal").tap()
        else:
            page.keyboard.press("Control+Backquote")
        start = page.locator("[data-term-start]")
        expect(start).to_be_enabled()
        assert actions == []
        capture(page, theme, "empty")
        start.press("Enter")
        term = panes.first.locator("[data-command]")
        expect(term).to_be_focused()
        idle(page)
        first = panes.first.get_attribute("data-terminal-id")
        term.fill("pwd")
        term.press("Enter")
        expect(panes.first.locator("pre")).to_contain_text("/workspace/atlas")
        term.fill("git status")
        term.press("Enter")
        expect(panes.first.locator("pre")).to_contain_text("Working tree clean")
        term.fill("work in progress")
        term.press("ArrowUp")
        expect(term).to_have_value("git status")
        term.press("ArrowDown")
        expect(term).to_have_value("work in progress")
        term.select_text()
        term.press("Control+Shift+c")
        page.wait_for_function("window.copied==='work in progress'")
        assert [x["text"] for x in actions if x["action"] == "input"] == ["pwd", "git status"]
        button(drawer, "Command history").click()
        expect(page.locator(".term-history button")).to_have_count(2)
        button(page.locator(".term-history"), "pwd").click()
        expect(term).to_have_value("pwd")
        term.fill("Unsent command")
        capture(page, theme, "single")
        split = button(drawer, "Split terminal vertically" if phone else "Split terminal horizontally")
        if phone:
            split.tap()
        else:
            split.click()
        expect(panes).to_have_count(2)
        idle(page)
        second = panes.nth(1).locator("[data-command]")
        expect(second).to_be_focused()
        assert panes.nth(1).get_attribute("data-terminal-id") != first
        expect(page.locator(".term-grid")).to_have_attribute("data-split", "vertical" if phone else "horizontal")
        second.fill("ls")
        second.press("Enter")
        expect(panes.nth(1).locator("pre")).to_contain_text("README.md")
        expect(term).to_have_value("Unsent command")
        second.press("Alt+PageUp")
        expect(term).to_be_focused()
        capture(page, theme, "split")
        handle = drawer.get_by_role("separator", name="Resize terminal")
        if phone:
            transcript = panes.first.locator("pre")
            # A split can hide the last line even when no new output arrived.
            assert transcript.evaluate("el=>el.scrollHeight>el.clientHeight")
            assert transcript.evaluate("el=>el.scrollHeight-el.scrollTop-el.clientHeight<2")
            # Once the user scrolls up, changing the size must respect that position.
            transcript.evaluate("""el=>new Promise(resolve=>{
              el.addEventListener('scroll',()=>requestAnimationFrame(()=>resolve(true)),{once:true})
              el.scrollTop=0
            })""")
            handle.press("ArrowUp")
            idle(page)
            assert transcript.evaluate("el=>el.scrollTop===0 && el.scrollHeight>el.clientHeight")
        height = drawer.bounding_box()["height"]
        sizes = sum(a["action"] == "size" for a in actions)
        # Cross more than one cell in both halves of a stacked pair.
        for _ in range(3):
            handle.press("ArrowUp")
        idle(page)
        assert drawer.bounding_box()["height"] != height
        assert sum(a["action"] == "size" for a in actions) > sizes
        handle.press("Escape")
        expect(drawer).to_have_count(0)
        expect_draft(composer(page), "Unsent chat draft")
        button(page, "Show terminal").click()
        expect(panes).to_have_count(2)
        idle(page)
        expect(term).to_have_value("Unsent command")
        expect(panes.nth(1).locator("pre")).to_contain_text("README.md")
        for thread in ("b", "a"):
            if phone:
                button(page, "Show conversations").click()
            page.locator(f'[data-sidebar-row="pilot-{thread}"]').press("Enter")
            if thread == "b":
                expect(drawer).to_have_count(0)
                button(page, "Show terminal").click()
                expect(start).to_be_enabled()
                expect(panes).to_have_count(0)
        expect(panes).to_have_count(2)
        idle(page)
        expect(term).to_have_value("Unsent command")
        expect(panes.first).to_have_attribute("data-terminal-id", first)
        expect_draft(composer(page), "Unsent chat draft")
        second.fill("exit")
        second.press("Enter")
        expect(panes.nth(1)).to_have_attribute("data-ended", "true")
        expect(panes.nth(1).locator("[data-command]")).to_have_count(0)
        button(drawer, "Close terminal").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_be_visible()
        capture(page, theme, "close")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(panes).to_have_count(2)
        button(drawer, "Close terminal").click()
        button(dialog, "Close terminal").click()
        expect(panes).to_have_count(1)
        idle(page)
        expect(term).to_have_value("Unsent command")
        term.press("Control+l")
        expect(panes.first.locator("pre")).to_be_empty()
        term.press("ArrowUp")
        expect(term).to_have_value("git status")
        assert sum(a["action"] == "open" for a in actions) == 2
        assert sum(a["action"] == "close" for a in actions) == 1
        assert not errors


def test_lost_open_reconnects_without_another_session(workspace, chromium):  # noqa: F811
    base, ctx = workspace
    browser, expect = chromium
    with closing(browser.new_context(service_workers="block", locale="en-US", reduced_motion="reduce")) as context:
        page = context.new_page()
        writes = []
        lost = []

        def intercept(route):
            request = route.request
            if request.method == "POST":
                action = request.post_data_json["action"]
                writes.append(action)
                if action in ("open", "input") and action not in lost:
                    # The server committed the action but the client never received its response.
                    assert route.fetch().status == 200
                    lost.append(action)
                    route.abort()
                    return
            route.continue_()

        page.route("**/pilot/api/terminals*", intercept)
        signed_in(page, base, ctx)
        page.keyboard.press("Control+k")
        search = page.locator('[data-command-palette] [data-slot="autocomplete-input"]')
        search.fill("> toggle terminal")
        search.press("Enter")
        page.locator("[data-term-start]").click()
        drawer = page.locator("[data-thread-terminal-drawer]")
        expect(drawer.get_by_role("alert")).to_contain_text("Connection lost")
        button(drawer, "Reconnect").click()
        field = drawer.locator("[data-command]")
        expect(field).to_be_visible()
        idle(page)
        terminal_id = drawer.locator(".term-pane").get_attribute("data-terminal-id")
        field.fill("pwd")
        field.press("Enter")
        expect(drawer.get_by_role("alert")).to_contain_text("Connection lost")
        button(drawer, "Reconnect").click()
        expect(field).to_have_value("pwd")
        idle(page)
        expect(drawer.locator("pre")).to_contain_text("/workspace/atlas")
        expect(drawer.locator(".term-pane")).to_have_attribute("data-terminal-id", terminal_id)
        page.reload()
        button(page, "Show terminal").click()
        expect(drawer.locator("pre")).to_contain_text("/workspace/atlas")
        expect(drawer.locator(".term-pane")).to_have_attribute("data-terminal-id", terminal_id)
        assert [action for action in writes if action != "size"] == ["open", "input"]


@pytest.mark.parametrize("width,theme", [(320, "dark"), (390, "light"), (1440, "dark"), (1440, "light")])
def test_portable_offline_terminal(chromium, width, theme):  # noqa: F811
    browser, expect = chromium
    url = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(
        viewport={"width": width, "height": 844 if width < 500 else 900}, color_scheme=theme,
        is_mobile=width < 500, has_touch=width < 500, locale="es-ES", reduced_motion="reduce",
        service_workers="block", offline=True,
    )) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None)
        if width == 320:
            page.add_init_script("""localStorage.setItem('huo-client:appearance:v1',
                JSON.stringify({ui:'xl',contrast:'more'}))""")
        page.goto(url + "#chat/beacon")
        expect(composer(page)).to_be_visible()
        expect(button(page, "Mostrar terminal")).to_have_count(0)
        page.goto(url + "#chat/pilot-a")
        button(page, "Mostrar terminal").click()
        drawer = page.locator("[data-thread-terminal-drawer]")
        page.locator("[data-term-start]").click()
        field = drawer.locator("[data-command]")
        expect(field).to_be_visible()
        idle(page)
        field.fill("<b>plain text</b>")
        field.press("Enter")
        expect(drawer.locator("pre")).to_contain_text("<b>plain text</b>")
        expect(drawer.locator("pre b")).to_have_count(0)
        field.fill("draft")
        field.evaluate("""el=>{
          const data=new DataTransfer()
          data.setData('text/plain','pwd\\nls')
          el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}))
        }""")
        expect(drawer).to_contain_text("Pega una sola línea")
        expect(field).to_have_value("draft")
        assert field.evaluate("""el=>{
          el.setSelectionRange(el.value.length,el.value.length)
          const data=new DataTransfer()
          data.setData('text/plain','a'.repeat(510))
          return !el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}))
        }""")
        field.fill("ls")
        field.press("Enter")
        for i in range(2, 5):
            button(drawer, "Nueva terminal").click()
            expect(field).to_have_attribute("aria-label", f"Comando · Terminal {i}")
            idle(page)
        expect(button(drawer, "Cuatro terminales por chat")).to_be_disabled()
        if width < 500:
            expect(drawer.locator(".term-tabs [aria-pressed=true]")).to_be_in_viewport(ratio=0.98)
        capture(page, theme, "groups")
        field.press("Alt+PageDown")
        expect(field).to_have_attribute("aria-label", "Comando · Terminal 1")
        expect(drawer.locator("pre")).to_contain_text("README.md")
        capture(page, theme, "offline")
        page.reload()
        button(page, "Mostrar terminal").click()
        expect(page.locator("[data-term-start]")).to_be_enabled()
        assert not errors
