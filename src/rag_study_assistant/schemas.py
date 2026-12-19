from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Chunk(BaseModel):
    id: UUID
    document_id: str

    text: str = Field(min_length=1)

    course: str
    study_year: str
    semester: Literal["S1", "S2"]

    lecture: str
    doc_type: Literal["lecture", "exercise", "exam"]
    language: Literal["fr", "en"]

    source_file: str

    page_start: int | None
    page_end: int | None

    section: str | None
    chunk_index: int


class EvaluationExample(BaseModel):
    id: str
    question: str = Field(min_length=1)

    course: str
    study_year: str
    semester: Literal["S1", "S2"]

    answerable: bool = True
    relevant_chunk_ids: list[str]

    @model_validator(mode="after")
    def validate_labels(self) -> "EvaluationExample":
        if bool(self.relevant_chunk_ids) != self.answerable:
            raise ValueError("Only answerable questions must have relevant chunk IDs")
        return self
