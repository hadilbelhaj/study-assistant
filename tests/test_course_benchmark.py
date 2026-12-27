"""No course data, network, keys or downloaded models are needed."""

import json
from unittest.mock import Mock

import pytest

from evaluation.deepeval import benchmark as bench
from evaluation.deepeval.adapter import Observation
from evaluation.deepeval.analysis import analyze, review, summarize
from evaluation.deepeval.benchmark_report import publish
from evaluation.deepeval.goldens import GOLDEN
from evaluation.deepeval.scripts.benchmark import options

IDS = [f"00000000-0000-0000-0000-{n:012d}" for n in range(32)]


def question(uid="g001", answerable=True):
    return GOLDEN.validate_python(
        dict(
            id=uid,
            topic=uid,
            course="mock",
            language="fr",
            category="factual",
            difficulty="easy",
            question=f"Question {uid} ?",
            expected_answer="Référence",
            verified=True,
            notes="Fixture",
            answerable=answerable,
            expected_concepts=["A"] if answerable else [],
            evidence=[
                dict(
                    source_file="a.pdf",
                    pdf_page=2,
                    passage="Reference text",
                    document_id="0" * 64,
                    chunk_id=IDS[22],
                )
            ]
            if answerable
            else [],
        )
    )


def observation(case):
    return Observation(
        case_id=case.id,
        input=case.question,
        retrieval_query=case.question,
        hybrid=[],
        reranked=[],
        retrieval_context=["[S1] <script>"],
        context_sources=[{"id": "S1", "chunk_ids": [IDS[0]]}],
        dropped=0,
        estimated_tokens=3,
        actual_output="A [S1]",
        returned_sources=[{"id": "S1"}],
        cited_ids=["S1"],
        invalid_ids=[],
        exact_fallback=False,
        latency_seconds=1.0,
    )


def test_cutoff_loss_and_unsupported_citations():
    case = question()
    obs = observation(case)
    obs.hybrid = [{"id": uid} for uid in IDS]
    scores = [float(32 - i) for i in range(32)]
    scores[22] = 26.5
    obs.reranked = [
        dict(id=IDS[i], hybrid_rank=i + 1, rerank_rank=i + 1 + int(i >= 6), rerank_score=scores[i])
        for i in range(8)
    ]
    variants = bench.orders(obs, scores, 8, 60)
    assert variants["Qwen"].index(IDS[22]) == 6
    assert IDS[22] not in variants["50/50"][:8]
    obs.invalid_ids = ["S99"]
    row = review(case, "dev", (obs, variants, "live"), {}, 8)
    assert row["pending"] == list(bench.METRICS)
    assert "Reference lost at ranking cutoff" in row["flags"]
    assert "Unknown citation ID" in row["flags"]
    assert row["other_citations"] == ["S1"]
    assert summarize([row])["ranking"]["Qwen"]["gains"] == [case.id]
    obs.reranked.reverse()
    with pytest.raises(ValueError, match="order differs"):
        bench.orders(obs, scores, 8, 60)


def test_judge_concern_despite_complete_context():
    case = question()
    obs = observation(case)
    obs.context_sources[0]["chunk_ids"] = [IDS[22]]
    obs.hybrid = obs.reranked = [{"id": IDS[22]}]
    grades = {"correctness": {"score": 0.4, "pass": False}}
    row = review(case, "test", (obs, {}, "live"), grades, 8)
    summary = summarize([row])
    assert not summary["citation_review"]
    assert summary["generation_review"] == [case.id]
    assert summary["grades"]["correctness"]["mean"] == 0.4
    assert summary["grades"]["faithfulness"]["mean"] is None


def test_refusal_and_false_refusal_never_awarded_judge_pass():
    for answerable in (False, True):
        case = question(answerable=answerable)
        obs = observation(case)
        obs.exact_fallback = True
        obs.cited_ids = obs.returned_sources = []
        record = (obs, {}, "pilot")
        row = review(case, "test", record, {}, 8)
        assert row["status"] == ("Review" if answerable else "Passed checks")
        assert not row["pending"]
        assert bench.judge_cases({case.id: ("test", case)}, {case.id: record}) == []


def test_capture_resume_and_private_report(tmp_path, monkeypatch):
    from rag_study_assistant import reranker

    dev = question()
    test = question("g016")
    cases = {dev.id: ("dev", dev), test.id: ("test", test)}
    monkeypatch.setattr(bench, "identity", lambda cases: {"case_ids": list(cases)})
    monkeypatch.setattr(bench.pilot, "local_only", Mock())
    settings = {"retrieval": {"top_k": 8}}
    describe = Mock(return_value=settings)
    monkeypatch.setattr(bench.pilot, "describe_run", describe)
    monkeypatch.setattr(bench, "compatible_pilot", lambda *args: {})
    monkeypatch.setattr(reranker, "_scores", lambda *args: [0.7])

    def capture(case):
        obs = observation(case)
        obs.hybrid = [{"id": IDS[22]}]
        obs.reranked = reranker.rerank("query", obs.hybrid, 8)
        obs.context_sources[0]["chunk_ids"] = [IDS[22]]
        return obs

    def fail(case):
        if case is test:
            raise TimeoutError
        return capture(case)

    monkeypatch.setattr(bench, "capture", fail)
    with pytest.raises(TimeoutError):
        bench.collect(tmp_path, cases)
    assert analyze(tmp_path, cases)["missing"] == [test.id]
    settings["changed"] = True
    with pytest.raises(ValueError, match="Pipeline changed"):
        bench.collect(tmp_path, cases)
    del settings["changed"]
    run = Mock(side_effect=capture)
    monkeypatch.setattr(bench, "capture", run)
    bench.collect(tmp_path, cases)
    describe.reset_mock()
    bench.collect(tmp_path, cases)
    describe.assert_not_called()
    run.assert_called_once_with(test)
    _, records, digest = bench.read_run(tmp_path, cases)
    assert len(bench.judge_cases(cases, records)) == 2
    grades = {
        "experiment": {"course_v1": digest, "judge": "dummy", "deepeval": "4", "threshold": 0.8},
        "results": [
            dict(id=dev.id, metric=m, score=1, reason="ok", **{"pass": True}) for m in bench.METRICS
        ],
    }
    path = tmp_path / "groq.json"
    path.write_text(json.dumps(grades))
    publish(tmp_path, cases)
    report = json.loads((tmp_path / "report.json").read_bytes())
    assert report["pending"] == 3
    assert report["splits"]["dev"]["passed"] == [dev.id]
    assert list(report["splits"]["test"]["ranking"]) == ["50/50"]
    html = (tmp_path / "report.html").read_text("utf8")
    assert "<script>" not in html and "&lt;script&gt;" in html
    grades["experiment"]["course_v1"] = "changed"
    path.write_text(json.dumps(grades))
    with pytest.raises(ValueError, match="Stale"):
        analyze(tmp_path, cases)


def test_upload_requires_both_confirmations():
    assert options([]).requests is None
    flags = ["--allow-course-upload", "--confirmed-free", "--requests", "42"]
    assert options(flags).requests == 42
    for bad in (flags[1:], flags[:-1] + ["43"], flags + ["--report-only"], ["--confirmed-free"]):
        with pytest.raises(SystemExit):
            options(bad)
