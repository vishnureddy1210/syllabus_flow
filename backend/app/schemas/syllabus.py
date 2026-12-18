from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TopicTreeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID
    unit_id: uuid.UUID
    chapter_id: uuid.UUID | None = None
    parent_topic_id: uuid.UUID | None = None
    title: str
    description: str | None = None
    original_numbering: str | None = None
    item_type: str
    status: str
    priority: str
    difficulty: str
    estimated_hours: Decimal | None = None
    hierarchy_level: int
    display_order: int
    is_ai_extracted: bool
    is_verified: bool
    needs_verification: bool
    verification_reason: str | None = None
    is_potential_duplicate: bool
    source_page: int | None = None
    source_text: str | None = None
    is_deleted: bool
    deleted_at: datetime | None = None
    deleted_batch_id: uuid.UUID | None = None
    subtopics: list[TopicTreeOut] = Field(default_factory=list)


TopicTreeOut.model_rebuild()


class ChapterTreeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID
    unit_id: uuid.UUID
    chapter_number: int
    title: str
    description: str | None = None
    topics: list[TopicTreeOut] = Field(default_factory=list)


class UnitTreeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID
    unit_number: int
    title: str
    description: str | None = None
    weightage_percent: Decimal | None = None
    chapters: list[ChapterTreeOut] = Field(default_factory=list)
    topics: list[TopicTreeOut] = Field(default_factory=list)


class SubjectTreeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    semester_id: uuid.UUID | None = None
    syllabus_document_id: uuid.UUID | None = None
    code: str | None = None
    name: str
    credits: Decimal | None = None
    color_hex: str | None = None
    instructor: str | None = None
    units: list[UnitTreeOut] = Field(default_factory=list)


class SubjectSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    semester_id: uuid.UUID | None = None
    syllabus_document_id: uuid.UUID | None = None
    code: str | None = None
    name: str
    credits: Decimal | None = None
    color_hex: str | None = None
    instructor: str | None = None
    created_at: datetime
    updated_at: datetime


class SyllabusDraftOut(BaseModel):
    document_id: uuid.UUID
    processing_status: str
    original_filename: str
    subjects: list[SubjectTreeOut] = Field(default_factory=list)
    audit_report: dict[str, Any] | None = None


class SubjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    code: str | None = Field(default=None, max_length=64)
    credits: Decimal | None = Field(default=None, ge=0, le=30)
    color_hex: str | None = Field(default=None, max_length=16)
    instructor: str | None = Field(default=None, max_length=255)


class UnitUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    unit_number: int | None = Field(default=None, ge=1)
    description: str | None = None
    weightage_percent: Decimal | None = Field(default=None, ge=0, le=100)


class ChapterUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    chapter_number: int | None = Field(default=None, ge=1)
    description: str | None = None


class TopicCreate(BaseModel):
    subject_id: uuid.UUID
    unit_id: uuid.UUID
    chapter_id: uuid.UUID | None = None
    parent_topic_id: uuid.UUID | None = None
    title: str = Field(..., min_length=1, max_length=512)
    description: str | None = None
    original_numbering: str | None = Field(default=None, max_length=64)
    item_type: Literal[
        "topic", "subtopic", "practical", "lab", "assignment", "learning_outcome"
    ] = "topic"
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    estimated_hours: Decimal | None = Field(default=None, ge=0, le=500)


class TopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=512)
    description: str | None = None
    original_numbering: str | None = Field(default=None, max_length=64)
    item_type: Literal[
        "topic", "subtopic", "practical", "lab", "assignment", "learning_outcome"
    ] | None = None
    status: Literal[
        "not_started", "in_progress", "completed", "needs_revision", "skipped"
    ] | None = None
    priority: Literal["low", "medium", "high", "critical"] | None = None
    difficulty: Literal["easy", "medium", "hard"] | None = None
    estimated_hours: Decimal | None = Field(default=None, ge=0, le=500)
    is_verified: bool | None = None
    needs_verification: bool | None = None
    verification_reason: str | None = None
    is_potential_duplicate: bool | None = None


class TopicParentScope(BaseModel):
    unit_id: uuid.UUID
    chapter_id: uuid.UUID | None = None
    parent_topic_id: uuid.UUID | None = None


class TopicReorderRequest(BaseModel):
    parent_scope: TopicParentScope
    ordered_topic_ids: list[uuid.UUID] = Field(..., min_length=1)


class TopicMoveRequest(BaseModel):
    target_subject_id: uuid.UUID
    target_unit_id: uuid.UUID
    target_chapter_id: uuid.UUID | None = None
    target_parent_topic_id: uuid.UUID | None = None
    target_display_order: int | None = Field(default=None, ge=0)
