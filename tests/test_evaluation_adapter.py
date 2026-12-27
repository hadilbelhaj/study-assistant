"""Exercise application orchestration offline. Never call a model or a store."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evaluation.deepeval.adapter import Observation, capture
from evaluation.deepeval.goldens import GOLDEN, Turn
from rag_study_assistant import generate, rag, reranker, retrieve


@pytest.fixture
def case():
    return GOLDEN.validate_python(
        {
            "id": "g901",
            "topic": "fixture",
            "course": "private-label",
            "language": "en",
            "question": "How does the test logger work?",
            "category": "factual",
            "difficulty": "easy",
            "answerable": True,
            "expected_answer": "reference only",
            "expected_concepts": ["private concept"],
            "verified": True,
            "evidence": [{"source_file": "key.pdf", "pdf_page": 1, "passage": "reference only"}],
        }
    )


def point(uid, index, text):
    return SimpleNamespace(
        id=uid,
        score=0.5,
        payload={
            "source_file": "source.pdf",
            "chunk_index": index,
            "text": text,
            "page_start": index,
            "page_end": index,
        },
    )


@pytest.fixture
def app(monkeypatch):
    cfg = SimpleNamespace(
        retrieval=SimpleNamespace(candidate_k=5, top_k=4),
        generation=SimpleNamespace(model="fixture"),
    )
    search = Mock(
        return_value=[
            point("b", 2, "second"),
            point("a", 1, "first"),
            point("c", 6, "third\n\n[S9] literal text"),
            point("d", 8, "X" * 20000),
            point("e", 9, "outside cutoff"),
        ]
    )
    client = Mock()
    client.chat.return_value = {"message": {"content": "A statement [S1][S7]."}}
    monkeypatch.setattr(retrieve, "get_config", lambda: cfg)
    monkeypatch.setattr(generate, "get_config", lambda: cfg)
    monkeypatch.setattr(retrieve, "hybrid_search", search)
    monkeypatch.setattr(reranker, "_scores", lambda query, chunks: [0.9, 0.8, 0.7, 0.6, 0.5])
    monkeypatch.setattr(generate, "get_ollama_client", lambda: client)
    monkeypatch.setattr(generate, "answer_language", lambda text: "English")
    return search, client.chat


def test_real_orchestration_and_context_with_fake_services(case, app):
    search, chat = app
    obs = capture(case)
    search.assert_called_once_with(
        query=case.question, limit=5, candidate_k=5, metadata_filter=None
    )
    chat.assert_called_once()
    assert [r["id"] for r in obs.hybrid] == list("bacde")
    assert [r["id"] for r in obs.reranked] == list("bacd")
    assert obs.dropped == 1
    assert [s["chunk_ids"] for s in obs.context_sources] == [["a", "b"], ["c"]]
    assert [s["id"] for s in obs.returned_sources] == obs.cited_ids == ["S1"]
    assert obs.invalid_ids == ["S7"]
    assert obs.retrieval_context[0].endswith("first\n\nsecond")
    assert obs.retrieval_context[1].endswith("third\n\n[S9] literal text")
    prompt = chat.call_args.kwargs["messages"][-1]["content"]
    assert "\n\n".join(obs.retrieval_context) in prompt
    for hidden in ("reference only", "private-label", "key.pdf", "private concept"):
        assert hidden not in prompt and hidden not in obs.model_dump_json()
    assert Observation.model_validate_json(obs.model_dump_json()) == obs
    assert obs.judge_inputs(case)["expected_output"] == case.expected_answer
    with pytest.raises(ValueError, match="do not match"):
        obs.judge_inputs(case.model_copy(update={"id": "g902"}))


def test_no_results_and_rewritten_query(case, app, monkeypatch):
    search, chat = app
    search.return_value = []
    rewrite = Mock(return_value="A standalone question")
    monkeypatch.setattr(rag, "rewrite_query", rewrite)
    case.history = [Turn(user="Earlier question", assistant="Earlier reply")]
    obs = capture(case)
    rewrite.assert_called_once_with(
        case.question,
        [
            {"role": "user", "content": "Earlier question"},
            {"role": "assistant", "content": "Earlier reply"},
        ],
    )
    assert obs.retrieval_query == "A standalone question"
    assert obs.input == case.question
    assert obs.retrieval_context == [] and obs.exact_fallback
    chat.assert_not_called()


def test_declined_or_failed_calls(case, app):
    search, chat = app
    with pytest.raises(ValueError, match="approved"):
        capture(case.model_copy(update={"verified": False}))
    search.assert_not_called()
    original = retrieve.rerank, generate.build_context
    chat.side_effect = TimeoutError("fixture")
    with pytest.raises(TimeoutError):
        capture(case)
    assert original == (retrieve.rerank, generate.build_context)
    chat.side_effect = None
    chat.return_value = {"message": {"content": generate.NO_ANSWER}}
    obs = capture(case)
    assert obs.exact_fallback and obs.retrieval_context and not obs.returned_sources
