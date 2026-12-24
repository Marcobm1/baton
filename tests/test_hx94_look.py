"""HX-94: what was still smaller than in the other app: headings that stand out, files named in an
answer with their picture, and back and forward where Huo has a window of its own."""
from __future__ import annotations

import os
import re
import time

import pytest

from baton.task_store import Task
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
        expect(page.locator(".rail [data-sidebar-toggle]")).to_be_visible()
        expect(page.locator(".lk-steps:visible")).to_have_count(0)             # a browser has its own
        page.add_init_script(SHELL)
        page.goto(base + "/chat?agent=claude-code")
        page.evaluate("HuoShell.tell({ state: 'current' })")
        expect(page.locator(".lk-steps [data-past]:visible")).to_have_count(2)
        _look(page, "steps-chat")
        page.locator('.lk-top [data-past="back"]').click()
        expect(page).to_have_url(re.compile("/tasks$"))
        page.evaluate("HuoShell.tell({ state: 'current' })")
        _look(page, "steps-tasks")
        page.locator('.lk-top [data-past="forward"]').focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile("/chat"))
        # With the list folded, the rail has them.
        page.goto(base + "/tasks")
        page.evaluate("HuoShell.tell({ state: 'current' })")
        page.locator(".rail [data-sidebar-toggle]").click()
        expect(page.locator('.lk-steps [data-past="back"]:visible')).to_be_in_viewport(ratio=1)
        middle = page.locator(".rail").evaluate("""e => [...e.querySelectorAll('.icon')].filter(i => i.checkVisibility()).map(i => i.getBoundingClientRect()).map(b => Math.round(b.left + b.width / 2))""")
        assert len(middle) >= 12 and max(middle) - min(middle) <= 1                     # one under the other
        _look(page, "steps-folded")
        # A telephone has its own gesture.
        page.evaluate("HuoShell.run({ data: JSON.stringify({ shell: 'android', version: '1', os: 'android', update: {} }) })")
        expect(page.locator(".lk-steps:visible")).to_have_count(0)
        page.close()


@browser_only
def test_on_a_phone_a_finger_finds_everything(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    now = time.time()
    app.state.ctx.store.save_many([
        Task(id="one", repo="me/demo", title="Failed task", details="d", agent="codex", where="local", created_at=now - 600, status="failed", message="Exit code 1.", finished_at=now - 60),
        Task(id="two", repo="me/demo", title="Done task", details="d", agent="claude-code", where="local", created_at=now - 900, status="done", merged=True,
             pr_url="https://github.com/me/demo/pull/1", finished_at=now - 300)])
    with chat_site(app) as base:
        page = browser.new_context(viewport={"width": 390, "height": 820}, has_touch=True, is_mobile=True).new_page()
        for path in ("/tasks", "/tasks/new", "/notes", "/ranking", "/settings", "/tasks/two", "/townhall"):
            page.goto(base + path)
            low = page.evaluate("""() => [...document.querySelectorAll('main .btn, main button[type="submit"], main .back-link, main details > summary, .mobile-top :is(a, button)')]
              .filter(e => e.checkVisibility({ visibilityProperty: true }) && e.getBoundingClientRect().height && e.getBoundingClientRect().height < 35.5).map(e => e.outerHTML.slice(0, 120))""")
            assert low == [], (path, low)
        # The row opens its task wherever it is pressed; the link in it still goes to its own place.
        page.goto(base + "/tasks")
        row = page.locator(".task-card", has_text="Done task")
        box = row.bounding_box()
        found = page.evaluate("([x, y]) => document.elementFromPoint(x, y).closest('a').getAttribute('href')", [box["x"] + box["width"] - 12, box["y"] + box["height"] - 6])
        assert found == "/tasks/two"
        assert row.get_by_role("link", name="PR").evaluate("e => { const b = e.getBoundingClientRect(); return document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2) === e; }")
        page.touchscreen.tap(box["x"] + box["width"] - 12, box["y"] + box["height"] - 6)
        expect(page).to_have_url(re.compile("/tasks/two$"))
        page.context.close()


@browser_only
def test_every_page_tells_the_app_how_it_looks(chromium, huo):  # noqa: F811
    browser, _ = chromium
    with chat_site(huo[0]) as base:
        page = browser.new_page(viewport={"width": 1280, "height": 820}, color_scheme="dark")
        page.add_init_script(SHELL)
        page.add_init_script("navigator.mediaDevices.getDisplayMedia ??= () => {}")
        for path, high in (("/chat?agent=claude-code", 52), ("/tasks", 40), ("/login", 40), ("/pair", 40), ("/no-such-page", 40)):
            page.goto(base + path)
            page.wait_for_function("said.some(x => x.do === 'look')")
            look = page.evaluate("said.find(x => x.do === 'look')")
            back = page.evaluate("getComputedStyle(document.body).backgroundColor")
            assert (look["high"], look["dark"]) == (high, True), path
            assert back == f"rgb({', '.join(str(int(look['bar'][n:n + 2], 16)) for n in (1, 3, 5))})", path        # what is under the window's buttons
        page.close()
