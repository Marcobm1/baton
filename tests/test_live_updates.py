"""GN-81: the task list and the project inbox update in place (static/live.js)."""
import re

from test_queue import _task, _web


def _live_part(html: str, part_id: str) -> str:
    """The opening tag of the element with this id."""
    match = re.search(rf'<div id="{part_id}"[^>]*>', html)
    assert match, part_id
    return match.group(0)


def test_tasks_page_updates_its_list_in_place(tmp_path, monkeypatch):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    html = c.get("/tasks").text
    assert '<script src="/static/live.js' in html
    assert 'data-live="60"' in _live_part(html, "tasks-live")   # nothing running: once a minute
    assert "data-live-status" in html and "Updated %s" in html and ">Retry<" in html
    # Without scripts the page still reloads itself; with them nothing reloads it.
    assert '<noscript><meta http-equiv="refresh"' in html
    assert html.count('http-equiv="refresh"') == 1
    # The queue script is on the page even with no queue yet, outside the swapped part,
    # so it can bind a queue that a later update brings.
    assert "/static/task-queue.js" in html


def test_a_queue_makes_the_list_update_every_ten_seconds(tmp_path, monkeypatch):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    runner = c.app.state.ctx.runner
    runner.set_overheated(True)
    runner.store.save_many([_task("a", created=0), _task("b", created=1)])
    html = c.get("/tasks").text
    part = html.index('id="tasks-live"')
    assert 'data-live="10"' in _live_part(html, "tasks-live")
    assert part < html.index('id="queue-tools"') < html.index("/static/task-queue.js")
    assert html.count("/static/task-queue.js") == 1


def test_projects_inbox_updates_from_the_cached_view(tmp_path, monkeypatch):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    html = c.get("/?refresh=1&status=active").text
    part = _live_part(html, "projects-live")
    # Polling must never force a GitHub reload, even after the Refresh button.
    assert 'data-live-src="/?status=active"' in part and "refresh" not in part
    assert 'data-live="60"' in part
    assert '<noscript><meta http-equiv="refresh" content="300"></noscript>' in html
    assert "data-live-status" in html


def test_queue_script_no_longer_reloads_on_a_timer():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "baton" / "static" / "task-queue.js").read_text(encoding="utf-8")
    assert "setInterval" not in script
    assert "BatonLive.hold" in script and '"baton:live"' in script


def test_connection_indicator_renders_in_sidebar_and_phone_top_bar(tmp_path, monkeypatch):
    for lang, expected in (
        ("en", ("Connected", "Reconnecting…", "Disconnected", "Last data %s")),
        ("es", ("Conectado", "Reconectando…", "Sin conexión", "Últimos datos %s")),
    ):
        c = _web(tmp_path / lang, monkeypatch, tmp_path, tmp_path / f"gates-{lang}", lang=lang)
        for path in ("/", "/tasks", "/quotas", "/chat"):
            html = c.get(path).text
            assert 'data-conn-status="sidebar"' in html, (lang, path)
            assert 'data-conn-status="mobile"' in html, (lang, path)
            assert html.count('class="conn-indicator" role="status"') == 2, (lang, path)
            assert html.count("data-conn-retry") == 2, (lang, path)
            for phrase in expected:
                assert phrase in html, (lang, path, phrase)


def test_live_script_observes_fetches_streams_and_visibility():
    from pathlib import Path

    script = (Path(__file__).resolve().parents[1] / "baton" / "static" / "live.js").read_text(encoding="utf-8")
    assert "window.fetch =" in script
    assert "window.EventSource =" in script
    assert '"/healthz"' in script
    assert '"visibilitychange"' in script
    assert '"offline"' in script and '"online"' in script
