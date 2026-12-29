"""HF-21. Read-only projections of existing pilot tasks, helpers and chat versions."""


def _conversation(kind, status, request, result):
    messages = [{"role": "user", "text": request}] if request else []
    if result:
        messages.append({"role": "assistant", "text": result})
    report = "pending" if status in ("queued", "working", "waiting") else "none"
    return {
        "kind": kind, "execution": "running" if status == "working" else status,
        "report": "available" if result else report, "messages": messages,
    }


def worker_lineage(status, request, summary):
    # The queued release notes have a brief, but nobody has reported yet.
    return _conversation("worker", status, request, "" if status == "queued" else summary)


def _helper(helper):
    status = {"running": "working", "completed": "done"}.get(helper["status"], helper["status"])
    if status == "working" and helper["asks"]:
        status = "waiting"
    prompt, result = helper["prompt"], helper["result"]
    return {
        "id": helper["id"], "title": helper["title"] or prompt[:80] or helper["id"],
        "agent": "", "model": "", "status": status, "request": prompt, "summary": result,
        "decision": "", "pull": None, "added": 0, "removed": 0,
        "lineage": _conversation("helper", status, prompt, result),
    }


def _version(ident, branch, selected, model):
    # Only the selected version exposes the same bounded history as the chat.
    # A chat answer is neither a separate worker report nor a terminal state.
    messages = []
    note = ""
    if selected:
        messages = [{"role": m["role"], "text": m["content"]}
                    for m in branch.recent() if m["content"]]
        if branch.action == "handoff":
            note = branch.added[0]["content"]
    status = "working" if branch.busy else "stopped" if branch.stopped else "idle"
    return {
        "id": f"version-{ident}", "title": f"{branch.action.title()} {ident}",
        "agent": branch.agent, "model": model, "status": status, "request": note, "summary": "",
        "decision": "", "pull": None, "added": 0, "removed": 0,
        "lineage": {
            "kind": branch.action, "execution": "running" if branch.busy else status,
            "report": "none", "messages": messages,
            "from": branch.source_owner, "to": branch.owner, "branch": ident,
        },
    }


def relations(branches, selected, models):
    """Read under the same turn lock as the active helper list and branch selector."""
    helpers = [_helper(h) for h in branches[selected].helpers.values()]
    versions = [_version(ident, branch, ident == selected, models[branch.agent])
                for ident, branch in branches.items() if ident != "main"]
    return helpers + versions
