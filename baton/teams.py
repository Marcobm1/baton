"""HX-05: teams he saves, and what a mandate would take before he approves it.

A saved team is a shortcut for filling the mandate form of an objective: who works and with
which model, who may lead, and the limits. It grants nothing. Choosing one only writes in the
fields; the plan, the capabilities and the approval box are read and ticked each time, and the
server checks every value again (`orchestration.approve_mandate`).

The preview is arithmetic over the limits on the form (the most it could take) and, apart, the
medians of what the same agent and model did before (`run_record`). A share of a window is a
measured share, never turned into a balance; what is left is the provider's own last reading.
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from pathlib import Path
from typing import Any

from . import db, run_record
from .agents import AGENTS
from .task_card import short_duration

MAX_TEAMS = 20
MAX_NAME = 60
MAX_MODEL = 120
ENOUGH = 5              # runs behind a median before it is shown
LIMITS = {"max_attempts": (1, 5), "max_concurrent": (1, 4), "max_turns": (1, 200), "max_minutes": (1, 240), "hours": (1, 72)}
SWITCHES = ("review_each_attempt", "allow_replanning")


class TeamError(ValueError):
    """A team that cannot be saved; the text is a key of the page's strings."""


def clean(raw: Any, providers: tuple[str, ...]) -> dict[str, Any]:
    """The parts of a team, checked one by one; anything else in `raw` is left out."""
    if not isinstance(raw, dict):
        raise TeamError("mt_err_team")
    worker, model, leads = raw.get("worker"), raw.get("worker_model") or "", raw.get("leads") or []
    if worker not in providers or not isinstance(model, str) or len(model) > MAX_MODEL or not isinstance(leads, list):
        raise TeamError("mt_err_team")
    out: dict[str, Any] = {"worker": worker, "worker_model": model.strip(), "leads": [p for p in providers if p in leads]}
    for name, (low, high) in LIMITS.items():
        value = raw.get(name)
        if type(value) is not int or not low <= value <= high:
            raise TeamError("mt_err_team")
        out[name] = value
    out.update({name: raw.get(name) is True for name in SWITCHES})
    return out


def saved(data_dir: Path) -> list[dict[str, Any]]:
    with db.connect(data_dir) as conn:
        rows = conn.execute("SELECT id, name, team FROM saved_teams ORDER BY name COLLATE NOCASE").fetchall()
    return [{"id": r["id"], "name": r["name"], **json.loads(r["team"])} for r in rows]


def save(data_dir: Path, name: Any, raw: Any, providers: tuple[str, ...]) -> dict[str, Any]:
    """Save a team; the same name (whatever its case) replaces the one there was."""
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not name or len(name) > MAX_NAME:
        raise TeamError("mt_err_name")
    team = clean(raw, providers)
    with db.connect(data_dir) as conn:
        names = {r["name"].casefold(): r["id"] for r in conn.execute("SELECT id, name FROM saved_teams")}
        old = names.get(name.casefold())
        if old is None and len(names) >= MAX_TEAMS:
            raise TeamError("mt_err_many")
        if old is None:
            old = conn.execute("INSERT INTO saved_teams (name, team, updated_at) VALUES (?, ?, ?)",
                               (name, json.dumps(team), time.time())).lastrowid
        else:
            conn.execute("UPDATE saved_teams SET name = ?, team = ?, updated_at = ? WHERE id = ?",
                         (name, json.dumps(team), time.time(), old))
    return {"id": old, "name": name, **team}


def forget(data_dir: Path, team_id: int) -> bool:
    with db.connect(data_dir) as conn:
        return conn.execute("DELETE FROM saved_teams WHERE id = ?", (team_id,)).rowcount > 0


# ------------------------------------------------------------------ before he approves

def rounds(layers: list[int], at_once: int) -> int:
    """How many turns of work follow each other: in each step of the plan, as many at the same
    time as allowed."""
    return sum(math.ceil(n / at_once) for n in Counter(layers).values())


def preview(plan_layers: list[int], team: dict[str, Any], t: dict[str, str], *, past: list[dict[str, Any]],
            quota: dict[str, Any] | None, missing: str = "") -> list[dict[str, str]]:
    """Lines of text for the form: {"text", "kind"}, kind "warn" for what stops or may stop it."""
    n, name = len(plan_layers), AGENTS.get(team["worker"], team["worker"])
    lines = []

    def say(key: str, kind: str = "", **values: Any) -> None:
        lines.append({"text": t[key].format(**values), "kind": kind})
    if missing:
        say("mt_missing", "warn", agent=name, why=missing)
    after = rounds(plan_layers, team["max_concurrent"])
    most = after * team["max_minutes"] * team["max_attempts"]
    say("mt_most", n=n * team["max_attempts"], time=short_duration(most * 60), minutes=team["max_minutes"])
    if most > team["hours"] * 60:
        say("mt_expires", "warn", hours=team["hours"])
    found = next((r for r in past if r["agent"] == team["worker"] and r["model"] == team["worker_model"]), None)
    if found and found["run_n"] >= ENOUGH and found["run_s"]:
        say("mt_usual", time=short_duration(found["run_s"] * after), one=short_duration(found["run_s"]), n=found["run_n"])
    else:
        say("mt_no_past", agent=name)
    if found and found["quota_5h_n"] >= ENOUGH and found["quota_5h"] is not None:
        share = found["quota_5h"]
        say("mt_share", one=_pct(share), all=_pct(share * n), n=found["quota_5h_n"])
    if quota:
        say("mt_left", "warn" if quota["state"] != "ok" else "", agent=name, text=quota["text"])
    return lines


def _pct(value: float) -> str:
    return str(round(value)) if value >= 1 else "<1"


def past(data_dir: Path) -> list[dict[str, Any]]:
    return run_record.by_agent(data_dir)
