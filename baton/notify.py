"""Pluggable async mobile notifications for machine alerts and finished/failed tasks (Phase M3).

Supports:
  - Telegram Bot API (`BATON_TELEGRAM_BOT_TOKEN` + `BATON_TELEGRAM_CHAT_ID`)
  - Generic Webhook / ntfy (`BATON_ALERT_WEBHOOK_URL`)

Security invariants:
  - Uses `httpx` directly (zero extra dependencies).
  - Never includes `BATON_TELEGRAM_BOT_TOKEN` or `BATON_ALERT_WEBHOOK_URL` in
    error messages or logs (all tokens are masked before returning/logging).
  - Runs outbound HTTP posts on daemon threads so HTTP handlers, heartbeats,
    and task completion hooks never block.
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from urllib.parse import quote, urlsplit

import httpx

from . import chat_approvals, chat_questions, db, prompt_links
from .agents import AGENTS as AGENT_NAMES
from .chat_history import plain_words
from .config import DEFAULT_TITLE
from .fix_round import TITLE_PREFIX, fix_failed
from .i18n import strings
from .notify_preferences import META_KEY, NotificationPreferences
from .notify_report import BUDGET, DEFAULT_STYLE, STYLES, build_plain_html, fit_task_html
from .shift_left import ShiftLeftLog
from .shift_left import telegram_lines as shift_left_telegram
from .plain_report import PlainReports
from .secret_scrub import scrub

STYLE_KEY = "notify_style"
# Alerts that carry a log line and the fix to follow need more than 400 characters (GN-103).
LONG_ALERT_KINDS = frozenset({"docker_down"})
LONG_ALERT_BODY = 1200
LOCAL_URL = "http://127.0.0.1:8787"
# Hosts Telegram refuses in a button (TL-19): the whole message would be lost.
_LOCAL_HOSTS = frozenset({"localhost", "0.0.0.0", "::1"})

_log = logging.getLogger(__name__)


def _mask(text: str, *secrets_to_hide: str) -> str:
    out = str(text or "")
    for sec in secrets_to_hide:
        if sec:
            out = out.replace(sec, "***")
    return out


class Notifier:
    """Dispatches alert and task-completion notifications to configured channels."""

    def __init__(
        self,
        *,
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        webhook_url: str = "",
        notify_tasks: bool = True,
        data_dir: Path | None = None,
        lang: str = "en",
        app_name: str = DEFAULT_TITLE,
        client_factory: Callable[[], httpx.Client] | None = None,
        public_url: str = "",
        next_in_chain: Callable[[Any], Any] | None = None,
        plain: PlainReports | None = None,
    ):
        self.telegram_bot_token = (telegram_bot_token or "").strip()
        self.telegram_chat_id = (telegram_chat_id or "").strip()
        self.webhook_url = (webhook_url or "").strip()
        self.notify_tasks = bool(notify_tasks)
        self.data_dir = Path(data_dir) if data_dir is not None else None
        self.lang = lang
        self.app_name = (app_name or DEFAULT_TITLE).strip() or DEFAULT_TITLE
        self._client_factory = client_factory or (lambda: httpx.Client(timeout=10.0))
        # Where links in a message point: the Tailscale address when set.
        self.public_url = (public_url or "").strip().rstrip("/")
        # Finds the task of the chain that starts after this one (GN-71).
        self.next_in_chain = next_in_chain
        # Plain-language rewrites by a small model (GN-99); None = never.
        self.plain = plain
        self._style: str | None = None
        self._preferences: NotificationPreferences | None = None
        # Allow once / Deny buttons on approval reminders (GN-139); None = no buttons.
        self.approvals: Any = None
        # HX-59: Huo's own notices on his devices (`web_push.WebPush`); None = not here.
        self.push: Any = None
        # HX-95: and in his apps, which ask for them (`app_feed.AppFeed`).
        self.apps: Any = None
        # The name of a conversation, for a notice that says which one it is.
        self.chat_title: Callable[[str], str] = lambda thread_id: ""

    # ------------------------------------------------------------ settings
    @property
    def style(self) -> str:
        """Telegram task reports: "detailed" (default) or "short" (GN-71)."""
        if self._style is None:
            saved = ""
            if self.data_dir is not None:
                try:
                    saved = db.meta_value(self.data_dir, STYLE_KEY, DEFAULT_STYLE)
                except Exception as exc:
                    _log.warning("Could not read the notification style (%s)", type(exc).__name__)
            self._style = saved if saved in STYLES else DEFAULT_STYLE
        return self._style

    def set_style(self, style: str) -> str:
        if style not in STYLES:
            raise ValueError(f"Unknown notification style: {style!r}")
        if self.data_dir is not None:
            db.set_meta_value(self.data_dir, STYLE_KEY, style)
        self._style = style
        return style

    @property
    def preferences(self) -> NotificationPreferences:
        if self.data_dir is not None:
            try:
                return NotificationPreferences(**json.loads(db.meta_value(self.data_dir, META_KEY, "{}")))
            except Exception as exc:
                _log.warning("Could not read notification preferences (%s)", type(exc).__name__)
                # Keep delivering even if the preference row cannot be read.
                return NotificationPreferences()
        return self._preferences or NotificationPreferences()

    def set_preferences(self, preferences: NotificationPreferences) -> None:
        if self.data_dir is not None:
            db.set_meta_value(self.data_dir, META_KEY, json.dumps(asdict(preferences)))
        else:
            self._preferences = preferences

    def task_url(self, task: Any) -> str:
        task_id = str(getattr(task, "id", "") or "")
        return f"{self.public_url or LOCAL_URL}/tasks/{task_id}" if task_id else ""

    def ask_in_chat_href(self, task: Any) -> str:
        """GN-168: a link that opens a chat with the failure written in the box (never sent).

        Only with a public address: a localhost link is no use from a phone.
        """
        if not self.public_url or str(getattr(task, "status", "") or "") != "failed":
            return ""
        ttitle = " ".join(str(getattr(task, "title", "") or "").split())[:120]
        summary = str(getattr(task, "summary", "") or getattr(task, "message", "") or "").strip()
        first = " ".join(summary.splitlines()[0].split())[:200] if summary else ""
        prompt = f'The task "{ttitle}" failed' + (f": {first}" if first else ".") \
            + " What went wrong, and what should I do next?"
        return prompt_links.chat_href(prompt, agent="claude-code", base=self.public_url,
                                      limit=prompt_links.TELEGRAM_LIMIT)

    # ------------------------------------------------------------ chat links (TL-19)
    def chat_link(self, info: dict[str, Any]) -> str:
        """The address of the exact chat a notice is about, or "" when its thread is unknown."""
        agent = str(info.get("agent") or "")
        thread_id = str(info.get("thread_id") or "")
        if not (agent and thread_id):
            return ""
        return (self.public_url or LOCAL_URL) + chat_approvals.thread_href(agent, thread_id)

    @property
    def public_buttons(self) -> bool:
        """Whether a link button can point here: `BATON_PUBLIC_URL` is https and not this computer."""
        try:
            parts = urlsplit(self.public_url)
            host = (parts.hostname or "").lower()
        except ValueError:
            return False
        local = host in _LOCAL_HOSTS or host.endswith(".localhost") or host.startswith("127.")
        return parts.scheme == "https" and bool(host) and not local

    def open_chat_row(self, info: dict[str, Any]) -> list[dict] | None:
        """The "Open chat" button row, or None without a public https address or a thread."""
        link = self.chat_link(info)
        if not (link and self.public_buttons):
            return None
        return [{"text": "💬 Abrir chat" if self.lang == "es" else "💬 Open chat", "url": link}]

    def _remember_message(self, info: dict[str, Any]) -> Callable[[int, str], None] | None:
        """Hands Telegram's message id of an approval to the buttons, so it can be closed later."""
        chat_id, pid = str(info.get("chat_id") or ""), str(info.get("id") or "")
        if self.approvals is None or not (chat_id and pid):
            return None
        approvals, about = self.approvals, self._about(str(info.get("thread_id") or ""))

        def sent(message_id: int, text: str) -> None:
            approvals.sent(chat_id, pid, message_id, text)
            if about is not None:
                about(message_id, text)
        return sent

    def permission_settled(self, info: dict[str, Any]) -> None:
        """An approval or question ended (page, Telegram, timer, stop): close its Telegram message."""
        if self.approvals is None:
            return
        try:
            self.approvals.settle(str(info.get("chat_id") or ""), str(info.get("id") or ""),
                                  str(info.get("outcome") or ""))
        except Exception as exc:
            _log.warning("Could not close the Telegram approval message (%s)", type(exc).__name__)

    def _next_task(self, task: Any) -> Any:
        if self.next_in_chain is None:
            return None
        try:
            return self.next_in_chain(task)
        except Exception as exc:
            _log.warning("Could not find the next task of the chain (%s)", type(exc).__name__)
            return None

    def shift_left_lines(self, task: Any) -> list[str]:
        """SL: the SHIFT-LEFT lines Huo kept from this task's report, for its message."""
        if self.data_dir is None:
            return []
        try:
            entries = ShiftLeftLog(self.data_dir).for_ref("task", str(getattr(task, "id", "") or ""))
        except Exception as exc:
            _log.warning("Could not read the shift-left lines of a task (%s)", type(exc).__name__)
            return []
        return shift_left_telegram(entries, self.lang)

    def format_task_html(self, task: Any, *, next_task: Any = None) -> str:
        """The detailed Telegram message (HTML) for a finished task."""
        if next_task is None:
            next_task = self._next_task(task)
        report = fit_task_html(
            task, lang=self.lang, app_name=self.app_name,
            task_url=self.task_url(task), next_task=next_task, shift_left=self.shift_left_lines(task),
        )
        href = self.ask_in_chat_href(task)   # GN-168: only on failures, only with a public address
        if href:
            label = "Preguntar en el chat" if self.lang == "es" else "Ask in chat"
            report += f'\n\n<a href="{html.escape(href, quote=True)}">{label}</a>'
        return report

    @property
    def plain_on(self) -> bool:
        """Whether detailed Telegram reports are rewritten in plain language (GN-99)."""
        return (self.plain is not None and self.telegram_ready and self.style == "detailed"
                and self.plain.enabled)

    def mask(self, text: str) -> str:
        return _mask(text, self.telegram_bot_token, self.webhook_url)

    def plain_task_html(self, task: Any, fallback: str | None, *, next_task: Any = None) -> str | None:
        """The plain-language report, or `fallback` (today's report) when no model wrote it.

        Slow (a model call, up to a minute per model): call it off the request thread."""
        if self.plain is None:
            return fallback
        try:
            done = self.plain.rewrite(task, lang=self.lang, mask=self.mask)
        except Exception as exc:
            _log.warning("Plain rewrite failed (%s); sending today's report", type(exc).__name__)
            return fallback
        if done is None:
            return fallback
        text, entry = done
        out = build_plain_html(task, text, model_label=entry.label, lang=self.lang, app_name=self.app_name,
                               task_url=self.task_url(task), next_task=next_task,
                               shift_left=self.shift_left_lines(task))
        return out if len(out) <= BUDGET else fallback

    @property
    def telegram_ready(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def webhook_ready(self) -> bool:
        return bool(self.webhook_url)

    @property
    def configured(self) -> bool:
        return self.telegram_ready or self.webhook_ready or self.push_ready

    @property
    def push_ready(self) -> bool:
        try:
            return (self.push is not None and self.push.any()) or (self.apps is not None and self.apps.any())
        except Exception as exc:
            _log.warning("Could not read the devices that get notices (%s)", type(exc).__name__)
            return False

    @property
    def channels(self) -> list[str]:
        out: list[str] = []
        if self.telegram_ready:
            out.append("Telegram")
        if self.webhook_ready:
            out.append("Webhook")
        if self.push_ready:
            out.append(self.app_name)
        return out

    def _own_notice(self, title: str, body: str) -> dict[str, Any]:
        """HX-59: a notice as Huo's own app shows it: without the icon and the name, which the system
        already puts there, and with its address as what a press opens."""
        name = re.escape(self.app_name)
        title = re.sub(rf"^[^\w¿¡]*(?:{name}\s*[·:]\s*)?", "", title)
        link, lines = "/", []
        for line in body.splitlines():
            found = re.search(r"https?://\S+", line)
            path = self._own_path(found.group(0)) if found else ""
            if path:
                link = path                    # "Open it at https://…": the press opens it
                continue
            if line.strip():
                lines.append(line.strip())
        return {"title": title or self.app_name, "body": "\n".join(lines), "link": link}

    def _own_path(self, address: str) -> str:
        """The path of an address of this Huo, or "" for any other."""
        for base in filter(None, (self.public_url, LOCAL_URL)):
            if address == base or address.startswith(base + "/"):
                return address[len(base):] or "/"
        return ""

    def _send_push(self, title: str, body: str, own: dict[str, Any] | None, *, severity: str, approval: bool) -> tuple[bool, str]:
        prefs = self.preferences
        silent = not approval and (severity != "bad" or prefs.quiet_failures) and prefs.is_quiet()
        notice = self._own_notice(title, body) | {k: scrub(v) if isinstance(v, str) else v for k, v in (own or {}).items()}
        said, title, body = [], notice.pop("title"), notice.pop("body")
        for way in filter(None, (self.push, self.apps)):
            try:
                if way.any():
                    said.append(way.send(title, body, urgent=approval or severity == "bad", silent=silent, **notice))
            except Exception as exc:
                _log.warning("Huo's own notice failed (%s)", type(exc).__name__)
                said.append((False, f"{self.app_name}: {type(exc).__name__}"))
        return any(ok for ok, _ in said), "; ".join(text for _, text in said) or f"{self.app_name}: no device"

    # ------------------------------------------------------------ formatting
    def format_alert(self, alert: dict[str, Any]) -> tuple[str, str]:
        sev = str(alert.get("severity") or "warn")
        es = self.lang == "es"
        if sev == "bad":
            icon = "🔴"
            label = "CRÍTICA" if es else "CRITICAL"
        else:
            icon = "⚠️"
            label = "AVISO" if es else "WARNING"
        mname = str(alert.get("machine_name") or alert.get("machine_id") or self.app_name)
        esc = (" (escalada)" if es else " (escalated)") if alert.get("escalated") else ""
        title = f"{icon} {self.app_name} · {label}{esc} · {mname}"
        limit = LONG_ALERT_BODY if alert.get("kind") in LONG_ALERT_KINDS else 400
        body = str(alert.get("message") or alert.get("kind") or "")[:limit]
        return title, body

    def format_resolved(self, alert: dict[str, Any]) -> tuple[str, str]:
        """The message that says a condition reported by `AlertEngine.set_condition` is over."""
        label = "RECUPERADO" if self.lang == "es" else "RECOVERED"
        mname = str(alert.get("machine_name") or alert.get("machine_id") or self.app_name)
        return f"✅ {self.app_name} · {label} · {mname}", str(alert.get("message") or "")[:400]

    def notify_alert_resolved(self, alert: dict[str, Any]) -> None:
        """Hook for `AlertEngine.on_resolved`: tell the channels the problem is gone."""
        if not self.configured:
            return
        title, body = self.format_resolved(alert)
        self.send_async(title, body, severity="info")

    def format_task(self, task: Any) -> tuple[str, str]:
        es = self.lang == "es"
        status = str(getattr(task, "status", "") or "")
        merged = bool(getattr(task, "merged", False))
        if status == "cancelled":
            icon = "\u23f8"
            state = "Cadena detenida" if es else "Chain stopped"
        elif status == "done":
            icon = "✅"
            state = ("Fusionada" if merged else "Terminada") if es else ("Merged" if merged else "Done")
        else:
            icon = "❌"
            state = "Fallida" if es else "Failed"
        repo = str(getattr(task, "repo", "") or "")
        ttitle = str(getattr(task, "title", "") or "")[:120]
        agent = str(getattr(task, "agent", "") or "")
        model = str(getattr(task, "model", "") or "")
        who = f"{agent} ({model})" if model else agent
        title = f"{icon} {self.app_name} · {state} · {repo}" if repo else f"{icon} {self.app_name} · {state}"
        lines = [ttitle]
        if who:
            lines.append(f"Agente: {who}" if es else f"Agent: {who}")
        summary = str(getattr(task, "summary", "") or getattr(task, "message", "") or "").strip()
        if summary:
            first = " ".join(summary.splitlines()[0].split())[:260]
            lines.append(first)
        pr_url = str(getattr(task, "pr_url", "") or "").strip()
        if pr_url:
            lines.append(pr_url)
        return title, "\n".join(lines)

    # ------------------------------------------------------------ delivery
    def _send_telegram(
        self, client: httpx.Client, title: str, body: str, html_text: str | None = None,
        *, silent: bool = False, reply_markup: dict | None = None,
        on_message: Callable[[int, str], None] | None = None,
    ) -> tuple[bool, str]:
        url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
        payload: dict[str, Any] = {"chat_id": self.telegram_chat_id, "disable_web_page_preview": True}
        if silent:
            payload["disable_notification"] = True
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if html_text:
            payload.update(text=html_text, parse_mode="HTML")
        else:
            payload["text"] = f"{title}\n{body}".strip()[:4000]
        try:
            resp = client.post(url, json=payload)
            if 200 <= resp.status_code < 300:
                if on_message is not None:
                    self._sent_message(resp, str(payload["text"]), on_message)
                return True, "Telegram: ok"
            if html_text and resp.status_code == 400:
                # Telegram refused the markup: still deliver the short plain notice.
                _log.warning("Telegram refused the HTML report (HTTP 400); sending the short one")
                return self._send_telegram(client, title, body, silent=silent, reply_markup=reply_markup,
                                           on_message=on_message)
            return False, _mask(
                f"Telegram HTTP {resp.status_code}: {resp.text[:160]}",
                self.telegram_bot_token, self.webhook_url,
            )
        except httpx.HTTPError as exc:
            return False, _mask(f"Telegram error: {exc}", self.telegram_bot_token, self.webhook_url)

    @staticmethod
    def _sent_message(resp: httpx.Response, text: str, on_message: Callable[[int, str], None]) -> None:
        """Pass Telegram's `message_id` of what was just sent (TL-19); a reply without one is skipped."""
        try:
            message_id = resp.json()["result"]["message_id"]
        except (ValueError, KeyError, TypeError):
            return                      # an old fake or proxy reply: nothing to close later
        try:
            on_message(int(message_id), text)
        except Exception as exc:
            _log.warning("Could not keep the Telegram message id (%s)", type(exc).__name__)

    def _send_webhook(self, client: httpx.Client, title: str, body: str, severity: str) -> tuple[bool, str]:
        ascii_title = " ".join(title.encode("ascii", "ignore").decode("ascii").split())[:200] or self.app_name
        try:
            resp = client.post(
                self.webhook_url,
                json={"title": title, "message": body, "severity": severity, "source": "baton"},
                headers={"Title": ascii_title},
            )
            if 200 <= resp.status_code < 300:
                return True, "Webhook: ok"
            return False, _mask(
                f"Webhook HTTP {resp.status_code}: {resp.text[:160]}",
                self.telegram_bot_token, self.webhook_url,
            )
        except httpx.HTTPError as exc:
            return False, _mask(f"Webhook error: {exc}", self.telegram_bot_token, self.webhook_url)

    def _send_telegram_photo(
        self,
        client: httpx.Client,
        title: str,
        body: str,
        photo_path: Path,
        mime: str,
        *,
        silent: bool = False,
    ) -> tuple[bool, str]:
        url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendPhoto"
        caption = f"{title}\n{body}".strip()[:1020]
        data = {"chat_id": self.telegram_chat_id, "caption": caption}
        if silent:
            data["disable_notification"] = "true"
        try:
            with photo_path.open("rb") as fh:
                resp = client.post(
                    url,
                    data=data,
                    files={"photo": (photo_path.name, fh, mime)},
                )
            if 200 <= resp.status_code < 300:
                return True, "Telegram: ok (photo)"
            return False, _mask(
                f"Telegram photo HTTP {resp.status_code}: {resp.text[:160]}",
                self.telegram_bot_token, self.webhook_url,
            )
        except (httpx.HTTPError, OSError) as exc:
            return False, _mask(f"Telegram photo error: {exc}", self.telegram_bot_token, self.webhook_url)

    def send_sync(
        self,
        title: str,
        body: str,
        *,
        severity: str = "info",
        photo: tuple[Path, str] | None = None,
        telegram_html: str | None = None,
        approval: bool = False,
        reply_markup: dict | None = None,
        on_telegram_message: Callable[[int, str], None] | None = None,
        own: dict[str, Any] | bool | None = None,
    ) -> tuple[bool, list[str]]:
        """Send to all configured channels synchronously. Returns `(any_ok, messages)`.

        `telegram_html` replaces title + body on Telegram only (HTML parse mode);
        the webhook always gets the short plain title and body. Every text is
        passed through `secret_scrub.scrub` first (TL-18). Approvals bypass
        quiet hours; other Telegram deliveries check the clock here after any rewrite.
        `on_telegram_message(message_id, text)` gets Telegram's id of a message sent
        without a photo, so it can be edited later (TL-19).
        `own`: what Huo's own notice says instead (`WebPush.send`), or False for none (HX-59)."""
        if not self.configured:
            return False, ["No notification channels configured."]
        # TL-18: the one gate every notice passes; keys an agent saw never leave.
        title, body = scrub(title), scrub(body)
        telegram_html = scrub(telegram_html) if telegram_html else telegram_html
        results: list[str] = []
        any_ok = False
        with self._client_factory() as client:
            if self.telegram_ready:
                prefs = self.preferences
                silent = not approval and (severity != "bad" or prefs.quiet_failures) and prefs.is_quiet()
                if photo is not None:
                    ok, msg = self._send_telegram_photo(client, title, body, *photo, silent=silent)
                    if not ok or telegram_html:
                        # Photo refused, or it carried the short notice and the
                        # full report follows it as a message of its own.
                        ok, msg = self._send_telegram(client, title, body, telegram_html, silent=silent)
                else:
                    ok, msg = self._send_telegram(client, title, body, telegram_html, silent=silent,
                                                  reply_markup=reply_markup, on_message=on_telegram_message)
                any_ok = any_ok or ok
                results.append(msg)
            if self.webhook_ready:
                ok, msg = self._send_webhook(client, title, body, severity)
                any_ok = any_ok or ok
                results.append(msg)
        if own is not False and self.push_ready:
            ok, msg = self._send_push(title, body, own if isinstance(own, dict) else None, severity=severity, approval=approval)
            any_ok = any_ok or ok
            results.append(msg)
        return any_ok, results

    def send_async(
        self,
        title: str,
        body: str,
        *,
        severity: str = "info",
        photo: tuple[Path, str] | None = None,
        on_sent: Callable[[bool], None] | None = None,
        telegram_html: str | None = None,
        telegram_html_fn: Callable[[], str | None] | None = None,
        approval: bool = False,
        reply_markup: dict | None = None,
        on_telegram_message: Callable[[int, str], None] | None = None,
        own: dict[str, Any] | bool | None = None,
    ) -> None:
        """`telegram_html_fn`, when given, builds the Telegram HTML on the worker
        thread (a slow model rewrite); `telegram_html` is used if it fails."""
        if not self.configured:
            return

        def _worker() -> None:
            try:
                report = telegram_html
                if telegram_html_fn is not None:
                    try:
                        report = telegram_html_fn() or telegram_html
                    except Exception as exc:
                        _log.warning("Could not build the Telegram report (%s); sending today's one",
                                     type(exc).__name__)
                ok, msgs = self.send_sync(title, body, severity=severity, photo=photo,
                                          telegram_html=report, approval=approval,
                                          reply_markup=reply_markup, on_telegram_message=on_telegram_message, own=own)
                if not ok:
                    _log.warning("Notification delivery failed: %s", "; ".join(msgs))
                if on_sent is not None:
                    on_sent(ok)
            except Exception as exc:
                _log.warning("Notification worker error: %s", _mask(str(exc), self.telegram_bot_token, self.webhook_url))

        threading.Thread(target=_worker, daemon=True).start()

    def _mark_alert_notified(self, alert_id: int) -> None:
        if self.data_dir is None or not alert_id:
            return
        try:
            with db.connect(self.data_dir) as conn:
                conn.execute("UPDATE alerts SET notified_at = ? WHERE id = ?", (time.time(), int(alert_id)))
        except Exception as exc:
            # Without the stamp the same alert can be sent again.
            _log.warning("Could not record that alert %s was notified (%s)", alert_id, type(exc).__name__)

    def notify_alert(self, alert: dict[str, Any]) -> None:
        """Hook for `AlertEngine.on_opened`: sends alert asynchronously and stamps `notified_at`."""
        if not self.configured:
            return
        title, body = self.format_alert(alert)
        aid = int(alert.get("id") or 0)
        sev = str(alert.get("severity") or "warn")
        markup = None
        if self.approvals is not None and self.telegram_ready:
            # GN-189: 1 h / 4 h / Until 08:00 (never on a new-login alert).
            try:
                markup = self.approvals.snooze_buttons(
                    str(alert.get("machine_id") or ""), str(alert.get("kind") or ""),
                    str(alert.get("machine_name") or ""))
            except Exception as exc:
                _log.warning("Could not add the Telegram snooze buttons (%s)", type(exc).__name__)
        self.send_async(
            title,
            body,
            severity=sev,
            on_sent=lambda ok: self._mark_alert_notified(aid) if (ok and aid) else None,
            reply_markup=markup,
        )

    def _first_task_photo(self, task: Any) -> tuple[Path, str] | None:
        if self.data_dir is None or not self.telegram_ready:
            return None
        arts = getattr(task, "artifacts", None) or []
        task_id = str(getattr(task, "id", "") or "")
        if not arts or not task_id:
            return None
        from .artifacts import resolve_artifact_path

        for item in arts:
            name = str(item.get("name") or "") if isinstance(item, dict) else ""
            resolved = resolve_artifact_path(self.data_dir, task_id, name)
            if resolved is not None:
                return resolved
        return None

    def notify_task(self, task: Any) -> None:
        """Notify on completed work, failures and chains stopped by an upstream task."""
        if not self.configured or not self.notify_tasks:
            return
        status = str(getattr(task, "status", "") or "")
        if fix_failed(task):
            # GN-176: the one automatic fix round failed too; one line, sent like a failure.
            if self.preferences.allows_task("failed", str(getattr(task, "repo", "") or "")):
                title, body = self.format_fix_failed(task)
                self.send_async(title, body, severity="bad")
            return
        stop = getattr(task, "limit_stop", None) or {}
        if status == "failed" and stop:
            # GN-226: one line when an agent's usage limit starts holding its queue; a second
            # run stopped by the same hold says nothing more (Tasks shows it).
            if stop.get("first") and self.preferences.allows_task("failed", str(getattr(task, "repo", "") or "")):
                title, body = self.format_limit_stop(task)
                self.send_async(title, body, severity="bad")
            return
        chain_stopped = status == "cancelled" and getattr(task, "message", "").startswith("Chain stopped because ")
        if status not in ("done", "failed") and not chain_stopped:
            return
        if not self.preferences.allows_task(status, str(getattr(task, "repo", "") or "")):
            return
        title, body = self.format_task(task)
        photo = self._first_task_photo(task) if status == "done" else None
        arts = getattr(task, "artifacts", None) or []
        if photo is not None and len(arts) > 1:
            extra = len(arts) - 1
            note = f"(+{extra} imagen más en {self.app_name})" if self.lang == "es" and extra == 1 else (
                f"(+{extra} imágenes más en {self.app_name})" if self.lang == "es" else f"(+{extra} more in {self.app_name})"
            )
            body = f"{body}\n{note}".strip()
        report = None
        next_task = None
        if self.telegram_ready and self.style == "detailed":
            next_task = self._next_task(task)
            try:
                report = self.format_task_html(task, next_task=next_task)
            except Exception as exc:
                _log.warning("Could not build the detailed task report (%s); sending the short one",
                             type(exc).__name__)
        # The rewrite runs on the delivery thread: it never delays the task.
        plain = ((lambda: self.plain_task_html(task, report, next_task=next_task))
                 if self.plain_on else None)
        self.send_async(title, body, severity="bad" if status == "failed" else "info", photo=photo,
                        telegram_html=report, telegram_html_fn=plain)

    def format_limit_stop(self, task: Any) -> tuple[str, str]:
        """GN-226: an agent hit its usage limit; its queue waits (until when, if known)."""
        es = self.lang == "es"
        stop = getattr(task, "limit_stop", None) or {}
        agent = AGENT_NAMES.get(str(stop.get("agent") or getattr(task, "agent", "")), str(getattr(task, "agent", "")))
        waiting = int(stop.get("waiting") or 0)
        at = stop.get("resets_at")
        clock = time.strftime("%H:%M", time.localtime(float(at) + 30)) if isinstance(at, (int, float)) else ""
        title_text = str(getattr(task, "title", "") or "")[:80]
        title = (f"⏸ {self.app_name} · {agent} sin cuota" if es else f"⏸ {self.app_name} · {agent} out of quota")
        if es:
            when = f"hasta las {clock}" if clock else "hasta que la página Cuotas muestre margen"
            line = (f"{agent} alcanzó su límite de uso en «{title_text}» (se conserva su worktree). "
                    f"{waiting} tareas suyas en cola esperan {when}; los demás agentes siguen. "
                    "Reinténtala con un clic en su página.")
        else:
            when = f"until {clock}" if clock else "until the Quotas page shows room again"
            line = (f"{agent} hit its usage limit in «{title_text}» (its worktree is kept). "
                    f"{waiting} of its queued tasks wait {when}; other agents keep going. "
                    "Retry it with one click on its page.")
        return title, f"{line}\n{self.task_url(task)}"

    def format_subagents(self, task: Any, info: dict[str, Any]) -> tuple[str, str]:
        """GN-228: a running task's agent opened subagents (kind "first"), or now runs more
        at once than the owner's threshold (kind "threshold"). A notice only."""
        es = self.lang == "es"
        agent = AGENT_NAMES.get(str(getattr(task, "agent", "")), str(getattr(task, "agent", "")))
        title_text = str(getattr(task, "title", "") or "")[:80]
        repo = str(getattr(task, "repo", "") or "")
        running = int(info.get("running") or 0)
        counts: dict[str, int] = {}
        for model in info.get("running_models") or []:
            counts[model] = counts.get(model, 0) + 1
        unknown = "modelo desconocido" if es else "model unknown"
        models = ", ".join(f"{n} × {m or unknown}" for m, n in sorted(counts.items(), key=lambda kv: (not kv[0], kv[0])))
        threshold = int(info.get("threshold") or 0)
        if info.get("kind") == "threshold":
            title = f"{self.app_name} · Más subagentes a la vez" if es else f"{self.app_name} · More subagents at once"
            what = (f"«{title_text}» ({repo}) tiene ahora {running} subagentes a la vez (más de {threshold})"
                    if es else f"“{title_text}” ({repo}) now runs {running} subagents at once (over {threshold})")
        else:
            title = f"{self.app_name} · Subagentes en una tarea" if es else f"{self.app_name} · Subagents in a task"
            opened = int(info.get("opened") or running)
            what = (f"«{title_text}» ({repo}) ha abierto {opened} subagente{'s' if opened != 1 else ''}; "
                    f"{running} en marcha ahora" if es else
                    f"“{title_text}” ({repo}) opened {opened} subagent{'s' if opened != 1 else ''}; "
                    f"{running} running now")
        if models:
            what += f" ({models})"
        line = f"{what}. {self._quota_text(agent, info.get('quota') or {})} "
        line += "Es solo un aviso: la tarea sigue." if es else "A notice only: the task goes on."
        return title, f"{line}\n{self.task_url(task)}"

    def _quota_text(self, agent: str, quota: dict[str, Any]) -> str:
        """The agent's 5-hour and weekly windows as the Quotas page last read them."""
        es = self.lang == "es"
        parts = []
        for kind, label in (("5h", "5 h"), ("week", "semana" if es else "week")):
            view = quota.get(kind)
            if not view:
                parts.append(f"{label} sin lectura" if es else f"{label} not read")
                continue
            text = f"{label} {view.get('used', 0):.0f} % usado" if es else f"{label} {view.get('used', 0):.0f}% used"
            age = float(view.get("age_s") or 0)
            if age > 1800:
                text += f" (leído hace {age / 3600:.0f} h)" if es else f" (read {age / 3600:.0f} h ago)"
            parts.append(text)
        return (f"Cuota de {agent}: {', '.join(parts)}." if es else f"{agent} quota: {', '.join(parts)}.")

    def format_plan_amendment(self, info: dict[str, Any]) -> tuple[str, str]:
        """AO-12: one line when the lead's amendment turn for an objective ends. The
        reason is the journal's (it quotes the lead's rationale, unchecked)."""
        es = self.lang == "es"
        outcome = str(info.get("outcome") or "")
        goal = " ".join(str(info.get("goal") or "").split())[:80]
        revision = int(info.get("revision") or 0)
        lead = AGENT_NAMES.get(str(info.get("lead") or ""), str(info.get("lead") or ""))
        if outcome == "installed":
            title = f"{self.app_name} · Plan corregido" if es else f"{self.app_name} · Plan amended"
            what = (f"{lead} ha instalado la revisión {revision} de «{goal}»" if es
                    else f"{lead} installed revision {revision} of “{goal}”")
        else:
            title = f"{self.app_name} · Plan sin corregir" if es else f"{self.app_name} · Plan not amended"
            what = (f"«{goal}»: no hay revisión {revision} ({outcome})" if es
                    else f"“{goal}”: no revision {revision} ({outcome})")
        reason = " ".join(str(info.get("reason") or "").split())[:300]
        url = f"{self.public_url or LOCAL_URL}/townhall/orchestrations/{quote(str(info.get('objective_id') or ''))}"
        return title, f"{what}. {reason}\n{url}"

    def notify_plan_amendment(self, info: dict[str, Any]) -> None:
        """Hook for `OrchestrationService.on_amendment`: sent like a notice that needs a
        look (also under "failures only"), never for a muted repo. The text passes the
        TL-18 scrub in `send_sync`."""
        if not self.configured or not self.notify_tasks:
            return
        if not self.preferences.allows_task("failed", str(info.get("repo") or "")):
            return
        title, body = self.format_plan_amendment(info)
        self.send_async(title, body, severity="info" if info.get("outcome") == "installed" else "warn")

    def notify_subagents(self, task: Any, info: dict[str, Any]) -> None:
        """Hook for `Runner.on_subagents` (GN-228): at most two per task, decided by
        `subagents.Watch`. Sent like the other notices that need a look (also under
        "failures only"), never for a muted repo, silently in quiet hours."""
        if not self.configured or not self.notify_tasks:
            return
        if not self.preferences.allows_task("failed", str(getattr(task, "repo", "") or "")):
            return
        title, body = self.format_subagents(task, info)
        self.send_async(title, body, severity="warn")

    def format_guard_stop(self, task: Any, stop: dict[str, Any], *, buttons: bool) -> tuple[str, str]:
        """AO-14: the run agent-guard kept refusing was stopped; the last refused command,
        through the secret scrub (`guard_stop.refusal`; `send_sync` scrubs again)."""
        from .guard_stop import why

        es = self.lang == "es"
        agent = str(getattr(task, "agent", "") or "Agent")
        title = (f"🛑 {self.app_name} · agent-guard paró una tarea · {agent}" if es
                 else f"🛑 {self.app_name} · agent-guard stopped a task · {agent}")
        count = why(stop)
        if es:
            count = (count.replace("refusals in a row", "rechazos seguidos")
                     .replace("refusals in all", "rechazos en total"))
        lines = [f"{'Tarea' if es else 'Task'}: {getattr(task, 'title', '')}"[:200],
                 f"{'Motivo' if es else 'Why'}: {count}"]
        if stop.get("what"):
            lines.append(f"{'Último rechazado' if es else 'Last refused'}: {stop['what']}"[:260])
        where = self.task_url(task)
        if stop.get("can_continue"):
            until = time.strftime("%H:%M", time.localtime(float(stop.get("deadline") or 0)))
            lines.append(f"El worktree se conserva. Espera hasta las {until}." if es
                         else f"The worktree is kept. Waits until {until}.")
            lines.append((f"Continúa o cancela aquí o en {where}" if es else f"Continue or cancel here or at {where}")
                         if buttons else (f"Decide en {where}" if es else f"Decide at {where}"))
        else:
            lines.append(f"La tarea terminó; lo que cambió sigue en el worktree. {where}" if es
                         else f"The task ended; what it changed stays in the worktree. {where}")
        return title, "\n".join(lines)

    def notify_guard_stop(self, task: Any, stop: dict[str, Any]) -> None:
        """Hook for `Runner.on_guard_stop` (AO-14): one line per stop, with Continue and
        Cancel when the task waits. Sent like a failure notice, never for a muted repo."""
        if not self.configured or not self.notify_tasks:
            return
        if not self.preferences.allows_task("failed", str(getattr(task, "repo", "") or "")):
            return
        markup = None
        if stop.get("can_continue") and self.approvals is not None and self.telegram_ready:
            try:
                markup = self.approvals.guard_buttons(str(getattr(task, "id", "") or ""),
                                                      float(stop.get("deadline") or 0))
            except Exception as exc:
                _log.warning("Could not add the Telegram agent-guard buttons (%s)", type(exc).__name__)
        title, body = self.format_guard_stop(task, stop, buttons=markup is not None)
        self.send_async(title, body, severity="warn", reply_markup=markup)

    def format_task_question(self, task: Any, question: dict[str, Any], *, buttons: bool) -> tuple[str, str]:
        """AO-04: a running task's agent asks; its words are labelled as unchecked."""
        es = self.lang == "es"
        agent = str(getattr(task, "agent", "") or "Agent")
        title = (f"❓ {self.app_name} · Pregunta de una tarea · {agent}" if es
                 else f"❓ {self.app_name} · A task asks · {agent}")
        lines = [f"{'Tarea' if es else 'Task'}: {getattr(task, 'title', '')}"[:200],
                 (f"Del agente, sin comprobar: {question.get('text', '')}" if es
                  else f"From the agent, unchecked: {question.get('text', '')}")]
        until = time.strftime("%H:%M", time.localtime(float(question.get("deadline") or 0)))
        default = str(question.get("default") or "")
        if es:
            lines.append(f"Espera hasta las {until}; después: {default}" if default
                         else f"Espera hasta las {until}; después sigue sin respuesta.")
        else:
            lines.append(f"Waits until {until}; then: {default}" if default
                         else f"Waits until {until}; then it goes on without an answer.")
        where = self.task_url(task)
        if buttons:
            lines.append(f"Toca una opción, o escribe en {where}" if es else f"Tap an option, or write at {where}")
        else:
            lines.append(f"Responde en {where}" if es else f"Answer at {where}")
        lines.append("Una respuesta no da ningún permiso." if es else "An answer grants no permission.")
        return title, "\n".join(lines)

    def on_task_question(self, task: Any, question: dict[str, Any], event: str) -> None:
        """Hook for `Runner.on_question` (AO-04): send a new question, close a settled one.

        Sent like the notices that need a look (also under "failures only"), never for
        a muted repo, silently in quiet hours. The text passes the TL-18 scrub in `send_sync`."""
        if event == "settled":
            if self.approvals is None:
                return
            state = str(question.get("state") or "")
            how = {"answered": "page" if question.get("via") != "telegram" else "", "expired": "expired"}.get(
                state, "ended")
            if how:
                self.approvals.settle_question(str(getattr(task, "id", "")), str(question.get("id") or ""), how)
            return
        if not self.configured or not self.notify_tasks:
            return
        if not self.preferences.allows_task("failed", str(getattr(task, "repo", "") or "")):
            return
        task_id, qid = str(getattr(task, "id", "") or ""), str(question.get("id") or "")
        markup = None
        if self.approvals is not None and self.telegram_ready and question.get("options"):
            try:
                markup = self.approvals.question_buttons(task_id, qid, list(question["options"]),
                                                         float(question.get("deadline") or 0))
            except Exception as exc:
                _log.warning("Could not add the Telegram question buttons (%s)", type(exc).__name__)
        title, body = self.format_task_question(task, question, buttons=markup is not None)
        remember = None
        if self.approvals is not None:
            approvals = self.approvals
            remember = lambda message_id, text: approvals.question_sent(task_id, qid, message_id, text)  # noqa: E731
        self.send_async(title, body, severity="warn", reply_markup=markup, on_telegram_message=remember)

    def format_task_plan(self, task: Any, plan: dict[str, Any], *, buttons: bool) -> tuple[str, str]:
        """AO-07: a "Plan first" task's plan to approve; the plan is labelled as the agent's."""
        from .task_plan import TELEGRAM_PLAN

        es = self.lang == "es"
        agent = str(getattr(task, "agent", "") or "Agent")
        number = int(plan.get("round") or 1)
        title = (f"📝 {self.app_name} · Plan por aprobar · {agent}" if es
                 else f"📝 {self.app_name} · Plan to approve · {agent}")
        if number > 1:
            title += f" · {number}"
        text = str(plan.get("text") or "")
        if len(text) > TELEGRAM_PLAN:
            text = text[:TELEGRAM_PLAN].rstrip() + ("\n… (el resto, en la página)" if es else "\n… (the rest is on the page)")
        until = time.strftime("%H:%M", time.localtime(float(plan.get("deadline") or 0)))
        where = self.task_url(task)
        lines = [f"{'Tarea' if es else 'Task'}: {getattr(task, 'title', '')}"[:200],
                 "Plan del agente, sin comprobar:" if es else "The agent's plan, unchecked:", text, "",
                 (f"Espera hasta las {until}; después la tarea se para sin cambiar nada." if es
                  else f"Waits until {until}; then the task stops without changing anything.")]
        if buttons:
            lines.append(f"Aprueba o cancela aquí; para cambiarlo, escribe una nota en {where}" if es
                         else f"Approve or cancel here; to change it, write a note at {where}")
        else:
            lines.append(f"Decide en {where}" if es else f"Decide at {where}")
        return title, "\n".join(lines)

    def on_task_plan(self, task: Any, plan: dict[str, Any], event: str) -> None:
        """Hook for `Runner.on_plan` (AO-07): send a plan to approve, close a decided one.

        Sent like the notices that need a look (also under "failures only"), never for a
        muted repo. The text passes the TL-18 scrub in `send_sync`."""
        from .task_plan import round_id

        task_id = str(getattr(task, "id", "") or "")
        rid = round_id(int(plan.get("round") or 1))
        if event == "settled":
            if self.approvals is not None:
                self.approvals.settle_question(task_id, rid, str(plan.get("how") or "ended"))
            return
        if not self.configured or not self.notify_tasks:
            return
        if not self.preferences.allows_task("failed", str(getattr(task, "repo", "") or "")):
            return
        markup = None
        if self.approvals is not None and self.telegram_ready:
            try:
                markup = self.approvals.plan_buttons(task_id, rid, float(plan.get("deadline") or 0))
            except Exception as exc:
                _log.warning("Could not add the Telegram plan buttons (%s)", type(exc).__name__)
        title, body = self.format_task_plan(task, plan, buttons=markup is not None)
        remember = None
        if self.approvals is not None:
            approvals = self.approvals
            remember = lambda message_id, text: approvals.question_sent(task_id, rid, message_id, text)  # noqa: E731
        self.send_async(title, body, severity="warn", reply_markup=markup, on_telegram_message=remember)

    def format_worker_request(self, info: dict[str, Any], *, buttons: bool) -> tuple[str, str]:
        """AO-08: a worker a chat's agent asked for, with what it would really be allowed."""
        from .task_plan import TELEGRAM_PLAN

        es = self.lang == "es"
        agent = AGENT_NAMES.get(str(info.get("agent") or ""), str(info.get("agent") or "Agent"))
        title = f"🧩 {self.app_name} · {'Petición de worker' if es else 'Worker request'} · {agent}"
        text = str(info.get("instructions") or "").strip()
        if len(text) > TELEGRAM_PLAN:
            text = text[:TELEGRAM_PLAN].rstrip() + ("\n… (el resto, en el chat)" if es else "\n… (the rest is in the chat)")
        link = self.chat_link(info) or f"{self.public_url or LOCAL_URL}/chat"
        lines = []
        if info.get("folder"):
            lines.append(f"{'Carpeta' if es else 'Folder'}: {info['folder']}")
        lines.append(f"{'Qué' if es else 'What'}: {info.get('what') or ''}"[:260])
        if info.get("role"):
            lines.append(f"{'Papel' if es else 'Role'}: {info['role']}")
        lines += ["Instrucciones del agente, sin comprobar:" if es else "The agent's instructions, unchecked:", text, ""]
        if info.get("who"):
            lines.append(f"{'Huo sugiere' if es else 'Huo suggests'}: {info['who']}")
            lines.append(f"{'Permisos' if es else 'Permissions'}: {info.get('permissions') or ''}")
        elif info.get("reason"):
            lines.append(str(info["reason"]))
        if buttons:
            lines.append(f"Aprueba o deniega aquí; para cambiarla, escribe una nota en {link}" if es
                         else f"Approve or deny here; to change it, write a note at {link}")
        else:
            lines.append(f"Decide en {link}" if es else f"Decide at {link}")
        return title, "\n".join(lines)

    def notify_worker_request(self, info: dict[str, Any]) -> None:
        """AO-08: Approve and Deny on Telegram for a worker request (Change is on the chat page).

        Sent like an approval (quiet hours do not hold it back), never for a muted repo.
        The text passes the TL-18 scrub in `send_sync`."""
        from .worker_requests import round_id

        if not self.configured:
            return
        if not self.preferences.allows_task("failed", str(info.get("repo") or "")):
            return
        thread_id, rid = str(info.get("thread_id") or ""), round_id(str(info.get("rid") or ""))
        markup = None
        if self.approvals is not None and self.telegram_ready and info.get("who"):
            try:
                markup = self.approvals.worker_buttons(thread_id, rid)
            except Exception as exc:
                _log.warning("Could not add the Telegram worker buttons (%s)", type(exc).__name__)
        title, body = self.format_worker_request(info, buttons=markup is not None)
        open_row = self.open_chat_row(info)
        rows = list((markup or {}).get("inline_keyboard") or []) + ([open_row] if open_row else [])
        remember = None
        if self.approvals is not None and markup is not None:
            approvals = self.approvals
            remember = lambda message_id, text: approvals.question_sent(thread_id, rid, message_id, text)  # noqa: E731
        self.send_async(title, body, severity="warn", approval=True,
                        reply_markup={"inline_keyboard": rows} if rows else None, on_telegram_message=remember)

    @staticmethod
    def _titles(tasks: list[Any]) -> str:
        out = ", ".join(f"«{str(getattr(t, 'title', '') or '')[:60]}»" for t in tasks[:3])
        return out + (f" (+{len(tasks) - 3})" if len(tasks) > 3 else "")

    def format_interrupted(self, tasks: list[Any], continued: dict[str, Any] | None = None) -> tuple[str, str]:
        """GN-153: one line for every task a restart cut, instead of one failure each.
        TL-13: `continued` maps the ones Huo continued by itself to their continuation;
        the line names them, and what is left for the owner."""
        es = self.lang == "es"
        continued = continued or {}
        n = len(tasks)
        going = [t for t in tasks if str(getattr(t, "id", "")) in continued]
        left = [t for t in tasks if str(getattr(t, "id", "")) not in continued]
        if left:
            title = (f"⏸ {self.app_name} · Interrumpidas por un reinicio" if es
                     else f"⏸ {self.app_name} · Interrupted by a restart")
        else:
            title = (f"▶ {self.app_name} · Continúa tras un reinicio" if es
                     else f"▶ {self.app_name} · Continuing after a restart")
        if es:
            what = "1 tarea se cortó" if n == 1 else f"{n} tareas se cortaron"
            line = f"{what} al pararse {self.app_name} (reinicio, actualización o PC en suspensión): {self._titles(tasks)}."
            if not going:
                line += " Continúa desde la rama en la página de la tarea."
            elif not left:
                line += f" {self.app_name} {'la continúa' if n == 1 else 'las continúa'} desde su rama."
            else:
                line += (f" Sigue sola desde su rama: {self._titles(going)}. Esperan por ti (continúa desde "
                         f"la rama en la página de la tarea): {self._titles(left)}.")
        else:
            what = "1 task was cut" if n == 1 else f"{n} tasks were cut"
            line = (f"{what} when {self.app_name} stopped (a restart, an update or the PC sleeping): "
                    f"{self._titles(tasks)}.")
            if not going:
                line += " Continue from the branch on the task's page."
            elif not left:
                line += f" {self.app_name} continues {'it from its' if n == 1 else 'them from their'} branch."
            else:
                line += (f" Going on from its branch by itself: {self._titles(going)}. Waiting for you "
                         f"(continue from the branch on the task's page): {self._titles(left)}.")
        base = self.public_url or LOCAL_URL
        if left:
            url = self.task_url(left[0]) if len(left) == 1 else f"{base}/tasks?status=failed"
        else:
            url = self.task_url(continued[str(getattr(going[0], "id", ""))]) if n == 1 else f"{base}/tasks"
        return title, f"{line}\n{url}"

    def format_flaky(self, entry: dict[str, Any]) -> tuple[str, str]:
        """GN-173: one line when a failed CI job passed on Baton's one re-run."""
        es = self.lang == "es"
        repo = str(entry.get("repo") or "")
        names = [str(n) for n in entry.get("names") or []]
        shown = ", ".join(names[:3]) + (f" (+{len(names) - 3})" if len(names) > 3 else "")
        title = (f"🔁 {self.app_name} · Prueba inestable" if es
                 else f"🔁 {self.app_name} · Flaky test")
        line = (f"{repo}: {shown} falló en GitHub y pasó al repetirla; se ha anotado en /settings para arreglarla."
                if es else
                f"{repo}: {shown} failed on GitHub and passed on the re-run; recorded on /settings to fix.")
        url = str(entry.get("pr_url") or "")
        return title, f"{line}\n{url}" if url else line

    def format_fix_failed(self, task: Any) -> tuple[str, str]:
        """GN-176: one line when the automatic fix round's checks failed too."""
        es = self.lang == "es"
        repo = str(getattr(task, "repo", "") or "")
        title_text = str(getattr(task, "title", "") or "").removeprefix(TITLE_PREFIX)[:80]
        title = (f"🛠 {self.app_name} · El arreglo automático también falló" if es
                 else f"🛠 {self.app_name} · Automatic fix failed too")
        line = (f"{repo}: «{title_text}» sigue fallando en GitHub tras su ronda automática de arreglo; "
                "la pull request queda abierta para ti." if es else
                f"{repo}: “{title_text}” still fails on GitHub after its automatic fix round; "
                "the pull request is left open for you.")
        url = str(getattr(task, "pr_url", "") or "") or self.task_url(task)
        return title, f"{line}\n{url}" if url else line

    def format_map_guard(self, entry: dict[str, Any]) -> tuple[str, str]:
        """GN-174: one line when a task map is broken after a merge and Baton could not repair it,
        or repaired it but could not merge the repair."""
        es = self.lang == "es"
        pid = str(entry.get("pid") or "")
        problem = str(entry.get("problem") or "")[:300]
        title = (f"🧭 {self.app_name} · Mapa de tareas roto" if es
                 else f"🧭 {self.app_name} · Task map broken")
        if entry.get("kind") == "repair_open":
            line = (f"{pid}: {self.app_name} reparó el mapa de tareas, pero no pudo fusionar la reparación "
                    f"({problem}); la cola espera hasta que se fusione." if es else
                    f"{pid}: {self.app_name} repaired the task map but could not merge the repair "
                    f"({problem}); the queue waits until it merges.")
            url = str(entry.get("pr_url") or "")
        else:
            line = (f"{pid}: la cola espera hasta que se arregle STATUS.md. {problem}" if es else
                    f"{pid}: the queue waits until STATUS.md is fixed. {problem}")
            parts = pid.split("/")
            path = f"projects/{parts[2]}/STATUS.md" if len(parts) > 2 else "STATUS.md"
            url = f"https://github.com/{parts[0]}/{parts[1]}/blob/HEAD/{path}" if len(parts) > 1 else ""
        return title, f"{line}\n{url}" if url else line

    def notify_map_guard(self, entry: dict[str, Any]) -> None:
        """Hook for `MapGuard.alert`: a broken map stops every map run of its project."""
        if not self.configured or not self.notify_tasks:
            return
        repo = "/".join(str(entry.get("pid") or "").split("/")[:2])
        if not self.preferences.allows_task("failed", repo):   # sent like a failure
            return
        title, body = self.format_map_guard(entry)
        self.send_async(title, body, severity="bad")

    def format_left_open_wait(self, entry: dict[str, Any]) -> tuple[str, str]:
        """GN-175: a queued map run has waited over 30 minutes on a pull request Baton left open."""
        es = self.lang == "es"
        item, pid = str(entry.get("item") or ""), str(entry.get("pid") or "")
        minutes = int(entry.get("minutes") or 0)
        title = (f"⏳ {self.app_name} · La cola espera una pull request" if es
                 else f"⏳ {self.app_name} · The queue waits on a pull request")
        line = (f"{pid}: {item} espera desde hace {minutes} min a una pull request que quedó abierta; "
                "fusiónala o ciérrala para que siga la cola." if es else
                f"{pid}: {item} has waited {minutes} min on a pull request left open; "
                "merge or close it to let the queue go on.")
        url = str(entry.get("pr_url") or "")
        return title, f"{line}\n{url}" if url else line

    def notify_left_open_wait(self, entry: dict[str, Any]) -> None:
        """Hook for `LeftOpenWatch.alert`."""
        if not self.configured or not self.notify_tasks:
            return
        repo = "/".join(str(entry.get("pid") or "").split("/")[:2])
        if not self.preferences.allows_task("failed", repo):
            return
        title, body = self.format_left_open_wait(entry)
        self.send_async(title, body, severity="warn")

    def notify_race(self, race: Any, tasks: list[Any]) -> None:
        """AO-15: the judge of a race has said which one it recommends."""
        repo = str(getattr(tasks[0], "repo", "") or "") if tasks else ""
        if not tasks or not self.configured or not self.notify_tasks or not self.preferences.allows_task("done", repo):
            return
        es, best = self.lang == "es", next((t for t in tasks if t.id == race.verdict.get("winner")), None)
        who = race.judge.get("label", "")
        if best is None:
            said = f"{who} no recomienda ninguna." if es else f"{who} recommends none of them."
        else:
            name = AGENT_NAMES.get(best.agent, best.agent) + (f" · {best.model}" if best.model else "")
            said = f"{who} recomienda la de {name}. Tú eliges." if es else f"{who} recommends {name}'s. You choose."
        link = f"{self.public_url or LOCAL_URL}/tasks/{(best or tasks[0]).id}#race"
        self.send_async(f"{self.app_name} · {'Carrera' if es else 'Race'}: {tasks[0].title}"[:200], f"{said}\n{link}")

    def notify_flaky(self, entry: dict[str, Any]) -> None:
        """Hook for `Runner.on_flaky`: a test that passed only on the re-run."""
        if not self.configured or not self.notify_tasks:
            return
        # Something to fix, like a failure: sent under "failures only" too.
        if not self.preferences.allows_task("failed", str(entry.get("repo") or "")):
            return
        title, body = self.format_flaky(entry)
        self.send_async(title, body, severity="warn")

    def notify_paused(self, template: Any, reason: str) -> None:
        """Hook for `RecurringTasks.on_paused` (HX-79): one was switched off because it could not go on."""
        if not self.configured or not self.notify_tasks or not self.preferences.allows_task("failed", str(template.repo or "")):
            return
        t = strings(self.lang)
        body = t["rt_paused_body"].format(title=template.title, reason=t.get(reason, reason))
        self.send_async(f"⏸️ {self.app_name} · {t['rt_paused_title']}", f"{body}\n{self.public_url or LOCAL_URL}/tasks/recurring#tpl-{template.id}", severity="bad")

    def notify_flow(self, run: Any, line: Any) -> None:
        """Hook for `Flows.on_waits` (HX-80): a run of a workflow asks him something, or it cannot go on alone."""
        from .flow_runs import ASKING, in_words

        if not self.configured or not self.notify_tasks or not self.preferences.allows_task("failed", ""):
            return
        t, asks = strings(self.lang), run.state == ASKING
        said = str(line.more.get("text") or "")[:400] if asks else in_words(t, run.why)
        self.send_async(f"{'❓' if asks else '⏸️'} {self.app_name} · {t['fl_told_asks' if asks else 'fl_told_paused']}",
                        f"{run.name}: {said}\n{self.public_url or LOCAL_URL}/tasks/workflows?run={run.id}", severity="warn" if asks else "bad")

    def notify_aide(self, aide: Any, titles: list[str]) -> None:
        """Hook for `Looks.on_news` (HX-116): a helper that looked around at one of its times proposes something new.
        News of a chat, so the same switch, mutes and quiet hours. What was already on its list is not told again."""
        if not self.configured or not self.preferences.chats or not self.preferences.allows_task("done", aide.repo):
            return
        t, link = strings(self.lang), f"/helpers?id={aide.id}"
        said = t["hp_proposed_1"] if len(titles) == 1 else t["hp_proposed_n"].format(n=len(titles))
        some = [title[:120] for title in titles[:3]]
        self.send_async(f"💡 {self.app_name} · {aide.name} · {said}", "\n".join([*(f"- {one}" for one in some), (self.public_url or LOCAL_URL) + link]), severity="info",
                        own={"title": f"{aide.name} · {said}", "body": "\n".join(some), "link": link, "tag": f"aide-{aide.id}", "again": True})

    def notify_interrupted(self, tasks: list[Any], continued: dict[str, Any] | None = None) -> None:
        """After a restart, the tasks `Runner.recover()` marked interrupted, in one message,
        with the ones TL-13 continued by itself (`continued`: interrupted id -> continuation)."""
        if not self.configured or not self.notify_tasks:
            return
        prefs = self.preferences
        shown = [t for t in tasks if prefs.allows_task("failed", str(getattr(t, "repo", "") or ""))]
        if not shown:
            return
        continued = continued or {}
        title, body = self.format_interrupted(shown, continued)
        waiting = any(str(getattr(t, "id", "")) not in continued for t in shown)
        self.send_async(title, body, severity="bad" if waiting else "warn")

    def _valid_until(self, info: dict[str, Any]) -> str:
        """TL-14: "Valid until 14:12" in his zone, or "" when the request carries no end."""
        expires = info.get("expires")
        if isinstance(expires, bool) or not isinstance(expires, (int, float)) or expires <= 0:
            return ""
        try:
            clock = self.preferences.clock(float(expires))
        except (ValueError, OverflowError, OSError) as exc:
            _log.warning("Could not format the approval end time (%s)", type(exc).__name__)
            return ""
        return f"Válido hasta las {clock}." if self.lang == "es" else f"Valid until {clock}."

    def format_permission(self, info: dict[str, Any], *, buttons: bool = False) -> tuple[str, str]:
        es = self.lang == "es"
        agent = str(info.get("agent_label") or info.get("agent") or "Agent")
        folder = str(info.get("folder") or "")
        command = str(info.get("command") or "").strip()
        summary = str(info.get("title") or info.get("kind") or "").strip()
        title = (f"🔐 {self.app_name} · Permiso pendiente · {agent}" if es
                 else f"🔐 {self.app_name} · Approval waiting · {agent}")
        lines: list[str] = []
        if folder:
            lines.append(f"Carpeta: {folder}" if es else f"Folder: {folder}")
        if command:
            lines.append((f"Comando: {command}" if es else f"Command: {command}")[:260])
        elif summary:
            lines.append(summary[:260])
        link = self.chat_link(info)
        if buttons:
            lines.append(
                ("Usa los botones de abajo o abre el chat antes de que caduque." if link else
                 f"Usa los botones de abajo o abre /chat en {self.app_name} antes de que caduque.")
                if es else
                ("Use the buttons below or open the chat before it times out." if link else
                 f"Use the buttons below or open /chat in {self.app_name} before it times out.")
            )
        else:
            lines.append(
                ("Abre el chat para permitir o denegar antes de que caduque." if link else
                 f"Abre /chat en {self.app_name} para permitir o denegar antes de que caduque.")
                if es else
                ("Open the chat to allow or deny before it times out." if link else
                 f"Open /chat in {self.app_name} to allow or deny before it times out.")
            )
        until = self._valid_until(info)
        if until:
            lines.append(until + (" Después se deniega sola." if es else " Then it is denied."))
        if link:
            lines.append(link)          # TL-19: the exact chat, not the chat page
        return title, "\n".join(lines)

    def format_question(self, info: dict[str, Any]) -> tuple[str, str]:
        """A question with options from the agent (GN-163): what it asks and where to answer."""
        es = self.lang == "es"
        agent = str(info.get("agent_label") or info.get("agent") or "Agent")
        title = (f"❓ {self.app_name} · Pregunta pendiente · {agent}" if es
                 else f"❓ {self.app_name} · Question waiting · {agent}")
        lines: list[str] = []
        if info.get("folder"):
            lines.append(f"{'Carpeta' if es else 'Folder'}: {info['folder']}")
        questions = info.get("questions") if isinstance(info.get("questions"), list) else []
        lines.extend(chat_questions.notification_lines(questions) if questions
                     else [str(info.get("title") or "")[:260]])
        where = self.chat_link(info) or f"{self.public_url or LOCAL_URL}/chat"
        lines.append(
            f"Responde en {where} antes de que caduque; nunca se responde sola."
            if es else
            f"Answer at {where} before it times out; it is never answered for you."
        )
        lines.append(self._valid_until(info))
        return title, "\n".join(line for line in lines if line)

    def notify_permission(self, info: dict[str, Any]) -> None:
        """Notify asynchronously when an agent chat approval has been waiting unanswered.

        With `approvals` set, Telegram also gets Allow once / Deny buttons (GN-139)."""
        if not self.configured:
            return
        open_row = self.open_chat_row(info)
        if info.get("kind") == "question":
            # GN-163: answered only on the page, with its options; no Allow once / Deny here.
            title, body = self.format_question(info)
            self.send_async(title, body, severity="warn", approval=True, own=self._own_permission(info),
                            reply_markup={"inline_keyboard": [open_row]} if open_row else None,
                            on_telegram_message=self._remember_message(info))
            return
        markup = None
        if self.approvals is not None and self.telegram_ready:
            try:
                markup = self.approvals.buttons(str(info.get("chat_id") or ""), str(info.get("id") or ""),
                                                info.get("expires"))
            except Exception as exc:
                _log.warning("Could not add the Telegram approval buttons (%s)", type(exc).__name__)
        title, body = self.format_permission(info, buttons=markup is not None)
        rows = list((markup or {}).get("inline_keyboard") or []) + ([open_row] if open_row else [])
        self.send_async(title, body, severity="warn", approval=True, own=self._own_permission(info),
                        reply_markup={"inline_keyboard": rows} if rows else None,
                        on_telegram_message=self._remember_message(info) if markup is not None else None)

    def _own_chat(self, info: dict[str, Any], label: str, text: str) -> dict[str, Any]:
        """HX-59: Huo's own notice about a conversation: its name, what happened, and the press opens it."""
        agent, thread = str(info.get("agent") or ""), str(info.get("thread_id") or "")
        name = str(info.get("agent_label") or AGENT_NAMES.get(agent, agent) or "Agent")
        title = self.chat_title(thread) if thread else ""
        said = f"{name} · {label}" if title else str(info.get("folder") or "")
        return {"title": title or f"{label} · {name}", "body": "\n".join(filter(None, (said, text))),
                "link": chat_approvals.thread_href(agent, thread) if agent else "/chat", "tag": f"chat-{thread or info.get('chat_id') or ''}"}

    def _own_permission(self, info: dict[str, Any]) -> dict[str, Any]:
        es, asks = self.lang == "es", info.get("kind") == "question"
        label = ("Pregunta" if es else "Question") if asks else ("Pide permiso" if es else "Asks for approval")
        questions = info.get("questions") if isinstance(info.get("questions"), list) else []
        text = str(questions[0].get("question") or "") if questions and isinstance(questions[0], dict) else ""
        text = text or str(info.get("command") or info.get("title") or "")
        left = float(info.get("expires") or 0) - time.time()
        return self._own_chat(info, label, " ".join(text.split())[:240]) | {"ttl": int(left) if left > 0 else 3600}

    def notify_unseen(self, info: dict[str, Any]) -> None:
        """HX-59: an approval or a question asked while no page shows its chat: Huo's own notice, at
        once. Telegram keeps its wait; its reminder then takes this one's place, without a sound."""
        self._own_only(self._own_permission(info) | {"again": True}, severity="warn", approval=True)

    def notify_update(self, own: dict[str, Any], *, severity: str = "info") -> None:
        """HX-95: Huo's own update, on his devices only (`update_view.tell`)."""
        self._own_only(own, severity=severity)

    def _own_only(self, own: dict[str, Any], *, severity: str = "info", approval: bool = False) -> None:
        if not self.push_ready:
            return
        threading.Thread(target=self._send_push, args=("", "", own), kwargs={"severity": severity, "approval": approval}, daemon=True).start()

    def format_chat(self, info: dict[str, Any]) -> tuple[str, str]:
        """One line for a chat that ended a long turn, met or hit a goal, or reached the usage limit."""
        es = self.lang == "es"
        kind = str(info.get("kind") or "turn")
        agent = str(info.get("agent_label") or info.get("agent") or "Agent")
        label = self._chat_label(kind)
        title = f"💬 {self.app_name} · {label} · {agent}"
        lines: list[str] = []
        if info.get("folder"):
            lines.append(f"{'Carpeta' if es else 'Folder'}: {info['folder']}")
        text = " ".join(str(info.get("text") or "").split())
        if kind == "turn" and info.get("seconds"):
            minutes = max(1, int(float(info["seconds"]) // 60))
            lines.append(f"{minutes} min")
        if text:
            lines.append(text[:200] + ("…" if len(text) > 200 else ""))
        lines.append(self.chat_link(info) or f"{self.public_url or LOCAL_URL}/chat")
        return title, "\n".join(lines)

    def _chat_label(self, kind: str) -> str:
        names = {
            "turn": ("Turno terminado", "Turn finished"),
            "goal_done": ("Objetivo cumplido", "Goal met"),
            "goal_blocked": ("Objetivo detenido", "Goal stopped"),
            "goal_claimed": ("Objetivo dicho, no verificado", "Goal claimed, not verified"),
            "limit": ("Límite de uso", "Usage limit"),
            "pull": ("Pull request", "Pull request"),       # HX-67: the one it follows
            "cut": ("Cortado por un reinicio, te espera", "Cut by a restart, waits for you"),
        }
        return names.get(kind, names["turn"])[0 if self.lang == "es" else 1]

    def notify_chat(self, info: dict[str, Any]) -> None:
        """Telegram line for a chat event (GN-158). Obeys the task mode, the chats switch and the mutes;
        a goal that stopped for the owner and the usage limit count as failures, the rest as news."""
        if not self.configured:
            return
        if info.get("tg") and self.tell_back(info):
            if not info.get("watched"):         # his own devices are told as of any other
                self._own_only(self._own_chat(info, self._chat_label("turn"), " ".join(plain_words(str(info.get("text") or "")).split())[:240]) | {"again": True, "short": True})
            return
        prefs = self.preferences
        kind = str(info.get("kind") or "turn")
        bad = kind in ("goal_blocked", "goal_claimed", "limit", "cut")
        if not prefs.chats or not prefs.allows_task("failed" if bad else "done", str(info.get("repo") or "")):
            return
        own = self._own_chat(info, self._chat_label(kind), " ".join(plain_words(str(info.get("text") or "")).split())[:240]) | {"again": True}
        if info.get("short"):                   # HX-59: an ordinary answer, only for his own devices
            self._own_only(own | {"short": True})
            return
        title, body = self.format_chat(info)
        open_row = self.open_chat_row(info)
        self.send_async(title, body, severity="bad" if bad else "info", own=own,
                        reply_markup={"inline_keyboard": [open_row]} if open_row else None,
                        on_telegram_message=self._about(str(info.get("thread_id") or "")))

    def tell_back(self, info: dict[str, Any]) -> bool:
        """HX-128: the answer to what he wrote from Telegram goes there whole. False when nothing there can take it."""
        writer, thread = getattr(self.approvals, "writer", None), str(info.get("thread_id") or "")
        if writer is None or not writer.on or not thread:
            return False
        writer.answered(int(info["tg"]), thread, self.chat_title(thread), str(info.get("text") or ""), failed=bool(info.get("failed")), row=self.open_chat_row(info))
        return True

    def _about(self, thread_id: str) -> Callable[[int, str], None] | None:
        """HX-128: a notice remembers its conversation, so that an answer to it goes there."""
        writer = getattr(self.approvals, "writer", None)
        if writer is None or not thread_id:
            return None
        return lambda message_id, _text: writer.remember(message_id, thread_id)

    def send_test(self) -> tuple[bool, str]:
        es = self.lang == "es"
        title = f"🔔 {self.app_name} · Aviso de prueba" if es else f"🔔 {self.app_name} · Test notification"
        body = (
            "Las notificaciones de alertas de máquinas y tareas terminadas funcionan correctamente."
            if es else
            "Machine alerts and finished-task notifications are working properly."
        )
        report = None
        if self.telegram_ready and self.style == "detailed":
            # Show what a detailed task report looks like, with a made-up task.
            task = sample_task(es)
            sample = self.format_task_html(task)
            if self.plain_on:
                # Rewritten by the queue, as a real report would be (GN-99).
                sample = self.plain_task_html(task, sample) or sample
            report = f"<i>{html.escape(title, quote=False)}</i>\n{html.escape(body, quote=False)}\n\n{sample}"
        ok, msgs = self.send_sync(title, body, severity="info", telegram_html=report)
        return ok, " · ".join(msgs)

    def format_townhall(self, record: Any, *, schedule_name: str = "") -> tuple[str, str]:
        es = self.lang == "es"
        status = str(getattr(record, "status", "") or "")
        topic = str(getattr(record, "topic", "") or "")[:120]
        if status == "completed":
            icon = "🏛️"
            state = "Town Hall listo" if es else "Town Hall finished"
        else:
            icon = "❌"
            state = "Town Hall fallido" if es else "Town Hall failed"
        label = f"{state} ({schedule_name})" if schedule_name else state
        title = f"{icon} {self.app_name} · {label}"
        lines = [topic] if topic else []
        guest = getattr(record, "guest_selection", None)
        if guest and getattr(guest, "chosen_model", ""):
            lines.append(
                f"4º modelo ({guest.method}): {guest.chosen_model}"
                if es else
                f"4th guest ({guest.method}): {guest.chosen_model}"
            )
        concl = getattr(record, "conclusion", None)
        if concl and getattr(concl, "conclusion", ""):
            snippet = " ".join(str(concl.conclusion).split())[:300]
            lines.append(snippet)
        elif getattr(record, "error", ""):
            lines.append(str(record.error)[:240])
        sid = str(getattr(record, "id", "") or "")
        if sid:
            lines.append(f"/townhall/{sid}")
        return title, "\n".join(lines)

    def notify_townhall(self, record: Any, schedule_name: str = "") -> None:
        """Notify asynchronously when a Town Hall deliberation finishes or fails."""
        if not self.configured:
            return
        status = str(getattr(record, "status", "") or "")
        if status not in ("completed", "failed"):
            return
        title, body = self.format_townhall(record, schedule_name=schedule_name)
        self.send_async(title, body, severity="bad" if status == "failed" else "info")


def sample_task(es: bool) -> Any:
    """A made-up finished task, so the test message shows a detailed report."""
    now = time.time()
    if es:
        report = (
            "Resumen: los avisos de Telegram llevan ahora el informe entero, con <, > y & escapados.\n"
            "Cambios:\n- Mensaje construido con las secciones del informe\n- Opción Corto / Detallado\n"
            "- Map: GN-00 marcada\nComprobaciones:\n- pytest -q: 120 passed, 0 failed\n"
            "- Mensaje real: llega ✅\nSiguiente:\n- Elige Corto o Detallado en /settings"
        )
    else:
        report = (
            "Summary: Telegram notices now carry the whole report, with <, > and & escaped.\n"
            "Changes:\n- Built the message from the report sections\n- Added Short / Detailed\n"
            "- Map: ticked GN-00\nChecks:\n- pytest -q: 120 passed, 0 failed\n- Real message: arrives ✅\n"
            "Next:\n- Pick Short or Detailed on /settings"
        )
    return SimpleNamespace(
        id="", repo="owner/repo", status="done", merged=True,
        title="[GN-00] Tarea de ejemplo" if es else "[GN-00] Sample task",
        agent="claude-code", model="opus", effort="medium",
        started_at=now - 754, created_at=now - 800, finished_at=now,
        summary=report, details="Verify: the message arrives in Telegram.",
        message="", steps=[], pr_url="https://github.com/owner/repo/pull/1",
    )
