"""HX-08: a page nobody looks at asks the server for nothing, with the side panel open too."""

from __future__ import annotations

import pytest

from baton.task_store import Task, TaskStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

HIDE = """(() => {
  Object.defineProperty(document, 'hidden', {configurable: true, get: () => true});
  Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => 'hidden'});
  document.dispatchEvent(new Event('visibilitychange'));
})()"""


@pytest.mark.parametrize("path", ["chat", "/tasks", "/tasks/t-1", "/", "/quotas", "/townhall", "/machines", "/notes"])
def test_a_hidden_page_is_quiet(chromium, server, path):  # noqa: F811
    browser, _expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Avisos")["id"]
    history.append_message(tid, "user", "Salen dos avisos.")
    TaskStore(history.data_dir).save(Task("t-1", "u/lector", "Un aviso", "", "codex", "local", 1.0, status="done", finished_at=2.0,
                                                  chat_thread_id=tid))        # a task that runs keeps its stream on purpose
    page = browser.new_page(viewport={"width": 1440, "height": 860})
    try:
        page.clock.install()
        page.goto(base + (f"/chat?agent=codex&thread={tid}" if path == "chat" else path), wait_until="load")
        page.clock.run_for(3_000)
        if path == "chat":
            page.wait_for_function("window.HuoPanel")
            page.evaluate("window.HuoPanel.open('work')")
            page.locator(".wk-item").first.wait_for()
        asked: list[str] = []
        page.on("request", lambda r: asked.append(r.url.replace(base, "")))

        def pass_time(seconds):
            for _ in range(seconds // 5):
                page.clock.run_for(5_000)
                page.wait_for_timeout(20)
        pass_time(70)
        assert asked, "nothing was asked while he looked: this test would pass for the wrong reason"
        page.evaluate(HIDE)
        pass_time(30)               # what was under way ends; the streams let go after 20 s
        asked.clear()
        pass_time(120)
        assert asked == []
    finally:
        page.close()
