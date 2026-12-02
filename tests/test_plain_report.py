"""GN-99: Telegram task reports rewritten in plain language by a small model,
with a fallback queue. Every model here is fake: no CLI is ever started."""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import plain_report, web
from baton.config import Settings
from baton.notify import Notifier
from baton.plain_report import (
    DEFAULT_QUEUE,
    PlainReports,
    QueueEntry,
    RewriteError,
    parse_queue,
    report_input,
)
from baton.plain_report import run_model as real_run_model  # conftest replaces the module's one

TOKEN = "123456:SECRET-bot-token"
ANSWER = (
    "De qué iba la tarea: que los avisos de Telegram se entiendan sin saber programar.\n"
    "Qué ha pasado: los avisos de Telegram ahora se entienden.\n"
    "**Por qué importa:** lees el resultado sin abrir GitHub <b>ya</b>.\n"
    "Qué tienes que hacer: nada."
)


def _task(**over):
    base = dict(
        id="t1", repo="owner/repo", status="done", merged=True, title="[GN-99] Plain reports",
        agent="claude-code", model="opus", effort="high", started_at=100.0, created_at=90.0,
        finished_at=400.0, message="", steps=[], pr_url="https://github.com/owner/repo/pull/208",
        details="Verify: fake models for the rewrite.", artifacts=[],
        summary=("Summary: added `plain_report.py` and wired it into notify.\n"
                 "Changes:\n- New module\nChecks:\n- pytest -q: 10 passed, 0 failed\n"
                 "Next:\n- Nothing"),
    )
    base.update(over)
    return SimpleNamespace(**base)


class FakeModels:
    """A runner: `script` maps 'agent model' to an answer or an exception."""

    def __init__(self, script=None, default=ANSWER):
        self.script = script or {}
        self.default = default
        self.calls: list[tuple[str, str, str]] = []

    def __call__(self, entry, report, *, lang, timeout):
        self.calls.append((entry.line, report, lang))
        out = self.script.get(entry.line, self.default)
        if isinstance(out, Exception):
            raise out
        return out


def _capture(sent: list[dict], done: threading.Event | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        if done is not None:
            done.set()
        return httpx.Response(200, json={"ok": True})
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def _notifier(tmp_path, runner, *, quota_left=None, **kw):
    plain = PlainReports(tmp_path, runner=runner, quota_left=quota_left)
    sent: list[dict] = []
    done = threading.Event()
    n = Notifier(telegram_bot_token=TOKEN, telegram_chat_id="1", data_dir=tmp_path, lang="es",
                 public_url="https://pc.example.ts.net", client_factory=_capture(sent, done),
                 plain=plain, **kw)
    return n, sent, done


def _notify(n, sent, done, task) -> dict:
    n.notify_task(task)
    assert done.wait(5), "no message was sent"
    done.clear()
    return sent[-1]


# ------------------------------------------------------------------ the rewrite
def test_first_model_rewrites_the_report_and_is_named_in_small_print(tmp_path):
    models = FakeModels()
    n, sent, done = _notifier(tmp_path, models)
    msg = _notify(n, sent, done, _task())
    text = msg["text"]
    assert msg["parse_mode"] == "HTML"
    assert models.calls[0][0] == "claude-code claude-sonnet-5-5" and models.calls[0][2] == "es"
    # What the task was for comes first, right under the title.
    assert ("<b>[GN-99] Plain reports</b>\n" in text
            and text.index("<b>De qué iba la tarea</b>") < text.index("<b>Qué ha pasado</b>"))
    assert "<b>De qué iba la tarea</b>\nque los avisos de Telegram se entiendan" in text
    assert "<b>Qué ha pasado</b>\nlos avisos de Telegram ahora se entienden." in text
    assert "<b>Por qué importa</b>" in text and "<b>Qué tienes que hacer</b>\nnada." in text
    # The model's own markup is data: escaped, never sent as Telegram HTML.
    assert "&lt;b&gt;ya&lt;/b&gt;" in text and "**" not in text
    # Header and links stay exactly as in today's report.
    assert text.startswith("<b>✅ Huo · Fusionada</b> · owner/repo\n<b>[GN-99] Plain reports</b>")
    assert '<a href="https://github.com/owner/repo/pull/208">PR fusionada</a>' in text
    assert '<a href="https://pc.example.ts.net/tasks/t1">Abrir la tarea</a>' in text
    assert text.endswith("<i>Reescrito por Claude Sonnet 5.5 (Claude Code)</i>")
    assert n.plain.last["ok"] and n.plain.last["model"] == "Claude Sonnet 5.5 (Claude Code)"


def test_the_model_reads_only_the_report_text():
    text = report_input(_task(status="failed", merged=False, message="pytest crashed",
                              steps=["12:00:01 Running tests"]))
    assert "Title: [GN-99] Plain reports" in text and "Result: failed" in text
    assert "Pull request: open, waiting for merge (#208)" in text
    assert "Error: pytest crashed" in text and "Stopped at: Running tests" in text
    assert "Checks:\n- pytest -q: 10 passed" in text and "The task's own check: fake models" in text
    assert "Next:\n- Nothing" in text
    assert "What the task asked for:\nVerify: fake models for the rewrite." in text


def test_the_model_reads_the_task_description_without_the_recommendation():
    details = ("Make Telegram reports readable for the owner.\n\n\n\nKeep the links.\n"
               "Recommended: claude-code, opus, high")
    text = report_input(_task(details=details))
    assert "What the task asked for:\nMake Telegram reports readable for the owner. Keep the links.\n" in text
    assert "Recommended" not in text
    assert text.index("What the task asked for") < text.index("Summary:")
    # A long description is cut so the agent's own report still fits.
    long = report_input(_task(details="x" * 5000))
    assert "x" * plain_report.DESCRIPTION_LIMIT not in long and "Summary:" in long
    assert "What the task asked for" not in report_input(_task(details=""))


def test_the_prompt_asks_for_what_the_task_was_for_first():
    text = plain_report.prompt("es", "<report> below")
    assert "exactly these four parts" in text
    assert text.index("De qué iba la tarea:") < text.index("Qué ha pasado:")


def test_a_failing_model_falls_back_to_the_next_one(tmp_path):
    models = FakeModels({
        "claude-code claude-sonnet-5-5": RewriteError("Claude Code CLI not found"),
        "claude-code claude-haiku-5-5": RewriteError("no answer within 60 s"),
    })
    n, sent, done = _notifier(tmp_path, models)
    text = _notify(n, sent, done, _task())["text"]
    assert [c[0] for c in models.calls] == [
        "claude-code claude-sonnet-5-5", "claude-code claude-haiku-5-5", "codex gpt-6-luna"]
    assert text.endswith("<i>Reescrito por GPT 6 Luna (Codex)</i>")
    assert n.plain.last["skipped"] == [
        "claude-code claude-sonnet-5-5: Claude Code CLI not found",
        "claude-code claude-haiku-5-5: no answer within 60 s",
    ]


def test_a_provider_under_the_quota_floor_is_skipped_without_a_call(tmp_path):
    models = FakeModels()
    left = {"claude-code": 4.0, "codex": None, "opencode": 80.0}
    n, sent, done = _notifier(tmp_path, models, quota_left=lambda agent, model: left[agent])
    _notify(n, sent, done, _task())
    assert [c[0] for c in models.calls] == ["codex gpt-6-luna"]   # unknown quota: tried
    assert n.plain.last["skipped"][0].endswith("quota 4% left, below the 10% floor")


def test_when_every_model_fails_todays_report_goes_out_unchanged(tmp_path):
    models = FakeModels(default=RewriteError("exit code 1"))
    n, sent, done = _notifier(tmp_path, models)
    task = _task()
    text = _notify(n, sent, done, task)["text"]
    assert len(models.calls) == len(DEFAULT_QUEUE)
    assert text == n.format_task_html(task)
    assert "Reescrito" not in text and not n.plain.last["ok"]


def test_an_unexpected_runner_crash_also_falls_back(tmp_path):
    models = FakeModels(default=RuntimeError("boom"))
    n, sent, done = _notifier(tmp_path, models)
    task = _task()
    assert _notify(n, sent, done, task)["text"] == n.format_task_html(task)


def test_masking_runs_before_and_after_the_rewrite(tmp_path):
    leaked = f"Qué ha pasado: el token {TOKEN} aparece.\nPor qué importa: x\nQué tienes que hacer: nada"
    models = FakeModels(default=leaked)
    n, sent, done = _notifier(tmp_path, models)
    text = _notify(n, sent, done, _task(summary=f"Summary: printed {TOKEN} by mistake"))["text"]
    assert TOKEN not in models.calls[0][1] and "***" in models.calls[0][1]
    assert TOKEN not in text and "el token *** aparece" in text


def test_the_same_task_is_rewritten_only_once(tmp_path):
    models = FakeModels()
    n, sent, done = _notifier(tmp_path, models)
    task = _task()
    first = _notify(n, sent, done, task)["text"]
    second = _notify(n, sent, done, task)["text"]
    assert first == second and len(models.calls) == 1


def test_off_switch_and_short_style_never_call_a_model(tmp_path):
    models = FakeModels()
    n, sent, done = _notifier(tmp_path, models)
    n.plain.set_enabled(False)
    assert PlainReports(tmp_path).enabled is False            # survives a restart
    task = _task()
    assert _notify(n, sent, done, task)["text"] == n.format_task_html(task)
    n.plain.set_enabled(True)
    n.set_style("short")
    assert "parse_mode" not in _notify(n, sent, done, task)
    assert models.calls == []


def test_the_test_message_shows_a_rewritten_sample(tmp_path):
    models = FakeModels()
    n, sent, _ = _notifier(tmp_path, models)
    ok, _ = n.send_test()
    assert ok and "Reescrito por Claude Sonnet 5.5" in sent[-1]["text"]


def test_without_a_fake_no_real_model_runs_in_tests(tmp_path):
    # conftest replaces the real runner: the rewrite fails, nothing is started.
    assert PlainReports(tmp_path).rewrite(_task()) is None


# ------------------------------------------------------------------ the queue
def test_queue_parsing_and_persistence(tmp_path):
    assert parse_queue("claude-code claude-sonnet-5-5\n# comment\n\nopencode local-qwen/qwen3.8-27b") == [
        QueueEntry("claude-code", "claude-sonnet-5-5"), QueueEntry("opencode", "local-qwen/qwen3.8-27b")]
    for bad, why in (("gemini gemini-4-neon", "Gemini is left out"), ("ollama qwen", "unknown agent"),
                     ("codex", "write the agent and the model"), ("codex gpt;rm", "not a model name"),
                     ("", "empty")):
        with pytest.raises(ValueError, match=why):
            parse_queue(bad)
    plain = PlainReports(tmp_path)
    assert plain.queue == list(DEFAULT_QUEUE) and plain.enabled
    plain.set_queue("codex gpt-6-luna\nclaude-code claude-haiku-5-5")
    assert PlainReports(tmp_path).queue_text == "codex gpt-6-luna\nclaude-code claude-haiku-5-5"
    assert QueueEntry("opencode", "local-qwen/qwen3.8-27b").label == "Qwen 3.8 27b (OpenCode, local-qwen)"


def test_machines_page_saves_the_switch_and_the_queue(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, lang="en", self_update=False,
                                  telegram_bot_token="tok", telegram_chat_id="1"))
    with TestClient(app) as client:
        page = client.get("/machines").text
        assert "Plain reports" in page and "claude-code claude-sonnet-5-5" in page
        assert 'name="enabled" value="on" checked' in page
        csrf = app.state.ctx.csrf_token
        url = "/machines/notify/plain"
        assert client.post(url, data={"csrf": "bad", "queue": "codex gpt-6-luna"}).status_code == 403
        r = client.post(url, data={"csrf": csrf, "enabled": "on", "queue": "gemini gemini-4-neon"})
        assert r.status_code == 400 and "Gemini is left out" in r.text and "gemini gemini-4-neon" in r.text
        r = client.post(url, data={"csrf": csrf, "queue": "codex gpt-6-luna"})   # box unticked = off
        assert r.status_code == 200 and "Plain report settings saved." in r.text
        plain = app.state.ctx.notifier.plain
        assert not plain.enabled and plain.queue_text == "codex gpt-6-luna"
        client.post(url, data={"csrf": csrf, "enabled": "on", "queue": "", "reset": "1"})
        assert plain.enabled and plain.queue == list(DEFAULT_QUEUE)


# ------------------------------------------------------------------ the real runner
@pytest.fixture
def fake_cli(monkeypatch):
    seen: dict = {}

    def run(argv, **kw):
        seen.update(argv=argv, **kw)
        if "-o" in argv:
            Path(argv[argv.index("-o") + 1]).write_text("Codex answer", encoding="utf-8")
        if "--file" in argv:
            seen["file"] = (Path(kw["cwd"]) / "report.txt").read_text(encoding="utf-8")
            seen["config"] = json.loads(kw["env"]["OPENCODE_CONFIG_CONTENT"])
        return subprocess.CompletedProcess(argv, seen.get("code", 0), stdout=" Answer \n", stderr="")

    monkeypatch.setattr(plain_report.subprocess, "run", run)
    monkeypatch.setattr(plain_report, "_bin", lambda agent: {"opencode": "C:/bin/opencode.exe"}.get(agent, agent))
    return seen


def test_claude_gets_no_tools_and_reads_the_report_on_stdin(fake_cli):
    out = real_run_model(QueueEntry("claude-code", "claude-sonnet-5-5"), "SECRET REPORT", lang="es")
    argv = fake_cli["argv"]
    assert out == "Answer"
    assert argv[:4] == ["claude-code", "-p", "--model", "claude-sonnet-5-5"]
    assert argv[argv.index("--tools") + 1] == "" and "--strict-mcp-config" in argv
    assert not any("SECRET REPORT" in a for a in argv) and "SECRET REPORT" in fake_cli["input"]
    assert fake_cli["timeout"] == 60 and "Spanish" in fake_cli["input"]
    assert not any(k.startswith("BATON_") for k in fake_cli["env"])


def test_codex_is_read_only_and_answers_through_its_last_message_file(fake_cli):
    out = real_run_model(QueueEntry("codex", "gpt-6-luna"), "REPORT", lang="en")
    argv = fake_cli["argv"]
    assert out == "Codex answer"
    assert argv[argv.index("-s") + 1] == "read-only" and argv[-1] == "-" and "REPORT" in fake_cli["input"]


def test_opencode_gets_the_report_as_a_file_and_a_deny_everything_agent(fake_cli, monkeypatch):
    real_run_model(QueueEntry("opencode", "opencode-go/glm-5.3"), "REPORT TEXT", lang="en")
    argv = fake_cli["argv"]
    # OpenCode does not resolve --file against the working folder: an absolute path.
    assert Path(argv[argv.index("--file") + 1]) == Path(fake_cli["cwd"]) / "report.txt"
    assert Path(argv[argv.index("--file") + 1]).is_absolute()
    assert fake_cli["file"] == "REPORT TEXT" and not any("REPORT TEXT" in a for a in argv)
    assert fake_cli["config"]["agents"]["baton-helper"]["permissions"][0] == {
        "action": "*", "resource": "*", "effect": "deny"}
    monkeypatch.setattr(plain_report, "_bin", lambda agent: "C:/npm/opencode.cmd")
    with pytest.raises(RewriteError, match=".cmd wrapper"):
        real_run_model(QueueEntry("opencode", "opencode-go/glm-5.3"), "REPORT", lang="en")


def test_runner_failures_become_rewrite_errors(fake_cli, monkeypatch):
    fake_cli["code"] = 1
    with pytest.raises(RewriteError, match="exit code 1"):
        real_run_model(QueueEntry("claude-code", "claude-haiku-5-5"), "R", lang="en")

    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    monkeypatch.setattr(plain_report.subprocess, "run", slow)
    with pytest.raises(RewriteError, match="no answer within 60 s"):
        real_run_model(QueueEntry("claude-code", "claude-haiku-5-5"), "R", lang="en")
    monkeypatch.setattr(plain_report, "_bin", lambda agent: None)
    with pytest.raises(RewriteError, match="Codex CLI not found"):
        real_run_model(QueueEntry("codex", "gpt-6-luna"), "R", lang="en")
