"""A stand-in for `docker run` in tests (GN-181). No Docker here.

Prints one `ARGV=` line with the `docker` arguments it got, one `ENV=` line
saying whether Baton or GitHub secrets reached the `docker` client, then
"runs" the command after the image: `sleep N` sleeps, anything else is echoed
as `RAN=<command>`. Exits with the code in `exit N`, else 0.
"""

import json
import os
import sys
import time

args = sys.argv[1:]
print("ARGV=" + json.dumps(args), flush=True)
print("ENV=" + " ".join(os.environ.get(k, "STRIPPED") for k in ("BATON_ACCESS_KEY", "GITHUB_TOKEN")), flush=True)
command = args[-1] if len(args) >= 3 and args[-3:-1] == ["sh", "-c"] else ""
if command.startswith("sleep "):
    time.sleep(float(command.split()[1]))
elif command.startswith("exit "):
    sys.exit(int(command.split()[1]))
print("RAN=" + command, flush=True)
