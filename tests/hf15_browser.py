"""HF-15. An explicit check reads each session independently and never submits a draft."""

import re

import pytest

from hf04_browser import origin  # noqa: F401
from hf06_browser import _capture, controls, viewport  # noqa: F401
from hf13_browser import _attach, _button, offline  # noqa: F401
from hf13_helpers import composer, expect_draft, fill_draft
from hf14_browser import _activate, _model, _open, _provider
from test_chat_layout_browser import chromium, pytestmark  # noqa: F401

_AGENTS = ("codex", "claude-code", "gemini")


def _account(page, agent):
    return page.locator(f'[data-account="{agent}"]')


def _observe(page, base):
    endpoint = base + "/api/pilot-accounts"
    requests = []
    page.on("request", lambda r: requests.append((r.method, r.url)) if r.url.startswith(endpoint) else None)

    def verify(*agents):
        expected = [("GET", f"{endpoint}?agent={agent}&target={target}")
                    for agent in agents for target in ("pc", "sandbox")]
        assert sorted(requests) == sorted(expected)

    return verify


def _pair(page, expect, agent, pc, sandbox):
    provider = _account(page, agent)
    for target, state in (("pc", pc), ("sandbox", sandbox)):
        expect(provider.locator(f'[data-target="{target}"]')).to_have_attribute("data-state", state)


def _enter(page, expect, phone):
    _activate(_button(page, "Connect accounts"), phone)
    expect(page).to_have_url(re.compile(r"#settings/accounts$"))


def _results(page, expect, phone):
    _pair(page, expect, "codex", "ready", "ready")
    _pair(page, expect, "claude-code", "ready", "signed-out")
    _pair(page, expect, "gemini", "unknown", "unavailable")
    for agent, remaining in (("codex", 72), ("claude-code", 5)):
        quota = _account(page, agent).locator("[data-quota]")
        expect(quota).to_be_visible()
        expect(quota).to_contain_text(re.compile(rf"\b{remaining}\s*%"))
    # A host quota and an unsigned container do not imply a change of mode.
    _activate(page.locator('[data-select-account="claude-code"]'), phone)
    detail = page.locator("[data-provider-detail]")
    expect(detail).to_contain_text("baton sandbox-login claude-code")
    expect(page.locator("body")).to_contain_text("Confirm", use_inner_text=True)
    expect(page.locator("body")).to_contain_text("Container", use_inner_text=True)
    expect(_button(page, "Check accounts")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth") <= page.viewport_size["width"]


@pytest.mark.parametrize("offline", [(w, h, theme) for w, h in ((390, 844), (1440, 900))
                                     for theme in ("light", "dark")], indirect=True)
def test_account_check_preserves_chat_choice_and_unsent_files(offline):  # noqa: F811
    page, expect = offline
    phone = page.viewport_size["width"] == 390
    fill_draft(composer(page), "Keep this draft")
    _attach(page)
    # Use a non-default model so that an accidental reset on Back is observable.
    dialog = _open(page, phone)
    _activate(_provider(dialog, "claude-code"), phone)
    _activate(_model(dialog, "Opus"), phone)
    _activate(_button(dialog, "Apply"), phone)
    expect(dialog).to_be_hidden()
    expect(_button(page, "Model details")).to_contain_text("Opus")

    _enter(page, expect, phone)
    _results(page, expect, phone)
    if phone:
        _button(page, "Back to chat").tap()
    else:
        page.go_back()
    expect(page).to_have_url(re.compile(r"#chat/pilot-empty$"))
    expect_draft(composer(page), "Keep this draft")
    expect(page.locator(".draft-files")).to_contain_text("local-notes.txt")
    expect(_button(page, "Model details")).to_contain_text("Opus")
    expect(page.locator("article")).to_have_count(0)


def test_individual_checks_only_read_the_selected_pair(controls):  # noqa: F811
    page, expect, base, phone = controls
    verify = _observe(page, base)
    page.goto(base + "#settings/accounts")
    expect(_button(page, "Check accounts")).to_be_enabled()
    verify()
    _activate(_button(page, "Check Gemini"), phone)
    _pair(page, expect, "gemini", "unknown", "unavailable")
    _pair(page, expect, "codex", "idle", "idle")
    _pair(page, expect, "claude-code", "idle", "idle")
    verify("gemini")
    _activate(_button(page, "Check Codex"), phone)
    _pair(page, expect, "codex", "ready", "ready")
    _pair(page, expect, "gemini", "unknown", "unavailable")
    verify("gemini", "codex")
    _activate(_button(page, "Check accounts"), phone)
    _results(page, expect, phone)
    verify("gemini", "codex", *_AGENTS)


def test_progress_failure_retry_and_no_implicit_reads(controls):  # noqa: F811
    page, expect, base, phone = controls
    verify = _observe(page, base)
    # Hold a single result and fail another once. No timing assumptions about the six reads.
    page.add_init_script("""
        const read = window.fetch.bind(window);
        let fail = true;
        window.fetch = async (...args) => {
            const response = await read(...args);
            if (response.url.endsWith('/api/pilot-accounts?agent=codex&target=sandbox')) {
                await new Promise(resolve => window.releaseContainer = resolve);
            }
            if (fail && response.url.endsWith('/api/pilot-accounts?agent=claude-code&target=pc')) {
                fail = false;
                return new Response('private diagnostic', {status:503});
            }
            return response;
        };
    """)
    page.goto(base + "#settings")
    _activate(_button(page, "Accounts"), phone)
    expect(page).to_have_url(re.compile(r"#settings/accounts$"))
    page.reload()
    expect(_button(page, "Check accounts")).to_be_enabled()
    for agent in _AGENTS:
        _pair(page, expect, agent, "idle", "idle")
    verify()

    page.goto(base + "#projects")
    expect(_button(page, "Connect accounts")).to_be_visible()
    verify()
    _enter(page, expect, phone)
    page.wait_for_function("() => typeof window.releaseContainer === 'function'")
    _pair(page, expect, "codex", "ready", "checking")
    _pair(page, expect, "claude-code", "error", "signed-out")
    _pair(page, expect, "gemini", "unknown", "unavailable")
    expect(_button(page, "Check accounts")).to_be_disabled()
    expect(_button(page, "Check Codex")).to_be_disabled()
    expect(_button(page, "Check Claude Code")).to_be_enabled()
    _activate(page.locator('[data-select-account="claude-code"]'), phone)
    expect(page.locator("body")).not_to_contain_text("private diagnostic")
    _capture(page, "account-progress")

    verify(*_AGENTS)
    _activate(_button(page, "Check Claude Code"), phone)
    _pair(page, expect, "claude-code", "ready", "signed-out")
    _pair(page, expect, "codex", "ready", "checking")
    page.evaluate("window.releaseContainer()")
    _results(page, expect, phone)
    verify(*_AGENTS, "claude-code")
    _capture(page, "accounts")


def test_cancel_and_return_ignore_a_late_result(controls):  # noqa: F811
    page, expect, base, phone = controls
    verify = _observe(page, base)
    page.add_init_script("""
        const read = window.fetch.bind(window);
        let first = true;
        window.fetch = async (...args) => {
            const response = await read(...args);
            if (!response.url.endsWith('/api/pilot-accounts?agent=codex&target=pc')) return response;
            const data = await response.json();
            if (first) {
                first = false;
                window.pendingCheck = args[1].signal;
                await new Promise(resolve => window.finishOld = resolve);
                return Response.json(data);
            }
            return Response.json({agent:'codex',target:'pc',state:'signed-out',command:'ignored diagnostic'});
        };
        Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw new Error('denied')}}});
    """)
    page.goto(base + "#settings/accounts")
    _activate(_button(page, "Check Codex"), phone)
    _pair(page, expect, "codex", "checking", "ready")
    page.wait_for_function("() => typeof window.finishOld === 'function'")
    expect(page.get_by_role("progressbar")).to_have_attribute("value", "50")
    _activate(_button(page, "Default models"), phone)
    page.wait_for_function("() => window.pendingCheck.aborted")
    _activate(_button(page, "Accounts"), phone)
    _pair(page, expect, "codex", "idle", "ready")
    verify("codex")
    _activate(_button(page, "Check Codex"), phone)
    _pair(page, expect, "codex", "signed-out", "ready")
    page.evaluate("""() => {
        window.finishOld();
        return new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
    }""")
    _pair(page, expect, "codex", "signed-out", "ready")
    expect(_account(page, "codex").locator("[data-quota]")).to_have_count(0)
    detail = page.locator("[data-provider-detail]")
    expect(detail.locator("code")).to_have_text("codex login")
    expect(detail).not_to_contain_text("ignored diagnostic")
    _activate(_button(page, "Copy command"), phone)
    expect(detail).to_contain_text("Select the text to copy it.")
    verify("codex", "codex")


@pytest.mark.parametrize("offline", [(320, 620, "light"), (390, 844, "dark")], indirect=True)
def test_account_panel_large_text_with_huo_colours(offline):  # noqa: F811
    page, expect = offline
    page.goto(page.url.split("#")[0] + "#settings")
    page.get_by_role("radio", name="Huo", exact=True).check()
    page.get_by_label("Interface").select_option("xl")
    _button(page, "Accounts").tap()
    expect(page.locator("html")).to_have_attribute("data-look", "huo")
    _button(page, "Check accounts").tap()
    _results(page, expect, True)
    for selector in (".account-page", ".account-detail", ".account-quota", ".account-actions",
                     "[data-provider-detail]", "[data-provider-detail] code"):
        assert page.locator(selector).evaluate("e => e.scrollWidth <= e.clientWidth"), selector
    _button(page, "Check Claude Code").tap()
    expect(_button(page, "Check Claude Code")).to_be_in_viewport(ratio=0.98)
    expect(page.locator(".account-quota")).to_contain_text("5% left")
    expect(page.locator(".account-quota")).to_contain_text("Resets in 35 min")

    page.goto(page.url.split("#")[0] + "#chat/pilot-empty")
    fill_draft(composer(page), "Unsaved")
    _attach(page)
    for name in ("Connect accounts", "Model details", "Add to sample chat in this tab"):
        button = _button(page, name)
        expect(button).to_be_in_viewport(ratio=0.99)
        assert button.evaluate("e => e.offsetWidth >= 44 && e.offsetHeight >= 44"), name
    assert page.locator(".tools").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    _button(page, "Draft options").tap()
    _button(page, "Clear draft").tap()
    expect_draft(composer(page), "")
    expect(page.locator(".draft-files")).to_have_count(0)
