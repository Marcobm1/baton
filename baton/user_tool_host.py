"""Runs one tool from the tools folder in its own process (CH-11).

    python -m baton.user_tool_host <file.py> <tool name>

The call arrives as one JSON object on standard input:
`{"args": {...}, "workspace": "<folder or empty>", "sha256": "<expected>"}`.
One JSON object leaves on standard output: `{"ok": true, "result": "..."}` or
`{"ok": false, "error": "..."}`. Anything the tool prints goes to standard
error instead, so it can never be mistaken for the result.

Baton starts this with the environment agents get (no Baton settings, no
GitHub token) and stops it after the tool's time limit.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace


def main(argv: list[str]) -> int:
    out = sys.stdout
    sys.stdout = sys.stderr           # the tool's own prints must not look like the result

    def reply(**answer) -> int:
        out.write(json.dumps(answer, ensure_ascii=False))
        out.flush()
        return 0 if answer.get("ok") else 1

    try:
        path, name = Path(argv[1]), argv[2]
        call = json.loads(sys.stdin.read() or "{}")
        source = path.read_bytes()
    except (IndexError, OSError, ValueError) as exc:
        return reply(ok=False, error=f"Could not read the tool: {type(exc).__name__}")
    # The owner enabled one exact version of the file. A different one is not run.
    if hashlib.sha256(source).hexdigest() != call.get("sha256"):
        return reply(ok=False, error="The tool file changed after it was enabled. Enable it again.")
    from baton import user_tool
    try:
        exec(compile(source, str(path), "exec"), {"__name__": "baton_user_tool", "__file__": str(path)})
        function = user_tool.FUNCTIONS.get(name)
        if function is None:
            return reply(ok=False, error=f"The file does not define the tool '{name}'.")
        workspace = call.get("workspace") or ""
        ctx = SimpleNamespace(workspace=Path(workspace) if workspace else None)
        result = function(dict(call.get("args") or {}), ctx)
    except Exception as exc:  # the tool's own failure is the answer the model gets
        return reply(ok=False, error=f"{type(exc).__name__}: {exc}"[:2000])
    return reply(ok=True, result="" if result is None else str(result))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
