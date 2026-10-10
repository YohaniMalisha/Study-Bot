"""SQLite storage for saved chats, so conversations survive restarts and appear in the sidebar.

Lives in the same database file as the registry. Sources, web sources and suggestions are
stored as JSON so a reopened chat looks exactly as it did.
"""

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from study_bot.models import ChatSummary, ChatTurn

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_updated ON chats(updated_at);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id     TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    display     TEXT NOT NULL,
    extras      TEXT NOT NULL DEFAULT '{}',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_chat ON chat_messages(chat_id, id);
"""

_EXTRA_FIELDS = ("sources", "web_sources", "suggestions")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")  # orders same-second updates


class ChatStore:
    """CRUD for chats and their messages."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def create_chat(self, title: str) -> str:
        """Create an empty chat and return its ID."""
        chat_id = uuid.uuid4().hex[:12]
        now = _now()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO chats (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (chat_id, title, now, now),
            )
        return chat_id

    def add_turns(self, chat_id: str, turns: list[ChatTurn]) -> None:
        """Append turns to a chat and mark it as recently updated."""
        now = _now()
        rows = [
            (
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
            conn.executemany(
                "INSERT INTO chat_messages (chat_id, role, content, display, extras, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))

    def get_turns(self, chat_id: str) -> list[ChatTurn]:
        """All turns of a chat, oldest first (empty if the chat doesn't exist)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT role, content, display, extras FROM chat_messages"
                " WHERE chat_id = ? ORDER BY id",
                (chat_id,),
            ).fetchall()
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
        """One chat's summary, or None."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, title, updated_at FROM chats WHERE id = ?", (chat_id,)
            ).fetchone()
        return ChatSummary(**dict(row)) if row else None

    def list_chats(self, limit: int = 100) -> list[ChatSummary]:
        """Most recently updated chats first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, title, updated_at FROM chats ORDER BY updated_at DESC, rowid DESC"
                " LIMIT ?",
                (limit,),
            ).fetchall()
        return [ChatSummary(**dict(r)) for r in rows]

    def rename_chat(self, chat_id: str, title: str) -> None:
        """Change a chat's title."""
        with self._connect() as conn:
            conn.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat_id))

    def delete_chat(self, chat_id: str) -> bool:
        """Delete a chat and its messages. Returns True if it existed."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
        return cur.rowcount > 0
