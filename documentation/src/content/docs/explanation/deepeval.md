---
title: How I evaluated the assistant
description: Follow one question from a reviewed reference to a saved answer, an independent judge and an offline CI check.
---

Follow the evidence behind a DeepEval score, from the course page to the published result.

## Why I separated three checks

A student can receive a plausible answer with a citation and still miss the
point of the lecture. In one Wi-Fi question, the assistant described a channel
reservation mechanism. The course asked how acknowledgements and short gaps
protect an exchange of fragments. The relevant passage was in the prompt.

I needed to distinguish three questions. Did search find the passage? Did
the prompt include it? Did the answer use it correctly? The earlier
[manual evaluation](../../reference/evaluation/) also used the generator
for model review. I chose a separate judge for the next experiment.

## How I chose a judge

I isolated DeepEval from the application in a separate Python environment.
I compared Gemini and Groq on seven fictional examples, including a relevant
but incorrect answer and a correct claim missing from the supplied evidence.
The examples carried expected pass and fail decisions before grading.

Groq returned all 21 decisions. Gemini 3.6 Flash returned nine. Both agreed
on the nine shared decisions. I chose Groq because it finished the comparison.
The small sample and lack of independent human grading limit that conclusion.

The comparison lives in `evaluation/deepeval/comparison.py`. Its `measure`
function runs the same three metrics for both providers. The local comparison
report records which calls succeeded.

## How I built the reference set

I drafted questions and preferred answers, then reviewed additional
assistant-generated drafts against the lectures before freezing the dataset.
Each answerable question links to evidence by file, PDF page, passage and
chunk ID. Questions without course evidence have no positive labels.

`goldens.Corpus.resolve` matches the evidence to processed chunks.
`check_splits` rejects repeated questions, topics shared across splits and
overlapping evidence IDs. `load_frozen` checks the saved fingerprints before
a run. The questions cover factual recall, terminology, comparisons,
paraphrases, concepts and reasoning.

## What the model actually saw

I started with three development cases and reused their compatible captures
in the full run. The adapter calls the application's `rag_query` with the
question and any authored chat history. It keeps the reference answer out
of generation.

| Stage | What I captured | What it tells you |
| --- | --- | --- |
| Search | Rewritten query and up to 32 hybrid candidates | Whether the required passage entered the pool |
| Ranking | Hybrid rank, Qwen rank and final eight | Whether reranking changed the cutoff |
| Context | Exact labeled blocks and their member IDs | Whether grouping or the budget removed evidence |
| Answer | Text, returned sources, inline labels and elapsed time | What the student received |

`adapter.capture` records the stages in one local request. `benchmark.collect`
saves each observation to `answers.jsonl`. The manifest records the models,
corpus, configuration and pipeline fingerprint. This lets me resume a run
without mixing results from different configurations.

## How the judge scored the answer

After collection, the isolated judge received the inputs required by each
metric. Faithfulness compares claims with the actual context. Relevancy
checks statements against the question. G-Eval compares the answer with the
reviewed reference using a 0–10 rubric. DeepEval normalizes that score to 0–1.

I graded in batches. Rate limits interrupted some requests.
`comparison.run_metrics` saved completed scores and reusable intermediate
results. I resumed the missing work and counted each successful question
and metric pair once. The local refusal and citation checks stayed separate.

## What runs in continuous integration

The [GitHub Actions workflow](../../how-to/verify-deepeval/) in
`.github/workflows/ci.yml` separates the
private experiment from public verification.

1. A Windows job loads the pinned DeepEval environment. It runs real metric
   code with simulated provider replies. The replay uses the recorded verdicts
   and rubric scores from the fictional examples, including negative cases.
2. Offline tests check evidence validation, ranking, refusals and score handling.
   A change that breaks a recorded pass or fail decision stops the workflow.
3. A Linux job recalculates the published tables from numeric data, builds
   Starlight and checks its links. It packages only the static site.

The workflow tests the scoring code and the published record. It cannot
measure a new prompt's answer quality without collecting and grading fresh
answers. You still run that experiment locally.

On a push to `main`, GitHub waits for those two jobs, Ruff, the Python
tests and the CPU Docker build. The deployment job sends the checked
site to Vercel and verifies that the commit is still current before
switching the public URL. Pull requests run the checks without publishing.

The [CI/CD pipeline](../ci-cd/) also checks the private image before publication.
See the [results and failure cases](../../reference/deepeval/).

Last verified · 2026-12-29
