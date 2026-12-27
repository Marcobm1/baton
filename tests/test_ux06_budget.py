"""Reproducible workspace probes. Count work, never grade a machine by its speed."""

from contextlib import closing
from datetime import datetime, timezone

import pytest

from baton import db
from test_chat_layout_browser import server  # noqa: F401
from test_hx10_pin_archive import _make
from test_hx145_picker import CHIP, chromium, pytestmark, workspace  # noqa: F401
from test_paper_night_browser import BASE, served  # noqa: F401


@pytest.mark.parametrize("width", [390, 1440])
def test_cold_and_warm_switch_budget(chromium, workspace, width):  # noqa: F811
    with closing(chromium[0].new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")) as ctx:
        page = ctx.new_page()
        page.goto(workspace + "/chat?agent=gemini")
        # From choice to applied controls. Background quota and setup hints do not block editing.
        page.evaluate("""() => {
          window.probes = [];
          const request = window.fetch;
          window.fetch = function(url, ...args) {
            if (probes.length) probes.at(-1).requests.push(new URL(url, location.href).pathname);
            return request.call(this, url, ...args);
          };
        }""")
        for agent in ("codex", "gemini", "codex"):
            page.evaluate("""agent => {
                const sample = {agent, requests: []}, start = performance.now();
                probes.push(sample);
                document.addEventListener("huo:provider", () => {
                  sample.ms = performance.now() - start;
                }, {once:true});
                HuoChatAccount.pick(agent);
            }""", agent)
            page.wait_for_function("() => probes.at(-1).ms != null")
        probes = page.evaluate("probes")
        print(f"Switches at {width}px", probes)
        assert [p["requests"].count("/api/agent-models") for p in probes] == [1, 1, 0]
        for sample in probes:
            calls = sample["requests"]
            assert "/api/chat-threads" not in calls and "/api/agents" not in calls
            assert calls.count("/api/chat-quota") == calls.count("/api/agent-setup") == 1
        assert page.evaluate("performance.getEntriesByType('navigation').length") == 1


@pytest.mark.parametrize("width", [390, 1440])
def test_history_rename_then_tab_return(chromium, server, width):  # noqa: F811
    base, history = server
    ids = _make(history, *(f"Thread {n}" for n in range(40)))
    now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
    with db.connect(history.data_dir) as conn:
        conn.execute("UPDATE chat_threads SET updated_at = ?", (now.timestamp(),))
        conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("sample/app#13 open", ids[4]))
    with closing(chromium[0].new_context(viewport={"width": width, "height": 844}, timezone_id="UTC")) as ctx:
        page = ctx.new_page()
        # Drive invalidations explicitly so a concurrent server event cannot skew the counts.
        page.add_init_script("window.EventSource = undefined")
        page.clock.set_fixed_time(now)
        page.goto(base + "/chat?agent=codex")
        assert page.locator(".thread-item").count() == len(ids)
        page.evaluate("""() => {
          window.changed = type => {
            window.counts = null;
            const rows = [...document.querySelectorAll(".thread-item")];
            let calls = 0;
            const request = window.fetch;
            window.fetch = function(url, ...args) {
              const response = request.call(this, url, ...args);
              if (String(url).startsWith("/api/chat-threads?")) {
                calls++;
                response.then(r => {
                  const read = r.json.bind(r);
                  r.json = () => read().then(data => {
                    requestAnimationFrame(() => {
                      window.fetch = request;
                      window.counts = [calls, rows.filter(el => !el.isConnected).length];
                    });
                    return data;
                  });
                });
              }
              return response;
            };
            document.dispatchEvent(new Event(type));
          };
        }""")
        assert history.rename_thread(ids[12], "Changed in another window")
        page.evaluate('changed("baton-threads-changed")')
        update = page.wait_for_function("() => window.counts").json_value()
        page.evaluate('changed("visibilitychange")')
        returned = page.wait_for_function("() => window.counts").json_value()
        print(f"History at {width}px", update, returned)
        assert update == [1, 1] and returned == [1, 0]
        assert page.locator(".thread-title", has_text="Changed in another window").count() == 1
        with db.connect(history.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("sample/app#13 merged", ids[4]))
        page.evaluate('changed("baton-threads-changed")')
        assert page.wait_for_function("() => window.counts").json_value() == [1, 1]
        assert page.locator('.thread-pull[data-how="merged"][title*="sample/app#13"]').count() == 1


@pytest.mark.parametrize("width,feature,value", [(390, "prefers-reduced-transparency", "reduce"),
                                                 (1440, "prefers-contrast", "more")])
def test_no_glass_and_keyboard(chromium, workspace, width, feature, value):  # noqa: F811
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": width, "height": 800})) as ctx:
        page = ctx.new_page()
        ctx.new_cdp_session(page).send("Emulation.setEmulatedMedia", {"features": [{"name": feature, "value": value}]})
        page.goto(workspace + "/chat?agent=gemini")
        assert page.evaluate("media => matchMedia(media).matches", f"({feature}: {value})")
        page.locator(CHIP).press("Enter")
        expect(page.locator(".cc-pop-search:visible")).to_be_focused()
        assert page.evaluate("""() => [[".chat-input","::before"],[".cc-popover",null]].every(([selector, pseudo]) =>
            getComputedStyle(document.querySelector(selector), pseudo).backdropFilter === "none")""")
        page.keyboard.press("Escape")
        expect(page.locator(CHIP)).to_be_focused()


@pytest.mark.parametrize("width", [390, 1440])
def test_busy_queue_long_labels(chromium, served, width):  # noqa: F811
    with closing(chromium[0].new_context(viewport={"width": width, "height": 844}, service_workers="block")) as ctx:
        ctx.add_init_script("window.EventSource = undefined")
        ctx.route(f"{BASE}/**", served)
        page = ctx.new_page()
        page.goto(BASE + "/tasks")
        page.evaluate("document.fonts.ready")
        assert page.evaluate("""() => {
            const queued = document.querySelector(".queue-moves").closest(".task-card");
            queued.querySelector(".task-title").textContent = "LongProjectName".repeat(12);
            for (let i = 0; i < 12; i++) queued.after(queued.cloneNode(true));
            return document.documentElement.scrollWidth <= document.documentElement.clientWidth &&
                [...document.querySelectorAll(".task-card")].every(el => el.getBoundingClientRect().right <= innerWidth + 1);
        }""")


def test_floating_details_share_pull_state_and_keep_the_timeline_clear(chromium, server):  # noqa: F811
    base, history = server
    first, other = _make(history, "Design review", "Unlinked")
    history.append_message(first, "assistant", "Review the new layout.")
    with db.connect(history.data_dir) as conn:
        conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("sample/app#13 open", first))
    browser, expect = chromium
    with closing(browser.new_context(viewport={"width": 1920, "height": 960}, reduced_motion="reduce")) as ctx:
        page = ctx.new_page()
        calls = []
        page.on("request", lambda r: calls.append(r.url) if "/api/pulls" in r.url else None)
        page.goto(f"{base}/chat?agent=codex&thread={first}")
        toggle = page.locator("[data-card-toggle]")
        toggle.press("Enter")
        card = page.locator("[data-thread-card]")
        expect(card.locator("[data-pull-state=open]")).to_contain_text("#13")
        for width in (1920, 1440, 1120):
            page.set_viewport_size({"width": width, "height": 900})
            expect(card).to_be_visible()
            assert page.evaluate("""() => {
              const box = selector => document.querySelector(selector).getBoundingClientRect();
              const details = box("[data-thread-card]"), editor = box(".chat-input"), message = box(".chat-log");
              return details.left - editor.right > 8 && details.left - message.right > 8 &&
                     Math.abs(editor.left - message.left) <= 2 && details.right <= document.documentElement.clientWidth;
            }"""), width
        with db.connect(history.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("sample/app#13 merged", first))
        page.evaluate("document.dispatchEvent(new Event('baton-threads-changed'))")
        expect(card.locator("[data-pull-state=merged]")).to_contain_text("Fusionada")
        assert not calls
        page.evaluate("() => { window.HuoPanel.open = (panel, data) => { window.fromDetails = [panel, data.pull]; }; }")
        card.locator("[data-pull-state=merged]").press("Enter")
        assert page.evaluate("window.fromDetails") == ["pulls", "sample/app/13"]
        page.locator(f'[data-thread-id="{other}"] .thread-link').click()
        expect(page.locator("[data-chat-title]")).to_have_text("Unlinked")
        expect(card.locator("[data-pull-state]")).to_have_count(0)
