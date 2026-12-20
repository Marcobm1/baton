"""AO-09: places per agent or model.

A small table on /machines: agent, optional model pattern, places. A queued task
whose pool is full waits, as it does for a busy repository; tasks of other agents
or models go ahead. Every local task counts, orchestration attempts too (they are
queue tasks). No rows, no change: only `BATON_MAX_PARALLEL` and one task per
repository apply.

The model pattern is matched without case, with `*` and `?` (`gpt-6.2-*`), against
the model the task names. A task that names no model (the CLI's own default) only
matches rows with no pattern. A task in several pools waits while any of them is full.

Saved as JSON in the `meta` table, so a restart keeps it and no restart is needed.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Iterable

from . import db
from .agents import AGENTS

KEY = "agent_places"
MAX_ROWS = 20
MAX_PLACES = 20
MODEL_LIMIT = 80

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pool:
    agent: str
    model: str      # "" = every model of the agent
    places: int

    @property
    def label(self) -> str:
        return self.model or AGENTS.get(self.agent, self.agent)


def task_model(task, local_model: str = "") -> str:
    """The model a task runs with: its own, else the local AI's configured one."""
    return task.model or (local_model if task.agent == "local" else "")


def matches(pool: Pool, agent: str, model: str) -> bool:
    if agent != pool.agent:
        return False
    if not pool.model:
        return True
    return bool(model) and fnmatchcase(model.casefold(), pool.model.casefold())


def full(pools: Iterable[Pool], task, running: Iterable, local_model: str = "") -> tuple[Pool, int] | None:
    """The first pool of `task` with no free place, and how many are taken; None = room."""
    pools = list(pools)
    if not pools:
        return None
    running = [(t.agent, task_model(t, local_model)) for t in running if t.id != task.id]
    model = task_model(task, local_model)
    for pool in pools:
        if not matches(pool, task.agent, model):
            continue
        taken = sum(1 for agent, m in running if matches(pool, agent, m))
        if taken >= pool.places:
            return pool, taken
    return None


def view(hit: tuple[Pool, int] | None) -> dict | None:
    """What the queue row shows: "Waiting: 1 of 1 places for gpt-6.2-astra taken"."""
    if hit is None:
        return None
    pool, taken = hit
    return {"label": pool.label, "taken": taken, "places": pool.places}


def _from_json(raw: str) -> list[Pool]:
    pools = []
    for row in json.loads(raw or "[]"):
        agent, model, places = str(row.get("agent", "")), str(row.get("model", "")), int(row.get("places", 0))
        if agent in AGENTS and 1 <= places <= MAX_PLACES:
            pools.append(Pool(agent, model.strip()[:MODEL_LIMIT], places))
    return pools[:MAX_ROWS]


def load(data_dir) -> list[Pool]:
    """The saved rows; an unreadable value counts as no rows (logged)."""
    try:
        return _from_json(db.meta_value(data_dir, KEY, "[]"))
    except Exception as exc:
        _log.warning("Could not read the places per agent (%s)", type(exc).__name__)
        return []


def save(data_dir, pools: list[Pool]) -> None:
    db.set_meta_value(data_dir, KEY, json.dumps(
        [{"agent": p.agent, "model": p.model, "places": p.places} for p in pools]))


def parse(agents: list[str], models: list[str], places: list[str]) -> list[Pool]:
    """The form's rows. A row with no places is removed; anything else wrong raises ValueError."""
    pools: list[Pool] = []
    seen = set()
    for i, agent in enumerate(agents):
        model = (models[i] if i < len(models) else "").strip()
        raw = (places[i] if i < len(places) else "").strip()
        if not raw:
            continue
        if agent not in AGENTS:
            raise ValueError("unknown agent")
        if len(model) > MODEL_LIMIT or any(c.isspace() for c in model):
            raise ValueError("bad model pattern")
        count = int(raw)
        if not 1 <= count <= MAX_PLACES:
            raise ValueError("places out of range")
        key = (agent, model.casefold())
        if key in seen:
            raise ValueError("duplicate row")
        seen.add(key)
        pools.append(Pool(agent, model, count))
    if len(pools) > MAX_ROWS:
        raise ValueError("too many rows")
    return pools
