---
title: "Your first cited answer"
description: "Ask a question about one XML rule and verify the answer against the original sentence."
---

Ask a question about one XML rule and verify the answer against the original sentence.

Allow about ten minutes once you have Git, PowerShell, Python 3.13, a running
local Ollama server and its `qwen2.5:7b` model. Download time varies. Start in a
clean checkout. The example uses a short teaching note bundled in
`examples/first_question.py`. It passes that note directly to the application's
`generate.generate` function. You do not need private PDFs, an index or an account.

## 1. Check the local model

```powershell
ollama list
```

Look for `qwen2.5:7b` in the model list. If it is missing, install that model
in Ollama before you start. The example uses the default local server.

## 2. Install the answer path

Run this from the folder containing `config.yaml`. This creates a new environment
and downloads just the packages needed for configuration, language and generation.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "ollama>=0.4,<1" "lingua-language-detector>=2,<3" "pydantic>=2.7,<3" "PyYAML>=6,<7"
.\.venv\Scripts\python.exe -m pip install --no-deps .
```

Expect pip to report a successful installation of `rag-study-assistant`.
The rest of the project dependencies are deliberately absent from this small example.

## 3. Read the evidence and ask

```powershell
$env:OLLAMA_HOST = "http://127.0.0.1:11434"
.\.venv\Scripts\python.exe examples/first_question.py
```

Look for the page text, the question and an answer about two consecutive hyphens.
The wording can vary. The source line should read `[S1] Sample notes, page 1`.
If there is no matching source, the example exits with a message instead of
silently treating the answer as verified.

## 4. Check the claim

Compare the answer with the second sentence printed under `Page 1`. The restriction
applies inside the comment. The opening and closing delimiters contain the same
characters. The label links the answer to that distinction.

You have checked one generated answer. To search across your own files,
[add a course](../../how-to/add-course/).

Last verified · 2026-12-27
