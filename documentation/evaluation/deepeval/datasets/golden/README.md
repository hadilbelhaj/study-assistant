# Approved course references

Version 1 is complete. The project owner reviewed all 30 questions and answers.
The first 11 were student drafts with editing assistance. The remaining 19
were AI drafts reviewed and approved by the owner.

| Split | IDs | Supported | Refusals | Use |
| --- | --- | ---: | --- | --- |
| Development | g001–g015 | 13 | g011, g013 | Diagnose and improve the system |
| Held-out | g016–g030 | 13 | g018, g030 | Evaluate after freezing the system |

Under `evaluation/deepeval/datasets/golden/`, use
`local/v1/dev_goldens.jsonl` and `local/v1/test_goldens.jsonl` for
reproducible evaluation. Their checksums and corpus ID hash are in
`local/v1/manifest.json`. These files are private and excluded from Git.
The files directly in `local/` are the approved working copies. The
`local/review/` files preserve the pre-approval review snapshot.
Make future edits in drafts and publish a new version instead of editing v1.

## Authoring future questions

A golden is one student's question, the answer you would accept and the
course evidence that supports it. Write it before viewing a model response.
Keep real excerpts in the Git-ignored `local/` folder. This workflow runs offline.

### Example workflow

1. Use a new ID and file for new questions. The original `local/draft.json`
   is already approved as g001. It points to page 9 of
   `lecture6-les-collections.pdf` in `data/raw/1dni/s1/java/`. Use the PDF
   viewer's page counter, starting at 1. The topic is object equality.
2. Write one realistic question in French. Give it a precise scope and a
   complete, concise answer in your own words. List separately the ideas
   a correct answer must include. Accept equivalent wording.
3. Copy a short, distinctive excerpt from the page into `passage`. Add
   another evidence object for each additional supporting passage. Make sure
   the passages together support every required idea. Avoid copying a header.
4. Leave `verified` false. Check your draft from the repository root.

```powershell
$python = ".\.venv-eval\Scripts\python.exe"
$tool = "evaluation.deepeval.scripts.validate_goldens"
$draft = "evaluation/deepeval/datasets/golden/local/new_draft.json"
& $python -B -m $tool --draft $draft
```

The command shows matched IDs and says "Nothing saved." For an example on
this machine, open `local/golden_example.json`. It illustrates the format
using the earlier manual question q001. The tool blocks its reserved ID g000.

On a fresh checkout, create `local/` and copy one template to
`local/new_draft.json`. The templates are deliberately incomplete. Fill every
blank required field before validation. The first save creates the split file.

## After reviewing your draft

Check the original page visually, including table headings, units, formulas and
exceptions. A unique text match confirms the chunk's page range. A person must
verify the exact page and whether the excerpt really answers the question.
Change `verified` to true only then. Save once, then check both datasets.

```powershell
& $python -B -m $tool --draft $draft --split dev --add
& $python -B -m $tool
```

Use `--split test` for a reserved question in both commands that check or add
a draft. Only `--add` appends to a file. Use one writer at a time. The checker
rejects duplicates and reads every saved line on each run. An empty set has
no scored or approved cases. Choose a new ID for the next question.

## What belongs in a record

| Field | How to fill it |
| --- | --- |
| `id` | Unique stable label such as g001. Never reuse a retired ID. |
| `topic` | Short label for one learning objective. Give related paraphrases and translations the same label. |
| `course` | Exact folder name in the table below. |
| `language` | Student's language, `fr` or `en`. |
| `category` | Main task, chosen from the six categories below. |
| `difficulty` | `easy` for a direct lookup, `medium` for synthesis or comparison, `hard` for several reasoning steps. |
| `answerable` | True if the course corpus supports the requested answer. |
| `question` | Natural student wording. Avoid hints about pages, search terms or the expected answer. |
| `expected_answer` | Your complete reference or the refusal you would accept. |
| `expected_concepts` | One required idea per list item. Leave empty for a refusal. |
| `evidence` | List of supporting passages. Leave empty for a refusal. |
| `source_file`, `pdf_page`, `passage` | PDF filename, one-based integer page and exact excerpt of at least 12 characters. |
| `document_id`, `chunk_id` | Filled on save from the PDF hash and matching processed chunk. |
| `notes` | Optional grading detail. For refusals, explain the scope and how you checked for missing evidence. |
| `verified` | Your own confirmation that the wording, answer and evidence are ready. |
| `history` | Optional earlier `user` and `assistant` turns written for a controlled conversation. |

The [JSON Schema](../../../../../evaluation/deepeval/datasets/golden/golden.schema.json) covers a single record. The checker
also enforces integrity across files. Generated answers, retrieved text, ranks,
rewrites, citations, timings and judge scores belong in separate run results.
Only the student question and applicable conversation history go to the assistant.

## Version 1 coverage

The local course files determined the distribution. The public templates
contain no approved questions or course passages.

| Course | PDFs | Chunks | Development | Reserved test |
| --- | ---: | ---: | ---: | ---: |
| java | 9 | 284 | 4 | 3 |
| microprocesseur | 5 | 262 | 3 | 3 |
| communication-numerique | 5 | 125 | 2 | 3 |
| xml | 3 | 124 | 2 | 2 |
| reseaux-sans-fils | 4 | 118 | 2 | 2 |
| semiconducteur | 1 | 96 | 2 | 2 |
| proba | 3 | 125 | 0 | 0 |
| **Total** | **30** | **1,134** | **15** | **15** |

The probability lectures showed garbled processed text. Revisit them after
checking extraction against the original pages. Track these as ingestion
issues. A parsing failure does not make a course question unanswerable.

- Both splits include French and English, with 20 French and 10 English cases overall.
- The 5 factual, 6 conceptual, 5 comparative, 4 terminology, 6 reasoning and
  4 paraphrase cases include 4 refusals, 2 in each split.
- Use [the standard template](../../../../../evaluation/deepeval/datasets/golden/golden_template.jsonl) for supported questions.
  Record alternative valid passages too. Note which excerpts are alternatives
  and which must be combined. Count distinct chunk IDs for retrieval.
- Use [the refusal template](../../../../../evaluation/deepeval/datasets/golden/unanswerable_template.jsonl) for plausible requests
  missing from the corpus. Check synonyms, both languages, other lectures and diagrams.
  Exclude uncertain cases. Grade refusal and absence of misleading citations separately.
- Keep [conversation cases](../../../../../evaluation/deepeval/datasets/golden/conversation_template.jsonl) separate from the
  first 30. Write a setup turn and a follow-up that depends on it. Grade the
  follow-up against its own evidence. Keep the entire scenario in one split.

## Protect the benchmark

Use development questions for debugging. Reserve test questions for a frozen
pipeline. Check the old manual set for similar questions before accepting a new
test case. The script blocks identical questions, shared topics and shared chunks
across these two new splits. Review near-duplicates, translated variants and
overlapping pages manually.

If there are zero matches, check spelling and the selected PDF page. Use
verbatim text, preserving case and technical symbols. Line breaks, extra
spaces and curly apostrophes are normalized. For multiple matches, extend
the excerpt until unique. Keep unresolved cases in drafts. Never choose a
chunk solely because the current retriever ranked it first.

Before a scored run, keep a private, versioned copy of the two JSONL files
and record the corpus revision. After reindexing, validate the saved sets
again. For changed IDs, resolve the excerpt against the new corpus in a
separate draft, review the PDF and create a new dataset revision.
