import os
import time

import pytest

from baton import db, oversight
from baton.task_store import Task, TaskStore
from test_chat_browser import chromium as chromium
from test_queue import _web
from test_queue_edits_browser import _serve


def task(name, status, start, end, **kwargs):
    return Task(name, "x/demo", name, "private details", "codex", "local", 1,
                started_at=start, finished_at=end, status=status, **kwargs)


def test_periods_and_live_activity(tmp_path, monkeypatch):
    now = 3 * oversight.WEEK
    store = TaskStore(tmp_path)
    store.save_many([
        task("boundary", "done", None, now - oversight.WEEK),
        task("before", "failed", 1, now - oversight.WEEK - 1),
        task("past", "done", 1, 2), task("future", "done", now, now+10),
        task("noop", "no-changes", now-5, now), task("stop", "cancelled", 1, now),
        task("busy", "running", now-900, None), task("quiet", "running", now-601, None),
        task("unknown", "running", None, None),
        task("same", "running", now-10, None, steps=["wait"]*4),
    ])
    monkeypatch.setattr(store, "log_mtime", lambda i: now-1 if i == "busy" else None)
    data = oversight.snapshot(store, now)
    assert data["running"] == 4
    assert {s["id"] for s in data["signals"]} == {"quiet", "unknown", "same"}
    new, old = data["weeks"]
    assert (new["done"], new["failed"], new["unchanged"], new["timed"]) == (1, 0, 1, 1)
    assert (old["done"], old["failed"]) == (0, 1)
    assert store.get("quiet").status == "running"


def test_decisions_match_both_identifiers_and_omit_notes(tmp_path):
    store = TaskStore(tmp_path)
    run = task("job", "done", 10, 20, policy_key="p")
    with db.connect(tmp_path) as conn:
        conn.execute("""
            INSERT INTO host_attempts
            (objective_id, task_id, number, policy_key, request_json, request_digest, mandate_id,
             mandate_revision, task_spec_json, queue_task_id, status, observation_id, created_at,
             updated_at, approval_json, owner_settlement_json)
            VALUES ('o','t',1,'p','{}','digest','m',1,'{}','job','failed','obs','a','b',
                    '{}','{"outcome":"failed","at":"b","note":"private"}')
        """)
    assert store.attempt_decisions(run) == {"approval": 1, "outcome": "failed", "resolved": "b"}
    run.id = "other"
    assert store.attempt_decisions(run) is None


def test_scope_is_explicit_and_partial():
    diff = {"files": 4, "paths": [{"path": p} for p in ("src/a.py", "src2/a.py", "LICENSE")]}
    assert oversight.scope_review("Example src/a.py", diff) is None
    review = oversight.scope_review("Huo paths: src/, LICENSE", diff)
    assert review["partial"] and review["outside"] == ["src2/a.py"]
    assert oversight.scope_review("Huo paths: src/", None)["partial"]
    for rule in ("../", "src/*", "./", "/root", ""):
        assert oversight.scope_review("Huo paths: " + rule, diff)["invalid"]


def test_trace_preserves_uncertainty():
    run = task("x", "done", 100, 50, steps=["23:59:59 wait", "00:00:01 wait", "legacy"])
    trace = oversight.trace(run, {"checks": "success"}, {"checks_state": "failed"})
    assert trace["invalid_order"] and trace["repeat"] == 2 and trace["untimed"] == 1
    assert trace["files"] is None and not trace["mismatch"]
    assert trace["reported"] and trace["checks"] == "failed"
    run.diff_stat = {"files": 4}
    assert oversight.trace(run, {"changes": "No changes."}, None)["mismatch"]
    assert not oversight.trace(run, {"changes": "No changes to docs."}, None)["mismatch"]


def demo(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="es")
    now = time.time()
    client.app.state.ctx.store.save_many([
        task("finished", "done", now-100, now, steps=["01:00:01 <script>privateStep</script>"],
             diff_stat={"files": 1, "paths": []}, summary="Resumen: OK\nCambios: Sin cambios"),
        task("waiting", "running", now-901, None),
    ])
    return client


def test_inspection_page(tmp_path, monkeypatch):
    client = demo(tmp_path, monkeypatch)
    view = client.get("/machines/inspection")
    assert view.status_code == 200 and "/tasks/waiting" in view.text
    assert "private details" not in view.text and "privateStep" not in view.text
    detail = client.get("/tasks/finished").text
    assert "Git registró" in detail and "<script>privateStep" not in detail
    assert detail.count('id="task-steps"') == 1


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
@pytest.mark.parametrize("width", [360, 1280])
def test_health_browser(chromium, tmp_path, monkeypatch, width):
    app = demo(tmp_path, monkeypatch).app
    server, worker, sock = _serve(app)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    browser, expect = chromium
    page = browser.new_page(viewport={"width": width, "height": 800})
    try:
        page.goto(url + "/machines/inspection")
        expect(page.locator("main")).to_contain_text("7 días anteriores")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.goto(url + "/tasks/finished")
        expect(page.locator("#execution-trace")).to_contain_text("Git registró")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        page.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()
