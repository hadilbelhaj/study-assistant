"""SQLite history tests. No service, credentials, model or real user data required."""

import sqlite3

import pytest

from rag_study_assistant import database, feedback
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


def test_feedback_tracks_exact_version_without_affecting_chat_context(history):
    source = {"id": "S1", "source_file": "Java.pdf", "page_start": 3, "chunk_ids": ["c5"]}
    original = history.save_turn("a", "Java ?", "Original", [source], new=True)
    history.set_feedback("a", original, -1, "<script>alert(1)</script> À revoir")
    second = history.save_turn("a", "Java ?", "Second", [], new=False, replace_id=original)
    assert original != second
    with pytest.raises(ChatNotFound):
        history.set_feedback("a", original, 1)
    assert history.messages("a")[-1]["rating"] is None
    third = history.save_turn("a", "Java ?", "Third", [], new=False, replace_id=second)
    assert third != second
    history.set_feedback("a", third, 1)
    history.save_turn("a", "Et après ?", "Next", [], new=False)
    assert [item["content"] for item in history.messages("a")] == [
        "Java ?",
        "Third",
        "Et après ?",
        "Next",
    ]
    assert history.recent("a", "Follow-up", None)[1] == {"role": "assistant", "content": "Third"}
    rows = feedback.review_rows(history.path)
    assert len(rows) == 2
    by_answer = {row["answer"]: row for row in rows}
    assert by_answer["Original"]["replaced"] and by_answer["Original"]["rating"] == -1
    assert not by_answer["Third"]["replaced"] and by_answer["Third"]["rating"] == 1
    assert all(row["question"] == "Java ?" for row in rows)
    html = feedback.report(rows)
    assert "<script>" not in html and "&lt;script&gt;" in html and "À revoir" in html
    assert "Java.pdf" in html and "p. 3" in html and "c5" in html
    assert "test-hash" not in html and "x@example.org" not in html
    history.delete("a")
    assert not feedback.review_rows(history.path)


def test_expired_and_mismatched_feedback_is_inaccessible(history):
    target = history.save_turn("a", "Question", "Answer", [], new=True)
    history.save_turn("b", "Different", "Answer", [], new=True)
    with pytest.raises(ChatNotFound):
        history.set_feedback("b", target, 1)
    history.set_feedback("a", target, -1, "Missing sources")
    with database.connect(history.path) as db:
        db.execute("UPDATE conversations SET created_at=unixepoch()-30*86400 WHERE id='a'")
    assert feedback.review_rows(history.path) == []
    with pytest.raises(ChatNotFound):
        history.set_feedback("a", target, 1)
    purge_expired(history.path)
    with database.connect(history.path) as db:
        assert db.execute("SELECT COUNT(*) FROM feedback").fetchone()[0] == 0
