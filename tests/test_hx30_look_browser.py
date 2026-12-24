"""HX-30 in a real browser: the colours of code, the second set of colours, and a list whose
older chats wait behind their count."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from baton import db, pwa
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401
from design_tokens import blocks

STATIC = Path(__file__).resolve().parents[1] / "baton" / "static"
CODE = {
    "python": "@app.get(\"/x\")\ndef f(a: int) -> Path:\n    '''doc # no'''\n    return Foo(a, 3.5)  # <b>hi</b>\n",
    "json": '{"a": [1, true, "x & y"], "b": null}',
    "yaml": "name: x # c\n- run: echo hi\n",
    "bash": "# c\ngit commit -m \"x\" $HOME --all\n",
    "html": "<a href=\"x\">hi</a><!-- c --><script>alert(1)</script>",
    "ts": "const x: number = `a${1}` // c\n",
    "sql": "SELECT count(*) FROM t -- c\n",
    "brainfuck": "+[->+<] <script>",
}


def test_code_gets_colours_and_loses_nothing(chromium):  # noqa: F811
    browser, _expect = chromium
    page = browser.new_page()
    try:
        page.set_content("<pre id='out'></pre>")
        page.add_script_tag(path=str(STATIC / "code-colour.js"))
        for lang, code in CODE.items():
            text, tags, kinds = page.evaluate("""([code, lang]) => {
              const out = document.getElementById('out');
              out.innerHTML = HuoCode.paint(code, lang);
              return [out.textContent, [...out.querySelectorAll('*')].map(e => e.tagName),
                      [...new Set([...out.children].map(e => e.className))].sort()];
            }""", [code, lang])
            assert text == code and set(tags) <= {"SPAN"}, lang
            assert bool(kinds) == (lang != "brainfuck"), lang
        kinds = page.evaluate("code => HuoCode.paint(code, 'json')", CODE["json"])
        assert '<span class="ck-key">&quot;a&quot;</span>' in kinds and '<span class="ck-word">true</span>' in kinds
        # Text made to make a careless pattern crawl.
        slow = page.evaluate("""() => {
          const start = performance.now();
          for (const [bit, lang] of [['a"', 'py'], ['/*', 'js'], ["'''", 'py'], ['  ', 'yaml'], ['a:', 'css'], ['"\\\\', 'json'], ['--', 'css']])
            HuoCode.paint(bit.repeat(Math.floor(19000 / bit.length)), lang);
          return performance.now() - start;
        }""")
        assert slow < 3000
    finally:
        page.close()


def test_black_and_white_is_one_press_and_stays(chromium, server):  # noqa: F811
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 1280, "height": 800}, color_scheme="dark")
    page = context.new_page()
    ground = "() => getComputedStyle(document.body).backgroundColor"
    bar = "() => document.querySelector('meta[name=theme-color][media=all], meta[name=theme-color][media*=dark]').content"
    try:
        page.goto(server[0] + "/chat?agent=codex")
        before = page.evaluate(ground)
        button, more = page.locator("[data-look-toggle]:visible"), page.locator('[popovertarget="rail-more"]')
        more.click()                                          # HX-126: in "More", on the rail
        button.click()
        assert page.evaluate(ground) == "rgb(0, 0, 0)" != before
        page.reload()
        assert page.evaluate(ground) == "rgb(0, 0, 0)"
        assert page.evaluate(bar).upper() == blocks()["mono-dark"]["bar"]
        page.goto(server[0] + "/tasks")                       # every page, not only the chat
        assert page.evaluate(ground) == "rgb(0, 0, 0)"
        seen = []
        more.click()
        for _ in range(3):                                    # HX-93: two sets more, and back to Huo's
            page.locator("[data-look-toggle]:visible").click()
            seen.append(page.evaluate(ground))
        assert len({*seen, "rgb(0, 0, 0)"}) == 4 and seen[-1] == before
        assert page.evaluate(bar).upper() == pwa.theme_colours()["dark"].upper()
        page.reload()
        expect(page.locator("html")).not_to_have_attribute("data-look", "mono")
    finally:
        context.close()


@pytest.mark.parametrize("width", [390, 1280])
def test_older_chats_wait_behind_their_count(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    old = [history.create_thread(agent="codex", folder_key="one/demo", folder_label="one/demo", title=f"Old {i}")["id"] for i in range(7)]
    history.create_thread(agent="codex", folder_key="one/demo", folder_label="one/demo", title="Today")
    with db.connect(history.data_dir) as conn:
        for tid in old:
            conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (time.time() - 5 * 86400, tid))
    context = browser.new_context(viewport={"width": width, "height": 800})
    page = context.new_page()
    try:
        page.goto(base + "/chat?agent=codex")
        rows = page.locator(".thread-item:visible")
        fold = page.locator('.thread-group[data-group="earlier"] button')
        if width < 960:
            page.locator(".sidebar-toggle").click()
        expect(rows).to_have_count(1)
        expect(fold).to_contain_text("7")
        fold.click()
        expect(rows).to_have_count(8)
        page.reload()
        if width < 960:
            page.locator(".sidebar-toggle").click()
        expect(rows).to_have_count(8)                         # it remembers
        page.locator('.thread-group[data-group="earlier"] button').click()
        page.locator("[data-thread-search]").fill("Old 3")    # a search looks everywhere
        expect(rows).to_have_count(1)
        # The open chat is always in sight.
        page.goto(f"{base}/chat?agent=codex&thread={old[2]}")
        if width < 960:
            page.locator(".sidebar-toggle").click()
        expect(rows).to_have_count(2)
    finally:
        context.close()
