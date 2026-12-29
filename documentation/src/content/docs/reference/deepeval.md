---
title: DeepEval results
description: Compare retrieval coverage, answer quality, citation checks and refusals in the 30-question v1 benchmark.
---

Use the `v1-benchmark` results to check what reached the model and how well it answered.

**On the held-out split, 9 of 13 answers passed all three judge checks.**
Both questions with missing evidence received the required refusal. The assistant
answered on topic even when it made a factual mistake.

## What the numbers cover

I froze 30 reviewed French and English questions. The **development** split (Dev) helps
diagnose problems. The **held-out** split checks the selected configuration on
different topics. Each contains 13 answerable questions and two with missing
evidence. The **All** column combines both splits.

Ollama generated the answers with `qwen2.5:7b`. DeepEval 4.3.7 used
`openai/gpt-oss-120b` on Groq to score the 26 answerable cases. Each of the
first three rows gives the **mean score** followed by the **number passing**
at or above 0.80. All 78 grades are present. These are model judgments.
An 84.2% mean correctness score does not mean 84.2% of answers were correct.

- **Faithfulness** checks whether the supplied passages support the answer.
- **Answer relevancy** checks whether the answer addresses the question.
- **Academic correctness** compares the answer with the reviewed reference.

The citation check counts answers with at least one inline label that resolves
to a supplied source. It can still point to weak evidence. For missing evidence,
the application must return its exact French refusal with an empty source list.
Median time includes all questions, with cold and warm requests mixed.

<!-- generated:deepeval -->

## Answer quality

| Check | Dev | Held-out | All |
| --- | ---: | ---: | ---: |
| Faithfulness | 92.1% · 11/13 | 87.3% · 10/13 | 89.7% · 21/26 |
| Answer relevancy | 100.0% · 13/13 | 100.0% · 13/13 | 100.0% · 26/26 |
| Academic correctness | 86.2% · 11/13 | 82.3% · 10/13 | 84.2% · 21/26 |
| All three passed | 10/13 | 9/13 | 19/26 |
| Valid citation | 13/13 | 11/13 | 24/26 |
| Exact refusal | 2/2 | 2/2 | 4/4 |
| Median time | 18.1 s | 18.6 s | 18.5 s |

## Retrieval with the 50/50 rank blend

| Split | Hit@8 | Recall@8 | MRR@8 | All labels found | Full context |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 100.0% | 93.6% | 0.821 | 11/13 | 11/13 |
| Held-out | 92.3% | 88.5% | 0.923 | 11/13 | 11/13 |
| Combined | 96.2% | 91.0% | 0.872 | 22/26 | 22/26 |

## Development replay on the same candidates

| Hybrid / Qwen | Hit@8 | Recall@8 | MRR@8 | All labels found |
| --- | ---: | ---: | ---: | ---: |
| Hybrid | 92.3% | 88.5% | 0.686 | 11/13 |
| 50/50 | 100.0% | 93.6% | 0.821 | 11/13 |
| 30/70 | 100.0% | 93.6% | 0.923 | 11/13 |
| 20/80 | 100.0% | 93.6% | 0.923 | 11/13 |
| Qwen | 100.0% | 97.4% | 0.923 | 12/13 |

Of the 22 answers with every labeled chunk in context, 5 fell below the threshold on at least one metric. The context builder dropped 0 chunks for exceeding its estimated budget.

<!-- end -->

## Reading the retrieval tables

- **Hit@8** counts questions with at least one labeled chunk in the first eight.
- **Recall@8** averages the fraction of labeled chunks found per question.
- **MRR@8** averages the reciprocal of the first matching rank, with zero for misses.
- **Full context** counts questions where every labeled chunk reached generation.

The first weight belongs to hybrid search. The second belongs to Qwen. Only
the 50/50 blend produced answers. Reordering the same development candidates
with Qwen alone recovered one additional complete case. The replay cannot tell
you whether that answer would improve.

## Where the checks disagree

| Case | Observation | What to check |
| --- | --- | --- |
| `g002` · Java layouts | The GridLayout passage ranked seventh with Qwen and twelfth after blending. | The eight-chunk cutoff excluded it. |
| `g012` · Wi-Fi | The evidence reached the model. Its answer explained NAV and missed fragment acknowledgements and SIFS. | An answer can use supported facts and miss the required explanation. |
| `g020` · 8086 | The answer gave the same register value for two different rotations. | Check the calculation against the course rules. |
| `g016`, `g026` · JDBC and XSLT | Both passed all three metrics without a valid citation. | Check citation format independently of the judge. |

The earlier [manual benchmark](../evaluation/) used different questions and
labels. Comparing its percentages with this run would mix two datasets.
Read [how I implemented the evaluation](../../explanation/deepeval/) or
[verify the results offline](../../how-to/verify-deepeval/).

The public source is `documentation/tools/deepeval-v1.csv`. The site tables come from
`documentation/tools/judge_results.py`. The private run stays under
`evaluation/deepeval/results/v1-benchmark/`.

Last verified · 2026-12-29
