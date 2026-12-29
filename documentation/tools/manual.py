"""Export rank positions only. Private text, UUIDs and judge output stay local."""

import argparse
import csv
import io
import json
import re
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(__file__).with_name("hybrid-52.csv")
METHODS = ("dense", "bm25", "rrf", "reranked")


def snapshot(run):
    results = json.loads((run / "results.json").read_bytes())
    checks = json.loads((run / "checks.json").read_bytes())
    if results["run"] != "hybrid-52" or not results["full"]:
        raise ValueError("Expected the full manual hybrid-52 run")
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["id", "split", "labels", *METHODS, "exact_refusal", "invalid_citations"])
    for row in results["cases"]:
        q = row["case"]
        uid, split = q["id"], q["split"]
        if not re.fullmatch(r"q[0-9]+", uid) or split not in {"dev", "heldout"}:
            raise ValueError("Unexpected question ID or split")
        labels = set(q["relevant_chunk_ids"])
        if bool(labels) != q["answerable"]:
            raise ValueError(uid)
        ranks = []
        for method in METHODS:
            hits = [
                str(i)
                for i, point in enumerate(row["retrieval"]["stages"][method][:8], 1)
                if point["id"] in labels
            ]
            ranks.append(" ".join(hits))
        answer = row["generation"]
        refusal = ""
        if not labels:
            exact = (
                answer["answer"] == "Ce n'est pas dans vos documents fournis."
                and not answer["sources"]
            )
            if checks[uid]["application_pass"] != exact:
                raise ValueError(uid)
            refusal = int(exact)
        writer.writerow([uid, split, len(labels), *ranks, refusal, len(checks[uid]["invalid_ids"])])
    return buf.getvalue()


def summary():
    with SNAPSHOT.open(encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    result = {}
    for split in ("dev", "heldout"):
        group = [r for r in rows if r["split"] == split and int(r["labels"])]
        for method in METHODS:
            ranks = [[int(i) for i in r[method].split()] for r in group]
            recall = [len(h) / int(r["labels"]) for h, r in zip(ranks, group, strict=True)]
            mrr = mean(1 / h[0] if h else 0 for h in ranks)
            result[split, method] = (
                len(group),
                f"{mean(recall):.1%}",
                f"{mrr:.3f}",
                recall.count(1),
            )
    return rows, result


def verify():
    rows, result = summary()
    page = ROOT / "documentation/src/content/docs/reference/evaluation.md"
    article = page.read_text(encoding="utf8")
    readme = (ROOT / "README.md").read_text(encoding="utf8")
    names = dict(dense="Dense", bm25="BM25", rrf="Hybrid", reranked="Hybrid + reranking")
    for (split, method), (count, recall, mrr, full) in result.items():
        label = "Development" if split == "dev" else "Held-out"
        line = f"| {label} | {names[method]} | {recall} | {mrr} | {full}/{count} |"
        if line not in article:
            raise ValueError(f"Expected in evaluation page: {line}")
        if split == "heldout" and method in ("rrf", "reranked") and line not in readme:
            raise ValueError(f"Expected in README: {line}")
    refusals = {r["id"]: r["exact_refusal"] for r in rows if not int(r["labels"])}
    if len({r["id"] for r in rows}) != 52 or refusals != {"q035": "1", "q036": "0", "q037": "1"}:
        raise ValueError("Check dataset counts and refusal examples")
    for doc in (article, readme):
        if "2/3" not in doc:
            raise ValueError("Check exact refusal count")
    print("Manual snapshot matches the published results.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="Compare a private full run to the public CSV")
    args = parser.parse_args()
    if args.compare and snapshot(args.compare) != SNAPSHOT.read_text(encoding="utf8"):
        raise SystemExit("Private run differs from the published snapshot.")
    verify()
