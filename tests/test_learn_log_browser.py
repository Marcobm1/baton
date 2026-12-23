"""LE-26 in a real browser: his readings on a phone (380 px) and a PC (1280 px), Paper and Night.

He pastes an address, the page waits by itself and draws the explanation when it is there; the
numbers of the quotes lead to the original; what he is typing is never lost to a reload; the
list filters as he types. The agent and the download are fakes (tests/test_learn_log.py). Runs in
CI's browser job (GN-212); skipped where Chromium is missing.

A real server and not ``serve_from``: that one follows redirects by itself, so the page would keep
the address of the form and a reload would land there."""

from __future__ import annotations

import shutil
import threading

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_log import ANSWER, HOME, PAPER, RESULT, with_reader
from test_learn_pages import ES, EXAMPLE
from test_learn_reading_browser import _context, _fits, _sweep
from test_live_updates_browser import _serve_on, _stop_server


@pytest.fixture
def client(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    return TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(EXAMPLE))))


@pytest.fixture
def base(client):
    server, worker, sock = _serve_on(client.app)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    _stop_server(server, worker, sock)


def _held(client, *replies):
    """The fake reader, working in the background and held until ``go`` is set."""
    fake, go = with_reader(client, *replies, background=True), threading.Event()
    reader = client.app.state.ctx.learn_log
    run = reader._run

    def held(*args, **kwargs):
        assert go.wait(60)
        return run(*args, **kwargs)

    reader._run = held
    return fake, go


def _small(page) -> list:
    """Buttons, lists and summaries under a finger's 44 px."""
    return page.evaluate("[...document.querySelectorAll('main button, main select, main summary, main .btn')]"
                         ".filter(b => b.offsetParent && b.offsetHeight < 44).map(b => b.outerHTML.slice(0, 90))")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_from_an_address_to_its_explanation(chromium, client, base, width, scheme):  # noqa: F811
    browser, expect = chromium
    _, go = _held(client, RESULT, ANSWER)
    context = _context(browser, width, scheme)
    try:
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        assert page.goto(base + HOME).ok and _fits(page) and not _small(page)
        nav = page.locator(".learn-nav a")
        assert nav.count() == 5 and page.locator(".learn-nav a[aria-current]").inner_text().strip() == ES["learn_readings"]
        assert page.evaluate("[...document.querySelectorAll('.learn-nav a')].every(a => a.scrollWidth <= a.clientWidth + 1)")
        page.fill("#give-url", PAPER)
        page.click(".learn-log-give button:not([name])")

        # Waiting: it says what it is doing, and comes back by itself.
        expect(page.locator("[data-learn-log-stage]")).to_have_text(ES["learn_log_stage_reading"], timeout=15000)
        assert _fits(page)
        go.set()
        expect(page.locator(".learn-log-body")).to_be_visible(timeout=15000)
        expect(page.locator("h1")).to_have_text(RESULT["title"])
        assert _fits(page) and not _small(page)
        _sweep(page, "a reading")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=str(ARTIFACTS / f"learn-log-one-{width}-{scheme}.png"), full_page=True)

        # A quote that is in the text goes to the original; one that is not, to the list, which opens.
        cite = page.locator(".learn-cite a").first
        assert cite.get_attribute("href").startswith(PAPER + "#:~:text=") and cite.get_attribute("target") == "_blank"
        assert not page.locator("#quote-3").is_visible()
        page.click(".learn-cite.is-missing a")
        expect(page.locator("#quote-3")).to_be_visible()

        # A question: the answer appears at the end of the conversation.
        page.fill("#ask-question", "¿Y qué significa?")
        page.click(".learn-log-ask button:not([name])")
        expect(page.locator("#ask-last .learn-prose")).to_contain_text("It means they stayed", timeout=15000)
        expect(page.locator("#ask-last")).to_be_in_viewport()                    # the page goes down to it once its styles are here

        # Read is his to say.
        page.click('.learn-log-status button[value="read"]')
        expect(page.locator('.learn-log-status [aria-pressed="true"]')).to_have_text(ES["learn_paper_status_read"])
        page.goto(base + HOME)
        assert _fits(page) and not _small(page)
        _sweep(page, "the readings")
        page.fill('[data-learn-filter] input[type="search"]', "traps")
        expect(page.locator(".learn-log-row:visible")).to_have_count(1)
        page.screenshot(path=str(ARTIFACTS / f"learn-log-{width}-{scheme}.png"), full_page=True)
        assert not errors
    finally:
        context.close()


@pytest.fixture
def many(tmp_path, monkeypatch):
    """A log as his: more ready ones and more read ones than the page shows at first."""
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    copy = tmp_path / "course"
    shutil.copytree(EXAMPLE, copy)
    with (copy / "library" / "papers.yml").open("a", encoding="utf-8") as file:
        for n in range(10, 40):
            status = "read" if n % 2 else "reading"
            file.write(f"- {{id: p{n}, n: {n}, title: 'Paper {n} about something with a rather long title', authors: Doe, year: 2026, "
                       f"status: {status}, read_on: '2026-11-{n - 9:02}', summary: What it says in one line}}\n")
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(copy)))
    with_reader(TestClient(app))
    server, worker, sock = _serve_on(app)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    _stop_server(server, worker, sock)


@pytest.mark.parametrize("width,scripts", [(380, True), (900, True), (1280, True), (1280, False)])
def test_what_he_has_read_is_beside_and_a_long_list_waits_for_see_all(chromium, many, width, scripts):  # noqa: F811
    browser, expect = chromium
    context = browser.new_context(viewport={"width": width, "height": 860}, java_script_enabled=scripts, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.goto(many + HOME)
        box = {name: page.locator(sel).bounding_box() for name, sel in (
            ("give", ".learn-log-give"), ("lists", ".learn-log-lists"), ("read", ".learn-log-read"), ("find", ".learn-log-find"))}
        assert box["give"]["y"] + box["give"]["height"] <= box["lists"]["y"]
        if width >= 900:
            assert box["read"]["x"] >= box["give"]["x"] + box["give"]["width"] and box["read"]["y"] == box["give"]["y"]
            assert box["read"]["width"] < box["give"]["width"] / 2 and box["find"]["y"] < box["give"]["y"]
        else:
            assert box["read"]["y"] >= box["lists"]["y"] + box["lists"]["height"]
        if scripts:
            assert _fits(page) and not _small(page)
        ready, read = page.locator('[data-learn-group="reading"] .learn-log-row:visible'), page.locator(".learn-log-read .learn-log-row:visible")
        expect(ready).to_have_count(6)
        expect(read).to_have_count(12)
        page.click('[data-learn-group="reading"] .learn-log-more summary')
        expect(ready).to_have_count(15)
        expect(page.locator('[data-learn-group="reading"] .learn-log-more')).to_have_text(ES["learn_log_fewer"], use_inner_text=True)
        page.click('[data-learn-group="reading"] .learn-log-more summary')
        expect(ready).to_have_count(6)

        # What waits behind "See all" is found all the same, and so is what is folded.
        page.fill(".learn-log-find input", "paper 11")
        if not scripts:
            page.press(".learn-log-find input", "Enter")
        expect(read).to_have_count(1)
        expect(ready).to_have_count(0)
        expect(page.locator(".learn-count")).to_have_text(ES["learn_shown"] % (1, 31))
        assert not page.locator(".learn-log-more:visible").count()
        if width >= 900:
            assert page.locator(".learn-log-give").bounding_box()["y"] == box["give"]["y"]      # nothing moves
        page.locator(".learn-log-read .learn-log-row:visible a").click()
        expect(page.locator("h1")).to_contain_text("Paper 11")
        page.go_back()
        expect(read).to_have_count(1)
    finally:
        context.close()


def test_what_he_is_typing_is_not_lost_when_it_is_ready(chromium, client, base):  # noqa: F811
    browser, expect = chromium
    _, go = _held(client, RESULT)
    context = _context(browser, 380, "light")
    try:
        page = context.new_page()
        page.goto(base + HOME)
        page.fill("#give-url", PAPER)
        page.click(".learn-log-give button:not([name])")
        expect(page.locator("[data-learn-log-stage]")).to_be_visible()
        page.fill("#note textarea", "A thought I had")
        go.set()
        expect(page.locator("[data-learn-log-done] .btn")).to_be_visible(timeout=15000)
        assert page.input_value("#note textarea") == "A thought I had" and not page.locator(".learn-log-body").count()
        page.click("#note button")
        expect(page.locator(".learn-log-body")).to_be_visible()
        assert page.input_value("#note textarea") == "A thought I had"
    finally:
        context.close()


def test_it_all_works_without_scripts(chromium, client, base):  # noqa: F811
    browser, expect = chromium
    with_reader(client)
    context = browser.new_context(viewport={"width": 320, "height": 700}, java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(base + HOME)
        page.fill("#give-url", PAPER)
        page.click(".learn-log-give button:not([name])")
        expect(page.locator("h1")).to_have_text(RESULT["title"])
        page.click(".learn-log-foot details:last-of-type summary")
        page.click(".learn-log-foot details:last-of-type button")
        expect(page.locator(".learn-log-give")).to_be_visible()
        assert page.locator(".learn-log-row").count() == 1
    finally:
        context.close()
