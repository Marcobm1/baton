"""HF-11. Verify the pinned timeline with a disposable conversation and no external I/O."""

from contextlib import closing
import os
from pathlib import Path

import pytest

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401

_FIRST = "Where did we put the amber lighthouse?"
_SECOND = "The opening illustration is on the first page of the atlas."
_FIND = "Find in conversation"
_VOICES = """
  window.copied = '';
  Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.copied=text}}});
  window.spoken = [];
  window.stopped = 0;
  window.local = true;
  window.SpeechSynthesisUtterance = class {constructor(text){ this.text=text; }};
  Object.defineProperty(window, 'speechSynthesis', {value:{
    getVoices:()=>[{lang:'en-US',localService:false,default:true},
                   ...(window.local ? [{lang:'en-GB',localService:true}] : [])],
    speak:u=>{window.current=u; window.spoken.push([u.text,u.voice.lang,u.voice.localService]);},
    cancel:()=>window.stopped++
  }});
"""


@pytest.fixture(params=[(390, 844), (1440, 900), (1920, 1032)], ids=["touch", "desktop", "wide"])
def viewport(request):
    return request.param


def _button(parent, text):
    return parent.get_by_role("button", name=text, exact=True)


def _click(button, phone):
    if phone:
        button.tap()
    else:
        button.click()


def _turn(page, key):
    return page.locator(f'article[data-message-id="{key}"]')


def _settle(page):
    # Rows are measured, repositioned and painted on separate animation frames.
    page.evaluate("""() => new Promise(resolve => requestAnimationFrame(() =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve()))))""")


def _at_end(page):
    page.wait_for_function("""() => {
        const e = document.querySelector('.timeline');
        return e && e.scrollTop>0 && Math.abs(e.scrollHeight-e.scrollTop-e.clientHeight)<=1;
    }""")


def _pages(page, base):
    urls = []
    allowed = [base + f"/api/chat-threads/pilot-a/messages?before={cursor}" for cursor in range(1201, 100, -100)]

    def read(route):
        if route.request.method != "GET" or route.request.url not in allowed:
            route.fallback()
            return
        urls.append(route.request.url)
        route.continue_()

    page.route(base + "/api/chat-threads/pilot-a/messages?*", read)
    return urls, allowed


def test_lazy_pages_and_unmounted_ranges(controls):  # noqa: F811
    page, expect, base, phone = controls
    requests, allowed = _pages(page, base)
    page.add_init_script(_VOICES)
    page.goto(base + "#chat")
    field = composer(page)
    fill_draft(field, "Remember this")
    area = page.locator(".timeline")
    view = page.locator(".conversation")
    _at_end(page)
    expect(view).to_have_attribute("data-loaded-count", "48")
    expect(view).to_have_attribute("data-message-count", "1248")
    expect(_turn(page, 1248)).to_be_in_viewport()
    expect(_turn(page, 1)).to_have_count(0)
    expect(view.locator(".turn-status")).to_contain_text("Waiting")
    assert not requests
    _capture(page, "latest")
    area.evaluate("e=>e.scrollTop=0")
    top = _turn(page, 1201)
    expect(top).to_be_in_viewport()
    _settle(page)
    assert not requests
    start = top.bounding_box()["y"]
    _click(_button(page, "Load earlier messages"), phone)
    expect(view).to_have_attribute("data-loaded-count", "148")
    expect(top).to_be_in_viewport()
    _settle(page)
    assert abs(top.bounding_box()["y"] - start) <= 1
    assert requests == allowed[:1]
    if phone:
        _button(page, _FIND).tap()
    else:
        area.press("Control+f")
    tools = page.locator("[data-timeline-tools]")
    search = tools.get_by_role("searchbox", name=_FIND)
    expect(search).to_be_focused()
    assert requests == allowed[:1]
    search.fill("amber lighthouse")
    expect(tools.locator(".find-count")).to_have_text("1/1")
    expect(view).to_have_attribute("data-loaded-count", "1248")
    assert requests == allowed
    match = _turn(page, 1).locator("mark")
    expect(match).to_be_in_viewport()
    expect(match).to_have_text("amber lighthouse")
    _capture(page, "found")
    search.fill("the coast remains clear")
    expect(tools.locator(".find-count")).to_have_text("1/150")
    search.press("Shift+Enter")
    expect(tools.locator(".find-count")).to_have_text("150/150")
    expect(_turn(page, 1196).locator("mark")).to_be_in_viewport()
    search.press("Enter")
    expect(_turn(page, 4).locator("mark")).to_be_in_viewport()
    search.fill("amber lighthouse")
    expect(match).to_be_in_viewport()
    _click(_button(tools, "Select messages"), phone)
    first = tools.get_by_role("spinbutton", name="First message")
    last = tools.get_by_role("spinbutton", name="Last message")
    expect(first).to_have_value("1")
    _settle(page)
    tools_box = tools.bounding_box()
    assert match.bounding_box()["y"] >= tools_box["y"] + tools_box["height"]
    last.fill("1248")
    _capture(page, "range")
    last.press("Enter")
    expect(_turn(page, 1248)).to_be_in_viewport()
    expect(_turn(page, 1)).to_have_count(0)
    assert page.locator("article").count() < 60
    _click(_button(tools, "Copy selection"), phone)
    expect(tools.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate("copied.startsWith(" + repr(_FIRST + "\n\n" + _SECOND) + ")")
    assert page.evaluate("copied.endsWith('Keep the other conversations reachable when a saved link is missing.')")
    assert page.evaluate("copied.includes('map 328') && copied.includes('map 525')")
    last.fill("2")
    _click(_button(tools, "Read selection aloud"), phone)
    assert page.evaluate("spoken") == [[_FIRST, "en-GB", True]]
    page.evaluate("current.onend()")
    assert page.evaluate("spoken[1]") == [_SECOND, "en-GB", True]
    search.press("Escape")
    expect(tools).to_have_count(0)
    assert page.evaluate("stopped") == 1
    expect_draft(field, "Remember this")
    assert requests == allowed


def test_late_image_resize_selection_and_jump(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")) as context:
        page = context.new_page()
        page.goto(origin + "#chat")
        _at_end(page)
        area = page.locator(".timeline")
        area.evaluate("e=>e.scrollTop=1400")
        expect(page.locator("[data-scroll-to-end]")).to_be_visible()
        _settle(page)
        area.evaluate("e=>e.scrollBy(0,200)")
        _settle(page)
        key, top = area.evaluate("""e=>{
            const y=e.getBoundingClientRect().top;
            const row=[...e.querySelectorAll("article")].find(r=>r.getBoundingClientRect().top>=y);
            return [Number(row.dataset.messageId),row.getBoundingClientRect().top];
        }""")
        saved = _turn(page, key)
        _turn(page, key - 2).locator(".body").evaluate("""e=>{
            const img = new Image();
            img.alt = "Late local illustration";
            img.height=147; img.width=50;
            e.append(img);
        }""")
        _settle(page)
        assert abs(saved.bounding_box()["y"]-top) <= 1
        for width in (960, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            _settle(page)
            assert abs(saved.bounding_box()["y"]-top) <= 1
        text = saved.locator(".body").evaluate("""e=>{
            const sel=getSelection(), range=document.createRange();
            range.selectNodeContents(e);
            sel.removeAllRanges();sel.addRange(range);
            return sel.toString();
        }""")
        _settle(page)
        area.evaluate("e=>e.scrollTop=0")
        expect(_turn(page, 1201)).to_be_in_viewport()
        expect(saved).to_be_attached()
        assert page.evaluate("getSelection().toString()") == text and text
        page.evaluate("getSelection().removeAllRanges()")
        page.locator("[data-scroll-to-end]").click()
        _at_end(page)
        expect(page.locator("[data-scroll-to-end]")).to_have_count(0)
        expect(_turn(page, 1248)).to_be_in_viewport()


def test_offline_small_screen_without_local_voice(chromium):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, locale="es-ES", viewport={"width": 320, "height": 700},
                                     is_mobile=True, has_touch=True)) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda r: errors.append(r.url) if r.url.split("#")[0] != sample else None)
        page.add_init_script(_VOICES + """
          window.local=false;
          localStorage.setItem('huo-client:appearance:v1',JSON.stringify({ui:'xl',contrast:'more'}));
        """)
        page.goto(sample + "#chat")
        _at_end(page)
        _button(page, "Buscar en esta conversación").tap()
        tools = page.locator("[data-timeline-tools]")
        tools.get_by_role("searchbox").fill("amber lighthouse")
        match = _turn(page, 1).locator("mark")
        expect(match).to_be_in_viewport()
        _button(tools, "Seleccionar mensajes").tap()
        _button(tools, "Todos los mensajes").tap()
        expect(tools.get_by_role("spinbutton").last).to_have_value("1216")
        _button(tools, "Copiar selección").tap()
        expect(tools.get_by_role("status")).to_have_text("Copiado")
        assert page.evaluate("copied.startsWith(" + repr(_FIRST) + ")")
        _button(tools, "Leer selección en voz alta").tap()
        expect(tools.get_by_role("status")).to_have_text("No hay ninguna voz local disponible.")
        _settle(page)
        assert not page.evaluate("spoken")
        assert tools.evaluate("e=>e.scrollWidth<=e.clientWidth")
        assert match.bounding_box()["y"] >= tools.bounding_box()["y"] + tools.bounding_box()["height"]
        _capture(page, "offline")
        assert not errors


def test_paging_failure_retry_and_thread_change(origin, chromium):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.add_init_script("""
          const get = window.fetch.bind(window);
          window.pages = [];
          window.fetch = async (url,options)=>{
            if (!url.includes('/messages?before=')) return get(url,options);
            pages.push(url);
            if (pages.length===1) return new Response(null,{status:503});
            const response = await get(url,options);
            if (pages.length===3) {
              await new Promise(resolve=>window.releasePage=resolve);
              window.cancelled=options.signal.aborted;
            }
            return response;
          };
        """)
        page.goto(origin + "#chat")
        _at_end(page)
        view = page.locator(".conversation")
        page.locator(".timeline").evaluate("e=>e.scrollTop=0")
        _button(page, "Load earlier messages").click()
        expect(view.get_by_role("alert")).to_have_text("Could not load earlier messages.")
        expect(view).to_have_attribute("data-loaded-count", "48")
        _button(page, "Retry").click()
        expect(view).to_have_attribute("data-loaded-count", "148")
        _button(page, _FIND).click()
        tools = page.locator("[data-timeline-tools]")
        tools.get_by_role("searchbox").fill("amber lighthouse")
        page.wait_for_function("()=>!!window.releasePage")
        page.locator('[data-sidebar-row="pilot-b"]').press("Enter")
        expect(view).to_have_attribute("data-loaded-count", "2")
        expect(tools).to_have_count(0)
        page.evaluate("releasePage()")
        page.wait_for_function("()=>window.cancelled")
        page.locator('[data-sidebar-row="pilot-a"]').press("Enter")
        expect(view).to_have_attribute("data-loaded-count", "148")
        expect(_turn(page, 1201)).to_be_in_viewport()
        assert page.evaluate("pages.map(p=>p.split('=')[1])") == ["1201", "1201", "1101"]
        assert not errors


# The Git strip adds a row below the composer. Keep the original desktop
# regression as well as a history shorter than two viewports.
@pytest.mark.parametrize("height", [900, 980])
def test_first_wheel_leaves_the_end_of_a_short_history(chromium, height):  # noqa: F811
    browser, expect = chromium
    sample = (Path(os.environ["HF04_DIST"]) / "Huo.html").resolve(strict=True).as_uri()
    with closing(browser.new_context(offline=True, viewport={"width": 1440, "height": height},
                                     locale="es-ES", reduced_motion="reduce")) as context:
        page = context.new_page()
        page.goto(sample + "#chat")
        _at_end(page)
        page.evaluate("document.fonts.ready")
        area = page.locator(".timeline")
        if height == 980:
            assert area.evaluate("e=>e.scrollHeight < 2 * e.clientHeight")
        page.mouse.move(800, 300)
        page.mouse.wheel(0, -3000)
        expect(page.locator("[data-scroll-to-end]")).to_be_visible()
        _settle(page)
        expect(page.locator("[data-load-older]")).to_be_in_viewport()
        assert area.evaluate("e=>e.scrollTop") == 0
        page.locator("[data-scroll-to-end]").click()
        _at_end(page)
        page.set_viewport_size({"width": 960, "height": height})
        _settle(page)
        _at_end(page)
