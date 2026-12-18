import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.schemas.progress import SearchResultOut, SearchSortLiteral
from app.services.progress_service import progress_service

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResultOut)
async def search_topics(
    q: str | None = Query(default=None),
    subject_id: uuid.UUID | None = Query(default=None),
    unit_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    difficulty: str | None = Query(default=None),
    needs_revision_only: bool = Query(default=False),
    sort: SearchSortLiteral = Query(default="syllabus_order"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchResultOut:
    """Global search and filtering across subjects, units, chapters, topics, and notes."""
    return await progress_service.search_topics(
        session=db,
        user_id=current_user.id,
        q=q,
        subject_id=subject_id,
        unit_id=unit_id,
        status_filter=status,
        priority=priority,
        difficulty=difficulty,
        needs_revision_only=needs_revision_only,
        sort=sort,
        limit=limit,
        offset=offset,
    )
