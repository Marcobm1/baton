"""A fake `opencode` CLI for the GN-135 tests (lead, colleague and worker turns).

It stands where `docker run … opencode` would: the test's command builder puts
`--log <file> [--answer <file>] --config-json <inline config>` before the real
`opencode run …` arguments (the config is what Baton passes to the container
as `OPENCODE_CONFIG_CONTENT`). Like the real CLI signed in to OpenCode Go only:

- an agent missing from the config is an error;
- a model whose provider is not `opencode-go`, or not in `enabled_providers`
  when the config sets it, ends with "Model unavailable" (what the HU-05 pilot saw);
- the write agent (`baton-policy-rw`) writes `summary.md` in its folder;
- the answer is a review (when the prompt carries evidence ids), the `--answer`
  file, or a worker report.

Each call appends one JSON line to the log: the `run` arguments and the config.
"""

import json
import pathlib
import re
import sys

SIGNED_IN_PROVIDER = "opencode-go"
REPORT = "BATON_SUMMARY_BEGIN\nWrote Total: 12 into summary.md.\nBATON_SUMMARY_END"


def take(args: list[str], flag: str) -> str:
    if flag not in args:
        return ""
    i = args.index(flag)
    value = args[i + 1]
    del args[i:i + 2]
    return value


def main() -> int:
    args = sys.argv[1:]
    log = take(args, "--log")
    answer_file = take(args, "--answer")
    config = json.loads(take(args, "--config-json") or "{}")
    if not args or args[0] != "run":
        print(f"unexpected command: {args[:1]}", file=sys.stderr)
        return 2
    agent = args[args.index("--agent") + 1] if "--agent" in args else ""
    model = args[args.index("-m") + 1] if "-m" in args else ""
    # A colleague's prompt arrives on stdin and its answer is read as JSON events; a worker's is the last argument.
    events = "--format" in args
    prompt = sys.stdin.read() if events else args[-1]
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"args": args if events else args[:-1], "config": config}) + "\n")

    if agent not in config.get("agents", {}):
        print(f"Agent {agent!r} not found", file=sys.stderr)
        return 1
    provider = model.split("/", 1)[0]
    enabled = config.get("enabled_providers")
    if provider != SIGNED_IN_PROVIDER or (enabled is not None and provider not in enabled):
        print(f"Error: Model unavailable: {model}", file=sys.stderr)
        return 1

    if agent == "baton-policy-rw":
        pathlib.Path("summary.md").write_text("Total: 12", encoding="utf-8")
    cited = sorted(set(re.findall(r'"evidence_id": "(ev:[^"]+)"', prompt)))
    if cited:
        criteria = sorted(set(re.findall(r'"criterion_id": "([^"]+)"', prompt)))
        answer = json.dumps({"summary": "Checked against the host evidence.", "findings": [
            {"criterion_id": c, "passed": True, "evidence_ids": cited, "summary": "ok"} for c in criteria]})
    elif answer_file:
        answer = pathlib.Path(answer_file).read_text(encoding="utf-8")
    else:
        answer = REPORT
    if events:
        answer = json.dumps({"type": "text", "part": {"type": "text", "id": "p1", "messageID": "m1", "text": answer}})
    print(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
