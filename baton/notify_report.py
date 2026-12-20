"""Detailed Telegram task reports (GN-71).

Builds one Telegram message (HTML parse mode) from the agent's structured
report: the full Summary, the goals met (each Checks item as ✅/❌ plus the
task's own "Verify:" criteria), the main Changes, the `Map:` changes, Next,
and the run's facts (agent, model, effort, duration, PR, next task of the
chain, link to the task page). Failed tasks show the error and the step
where they stopped.

Rules:
  - Everything the agent wrote is escaped (`<`, `>`, `&`), so a report can
    never inject Telegram markup.
  - The message stays under Telegram's 4096-character limit: each section is
    trimmed on its own, always at a word boundary, and every line is a
    complete piece of HTML so whole lines can be dropped as a last resort.
"""

from __future__ import annotations

import html
import re
from typing import Any

from .artifacts import parse_structured_report

TELEGRAM_LIMIT = 4096
# Room left for Telegram's own counting and for the "(+N more images)" note.
BUDGET = TELEGRAM_LIMIT - 96

# Starting room per section (characters); all shrink together when the whole
# message is too long. The Summary gets the most: it is sent whole when it fits.
CAPS = {"summary": 3000, "goals": 900, "changes": 800, "map": 500, "next": 600, "error": 1000,
        "shift_left": 600}

STYLES = ("detailed", "short")
DEFAULT_STYLE = "detailed"

_TEXT = {
    "en": {
        "merged": "Merged", "done": "Done", "failed": "Failed", "stopped": "Chain stopped",
        "summary": "Summary", "goals": "Goals met", "changes": "Changes", "map": "Map",
        "next": "Next for you", "verify": "Task check", "more": "more",
        "pr_merged": "PR merged", "pr_waiting": "PR waiting for merge", "duration": "Duration",
        "chain_next": "Next in chain", "running": "running", "queued": "queued",
        "error": "Error", "stopped_at": "Stopped at", "open": "Open the task",
        "no_checks": "no checks reported", "shift_left": "Shift left",
    },
    "es": {
        "merged": "Fusionada", "done": "Terminada", "failed": "Fallida", "stopped": "Cadena detenida",
        "summary": "Resumen", "goals": "Objetivos cumplidos", "changes": "Cambios", "map": "Mapa",
        "next": "Lo siguiente para ti", "verify": "Comprobación de la tarea", "more": "más",
        "pr_merged": "PR fusionada", "pr_waiting": "PR esperando a fusionarse", "duration": "Duración",
        "chain_next": "Siguiente de la cadena", "running": "en marcha", "queued": "en cola",
        "error": "Error", "stopped_at": "Se paró en", "open": "Abrir la tarea",
        "no_checks": "sin comprobaciones", "shift_left": "Shift left",
    },
}

_BULLET_RE = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
_MAP_RE = re.compile(r"^(?:\*\*)?map(?:a)?(?:\*\*)?\s*:\s*(?:\*\*)?\s*", re.I)
# "0 failed", "no errors", "sin fallos": a passing check that names failure.
_PASSING_NEGATION_RE = re.compile(
    r"\b(?:0|no|zero|none|sin|ningún|ninguno|ninguna)\s+"
    r"(?:failed|failures?|failing|errors?|fallos?|fallidos?|fallidas?|errores?)\b",
    re.I,
)
_FAILING_RE = re.compile(
    r"\b(?:fail(?:ed|s|ing|ure|ures)?|errors?|broken|not run|could not|couldn't|"
    r"falla|fallan|falló|fallaron|fallido|fallida|no se pudo|no pasa|no pasan)\b",
    re.I,
)
_VERIFY_RE = re.compile(r"(?:^|\s)(?:verify|verificar|comprobar)\s*:\s*", re.I)
_STOP_VERIFY_RE = re.compile(r"\s(?:recommended|recomendado|repo)\s*:", re.I)


def esc(text: str) -> str:
    """Escape `&`, `<` and `>` for Telegram's HTML parse mode."""
    return html.escape(str(text or ""), quote=False)


def clip(text: str, limit: int) -> str:
    """Shorten plain text to at most `limit` characters, never mid-word."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    if limit <= 1:
        return "…"[:max(limit, 0)]
    cut = text[: limit - 1]
    space = cut.rfind(" ")
    if space > 0:
        cut = cut[:space]
    elif text[limit - 1:limit] != " ":
        return "…"          # a single word longer than the room: show nothing of it
    return cut.rstrip(" ,;:.-") + "…"


def clip_esc(text: str, limit: int) -> str:
    """Clip, then escape, keeping the escaped result within `limit` too."""
    room = limit
    while True:
        out = esc(clip(text, room))
        if len(out) <= limit or room <= 1:
            return out
        room -= max(1, len(out) - limit)


def items(section: str) -> list[str]:
    """Split a report section into items: one per bullet, continuation lines joined."""
    out: list[str] = []
    for raw in (section or "").splitlines():
        if not raw.strip():
            continue
        if _BULLET_RE.match(raw):
            out.append(_BULLET_RE.sub("", raw, count=1).strip())
        elif out and raw[:1].isspace():
            out[-1] = f"{out[-1]} {raw.strip()}"
        else:
            out.append(raw.strip())
    return out


def check_passed(item: str) -> bool:
    """Whether a Checks item reports success (✅) or a failure (❌)."""
    if "❌" in item:
        return False
    if "✅" in item:
        return True
    return not _FAILING_RE.search(_PASSING_NEGATION_RE.sub(" ", item))


def verify_criteria(details: str) -> str:
    """The task's own "Verify:" text (from its STATUS.md description), if any."""
    text = " ".join(str(details or "").split())
    m = _VERIFY_RE.search(text)
    if not m:
        return ""
    rest = text[m.end():]
    stop = _STOP_VERIFY_RE.search(rest)
    return (rest[: stop.start()] if stop else rest).strip()


def duration(task: Any) -> str:
    start = getattr(task, "started_at", None) or getattr(task, "created_at", None)
    end = getattr(task, "finished_at", None)
    if not start or not end or end < start:
        return ""
    s = int(end - start)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {sec:02d}s"
    return f"{sec}s"


def _state(task: Any, tx: dict) -> tuple[str, str]:
    status = str(getattr(task, "status", "") or "")
    if status == "cancelled":
        return "⏸", tx["stopped"]
    if status == "done":
        return "✅", tx["merged"] if getattr(task, "merged", False) else tx["done"]
    return "❌", tx["failed"]


def _list_lines(entries: list[str], cap: int, more: str, *, max_items: int = 5, mark=None) -> list[str]:
    shown = entries[:max_items]
    if not shown:
        return []
    each = max(40, cap // len(shown))
    lines = []
    for entry in shown:
        prefix = (mark(entry) + " ") if mark else "• "
        lines.append(prefix + clip_esc(entry, each))
    if len(entries) > max_items:
        lines.append(f"<i>+{len(entries) - max_items} {more}</i>")
    return lines


def _head(task: Any, tx: dict, app_name: str) -> list[str]:
    """State, repository, title and run facts: the first lines of every report."""
    icon, state = _state(task, tx)
    repo = str(getattr(task, "repo", "") or "")
    title = str(getattr(task, "title", "") or "")
    head = [f"<b>{icon} {esc(app_name)} · {esc(state)}</b>" + (f" · {esc(repo)}" if repo else "")]
    if title:
        head.append(f"<b>{clip_esc(title, 200)}</b>")
    facts = [x for x in (getattr(task, "agent", ""), getattr(task, "model", ""), getattr(task, "effort", "")) if x]
    meta = []
    if facts:
        meta.append("🤖 " + esc(" · ".join(str(x) for x in facts)))
    took = duration(task)
    if took:
        meta.append(f"⏱ {tx['duration']}: {took}")
    if meta:
        head.append(" · ".join(meta))
    return head


def _tail(task: Any, tx: dict, task_url: str, next_task: Any) -> list[str]:
    """PR link, next task of the chain and the task link: the last lines."""
    tail = []
    pr_url = str(getattr(task, "pr_url", "") or "").strip()
    if pr_url:
        label = tx["pr_merged"] if getattr(task, "merged", False) else tx["pr_waiting"]
        tail.append(f'🔀 <a href="{html.escape(pr_url)}">{label}</a>')
    if next_task is not None:
        nid = str(getattr(next_task, "status_task_id", "") or "")
        ntitle = str(getattr(next_task, "title", "") or "")
        nstate = tx["running"] if getattr(next_task, "status", "") == "running" else tx["queued"]
        label = " ".join(x for x in (f"[{nid}]" if nid else "", ntitle) if x)
        tail.append(f"⛓ {tx['chain_next']}: " + clip_esc(label, 160) + f" ({nstate})")
    if task_url:
        tail.append(f'🔗 <a href="{html.escape(task_url)}">{tx["open"]}</a>')
    return tail


# Headings the rewriting model is asked to use (GN-99); shown in bold.
PLAIN_HEADINGS = {
    "en": ("What the task was for", "What happened", "Why it matters", "What you have to do"),
    "es": ("De qué iba la tarea", "Qué ha pasado", "Por qué importa", "Qué tienes que hacer"),
}
PLAIN_BUDGET = 2400      # characters of rewritten text, before escaping
# Markdown the model may add anyway; a lone `***` is a masked secret, kept as is.
_PLAIN_MARKUP_RE = re.compile(r"^[#>\s]*|(?<!\*)\*\*(?!\*)|__|`")


def plain_lines(text: str, lang: str = "en", budget: int = PLAIN_BUDGET) -> list[str]:
    """The model's plain answer as escaped Telegram lines, headings in bold.

    The answer is data: every line is escaped, so it can never add markup or
    links of its own. Stray Markdown (`**`, `#`, backticks) is removed."""
    headings = {h.casefold(): h for lg in PLAIN_HEADINGS.values() for h in lg}
    out: list[str] = []
    room = budget
    for raw in str(text or "").splitlines():
        line = _PLAIN_MARKUP_RE.sub("", raw).strip()
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if room <= 0:
            break
        head, sep, rest = line.partition(":")
        key = head.strip().casefold()
        if key in headings or (not sep and line.rstrip(":").casefold() in headings):
            label = headings.get(key) or headings[line.rstrip(":").casefold()]
            if out and out[-1] != "":
                out.append("")
            out.append(f"<b>{esc(label)}</b>")
            line = rest.strip() if sep else ""
            if not line:
                continue
        piece = clip(line, room)
        room -= len(piece)
        out.append(esc(piece))
    while out and out[-1] == "":
        out.pop()
    return out


def build_plain_html(
    task: Any,
    text: str,
    *,
    model_label: str,
    lang: str = "en",
    app_name: str = "Huo",
    task_url: str = "",
    next_task: Any = None,
    shift_left: list[str] | None = None,
) -> str:
    """The Telegram message with the model's plain-language rewrite (GN-99).

    Same first lines (state, title, run facts) and last lines (PR, chain, task
    link) as the detailed report; the model writes only the middle part, and a
    line in small print names the model that wrote it."""
    tx = _TEXT.get(lang, _TEXT["en"])
    lines = plain_lines(text, lang)
    # SL: the shift-left lines are Huo's own record, never left to the model's rewrite.
    shifted = ([f"<b>{tx['shift_left']}</b>", *_list_lines(list(shift_left), CAPS["shift_left"], tx["more"])]
               if shift_left else [])
    blocks = [_head(task, tx, app_name), lines, shifted, _tail(task, tx, task_url, next_task)]
    note = ("Reescrito por " if lang == "es" else "Rewritten by ") + model_label
    blocks.append([f"<i>{clip_esc(note, 120)}</i>"])
    return "\n\n".join("\n".join(b) for b in blocks if b)


def build_task_html(
    task: Any,
    *,
    lang: str = "en",
    app_name: str = "Huo",
    task_url: str = "",
    next_task: Any = None,
    caps: dict[str, int] | None = None,
    shift_left: list[str] | None = None,
) -> str:
    """The detailed Telegram message for a finished, failed or chain-stopped task.

    `shift_left` are the SHIFT-LEFT lines Huo kept from the report (SL), one plain line each."""
    tx = _TEXT.get(lang, _TEXT["en"])
    caps = caps or dict(CAPS)
    status = str(getattr(task, "status", "") or "")
    report_text = str(getattr(task, "summary", "") or "")
    report = parse_structured_report(report_text) or {}

    head = _head(task, tx, app_name)

    body: list[list[str]] = []

    if status in ("failed", "cancelled"):
        failure = []
        message = str(getattr(task, "message", "") or "").strip()
        if message:
            failure.append(f"<b>{tx['error']}:</b> " + clip_esc(message, caps["error"]))
        steps = list(getattr(task, "steps", None) or [])
        if steps and status == "failed":
            last = re.sub(r"^\d{1,2}:\d{2}:\d{2}\s+", "", str(steps[-1]))
            failure.append(f"<b>{tx['stopped_at']}:</b> " + clip_esc(last, 200))
        body.append(failure)

    summary = report.get("summary", "")
    if not report and report_text.strip():
        summary = report_text   # an unstructured report: show it as the summary
    if summary:
        body.append([f"<b>{tx['summary']}</b>", clip_esc(summary, caps["summary"])])

    checks = items(report.get("checks", ""))
    criteria = verify_criteria(getattr(task, "details", ""))
    if checks or criteria:
        goals = [f"<b>{tx['goals']}</b>"]
        goals += _list_lines(checks, caps["goals"], tx["more"], max_items=8,
                             mark=lambda c: "✅" if check_passed(c) else "❌")
        if criteria:
            if status == "done" and checks and all(check_passed(c) for c in checks):
                mark = "✅"
            elif status != "done" or any(not check_passed(c) for c in checks):
                mark = "❌"
            else:
                mark = "❔"
            note = "" if checks else f" ({tx['no_checks']})"
            goals.append(f"{mark} <i>{tx['verify']}{note}:</i> " + clip_esc(criteria, max(80, caps["goals"] // 3)))
        body.append(goals)

    changes, map_changes = [], []
    for entry in items(report.get("changes", "")):
        if _MAP_RE.match(entry):
            map_changes.append(_MAP_RE.sub("", entry, count=1))
        else:
            changes.append(entry)
    if changes:
        body.append([f"<b>{tx['changes']}</b>", *_list_lines(changes, caps["changes"], tx["more"])])
    if map_changes:
        body.append([f"<b>{tx['map']}</b>", *_list_lines(map_changes, caps["map"], tx["more"])])

    if shift_left:
        body.append([f"<b>{tx['shift_left']}</b>", *_list_lines(list(shift_left), caps["shift_left"], tx["more"])])

    next_items = items(report.get("next", ""))
    if next_items:
        body.append([f"<b>{tx['next']}</b>", *_list_lines(next_items, caps["next"], tx["more"])])

    tail = _tail(task, tx, task_url, next_task)
    if tail:
        body.append(tail)

    blocks = [head, *[b for b in body if b]]
    return "\n\n".join("\n".join(block) for block in blocks)


def fit_task_html(task: Any, *, limit: int = BUDGET, **kwargs: Any) -> str:
    """`build_task_html`, shrinking each section until the message fits `limit`."""
    caps = dict(CAPS)
    text = ""
    for _ in range(10):
        text = build_task_html(task, caps=caps, **kwargs)
        if len(text) <= limit:
            return text
        caps = {k: max(60, int(v * 0.7)) for k, v in caps.items()}
    # Last resort: drop whole lines before the final one (the task link); each
    # line is complete HTML, so the markup stays valid.
    lines = text.split("\n")
    while len("\n".join(lines)) > limit and len(lines) > 2:
        lines.pop(-2)
    return "\n".join(lines)
