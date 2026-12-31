"""HF-39. Exercise the signed-in desktop boundary without Windows or an updater."""

from contextlib import closing
import json

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import options, portable
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


MENU = "[data-windows-menu]"
MINIMAL = {"shell": "desktop", "os": "windows", "version": "0.1.0"}
CURRENT = {**MINIMAL, "update": {"state": "current", "version": "", "error": "", "percent": 0}}


def assert_fits(page, width):
    content, visible = page.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    assert content <= visible <= width


def preload(page, payload=CURRENT):
    page.add_init_script("""if(window===top && !window.sent) {
  const handlers=[];
  window.sent=[];
  window.report=payload=>handlers.forEach(fn=>fn({data:JSON.stringify(payload)}));
  window.HuoShell={
    addEventListener(name,fn){if(name==='message')handlers.push(fn)},
    postMessage(text){
      const message=JSON.parse(text);
      sent.push(message);
      if(message.do==='hello')window.report(INITIAL);
    }
  };
}""".replace("INITIAL", json.dumps(payload)))


@pytest.fixture
def desktop(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, desktop=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, preview


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_title_controls_menu_and_updates(chromium, desktop, width, theme):  # noqa: F811
    base, ctx, _ = desktop
    browser, expect = chromium
    with closing(browser.new_context(**options(width, theme))) as context:
        page = context.new_page()
        page.add_init_script("""{
          const overlay=Object.assign(new EventTarget(),{visible:true,getTitlebarAreaRect:()=>{
            const width=document.documentElement.clientWidth;
            return new DOMRect(0,0,width-(width>550?144:100),width>550?40:48);
          }});
          Object.defineProperty(navigator,'windowControlsOverlay',{value:overlay});
        }""")
        preload(page)
        signed_in(page, base, ctx)
        menu = page.locator(MENU)
        expect(menu).to_be_visible()
        expect(menu).to_have_accessible_name("Aplicación de Windows")
        assert_fits(page, width)
        page.wait_for_function("sent.some(m=>m.do==='viewing' && m.link==='/chat?thread=pilot-a')")
        look = page.evaluate("sent.findLast(m=>m.do==='look')")
        assert look["dark"] == (theme == "dark")
        assert look["high"] == (52 if width == 390 else 40)
        assert page.evaluate("""() => {
          const area=navigator.windowControlsOverlay.getTitlebarAreaRect();
          return [...document.querySelectorAll('header[data-chat-header] button')].every(b=>{
            const r=b.getBoundingClientRect();
            return !r.width || (r.left>=0 && r.right<=area.right+1 && r.bottom<=area.height+1);
          });
        }""")
        assert page.locator("[data-classic-chat]").is_visible() == (width == 1440)
        page.keyboard.press("F10")
        popup = page.locator("[data-windows-popout]")
        expect(popup).to_be_visible()
        assert_fits(page, width)
        assert page.locator(".win-classic").is_visible() == (width == 390)
        page.keyboard.press("Escape")
        expect(menu).to_be_focused()
        menu.press("Enter")
        page.locator("[data-windows-options]").click()
        assert page.evaluate("sent.filter(m=>m.do==='options')") == [{"do": "options"}]
        menu.click()
        page.locator("[data-windows-update]").click()
        check = page.locator("[data-windows-check]")
        expect(check).to_be_visible()
        assert_fits(page, width)
        assert page.evaluate("sent.findLast(m=>m.do==='viewing').link") == ""
        assert not page.evaluate("sent.some(m=>m.do==='check')")
        check.click()
        for state in ("checking", "available", "downloading", "ready", "installing", "failed", "off"):
            update = {"state": state, "version": "0.1.1", "percent": 5, "error": "private/shell/path"}
            page.evaluate("report", {**MINIMAL, "update": update})
            row = page.locator(f'.win-panel [data-state="{state}"]')
            expect(row).to_be_visible()
            if state == "downloading":
                expect(row).to_contain_text("5%")
            assert check.is_visible() == (state == "failed")
            assert "private/shell/path" not in page.locator("body").inner_text()
            assert_fits(page, width)
        menu.click()
        expect(popup).to_be_disabled()
        assert page.evaluate("sent.filter(m=>!['viewing','hello','look'].includes(m.do))") == [
            {"do": "options"}, {"do": "check"}]


@pytest.mark.parametrize("reply,child_port", [
    (CURRENT, True), (CURRENT, False), (MINIMAL, False)
], ids=["current", "main-only", "without-updater"])
def test_popout_preserves_draft_then_retires(chromium, desktop, reply, child_port):  # noqa: F811
    base, ctx, preview = desktop
    browser, expect = chromium
    with closing(browser.new_context(**options(locale="en-US"))) as context:
        page = context.new_page()
        # Before HX-105 the preload exposed HuoShell only in the main window.
        # A page-scoped script recreates that boundary in the child tab.
        preload(context if child_port else page, reply)
        signed_in(page, base, ctx)
        draft = composer(page)
        fill_draft(draft, "Local draft only")
        menu = page.locator(MENU)
        menu.press("Control+k")
        dialog = page.get_by_role("dialog", name="Quick switch")
        expect(dialog).to_be_visible()
        page.keyboard.press("F10")
        expect(page.locator("[data-windows-popout]")).to_be_hidden()
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        page.keyboard.press("F10")
        state = "current" if "update" in reply else "legacy"
        expect(page.locator(f'.win-update[data-state="{state}"]')).to_be_visible()
        with context.expect_page() as opened:
            page.locator("[data-windows-popout]").click()
        apart = opened.value
        composer(apart).wait_for()
        assert apart.url == base + "/pilot/?thread=pilot-a#chat/pilot-a"
        assert apart.evaluate("!window.opener && !document.referrer")
        if child_port:
            expect(apart.locator(MENU)).to_be_visible()
            apart.wait_for_function("sent.some(m=>m.do==='viewing' && m.link==='/chat?thread=pilot-a')")
        else:
            assert apart.evaluate("typeof window.HuoShell === 'undefined'")
            expect(apart.locator(MENU)).to_have_count(0)
        expect(apart.locator("[data-classic-chat]")).to_be_visible()
        apart.close()
        expect_draft(draft, "Local draft only")
        assert "Local draft only" not in page.evaluate("JSON.stringify(sent)")
        preview.rollback()
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(page.locator(".preview-notice")).to_contain_text("preview or session changed")
        expect(menu).to_be_hidden()
        before = page.evaluate("sent")
        assert before[-1] == {"do": "viewing", "link": ""}
        page.evaluate("report", CURRENT)
        page.keyboard.press("F10")
        expect(menu).to_be_hidden()
        assert page.evaluate("sent") == before
        expect_draft(draft, "Local draft only")


def test_web_and_portable_ignore_a_shell_global(chromium, tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path)
    assert preview.activate(*released)
    browser, expect = chromium
    with chat_site(app) as base, closing(browser.new_context(**options())) as context:
        page = context.new_page()
        preload(page)
        signed_in(page, base, app.state.ctx)
        expect(page.locator(MENU)).to_have_count(0)
        assert page.evaluate("sent") == []
        portable(page, "settings/window")
        page.locator(".st-toggle").first.wait_for()
        assert page.evaluate("sent") == []
        expect(page.locator(".win-panel")).to_have_count(0)


def test_wrong_shell_cannot_enable_desktop_controls(chromium, desktop):  # noqa: F811
    base, ctx, _ = desktop
    browser, expect = chromium
    with closing(browser.new_context(**options())) as context:
        page = context.new_page()
        preload(page, {**CURRENT, "os": "other"})
        signed_in(page, base, ctx)
        page.keyboard.press("F10")
        expect(page.locator(MENU)).to_have_count(0)
        expect(page.locator("[data-classic-chat]")).to_be_visible()
        assert page.evaluate("sent") == [{"do": "hello"}]
