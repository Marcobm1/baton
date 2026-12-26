"""HX-104: the words of the list (Working, Waiting, Done) with their time, and the lines of the usage."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import pytest

from baton import db, marks, pull_watch, usage_page
from baton.task_store import Task
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx67_watch_pull import run, shaped

SHOTS = os.environ.get("HUO_SHOTS", "")


def _until(what, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.05)
    return False


def _chat(ctx, title, ago=3600, said="Done."):
    """A conversation whose last answer is from `ago` seconds ago."""
    tid = ctx.chat_history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch", folder_label="scratch", title=title)["id"]
    ctx.chat_history.append_message(tid, "user", "hello")
    if said:
        ctx.chat_history.append_message(tid, "assistant", said)
    with db.connect(ctx.settings.data_dir) as conn:
        conn.execute("UPDATE chat_messages SET created_at = ? WHERE thread_id = ?", (time.time() - ago, tid))
        conn.execute("UPDATE chat_threads SET updated_at = ? WHERE id = ?", (time.time() - ago, tid))
    return tid


def _task(ctx, tid, status="running", name="t1"):
    ctx.store.save(Task(id=name, title="A task", details="", repo="o/r", agent="codex", where="local", created_at=time.time(), status=status, chat_thread_id=tid))


def _rows(client, **query):
    return {t["title"]: t for t in client.get("/api/chat-threads", params=query).json()["threads"]}


# ---------------------------------------------------------------- what the server says

def test_a_chat_waits_while_something_it_started_goes_on(huo):  # noqa: F811
    app, client, headers = huo
    ctx, data = app.state.ctx, app.state.ctx.settings.data_dir
    task, checks, still = _chat(ctx, "task"), _chat(ctx, "checks"), _chat(ctx, "still")
    _task(ctx, task)
    pull_watch.follow(data, checks, shaped(runs=[run("tests", None)]))
    pull_watch.follow(data, still, shaped(runs=[run("tests")]))
    rows = _rows(client)
    assert {name: (row["state"], row.get("waits")) for name, row in rows.items()} == {"task": ("waiting", "tasks"), "checks": ("waiting", "checks"), "still": ("", None)}
    assert 3590 < time.time() - rows["task"]["since"] < 3700 and "since" not in rows["still"]       # since its last answer
    # The task ends and the pull request is merged: nothing goes on.
    _task(ctx, task, "done")
    pull_watch.follow(data, checks, shaped(state="MERGED", runs=[run("tests", None)]))
    assert {row["state"] for row in _rows(client).values()} == {""}


def test_what_asks_him_is_said_before_what_waits(huo):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    failed = _chat(ctx, "failed")
    ctx.chat_history.set_failed(failed, True)
    _task(ctx, failed)
    row = _rows(client)["failed"]
    assert (row["state"], row["waits"]) == ("failed", "tasks")             # the page says "Waiting" once he has seen it
    # What he said is done stays so while a task or a check runs: only an agent at work brings it back.
    assert client.patch(f"/api/chat-threads/{failed}", headers=headers, json={"done": True}).status_code == 200
    assert "failed" not in _rows(client)


# ---------------------------------------------------------------- the line of the usage

def test_the_line_goes_through_the_figures_and_never_past_them():
    points = [(0.0, 20.0), (100.0, 90.0), (200.0, 90.0), (300.0, 10.0), (400.0, 0.0), (500.0, 0.0), (600.0, 55.0)]
    path = usage_page.smooth(points)
    numbers = [float(n) for n in re.findall(r"-?[\d.]+", path)]
    at, pairs = (numbers[0], numbers[1]), list(zip(numbers[2::2], numbers[3::2], strict=True))
    assert at == points[0] and pairs[2::3] == points[1:]
    for start, (one, two, end) in zip(points[:-1], zip(pairs[::3], pairs[1::3], pairs[2::3], strict=True), strict=True):
        low, high = sorted((start[1], end[1]))
        for n in range(21):
            k = n / 20
            y = (1 - k) ** 3 * start[1] + 3 * (1 - k) ** 2 * k * one[1] + 3 * (1 - k) * k * k * two[1] + k ** 3 * end[1]
            assert low - .01 <= y <= high + .01
    assert usage_page.smooth(points[:2]).count("C") == 1


# ---------------------------------------------------------------- in the browser

# The ink of an element over what is behind it, with the opacity of all it is in.
SEEN = """el => {
  if (!el.isConnected) return 0;               // the list was drawn again just now
  const px = c => { const x = document.createElement('canvas').getContext('2d', {willReadFrequently: true}); x.fillStyle = c; x.fillRect(0, 0, 1, 1); return [...x.getImageData(0, 0, 1, 1).data]; };
  const over = (a, b, k) => a.slice(0, 3).map((v, i) => v * k + b[i] * (1 - k));
  let see = 1, layers = [];
  for (let at = el; at; at = at.parentElement) { const s = getComputedStyle(at); see *= Number(s.opacity); layers.push(px(s.backgroundColor)); }
  const back = layers.reverse().reduce((under, one) => over(one, under, one[3] / 255), [255, 255, 255]), ink = px(getComputedStyle(el).color);
  const light = c => c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0);
  const [a, b] = [light(over(ink, back, see * ink[3] / 255)), light(back)].sort((x, y) => y - x);
  return (a + .05) / (b + .05);
}"""


def _ink(at):
    return next(filter(None, (at.evaluate(SEEN) for _ in range(20))), 0)


@browser_only
@pytest.mark.parametrize("look,theme", [("mono", "dark"), ("mono", "light"), ("", "dark"), ("", "light")])
def test_the_list_says_what_each_one_is_at(chromium, huo, look, theme):  # noqa: F811
    browser, expect = chromium
    app, client, headers = huo
    ctx = app.state.ctx
    waits, done, broke, old = _chat(ctx, "It waits", 125), _chat(ctx, "It is done"), _chat(ctx, "It broke"), _chat(ctx, "An old one", 3 * 86400)
    _task(ctx, waits)
    ctx.chat_history.set_failed(broke, True)
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    with chat_site(app) as base:
        assert client.post(f"/api/agents/{chat.id}/prompt", headers=headers, json={"text": "slow 60"}).status_code == 202
        try:
            assert _until(lambda: chat._thread_id and chat.busy)
            for width, height in ((1440, 900), (390, 820)):
                phone = width < 500
                marks.save(ctx.settings.data_dir, [("chat:" + done, "unseen", 0)])            # opened on the other one, it is read here too
                context = browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme, has_touch=phone, is_mobile=phone, reduced_motion="reduce")
                page = context.new_page()
                page.add_init_script(f"localStorage.setItem('baton-look', '{look}'); localStorage.setItem('baton-theme', '{theme}')")
                page.goto(f"{base}/chat?agent=codex&thread={old}")
                row = lambda tid: page.locator(f'.thread-item[data-thread-id="{tid}"]')  # noqa: E731, B023
                expect(row(old)).to_have_count(1, timeout=15000)
                if phone:
                    page.locator(".chat-topbar [data-sidebar-toggle]").click()
                # A word, how long for, and a drawing with its name.
                expect(row(chat._thread_id).locator(".thread-time")).to_have_text(re.compile(r"^Working \d+s$"))
                expect(row(waits).locator(".thread-time")).to_have_text(re.compile(r"^Waiting 2m$"))
                expect(row(done).locator(".thread-time")).to_have_text("Done")
                expect(row(broke).locator(".thread-time")).to_have_text("Failed")
                expect(row(waits).get_by_role("img", name="A task it started is still running")).to_be_visible()
                drawn = [row(t).locator(".thread-dot .icon").evaluate("el => el.innerHTML") for t in (chat._thread_id, waits, done, broke)]
                assert len(set(drawn)) == 4 and row(old).locator(".thread-dot").count() == 0
                group = page.locator('.thread-group[data-group="working"]')
                assert group.evaluate("el => { const got = []; while ((el = el.nextElementSibling) && el.matches('.thread-item')) got.push(el.dataset.threadId); return got.sort(); }") == sorted([chat._thread_id, waits])
                # What needs nothing from him steps back, and can still be read.
                for tid in (chat._thread_id, waits, done, broke, old):
                    for part in (".thread-title", ".thread-time"):
                        ratio = _ink(row(tid).locator(part).first)
                        assert ratio >= 4.5, (look, theme, width, tid, part, round(ratio, 2))
                assert _ink(row(waits).locator(".thread-title")) < _ink(row(done).locator(".thread-title"))
                assert page.evaluate("[...document.querySelectorAll('.thread-item')].every(el => el.scrollWidth <= el.clientWidth + 1)")
                if SHOTS:
                    page.screenshot(path=str(Path(SHOTS) / f"list-{look or 'huo'}-{theme}-{width}.png"))
                # Opened, it is no longer news.
                if not phone:
                    row(done).locator("a").first.click()
                    page.goto(f"{base}/chat?agent=codex&thread={old}")
                    expect(row(done).locator(".thread-time")).to_have_text(re.compile("1 ?h"))
                context.close()
        finally:
            # Wake the stream waiting for the slow turn before the test server joins its workers.
            assert client.post(f"/api/agents/{chat.id}/cancel", headers=headers, json={}).status_code == 200


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_the_limits_say_where_an_even_spend_would_be(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app, client, headers = huo
    now = time.time()
    (app.state.ctx.settings.data_dir / "claude-usage.json").write_text(json.dumps({"seen_at": now, "source": "statusline", "rate_limits": {
        "five_hour": {"used_percentage": 30, "resets_at": now + 4 * 3600}, "seven_day": {"used_percentage": 20, "resets_at": now + 2 * 86400}}}))
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
        page = context.new_page()
        page.goto(base + "/quotas")
        rows = page.locator(".q-row")
        expect(rows).to_have_count(2)
        five, week = rows.nth(0), rows.nth(1)
        expect(five.locator("[data-limit-pct]")).to_have_text("70%")
        # An hour of five gone and 30 % of it spent; five days of seven gone and 20 % spent.
        expect(five.get_by_role("img", name="Ahead of the clock")).to_be_visible()
        expect(week.get_by_role("img", name="Behind the clock")).to_be_visible()
        at = lambda row: row.evaluate("el => { const b = el.querySelector('.bar').getBoundingClientRect(), m = el.querySelector('.q-even').getBoundingClientRect(); return (m.left + m.width / 2 - b.left) / b.width; }")  # noqa: E731
        assert abs(at(five) - .8) < .02 and abs(at(week) - 2 / 7) < .02
        page.get_by_role("button", name="Used").click()
        expect(five.locator("[data-limit-pct]")).to_have_text("30%")
        assert abs(at(five) - .2) < .02
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # The time to its reset is beside the bar, not over it.
        assert five.evaluate("el => { const a = el.querySelector('.bar').getBoundingClientRect(), b = el.querySelector('.q-when').getBoundingClientRect(); return b.left >= a.right - 1 || b.top >= a.bottom - 1 || b.bottom <= a.top + 1; }")
        context.close()
