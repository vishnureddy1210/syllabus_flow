from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExamDateCreate(BaseModel):
    subject_id: uuid.UUID
    title: str = Field(..., min_length=1, max_length=255)
    exam_date: datetime
    exam_type: str = Field(default="exam", min_length=1, max_length=64)
    location: str | None = Field(default=None, max_length=255)
    notes: str | None = None


class ExamDateUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    exam_date: datetime | None = None
    exam_type: str | None = Field(default=None, min_length=1, max_length=64)
    location: str | None = Field(default=None, max_length=255)
    notes: str | None = None


class ExamDateOut(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    subject_name: str
    title: str
    exam_date: datetime
    exam_type: str
    location: str | None = None
    notes: str | None = None
    days_remaining: int
    created_at: datetime
    updated_at: datetime


class StudyPlanCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    subject_id: uuid.UUID | None = None
    start_date: date
    end_date: date
    daily_hours_target: float | None = Field(default=None, gt=0, le=24)


class StudyPlanUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    start_date: date | None = None
    end_date: date | None = None
    status: Literal["active", "completed", "paused", "archived"] | None = None
    daily_hours_target: float | None = Field(default=None, gt=0, le=24)


class StudyPlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID | None = None
    title: str
    start_date: date
    end_date: date
    status: str
    is_ai_generated: bool
    daily_hours_target: Decimal | None = None
    created_at: datetime
    updated_at: datetime


class GeneratePlanRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    subject_ids: list[uuid.UUID] | None = None
    start_date: date
    end_date: date
    daily_hours_target: float = Field(default=2.0, gt=0, le=24)
    include_needs_revision: bool = True


class StudySessionCreate(BaseModel):
    study_plan_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=255)
    scheduled_date: date
    planned_minutes: int = Field(default=45, ge=5, le=720)
    notes: str | None = None


class StudySessionUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    scheduled_date: date | None = None
    planned_minutes: int | None = Field(default=None, ge=5, le=720)
    status: Literal["planned", "in_progress", "completed", "skipped"] | None = None
    notes: str | None = None


class StudySessionCompleteRequest(BaseModel):
    actual_minutes: int | None = Field(default=None, ge=0, le=1440)


class FocusSessionLogRequest(BaseModel):
    topic_id: uuid.UUID
    duration_minutes: int = Field(..., ge=1, le=1440)
    notes: str | None = None


class CatchUpResponse(BaseModel):
    rescheduled_count: int
    updated_sessions: list[StudySessionOut] = Field(default_factory=list)


class StudySessionOut(BaseModel):
    id: uuid.UUID
    study_plan_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    title: str | None = None
    scheduled_date: date | None = None
    planned_minutes: int
    actual_minutes: int | None = None
    status: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    notes: str | None = None
    topic_title: str | None = None
    subject_name: str | None = None
    unit_name: str | None = None
    topic_status: str | None = None
    is_overdue: bool = False


class GeneratePlanResponse(BaseModel):
    plan: StudyPlanOut
    sessions: list[StudySessionOut] = Field(default_factory=list)
    estimated_completion_date: date | None = None
    total_topics_scheduled: int
    unscheduled_topics_count: int
    warning: str | None = None
