# DeepEval

**Groq (`openai/gpt-oss-120b`) is the default judge.** Ollama still generates
the assistant's answers. Gemini is available only when selected explicitly.
A failed request leaves the affected score empty. The runner never switches providers.

## Run the full v1 benchmark

Use one PowerShell window at the repository root. This benchmark uses the 30 approved
course questions. Keep the local PDFs, processed chunks, golden files, cached models
and both existing Python environments in place. Only unfinished collection needs
Qdrant on localhost port 6333 and Ollama on 11434. The script never starts services,
reindexes data or requires a Redis session.

### 1. Collect and inspect locally

```powershell
.\.venv\Scripts\python.exe -u -B -m evaluation.deepeval.scripts.benchmark
Start-Process .\evaluation\deepeval\results\v1-benchmark\report.html
```

This validates both splits and fingerprints the live stack. If the pilot matches,
its three answers are reused. The two answerable pilot cases need one local
reranker replay each to recover scores outside the top eight. The script checks
the reconstructed ordering against the captured results. It saves each completed
answer and rejects a changed pipeline during collection. Use the same command
to resume. Keep just one writer running.

### 2. Grade with Groq only after reviewing the data

Only proceed if you have permission to send course text to Groq. Check your free
plan and remaining request and token allowances first. The example assumes at
least 30 free requests remain. Adjust the cap to the remaining allowance, up to 42.

```powershell
.\.venv\Scripts\python.exe -u -B -m evaluation.deepeval.scripts.benchmark --allow-course-upload --confirmed-free --requests 30
```

This command also collects any missing answers first. The isolated judge receives
question, generated answer, reference answer and exact retrieved excerpts, depending
on the metric. The launcher uses the existing Groq settings in the root private
configuration. No Gemini fallback. Scoring uses up to six successful calls per eligible
answer (three faithfulness, two relevancy, one GEval correctness). For 26 answers
that is 156 successful calls across sessions. Failed attempts can also consume quota.

The script limits grading to one request per minute. The local guard reserves a token
per request byte plus 2,048 output tokens, up to 32,000 per request and 65,000 per
session. These are local safeguards, not a measurement of your provider allowance.
An oversized request stays ungraded. No passages are silently shortened.
The runner can pause before the requested cap to avoid starting an unfinished
metric. Exit code 2 means grading paused. Verify the provider balance before each
repeat, then rerun the same grading command with an updated cap. Allow at least
one minute between sessions. An interruption flagged as in flight requires
checking usage and then adding `--resume-interrupted` because a call may have been billed.

### 3. Review results before tuning

The private `results/v1-benchmark/` directory contains `answers.jsonl`,
`manifest.json`, the judge checkpoint `groq.json` once started, and two reports.
Use `report.html` for review or browser printing. Use `report.json` for analysis.
Both contain course text. Keep them out of Git and public documentation.
Refresh a partial report offline with the following command.

```powershell
.\.venv\Scripts\python.exe -B -m evaluation.deepeval.scripts.benchmark --report-only
```

- Compare recall gains and losses on the 13 answerable development cases. Hybrid,
  50/50 (current), 30/70, 20/80 and Qwen alone use identical candidates. The first
  weight is hybrid rank. Only the current blend generates answers.
- Use the 15 held-out questions for independent reporting. Keep their failures
  out of tuning. The four missing-evidence questions across both splits use
  the exact application refusal and empty sources as their acceptance check.
- A false refusal or empty context on an answerable case is flagged locally.
  Judge averages only use successful grades. The passing threshold is 0.8 for
  each metric. Check wording, evidence coverage and each citation manually,
  especially where the judge and retrieval checks disagree.
- Treat latency as descriptive. The run mixes cold and warm requests and may
  include pilot times. Reproduce recurring failures before proposing changes.
  The script never applies ranking or prompt changes.

## Phase 4.1 · Offline pipeline integration

The [approved v1 dataset](datasets/golden/README.md) has 15 development and
15 held-out records. No application answers or judge scores are part of v1.

1. [load_frozen](../../../evaluation/deepeval/goldens.py) reads the development split by default. It checks
   the file, schema and local chunk IDs against the private manifest, then
   validates the approved records and their PDF references. The remote Qdrant
   collection needs an independent check before a live experiment.
2. [capture](../../../evaluation/deepeval/adapter.py) calls the application's `rag_query()` once with
   only the question and any authored history. It uses no stored conversations
   and applies no course filter from the reference. Use the app's `.venv` in
   a dedicated sequential process. The adapter temporarily wraps two module
   functions, so keep it out of the running API and threaded workloads.
3. The observation retains the query used for retrieval, ordered hybrid
   candidates, returned reranked scores, exact rendered context blocks,
   dropped chunks, source metadata, answer, citation checks and elapsed time.
   Context blocks preserve their original labels and merged chunk IDs. A
   timeout propagates to the caller. An exact fallback is a recorded behavior,
   not a judgment about whether the question was answerable.
4. `Observation.judge_inputs(case)` adds the approved expected answer only
   after generation. The resulting fields can initialize an `LLMTestCase`
   in the isolated evaluation environment. Treat the four refusal cases
   separately from supported-answer grading.

Run the offline checks from the repository root. These tests substitute
Qdrant, model scores and Ollama replies. They do not require API keys.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_evaluation_adapter.py tests/test_goldens.py -p no:cacheprovider
.\.venv-eval\Scripts\python.exe -B -m evaluation.deepeval.scripts.validate_goldens
```

The second command requires the private approved datasets and local course
corpus. The held-out records stay reserved for a frozen pipeline.

## Phase 4.2 · Local answer pilot

The [collector](../../../evaluation/deepeval/scripts/collect_pilot.py) runs g001 (Java equality), g002
(layout comparison) and g011 (missing XML evidence) sequentially in a
separate application process. It uses the frozen v1 development questions,
the cached Qwen models, Qdrant on loopback port 6333 and local Ollama on
11434. It checks the collection IDs and installed generation model before
starting. No user login, Redis session or external judge is involved.

Run from the repository root with one writer at a time.

```powershell
.\.venv\Scripts\python.exe -u -B -m evaluation.deepeval.scripts.collect_pilot
```

Keep `results/v1-dev-pilot/` private. The manifest records the data, model
and pipeline fingerprints. Each completed answer is checkpointed in
`answers.jsonl` with its retrieval query, ranks, final context, citations
and elapsed time. Repeat the command after an interruption to resume.
The collector rejects incompatible partial runs and skips a complete run.
Preserve this directory when testing a different configuration.

For manual review, compare the approved evidence IDs with the ordered
hybrid candidates, reranked IDs and `context_sources[].chunk_ids`.
Read the corresponding `retrieval_context` blocks to check each citation
against the actual answer. An empty cited list alone cannot establish
whether the model saw evidence. Record refusals separately.

## Synthetic judge comparison

We gave both judges the same seven fictional examples. Each included a question,
an answer, evidence and a reference answer. We checked three things.

| Metric | Question |
| --- | --- |
| Faithfulness | Does the evidence support the answer's claims? |
| Answer relevancy | Does the answer address the question? |
| Academic correctness | Does the answer cover the required facts in the reference? |

Groq matched all 21 proposed decisions. Gemini 3.6 matched all nine it completed
before its quota ran out. We chose Groq because it finished the run and was faster
on the shared cases. The two judges agreed on those nine decisions.
Independent calibration of these synthetic decisions is still pending.
The figures describe the judge trial only. The [earlier 52-question benchmark](../manual/README.md)
and the 30 approved v1 questions are separate datasets.

## Where to look

- [Write and validate a course question](datasets/golden/README.md) locally, without a judge.
- [Framework comparison](docs/RAGAS_VS_DEEPEVAL.md) and [provider checks](docs/PROVIDER_CHECKS.md)
- [Judge settings and safeguards](judges/README.md)
- [Synthetic examples](../../../evaluation/deepeval/datasets/synthetic_v1.json) and [scoring logic](../../../evaluation/deepeval/comparison.py)
- `scripts/` contains the offline checks, live comparison command and report generator.
- `results/` contains private checkpoints and reports on this machine.

## Run from the repository root in PowerShell

### Isolated DeepEval environment on Windows

Use this environment only for evaluation. The application and its existing benchmark
commands continue to use `.venv`. The [DeepEval release](https://pypi.org/project/deepeval/4.3.7/)
and provider SDKs have a separate [Windows x64 lock](../../../evaluation/deepeval/requirements-windows-py313.lock)
for CPython 3.13. Keeping the lock out of `pyproject.toml` avoids changing the API
image or resolving the judge SDKs alongside the production ML libraries.

On a fresh checkout with the project's Python 3.13 environment, create the environment
once. Skip these two commands if it is already installed.

```powershell
.\.venv\Scripts\python.exe -I -m venv .venv-eval
.\.venv-eval\Scripts\python.exe -I -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r .\evaluation\deepeval\requirements-windows-py313.lock
```

Verify the installation without activating it or providing any credentials.

```powershell
.\.venv-eval\Scripts\python.exe -I -m pip check
.\.venv-eval\Scripts\python.exe -I -B .\evaluation\deepeval\scripts\check_environment.py
```

Expect `No broken requirements found` and `Import check passed`. The check imports
the three planned metrics, the Gemini integration and both provider SDKs. It does
not authenticate, generate text or establish free-tier eligibility.

DeepEval can [load dotenv files at import](https://deepeval.com/docs/environment-variables).
The check disables that behavior and [telemetry](https://deepeval.com/docs/data-privacy)
before importing DeepEval. Keep the actual values in the ignored `.env.local` file.
The [example](../../../.env.example) documents the unsuffixed Gemini settings and the
Groq settings ending in `2`. Never overwrite an existing credential file.
See [Step 3 provider checks](docs/PROVIDER_CHECKS.md) for the separate model lookup
and French/English structured-output probe. Only the fixed synthetic inputs
are approved. Course excerpts require explicit approval before leaving this machine.

### Step 4 · Judge architecture

The [judge design and safeguards](judges/README.md) describe how to select Gemini
or Groq for one experiment. Exercise both SDKs with simulated replies and no
network access using the isolated environment.

```powershell
.\.venv-eval\Scripts\python.exe -I -B .\evaluation\deepeval\scripts\check_judges.py
```

This checks the integration. The existing Ollama benchmark remains separate.

### Step 5 · Synthetic judge comparison

The [seven fixed examples](../../../evaluation/deepeval/datasets/synthetic_v1.json) are fictional and independent
of the course benchmark. Each has an input, answer, evidence and reference.
The pass/fail expectations were specified before scoring and still need independent
human review. No expected decision or rationale is supplied to a judge.

All three metrics use a threshold of 0.80. Faithfulness penalizes ambiguous or
unsupported claims. Answer relevancy measures whether statements address the
question. Academic correctness uses G-Eval with the same fixed steps and a
0–10 rubric normalized to 0–1. One omitted required part caps the grade at 0.5.
An empty extraction, missing verdict or out-of-range grade is unscored.

The [runner](../../../evaluation/deepeval/comparison.py) uses 3, 2 and 1 calls respectively per
example. It retains individual verdict explanations and skips the two optional
summary calls. A complete run without failures needs 42 generation requests per
provider. Live requests have no automatic retries. Each invocation requires a
fresh free-plan check and an explicit allowance. The isolated check above uses
simulated responses only.

To inspect existing results without making requests, run the following from
the repository root.

```powershell
.\.venv-eval\Scripts\python.exe -I -B .\evaluation\deepeval\scripts\report.py
```

The local summary at `evaluation/deepeval/results/judge-comparison-v1c/comparison.md` and
JSON files are ignored by Git. Keep one writer per provider. Completed decisions are skipped
on resume. A failed step may reuse already parsed outputs for the same case,
metric, schema and prompt. If a process dies during an API call, stop and check
the last checkpoint and provider usage before attempting recovery.

The first Gemini 3.8 run produced no scores. The PDF snapshot records the
later Gemini 3.6 comparison at the first quota stop. The report command
refreshes only the Markdown summary.

### Live synthetic comparison

Check the selected account's free plan and remaining quota before every run.
The command below assumes at least 42 available requests for Groq. Lower the
allowance if needed. It skips completed scores. To test Gemini separately,
pass `gemini` before `--confirmed-free` and verify its own quota first.

```powershell
.\.venv-eval\Scripts\python.exe -I -B .\evaluation\deepeval\scripts\compare_judges.py --confirmed-free --requests 42
```

Stop on quota errors. Track total usage across invocations separately.
