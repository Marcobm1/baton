"""HF-02. Real pages, synthetic history and work. Report costs without timing gates."""

from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from townhall.models import Conclusion, Participant, SessionRecord, TurnResult

from baton import chat_history, chat_work, db, github, quotas, web, worker_requests
from baton.config import Settings
from baton.routes import tasks
from test_ao08_worker_requests import BLOCK
from test_chat_layout_browser import chat_site, chromium, pytestmark  # noqa: F401
from test_chat_settings_browser import CATALOG
from test_hx145_picker import CHIP, GEMINI
from test_learn_pages import EXAMPLE, PART1
from test_task_rows import _task

NOW = datetime(2026, 12, 27, tzinfo=timezone.utc)
PROJECT = "Atlas"
TITLE = "Prepare the atlas for offline travel and review the route import changes"
DRAFT = "Keep the last map position."
WORK = "Test the route importer"
VIEWPORTS = [(390, 844), (1440, 900), (1920, 1032)]


def _seed(ctx):
    """Use Huo's stores so counts, truncation and rendering follow the actual code."""
    history = ctx.chat_history
    stamp = NOW.timestamp()
    titles = [TITLE, "Review route tests", "Compare two local formats"]
    topics = ("Route labels", "Offline maps", "Import checks", "Trail markers")
    titles += [f"{topics[n % 4]} · {n + 1:02}" for n in range(37)]
    ids = [history.create_thread(agent="codex", title=title, model="gpt-6.2-astra", effort="high",
                                 folder_key="folder:atlas", folder_label=PROJECT,
                                 mode="full" if index == 1 else "confirm")["id"]
           for index, title in enumerate(titles)]
    main, child, debate = ids[:3]
    # Seed results in their original positions. A worker refresh would otherwise append
    # every missing result to the end and obscure the long conversation.
    for n, label in enumerate(topics, 1):
        history.append_message(main, "system", f"Reviewed {label}.", meta=f"worker-result:atlas{n}")
    for n in range(40):
        history.append_message(main, "user", f"Check route {n + 1} with the previous version of the atlas.")
        history.append_message(main, "assistant",
                               f"**Route {n + 1}** keeps its markers and labels. "
                               "The offline copy includes the new stops.\n\n"
                               "The browser kept the same zoom after the next import.")
    linked = [_task(f"atlas{n}", title=title, created_at=stamp - 1200 + n, started_at=stamp - 1150,
                    finished_at=stamp - 1100, chat_thread_id=main, repo="sample/atlas", status="done",
                    pr_url=f"https://github.com/sample/atlas/pull/{n}", merged=n < 4, summary=f"Reviewed {title}.")
              for n, title in enumerate(topics, 1)]
    history.append_message(child, "user", "Check the sign-in flow for downloaded maps.")
    history.append_message(child, "system", WORK, meta="worker:route")
    history.append_message(child, "system", "All route tests passed.", meta="worker-result:route")
    history.append_message(child, "assistant", BLOCK)
    worker_requests.record(ctx.store.dir, child, worker_requests.parse(BLOCK), confined=False)
    history.append_message(child, "system", "Write the tests for the login form", meta="worker-request:tests-login")
    linked += [_task("route", title=WORK, created_at=stamp - 1200, started_at=stamp - 1100,
                     finished_at=stamp - 900, chat_thread_id=child, repo="sample/atlas", status="done",
                     summary="All route tests passed.", pr_url="https://github.com/sample/atlas/pull/5"),
               _task("legend", title="Update the legend", created_at=stamp - 700, started_at=stamp - 600,
                     chat_thread_id=child, repo="sample/atlas", status="running")]
    history.append_message(child, "system", "Update the legend", meta="worker:legend")
    history.append_message(debate, "user", "Should the atlas use a database or flat files?")
    people = [Participant("codex", "Codex", "codex", "gpt-6.2-astra"),
              Participant("gemini", "Gemini", "gemini", "Gemini Neon")]
    turns = [TurnResult(p.id, p.name, p.model, "discussion", 1, line, created_at=stamp - 350)
             for p, line in zip(people, ("Index the trail names.", "Offer a plain export for sharing."), strict=True)]
    end = Conclusion("codex", "Codex", "Summary", "Use SQLite for indexed trail lookups.")
    ctx.townhall.store.save(SessionRecord("formats", "Offline storage", "council", "completed", "", "en",
                                          people, stamp - 400, finished_at=stamp - 300, turns=turns, conclusion=end))
    assert chat_work.link(ctx.store.dir, debate, chat_work.DEBATE, "formats")
    ctx.store.save_many(linked + [
        _task(f"queued{n}", repo="sample/atlas", title=f"Validate map tiles in region {n + 1:02}",
              status="queued", created_at=stamp - 600 + n) for n in range(13)
    ])
    with db.connect(history.data_dir) as conn:
        conn.executemany("UPDATE chat_threads SET updated_at = ? WHERE id = ?",
                         [(stamp - 60 * (index + 1), tid) for index, tid in enumerate(ids)])
        conn.execute("UPDATE chat_threads SET pull = ? WHERE id = ?", ("sample/atlas#4 open", main))
    return ids[:3]


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    for module in (tasks, chat_history, worker_requests):
        clock = Mock(wraps=time)
        clock.time.return_value = NOW.timestamp()
        monkeypatch.setattr(module, "time", clock)
    monkeypatch.setattr(github.Hub, "load", no_projects)
    for name in ("find_agy", "find_claude", "find_codex", "find_opencode"):
        monkeypatch.setattr(web, name, lambda: "fixture")
    monkeypatch.setattr(web, "catalog", lambda agent: GEMINI if agent == "gemini" else CATALOG)
    monkeypatch.setattr(web, "opencode_models", lambda: ["free/atlas"])
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **kw: [])
    folder = tmp_path / "atlas"
    folder.mkdir()
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  work_folders=[(PROJECT, str(folder))], learning_dir=str(EXAMPLE)))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    # The real work-folder label includes the absolute temp path. Never capture that path.
    atlas = {**ctx.work_folders()[0], "label": PROJECT}
    monkeypatch.setattr(ctx, "work_folders", lambda: [atlas.copy()])
    ctx.runner.agents_available = lambda: {"codex": "", "gemini": "", "claude-code": "", "opencode": ""}
    ctx.runner.set_overheated(True)  # Keep the synthetic queue paused.
    ids = _seed(ctx)
    with chat_site(app) as base:
        yield base, ids


class Probe:
    """One trace per viewport. Only the history sample is incremental."""

    def __init__(self, context, label):
        self.context = context
        self.page = None
        self.label = label
        self.samples = {}

    def open(self, url):
        # TaskDuration resets with the renderer on navigation. Start each document in a clean tab.
        if self.page:
            self.page.close()
        self.page = self.context.new_page()
        self.page.clock.set_fixed_time(NOW)
        self.cdp = self.context.new_cdp_session(self.page)
        self.cdp.send("Network.enable")
        self.cdp.send("Performance.enable", {"timeDomain": "threadTicks"})
        self.cdp.on("Network.requestWillBeSent", self._request)
        self.cdp.on("Network.loadingFinished", self._response)
        self.start()
        assert self.page.goto(url).ok
        return self.page

    def _request(self, event):
        req = event["request"]
        # Keep the method and local path only. Never persist headers, query strings or bodies.
        url = urlsplit(req["url"])
        self.requests.append([req["method"], url.path if url.scheme == "http" else url.scheme])

    def _response(self, event):
        self.size += event["encodedDataLength"]

    def _cpu(self):
        state = self.cdp.send("Performance.getMetrics")
        return next(v["value"] for v in state["metrics"] if v["name"] == "TaskDuration")

    def start(self):
        self.requests = []
        self.size = 0
        self.cpu = self._cpu()

    def record(self, name):
        self.page.evaluate("document.fonts.ready")
        layout = self.page.evaluate("""() => ({
            elements: document.querySelectorAll("*").length,
            overflow: document.documentElement.scrollWidth > document.documentElement.clientWidth
        })""")
        assert not layout["overflow"], (self.label, name)
        cpu_ms = round((self._cpu() - self.cpu) * 1000, 1)
        # CDP keeps delivering events while the screenshot is taken. Freeze these together.
        trace = self.requests.copy()
        self.samples[name] = {
            "cpu_ms": cpu_ms, "elements": layout["elements"],
            "requests": len(trace), "encoded_bytes": self.size,
        }
        if dest := os.environ.get("HF02_OUTPUT"):
            detail = self.page.evaluate("""() => {
                const selectors = ["#chat-sidebar", ".thread-glance", ".chat-topbar", ".chat-log",
                    "[data-thread-card]", "[data-form]", "[data-cc-popover]", "[data-quota-chip]",
                    ".wreq-card", ".cd-card", ".task-card", ".learn-read-text"];
                const boxes = {};
                for (const selector of selectors) {
                    const box = document.querySelector(selector)?.getBoundingClientRect();
                    if (box?.width) boxes[selector] = [box.x, box.y, box.width, box.height];
                }
                const style = getComputedStyle(document.body), focus = document.activeElement;
                return {viewport: [innerWidth, innerHeight], font: [style.fontSize, style.fontFamily],
                        focus: [focus.tagName, focus.className], boxes};
            }""")
            self.samples[name].update(detail, trace=trace)
            output = Path(dest)
            output.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=output / f"{self.label}-{name}.png", animations="disabled")
            (output / f"{self.label}.json").write_text(json.dumps(self.samples, indent=2), encoding="utf-8")
        self.start()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_current_workspace(chromium, atlas, width, height, theme):  # noqa: F811
    browser, expect = chromium
    base, (main, child, debate) = atlas
    phone = width == 390
    forbidden = []

    def offline(route):
        req = route.request
        path = urlsplit(req.url).path
        if (not req.url.startswith(base + "/") or path in ("/api/agents", "/api/agent-accounts")
                or (req.method != "GET" and (req.method, path) != ("POST", "/api/workspace/marks"))):
            forbidden.append((req.method, path))
            route.abort()
        elif path == "/api/chat-quota":
            route.fulfill(json={"chip": {"warn": True, "left": 5, "used": 95, "kind": "5h", "resets_at": 1798482660}})
        elif path == "/api/agent-setup":
            route.fulfill(json={"ready": True, "hint": ""})
        else:
            route.continue_()

    with closing(browser.new_context(viewport={"width": width, "height": height}, color_scheme=theme,
                                     is_mobile=phone, has_touch=phone, timezone_id="UTC",
                                     reduced_motion="reduce", service_workers="block")) as context:
        context.add_init_script("window.EventSource = undefined")
        context.route("**/*", offline)
        probe = Probe(context, f"{width}-{theme}")
        chat = f"{base}/chat?agent=codex&thread="
        page = probe.open(chat + main)
        expect(page.locator(".chat-meta-name")).to_have_text(PROJECT)
        expect(page.locator(".thread-item")).to_have_count(40)
        expect(page.locator(".msg-assistant")).to_have_count(40)
        last = page.locator(".msg-assistant").last
        expect(last).to_contain_text("Route 40")
        expect(last).to_be_in_viewport()
        expect(page.locator("[data-form]")).to_be_in_viewport(ratio=1)
        if not phone:
            page.locator("[data-card-toggle]").press("Enter")
            expect(page.locator("[data-thread-card]")).to_be_visible()
        probe.record("frame")

        if phone:
            page.locator(".sidebar-toggle").tap()
            expect(page.locator("[data-sidebar-new]")).to_be_focused()
        else:
            glance = page.locator(".thread-glance")
            page.locator(f'[data-thread-id="{child}"] .thread-link').hover()
            expect(glance).to_contain_text(WORK)
            page.locator(f'[data-thread-id="{main}"] .thread-link').hover()
            expect(glance.locator(".tg-pull")).to_have_count(3)
            expect(glance).not_to_contain_text(WORK)
        probe.record("history")
        page.keyboard.press("Escape")
        expect(page.locator("#chat-sidebar" if phone else ".thread-glance")).to_be_hidden()

        page = probe.open(base + "/chat?agent=gemini")
        page.locator("[data-text]").fill(DRAFT)
        quota = page.locator("[data-quota-chip]")
        expect(quota).to_contain_text("5 %")
        expect(quota).to_contain_text("18:31")
        assert quota.evaluate("el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight")
        if phone:
            page.locator(CHIP).tap()
            # Touch should focus a control without forcing the software keyboard open.
            expect(page.locator("[data-cc-popover] button:focus")).to_be_visible()
        else:
            page.locator(CHIP).press("Enter")
            expect(page.locator(".cc-pop-search:visible")).to_be_focused()
        expect(page.locator('.cc-pop-opt .agent-logo[data-agent="gemini"]')).to_have_count(len(GEMINI))
        probe.record("model")
        page.keyboard.press("Escape")
        expect(page.locator(CHIP)).to_be_focused()
        expect(page.locator("[data-text]")).to_have_value(DRAFT)

        page = probe.open(chat + child)
        approval = page.locator(".wreq-card").get_by_role("button", name="Aprobar")
        expect(approval).to_be_visible()
        expect(page.locator(".worker-card.is-result")).to_contain_text("All route tests passed.")
        approval.scroll_into_view_if_needed()
        probe.record("workers")
        page = probe.open(chat + debate)
        expect(page.locator(".cd-answer")).to_contain_text("SQLite")
        expect(page.locator(".cd-card")).to_contain_text("2 turnos")
        probe.record("debate")
        page = probe.open(base + "/tasks")
        expect(page.locator(".queue-moves")).to_have_count(13)
        probe.record("queue")
        page = probe.open(base + PART1)
        expect(page.locator(".learn-read-text").first).to_be_visible()
        probe.record("learn")
        assert not forbidden
        if not os.environ.get("HF02_OUTPUT"):
            print(probe.label, probe.samples)
