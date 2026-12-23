"""HX-15: a new chat says in its title the folder where it will run, and that word changes it."""

from __future__ import annotations

import pytest

from test_chat_layout_browser import chromium, pytestmark, server  # noqa: F401


@pytest.mark.parametrize("width", [360, 1280])
def test_the_title_names_the_folder_and_changes_it(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    page = browser.new_page(viewport={"width": width, "height": 760})
    page.set_default_timeout(5000)
    try:
        assert page.goto(server[0] + "/chat?agent=codex").ok
        where = page.locator("[data-empty-folder]")
        folder = page.locator('[data-cc-chip="folder"]')
        expect(page.locator(".empty-title")).to_contain_text("Empieza una conversación en ")
        assert where.inner_text().strip() == folder.inner_text().strip() != ""
        page.evaluate("""() => {
            const s = document.querySelector('[data-oc-folder]');
            const o = new Option('u/otro', 'u/otro'); o.dataset.branch = 'main'; s.add(o);
        }""")
        where.click()
        expect(page.locator("[data-cc-popover]")).to_be_visible()
        page.locator(".cc-pop-opt", has_text="u/otro").click()
        expect(where).to_have_text("u/otro")
        expect(folder).to_contain_text("u/otro")
        expect(page.locator("[data-empty-branch]")).to_have_text("main")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        page.close()


def test_a_started_chat_and_the_local_one_have_no_folder_word(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", folder_key="scratch", title="Una")["id"]
    history.append_message(tid, "user", "hola")
    page = browser.new_page(viewport={"width": 1280, "height": 760})
    try:
        assert page.goto(f"{base}/chat?agent=codex&thread={tid}").ok
        expect(page.locator(".msg-user")).to_have_count(1)
        expect(page.locator("[data-empty-folder]")).to_be_hidden()
        page.locator("[data-sidebar-new]").click()
        expect(page.locator("[data-empty-folder]")).to_be_visible()
        expect(page.locator("[data-empty-folder]")).not_to_have_text("…")
    finally:
        page.close()
