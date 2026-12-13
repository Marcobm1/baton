"""LE-07 in a real browser: Run, the result under the block, and the reason when it cannot run.

A phone (380 px) and a PC (1280 px), Paper and Night. The sandbox is the fake of
test_learn_run.py (no Docker). Nothing scrolls sideways, every text keeps 4.5:1, the
output is text (a tag in it stays text) and Copy is always there. Runs in CI's browser
job; skipped where Chromium is missing."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_run import LearnRunner, RunResult
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, EXAMPLE, PART1
from test_learn_run import FakeSandbox
from test_learn_shell_browser import GROUND, SWEEP

BASE = "http://testserver"
OUTPUT = "[1, 2, 3, 4]\nTrue\n<b>not bold</b>\n"


def _serve(tmp_path, monkeypatch, sandbox: FakeSandbox):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    settings = Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(EXAMPLE))
    client = TestClient(web.create_app(settings))
    client.app.state.ctx.learn_runner = LearnRunner(settings.data_dir, sandbox=sandbox)
    return serve_from(client)


def _page(browser, handler, width: int, scheme: str):
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 860}, is_mobile=phone, has_touch=phone,
                                  color_scheme=scheme, reduced_motion="reduce")
    context.route(f"{BASE}/**", handler)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    assert page.goto(BASE + PART1).ok
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND[scheme]
    return context, page, errors


def _check(page, where: str) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), where
    result = page.evaluate(SWEEP)
    assert not result["failing"], (where, result["failing"])


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_run_a_block(chromium, tmp_path, monkeypatch, width, scheme):  # noqa: F811
    browser, expect = chromium
    fake = FakeSandbox(result=RunResult(0, OUTPUT, seconds=0.84))
    context, page, errors = _page(browser, _serve(tmp_path, monkeypatch, fake), width, scheme)
    try:
        block = page.locator("[data-learn-run]")
        go = block.locator("[data-learn-run-go]")
        expect(go).to_be_visible()
        expect(go).to_have_text(ES["learn_run"])
        expect(block.locator("[data-learn-copy]")).to_be_visible()
        expect(block.locator("[data-learn-run-note]")).to_be_hidden()
        assert go.bounding_box()["height"] >= 44
        go.click()
        result = block.locator(".learn-run-result")
        expect(result).to_be_visible()
        expect(result.locator(".learn-run-status")).to_have_text(ES["learn_run_exit"] % (0, "0.8"))
        output = result.locator(".learn-run-output")
        assert output.inner_text() == OUTPUT.rstrip("\n") or output.inner_text() == OUTPUT
        assert output.locator("b").count() == 0               # a tag in the output stays text
        assert len(fake.runs) == 1 and "b.append(4)" in fake.runs[0][0]
        expect(go).to_be_enabled()
        block.scroll_into_view_if_needed()
        _check(page, f"run {width} {scheme}")
        ARTIFACTS.mkdir(exist_ok=True)
        block.screenshot(path=ARTIFACTS / f"learn-run-{width}-{scheme}.png")
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_not_ready_says_why_and_builds_only_when_asked(chromium, tmp_path, monkeypatch, width, scheme):  # noqa: F811
    browser, expect = chromium
    fake = FakeSandbox("no-image")
    context, page, errors = _page(browser, _serve(tmp_path, monkeypatch, fake), width, scheme)
    try:
        block = page.locator("[data-learn-run]")
        note = block.locator("[data-learn-run-note]")
        expect(note).to_be_visible()
        expect(note).to_contain_text(ES["learn_run_state_no_image"])
        expect(block.locator("[data-learn-run-go]")).to_be_hidden()
        expect(block.locator("[data-learn-copy]")).to_be_visible()
        build = note.locator(".learn-run-build")
        expect(build).to_have_text(ES["learn_run_build"])
        assert fake.builds == []
        block.scroll_into_view_if_needed()
        _check(page, f"not ready {width} {scheme}")
        ARTIFACTS.mkdir(exist_ok=True)
        block.screenshot(path=ARTIFACTS / f"learn-run-not-ready-{width}-{scheme}.png")
        build.click()
        expect(note).to_contain_text(ES["learn_run_state_building"])
        page.wait_for_timeout(200)
        assert len(fake.builds) == 1 and fake.runs == []
        assert not errors, errors
    finally:
        context.close()
