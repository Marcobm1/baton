"""Alert engine for local and remote machines (Phase M2).

Evaluates machine snapshots against thresholds and rolling baselines with:
  - Strike confirmation (`confirm_strikes = 2`) for metric rules so brief
    1-sample spikes never trigger noise;
  - Hysteresis (separate open vs clear thresholds) so oscillating readings
    near a boundary never flap;
  - Cooldown after resolution so repeated transitions do not spam;
  - Silent initial login seeding (`known_logins`) so your normal account
    never false-alarms on first run, while any new `user@host` alerts
    immediately and stays open until acknowledged;
  - An `on_opened(alert)` callback hook ready for Phase M3 Telegram/Webhook
    notifications (plus `notified_at` column already present in SQLite).
"""

from __future__ import annotations

import logging
import statistics
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import db
from .config import DEFAULT_TITLE

_log = logging.getLogger(__name__)

MIB = 1024.0 * 1024.0


def local_gpu_busy(models, lang: str) -> bool | None:
    """Whether a local model of this app is using the GPU; None when that cannot be read.

    Unknown must not count as idle: "idle" is what lets the unusual-GPU alert fire.
    """
    try:
        return bool(models.uses_gpu())
    except Exception as exc:
        _log.warning("Could not read the local models' GPU use (%s)", type(exc).__name__)
        return None


def _gpu_apps_text(apps: Any) -> str:
    """' (using the GPU: name (PID 123), ...)' so a truly unknown process stands out."""
    shown = [f"{a['name']} (PID {a['pid']})" for a in (apps if isinstance(apps, list) else [])[:3]
             if isinstance(a, dict) and a.get("name") and a.get("pid") is not None]
    return f" (using the GPU: {', '.join(shown)})" if shown else ""


SEVERITY_RANK = {"warn": 1, "bad": 2}
# GN-194: what agent-guard refused (see guard_watch.py); each is an event, not a condition.
GUARD_KINDS = frozenset({"guard_push_blocked", "guard_command_blocked", "guard_remote_added", "guard_config_added"})
ONE_SHOT_KINDS = frozenset({"login_unusual"}) | GUARD_KINDS
# GN-189: a new login must always reach the owner, so it can never be snoozed.
# The same goes for what agent-guard blocked (GN-194).
UNSNOOZABLE_KINDS = frozenset({"login_unusual"}) | GUARD_KINDS


def snoozable(kind: str) -> bool:
    """Whether the owner may hold back this alert kind's messages for a while."""
    return bool(kind) and kind not in UNSNOOZABLE_KINDS


@dataclass(frozen=True)
class AlertThresholds:
    gpu_temp_warn: float = 80.0
    gpu_temp_bad: float = 85.0
    gpu_temp_clear: float = 75.0
    cpu_temp_warn: float = 85.0
    cpu_temp_bad: float = 95.0
    cpu_temp_clear: float = 80.0
    ram_warn: float = 90.0
    ram_bad: float = 96.0
    ram_clear: float = 85.0
    disk_warn: float = 92.0
    disk_bad: float = 97.0
    disk_clear: float = 88.0
    gpu_unusual_pct: float = 70.0
    gpu_unusual_clear: float = 40.0
    net_spike_mbps: float = 25.0       # MiB/s floor for sustained network spike
    net_baseline_mult: float = 5.0     # multiple over median when >= 10 samples exist
    net_clear_ratio: float = 0.6
    confirm_strikes: int = 2
    cooldown_seconds: float = 300.0


class AlertEngine:
    """Evaluates machine telemetry and persists alert lifecycle in `baton.sqlite3`."""

    def __init__(
        self,
        data_dir: Path,
        *,
        thresholds: AlertThresholds | None = None,
        on_opened: Callable[[dict[str, Any]], None] | None = None,
        on_resolved: Callable[[dict[str, Any]], None] | None = None,
        app_name: str = DEFAULT_TITLE,
    ):
        self.data_dir = Path(data_dir)
        self.thresholds = thresholds or AlertThresholds()
        self.on_opened = on_opened
        # Only for conditions reported with `set_condition`: Telegram says they recovered.
        self.on_resolved = on_resolved
        self.app_name = (app_name or DEFAULT_TITLE).strip() or DEFAULT_TITLE
        self._lock = threading.Lock()
        self._strikes: dict[tuple[str, str], int] = {}
        self._last_resolved: dict[tuple[str, str], float] = {}

    def _gpu_unusual_message(self, apps: Any) -> Callable[[float, str], str]:
        who = _gpu_apps_text(apps)
        return lambda v, _s: f"Sustained GPU activity ({v:.0f}%) with no {self.app_name} model active{who}."

    def _emit_opened(self, alert: dict[str, Any], now: float | None = None) -> None:
        if self._held_back(alert, now):
            return
        if self.on_opened is not None:
            try:
                self.on_opened(alert)
            except Exception as exc:
                _log.warning("Alert notification hook failed (%s)", type(exc).__name__)

    def _emit_resolved(self, alert: dict[str, Any], now: float | None = None) -> None:
        if self._held_back(alert, now):
            return              # its opening was held back too: no "recovered" out of nowhere
        if self.on_resolved is not None:
            try:
                self.on_resolved(alert)
            except Exception as exc:
                _log.warning("Alert recovery hook failed (%s)", type(exc).__name__)

    def _open_or_update(
        self,
        conn,
        *,
        machine_id: str,
        machine_name: str,
        kind: str,
        severity: str,
        message: str,
        now: float,
        immediate: bool = False,
    ) -> dict[str, Any] | None:
        key = (machine_id, kind)
        active = conn.execute(
            "SELECT * FROM alerts WHERE machine_id = ? AND kind = ? AND resolved_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (machine_id, kind),
        ).fetchone()

        if active is not None:
            old_rank = SEVERITY_RANK.get(active["severity"], 0)
            new_rank = SEVERITY_RANK.get(severity, 0)
            final_sev = severity if new_rank > old_rank else active["severity"]
            conn.execute(
                "UPDATE alerts SET machine_name = ?, severity = ?, message = ?, updated_at = ? WHERE id = ?",
                (machine_name, final_sev, message, now, active["id"]),
            )
            if new_rank > old_rank:
                return {
                    "id": active["id"], "machine_id": machine_id, "machine_name": machine_name,
                    "kind": kind, "severity": final_sev, "message": message,
                    "opened_at": active["opened_at"], "escalated": True,
                }
            return None

        # Require confirm_strikes consecutive hits unless immediate (offline / unusual login).
        if not immediate:
            strikes = self._strikes.get(key, 0) + 1
            self._strikes[key] = strikes
            if strikes < self.thresholds.confirm_strikes:
                return None

        # Cooldown after a recent resolution prevents flapping spam.
        last_res = self._last_resolved.get(key, 0.0)
        if not immediate and last_res and (now - last_res) < self.thresholds.cooldown_seconds:
            return None

        cur = conn.execute(
            "INSERT INTO alerts (machine_id, machine_name, kind, severity, message, opened_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (machine_id, machine_name, kind, severity, message, now, now),
        )
        self._strikes.pop(key, None)
        return {
            "id": cur.lastrowid, "machine_id": machine_id, "machine_name": machine_name,
            "kind": kind, "severity": severity, "message": message,
            "opened_at": now, "escalated": False,
        }

    def _resolve_if_clear(self, conn, machine_id: str, kind: str, now: float) -> bool:
        key = (machine_id, kind)
        self._strikes.pop(key, None)
        cur = conn.execute(
            "UPDATE alerts SET resolved_at = ?, updated_at = ? "
            "WHERE machine_id = ? AND kind = ? AND resolved_at IS NULL",
            (now, now, machine_id, kind),
        )
        if cur.rowcount > 0:
            self._last_resolved[key] = now
            return True
        return False

    def _eval_hysteresis(
        self,
        conn,
        *,
        machine_id: str,
        machine_name: str,
        kind: str,
        value: float | None,
        warn_at: float,
        bad_at: float | None,
        clear_below: float,
        message_fn: Callable[[float, str], str],
        now: float,
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        if bad_at is not None and value >= bad_at:
            sev = "bad"
        elif value >= warn_at:
            sev = "warn"
        else:
            if value < clear_below:
                self._resolve_if_clear(conn, machine_id, kind, now)
            else:
                # Inside the hysteresis band: reset pending strikes, keep open alert open.
                self._strikes.pop((machine_id, kind), None)
            return None
        return self._open_or_update(
            conn,
            machine_id=machine_id,
            machine_name=machine_name,
            kind=kind,
            severity=sev,
            message=message_fn(value, sev),
            now=now,
        )

    def _eval_logins(
        self,
        conn,
        *,
        machine_id: str,
        machine_name: str,
        logins: list[dict[str, Any]],
        now: float,
    ) -> dict[str, Any] | None:
        keys = sorted({
            f"{str(item.get('user') or '?')}@{str(item.get('host') or 'local')}"
            for item in logins
            if isinstance(item, dict) and item.get("user")
        })
        if not keys:
            return None
        existing = {
            row["login_key"]
            for row in conn.execute(
                "SELECT login_key FROM known_logins WHERE machine_id = ?", (machine_id,)
            ).fetchall()
        }
        if not existing:
            # First sighting: seed baseline silently so normal logins do not false-alarm.
            for lk in keys:
                conn.execute(
                    "INSERT OR IGNORE INTO known_logins (machine_id, login_key, first_seen) VALUES (?, ?, ?)",
                    (machine_id, lk, now),
                )
            return None

        unseen = [lk for lk in keys if lk not in existing]
        if not unseen:
            return None
        for lk in unseen:
            conn.execute(
                "INSERT OR IGNORE INTO known_logins (machine_id, login_key, first_seen) VALUES (?, ?, ?)",
                (machine_id, lk, now),
            )
        return self._open_or_update(
            conn,
            machine_id=machine_id,
            machine_name=machine_name,
            kind="login_unusual",
            severity="warn",
            message=f"New login session detected: {', '.join(unseen[:5])}",
            now=now,
            immediate=True,
        )

    def evaluate(
        self,
        machines: list[dict[str, Any]],
        *,
        local_gpu_busy: bool | None = False,
        now: float | None = None,
        recent_samples_fn: Callable[[str], list[dict[str, Any]]] | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate all machines and return any newly opened or escalated alerts."""
        ts = time.time() if now is None else float(now)
        th = self.thresholds
        opened: list[dict[str, Any]] = []

        with self._lock, db.connect(self.data_dir) as conn:
            for m in machines:
                mid = str(m.get("id") or "")
                mname = str(m.get("name") or mid)
                status = str(m.get("status") or "")
                if not mid:
                    continue

                if status == "offline":
                    age_m = int(round((m.get("age_s") or 0) / 60.0))
                    ev = self._open_or_update(
                        conn,
                        machine_id=mid,
                        machine_name=mname,
                        kind="offline",
                        severity="bad",
                        message=f"Machine offline (no heartbeat for {max(age_m, 1)} min).",
                        now=ts,
                        immediate=True,
                    )
                    if ev:
                        opened.append(ev)
                    continue

                if status != "online":
                    continue

                self._resolve_if_clear(conn, mid, "offline", ts)
                metrics = m.get("metrics") if isinstance(m.get("metrics"), dict) else {}
                gpu = metrics.get("gpu") if isinstance(metrics.get("gpu"), dict) else {}
                net = metrics.get("net") if isinstance(metrics.get("net"), dict) else {}

                # 1. GPU temperature
                ev = self._eval_hysteresis(
                    conn, machine_id=mid, machine_name=mname, kind="gpu_temp",
                    value=gpu.get("temp_c"),
                    warn_at=th.gpu_temp_warn, bad_at=th.gpu_temp_bad, clear_below=th.gpu_temp_clear,
                    message_fn=lambda v, _s: f"High GPU temperature: {v:.0f} °C.",
                    now=ts,
                )
                if ev:
                    opened.append(ev)

                # 2. CPU temperature (Linux / sensors when available)
                ev = self._eval_hysteresis(
                    conn, machine_id=mid, machine_name=mname, kind="cpu_temp",
                    value=metrics.get("cpu_temp_c"),
                    warn_at=th.cpu_temp_warn, bad_at=th.cpu_temp_bad, clear_below=th.cpu_temp_clear,
                    message_fn=lambda v, _s: f"High CPU temperature: {v:.0f} °C.",
                    now=ts,
                )
                if ev:
                    opened.append(ev)

                # 3. Low RAM
                ev = self._eval_hysteresis(
                    conn, machine_id=mid, machine_name=mname, kind="ram_high",
                    value=metrics.get("ram_pct"),
                    warn_at=th.ram_warn, bad_at=th.ram_bad, clear_below=th.ram_clear,
                    message_fn=lambda v, _s: f"High RAM usage: {v:.0f}%.",
                    now=ts,
                )
                if ev:
                    opened.append(ev)

                # 4. Low disk
                ev = self._eval_hysteresis(
                    conn, machine_id=mid, machine_name=mname, kind="disk_high",
                    value=metrics.get("disk_pct"),
                    warn_at=th.disk_warn, bad_at=th.disk_bad, clear_below=th.disk_clear,
                    message_fn=lambda v, _s: f"Low free disk space ({v:.0f}% used).",
                    now=ts,
                )
                if ev:
                    opened.append(ev)

                # 5. Unusual GPU load when local app has no active model loaded
                if m.get("local") and local_gpu_busy is None:
                    pass  # could not tell whether a model is loaded: neither open nor close the alert
                elif m.get("local") and local_gpu_busy:
                    self._resolve_if_clear(conn, mid, "gpu_unusual", ts)
                else:
                    ev = self._eval_hysteresis(
                        conn, machine_id=mid, machine_name=mname, kind="gpu_unusual",
                        value=gpu.get("util_pct"),
                        warn_at=th.gpu_unusual_pct, bad_at=None, clear_below=th.gpu_unusual_clear,
                        message_fn=self._gpu_unusual_message(gpu.get("apps")),
                        now=ts,
                    )
                    if ev:
                        opened.append(ev)

                # 6. Unusual sustained network traffic
                rx = float(net.get("rx_bps") or 0.0)
                tx = float(net.get("tx_bps") or 0.0)
                total_mbps = (rx + tx) / MIB
                threshold_mbps = th.net_spike_mbps
                if recent_samples_fn is not None:
                    samples = recent_samples_fn(mid)
                else:
                    cutoff = ts - 24.0 * 3600.0
                    samples = [
                        {"net_rx_bps": r[0], "net_tx_bps": r[1]}
                        for r in conn.execute(
                            "SELECT net_rx_bps, net_tx_bps FROM machine_samples "
                            "WHERE machine_id = ? AND ts >= ? ORDER BY ts DESC LIMIT 120",
                            (mid, cutoff),
                        )
                    ]
                rates = [
                    ((s.get("net_rx_bps") or 0.0) + (s.get("net_tx_bps") or 0.0)) / MIB
                    for s in samples
                    if s.get("net_rx_bps") is not None or s.get("net_tx_bps") is not None
                ]
                if len(rates) >= 10:
                    med = statistics.median(rates)
                    threshold_mbps = max(th.net_spike_mbps, med * th.net_baseline_mult)
                ev = self._eval_hysteresis(
                    conn, machine_id=mid, machine_name=mname, kind="net_unusual",
                    value=total_mbps,
                    warn_at=threshold_mbps, bad_at=None,
                    clear_below=threshold_mbps * th.net_clear_ratio,
                    message_fn=lambda v, _s: f"Unusual network throughput: {v:.1f} MiB/s.",
                    now=ts,
                )
                if ev:
                    opened.append(ev)

                # 7. Unusual login sessions (new user@host)
                logins = metrics.get("logins") if isinstance(metrics.get("logins"), list) else []
                ev = self._eval_logins(conn, machine_id=mid, machine_name=mname, logins=logins, now=ts)
                if ev:
                    opened.append(ev)

        for ev in opened:
            self._emit_opened(ev, ts)
        return opened

    def set_condition(
        self,
        *,
        machine_id: str,
        machine_name: str,
        kind: str,
        down_message: str | None,
        ok_message: str = "",
        severity: str = "bad",
        now: float | None = None,
    ) -> str | None:
        """Open, refresh or close one alert for a condition a watcher checks itself
        (e.g. the Docker engine, GN-103). `down_message` set: the condition holds;
        None: it is gone.

        One outage is one alert: while it is open, later calls only refresh its text,
        so `on_opened` (Telegram) fires once. Closing it fires `on_resolved` with
        `ok_message`. Returns "opened", "resolved" or None (nothing changed).
        """
        ts = time.time() if now is None else float(now)
        opened = resolved = None
        with self._lock, db.connect(self.data_dir) as conn:
            if down_message is not None:
                opened = self._open_or_update(
                    conn, machine_id=machine_id, machine_name=machine_name, kind=kind,
                    severity=severity, message=down_message, now=ts, immediate=True,
                )
            else:
                row = conn.execute(
                    "SELECT id, opened_at, severity FROM alerts WHERE machine_id = ? AND kind = ? "
                    "AND resolved_at IS NULL ORDER BY id DESC LIMIT 1", (machine_id, kind),
                ).fetchone()
                if row is not None and self._resolve_if_clear(conn, machine_id, kind, ts):
                    resolved = {
                        "id": row["id"], "machine_id": machine_id, "machine_name": machine_name,
                        "kind": kind, "severity": row["severity"], "message": ok_message,
                        "opened_at": row["opened_at"], "resolved_at": ts,
                    }
        if opened:
            self._emit_opened(opened, ts)
            return "opened"
        if resolved:
            self._emit_resolved(resolved, ts)
            return "resolved"
        return None

    def open_event(
        self,
        *,
        machine_id: str,
        machine_name: str,
        kind: str,
        message: str,
        severity: str = "bad",
        now: float | None = None,
    ) -> dict[str, Any] | None:
        """Open an alert for something that just happened (GN-194), and notify.

        Unlike `set_condition`, a new event always notifies: an alert of this
        kind that is still open is closed first, so a second refusal an hour
        later is not swallowed by the first one's open alert.
        """
        ts = time.time() if now is None else float(now)
        with self._lock, db.connect(self.data_dir) as conn:
            self._resolve_if_clear(conn, machine_id, kind, ts)
            opened = self._open_or_update(
                conn, machine_id=machine_id, machine_name=machine_name, kind=kind,
                severity=severity, message=message, now=ts, immediate=True,
            )
        if opened:
            self._emit_opened(opened, ts)
        return opened

    def active_alerts(self, *, now: float | None = None) -> list[dict[str, Any]]:
        """Open alerts, newest first; `snoozed_until` is set while their messages are held back."""
        ts = time.time() if now is None else float(now)
        with db.connect(self.data_dir) as conn:
            rows = conn.execute(
                "SELECT a.*, s.until AS snoozed_until FROM alerts a "
                "LEFT JOIN alert_snoozes s ON s.machine_id = a.machine_id AND s.kind = a.kind AND s.until > ? "
                "WHERE a.resolved_at IS NULL ORDER BY a.opened_at DESC, a.id DESC",
                (ts,),
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_alerts(self, *, limit: int = 30) -> list[dict[str, Any]]:
        with db.connect(self.data_dir) as conn:
            rows = conn.execute(
                "SELECT * FROM alerts WHERE resolved_at IS NOT NULL ORDER BY resolved_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def active_count(self) -> int:
        """Number of active (unresolved, unacknowledged) alerts for the sidebar badge."""
        with db.connect(self.data_dir) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM alerts WHERE resolved_at IS NULL AND acked_at IS NULL"
            ).fetchone()
        return int(row["n"] if row else 0)

    def acknowledge(self, alert_id: int, *, now: float | None = None) -> bool:
        ts = time.time() if now is None else float(now)
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT kind FROM alerts WHERE id = ?", (alert_id,)).fetchone()
            if row is None:
                return False
            if row["kind"] in ONE_SHOT_KINDS:
                cur = conn.execute(
                    "UPDATE alerts SET acked_at = ?, resolved_at = COALESCE(resolved_at, ?), updated_at = ? "
                    "WHERE id = ?",
                    (ts, ts, ts, alert_id),
                )
            else:
                cur = conn.execute(
                    "UPDATE alerts SET acked_at = ?, updated_at = ? WHERE id = ?",
                    (ts, ts, alert_id),
                )
        return cur.rowcount > 0

    def acknowledge_all(self, *, now: float | None = None) -> int:
        ts = time.time() if now is None else float(now)
        with db.connect(self.data_dir) as conn:
            cur1 = conn.execute(
                "UPDATE alerts SET acked_at = ?, resolved_at = ?, updated_at = ? "
                "WHERE resolved_at IS NULL AND kind = 'login_unusual'",
                (ts, ts, ts),
            )
            cur2 = conn.execute(
                "UPDATE alerts SET acked_at = ?, updated_at = ? "
                "WHERE resolved_at IS NULL AND acked_at IS NULL",
                (ts, ts),
            )
        return int(cur1.rowcount + cur2.rowcount)

    # ------------------------------------------------------------ snoozes (GN-189)
    def _held_back(self, alert: dict[str, Any], now: float | None = None) -> bool:
        """True (and marks the alert) when its machine and kind are snoozed right now."""
        kind = str(alert.get("kind") or "")
        if not snoozable(kind):
            return False
        try:
            until = self.snoozed_until(str(alert.get("machine_id") or ""), kind, now=now)
        except Exception as exc:
            # Unknown snooze state: send the alert rather than lose it.
            _log.warning("Could not read alert snoozes (%s)", type(exc).__name__)
            return False
        if until is None:
            return False
        alert["snoozed_until"] = until
        return True

    def snooze(self, machine_id: str, kind: str, until: float, *, machine_name: str = "",
               now: float | None = None) -> None:
        """Hold back Telegram and webhook messages for this machine's `kind` until `until`."""
        if not machine_id or not snoozable(kind):
            raise ValueError(f"This alert cannot be snoozed: {kind!r}")
        ts = time.time() if now is None else float(now)
        if until <= ts:
            raise ValueError("A snooze must end in the future.")
        with db.connect(self.data_dir) as conn:
            if not machine_name:
                row = conn.execute(
                    "SELECT machine_name FROM alerts WHERE machine_id = ? ORDER BY id DESC LIMIT 1",
                    (machine_id,),
                ).fetchone()
                machine_name = row["machine_name"] if row else machine_id
            conn.execute(
                "INSERT INTO alert_snoozes (machine_id, kind, machine_name, until, created_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(machine_id, kind) DO UPDATE SET "
                "machine_name = excluded.machine_name, until = excluded.until, created_at = excluded.created_at",
                (machine_id, kind, machine_name, float(until), ts),
            )

    def unsnooze(self, machine_id: str, kind: str) -> bool:
        """End a snooze now; False when there was none."""
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("DELETE FROM alert_snoozes WHERE machine_id = ? AND kind = ?",
                               (machine_id, kind))
        return cur.rowcount > 0

    def snoozed_until(self, machine_id: str, kind: str, *, now: float | None = None) -> float | None:
        """When the running snooze of this machine's `kind` ends; None when it is not snoozed."""
        ts = time.time() if now is None else float(now)
        with db.connect(self.data_dir) as conn:
            row = conn.execute(
                "SELECT until FROM alert_snoozes WHERE machine_id = ? AND kind = ? AND until > ?",
                (machine_id, kind, ts),
            ).fetchone()
        return float(row["until"]) if row else None

    def active_snoozes(self, *, now: float | None = None) -> list[dict[str, Any]]:
        """Running snoozes, soonest end first; lapsed ones are deleted on the way."""
        ts = time.time() if now is None else float(now)
        with db.connect(self.data_dir) as conn:
            conn.execute("DELETE FROM alert_snoozes WHERE until <= ?", (ts,))
            rows = conn.execute(
                "SELECT machine_id, kind, machine_name, until, created_at FROM alert_snoozes "
                "ORDER BY until, machine_id, kind"
            ).fetchall()
        return [dict(r) for r in rows]
