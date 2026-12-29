---
title: "Repository layout"
description: "Locate the code, operator tools, public results and private data."
---

Locate the code, operator tools, public results and private data.

<!-- generated:layout -->

| Directory | Python modules |
| --- | --- |
| `src/rag_study_assistant` | `accounts.py`, `config.py`, `context.py`, `conversation_store.py`, `database.py`, `embed.py`, `feedback.py`, `generate.py`, `history.py`, `ingest.py`, `invitations.py`, `language.py`, `ollama_client.py`, `qdrant_storage.py`, `query_rewriter.py`, `rag.py`, `reranker.py`, `retrieve.py`, `router.py`, `schemas.py`, `verification_email.py` |
| `src/rag_study_assistant/api` | `auth.py`, `main.py`, `schemas.py` |
| `scripts` | `check_gpu.py`, `check_redis.py`, `deploy_api.py`, `index_qdrant.py`, `reset_qdrant.py`, `run_cli.py` |

<!-- end -->

| Path | Contents |
| --- | --- |
| `src/rag_study_assistant/frontend/` | Packaged chat and login pages, CSS and JavaScript |
| `examples/first_question.py` | Public single-passage exercise |
| `scripts/` | Host CLI, indexing and operator scripts. The legacy reset script targets collection deletion. Keep it out of normal setup. |
| `config.yaml`, `pyproject.toml` | Runtime defaults and Python package dependencies |
| `Dockerfile`, `docker-compose.yml`, `docker-compose.smtp.yml` | API image, base services and optional mail settings |
| `data/raw/`, `data/processed/` | Private course PDFs, chunk JSONL and processing state |
| `evaluation/manual/` | Manual questions, retrieval evaluation and answer checks |
| `evaluation/deepeval/` | Golden schema, adapter, isolated judges, synthetic fixtures and private run directories |
| `tests/` | Unit tests for processing, retrieval, generation, authentication and storage |
| `documentation/src/content/docs/`, `documentation/astro.config.mjs` | Starlight pages and sidebar navigation |
| `documentation/public/`, `documentation/src/components/` | Shared workflow diagram, favicon and diagram component |
| `documentation/tools/` | Reference generator, numeric benchmark snapshots and verification scripts |
| `documentation/notes/`, `documentation/evaluation/` | Historical handovers, research and evaluation instructions outside the public site |
| `.github/workflows/ci.yml` | [Five CI checks and two publishing jobs](../../explanation/ci-cd/) for the documentation and [private CUDA image](../container-image/) |
| `tools/ci/` | Image publishing script and offline registry tests |

The package definition in `pyproject.toml` includes the frontend and excludes
the course data. The evaluation directory layout can vary by checkout.
See [the audit](../documentation-audit/) for historical pages.

Last verified · 2026-12-29
