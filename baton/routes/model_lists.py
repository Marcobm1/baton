"""HX-74: the models of an agent as a list shows them: his favourites apart at the top, none of the hidden ones."""

from __future__ import annotations

from typing import Any

from .. import new_models
from ..agents import AGENTS
from ..task_models import opencode_groups, readable_model_name
from .deps import AppContext


def groups(ctx: AppContext, agent: str, *keep: str, families: set[str] | None = None) -> dict[str, Any]:
    """The models of `agent` for the chat's list: {"groups", "labels", "efforts", "fav", "fast", "new"},
    favourites apart at the top. OpenCode's go by who serves them, as it bills them."""
    kept, fast = ctx.agent_prefs["models"].get(agent) or {}, []
    if agent == "opencode":
        shown = ctx.offered_opencode(*keep)
        rest, labels, efforts = opencode_groups(shown, ctx.t, active_families=families), {m: readable_model_name(m) for m in shown}, None
    else:
        found = ctx.offered(agent, *keep)
        shown, fast = list(found), [m for m, v in found.items() if v.get("fast")]
        rest = [{"provider": agent, "label": AGENTS[agent], "included": False, "payg": False, "models": shown}] if shown else []
        labels = {m: readable_model_name(m, v.get("label", "")) for m, v in found.items()}
        efforts = {m: list(v.get("efforts") or []) for m, v in found.items()}
    fav = [m for m in shown if m in kept.get("fav", ())]
    out = [{**g, "models": [m for m in g["models"] if m not in fav]} for g in rest]
    if fav:
        homes = {m: g for g in rest for m in g["models"]}
        out = [{"provider": "fav", "label": ctx.t["agm_favourites"], "included": False, "payg": False, "models": fav, "fav": True,
                "homes": {m: _tab(homes[m]) for m in fav if m in homes}}, *(g for g in out if g["models"])]
    for g in out:
        g["tab"] = "fav" if g.get("fav") else _tab(g)
        g["tab_label"] = g["label"] if g["included"] or g["payg"] else ctx.t["ag_other_providers"]
    # One he added by hand is not one the agent has begun to offer.
    new = new_models.fresh(ctx.settings.data_dir, agent, [m for m in shown if m not in kept.get("own", ())])
    return {"groups": out, "labels": labels, "efforts": efforts, "fav": fav, "fast": fast, "new": sorted(new)}


def _tab(group: dict[str, Any]) -> str:
    return "go" if group["included"] else "payg" if group["payg"] else "other"
