"""Shared Ollama client configuration."""

import os
from functools import lru_cache

from ollama import Client

# Switching context sizes between rewriting and generation reloads the Ollama runner.
CHAT_CONTEXT_SIZE = 8192


@lru_cache(maxsize=1)
def get_ollama_client() -> Client:
    """Return one shared Ollama client."""

    host = os.getenv(
        "OLLAMA_HOST",
        "http://localhost:11434",
    )

    return Client(host=host)
