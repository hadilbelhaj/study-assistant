"""Offline verification of the paired prompt experiment."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from evaluation.manual import compare_prompts as cp
from evaluation.manual import comparison_report


def test_proposal_matches_research():
    root = Path(__file__).resolve().parents[1]
    memo = (root / "documentation/evaluation/manual/PROMPT_RESEARCH.md").read_text("utf8")
    for template in (cp.REFINED_SYSTEM, cp.REFINED_USER):
        assert f"```text\n{template}\n```" in memo


@pytest.fixture
def benchmark(tmp_path, monkeypatch):
    questions = cp.load_questions(cp.HERE / "questions.json")
    source = {
        "run": "improved-v1",
        "started": "2026-12-18",
        "metadata": {
            "config": {"generation": {"model": "local"}},
            "ollama_digest": "abc",
            "dataset_hash": "test",
            "labels_hash": "test",
        },
        "cases": [
            {
                "case": q,
                "retrieval": {
                    "query": q["question"],
                    "filter": q["metadata_filter"],
                    "context": f"[S1] {q['id']} <extrait> câblé {{value}}",
                    "sources": [{"id": "S1"}],
                },
                "generation": {"answer": "old result", "options": {"temperature": 0}},
            }
            for q in questions
        ],
    }
    folder = tmp_path / "runs/improved-v1"
    folder.mkdir(parents=True)
    (folder / "results.json").write_text(json.dumps(source), encoding="utf8")
    (tmp_path / "questions.json").write_text(json.dumps(questions), encoding="utf8")
    monkeypatch.setattr(cp, "HERE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["compare_prompts"])
    return source, questions


def test_input_identity_and_digest(benchmark, tmp_path):
    source, questions = benchmark
    with pytest.raises(ValueError, match="19 answerable"):
        cp.inputs(source, questions[:-1])
    data = cp.new_run(cp.inputs(source, questions), "test")
    wrong = SimpleNamespace(model="local", digest="changed")
    client = SimpleNamespace(list=lambda: SimpleNamespace(models=[wrong]))
    with pytest.raises(ValueError, match="digest"):
        cp.generate_pairs(client, tmp_path / "test.json", data)
    source["cases"][0]["retrieval"]["query"] = "different question"
    with pytest.raises(ValueError, match="Invalid saved"):
        cp.inputs(source, questions)


def test_blind_pairs_recovery_and_offline_export(benchmark, monkeypatch, tmp_path):
    source, _ = benchmark
    calls = []
    interrupted = False

    def chat(**kwargs):
        nonlocal interrupted
        if len(calls) == 1 and not interrupted:
            interrupted = True
            raise KeyboardInterrupt
        calls.append(kwargs)
        return {
            "message": {"content": f"réponse {len(calls)} <script> [S1]"},
            "eval_count": 5,
            "done_reason": "stop",
        }

    def print_pdf(html, pdf):
        assert html.exists()
        pdf.write_bytes(b"mock")
        return True

    model = SimpleNamespace(model="local", digest="abc")
    client = SimpleNamespace(chat=chat, list=lambda: SimpleNamespace(models=[model]))
    monkeypatch.setattr(cp, "get_ollama_client", lambda: client)
    monkeypatch.setattr(comparison_report, "print_pdf", print_pdf)
    out = tmp_path / "runs/prompt-comparison"
    assert cp.main() == 1
    partial = json.loads((out / "comparison.json").read_text("utf8"))
    assert list(partial["pairs"][0]["outputs"]) == ["A"]
    assert not (out / "comparison.pdf").exists()
    assert cp.main() == 0
    data = json.loads((out / "comparison.json").read_text("utf8"))
    assert cp.complete(data) and len(calls) == 38
    assert sum(p["A"] == "current" for p in data["pairs"]) in (9, 10)
    for i, pair in enumerate(data["pairs"]):
        assert pair["A"] == partial["pairs"][i]["A"]
        assert {pair["A"], pair["B"]} == {"current", "refined"}
        row = source["cases"][i]
        q = row["case"]
        for index, slot in enumerate(("A", "B")):
            req = calls[2 * i + index]
            messages = req["messages"]
            assert len(messages) == 2
            assert messages[0]["content"] == cp.PROMPTS[pair[slot]]["system"].format(
                language=cp.LANGUAGES[q["language"]]
            )
            assert q["question"] in messages[1]["content"]
            assert row["retrieval"]["context"] in messages[1]["content"]
            assert q["expected_answer"] not in str(messages)
            assert "old result" not in str(messages)
            assert req["options"] == row["generation"]["options"]
            assert req["model"] == "local"
    html = (out / "comparison.html").read_text("utf8")
    assert html.count("<h2>Answer A</h2>") == html.count("<h2>Answer B</h2>") == 19
    assert html.count("Excerpts supplied to both prompts") == 19
    assert "réponse 38 &lt;script&gt;" in html and "câblé" in html
    assert html.index("Answer key") > html.rindex("Excerpts supplied")
    monkeypatch.setattr(cp, "get_ollama_client", lambda: pytest.fail("offline export"))
    (out / "comparison.pdf").write_bytes(b"annotated")
    monkeypatch.setattr(sys, "argv", ["compare_prompts", "--report-only"])
    assert cp.main() == 0
    assert (out / "comparison-2.pdf").exists()
    assert (out / "comparison.pdf").read_bytes() == b"annotated"
