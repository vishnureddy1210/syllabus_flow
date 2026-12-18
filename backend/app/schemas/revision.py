from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class RevisionCreate(BaseModel):
    topic_id: uuid.UUID
    next_revision_date: date
    frequency_days: int = Field(default=7, ge=1, le=365)
    notes: str | None = None


class RevisionUpdate(BaseModel):
    next_revision_date: date | None = None
    frequency_days: int | None = Field(default=None, ge=1, le=365)
    status: Literal["scheduled", "completed", "paused"] | None = None
    notes: str | None = None


class RevisionCompleteRequest(BaseModel):
    schedule_next: bool = True
    rating: Literal["hard", "good", "easy"] | None = None
    notes: str | None = None


class RevisionOut(BaseModel):
    id: uuid.UUID
    topic_id: uuid.UUID
    topic_title: str
    subject_name: str
    unit_name: str
    next_revision_date: date | None = None
    frequency_days: int
    interval_days: int = 1
    ease_factor: float = 2.5
    revision_count: int
    last_revised_at: datetime | None = None
    status: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class RevisionDashboardOut(BaseModel):
    due_today: list[RevisionOut] = Field(default_factory=list)
    overdue: list[RevisionOut] = Field(default_factory=list)
    upcoming: list[RevisionOut] = Field(default_factory=list)
    recently_revised: list[RevisionOut] = Field(default_factory=list)
