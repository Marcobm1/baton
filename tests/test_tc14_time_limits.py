"""TC-14 and HX-146: debates run whole unless he sets a limit, and the page says how long that can take."""

from __future__ import annotations

import os
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient
from townhall import CallableAdapter, SessionConfig, TownHallEngine

import test_chat_browser as visual
from baton import i18n
from baton.townhall_bridge import DEFAULT_TURN_TIMEOUT_SECONDS, ActiveTownHall, build_core_participants, short_time, total_seconds
from test_queue_edits_browser import _serve
from test_townhall import _make_app, _wait

chromium = visual.chromium


@pytest.mark.parametrize("seconds, text", [(45, "45 s"), (60, "1 min"), (90, "90 s"), (120, "2 min"), (270, "4 min 30 s"),
                                           (600, "10 min"), (4200, "70 min"), (-3, "0 s")])
def test_short_time(seconds, text):
    assert short_time(seconds) == text


@pytest.mark.parametrize("mode", ["council", "open_floor"])
def test_the_total_is_what_the_engine_can_really_take(mode):
    """With a clock of our own and agents that use all the time they are given."""
    now, given = [1000.0], []

    def spend():
        now[0] += given[-1][2]
    together = threading.Barrier(3, action=spend, timeout=20)      # the three of a round start and end at once

    def slow(request):
        given.append((request.phase, now[0], request.timeout_seconds))
        if request.phase in ("independent", "debate"):
            together.wait()
        else:
            spend()
        return "Una respuesta."
    people = build_core_participants()
    config = SessionConfig(topic="x", participants=people, mode=mode, max_duration_seconds=300, turn_timeout_seconds=240,
                           debate_rounds=3, max_turns=20)
    record = TownHallEngine(CallableAdapter(slow), clock=lambda: now[0]).run(config)
    assert record.status == "completed" and record.budget_reached
    phase, started, limit = given[-1]
    assert phase == "synthesis" and started >= 1300
    assert 300 < now[0] - 1000 <= total_seconds(300, 240)                         # so it is not a total
    # No round starts after the limit, and one that started keeps its whole time.
    assert all(at < 1300 for phase, at, _ in given if phase != "synthesis") and {t for *_, t in given} == {240}


def test_a_debate_without_a_limit_runs_every_round_and_the_total_is_known(tmp_path):
    now, given = [1000.0], []
    together = threading.Barrier(3, action=lambda: now.__setitem__(0, now[0] + 600), timeout=20)

    def slow(request):
        given.append(request.phase)
        if request.phase == "synthesis":
            now[0] += 600
        else:
            together.wait()
        return "Una respuesta."
    config = SessionConfig(topic="x", participants=build_core_participants(), debate_rounds=3,
                           turn_timeout_seconds=DEFAULT_TURN_TIMEOUT_SECONDS)
    record = TownHallEngine(CallableAdapter(slow), clock=lambda: now[0]).run(config)
    assert record.status == "completed" and not record.budget_reached and len(given) == 13
    active = ActiveTownHall("s", "x", "council")
    active.begin(config)
    assert active.closes_at == 0 and abs(active.ends_by - time.time() - (now[0] - 1000)) < 5


@pytest.mark.parametrize("lang", ["en", "es"])
def test_both_forms_say_it(tmp_path, monkeypatch, lang):
    app = _make_app(tmp_path, monkeypatch, lang=lang)
    with TestClient(app) as client:
        page = client.get("/townhall").text
    words = i18n.strings(lang)
    said = words["th_limits_none"].format(turn="10 min")
    assert page.count(said) == 2 and page.count("data-th-limits") == 2
    assert page.count(f'placeholder="{words["th_no_limit"]}"') == 2
    for field in ("th-max-seconds", "th-turn-timeout", "sc-max", "sc-turn-timeout"):
        assert f'id="{field}"' in page and f'"{field}"' in page


def test_the_forms_start_debates_without_a_limit_unless_he_writes_one(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch, lang="es")
    asked, store = [], app.state.ctx.townhall.store
    monkeypatch.setattr(app.state.ctx.townhall, "start_session", lambda cfg, **_: asked.append(cfg) or "abc")
    with TestClient(app) as client:
        csrf = re.search(r'name="csrf" value="([^"]+)"', client.get("/townhall").text)[1]
        form = {"csrf": csrf, "topic": "x", "demo_mode": "1"}
        for n, written in enumerate(({}, {"max_seconds": ""}, {"max_seconds": "300"}, {"max_seconds": "99999"})):
            sent = client.post("/townhall", data={**form, "topic": f"x{n}", **written}, follow_redirects=False)
            assert sent.status_code == 303
        assert [cfg.max_duration_seconds for cfg in asked] == [0, 0, 300, 3600]
        assert {cfg.turn_timeout_seconds for cfg in asked} == {600}

        plan = {"csrf": csrf, "name": "Semanal", "topic": "x", "max_seconds": ""}
        refused = client.post("/townhall/schedules", data={**plan, "allowed_hours": "9 a 21"}, follow_redirects=False)
        assert refused.status_code == 400 and store.list_schedules() == []       # it would never have run
        assert client.post("/townhall/schedules", data={**plan, "allowed_hours": "09:00-24:00"},
                           follow_redirects=False).status_code == 303
        [saved] = store.list_schedules()
        assert (saved.max_duration_seconds, saved.turn_timeout_seconds) == (0, 600)


def test_a_running_debate_says_until_when(tmp_path, monkeypatch):
    app = _make_app(tmp_path, monkeypatch, lang="en")
    ctx = app.state.ctx
    hold, begun, begin = [], [], ActiveTownHall.begin
    monkeypatch.setattr(ActiveTownHall, "begin", lambda self, *a: (begin(self, *a), begun.append(a)))

    def wait(request):
        hold.append(request)
        _wait(lambda: request.cancel_event.is_set())
        return "x"
    ctx.townhall._custom_adapter = CallableAdapter(wait)
    config = SessionConfig(topic="x", participants=build_core_participants(), max_duration_seconds=300,
                           turn_timeout_seconds=240)
    before = time.time()
    sid = ctx.townhall.start_session(config)
    active = ctx.townhall.get_active(sid)
    # Counted again when the engine starts: making its copy of the folder comes before.
    _wait(lambda: begun == [(config,), (config,)])
    assert before + 300 <= active.closes_at <= time.time() + 300 and 419 < active.ends_by - active.closes_at < 421
    with TestClient(app) as client:
        page = client.get(f"/townhall/{sid}").text
        shown = re.search(r"<span data-ends>new rounds until (\d\d:\d\d), synthesis by (\d\d:\d\d) at the latest", page)
        for text, moment in ((shown[1], active.closes_at), (shown[2], active.ends_by)):
            assert text == time.strftime("%H:%M", time.localtime(moment + 60 - moment % 60 if moment % 60 else moment))
        active.closes_at = 0.0                                                  # as without a limit
        assert re.search(r"<span data-ends>synthesis by \d\d:\d\d at the latest", client.get(f"/townhall/{sid}").text)
        ctx.townhall.cancel_session(sid)
        _wait(lambda: ctx.townhall.store.get(sid).status == "cancelled")
        assert "data-ends" not in client.get(f"/townhall/{sid}").text


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
def test_it_follows_what_he_types(chromium, tmp_path, monkeypatch):  # noqa: F811
    server, worker, sock = _serve(_make_app(tmp_path, monkeypatch, lang="en"))
    browser, expect = chromium
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    try:
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/townhall")
        fill = "([id, value]) => { const e = document.getElementById(id); e.value = value; e.dispatchEvent(new Event('input')); }"
        line = page.locator("[data-th-limits]").first
        for debate, turn, text in (("300", "90", "starts after 5 min. The one under way finishes and the moderator writes the synthesis: 8 min in"),
                                   ("90", "60", "starts after 90 s. The one under way finishes and the moderator writes the synthesis: 3 min 30 s in"),
                                   ("", "300", "Every planned round runs. Each answer has up to 5 min.")):
            page.evaluate(fill, ["th-max-seconds", debate])
            page.evaluate(fill, ["th-turn-timeout", turn])
            assert text in line.text_content()
        for field, wrong in (("th-max-seconds", "99999"), ("th-turn-timeout", "")):
            page.evaluate(fill, [field, wrong])
            assert line.evaluate("e => e.hidden")
        expect(page.locator("[data-th-limits]").nth(1)).to_contain_text("10 min")       # each form has its own
    finally:
        page.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
