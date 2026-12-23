"""HX-16: a long chat does not draw again what did not change."""

from __future__ import annotations

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401


def test_a_diff_keeps_its_lines_with_the_equal_ends_left_out(chromium, server):  # noqa: F811
    """Against rebuilding both texts: whatever is trimmed, the old and the new come back whole."""
    browser, _expect = chromium
    page = browser.new_page()
    try:
        assert page.goto(server[0] + "/chat?agent=codex").ok
        bad = page.evaluate("""() => {
            const D = BatonChat.diffLines, bad = [];
            let seed = 7; const rnd = n => (seed = (seed * 48271) % 2147483647) % n;
            const text = () => Array.from({length: rnd(9)}, () => 'abc'[rnd(3)]).join('\\n');
            for (let i = 0; i < 3000; i++) {
                const a = text(), b = text(), rows = D(a, b);
                const side = s => rows.filter(r => r[0] !== s).map(r => r[1]).join('\\n');
                if (a !== '' && (side('+') !== a || side('-') !== b)) bad.push([a, b]);
            }
            return bad.slice(0, 3);
        }""")
        assert bad == []
        # A change in the middle of a big file is two rows, and quick: no table of 4,000 x 4,000.
        rows, ms = page.evaluate("""() => {
            const a = Array.from({length: 4000}, (_, i) => 'line ' + i), b = a.slice(); b[2000] = 'other';
            const t = performance.now(), rows = BatonChat.diffLines(a.join('\\n'), b.join('\\n'));
            return [rows.filter(r => r[0] !== ' '), performance.now() - t];
        }""")
        assert rows == [["-", "line 2000"], ["+", "other"]] and ms < 500
        assert page.evaluate("BatonChat.diffLines('', 'x')") == [["+", "x"]]
    finally:
        page.close()


def test_the_list_keeps_its_rows_and_the_focus_when_nothing_changed(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    for name in ("Uno", "Dos"):
        history.create_thread(agent="codex", folder_key="scratch", title=name)
    page = browser.new_page(viewport={"width": 1280, "height": 760})
    try:
        assert page.goto(base + "/chat?agent=codex").ok
        rows = page.locator(".thread-item")
        expect(rows).to_have_count(2)
        page.wait_for_timeout(300)
        refresh = ("async () => { const done = new Promise(r => { const f = window.fetch; window.fetch = (...a) => f(...a)"
                   ".then(x => { setTimeout(r, 80); window.fetch = f; return x; }); });"
                   " document.dispatchEvent(new CustomEvent('baton-threads-changed')); await done; }")
        page.evaluate(refresh)                       # the first answer also brings the totals
        rows.first.evaluate("e => { e.dataset.same = '1'; }")
        page.locator(".thread-link").first.focus()
        page.evaluate(refresh)
        assert page.locator(".thread-item[data-same]").count() == 1
        expect(page.locator(".thread-link").first).to_be_focused()
        history.create_thread(agent="codex", folder_key="scratch", title="Tres")
        page.evaluate(refresh)
        expect(rows).to_have_count(3)
    finally:
        page.close()


def test_a_long_chat_opens_at_the_end_and_nothing_is_cut(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", folder_key="scratch", title="Larga")["id"]
    for n in range(60):
        history.append_message(tid, "user", f"pregunta {n}")
        history.append_message(tid, "assistant", f"respuesta {n}\n\n" + "un texto cualquiera " * 60)
    page = browser.new_page(viewport={"width": 390, "height": 760})
    try:
        assert page.goto(f"{base}/chat?agent=codex&thread={tid}").ok
        last = page.locator(".msg-assistant").last
        expect(last.locator("[data-msg-copy]")).to_be_in_viewport()
        box = page.locator(".chat-scroll")
        assert box.evaluate("e => e.scrollHeight - e.scrollTop - e.clientHeight") < 40
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # The text of an answer still lines up with the column.
        left = page.locator(".chat-log").evaluate("e => e.getBoundingClientRect().left")
        assert abs(last.locator(".msg-body").evaluate("e => e.getBoundingClientRect().left") - left) < 1.5
        # Going up settles the heights without losing the place.
        first = page.locator(".msg-user").first
        first.scroll_into_view_if_needed()
        expect(first).to_be_in_viewport()
    finally:
        page.close()
