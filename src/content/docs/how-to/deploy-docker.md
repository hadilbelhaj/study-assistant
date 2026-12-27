---
title: "Deploy with Docker Compose"
description: "Start the local web app against a prepared index and keep its databases private."
---

Start the local web app against a prepared index and keep its databases private.

## Confirm the prerequisites

Use Docker Desktop with Linux containers, Compose GPU support and an NVIDIA GPU
compatible with the image's CUDA build. Start Ollama on the host with `qwen2.5:7b`.
Run the following from the repository root in PowerShell.

```powershell
docker compose -f docker-compose.yml config --quiet
docker compose -f docker-compose.yml ps --all
docker volume inspect qdrant_storage --format "{{.Name}}"
docker ps --filter volume=qdrant_storage --format "{{.Names}}"
ollama list
```

Expect silent validation, a service listing, `qdrant_storage`, at most one
running volume owner and the configured model. **Stop if another Qdrant instance
owns that volume.** Never run two servers against it.

The base file uses an external volume and `pull_policy: never` for Qdrant. On a
new machine, first acquire the exact Qdrant image pinned in `docker-compose.yml`
and create the named volume. An empty volume contains no courses.
Start Qdrant alone and [index your course](../add-course/) from the host before
serving questions. Match the collection name in the host and image configurations.

## Preview the deployment

The explicit base file excludes any local SMTP override. Use this path for
invitation access. Preserve your normal override files on an existing signup deployment.

```powershell
docker compose -f docker-compose.yml --dry-run up -d --build --wait
```

Expect a plan for the API, Redis and Qdrant. Review any proposed recreations.
The image installs CUDA PyTorch. The `hf_cache` volume is separate from your
host cache. The API defaults to offline mode. With an empty cache, allow a
first-run download by setting `HF_HUB_OFFLINE` to `0` in your shell before startup.

## Start and verify

The next command builds the API, starts services and can replace containers.
Use it only after reviewing the plan. Keep the Compose project name stable to reuse
the account and model volumes.

```powershell
docker compose -f docker-compose.yml up -d --build --wait
Invoke-RestMethod http://127.0.0.1:8000/health/live
```

Expect `status` to be `alive`. Issue a private invitation using the
[operator command](../../reference/api-cli/#operator-commands). Open
[localhost](http://localhost:8000/) in a browser that accepts secure localhost
cookies, or use your HTTPS entry point. Sign in and ask about an indexed page.
Compare the cited file and page with your PDF. If downloads were enabled, set
`HF_HUB_OFFLINE` back to `1` and recreate the API with the populated cache.

If you change only the app, use the same Compose files you deployed with and
target `api` with `--no-deps`. Never remove the data volumes to fix a startup
failure. See [configuration](../../reference/config/) for endpoints and
[architecture](../../explanation/architecture/) for storage ownership.

Last verified · 2026-12-27
