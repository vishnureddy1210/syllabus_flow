import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.schemas.revision import (
    RevisionCompleteRequest,
    RevisionCreate,
    RevisionDashboardOut,
    RevisionOut,
    RevisionUpdate,
)
from app.services.revision_service import revision_service

router = APIRouter(prefix="/revisions", tags=["revisions"])


@router.get("/dashboard", response_model=RevisionDashboardOut)
async def get_revision_dashboard(
    local_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RevisionDashboardOut:
    return await revision_service.get_revision_dashboard(
        db, current_user.id, today_override=local_date
    )


@router.post("", response_model=RevisionOut, status_code=status.HTTP_201_CREATED)
async def create_revision(
    payload: RevisionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RevisionOut:
    return await revision_service.create_revision(db, current_user.id, payload)


@router.patch("/{revision_id}", response_model=RevisionOut)
async def update_revision(
    revision_id: uuid.UUID,
    payload: RevisionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RevisionOut:
    return await revision_service.update_revision(db, current_user.id, revision_id, payload)


@router.patch("/{revision_id}/complete", response_model=RevisionOut)
async def complete_revision(
    revision_id: uuid.UUID,
    payload: RevisionCompleteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RevisionOut:
    return await revision_service.complete_revision(db, current_user.id, revision_id, payload)


@router.delete("/{revision_id}")
async def delete_revision(
    revision_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await revision_service.delete_revision(db, current_user.id, revision_id)
