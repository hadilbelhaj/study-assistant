"""Exercise Gmail delivery without opening sockets or reading real credentials."""

import json
import smtplib
import ssl
import sys
from unittest.mock import MagicMock

import pytest

from rag_study_assistant import verification_email as mail

SENDER = "sender@example.org"
PASSWORD = "fakepasswordonly"
RECIPIENT = "student+study@example.org"
CODE = "012345"


@pytest.fixture
def smtp(monkeypatch, tmp_path):
    secret = tmp_path / "gmail.json"
    secret.write_text(json.dumps({"username": SENDER, "password": PASSWORD}), encoding="utf-8")
    monkeypatch.setenv("SMTP_CREDENTIALS_FILE", str(secret))
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_STARTTLS", "true")
    client = MagicMock()
    monkeypatch.setattr(mail.smtplib, "SMTP", client)
    return client


def test_verification_delivery(smtp):
    mail.send_verification_email(RECIPIENT, CODE)
    smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=15)
    server = smtp.return_value.__enter__.return_value
    assert [call[0] for call in server.method_calls] == ["starttls", "login", "send_message"]
    context = server.starttls.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    server.login.assert_called_once_with(SENDER, PASSWORD)
    message = server.send_message.call_args.args[0]
    server.send_message.assert_called_once_with(message, from_addr=SENDER, to_addrs=[RECIPIENT])
    assert message["To"] == RECIPIENT
    assert CODE in message.get_content() and CODE not in message["Subject"]
    assert PASSWORD not in message.as_string()
    assert "delivery test" not in message.get_content()


@pytest.mark.parametrize(
    "recipient",
    [
        "",
        None,
        "invalid",
        "a@example.org,b@example.org",
        "a@example.org\r\nBcc: b@example.org",
    ],
)
def test_rejects_invalid_destinations(smtp, recipient):
    with pytest.raises(ValueError):
        mail.send_verification_email(recipient, CODE)
    smtp.assert_not_called()


def test_invalid_code(smtp):
    with pytest.raises(ValueError):
        mail.send_verification_email(RECIPIENT, "123456\nextra")
    smtp.assert_not_called()


@pytest.mark.parametrize(
    "key", ["SMTP_STARTTLS", "SMTP_HOST", "SMTP_PORT", "SMTP_CREDENTIALS_FILE"]
)
def test_requires_secure_configuration(smtp, monkeypatch, key):
    monkeypatch.setenv(key, "false")
    with pytest.raises(mail.DeliveryError):
        mail.send_verification_email(RECIPIENT, CODE)
    smtp.assert_not_called()


@pytest.mark.parametrize("content", ["bad json", "[]", '{"username": "broken", "password": 42}'])
def test_bad_secret(smtp, tmp_path, content):
    (tmp_path / "gmail.json").write_text(content, encoding="utf-8")
    with pytest.raises(mail.DeliveryError, match="credential mount"):
        mail.send_verification_email(RECIPIENT, CODE)
    smtp.assert_not_called()


def test_failed_tls_never_authenticates(smtp):
    server = smtp.return_value.__enter__.return_value
    server.starttls.side_effect = ssl.SSLCertVerificationError("untrusted")
    with pytest.raises(mail.DeliveryError, match="TLS"):
        mail.send_verification_email(RECIPIENT, CODE)
    server.login.assert_not_called()
    server.send_message.assert_not_called()


def test_self_test_only_goes_to_sender(smtp, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["verification_email", "--test-self"])
    monkeypatch.setattr(mail.secrets, "randbelow", lambda n: int(CODE))
    mail.main()
    server = smtp.return_value.__enter__.return_value
    message = server.send_message.call_args.args[0]
    server.send_message.assert_called_once_with(message, from_addr=SENDER, to_addrs=[SENDER])
    assert message["To"] == SENDER
    assert "delivery test" in message.get_content() and CODE in message.get_content()
    output = capsys.readouterr().out
    assert "Gmail accepted" in output
    assert all(value not in output for value in (SENDER, PASSWORD, CODE))


def test_explicit_flag_required(smtp, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["verification_email"])
    with pytest.raises(SystemExit) as exc:
        mail.main()
    assert exc.value.code == 2
    smtp.assert_not_called()


@pytest.mark.parametrize(
    ("stage", "error", "expected"),
    [
        ("login", smtplib.SMTPAuthenticationError(535, PASSWORD.encode()), "rejected sign-in"),
        ("send_message", smtplib.SMTPRecipientsRefused({SENDER: (550, b"no")}), "refused"),
        ("send_message", smtplib.SMTPDataError(451, CODE.encode()), "status 451"),
        ("send_message", TimeoutError(SENDER), "connectivity"),
    ],
)
def test_cli_redacts_failures(smtp, monkeypatch, stage, error, expected):
    monkeypatch.setattr(sys, "argv", ["verification_email", "--test-self"])
    server = smtp.return_value.__enter__.return_value
    getattr(server, stage).side_effect = error
    with pytest.raises(SystemExit, match=expected) as exc:
        mail.main()
    assert all(value not in str(exc.value) for value in (SENDER, PASSWORD, CODE))
    assert smtp.call_count == 1
