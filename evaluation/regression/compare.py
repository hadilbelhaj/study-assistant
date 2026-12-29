"""Compare like-for-like outcomes within a benchmark and split, without provider access."""

import json
import math
from collections import defaultdict
from statistics import mean

from documentation.tools import judge_results, manual
from evaluation.manual.answer_checks import citation_ids

from . import replay

CUTOFF = {"top_k": replay.K, "candidate_k": replay.POOL}


def ranking(ranks, labels):
    if (
        labels < 1
        or len(ranks) > labels
        or ranks != sorted(set(ranks))
        or any(not 1 <= r <= replay.K for r in ranks)
    ):
        raise ValueError("Invalid ranks or label count.")
    dcg = sum(1 / math.log2(i + 1) for i in ranks)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(labels, replay.K)))
    return {
        "Hit@8": int(bool(ranks)),
        "Recall@8": len(ranks) / labels,
        "MRR@8": 1 / ranks[0] if ranks else 0,
        "Precision@8": len(ranks) / replay.K,
        "nDCG@8": dcg / ideal,
        "Full@8": int(len(ranks) == labels),
    }


class Comparison:
    """Store per-question pairs. Gains on dev never offset losses on held-out."""

    def __init__(self):
        self.rows = defaultdict(dict)

    def add(self, group, uid, baseline, candidate):
        if baseline.keys() != candidate.keys():
            raise ValueError(f"{uid}: missing metrics")
        for metric, old in baseline.items():
            pairs = self.rows[group, metric]
            if uid in pairs:
                raise ValueError(f"{uid}: duplicate result")
            pairs[uid] = old, candidate[metric]

    def report(self):
        if not self.rows:
            raise ValueError("No comparisons.")
        failed = False
        print("| Split and stage | Metric | N | Baseline | Current | Decision | Lower cases |")
        print("|---|---|---:|---:|---:|---|---|")
        for (group, metric), pairs in self.rows.items():
            old, new = (mean(values) for values in zip(*pairs.values(), strict=True))
            losses = [uid for uid, (a, b) in pairs.items() if b < a]
            # Model judge means can fluctuate. Gate on pass counts at the v1 threshold.
            regression = new < old - 1e-12 and not metric.endswith(" mean")
            if metric in ("Valid citation", "No invalid IDs", "Exact refusal") and losses:
                regression = True
            failed |= regression
            decision = "FAIL" if regression else "review" if losses else "pass"
            print(
                f"| {group} | {metric} | {len(pairs)} | {old:.4f} | {new:.4f} "
                f"| {decision} | {', '.join(losses) or '-'} |"
            )
        return int(failed)


def delivery_metrics(row):
    if not row["labels"]:
        return {"Exact refusal": row["refusal"]}
    return {"Valid citation": row["citation"], "Answered": 1 - row["refusal"]}


def offline(result):
    fixture = json.loads(replay.FIXTURE.read_bytes())
    rows, _ = manual.summary()
    labeled = {r["id"]: r for r in rows if int(r["labels"])}
    deep = judge_results.read_rows(judge_results.SNAPSHOT.read_text("utf8"))
    if (
        len(labeled) != 49
        or set(labeled) != fixture["retrieval"].keys()
        or {r["id"] for r in deep} != fixture["generation"].keys()
    ):
        raise ValueError("Missing replay cases.")
    for uid, row in labeled.items():
        data = fixture["retrieval"][uid]
        labels = int(row["labels"])
        pool = data["relevant"]
        if (
            pool != sorted(set(pool))
            or len(pool) > labels
            or not set(pool) <= set(range(1, replay.POOL + 1))
            or [i for i in pool if i <= replay.K] != list(map(int, row["rrf"].split()))
        ):
            raise ValueError(f"{uid}: inconsistent pool labels")
        result.add(
            f"Manual / {row['split']} / rerank",
            uid,
            ranking(list(map(int, row["reranked"].split())), labels),
            ranking(replay.rerank(uid, data), labels),
        )
    for row in deep:
        uid = row["id"]
        actual = replay.generate(uid, fixture["generation"][uid])
        result.add(
            f"DeepEval / {row['split']} / delivery",
            uid,
            delivery_metrics(row),
            delivery_metrics({**actual, "labels": row["labels"]}),
        )


def manual_run(result, folder):
    """Read the full manual checkpoint directly, including checkpoint-only runs."""
    home = manual.ROOT / "evaluation/manual/runs"
    base = json.loads((home / "hybrid-52/results.json").read_bytes())
    trial = json.loads((folder / "results.json").read_bytes())
    fields = ("dataset_hash", "labels_hash", "corpus_ids_hash", "points")
    if (
        not trial["full"]
        or trial["run"] != folder.name
        or trial["metadata"]["config"]["retrieval"] != CUTOFF
        or any(base["metadata"][k] != trial["metadata"][k] for k in fields)
        or [r["case"] for r in trial["cases"]] != [r["case"] for r in base["cases"]]
    ):
        raise ValueError("Manual dataset, labels, cutoff or corpus changed.")
    rows, _ = manual.summary()
    for row, original, record in zip(rows, base["cases"], trial["cases"], strict=True):
        q, trace, answer = record["case"], record["retrieval"], record["generation"]
        uid, labels = row["id"], set(q["relevant_chunk_ids"])
        if (
            q["id"] != uid
            or q["split"] != row["split"]
            or len(labels) != int(row["labels"])
            or trace["filter"] != q["metadata_filter"]
            or trace["query"] != q["question"]
            or not answer["answer"].strip()
        ):
            raise ValueError(f"{uid}: incompatible manual case")
        group = f"Manual / {row['split']}"
        for stage in manual.METHODS if labels else ():
            ids = [p["id"] for p in trace["stages"][stage]]
            if len(ids) != len(set(ids)) or len(ids) > replay.POOL:
                raise ValueError(f"{uid}: invalid candidate IDs")
            hits = [i for i, k in enumerate(ids[: replay.K], 1) if k in labels]
            result.add(
                f"{group} / {stage}",
                uid,
                ranking(list(map(int, row[stage].split())), len(labels)),
                ranking(hits, len(labels)),
            )
        citations = citation_ids(answer["answer"], trace["sources"])
        if set(citations["cited_ids"]) != {s["id"] for s in answer["sources"]}:
            raise ValueError(f"{uid}: invalid citation mapping")
        observed = {"No invalid IDs": int(not citations["invalid_ids"])}
        expected = {"No invalid IDs": int(not int(row["invalid_citations"]))}
        if labels:
            expected["Valid citation"] = int(bool(original["generation"]["cited_ids"]))
            observed["Valid citation"] = int(bool(citations["cited_ids"]))
            result.add(
                f"{group} / context",
                uid,
                coverage(original["retrieval"]["sources"], labels),
                coverage(trace["sources"], labels),
            )
        else:
            expected["Exact refusal"] = int(row["exact_refusal"])
            observed["Exact refusal"] = int(
                answer["answer"] == replay.REFUSAL and not answer["sources"]
            )
        result.add(f"{group} / delivery", uid, expected, observed)


def coverage(sources, labels):
    included = {uid for source in sources for uid in source["chunk_ids"]}
    return {"Recall": len(labels & included) / len(labels), "Full": int(labels <= included)}


def grade_metrics(scores):
    values = {}
    for metric in judge_results.METRICS:
        score = scores[metric]
        if type(score) not in (int, float) or not 0 <= score <= 1:
            raise ValueError("Invalid judge score.")
        values[f"{metric} mean"] = score
        values[f"{metric} pass"] = int(score >= judge_results.THRESHOLD)
    values["All three pass"] = int(all(values[f"{m} pass"] for m in judge_results.METRICS))
    return values


def deepeval_run(result, folder):
    """Recompute the report from private observations and their bound judge log."""
    from evaluation.deepeval import benchmark
    from evaluation.deepeval.analysis import analyze

    baseline = json.loads((benchmark.OUTPUT / "report.json").read_bytes())
    report = analyze(folder, benchmark.approved())
    keys = ("dataset_sha256", "corpus_ids_sha256", "metadata_filter", "collection")
    if (
        report["missing"]
        or report["pending"]
        or report["in_flight"]
        or report["manifest"]["retrieval"] != CUTOFF
        or any(report["manifest"][k] != baseline["manifest"][k] for k in keys)
    ):
        raise ValueError("Incomplete grades, changed dataset, retrieval scope or corpus.")
    if not report["judge"] or any(
        report["judge"][k] != baseline["judge"][k]
        for k in ("judge", "deepeval", "threshold", "steps", "config")
    ):
        raise ValueError("Missing or incompatible judge settings.")
    log = json.loads((folder / "groq.json").read_bytes())
    pairs = [(g["id"], g["metric"]) for g in log["results"] if "score" in g]
    eligible = [c["id"] for c in report["cases"] if c["eligible"]]
    if (
        len(pairs) != len(set(pairs))
        or report["judge"]["case_ids"] != eligible
        or set(pairs) != {(uid, m) for uid in eligible for m in judge_results.METRICS}
    ):
        raise ValueError("Missing, duplicate or unexpected grades.")
    rows = judge_results.read_rows(judge_results.SNAPSHOT.read_text("utf8"))
    for row, case in zip(rows, report["cases"], strict=True):
        uid, labels = row["id"], row["labels"]
        obs = case["observed"]
        if (
            uid != case["id"]
            or row["split"] != case["split"]
            or labels != len(case["evidence_trace"])
        ):
            raise ValueError("Different DeepEval labels or split.")
        group = f"DeepEval / {row['split']}"
        cited = citation_ids(obs["actual_output"], obs["context_sources"])
        returned = {s["id"] for s in obs["returned_sources"]}
        if cited["invalid_ids"] or set(cited["cited_ids"]) != returned:
            raise ValueError(f"{uid}: invalid citation mapping")
        actual = replay.delivery(obs["actual_output"], obs["returned_sources"])
        if actual["refusal"] != obs["exact_fallback"]:
            raise ValueError(f"{uid}: inconsistent refusal")
        result.add(
            f"{group} / delivery",
            uid,
            delivery_metrics(row),
            delivery_metrics({**actual, "labels": labels}),
        )
        if not labels:
            continue
        hits = sorted(
            r
            for item in case["evidence_trace"].values()
            if (r := item["ranks"].get(benchmark.CURRENT)) and r <= replay.K
        )
        result.add(
            f"{group} / rerank", uid, ranking(row[benchmark.CURRENT], labels), ranking(hits, labels)
        )
        result.add(
            f"{group} / context",
            uid,
            {"Recall": row["context"] / labels, "Full": int(row["context"] == labels)},
            coverage(obs["context_sources"], set(case["evidence_trace"])),
        )
        if case["eligible"]:
            scores = {m: case["grades"][m]["score"] for m in judge_results.METRICS}
            result.add(f"{group} / judge", uid, grade_metrics(row), grade_metrics(scores))
        else:
            # Never let a refusal improve the judged rate by shrinking the denominator.
            raise ValueError(f"{uid}: answerable case missing a gradeable answer or context")
