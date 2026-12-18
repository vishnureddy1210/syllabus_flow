from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TopicStatusLiteral = Literal["not_started", "in_progress", "completed", "needs_revision"]
TopicPriorityLiteral = Literal["low", "medium", "high"]
SearchSortLiteral = Literal[
    "syllabus_order",
    "alphabetical",
    "recently_updated",
    "priority",
    "status",
]


class TopicHighlightOut(BaseModel):
    id: uuid.UUID
    title: str
    subject_id: uuid.UUID
    subject_name: str
    unit_id: uuid.UUID
    unit_name: str
    status: str
    completed_at: datetime | None = None
    updated_at: datetime


class OverallProgressOut(BaseModel):
    total_subjects: int
    total_units: int
    total_topics: int
    completed_topics: int
    in_progress_topics: int
    not_started_topics: int
    needs_revision_topics: int
    pending_topics: int
    completion_percentage: float
    recently_completed: list[TopicHighlightOut] = Field(default_factory=list)
    needs_revision_list: list[TopicHighlightOut] = Field(default_factory=list)


class SubjectProgressOut(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    code: str | None = None
    color_hex: str | None = None
    total_units: int
    total_topics: int
    completed_topics: int
    remaining_topics: int
    in_progress_topics: int
    needs_revision_topics: int
    completion_percentage: float


class UnitProgressOut(BaseModel):
    unit_id: uuid.UUID
    unit_number: int
    unit_name: str
    total_topics: int
    completed_topics: int
    remaining_topics: int
    completion_percentage: float


class TopicStatusUpdate(BaseModel):
    status: TopicStatusLiteral


class TopicStatusResponse(BaseModel):
    topic_id: uuid.UUID
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    unit_progress: UnitProgressOut
    subject_progress: SubjectProgressOut
    overall_progress: OverallProgressOut


class TopicTrackingUpdate(BaseModel):
    priority: TopicPriorityLiteral | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    estimated_minutes: int | None = Field(default=None, ge=0)
    actual_minutes: int | None = Field(default=None, ge=0)


class TopicTrackingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    priority: str
    difficulty: str
    difficulty_rating: int | None = None
    estimated_minutes: int | None = None
    actual_minutes: int | None = None
    updated_at: datetime


class TopicNoteUpsert(BaseModel):
    content: str
    title: str | None = Field(default=None, max_length=255)


class TopicNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic_id: uuid.UUID
    title: str | None = None
    content: str
    created_at: datetime
    updated_at: datetime


class TopicHistoryOut(BaseModel):
    id: uuid.UUID
    previous_status: str | None = None
    new_status: str
    changed_at: datetime


class SearchTopicItem(BaseModel):
    id: uuid.UUID
    title: str
    original_numbering: str | None = None
    item_type: str
    status: str
    priority: str
    difficulty: str
    difficulty_rating: int | None = None
    estimated_minutes: int | None = None
    actual_minutes: int | None = None
    subject_id: uuid.UUID
    subject_name: str
    unit_id: uuid.UUID
    unit_name: str
    chapter_id: uuid.UUID | None = None
    chapter_name: str | None = None
    note_snippet: str | None = None
    source_page: int | None = None
    updated_at: datetime


class SearchResultOut(BaseModel):
    items: list[SearchTopicItem] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
