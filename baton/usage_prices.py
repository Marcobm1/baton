"""HX-73: what a million tokens cost by API. The only place with prices.

Public prices in US dollars, each with the day its page was read and the page. A model that is not here,
or whose price could not be confirmed on its maker's own page, has no price: it is never guessed from
another one. He writes his own on /quotas (`usage_prices` table), and his wins.

To change one: read the maker's page, write the numbers and the day. When a price changes on a given
day, add another `Price` with `since` instead: the months before keep the one they had.

Left out on purpose: batch, fast and regional rates (no log of the CLIs says them) and DeepSeek, whose
price depends on the hour of the day.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class Rate(NamedTuple):
    """USD per million tokens. None: the maker gives no price, and it counts as new input."""
    input: float
    output: float
    read: float | None = None           # read from the cache
    written: float | None = None        # written to it
    written_long: float | None = None   # written to be kept for an hour

    def parts(self, fresh: int, read: int, written: int, written_long: int, output: int) -> tuple[float, float, float, float]:
        """What each kind costs: new input, read from the cache, written to it, output."""
        write = self.input if self.written is None else self.written
        long = write if self.written_long is None else self.written_long
        return (fresh * self.input / 1e6, read * (self.input if self.read is None else self.read) / 1e6,
                ((written - written_long) * write + written_long * long) / 1e6, output * self.output / 1e6)

    def saved(self, read: int, written: int, written_long: int) -> float:
        """What the same prompts would have cost more with no cache. Writing to it costs a little more
        than new input, and that is taken off."""
        return (read + written) * self.input / 1e6 - sum(self.parts(0, read, written, written_long, 0))


class Price(NamedTuple):
    rate: Rate
    source: str
    checked: str                # the day the page was read
    over: int = 0               # with a prompt over so many tokens the whole request...
    long: Rate | None = None    # ...costs this
    since: str = ""             # from this day on; "" for always

    def at(self, prompt: int) -> Rate:
        return self.long if self.long and prompt >= self.over else self.rate


_ANTHROPIC = "https://platform.claude.com/docs/en/about-claude/pricing"
_OPENAI = "https://developers.openai.com/api/docs/pricing"
_GOOGLE = "https://aistudio.google.com/docs/pricing"
_ZAI = "https://docs.z.ai/guides/overview/pricing"
_KIMI = "https://www.kimi.ai/resources/kimi-k3-1-pro-pricing"
_MINIMAX = "https://platform.minimax.io/docs/guides/pricing-paygo"
_QWEN = "https://www.alibabacloud.com/blog/qwen4-max-one-flagship-for-complex-work-at-a-price-that-scales_603806"


def _claude(input: float, output: float, read: float) -> Rate:
    # The page's own rule: 1.25 times the input for five minutes of cache, 2 times for an hour.
    return Rate(input, output, read, input * 1.25, input * 2)


def _anthropic(input: float, output: float, read: float, **more) -> tuple[Price, ...]:
    return (Price(_claude(input, output, read), _ANTHROPIC, "2026-12-22", **more),)


def _openai(input: float, output: float, read: float, *, writes: bool = True) -> tuple[Price, ...]:
    # Over 272,000 tokens the whole request costs twice its input and cache, and 1.5 times its output.
    written = input * 1.25 if writes else None
    long = Rate(input * 2, output * 1.5, read * 2, written and written * 2)
    return (Price(Rate(input, output, read, written), _OPENAI, "2026-12-21", over=272_000, long=long),)


def _flat(source: str, checked: str, *numbers: float) -> tuple[Price, ...]:
    return (Price(Rate(*numbers), source, checked),)


PUBLIC: dict[str, tuple[Price, ...]] = {
    "claude-fable-5-2": _anthropic(8, 40, .2), "claude-mythos-5-2": _anthropic(8, 40, .2),
    "claude-fable-5-1": _anthropic(10, 50, .25), "claude-mythos-5-1": _anthropic(10, 50, .25),
    "claude-fable-5": _anthropic(10, 50, 1), "claude-mythos-5": _anthropic(10, 50, 1),
    "claude-opus-5-6": _anthropic(4, 20, .2), "claude-opus-5-5": _anthropic(4, 20, .2),
    **{f"claude-opus-{v}": _anthropic(5, 25, .5) for v in ("5", "4-8", "4-7", "4-6", "4-5")},
    **{f"claude-opus-{v}": _anthropic(15, 75, 1.5) for v in ("4-1", "4")},
    "claude-sonnet-5-6": _anthropic(2, 10, .1), "claude-sonnet-5-5": _anthropic(2, 10, .1),
    "claude-sonnet-5": _anthropic(2, 10, .2),
    **{f"claude-sonnet-{v}": _anthropic(3, 15, .3) for v in ("4-6", "4-5", "4")},
    "claude-haiku-5-5": _anthropic(.1, .5, .01, over=100_000, long=_claude(.5, 2.5, .05)),
    "claude-haiku-4-5": _anthropic(1, 5, .1),

    "gpt-6.3-astra": _openai(8, 40, .4), "gpt-6.2-astra": _openai(8, 40, .4), "gpt-6-astra": _openai(10, 50, 1),
    "gpt-6.2-sol": _openai(2, 10, .1), "gpt-6.1-sol": _openai(2, 10, .1), "gpt-6-sol": _openai(2, 10, .2),
    "gpt-6.1-terra": _openai(1, 5, .05), "gpt-6-luna": _openai(.1, .5, .01),
    "gpt-5.6-sol": _openai(5, 30, .5), "gpt-5.6-terra": _openai(2, 12, .2), "gpt-5.6-luna": _openai(.2, 1.2, .02),
    "gpt-5.5": _openai(5, 30, .5, writes=False), "gpt-5.4": _openai(2.5, 15, .25, writes=False),
    "gpt-5.4-mini": _flat(_OPENAI, "2026-12-21", .75, 4.5, .075),
    "gpt-5.3-codex": _flat(_OPENAI, "2026-12-21", 1.75, 14, .175),

    "gemini-4-carbon": _flat(_GOOGLE, "2026-12-22", 4, 20, .2), "gemini-4-neon": _flat(_GOOGLE, "2026-12-22", 3, 15, .15),
    "gemini-4-hydrogen": _flat(_GOOGLE, "2026-12-22", 1.5, 7.5, .075),
    **{f"gemini-{v}-flash": (Price(Rate(.75, 3.75, .075), _GOOGLE, "2026-12-22"),
                             Price(Rate(1.5, 7.5, .15), _GOOGLE, "2026-12-22", since="2027-01-01")) for v in ("3.8", "3.6")},

    "glm-5.3": _flat(_ZAI, "2026-10-27", 1.4, 4.4, .26), "glm-5.2": _flat(_ZAI, "2026-10-27", 1.4, 4.4, .26),
    "glm-5.3-flash": _flat(_ZAI, "2026-10-27", .15, .5, .03),
    "kimi-k3.1-pro": _flat(_KIMI, "2026-10-27", 2, 10, .2, 2, 4), "kimi-k3": _flat(_KIMI, "2026-10-27", 3, 15, .3),
    "minimax-m3": (Price(Rate(.3, 1.2, .06), _MINIMAX, "2026-10-13", over=512_000, long=Rate(.6, 2.4, .12)),),
    "qwen4-max": _flat(_QWEN, "2026-12-22", 1.5, 4.5, .075),
}


def plain(model: str) -> str:
    """The maker's name of a model: without who serves it ("opencode-go/"), the date of its build, the
    size of its window ("[1m]") or, for Gemini, how much it thinks. All of them have the same price."""
    name = re.sub(r"\[[^]]*\]$", "", model.strip().lower().rsplit("/", 1)[-1])
    if name.startswith("gemini-"):
        name = re.sub(r"-(low|medium|high|xhigh|max)$", "", name)
    return re.sub(r"-20\d{6}$", "", name)


def public(model: str, day: str = "") -> Price | None:
    """The public price of a model on a day ("2026-12-22"), or None."""
    prices = PUBLIC.get(plain(model))
    return next((p for p in reversed(prices) if not p.since or day >= p.since), None) if prices else None
