# Step 3 · Gemini and Groq validation

This check separates model access from JSON compatibility. One request contains
two fictional lab cases. A French claim follows from the evidence and an English
claim contradicts it. The expected labels in order are `yes`, `no`. The script
requires two nonempty reasons, checks the fields and parses the result with
DeepEval 4.3.7's `deepeval.metrics.faithfulness.schema.Verdicts`.

## Evidence from this run

This table records the original Gemini 3.8 probe. The current profile uses
Gemini 3.6. See [the later comparison](../README.md#synthetic-judge-comparison) for results.

| Check | Gemini · `gemini-3.8-flash` | Groq · `openai/gpt-oss-120b` |
| --- | --- | --- |
| Free plan | Confirmed by account owner | Confirmed by account owner |
| Model access | The owner confirmed Gemini works locally after the original HTTP 400. | HTTP 200. Exact model listed as active. |
| Live structured output | The local rerun output and token counts were not supplied. | HTTP 200. One generation, 394 total tokens, 0.65 s to response headers. Both labels matched. |
| DeepEval compatibility | The native Gemini model accepted the configured ID and passed the schema to a mocked client offline. | The live output parsed as `Verdicts`. This installation exposes no native `GroqModel`. |
| Full metrics and calibration | Pending | Pending |

The original Gemini attempts comprised a direct model lookup and two catalog
requests. The later owner confirmation establishes connectivity only.
The Groq limits in the response headers were 100 requests/day and 8,000
tokens/minute. These are limits, not remaining balances. Neither successful
authentication nor a model listing establishes billing status.

The live probe uses direct HTTPS with a strict subset of the metric schema.
It does not run `FaithfulnessMetric.measure()`, grade academic quality, verify
reason language, compare judges or select a winner. The two cases cannot establish
French/English performance. They test format and basic evidence handling only.

## Reproduce from the repository root

Use the [isolated environment](../README.md#isolated-deepeval-environment-on-windows).
Keep credentials only in the ignored root `.env.local`. Check the specific account
and project in [Google AI Studio](https://aistudio.google.com/apikey) or the
[Groq console](https://console.groq.com/settings/organization/limits) before any
generation. Stop if the plan is paid or unclear.

The first command looks up a model without inference. The second sends one
synthetic request only after a successful lookup. The flag records your own
confirmation of the plan for this invocation. It cannot check billing.

```powershell
$python = ".\.venv-eval\Scripts\python.exe"
$probe = ".\evaluation\deepeval\scripts\check_providers.py"
& $python -I -B $probe gemini
if ($LASTEXITCODE -eq 0) {
    & $python -I -B $probe gemini --structured --confirmed-free
}
```

To check Groq separately, replace both occurrences of `gemini` with `groq`.
Each invocation makes at most one request per selected provider. The probe
does not retry, follow redirects or change models. Output is capped at 512 tokens
per generation. Expect `Model listed and active.` followed by
`DeepEval Verdicts parsed. FR and EN labels yes no` and exit code 0.
On HTTP 429 stop, respect the retry interval and check the console before
resuming. For HTTP 400 with an invalid key, check the project and key locally.
Never paste credentials or full provider errors into reports.

## Free-tier constraints and data handling

- [Gemini 3.8 Flash](https://aistudio.google.com/docs/models/gemini-3.8-flash)
  supports structured output and free text input/output. Its model limits are
  1,048,576 input tokens and 65,536 output tokens. [Project quotas](https://ai.google.dev/gemini-api/docs/rate-limits)
  vary. Check the active requests/minute, tokens/minute and requests/day in
  [AI Studio](https://aistudio.google.com/rate-limit). They remain unverified here.
  [Google's unpaid service terms](https://ai.google.dev/gemini-api/terms)
  allow product improvement and human review where applicable.
- [Groq's free-plan table](https://console.groq.com/docs/rate-limits) lists
  10 requests/minute, 100 requests/day, 8,000 tokens/minute and 200,000 tokens/day
  for both GPT-OSS 120B and 20B. Exact organization limits take precedence.
  The [120B model](https://console.groq.com/docs/models) has a 131,072-token context
  window and 65,536-token completion limit. Both sizes support
  [strict JSON](https://console.groq.com/docs/structured-outputs). The smaller
  model was not tested or substituted. [Groq](https://console.groq.com/docs/your-data)
  retains usage metadata. Standard inference content is not retained by default,
  with exceptions for reliability and abuse monitoring.

Keep all course evidence, user messages and saved runs local pending explicit
approval. Use deterministic retrieval metrics locally. Reserve remote requests
for approved semantic checks after the judge has been calibrated.
