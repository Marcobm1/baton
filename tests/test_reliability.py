"""Start-up consistency, restart notice, static caching and the server log."""
from __future__ import annotations

from fastapi.testclient import TestClient

from baton.__main__ import _log_config, _rotate_log
from baton.config import Settings
from baton.github import Hub
from baton.self_update import SelfUpdate
from baton.web import create_app


def _client(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", no_projects)
    return TestClient(create_app(Settings(data_dir=tmp_path, lang="es", self_update=False)))


def test_templates_are_loaded_once_at_startup(tmp_path, monkeypatch):
    # A `git pull` without a restart used to make pages 500: the template on
    # disk was newer than the strings in memory. Now nothing is re-read.
    client = _client(tmp_path, monkeypatch)
    env = client.app.state.ctx.templates.env
    assert env.auto_reload is False

    def gone(environment, template):
        raise AssertionError(f"{template} was read again from disk")

    monkeypatch.setattr(env.loader, "get_source", gone)
    for path in ("/", "/tasks", "/machines", "/quotas", "/ranking"):
        assert client.get(path).status_code == 200, path


def test_restart_notice_only_when_checkout_moved(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    updater = client.app.state.ctx.updater
    notice = "Reiniciar para actualizar"
    updater.running = "a" * 40

    def head(sha):
        updater.disk_head = lambda: sha
        updater._stale_at = float("-inf")

    head("a" * 40)
    assert notice not in client.get("/tasks").text
    head("b" * 40)
    page = client.get("/tasks").text
    assert notice in page and 'href="/settings#self-update"' in page
    head("")  # unreadable .git: say nothing rather than a false alarm
    assert notice not in client.get("/tasks").text


def test_disk_head_reads_loose_packed_and_detached(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    updater = SelfUpdate.__new__(SelfUpdate)
    updater.root = tmp_path
    assert updater.disk_head() == ""
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "packed-refs").write_text("# pack-refs\n" + "c" * 40 + " refs/heads/main\n", encoding="utf-8")
    assert updater.disk_head() == "c" * 40
    (git / "refs" / "heads" / "main").write_text("d" * 40 + "\n", encoding="utf-8")
    assert updater.disk_head() == "d" * 40  # a loose ref wins over packed-refs
    (git / "HEAD").write_text("e" * 40 + "\n", encoding="utf-8")
    assert updater.disk_head() == "e" * 40


def test_static_files_are_compressed_and_cached_by_version(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    version = client.app.state.ctx.templates.env.globals["css_v"]
    current = client.get(f"/static/style.css?v={version}")
    assert current.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert current.headers["content-encoding"] == "gzip"
    assert ".stale-code" in current.text
    # An old or missing version must revalidate, or a phone keeps stale CSS.
    assert client.get("/static/style.css?v=old").headers["cache-control"] == "no-cache"
    assert client.get("/static/style.css").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/static/missing.css").headers


def test_log_has_timestamps_and_rotates_once_at_startup(tmp_path):
    for name in ("default", "access"):
        assert _log_config()["formatters"][name]["fmt"].startswith("%(asctime)s ")
    # Baton's own warnings reach the same handler (GN-58).
    assert _log_config()["loggers"]["baton"] == {"handlers": ["default"], "level": "INFO", "propagate": False}
    log = tmp_path / "baton.log"
    assert _rotate_log(log) == log and not log.exists()  # missing file: nothing to do
    log.write_text("x" * 50, encoding="utf-8")
    _rotate_log(log, max_bytes=100)
    assert log.exists() and not (tmp_path / "baton.log.1").exists()
    _rotate_log(log, max_bytes=10)
    assert not log.exists() and (tmp_path / "baton.log.1").read_text(encoding="utf-8") == "x" * 50


def test_an_open_event_stream_does_not_hold_up_a_restart(monkeypatch):
    """A page left on the task map kept Baton down after a self-update until the tab was closed."""
    import asyncio
    import logging
    import socket
    import threading
    import time

    import httpx
    from fastapi import FastAPI
    from fastapi.responses import StreamingResponse

    from baton import __main__ as cli

    app = FastAPI()

    @app.get("/stream")
    async def stream():
        async def forever():
            while True:
                yield ": keepalive\n\n"
                await asyncio.sleep(0.2)
        return StreamingResponse(forever(), media_type="text/event-stream")

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setattr(cli, "SHUTDOWN_GRACE", 1)
    server = cli._server(app, "127.0.0.1", port)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(1200):
            if server.started:
                break
            time.sleep(0.05)
        opened = threading.Event()

        def reader():
            try:
                with httpx.stream("GET", f"http://127.0.0.1:{port}/stream", timeout=None) as response:
                    for _line in response.iter_lines():
                        opened.set()
            except httpx.HTTPError:
                pass   # the server cut the stream, which is the point

        threading.Thread(target=reader, daemon=True).start()
        assert opened.wait(5)
        server.should_exit = True
        thread.join(timeout=8)
        assert not thread.is_alive()
    finally:
        server.should_exit = True
        # The server's log setup stops "baton" records from reaching pytest's handler.
        baton_log = logging.getLogger("baton")
        baton_log.handlers.clear()
        baton_log.propagate = True
