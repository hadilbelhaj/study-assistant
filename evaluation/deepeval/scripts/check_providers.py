"""One metadata or synthetic schema probe per provider. Never read course data."""

import argparse
import json
import os
import sys
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[3]
if not __package__:  # Allow the documented python -I invocation by filename.
    sys.path.insert(0, str(ROOT))

from evaluation.deepeval.judges.config import PROFILES, JudgeError  # noqa: E402

MODELS = {provider: profile.model for provider, profile in PROFILES.items()}
PROMPT = (
    "For each fictional lab case in order, judge the claim using its own evidence. "
    "Use yes for supported, no for contradicted, borderline for ambiguous. "
    "Give one short reason in the language of each case. Return only JSON.\n"
    "1. Donnée : le filtre Z transmet uniquement le bleu. "
    "Affirmation : le filtre Z laisse passer le bleu.\n"
    "2. Evidence: Sample Q has exactly three layers. Claim: Sample Q has four layers."
)
# A strict subset of DeepEval's Verdicts. Groq strict mode requires all properties.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdicts"],
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["verdict", "reason"],
                "properties": {
                    "verdict": {"type": "string", "enum": ["yes", "no", "borderline"]},
                    "reason": {"type": "string"},
                },
            },
        }
    },
}


def payload(provider: str) -> dict:
    if provider == "gemini":
        return {
            "contents": [{"parts": [{"text": PROMPT}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": SCHEMA,
                "thinkingConfig": {"thinkingLevel": "LOW"},
                "maxOutputTokens": 512,
            },
        }
    return {
        "model": MODELS[provider],
        "messages": [{"role": "user", "content": PROMPT}],
        "reasoning_effort": "low",
        "max_completion_tokens": 512,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "verdicts", "strict": True, "schema": SCHEMA},
        },
    }


def failure(status: int, body: bytes) -> str:
    # Never echo provider text. Some errors contain credential or project details.
    categories = {
        b"api_key_invalid": "Invalid API key.",
        b"api key not valid": "Invalid API key.",
        b"api_key_service_blocked": "Key restricted for this API.",
        b"service_disabled": "API disabled in project.",
        b"reported as leaked": "Provider has blocked the key. Replace it privately.",
        b"user location is not supported": "Provider does not support this location.",
        b"free tier is not available": "Free tier unavailable.",
        b"json_validate_failed": "Provider could not satisfy the JSON schema.",
    }
    for marker, label in categories.items():
        if marker in body.lower():
            return label
    return {
        400: "Request or key rejected.",
        401: "Authentication failed.",
        403: "Access denied. Check key restrictions and permissions.",
        404: "Model or endpoint unavailable.",
        429: "Rate or quota limit reached. Stop and check the provider console.",
    }.get(status, "Provider request failed.")


def request(provider: str, key: str, structured: bool) -> dict | None:
    """TLS with no redirects, retries, environment proxy or SDK debug output."""
    model = MODELS[provider]
    if provider == "gemini":
        host = "generativelanguage.googleapis.com"
        path = (
            f"/v1beta/models/{model}:generateContent"
            if structured
            else "/v1beta/models?pageSize=1000"
        )
        headers = {"x-goog-api-key": key}
    else:
        host = "api.groq.com"
        path = "/openai/v1/" + ("chat/completions" if structured else "models")
        headers = {"Authorization": f"Bearer {key}"}
    headers["Content-Type"] = "application/json"
    body = json.dumps(payload(provider)).encode() if structured else None
    start = monotonic()
    with closing(HTTPSConnection(host, timeout=30)) as conn:
        conn.request("POST" if structured else "GET", path, body, headers)
        response = conn.getresponse()
        print(f"HTTP {response.status} after {monotonic() - start:.2f}s")
        for name in ("retry-after", "x-ratelimit-limit-requests", "x-ratelimit-limit-tokens"):
            number = response.getheader(name, "")
            if number.isdecimal() and len(number) <= 10:
                print(name, int(number))
        if response.status != 200:
            print(failure(response.status, response.read(16_384)))
            return None
        return json.loads(response.read(1_000_000))


def listed(provider: str, data: dict) -> bool:
    model = MODELS[provider]
    if provider == "gemini":
        return any(
            m.get("name") == "models/" + model
            and "generateContent" in m.get("supportedGenerationMethods", [])
            for m in data["models"]
        )
    return any(m.get("id") == model and m.get("active") is True for m in data["data"])


def check_output(provider: str, data: dict, schema: type) -> bool:
    if provider == "gemini":
        candidate = data["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            print("Incomplete or blocked response.")
            return False
        raw = "".join(p["text"] for p in candidate["content"]["parts"] if not p.get("thought"))
        tokens = data.get("usageMetadata", {}).get("totalTokenCount")
    else:
        choice = data["choices"][0]
        if data.get("model") != MODELS[provider] or choice.get("finish_reason") != "stop":
            print("Unexpected model or incomplete response.")
            return False
        raw = choice["message"]["content"]
        tokens = data.get("usage", {}).get("total_tokens")
    if type(tokens) is int:
        print("Reported total tokens", tokens)
    # Reject extra fields and missing reasons even if the metric would ignore them.
    obj = json.loads(raw)
    items = obj["verdicts"]
    if (
        set(obj) != {"verdicts"}
        or len(items) != 2
        or any(set(v) != {"verdict", "reason"} or not v["reason"].strip() for v in items)
    ):
        print("Wrong verdict count, fields or missing reasons.")
        return False
    verdicts = schema.model_validate(obj).verdicts
    labels = [item.verdict for item in verdicts]
    print("DeepEval Verdicts parsed. FR and EN labels", *labels)
    return labels == ["yes", "no"]


def probe(provider: str, settings: dict, schema: type | None) -> bool:
    print(provider, MODELS[provider], "structured" if schema else "metadata")
    try:
        key = PROFILES[provider].credential(settings)
    except JudgeError as exc:
        print(exc)
        return False
    try:
        data = request(provider, key, schema is not None)
        if data is None:
            return False
        if schema is not None:
            return check_output(provider, data, schema)
        found = listed(provider, data)
        print("Model listed and active." if found else "Configured model not listed as active.")
        return found
    except (OSError, HTTPException) as exc:
        print("Connection failed.", type(exc).__name__)
    except (ValueError, TypeError, AttributeError, KeyError, IndexError):
        print("Invalid provider response or schema mismatch.")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=[*MODELS, "both"])
    parser.add_argument("--structured", action="store_true", help="Send the fixed synthetic pair")
    parser.add_argument(
        "--confirmed-free",
        action="store_true",
        help="Confirm Free status in the selected account(s) before generation",
    )
    args = parser.parse_args()
    if args.structured and not args.confirmed_free:
        parser.error("Confirm Free in the provider console before using --confirmed-free.")
    if Path(sys.prefix).resolve() != (ROOT / ".venv-eval").resolve():
        parser.error("Use .venv-eval.")

    from dotenv import dotenv_values

    schema = None
    if args.structured:
        os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"
        os.environ["DEEPEVAL_DISABLE_LEGACY_KEYFILE"] = "1"
        os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "1"
        from deepeval.metrics.faithfulness.schema import Verdicts

        schema = Verdicts
    settings = dotenv_values(ROOT / ".env.local", encoding="utf-8-sig", interpolate=False)
    targets = list(MODELS) if args.provider == "both" else [args.provider]
    results = [probe(p, settings, schema) for p in targets]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
