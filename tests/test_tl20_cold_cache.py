"""TL-20: the cold-cache chip beside Send and the quota chip beside the model.

Claude keeps a conversation in its prompt cache for a while after each answer (1 hour
when the usage block reports `ephemeral_1h_input_tokens`, else 5 minutes). Past it, a
conversation of 200,000 tokens or more says "May be cold · 240k tokens · Compact first /
Keep" beside Send; Keep sends the message as written. Beside the model, "62 % left ·
resets 14:00" for the chat agent's own quota.

The server side runs with a fake clock (`chat_context._now`) and the fake Claude; the page
runs in Chromium (skipped where missing) with Playwright's clock and the agent's routes
answered by the test, so no agent and no sandbox are needed."""

from __future__ import annotations

import json
import socket
import threading
import time

from fastapi.testclient import TestClient

from baton import chat_context, chat_quota, quotas, web
from baton.config import Settings
from test_agents_phase2 import CLAUDE_CATALOG, _events, _make_app
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_chat_plan import ask, start

HOUR = 3600
NOW = 1_800_000_000.0


class Clock:
    def __init__(self, now: float = NOW):
        self.now = now

    def __call__(self) -> float:
        return self.now


def _windows(now: float) -> list[dict]:
    """Claude: 38 % of the 5-hour window and 91 % of the week used; Codex fresh; Gemini read 3 h ago."""
    readings = [
        quotas.Window("claude", "5h", 38.0, now + 2 * HOUR, now - 60, "statusline", "max"),
        quotas.Window("claude", "week", 91.0, now + 3 * 86400, now - 60, "statusline", "max"),
        quotas.Window("codex", "5h", 20.0, now + HOUR, now - 120, "codex-logs"),
        quotas.Window("codex", "week", 40.0, now + 4 * 86400, now - 120, "codex-logs"),
        quotas.Window("gemini", "5h", 99.0, now + HOUR, now - 3 * HOUR, "manual"),
    ]
    return [w.view(now) for w in readings]


# ------------------------------------------------------------------ the cache, server side

def test_the_lifetime_comes_from_the_usage_block_and_the_chip_from_the_clock():
    one_hour = {"cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 400}}
    five_min = {"cache_creation": {"ephemeral_5m_input_tokens": 400, "ephemeral_1h_input_tokens": 0}}
    read_only = {"cache_read_input_tokens": 9000, "cache_creation": {"ephemeral_1h_input_tokens": 0}}
    assert chat_context.claude_cache_ttl(one_hour) == chat_context.CACHE_LONG_S == HOUR
    assert chat_context.claude_cache_ttl(five_min, HOUR) == chat_context.CACHE_SHORT_S == 300
    # A request that only read the cache says nothing new: the lifetime seen before stays.
    assert chat_context.claude_cache_ttl(read_only, HOUR) == HOUR
    assert chat_context.claude_cache_ttl({"input_tokens": 3}) == 300 and chat_context.claude_cache_ttl(None) == 300

    view = chat_context.cache_view
    assert view(240000, NOW, HOUR, NOW + HOUR - 1) == {"used": 240000, "ttl": HOUR, "left_s": 1, "cold": False}
    assert view(240000, NOW, HOUR, NOW + HOUR) == {"used": 240000, "ttl": HOUR, "left_s": 0, "cold": True}
    # Under 200,000 tokens a cold cache costs little: no chip, however long ago.
    assert view(199999, NOW, 300, NOW + 86400)["cold"] is False
    # An agent that does not say gets no chip rather than a guess.
    assert view(240000, NOW, 0, NOW + 86400) == {"used": 240000, "ttl": 0, "left_s": None, "cold": False}
    assert view(240000, 0, HOUR, NOW)["cold"] is False and view(240000, True, HOUR, NOW)["ttl"] == 0


def test_claude_answers_carry_the_cache_and_a_closed_chat_keeps_it(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(chat_context, "_now", clock)
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        cid = start(client, headers, "claude-code", "claude-sonnet-4-6")["id"]
        ask(client, headers, app, cid, "hola")
        # A short conversation, its 5-minute cache long gone: nothing to say.
        clock.now = NOW + 86400
        assert client.get(f"/api/agents/{cid}").json()["cache"] == {
            "used": 20500, "ttl": 300, "left_s": 0, "cold": False}

        clock.now = NOW
        ask(client, headers, app, cid, "huge")
        done = [e for e in _events(client, cid) if e["type"] == "done"][-1]
        assert (done["cache_used"], done["cache_ttl"], done["cache_at"]) == (230500, HOUR, NOW)
        # Not before the lifetime has passed, and from the second it has.
        clock.now = NOW + HOUR - 1
        assert client.get(f"/api/agents/{cid}").json()["cache"] == {
            "used": 230500, "ttl": HOUR, "left_s": 1, "cold": False}
        clock.now = NOW + HOUR
        assert client.get(f"/api/agents/{cid}").json()["cache"]["cold"] is True
        tid = client.get(f"/api/agents/{cid}").json()["thread_id"]
        assert client.get(f"/api/chat-threads/{tid}").json()["cache"]["cold"] is True

        # Its agent is closed after 30 idle minutes; the thread still knows.
        assert app.state.agent_chats.close(cid)
        clock.now = NOW + 10
        thread = client.get(f"/api/chat-threads/{tid}").json()
        assert "live" not in thread
        assert thread["cache"] == {"used": 230500, "ttl": HOUR, "left_s": HOUR - 10, "cold": False}
        clock.now = NOW + 2 * HOUR
        assert client.get(f"/api/chat-threads/{tid}").json()["cache"]["cold"] is True
        # The list of chats does not carry it, and nothing else of the usage block was kept.
        listed = client.get("/api/chat-threads").json()
        rows = listed["threads"] if isinstance(listed, dict) else listed
        assert rows and all("cache" not in row for row in rows)
        assert "ephemeral" not in json.dumps(thread)


def test_an_agent_that_does_not_report_its_cache_gets_no_chip(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_context, "_now", Clock())
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": app.state.ctx.csrf_token}
        cid = start(client, headers, "codex", "gpt-6.2-sol")["id"]
        ask(client, headers, app, cid, "big")
        info = client.get(f"/api/agents/{cid}").json()
        assert info["context"]["used"] == 220000
        assert info["cache"] == {"used": 220000, "ttl": 0, "left_s": None, "cold": False}
        assert not any("cache_ttl" in e for e in _events(client, cid))


# ------------------------------------------------------------------ the quota chip

def test_the_quota_chip_shows_the_chat_agents_tightest_window():
    windows = _windows(NOW)
    claude = chat_quota.chip("claude-code", "claude-sonnet-4-6", windows, NOW)
    # The week is the tight one: a fresh 5-hour window does not help while it is nearly used up.
    assert claude == {"provider": "claude", "kind": "week", "left": 9, "used": 91,
                      "resets_at": NOW + 3 * 86400, "age_s": 60, "age": "", "warn": True, "exhausted": False}
    codex = chat_quota.chip("codex", "gpt-6.2-sol", windows, NOW)
    assert (codex["provider"], codex["kind"], codex["left"], codex["warn"]) == ("codex", "week", 60, False)
    # An old reading says its age; 99 % used is past the limit's line.
    gemini = chat_quota.chip("gemini", "gemini-4-neon", windows, NOW)
    assert (gemini["age"], gemini["exhausted"], gemini["warn"]) == ("3h 00m", True, True)
    # OpenCode spends its Go plan only with a Go model; no reading, no chip.
    assert chat_quota.chip("opencode", "local-inkling/inkling-2-mini", windows, NOW) is None
    assert chat_quota.chip("opencode", "opencode-go/kimi-k3", windows, NOW) is None
    assert chat_quota.provider("opencode", "opencode-go/kimi-k3") == "opencode"
    # A window that has reset since it was read has no reset time to show.
    reset = [quotas.Window("claude", "5h", 80.0, NOW - 10, NOW - 4 * HOUR, "statusline").view(NOW)]
    assert chat_quota.chip("claude-code", "opus", reset, NOW)["resets_at"] is None


def test_the_route_answers_for_the_agent_it_is_asked_about(tmp_path, monkeypatch):
    monkeypatch.setattr(quotas, "all_windows", lambda data_dir, codex_home: _windows(time.time()))
    app, _scratch = _make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        claude = client.get("/api/chat-quota?agent=claude-code&model=claude-sonnet-4-6").json()["chip"]
        codex = client.get("/api/chat-quota?agent=codex&model=gpt-6.2-sol").json()["chip"]
        assert (claude["provider"], claude["left"]) == ("claude", 9)
        assert (codex["provider"], codex["left"]) == ("codex", 60)
        assert client.get("/api/chat-quota?agent=opencode&model=x").json() == {"chip": None}
        assert client.get("/api/chat-quota?agent=local").status_code == 422
        page = client.get("/chat?agent=claude-code").text
        assert "data-quota-chip hidden" in page and "data-cold-chip" in page
        assert '"cold_keep": "Keep"' in page and '"cold_from": 200000' in page


# ------------------------------------------------------------------ the page, in Chromium

def _browser_app(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_claude", lambda: "claude")
    monkeypatch.setattr(web, "catalog", lambda agent: CLAUDE_CATALOG if agent == "claude-code" else {})
    monkeypatch.setattr(quotas, "all_windows", lambda data_dir, codex_home: _windows(time.time()))
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en",
                                  chat_scratch=str(tmp_path / "scratch")))
    history = app.state.ctx.chat_history

    def thread(title: str, answered_ago: float) -> str:
        tid = history.create_thread(agent="claude-code", model="claude-sonnet-4-6", effort="low",
                                    folder_key="scratch", title=title)["id"]
        history.append_message(tid, "user", "Read the whole repository")
        history.append_message(tid, "assistant", "Done, it is long.", meta="end_turn")
        history.set_cache(tid, 240000, HOUR, time.time() - answered_ago)
        return tid

    return app, thread


class FakeAgent:
    """Answers the page's agent routes: start, prompt, compact and the event stream."""

    def __init__(self, thread_id: str):
        self.thread_id = thread_id
        self.calls: list[tuple[str, dict]] = []

    def install(self, page) -> None:
        chat = {"id": "fake", "agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low",
                "folder": "scratch", "mode": "confirm", "alive": True, "busy": False,
                "thread_id": self.thread_id, "queue": [], "plan": [], "goal": None,
                "context": {"used": 0, "limit": 0, "can_compact": True, "compacting": False},
                "cache": {"used": 0, "ttl": 0, "left_s": None, "cold": False}}

        def answer(route, name, body, status=200):
            self.calls.append((name, route.request.post_data_json or {}))
            route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

        page.route("**/api/agents", lambda route: answer(route, "start", chat))
        page.route("**/api/agents/fake/prompt", lambda route: answer(
            route, "prompt", {"queued": any(n == "compact" for n, _ in self.calls), "queue": []}, 202))
        page.route("**/api/agents/fake/compact", lambda route: answer(route, "compact", {}, 202))
        page.route("**/api/agents/fake/events*", lambda route: route.fulfill(
            status=200, content_type="text/event-stream", body="event: idle\ndata: {}\n\n"))

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


def _serve(app):
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    listener = socket.create_server(("127.0.0.1", 0))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    return server, worker, listener


def _until(page, check, what, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        page.evaluate("0")          # Playwright hands over route calls only during its own calls
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def test_in_chromium_the_chips_show_and_keep_sends_as_written(tmp_path, monkeypatch, chromium):  # noqa: F811
    browser, expect = chromium
    app, thread = _browser_app(tmp_path, monkeypatch)
    cold, again, warm = thread("Cold one", 2 * HOUR), thread("Cold two", 2 * HOUR), thread("Warm one", 100)
    server, worker, listener = _serve(app)
    base = f"http://127.0.0.1:{listener.getsockname()[1]}/chat?agent=claude-code&thread="
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    try:
        # A cold conversation: the chip, and Keep sends the message as written. No compaction.
        page = context.new_page()
        agent = FakeAgent(cold)
        agent.install(page)
        page.goto(base + cold)
        chip = page.locator("[data-cold-chip]")
        expect(chip).to_be_visible()
        expect(page.locator("[data-cold-text]")).to_have_text("May be cold · 240k tokens")
        assert "1 hour" in chip.get_attribute("title")
        # Beside the model: Claude's tightest window, with the warning style from 90 % used.
        quota = page.locator("[data-quota-chip]")
        expect(quota).to_be_visible()
        assert quota.inner_text().startswith("9 % left · resets ")
        assert "is-warn" in quota.get_attribute("class")
        page.fill("[data-text]", "Ship it  as written")
        page.click("[data-cold-keep]")
        _until(page, lambda: "prompt" in agent.names(), "the message to be sent")
        assert agent.names() == ["start", "prompt"]
        assert agent.calls[1][1]["text"] == "Ship it  as written"
        expect(chip).to_be_hidden()
        page.close()

        # Compact first: the agent compacts, then the message waits in its queue and goes after.
        page = context.new_page()
        agent = FakeAgent(again)
        agent.install(page)
        page.goto(base + again)
        expect(page.locator("[data-cold-chip]")).to_be_visible()
        page.fill("[data-text]", "Now the tests")
        page.click("[data-cold-compact]")
        _until(page, lambda: "prompt" in agent.names(), "the queued message")
        assert agent.names() == ["start", "compact", "prompt"]
        assert agent.calls[2][1]["text"] == "Now the tests"
        page.close()

        # A warm conversation: no chip until its lifetime has passed, with nothing sent.
        page = context.new_page()
        agent = FakeAgent(warm)
        agent.install(page)
        page.clock.install()
        page.goto(base + warm)
        chip = page.locator("[data-cold-chip]")
        expect(page.locator("[data-quota-chip]")).to_be_visible()
        expect(chip).to_be_hidden()
        page.clock.run_for((HOUR - 200) * 1000)
        expect(chip).to_be_hidden()
        page.clock.run_for(200 * 1000)
        expect(chip).to_be_visible()
        assert agent.names() == []
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        listener.close()
