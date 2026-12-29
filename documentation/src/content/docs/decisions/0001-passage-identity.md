---
title: "0001 · Keep passages outside the index"
description: "Preserve the link between a retrieved point and its original PDF."
---

Preserve the link between a retrieved point and its original PDF.

## Context

A course question may require checking a table on a specific page. A vector
alone cannot tell a reader which passage produced it.

## Decision

Use Docling's hybrid chunker with the embedding tokenizer. Write contextualized
chunks to JSONL with page provenance. Hash PDF bytes and derive each ID from
the document hash, chunk position and text. See `ingest.make_chunk_id` and `save_chunks`.

## Alternatives considered

An index-only representation would make inspection and rebuilding depend on
the running vector database. Random IDs would also invalidate labels on each identical run.

## Consequences

Unchanged chunks have repeatable IDs. A changed chunk can require relabeling.
The operator must manage old points and the processed-document list.

## Evidence

`tests/test_ingest.py` checks deterministic IDs, page ranges and JSONL output.
The [manual evaluation](../../reference/evaluation/) scores exact IDs.

Last verified · 2026-12-27
