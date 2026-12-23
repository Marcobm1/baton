"""TC-13 in a real browser: a debate read as a conversation, finished and while it goes on."""

from __future__ import annotations

from pathlib import Path

import pytest
from townhall import SessionRecord
from townhall.models import Conclusion, Participant, TurnResult

from baton.townhall_bridge import LiveTownHallStore
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

PEOPLE = [Participant("codex", "Codex", "codex", "gpt-6.3-astra"), Participant("claude", "Claude Code", "claude-code", "opus")]


def _turn(who: int, phase: str, number: int, text: str, error: str = "") -> TurnResult:
    p = PEOPLE[who]
    return TurnResult(p.id, p.name, p.model, phase, number, text, 12.0, error, created_at=1.0)


@pytest.mark.parametrize("width", [1280, 390])
def test_a_finished_debate_reads_as_a_conversation(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    turns = [_turn(0, "independent", 1, "**Un índice**, no <b>dos</b>.\n\n```sql\nSELECT 1;\n```"), _turn(1, "independent", 1, "- uno\n- dos\n\n" + "Largo. " * 200),
             _turn(0, "debate", 1, "De acuerdo."), _turn(1, "debate", 1, "", "timeout after 60s"), _turn(0, "debate", 2, "Cierro.")]
    LiveTownHallStore(history.data_dir / "townhall.sqlite3", lambda _sid: None).save(SessionRecord(
        id="hecho1", topic="¿Índice?", mode="council", status="completed", workspace="", language="es", participants=PEOPLE, started_at=1.0,
        finished_at=60.0, turns=turns, conclusion=Conclusion("claude", "Claude Code", "Resumen.", "Usar `FTS5`.", ["Con `LIKE` basta"], [], [])))
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.goto(f"{base}/townhall/hecho1")
        first = page.locator(".th-turn").first
        expect(first.locator("strong").nth(1)).to_have_text("Un índice")
        assert page.locator(".th-turn b").count() == 0 and "<b>dos</b>" in first.text_content()
        expect(first.locator(".code-block")).to_have_count(1)
        expect(page.locator(".th-said code")).to_have_text("FTS5")
        expect(page.locator(".th-bullets code")).to_have_text("LIKE")
        assert [p["part"] for p in page.locator(".th-part").evaluate_all("all => all.map(n => ({...n.dataset}))")] == ["independent", "debate 1", "debate 2"]
        expect(page.locator(".th-turn.is-failed")).to_contain_text("timeout after 60s")
        # Only one of them: a part where he did not speak goes too.
        page.locator('button[data-who="claude"]').click()
        expect(page.locator(".th-turn:visible")).to_have_count(2)
        expect(page.locator(".th-part:visible")).to_have_count(2)
        page.locator('button[data-who=""]').click()
        expect(page.locator(".th-turn:visible")).to_have_count(5)
        long = page.locator(".th-turn").nth(1)
        whole = long.locator(".th-turn-body").bounding_box()["height"]
        page.locator("[data-brief]").click()
        assert long.locator(".th-turn-body").bounding_box()["height"] < whole / 2
        long.locator(".th-open").click()
        assert long.locator(".th-turn-body").bounding_box()["height"] == pytest.approx(whole, abs=2)
        page.evaluate("window.BatonNotify.copy = text => { window.copied = text; return Promise.resolve(true); }")
        first.hover()
        first.locator(".th-copy").click()
        assert page.evaluate("window.copied") == turns[0].content       # as it was written, not as it is drawn
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and faults == []
    finally:
        context.close()


def test_without_scripts_it_is_all_there(chromium, server):  # noqa: F811
    browser, expect = chromium
    base, history = server
    LiveTownHallStore(history.data_dir / "townhall.sqlite3", lambda _sid: None).save(SessionRecord(
        id="hecho2", topic="x", mode="open_floor", status="completed", workspace="", language="es", participants=PEOPLE, started_at=1.0,
        finished_at=60.0, turns=[_turn(0, "open_floor", 1, "**Uno**"), _turn(1, "open_floor", 2, "Dos")]))
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(f"{base}/townhall/hecho2")
        expect(page.locator(".th-turn-body").first).to_have_text("**Uno**")
        expect(page.locator(".th-part")).to_have_count(1)               # an open floor is one part, not one per turn
        expect(page.locator(".th-tools")).to_be_hidden()
    finally:
        context.close()


def test_while_it_goes_on_it_says_who_is_thinking_and_never_moves_the_page(chromium):  # noqa: F811
    browser, expect = chromium
    static = Path(__file__).parents[1] / "baton/static"
    page = browser.new_page(viewport={"width": 900, "height": 500})
    try:
        page.set_content("""<div id="th-live-status"></div><button id="th-unread" hidden></button>
          <section id="th-transcript"><p id="th-empty-transcript">Nada</p></section>
          <details><div id="th-live-log" data-events-url="/events"></div></details>
          <script type="application/json" id="th-live-i18n">{"unread":"New answers","connected":"Waiting"}</script>
          <script type="application/json" id="th-talk-i18n">{"people":{"a":1},"thinking":"Thinking","phase_debate":"Replies %s","phase_independent":"First"}</script>""")
        page.evaluate("""() => {
          window.EventSource = class { constructor() { window.source = this; this.on = {}; }
            addEventListener(k, f) { (this.on[k] ||= []).push(f); } close() {} };
          let seq = 0;
          window.emit = (type, payload, timestamp) => source.on.message.forEach(f => f({type: "message", target: source, lastEventId: String(++seq), data: JSON.stringify({type, payload, timestamp})}));
          window.who = id => ({participant_id: id, participant_name: id.toUpperCase(), model: "m"});
        }""")
        for name in ("stream.js", "chat-common.js", "debate.js", "townhall.js"):
            page.add_script_tag(path=str(static / name))
        page.evaluate("emit('turn_started', who('a'), Date.now() / 1000 - 75); emit('turn_started', who('b'), Date.now() / 1000)")
        rows = page.locator(".th-waiting p")
        expect(rows).to_have_count(2)
        expect(rows.first).to_contain_text("Thinking · 75 s")           # from when it began, not from when he looked
        expect(page.locator("#th-live-status")).to_be_hidden()
        page.evaluate("""() => { const p = {...who('a'), phase: "independent", round_num: 1, content: "**Largo**\\n\\n" + "x ".repeat(4000), ok: true};
          emit('turn_saved', p); emit('turn_completed', p); }""")
        expect(rows).to_have_count(1)
        expect(page.locator("#th-empty-transcript")).to_have_count(0)
        expect(page.locator("#th-unread")).to_be_hidden()               # he sees it: it is not news
        page.evaluate("""() => { const p = {...who('b'), phase: "debate", round_num: 2, content: "Dos", ok: true};
          emit('turn_saved', p); emit('turn_saved', p); emit('turn_completed', p); }""")
        expect(page.locator(".th-turn")).to_have_count(2)               # the same one twice is one
        expect(page.locator(".th-part").last).to_have_text("Replies 2")
        expect(page.locator("#th-unread")).to_have_text("New answers (1)")
        assert page.evaluate("scrollY") == 0
        page.locator("#th-unread").click()
        expect(page.locator(".th-turn").last).to_be_in_viewport()
        expect(page.locator("#th-unread")).to_be_hidden()
        expect(rows).to_have_count(0)
        expect(page.locator("#th-live-status")).to_have_text("Waiting")
    finally:
        page.close()
