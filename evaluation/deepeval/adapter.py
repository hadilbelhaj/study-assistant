"""Observe one local rag_query call in a dedicated, sequential evaluation process.

The scoped observers temporarily replace module functions. Never run this in the
API server. Only the question and any explicitly authored history enter the app.
"""

from threading import Lock
from time import perf_counter
from unittest.mock import patch

from evaluation.deepeval.goldens import Question, Record
from evaluation.manual.answer_checks import citation_ids

_busy = Lock()


class Observation(Record):
    """Application outputs only. Join the reference separately at grading time."""

    case_id: str
    input: str
    retrieval_query: str
    hybrid: list[dict]
    reranked: list[dict]
    retrieval_context: list[str]
    context_sources: list[dict]
    dropped: int
    estimated_tokens: int
    actual_output: str
    returned_sources: list[dict]
    cited_ids: list[str]
    invalid_ids: list[str]
    exact_fallback: bool
    latency_seconds: float

    def judge_inputs(self, case: Question) -> dict:
        """Arguments for DeepEval's LLMTestCase, without loading or calling a judge."""
        if not case.verified or case.id != self.case_id or case.question != self.input:
            raise ValueError("Observation and approved question do not match.")
        return {
            "input": self.input,
            "actual_output": self.actual_output,
            "expected_output": case.expected_answer,
            "retrieval_context": self.retrieval_context,
        }


def _blocks(context: dict, ranked: list[dict]) -> list[str]:
    """Preserve the exact rendered blocks, including merged passages and labels."""
    by_id = {c["id"]: c["text"].strip() for c in ranked}
    remaining = context["context"]
    blocks = []
    for source in context["sources"]:
        header, separator, rest = remaining.partition("\n")
        body = "\n\n".join(by_id[uid] for uid in source["chunk_ids"])
        if (
            not separator
            or not header.startswith(f"[{source['id']}] ")
            or not rest.startswith(body)
        ):
            raise ValueError("Cannot align rendered evidence to chunk IDs.")
        blocks.append(header + separator + body)
        remaining = rest[len(body) :].removeprefix("\n\n")
    if "\n\n".join(blocks) != context["context"]:
        raise ValueError("Incomplete capture of the generation context.")
    return blocks


def capture(case: Question) -> Observation:
    """Run once with caller-managed history. Failures propagate without a grade."""
    if not case.verified:
        raise ValueError("Only approved questions can be collected.")
    if not _busy.acquire(blocking=False):
        raise RuntimeError("Collect one question at a time.")
    try:
        return _observe(case)
    finally:
        _busy.release()


def _observe(case: Question) -> Observation:
    from rag_study_assistant import generate, rag, retrieve

    history = [
        {"role": role, "content": getattr(turn, role)}
        for turn in case.history
        for role in ("user", "assistant")
    ]
    rerank = retrieve.rerank
    build = generate.build_context
    retrieval_query = None
    candidates = []
    ranked = []
    context = None

    def observe_ranking(query, chunks, **kwargs):
        nonlocal retrieval_query, candidates, ranked
        retrieval_query, candidates = query, chunks
        ranked = rerank(query=query, chunks=chunks, **kwargs)
        return ranked

    def observe_context(chunks, **kwargs):
        nonlocal context
        context = build(chunks, **kwargs)
        return context

    with (
        patch.object(retrieve, "rerank", observe_ranking),
        patch.object(generate, "build_context", observe_context),
    ):
        start = perf_counter()
        result = rag.rag_query(case.question, history=history)
        elapsed = perf_counter() - start

    if retrieval_query is None or (ranked and context is None):
        raise ValueError("The application bypassed the expected course retrieval path.")
    if not result["answer"].strip():
        raise ValueError("The application returned an empty answer.")
    if context is None:  # An empty result returns the fallback before context assembly.
        context = {"context": "", "sources": [], "estimated_tokens": 0, "dropped": 0}
    return Observation(
        case_id=case.id,
        input=case.question,
        retrieval_query=retrieval_query,
        hybrid=[{"id": c["id"], "hybrid_score": c["hybrid_score"]} for c in candidates],
        reranked=[
            {k: c[k] for k in ("id", "hybrid_rank", "rerank_rank", "rerank_score", "final_score")}
            for c in ranked
        ],
        retrieval_context=_blocks(context, ranked),
        context_sources=context["sources"],
        dropped=context["dropped"],
        estimated_tokens=context["estimated_tokens"],
        actual_output=result["answer"],
        returned_sources=result["sources"],
        exact_fallback=result["answer"] == generate.NO_ANSWER and not result["sources"],
        latency_seconds=elapsed,
        **citation_ids(result["answer"], context["sources"]),
    )
