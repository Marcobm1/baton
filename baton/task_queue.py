"""Manual ordering of a snapshot of the local queue."""
import hashlib
import heapq
import json

from .task_store import Task, queue_key


class StaleQueue(ValueError):
    pass


def ordered_queue(tasks) -> list[Task]:
    """Choose the highest-ranked ready row, respecting queued predecessors."""
    rows = {t.id: t for t in tasks if t.where == "local" and t.status == "queued"}
    children = {}
    waiting = {}
    ready = []
    for task in rows.values():
        parents = rows.keys() & task.predecessor_runs
        waiting[task.id] = len(parents)
        if not parents:
            heapq.heappush(ready, (queue_key(task), task.id))
        for parent in parents:
            children.setdefault(parent, []).append(task.id)
    result = []
    while ready:
        task = rows[heapq.heappop(ready)[1]]
        result.append(task)
        for child in children.get(task.id, ()):
            waiting[child] -= 1
            if not waiting[child]:
                heapq.heappush(ready, (queue_key(rows[child]), child))
    # Keep even malformed legacy cycles visible so the owner can cancel them.
    if len(result) < len(rows):
        result.extend(sorted((rows[i] for i, count in waiting.items() if count), key=queue_key))
    return result


def queue_version(queue):
    state = [(t.id, t.priority, t.queue_rank, t.predecessor_runs) for t in queue]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()


def move_tasks(queue, selected, action, target):
    """Move the selection and its descendants as a stable block."""
    moving = set(selected)
    for task in queue:  # parents already precede children
        if moving.intersection(task.predecessor_runs):
            moving.add(task.id)
    block = [t for t in queue if t.id in moving]
    rest = [t for t in queue if t.id not in moving]
    if not rest:
        return []
    if action in ("up", "down"):
        source = next(i for i, t in enumerate(queue) if t.id in selected)
        neighbours = reversed(queue[:source]) if action == "up" else iter(queue[source + 1:])
        target = next((t.id for t in neighbours if t.id not in moving), "")
        if not target:
            return []
        action = "before" if action == "up" else "after"
    if action in ("top", "bottom"):
        index = 0 if action == "top" else len(rest)
        priority = rest[0 if action == "top" else -1].priority
    else:
        if target in moving:
            raise ValueError("A chain cannot be dropped onto itself.")
        anchor = next((i for i, t in enumerate(rest) if t.id == target), None)
        if anchor is None:
            raise ValueError("Choose a queued destination.")
        priority = rest[anchor].priority
        index = anchor + (action == "after")
    later = {t.id for t in rest[index:]}
    if any(later.intersection(t.predecessor_runs) for t in block):
        raise ValueError("A task must stay after its predecessors.")
    order = rest[:index] + block + rest[index:]
    if order == queue:
        return []
    before = {t.id: (t.priority, t.queue_rank) for t in queue}
    for task in block:
        task.priority = priority
    for rank, task in enumerate(order):
        task.queue_rank = rank
    if ordered_queue(order) != order:
        raise ValueError("This position conflicts with a chain's priority. Change its priority first.")
    return [t for t in order if before[t.id] != (t.priority, t.queue_rank)]
