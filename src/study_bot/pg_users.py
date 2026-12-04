"""PostgreSQL-backed user store — same interface as UserStore in users.py."""

from contextlib import contextmanager
from collections.abc import Iterator

import psycopg2
import psycopg2.extras

from study_bot.users import User, _hash_password, _verify_password
import uuid

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            TEXT PRIMARY KEY,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    groq_api_key  TEXT NOT NULL DEFAULT '',
    created_at    TIMESTAMPTZ DEFAULT NOW()
);
"""


class PgUserStore:
    """Users stored in Supabase / PostgreSQL."""

    def __init__(self, database_url: str) -> None:
        self._url = database_url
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
                cur.execute(_SCHEMA)

    # ── Write ─────────────────────────────────────────────────────────────────

    def register(self, username: str, password: str) -> User | None:
        username = username.strip()
        if not username or not password:
            return None
        uid = str(uuid.uuid4())
        pw_hash = _hash_password(password)
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO users (id, username, password_hash) VALUES (%s, %s, %s)",
                        (uid, username, pw_hash),
                    )
            return User(id=uid, username=username, groq_api_key="")
        except psycopg2.errors.UniqueViolation:
            return None

    def save_groq_key(self, user_id: str, key: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET groq_api_key = %s WHERE id = %s",
                    (key.strip(), user_id),
                )

    def update_password(self, user_id: str, new_password: str) -> None:
        pw_hash = _hash_password(new_password)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s",
                    (pw_hash, user_id),
                )

    # ── Read ──────────────────────────────────────────────────────────────────

    def authenticate(self, username: str, password: str) -> User | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    "SELECT id, username, password_hash, groq_api_key"
                    " FROM users WHERE LOWER(username) = LOWER(%s)",
                    (username.strip(),),
                )
                row = cur.fetchone()
        if row and _verify_password(password, row["password_hash"]):
            return User(id=row["id"], username=row["username"], groq_api_key=row["groq_api_key"])
        return None

    def get(self, user_id: str) -> User | None:
        with self._connect() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    "SELECT id, username, groq_api_key FROM users WHERE id = %s",
                    (user_id,),
                )
                row = cur.fetchone()
        if not row:
            return None
        return User(id=row["id"], username=row["username"], groq_api_key=row["groq_api_key"])

    def username_taken(self, username: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM users WHERE LOWER(username) = LOWER(%s)",
                    (username.strip(),),
                )
                return cur.fetchone() is not None
