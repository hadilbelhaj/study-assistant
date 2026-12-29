---
title: "Documentation style"
description: "Use this reference to write and review pages for the RAG Study Assistant."
---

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
| `documentation/src/content/docs/tutorials/` | Tutorial | One path from prerequisites to an observable result |
| `documentation/src/content/docs/how-to/` | How-to | Steps to achieve one goal, with checks and recovery |
| `documentation/src/content/docs/reference/` | Reference | Configuration, interfaces, data contracts and measured results |
| `documentation/src/content/docs/explanation/` | Explanation | How a mechanism works and what it costs |
| `documentation/src/content/docs/decisions/` | Explanation | One numbered architecture decision, alternatives, consequences and evidence |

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

Use Node.js 24 and Python 3.13 in a dedicated checkout. The following commands
download dependencies and replace local `documentation/node_modules/` and `documentation/dist/` on each run.
Use a Python virtual environment. Run these checks from the project root.

```powershell
npm --prefix documentation ci
python -m pip install -r documentation/tools/requirements.txt
python documentation/tools/generate.py
python documentation/tools/manual.py
python documentation/tools/judge_results.py
npm --prefix documentation run build
python documentation/tools/check_links.py documentation/dist
```

Expect matching reference and benchmark tables, a static build in `documentation/dist/` and
two link counts. The workflow runs on pushes, pull requests and manual dispatch.
Offline DeepEval tests must pass before the site builds. The workflow uploads
the built site as an artifact. Use `npm --prefix documentation run dev` for a local preview. Open the local
address that Astro prints.

Edit this guide in `documentation/STYLE.md`. Run `python documentation/tools/generate.py --write`
to refresh the site copy and the marked reference tables. Check the diff before
committing. Use directory links relative to the rendered page, including a final slash.

## Windows compiler fallback

If Windows Application Control blocks `astro.win32-x64-msvc.node`, the locked
compiler also provides a WebAssembly build. After `npm --prefix documentation ci`, you can install that
package in a new temporary directory. npm labels the package `wasm32`, so this
isolated install uses `--force` to accept the CPU mismatch. The `--ignore-scripts`
flag disables install scripts. The command leaves Windows policies and the
project lockfile unchanged.

```powershell
$wasm = Join-Path $env:TEMP ("astro-wasi-" + [guid]::NewGuid())
npm install --prefix $wasm --no-save --ignore-scripts --no-audit --no-fund --force @astrojs/compiler-binding-wasm32-wasi@0.6.0
$env:NODE_PATH = Join-Path $wasm "node_modules"
npm --prefix documentation run build
```

Expect an npm warning about `--force` and a successful build. Node may also
print a WASI warning. Use the same PowerShell session for the preview. Check
the compiler version in `documentation/package-lock.json` before using this with a newer lockfile.

Last verified · 2026-12-29
