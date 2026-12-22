"""HX-69: starts one of his MCP servers for a task of Codex, with values that must not be seen in its command line.

    python -I mcp_start.py <file> <name>

Codex starts this in place of the server and speaks with it through the same standard input and output. `<file>` is
the one `mcp_servers.TaskServers` keeps while the task runs, readable only by him. Standard library only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys


def main(argv: list[str]) -> int:
    try:
        with open(argv[1], encoding="utf-8") as kept:
            server = json.load(kept)["mcpServers"][argv[2]]
        # No window of its own; and then Windows gives it these three only if they are named.
        more = {"creationflags": 0x08000000, "stdin": sys.stdin, "stdout": sys.stdout, "stderr": sys.stderr} if os.name == "nt" else {}
        return subprocess.call([server["command"], *server["args"]], env={**os.environ, **server["env"]}, **more)
    except (OSError, ValueError, KeyError, IndexError) as exc:
        print(f"The MCP server did not start ({type(exc).__name__}).", file=sys.stderr)       # never what the file has
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
