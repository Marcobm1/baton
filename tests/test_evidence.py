import os

import pytest

from baton import evidence, quotas
from baton.evidence import Run
from baton.task_store import Task
from test_chat_browser import chromium as chromium
from test_queue import _web
from test_queue_edits_browser import _serve


def sample(tmp_path, monkeypatch):
    client = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="es")
    monkeypatch.setattr(quotas, "all_windows", lambda *_: [])
    store = client.app.state.ctx.store
    for i, extra in enumerate([{}, {"untrusted": True}, {"fix_of": "a"},
                               {"repo": "folder:private"}, {"where": "cloud"},
                               {"status": "cancelled"}, {"started_at": None}]):
        task = Task(str(i), "x/demo", "Pruebas privadas", "private task payload", "codex", "local", 1,
                    status="done", started_at=2, finished_at=19)
        for k, v in extra.items():
            setattr(task, k, v)
        store.save(task)
    assert store.evidence_history() == [Run("codex", "x/demo", "tests", 2, 19, True)]
    return client


def test_page(tmp_path, monkeypatch):
    web = sample(tmp_path, monkeypatch)
    url = "/ranking/evidence"
    assert url in web.get("/ranking").text
    assert web.get(url + "?group=admin").status_code == 422
    assert web.get(url + "?topic=unknown").status_code == 422
    assert "1/1" not in web.get(url).text
    page = web.get(url + "?group=full&topic=tests&repo=x/demo").text
    assert "1/1" in page and "Comparar agentes" in page
    assert "privadas" not in page and "private task payload" not in page
    assert "1/1" not in web.get(url + "?group=full&topic=docs").text


def test_holdout_excludes_overlapping_and_unseen_runs():
    runs = [Run("codex", "x", "ui", i, i+1, True) for i in range(1, 8)]
    runs += [Run("codex", "x", "ui", 8, 12, False), Run("codex", "x", "ui", 9, 10, True),
             Run("gemini", "x", "ui", 10, 11, False)]
    result = evidence.evaluate(runs)
    assert result["n"] == 1 and result["held"] == 2
    assert result["baseline"] == pytest.approx((1-8/9)**2)
    assert result["contextual"] < result["baseline"]


def test_permissions_and_confidence():
    runs = [Run("codex" if i % 2 else "gemini", "x", "ui", i, i+0.5, bool(i % 2), 8)
            for i in range(120)]
    assert evidence.compare(runs, "review") == ([], None, None)
    assert evidence.compare(runs[:20], "full")[2] is None
    assert evidence.compare(runs, "full", "y")[0] == []
    rows, _, pick = evidence.compare(runs, "full")
    assert rows[0]["rework"] == 8 and pick == "codex"
    assert evidence.interval(0, 1) == (0, 79)


def test_quota_guardrails():
    w = quotas.Window("codex", "5h", 60, 19000, 10000, "codex-logs").view(10100)
    assert evidence.forecast(w) == 120
    for change in (dict(source="manual"), dict(age_s=901), dict(age_s=-1),
                   dict(expired_reading=True), dict(resets_at=27900), dict(used=0),
                   dict(resets_at=None), dict(kind="month")):
        assert evidence.forecast(w | change) is None


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Browser checks")
@pytest.mark.parametrize("width", [360, 1280])
def test_browser(chromium, tmp_path, monkeypatch, width):
    app = sample(tmp_path, monkeypatch).app
    server, worker, sock = _serve(app)
    browser, expect = chromium
    page = browser.new_page(viewport={"width": width, "height": 800})
    try:
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/ranking")
        page.get_by_text("Comparar agentes", exact=True).click()
        page.select_option("[name=group]", "full")
        page.select_option("[name=topic]", "tests")
        page.get_by_role("button", name="Comparar", exact=True).click()
        expect(page.locator(".evidence-list")).to_contain_text("1/1")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        page.close()
        server.should_exit = True
        worker.join(timeout=5)
        sock.close()


def test_where_the_pace_ends():
    """HX-08: half the window gone and 60 % used runs out at 83 % of it; 40 % used reaches the reset with 20 % left."""
    began, span = 1_000_000.0, 7 * 86400
    seen = began + span / 2
    w = {"source": "codex-logs", "provider": "codex", "kind": "week", "age_s": 60, "expired_reading": False,
         "resets_at": began + span, "seen_at": seen, "used": 60}
    out = evidence.ahead(w)
    assert out["left"] == 0 and round((out["at"] - began) / span, 3) == .833 and round(out["early_s"] / 86400, 2) == 1.17
    assert out["at"] > seen
    assert evidence.ahead(w | {"used": 40}) == {"at": None, "early_s": 0, "left": 20}
    for change in ({"used": 100}, {"age_s": 5000}, {"resets_at": None}, {"source": "manual"}, {"seen_at": began + 60}):
        assert evidence.ahead(w | change) is None
