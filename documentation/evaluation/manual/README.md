# Manual evaluation and course benchmarks

Use the scripts in `evaluation/manual/` to run the course tests and compare prompts.
Scripts calculate retrieval scores and flag answers for human review. The local
Ollama model also grades its own answers, so check the cited pages yourself.

- [Run all 52 cases](#evaluate-the-production-hybrid-prompt-on-all-52-questions)
- [Compare prompts](#compare-the-current-and-proposed-prompts-manually)
- [Check refusals](#does-the-assistant-say-when-the-material-is-missing)
- [Measure retrieval](#retrieval-only)
- [Review the grading criteria](#how-to-grade)

## Course evaluation set

[questions.json](../../../evaluation/manual/questions.json) contains 52 questions in French (39) and English (13).
They cover Java (13), digital communications (11), XML including XPath and XSLT (11),
wireless networks (8), microprocessors (6) and semiconductors (3). Twenty questions
have multiple labeled passages.

| Question group | Answerable | Missing evidence | Total |
| --- | ---: | ---: | ---: |
| Development (`dev`) | 19 | 2 | 21 |
| Held-out test (`heldout`) | 30 | 1 | 31 |

Use the **development questions** to diagnose errors and improve the assistant.
Keep the **held-out questions** out of those decisions. Run them after choosing the
settings to check how well the same system works on other questions. The 30 answerable
test questions include the eight previously scored and 22 additions (q038–q059).
The groups share lectures but no labeled passage IDs. Other passages may also be useful.
Score the three questions without course evidence separately.

See the [DeepEval guide](../deepeval/README.md) for the separate synthetic judge tests.

## Run from the repository root in PowerShell

### Evaluate the production hybrid prompt on all 52 questions

Start Docker Desktop, the existing indexed Qdrant service and host Ollama with
`qwen2.5:7b` available. Use the existing GPU image and populated Compose model cache.
Close other GPU workloads and avoid using the chat while the benchmark runs.

```powershell
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_answers --full --docker
```

This starts a temporary worker from the Compose API image. It reads the checkout's
source code, configuration and evaluation files, writes to the run directory and
uses cached models offline. It does not start dependencies or rebuild the API.
The running API and Redis are unnecessary. The worker only reads Qdrant.
The Windows host exports the report using Edge or Chrome.

If using working local PyTorch and cached Windows model weights instead, set
`QDRANT_URL` and `OLLAMA_HOST` as in the development run below and omit `--docker`.
Use the same environment to resume. Run only one process per checkpoint.

The evaluator verifies that the deployed prompt source matches
[`hybrid_v1.txt`](../../../evaluation/manual/prompts/hybrid_v1.txt). Each question starts with no history.
It retrieves fresh evidence for all 52 questions, then calls the production
generator. The answer prompt receives no reference answers or grading notes.
Generation may skip Ollama if no evidence reaches the prompt.

- **19 development and 30 held-out answerable cases** receive separate retrieval
  summaries including Recall@8, prompt recall and provisional model reviews.
  Check the 49 answers manually before reporting quality scores.
- **Three missing-evidence cases** (q035, q036 and q037) use deterministic checks.
  The report distinguishes the raw model reply from the final application reply.
  Only the exact fallback with no returned sources passes the application check.
  A skipped model call is excluded from the raw model rate. Do not use these
  cases in retrieval averages or treat three examples as general proof of safety.

Repeat the same command to resume. Add `--run hybrid-52-v2` for a fresh run.
The default directory is `evaluation/manual/runs/hybrid-52/`. It contains `results.json`,
`checks.json`, `report.html`, `report.pdf` and `manual_review.csv`. Keep these files
local. Reports can contain private course excerpts. The CSV is created once and
never overwritten. Use the rubric on the first report page to record independent
scores. The development split is for diagnosis. Keep the held-out split for reporting.

To export an existing checkpoint again, even after a partial run, close the open PDF
and run the following without Docker or model services.

```powershell
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_answers --full --report-only
```

### Compare the current and proposed prompts manually

Keep the local Ollama instance with the original `qwen2.5:7b` model running. This
experiment reads the saved `runs/improved-v1/results.json` under `evaluation/manual` and
checks the 19 development cases against `questions.json`. It needs no Qdrant,
Redis, embedding model, reranker, or automated judge.

```powershell
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe -m evaluation.manual.compare_prompts --run hybrid-vs-refined
```

The script makes **38 fresh generations**. Each pair uses identical saved excerpts,
model digest and decoding options. The current templates come from `generate.py`
and now use the [hybrid system prompt](../../../evaluation/manual/prompts/hybrid_v1.txt). Both the hybrid
and [refined prompt](PROMPT_RESEARCH.md) receive the known question language here.
Production detects language from the original question.
Both outputs are raw Ollama answers before application cleanup. The reference,
grading notes and earlier answers stay out of the messages.

Run one process at a time. Repeat the command after Ctrl+C to resume. Each answer
is saved in `evaluation/manual/runs/hybrid-vs-refined/comparison.json`. If the prompts,
model or saved inputs change, use a new run name such as `--run prompt-comparison-2`.

Open `evaluation/manual/runs/hybrid-vs-refined/comparison.pdf`. Mark A, B, Tie or Neither
on the first page using PDF annotations. Each pair has a reference answer and a
link to the shared course excerpts. A and B vary across questions. Use the key
at the end after recording all choices. Keep these course materials local.

If printing fails, open `comparison.html` or use the command below with a local
Chrome or Edge installation. This requires only a finished checkpoint. A new
export gets a numbered filename if the PDF already exists.

```powershell
.\.venv\Scripts\python.exe -m evaluation.manual.compare_prompts --run hybrid-vs-refined --report-only
```

### Development-only answer benchmark

Use the existing Qdrant collection, local Ollama model, and cached embedding and
reranking models. Redis and the API are unnecessary. Run one process per run name.

```powershell
$env:QDRANT_URL = "http://127.0.0.1:6333"
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_answers
```

The benchmark runs the 19 answerable development cases. It records standalone dense
and BM25 searches, the actual fused and reranked candidate lists, and the production
top-K context. It then releases the cached transformer models, generates 19 answers
using the application prompt and runs 19 separate structured reviews. The reference
and expected concepts go to the reviewer only. No history, rewriting, held-out cases
or separate oracle generations are used. First-call times can include model loading.

The default output directory is `evaluation/manual/runs/baseline/`. It is ignored by Git
because the reports contain private course excerpts. Keep these artifacts local.

- `results.json` is the checkpoint, including the full candidate payloads, inputs,
  raw and cleaned responses, model metadata, prompt templates and per-stage metrics.
  Durations from Ollama use nanoseconds. Fields named seconds use wall-clock seconds.
- `report.pdf` contains the summary, question index, per-answer assessments,
  candidate scores, citation mapping and excerpts. A local headless Chrome or Edge
  prints the escaped HTML using a temporary browser profile.
- `report.html` is also usable offline if PDF export fails.
- `checks.json` records per-question checks recomputed from the saved answers and
  source mappings. The report distinguishes fixed-cutoff recall from prompt recall,
  including every UUID in a merged block. Reranked scores use the final ranking
  score when available. The original model score remains in the candidate payload.

Press Ctrl+C once to stop and print partial results. Repeat the original command
to resume from saved stages or retry failures. Each successful phase of each case
is saved before continuing. Close the PDF viewer before regenerating the report.
Use `--report-only` to render saved results without connecting to either service.
Use `--run baseline-2` for an independent run. Completed runs regenerate their
reports without inference. A changed configuration or model may require a new name.

The reviewer is the same Ollama model as the generator and can share its mistakes.
The report preserves its raw scores, including disputed grades. Do not use these
averages alone to select a prompt. Review flags against the actual answers and
excerpts. Check unflagged cases too. See [prompt research](PROMPT_RESEARCH.md).

New reviews request one exact answer quote per credited concept. Missing names in
enumerations, inconsistent grades, mismatched quotes, likely language errors, output
limits, invalid bracketed IDs and explicit page ranges outside the cited block are
flagged. An exact quote can still be irrelevant or false. Language detection is a
hint, especially with code. Historical runs have no quotes and keep their original
grades. Report-only mode does not rejudge them.

For a fresh run with the new judge use
`.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_answers --run audited-v1`.
Resume checks now fingerprint all point IDs via a read-only scan. Edits to unlabeled
payloads or vectors under unchanged IDs are outside this check.

This answerable-only run can reveal unnecessary refusals but cannot establish
abstention performance on unanswerable cases.

### Does the assistant say when the material is missing?

Run the three questions that have no documented answer through `rag_query()` with
local Qdrant, cached models and Ollama. Each starts without conversation history.

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:QDRANT_URL = "http://127.0.0.1:6333"
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_abstention
```

The script prints the actual reply and source count. A pass requires exactly
“Ce n'est pas dans vos documents fournis.” after trimming whitespace and zero sources.
This checks the final application response, including any cleanup. Review deviations
manually because a paraphrase may still convey uncertainty correctly. This small check
does not measure refusals on answerable questions.

### Retrieval only

Offline checks use the existing environment. Without local processed files the corpus
check is skipped. When raw PDFs are present, the test also checks document hashes.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_evaluation_dataset.py
```

The following live retrieval evaluation needs an existing Qdrant collection and cached
models. It uses the existing RRF and reranking stages without Redis or Ollama.

```powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_retrieval --split dev
.\.venv\Scripts\python.exe -m evaluation.manual.evaluate_retrieval --split heldout
```

The default is dev. Use `--split heldout` only for final evaluation. The script computes
Hit and Recall at 1, 3, 5 and 10 and MRR over the returned ten. It excludes abstentions
from retrieval denominators. Course, year and semester describe provenance. All
`metadata_filter` values are null so no correct course is supplied to the retriever.

## How to grade

- Use the question verbatim. Never pass reference answers, evidence labels or grading
  notes into production retrieval or generation.
- Compare ranked point IDs to `relevant_chunk_ids`. These are binary positive labels.
  A page match is not a chunk match. Multiple labels can be complementary or corroborating.
  A supported answer need not cite every label.
- For generation, score coverage of `expected_concepts` by meaning using the
  `grading_rationale`. Accept faithful paraphrases. Check factual support and the
  citation for each claim separately. A supported subset can still be incomplete.
- For a controlled reference context, look up the labeled UUIDs in the listed order.
  Use the actual chunk texts. Do not insert the expected answer into the context.
- For `answerable=false`, expect a clear statement of missing evidence with no invented
  answer or supporting citation. The reference wording is illustrative. The three
  negative controls target absent named technologies. Recheck `absent_terms` after
  corpus changes. Text searches cannot rule out references in unindexed images.

## Provenance and revision

Verified on 2026-12-21 against 30 PDFs and 1,134 unique local chunks. All 75 labeled
IDs, texts, filenames and page ranges matched the read-only Qdrant collection
`course_chunks`. The SHA-256 of the
sorted chunk UUIDs joined by LF without a trailing LF was
`d2e4869dad68b9e3dc94acb38a50cef44c8996da3a28a1933a551d43cfd28818`.

Each evidence key is a canonical chunk UUID. The source filename and inclusive
`page_start` and `page_end` come from its payload. `pdf_pages` identifies specific
one-based PDF pages supporting the answer, which may differ from printed slide numbers.
An `anchor` is a short lookup string in the chunk. PDF text and processed text were
compared manually, including visual checks of the satellite and Java access tables.
Offline tests check referential integrity, not semantic correctness.

IDs q015–q021 were retired as duplicates of q008–q014. The remaining prompts were
edited for grounding and clarity, including a TDM-specific q001. q030 keeps the Java
collections regression query. Its reference uses the implementation table and List
examples because the page 3 diagram is absent from the processed lecture. q031–q034
add XPath, XML and back-off cases. q035–q037 test abstention. Their named terms were
absent from processed chunks and searchable PDF text across 910 pages. The 22 new
test questions add 29 labeled passages checked against the original PDF pages.
The old 29-row scores are unsuitable for direct comparison because the questions
and labels have changed.
