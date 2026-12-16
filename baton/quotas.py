"""Subscription quota windows (5-hour and weekly) for AI coding tools.

Sources, all local and passive (Baton never reads or sends your credentials):
  * Codex: the rate-limit snapshots Codex itself writes in its session logs
    (~/.codex/sessions/**/*.jsonl, "token_count" events).
  * Claude Code: the official status line JSON (rate_limits.five_hour /
    seven_day), saved by `baton statusline`, or the same numbers from a
    scheduled `claude -p` ping (see ping.py); both go to claude-usage.json.
  * OpenCode Go: its documented usage endpoint, only if you put your Go key
    in BATON_OPENCODE_GO_KEY (the one exception to the rule above; optional).
    The answer (percentages and dates, never the key) goes to opencode-go.json.
  * Gemini (Antigravity CLI): what `agy -p /usage` reports itself (no model
    is asked), saved by ping.fetch_gemini_quota() in gemini-quota.json.
The newest reading of each window wins.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FIVE_HOURS = 300
WEEK = 7 * 24 * 60
MONTH = 30 * 24 * 60  # OpenCode Go's monthly allowance: a paid period, about 30 days
MINUTES = {"5h": FIVE_HOURS, "week": WEEK, "month": MONTH}
GO_USAGE_URL = "https://opencode.ai/inference/go/v1/usage"


@dataclass
class Window:
    provider: str          # "claude", "codex", ...
    kind: str              # "5h" | "week" | "month"
    used: float            # percent 0-100 at the time it was seen
    resets_at: float | None  # unix seconds
    seen_at: float         # unix seconds of the reading
    source: str            # "codex-logs" | "statusline" | "manual"
    plan: str = ""

    @property
    def minutes(self) -> int:
        return MINUTES[self.kind]

    def view(self, now: float | None = None) -> dict[str, Any]:
        now = now or time.time()
        expired = self.resets_at is not None and self.resets_at <= now
        used = 0.0 if expired else max(0.0, min(100.0, self.used))
        left_s = None if self.resets_at is None or expired else self.resets_at - now
        elapsed_pct = None
        pace = None
        if left_s is not None:
            total = self.minutes * 60
            elapsed_pct = max(0.0, min(100.0, 100 * (total - left_s) / total))
            pace = used - elapsed_pct  # >0 burning faster than an even spread
        if expired:
            verdict = "reset"
        elif pace is None:
            verdict = "unknown"
        elif used >= 95:
            verdict = "exhausted"
        elif pace > 15:
            verdict = "fast"
        elif pace < -25:
            verdict = "spare"
        else:
            verdict = "ok"
        return {
            "provider": self.provider,
            "kind": self.kind,
            "used": round(used, 1),
            "left": round(100 - used, 1),
            "resets_at": self.resets_at,
            "resets_in_s": left_s,
            "elapsed_pct": None if elapsed_pct is None else round(elapsed_pct, 1),
            "pace": None if pace is None else round(pace, 1),
            "verdict": verdict,
            "seen_at": self.seen_at,
            "age_s": now - self.seen_at,
            "source": self.source,
            "plan": self.plan,
            "expired_reading": expired,
        }


# ---------------------------------------------------------------- Codex logs

def _iso_to_ts(value: str) -> float:
    from datetime import datetime

    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


_codex_file_cache: dict[tuple[str, int, int], tuple[Window, ...]] = {}
_CODEX_CACHE_MAX = 128


def _scan_jsonl_with_mtime(folder: Path) -> list[tuple[int, int, str]]:
    """Collect (mtime_ns, size, path_str) for *.jsonl under folder via os.scandir."""
    out: list[tuple[int, int, str]] = []
    stack = [str(folder)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.name.endswith(".jsonl"):
                            st = entry.stat(follow_symlinks=True)
                            out.append((st.st_mtime_ns, st.st_size, entry.path))
                    except OSError:
                        continue
        except OSError:
            continue
    out.sort(key=lambda item: item[0], reverse=True)
    return out


def _parse_codex_rate_limits_from_lines(lines: list[str], mtime_s: float) -> dict[str, Window]:
    best: dict[str, Window] = {}
    for line in reversed(lines):
        if '"rate_limits"' not in line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        rl = (ev.get("payload") or {}).get("rate_limits") or {}
        if rl.get("limit_id") not in (None, "codex"):
            continue
        try:
            seen = _iso_to_ts(ev.get("timestamp", ""))
        except ValueError:
            seen = mtime_s
        for key in ("primary", "secondary"):
            w = rl.get(key)
            if not isinstance(w, dict) or w.get("used_percent") is None:
                continue
            mins = int(w.get("window_minutes") or 0)
            kind = "5h" if mins and mins <= FIVE_HOURS else "week"
            if kind not in best or best[kind].seen_at < seen:
                best[kind] = Window(
                    "codex", kind, float(w["used_percent"]),
                    float(w["resets_at"]) if w.get("resets_at") else None,
                    seen, "codex-logs", str(rl.get("plan_type") or ""),
                )
        if len(best) == 2:
            break
    return best


def _codex_windows_in_file(path_str: str, mtime_ns: int, size: int) -> tuple[Window, ...]:
    cache_key = (path_str, mtime_ns, size)
    cached = _codex_file_cache.get(cache_key)
    if cached is not None:
        return cached
    if size == 0:
        found: tuple[Window, ...] = ()
    else:
        mtime_s = mtime_ns / 1_000_000_000.0
        best: dict[str, Window] = {}
        try:
            with open(path_str, "rb") as fh:
                # Read from EOF in expanding chunks: rate_limits usually sits near the tail.
                chunk = 65536
                while True:
                    read_size = min(size, chunk)
                    fh.seek(size - read_size)
                    raw = fh.read(read_size)
                    if b'"rate_limits"' in raw:
                        text = raw.decode("utf-8", errors="replace")
                        lines = text.splitlines()
                        if read_size < size and lines:
                            lines = lines[1:]  # drop partial first line
                        best = _parse_codex_rate_limits_from_lines(lines, mtime_s)
                        if len(best) == 2:
                            break
                    if read_size >= size:
                        break
                    chunk *= 4
        except OSError:
            best = {}
        found = tuple(best.values())
    if len(_codex_file_cache) >= _CODEX_CACHE_MAX:
        _codex_file_cache.pop(next(iter(_codex_file_cache)))
    _codex_file_cache[cache_key] = found
    return found


def codex_windows(codex_home: Path, max_files: int = 40) -> list[Window]:
    sessions = codex_home / "sessions"
    if not sessions.is_dir():
        return []
    files = _scan_jsonl_with_mtime(sessions)
    best: dict[str, Window] = {}
    for mtime_ns, size, path_str in files[:max_files]:
        for w in _codex_windows_in_file(path_str, mtime_ns, size):
            if w.kind not in best or best[w.kind].seen_at < w.seen_at:
                best[w.kind] = w
        if len(best) == 2:
            break
    return list(best.values())


# ------------------------------------------------- Claude Code status line

def claude_statusline_windows(data_dir: Path) -> list[Window]:
    f = data_dir / "claude-usage.json"
    try:
        snap = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    rl = snap.get("rate_limits") or {}
    for key, kind in (("five_hour", "5h"), ("seven_day", "week")):
        w = rl.get(key)
        if isinstance(w, dict) and w.get("used_percentage") is not None:
            out.append(Window(
                "claude", kind, float(w["used_percentage"]),
                float(w["resets_at"]) if w.get("resets_at") else None,
                float(snap.get("seen_at") or f.stat().st_mtime), str(snap.get("source") or "statusline"),
            ))
    return out


# --------------------------------------------------------------- OpenCode Go

GO_METERS = (("rolling", "5h"), ("weekly", "week"), ("monthly", "month"))


# opencode.ai sits behind Cloudflare, which refuses Python's default User-Agent
# ("Python-urllib/3.x") with error 1010 before OpenCode sees the key (2026-12-03).
GO_USER_AGENT = "baton (+https://github.com/Marcobm1/baton)"


def _blocked_by_firewall(raw: str) -> bool:
    """A Cloudflare refusal (error 1010 and similar), not OpenCode's own answer."""
    text = raw[:2000].lower()
    return "cloudflare" in text or "error 1010" in text or "blocked access based on your browser" in text


def _go_reason(raw: str, key: str, limit: int = 200) -> str:
    """The human reason in an OpenCode refusal, one line, without the key."""
    if not raw:
        return ""
    try:
        data = json.loads(raw)
    except ValueError:
        data = raw
    found = ""
    if isinstance(data, dict):
        err = data.get("error")
        for value in (data.get("message"), err.get("message") if isinstance(err, dict) else err,
                      data.get("detail"), data.get("type")):
            if isinstance(value, str) and value.strip():
                found = value
                break
    elif isinstance(data, str):
        found = data
    found = " ".join(found.split())
    if len(key) >= 8:  # real keys are long; a short test key would mangle ordinary words
        found = found.replace(key, "…")
    return found[:limit]


def fetch_opencode_go(key: str, data_dir: Path, client=None) -> tuple[bool, str]:
    """Ask opencode.ai how much of your Go allowance is used; save the answer.

    Only percentages, statuses and reset dates are kept (opencode-go.json);
    the key is sent in the Authorization header and nowhere else.
    """
    import urllib.error
    import urllib.request

    status: int
    body: Any
    if client is not None:
        try:
            r = client.get(GO_USAGE_URL, headers={"Authorization": f"Bearer {key}"})
        except Exception as e:
            return False, f"no answer ({type(e).__name__})"
        status = r.status_code
        raw = r.text if status != 200 else ""
        try:
            body = r.json() if status == 200 else None
        except ValueError:
            return False, "unexpected answer"
    else:
        req = urllib.request.Request(
            GO_USAGE_URL,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json",
                     "User-Agent": GO_USER_AGENT},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                status = getattr(resp, "status", 200)
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            status = e.code
            try:
                raw = e.read().decode("utf-8", errors="replace") if e.fp else ""
            except OSError:  # silent: the reason is optional; the status still explains the refusal
                raw = ""
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return False, f"no answer ({type(e).__name__})"
        try:
            body = json.loads(raw) if status == 200 else None
        except ValueError:
            return False, "unexpected answer"

    if status in (401, 403):
        # OpenCode explains a refusal in the answer (e.g. the key's workspace has no
        # active Go subscription): show that reason, never the key (GN-123).
        if status == 403 and _blocked_by_firewall(raw):
            return False, "blocked by opencode.ai's firewall (403), not a key problem"
        reason = _go_reason(raw, key)
        text = "key not valid (401)" if status == 401 else "this key has no OpenCode Go subscription (403)"
        return False, f"{text}: {reason}" if reason else text
    if status != 200:
        return False, f"HTTP {status}"
    try:
        usage = body["usage"]
        meters = {name: {"percent": float(usage[name]["percent"]),
                         "status": str(usage[name].get("status", "")),
                         "resetsAt": str(usage[name].get("resetsAt") or "")}
                  for name, _ in GO_METERS if name in usage}
    except (ValueError, KeyError, TypeError):
        return False, "unexpected answer"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "opencode-go.json").write_text(
        json.dumps({"seen_at": time.time(), "usage": meters}), encoding="utf-8")
    return True, "ok"


def opencode_go_windows(data_dir: Path) -> list[Window]:
    f = data_dir / "opencode-go.json"
    try:
        snap = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for name, kind in GO_METERS:
        m = (snap.get("usage") or {}).get(name)
        if not isinstance(m, dict):
            continue
        try:
            resets = _iso_to_ts(m["resetsAt"]) if m.get("resetsAt") else None
        except ValueError:
            resets = None
        used = 100.0 if m.get("status") == "rate-limited" else float(m.get("percent") or 0)
        out.append(Window("opencode", kind, used, resets, float(snap.get("seen_at") or 0),
                          "opencode-go", "Go"))
    return out


# ------------------------------------------------------- Gemini (agy CLI)

def gemini_windows(data_dir: Path) -> list[Window]:
    f = data_dir / "gemini-quota.json"
    try:
        snap = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for kind in ("5h", "week"):
        w = (snap.get("windows") or {}).get(kind)
        if not isinstance(w, dict) or w.get("left") is None:
            continue
        try:
            resets = _iso_to_ts(w["resets_at"]) if w.get("resets_at") else None
        except ValueError:
            resets = None
        out.append(Window("gemini", kind, 100.0 - float(w["left"]), resets,
                          float(snap.get("seen_at") or 0), "agy-usage"))
    return out


# ---------------------------------------------------------------- combined

def all_windows(data_dir: Path, codex_home: Path) -> list[dict[str, Any]]:
    readings = (codex_windows(codex_home) + claude_statusline_windows(data_dir)
                + opencode_go_windows(data_dir) + gemini_windows(data_dir))
    best: dict[tuple[str, str], Window] = {}
    for w in readings:
        k = (w.provider, w.kind)
        if k not in best or best[k].seen_at < w.seen_at:
            best[k] = w
    now = time.time()
    order = {"claude": 0, "codex": 1, "gemini": 2, "opencode": 3}
    views = [w.view(now) for w in best.values()]
    views.sort(key=lambda v: (order.get(v["provider"], 9), v["provider"], list(MINUTES).index(v["kind"])))
    return views


def by_provider(views: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group window views into one entry per provider (for one card each)."""
    out: dict[str, dict[str, Any]] = {}
    for v in views:
        p = out.setdefault(v["provider"], {"provider": v["provider"], "plan": "", "windows": {},
                                           "age_s": v["age_s"], "source": v["source"]})
        p["windows"][v["kind"]] = v
        p["plan"] = p["plan"] or v.get("plan", "")
        if v["age_s"] < p["age_s"]:
            p["age_s"], p["source"] = v["age_s"], v["source"]
    for p in out.values():
        p["next_reset"] = next_reset(p["windows"])
    return list(out.values())


def next_reset(windows: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """The reset that matters for one provider's card, or None if no window has a reset time.

    Normally the soonest one. When a window is exhausted, the provider stays
    unusable until the last exhausted window resets (a fresh 5-hour window does
    not help while the week is used up), so that one wins and `blocked` is True.
    """
    timed = [v for v in windows.values() if v.get("resets_in_s") is not None]
    if not timed:
        return None
    blocked = [v for v in timed if v.get("verdict") == "exhausted"]
    v = (max(blocked, key=lambda w: w["resets_in_s"]) if blocked
         else min(timed, key=lambda w: w["resets_in_s"]))
    return {"kind": v["kind"], "resets_at": v["resets_at"],
            "resets_in_s": v["resets_in_s"], "blocked": bool(blocked)}
