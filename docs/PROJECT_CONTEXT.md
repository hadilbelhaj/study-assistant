# Project context — RAG Study Assistant

Historical handover as of 2026-12-17. Verify against checkout before relying on implementation details.

## Purpose and constraints
Local study assistant for university classmates, answering from course PDFs in French and English with page-level citations. Current corpus includes Java collections, XML/XPath/XSLT and wireless networking. Windows 11, Lenovo LOQ, i5-13450HX, RTX 3050 6 GB, 16 GB RAM, 512 GB SSD. PowerShell; project root `C:\Users\hadil\Desktop\Rag-project-draft\rag-study-assistant`. Local Python previously 3.13.15; package requires >=3.12. GitHub repository shown as `hadilbelhaj/study-assistant`.

## Architecture
```text
PDFs -> Docling -> normalized chunks + metadata -> Qdrant
Question -> routing / optional rewriting -> dense + sparse retrieval
         -> native Qdrant RRF -> cross-encoder reranking
         -> context with source IDs -> Ollama -> answer + citations
Redis conversation history <-> orchestration
FastAPI + bundled static frontend -> orchestration
```
Earlier prototypes used FAISS, Python BM25 and Python RRF; these are historical, not the intended current path. Chunking evolved from recursive splitting to a reported Docling HybridChunker implementation; inspect actual ingestion code and effective settings rather than assuming either algorithm. Processed chunks should remain rebuildable source data; Qdrant is an index, not the only source of truth.

## Configuration baseline (reported)
| Component | Value |
|---|---|
| Dense model | Qwen/Qwen3-Embedding-0.6B, 1024 dimensions, cosine |
| Sparse | BM25, Qdrant sparse vector `sparse`, IDF modifier |
| Dense vector name | `dense` |
| Fusion | Qdrant native RRF |
| Candidate / final K | 20 / 5 |
| Reranker | Qwen/Qwen3-Reranker-0.6B |
| Generation | Ollama `qwen2.5:7b` |
| Chunk config | 500 tokens, overlap 0.15 (effective use unverified) |
| Qdrant collection | `course_chunks` |
| Metadata filters | course, study_year, semester |
| Redis history | key `study-assistant:conversation:<uuid>:messages`, TTL 86400 s, max 20 messages |
| Paths | data/raw, data/processed |

Chunk schema historically includes id, text, course, lecture, section, doc_type, language, source_file, page_start, page_end, study_year, semester. Preserve canonical IDs across storage, ranking and citation. Verify actual payload schema and ID generation. Earlier semester validation rejected `S2` for a raw path; current status unknown.

## Repository map (verify names and signatures)
`src/rag_study_assistant/`: ingest, embed, qdrant_storage, retrieve, reranker, context, generate, rag, query_rewriter, conversation_store, ollama_client, API and frontend. `retrieve_stages()` and `retrieve()` were discussed as diagnostic/public retrieval interfaces. `evaluation/`, `scripts/`, `tests/` exist historically. Inspect before creating replacements. Models use cached loaders (`lru_cache` reported). Pydantic config loaded from root `config.yaml`; environment overrides for service endpoints. Setuptools src layout and bundled frontend package data; pyproject is dependency source of truth.

API: POST `/api/chat` with `message` and optional conversation identifier (verify schema); returns conversation_id, answer, sources. `/health/live` checks process; `/health/ready` checks Redis, Qdrant and Ollama connectivity, not inference quality. API serializes inference with a lock. Sources use [S1] etc. and chunk/file/page metadata. Greeting bypass and no-answer behavior intended. Verify actual prompt, citation extraction, history semantics and rewriting.

## Deployment decisions and observed state
First deployment local; reuse Qdrant, fresh Redis, keep Ollama native Windows for GPU, API CPU-only. No Kubernetes, reverse proxy, separate frontend service or extra infrastructure at this stage. Compose default network, API port 127.0.0.1:8000, Qdrant 127.0.0.1:6333, Redis not published. API env QDRANT_URL=http://qdrant:6333, REDIS_URL=redis://redis:6379/0, OLLAMA_HOST=http://host.docker.internal:11434. Host-local Python uses localhost endpoints; Redis is now internal-only, so do not assume host Redis connectivity. Retrieval-only diagnostics should not need Redis.

Qdrant 1.19.1, digest `qdrant/qdrant@sha256:12364fe851b9f17356fc88189fc06d1b521262e04659ec7345975b00c9246a10`. External volume `qdrant_storage` reused; original manually created container stopped and retained. Redis 7.4.11 observed (`redis:7-alpine`), AOF enabled, `rag-study-assistant_redis_data`. Model cache `rag-study-assistant_hf_cache` mounted at `/app/model_cache`, writable by non-root app user. API image `rag-study-assistant:local`, Python 3.13.18, torch 2.16.0+cpu, no CUDA, 2.21 GB disk usage. Native Ollama model qwen2.5:7b Q4_K_M available. No proof of GPU utilization during latest request.

## Rationale
Hybrid retrieval balances semantic matching and exact terminology; RRF combines ranks without assuming comparable dense/sparse scores; cross-encoder improves candidate ordering but adds compute. Redis separates conversation state from vector storage. Persistent volumes avoid reindexing and repeated downloads. These are design intentions, not proof of quality. Evaluate before replacing models or tuning K.
