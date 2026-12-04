"""User accounts: registration, authentication, and Groq key storage.

Passwords are hashed with scrypt (Python stdlib) — no extra dependency.
The users database lives at ``data/users.db``, separate from any per-user data.
"""

import hashlib
import os
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path


# ── Password hashing ──────────────────────────────────────────────────────────

_SCRYPT_N = 2 ** 14   # CPU/memory cost (lower = faster; 2^14 ≈ 0.1 s on modern hardware)
_SCRYPT_R = 8
_SCRYPT_P = 1
_HASH_LEN = 32


def _hash_password(password: str, salt: bytes | None = None) -> str:
    """Return ``hex_salt$hex_hash`` suitable for storage."""
    if salt is None:
        salt = os.urandom(16)
    h = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
        dklen=_HASH_LEN,
    )
    return f"{salt.hex()}${h.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    """Return True if *password* matches the stored ``salt$hash`` string."""
    try:
        salt_hex, _ = stored.split("$", 1)
        return _hash_password(password, bytes.fromhex(salt_hex)) == stored
    except Exception:
        return False


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class User:
    id: str
    username: str
    groq_api_key: str   # plain text — it's the user's own key


# ── Database ──────────────────────────────────────────────────────────────────

class UserStore:
    """Thin SQLite wrapper for the shared users database."""

    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = str(db_path)
        self._init()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init(self) -> None:
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id           TEXT PRIMARY KEY,
                    username     TEXT UNIQUE NOT NULL COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    groq_api_key TEXT NOT NULL DEFAULT '',
                    created_at   TEXT DEFAULT (datetime('now'))
                )
            """)

    # ── Write ─────────────────────────────────────────────────────────────────

    def register(self, username: str, password: str) -> User | None:
        """Create a new user. Returns the User, or None if username is taken."""
        username = username.strip()
        if not username or not password:
            return None
        uid = str(uuid.uuid4())
        pw_hash = _hash_password(password)
        try:
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO users (id, username, password_hash) VALUES (?, ?, ?)",
                    (uid, username, pw_hash),
                )
            return User(id=uid, username=username, groq_api_key="")
        except sqlite3.IntegrityError:
            return None  # duplicate username

    def save_groq_key(self, user_id: str, key: str) -> None:
        with self._conn() as conn:
            conn.execute(
                "UPDATE users SET groq_api_key = ? WHERE id = ?",
                (key.strip(), user_id),
            )

    def update_password(self, user_id: str, new_password: str) -> None:
        pw_hash = _hash_password(new_password)
        with self._conn() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (pw_hash, user_id),
            )

    # ── Read ──────────────────────────────────────────────────────────────────

    def authenticate(self, username: str, password: str) -> User | None:
        """Return the User if credentials are correct, else None."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, groq_api_key FROM users WHERE username = ?",
                (username.strip(),),
            ).fetchone()
        if row and _verify_password(password, row["password_hash"]):
            return User(id=row["id"], username=row["username"], groq_api_key=row["groq_api_key"])
        return None

    def get(self, user_id: str) -> User | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT id, username, groq_api_key FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return User(id=row["id"], username=row["username"], groq_api_key=row["groq_api_key"]) if row else None

    def username_taken(self, username: str) -> bool:
        with self._conn() as conn:
            return bool(conn.execute(
                "SELECT 1 FROM users WHERE username = ?", (username.strip(),)
            ).fetchone())


# ── Module-level accessor ─────────────────────────────────────────────────────

_DEFAULT_PATH = Path("data/users.db")


def get_user_store(db_path: Path | None = None) -> "UserStore":
    """Return the appropriate user store.

    When DATABASE_URL is set in the environment, returns a PostgreSQL-backed
    PgUserStore (for Streamlit Community Cloud deployment).  Otherwise falls
    back to the local SQLite UserStore.
    """
    import os
    database_url = os.environ.get("DATABASE_URL", "")
    if database_url:
        from study_bot.pg_users import PgUserStore
        return PgUserStore(database_url)  # type: ignore[return-value]
    return UserStore(db_path or _DEFAULT_PATH)
