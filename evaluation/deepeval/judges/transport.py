"""Count actual HTTP attempts, including retries, for a single judge run."""

import json
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from threading import BoundedSemaphore, Lock

import httpx

from .config import JudgeConfig, JudgeError, Profile


@dataclass
class Attempt:
    started: float
    reserved: int
    status: int | None = None
    tokens: int | None = None
    elapsed: float = 0
    error_tags: list[str] | None = None

    @property
    def charged(self) -> int:
        return self.reserved if self.tokens is None else self.tokens


def retry_delay(value: str | None, retry: int) -> float:
    minimum = 2**retry
    if not value:
        return minimum
    try:
        seconds = float(value)
    except ValueError:
        seconds = parsedate_to_datetime(value).timestamp() - time.time()
    return max(minimum, seconds)


class JudgeTransport(httpx.BaseTransport):
    """The only retry layer. Both SDKs use the same synchronous HTTP client policy."""

    def __init__(self, config: JudgeConfig, profile: Profile):
        self.config, self.profile = config, profile
        self.inner = httpx.HTTPTransport(retries=0, trust_env=False)
        self.attempts: list[Attempt] = []
        self._slots = BoundedSemaphore(config.max_concurrency)
        self._lock = Lock()
        self._stopped = False

    def close(self):
        self.inner.close()

    def _reserve(self, estimate: int) -> Attempt:
        cfg = self.config
        if estimate > cfg.tokens_per_minute:
            raise JudgeError("Single request exceeds the local per-minute token ceiling.")
        while True:
            with self._lock:
                if self._stopped:
                    raise JudgeError("Provider limit reached. Stop this run and check quotas.")
                if len(self.attempts) >= cfg.max_requests:
                    raise JudgeError("Local request budget exhausted.")
                if sum(a.charged for a in self.attempts) + estimate > cfg.max_tokens:
                    raise JudgeError("Local token budget exhausted.")
                now = time.monotonic()
                recent = [a for a in self.attempts if now - a.started < 60]
                if (
                    len(recent) < cfg.requests_per_minute
                    and sum(a.charged for a in recent) + estimate <= cfg.tokens_per_minute
                ):
                    attempt = Attempt(now, estimate)
                    self.attempts.append(attempt)
                    return attempt
                wait = recent[0].started + 60 - now
            time.sleep(wait)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        model = self.profile.model
        gemini = self.config.provider == "gemini"
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            if gemini
            else "https://api.groq.com/openai/v1/chat/completions"
        )
        if request.method != "POST" or str(request.url) != endpoint:
            raise JudgeError("Unexpected judge destination. Request blocked.")
        if not gemini and json.loads(request.content).get("model") != model:
            raise JudgeError("Unexpected Groq model. Request blocked.")
        # Include the serialized schema and reserve the full output allowance.
        estimate = len(request.content) + self.config.max_output_tokens
        with self._slots:
            for retry in range(self.config.max_retries + 1):
                attempt = self._reserve(estimate)
                try:
                    response = self.inner.handle_request(request)
                    attempt.status = response.status_code
                    response.read()
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    attempt.elapsed = time.monotonic() - attempt.started
                    if retry == self.config.max_retries:
                        raise JudgeError("Judge connection failed.") from None
                    time.sleep(2**retry)
                    continue
                except httpx.TransportError:
                    attempt.elapsed = time.monotonic() - attempt.started
                    raise JudgeError("HTTP transport failed. Generation status unknown.") from None
                attempt.elapsed = time.monotonic() - attempt.started

                if attempt.status == 200:
                    self._validate(response.json(), attempt, gemini)
                    return response
                # Keep fixed diagnostic tags, never provider text, keys or echoed prompts.
                markers = (
                    "json_validate_failed",
                    "invalid_request_error",
                    "schema",
                    "unsupported",
                    "required",
                    "additionalproperties",
                    "type",
                    "enum",
                    "strict",
                    "null",
                    "too complex",
                    "reason",
                    "invalid json",
                    "failed to generate",
                    "grammar",
                    "model",
                    "tool use",
                    "capacity",
                    "overloaded",
                    "high demand",
                    "unavailable",
                    "deadline",
                    "timeout",
                    "resource_exhausted",
                    "quota",
                    "rate limit",
                )
                attempt.error_tags = [s for s in markers if s.encode() in response.content.lower()]
                if attempt.status in (402, 429):
                    with self._lock:
                        self._stopped = True
                    raise JudgeError(f"HTTP {attempt.status}. Stop and check provider quotas.")
                if attempt.status == 400 and b"schema" in response.content.lower():
                    raise JudgeError("HTTP 400. Provider reported a schema error.")
                if attempt.status in (408, 500, 502, 503, 504) and retry < self.config.max_retries:
                    delay = retry_delay(response.headers.get("retry-after"), retry)
                    if delay <= self.config.timeout_seconds:
                        time.sleep(delay)
                        continue
                raise JudgeError(f"Judge rejected request (HTTP {attempt.status}).")
        raise JudgeError("Retry budget exhausted.")

    def _validate(self, data: dict, attempt: Attempt, gemini: bool):
        if gemini:
            tokens = data.get("usageMetadata", {}).get("totalTokenCount")
            model = data.get("modelVersion")
            complete = data.get("candidates", [{}])[0].get("finishReason") == "STOP"
        else:
            tokens = data.get("usage", {}).get("total_tokens")
            model = data.get("model")
            complete = data["choices"][0].get("finish_reason") == "stop"
        if type(tokens) is int and tokens > 0:
            with self._lock:
                attempt.tokens = tokens
        if model != self.profile.model:
            raise JudgeError("Missing or mismatched model in provider response.")
        if not complete:
            raise JudgeError("Incomplete or blocked judge output.")
