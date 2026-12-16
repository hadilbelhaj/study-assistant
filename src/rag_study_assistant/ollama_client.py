"""Shared Ollama client configuration."""

import os
from functools import lru_cache

from ollama import Client


@lru_cache(maxsize=1)
def get_ollama_client() -> Client:
    """Return one shared Ollama client."""

    host = os.getenv(
        "OLLAMA_HOST",
        "http://localhost:11434",
    )

    return Client(host=host)
