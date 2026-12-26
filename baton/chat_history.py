"""Persistent SQLite-backed conversation threads & messages for /chat (Chat-1).

Stores local-model and agent chat threads in `baton.sqlite3` (`chat_threads` and
`chat_messages`) so conversations stay in sync between desktop and phone and
survive reloads or restarts.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import chat_files, chat_list, db, step_output
from .agents import repo_key
from .chat_plan import normalize as normalize_plan

VALID_AGENTS = ("local", "opencode", "gemini", "claude-code", "codex")
VALID_ROLES = ("user", "assistant", "system")
MAX_TITLE_CHARS = 120
MAX_CONTENT_CHARS = 200_000
MAX_LISTED = 1000             # conversations in one answer of the list (HX-11)
MAX_REASONING_CHARS = 200_000
MAX_META_CHARS = 300
MAX_MESSAGES_PER_REPLACE = 200
# Tool rows saved with an assistant turn (UI-6). Bounded so one noisy turn
# can't bloat the database: long outputs are clipped, big diffs dropped.
MAX_TOOLS_PER_MESSAGE = 80
MAX_TOOL_FIELD_CHARS = 4_000
MAX_TOOL_DIFF_CHARS = 20_000
MAX_TOOLS_JSON_CHARS = 250_000
_log = logging.getLogger(__name__)
_TOOL_TEXT_FIELDS = ("id", "kind", "name", "title", "status")
# Never keep what a tool printed after touching an env file: it may hold keys.
_SECRET_HINT = re.compile(r"\.env\b", re.IGNORECASE)


BY = "by:"                    # HX-78: the meta of a message that another agent wrote, with its name
TIMER, HOOK = "timer:", "hook:"        # HX-79: of one a recurring template sent, by its time or because it was called: "<id>:<name>"


def sent_meta(sched: dict[str, Any]) -> str:
    return f"{HOOK if sched.get('hook') else TIMER}{sched['id']}:{sched['name']}"


def written_by(message: dict[str, Any]) -> str:
    """The name of the agent that wrote this message in his place, or "" when it is his own or an answer. What he
    left to be sent at a time is his; what a call to an address brought is not."""
    meta = str(message.get("meta") or "")
    if message.get("role") != "user":
        return ""
    return meta[len(BY):] if meta.startswith(BY) else f"webhook {meta.split(':', 2)[-1]}" if meta.startswith(HOOK) else ""


def plain_words(text: str) -> str:
    """HX-58: an answer's words without its Markdown, for a glance: no code blocks, tables or marks."""
    text = re.sub(r"```.*?(?:```|$)", " ", text, flags=re.DOTALL)
    lines = [re.sub(r"^\s*(?:#{1,6}|>+|[-*+]|\d+[.)])\s+", "", line) for line in text.splitlines() if not line.lstrip().startswith("|")]
    text = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", "\n".join(lines))
    return re.sub(r"\*\*|__|`", "", text)


def _clip_title(text: str) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= MAX_TITLE_CHARS:
        return clean
    return clean[: MAX_TITLE_CHARS - 1].rstrip() + "…"


def clean_tools(tools: Any) -> list[dict[str, Any]]:
    """Keep only the fields the chat renders, clipped to safe sizes."""
    if not isinstance(tools, list):
        return []
    out: list[dict[str, Any]] = []
    for ev in tools[:MAX_TOOLS_PER_MESSAGE]:
        if not isinstance(ev, dict):
            continue
        item: dict[str, Any] = {k: str(ev.get(k) or "")[:300] for k in _TOOL_TEXT_FIELDS if ev.get(k)}
        if not item.get("id"):
            continue
        secret = any(_SECRET_HINT.search(str(ev.get(k) or "")) for k in ("title", "input", "name"))
        if ev.get("input"):
            item["input"] = str(ev["input"])[:MAX_TOOL_FIELD_CHARS]
        if ev.get("output") and not secret:
            item["output"] = step_output.clip(str(ev["output"]), MAX_TOOL_FIELD_CHARS)
        if not secret:
            item |= step_output.cleaned(ev)
        diffs = []
        for d in (ev.get("diffs") or [])[:5]:
            if not isinstance(d, dict) or secret:
                continue
            old, new = str(d.get("old") or ""), str(d.get("new") or "")
            if len(old) + len(new) <= MAX_TOOL_DIFF_CHARS:
                diffs.append({"path": str(d.get("path") or "")[:300], "old": old, "new": new})
        if diffs:
            item["diffs"] = diffs
        out.append(item)
    # Last resort: drop outputs, then diffs, until the JSON fits.
    for field in ("output", "diffs"):
        if len(json.dumps(out)) <= MAX_TOOLS_JSON_CHARS:
            break
        for item in out:
            item.pop(field, None)
    return out


def _tools_json(tools: Any) -> str:
    cleaned = clean_tools(tools)
    return json.dumps(cleaned, ensure_ascii=False) if cleaned else ""


def _tools_from_db(raw: str) -> list[dict[str, Any]]:
    try:
        value = json.loads(raw) if raw else []
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def _plan_from_db(raw: str) -> list[dict[str, str]]:
    try:
        return normalize_plan(json.loads(raw)) if raw else []
    except ValueError:
        return []


def _whole(value: Any) -> int:
    return max(0, int(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _when(value: Any) -> float:
    return round(float(value), 1) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def _cache_from_db(raw: str) -> dict[str, Any]:
    """The saved cache figures (TL-20), or zeros when none or unreadable."""
    try:
        value = json.loads(raw) if raw else {}
    except ValueError:
        value = {}
    value = value if isinstance(value, dict) else {}
    return {"used": _whole(value.get("used")), "ttl": _whole(value.get("ttl")), "at": _when(value.get("at"))}


# HX-36: what a letter also stands for in a search, so "busqueda" finds "Búsqueda".
_ALSO = {"a": "áàäâãå", "c": "ç", "e": "éèëê", "i": "íìïî", "n": "ñ", "o": "óòöôõ", "u": "úùüû", "y": "ýÿ"}
MIN_TEXT_QUERY, MAX_TEXT_QUERY = 3, 200


def text_pattern(query: str) -> re.Pattern[str]:
    """The query as it can be written in a message: any case, any accents, and spaces, bold or code
    marks between its words."""
    plain = "".join(c for c in unicodedata.normalize("NFD", query.lower()) if not unicodedata.combining(c))
    words = ["".join(f"[{c}{_ALSO[c]}]" if c in _ALSO else re.escape(c) for c in word) for word in plain.split()]
    return re.compile(r"[*`]*\s[\s*`]*".join(words), re.IGNORECASE)


def around(text: str, start: int, end: int, *, before: int = 40, after: int = 90) -> dict[str, Any]:
    """The words around a match on one line: {"text", "at", "len"} (in UTF-16 units, as the page counts)."""
    left, hit, right = text[max(0, start - before):start], text[start:end], text[end:end + after]
    if start > before:
        left = "…" + left.split(" ", 1)[-1]
    if end + after < len(text):
        right = right.rsplit(" ", 1)[0] + "…"
    # Markdown's own marks, and not the spaces beside them: below, several make one.
    left, right = (re.sub(r"[#*`|>]+", "", x) for x in (left, right))
    left, hit, right = (re.sub(r"\s+", " ", x) for x in (left, re.sub(r"[*`]+", "", hit), right))
    left = left.lstrip()
    return {"text": left + hit + right, "at": len(left.encode("utf-16-le")) // 2, "len": len(hit.encode("utf-16-le")) // 2}


def _in_folders(folders: tuple[str, ...]) -> tuple[str, list[str]]:
    """HX-91: the conversations of these projects; those in a copy of one (`owner/repo@id`) are its own too."""
    return ("(" + " OR ".join(["t.folder_key = ? OR substr(t.folder_key, 1, ?) = ?"] * len(folders)) + ")",
            [value for key in folders for value in (key, len(key) + 1, key + "@")])


class ChatHistory:
    """Thread-safe CRUD for persistent chat threads and messages in baton.sqlite3."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.on_away: Callable[[str], None] = lambda folder: None          # HX-90: set by the app

    def list_threads(self, *, limit: int = 60, query: str = "", archived: bool | None = False,
                     snoozed: bool | None = None, done: bool | None = None, folders: tuple[str, ...] = (), aided: bool = False) -> list[dict[str, Any]]:
        """The conversations, pinned ones first and then the latest (HX-10).

        `archived` False leaves the archived ones out, True gives only those, None gives both.
        A search looks in both whatever it says: he archived it, he did not lose it.
        `snoozed` True gives only the ones he put off and are still away, False leaves them out (HX-58).
        `done` does the same with the ones that are done (HX-91), and `folders` leaves only those of some projects.
        `aided`: only the ones of his helpers (HX-108)."""
        now = time.time()
        limit = max(1, min(int(limit), MAX_LISTED))
        q = (query or "").strip().lower()
        where, args = [], []
        if q:
            where.append("(lower(t.title) LIKE ? OR lower(t.model) LIKE ?"
                         " OR lower(t.folder_label) LIKE ? OR lower(t.agent) LIKE ?)")
            args += [f"%{q}%"] * 4
        elif archived is not None:
            where.append("t.archived_at > 0" if archived else "t.archived_at = 0")
        if snoozed is not None and not q:
            where.append("t.snoozed_until > ?" if snoozed else "t.snoozed_until <= ?")
            args.append(now)
        if done is not None and not q:
            where.append("t.done_at > 0" if done else "t.done_at = 0")
        if folders:
            text, more = _in_folders(folders)
            where.append(text)
            args += more
        if aided:
            where.append("t.aide_id != ''")
        # One that is back counts from when it came back. The pinned ones are where he put them; a new one goes first.
        together = "t.group_id != '' DESC, " if done is False and not q else ""            # HX-91: a group shows all it has
        order = ("t.archived_at DESC" if archived and not q else "t.snoozed_until" if snoozed else "t.done_at DESC" if done and not q
                 else f"t.pinned_at > 0 DESC, {together}CASE WHEN t.pinned_at > 0 THEN t.rank ELSE 0 END, MAX(t.updated_at, CASE WHEN t.snoozed_until <= {now:.3f} THEN t.snoozed_until ELSE 0 END) DESC")
        with db.connect(self.data_dir) as conn:
            rows = conn.execute(
                f"""SELECT t.*,
                           (SELECT COUNT(*) FROM chat_messages m WHERE m.thread_id = t.id) AS msg_count,
                           (SELECT m.meta FROM chat_messages m WHERE m.thread_id = t.id ORDER BY m.id DESC LIMIT 1) AS last_meta,
                           (SELECT MAX(m.created_at) FROM chat_messages m
                            WHERE m.thread_id = t.id AND m.role = 'assistant') AS answered_at
                    FROM chat_threads t
                    {"WHERE " + " AND ".join(where) if where else ""}
                    ORDER BY {order}
                    LIMIT ?""",
                (*args, limit),
            ).fetchall()
            found = self._said(conn, q, {r["id"] for r in rows}, limit - len(rows), folders) if MIN_TEXT_QUERY <= len(q) <= MAX_TEXT_QUERY else {}
            if found:
                marks = ",".join("?" * len(found))
                more = {r["id"]: r for r in conn.execute(
                    f"""SELECT t.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.thread_id = t.id) AS msg_count,
                               (SELECT MAX(m.created_at) FROM chat_messages m
                                WHERE m.thread_id = t.id AND m.role = 'assistant') AS answered_at
                        FROM chat_threads t WHERE t.id IN ({marks})""", tuple(found))}
                rows = [*rows, *(more[ref] for ref in found if ref in more)]
        # The plan and the cache are for an open thread; the list does not carry them.
        out = []
        for r in rows:
            item = {k: (bool(v) if k == "failed" else v) for k, v in dict(r).items()
                    if k not in ("plan", "cache", "pinned_at", "archived_at", "stopped_at", "rank", "pull_ended")}
            item["pinned"], item["archived"] = r["pinned_at"] > 0, r["archived_at"] > 0
            item["limited"] = bool(r["failed"]) and dict(r).get("last_meta") == "usage-limit"
            item["back"] = 0 < r["snoozed_until"] <= now
            item["done"], item["stays"] = r["done_at"] > 0, bool(r["stays"])
            item["pull"] = chat_list.pull_of(r["pull"])
            item.pop("last_meta", None)
            if r["id"] in found:
                item["found"] = found[r["id"]]
            out.append(item)
        return out

    @staticmethod
    def _said(conn, query: str, skip: set[str], room: int, folders: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
        """HX-36: the conversations where he or the agent wrote `query`, the latest first, each with
        the words around it. One message each; those in `skip` were found by their title."""
        out: dict[str, dict[str, Any]] = {}
        if room <= 0:
            return out
        pattern = text_pattern(query)
        conn.create_function("huo_said", 1, lambda text: pattern.search(text or "") is not None, deterministic=True)
        where, args = _in_folders(folders) if folders else ("1", [])
        for row in conn.execute("SELECT thread_id, content FROM chat_messages WHERE role IN ('user', 'assistant')"
                                f" AND thread_id IN (SELECT t.id FROM chat_threads t WHERE {where})"
                                " AND huo_said(content) ORDER BY id DESC", args):
            if row["thread_id"] in skip or row["thread_id"] in out:
                continue
            hit = pattern.search(row["content"])
            out[row["thread_id"]] = around(row["content"], hit.start(), hit.end())
            if len(out) >= room:
                break
        return out

    def count_threads(self, folders: tuple[str, ...] = ()) -> dict[str, int]:
        """How many conversations there are: {"kept": neither archived nor done, "archived", "done"}."""
        where, args = _in_folders(folders) if folders else ("1", [])
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT COALESCE(SUM(archived_at = 0 AND done_at = 0), 0), COALESCE(SUM(archived_at > 0), 0),"
                               f" COALESCE(SUM(archived_at = 0 AND done_at > 0), 0) FROM chat_threads t WHERE {where}", args).fetchone()
        return {"kept": int(row[0]), "archived": int(row[1]), "done": int(row[2])}

    def tidy(self, days: int, busy: set[str] = frozenset()) -> int:  # type: ignore[assignment]
        """HX-58: archive the ones nobody has touched in `days`. Not a pinned one, nor one he put off or that stays (HX-91)."""
        now = time.time()
        with db.connect(self.data_dir) as conn:
            rows = [r for r in conn.execute(
                "SELECT id, folder_key FROM chat_threads WHERE archived_at = 0 AND pinned_at = 0 AND snoozed_until = 0 AND stays = 0 AND updated_at < ?",
                (now - days * 86400,)) if r["id"] not in busy]
            conn.executemany("UPDATE chat_threads SET archived_at = ? WHERE id = ?", [(now, r["id"]) for r in rows])
        self.away({r["folder_key"] for r in rows})
        return len(rows)

    def away(self, folders: set[str]) -> None:
        """HX-90: conversations of these folders were archived, done or deleted."""
        for folder in folders:
            try:
                self.on_away(folder)
            except Exception as exc:
                _log.warning("What a conversation leaves for its end did not run (%s)", type(exc).__name__)

    def ended(self, thread_id: str) -> None:
        """The same for one that is done because its pull request ended, which `chat_list.ended` wrote down."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT folder_key FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
        self.away({row["folder_key"]} if row else set())

    def last_words(self, thread_id: str, length: int = 280) -> dict[str, Any] | None:
        """HX-58: what a glance at a conversation says: who spoke last and how it ends."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT role, content FROM chat_messages WHERE thread_id = ? AND role IN ('user', 'assistant')"
                               " AND TRIM(content) != '' ORDER BY id DESC LIMIT 1", (thread_id,)).fetchone()
        if row is None:
            return None
        text = " ".join(plain_words(row["content"][:4000]).split())
        return {"role": row["role"], "text": text[:length] + ("…" if len(text) > length else "")}

    def set_place(self, thread_id: str, *, pinned: bool | None = None, archived: bool | None = None,
                  snoozed_until: float | None = None, done: bool | None = None, by: str = "", stays: bool | None = None) -> bool:
        """Pin or archive a conversation, or undo it (HX-10). Neither is activity: the time
        and the order of the others stay. It is in one place of the list: archiving it, or saying that it is
        done (HX-91), takes the pin off, and pinning or putting it off brings it back."""
        now = time.time()
        sets, args = [], []
        if done is None and (archived is not None or pinned or snoozed_until):
            done = False
        if done is not None:
            sets += ["done_at = ?", "done_by = ?"]
            args += [now if done else 0, by if done else ""]
            if done:
                pinned, snoozed_until = False, 0
        if stays is not None:
            sets.append("stays = ?")
            args.append(int(stays))
        if archived is not None:
            sets.append("archived_at = ?")
            args.append(now if archived else 0)
            if archived:
                pinned = False
        if pinned is not None:
            sets += ["pinned_at = ?", "rank = 0"]
            args.append(now if pinned else 0)
            if pinned and snoozed_until is None:
                snoozed_until = 0
        if snoozed_until is not None:
            sets.append("snoozed_until = ?")
            args.append(snoozed_until)
        if not sets:
            return False
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT folder_key, archived_at OR done_at AS away FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
            conn.execute(f"UPDATE chat_threads SET {', '.join(sets)} WHERE id = ?", (*args, thread_id))
        if row and (archived or done) and not row["away"]:
            self.away({row["folder_key"]})
        return row is not None

    @staticmethod
    def _debate_ids(conn, thread_id: str, limit: int) -> list[str]:
        return [link["ref"] for link in conn.execute(
            "SELECT ref FROM chat_links WHERE thread_id = ? AND kind = 'debate'"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?", (thread_id, limit))]

    def debate_ids(self, thread_id: str, limit: int) -> list[str]:
        """A rejoining agent already has the messages. Read just the links."""
        with db.connect(self.data_dir) as conn:
            return self._debate_ids(conn, thread_id, limit)

    def get_thread(self, thread_id: str, *, debate_limit: int = 0) -> dict[str, Any] | None:
        tid = (thread_id or "").strip()
        if not tid:
            return None
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT * FROM chat_threads WHERE id = ?", (tid,)).fetchone()
            if row is None:
                return None
            msgs = conn.execute(
                """SELECT id, role, content, reasoning, meta, created_at, tools, files
                   FROM chat_messages
                   WHERE thread_id = ?
                   ORDER BY id ASC""",
                (tid,),
            ).fetchall()
            out = dict(row)
            if debate_limit > 0:
                # HX-143: the chat page needs only the ids. Reuse this connection and leave
                # the individual debates in their own store until the page asks for one.
                out["debates"] = self._debate_ids(conn, tid, debate_limit)
        out["messages"] = [{**dict(m), "tools": _tools_from_db(m["tools"]), "files": chat_files.from_db(m["files"])} for m in msgs]
        out["plan"] = _plan_from_db(out.get("plan") or "")
        out["cache"] = _cache_from_db(out.get("cache") or "")
        out["goal_kept"] = json.loads(out["goal_kept"]) if out.get("goal_kept") else None      # HX-92
        return out

    def set_cache(self, thread_id: str, used: Any, ttl: Any, at: Any) -> bool:
        """TL-20: remember the last answer's prompt cache (tokens, lifetime, time). Like
        the plan, it is not activity: the thread keeps its place in the list."""
        raw = json.dumps({"used": _whole(used), "ttl": _whole(ttl), "at": _when(at)})
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("UPDATE chat_threads SET cache = ? WHERE id = ?", (raw, thread_id))
            return cur.rowcount > 0

    def set_plan(self, thread_id: str, entries: Any) -> bool:
        """Save the agent's latest plan with the thread. It does not count as activity,
        so the thread keeps its place in the list."""
        plan = normalize_plan(entries)
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("UPDATE chat_threads SET plan = ? WHERE id = ?",
                               (json.dumps(plan, ensure_ascii=False) if plan else "", thread_id))
            return cur.rowcount > 0

    def set_goal(self, thread_id: str, goal: str) -> None:
        """HX-92: the goal he can go on with (`chat_goal.keep`), or none."""
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET goal_kept = ? WHERE id = ?", (goal, thread_id))

    def set_asks(self, thread_id: str, asks: str) -> None:
        """HX-62: what this conversation no longer asks him (`chat_rules.keep`)."""
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET asks = ? WHERE id = ?", (asks, thread_id))

    def set_failed(self, thread_id: str, failed: bool) -> bool:
        """Remember that the agent's last turn ended with an error (the list shows a red dot).
        Like the plan, it is not activity: the thread keeps its place and its time."""
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("UPDATE chat_threads SET failed = ? WHERE id = ?", (1 if failed else 0, thread_id))
            return cur.rowcount > 0

    def stop(self, thread_id: str) -> None:
        """HX-78: he pressed Stop here. No other agent goes on with it until he writes in it again."""
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET stopped_at = ? WHERE id = ?", (time.time(), thread_id))

    def go_on(self, thread_id: str) -> None:
        """HX-80: he said "try again" in a workflow that was waiting in it: his Stop ends there."""
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET stopped_at = 0 WHERE id = ?", (thread_id,))

    def with_mark(self, sched_id: str) -> str:
        """The conversation that has the message sent by itself with this id, or nothing."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT thread_id FROM chat_messages WHERE role = 'user' AND (meta GLOB ? OR meta GLOB ?) LIMIT 1",
                               (f"{TIMER}{sched_id}:*", f"{HOOK}{sched_id}:*")).fetchone()
        return row["thread_id"] if row else ""

    def stopped(self, thread_id: str) -> bool:
        with db.connect(self.data_dir) as conn:
            return conn.execute(
                "SELECT 1 FROM chat_threads t WHERE t.id = ? AND t.stopped_at > COALESCE((SELECT MAX(m.created_at) FROM chat_messages m"
                " WHERE m.thread_id = t.id AND m.role = 'user' AND NOT (m.meta GLOB 'by:*' OR m.meta GLOB 'timer:*' OR m.meta GLOB 'hook:*')), 0)",
                (thread_id,)).fetchone() is not None

    def create_thread(
        self,
        *,
        agent: str,
        model: str = "",
        effort: str = "",
        folder_key: str = "",
        folder_label: str = "",
        mode: str = "confirm",
        session_id: str = "",
        title: str = "",
        aide_id: str = "",
    ) -> dict[str, Any]:
        if agent not in VALID_AGENTS:
            raise ValueError(f"Unknown agent: {agent}")
        now = time.time()
        tid = secrets.token_urlsafe(12)
        clean_title = _clip_title(title)
        with db.connect(self.data_dir) as conn:
            conn.execute(
                """INSERT INTO chat_threads
                   (id, agent, model, effort, folder_key, folder_label, mode,
                    session_id, title, created_at, updated_at, title_by, aide_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    tid,
                    agent,
                    str(model or "")[:120],
                    str(effort or "")[:32],
                    str(folder_key or "")[:120],
                    str(folder_label or "")[:120],
                    str(mode or "confirm")[:24],
                    str(session_id or "")[:120],
                    clean_title,
                    now,
                    now,
                    "given" if clean_title else "",
                    aide_id,
                ),
            )
        return {
            "id": tid,
            "agent": agent,
            "model": str(model or "")[:120],
            "effort": str(effort or "")[:32],
            "folder_key": str(folder_key or "")[:120],
            "folder_label": str(folder_label or "")[:120],
            "mode": str(mode or "confirm")[:24],
            "session_id": str(session_id or "")[:120],
            "title": clean_title,
            "created_at": now,
            "updated_at": now,
            "msg_count": 0,
            "messages": [],
        }

    def append_message(
        self,
        thread_id: str,
        role: str,
        content: str,
        *,
        reasoning: str = "",
        meta: str = "",
        tools: Any = None,
        files: Any = None,
    ) -> dict[str, Any] | None:
        if role not in VALID_ROLES:
            raise ValueError(f"Unknown role: {role}")
        now = time.time()
        clean_content = str(content or "")[:MAX_CONTENT_CHARS]
        clean_reasoning = str(reasoning or "")[:MAX_REASONING_CHARS]
        clean_meta = str(meta or "")[:MAX_META_CHARS]
        tools_json = _tools_json(tools) if role == "assistant" else ""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT title FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
            if row is None:
                return None
            cur = conn.execute(
                """INSERT INTO chat_messages (thread_id, role, content, reasoning, meta, created_at, tools, files)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (thread_id, role, clean_content, clean_reasoning, clean_meta, now, tools_json,
                 chat_files.to_db(files) if role == "user" else ""),
            )
            new_title = row["title"]
            if not new_title and role == "user" and clean_content.strip():
                new_title = _clip_title(clean_content.splitlines()[0])
            # Writing again ends an earlier failure: the thread is no longer "failed" (GN-114).
            # It also brings an archived one, or one that was done, back to the list (HX-10, HX-91). The name is only set when it has
            # none: he or a model may have changed it since it was read above (HX-57).
            conn.execute(
                "UPDATE chat_threads SET title = CASE WHEN title = '' THEN ? ELSE title END, updated_at = ?,"
                " failed = CASE WHEN ? = 'user' THEN 0 ELSE failed END,"
                " archived_at = CASE WHEN ? = 'user' THEN 0 ELSE archived_at END,"
                " done_at = CASE WHEN ? = 'user' THEN 0 ELSE done_at END,"
                " snoozed_until = CASE WHEN ? = 'user' THEN 0 ELSE snoozed_until END WHERE id = ?",
                (new_title, now, role, role, role, role, thread_id),
            )
            msg_id = cur.lastrowid
        return {
            "id": msg_id,
            "role": role,
            "content": clean_content,
            "reasoning": clean_reasoning,
            "meta": clean_meta,
            "tools": _tools_from_db(tools_json),
            "created_at": now,
            "thread_title": new_title,
        }

    def has_meta(self, thread_id: str, meta: str) -> bool:
        """Whether the thread already has a message with this meta (a worker's result, CH-07)."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT 1 FROM chat_messages WHERE thread_id = ? AND meta = ? LIMIT 1",
                               (thread_id, meta)).fetchone()
        return row is not None

    def replace_messages(
        self,
        thread_id: str,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        effort: str | None = None,
    ) -> dict[str, Any] | None:
        """Replace a thread's message list atomically (used by local-chat edit/regenerate)."""
        cleaned: list[tuple[str, str, str, str, str, str]] = []
        for m in messages[-MAX_MESSAGES_PER_REPLACE:]:
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "")
            if role not in VALID_ROLES:
                continue
            content = str(m.get("content") or "")[:MAX_CONTENT_CHARS]
            reasoning = str(m.get("reasoning") or "")[:MAX_REASONING_CHARS]
            meta = str(m.get("meta") or "")[:MAX_META_CHARS]
            tools_json = _tools_json(m.get("tools")) if role == "assistant" else ""
            if not content and not reasoning and not tools_json:
                continue
            cleaned.append((role, content, reasoning, meta, tools_json, chat_files.to_db(m.get("files")) if role == "user" else ""))

        now = time.time()
        with db.connect(self.data_dir) as conn:
            row = conn.execute(
                "SELECT title, model, effort FROM chat_threads WHERE id = ?", (thread_id,)
            ).fetchone()
            if row is None:
                return None
            # The page saves the whole list after every turn: a message that is still the
            # same, at the same place, keeps the time it was first saved.
            old = conn.execute(
                "SELECT role, content, created_at FROM chat_messages WHERE thread_id = ? ORDER BY id",
                (thread_id,),
            ).fetchall()
            conn.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
            for i, (role, content, reasoning, meta, tools_json, files_json) in enumerate(cleaned):
                kept = old[i] if i < len(old) and old[i]["role"] == role and old[i]["content"] == content else None
                conn.execute(
                    """INSERT INTO chat_messages (thread_id, role, content, reasoning, meta, created_at, tools, files)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (thread_id, role, content, reasoning, meta, kept["created_at"] if kept else now, tools_json, files_json),
                )
            title = row["title"]
            if not title:
                first_user = next((c for r, c, *_ in cleaned if r == "user" and c.strip()), "")
                if first_user:
                    title = _clip_title(first_user.splitlines()[0])
            new_model = str(model)[:120] if model is not None else row["model"]
            new_effort = str(effort)[:32] if effort is not None else row["effort"]
            conn.execute(
                "UPDATE chat_threads SET title = CASE WHEN title = '' THEN ? ELSE title END, model = ?, effort = ?, updated_at = ? WHERE id = ?",
                (title, new_model, new_effort, now, thread_id),
            )
        return self.get_thread(thread_id)

    def who(self, thread_id: str) -> dict[str, str] | None:
        """HX-120: the agent and the model of a conversation, without reading what was said in it."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT id, agent, model FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
        return dict(row) if row else None

    def asked_before(self, thread_id: str, piece: str, most: int = 6) -> list[str]:
        """HX-123: what he wrote himself before the answer that has `piece`, the newest first. One that is being written is not kept yet: then, his last words."""
        with db.connect(self.data_dir) as conn:
            at = conn.execute("SELECT MAX(id) FROM chat_messages WHERE thread_id = ? AND role = 'assistant' AND instr(content, ?) > 0", (thread_id, piece)).fetchone()[0]
            return [r["content"] for r in conn.execute("SELECT content FROM chat_messages WHERE thread_id = ? AND role = 'user' AND meta = '' AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                                                       (thread_id, at, at, most))]

    def used(self, since: float) -> dict[str, int]:
        """HX-120: how many conversations of each folder moved since then."""
        with db.connect(self.data_dir) as conn:
            return dict(tuple(r) for r in conn.execute("SELECT folder_key, COUNT(*) FROM chat_threads WHERE updated_at >= ? GROUP BY folder_key", (since,)))

    def titles(self, thread_ids: list[str]) -> dict[str, str]:
        """The names of some conversations, without reading their messages."""
        ids = list(dict.fromkeys(thread_ids))[:200]
        if not ids:
            return {}
        with db.connect(self.data_dir) as conn:
            rows = conn.execute(
                f"SELECT id, title FROM chat_threads WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
        return {row["id"]: row["title"] or "" for row in rows}

    def rename_thread(self, thread_id: str, title: str) -> bool:
        clean = _clip_title(title)
        if not clean:
            return False
        with db.connect(self.data_dir) as conn:
            cur = conn.execute(
                "UPDATE chat_threads SET title = ?, title_by = 'owner' WHERE id = ?", (clean, thread_id))
            return cur.rowcount > 0

    def titled_by(self, thread_id: str) -> str | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT title_by FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
        return None if row is None else row["title_by"]

    def name_thread(self, thread_id: str, title: str, *, asked: bool = False) -> bool:
        """HX-57: a name from a model. By itself it never takes the place of one he wrote."""
        clean = _clip_title(title)
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("UPDATE chat_threads SET title = ?, title_by = 'model' WHERE id = ? AND (? OR title_by = '')",
                               (clean, thread_id, asked))
            return bool(clean) and cur.rowcount > 0

    def update_settings(self, thread_id: str, model: str, effort: str) -> None:
        """The model and effort a conversation uses now (changed between turns, GN-46).

        A conversation that is reopened or resumed starts with these.
        """
        if not thread_id:
            return
        with db.connect(self.data_dir) as conn:
            conn.execute(
                "UPDATE chat_threads SET model = ?, effort = ?, updated_at = ? WHERE id = ?",
                (str(model)[:120], str(effort)[:32], time.time(), thread_id),
            )

    def update_mode(self, thread_id: str, mode: str, session_id: str = "") -> None:
        """The permission mode a conversation runs with now, and its new session (GN-46)."""
        if not thread_id:
            return
        with db.connect(self.data_dir) as conn:
            conn.execute(
                "UPDATE chat_threads SET mode = ?, session_id = ?, updated_at = ? WHERE id = ?",
                (str(mode)[:16], str(session_id)[:120], time.time(), thread_id),
            )

    def update_folder(self, thread_id: str, folder_key: str, folder_label: str) -> None:
        """Where it works from now on, when the copy it had is gone (HX-39)."""
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET folder_key = ?, folder_label = ?, session_id = '' WHERE id = ?",
                         (folder_key[:120], folder_label[:120], thread_id))

    def start_over(self, thread_id: str) -> None:
        """HX-83: his "/clear": what follows is a new session, with no list of steps and an empty context."""
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_threads SET session_id = '', plan = '', cache = '', failed = 0 WHERE id = ?", (thread_id,))

    def update_session(self, thread_id: str, session_id: str) -> None:
        if not thread_id or not session_id:
            return
        with db.connect(self.data_dir) as conn:
            conn.execute(
                "UPDATE chat_threads SET session_id = ?, updated_at = ? WHERE id = ?",
                (str(session_id)[:120], time.time(), thread_id),
            )

    def delete_thread(self, thread_id: str) -> bool:
        with db.connect(self.data_dir) as conn:
            conn.execute("DELETE FROM chat_messages WHERE thread_id = ?", (thread_id,))
            conn.execute("DELETE FROM worker_requests WHERE thread_id = ?", (thread_id,))   # AO-08
            conn.execute("DELETE FROM chat_helpers WHERE thread_id = ?", (thread_id,))      # HX-61
            row = conn.execute("SELECT folder_key FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
            conn.execute("DELETE FROM chat_threads WHERE id = ?", (thread_id,))
        if row:
            self.away({row["folder_key"]})
        return row is not None


def thread_task_draft(thread: dict[str, Any], *, lang: str = "en") -> dict[str, str]:
    """Convert a saved chat thread into pre-filled fields for /tasks/new."""
    es = lang == "es"
    title = str(thread.get("title") or "").strip()[:200]
    msgs = [m for m in (thread.get("messages") or []) if isinstance(m, dict)]
    if not title:
        first_user = next((str(m.get("content") or "").strip() for m in msgs if m.get("role") == "user"), "")
        title = _clip_title(first_user.splitlines()[0]) if first_user else ("Tarea desde chat" if es else "Task from chat")

    header = "Contexto desde /chat:" if es else "Context from /chat:"
    user_lbl = "Usuario" if es else "User"
    asst_lbl = "Asistente" if es else "Assistant"
    lines = [header]
    budget = 4200
    tail = msgs[-8:]
    for m in tail:
        role = written_by(m) or (user_lbl if m.get("role") == "user" else asst_lbl)
        body = str(m.get("content") or "").strip()
        if not body:
            continue
        snippet = body[:1000] + ("…" if len(body) > 1000 else "")
        entry = f"\n**{role}:**\n{snippet}"
        if sum(len(x) for x in lines) + len(entry) > budget:
            break
        lines.append(entry)

    folder_key = repo_key(str(thread.get("folder_key") or "").strip())
    repo = folder_key if "/" in folder_key and not folder_key.startswith("_local/") else ""      # HX-68: a task needs GitHub
    agent = str(thread.get("agent") or "")
    if agent == "local":
        agent, model, effort = "", "", ""
    else:
        model = str(thread.get("model") or "")
        effort = str(thread.get("effort") or "")
        if effort == "default":
            effort = ""

    return {
        "title": title[:200],
        "details": "\n".join(lines).strip()[:4800],
        "repo": repo,
        "agent": agent,
        "model": model,
        "effort": effort,
    }

