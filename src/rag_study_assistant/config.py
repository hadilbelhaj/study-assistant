"""Central application configuration."""

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class EmbeddingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str
    dimension: int = Field(gt=0)


class GenerationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str


class ChunkingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_size_tokens: int = Field(gt=0)
    chunk_overlap_pct: float = Field(ge=0, lt=1)
    separators: list[str]


class PathsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_dir: Path
    processed_dir: Path


class RetrievalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    top_k: int = Field(gt=0)
    candidate_k: int = Field(gt=0)


class RerankerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str


class QdrantConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    collection: str


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    embedding: EmbeddingConfig
    generation: GenerationConfig
    chunking: ChunkingConfig
    paths: PathsConfig
    retrieval: RetrievalConfig
    reranker: RerankerConfig
    qdrant: QdrantConfig


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    """Load, override, and validate application configuration."""

    config_path = Path("config.yaml")

    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path.resolve()}")

    with config_path.open("r", encoding="utf-8") as file:
        raw_config = yaml.safe_load(file)

    # Infrastructure configuration can be overridden by environment variables.
    raw_config["qdrant"]["url"] = os.getenv(
        "QDRANT_URL",
        raw_config["qdrant"]["url"],
    )

    return AppConfig.model_validate(raw_config)
