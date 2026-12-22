"""Reads what each tool wrote about its tokens in its own local logs, for Huo's own history.

Sources (all read-only, all on this computer):
  * Claude Code: ~/.claude/projects/**/*.jsonl  (each answer's `message.usage`)
  * Codex:       ~/.codex/sessions/**/*.jsonl and archived_sessions (`token_count` events)
  * OpenCode:    ~/.local/share/opencode/opencode.db (`session_message.data.tokens`)
  * Gemini:      <data dir>/gemini-usage.jsonl, written by Baton itself from the
                 token counts of agy's own `result` event (tasks) and of the
                 ACP `session/prompt` answer (Agents chat); see record_gemini().
Only numbers, model names and dates are read; never the text of a conversation.

What is NOT counted: chats on claude.ai or chatgpt.com, which leave no log on
this computer.

HX-73. Hundreds of MB of logs on a Windows disk: of a file that is the same nothing is read, and of
one that grew only what is new, from where the last reading ended (`usage_files`). Each answer has a
key of its own (`Answer.key`), so reading a file again from its beginning, because it shrank, was
rewritten or moved, adds nothing twice (`usage_history.add`). Standard library only.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import sqlite3
import threading
import time
from hashlib import blake2b
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple

from . import db, usage_history

_log = logging.getLogger(__name__)

LOCAL_PROVIDERS = {"ollama", "lmstudio", "oss", "llama.cpp", "llamacpp"}
GEMINI_LOG = "gemini-usage.jsonl"
# Some models charge more for a long prompt, from one of these sizes on (`usage_prices`).
SIZES = (100_000, 200_000, 272_000, 512_000)
BLOCK = 4 * 1024 * 1024      # read at once: the search of one block holds the page's thread a few ms
_gemini_lock = threading.Lock()


class Answer(NamedTuple):
    """The tokens of one answer of a model."""
    key: int            # the same for every copy of this answer in the logs
    hour: int           # hours since 1970
    agent: str
    model: str
    prompt: int         # the largest of SIZES its prompt is over, or 0
    fresh: int          # input read for the first time
    read: int           # input read from the provider's cache
    write: int          # input written to it
    write_long: int     # of those, the ones kept for an hour (dearer)
    output: int         # what it wrote, its reasoning included


def answer(parts: tuple, at: float, agent: str, model: str, *, fresh: int = 0, read: int = 0, write: int = 0,
           write_long: int = 0, output: int = 0, prompt: int | None = None) -> Answer:
    digest = blake2b("\x1f".join(map(str, parts)).encode("utf-8", "replace"), digest_size=8).digest()
    size = fresh + read + write if prompt is None else prompt
    return Answer(int.from_bytes(digest, "big", signed=True), int(at // 3600), agent, model[:200] or "?",
                  max((s for s in SIZES if size > s), default=0), fresh, read, write, min(write, write_long), output)


def _iso(value: Any) -> float | None:
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def _n(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) and value > 0 else 0


# ---------------------------------------------------------------- one line of each log

def _claude_line(event: dict, state: dict, name: str, line: str) -> Iterator[Answer]:
    message = event.get("message")
    used = message.get("usage") if isinstance(message, dict) else None
    at = _iso(event.get("timestamp"))
    if not isinstance(used, dict) or at is None:
        return
    # An answer takes several lines while it is written, each with the tokens so far, and a
    # conversation taken up again copies them to another file: they share these two names.
    ids = (message.get("id"), event.get("requestId"))
    key = ("claude", *ids) if any(ids) else ("claude", line)

    def tokens(part: dict, key: tuple, model: str) -> Iterator[Answer]:
        if not model or model.startswith("<"):      # "<synthetic>": a note of the CLI, no model wrote it
            return
        kept = part.get("cache_creation")
        yield answer(key, at, "claude-code", model, fresh=_n(part.get("input_tokens")),
                     read=_n(part.get("cache_read_input_tokens")), write=_n(part.get("cache_creation_input_tokens")),
                     write_long=_n(kept.get("ephemeral_1h_input_tokens")) if isinstance(kept, dict) else 0,
                     output=_n(part.get("output_tokens")))

    yield from tokens(used, key, str(message.get("model") or ""))
    # Another model asked for advice in the middle: its tokens are only here.
    steps = used.get("iterations")
    for i, step in enumerate(steps if isinstance(steps, list) else ()):
        if isinstance(step, dict) and step.get("type") == "advisor_message":
            yield from tokens(step, (*key, "advisor", i), str(step.get("model") or ""))


def _codex_tokens(used: Any) -> list[int] | None:
    if not isinstance(used, dict):
        return None
    return [_n(used.get(k)) for k in ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens")]


def _codex_line(event: dict, state: dict, name: str, line: str) -> Iterator[Answer]:
    body, kind, at = event.get("payload"), event.get("type"), _iso(event.get("timestamp"))
    if not isinstance(body, dict):
        return
    if kind == "session_meta":
        if "provider" in state:       # a fork's own is the first; the ones of its parent come after
            return
        state["provider"] = str(body.get("model_provider") or "")
        source = body.get("source")
        spawn = source.get("subagent") if isinstance(source, dict) else None
        if at is not None and (body.get("forked_from_id") or isinstance(spawn, dict) and "thread_spawn" in spawn):
            state["copied"] = at
        return
    if kind == "turn_context":
        state["model"] = str(body.get("model") or state.get("model") or "")
        state["listed"] = False
        return

    def copied() -> bool:
        # A fork begins with its parent's events, stamped again one after another in an instant.
        # They are counted in the parent; its own first answer takes longer than a second.
        if "copied" in state and at - state["copied"] < 1:
            state["copied"] = max(at, state["copied"])
            return True
        state.pop("copied", None)
        return False

    def tokens(key: tuple, used: list[int]) -> Answer:
        agent = "local" if state.get("provider", "").lower() in LOCAL_PROVIDERS else "codex"
        return answer(("codex", *key), at, agent, state.get("model", ""), fresh=max(0, used[0] - used[1] - used[2]),
                      read=used[1], write=used[2], output=used[3], prompt=used[0])

    if at is None:
        return
    if kind == "token_usage_record":
        # Newer versions write each request with its name. While they do, the totals below add nothing.
        used = _codex_tokens(body.get("usage"))
        if used and body.get("response_id") and not copied():
            state["listed"] = True
            yield tokens((body["response_id"],), used)
        return
    info = body.get("info") if body.get("type") == "token_count" else None
    now = _codex_tokens(info.get("total_token_usage")) if isinstance(info, dict) else None
    if now is None:
        return
    before, state["total"] = state.get("total"), now
    if copied() or state.get("listed"):
        return
    # The totals grow with the session: what counts is what they grew. When there is nothing to compare
    # with, or they went back (the session was taken up again), it is what the last request says.
    grew = [a - b for a, b in zip(now, before, strict=True)] if before else [-1]
    if min(grew) < 0:
        grew = _codex_tokens(info.get("last_token_usage")) or now
    if any(grew):
        yield tokens((name, event["timestamp"], *now), grew)


def _gemini_line(row: dict, state: dict, name: str, line: str) -> Iterator[Answer]:
    # A row is a whole run, of many requests: nothing says how long each prompt was.
    yield answer(("gemini", line), float(row["ts"]), "gemini", str(row.get("model") or ""), fresh=_n(row.get("input")),
                 read=_n(row.get("cache_read")), output=_n(row.get("output")) + _n(row.get("thinking")), prompt=0)


# ---------------------------------------------------------------- files that grow

Parse = Callable[[dict, dict, str, str], Iterator[Answer]]


def _mark(fh: Any, offset: int) -> str:
    """What is written right before `offset`: if it changed, the file is another one."""
    fh.seek(max(0, offset - 256))
    return blake2b(fh.read(min(256, offset)), digest_size=16).hexdigest()


def _pick(chunk: bytes, needle: re.Pattern[bytes], parse: Parse, state: dict, name: str, found: list[Answer]) -> None:
    """The answers in whole lines. Only a line with the needle is decoded: most are long texts."""
    at = 0
    while hit := needle.search(chunk, at):
        start = chunk.rfind(b"\n", 0, hit.start()) + 1
        end = chunk.find(b"\n", hit.end())
        at = end + 1 if end >= 0 else len(chunk)
        line = chunk[start:at].decode("utf-8", errors="replace").strip()
        try:
            event = json.loads(line)
            if isinstance(event, dict):
                found.extend(parse(event, state, name, line))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            continue        # half written, or of another shape: it has no tokens to count


def read_new(path: str, known: Any, needle: re.Pattern[bytes], parse: Parse) -> tuple[list[Answer], int, str, str]:
    """What was written in `path` since the last reading (`known`, or None): its answers, and where
    and in what state the next one goes on."""
    found: list[Answer] = []
    name = os.path.basename(path)
    with open(path, "rb") as fh:
        offset, state = 0, {}
        if known and known["offset"] <= os.fstat(fh.fileno()).st_size and _mark(fh, known["offset"]) == known["mark"]:
            offset, state = known["offset"], json.loads(known["state"])
        fh.seek(offset)
        rest = b""
        while block := fh.read(BLOCK):
            rest += block
            cut = rest.rfind(b"\n") + 1
            if cut:
                _pick(rest[:cut], needle, parse, state, name, found)
                offset, rest = offset + cut, rest[cut:]
        saved = json.dumps(state)
        if rest:      # a last line with no end yet: counted now, and read again when it has one
            _pick(rest, needle, parse, state, name, found)
        return found, offset, _mark(fh, offset), saved


class Reading:
    """One pass over every log, into the history."""

    def __init__(self, conn: sqlite3.Connection, keep_days: int | None, now: float):
        self.conn, self.now, self.new, self.failed = conn, now, 0, 0
        self.floor = usage_history.floor(conn, keep_days, now)
        self.known = usage_history.files(conn)
        self.seen: set[str] = set()

    def keep(self, path: str, size: int, mtime_ns: int, found: list[Answer], offset: int, mark: str, state: str) -> None:
        # In one transaction: an answer is never in the history without its file saying it was read.
        self.conn.execute("BEGIN IMMEDIATE")
        self.new += usage_history.add(self.conn, found, self.floor)
        usage_history.remember(self.conn, path, size, mtime_ns, offset, mark, state)
        self.conn.commit()

    def file(self, path: str, size: int, mtime_ns: int, needle: re.Pattern[bytes], parse: Parse) -> None:
        self.seen.add(path)
        known = self.known.get(path)
        if known and (known["size"], known["mtime_ns"]) == (size, mtime_ns):
            return
        if not known and mtime_ns < self.floor * 3600e9:
            return          # nothing in it is as new as what is kept
        try:
            self.keep(path, size, mtime_ns, *read_new(path, known, needle, parse))
        except OSError as exc:       # another program has it: it is read the next time
            self.failed += 1
            _log.info("A usage log could not be read (%s)", type(exc).__name__)

    def folder(self, root: Path, needle: re.Pattern[bytes], parse: Parse) -> None:
        stack = [str(root)] if root.is_dir() else []
        while stack:
            try:
                with os.scandir(stack.pop()) as found:
                    entries = list(found)
            except OSError:
                continue        # it went away in the middle, or is closed to Huo
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    elif entry.name.endswith(".jsonl"):
                        st = entry.stat()
                        if self.now - st.st_mtime < 2 * 86400:
                            # Windows keeps a copy of the size and the date in the folder, and it only
                            # follows when the program that writes closes the file: ask for the real ones.
                            st = os.stat(entry.path)
                        self.file(entry.path, st.st_size, st.st_mtime_ns, needle, parse)
                except OSError:
                    continue    # deleted since the folder was listed


_CLAUDE_NEEDLE = re.compile(rb'"usage"')
_CODEX_NEEDLE = re.compile(rb'"(?:token_count|token_usage_record|turn_context|session_meta)"')
_GEMINI_NEEDLE = re.compile(rb'"ts"')


def read_claude_code(home: Path, reading: Reading) -> None:
    reading.folder(home / "projects", _CLAUDE_NEEDLE, _claude_line)


def read_codex(home: Path, reading: Reading) -> None:
    for name in ("sessions", "archived_sessions"):      # one he archives moves from one to the other
        reading.folder(home / name, _CODEX_NEEDLE, _codex_line)


def read_gemini(data_dir: Path, reading: Reading) -> None:
    path = data_dir / GEMINI_LOG
    if path.is_file():
        st = path.stat()
        reading.file(str(path), st.st_size, st.st_mtime_ns, _GEMINI_NEEDLE, _gemini_line)


def read_opencode(path: Path, reading: Reading) -> None:
    """OpenCode keeps its messages in a database: only the rows changed since the last reading."""
    if not path.is_file():
        return
    name, wal = str(path), Path(str(path) + "-wal")
    reading.seen.add(name)
    sizes = [path.stat(), *([wal.stat()] if wal.is_file() else [])]
    size, mtime_ns = sum(s.st_size for s in sizes), max(s.st_mtime_ns for s in sizes)
    known = reading.known.get(name)
    if known and (known["size"], known["mtime_ns"]) == (size, mtime_ns):
        return
    since = known["offset"] if known else 0
    query = """
        select time_updated, json_extract(data, '$.time.created'), json_extract(data, '$.model.providerID'),
               json_extract(data, '$.model.id'), json_extract(data, '$.tokens.input'), json_extract(data, '$.tokens.output'),
               json_extract(data, '$.tokens.reasoning'), json_extract(data, '$.tokens.cache.read'),
               json_extract(data, '$.tokens.cache.write')
        from session_message where time_updated >= ? and json_extract(data, '$.tokens') is not null
    """
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            rows = con.execute(query, (since,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        if "no such" not in str(exc):       # busy or broken: the next time
            reading.failed += 1
            _log.info("OpenCode's database could not be read (%s)", type(exc).__name__)
            return
        rows = []       # an older OpenCode, which kept its messages elsewhere
    found = []
    for _, created, provider, model, fresh, output, reasoning, read, write in rows:
        agent = "local" if str(provider or "").lower() in LOCAL_PROVIDERS else "opencode"
        full = f"{provider}/{model}" if provider else str(model or "")
        # A fork copies its messages with other names: the moment and the model tell which one it is.
        found.append(answer(("opencode", created, full), _n(created) / 1000, agent, full, fresh=_n(fresh), read=_n(read),
                            write=_n(write), output=_n(output) + _n(reasoning)))
    reading.keep(name, size, mtime_ns, found, max([since, *(int(r[0]) for r in rows)]), "", "{}")


def collect(claude_home: Path, codex_home: Path, opencode_db: Path, *, data_dir: Path, keep_days: int | None = 365,
            now: float | None = None) -> dict:
    """Bring the history up to date with the logs. Slow the first time: never in a request."""
    now = time.time() if now is None else now
    with db.connect(data_dir) as conn:
        reading = Reading(conn, keep_days, now)
        read_claude_code(claude_home, reading)
        read_codex(codex_home, reading)
        read_opencode(opencode_db, reading)
        read_gemini(data_dir, reading)
        usage_history.settle(conn, reading.seen, keep_days, now, whole=not reading.failed)
    return {"new": reading.new, "failed": reading.failed}


def record_gemini(data_dir: Path, model: str, tokens: dict, source: str = "task",
                  ts: float | None = None) -> bool:
    """Append one agy run's token counts (numbers and the model name only).

    `tokens` is agy's `usage` object, from `agy -p --output-format stream-json`
    (input_tokens, output_tokens, thinking_tokens, cache_read_tokens) or from
    ACP (inputTokens, outputTokens, thoughtTokens, cachedReadTokens). In both,
    the input count leaves out the cached input (checked 2026-11-25: input +
    output + cache read = total).
    """
    if not isinstance(tokens, dict):
        return False

    def num(*keys: str) -> int:
        for key in keys:
            if tokens.get(key) is not None:
                try:
                    return max(0, int(tokens[key]))
                except (TypeError, ValueError):
                    return 0
        return 0

    row = {"ts": ts or time.time(), "model": str(model or "?")[:100], "source": source,
           "input": num("input_tokens", "inputTokens"), "output": num("output_tokens", "outputTokens"),
           "thinking": num("thinking_tokens", "thoughtTokens"),
           "cache_read": num("cache_read_tokens", "cachedReadTokens")}
    if not any(row[k] for k in ("input", "output", "thinking", "cache_read")):
        return False
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        with _gemini_lock, open(data_dir / GEMINI_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        return False
    return True


def human(n: int) -> str:
    for unit, size in (("B", 1_000_000_000), ("M", 1_000_000), ("k", 1_000)):
        if n >= size:
            return f"{n / size:.1f}{unit}".replace(".0", "")
    return str(n)
