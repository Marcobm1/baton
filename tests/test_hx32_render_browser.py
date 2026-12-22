"""HX-32 in a real browser: a growing answer keeps what did not change, and a long saved chat
draws its folded steps and its oldest answers only when they are needed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)

STATIC = Path(__file__).resolve().parents[1] / "baton" / "static"
ANSWER = """Intro with **bold** text.

- one
- two
  - nested

```python
def f():
    return "<a & b>"
```

| a | b |
|---|---|
| 1 | 2 |

> quoted

1. first

   detail
2. second

The end."""


@pytest.fixture
def page(chromium):  # noqa: F811
    browser, _expect = chromium
    page = browser.new_page()
    page.set_content("<div id='out'></div><div id='all'></div><div id='tools'></div>")
    for name in ("icons.js", "chat-common.js"):
        page.add_script_tag(path=str(STATIC / name))
    yield page
    page.close()


def test_an_answer_that_grows_letter_by_letter_ends_as_one_drawn_at_once(page):
    wrong = page.evaluate("""src => {
      const out = document.getElementById('out'), all = document.getElementById('all');
      const wrong = [];
      for (let i = 1; i <= src.length; i++) {
        BatonChat.drawMd(out, src.slice(0, i));
        all.innerHTML = BatonChat.md(src.slice(0, i));
        if (out.innerHTML !== all.innerHTML) wrong.push(i);
      }
      return wrong;
    }""", ANSWER)
    assert wrong == []


def test_what_is_finished_is_not_drawn_again(page):
    kept = page.evaluate("""src => {
      const out = document.getElementById('out');
      BatonChat.drawMd(out, src);
      const before = [...out.children];
      BatonChat.drawMd(out, src + ' And more.');
      return [...out.children].map((el, i) => el === before[i]);
    }""", ANSWER)
    assert all(kept) and len(kept) == 7      # the last one too: only what is in it changes


def test_a_long_code_block_grows_in_place(page):
    lines = [f"x{i} = '<{i}>'" for i in range(60)]
    same, text, more = page.evaluate("""lines => {
      const out = document.getElementById('out');
      const block = n => '```py\\n' + lines.slice(0, n).join('\\n');
      BatonChat.drawMd(out, block(30));
      const first = out.firstElementChild;
      for (let n = 31; n <= lines.length; n++) BatonChat.drawMd(out, block(n));
      return [out.firstElementChild === first, out.querySelector('code').textContent,
              out.querySelector('.code-more').textContent];
    }""", lines)
    assert same and text == "\n".join(lines) and more.endswith("60")


def test_a_saved_step_is_filled_when_it_is_looked_at(page):
    page.evaluate("""() => {
      const box = document.getElementById('tools'), turn = BatonChat.createTurnFold({});
      const view = BatonChat.createToolsView(box, {T: {}, turn, lazy: true});
      view.onTool({id: '1', kind: 'edit', title: 'a.py', status: 'completed', diffs: [{path: 'a.py', old: 'x', new: 'y'}]});
      view.onTool({id: '2', kind: 'execute', title: 'pytest', status: 'completed', output: '6 passed'});
      turn.finish(1000);
    }""")
    assert page.locator(".ag-tool-body").count() == 0
    page.locator(".ag-turn-fold").click()
    assert page.locator(".ag-tool-body").count() == 2
    assert page.locator(".ag-diff-row.add").is_visible()
    page.locator(".ag-tool", has_text="pytest").locator("summary").click()
    assert page.get_by_text("6 passed").is_visible()


def test_no_has_rule_watches_the_options_button():
    css = (STATIC / "chat.css").read_text(encoding="utf-8")
    assert not re.search(r":has\([^)]*data-chat-options", css), "it restyles the composer with every piece of an answer"
