"""UX-02: PC and container states on one panel. All probes here are fakes."""

import asyncio
from contextlib import closing
import json
from threading import Event

import pytest

from baton import agent_accounts, agent_chat, agent_prefs, sandbox
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401
from test_chat_layout_browser import pytestmark as browser_only
from test_hx25_composer_menu import huo  # noqa: F401
from test_hx145_picker import workspace  # noqa: F401

URL = "/api/agent-accounts"
STREAM = {"Accept": "text/event-stream"}


def _results(response):
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "content-encoding" not in response.headers
    events = [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line]
    assert all(set(event) == {"agent", "target", "state"} for event in events)
    states = {(event["agent"], event["target"]): event["state"] for event in events}
    assert len(states) == len(events)
    return states


def test_status_is_allowlisted_and_skips_disabled_agents(huo, monkeypatch, caplog):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    agent_prefs.set_on(ctx.settings.data_dir, "claude-code", False)
    probes = []
    private = "private@example.test"

    def setup(agent):
        probes.append(("sandbox", agent))
        if agent == "codex":
            return [{"step": "image", "command": private}, {"step": "login", "command": private}]
        raise RuntimeError(private)

    def check(versions, agent):
        probes.append(("pc", agent))
        return "missing" if agent == "codex" else "ready"

    monkeypatch.setattr(ctx.agent_chats, "sandbox_setup", setup)
    monkeypatch.setattr(agent_accounts, "_check", check)
    assert client.post(URL, headers=STREAM).status_code == 403
    headers = headers | STREAM
    assert client.post(URL, headers=headers | {"Origin": "https://other.invalid"}).status_code == 403
    assert client.post(URL + "?agent=invalid", headers=headers).status_code == 404
    assert not probes
    response = client.post(URL, headers=headers, json={"mode": "host", "command": private})
    assert _results(response) == {
        ("codex", "pc"): "missing", ("codex", "sandbox"): "unavailable",
        ("claude-code", "pc"): "off", ("claude-code", "sandbox"): "off",
        ("gemini", "pc"): "ready", ("gemini", "sandbox"): "unknown",
    }
    assert len(probes) == 4 and all(agent != "claude-code" for _, agent in probes)
    assert private not in response.text and private not in caplog.text


def test_retry_detects_a_completed_login_without_clearing_another_agent(huo, monkeypatch):  # noqa: F811
    app, client, headers = huo
    monkeypatch.setattr(agent_accounts, "_check", lambda *args: "ready")
    monkeypatch.setattr(agent_chat, "sandbox_setup", sandbox.sandbox_setup)
    monkeypatch.setattr(sandbox, "_signin_cache", {})
    monkeypatch.setattr(sandbox, "find_docker", lambda: "fake")
    monkeypatch.setattr(sandbox, "docker_running", lambda: True)
    monkeypatch.setattr(sandbox, "docker_available", lambda image: True)
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: True)
    calls = []

    def interrupted(agent, image):
        calls.append(agent)
        return calls.count(agent) > 1

    monkeypatch.setattr(sandbox, "_ask_signed_in", interrupted)
    image = app.state.ctx.agent_chats.agents_sandbox_image
    assert sandbox.agent_signed_in("gemini", image) is False
    for status in ("signed-out", "ready"):
        result = client.post(URL + "?agent=codex", headers=headers | STREAM)
        assert _results(result) == {("codex", "pc"): "ready", ("codex", "sandbox"): status}
    assert ("gemini", image) in sandbox._signin_cache
    assert calls == ["gemini", "codex", "codex"]


@pytest.mark.parametrize("stage", ["queued", "running"])
def test_concurrent_devices_share_the_slow_probe_and_disabling_wins(huo, monkeypatch, stage):  # noqa: F811
    ctx = huo[0].state.ctx
    blocked, release = Event(), Event()
    calls = []
    status = agent_accounts._status

    def pause():
        blocked.set()
        assert release.wait(30)

    def probe(ctx, agent, target):
        # Hold a queued PC check before the first preference read.
        if target == "pc" and stage == "queued":
            pause()
        return status(ctx, agent, target)

    def check(versions, agent):
        calls.append(agent)
        if stage == "running":
            pause()
        return "ready"

    monkeypatch.setattr(agent_accounts, "_status", probe)
    monkeypatch.setattr(agent_accounts, "_check", check)
    monkeypatch.setattr(agent_accounts, "_sandbox", lambda *args: "signed-out")

    async def devices():
        active = {}
        first, second = (agent_accounts.stream(ctx, active, ("codex",)) for _ in range(2))
        try:
            assert '"signed-out"' in await anext(first)
            # A sandbox result alone says nothing about how far the PC worker got.
            assert await asyncio.to_thread(blocked.wait, 30)
            shared = active["codex", "pc"]
            assert '"signed-out"' in await anext(second)
            assert active["codex", "pc"] is shared
            await first.aclose()
            agent_prefs.set_on(ctx.settings.data_dir, "codex", False)
        finally:
            release.set()
        result = json.loads((await anext(second)).removeprefix("data: "))
        assert result == {"agent": "codex", "target": "pc", "state": "off"}
        assert not active
        assert calls == (["codex"] if stage == "running" else [])

    asyncio.run(devices())


@browser_only
def test_phone_can_retry_one_agent_while_another_is_still_checking(chromium, workspace, monkeypatch):  # noqa: F811
    browser, expect = chromium
    release, checks = Event(), []

    def host(versions, agent):
        checks.append(agent)
        if agent == "gemini":
            assert release.wait(40)
        return "ready"

    def container(ctx, agent):
        return "ready" if agent != "gemini" else "signed-out"

    monkeypatch.setattr(agent_accounts, "_check", host)
    monkeypatch.setattr(agent_accounts, "_sandbox", container)
    with closing(browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                     color_scheme="dark", reduced_motion="reduce")) as context:
        page = context.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        open_button = page.locator("[data-accounts-open]:visible")
        panel = page.locator("[data-accounts]")
        codex, claude, gemini = [panel.locator(f'[data-account="{agent}"]') for agent in agent_accounts.PROVIDERS]
        refresh = codex.locator("[data-account-retry]")
        try:
            assert not checks
            open_button.tap()
            expect(codex).to_have_attribute("data-account-state", "ready")
            expect(claude).to_have_attribute("data-account-state", "ready")
            expect(gemini.locator("code:visible")).to_have_text("baton sandbox-login gemini")
            expect(gemini).to_have_attribute("data-account-state", "wait")
            expect(panel.locator("[data-use-account]:visible")).to_have_count(0)
            expect(refresh).to_be_enabled()
            with page.expect_request("**/api/agent-accounts?agent=codex") as retried:
                refresh.tap()
            assert retried.value.method == "POST" and retried.value.headers["x-baton-csrf"]
            expect(refresh).to_be_enabled()
            expect(gemini).to_have_attribute("data-account-state", "wait")
        finally:
            release.set()
        expect(gemini.locator("[data-use-account]")).to_be_visible()
        assert sorted(checks) == ["claude-code", "codex", "codex", "gemini"]
        expect(page.locator('[data-mode][value="confirm"]')).to_be_checked()
        page.evaluate("document.fonts.ready")
        assert refresh.bounding_box()["height"] >= 44 and refresh.bounding_box()["width"] >= 44
        page.set_viewport_size({"width": 320, "height": 700})
        assert panel.evaluate("el => el.scrollWidth <= el.clientWidth")
        page.keyboard.press("Escape")
        expect(open_button).to_be_focused()


@browser_only
def test_the_two_columns_fit_and_login_commands_follow_the_right_session(chromium, workspace, monkeypatch):  # noqa: F811
    browser, expect = chromium
    monkeypatch.setattr(agent_accounts, "_check", lambda *args: "ready")
    monkeypatch.setattr(agent_accounts, "_sandbox", lambda ctx, agent: "signed-out" if agent == "gemini" else "ready")
    for width in (390, 1440):
        with closing(browser.new_context(viewport={"width": width, "height": 844}, is_mobile=width == 390,
                                         has_touch=width == 390, reduced_motion="reduce")) as context:
            page = context.new_page()
            page.goto(workspace + "/chat?agent=gemini")
            page.locator("[data-accounts-open]:visible").click()
            panel = page.locator("[data-accounts]")
            expect(panel.locator("[data-accounts-retry]")).to_be_enabled()
            expect(panel.locator("[data-use-account]:visible")).to_have_count(1)
            expect(panel.locator("code:visible")).to_have_text("baton sandbox-login gemini")
            page.evaluate("document.fonts.ready")
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                assert panel.evaluate("""el => {
                    const login = el.querySelector('code:not([hidden])').getBoundingClientRect();
                    const status = el.querySelector('[data-sandbox-status]').getBoundingClientRect();
                    return login.right > status.left && el.scrollWidth <= el.clientWidth;
                }""")
                page.screenshot(path=ARTIFACTS / "ux02" / f"accounts-{width}-{scheme}.png", animations="disabled")


@browser_only
def test_broken_stream_keeps_finished_rows_and_retry_focus(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        page.route("**/api/agent-accounts", lambda route: route.fulfill(
            content_type="text/event-stream",
            body='data: {"agent":"codex","target":"pc","state":"ready"}\n\n'
                 'data: {"agent":"claude-code","target":"pc","state":"off"}\n\n'
                 'data: {"agent":"gemini","target":"pc","state":"off"}\n\n'))
        page.route("**/api/agent-accounts?agent=codex", lambda route: route.fulfill(
            content_type="text/event-stream",
            body='data: {"agent":"codex","target":"pc","state":"ready"}\n\n'
                 'data: {"agent":"codex","target":"sandbox","state":"unavailable"}\n\n'))
        page.goto(workspace + "/chat?agent=gemini")
        page.locator("[data-accounts-open]:visible").click()
        warning = page.locator("[data-accounts] [role=alert]")
        expect(warning).to_be_visible()
        row = page.locator('[data-account="codex"]')
        expect(row).to_have_attribute("data-account-state", "ready")
        expect(row).to_have_attribute("data-sandbox-state", "unknown")
        retry = row.locator("[data-account-retry]")
        retry.press("Enter")
        expect(row).to_have_attribute("data-sandbox-state", "unavailable")
        expect(warning).to_be_hidden()
        expect(retry).to_be_focused()
