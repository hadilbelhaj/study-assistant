# Step 4 · One judge per experiment

The evaluation process takes a fixed answer and its evidence. Ollama remains the
application generator. The judge never calls the application, Qdrant or Redis.
Groq is the default judge. Gemini requires an explicit selection.

```mermaid
flowchart TD
    M["DeepEval metric requests a typed output"] --> J["Judge with frozen settings"]
    J --> P{"Selected provider"}
    P -->|gemini| G["Native GeminiModel · gemini-3.6-flash"]
    P -->|groq| Q["Groq SDK · openai/gpt-oss-120b · strict JSON"]
    G --> B["Check the destination and reserve the request budget"]
    Q --> B
    B -->|Within limits| R["Call the selected provider"]
    R -->|Transient failure and retry allowed| B
    R --> V{"Expected model, complete result and valid schema?"}
    V -->|Yes| A["Return the typed result to the metric"]
    V -->|No| E["Raise JudgeError and leave the score unset"]
    B -->|Budget exhausted| E
    R -->|Quota exhausted| E
```

## Provider contracts

[config.py](../../../../evaluation/deepeval/judges/config.py) pins a model and key variable for each provider. The
selected profile must agree with the root `.env.local` settings. Never put a key
in [the public template](../../../../.env.example). A new model requires separate
free-tier and schema checks before changing the profile.

| Provider | Provider and model variables | Model | Key variable |
| --- | --- | --- | --- |
| Gemini | `EVAL_JUDGE_PROVIDER`, `EVAL_JUDGE_MODEL` | `gemini-3.6-flash` | `GOOGLE_API_KEY` |
| Groq | `EVAL_JUDGE_PROVIDER2`, `EVAL_JUDGE_MODEL2` | `openai/gpt-oss-120b` | `GROQ_API_KEY` |

[runtime.py](../../../../evaluation/deepeval/judges/runtime.py) implements the [DeepEval custom model interface](https://deepeval.com/guides/guides-using-custom-llms).
It uses DeepEval 4.3.7's native `GeminiModel.generate` with the requested
Pydantic schema. That release has no native `GroqModel`. Its generic
`DeepEvalOpenAICompatibleModel._a_generate` catches schema failures and can
send another request without the schema. The Groq path instead uses
[strict JSON output](https://console.groq.com/docs/structured-outputs),
requires every property and validates the result against the original model.
For the two verdict lists, the adapter inlines nested schemas and requires a
string reason. Both providers get identical verdict instructions requesting a
reason even on a positive verdict. DeepEval 4.3.7's original instruction to
omit that field on positive verdicts conflicted with Groq's strict format.
A schema failure ends that call.

Both synchronous and asynchronous calls share a single budget. A metric receives
the same judge instance throughout the run. Set `eval_mode="llm"` where supported.
Both providers use ordinary G-Eval scoring without log-probability weighting.
Full metric behavior still requires the Step 5 synthetic comparison.

## Configuration and budgets

Import the runtime first in a dedicated evaluation process. It disables implicit
dotenv loading, hosted reporting, DeepEval file writes and extra SDK retries.
This example constructs a configuration only. It makes no API requests.

```python
from evaluation.deepeval.judges.runtime import Judge, JudgeConfig

config = JudgeConfig(max_requests=10, max_tokens=20_000)
```

For a later approved run, open `Judge(config, confirmed_free=True)` as a context
manager. Pass that instance as `model=` to each metric. The confirmation records
the operator's check for that run. It cannot inspect billing. Compare the other
provider in a separate run using the same inputs and metric settings.

| Setting | Default | Behavior |
| --- | --- | --- |
| `effort` | low | Use the provider's reasoning controls. Leave temperature at its model default. |
| `timeout_seconds` | 30 | HTTP timeout per operation. Rate-limit waits are separate. |
| `max_retries` | 1 | Retry connection failures, HTTP 408 and selected 5xx errors with exponential backoff. |
| `max_concurrency` | 1 | One in-flight request by default. Maximum two. |
| `max_requests` / `max_tokens` | 10 / 20,000 | Shared ceilings per judge instance, including retries. |
| `requests_per_minute` / `tokens_per_minute` | 2 / 6,000 | Wait for capacity over a rolling 60 seconds. |
| `max_output_tokens` | 1,024 | Cap each completion. Reject truncated responses. |

[transport.py](../../../../evaluation/deepeval/judges/transport.py) reserves the serialized request size in UTF-8
bytes plus the output allowance. This deliberately conservative estimate may
reject a large prompt. It is not a provider tokenizer. Reported total tokens
replace the estimate when available. Failed calls without usage retain their
reservation. A retry respects `Retry-After` or stops if the wait exceeds the
configured timeout. HTTP 402 or 429 stops the run. Never switch providers to
bypass a limit.

Local limits reset with a new instance. They do not track other processes,
daily account usage or a provider's remaining free allowance. Check
[provider limits and privacy](../docs/PROVIDER_CHECKS.md) first. Keep real course
content and user conversations local unless sharing has been explicitly approved.

## Offline verification

Run from the repository root in PowerShell.

```powershell
.\.venv-eval\Scripts\python.exe -I -B .\evaluation\deepeval\scripts\check_judges.py
```

The script blocks network connections, supplies fake credentials and simulates
HTTP responses below the SDKs. Expect a read-only warning followed by `OK`.
It exercises the verdict, statement and G-Eval score schemas without measuring
real judge quality. A later experiment runner can persist `judge.report()` with
the results. It includes the configuration, request counts, reported and
reserved token usage, status codes and timings. It excludes prompts and keys.
