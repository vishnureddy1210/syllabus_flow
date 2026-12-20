import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.core.storage import StorageError, StorageService, storage_service
from app.document_processing.validator import DocumentValidationError, validate_upload
from app.models.all_models import DocumentProcessingJob, Semester, Subject, SyllabusDocument, User
from app.repositories.base import UserScopedRepository

router = APIRouter(prefix="/documents", tags=["documents"])


class JobSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    attempt_count: int
    max_attempts: int
    next_retry_at: datetime | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    semester_id: uuid.UUID | None = None
    original_filename: str
    content_type: str
    file_size_bytes: int
    page_count: int | None = None
    is_ocr_used: bool
    last_completed_stage: str | None = None
    processing_status: str
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    document: DocumentSummaryResponse
    job: JobSummaryResponse


class DocumentStatusResponse(BaseModel):
    document_id: uuid.UUID
    processing_status: str
    last_completed_stage: str | None = None
    page_count: int | None = None
    is_ocr_used: bool
    error_message: str | None = None
    latest_job: JobSummaryResponse | None = None


class PreviewUrlResponse(BaseModel):
    document_id: uuid.UUID
    signed_url: str
    expires_in: int


async def _get_owned_document(
    db: AsyncSession,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
) -> SyllabusDocument:
    repo = UserScopedRepository(db, SyllabusDocument, user_id)
    doc = await repo.get_by_id(document_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    return doc


async def _get_latest_job(
    db: AsyncSession,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
) -> DocumentProcessingJob | None:
    stmt = (
        select(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.document_id == document_id,
            DocumentProcessingJob.user_id == user_id,
        )
        .order_by(DocumentProcessingJob.created_at.desc())
        .limit(1)
    )
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/hour")
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    semester_id: uuid.UUID | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadResponse:
    """Validate and upload a syllabus document to private storage, then queue Stage 1 extraction."""
    if semester_id is not None:
        sem_repo = UserScopedRepository(db, Semester, current_user.id)
        if await sem_repo.get_by_id(semester_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Semester not found",
            )

    raw_bytes = await file.read()
    filename = file.filename or "document"
    try:
        validated = validate_upload(filename, raw_bytes)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    doc_id = uuid.uuid4()
    storage_path = StorageService.build_original_path(current_user.id, doc_id, filename)

    try:
        await storage_service.upload_bytes(storage_path, raw_bytes, validated.content_type)
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to store uploaded file: {exc}",
        ) from exc

    doc = SyllabusDocument(
        id=doc_id,
        user_id=current_user.id,
        semester_id=semester_id,
        original_filename=filename,
        content_type=validated.content_type,
        file_size_bytes=validated.file_size_bytes,
        storage_path=storage_path,
        checksum_sha256=validated.sha256,
        processing_status="queued",
        status="queued",
    )
    db.add(doc)
    await db.flush()

    job = DocumentProcessingJob(
        user_id=current_user.id,
        document_id=doc.id,
        status="queued",
        idempotency_key=f"{current_user.id}:{doc.id}:stage1:{uuid.uuid4()}",
    )
    db.add(job)
    await db.commit()
    await db.refresh(doc)
    await db.refresh(job)

    return DocumentUploadResponse(
        document=DocumentSummaryResponse.model_validate(doc),
        job=JobSummaryResponse.model_validate(job),
    )


_STUCK_STATUSES = (
    "queued",
    "processing",
    "converting",
    "extracting_text",
    "ai_parsing",
    "reconciling",
    "auditing",
)
_STUCK_TIMEOUT_MINUTES = 3


@router.get("", response_model=list[DocumentSummaryResponse])
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SyllabusDocument]:
    """List current user's uploaded syllabus documents (newest first), recovering stale jobs."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=_STUCK_TIMEOUT_MINUTES)
    stale_res = await db.execute(
        update(SyllabusDocument)
        .where(
            SyllabusDocument.user_id == current_user.id,
            SyllabusDocument.processing_status.in_(_STUCK_STATUSES),
            SyllabusDocument.updated_at < cutoff,
        )
        .values(
            processing_status="failed",
            status="failed",
            error_message="Extraction timed out or was interrupted. Please click Retry.",
            updated_at=now,
        )
    )
    if (stale_res.rowcount or 0) > 0:
        await db.commit()

    stmt = (
        select(SyllabusDocument)
        .where(SyllabusDocument.user_id == current_user.id)
        .order_by(SyllabusDocument.created_at.desc())
    )
    res = await db.execute(stmt)
    return list(res.scalars().all())


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentStatusResponse:
    """Return processing status, stage, page count, OCR flag, error, and latest job info."""
    doc = await _get_owned_document(db, document_id, current_user.id)
    latest_job = await _get_latest_job(db, doc.id, current_user.id)
    return DocumentStatusResponse(
        document_id=doc.id,
        processing_status=doc.processing_status,
        last_completed_stage=doc.last_completed_stage,
        page_count=doc.page_count,
        is_ocr_used=doc.is_ocr_used,
        error_message=doc.error_message,
        latest_job=JobSummaryResponse.model_validate(latest_job) if latest_job else None,
    )


@router.get("/{document_id}/preview-url", response_model=PreviewUrlResponse)
async def get_document_preview_url(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PreviewUrlResponse:
    """Generate a short-lived signed URL for the original uploaded file."""
    doc = await _get_owned_document(db, document_id, current_user.id)
    try:
        signed_url = await storage_service.create_signed_url(doc.storage_path, expires_in=300)
    except StorageError as exc:
        msg = str(exc).lower()
        if "404" in msg or "not found" in msg or "no such" in msg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="File preview is no longer available on the server, but your extracted syllabus is safe.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to generate preview URL: {exc}",
        ) from exc

    return PreviewUrlResponse(
        document_id=doc.id,
        signed_url=signed_url,
        expires_in=300,
    )


@router.post("/{document_id}/retry", response_model=DocumentStatusResponse)
@limiter.limit("5/hour")
async def retry_document_processing(
    request: Request,
    document_id: uuid.UUID,
    from_stage: Literal["auto", "extract", "ai"] = Query(default="auto"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DocumentStatusResponse:
    """Re-queue a failed document from auto, extract, or ai stage without re-uploading."""
    doc = await _get_owned_document(db, document_id, current_user.id)
    if doc.processing_status not in {"failed", "queued", "ready_for_review", "text_extracted"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document cannot be retried in status '{doc.processing_status}'",
        )

    if from_stage == "extract":
        doc.raw_pages_path = None
        doc.last_completed_stage = None
        doc.chunks_manifest = None
        doc.reconciled_draft_path = None
        doc.audit_report_path = None
    elif from_stage == "ai":
        if not doc.raw_pages_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot resume from AI stage without extracted raw_pages",
            )
        doc.last_completed_stage = "extracting_text"

    latest_job = await _get_latest_job(db, doc.id, current_user.id)
    if latest_job is not None and latest_job.status in {"failed", "completed"}:
        latest_job.status = "queued"
        latest_job.attempt_count = 0
        latest_job.next_retry_at = None
        latest_job.error_message = None
        latest_job.run_token = None
        latest_job.lease_expires_at = None
        latest_job.completed_at = None
        job = latest_job
    else:
        job = DocumentProcessingJob(
            user_id=current_user.id,
            document_id=doc.id,
            status="queued",
            idempotency_key=f"{current_user.id}:{doc.id}:retry:{uuid.uuid4()}",
        )
        db.add(job)

    doc.processing_status = "queued"
    doc.status = "queued"
    doc.error_message = None

    await db.commit()
    await db.refresh(doc)
    await db.refresh(job)

    return DocumentStatusResponse(
        document_id=doc.id,
        processing_status=doc.processing_status,
        last_completed_stage=doc.last_completed_stage,
        page_count=doc.page_count,
        is_ocr_used=doc.is_ocr_used,
        error_message=doc.error_message,
        latest_job=JobSummaryResponse.model_validate(job),
    )


@router.get("/{document_id}/audit")
async def get_document_audit(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return the advisory audit report and flagged segments for an owned document."""
    doc = await _get_owned_document(db, document_id, current_user.id)
    if not doc.audit_report_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audit report not available yet",
        )

    try:
        raw_bytes = await storage_service.download_bytes(doc.audit_report_path)
        report = json.loads(raw_bytes.decode("utf-8"))
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to load audit report from storage: {exc}",
        ) from exc

    return {
        "document_id": str(doc.id),
        "processing_status": doc.processing_status,
        **report,
    }


@router.delete("/{document_id}")
async def delete_document(
    document_id: uuid.UUID,
    delete_subjects: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str | bool | int]:
    """Hard-delete document DB record and remove original + all artifacts from private storage."""
    doc = await _get_owned_document(db, document_id, current_user.id)

    prefix = f"{current_user.id}/{doc.id}"
    try:
        await storage_service.delete_prefix(prefix)
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to delete document files from storage: {exc}",
        ) from exc

    deleted_subjects_count = 0
    if delete_subjects:
        res = await db.execute(
            delete(Subject).where(
                Subject.syllabus_document_id == doc.id,
                Subject.user_id == current_user.id,
            )
        )
        deleted_subjects_count = int(res.rowcount or 0)

    repo = UserScopedRepository(db, SyllabusDocument, current_user.id)
    await repo.delete(doc.id)
    await db.commit()

    return {
        "deleted": True,
        "document_id": str(doc.id),
        "deleted_subjects_count": deleted_subjects_count,
    }
