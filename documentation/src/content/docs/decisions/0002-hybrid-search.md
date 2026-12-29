---
title: "0002 · Search dense and sparse vectors in Qdrant"
description: "Give course terminology and paraphrases separate routes into the candidate pool."
---

Give course terminology and paraphrases separate routes into the candidate pool.

## Context

A short technical term can matter as much as the meaning of the full question.

## Decision

Store a dense cosine vector and a sparse BM25 representation on each Qdrant point.
Use the same filters and native RRF for both prefetches in `qdrant_storage.hybrid_search`.

## Alternatives considered

Dense-only search lacks an explicit word-matching path. BM25 alone misses some
paraphrases. Maintaining a separate lexical index would introduce another
place to synchronize IDs and filters.

## Consequences

Both searches share the point payload. Fusion can demote a strong result from
one method. In the saved test split, dense alone recovered more labeled evidence
than hybrid search before reranking.

## Evidence

[Manual retrieval results](../../reference/evaluation/#retrieval-results) compare
all four methods on the same split. `tests/test_retrieval.py` checks filter forwarding.

Last verified · 2026-12-27
