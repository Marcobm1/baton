"""Which agent, model and reasoning effort the "New task" form starts with.

Order: the recommendation that came with a drafted task (from STATUS.md),
then what the owner chose for new tasks (HX-74) or, while its agent has no quota
left, the one he chose for that; then the choice of the last local task, then the form's own default (the
first available agent with its CLI default model).
"""


def describe(choice: dict) -> str:
    return " · ".join(x for x in (choice.get("agent"), choice.get("model"), choice.get("effort")) if x)


def last_used(tasks) -> dict:
    local = [t for t in tasks if t.where == "local" and t.agent]
    if not local:
        return {}
    last = max(local, key=lambda t: t.created_at)
    return {"agent": last.agent, "model": last.model, "effort": last.effort}


def last_repo(tasks, allowed) -> str:
    """GN-121: the repository of the newest task that is still on the list `allowed`.

    `tasks` come newest first (`TaskStore.all`) but this does not rely on it."""
    for t in sorted(tasks, key=lambda t: t.created_at, reverse=True):
        if t.repo in allowed:
            return t.repo
    return ""


def last_priority(tasks, priorities) -> str:
    """GN-121: the priority of the newest task, or "normal" when there is none.

    Read from the task itself, so a priority changed later from the queue counts as
    the owner's latest choice; that is the intended trade-off, not a second store."""
    if not tasks:
        return "normal"
    newest = max(tasks, key=lambda t: t.created_at)
    return newest.priority if newest.priority in priorities else "normal"


RECENT_LIMIT = 5


def recent_for_repo(tasks, repo: str, limit: int = RECENT_LIMIT, max_details: int = 5000) -> list[dict]:
    """GN-121: the newest local tasks of `repo` that can be started again as they are.

    One entry per title (the newest), no cloud tasks (they have no agent or model to
    reuse), and none whose details are longer than the form accepts (a follow-up's
    context): cutting them would start a different task than the one shown."""
    seen, out = set(), []
    for t in sorted(tasks, key=lambda t: t.created_at, reverse=True):
        key = t.title.strip().casefold()
        if (t.repo != repo or t.where != "local" or not t.title.strip() or key in seen
                or len(t.details) > max_details):
            continue
        seen.add(key)
        out.append({"id": t.id, "title": t.title, "details": t.details,
                    "agent": t.agent, "model": t.model, "effort": t.effort})
        if len(out) >= limit:
            break
    return out


def _usable(choice: dict, available: dict, catalogs: dict, oc_models: list) -> dict:
    """Keep only what this computer can run right now; {} if the agent itself can't."""
    agent = choice.get("agent", "")
    if not agent or available.get(agent, "missing"):
        return {}
    model, effort = choice.get("model", ""), choice.get("effort", "")
    if agent in ("claude-code", "codex", "gemini"):
        options = catalogs.get(agent) or {}
        if model not in options:
            model, effort = "", ""
        elif effort not in options[model]["efforts"]:
            effort = ""
    elif agent == "opencode":
        effort = ""
        if model not in oc_models:
            model = ""
    else:
        model, effort = "", ""
    return {"agent": agent, "model": model, "effort": effort}


def initial_choice(asked: dict, tasks, available: dict, catalogs: dict, oc_models: list,
                   chosen: tuple[dict, str] = ({}, "")) -> dict:
    """`chosen`: his choice for new tasks and the agent it stands in for (`agent_prefs.start_with`)."""
    result = {"agent": "", "model": "", "effort": "", "source": "", "missing": "", "instead": ""}
    if asked.get("agent"):
        usable = _usable(asked, available, catalogs, oc_models)
        if usable:
            result.update(usable, source="recommended")
            if (usable["model"], usable["effort"]) != (asked.get("model", ""), asked.get("effort", "")):
                result["missing"] = describe(asked)
            return result
        result["missing"] = describe(asked)
    usable = _usable(chosen[0], available, catalogs, oc_models)
    if usable:
        result.update(usable, source="chosen", instead=chosen[1])
        return result
    usable = _usable(last_used(tasks), available, catalogs, oc_models)
    if usable:
        result.update(usable, source="last")
    return result
