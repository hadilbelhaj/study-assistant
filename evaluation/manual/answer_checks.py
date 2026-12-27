"""Auditable checks shared by live and historical reports. No service calls."""

import re

GROUP = re.compile(r"\[(S[0-9]+(?:\s*,\s*S[0-9]+)*)\]")
CODE = re.compile(r"\x60\x60\x60.*?\x60\x60\x60|\x60[^\x60\n]*\x60", re.DOTALL)
PAGE_REF = re.compile(r"\[(S[0-9]+)\]\s*,?\s*(?:p{1,2}\.|pages?)\s*(\d+)(?:\s*[-–]\s*(\d+))?", re.I)


def page_mismatches(text: str, sources: list[dict], spans: dict | None = None) -> list[str]:
    """Flag explicit page numbers immediately following a single citation."""
    by_id = {s["id"]: s for s in sources}
    mismatches = []
    for match in PAGE_REF.finditer(CODE.sub(" ", text)):
        sid, start, end = match.groups()
        source = by_id.get(sid)
        if not source or source.get("page_start") is None or source.get("page_end") is None:
            continue
        ranges = (spans or {}).get(sid) or [(source["page_start"], source["page_end"])]
        if not any(lo <= int(start) <= int(end or start) <= hi for lo, hi in ranges):
            mismatches.append(match.group())
    return mismatches


def chunk_ids(source: dict) -> list[str]:
    """Old runs stored one UUID. New runs cite a block of one or more chunks."""
    return source.get("chunk_ids") or [source["chunk_id"]]


def page_spans(source: dict, trace: dict) -> list[tuple[int, int]]:
    """Preserve gaps between chunks that share one citation."""
    payloads = trace.get("payloads", {})
    chunks = [payloads.get(uid, {}) for uid in chunk_ids(source)]
    if not chunks or any(c.get("page_start") is None for c in chunks):
        chunks = [source] if source.get("page_start") is not None else []
    spans = []
    for c in sorted(chunks, key=lambda item: item["page_start"]):
        start, end = c["page_start"], c.get("page_end") or c["page_start"]
        if spans and start <= spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], max(spans[-1][1], end))
        else:
            spans.append((start, end))
    return spans


def citation_ids(text: str, sources: list[dict]) -> dict:
    groups = GROUP.findall(CODE.sub(" ", text))
    ids = {item.strip() for group in groups for item in group.split(",")}
    available = {s["id"] for s in sources}
    return {"cited_ids": sorted(ids & available), "invalid_ids": sorted(ids - available)}


def language_hint(text: str) -> str:
    prose = GROUP.sub(" ", CODE.sub(" ", text))
    if len(prose.split()) < 5:
        return "unknown"
    try:
        from rag_study_assistant.language import detect_language

        return detect_language(prose)
    except (ImportError, ValueError):
        return "unknown"


def concept_checks(q: dict, answer: str, review: dict) -> list[dict]:
    """Keep model judgments separate from extractive evidence and literal name checks."""
    results = []
    quotes = review.get("answer_quotes")
    statuses = review.get("concepts", [])
    for i, concept in enumerate(q["expected_concepts"]):
        verdict = statuses[i] if i < len(statuses) else None
        quote = quotes[i] if quotes else None
        label = verdict
        # A single identifier in an enumeration is a literal name, not a paraphrase.
        literal = q["category"] == "enumeration" and concept.isidentifier()
        if literal and not re.search(rf"(?<!\w){re.escape(concept)}(?!\w)", answer):
            label = "name absent"
        elif quotes is not None and verdict in ("partial", "covered"):
            if not quote.strip() or quote not in answer:
                label = "unverified quote"
            elif literal and not re.search(rf"(?<!\w){re.escape(concept)}(?!\w)", quote):
                label = "unverified quote"
        elif verdict == "missing" and quote:
            label = "conflicting quote"
        results.append({"concept": concept, "judge": verdict, "check": label, "quote": quote})
    return results


def audit(row: dict) -> dict:
    q = row["case"]
    trace = row.get("retrieval")
    if trace is None:
        return {}
    present = {uid for s in trace["sources"] for uid in chunk_ids(s)}
    labels = set(q["relevant_chunk_ids"])
    result = {
        "missing_ids": sorted(labels - present),
        "context_recall": len(labels & present) / len(labels) if labels else None,
    }
    if "generation" not in row:
        return result
    gen = row["generation"]
    text = gen["answer"]
    result.update(citation_ids(text, trace["sources"]))
    flags = []
    result["flags"] = flags
    if not text.strip():
        flags.append("Empty answer")
    if gen.get("done_reason") == "length":
        flags.append("Generation reached output limit")
    if "sources" in gen and {s["id"] for s in gen["sources"]} != set(result["cited_ids"]):
        flags.append("Returned sources differ from bracketed citations")
    if not q.get("answerable", True):
        from rag_study_assistant.generate import NO_ANSWER

        raw = gen.get("raw_answer")
        result["application_pass"] = text.strip() == NO_ANSWER and gen["sources"] == []
        result["model_pass"] = raw.strip() == NO_ANSWER if raw is not None else None
        if not result["application_pass"]:
            flags.append("Expected only the exact fallback and zero sources")
        if raw is None:
            flags.append("No model call. Inspect retrieval and the context budget")
        elif not result["model_pass"]:
            flags.append("Raw model response differs from the exact fallback")
        return result

    spans = {s["id"]: page_spans(s, trace) for s in trace["sources"]}
    result["page_mismatches"] = page_mismatches(text, trace["sources"], spans)
    for sid, intervals in spans.items():
        if len(intervals) > 1 and sid in result["cited_ids"]:
            flags.append(f"{sid} combines nonconsecutive pages")
    hint = language_hint(text)
    result["language_hint"] = hint
    concepts = concept_checks(q, text, row.get("review", {}))
    result["concepts"] = concepts
    result["quotes_recorded"] = "answer_quotes" in row.get("review", {})
    if hint != "unknown" and hint != q["language"]:
        flags.append(f"Check language ({hint} detected, {q['language']} expected)")
    if result["invalid_ids"] or not result["cited_ids"]:
        flags.append("Check bracketed citations")
    if result["page_mismatches"]:
        flags.append("Page outside cited range · " + ", ".join(result["page_mismatches"]))
    review = row.get("review", {})
    if review.get("refusal") == "full" and (
        review.get("completeness", 0) > 0 or "covered" in review.get("concepts", [])
    ):
        flags.append("Full refusal conflicts with credited content")
    if any(c["check"] != c["judge"] for c in concepts):
        flags.append("Check concept evidence")
    if review.get("completeness") == 2 and any(c["check"] != "covered" for c in concepts):
        flags.append("Full completeness score conflicts with checklist")
    return result
