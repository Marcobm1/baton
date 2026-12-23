"""HX-73: the Usage part of /quotas, in his language: what the address asks for, and the texts, shares
and heights the template draws. The numbers come from `usage_history.view`."""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Any
from urllib.parse import urlencode

from . import usage_prices
from .usage import human
from .usage_history import AGENTS, PERIODS, Sum

METRICS = ("tokens", "cost")
KINDS = ("fresh", "read", "written", "output")


@dataclass(frozen=True)
class Ask:
    """What he is looking at. It all lives in the address, so that it can be kept or sent."""
    period: str = "7"
    by: str = "tokens"
    agents: tuple[str, ...] = ()
    models: tuple[str, ...] = ()

    @classmethod
    def of(cls, params: Any) -> "Ask":
        """From an address or a form. What is not known is as if it was not there."""
        period, by = params.get("period", ""), params.get("by", "")
        models = dict.fromkeys(str(m)[:200] for m in params.getlist("model") if m)
        return cls(period if period in PERIODS else "7", by if by in METRICS else "tokens",
                   tuple(a for a in AGENTS if a in params.getlist("agent")), tuple(models)[:50])

    def url(self, **changes: Any) -> str:
        now = replace(self, **changes)
        pairs = [("period", now.period), *([("by", now.by)] if now.by != "tokens" else []),
                 *(("agent", a) for a in now.agents), *(("model", m) for m in now.models)]
        return "/quotas?" + urlencode(pairs) + "#usage"


def money(value: float, lang: str, *, whole: bool = False) -> str:
    if 0 < value < .01:
        return "<" + money(.01, lang)
    text = f"{value:,.0f}" if whole or value >= 100 or not value else f"{value:,.2f}"
    if lang != "es":
        return "$" + text
    return text.translate(str.maketrans(",.", ".,")) + "\u00a0$"


def percent(part: float, whole: float, lang: str) -> str:
    value = 100 * part / whole if whole else 0
    return ("<1" if 0 < value < 1 else str(min(99, round(value)) if part < whole else round(value))) + ("\u00a0%" if lang == "es" else "%")


def scale(peak: float, least: float) -> list[float]:
    """The marks of the axis: round numbers from 0 to over the peak, three or four of them."""
    if peak <= 0:
        return [0, least]
    rough = peak / 4
    size = 10 ** math.floor(math.log10(rough))
    step = max(least, next(size * n for n in (1, 2, 2.5, 5, 10) if size * n >= rough * .999))
    return [step * i for i in range(math.ceil(peak / step - 1e-9) + 1)]


def smooth(points: list[tuple[float, float]]) -> str:
    """HX-104: an SVG line through all the points, curved, that never goes over nor under them (so
    it says no figure that was not there): the slope at each is the harmonic mean of its two sides'."""
    steps = [(b[1] - a[1]) / (b[0] - a[0]) for a, b in pairwise(points)]
    slopes = [steps[0], *(2 * a * b / (a + b) if a * b > 0 else 0 for a, b in pairwise(steps)), steps[-1]]
    path = "M{:.2f},{:.2f}".format(*points[0])
    for ((x, y), (to_x, to_y)), (out, into) in zip(pairwise(points), pairwise(slopes), strict=True):
        third = (to_x - x) / 3
        path += f" C{x + third:.2f},{y + out * third:.2f} {to_x - third:.2f},{to_y - into * third:.2f} {to_x:.2f},{to_y:.2f}"
    return path


def _days(t: dict[str, str]):
    months, days = t["us_months"].split(), t["us_days"].split()

    def short(day: dt.date) -> str:
        return f"{day.day} {months[day.month - 1]}"

    def label(start: Any, unit: str) -> tuple[str, str]:
        """A column's name for its tip and the table, and the short one for the axis."""
        if unit == "hour":
            at = dt.datetime.fromtimestamp(start * 3600)
            return f"{short(at.date())}, {at:%H:%M}", f"{at:%H:%M}"
        if unit == "week":
            return t["us_week_of"].format(day=f"{short(start)} {start.year}"), short(start)
        if unit == "month":
            return f"{months[start.month - 1]} {start.year}", f"{months[start.month - 1]} {start:%y}"
        return f"{days[start.weekday()]} {short(start)}", short(start)

    return short, label


def build(data: dict, ask: Ask, t: dict[str, str], lang: str, *, keep: str, reading: bool, now: float) -> dict:
    total: Sum = data["total"]
    cost_by = ask.by == "cost"
    short, label = _days(t)
    name = lambda agent: t["app_" + agent.replace("-", "_")]  # noqa: E731
    model_name = lambda model: t["us_unknown_model"] if model == "?" else model  # noqa: E731
    value = lambda one: one.cost if cost_by else one.total  # noqa: E731
    tokens = lambda number: human(int(number)).replace(".", "," if lang == "es" else ".")  # noqa: E731
    say = lambda number: money(number, lang) if cost_by else tokens(number)  # noqa: E731
    whole = value(total)
    what = t["us_cost"] if cost_by else t["us_tokens"]

    sums = [(start, parts, sum(value(one) for one in parts.values())) for start, parts in data["bars"]]
    # HX-104: a line for each agent, all of them from zero; with one or two moments there is no line
    # to draw, and they are columns, one agent over another.
    lines = len(sums) > 2
    marks = scale(max((max((value(one) for one in parts.values()), default=0) if lines else high for _, parts, high in sums), default=0), .01 if cost_by else 1)
    top, every = marks[-1] or 1, math.ceil(len(sums) / 6)
    peak = max(range(len(sums)), key=lambda i: sums[i][2]) if whole else -1
    columns, table = [], []
    for i, (start, parts, height) in enumerate(sums):
        long, brief = label(start, data["unit"])
        shown = [(agent, value(one)) for agent, one in parts.items() if value(one) > 0]
        high = max((n for _, n in shown), default=0) if lines else height
        columns.append({
            "label": long, "short": brief if (len(sums) - 1 - i) % every == 0 else "", "pct": round(100 * high / top, 2),
            "total": say(height), "peak": say(height) if i == peak and not lines else "",
            "parts": [{"agent": agent, "size": round(100 * n / height, 2), "at": round(100 * n / top, 2)} for agent, n in shown],
            "tip": [[agent, name(agent), say(n)] for agent, n in shown]})
        if parts:
            table.append({"label": long, "agents": [say(value(parts[agent])) if agent in parts else "" for agent, _ in data["agents"]],
                          "total": say(height)})

    drawn = []
    for agent, one in sorted(data["agents"], key=lambda kv: -value(kv[1])) if lines else ():
        if value(one) > 0:
            line = smooth([(1000 * i / (len(sums) - 1), 100 - 100 * value(parts[agent]) / top if agent in parts else 100) for i, (_, parts, _) in enumerate(sums)])
            drawn.append({"agent": agent, "line": line, "area": line + " L1000,100 L0,100 Z"})

    most = max((value(one) for _, one in data["models"]), default=0)
    models = [{
        "agent": agent, "model": model, "name": model_name(model), "url": ask.url(models=(model,)), "only": ask.models == (model,),
        "cost": "" if one.unpriced == one.total else money(one.cost, lang), "free": agent == "local" and model not in data["own"],
        "tokens": tokens(one.total), "share": percent(value(one), whole, lang) if value(one) else "",
        "hit": percent(one.read, one.fresh + one.read + one.written, lang) if one.hit is not None else "",
        "bar": round(100 * value(one) / most, 1) if most else 0} for (agent, model), one in data["models"]]
    if cost_by:
        models.sort(key=lambda row: -row["bar"])
    kinds = total.costs if cost_by else (total.fresh, total.read, total.written, total.output)
    answers = t["us_answer"] if total.answers == 1 else t["us_answers"].format(n=f"{total.answers:,}".replace(",", "." if lang == "es" else ","))
    filters = {
        "agents": {"options": [{"value": a, "label": name(a), "on": a in ask.agents} for a in AGENTS
                               if a in data["choices"] or a in ask.agents],
                   "label": t["us_agents_all"] if not ask.agents else name(ask.agents[0]) if len(ask.agents) == 1
                   else t["us_agents_n"].format(n=len(ask.agents)), "clear": ask.url(agents=())},
        "models": {"options": [{"value": m, "label": model_name(m), "on": m in ask.models} for m in sorted(
                       {m for a, some in data["choices"].items() if not ask.agents or a in ask.agents for m in some} | set(ask.models))],
                   "label": t["us_models_all"] if not ask.models else model_name(ask.models[0]) if len(ask.models) == 1
                   else t["us_models_n"].format(n=len(ask.models)), "clear": ask.url(models=())}}
    first = dt.datetime.fromtimestamp(data["first"] * 3600).date() if data["first"] else None
    since = "" if not first else (t["us_since_always"] if keep == "always" else t["us_since"]).format(
        day=f"{short(first)} {first.year}", long=t["own_usage_keep_" + keep].lower())
    return {
        "ask": ask, "empty": not data["first"], "none": not data["models"], "filtered": bool(ask.agents or ask.models),
        "clear": ask.url(agents=(), models=()), "reading": reading and data["read_at"] is None,
        "read_ago": now - data["read_at"] if data["read_at"] else None, "since": since,
        "periods": [{"key": key, "label": t["us_" + key], "url": ask.url(period=key), "on": key == ask.period} for key in PERIODS],
        "metrics": [{"key": key, "label": t["us_" + key], "url": ask.url(by=key), "on": key == ask.by} for key in METRICS],
        "filters": filters, "big": say(whole), "answers": answers, "cost": money(total.cost, lang), "tokens": tokens(total.total),
        "agents": [{"agent": agent, "name": name(agent), "value": say(value(one)), "share": percent(value(one), whole, lang),
                    "other": tokens(one.total) if cost_by else "" if one.unpriced == one.total or agent == "local" and not one.cost else money(one.cost, lang),
                    "url": ask.url(agents=(agent,))} for agent, one in data["agents"]],
        "chart": {"title": t["us_chart_" + data["unit"]].format(what=what), "columns": columns, "dense": len(columns) > 40, "lines": drawn,
                  "marks": [{"at": round(100 * m / top, 2), "label": say(m) if not cost_by else money(m, lang, whole=marks[1] % 1 == 0)} for m in marks]},
        "table": {"heads": [name(agent) for agent, _ in data["agents"]], "rows": table[::-1], "by": t["us_by_" + data["unit"]]},
        "kinds": [{"kind": kind, "label": t["us_" + kind], "value": say(n), "share": percent(n, sum(kinds), lang),
                   "size": round(100 * n / sum(kinds), 2)} for kind, n in zip(KINDS, kinds, strict=True) if n > 0],
        "stats": [("us_tokens", tokens(total.total), ""), ("us_fresh", tokens(total.fresh), ""), ("us_read", tokens(total.read), ""),
                  ("us_written", tokens(total.written), ""), ("us_output", tokens(total.output), ""),
                  ("us_hit", percent(total.read, total.fresh + total.read + total.written, lang) if total.hit is not None else "—", "us_hit_help"),
                  ("us_saved", ("−" if total.saved < 0 else "") + money(abs(total.saved), lang), "us_saved_help")],
        "models": models, "unpriced": ", ".join(model_name(m) for m in data["no_price"]),
        "out": [{"model": model, "name": model_name(model)} for model in data["all_out"]],
        "prices": _prices(data, t, lang, short),
    }


def _prices(data: dict, t: dict[str, str], lang: str, short: Any) -> list[dict]:
    """The models he has used and what each costs. The ones with no price go first: they are the ones to look at."""
    def number(value: float | None) -> str:
        text = "" if value is None else f"{value:.10g}"
        return text.replace(".", ",") if lang == "es" else text

    rows = []
    today = dt.date.today().isoformat()
    for model in dict.fromkeys([*data["used"], *data["own"]]):
        mine, public = data["own"].get(model), usage_prices.public(model, today)
        rate = mine or public and public.rate
        day = dt.date.fromisoformat(public.checked) if public else None
        rows.append({
            "model": model, "mine": bool(mine), "known": bool(rate), "public": bool(public),
            "numbers": [number(n) for n in ((rate.input, rate.read, rate.written, rate.output) if rate else (None,) * 4)],
            "source": public.source if public and not mine else "", "maker": public.source.split("/")[2] if public else "",
            "day": f"{short(day)} {day.year}" if day else "",
            "over": t["us_price_over"].format(n=human(public.over), input=money(public.long.input, lang), output=money(public.long.output, lang))
            if public and public.long and not mine else ""})
    return sorted(rows, key=lambda row: (row["known"], not row["mine"]))
