"""PostgreSQL-backed registry — same interface as Registry, scoped per user_id."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta

import psycopg2
import psycopg2.extras

from pydantic import BaseModel

from study_bot.models import DocumentMeta, ReadingListEntry, ReadingStatus
from study_bot.store.registry import DocumentRecord, UsageSummary

# ── Schema ────────────────────────────────────────────────────────────────────
# Every table has a uid (user_id) column so all users share one schema.

_TABLES = [
    """CREATE TABLE IF NOT EXISTS pg_documents (
        doc_id       TEXT NOT NULL,
        uid          TEXT NOT NULL DEFAULT '',
        source_file  TEXT NOT NULL,
        module       TEXT NOT NULL,
        week         INTEGER,
        doc_type     TEXT NOT NULL,
        file_hash    TEXT NOT NULL,
        source_url   TEXT,
        authors      TEXT,
        year         INTEGER,
        chunk_count  INTEGER NOT NULL,
        ingested_at  TEXT NOT NULL,
        PRIMARY KEY (doc_id, uid),
        UNIQUE (source_file, uid)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_docs_module ON pg_documents(uid, module)",

    """CREATE TABLE IF NOT EXISTS pg_api_usage (
        id            BIGSERIAL PRIMARY KEY,
        uid           TEXT NOT NULL DEFAULT '',
        timestamp     TEXT NOT NULL,
        model         TEXT NOT NULL,
        task          TEXT NOT NULL,
        input_tokens  INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        status        TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_usage_ts ON pg_api_usage(uid, timestamp)",

    """CREATE TABLE IF NOT EXISTS pg_notes_cache (
        key          TEXT NOT NULL,
        uid          TEXT NOT NULL DEFAULT '',
        content      TEXT NOT NULL,
        generated_at TEXT NOT NULL,
        PRIMARY KEY (key, uid)
    )""",

    """CREATE TABLE IF NOT EXISTS pg_quiz_sets (
        id          TEXT NOT NULL,
        uid         TEXT NOT NULL DEFAULT '',
        module      TEXT NOT NULL,
        week        INTEGER,
        questions   TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        PRIMARY KEY (id, uid)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_quiz_sets_module ON pg_quiz_sets(uid, module)",

    """CREATE TABLE IF NOT EXISTS pg_quiz_attempts (
        id           BIGSERIAL PRIMARY KEY,
        uid          TEXT NOT NULL DEFAULT '',
        quiz_set_id  TEXT NOT NULL,
        question_idx INTEGER NOT NULL,
        topic        TEXT NOT NULL,
        verdict      TEXT NOT NULL,
        attempted_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_attempts_quiz ON pg_quiz_attempts(uid, quiz_set_id)",

    """CREATE TABLE IF NOT EXISTS pg_weak_topics (
        uid           TEXT NOT NULL DEFAULT '',
        module        TEXT NOT NULL,
        topic         TEXT NOT NULL,
        wrong_count   INTEGER NOT NULL DEFAULT 0,
        correct_count INTEGER NOT NULL DEFAULT 0,
        last_seen_at  TEXT NOT NULL,
        PRIMARY KEY (uid, module, topic)
    )""",

    """CREATE TABLE IF NOT EXISTS pg_flashcard_sets (
        id          TEXT NOT NULL,
        uid         TEXT NOT NULL DEFAULT '',
        module      TEXT NOT NULL,
        week        INTEGER,
        cards       TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        PRIMARY KEY (id, uid)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_fc_sets_module ON pg_flashcard_sets(uid, module)",

    """CREATE TABLE IF NOT EXISTS pg_flashcard_reviews (
        id            BIGSERIAL PRIMARY KEY,
        uid           TEXT NOT NULL DEFAULT '',
        set_id        TEXT NOT NULL,
        card_index    INTEGER NOT NULL,
        module        TEXT NOT NULL,
        ease_factor   REAL NOT NULL DEFAULT 2.5,
        interval_days INTEGER NOT NULL DEFAULT 1,
        repetitions   INTEGER NOT NULL DEFAULT 0,
        due_date      TEXT NOT NULL,
        last_reviewed TEXT,
        UNIQUE(uid, set_id, card_index)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_fc_due ON pg_flashcard_reviews(uid, due_date, module)",

    """CREATE TABLE IF NOT EXISTS pg_exams (
        id         BIGSERIAL PRIMARY KEY,
        uid        TEXT NOT NULL DEFAULT '',
        module     TEXT NOT NULL,
        label      TEXT NOT NULL,
        exam_date  TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_exams ON pg_exams(uid, exam_date)",

    """CREATE TABLE IF NOT EXISTS pg_reading_list (
        entry_id       TEXT NOT NULL,
        uid            TEXT NOT NULL DEFAULT '',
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
        added_at       TEXT NOT NULL,
        PRIMARY KEY (entry_id, uid)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_rl_module ON pg_reading_list(uid, module)",

    """CREATE TABLE IF NOT EXISTS pg_chats (
        id          TEXT NOT NULL,
        uid         TEXT NOT NULL DEFAULT '',
        title       TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL,
        PRIMARY KEY (id, uid)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_chats_updated ON pg_chats(uid, updated_at)",

    """CREATE TABLE IF NOT EXISTS pg_chat_messages (
        id          BIGSERIAL PRIMARY KEY,
        uid         TEXT NOT NULL DEFAULT '',
        chat_id     TEXT NOT NULL,
        role        TEXT NOT NULL,
        content     TEXT NOT NULL,
        display     TEXT NOT NULL,
        extras      TEXT NOT NULL DEFAULT '{}',
        created_at  TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pg_chat_msg ON pg_chat_messages(uid, chat_id, id)",
]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class PgRegistry:
    """PostgreSQL registry scoped to one user (uid)."""

    def __init__(self, database_url: str, user_id: str = "") -> None:
        self._url = database_url
        self._uid = user_id
        self._init()

    @contextmanager
    def _connect(self) -> Iterator[psycopg2.extensions.connection]:
        conn = psycopg2.connect(self._url)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                for stmt in _TABLES:
                    cur.execute(stmt)

    def _cur(self, conn: psycopg2.extensions.connection):
        return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # ── Documents ─────────────────────────────────────────────────────────────

    def get_document(self, doc_id: str) -> DocumentRecord | None:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT * FROM pg_documents WHERE doc_id = %s AND uid = %s",
                    (doc_id, self._uid),
                )
                row = cur.fetchone()
        return DocumentRecord.model_validate(dict(row)) if row else None

    def upsert_document(self, doc: DocumentMeta, chunk_count: int) -> None:
        data = {**doc.model_dump(mode="json"), "chunk_count": chunk_count, "ingested_at": _now(), "uid": self._uid}
        cols = ", ".join(data)
        placeholders = ", ".join(f"%({k})s" for k in data)
        updates = ", ".join(
            f"{k} = EXCLUDED.{k}"
            for k in data
            if k not in ("doc_id", "uid")
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO pg_documents ({cols}) VALUES ({placeholders})"
                    f" ON CONFLICT (doc_id, uid) DO UPDATE SET {updates}",
                    data,
                )

    def list_documents(self, module: str | None = None) -> list[DocumentRecord]:
        q = "SELECT * FROM pg_documents WHERE uid = %s"
        params: list = [self._uid]
        if module:
            q += " AND module = %s"
            params.append(module)
        q += " ORDER BY module, week, source_file"
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                rows = cur.fetchall()
        return [DocumentRecord.model_validate(dict(r)) for r in rows]

    def list_modules(self) -> list[str]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT DISTINCT module FROM pg_documents WHERE uid = %s ORDER BY module",
                    (self._uid,),
                )
                return [r["module"] for r in cur.fetchall()]

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM pg_documents WHERE doc_id = %s AND uid = %s",
                    (doc_id, self._uid),
                )
                return cur.rowcount > 0

    # ── API usage ─────────────────────────────────────────────────────────────

    def log_usage(
        self, model: str, task: str, input_tokens: int, output_tokens: int, status: str
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_api_usage"
                    " (uid, timestamp, model, task, input_tokens, output_tokens, status)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (self._uid, _now(), model, task, input_tokens, output_tokens, status),
                )

    def usage_today(self) -> UsageSummary:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT COUNT(*) AS requests,"
                    " COALESCE(SUM(input_tokens), 0) AS input_tokens,"
                    " COALESCE(SUM(output_tokens), 0) AS output_tokens,"
                    " COALESCE(SUM(CASE WHEN status = 'rate_limited' THEN 1 ELSE 0 END), 0) AS rate_limited"
                    " FROM pg_api_usage"
                    " WHERE uid = %s AND timestamp::date = CURRENT_DATE",
                    (self._uid,),
                )
                row = cur.fetchone()
        return UsageSummary.model_validate(dict(row))

    def usage_by_day(self, days: int = 7) -> list[dict]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT timestamp::date AS day, model, COUNT(*) AS requests,"
                    " SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens"
                    " FROM pg_api_usage"
                    " WHERE uid = %s AND timestamp::date >= CURRENT_DATE - %s::int"
                    " GROUP BY day, model ORDER BY day DESC, model",
                    (self._uid, days - 1),
                )
                return [dict(r) for r in cur.fetchall()]

    # ── Notes cache ───────────────────────────────────────────────────────────

    def get_notes(self, key: str) -> str | None:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT content FROM pg_notes_cache WHERE key = %s AND uid = %s",
                    (key, self._uid),
                )
                row = cur.fetchone()
        return row["content"] if row else None

    def set_notes(self, key: str, content: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_notes_cache (key, uid, content, generated_at) VALUES (%s, %s, %s, %s)"
                    " ON CONFLICT (key, uid) DO UPDATE SET content = EXCLUDED.content, generated_at = EXCLUDED.generated_at",
                    (key, self._uid, content, _now()),
                )

    # ── Quiz sets ─────────────────────────────────────────────────────────────

    def save_quiz_set(self, quiz_set_id: str, module: str, week: int | None, questions_json: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_quiz_sets (id, uid, module, week, questions, created_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (id, uid) DO UPDATE SET questions = EXCLUDED.questions",
                    (quiz_set_id, self._uid, module, week, questions_json, _now()),
                )

    def save_attempt(
        self, quiz_set_id: str, question_idx: int, module: str, topic: str, verdict: str
    ) -> None:
        wrong = 1 if verdict == "incorrect" else 0
        correct = 1 if verdict == "correct" else 0
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_quiz_attempts"
                    " (uid, quiz_set_id, question_idx, topic, verdict, attempted_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s)",
                    (self._uid, quiz_set_id, question_idx, topic, verdict, _now()),
                )
                cur.execute(
                    "INSERT INTO pg_weak_topics (uid, module, topic, wrong_count, correct_count, last_seen_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (uid, module, topic) DO UPDATE SET"
                    "   wrong_count = pg_weak_topics.wrong_count + EXCLUDED.wrong_count,"
                    "   correct_count = pg_weak_topics.correct_count + EXCLUDED.correct_count,"
                    "   last_seen_at = EXCLUDED.last_seen_at",
                    (self._uid, module, topic, wrong, correct, _now()),
                )

    def list_quiz_history(self, module: str | None = None, limit: int = 20) -> list[dict]:
        q = "SELECT id, module, week, created_at, questions FROM pg_quiz_sets WHERE uid = %s"
        params: list = [self._uid]
        if module:
            q += " AND module = %s"
            params.append(module)
        q += " ORDER BY created_at DESC LIMIT %s"
        params.append(limit)
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                sets = cur.fetchall()
                results = []
                for s in sets:
                    row = dict(s)
                    cur.execute(
                        "SELECT verdict, COUNT(*) AS n FROM pg_quiz_attempts"
                        " WHERE uid = %s AND quiz_set_id = %s GROUP BY verdict",
                        (self._uid, row["id"]),
                    )
                    tally = {r["verdict"]: r["n"] for r in cur.fetchall()}
                    row["correct"] = tally.get("correct", 0)
                    row["partial"] = tally.get("partial", 0)
                    row["incorrect"] = tally.get("incorrect", 0)
                    row["total"] = sum(tally.values())
                    results.append(row)
        return results

    def get_quiz_attempts(self, quiz_set_id: str) -> list[dict]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT question_idx, topic, verdict FROM pg_quiz_attempts"
                    " WHERE uid = %s AND quiz_set_id = %s ORDER BY question_idx",
                    (self._uid, quiz_set_id),
                )
                return [dict(r) for r in cur.fetchall()]

    def weak_topics(self, module: str, limit: int = 5) -> list[dict]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT topic, wrong_count, correct_count FROM pg_weak_topics"
                    " WHERE uid = %s AND module = %s AND wrong_count > 0"
                    " ORDER BY wrong_count DESC LIMIT %s",
                    (self._uid, module, limit),
                )
                return [dict(r) for r in cur.fetchall()]

    # ── Flashcard sets ────────────────────────────────────────────────────────

    def save_flashcard_set(self, set_id: str, module: str, week: int | None, cards_json: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_flashcard_sets (id, uid, module, week, cards, created_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (id, uid) DO UPDATE SET cards = EXCLUDED.cards",
                    (set_id, self._uid, module, week, cards_json, _now()),
                )

    def get_flashcard_set(self, set_id: str) -> dict | None:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT * FROM pg_flashcard_sets WHERE id = %s AND uid = %s",
                    (set_id, self._uid),
                )
                row = cur.fetchone()
        return dict(row) if row else None

    def list_flashcard_sets(self, module: str) -> list[dict]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT * FROM pg_flashcard_sets WHERE uid = %s AND module = %s"
                    " ORDER BY created_at DESC",
                    (self._uid, module),
                )
                return [dict(r) for r in cur.fetchall()]

    # ── Spaced repetition ─────────────────────────────────────────────────────

    @staticmethod
    def _sm2(quality: int, ease: float, interval: int, reps: int) -> tuple[float, int, int]:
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
        today = date.today().isoformat()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO pg_flashcard_reviews"
                    " (uid, set_id, card_index, module, ease_factor, interval_days, repetitions, due_date)"
                    " VALUES (%s, %s, %s, %s, 2.5, 1, 0, %s)"
                    " ON CONFLICT (uid, set_id, card_index) DO NOTHING",
                    [(self._uid, set_id, i, module, today) for i in range(card_count)],
                )

    def record_review(self, set_id: str, card_index: int, quality: int) -> None:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT ease_factor, interval_days, repetitions FROM pg_flashcard_reviews"
                    " WHERE uid = %s AND set_id = %s AND card_index = %s",
                    (self._uid, set_id, card_index),
                )
                row = cur.fetchone()
            if not row:
                return
            ease, interval, reps = self._sm2(quality, row["ease_factor"], row["interval_days"], row["repetitions"])
            due = (date.today() + timedelta(days=interval)).isoformat()
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE pg_flashcard_reviews SET ease_factor=%s, interval_days=%s, repetitions=%s,"
                    " due_date=%s, last_reviewed=%s WHERE uid=%s AND set_id=%s AND card_index=%s",
                    (ease, interval, reps, due, _now(), self._uid, set_id, card_index),
                )

    def due_reviews(self, module: str | None = None) -> list[dict]:
        today = date.today().isoformat()
        q = ("SELECT set_id, card_index, module, due_date, interval_days, repetitions"
             " FROM pg_flashcard_reviews WHERE uid = %s AND due_date <= %s")
        params: list = [self._uid, today]
        if module:
            q += " AND module = %s"
            params.append(module)
        q += " ORDER BY due_date, set_id, card_index"
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                return [dict(r) for r in cur.fetchall()]

    def due_count(self, module: str | None = None) -> int:
        today = date.today().isoformat()
        q = "SELECT COUNT(*) AS n FROM pg_flashcard_reviews WHERE uid = %s AND due_date <= %s"
        params: list = [self._uid, today]
        if module:
            q += " AND module = %s"
            params.append(module)
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                return cur.fetchone()["n"]

    def review_history(self, module: str | None = None, days: int = 30) -> list[dict]:
        cutoff = (date.today() - timedelta(days=days)).isoformat()
        q = ("SELECT last_reviewed::date AS day, COUNT(*) AS reviewed"
             " FROM pg_flashcard_reviews"
             " WHERE uid = %s AND last_reviewed IS NOT NULL AND last_reviewed >= %s")
        params: list = [self._uid, cutoff]
        if module:
            q += " AND module = %s"
            params.append(module)
        q += " GROUP BY day ORDER BY day"
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                return [dict(r) for r in cur.fetchall()]

    def quiz_score_chart(self, module: str | None = None, limit: int = 40) -> list[dict]:
        q = "SELECT id, module, created_at FROM pg_quiz_sets WHERE uid = %s"
        params: list = [self._uid]
        if module:
            q += " AND module = %s"
            params.append(module)
        q += " ORDER BY created_at DESC LIMIT %s"
        params.append(limit)
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                sets = list(reversed(cur.fetchall()))
                results = []
                for s in sets:
                    cur.execute(
                        "SELECT"
                        " COALESCE(SUM(CASE WHEN verdict='correct' THEN 1 ELSE 0 END), 0) AS correct,"
                        " COALESCE(SUM(CASE WHEN verdict='partial' THEN 1 ELSE 0 END), 0) AS partial,"
                        " COUNT(*) AS total"
                        " FROM pg_quiz_attempts WHERE uid = %s AND quiz_set_id = %s",
                        (self._uid, s["id"]),
                    )
                    r = cur.fetchone()
                    total = r["total"] or 0
                    if total == 0:
                        continue
                    score = r["correct"] + 0.5 * r["partial"]
                    results.append({
                        "day": s["created_at"][:10],
                        "pct": round(score / total * 100),
                        "score": score,
                        "total": total,
                        "module": s["module"],
                    })
        return results

    def study_streak(self, module: str | None = None) -> int:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                q_quiz = ("SELECT DISTINCT attempted_at::date AS day FROM pg_quiz_attempts"
                          " JOIN pg_quiz_sets ON pg_quiz_sets.id = pg_quiz_attempts.quiz_set_id"
                          "  AND pg_quiz_sets.uid = pg_quiz_attempts.uid"
                          " WHERE pg_quiz_attempts.uid = %s")
                q_fc = ("SELECT DISTINCT last_reviewed::date AS day FROM pg_flashcard_reviews"
                        " WHERE uid = %s AND last_reviewed IS NOT NULL")
                params: list = [self._uid]
                if module:
                    q_quiz += " AND pg_quiz_sets.module = %s"
                    q_fc += " AND module = %s"
                    params.append(module)
                cur.execute(q_quiz, params)
                days_quiz = {r["day"] for r in cur.fetchall()}
                cur.execute(q_fc, params)
                days_fc = {r["day"] for r in cur.fetchall()}
        active_days = days_quiz | days_fc
        streak = 0
        check = date.today()
        while check in active_days:
            streak += 1
            check -= timedelta(days=1)
        return streak

    def has_activity_today(self, module: str | None = None) -> bool:
        today = date.today()
        with self._connect() as conn:
            with self._cur(conn) as cur:
                q_quiz = ("SELECT 1 FROM pg_quiz_attempts"
                          " JOIN pg_quiz_sets ON pg_quiz_sets.id = pg_quiz_attempts.quiz_set_id"
                          "  AND pg_quiz_sets.uid = pg_quiz_attempts.uid"
                          " WHERE pg_quiz_attempts.uid = %s AND pg_quiz_attempts.attempted_at::date = %s")
                q_fc = ("SELECT 1 FROM pg_flashcard_reviews"
                        " WHERE uid = %s AND last_reviewed IS NOT NULL AND last_reviewed::date = %s")
                params: list = [self._uid, today]
                if module:
                    q_quiz += " AND pg_quiz_sets.module = %s"
                    q_fc += " AND module = %s"
                    params = [self._uid, today, module]
                cur.execute(q_quiz + " LIMIT 1", params)
                has_quiz = cur.fetchone() is not None
                cur.execute(q_fc + " LIMIT 1", params)
                has_fc = cur.fetchone() is not None
        return has_quiz or has_fc

    # ── Exam countdown ────────────────────────────────────────────────────────

    def save_exam(self, user_id: str, module: str, label: str, exam_date: str) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_exams (uid, module, label, exam_date, created_at)"
                    " VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (self._uid, module, label, exam_date, _now()),
                )
                return cur.fetchone()[0]

    def list_exams(self, user_id: str) -> list[dict]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT * FROM pg_exams WHERE uid = %s ORDER BY exam_date",
                    (self._uid,),
                )
                return [dict(r) for r in cur.fetchall()]

    def delete_exam(self, exam_id: int) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM pg_exams WHERE id = %s AND uid = %s", (exam_id, self._uid))

    # ── Reading list ──────────────────────────────────────────────────────────

    def add_reading_list_entry(self, entry: ReadingListEntry) -> None:
        data = {**entry.model_dump(mode="json"), "uid": self._uid}
        cols = ", ".join(data)
        placeholders = ", ".join(f"%({k})s" for k in data)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO pg_reading_list ({cols}) VALUES ({placeholders})"
                    " ON CONFLICT (entry_id, uid) DO NOTHING",
                    data,
                )

    def list_reading_list(self, module: str | None = None) -> list[ReadingListEntry]:
        q = "SELECT * FROM pg_reading_list WHERE uid = %s"
        params: list = [self._uid]
        if module:
            q += " AND module = %s"
            params.append(module)
        q += " ORDER BY module, status, added_at DESC"
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(q, params)
                return [ReadingListEntry.model_validate(dict(r)) for r in cur.fetchall()]

    def update_reading_list_status(self, entry_id: str, status: ReadingStatus) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE pg_reading_list SET status = %s WHERE entry_id = %s AND uid = %s",
                    (status.value, entry_id, self._uid),
                )

    def update_reading_list_notes(self, entry_id: str, notes: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE pg_reading_list SET notes = %s WHERE entry_id = %s AND uid = %s",
                    (notes, entry_id, self._uid),
                )

    def remove_reading_list_entry(self, entry_id: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM pg_reading_list WHERE entry_id = %s AND uid = %s",
                    (entry_id, self._uid),
                )
