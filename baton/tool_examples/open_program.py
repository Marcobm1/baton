"""Example 3 of 3: a tool that starts a program, from a fixed list.

The model chooses a *name* from PROGRAMS. It never supplies a command, a path
or arguments, so the worst it can do is open one of the programs you listed.
`risk="command"` makes Baton ask Allow / Deny every time.
See docs/build-your-own-tool.md.
"""
import os
import subprocess

from baton.user_tool import tool

# Edit this list: a short name the model can use -> what to start.
PROGRAMS = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "explorer": "explorer.exe",
}


@tool(
    name="open_program",
    description="Open one of the owner's allowed desktop programs on this computer. "
                "Only the listed names work; it cannot run commands or open files.",
    risk="command",
    parameters={
        "program": {"type": "string", "enum": ["notepad", "calculator", "explorer"],
                    "description": "Which program to open."},
    },
    required=["program"],
    timeout=15,
)
def open_program(args, ctx):
    name = str(args.get("program") or "")
    target = PROGRAMS.get(name)
    if target is None:                                        # the schema says so, but never trust the caller
        raise ValueError(f"'{name}' is not in the list: {', '.join(PROGRAMS)}.")
    if os.name == "nt":
        os.startfile(target)                                   # the same as a double click
    else:
        subprocess.Popen([target], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    return f"Opened {name}."
