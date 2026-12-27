---
title: "API and command line"
description: "Find the routes, session requirements and operator commands exposed by the project."
---

Find the routes, session requirements and operator commands exposed by the project.

## HTTP routes

The route table comes from `api/auth.py` and `api/main.py`.
The app mounts its static frontend at `/`. Anonymous visits to the root receive
the sign-in page. Authentication uses the `__Host-study-session` cookie with
Secure, HttpOnly and SameSite Strict set. The session lifetime is eight hours.
Use same-origin JSON for writes, including login and DELETE. The middleware
rejects a cross-site fetch header or missing JSON content type with 403.

<!-- generated:routes -->

| Method | Route | Handler |
| --- | --- | --- |
| GET | `/auth/options` | `options` |
| POST | `/auth/register` | `register` |
| POST | `/auth/verify` | `verify` |
| POST | `/auth/sign-in` | `sign_in` |
| POST | `/auth/login` | `login` |
| POST | `/auth/logout` | `logout` |
| GET | `/health/live` | `liveness` |
| GET | `/health/ready` | `readiness` |
| GET | `/api/conversations` | `list_conversations` |
| GET | `/api/conversations/{chat_id}` | `read_conversation` |
| DELETE | `/api/conversations/{chat_id}` | `delete_conversation` |
| PUT | `/api/conversations/{chat_id}/messages/{message_id}/feedback` | `save_feedback` |
| DELETE | `/api/conversations/{chat_id}/messages/{message_id}/feedback` | `remove_feedback` |
| POST | `/api/chat` | `chat_endpoint` |

<!-- end -->

`GET /health/live` returns `{"status":"alive"}`. The protected readiness route
checks SQLite schema, Redis, Qdrant collection listing and Ollama model listing.
A ready response does not certify that the required models and chunks exist.

## Sign-in

| Path | Request or result |
| --- | --- |
| `/auth/options` | Returns a `signup` boolean. |
| `/auth/login` | Supply an email and one-time invitation code. |
| `/auth/register` | With signup enabled, supply an email. A 202 response contains a ticket. |
| `/auth/verify` | Supply the same email, ticket, six-digit code, display name and 15–128 character password. Use the original tab. |
| `/auth/sign-in` | Supply the registered email and password. |
| `/auth/logout` | Invalidates the session and clears the cookie. |

Verification, invitation login, sign-in and logout return 204 on success.
`api.auth._read` limits form JSON to 2,048 bytes. `accounts.request_code`
uses a ten-minute challenge. See [schemas](../schemas/) for input limits.

## Chat and history

The first request needs only a message. For example, send this JSON to
`POST /api/chat` after signing in.

```json
{"message":"Bonjour"}
```

Expect the greeting from `router.REPLIES`, an empty `sources` array and a new
`conversation_id`. Registered accounts also receive a saved `message_id`.
Reuse the conversation ID for a follow-up. Regeneration requires that same ID,
the latest assistant message ID in `regenerate_message_id` and the original
question. It returns 409 for a stale saved turn.

Account owners can list, read and delete conversations. Use feedback PUT with
`rating` equal to `1` or `-1` and an optional `comment`. Feedback DELETE removes
the rating. Both return 204. Temporary invitations cannot use saved history or ratings.

| Status | Meaning in this app |
| --- | --- |
| 400 / 413 / 422 | Invalid authentication fields or regeneration request, oversized auth body, or request schema failure |
| 401 / 403 | Missing or invalid session or credentials, or forbidden operation |
| 404 / 409 | Missing, expired or unowned conversation, or a conflict |
| 429 | Account rate limit |
| 500 / 503 | Chat processing failure or unavailable dependency |

## Operator commands

Run modules from the repository root with the relevant environment.
The API container already has the application's dependencies and internal endpoints.

<!-- generated:cli -->

| Module | Argument | Choices or requirement |
| --- | --- | --- |
| `rag_study_assistant.invitations` | `action` | issue, revoke |
| `rag_study_assistant.feedback` | `--html` | optional |
| `rag_study_assistant.verification_email` | `--test-self` | required |

<!-- end -->

| Invocation | Effect |
| --- | --- |
| `python -m rag_study_assistant.ingest` | Parse PDFs on the host with Docling installed. |
| `python -m scripts.index_qdrant` | Upsert all processed JSONL files. |
| `python -m scripts.run_cli` | Start a conversation. Requires reachable Redis, Qdrant and Ollama. Type `quit` to exit. |
| `docker compose exec api python -m rag_study_assistant.invitations issue` | Prompt for an individual email. Prints one private code valid for 24 hours. Use `revoke` for that invitation identity. |
| `docker compose exec -T api python -m rag_study_assistant.feedback` | Print counts. Adding `--html` emits private feedback details. |
| `.\scripts\review-feedback.ps1 -NoOpen` | Save the private snapshot without opening a browser. |
| `.\scripts\setup-gmail.ps1` | Configure local Gmail credentials and the Compose override. Adding `-Activate` recreates the API. Use `-Rotate` to replace credentials. |
| `docker compose exec -T api python -m rag_study_assistant.verification_email --test-self` | Send a test email to the configured sender. |

The [manual benchmark guide](../../how-to/run-evaluations/) supports both evaluator
locations. `evaluate_retrieval` accepts `--split dev` or `--split heldout`.
`evaluate_answers` supports `--run` and `--report-only`. The reorganized
`evaluation.manual.evaluate_answers` also supports `--full`, `--docker` and
`--checkpoint-only`. With that version, `python -m evaluation.manual.evaluate_answers --full --checkpoint-only --run manual-repeat`
runs the complete set on the host and saves a checkpoint. Keep private runs local.

Last verified · 2026-12-27
