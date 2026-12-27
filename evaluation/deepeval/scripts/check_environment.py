"""Check evaluation imports offline. Run this file in its own Python process."""

import os
import sys
from importlib.metadata import version
from pathlib import Path


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("Network access is disabled during the import check.")


def main() -> None:
    root = Path(__file__).resolve().parents[3]
    if Path(sys.prefix).resolve() != (root / ".venv-eval").resolve():
        raise SystemExit("Use .venv-eval, the isolated evaluation environment.")

    # Keep the SDKs independent of local app credentials and hosted reporting.
    sys.addaudithook(offline)
    for name in (
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENAI_API_KEY",
        "CONFIDENT_API_KEY",
    ):
        os.environ.pop(name, None)
    os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"
    os.environ["DEEPEVAL_DISABLE_LEGACY_KEYFILE"] = "1"
    os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "1"

    from deepeval import models
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric, GEval
    from deepeval.test_case import LLMTestCase
    from google.genai import Client
    from groq import Groq

    print("Python", sys.version.split()[0])
    for package in ("deepeval", "google-genai", "groq", "python-dotenv"):
        print(package, version(package))
    for cls in (
        LLMTestCase,
        FaithfulnessMetric,
        AnswerRelevancyMetric,
        GEval,
        models.DeepEvalBaseLLM,
        models.GeminiModel,
        Client,
        Groq,
    ):
        print("Imported", cls.__module__, cls.__name__)
    print("DeepEval exports GroqModel:", hasattr(models, "GroqModel"))
    print("Import check passed. No authentication or model inference tested.")


if __name__ == "__main__":
    main()
