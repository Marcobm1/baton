import os
import socket
import time
from threading import Thread
from types import SimpleNamespace

import pytest
import uvicorn

from baton import daily, status
from test_queue import _task, _web
import test_chat_browser as visual

chromium = visual.chromium


def test_pending_uses_ids_and_dependencies():
    project = SimpleNamespace(id="demo", repo="x/demo", status=status.parse(
        "## Next\n- [ ] [GN-1] Change\n- [ ] [GN-2] Change\n- [ ] [GN-3] Blocked (after: GN-2)\n"))
    task = _task("run")
    task.status_project_id, task.status_task_id = "demo", "GN-1"
    assert [x["key"] for x in daily.pending([project], [task])] == ["GN-2"]


def test_decisions(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates")
    ctx = client.app.state.ctx
    one, two, failure = map(_task, ["a", "b", "c"])
    one.status = two.status = "done"
    failure.status = "failed"
    one.pr_url = two.pr_url = "https://github.com/x/demo/pull/12"
    tasks = [one, two, failure]
    rows = daily.decisions(ctx, tasks, [], time.time())
    assert [item["key"] for item in rows] == ["a:pr", "c:failed"]
    one.merged = True
    assert [item["key"] for item in daily.decisions(ctx, tasks, [], time.time())] == ["c:failed"]
    assert daily.evidence(ctx, [], time.time())["codex"]["known"] is False


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
@pytest.mark.parametrize("lang", ["es", "en"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_daily_browser(tmp_path, monkeypatch, chromium, lang, theme):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang=lang).app
    ctx = app.state.ctx
    ctx.runner.set_overheated(True)
    now = time.time()
    monkeypatch.setattr(ctx.machines, "list_machines", lambda **kw: [
        dict(name="Huo Studio", status="online", last_seen=now-45)])
    rows = [_task(k, created=now-600+i) for i, k in enumerate(["docs", "cli", "run", "review", "error", "done"])]
    for task, title in zip(rows, ["Actualizar la ayuda", "Revisar el comando", "Validar el diseño",
                                  "Revisar la navegación", "Reintentar las pruebas", "Ajustar el contraste"], strict=True):
        task.title = title
    rows[2].status, rows[2].started_at = "running", now-182
    rows[3].pr_url = "https://github.com/x/demo/pull/1"
    for task in rows[3:]:
        task.status = "failed" if task.id == "error" else "done"
        task.finished_at = now-70
    ctx.store.save_many(rows)

    async def pulls(repo):
        return []

    monkeypatch.setattr(ctx.hub, "open_pulls", pulls)
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    browser, expect = chromium
    with socket.create_server(("127.0.0.1", 0)) as sock:
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        visual.ARTIFACTS.mkdir(exist_ok=True)
        errors = []
        try:
            for width in [320, 390, 768, 1440]:
                page = browser.new_page(viewport={"width": width, "height": 844}, has_touch=width < 768,
                                        is_mobile=width < 768, color_scheme=theme, reduced_motion="reduce")
                page.set_default_timeout(4000)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                for path in ["home", "inbox", "agents", "tasks/new", "tasks?view=board", "chat?agent=codex"]:
                    assert page.goto(base + "/" + path).ok
                    if path == "home":
                        expect(page.locator('[data-needs-key="review:pr"] a')).to_have_attribute("href", "/tasks/review")
                        expect(page.locator("[data-recent] a[data-finished]")).to_have_count(3)
                    if path == "tasks/new":
                        title = page.locator('input[name="title"]')
                        title.fill("Validar el diseño")
                        page.locator(".agent-advice summary").click()
                        before = page.locator('[name="where"]:checked').input_value()
                        expect(page.locator(".agent-advice strong")).to_contain_text(
                            "Sin una ventaja" if lang == "es" else "No clear lead")
                        assert page.locator('[name="where"]:checked').input_value() == before
                        title.focus()
                        page.keyboard.press("Control+k")
                        search = page.locator("#commands input")
                        search.fill("diseno")
                        expect(page.locator("#commands nav a")).to_have_count(1)
                        search.press("ArrowDown")
                        expect(page.locator("#commands nav a")).to_be_focused()
                        page.keyboard.press("Escape")
                        expect(title).to_be_focused()
                        expect(title).to_have_value("Validar el diseño")
                    if path.startswith("tasks?"):
                        expect(page.locator(".daily-board .task-row")).to_have_count(6)
                        if width < 1151:
                            page.locator("[data-lane]").select_option("1")
                        first = page.locator("[data-queue-id]").first
                        original = first.get_attribute("data-queue-id")
                        first.locator('[data-move="1"]').press("Enter")
                        expect(first).not_to_have_attribute("data-queue-id", original)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), (path, width)
                    if width in (390,1440) and lang == "es":
                        name = path.split("?")[0].replace("/", "-")
                        page.screenshot(path=visual.ARTIFACTS / f"{name}-{width}-{theme}.png")
                page.close()
            assert not errors
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def test_review_evidence_and_duplicate_badges(tmp_path):
    from baton import task_card

    now = time.time()
    one, two = _task("one"), _task("two")
    for item in (one, two):
        item.status = "done"
        item.pr_url = "https://github.com/x/demo/pull/7"
    assert task_card.needs_owner_keys([one, two]) == ["one:pr"]
    assert len(task_card.next_for_you([one, two])) == 1
    from baton.task_store import TaskStore

    store = TaskStore(tmp_path)
    ctx = SimpleNamespace(ranking=store.ranking)
    old = _task("old", created=now-40*86400)
    old.status = "done"
    store.save_many([one, two, old])
    for task, reviewer, score in [(one, "human", 8), (two, "codex", 10), (old, "human", 2)]:
        ctx.ranking.review(store.record_task(task), reviewer, score, score, score, "")
    for age, known in [(7200, False), (10, True)]:
        windows = daily.freshness([dict(provider="codex", age_s=age, left=0)])
        data = daily.evidence(ctx, windows, now)["codex"]
        assert data["known"] == data["exhausted"] == known
        assert data["count"] == 1 and data["mean"] == 8


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
def test_daily_tabs(chromium, tmp_path, monkeypatch):
    from test_queue_edits_browser import _serve

    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates").app
    ctx = app.state.ctx
    ctx.runner.set_overheated(True)
    rows = [_task(k) for k in ("one", "two", "review")]
    review = rows[-1]
    review.status = "done"
    review.pr_url = "https://github.com/x/demo/pull/23"
    review.finished_at = time.time()-120
    ctx.store.save_many(rows)

    async def pulls(repo):
        return []

    monkeypatch.setattr(ctx.hub, "open_pulls", pulls)
    server, worker, sock = _serve(app)
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    browser, expect = chromium
    context = browser.new_context(reduced_motion="reduce")
    context.set_default_timeout(5000)
    try:
        page, other = context.new_page(), context.new_page()
        page.goto(base + "/home")
        cursor = page.evaluate("localStorage.getItem('huo.daily.visit')")
        other.goto(base + "/inbox")
        key = '[data-snooze-key="review:pr"]'
        other.locator(key + " button").click()
        other.locator('[data-snooze-for="hour"]').click()
        expect(page.locator(key)).to_be_hidden()
        page.evaluate("BatonLive.refresh()")
        assert page.evaluate("localStorage.getItem('huo.daily.visit')") == cursor
        other.evaluate("""() => {
            const k = 'baton-needs-snooze', data = JSON.parse(localStorage.getItem(k));
            data['review:pr'].until = Date.now() - 1;
            localStorage.setItem(k, JSON.stringify(data));
        }""")
        expect(page.locator(key)).to_be_visible()
        other.goto(base + "/home")
        expect(other.locator("[data-finished]")).to_be_hidden()
        for tab in (page, other):
            tab.goto(base + "/tasks?view=board")
        page.locator('[data-move="1"]').first.click()
        expect(page.locator("[data-queue-id]").first).to_have_attribute("data-queue-id", "two")
        with other.expect_response("**/tasks/queue") as response:
            other.locator('[data-move="1"]').first.click()
        assert response.value.status == 409
        expect(other.locator("[data-queue-id]").first).to_have_attribute("data-queue-id", "two")
        moved = ctx.store.get("two")
        moved.status = "running"
        ctx.store.save(moved)
        page.evaluate("BatonLive.refresh()")
        expect(page.locator('[data-live-key="task:two"]')).to_have_count(1)
        expect(page.locator('.daily-board section').nth(2).locator('[data-live-key="task:two"]')).to_have_count(1)
        page.goto(base + "/tasks/new")
        context.set_offline(True)
        page.locator('input[name="title"]').fill("Offline draft")
        page.wait_for_function("localStorage.getItem('baton-draft:form:task-new')?.includes('Offline draft')")
        context.set_offline(False)
        page.reload()
        expect(page.locator('input[name="title"]')).to_have_value("Offline draft")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
