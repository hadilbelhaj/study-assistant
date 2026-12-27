"""Offline checks using a tiny artificial corpus, independent of private course files."""

import hashlib
import json
from uuid import NAMESPACE_URL, uuid5

import pytest

from evaluation.deepeval.goldens import DIRECTORY, GOLDEN, Corpus, load_frozen
from evaluation.deepeval.scripts.validate_goldens import validate


@pytest.fixture
def draft(tmp_path):
    for name in ("raw", "processed"):
        (tmp_path / name).mkdir()
    pdf = tmp_path / "raw/fixture.pdf"
    pdf.write_bytes(b"test document")
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    passage = "L'intervalle de test est de huit millisecondes."
    row = {
        "source_file": pdf.name,
        "course": "fixture",
        "page_start": 2,
        "page_end": 3,
        "document_id": digest,
        "chunk_index": 0,
        "text": passage,
        "id": str(uuid5(NAMESPACE_URL, f"{digest}|0|{passage}")),
    }
    (tmp_path / "processed/chunks.jsonl").write_text(json.dumps(row), "utf8")
    return {
        "id": "g001",
        "topic": "timing",
        "course": "fixture",
        "language": "fr",
        "category": "factual",
        "difficulty": "easy",
        "question": "Quel intervalle ?",
        "expected_answer": "Huit millisecondes.",
        "expected_concepts": ["8 ms"],
        "answerable": True,
        "verified": False,
        "evidence": [{"source_file": pdf.name, "pdf_page": 3, "passage": "L’intervalle de test"}],
    }


def test_schema_and_templates():
    schema = json.loads((DIRECTORY / "golden.schema.json").read_text("utf8"))
    assert schema.pop("$schema").endswith("2020-12/schema")
    generated = GOLDEN.json_schema()
    # This OpenAPI extension varies between Pydantic versions. JSON Schema uses oneOf.
    generated.pop("discriminator")
    assert schema == generated
    for name in ("golden", "unanswerable", "conversation"):
        template = (DIRECTORY / f"{name}_template.jsonl").read_text("utf8")
        assert json.loads(template)["verified"] is False
        with pytest.raises(ValueError):
            GOLDEN.validate_json(template)


def test_frozen_split_integrity(tmp_path, draft):
    draft["verified"] = True
    corpus = Corpus(tmp_path)
    case = corpus.check(GOLDEN.validate_python(draft), draft=True)
    raw = GOLDEN.dump_json(case) + b"\n"
    schema = (DIRECTORY / "golden.schema.json").read_bytes()
    manifest = {
        "version": "v1",
        "schema_sha256": hashlib.sha256(schema).hexdigest(),
        "corpus_ids_sha256": hashlib.sha256(next(iter(corpus.rows)).encode()).hexdigest(),
        "splits": {"dev": {"sha256": hashlib.sha256(raw).hexdigest(), "count": 1}},
    }
    file = tmp_path / "dev_goldens.jsonl"
    file.write_bytes(raw)
    metadata = tmp_path / "manifest.json"
    metadata.write_text(json.dumps(manifest), "utf8")
    assert load_frozen(folder=tmp_path, data=tmp_path) == [case]
    file.write_bytes(raw + raw)
    with pytest.raises(ValueError, match="changed dev records"):
        load_frozen(folder=tmp_path, data=tmp_path)
    file.write_bytes(raw)
    manifest["corpus_ids_sha256"] = "0" * 64
    metadata.write_text(json.dumps(manifest), "utf8")
    with pytest.raises(ValueError, match="corpus changed"):
        load_frozen(folder=tmp_path, data=tmp_path)


def test_review_and_split_integrity(draft, tmp_path):
    corpus = Corpus(tmp_path)
    path = tmp_path / "draft.json"
    target = tmp_path / "dev_goldens.jsonl"

    def check(**kwargs):
        path.write_text(json.dumps(draft), "utf8")
        validate(tmp_path, corpus, path, **kwargs)

    check()
    with pytest.raises(ValueError, match="Human review"):
        check(add=True)
    assert not target.exists()
    draft["verified"] = True
    check(add=True)
    data = target.read_bytes()
    evidence = json.loads(data)["evidence"][0]
    assert evidence["chunk_id"] in corpus.rows
    assert evidence["document_id"] in corpus.pdfs
    with pytest.raises(ValueError, match="duplicate"):
        check(add=True)
    draft.update(id="g002", question="What interval?", language="en")
    with pytest.raises(ValueError, match="topics"):
        check(split="test", add=True)
    draft["topic"] = "other"
    with pytest.raises(ValueError, match="shared evidence"):
        check(split="test", add=True)
    assert target.read_bytes() == data
    assert not (tmp_path / "test_goldens.jsonl").exists()


def test_refusal_memory_and_output_separation(draft, tmp_path):
    draft.update(answerable=False, notes="Out of scope", expected_answer="Absent du cours.")
    with pytest.raises(ValueError):
        GOLDEN.validate_python(draft)
    draft.update(evidence=[], expected_concepts=[], history=[{"user": "Test", "assistant": "OK"}])
    Corpus(tmp_path).check(GOLDEN.validate_python(draft), draft=True)
    for field in ("actual_output", "retrieval_context", "scores", "rewritten_query"):
        with pytest.raises(ValueError):
            GOLDEN.validate_python({**draft, field: "forbidden"})
    with pytest.raises(ValueError):
        GOLDEN.validate_python({**draft, "notes": ""})


def test_incorrect_ambiguous_or_stale_evidence(draft, tmp_path):
    corpus = Corpus(tmp_path)
    case = GOLDEN.validate_python(draft)
    ref = case.evidence[0]
    for updates in ({"pdf_page": 1}, {"passage": "Mismatched phrase"}, {"chunk_id": "0" * 36}):
        with pytest.raises(ValueError, match="0 matching"):
            corpus.resolve(case.course, ref.model_copy(update=updates), draft=True)
    with pytest.raises(ValueError, match="resolved IDs"):
        corpus.resolve(case.course, ref, draft=False)
    corpus.rows["duplicate"] = next(iter(corpus.rows.values()))
    with pytest.raises(ValueError, match="2 matching"):
        corpus.check(case, draft=True)
    (tmp_path / "raw/fixture.pdf").write_bytes(b"new revision")
    with pytest.raises(ValueError, match="changed PDF"):
        Corpus(tmp_path).check(case, draft=True)
