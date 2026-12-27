"""Collect the three approved development pilot cases locally, without a judge."""

import hashlib
import json
import os
from contextlib import closing
from importlib.metadata import version
from pathlib import Path

from evaluation.deepeval.adapter import Observation, capture
from evaluation.deepeval.goldens import DIRECTORY, Question, load_frozen

PILOT = ("g001", "g002", "g011")
OUTPUT = DIRECTORY.parent.parent / "results/v1-dev-pilot"


def describe_run() -> dict:
    """Check local services and fingerprint the pipeline before generation."""
    from huggingface_hub.constants import HF_HUB_CACHE

    from evaluation.manual.evaluate_answers import corpus_hash
    from rag_study_assistant import rag
    from rag_study_assistant.config import get_config
    from rag_study_assistant.ollama_client import get_ollama_client
    from rag_study_assistant.qdrant_storage import get_qdrant_client

    cfg = get_config()
    frozen = json.loads((DIRECTORY / "local/v1/manifest.json").read_text("utf8"))
    with closing(get_qdrant_client()) as client:
        ids = corpus_hash(client, cfg.qdrant.collection)
    if ids != frozen["corpus_ids_sha256"]:
        raise ValueError("Qdrant and the v1 corpus have different chunk IDs.")
    models = get_ollama_client().list().models
    model = next((m for m in models if m.model == cfg.generation.model), None)
    if not model or not model.digest:
        raise ValueError("Configured generation model unavailable locally.")
    revisions = {}
    for name in (cfg.embedding.model, cfg.reranker.model):
        repo = Path(HF_HUB_CACHE) / ("models--" + name.replace("/", "--"))
        revisions[name] = (repo / "refs/main").read_text().strip()
    code = hashlib.sha256()
    for file in sorted(Path(rag.__file__).parent.glob("*.py")):
        code.update(file.name.encode())
        code.update(file.read_bytes())
    return {
        "dataset": "v1/dev",
        "dataset_sha256": frozen["splits"]["dev"]["sha256"],
        "case_ids": list(PILOT),
        "collection": cfg.qdrant.collection,
        "corpus_ids_sha256": ids,
        "retrieval": cfg.retrieval.model_dump(),
        "metadata_filter": None,
        "cached_revisions": revisions,
        "ollama_model": model.model,
        "ollama_digest": model.digest,
        "pipeline_sha256": code.hexdigest(),
        "versions": {
            k: version(k)
            for k in ("torch", "sentence-transformers", "transformers", "qdrant-client", "ollama")
        },
    }


def _write(path: Path, data: bytes) -> None:
    """Publish only a complete checkpoint. Run one writer per directory."""
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def collect(cases: list[Question], folder: Path) -> None:
    if tuple(c.id for c in cases) != PILOT or not all(c.verified for c in cases):
        raise ValueError("Expected the three approved pilot questions in order.")
    folder.mkdir(parents=True, exist_ok=True)
    path, manifest = folder / "answers.jsonl", folder / "manifest.json"
    saved = path.read_bytes() if path.exists() else b""
    lines = saved.splitlines()
    if len(lines) > len(cases) or (saved and not saved.endswith(b"\n")):
        raise ValueError("Unexpected or incomplete pilot checkpoint.")
    for case, line in zip(cases, lines, strict=False):
        obs = Observation.model_validate_json(line)
        if (obs.case_id, obs.input) != (case.id, case.question) or not obs.actual_output.strip():
            raise ValueError("Checkpoint does not match the approved questions.")
    if saved and not manifest.exists():
        raise ValueError("Missing pilot manifest.")
    if manifest.exists():
        previous = json.loads(manifest.read_bytes())
        if previous["case_ids"] != list(PILOT):
            raise ValueError("Unexpected pilot manifest.")
        if len(lines) == len(cases):
            print("Pilot already complete. No service calls.")
            return
        if previous != describe_run():
            raise ValueError("Run settings changed. Preserve the existing checkpoint.")
    else:
        _write(manifest, json.dumps(describe_run(), indent=2).encode() + b"\n")
    for case in cases[len(lines) :]:
        print(f"Collecting {case.id}", flush=True)
        obs = capture(case)
        if (obs.case_id, obs.input) != (case.id, case.question) or not obs.actual_output.strip():
            raise ValueError("Unexpected application observation.")
        saved += obs.model_dump_json().encode() + b"\n"
        _write(path, saved)
        print(f"Saved {case.id} in {obs.latency_seconds:.2f}s", flush=True)


def local_only() -> None:
    # Limit this standalone process to the local stack and downloaded model files.
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        QDRANT_URL="http://127.0.0.1:6333",
        OLLAMA_HOST="http://127.0.0.1:11434",
        NO_PROXY="localhost,127.0.0.1",
    )


def main() -> None:
    local_only()
    approved = {c.id: c for c in load_frozen("dev")}
    collect([approved[uid] for uid in PILOT], OUTPUT)


if __name__ == "__main__":
    main()
