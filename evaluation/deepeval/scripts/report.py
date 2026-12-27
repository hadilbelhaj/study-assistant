"""Rebuild a local Markdown summary from saved synthetic results, without the SDKs."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results/judge-comparison-v1c"
NAMES = ("faithfulness", "relevancy", "correctness")


def summarize(folder: Path = RESULTS) -> str:
    fixture = (HERE.parent / "datasets/synthetic_v1.json").read_text(encoding="utf-8")
    cases = json.loads(fixture)
    lines = [
        "# Gemini and Groq on seven fictional study questions",
        "",
        "The three decisions per example use a 0.80 pass threshold. Agreement means a "
        "match with the proposed expectations written before scoring. These are "
        "synthetic checks, without independent human annotation.",
        "",
        "| Judge | Valid scores | Matches | Failed attempts | Requests | Reported tokens "
        "| Median API time per valid metric | Total API time |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    scored = {}
    failures = []
    # Include initial failed attempts in resource totals, never as zero scores.
    history = {}
    signature = None
    sources = [folder]
    if folder == RESULTS:
        sources = [folder.parent / f"judge-comparison-v1{suffix}" for suffix in ("", "b", "c")]
    for source in sources:
        for path in sorted(source.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            experiment = data["experiment"]
            if experiment["fixture_sha256"] != hashlib.sha256(fixture.encode()).hexdigest():
                raise ValueError("Results belong to a different set of questions.")
            settings = (experiment["deepeval"], experiment["threshold"], experiment["steps"])
            if signature is not None and settings != signature:
                raise ValueError("Cannot pool results for different metric configurations.")
            signature = settings
            name = experiment["judge"]
            history.setdefault(name, []).extend(data["results"])
    for name, rows in history.items():
        provider = name.split("/", 1)[1]
        valid = {(r["id"], r["metric"]): r for r in rows if "score" in r}
        scored[provider] = valid
        errors = [r for r in rows if "error" in r]
        for error, count in Counter(r["error"] for r in errors).items():
            failures.append(f"- {count} × {error}")
        calls = [a for row in rows for a in row["attempts"]]
        elapsed = sum(r["api_seconds"] for r in rows)
        times = [
            sum(
                a["elapsed"]
                for row in rows
                if (row["id"], row["metric"]) == key
                for a in row["attempts"]
                if a["status"] == 200
            )
            for key in valid
        ]
        reported = sum(a["tokens"] or 0 for a in calls)
        unknown = sum(a["tokens"] is None for a in calls)
        timing = f"{median(times):.2f} s" if times else "—"
        agreement = f"{sum(r['agrees'] for r in valid.values())}/{len(valid)}" if valid else "—"
        usage = f"{reported:,}" if len(calls) > unknown else "Unavailable"
        if reported and unknown:
            usage += " (partial)"
        lines.append(
            f"| {name} | {len(valid)}/21 | {agreement} | {len(errors)} | "
            f"{len(calls)} | {usage} | "
            f"{timing} | {elapsed:.2f} s |"
        )
    lines.extend(
        [
            "",
            "Request counts and total time include failed attempts. Median time sums "
            "successful API calls for each graded metric, excluding waits between calls. "
            "A missing score is ungraded. "
            "Token counts come from the provider and are not billing measurements.",
            "",
            "## Decisions by metric",
            "",
            "| Metric | " + " | ".join(scored) + " |",
            "| --- |" + " --- |" * len(scored),
        ]
    )
    active = [model for model, values in scored.items() if values]
    if len(active) < 2:
        lines[4:4] = [
            "The paired comparison is incomplete. Do not rank judge quality using "
            "missing scores or compare totals across different amounts of work.",
            "",
        ]
    else:
        left, right = active[:2]
        common = scored[left].keys() & scored[right].keys()
        agreements = sum(scored[left][k]["pass"] == scored[right][k]["pass"] for k in common)
        paired = []
        for model in (left, right):
            path = folder / ("groq.json" if model.startswith("openai/") else model + ".json")
            rows = json.loads(path.read_text(encoding="utf-8"))["results"]
            calls = [
                a
                for row in rows
                if (row["id"], row["metric"]) in common
                for a in row["attempts"]
                if a["status"] == 200
            ]
            if calls:
                latency = median(a["elapsed"] for a in calls)
                tokens = sum(a["tokens"] or 0 for a in calls)
                paired.append(f"| {model} | {len(calls)} | {latency:.2f} s | {tokens:,} |")
        lines[4:4] = [
            f"{left} and {right} agreed on {agreements}/{len(common)} shared decisions. "
            f"The paired sample covers {len(common)} of 21 planned decisions. "
            "This small test cannot establish general academic grading accuracy.",
            "",
            "## Matched workload",
            "",
            "Only successful calls contributing to scores available for both judges "
            "are included here. API time excludes local pacing. Tokenizers differ.",
            "",
            "| Judge | Successful calls | Median time per call | Reported tokens |",
            "| --- | ---: | ---: | ---: |",
            *paired,
            "",
            "## Entire experiment including troubleshooting",
            "",
        ]
    for name in NAMES:
        counts = []
        for valid in scored.values():
            flags = [v["agrees"] for (_, n), v in valid.items() if n == name]
            counts.append(f"{sum(flags)}/{len(flags)}" if flags else "—")
        lines.append(f"| {name.capitalize()} | " + " | ".join(counts) + " |")
    lines.extend(
        [
            "",
            "## Case scores",
            "",
            "Columns within each cell follow faithfulness, answer relevancy and academic "
            "correctness. P and F mean expected pass and fail. Bold scores disagree with "
            "the expected decision.",
            "",
            "| Case | Expected | " + " | ".join(scored) + " |",
            "| --- | --- |" + " --- |" * len(scored),
        ]
    )
    differences = []
    for case in cases:
        expected = " / ".join("P" if case["expected_pass"][m] else "F" for m in NAMES)
        cells = [case["id"] + " " + case["category"], expected]
        for provider, valid in scored.items():
            values = []
            for name in NAMES:
                row = valid.get((case["id"], name))
                if not row:
                    values.append("—")
                    continue
                score = f"{row['score']:.2f}"
                values.append(score if row["agrees"] else f"**{score}**")
                if not row["agrees"]:
                    differences.append(f"- {provider} {case['id']} {name} — {case['rationale']}")
            cells.append(" / ".join(values))
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(["", "## Disagreements and failures", ""])
    lines.extend(differences + failures or ["No disagreements or failures in completed scores."])
    lines.extend(
        [
            "",
            "The earlier Gemini 3.8 Flash failures are separate from Gemini 3.6 Flash. "
            "Groq's early verdict requests failed during strict JSON validation. The "
            "final prompt asks both judges for reasons on positive and negative verdicts. "
            "Previously successful evidence and claim extraction calls were reused "
            "when their prompts and schemas matched.",
        ]
    )
    lines.extend(["", "## Evidence behind each decision", ""])
    for case in cases:
        lines.extend(
            [
                f"### {case['id']} · {case['category']}",
                "",
                f"**Question** — {case['input']}",
                "",
                f"**Context** — {' '.join(case['retrieval_context'])}",
                "",
                f"**Answer** — {case['actual_output']}",
                "",
                f"**Reference** — {case['expected_output']}",
                "",
                f"**Expected interpretation** — {case['rationale']}",
                "",
            ]
        )
        for provider, valid in scored.items():
            for metric in NAMES:
                result = valid.get((case["id"], metric))
                if result is None:
                    continue
                reasons = [v.get("reason") for v in result.get("verdicts", [])]
                reason = result.get("reason") or " ".join(s for s in reasons if s)
                lines.append(
                    f"- **{provider} · {metric} · {result['score']:.2f}** — "
                    + (reason or "No reason returned.")
                )
        lines.append("")
    lines.extend(
        [
            "",
            "## How to interpret this run",
            "",
            "Faithfulness uses only the supplied evidence and penalizes ambiguous claims. "
            "Relevancy compares statements to the question. The academic G-Eval rubric "
            "compares the answer with the independent reference and penalizes omissions.",
            "",
            "Each successful case uses three faithfulness requests, two relevancy requests "
            "and one fixed-rubric G-Eval request. The per-provider JSON files contain "
            "the extracted items, verdicts, available reasons, timing and API usage. "
            "The study assistant and real course documents were outside the experiment.",
        ]
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if not any(RESULTS.glob("*.json")):
        raise SystemExit("No saved runs.")
    output = RESULTS / "comparison.md"
    output.write_text(summarize(), encoding="utf-8")
    print(output)
