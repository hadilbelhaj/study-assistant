# Documentation style

Use this reference to write and review pages for the RAG Study Assistant.

## Reader and voice

Write for a student, recruiter or engineer opening the repository for the first time.
Assume they know their subject but have never used this project. Explain an acronym
on first use. Address the reader as “you”. Use active verbs and short sentences.
Name the input, action and observable result. Remove sales language and unsupported
performance claims.

## One job per page

Start with a title and one sentence stating the purpose. Pick one row below.
Link to a separate page for any other task.

| Location | Diátaxis type | What belongs here |
| --- | --- | --- |
| `docs/tutorials/` | Tutorial | One path from prerequisites to an observable result |
| `docs/how-to/` | How-to | Steps to achieve one goal, with checks and recovery |
| `docs/reference/` | Reference | Configuration, interfaces, data contracts and measured results |
| `docs/explanation/` | Explanation | How a mechanism works and what it costs |
| `docs/decisions/` | Explanation | One numbered architecture decision, alternatives, consequences and evidence |

Treat the README and site index as reference maps. Keep the README quickstart short.
Link to the full task, decision or evaluation instead of duplicating its steps.

## Examples and evidence

- Run examples from the repository root unless the page gives a different directory.
  Use fenced PowerShell blocks with no prompts or ellipses. State the expected output
  immediately after each block. Mark variable output and prerequisites explicitly.
- Identify any download, secret, persistent write or service change before the command.
  Never publish real credentials, student chats or private course passages.
- Trace behavior to an exact path and symbol or a generated table. Give the split,
  cutoff, denominator and run ID for results. Separate measured facts from proposed work.
- Use relative Markdown links inside the site. Record uncertainty as **TODO: verify**
  and say how to resolve it. Date the bottom of each page with the last check
  in ISO format. A date covers only the checks described on that page.

## Terminology

| Term | Meaning in this project |
| --- | --- |
| Chunk | A passage with a stable ID, text and source metadata. A displayed source can join several chunks. |
| Embedding | A dense vector that represents the meaning of a query or passage. |
| Retriever | The component that searches the index and returns ranked candidates. |
| Reranker | A model that scores a question and each candidate together. The application blends the resulting ranks with the retriever's ranks. |
| Faithfulness | How well the supplied evidence supports the claims in an answer. Check citation placement separately. |
| Recall@k | The fraction of a question's labeled chunk IDs found in the first k results, averaged across answerable questions. |

Terminology follows `schemas.Chunk`, `embed.embed_texts`, `retrieve.retrieve_stages`,
`reranker.rerank` and `evaluate_retrieval.calculate_metrics`.

## Contributor commands

The documentation job uses Python 3.13 and an isolated environment. It runs on
pushes and pull requests. From the repository root in that environment, the
following commands run the same checks.

```powershell
python -m pip install -r tools/docs/requirements.txt
python tools/docs/generate.py
python tools/docs/manual.py
python -m mkdocs build --strict --site-dir "$env:TEMP/study-assistant-site"
python tools/docs/check_links.py "$env:TEMP/study-assistant-site"
```

Expect matching reference and benchmark tables, a successful site build and
two link counts. Use a dedicated build directory because MkDocs cleans its output.
The optional `--write` flag on `generate.py` replaces only the marked tables.
The workflow uploads a site artifact. The separate portfolio site has its own deployment.

Last verified · 2026-12-26
