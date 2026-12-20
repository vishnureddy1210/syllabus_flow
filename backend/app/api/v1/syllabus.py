import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.schemas.sharing import CloneSyllabusOut, SharedSyllabusOut, ShareLinkOut
from app.schemas.syllabus import (
    ChapterTreeOut,
    ChapterUpdate,
    SubjectSummaryOut,
    SubjectTreeOut,
    SubjectUpdate,
    SyllabusDraftOut,
    UnitTreeOut,
    UnitUpdate,
)
from app.services.sharing_service import sharing_service
from app.services.syllabus_service import syllabus_service

router = APIRouter(tags=["syllabus"])


@router.get("/syllabus/{document_id}/draft", response_model=SyllabusDraftOut)
async def get_syllabus_draft(
    document_id: uuid.UUID,
    include_deleted: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SyllabusDraftOut:
    """Return the nested syllabus tree and advisory audit report for a document."""
    return await syllabus_service.get_document_draft(
        db, current_user.id, document_id, include_deleted=include_deleted
    )


@router.post("/syllabus/{document_id}/confirm")
async def confirm_syllabus(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Explicitly confirm a reviewed syllabus document."""
    return await syllabus_service.confirm_document(db, current_user.id, document_id)


@router.get("/subjects", response_model=list[SubjectSummaryOut])
async def list_subjects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Any]:
    """List all subjects belonging to the current user."""
    return await syllabus_service.list_subjects(db, current_user.id)


@router.get("/subjects/{subject_id}/tree", response_model=SubjectTreeOut)
async def get_subject_tree(
    subject_id: uuid.UUID,
    include_deleted: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SubjectTreeOut:
    """Return the full nested unit/chapter/topic tree for a subject."""
    return await syllabus_service.get_subject_tree(
        db, current_user.id, subject_id, include_deleted=include_deleted
    )


@router.patch("/subjects/{subject_id}", response_model=SubjectSummaryOut)
async def update_subject(
    subject_id: uuid.UUID,
    payload: SubjectUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Update a subject's metadata inline."""
    return await syllabus_service.update_subject(db, current_user.id, subject_id, payload)


@router.delete("/subjects/{subject_id}")
async def delete_subject(
    subject_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Delete an owned subject and cascade its units, chapters, topics, and progress."""
    return await syllabus_service.delete_subject(db, current_user.id, subject_id)


@router.patch("/units/{unit_id}", response_model=UnitTreeOut)
async def update_unit(
    unit_id: uuid.UUID,
    payload: UnitUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Update a syllabus unit inline."""
    return await syllabus_service.update_unit(db, current_user.id, unit_id, payload)


@router.patch("/chapters/{chapter_id}", response_model=ChapterTreeOut)
async def update_chapter(
    chapter_id: uuid.UUID,
    payload: ChapterUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    """Update a chapter inline."""
    return await syllabus_service.update_chapter(db, current_user.id, chapter_id, payload)


@router.post("/subjects/{subject_id}/share", response_model=ShareLinkOut)
async def create_subject_share_link(
    subject_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShareLinkOut:
    """Generate or retrieve a public read-only share link for an owned subject."""
    return await sharing_service.create_share_link(db, current_user.id, subject_id)


@router.delete("/subjects/{subject_id}/share")
async def revoke_subject_share_link(
    subject_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Revoke public sharing for an owned subject."""
    return await sharing_service.revoke_share_link(db, current_user.id, subject_id)


@router.get("/share/{share_token}", response_model=SharedSyllabusOut)
async def get_shared_syllabus(
    share_token: str,
    db: AsyncSession = Depends(get_db),
) -> SharedSyllabusOut:
    """Public read-only sanitized syllabus template endpoint (no auth required)."""
    return await sharing_service.get_shared_syllabus(db, share_token)


@router.post("/share/{share_token}/clone", response_model=CloneSyllabusOut)
async def clone_shared_syllabus(
    share_token: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CloneSyllabusOut:
    """Deep-copy a shared syllabus into the authenticated user's workspace."""
    return await sharing_service.clone_shared_syllabus(db, current_user.id, share_token)
