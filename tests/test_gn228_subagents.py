"""GN-228: a Telegram notice when a task's agent opens subagents.

Detection from real Claude Code stream-json lines (`tests/stream_lines/claude_subagents.jsonl`,
captured on 2026-12-14 from `claude -p --output-format stream-json --verbose` asked to open two
Haiku subagents in parallel; paths removed and long fields cut), one notice per task, one more
past the threshold, the task page, the setting, and that nothing ever stops the task."""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import quotas, subagents, web
from baton import runner as runner_mod
from baton.agents import extract_summary
from baton.config import Settings
from baton.github import Hub, Project
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse
from baton.task_report import claude_result_text, format_claude_log, format_task_log, task_report

from test_gn226_quota_hold import make_repo, wait

LINES = (Path(__file__).parent / "stream_lines" / "claude_subagents.jsonl").read_text(encoding="utf-8").splitlines()
ONE, TWO = "toolu_01MVGkw3Tm5cUyLvSvdcUeiJ", "toolu_01E5N7zfYbAvx4xEcc4TuNGD"


def running_after_each(lines):
    tracker = subagents.Tracker()
    seen = []
    for line in lines:
        tracker.feed(line)
        seen.append(len(tracker.running))
    return tracker, seen


def agent_call(tid: str, model: str = "", name: str = "Agent") -> str:
    """An Agent tool_use line shaped like the real one (LINES[1]), with another id and model."""
    event = json.loads(LINES[1])
    block = event["message"]["content"][0]
    block["id"], block["name"] = tid, name
    if model:
        block["input"]["model"] = model
    else:
        block["input"].pop("model", None)
    return json.dumps(event)


def notification(tid: str, status: str = "completed") -> str:
    event = json.loads(LINES[12])          # the real system/task_notification line
    event["tool_use_id"], event["task_id"], event["status"] = tid, "task-" + tid, status
    return json.dumps(event)


# ------------------------------------------------------------------ detection (one place)

def test_real_claude_stream_two_background_subagents():
    tracker, seen = running_after_each(LINES)
    # Both start (tool_use + system/task_started), the "Async agent launched" tool_result does not
    # end them, their own messages carry parent_tool_use_id, and task_updated ends each one.
    assert max(seen) == 2 and seen[-1] == 0
    assert seen.index(2) == 5 and seen.index(1) == 1
    assert tracker.peak == 2
    # The model their own messages name wins over the "haiku" alias of the Agent call.
    assert tracker.opened == {ONE: "claude-haiku-5-5", TWO: "claude-haiku-5-5"}


def test_the_alias_counts_until_the_subagents_own_message_names_the_model():
    tracker, _ = running_after_each(LINES[:3])
    assert tracker.running == {ONE: "haiku"}


def test_a_message_with_parent_tool_use_id_alone_counts_as_a_subagent():
    # Following a log from the middle: only the subagent's own message (real line) is seen.
    tracker, seen = running_after_each([LINES[10]])
    assert seen == [1] and tracker.opened == {ONE: "claude-haiku-5-5"}


def test_a_foreground_task_tool_ends_with_its_tool_result():
    result = json.loads(LINES[4])            # the real tool_result line, with a foreground answer
    result["message"]["content"][0]["content"] = [{"type": "text", "text": "Found 3 files."}]
    result["message"]["content"][0]["tool_use_id"] = "toolu_fg"
    tracker, seen = running_after_each([agent_call("toolu_fg", "opus", name="Task"), json.dumps(result)])
    assert seen == [1, 0] and tracker.opened == {"toolu_fg": "opus"}


def test_other_tools_background_shells_and_noise_are_not_subagents():
    bash = json.loads(LINES[1])
    bash["message"]["content"][0].update(name="Bash", id="toolu_bash", input={"command": "pytest -q"})
    shell = json.loads(LINES[3])
    shell.update(task_type="local_bash", tool_use_id="toolu_bash")
    shell.pop("subagent_type")
    tracker, seen = running_after_each([json.dumps(bash), json.dumps(shell), "== Running Claude Code…",
                                        "{not json", '{"type": "assistant", "message": null}', "", LINES[9]])
    assert seen == [0] * 7 and tracker.opened == {}


def test_an_ended_subagent_is_not_opened_again_and_finish_ends_the_rest():
    tracker, _ = running_after_each([agent_call("a"), agent_call("b"), notification("a"), LINES[10].replace(ONE, "a")])
    assert set(tracker.running) == {"b"} and tracker.peak == 2
    tracker.finish()
    assert tracker.running == {} and len(tracker.opened) == 2


def test_only_claude_code_is_read_today():
    assert subagents.detects("claude-code")
    assert not any(subagents.detects(a) for a in ("codex", "gemini", "opencode", "local"))


def test_claude_task_command_prints_stream_json_once():
    cmd = subagents.claude_stream_cmd(["claude", "-p", "--dangerously-skip-permissions"])
    assert cmd[-3:] == ["--output-format", "stream-json", "--verbose"]
    assert subagents.claude_stream_cmd(cmd) == cmd


# ------------------------------------------------------------------ the log stays readable

def test_the_stream_reads_as_a_transcript():
    text = format_claude_log("\n".join(["== Running Claude Code…", *LINES, "== Agent finished (exit code 0)"]))
    lines = text.splitlines()
    assert lines[0] == "== Running Claude Code…" and lines[-1] == "== Agent finished (exit code 0)"
    assert "[init] claude-haiku-5-5" in lines
    assert "[tool] Agent: Reply ONE" in lines
    assert "[subagent] started: Reply ONE (general-purpose)" in lines
    assert "[subagent] completed: Reply TWO" in lines
    assert lines.count("DONE") == 1            # the result repeats the last text: shown once
    assert not any(line.startswith("{") for line in lines)
    assert "ONE" not in lines                  # a subagent's own messages are left out
    assert format_task_log("claude-code", "plain text\n") == "plain text\n"   # older runs unchanged
    assert claude_result_text("\n".join(LINES)) == "DONE"


def test_summary_and_limit_line_are_read_from_the_stream():
    final = json.loads(LINES[-1])
    final["result"] = "Done.\nBATON_SUMMARY_BEGIN\nSummary: it works\nBATON_SUMMARY_END"
    stream = "\n".join([*LINES[:-1], json.dumps(final)])
    assert extract_summary(format_claude_log(stream)) == "Summary: it works"
    task = Task("s", "x/demo", "S", "", "claude-code", "local", 0, status="done")
    log = "== Running Claude Code…\n" + "\n".join([*LINES[:-2], LINES[-1]]) + "\n== Agent finished (exit code 0)\n"
    assert task_report(task, log)["summary"] == "DONE"


# ------------------------------------------------------------------ notices: once, then past the threshold

class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make_watch(task, threshold=3):
    sent, saved = [], []
    clock = Clock()
    watch = subagents.Watch(task, save=lambda t: saved.append(json.loads(json.dumps(t.subagents))),
                            notify=lambda t, kind, info: sent.append((kind, info)),
                            threshold=lambda: threshold, clock=clock)
    return watch, sent, saved, clock


def feed(watch, *lines):
    for line in lines:
        watch.feed(line)
    watch.update()


def a_task(**kw):
    return Task("t", "x/demo", "Revisar", "", "claude-code", "local", 0, status="running", **kw)


def test_one_notice_when_the_first_subagent_opens_and_no_more_for_more_of_them():
    task = a_task()
    watch, sent, saved, clock = make_watch(task)
    feed(watch, *LINES[:3])
    assert sent == []                                   # subagents opened together are counted together
    clock.now += subagents.GROUP_S
    feed(watch, *LINES[3:6])
    assert [kind for kind, _ in sent] == ["first"]
    info = sent[0][1]
    assert info["opened"] == 2 and info["running"] == 2 and info["running_models"] == ["haiku", "haiku"]
    feed(watch, *LINES[6:])
    watch.finish()
    assert len(sent) == 1
    assert task.subagents == {"opened": 2, "running": 0, "peak": 2, "models": {"claude-haiku-5-5": 2},
                              "running_models": [], "notified": ["first"]}
    assert saved[-1] == task.subagents

    # A second run of the same task (a fix round) adds up and sends nothing new.
    again, sent2, _, clock2 = make_watch(task)
    feed(again, *LINES)
    clock2.now += 60
    again.update()
    again.finish()
    assert sent2 == [] and task.subagents["opened"] == 4 and task.subagents["peak"] == 2


def test_the_first_notice_waits_a_little_for_an_unknown_model():
    watch, sent, _, clock = make_watch(a_task())
    feed(watch, agent_call("a"))
    clock.now += subagents.GROUP_S
    watch.update()
    assert sent == []                                    # its model is still unknown
    feed(watch, LINES[10].replace(ONE, "a"))             # its first message names it
    assert sent and sent[0][1]["running_models"] == ["claude-haiku-5-5"]


def test_a_second_notice_past_the_threshold_and_never_a_third():
    watch, sent, _, clock = make_watch(a_task(), threshold=3)
    feed(watch, agent_call("a", "opus"))
    clock.now += subagents.GROUP_S
    watch.update()
    feed(watch, agent_call("b", "opus"), agent_call("c", "opus"))
    assert [k for k, _ in sent] == ["first"]             # 3 at once is not past 3
    feed(watch, agent_call("d", "opus"))
    assert [k for k, _ in sent] == ["first", "threshold"]
    assert sent[1][1]["running"] == 4 and sent[1][1]["threshold"] == 3
    feed(watch, notification("a"), notification("b"), agent_call("e", "opus"), agent_call("f", "opus"),
         agent_call("g", "opus"), agent_call("h", "opus"))
    watch.finish()
    assert len(sent) == 2
    assert watch.task.subagents["opened"] == 8 and watch.task.subagents["peak"] == 6


def test_seven_at_once_like_rv04_is_one_notice():
    watch, sent, _, clock = make_watch(a_task(), threshold=3)
    feed(watch, *(agent_call(f"s{i}", "opus") for i in range(7)))
    clock.now += subagents.GROUP_S
    watch.update()
    assert [k for k, _ in sent] == ["first"] and sent[0][1]["running"] == 7
    feed(watch, agent_call("s8", "opus"))
    assert len(sent) == 1 and watch.task.subagents["notified"] == ["first", "threshold"]


def test_a_run_that_ends_inside_the_wait_still_sends_its_first_notice():
    watch, sent, _, _ = make_watch(a_task())
    feed(watch, agent_call("a", "sonnet"))
    watch.finish()
    assert [k for k, _ in sent] == ["first"] and sent[0][1]["running"] == 1
    assert watch.task.subagents["running"] == 0


def test_a_bad_threshold_setting_falls_back_to_the_default():
    def broken():
        raise RuntimeError("database locked")

    task = a_task()
    sent = []
    watch = subagents.Watch(task, save=lambda t: None, notify=lambda t, k, i: sent.append(i),
                            threshold=broken, clock=Clock(), grace=0)
    feed(watch, *(agent_call(f"x{i}", "opus") for i in range(4)))
    watch.finish()
    assert sent[0]["threshold"] == subagents.DEFAULT_THRESHOLD


def test_failing_notice_or_save_never_reaches_the_task():
    def boom(*a):
        raise RuntimeError("telegram down")

    task = a_task()
    watch = subagents.Watch(task, save=boom, notify=boom, threshold=lambda: 3, grace=0)
    for i in range(5):
        watch.feed(agent_call(f"x{i}"))
    watch.update()
    watch.finish()                                       # no exception
    assert task.subagents["opened"] == 5 and task.subagents["notified"] == ["first", "threshold"]


def test_nothing_without_subagents():
    task = a_task()
    watch, sent, saved, _ = make_watch(task)
    feed(watch, LINES[0], LINES[-1], "plain text")
    watch.finish()
    assert sent == [] and saved == [] and task.subagents == {}


# ------------------------------------------------------------------ the Telegram text

def quota_views():
    now = time.time()
    return [{"provider": "claude", "kind": "5h", "used": 42.4, "age_s": 60, "seen_at": now},
            {"provider": "claude", "kind": "week", "used": 18.0, "age_s": 7200, "seen_at": now},
            {"provider": "codex", "kind": "5h", "used": 99.0, "age_s": 60, "seen_at": now}]


def test_spanish_notice_names_task_repo_count_models_and_quota(tmp_path):
    notifier = Notifier(telegram_bot_token="1:x", telegram_chat_id="2", data_dir=tmp_path, lang="es",
                        app_name="Huo")
    sent = []
    notifier.send_async = lambda title, body, **kw: sent.append((title, body, kw))
    task = a_task()
    info = {"kind": "first", "opened": 3, "running": 3, "threshold": 3,
            "running_models": ["claude-opus-5", "claude-opus-5", ""],
            "quota": subagents.quota_reading("claude-code", quota_views())}
    notifier.notify_subagents(task, info)
    title, body, kw = sent[0]
    assert title == "Huo · Subagentes en una tarea" and kw["severity"] == "warn"
    assert "«Revisar» (x/demo) ha abierto 3 subagentes; 3 en marcha ahora" in body
    assert "(2 × claude-opus-5, 1 × modelo desconocido)" in body
    assert "Cuota de Claude Code: 5 h 42 % usado, semana 18 % usado (leído hace 2 h)." in body
    assert "Es solo un aviso: la tarea sigue." in body and body.endswith("/tasks/t")
    assert not re.search("[\U0001F300-\U0001FAFF☀-➿]", title + body)     # no emoji

    notifier.notify_subagents(task, {**info, "kind": "threshold", "running": 5, "quota": {}})
    title, body, _ = sent[1]
    assert title == "Huo · Más subagentes a la vez"
    assert "tiene ahora 5 subagentes a la vez (más de 3)" in body
    assert "Cuota de Claude Code: 5 h sin lectura, semana sin lectura." in body


def test_the_notice_follows_mutes_and_the_off_switch(tmp_path):
    notifier = Notifier(telegram_bot_token="1:x", telegram_chat_id="2", data_dir=tmp_path, lang="en")
    sent = []
    notifier.send_async = lambda title, body, **kw: sent.append(title)
    info = {"kind": "first", "opened": 1, "running": 1, "running_models": ["opus"], "quota": {}}
    notifier.set_preferences(NotificationPreferences(task_mode="failures"))
    notifier.notify_subagents(a_task(), info)
    assert len(sent) == 1 and sent[0].endswith("Subagents in a task")       # sent under "failures only"
    notifier.set_preferences(NotificationPreferences(muted_repos="x/demo"))
    notifier.notify_subagents(a_task(), info)
    notifier.set_preferences(NotificationPreferences(task_mode="off"))
    notifier.notify_subagents(a_task(), info)
    assert len(sent) == 1


def test_threshold_setting_is_validated():
    assert NotificationPreferences().subagent_threshold == 3 == subagents.DEFAULT_THRESHOLD
    assert NotificationPreferences(subagent_threshold=5).subagent_threshold == 5
    for bad in (0, 51, True, "3"):
        with pytest.raises(ValueError, match="ntf_invalid_threshold"):
            NotificationPreferences(subagent_threshold=bad)


# ------------------------------------------------------------------ a real run is never held up

FAKE_CLAUDE = r"""
import sys, time
sys.stdout.reconfigure(encoding="utf-8")
if "--output-format" not in sys.argv or "stream-json" not in sys.argv or "--verbose" not in sys.argv:
    raise SystemExit(3)
lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
for i, line in enumerate(lines):
    print(line, flush=True)
    if i in (1, 5):
        time.sleep(0.4)
"""


@pytest.mark.parametrize("hook", ["records", "raises"])
def test_a_claude_task_with_subagents_runs_to_the_end(tmp_path, monkeypatch, hook):
    work = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    monkeypatch.setattr(subagents, "GROUP_S", 0.0)
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    r.subagent_poll = 0.05
    r.subagent_threshold = lambda: 1
    r.quota_windows = quota_views
    final = json.loads(LINES[-1])
    final["result"] = "DONE\nBATON_SUMMARY_BEGIN\nSummary: two helpers answered\nBATON_SUMMARY_END"
    stream = tmp_path / "stream.jsonl"
    stream.write_text("\n".join([*LINES[:-1], json.dumps(final)]) + "\n", encoding="utf-8")
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE, encoding="utf-8")
    r._agent_cmd = lambda task, wt: [sys.executable, str(script), str(stream)]
    notices = []

    def on_subagents(task, info):
        notices.append(info)
        if hook == "raises":
            raise RuntimeError("telegram down")

    r.on_subagents = on_subagents
    r.submit(Task("sub", "x/demo", "With helpers", "", "claude-code", "local", 0, branch="baton/sub", base="main"))
    done = wait(store, "sub")
    assert done.status == "no-changes" and done.agent == "claude-code" and done.model == ""
    assert done.summary == "Summary: two helpers answered"
    assert done.subagents["opened"] == 2 and done.subagents["peak"] == 2 and done.subagents["running"] == 0
    kinds = [n["kind"] for n in notices]
    assert kinds[0] == "first" and len(kinds) <= 2 and kinds.count("first") == 1
    assert notices[0]["quota"]["5h"]["used"] == 42.4 and "codex" not in json.dumps(notices[0]["quota"])
    assert "[subagent] started: Reply ONE (general-purpose)" in format_task_log("claude-code", store.read_log("sub"))


# ------------------------------------------------------------------ pages

def _app(tmp_path, monkeypatch, lang="en", **settings):
    project = Project("u/one", "u/one", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        return None

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(Runner, "_run", lambda self, task: None)
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [])
    app = web.create_app(Settings(data_dir=tmp_path, lang=lang, github_token="test", self_update=False,
                                  **settings))
    return app, TestClient(app), TaskStore(tmp_path)


def test_task_page_shows_how_many_and_the_peak(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    assert app.state.ctx.runner.on_subagents == app.state.ctx.notifier.notify_subagents
    record = {"opened": 7, "running": 0, "peak": 7, "models": {"claude-opus-5": 7}, "notified": ["first", "threshold"]}
    store.save(Task("rv", "u/one", "RV-04", "", "claude-code", "local", 1.0, status="done", finished_at=2.0,
                    subagents=record))
    assert store.get("rv").subagents == record
    page = client.get("/tasks/rv").text
    assert "Subagents: opened 7, at most 7 at once" in page
    store.save(Task("plain", "u/one", "Plain", "", "codex", "local", 1.0, status="done", finished_at=2.0))
    assert "data-subagents" not in client.get("/tasks/plain").text


def test_threshold_is_set_in_notification_settings(tmp_path, monkeypatch):
    app, client, _ = _app(tmp_path, monkeypatch, lang="es", telegram_bot_token="dummy-token",
                          telegram_chat_id="1")
    monkeypatch.setattr(app.state.ctx.machines, "list_machines", lambda: [])
    form = {"task_mode": "all", "quiet_start": "23:00", "quiet_end": "07:30", "quiet_zone": "Europe/Madrid",
            "muted_repos": "", "chats": "on", "subagent_threshold": "5", "csrf": app.state.ctx.csrf_token}
    assert client.post("/machines/notify/preferences", data=form, follow_redirects=False).status_code == 303
    notifier = app.state.ctx.notifier
    assert notifier.preferences.subagent_threshold == 5
    assert app.state.ctx.runner.subagent_threshold() == 5
    assert 'name="subagent_threshold"' in client.get("/settings").text
    bad = client.post("/machines/notify/preferences", data=form | {"subagent_threshold": "cero"})
    assert bad.status_code == 400 and "entre 1 y 50" in bad.text
    assert notifier.preferences.subagent_threshold == 5
