"""GN-71: detailed Telegram task reports built from the agent's report sections."""

from __future__ import annotations

import json
import re

import httpx
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.notify import Notifier
from baton.notify_report import (
    BUDGET, TELEGRAM_LIMIT, build_task_html, check_passed, clip, fit_task_html, items, verify_criteria,
)
from baton.task_store import Task, TaskStore

WORD = "lorem"


def _long(n_words: int) -> str:
    return " ".join(f"{WORD}{i}" for i in range(n_words))


def _report(*, extra_changes: int = 7, long_words: int = 0) -> str:
    changes = "\n".join(f"- Change number {i}" for i in range(1, extra_changes + 1))
    summary = "Rebuilt the Telegram notice. " + _long(long_words)
    return (
        f"Summary: {summary}\n"
        f"Changes:\n{changes}\n- Map: ticked GN-64 2026-11-30 Obsolete: covered by GN-71\n"
        "Checks:\n- pytest -q: 812 passed, 0 failed\n- ruff: 2 errors in notify.py\n"
        "Next:\n- (Marco) Send a test message from /machines"
    )


def _task(**kw) -> Task:
    base = dict(
        id="20261130-gn-71", repo="Marcobm1/baton", title="[GN-71] Longer Telegram task reports",
        details="Build the message.\nVerify: tests for done and failed tasks. Recommended: claude-code, opus",
        agent="claude-code", where="local", created_at=1000.0, started_at=1000.0, finished_at=1754.0,
        status="done", model="opus", effort="medium", summary=_report(),
        pr_url="https://github.com/Marcobm1/baton/pull/160", status_task_id="GN-71",
    )
    base.update(kw)
    return Task(**base)


def _plain(html_text: str) -> str:
    """What Telegram shows: tags removed, entities decoded (for limit checks)."""
    text = re.sub(r"<[^>]+>", "", html_text)
    return text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def test_done_task_shows_summary_goals_changes_map_next_and_facts():
    n = Notifier(lang="en", public_url="https://pc.tail1234.ts.net/")
    text = n.format_task_html(_task())
    assert text.startswith("<b>✅ Huo · Done</b> · Marcobm1/baton")
    assert "Rebuilt the Telegram notice." in text
    assert "🤖 claude-code · opus · medium" in text and "⏱ Duration: 12m 34s" in text
    # Goals met: each check, and the task's own Verify criteria.
    assert "✅ pytest -q: 812 passed, 0 failed" in text
    assert "❌ ruff: 2 errors in notify.py" in text
    assert "❌ <i>Task check:</i> tests for done and failed tasks." in text
    # Up to five changes, then "+N more"; Map lines in their own section.
    assert "• Change number 5" in text and "Change number 6" not in text
    assert "<i>+2 more</i>" in text
    assert "<b>Map</b>\n• ticked GN-64 2026-11-30 Obsolete: covered by GN-71" in text
    assert "<b>Next for you</b>\n• (Marco) Send a test message from /machines" in text
    assert '<a href="https://github.com/Marcobm1/baton/pull/160">PR waiting for merge</a>' in text
    assert '<a href="https://pc.tail1234.ts.net/tasks/20261130-gn-71">Open the task</a>' in text


def test_merged_task_with_passing_checks_meets_its_verify_criteria_and_names_next_in_chain():
    nxt = _task(id="next-run", title="Review task maps", status="queued", status_task_id="GN-69")
    n = Notifier(lang="es", next_in_chain=lambda task: nxt)
    report = "Resumen: hecho.\nComprobaciones:\n- pytest -q: 15 passed\n- Real message: ✅"
    text = n.format_task_html(_task(merged=True, summary=report))
    assert text.startswith("<b>✅ Huo · Fusionada</b>")
    assert "✅ <i>Comprobación de la tarea:</i>" in text
    assert "PR fusionada" in text
    assert "⛓ Siguiente de la cadena: [GN-69] Review task maps (en cola)" in text
    assert 'href="http://127.0.0.1:8787/tasks/20261130-gn-71"' in text


def test_failed_task_shows_error_and_the_step_where_it_stopped():
    n = Notifier(lang="en")
    task = _task(status="failed", summary="", pr_url="", message="Tests failed: 3 errors <in> test_x & y",
                 steps=["22:28:10 Creating worktree", "22:31:02 Running pytest -q"])
    text = n.format_task_html(task)
    assert text.startswith("<b>❌ Huo · Failed</b>")
    assert "<b>Error:</b> Tests failed: 3 errors &lt;in&gt; test_x &amp; y" in text
    assert "<b>Stopped at:</b> Running pytest -q" in text
    assert "❌ <i>Task check (no checks reported):</i>" in text


def test_chain_stopped_task_says_why():
    n = Notifier(lang="en")
    task = _task(status="cancelled", summary="", pr_url="", started_at=None, finished_at=None,
                 message="Chain stopped because GN-70 was failed.")
    text = n.format_task_html(task)
    assert text.startswith("<b>⏸ Huo · Chain stopped</b>")
    assert "<b>Error:</b> Chain stopped because GN-70 was failed." in text
    assert "Duration" not in text


def test_agent_text_is_escaped_so_it_cannot_inject_markup():
    n = Notifier(lang="en", app_name="Huo & co")
    report = ('Summary: use <b>bold</b> & <a href="x">links</a>\n'
              "Changes:\n- added <script>\nNext:\n- check a < b > c")
    text = n.format_task_html(_task(title="Fix <i> & </i>", summary=report))
    assert "<script>" not in text and '<a href="x">' not in text
    assert "use &lt;b&gt;bold&lt;/b&gt; &amp; &lt;a" in text
    assert "<b>Fix &lt;i&gt; &amp; &lt;/i&gt;</b>" in text
    assert "Huo &amp; co" in text
    assert "a &lt; b &gt; c" in text
    # Only Baton's own tags remain.
    assert set(re.findall(r"</?([a-z]+)", text)) <= {"b", "i", "a"}


def test_long_reports_stay_under_telegrams_limit_and_never_cut_mid_word():
    n = Notifier(lang="en", next_in_chain=lambda task: None)
    huge = _report(extra_changes=40, long_words=3000)
    huge = huge.replace("Next:\n", "Next:\n" + "\n".join(f"- step {_long(60)}" for _ in range(20)) + "\n")
    for status in ("done", "failed", "cancelled"):
        task = _task(status=status, summary=huge, message=_long(800), steps=[f"10:00:00 {_long(200)}"])
        assert len(build_task_html(task, task_url="http://x/tasks/1")) > TELEGRAM_LIMIT  # needs trimming
        text = n.format_task_html(task)
        assert len(text) <= BUDGET < TELEGRAM_LIMIT
        assert len(_plain(text)) <= TELEGRAM_LIMIT
        assert "Open the task" in text   # the link survives trimming
        # Every word in the message is whole: trimmed text ends with "…" after a full word.
        for word in re.findall(rf"{WORD}\d*", _plain(text)):
            assert re.fullmatch(rf"{WORD}\d+", word), word
    # Tags stay balanced after trimming.
    for tag in ("b", "i", "a"):
        assert text.count(f"<{tag}") == text.count(f"</{tag}>")


def test_fit_drops_whole_lines_when_caps_are_not_enough():
    task = _task(summary=_report(extra_changes=5))
    text = fit_task_html(task, limit=300, task_url="http://x/tasks/1")
    assert len(text) <= 300 or text.count("\n") <= 1
    for tag in ("b", "i", "a"):
        assert text.count(f"<{tag}") == text.count(f"</{tag}>")


def test_helpers():
    assert clip("alpha beta gamma", 12) == "alpha beta…"
    assert clip("short", 10) == "short"
    assert items("- one\n  continued\n* two\n3. three\nplain") == ["one continued", "two", "three", "plain"]
    assert check_passed("pytest: 10 passed, 0 failed") and check_passed("no errors")
    assert not check_passed("1 failed, 9 passed") and not check_passed("Could not run the browser")
    assert check_passed("120 passed, 3 skipped")
    assert verify_criteria("Do X.\nVerify: a test\nfor Y. Recommended: codex") == "a test for Y."
    assert verify_criteria("no criteria here") == ""


def _capture(calls):
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append({"url": str(request.url), "json": json.loads(request.content or b"{}")})
        return httpx.Response(200, json={"ok": True})
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def test_telegram_gets_html_and_webhook_keeps_its_short_plain_message(tmp_path):
    calls: list[dict] = []
    n = Notifier(telegram_bot_token="tok", telegram_chat_id="1", webhook_url="https://ntfy.example/t",
                 data_dir=tmp_path, client_factory=_capture(calls))
    task = _task()
    title, body = n.format_task(task)
    ok, _ = n.send_sync(title, body, telegram_html=n.format_task_html(task))
    assert ok
    tg, wh = calls
    assert tg["json"]["parse_mode"] == "HTML" and "<b>Summary</b>" in tg["json"]["text"]
    assert wh["json"] == {"title": title, "message": body, "severity": "info", "source": "baton"}


def test_html_refused_by_telegram_falls_back_to_the_short_plain_message(tmp_path):
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        sent.append(payload)
        return httpx.Response(400 if "parse_mode" in payload else 200, json={})

    n = Notifier(telegram_bot_token="tok", telegram_chat_id="1",
                 client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    ok, msgs = n.send_sync("T", "B", telegram_html="<b>broken")
    assert ok and msgs == ["Telegram: ok"]
    assert "parse_mode" not in sent[-1] and sent[-1]["text"] == "T\nB"


def test_short_style_is_saved_and_sends_the_old_one_line_notice(tmp_path):
    n = Notifier(telegram_bot_token="tok", telegram_chat_id="1", data_dir=tmp_path)
    assert n.style == "detailed"           # default
    n.set_style("short")
    assert Notifier(data_dir=tmp_path).style == "short"   # survives a restart
    calls: list[dict] = []
    n._client_factory = _capture(calls)
    ok, _ = n.send_test()
    assert ok and "parse_mode" not in calls[0]["json"]
    n.set_style("detailed")
    ok, _ = n.send_test()
    sample = calls[1]["json"]
    assert sample["parse_mode"] == "HTML" and "Test notification" in sample["text"]
    assert "<b>Summary</b>" in sample["text"] and "&lt;, &gt; and &amp;" in sample["text"]


def test_settings_form_switches_the_style(tmp_path):
    app = web.create_app(Settings(data_dir=tmp_path, lang="en", self_update=False,
                                  telegram_bot_token="tok", telegram_chat_id="1"))
    with TestClient(app) as client:
        page = client.get("/machines").text
        assert 'value="detailed" checked' in page and "Telegram task reports" in page
        csrf = app.state.ctx.csrf_token
        assert client.post("/machines/notify/style", data={"csrf": "bad", "style": "short"}).status_code == 403
        assert client.post("/machines/notify/style", data={"csrf": csrf, "style": "loud"}).status_code == 400
        r = client.post("/machines/notify/style", data={"csrf": csrf, "style": "short"})
        assert r.status_code == 200 and "Telegram report style saved." in r.text
        assert 'value="short" checked' in r.text
    assert app.state.ctx.notifier.style == "short"


def test_next_in_chain_finds_the_task_that_waits_for_this_one(tmp_path):
    store = TaskStore(tmp_path)
    done = _task(id="a")
    other = _task(id="b", status="queued", predecessor_runs=["zzz"])
    waiting = _task(id="c", status="queued", predecessor_runs=["a"], status_task_id="GN-72")
    store.save_many([done, other, waiting])
    assert web.next_in_chain(store, done).id == "c"
    assert web.next_in_chain(store, _task(id="a", status_task_id="")) is None
