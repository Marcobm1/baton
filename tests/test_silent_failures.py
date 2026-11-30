"""GN-58: background work reports its failures instead of dropping them."""

import ast
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import alerts as alerts_mod
from baton.background import Steps, secret_values
from baton.config import Settings
from baton.ping import agent_env
from baton.web import create_app
from test_alerts import _card

ROOT = Path(__file__).resolve().parents[1]


def test_a_failing_step_is_logged_once_and_does_not_skip_the_next(caplog):
    steps = Steps(logging.getLogger("baton.test"), secrets=["s3cr3t-token"])
    ran = []

    def usage():
        raise ValueError("bad line in https://example.test/?key=s3cr3t-token")

    with caplog.at_level(logging.INFO, logger="baton.test"):
        for _ in range(3):   # three ticks with the same failure
            assert steps.run("token usage", usage) is False
            assert steps.run("scheduler", lambda: ran.append("tick")) is True
    assert ran == ["tick"] * 3
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "token usage" in errors[0] and "ValueError" in errors[0] and "Traceback" in errors[0]
    assert "s3cr3t-token" not in errors[0] and "key=***" in errors[0]
    assert steps.failing() == {"token usage": "ValueError: bad line in https://example.test/?key=***"}

    with caplog.at_level(logging.INFO, logger="baton.test"):
        assert steps.run("token usage", lambda: None) is True
    assert "works again" in caplog.records[-1].getMessage()
    assert steps.failing() == {}


def test_secret_values_come_from_the_hidden_settings(tmp_path):
    settings = Settings(data_dir=tmp_path, access_key="an-access-key", opencode_go_key="go-key-123", lang="en")
    values = secret_values(settings)
    assert "an-access-key" in values and "go-key-123" in values and "en" not in values
    # The GitHub token is a visible field, but a secret all the same (it may come from `gh auth token`).
    assert "ghp_from_the_cli_123" in secret_values(Settings(data_dir=tmp_path, github_token="ghp_from_the_cli_123"))


def test_the_minute_tick_still_runs_the_scheduler_when_usage_fails(tmp_path, monkeypatch, caplog):
    app = create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    ctx = app.state.ctx
    ticks = []

    def broken_usage(*_args, **_kwargs):
        raise RuntimeError("usage log is locked")

    monkeypatch.setattr("baton.routes.deps.usage.collect", broken_usage)
    monkeypatch.setattr(ctx.townhall, "tick_schedules", lambda: ticks.append("townhall"))
    monkeypatch.setattr(ctx.scheduler, "tick", lambda: ticks.append("scheduler"))
    monkeypatch.setattr(type(ctx.scheduler), "enabled", property(lambda _self: True))
    with caplog.at_level(logging.ERROR, logger="baton.web"):
        app.state.quota_tick()
    assert ticks == ["scheduler", "townhall"]
    assert any("token usage" in r.getMessage() and "RuntimeError" in r.getMessage() for r in caplog.records)
    # The Quotas page says its figures may be old instead of looking merely empty.
    assert ctx.usage_error == "RuntimeError"
    assert "RuntimeError" in TestClient(app).get("/quotas").text


def test_an_unreadable_gpu_state_is_unknown_not_idle(tmp_path):
    class Broken:
        def overview(self, _lang):
            raise OSError("nvidia-smi went away")

    class Busy:
        def overview(self, _lang):
            return {"models": [{"uses_gpu": True}]}

    assert alerts_mod.local_gpu_busy(Broken(), "en") is None
    assert alerts_mod.local_gpu_busy(Busy(), "en") is True

    card = _card(gpu_util=95.0)
    # Sustained GPU load with a known-idle app opens the alert on the second strike...
    idle = alerts_mod.AlertEngine(tmp_path / "idle")
    assert idle.evaluate([card], local_gpu_busy=False, now=1000.0) == []
    assert [a["kind"] for a in idle.evaluate([card], local_gpu_busy=False, now=1030.0)] == ["gpu_unusual"]
    # ...but never while the state is unknown, however long it lasts.
    unknown = alerts_mod.AlertEngine(tmp_path / "unknown")
    for now in (1000.0, 1030.0, 1060.0):
        assert unknown.evaluate([card], local_gpu_busy=None, now=now) == []
    assert unknown.active_alerts() == []
    # And an alert that is already open is not closed by an unknown reading.
    idle.evaluate([card], local_gpu_busy=None, now=1060.0)
    assert [a["kind"] for a in idle.active_alerts()] == ["gpu_unusual"]


def test_agents_do_not_inherit_an_opencode_config():
    env = agent_env({"OPENCODE_CONFIG_CONTENT": "{}", "PATH": "/bin"})
    assert env == {"PATH": "/bin"}


def _silent_handlers(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.ExceptHandler):
            continue
        broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id in ("Exception", "BaseException"))
        does_nothing = all(
            isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
            for s in node.body)
        if broad and does_nothing and "# silent:" not in lines[node.lineno - 1]:
            found.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}")
    return found


def test_no_broad_except_drops_an_error_without_saying_why():
    """`except Exception: pass` needs a log line, or `# silent: <reason>` on the except line."""
    found = [hit for path in sorted((ROOT / "baton").rglob("*.py")) for hit in _silent_handlers(path)]
    assert found == []


def test_the_gate_recognises_a_silent_handler(tmp_path):
    sample = ROOT / "baton" / "_gate_sample.py"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Path, "read_text", lambda self, **_kw: (
            "try:\n    work()\nexcept Exception:\n    pass\n"
            "try:\n    work()\nexcept Exception:  # silent: nothing to report here\n    pass\n"
            "try:\n    work()\nexcept ValueError:\n    pass\n"))
        assert _silent_handlers(sample) == ["baton/_gate_sample.py:3"]
