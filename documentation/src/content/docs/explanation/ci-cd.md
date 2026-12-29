---
title: CI/CD from commit to release
description: How five automated checks protect main, what GitHub publishes and why the laptop needs a separate release decision.
---

Follow one change from a pull request to the private API image and the running study assistant.

Continuous integration (CI) tests each change. Continuous delivery (CD) makes a
verified build available. I publish the documentation automatically. I decide
when to replace the API on my laptop because it shares a GPU with Ollama and
uses persistent accounts, chats and course data.

## What runs when

| Event | Checks | Publication |
| --- | --- | --- |
| Branch push or pull request | Five checks | None |
| Manual workflow run | Five checks | None |
| Push to `main`, including a merge | All five run again | Vercel site and private CUDA image, in parallel |
| Local release decision | GPU inference and API health | Only the selected laptop API changes |

The [workflow](https://github.com/hadilbelhaj/study-assistant/blob/main/.github/workflows/ci.yml)
checks the event, branch and repository before either publishing job can start.
The image job also requires the approved private package ID.

## The five checks

| GitHub check | What a failure tells you |
| --- | --- |
| Ruff | A lint rule failed in the application, tests or regression code. |
| Python tests | A test failed or the offline RAG replay detected a regression. |
| Docker build (CPU) | A publishing simulation or a CPU build check failed. The image checks the API import, frontend, settings and PyTorch variant without network access. |
| Offline DeepEval regression tests | The locked Windows environment, simulated judge decisions or evidence checks failed. |
| build | A published table diverged from its source, the site failed to build or an internal link broke. |

The CPU build depends on Ruff and Python tests. The documentation build depends
on the offline DeepEval job. Both publishing jobs wait for all five checks.

## What the RAG checks can prove

The [offline replay](../../how-to/check-regressions/) holds search candidates
and Qwen ranks fixed for 49 answerable questions. It runs the current rank
blend and compares the top eight results. For 30 DeepEval cases, it replays
source grouping, citations and refusal behavior with synthetic text.

That catches changes such as losing the last relevant passage during ranking.
It cannot tell you whether a new embedding model would have found that passage.
Changing a prompt also needs fresh answers and grading. Those experiments
stay local, separate from [DeepEval's simulated provider checks](../deepeval/).

## What GitHub publishes

**Documentation.** The build uploads only `documentation/dist/`. The deployment
job stages that artifact on Vercel, checks that the commit still leads `main`,
then promotes it. It compares the live homepage, DeepEval page and search
script with the checked files.

**Application image.** The publisher checks the package ID, private visibility
and denial of anonymous pulls. It builds the CUDA image and verifies the
destination again before upload. The commit tag must match the build digest
before `latest` moves. Both tags must resolve to the same
[image digest](../../reference/container-image/). Each publishing job can finish
independently, so a live docs update alone cannot prove the image was published.

## What stays under manual control

The [release tool](../../how-to/release-api/) tests the pinned image with cached
models and a course question. It checks CUDA use and a mapped citation. A
rehearsal uses a temporary database and a separate loopback port. For a live
switch, the tool keeps the previous local image and attempts to restore it if
the new API fails its checks. An image rollback cannot reverse database writes.

For an example, [pull request #5](https://github.com/hadilbelhaj/study-assistant/pull/5)
added the release tool. Its [main run](https://github.com/hadilbelhaj/study-assistant/actions/runs/52567737119)
passed all seven jobs. Publishing the image left the laptop API unchanged.

Last verified · 2026-12-29
