"""Unified SQLite WAL storage for Baton tasks and model ranking.

Consolidates legacy `tasks.json` and `ranking.sqlite3` into a single
`<data_dir>/baton.sqlite3` database opened in Write-Ahead Logging (WAL) mode
with `PRAGMA busy_timeout = 30000`.

Schema initialization runs once per database file (tracked by resolved path
plus file identity), and legacy files are migrated automatically on first
sight without deleting or modifying the originals.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import weakref
from collections.abc import Iterable
from contextlib import closing, contextmanager
from pathlib import Path

DB_NAME = "baton.sqlite3"
BUSY_TIMEOUT_MS = 30_000

_SCHEMA_SQL = (
    """CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        repo TEXT NOT NULL,
        title TEXT NOT NULL,
        details TEXT NOT NULL,
        agent TEXT NOT NULL,
        where_kind TEXT NOT NULL,
        created_at REAL NOT NULL,
        status TEXT NOT NULL,
        branch TEXT NOT NULL,
        base TEXT NOT NULL,
        worktree TEXT NOT NULL,
        pr_url TEXT NOT NULL,
        issue_url TEXT NOT NULL,
        message TEXT NOT NULL,
        finished_at REAL,
        open_pr INTEGER NOT NULL,
        model TEXT NOT NULL,
        steps TEXT NOT NULL,
        effort TEXT NOT NULL,
        summary TEXT NOT NULL,
        issue_number INTEGER,
        reviewer TEXT NOT NULL,
        review TEXT NOT NULL,
        reviewer_model TEXT NOT NULL,
        reviewer_effort TEXT NOT NULL,
        merged INTEGER NOT NULL,
        priority TEXT NOT NULL,
        started_at REAL,
        review_rating TEXT,
        diff_stat TEXT,
        artifacts TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status)",
    """CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY,
        model TEXT NOT NULL,
        started REAL NOT NULL,
        kind TEXT NOT NULL,
        prompt TEXT NOT NULL,
        outcome TEXT,
        result TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS reviews (
        job INTEGER NOT NULL REFERENCES jobs(id),
        role TEXT NOT NULL,
        reviewer TEXT NOT NULL,
        fulfillment INTEGER NOT NULL CHECK(fulfillment BETWEEN 1 AND 10),
        correctness INTEGER NOT NULL CHECK(correctness BETWEEN 1 AND 10),
        rework INTEGER NOT NULL CHECK(rework BETWEEN 1 AND 10),
        comment TEXT NOT NULL CHECK(length(comment) <= 500),
        PRIMARY KEY(job, role)
    )""",
    """CREATE TABLE IF NOT EXISTS task_jobs (
        task_id TEXT PRIMARY KEY,
        job INTEGER UNIQUE NOT NULL REFERENCES jobs(id),
        title TEXT NOT NULL,
        merged INTEGER NOT NULL,
        report TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS chat_sessions (
        session_id TEXT NOT NULL,
        agent TEXT NOT NULL,
        folder_key TEXT NOT NULL,
        folder_label TEXT NOT NULL,
        model TEXT NOT NULL,
        effort TEXT NOT NULL,
        title TEXT NOT NULL,
        updated_at REAL NOT NULL,
        place TEXT NOT NULL DEFAULT 'host',
        PRIMARY KEY(agent, session_id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_chat_sessions_agent_updated ON chat_sessions(agent, updated_at DESC)",
    """CREATE TABLE IF NOT EXISTS machines (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        token_hash TEXT NOT NULL,
        os_info TEXT NOT NULL,
        last_seen REAL NOT NULL,
        metrics_json TEXT NOT NULL,
        thresholds_json TEXT NOT NULL,
        created_at REAL NOT NULL
    )""",
    # GN-205: read-only API tokens (hash only; see api_tokens.py).
    """CREATE TABLE IF NOT EXISTS api_tokens (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        token_hash TEXT NOT NULL UNIQUE,
        scope TEXT NOT NULL,
        created_at REAL NOT NULL,
        last_used REAL NOT NULL
    )""",
    # LE-04: study progress (learn_progress.py). Keyed by the content's own ids
    # (subject, topic, part/exercise/question folders and ids), never by file paths.
    """CREATE TABLE IF NOT EXISTS learn_marks (
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        kind TEXT NOT NULL,
        item TEXT NOT NULL,
        done_at REAL NOT NULL,
        PRIMARY KEY(subject, topic, kind, item)
    )""",
    """CREATE TABLE IF NOT EXISTS learn_quiz_attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        questions TEXT NOT NULL,
        started_at REAL NOT NULL,
        finished_at REAL,
        score INTEGER,
        total INTEGER
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_attempts_topic ON learn_quiz_attempts(subject, topic, started_at)",
    """CREATE TABLE IF NOT EXISTS learn_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        question TEXT NOT NULL,
        chosen TEXT NOT NULL,
        correct INTEGER NOT NULL,
        answered_at REAL NOT NULL,
        attempt INTEGER REFERENCES learn_quiz_attempts(id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_answers_question ON learn_answers(subject, topic, question, answered_at)",
    # LE-08: answers to the reading check and the exercises, and their corrections
    # (learn_correct.py). status: waiting | correcting | corrected; reason says why one waits.
    """CREATE TABLE IF NOT EXISTS learn_submissions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        kind TEXT NOT NULL,
        item TEXT NOT NULL,
        attempt INTEGER NOT NULL,
        answer TEXT NOT NULL,
        code TEXT NOT NULL,
        output TEXT NOT NULL,
        submitted_at REAL NOT NULL,
        status TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        started_at REAL,
        correction TEXT,
        corrected_at REAL,
        corrector TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_submissions_item ON learn_submissions(subject, topic, kind, item, attempt)",
    # LE-09: the review queue (learn_review.py), Leitner boxes. kind: question | term
    # (a term has subject = topic = ''). box 0..6 waits 1, 3, 7, 16, 35, 90, 180 days; 7 = learned.
    # due is a day in his time zone ('' when learned); seen fingerprints the version he saw.
    """CREATE TABLE IF NOT EXISTS learn_reviews (
        kind TEXT NOT NULL,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        item TEXT NOT NULL,
        box INTEGER NOT NULL,
        due TEXT NOT NULL,
        seen TEXT NOT NULL,
        missed_at REAL NOT NULL,
        reviewed_at REAL,
        PRIMARY KEY(kind, subject, topic, item)
    )""",
    """CREATE TABLE IF NOT EXISTS learn_review_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        item TEXT NOT NULL,
        box INTEGER NOT NULL,
        chosen TEXT NOT NULL,
        correct INTEGER NOT NULL,
        reviewed_at REAL NOT NULL
    )""",
    # LE-12: study time (learn_time.py). One row per page view of a part, a phase or the
    # review: its active seconds (capped) and the day it began in his time zone.
    """CREATE TABLE IF NOT EXISTS learn_study_time (
        view TEXT PRIMARY KEY,
        day TEXT NOT NULL,
        seconds INTEGER NOT NULL,
        started_at REAL NOT NULL,
        updated_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_study_time_day ON learn_study_time(day)",
    # LE-14: reading (learn_reading.py). His notes on a part, and where he was inside it:
    # the id of the section at the top of the screen ('' before the first) and how far into it.
    """CREATE TABLE IF NOT EXISTS learn_notes (
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        part TEXT NOT NULL,
        text TEXT NOT NULL,
        updated_at REAL NOT NULL,
        PRIMARY KEY(subject, topic, part)
    )""",
    """CREATE TABLE IF NOT EXISTS learn_positions (
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        part TEXT NOT NULL,
        section TEXT NOT NULL,
        ratio REAL NOT NULL,
        updated_at REAL NOT NULL,
        PRIMARY KEY(subject, topic, part)
    )""",
    # LE-21: the sections of a part whose end he reached reading: where he goes on, never progress.
    """CREATE TABLE IF NOT EXISTS learn_sections (
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        part TEXT NOT NULL,
        section TEXT NOT NULL,
        at REAL NOT NULL,
        PRIMARY KEY(subject, topic, part, section)
    )""",
    # LE-22: the code he writes in a ``python check`` block (learn_code.py): as he left it, how many times he
    # tried it, how many hints he has asked for and when it passed for the first time.
    """CREATE TABLE IF NOT EXISTS learn_code (
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        part TEXT NOT NULL,
        item TEXT NOT NULL,
        code TEXT NOT NULL DEFAULT '',
        tries INTEGER NOT NULL DEFAULT 0,
        hints INTEGER NOT NULL DEFAULT 0,
        passed_at REAL,
        updated_at REAL NOT NULL,
        PRIMARY KEY(subject, topic, part, item)
    )""",
    # HX-140: the keys of a project (project_secrets.py), sealed by Windows for his user: `sealed` opens nowhere else.
    """CREATE TABLE IF NOT EXISTS project_secrets (
        repo TEXT NOT NULL,
        name TEXT NOT NULL,
        sealed BLOB NOT NULL,
        changed_at REAL NOT NULL,
        PRIMARY KEY(repo, name)
    )""",
    # LE-20: today's session (learn_session.py). items: a JSON list fixed when it starts, each
    # with its answer once given. day is the day it began in his time zone.
    """CREATE TABLE IF NOT EXISTS learn_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL,
        items TEXT NOT NULL,
        started_at REAL NOT NULL,
        finished_at REAL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_sessions_day ON learn_sessions(day)",
    # LE-24: the helper on a part's page (learn_help.py): what he asked, from where, and the reply.
    """CREATE TABLE IF NOT EXISTS learn_help (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        topic TEXT NOT NULL,
        part TEXT NOT NULL,
        section TEXT NOT NULL,
        check_id TEXT NOT NULL,
        picked TEXT NOT NULL,
        question TEXT NOT NULL,
        kind TEXT NOT NULL,
        answer TEXT NOT NULL,
        quote TEXT NOT NULL,
        quote_at TEXT NOT NULL,
        ask TEXT NOT NULL,
        model TEXT NOT NULL,
        created_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_help_part ON learn_help(subject, topic, part)",
    # LE-26: his readings (learn_log.py). One row each; the documents as they were read, and what he asked.
    """CREATE TABLE IF NOT EXISTS learn_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        n INTEGER,
        paper TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        url_key TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL,
        read_on TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        model TEXT NOT NULL DEFAULT '',
        effort TEXT NOT NULL DEFAULT '',
        label TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT '',
        sources TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        done_at REAL
    )""",
    """CREATE TABLE IF NOT EXISTS learn_log_texts (
        reading INTEGER NOT NULL,
        place INTEGER NOT NULL,
        url TEXT NOT NULL,
        read_from TEXT NOT NULL,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        total INTEGER NOT NULL,
        links TEXT NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY(reading, place)
    )""",
    """CREATE TABLE IF NOT EXISTS learn_log_asks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        reading INTEGER NOT NULL,
        question TEXT NOT NULL,
        state TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        result TEXT NOT NULL DEFAULT '',
        label TEXT NOT NULL,
        created_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_learn_log_asks ON learn_log_asks(reading)",
    """CREATE TABLE IF NOT EXISTS machine_samples (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        machine_id TEXT NOT NULL,
        ts REAL NOT NULL,
        cpu_pct REAL,
        ram_pct REAL,
        disk_pct REAL,
        gpu_pct REAL,
        gpu_temp_c REAL,
        net_rx_bps REAL,
        net_tx_bps REAL,
        logins_count INTEGER
    )""",
    "CREATE INDEX IF NOT EXISTS idx_machine_samples_machine_ts ON machine_samples(machine_id, ts DESC)",
    """CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        machine_id TEXT NOT NULL,
        machine_name TEXT NOT NULL,
        kind TEXT NOT NULL,
        severity TEXT NOT NULL,
        message TEXT NOT NULL,
        opened_at REAL NOT NULL,
        updated_at REAL NOT NULL,
        resolved_at REAL,
        acked_at REAL,
        notified_at REAL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_alerts_active ON alerts(resolved_at, opened_at DESC)",
    # HX-73: Huo's own history of tokens, per hour, agent, model and size of the prompt (`usage_history.py`).
    # The CLIs delete their logs after some weeks; this stays as long as he chooses.
    """CREATE TABLE IF NOT EXISTS usage_hours (
        hour INTEGER NOT NULL,
        agent TEXT NOT NULL,
        model TEXT NOT NULL,
        prompt INTEGER NOT NULL DEFAULT 0,
        fresh INTEGER NOT NULL DEFAULT 0,
        read INTEGER NOT NULL DEFAULT 0,
        written INTEGER NOT NULL DEFAULT 0,
        written_long INTEGER NOT NULL DEFAULT 0,
        output INTEGER NOT NULL DEFAULT 0,
        answers INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (hour, agent, model, prompt)
    ) WITHOUT ROWID""",
    # The answers of the last weeks one by one, so that one read again is known, and grows if it was half written.
    """CREATE TABLE IF NOT EXISTS usage_answers (
        key INTEGER PRIMARY KEY,
        hour INTEGER NOT NULL,
        agent TEXT NOT NULL,
        model TEXT NOT NULL,
        prompt INTEGER NOT NULL,
        fresh INTEGER NOT NULL,
        read INTEGER NOT NULL,
        written INTEGER NOT NULL,
        written_long INTEGER NOT NULL,
        output INTEGER NOT NULL
    )""",
    # How far each log was read, and in what state its reader was.
    """CREATE TABLE IF NOT EXISTS usage_files (
        path TEXT PRIMARY KEY,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        offset INTEGER NOT NULL,
        mark TEXT NOT NULL,
        state TEXT NOT NULL
    )""",
    # What a million tokens of a model cost, where he says it himself (USD; NULL = as new input).
    """CREATE TABLE IF NOT EXISTS usage_prices (
        model TEXT PRIMARY KEY,
        input REAL NOT NULL,
        read REAL,
        written REAL,
        output REAL NOT NULL,
        changed_at REAL NOT NULL
    )""",
    # GN-189: one alert kind of one machine kept off Telegram and the webhook until `until`.
    """CREATE TABLE IF NOT EXISTS alert_snoozes (
        machine_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        machine_name TEXT NOT NULL DEFAULT '',
        until REAL NOT NULL,
        created_at REAL NOT NULL,
        PRIMARY KEY(machine_id, kind)
    )""",
    # TL-16: recurring task templates (recurring.py), written by the owner on Tasks > Recurring.
    # weekdays: digits 0 (Monday) to 6; at: HH:MM in his time zone, several with a space between.
    # Slots at or before armed_at never run (saved or switched on after them); last_* is the newest
    # slot handled. HX-79: kind says what it does (a task, or a message to a conversation), timing
    # when (days, every, once, hook); hook_hash is the SHA-256 of its secret, never the secret.
    """CREATE TABLE IF NOT EXISTS recurring_templates (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        details TEXT NOT NULL,
        repo TEXT NOT NULL,
        base TEXT NOT NULL,
        agent TEXT NOT NULL,
        model TEXT NOT NULL,
        effort TEXT NOT NULL,
        weekdays TEXT NOT NULL,
        at TEXT NOT NULL,
        enabled INTEGER NOT NULL,
        created_at REAL NOT NULL,
        armed_at REAL NOT NULL,
        last_slot REAL,
        last_task TEXT NOT NULL DEFAULT '',
        last_note TEXT NOT NULL DEFAULT '',
        only_if TEXT NOT NULL DEFAULT '',
        weekly_cap INTEGER NOT NULL DEFAULT 7,
        kind TEXT NOT NULL DEFAULT 'task',
        timing TEXT NOT NULL DEFAULT 'days',
        every INTEGER NOT NULL DEFAULT 0,
        hours TEXT NOT NULL DEFAULT '',
        once_at REAL NOT NULL DEFAULT 0,
        thread_id TEXT NOT NULL DEFAULT '',
        folder TEXT NOT NULL DEFAULT '',
        asks TEXT NOT NULL DEFAULT 'each',
        conditions TEXT NOT NULL DEFAULT '',
        fails INTEGER NOT NULL DEFAULT 0,
        hook_hash TEXT NOT NULL DEFAULT '',
        hook_at REAL NOT NULL DEFAULT 0,
        flow_id TEXT NOT NULL DEFAULT '',
        opened TEXT NOT NULL DEFAULT ''
    )""",
    # TL-17: one line per handled slot or Run now press of a recurring template: what
    # happened (queued, busy, missed, capped, skipped, refused) and why. The weekly cap
    # counts its "queued" lines; lines older than recurring.HISTORY_DAYS are dropped.
    """CREATE TABLE IF NOT EXISTS recurring_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id TEXT NOT NULL,
        at REAL NOT NULL,
        slot REAL,
        kind TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        task_id TEXT NOT NULL DEFAULT '',
        manual INTEGER NOT NULL DEFAULT 0,
        thread_id TEXT NOT NULL DEFAULT '',
        ended TEXT NOT NULL DEFAULT '',
        times INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS idx_recurring_runs ON recurring_runs(template_id, at)",
    # HX-79: the calls to a template's own address: what was done with each and why, never what came in it.
    """CREATE TABLE IF NOT EXISTS recurring_calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        template_id TEXT NOT NULL,
        at REAL NOT NULL,
        outcome TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        delivery TEXT NOT NULL DEFAULT '',
        event TEXT NOT NULL DEFAULT '',
        size INTEGER NOT NULL DEFAULT 0
    )""",
    "CREATE INDEX IF NOT EXISTS idx_recurring_calls ON recurring_calls(template_id, at)",
    # HX-80: the workflows he writes (flows.py), and their runs (flow_runs.py). A run keeps the steps it began
    # with (body) and what it was given; `at` is the step it is on. key: what began it, so that it begins once.
    """CREATE TABLE IF NOT EXISTS flows (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at REAL NOT NULL,
        saved_at REAL NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS flow_runs (
        id TEXT PRIMARY KEY,
        flow_id TEXT NOT NULL,
        key TEXT NOT NULL,
        body TEXT NOT NULL,
        given TEXT NOT NULL,
        began TEXT NOT NULL,
        about TEXT NOT NULL,
        trust TEXT NOT NULL,
        state TEXT NOT NULL,
        at INTEGER NOT NULL DEFAULT 0,
        why TEXT NOT NULL DEFAULT '',
        created_at REAL NOT NULL,
        changed_at REAL NOT NULL,
        ended_at REAL NOT NULL DEFAULT 0
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_flow_runs_key ON flow_runs(flow_id, key)",
    "CREATE INDEX IF NOT EXISTS idx_flow_runs_state ON flow_runs(state, created_at)",
    # One line for each time a step was done, or is being done (no ended_at yet).
    """CREATE TABLE IF NOT EXISTS flow_steps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        step INTEGER NOT NULL,
        state TEXT NOT NULL,
        began_at REAL NOT NULL,
        ended_at REAL NOT NULL DEFAULT 0,
        until REAL NOT NULL DEFAULT 0,
        result TEXT NOT NULL DEFAULT '',
        thread_id TEXT NOT NULL DEFAULT '',
        more TEXT NOT NULL DEFAULT '{}'
    )""",
    "CREATE INDEX IF NOT EXISTS idx_flow_steps ON flow_steps(run_id, id)",
    """CREATE TABLE IF NOT EXISTS known_logins (
        machine_id TEXT NOT NULL,
        login_key TEXT NOT NULL,
        first_seen REAL NOT NULL,
        PRIMARY KEY(machine_id, login_key)
    )""",
    """CREATE TABLE IF NOT EXISTS chat_helpers (
        thread_id TEXT NOT NULL,
        id TEXT NOT NULL,
        view TEXT NOT NULL,
        log TEXT NOT NULL,
        at REAL NOT NULL,
        PRIMARY KEY (thread_id, id)
    )""",
    """CREATE TABLE IF NOT EXISTS chat_stash (
        id TEXT PRIMARY KEY,
        text TEXT NOT NULL,
        attachments INTEGER NOT NULL DEFAULT 0,
        tokens TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS devices (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        made REAL NOT NULL,
        seen REAL NOT NULL,
        ended REAL NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS app_notices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at REAL NOT NULL,
        until REAL NOT NULL,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        link TEXT NOT NULL,
        tag TEXT NOT NULL DEFAULT '',
        asks INTEGER NOT NULL DEFAULT 0,
        silent INTEGER NOT NULL DEFAULT 0,
        again INTEGER NOT NULL DEFAULT 0,
        short INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS push_devices (
        id TEXT PRIMARY KEY,
        endpoint TEXT NOT NULL,
        public TEXT NOT NULL,
        secret TEXT NOT NULL,
        name TEXT NOT NULL,
        every INTEGER NOT NULL DEFAULT 1,
        seal TEXT NOT NULL,
        issued REAL NOT NULL DEFAULT 0,
        added_at REAL NOT NULL,
        seen_at REAL NOT NULL,
        failed INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS chat_threads (
        id TEXT PRIMARY KEY,
        agent TEXT NOT NULL,
        model TEXT NOT NULL,
        effort TEXT NOT NULL,
        folder_key TEXT NOT NULL,
        folder_label TEXT NOT NULL,
        mode TEXT NOT NULL,
        session_id TEXT NOT NULL,
        title TEXT NOT NULL,
        created_at REAL NOT NULL,
        updated_at REAL NOT NULL,
        plan TEXT NOT NULL DEFAULT '',
        failed INTEGER NOT NULL DEFAULT 0,
        cache TEXT NOT NULL DEFAULT '',
        pinned_at REAL NOT NULL DEFAULT 0,
        archived_at REAL NOT NULL DEFAULT 0,
        title_by TEXT NOT NULL DEFAULT '',
        snoozed_until REAL NOT NULL DEFAULT 0,
        stopped_at REAL NOT NULL DEFAULT 0,
        done_at REAL NOT NULL DEFAULT 0,
        rank REAL NOT NULL DEFAULT 0
    )""",
    # HX-108: his helpers, each with its job (`aides.py`).
    """CREATE TABLE IF NOT EXISTS aides (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        icon TEXT NOT NULL,
        job TEXT NOT NULL,
        agent TEXT NOT NULL,
        model TEXT NOT NULL,
        effort TEXT NOT NULL,
        folder_key TEXT NOT NULL,
        asks TEXT NOT NULL,
        created_at REAL NOT NULL,
        looked_at REAL NOT NULL DEFAULT 0,
        look_note TEXT NOT NULL DEFAULT '',
        origin TEXT NOT NULL DEFAULT '',
        skills TEXT NOT NULL DEFAULT ''
    )""",
    # HX-134: a change he made to a helper from the chat, with what it had before, to undo it (`aide_changes.py`).
    """CREATE TABLE IF NOT EXISTS aide_changes (
        id TEXT PRIMARY KEY,
        aide_id TEXT NOT NULL,
        at REAL NOT NULL,
        before TEXT NOT NULL,
        after TEXT NOT NULL
    )""",
    # HX-110: what a helper proposed when it looked around, and what he decided (`aide_looks.py`).
    """CREATE TABLE IF NOT EXISTS aide_proposals (
        id TEXT PRIMARY KEY,
        aide_id TEXT NOT NULL,
        title TEXT NOT NULL,
        why TEXT NOT NULL,
        ask TEXT NOT NULL,
        link TEXT NOT NULL,
        state TEXT NOT NULL,
        at REAL NOT NULL,
        rank INTEGER NOT NULL
    )""",
    # HX-91: groups he makes in the list of conversations (`chat_list.py`).
    """CREATE TABLE IF NOT EXISTS chat_groups (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        icon TEXT NOT NULL DEFAULT '',
        rank REAL NOT NULL DEFAULT 0,
        created_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_chat_threads_updated ON chat_threads(updated_at DESC)",
    """CREATE TABLE IF NOT EXISTS chat_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        reasoning TEXT NOT NULL,
        meta TEXT NOT NULL,
        created_at REAL NOT NULL,
        tools TEXT NOT NULL DEFAULT '',
        files TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages(thread_id, id ASC)",
    # HX-22: each turn of a chat, with git's picture of its folder before and after it.
    """CREATE TABLE IF NOT EXISTS chat_turns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        started_at REAL NOT NULL,
        ended_at REAL NOT NULL DEFAULT 0,
        branch TEXT NOT NULL DEFAULT '',
        before TEXT NOT NULL DEFAULT '',
        after TEXT NOT NULL DEFAULT '',
        why TEXT NOT NULL DEFAULT '',
        made TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_chat_turns_thread ON chat_turns(thread_id, id)",
    # HX-04: the conversation a Town Hall debate or objective came from (tasks carry it themselves).
    """CREATE TABLE IF NOT EXISTS chat_links (
        kind TEXT NOT NULL,
        ref TEXT NOT NULL,
        thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        created_at REAL NOT NULL,
        PRIMARY KEY(kind, ref)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_chat_links_thread ON chat_links(thread_id, created_at)",
    # HX-78: what other agents started and wrote, for who asked for a conversation and for the limits of an hour (`outside.py`).
    """CREATE TABLE IF NOT EXISTS chat_outside (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        thread_id TEXT NOT NULL DEFAULT '',
        who TEXT NOT NULL,
        token_id TEXT NOT NULL,
        from_thread TEXT NOT NULL DEFAULT '',
        at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_chat_outside_thread ON chat_outside(thread_id, kind)",
    # HX-128: which conversation each message of the bot of Telegram, or of his to it, is about (`telegram_write.py`).
    """CREATE TABLE IF NOT EXISTS telegram_messages (
        bot TEXT NOT NULL,
        message_id INTEGER NOT NULL,
        thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        at REAL NOT NULL,
        PRIMARY KEY (bot, message_id)
    )""",
    # HX-06: what Huo put before the first message of a conversation (`chat_given.py`).
    """CREATE TABLE IF NOT EXISTS chat_given (
        thread_id TEXT PRIMARY KEY REFERENCES chat_threads(id) ON DELETE CASCADE,
        at REAL NOT NULL,
        pieces TEXT NOT NULL
    )""",
    # HX-06: two answers to one question, whose they were and which one he chose (`chat_compare.py`).
    """CREATE TABLE IF NOT EXISTS chat_compares (
        id TEXT PRIMARY KEY,
        thread_id TEXT REFERENCES chat_threads(id) ON DELETE CASCADE,
        at REAL NOT NULL,
        question TEXT NOT NULL,
        sides TEXT NOT NULL,
        chosen TEXT NOT NULL DEFAULT ''
    )""",
    # HX-07: what an observer said of a finished run, the last time he asked (`replay.py`).
    """CREATE TABLE IF NOT EXISTS run_opinions (
        task_id TEXT PRIMARY KEY,
        at REAL NOT NULL,
        label TEXT NOT NULL,
        dropped INTEGER NOT NULL DEFAULT 0,
        findings TEXT NOT NULL
    )""",
    # HX-08: two tasks of a map that look alike and he says are not the same (`similar.py`).
    """CREATE TABLE IF NOT EXISTS tasks_apart (
        project_id TEXT NOT NULL,
        a TEXT NOT NULL,
        b TEXT NOT NULL,
        PRIMARY KEY (project_id, a, b)
    )""",
    # AO-15: one task given to several agents: who judged, what it said and which one he chose.
    """CREATE TABLE IF NOT EXISTS races (
        id TEXT PRIMARY KEY,
        at REAL NOT NULL,
        letters TEXT NOT NULL DEFAULT '{}',
        judge TEXT NOT NULL DEFAULT '',
        verdict TEXT NOT NULL DEFAULT '',
        tries INTEGER NOT NULL DEFAULT 0,
        chosen TEXT NOT NULL DEFAULT '',
        decided_at REAL
    )""",
    # HX-38: the commands he runs in a folder, written by him (`project_commands.py`).
    """CREATE TABLE IF NOT EXISTS project_commands (
        id TEXT PRIMARY KEY,
        folder TEXT NOT NULL,
        name TEXT NOT NULL,
        command TEXT NOT NULL,
        on_copy INTEGER NOT NULL DEFAULT 0,      -- HX-44
        more TEXT NOT NULL DEFAULT '',           -- HX-90: JSON, what else he says of it (`project_commands.extras`)
        created_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_project_commands_folder ON project_commands(folder)",
    # GN-235: what makes git run something in each repository, as digests (`git_lines.py`).
    """CREATE TABLE IF NOT EXISTS git_lines (
        folder TEXT NOT NULL,
        line TEXT NOT NULL,
        state TEXT NOT NULL,                     -- mine, told or agent
        at REAL NOT NULL,
        PRIMARY KEY (folder, line)
    )""",
    # GN-238: what a form made, so the same one sent twice goes there (`routes/once.py`).
    """CREATE TABLE IF NOT EXISTS sent_forms (
        key TEXT PRIMARY KEY,
        url TEXT NOT NULL,
        at REAL NOT NULL
    )""",
    # TC-17: the debate a task came from (`team_history.py`). The debates live in Town Hall's own file.
    """CREATE TABLE IF NOT EXISTS debate_tasks (
        task_id TEXT PRIMARY KEY,
        sid TEXT NOT NULL,
        created_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_debate_tasks_sid ON debate_tasks(sid, created_at)",
    # HX-39: a clone of his clone where one conversation works apart (`chat_copies.py`).
    """CREATE TABLE IF NOT EXISTS chat_copies (
        id TEXT PRIMARY KEY,
        repo TEXT NOT NULL,
        branch TEXT NOT NULL,
        start TEXT NOT NULL,
        created_at REAL NOT NULL,
        pull INTEGER NOT NULL DEFAULT 0,
        fork TEXT NOT NULL DEFAULT '',
        place TEXT NOT NULL DEFAULT '',          -- HX-90: its folder, when it is not the usual one
        setup TEXT NOT NULL DEFAULT ''           -- and how its preparation is, as JSON (`copy_setup.py`)
    )""",
    # HX-68: what he decided about a project of the chat, and where the ones he added are (`projects.py`).
    """CREATE TABLE IF NOT EXISTS own_projects (
        key TEXT PRIMARY KEY,
        path TEXT NOT NULL DEFAULT '',
        name TEXT NOT NULL DEFAULT '',
        icon TEXT NOT NULL DEFAULT '',
        start TEXT NOT NULL DEFAULT '',
        prefix TEXT NOT NULL DEFAULT '',
        sparse TEXT NOT NULL DEFAULT '',         -- HX-90: the files its copies have
        texts TEXT NOT NULL DEFAULT '',
        hidden INTEGER NOT NULL DEFAULT 0,
        follow INTEGER NOT NULL DEFAULT 0,
        added_at REAL NOT NULL DEFAULT 0,
        words TEXT NOT NULL DEFAULT ''
    )""",
    # HX-05: a team he saved for the mandate form (`teams.py`); it grants nothing.
    """CREATE TABLE IF NOT EXISTS saved_teams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        team TEXT NOT NULL,
        updated_at REAL NOT NULL
    )""",
    # AO-08: a worker a chat's agent asked for, waiting on the owner (one row per id).
    """CREATE TABLE IF NOT EXISTS worker_requests (
        thread_id TEXT NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
        rid TEXT NOT NULL,
        what TEXT NOT NULL,
        role TEXT NOT NULL,
        instructions TEXT NOT NULL,
        confined INTEGER NOT NULL DEFAULT 0,
        state TEXT NOT NULL,
        created_at REAL NOT NULL,
        decided_at REAL NOT NULL DEFAULT 0,
        via TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        agent TEXT NOT NULL DEFAULT '',
        model TEXT NOT NULL DEFAULT '',
        effort TEXT NOT NULL DEFAULT '',
        give_result INTEGER NOT NULL DEFAULT 0,
        task_id TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(thread_id, rid)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_worker_requests_state ON worker_requests(state, created_at)",
    # HX-67: the pull request a conversation follows, and what it knows of it already (`pull_watch.py`).
    """CREATE TABLE IF NOT EXISTS pull_watches (
        thread_id TEXT PRIMARY KEY REFERENCES chat_threads(id) ON DELETE CASCADE,
        repo TEXT NOT NULL,
        number INTEGER NOT NULL,
        seen TEXT NOT NULL,
        auto INTEGER NOT NULL DEFAULT 0,
        told INTEGER NOT NULL DEFAULT 0,
        looked_at REAL NOT NULL,
        created_at REAL NOT NULL
    )""",
    # GN-140: a "send at reset" waiting for a usage limit, kept so a Huo restart does not lose it.
    """CREATE TABLE IF NOT EXISTS chat_resends (
        thread_id TEXT PRIMARY KEY REFERENCES chat_threads(id) ON DELETE CASCADE,
        send_at REAL NOT NULL,
        text TEXT NOT NULL,
        note TEXT NOT NULL,
        users INTEGER NOT NULL,
        created_at REAL NOT NULL
    )""",
    # HX-76: what a conversation is in the middle of (a turn, messages waiting), kept while it lasts.
    """CREATE TABLE IF NOT EXISTS chat_midway (
        thread_id TEXT PRIMARY KEY REFERENCES chat_threads(id) ON DELETE CASCADE,
        state TEXT NOT NULL,
        at REAL NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS host_mandates (
        objective_id TEXT NOT NULL,
        mandate_id TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (revision > 0),
        mandate_json TEXT NOT NULL,
        active_epoch INTEGER NOT NULL DEFAULT 1 CHECK (active_epoch > 0),
        revoked INTEGER NOT NULL DEFAULT 0,
        revoked_reason TEXT NOT NULL DEFAULT '',
        registered_by TEXT NOT NULL,
        registered_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(objective_id, mandate_id, revision)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_host_mandates_objective ON host_mandates(objective_id, revision DESC)",
    """CREATE TABLE IF NOT EXISTS host_attempts (
        objective_id TEXT NOT NULL,
        task_id TEXT NOT NULL,
        number INTEGER NOT NULL CHECK (number > 0),
        policy_key TEXT NOT NULL UNIQUE,
        request_json TEXT NOT NULL,
        request_digest TEXT NOT NULL,
        mandate_id TEXT NOT NULL,
        mandate_revision INTEGER NOT NULL,
        task_spec_json TEXT NOT NULL,
        queue_task_id TEXT,
        status TEXT NOT NULL,
        outcome TEXT,
        observation_id TEXT NOT NULL UNIQUE,
        result_id TEXT,
        reason TEXT NOT NULL DEFAULT '',
        usage_json TEXT,
        evidence_json TEXT NOT NULL DEFAULT '[]',
        container_name TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(objective_id, task_id, number)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_host_attempts_queue_task ON host_attempts(queue_task_id)",
    """CREATE TABLE IF NOT EXISTS host_consumed_gates (
        decision_id TEXT PRIMARY KEY,
        objective_id TEXT NOT NULL,
        mandate_revision INTEGER NOT NULL,
        request_digest TEXT NOT NULL,
        consumed_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS host_stops (
        objective_id TEXT PRIMARY KEY
    )""",
    """CREATE TABLE IF NOT EXISTS host_managed_threads (
        thread_id TEXT PRIMARY KEY,
        objective_id TEXT NOT NULL,
        bound_at TEXT NOT NULL
    )""",
    # AO-05: what each local task cost, written once when it ends (`run_record.py`).
    # NULL = unknown (the agent's log does not say), never a guess. quota_5h and
    # quota_week are percentage points of the provider's window used during the run.
    """CREATE TABLE IF NOT EXISTS task_runs (
        task_id TEXT PRIMARY KEY,
        agent TEXT NOT NULL,
        model TEXT NOT NULL DEFAULT '',
        effort TEXT NOT NULL DEFAULT '',
        repo TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '',
        created_at REAL,
        started_at REAL,
        finished_at REAL,
        wait_s REAL,
        run_s REAL,
        agent_s REAL,
        agent_runs INTEGER NOT NULL DEFAULT 0,
        api_s REAL,
        turns INTEGER,
        tool_calls INTEGER,
        tools TEXT NOT NULL DEFAULT '',
        subagents INTEGER,
        subagent_share REAL,
        tokens_in INTEGER,
        tokens_out INTEGER,
        tokens_cache INTEGER,
        cost_usd REAL,
        quota_provider TEXT NOT NULL DEFAULT '',
        quota_5h REAL,
        quota_week REAL,
        shared INTEGER NOT NULL DEFAULT 0,
        recorded_at REAL NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_task_runs_finished ON task_runs(finished_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_task_runs_provider ON task_runs(quota_provider, started_at)",
)

_TASK_COLUMNS = (
    "id", "repo", "title", "details", "agent", "where_kind", "created_at",
    "status", "branch", "base", "worktree", "pr_url", "issue_url", "message",
    "finished_at", "open_pr", "model", "steps", "effort", "summary",
    "issue_number", "reviewer", "review", "reviewer_model", "reviewer_effort",
    "merged", "priority", "started_at", "review_rating", "diff_stat", "artifacts",
)

_TASK_DEFAULTS = {
    "status": "queued",
    "branch": "",
    "base": "",
    "worktree": "",
    "pr_url": "",
    "issue_url": "",
    "message": "",
    "finished_at": None,
    "open_pr": True,
    "model": "",
    "steps": [],
    "effort": "",
    "summary": "",
    "issue_number": None,
    "reviewer": "",
    "review": "",
    "reviewer_model": "",
    "reviewer_effort": "",
    "merged": False,
    "priority": "normal",
    "started_at": None,
    "review_rating": None,
    "diff_stat": None,
    "artifacts": [],
}

_TASK_REQUIRED = ("id", "repo", "title", "details", "agent", "where", "created_at")

_init_lock = threading.Lock()
# Maps resolved db path -> (st_dev, st_ino) so schema init runs once per DB file,
# while re-initializing automatically if a file is removed and recreated (e.g. tests).
_initialized: dict[Path, tuple[int, int]] = {}
_schema_init_count = 0


def db_path(data_dir: Path) -> Path:
    return Path(data_dir) / DB_NAME


def _file_key(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


def _meta_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def _meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def meta_value(data_dir: Path, key: str, default: str = "") -> str:
    """A small saved preference (the `meta` table), or `default`."""
    with connect(data_dir) as conn:
        value = _meta_get(conn, key)
    return default if value is None else value


def meta_values(data_dir: Path, keys: Iterable[str]) -> dict[str, str]:
    """Several of them in one question: each `meta_value` opens and closes the file, 2 ms on Windows (HX-98)."""
    asked = tuple(keys)
    with connect(data_dir) as conn:
        return {row[0]: row[1] for row in conn.execute(f"SELECT key, value FROM meta WHERE key IN ({','.join('?' * len(asked))})", asked)}


def set_meta_value(data_dir: Path, key: str, value: str) -> None:
    with connect(data_dir) as conn:
        _meta_set(conn, key, value)


def _row_from_legacy_dict(raw: dict) -> tuple | None:
    if not isinstance(raw, dict):
        return None
    if any(k not in raw for k in _TASK_REQUIRED):
        return None
    allowed = set(_TASK_REQUIRED) | set(_TASK_DEFAULTS)
    if any(k not in allowed for k in raw):
        return None
    merged = {**_TASK_DEFAULTS, **raw}
    steps = merged["steps"] if isinstance(merged["steps"], list) else []
    rating = merged["review_rating"]
    rating_json = json.dumps(rating) if isinstance(rating, dict) else None
    diff_stat = merged["diff_stat"]
    diff_json = json.dumps(diff_stat) if isinstance(diff_stat, dict) else None
    arts = merged["artifacts"]
    arts_json = json.dumps(arts) if isinstance(arts, list) and arts else None
    return (
        str(merged["id"]),
        str(merged["repo"]),
        str(merged["title"]),
        str(merged["details"]),
        str(merged["agent"]),
        str(merged["where"]),
        float(merged["created_at"]),
        str(merged["status"]),
        str(merged["branch"]),
        str(merged["base"]),
        str(merged["worktree"]),
        str(merged["pr_url"]),
        str(merged["issue_url"]),
        str(merged["message"]),
        float(merged["finished_at"]) if merged["finished_at"] is not None else None,
        1 if merged["open_pr"] else 0,
        str(merged["model"]),
        json.dumps(steps),
        str(merged["effort"]),
        str(merged["summary"]),
        int(merged["issue_number"]) if merged["issue_number"] is not None else None,
        str(merged["reviewer"]),
        str(merged["review"]),
        str(merged["reviewer_model"]),
        str(merged["reviewer_effort"]),
        1 if merged["merged"] else 0,
        str(merged["priority"]),
        float(merged["started_at"]) if merged["started_at"] is not None else None,
        rating_json,
        diff_json,
        arts_json,
    )


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply idempotent additive column migrations on existing SQLite databases."""
    # Change markers commit atomically with the writes, including other processes.
    conn.execute("CREATE TABLE IF NOT EXISTS workspace_marks ("
                 "key TEXT PRIMARY KEY, seen INTEGER, how TEXT, until_ms INTEGER, changed_ms INTEGER)")
    for action in ("INSERT", "UPDATE", "DELETE"):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS workspace_task_{action}
            AFTER {action} ON tasks BEGIN
            INSERT INTO meta(key,value) VALUES ('workspace_tasks','1')
            ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1;
            END""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_finished_activity ON tasks(finished_at DESC)")
    if "session" not in {row[1] for row in conn.execute("PRAGMA table_info(push_devices)")}:
        conn.execute("ALTER TABLE push_devices ADD COLUMN session TEXT NOT NULL DEFAULT ''")      # HX-77: its device
    if "picked" not in {row[1] for row in conn.execute("PRAGMA table_info(learn_log_asks)")}:
        conn.execute("ALTER TABLE learn_log_asks ADD COLUMN picked TEXT NOT NULL DEFAULT ''")      # LE-29: the text he had selected
    cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    if "diff_stat" not in cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN diff_stat TEXT")
    if "artifacts" not in cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN artifacts TEXT")
    for name in ("status_project_id", "status_task_id", "predecessor_runs"):
        if name not in cols:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} TEXT")
    if "chat_thread_id" not in cols:
        # The chat conversation that launched the task as a worker (CH-07).
        conn.execute("ALTER TABLE tasks ADD COLUMN chat_thread_id TEXT NOT NULL DEFAULT ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_chat_thread ON tasks(chat_thread_id)")
    if "queue_rank" not in cols:
        conn.execute("ALTER TABLE tasks ADD COLUMN queue_rank INTEGER")
    if "policy_key" not in cols:
        # Durable AttemptKey link for policy-governed Town Hall orchestration tasks (HU-01).
        conn.execute("ALTER TABLE tasks ADD COLUMN policy_key TEXT NOT NULL DEFAULT ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_policy_key ON tasks(policy_key)")
    # Narrow indexes for list pages. Avoid reading large prompt, review and summary fields.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_history_repo ON tasks(repo, status, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_history_agent ON tasks("
                 "CASE WHEN where_kind='cloud' THEN 'cloud' ELSE agent END, status, created_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_history_pr ON tasks(created_at DESC, status) "
                 "WHERE pr_url != '' AND merged = 0")
    if "start_from" not in cols:
        # GN-86: the open PR branch a follow-up starts from ("" = the base branch).
        conn.execute("ALTER TABLE tasks ADD COLUMN start_from TEXT NOT NULL DEFAULT ''")
    if "fix_of" not in cols:
        # GN-176: the task whose failed CI an automatic fix round follows up.
        conn.execute("ALTER TABLE tasks ADD COLUMN fix_of TEXT NOT NULL DEFAULT ''")
    if "start_after" not in cols:
        # GN-161: "Run again at reset": the queued task waits for this unix time.
        conn.execute("ALTER TABLE tasks ADD COLUMN start_after REAL")
    if "untrusted" not in cols:
        # GN-202: a task from the GitHub task inbox; its PR is never merged by Baton.
        conn.execute("ALTER TABLE tasks ADD COLUMN untrusted INTEGER NOT NULL DEFAULT 0")
    if "limit_stop" not in cols:
        # GN-226: the run stopped on its agent's usage limit (JSON; "" for other tasks).
        conn.execute("ALTER TABLE tasks ADD COLUMN limit_stop TEXT NOT NULL DEFAULT ''")
    if "subagents" not in cols:
        # GN-228: how many subagents the run opened and the most at once (JSON; "" = none seen).
        conn.execute("ALTER TABLE tasks ADD COLUMN subagents TEXT NOT NULL DEFAULT ''")
    if "pr_closed" not in cols:
        # GN-229: GitHub says the task's pull request was closed without merging.
        conn.execute("ALTER TABLE tasks ADD COLUMN pr_closed INTEGER NOT NULL DEFAULT 0")
    if "recurring" not in cols:
        # TL-16: the recurring template that queued the task ("" for other tasks).
        conn.execute("ALTER TABLE tasks ADD COLUMN recurring TEXT NOT NULL DEFAULT ''")
    if "reports" not in cols:
        # AO-03: what the agent reported with `baton say` while it ran (JSON list; "" = none).
        conn.execute("ALTER TABLE tasks ADD COLUMN reports TEXT NOT NULL DEFAULT ''")
    if "questions" not in cols:
        # AO-04: what the agent asked the owner with `baton ask` (JSON list; "" = none).
        conn.execute("ALTER TABLE tasks ADD COLUMN questions TEXT NOT NULL DEFAULT ''")
    if "agent_session" not in cols:
        # AO-02: the agent CLI's session id, so a follow-up can resume it ("" = none).
        conn.execute("ALTER TABLE tasks ADD COLUMN agent_session TEXT NOT NULL DEFAULT ''")
    if "resumed_from" not in cols:
        # AO-02: the task whose agent session this run resumed ("" = none).
        conn.execute("ALTER TABLE tasks ADD COLUMN resumed_from TEXT NOT NULL DEFAULT ''")
    if "plan_first" not in cols:
        # AO-07: a read-only plan first, run only after the owner approves it (1 = asked for).
        conn.execute("ALTER TABLE tasks ADD COLUMN plan_first INTEGER NOT NULL DEFAULT 0")
    if "plan" not in cols:
        # AO-07: its plans and the owner's decision (JSON, `task_plan.py`; "" = none yet).
        conn.execute("ALTER TABLE tasks ADD COLUMN plan TEXT NOT NULL DEFAULT ''")
    if "allowed" not in cols:
        # AO-10: what its latest agent run was allowed (JSON, `run_trail.py`; "" = not recorded).
        conn.execute("ALTER TABLE tasks ADD COLUMN allowed TEXT NOT NULL DEFAULT ''")
    if "on_copy" not in {row[1] for row in conn.execute("PRAGMA table_info(project_commands)")}:
        # HX-44: the command also runs by itself in each new copy of its repository.
        conn.execute("ALTER TABLE project_commands ADD COLUMN on_copy INTEGER NOT NULL DEFAULT 0")
    if "more" not in {row[1] for row in conn.execute("PRAGMA table_info(project_commands)")}:
        conn.execute("ALTER TABLE project_commands ADD COLUMN more TEXT NOT NULL DEFAULT ''")      # HX-90
    if "words" not in {row[1] for row in conn.execute("PRAGMA table_info(own_projects)")}:
        # HX-92: the names dictation spells as he does in this project (`projects.said`).
        conn.execute("ALTER TABLE own_projects ADD COLUMN words TEXT NOT NULL DEFAULT ''")
    if "race_id" not in cols:
        # AO-15: the race it runs in (`race.py`); "" for other tasks.
        conn.execute("ALTER TABLE tasks ADD COLUMN race_id TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_race ON tasks(race_id) WHERE race_id != ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_recurring ON tasks(recurring, status) "
                 "WHERE recurring != ''")
    rt_cols = {row[1] for row in conn.execute("PRAGMA table_info(recurring_templates)")}
    if rt_cols and "only_if" not in rt_cols:
        # TL-17: the named check a recurring template runs before queuing ("" = none).
        conn.execute("ALTER TABLE recurring_templates ADD COLUMN only_if TEXT NOT NULL DEFAULT ''")
    if rt_cols and "weekly_cap" not in rt_cols:
        # TL-17: the most tasks a recurring template queues in one week (Monday to Sunday).
        conn.execute("ALTER TABLE recurring_templates ADD COLUMN weekly_cap INTEGER NOT NULL DEFAULT 7")
    # HX-79: a message to a conversation, other schedules, and an address of its own.
    for name, kind in (("kind", "TEXT NOT NULL DEFAULT 'task'"), ("timing", "TEXT NOT NULL DEFAULT 'days'"), ("every", "INTEGER NOT NULL DEFAULT 0"),
                       ("hours", "TEXT NOT NULL DEFAULT ''"), ("once_at", "REAL NOT NULL DEFAULT 0"), ("thread_id", "TEXT NOT NULL DEFAULT ''"),
                       ("folder", "TEXT NOT NULL DEFAULT ''"), ("asks", "TEXT NOT NULL DEFAULT 'each'"), ("conditions", "TEXT NOT NULL DEFAULT ''"),
                       ("fails", "INTEGER NOT NULL DEFAULT 0"), ("hook_hash", "TEXT NOT NULL DEFAULT ''"), ("hook_at", "REAL NOT NULL DEFAULT 0"),
                       ("flow_id", "TEXT NOT NULL DEFAULT ''"), ("opened", "TEXT NOT NULL DEFAULT ''"),          # HX-80
                       ("aide_id", "TEXT NOT NULL DEFAULT ''"),           # HX-109: the helper it is of
                       ("look", "INTEGER NOT NULL DEFAULT 0")):            # HX-110: it looks around and proposes, with no conversation
        if name not in rt_cols:
            conn.execute(f"ALTER TABLE recurring_templates ADD COLUMN {name} {kind}")
    aide_cols = {row[1] for row in conn.execute("PRAGMA table_info(aides)")}
    for name in ("origin", "skills"):                      # HX-120: the card it was made from; HX-121: what it knows (JSON)
        if name not in aide_cols:
            conn.execute(f"ALTER TABLE aides ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
    run_cols = {row[1] for row in conn.execute("PRAGMA table_info(recurring_runs)")}
    for name, kind in (("thread_id", "TEXT NOT NULL DEFAULT ''"), ("ended", "TEXT NOT NULL DEFAULT ''"), ("times", "INTEGER NOT NULL DEFAULT 1")):
        if name not in run_cols:
            conn.execute(f"ALTER TABLE recurring_runs ADD COLUMN {name} {kind}")
            if name == "ended":
                conn.execute("UPDATE recurring_runs SET ended = 'ok'")       # old ones say nothing about the next
    if "session" not in {row[1] for row in conn.execute("PRAGMA table_info(learn_answers)")}:
        # LE-20: the session a check was answered in (learn_session.py); NULL in its part or the quiz.
        conn.execute("ALTER TABLE learn_answers ADD COLUMN session INTEGER")
    session_cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_sessions)")}
    if "place" not in session_cols:
        # GN-178: where a saved session lives, "host" (this computer's profile) or
        # "container" (the agent's sign-in volume). Older rows were Confirm on the host.
        conn.execute("ALTER TABLE chat_sessions ADD COLUMN place TEXT NOT NULL DEFAULT 'host'")
    copy_cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_copies)")}
    if "pull" not in copy_cols:
        # HX-67: the pull request a copy was opened for, and the fork its code comes from.
        conn.execute("ALTER TABLE chat_copies ADD COLUMN pull INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE chat_copies ADD COLUMN fork TEXT NOT NULL DEFAULT ''")
    if "sparse" not in {row[1] for row in conn.execute("PRAGMA table_info(own_projects)")}:
        conn.execute("ALTER TABLE own_projects ADD COLUMN sparse TEXT NOT NULL DEFAULT ''")          # HX-90
    if "place" not in copy_cols:
        # HX-90: the folder a copy lives in when it is not the usual one, and how its preparation is.
        conn.execute("ALTER TABLE chat_copies ADD COLUMN place TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE chat_copies ADD COLUMN setup TEXT NOT NULL DEFAULT ''")
    attempt_cols = {row[1] for row in conn.execute("PRAGMA table_info(host_attempts)")}
    if "approval_json" not in attempt_cols:
        conn.execute("ALTER TABLE host_attempts ADD COLUMN approval_json TEXT")
    if "owner_settlement_json" not in attempt_cols:
        # GN-96: the owner's own outcome for an attempt a restart left unresolved.
        conn.execute("ALTER TABLE host_attempts ADD COLUMN owner_settlement_json TEXT")
    if "reviewer_notes" not in attempt_cols:
        # AO-01: 1 when the worker's prompt carried the previous reviewer's notes.
        conn.execute("ALTER TABLE host_attempts ADD COLUMN reviewer_notes INTEGER NOT NULL DEFAULT 0")
    msg_cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_messages)")}
    if msg_cols and "tools" not in msg_cols:
        # Tool calls of an assistant turn (JSON list), so a reopened chat
        # shows the same tool rows and diffs it showed live (UI-6).
        conn.execute("ALTER TABLE chat_messages ADD COLUMN tools TEXT NOT NULL DEFAULT ''")
    if msg_cols and "files" not in msg_cols:
        # HX-54: the pictures and files that went with one of his messages (JSON list).
        conn.execute("ALTER TABLE chat_messages ADD COLUMN files TEXT NOT NULL DEFAULT ''")
    turn_cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_turns)")}
    if turn_cols and "made" not in turn_cols:
        # HX-91: the branch a turn that changed something left its work in.
        conn.execute("ALTER TABLE chat_turns ADD COLUMN made TEXT NOT NULL DEFAULT ''")
    thread_cols = {row[1] for row in conn.execute("PRAGMA table_info(chat_threads)")}
    if thread_cols and "plan" not in thread_cols:
        # The agent's latest plan (JSON list), so a reopened chat shows its panel again (CH-03).
        conn.execute("ALTER TABLE chat_threads ADD COLUMN plan TEXT NOT NULL DEFAULT ''")
    if thread_cols and "failed" not in thread_cols:
        # The agent's last turn ended with an error and nobody has written since (GN-114).
        conn.execute("ALTER TABLE chat_threads ADD COLUMN failed INTEGER NOT NULL DEFAULT 0")
    if thread_cols and "cache" not in thread_cols:
        # TL-20: the last answer's prompt cache ({"used", "ttl", "at"} as JSON), so a chat he
        # returns to after its agent was closed can still say "May be cold".
        conn.execute("ALTER TABLE chat_threads ADD COLUMN cache TEXT NOT NULL DEFAULT ''")
    if thread_cols and "title_by" not in thread_cols:
        # HX-57: who wrote its name: "" its first message, "model", "owner" or "given" (a fork, a link).
        conn.execute("ALTER TABLE chat_threads ADD COLUMN title_by TEXT NOT NULL DEFAULT ''")
    if thread_cols and "asks" not in thread_cols:
        # HX-62: what it no longer asks him, and the place where he allowed it (JSON).
        conn.execute("ALTER TABLE chat_threads ADD COLUMN asks TEXT NOT NULL DEFAULT ''")
    if thread_cols and "goal_kept" not in thread_cols:
        # HX-92: a goal he paused, or that stopped before it was met, to go on with it (`chat_goal.keep`).
        conn.execute("ALTER TABLE chat_threads ADD COLUMN goal_kept TEXT NOT NULL DEFAULT ''")
    aide_cols = {row[1] for row in conn.execute("PRAGMA table_info(aides)")}
    for name, kind in (("looked_at", "REAL NOT NULL DEFAULT 0"), ("look_note", "TEXT NOT NULL DEFAULT ''")):         # HX-110
        if aide_cols and name not in aide_cols:
            conn.execute(f"ALTER TABLE aides ADD COLUMN {name} {kind}")
    project_cols = {row[1] for row in conn.execute("PRAGMA table_info(own_projects)")}
    if project_cols and "texts" not in project_cols:
        # HX-89: his own rules for the commits and pull requests of a project (JSON).
        conn.execute("ALTER TABLE own_projects ADD COLUMN texts TEXT NOT NULL DEFAULT ''")
    for column in ("group_id", "done_by", "pull_ended", "pull", "aide_id"):
        if thread_cols and column not in thread_cols:
            # HX-91: its group; who said it is done ("" he, "pull"); the last pull request of it that ended. HX-95: the one its row shows. HX-108: its helper.
            conn.execute(f"ALTER TABLE chat_threads ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    if thread_cols and "stays" not in thread_cols:
        # HX-91: this one is never put away by itself.
        conn.execute("ALTER TABLE chat_threads ADD COLUMN stays INTEGER NOT NULL DEFAULT 0")
    # HX-58: until when he put it off; HX-78: when he pressed Stop; HX-91: when it was done, and its place among the pinned ones.
    for column in ("pinned_at", "archived_at", "snoozed_until", "stopped_at", "done_at", "rank"):
        if thread_cols and column not in thread_cols:
            # HX-10: when he pinned or archived the conversation (0 = not).
            conn.execute(f"ALTER TABLE chat_threads ADD COLUMN {column} REAL NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status_created ON tasks(status, created_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_policy_key ON tasks(policy_key) WHERE policy_key != ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_chat_thread ON tasks(chat_thread_id, created_at) "
                 "WHERE chat_thread_id != ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_status_project ON tasks(status_project_id, created_at DESC) "
                 "WHERE status_project_id != ''")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_messages_thread_role "
                 "ON chat_messages(thread_id, role, created_at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_learn_answers_attempt "
                 "ON learn_answers(attempt, answered_at, id) WHERE attempt IS NOT NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_learn_answers_misses "
                 "ON learn_answers(subject, topic, question, answered_at) WHERE correct = 0")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_learn_review_log_card "
                 "ON learn_review_log(kind, subject, topic, item, reviewed_at DESC, id DESC)")


def managed_thread_objective(data_dir: Path, thread_id: str) -> str | None:
    """Return the Town Hall objective ID owning `thread_id`, or None if unmanaged (DS-01)."""
    if not thread_id:
        return None
    with connect(data_dir) as conn:
        row = conn.execute(
            "SELECT objective_id FROM host_managed_threads WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
    return str(row["objective_id"]) if row else None


def migrate_legacy_tasks(data_dir: Path, conn: sqlite3.Connection) -> int:
    """Import rows from legacy `tasks.json` once, keeping the original file untouched."""
    legacy = Path(data_dir) / "tasks.json"
    if not legacy.is_file() or _meta_get(conn, "migrated_tasks") == "1":
        return 0
    try:
        rows = json.loads(legacy.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(rows, list):
        return 0
    placeholders = ", ".join("?" for _ in _TASK_COLUMNS)
    cols = ", ".join(_TASK_COLUMNS)
    imported = 0
    for item in rows:
        try:
            values = _row_from_legacy_dict(item)
        except (TypeError, ValueError):
            continue
        if values is None:
            continue
        cur = conn.execute(f"INSERT OR IGNORE INTO tasks({cols}) VALUES ({placeholders})", values)
        imported += cur.rowcount
    _meta_set(conn, "migrated_tasks", "1")
    return imported


def migrate_legacy_ranking(data_dir: Path, conn: sqlite3.Connection) -> int:
    """Import rows from legacy `ranking.sqlite3` once, keeping the original file untouched."""
    legacy = Path(data_dir) / "ranking.sqlite3"
    if not legacy.is_file() or _meta_get(conn, "migrated_ranking") == "1":
        return 0
    uri = legacy.resolve().as_uri() + "?mode=ro"
    imported = 0
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as src:
            src.execute("PRAGMA trusted_schema = OFF")
            tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "jobs" in tables:
                for row in src.execute(
                    "SELECT id, model, started, kind, prompt, outcome, result FROM jobs"
                ):
                    imported += conn.execute(
                        "INSERT OR IGNORE INTO jobs(id, model, started, kind, prompt, outcome, result) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        row,
                    ).rowcount
            if "reviews" in tables:
                for row in src.execute(
                    "SELECT job, role, reviewer, fulfillment, correctness, rework, comment FROM reviews"
                ):
                    conn.execute(
                        "INSERT OR IGNORE INTO reviews(job, role, reviewer, fulfillment, correctness, rework, comment) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        row,
                    )
            if "task_jobs" in tables:
                for row in src.execute(
                    "SELECT task_id, job, title, merged, report FROM task_jobs"
                ):
                    conn.execute(
                        "INSERT OR IGNORE INTO task_jobs(task_id, job, title, merged, report) "
                        "VALUES (?, ?, ?, ?, ?)",
                        row,
                    )
    except sqlite3.Error as exc:
        logging.getLogger(__name__).warning("Could not migrate legacy ranking.sqlite3: %s", exc)
        return 0
    _meta_set(conn, "migrated_ranking", "1")
    return imported


def _ensure_initialized(data_dir: Path, path: Path) -> None:
    global _schema_init_count
    key = _file_key(path)
    if key is not None and _initialized.get(path) == key:
        return
    with _init_lock:
        key = _file_key(path)
        if key is not None and _initialized.get(path) == key:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000.0)) as conn:
            conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                for stmt in _SCHEMA_SQL:
                    conn.execute(stmt)
                _migrate_schema(conn)
                migrate_legacy_ranking(data_dir, conn)
                migrate_legacy_tasks(data_dir, conn)
        _schema_init_count += 1
        new_key = _file_key(path)
        if new_key is not None:
            _initialized[path] = new_key


_resolved_paths: dict[str, Path] = {}


def _resolved_db_path(data_dir: Path | str) -> Path:
    key = str(data_dir)
    path = _resolved_paths.get(key)
    if path is None:
        path = (Path(data_dir) / DB_NAME).resolve()
        if len(_resolved_paths) < 256:
            _resolved_paths[key] = path
    return path


class _Kept(sqlite3.Connection):
    """A connection that serves more than one question, so it has to come back as it left (`clean`).

    A query half read holds the database as it was when it began, and the next question would be answered with that:
    the cursors somebody still has are closed, as they were when the connection was. One that got a function, a
    temporary table or another way of committing is not for anybody else."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._loose: weakref.WeakSet[sqlite3.Cursor] = weakref.WeakSet()
        self._changed = False

    def _known(self, cursor: sqlite3.Cursor) -> sqlite3.Cursor:
        self._loose.add(cursor)
        return cursor

    def cursor(self, *args, **kwargs) -> sqlite3.Cursor:
        return self._known(super().cursor(*args, **kwargs))

    def execute(self, *args) -> sqlite3.Cursor:
        return self._known(super().execute(*args))

    def executemany(self, *args) -> sqlite3.Cursor:
        return self._known(super().executemany(*args))

    def create_function(self, *args, **kwargs) -> None:
        self._changed = True
        super().create_function(*args, **kwargs)

    def clean(self) -> bool:
        for cursor in list(self._loose):
            cursor.close()
        if self._changed or self.in_transaction or self.isolation_level != "" or self.row_factory is not sqlite3.Row:
            return False
        temporary = super().execute("SELECT 1 FROM sqlite_temp_master LIMIT 1").fetchone()
        return temporary is None and super().execute("PRAGMA foreign_keys").fetchone()[0] == 1


class _Shelf:
    """The connections of a database that wait for the next question, the last one used on top."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._idle: list[tuple[tuple[int, int] | None, _Kept]] = []
        self.holders = 0

    def take(self, key: tuple[int, int] | None) -> _Kept | None:
        with self._lock:
            of, conn = self._idle.pop() if self._idle else (None, None)
        if conn is not None and of != key:                  # another file is there now with that name
            conn.close()
            return None
        return conn

    def give(self, key: tuple[int, int] | None, conn: _Kept) -> bool:
        with self._lock:
            if not self.holders or len(self._idle) >= KEPT_CONNECTIONS:
                return False
            self._idle.append((key, conn))
            return True

    def empty(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for _key, conn in idle:
            conn.close()


KEPT_CONNECTIONS = 6
_shelves: dict[Path, _Shelf] = {}
_shelves_lock = threading.Lock()


@contextmanager
def held_open(data_dir: Path):
    """While Huo serves, its connections are kept for the next question instead of opened for each one (HX-136): on
    Windows opening costs 1.6 ms and the question 0.04, and a chat asks thirty. One that asks nothing stays open apart
    (HX-98), since whoever closes the last one has to copy the journal into the file."""
    path = _resolved_db_path(data_dir)
    _ensure_initialized(Path(data_dir), path)
    with closing(sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000.0, check_same_thread=False)) as conn:
        conn.execute("SELECT 1 FROM meta LIMIT 1").fetchall()
        with _shelves_lock:
            shelf = _shelves.setdefault(path, _Shelf())
            shelf.holders += 1
        try:
            yield
        finally:
            with _shelves_lock:
                shelf.holders -= 1
                if not shelf.holders:
                    del _shelves[path]
            if not shelf.holders:
                shelf.empty()


def _opened(path: Path, **how) -> sqlite3.Connection:
    # sqlite3.connect(timeout=...) already sets SQLite's busy_timeout at the C level.
    conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000.0, **how)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # The one function every connection has: the list of tasks asks with it, and it is always the same one.
    sqlite3.Connection.create_function(conn, "fold_repo", 1, str.casefold, deterministic=True)
    return conn


@contextmanager
def connect(data_dir: Path):
    """A WAL-mode connection to `<data_dir>/baton.sqlite3` inside a transaction: a kept one while Huo serves it."""
    data_dir = Path(data_dir)
    path = _resolved_db_path(data_dir)
    _ensure_initialized(data_dir, path)
    shelf = _shelves.get(path)
    if shelf is None:
        with closing(_opened(path)) as conn, conn:
            yield conn
        return
    key = _initialized.get(path)
    conn = shelf.take(key) or _opened(path, check_same_thread=False, factory=_Kept)
    kept = False
    try:
        with conn:
            yield conn
        kept = conn.clean() and shelf.give(key, conn)
    finally:
        if not kept:                                        # what ended badly is not used again
            conn.close()


def save_chat_session(
    data_dir: Path,
    *,
    session_id: str,
    agent: str,
    folder_key: str,
    folder_label: str,
    model: str,
    effort: str,
    title: str,
    updated_at: float | None = None,
    keep: int = 50,
    place: str = "host",
) -> None:
    """Persist minimal chat session metadata for resume (never stores credentials or transcripts).

    `place` says where the session lives: "host" or "container" (GN-178).
    """
    import time as _time

    if not session_id or not agent:
        return
    ts = _time.time() if updated_at is None else float(updated_at)
    clean_title = " ".join((title or "").split())[:100]
    with connect(data_dir) as conn:
        conn.execute(
            "INSERT INTO chat_sessions "
            "(session_id, agent, folder_key, folder_label, model, effort, title, updated_at, place) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(agent, session_id) DO UPDATE SET "
            "folder_key=excluded.folder_key, folder_label=excluded.folder_label, "
            "model=excluded.model, effort=excluded.effort, place=excluded.place, "
            "title=CASE WHEN excluded.title != '' THEN excluded.title ELSE chat_sessions.title END, "
            "updated_at=excluded.updated_at",
            (session_id, agent, folder_key, folder_label, model, effort, clean_title, ts,
             "container" if place == "container" else "host"),
        )
        conn.execute(
            "DELETE FROM chat_sessions WHERE agent = ? AND session_id NOT IN "
            "(SELECT session_id FROM chat_sessions WHERE agent = ? ORDER BY updated_at DESC LIMIT ?)",
            (agent, agent, keep),
        )


def list_chat_sessions(data_dir: Path, agent: str, *, limit: int = 15) -> list[dict]:
    """List recent saved chat sessions for `agent`, newest first."""
    with connect(data_dir) as conn:
        rows = conn.execute(
            "SELECT session_id, agent, folder_key, folder_label, model, effort, title, updated_at, place "
            "FROM chat_sessions WHERE agent = ? ORDER BY updated_at DESC LIMIT ?",
            (agent, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def get_chat_session(data_dir: Path, agent: str, session_id: str) -> dict | None:
    """Return one saved chat session by `(agent, session_id)`, or None."""
    with connect(data_dir) as conn:
        row = conn.execute(
            "SELECT session_id, agent, folder_key, folder_label, model, effort, title, updated_at, place "
            "FROM chat_sessions WHERE agent = ? AND session_id = ?",
            (agent, session_id),
        ).fetchone()
    return dict(row) if row else None


def save_chat_resend(data_dir: Path, thread_id: str, send_at: float, text: str, note: str, users: int) -> bool:
    """Remember the message that goes again at `send_at` (one per thread; a new one replaces it)."""
    import time as _time

    with connect(data_dir) as conn:
        if conn.execute("SELECT 1 FROM chat_threads WHERE id = ?", (thread_id,)).fetchone() is None:
            return False
        conn.execute(
            "INSERT OR REPLACE INTO chat_resends (thread_id, send_at, text, note, users, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (thread_id, float(send_at), text, note, int(users), _time.time()),
        )
    return True


def list_chat_resends(data_dir: Path) -> list[dict]:
    with connect(data_dir) as conn:
        rows = conn.execute(
            "SELECT thread_id, send_at, text, note, users FROM chat_resends ORDER BY send_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def claim_chat_resend(data_dir: Path, thread_id: str) -> bool:
    """Delete the saved send; True for the one caller that removed it (so it is used once)."""
    with connect(data_dir) as conn:
        cur = conn.execute("DELETE FROM chat_resends WHERE thread_id = ?", (thread_id,))
    return cur.rowcount > 0


def keep_chat_midway(data_dir: Path, thread_id: str, state: str) -> None:
    """HX-76: what a conversation is in the middle of; "" when it is no longer in the middle of anything."""
    import time as _time

    with connect(data_dir) as conn:
        if not state:
            conn.execute("DELETE FROM chat_midway WHERE thread_id = ?", (thread_id,))
        elif conn.execute("SELECT 1 FROM chat_threads WHERE id = ?", (thread_id,)).fetchone():
            conn.execute("INSERT OR REPLACE INTO chat_midway (thread_id, state, at) VALUES (?, ?, ?)",
                         (thread_id, state, _time.time()))


def chat_midway(data_dir: Path, thread_id: str = "") -> dict[str, str]:
    """{thread id: its state} of every conversation in the middle of something, or of one."""
    with connect(data_dir) as conn:
        rows = conn.execute("SELECT thread_id, state FROM chat_midway" + (" WHERE thread_id = ?" if thread_id else " ORDER BY at"),
                            (thread_id,) if thread_id else ()).fetchall()
    return {r["thread_id"]: r["state"] for r in rows}


def delete_chat_session(data_dir: Path, agent: str, session_id: str) -> bool:
    """Delete one saved chat session record."""
    with connect(data_dir) as conn:
        cur = conn.execute(
            "DELETE FROM chat_sessions WHERE agent = ? AND session_id = ?",
            (agent, session_id),
        )
    return cur.rowcount > 0
