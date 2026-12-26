# 0003 · Blend Qwen and hybrid ranks

Use a question-aware score to reorder the candidate pool before generation.

## Context

A passage can match a technical term without explaining the requested rule.

## Decision

Use `Qwen/Qwen3-Reranker-0.6B` on up to 32 hybrid candidates.
`reranker.rerank` combines reciprocal ranks with equal weight and retains
up to eight chunks under the current configuration.

## Alternatives considered

Keeping hybrid order saves the second inference stage but recovered fewer
complete held-out evidence sets in the saved run. Adding raw scores would
mix incompatible scales.

## Consequences

The extra scoring pass costs compute. The blend still penalizes a poor
first-stage rank. The manual comparison does not isolate Qwen-only ranking.

## Evidence

[Manual evaluation](../reference/evaluation.md#retrieval-results) reports
full coverage before and after blending. The [pipeline](../explanation/retrieval.md)
gives the formula.

Last verified · 2026-12-26
