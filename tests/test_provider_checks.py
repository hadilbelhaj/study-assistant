"""Offline validation of the optional provider probes, without judge dependencies."""

import json
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evaluation.deepeval.scripts import check_providers as checks


def test_public_template_has_no_credentials():
    # Do not let assertion introspection display the contents on failure.
    def empty_keys():
        lines = (checks.ROOT / ".env.example").read_text(encoding="utf-8-sig").splitlines()
        keys = [line.strip() for line in lines if "_API_KEY" in line and not line.startswith("#")]
        return sorted(keys) == ["GOOGLE_API_KEY=", "GROQ_API_KEY="]

    assert empty_keys(), "Keep both API keys blank in the public template."


@pytest.fixture
def connection(monkeypatch):
    client = Mock()
    monkeypatch.setattr(checks, "HTTPSConnection", client)
    response = client.return_value.getresponse.return_value
    response.getheader.return_value = ""
    response.status = 200
    return client


def test_generation_requires_free_confirmation(monkeypatch, connection):
    monkeypatch.setattr(sys, "argv", ["probe", "both", "--structured"])
    with pytest.raises(SystemExit, match="2"):
        checks.main()
    connection.assert_not_called()


def test_unexpected_model_never_calls_provider(connection):
    assert not checks.probe(
        "gemini",
        {"GOOGLE_API_KEY": "dummy", "EVAL_JUDGE_PROVIDER": "gemini", "EVAL_JUDGE_MODEL": "other"},
        None,
    )
    connection.assert_not_called()


@pytest.mark.parametrize("status", [302, 400, 401, 403, 429, 503])
def test_no_redirect_retry_or_sensitive_output(status, connection, capsys):
    response = connection.return_value.getresponse.return_value
    response.status = status
    response.read.return_value = b"private-error"
    assert checks.request("groq", "private-key", True) is None
    connection.assert_called_once_with("api.groq.com", timeout=30)
    connection.return_value.request.assert_called_once()
    method, path, body, headers = connection.return_value.request.call_args.args
    assert method == "POST" and headers["Authorization"] == "Bearer private-key"
    captured = capsys.readouterr()
    assert "private" not in path + body.decode() + captured.out + captured.err
    assert str(status) in captured.out


def test_metadata_uses_header_and_checks_capability(connection):
    item = {"name": "models/" + checks.MODELS["gemini"], "supportedGenerationMethods": []}
    data = {"models": [item]}
    connection.return_value.getresponse.return_value.read.return_value = json.dumps(data)
    assert not checks.listed("gemini", checks.request("gemini", "dummy", False))
    method, path, body, headers = connection.return_value.request.call_args.args
    assert method == "GET" and body is None and "dummy" not in path
    assert headers["x-goog-api-key"] == "dummy"
    item["supportedGenerationMethods"].append("generateContent")
    assert checks.listed("gemini", data)
    assert not checks.listed("groq", {"data": [{"id": checks.MODELS["groq"], "active": False}]})


def test_same_cases_and_schema():
    google, groq = checks.payload("gemini"), checks.payload("groq")
    assert google["contents"][0]["parts"][0]["text"] == groq["messages"][0]["content"]
    schema = groq["response_format"]["json_schema"]
    assert schema["strict"] and schema["schema"] == google["generationConfig"]["responseJsonSchema"]


@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_truncation_wrong_labels_and_missing_reasons(provider):
    schema = Mock()
    schema.model_validate.side_effect = lambda obj: SimpleNamespace(
        verdicts=[SimpleNamespace(**item) for item in obj["verdicts"]]
    )
    items = [{"verdict": "yes", "reason": "Bleu"}, {"verdict": "no", "reason": "Three"}]

    def check(finish=True):
        raw = json.dumps({"verdicts": items})
        if provider == "gemini":
            data = {
                "candidates": [
                    {
                        "content": {"parts": [{"text": raw}]},
                        "finishReason": "STOP" if finish else "MAX_TOKENS",
                    }
                ]
            }
        else:
            data = {
                "model": checks.MODELS[provider],
                "choices": [
                    {
                        "message": {"content": raw},
                        "finish_reason": "stop" if finish else "length",
                    }
                ],
            }
        return checks.check_output(provider, data, schema)

    assert not check(finish=False)
    assert check()
    items.reverse()
    assert not check()
    items.reverse()
    items[0]["reason"] = " "
    assert not check()
    items.pop()
    assert not check()
