---
title: "Manual evaluation"
description: "Use these measurements to separate retrieval coverage from the quality of the final answer."
---

Use these measurements to separate retrieval coverage from the quality of the final answer.

## Dataset and method

The local `hybrid-52` run began on 2026-12-24. It used 1,134 indexed chunks,
the hybrid prompt and the [configured models](../config/). Each question ran
independently. The manual evaluator recorded dense, BM25, hybrid and reranked
lists on the same questions. Its answer checks used the production prompt and
a local model review. That review shares the generator's model and can overlook errors.

| Group | Answerable | Missing evidence | Purpose |
| --- | ---: | ---: | --- |
| Development | 19 | 2 | Diagnose failures and select settings |
| Held-out | 30 | 1 | Check the chosen settings on separate questions |

The held-out group retained eight previously measured questions and added 22.
Treat it as a comparison set with prior exposure. The 49 answerable questions
have positive chunk labels. Other passages can also contain valid evidence.
The three missing-evidence prompts have no positive labels. The separate
[DeepEval benchmark](../deepeval/) uses a different set of 30 questions
and an external judge. Its scores do not enter these tables.

## Retrieval results

Each question has equal weight. **Recall@8** counts the fraction of its labeled
chunk IDs in the first eight results. **MRR@8** averages the reciprocal rank of
the first matching ID, with zero for a miss. **Full** counts questions for which
every labeled ID appeared. A result of 1.000 does not establish answer correctness.

| Split | Method | Recall@8 | MRR@8 | Full |
| --- | --- | ---: | ---: | ---: |
| Development | Dense | 97.4% | 0.939 | 18/19 |
| Development | BM25 | 88.6% | 0.870 | 15/19 |
| Development | Hybrid | 100.0% | 0.939 | 19/19 |
| Development | Hybrid + reranking | 100.0% | 0.965 | 19/19 |
| Held-out | Dense | 89.4% | 0.821 | 26/30 |
| Held-out | BM25 | 68.6% | 0.632 | 19/30 |
| Held-out | Hybrid | 87.8% | 0.798 | 25/30 |
| Held-out | Hybrid + reranking | 94.4% | 0.856 | 28/30 |

## Answer checks and failure cases

| Case | Observation in the saved answer run |
| --- | --- |
| `q030` · Java collections | The answer included Stack. A merged source spanned nonconsecutive pages. Inspect the underlying chunk IDs when checking a table. |
| `q023` · Polling | All labels reached the context. The answer cited two unavailable source IDs, S6 and S7. |
| `q027` · XSLT structure | One of three labels reached the context. The answer misnamed the closing part of the stylesheet. |
| `q054` · XSLT priority | No labeled chunk reached the context. The assistant reported insufficient evidence for an answerable question. |

**Exact refusals: 2/3.** The acceptance rule requires the fixed French fallback
and no returned sources. The Java and Wi-Fi cases (`q035`, `q037`) met it.
The English XSLT answer (`q036`) acknowledged missing information in English
with no sources. It failed the wording check. This small set cannot establish a
general refusal rate.

## Evidence and reproducibility

`documentation/tools/hybrid-52.csv` stores one row per question. Each method column holds
the one-based ranks of matching IDs through rank eight. Empty cells mean no match.
`documentation/tools/manual.py` recalculates the tables without exposing answers or PDF text.
The private originals are `evaluation/manual/runs/hybrid-52/results.json` and
`checks.json`. See [Run the manual evaluation](../../how-to/run-evaluations/)
for offline verification and the live retrieval command.

These are snapshot scores. A later development replay produced a different
first-stage ordering while the reranked MRR at ten remained the same to three
decimal places. Compare per-question IDs and the index version before attributing
a change to the model.

Last verified · 2026-12-29
