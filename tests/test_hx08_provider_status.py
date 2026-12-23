"""HX-08: what a provider says of itself. No test reaches a real status page."""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import provider_status, quotas
from baton.config import Settings
from baton.i18n import strings
from baton.task_store import Task
from baton.web import create_app
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

REAL_FETCH = provider_status.fetch
FINE = {"status": {"indicator": "none", "description": "All Systems Operational"}, "components": [
    {"id": "c1", "name": "claude.ai", "status": "operational"}, {"id": "c2", "name": "Claude Code", "status": "operational"}], "incidents": []}
BAD = {"status": {"indicator": "major"}, "components": [
    {"id": "c1", "name": "claude.ai", "status": "operational"}, {"id": "c2", "name": "Claude Code", "status": "partial_outage"}],
    "incidents": [{"name": "Slow sign-in on the web", "shortlink": "https://stspg.io/web", "components": [{"id": "c1"}]},
                  {"name": "Errors in  <b>Claude Code</b>", "shortlink": "https://stspg.io/code", "components": [{"id": "c2"}]}]}


def test_the_agents_own_part_counts_and_its_incident_comes_first():
    assert provider_status.read("claude-code", FINE)["state"] == "ok"
    bad = provider_status.read("claude-code", BAD)
    assert (bad["state"], bad["part"], bad["title"], bad["url"]) == ("major", "Claude Code", "Errors in <b>Claude Code</b>", "https://stspg.io/code")
    # Something else of theirs fails and Claude Code does not: nothing to say.
    elsewhere = {**BAD, "components": [{**BAD["components"][0], "status": "major_outage"}, FINE["components"][1]]}
    assert provider_status.read("claude-code", elsewhere)["state"] == "ok"
    # A page without that part: its whole.
    assert provider_status.read("codex", {"status": {"indicator": "minor"}, "incidents": [{"name": "Slow API"}]})["state"] == "minor"


def test_what_cannot_be_read_says_nothing_about_the_service():
    for data in (None, {}, {"status": "none"}, {"status": {"indicator": "odd"}}, {"components": "x"}, {"components": [1], "incidents": [2]}):
        got = provider_status.read("codex", data)
        assert got["state"] == "unknown" and got["url"] == "https://status.openai.com"
    away = {**BAD, "incidents": [{"name": "x", "shortlink": "https://evil.example/x"}]}
    assert provider_status.read("claude-code", away)["url"] == "https://status.claude.com"
    assert provider_status.read("claude-code", {**BAD, "incidents": [{"name": "x", "shortlink": "javascript:alert(1)"}]})["url"] == "https://status.claude.com"


def test_one_request_serves_many_and_a_failed_one_is_asked_again_sooner(monkeypatch):
    asked, answer = [], {"data": BAD}

    async def fetch(url):
        asked.append(url)
        await asyncio.sleep(0)
        return answer["data"]
    monkeypatch.setattr(provider_status, "fetch", fetch)
    now = {"at": 1000.0}
    monkeypatch.setattr(provider_status.time, "time", lambda: now["at"])

    async def run():
        held = provider_status.ProviderStatus()
        first = await asyncio.gather(*[held.get("claude-code") for _ in range(4)])
        assert len(asked) == 1 and {one["state"] for one in first} == {"major"}
        now["at"] += provider_status.KEEP_BAD + 1
        await held.get("claude-code")
        assert len(asked) == 1
        now["at"], answer["data"] = 1000 + provider_status.KEEP + 1, None
        assert (await held.get("claude-code"))["state"] == "unknown"
        now["at"] += provider_status.KEEP_BAD + 1
        await held.get("claude-code")
        assert len(asked) == 3
    asyncio.run(run())
    assert set(asked) == {"https://status.claude.com/api/v2/summary.json"}


def test_the_request_carries_nothing_of_his_and_follows_no_redirect(monkeypatch):
    seen = []

    def answer(request):
        seen.append(request)
        return {"/ok": httpx.Response(200, json=FINE), "/away": httpx.Response(302, headers={"location": "https://evil.example"}),
                "/big": httpx.Response(200, content=b"x" * (provider_status.MAX_BYTES + 1)), "/odd": httpx.Response(200, text="<html>")}[request.url.path]
    real = httpx.AsyncClient
    monkeypatch.setattr(provider_status.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))
    got = {path: asyncio.run(REAL_FETCH("https://status.test" + path)) for path in ("/ok", "/away", "/big", "/odd")}
    assert got == {"/ok": FINE, "/away": None, "/big": None, "/odd": None} and len(seen) == 4
    assert all("cookie" not in r.headers and "authorization" not in r.headers and not r.url.query for r in seen)


def test_the_words_and_who_can_be_asked(tmp_path, monkeypatch):
    async def fetch(_url):
        return BAD
    monkeypatch.setattr(provider_status, "fetch", fetch)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="es", self_update=False)))
    got = client.get("/api/providers/status?agent=claude-code").json()
    assert got["text"] == "Claude (Claude Code) dice que falla una parte" and got["state"] == "major"
    assert client.get("/api/providers/status?agent=gemini").status_code == 404
    for lang in ("en", "es"):
        t = strings(lang)
        assert all("{who}" in t[f"pv_{state}"] for state in {*provider_status._PART.values(), *provider_status._WHOLE.values(), "unknown"})


@pytest.mark.parametrize("width", [1280, 390])
def test_on_the_page_of_a_task_that_failed_just_now(chromium, server, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    base, history = server

    async def fetch(_url):
        return BAD
    monkeypatch.setattr(provider_status, "fetch", fetch)
    from baton.task_store import TaskStore
    store = TaskStore(history.data_dir)
    for name, ago in (("t-now", 60), ("t-old", 90000)):
        store.save(Task(name, "u/lector", "Un aviso", "", "claude-code", "local", time.time() - ago - 60, status="failed",
                        started_at=time.time() - ago - 30, finished_at=time.time() - ago, message="The agent stopped with exit code 1."))
    context = browser.new_context(viewport={"width": width, "height": 860})
    try:
        page = context.new_page()
        page.goto(f"{base}/tasks/t-now")
        says = page.locator(".provider-says")
        expect(says).to_contain_text("Errors in <b>Claude Code</b>")
        expect(says.locator("a")).to_have_attribute("href", "https://stspg.io/code")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.goto(f"{base}/tasks/t-old")
        page.wait_for_timeout(400)
        expect(page.locator(".provider-says")).to_have_count(0)
    finally:
        context.close()


def test_in_quotas_it_is_always_said_and_one_not_read_is_only_a_link(chromium, server, monkeypatch):  # noqa: F811
    browser, expect = chromium
    base, _history = server

    async def fetch(url):
        return BAD if "claude" in url else None
    monkeypatch.setattr(provider_status, "fetch", fetch)
    now = time.time()
    monkeypatch.setattr(quotas, "all_windows", lambda *_a, **_k: [
        quotas.Window(name, "5h", 40, now + 9000, now, "statusline").view(now) for name in ("claude", "codex", "gemini")])
    page = browser.new_page(viewport={"width": 390, "height": 860})
    try:
        page.goto(f"{base}/quotas")
        expect(page.locator('[data-provider="claude"] .provider-says')).to_contain_text("Claude")
        expect(page.locator('[data-provider="claude"] .provider-says a')).to_have_text("Errors in <b>Claude Code</b>")
        codex = page.locator('[data-provider="codex"] .provider-says')
        expect(codex.locator("a")).to_have_attribute("href", "https://status.openai.com")
        assert codex.inner_text() == codex.locator("a").inner_text()
        expect(page.locator('[data-provider="gemini"] [data-provider-status]')).to_have_count(0)
    finally:
        page.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_quotas_says_when_a_window_runs_out_at_this_pace(chromium, server, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    base, _history = server
    now, week = time.time(), 7 * 86400
    monkeypatch.setattr(quotas, "all_windows", lambda *_a, **_k: [
        quotas.Window("codex", "week", 60, now + week / 2, now, "codex-logs").view(now),
        quotas.Window("codex", "5h", 20, now + 9000, now, "codex-logs").view(now),
        quotas.Window("claude", "week", 60, now + week / 2, now - 7200, "statusline").view(now)])       # an old reading says nothing
    page = browser.new_page(viewport={"width": width, "height": 860})
    try:
        page.goto(f"{base}/quotas")
        ahead = page.locator('[data-provider="codex"] .q-ahead')
        expect(ahead).to_have_count(2)
        expect(ahead.nth(0)).to_contain_text("60")                      # 5 hours: 20 % in half of it
        expect(ahead.nth(1)).to_contain_text("1d 4h")
        moment = ahead.nth(1).locator("time")
        assert moment.inner_text() != moment.get_attribute("title") and ":" in moment.inner_text()
        expect(page.locator('[data-provider="claude"] .q-ahead')).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        page.close()
