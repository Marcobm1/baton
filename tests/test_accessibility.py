"""GN-88: keyboard accessibility, focus return, non-colour states, and 44 px phone targets."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.github import Hub
from baton.task_store import Task
from test_gemini import CATALOG
from test_task_map import MAP_STATUS, _make_project
from browser_proxy import serve_from

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _make_client(tmp_path: Path, monkeypatch, *, lang: str = "en"):
    project = _make_project(MAP_STATUS)

    async def projects(self, force=False):
        return [project], []

    async def no_pulls(self, repo):
        return []

    monkeypatch.setattr(Hub, "load", projects)
    monkeypatch.setattr(Hub, "open_pulls", no_pulls)
    monkeypatch.setattr(web, "find_agy", lambda: "fake-agy")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "gemini" else {})

    data_dir = tmp_path / f"data-{lang}"
    scratch_dir = tmp_path / f"scratch-{lang}"
    repo_dir = tmp_path / f"repo-{lang}"
    data_dir.mkdir(parents=True, exist_ok=True)
    scratch_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / ".git").mkdir(parents=True, exist_ok=True)
    (repo_dir / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    app = web.create_app(Settings(
        data_dir=data_dir, lang=lang, owner_tag="(Marco)", self_update=False,
        chat_scratch=str(scratch_dir),
    ))
    ctx = app.state.ctx
    ctx.runner.set_overheated(True)
    ctx.runner.repos.all = lambda: {"me/demo": repo_dir}
    monkeypatch.setattr(ctx.runner.repos, "get", lambda repo: repo_dir)
    agents_map = {name: "" if name == "claude-code" else "not installed" for name in ctx.runner.agents_available()}
    monkeypatch.setattr(ctx.runner, "agents_available", lambda: agents_map)
    monkeypatch.setattr(ctx, "catalog_fn", lambda agent: {"opus": {"efforts": ["medium"]}})

    # Seed queued tasks for /tasks queue tests.
    ctx.store.save_many([
        Task(id="q-1", repo="me/demo", title="First queued", details="", agent="claude-code",
             where="local", created_at=1.0, status="queued"),
        Task(id="q-2", repo="me/demo", title="Second queued", details="", agent="claude-code",
             where="local", created_at=2.0, status="queued"),
        Task(id="q-3", repo="me/demo", title="Third queued", details="", agent="claude-code",
             where="local", created_at=3.0, status="queued"),
    ])

    # Seed a completed task with an image artifact for lightbox tests.
    art_dir = data_dir / "artifacts" / "t-art"
    art_dir.mkdir(parents=True, exist_ok=True)
    (art_dir / "shot.png").write_bytes(PNG_BYTES)
    ctx.store.save(Task(
        id="t-art", repo="me/demo", title="UI audit", details="", agent="claude-code",
        where="local", created_at=4.0, finished_at=5.0, status="done",
        artifacts=[{"name": "shot.png", "mime": "image/png", "size": len(PNG_BYTES), "caption": "After cleanup"}],
    ))

    # Seed a chat thread in the repo folder so overflow menu actions & workers are active.
    thread = ctx.chat_history.create_thread(
        agent="gemini", model="gemini-3.8-flash", effort="low",
        folder_key="me/demo", title="Accessibility check",
    )
    ctx.chat_history.append_message(thread["id"], "user", "Check focus handling")
    ctx.chat_history.append_message(thread["id"], "assistant", "Focus returns to the opener.")

    return TestClient(app), thread["id"]


@pytest.mark.parametrize("lang,theme_prefix,auto_name,light_name", [
    ("en", "Mode", "Auto", "Paper"),
    ("es", "Modo", "Auto", "Papel"),
])
def test_accessibility_attributes_in_rendered_html(tmp_path, monkeypatch, lang, theme_prefix, auto_name, light_name):
    client, thread_id = _make_client(tmp_path, monkeypatch, lang=lang)

    home = client.get("/").text
    assert 'aria-controls="side-nav"' in home
    assert 'aria-expanded="true"' in home
    assert f'data-label-prefix="{theme_prefix}"' in home
    assert f'data-label-auto="{auto_name}"' in home
    assert f'data-label-light="{light_name}"' in home
    assert 'aria-haspopup="menu" aria-expanded="false" aria-controls="tab-more-sheet"' in home
    assert 'id="tab-more-sheet" class="tab-more-sheet" role="menu"' in home

    chat = client.get(f"/chat?agent=gemini&thread={thread_id}").text
    assert 'id="chat-sidebar" class="chat-sidebar"' in chat
    assert 'data-sidebar-toggle aria-controls="chat-sidebar" aria-expanded="false"' in chat
    assert 'class="chat-menu-trigger" aria-haspopup="menu" aria-expanded="false" aria-controls="chat-menu-pop"' in chat
    assert 'id="cc-popover" class="cc-popover" data-cc-popover hidden role="dialog"' in chat
    assert 'aria-controls="cc-popover"' in chat

    task = client.get("/tasks/t-art").text
    assert '<script id="viewer-strings"' in task and "/static/viewer.js" in task      # HX-54: it builds its dialog


def _launch_browser(pw):
    channel = os.environ.get("PLAYWRIGHT_CHANNEL")
    if not channel and not Path(pw.chromium.executable_path).exists():
        pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
    return pw.chromium.launch(channel=channel)


def _route_client(page, client: TestClient):
    page.add_init_script("window.EventSource = undefined")
    page.route("http://testserver/**", serve_from(client))


@pytest.mark.parametrize("width,height", [(1280, 860), (360, 780)], ids=["desktop-1280", "phone-360"])
def test_keyboard_walk_menus_dialogs_and_focus_return(tmp_path, monkeypatch, width, height):
    """Keyboard-only walk of toggles, menus, popovers, dialogs, queue moves, and lightbox.

    Focus moves into a popover or menu a frame after it becomes visible, so the
    "focus is inside" checks wait for it instead of reading it at once (that read
    failed Huo's self-update on Windows on 2026-12-03)."""
    pw = pytest.importorskip("playwright.sync_api")
    client, thread_id = _make_client(tmp_path, monkeypatch, lang="en")
    mobile = width < 900

    with pw.sync_playwright() as driver:
        browser = _launch_browser(driver)
        try:
            page = browser.new_page(viewport={"width": width, "height": height})
            _route_client(page, client)
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)[:200]))

            # 1. Global toggles on / (sidebar on desktop, theme cycle on both, More menu on phone).
            page.goto("http://testserver/")
            if not mobile:
                side_btn = page.locator(".sidebar [data-sidebar-toggle]")
                pw.expect(side_btn).to_have_attribute("aria-expanded", "true")
                side_btn.focus()
                page.keyboard.press("Enter")
                pw.expect(side_btn).to_have_attribute("aria-expanded", "false")
                page.keyboard.press("Enter")
                pw.expect(side_btn).to_have_attribute("aria-expanded", "true")

                theme_btn = page.locator(".sidebar [data-theme-cycle]")
                pw.expect(theme_btn).to_have_attribute("aria-label", "Mode: Auto")
                theme_btn.focus()
                page.keyboard.press("Enter")
                pw.expect(theme_btn).to_have_attribute("aria-label", "Mode: Paper")
                page.keyboard.press("Enter")
                pw.expect(theme_btn).to_have_attribute("aria-label", "Mode: Night")
            else:
                theme_btn = page.locator(".mobile-top [data-theme-cycle]")
                pw.expect(theme_btn).to_have_attribute("aria-label", "Mode: Auto")
                theme_btn.focus()
                page.keyboard.press("Enter")
                pw.expect(theme_btn).to_have_attribute("aria-label", "Mode: Paper")

                more_summary = page.locator("[data-tab-more] > summary")
                pw.expect(more_summary).to_have_attribute("aria-expanded", "false")
                more_summary.focus()
                page.keyboard.press("Enter")
                pw.expect(more_summary).to_have_attribute("aria-expanded", "true")
                page.keyboard.press("ArrowDown")
                pw.expect(page.locator("#tab-more-sheet a").first).to_be_focused()
                page.keyboard.press("Escape")
                pw.expect(more_summary).to_have_attribute("aria-expanded", "false")
                pw.expect(more_summary).to_be_focused()

            # 2. Chat page: drawer toggle (phone), overflow menu, composer popovers, worker dialog.
            page.goto(f"http://testserver/chat?agent=gemini&thread={thread_id}")
            if mobile:
                drawer_btn = page.locator(".chat .sidebar-toggle")
                pw.expect(drawer_btn).to_have_attribute("aria-expanded", "false")
                drawer_btn.focus()
                page.keyboard.press("Enter")
                pw.expect(drawer_btn).to_have_attribute("aria-expanded", "true")
                pw.expect(page.locator("[data-sidebar-new]")).to_be_focused()
                # Global sidebar state was not corrupted by opening the chat drawer.
                assert page.evaluate("document.documentElement.dataset.sidebar") == "collapsed"
                page.keyboard.press("Escape")
                pw.expect(drawer_btn).to_have_attribute("aria-expanded", "false")
                pw.expect(drawer_btn).to_be_focused()
            else:
                # Folding desktop history never opens a mobile drawer.
                rail_btn = page.locator(".chat-sidebar [data-sidebar-toggle]")
                before = rail_btn.get_attribute("aria-expanded")
                rail_btn.focus()
                page.keyboard.press("Enter")
                assert rail_btn.get_attribute("aria-expanded") != before
                # HX-30: that button went away with the list; the focus is on the header's, which brings it back.
                pw.expect(page.locator(".chat .sidebar-toggle")).to_be_focused()
                assert not page.locator("[data-chat-shell]").evaluate("el => el.classList.contains('sidebar-open')")

            # Chat overflow menu: Enter opens, focuses first item, ArrowDown navigates, Escape returns focus.
            # Its items, in groups (HX-41): find and rename; then where the conversation goes on.
            chat_menu_trigger = page.locator("[data-chat-menu] > summary")
            pw.expect(chat_menu_trigger).to_have_attribute("aria-expanded", "false")
            chat_menu_trigger.focus()
            page.keyboard.press("Enter")
            pw.expect(chat_menu_trigger).to_have_attribute("aria-expanded", "true")
            pw.expect(page.locator("[data-chat-find]")).to_be_focused()
            page.keyboard.press("ArrowDown")
            pw.expect(page.locator("[data-thread-rename]")).to_be_focused()
            page.keyboard.press("ArrowUp")
            page.keyboard.press("ArrowUp")
            pw.expect(page.locator("[data-thread-delete]")).to_be_focused()
            page.keyboard.press("Escape")
            pw.expect(chat_menu_trigger).to_have_attribute("aria-expanded", "false")
            pw.expect(chat_menu_trigger).to_be_focused()

            # Worker <dialog>: open via keyboard from overflow menu, verify aria-labelledby and focus return on Escape.
            page.keyboard.press("Enter")
            pw.expect(page.locator("[data-chat-find]")).to_be_focused()
            page.keyboard.press("End")
            page.keyboard.press("Home")
            pw.expect(page.locator("[data-chat-find]")).to_be_focused()
            for _ in range(12):
                if page.locator("[data-new-worker]").evaluate("el => el === document.activeElement"):
                    break
                page.keyboard.press("ArrowDown")
            pw.expect(page.locator("[data-new-worker]")).to_be_focused()
            page.keyboard.press("Enter")
            worker_dlg = page.locator("dialog.worker-dialog")
            pw.expect(worker_dlg).to_be_visible()
            pw.expect(worker_dlg).to_have_attribute("aria-labelledby", "worker-dialog-title")
            page.keyboard.press("Escape")
            pw.expect(worker_dlg).to_have_count(0)
            pw.expect(chat_menu_trigger).to_be_focused()

            # Composer chip popover: Enter opens, moves focus inside, active option has aria-current, Escape returns focus.
            page.locator("[data-chat-options]").click()
            goal_chip = page.locator('[data-cc-chip="goal"]')
            pw.expect(goal_chip).to_have_attribute("aria-expanded", "false")
            goal_chip.focus()
            page.keyboard.press("Enter")
            pw.expect(goal_chip).to_have_attribute("aria-expanded", "true")
            popover = page.locator("#cc-popover")
            pw.expect(popover).to_be_visible()
            pw.expect(popover).to_have_attribute("aria-labelledby", "cc-pop-title")
            active_opt = popover.locator('.cc-pop-mode[aria-current="true"]')
            pw.expect(active_opt).to_be_focused()
            page.keyboard.press("ArrowDown")
            pw.expect(popover.locator(".cc-pop-mode").nth(1)).to_be_focused()
            page.keyboard.press("Escape")
            pw.expect(popover).to_be_hidden()
            pw.expect(goal_chip).to_have_attribute("aria-expanded", "false")
            pw.expect(goal_chip).to_be_focused()

            # 3. Task queue on /tasks: drag only (GN-143), no arrows or checkboxes.
            page.goto("http://testserver/tasks")
            assert page.locator("[data-move], .queue-check").count() == 0

            # 4. Task map: Groups popover, Display popover (desktop), Shortcuts dialog, card context menu.
            page.goto("http://testserver/p/me/demo?tab=map")
            groups_btn = page.locator("#tm-groups")
            pw.expect(groups_btn).to_have_attribute("aria-expanded", "false")
            groups_btn.focus()
            page.keyboard.press("Enter")
            pw.expect(page.locator("#tm-groups")).to_have_attribute("aria-expanded", "true")
            pw.expect(page.locator('.tm-groups-pop[role="dialog"]')).to_be_visible()
            page.wait_for_function("document.querySelector('.tm-groups-pop').contains(document.activeElement)", timeout=5000)
            page.keyboard.press("Escape")
            pw.expect(page.locator(".tm-groups-pop")).to_have_count(0)
            pw.expect(page.locator("#tm-groups")).to_have_attribute("aria-expanded", "false")
            pw.expect(page.locator("#tm-groups")).to_be_focused()

            if not mobile:
                disp_btn = page.locator("#tm-display")
                pw.expect(disp_btn).to_have_attribute("aria-expanded", "false")
                disp_btn.focus()
                page.keyboard.press("Enter")
                pw.expect(page.locator("#tm-display")).to_have_attribute("aria-expanded", "true")
                pw.expect(page.locator('.tm-display-pop[role="dialog"]')).to_be_visible()
                page.wait_for_function("document.querySelector('.tm-display-pop').contains(document.activeElement)", timeout=5000)
                page.keyboard.press("Escape")
                pw.expect(page.locator(".tm-display-pop")).to_have_count(0)
                pw.expect(page.locator("#tm-display")).to_have_attribute("aria-expanded", "false")
                pw.expect(page.locator("#tm-display")).to_be_focused()

            shortcuts_btn = page.locator("#tm-shortcuts")
            shortcuts_btn.focus()
            page.keyboard.press("Enter")
            pw.expect(page.locator("#tm-help")).to_be_visible()
            page.keyboard.press("Escape")
            pw.expect(page.locator("#tm-help")).to_be_hidden()
            pw.expect(shortcuts_btn).to_be_focused()
            # The dialog's "close" event comes a task later: it must not pull focus
            # back from where the owner already went.
            page.keyboard.press("Enter")
            pw.expect(page.locator("#tm-help")).to_be_visible()
            moved = page.evaluate("""async () => {
                document.getElementById("tm-help").close();
                document.getElementById("tm-groups").focus();
                await new Promise((r) => setTimeout(r, 100));
                return document.activeElement.id;
            }""")
            assert moved == "tm-groups"
            shortcuts_btn.focus()

            surface = "#tm-board" if mobile else "#tm-graph"
            card = page.locator(f'{surface} .tm-card[data-id="AP-02"]')
            card.focus()
            page.keyboard.press("Shift+F10")
            tm_menu = page.locator("#tm-menu")
            pw.expect(tm_menu).to_be_visible()
            page.wait_for_function("document.getElementById('tm-menu').contains(document.activeElement)", timeout=5000)
            page.keyboard.press("ArrowDown")
            page.keyboard.press("Escape")
            pw.expect(tm_menu).to_be_hidden()
            pw.expect(card).to_be_focused()

            # 5. Artifact lightbox: Enter opens <dialog>, focuses Close, Escape clears src & returns focus.
            page.goto("http://testserver/tasks/t-art")
            opener = page.locator("[data-lightbox-src]").first
            opener.focus()
            page.keyboard.press("Enter")
            lb = page.locator("#artifact-lightbox")
            pw.expect(lb).to_be_visible()
            pw.expect(lb).to_have_attribute("aria-labelledby", "artifact-lightbox-cap")
            pw.expect(page.locator("[data-lb-close]")).to_be_focused()
            page.keyboard.press("Escape")
            pw.expect(lb).to_be_hidden()
            pw.expect(opener).to_be_focused()
            assert page.locator("[data-lb-img]").get_attribute("src") is None

            assert not errors, errors
            page.close()
        finally:
            browser.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_touch_targets_are_at_least_44px_and_states_not_colour_only(tmp_path, monkeypatch, scheme):
    """360 px phone check (like test_pr_patch.py): >= 44 px targets, no sideways scroll, non-colour states."""
    pw = pytest.importorskip("playwright.sync_api")
    client, thread_id = _make_client(tmp_path, monkeypatch, lang="en")

    def box(locator):
        return locator.evaluate("el => { const r = el.getBoundingClientRect(), two = n => Math.round(n * 100) / 100; return {w: two(r.width), h: two(r.height)}; }")

    with pw.sync_playwright() as driver:
        browser = _launch_browser(driver)
        try:
            page = browser.new_page(viewport={"width": 360, "height": 780}, color_scheme=scheme)
            _route_client(page, client)
            errors: list[str] = []
            page.on("pageerror", lambda exc: errors.append(str(exc)[:200]))

            # Global phone shell: top bar + More sheet + connection states not by colour alone.
            page.goto("http://testserver/")
            assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            for sel in (".mobile-brand", ".mobile-top [data-theme-cycle]", "[data-tab-more] > summary"):
                b = box(page.locator(sel))
                assert b["h"] >= 44 and b["w"] >= 44, (sel, b)

            page.locator("[data-tab-more] > summary").click()
            more_link = box(page.locator("#tab-more-sheet a").first)
            assert more_link["h"] >= 44, more_link

            # Verify connection status uses distinct shapes (not colour alone) and status text.
            conn_styles = page.evaluate("""() => {
                const el = document.querySelector('[data-conn-status="mobile"]');
                const dot = el.querySelector('.conn-dot');
                const retry = el.querySelector('[data-conn-retry]');
                const out = {};
                for (const st of ['connected', 'reconnecting', 'error']) {
                    el.dataset.state = st;
                    retry.hidden = st === 'connected';
                    const cs = getComputedStyle(dot);
                    out[st] = {
                        radius: cs.borderRadius,
                        borderStyle: cs.borderTopStyle,
                        transform: cs.transform,
                        retryBox: st === 'connected' ? null : retry.getBoundingClientRect(),
                    };
                }
                return out;
            }""")
            assert conn_styles["connected"]["borderStyle"] != conn_styles["reconnecting"]["borderStyle"]
            assert conn_styles["connected"]["transform"] != conn_styles["error"]["transform"]
            assert conn_styles["error"]["retryBox"]["height"] >= 44
            assert conn_styles["error"]["retryBox"]["width"] >= 44

            # Chat page at 360 px: header controls, drawer, overflow menu, composer chips & popover.
            page.goto(f"http://testserver/chat?agent=gemini&thread={thread_id}")
            assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            for sel in (".chat .sidebar-toggle", "[data-panel-toggle]", ".chat-menu-trigger", "[data-attach-btn]", "[data-send]"):
                b = box(page.locator(sel))
                assert b["h"] >= 44 and b["w"] >= 44, (sel, b)
            page.locator("[data-chat-options]").click()
            assert box(page.locator('[data-cc-chip="goal"]'))["h"] >= 44

            page.locator(".chat-menu-trigger").click()
            assert box(page.locator("[data-to-task]").first)["h"] >= 44
            page.keyboard.press("Escape")

            page.locator('[data-cc-chip="goal"]').click()
            assert box(page.locator("#cc-popover .cc-pop-mode").first)["h"] >= 44
            page.keyboard.press("Escape")

            page.locator(".chat .sidebar-toggle").click()
            assert box(page.locator(".thread-act").first)["h"] >= 44
            assert box(page.locator(".thread-act").first)["w"] >= 44
            page.keyboard.press("Escape")

            # Task queue at 360 px.
            page.goto("http://testserver/tasks")
            assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            b = box(page.locator('[data-queue-id="q-2"] .queue-grip'))
            assert b["h"] >= 44 and b["w"] >= 44, b

            # Artifact lightbox close button at 360 px.
            page.goto("http://testserver/tasks/t-art")
            assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            page.locator("[data-lightbox-src]").first.click()
            # TL-04: the dialog enters at scale .98; measure the button once it has landed.
            page.locator("#artifact-lightbox").evaluate("d => Promise.all(d.getAnimations().map((a) => a.finished))")
            lb_close = box(page.locator("[data-lb-close]"))
            assert lb_close["h"] >= 44 and lb_close["w"] >= 44, lb_close
            page.keyboard.press("Escape")

            # Task map at 360 px: toolbar buttons, panel close, menu items.
            page.goto("http://testserver/p/me/demo?tab=map")
            assert not page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
            for sel in ("#tm-groups", '#tm-bar [data-view="board"]', "#tm-shortcuts"):
                b = box(page.locator(sel))
                assert b["h"] >= 44, (sel, b)
            page.locator('#tm-board .tm-card[data-id="AP-02"]').click()
            p_close = box(page.locator("#tm-p-close"))
            assert p_close["h"] >= 44 and p_close["w"] >= 44, p_close

            # Non-colour upstream highlight on desktop graph: dashed stroke distinct from solid downstream.
            page.set_viewport_size({"width": 1280, "height": 860})
            page.locator('#tm-bar [data-view="graph"]').click()
            page.locator('#tm-graph .tm-card[data-id="AP-02"]').click()
            up_dash = page.locator('#tm-edges path.tm-edge.hl.up').first.evaluate(
                "el => getComputedStyle(el).strokeDasharray")
            down_dash = page.locator('#tm-edges path.tm-edge.hl:not(.up)').first.evaluate(
                "el => getComputedStyle(el).strokeDasharray")
            assert up_dash != "none" and up_dash != down_dash, (up_dash, down_dash)

            assert not errors, errors
            page.close()
        finally:
            browser.close()
