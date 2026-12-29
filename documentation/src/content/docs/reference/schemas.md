---
title: "Data schemas"
description: "Look up the stored passage fields and request and response shapes."
---

Look up the stored passage fields and request and response shapes.

The following tables come from the Pydantic declarations in `schemas.py`,
`api/schemas.py` and `api/auth.py`. “Required” means the caller must supply the
field. A nullable value can still be required. A factory such as `list` supplies
a new default for every instance.

<!-- generated:schemas -->

## Chunk

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `id` | `UUID` | `Required` | `—` |
| `document_id` | `str` | `Required` | `—` |
| `text` | `str` | `Required` | `min_length=1` |
| `course` | `str` | `Required` | `—` |
| `study_year` | `str` | `Required` | `—` |
| `semester` | `Literal['S1', 'S2']` | `Required` | `—` |
| `lecture` | `str` | `Required` | `—` |
| `doc_type` | `Literal['lecture', 'exercise', 'exam']` | `Required` | `—` |
| `language` | `Literal['fr', 'en']` | `Required` | `—` |
| `source_file` | `str` | `Required` | `—` |
| `page_start` | `int or None` | `Required` | `—` |
| `page_end` | `int or None` | `Required` | `—` |
| `section` | `str or None` | `Required` | `—` |
| `chunk_index` | `int` | `Required` | `—` |

## EvaluationExample

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `id` | `str` | `Required` | `—` |
| `question` | `str` | `Required` | `min_length=1` |
| `course` | `str` | `Required` | `—` |
| `study_year` | `str` | `Required` | `—` |
| `semester` | `Literal['S1', 'S2']` | `Required` | `—` |
| `answerable` | `bool` | `True` | `—` |
| `relevant_chunk_ids` | `list[str]` | `Required` | `—` |

## ChatRequest

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `message` | `str` | `Required` | `min_length=1, max_length=2000` |
| `conversation_id` | `UUID or None` | `None` | `—` |
| `regenerate_message_id` | `int or None` | `None` | `gt=0` |

## SourceResponse

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `id` | `str` | `Required` | `—` |
| `chunk_id` | `str or None` | `None` | `—` |
| `chunk_ids` | `list[str]` | `list` | `—` |
| `course` | `str or None` | `None` | `—` |
| `lecture` | `str or None` | `None` | `—` |
| `section` | `str or None` | `None` | `—` |
| `source_file` | `str or None` | `None` | `—` |
| `page_start` | `int or None` | `None` | `—` |
| `page_end` | `int or None` | `None` | `—` |

## ChatResponse

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `conversation_id` | `UUID` | `Required` | `—` |
| `message_id` | `int or None` | `None` | `—` |
| `answer` | `str` | `Required` | `—` |
| `sources` | `list[SourceResponse]` | `list` | `—` |

## ConversationSummary

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `id` | `UUID` | `Required` | `—` |
| `title` | `str` | `Required` | `—` |
| `updated_at` | `int` | `Required` | `—` |
| `expires_at` | `int` | `Required` | `—` |

## SavedMessage

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `id` | `int` | `Required` | `—` |
| `role` | `Literal['user', 'assistant']` | `Required` | `—` |
| `content` | `str` | `Required` | `—` |
| `sources` | `list[SourceResponse]` | `Required` | `—` |
| `created_at` | `int` | `Required` | `—` |
| `rating` | `int or None` | `None` | `—` |
| `comment` | `str or None` | `None` | `—` |

## AnswerFeedback

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `rating` | `int` | `Required` | `strict=True` |
| `comment` | `str or None` | `None` | `max_length=1000` |

## Invitation

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `email` | `str` | `Required` | `max_length=254` |
| `code` | `str` | `Required` | `max_length=128` |

## Signup

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `email` | `str` | `Required` | `max_length=254` |

## Credentials

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `email` | `str` | `Required` | `max_length=254` |
| `password` | `str` | `Required` | `min_length=1, max_length=128, repr=False` |

## Verification

| Field | Type | Default | Constraints |
| --- | --- | --- | --- |
| `email` | `str` | `Required` | `max_length=254` |
| `password` | `str` | `Required` | `min_length=15, max_length=128, repr=False` |
| `ticket` | `str` | `Required` | `pattern='^[A-Za-z0-9_-]{43}$', repr=False` |
| `code` | `str` | `Required` | `pattern='^[0-9]{6}$', repr=False` |
| `display_name` | `str` | `Required` | `min_length=1, max_length=60` |

<!-- end -->

## Rules beyond the field types

- `ingest.get_document_id` hashes PDF bytes with SHA-256.
  `make_chunk_id` takes UUIDv5 over the document hash, original chunk index
  and contextualized text joined with vertical bars using the URL namespace.
- `EvaluationExample.validate_labels` requires positive labels exactly when
  a question is answerable. Additional grading fields live in the manual dataset.
- `context._render` assigns display labels after merging. `chunk_id` identifies
  the first member. `chunk_ids` lists every member. A page range spans the block.
- `ChatRequest` strips surrounding whitespace. `AnswerFeedback.check_rating`
  permits only integers 1 and -1. Blank comments become null. Embedded null
  characters are rejected.
- `database.py` defines the SQLite tables for users, conversations, messages
  and feedback. Expiry is measured from creation. `history.AccountHistory`
  excludes expired or unowned chats even before the next cleanup.

Last verified · 2026-12-27
