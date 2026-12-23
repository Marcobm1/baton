"""GN-110: task rows as three-line cards, and running / last step / took times."""
import html
import os
import re
import time

import pytest
from fastapi.testclient import TestClient

from baton import runner as runner_mod, task_card, web
from baton.config import Settings
from baton.github import Hub
from baton.i18n import strings
from baton.routes.tasks import _task_snapshot
from baton.runner import Task

EN = strings("en", "Huo")
ES = strings("es", "Huo")


def _task(tid, **kw):
    base = dict(id=tid, repo="u/demo", title=f"Task {tid}", details="", agent="claude-code", where="local",
                created_at=time.time() - 3600, model="opus")
    return Task(**{**base, **kw})


def _stamp(ts):
    return time.strftime("%H:%M:%S", time.localtime(ts))


@pytest.fixture
def app(tmp_path, monkeypatch):
    async def load(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", load)

    def make(lang="en"):
        client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang=lang)))
        return client, runner_mod.TaskStore(tmp_path)
    return make


def _touch(store, tid, ts):
    """A log for the task, last written at `ts`."""
    path = store.log_path(tid)
    path.write_text("== Running claude-code\n", encoding="utf-8")
    os.utime(path, (ts, ts))


def _row(page, title):
    """The <li> of the row whose title is `title`."""
    start = page.index(f">{title}</a>")
    return page[page.rindex("<li", 0, start):page.index("</li>", start)]


def _text(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


# ------------------------------------------------------------------ pure helpers

def test_durations_and_relative_times():
    assert [task_card.short_duration(s) for s in (0, 45, 240, 3900, 2 * 86400 + 3 * 3600)] == \
        ["0s", "45s", "4m", "1h 05m", "2d 3h"]
    now = 1_800_000_000.0
    assert task_card.relative_time(now - 10, now, EN) == "just now"
    assert task_card.relative_time(now - 300, now, EN) == "5m ago"
    assert task_card.relative_time(now - 300, now, ES) == "hace 5m"
    assert task_card.relative_time(now - 3 * 3600, now, EN) == "3h ago"
    assert task_card.relative_time(now - 2 * 86400, now, EN) == "2d ago"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", task_card.relative_time(now - 30 * 86400, now, EN))


def test_steps_lose_their_stamp_and_give_their_time():
    now = time.time()
    step = f"{_stamp(now - 180)} Running claude-code…"
    assert task_card.step_text(step) == "Running claude-code…"
    assert abs(task_card.step_time(step, now) - (now - 180)) < 2
    assert task_card.step_time("no stamp here", now) is None
    # A stamp later than now is from yesterday (a run that went past midnight).
    later = f"{_stamp(now + 3 * 3600)} x"
    assert task_card.step_time(later, now) < now


def test_last_step_uses_the_log_when_it_is_newer():
    now = time.time()
    task = _task("a", status="running", started_at=now - 1800, steps=[f"{_stamp(now - 1500)} Running…"])
    assert abs(task_card.last_activity(task, None, now) - (now - 1500)) < 2
    assert task_card.last_activity(task, now - 60, now) == now - 60          # the agent is still writing
    no_steps = _task("b", status="running", started_at=now - 900)
    assert task_card.last_activity(no_steps, None, now) == now - 900


@pytest.mark.parametrize("message,kind", [
    ("The agent took longer than 60 minutes and was stopped.", "timeout"),
    ("The agent stopped with exit code 1; see the log.", "exit"),
    ("Chain stopped because GN-1 was failed.", "chain"),
    ("Stopped because GPU temperature exceeded 85 °C. Existing work was preserved.", "hot"),
    ("Huo stopped while this task was running.", "interrupted"),
    ("Claude usage limit reached", "quota"),
    ("Policy violation: unexpected worktree changes: a", "policy"),
    ("fatal: something git said", ""),
])
def test_failure_words(message, kind):
    assert task_card.failure_kind(message) == kind
    if kind:
        assert EN[f"fail_{kind}"] and ES[f"fail_{kind}"]


def test_summary_first_line():
    structured = "Summary: **Added** the [login](https://x) page.\nChanges:\n- a\nChecks:\n- pytest"
    assert task_card.summary_line(structured) == "Added the login page."
    assert task_card.summary_line("\n# Title\n- second") == "Title"
    assert task_card.summary_line("") == ""


def test_your_turn_means_an_open_pr_or_an_owner_checkpoint():
    assert task_card.needs_owner(_task("a", status="done", pr_url="https://github.com/u/demo/pull/1"))
    assert not task_card.needs_owner(_task("b", status="done", pr_url="https://github.com/u/demo/pull/1", merged=True))
    assert not task_card.needs_owner(_task("c", status="done"))
    gate = _task("d", status="queued", message="Waiting at an owner checkpoint.")
    assert task_card.needs_owner(gate)
    assert task_card.card(gate, time.time(), EN)["line2"] == {"kind": "turn"}


# ------------------------------------------------------------------ the list

def test_rows_for_each_state(app):
    client, store = app("en")
    now = time.time()
    store.save_many([
        _task("timeout", status="failed", started_at=now - 3900, finished_at=now - 300,
              message="The agent took longer than 60 minutes and was stopped."),
        _task("oddfail", status="failed", started_at=now - 600, finished_at=now - 400, message="fatal: bad ref"),
        _task("openpr", status="done", started_at=now - 900, finished_at=now - 660,
              pr_url="https://github.com/u/demo/pull/7", message="Done: review the pull request."),
        _task("merged", status="done", started_at=now - 900, finished_at=now - 660, merged=True,
              pr_url="https://github.com/u/demo/pull/8",
              summary="Summary: Added the login page.\nChanges:\n- one\nChecks:\n- pytest"),
        _task("nochange", status="no-changes", message="The agent finished without changing anything."),
    ])
    # Saved after start-up: a restart marks running tasks as failed.
    store.save(_task("run", status="running", started_at=now - 360,
                     steps=[f"{_stamp(now - 200)} Worktree on branch baton/x", f"{_stamp(now - 120)} Running Claude Code…"]))
    _touch(store, "run", now - 120)
    page = client.get("/tasks").text

    row = _row(page, "Task timeout")
    assert 'class="task-row st-failed task-card' in row
    # GN-155: "Later" closes the first line of a failed row.
    assert _text(row).startswith("Task timeout 5m ago Later Timed out u/demo · Claude Code · opus · ran 1h 00m")
    assert "datetime=" in row

    assert "Failed · fatal: bad ref" in _text(_row(page, "Task oddfail"))

    row = _row(page, "Task openpr")
    assert "Your turn · PR open ↗" in _text(row) and 'href="https://github.com/u/demo/pull/7"' in row
    assert row.count("pull/7") == 1          # the PR link is not repeated on line 3
    assert "ran 4m" in _text(row)

    row = _text(_row(page, "Task merged"))
    assert "Done · Added the login page." in row and "PR ↗" in row and "Your turn" not in row

    assert "No changes · The agent finished without changing anything." in _text(_row(page, "Task nochange"))

    row = _row(page, "Task run")
    text = _text(row)
    # HX-125: what it does and for how long, once, as in the list of chats.
    assert text.startswith("Task run Working 6m Running Claude Code…") and "ago" not in text and text.count("6m") == 1
    assert "stale" not in row                 # the last step was 2 minutes ago


def test_running_row_turns_amber_after_ten_quiet_minutes(app):
    client, store = app("en")
    now = time.time()
    store.save(_task("quiet", status="running", started_at=now - 1800, steps=[f"{_stamp(now - 1700)} Running…"]))
    _touch(store, "quiet", now - 700)
    row = _row(client.get("/tasks").text, "Task quiet")
    assert "is-stale" in row and 'class="task-line2-text stale-text"' in row
    assert "last step 11m ago" in _text(row) and EN["stale_help"] in html.unescape(row)


def test_queued_rows_keep_the_drag_handle_and_queue_line(app):
    client, store = app("en")
    client.app.state.ctx.runner.set_overheated(True)
    store.save_many([_task("q1", created_at=1.0, branch="baton/q1", base="main"),
                     _task("q2", created_at=2.0, branch="baton/q2", base="main")])
    page = client.get("/tasks").text
    row = _row(page, "Task q2")
    for marker in ('data-queue-id="q2"', 'class="queue-grip"', 'class="pill prio-normal"'):
        assert marker in row, marker
    for gone in ('queue-check', 'data-move', 'queue-all', 'data-action'):  # GN-143: drag only
        assert gone not in page, gone
    # The queue controls sit outside the card's text, so task-queue.js finds them as before.
    assert row.index('class="queue-moves"') < row.index('class="task-body"')
    assert "Queued · 2nd · Waiting for Task q1" in _text(row)


def test_spanish_rows(app):
    client, store = app("es")
    now = time.time()
    store.save_many([
        _task("pr", title="Con PR", status="done", started_at=now - 900, finished_at=now - 660,
              pr_url="https://github.com/u/demo/pull/7"),
        _task("t", title="Lenta", status="failed", started_at=now - 3900, finished_at=now - 300,
              message="The agent took longer than 60 minutes and was stopped."),
    ])
    page = client.get("/tasks").text
    assert "Te toca · PR abierta ↗" in _text(_row(page, "Con PR")) and "duró 4m" in _text(_row(page, "Con PR"))
    assert "hace 5m Luego Tiempo agotado" in _text(_row(page, "Lenta"))


# ------------------------------------------------------------------ the task page

def test_task_page_running_and_last_step_times(app):
    client, store = app("en")
    now = time.time()
    store.save(_task("live", status="running", started_at=now - 360, steps=[f"{_stamp(now - 180)} Running…"]))
    _touch(store, "live", now - 200)
    page = client.get("/tasks/live").text
    timing = page[page.index('id="task-timing"'):]
    timing = timing[:timing.index("</p>")]
    assert _text("<p " + timing).endswith("working 6m · last step 3m ago")
    assert "stale-text" not in timing
    for attr in ("data-now=", "data-started=", "data-activity=", 'data-stale-after="600"',
                 'data-running-fmt="working %s"', 'data-idle-fmt="last step %s ago"'):
        assert attr in timing, attr

    snap = _task_snapshot(client.app.state.ctx, store.get("live"), mtime=store.log_mtime("live"), progress="")
    assert snap["started_at"] == pytest.approx(now - 360)
    assert snap["activity_at"] == pytest.approx(now - 180, abs=2)


def test_task_page_without_step_times_uses_the_log_and_turns_amber(app):
    client, store = app("es")
    now = time.time()
    store.save(_task("old", status="running", started_at=now - 1500, steps=["Running without a stamp"]))
    _touch(store, "old", now - 720)
    page = client.get("/tasks/old").text
    timing = page[page.index('id="task-timing"'):]
    timing = timing[:timing.index("</p>")]
    assert "trabajando 25m" in _text("<p " + timing) and "último paso hace 12m" in _text("<p " + timing)
    assert 'class="stale-text"' in timing and ES["stale_help"] in html.unescape(timing)


def test_task_page_says_how_long_a_finished_task_took(app):
    client, store = app("en")
    now = time.time()
    store.save(_task("fin", status="done", started_at=now - 600, finished_at=now - 360, message="Done."))
    page = client.get("/tasks/fin").text
    assert "took 4m" in page and 'id="task-timing"' not in page
    store.save(_task("never", status="cancelled", finished_at=now, message="Cancelled while queued: it never started, so no worktree or branch was created."))
    assert "took" not in _text(client.get("/tasks/never").text.split('class="c-meta')[1].split("</p>")[0])
    # A clock that went backwards shows no time rather than a wrong one.
    store.save(_task("back", status="done", started_at=now - 100, finished_at=now - 200, message="Done."))
    assert "took" not in client.get("/tasks/back").text
    assert task_card.card(store.get("back"), now, EN)["duration"] == ""
