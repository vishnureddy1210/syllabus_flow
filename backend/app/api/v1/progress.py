import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.schemas.progress import (
    OverallProgressOut,
    SubjectProgressOut,
    UnitProgressOut,
)
from app.services.progress_service import progress_service

router = APIRouter(prefix="/progress", tags=["progress"])


@router.get("/overview", response_model=OverallProgressOut)
async def get_progress_overview(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OverallProgressOut:
    """Return overall syllabus progress across all active subjects."""
    return await progress_service.get_overview(db, current_user.id)


@router.get("/subjects", response_model=list[SubjectProgressOut])
async def get_subjects_progress(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SubjectProgressOut]:
    """Return per-subject progress breakdown."""
    return await progress_service.list_subject_progress(db, current_user.id)


@router.get("/units/{subject_id}", response_model=list[UnitProgressOut])
async def get_units_progress(
    subject_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UnitProgressOut]:
    """Return per-unit progress breakdown for an owned subject."""
    return await progress_service.list_unit_progress(db, current_user.id, subject_id)
