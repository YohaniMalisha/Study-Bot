"""SQLite registry: document records (for idempotent ingestion) and API usage log.

Tables for quizzes, flashcards, notes cache and the reading list are added in later phases.
A new connection is opened per operation so the registry is safe to use from Streamlit threads.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from study_bot.models import DocumentMeta, ReadingListEntry, ReadingStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reading_list (
    entry_id       TEXT PRIMARY KEY,
    module         TEXT NOT NULL,
    title          TEXT NOT NULL,
    authors        TEXT,
    year           INTEGER,
    url            TEXT NOT NULL,
    pdf_url        TEXT,
    doi            TEXT,
    arxiv_id       TEXT,
    abstract       TEXT,
    provider       TEXT NOT NULL,
    citation_count INTEGER,
    status         TEXT NOT NULL DEFAULT 'to_read',
    notes          TEXT NOT NULL DEFAULT '',
    added_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reading_list_module ON reading_list(module);

CREATE TABLE IF NOT EXISTS notes_cache (
    key          TEXT PRIMARY KEY,
    content      TEXT NOT NULL,
    generated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quiz_sets (
    id          TEXT PRIMARY KEY,
    module      TEXT NOT NULL,
    week        INTEGER,
    questions   TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quiz_sets_module ON quiz_sets(module);

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_set_id  TEXT NOT NULL REFERENCES quiz_sets(id),
    question_idx INTEGER NOT NULL,
    topic        TEXT NOT NULL,
    verdict      TEXT NOT NULL,
    attempted_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_quiz ON quiz_attempts(quiz_set_id);

CREATE TABLE IF NOT EXISTS weak_topics (
    module        TEXT NOT NULL,
    topic         TEXT NOT NULL,
    wrong_count   INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    last_seen_at  TEXT NOT NULL,
    PRIMARY KEY (module, topic)
);

CREATE TABLE IF NOT EXISTS flashcard_sets (
    id          TEXT PRIMARY KEY,
    module      TEXT NOT NULL,
    week        INTEGER,
    cards       TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_flashcard_sets_module ON flashcard_sets(module);

CREATE TABLE IF NOT EXISTS flashcard_reviews (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    set_id        TEXT NOT NULL,
    card_index    INTEGER NOT NULL,
    module        TEXT NOT NULL,
    ease_factor   REAL NOT NULL DEFAULT 2.5,
    interval_days INTEGER NOT NULL DEFAULT 1,
    repetitions   INTEGER NOT NULL DEFAULT 0,
    due_date      TEXT NOT NULL,
    last_reviewed TEXT,
    UNIQUE(set_id, card_index)
);
CREATE INDEX IF NOT EXISTS idx_fc_reviews_due ON flashcard_reviews(due_date, module);

CREATE TABLE IF NOT EXISTS exams (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT NOT NULL DEFAULT '',
    module     TEXT NOT NULL,
    label      TEXT NOT NULL,
    exam_date  TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exams_user ON exams(user_id, exam_date);
"""  # noqa: E501 — appended before existing tables

_SCHEMA = _SCHEMA + """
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

    # Notes cache (summaries, exam notes)

    def get_notes(self, key: str) -> str | None:
        """Return cached notes for `key`, or None."""
        with self._connect() as conn:
            row = conn.execute("SELECT content FROM notes_cache WHERE key = ?", (key,)).fetchone()
        return row["content"] if row else None

    def set_notes(self, key: str, content: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO notes_cache (key, content, generated_at) VALUES (?,?,?)",
                (key, content, _now()),
            )

    # Quiz sets and attempts

    def save_quiz_set(self, quiz_set_id: str, module: str, week: int | None, questions_json: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO quiz_sets (id, module, week, questions, created_at)"
                " VALUES (?,?,?,?,?)",
                (quiz_set_id, module, week, questions_json, _now()),
            )

    def save_attempt(
        self, quiz_set_id: str, question_idx: int, module: str, topic: str, verdict: str
    ) -> None:
        wrong = 1 if verdict == "incorrect" else 0
        correct = 1 if verdict == "correct" else 0
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO quiz_attempts (quiz_set_id, question_idx, topic, verdict, attempted_at)"
                " VALUES (?,?,?,?,?)",
                (quiz_set_id, question_idx, topic, verdict, _now()),
            )
            conn.execute(
                "INSERT INTO weak_topics (module, topic, wrong_count, correct_count, last_seen_at)"
                " VALUES (?,?,?,?,?)"
                " ON CONFLICT(module, topic) DO UPDATE SET"
                "   wrong_count = wrong_count + excluded.wrong_count,"
                "   correct_count = correct_count + excluded.correct_count,"
                "   last_seen_at = excluded.last_seen_at",
                (module, topic, wrong, correct, _now()),
            )

    def list_quiz_history(self, module: str | None = None, limit: int = 20) -> list[dict]:
        """Return past quiz sets (newest first) with per-verdict attempt counts."""
        with self._connect() as conn:
            if module:
                sets = conn.execute(
                    "SELECT id, module, week, created_at, questions FROM quiz_sets"
                    " WHERE module = ? ORDER BY created_at DESC LIMIT ?",
                    (module, limit),
                ).fetchall()
            else:
                sets = conn.execute(
                    "SELECT id, module, week, created_at, questions FROM quiz_sets"
                    " ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()

            results = []
            for s in sets:
                row = dict(s)
                counts = conn.execute(
                    "SELECT verdict, COUNT(*) as n FROM quiz_attempts"
                    " WHERE quiz_set_id = ? GROUP BY verdict",
                    (row["id"],),
                ).fetchall()
                tally = {r["verdict"]: r["n"] for r in counts}
                row["correct"]   = tally.get("correct", 0)
                row["partial"]   = tally.get("partial", 0)
                row["incorrect"] = tally.get("incorrect", 0)
                row["total"]     = sum(tally.values())
                results.append(row)
        return results

    def get_quiz_attempts(self, quiz_set_id: str) -> list[dict]:
        """Return all graded attempts for a single quiz set."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT question_idx, topic, verdict FROM quiz_attempts"
                " WHERE quiz_set_id = ? ORDER BY question_idx",
                (quiz_set_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def weak_topics(self, module: str, limit: int = 5) -> list[dict]:
        """Topics with the most wrong answers for `module`."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT topic, wrong_count, correct_count FROM weak_topics"
                " WHERE module = ? AND wrong_count > 0"
                " ORDER BY wrong_count DESC LIMIT ?",
                (module, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # Flashcard sets

    def save_flashcard_set(self, set_id: str, module: str, week: int | None, cards_json: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO flashcard_sets (id, module, week, cards, created_at)"
                " VALUES (?,?,?,?,?)",
                (set_id, module, week, cards_json, _now()),
            )

    # Flashcard spaced repetition (SM-2)

    def get_flashcard_set(self, set_id: str) -> dict | None:
        """Return a flashcard set row, or None."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM flashcard_sets WHERE id = ?", (set_id,)).fetchone()
        return dict(row) if row else None

    def list_flashcard_sets(self, module: str) -> list[dict]:
        """All flashcard sets for a module, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM flashcard_sets WHERE module = ? ORDER BY created_at DESC",
                (module,),
            ).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _sm2(quality: int, ease: float, interval: int, reps: int) -> tuple[float, int, int]:
        """SuperMemo-2: quality 0=Again,2=Hard,4=Good,5=Easy → (ease, interval_days, reps)."""
        if quality < 3:
            return ease, 1, 0
        new_ease = max(1.3, ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
        if reps == 0:
            new_interval = 1
        elif reps == 1:
            new_interval = 6
        else:
            new_interval = max(1, round(interval * ease))
        return new_ease, new_interval, reps + 1

    def init_card_reviews(self, set_id: str, module: str, card_count: int) -> None:
        """Insert review rows for all cards in a set (due today) if they don't exist yet."""
        today = date.today().isoformat()
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO flashcard_reviews"
                " (set_id, card_index, module, ease_factor, interval_days, repetitions, due_date)"
                " VALUES (?,?,?,2.5,1,0,?)",
                [(set_id, i, module, today) for i in range(card_count)],
            )

    def record_review(self, set_id: str, card_index: int, quality: int) -> None:
        """Apply SM-2 to a card and update its next due date."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT ease_factor, interval_days, repetitions FROM flashcard_reviews"
                " WHERE set_id = ? AND card_index = ?",
                (set_id, card_index),
            ).fetchone()
        if not row:
            return
        ease, interval, reps = self._sm2(quality, row["ease_factor"], row["interval_days"], row["repetitions"])
        due = (date.today() + timedelta(days=interval)).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE flashcard_reviews SET ease_factor=?, interval_days=?, repetitions=?,"
                " due_date=?, last_reviewed=? WHERE set_id=? AND card_index=?",
                (ease, interval, reps, due, _now(), set_id, card_index),
            )

    def due_reviews(self, module: str | None = None) -> list[dict]:
        """Cards due today or overdue, sorted by due_date then set_id."""
        today = date.today().isoformat()
        with self._connect() as conn:
            if module:
                rows = conn.execute(
                    "SELECT set_id, card_index, module, due_date, interval_days, repetitions"
                    " FROM flashcard_reviews WHERE due_date <= ? AND module = ?"
                    " ORDER BY due_date, set_id, card_index",
                    (today, module),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT set_id, card_index, module, due_date, interval_days, repetitions"
                    " FROM flashcard_reviews WHERE due_date <= ?"
                    " ORDER BY due_date, set_id, card_index",
                    (today,),
                ).fetchall()
        return [dict(r) for r in rows]

    def due_count(self, module: str | None = None) -> int:
        """Number of cards due today or overdue."""
        today = date.today().isoformat()
        with self._connect() as conn:
            if module:
                row = conn.execute(
                    "SELECT COUNT(*) as n FROM flashcard_reviews WHERE due_date <= ? AND module = ?",
                    (today, module),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) as n FROM flashcard_reviews WHERE due_date <= ?",
                    (today,),
                ).fetchone()
        return row["n"]

    def review_history(self, module: str | None = None, days: int = 30) -> list[dict]:
        """Cards reviewed per day for the last `days` days."""
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        with self._connect() as conn:
            q = (
                "SELECT date(last_reviewed, 'localtime') AS day, COUNT(*) AS reviewed"
                " FROM flashcard_reviews WHERE last_reviewed IS NOT NULL AND last_reviewed >= ?"
            )
            params: tuple = (cutoff,)
            if module:
                q += " AND module = ?"
                params += (module,)
            q += " GROUP BY day ORDER BY day"
            rows = conn.execute(q, params).fetchall()
        return [dict(r) for r in rows]

    def quiz_score_chart(self, module: str | None = None, limit: int = 40) -> list[dict]:
        """Per-quiz score percentages for charting, oldest first."""
        with self._connect() as conn:
            q_base = "SELECT id, module, created_at FROM quiz_sets"
            params: tuple = ()
            if module:
                q_base += " WHERE module = ?"
                params = (module,)
            q_base += " ORDER BY created_at DESC LIMIT ?"
            params += (limit,)
            sets = conn.execute(q_base, params).fetchall()

            results = []
            for s in reversed(sets):
                row = conn.execute(
                    "SELECT"
                    "  COALESCE(SUM(verdict='correct'),0) AS correct,"
                    "  COALESCE(SUM(verdict='partial'),0) AS partial,"
                    "  COUNT(*) AS total"
                    " FROM quiz_attempts WHERE quiz_set_id = ?",
                    (s["id"],),
                ).fetchone()
                total = row["total"] or 0
                if total == 0:
                    continue
                score = row["correct"] + 0.5 * row["partial"]
                results.append({
                    "day": s["created_at"][:10],
                    "pct": round(score / total * 100),
                    "score": score,
                    "total": total,
                    "module": s["module"],
                })
        return results

    def study_streak(self, module: str | None = None) -> int:
        """Consecutive days (ending today) with any quiz attempt or flashcard review."""
        with self._connect() as conn:
            q_quiz = (
                "SELECT DISTINCT date(attempted_at, 'localtime') AS day FROM quiz_attempts"
                + (" JOIN quiz_sets ON quiz_sets.id = quiz_set_id WHERE quiz_sets.module = ?" if module else "")
            )
            q_fc = (
                "SELECT DISTINCT date(last_reviewed, 'localtime') AS day FROM flashcard_reviews"
                " WHERE last_reviewed IS NOT NULL"
                + (" AND module = ?" if module else "")
            )
            params = (module,) if module else ()
            days_quiz = {r["day"] for r in conn.execute(q_quiz, params).fetchall()}
            days_fc   = {r["day"] for r in conn.execute(q_fc, params).fetchall()}
        active_days = days_quiz | days_fc
        streak = 0
        check = date.today()
        while check.isoformat() in active_days:
            streak += 1
            check -= timedelta(days=1)
        return streak

    def has_activity_today(self, module: str | None = None) -> bool:
        """True if there is any quiz attempt or flashcard review recorded for today."""
        today = date.today().isoformat()
        with self._connect() as conn:
            q_quiz = (
                "SELECT 1 FROM quiz_attempts"
                + (
                    " JOIN quiz_sets ON quiz_sets.id = quiz_set_id"
                    " WHERE quiz_sets.module = ? AND date(attempted_at, 'localtime') = ?"
                    if module
                    else " WHERE date(attempted_at, 'localtime') = ?"
                )
                + " LIMIT 1"
            )
            q_fc = (
                "SELECT 1 FROM flashcard_reviews WHERE last_reviewed IS NOT NULL"
                + (" AND module = ? AND date(last_reviewed, 'localtime') = ?" if module else
                   " AND date(last_reviewed, 'localtime') = ?")
                + " LIMIT 1"
            )
            params = (module, today) if module else (today,)
            has_quiz = conn.execute(q_quiz, params).fetchone() is not None
            has_fc   = conn.execute(q_fc, params).fetchone() is not None
        return has_quiz or has_fc

    # Exam countdown

    def save_exam(self, user_id: str, module: str, label: str, exam_date: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO exams (user_id, module, label, exam_date, created_at) VALUES (?,?,?,?,?)",
                (user_id, module, label, exam_date, _now()),
            )
        return cur.lastrowid  # type: ignore[return-value]

    def list_exams(self, user_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM exams WHERE user_id = ? ORDER BY exam_date",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_exam(self, exam_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM exams WHERE id = ?", (exam_id,))

    # Reading list

    def add_reading_list_entry(self, entry: ReadingListEntry) -> None:
        """Insert a new reading list entry (idempotent on entry_id)."""
        data = entry.model_dump(mode="json")
        cols = ", ".join(data)
        placeholders = ", ".join(f":{k}" for k in data)
        with self._connect() as conn:
            conn.execute(
                f"INSERT OR IGNORE INTO reading_list ({cols}) VALUES ({placeholders})", data
            )

    def list_reading_list(self, module: str | None = None) -> list[ReadingListEntry]:
        """All entries, optionally for one module, ordered by status then added_at."""
        q = "SELECT * FROM reading_list"
        params: tuple = ()
        if module:
            q += " WHERE module = ?"
            params = (module,)
        q += " ORDER BY module, status, added_at DESC"
        with self._connect() as conn:
            rows = conn.execute(q, params).fetchall()
        return [ReadingListEntry.model_validate(dict(r)) for r in rows]

    def update_reading_list_status(self, entry_id: str, status: ReadingStatus) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE reading_list SET status = ? WHERE entry_id = ?",
                (status.value, entry_id),
            )

    def update_reading_list_notes(self, entry_id: str, notes: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE reading_list SET notes = ? WHERE entry_id = ?",
                (notes, entry_id),
            )

    def remove_reading_list_entry(self, entry_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM reading_list WHERE entry_id = ?", (entry_id,))
