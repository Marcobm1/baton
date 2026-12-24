"""Hide things that look like secrets before text leaves for Telegram or a webhook (TL-18).

Standard library only. A notice can carry an agent's raw command, the start of
its answer or its summary; any of them may hold a key the agent saw. Each
pattern below turns a recognisable secret into ``[hidden]`` and leaves the rest
of the text untouched. It is a net for the common shapes, not a guarantee.
"""

from __future__ import annotations

import re
from collections.abc import Callable

HIDDEN = "[hidden]"

# Not preceded by a letter, digit or underscore, so `task-…` never reads as `sk-…`.
_B = r"(?<![A-Za-z0-9_])"

_PATTERNS: tuple[re.Pattern[str], ...] = (
    # PEM private keys (also inside HTML: dashes are never escaped).
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)", re.S),
    # GitHub: classic (ghp_, gho_, ghu_, ghs_, ghr_) and fine-grained tokens.
    re.compile(_B + r"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(_B + r"github_pat_[A-Za-z0-9_]{20,}"),
    # Anthropic first, then OpenAI-style keys.
    re.compile(_B + r"sk-ant-[A-Za-z0-9_-]{16,}"),
    re.compile(_B + r"sk-[A-Za-z0-9_-]{20,}"),
    # AWS access key ids.
    re.compile(_B + r"(?:AKIA|ASIA)[0-9A-Z]{16}(?![0-9A-Z])"),
    # Slack bot, user, app and refresh tokens.
    re.compile(_B + r"xox[abposr]-[A-Za-z0-9-]{10,}"),
    # Tailscale auth and API keys.
    re.compile(_B + r"tskey-[A-Za-z0-9-]{10,}"),
    # Huo's own tokens for other programs (`api_tokens.py`).
    re.compile(_B + r"baton_(?:ro|ch|wh)_[A-Za-z0-9_-]{20,}"),
    # JSON Web Tokens: header.payload.signature, both first parts base64url JSON.
    re.compile(_B + r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
)

# `Authorization: Bearer abc`, `Bearer abc`, `Authorization: Basic abc`: the label stays.
# A bare `Bearer` needs a token-like value (a digit or 20+ characters), so prose
# such as "bearer tokens" is left alone; `Basic` only counts after `Authorization`.
_BEARER = re.compile(r"(?i)((?:authorization\s*[:=]\s*)?bearer\s+)([A-Za-z0-9._~+/=-]{8,})")
_AUTH_HEADER = re.compile(
    r"(?i)(authorization\s*[:=]\s*(?:basic\s+|token\s+)?)(?!bearer\s|\[hidden\])([^\s<>\"']{8,})"
)

# `NAME=value` where NAME holds KEY, TOKEN, SECRET or PASSWORD (any case): the name stays.
_ASSIGN = re.compile(
    r"(?i)" + _B
    + r"([A-Za-z0-9_.-]*(?:key|token|secret|passwo?r?d)[A-Za-z0-9_.-]*\s*=\s*)"
    + r"(\"[^\"]*\"|'[^']*'|&quot;.*?&quot;|&#x27;.*?&#x27;|[^\s&<>\"';,]+)"
)


# HX-140: the keys of his projects have no shape of their own. Those a task has got since Huo started are hidden by what
# they are: repository -> what hides its values.
_exact: dict[str, Callable[[str], str]] = {}


def also(whose: str, hide: Callable[[str], str]) -> None:
    _exact[whose] = hide


def known(text: str) -> bool:
    """Whether `text` has a key of a shape that is recognised by itself, whatever it is called."""
    return any(pattern.search(text) for pattern in _PATTERNS)


def _assign(match: re.Match[str]) -> str:
    value = match.group(2)
    # Quotes may be plain or HTML-escaped (`&quot;` and `&#x27;` are both six characters).
    bare = value[6:-6] if value.startswith("&") else value.strip("\"'")
    # Counts such as `max_tokens=4096` or `key=1` are not secrets.
    if not bare or bare.isdigit() or bare == HIDDEN or bare.lower() in {"true", "false", "none", "null"}:
        return match.group(0)
    return match.group(1) + HIDDEN


def _bearer(match: re.Match[str]) -> str:
    value = match.group(2)
    explicit = match.group(1).lower().startswith("authorization")
    if explicit or len(value) >= 20 or any(c.isdigit() for c in value):
        return match.group(1) + HIDDEN
    return match.group(0)


def scrub(text: str | None) -> str:
    """Return `text` with every recognised secret replaced by ``[hidden]``."""
    out = str(text or "")
    if not out:
        return out
    for hide in tuple(_exact.values()):
        out = hide(out)
    for pattern in _PATTERNS:
        out = pattern.sub(HIDDEN, out)
    out = _BEARER.sub(_bearer, out)
    out = _AUTH_HEADER.sub(lambda m: m.group(1) + HIDDEN, out)
    return _ASSIGN.sub(_assign, out)
