"""Huo-owned session settings and the exclusive claim for a manual continuation."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path

from townhall import Participant, SessionConfig, SessionRecord


@dataclass(frozen=True)
class RecoveryPlan:
    config: SessionConfig
    demo: bool
    schedule_name: str
    schedule_id: str
    resolved_workspace: str


class RecoveryStore:
    def __init__(self, path: Path):
        self.path = path
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS huo_session_config (
                          sid TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
                          settings TEXT NOT NULL)""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def remember(self, sid: str, config: SessionConfig, demo: bool, name: str, schedule_id: str):
        workspace = str(Path(config.workspace).resolve()) if config.workspace else ""
        plan = RecoveryPlan(config, demo, name, schedule_id, workspace)
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO huo_session_config VALUES (?, ?)", (sid, json.dumps(asdict(plan))))

    def read(self, record: SessionRecord) -> RecoveryPlan | None:
        if record.status != "interrupted":
            return None
        with closing(self.connect()) as db:
            row = db.execute("SELECT settings FROM huo_session_config WHERE sid=?", (record.id,)).fetchone()
        if not row:
            return None  # Older versions did not keep limits, guest pool or demo mode.
        try:
            data = json.loads(row[0])
            cfg = data.pop("config")
            cfg["participants"] = [Participant(**p) for p in cfg["participants"]]
            plan = RecoveryPlan(SessionConfig(**cfg), **data)
            c = plan.config
            if (not isinstance(plan.demo, bool) or (not plan.demo and not c.isolate_workspace)
                    or c.topic.strip() != record.topic or c.mode != record.mode or c.language != record.language
                    or c.participants != [p for p in record.participants if p.role != "guest"]
                    or c.workspace != record.workspace):
                return None
            if c.workspace and (not Path(c.workspace).is_dir()
                                or str(Path(c.workspace).resolve()) != plan.resolved_workspace):
                return None
            return plan
        except (KeyError, AttributeError, ValueError, TypeError, OSError, RuntimeError):
            return None

    def claim(self, sid: str, interrupted_at: float) -> None:
        with closing(self.connect()) as db, db:
            changed = db.execute(
                """UPDATE sessions SET status='running', finished_at=0, error=''
                   WHERE id=? AND status='interrupted' AND finished_at=?""", (sid, interrupted_at),
            )
            if changed.rowcount != 1:
                raise ValueError("Stale recovery request")
