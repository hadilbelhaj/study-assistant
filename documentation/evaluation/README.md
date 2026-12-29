# Evaluation

Use these guides to find a benchmark, its scripts and its local output.

| Folder | Purpose | Python environment | Local output |
| --- | --- | --- | --- |
| [Manual](manual/README.md) | Test retrieval, inspect citations and compare prompts on 52 course questions. | `.venv` | `evaluation/manual/runs/` |
| [DeepEval](deepeval/README.md) | Validate 30 approved course references and test the judge on seven fictional examples. | `.venv` for application capture, `.venv-eval` for DeepEval | `evaluation/deepeval/results/` |

## Evidence and results

The [approved course dataset](deepeval/datasets/golden/README.md) has 15 development
and 15 held-out questions. Its drafts and approved records stay local.
See [judge selection](../src/content/docs/explanation/deepeval.md) for the Groq
and Gemini comparison. The [manual results](../src/content/docs/reference/evaluation.md)
and [DeepEval results](../src/content/docs/reference/deepeval.md) cover different datasets.

The scripts and datasets live in the repository's `evaluation/` directory.
Run commands from the repository root. Keep credentials in the root `.env.local`,
and leave both output folders out of Git. Only fictional examples are approved
for external scoring. Keep course excerpts and real conversations local.

Last verified · 2026-12-29
