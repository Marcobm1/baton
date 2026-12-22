"""HX-92: a favourite model by its number (a95), with the list of models open."""

from __future__ import annotations

from baton import keys, web
from hx92_page import huo, new_page, shots  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401

NAMES = ("Opus 5.6", "Sonnet 5.6", "Haiku 5.5", "Fable 5.2", "Opus 5.5", "Sonnet 5.5", "Fable 5.1", "Haiku 4.5", "Sonnet 5", "Opus 5")
MODELS = {"claude-" + name.lower().replace(" ", "-").replace(".", "-"): {"label": name, "efforts": ["low", "high"]} for name in NAMES}


def test_the_list_of_keys_says_it():
    assert keys.COMMANDS["fav"].fixed and keys.COMMANDS["fav"].group == "write"


@browser_only
def test_a_number_picks_a_favourite(chromium, huo, monkeypatch):  # noqa: F811
    browser, expect = chromium
    monkeypatch.setattr(web, "catalog", lambda agent: MODELS if agent == "claude-code" else {})
    app, client, headers = huo
    for model in ("claude-haiku-5-5", "claude-opus-5-5"):
        assert client.post("/api/agent-models", headers=headers, json={"agent": "claude-code", "model": model, "what": "fav", "on": True}).status_code == 200
    with chat_site(app) as base:
        page = new_page(browser, base, "/chat?agent=claude-code")
        chip, pop, search = page.locator('[data-cc-chip="model"]'), page.locator("[data-cc-popover]"), page.locator(".cc-pop-search")
        chip.click()
        expect(search).to_be_focused()
        expect(pop.locator(".cc-pop-nth")).to_have_text(["1", "2"])
        shots(page, "favourite-keys")
        page.keyboard.press("5")                                # he looks for a version: it is written
        expect(search).to_have_value("5")
        page.keyboard.press("Alt+Digit2")
        expect(pop).to_be_hidden()
        expect(chip).to_contain_text("Opus 5.5")
        expect(page.locator("[data-text]")).to_be_focused()
        chip.click()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("1")                                # away from the search, the number alone
        expect(chip).to_contain_text("Haiku 5.5")
        chip.click()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("7")                                # there is no seventh
        expect(pop).to_be_visible()
        page.keyboard.press("Alt+Digit7")                       # nor does it open the seventh conversation
        expect(pop).to_be_visible()
        assert not page.errors
