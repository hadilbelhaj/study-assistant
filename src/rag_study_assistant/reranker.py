"""Score course excerpts with the Qwen3 reranker's causal yes/no decision."""

from functools import lru_cache

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from rag_study_assistant.config import get_config

MAX_LENGTH = 1024
BATCH_SIZE = 8
RRF_K = 60
INSTRUCTION = (
    "Given a student's question, judge whether this course excerpt "
    "(French or English) contains information needed to answer it"
)
PREFIX = (
    "<|im_start|>system\nJudge whether the Document meets the requirements based on the "
    'Query and the Instruct provided. Note that the answer can only be "yes" or "no".'
    "<|im_end|>\n<|im_start|>user\n"
)
SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


@lru_cache(maxsize=1)
def get_reranker_model():
    """Cache the tokenizer and model together for the lifetime of the process."""
    name = get_config().reranker.model
    tokenizer = AutoTokenizer.from_pretrained(name, padding_side="left")
    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    model = AutoModelForCausalLM.from_pretrained(name, dtype=dtype)
    return tokenizer, model.to(device).eval()


@torch.inference_mode()
def _scores(query: str, chunks: list[dict]) -> list[float]:
    tokenizer, model = get_reranker_model()
    prefix = tokenizer.encode(
        f"{PREFIX}<Instruct>: {INSTRUCTION}\n<Query>: {query}\n<Document>: ",
        add_special_tokens=False,
    )
    suffix = tokenizer.encode(SUFFIX, add_special_tokens=False)
    budget = MAX_LENGTH - len(prefix) - len(suffix)
    if budget < 1:
        raise ValueError("Query and reranker template leave no room for a document")
    labels = tokenizer.convert_tokens_to_ids(["no", "yes"])
    scores = []
    for start in range(0, len(chunks), BATCH_SIZE):
        documents = [c["text"] for c in chunks[start : start + BATCH_SIZE]]
        ids = tokenizer(documents, add_special_tokens=False, truncation=True, max_length=budget)[
            "input_ids"
        ]
        batch = tokenizer.pad(
            {"input_ids": [prefix + doc + suffix for doc in ids]},
            padding=True,
            return_tensors="pt",
            return_attention_mask=True,
        ).to(model.device)
        logits = model(**batch, logits_to_keep=1, use_cache=False).logits[:, -1, labels]
        scores.extend(logits.float().softmax(dim=-1)[:, 1].tolist())
    return scores


def rerank(query: str, chunks: list[dict], top_k: int, *, blend_hybrid: bool = True) -> list[dict]:
    """Expect hybrid-search order, best first. Use one-based ranks and stable ties."""
    if not chunks or top_k <= 0:
        return []
    scores = _scores(query, chunks)
    order = sorted(range(len(chunks)), key=scores.__getitem__, reverse=True)
    ranks = {idx: rank for rank, idx in enumerate(order, 1)}
    results = []
    for i, chunk in enumerate(chunks):
        hybrid_rank = i + 1
        final = 1 / (RRF_K + hybrid_rank) + 1 / (RRF_K + ranks[i]) if blend_hybrid else scores[i]
        results.append(
            {
                **chunk,
                "rerank_score": scores[i],
                "hybrid_rank": hybrid_rank,
                "rerank_rank": ranks[i],
                "final_score": final,
            }
        )
    return sorted(results, key=lambda c: c["final_score"], reverse=True)[:top_k]
