"""GN-156: /api/needs, and the script that keeps count, title and toast on every page."""
import time
from pathlib import Path

from test_task_rows import _task, app  # noqa: F401  (app is a fixture)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "baton" / "static" / "needs-you.js").read_text(encoding="utf-8")
PR = "https://github.com/u/demo/pull/7"


def test_api_needs_lists_keys_titles_and_links(app):  # noqa: F811  (the imported fixture)
    client, store = app()
    now = time.time()
    store.save_many([
        _task("openpr", status="done", finished_at=now - 60, pr_url=PR),
        _task("merged", status="done", finished_at=now - 50, pr_url=PR, merged=True),
        _task("run", status="running"),
    ])
    response = client.get("/api/needs")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["keys"] == ["openpr:pr"]
    assert data["items"][0]["href"] == "/tasks/openpr" and "title" in data["items"][0]


def test_api_needs_is_empty_when_nothing_waits(app):  # noqa: F811  (the imported fixture)
    client, _store = app()
    assert client.get("/api/needs").json() == {"keys": [], "items": [], "inbox": 0}


def test_script_polls_titles_and_toasts_once():
    assert '"/api/needs"' in SCRIPT and "30000" in SCRIPT
    assert "document.hidden" in SCRIPT and "BatonNotify.toast" in SCRIPT
    assert "document.title" in SCRIPT and "known[" in SCRIPT
