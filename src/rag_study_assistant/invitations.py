"""Issue or revoke one person's temporary access from the API container."""

import argparse
import hashlib
import os
import re
import secrets

from redis import Redis, RedisError, WatchError

INVITE_SECONDS = 24 * 3600
SESSION_SECONDS = 8 * 3600
PREFIX = "study-assistant:auth:"


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _account(email: str) -> str:
    address = email.strip().lower()
    if len(address) > 254 or not re.fullmatch(r"[^@\s*,;]+@[^@\s*,;]+\.[^@\s*,;]+", address):
        raise ValueError("Enter one individual email address.")
    return PREFIX + "account:" + _digest(address)


def connect() -> Redis:
    url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    return Redis.from_url(url, decode_responses=True, socket_timeout=3, socket_connect_timeout=3)


def issue(db: Redis, email: str) -> str:
    """Replacing the account value also invalidates any previous session."""
    code = secrets.token_urlsafe(32)
    db.set(_account(email), "invite:" + _digest(code), ex=INVITE_SECONDS)
    return code


def revoke(db: Redis, email: str) -> None:
    db.delete(_account(email))


def redeem(db: Redis, email: str, code: str) -> str | None:
    """Atomically replace one valid invitation with a single active session."""
    try:
        account = _account(email)
    except ValueError:
        return None

    try:
        with db.pipeline() as tx:
            tx.watch(account)
            expected = tx.get(account)
            if not expected or not expected.startswith("invite:"):
                return None

            # Limit attempts only for issued invitations, never allocate arbitrary user keys.
            attempts = PREFIX + "attempts:" + expected
            with db.pipeline() as limit:
                limit.incr(attempts)
                limit.expire(attempts, 60, nx=True)
                count, _ = limit.execute()
            if count > 8 or not secrets.compare_digest(expected, "invite:" + _digest(code.strip())):
                return None

            token = secrets.token_urlsafe(32)
            session = PREFIX + "session:" + _digest(token)
            tx.multi()
            tx.set(account, session, ex=SESSION_SECONDS)
            tx.set(session, account, ex=SESSION_SECONDS)
            tx.execute()
            return token
    except WatchError:
        # Another request redeemed, replaced or revoked the invitation.
        return None


def session_id(db: Redis, token: str) -> str | None:
    """Use the session digest as the private conversation namespace."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        return None
    digest = _digest(token)
    session = PREFIX + "session:" + digest
    account = db.get(session)
    if account and db.get(account) == session:
        return digest
    return None


def logout(db: Redis, session_id: str) -> None:
    db.delete(PREFIX + "session:" + session_id)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("issue", "revoke"))
    args = parser.parse_args()
    email = input("Individual email address: ")
    try:
        with connect() as db:
            if args.action == "issue":
                code = issue(db, email)
                print("Single-use invitation, valid for 24 hours. Send privately to this address.")
                print(code)
            else:
                revoke(db, email)
                print("Access revoked.")
    except ValueError as exc:
        raise SystemExit("Enter one valid email address and check Redis configuration.") from exc
    except RedisError as exc:
        raise SystemExit("Cannot update access. Check Redis connectivity.") from exc


if __name__ == "__main__":
    main()
