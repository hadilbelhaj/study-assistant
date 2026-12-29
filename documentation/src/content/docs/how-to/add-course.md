---
title: "Add a course"
description: "Turn a PDF into searchable passages in an isolated course collection."
---

Turn a PDF into searchable passages in an isolated course collection.

Use PowerShell from a clean checkout with Python 3.13, a reachable Qdrant server
and an unused collection name. Use a separate checkout for experiments. Keep
your existing database, raw files and processing state intact. Only use documents
you can store and share with everyone who can sign in.

## Prepare the host

Use a host environment for ingestion. The API image omits Docling. These commands
install the full project and the Docling version used for the ingestion check.
First use can download tokenizer, parser and model files.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install . "docling==2.122.0"
```

Expect successful installation of `rag-study-assistant` and `docling`.
In `config.yaml`, set `qdrant.collection` to an unused name. Use an empty
`paths.processed_dir`. If you intend to extend an existing course library, first
test in isolation, then prepare a separate index from the full library.

## Parse the PDF

Place one PDF under `data/raw/<study_year>/<semester>/<course>/`.
For example, use `data/raw/ing1/S1/xml/lecture1-comments.pdf` for a lesson on XML
comments. Use `S1` or `S2`. The filename prefixes `lecture`, `td`, `tp` and
`examen` set the document type. See `ingest.resolve_metadata`.

```powershell
.\.venv\Scripts\python.exe -m rag_study_assistant.ingest
Get-ChildItem data/processed -Recurse -Filter *.jsonl
```

Expect a JSONL file whose name is the PDF content hash. If you changed
`paths.processed_dir`, inspect that directory instead. Check the log for
`Wrote chunks` or `Skipping already processed`. A zero exit code alone cannot
confirm success. The batch loop catches individual conversion errors.
Open a row locally and compare its text, filename and page range with the PDF.

## Index and check

The next command upserts **every JSONL file** in the configured processed directory.
Confirm the target before writing. The script will create a missing collection.
It does not remove stale chunks.

```powershell
$env:QDRANT_URL = "http://127.0.0.1:6333"
.\.venv\Scripts\python.exe -c "from rag_study_assistant.config import get_config; print(get_config().qdrant)"
```

Expect your local URL and the isolated collection name. Stop if the name is wrong.

```powershell
.\.venv\Scripts\python.exe -m scripts.index_qdrant
```

Expect `Qdrant indexing completed.` and a positive point count.
With Ollama running and the models available, ask a question from your lesson.
For the example topic, run the following.

```powershell
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe -c "from rag_study_assistant.rag import rag_query; r=rag_query('Which characters cannot appear together inside an XML comment?'); print(r['answer'], r['sources'])"
```

Expect a rule about consecutive hyphens and a source pointing to your PDF.
If the answer lacks a source, check the JSONL text before adding more documents.
The indexing loop lives in `scripts/index_qdrant.py`. The [retrieval explanation](../../explanation/retrieval/)
describes how the source list is built.

Last verified · 2026-12-27
