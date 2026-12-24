# RAG Study Assistant

Study Assistant answers questions about engineering courses in French and English. Ask a question, follow up in the same chat, and expand the cited sources to check the lecture, section and PDF pages behind an answer.

**[Documentation](https://rag-study-assistant-docs.vercel.app/)** · [Run locally](#run-locally) · [How it works](#how-it-works) · [API](#api) · [Performance](#performance) · [Retrieval benchmark](#retrieval-benchmark) · [Evaluation](#evaluation)

![Study Assistant welcome screen with six editable questions and a bilingual course chat](assets/study-chat.png)

## What's new

- **Answer feedback.** Rate a saved answer, add an optional comment, or revise it later. The project owner can review ratings, questions, answers and citations in a private local report.
- **Saved chats.** Registered users can reopen previous conversations from the sidebar, review cited pages and ask follow-ups from another device. Chats expire 30 days after creation and can be deleted earlier.
- **Email-verified accounts.** Enable self-registration for a class test, then close registration while keeping password sign-in available. One-time invitations still work independently.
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
Invoke-RestMethod http://127.0.0.1:8000/health/live
```

### Register and sign in

Registration defaults to closed. First [configure Gmail](#optional-gmail-credentials-on-windows) and test delivery. Anyone with the application URL and an accessible email address can register while signup is open. Only share the tunnel link with intended testers.

To open registration for a test, run the following in PowerShell from the repository root. Only the API is recreated.

```powershell
$env:PUBLIC_SIGNUP = "1"
docker compose up -d --build --no-deps --wait api
```

Open the HTTPS tunnel, select **Create account** and request a code. Keep that tab open. Enter the six-digit code, a display name and a 15–128 character password. Successful verification creates the account and signs you in. Use your email and password on later visits. Existing passwords cannot be replaced through registration. Password recovery is not available yet.

- Codes expire after ten minutes or five failed attempts. A successful resend replaces the previous code. Reloading the form requires a new code.
- Email requests have a 60-second cooldown per address and limits of five per address per hour, 40 total per hour and 150 total per day. Sign-in allows eight attempts per address and 60 total per minute.
- SQLite stores the email, display name, salted scrypt password hash and verification timestamp. Redis holds temporary challenges and sessions. Sessions last up to eight hours. Signing out leaves saved account chats available on the next login.

To close registration, run the following. Existing accounts can still sign in. A container restart preserves the setting. Recreating the API in a fresh shell uses the default unless you set it again.

```powershell
$env:PUBLIC_SIGNUP = "0"
docker compose up -d --no-build --no-deps --wait api
```

### Return to a saved chat

Sign in with the same account and open **Saved chats** in the sidebar. On a phone, tap the panel icon at the top left first. Choose a title to reopen the conversation. The refresh button updates the list after activity on another device. **New chat** starts a separate thread. Use the trash icon and confirm to permanently remove a chat.

The first successful answer creates the chat using the first question as its title. The app saves complete turns and their citation metadata. Regenerating replaces the last answer. Follow-up rewriting uses up to ten recent messages. Older session-only Redis chats remain temporary and are not imported.

### Rate an answer

Sign in with an account and choose **Helpful** or **Not helpful** below a saved answer. Optionally add a comment of up to 1,000 characters, then choose **Save rating**. Select either thumb again to edit or remove the feedback. Invitation sessions have no saved answers to rate.

The project owner can review the rated question, answer, cited sources and comment. Avoid personal information. Regeneration starts with a fresh rating and preserves any rated earlier answer for review. Only the latest version appears in chat and follow-up context. Deleting a chat or reaching its 30-day expiry removes its feedback from the live report.

### Review feedback locally

From PowerShell in the project root with the API running, get the counts without displaying any conversation text.

```powershell
docker compose exec -T api python -m rag_study_assistant.feedback
```

To open the private HTML report in your browser, run the following.

```powershell
.\scripts\review-feedback.ps1
```

Select **Not helpful** to prioritize issues. Expand **Review answer and sources** to compare the answer with the cited document, page and chunk IDs. Times are in UTC. The report shows only the rated turn, including earlier rated versions, and omits account names and email fields. Feedback is never sent to the model.

The script overwrites `%LOCALAPPDATA%\RagStudyAssistant\feedback.html` with a local snapshot. Run it again to refresh. This file can contain private text and remains after the underlying chat expires or is deleted. Delete it after review. There is no HTTP route for the report.

### Sign in by invitation

For temporary access, select **Use an invitation**. Generate a code once per approved classmate and enter one email address at the prompt. Revoking an invitation only affects invitation access. Registered accounts are separate.

```powershell
docker compose exec api python -m rag_study_assistant.invitations issue
```

Send the code privately to the exact email address you entered. Invitations are still delivered manually. Anyone with both the address and the unused code can redeem it. Keep codes out of URLs, screenshots, shared terminals and Git.

- Each code works once within 24 hours. Eight attempts are allowed per invitation per minute.
- Each session lasts up to eight hours. A replacement code immediately invalidates the old code and session. After logout, expiry, changing devices or switching tunnel hostnames, issue a fresh invitation.
- To revoke a pending invitation or active session, run `docker compose exec api python -m rag_study_assistant.invitations revoke` and enter the same email. This blocks future requests. A response already in progress may finish.
- Sessions use a Secure, HttpOnly cookie. Use HTTPS for remote access. Conversation IDs are scoped to the signed-in session. Logging out does not erase the Redis message history, which expires after 24 hours of inactivity.

Open [Study Assistant](http://127.0.0.1:8000/) and sign in. Try **Quelles sont les principales collections en Java ?**, expand the cited sources, then ask **Quelle est la différence entre List et Set ?** in the same chat. This checks retrieval, generation, source display and conversation history together.

### Optional Gmail credentials on Windows

With Docker Desktop running and the API image already built, run this from the project root in PowerShell.

```powershell
.\scripts\setup-gmail.ps1 -Activate
```

Enter the sender address and the corresponding Google app password at the hidden password prompt. Keep the password out of commands, chat and Git. The script saves a plaintext file at `%LOCALAPPDATA%\RagStudyAssistant\smtp\gmail.json` outside the repository. Windows permissions restrict access to your account. Administrators and users with Docker access may still read it.

The script copies `docker-compose.smtp.yml` to an ignored local `docker-compose.override.yml`. Use the default `docker compose` commands so that Compose loads the override. Only the API receives the read-only secret at `/run/secrets/gmail_smtp`. Activation briefly interrupts chat while recreating the API and verifies the mount. It leaves invitation login unchanged and does not test Gmail or send email.

To replace the saved credentials, run `.\scripts\setup-gmail.ps1 -Rotate -Activate`.

#### Test Gmail delivery

Run the following once from the repository root in PowerShell. It runs the local [email module](src/rag_study_assistant/verification_email.py) inside the existing API container without rebuilding or restarting it. The command sends **one real email to the configured sender's own inbox**.

```powershell
Get-Content -Raw .\src\rag_study_assistant\verification_email.py | docker compose exec -T api python -B - --test-self
```

Look for **Study Assistant - Email delivery test** in the sender's inbox or spam folder. SMTP acceptance alone does not confirm arrival. The six-digit test code has no login or verification privileges. Keep it private. The command does not create an account, change the database or expose a public email endpoint.

### Application database

At startup the API initializes a versioned SQLite database in the `app_data` Docker
volume at `/app/data/study.sqlite3`. Local Python runs default to the Git-ignored
`data/app/study.sqlite3`. Set `APP_DATABASE_PATH` to override the file path.
No additional service or port is needed. Keep the same Compose project name and
preserve the volume when rebuilding. Back up the database separately.

The [schema](src/rag_study_assistant/database.py) prepares four tables for the
account rollout. Users have verification and suspension timestamps. Each
conversation has one owner and an expiry 30 days after creation. Messages can
retain source metadata. Each answer can receive a positive or negative rating
and an optional comment. Deleting a conversation cascades to its messages and feedback.

SQLite stores account conversations and feedback in the existing application volume. Every account read and write checks ownership and expiry. Expired chats become unavailable immediately. The API removes expired rows on startup and hourly while running.

To check the database without printing user data, run the following in PowerShell.

```powershell
docker compose exec -T api python -B -c "import os; from pathlib import Path; from rag_study_assistant.database import check_schema; check_schema(Path(os.environ['APP_DATABASE_PATH'])); print('Schema OK')"
```

### Service connections

| Service | Address | Role |
| --- | --- | --- |
| FastAPI | [127.0.0.1:8000](http://127.0.0.1:8000/) | Chat UI and API |
| Qdrant | [Local dashboard](http://127.0.0.1:6333/dashboard), `http://qdrant:6333` inside Compose | Dense and sparse retrieval |
| Redis | `redis://redis:6379/0` inside Compose only | Sessions, verification challenges and up to 20 messages per invitation chat with a rolling 24-hour expiry |
| Ollama | `http://host.docker.internal:11434` from the API | Rewrites follow-ups and generates answers on the host |

## How it works

![Docling prepares course PDFs for Qdrant. FastAPI retrieves up to 32 hybrid matches, Qwen3 reranks them, and Ollama answers from up to eight passages with citations.](assets/architecture.png)

1. **Prepare course documents.** [Ingestion](src/rag_study_assistant/ingest.py) uses Docling's HybridChunker with the embedding tokenizer and a 500-token limit. Processed chunks retain document hashes, deterministic IDs, text, course metadata and page ranges. Ingestion runs separately from the deployed chat API and requires Docling.
2. **Resolve the question.** [`rag_query()`](src/rag_study_assistant/rag.py) handles greetings directly. After a prior course question, it uses up to ten recent messages to rewrite the next question for retrieval.
3. **Retrieve candidates.** [Qdrant](src/rag_study_assistant/qdrant_storage.py) combines 1,024-dimensional `Qwen3-Embedding-0.6B` vectors and BM25 sparse search with native reciprocal rank fusion (RRF). It returns up to 32 candidates. The Python retrieval interface accepts optional course, study year and semester filters.
4. **Rerank and assemble evidence.** [Qwen3-Reranker-0.6B](src/rag_study_assistant/reranker.py) scores each question and passage using the model's yes/no logits. The assistant blends the Qwen and hybrid ranks and keeps up to eight passages. The [context builder](src/rag_study_assistant/context.py) removes duplicates and merges adjacent passages within an estimated 5,000-token budget.
5. **Generate and cite.** [Generation](src/rag_study_assistant/generate.py) sends the labeled excerpts to `qwen2.5:7b` and maps references such as `[S1]` to source records. One citation can represent several chunks. The displayed sources show which blocks the answer cites, while the evaluation trace records the full candidate set.

[Architecture walkthrough](https://rag-study-assistant-docs.vercel.app/#architecture) · [Model and retrieval settings](config.yaml) · [Package metadata](pyproject.toml)

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /health/live` | Checks that the API process responds |
| `GET /auth/options` | Reports whether registration is open |
| `POST /auth/register` | Requests an email code and returns a temporary ticket |
| `POST /auth/verify` | Checks the ticket and code, creates the account and starts a session |
| `POST /auth/sign-in` | Signs in an existing verified account with email and password |
| `POST /auth/login` | Redeems an email and one-time code for a session cookie |
| `POST /auth/logout` | Invalidates the active session |
| `GET /health/ready` | Checks the SQLite schema and Redis, Qdrant and Ollama connectivity. A successful response does not verify model inference or index contents. |
| `GET /api/conversations` | Lists the current account's unexpired chats, most recently updated first |
| `GET /api/conversations/{chat_id}` | Returns the account's messages and citations in chronological order |
| `PUT /api/conversations/{chat_id}/messages/{message_id}/feedback` | Saves or replaces a rating of 1 or -1 and an optional comment on an owned answer |
| `DELETE /api/conversations/{chat_id}/messages/{message_id}/feedback` | Removes the rating and comment. Include the application/json content type. |
| `DELETE /api/conversations/{chat_id}` | Deletes the owned chat and its messages. Include the application/json content type. |
| `POST /api/chat` | Accepts a message of 1–2,000 characters and an optional conversation UUID. Returns `conversation_id`, `message_id`, `answer` and `sources`. To regenerate, send the same question and the last saved answer's ID as `regenerate_message_id`. |

Sign in before using the interactive docs, readiness endpoint or chat. Send JSON for POST requests. Use the returned conversation ID for follow-ups. Omit it to start a new chat. Invitation access cannot list, open or delete saved account conversations.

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

The [52 questions](evaluation/questions.json) cover six subjects in French and English. We use them for three different checks.

| Questions | What they tell us |
| --- | --- |
| **19 development questions** (`dev`) | We use these to find mistakes and try improvements. The team has already seen them while working on the assistant. |
| **30 held-out test questions** (`heldout`) | We set these aside while choosing settings, then use them to check how well the assistant finds evidence for other questions. This run keeps the original eight and adds 22 new ones. |
| **3 questions the courses cannot answer** | We check whether the assistant acknowledges the gap and avoids guessing or citing unrelated material. We score these separately. |

### When the course notes don't have the answer

**The assistant correctly declined to answer all 3 questions and returned zero citations.** For example, the Wi-Fi notes discuss wireless networking but do not describe Wi-Fi 7 Multi-Link Operation.

> **Student** · Quels modes de Multi-Link Operation (MLO) le cours présente-t-il pour le Wi-Fi 7 ?
>
> **Study Assistant** · Ce n'est pas dans vos documents fournis.

That means “This isn't in the documents you provided.” The same reply appeared for Java `SequencedCollection` and XSLT `xsl:try` / `xsl:catch`, including the English question. This is a small check of the final replies (two development cases and one held-out case). It cannot tell us how often the assistant refuses a question it *could* answer. [Run this check locally](evaluation/README.md#does-the-assistant-say-when-the-material-is-missing).

### Retrieval benchmark

**21 December 2026 · [Pipeline version `3da5f14`](https://github.com/hadilbelhaj/study-assistant/commit/3da5f14d23ff622c888335858d7aee9c33891208)** — On the 30 held-out questions, reranking put a verified course passage first for **24 of 30 questions**, up from 22. The first five results contained **91.1%** of the expected evidence on average, up from 80.8%. These scores measure how well the assistant finds passages before it writes an answer.

| Split | Ranking | Hit@1 | Recall@1 | Recall@3 | Recall@5 | Recall@8 | Recall@10 | MRR@10 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development (19) | Hybrid | 0.895 | 0.719 | 0.886 | 0.982 | 1.000 | 1.000 | 0.939 |
| Development (19) | Hybrid + reranking | 0.947 | 0.772 | 0.904 | 0.974 | 1.000 | 1.000 | 0.965 |
| Held-out test (30) | Hybrid | 0.733 | 0.558 | 0.772 | 0.808 | 0.878 | 0.894 | 0.798 |
| Held-out test (30) | Hybrid + reranking | 0.800 | 0.603 | 0.858 | 0.911 | 0.944 | 0.944 | 0.856 |

At the application's **eight-passage cutoff**, reranking found every labeled passage for 19/19 development questions and **28/30 held-out questions**. Both gaps involved XSLT. The library example (q027) returned one of three labeled passages. The equal-priority template question (q054) missed its labeled passage even in the first ten results.

<details>
<summary>Compare dense, BM25, hybrid and reranked retrieval at five results</summary>

| Split | Ranking | Hit@5 | Precision@5 | Recall@5 | nDCG@5 |
| --- | --- | ---: | ---: | ---: | ---: |
| Development | Dense | 1.000 | 0.284 | 0.974 | 0.925 |
| Development | BM25 | 1.000 | 0.232 | 0.868 | 0.808 |
| Development | Hybrid | 1.000 | 0.284 | 0.982 | 0.925 |
| Development | Hybrid + reranking | 1.000 | 0.284 | 0.974 | 0.945 |
| Held-out test | Dense | 0.900 | 0.267 | 0.861 | 0.812 |
| Held-out test | BM25 | 0.733 | 0.180 | 0.636 | 0.604 |
| Held-out test | Hybrid | 0.867 | 0.247 | 0.808 | 0.767 |
| Held-out test | Hybrid + reranking | 0.933 | 0.287 | 0.911 | 0.848 |

Precision@5 counts the share of five returned chunks with a positive label. nDCG@5 gives more credit to relevant chunks near the top. Labels cover known supporting passages and may omit other valid evidence, so an unlabeled chunk may still be useful.

</details>

#### Dataset and scoring

Retrieval scoring uses only the 49 answerable questions. The development group has 28 labeled passages (chunks) and the held-out group has 47. They share some lectures but no labeled chunk IDs. See the [evaluation guide](evaluation/README.md) for source pages and grading criteria.

- **Scoring.** Each question has equal weight. Hit@K measures whether any labeled chunk appears in the first K results. Recall@K measures the fraction of that question's labels recovered. MRR@10 averages the reciprocal rank of the first labeled chunk, scoring zero for a miss. Matches require exact chunk IDs.
- **Index.** All 75 labeled IDs, texts, source filenames and page ranges matched the 1,134-chunk Qdrant collection `course_chunks`. The corpus ID hash matched the evaluation guide. The retired 29-row benchmark used duplicate questions and outdated labels, so its scores are excluded.
- **Ranking.** Each stage used the original question without metadata filters or chat history. Qdrant fused dense and BM25 rankings using reciprocal rank fusion (RRF). The [reranker](src/rag_study_assistant/reranker.py) scored up to 32 candidates and combined their one-based ranks using `1/(60 + hybrid_rank) + 1/(60 + reranker_rank)`.
- **Models.** Both splits used the same cached CUDA models, `Qwen/Qwen3-Embedding-0.6B` (revision `97b0c61`) and `Qwen/Qwen3-Reranker-0.6B` (revision `e61197e`).

### Reproduce the retrieval benchmark

Run from the repository root with the existing Python environment, local Qdrant collection and cached models. The [retrieval evaluator](evaluation/evaluate_retrieval.py) prints hybrid and reranked results at 1, 3, 5 and 10. It runs independently of Ollama, Redis and the API. Use development questions for tuning and reserve held-out questions for a frozen pipeline.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:QDRANT_URL = "http://127.0.0.1:6333"
.\.venv\Scripts\python.exe -m evaluation.evaluate_retrieval --split dev
.\.venv\Scripts\python.exe -m evaluation.evaluate_retrieval --split heldout
```

The benchmark run also recorded the top ten chunk IDs for each ranking. Recall@8 uses the first eight IDs. The supplemental comparison uses the standalone dense and BM25 queries and [scoring functions](evaluation/evaluate_answers.py) from the answer evaluator. These extra metrics are computed separately from the standard console summary.

### Answer quality

The [answer evaluator](evaluation/evaluate_answers.py) runs the 19 answerable development cases through retrieval, context assembly, generation and citation checks. It also requires local Ollama and a browser for PDF export.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:QDRANT_URL = "http://127.0.0.1:6333"
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe -m evaluation.evaluate_answers --run gpu-dev
```

The answer benchmark writes `results.json`, `checks.json` and HTML/PDF reports under `evaluation/runs/gpu-dev/`. Use a new run name for an independent benchmark. Keep reports local because they contain course excerpts. The same model generates and reviews answers, so treat automatic grades as prompts for manual review.

### Offline checks

Run the tests and lint checks in the development environment with pytest, Docling and Ruff installed.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
```
