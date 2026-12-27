"""HX-145: switch providers before starting and keep the old model until the agent confirms."""

from contextlib import closing
from datetime import datetime, timezone

import pytest

from baton import web
from baton.config import Settings
from test_chat_layout_browser import chat_site, chromium, pytestmark, server  # noqa: F401
from test_chat_settings_browser import CATALOG, codex_server  # noqa: F401
from test_hx10_pin_archive import _make
from test_paper_night_browser import BASE, served  # noqa: F401

GEMINI = {name: {"label": name, "efforts": ["low", "medium", "high", "xhigh"]}
          for name in ("Gemini Neon", "Gemini Carbon", "Gemini Helium", "Orchestrator (Neon)")}
CHIP = '[data-cc-chip="model"]'
PANEL = "[data-accounts]"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "find_agy", lambda: "fake-agy")
    monkeypatch.setattr(web, "catalog", lambda agent: GEMINI if agent == "gemini" else CATALOG)
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    missing = [{"step": "login", "command": "baton sandbox-login gemini"}]
    monkeypatch.setattr(ctx.agent_chats, "sandbox_setup", lambda *_a, **_kw: missing)
    monkeypatch.setattr(ctx.agent_chats, "confirm_setup", lambda *_a, **_kw: missing)
    with chat_site(app) as base:
        yield base


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_short_quota_does_not_clip_its_reset_or_the_provider_menu(chromium, workspace, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": width, "height": 844}, is_mobile=width < 600,
                                     has_touch=width < 600, timezone_id="UTC", reduced_motion="reduce")) as context:
        page = context.new_page()
        page.clock.set_fixed_time(datetime(2026, 12, 27, tzinfo=timezone.utc))
        page.route("**/api/chat-quota?*", lambda route: route.fulfill(json={"chip": {
            "warn": True, "left": 5, "used": 95, "kind": "5h", "resets_at": 1798482660}}))
        assert page.goto(workspace + "/chat?agent=gemini").ok
        quota = page.locator("[data-quota-chip]")
        expect(quota).to_contain_text("5 %")
        expect(quota).to_contain_text("18:31")
        page.evaluate("document.fonts.ready")
        assert quota.evaluate("el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight")
        page.locator(CHIP).click()
        pop = page.locator("[data-cc-popover]")
        marks = pop.locator('.cc-pop-opt .agent-logo[data-agent="gemini"]')
        expect(marks).to_have_count(len(GEMINI))
        assert marks.first.evaluate("el => getComputedStyle(el).maskImage.includes('gemini.svg')")
        assert pop.evaluate("""el => {
            const rect = el.getBoundingClientRect();
            const row = el.querySelector('.cc-pop-row:has(.is-active)');
            return rect.top >= 0 && rect.right <= innerWidth && el.scrollWidth <= el.clientWidth &&
                getComputedStyle(row).backgroundColor !== 'rgba(0, 0, 0, 0)' &&
                row.childElementCount === 2 && row.scrollWidth <= row.clientWidth;
        }""")
        page.keyboard.press("Escape")
        expect(page.locator(CHIP)).to_be_focused()
        page.locator('[data-cc-chip="agent"]').click()
        for agent in ("gemini", "claude-code", "codex"):
            expect(pop.locator(f'.agent-logo[data-agent="{agent}"]')).to_be_visible()


def test_browse_once_then_commit_a_different_provider_with_the_draft(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        queries = []
        page.on("request", lambda r: queries.append(r.url) if "/api/agent-models?agent=codex" in r.url else None)
        here = workspace + "/chat?agent=gemini"
        assert page.goto(here).ok
        page.locator("[data-text]").fill("a draft for the model")
        page.locator(CHIP).click()
        search = page.locator(".cc-pop-search:visible")
        expect(search).to_be_focused()
        search.fill("gmn crb")
        expect(page.locator(".cc-pop-opt:visible")).to_have_text(["Gemini Carbon"])
        search.press("Enter")
        expect(page.locator(CHIP)).to_contain_text("Carbon")
        page.locator(CHIP).click()
        codex = page.locator('[data-provider="codex"]')
        codex.click()
        preview = page.locator(".cc-preview")
        expect(preview.locator(".cc-pop-opt").first).to_be_visible()
        codex.press("ArrowRight")
        expect(codex).to_have_attribute("aria-pressed", "false")
        page.locator('[data-provider="gemini"]').click()
        expect(preview).to_be_hidden()
        expect(page.locator(CHIP)).to_contain_text("Carbon")
        expect(page).to_have_url(here)
        codex.click()
        search.fill("sol")
        expect(preview.locator(".cc-pop-opt")).to_have_count(1)
        assert len(queries) == 1
        search.press("Enter")
        page.wait_for_url("**/chat?agent=codex&model=gpt-6.2-sol&folder=*")
        expect(page.locator(CHIP)).to_contain_text("Sol")
        expect(page.locator("[data-text]")).to_have_value("a draft for the model")
        page.locator("[data-text]").fill("edited before going back")
        page.locator('[data-cc-chip="agent"]').click()
        page.locator('.cc-pop-opt:has([data-agent="gemini"])').click()
        page.wait_for_url("**/chat?agent=gemini&folder=*&switch=1")
        expect(page.locator("[data-text]")).to_have_value("edited before going back")
        expect(page.locator('[data-mode][value="confirm"]')).to_be_checked()


def test_missing_container_keeps_draft_and_requires_an_explicit_host_choice(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        scans, starts = [], []

        def check(route):
            scans.append(route.request)
            route.fulfill(json={"accounts": [{"agent": "codex", "state": "signed-out"},
                                             {"agent": "claude-code", "state": "off"},
                                             {"agent": "gemini", "state": "ready"}]})

        page.route("**/api/agent-accounts", check)
        page.on("request", lambda r: starts.append(r.post_data_json) if r.url.endswith("/api/agents") and r.method == "POST" else None)
        assert page.goto(workspace + "/chat?agent=gemini").ok
        draft = page.locator("[data-text]")
        draft.fill("keep this")
        page.locator("[data-send]").click()
        connect = page.locator("[data-accounts-open]:visible")
        expect(page.locator("[data-log]")).to_contain_text("baton sandbox-login gemini")
        assert not scans
        connect.click()
        dialog = page.locator(PANEL)
        expect(dialog.locator("[data-use-account]:visible")).to_have_count(1)
        expect(dialog.locator("code:visible")).to_have_text("codex login")
        expect(dialog.locator("[data-manage]:visible")).to_have_attribute("href", "/settings#agent-claude-code")
        assert len(scans) == 1 and scans[0].method == "POST" and scans[0].headers["x-baton-csrf"]
        expect(page.locator('[data-mode][value="confirm"]')).to_be_checked()
        page.keyboard.press("Escape")
        expect(connect).to_be_focused()
        connect.click()
        dialog.locator("[data-use-account]:visible").click()
        expect(dialog).to_be_hidden()
        expect(page.locator('[data-mode][value="host"]')).to_be_checked()
        expect(draft).to_have_value("keep this")
        assert [r["mode"] for r in starts] == ["confirm"]
        page.route("**/api/agents", lambda r: r.fulfill(status=403, json={"detail": "Fake provider"}))
        page.locator("[data-send]").click()
        expect(page.locator("[data-log]")).to_contain_text("Fake provider")
        assert [r["mode"] for r in starts] == ["confirm", "host"] and not starts[1]["open_web"]


def test_pending_switch_is_visible_but_cannot_send_and_failure_rolls_back(chromium, codex_server):  # noqa: F811
    browser, expect = chromium
    base, missing = codex_server
    missing.clear()
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        pending = []
        page.route("**/api/agents/*/settings", lambda route: pending.append(route))
        assert page.goto(base + "/chat?agent=codex&model=gpt-6.2-astra").ok
        text = page.locator("[data-text]")
        text.fill("settings?")
        page.locator("[data-send]").click()
        expect(page.locator(".msg-assistant").last).to_contain_text("Using gpt-6.2-astra")
        chip = page.locator(CHIP)
        chip.click()
        page.locator(".cc-pop-opt.is-active").click()
        assert not pending
        text.fill("hold this")
        chip.click()
        with page.expect_request("**/api/agents/*/settings"):
            page.locator(".cc-pop-opt", has_text="Sol").click()
        expect(chip).to_contain_text("Sol")
        expect(page.locator("[data-send]")).to_be_disabled()
        text.press("Enter")
        expect(text).to_have_value("hold this")
        assert len(pending) == 1
        pending[0].fulfill(status=400, json={"detail": "switch refused"})
        expect(chip).to_contain_text("Astra")
        expect(page.locator("[data-send]")).to_be_enabled()
        expect(text).to_have_value("hold this")
        expect(page.locator("[data-log]")).to_contain_text("switch refused")


def test_container_hint_never_changes_the_mode_and_scan_failure_can_retry(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        held = []
        page.route("**/api/agent-setup?*", lambda r: held.append(r))
        page.route("**/api/agent-accounts", lambda r: r.fulfill(json={"accounts": [
            {"agent": agent, "state": "ready"} for agent in ("gemini", "claude-code", "codex")]}))
        page.route("**/api/agent-accounts", lambda r: r.fulfill(status=503), times=1)
        with page.expect_request("**/api/agent-setup?*"):
            page.goto(workspace + "/chat?agent=gemini&switch=1")
        expect(page.locator('[data-mode][value="full"]')).to_be_disabled()
        page.locator("[data-text]").fill("a draft while the container starts")
        page.locator("[data-accounts-open]:visible").click()
        dialog = page.locator(PANEL)
        expect(dialog.locator("[role=alert]")).to_be_visible()
        expect(dialog.locator("[data-use-account]:visible")).to_have_count(0)
        dialog.locator("[data-accounts-retry]").click()
        dialog.locator("[data-use-account]:visible").click()
        assert len(held) == 1
        held[0].fulfill(json={"ready": True, "hint": ""})
        expect(page.locator('[data-mode][value="full"]')).to_be_enabled()
        expect(page.locator('[data-mode][value="host"]')).to_be_checked()
        expect(page.locator("[data-text]")).to_have_value("a draft while the container starts")


def test_compact_history_reuses_rows_and_the_header_edits_the_title(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    first, _ = _make(history, "Map", "Trail")
    with closing(browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")) as context:
        page = context.new_page()
        assert page.goto(f"{base}/chat?agent=codex&thread={first}").ok
        link = page.locator('.thread-link[aria-current="page"]')
        expect(link).to_be_visible()
        before = link.bounding_box()["height"]
        link.evaluate("el => window.original = el")
        loads = []
        page.on("request", lambda r: loads.append(r.url) if "/api/chat-threads?" in r.url else None)
        grouping = page.locator("[data-history-view]")
        grouping.select_option("compact")
        assert link.evaluate("el => el === window.original")
        assert link.bounding_box()["height"] < before
        grouping.select_option("date")
        assert link.bounding_box()["height"] == before
        grouping.select_option("compact")
        assert not loads
        page.reload()
        expect(grouping).to_have_value("compact")
        title = page.locator("[data-chat-title] button")
        title.focus()
        title.press("Enter")
        field = page.locator(".chat-topbar .rename-input")
        expect(field).to_be_focused()
        field.fill("Not saved")
        field.press("Escape")
        expect(title).to_have_text("Map")
        expect(title).to_be_focused()
        title.click()
        field.fill("Routes")
        field.press("Enter")
        expect(title).to_have_text("Routes")
        expect(link.locator(".thread-title")).to_have_text("Routes")
        page.reload()
        expect(title).to_have_text("Routes")


def test_accounts_can_open_another_provider_without_resuming_or_overwriting_a_draft(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        page.route("**/api/agent-accounts", lambda r: r.fulfill(json={"accounts": [
            {"agent": agent, "state": "ready"} for agent in ("gemini", "claude-code", "codex")]}))
        here = workspace + "/chat?agent=gemini"
        page.goto(here)
        resumes = []
        page.on("request", lambda r: resumes.append(r.url) if "resume=1" in r.url else None)
        page.evaluate("""() => {
            window.BatonDrafts.stash("chat:codex:new", "other draft");
            localStorage.setItem("baton-agents-chat-codex", JSON.stringify({id: "previous"}));
        }""")
        text = page.locator("[data-text]")
        text.fill("current draft")
        page.locator("[data-accounts-open]:visible").click()
        page.locator('[data-account="codex"] [data-account-chat]').click()
        alert = page.locator("[data-notify]", has_text="otro borrador")
        expect(alert).to_be_visible()
        expect(page).to_have_url(here)
        expect(text).to_have_value("current draft")
        alert.get_by_text("Abrir su borrador").click()
        page.wait_for_url("**/chat?agent=codex&folder=*&switch=1")
        expect(text).to_have_value("other draft")
        expect(page.locator('[data-mode][value="confirm"]')).to_be_checked()
        assert not resumes
        page.goto(here)
        expect(text).to_have_value("current draft")


def test_storage_failure_leaves_the_draft_and_provider_in_place(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        here = workspace + "/chat?agent=gemini"
        page.goto(here)
        page.evaluate("""() => {
            const set = Storage.prototype.setItem;
            Storage.prototype.setItem = function(key, value) {
                if (key.startsWith("baton-draft:")) throw new DOMException("Full", "QuotaExceededError");
                set.call(this, key, value);
            };
        }""")
        page.locator("[data-text]").fill("never lose this")
        page.locator('[data-cc-chip="agent"]').click()
        page.locator('.cc-pop-opt:has([data-agent="codex"])').click()
        expect(page.locator("[data-notify]", has_text="guardar el borrador")).to_be_visible()
        expect(page).to_have_url(here)
        expect(page.locator("[data-text]")).to_have_value("never lose this")
        expect(page.locator("[data-agent-switch]")).to_have_value("gemini")


def test_stale_catalog_and_ime_enter_cannot_choose_a_model(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        held = []
        page.route("**/api/agent-models?agent=codex*", lambda r: held.append(r))
        here = workspace + "/chat?agent=gemini"
        page.goto(here)
        chip = page.locator(CHIP)
        chip.click()
        with page.expect_request("**/api/agent-models?agent=codex*"):
            page.locator('[data-provider="codex"]').click()
        page.locator('[data-provider="gemini"]').click()
        with page.expect_response("**/api/agent-models?agent=codex*"):
            held[0].fulfill(json={"groups": [{"label": "Late", "models": ["late"]}], "labels": {"late": "Late"}})
        search = page.locator(".cc-pop-search:visible")
        search.fill("Carbon")
        search.dispatch_event("keydown", {"key": "Enter", "isComposing": True})
        expect(page.locator(".cc-pop-opt:visible")).to_have_text(["Gemini Carbon"])
        expect(page.locator(".cc-preview")).to_be_hidden()
        page.keyboard.press("Escape")
        expect(page).to_have_url(here)
        expect(chip).not_to_contain_text("Carbon")


def test_a_selected_saved_full_chat_waits_for_the_display_check(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    saved = history.create_thread(agent="codex", folder_key="scratch", mode="full", title="Saved choice",
                                  model="gpt-6.2-astra")["id"]
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        held = []
        page.route("**/api/agent-setup?*", lambda r: held.append(r))
        with page.expect_request("**/api/agent-setup?*"):
            page.goto(base + "/chat?agent=codex&switch=1")
        with page.expect_response(f"**/api/chat-threads/{saved}"):
            page.locator(".thread-link", has_text="Saved choice").click()
        held[0].fulfill(json={"ready": True, "hint": ""})
        expect(page.locator("[data-chat-title]")).to_have_text("Saved choice")
        expect(page.locator('[data-mode][value="full"]')).to_be_checked()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("""() => {
            const bar = document.querySelector(".chat-topbar").getBoundingClientRect();
            const title = document.querySelector(".title-edit").getBoundingClientRect();
            const meta = document.querySelector(".chat-topbar-meta").getBoundingClientRect();
            return title.height >= 44 && title.top >= bar.top && meta.bottom <= bar.bottom;
        }""")


def test_account_entry_points_do_not_scan_on_load(chromium, served):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce", service_workers="block")) as context:
        context.add_init_script("window.EventSource = undefined")
        context.route(BASE + "/**", served)
        page = context.new_page()
        scans = []

        def check(route):
            scans.append(route.request)
            route.fulfill(json={"accounts": [{"agent": agent, "state": "ready"}
                                             for agent in ("gemini", "claude-code", "codex")]})

        page.route("**/api/agent-accounts", check)
        for before, path in enumerate(("/", "/settings#agents")):
            page.goto(BASE + path)
            open_button = page.locator("[data-accounts-open]")
            expect(open_button).to_be_visible()
            assert len(scans) == before
            open_button.click()
            expect(page.locator("[data-account-chat]:visible")).to_have_count(3)
            assert len(scans) == before + 1
            page.keyboard.press("Escape")
            expect(open_button).to_be_focused()
