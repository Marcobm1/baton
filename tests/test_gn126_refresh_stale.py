"""GN-126: say "stale" (not "low") for an old quota reading, and let the owner refresh it.

Hermetic: the refresh is a fake callable, so no CLI runs and no quota is spent.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from test_orchestration import REPO, create, make_app

from baton.routes import orchestration as routes


@pytest.fixture(autouse=True)
def _fresh_rate_limit():
    routes._refresh_at.clear()
    routes._refreshing.clear()


@pytest.fixture
def env(tmp_path, monkeypatch):
    app, _lead = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    bridge = ctx.orchestration.bridge
    state: dict[str, tuple[str, int]] = {"claude-code": ("stale", 26 * 60)}
    bridge.quota_staleness = state.get
    bridge.quota_available = lambda agent: agent not in state
    calls: list[str] = []

    def refresh(name):
        calls.append(name)
        state.clear()          # the new reading is fresh
        return True, "ok"

    ctx.refresh_quota_fn = refresh
    client = TestClient(app, follow_redirects=False)
    return client, ctx, bridge, state, calls


def _oid(client, ctx):
    return create(client, ctx, workspace=REPO)


def _post(client, ctx, oid, provider="claude-code", csrf=None):
    return client.post(f"/townhall/orchestrations/{oid}/quota-refresh", data={
        "csrf": ctx.csrf_token if csrf is None else csrf, "provider": provider,
    })


def test_denial_says_stale_reset_unknown_or_low_apart(env):
    _, _, bridge, state, _ = env
    text = bridge.colleague_denial("claude-code")
    assert "stale" in text and "26 min old" in text and "limit 15 min" in text
    assert "below the floor" not in text

    state["claude-code"] = ("reset", 60)
    assert "before its window reset" in bridge.colleague_denial("claude-code")

    state.clear()
    bridge.quota_available = lambda agent: False
    bridge.quota_left = lambda agent: None
    assert "unknown: no reading yet" in bridge.colleague_denial("claude-code")
    bridge.quota_left = lambda agent: 20.0
    assert "below the floor of 25% (20% left)" in bridge.colleague_denial("claude-code")


def test_page_offers_refresh_only_for_a_stale_reading(env):
    client, ctx, _, state, _ = env
    oid = _oid(client, ctx)
    page = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Refresh now" in page and 'value="claude-code"' in page and "26 min old" in page
    assert f"/townhall/orchestrations/{oid}/quota-refresh" in page
    state.clear()
    assert "Refresh now" not in client.get(f"/townhall/orchestrations/{oid}").text


def test_refresh_runs_the_ping_then_retries_admission(env):
    client, ctx, _, state, calls = env
    oid = _oid(client, ctx)
    res = _post(client, ctx, oid)
    assert res.status_code == 303 and calls == ["claude"]
    page = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Refreshed Claude Code: admission passes now" in page
    assert "Refresh now" not in page


def test_refresh_that_leaves_admission_refused_shows_why(env):
    client, ctx, bridge, state, calls = env
    oid = _oid(client, ctx)
    bridge.quota_left = lambda agent: 20.0

    def refresh(name):
        state.clear()
        bridge.quota_available = lambda agent: False
        return True, "ok"

    ctx.refresh_quota_fn = refresh
    _post(client, ctx, oid)
    page = client.get(f"/townhall/orchestrations/{oid}").text
    assert "admission still refuses" in page and "below the floor of 25%" in page


def test_refresh_needs_the_csrf_token(env):
    client, ctx, _, _, calls = env
    oid = _oid(client, ctx)
    assert _post(client, ctx, oid, csrf="wrong").status_code == 403
    assert calls == []


def test_refresh_is_rate_limited_per_provider(env):
    client, ctx, _, state, calls = env
    oid = _oid(client, ctx)
    _post(client, ctx, oid)
    state["claude-code"] = ("stale", 30 * 60)
    _post(client, ctx, oid)
    assert calls == ["claude"]
    assert "wait" in client.get(f"/townhall/orchestrations/{oid}").text
    # Another provider has its own allowance.
    _post(client, ctx, oid, provider="codex")
    assert calls == ["claude", "codex"]


def test_refresh_only_for_claude_and_codex(env):
    client, ctx, _, _, calls = env
    oid = _oid(client, ctx)
    _post(client, ctx, oid, provider="gemini")
    assert calls == []
    assert "Choose Claude Code or Codex" in client.get(f"/townhall/orchestrations/{oid}").text


def test_failed_refresh_is_reported_and_unknown_objective_is_404(env):
    client, ctx, _, _, _ = env
    oid = _oid(client, ctx)
    ctx.refresh_quota_fn = lambda name: (False, "Claude Code CLI not found")
    _post(client, ctx, oid)
    assert "Could not refresh Claude Code: Claude Code CLI not found" in client.get(
        f"/townhall/orchestrations/{oid}").text
    assert _post(client, ctx, "nope", provider="codex").status_code == 404


def test_crashing_refresh_is_logged_not_raised(env):
    client, ctx, _, _, _ = env
    oid = _oid(client, ctx)

    def boom(name):
        raise RuntimeError("secret detail")

    ctx.refresh_quota_fn = boom
    assert _post(client, ctx, oid).status_code == 303
    page = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Could not refresh Claude Code: RuntimeError" in page and "secret detail" not in page


def test_spanish_page_has_the_button(env):
    client, ctx, _, _, _ = env
    from baton.i18n import strings
    assert strings("es")["or_q_refresh"] == "Actualizar ahora"
    assert set(k for k in strings("en") if k.startswith("or_q_")) == set(
        k for k in strings("es") if k.startswith("or_q_"))
