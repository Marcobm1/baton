"""On-demand diagnostics. Never launch, retry, stop, or persist work."""
from itertools import groupby
from statistics import median

from . import task_card

WEEK = 7 * 86400


def repeated(steps):
    """Count the longest consecutive run, ignoring timestamps, not the payload."""
    messages = (task_card.step_text(s).strip() for s in steps)
    return max((sum(1 for _ in group) for key, group in groupby(messages) if key), default=0)


def scope_review(details, diff):
    """Compare explicit file or directory declarations with the captured Git sample."""
    allowed = set()
    for line in details.splitlines():
        if not line.startswith("Huo paths:"):
            continue
        for item in line.removeprefix("Huo paths:").split(","):
            path = item.strip()
            if (not path or path.startswith("/") or any(c in path for c in "*?[]\\:")
                    or any(p in {"", ".", ".."} for p in path.removesuffix("/").split("/"))):
                return {"invalid": True}
            allowed.add(path)
    if not allowed:
        return None
    paths = [entry["path"] for entry in (diff or {}).get("paths", []) if entry.get("path")]
    outside = [path for path in paths if not any(
        path.startswith(rule) if rule.endswith("/") else path == rule for rule in allowed)]
    return {"invalid": False, "outside": outside, "checked": len(paths),
            "partial": not paths or len(paths) != diff.get("files")}


def trace(task, structured, pr_state):
    files = (task.diff_stat or {}).get("files")
    changes = (structured or {}).get("changes", "").strip().casefold().rstrip(".")
    denies_changes = changes in {"none", "no changes", "sin cambios", "ninguno", "ningún cambio"}
    return {
        "scope": scope_review(task.details, task.diff_stat),
        "files": files,
        "mismatch": bool(files and (task.status == "no-changes" or denies_changes)),
        "checks": (pr_state or {}).get("checks_state", "unavailable"),
        "reported": bool((structured or {}).get("checks")),
        "repeat": repeated(task.steps),
        "untimed": sum(not task_card._STEP_TIME.match(s) for s in task.steps),
        "invalid_order": any(a > b for a, b in (
            (task.created_at, task.started_at), (task.started_at, task.finished_at),
            (task.created_at, task.finished_at)) if a is not None and b is not None),
    }


def snapshot(store, now):
    completed, running = store.inspection_rows(now - 2*WEEK, now)
    weeks = []
    for current in (True, False):
        group = [r for r in completed if (r["finished_at"] >= now-WEEK) == current]
        times = [r["finished_at"] - r["started_at"] for r in group
                 if r["started_at"] and r["finished_at"] >= r["started_at"]]
        weeks.append(dict(done=sum(r["status"] == "done" for r in group),
                          failed=sum(r["status"] == "failed" for r in group),
                          unchanged=sum(r["status"] == "no-changes" for r in group),
                          duration=task_card.short_duration(median(times)) if times else None,
                          timed=len(times)))
    signals = []
    for task in running:
        activity = task_card.last_activity(task, store.log_mtime(task.id), now)
        idle = now-activity if activity is not None else None
        repeat = repeated(task.steps[-20:])
        if idle is None or idle > task_card.STALE_AFTER or repeat >= 4:
            signals.append(dict(id=task.id, title=task.title, repeat=repeat,
                                idle=task_card.short_duration(max(0, idle)) if idle is not None else None))
    return dict(weeks=weeks, signals=signals, running=len(running), now=now)
