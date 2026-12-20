"""TL-05: GitHub reads that survive a blip.

A poll of the checks retries a 502 or a timeout (15, 30, 60 s); a rate-limit
answer is never cached, serves the last good list and says until when GitHub
is paused; under 10 % of the limit left, background reads wait for the reset.
"""

import asyncio
import time

import httpx
import pytest

from baton import github as github_mod
from baton import runner as runner_mod
from baton.config import Settings
from baton.github import BLIP_LIMIT, GitHubError, Hub, through_blips
from baton.github_rate import RateGuard, clock_time
from baton.map_guard import MapGuard

import test_auto_merge as am
import test_gn174_map_guard as mg
from test_runner import make_repo


class Blips:
    """checks() that fails `fails` times (a 502, then a timeout), then answers `result`."""

    def __init__(self, fails, result):
        self.fails, self.result, self.calls = fails, result, 0

    def __call__(self, *_):
        self.calls += 1
        if self.calls <= self.fails:
            if self.calls % 2:
                raise GitHubError("Could not read the tests of abc1234 (502).", 502)
            raise httpx.ReadTimeout("timed out")
        return self.result


def _hub(monkeypatch, handler, **settings) -> Hub:
    hub = Hub(Settings(github_token="t", lang="en", **settings))
    monkeypatch.setattr(hub, "_client", lambda: httpx.AsyncClient(
        base_url="https://api.github.com", transport=httpx.MockTransport(handler)))
    return hub


# --- the retry -----------------------------------------------------------------

def test_failed_reads_pause_15_30_60_and_the_fifth_in_a_row_raises():
    waits, notes = [], []
    read = Blips(BLIP_LIMIT, {"ok": True})
    with pytest.raises((GitHubError, httpx.HTTPError)):
        through_blips(read, waits.append, 15, note=notes.append)
    assert read.calls == BLIP_LIMIT == 5
    assert waits == [15, 30, 60, 60]
    assert "trying again in 15 s (1 of 4)" in notes[0] and "502" in notes[0]


def test_a_read_that_recovers_returns_its_answer():
    waits = []
    answer, paused = through_blips(Blips(4, {"ok": True}), waits.append, 15)
    assert answer == {"ok": True} and paused == 0 and waits == [15, 30, 60, 60]


def test_a_rate_limit_waits_at_least_until_github_says():
    waits = []
    calls = []

    def read():
        calls.append(1)
        if len(calls) == 1:
            raise GitHubError("Could not read the tests (paused).", 403, time.time() + 300)
        return "ok"

    assert through_blips(read, waits.append, 15)[0] == "ok"
    assert 290 < waits[0] <= 300


def test_a_fake_github_that_fails_twice_then_passes_still_merges(tmp_path, monkeypatch):
    work, origin = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    checks = Blips(2, am.PASSED)
    gh = am.FakeGitHub(checks)
    store, r, _ = am._runner(tmp_path, work, gh)
    t = am._start(r, store, "codex")
    assert t.status == "done" and t.merged, t.message
    assert checks.calls == 3 and gh.merged == [(9, am._remote_head(origin, "baton/t1"))]


def test_the_map_guard_repair_survives_two_blips_and_gives_up_after_five():
    gh = mg.FakeGitHub(mg.VALID.replace(mg.GN1, ""))
    gh.checks = Blips(2, mg.PASSED)
    guard, alerts, _ = mg._guard(gh)
    assert guard.after_merge("x/demo", "m1")[0]["outcome"] == "repaired"
    assert gh.merged == [(50, "r1")] and alerts == []

    gh = mg.FakeGitHub(mg.VALID.replace(mg.GN1, ""))
    gh.checks = Blips(BLIP_LIMIT, mg.PASSED)
    guard = MapGuard(gh, mg.TAG, alert=(alerts := []).append)
    guard.ci_poll, guard.ci_grace, guard.ci_timeout = 0.001, 0.01, 2
    [result] = guard.after_merge("x/demo", "m1")
    assert result["outcome"] == "repair_open" and gh.merged == []
    assert "GitHub did not show its checks" in alerts[0]["problem"]


# --- rate limits ----------------------------------------------------------------

def _limited(reset: float) -> dict[str, str]:
    return {"x-ratelimit-limit": "5000", "x-ratelimit-remaining": "0",
            "x-ratelimit-reset": str(int(reset)), "x-ratelimit-resource": "core"}


def test_a_403_with_nothing_left_pauses_until_the_reset_and_shows_the_time(monkeypatch):
    reset = time.time() + 600
    hub = Hub(Settings(github_token="t", lang="en"))
    monkeypatch.setattr(github_mod.httpx, "get", lambda *a, **kw: httpx.Response(
        403, headers=_limited(reset), json={"message": "API rate limit exceeded"}))
    with pytest.raises(GitHubError) as err:
        hub.checks("x/demo", "abc1234")
    assert err.value.retry_at == int(reset) and err.value.status == 403
    assert f"paused until {clock_time(reset)}" in str(err.value)
    assert hub.rate.paused_until() == int(reset)
    assert hub.rate.notice() == f"GitHub paused until {clock_time(reset)}"


def test_a_rate_limited_pull_list_is_never_cached_and_serves_the_last_good_one(monkeypatch):
    reset = time.time() + 600
    state = {"answer": "good", "calls": 0}

    def handler(request):
        state["calls"] += 1
        if state["answer"] == "limited":
            return httpx.Response(403, headers=_limited(reset), json={"message": "rate limit"})
        page = {"nodes": [{"title": "PR 1", "number": 1, "commits": {"nodes": []}}],
                "pageInfo": {"hasNextPage": False}}
        return httpx.Response(200, json={"data": {"repository": {"pullRequests": page}}})

    hub = _hub(monkeypatch, handler, cache_seconds=0)
    good = asyncio.run(hub.open_pulls("u/demo"))
    assert [p["number"] for p in good] == [1]
    state["answer"] = "limited"
    assert asyncio.run(hub.open_pulls("u/demo")) == good          # the last good list
    assert hub._pulls["u/demo"][1] == good                         # the 403 was not cached
    calls = state["calls"]
    assert asyncio.run(hub.open_pulls("u/demo")) == good          # paused: GitHub is not asked
    assert state["calls"] == calls

    # A 403 that is not a rate limit (no access) is still cached as "no pull requests".
    hub2 = _hub(monkeypatch, lambda request: httpx.Response(403, json={"message": "Forbidden"}),
                cache_seconds=300)
    assert asyncio.run(hub2.open_pulls("u/other")) == []
    assert hub2._pulls["u/other"][1] == [] and not hub2.rate.paused_until()


def test_the_project_list_says_until_when_github_is_paused(monkeypatch):
    reset = time.time() + 600
    hub = _hub(monkeypatch, lambda request: httpx.Response(
        403, headers=_limited(reset), json={"message": "API rate limit exceeded"}), owner="u")
    _, errors = asyncio.run(hub.load(force=True))
    assert any(f"GitHub paused until {clock_time(reset)}" in e for e in errors)


def test_under_ten_percent_left_background_reads_wait_and_page_opens_go():
    now = [1000.0]
    guard = RateGuard(clock=lambda: now[0])
    headers = {"x-ratelimit-limit": "5000", "x-ratelimit-remaining": "499", "x-ratelimit-reset": "1600"}
    assert guard.note(200, headers) == 0
    assert guard.paused_until(background=True) == 1600              # the task inbox, the checks poll
    assert guard.paused_until() == 0                                # a page open, Merge now
    assert guard.paused_until(background=True, resource="graphql") == 0
    assert guard.note(200, {**headers, "x-ratelimit-remaining": "500"}) == 0
    assert guard.paused_until(background=True) == 0                 # exactly 10 % left: fine
    guard.note(200, {**headers, "x-ratelimit-remaining": "10"})
    now[0] = 1601
    assert guard.paused_until(background=True) == 0                 # past the reset


def test_retry_after_and_429_pause_too():
    guard = RateGuard(clock=lambda: 1000.0)
    assert guard.note(429, {"retry-after": "30"}) == 1030
    assert guard.paused_until() == 1030
    guard = RateGuard(clock=lambda: 1000.0)
    assert guard.note(403, {}, "You have exceeded a secondary rate limit") == 1060
    assert RateGuard().note(403, {}, "Resource not accessible by integration") == 0


def test_the_task_inbox_read_waits_while_nearly_out(monkeypatch):
    hub = Hub(Settings(github_token="t", lang="en"))
    hub.rate.note(200, {"x-ratelimit-limit": "5000", "x-ratelimit-remaining": "3",
                        "x-ratelimit-reset": str(int(time.time() + 600))})
    monkeypatch.setattr(github_mod.httpx, "get", lambda *a, **kw: pytest.fail("GitHub was asked"))
    with pytest.raises(GitHubError, match="GitHub paused until"):
        hub.labeled_issues("x/demo", "baton")


def test_the_checks_poll_holds_while_paused_and_that_time_does_not_count():
    now = [1000.0]
    guard = RateGuard(clock=lambda: now[0])
    guard.note(200, {"x-ratelimit-limit": "100", "x-ratelimit-remaining": "1", "x-ratelimit-reset": "1100"})
    waits, notes = [], []

    def wait(seconds):
        waits.append(seconds)
        now[0] += seconds

    answer, paused = through_blips(lambda: "ok", wait, 15, note=notes.append, rate=guard)
    assert answer == "ok" and paused == 100 and waits == [60, 40]
    assert notes == [f"GitHub paused until {clock_time(1100)} (rate limit); waiting"]
