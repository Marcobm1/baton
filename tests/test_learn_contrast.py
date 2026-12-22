"""LE-12: the Paper and Night tokens and the contrast of every text on its background.

docs/learn-redesign.md is the contract: the stylesheet must hold its table exactly,
in both modes. Then every text and background pair the Learn stylesheet uses must
reach 4.5:1 in Paper and in Night. The pairs come from two places:

- rules that set both a text colour and a background (``learn.css`` read here), and
- ``CONTEXT_PAIRS``: text drawn on the background of a parent (a muted line on a card).

Every text colour ``learn.css`` uses must be a text role, and every background a
ground role, so a new colour cannot slip past this list. The browser test
(test_learn_shell_browser.py) also measures every text on the rendered pages."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOKENS_CSS = (ROOT / "baton" / "static" / "paper-night.css").read_text(encoding="utf-8")
LEARN_CSS = (ROOT / "baton" / "static" / "learn.css").read_text(encoding="utf-8")
DOC = (ROOT / "docs" / "learn-redesign.md").read_text(encoding="utf-8")

TEXTS = {"text", "text-reading", "text-secondary", "text-muted", "accent", "accent-text", "review", "on-accent"}
GROUNDS = {"ground", "scrim", "bar", "surface", "surface-strong", "surface-off", "code-inline", "code-block",
           "accent-tint", "accent-tint-strong", "review-tint", "accent"}
# Fills that never carry text: bar tracks and hairlines.
DECOR = {"track", "line", "line-strong", "outline", "seen"}
CARDS = ("ground", "bar", "surface", "surface-strong", "surface-off")

# Text on the background of a parent, by where it is drawn.
CONTEXT_PAIRS = {
    # Page, bars and cards: titles, body, secondary and muted lines, links and the current section.
    *{(text, ground) for text in ("text", "text-reading", "text-secondary", "text-muted", "accent", "accent-text",
                                    "review") for ground in CARDS},
    # Code: inline code and blocks carry plain text.
    ("text", "code-inline"), ("text", "code-block"), ("text-muted", "code-block"),
    # The key idea, a chosen or right option, the current tab, the pressed mode.
    ("text", "accent-tint"), ("text-reading", "accent-tint"), ("accent-text", "accent-tint"),
    ("text-secondary", "accent-tint"),
    # The review tile, the stop, warnings, a wrong pick, the connection notice.
    ("text", "review-tint"), ("text-reading", "review-tint"), ("text-secondary", "review-tint"),
    ("text-muted", "review-tint"), ("review", "review-tint"), ("accent-text", "review-tint"),
    # Primary buttons and the current phase number.
    ("on-accent", "accent"),
}


def _block(selector_pattern: str, css: str) -> dict[str, str]:
    found = re.search(selector_pattern + r"\s*\{(.*?)\}", css, re.S)
    assert found, selector_pattern
    return {name: value.upper() for name, value in re.findall(r"--([a-z-]+):\s*(#[0-9A-Fa-f]{6});", found.group(1))}


NIGHT_AUTO = _block(r':root\.paper-night:not\(\[data-theme="light"\]\)', TOKENS_CSS)
NIGHT = _block(r':root\.paper-night\[data-theme="dark"\]', TOKENS_CSS)
PAPER = _block(r"\n:root\.paper-night", TOKENS_CSS)
MODES = {"paper": PAPER, "night": NIGHT}


def _doc_table() -> dict[str, tuple[str, str]]:
    rows = re.findall(r"^\| ([a-z-]+)(?: \([^)]*\))? \| `(#[0-9A-F]{6})` \| `(#[0-9A-F]{6})` \|$", DOC, re.M)
    return {role: (paper, night) for role, paper, night in rows}


def luminance(color: str) -> float:
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_the_stylesheet_holds_the_documented_table_in_both_modes():
    table = _doc_table()
    assert len(table) == 24
    for role, (paper, night) in table.items():
        assert PAPER.get(role) == paper, role
        assert NIGHT.get(role) == night, role
    # Auto at night and a chosen Night are the same values. Huo's own colours (the states,
    # the providers) sit in the same blocks since DS-02; tests/test_design.py checks those.
    assert NIGHT_AUTO == NIGHT
    assert set(NIGHT) == set(PAPER) and set(table) <= set(NIGHT)


def _rules(css: str) -> list[tuple[str, str]]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.findall(r"([^{}]+)\{([^{}]*)\}", css)


def _vars(body: str, prop: str) -> list[str]:
    return re.findall(rf"(?:^|;|\s){prop}:\s*var\(--([a-z-]+)\)", body)


def used_pairs() -> set[tuple[str, str]]:
    pairs = set(CONTEXT_PAIRS)
    for _, body in _rules(LEARN_CSS):
        texts = _vars(body, "color")
        grounds = _vars(body, "background") + _vars(body, "background-color")
        pairs |= {(t, g) for t in texts for g in grounds}
    return pairs


def test_learn_css_uses_only_text_roles_for_text_and_ground_roles_for_backgrounds():
    for selector, body in _rules(LEARN_CSS):
        for name in _vars(body, "color"):
            assert name in TEXTS, (selector.strip(), name)
        for name in _vars(body, "background") + _vars(body, "background-color"):
            assert name in GROUNDS | DECOR, (selector.strip(), name)
            if name in DECOR:
                assert not _vars(body, "color"), (selector.strip(), "text on a fill meant for no text")
        # Accent text never on a tint or inline code: there it is accent-text (docs/learn-redesign.md).
        if "var(--accent-tint" in body or "var(--code-inline)" in body:
            assert "accent" not in _vars(body, "color"), selector.strip()


@pytest.mark.parametrize("mode", ["paper", "night"])
def test_every_text_and_background_pair_reaches_4_5_to_1(mode):
    tokens = MODES[mode]
    failing = []
    for text, ground in sorted(used_pairs()):
        ratio = contrast(tokens[text], tokens[ground])
        if ratio < 4.5:
            failing.append(f"{text} on {ground}: {ratio:.2f}")
    assert not failing, failing
