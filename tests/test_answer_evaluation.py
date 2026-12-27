"""End-to-end offline checks. No model or service is needed."""

import json
import sys
from types import SimpleNamespace

import pytest

from evaluation.manual import answer_checks, answer_report
from evaluation.manual import evaluate_answers as bench


def test_metrics_at_cutoff():
    scores = bench.metrics([{"id": "other"}, {"id": "b"}], {"a", "b"})
    assert scores["label_ranks"] == {"a": None, "b": 2}
    assert scores["mrr@1"] == 0
    assert scores["mrr@5"] == scores["recall@5"] == 0.5
    assert scores["precision@5"] == 0.2
    assert scores["ndcg@5"] == pytest.approx(0.386853, abs=0.00001)


def test_merged_and_legacy_prompt_recall():
    row = {
        "case": {"relevant_chunk_ids": ["a", "b", "c"]},
        "retrieval": {
            "sources": [
                {"chunk_id": "x", "chunk_ids": ["x", "a", "b"]},
                {"chunk_id": "a"},
            ]
        },
    }
    assert answer_checks.audit(row) == {"missing_ids": ["c"], "context_recall": 2 / 3}
    row["retrieval"]["sources"].append({"chunk_id": "c"})
    assert answer_checks.audit(row)["context_recall"] == 1


def test_citation_syntax_and_page_bounds():
    sources = [{"id": "S1", "page_start": 14, "page_end": 17}, {"id": "S2"}]
    text = "S0, S3 [S1, S2][S9] `[S7]` ```\n[S6]\n``` [S1] p. 86–87 [S1] p. 16"
    assert answer_checks.citation_ids(text, sources) == {
        "cited_ids": ["S1", "S2"],
        "invalid_ids": ["S9"],
    }
    assert answer_checks.page_mismatches(text, sources) == ["[S1] p. 86–87"]


def test_review_evidence_and_language(monkeypatch):
    monkeypatch.setattr(answer_checks, "language_hint", lambda text: "fr")
    row = {
        "case": {
            "category": "enumeration",
            "language": "en",
            "relevant_chunk_ids": ["a"],
            "expected_concepts": ["Stack", "HashMap", "a phrase"],
        },
        "retrieval": {"sources": [{"id": "S1", "chunk_id": "a"}]},
        "generation": {"answer": "Stacked HashMap [S1]", "done_reason": "length"},
        "review": {
            "completeness": 2,
            "concepts": ["covered"] * 3,
            "answer_quotes": ["Stack", "HashMap", "invented"],
        },
    }
    checks = answer_checks.audit(row)
    assert [v["check"] for v in checks["concepts"]] == [
        "name absent",
        "covered",
        "unverified quote",
    ]
    assert any("Full completeness" in flag for flag in checks["flags"])
    assert any("language" in flag for flag in checks["flags"])
    assert any("limit" in flag for flag in checks["flags"])
    del row["review"]["answer_quotes"]
    row["review"]["refusal"] = "full"
    assert any("refusal" in flag for flag in answer_checks.audit(row)["flags"])
    assert answer_checks.audit(row)["concepts"][0]["check"] == "name absent"


def test_corpus_membership_fingerprint():
    def fingerprint(last):
        def scroll(collection, **kw):
            assert not kw["with_payload"] and not kw["with_vectors"]
            if kw["offset"] is None:
                return [SimpleNamespace(id="a")], 0
            return [SimpleNamespace(id=last)], None

        return bench.corpus_hash(SimpleNamespace(scroll=scroll), "course_chunks")

    assert fingerprint("b") != fingerprint("c")


def test_mock_benchmark_and_recovery(tmp_path, monkeypatch):
    from rag_study_assistant import embed, ollama_client, qdrant_storage, retrieve

    questions = bench.load_questions(bench.HERE / "questions.json")
    assert len(questions) == 19
    manual = tmp_path / "evaluation" / "manual"
    manual.mkdir(parents=True)
    (manual / "questions.json").write_text(json.dumps(questions), encoding="utf8")
    monkeypatch.setattr(bench, "HERE", manual)
    # Keep the real provenance checks while substituting the test directory.
    (tmp_path / "src/rag_study_assistant").mkdir(parents=True, exist_ok=True)
    for name in (
        "retrieve",
        "reranker",
        "embed",
        "qdrant_storage",
        "context",
        "generate",
        "language",
    ):
        (tmp_path / f"src/rag_study_assistant/{name}.py").write_text(name)
    monkeypatch.setattr(sys, "argv", ["evaluate_answers"])
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    cfg = bench.get_config()
    payloads = {
        uid: dict(id=uid, text="échantillon <p>", **ev)
        for q in questions
        for uid, ev in q["evidence"].items()
    }
    points = [SimpleNamespace(id=k, payload=v, score=1.0) for k, v in payloads.items()]
    fake = SimpleNamespace(
        get_collection=lambda c: SimpleNamespace(points_count=len(points)),
        scroll=lambda *a, **kw: (points, None),
        retrieve=lambda *a, **kw: points,
        query_points=lambda **kw: SimpleNamespace(points=points[: kw["limit"]]),
        close=lambda: None,
    )
    monkeypatch.setattr(qdrant_storage, "get_qdrant_client", lambda: fake)
    monkeypatch.setattr(embed, "embed_query", lambda q: SimpleNamespace(tolist=lambda: [1.0]))

    def stages(query, k, metadata_filter):
        assert metadata_filter is None
        chunks = [
            dict(p.payload, hybrid_score=0.1, rerank_score=0.2, final_score=0.3) for p in points[:k]
        ]
        return {"hybrid": chunks, "reranked": list(reversed(chunks))}

    monkeypatch.setattr(retrieve, "retrieve_stages", stages)
    calls = []

    def chat(**kw):
        if "format" in kw:
            calls.append("review")
            if calls.count("review") == 1:
                raise TimeoutError("private response")
            request = json.loads(kw["messages"][1]["content"])
            count = len(request["expected_concepts"])
            content = json.dumps(
                dict(
                    relevance=2,
                    correctness=1,
                    completeness=1,
                    faithfulness=2,
                    citation_support=0,
                    refusal="none",
                    reasons="missing",
                    evidence=[{"status": "partial", "quote": "Câble"}] * count,
                )
            )
        else:
            calls.append("answer")
            assert "expected_answer" not in kw["messages"][1]["content"]
            content = "Câble [S1] [S99] <script>"
        return {"message": {"content": content}, "prompt_eval_count": 543, "done_reason": "stop"}

    model = SimpleNamespace(model=cfg.generation.model, digest="mock")
    local = SimpleNamespace(chat=chat, list=lambda: SimpleNamespace(models=[model]))
    monkeypatch.setattr(ollama_client, "get_ollama_client", lambda: local)
    monkeypatch.setattr("rag_study_assistant.generate.get_ollama_client", lambda: local)

    def render(folder, data):
        assert "private response" not in json.dumps(data)
        return True

    monkeypatch.setattr(bench, "write_report", render)
    assert bench.main() == 1
    assert bench.main() == 0
    assert calls == ["answer"] * 19 + ["review"] * 20
    path = tmp_path / "evaluation/manual/runs/baseline/results.json"
    data = json.loads(path.read_text("utf8"))
    first = data["cases"][0]
    assert first["generation"]["invalid_ids"] == ["S99"]
    assert first["generation"]["prompt_eval_count"] == 543
    assert "error" not in first
    html = answer_report.case_pages(first, data["labeled_payloads"])
    assert first["retrieval"]["stages"]["reranked"][0]["score"] == 0.3
    assert "0.3000" in html and "Answer quote" in html
    assert "Prompt recall" in answer_report.overview(data)
    assert "Câble" in html and "&lt;script&gt;" in html and "Missing from prompt" in html
    monkeypatch.setattr(sys, "argv", ["evaluate_answers", "--report-only"])
    monkeypatch.setattr(bench, "prepare", lambda _: pytest.fail("unexpected service call"))
    assert bench.main() == 0
