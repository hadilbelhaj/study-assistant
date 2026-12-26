# Configuration

Look up the values read from the repository root, host environment and Compose file.

## File settings

`config.get_config()` reads `config.yaml` relative to the working directory.
`AppConfig` rejects unexpected fields. A process caches the result.
Start a new host process after edits. The Dockerfile copies the file into
the image, so an image rebuild is necessary after changing it.

<!-- generated:config -->

| Key | YAML value | Type | Validation |
| --- | --- | --- | --- |
| `embedding.model` | `"Qwen/Qwen3-Embedding-0.6B"` | `str` | — |
| `embedding.dimension` | `1024` | `int` | gt=0 |
| `generation.provider` | `"ollama"` | `str` | — |
| `generation.model` | `"qwen2.5:7b"` | `str` | — |
| `chunking.chunk_size_tokens` | `500` | `int` | gt=0 |
| `chunking.chunk_overlap_pct` | `0.15` | `float` | ge=0, lt=1 |
| `chunking.separators` | `["\n\n", "\n", ". ", "? ", "! ", " "]` | `list[str]` | — |
| `paths.raw_dir` | `"data/raw"` | `Path` | — |
| `paths.processed_dir` | `"data/processed"` | `Path` | — |
| `retrieval.top_k` | `8` | `int` | gt=0 |
| `retrieval.candidate_k` | `32` | `int` | gt=0 |
| `reranker.model` | `"Qwen/Qwen3-Reranker-0.6B"` | `str` | — |
| `qdrant.url` | `"http://localhost:6333"` | `str` | — |
| `qdrant.collection` | `"course_chunks"` | `str` | — |

<!-- end -->

The application always calls Ollama. `generation.provider` is descriptive.
`ingest.build_chunker` passes only the size setting to the tokenizer and
enables peer merging and repeated table headers. The overlap and separator
fields are validated but unused. `retrieve.retrieve_stages` uses the configured
limits rather than the lower-level defaults in `qdrant_storage.hybrid_search`.

## Runtime overrides

| Variable | Host behavior | Compose behavior |
| --- | --- | --- |
| `QDRANT_URL` | Overrides the YAML URL in `get_config` | `http://qdrant:6333` |
| `REDIS_URL` | `redis://localhost:6379/0` in `ConversationStore` and `invitations.connect` | `redis://redis:6379/0`, internal only |
| `OLLAMA_HOST` | `http://localhost:11434` in `get_ollama_client` | `http://host.docker.internal:11434` |
| `APP_DATABASE_PATH` | `data/app/study.sqlite3` in `database.initialize` | `/app/data/study.sqlite3` in `app_data` |
| `HF_HUB_OFFLINE` | Set to `1` to require cached Hugging Face assets | Defaults to `1`, cache in `hf_cache` |
| `PUBLIC_SIGNUP` | `accounts.signup_enabled` requires `1` and a credentials path | Defaults to `0` |
| `SMTP_CREDENTIALS_FILE` | Points to a private file | SMTP override mounts `/run/secrets/gmail_smtp` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_STARTTLS` | `verification_email._credentials` requires Gmail, port 587 and STARTTLS | `docker-compose.smtp.yml` sets `smtp.gmail.com`, `587`, `true` |

The base file publishes only loopback ports 8000 and 6333. Redis data lives
in `redis_data`. The external volume `qdrant_storage` belongs to one Qdrant
server at a time. Host and container model caches are independent.
See [deployment](../how-to/deploy-docker.md).

Last verified · 2026-12-26
