"""Deliver verification codes via the API container's read-only Gmail secret."""

import argparse
import json
import os
import re
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path


class DeliveryError(RuntimeError):
    """Safe diagnostic without account details, codes or SMTP server replies."""


def valid_address(value: object) -> bool:
    # Accept one common ASCII mailbox, never a display name or recipient list.
    if not isinstance(value, str) or len(value) > 254:
        return False
    local, _, domain = value.partition("@")
    return (
        len(local) <= 64
        and all(re.fullmatch(r"[a-zA-Z0-9_%+'-]+", part) for part in local.split("."))
        and "." in domain
        and all(
            re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
            for label in domain.split(".")
        )
    )


def _credentials() -> tuple[str, str]:
    # Never send the app password to another host or fall back to cleartext.
    if (
        os.getenv("SMTP_HOST") != "smtp.gmail.com"
        or os.getenv("SMTP_PORT") != "587"
        or os.getenv("SMTP_STARTTLS") != "true"
    ):
        raise DeliveryError("Check the Gmail SMTP and STARTTLS settings in Docker Compose.")
    try:
        data = json.loads(Path(os.environ["SMTP_CREDENTIALS_FILE"]).read_text(encoding="utf-8"))
        sender, password = data["username"], data["password"]
        if valid_address(sender) and re.fullmatch(r"[a-zA-Z0-9]{16}", password):
            return sender, password
    except (KeyError, OSError, ValueError, TypeError):
        pass
    raise DeliveryError("Check the Gmail credential mount and app password format.")


def _send(recipient: str | None, code: str) -> None:
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("Expected a six-digit verification code.")
    if recipient is not None and not valid_address(recipient):
        raise ValueError("Expected one email address.")

    sender, password = _credentials()
    test = recipient is None
    destination = sender if test else recipient
    message = EmailMessage()
    message["From"] = f"Study Assistant <{sender}>"
    message["To"] = destination
    message["Subject"] = (
        "Study Assistant - Email delivery test" if test else "Verify your Study Assistant email"
    )
    message.set_content(
        f"Your Study Assistant verification code is {code}.\n\n"
        + (
            "This is a delivery test only. This code cannot sign you in or verify an account."
            if test
            else "Enter it in the same Study Assistant tab within 10 minutes. "
            "Never share it with anyone.\n"
            "If you did not request this code, ignore this email."
        )
    )
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(sender, password)
            server.send_message(message, from_addr=sender, to_addrs=[destination])
    except smtplib.SMTPAuthenticationError:
        raise DeliveryError("Gmail rejected sign-in. Check the sender and app password.") from None
    except (ssl.SSLError, smtplib.SMTPNotSupportedError):
        raise DeliveryError("Secure Gmail connection failed. Check STARTTLS and TLS.") from None
    except smtplib.SMTPRecipientsRefused:
        raise DeliveryError("Gmail refused the recipient.") from None
    except smtplib.SMTPResponseException as exc:
        raise DeliveryError(f"Gmail returned SMTP status {exc.smtp_code}.") from None
    except OSError:
        raise DeliveryError("Could not confirm delivery. Check connectivity to Gmail.") from None


def send_verification_email(recipient: str, code: str) -> None:
    """Deliver a code. The caller owns issuance, expiry and verification."""
    if not recipient:
        raise ValueError("Expected one email address.")
    _send(recipient, code)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--test-self",
        action="store_true",
        required=True,
        help="Send one non-functional test code to the configured sender only.",
    )
    parser.parse_args()
    try:
        _send(None, f"{secrets.randbelow(1_000_000):06d}")
    except DeliveryError as exc:
        raise SystemExit(str(exc)) from None
    print("Gmail accepted the test email. Check the sender's inbox and spam folder.")


if __name__ == "__main__":
    main()
