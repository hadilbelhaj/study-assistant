---
title: "0004 · Group adjacent evidence and preserve IDs"
description: "Keep neighboring course passages readable while retaining their identities."
---

Keep neighboring course passages readable while retaining their identities.

## Context

One explanation can span multiple chunks. A citation needs to survive grouping.

## Decision

`context.build_context` chooses unique chunks by relevance within an estimated
budget. It sorts selected chunks by document position and merges adjacent
members before assigning source labels. `_render` retains every chunk ID.

## Alternatives considered

Sending passages in score order alone can separate a rule from its example.
Keeping only the first ID would hide the remaining evidence during evaluation.

## Consequences

A single label can cover several chunks and a broad page range. Checking the
source list alone cannot establish which member supports a claim.

## Evidence

`tests/test_context.py` checks source metadata. The [manual Java case](../../reference/evaluation/#answer-checks-and-failure-cases)
shows the page-range limitation.

Last verified · 2026-12-27
