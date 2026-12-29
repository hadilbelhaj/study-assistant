---
title: "Change the embedding model"
description: "Test a replacement encoder without mixing incompatible vectors in one collection."
---

Test a replacement encoder without mixing incompatible vectors in one collection.

1. Start with a separate checkout and the full host environment from
   [Add a course](../add-course/). Save the current configuration and baseline
   results. Pick a Sentence Transformers encoder whose tokenizer and weights
   are available to you.
2. Set `embedding.model` in the copy of `config.yaml`. Leave the live API alone.
   Use a new `qdrant.collection` and an empty `paths.processed_dir`.
3. Check the output dimension before indexing. Loading the encoder may download
   weights unless you use the offline setting below.

```powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv\Scripts\python.exe -c "from rag_study_assistant.embed import embed_query; print(len(embed_query('dimension check')))"
```

Expect a positive integer. The baseline prints `1024`. Set `embedding.dimension`
to the observed value. If the files are unavailable, stop and provision the model
before continuing.

4. Follow [Parse the PDF and index it](../add-course/#parse-the-pdf) for the full
   corpus. The tokenizer also changes in `ingest.build_chunker`. An existing
   `already_processed.json` can cause a silent skip.
5. Compare the same development questions. Revalidate any changed chunk IDs
   against the original pages before scoring. Check that query and document
   encoding use the same model in `embed.py`.
6. Keep the old configuration and collection until the comparison is complete.
   For a rollback, restore the original configuration and start a new process.
   For Compose, rebuild the API with its original configuration and cache.

See [configuration](../../reference/config/) for settings that the application caches.

Last verified · 2026-12-27
