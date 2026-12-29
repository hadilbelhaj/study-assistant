---
title: API container image
description: Which builds GitHub publishes, what each tag identifies and how to pin a verified CUDA image.
---

Use this reference to identify the private API image for a specific commit.

## Image names

The publishing job targets `ghcr.io/hadilbelhaj/study-assistant` in GitHub
Container Registry (GHCR). You need package read access to pull a private image.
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

In `.github/workflows/ci.yml`, `publish_image` stays off until the repository
variable `GHCR_PACKAGE_ID` holds the numeric ID of the approved private package.
Once enabled, the job runs on pushes to this repository's
`main` branch after Ruff, Python tests, the CPU build, offline DeepEval checks
and the documentation build pass. Only this job requests package write access.

The `Dockerfile` checks the API import, liveness function, configuration, frontend
files, non-root user and PyTorch variant with networking disabled. The published
image targets Linux x86-64 with CUDA 13.0. GPU inference needs a compatible host.

In `tools/ci/publish-image.sh`, `check_private` requires GitHub to report an existing
private package with that exact ID and GHCR to deny anonymous pull access. The job checks both
conditions before the build and again before upload. A missing package blocks
publication. A [workflow that creates a package](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions#default-permissions-and-access-settings-for-packages-modified-through-workflows)
can inherit the public repository's visibility.

The package owner must grant this repository write access under **Manage Actions
access** in the private package settings. GitHub warns that forks of public
repositories may also gain read access. Keep private data outside the image.

The script checks the uploaded commit tag against the build digest, checks that
`main` still points to the commit and promotes that digest to `latest`. It reads
back the new tag to verify the match.

## Runtime boundary

The image includes the API, web interface and application defaults.
Course files, model weights, account data and local credentials stay outside
the build context. Publishing leaves the [local Docker Compose setup](../../how-to/deploy-docker/)
and its volumes unchanged.
Follow [Deploy or roll back the API](../../how-to/release-api/) to test a digest
on your laptop and switch the service.

Last verified · 2026-12-29
