"""Replay recorded ranks and source layouts without text, model weights or services."""

import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from documentation.tools import judge_results, manual
from evaluation.manual.answer_checks import citation_ids

FIXTURE = Path(__file__).with_name("replay-v1.json")
REFUSAL = "Ce n'est pas dans vos documents fournis."
POOL = 32
K = 8


def export() -> dict:
    """Reconstruct the numeric inputs locally, only from the verified private originals."""
    saved = manual.ROOT / "evaluation/manual/runs/hybrid-52"
    graded = manual.ROOT / "evaluation/deepeval/results/v1-benchmark"
    if manual.snapshot(saved) != manual.SNAPSHOT.read_text("utf8"):
        raise ValueError("Manual baseline differs from the public record.")
    if judge_results.snapshot(graded) != judge_results.SNAPSHOT.read_text("utf8"):
        raise ValueError("DeepEval baseline differs from the public record.")

    retrieval = {}
    for row in json.loads((saved / "results.json").read_bytes())["cases"]:
        q, trace = row["case"], row["retrieval"]
        if not q["answerable"]:
            continue
        pool = [p["id"] for p in trace["stages"]["rrf"]]
        retrieval[q["id"]] = {
            "qwen": [int(trace["payloads"][uid]["rerank_rank"]) for uid in pool],
            "relevant": [i for i, uid in enumerate(pool, 1) if uid in q["relevant_chunk_ids"]],
        }

    generation = {}
    for row in json.loads((graded / "report.json").read_bytes())["cases"]:
        obs = row["observed"]
        generation[row["id"]] = {
            "groups": [len(s["chunk_ids"]) for s in obs["context_sources"]],
            "cited": [int(s[1:]) for s in obs["cited_ids"]],
            "fallback": int(obs["actual_output"] == REFUSAL),
        }
    return {"retrieval": retrieval, "generation": generation}


def rerank(uid, data):
    """Only the two model/search boundaries are fixed. Exercise production rank fusion."""
    from rag_study_assistant import reranker, retrieve

    order = data["qwen"]
    if sorted(order) != list(range(1, POOL + 1)):
        raise ValueError(f"{uid}: invalid Qwen permutation")
    points = [SimpleNamespace(id=str(i), score=1 / i, payload={}) for i in range(1, POOL + 1)]

    def scores(query, chunks):
        # Only the order matters for RRF. Larger scores represent earlier Qwen ranks.
        return [1 / order[int(c["id"]) - 1] for c in chunks]

    with (
        patch.object(retrieve, "hybrid_search", return_value=points) as search,
        patch.object(reranker, "_scores", scores),
    ):
        result = retrieve.retrieve_stages(uid)
    search.assert_called_once_with(query=uid, limit=POOL, candidate_k=POOL, metadata_filter=None)
    ranked = [int(c["id"]) for c in result["reranked"]]
    if len(set(ranked)) != K or len(ranked) != K or not set(ranked) <= set(range(1, POOL + 1)):
        raise ValueError(f"{uid}: invalid top eight")
    return [i for i, point in enumerate(ranked, 1) if point in data["relevant"]]


def generate(uid, data):
    """Preserve block boundaries and citation labels. Never store real model answers."""
    from rag_study_assistant import generate as generator

    groups, cited = data["groups"], data["cited"]
    if (
        sum(groups) != K
        or min(groups) < 1
        or not set(cited) <= set(range(1, len(groups) + 1))
        or data["fallback"] not in (0, 1)
        or (data["fallback"] and cited)
    ):
        raise ValueError(f"{uid}: invalid source layout")
    chunks, expected, markers = [], {}, []
    for doc, size in enumerate(groups, 1):
        ids = [f"{doc}-{i}" for i in range(size)]
        markers.append(f"[S{doc}]")
        markers.extend(f"<chunk-{key}>" for key in ids)
        if doc in cited:
            expected[f"S{doc}"] = ids
        for i, key in enumerate(ids):
            chunks.append(
                dict(id=key, source_file=f"{doc}.pdf", chunk_index=i, text=f"<chunk-{key}>")
            )
    reply = REFUSAL if data["fallback"] else "Example answer. " + "".join(f"[S{i}]" for i in cited)
    with patch.object(generator, "get_ollama_client") as client:
        client.return_value.chat.return_value = {"message": {"content": reply}}
        result = generator.generate("Explain this example.", chunks)
        client.return_value.chat.assert_called_once()
        prompt = client.return_value.chat.call_args.kwargs["messages"][-1]["content"]
    if re.findall(r"\[S\d+\]|<chunk-\d+-\d+>", prompt) != markers:
        raise ValueError(f"{uid}: evidence or labels changed in the generation prompt")
    sources = result["sources"]
    actual = {s["id"]: s["chunk_ids"] for s in sources}
    if actual != expected or len(actual) != len(sources):
        raise ValueError(f"{uid}: citation-to-chunk mapping changed")
    return delivery(result["answer"], sources)


def delivery(answer, sources):
    citations = citation_ids(answer, sources)
    if not answer.strip() or citations["invalid_ids"]:
        raise ValueError("Empty answer or unresolved source label.")
    return {
        "citation": int(bool(citations["cited_ids"])),
        "refusal": int(answer == REFUSAL and not sources),
    }
