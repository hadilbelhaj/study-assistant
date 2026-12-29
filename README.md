# RAG Study Assistant

Ask a course question in French or English and check the cited lecture pages.

[First question](documentation/src/content/docs/tutorials/first-question.md) · [Add a course](documentation/src/content/docs/how-to/add-course.md) · [Docker setup](documentation/src/content/docs/how-to/deploy-docker.md) · [API](documentation/src/content/docs/reference/api-cli.md) · [Portfolio](https://rag-study-assistant-docs.vercel.app/)

I built this retrieval-augmented generation (RAG) app to find the definition my lecturer used, even when I remember only the idea. It searches course PDFs by meaning and keyword, then asks a local model to answer from the selected passages. You can inspect sources, ask follow-ups, reopen saved chats and rate answers.

## Try one question

With the [Python environment](documentation/src/content/docs/tutorials/first-question.md) and local Ollama running `qwen2.5:7b`, run this from the repository root.

```powershell
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe examples/first_question.py
```

Expect an answer about two consecutive hyphens and `[S1] Sample notes, page 1`. This example uses one bundled passage. Full search requires your own PDFs and index.

## How it works

Qdrant combines dense and BM25 ranks. The [second rank blend](documentation/src/content/docs/decisions/0003-rank-blend.md) gives Qwen and the original hybrid rank equal weight. Ollama receives [grouped passages](documentation/src/content/docs/decisions/0004-context.md) with source labels.

[![From PDF ingestion to an answer with matching sources](documentation/public/workflow.svg)](documentation/public/workflow.svg)

## Manual evaluation

The [hybrid-52 run](documentation/src/content/docs/reference/evaluation.md) measured exact chunk matches on 30 answerable held-out questions. “Full” counts questions where all labeled chunks appeared in the top eight.

| Split | Method | Recall@8 | MRR@8 | Full |
| --- | --- | ---: | ---: | ---: |
| Held-out | Hybrid | 87.8% | 0.798 | 25/30 |
| Held-out | Hybrid + reranking | 94.4% | 0.856 | 28/30 |

Across both splits, **2/3** missing-evidence answers matched the exact French refusal. The third acknowledged the gap in English. Retrieval coverage alone cannot establish answer correctness. Some answers cited unavailable sources.

## DeepEval benchmark

In a separate [30-question experiment](documentation/src/content/docs/reference/deepeval.md), **19 of 26** answers passed faithfulness, relevancy and correctness together. All four missing-evidence cases received the required refusal. [How I measured it](documentation/src/content/docs/explanation/deepeval.md) explains the Groq judge and offline CI checks.

## CI/CD and releases

GitHub Actions runs five checks on each pull request, including an [offline RAG replay](documentation/src/content/docs/how-to/check-regressions.md). When the checks pass on `main`, GitHub publishes the site to Vercel and the versioned CUDA image to a private registry. I [rehearse deployment and rollback](documentation/src/content/docs/how-to/release-api.md) before switching the laptop API.

[Follow the CI/CD pipeline](documentation/src/content/docs/explanation/ci-cd.md) · [View workflow runs](https://github.com/hadilbelhaj/study-assistant/actions/workflows/ci.yml)

## Read the Starlight docs

With Node.js 24, run `npm --prefix documentation ci` to install the locked dependencies and `npm --prefix documentation run dev` to start the [local Starlight site](http://localhost:4321/). Use the address Astro prints if the port changes. See the [documentation map](documentation/README.md) for source files and verification tools.

Last verified · 2026-12-29
