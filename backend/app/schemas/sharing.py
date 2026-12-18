from __future__ import annotations

import uuid
from decimal import Decimal

from pydantic import BaseModel, Field


class ShareLinkOut(BaseModel):
    share_token: str
    share_path: str


class SharedTopicOut(BaseModel):
    id: uuid.UUID
    title: str
    item_type: str
    hierarchy_level: int
    display_order: int
    estimated_minutes: int | None = None
    children: list[SharedTopicOut] = Field(default_factory=list)


class SharedChapterOut(BaseModel):
    id: uuid.UUID
    chapter_number: int
    title: str
    description: str | None = None
    topics: list[SharedTopicOut] = Field(default_factory=list)


class SharedUnitOut(BaseModel):
    id: uuid.UUID
    unit_number: int
    title: str
    description: str | None = None
    chapters: list[SharedChapterOut] = Field(default_factory=list)
    topics: list[SharedTopicOut] = Field(default_factory=list)


class SharedSyllabusOut(BaseModel):
    name: str
    code: str | None = None
    credits: Decimal | None = None
    units: list[SharedUnitOut] = Field(default_factory=list)


class CloneSyllabusOut(BaseModel):
    subject_id: uuid.UUID
    name: str
