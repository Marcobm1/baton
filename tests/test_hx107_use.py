"""HX-107: writing in a long chat, and an answer that arrives, touch only what changes.

Counted and not timed: how many elements the browser looks at again. One rule such as `.chat:has(.x) .y`
is enough to make it every message of the conversation, with each letter (docs/performance.md).
"""

import pytest

import test_chat_browser as visual
from test_chat_layout_browser import pytestmark, server  # noqa: F401

chromium = visual.chromium
TRACE = {"transferMode": "ReportEvents", "traceConfig": {"includedCategories": ["devtools.timeline", "disabled-by-default-devtools.timeline"]}}
ANSWER = "### What changed\n\n- **The form** keeps `it`.\n\n```python\ndef retry():\n    return 1\n```\n\nAll pass.\n"


@pytest.fixture
def chat(server, chromium):  # noqa: F811
    base, kept = server
    thread = kept.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch", folder_label="scratch", title="Long")["id"]
    for turn in range(20):
        kept.append_message(thread, "user", f"Question {turn}")
        kept.append_message(thread, "assistant", ANSWER)
    context = chromium[0].new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
    page = context.new_page()
    page.goto(f"{base}/chat?agent=codex&thread={thread}")
    page.wait_for_function("document.querySelectorAll('.msg-assistant .msg-act').length > 20")
    yield page
    context.close()


def looked_at(page, do) -> int:
    """The elements whose style was worked out again while `do` ran."""
    wire, events, done = page.context.new_cdp_session(page), [], []
    wire.on("Tracing.dataCollected", lambda e: events.extend(e["value"]))
    wire.once("Tracing.tracingComplete", lambda e: done.append(1))
    wire.send("Tracing.start", TRACE)
    do()
    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
    wire.send("Tracing.end")
    while not done:
        page.wait_for_timeout(20)
    wire.detach()
    assert events
    return sum(e.get("args", {}).get("elementCount", 0) for e in events if e["name"] == "UpdateLayoutTree")


def test_a_letter_does_not_touch_the_conversation(chat):
    chat.locator("[data-text]").first.click()
    chat.keyboard.type("Hi")                                        # the first ones wake the Send button
    chat.wait_for_timeout(400)
    each = looked_at(chat, lambda: chat.keyboard.type("look at the form and tell me", delay=20)) / 28
    assert each < 40, f"{each:.0f} elements with each letter"


def test_a_piece_of_an_answer_does_not_touch_the_others(chat):
    write = """async words => {
      const box = document.createElement('div'), next = () => new Promise(requestAnimationFrame);
      [...document.querySelectorAll('.msg-assistant .msg-body')].pop().append(box);
      for (let i = 1; i <= 20; i++) { BatonChat.drawMd(box, words.slice(0, i * 5), true); await next(); }
    }"""
    each = looked_at(chat, lambda: chat.evaluate(write, ANSWER)) / 20
    assert each < 60, f"{each:.0f} elements with each piece"


def test_what_the_rules_did_they_still_do(chat):
    """The greeting's room, the card's room and the buttons of the last answer only, now without `:has`."""
    said = chat.evaluate("""() => {
      const root = document.querySelector('[data-chat-root]'), dock = root.querySelector('.chat-dock'), empty = root.querySelector('[data-empty]');
      const answers = [...document.querySelectorAll('.msg-assistant')], seen = a => getComputedStyle(a.querySelector('.msg-act')).opacity === '1';
      return { blank: root.classList.contains('is-blank'), empty: empty.hidden, card: root.classList.contains('has-card') === !document.querySelector('[data-thread-card]').hidden,
               buttons: answers.filter(seen).length, last: seen(answers.at(-1)), skipped: answers.map(a => getComputedStyle(a).contentVisibility).filter(v => v === 'auto').length,
               all: answers.length, room: parseFloat(getComputedStyle(dock).paddingBottom) };
    }""")
    assert said["empty"] and not said["blank"] and said["card"]
    assert said["buttons"] == 1 and said["last"]
    assert said["skipped"] == said["all"] - 2
    room = chat.evaluate("""async () => {
      const root = document.querySelector('[data-chat-root]'); root.querySelector('[data-empty]').hidden = false;
      await new Promise(requestAnimationFrame);
      return parseFloat(getComputedStyle(root.querySelector('.chat-dock')).paddingBottom);
    }""")
    assert room > said["room"] + 40                                 # a fresh chat has its composer higher
