"""HX-74: what the owner decided about each agent and its models.

An agent he turned off is offered nowhere for new chats and tasks; what is already there goes on.
Of its models: the favourites go first, the hidden ones are not offered (one in use still is, where
it is used), and he can add one by its name when its CLI does not list it yet. And three choices:
what a new chat starts with, what a new task starts with, and the one to go to when an agent has no
quota left. All of it is one JSON value in the `meta` table, so it holds for every device.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import db

KEY = "agent_prefs"
MANAGED = ("claude-code", "codex", "gemini", "opencode")      # the ones with a CLI of their own
OFF = "turned off in Machines"
# The same shapes the lists are read with (`task_models`, `agents.opencode_models`).
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}")
OPENCODE_MODEL = re.compile(r"[\w.\-]+/[\w.:\-/]+", re.ASCII)
CHOICES = ("chat", "task", "fallback")
MARKS = ("fav", "hidden", "own")
MAX_MARKED = 200
_lock = threading.Lock()


def _empty() -> dict[str, Any]:
    return {"off": [], "models": {}, **{key: {} for key in CHOICES}}


def load(data_dir: Path) -> dict[str, Any]:
    """What is kept, each part checked: a broken value is as if it had never been chosen."""
    out = _empty()
    try:
        raw = json.loads(db.meta_value(data_dir, KEY) or "{}")
    except ValueError:
        raw = {}
    if not isinstance(raw, dict):
        return out
    out["off"] = [a for a in MANAGED if a in (raw.get("off") or [])]
    for agent, kept in (raw.get("models") or {}).items():
        if agent in MANAGED and isinstance(kept, dict):
            out["models"][agent] = {mark: [m for m in kept.get(mark) or [] if is_model(agent, m)] for mark in MARKS}
    for key in CHOICES:
        choice = raw.get(key)
        if isinstance(choice, dict) and choice.get("agent") in MANAGED:
            out[key] = {"agent": choice["agent"], "model": str(choice.get("model") or ""), "effort": str(choice.get("effort") or "")}
    return out


def is_model(agent: str, model: Any) -> bool:
    return isinstance(model, str) and bool(
        MODEL.fullmatch(model) and (agent != "opencode" or OPENCODE_MODEL.fullmatch(model)))


def _change(data_dir: Path, change) -> dict[str, Any]:
    with _lock:
        prefs = load(data_dir)
        change(prefs)
        db.set_meta_value(data_dir, KEY, json.dumps(prefs, ensure_ascii=False))
    return prefs


def set_on(data_dir: Path, agent: str, on: bool) -> dict[str, Any]:
    if agent not in MANAGED:
        raise ValueError(agent)
    return _change(data_dir, lambda p: p.update(off=[a for a in MANAGED if (a == agent and not on) or (a != agent and a in p["off"])]))


def mark(data_dir: Path, agent: str, model: str, what: str, on: bool) -> dict[str, Any]:
    """Put a model among the favourites, the hidden or his own ones, or take it out."""
    if agent not in MANAGED or what not in MARKS or not is_model(agent, model):
        raise ValueError(model)

    def change(prefs):
        kept = prefs["models"].setdefault(agent, {m: [] for m in MARKS})
        kept[what] = [m for m in kept[what] if m != model] + ([model] if on else [])
        if len(kept[what]) > MAX_MARKED:
            raise ValueError("too many")
        if what == "fav" and on:                    # a favourite is one he wants to see
            kept["hidden"] = [m for m in kept["hidden"] if m != model]
        if what == "hidden" and on or what == "own" and not on:
            kept["fav"] = [m for m in kept["fav"] if m != model]
        if what == "own":
            kept["hidden"] = [m for m in kept["hidden"] if m != model]
    return _change(data_dir, change)


def choose(data_dir: Path, key: str, agent: str, model: str = "", effort: str = "") -> dict[str, Any]:
    """What a new chat or task starts with, or where to go without quota. No agent: nothing chosen."""
    if key not in CHOICES or agent and (agent not in MANAGED or model and not is_model(agent, model)
                                        or effort and not re.fullmatch("[a-z]{1,12}", effort)):
        raise ValueError(key)
    return _change(data_dir, lambda p: p.update({key: {"agent": agent, "model": model, "effort": effort} if agent else {}}))


def with_own(prefs: dict[str, Any], agent: str, listed: dict[str, dict]) -> dict[str, dict]:
    """The CLI's list and the models he added to it."""
    own = [m for m in (prefs["models"].get(agent) or {}).get("own", ()) if m not in listed]
    return {**listed, **{m: {"label": m, "efforts": [], "own": True} for m in own}} if own else listed


def offered(prefs: dict[str, Any], agent: str, models: Iterable[str], keep: Iterable[str] = ()) -> list[str]:
    """The models a list shows, his favourites first. `keep`: the ones in use there, hidden or not."""
    kept = prefs["models"].get(agent) or {}
    models, keep = list(models), {m for m in keep if m}
    hidden = set(kept.get("hidden", ())) - keep
    first = [m for m in models if m in kept.get("fav", ())]
    shown = first + [m for m in models if m not in hidden and m not in first]
    return shown or models              # all of them hidden: a list with nothing in it is of no use


def fallback_first(prefs: dict[str, Any], ranked: list[dict], *, model: bool = True) -> list[dict]:
    """The agents that can go on, with the one he chose for this at the front. It adds none: one
    that is off, missing or out of quota itself is not in `ranked` and stays out."""
    chosen = prefs["fallback"]
    own = next((r for r in ranked if r["agent"] == chosen.get("agent")), None)
    if own is None:
        return ranked
    own = {**own, "fallback": True, **({"model": chosen["model"], "effort": chosen["effort"]} if model and chosen["model"] else {})}
    return [own, *(r for r in ranked if r["agent"] != own["agent"])]


def start_with(prefs: dict[str, Any], key: str, usable: dict[str, str], spent: Iterable[str] = ()) -> tuple[dict, str]:
    """(what a new chat or task starts with, the agent without quota it stands in for or "").

    {} when he chose nothing or it cannot be used now. The fallback only takes the place of what
    he chose here, never of an agent he picked by hand."""
    chosen, spent = prefs[key], set(spent)
    agent = chosen.get("agent", "")
    if not agent or usable.get(agent, "missing"):
        return {}, ""
    other = prefs["fallback"]
    if agent in spent and other.get("agent") and other["agent"] not in spent and not usable.get(other["agent"], "missing"):
        return other, agent
    return chosen, ""
