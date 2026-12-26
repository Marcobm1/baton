"""HX-82: what changes on a phone: a message sent when the connection is back, a row moved with a finger, the screen and the buzz."""

from __future__ import annotations

import pytest

from baton.routes import once
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only, server  # noqa: F401
from test_hx25_composer_menu import _start as _begin, _say as _tell, huo  # noqa: F401


def test_the_same_message_sent_again_is_one(huo):  # noqa: F811
    app, client, headers = huo
    chats, history = app.state.agent_chats, app.state.ctx.chat_history
    cid = _begin(huo, "claude-code")
    tid = chats.get(cid)._thread_id
    post = lambda **body: client.post(f"/api/agents/{cid}/prompt", headers=headers, json=body)  # noqa: E731
    mark, other = "a" * 24, "b" * 24
    assert "again" not in post(text="uno", once=mark).json()
    again = post(text="uno", once=mark)
    assert again.status_code == 202 and again.json()["again"] is True
    said = lambda: [m["content"] for m in history.get_thread(tid)["messages"] if m["role"] == "user"]  # noqa: E731
    from test_agents_phase2 import _wait
    _wait(lambda: not chats.get(cid).busy)
    assert post(text="dos", once=other).status_code == 202
    _wait(lambda: not chats.get(cid).busy)
    client.get(f"/api/chat-threads/{tid}")
    assert said() == ["uno", "dos"]
    # A refused one was not said: with the same mark it can still go.
    third = "c" * 24
    assert post(text="", once=third).status_code == 400 and "again" not in post(text="tres", once=third).json()
    assert once.message_key("t", "short") == "" == once.message_key("t", None) and once.message_key("t", mark) != once.message_key("u", mark)


@pytest.fixture
def phone(chromium, huo):  # noqa: F811
    """A phone with a conversation open, and the network in the hand of the test."""
    browser, expect = chromium
    app = huo[0]
    cid = _begin(huo, "claude-code")
    _tell(huo, cid, "hola")
    tid = app.state.agent_chats.get(cid)._thread_id
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": 390, "height": 820}, has_touch=True, is_mobile=True)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.faults = []
        page.on("pageerror", lambda e: page.faults.append(str(e)))
        page.add_init_script("window.buzzed = []; navigator.vibrate = p => buzzed.push(p); window.held = [];"
                             "Object.defineProperty(navigator, 'wakeLock', {value: {request: async () => { held.push('on'); const l = new EventTarget(); l.release = async () => { held.push('off'); }; return l; }}});")
        page.goto(f"{base}/chat?agent=claude-code&thread={tid}")
        expect(page.locator(".msg-assistant")).to_have_count(1)
        yield page, context, expect, app, tid
        context.close()


def _users(app, tid):
    return [m["content"] for m in app.state.ctx.chat_history.get_thread(tid)["messages"] if m["role"] == "user"]


@browser_only
def test_a_message_waits_for_the_connection(phone):
    page, context, expect, app, tid = phone
    box, bar = page.locator("[data-text]"), page.locator(".outbox-bar")
    context.set_offline(True)
    box.fill("desde el tren")
    page.locator("[data-send]").click()
    expect(bar).to_contain_text("goes by itself")
    expect(box).to_have_value("desde el tren")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and _users(app, tid) == ["hola"]
    context.set_offline(False)
    expect(bar).to_have_count(0)
    expect(page.locator(".msg-user")).to_have_count(2)
    expect(page.locator(".msg-assistant")).to_have_count(2)
    expect(box).to_have_value("")
    assert _users(app, tid) == ["hola", "desde el tren"] and page.evaluate("localStorage['huo-outbox']") == "{}" and page.faults == []


@browser_only
def test_one_that_arrived_and_whose_answer_was_lost_is_not_said_twice(phone):
    page, _context, expect, app, tid = phone
    lost = []

    def drop(route):
        if lost:
            route.continue_()
            return
        lost.append(route.fetch().status)              # Huo took it, and the phone never knew
        route.abort("connectionreset")
    page.route("**/prompt", drop)
    page.locator("[data-text]").fill("una vez")
    page.locator("[data-send]").click()
    expect(page.locator(".outbox-bar")).to_be_visible()
    expect(page.locator(".outbox-bar")).to_have_count(0)
    expect(page.locator(".msg-assistant")).to_have_count(2)
    assert lost == [202] and _users(app, tid) == ["hola", "una vez"] and page.faults == []


@browser_only
def test_he_can_leave_it_and_it_waits_when_the_page_is_opened_again(phone):
    page, context, expect, app, tid = phone
    box, bar, send = page.locator("[data-text]"), page.locator(".outbox-bar"), page.locator("[data-send]")
    context.set_offline(True)
    box.fill("mejor no")
    send.click()
    bar.get_by_role("button", name="Leave it here").click()
    context.set_offline(False)
    page.wait_for_timeout(2500)
    expect(bar).to_have_count(0)
    expect(box).to_have_value("mejor no")                       # a draft again
    assert _users(app, tid) == ["hola"]
    context.set_offline(True)
    box.fill("al volver")
    send.click()
    expect(bar).to_be_visible()
    page.wait_for_timeout(500)
    # Refused while the page opens: it is kept, and goes from there.
    page.route("**/healthz", lambda route: route.abort())
    context.set_offline(False)
    page.reload()
    expect(bar).to_be_visible()
    page.unroute("**/healthz")
    bar.get_by_role("button", name="Try now").click()
    expect(page.locator(".msg-user")).to_have_count(2)
    # An error of Huo's own is said, and nothing is tried again.
    page.route("**/prompt", lambda route: route.fulfill(status=409, headers={"x-huo": "1"}, content_type="application/json", body='{"detail": "no puede ser"}'))
    expect(page.locator(".msg-assistant")).to_have_count(2)
    box.fill("otra")
    send.click()
    expect(page.locator("[data-log]")).to_contain_text("no puede ser")
    expect(bar).to_have_count(0)
    assert page.faults == []


def _swipe(page, row, by, up=True):
    page.evaluate("""([row, by, up]) => { const el = document.querySelectorAll('.thread-item')[row], link = el.querySelector('.thread-link'), r = link.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
        const say = (type, at, on = link) => on.dispatchEvent(new PointerEvent(type, {pointerId: 5, pointerType: 'touch', isPrimary: true, clientX: at, clientY: y, bubbles: true}));
        say('pointerdown', x); for (let n = 1; n <= 10; n++) say('pointermove', x + by * n / 10, window); if (up) say('pointerup', x + by, window); }""", [row, by, up])


@browser_only
def test_a_row_is_archived_or_pinned_with_a_finger(phone):
    page, _context, expect, app, tid = phone
    history = app.state.ctx.chat_history
    for n in range(3):
        one = history.create_thread(agent="claude-code", model="claude-sonnet-4-6", effort="low", folder_key="scratch", title=f"Otra {n}")["id"]
        history.append_message(one, "user", "x")
    page.reload()
    page.locator(".sidebar-toggle, [data-sidebar-open]").first.click()
    rows = page.locator(".thread-item")
    expect(rows).to_have_count(4)
    page.wait_for_function("document.querySelector('.thread-item').getBoundingClientRect().left >= 0")       # the drawer has come in
    foot = page.locator(".lk-foot")
    assert foot.evaluate("f => f.scrollWidth <= f.clientWidth && f.lastElementChild.getBoundingClientRect().right <= f.getBoundingClientRect().right")
    first = rows.first.locator(".thread-title").inner_text()
    # While it moves, the row keeps its place and its height, and what it will do is inside it.
    tall = rows.first.bounding_box()["height"]
    _swipe(page, 0, -120, up=False)
    under, row = page.locator(".thread-swipe").bounding_box(), rows.first.bounding_box()
    assert abs(row["height"] - tall) < 1 and under["y"] > row["y"] - 1 and under["height"] < tall + 1 and under["width"] < row["width"] + 1
    # The list changes meanwhile: his row stays under his finger, and what is new comes when it is back.
    late = history.create_thread(agent="claude-code", model="claude-sonnet-4-6", effort="low", folder_key="scratch", title="Nueva")["id"]
    history.append_message(late, "user", "x")
    with page.expect_response("**/api/chat-threads?*"):
        page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
    page.evaluate("new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    expect(page.locator(".thread-swipe")).to_have_count(1)
    page.evaluate("dispatchEvent(new PointerEvent('pointercancel', {pointerId: 5}))")
    expect(page.locator(".thread-swipe")).to_have_count(0)
    expect(rows).to_have_count(5)
    history.delete_thread(late)
    page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
    expect(rows).to_have_count(4)
    _swipe(page, 0, -40)                                        # not far enough
    page.wait_for_timeout(300)
    expect(rows).to_have_count(4)
    _swipe(page, 0, -150)
    expect(rows).to_have_count(3)
    assert len(history.list_threads(archived=True)) == 1 and history.list_threads(archived=True)[0]["title"] == first
    expect(page.locator(".notify")).to_contain_text("archived")
    second = rows.nth(1).locator(".thread-title").inner_text()
    _swipe(page, 1, 150)
    expect(page.locator(".thread-group").first).to_contain_text("Pinned")
    assert [t["title"] for t in history.list_threads() if t["pinned"]] == [second]
    expect(page.locator(".thread-swipe")).to_have_count(0)
    assert page.evaluate("buzzed.filter(p => p === 10).length") in (0, 3) and page.faults == []        # nothing before his first touch


@browser_only
@pytest.mark.parametrize("ends", ["after his message is taken", "while his message goes"])
def test_a_message_sent_while_the_page_is_still_opening_gets_its_answer(phone, ends):
    """The stream of a page that opens ends at once if nothing runs. That end can cross his message on the way."""
    page, context, expect, app, tid = phone
    streams, posts = [], []
    page.route("**/api/agents/*/events?*", lambda route: route.continue_() if streams else streams.append(route))
    page.route("**/api/agents/*/prompt", lambda route: posts.append(route))
    page.add_init_script("window.turns = []; document.addEventListener('huo:busy', e => turns.push(e.detail));")
    end = lambda: streams[0].fulfill(content_type="text/event-stream", body="event: idle\ndata: {}\n\n")  # noqa: E731
    with page.expect_request("**/api/agents/*/events?*"):
        page.reload()
    expect(page.locator(".msg-assistant")).to_have_count(1)
    page.locator("[data-text]").fill("uno")
    with page.expect_request("**/api/agents/*/prompt"):
        page.locator("[data-send]").tap()
    if ends.startswith("while"):
        end()
        page.wait_for_function("turns.join() === 'true,false'")
    posts[0].continue_()
    expect(page.locator("[data-text]")).to_have_value("")       # taken
    if ends.startswith("after"):
        end()
    expect(page.locator(".msg-assistant")).to_have_count(2)
    page.wait_for_function("turns.at(-1) === false")            # and it is over
    assert page.evaluate("turns.join()") == ("true,false,true,false" if ends.startswith("while") else "true,false")
    assert _users(app, tid) == ["hola", "uno"] and page.faults == []


@browser_only
@pytest.mark.parametrize("reply_first", [False, True])
def test_a_list_activity_check_only_wakes_the_phone_if_still_current(phone, reply_first):
    page, _context, expect, app, tid = phone
    # The conversation list saw a busy agent. Hold its status check and let the next reply overtake it.
    page.evaluate("""tid => {
        window.turns = [];
        document.addEventListener('huo:busy', e => turns.push(e.detail));
        const request = window.fetch;
        let reported = false;
        window.fetch = async (url, opts) => {
            if (!reported && String(url).startsWith('/api/chat-threads?')) {
                const state = await (await request(url, opts)).json();
                state.threads.find(t => t.id === tid).at_work = true;
                reported = true;
                return Response.json(state);
            }
            if (reported && /^\\/api\\/agents\\/[^/?]+$/.test(url) && !window.releaseBusy) {
                return new Promise(resolve => {
                    window.releaseBusy = () => resolve({ok: true, json: async () => ({busy: true})});
                });
            }
            return request(url, opts);
        };
        document.dispatchEvent(new Event('baton-threads-changed'));
    }""", tid)
    page.wait_for_function("typeof window.releaseBusy === 'function'")
    if reply_first:
        page.locator("[data-text]").fill("uno")
        page.locator("[data-send]").tap()
        expect(page.locator(".msg-assistant")).to_have_count(2)
        page.wait_for_function("turns.at(-1) === false")
    page.evaluate("() => new Promise(resolve => { releaseBusy(); requestAnimationFrame(() => resolve()); })")
    page.wait_for_function("turns.at(-1) === false")
    assert page.evaluate("turns.join()") == "true,false"
    assert _users(app, tid) == (["hola", "uno"] if reply_first else ["hola"]) and page.faults == []


@browser_only
def test_the_screen_and_the_buzz_are_of_this_device(phone):
    page, context, expect, _app, _tid = phone
    box, send = page.locator("[data-text]"), page.locator("[data-send]")
    box.tap()
    box.fill("uno")
    send.tap()
    expect(page.locator(".msg-assistant")).to_have_count(2)
    assert page.evaluate("held") == []                          # off until he asks for it
    page.evaluate("HuoNotices.away('asks'); HuoNotices.away('done')")
    assert page.evaluate("buzzed.slice(-2)") == [[24, 70, 24], 18]
    base = page.url.split("/chat")[0]
    chat = page.url
    page.goto(base + "/settings#look-awake")
    page.get_by_role("button", name="It stays on").click()
    page.locator("#look-buzz").get_by_role("button", name="No").click()
    assert page.evaluate("JSON.parse(localStorage['baton-type'])") == {"awake": "yes", "buzz": "no"}
    page.goto(chat)
    box.tap()
    box.fill("dos")
    send.tap()
    expect(page.locator(".msg-assistant")).to_have_count(3)
    page.wait_for_function("held.join() === 'on,off'")
    page.evaluate("HuoNotices.away('asks')")
    assert page.evaluate("buzzed") == [] and page.faults == []
