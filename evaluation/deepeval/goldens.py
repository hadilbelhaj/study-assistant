"""Local course references. No application outputs, model imports or network calls."""

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

DIRECTORY = Path(__file__).resolve().parent / "datasets/golden"
DATA = Path(__file__).resolve().parents[2] / "data"
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"\S")]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Turn(Record):
    user: Text
    assistant: Text


class Evidence(Record):
    source_file: Annotated[Text, Field(pattern=r"^[^/\\]+\.pdf$")]
    pdf_page: int = Field(ge=1)
    passage: Annotated[Text, Field(min_length=12)]
    document_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    chunk_id: str | None = Field(default=None, pattern=r"^[a-f0-9-]{36}$")


class Question(Record):
    id: str = Field(pattern=r"^g[0-9]{3,}$")
    topic: Text
    course: Text
    language: Literal["fr", "en"]
    category: Literal[
        "factual", "conceptual", "comparative", "terminology", "reasoning", "paraphrase"
    ]
    difficulty: Literal["easy", "medium", "hard"]
    question: Text
    expected_answer: Text
    expected_concepts: list[Text]
    evidence: list[Evidence]
    history: list[Turn] = Field(default_factory=list)
    notes: str = ""
    verified: bool


class Answerable(Question):
    answerable: Literal[True]
    expected_concepts: list[Text] = Field(min_length=1)
    evidence: list[Evidence] = Field(min_length=1)


class Unanswerable(Question):
    answerable: Literal[False]
    expected_concepts: list[Text] = Field(max_length=0)
    evidence: list[Evidence] = Field(max_length=0)
    notes: Text


GOLDEN = TypeAdapter(Annotated[Answerable | Unanswerable, Field(discriminator="answerable")])


def normalize(value: str) -> str:
    """Ignore PDF line wrapping, retaining accents, case and technical symbols."""
    return " ".join(unicodedata.normalize("NFC", value).replace("’", "'").split())


class Corpus:
    def __init__(self, data: Path):
        self.pdfs = {
            hashlib.sha256(path.read_bytes()).hexdigest(): path.name
            for path in (data / "raw").rglob("*.pdf")
        }
        self.rows = {}
        for path in (data / "processed").rglob("*.jsonl"):
            for line in path.read_text("utf-8").splitlines():
                row = json.loads(line)
                uid = row["id"]
                identity = f"{row['document_id']}|{row['chunk_index']}|{row['text']}"
                if str(uuid5(NAMESPACE_URL, identity)) != uid or uid in self.rows:
                    raise ValueError(f"Invalid or repeated chunk ID in {path.name}: {uid}")
                self.rows[uid] = row
        if not self.rows or not self.pdfs:
            raise ValueError("Local PDFs and processed JSONL files are required.")
        self.courses = {row["course"] for row in self.rows.values()}

    def resolve(self, course: str, ref: Evidence, *, draft: bool) -> Evidence:
        if not draft and not (ref.chunk_id and ref.document_id):
            raise ValueError("Saved evidence needs both resolved IDs.")
        matches = [
            row
            for row in self.rows.values()
            if row["course"] == course
            and row["source_file"] == ref.source_file
            and row["page_start"] <= ref.pdf_page <= row["page_end"]
            and normalize(ref.passage) in normalize(row["text"])
            and (not ref.chunk_id or row["id"] == ref.chunk_id)
            and (not ref.document_id or row["document_id"] == ref.document_id)
        ]
        if len(matches) != 1:
            raise ValueError(
                f"{ref.source_file} p. {ref.pdf_page}: {len(matches)} matching chunks. "
                "Check the page, exact wording and saved IDs. Extend ambiguous excerpts."
            )
        row = matches[0]
        if self.pdfs.get(row["document_id"]) != ref.source_file:
            raise ValueError(f"Missing or changed PDF: {ref.source_file}")
        return ref.model_copy(update={"document_id": row["document_id"], "chunk_id": row["id"]})

    def check(self, case: Question, *, draft: bool = False) -> Question:
        if case.course not in self.courses:
            raise ValueError(f"Unknown course. Choose from {sorted(self.courses)}")
        if not draft and case.id == "g000":
            raise ValueError("g000 is reserved for the illustration.")
        if not draft and not case.verified:
            raise ValueError("Human review is required before saving.")
        refs = [self.resolve(case.course, e, draft=draft) for e in case.evidence]
        keys = {(r.chunk_id, r.pdf_page, normalize(r.passage)) for r in refs}
        if len(keys) != len(refs):
            raise ValueError("Repeated evidence.")
        return case.model_copy(update={"evidence": refs})


def check_splits(splits: dict[str, list[Question]]) -> None:
    ids, questions, topics, chunks = set(), set(), {}, {}
    for split, cases in splits.items():
        for case in cases:
            key = normalize(case.question).casefold()
            if case.id in ids or key in questions:
                raise ValueError(f"{case.id}: duplicate ID or question.")
            ids.add(case.id)
            questions.add(key)
            if topics.setdefault(normalize(case.topic).casefold(), split) != split:
                raise ValueError(f"{case.id}: keep related topics in one split.")
            for ref in case.evidence:
                if chunks.setdefault(ref.chunk_id, split) != split:
                    raise ValueError(f"{case.id}: shared evidence across dev and test.")


def load_frozen(
    split: Literal["dev", "test"] = "dev",
    *,
    folder: Path = DIRECTORY / "local/v1",
    data: Path = DATA,
) -> list[Question]:
    """Read one approved split and reject changed references or local corpus drift."""
    if split not in ("dev", "test"):
        raise ValueError("Choose dev or test.")
    manifest = json.loads((folder / "manifest.json").read_text("utf8"))
    entry = manifest["splits"][split]
    raw = (folder / f"{split}_goldens.jsonl").read_bytes()
    if manifest["version"] != "v1" or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError(f"Unexpected dataset version or changed {split} records.")
    schema = (DIRECTORY / "golden.schema.json").read_bytes()
    if hashlib.sha256(schema).hexdigest() != manifest["schema_sha256"]:
        raise ValueError("The golden schema changed since approval.")
    corpus = Corpus(data)
    ids = "\n".join(sorted(corpus.rows)).encode()
    if hashlib.sha256(ids).hexdigest() != manifest["corpus_ids_sha256"]:
        raise ValueError("The local chunk corpus changed since approval.")
    cases = [corpus.check(GOLDEN.validate_json(line)) for line in raw.splitlines()]
    if not cases or len(cases) != entry["count"]:
        raise ValueError(f"Incomplete {split} dataset.")
    check_splits({split: cases})
    return cases
