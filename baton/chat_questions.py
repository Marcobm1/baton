"""Questions with tappable options from Claude Code (GN-163).

Claude Code's `AskUserQuestion` tool reaches Baton as an ordinary `can_use_tool`
control request (checked live on claude.exe 2.1.331, 2026-12-08, in Confirm and
in Full mode, see docs/agents-chat.md#questions-with-options-gn-163-2026-12-08):

    {"subtype": "can_use_tool", "tool_name": "AskUserQuestion",
     "input": {"questions": [{"question": "...", "header": "...", "multiSelect": false,
                              "options": [{"label": "...", "description": "..."}]}]},
     "tool_use_id": "toolu_...", "requires_user_interaction": true}

and is answered with `allow` plus the answers in `updatedInput`:

    {"behavior": "allow", "updatedInput": {"questions": [...],
                                           "answers": {"<question text>": "Apple, Pear"}}}

Several choices are joined with ", " (what Claude Code's own answer reads back).
A picture or a file he adds to his own words (HX-62) goes as its path, which the agent reads itself.
A question is never answered by itself: Allow (the approval button, Telegram's
"Allow once") is not an answer, and no answer in time is a denial.

This module only checks and shapes the data; `chat_claude.py` owns the request.
"""

from __future__ import annotations

from typing import Any

TOOL = "AskUserQuestion"

MAX_QUESTIONS = 4        # Claude asks 1-4 at once
MAX_OPTIONS = 8          # Claude sends 2-4; a little room, never an endless list
MAX_QUESTION = 1000
MAX_HEADER = 60
MAX_LABEL = 200
MAX_DESCRIPTION = 500
MAX_OTHER = 1000         # "Something else…": the owner's own words


class AnswerError(ValueError):
    """The answers do not fit the questions (unknown option, two for a single choice, empty)."""


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit] if isinstance(value, (str, int, float)) else ""


def parse(tool_input: Any) -> list[dict]:
    """The questions Baton can show, cleaned: [] when there is nothing it can ask.

    Each: {"question", "header", "multi", "options": [{"label", "description"}]}.
    Question texts must differ: Claude reads the answers back by question text.
    """
    raw = tool_input.get("questions") if isinstance(tool_input, dict) else None
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for item in raw[:MAX_QUESTIONS]:
        if not isinstance(item, dict):
            return []
        # Kept exactly as Claude wrote it: it is the key of the answer.
        question = item.get("question")
        if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION:
            return []
        if question in seen:
            return []
        seen.add(question)
        options: list[dict] = []
        labels: set[str] = set()
        for opt in (item.get("options") or [])[:MAX_OPTIONS] if isinstance(item.get("options"), list) else []:
            label = _text(opt.get("label"), MAX_LABEL) if isinstance(opt, dict) else ""
            if label and label not in labels:
                labels.add(label)
                options.append({"label": label, "description": _text(opt.get("description"), MAX_DESCRIPTION)})
        out.append({
            "question": question,
            "header": _text(item.get("header"), MAX_HEADER),
            "multi": item.get("multiSelect") is True,
            "options": options,
        })
    return out


def summary(questions: list[dict], limit: int = 300) -> str:
    """One line for a list or a notification: the first question, and how many more."""
    if not questions:
        return ""
    first = " ".join(questions[0]["question"].split())
    more = len(questions) - 1
    tail = f" (+{more})" if more else ""
    return (first[: max(0, limit - len(tail))] + tail).strip()


def build_answers(questions: list[dict], replies: Any) -> dict[str, str]:
    """Claude's `answers` map from the page's replies, one per question, in order.

    A reply is {"choices": [labels], "other": "own words"}. A single-choice question
    takes one option or the owner's own words; a multiple one takes any options plus,
    if given, the own words last. Every question needs an answer.
    """
    if not isinstance(replies, list) or len(replies) != len(questions):
        raise AnswerError("one answer per question")
    answers: dict[str, str] = {}
    for q, reply in zip(questions, replies, strict=True):
        if not isinstance(reply, dict):
            raise AnswerError("bad answer")
        choices = reply.get("choices") or []
        if not isinstance(choices, list) or not all(isinstance(c, str) for c in choices):
            raise AnswerError("bad choices")
        labels = [o["label"] for o in q["options"]]
        picked = [label for label in labels if label in choices]     # in the question's order
        if len(picked) != len(set(choices)):
            raise AnswerError("unknown option")
        other = _text(reply.get("other"), MAX_OTHER)
        if not q["multi"] and len(picked) + (1 if other else 0) > 1:
            raise AnswerError("one answer only")
        # `attached` is written by the server, never by the page: where the agent finds each file.
        attached = " ".join(f"[Attached file: {p}]" for p in reply.get("attached") or [])
        other = " ".join(filter(None, (other, attached)))
        if not q["multi"] and picked and other:
            raise AnswerError("one answer only")
        parts = picked + ([other] if other else [])
        if not parts:
            raise AnswerError("no answer")
        answers[q["question"]] = ", ".join(parts)
    return answers


def notification_lines(questions: list[dict], limit: int = 3) -> list[str]:
    """Short lines for Telegram: each question and its options."""
    lines: list[str] = []
    for q in questions[:limit]:
        opts = " / ".join(o["label"] for o in q["options"][:MAX_OPTIONS])
        lines.append(("❓ " + " ".join(q["question"].split()))[:260])
        if opts:
            lines.append(("   " + opts)[:260])
    if len(questions) > limit:
        lines.append(f"(+{len(questions) - limit})")
    return lines
