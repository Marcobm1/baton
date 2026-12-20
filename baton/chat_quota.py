"""TL-20: the quota chip beside the chat's agent and model.

The chat showed no quota until a turn failed on the usage limit. Now, beside
the agent and model chips, "62 % left · resets 14:00": the chat agent's
window with the least left (a fresh 5-hour window does not help while the
week is used up) and that window's reset. The figures are the same readings
the Quotas page shows (`quotas.all_windows`: what the CLIs report themselves,
never a provider credential). A reading older than `OLD_S` also says its age,
and from `WARN_USED` % used the chip takes the warning style.
"""

from __future__ import annotations

import time
from typing import Any

from .task_card import short_duration

OLD_S = 1800          # a reading older than this says its age: a 5-hour window moves fast
WARN_USED = 90.0      # % used from which the chip warns

_PROVIDER = {"claude-code": "claude", "codex": "codex", "gemini": "gemini"}


def provider(agent: str, model: str = "") -> str:
    """The quota a chat with `agent` and `model` spends, or "" for none.

    OpenCode spends its Go plan only with an `opencode-go/` model; a free or a
    local model through it uses no quota."""
    if agent == "opencode":
        return "opencode" if str(model or "").startswith("opencode-go/") else ""
    return _PROVIDER.get(agent, "")


def chip(agent: str, model: str, windows: list[dict[str, Any]], now: float | None = None) -> dict[str, Any] | None:
    """What the chip shows for this chat, or None when nothing is known (no chip).

    `windows` are `quotas.all_windows()` views. The page writes the reset time in
    its own clock and language from `resets_at`; everything else is decided here."""
    want = provider(agent, model)
    own = [v for v in windows if want and v.get("provider") == want]
    if not own:
        return None
    now = time.time() if now is None else now
    tight = min(own, key=lambda v: (v.get("left", 100.0), v.get("resets_in_s") is None))
    age = min(max(0.0, now - float(v.get("seen_at") or now)) for v in own)
    used = float(tight.get("used") or 0.0)
    return {
        "provider": want,
        "kind": tight.get("kind", ""),
        "left": round(float(tight.get("left", 100.0))),
        "used": round(used),
        "resets_at": tight.get("resets_at") if tight.get("resets_in_s") is not None else None,
        "age_s": round(age),
        "age": short_duration(age) if age > OLD_S else "",
        "warn": used >= WARN_USED,
        "exhausted": any(v.get("verdict") == "exhausted" for v in own),
    }
