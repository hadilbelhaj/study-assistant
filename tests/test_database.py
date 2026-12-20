"""Exercise schema and persistence against real, isolated SQLite files."""

import sqlite3
from pathlib import Path

import pytest

from rag_study_assistant import database


@pytest.fixture
def path(tmp_path, monkeypatch):
    target = tmp_path / "test data" / "study.sqlite3"
    monkeypatch.setenv("APP_DATABASE_PATH", str(target))
    return target


def add_user(db, email="student@example.org"):
    return db.execute(
        "INSERT INTO users(email, display_name, password_hash) VALUES (?, 'Student', 'test-hash')",
        (email,),
    ).lastrowid


def test_startup_persists_accounts_and_rejects_duplicate_email(path):
    assert database.initialize() == path
    with database.connect(path) as db:
        add_user(db)

    assert database.initialize() == path
    database.check_schema(path)
    with database.connect(path) as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        row = db.execute("SELECT * FROM users").fetchone()
        assert row["verified_at"] is None and row["disabled_at"] is None
        with pytest.raises(sqlite3.IntegrityError):
            add_user(db, "STUDENT@example.org")


def test_conversation_ownership_retention_and_cascades(path):
    database.initialize()
    with database.connect(path) as db:
        owner = add_user(db)
        other = add_user(db, "other@example.org")
        db.execute(
            "INSERT INTO conversations(id, user_id) VALUES ('a', ?), ('b', ?)", (owner, other)
        )
        db.execute("UPDATE conversations SET updated_at=updated_at+3600 WHERE id='a'")
        row = db.execute("SELECT * FROM conversations WHERE id='a'").fetchone()
        assert row["expires_at"] - row["created_at"] == 30 * 86400
        db.execute(
            "INSERT INTO messages(conversation_id, role, content, sources_json) "
            "VALUES ('a', 'assistant', 'Answer [S1]', ?)",
            ('[{"id":"S1","chunk_ids":["x","y"]}]',),
        )
        db.execute("INSERT INTO feedback(message_id, rating, comment) VALUES (1, 1, 'Helpful')")
        db.execute("DELETE FROM users WHERE id=?", (owner,))
        assert db.execute("SELECT user_id FROM conversations").fetchone()[0] == other
        assert db.execute("SELECT count(*) FROM messages").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM feedback").fetchone()[0] == 0


def test_message_and_feedback_constraints(path):
    database.initialize()
    with database.connect(path) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO conversations(id, user_id) VALUES ('a', 999)")
        db.execute("INSERT INTO conversations(id, user_id) VALUES ('a', ?)", (add_user(db),))
        insert = "INSERT INTO messages(conversation_id, role, content) VALUES ('a', ?, 'text')"
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(insert, ("unknown",))
        question = db.execute(insert, ("user",)).lastrowid
        answer = db.execute(insert, ("assistant",)).lastrowid
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE messages SET sources_json='{}'")
        vote = "INSERT INTO feedback(message_id, rating) VALUES (?, ?)"
        for params in [(question, 1), (answer, 0), (999, 1), (None, 1)]:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(vote, params)
        db.execute(vote, (answer, -1))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE feedback SET message_id=?", (question,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(vote, (answer, 1))


def test_missing_or_damaged_database_is_not_silently_recreated(path):
    path.parent.mkdir()
    with pytest.raises(sqlite3.OperationalError):
        database.check_schema(path)
    assert not path.exists()
    database.initialize()
    with database.connect(path) as db:
        db.execute("DROP TABLE feedback")
    with pytest.raises(RuntimeError, match="feedback"):
        database.initialize()


@pytest.mark.parametrize("version", [0, 2])
def test_unknown_database_remains_untouched(path, version):
    path.parent.mkdir()
    with database.connect(path, create=True) as db:
        db.execute("CREATE TABLE unrelated(value TEXT)")
        db.execute(f"PRAGMA user_version = {version}")
    with pytest.raises(RuntimeError):
        database.initialize()
    with database.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == version
        assert db.execute("SELECT name FROM sqlite_schema").fetchone()[0] == "unrelated"


def test_setup_rolls_back_on_error(path: Path, monkeypatch):
    monkeypatch.setattr(database, "_SCHEMA_V1", ("CREATE TABLE partial(id)", "INVALID SQL"))
    with pytest.raises(sqlite3.OperationalError):
        database.initialize()
    with database.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 0
        assert db.execute("SELECT name FROM sqlite_schema").fetchone() is None
