"""Run inside the candidate image with read-only model cache and no accounts volume."""

import json
import time

import torch

from rag_study_assistant.config import get_config
from rag_study_assistant.embed import get_embedding_model
from rag_study_assistant.ollama_client import get_ollama_client
from rag_study_assistant.rag import rag_query
from rag_study_assistant.reranker import get_reranker_model

QUESTION = "Quelle différence y a-t-il entre une classe et un objet en Java ?"


def main() -> None:
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable inside the container.")
    client = get_ollama_client()
    name = get_config().generation.model
    if name not in {item.model for item in client.list().models}:
        raise RuntimeError(f"Ollama needs the existing {name} model.")

    start = time.perf_counter()
    torch.cuda.reset_peak_memory_stats()
    # No session, account or conversation store. Only query the existing course index.
    result = rag_query(QUESTION)
    torch.cuda.synchronize()
    elapsed = time.perf_counter() - start
    embedding = get_embedding_model().device
    reranker = get_reranker_model()[1].device
    if embedding.type != "cuda" or reranker.type != "cuda":
        raise RuntimeError("Both the embedder and reranker must run on CUDA.")
    cited = [
        source["id"]
        for source in result["sources"]
        if source.get("page_start") is not None and source.get("source_file")
    ]
    if not result["answer"].strip() or not cited:
        raise RuntimeError("The answer lacked a mapped course citation and page.")
    loaded = next((m for m in client.ps().models if m.model == name), None)
    print(
        json.dumps(
            {
                "gpu": torch.cuda.get_device_name(0),
                "torch": str(torch.__version__),
                "embedding": str(embedding),
                "reranker": str(reranker),
                "torch_peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
                "generator": name,
                "ollama_vram_mib": round((loaded.size_vram or 0) / 2**20) if loaded else None,
                "seconds": round(elapsed, 2),
                "answer_chars": len(result["answer"]),
                "cited_sources": cited,
            }
        )
    )


if __name__ == "__main__":
    main()
