"""Paper and Night for the design tests (DS-02): the tokens of each mode and a small
reader of the colour expressions Huo's stylesheets use.

static/paper-night.css holds every colour. A role is a hex value per mode; Huo's own
names (--bg, --panel, --ink...) point at roles with var(). ``tokens(mode)`` resolves
both, so ``tokens("dark")["panel"]`` is Night's surface. ``colour(expr, ...)`` turns
``var(--x)``, ``transparent``, ``currentColor`` and ``color-mix(in srgb, A p%, B)``
into an RGBA tuple, the way the browser does, so a test can measure the contrast of
a rule without a browser."""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "baton" / "static"
TOKENS_CSS = STATIC / "paper-night.css"
HUO_SHEETS = ("style.css", "daily.css", "quotas.css", "models.css", "machines.css", "chat.css",
              "townhall.css", "answer.css", "task-map.css", "chat-frame.css", "workbench.css", "workbench-web.css", "pages-frame.css")
ALL_SHEETS = (*HUO_SHEETS, "learn.css")

LOOKS = ("mono", "mist", "plum")          # the values of data-look (theme.js)
MODES = ("light", "dark", *(f"{look}-{mode}" for look in LOOKS for mode in ("light", "dark")))

RGBA = tuple[float, float, float, float]


def _strip(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _body(css: str, selector: str, nth: int = 0) -> str:
    starts = [m.end() for m in re.finditer(re.escape(selector) + r"\s*\{", css)]
    start = starts[nth]
    return css[start:css.index("}", start)]


def hex_values(body: str) -> dict[str, str]:
    return {k: v.upper() for k, v in re.findall(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})\b", body)}


def _aliases(body: str) -> dict[str, str]:
    return dict(re.findall(r"--([a-z0-9-]+):\s*var\(--([a-z0-9-]+)\)\s*;", body))


def blocks() -> dict[str, dict[str, str]]:
    """The hex values of the three blocks: Paper, Night under Auto, Night chosen."""
    css = _strip(TOKENS_CSS.read_text(encoding="utf-8"))
    return {
        "light": hex_values(_body(css, "\n:root.paper-night")),
        "dark-auto": hex_values(_body(css, ':root.paper-night:not([data-theme="light"])')),
        "dark": hex_values(_body(css, ':root.paper-night[data-theme="dark"]')),
        # HX-30, HX-93: the other sets of colours, laid over the ones above.
        **{f"{look}{mode}": hex_values(_body(css, f'{first}:root.paper-night[data-look="{look}"]{when}')) for look in LOOKS
           for mode, first, when in (("-light", "\n", ""), ("-dark-auto", "", ':not([data-theme="light"])'), ("-dark", "", '[data-theme="dark"]'))},
    }


def tokens(mode: str) -> dict[str, str]:
    """Every colour name of a mode ("light" is Paper, "dark" is Night, "mono-light" and
    "mono-dark" the black and white ones, and so with each look) as a hex value."""
    css = _strip(TOKENS_CSS.read_text(encoding="utf-8"))
    values = dict(blocks()["light"])
    if mode.endswith("dark"):
        values.update(blocks()["dark"])
    look, _, when = mode.rpartition("-")
    laid = [f"{look}-light", *([mode] if when == "dark" else [])] if look else []
    for block in laid:
        values.update(blocks()[block])
    aliases = _aliases(_body(css, "\n:root.paper-night", 1))
    for name, target in aliases.items():
        if target in values:          # --sans and --mono point at fonts, not colours
            values[name] = values[target]
    # A look says a few of Huo's names itself: the buttons of the black one are deeper than its accent.
    for block in laid:
        values.update({k: v for k, v in blocks()[block].items() if k in aliases})
    return values


def rgba(hex_colour: str) -> RGBA:
    h = hex_colour.lstrip("#")
    alpha = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)


def over(top: RGBA, under: RGBA) -> RGBA:
    a = top[3]
    return (top[0] * a + under[0] * (1 - a), top[1] * a + under[1] * (1 - a), top[2] * a + under[2] * (1 - a), 1.0)


def _split_args(inner: str) -> list[str]:
    parts, depth, cur = [], 0, ""
    for ch in inner:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    parts.append(cur.strip())
    return parts


def colour(expr: str, values: dict[str, str], current: RGBA | None = None) -> RGBA | None:
    """One CSS colour expression as RGBA, or None when it is not a plain colour."""
    expr = expr.replace("!important", "").strip()
    if expr == "transparent":
        return (0, 0, 0, 0.0)
    if expr.lower() == "currentcolor":
        return current
    m = re.fullmatch(r"var\(--([a-z0-9-]+)\)", expr)
    if m:
        return rgba(values[m.group(1)]) if m.group(1) in values else None
    m = re.fullmatch(r"color-mix\(in srgb,\s*(.*)\)", expr, re.S)
    if m:
        args = _split_args(m.group(1))
        if len(args) != 2:
            return None
        parsed = []
        for arg in args:
            pm = re.fullmatch(r"(.*?)\s+(\d+(?:\.\d+)?)%", arg)
            parsed.append((pm.group(1), float(pm.group(2)) / 100) if pm else (arg, None))
        (a_expr, pa), (b_expr, pb) = parsed
        if pa is None and pb is None:
            pa = pb = 0.5
        elif pa is None:
            pa = 1 - pb
        elif pb is None:
            pb = 1 - pa
        a, b = colour(a_expr, values, current), colour(b_expr, values, current)
        if a is None or b is None:
            return None
        total = pa + pb
        pa, pb = pa / total, pb / total
        alpha = a[3] * pa + b[3] * pb
        if alpha == 0:
            return (0, 0, 0, 0.0)
        mixed = [(a[i] * a[3] * pa + b[i] * b[3] * pb) / alpha for i in range(3)]
        return (*mixed, alpha)
    return None


def luminance(c: RGBA) -> float:
    lin = [(v / 255) / 12.92 if v / 255 <= 0.03928 else (((v / 255) + 0.055) / 1.055) ** 2.4 for v in c[:3]]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: RGBA, b: RGBA) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def lightness(hex_colour: str) -> float:
    """CIE L*, the lightness the eye sees (0 black, 100 white)."""
    y = luminance(rgba(hex_colour))
    return 116 * y ** (1 / 3) - 16 if y > 0.008856 else 903.3 * y


def rules(css: str) -> list[tuple[str, str]]:
    """(selector, body) for every plain rule, including ones inside @media."""
    return [(" ".join(sel.split()), body) for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", _strip(css))]


def declaration(body: str, prop: str) -> str | None:
    """The last value of a property in a rule body (`color`, `background`...)."""
    found = re.findall(rf"(?:^|;|\s){prop}\s*:\s*([^;]+)", body)
    return found[-1].strip() if found else None
