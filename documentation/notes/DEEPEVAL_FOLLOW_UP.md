# DeepEval follow-up work

Use this list when you return to the retrieval and generation experiments.

**Status** · Deferred. The baseline is `evaluation/deepeval/results/v1-benchmark/`.
Open its private `report.html` locally. Keep the original answers and judge checkpoints
intact. Use the development questions for experiments. Reserve the test questions
for checking a frozen change.

## 1. Check generation with fixed evidence

- Revisit `g008` and `g012`. All labeled chunks reached the model. The repetition
  answer missed the majority rule. The Wi-Fi answer focused on NAV and missed the
  fragment acknowledgements and SIFS timing.
- Compare the current prompt with one change at a time, using the same captured
  passages. Repeat with the manually verified reference passages. Check each
  required fact against the PDF before accepting a judge score.
- Record correctness, faithfulness, citations and response time. Repeat a result
  before changing the default prompt.

## 2. Test ranking independently

- Trace `g002` in `benchmark.orders`. The GridLayout passage ranked 23rd in hybrid
  search, seventh with Qwen alone and 12th after the equal blend. Only eight fit
  the ranking cutoff.
- Replay the same development candidates with both rankings. Qwen alone improved
  mean Recall@8 from 93.6% to 97.4% on 13 answerable questions. One case accounts
  for that change. Only the equal blend generated answers in this run.
- Check `g007` against the PDF and alternative evidence. One labeled chunk never
  entered the 32 candidates. A different reranker cannot recover that chunk.
- Check reranker input length separately. The context builder dropped no chunks
  for budget reasons. Its counter cannot detect passage truncation inside Qwen.

## 3. Check citations and refusals

- Build fresh development examples for missing, malformed and unknown citation
  labels. Compare `generate.generate` with `answer_checks.citation_ids`. Verify
  support for each claim before accepting a citation.
- Preserve the four exact refusals with empty sources. Review the French fallback
  for an English question separately from the decision to refuse.

## 4. Recheck the frozen candidate

Record the configuration, corpus, model revisions and new run directory.
Compare like-for-like with the baseline. Keep held-out observations separate
from tuning. The test run exposed calculation errors, an incomplete OSI answer
and two missing valid citations. Use those observations for reporting only.

Evidence comes from `v1-benchmark/report.json`, `analysis.review`,
`benchmark.orders`, `reranker._scores` and `context.build_context`.

Last verified · 2026-12-28
