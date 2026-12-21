"""Exercise the invitation flow without connecting to Redis, Qdrant or Ollama."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from redis import RedisError, WatchError

from rag_study_assistant import invitations
from rag_study_assistant.api import main
from rag_study_assistant.api.auth import COOKIE

EMAIL = "student@example.org"


@pytest.fixture
def db():
    # Model Redis values and recorded expiries. A separate test simulates WATCH conflicts.
    values = {}
    db = MagicMock()
    db.values_for_test = values
    db.get.side_effect = values.get
    db.set.side_effect = lambda key, value, ex: values.update({key: value})
    db.delete.side_effect = lambda key: values.pop(key, None)

    def pipeline():
        tx = MagicMock()
        tx.__enter__.return_value = tx
        tx.get = db.get

        def execute():
            if tx.incr.called:
                key = tx.incr.call_args.args[0]
                values[key] = values.get(key, 0) + 1
                return [values[key], True]
            for call in tx.set.call_args_list:
                db.set(*call.args, **call.kwargs)

        tx.execute.side_effect = execute
        return tx

    db.pipeline.side_effect = pipeline
    return db


@pytest.fixture
def browser(db, monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_PATH", str(tmp_path / "test.sqlite3"))
    monkeypatch.setattr(invitations, "connect", lambda: db)
    monkeypatch.setattr(main, "ConversationStore", MagicMock)
    with TestClient(main.app, base_url="https://testserver") as client:
        yield client


def login(client, email, code):
    return client.post("/auth/login", json={"email": email, "code": code})


def test_ready_requires_initialized_database(browser, db, monkeypatch):
    monkeypatch.setattr(main, "get_qdrant_client", MagicMock())
    monkeypatch.setattr(main, "get_ollama_client", MagicMock())
    login(browser, EMAIL, invitations.issue(db, EMAIL))
    assert browser.get("/health/ready").status_code == 200
    path = main.app.state.database_path
    assert path.exists()
    monkeypatch.setattr(main.app.state, "database_path", path.with_name("missing.sqlite3"))
    assert browser.get("/health/ready").status_code == 503
    assert browser.get("/health/live").status_code == 200


def test_invitation_required_before_access_or_inference(browser, monkeypatch):
    monkeypatch.setattr(main, "rag_query", lambda *a, **kw: pytest.fail("unexpected inference"))
    assert browser.get("/health/live").status_code == 200
    assert 'id="sign-in"' in browser.get("/").text
    assert 'id="welcome"' not in browser.get("/index.html").text
    for route in ["/docs", "/redoc", "/openapi.json", "/app.js", "/health/ready"]:
        assert browser.get(route).status_code == 401
    assert browser.post("/api/chat", json={"message": "Bonjour"}).status_code == 401
    assert browser.post("/auth/login", data={"email": EMAIL}).status_code == 403
    oversized = login(browser, EMAIL, "x" * 3000)
    assert oversized.status_code == 413
    assert "x" * 100 not in oversized.text


def test_one_time_session_logout_and_cookie_protection(browser, db):
    code = invitations.issue(db, EMAIL)
    assert db.set.call_args.kwargs["ex"] == invitations.INVITE_SECONDS
    assert code not in str(db.values_for_test)
    wrong = login(browser, EMAIL, "wrong")
    unknown = login(browser, "unknown@example.org", code)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    browser.headers["Sec-Fetch-Site"] = "cross-site"
    assert login(browser, EMAIL, code).status_code == 403
    del browser.headers["Sec-Fetch-Site"]
    result = login(browser, EMAIL.upper(), code)
    assert result.status_code == 204
    cookie = result.headers["set-cookie"].lower()
    for flag in ["secure", "httponly", "samesite=strict", "path=/", "max-age=28800"]:
        assert flag in cookie
    token = browser.cookies[COOKIE]
    assert browser.get("/api/conversations").status_code == 403
    url = "/api/conversations/00000000-0000-0000-0000-000000000001/messages/1/feedback"
    assert browser.put(url, json={"rating": 1}).status_code == 403
    assert token not in str(db.values_for_test)
    assert db.set.call_args.kwargs["ex"] == invitations.SESSION_SECONDS
    assert login(browser, EMAIL, code).status_code == 401
    assert 'id="welcome"' in browser.get("/").text
    assert "no-store" in browser.get("/").headers["cache-control"]
    assert browser.post("/auth/logout", json={}).status_code == 204
    assert invitations.session_id(db, token) is None
    assert browser.get("/app.js").status_code == 401


def test_replacement_and_revocation(db):
    first = invitations.issue(db, EMAIL)
    replacement = invitations.issue(db, EMAIL)
    assert invitations.redeem(db, EMAIL, first) is None
    token = invitations.redeem(db, EMAIL, replacement)
    assert invitations.session_id(db, token)
    invitations.issue(db, EMAIL)
    assert invitations.session_id(db, token) is None
    token = invitations.redeem(db, EMAIL, invitations.issue(db, EMAIL))
    invitations.revoke(db, EMAIL)
    assert invitations.session_id(db, token) is None
    pending = invitations.issue(db, EMAIL)
    invitations.revoke(db, EMAIL)
    assert invitations.redeem(db, EMAIL, pending) is None
    with pytest.raises(ValueError):
        invitations.issue(db, "*@example.org")


def test_concurrent_redemption_fails_closed(db):
    code = invitations.issue(db, EMAIL)
    tx, limit = db.pipeline(), db.pipeline()
    tx.execute.side_effect = WatchError()
    db.pipeline.side_effect = [tx, limit]
    assert invitations.redeem(db, EMAIL, code) is None
    tx.watch.assert_called_once()
    tx.multi.assert_called_once()


def test_limit_is_per_invitation(db):
    code = invitations.issue(db, EMAIL)
    for _ in range(8):
        assert invitations.redeem(db, EMAIL, "wrong") is None
    assert invitations.redeem(db, EMAIL, code) is None
    other = "other@example.org"
    assert invitations.redeem(db, other, invitations.issue(db, other))


def test_reusing_conversation_uuid_cannot_reuse_another_session(browser, db, monkeypatch):
    chats = MagicMock(return_value={"answer": "OK", "sources": []})
    monkeypatch.setattr(main, "rag_query", chats)
    login(browser, EMAIL, invitations.issue(db, EMAIL))
    first = browser.post("/api/chat", json={"message": "Hello"}).json()
    payload = {"message": "And?", "conversation_id": first["conversation_id"]}
    browser.post("/api/chat", json=payload)
    other = "other@example.org"
    login(browser, other, invitations.issue(db, other))
    browser.post("/api/chat", json=payload)
    a, b, c = [call.kwargs["conversation_id"] for call in chats.call_args_list]
    assert a == b and c != a
    assert a.endswith(first["conversation_id"]) and c.endswith(first["conversation_id"])
    invitations.revoke(db, other)
    assert browser.post("/api/chat", json=payload).status_code == 401
    assert chats.call_count == 3


def test_redis_failure_denies_access(browser, db):
    db.pipeline.side_effect = RedisError("private detail")
    result = login(browser, EMAIL, "code")
    assert result.status_code == 503
    assert "private detail" not in result.text
    assert COOKIE not in browser.cookies
