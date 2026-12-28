"""Offline regression gates exercise production paths and require no course data."""

import json
import sys
from unittest.mock import Mock

import pytest

from evaluation.deepeval.benchmark import OUTPUT, run_folder
from evaluation.deepeval.scripts import benchmark as launcher
from evaluation.deepeval.scripts.benchmark import options
from evaluation.regression import compare, replay
from evaluation.regression.__main__ import main
from rag_study_assistant import generate, retrieve


def test_replay_and_rank_regression(monkeypatch, capsys):
    assert main([]) == 0
    report = capsys.readouterr().out
    assert "heldout / rerank | Recall@8 | 30 | 0.9444" in report
    assert "test / delivery | Exact refusal | 2 | 1.0000" in report

    # Remove the Qwen contribution. The same candidates now have native hybrid order.
    monkeypatch.setattr(retrieve, "rerank", lambda query, chunks, top_k: chunks[:top_k])
    assert main([]) == 1
    assert "0.9444 | 0.8778 | FAIL" in capsys.readouterr().out


def test_changed_refusal_is_caught(monkeypatch, capsys):
    original = generate.generate

    def bad_refusal(*args, **kwargs):
        answer = original(*args, **kwargs)
        if answer["answer"] == replay.REFUSAL:
            answer["answer"] = "Unsupported guess."
        return answer

    monkeypatch.setattr(generate, "generate", bad_refusal)
    assert main([]) == 1
    assert "g011" in capsys.readouterr().out


def test_citation_must_resolve_to_the_original_chunks(monkeypatch):
    original = generate.generate

    def wrong_source(*args, **kwargs):
        answer = original(*args, **kwargs)
        answer["sources"][0]["chunk_ids"] = ["wrong"]
        return answer

    monkeypatch.setattr(generate, "generate", wrong_source)
    with pytest.raises(ValueError, match="mapping"):
        replay.generate("sample", {"groups": [2, 6], "cited": [1], "fallback": 0})


def test_judge_gate_does_not_pool_splits_or_confuse_mean_with_pass_count(capsys):
    def grade(value):
        return compare.grade_metrics(dict(faithfulness=value, relevancy=1, correctness=1))

    comparison = compare.Comparison()
    comparison.add("dev", "g001", grade(0.9), grade(0.8))
    assert comparison.report() == 0
    comparison.add("test", "g016", grade(0.8), grade(0.79))
    comparison.add("dev", "g002", grade(0.4), grade(1))
    assert comparison.report() == 1
    assert "FAIL | g016" in capsys.readouterr().out
    with pytest.raises(ValueError):
        grade(float("nan"))


def test_incomplete_or_incompatible_run_cannot_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(compare.manual, "ROOT", tmp_path)
    assert main(["--manual-run", "missing"]) == 2
    with pytest.raises(ValueError):
        compare.ranking([1, 1], 2)
    with pytest.raises(ValueError):
        compare.ranking([9], 2)
    with pytest.raises(ValueError):
        replay.rerank("fixture", {"qwen": [1] * 32})


def test_candidate_run_names_are_isolated():
    assert run_folder(options([]).run) == OUTPUT
    assert run_folder(options(["--run", "candidate-02"]).run) == OUTPUT.parent / "candidate-02"
    for path in ("../candidate-test", "candidate-../other", "v1-dev-pilot"):
        with pytest.raises(SystemExit):
            options(["--run", path])


def test_candidate_grades_are_bound_to_the_selected_run(tmp_path, monkeypatch):
    from evaluation.deepeval import benchmark
    from evaluation.deepeval.analysis import analyze

    monkeypatch.setattr(benchmark, "identity", lambda _: {"case_ids": []})
    (tmp_path / "manifest.json").write_text(json.dumps({"case_ids": []}))
    (tmp_path / "groq.json").write_text(json.dumps({"experiment": {"course_v1": "other"}}))
    with pytest.raises(ValueError, match="Stale grades"):
        analyze(tmp_path, {})


def test_manual_candidate_rejects_changed_corpus(tmp_path, monkeypatch):
    monkeypatch.setattr(compare.manual, "ROOT", tmp_path)
    meta = dict(
        dataset_hash="a",
        labels_hash="b",
        corpus_ids_hash="c",
        points=1,
        config={"retrieval": compare.CUTOFF},
    )
    for name in ("hybrid-52", "candidate-1"):
        path = tmp_path / "evaluation/manual/runs" / name
        path.mkdir(parents=True)
        if name != "hybrid-52":
            meta["corpus_ids_hash"] = "different"
        (path / "results.json").write_text(json.dumps(dict(full=True, run=name, metadata=meta)))
    with pytest.raises(ValueError, match="corpus"):
        compare.manual_run(Mock(), path)


@pytest.mark.parametrize("exit_code", [0, 2])
def test_launcher_compares_only_completed_candidate_runs(monkeypatch, exit_code):
    from evaluation.regression import __main__ as cli

    args = ["--run", "candidate-01", "--allow-course-upload", "--confirmed-free", "--requests", "1"]
    monkeypatch.setattr(sys, "argv", ["benchmark", *args])
    monkeypatch.setattr(sys, "prefix", str(launcher.ROOT / ".venv"))
    monkeypatch.setattr(launcher, "approved", lambda: {})
    collect, publish, worker = Mock(), Mock(), Mock(return_value=Mock(returncode=exit_code))
    monkeypatch.setattr(launcher, "collect", collect)
    monkeypatch.setattr(launcher, "publish", publish)
    monkeypatch.setattr(launcher.subprocess, "run", worker)
    gate = Mock(return_value=1)
    monkeypatch.setattr(cli, "main", gate)
    assert launcher.main() == (exit_code or 1)
    collect.assert_called_once_with(run_folder("candidate-01"), {})
    assert worker.call_args.args[0][-len(args) :] == args
    publish.assert_called_with(run_folder("candidate-01"), {})
    if exit_code == 0:
        gate.assert_called_once_with(["--deepeval-run", "candidate-01"])
    else:
        gate.assert_not_called()


def test_ci_inputs_are_only_numeric_case_data():
    data = json.loads(replay.FIXTURE.read_bytes())
    for stage, keys in (
        ("retrieval", {"qwen", "relevant"}),
        ("generation", {"groups", "cited", "fallback"}),
    ):
        for values in data[stage].values():
            assert set(values) == keys
            for field in values.values():
                for number in field if isinstance(field, list) else [field]:
                    assert type(number) is int and 0 <= number <= 32
