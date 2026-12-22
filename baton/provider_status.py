"""HX-08: does the provider itself say it has a problem right now?

Read from the public status pages of Claude and OpenAI (the `api/v2/summary.json` that
Statuspage and the pages compatible with it offer), when he opens Quotas or a chat fails. No key,
no account and nothing of his goes with the request. What cannot be read is "unknown": a status
page that does not answer says nothing about the service, and "ok" is only the provider's word.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from . import secret_scrub

_log = logging.getLogger(__name__)

# agent: (who, its status page, the part of it this agent uses, when the page has it)
SOURCES = {
    "claude-code": ("Claude", "https://status.claude.com", "claude code"),
    "codex": ("OpenAI", "https://status.openai.com", "codex"),
}
KEEP = 300              # seconds a reading is good for
KEEP_BAD = 60           # and one that failed
MAX_BYTES = 1_000_000
_PART = {"operational": "ok", "under_maintenance": "maintenance", "degraded_performance": "minor",
         "partial_outage": "major", "major_outage": "critical"}
_WHOLE = {"none": "ok", "minor": "minor", "major": "major", "critical": "critical", "maintenance": "maintenance"}


async def fetch(url: str) -> dict[str, Any] | None:
    """The page's summary, or None when it cannot be read. Never follows a redirect elsewhere."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0), follow_redirects=False) as client:
            async with client.stream("GET", url, headers={"Accept": "application/json", "User-Agent": "Huo"}) as answer:
                if answer.status_code != 200:
                    return None
                body = b""
                async for piece in answer.aiter_bytes():
                    body += piece
                    if len(body) > MAX_BYTES:
                        return None
        data = httpx.Response(200, content=body).json()
    except (httpx.HTTPError, ValueError) as exc:
        _log.info("Could not read a provider's status page (%s)", type(exc).__name__)
        return None
    return data if isinstance(data, dict) else None


def _line(value: Any) -> str:
    return secret_scrub.scrub(" ".join(str(value or "").split()))[:160]


def _link(value: Any, page: str) -> str:
    """An incident's page, if it is on the provider's own status page or its short links; else the page."""
    parts = urlparse(str(value or ""))
    return str(value) if parts.scheme == "https" and parts.hostname in (urlparse(page).hostname, "stspg.io") else page


def read(agent: str, data: dict[str, Any] | None) -> dict[str, Any]:
    """{"agent", "who", "state", "part", "title", "url"}. `state`: ok, maintenance, minor, major,
    critical or unknown. With the agent's own part on the page, its state is the one that counts."""
    who, page, part = SOURCES[agent]
    out = {"agent": agent, "who": who, "state": "unknown", "part": "", "title": "", "url": page}
    if not data:
        return out
    status = data.get("status") if isinstance(data.get("status"), dict) else {}
    out["state"] = _WHOLE.get(str(status.get("indicator")), "unknown")
    rows = [c for c in data.get("components") or [] if isinstance(c, dict)]
    own = next((c for c in rows if str(c.get("name") or "").strip().casefold() == part), None)
    if own is not None and str(own.get("status")) in _PART:
        out["state"], out["part"] = _PART[str(own["status"])], _line(own.get("name"))
    if out["state"] in ("ok", "unknown"):
        return out
    open_ones = [i for i in data.get("incidents") or [] if isinstance(i, dict) and i.get("name")]
    named = [i for i in open_ones if own is not None and any(
        isinstance(c, dict) and c.get("id") and c.get("id") == own.get("id") for c in i.get("components") or [])]
    if named or open_ones:
        first = (named or open_ones)[0]
        out["title"], out["url"] = _line(first["name"]), _link(first.get("shortlink"), page)
    return out


@dataclass
class ProviderStatus:
    """The last reading of each page. Two who ask at once share one request."""
    at: dict[str, float] = field(default_factory=dict)
    last: dict[str, dict[str, Any]] = field(default_factory=dict)
    _locks: dict[str, asyncio.Lock] = field(default_factory=dict)

    async def get(self, agent: str) -> dict[str, Any]:
        async with self._locks.setdefault(agent, asyncio.Lock()):
            known = self.last.get(agent)
            keep = KEEP if known and known["state"] != "unknown" else KEEP_BAD
            if known is None or time.time() - self.at[agent] > keep:
                self.last[agent] = known = read(agent, await fetch(SOURCES[agent][1] + "/api/v2/summary.json"))
                self.at[agent] = time.time()
            return {**known, "at": self.at[agent]}
