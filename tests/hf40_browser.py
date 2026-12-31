"""HF-40. WebView and installed browser entry points on a fresh browser origin."""

from contextlib import closing
from urllib.parse import urlsplit

import pytest

from hf13_helpers import composer, expect_draft, fill_draft
from hf22_browser import capture, released, signed_in  # noqa: F401
from hf22_server import rehearsal
from hf33_browser import options
from hf39_browser import assert_fits, preload
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401


ANDROID = {"shell": "android", "os": "android", "version": "0.1.40",
           "update": {"state": "current", "version": "", "error": "", "percent": 0}}
RECEIPT = "/pilot/api/mobile-receipt"
MENU = "[data-mobile-menu]"
SEND = "[data-mobile-send]"


@pytest.fixture
def mobile(tmp_path, released):  # noqa: F811
    app, preview = rehearsal(tmp_path, mobile=True, access=True)
    assert preview.activate(*released)
    with chat_site(app) as base:
        yield base, app.state.ctx, preview


def device(width=390, theme="dark"):
    # The worker is Huo's normal offline + share handler. Only this test
    # context on an ephemeral port is allowed to install it.
    return {**options(width, theme, "en-US"), "is_mobile": True, "has_touch": True,
            "service_workers": "allow"}


def ready(page):
    # During fast sign-in Chromium may commit the navigation just as the
    # login page's worker claims clients. Wait for activation, then open
    # the installed entry again if this initial document missed the claim.
    active = page.evaluate("""async() => {
      const sw=navigator.serviceWorker;
      await Promise.race([sw.ready,new Promise((_,fail)=>setTimeout(()=>fail(new Error("No worker")),20000))]);
      return !!sw.controller;
    }""")
    if not active:
        page.reload()
        composer(page).wait_for()
    assert page.evaluate("!!navigator.serviceWorker.controller")
    page.locator("html[data-huo-mobile]").wait_for(state="attached")


def keyboard(page):
    page.add_init_script("""{
      const viewport=Object.assign(new EventTarget(),{offsetTop:0,offsetLeft:0,pageTop:0,pageLeft:0,scale:1});
      let visible;
      // The meta viewport is applied after this script. Read its final size
      // when the app (including popup positioning) actually measures it.
      Object.defineProperties(viewport,{height:{get:()=>visible??innerHeight},width:{get:()=>innerWidth}});
      Object.defineProperty(window,'visualViewport',{value:viewport});
      window.resizeView=(height,top=0)=>{
        visible=height;
        viewport.offsetTop=top;
        viewport.dispatchEvent(new Event('resize'));
      };
    }""")


@pytest.mark.parametrize("width,theme", [(390, "light"), (390, "dark"), (1440, "dark"), (1440, "light"),
                                         (320, "dark"), (820, "light")])
def test_keyboard_insets_and_native_controls(chromium, mobile, width, theme):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device(width, theme))) as context:
        page = context.new_page()
        keyboard(page)
        preload(page, ANDROID)
        signed_in(page, base, ctx)
        ready(page)
        assert page.evaluate("sent.some(m=>m.do==='viewing' && m.link==='/chat?thread=pilot-a')")
        assert page.evaluate("sent.findLast(m=>m.do==='look').dark") == (theme == "dark")
        assert page.locator("[data-windows-menu]").count() == 0
        editor = composer(page)
        fill_draft(editor, "Keep this draft")
        page.evaluate("""() => {
          for(const [side,size] of Object.entries({top:22,left:8,right:8,bottom:16}))
            document.documentElement.style.setProperty('--huo-safe-'+side, size+'px');
          resizeView(370, 9);
        }""")
        page.locator('html[style*="--huo-viewport-height: 370px"]').wait_for(state="attached")
        expect(editor).to_be_focused()
        for selector in ("[data-chat-header]", SEND, ".composer-tiptap", MENU):
            box = page.locator(selector).bounding_box()
            assert box and 30 <= box["y"] and box["y"] + box["height"] <= 364, (selector, box)
            assert box["x"] >= 7 and box["x"] + box["width"] <= width - 7, (selector, box)
        assert_fits(page, width)
        capture(page, "mobile-keyboard", theme)
        page.evaluate("resizeView(innerHeight)")
        page.locator(MENU).click()
        menu = page.locator(".win-menu")
        expect(menu).to_be_visible()
        rect = menu.bounding_box()
        trigger = page.locator(MENU).bounding_box()
        assert 0 < rect["x"] and rect["x"] + rect["width"] <= width, rect
        assert rect["y"] >= trigger["y"] + trigger["height"], rect
        capture(page, "mobile-menu", theme)
        page.locator("[data-android-options]").click()
        assert page.evaluate("sent.filter(m=>m.do==='options')") == [{"do": "options"}]
        page.locator(MENU).click()
        page.locator("[data-mobile-settings]").click()
        page.locator("[data-android-check]").click()
        assert page.evaluate("sent.findLast(m=>m.do==='viewing').link") == ""
        assert page.evaluate("sent.filter(m=>!['hello','look','viewing'].includes(m.do))") == [
            {"do": "options"}, {"do": "check"}]
        expect(page.locator('[data-pref="mobile"]')).to_contain_text("0.1.40")
        assert_fits(page, width)
        capture(page, "mobile-settings", theme)
        page.go_back()
        expect_draft(composer(page), "Keep this draft")


def test_back_dismisses_one_panel_and_preserves_chat(chromium, mobile):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        draft = composer(page)
        fill_draft(draft, "Private draft")
        start = page.url
        for trigger, pane in [(MENU, '[role=menu]:visible'),
                              ("[data-sidebar-control] button", "[data-mobile=true][data-sidebar=sidebar]"),
                              ('button[aria-label="Details"]', "[data-thread-details-panel]"),
                              ('button[aria-label="Quick switch"]', '[role=dialog]:visible')]:
            page.locator(trigger).first.click()
            expect(page.locator(pane).first).to_be_visible()
            assert page.evaluate("history.state?.huoLayer")
            page.go_back()
            expect(page.locator(pane).first).to_be_hidden()
            expect_draft(composer(page), "Private draft")
            assert page.url == start
        page.locator(MENU).click()
        page.locator("[data-mobile-access]").click()
        expect(page.locator('[data-settings-view="access"]')).to_be_visible()
        page.go_back()
        expect_draft(composer(page), "Private draft")


def test_share_form_is_one_shot_and_never_submits_a_turn(chromium, mobile):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        writes = []
        page.on("request", lambda r: writes.append(r.url) if r.url.endswith(RECEIPT) else None)
        page.evaluate("""() => {
          const form=document.createElement('form'), data=new DataTransfer();
          form.action='/share';form.method='post';form.enctype='multipart/form-data';
          const box=document.createElement('textarea');box.name='text';box.value='Read this first';form.append(box);
          data.items.add(new File(['sample'],'example.txt',{type:'text/plain'}));
          const file=document.createElement('input'); file.type='file';file.name='files';file.files=data.files;
          form.append(file);document.body.append(form);form.submit();
        }""")
        expect(page.locator(".intake-review")).to_contain_text("Read this first")
        expect(page.locator(".intake-review")).to_contain_text("example.txt")
        assert page.url == base + "/pilot/?thread=pilot-empty"
        assert not page.evaluate("window.dispatchEvent(new Event('beforeunload', {cancelable: true}))")
        page.locator(".intake-actions button").last.click()
        expect_draft(composer(page), "Read this first")
        expect(page.locator(".draft-files")).to_contain_text("example.txt")
        assert writes == []
        assert page.evaluate("async()=>{const c=new MessageChannel();navigator.serviceWorker.controller.postMessage("
                             "{type:'huo-shared'},[c.port2]);return await new Promise(r=>c.port1.onmessage=e=>r(e.data))}") is None


def test_disconnected_send_or_keep_then_rollback(chromium, mobile):  # noqa: F811
    base, ctx, preview = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        submitted = []
        page.on("request", lambda r: submitted.append(r.post_data) if r.url.endswith(RECEIPT) else None)
        draft = composer(page)
        fill_draft(draft, "Never leave this tab")
        context.set_offline(True)
        page.locator(SEND).click()
        pending = page.locator('[data-mobile-delivery="waiting"]')
        expect(pending).to_be_visible()
        capture(page, "mobile-waiting", "dark")
        pending.locator("[data-keep]").click()
        expect_draft(draft, "Never leave this tab")
        expect(pending).to_be_hidden()
        page.locator(SEND).click()
        expect(pending).to_be_visible()
        fill_draft(draft, "Changed before reconnecting")
        expect(pending).to_be_hidden()
        context.set_offline(False)
        expect_draft(draft, "Changed before reconnecting")
        assert not submitted
        context.set_offline(True)
        page.locator(SEND).click()
        expect(pending).to_be_visible()
        context.set_offline(False)
        expect(page.locator(".timeline")).to_contain_text("Changed before reconnecting")
        expect_draft(draft, "")
        assert len(submitted) == 1 and submitted[0].startswith("pilot-a:") and len(submitted[0]) == 40
        fill_draft(draft, "Keep on rollback")
        context.set_offline(True)
        page.locator(SEND).click()
        expect(pending).to_be_visible()
        preview.rollback()
        context.set_offline(False)
        expect(page.locator(".preview-notice")).to_contain_text("preview or session changed")
        expect(page.locator(SEND)).to_have_count(0)
        expect_draft(draft, "Keep on rollback")
        assert urlsplit(page.url).path == "/pilot/"


def test_notice_wake_deep_link_and_classic(chromium, mobile):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        page.goto(base + "/chat?thread=pilot-b")
        expect(page.locator(".timeline")).to_contain_text("Readers can switch conversations")
        assert page.url == base + "/pilot/?thread=pilot-b"
        page.evaluate("""() => {
          window.postNotice=link=>{
            const sw=navigator.serviceWorker;
            sw.dispatchEvent(new MessageEvent('message',{source:sw.controller,
              data:{type:'huo-notice',notice:{link,title:'Review this'}}}));
          };
          postNotice('/chat?thread=pilot-b');
          postNotice('https://outside.invalid/chat?thread=pilot-a');
        }""")
        notice = page.locator("[data-mobile-notice]")
        expect(notice).to_have_count(0)
        page.evaluate("postNotice('/chat?thread=pilot-a')")
        expect(notice).to_contain_text("Review this")
        notice.locator("button").first.click()
        expect(page.locator(".timeline")).to_contain_text("All 160 maps passed")
        expect(notice).to_have_count(0)
        with page.expect_request("**/pilot/status"):
            page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
        page.locator(MENU).click()
        page.locator(".win-classic").click()
        expect(page.locator("[data-chat-root]")).to_be_visible()
        assert page.url == base + "/chat?thread=pilot-a&classic=1"
        page.go_back()
        expect(page.locator(".timeline")).to_contain_text("All 160 maps passed")


def test_only_opted_in_drafts_recover_after_reload(chromium, mobile):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        page.evaluate("""localStorage.setItem('huo-client:draft:v1:history:pilot-a',
            JSON.stringify({at:Date.now(),text:''}))""")
        page.reload()
        fill_draft(composer(page), "Recover once")
        context.set_offline(True)
        page.locator(SEND).click()
        expect(page.locator('[data-mobile-delivery="waiting"]')).to_be_visible()
        key = "huo-client:mobile-receipt:v1:pilot-a"
        saved = page.evaluate("key=>JSON.parse(sessionStorage.getItem(key))", key)
        assert saved and set(saved) == {"once", "at", "revision", "scope"}
        # Simulate the tab being suspended. Only the next foreground page may retry.
        page.goto("about:blank")
        context.set_offline(False)
        sent = []
        page.on("request", lambda r: sent.append(r.post_data) if r.url.endswith(RECEIPT) else None)
        page.goto(base + "/pilot/?thread=pilot-a")
        expect(page.locator(".timeline")).to_contain_text("Recover once")
        expect_draft(composer(page), "")
        assert sent == ["pilot-a:" + saved["once"]]
        assert page.evaluate("key=>sessionStorage.getItem(key)", key) is None
        page.reload()
        expect_draft(composer(page), "")
        assert len(sent) == 1


def test_old_android_does_not_gain_update_powers(chromium, mobile):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device(320))) as context:
        page = context.new_page()
        preload(page, {"shell": "android", "os": "android", "version": "0.1.1"})
        signed_in(page, base, ctx)
        ready(page)
        page.locator(MENU).click()
        page.locator("[data-mobile-settings]").click()
        section = page.locator('[data-pref="mobile"]')
        expect(section).to_contain_text("Check updates in Android options")
        expect(section.locator("[data-android-check]")).to_have_count(0)
        page.evaluate("report", {**ANDROID, "update": {"state": "downloading", "percent": 5,
                                                      "version": "0.1.41", "error": "private/detail"}})
        expect(section).to_contain_text("5%")
        assert "private/detail" not in section.inner_text()
        assert_fits(page, 320)
        assert page.evaluate("sent.every(m=>['hello','look','viewing'].includes(m.do))")


def test_installed_web_app_has_offline_recovery_without_cached_chat(chromium, mobile):  # noqa: F811
    base, ctx, _ = mobile
    browser, expect = chromium
    with closing(browser.new_context(**device())) as context:
        page = context.new_page()
        signed_in(page, base, ctx)
        ready(page)
        page.locator(MENU).click()
        expect(page.locator("[data-android-options]")).to_have_count(0)
        page.locator("[data-mobile-settings]").click()
        section = page.locator('[data-pref="mobile"]')
        expect(section).to_contain_text("Connected")
        expect(section.locator("[data-android-check]")).to_have_count(0)
        context.set_offline(True)
        page.goto(base + "/pilot/?thread=pilot-a")
        expect(page.locator("#retry")).to_be_visible()
        assert "All 160 maps passed" not in page.locator("body").inner_text()
        assert page.evaluate("caches.keys()") == []
        context.set_offline(False)
        expect(page.locator(".timeline")).to_contain_text("All 160 maps passed")
