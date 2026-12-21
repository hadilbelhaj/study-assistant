"""SQLite history tests. No service, credentials, model or real user data required."""

import sqlite3

import pytest

from rag_study_assistant import database
from rag_study_assistant.history import AccountHistory, ChatNotFound, purge_expired


@pytest.fixture
def history(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_DATABASE_PATH", str(tmp_path / "history.sqlite3"))
    path = database.initialize()
    with database.connect(path) as db:
        db.execute("INSERT INTO users(email, display_name, password_hash) VALUES ('a', 'A', 'x')")
    return AccountHistory(path, 1)


def test_persistence_and_bounded_rewrite_context(history):
    for n in range(14):
        history.save_turn("a", f"Question {n}", f"Answer {n}", [], new=n == 0)
    history.save_turn("b", "Other question", "Answer", [], new=True)
    reopened = AccountHistory(database.initialize(), 1)
    assert [c["id"] for c in reopened.conversations()] == ["b", "a"]
    assert len(reopened.messages("a")) == 28
    recent = reopened.recent("a", "Next?", None)
    assert len(recent) == 10
    assert recent[0]["content"] == "Question 9"
    assert recent[-1]["content"] == "Answer 13"


def test_expiry_hidden_before_cleanup_and_cascades(history):
    history.save_turn("a", "one", "two", [], new=True)
    with database.connect(history.path) as db:
        db.execute("UPDATE conversations SET created_at=unixepoch()-30*86400")
    assert history.conversations() == []
    with pytest.raises(ChatNotFound):
        history.messages("a")
    with pytest.raises(ChatNotFound):
        history.save_turn("a", "three", "four", [], new=False)
    purge_expired(history.path)
    with database.connect(history.path) as db:
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_delete_during_inference_cannot_resurrect_history(history):
    history.save_turn("a", "one", "two", [], new=True)
    history.delete("a")
    with pytest.raises(ChatNotFound):
        history.save_turn("a", "three", "four", [], new=False)
    assert not history.conversations()


def test_failed_insert_rolls_back_both_messages_and_title(history):
    with pytest.raises(sqlite3.IntegrityError):
        history.save_turn("a", "question", None, [], new=True)
    assert history.conversations() == []
