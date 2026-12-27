# RAG Study Assistant

Ask a course question in French or English and trace the answer back to a lecture and its PDF pages.

[First question](src/content/docs/tutorials/first-question.md) · [Documentation map](src/content/docs/index.mdx) · [API](src/content/docs/reference/api-cli.md) · [Evaluation](src/content/docs/reference/evaluation.md) · [Portfolio site](https://rag-study-assistant-docs.vercel.app/)

## The problem

When you revise a course, a plausible answer is hard to check. A lecturer may
use a particular definition or require a detail from a table. You need to
find the passage, understand the answer and see where the evidence ends.

## What I built

A retrieval-augmented generation (RAG) app indexes course PDFs, searches them
by meaning and by keyword, and asks a local language model to answer with
source labels. Expand a source in the browser to check the lecture, section and
page range. You can ask follow-ups, reopen saved account chats and rate answers.
An invitation also lets you try the assistant without a permanent account.

![Study Assistant course questions and chat interface](assets/study-chat.png)

## Five-minute quickstart

If you already have the project environment and local Ollama with `qwen2.5:7b`,
try one self-contained XML question from the repository root in PowerShell.
The example passes a bundled passage to the real generator. It bypasses indexing,
login and chat history.

```powershell
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe examples/first_question.py
```

Expect an answer about two consecutive hyphens and `[S1] Sample notes, page 1`.
Wording and startup time vary. A clone contains no private PDFs, model weights
or populated database volumes.

| Your starting point | Guide |
| --- | --- |
| Clean checkout | [Install the answer path and verify a citation](src/content/docs/tutorials/first-question.md) |
| Course PDF | [Parse, index and search a course](src/content/docs/how-to/add-course.md) |
| Prepared course library | [Run the web app in Docker](src/content/docs/how-to/deploy-docker.md) |
| Existing deployment | [Sign-in, chat, feedback and operator commands](src/content/docs/reference/api-cli.md) |

## Architecture

```mermaid
flowchart TD
    PDF[Course PDFs] --> D[Docling and HybridChunker]
    D --> J[JSONL with page ranges]
    J --> I[Qwen embeddings and BM25]
    I --> Q[(Qdrant)]
    UI[Browser] --> A[FastAPI]
    A <--> R[(Redis sessions and temporary chats)]
    A <--> S[(SQLite accounts, chats and feedback)]
    A --> G{Small talk?}
    G -->|Yes| T[Fixed reply]
    G -->|No| W[Question or rewritten follow-up]
    W --> Q
    Q -->|Hybrid RRF, up to 32| K[Qwen reranking and rank fusion]
    K -->|Up to 8| C[Build labeled context]
    C --> O[Ollama qwen2.5:7b]
    O --> M[Match source IDs to passages]
    M --> UI
```

[Architecture and storage](src/content/docs/explanation/architecture.md) · [Retrieval and citations](src/content/docs/explanation/retrieval.md) · [Configuration](src/content/docs/reference/config.md)

## Results

The manual `hybrid-52` run used 19 answerable development questions, 30 answerable
held-out questions and three missing-evidence questions. Each retrieval score
below measures exact chunk matches. **Full** means all labeled passages were found.

| Split | Method | Recall@8 | MRR@8 | Full |
| --- | --- | ---: | ---: | ---: |
| Held-out | Hybrid | 87.8% | 0.798 | 25/30 |
| Held-out | Hybrid + reranking | 94.4% | 0.856 | 28/30 |

The assistant returned the exact French refusal with no sources on **2/3**
missing-evidence questions. The third answer acknowledged the gap in English.
These measurements describe one saved run. They do not measure answer accuracy.

[Results and failures](src/content/docs/reference/evaluation.md) · [Verify the numbers](src/content/docs/how-to/run-evaluations.md) · [Public rank snapshot](tools/docs/hybrid-52.csv)

## Key decisions

- [Preserve passage IDs](src/content/docs/decisions/0001-passage-identity.md) so you can compare retrieved evidence with the source PDF.
- [Combine dense and BM25 search](src/content/docs/decisions/0002-hybrid-search.md) and [blend Qwen ranks](src/content/docs/decisions/0003-rank-blend.md) before selecting context.
- [Group adjacent chunks](src/content/docs/decisions/0004-context.md) while keeping each member ID.
- [Separate account history from sessions](src/content/docs/decisions/0005-local-state.md) and keep Ollama on the host.

## Known limitations

A model can omit citations or cite the wrong source. A merged page range can
span gaps. The fallback sentence is fixed in French. The API serializes generation
within each process. All signed-in users search the same course library.
Review the [trade-offs](src/content/docs/explanation/trade-offs.md) before sharing a deployment.

The [evaluation directory](evaluation/README.md) includes the manual benchmark.
The current working tree separates `evaluation/manual/` from the ongoing
`evaluation/deepeval/` study. The latter contributes no scores to this page.

Last verified · 2026-12-26
