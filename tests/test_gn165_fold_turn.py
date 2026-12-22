"""GN-165: a finished turn folds its tool rows under "Worked 4m 12s · 14 steps · 3 files +42 −7".

The fold itself is drawn in the browser (the opt-in check in test_gn165_fold_browser.py);
here: the server stamps events with a time, the strings exist in both languages, and the
per-device option is in the menu.
"""

from __future__ import annotations

from pathlib import Path

from baton import i18n

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("worked", "steps", "step_one", "files", "file_one")


def test_the_fold_strings_exist_in_both_languages():
    for lang in ("en", "es"):
        table = i18n.STRINGS[lang]
        for key in KEYS:
            assert table["ag_turn_" + key]
        for key in ("label", "all", "fold", "problems"):
            assert table["ag_steps_" + key]


def test_the_steps_option_is_in_the_chat_menu_for_agents_only():
    html = (ROOT / "baton" / "templates" / "chat.html").read_text(encoding="utf-8")
    block = html.split("data-steps-mode")[0].rsplit("{% if", 1)[1]
    assert block.lstrip().startswith("is_agent")
    for value in ("all", "fold", "problems"):
        assert f'<option value="{value}">' in html


def test_the_page_folds_on_done_and_on_reopen():
    agents = (ROOT / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    assert "toolsView.finishTurn(" in agents          # live: at "done" and before the next message
    assert "foldSavedTurn()" in agents                # reopened: one fold per saved turn
    common = (ROOT / "baton" / "static" / "chat-common.js").read_text(encoding="utf-8")
    for mode in ('"all"', '"fold"', '"problems"'):
        assert mode in common
    # Question cards and approvals are never rows of the fold: only tools and subagents are.
    assert common.count("turn.add(") == 2 and "turn.add(row, ev)" in common


def test_events_carry_a_time():
    src = (ROOT / "baton" / "agent_chat.py").read_text(encoding="utf-8")
    assert '"ts": round(time.time(), 1)' in src
