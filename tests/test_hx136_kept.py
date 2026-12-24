"""HX-136: while Huo serves, its connections are used again. Each one comes back as it left, or it does not come back."""

from __future__ import annotations

import sqlite3
import threading

import pytest

from baton import db


@pytest.fixture
def opened(monkeypatch):
    count, real = [], sqlite3.connect

    def counted(*args, **how):
        conn = real(*args, **how)
        count.append(conn)
        return conn
    monkeypatch.setattr(db.sqlite3, "connect", counted)
    return count


def _closed(conn) -> bool:
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False


def test_a_question_does_not_open_the_file_again(tmp_path, opened):
    with db.held_open(tmp_path):
        opened.clear()
        for value in "abc":
            db.set_meta_value(tmp_path, "one", value)
            assert db.meta_value(tmp_path, "one") == value
        assert len(opened) == 1
        with db.connect(tmp_path) as first, db.connect(tmp_path) as second:      # one inside another: two of them
            assert first is not second and len(opened) == 2
        with db.connect(tmp_path) as conn:
            assert conn.execute("SELECT value FROM meta WHERE key='one'").fetchone()["value"] == "c"
            assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert all(map(_closed, opened)) and not db._shelves
    db.db_path(tmp_path).unlink()                           # Windows would refuse if one were open


def test_outside_of_that_each_one_is_closed(tmp_path, opened):
    db.set_meta_value(tmp_path, "one", "1")
    opened.clear()                                          # the first one may have made the tables
    db.set_meta_value(tmp_path, "one", "2")
    assert db.meta_value(tmp_path, "one") == "2" and len(opened) == 2 and all(map(_closed, opened))


def test_a_query_left_half_way_does_not_keep_the_old_answer(tmp_path):
    with db.held_open(tmp_path):
        for at in range(300):
            db.set_meta_value(tmp_path, f"k{at}", "old")
        with db.connect(tmp_path) as conn:
            half = conn.execute("SELECT value FROM meta WHERE key LIKE 'k%'")
            assert half.fetchone()["value"] == "old"
        other = sqlite3.connect(db.db_path(tmp_path))       # another process
        with other:
            other.execute("UPDATE meta SET value = 'new'")
        other.close()
        assert db.meta_value(tmp_path, "k299") == "new"
        db.set_meta_value(tmp_path, "k299", "newer")        # with the old view this would be "database is locked"
        with pytest.raises(sqlite3.ProgrammingError):
            half.fetchone()


def test_what_ends_badly_is_undone_and_not_used_again(tmp_path, opened):
    with db.held_open(tmp_path):
        db.set_meta_value(tmp_path, "one", "1")
        with pytest.raises(RuntimeError), db.connect(tmp_path) as conn:
            conn.execute("UPDATE meta SET value = '2' WHERE key = 'one'")
            raise RuntimeError("no")
        assert _closed(conn) and db.meta_value(tmp_path, "one") == "1"


@pytest.mark.parametrize("change", [
    lambda conn: conn.create_function("mine", 0, lambda: 1),
    lambda conn: conn.execute("CREATE TEMP TABLE hits AS SELECT 1 AS n"),
    lambda conn: conn.cursor().execute("create temporary table hits as select 1 as n"),
    lambda conn: conn.execute("PRAGMA foreign_keys = OFF"),
    lambda conn: setattr(conn, "row_factory", None),
    lambda conn: (conn.commit(), setattr(conn, "isolation_level", None)),
])
def test_one_that_was_changed_is_not_for_anybody_else(tmp_path, change):
    with db.held_open(tmp_path):
        for _ in range(2):                                  # twice: the second would find the table of the first
            with db.connect(tmp_path) as conn:
                change(conn)
            assert _closed(conn)


def test_another_file_with_the_same_name_is_another_database(tmp_path, monkeypatch):
    with db.held_open(tmp_path):
        db.set_meta_value(tmp_path, "one", "1")
        with db.connect(tmp_path) as before:
            pass
        real = db._file_key
        monkeypatch.setattr(db, "_file_key", lambda path: (0, 7) if path.name == db.DB_NAME else real(path))
        with db.connect(tmp_path) as after:
            assert after is not before
        assert _closed(before)


def test_many_at_once_lose_nothing_and_few_stay(tmp_path, opened):
    db.set_meta_value(tmp_path, "sum", "0")
    failed = []

    def add():
        try:
            for _ in range(20):
                with db.connect(tmp_path) as conn:
                    conn.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'sum'")
        except sqlite3.Error as exc:
            failed.append(exc)
    with db.held_open(tmp_path):
        threads = [threading.Thread(target=add) for _ in range(12)]
        [one.start() for one in threads]
        [one.join(60) for one in threads]
        assert not failed and db.meta_value(tmp_path, "sum") == "240"
        assert len(db._shelves[db._resolved_db_path(tmp_path)]._idle) <= db.KEPT_CONNECTIONS
    assert all(map(_closed, opened))
