"""Opt-in rendered contrast and screenshot checks for /chat."""
import os
import socket
import sys
from pathlib import Path
from threading import Thread

import pytest
import uvicorn

from baton import web
from baton.config import Settings
from test_gemini import CATALOG, FAKE_ACP

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

ARTIFACTS = Path(__file__).resolve().parents[1] / ".baton-artifacts"
BUTTONS = 'button, [role="button"], a.btn, input:is([type="button"], [type="submit"], [type="reset"])'

# Sample computed CSS colors, including color-mix(), in sRGB. Compare the
# foreground and background after compositing translucent fills and opacity.
BUTTON_CONTRAST = """async buttons => {
    const visible = buttons.filter(button => button.checkVisibility({
        opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true
    }));
    const inView = await new Promise(resolve => {
        if (!visible.length) {
            resolve([]);
            return;
        }
        const observer = new IntersectionObserver(entries => {
            observer.disconnect();
            resolve(entries.filter(entry => entry.intersectionRatio > 0).map(entry => entry.target));
        });
        visible.forEach(button => observer.observe(button));
    });
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext('2d', {willReadFrequently: true});

    function rgba(color) {
        ctx.clearRect(0, 0, 1, 1);
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, 1, 1);
        return Array.from(ctx.getImageData(0, 0, 1, 1).data, channel => channel / 255);
    }
    function over(upper, lower) {
        const below = lower[3] * (1 - upper[3]);
        const alpha = upper[3] + below;
        if (!alpha) return [0, 0, 0, 0];
        return [0, 1, 2].map(i => (upper[i] * upper[3] + lower[i] * below) / alpha).concat(alpha);
    }
    function luminance(rgb) {
        const [r, g, b] = rgb.map(c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }

    return inView.map(button => {
        let fg = rgba(getComputedStyle(button).color);
        let bg = [0, 0, 0, 0];
        for (let node = button; node; node = node.parentElement) {
            const style = getComputedStyle(node);
            const fill = rgba(style.backgroundColor);
            fg = over(fg, fill);
            bg = over(bg, fill);
            fg[3] *= Number(style.opacity);
            bg[3] *= Number(style.opacity);
        }
        const canvasColor = [1, 1, 1, 1];
        const front = luminance(over(fg, canvasColor));
        const back = luminance(over(bg, canvasColor));
        const label = button.getAttribute('aria-label') || button.title || button.textContent.trim() || button.value;
        const selector = [button.localName, ...button.classList].join('.');
        const ratio = (Math.max(front, back) + 0.05) / (Math.min(front, back) + 0.05);
        return {label, selector, ratio};
    });
}"""


@pytest.fixture(scope="module")
def chromium():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        except pw.Error as error:
            message = str(error)
            if "Executable doesn't exist at" in message or (
                "Chromium distribution" in message and "is not found" in message
            ):
                pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL to an installed browser")
            raise
        try:
            yield browser, pw.expect
        finally:
            browser.close()


@pytest.fixture
def chat_server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_agy", lambda: "fake-agy")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "gemini" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False,
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    # Exercise Confirm with a fake container and the local ACP test double.
    ctx.agent_chats.agent_sandbox_command = lambda agent, folder, name, inner: [sys.executable, str(FAKE_ACP), "--gemini"]
    monkeypatch.setattr(ctx.agent_chats, "gemini_command", lambda: [sys.executable, str(FAKE_ACP), "--gemini"])

    # Seed a saved turn to exercise the same Markdown and diff renderers as production.
    # Relative file names keep the screenshots independent of the host's paths.
    history = ctx.chat_history
    thread = history.create_thread(agent="gemini", model="gemini-3.8-flash", effort="low",
                                   folder_key="scratch", title="Update the preview settings")
    thread_id = thread["id"]
    history.append_message(thread_id, "user", "Can you update the preview timeout?")
    history.append_message(
        thread_id, "assistant", "The preview now waits **10 seconds**.\n\n```toml\ntimeout = 10\n```",
        tools=[{"id": "edit-settings", "kind": "edit", "title": "Edit settings.toml", "status": "completed",
                "diffs": [{"path": "settings.toml", "old": "timeout = 5\n", "new": "timeout = 10\n"}]}],
    )

    # A real loopback server keeps EventSource streaming while the fake agent
    # waits for permission. Skip the lifespan to keep unrelated workers offline.
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}/chat?agent=gemini", thread_id
        finally:
            ctx.agent_chats.close_all()
            server.should_exit = True
            worker.join(timeout=10)
            assert not worker.is_alive(), "Visual smoke test server did not shut down"


def contrast_failures(page, state):
    buttons = page.locator(BUTTONS).evaluate_all(BUTTON_CONTRAST)
    assert buttons, f"No visible buttons in the {state} view"
    return [f"{state}: {b['label']!r} ({b['selector']}): {b['ratio']:.2f}:1"
            for b in buttons if b["ratio"] < 3]


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_chat_visual_smoke(chromium, chat_server, layout, width, height, theme):
    browser, expect = chromium
    url, thread_id = chat_server
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(url).ok
        expect(page.locator("[data-suggest]").first).to_be_visible()
        failures = contrast_failures(page, "empty")

        assert page.goto(f"{url}&thread={thread_id}").ok
        expect(page.locator(".code-copy")).to_be_visible()
        expect(page.locator(".ag-diff-row.add")).to_contain_text("timeout = 10")
        failures += contrast_failures(page, "history")

        composer = page.locator("[data-text]")
        composer.fill("run echo Preview ready")
        composer.press("Control+Enter")
        approval = page.locator(".ag-perm-actions")
        expect(approval.get_by_role("button", name="Allow")).to_be_visible()
        expect(approval.get_by_role("button", name="Deny")).to_be_visible()
        approval.scroll_into_view_if_needed()
        expect(approval).to_be_in_viewport(ratio=1)
        failures += contrast_failures(page, "approval")

        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"chat-{layout}-{theme}.png", animations="disabled")

        # CH-02: a message written while the agent waits goes to the queue...
        send = page.locator("[data-send]")
        expect(send).to_have_attribute("aria-label", "Stop")
        composer.fill("Also bump the retry count")
        expect(send).to_have_attribute("aria-label", "Add to queue")
        composer.press("Control+Enter")
        queued = page.locator(".cc-queue-item")
        expect(queued).to_have_count(1)
        expect(composer).to_have_value("")
        expect(approval.get_by_role("button", name="Allow")).to_be_visible()   # it answered nothing
        failures += contrast_failures(page, "queue")
        page.screenshot(path=ARTIFACTS / f"chat-queue-{layout}-{theme}.png", animations="disabled")
        # ...survives a reload, which also rejoins the running agent...
        page.reload()
        expect(page.locator(".cc-queue-item")).to_contain_text("Also bump the retry count")
        expect(page.locator(".msg-user")).to_have_count(2)                    # no message drawn twice
        # ...and is held, not sent, when the turn is stopped.
        page.locator("[data-send]").click()
        expect(page.locator(".cc-queue.is-held")).to_be_visible()
        expect(page.locator(".msg-user")).to_have_count(2)
        page.locator(".cc-queue-now").click()
        expect(page.locator(".cc-queue")).to_be_hidden()
        expect(page.locator(".msg-user")).to_have_count(3)
        expect(page.locator("[data-log]")).to_contain_text("Also bump the retry count (previous: run echo Preview ready")

        # CH-03: the agent's plan sits above the composer, folded to one line...
        plan = page.locator("[data-plan]")
        expect(plan).to_be_hidden()
        composer.fill("plan")
        composer.press("Control+Enter")
        # The fake reports 82%, then crosses 90%, and reload resets the choice.
        page.get_by_role("button", name="Send anyway").click(timeout=4000)
        expect(plan.locator("summary")).to_contain_text("1 of 3")
        expect(plan.locator("summary")).to_contain_text("Write the fix")
        expect(page.locator("[data-log]")).not_to_contain_text("Plan:")       # no grey line in the conversation
        plan.locator("summary").click()
        expect(plan.locator(".cc-plan-item")).to_have_count(3)
        expect(plan.locator(".cc-plan-item.is-in_progress")).to_have_text("Write the fix (running)")
        page.screenshot(path=ARTIFACTS / f"chat-plan-{layout}-{theme}.png", animations="disabled")
        # ...follows the agent, and a reload brings it back.
        composer.fill("plan more")
        composer.press("Control+Enter")
        page.get_by_role("button", name="Send anyway").click(timeout=4000)
        expect(plan.locator("summary")).to_contain_text("2 of 3")
        page.reload()
        expect(page.locator("[data-plan] summary")).to_contain_text("2 of 3")
        expect(page.locator("[data-plan] summary")).to_contain_text("Run the tests")

        # CH-08: a document is read when it is chosen and shown as a chip with what it costs...
        page.set_input_files("[data-attach-input]", [
            {"name": "notes.md", "mimeType": "text/markdown", "buffer": b"# Notes\n\nShip on Friday.\n"},
            {"name": "photo.bin", "mimeType": "application/octet-stream", "buffer": bytes(range(256)) * 8},
        ])
        chips = page.locator("[data-attach-bar] .attach-doc")
        expect(chips).to_have_count(2)
        expect(chips.nth(0)).to_contain_text("notes.md")
        expect(chips.nth(0)).to_contain_text("tokens")
        # ...a file that is neither text nor PDF says why, in place...
        expect(page.locator(".attach-doc.is-error")).to_contain_text("Only text, code and PDF")
        failures += contrast_failures(page, "documents")
        page.screenshot(path=ARTIFACTS / f"chat-documents-{layout}-{theme}.png", animations="disabled")
        page.locator(".attach-doc.is-error .attach-rm").click()
        # ...and the agent receives the path of the saved text, not the text itself.
        composer = page.locator("[data-text]")
        composer.fill("Summarise the notes")
        composer.press("Control+Enter")
        page.get_by_role("button", name="Send anyway").click(timeout=4000)
        expect(page.locator("[data-log]")).to_contain_text("[Attached document:")
        expect(page.locator("[data-log]")).to_contain_text("doc_01_notes.md")
        expect(page.locator("[data-attach-bar]")).to_be_hidden()

        # CH-09: a line the agent writes as a proposed note becomes a card; only a click keeps it.
        expect(page.locator('[data-cc-chip="notes"]')).to_contain_text("Notes")
        composer.fill("propose")
        composer.press("Control+Enter")
        cards = page.locator(".note-proposal")
        expect(cards).to_have_count(2)
        expect(page.locator("[data-log]")).not_to_contain_text("NOTE-PROPOSAL")
        assert page.evaluate("fetch('/api/chat-notes').then(r => r.json()).then(j => j.global.chars)") == 0
        cards.nth(0).locator("textarea").fill("Tests run with pytest -q")          # reworded before keeping
        failures += contrast_failures(page, "notes")
        page.screenshot(path=ARTIFACTS / f"chat-notes-{layout}-{theme}.png", animations="disabled")
        cards.nth(0).get_by_role("button", name="Keep for every conversation").click()
        expect(cards.nth(0)).to_contain_text("Kept in your notes.")
        cards.nth(1).get_by_role("button", name="Discard").click()
        expect(page.locator(".note-proposal textarea")).to_have_count(0)
        kept = page.evaluate("fetch('/api/chat-notes').then(r => r.json()).then(j => j.global.text)")
        assert kept == "- Tests run with pytest -q\n"
        # Neither the kept one (reworded) nor the discarded one is offered again.
        page.reload()
        expect(page.locator("[data-log]")).to_contain_text("Hecho.")
        expect(page.locator(".note-proposal")).to_have_count(0)
        # CH-04: the agent's own context figures sit by the composer. The fake's window is
        # full by now, so "Compact and continue" stands out; nothing compacts before the click.
        meter = page.locator("[data-ctx-meter]")
        expect(meter).to_contain_text("/ 10k · 100%")
        expect(page.locator("[data-log]")).not_to_contain_text("Context compacted")
        compact = page.locator("[data-ctx-compact]")
        expect(compact).to_have_text("Compact and continue")
        expect(compact).to_have_class("ctx-compact is-offer")
        failures += contrast_failures(page, "context")
        page.screenshot(path=ARTIFACTS / f"chat-context-{layout}-{theme}.png", animations="disabled")
        compact.click()
        expect(page.locator("[data-log]")).to_contain_text("→ 600 tokens. The conversation goes on.")
        expect(page.locator("[data-log]")).not_to_contain_text("Compacting the conversation")   # one line, not two
        expect(meter).to_contain_text("Context: 600 / 10k · 6%")
        expect(compact).to_have_text("Compact")
        expect(compact).to_be_enabled()
        # The same conversation goes on, and a reload still shows where it was compacted.
        composer.fill("after compacting")
        composer.press("Control+Enter")
        expect(page.locator("[data-log]")).to_contain_text("previous: /compact")
        page.reload()
        expect(page.locator("[data-log]")).to_contain_text("→ 600 tokens. The conversation goes on.")
        expect(page.locator("[data-ctx-meter]")).to_contain_text("Context: 4.7k / 10k · 47%")
        # CH-05: a goal. The chip sets the cap for the next message only; the banner counts the
        # automatic messages; the log says why it ended.
        page.locator("[data-cc-settings]").click()
        chip = page.locator('[data-cc-chip="goal"]')
        expect(chip).to_contain_text("Goal: off")
        chip.click()
        expect(page.locator("[data-cc-popover]")).to_contain_text("Your next message becomes a goal.")
        page.get_by_role("button", name="Up to 3 more turns").click()
        expect(chip).to_contain_text("Goal · 3")
        composer.fill("run echo goal")
        composer.press("Control+Enter")
        banner = page.locator("[data-goal]")
        expect(banner).to_contain_text("automatic 0 of 3")
        expect(banner).to_contain_text("run echo goal")
        expect(chip).to_contain_text("Goal: off")
        expect(page.locator(".msg-tag").last).to_have_text("Goal")
        allow = page.locator(".ag-perm-actions").last.get_by_role("button", name="Allow")
        expect(allow).to_be_visible()
        failures += contrast_failures(page, "goal")
        page.screenshot(path=ARTIFACTS / f"chat-goal-{layout}-{theme}.png", animations="disabled")
        allow.click()
        expect(page.locator(".msg-auto")).to_have_count(3)
        expect(page.locator(".msg-auto").first).to_have_text("Continue (automatic, 1 of 3)")
        expect(page.locator("[data-log]")).to_contain_text("Goal stopped: it used its 3 automatic turns.")
        expect(banner).to_be_hidden()
        page.reload()
        expect(page.locator(".msg-auto")).to_have_count(3)
        expect(page.locator(".msg-tag")).to_have_text("Goal")
        expect(page.locator("[data-log]")).to_contain_text("Goal stopped: it used its 3 automatic turns.")
        # CH-06: a step for the owner is a card, not a code block. Copy, Done and Skip; nothing runs it.
        composer.fill("step Sign in to the GitHub CLI")
        composer.press("Control+Enter")
        page.get_by_role("button", name="Send anyway").click(timeout=4000)
        card = page.locator(".step-card").last
        expect(card).to_contain_text("Sign in to the GitHub CLI")
        expect(card.locator(".step-run")).to_have_text("gh auth login")
        expect(card).to_contain_text("never runs it")
        expect(page.locator("[data-log] pre", has_text="what: Sign in")).to_have_count(0)    # the block is not shown raw
        expect(card.get_by_role("button", name="Done")).to_be_enabled()
        failures += contrast_failures(page, "step")
        card.scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"chat-step-{layout}-{theme}.png", animations="disabled")
        card.get_by_role("button", name="Done").click()
        expect(card.locator(".step-state")).to_have_text("Done")
        expect(card.get_by_role("button", name="Done")).to_have_count(0)
        expect(page.locator(".msg-auto").last).to_contain_text("Done: Sign in to the GitHub CLI")
        expect(page.locator("[data-log]")).to_contain_text("turn ")          # the agent got it and answered
        page.reload()
        expect(page.locator(".step-card").last.locator(".step-state")).to_have_text("Done")
        expect(page.locator(".step-card").last.get_by_role("button", name="Done")).to_have_count(0)
        expect(page.locator(".msg-auto").last).to_contain_text("Done: Sign in to the GitHub CLI")
        # An answer arrives in pieces: a proposal that is still growing stays one card.
        grown = page.evaluate("""() => {
            const notes = window.BatonChat.createNotes({ T: {} });
            const host = document.createElement("div"), anchor = document.createElement("div");
            host.appendChild(anchor);
            document.body.appendChild(host);
            for (const text of ["NOTE-PROPOSAL: Use", "NOTE-PROPOSAL: Use ruff", "NOTE-PROPOSAL: Use ruff before pushing\\nDone."]) {
                notes.renderProposals(anchor, notes.split(text).proposals);
            }
            const cards = [...host.querySelectorAll(".note-proposal textarea")].map(box => box.value);
            host.remove();
            return cards;
        }""")
        assert grown == ["Use ruff before pushing"]
        # A local model's step (CH-06): drawn from the `step` event while the harness waits,
        # answered once, not drawn twice when its tool row arrives, and redrawn answered from
        # the saved row after a reload. The page's reader keeps the server's grammar.
        local = page.evaluate("""async () => {
            const BC = window.BatonChat, host = document.createElement("div"), sent = [];
            document.body.appendChild(host);
            const view = BC.createToolsView(host, { T: {} });
            const card = { what: "Sign in", why: "", where: "", run: "gh auth login" };
            view.onTool({ id: "t1", name: "step_for_you", status: "in_progress", title: "step_for_you: Sign in" });
            const before = host.querySelectorAll(".step-card, .ag-tool").length;
            view.onStep({ id: "p1", tool_id: "t1", step: card }, outcome => { sent.push(outcome); return Promise.resolve(); });
            host.querySelector(".step-answer").click();
            await new Promise(r => setTimeout(r, 50));
            view.onTool({ id: "t1", name: "step_for_you", status: "completed", step: { ...card, outcome: "done" } });
            const live = [host.querySelectorAll(".step-card").length, host.querySelector(".step-state").textContent];
            const saved = document.createElement("div");
            BC.createToolsView(saved, { T: {} }).onTool({ id: "t1", name: "step_for_you", status: "completed",
                                                           step: { ...card, outcome: "skipped" } });
            const reloaded = [saved.querySelectorAll(".step-card").length, saved.querySelectorAll(".step-answer").length,
                              saved.querySelector(".step-state").textContent];
            const parsed = BC.splitSteps("A\\n````Step-For-You\\n**What**: Open it\\n- run: `ssh x`\\n````\\nB", false);
            const open = BC.splitSteps("A\\n```step-for-you\\nwhat: Half", false);
            const ended = BC.splitSteps("A\\n```step-for-you\\nwhat: Half", true);
            host.remove();
            return { before, sent, live, reloaded, parsed: [parsed.text, parsed.steps[0].what, parsed.steps[0].run],
                     open: [open.text, open.steps.length], ended: ended.steps.map(s => s.what) };
        }""")
        assert local == {"before": 0, "sent": ["done"], "live": [1, "done"], "reloaded": [1, 0, "skipped"],
                         "parsed": ["A\nB", "Open it", "ssh x"], "open": ["A", 0], "ended": ["Half"]}

        assert not failures, f"{layout}/{theme} buttons below 3:1 contrast:\n" + "\n".join(failures)
    finally:
        context.close()


@pytest.mark.parametrize("width", [320, 1280])
def test_composer_settings(chromium, chat_server, width):
    browser, expect = chromium
    url, _ = chat_server
    page = browser.new_page(viewport={"width": width, "height": 640}, is_mobile=width == 320)
    try:
        assert page.goto(url).ok
        draft = page.locator("[data-text]")
        draft.fill("Keep this draft")
        trigger = page.locator("[data-cc-settings]")
        dialog = page.locator("#cc-settings")
        for chip in ("model", "mode"):
            expect(page.locator(f'[data-cc-chip="{chip}"]')).to_be_visible()
        expect(page.locator(".cc-context")).to_contain_text("Gemini")
        assert page.locator(".composer-bar, .composer-chips, .cc-context").evaluate_all(
            "els => els.every(el => el.scrollWidth <= el.clientWidth + 1)"
        )
        trigger.press("Enter")
        expect(dialog).to_be_visible()
        goal = dialog.locator('[data-cc-chip="goal"]')
        goal.press("Enter")
        expect(dialog.locator("#cc-popover")).to_be_visible()
        page.keyboard.press("Escape")
        expect(goal).to_be_focused()
        dialog.evaluate("el => el.requestClose()")
        expect(dialog).to_be_hidden()
        expect(trigger).to_be_focused()
        expect(draft).to_have_value("Keep this draft")
    finally:
        page.close()


def test_find_and_diff(chromium, chat_server):
    browser, expect = chromium
    url, thread = chat_server
    page = browser.new_page(viewport={"width": 320, "height": 640}, is_mobile=True)
    page.set_default_timeout(4000)
    try:
        page.goto(f"{url}&thread={thread}")
        expect(page.locator(".ag-diff-card")).to_have_count(1)
        page.locator(".ag-turn-fold").first.click()
        toggle = page.locator(".diff-toggle")
        toggle.click()
        expect(page.locator(".ag-diff-table")).to_be_hidden()
        toggle.click()
        page.evaluate("window.BatonNotify.copy = async text => { window.copied = text; return true; }")
        page.locator(".diff-copy").click()
        assert page.evaluate("window.copied") == "timeout = 10\n"
        page.locator(".msg-body").last.evaluate("""el => {
            el.append(" Diseño " + "Long message ".repeat(600) + " DISEÑO");
        }""")
        scroll = page.locator("[data-chat-scroll]")
        scroll.evaluate("el => el.scrollTop = 42")
        page.locator(".chat-menu-trigger").click()
        page.locator("[data-find-chat]").click()
        field = page.locator(".thread-find input")
        field.fill("diseno")
        expect(page.locator(".thread-find output")).to_have_text("1/2")
        field.press("Enter")
        expect(page.locator(".thread-find output")).to_have_text("2/2")
        field.press("Shift+Enter")
        expect(page.locator(".thread-find output")).to_have_text("1/2")
        field.fill("nosuchmatch")
        expect(page.locator(".thread-find output")).to_have_text("0")
        field.press("Escape")
        expect(field).to_be_hidden()
        assert abs(scroll.evaluate("el => el.scrollTop") - 42) < 2
    finally:
        page.close()
