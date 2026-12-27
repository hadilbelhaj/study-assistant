"""Checkpoint tests with no application imports or local services."""

from unittest.mock import Mock

import pytest

from evaluation.deepeval.adapter import Observation
from evaluation.deepeval.goldens import GOLDEN
from evaluation.deepeval.scripts import collect_pilot as pilot


@pytest.fixture
def cases():
    return [
        GOLDEN.validate_python(
            {
                "id": uid,
                "topic": uid,
                "course": "fixture",
                "category": "factual",
                "language": "fr",
                "difficulty": "easy",
                "answerable": False,
                "question": f"Question {uid} ?",
                "expected_answer": "Private reference",
                "expected_concepts": [],
                "evidence": [],
                "verified": True,
                "notes": "Fixture",
            }
        )
        for uid in pilot.PILOT
    ]


def fake(case):
    return Observation(
        case_id=case.id,
        input=case.question,
        retrieval_query=case.question,
        hybrid=[],
        reranked=[],
        retrieval_context=[],
        context_sources=[],
        dropped=0,
        estimated_tokens=0,
        actual_output="Réponse simulée.",
        returned_sources=[],
        cited_ids=[],
        invalid_ids=[],
        exact_fallback=False,
        latency_seconds=1.0,
    )


def test_resume_only_missing_then_no_calls(cases, tmp_path, monkeypatch):
    manifest = {"case_ids": list(pilot.PILOT), "pipeline_sha256": "first"}
    describe = Mock(return_value=manifest)
    capture = Mock(side_effect=[fake(cases[0]), TimeoutError()])
    monkeypatch.setattr(pilot, "capture", capture)
    monkeypatch.setattr(pilot, "describe_run", describe)
    with pytest.raises(TimeoutError):
        pilot.collect(cases, tmp_path)
    path = tmp_path / "answers.jsonl"
    first = path.read_bytes()
    assert len(first.splitlines()) == 1
    describe.return_value = dict(manifest, pipeline_sha256="changed")
    with pytest.raises(ValueError, match="settings changed"):
        pilot.collect(cases, tmp_path)
    assert first == path.read_bytes()
    describe.return_value = manifest
    capture.reset_mock()
    capture.side_effect = fake
    pilot.collect(cases, tmp_path)
    assert [call.args[0] for call in capture.call_args_list] == cases[1:]
    assert path.read_bytes().startswith(first)
    assert b"Private reference" not in path.read_bytes()
    assert [Observation.model_validate_json(s) for s in path.read_bytes().splitlines()] == [
        fake(c) for c in cases
    ]
    describe.reset_mock()
    capture.reset_mock()
    pilot.collect(cases, tmp_path)
    describe.assert_not_called()
    capture.assert_not_called()


def test_reject_invalid_or_out_of_order(cases, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "describe_run", Mock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="approved pilot"):
        pilot.collect(cases[::-1], tmp_path)
    path = tmp_path / "answers.jsonl"
    path.write_bytes(b'{"case_id":')
    with pytest.raises(ValueError, match="incomplete"):
        pilot.collect(cases, tmp_path)
    assert path.read_bytes() == b'{"case_id":'
    path.write_text(fake(cases[2]).model_dump_json() + "\n", encoding="utf8")
    with pytest.raises(ValueError, match="does not match"):
        pilot.collect(cases, tmp_path)
