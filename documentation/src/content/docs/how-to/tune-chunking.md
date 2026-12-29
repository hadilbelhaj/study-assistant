---
title: "Tune chunk size"
description: "Compare passage sizes while holding the source PDFs and retrieval settings fixed."
---

Compare passage sizes while holding the source PDFs and retrieval settings fixed.

1. Record the baseline from [configuration](../../reference/config/). Keep
   a short list of development questions with their expected pages.
2. Use a separate working copy. Change only `chunking.chunk_size_tokens` to
   another positive integer. Give the experiment an empty `paths.processed_dir`
   and unused `qdrant.collection`. Keep the originals for rollback.
3. Verify what the host will use.

```powershell
.\.venv\Scripts\python.exe -c "from rag_study_assistant.config import get_config; c=get_config(); print(c.chunking.chunk_size_tokens, c.paths.processed_dir, c.qdrant.collection)"
```

Expect the new size, empty output directory path and isolated collection name.
The baseline token setting is `500`. Leave `chunk_overlap_pct` and `separators`
alone. Neither reaches `ingest.build_chunker`.

4. [Reparse and index](../add-course/#parse-the-pdf) the same PDFs. Check tables,
   split definitions and short passages. `chunk_document` skips contextualized
   text shorter than 80 characters after trimming.
5. Resolve labels again from the same passages and pages. A changed text or
   index changes `make_chunk_id`. Keep revised labels outside the frozen dataset.
6. Compare development Recall@8, missing reference passages, cited pages and
   incomplete answers. Inspect any loss before choosing a size. Reserve held-out
   questions for a final comparison. Restore the original working copy to roll back.

Last verified · 2026-12-27
