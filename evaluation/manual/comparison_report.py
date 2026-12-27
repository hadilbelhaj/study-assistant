"""Printable blind review worksheet, frozen evidence and a separate answer key."""

from pathlib import Path

from evaluation.manual.answer_report import CSS, e, heading, print_pdf, table

STYLES = (
    CSS
    + """
h1 {font-size:18pt; margin-bottom:9px}
h2 {font-size:11pt; margin-top:10px}
a {color:#00675c; text-decoration:none}
.answer {font-size:10pt; line-height:1.34; background:#eff4f8; border-color:#335777}
.reference {font-size:9.5pt; background:#e6f6f0; border-color:#00796c}
.mark {padding:7px 10px; margin-top:10px; border:1px solid #8da2b6; break-inside:avoid}
.mark b {color:#00675c}
.sheet td {height:9mm}
.sheet th:first-child {width:10%}
.sheet th:nth-child(2) {width:25%}
.sheet th:nth-child(3) {width:15%}
.key td {padding:3px 5px}
.key p,.key .excerpt {font-size:9pt}
.excerpt {white-space:pre-wrap; font-size:9pt; margin:8px 0}
"""
)


def worksheet(data: dict) -> str:
    frozen = data["inputs"]
    parts = [
        heading("Manual review   /   19 pairs", "Which answer would you give a student?"),
        f"<p>{e(data['run'])} · {e(frozen['model'])} · {e(data['started'][:10])}</p>",
        "<p>Both answers use the same course excerpts. A and B change places across questions. "
        "Read each pair, compare it with the reference, then verify disputed claims in the "
        "evidence appendix. The last pages reveal the prompts and answer key.</p>",
        "<p><b>Choose A, B, Tie or Neither.</b> Prefer correct, complete answers in the "
        "requested language. Check that citations support each claim. Record the most important "
        "error or omission. Use a PDF annotation tool or print the sheet.</p>",
        "<div class=sheet>",
        table(
            ["ID", "Course", "Choice", "Reason or disputed claim"],
            [[item["case"]["id"], item["case"]["course"], "", ""] for item in frozen["cases"]],
        ),
        "</div><p class=note>19 answerable development questions · 38 fresh responses · "
        "No model grades. Keep the course excerpts in this report private.</p></section>",
    ]
    return "".join(parts)


def pair_page(item: dict, pair: dict, index: int) -> str:
    q = item["case"]
    uid = e(q["id"])
    tag = f"{index:02} / 19   ·   {q['id']}   ·   {q['course']}   ·   {q['language']}"
    parts = [heading(tag, q["question"]).replace("<section>", f'<section id="pair-{uid}">')]
    for slot in ("A", "B"):
        result = pair["outputs"][slot]
        parts.append(f"<h2>Answer {slot}</h2><div class=answer>{e(result['answer'])}</div>")
        if result.get("done_reason") == "length":
            parts.append("<p class=warn>Output limit reached.</p>")
    parts.extend(
        [
            "<h2>Course reference</h2>",
            f"<div class=reference>{e(q['expected_answer'])}</div>",
            f"<p class=note>{e(q['grading_rationale'])}</p>",
            f'<a href="#evidence-{uid}">Verify excerpts and pages for {uid} →</a>',
            "<div class=mark><b>Choice</b> &nbsp; A &nbsp; / &nbsp; B &nbsp; / &nbsp; Tie &nbsp; "
            "/ &nbsp; Neither &nbsp; &nbsp; <b>Reason</b> _________________________________</div>",
            "</section>",
        ]
    )
    return "".join(parts)


def evidence_page(item: dict) -> str:
    q = item["case"]
    uid = e(q["id"])
    parts = [
        heading(f"Shared evidence   /   {q['id']}", q["question"]).replace(
            "<section>", f'<section id="evidence-{uid}">'
        ),
        f'<a href="#pair-{uid}">← Return to pair {uid}</a>',
        "<h2>Expected concepts</h2>",
        f"<p>{e(' · '.join(q['expected_concepts']))}</p>",
        "<h2>Reference pages in the original PDFs</h2>",
    ]
    for ev in q["evidence"].values():
        pages = ", ".join(map(str, ev["pdf_pages"]))
        parts.append(f"<div class=note>{e(ev['source_file'])} · p. {e(pages)}</div>")
    parts.append("<h2>Excerpts supplied to both prompts</h2>")
    parts.append(f"<div class=excerpt>{e(item['context'])}</div></section>")
    return "".join(parts)


def reveal(data: dict) -> str:
    frozen = data["inputs"]
    rows = []
    for item, pair in zip(frozen["cases"], data["pairs"], strict=True):
        outputs = pair["outputs"]
        rows.append(
            [
                item["case"]["id"],
                pair["A"],
                pair["B"],
                *[outputs[s].get("eval_count") for s in ("A", "B")],
                *[f"{outputs[s]['seconds']:.1f}" for s in ("A", "B")],
            ]
        )
    parts = [
        heading("Reveal   /   after manual review", "Answer key"),
        "<p>Match your selections to the prompts below. Compare wins, ties and cases where "
        "both answers failed. Review factual regressions before choosing a prompt.</p>",
        "<div class=key>",
        table(["ID", "Answer A", "Answer B", "Tokens A", "Tokens B", "Sec A", "Sec B"], rows),
        "<p>Tokens count generated output. Elapsed time can include model loading. "
        "Responses are raw Ollama text before application cleanup. The refined prompt "
        "uses the dataset language, so this comparison assumes correct language selection.</p>",
        f"<p>Model · {e(frozen['model'])}<br>Digest · {e(frozen['ollama_digest'])}<br>"
        f"Saved contexts · {e(frozen['source'])} · {e(frozen['source_started'])}<br>"
        f"Input SHA-256 · {e(data['input_hash'])}</p></div></section>",
    ]
    for name, prompt in frozen["prompts"].items():
        parts.append(heading("Prompt templates", name.title()))
        for field in ("system", "user"):
            parts.append(f"<h2>{field.title()}</h2><div class=excerpt>{e(prompt[field])}</div>")
        parts.append("</section>")
    return "".join(parts)


def write_comparison(folder: Path, data: dict) -> Path | None:
    html = folder / "comparison.html"
    pdf = folder / "comparison.pdf"
    # Never replace a PDF someone may already have annotated.
    number = 1
    while pdf.exists():
        number += 1
        pdf = folder / f"comparison-{number}.pdf"
    cases = data["inputs"]["cases"]
    pairs = zip(cases, data["pairs"], strict=True)
    html.write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="default-src '
        "'none'; style-src 'unsafe-inline'" + '"><title>Prompt comparison</title>'
        f"<style>{STYLES}</style><body>"
        + worksheet(data)
        + "".join(pair_page(item, pair, i) for i, (item, pair) in enumerate(pairs, 1))
        + "".join(evidence_page(item) for item in cases)
        + reveal(data)
        + "</body></html>",
        encoding="utf8",
    )
    return pdf if print_pdf(html, pdf) else None
