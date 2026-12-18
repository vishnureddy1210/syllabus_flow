from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class AnalyticsOverallOut(BaseModel):
    total_subjects: int
    total_units: int
    total_topics: int
    completed_topics: int
    in_progress_topics: int
    not_started_topics: int
    needs_revision_topics: int
    completion_percentage: float
    total_study_minutes: int
    completed_sessions_count: int


class SubjectCompletionItem(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    code: str | None = None
    color_hex: str | None = None
    total_topics: int
    completed_topics: int
    remaining_topics: int
    completion_percentage: float


class UnitCompletionItem(BaseModel):
    unit_id: uuid.UUID
    subject_id: uuid.UUID
    subject_name: str
    unit_number: int
    unit_name: str
    total_topics: int
    completed_topics: int
    completion_percentage: float


class PendingByStatus(BaseModel):
    not_started: int
    in_progress: int
    needs_revision: int


class PendingByPriority(BaseModel):
    high: int
    medium: int
    low: int


class PendingBySubjectItem(BaseModel):
    subject_name: str
    pending_count: int


class PendingDistributionOut(BaseModel):
    by_status: PendingByStatus
    by_priority: PendingByPriority
    by_subject: list[PendingBySubjectItem] = Field(default_factory=list)


class RevisionPerformanceOut(BaseModel):
    total_scheduled: int
    total_revisions_completed: int
    due_today: int
    overdue: int
    upcoming: int
    topics_needing_revision: int


class AnalyticsSummaryOut(BaseModel):
    overall: AnalyticsOverallOut
    subject_completion: list[SubjectCompletionItem] = Field(default_factory=list)
    unit_completion: list[UnitCompletionItem] = Field(default_factory=list)
    pending_distribution: PendingDistributionOut
    revision_performance: RevisionPerformanceOut


class DailyActivityPoint(BaseModel):
    date: str
    study_minutes: int
    sessions_completed: int
    topics_completed: int


class CompletionTrendPoint(BaseModel):
    date: str
    daily_completed: int
    cumulative_completed: int
