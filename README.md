# RAG Study Assistant

Study Assistant answers questions about engineering courses in French and English. Ask a question, follow up in the same chat, and expand the cited sources to check the lecture, section and PDF pages behind an answer.

[Run locally](#run-locally) · [How it works](#how-it-works) · [API](#api) · [Performance](#performance) · [Evaluation](#evaluation)

![Study Assistant welcome screen with six editable questions and a bilingual course chat](assets/study-chat.png)

## What's new

- **Course chat.** The responsive welcome screen offers six editable questions across Java, wireless networks, XML and XPath, microprocessors, digital communications and semiconductors. Choose a question, edit it if needed, then press Enter. **New chat** starts a fresh conversation.
- **GPU acceleration in Docker.** The API runs embedding and reranking on NVIDIA hardware with PyTorch `2.14.0+cu130`. Docker caches the CUDA and Python dependencies separately from application code, so editing the frontend can reuse those layers.
- **Faster follow-ups.** Query rewriting and answer generation now share an 8,192-token Ollama context. This eliminated two model reloads during the tested follow-up.
- **Better source tracing.** The pipeline reranks up to 32 candidates, selects up to eight chunks and preserves every chunk ID when adjacent excerpts are merged. The [hybrid prompt](evaluation/prompts/hybrid_v1.txt) uses the student's original question to determine the answer language.

## Run locally

The tested setup uses Docker Desktop with Linux containers on Windows, NVIDIA GPU passthrough and Ollama running on the host. FastAPI serves the [HTML, CSS and vanilla JavaScript frontend](src/rag_study_assistant/frontend/) directly. There is no separate frontend build.

### Prerequisites

| Component | What the deployment expects |
| --- | --- |
| Docker | Compose with GPU support, an NVIDIA driver and enough disk space for several GB of CUDA packages |
| Ollama | Host service on port `11434` with `qwen2.5:7b` available locally |
| Qdrant | The image pinned in [docker-compose.yml](docker-compose.yml) already available locally and an external `qdrant_storage` volume containing `course_chunks` |
| Model cache | Both Qwen3 models from [config.yaml](config.yaml) in the Compose `hf_cache` volume |

**A clone alone does not include the course library.** PDFs, processed JSONL, model weights and database volumes stay local. The instructions below reuse an existing index. Only one Qdrant instance may access `qdrant_storage` at a time. Preserve the volume when rebuilding the API.

Compose defaults to `HF_HUB_OFFLINE=1`. With an empty cache, set `$env:HF_HUB_OFFLINE = "0"` before starting the API only if you intend to download the two models on first use. Restore offline mode and recreate the API once the cache is populated.

### Start or update the app

Run these checks in PowerShell from the repository root.

```powershell
docker compose config --quiet
docker compose ps --all
ollama list
```

If the existing Compose database services are stopped, start them with `docker compose up -d qdrant redis` after confirming the external volume is free. With both services running, rebuild **only the API** and verify it can use the GPU.

```powershell
docker compose up -d --build --no-deps --wait api
docker compose exec -T api python -c "import torch; print(torch.__version__, torch.cuda.get_device_name(0))"
Invoke-RestMethod http://127.0.0.1:8000/health/ready
```

Open [Study Assistant](http://127.0.0.1:8000/). Try **Quelles sont les principales collections en Java ?**, expand the cited sources, then ask **Quelle est la différence entre List et Set ?** in the same chat. This checks retrieval, generation, source display and conversation history together.

### Service connections

| Service | Address | Role |
| --- | --- | --- |
| FastAPI | [127.0.0.1:8000](http://127.0.0.1:8000/) | Chat UI and API |
| Qdrant | [Local dashboard](http://127.0.0.1:6333/dashboard), `http://qdrant:6333` inside Compose | Dense and sparse retrieval |
| Redis | `redis://redis:6379/0` inside Compose only | Up to 20 messages per conversation with a rolling 24-hour expiry |
| Ollama | `http://host.docker.internal:11434` from the API | Rewrites follow-ups and generates answers on the host |

## How it works

1. **Prepare course documents.** [Ingestion](src/rag_study_assistant/ingest.py) uses Docling's HybridChunker with the embedding tokenizer and a 500-token limit. Processed chunks retain document hashes, deterministic IDs, text, course metadata and page ranges. Ingestion runs separately from the deployed chat API and requires Docling.
2. **Resolve the question.** [`rag_query()`](src/rag_study_assistant/rag.py) handles greetings directly. After a prior course question, it uses up to ten recent messages to rewrite the next question for retrieval.
3. **Retrieve candidates.** [Qdrant](src/rag_study_assistant/qdrant_storage.py) combines 1,024-dimensional `Qwen3-Embedding-0.6B` vectors and BM25 sparse search with native reciprocal rank fusion (RRF). The Python retrieval interface accepts optional course, study year and semester filters.
4. **Rerank and assemble evidence.** [Qwen3-Reranker-0.6B](src/rag_study_assistant/reranker.py) scores each question and passage using the model's yes/no logits. The final ranking combines the Qwen and hybrid ranks. The [context builder](src/rag_study_assistant/context.py) deduplicates, budgets and merges passages within an estimated 5,000 tokens.
5. **Generate and cite.** [Generation](src/rag_study_assistant/generate.py) sends the labeled excerpts to `qwen2.5:7b` and maps references such as `[S1]` to source records. One citation can represent several chunks. The displayed sources show which blocks the answer cites, while the evaluation trace records the full candidate set.

[Architecture illustration](assets/architecture.png) · [Model and retrieval settings](config.yaml) · [Package metadata](pyproject.toml)

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /health/live` | Checks that the API process responds |
| `GET /health/ready` | Checks Redis, Qdrant and Ollama connectivity. A successful response does not verify model inference or index contents. |
| `POST /api/chat` | Accepts a message of 1–2,000 characters and an optional conversation UUID. Returns `conversation_id`, `answer` and `sources`. |

Use the returned conversation ID for follow-ups. Omit it to start a new chat.

```powershell
$uri = "http://127.0.0.1:8000/api/chat"
$request = @{ Uri = $uri; Method = "Post"; ContentType = "application/json; charset=utf-8" }
$first = Invoke-RestMethod @request -Body (@{ message = "What is a Java class?" } | ConvertTo-Json)
$first.answer
$first.sources | Select-Object id, source_file, page_start, page_end, chunk_ids

$next = @{ message = "How does it differ from an object?"; conversation_id = $first.conversation_id }
Invoke-RestMethod @request -Body ($next | ConvertTo-Json)
```

See the [request and response schemas](src/rag_study_assistant/api/schemas.py) or open the running [interactive API documentation](http://127.0.0.1:8000/docs).

## Performance

Local browser measurements on 19 December 2026 used an RTX 3050 Laptop GPU with 6 GB of VRAM, 16 GB of system RAM and a Qdrant collection of 1,134 indexed chunks. The API and host Ollama shared the GPU. These are individual observations on one machine.

| Browser request | Elapsed time |
| --- | ---: |
| First Java collections question with both workloads cold | 40.4 s |
| Same question after restarting the API with Ollama still loaded | 25.9 s |
| Same question in a fresh conversation with both workloads warm | 9.2 s |
| Same question after Ollama unloaded during idle time | 20.0 s |
| Java List vs Set follow-up before and after matching context sizes | 46.0 s → 15.0 s |
| Six welcome questions, one request each | 6.0–16.2 s, mean 11.6 s |

All 11 browser requests on the final image succeeded. The Java collections response listed all nine expected implementations. Manual review also caught an incorrect combined XPath expression and an unnecessary disclaimer in the semiconductor answer. Check the cited pages before relying on technical details.

If responses slow down, use `ollama ps` to check model residency and `nvidia-smi` to inspect GPU memory. The API serializes inference, so concurrent requests can also wait in a queue.

## Evaluation

The [30-question dataset](evaluation/questions.json) covers five subjects in French and English. It includes 19 answerable development questions, eight held-out answerable questions and three abstention cases. The [evaluation guide](evaluation/README.md) documents provenance, scoring, saved reports and prompt comparisons.

| Check | Dependencies | What it measures |
| --- | --- | --- |
| Offline tests | Development environment with pytest and Docling | Application behavior, prompt and context handling, dataset integrity |
| Retrieval evaluation | Qdrant and cached embedding and reranking models | Hit and Recall at 1, 3, 5 and 10, plus MRR over ten results |
| Answer evaluation | Retrieval dependencies, Ollama and a browser for PDF export | Retrieval stages, context, generated answers, citations and review flags |

Run from the repository root using the existing development environment. The two live evaluations run independently of Redis and the API.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
```

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:QDRANT_URL = "http://127.0.0.1:6333"
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe -m evaluation.evaluate_retrieval --split dev
.\.venv\Scripts\python.exe -m evaluation.evaluate_answers --run gpu-dev
```

The answer benchmark writes `results.json`, `checks.json` and HTML/PDF reports under `evaluation/runs/gpu-dev/`. Use a new run name for an independent benchmark. Keep reports local because they contain course excerpts. The same model generates and reviews answers, so treat automatic grades as prompts for manual review.

<details>
<summary>Historical retrieval results on the retired 29-row dataset</summary>

The older set contained duplicates and stale chunk labels. Its results document the migration from FAISS to Qdrant and are unsuitable as a baseline for the current dataset.

| Earlier pipeline | Hit@1 | Recall@1 | Recall@5 | MRR |
| --- | ---: | ---: | ---: | ---: |
| Qdrant hybrid | 0.655 | 0.517 | 0.724 | 0.690 |
| Qdrant hybrid with reranking | 0.724 | 0.569 | 0.724 | 0.724 |
| FAISS and BM25 with reranking | 0.724 | 0.569 | 0.724 | 0.724 |

</details>
