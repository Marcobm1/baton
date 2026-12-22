"""HX-92: one question to three models at once (Compare took two)."""

from __future__ import annotations

from baton import chat_compare
from hx92_page import huo, new_page, shots  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx06_compare import PAIR, _read, _start
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401

THREE = [*PAIR, {"agent": "claude-code", "model": "claude-sonnet-4-6"}]


def test_three_answer_and_one_goes_on(huo):  # noqa: F811
    app, client, headers = huo
    one = _start(client, headers, sides=THREE).json()
    assert [s["letter"] for s in one["sides"]] == ["A", "B", "C"] and all(set(s) == {"letter", "state", "text"} for s in one["sides"])
    ready = _read(client, one)
    assert all("which queue?" in s["text"] for s in ready["sides"])
    assert client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "D"}, headers=headers).status_code == 400
    told = client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "C"}, headers=headers).json()
    asked = {(s["agent"], s["label"].split(" · ")[1]) for s in told["sides"]}
    assert len(asked) == 3 and told["chosen"] == "C"
    new = app.state.ctx.chat_history.get_thread(told["thread"])
    assert new["agent"] == told["sides"][2]["agent"] and new["messages"][1]["content"] == told["sides"][2]["text"]
    kept = client.get(f"/api/chat-compares/{one['id']}").json()
    assert [s["label"] for s in kept["sides"]] == [s["label"] for s in told["sides"]]


def test_two_at_least_three_at_most_and_none_twice(huo):  # noqa: F811
    app, client, headers = huo
    for sides in (THREE[:1], [*THREE, {"agent": "codex", "model": "gpt-6.2-astra"}], [*PAIR, PAIR[0]]):
        assert _start(client, headers, sides=sides).status_code == 400
    assert app.state.agent_chats.open_chats() == []
    assert client.get("/api/chat-compares/form").json()["most"] == 3
    # A letter that a comparison of two does not have.
    one = _start(client, headers).json()
    _read(client, one)
    assert client.post(f"/api/chat-compares/{one['id']}/choose", json={"side": "C"}, headers=headers).status_code == 400


def test_every_order_can_come_out(monkeypatch):
    sides = [chat_compare.Side("claude-code", m, "") for m in "abc"]
    seen, draws = set(), []
    monkeypatch.setattr(chat_compare.secrets, "randbelow", lambda n: draws.pop(0))
    for first in range(3):
        for second in range(2):
            draws[:] = [first, second]
            seen.add("".join(s.model for s in chat_compare.new("q", sides).sides))
    assert len(seen) == 6


@browser_only
def test_the_sheet_with_three(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        page = new_page(browser, base, "/chat?agent=claude-code")
        page.locator("[data-text]").fill("/compare")
        page.keyboard.press("Enter")
        sheet = page.locator("[data-compare].cmp")
        sheet.locator("textarea").fill("SQLite or Redis for the queue of notices?")
        expect(sheet.locator(".cmp-who")).to_have_count(2)
        expect(sheet.locator(".cmp-off:visible")).to_have_count(0)
        sheet.locator("[data-compare-add]").click()
        expect(sheet.locator(".cmp-who")).to_have_count(3)
        expect(sheet.locator("[data-compare-add]")).to_be_hidden()
        picks = sheet.locator(".cmp-who").evaluate_all("all => all.map(s => [...s.querySelectorAll('select')].map(x => x.value).join(' '))")
        assert len(set(picks)) == 3                               # the third is not one of the two
        shots(page, "compare-form")
        sheet.locator(".cmp-off").nth(1).click()                  # and one can go
        expect(sheet.locator(".cmp-who")).to_have_count(2)
        expect(sheet.locator(".cmp-who header span").nth(1)).to_have_text("Agent 2")
        sheet.locator("[data-compare-add]").click()
        sheet.locator("[data-compare-start]").click()
        expect(sheet.locator("[data-pick]:enabled")).to_have_count(3)
        shots(page, "compare-three")
        sheet.locator("[data-pick=C]").click()
        expect(sheet.locator("[data-side=C].is-chosen")).to_be_visible()
        expect(sheet.locator("h3 .agent-logo")).to_have_count(3)
        assert page.errors == []
        page.context.close()
