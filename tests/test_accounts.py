"""Exercise signup through FastAPI, with real SQLite and fake mail and Redis."""

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from redis import RedisError, WatchError

from rag_study_assistant import accounts, database, invitations, verification_email
from rag_study_assistant.api import main
from rag_study_assistant.api.auth import COOKIE

EMAIL = "student@example.org"
PASSWORD = "Une phrase très longue!"
LOGIN = {"email": EMAIL, "password": PASSWORD}


class Store:
    def __init__(self):
        self.data = {}
        self.expiry = {}
        self.conflict = False

    def set(self, key, value, *, ex, nx=False):
        if nx and key in self.data:
            return False
        self.data[key] = value
        self.expiry[key] = ex
        return True

    def get(self, key):
        return self.data.get(key)

    def delete(self, key):
        return int(self.data.pop(key, None) is not None)

    def pipeline(self):
        tx = MagicMock()
        tx.__enter__.return_value = tx
        tx.get.side_effect = self.get

        def execute():
            if tx.delete.called:
                if self.conflict:
                    raise WatchError
                return [self.delete(*tx.delete.call_args.args)]
            key, seconds = tx.expire.call_args.args
            assert tx.incr.call_args.args == (key,)
            self.data[key] = self.data.get(key, 0) + 1
            self.expiry.setdefault(key, seconds)
            return [self.data[key], True]

        tx.execute.side_effect = execute
        return tx

    def close(self):
        pass


@pytest.fixture
def db():
    return Store()


@pytest.fixture
def mail(monkeypatch):
    sender = MagicMock()
    monkeypatch.setattr(verification_email, "send_verification_email", sender)
    return sender


@pytest.fixture
def client(db, mail, monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DATABASE_PATH", str(tmp_path / "accounts.sqlite3"))
    monkeypatch.setenv("PUBLIC_SIGNUP", "1")
    monkeypatch.setenv("SMTP_CREDENTIALS_FILE", "mock")
    monkeypatch.setattr(invitations, "connect", lambda: db)
    monkeypatch.setattr(main, "ConversationStore", MagicMock)
    with TestClient(main.app, base_url="https://testserver") as c:
        yield c


def start(client, mail, email=EMAIL):
    result = client.post("/auth/register", json={"email": email.upper()})
    assert result.status_code == 202 and result.headers["cache-control"] == "private, no-store"
    recipient, code = mail.call_args.args
    assert recipient == email and len(code) == 6 and code.isdigit()
    assert set(result.json()) == {"ticket"}
    return dict(**result.json(), email=email, code=code, password=PASSWORD, display_name=" Élève ")


def test_verified_account_and_password_sign_in(client, db, mail, monkeypatch):
    assert client.get("/auth/options").json()["signup"]
    data = start(client, mail)
    path = main.app.state.database_path
    with database.connect(path) as sql:
        assert not sql.execute("SELECT * FROM users").fetchone()
    assert client.get("/app.js").status_code == 401
    assert data["ticket"] not in str(db.data)
    assert client.post("/auth/verify", json=data).status_code == 204
    token = client.cookies[COOKIE]
    assert token not in str(db.data) and PASSWORD not in str(db.data)
    assert client.post("/auth/verify", json=data).status_code == 401
    with database.connect(path) as sql:
        user = sql.execute("SELECT * FROM users").fetchone()
        assert user["verified_at"] and user["display_name"] == "Élève"
        assert user["password_hash"].startswith("scrypt$") and PASSWORD not in user["password_hash"]
    assert client.get("/app.js").status_code == 200
    assert client.post("/auth/logout", json={}).status_code == 204
    assert accounts.session(db, path, token) is None
    monkeypatch.setenv("PUBLIC_SIGNUP", "0")
    assert client.post("/auth/sign-in", json=LOGIN | {"password": "wrong"}).status_code == 401
    assert client.post("/auth/sign-in", json=LOGIN | {"email": EMAIL.upper()}).status_code == 204
    assert token != client.cookies[COOKIE]
    assert client.get("/app.js").status_code == 200
    with database.connect(path) as sql:
        sql.execute("UPDATE users SET disabled_at=unixepoch()")
    assert client.get("/app.js").status_code == 401
    assert client.post("/auth/sign-in", json=LOGIN).status_code == 401


def test_guards(client, mail, monkeypatch):
    for route in ("/auth/register", "/auth/verify", "/auth/sign-in"):
        assert client.post(route, data=LOGIN).status_code == 403
        assert (
            client.post(route, json=LOGIN, headers={"Sec-Fetch-Site": "cross-site"}).status_code
            == 403
        )
        assert client.post(route, json={"data": "x" * 3000}).status_code == 413
    assert client.post("/auth/register", json={"email": "bad"}).status_code == 400
    monkeypatch.delenv("PUBLIC_SIGNUP")
    assert not client.get("/auth/options").json()["signup"]
    assert client.post("/auth/register", json={"email": EMAIL}).status_code == 403
    assert client.post("/auth/verify", json={}).status_code == 403
    mail.assert_not_called()


def test_weak_password_wrong_browser_wrong_address_and_expiry(client, db, mail):
    data = start(client, mail)
    result = client.post("/auth/verify", json=data | {"password": "secret"})
    assert result.status_code == 400 and "secret" not in result.text
    for change in [{"ticket": "x" * 43}, {"email": "other@example.org"}]:
        assert client.post("/auth/verify", json=data | change).status_code == 401
    db.conflict = True
    assert client.post("/auth/verify", json=data).status_code == 401
    db.conflict = False
    key = next(k for k in db.data if ":code:" in k)
    assert db.expiry[key] == 600
    db.delete(key)
    assert client.post("/auth/verify", json=data).status_code == 401
    assert COOKIE not in client.cookies


def test_limits_and_resend(client, db, mail):
    data = start(client, mail)
    assert client.post("/auth/register", json={"email": EMAIL}).status_code == 429
    assert mail.call_count == 1
    wrong = str((int(data["code"]) + 1) % 1000000).zfill(6)
    for _ in range(5):
        assert client.post("/auth/verify", json=data | {"code": wrong}).status_code == 401
    assert client.post("/auth/verify", json=data).status_code == 429
    db.delete(next(k for k in db.data if ":cooldown:" in k))
    replacement = start(client, mail)
    assert client.post("/auth/verify", json=data).status_code == 401
    assert client.post("/auth/verify", json=replacement).status_code == 204


def test_duplicate_cannot_replace_password(client, db, mail):
    data = start(client, mail)
    assert client.post("/auth/verify", json=data).status_code == 204
    client.post("/auth/logout", json={})
    db.delete(next(k for k in db.data if ":cooldown:" in k))
    new = start(client, mail)
    result = client.post("/auth/verify", json=new | {"password": "different passphrase"})
    assert result.status_code == 409 and COOKIE not in client.cookies
    assert client.post("/auth/sign-in", json=LOGIN).status_code == 204


def test_failed_mail_or_store(client, db, mail, monkeypatch):
    mail.side_effect = verification_email.DeliveryError("private")
    result = client.post("/auth/register", json={"email": EMAIL})
    assert result.status_code == 503 and "private" not in result.text
    assert not any(":code:" in key for key in db.data)
    monkeypatch.setattr(db, "pipeline", MagicMock(side_effect=RedisError("private")))
    result = client.post("/auth/sign-in", json=LOGIN)
    assert result.status_code == 503 and "private" not in result.text


def test_account_session_isolation(client, mail, monkeypatch):
    chat = MagicMock(return_value={"answer": "Hello"})
    monkeypatch.setattr(main, "rag_query", chat)
    payload = {"message": "Hi"}
    for email in [EMAIL, "other@example.org"]:
        data = start(client, mail, email)
        assert client.post("/auth/verify", json=data).status_code == 204
        payload["conversation_id"] = client.post("/api/chat", json=payload).json()[
            "conversation_id"
        ]
    first, second = [call.kwargs["conversation_id"] for call in chat.call_args_list]
    assert first != second and first.endswith(payload["conversation_id"])


def test_login_limit_and_unknown_account(client, db, monkeypatch):
    monkeypatch.setattr(accounts, "_password_hash", lambda *args: "mock")
    for _ in range(8):
        assert client.post("/auth/sign-in", json=LOGIN).status_code == 401
    assert client.post("/auth/sign-in", json=LOGIN).status_code == 429
    assert (
        client.post("/auth/sign-in", json=LOGIN | {"email": "other@example.org"}).status_code == 401
    )
    assert COOKIE not in client.cookies


def test_global_delivery_cap(client, db, mail):
    db.data[accounts.PREFIX + "mail-day"] = 150
    assert client.post("/auth/register", json={"email": EMAIL}).status_code == 429
    mail.assert_not_called()


def test_password_change_invalidates_session(client, mail):
    data = start(client, mail)
    assert client.post("/auth/verify", json=data).status_code == 204
    with database.connect(main.app.state.database_path) as sql:
        sql.execute("UPDATE users SET password_hash='changed'")
    assert client.get("/app.js").status_code == 401
