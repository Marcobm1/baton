"""TL-02: chat Markdown in a real browser (no server): list numbers survive a code block,
nested bullets nest, bare https links link (javascript: never does), long code folds and the
Wrap switch is remembered."""

from pathlib import Path

from test_chat_browser import chromium as chromium

STATIC = Path(__file__).parents[1] / "baton" / "static"


def _page(chromium):
    browser, expect = chromium
    page = browser.new_page(viewport={"width": 800, "height": 900})
    page.set_content('<div class="msg-body" id="out"></div>')
    page.add_style_tag(path=str(STATIC / "chat.css"))
    page.add_style_tag(path=str(STATIC / "answer.css"))
    page.add_script_tag(path=str(STATIC / "chat-common.js"))
    page.evaluate("src => document.getElementById('out').innerHTML = BatonChat.md(src)", "")
    return page, expect


def _render(page, src):
    page.evaluate("src => { document.getElementById('out').innerHTML = BatonChat.md(src); }", src)
    return page.locator("#out")


def test_lists_numbers_and_nesting(chromium):
    page, expect = _page(chromium)
    try:
        out = _render(page, "1. a\n\n```sh\nls\n```\n\n2. b")
        expect(out.locator("ol")).to_have_count(2)
        assert out.locator("ol").nth(0).get_attribute("start") is None
        expect(out.locator("ol").nth(1)).to_have_attribute("start", "2")

        out = _render(page, "- one\n  - inner\n  - inner two\n- two")
        expect(out.locator(":scope > ul > li")).to_have_count(2)
        expect(out.locator(":scope > ul > li > ul > li")).to_have_count(2)
        expect(out.locator(":scope > ul > li").nth(0).locator("ul")).to_contain_text("inner two")

        # A loose list (blank lines and an indented detail) stays one list.
        out = _render(page, "1. Step\n\n   detail\n\n2. Next\n\nAfter.")
        expect(out.locator("ol")).to_have_count(1)
        expect(out.locator("ol > li")).to_have_count(2)
        expect(out.locator("ol > li").nth(0)).to_contain_text("detail")
        expect(out.locator("p")).to_have_text("After.")
    finally:
        page.close()


def test_bare_links_and_no_script(chromium):
    page, expect = _page(chromium)
    try:
        out = _render(page, "See https://example.com/a_(b)?x=1&y=2. Or [doc](https://example.org/d) "
                            "and (https://example.net/p). Not javascript:alert(1) nor [x](javascript:alert(1)) "
                            "nor <a href=\"javascript:alert(2)\">raw</a>.")
        hrefs = out.locator("a").evaluate_all("as => as.map(a => [a.getAttribute('href'), a.textContent, a.rel])")
        assert hrefs == [
            ["https://example.com/a_(b)?x=1&y=2", "https://example.com/a_(b)?x=1&y=2", "noopener noreferrer"],
            ["https://example.org/d", "doc", "noopener noreferrer"],
            ["https://example.net/p", "https://example.net/p", "noopener noreferrer"],
        ]
        expect(out).to_contain_text('<a href="javascript:alert(2)">raw</a>')
        assert out.locator("[href^='javascript']").count() == 0
    finally:
        page.close()


def test_long_code_folds_and_wrap_is_remembered(chromium):
    page, expect = _page(chromium)
    try:
        long_code = "\n".join(f"line {n}" for n in range(1, 41))
        out = _render(page, f"```py\n{long_code}\n```\n\n```\nshort\n```")
        blocks = out.locator(".code-block")
        expect(blocks.nth(0)).to_have_class("code-block is-folded")
        expect(blocks.nth(1)).to_have_class("code-block")
        more = blocks.nth(0).locator("[data-code-more]")
        expect(more).to_contain_text("40")
        folded = blocks.nth(0).locator("pre").evaluate("pre => pre.clientHeight < pre.scrollHeight")
        assert folded
        more.click()
        expect(blocks.nth(0)).not_to_have_class("is-folded")
        # A re-render (a streamed token) keeps the block open.
        out = _render(page, f"```py\n{long_code}\n```\n\nmore text")
        expect(out.locator(".code-block")).to_have_class("code-block")

        wrap = out.locator("[data-code-wrap]")
        expect(wrap).to_have_attribute("aria-pressed", "false")
        wrap.click()
        expect(out.locator(".code-block")).to_have_class("code-block is-wrap")
        out = _render(page, "```\nshort\n```")
        expect(out.locator(".code-block")).to_have_class("code-block is-wrap")
        expect(out.locator("[data-code-wrap]")).to_have_attribute("aria-pressed", "true")
    finally:
        page.close()
