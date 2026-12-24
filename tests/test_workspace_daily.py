"""Workspace checks use disposable data, real event streams and no provider."""
import os
import time

import pytest

from baton.task_store import Task
from test_chat_browser import chromium as chromium
from test_queue_edits_browser import _serve
from test_workspace_speed import workspace


def test_marks_need_the_token(tmp_path, monkeypatch):
    client = workspace(tmp_path, monkeypatch)
    ctx = client.app.state.ctx
    path = "/api/workspace/marks"
    changes = [{"key": "task:pr", "action": "seen"}, {"key": "task:pr", "action": "change"}]
    headers = {"X-CSRF-Token": ctx.csrf_token}
    assert client.post(path, json=changes).status_code == 403
    assert client.post(path, json=changes, headers=headers).status_code == 200
    mark = client.get(path).json()["task:pr"]
    assert mark["seen"] and mark["how"] == "change"
    assert client.post(path, json=[{"key": "task:pr", "action": "wake"}], headers=headers).is_success
    assert client.get(path).json()["task:pr"]["how"] is None
    assert client.get("/api/workspace-search?q=dmeo").json()["projects"][0]["id"] == "x/demo"


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
@pytest.mark.parametrize("width", [360, 1280])
def test_shared_stream_and_reconnect(chromium, tmp_path, monkeypatch, width):
    app = workspace(tmp_path, monkeypatch).app
    ctx = app.state.ctx
    server, worker, sock = _serve(app)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 800}, reduced_motion="reduce")
    try:
        streams, errors = [], []
        context.on("request", lambda r: streams.append(r.url) if r.url.endswith("/events") else None)
        first = context.new_page()
        first.on("pageerror", lambda e: errors.append(str(e)))
        first.goto(url)
        second = context.new_page()
        second.on("pageerror", lambda e: errors.append(str(e)))
        second.goto(url + "/tasks")
        second.locator(".task-list [data-snooze-open]").first.click()
        second.locator("[data-snooze-for=hour]").click()
        expect(second.locator("[data-snooze-fold]")).to_have_text("Snoozed (1)")
        second.wait_for_function("async () => Object.keys(await (await fetch('/api/workspace/marks')).json()).length > 0")
        second.wait_for_timeout(900)
        assert len(streams) == 1
        start = time.monotonic()
        ctx.store.save(Task("fresh", "x/demo", "Fresh report", "", "codex", "local",
                            time.time()-20, status="done", finished_at=time.time()-2))
        expect(second.locator(".task-title", has_text="Fresh report")).to_be_visible(timeout=15000)
        print("delivery-ms", width, round((time.monotonic()-start)*1000))
        expect(first.locator(".project-card")).to_contain_text("Fresh report")
        assert first.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        first.keyboard.press("Control+k")
        first.fill("#workspace-jump input", "dmeo")
        expect(first.locator("#jump-list a").first).to_contain_text("Demo")
        first.keyboard.press("Alt+f")
        first.keyboard.press("Escape")
        first.keyboard.press("Control+k")
        expect(first.locator("#jump-list a").first).to_contain_text("Favourite")
        # What he put off is put off on his other devices too (HX-127).
        other = browser.new_context()
        try:
            phone = other.new_page()
            phone.goto(url + "/tasks")
            expect(phone.locator("[data-snooze-fold]")).to_have_text("Snoozed (1)")
        finally:
            other.close()
        first.close()
        # Closing the lock holder gives the surviving tab its own stream.
        expect(second.locator(".task-title", has_text="Fresh report")).to_be_visible()
        second.wait_for_timeout(1100)
        assert len(streams) == 2
        ctx.store.save(Task("leader", "x/demo", "Leadership transferred", "", "codex", "local",
                            time.time(), status="done", finished_at=time.time()))
        expect(second.locator(".task-title", has_text="Leadership transferred")).to_be_visible(timeout=15000)
        assert not errors
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()


def test_queue_preview_and_draft_transfer(tmp_path, monkeypatch):
    client = workspace(tmp_path, monkeypatch)
    ctx = client.app.state.ctx
    headers = {"X-CSRF-Token": ctx.csrf_token}
    ctx.store.save(Task("waiting", "x/demo", "Fix parser", "Check lib/parser.py secret.md",
                        "codex", "local", 10, predecessor_runs=["earlier"]))
    data = {"repo": "x/demo", "files": ["parser.py"]}
    path = "/api/workspace/queue"
    assert client.post(path, json=data).status_code == 403
    response = client.post(path, json=data, headers=headers)
    assert response.json()["rows"][0]["overlap"] == ["parser.py"]
    assert response.json()["rows"][0]["after"] == ["earlier"]
    assert "secret.md" not in response.text
    thread = ctx.chat_history.create_thread(agent="codex", title="Example", model="", effort="",
                                            folder_key="scratch", folder_label="Scratch")
    path = "/api/workspace/draft"
    transfer = {"thread": thread["id"], "body": "unsent text", "action": "put"}
    assert client.post(path, json=transfer).status_code == 403
    assert client.post(path, json=transfer, headers=headers).is_success
    assert client.post(path, json=transfer, headers=headers).status_code == 409
    transfer.update(action="take", body="")
    assert client.post(path, json=transfer, headers=headers).json()["body"] == "unsent text"
    assert client.post(path, json=transfer, headers=headers).json()["body"] == ""
    assert "unsent text" not in client.get("/api/workspace-search?q=example").text


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
def test_planner_and_chat_review(chromium, tmp_path, monkeypatch):
    from baton import web
    from test_gemini import CATALOG

    monkeypatch.setattr(web, "find_agy", lambda: "fake-agy")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "gemini" else {})
    app = workspace(tmp_path, monkeypatch).app
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    history = ctx.chat_history
    thread = history.create_thread(agent="gemini", model="gemini-3.8-flash", effort="low",
                                   folder_key="scratch", folder_label="Scratch", title="Demo review")
    for i in range(60):
        history.append_message(thread["id"], "user", f"Question {i} about the app")
        history.append_message(thread["id"], "assistant", f"Answer **{i}**: password=must_disappear")
    server, worker, sock = _serve(app)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url + "/tasks/new?repo=x/demo")
        page.locator("[data-task-tools] summary").click()
        page.get_by_text("Append to draft", exact=True).click()
        assert "Acceptance criteria" in page.locator("textarea[name=details]").input_value()
        page.get_by_text("Save template", exact=True).click()
        expect(page.locator("[data-template-panel] option")).to_have_count(4)
        page.get_by_text("Apply agent and model", exact=True).click()
        expect(page.locator("[data-template-panel] [role=status]")).to_contain_text("Review settings")
        page.goto(url + "/chat?agent=gemini&thread=" + thread["id"])
        page.locator("[data-chat-menu] summary").click()
        page.locator("[data-chat-review]").click()
        panel = page.locator(".chat-review")
        expect(panel).to_be_visible()
        expect(panel.locator(".review-row")).to_have_count(120)
        panel.locator("input[type=search]").fill("question 57")
        expect(panel.locator(".review-row")).to_have_count(1)
        panel.locator(".review-row button").first.click()
        panel.locator("input[type=search]").fill("")
        expect(panel.locator(".review-row").first).to_contain_text("Question 57")
        panel.locator("input[type=checkbox]").nth(0).check()
        panel.locator("input[type=checkbox]").nth(1).check()
        panel.get_by_text("Compare two", exact=True).click()
        expect(panel.locator(".review-compare section")).to_have_count(2)
        panel.get_by_text("Handoff", exact=True).click()
        draft = panel.locator("textarea").input_value()
        assert "Question 57" in draft and "must_disappear" not in draft
        assert "Answer 59" not in draft and "Question 59" not in draft
        assert "## Next step and how to check it" in draft
        # The chat's folder is not a repository: Huo says it checked nothing.
        expect(panel.locator(".handoff-facts")).to_contain_text("No repository")
        page.evaluate("""() => {
            window.copies = [];
            Object.defineProperty(navigator, "clipboard", {value: {writeText: async t => window.copies.push(t)}});
        }""")
        editor = panel.locator("textarea")
        editor.fill("Verify the branch first")
        panel.get_by_text("Outline", exact=True).click()
        panel.get_by_text("Handoff", exact=True).click()
        expect(editor).to_have_value("Verify the branch first")
        editor.fill("Next step\npassword=must_disappear")
        copy = panel.get_by_text("Copy", exact=True)
        copy.click()
        expect(editor).to_have_value("Next step\n[redacted]")
        assert page.evaluate("window.copies") == []
        copy.click()
        assert page.evaluate("window.copies") == [editor.input_value()]
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert not errors
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
def test_idle_request_budget(chromium, tmp_path, monkeypatch):
    """Same tab, same data. Advance a browser clock with and without healthy pulses."""
    app = workspace(tmp_path, monkeypatch).app
    server, worker, sock = _serve(app)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    browser, _ = chromium
    counts = []
    try:
        for enabled in (False, True):
            context = browser.new_context()
            try:
                page = context.new_page()
                page.add_init_script("""window.EventSource = class extends EventTarget {
                    constructor() {
                        super();
                        window.beat = data => this.dispatchEvent(new MessageEvent('message', {data}));
                    }
                    close() {}
                }""" if enabled else "window.EventSource = undefined")
                page.clock.install()
                requests = []
                page.on("request", lambda r, log=requests: log.append(r.url) if r.resource_type == "fetch" else None)
                page.goto(url)
                page.wait_for_function("window.BatonLive")
                if enabled:
                    page.wait_for_function("typeof window.beat === 'function'")
                    page.evaluate("window.beat('ready')")
                page.clock.run_for(1000)
                page.wait_for_timeout(250)
                requests.clear()
                for _ in range(41):
                    if enabled:
                        page.evaluate("window.beat('pulse')")
                    page.clock.run_for(12000)
                    page.wait_for_timeout(60)
                counts.append(len(requests))
            finally:
                context.close()
        print("idle-fetch-count", counts)
        assert counts[0] >= 16 and 0 < counts[1] <= counts[0] * 0.3
    finally:
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
def test_a_tab_whose_first_message_is_a_change_shows_it(chromium, tmp_path, monkeypatch):
    """Another tab has the stream, and passes on a change before any sign of life."""
    app = workspace(tmp_path, monkeypatch).app
    server, worker, sock = _serve(app)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    browser, expect = chromium
    context = browser.new_context()
    try:
        owner = context.new_page()
        owner.goto(url + "/healthz")
        owner.evaluate("() => { navigator.locks.request('huo-workspace-v1', () => new Promise(() => {}));"
                       " window.channel = new BroadcastChannel('huo-workspace-v1'); }")
        page = context.new_page()
        page.add_init_script("document.addEventListener('huo:change', e => (window.heard ||= []).push(e.detail))")
        page.goto(url + "/tasks")
        app.state.ctx.store.save(Task("fresh", "x/demo", "Fresh report", "", "codex", "local",
                                      time.time()-20, status="done", finished_at=time.time()-2))
        page.wait_for_timeout(300)
        assert page.evaluate("window.heard || []") == []
        owner.evaluate("channel.postMessage('tasks')")
        expect(page.locator(".task-title", has_text="Fresh report")).to_be_visible(timeout=8000)
        for name in ("pulse", "marks", "down", "pulse"):
            owner.evaluate("name => channel.postMessage(name)", name)
        page.wait_for_function("window.heard.length >= 5")
        assert page.evaluate("window.heard") == ["connected", "tasks", "marks", "down", "ready"]
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()
