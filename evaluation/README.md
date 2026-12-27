# Evaluation

Choose the folder based on what you want to check.

| Folder | Purpose | Python environment | Local output |
| --- | --- | --- | --- |
| [manual](manual/README.md) | Test retrieval, inspect citations and compare prompts on 52 course questions. | `.venv` | `manual/runs/` |
| [deepeval](deepeval/README.md) | Validate 30 approved course references and test the judge on seven fictional examples. | `.venv` for application capture, `.venv-eval` for DeepEval | `deepeval/results/` |

## How we chose the judge

1. We reviewed the original benchmark. The same model wrote and graded answers.
2. We installed DeepEval separately to keep the application dependencies unchanged.
3. We checked that both providers could return scores in the required format.
4. We added request limits and checks for incomplete or invalid responses.
5. We compared Groq and Gemini on evidence support, relevance and correctness.

**Groq is the default judge.** It completed all 21 checks. Gemini 3.6 completed
nine before hitting its quota. They agreed on the nine shared decisions.
The assistant's performance on real courses still needs independent grading.

The [approved course dataset](deepeval/datasets/golden/README.md) has 15 development
and 15 held-out questions. Its drafts and approved records stay on this machine.
See [pipeline integration](deepeval/README.md#phase-41--offline-pipeline-integration)
for the first offline checks.

Run commands from the repository root. Keep credentials in the root `.env.local`
and leave both output folders out of Git. Only fictional examples are approved
for external scoring. Keep course excerpts and real conversations local.
