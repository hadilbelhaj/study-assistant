"""SQLite storage for accounts, conversations and feedback. All times are UTC Unix seconds."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

SCHEMA_VERSION = 1
TABLES = {"users", "conversations", "messages", "feedback"}

_SCHEMA_V1 = (
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        email TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (email = trim(email) AND email <> ''),
        display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
        password_hash TEXT NOT NULL CHECK (length(password_hash) > 0),
        verified_at INTEGER,
        disabled_at INTEGER,
        created_at INTEGER NOT NULL DEFAULT (unixepoch())
    ) STRICT
    """,
    """
    CREATE TABLE conversations (
        id TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title TEXT NOT NULL DEFAULT 'New chat',
        created_at INTEGER NOT NULL DEFAULT (unixepoch()),
        updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
        expires_at INTEGER GENERATED ALWAYS AS (created_at + 30 * 86400) STORED
    ) STRICT
    """,
    "CREATE INDEX conversations_by_user ON conversations(user_id, updated_at DESC)",
    "CREATE INDEX conversations_by_expiry ON conversations(expires_at)",
    """
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY,
        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        content TEXT NOT NULL,
        sources_json TEXT NOT NULL DEFAULT '[]'
            CHECK (json_valid(sources_json) AND json_type(sources_json) = 'array'),
        created_at INTEGER NOT NULL DEFAULT (unixepoch())
    ) STRICT
    """,
    "CREATE INDEX messages_by_conversation ON messages(conversation_id, id)",
    # Each answer belongs to a single conversation owner. Derive ownership via that
    # relationship so a feedback record cannot claim a different user.
    """
    CREATE TABLE feedback (
        message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        rating INTEGER NOT NULL CHECK (rating IN (-1, 1)),
        comment TEXT,
        created_at INTEGER NOT NULL DEFAULT (unixepoch())
    ) STRICT, WITHOUT ROWID
    """,
    """
    CREATE TRIGGER feedback_answers_only BEFORE INSERT ON feedback
    WHEN (SELECT role FROM messages WHERE id = NEW.message_id) <> 'assistant'
    BEGIN
        SELECT RAISE(ABORT, 'Feedback requires an assistant message');
    END
    """,
    """
    CREATE TRIGGER feedback_fixed_target BEFORE UPDATE OF message_id ON feedback
    WHEN NEW.message_id <> OLD.message_id
    BEGIN
        SELECT RAISE(ABORT, 'Feedback cannot be moved to a different message');
    END
    """,
)


@contextmanager
def connect(path: Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
    """Use one connection per operation. Only startup may create the file."""
    mode = "rwc" if create else "rw"
    uri = f"{path.resolve().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = sqlite3.Row
        with db:
            yield db


def _tables(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}


def _validate(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        raise RuntimeError(f"Unsupported application database version {version}")
    missing = TABLES - _tables(db)
    if missing:
        raise RuntimeError(f"Missing database tables: {sorted(missing)}")


def check_schema(path: Path) -> None:
    """Fail readiness if the persisted database is missing or incompatible."""
    with connect(path) as db:
        _validate(db)


def initialize() -> Path:
    """Create a new schema atomically, leaving existing databases intact."""
    path = Path(os.getenv("APP_DATABASE_PATH", "data/app/study.sqlite3")).resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect(path, create=True) as db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            if _tables(db):
                raise RuntimeError("Refusing to initialize a nonempty, unversioned database")
            for statement in _SCHEMA_V1:
                db.execute(statement)
            db.execute("PRAGMA user_version = 1")
        _validate(db)
    return path
