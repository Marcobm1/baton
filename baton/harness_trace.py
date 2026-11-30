"""See the loop (CH-12): what each round of the local harness sends and gets back.

The local model's chat runs its own agent loop (`local_harness.run_harness_stream`):
send the conversation to llama-server, read what the model answers, run the
tools it asked for, append their results, and send again. With the switch on,
the harness also streams one `trace` event per step of that loop, so the page
can show it as it happens:

- ``sent``: what this round's request carried. Round 1 shows every message
  (the system prompt Baton adds included); later rounds show only what is new
  since the last request, plus how many older tool outputs were shortened
  before sending (`compact_tool_messages`) and the tools offered.
- ``answer``: what the model answered: its text, the tool calls it asked for
  (raw, as it wrote them) and the tokens llama-server counted.
- ``tool``: the exact text a tool gave back to the model.

Everything here is built from the very objects the harness sends and appends,
so the view is what the model saw, not a description of it. Two things are
never shown: values of Baton's own secrets (replaced by ``***``) and the output
of a tool that touched an ``.env`` file, the same rule as the saved tool rows
(`chat_history.clean_tools`). Nothing here is saved: a trace repeats the whole
conversation every round, and it exists to watch, not to keep.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

MAX_SHOWN_CHARS = 4000            # per message or tool result, as drawn
HIDDEN = "[hidden: output of a tool that touched an .env file]"
_ENV = re.compile(r"\.env\b", re.IGNORECASE)
_TOKEN_KEYS = ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "predicted_per_second",
               "prompt_per_second", "cache_n")


class Tracer:
    """Builds the trace events of one harness turn."""

    def __init__(self, secrets: Iterable[str] = ()):
        # Longest first, so a secret that contains another is replaced whole.
        self._secrets = sorted({s for s in secrets if isinstance(s, str) and len(s) >= 6}, key=len, reverse=True)
        self._shown_upto = 0            # messages of the conversation already shown as sent
        self._hidden_calls: set[str] = set()

    # ------------------------------------------------------------ helpers
    def clean(self, text: str, limit: int = MAX_SHOWN_CHARS) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        if len(text) > limit:
            text = text[:limit] + f"\n… ({len(text) - limit} more characters, sent in full)"
        return text

    def hide_call(self, call_id: str, name: str, raw_args: str) -> bool:
        """Remember a call whose output must not be shown (it touched an .env file)."""
        if _ENV.search(raw_args or "") or _ENV.search(name or ""):
            self._hidden_calls.add(call_id)
            return True
        return False

    def _message(self, m: dict[str, Any]) -> dict[str, Any]:
        content = m.get("content")
        if isinstance(content, list):
            # A user message with images: the text parts, and a mark per image (never its data).
            text = "\n".join(str(p.get("text") or "") if p.get("type") == "text" else "[image]"
                             for p in content if isinstance(p, dict))
        else:
            text = "" if content is None else str(content)
        out: dict[str, Any] = {"role": m.get("role", ""), "chars": len(text)}
        if m.get("role") == "tool" and m.get("tool_call_id") in self._hidden_calls:
            out["content"], out["hidden"] = HIDDEN, True
        else:
            out["content"] = self.clean(text)
        if m.get("name"):
            out["name"] = str(m["name"])
        if m.get("tool_call_id"):
            out["tool_call_id"] = str(m["tool_call_id"])
        if m.get("tool_calls"):
            out["tool_calls"] = [{"id": str(c.get("id") or ""),
                                  "name": str((c.get("function") or {}).get("name") or ""),
                                  "arguments": self.clean(str((c.get("function") or {}).get("arguments") or ""))}
                                 for c in m["tool_calls"] if isinstance(c, dict)]
        return out

    # ------------------------------------------------------------- events
    def sent(self, round_num: int, body: dict[str, Any], conversation: list[dict[str, Any]],
             *, synthesis: bool) -> dict[str, Any]:
        """The request of one round, exactly as it goes to llama-server."""
        req = body.get("messages") or []
        new = req[self._shown_upto:]
        # The synthesis prompt makes the request one longer than the conversation.
        shortened = sum(1 for sent, full in zip(req, conversation, strict=False)
                        if sent.get("role") == "tool" and sent.get("content") != full.get("content"))
        event = {
            "type": "trace", "phase": "sent", "round": round_num,
            "messages_total": len(req), "earlier": self._shown_upto,
            "new": [self._message(m) for m in new],
            "shortened": shortened,
            "tools": [str((t.get("function") or {}).get("name") or "") for t in body.get("tools") or []],
            "tool_choice": body.get("tool_choice") or "",
            "reasoning_effort": body.get("reasoning_effort") or "",
            "synthesis": synthesis,
            "request_chars": len(json.dumps(body, ensure_ascii=False)),
        }
        # The closing prompt of a synthesis round is sent once and never kept.
        self._shown_upto = len(conversation)
        return event

    def answer(self, round_num: int, text: str, calls: list[dict[str, str]], timings: dict[str, Any] | None,
               *, fallback: bool) -> dict[str, Any]:
        """What the model answered in one round."""
        tokens = {k: timings[k] for k in _TOKEN_KEYS if isinstance((timings or {}).get(k), (int, float))}
        return {
            "type": "trace", "phase": "answer", "round": round_num,
            "text": self.clean(text), "text_chars": len(text),
            "calls": [{"id": c.get("id", ""), "name": c.get("name", ""),
                       "arguments": self.clean(c.get("arguments") or "")} for c in calls],
            # The model wrote its calls as text, and Baton read them out of it.
            "fallback": fallback,
            "tokens": tokens,
        }

    def tool(self, round_num: int, call_id: str, name: str, content: str) -> dict[str, Any]:
        """The text one tool gave back to the model, as appended to the conversation."""
        hidden = call_id in self._hidden_calls
        return {
            "type": "trace", "phase": "tool", "round": round_num, "id": call_id, "name": name,
            "content": HIDDEN if hidden else self.clean(content), "chars": len(content), "hidden": hidden,
        }
