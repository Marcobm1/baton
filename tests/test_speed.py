"""GN-49: pages stop waiting for slow lookups (PATH scans, model CLIs, nvidia-smi)."""

import threading
import time

from baton import alerts, models, task_models
from baton import runner as runner_mod
from baton.runner import LocalRepos, Runner, TaskStore


def _runner(tmp_path):
    return Runner(TaskStore(tmp_path / "data"), LocalRepos("", ""), timeout=60, local_model="",
                  local_provider="ollama", git_name="B", git_email="b@x", open_pr=lambda *a: "")


def test_agent_availability_is_looked_up_once_per_short_while(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(runner_mod, "find_claude", lambda: calls.append(1) or "claude")
    r = _runner(tmp_path)
    first = r.agents_available()
    first["claude-code"] = "changed by a caller"   # callers get their own copy
    assert r.agents_available()["claude-code"] == "" and len(calls) == 1
    r._available_cache = (time.monotonic() - r.AVAILABLE_TTL - 1, r._available_cache[1])
    r.agents_available()
    assert len(calls) == 2   # expired: looked up again


def test_an_expired_model_list_is_served_at_once_and_refreshed_behind(monkeypatch):
    old = {"old-model": {"label": "Old", "efforts": []}}
    new = {"new-model": {"label": "New", "efforts": []}}
    release = threading.Event()

    def slow_read(agent):
        release.wait(5)                       # a CLI that takes its time
        task_models._cache[agent] = (time.monotonic() + 600, new)
        return new

    monkeypatch.setattr(task_models, "_cache", {"codex": (0, old)})
    monkeypatch.setattr(task_models, "_read_catalog", slow_read)
    assert task_models.catalog("codex") == old          # no wait for the CLI
    assert task_models.catalog("codex") == old          # one refresh, not two
    release.set()
    for _ in range(3000):
        if task_models.catalog("codex") == new:
            break
        time.sleep(0.02)
    assert task_models.catalog("codex") == new and not task_models._refreshing


def test_a_failed_background_refresh_keeps_the_last_good_list(monkeypatch):
    old = {"old-model": {"label": "Old", "efforts": []}}

    def failing_read(agent):
        task_models._cache[agent] = (time.monotonic() + 30, {})
        return {}

    monkeypatch.setattr(task_models, "_cache", {"claude-code": (0, old)})
    monkeypatch.setattr(task_models, "_read_catalog", failing_read)
    task_models._refresh("claude-code")
    assert task_models.catalog("claude-code") == old


def test_the_gpu_alert_check_does_not_run_nvidia_smi(tmp_path, monkeypatch):
    def no_gpu_query(self):
        raise AssertionError("nvidia-smi must not run for the alert check")

    monkeypatch.setattr(models.LocalModels, "gpus", no_gpu_query)
    assert alerts.local_gpu_busy(models.LocalModels(tmp_path), "en") is False


def test_a_second_app_reuses_the_compiled_templates(tmp_path, monkeypatch):
    # GN-122: compiling the page templates was most of create_app's time, and the
    # test suite builds hundreds of apps.
    import jinja2

    from baton import web
    from baton.config import Settings

    web.create_app(Settings(data_dir=tmp_path / "a", self_update=False))
    compiled = []
    real = jinja2.Environment.compile
    monkeypatch.setattr(jinja2.Environment, "compile",
                        lambda self, *a, **k: compiled.append(1) or real(self, *a, **k))
    app = web.create_app(Settings(data_dir=tmp_path / "b", self_update=False))
    assert compiled == []
    assert app.state.ctx.templates.env.get_template("base.html")


def test_a_changed_template_is_compiled_again():
    import jinja2

    from baton.web import _CompiledTemplates

    cache = _CompiledTemplates()

    def render(source):
        env = jinja2.Environment(loader=jinja2.DictLoader({"page.html": source}), bytecode_cache=cache)
        return env.get_template("page.html").render(n=1)

    assert render("one {{ n }}") == "one 1"
    assert render("one {{ n }}") == "one 1"
    assert render("two {{ n }}") == "two 1"      # new source: new code, never the old one
