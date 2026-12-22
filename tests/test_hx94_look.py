"""HX-94: what was still smaller than in the other app: headings that stand out, files named in an
answer with their picture, and back and forward where Huo has a window of its own."""
from __future__ import annotations

import os
import re

import pytest

from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx95_update_browser import SHELL

ANSWER = """# One
## Two
### Three
#### Four

It is in `src/main.py:3`, its picture is `docs/plan.png`, all under `src/`, and `code` is only code.
"""


def _look(page, name):
    folder = os.environ.get("HUO_SHOTS", "")
    if folder:
        page.screenshot(path=os.path.join(folder, f"{name}.png"))


@browser_only
@pytest.mark.parametrize(("width", "mode"), [(1440, "light"), (390, "dark")])
def test_headings_stand_out_and_files_have_their_picture(chromium, huo, width, mode):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    for name in ("src/main.py", "docs/plan.png"):
        (chat.folder / name).parent.mkdir(parents=True, exist_ok=True)
        (chat.folder / name).write_bytes(b"x\n" * 9)
    history = app.state.ctx.chat_history
    history.append_message(chat._thread_id, "user", "Where is it?")
    history.append_message(chat._thread_id, "assistant", ANSWER)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820}, color_scheme=mode)
        page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
        answer = page.locator(".msg-assistant .msg-body").last
        named = answer.locator(".is-said-file")
        expect(named).to_have_count(3)
        sizes = answer.evaluate("e => ['h3', 'h4', 'h5', 'h6', 'p'].map(tag => parseFloat(getComputedStyle(e.querySelector(tag)).fontSize))")
        assert sizes[0] > sizes[1] > sizes[2] > sizes[3] and sizes[3] == sizes[4]
        assert named.all_inner_texts() == ["src/main.py:3", "docs/plan.png", "src/"]
        shapes = page.evaluate("['file', 'image', 'folder'].map(name => HuoIcon.el(name).innerHTML)")
        assert named.evaluate_all("all => all.map(e => [...e.querySelectorAll('svg')].map(s => s.innerHTML))") == [[one] for one in shapes]
        # The colour of a link and the letter of the text; what is only code keeps its box.
        assert answer.evaluate("""e => { const of = q => getComputedStyle(e.querySelector(q)), file = of('.is-said-file'), text = of('p'), code = of('code:not(.is-said-file)');
          return [file.fontFamily === text.fontFamily, file.fontSize === text.fontSize, file.color !== text.color, file.backgroundColor === 'rgba(0, 0, 0, 0)', code.backgroundColor !== file.backgroundColor]; }""") == [True] * 5
        # Wherever the line ends, the picture goes with the name.
        assert named.evaluate_all("all => all.every(e => { const a = e.querySelector('svg').getBoundingClientRect(), b = e.getClientRects()[0]; return a.top >= b.top - 2 && a.bottom <= b.bottom + 2 && a.left >= b.left - 1; })")
        _look(page, f"answer-{width}")
        page.close()


@browser_only
def test_back_and_forward_only_in_a_window_of_its_own(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 820})
        page.goto(base + "/tasks")
        expect(page.locator(".side-top .side-toggle")).to_be_visible()
        expect(page.locator(".lk-steps")).to_be_hidden()                       # a browser has its own
        page.add_init_script(SHELL)
        page.goto(base + "/chat?agent=claude-code")
        page.evaluate("HuoShell.tell({ state: 'current' })")
        expect(page.locator(".lk-steps [data-past]")).to_have_count(2)
        _look(page, "steps-chat")
        page.locator('.lk-steps [data-past="back"]').click()
        expect(page).to_have_url(re.compile("/tasks$"))
        page.evaluate("HuoShell.tell({ state: 'current' })")
        _look(page, "steps-tasks")
        page.locator('.lk-steps [data-past="forward"]').focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile("/chat"))
        # Folded to its icons, the list still has them.
        page.goto(base + "/tasks")
        page.evaluate("HuoShell.tell({ state: 'current' })")
        page.locator(".side-toggle").click()
        expect(page.locator('.lk-steps [data-past="back"]')).to_be_in_viewport(ratio=1)
        middle = page.locator(".sidebar").evaluate("""e => [...e.querySelectorAll('.side-top .mark, .side-foot .icon')].filter(i => i.checkVisibility()).map(i => i.getBoundingClientRect()).map(b => Math.round(b.left + b.width / 2))""")
        assert len(middle) >= 3 and max(middle) - min(middle) <= 1                     # one under the other
        _look(page, "steps-folded")
        # A telephone has its own gesture.
        page.evaluate("HuoShell.run({ data: JSON.stringify({ shell: 'android', version: '1', os: 'android', update: {} }) })")
        expect(page.locator(".lk-steps")).to_be_hidden()
        page.close()
