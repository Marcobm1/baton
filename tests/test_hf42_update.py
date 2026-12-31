"""HF-42. Rehearse server update decisions beside a signed-in, pinned web preview."""

from contextlib import closing
from dataclasses import replace
import json
import socket
import subprocess
from unittest.mock import Mock, call

import pytest
from starlette.testclient import TestClient

from baton import self_update
from hf22_server import rehearsal
from hf42_release import build, bundle, candidate  # noqa: F401
from test_hf22_session import login

OLD, NEW = "a" * 40, "b" * 40
ENTRY = "/pilot/?thread=pilot-a"
THREAD = "/api/chat-threads/pilot-a"


def _updater(root, runner, monkeypatch):
    """Keep the rehearsal's own updater disabled. Share its real queue and temporary store."""
    head = root / ".git" / "HEAD"
    head.parent.mkdir(parents=True)
    head.write_text(OLD, encoding="ascii")

    def git(self, *args):
        assert self.root == root
        if args == ("merge", "--ff-only", "--no-autostash", NEW):
            head.write_text(NEW, encoding="ascii")
            return ""
        if args == ("reset", "--keep", OLD):
            head.write_text(OLD, encoding="ascii")
            return ""
        return {
            ("rev-parse", "HEAD"): self.disk_head(),
            ("remote", "get-url", "origin"): "https://github.com/sample/server.git",
            ("fetch", "origin", "+refs/heads/main:refs/remotes/origin/main"): "",
            ("rev-parse", "origin/main"): NEW,
            ("rev-list", "-1", "HEAD..origin/main"): NEW,
            ("rev-list", "-1", f"{NEW}..{OLD}"): "",
            ("branch", "--show-current"): "main",
            ("status", "--porcelain", "--untracked-files=all"): "",
            ("status", "--porcelain"): "",
            ("diff", "--name-only", OLD, NEW, "--", "pyproject.toml"): "",
            ("diff", "--cached", "--name-only"): "",
        }[args]

    monkeypatch.setattr(self_update.SelfUpdate, "git", git)
    monkeypatch.setattr(self_update.sys, "base_prefix", "synthetic-base")
    update = self_update.SelfUpdate(root, runner, enabled=True, restart=Mock())
    update.copy.ready = Mock()
    update.copy.sweep = Mock()
    update.validate = Mock()
    update.smoke = Mock()
    return update


@pytest.fixture
def pilot(tmp_path, candidate, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        pytest.fail("The update rehearsal must stay offline and in process")

    monkeypatch.setattr(subprocess.Popen, "__init__", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(self_update, "command", forbidden)
    app, preview = rehearsal(tmp_path, desktop=True)
    ctx = app.state.ctx
    assert not ctx.updater.enabled and ctx.runner.store.dir.is_relative_to(tmp_path)
    update = _updater(tmp_path / "server", ctx.runner, monkeypatch)
    # Leave only the running worker as a blocker, so the queued task cannot mask a regression.
    store = ctx.runner.store
    store.save(replace(store.get("pilot-notes"), status="cancelled"))
    job, = store.active_local()
    assert job.id == "pilot-access" and job.status == "running"
    assert preview.activate(*candidate)
    digest = candidate[1]
    # Entering TestClient itself would start the background workers.
    with closing(TestClient(app, base_url="http://127.0.0.1", follow_redirects=False)) as client:
        login(client, ctx)
        assert f"/pilot/{digest}/assets/client.js" in client.get(ENTRY).text
        yield update, job, client, preview, {"X-Huo-Pilot": digest}


def test_failed_validation_keeps_the_pinned_client_and_worker(pilot):
    update, job, client, preview, pin = pilot
    snapshot = preview.active
    update.validate.side_effect = RuntimeError("candidate failed")
    update.check()
    assert update.reason == "failed" and update.failed_target == NEW
    assert update.disk_head() == OLD and not update.proved
    assert json.loads(update.history.read_text(encoding="utf-8"))["result"] == "candidate failed"
    update.check()
    assert update.reason == "skipped"
    update.validate.assert_called_once_with()
    update.smoke.assert_not_called()
    update.restart.assert_not_called()
    assert preview.active is snapshot and client.get("/pilot/status", headers=pin).status_code == 204
    assert update.runner.store.active_local() == [job]


@pytest.mark.parametrize("boot_fails", [False, True], ids=["restart", "rollback"])
def test_classic_fallback_while_a_proved_server_waits_for_work(pilot, boot_fails):
    update, job, client, preview, pin = pilot
    store = update.runner.store
    before = client.get(THREAD, headers=pin)
    assert before.status_code == 200
    update.check()
    assert update.reason == "busy" and update.pending == update.proved == NEW
    assert update.restart_now() == (False, "busy")
    assert update.disk_head() == OLD and not update.history.exists()
    update.smoke.assert_called_once_with(apart=True)
    update.restart.assert_not_called()
    assert client.get("/pilot/status", headers=pin).status_code == 204

    preview.rollback()
    assert client.get(THREAD, headers=pin).status_code == 409
    redirect = client.get(ENTRY)
    assert redirect.status_code == 303 and redirect.headers["location"] == "/chat?thread=pilot-a"
    classic = client.get(redirect.headers["location"])
    assert classic.status_code == 200 and "chat-bootstrap" in classic.text and "/pilot/" not in classic.text
    assert client.get(THREAD).json() == before.json()
    assert store.active_local() == [job]

    # Drive the same worker forward explicitly, without dispatching an agent or waiting on a clock.
    progress = replace(job, summary="Checked another snapshot")
    store.save(progress)
    update.check()
    assert update.reason == "busy" and update.disk_head() == OLD
    assert update.restart_now() == (False, "busy")
    update.restart.assert_not_called()
    assert store.active_local() == [progress]

    done = replace(progress, status="done", finished_at=job.created_at + 60)
    store.save(done)
    if boot_fails:
        update.smoke.side_effect = RuntimeError("boot failed")
    update.check()
    update.copy.ready.assert_called_once_with(update.root, NEW)
    update.validate.assert_called_once_with()
    assert update.smoke.call_args_list == [call(apart=True), call()]
    record = json.loads(update.history.read_text(encoding="utf-8"))
    assert (record["old"], record["new"]) == (OLD, NEW)
    assert preview.active is None and store.get(job.id) == done
    with update.runner.queue_admission() as allowed:
        assert allowed is boot_fails
    if boot_fails:
        assert update.reason == "failed" and update.failed_target == NEW
        assert update.disk_head() == OLD and not update.restarting
        assert record["result"] == "boot failed (rolled back)"
        update.restart.assert_not_called()
    else:
        assert update.reason == "restart" and update.restarting
        assert update.disk_head() == NEW and record["result"] == "validated"
        update.restart.assert_called_once_with(boot_check=(OLD, NEW))
