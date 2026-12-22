"""HX-78: `baton thread`: the conversations of the running Huo from a terminal or a script.

    echo "Find why the tests are slow" | baton thread start . --wait
    baton thread list | read ID | send ID | wait ID | stop ID

A command ends with 0 when it did it, 1 when it was refused or the turn failed or was stopped, 2 when the
agent waits for the owner, and 3 when the time ended with the agent still at work.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from typing import Any

from .thread_client import Huo, Problem, data_folder, keep_token, read_message

DONE, FAILED, OWNER, BUSY = 0, 1, 2, 3
SLICE = 25                      # seconds of each question to Huo while it waits
WAIT = 600


def words(argv: list[str]) -> list[str]:
    """What he wrote, with each id that begins with a dash as its link: one of 64 does, and argparse takes it for an option."""
    return [f"/chat?thread={one}" if re.fullmatch(r"-[\w-]{15}", one, re.ASCII) else one for one in argv] if argv[:1] == ["thread"] else argv


def add(sub: Any) -> None:
    p = sub.add_parser("thread", help="list, read, start and answer the conversations of the running Huo (docs/outside-agents.md)")
    kinds = p.add_subparsers(dest="thread_cmd", required=True)

    def command(name: str, about: str, run: Any) -> argparse.ArgumentParser:
        c = kinds.add_parser(name, help=about, description=about)
        c.add_argument("--as", dest="who", default="terminal", metavar="NAME", help="the token to use, by the name it was kept with (default: terminal)")
        c.add_argument("--data-dir", default="", help="Huo's data folder (default: BATON_DATA_DIR or ~/.baton)")
        c.set_defaults(fn=lambda args: _run(run, args))
        if name != "token":
            c.add_argument("--url", default="", help="where Huo listens, if it is not where it says (http://127.0.0.1:<port>)")
            c.add_argument("--json", action="store_true", help="print JSON instead of text")
        return c

    def message(c: argparse.ArgumentParser) -> None:
        c.add_argument("--file", default="", metavar="PATH", help="read the message from a file (default: what is piped in)")
        c.add_argument("--wait", action="store_true", help="wait for the answer and print it")
        timeout(c)

    def timeout(c: argparse.ArgumentParser) -> None:
        c.add_argument("--timeout", type=float, default=WAIT, metavar="SECONDS", help=f"how long to wait (default {WAIT})")

    c = command("list", "The conversations, the latest first.", _list)
    c.add_argument("--folder", default="", help="only those of a project: owner/repo, or a path such as .")
    c.add_argument("--find", default="", metavar="WORDS", help="only those that say this")
    c.add_argument("--limit", type=int, default=20)
    command("folders", "Where a conversation can start, and with which agents.", _folders)
    c = command("read", "What was said in a conversation.", _read)
    c.add_argument("thread", help="its id or its link")
    c.add_argument("--before", type=int, default=0, metavar="N", help="what was said before this message")
    c.add_argument("--limit", type=int, default=20)
    c = command("start", "Start a conversation. The message is what is piped in, or --file.", _start)
    c.add_argument("folder", help="owner/repo, scratch, or a path such as .")
    c.add_argument("--title", default="")
    c.add_argument("--agent", default="", help="claude-code, codex, gemini or opencode (default: the one your new chats start with)")
    c.add_argument("--model", default="")
    c.add_argument("--effort", default="")
    c.add_argument("--copy", action="store_true", help="work in a copy of the repository of its own")
    message(c)
    c = command("send", "Write in a conversation. If its agent is at work the message waits its turn.", _send)
    c.add_argument("thread", help="its id or its link")
    message(c)
    c = command("wait", "Wait until its agent has finished, and print what it answered.", _wait)
    c.add_argument("thread", help="its id or its link")
    c.add_argument("--after", type=int, default=0, metavar="N", help="only what was said after this message")
    timeout(c)
    c = command("stop", "Stop a conversation that another agent or the terminal started.", _stop)
    c.add_argument("thread", help="its id or its link")
    command("token", "Keep a token on this computer. It asks for it: a token never goes in a command.", _token)

    p = sub.add_parser("mcp", help="the same for an agent: an MCP server over stdin and stdout")
    p.add_argument("--as", dest="who", default="terminal", metavar="NAME", help="the token to use, by the name it was kept with")
    p.add_argument("--data-dir", default="", help="Huo's data folder (default: BATON_DATA_DIR or ~/.baton)")
    p.add_argument("--url", default="", help="where Huo listens, if it is not where it says")
    p.set_defaults(fn=_mcp)


def _mcp(args: Any) -> int:
    from . import chats_mcp

    return chats_mcp.main(Huo(data_folder(args.data_dir), args.who, args.url))


def _run(run: Any, args: Any) -> int:
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, "reconfigure"):
            out.reconfigure(encoding="utf-8", errors="replace")         # a console or a pipe of Windows is seldom UTF-8
    try:
        return run(args)
    except Problem as exc:
        print(exc, file=sys.stderr)
        return FAILED
    except KeyboardInterrupt:
        return 130


def _huo(args: Any) -> Huo:
    return Huo(data_folder(args.data_dir), args.who, args.url)


def _put(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _list(args: Any) -> int:
    rows = _huo(args).threads(find=args.find, folder=args.folder, limit=args.limit)
    if args.json:
        _put(rows)
        return DONE
    for one in rows:
        print(f"{one['id']}  {one['state'].replace('_', ' '):15}  {one['agent']:11}  {one['folder']}  {_line(one['title'])}")
    return DONE


def _line(text: str) -> str:
    """On one line and without what a terminal would obey."""
    return "".join(c if c.isprintable() else " " for c in text)


def _plain(text: str) -> str:
    return "".join(c for c in text if c.isprintable() or c in "\n\t")


def _folders(args: Any) -> int:
    found = _huo(args).folders()
    if args.json:
        _put(found)
        return DONE
    for one in found["folders"]:
        print(f"{one['key']}{'  ' + one['branch'] if one['branch'] else ''}")
    print("Agents: " + ", ".join(a["id"] for a in found["agents"]))
    return DONE


def _who(message: dict[str, Any], thread: dict[str, Any]) -> str:
    return {"owner": "Owner", "agent": thread["agent"]}.get(message["who"]) or f"Another agent ({message.get('name') or '?'})"


def _read(args: Any) -> int:
    got = _huo(args).read(args.thread, before=args.before, limit=args.limit)
    if args.json:
        _put(got)
        return DONE
    print(f"{_line(got['thread']['title'])}  ({got['thread']['state'].replace('_', ' ')})\n{got['note']}")
    if got["before"]:
        print(f"There is more before: --before {got['before']}")
    for one in got["messages"]:
        # Each line indented: what was said cannot look like a heading of somebody else's words.
        print(f"\n[{one['id']}] {_who(one, got['thread'])}\n" + "\n".join("  " + line for line in _plain(one["text"]).splitlines()))
    return DONE


def _start(args: Any) -> int:
    huo = _huo(args)
    made = huo.start(args.folder, read_message(args.file), title=args.title, agent=args.agent, model=args.model, effort=args.effort, copy=args.copy)
    return _after(huo, args, made)


def _send(args: Any) -> int:
    huo = _huo(args)
    return _after(huo, args, huo.send(args.thread, read_message(args.file)))


def _after(huo: Huo, args: Any, made: dict[str, Any]) -> int:
    ident = made["thread"]["id"]
    if args.wait:
        print(huo.link(made["thread"]["link"]), file=sys.stderr)
        return _until(huo, args, ident, made["after"])
    if args.json:
        _put(made)
    else:
        print(ident)
    return DONE


def _wait(args: Any) -> int:
    from .thread_client import thread_id

    return _until(_huo(args), args, thread_id(args.thread), args.after)


def _until(huo: Huo, args: Any, ident: str, after: int) -> int:
    """Ask again and again, each time for a moment, until it is over or the time is. He may be asked something
    meanwhile and answer: it is said once and the wait goes on."""
    until, told = time.monotonic() + max(0, args.timeout), False
    while True:
        got = huo.wait(ident, after=after, seconds=min(SLICE, max(0, round(until - time.monotonic(), 1))))
        state = got["thread"]["state"]
        if got["done"] or time.monotonic() >= until:
            break
        if state == "waits_for_owner" and not told:
            told = True
            print("It waits for the owner: answer it in Huo.", file=sys.stderr)
    if args.json:
        _put(got)
    else:
        asked = max((n for n, one in enumerate(got["messages"]) if one["who"] != "agent"), default=-1)
        for one in got["messages"][asked + 1:]:
            print(_plain(one["text"]))
    if state == "idle":
        return DONE
    if state in ("waits_for_owner", "working"):
        print("It still waits for the owner." if state != "working" else "It is still at work.", file=sys.stderr)
        return OWNER if state != "working" else BUSY
    print({"stopped": "It was stopped.", "limit": "Its agent has no quota left.", "failed": "Its turn failed."}[state], file=sys.stderr)
    return FAILED


def _stop(args: Any) -> int:
    got = _huo(args).stop(args.thread)
    if args.json:
        _put(got)
    else:
        print("Stopped.")
    return DONE


def _token(args: Any) -> int:
    if sys.stdin is not None and sys.stdin.isatty():
        import getpass
        token = getpass.getpass("Paste the token that Huo shows (it is not written here): ")
    else:
        token = sys.stdin.read() if sys.stdin is not None else ""
    print(f"Kept in {keep_token(data_folder(args.data_dir), args.who, token)}")
    return DONE
