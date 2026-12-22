"""Marco's rule (2026-11-29): the web page shows no emoji.

Why a test and not only a line in AGENTS.md: an instruction is a request an
agent can forget, a failing test stops the pull request. This is the "shift
left" rule of the projects hub (Marcobm1/proyectos, AGENTS.md): a correction
goes to the most reliable place that fits, and this one can be checked by code.

Scope: what the browser shows, that is the strings in `baton/i18n.py` and the
files under `baton/templates` and `baton/static`. Telegram messages
(`notify.py`, `task_inbox.py`) are another channel, where an icon helps to scan
a phone's notification list; they are out of scope on purpose.

Allowed: typographic marks that render as text (check and cross marks, stars,
arrows, the ellipsis). Not allowed: the pictograph blocks (U+1F000 to U+1FAFF),
the emoji variation selector U+FE0F and the older symbols that browsers draw as
colour emoji. Use the drawn icons of `baton/static/icons.js` instead.
"""

from __future__ import annotations

import re
from pathlib import Path

from baton.i18n import STRINGS

ROOT = Path(__file__).resolve().parents[1] / "baton"
# Symbols outside the pictograph blocks that browsers draw as colour emoji.
OLD_EMOJI = (
    "\u231a\u231b\u23e9-\u23ec\u23f0\u23f3\u25fd\u25fe\u2614\u2615\u2648-\u2653"
    "\u267f\u2693\u26a0\u26a1\u26aa\u26ab\u26bd\u26be\u26c4\u26c5\u26ce\u26d4"
    "\u26ea\u26f2\u26f3\u26f5\u26fa\u26fd\u2705\u270a\u270b\u2728\u274c\u274e"
    "\u2753-\u2755\u2757\u2795-\u2797\u27b0\u27bf\u2b1b\u2b1c\u2b50\u2b55"
)
EMOJI = re.compile("[\U0001f000-\U0001faff\ufe0f" + OLD_EMOJI + "]")
# JavaScript and CSS can spell a character as an escape; read it as the character.
ESCAPE = re.compile(r"\\u\{([0-9a-fA-F]+)\}|\\u([0-9a-fA-F]{4})|\\U([0-9a-fA-F]{8})")
PAGE_FILES = {".html", ".js", ".css", ".svg", ".json"}


def _decoded(text: str) -> str:
    return ESCAPE.sub(lambda m: chr(int(next(g for g in m.groups() if g), 16)), text)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def test_the_pattern_catches_emoji_and_spares_text_marks():
    for text in ("Hecho \u2705", "\U0001f680", "\u26a0\ufe0f", "\u2753 Pregunta"):
        assert EMOJI.search(text), ascii(text)
    assert not EMOJI.search("\u2713 lista \u2717 \u2605 \u2606 \u2192 \u2197 \u2026 \u00b7")
    assert EMOJI.search(_decoded(r'"\u2705"')) and EMOJI.search(_decoded(r'"\u{1F680}"'))


def test_page_strings_have_no_emoji():
    bad = sorted({s for s in _strings(STRINGS) if EMOJI.search(s)})
    assert not bad, "Emoji in baton/i18n.py (use an icon from icons.js): " + ascii(bad[:5])


def test_templates_and_static_files_have_no_emoji():
    bad = []
    for folder in ("templates", "static"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.suffix not in PAGE_FILES or not path.is_file() or path.name.startswith("mermaid-"):   # Mermaid's own file (HX-42)
                continue
            text = _decoded(path.read_text(encoding="utf-8"))
            for number, line in enumerate(text.splitlines(), 1):
                if EMOJI.search(line):
                    bad.append(f"{path.relative_to(ROOT).as_posix()}:{number}")
    assert not bad, "Emoji in the page (use an icon from icons.js): " + ", ".join(bad[:10])
