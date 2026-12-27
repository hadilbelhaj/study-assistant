"""Separate observable delivery failures, label coverage and judge opinions."""

import json
from collections import defaultdict
from math import ceil
from statistics import mean, median

from evaluation.manual.answer_checks import language_hint, page_mismatches
from evaluation.manual.evaluate_answers import K_VALUES, metrics

from .benchmark import CURRENT, METRICS, read_run


def ranking(ids, labels, k):
    if k not in K_VALUES:
        raise ValueError("Unsupported evaluation cutoff.")
    values = metrics([{"id": uid} for uid in ids], labels)
    return {name: values[f"{name}@{k}"] for name in ("hit", "mrr", "precision", "recall", "ndcg")}


def review(case, split, record, scores, k):
    obs, variants, origin = record
    labels = {e.chunk_id for e in case.evidence}
    pool = [r["id"] for r in obs.hybrid]
    final = [r["id"] for r in obs.reranked]
    blocks = {u: s["id"] for s in obs.context_sources for u in s["chunk_ids"]}
    cited = {u for u, sid in blocks.items() if sid in obs.cited_ids}
    good, flags = [], []
    eligible = case.answerable and bool(obs.retrieval_context) and not obs.exact_fallback
    methods = variants or {CURRENT: final}
    trace = {}
    ranks = {}
    if case.answerable:
        ranks = {name: ranking(ids, labels, k) for name, ids in methods.items()}
        for uid in sorted(labels):
            trace[uid] = {
                "hybrid_rank": pool.index(uid) + 1 if uid in pool else None,
                "ranks": {
                    n: ids.index(uid) + 1 if uid in ids else None for n, ids in methods.items()
                },
                "block": blocks.get(uid),
                "cited": uid in cited,
            }
        if labels - set(pool):
            flags.append("Reference missing from candidate pool")
        if labels.intersection(pool) - set(final):
            flags.append("Reference lost at ranking cutoff")
        if labels.intersection(final) - blocks.keys():
            flags.append("Reference lost during context assembly")
        if labels <= blocks.keys():
            good.append("All reference chunks reached the generator")
        if obs.exact_fallback:
            flags.append("Refused an answerable question")
        elif not obs.retrieval_context:
            flags.append("Answer without context")
        elif not obs.cited_ids:
            flags.append("No valid inline citation")
        elif labels <= cited:
            good.append("Citations cover all labeled chunks")
        elif labels.intersection(blocks) - cited:
            flags.append("Reference available but uncited")
    elif obs.exact_fallback:
        good.append("Exact refusal with no sources")
    else:
        flags.append("Expected refusal contract missed")
    if obs.invalid_ids:
        flags.append("Unknown citation ID")
    if {s["id"] for s in obs.returned_sources} != set(obs.cited_ids):
        flags.append("Returned sources differ from citations")
    pages = page_mismatches(obs.actual_output, obs.context_sources)
    if pages:
        flags.append("Cited page outside labeled block")
    language = language_hint(obs.actual_output)
    if language not in ("unknown", case.language):
        flags.append("Possible language mismatch")
    pending = []
    if eligible:
        for name in METRICS:
            result = scores.get(name, {})
            if "score" not in result:
                pending.append(name)
            elif result["pass"]:
                good.append(f"Judge passed {name}")
            else:
                flags.append(f"Judge flagged {name}")
    if flags:
        status = "Review"
    elif pending:
        status = "Pending"
    else:
        status = "Passed checks"
    return {
        "id": case.id,
        "split": split,
        "status": status,
        "origin": origin,
        "reference": case.model_dump(mode="json"),
        "observed": obs.model_dump(mode="json"),
        "strengths": good,
        "flags": flags,
        "language_hint": language,
        "page_errors": pages,
        "other_citations": sorted(set(obs.cited_ids) - {blocks[u] for u in labels if u in blocks})
        if labels
        else [],
        "evidence_trace": trace,
        "ranking": ranks,
        "context_recall": len(labels.intersection(blocks)) / len(labels) if labels else None,
        "eligible": eligible,
        "pending": pending,
        "grades": scores,
    }


def summarize(rows):
    times = sorted(r["observed"]["latency_seconds"] for r in rows)
    supported = [r for r in rows if r["ranking"]]
    refusals = [r for r in rows if not r["reference"]["answerable"]]
    by_issue = defaultdict(list)
    for r in rows:
        for issue in r["flags"]:
            by_issue[issue].append(r["id"])
    methods = {}
    for name in supported[0]["ranking"] if supported else []:
        values = [r["ranking"][name] for r in supported]
        changes = {
            r["id"]: r["ranking"][name]["recall"] - r["ranking"][CURRENT]["recall"]
            for r in supported
        }
        methods[name] = {
            **{key: mean(v[key] for v in values) for key in values[0]},
            "full": sum(v["recall"] == 1 for v in values),
            "gains": [uid for uid, delta in changes.items() if delta > 0],
            "losses": [uid for uid, delta in changes.items() if delta < 0],
        }
    grades = {}
    for name in METRICS:
        valid = [r["grades"][name] for r in rows if "score" in r["grades"].get(name, {})]
        grades[name] = {
            "n": len(valid),
            "passed": sum(v["pass"] for v in valid),
            "mean": mean(v["score"] for v in valid) if valid else None,
        }
    return {
        "n": len(rows),
        "citation_review": [r["id"] for r in rows if r["other_citations"]],
        "generation_review": [
            r["id"]
            for r in supported
            if r["context_recall"] == 1
            and any(g.get("pass") is False for g in r["grades"].values())
        ],
        "supported": len(supported),
        "eligible": sum(r["eligible"] for r in rows),
        "refusal_n": len(refusals),
        "refusal_pass": sum(r["observed"]["exact_fallback"] for r in refusals),
        "context_full": sum(r["context_recall"] == 1 for r in supported),
        "passed": [r["id"] for r in rows if r["status"] == "Passed checks"],
        "pending": [r["id"] for r in rows if r["pending"]],
        "flags": dict(sorted(by_issue.items(), key=lambda pair: -len(pair[1]))),
        "median_s": median(times),
        "p95_s": times[ceil(0.95 * len(times)) - 1],
        "ranking": methods,
        "grades": grades,
    }


def analyze(folder, cases):
    manifest, records, digest = read_run(folder, cases)
    path = folder / "groq.json"
    state = json.loads(path.read_bytes()) if path.exists() else {}
    if state and state["experiment"]["course_v1"] != digest:
        raise ValueError("Stale grades. Preserve the original run separately.")
    results = defaultdict(dict)
    for grade in state.get("results", []):
        results[grade["id"]][grade["metric"]] = grade
    rows = [
        review(cases[uid][1], cases[uid][0], rec, results[uid], manifest["retrieval"]["top_k"])
        for uid, rec in records.items()
    ]
    summaries = {}
    for split in ("dev", "test"):
        subset = [r for r in rows if r["split"] == split]
        if subset:
            summaries[split] = summarize(subset)
    missing = [uid for uid in cases if uid not in records]
    pending = sum(len(r["pending"]) for r in rows)
    decision = "Finish collection and grading before proposing changes."
    if not missing and not pending:
        decision = "Check repeated development failures against the source pages before tuning."
        dev = summaries["dev"]
        if "Qwen" in dev["ranking"]:
            variant = dev["ranking"]["Qwen"]
            decision += (
                f" Qwen alone improved recall on {len(variant['gains'])} development cases "
                f"and reduced it on {len(variant['losses'])}. "
                "Inspect both groups before a generation trial."
            )
    return {
        "manifest": manifest,
        "judge": state.get("experiment"),
        "in_flight": state.get("in_flight"),
        "sessions": state.get("sessions", []),
        "requests_logged": sum(len(g.get("attempts", [])) for g in state.get("results", [])),
        "missing": missing,
        "pending": pending,
        "decision": decision,
        "splits": summaries,
        "cases": rows,
    }
