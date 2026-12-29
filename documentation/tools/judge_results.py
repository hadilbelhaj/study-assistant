"""Check public DeepEval v1 numbers offline. Only --compare reads private files."""

import argparse
import csv
import io
import json
import math
import sys
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(__file__).with_name("deepeval-v1.csv")
PAGE = ROOT / "documentation/src/content/docs/reference/deepeval.md"
METRICS = ("faithfulness", "relevancy", "correctness")
METHODS = ("Hybrid", "50/50", "30/70", "20/80", "Qwen")
FIELDS = (
    "id",
    "split",
    "labels",
    *METHODS,
    "context",
    "citation",
    "refusal",
    "dropped",
    "seconds",
    *METRICS,
)
REFUSALS = {"g011", "g013", "g018", "g030"}
THRESHOLD = 0.80


def snapshot(folder: Path) -> str:
    """Reconstruct the run locally and export counts, ranks and scores only."""
    sys.path.insert(0, str(ROOT))
    from evaluation.deepeval.analysis import analyze
    from evaluation.deepeval.benchmark import approved

    report = analyze(folder, approved())
    if report != json.loads((folder / "report.json").read_bytes()):
        raise ValueError("Stale report. Refresh the local report before comparison.")
    judge = report["judge"]
    if (
        report["missing"]
        or report["pending"]
        or report["in_flight"]
        or judge["judge"] != "groq/openai/gpt-oss-120b"
        or judge["deepeval"] != "4.3.7"
        or judge["threshold"] != THRESHOLD
        or report["manifest"]["retrieval"] != {"top_k": 8, "candidate_k": 32}
    ):
        raise ValueError("Incomplete run or different evaluation settings.")
    logs = json.loads((folder / "groq.json").read_bytes())
    scores = [(v["id"], v["metric"]) for v in logs["results"] if "score" in v]
    expected = {(c["id"], m) for c in report["cases"] if c["eligible"] for m in METRICS}
    if len(scores) != len(expected) or set(scores) != expected:
        raise ValueError("The judge log must have exactly one successful score per eligible pair.")

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(FIELDS)
    for case in report["cases"]:
        obs = case["observed"]
        evidence = list(case["evidence_trace"].values())
        ranks = []
        for method in METHODS:
            hits = sorted(r for e in evidence if (r := e["ranks"].get(method)) and r <= 8)
            ranks.append(" ".join(map(str, hits)))
        values = []
        for metric in METRICS:
            grade = case["grades"].get(metric)
            if grade and grade["pass"] != (grade["score"] >= THRESHOLD):
                raise ValueError("Inconsistent judge threshold.")
            values.append(grade["score"] if grade else "")
        writer.writerow(
            [
                case["id"],
                case["split"],
                len(evidence),
                *ranks,
                sum(bool(e["block"]) for e in evidence),
                int(bool(obs["cited_ids"])),
                int(obs["exact_fallback"]),
                obs["dropped"],
                round(obs["latency_seconds"], 6),
                *values,
            ]
        )
    # Parse before returning so unexpected text can never enter the public export.
    read_rows(out.getvalue())
    return out.getvalue()


def read_rows(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    if reader.fieldnames != list(FIELDS) or len(rows) != 30:
        raise ValueError("Unexpected v1 columns or case count.")
    for i, row in enumerate(rows, 1):
        uid = f"g{i:03}"
        dev = i <= 15
        if (
            None in row
            or None in row.values()
            or row["id"] != uid
            or row["split"] != ("dev" if dev else "test")
        ):
            raise ValueError(f"Unexpected case or split at {uid}.")
        for key in ("labels", "context", "citation", "refusal", "dropped"):
            if not row[key].isascii() or not row[key].isdigit():
                raise ValueError(f"{uid}: invalid {key}")
            row[key] = int(row[key])
        answerable = uid not in REFUSALS
        if (
            bool(row["labels"]) != answerable
            or row["citation"] > 1
            or row["refusal"] != int(not answerable)
            or row["refusal"] * row["citation"]
        ):
            raise ValueError(f"{uid}: invalid label or refusal state")
        row["seconds"] = float(row["seconds"])
        if not math.isfinite(row["seconds"]) or row["seconds"] < 0:
            raise ValueError(f"{uid}: invalid latency")
        for method in METHODS:
            hits = [int(h) for h in row[method].split()]
            if (
                hits != sorted(set(hits))
                or len(hits) > row["labels"]
                or any(not 1 <= h <= 8 for h in hits)
                or (not dev and method != "50/50" and hits)
            ):
                raise ValueError(f"{uid}: invalid {method} ranks")
            row[method] = hits
        if row["context"] > len(row["50/50"]):
            raise ValueError(f"{uid}: context has more hits than retrieval")
        for metric in METRICS:
            if not answerable and not row[metric]:
                continue
            if not answerable or not row[metric] or not 0 <= float(row[metric]) <= 1:
                raise ValueError(f"{uid}: missing or invalid {metric}")
            row[metric] = float(row[metric])
    return rows


def results(rows: list[dict]) -> str:
    lines = []

    def table(title, header, values):
        lines.extend(
            [
                f"## {title}",
                "",
                "| " + " | ".join(header) + " |",
                "| --- |" + " ---: |" * (len(header) - 1),
            ]
        )
        for row in values:
            lines.append("| " + " | ".join(row) + " |")
        lines.append("")

    def fraction(checks):
        return f"{sum(checks)}/{len(checks)}"

    def column(group):
        questions = [r for r in group if r["labels"]]
        refusals = [r for r in group if not r["labels"]]
        return [
            f"{mean(r[m] for r in questions):.1%} · "
            + fraction([r[m] >= THRESHOLD for r in questions])
            for m in METRICS
        ] + [
            fraction([min(r[m] for m in METRICS) >= THRESHOLD for r in questions]),
            fraction([r["citation"] for r in questions]),
            fraction([r["refusal"] for r in refusals]),
            f"{median(r['seconds'] for r in group):.1f} s",
        ]

    labels = (
        "Faithfulness",
        "Answer relevancy",
        "Academic correctness",
        "All three passed",
        "Valid citation",
        "Exact refusal",
        "Median time",
    )
    groups = (rows[:15], rows[15:], rows)
    table(
        "Answer quality",
        ("Check", "Dev", "Held-out", "All"),
        zip(labels, *map(column, groups), strict=True),
    )

    def ranking(group, method):
        questions = [r for r in group if r["labels"]]
        recall = [len(r[method]) / r["labels"] for r in questions]
        reciprocal = [1 / r[method][0] if r[method] else 0 for r in questions]
        return (
            f"{mean(x > 0 for x in recall):.1%}",
            f"{mean(recall):.1%}",
            f"{mean(reciprocal):.3f}",
            fraction([x == 1 for x in recall]),
        )

    header = ("Hit@8", "Recall@8", "MRR@8", "All labels found")
    table(
        "Retrieval with the 50/50 rank blend",
        ("Split", *header, "Full context"),
        [
            (
                name,
                *ranking(group, "50/50"),
                fraction([r["context"] == r["labels"] for r in group if r["labels"]]),
            )
            for name, group in zip(("Development", "Held-out", "Combined"), groups, strict=True)
        ],
    )
    table(
        "Development replay on the same candidates",
        ("Hybrid / Qwen", *header),
        [(method, *ranking(groups[0], method)) for method in METHODS],
    )
    supported = [r for r in rows if r["labels"]]
    full = [r for r in supported if r["labels"] == r["context"]]
    failed = sum(min(r[m] for m in METRICS) < THRESHOLD for r in full)
    lines.append(
        f"Of the {len(full)} answers with every labeled chunk in context, "
        f"{failed} fell below the threshold on at least one metric. "
        f"The context builder dropped {sum(r['dropped'] for r in rows)} chunks "
        "for exceeding its estimated budget."
    )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="Verify against the private v1 run")
    parser.add_argument("--write", action="store_true", help="Update just the site tables")
    args = parser.parse_args()
    text = SNAPSHOT.read_text(encoding="utf8")
    rows = read_rows(text)
    overview = (PAGE.parents[1] / "index.mdx").read_text(encoding="utf8")
    for group in (rows, rows[15:]):
        answers = [r for r in group if r["labels"]]
        passed = sum(min(r[m] for m in METRICS) >= THRESHOLD for r in answers)
        if f"**{passed} of {len(answers)}**" not in overview:
            raise SystemExit("Stale answer count in the overview.")
    if f"**{sum(r['refusal'] for r in rows)} of {len(REFUSALS)}**" not in overview:
        raise SystemExit("Stale refusal count in the overview.")
    if args.compare and snapshot(args.compare) != text:
        raise SystemExit("DeepEval snapshot differs from the private run.")
    page = PAGE.read_text(encoding="utf8")
    before, rest = page.split("<!-- generated:deepeval -->")
    _, after = rest.split("<!-- end -->")
    updated = f"{before}<!-- generated:deepeval -->\n\n{results(rows)}\n\n<!-- end -->{after}"
    if updated != page:
        if not args.write:
            raise SystemExit(
                "Stale DeepEval results. Run python documentation/tools/judge_results.py --write"
            )
        PAGE.write_text(updated, encoding="utf8", newline="\n")
    print("Verified DeepEval v1: 30 questions, 78 grades and 4 refusal checks.")


if __name__ == "__main__":
    main()
