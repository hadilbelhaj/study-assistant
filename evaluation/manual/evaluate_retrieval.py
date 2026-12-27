import argparse
import json
from pathlib import Path

from rag_study_assistant.schemas import EvaluationExample

K_VALUES = [1, 3, 5, 8, 10]
METHODS = ["hybrid", "reranked"]


def load_questions(path: Path, split: str = "dev") -> list[dict]:
    """Load only labeled retrieval cases. Abstention is a generation task."""
    with path.open(encoding="utf-8") as file:
        questions = json.load(file)
    selected = []
    for question in questions:
        if question["split"] != split:
            continue
        example = EvaluationExample.model_validate(question)
        if example.answerable:
            selected.append(question)
    if not selected:
        raise ValueError(f"No answerable questions in split {split!r}")
    return selected


def calculate_metrics(ranked_results: list[dict], relevant_ids: set[str]) -> dict:
    ranked_ids = [str(result["id"]) for result in ranked_results]
    ranks = {chunk_id: rank for rank, chunk_id in enumerate(ranked_ids, start=1)}
    relevant_ranks = [ranks[chunk_id] for chunk_id in relevant_ids if chunk_id in ranks]
    first_relevant_rank = min(relevant_ranks) if relevant_ranks else None

    metrics = {
        "first_relevant_rank": first_relevant_rank,
        "mrr": 1 / first_relevant_rank if first_relevant_rank else 0.0,
    }

    for k in K_VALUES:
        retrieved_ids = set(ranked_ids[:k])
        hits = len(relevant_ids & retrieved_ids)
        metrics[f"hit@{k}"] = 1 if hits > 0 else 0
        metrics[f"recall@{k}"] = hits / len(relevant_ids) if relevant_ids else 0.0

    return metrics


def evaluate_question(question: dict) -> dict:
    from rag_study_assistant.retrieve import retrieve_stages

    relevant_ids = {str(chunk_id) for chunk_id in question["relevant_chunk_ids"]}

    stages = retrieve_stages(
        query=question["question"],
        k=max(K_VALUES),
        metadata_filter=question["metadata_filter"],
    )

    return {
        "id": question["id"],
        "question": question["question"],
        "metrics": {
            method: calculate_metrics(stages[method], relevant_ids)
            for method in METHODS
        },
    }


def average_metric(results: list[dict], method: str, metric: str) -> float:
    return sum(result["metrics"][method][metric] for result in results) / len(results)


def print_summary(results: list[dict]) -> None:
    header = (
        f"{'Method':<12}"
        f"{'Hit@1':>10}"
        f"{'Recall@1':>10}"
        f"{'Hit@3':>10}"
        f"{'Recall@3':>10}"
        f"{'Hit@5':>10}"
        f"{'Recall@5':>10}"
        f"{'Hit@10':>10}"
        f"{'Recall@10':>10}"
        f"{'MRR':>10}"
    )

    print(f"\nEvaluated {len(results)} questions\n")
    print(header)
    print("-" * len(header))

    for method in METHODS:
        print(
            f"{method:<12}"
            f"{average_metric(results, method, 'hit@1'):>10.3f}"
            f"{average_metric(results, method, 'recall@1'):>10.3f}"
            f"{average_metric(results, method, 'hit@3'):>10.3f}"
            f"{average_metric(results, method, 'recall@3'):>10.3f}"
            f"{average_metric(results, method, 'hit@5'):>10.3f}"
            f"{average_metric(results, method, 'recall@5'):>10.3f}"
            f"{average_metric(results, method, 'hit@10'):>10.3f}"
            f"{average_metric(results, method, 'recall@10'):>10.3f}"
            f"{average_metric(results, method, 'mrr'):>10.3f}"
        )


def print_failures(results: list[dict]) -> None:
    print("\nQUESTIONS MISSED BY THE FINAL RERANKED PIPELINE")
    print("=" * 80)

    for result in results:
        metrics = result["metrics"]["reranked"]

        if metrics["hit@10"] == 0:
            print(f"\n{result['id']}: {result['question']}")
            for method in METHODS:
                method_metrics = result["metrics"][method]
                print(
                    f"  {method:<9} "
                    f"rank={method_metrics['first_relevant_rank']}, "
                    f"Recall@10={method_metrics['recall@10']:.3f}"
                )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "heldout"), default="dev")
    args = parser.parse_args()
    questions = load_questions(Path(__file__).with_name("questions.json"), args.split)
    print(f"Retrieval split {args.split} (answerable only)")
    results = [evaluate_question(question) for question in questions]

    print_summary(results)
    print_failures(results)


if __name__ == "__main__":
    main()
