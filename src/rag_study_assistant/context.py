"""Select by relevance, then assemble cited passages in document order."""

from math import ceil
from typing import Any

CHARS_PER_TOKEN = 3


def _document(c: dict) -> str:
    return c.get("source_file") or c.get("lecture") or ""


def _order(c: dict) -> tuple:
    index = c.get("chunk_index")
    return _document(c), index if index is not None else (c.get("page_start") or 0)


def _adjacent(a: dict, b: dict) -> bool:
    if not _document(a) or _document(a) != _document(b):
        return False
    if any(a.get(k) != b.get(k) for k in ("course", "document_id", "study_year", "semester")):
        return False
    if a.get("chunk_index") is not None and b.get("chunk_index") is not None:
        return b["chunk_index"] == a["chunk_index"] + 1
    if not a.get("section") or a["section"] != b.get("section"):
        return False
    left, right = a.get("page_start"), b.get("page_start")
    return (
        left is not None
        and right is not None
        and right <= (a.get("page_end") or left) + 1
        and left <= (b.get("page_end") or right) + 1
    )


def _render(group: list[dict], label: str) -> tuple[str, dict]:
    first = group[0]
    ids = [str(c["id"]) for c in group]
    sections = list(dict.fromkeys(c["section"] for c in group if c.get("section")))
    section = " / ".join(sections) or None
    starts = [c["page_start"] for c in group if c.get("page_start") is not None]
    ends = [c.get("page_end") or c.get("page_start") for c in group]
    start = min(starts, default=None)
    end = max((v for v in ends if v is not None), default=None)
    pages = "?" if start is None else str(start) if start == end else f"{start}-{end}"
    header = " › ".join(
        [
            first.get("course") or "?",
            first.get("lecture") or _document(first),
            section or "?",
            f"p. {pages}",
        ]
    )
    text = "\n\n".join(c["text"].strip() for c in group)
    source = {
        "id": label,
        "chunk_id": ids[0],
        "chunk_ids": ids,
        "course": first.get("course"),
        "lecture": first.get("lecture"),
        "section": section,
        "source_file": first.get("source_file"),
        "page_start": start,
        "page_end": first.get("page_end") if len(group) == 1 else end,
    }
    return f"[{label}] {' '.join(header.split())}\n{text}", source


def build_context(chunks: list[dict], max_tokens: int = 5000) -> dict[str, Any]:
    """Budget unique chunks in incoming rank order. Dropped counts over-budget chunks."""
    seen = set()
    selected = []
    remaining = max_tokens
    dropped = 0
    for chunk in chunks:
        uid = str(chunk["id"])
        if uid in seen:
            continue
        seen.add(uid)
        # Estimate the actual header too. Ollama's tokenizer is not exposed here.
        rendered, _ = _render([chunk], f"S{len(selected) + 1}")
        cost = ceil((len(rendered) + 2) / CHARS_PER_TOKEN)
        if cost > remaining:
            dropped += 1
            continue
        remaining -= cost
        selected.append(chunk)

    groups: list[list[dict]] = []
    for chunk in sorted(selected, key=_order):
        if groups and _adjacent(groups[-1][-1], chunk):
            groups[-1].append(chunk)
        else:
            groups.append([chunk])

    blocks = [_render(group, f"S{i}") for i, group in enumerate(groups, 1)]
    context = "\n\n".join(text for text, _ in blocks)
    return {
        "context": context,
        "sources": [s for _, s in blocks],
        "estimated_tokens": ceil(len(context) / CHARS_PER_TOKEN),
        "dropped": dropped,
    }
