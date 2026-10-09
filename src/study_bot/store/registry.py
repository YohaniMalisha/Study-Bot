"""SQLite registry: document records (for idempotent ingestion) and API usage log.

Tables for quizzes, flashcards, notes cache and the reading list are added in later phases.
A new connection is opened per operation so the registry is safe to use from Streamlit threads.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from study_bot.models import DocumentMeta

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id       TEXT PRIMARY KEY,
    source_file  TEXT NOT NULL UNIQUE,
    module       TEXT NOT NULL,
    week         INTEGER,
    doc_type     TEXT NOT NULL,
    file_hash    TEXT NOT NULL,
    source_url   TEXT,
    authors      TEXT,
    year         INTEGER,
    chunk_count  INTEGER NOT NULL,
    ingested_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_module ON documents(module);

CREATE TABLE IF NOT EXISTS api_usage (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp     TEXT NOT NULL,
    model         TEXT NOT NULL,
    task          TEXT NOT NULL,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_api_usage_timestamp ON api_usage(timestamp);
"""


class DocumentRecord(DocumentMeta):
    """A registered document."""

    chunk_count: int
    ingested_at: str


class UsageSummary(BaseModel):
    """API usage totals for a period."""

    requests: int
    input_tokens: int
    output_tokens: int
    rate_limited: int  # requests that got a 429


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Registry:
    """Thin wrapper around the SQLite database."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # Documents

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        """Return the record for `doc_id`, if registered."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
        return DocumentRecord.model_validate(dict(row)) if row else None

    def upsert_document(self, doc: DocumentMeta, chunk_count: int) -> None:
        """Insert or replace a document record."""
        data = {**doc.model_dump(mode="json"), "chunk_count": chunk_count, "ingested_at": _now()}
        columns = ", ".join(data)
        placeholders = ", ".join(f":{k}" for k in data)
        with self._connect() as conn:
            conn.execute(
                f"INSERT OR REPLACE INTO documents ({columns}) VALUES ({placeholders})", data
            )

    def list_documents(self, module: str | None = None) -> list[DocumentRecord]:
        """All documents, optionally for one module, ordered by module/week/file."""
        query = "SELECT * FROM documents"
        params: tuple = ()
        if module:
            query += " WHERE module = ?"
            params = (module,)
        query += " ORDER BY module, week, source_file"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [DocumentRecord.model_validate(dict(r)) for r in rows]

    def list_modules(self) -> list[str]:
        """Distinct module slugs."""
        with self._connect() as conn:
            rows = conn.execute("SELECT DISTINCT module FROM documents ORDER BY module").fetchall()
        return [r["module"] for r in rows]

    def delete_document(self, doc_id: str) -> bool:
        """Delete a record; returns True if it existed."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        return cur.rowcount > 0

    # API usage

    def log_usage(
        self, model: str, task: str, input_tokens: int, output_tokens: int, status: str
    ) -> None:
        """Record one LLM API request."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO api_usage"
                " (timestamp, model, task, input_tokens, output_tokens, status)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (_now(), model, task, input_tokens, output_tokens, status),
            )

    def usage_today(self) -> UsageSummary:
        """Totals for the current local calendar day."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS requests,"
                " COALESCE(SUM(input_tokens), 0) AS input_tokens,"
                " COALESCE(SUM(output_tokens), 0) AS output_tokens,"
                " COALESCE(SUM(status = 'rate_limited'), 0) AS rate_limited"
                " FROM api_usage"
                " WHERE date(timestamp, 'localtime') = date('now', 'localtime')"
            ).fetchone()
        return UsageSummary.model_validate(dict(row))

    def usage_by_day(self, days: int = 7) -> list[dict]:
        """Per-day, per-model request counts for the last `days` days."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT date(timestamp, 'localtime') AS day, model, COUNT(*) AS requests,"
                " SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens"
                " FROM api_usage"
                " WHERE date(timestamp, 'localtime') >= date('now', 'localtime', ?)"
                " GROUP BY day, model ORDER BY day DESC, model",
                (f"-{days - 1} days",),
            ).fetchall()
        return [dict(r) for r in rows]
