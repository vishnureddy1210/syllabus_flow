from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ItemType = Literal[
    "topic",
    "subtopic",
    "practical",
    "lab",
    "assignment",
    "learning_outcome",
]

DocumentType = Literal["syllabus", "study_guide", "other"]


class ExtractedTopic(BaseModel):
    title: str = Field(..., min_length=1)
    original_numbering: str | None = None
    item_type: ItemType = "topic"
    source_page: int = Field(..., ge=1)
    source_text: str = Field(..., min_length=1)
    extraction_confidence: float = Field(..., ge=0.0, le=1.0)
    needs_verification: bool = False
    verification_reason: str | None = None
    is_potential_duplicate: bool = False
    subtopics: list[ExtractedTopic] = Field(default_factory=list)


ExtractedTopic.model_rebuild()


class ExtractedChapter(BaseModel):
    name: str = Field(..., min_length=1)
    chapter_number: int | None = None
    source_page: int | None = Field(default=None, ge=1)
    topics: list[ExtractedTopic] = Field(default_factory=list)


class ExtractedUnit(BaseModel):
    name: str = Field(..., min_length=1)
    unit_number: int | None = None
    description: str | None = None
    source_page: int | None = Field(default=None, ge=1)
    chapters: list[ExtractedChapter] = Field(default_factory=list)
    topics: list[ExtractedTopic] = Field(default_factory=list)


class ExtractedSubject(BaseModel):
    name: str = Field(..., min_length=1)
    code: str | None = None
    credits: float | None = None
    units: list[ExtractedUnit] = Field(default_factory=list)


class ChunkExtractionResult(BaseModel):
    is_syllabus: bool = True
    document_type: DocumentType = "syllabus"
    rejection_reason: str | None = None
    subjects: list[ExtractedSubject] = Field(default_factory=list)
    unclassified_warnings: list[str] = Field(default_factory=list)
