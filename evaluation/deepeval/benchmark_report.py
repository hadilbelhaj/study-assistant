"""Private, self-contained report. Never render model text as HTML."""

import json
from html import escape

from .analysis import analyze
from .scripts.collect_pilot import _write

HEAD = """<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
content="default-src 'none';style-src 'unsafe-inline'">
<title>Study Assistant | Evidence review</title><style>
body{max-width:1050px;margin:auto;padding:4%;font:16px/1.55 system-ui;
color:#162743;background:#f4f6fb}
h1,h2,h3{line-height:1.2} h1{font-size:2.4em} h2{margin-top:2em}
section,article{background:#fff;border:1px solid #dae1ed;border-radius:12px;padding:2%;margin:1em 0}
article{border-top:4px solid #5462ac} article.Review{border-color:#c05b35}
small,a,summary{color:#34479c}summary{cursor:pointer;font-weight:600}
div{overflow:auto} table{border-collapse:collapse;width:100%;font-size:.9em}
th,td{padding:.5em;text-align:left;border-bottom:1px solid #e0e4ef;vertical-align:top}
pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6fc;padding:1em}
.issue{color:#942f13}.ok{color:#006655}details{margin:.7em 0}
@media print{body{padding:0;font-size:10pt;background:white}article{break-before:page}
section,tr,h3{break-inside:avoid}div{overflow:visible}a{color:inherit}}
</style><body><small>RAG STUDY ASSISTANT / PRIVATE EVALUATION / V1</small>
<h1 id="top">Answer and evidence review</h1>"""


def table(headers, rows):
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<div><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def links(ids):
    return " ".join(f'<a href="#{uid}">{uid}</a>' for uid in ids) or "—"


def number(n):
    return f"{n:.3f}" if n is not None else "—"


def summary(split, s, k):
    name = "Development" if split == "dev" else "Held-out test"
    out = f"""<section><h2>{name} · {s["n"]} collected</h2>
    <p>All labeled chunks in context <b>{s["context_full"]}/{s["supported"]}</b> ·
    Exact refusals <b>{s["refusal_pass"]}/{s["refusal_n"]}</b> ·
    Median {s["median_s"]:.2f}s · p95 {s["p95_s"]:.2f}s</p>
    <h3>Retrieval at {k} · {s["supported"]} answerable</h3>"""
    if s["ranking"]:
        out += table(
            [
                "Hybrid/Qwen",
                "Hit",
                "MRR",
                "Precision",
                "Recall",
                "nDCG",
                "Full",
                "Recall ↑",
                "Recall ↓",
            ],
            [
                [
                    name,
                    *[number(v[key]) for key in ("hit", "mrr", "precision", "recall", "ndcg")],
                    v["full"],
                    links(v["gains"]),
                    links(v["losses"]),
                ]
                for name, v in s["ranking"].items()
            ],
        )
    out += f"<h3>DeepEval · {s['eligible']} eligible</h3>"
    out += table(
        ["Metric", "Scored", "Passed", "Mean"],
        [[n, v["n"], v["passed"], number(v["mean"])] for n, v in s["grades"].items()],
    )
    out += f"<p class=ok>Passed all applicable checks · {links(s['passed'])}</p>"
    out += f"<p>Awaiting grades · {links(s['pending'])}</p>"
    if s["flags"]:
        out += table(
            ["Review signal", "Count", "Questions"],
            [[escape(issue), len(ids), links(ids)] for issue, ids in s["flags"].items()],
        )
    if s["citation_review"]:
        out += f"<p>Citations outside the reference set · {links(s['citation_review'])}</p>"
    if s["generation_review"]:
        out += (
            f"<p>Judge concerns despite full context coverage · {links(s['generation_review'])}"
            " · Check the answer and the verdict against each passage.</p>"
        )
    return out + "</section>"


def case_view(row):
    q, o = row["reference"], row["observed"]
    uid, status = row["id"], row["status"]
    out = f"""<article id="{uid}" class="{status}"><small>{uid} · {row["split"]} · {q["language"]}
    · {escape(q["course"])} · {q["category"]} · {status}</small>
    <h3>{escape(q["question"])}</h3>
    <p class=ok>{escape(" · ".join(row["strengths"]))}</p>
    <p class=issue>{escape(" · ".join(row["flags"]))}</p>
    <b>Assistant</b><pre>{escape(o["actual_output"])}</pre>
    <b>Approved reference</b><pre>{escape(q["expected_answer"])}</pre>
    <p>{escape(" · ".join(q["expected_concepts"]))}</p>"""
    if row["pending"]:
        out += "<p>Pending · " + ", ".join(row["pending"]) + "</p>"
    for name, grade in row["grades"].items():
        out += f"<b>{escape(name)} · {number(grade.get('score'))}</b>"
        if "items" in grade:
            out += table(
                ["Claim or statement", "Verdict", "Reason"],
                [
                    [escape(item), escape(v["verdict"]), escape(v.get("reason") or "—")]
                    for item, v in zip(grade["items"], grade["verdicts"], strict=True)
                ],
            )
        else:
            out += f"<p>{escape(grade.get('reason') or grade.get('error', ''))}</p>"
    out += f"""<p>Query · {escape(o["retrieval_query"])}<br>
    {row["origin"]} · {o["latency_seconds"]:.2f}s · {o["estimated_tokens"]} estimated context tokens
    · {o["dropped"]} dropped · cited {escape(", ".join(o["cited_ids"]) or "—")}
    · invalid {escape(", ".join(o["invalid_ids"]) or "—")}</p>"""
    if row["other_citations"]:
        others = escape(", ".join(row["other_citations"]))
        out += (
            f"<p>Check {others} against the claims they accompany. These passages are "
            "outside the reference set and may still support the answer.</p>"
        )
    if row["page_errors"]:
        out += f"<p>Check page references · {escape(', '.join(row['page_errors']))}</p>"
    if row["ranking"]:
        out += table(
            ["Reference chunk", "Pool", *row["ranking"], "Block", "Cited"],
            [
                [
                    escape(key[:8]),
                    v["hybrid_rank"] or "—",
                    *[n or "—" for n in v["ranks"].values()],
                    escape(v["block"] or "—"),
                    "Yes" if v["cited"] else "No",
                ]
                for key, v in row["evidence_trace"].items()
            ],
        )
        out += "<details><summary>Approved passages and pages</summary>"
        for ref in q["evidence"]:
            out += (
                f"<p>{ref['chunk_id'][:8]} · {escape(ref['source_file'])} · p. {ref['pdf_page']}"
                f"</p><pre>{escape(ref['passage'])}</pre>"
            )
        out += "</details>"
    out += "<details><summary>Exact context sent to Ollama</summary>"
    for block in o["retrieval_context"]:
        out += f"<pre>{escape(block)}</pre>"
    return out + '</details><a href="#top">Back to summary</a></article>'


def render(data):
    k = data["manifest"]["retrieval"]["top_k"]
    judge = data["judge"]
    out = (
        HEAD
        + f"""<p>{len(data["cases"])}/{len(data["manifest"]["case_ids"])} collected ·
    {data["pending"]} pending scores on collected answers ·
    {data["requests_logged"]} logged judge requests</p>
    <p><b>{escape(data["decision"])}</b></p>"""
    )
    if judge:
        out += (
            f"<p>{escape(judge['judge'])} · DeepEval {escape(judge['deepeval'])} · "
            f"pass ≥ {judge['threshold']}</p>"
        )
    if data["in_flight"]:
        out += "<p class=issue>Interrupted metric. Verify provider usage before resuming.</p>"
    out += """<p>Only the current 50/50 blend generated answers. Development alternatives reorder
    the same candidates. Arrows compare per-question recall with 50/50. Full counts questions
    with every labeled chunk. Unlabeled passages may also be relevant.</p>
    <p>Means use completed scores only. Refusals and empty contexts are checked locally.
    Timings include model startup when applicable. Review flagged claims and citations manually.
    Faithfulness uses the whole context. Check each citation against its own passage.</p>"""
    for split, s in data["splits"].items():
        out += summary(split, s, k)
    out += "<h2>Question review</h2>" + links(r["id"] for r in data["cases"])
    return out + "".join(case_view(row) for row in data["cases"]) + "</body></html>"


def publish(folder, cases):
    data = analyze(folder, cases)
    _write(folder / "report.json", json.dumps(data, ensure_ascii=False, indent=2).encode())
    _write(folder / "report.html", render(data).encode())
    print(f"Report: {folder / 'report.html'}")
    print(f"Missing answers: {len(data['missing'])}. Scores pending: {data['pending']}.")
    print(data["decision"])
