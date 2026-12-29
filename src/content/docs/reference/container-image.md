---
title: API container image
description: Which builds GitHub publishes, what each tag identifies and how to pin a verified CUDA image.
---

Use this reference to identify the private API image for a specific commit.

## Image names

GitHub Container Registry (GHCR) stores the image at
`ghcr.io/hadilbelhaj/study-assistant`. You need package read access to pull it.
The [GitHub registry guide](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)
describes authentication.

| Suffix | Meaning |
| --- | --- |
| `:latest` | The most recent image promoted by the publishing job. This tag moves. |
| `:sha-<commit>` | The build for the full 40-character Git commit on `main`. |
| `@sha256:<digest>` | The exact image content. Save this reference for a reproducible deployment or rollback. |

The **Publish CUDA image** job writes both tags and the digest to the GitHub
Actions run summary. The Python package version has no effect on these tags.

## Publication checks

In `.github/workflows/ci.yml`, `publish_image` runs on pushes to this repository's
`main` branch after Ruff, Python tests, the CPU build, offline DeepEval checks
and the documentation build pass. Only this job requests package write access.

The `Dockerfile` checks the API import, liveness function, configuration, frontend
files, non-root user and PyTorch variant with networking disabled. The published
image targets Linux x86-64 with CUDA 13.0. GPU inference needs a compatible host.

In `tools/ci/publish-image.sh`, `check_private` requires the registry to deny anonymous
pull access. The script checks the uploaded commit tag against the build digest,
checks that `main` still points to the commit and promotes that digest to `latest`.
It reads back the new tag to verify the match.

## Runtime boundary

The image includes the API, web interface and application defaults.
Course files, model weights, account data and local credentials stay outside
the build context. Publishing leaves the [local Docker Compose setup](../../how-to/deploy-docker/)
and its volumes unchanged.

Last verified · 2026-12-29
