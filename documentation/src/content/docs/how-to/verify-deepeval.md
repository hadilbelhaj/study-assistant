---
title: Verify DeepEval results offline
description: Check the public scores, replay synthetic verdicts and compare the private run without calling a judge.
---

Use these checks to verify the published DeepEval results without sending requests to Groq.

## Check the public tables

From the repository root in PowerShell, use Python 3.13. This step reads the
public score file and the results page. You do not need API keys, course files
or installed models.

```powershell
py -3.13 documentation/tools/judge_results.py
```

Expect `Verified DeepEval v1: 30 questions, 78 grades and 4 refusal checks.`
If the tables differ, compare the page with `documentation/tools/deepeval-v1.csv`.
Review the changed data before updating the page.

## Replay the judge checks

Use the existing Windows x64 Python 3.13 environment at `.venv-eval`.
The workflow creates this environment from
`evaluation/deepeval/requirements-windows-py313.lock` on a clean runner.

```powershell
.\.venv-eval\Scripts\python.exe -I -B evaluation/deepeval/scripts/check_environment.py
.\.venv-eval\Scripts\python.exe -I -B evaluation/deepeval/scripts/check_judges.py
```

Expect `Import check passed` and a test summary ending in `OK`.
If imports fail, check the environment and lockfile. If a verdict changes,
inspect `synthetic_v1.json` and `synthetic_v1_verdicts.json` in
`evaluation/deepeval/datasets/`. Keep the expected decisions fixed while
investigating. The tests simulate provider replies and block network access.

## Compare with the private run

Skip this step on a public checkout. You need the app environment, approved
golden files, course data and complete `v1-benchmark` folder on this machine.
The command reads saved observations and judge results. It does not regenerate answers.

```powershell
.\.venv\Scripts\python.exe -B documentation/tools/judge_results.py --compare evaluation/deepeval/results/v1-benchmark
```

Expect the same verification message as the public check. If it fails,
check the dataset version, report freshness and missing or duplicate grades.
Keep raw answers, prompts and course passages out of Git.

## Inspect the delivery artifact

Open **Actions → Software quality, DeepEval and documentation** on GitHub.
Select the run for your commit. Download **study-assistant-docs** to inspect
the static files that passed the link checks.

On a pull request, expect **Publish documentation** to be skipped.
After merging, open the push run on `main`. Check that all five checks
passed and that **Publish documentation** verified the home page,
the DeepEval results and the search script on the public site.

To compare a new run, [check for RAG regressions](../check-regressions/).
See [how the checks work](../../explanation/deepeval/) and the
[published results](../../reference/deepeval/).

Last verified · 2026-12-29
