"""Exercise the production prompt without calling Ollama or a database."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from rag_study_assistant import generate, language
from rag_study_assistant.api.schemas import SourceResponse


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Quelles sont les principales collections en Java ?", "French"),
        ("How can I shorten this expression in XPath?", "English"),
        ("Réponds en anglais. Comment fonctionne le multiplexage ?", "English"),
        ("Explain this algorithm in French.", "French"),
        ("123", "the language of the student question"),
    ],
)
def test_answer_language(question, expected):
    assert language.answer_language(question) == expected


def test_hybrid_prompt_preserves_original_language_and_source_ids(monkeypatch):
    client = Mock()
    client.chat.return_value = {"message": {"content": "A class describes an object [S1]."}}
    monkeypatch.setattr(generate, "get_ollama_client", lambda: client)
    question = "Quelle est la définition d'une classe ?"
    chunks = [
        {"id": str(i), "text": f"Extrait {i}", "chunk_index": i, "source_file": "java.pdf"}
        for i in (2, 1)
    ]
    result = generate.generate(question, chunks, original_query="What does that mean?")
    messages = client.chat.call_args.kwargs["messages"]
    snapshot = Path(__file__).parents[1] / "evaluation/prompts/hybrid_v1.txt"
    assert messages[0]["content"] == snapshot.read_text("utf8").strip().format(language="English")
    assert messages[1]["content"] == (
        f"Course excerpts:\n[S1] ? › java.pdf › ? › p. ?\nExtrait 1\n\nExtrait 2\n\n"
        f"Student question:\n{question}\n\n"
        "Answer in English. Cover all requested parts and cite the evidence for each."
    )
    assert SourceResponse.model_validate(result["sources"][0]).chunk_ids == ["1", "2"]


def test_no_context_skips_generation(monkeypatch):
    monkeypatch.setattr(generate, "get_ollama_client", lambda: pytest.fail("unexpected call"))
    assert generate.generate("Question?", []) == {"answer": generate.NO_ANSWER, "sources": []}
