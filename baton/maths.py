"""HX-63: the formulas of a Markdown text, for the pages the server draws (Learn, a project's status).

``enable(md)`` teaches markdown-it ``$…$``, ``$$…$$``, ``\\(…\\)`` and ``\\[…\\]``. Each one becomes
``<huo-math tex="…">`` with the text it was written with inside, and ``static/maths.js`` draws it.
The rules that tell a formula from a price, a path or a shell variable are the ones of that file, and
``tests/test_hx63_visuals.py`` runs both over the same examples.
"""

from __future__ import annotations

import re
from html import escape

from markdown_it import MarkdownIt

LONG = 5000             # characters of one formula
LINES = 60              # and lines, so a stray "$$" does not swallow a page

_COMMAND = re.compile(r"\\[a-zA-Z]|\^")
_APART = re.compile(r"(?:[^\W_]|[.)])\s+(?:[^\W_]|\()")
_CONSTANT = re.compile(r"[A-Z][A-Z0-9_]*")
_WORD = re.compile(r"[^\W\d_]{3,}")
_ADDRESS = re.compile(r"https?://\S*$")


def _written(char: str) -> bool:
    return char.isalnum() or char == "_"


def looks(tex: str) -> bool:
    text = tex.strip()
    if not text or len(text) > LONG:
        return False
    if _COMMAND.search(text):
        return True
    apart = bool(_APART.search(text))
    if "_" in text or "=" in text:
        return not (apart and text[0].isdigit()) and not _CONSTANT.fullmatch(text)
    return not apart and not _WORD.search(text)


def find(text: str, i: int) -> tuple[int, str, bool] | None:
    """The formula that opens at ``i``: (where it ends, its tex, whether it has a line of its own)."""
    two = text[i:i + 2]
    if two in ("$$", "\\(", "\\["):
        end = text.find({"$$": "$$", "\\(": "\\)", "\\[": "\\]"}[two], i + 2)
        tex = text[i + 2:end] if end > 0 else ""
        if not tex or "\n" in tex or not looks(tex):
            return None
        strong = bool(_COMMAND.search(tex)) or "_" in tex or "=" in tex
        if two == "\\(":
            return end + 2, tex, False
        return (end + 2, tex, True) if strong or (two == "$$" and tex.strip() == tex) else None
    if two[:1] != "$" or len(two) < 2 or two[1].isspace() or (i and (_written(text[i - 1]) or text[i - 1] == "$")):
        return None
    end = i + 1
    while end < len(text) and text[end] not in "$\n":
        end += 2 if text[end] == "\\" else 1
    after = text[end + 1:end + 2]
    if text[end:end + 1] != "$" or text[end - 1].isspace() or (after and (_written(after) or after == "$")):
        return None
    tex = text[i + 1:end]
    return (end + 1, tex, False) if looks(tex) else None


def tag(tex: str, display: bool, said: str) -> str:
    return f'<huo-math tex="{escape(tex.strip())}"{" display" if display else ""}>{escape(said)}</huo-math>'


def _inline(state, silent: bool) -> bool:
    if state.src[state.pos] not in "$\\" or _ADDRESS.search(state.src[:state.pos]):
        return False
    found = find(state.src, state.pos)
    if not found or found[0] > state.posMax:
        return False
    if not silent:
        token = state.push("huo_math", "", 0)
        token.content, token.meta = state.src[state.pos:found[0]], {"tex": found[1], "display": found[2]}
    state.pos = found[0]
    return True


def _block(state, start: int, end: int, silent: bool) -> bool:
    if state.is_code_block(start):
        return False
    line = state.src[state.bMarks[start] + state.tShift[start]:state.eMarks[start]].rstrip()
    close = {"$$": "$$", "\\[": "\\]"}.get(line[:2])
    if not close:
        return False
    said, last = "", start
    if len(line) > 4 and line.endswith(close):
        if not looks(line[2:-2]) or close in line[2:-2]:
            return False
        said = line
    elif close in line[2:]:
        return False
    else:
        for n in range(start + 1, min(end, start + LINES)):
            more = state.src[state.bMarks[n]:state.eMarks[n]].rstrip()
            if more.lstrip().startswith("```"):
                return False
            if more.endswith(close):
                said, last = "\n".join([line, *state.getLines(start + 1, n + 1, state.blkIndent, False).split("\n")]).strip(), n
                break
        if not said or len(said) >= LONG or not said[2:-2].strip():
            return False
    if silent:
        return True
    token = state.push("huo_math", "", 0)
    token.block, token.map = True, [start, last + 1]
    token.content, token.meta = said, {"tex": said[2:-2], "display": True}
    state.line = last + 1
    return True


def _render(self, tokens, idx, options, env) -> str:
    token = tokens[idx]
    return tag(token.meta["tex"], token.meta["display"], token.content) + ("\n" if token.block else "")


def enable(md: MarkdownIt) -> MarkdownIt:
    md.inline.ruler.before("escape", "huo_math", _inline)
    md.block.ruler.before("fence", "huo_math", _block, {"alt": ["paragraph", "reference", "blockquote", "list"]})
    md.add_render_rule("huo_math", _render)
    return md
