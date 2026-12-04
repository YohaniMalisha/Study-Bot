"""PostgreSQL-backed chat store — same interface as ChatStore, scoped per user_id."""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

import psycopg2
import psycopg2.extras

from study_bot.models import ChatSummary, ChatTurn

_EXTRA_FIELDS = ("sources", "web_sources", "suggestions")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


class PgChatStore:
    """Chats and messages stored in PostgreSQL, scoped to one user (uid)."""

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

    def _cur(self, conn):
        return conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    def _init(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS pg_chats (
                        id          TEXT NOT NULL,
                        uid         TEXT NOT NULL DEFAULT '',
                        title       TEXT NOT NULL,
                        created_at  TEXT NOT NULL,
                        updated_at  TEXT NOT NULL,
                        PRIMARY KEY (id, uid)
                    )
                """)
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_pg_chats_updated ON pg_chats(uid, updated_at)"
                )
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS pg_chat_messages (
                        id          BIGSERIAL PRIMARY KEY,
                        uid         TEXT NOT NULL DEFAULT '',
                        chat_id     TEXT NOT NULL,
                        role        TEXT NOT NULL,
                        content     TEXT NOT NULL,
                        display     TEXT NOT NULL,
                        extras      TEXT NOT NULL DEFAULT '{}',
                        created_at  TEXT NOT NULL
                    )
                """)
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_pg_chat_msg ON pg_chat_messages(uid, chat_id, id)"
                )

    def create_chat(self, title: str) -> str:
        chat_id = uuid.uuid4().hex[:12]
        now = _now()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO pg_chats (id, uid, title, created_at, updated_at) VALUES (%s, %s, %s, %s, %s)",
                    (chat_id, self._uid, title, now, now),
                )
        return chat_id

    def add_turns(self, chat_id: str, turns: list[ChatTurn]) -> None:
        now = _now()
        rows = [
            (
                self._uid,
                chat_id,
                t.role,
                t.content,
                t.display,
                json.dumps(t.model_dump(mode="json", include=set(_EXTRA_FIELDS))),
                now,
            )
            for t in turns
        ]
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO pg_chat_messages (uid, chat_id, role, content, display, extras, created_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    rows,
                )
                cur.execute(
                    "UPDATE pg_chats SET updated_at = %s WHERE id = %s AND uid = %s",
                    (now, chat_id, self._uid),
                )

    def get_turns(self, chat_id: str) -> list[ChatTurn]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT role, content, display, extras FROM pg_chat_messages"
                    " WHERE uid = %s AND chat_id = %s ORDER BY id",
                    (self._uid, chat_id),
                )
                rows = cur.fetchall()
        return [
            ChatTurn(
                role=r["role"],
                content=r["content"],
                display=r["display"],
                **json.loads(r["extras"]),
            )
            for r in rows
        ]

    def get_chat(self, chat_id: str) -> ChatSummary | None:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT id, title, updated_at FROM pg_chats WHERE id = %s AND uid = %s",
                    (chat_id, self._uid),
                )
                row = cur.fetchone()
        return ChatSummary(**dict(row)) if row else None

    def list_chats(self, limit: int = 100) -> list[ChatSummary]:
        with self._connect() as conn:
            with self._cur(conn) as cur:
                cur.execute(
                    "SELECT id, title, updated_at FROM pg_chats"
                    " WHERE uid = %s ORDER BY updated_at DESC LIMIT %s",
                    (self._uid, limit),
                )
                rows = cur.fetchall()
        return [ChatSummary(**dict(r)) for r in rows]

    def rename_chat(self, chat_id: str, title: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE pg_chats SET title = %s WHERE id = %s AND uid = %s",
                    (title, chat_id, self._uid),
                )

    def delete_chat(self, chat_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM pg_chat_messages WHERE chat_id = %s AND uid = %s",
                    (chat_id, self._uid),
                )
                cur.execute(
                    "DELETE FROM pg_chats WHERE id = %s AND uid = %s",
                    (chat_id, self._uid),
                )
                return cur.rowcount > 0
