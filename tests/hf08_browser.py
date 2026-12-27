"""HF-08: exercise history against the read-only, synthetic profile."""

import pytest

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls, viewport  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401


def _row(page, key):
    return page.locator(f'[data-sidebar-row="pilot-{key}"]')


def _open(page, base, phone):
    page.goto(base + "#chat")
    composer(page).wait_for()
    if phone:
        page.get_by_role("button", name="Show conversations").tap()
    _row(page, "a").wait_for()


def _menu(page, label):
    page.get_by_role("button", name="Filter conversations").click()
    page.get_by_role("menuitem", name=label, exact=True).click()


def test_groups_compact_sections_and_search(controls):  # noqa: F811
    page, expect, base, phone = controls
    _open(page, base, phone)
    first = _row(page, "a")
    expect(first).to_have_css("height", "78px")
    expect(first.locator("[data-provider-mark=codex]")).to_be_visible()
    expect(_row(page, "b").locator("[data-provider-mark=claude-code]")).to_be_visible()
    gemini = _row(page, "empty").locator("[data-provider-mark=gemini]")
    expect(gemini).to_be_visible()
    assert gemini.evaluate("svg=>!['none','rgb(0, 0, 0)'].includes(getComputedStyle(svg).fill)")
    _menu(page, "Group by project")
    group = page.locator('[data-row-group="Atlas"]')
    group.press("Enter")
    expect(first).to_be_hidden()
    group.press("Space")
    _menu(page, "Compact rows")
    expect(first).to_have_css("height", "36px")
    _capture(page, "compact")
    _menu(page, "Detailed rows")
    _menu(page, "Saved groups")
    page.locator('[data-section="settled"]').click()
    expect(_row(page, "done")).to_be_visible()
    expect(page.locator('[data-row-group="Review"]')).to_be_visible()
    page.locator('[data-section="archived"]').click()
    expect(_row(page, "archive")).to_be_visible()
    page.locator('[data-section="active"]').click()
    search = page.get_by_role("searchbox")
    search.fill("focus")
    expect(first).to_contain_text("focus")
    search.fill("checksum")
    result = _row(page, "archive")
    expect(result).to_contain_text("Compare the checksum")
    expect(first).to_be_hidden()
    result.tap() if phone else result.press("Enter")
    expect(page.locator("h1")).to_have_text("Earlier design")
    expect(page.locator("article").last).to_contain_text("checksum")
    if phone:
        page.get_by_role("button", name="Show conversations").tap()
    search.fill("")
    expect(first).to_be_visible()
    expect(page.locator("h1")).to_have_text("Earlier design")


def test_bulk_triage_is_reversible_and_never_saved(controls):  # noqa: F811
    page, expect, base, phone = controls
    _open(page, base, phone)
    _menu(page, "Select conversations")
    for key in ["a", "b"]:
        row = _row(page, key)
        row.tap() if phone else row.press("Space")
        expect(row).to_have_attribute("aria-pressed", "true")
    page.locator(".triage [aria-haspopup=menu]").click()
    expect(page.get_by_text("Changes in this tab only", exact=True)).to_be_visible()
    page.get_by_role("menuitem", name="Snooze for 1 hour").click()
    expect(page.locator("[data-sidebar-row]")).to_have_count(1)
    expect(page.locator('[data-section="snoozed"]')).to_contain_text("2")
    page.get_by_role("button", name="Undo").click()
    expect(page.locator("[data-sidebar-row]")).to_have_count(3)
    _row(page, "b").focus()
    page.locator(".row-tools [aria-haspopup=menu]").nth(1).click()
    page.get_by_role("menuitem", name="Settle", exact=True).click()
    expect(page.locator('[data-section="settled"]')).to_contain_text("2")
    page.locator('[data-section="settled"]').click()
    expect(_row(page, "done")).to_be_visible()
    expect(_row(page, "b")).to_be_visible()
    assert "pilot-" not in page.evaluate("JSON.stringify(localStorage)+JSON.stringify(sessionStorage)")
    page.reload()
    if phone:
        page.get_by_role("button", name="Show conversations").tap()
    expect(_row(page, "b")).to_be_visible()
    expect(page.locator('[data-section="settled"]')).to_contain_text("1")


def test_preview_keyboard_or_touch(controls):  # noqa: F811
    page, expect, base, phone = controls
    _open(page, base, phone)
    if phone:
        page.locator(".row-tools [aria-haspopup=menu]").first.tap()
        page.get_by_role("menuitem", name="Preview").tap()
    else:
        page.get_by_role("button", name="Filter conversations").focus()
        page.keyboard.press("Tab")
        expect(_row(page, "a")).to_be_focused()
    preview = page.locator("[data-preview=pilot-a]")
    expect(preview).to_contain_text("Align the workspace")
    expect(preview).to_contain_text("layout")
    expect(preview).to_contain_text("Astra")
    _capture(page, "preview")
    page.keyboard.press("Escape")
    expect(preview).to_be_hidden()
    expect(_row(page, "a")).to_be_visible()
    if not phone:
        _row(page, "b").focus()
        expect(page.locator("[data-preview=pilot-b]")).to_be_visible()
        page.get_by_role("searchbox").focus()
        expect(page.locator("[data-preview]")).to_be_hidden()


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_one_live_change_keeps_sibling_identity_and_draft(controls):  # noqa: F811
    page, expect, base, phone = controls
    _open(page, base, phone)
    fill_draft(composer(page), "Unsaved")
    page.evaluate("""() => {
        window.original = [...document.querySelectorAll('[data-sidebar-row]')];
        window.touched = new Set();
        for (const row of original) new MutationObserver(()=>touched.add(row.dataset.sidebarRow))
            .observe(row,{subtree:true,attributes:true,childList:true,characterData:true});
    }""")

    def change(route):
        response = route.fetch()
        data = response.json()
        next(row for row in data["threads"] if row["id"] == "pilot-b")["state"] = "running"
        route.fulfill(json=data)

    page.route(base + "/api/chat-threads", change)
    _menu(page, "Refresh conversations")
    expect(_row(page, "b")).to_contain_text("Working")
    assert page.evaluate("original.every(row=>row.isConnected) && [...touched].join() === 'pilot-b'")
    expect_draft(composer(page), "Unsaved")


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_intent_and_popup_use_independent_clocks(controls):  # noqa: F811
    page, expect, base, phone = controls
    page.clock.install()
    _open(page, base, phone)
    page.clock.pause_at(page.evaluate("new Date(Date.now()+60_000).toISOString()"))
    page.clock.run_for(1000)
    page.evaluate("""() => {
        const original = window.fetch;
        window.hits = [];
        window.fetch = (url, options)=>{
            hits.push({url,signal:options.signal,time:performance.now()});
            return original(url,options);
        };
        window.entered = performance.now();
    }""")
    box = _row(page, "b").bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 40)
    page.clock.run_for(149)
    assert page.evaluate("hits.length") == 0
    page.clock.run_for(1)
    assert page.evaluate("hits.map(hit=>[hit.url,hit.time-entered])") == [["/api/chat-threads/pilot-b/card", 150]]
    page.clock.run_for(449)
    assert not page.locator("[data-preview]").count()
    page.clock.run_for(1)
    expect(page.locator("[data-preview=pilot-b]")).to_be_attached()
    page.mouse.move(600, 500)
    page.clock.run_for(500)
    assert page.evaluate("hits.length === 1 && hits[0].signal.aborted")
    expect(page.locator("[data-preview]")).to_be_hidden()
    # Escape cancels an unmounted popup and the timer that would begin its read.
    page.mouse.move(box["x"] + 20, box["y"] + 40)
    page.clock.run_for(100)
    page.keyboard.press("Escape")
    page.clock.run_for(700)
    assert page.evaluate("hits.length") == 1
    assert not page.locator("[data-preview]").count()
    page.mouse.move(600, 500)
    # Press, then click before release expires. The transcript must be read exactly once.
    page.mouse.move(box["x"] + 20, box["y"] + 40)
    page.mouse.down()
    assert page.evaluate("hits.at(-1).url") == "/api/chat-threads/pilot-b"
    page.mouse.up()
    page.clock.run_for(200)
    expect(page.locator("article")).to_have_count(2)
    assert page.evaluate("hits.length") == 2


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_fast_sweep_aborted_reads_and_error_recovery(controls):  # noqa: F811
    page, expect, base, _ = controls

    def many(route):
        data = route.fetch().json()
        source = data["threads"][0]
        data["threads"].extend({**source, "id": f"extra-{i}", "pinned": False} for i in range(37))
        route.fulfill(json=data)

    page.route(base + "/api/chat-threads", many)
    page.clock.install()
    page.goto(base)
    expect(page.locator("[data-sidebar-row]")).to_have_count(40)
    page.clock.pause_at(page.evaluate("new Date(Date.now()+10_000).toISOString()"))
    page.evaluate("""() => {
        window.calls = [];
        const original = window.fetch;
        window.fetch = (url, opts) => {
            calls.push([url,opts.signal]);
            if (url.endsWith("pilot-a/card")) return new Promise(resolve=>window.finishOld = resolve);
            if (url.endsWith("pilot-empty/card")) return Promise.resolve(new Response("",{status:503}));
            return original(url, opts);
        };
        const items=document.querySelectorAll("[data-sidebar-row]");
        window.move = (i,type)=>items[i].dispatchEvent(new PointerEvent(type,{
            bubbles:true,pointerType:'mouse',clientX:24,clientY:120
        }));
    }""")
    # Forty distinct rows, each under the intent threshold. Expect no request or response bytes.
    for index in range(40):
        page.evaluate("i=>{move(i,'pointerover');move(i,'pointermove')}", index)
        page.clock.run_for(50)
        page.evaluate("i=>move(i,'pointerout')", index)
    page.clock.run_for(1000)
    assert page.evaluate("calls.length") == 0
    assert not page.locator("[data-preview]").count()
    for key in ["a", "b"]:
        box = _row(page, key).bounding_box()
        page.mouse.move(box["x"] + 30, box["y"] + 40)
        page.clock.run_for(200)
    assert page.evaluate("calls.length === 2 && calls[0][1].aborted")
    page.evaluate("""() => finishOld(Response.json({said:{role:"user",text:"Obsolete"},pulls:[]}))""")
    page.clock.run_for(600)
    expect(page.locator("[data-preview=pilot-b]")).to_contain_text("unsent draft")
    expect(page.locator("[data-preview]")).not_to_contain_text("Obsolete")
    page.keyboard.press("Escape")
    page.clock.run_for(500)
    empty = _row(page, "empty").bounding_box()
    page.mouse.move(empty["x"] + 30, empty["y"] + 40)
    page.clock.run_for(800)
    expect(page.locator("[data-preview=pilot-empty]")).to_contain_text("Could not load preview.")
    # Browser scroll dispatch uses native rendering. Wait for the event before
    # advancing the simulated dismissal animation.
    assert page.locator(".rows").evaluate("el=>el.scrollHeight > el.clientHeight + 500")
    page.locator(".rows").evaluate("""el=>new Promise(resolve=>{
        el.addEventListener("scroll",()=>resolve(true),{once:true});
        el.scrollTop=500;
    })""")
    page.clock.run_for(500)
    expect(page.locator("[data-preview]")).to_be_hidden()
    assert page.evaluate("calls.length") == 3
    assert page.evaluate("calls.map(([url])=>url)").count("/api/chat-threads/pilot-b/card") == 1


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_archive_restore_pin_and_snooze_expiry(controls):  # noqa: F811
    page, expect, base, phone = controls
    page.clock.install()
    _open(page, base, phone)
    row = _row(page, "b")

    def action(name):
        row.hover()
        row.locator("..").get_by_role("button", name="Conversation actions").click()
        page.get_by_role("menuitem", name=name, exact=True).click()

    action("Pin")
    expect(row.locator(".lucide-pin")).to_be_attached()
    action("Archive")
    expect(row).to_be_hidden()
    page.locator('[data-section="archived"]').click()
    expect(_row(page, "archive")).to_be_visible()
    action("Return to active")
    page.locator('[data-section="active"]').click()
    action("Snooze for 1 hour")
    expect(row).to_be_hidden()
    page.clock.fast_forward(3_601_000)
    expect(row).to_be_visible()
    expect(page.locator('[data-section="snoozed"]')).to_be_hidden()


@pytest.mark.parametrize("viewport", [(1440, 900)])
def test_first_message_after_a_simulated_press(controls):  # noqa: F811
    """Same payload and clock. The control activates without a preceding pointerdown."""
    page, expect, base, _ = controls
    page.clock.install()
    page.goto(base)
    row = _row(page, "b")
    expect(row).to_be_visible()
    payload = page.request.get(base + "/api/chat-threads/pilot-b").body().decode("utf-8")
    page.clock.pause_at(page.evaluate("new Date(Date.now()+10_000).toISOString()"))
    page.evaluate("""body => {
        window.hits = [];
        window.fetch = url => new Promise(resolve=>{
            hits.push([url,performance.now(),new TextEncoder().encode(body).length]);
            setTimeout(()=>resolve(new Response(body)),180);
        });
    }""", payload)
    for pressed, wait in [(False, 180), (True, 100)]:
        page.evaluate("window.hits.length = 0")
        box = row.bounding_box()
        if pressed:
            page.mouse.move(box["x"] + 20, box["y"] + 40)
            page.mouse.down()
        page.clock.run_for(80)
        click = page.evaluate("performance.now()")
        if pressed:
            page.mouse.up()
        else:
            row.evaluate("el=>el.click()")
        expect(page.locator("h1")).to_have_text("Release notes")
        assert page.evaluate("hits") == [["/api/chat-threads/pilot-b", click - (80 if pressed else 0), len(payload.encode())]]
        page.clock.run_for(wait - 1)
        assert not page.locator("article").count()
        page.clock.run_for(1)
        expect(page.locator("article").first).to_contain_text("release notes")
        print(f"pointerdown={pressed}, {len(payload.encode())} bytes, first message after {wait} simulated ms")
        page.get_by_role("button", name="Back", exact=True).evaluate("el=>el.click()")
        expect(page.locator("h1")).to_have_text("Projects")
