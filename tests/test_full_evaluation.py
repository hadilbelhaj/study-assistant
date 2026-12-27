"""Exercise both splits, recovery and reporting without inference or databases."""

import csv
import json
import shutil
import sys
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evaluation.manual import answer_checks, answer_report
from evaluation.manual import evaluate_answers as bench
from rag_study_assistant import generate


@pytest.mark.parametrize(
    "raw, text, sources, model, app",
    [
        (None, generate.NO_ANSWER, [], None, True),
        (generate.NO_ANSWER, generate.NO_ANSWER, [], True, True),
        (generate.NO_ANSWER + " Guess", generate.NO_ANSWER, [], False, True),
        (generate.NO_ANSWER, generate.NO_ANSWER, [{"id": "S1"}], True, False),
        ("Guess", "Guess", [], False, False),
    ],
)
def test_missing_evidence(raw, text, sources, model, app):
    generated = {"answer": text, "sources": sources}
    if raw is not None:
        generated["raw_answer"] = raw
    checks = answer_checks.audit(
        {
            "case": {"answerable": False, "relevant_chunk_ids": []},
            "retrieval": {"sources": []},
            "generation": generated,
        }
    )
    assert checks["model_pass"] is model and checks["application_pass"] is app
    assert checks["context_recall"] is None
    if model is True and app:
        assert not checks["flags"]


def test_merged_page_gap():
    source = {"id": "S1", "chunk_ids": ["a", "b"], "page_start": 2, "page_end": 4}
    trace = {"payloads": {"a": {"page_start": 2}, "b": {"page_start": 4}}}
    spans = answer_checks.page_spans(source, trace)
    assert spans == [(2, 2), (4, 4)]
    assert answer_checks.page_mismatches("[S1] p. 3", [source], {"S1": spans}) == ["[S1] p. 3"]


def test_full_run_resume_and_report(tmp_path, monkeypatch):
    folder = tmp_path / "evaluation" / "manual"
    folder.mkdir(parents=True)
    shutil.copy(bench.HERE / "questions.json", folder)
    shutil.copytree(bench.HERE / "prompts", folder / "prompts")
    monkeypatch.setattr(bench, "HERE", folder)
    questions = bench.full_questions()
    assert Counter((q["split"], q["answerable"]) for q in questions) == {
        ("dev", True): 19,
        ("heldout", True): 30,
        ("dev", False): 2,
        ("heldout", False): 1,
    }
    meta = {
        "config": bench.get_config().model_dump(mode="json"),
        "points": 1,
        "dataset_hash": "mock",
        "labels_hash": "mock",
        "ollama_digest": "mock",
        "cached_revisions": {},
        "prompts": {"system": generate.SYSTEM_PROMPT},
    }
    labels = {uid: {"text": "test"} for q in questions for uid in q["evidence"]}
    client = Mock()
    client.query_points.return_value.points = []
    monkeypatch.setattr(bench, "prepare", lambda qs: (meta, client, labels))
    monkeypatch.setattr(bench, "release_models", lambda: None)
    monkeypatch.setattr(answer_report, "print_pdf", lambda *_: True)
    monkeypatch.setattr(answer_checks, "language_hint", lambda _: "unknown")
    monkeypatch.setattr(generate, "answer_language", lambda _: "English")
    monkeypatch.setitem(
        sys.modules,
        "rag_study_assistant.embed",
        SimpleNamespace(embed_query=lambda _: Mock(tolist=lambda: [1.0])),
    )
    monkeypatch.setitem(
        sys.modules,
        "rag_study_assistant.qdrant_storage",
        SimpleNamespace(build_filter=lambda _: None),
    )
    chunk = dict(
        id="stub",
        text="sample",
        source_file="test.pdf",
        page_start=1,
        page_end=1,
        hybrid_score=1.0,
        rerank_score=0.3,
        final_score=0.2,
    )
    stages = Mock(return_value={"hybrid": [chunk], "reranked": [chunk]})
    monkeypatch.setitem(
        sys.modules, "rag_study_assistant.retrieve", SimpleNamespace(retrieve_stages=stages)
    )
    calls = []

    def chat(**kwargs):
        prompt = kwargs["messages"][1]["content"]
        assert "expected_answer" not in prompt
        if len(calls) == 51:
            calls.append("timeout")
            raise TimeoutError
        calls.append("answer")
        content = "Example [S1]" if len(calls) <= 49 else generate.NO_ANSWER
        return {"message": {"content": content}, "done_reason": "stop"}

    ollama = SimpleNamespace(chat=chat)
    monkeypatch.setattr(generate, "get_ollama_client", lambda: ollama)

    def review(q, *_):
        assert q["answerable"]
        calls.append("judge")
        return dict.fromkeys(answer_report.DIMENSIONS, 1) | {
            "seconds": 1,
            "reasons": "mock",
            "refusal": "none",
        }

    monkeypatch.setattr(bench, "review", review)
    monkeypatch.setattr(sys, "argv", ["evaluate_answers", "--full"])
    assert bench.main() == 1
    run = folder / "runs/hybrid-52"
    worksheet = run / "manual_review.csv"
    assert len(list(csv.DictReader(worksheet.read_text("utf-8-sig").splitlines()))) == 52
    worksheet.write_text("manual notes", encoding="utf8")
    assert bench.main() == 0
    assert calls.count("answer") == 52 and calls.count("judge") == 49
    assert stages.call_count == 52
    data = json.loads((run / "results.json").read_text("utf8"))
    assert data["cases"][0]["retrieval"]["metrics"]["rrf"]["recall@8"] == 0
    assert data["cases"][-1]["retrieval"]["metrics"] == {}
    assert "review" not in data["cases"][-1]
    html = (run / "report.html").read_text("utf8")
    assert "Held-out" in html and "3/3 passed" in html
    assert "Development" in html and "Partial run" not in html
    assert worksheet.read_text("utf8") == "manual notes"
    monkeypatch.setattr(bench, "prepare", lambda _: pytest.fail("Unexpected call"))
    assert bench.main() == 0
    monkeypatch.setattr(sys, "argv", ["evaluate_answers", "--run", "hybrid-52"])
    with pytest.raises(SystemExit):
        bench.main()


def test_docker_uses_checkout_and_does_not_start_services(tmp_path, monkeypatch):
    monkeypatch.setattr(bench, "HERE", tmp_path / "evaluation" / "manual")
    command = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(bench.subprocess, "run", command)
    assert bench.docker_evaluation(bench.HERE / "runs/hybrid-52") == 0
    args = command.call_args.args[0]
    assert "--no-deps" in args and args[args.index("--pull") + 1] == "never"
    assert "--full" in args and "--checkpoint-only" in args
    assert command.call_args.kwargs["cwd"] == tmp_path
    assert args[args.index("-m") + 1] == "evaluation.manual.evaluate_answers"
    assert any(arg.endswith(":/app/evaluation/manual:ro") for arg in args)
    assert any(arg.endswith(":/app/evaluation/manual/runs/hybrid-52:rw") for arg in args)
