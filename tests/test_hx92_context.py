"""HX-92: the figures behind the context meter (d20): from the cache, new, and the answer."""

from __future__ import annotations

from baton import own_settings
from baton.chat_context import ContextState, claude_parts, codex_parts
from baton.i18n import strings
from hx92_page import huo, new_page, shots  # noqa: F401
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _say, _start, browser_only, chromium  # noqa: F401

EN = strings("en")


def test_the_parts_add_up_to_what_is_in_use():
    claude = {"input_tokens": 40, "cache_read_input_tokens": 18_000, "cache_creation_input_tokens": 1_960, "output_tokens": 500, "service_tier": "x"}
    assert claude_parts(claude) == {"cached": 18_000, "fresh": 2_000, "answer": 500}
    # Codex counts what it read from the cache inside its input.
    codex = {"totalTokens": 15_738, "inputTokens": 15_000, "cachedInputTokens": 11_000, "outputTokens": 738, "reasoningOutputTokens": 300}
    assert codex_parts(codex) == {"cached": 11_000, "fresh": 4_000, "answer": 738} and sum(codex_parts(codex).values()) == codex["totalTokens"]
    assert codex_parts({"totalTokens": 9}) == codex_parts(None) == claude_parts(None) == {}
    assert codex_parts({"inputTokens": 5, "cachedInputTokens": 50}) == {"cached": 5, "fresh": 0, "answer": 0}


class Chat(ContextState):
    def __init__(self):
        self._context_init()
        self.said = []

    def emit(self, kind, **more):
        self.said.append(more)


def test_old_parts_do_not_stay_beside_a_new_figure():
    chat = Chat()
    chat.set_context(100, parts={"cached": 60, "fresh": 30, "answer": 10})
    chat.set_context(100, 1000)                                # the window arrives later, with the end of the turn
    assert chat.context_state()["parts"]["cached"] == 60 and chat.said[-1]["parts"]["fresh"] == 30
    chat.set_context(20)                                       # compacted: nobody says what of
    assert "parts" not in chat.context_state() and "parts" not in chat.said[-1]
    chat.set_context(500, parts={"cached": 1, "fresh": 2, "answer": 3})          # they do not add up: not shown
    assert "parts" not in chat.context_state()


@browser_only
def test_the_meter_says_what_it_is_made_of(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    own_settings.put(app.state.ctx.settings.data_dir, "chat_compact", "80")
    cid = _start(huo, "claude-code")
    _say(huo, cid, "hola")
    chat = app.state.agent_chats.get(cid)
    parts = chat.context_parts
    assert sum(parts.values()) == chat.context["used"] == 20_500
    with chat_site(app) as base:
        page = new_page(browser, base, f"/chat?agent=claude-code&thread={chat._thread_id}")
        meter, card = page.locator("[data-ctx-text]"), page.locator("#ctx-card")
        expect(meter).to_have_text("Context: 21k / 200k · 10%")
        meter.focus()
        page.keyboard.press("Enter")
        expect(card).to_be_visible()
        expect(card.locator("dd")).to_have_text([f"{n:,}" for n in (parts["cached"], parts["fresh"], parts["answer"], 179_500)])
        expect(card).to_contain_text(EN["ctx_own_at"].replace("{pct}", "80"))
        for width in (1440, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.keyboard.press("Escape")
            expect(card).to_be_hidden()
            meter.click()
            expect(card).to_be_visible()
            box = card.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= meter.bounding_box()["y"]
        page.keyboard.press("Escape")
        meter.click()
        shots(page, "context-card")
        page.keyboard.press("Escape")
        expect(card).to_be_hidden()
        assert not page.errors
