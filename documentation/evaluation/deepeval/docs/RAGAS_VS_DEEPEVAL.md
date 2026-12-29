# Ragas or DeepEval for the Study Assistant?

**Start with DeepEval** if the next goal is a regression suite for prompt changes.
Choose **Ragas** if the next experiment is about which retrieval or context strategy
supplies the facts a good answer needs. Both can evaluate saved answers locally.
Neither was used to score the existing benchmark.

| Question | Ragas | DeepEval |
| --- | --- | --- |
| Did the context cover the reference facts? | [ContextRecall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/) | [ContextualRecallMetric](https://deepeval.com/docs/metrics-contextual-recall) |
| Did the answer stay grounded in the context? | [Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) | [FaithfulnessMetric](https://deepeval.com/docs/metrics-faithfulness) |
| What would we use it for here? | Compare evidence coverage with [factual correctness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/factual_correctness/) against the reference. | Inspect reasons for low scores, then turn calibrated expectations into [pytest checks](https://deepeval.com/docs/evaluation-unit-testing-in-ci-cd). |

## Reuse the same saved answers

These are illustrative snippets for a separate evaluation environment. Run from the
repository root. Choose one framework and use host Ollama. Only scoring requires
inference. The experiment needs neither Qdrant nor the chat API.

```python
import json
from pathlib import Path

run = json.loads(Path("evaluation/manual/runs/hybrid-52/results.json").read_text("utf-8"))
row = next(r for r in run["cases"] if r["case"]["id"] == "q030")
question = row["case"]["question"]
reference = row["case"]["expected_answer"]
answer = row["generation"]["answer"]
context = [row["retrieval"]["context"]]
```

This preserves the exact prompt evidence as one string for claim checks. For ranking
metrics, pass separate passages in ranked order. The application sorts merged blocks
into document order, and the displayed citations include only selected sources.

### Ragas

Use the [Ollama-compatible adapter](https://docs.ragas.io/en/stable/howtos/llm-adapters/)
and score the same row twice. The OpenAI client below points at localhost.

```python
from openai import OpenAI
from ragas.llms import llm_factory
from ragas.metrics.collections import ContextRecall, Faithfulness

local = OpenAI(base_url="http://127.0.0.1:11434/v1", api_key="ollama")
judge = llm_factory("qwen2.5:7b", provider="openai", client=local)
inputs = dict(user_input=question, retrieved_contexts=context)
print(ContextRecall(llm=judge).score(**inputs, reference=reference).value)
print(Faithfulness(llm=judge).score(**inputs, response=answer).value)
```

**Benefit.** If the context supports every reference fact but the answer omits one,
inspect generation. An incomplete answer can still be faithful. Keep the concept
checklist and exact chunk Recall@8 alongside these semantic scores.

### DeepEval

Use a [single-turn test case](https://deepeval.com/docs/evaluation-test-cases)
and explicitly select [Ollama](https://deepeval.com/integrations/models/ollama)
for every metric. Start with scores and reasons, then set thresholds after human review.

```python
from deepeval.metrics import ContextualRecallMetric, FaithfulnessMetric
from deepeval.models import OllamaModel
from deepeval.test_case import LLMTestCase

judge = OllamaModel(model="qwen2.5:7b", base_url="http://127.0.0.1:11434", temperature=0)
case = LLMTestCase(input=question, actual_output=answer,
                   expected_output=reference, retrieval_context=context)
for metric_type in (ContextualRecallMetric, FaithfulnessMetric):
    metric = metric_type(model=judge, async_mode=False, include_reason=True)
    metric.measure(case)
    print(metric_type.__name__, metric.score, metric.reason)
```

**Benefit.** Inspect the reason for each failure by question ID. Once calibrated,
use `assert_test` for selected development examples and ordinary Python assertions
for missing source IDs, exact technical terms and refusal wording.

## Before trusting either score

- Keep course excerpts local. Disable hosted reporting. Before importing the chosen
  package, set [`RAGAS_DO_NOT_TRACK=true`](https://github.com/vibrantlabsai/ragas/blob/main/README.md)
  or [`DEEPEVAL_TELEMETRY_OPT_OUT=1`](https://deepeval.com/docs/data-privacy).
- Grade French and English development examples by hand first. Qwen grading its own
  answers is a consistency check. Record disagreements and failed judge calls separately.
- Keep the three missing-evidence cases separate. Check exact fallback, source count
  and whether the answer invented facts. Preserve the 30 held-out cases for reporting.
