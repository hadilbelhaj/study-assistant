"""Import first in a dedicated .venv-eval process. Importing never starts a run."""

import asyncio
import os
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel

from .config import PROFILES, ROOT, JudgeConfig, JudgeError
from .transport import JudgeTransport

if "deepeval" in sys.modules:
    raise JudgeError("Import evaluation.deepeval.judges.runtime first in a fresh process.")

os.environ.update(
    DEEPEVAL_DISABLE_DOTENV="1",
    DEEPEVAL_DISABLE_LEGACY_KEYFILE="1",
    DEEPEVAL_TELEMETRY_OPT_OUT="1",
    DEEPEVAL_EVAL_MODE="llm",
    DEEPEVAL_RETRY_MAX_ATTEMPTS="1",
    DEEPEVAL_DISABLE_TIMEOUTS="1",  # The HTTP client owns timeouts, including retries.
    DEEPEVAL_FILE_SYSTEM="READ_ONLY",
)
for variable in ("CONFIDENT_API_KEY", "GROQ_LOG", "GROQ_CUSTOM_HEADERS", "TEMPERATURE"):
    os.environ.pop(variable, None)

from deepeval.models import DeepEvalBaseLLM, GeminiModel  # noqa: E402
from google.genai import types  # noqa: E402
from groq import Groq  # noqa: E402


def strict_schema(schema: type[BaseModel]) -> dict:
    """Use the inline, string-reason verdict format validated in Step 3."""

    result = schema.model_json_schema(union_format="primitive_type_array")
    definitions = result.pop("$defs", {})

    def visit(node):
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node.pop("$ref")
                node.update(definitions[ref.removeprefix("#/$defs/")])
            node.pop("default", None)
            node.pop("title", None)
            if node.get("properties", {}).get("reason", {}).get("type") == ["string", "null"]:
                node["properties"]["reason"] = {"type": "string"}
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(result)
    return result


def verdict_prompt(prompt: str) -> str:
    """Align both 4.3.7 verdict templates with the required reason field."""
    for instruction in (
        "Provide a 'reason' ONLY if the answer is 'no' or 'borderline'.",
        "No 'reason' needed for 'yes' verdicts.",
        "Provide 'reason' ONLY for 'no' or 'borderline' verdicts.",
    ):
        prompt = prompt.replace(
            instruction,
            "Include a brief nonempty string reason for EVERY verdict, including yes.",
        )
    return prompt.replace(
        '"verdict": "yes"\n', '"verdict": "yes", "reason": "<brief justification>"\n'
    )


class Judge(DeepEvalBaseLLM):
    """One explicitly selected judge, client and budget, shared by all metrics in a run."""

    def __init__(self, config: JudgeConfig, *, confirmed_free: bool = False):
        if confirmed_free is not True:
            raise JudgeError("Confirm the selected project is on a free plan first.")
        if Path(sys.prefix).resolve() != (ROOT / ".venv-eval").resolve():
            raise JudgeError("Use .venv-eval.")
        self.config = config
        self.profile = PROFILES[config.provider]
        self._transport = JudgeTransport(config, self.profile)
        self._http = httpx.Client(
            transport=self._transport,
            timeout=config.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
        )
        try:
            super().__init__(self.profile.model)
        except Exception:
            self._http.close()
            raise JudgeError(
                f"Cannot initialize {config.provider}. Check the pinned settings."
            ) from None

    def load_model(self):
        settings = dotenv_values(ROOT / ".env.local", encoding="utf-8-sig", interpolate=False)
        key = self.profile.credential(settings)
        cfg = self.config
        if cfg.provider == "gemini":
            return GeminiModel(
                model=self.profile.model,
                api_key=key,
                use_vertexai=False,
                http_options=types.HttpOptions(
                    base_url="https://generativelanguage.googleapis.com",
                    api_version="v1beta",
                    timeout=cfg.timeout_seconds * 1000,
                    retry_options=types.HttpRetryOptions(attempts=1),
                    httpx_client=self._http,
                ),
                generation_kwargs={
                    "max_output_tokens": cfg.max_output_tokens,
                    "thinking_config": {"thinking_level": cfg.effort.upper()},
                },
            )
        return Groq(
            api_key=key,
            base_url="https://api.groq.com",
            http_client=self._http,
            timeout=cfg.timeout_seconds,
            max_retries=0,
        )

    def get_model_name(self) -> str:
        return f"{self.config.provider}/{self.profile.model}"

    def supports_log_probs(self) -> bool:
        return False

    def supports_structured_outputs(self) -> bool:
        return True

    def _groq(self, prompt: str, schema: type[BaseModel] | None):
        kwargs = {}
        if schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__.lower(),
                    "strict": True,
                    "schema": strict_schema(schema),
                },
            }
        response = self.model.chat.completions.create(
            model=self.profile.model,
            messages=[{"role": "user", "content": prompt}],
            reasoning_effort=self.config.effort,
            max_completion_tokens=self.config.max_output_tokens,
            **kwargs,
        )
        raw = response.choices[0].message.content
        return schema.model_validate_json(raw, extra="forbid") if schema else raw

    def generate(self, prompt: str, schema: type[BaseModel] | None = None):
        if not isinstance(prompt, str) or not prompt.strip():
            raise JudgeError("The evaluation judge requires a nonempty text prompt.")
        try:
            if schema and schema.__name__ == "Verdicts":
                prompt = verdict_prompt(prompt)
            if self.config.provider == "gemini":
                result, _ = self.model.generate(prompt, schema=schema)
            else:
                result = self._groq(prompt, schema)
            if not isinstance(result, schema or str) or not result:
                raise JudgeError("Missing or invalid structured output.")
            return result
        except Exception as exc:
            # Never forward SDK exceptions, which can contain prompts or credentials.
            # In particular, a TypeError would make DeepEval retry without the schema.
            cause = exc
            while cause is not None and not isinstance(cause, JudgeError):
                cause = cause.__cause__
            message = (
                str(cause)
                if cause
                else f"Request or output validation failed ({type(exc).__name__})."
            )
            raise JudgeError(f"{self.get_model_name()} · {message}") from None

    async def a_generate(self, prompt: str, schema: type[BaseModel] | None = None):
        return await asyncio.to_thread(self.generate, prompt, schema)

    def report(self) -> dict:
        """Safe run metadata for the later experiment writer. No text or credentials."""
        attempts = self._transport.attempts
        return {
            "judge": self.get_model_name(),
            "deepeval": version("deepeval"),
            "config": self.config.model_dump(),
            "requests": len(attempts),
            "tokens_reported": sum(item.tokens or 0 for item in attempts),
            "tokens_budgeted": sum(item.charged for item in attempts),
            "attempts": [asdict(item) for item in attempts],
        }

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self._http.close()
