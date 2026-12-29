---
title: Check for RAG regressions
description: Replay saved rankings in CI and compare new local results with the two published benchmarks.
---

Check whether a change loses evidence, breaks citations or lowers answer quality.

## Replay the offline checks

From the repository root, use the application environment with the test dependencies.
You can run this check without the private course files, services or API keys.

```powershell
.\.venv\Scripts\python.exe -m evaluation.regression
```

Expect a table by split and stage. A passing run ends with
`No regression detected.` On GitHub, open the workflow summary or
**Python tests → Check RAG ranking and generation behavior offline**.

- For 49 answerable [manual questions](../../reference/evaluation/), the
  replay fixes the 32 hybrid candidates and their Qwen ranks. It runs the
  current rank fusion and compares the first eight results with the baseline.
- For 30 [DeepEval cases](../../reference/deepeval/), the replay uses
  synthetic text with the recorded source groups and citation labels.
  It checks evidence order, citation mapping and the four refusal cases.

Run a fresh benchmark when you change search, scoring, prompts or models.
Replay cannot measure live search, inference or the factual quality of new answers.

## Compare saved runs locally

Keep the original private runs and frozen data on your machine. First check
that the two saved runs reproduce the published scores. This reads existing
files without calling Qdrant, Ollama or Groq.

```powershell
.\.venv\Scripts\python.exe -m evaluation.regression --manual-run hybrid-52 --deepeval-run v1-benchmark
```

Expect matching baseline and current columns. This checks the comparison
itself. It supplies no new quality measurement.

1. For a new [manual evaluation](../run-evaluations/), choose a fresh
   `--run` name. Replace `hybrid-52` above with that name and omit
   `--deepeval-run v1-benchmark` to check just the manual results.
2. For new DeepEval answers, follow the
[local benchmark instructions](https://github.com/hadilbelhaj/study-assistant/blob/main/documentation/evaluation/deepeval/README.md).
   Append `--run candidate-01` to every collection, grading and resume command.
   Use a new candidate name for each experiment. Only enable Groq grading
   after reviewing the data and confirming your remaining quota.
3. When grading finishes, the launcher compares the candidate automatically.
   To repeat the check offline, replace `v1-benchmark` above with
   `candidate-01`. Omit the manual option to compare just DeepEval.

## Investigate a failure

Read **Lower cases** to locate the affected question IDs. Inspect retrieval,
then context, then the answer. Keep development and held-out results separate.

| Comparison exit code | What to do |
| --- | --- |
| 0 | Inspect any review rows. Judge means can change without losing a pass. |
| 1 | Investigate a lower split metric or a lost citation or refusal check. |
| 2 | Check the dataset, corpus, cutoff, judge settings and missing grades. |

The comparison uses unrounded values. A lower retrieval or context metric
fails its split. Each lost citation or refusal check fails even if another
case improves. For the three judge metrics, compare the number passing at
0.80 and the number passing all three. Treat lower means as review signals.
Keep raw answers, course excerpts and judge logs out of Git.

See `evaluation/regression/compare.py` for the rules and
`evaluation/regression/replay.py` for the replay inputs.

Last verified · 2026-12-29
