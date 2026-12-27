"""UX-03. A common model browser writes to the original forms, never a new launch path."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from baton import agent_prefs, web
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_hx25_composer_menu import huo  # noqa: F401
from test_hx74_agents import page  # noqa: F401
from test_hx143_chat_debate import BODY, CLAUDE, CODEX, START, debates  # noqa: F401


def test_repeated_pairs_are_rejected_for_immediate_and_scheduled_debates(debates):  # noqa: F811
    app, ctx, starts = debates
    client = TestClient(app, follow_redirects=False)
    data = {"csrf": ctx.csrf_token, "topic": "Compare these", "participant_provider": ["codex", "codex"],
            "participant_model": [CODEX["model"], CODEX["model"] + " "]}
    for path in ("/townhall", "/townhall/schedules"):
        response = client.post(path, data={**data, "name": "Demo", "interval_hours": "12"})
        assert response.status_code == 400
        assert response.json()["detail"] == ctx.t["cd_changed"]
    assert starts == [] and not ctx.townhall.store.list_schedules()


def test_effort_is_checked_per_model_and_persisted_for_schedules(debates):  # noqa: F811
    app, ctx, starts = debates
    client = TestClient(app, follow_redirects=False)
    data = {"csrf": ctx.csrf_token, "topic": "Compare these", "participant_provider": ["codex", "claude-code"],
            "participant_model": [CODEX["model"], CLAUDE["model"]], "name": "Demo", "interval_hours": "12",
            "guest_scope": "none"}
    for path in ("/townhall", "/townhall/schedules"):
        for bad in (["high"], ["medium", ""], ["", "high"], ["--unsafe", "medium"]):
            assert client.post(path, data={**data, "participant_effort": bad}).status_code in (400, 409)
        assert client.post(path, data={**data, "participant_effort": ["", "medium"]}).status_code == 303
    assert [p.effort for p in starts[0].participants] == ["", "medium"]
    assert [p.effort for p in ctx.townhall.store.list_schedules()[0].participants] == ["", "medium"]
    assert client.post("/townhall", data={**data, "demo_mode": "1", "participant_effort": ["high", ""]}).status_code == 400
    assert len(starts) == 1


def test_inline_retries_include_effort_but_duplicates_ignore_it(debates):  # noqa: F811
    app, ctx, starts = debates
    client = TestClient(app)
    headers = {"X-Baton-CSRF": ctx.csrf_token}

    def send(first, second=CLAUDE):
        return client.post(START, headers=headers, json={**BODY, "people": [first, second]})

    assert send({**CODEX, "effort": "medium"}).status_code == 409
    assert send({**CODEX, "effort": "high"}, CODEX).status_code == 409
    assert not starts
    first = send(CODEX)
    assert first.status_code == 200 and send({**CODEX, "effort": ""}).json() == first.json()
    again = send({**CODEX, "effort": "high"})
    assert again.status_code == 200 and again.json()["id"] != first.json()["id"]
    assert send({**CODEX, "effort": "high"}).json() == again.json()
    assert [cfg.participants[0].effort for cfg in starts] == ["", "high"]


@pytest.fixture
def workspace(debates, monkeypatch):  # noqa: F811
    app, ctx, starts = debates
    monkeypatch.setattr(web, "opencode_models", lambda: ["opencode-go/qwen4-max", "opencode/paid-model"])
    ctx.runner.agents_available = lambda: {
        "codex": "", "claude-code": "", "opencode": "", "gemini": "missing", "local": "missing",
    }
    agent_prefs.mark(ctx.settings.data_dir, "claude-code", "claude-opus", "hidden", True)
    with chat_site(app) as base:
        yield base, ctx, starts


def _fits(dialog, width):
    assert dialog.evaluate("""d => d.scrollWidth === d.clientWidth && d.getBoundingClientRect().right <= document.documentElement.clientWidth &&
        d.getBoundingClientRect().bottom <= innerHeight && document.documentElement.scrollWidth <= document.documentElement.clientWidth""")
    if width >= 720:
        assert dialog.evaluate("""d => {
            const box = cls => d.querySelector(cls).getBoundingClientRect();
            const first = box('.fm-pick'), search = box('.fm-search');
            return first.top >= search.bottom && first.top - search.bottom < first.height;
        }""")
    if width <= 390:
        assert dialog.locator("button:visible").evaluate_all(
            "bs => bs.every(b => b.getBoundingClientRect().height >= 44 && b.getBoundingClientRect().width >= 44)")


@browser_only
@pytest.mark.parametrize("width,scheme", [(320, "dark"), (390, "light"), (1440, "dark")])
def test_task_keyboard_effort_favourite_and_unchanged_draft(chromium, workspace, width, scheme):  # noqa: F811
    browser, expect = chromium
    base, ctx, starts = workspace
    with closing(browser.new_page(viewport={"width": width, "height": 844}, color_scheme=scheme, reduced_motion="reduce",
                                  has_touch=width <= 390, is_mobile=width <= 390)) as tab:
        errors, posts = [], []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
        assert tab.goto(base + "/tasks/new?agent=claude-code").ok
        tab.fill(".task-form [name=title]", "Review")
        browse = tab.locator("#task-settings .fm-browse")
        browse.press("Enter")
        dialog = tab.locator(".fm-dialog")
        expect(dialog).to_be_visible()
        expect(dialog.locator('[data-provider=gemini]')).to_have_count(0)
        expect(dialog.locator('[data-model=claude-opus]')).to_have_count(0)
        expect(dialog.locator('[data-model=claude-sonnet]')).to_be_visible()
        _fits(dialog, width)
        tab.keyboard.press("Escape")
        expect(browse).to_be_focused()
        assert posts == []
        browse.click()
        search = dialog.locator("input")
        search.fill("astra")
        search.press("ArrowDown")
        expect(dialog.locator(".fm-pick")).to_be_focused()
        tab.keyboard.press("ArrowRight")
        expect(dialog.locator(".cc-pop-tab").first).to_be_focused()
        dialog.locator(".cc-pop-tab").last.press("Enter")
        expect(dialog).to_have_count(0)
        expect(tab.locator('input[value="local:codex"]')).to_be_checked()
        expect(tab.locator('.task-form [name="model"]')).to_have_value(CODEX["model"])
        expect(tab.locator('.task-form [name="effort"]')).to_have_value("high")
        browse.click()
        star = dialog.locator("[data-star]")
        tab.route("**/api/agent-models", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
        star.press("Enter")
        expect(dialog.locator(".fm-error")).to_be_visible()
        expect(star).to_have_attribute("aria-pressed", "false")
        star.press("Enter")
        expect(star).to_have_attribute("aria-pressed", "true")
        expect(dialog.locator('.cc-provider[data-provider=fav]')).to_be_visible()
        assert CODEX["model"] in ctx.agent_prefs["models"]["codex"]["fav"]
        dialog.locator(".cc-provider[aria-pressed=true]").press("ArrowRight")
        expect(dialog.locator('.cc-provider[data-provider=opencode]')).to_have_attribute("aria-pressed", "true")
        paid = dialog.locator('[data-model="opencode/paid-model"]')
        expect(paid).to_contain_text(ctx.t["fm_payg"])
        _fits(dialog, width)
        paid.click()
        expect(tab.locator("#oc-payg-warning")).to_be_visible()
        expect(tab.locator(".task-form [name=title]")).to_have_value("Review")
        expect(tab.locator(".task-form [name=effort]")).to_be_disabled()
        assert len(posts) == 2 and all(url.endswith("/api/agent-models") for url in posts)
        assert not starts and errors == []
        # A saved choice is preserved natively, but never promoted to a new suggestion.
        agent_prefs.choose(ctx.settings.data_dir, "task", "claude-code", "claude-opus")
        tab.goto(base + "/tasks/new")
        browse.click()
        search.fill("opus")
        expect(dialog.locator(".fm-pick")).to_have_count(0)
        search.fill("astra")
        expect(dialog.locator("[data-star]")).to_have_attribute("aria-pressed", "true")


@browser_only
def test_debate_forms_keep_provider_pairs_and_never_admit_duplicates(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, ctx, starts = workspace
    agent_prefs.mark(ctx.settings.data_dir, "codex", CODEX["model"], "fav", True)
    with closing(browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)) as tab:
        tab.goto(base + "/townhall")
        tab.fill("#th-topic", "Compare")
        for _ in range(2):
            tab.click("[data-next]")
        dialog = tab.locator(".fm-dialog")
        for surface in ("#council", "#team-schedules"):
            if surface == "#team-schedules":
                tab.click('[data-open-details="th-sched-new"]')
            rows = tab.locator(surface + " [data-th-slot]")
            rows.first.locator(".fm-browse").click()
            expect(dialog.locator('.cc-provider[data-provider=fav]')).to_have_attribute("aria-pressed", "true")
            expect(dialog.locator(".fm-effort")).to_be_visible()
            dialog.locator(".cc-pop-tab").last.press("Enter")
            expect(rows.first.locator("[name=participant_effort]")).to_have_value("high")
            expect(rows.first.locator("[data-th-family]")).to_have_value("codex")
            expect(rows.first.locator("[data-th-model]")).to_have_value(CODEX["model"])
            rows.last.locator(".fm-browse").click()
            expect(dialog.locator(".fm-pick")).to_be_disabled()
            dialog.locator("input").fill("sonnet")
            dialog.locator("input").press("Enter")
            expect(rows.last.locator("[data-th-model]")).to_have_value(CLAUDE["model"])
            rows.last.locator("[data-th-family]").select_option("codex")
            rows.last.locator("[data-th-model]").select_option(CODEX["model"])
            assert rows.last.locator("[data-th-model]").evaluate("s => !s.validity.valid")
            rows.last.locator(".fm-browse").click()
            dialog.locator("input").fill("paid-model")
            dialog.locator("input").press("Enter")
            expect(rows.last.locator(".team-info")).to_contain_text(ctx.t["cd_cost"])
            assert rows.last.locator("[data-th-model]").evaluate("s => s.validity.valid")
        assert not starts


@browser_only
def test_in_chat_picker_preserves_confirmation_and_inline_result(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    base, _, starts = workspace
    with closing(browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)) as tab:
        tab.goto(base + "/chat?agent=codex")
        text = tab.locator("[data-text]")
        text.fill("Quiero un debate entre dos modelos sobre el mapa")
        text.press("Control+Enter")
        editor = tab.locator("[data-debate-dialog]")
        editor.locator("[data-cd-model]").first.select_option(CODEX["model"])
        editor.locator("[name=participant_effort]").first.select_option("high")
        browse = editor.locator(".fm-browse").last
        browse.click()
        dialog = tab.locator(".fm-dialog")
        dialog.locator("input").fill("astra")
        expect(dialog.locator(".fm-pick")).to_be_disabled()
        tab.keyboard.press("Escape")
        expect(browse).to_be_focused()
        browse.press("Enter")
        dialog.locator("input").fill("paid")
        dialog.locator("input").press("Enter")
        start = editor.locator("[data-cd-start]")
        expect(start).to_be_disabled()
        editor.locator("[name=pay]").check()
        expect(start).to_be_enabled()
        assert not starts
        start.click()
        expect(tab.locator(".cd-card")).to_contain_text("Usar una copia.")
        assert [p.effort for p in starts[0].participants] == ["high", ""]
        assert [(p.provider, p.model) for p in starts[0].participants] == [
            ("codex", CODEX["model"]), ("opencode", "opencode/paid-model")]


@browser_only
def test_shared_agent_preset_saves_model_and_effort_together(chromium, page):  # noqa: F811
    browser, expect = chromium
    with chat_site(page.app) as base, closing(browser.new_page()) as tab:
        saves = []
        tab.on("request", lambda r: saves.append(r.url) if r.method == "POST" and r.url.endswith("/machines/agent-start") else None)
        agent_prefs.mark(page.data, "claude-code", "haiku", "hidden", True)
        tab.goto(base + "/settings#s-agents")
        first = tab.locator("#start-task")
        expect(first.locator('option[value="claude-code|opus"]')).to_have_count(1)
        first.locator(".fm-browse").click()
        dialog = tab.locator(".fm-dialog")
        dialog.locator("input").fill("opus")
        dialog.locator(".cc-pop-tab").last.press("Enter")
        tab.wait_for_url("**/settings?start=task#start-task")
        assert len(saves) == 1
        assert page.ctx.agent_prefs["task"] == {"agent": "claude-code", "model": "opus", "effort": "high"}
        expect(first.locator('option[value="claude-code|opus"]')).to_have_count(1)
        first.locator(".fm-browse").click()
        dialog.locator("input").fill("haiku")
        expect(dialog.locator(".fm-pick")).to_have_count(0)
        assert page.ctx.agent_prefs["models"]["claude-code"]["hidden"] == ["haiku"]
