"""Example 1 of 3: a tool that only reads.

Copy this file to your tools folder, enable `git_status` on the Tools page,
and a local model with a folder selected can ask what changed in it.
See docs/build-your-own-tool.md for the line-by-line explanation.
"""
import subprocess

from baton.user_tool import tool


@tool(
    name="git_status",
    description="Show the current git branch and which files are changed, staged or untracked "
                "in the selected folder. Use it before talking about the state of the repository.",
    risk="read",
    needs_workspace=True,
    timeout=20,
)
def git_status(args, ctx):
    done = subprocess.run(
        ["git", "status", "--short", "--branch"],
        cwd=ctx.workspace, capture_output=True, text=True, timeout=15,
    )
    if done.returncode != 0:
        return "git could not answer: " + done.stderr.strip()[:500]
    return done.stdout.strip() or "Clean: nothing to commit."
