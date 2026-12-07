import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row

DB_PATH = Path(__file__).resolve().parent.parent / "study_partner.db"


def get_database_url() -> str:
    return (os.getenv("DATABASE_URL") or "").strip()


def is_postgres() -> bool:
    url = get_database_url()
    return url.startswith("postgres://") or url.startswith("postgresql://")


def adapt_sql(query: str) -> str:
    if not is_postgres():
        return query
    sql = query.replace("?", "%s")
    sql = sql.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
    sql = sql.replace("INSERT OR IGNORE INTO", "INSERT INTO")
    return sql


class CompatCursor:
    def __init__(self, cursor: Any, postgres: bool):
        self._cursor = cursor
        self._postgres = postgres
        self.lastrowid = getattr(cursor, "lastrowid", None)
        self.rowcount = getattr(cursor, "rowcount", -1)

    def fetchone(self) -> dict[str, Any] | None:
        row = self._cursor.fetchone()
        if row is None:
            return None
        return dict(row) if isinstance(row, dict) or hasattr(row, "keys") else row

    def fetchall(self) -> list[dict[str, Any]]:
        rows = self._cursor.fetchall()
        return [dict(r) if isinstance(r, dict) or hasattr(r, "keys") else r for r in rows]


class CompatConnection:
    def __init__(self, conn: Any, postgres: bool):
        self._conn = conn
        self._postgres = postgres

    def execute(self, query: str, params: tuple[Any, ...] | list[Any] = ()) -> CompatCursor:
        sql = adapt_sql(query)
        upper_sql = sql.lstrip().upper()
        is_insert = upper_sql.startswith("INSERT INTO") and "ON CONFLICT" not in upper_sql and "RETURNING" not in upper_sql

        if self._postgres and is_insert:
            sql_with_id = f"{sql.rstrip().rstrip(';')} RETURNING id"
            cur = self._conn.execute(sql_with_id, params)
            compat = CompatCursor(cur, self._postgres)
            returned = cur.fetchone()
            if returned:
                compat.lastrowid = returned["id"] if isinstance(returned, dict) else returned[0]
            return compat

        cur = self._conn.execute(sql, params)
        return CompatCursor(cur, self._postgres)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


@contextmanager
def get_connection() -> Iterator[CompatConnection]:
    if is_postgres():
        conn = psycopg.connect(get_database_url(), row_factory=dict_row)
        compat = CompatConnection(conn, postgres=True)
        try:
            yield compat
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        compat = CompatConnection(conn, postgres=False)
        try:
            yield compat
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db() -> None:
    id_col = "SERIAL PRIMARY KEY" if is_postgres() else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with get_connection() as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS subjects (
                id {id_col},
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                semester TEXT NOT NULL DEFAULT '2nd Sem AY 2026-2027',
                subject_type TEXT NOT NULL DEFAULT 'law',
                focus_notes TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS study_materials (
                id {id_col},
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                content TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS flashcards (
                id {id_col},
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                front TEXT NOT NULL,
                back TEXT NOT NULL,
                topic_tag TEXT NOT NULL DEFAULT 'General',
                times_reviewed INTEGER NOT NULL DEFAULT 0,
                needs_review INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS mistake_logs (
                id {id_col},
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                question TEXT NOT NULL,
                user_answer TEXT NOT NULL,
                missing_concept TEXT NOT NULL DEFAULT '',
                coaching_feedback TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS saved_quizzes (
                id {id_col},
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                topic TEXT NOT NULL,
                questions_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS study_tasks (
                id {id_col},
                subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                activity_type TEXT NOT NULL DEFAULT 'reading',
                due_at TEXT NOT NULL,
                est_minutes INTEGER DEFAULT 30,
                is_done INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )