"""Offline checks for the public labels and, when present, the private course files."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest

from evaluation.manual import evaluate_abstention
from evaluation.manual.evaluate_retrieval import load_questions
from rag_study_assistant.schemas import EvaluationExample

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "evaluation/manual/questions.json"
CASES = json.loads(DATASET.read_text(encoding="utf-8"))


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum())


def test_question_quality_and_coverage():
    assert len(CASES) == 52
    assert len({q["id"] for q in CASES}) == len(CASES)
    assert len({normalize(q["question"]) for q in CASES}) == len(CASES)
    for q in CASES:
        example = EvaluationExample.model_validate(q)
        assert re.fullmatch(r"q\d{3}", example.id)
        assert "[cite:" not in example.question.lower()
        assert q["language"] in {"fr", "en"}
        assert q["split"] in {"dev", "heldout"}
        assert q["metadata_filter"] is None
        assert q["expected_answer"].strip()
        assert q["grading_rationale"].strip()
        assert bool(q["expected_concepts"]) == example.answerable
        assert bool(q.get("absent_terms")) != example.answerable
        assert len(set(example.relevant_chunk_ids)) == len(example.relevant_chunk_ids)
        assert set(example.relevant_chunk_ids) == set(q["evidence"])
        for uid, evidence in q["evidence"].items():
            assert str(UUID(uid)) == uid
            assert evidence["source_file"].endswith(".pdf")
            assert evidence["anchor"].strip()
            assert evidence["pdf_pages"]
            for page in evidence["pdf_pages"]:
                assert 1 <= evidence["page_start"] <= page <= evidence["page_end"]


def test_retrieval_split_excludes_abstentions_and_holds_back_unseen_labels():
    dev = load_questions(DATASET)
    heldout = load_questions(DATASET, "heldout")
    assert (len(dev), len(heldout)) == (19, 30)
    assert {q["id"] for q in CASES if not q["answerable"]} == {"q035", "q036", "q037"}
    assert all(q["split"] == "dev" for q in dev)
    assert all(q["split"] == "heldout" for q in heldout)
    assert all(q["answerable"] for q in dev + heldout)
    assert not {i for q in dev for i in q["evidence"]} & {i for q in heldout for i in q["evidence"]}


def test_abstention_requires_only_the_fallback_and_no_sources(monkeypatch, capsys):
    controls = [q for q in CASES if not q["answerable"]]
    replies = iter([
        {"answer": evaluate_abstention.NO_ANSWER, "sources": []},
        {"answer": evaluate_abstention.NO_ANSWER, "sources": [{"id": "S1"}]},
        {"answer": evaluate_abstention.NO_ANSWER + " A guess.", "sources": []},
    ])
    calls = []

    def ask(question, *, metadata_filter):
        calls.append((question, metadata_filter))
        return next(replies)

    monkeypatch.setattr(evaluate_abstention, "rag_query", ask)
    evaluate_abstention.main()
    assert calls == [(q["question"], q["metadata_filter"]) for q in controls]
    assert "Exact fallback with no sources: 1/3" in capsys.readouterr().out


def test_labels_against_local_corpus():
    files = list((ROOT / "data/processed").rglob("*.jsonl"))
    if not files:
        pytest.skip("Local course chunks are not distributed with the repository")
    chunks = {}
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            assert row["id"] not in chunks
            chunks[row["id"]] = row

    raw = ROOT / "data/raw"
    pdfs = {}
    if any(raw.rglob("*.pdf")):
        for path in raw.rglob("*.pdf"):
            pdfs[hashlib.sha256(path.read_bytes()).hexdigest()] = path.name

    texts = [normalize(row["text"]) for row in chunks.values()]
    for q in CASES:
        for term in q.get("absent_terms", []):
            assert not any(normalize(term) in text for text in texts), (q["id"], term)
        for uid, evidence in q["evidence"].items():
            row = chunks[uid]
            identity = f"{row['document_id']}|{row['chunk_index']}|{row['text']}"
            assert str(uuid5(NAMESPACE_URL, identity)) == uid
            if pdfs:
                assert pdfs[row["document_id"]] == row["source_file"]
            for field in ("course", "study_year", "semester"):
                assert row[field] == q[field]
            for field in ("source_file", "page_start", "page_end"):
                assert row[field] == evidence[field]
            assert normalize(evidence["anchor"]) in normalize(row["text"]), (q["id"], uid)
