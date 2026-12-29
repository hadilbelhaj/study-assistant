---
title: "Run the manual evaluation"
description: "Check the published scores offline or measure retrieval against your own copy of the course index."
---

Check the published scores offline or measure retrieval against your own copy of the course index.

## Verify the published numbers

From the repository root, use Python 3.13. This reads only the committed rank
positions and the two results tables. It makes no inference calls.

```powershell
py -3.13 documentation/tools/manual.py
```

Expect `Manual snapshot matches the published results.` See the
[manual evaluation](../../reference/evaluation/) for definitions and failure cases.

## Reproduce retrieval with the original corpus

Use the complete application environment, the original labeled chunks in Qdrant
and cached Qwen models. A new course collection cannot reproduce these labels.
The evaluator moved into `evaluation/manual/` in the working tree. This command
also supports the earlier layout.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:QDRANT_URL = "http://127.0.0.1:6333"
$module = if (Test-Path evaluation/manual/evaluate_retrieval.py) { "evaluation.manual.evaluate_retrieval" } else { "evaluation.evaluate_retrieval" }
.\.venv\Scripts\python.exe -m $module --split dev
```

Expect `Evaluated 19 questions` and separate hybrid and reranked rows. For a
frozen pipeline replace `dev` with `heldout` to measure 30 answerable questions.
The console displays cutoffs 1, 3, 5 and 10. Use the saved rankings for Recall@8.

## Check the full local answer run

The following check needs the private `hybrid-52` files from the reorganized
manual evaluator. Skip it on a clone without those files.

```powershell
py -3.13 documentation/tools/manual.py --compare evaluation/manual/runs/hybrid-52
```

Expect the same success message. The comparison reads `results.json` and
`checks.json` and rejects any difference in the exported rows.

For a new run, first confirm that your [CLI](../../reference/api-cli/) lists
`--full`. The following command applies to the reorganized evaluator only.
It calls local Ollama and the original index, and writes private answers and
passages. This example resumes the saved baseline if present. For an
independent trial, replace `hybrid-52` with an unused name.

```powershell
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_answers --full --checkpoint-only --run hybrid-52
```

Expect `52/52 completed.` and a checkpoint under
`evaluation/manual/runs/hybrid-52/`. Use `--report-only` in place of
`--checkpoint-only` to render saved results. Keep the results private and
separate from the published baseline and the DeepEval experiment.

Last verified · 2026-12-29
