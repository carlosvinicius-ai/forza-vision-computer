"""Centralized SQLite connection, transaction, and schema versioning manager."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from src.persistence.schema import MIGRATIONS


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class DatabaseManager:
    """Manages SQLite connections, transactions, pragmas, and schema migrations."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._is_memory = self.db_path == ":memory:" or self.db_path.startswith("file::memory:")
        self._memory_conn: sqlite3.Connection | None = None

        if not self._is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    def _configure_connection(self, conn: sqlite3.Connection) -> sqlite3.Connection:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode = WAL")
        return conn

    def connect(self) -> sqlite3.Connection:
        """Open (or reuse for :memory:) a configured SQLite connection."""
        if self._is_memory:
            if self._memory_conn is None:
                self._memory_conn = self._configure_connection(sqlite3.connect(self.db_path))
            return self._memory_conn

        conn = sqlite3.connect(self.db_path)
        return self._configure_connection(conn)

    def close(self) -> None:
        """Close persistent in-memory connection if open."""
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection inside an explicit transaction with rollback on error."""
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if not self._is_memory:
                conn.close()

    def initialize(self) -> int:
        """Apply all pending schema migrations and return the current schema version."""
        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL,
                    description TEXT NOT NULL
                )
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied_versions = {row["version"] for row in rows}

            for version in sorted(MIGRATIONS.keys()):
                if version in applied_versions:
                    continue
                description, statements = MIGRATIONS[version]
                for stmt in statements:
                    conn.execute(stmt)
                conn.execute(
                    """
                    INSERT INTO schema_migrations (version, applied_at, description)
                    VALUES (?, ?, ?)
                    """,
                    (version, utc_now_iso(), description),
                )

            row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
            return int(row["v"])

    def get_schema_version(self) -> int:
        """Return the highest applied schema version, or 0 if uninitialized."""
        with self.transaction() as conn:
            table_exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
            ).fetchone()
            if not table_exists:
                return 0
            row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
            return int(row["v"])

    def check_integrity(self) -> dict[str, object]:
        """Run SQLite integrity_check and foreign_key_check."""
        with self.transaction() as conn:
            integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
            integrity_messages = [row[0] for row in integrity_rows]
            fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
            fk_violations = [dict(row) for row in fk_rows]
            return {
                "ok": integrity_messages == ["ok"] and len(fk_violations) == 0,
                "integrity_messages": integrity_messages,
                "foreign_key_violations": fk_violations,
            }
