"""The real Huo of this checkout with an invented past, for the photos of the emulator.

It has an access key, as his has, and its own empty data folder: nothing here is of a real computer. The agents are the
fake ones of tests/. Usage: real_huo.py <port> <folder>
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import uvicorn

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))

from test_agents_phase2 import CLAUDE_CATALOG, CODEX_CATALOG  # noqa: E402

from baton import github, web  # noqa: E402
from baton.config import Settings  # noqa: E402

KEY = "a key of the emulator"
PAST = [
    ("Measuring protocol", "codex", True),
    ("The login fails with a long password", "claude-code", True),
    ("Release notes for the desktop app", "claude-code", False),
    ("Compare two ways to cache the quotas", "codex", False),
    ("Why the queue stopped last night", "claude-code", False),
]
ANSWER = """Found it, and it is fixed.

### What happened

- **The cause:** the form cut the password at 72 bytes and the check did not, so a long one never matched.
- **The change:** both sides now go through `normalise()`, in `auth.py`.

### Checks

- **Tests:** the 65 of the module pass, with two new ones for long passwords.
- **Not tried:** signing in by hand on a phone.

The pull request is ready. Do you want me to merge it?"""


def main() -> None:
    port, folder = int(sys.argv[1]), Path(sys.argv[2])
    patch = pytest.MonkeyPatch()

    async def no_projects(self, force=False):
        return [], []

    patch.setattr(github.Hub, "load", no_projects)
    patch.setattr(web, "find_claude", lambda: "claude")
    patch.setattr(web, "find_codex", lambda: "codex")
    patch.setattr(web, "catalog", lambda agent: {"claude-code": CLAUDE_CATALOG, "codex": CODEX_CATALOG}.get(agent, {}))
    scratch = folder / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    app = web.create_app(Settings(data_dir=folder / "data", lang="en", self_update=False, access_key=KEY, chat_scratch=str(scratch), sandbox_image=""))
    history = app.state.ctx.chat_history
    for title, agent, pinned in reversed(PAST):
        thread = history.create_thread(agent=agent, model="claude-opus-5-6" if agent == "claude-code" else "gpt-6.2-sol", effort="high",
                                       folder_key="scratch", folder_label="scratch", title=title)["id"]
        history.append_message(thread, "user", "Signing in fails when the password is long. Can you look at it?")
        history.append_message(thread, "assistant", ANSWER)
        if pinned:
            history.set_place(thread, pinned=True)
    print(f"Huo on {port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
