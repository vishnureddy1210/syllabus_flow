import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import AcademicProfile, AcademicYear, Semester, User
from app.repositories.base import UserScopedRepository

router = APIRouter(tags=["profile"])


class AcademicProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    institution_name: str | None = None
    degree_program: str | None = None
    branch_or_major: str | None = None
    current_semester_number: int | None = None
    target_gpa: Decimal | None = None
    daily_study_hours_target: Decimal
    timezone: str
    preferences: dict[str, Any]
    default_daily_hours: float = 2.0
    default_revision_frequency_days: int = 7
    default_topic_minutes: int = 45
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _populate_study_preferences(self) -> "AcademicProfileResponse":
        prefs = self.preferences or {}
        self.default_daily_hours = float(
            prefs.get("default_daily_hours", float(self.daily_study_hours_target or 2.0))
        )
        self.default_revision_frequency_days = int(
            prefs.get("default_revision_frequency_days", 7)
        )
        self.default_topic_minutes = int(prefs.get("default_topic_minutes", 45))
        return self


class AcademicProfileUpdate(BaseModel):
    institution_name: str | None = Field(default=None, max_length=255)
    degree_program: str | None = Field(default=None, max_length=255)
    branch_or_major: str | None = Field(default=None, max_length=255)
    current_semester_number: int | None = Field(default=None, ge=1, le=20)
    target_gpa: Decimal | None = Field(default=None, ge=0, le=10)
    daily_study_hours_target: Decimal | None = Field(default=None, gt=0, le=24)
    timezone: str | None = Field(default=None, max_length=64)
    preferences: dict[str, Any] | None = None
    default_daily_hours: float | None = Field(default=None, ge=0.5, le=16.0)
    default_revision_frequency_days: int | None = Field(default=None, ge=1, le=90)
    default_topic_minutes: int | None = Field(default=None, ge=10, le=240)


class AcademicYearCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False


class AcademicYearUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None


class AcademicYearOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool
    created_at: datetime
    updated_at: datetime


class SemesterCreate(BaseModel):
    academic_year_id: uuid.UUID
    name: str = Field(..., min_length=1, max_length=100)
    semester_number: int | None = Field(default=None, ge=1, le=20)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool = False


class SemesterUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    semester_number: int | None = Field(default=None, ge=1, le=20)
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool | None = None


class SemesterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    academic_year_id: uuid.UUID
    name: str
    semester_number: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    is_current: bool
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------
# Academic Profile
# ------------------------------------------------------------------


@router.get("/profile", response_model=AcademicProfileResponse)
async def get_profile(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AcademicProfile:
    """Get the current user's academic profile."""
    repo = UserScopedRepository(db, AcademicProfile, current_user.id)
    profiles = await repo.list_all(limit=1)
    if not profiles:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Academic profile not found",
        )
    return profiles[0]


@router.put("/profile", response_model=AcademicProfileResponse)
async def update_profile(
    payload: AcademicProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AcademicProfile:
    """Update the current user's academic profile."""
    repo = UserScopedRepository(db, AcademicProfile, current_user.id)
    profiles = await repo.list_all(limit=1)
    update_data = payload.model_dump(exclude_unset=True)

    pref_keys = (
        "default_daily_hours",
        "default_revision_frequency_days",
        "default_topic_minutes",
    )
    pref_updates = {k: update_data.pop(k) for k in pref_keys if k in update_data}
    if "default_daily_hours" in pref_updates and pref_updates["default_daily_hours"] is not None:
        update_data["daily_study_hours_target"] = Decimal(str(pref_updates["default_daily_hours"]))

    if not profiles:
        merged_prefs = dict(update_data.get("preferences") or {})
        merged_prefs.update({k: v for k, v in pref_updates.items() if v is not None})
        update_data["preferences"] = merged_prefs
        profile = await repo.create(**update_data)
    else:
        existing_prefs = dict(profiles[0].preferences or {})
        if "preferences" in update_data and isinstance(update_data["preferences"], dict):
            existing_prefs.update(update_data["preferences"])
        existing_prefs.update({k: v for k, v in pref_updates.items() if v is not None})
        if pref_updates:
            update_data["preferences"] = existing_prefs
        updated = await repo.update(profiles[0].id, **update_data)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Academic profile not found",
            )
        profile = updated

    await db.commit()
    await db.refresh(profile)
    return profile


# ------------------------------------------------------------------
# Academic Years CRUD
# ------------------------------------------------------------------


@router.get("/academic-years", response_model=list[AcademicYearOut])
async def list_academic_years(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AcademicYear]:
    stmt = (
        select(AcademicYear)
        .where(AcademicYear.user_id == current_user.id)
        .order_by(AcademicYear.start_date.desc().nullslast(), AcademicYear.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


@router.post("/academic-years", response_model=AcademicYearOut, status_code=status.HTTP_201_CREATED)
async def create_academic_year(
    payload: AcademicYearCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AcademicYear:
    repo = UserScopedRepository(db, AcademicYear, current_user.id)
    created = await repo.create(**payload.model_dump())
    await db.commit()
    await db.refresh(created)
    return created


@router.patch("/academic-years/{year_id}", response_model=AcademicYearOut)
async def update_academic_year(
    year_id: uuid.UUID,
    payload: AcademicYearUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AcademicYear:
    repo = UserScopedRepository(db, AcademicYear, current_user.id)
    updated = await repo.update(year_id, **payload.model_dump(exclude_unset=True))
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Academic year not found",
        )
    await db.commit()
    await db.refresh(updated)
    return updated


@router.delete("/academic-years/{year_id}")
async def delete_academic_year(
    year_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = UserScopedRepository(db, AcademicYear, current_user.id)
    deleted = await repo.delete(year_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Academic year not found",
        )
    await db.commit()
    return {"deleted": True, "id": str(year_id)}


# ------------------------------------------------------------------
# Semesters CRUD
# ------------------------------------------------------------------


@router.get("/semesters", response_model=list[SemesterOut])
async def list_semesters(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Semester]:
    stmt = (
        select(Semester)
        .where(Semester.user_id == current_user.id)
        .order_by(Semester.semester_number.asc().nullslast(), Semester.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


@router.post("/semesters", response_model=SemesterOut, status_code=status.HTTP_201_CREATED)
async def create_semester(
    payload: SemesterCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Semester:
    year_repo = UserScopedRepository(db, AcademicYear, current_user.id)
    if await year_repo.get_by_id(payload.academic_year_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Academic year not found",
        )
    repo = UserScopedRepository(db, Semester, current_user.id)
    created = await repo.create(**payload.model_dump())
    await db.commit()
    await db.refresh(created)
    return created


@router.patch("/semesters/{semester_id}", response_model=SemesterOut)
async def update_semester(
    semester_id: uuid.UUID,
    payload: SemesterUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Semester:
    repo = UserScopedRepository(db, Semester, current_user.id)
    updated = await repo.update(semester_id, **payload.model_dump(exclude_unset=True))
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Semester not found",
        )
    await db.commit()
    await db.refresh(updated)
    return updated


@router.delete("/semesters/{semester_id}")
async def delete_semester(
    semester_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    repo = UserScopedRepository(db, Semester, current_user.id)
    deleted = await repo.delete(semester_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Semester not found",
        )
    await db.commit()
    return {"deleted": True, "id": str(semester_id)}
