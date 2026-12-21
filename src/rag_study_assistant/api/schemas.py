"""Request and response models for the chat API."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    conversation_id: UUID | None = None
    regenerate_message_id: int | None = Field(default=None, gt=0)


class SourceResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    chunk_id: str | None = None
    chunk_ids: list[str] = Field(default_factory=list)
    course: str | None = None
    lecture: str | None = None
    section: str | None = None
    source_file: str | None = None
    page_start: int | None = None
    page_end: int | None = None


class ChatResponse(BaseModel):
    conversation_id: UUID
    message_id: int | None = None
    answer: str
    sources: list[SourceResponse] = Field(default_factory=list)


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    updated_at: int
    expires_at: int


class SavedMessage(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    sources: list[SourceResponse]
    created_at: int
