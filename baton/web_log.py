"""HX-70: what a page of the web view says of itself: its console and the requests that failed.

It is kept in memory while the page is open and never on the disk. All of it was written by the
page, so it is cut, freed of invisible characters and of what looks like a key (`secret_scrub`)
when it arrives: nothing further on ever has the whole text.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from typing import Any
from urllib.parse import quote, quote_plus, urlsplit

from .prompt_links import clean_prompt
from .secret_scrub import HIDDEN, scrub

MAX_LINES, MAX_REQUESTS, MAX_ASKED = 200, 100, 500
MAX_LINE, MAX_WHERE = 1000, 200
JUST_NOW = 5.0                      # seconds in which a page may still say what was typed in a password field
LEVELS = {"error": "error", "assert": "error", "warning": "warn", "info": "info"}

# secret_scrub reads `NAME=value`. An object in a console and a JSON answer say `name: value`.
_NAMED = re.compile(r"""(?i)(["']?[\w.-]*(?:api[_-]?key|token|secret|passw(?:or)?d|pwd|credential)[\w.-]*["']?\s*:\s*)"""
                    r"""("(?:[^"\\]|\\.)*"?|'(?:[^'\\]|\\.)*'?|[^\s,;}\])]+)""")
_PLAIN = re.compile(r"""["']?(?:\d+|true|false|null|undefined|none|)["']?""", re.IGNORECASE)
_QUERY = re.compile(r"(?i)([?&#;](?:code|sig|signature|auth|session|sid|otp|pin|jwt|state|nonce)=)[^&#\s\"'<>]+")
_LOGIN = re.compile(r"(?i)(\w://)[^/\s@\"']+@")


def tidy(text: Any, limit: int = MAX_LINE) -> str:
    """Text of a page as it can be shown, kept or given to an agent."""
    out = clean_prompt(str(text or "")[:limit * 4], limit * 4)
    out = _LOGIN.sub(r"\1" + HIDDEN + "@", _QUERY.sub(r"\1" + HIDDEN, scrub(out)))
    out = _NAMED.sub(lambda m: m.group(0) if _PLAIN.fullmatch(m.group(2)) or HIDDEN in m.group(2) else m.group(1) + HIDDEN, out)
    return out if len(out) <= limit else out[:limit - 1].rstrip() + "…"


def one_line(text: Any, limit: int = MAX_WHERE) -> str:
    """`tidy`, on one line and without what would close the block of a message it goes in."""
    return tidy(re.sub(r"\s+", " ", str(text or "")[:limit * 4]).strip().replace("```", "'''"), limit)


def _value(arg: dict[str, Any], inside: bool = False) -> str:
    """One thing given to `console.log`, as the console of a browser would write it."""
    kind, sub = arg.get("type"), arg.get("subtype")
    if kind == "string":
        value = str(arg.get("value", ""))
        return json.dumps(value, ensure_ascii=False) if inside else value
    if "unserializableValue" in arg:
        return str(arg["unserializableValue"])
    if kind == "undefined" or sub == "null":
        return "undefined" if kind == "undefined" else "null"
    if kind in ("number", "boolean"):
        return json.dumps(arg.get("value"))
    if sub == "error" or kind in ("function", "symbol", "bigint"):
        return "\n".join(str(arg.get("description") or kind).split("\n")[:6])
    preview = arg.get("preview")
    if not isinstance(preview, dict) or sub not in (None, "array", "map", "set"):
        return str(arg.get("description") or kind or "")
    listed = sub == "array"
    parts = []
    for one in (preview.get("properties") or [])[:30]:
        shown = str(one.get("value", one.get("type", "")))
        shown = json.dumps(shown, ensure_ascii=False) if one.get("type") == "string" else shown
        parts.append(shown if listed else f"{one.get('name')}: {shown}")
    if preview.get("overflow"):
        parts.append("…")
    return ("[{}]" if listed else "{{{}}}").format(", ".join(parts))


def said(args: list[dict[str, Any]]) -> str:
    """The arguments of a console call as one text, with the marks of its first (`%s`, `%c`) filled in."""
    args = [a for a in args if isinstance(a, dict)][:20]
    if args and args[0].get("type") == "string" and "%" in str(args[0].get("value")):
        rest = args[1:]

        def fill(match: re.Match[str]) -> str:
            if match.group(1) == "%":
                return "%"
            if not rest:
                return match.group(0)
            one = rest.pop(0)
            return "" if match.group(1) == "c" else _value(one)

        head = re.sub(r"%([sdifoOc%])", fill, str(args[0]["value"])[:MAX_LINE * 4])
        return " ".join([head, *map(_value, rest)])
    return " ".join(map(_value, args))


def mask(text: str, value: str) -> str:
    """`text` without `value` nor any piece of it of four characters or more: half a password is half of it."""
    out, at = [], 0
    while at < len(text):
        end = at + 4
        if end <= len(text) and text[at:end] in value:
            while end < len(text) and text[at:end + 1] in value:
                end += 1
            out.append(HIDDEN)
            at = end
        else:
            out.append(text[at])
            at += 1
    return "".join(out).replace(HIDDEN * 2, HIDDEN)


class PageLog:
    """The last lines and failed requests of one page. Whoever has the page holds its lock."""

    def __init__(self) -> None:
        self.lines: deque[dict[str, Any]] = deque(maxlen=MAX_LINES)
        self.requests: deque[dict[str, Any]] = deque(maxlen=MAX_REQUESTS)
        self._asked: dict[str, tuple[str, str, str]] = {}
        self._typed: list[tuple[str, float]] = []      # what is in a password field, only here and never shown
        self._typed_at = 0.0
        self.origin = ""

    def clear(self) -> None:
        self.lines.clear()
        self.requests.clear()

    def counts(self) -> dict[str, int]:
        return {"errors": sum(x["n"] for x in self.lines if x["level"] == "error"),
                "warnings": sum(x["n"] for x in self.lines if x["level"] == "warn"), "requests": len(self.requests)}

    def listed(self) -> dict[str, Any]:
        return {"lines": [dict(x) for x in self.lines], "requests": [dict(x) for x in self.requests]}

    # ------------------------------------------------------------ passwords
    def typing(self, keys: str, value: str) -> None:
        """He is writing in a password field: what it holds, and the keys, never come back from here.

        A page being made often writes both in its console. What the field held a moment ago goes on
        being hidden for some seconds, because the page may be late to say it."""
        now = self._typed_at = time.monotonic()
        kept = [(v, now + JUST_NOW if until == float("inf") else until) for v, until in self._typed
                if until > now and v != value]
        kept += [(k, now + JUST_NOW) for k in {keys, *keys} if k.strip()]
        self._typed = [*kept[-200:], *([(value, float("inf"))] if value else [])]

    def leave_field(self) -> None:
        """What he wrote in one stays hidden: the page may send it or say it later."""
        self._typed = [(v, until) for v, until in self._typed if until == float("inf") or until > time.monotonic()][-20:]

    def hidden(self, text: str) -> str:
        now, done = time.monotonic(), []
        for value, until in sorted(self._typed, key=lambda one: -len(one[0])):
            if until < now:
                continue
            if len(value) >= 4:
                if any(value in longer for longer in done):
                    continue
                done.append(value)
                for form in {value, quote(value, safe=""), quote_plus(value), json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]}:
                    text = mask(text, form)
            elif now - self._typed_at < JUST_NOW:
                text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", lambda _m: HIDDEN, text)
        return text

    # ------------------------------------------------------------ what arrives
    def event(self, method: str, params: dict[str, Any]) -> bool:
        """Note what the browser tells. True when there is something new to say."""
        if method == "Runtime.consoleAPICalled":
            kind = params.get("type")
            if kind == "clear":
                self.lines.clear()
                return True
            if kind == "endGroup":
                return False
            frames = (params.get("stackTrace") or {}).get("callFrames") or [{}]
            return self._line(LEVELS.get(str(kind), "log"), said(params.get("args") or []), frames[0].get("url"), frames[0].get("lineNumber"))
        if method == "Runtime.exceptionThrown":
            about = params.get("exceptionDetails") or {}
            text = (about.get("exception") or {}).get("description") or " ".join(
                filter(None, (about.get("text"), _value(about["exception"]) if about.get("exception") else "")))
            return self._line("error", "\n".join(str(text).split("\n")[:6]), about.get("url"), about.get("lineNumber"))
        if method == "Log.entryAdded":
            entry = params.get("entry") or {}
            if entry.get("source") == "network" or entry.get("level") == "verbose":      # the first are in the list of requests
                return False
            return self._line(LEVELS.get(str(entry.get("level")), "log"), str(entry.get("text")), entry.get("url"), entry.get("lineNumber"))
        return self._network(method, params)

    def _line(self, level: str, text: str, url: Any, line: Any) -> bool:
        text = tidy(self.hidden(text[:MAX_LINE * 4]))
        if not text:
            return False
        where = self.short(url) + (f":{line + 1}" if url and isinstance(line, int) and line >= 0 else "")
        last = self.lines[-1] if self.lines else None
        if last and (last["level"], last["text"], last["where"]) == (level, text, where):
            last["n"] += 1
            last["at"] = time.time()
        else:
            self.lines.append({"level": level, "text": text, "where": where, "n": 1, "at": time.time()})
        return True

    def _network(self, method: str, params: dict[str, Any]) -> bool:
        ident = str(params.get("requestId") or "")
        if method == "Network.requestWillBeSent":
            asked = params.get("request") or {}
            while len(self._asked) >= MAX_ASKED:
                self._asked.pop(next(iter(self._asked)))
            self._asked[ident] = (str(asked.get("method") or "GET")[:10], str(asked.get("url") or "")[:2000], str(params.get("type") or ""))
            return False
        if method == "Network.responseReceived":
            status = (params.get("response") or {}).get("status")
            return isinstance(status, int) and status >= 400 and self._failed(ident, params, str(status))
        if method == "Network.loadingFailed":
            why = str(params.get("errorText") or "")
            if params.get("canceled") or why == "net::ERR_ABORTED":
                self._asked.pop(ident, None)
                return False
            blocked = params.get("blockedReason") or (params.get("corsErrorStatus") or {}).get("corsError")
            return self._failed(ident, params, str(blocked or why.removeprefix("net::"))[:60])
        if method == "Network.loadingFinished":
            self._asked.pop(ident, None)
        return False

    def _failed(self, ident: str, params: dict[str, Any], why: str) -> bool:
        way, url, kind = self._asked.pop(ident, ("GET", str((params.get("response") or {}).get("url") or ""), ""))
        if not url or urlsplit(url).path == "/favicon.ico":
            return False
        self.requests.append({"method": way, "url": self.short(url), "why": why, "kind": str(params.get("type") or kind)[:20], "at": time.time()})
        return True

    def short(self, url: Any) -> str:
        """An address, without the part that is the page's own."""
        url = str(url or "")
        if url.startswith(("data:", "blob:")):
            return url[:5]
        own = self.origin and (url == self.origin or url.startswith(self.origin + "/"))
        return one_line(self.hidden((url[len(self.origin):] or "/") if own else url))
