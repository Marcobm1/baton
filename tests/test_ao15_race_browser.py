"""AO-15 in a real browser: what a race costs, said while he picks; and choosing takes two presses."""

from __future__ import annotations

import pytest

from baton import race
from baton.github import Hub
from baton.task_store import Task, TaskStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_gn160_merge_now import pr
from test_hx10_pin_archive import server  # noqa: F401


@pytest.mark.parametrize("width", [1440, 390])
def test_choosing_takes_two_presses(chromium, server, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    base, history = server

    async def pull_state(self, repo, number):
        return pr(number=number)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    store = TaskStore(history.data_dir)
    ref = race.create(store.dir)
    race.save(store.dir, race.Race(ref, 1.0, {}, {"label": "Claude Code"}, {"winner": "r2", "scores": {
        f"r{n}": {"fulfillment": 5 + n, "correctness": 5, "rework": 5, "comment": "Bien " + "y largo " * 20} for n in (1, 2, 3)}}, 1))
    store.save_many([Task(f"r{n}", "u/lector", "Buscar en los textos", "", agent, "local", float(n), status="done", started_at=1.0, finished_at=60.0, base="main",
                          branch=f"baton/r{n}", race_id=ref, pr_url=f"https://github.com/u/lector/pull/{n}", diff_stat={"files": 1, "insertions": 2, "deletions": 0, "paths": []})
                     for n, agent in enumerate(("codex", "gemini", "opencode"), 1)])
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        sent: list[str] = []
        page.route("**/races/*/choose", lambda route: (sent.append(route.request.post_data or ""), route.fulfill(status=204))[1])
        page.goto(f"{base}/tasks/r1")
        card = page.locator("#race")
        expect(card.locator(".race-row")).to_have_count(3)
        expect(card.locator("[data-step-go]")).to_have_count(2)         # OpenCode's is merged on GitHub
        go = card.locator(".race-row.is-best [data-step-go]")
        go.click()
        expect(go).to_contain_text("#2")
        page.wait_for_timeout(500)
        assert sent == []
        go.click()
        page.wait_for_timeout(300)
        assert len(sent) == 1 and "task=r2" in sent[0]
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
    finally:
        context.close()


def test_the_form_says_what_it_costs_and_who_is_left_to_judge(chromium, server, monkeypatch):  # noqa: F811
    from baton.runner import Runner
    browser, expect = chromium
    base, _history = server
    monkeypatch.setattr(Runner, "agents_available", lambda self: {a: "" for a in ("claude-code", "codex", "gemini")} | {"opencode": "missing"})
    context = browser.new_context(viewport={"width": 1280, "height": 860})
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"{base}/tasks/new")
        page.locator('input[name="where"][value="local:codex"]').check()
        page.locator("#race-box summary").click()
        first, second = page.locator("#race-box select").nth(0), page.locator("#race-box select").nth(1)
        cost = page.locator("#race-cost")
        expect(cost).to_be_hidden()
        first.select_option("gemini:")
        expect(cost).to_contain_text("2")
        alone = cost.text_content()
        second.select_option("claude-code:")
        expect(cost).to_contain_text("3")
        assert page.locator("#race-box").get_attribute("data-nobody") in cost.text_content() and page.locator("#race-box").get_attribute("data-nobody") not in alone
        page.locator('input[name="plan_first"]').check()                # a plan first is not a race
        expect(page.locator("#race-box")).to_be_hidden()
        assert first.is_disabled() and second.is_disabled() and faults == []
    finally:
        context.close()
