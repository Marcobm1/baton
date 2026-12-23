"""HX-67: a conversation that follows a pull request.

About once a minute `routes/pull_watch.py` reads the pull requests some conversation follows and compares each
with what that conversation already knows (`news`). What is new goes in it as one card: the checks ended, somebody
wrote or reviewed, it conflicts, it was merged or closed. The agent is told nothing: the card has a button that
prepares a message for him to send.

He can let one conversation write to its agent by itself. Then `for_agent` says what may start it:

- failed checks, conflicts, and what was written by people of that repository. A stranger's words never start an
  agent, nor go in what it is given (`of_the_house`);
- nothing of a pull request from a fork: the log of a check says what its author wants;
- at most `MOST` times each time he turns it on, so two machines cannot answer each other for ever.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import chat_list, db
from .chat_history import plain_words

META = "pull-news"              # the card's line in the conversation; its content is JSON (`card`)
SOON, LATER = 55, 110           # seconds between two looks: while something runs, and at rest
PATIENCE = 600                  # a failure waits this long for the checks still running
MOST = 10                       # messages to the agent by itself, each time he turns it on
MISSES = 5                      # looks in a row GitHub says it is not there
KNOWN = 600                     # comments remembered
SHOWN = 8                       # names of checks, or comments, in one card


# ------------------------------------------------------------------ what is new

def _said(one: dict[str, Any]) -> list[dict[str, Any]]:
    return [*one["talk"], *({**c, "path": f"{t['path']}:{t['line'] or '?'}"} for t in one["threads"] for c in t["said"])]


def _failed(one: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in one["checks"]["items"] if c["state"] == "failed"]


def _names(checks: list[dict[str, Any]]) -> list[str]:
    return list(dict.fromkeys(c["name"] for c in checks))


def _mark(one: dict[str, Any], *more: str) -> str:
    return hashlib.sha256(json.dumps([one["sha"], *more]).encode()).hexdigest()[:16]


def _result(one: dict[str, Any], hurry: bool = False) -> tuple[str, str]:
    """(running, failed, passed or nothing; which result it is). The same commit that fails again is another."""
    states, bad = {c["state"] for c in one["checks"]["items"]}, _failed(one)
    if "pending" in states and not (bad and hurry):
        return "running", ""
    if bad:
        return "failed", _mark(one, *sorted(f"{c['group']}/{c['name']} {c['to']}" for c in bad))
    return ("passed", _mark(one)) if "passed" in states and "waits" not in states else ("", "")


def counts(one: dict[str, Any]) -> dict[str, int]:
    states = [c["state"] for c in one["checks"]["items"]]
    return {name: states.count(name) for name in ("failed", "pending", "passed")}


def baseline(one: dict[str, Any], now: float) -> dict[str, Any]:
    """What a conversation knows when it starts to follow: all there is, so none of it is news."""
    kind, mark = _result(one)
    return {"since": datetime.fromtimestamp(now - 86400, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "known": [c["id"] for c in _said(one)][-KNOWN:],
            "result": mark if kind in ("failed", "passed") else "", "passing": "", "bad_at": 0, "conflicts": one["conflicts"], "owed": False, "misses": 0,
            **_shown(one)}


def _shown(one: dict[str, Any]) -> dict[str, Any]:
    return {"title": one["title"], "url": one["url"], "state": one["state"], "fork": one["fork"], "counts": counts(one), "conflicting": one["conflicts"]}


def news(seen: dict[str, Any], one: dict[str, Any], now: float) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(what the conversation knows from now on, what is new for it)."""
    seen, out = {**seen, **_shown(one), "misses": 0}, []
    bad = _failed(one)
    seen["bad_at"] = (seen["bad_at"] or now) if bad else 0
    kind, mark = _result(one, hurry=bool(bad) and now - seen["bad_at"] >= PATIENCE)
    if kind == "failed" and mark != seen["result"]:
        out.append({"kind": "failed", "names": _names(bad)[:SHOWN], "n": len(bad)})
        seen["result"] = mark
    elif kind == "passed" and mark != seen["result"] and mark == seen["passing"]:
        # Seen green twice: a second workflow can start just after the first one ends.
        out.append({"kind": "passed", "n": counts(one)["passed"]})
        seen["result"] = mark
    seen["passing"] = mark if kind == "passed" else ""
    known, fresh = set(seen["known"]), []
    for c in _said(one):
        # One he had never seen can still be old: when another is deleted, an earlier one comes into the answer.
        if c["id"] not in known and c["at"] >= seen["since"]:
            fresh.append(c)
    seen["known"] = [*seen["known"], *(c["id"] for c in fresh)][-KNOWN:]
    others = [c for c in fresh if not c["mine"] and (c["text"] or c.get("verdict") in ("approved", "changes_requested"))]
    out += [{"kind": "said", "who": c["who"], "verdict": c.get("verdict", ""), "path": c.get("path", ""), "url": c["url"], "inside": bool(c["inside"] or one["private"]),
             "text": " ".join(plain_words(c["text"]).split())[:280]} for c in others[-SHOWN:]]
    if len(others) > SHOWN:
        out.append({"kind": "more", "n": len(others) - SHOWN})
    if not one["settling"]:
        if one["conflicts"] and not seen["conflicts"]:
            out.append({"kind": "conflicts"})
        seen["conflicts"] = one["conflicts"]
    if one["state"] in ("merged", "closed"):
        out = [e for e in out if e["kind"] in ("said", "more")] + [{"kind": one["state"], "who": one["merged_by"]}]
    return seen, out


def ended(events: list[dict[str, Any]]) -> bool:
    return any(e["kind"] in ("merged", "closed", "lost") for e in events)


def to_fix(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The part an agent could do something about."""
    return [] if ended(events) else [e for e in events if e["kind"] in ("failed", "conflicts") or e["kind"] == "said" and e["verdict"] != "approved"]


def for_agent(one: dict[str, Any], events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The part that may start the agent without him."""
    return [] if one["fork"] else [e for e in to_fix(events) if e["kind"] != "said" or e["inside"]]


def of_the_house(one: dict[str, Any]) -> dict[str, Any]:
    """Without what people from outside the repository wrote, for a message he does not read before."""
    if one["private"]:
        return one
    inside = lambda c: c["mine"] or c["inside"]  # noqa: E731
    return {**one, "talk": [c for c in one["talk"] if inside(c)],
            "threads": [{**t, "said": said} for t in one["threads"] if (said := [c for c in t["said"] if inside(c)])]}


def due(row: dict[str, Any], now: float) -> bool:
    waits = row["seen"]["counts"]["pending"] or row["seen"]["passing"] or row["seen"]["owed"]
    return now - row["looked_at"] >= (SOON if waits else LATER)


def card(repo: str, number: int, title: str, events: list[dict[str, Any]]) -> str:
    return json.dumps({"repo": repo, "number": number, "title": title, "events": events}, ensure_ascii=False)


def words(t: dict[str, str], events: list[dict[str, Any]]) -> str:
    """The same in one line of text, for a notice of Huo's."""
    out = []
    for e in events:
        key = "pw_" + (f"said_{e['verdict']}" if e["kind"] == "said" and e["verdict"] in ("approved", "changes_requested") else e["kind"])
        out.append(t[key].format(who=e.get("who") or "", n=e.get("n") or 0, names=", ".join(e.get("names") or [])) + (f": {e['text']}" if e.get("text") else ""))
    return ". ".join(out)


# ------------------------------------------------------------------ who follows what

def _row(row: Any) -> dict[str, Any]:
    return {**dict(row), "seen": json.loads(row["seen"]), "auto": bool(row["auto"])}


def every(data_dir: Path) -> list[dict[str, Any]]:
    with db.connect(data_dir) as conn:
        return [_row(r) for r in conn.execute("SELECT * FROM pull_watches ORDER BY created_at")]


def watching(data_dir: Path) -> bool:
    """HX-90: some pull request that is still open is being followed."""
    return any(one["seen"].get("state") not in ("merged", "closed") for one in every(data_dir))


def checking(data_dir: Path) -> list[str]:
    """HX-104: the conversations whose pull request has checks running, as far as the last look saw."""
    return [one["thread_id"] for one in every(data_dir) if one["seen"].get("state") not in ("merged", "closed") and (one["seen"].get("counts") or {}).get("pending")]


def of(data_dir: Path, thread_id: str) -> dict[str, Any] | None:
    with db.connect(data_dir) as conn:
        found = conn.execute("SELECT * FROM pull_watches WHERE thread_id = ?", (thread_id,)).fetchone()
    return _row(found) if found else None


def follow(data_dir: Path, thread_id: str, one: dict[str, Any], now: float | None = None) -> None:
    """One at a time in each conversation: another takes its place, and starts without the switch."""
    now = time.time() if now is None else now
    with db.connect(data_dir) as conn:
        conn.execute("INSERT OR REPLACE INTO pull_watches (thread_id, repo, number, seen, auto, told, looked_at, created_at) VALUES (?, ?, ?, ?, 0, 0, ?, ?)",
                     (thread_id, one["repo"], one["number"], json.dumps(baseline(one, now)), now, now))
    chat_list.saw(data_dir, thread_id, one["repo"], one["number"], one["state"])


def stop(data_dir: Path, thread_id: str) -> bool:
    with db.connect(data_dir) as conn:
        return conn.execute("DELETE FROM pull_watches WHERE thread_id = ?", (thread_id,)).rowcount > 0


def by_itself(data_dir: Path, thread_id: str, on: bool) -> bool:
    """His switch. What happened before it was on starts nothing."""
    with db.connect(data_dir) as conn:
        found = conn.execute("SELECT seen FROM pull_watches WHERE thread_id = ?", (thread_id,)).fetchone()
        if found is None:
            return False
        seen = json.loads(found["seen"]) | {"owed": False}
        conn.execute("UPDATE pull_watches SET auto = ?, told = 0, seen = ? WHERE thread_id = ?", (int(on), json.dumps(seen), thread_id))
    return True


def save(data_dir: Path, row: dict[str, Any], seen: dict[str, Any], now: float) -> bool:
    """What a look found, unless he stopped it or followed another one meanwhile, or another look (the
    minute's and his own press) was faster: the one that comes second says nothing."""
    with db.connect(data_dir) as conn:
        done = conn.execute("UPDATE pull_watches SET seen = ?, looked_at = ? WHERE thread_id = ? AND created_at = ? AND looked_at = ?",
                            (json.dumps(seen), now, row["thread_id"], row["created_at"], row["looked_at"])).rowcount > 0
    if done:
        row["looked_at"] = now              # this look goes on
        chat_list.saw(data_dir, row["thread_id"], row["repo"], row["number"], str(seen.get("state") or ""))
    return done


def claim(data_dir: Path, row: dict[str, Any]) -> int:
    """Count one message to the agent before it goes, so a stop in the middle never sends it twice. How many
    it has sent with this one, or 0 when the switch is off by now."""
    with db.connect(data_dir) as conn:
        done = conn.execute("UPDATE pull_watches SET told = told + 1, auto = CASE WHEN told + 1 >= ? THEN 0 ELSE auto END"
                            " WHERE thread_id = ? AND created_at = ? AND auto = 1", (MOST, row["thread_id"], row["created_at"])).rowcount
        return conn.execute("SELECT told FROM pull_watches WHERE thread_id = ?", (row["thread_id"],)).fetchone()["told"] if done else 0
