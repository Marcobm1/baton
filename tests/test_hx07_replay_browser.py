"""HX-07 in a real browser: playing a run moves only the page, from a chat and from the task."""

from __future__ import annotations

import json
import time

import pytest

from baton import run_trail
from baton.task_store import Task, TaskStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401


@pytest.mark.parametrize("width", [1440, 390])
def test_he_plays_a_run_and_goes_to_what_a_finding_rests_on(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    store = TaskStore(history.data_dir)
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Avisos")["id"]
    history.append_message(tid, "user", "Salen dos avisos.")
    start = time.time() - 3600
    stamp = time.strftime("%H:%M:%S", time.localtime(start))
    store.save(Task("t-1", "u/lector", "Un aviso", "", "codex", "local", start - 5, status="done", started_at=start, finished_at=start + 90,
                    steps=[f"{stamp} Preparing the folder"], summary="Hecho.", chat_thread_id=tid))
    path = run_trail.journal_path(store.dir, "t-1")
    path.parent.mkdir(parents=True, exist_ok=True)
    calls = [("Read", f"parte-{n}.py", []) for n in range(30)] + [("Bash", "rm -r <b>build</b>", ["destructive"]), ("Edit", "avisos.py", [])]
    path.write_text("\n".join(json.dumps({"ts": int(start) + 2 + n, "tool": tool, "what": what, "kinds": kinds})
                              for n, (tool, what, kinds) in enumerate(calls)), encoding="utf-8")
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        for where in ("chat", "task"):
            if where == "chat":
                page.goto(f"{base}/chat?agent=codex&thread={tid}")
                page.wait_for_function("window.HuoPanel")
                page.evaluate("window.HuoPanel.open('work', {kind: 'task', id: 't-1'})")
                page.locator('.wk-tab[data-view="replay"]').click()
            else:
                page.goto(f"{base}/tasks/t-1")
                expect(page.locator(".rp")).to_have_count(0)            # read when he opens it
                page.locator("#run-replay summary").click()
            rows = page.locator(".rp-event")
            expect(rows).to_have_count(33)
            found = page.locator('.rp-find[data-rule="destructive"]')
            expect(found).to_contain_text("rm -r <b>build</b>")
            asked: list[str] = []
            page.on("request", lambda r, asked=asked: asked.append(r.url) if "/api/work/" in r.url or r.method != "GET" else None)
            found.locator(".rp-jump").click()
            here = page.locator(".rp-event.is-found")
            expect(here).to_contain_text("rm -r <b>build</b>")
            expect(here).to_be_in_viewport()
            expect(page.locator(".rp-count")).to_contain_text("32")
            slider = page.locator(".rp-player input")
            slider.fill("2")
            expect(page.locator(".rp-event.is-ahead")).to_have_count(31)
            page.locator(".rp-play").click()
            expect(page.locator(".rp-count")).not_to_contain_text("2 ", timeout=5000)
            page.locator(".rp-play").click()                            # paused where it was
            at = slider.input_value()
            page.wait_for_timeout(800)
            assert slider.input_value() == at and 2 < int(at) < 33
            assert asked == [], asked                                    # playing asks the server for nothing
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert faults == []
    finally:
        context.close()
