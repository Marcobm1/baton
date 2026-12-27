"""HX-55: a file named in an answer opens in the panel; commands and tables of an answer can be used."""

from __future__ import annotations

import pytest

from baton import workbench
from test_chat_layout_browser import chat_site
from test_hx23_terminal import _app
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401


def test_what_an_answer_means_with_a_name(tmp_path):
    root = tmp_path / "repo"
    (root / "src/auth").mkdir(parents=True)
    (root / "docs").mkdir()
    for name in ("src/auth/session.py", "src/auth/util.py", "src/util.py", "README.md", ".env"):
        (root / name).write_text("x\n")
    names = workbench.Names()
    said = lambda text: names.said(root, text)  # noqa: E731
    file = lambda path, line=0: {"path": path, "folder": False, "line": line}  # noqa: E731
    assert said("src/auth/session.py") == file("src/auth/session.py")
    assert said("src/auth/session.py:42") == said("src/auth/session.py:42:7") == said("src/auth/session.py#L42-L50") \
        == said("src\\auth\\session.py(42,7)") == said(f"{root}/src/auth/session.py:42") == file("src/auth/session.py", 42)
    assert said("session.py:3") == file("src/auth/session.py", 3) and said("auth/util.py") == file("src/auth/util.py")
    assert said("util.py") is None                        # two of them: nobody knows which
    assert said("src/auth/") == said("src/auth") == {"path": "src/auth", "folder": True, "line": 0}
    for not_one in ("", "nope.py", "/etc/passwd", "../x.py", ".env", ".git/config", "a" * 3000):
        assert said(not_one) is None


def test_only_the_files_that_exist_come_back(huo):  # noqa: F811
    got = huo[1].get("/api/workbench/said", params={"folder": "scratch", "name": ["src/main.py:2", "nope.py", "my notes.md"]})
    assert got.json() == {"found": {"src/main.py:2": {"path": "src/main.py", "folder": False, "line": 2},
                                    "my notes.md": {"path": "my notes.md", "folder": False, "line": 0}}}
    assert huo[1].get("/api/workbench/said", params={"folder": "x", "name": ["a"]}).status_code == 404
    assert huo[1].get("/api/workbench/said", params={"folder": "scratch", "name": ["a"] * 61}).status_code == 422


ANSWER = """El fallo está en `src/auth/session.py:30` y en [la entrada](src/main.py), no en `nope.py` ni en `npm test`.
Mira `src/auth/`.

```bash
$ echo hola
hola
```

| Archivo | Líneas |
| --- | ---: |
| a|b.py | 12 |
| con; punto | 3 |
"""


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_he_opens_a_file_and_copies_a_table(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    (chat.folder / "src/auth/session.py").write_text("".join(f"line {n}\n" for n in range(1, 80)))
    history = app.state.ctx.chat_history
    history.append_message(chat._thread_id, "user", "¿dónde falla?")
    history.append_message(chat._thread_id, "assistant", ANSWER)
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 820}, permissions=["clipboard-read", "clipboard-write"])
        page = context.new_page()
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
            answer = page.locator(".msg-assistant").last
            links = answer.locator(".is-said-file")
            expect(links).to_have_count(3)
            assert links.all_inner_texts() == ["src/auth/session.py:30", "la entrada", "src/auth/"]
            links.first.click()
            panel = page.locator("[data-workbench]")
            expect(panel.locator(".wb-row.is-said")).to_contain_text("line 30")
            expect(panel.locator(".wb-row.is-said")).to_be_in_viewport()
            if width < 1100:
                # Close and choose a different link in the same frame. The old return must not steal focus.
                links.nth(1).evaluate("""next => {
                    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {
                        key:"Escape", bubbles:true, cancelable:true
                    }));
                    next.focus();
                    return new Promise(resolve => requestAnimationFrame(() => resolve(true)));
                }""")
                expect(panel).to_be_hidden()
                expect(links.nth(1)).to_be_focused()
            else:
                links.nth(1).focus()
            page.keyboard.press("Enter")
            expect(panel.get_by_role("tab", selected=True)).to_contain_text("main.py")
            if width < 1100:
                page.keyboard.press("Escape")
                expect(links.nth(1)).to_be_focused()
            links.nth(2).click()
            expect(panel.get_by_role("button", name="session.py")).to_be_visible()
            if width < 1100:
                page.keyboard.press("Escape")

            answer.locator(".md-table-box").hover()
            answer.get_by_role("button", name="Copy the table").click()
            menu = page.get_by_role("menu", name="Copy the table")
            menu.get_by_role("menuitem", name="Markdown").click()
            assert page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n").startswith("| Archivo | Líneas |\n| --- | --- |\n")
            answer.get_by_role("button", name="Copy the table").click()
            page.keyboard.press("Enter")                      # the first: the table itself
            page.wait_for_function("navigator.clipboard.readText().then(t => t.startsWith('Archivo\\tLíneas'))")
            # Read again while it is still being written: the browser says "Clipboard data has changed".
            page.wait_for_function("navigator.clipboard.read().then(i => i[0].getType('text/html')).then(b => b.text()).then(t => t.includes('<table>'), () => false)")
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and not errors
        finally:
            context.close()


@browser_only
def test_a_command_goes_to_the_terminal_without_running(chromium, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path))
    browser, expect = chromium
    app = _app(tmp_path, monkeypatch, access_key="k-1")
    (tmp_path / "scratch/src").mkdir()
    (tmp_path / "scratch/src/main.py").write_text("uno\ndos\n")
    history = app.state.ctx.chat_history
    tid = history.create_thread(agent="opencode", folder_key="scratch", folder_label="scratch", title="x")["id"]
    history.append_message(tid, "user", "¿cómo?")
    history.append_message(tid, "assistant", ANSWER + "\n```sh\necho src/main.py:2\necho y ya\n```\n")
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 1440, "height": 820})
        page.set_default_timeout(15000)
        try:
            page.goto(base + "/login")
            page.locator("input[type=password]").fill("k-1")
            page.keyboard.press("Enter")
            page.wait_for_url(base + "/")
            page.goto(base + f"/chat?agent=opencode&thread={tid}")
            page.get_by_role("button", name="To the terminal").first.click()
            rows = page.locator(".xterm-rows")
            expect(rows).to_contain_text("echo hola")
            page.wait_for_timeout(400)
            assert rows.inner_text().count("hola") == 1        # written, not run
            page.keyboard.press("Enter")
            page.wait_for_function("document.querySelector('.xterm-rows').innerText.split('hola').length > 2")

            # Several lines: as one text where the shell takes them so, and otherwise he is asked.
            page.get_by_role("button", name="To the terminal").nth(1).click()
            page.wait_for_function("document.querySelector('[data-code-run][data-sure]') || document.querySelector('.xterm-rows').innerText.includes('main.py:2')")
            if page.locator("[data-code-run][data-sure]").count():          # PowerShell
                page.locator("[data-code-run][data-sure]").click()
            expect(rows).to_contain_text("echo src/main.py:2")
            page.keyboard.press("Enter")
            expect(rows).to_contain_text("y ya")
            said = rows.locator("div", has_text="src/main.py:2").filter(has_not_text="echo").first
            box = said.bounding_box()
            page.mouse.move(box["x"] + 30, box["y"] + box["height"] / 2)
            page.wait_for_timeout(600)
            page.mouse.move(box["x"] + 34, box["y"] + box["height"] / 2)
            page.wait_for_function("document.querySelector('.xterm-screen').parentElement.closest('.xterm').querySelector('.xterm-cursor-pointer') || document.querySelector('.xterm-cursor-pointer')")
            page.mouse.click(box["x"] + 34, box["y"] + box["height"] / 2)
            expect(page.locator(".wb-row.is-said")).to_contain_text("dos")
        finally:
            page.close()
