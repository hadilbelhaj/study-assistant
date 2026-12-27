---
title: "Architecture"
description: "Follow the two paths that turn a course PDF into a cited answer."
---

Follow the two paths that turn a course PDF into a cited answer.

```mermaid
flowchart TD
    PDF[Course PDFs] --> D[Docling and HybridChunker]
    D --> J[JSONL with page ranges]
    J --> I[Qwen embeddings and BM25]
    I --> Q[(Qdrant)]
    UI[Browser] --> A[FastAPI]
    A <--> R[(Redis sessions and temporary chats)]
    A <--> S[(SQLite accounts, chats and feedback)]
    A --> G{Small talk?}
    G -->|Yes| T[Fixed reply]
    G -->|No| W[Question or rewritten follow-up]
    W --> Q
    Q -->|Hybrid RRF, up to 32| K[Qwen reranking and rank fusion]
    K -->|Up to 8| C[Build labeled context]
    C --> O[Ollama qwen2.5:7b]
    O --> M[Match source IDs to passages]
    M --> UI
```

## What runs before a question

A PDF has a stable identity even if you rename it. `ingest.get_document_id`
hashes its bytes. `ingest.main` checks the hash against `already_processed.json`.
The same bytes under a different course can therefore be skipped.
`resolve_metadata` uses the path and filename, while `get_page_range` uses
Docling provenance. `chunk_document` keeps headings and page ranges when available.

The host runs `scripts.index_qdrant` separately. It reads JSONL, embeds text and
upserts points. The API never scans the PDF directory at startup. New PDFs,
changed text and deleted files need an explicit index maintenance plan.
See [ADR 0001](../../decisions/0001-passage-identity/).

## What runs for each question

`api.main.chat_endpoint` serializes inference with a process-local lock.
Invitation chats use Redis keys scoped to a session and conversation. Registered
users read account-owned messages from SQLite. Both paths call `rag.rag_query`.
The CLI also calls this function, but it needs a reachable Redis endpoint.

`router.detect_smalltalk` handles short greetings without model inference. If
a previous user message was a course question, `query_rewriter.rewrite_query`
sends up to ten recent messages to Ollama. An empty or failed rewrite falls
back to the original question. The original wording still determines the
answer language. Search receives the resulting standalone query.

The [retrieval pipeline](../retrieval/) builds a labeled evidence block.
`generate.generate` calls the host Ollama model unless no usable excerpts remain.
FastAPI returns an answer and matching source metadata. For accounts it saves the
turn after generation, so a slow model need not hold a database transaction.

## What persists

A registered conversation expires 30 days after creation. `database.py` sets
that deadline. `AccountHistory` filters expired conversations immediately.
The API purges expired rows at startup and hourly. A regenerated answer may have
an older rated version. The user sees the latest version, and the owner can review
the earlier feedback until deletion or expiry. Invitation history instead keeps
up to 20 messages with a 24-hour inactivity limit. The session can expire sooner.

The chat corpus is shared. Account ownership separates history and feedback.
The chat request schema exposes no per-account document filter. Only share
courses that all authorized readers may access.

Last verified · 2026-12-27
