"""Example 2 of 3: a tool that writes, so Baton asks you first.

`risk="write"` is the whole difference with example 1: every call stops at
an Allow / Deny card that shows the exact arguments, and nothing runs until
you answer. See docs/build-your-own-tool.md.
"""
from baton.user_tool import tool

FILE = "TODO.md"


@tool(
    name="add_todo",
    description="Add one line to the TODO.md list in the selected folder. Use it when the owner "
                "asks to remember or note down something to do later.",
    risk="write",
    needs_workspace=True,
    parameters={
        "text": {"type": "string", "description": "The thing to do, in one short line."},
    },
    required=["text"],
)
def add_todo(args, ctx):
    text = " ".join(str(args.get("text") or "").split())      # one line, no stray spaces
    if not 3 <= len(text) <= 200:
        raise ValueError("The note must be between 3 and 200 characters.")
    path = ctx.workspace / FILE                                # always this file, never a path from the model
    with open(path, "a", encoding="utf-8") as todo:
        todo.write(f"- [ ] {text}\n")
    return f"Added to {FILE}: {text}"
