"""Verified accounts in SQLite, temporary challenges and sessions in Redis."""

import hashlib
import os
import re
import secrets
from pathlib import Path
from threading import BoundedSemaphore

from redis import Redis, WatchError

from rag_study_assistant import database, invitations, verification_email

PREFIX = invitations.PREFIX + "signup:"
CODE_TTL = 600
PASSWORD_FORMAT = "scrypt$131072$8$1"
_hash_slots = BoundedSemaphore(2)


class RateLimited(Exception):
    """Temporary signup or sign-in limit reached."""


class AlreadyRegistered(Exception):
    """Only disclosed after the email challenge succeeds."""


def signup_enabled() -> bool:
    return os.getenv("PUBLIC_SIGNUP") == "1" and bool(os.getenv("SMTP_CREDENTIALS_FILE"))


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _limit(db: Redis, key: str, maximum: int, seconds: int) -> None:
    with db.pipeline() as tx:
        tx.incr(PREFIX + key)
        tx.expire(PREFIX + key, seconds, nx=True)
        count, _ = tx.execute()
    if count > maximum:
        raise RateLimited


def request_code(db: Redis, email: str) -> str:
    """Use the same flow for existing accounts to keep registration status private."""
    address = _digest(email)
    _limit(db, "requests", 60, 60)
    if not db.set(PREFIX + "cooldown:" + address, "1", nx=True, ex=60):
        raise RateLimited
    _limit(db, "mail:" + address, 5, 3600)
    _limit(db, "mail-hour", 40, 3600)
    _limit(db, "mail-day", 150, 86400)

    ticket = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    verification_email.send_verification_email(email, code)
    # Only successful sends replace a challenge. Redis stores neither factor in cleartext.
    value = _digest(ticket) + ":" + _digest(ticket + code)
    db.set(PREFIX + "code:" + address, value, ex=CODE_TTL)
    return ticket


def _consume(db: Redis, email: str, ticket: str, code: str) -> bool:
    key = PREFIX + "code:" + _digest(email)
    ticket_id = _digest(ticket)
    try:
        with db.pipeline() as tx:
            tx.watch(key)
            value = tx.get(key)
            if not value or not value.startswith(ticket_id + ":"):
                return False
            _limit(db, "attempts:" + ticket_id, 5, CODE_TTL)
            if not secrets.compare_digest(value, ticket_id + ":" + _digest(ticket + code)):
                return False
            tx.multi()
            tx.delete(key)
            (deleted,) = tx.execute()
            return bool(deleted)
    except WatchError:
        return False


def _password_hash(password: str, salt: bytes) -> str:
    # Bound concurrent memory use on the same machine that runs inference.
    if not _hash_slots.acquire(timeout=2):
        raise RateLimited
    try:
        key = hashlib.scrypt(
            password.encode(), salt=salt, n=2**17, r=8, p=1, dklen=32, maxmem=160 * 1024**2
        )
        return "$".join((PASSWORD_FORMAT, salt.hex(), key.hex()))
    finally:
        _hash_slots.release()


def _new_session(db: Redis, user_id: int, encoded: str) -> str:
    token = "u." + secrets.token_urlsafe(32)
    db.set(
        invitations.PREFIX + "session:" + _digest(token),
        f"{user_id}:" + _digest(encoded),
        ex=invitations.SESSION_SECONDS,
    )
    return token


def register(
    db: Redis, path: Path, email: str, ticket: str, code: str, name: str, password: str
) -> str | None:
    if not _consume(db, email, ticket, code):
        return None
    encoded = _password_hash(password, secrets.token_bytes(16))
    with database.connect(path) as sql:
        row = sql.execute(
            "INSERT INTO users(email, display_name, password_hash, verified_at) "
            "VALUES (?, ?, ?, unixepoch()) ON CONFLICT(email) DO NOTHING RETURNING id",
            (email, name, encoded),
        ).fetchone()
        if not row:
            raise AlreadyRegistered
    return _new_session(db, row["id"], encoded)


def sign_in(db: Redis, path: Path, email: str, password: str) -> str | None:
    _limit(db, "logins", 60, 60)
    _limit(db, "login:" + _digest(email), 8, 60)
    with database.connect(path) as sql:
        row = sql.execute(
            "SELECT id, password_hash FROM users WHERE email=? "
            "AND verified_at IS NOT NULL AND disabled_at IS NULL",
            (email,),
        ).fetchone()
    # Unknown and disabled accounts perform the same expensive check.
    encoded = row["password_hash"] if row else ""
    match = re.fullmatch(re.escape(PASSWORD_FORMAT) + r"\$([0-9a-f]{32})\$[0-9a-f]{64}", encoded)
    computed = _password_hash(password, bytes.fromhex(match[1]) if match else bytes(16))
    if not match or not secrets.compare_digest(computed, encoded):
        return None
    return _new_session(db, row["id"], encoded)


def session(db: Redis, path: Path, token: str) -> tuple[str, int] | None:
    if not re.fullmatch(r"u\.[a-zA-Z0-9_-]{43}", token):
        return None
    sid = _digest(token)
    binding = db.get(invitations.PREFIX + "session:" + sid)
    if not binding:
        return None
    user_id, _, fingerprint = binding.partition(":")
    with database.connect(path) as sql:
        row = sql.execute(
            "SELECT id, password_hash FROM users WHERE id=? "
            "AND verified_at IS NOT NULL AND disabled_at IS NULL",
            (user_id,),
        ).fetchone()
    # A password change or a reused SQLite row ID invalidates old sessions.
    if row and secrets.compare_digest(fingerprint, _digest(row["password_hash"])):
        return sid, row["id"]
    return None
