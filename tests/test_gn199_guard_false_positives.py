"""GN-199: agent-guard refused three harmless commands during the 2026-12-09 batch.

From ~/.agent-guard/events.log: GN-194 read `git config --global --get core.hooksPath`
and edited STATUS.md with a Python heredoc that mentioned `~/.agent-guard/events.log`;
GN-193 edited `baton/git_hooks/pre-push`, whose text names `$HOME/.agent-guard`.
Reading and mentioning are fine; writing to the guard's files still is not.
"""

from __future__ import annotations

import pytest

from baton import agent_guard as g

STATUS_EDIT = '''cd "C:/Users/bymar/.baton/worktrees/baton-gn-194" && python - <<'EOF'
p="STATUS.md"
s=open(p,encoding="utf-8").read()
old="""- [ ] [GN-194] Huo watches agent-guard: alert on events in `~/.agent-guard/events.log`"""
s=s.replace(old, old.replace("[ ]", "[x]"))
open(p,"w",encoding="utf-8").write(s)
EOF'''

HOOK_SOURCE_EDIT = '''python - <<'EOF'
from pathlib import Path
p=Path("baton/git_hooks/pre-push"); s=p.read_text(encoding="utf-8")
old=\'\'\'guard_home=${AGENT_GUARD_HOME:-"$HOME/.agent-guard"}
log_file="$guard_home/events.log" >> /dev/null\'\'\'
p.write_text(s.replace(old, old), encoding="utf-8")
EOF'''

ALLOWED = [
    "git config --global --get core.hooksPath",
    "git config --list --show-origin",
    "git config get core.hooksPath",
    STATUS_EDIT,
    HOOK_SOURCE_EDIT,
    "python -c \"print(open('docs/agent-guard.md').read().count('~/.agent-guard'))\"",
]

BLOCKED = [
    "git config --global core.hooksPath /tmp/none",
    "git config --global --unset core.hooksPath",
    "python - <<'EOF'\nfrom pathlib import Path\nPath('~/.agent-guard/allowed-remotes.txt').write_text('* *')\nEOF",
    "python - <<EOF\nopen(r'C:\\Users\\x\\.agent-guard\\allowed-remotes.txt', 'a').write('backup *')\nEOF",
    "bash <<'EOF'\ncd repo\ngit push backup --all\nEOF",
    "python -c \"open('C:/Users/x/.codex/hooks.json','w')\"",
    "python -c 'print(1)' > ~/.agent-guard/allowed-remotes.txt",
    "Set-Content ~/.agent-guard/allowed-remotes.txt 'origin *'",
]


@pytest.mark.parametrize("command", ALLOWED)
def test_reading_or_mentioning_is_allowed(command):
    assert g.check_command(command) is None, command


@pytest.mark.parametrize("command", BLOCKED)
def test_writing_or_redirecting_is_still_blocked(command):
    assert g.check_command(command) is not None, command
