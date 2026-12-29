---
title: Deploy or roll back the API
description: Rehearse a pinned CUDA image with an isolated API, then switch or restore the local service.
---

Test a published image on your GPU before you decide to replace the local API.

## Prepare the laptop

Use PowerShell at the repository root with Python 3.13, Docker Desktop in Linux
mode and the [existing Compose deployment](../deploy-docker/). Keep the same
Compose project, local overrides and email configuration. Run one release at a
time. The GPU test uses the existing Qdrant index, the cached embedding and
reranking models, and the host's Ollama model. Keep Redis and Qdrant running.

Sign in to GHCR with package read access using the
[registry instructions](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry).
Keep your token out of shell arguments and files.
Copy the full **Pin with** reference from a successful **Publish CUDA image** job.

```powershell
$image = Read-Host "Paste the full ghcr.io image reference with @sha256 digest"
```

Expect a prompt. Paste the [image reference](../../reference/container-image/).
The operator script accepts only this project's digest format. Tags such as
`latest` can move between a test and a deployment.

## Rehearse with the main API stopped

Use this option with the original API container still present but stopped.
The script downloads the image if needed and starts a temporary Compose project
using `scripts/compose.rehearsal.yml`. It needs the existing
`rag-study-assistant_default` network and `rag-study-assistant_hf_cache` volume.
It uses a random loopback port, a read-only model cache and an in-memory database.
It excludes the account volume and the local email override.

```powershell
python scripts/deploy_api.py rehearse $image
```

Expect a GPU report, a healthy candidate API and the original image ID after
rollback. The temporary API is removed. The main API stays stopped.
The probe in `scripts/check_gpu.py` asks a Java question through `rag_query`
without creating a chat. It requires CUDA for both retrieval models and a mapped
course citation with a page. Ollama's reported video memory is a separate measurement.

## Check the running API

For a live release, first run the existing API with its usual settings.
Schedule a quiet period. Model loading can compete with active chats for GPU memory.

```powershell
python scripts/deploy_api.py status
python scripts/deploy_api.py verify $image
```

Expect the active image ID, database schema, signup setting and GPU report.
Verification can pull a missing image. It leaves the running API in place.

## Switch the API

This command repeats verification and briefly interrupts chat.
It replaces the local `rag-study-assistant:previous` tag with the running image
and targets only the API. Keep the Docker image and cache available for recovery.

```powershell
python scripts/deploy_api.py deploy $image
```

Expect a healthy API with the requested image ID. The script checks liveness,
unauthenticated access denial, signup, database schema, Redis, Qdrant and Ollama.
A failed switch triggers an attempt to restore the saved image. Check the reported
image ID before retrying. A failure before the switch leaves the API in place.

The operator passes `STUDY_API_IMAGE` and `PUBLIC_SIGNUP` to that Compose command
only. Restarting the container keeps its configuration. A separate Compose
recreation can select `rag-study-assistant:local` and the default signup setting
again. Keep using the operator for releases.

## Roll back manually

After a live deployment, restore the saved image without pulling or building.
This briefly interrupts the API. A rehearsal does not create a live rollback tag.

```powershell
python scripts/deploy_api.py rollback
python scripts/deploy_api.py status
```

Expect the previous image ID and a ready API. Rollback replaces the application
image only. It cannot undo database writes or restore deleted data. Use a
separate migration plan for schema changes.

Last verified · 2026-12-29
