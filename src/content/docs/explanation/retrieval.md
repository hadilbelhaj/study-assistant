---
title: "From a query to a citation"
description: "Trace the changes in rank, order and identity that occur before a passage becomes a citation."
---

Trace the changes in rank, order and identity that occur before a passage becomes a citation.

## Two independent rankings

A question can name a literal identifier such as `PreparedStatement` or describe
the problem in other words. `embed.py` normalizes both text and query vectors
using the same Sentence Transformer. It adds no separate query instruction.
`qdrant_storage.hybrid_search` requests dense cosine search and sparse BM25 search
with the same optional filter. The collection indexes `course`, `study_year`
and `semester`. `rag_query` accepts a filter in Python. The web endpoint supplies none.

Qdrant combines the two rankings with reciprocal rank fusion (RRF).
`retrieve_stages` requests up to 32 candidates in each search and keeps up to
32 fused candidates for Qwen. Raw similarity scores from those two methods
have different scales. Fusion uses positions instead.

## The second blend

`reranker._scores` formats the question with each passage, reserves space for
the template and truncates the passage to fit a 1,024-token input. In batches
of eight it compares the final `yes` and `no` logits. The softmax score orders
the passages. It is not a calibrated probability that an answer will be correct.

`reranker.rerank` uses one-based ranks. For a hybrid rank `h` and a Qwen rank
`q`, the final score is `1 / (60 + h) + 1 / (60 + q)`. This rule belongs to
the second blend. Qdrant performs the first fusion internally. A missing candidate
cannot return at this stage. A candidate favored by just one ranker can still
miss the cutoff. See [ADR 0003](../../decisions/0003-rank-blend/).

## A source label is local to one answer

The generator takes up to eight selected chunks. `context.build_context`
removes duplicate IDs and admits whole chunks in relevance order, estimating
three characters per token including headers. It skips a chunk that exceeds
the remaining 5,000-token budget. This estimate differs from Ollama's tokenizer.

It then sorts by document and passage order, merges adjacent chunks from the
same source and labels the resulting blocks `S1`, `S2` and so on. The first
label need not be the highest-ranked hit. Each block keeps its member IDs.

`generate.generate` prompts the model to cite claims and treats excerpts as
evidence. Its response parser looks for standalone `S` followed by digits,
even outside brackets. It returns only matching blocks. It neither verifies
the claim nor forces a missing citation. The application can therefore return
a plausible answer with no sources. See [manual failure cases](../../reference/evaluation/#answer-checks-and-failure-cases).

Last verified · 2026-12-27
