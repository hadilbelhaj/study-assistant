"""Read-only, local owner review of ratings on unexpired answers."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from html import escape
from pathlib import Path


def review_rows(path: Path) -> list[sqlite3.Row]:
    """Pair each rated version with its original question, including after regeneration."""
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(
            """
            SELECT f.rating, f.comment, f.created_at, m.content AS answer, m.sources_json,
                (SELECT q.content FROM messages q
                 WHERE q.conversation_id=m.conversation_id AND q.id<m.id AND q.role='user'
                 ORDER BY q.id DESC LIMIT 1) AS question,
                (SELECT n.role FROM messages n
                 WHERE n.conversation_id=m.conversation_id AND n.id>m.id
                 ORDER BY n.id LIMIT 1) IS 'assistant' AS replaced
            FROM feedback f
            JOIN messages m ON m.id=f.message_id
            JOIN conversations c ON c.id=m.conversation_id
            WHERE c.expires_at>unixepoch() AND m.role='assistant'
            ORDER BY f.created_at DESC, m.id DESC
            """
        ).fetchall()


def _source(source: dict) -> str:
    start, end = source.get("page_start"), source.get("page_end")
    pages = f"p. {start}" if start is not None else ""
    if pages and end and end != start:
        pages += f"–{end}"
    chunks = source.get("chunk_ids") or [source.get("chunk_id")]
    fields = [source.get(name) for name in ("id", "course", "lecture", "source_file")]
    fields.extend([pages, ", ".join(filter(None, chunks))])
    return "<li>" + escape(" · ".join(filter(None, fields))) + "</li>"


def _entry(row: sqlite3.Row) -> str:
    label = "Helpful" if row["rating"] == 1 else "Not helpful"
    kind = "positive" if row["rating"] == 1 else "negative"
    date = datetime.fromtimestamp(row["created_at"], UTC).strftime("%Y-%m-%d %H:%M UTC")
    version = " · Earlier answer" if row["replaced"] else ""
    sources = "".join(_source(item) for item in json.loads(row["sources_json"]))
    return f"""
    <article class="{kind}">
      <header><strong>{label}</strong> · {date}{version}</header>
      <h2>{escape(row["question"] or "Question unavailable")}</h2>
      <p>{escape(row["comment"] or "No comment")}</p>
      <details><summary>Review answer and sources</summary>
        <p>{escape(row["answer"])}</p>
        <ul>{sources or "<li>No citations</li>"}</ul>
      </details>
    </article>"""


def report(rows: list[sqlite3.Row]) -> str:
    positive = sum(r["rating"] == 1 for r in rows)
    negative = len(rows) - positive
    snapshot = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    entries = "".join(_entry(row) for row in rows) or "<p>No feedback yet.</p>"
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Study Assistant feedback</title>
<style>
body {{background:#171821;color:#f3f4ff;font:16px/1.5 system-ui;max-width:850px;
       margin:4vh auto;padding:0 18px;overflow-wrap:anywhere}}
h1 {{margin-bottom:0}} h2 {{font-size:19px}} header,small,li {{color:#bbbed4}}
article {{padding:20px;margin:16px 0;background:#242633;border-radius:16px}}
p {{white-space:pre-wrap}} summary,label {{cursor:pointer;color:#c0c6ff}}
.positive strong {{color:#85e2bf}} .negative strong {{color:#ffa79c}}
label {{display:inline-block;margin:6px 8px 0 0;padding:9px;background:#303240;border-radius:9px}}
label:has(:checked) {{background:#525ace;color:white}}
body:has(#positive:checked) .negative,body:has(#negative:checked) .positive {{display:none}}
</style>
<body><small>STUDY ASSISTANT · PRIVATE REVIEW</small><h1>Answer feedback</h1>
<p>Snapshot from {snapshot}. Regenerate the report to see recent changes.</p>
<label><input type="radio" name="filter" checked> All ({len(rows)})</label>
<label><input id="negative" type="radio" name="filter"> Not helpful ({negative})</label>
<label><input id="positive" type="radio" name="filter"> Helpful ({positive})</label>
{entries}</body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", action="store_true", help="Print a private HTML snapshot.")
    args = parser.parse_args()
    rows = review_rows(Path(os.getenv("APP_DATABASE_PATH", "data/app/study.sqlite3")))
    if args.html:
        # Preserve accents through both Windows PowerShell 5.1 and PowerShell 7 pipes.
        print(report(rows).encode("ascii", "xmlcharrefreplace").decode())
    else:
        positive = sum(row["rating"] == 1 for row in rows)
        print(f"{len(rows)} ratings | {positive} helpful | {len(rows) - positive} not helpful")


if __name__ == "__main__":
    main()
