"""HX-72: the text of the files of a folder that git cannot search. Run apart by `text_search.py`,
which stops it: an expression can take for ever on one line. Standard library only.

It reads one JSON from its input and prints what `git grep -n -z` prints: the name, the number of
the line and the line, with each match between `start` and `end`.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys


def glob(said: str) -> str:
    """A pattern of git's kind (":(glob)") as an expression."""
    out, i = "", 0
    while i < len(said):
        if said.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif said.startswith("**", i):
            out, i = out + ".*", i + 2
        else:
            out += {"*": "[^/]*", "?": "[^/]"}.get(said[i], re.escape(said[i]))
            i += 1
    return out


def main() -> int:
    ask = json.loads(sys.stdin.buffer.read())
    try:
        find = re.compile(ask["pattern"], 0 if ask["case"] else re.IGNORECASE)
    except (re.error, OverflowError, RecursionError) as exc:
        sys.stderr.write(f"regex: {exc}")
        return 2
    only, skip = ([re.compile(glob(one) + r"\Z", re.IGNORECASE) for one in ask[key]] for key in ("only", "skip"))
    start, end, out = ask["start"].encode(), ask["end"].encode(), sys.stdout.buffer
    for name in ask["names"]:
        if (only and not any(one.match(name) for one in only)) or any(one.match(name) for one in skip):
            continue
        path = os.path.join(ask["root"], *name.split("/"))
        try:
            about = os.lstat(path)
            if not stat.S_ISREG(about.st_mode) or about.st_size > ask["biggest"]:
                continue
            with open(path, "rb") as f:
                data = f.read(ask["biggest"])
        except OSError:                          # gone since its name was read, or not his to read
            continue
        if b"\0" in data[:8000]:
            continue
        found = 0
        for number, line in enumerate(data.decode("utf-8", "replace").split("\n"), 1):
            line = line.removesuffix("\r")
            at, parts = 0, []
            for hit in find.finditer(line):
                if hit.end() > hit.start():
                    parts += [line[at:hit.start()].encode(), start, hit.group().encode(), end]
                    at = hit.end()
                elif not parts:
                    parts.append(b"")            # an expression of nothing still finds the line
            if parts:
                out.write(b"%s\0%d\0%s%s\n" % (name.encode("utf-8", "surrogateescape"), number, b"".join(parts), line[at:].encode()))
                found += 1
                if found >= ask["each"]:
                    break
        out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
