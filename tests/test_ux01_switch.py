"""An agent switch changes controls in place, never the active editor or the permission boundary."""

from contextlib import closing

import pytest

from baton import web
from test_chat_settings_browser import CATALOG, OC_MODELS
from test_hx145_picker import CHIP, chromium, pytestmark, workspace  # noqa: F401


def choose(page, agent):
    page.locator('[data-cc-chip="agent"]').click()
    page.locator(f'.cc-pop-opt:has([data-agent="{agent}"])').click()


@pytest.mark.parametrize("width", [390, 1440])
def test_file_draft_stays_in_the_same_editor(chromium, workspace, width):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": width, "height": 900}, reduced_motion="reduce")) as context:
        page = context.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        field = page.locator("[data-text]")
        field.fill("Read the sketch")
        page.set_input_files("[data-attach-input]", [
            {"name": "notes.md", "mimeType": "text/markdown", "buffer": b"# Only in memory"},
            {"name": "photo.bin", "mimeType": "application/octet-stream", "buffer": bytes(range(256)) * 8},
        ])
        page.evaluate("""() => {
            HuoChatAccount.use("gemini");
            HuoAttach.addText("Pasted document");
            HuoAttach.addPicture(document.createElement("canvas").toDataURL());
        }""")
        page.wait_for_function("() => !HuoAttach.busy() && HuoAttach.files().length && HuoAttach.docs().length === 2")
        before = page.evaluate("""() => {
            window.editor = document.querySelector("[data-text]");
            editor.setSelectionRange(3, 5);
            return HuoAttach.snapshot();
        }""")
        calls = []
        page.on("request", lambda r: calls.append(r.url) if r.is_navigation_request() or
                r.url.endswith("/api/agents") or "/api/agent-models?" in r.url else None)
        page.locator(CHIP).click()
        page.locator('[data-provider="codex"]').click()
        page.locator(".cc-preview .cc-pop-opt").first.click()
        expect(page.locator("[data-agents]")).to_have_attribute("data-agent", "codex")
        expect(field).to_be_focused()
        assert page.evaluate("() => editor === document.activeElement && editor.selectionStart === 3 && editor.selectionEnd === 5")
        expect(field).to_have_value("Read the sketch")
        expect(page.locator('[data-mode][value="confirm"]')).to_be_checked()
        expect(page.locator("[data-oc-folder]")).to_have_value("scratch")
        assert page.evaluate("HuoAttach.snapshot()") == before
        # The agent button and picker now share the same warm catalog. No second page or POST to start.
        choose(page, "gemini")
        expect(page.locator("[data-agents]")).to_have_attribute("data-agent", "gemini")
        choose(page, "codex")
        expect(page.locator("[data-agents]")).to_have_attribute("data-agent", "codex")
        assert len(calls) == 2 and all("/api/agent-models?" in u for u in calls)
        assert page.evaluate("HuoAttach.snapshot()") == before
        assert page.evaluate("""() => !/Only in memory|Pasted document|photo.bin|data:image/.test(JSON.stringify(localStorage))""")


def test_attachment_only_conflict_and_other_device(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context()) as owner, closing(browser.new_context()) as phone:
        page = owner.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        page.evaluate("""() => {
            BatonDrafts.stash("chat:codex:new", "other draft");
            HuoAttach.restore({documents:[{name:"notes.md", text:"for this device only"}]});
        }""")
        choose(page, "codex")
        expect(page.locator("[data-notify]", has_text="ya tiene un borrador")).to_be_visible()
        expect(page.locator("[data-agent-switch]")).to_have_value("gemini")
        assert page.evaluate("HuoAttach.docs()[0].name") == "notes.md"
        assert page.evaluate('JSON.parse(localStorage.getItem("baton-draft:chat:codex:new")).v.text') == "other draft"
        other = phone.new_page()
        other.goto(workspace + "/chat?agent=codex")
        expect(other.locator("[data-text]")).to_have_value("")
        assert not other.evaluate("HuoAttach.attached()")
        page.locator(".attach-rm").click()
        choose(page, "codex")
        expect(page.locator("[data-text]")).to_have_value("other draft")


def test_abort_while_catalog_is_in_flight(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        here = workspace + "/chat?agent=gemini"
        page.goto(here)
        field = page.locator("[data-text]")
        field.fill("still editing")
        held, started = [], []
        page.route("**/api/agent-models?agent=codex*", lambda r: held.append(r))
        page.on("request", lambda r: started.append(r.url) if r.url.endswith("/api/agents") else None)
        with page.expect_request("**/api/agent-models?agent=codex*"):
            choose(page, "codex")
        expect(page.locator("[data-send]")).to_be_disabled()
        field.press("Enter")
        field.press("Escape")
        expect(page.locator("[data-send]")).to_be_enabled()
        with page.expect_response("**/api/agent-models?agent=codex*"):
            held[0].fulfill(response=held[0].fetch())
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(page).to_have_url(here)
        expect(field).to_have_value("still editing")
        assert not started
        choose(page, "codex")
        expect(page.locator("[data-agent-switch]")).to_have_value("codex")


def test_concurrent_tab_does_not_overwrite_source(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context()) as context:
        page = context.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        page.locator("[data-text]").fill("my draft")
        page.evaluate('BatonDrafts.stash("chat:gemini:new", "written in another tab")')
        choose(page, "codex")
        expect(page.locator("[data-notify]", has_text="guardar el borrador")).to_be_visible()
        expect(page.locator("[data-text]")).to_have_value("my draft")
        assert page.evaluate('JSON.parse(localStorage.getItem("baton-draft:chat:gemini:new")).v.text') == "written in another tab"


def test_outdated_setup_cannot_enable_full_or_leak_web_access(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        held, started = [], []
        page.route("**/api/agent-setup?agent=codex", lambda r: held.append(r))
        page.route("**/api/agent-setup?agent=gemini", lambda r: r.fulfill(json={"ready": False, "hint": "Sign in here"}))
        page.on("request", lambda r: started.append(r.post_data_json) if r.url.endswith("/api/agents") else None)
        page.route("**/api/agents", lambda r: r.fulfill(status=403, json={"detail": "Fake provider"}))
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-web").click()
        with page.expect_request("**/api/agent-setup?agent=codex"):
            choose(page, "codex")
        page.locator('[data-cc-chip="mode"]').click()
        expect(page.locator(".cc-pop-web")).to_have_attribute("aria-checked", "false")
        page.keyboard.press("Escape")
        with page.expect_request("**/api/agent-setup?agent=gemini"):
            choose(page, "gemini")
        expect(page.locator("[data-agents]")).to_have_attribute("data-sandbox-setup", "Sign in here")
        with page.expect_response("**/api/agent-setup?agent=codex"):
            held[0].fulfill(json={"ready": True, "hint": ""})
        page.locator("[data-text]").fill("a new message")
        assert not started
        page.locator("[data-send]").click()
        expect(page.locator("[data-log]")).to_contain_text("Fake provider")
        expect(page.locator('[data-mode][value="full"]')).to_be_disabled()
        assert len(started) == 1
        assert started[0]["agent"] == "gemini" and started[0]["mode"] == "confirm"
        assert not started[0]["open_web"] and not started[0]["resume"]
        page.unroute("**/api/agent-setup?agent=codex")
        choose(page, "codex")
        expect(page.locator("[data-agent-switch]")).to_have_value("codex")
        expect(page.locator("[data-log]")).not_to_contain_text("Fake provider")
        expect(page.locator("[data-text]")).to_have_value("a new message")


def test_partial_catalog_does_not_move_draft(chromium, workspace):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context()) as context:
        page = context.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        page.route("**/api/agent-models?agent=codex*", lambda r: r.fulfill(json={
            "profile": {"agent": "codex"}, "groups": [{"label": "Models", "models": ["one"]}],
        }))
        page.locator("[data-text]").fill("not yet sent")
        choose(page, "codex")
        expect(page.locator("[data-notify]")).to_be_visible()
        expect(page.locator("[data-agent-switch]")).to_have_value("gemini")
        expect(page.locator("[data-text]")).to_have_value("not yet sent")
        assert not page.evaluate('localStorage.getItem("baton-draft:chat:codex:new")')
        page.unroute("**/api/agent-models?agent=codex*")
        choose(page, "codex")
        expect(page.locator("[data-agent-switch]")).to_have_value("codex")


def test_each_cli_recovers_its_own_model_without_its_host_access(chromium, workspace, monkeypatch):  # noqa: F811
    original = web.catalog
    monkeypatch.setattr(web, "find_opencode", lambda: "fake-opencode")
    monkeypatch.setattr(web, "opencode_models", lambda: OC_MODELS)
    monkeypatch.setattr(web, "find_claude", lambda: "fake-claude")
    claude = {"test-sonnet": {"label": "Test Sonnet", "efforts": ["medium"]}}
    monkeypatch.setattr(web, "catalog", lambda agent: claude if agent == "claude-code" else original(agent))
    browser, expect = chromium
    with closing(browser.new_context(reduced_motion="reduce")) as context:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(workspace + "/chat?agent=codex")
        page.locator("[data-text]").fill("four providers")
        page.locator(CHIP).click()
        page.locator(".cc-pop-foot .cc-pop-tab", has_text="Alto").first.click()
        expect(page.locator(CHIP)).to_contain_text("Alto")
        initial = page.locator("[data-oc-model]").input_value()
        assert initial in CATALOG
        for agent, models in (("claude-code", claude), ("opencode", OC_MODELS), ("gemini", ["Gemini Neon"]), ("codex", [initial])):
            page.evaluate("HuoChatAccount.use(HuoChatAccount.agent)")
            expect(page.locator('[data-mode][value="host"]')).to_be_checked()
            choose(page, agent)
            expect(page.locator("[data-agents]")).to_have_attribute("data-agent", agent)
            expect(page.locator('[data-mode][value="confirm"]')).to_be_checked()
            expect(page.locator("[data-text]")).to_have_value("four providers")
            assert page.locator("[data-oc-model]").input_value() in models
        expect(page.locator(CHIP)).to_contain_text("Alto")
        assert not errors
