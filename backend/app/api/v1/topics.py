import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.topic_assist import (
    TopicAssistRequest,
    TopicAssistResponse,
    topic_assist_service,
)
from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.models.all_models import Subject, SyllabusUnit, Topic, User
from app.schemas.progress import (
    TopicHistoryOut,
    TopicNoteOut,
    TopicNoteUpsert,
    TopicStatusResponse,
    TopicStatusUpdate,
    TopicTrackingOut,
    TopicTrackingUpdate,
)
from app.schemas.syllabus import (
    TopicCreate,
    TopicMoveRequest,
    TopicReorderRequest,
    TopicTreeOut,
    TopicUpdate,
)
from app.services.progress_service import progress_service
from app.services.syllabus_service import syllabus_service

router = APIRouter(prefix="/topics", tags=["topics"])


@router.post("", response_model=TopicTreeOut, status_code=status.HTTP_201_CREATED)
async def create_topic(
    payload: TopicCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Create a manually added topic or subtopic."""
    return await syllabus_service.create_topic(db, current_user.id, payload)


@router.post("/reorder", response_model=list[TopicTreeOut])
async def reorder_topics(
    payload: TopicReorderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Atomically reorder sibling topics within a parent scope."""
    return await syllabus_service.reorder_topics(db, current_user.id, payload)


@router.patch("/{topic_id}", response_model=TopicTreeOut)
async def update_topic(
    topic_id: uuid.UUID,
    payload: TopicUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Inline-edit a topic and optionally clear verification flags."""
    return await syllabus_service.update_topic(db, current_user.id, topic_id, payload)


@router.delete("/{topic_id}")
async def soft_delete_topic(
    topic_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Soft-delete a topic and all its descendants with a shared deleted_batch_id."""
    return await syllabus_service.soft_delete_topic(db, current_user.id, topic_id)


@router.post("/{topic_id}/restore")
async def restore_topic(
    topic_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Restore a soft-deleted topic, its batch descendants, and any deleted ancestors."""
    return await syllabus_service.restore_topic(db, current_user.id, topic_id)


@router.post("/{topic_id}/move", response_model=TopicTreeOut)
async def move_topic(
    topic_id: uuid.UUID,
    payload: TopicMoveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Transactionally move/reparent a topic and cascade lineage to its descendants."""
    return await syllabus_service.move_topic(db, current_user.id, topic_id, payload)


@router.patch("/{topic_id}/status", response_model=TopicStatusResponse)
async def update_topic_status(
    topic_id: uuid.UUID,
    payload: TopicStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TopicStatusResponse:
    """Transition a topic's status, record history, and return recalculated progress."""
    return await progress_service.update_topic_status(db, current_user.id, topic_id, payload)


@router.patch("/{topic_id}/tracking", response_model=TopicTrackingOut)
async def update_topic_tracking(
    topic_id: uuid.UUID,
    payload: TopicTrackingUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TopicTrackingOut:
    """Update topic priority, difficulty rating, and estimated/actual study minutes."""
    return await progress_service.update_topic_tracking(db, current_user.id, topic_id, payload)


@router.get("/{topic_id}/history", response_model=list[TopicHistoryOut])
async def get_topic_history(
    topic_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TopicHistoryOut]:
    """Return status transition history for an owned topic (newest first)."""
    return await progress_service.get_topic_history(db, current_user.id, topic_id)


@router.get("/{topic_id}/notes", response_model=TopicNoteOut | None)
async def get_topic_note(
    topic_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TopicNoteOut | None:
    """Return the user's note for an owned topic."""
    return await progress_service.get_topic_note(db, current_user.id, topic_id)


@router.put("/{topic_id}/notes", response_model=TopicNoteOut)
async def upsert_topic_note(
    topic_id: uuid.UUID,
    payload: TopicNoteUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TopicNoteOut:
    """Create or update the user's note for an owned topic."""
    return await progress_service.upsert_topic_note(db, current_user.id, topic_id, payload)


@router.post("/{topic_id}/ai-assist", response_model=TopicAssistResponse)
@limiter.limit("15/hour")
async def topic_ai_assist(
    request: Request,
    topic_id: uuid.UUID,
    payload: TopicAssistRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TopicAssistResponse:
    """Generate a Gemini cheat-sheet or 5-question self-test for an owned topic."""
    stmt = (
        select(
            Topic.title.label("topic_title"),
            Subject.name.label("subject_name"),
            SyllabusUnit.title.label("unit_name"),
        )
        .select_from(Topic)
        .join(Subject, Topic.subject_id == Subject.id)
        .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
        .where(
            Topic.id == topic_id,
            Topic.user_id == current_user.id,
            Topic.is_deleted.is_(False),
        )
    )
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

    return await topic_assist_service.generate_assist(
        topic_id=topic_id,
        topic_title=row.topic_title,
        subject_name=row.subject_name,
        unit_name=row.unit_name,
        mode=payload.mode,
    )
