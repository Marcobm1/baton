"""HX-93: each device reads Huo in its own language.

The language of Huo (Settings, or `BATON_LANG`) is that of everything it writes by itself: Telegram, the notices, a
task's text. A browser may ask for the other one with a cookie, and then its pages, and only them, come in that
language.

The words are asked for in some hundreds of places as `t["key"]`, each request in a task of its own. So who asks is
kept in a context variable (one value per task, also in the threads `asyncio.to_thread` starts), and `Words` looks at
it every time: nobody has to be told the language. Work that begins outside a request sees no value, so it speaks
Huo's own.
"""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Mapping
from contextvars import ContextVar
from http.cookies import CookieError, SimpleCookie

from .i18n import STRINGS, strings

COOKIE = "huo_lang"
LANGS = ("en", "es")
_asked: ContextVar[str] = ContextVar("huo_lang", default="")


def now(own: str) -> str:
    """The language of who asks: the one his device chose, or Huo's."""
    return _asked.get() or own


class Words(Mapping[str, str]):
    """The words of the interface, in the language of who asks. Read like the dictionary it stands for."""

    def __init__(self, own: str, title: str):
        self._title = title
        self._all = {lang: strings(lang, title) for lang in LANGS}
        self._names = {lang: sorted(words) for lang, words in self._all.items()}
        self.change_to(own)

    def change_to(self, own: str) -> None:
        """Another language for who has not chosen one (HX-75)."""
        self._own = own if own in STRINGS else "en"

    def _now(self) -> dict[str, str]:
        return self._all[now(self._own)]

    def __getitem__(self, key: str) -> str:
        return self._now()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._now())

    def __len__(self) -> int:
        return len(self._now())

    # As a `Mapping` these would ask for the language once for each word (HX-98): a page goes over all of them many times.
    def items(self):
        return self._now().items()

    def keys(self):
        return self._now().keys()

    def values(self):
        return self._now().values()

    def get(self, key, default=None):
        return self._now().get(key, default)

    def __contains__(self, key: object) -> bool:
        return key in self._now()

    def under(self, prefix: str, cut: int) -> dict[str, str]:
        words, names = self._now(), self._names[now(self._own)]
        at, found = bisect_left(names, prefix), {}
        while at < len(names) and names[at].startswith(prefix):
            found[names[at][cut:]] = words[names[at]]
            at += 1
        return found


def under(t: Mapping[str, str], prefix: str, cut: int | None = None) -> dict[str, str]:
    """The words whose name begins with `prefix`, said without it; `cut` is how many letters to leave out instead.

    A script gets its words this way, and a page has a dozen scripts. Each of them went over all the words, some four
    thousand, and that was a third of what a page took (HX-135). In order, those that begin alike are together."""
    cut = len(prefix) if cut is None else cut
    if isinstance(t, Words):
        return t.under(prefix, cut)
    return {name[cut:]: text for name, text in t.items() if name.startswith(prefix)}


class Language:
    """`lang` in the templates. A macro sees the globals and not the page's own values, so the global itself has to
    know who asks. It compares, joins and prints like the text it stands for."""

    def __init__(self, own):
        self._own = own

    def __str__(self) -> str:
        return now(self._own())

    def __eq__(self, other: object) -> bool:
        return str(self) == str(other)

    def __hash__(self) -> int:
        return hash(str(self))


def of_cookies(header: str) -> str:
    """The language a browser asks for, or "": anything that is not one of Huo's is as if it asked nothing."""
    try:
        found = SimpleCookie(header).get(COOKIE)
    except CookieError:
        return ""
    return found.value if found is not None and found.value in LANGS else ""


class PerDevice:
    """Around the whole application: a page and a live connection alike."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        sent = "; ".join(value.decode("latin-1") for name, value in scope.get("headers", ()) if name == b"cookie")
        token = _asked.set(of_cookies(sent) if COOKIE in sent else "")
        try:
            await self.app(scope, receive, send)
        finally:
            _asked.reset(token)
