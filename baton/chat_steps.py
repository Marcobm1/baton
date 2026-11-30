"""Step for you: one step the agent hands to the owner (CH-06).

Some steps an agent must not or cannot do: sign in, type a secret, approve
something in a web page, run a command outside its folder. Instead of asking in
prose, the agent writes a block that the chat draws as a card with Copy, Done
and Skip. Baton never runs what is in it.

For the CLI agents (Claude Code, Codex, Gemini, OpenCode) the block is text in
the answer, the same idea as `NOTE-PROPOSAL:` and `GOAL-DONE` (Marco's choice,
2026-11-30): no tool of Baton's is offered to them, so nothing new can call
into Baton. A local model gets a real tool, `step_for_you`, because there Baton
is the harness (`local_harness.py`).

The block is a fenced code block whose language is `step-for-you`:

    ```step-for-you
    what: Sign in to the GitHub CLI
    why: The push needs your account, and I must not handle credentials.
    where: C:\\IA\\pruebas-opencode
    run: gh auth login
    ```

`what` is required. `run` comes last and may take several lines. A block that
is not closed counts once the answer has ended. The page reads the same
grammar in `chat-common.js` (`splitSteps`); keep the two together.

Done and Skip reach the agent as a message of the owner's, with fixed text
(`answer_text`), so a step never runs anything and never answers an approval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

FENCE = "step-for-you"
KEYS = ("what", "why", "where", "run")
LIMITS = {"what": 200, "why": 600, "where": 300, "run": 4000}
MAX_STEPS = 5               # cards drawn per answer; more is not one step for you
OUTCOMES = ("done", "skipped")

_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*step-for-you[ \t]*$", re.IGNORECASE)
_KEY = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\**(what|why|where|run)\**[ \t]*:[ \t]?(.*)$", re.IGNORECASE)

# Said to Claude Code (appended to its system prompt), to Codex (its developer
# instructions) and, at the end of the first message, to Gemini and OpenCode.
HINT = """\
<huo-steps>
You are working through Huo, the owner's app. If you need the owner to do one step that you must not or cannot do \
yourself (sign in, type a secret, approve something in a web page, run a command outside your folder), do not ask \
for it in prose. Write this block, then end your turn:

```step-for-you
what: <the step, in a few words>
why: <why it is needed and why you cannot do it>
where: <the folder, app or page, if it matters>
run: <the exact command, if there is one; it may take several lines>
```

The owner sees it as a card with Copy, Done and Skip; Huo never runs it. One block per step, only for steps he \
must do. His answer comes as his next message: "Done: <what>" or "Skipped: <what>".
</huo-steps>"""

ANSWERS = {
    "done": "Done: {what}",
    "skipped": "Skipped: {what}. Go on without it if you can, or say what is blocked.",
}


@dataclass(frozen=True)
class Step:
    what: str
    why: str = ""
    where: str = ""
    run: str = ""


def _clean(value: str, key: str) -> str:
    value = value.strip()
    if key == "run":
        # A one-line command the agent wrapped in backticks.
        if "\n" not in value and len(value) > 1 and value[0] == value[-1] == "`":
            value = value.strip("`").strip()
    else:
        value = " ".join(value.split())
    return value[:LIMITS[key]]


def _read(lines: list[str]) -> Step | None:
    fields: dict[str, list[str]] = {key: [] for key in KEYS}
    current = "what"
    for line in lines:
        match = None if current == "run" else _KEY.match(line)
        if match:
            current = match.group(1).lower()
            fields[current].append(match.group(2))
        else:
            fields[current].append(line)
    values = {key: _clean("\n".join(fields[key]), key) for key in KEYS}
    return Step(**values) if values["what"] else None


def parse(text: str) -> list[Step]:
    """The steps in an answer that has ended, in order (at most MAX_STEPS)."""
    found: list[Step] = []
    lines = str(text or "").splitlines()
    i = 0
    while i < len(lines) and len(found) < MAX_STEPS:
        opened = _OPEN.match(lines[i])
        if not opened:
            i += 1
            continue
        fence = opened.group(1)
        close = re.compile(rf"^[ \t]*{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$")
        body: list[str] = []
        i += 1
        while i < len(lines) and not close.match(lines[i]):
            body.append(lines[i])
            i += 1
        i += 1                       # past the closing fence (or the end of the answer)
        step = _read(body)
        if step:
            found.append(step)
    return found


def answer_text(outcome: str, what: str) -> str:
    """What the agent gets when the owner presses Done or Skip: fixed text and the step's name."""
    if outcome not in ANSWERS:
        raise ValueError(f"Unknown outcome: {outcome}")
    return ANSWERS[outcome].format(what=_clean(what, "what") or "the step")
