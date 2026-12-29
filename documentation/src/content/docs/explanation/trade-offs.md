---
title: "Design trade-offs"
description: "Understand what each design choice buys you and where its limits become visible."
---

Understand what each design choice buys you and where its limits become visible.

| Choice | Benefit | Cost or failure mode |
| --- | --- | --- |
| [Stable JSONL passages](../../decisions/0001-passage-identity/) | You can trace a search result to the input file and rebuild the index. | Changing tokenization can invalidate labels. Updating a PDF can leave old points. |
| [Dense and lexical retrieval](../../decisions/0002-hybrid-search/) | The retriever can match paraphrases and exact identifiers. | Combining two lists can lower a strong dense result. |
| [A second rank blend](../../decisions/0003-rank-blend/) | Qwen can promote relevant passages while hybrid rank retains influence. | Each candidate costs another model comparison. An absent candidate stays absent. |
| [Grouped evidence](../../decisions/0004-context/) | Nearby definitions and examples can share a source. | A broad page range can hide gaps. A source ID cannot validate an individual claim. |
| [Host inference and separate stores](../../decisions/0005-local-state/) | Model weights, index files and account data have independent lifetimes. | A fresh clone needs provisioning. A single API process queues simultaneous questions. |

## Why a retrieval gain can leave an answer wrong

The [manual benchmark](../../reference/evaluation/) records label coverage at
retrieval and source IDs in the final answer. The polling example recovered
all labels but cited unavailable IDs. The XSLT priority example missed the
labeled evidence before generation. The first failure needs a citation check.
The second needs a candidate and rank trace. Combining them in one quality
number would hide which component to investigate.

The model receives instructions to ignore instructions inside excerpts.
That prompt offers no access control. A student with an account can query
the shared course collection. Private conversations and private documents
are separate design problems.

Last verified · 2026-12-27
