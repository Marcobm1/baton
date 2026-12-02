"""GN-87: Empty states with a concrete next step on Tasks, Projects, Chat, Town Hall and Quotas."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, quotas, web
from baton.config import Settings
from baton.i18n import strings
from baton.status import parse
from baton.task_store import Task
from baton.web import create_app
from test_models import model_item, write_config
from test_visual_smoke import LOW_CONTRAST_BUTTONS


def _empty_app(tmp_path: Path, monkeypatch, *, lang: str = "en", chat_scratch: str = ""):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [])
    monkeypatch.setattr(web, "find_opencode", lambda: None)
    monkeypatch.setattr(web, "find_agy", lambda: None)
    monkeypatch.setattr(web, "find_claude", lambda: None)
    monkeypatch.setattr(web, "find_codex", lambda: None)
    app = create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False, chat_scratch=chat_scratch))
    # Prevent reading host token logs so tests never depend on this computer.
    monkeypatch.setattr(app.state.ctx, "token_usage", lambda: {"days": 7, "apps": []})
    monkeypatch.setattr(app.state.ctx, "refresh_go", lambda: "")
    monkeypatch.setattr(app.state.ctx, "gemini_error", lambda: "")
    return app


@pytest.mark.parametrize("lang", ["en", "es"])
def test_tasks_empty_and_filtered_empty_states(tmp_path, monkeypatch, lang):
    app = _empty_app(tmp_path, monkeypatch, lang=lang)
    client = TestClient(app)
    t = strings(lang)

    empty_html = client.get("/tasks").text
    assert 'data-empty-state="tasks"' in empty_html
    assert t["empty_tasks_title"] in empty_html
    assert t["empty_tasks_body"] in empty_html
    assert 'href="/tasks/new"' in empty_html
    assert 'href="/"' in empty_html

    # Filtered history with zero matches offers a clear-filter action instead of "No tasks yet."
    app.state.ctx.store.save(Task(
        id="t-done", repo="u/demo", title="Ship feature", details="", agent="codex", where="local",
        created_at=1.0, finished_at=2.0, status="done",
    ))
    filtered_html = client.get("/tasks?status=failed").text
    assert 'data-empty-state="tasks"' not in filtered_html
    assert 'data-empty-state="tasks-filtered"' in filtered_html
    assert t["empty_tasks_filtered"] in filtered_html
    assert 'href="/tasks#history"' in filtered_html
    assert t["empty_clear_filter"] in filtered_html


@pytest.mark.parametrize("lang", ["en", "es"])
def test_projects_empty_and_filtered_empty_states(tmp_path, monkeypatch, lang):
    app = _empty_app(tmp_path, monkeypatch, lang=lang)
    client = TestClient(app)
    t = strings(lang)

    empty_html = client.get("/").text
    assert 'data-empty-state="projects"' in empty_html
    assert t["empty_projects_title"] in empty_html
    assert t["empty_projects_body"] in empty_html
    assert "baton new" in empty_html
    assert 'href="/?refresh=1"' in empty_html
    assert 'href="/chat"' in empty_html

    # When projects exist but a status filter matches none, show a clear-filter next step.
    active_p = github.Project(
        "u/app", "u/app", "STATUS.md", "main", False, "https://github.com/u/app", None,
        parse("---\nname: App\nstatus: active\npriority: high\nupdated: 2026-12-02\n---\n"),
    )

    async def one_project(self, force=False):
        return [active_p], []

    monkeypatch.setattr(github.Hub, "load", one_project)
    filtered_html = client.get("/?status=paused").text
    assert 'data-empty-state="projects"' not in filtered_html
    assert 'data-empty-state="projects-filtered"' in filtered_html
    assert t["empty_projects_filtered"] in filtered_html
    assert t["empty_projects_show_all"] in filtered_html


@pytest.mark.parametrize("lang", ["en", "es"])
def test_quotas_empty_readings_and_tokens_states(tmp_path, monkeypatch, lang):
    app = _empty_app(tmp_path, monkeypatch, lang=lang)
    client = TestClient(app)
    t = strings(lang)

    html = client.get("/quotas").text
    assert 'data-empty-state="quotas"' in html
    assert t["empty_quotas_title"] in html
    assert t["empty_quotas_body"] in html
    assert "baton ping all" in html
    assert 'href="/quotas"' in html
    assert 'href="/chat"' in html

    assert 'data-empty-state="tokens"' in html
    assert t["empty_tokens_title"] in html
    assert t["empty_tokens_body"] in html
    assert 'href="/tasks/new"' in html


@pytest.mark.parametrize("lang", ["en", "es"])
def test_townhall_empty_sessions_and_schedules_states(tmp_path, monkeypatch, lang):
    app = _empty_app(tmp_path, monkeypatch, lang=lang)
    client = TestClient(app)
    t = strings(lang)

    html = client.get("/townhall").text
    assert 'data-empty-state="townhall"' in html
    assert t["empty_th_title"] in html
    assert t["empty_th_body"] in html
    assert 'href="#th-topic"' in html
    assert "data-th-try-demo" in html

    assert 'data-empty-state="townhall-schedules"' in html
    assert t["empty_th_sched_title"] in html
    assert t["empty_th_sched_body"] in html
    assert 'data-open-details="th-sched-new"' in html
    assert 'id="th-sched-new"' in html


@pytest.mark.parametrize("lang", ["en", "es"])
def test_chat_setup_and_ready_empty_states(tmp_path, monkeypatch, lang):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    app = _empty_app(tmp_path, monkeypatch, lang=lang, chat_scratch=str(scratch))
    client = TestClient(app)
    t = strings(lang)

    # 1. Local mode with no models.json and no CLI agents -> next step points to /models.
    local_no_cli = client.get("/chat").text
    assert 'data-empty-state="chat-setup"' in local_no_cli
    assert t["empty_chat_setup_title"] in local_no_cli
    assert 'href="/models"' in local_no_cli
    assert t["chat_history_empty_hint"] in local_no_cli

    # 2. Local mode with no models.json, but Claude Code CLI + scratch folder ready -> direct switch CTA.
    monkeypatch.setattr(web, "find_claude", lambda: "claude")
    local_with_cli = client.get("/chat").text
    assert 'data-empty-state="chat-setup"' in local_with_cli
    assert 'href="/chat?agent=claude-code"' in local_with_cli
    assert t["empty_chat_use"] % t["ag_claude"] in local_with_cli

    # 3. Unavailable CLI agent with local models available -> offers switch to local chat.
    write_config(tmp_path, [model_item(tmp_path, "qwen")])
    codex_missing = client.get("/chat?agent=codex").text
    assert 'data-empty-state="chat-setup"' in codex_missing
    assert 'href="/chat?agent=local"' in codex_missing
    assert 'href="/chat?agent=claude-code"' in codex_missing

    # 4. Installed CLI agent with empty model catalog -> offers Retry action.
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(web, "catalog", lambda agent: {})
    gemini_no_models = client.get("/chat?agent=gemini").text
    assert 'data-empty-state="chat-setup"' in gemini_no_models
    assert 'href="/chat?agent=gemini"' in gemini_no_models

    # 5. Installed CLI agent with no folders -> does not suggest another CLI agent that also needs folders.
    app_no_folders = _empty_app(tmp_path / "nofolder", monkeypatch, lang=lang, chat_scratch="")
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    monkeypatch.setattr(web, "find_claude", lambda: "claude")
    monkeypatch.setattr(web, "opencode_models", lambda: ["opencode-go/glm-5.3"])
    oc_no_folders = TestClient(app_no_folders).get("/chat?agent=opencode").text
    assert 'data-empty-state="chat-setup"' in oc_no_folders
    assert 'href="/chat?agent=claude-code"' not in oc_no_folders
    assert 'href="/"' in oc_no_folders

    # 6. Ready chat -> centered empty state with title, guidance, and clickable prompt chips.
    ready_html = client.get("/chat").text
    assert 'data-empty-state="chat"' in ready_html
    assert t["empty_chat_title"] in ready_html
    assert "data-suggest=" in ready_html


def test_empty_states_browser_interactions_and_contrast(tmp_path, monkeypatch):
    pw = pytest.importorskip("playwright.sync_api")
    app = _empty_app(tmp_path, monkeypatch, lang="es")
    client = TestClient(app)

    def serve(route):
        res = client.request(route.request.method, route.request.url, content=route.request.post_data,
                             headers=route.request.headers)
        route.fulfill(status=res.status_code, content_type=res.headers.get("content-type", "text/plain"),
                      body=res.content)

    with pw.sync_playwright() as driver:
        channel = os.environ.get("PLAYWRIGHT_CHANNEL")
        if not channel and not Path(driver.chromium.executable_path).exists():
            pytest.skip("Install Playwright Chromium or set PLAYWRIGHT_CHANNEL")
        browser = driver.chromium.launch(channel=channel)
        try:
            problems = []
            for scheme, width, height in (("light", 1280, 900), ("dark", 1280, 900), ("dark", 390, 844)):
                page = browser.new_page(viewport={"width": width, "height": height}, color_scheme=scheme)
                page.add_init_script("window.EventSource = undefined")
                page.route("http://testserver/**", serve)
                errors: list[str] = []
                page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)[:200]))
                for path in ("/", "/tasks", "/chat", "/townhall", "/quotas"):
                    errors.clear()
                    resp = page.goto("http://testserver" + path)
                    page.wait_for_timeout(150)
                    where = f"{path} [{scheme} {width}px]"
                    assert resp is not None and resp.status == 200, where
                    problems += [f"{where}: script error: {e}" for e in errors]
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth + 2"):
                        problems.append(f"{where}: page scrolls sideways")
                    problems += [f"{where}: unreadable button {b}" for b in page.evaluate(LOW_CONTRAST_BUTTONS)]
                page.close()
            assert not problems, "\n".join(problems)

            # Interactive checks: Town Hall "Try demo" and "New schedule" empty-state CTAs.
            page = browser.new_page(viewport={"width": 1280, "height": 900}, color_scheme="light")
            page.route("http://testserver/**", serve)
            page.goto("http://testserver/townhall")
            page.locator("[data-th-try-demo]").click()
            assert page.locator("[data-th-demo]").is_checked()
            assert page.locator("#th-topic").input_value().strip() != ""
            families = page.locator("[data-th-form] [data-th-slot] [data-th-family]").evaluate_all(
                "els => els.map(e => e.value)"
            )
            models = page.locator("[data-th-form] [data-th-slot] [data-th-model]").evaluate_all(
                "els => els.map(e => e.value)"
            )
            assert all(families[:2]) and all(models[:2])

            sched_details = page.locator("details.th-sched-new:has(#th-sched-new)")
            assert not sched_details.evaluate("el => el.open")
            page.locator('[data-open-details="th-sched-new"]').click()
            assert sched_details.evaluate("el => el.open")
            page.close()
        finally:
            browser.close()
