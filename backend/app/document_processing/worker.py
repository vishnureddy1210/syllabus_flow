import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gemini_client import GeminiSyllabusClient, gemini_syllabus_client
from app.ai.pipeline import (
    build_page_chunks,
    build_reconciled_draft_path,
    extract_chunks_with_checkpoints,
    reconcile_chunks,
    stage_reconciled_draft,
)
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.storage import StorageService, storage_service
from app.document_processing.auditor import (
    ExtractionAuditor,
    build_audit_report_path,
    extraction_auditor,
)
from app.document_processing.parser import parse_document_bytes
from app.models.all_models import DocumentProcessingJob, SyllabusDocument

logger = logging.getLogger(__name__)

CONTENT_TYPE_TO_FILE_TYPE: dict[str, str] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/msword": "doc",
    "image/png": "png",
    "image/jpeg": "jpeg",
}

ACTIVE_JOB_STAGES = [
    "converting",
    "extracting_text",
    "ai_parsing",
    "reconciling",
    "auditing",
]


def _resolve_file_type(doc: SyllabusDocument) -> str:
    if doc.content_type in CONTENT_TYPE_TO_FILE_TYPE:
        return CONTENT_TYPE_TO_FILE_TYPE[doc.content_type]
    ext = PurePosixPath(doc.original_filename.replace("\\", "/")).suffix.lower().lstrip(".")
    if ext == "jpg":
        return "jpeg"
    if ext in {"pdf", "docx", "doc", "png", "jpeg"}:
        return ext
    raise ValueError(f"Unsupported document type: {doc.content_type} ({doc.original_filename})")


async def claim_next_job(
    session: AsyncSession,
    lease_seconds: int | None = None,
) -> tuple[DocumentProcessingJob, uuid.UUID] | None:
    """Claim one queued or stale-leased job using FOR UPDATE SKIP LOCKED."""
    now = datetime.now(timezone.utc)
    lease_duration = lease_seconds if lease_seconds is not None else settings.WORKER_LEASE_SECONDS

    stmt = (
        select(DocumentProcessingJob)
        .where(
            or_(
                and_(
                    DocumentProcessingJob.status == "queued",
                    or_(
                        DocumentProcessingJob.next_retry_at.is_(None),
                        DocumentProcessingJob.next_retry_at <= now,
                    ),
                ),
                and_(
                    DocumentProcessingJob.status.in_(ACTIVE_JOB_STAGES),
                    DocumentProcessingJob.lease_expires_at < now,
                ),
            )
        )
        .order_by(DocumentProcessingJob.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )

    result = await session.execute(stmt)
    job = result.scalar_one_or_none()
    if job is None:
        return None

    run_token = uuid.uuid4()
    job.status = "extracting_text"
    job.run_token = run_token
    job.heartbeat_at = now
    job.lease_expires_at = now + timedelta(seconds=lease_duration)
    if job.started_at is None:
        job.started_at = now
    job.error_message = None

    await session.commit()
    await session.refresh(job)
    return job, run_token


async def renew_job_lease(
    session: AsyncSession,
    job_id: uuid.UUID,
    run_token: uuid.UUID,
    lease_seconds: int | None = None,
) -> bool:
    """Renew heartbeat and lease_expires_at, fenced by (job_id, run_token)."""
    now = datetime.now(timezone.utc)
    lease_duration = lease_seconds if lease_seconds is not None else settings.WORKER_LEASE_SECONDS
    stmt = (
        update(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.id == job_id,
            DocumentProcessingJob.run_token == run_token,
        )
        .values(
            heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=lease_duration),
            updated_at=now,
        )
    )
    result = await session.execute(stmt)
    await session.commit()
    return (result.rowcount or 0) > 0


async def update_stage_fenced(
    session: AsyncSession,
    job_id: uuid.UUID,
    run_token: uuid.UUID,
    document_id: uuid.UUID,
    job_status: str,
    doc_status: str,
    extra_doc_values: dict[str, Any] | None = None,
) -> bool:
    """Transition job and document stage atomically, fenced by (job_id, run_token)."""
    now = datetime.now(timezone.utc)
    job_res = await session.execute(
        update(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.id == job_id,
            DocumentProcessingJob.run_token == run_token,
        )
        .values(status=job_status, updated_at=now)
    )
    if (job_res.rowcount or 0) == 0:
        await session.rollback()
        return False

    doc_values: dict[str, Any] = {
        "processing_status": doc_status,
        "status": doc_status,
        "updated_at": now,
    }
    if extra_doc_values:
        doc_values.update(extra_doc_values)

    await session.execute(
        update(SyllabusDocument)
        .where(SyllabusDocument.id == document_id)
        .values(**doc_values)
    )
    await session.commit()
    return True


async def complete_stage1_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    run_token: uuid.UUID,
    document_id: uuid.UUID,
    raw_pages_path: str,
    raw_pages: dict[str, Any],
) -> bool:
    """Checkpoint Stage 1 on syllabus_documents, fenced by (job_id, run_token)."""
    now = datetime.now(timezone.utc)
    job_stmt = (
        update(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.id == job_id,
            DocumentProcessingJob.run_token == run_token,
        )
        .values(
            status="ai_parsing",
            error_message=None,
            updated_at=now,
        )
    )
    job_res = await session.execute(job_stmt)
    if (job_res.rowcount or 0) == 0:
        await session.rollback()
        return False

    doc_stmt = (
        update(SyllabusDocument)
        .where(SyllabusDocument.id == document_id)
        .values(
            raw_pages_path=raw_pages_path,
            extracted_artifact_path=raw_pages_path,
            page_count=raw_pages["page_count"],
            is_ocr_used=raw_pages["is_ocr_used"],
            last_completed_stage="extracting_text",
            processing_status="text_extracted",
            status="text_extracted",
            error_message=None,
            updated_at=now,
        )
    )
    await session.execute(doc_stmt)
    await session.commit()
    return True


async def complete_pipeline_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    run_token: uuid.UUID,
    document_id: uuid.UUID,
    audit_report_path: str,
) -> bool:
    """Mark job completed and document ready_for_review, fenced by (job_id, run_token)."""
    now = datetime.now(timezone.utc)
    job_res = await session.execute(
        update(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.id == job_id,
            DocumentProcessingJob.run_token == run_token,
        )
        .values(
            status="completed",
            completed_at=now,
            lease_expires_at=None,
            error_message=None,
            updated_at=now,
        )
    )
    if (job_res.rowcount or 0) == 0:
        await session.rollback()
        return False

    await session.execute(
        update(SyllabusDocument)
        .where(SyllabusDocument.id == document_id)
        .values(
            audit_report_path=audit_report_path,
            last_completed_stage="auditing",
            processing_status="ready_for_review",
            status="ready_for_review",
            error_message=None,
            updated_at=now,
        )
    )
    await session.commit()
    return True


async def mark_not_syllabus_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    run_token: uuid.UUID,
    document_id: uuid.UUID,
    reason: str,
) -> bool:
    """Mark job completed and document not_syllabus with a friendly message, fenced by run_token."""
    now = datetime.now(timezone.utc)
    clean_reason = reason.strip()[:2000]
    job_res = await session.execute(
        update(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.id == job_id,
            DocumentProcessingJob.run_token == run_token,
        )
        .values(
            status="completed",
            completed_at=now,
            lease_expires_at=None,
            error_message=None,
            updated_at=now,
        )
    )
    if (job_res.rowcount or 0) == 0:
        await session.rollback()
        return False

    await session.execute(
        update(SyllabusDocument)
        .where(SyllabusDocument.id == document_id)
        .values(
            processing_status="not_syllabus",
            status="not_syllabus",
            error_message=clean_reason,
            updated_at=now,
        )
    )
    await session.commit()
    return True


def _apply_ai_size_caps(
    raw_pages: dict[str, Any],
    max_pages: int = 50,
    max_chars: int = 80_000,
) -> dict[str, Any]:
    """Truncate pages safely for Render 512 MB free tier before sending to Gemini."""
    pages = raw_pages.get("pages") or []
    capped_pages: list[dict[str, Any]] = []
    used_chars = 0
    for page in pages[:max_pages]:
        text = str(page.get("text") or "")
        remaining = max_chars - used_chars
        if remaining <= 0:
            break
        if len(text) > remaining:
            page_copy = dict(page)
            page_copy["text"] = text[:remaining]
            capped_pages.append(page_copy)
            used_chars += remaining
            break
        capped_pages.append(page)
        used_chars += len(text)
    result = dict(raw_pages)
    result["pages"] = capped_pages
    result["page_count"] = len(capped_pages)
    return result


async def fail_or_retry_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    run_token: uuid.UUID,
    document_id: uuid.UUID,
    attempt_count: int,
    max_attempts: int,
    error_message: str,
) -> bool:
    """Record failure with exponential backoff retry or terminal failed state, fenced by run_token."""
    now = datetime.now(timezone.utc)
    next_attempt = attempt_count + 1
    exhausted = next_attempt >= max_attempts

    if exhausted:
        new_job_status = "failed"
        next_retry_at = None
        new_doc_status = "failed"
    else:
        backoff_seconds = min(300, 10 * (2 ** max(0, next_attempt - 1)))
        new_job_status = "queued"
        next_retry_at = now + timedelta(seconds=backoff_seconds)
        new_doc_status = "queued"

    job_stmt = (
        update(DocumentProcessingJob)
        .where(
            DocumentProcessingJob.id == job_id,
            DocumentProcessingJob.run_token == run_token,
        )
        .values(
            status=new_job_status,
            attempt_count=next_attempt,
            next_retry_at=next_retry_at,
            error_message=error_message[:2000],
            lease_expires_at=None,
            updated_at=now,
        )
    )
    job_res = await session.execute(job_stmt)
    if (job_res.rowcount or 0) == 0:
        await session.rollback()
        return False

    doc_stmt = (
        update(SyllabusDocument)
        .where(SyllabusDocument.id == document_id)
        .values(
            processing_status=new_doc_status,
            status=new_doc_status,
            error_message=error_message[:2000],
            updated_at=now,
        )
    )
    await session.execute(doc_stmt)
    await session.commit()
    return True


class DocumentWorker:
    """Async background worker chaining Stage 1 (extraction) through Stage 4 (auditing)."""

    def __init__(
        self,
        session_factory: Any = AsyncSessionLocal,
        storage: StorageService = storage_service,
        gemini_client: GeminiSyllabusClient = gemini_syllabus_client,
        auditor: ExtractionAuditor = extraction_auditor,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage
        self._gemini_client = gemini_client
        self._auditor = auditor
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="document-processing-worker")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _heartbeat_loop(
        self,
        job_id: uuid.UUID,
        run_token: uuid.UUID,
        done_event: asyncio.Event,
        lost_lease_event: asyncio.Event,
    ) -> None:
        interval = max(1, settings.WORKER_HEARTBEAT_SECONDS)
        while not done_event.is_set() and not self._stop_event.is_set():
            try:
                await asyncio.wait_for(done_event.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                pass

            try:
                async with self._session_factory() as hb_session:
                    still_owned = await renew_job_lease(hb_session, job_id, run_token)
                if not still_owned:
                    lost_lease_event.set()
                    break
            except Exception:
                logger.exception("Heartbeat renewal failed for job %s", job_id)

    async def process_one(self) -> bool:
        """Attempt to claim and process a single job through all stages."""
        async with self._session_factory() as session:
            claimed = await claim_next_job(session)
            if claimed is None:
                return False
            job, run_token = claimed

        done_event = asyncio.Event()
        lost_lease_event = asyncio.Event()
        hb_task = asyncio.create_task(
            self._heartbeat_loop(job.id, run_token, done_event, lost_lease_event)
        )

        try:
            async with self._session_factory() as session:
                doc_res = await session.execute(
                    select(SyllabusDocument).where(SyllabusDocument.id == job.document_id)
                )
                doc = doc_res.scalar_one_or_none()
                if doc is None:
                    raise RuntimeError(f"SyllabusDocument {job.document_id} not found")

            # ------------------------------------------------------------------
            # Stage 1: Text / OCR Extraction (resume from raw_pages.json if present)
            # ------------------------------------------------------------------
            if doc.raw_pages_path and doc.last_completed_stage in {
                "extracting_text",
                "ai_parsing",
                "reconciling",
            }:
                raw_pages_bytes = await self._storage.download_bytes(doc.raw_pages_path)
                raw_pages = json.loads(raw_pages_bytes.decode("utf-8"))
            else:
                async with self._session_factory() as session:
                    ok = await update_stage_fenced(
                        session, job.id, run_token, doc.id, "extracting_text", "extracting_text"
                    )
                    if not ok:
                        return True

                raw_bytes = await self._storage.download_bytes(doc.storage_path)
                file_type = _resolve_file_type(doc)
                raw_pages = await asyncio.to_thread(parse_document_bytes, raw_bytes, file_type)
                if lost_lease_event.is_set():
                    return True

                raw_pages_path = StorageService.build_raw_pages_path(doc.user_id, doc.id)
                await self._storage.upload_bytes(
                    raw_pages_path,
                    json.dumps(raw_pages, ensure_ascii=False).encode("utf-8"),
                    "application/json",
                )
                async with self._session_factory() as session:
                    ok = await complete_stage1_job(
                        session, job.id, run_token, doc.id, raw_pages_path, raw_pages
                    )
                    if not ok:
                        return True

            # ------------------------------------------------------------------
            # Layer 1 Pre-Checks: Minimum text length & Render 512 MB size cap
            # ------------------------------------------------------------------
            combined_text = "\n".join(
                str(p.get("text") or "").strip() for p in (raw_pages.get("pages") or [])
            ).strip()
            if len(combined_text) < 50:
                async with self._session_factory() as session:
                    await mark_not_syllabus_job(
                        session,
                        job.id,
                        run_token,
                        doc.id,
                        "Could not read enough text from this file. Please upload a clear course syllabus or study guide.",
                    )
                return True

            raw_pages_for_ai = _apply_ai_size_caps(raw_pages, max_pages=50, max_chars=80_000)

            # ------------------------------------------------------------------
            # Stage 2: AI Parsing with per-chunk checkpointing
            # ------------------------------------------------------------------
            async with self._session_factory() as session:
                ok = await update_stage_fenced(
                    session, job.id, run_token, doc.id, "ai_parsing", "ai_parsing"
                )
                if not ok:
                    return True

            chunks = build_page_chunks(raw_pages_for_ai)

            async def _save_manifest(manifest: dict[str, Any]) -> None:
                async with self._session_factory() as m_session:
                    await update_stage_fenced(
                        m_session,
                        job.id,
                        run_token,
                        doc.id,
                        "ai_parsing",
                        "ai_parsing",
                        extra_doc_values={"chunks_manifest": manifest},
                    )

            chunk_results, final_manifest = await extract_chunks_with_checkpoints(
                user_id=doc.user_id,
                document_id=doc.id,
                chunks=chunks,
                existing_manifest=doc.chunks_manifest,
                on_manifest_update=_save_manifest,
                gemini_client=self._gemini_client,
                storage=self._storage,
            )
            if lost_lease_event.is_set():
                return True

            # ------------------------------------------------------------------
            # Stage 3: Deterministic Reconciliation & Atomic DB Staging
            # ------------------------------------------------------------------
            async with self._session_factory() as session:
                ok = await update_stage_fenced(
                    session,
                    job.id,
                    run_token,
                    doc.id,
                    "reconciling",
                    "reconciling",
                    extra_doc_values={
                        "chunks_manifest": final_manifest,
                        "last_completed_stage": "ai_parsing",
                    },
                )
                if not ok:
                    return True

            reconciled = reconcile_chunks(chunk_results)
            if not reconciled.is_syllabus:
                async with self._session_factory() as session:
                    await mark_not_syllabus_job(
                        session,
                        job.id,
                        run_token,
                        doc.id,
                        reconciled.rejection_reason
                        or "This file does not appear to be a course syllabus or study guide.",
                    )
                return True

            draft_path = build_reconciled_draft_path(doc.user_id, doc.id)
            await self._storage.upload_bytes(
                draft_path,
                reconciled.model_dump_json(indent=2).encode("utf-8"),
                "application/json",
            )

            async with self._session_factory() as session:
                job_check = await session.execute(
                    update(DocumentProcessingJob)
                    .where(
                        DocumentProcessingJob.id == job.id,
                        DocumentProcessingJob.run_token == run_token,
                    )
                    .values(status="auditing", updated_at=datetime.now(timezone.utc))
                )
                if (job_check.rowcount or 0) == 0:
                    await session.rollback()
                    return True

                await stage_reconciled_draft(session, doc, reconciled)
                await session.execute(
                    update(SyllabusDocument)
                    .where(SyllabusDocument.id == doc.id)
                    .values(
                        reconciled_draft_path=draft_path,
                        last_completed_stage="reconciling",
                        processing_status="auditing",
                        status="auditing",
                        updated_at=datetime.now(timezone.utc),
                    )
                )
                await session.commit()

            if lost_lease_event.is_set():
                return True

            # ------------------------------------------------------------------
            # Stage 4: Completeness Auditing -> ready_for_review
            # ------------------------------------------------------------------
            audit_report = self._auditor.audit(raw_pages, reconciled)
            audit_path = build_audit_report_path(doc.user_id, doc.id)
            await self._storage.upload_bytes(
                audit_path,
                json.dumps(audit_report, ensure_ascii=False, indent=2).encode("utf-8"),
                "application/json",
            )

            async with self._session_factory() as session:
                saved = await complete_pipeline_job(
                    session=session,
                    job_id=job.id,
                    run_token=run_token,
                    document_id=doc.id,
                    audit_report_path=audit_path,
                )
                if not saved:
                    logger.warning("Job %s fenced out at completion (stale run_token)", job.id)

        except Exception as exc:
            logger.exception("Document processing failed for job %s", job.id)
            if not lost_lease_event.is_set():
                async with self._session_factory() as session:
                    await fail_or_retry_job(
                        session=session,
                        job_id=job.id,
                        run_token=run_token,
                        document_id=job.document_id,
                        attempt_count=job.attempt_count,
                        max_attempts=job.max_attempts,
                        error_message=str(exc),
                    )
        finally:
            done_event.set()
            hb_task.cancel()
            try:
                await hb_task
            except asyncio.CancelledError:
                pass

        return True

    async def _run_loop(self) -> None:
        poll_interval = max(1, settings.WORKER_POLL_INTERVAL_SECONDS)
        while not self._stop_event.is_set():
            try:
                processed = await self.process_one()
                if processed:
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unexpected error in document worker loop")

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=poll_interval)
            except asyncio.TimeoutError:
                pass


document_worker = DocumentWorker()
