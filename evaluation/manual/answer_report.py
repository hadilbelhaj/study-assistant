"""Local, printable answer audit. This module never calls an inference service."""

import csv
import json
import os
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path
from statistics import mean

from evaluation.manual.answer_checks import audit, chunk_ids, page_spans

DIMENSIONS = ["relevance", "correctness", "completeness", "faithfulness", "citation_support"]
STAGES = ["dense", "bm25", "rrf", "reranked"]
CSS = """
@page { size:A4; margin:17mm 15mm 16mm;
  @bottom-left {content:"RAG STUDY ASSISTANT    /    ANSWER AUDIT"; color:#506784; font:8pt Arial}
  @bottom-right {content:counter(page); color:#506784; font:9pt Arial} }
* {box-sizing:border-box; print-color-adjust:exact}
body {font:10pt/1.4 'Segoe UI',Arial,sans-serif; color:#182f49; margin:0; overflow-wrap:anywhere}
section {break-before:page}
section:first-child {break-before:auto}
header {border-top:4px solid #00776e; padding:8px 0; font-weight:bold; letter-spacing:1.2px;
  font-size:9pt; text-transform:uppercase; color:#00675c}
h1 {font-size:23pt; letter-spacing:-.6px; line-height:1.13; margin:8px 0 14px}
h2 {font-size:13pt; margin:14px 0 5px; break-after:avoid}
h3 {font-size:10pt; margin:9px 0 3px; break-after:avoid}
p {margin:5px 0 9px}
table {border-collapse:collapse; width:100%; font-size:9pt; margin:7px 0}
th {background:#1a3654; color:white; font-size:8.5pt}
td,th {padding:4px 6px; text-align:left; border-bottom:1px solid #d7e2e9}
tr {break-inside:avoid}
tr:nth-child(even) {background:#f2f6f9}
.ranking td,.ranking th {padding:2px 5px; font-size:8.5pt}
.ranking h2 {margin:9px 0 3px}
.ranking p {margin:4px 0}
.index td,.index th {padding:3px 5px}
.index p {margin:4px 0}
small,.note {color:#48647c; font-size:8.6pt}
.answer,.reference,.excerpt {white-space:pre-wrap; padding:9px 12px; background:#e3f5ef;
  border-left:3px solid #00796c; margin:5px 0}
.reference {background:#edf2fa; border-color:#477095}
.excerpt {font:9pt/1.35 'Segoe UI',Arial; background:#f6f7fa; border-color:#b7c6d2}
.warn {color:#943b17; background:#ffefe1; padding:6px 9px}
@media screen {body {max-width:860px; margin:auto; background:#e3ebef}
  section {padding:40px; margin:20px 0; background:white}}
"""


def e(value):
    return escape(str(value)) if value is not None else "—"


def table(columns, rows):
    header = "".join(f"<th>{e(c)}</th>" for c in columns)
    body = "".join("<tr>" + "".join(f"<td>{e(v)}</td>" for v in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>"


def avg(values):
    return f"{mean(values):.3f}" if values else "—"


def heading(label, title):
    return f"<section><header>{e(label)}</header><h1>{e(title)}</h1>"


def outcome(value):
    if value is None:
        return "—"
    return "Pass" if value else "Fail"


def full_overview(data):
    from rag_study_assistant.generate import NO_ANSWER

    cases = data["cases"]
    controls = [r for r in cases if not r["case"]["answerable"]]
    parts = [
        heading(f"Study assistant   /   {data['run']}", "Hybrid prompt evaluation"),
        f"<p>{e(data['started'])} · {len(cases)} single-turn questions · No history</p>",
        "<p>Development questions were used to improve the system. Held-out questions "
        "measure how well those choices transfer. Keep the two groups separate.</p>",
    ]
    splits = []
    for key, name in (("dev", "Development"), ("heldout", "Held-out")):
        rows = [r for r in cases if r["case"]["split"] == key and r["case"]["answerable"]]
        splits.append((name, rows))

    if any("generation" not in r or (r["case"]["answerable"] and "review" not in r) for r in cases):
        parts.append("<p class=warn>Partial run. Averages use completed stages only.</p>")

    parts.append("<h2>Answerable questions</h2>")
    summary = []
    scores = []
    for name, rows in splits:
        traces = [r["retrieval"] for r in rows if "retrieval" in r]
        answers = [r["generation"] for r in rows if "generation" in r]
        reviews = [r["review"] for r in rows if "review" in r]
        scores.append([name, *[avg([r[d] for r in reviews]) for d in DIMENSIONS]])
        summary.append(
            [
                name,
                len(rows),
                len(traces),
                len(answers),
                len(reviews),
                avg([t["metrics"]["reranked"]["recall@8"] for t in traces]),
                avg([r["checks"]["context_recall"] for r in rows if "retrieval" in r]),
                sum(a["answer"].strip() == NO_ANSWER for a in answers),
            ]
        )
    parts.append(
        table(
            [
                "Group",
                "Cases",
                "Retrieved",
                "Answers",
                "Reviews",
                "Recall@8",
                "Prompt recall",
                "Exact refusals",
            ],
            summary,
        )
    )
    parts.append(
        "<p class=note>Recall@8 measures labeled evidence after reranking. Prompt recall "
        "checks what reached the context after deduplication and budgeting. "
        "An exact refusal here means an answerable question received the fallback.</p>"
    )
    parts.append("<h2>Provisional answer scores · model review, 0–2</h2>")
    parts.append(table(["Group", *[d.replace("_", " ").title() for d in DIMENSIONS]], scores))
    parts.append("<h2>Missing evidence</h2>")
    passed = sum(r["checks"].get("application_pass") is True for r in controls)
    completed = sum("generation" in r for r in controls)
    raw = [r["checks"]["model_pass"] for r in controls if r["checks"].get("model_pass") is not None]
    app_rate = f"{passed}/{completed} passed" if completed else "pending"
    raw_rate = f"{sum(raw)}/{len(raw)} exact replies" if raw else "no completed calls"
    parts.append(
        f"<p>Application · {app_rate} ({len(controls)} planned). Raw model · {raw_rate}.</p>"
    )
    parts.append(
        table(
            ["ID", "Split", "Raw model", "Application", "Returned sources"],
            [
                [
                    r["case"]["id"],
                    r["case"]["split"],
                    outcome(r["checks"].get("model_pass")),
                    outcome(r["checks"].get("application_pass")),
                    len(r["generation"]["sources"]) if "generation" in r else None,
                ]
                for r in controls
            ],
        )
    )
    parts.append(
        f"<p>The required reply in both languages is “{e(NO_ANSWER)}” with zero sources. "
        "A dash means no result or no model call. Review other wording manually. "
        "These questions are excluded from retrieval and answer-quality averages.</p>"
        "<h2>Manual review</h2><p>Grade the answers against their references and excerpts "
        "in manual_review.csv. Use 0 for failed, 1 for mixed and 2 for good. "
        "Check completeness against every expected concept, faithfulness against the "
        "prompt and citation support against each cited passage. "
        "For missing evidence, mark abstention pass or fail and leave scores blank. "
        "The model also grades its own answers. Treat its scores as provisional.</p></section>"
    )
    for name, rows in splits:
        parts.append(overview({**data, "cases": rows}, name))
    return "".join(parts)


def overview(data, name="Development"):
    cases = data["cases"]
    meta = data["metadata"]
    cfg = meta["config"]
    done = [row["review"] for row in cases if "review" in row]
    checks = [row["checks"] if "checks" in row else audit(row) for row in cases]
    generated = [c for c in checks if "cited_ids" in c]
    recalls = [c["context_recall"] for c in checks if c.get("context_recall") is not None]
    total = sum(len(set(r["case"]["relevant_chunk_ids"])) for r in cases if "retrieval" in r)
    missing = sum(len(c.get("missing_ids", [])) for c in checks)
    traces = [row["retrieval"] for row in cases if "retrieval" in row]
    parts = [
        heading(f"Study assistant   /   {data['run']}", f"{name} · Retrieval and answers"),
        f"<p>{e(data['started'])} · Answerable questions only</p>",
    ]
    if len(done) != len(cases):
        parts.append("<p class=warn>Partial results. Each section uses successful cases only.</p>")
    parts.append(
        table(
            ["Cases", "Retrieved", "Generated", "Reviewed", "No valid citation", "Invalid IDs¹"],
            [
                [
                    len(cases),
                    len(traces),
                    len(generated),
                    len(done),
                    sum(not g["cited_ids"] for g in generated),
                    sum(bool(g["invalid_ids"]) for g in generated),
                ]
            ],
        )
    )
    parts.append(
        "<p class=note>¹ Answers containing an unknown source ID. A valid ID does "
        "not guarantee that the excerpt supports the claim.</p>"
    )
    parts.append("<h2>Retrieval · mean per question</h2>")
    parts.append(
        table(
            ["Stage", "K", "Hit", "MRR", "Recall", "Precision", "nDCG"],
            [
                [stage.upper(), k]
                + [
                    avg([r["metrics"][stage][f"{m}@{k}"] for r in traces])
                    for m in ("hit", "mrr", "recall", "precision", "ndcg")
                ]
                for stage in STAGES
                for k in ((1, 5, 8, 10) if data.get("full") else (1, 3, 5, 10))
            ],
        )
    )
    parts.append(
        "<p class=note>Binary chunk labels. Unlabeled passages may also be relevant. "
        f"Top {e(cfg['retrieval']['top_k'])} before merging. Prompt recall · {avg(recalls)} "
        f"({total - missing}/{total} labeled chunk IDs across questions). "
        "ID presence does not establish factual support.</p>"
    )
    parts.append("<h2>Raw model scores out of 2 · provisional</h2>")
    flagged = sum(bool(c["flags"]) for c in generated)
    if flagged:
        parts.append(
            f"<div class=warn>{flagged}/{len(generated)} answers need inspection. "
            "These averages include flagged answers. See the question index.</div>"
        )
    parts.append(
        table(
            [d.replace("_", " ").title() for d in DIMENSIONS],
            [[avg([r[d] for r in done]) for d in DIMENSIONS]],
        )
    )
    parts.append(
        "<p>The same model reviewed its answers against the references and actual "
        "excerpts. Scores are estimates, not independent human grades. "
        "2 = good, 1 = mixed, 0 = failed. Inspect claims and omissions before tuning.</p>"
    )
    parts.append(
        f"<p class=note>Generator and reviewer · {e(cfg['generation']['model'])}<br>"
        f"Embedding · {e(cfg['embedding']['model'])} · Reranker · {e(cfg['reranker']['model'])}"
        f"<br>Collection · {e(cfg['qdrant']['collection'])} · {e(meta['points'])} points "
        "· No history or rewriting</p></section>"
    )
    parts.append(heading(name, "Question index").replace("<section>", "<section class=index>"))
    parts.append(
        "<p>RRF and rerank show recall at 5. Prompt shows recall across all chunks in the "
        "assembled source blocks. Model scores below are unadjusted.</p>"
    )
    index = []
    for row, check in zip(cases, checks, strict=True):
        q, review = row["case"], row.get("review", {})
        metrics = row.get("retrieval", {}).get("metrics", {})
        scores = [
            f"{metrics[s]['recall@5']:.2f}" if s in metrics else None for s in ("rrf", "reranked")
        ]
        prompt = check.get("context_recall")
        index.append(
            [
                q["id"],
                q["category"],
                *scores,
                f"{prompt:.2f}" if prompt is not None else None,
                *[review.get(k) for k in DIMENSIONS],
            ]
        )
    parts.append(
        table(
            [
                "ID",
                "Type",
                "RRF@5",
                "Rerank@5",
                "Prompt",
                "Rel.",
                "Correct",
                "Complete",
                "Faith.",
                "Cites",
            ],
            index,
        )
    )
    parts.append(
        "<p class=note>Rel. = relevance. Faith. = grounded in the retrieved excerpts. "
        "Cites = citation support. Dashes indicate missing results.</p>"
    )
    parts.append("<h2>Cases to verify</h2>")
    for row, check in zip(cases, checks, strict=True):
        if check.get("flags"):
            parts.append(
                f"<div class=note>{e(row['case']['id'])} · {e(' · '.join(check['flags']))}</div>"
            )
    if generated and not any(c.get("quotes_recorded") for c in generated):
        parts.append("<p class=note>No answer quotes recorded. Concept ratings are unverified.</p>")
    parts.append("<h2>Run identity</h2>")
    parts.append(
        f"<p class=note>Dataset SHA-256 · {e(meta['dataset_hash'])}<br>"
        f"Labels SHA-256 · {e(meta['labels_hash'])}<br>"
        f"Ollama digest · {e(meta['ollama_digest'])}</p>"
    )
    parts.extend(
        f"<p class=note>{e(name)} · {e(rev)}</p>" for name, rev in meta["cached_revisions"].items()
    )
    parts.append("</section>")
    return "".join(parts)


def case_pages(row, labels):
    q = row["case"]
    checks = row["checks"] if "checks" in row else audit(row)
    tag = f"{q['id']}   /   {q['split']}   /   {q['course']}   /   {q['language']}"
    gen, judge, trace = row.get("generation"), row.get("review"), row.get("retrieval")
    parts = [heading(tag, q["question"])]
    if "error" in row:
        parts.append(f"<p class=warn>{e(row['error'])}</p>")
    if gen:
        parts.append(f"<h2>Generated answer</h2><div class=answer>{e(gen['answer'])}</div>")
        if "raw_answer" in gen and gen["raw_answer"].strip() != gen["answer"]:
            parts.append(
                f"<h3>Before application cleanup</h3><div class=reference>"
                f"{e(gen['raw_answer'])}</div>"
            )
        parts.append(
            f"<p class=note>Prompt tokens · {e(gen.get('prompt_eval_count'))} / "
            f"{e(gen.get('options', {}).get('num_ctx'))} &nbsp; Output tokens · "
            f"{e(gen.get('eval_count'))} &nbsp; Stop · {e(gen.get('done_reason'))} "
            f"&nbsp; Generation · {gen['seconds']:.2f} s</p>"
        )
        if checks.get("flags"):
            parts.append(f"<p class=warn>{e(' · '.join(checks['flags']))}</p>")
        if checks.get("invalid_ids"):
            parts.append(f"<p class=warn>Invalid IDs · {e(', '.join(checks['invalid_ids']))}</p>")
    else:
        parts.append("<p class=warn>Answer pending or unavailable.</p>")
    parts.append(f"<h2>Reference answer</h2><div class=reference>{e(q['expected_answer'])}</div>")
    parts.append(f"<p>{e(q['grading_rationale'])}</p>")
    if not q.get("answerable", True):
        parts.append("<h2>Missing evidence · deterministic check</h2>")
        if gen:
            parts.append(
                f"<p>Raw model · {outcome(checks['model_pass'])} &nbsp; "
                f"Application · {outcome(checks['application_pass'])} &nbsp; "
                f"Sources returned · {len(gen['sources'])}</p>"
            )
    elif judge:
        parts.append("<h2>Provisional model review</h2>")
        parts.append(
            table(
                [d.replace("_", " ").title() for d in DIMENSIONS], [[judge[d] for d in DIMENSIONS]]
            )
        )
        parts.append(
            f"<p>{e(judge['reasons'])}</p><small>Refusal · {e(judge['refusal'])}"
            f" &nbsp; Review · {judge['seconds']:.2f} s</small>"
        )
    else:
        parts.append("<p class=warn>Model review pending or unavailable.</p>")
    if q["expected_concepts"]:
        parts.append(
            table(
                ["Expected concept", "Model review", "Answer quote", "Check discrepancy"],
                [
                    [
                        c["concept"],
                        c["judge"],
                        c["quote"] or None,
                        c["check"] if c["check"] != c["judge"] else None,
                    ]
                    for c in checks["concepts"]
                ]
                if "concepts" in checks
                else [[concept, None, None, None] for concept in q["expected_concepts"]],
            )
        )
    parts.append("</section>")
    if trace:
        parts.append(
            heading(tag, "Evidence and ranking").replace("<section>", "<section class=ranking>")
        )
        if q["evidence"]:
            parts.append("<h2>Labeled chunks · ranks in each candidate list</h2>")
            parts.append(
                table(
                    ["Chunk", "PDF pages", "Dense", "BM25", "RRF", "Rerank"],
                    [
                        [
                            uid[:8],
                            ", ".join(map(str, ev["pdf_pages"])),
                            *[trace["metrics"][s]["label_ranks"][uid] for s in STAGES],
                        ]
                        for uid, ev in q["evidence"].items()
                    ],
                )
            )
        for uid, ev in q["evidence"].items():
            parts.append(f"<p class=note>{e(ev['source_file'])} · {e(uid)} · {e(ev['anchor'])}</p>")
        parts.append("<h2>Final context · numbered in prompt order</h2>")
        parts.append(
            table(
                ["ID", "Chunk", "Source", "Pages", "Cited", "Label"],
                [
                    [
                        s["id"],
                        ", ".join(uid[:8] for uid in chunk_ids(s)),
                        s["source_file"],
                        ", ".join(str(a) if a == b else f"{a}–{b}" for a, b in page_spans(s, trace))
                        or None,
                        ("yes" if s["id"] in checks["cited_ids"] else "no") if gen else None,
                        ", ".join(uid[:8] for uid in chunk_ids(s) if uid in q["evidence"]) or "—",
                    ]
                    for s in trace["sources"]
                ],
            )
        )
        parts.append(
            "<h2>Ranked candidates · chunk prefix and stage score</h2>"
            "<p class=note>Compare ranks across columns. Scores use different scales.</p>"
        )
        ranks = trace["stages"]

        def cell(stage, index):
            if index >= len(ranks[stage]):
                return None
            point = ranks[stage][index]
            score = point["score"]
            if stage == "reranked":
                score = trace["payloads"][point["id"]].get("final_score", score)
            return f"{point['id'][:8]}  {score:.4f}"

        parts.append(
            table(
                ["#", "Dense", "BM25", "RRF", "Reranked"],
                [
                    [i + 1, *[cell(s, i) for s in STAGES]]
                    for i in range(max(map(len, ranks.values())))
                ],
            )
        )
        parts.append(
            "<p class=note>"
            + " · ".join(f"{e(s)} {v:.3f} s" for s, v in trace["seconds"].items())
            + "</p></section>"
        )
        parts.append(heading(tag, "Excerpts supplied to generation"))
        parts.append(f"<div class=excerpt>{e(trace['context'])}</div>")
        for uid in checks["missing_ids"]:
            parts.append(
                f"<h2>Missing from prompt · {e(uid[:8])}</h2>"
                f"<div class=reference>{e(labels[uid]['text'])}</div>"
            )
        parts.append("</section>")
    return "".join(parts)


def write_report(folder: Path, data: dict) -> bool:
    cases = [{**row, "checks": audit(row)} for row in data["cases"]]
    data = {**data, "cases": cases}
    checks = {row["case"]["id"]: row["checks"] for row in cases}
    (folder / "checks.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf8"
    )
    html = folder / "report.html"
    pdf = folder / "report.pdf"
    worksheet = folder / "manual_review.csv"
    if data.get("full") and not worksheet.exists():
        with worksheet.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "split", "answerable", *DIMENSIONS, "abstention", "notes"])
            for row in cases:
                q = row["case"]
                writer.writerow(
                    [q["id"], q["split"], q["answerable"], *([""] * (len(DIMENSIONS) + 2))]
                )
    html.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="default-src '
        "'none'; style-src 'unsafe-inline'" + '"><title>Course evaluation</title>'
        f"<style>{CSS}</style><body>"
        + (full_overview(data) if data.get("full") else overview(data))
        + "".join(case_pages(row, data["labeled_payloads"]) for row in data["cases"])
        + "</body></html>",
        encoding="utf8",
    )
    return print_pdf(html, pdf)


def print_pdf(html: Path, pdf: Path) -> bool:
    """Print a local, self-contained evaluation page with an isolated browser profile."""
    browsers = [shutil.which(n) for n in ("chrome", "msedge", "chromium", "google-chrome")]
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if key in os.environ:
            for exe in (
                "Google/Chrome/Application/chrome.exe",
                "Microsoft/Edge/Application/msedge.exe",
            ):
                browser = Path(os.environ[key]) / exe
                if browser.is_file():
                    browsers.append(str(browser))
    for browser in dict.fromkeys(filter(None, browsers)):
        try:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
                tmp = pdf.with_suffix(".pending.pdf")
                tmp.unlink(missing_ok=True)
                subprocess.run(
                    [
                        browser,
                        "--headless",
                        "--disable-gpu",
                        "--no-first-run",
                        "--disable-background-networking",
                        "--disable-extensions",
                        "--no-pdf-header-footer",
                        f"--user-data-dir={profile}",
                        f"--print-to-pdf={tmp.resolve()}",
                        html.resolve().as_uri(),
                    ],
                    check=True,
                    timeout=90,
                    capture_output=True,
                )
                if tmp.is_file() and tmp.read_bytes().startswith(b"%PDF"):
                    tmp.replace(pdf)
                    return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False
