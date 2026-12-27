"""The explicit provider selection and frozen settings for one experiment."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[3]
PRIMARY_PROVIDER = "groq"


class JudgeError(RuntimeError):
    """A failed evaluation is not a zero score."""


@dataclass(frozen=True)
class Profile:
    model: str
    key_env: str
    suffix: str

    def credential(self, settings: dict) -> str:
        provider = (settings.get("EVAL_JUDGE_PROVIDER" + self.suffix) or "").lower()
        key = settings.get(self.key_env) or ""
        if (
            PROFILES.get(provider) != self
            or settings.get("EVAL_JUDGE_MODEL" + self.suffix) != self.model
            or not key
            or not key.isascii()
            or not key.isprintable()
            or " " in key
        ):
            raise JudgeError("Missing key or mismatched provider/model. No request sent.")
        return key


# Only add a profile after checking its free tier and structured output independently.
PROFILES = {
    "gemini": Profile("gemini-3.6-flash", "GOOGLE_API_KEY", ""),
    "groq": Profile("openai/gpt-oss-120b", "GROQ_API_KEY", "2"),
}


class JudgeConfig(BaseModel):
    """Local ceilings, not a statement of a provider's current free quota."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, allow_inf_nan=False)

    provider: Literal["gemini", "groq"] = PRIMARY_PROVIDER
    effort: Literal["low", "medium", "high"] = "low"
    timeout_seconds: int = Field(30, ge=1)
    max_retries: int = Field(1, ge=0, le=3)
    max_concurrency: int = Field(1, ge=1, le=2)
    max_requests: int = Field(10, ge=1)
    max_tokens: int = Field(20_000, ge=1)
    requests_per_minute: int = Field(2, ge=1)
    tokens_per_minute: int = Field(6_000, ge=1)
    max_output_tokens: int = Field(1024, ge=1)
