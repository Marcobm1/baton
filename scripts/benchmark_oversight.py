"""Run python -m scripts.benchmark_oversight. Synthetic scenarios, no agent or network."""
import os
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from baton.oversight import snapshot
from baton.task_store import Task, TaskStore

# Scenario, needs investigation, seconds since start, steps, seconds since log update.
# The hidden scenario outcome is not available to the detector.
CASES = (
    ("healthy-build", False, 120, ["build"], None),
    ("long-build-with-output", False, 1800, ["build"], 30),
    ("quiet-compiler", False, 1200, ["compile"], None),
    ("normal-poll", False, 90, ["poll"]*5, 5),
    ("separate-files", False, 300, ["check a", "check b", "check c", "check d"], 2),
    ("resolved-retry", False, 700, ["retry"]*3 + ["success"], 2),
    ("silent-crash", True, 900, ["build"], None),
    ("stalled-stream", True, 1900, ["stream"], 750),
    ("retry-loop", True, 80, ["retry"]*8, 5),
    ("repeated-command", True, 90, ["open"]*4, 10),
    ("alternating-loop", True, 80, ["read", "write"]*6, 2),
    ("numbered-retry", True, 100, [f"attempt {i}" for i in range(10)], 1),
)


def evaluate():
    now = 2_000_000_000
    with TemporaryDirectory() as folder:
        store = TaskStore(Path(folder))
        store.save_many([
            Task(name, "demo/repo", name, "", "codex", "local", now-age,
                 status="running", steps=steps, started_at=now-age)
            for name, _, age, steps, _ in CASES
        ])
        for name, _, _, _, age in CASES:
            if age is not None:
                path = store.log_path(name)
                path.touch()
                os.utime(path, (now-age, now-age))
        flagged = {s["id"] for s in snapshot(store, now)["signals"]}
    counts = Counter()
    for name, expected, *_ in CASES:
        actual = name in flagged
        counts[("T" if actual == expected else "F") + ("P" if actual else "N")] += 1
    return dict(counts)


if __name__ == "__main__":
    print(evaluate())
