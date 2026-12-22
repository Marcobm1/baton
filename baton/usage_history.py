"""HX-73: Huo's own history of tokens, and what /quotas and `baton usage` say from it.

`usage.py` reads the logs and gives answers; here they are kept in `usage_hours`, one row per hour,
agent, model and size of the prompt, so months stay after the CLIs delete their logs.

Nothing is counted twice. Each answer has a key, and the ones of the last `KNOWN_DAYS` are kept one by
one (`usage_answers`): one that arrives again only adds what it grew. Older ones are forgotten, so from
the first complete reading on, an answer older than that is taken as already counted: it can only be a
copy (a conversation taken up again, a log that was moved), as whatever is new was written since the
last reading.
"""

from __future__ import annotations

import datetime as dt
import functools
import sqlite3
import time
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

from . import db, usage_prices

if TYPE_CHECKING:
    from .usage import Answer

AGENTS = ("claude-code", "codex", "opencode", "gemini", "local")     # their order in the chart, and their colours
PERIODS = {"24h": 1, "7": 7, "30": 30, "90": 90, "all": 0}
KNOWN_DAYS = 40
_READ_AT = "usage_read_at"        # when the last complete reading began
_OUT = "usage_left_out"           # the models he leaves out of the totals, one per line
_KINDS = ("fresh", "read", "written", "written_long", "output")


# ---------------------------------------------------------------- writing

def files(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    return {row["path"]: row for row in conn.execute("SELECT * FROM usage_files")}


def _meta(conn: sqlite3.Connection, key: str) -> str:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else ""


def floor(conn: sqlite3.Connection, keep_days: int | None, now: float) -> int:
    """The hour from which an answer counts: what is kept, and what is not surely counted already."""
    read_at = _meta(conn, _READ_AT)
    return int(max(now - keep_days * 86400 if keep_days else 0,
                   float(read_at) - KNOWN_DAYS * 86400 if read_at else 0) // 3600)


def add(conn: sqlite3.Connection, answers: Iterable["Answer"], since: int) -> int:
    """Put answers in the history, inside the caller's transaction. Returns how many were new."""
    def grown(a: tuple, b: tuple) -> tuple:
        # Two lines of one answer: the hour it began, its last known model, and the most of each kind.
        return (a[0], min(a[1], b[1]), b[2], b[3] if b[3] != "?" else a[3], *map(max, a[4:], b[4:]))

    fresh: dict[int, tuple] = {}
    for one in answers:
        if one.hour >= since and any(one[5:]):
            fresh[one.key] = grown(fresh[one.key], one) if one.key in fresh else tuple(one)
    keys, known = list(fresh), {}
    for i in range(0, len(keys), 500):
        some = keys[i:i + 500]
        known.update({row[0]: tuple(row) for row in conn.execute(
            f"SELECT * FROM usage_answers WHERE key IN ({','.join('?' * len(some))})", some)})
    moved: dict[tuple, list[int]] = defaultdict(lambda: [0] * 6)

    def move(one: tuple, sign: int) -> None:
        row = moved[one[1:5]]
        for i, n in enumerate((*one[5:], 1)):
            row[i] += sign * n

    changed = []
    for key, one in fresh.items():
        before = known.get(key)
        if before:
            one = grown(before, one)
            if one == before:
                continue
            move(before, -1)
        move(one, 1)
        changed.append(one)
    conn.executemany(f"INSERT OR REPLACE INTO usage_answers VALUES ({','.join('?' * 10)})", changed)
    conn.executemany(
        f"INSERT INTO usage_hours VALUES ({','.join('?' * 10)}) ON CONFLICT(hour, agent, model, prompt) DO UPDATE SET "
        + ", ".join(f"{kind} = {kind} + excluded.{kind}" for kind in (*_KINDS, "answers")),
        [(*where, *row) for where, row in moved.items() if any(row)])
    if known:       # an answer that changed its hour or its model may leave an empty row
        conn.execute("DELETE FROM usage_hours WHERE answers <= 0")
    return len(fresh) - len(known)


def remember(conn: sqlite3.Connection, *row: Any) -> None:
    conn.execute("INSERT OR REPLACE INTO usage_files VALUES (?, ?, ?, ?, ?, ?)", row)


def settle(conn: sqlite3.Connection, seen: set[str], keep_days: int | None, now: float, *, whole: bool) -> None:
    """After a reading: forget the logs that are gone and what is older than he keeps."""
    conn.executemany("DELETE FROM usage_files WHERE path = ?", [(path,) for path in files(conn) if path not in seen])
    if keep_days:
        conn.execute("DELETE FROM usage_hours WHERE hour < ?", (int((now - keep_days * 86400) // 3600),))
    if whole:       # with one log unread nothing is taken as counted yet: the next reading may bring it
        db._meta_set(conn, _READ_AT, str(now))
        conn.execute("DELETE FROM usage_answers WHERE hour < ?", (int((now - KNOWN_DAYS * 86400) // 3600),))


# ---------------------------------------------------------------- his choices

def own_prices(conn: sqlite3.Connection) -> dict[str, usage_prices.Rate]:
    return {row["model"]: usage_prices.Rate(row["input"], row["output"], row["read"], row["written"])
            for row in conn.execute("SELECT * FROM usage_prices")}


def set_price(data_dir: Path, model: str, rate: usage_prices.Rate | None) -> None:
    """His own price of a model, or None to go back to the public one."""
    with db.connect(data_dir) as conn:
        if rate is None:
            conn.execute("DELETE FROM usage_prices WHERE model = ?", (model,))
        else:
            conn.execute("INSERT OR REPLACE INTO usage_prices VALUES (?, ?, ?, ?, ?, ?)",
                         (model, rate.input, rate.read, rate.written, rate.output, time.time()))


def left_out(conn: sqlite3.Connection) -> set[str]:
    return set(filter(None, _meta(conn, _OUT).split("\n")))


def leave_out(data_dir: Path, model: str, out: bool) -> None:
    with db.connect(data_dir) as conn:
        kept = left_out(conn)
        (kept.add if out else kept.discard)(model)
        db._meta_set(conn, _OUT, "\n".join(sorted(kept)))


def known_model(data_dir: Path, model: str) -> bool:
    with db.connect(data_dir) as conn:
        return bool(conn.execute("SELECT 1 FROM usage_hours WHERE model = ? LIMIT 1", (model,)).fetchone())


# ---------------------------------------------------------------- reading

class Sum:
    """Tokens and money of some rows."""
    __slots__ = (*_KINDS, "answers", "costs", "saved", "unpriced")

    def __init__(self) -> None:
        self.fresh = self.read = self.written = self.written_long = self.output = self.answers = self.unpriced = 0
        self.costs = (0.0,) * 4         # new input, from the cache, to the cache, output
        self.saved = 0.0

    @property
    def total(self) -> int:
        return self.fresh + self.read + self.written + self.output

    @property
    def cost(self) -> float:
        return sum(self.costs)

    @property
    def hit(self) -> float | None:
        """How much of what was read came from the cache (0 to 1)."""
        asked = self.fresh + self.read + self.written
        return self.read / asked if asked else None

    def add(self, row: list[int], rate: usage_prices.Rate | None) -> None:
        fresh, read, written, long, output, answers = row
        self.fresh += fresh
        self.read += read
        self.written += written
        self.written_long += long
        self.output += output
        self.answers += answers
        if rate is None:
            self.unpriced += fresh + read + written + output
        else:
            self.costs = tuple(a + b for a, b in zip(self.costs, rate.parts(*row[:5]), strict=True))
            self.saved += rate.saved(read, written, long)

    def json(self) -> dict:
        return {"new_input": self.fresh, "cache_read": self.read, "cache_write": self.written, "output": self.output,
                "tokens": self.total, "answers": self.answers, "cost_usd": round(self.cost, 4),
                "cache_saved_usd": round(self.saved, 4), "tokens_without_price": self.unpriced}


_FREE = usage_prices.Rate(0, 0, 0, 0)       # a model of this computer: no API sells it


def _span(first: int, days: int, now: float) -> tuple[str, list[Any], Any]:
    """The columns of the chart: their unit, where each begins, and the one an hour falls in."""
    if days == 1:
        last = int(now // 3600)
        return "hour", list(range(last - 23, last + 1)), lambda hour: hour

    @functools.cache
    def day(hour: int) -> dt.date:
        return dt.datetime.fromtimestamp(hour * 3600).date()

    today = dt.datetime.fromtimestamp(now).date()
    start = today - dt.timedelta(days=days - 1) if days else min(day(first), today - dt.timedelta(days=6))
    long = (today - start).days
    if long < 93:
        return "day", [start + dt.timedelta(days=i) for i in range(long + 1)], day
    if long < 740:
        start -= dt.timedelta(days=start.weekday())
        return ("week", [start + dt.timedelta(days=i) for i in range(0, (today - start).days + 1, 7)],
                functools.cache(lambda hour: day(hour) - dt.timedelta(days=day(hour).weekday())))
    months = [start.replace(day=1)]
    while (after := (months[-1] + dt.timedelta(days=32)).replace(day=1)) <= today:
        months.append(after)
    return "month", months, lambda hour: day(hour).replace(day=1)


def view(data_dir: Path, days: int = 7, *, agents: Iterable[str] = (), models: Iterable[str] = (),
         now: float | None = None) -> dict:
    """What was spent in the last `days` (1: the last 24 hours; 0: everything kept), in one pass.

    `agents` and `models` leave only those; the models he leaves out are apart, in `out`."""
    now = time.time() if now is None else now
    agents, models = set(agents), set(models)
    with db.connect(data_dir) as conn:
        first = conn.execute("SELECT MIN(hour) FROM usage_hours").fetchone()[0]
        own, out, read_at = own_prices(conn), left_out(conn), _meta(conn, _READ_AT)
        unit, starts, column = _span(first or int(now // 3600), days, now)
        edge = starts[0] if unit == "hour" else int(dt.datetime.combine(starts[0], dt.time()).timestamp() // 3600)
        rows = conn.execute("SELECT * FROM usage_hours WHERE hour >= ? AND hour <= ?", (edge, int(now // 3600))).fetchall()
        # Everything he has used, for the table of prices: the most used first.
        used = [r[0] for r in conn.execute("SELECT model FROM usage_hours WHERE agent != 'local' GROUP BY model "
                                           "ORDER BY SUM(fresh + read + written + output) DESC")]
    rates: dict[tuple, usage_prices.Rate | None] = {}

    def rate(hour: int, agent: str, model: str, prompt: int) -> usage_prices.Rate | None:
        key = (hour // 24, agent, model, prompt)
        if key not in rates:
            public = None if agent == "local" else usage_prices.public(
                model, dt.datetime.fromtimestamp(hour * 3600, dt.UTC).date().isoformat())
            rates[key] = own.get(model) or (_FREE if agent == "local" else public and public.at(prompt))
        return rates[key]

    # A year has tens of thousands of rows: first together what goes in the same place at the same price.
    groups: dict[tuple, list[int]] = {}
    choices: dict[str, set[str]] = defaultdict(set)
    for hour, agent, model, prompt, *numbers in rows:
        choices[agent].add(model)
        if agents and agent not in agents or models and model not in models:
            continue
        key = (column(hour), agent, model, rate(hour, agent, model, prompt))
        group = groups.get(key)
        groups[key] = [a + b for a, b in zip(group, numbers, strict=True)] if group else numbers
    total = Sum()
    by_agent, by_model, apart, bars = (defaultdict(Sum) for _ in range(4))
    for (start, agent, model, price), numbers in groups.items():
        if model in out:
            apart[(agent, model)].add(numbers, price)
            continue
        for one in (total, by_agent[agent], by_model[(agent, model)], bars[(start, agent)]):
            one.add(numbers, price)
    return {
        "days": days, "unit": unit, "first": first, "read_at": float(read_at) if read_at else None, "total": total,
        "agents": [(agent, by_agent[agent]) for agent in AGENTS if agent in by_agent],
        "models": sorted(by_model.items(), key=lambda kv: -kv[1].total),
        "bars": [(start, {agent: bars[(start, agent)] for agent in AGENTS if (start, agent) in bars}) for start in starts],
        "out": sorted(apart.items(), key=lambda kv: -kv[1].total), "all_out": sorted(out),
        "no_price": sorted({model for (_, model), one in by_model.items() if one.unpriced}),
        "choices": {agent: sorted(choices[agent]) for agent in AGENTS if agent in choices}, "used": used, "own": own,
    }


def as_json(data: dict) -> dict:
    """`baton usage --json`: the totals, each model, and each day or hour."""
    label = (lambda at: dt.datetime.fromtimestamp(at * 3600).astimezone().isoformat()) if data["unit"] == "hour" else str
    return {
        "days": data["days"], "unit": data["unit"], "from": label(data["bars"][0][0]), "to": label(data["bars"][-1][0]),
        "note": "cost_usd is an estimate of what these tokens would cost by API; a subscription is paid instead.",
        "total": data["total"].json(), "models_without_price": data["no_price"], "models_left_out": data["all_out"],
        "models": [{"agent": agent, "model": model, **one.json()} for (agent, model), one in data["models"]],
        "periods": [{"start": label(start), "agents": {agent: one.json() for agent, one in parts.items()}}
                    for start, parts in data["bars"] if parts],
    }
