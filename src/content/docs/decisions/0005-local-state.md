---
title: "0005 · Separate inference, sessions and saved chats"
description: "Keep registered conversations available after a short-lived session ends."
---

Keep registered conversations available after a short-lived session ends.

## Context

A returning student needs their saved chats. An invitation only grants temporary access.
The API also needs a local generation model.

## Decision

Compose runs the API, Redis and Qdrant. Ollama runs on the host. Redis keeps
sessions and invitation history. SQLite in the API's data volume stores accounts,
saved conversations and feedback. `api.main.chat_endpoint` chooses the history path.

## Alternatives considered

Redis session history alone would lose access to saved chats after the session expires.
Keeping the model inside the API image would couple model provisioning to app builds.

## Consequences

Chat ownership and expiry are explicit. Deployments require separate host connectivity
and durable storage. The API lock limits concurrent inference within each process.

## Evidence

`tests/test_history.py` covers ownership, expiry, feedback versions and deletion
during inference. See the [storage lifecycle](../../explanation/architecture/#what-persists)
and `docker-compose.yml` for deployment details.

Last verified · 2026-12-27
