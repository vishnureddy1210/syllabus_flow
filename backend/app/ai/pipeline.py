import json
import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Awaitable, Callable

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gemini_client import GeminiSyllabusClient, gemini_syllabus_client
from app.core.storage import StorageService, storage_service
from app.models.all_models import Chapter, Subject, SyllabusDocument, SyllabusUnit, Topic
from app.schemas.extraction import (
    ChunkExtractionResult,
    ExtractedChapter,
    ExtractedSubject,
    ExtractedTopic,
    ExtractedUnit,
)


@dataclass(frozen=True)
class DocumentChunk:
    index: int
    start_page: int
    end_page: int
    text: str


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


def build_page_chunks(
    raw_pages: dict[str, Any],
    target_chars: int = 14000,
    max_chars: int = 16000,
    overlap_pages: int = 1,
) -> list[DocumentChunk]:
    """Inject [PAGE N] anchors and split raw_pages into overlapping chunks."""
    pages = raw_pages.get("pages", [])
    if not pages:
        return []

    anchored_pages: list[tuple[int, str]] = []
    for page in pages:
        page_num = int(page["page_number"])
        text = (page.get("text") or "").strip()
        anchored = f"[PAGE {page_num}]\n{text}"
        anchored_pages.append((page_num, anchored))

    chunks: list[DocumentChunk] = []
    idx = 0
    n = len(anchored_pages)

    while idx < n:
        current_parts: list[tuple[int, str]] = []
        current_len = 0
        start_idx = idx

        while idx < n:
            page_num, page_text = anchored_pages[idx]
            addition_len = len(page_text) + (2 if current_parts else 0)

            if current_parts and (current_len + addition_len > target_chars):
                break

            if not current_parts and len(page_text) > max_chars:
                # Single oversized page: split by lines while keeping [PAGE N] anchor
                lines = page_text.splitlines()
                buf: list[str] = []
                buf_len = 0
                header = f"[PAGE {page_num}]"
                for line in lines:
                    if buf and buf_len + len(line) + 1 > target_chars:
                        chunks.append(
                            DocumentChunk(
                                index=len(chunks),
                                start_page=page_num,
                                end_page=page_num,
                                text="\n".join(buf),
                            )
                        )
                        buf = [header, line]
                        buf_len = len(header) + len(line) + 1
                    else:
                        if not buf and not line.startswith("[PAGE "):
                            buf.append(header)
                            buf_len += len(header) + 1
                        buf.append(line)
                        buf_len += len(line) + 1
                if buf:
                    chunks.append(
                        DocumentChunk(
                            index=len(chunks),
                            start_page=page_num,
                            end_page=page_num,
                            text="\n".join(buf),
                        )
                    )
                idx += 1
                current_parts = []
                break

            current_parts.append((page_num, page_text))
            current_len += addition_len
            idx += 1

        if current_parts:
            chunks.append(
                DocumentChunk(
                    index=len(chunks),
                    start_page=current_parts[0][0],
                    end_page=current_parts[-1][0],
                    text="\n\n".join(part[1] for part in current_parts),
                )
            )
            if idx < n and overlap_pages > 0 and len(current_parts) > overlap_pages:
                next_idx = idx - overlap_pages
                if next_idx > start_idx:
                    idx = next_idx

    return chunks


def _build_chunk_artifact_path(
    user_id: uuid.UUID | str,
    document_id: uuid.UUID | str,
    chunk_index: int,
) -> str:
    return f"{user_id}/{document_id}/artifacts/chunks/chunk_{chunk_index}.json"


def build_reconciled_draft_path(
    user_id: uuid.UUID | str,
    document_id: uuid.UUID | str,
) -> str:
    return f"{user_id}/{document_id}/artifacts/reconciled_draft.json"


async def extract_chunks_with_checkpoints(
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    chunks: list[DocumentChunk],
    existing_manifest: dict[str, Any] | None,
    on_manifest_update: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    gemini_client: GeminiSyllabusClient = gemini_syllabus_client,
    storage: StorageService = storage_service,
) -> tuple[list[ChunkExtractionResult], dict[str, Any]]:
    """Extract each chunk with Gemini, skipping chunks already checkpointed in storage."""
    manifest: dict[str, Any] = dict(existing_manifest or {})
    completed: dict[str, str] = dict(manifest.get("completed") or {})
    manifest["total_chunks"] = len(chunks)
    manifest["completed"] = completed

    results: list[ChunkExtractionResult] = []

    for chunk in chunks:
        key = str(chunk.index)
        saved_path = completed.get(key)
        if saved_path:
            raw_bytes = await storage.download_bytes(saved_path)
            results.append(ChunkExtractionResult.model_validate_json(raw_bytes.decode("utf-8")))
            continue

        extracted = await gemini_client.extract_chunk(chunk.text)
        chunk_path = _build_chunk_artifact_path(user_id, document_id, chunk.index)
        await storage.upload_bytes(
            chunk_path,
            extracted.model_dump_json(indent=2).encode("utf-8"),
            "application/json",
        )
        completed[key] = chunk_path
        manifest["completed"] = completed
        if on_manifest_update is not None:
            await on_manifest_update(dict(manifest))
        results.append(extracted)

    return results, manifest


def _normalize_topic_flags(topic: ExtractedTopic) -> ExtractedTopic:
    needs_verif = topic.needs_verification or topic.extraction_confidence < 0.75
    reason = topic.verification_reason
    if needs_verif and not reason:
        reason = f"Low extraction confidence ({topic.extraction_confidence:.2f})"
    subtopics = [_normalize_topic_flags(sub) for sub in topic.subtopics]
    return topic.model_copy(
        update={
            "needs_verification": needs_verif,
            "verification_reason": reason,
            "subtopics": subtopics,
        }
    )


def _merge_topic_lists(
    target: list[ExtractedTopic],
    incoming: list[ExtractedTopic],
    seen_subject_topics: dict[str, list[int]],
) -> None:
    """Merge topics, deduplicating overlap boundaries and flagging true duplicates."""
    for raw_topic in incoming:
        topic = _normalize_topic_flags(raw_topic)
        t_key = _norm(topic.title)

        # Check overlap-boundary deduplication within the same container
        matched_overlap = False
        for idx, existing in enumerate(target):
            if _norm(existing.title) == t_key and abs(existing.source_page - topic.source_page) <= 1:
                # Merge overlap duplicate: keep higher confidence, merge subtopics
                merged_subs = list(existing.subtopics)
                _merge_topic_lists(merged_subs, topic.subtopics, seen_subject_topics)
                winner = existing if existing.extraction_confidence >= topic.extraction_confidence else topic
                target[idx] = winner.model_copy(update={"subtopics": merged_subs})
                matched_overlap = True
                break

        if matched_overlap:
            continue

        # Flag true content duplicates across the subject
        prior_pages = seen_subject_topics.get(t_key, [])
        if prior_pages:
            topic = topic.model_copy(update={"is_potential_duplicate": True})
        seen_subject_topics.setdefault(t_key, []).append(topic.source_page)
        target.append(topic)


def _merge_chapters(
    target: list[ExtractedChapter],
    incoming: list[ExtractedChapter],
    seen_subject_topics: dict[str, list[int]],
) -> None:
    for chap in incoming:
        c_key = _norm(chap.name)
        existing_idx: int | None = None
        for idx, existing in enumerate(target):
            same_num = (
                chap.chapter_number is not None
                and existing.chapter_number is not None
                and chap.chapter_number == existing.chapter_number
            )
            if _norm(existing.name) == c_key or (same_num and c_key == _norm(existing.name)):
                existing_idx = idx
                break

        if existing_idx is None:
            merged_topics: list[ExtractedTopic] = []
            _merge_topic_lists(merged_topics, chap.topics, seen_subject_topics)
            target.append(chap.model_copy(update={"topics": merged_topics}))
        else:
            existing = target[existing_idx]
            merged_topics = list(existing.topics)
            _merge_topic_lists(merged_topics, chap.topics, seen_subject_topics)
            target[existing_idx] = existing.model_copy(update={"topics": merged_topics})


def _merge_units(
    target: list[ExtractedUnit],
    incoming: list[ExtractedUnit],
    seen_subject_topics: dict[str, list[int]],
) -> None:
    for unit in incoming:
        u_key = _norm(unit.name)
        existing_idx: int | None = None
        for idx, existing in enumerate(target):
            if _norm(existing.name) == u_key:
                existing_idx = idx
                break
            if (
                unit.unit_number is not None
                and existing.unit_number is not None
                and unit.unit_number == existing.unit_number
                and (not u_key or not _norm(existing.name))
            ):
                existing_idx = idx
                break

        if existing_idx is None:
            merged_chapters: list[ExtractedChapter] = []
            _merge_chapters(merged_chapters, unit.chapters, seen_subject_topics)
            merged_topics: list[ExtractedTopic] = []
            _merge_topic_lists(merged_topics, unit.topics, seen_subject_topics)
            target.append(
                unit.model_copy(update={"chapters": merged_chapters, "topics": merged_topics})
            )
        else:
            existing = target[existing_idx]
            merged_chapters = list(existing.chapters)
            _merge_chapters(merged_chapters, unit.chapters, seen_subject_topics)
            merged_topics = list(existing.topics)
            _merge_topic_lists(merged_topics, unit.topics, seen_subject_topics)
            target[existing_idx] = existing.model_copy(
                update={
                    "description": existing.description or unit.description,
                    "chapters": merged_chapters,
                    "topics": merged_topics,
                }
            )


def reconcile_chunks(chunk_results: list[ChunkExtractionResult]) -> ChunkExtractionResult:
    """Deterministically stitch and deduplicate extracted subjects/units/chapters/topics."""
    merged_subjects: list[ExtractedSubject] = []
    seen_topics_by_subject: dict[str, dict[str, list[int]]] = {}
    warnings: list[str] = []

    for chunk in chunk_results:
        for w in chunk.unclassified_warnings:
            if w not in warnings:
                warnings.append(w)

        for subj in chunk.subjects:
            s_key = _norm(subj.name)
            existing_idx: int | None = None
            for idx, existing in enumerate(merged_subjects):
                same_code = bool(subj.code and existing.code and _norm(subj.code) == _norm(existing.code))
                if _norm(existing.name) == s_key or same_code:
                    existing_idx = idx
                    break

            if existing_idx is None:
                subject_topic_tracker: dict[str, list[int]] = {}
                seen_topics_by_subject[s_key] = subject_topic_tracker
                merged_units: list[ExtractedUnit] = []
                _merge_units(merged_units, subj.units, subject_topic_tracker)
                merged_subjects.append(subj.model_copy(update={"units": merged_units}))
            else:
                existing = merged_subjects[existing_idx]
                tracker_key = _norm(existing.name)
                subject_topic_tracker = seen_topics_by_subject.setdefault(tracker_key, {})
                merged_units = list(existing.units)
                _merge_units(merged_units, subj.units, subject_topic_tracker)
                merged_subjects[existing_idx] = existing.model_copy(
                    update={
                        "code": existing.code or subj.code,
                        "credits": existing.credits if existing.credits is not None else subj.credits,
                        "units": merged_units,
                    }
                )

    if not merged_subjects and any(not c.is_syllabus for c in chunk_results):
        first_rejected = next(c for c in chunk_results if not c.is_syllabus)
        return ChunkExtractionResult(
            is_syllabus=False,
            document_type="other",
            rejection_reason=(
                first_rejected.rejection_reason
                or "This file does not appear to be a course syllabus or study guide."
            ),
            subjects=[],
            unclassified_warnings=warnings,
        )

    doc_type = (
        "study_guide"
        if any(c.document_type == "study_guide" for c in chunk_results)
        else "syllabus"
    )
    return ChunkExtractionResult(
        is_syllabus=True,
        document_type=doc_type,
        rejection_reason=None,
        subjects=merged_subjects,
        unclassified_warnings=warnings,
    )


async def _insert_topics_recursive(
    session: AsyncSession,
    user_id: uuid.UUID,
    subject_id: uuid.UUID,
    unit_id: uuid.UUID,
    chapter_id: uuid.UUID | None,
    parent_topic_id: uuid.UUID | None,
    topics: list[ExtractedTopic],
    hierarchy_level: int = 0,
) -> None:
    for order_idx, item in enumerate(topics):
        topic_row = Topic(
            user_id=user_id,
            subject_id=subject_id,
            unit_id=unit_id,
            chapter_id=chapter_id,
            parent_topic_id=parent_topic_id,
            title=item.title[:512],
            order_index=order_idx,
            display_order=order_idx,
            hierarchy_level=hierarchy_level,
            is_ai_extracted=True,
            original_numbering=item.original_numbering[:64] if item.original_numbering else None,
            item_type=item.item_type,
            source_page=item.source_page,
            source_text=item.source_text,
            extraction_confidence=Decimal(f"{item.extraction_confidence:.3f}"),
            needs_verification=item.needs_verification,
            verification_reason=item.verification_reason,
            is_potential_duplicate=item.is_potential_duplicate,
            is_verified=False,
        )
        session.add(topic_row)
        await session.flush()

        if item.subtopics:
            await _insert_topics_recursive(
                session=session,
                user_id=user_id,
                subject_id=subject_id,
                unit_id=unit_id,
                chapter_id=chapter_id,
                parent_topic_id=topic_row.id,
                topics=item.subtopics,
                hierarchy_level=hierarchy_level + 1,
            )


async def stage_reconciled_draft(
    session: AsyncSession,
    doc: SyllabusDocument,
    reconciled: ChunkExtractionResult,
) -> int:
    """Atomically replace staged subjects/units/chapters/topics for a document."""
    await session.execute(
        delete(Subject).where(
            Subject.syllabus_document_id == doc.id,
            Subject.user_id == doc.user_id,
        )
    )
    await session.flush()

    for subj in reconciled.subjects:
        subj_row = Subject(
            user_id=doc.user_id,
            semester_id=doc.semester_id,
            syllabus_document_id=doc.id,
            code=subj.code[:64] if subj.code else None,
            name=subj.name[:255],
            credits=Decimal(str(subj.credits)) if subj.credits is not None else None,
        )
        session.add(subj_row)
        await session.flush()

        for u_idx, unit in enumerate(subj.units, start=1):
            unit_row = SyllabusUnit(
                user_id=doc.user_id,
                subject_id=subj_row.id,
                unit_number=unit.unit_number if unit.unit_number is not None else u_idx,
                title=unit.name[:255],
                description=unit.description,
            )
            session.add(unit_row)
            await session.flush()

            if unit.topics:
                await _insert_topics_recursive(
                    session=session,
                    user_id=doc.user_id,
                    subject_id=subj_row.id,
                    unit_id=unit_row.id,
                    chapter_id=None,
                    parent_topic_id=None,
                    topics=unit.topics,
                )

            for c_idx, chap in enumerate(unit.chapters, start=1):
                chap_row = Chapter(
                    user_id=doc.user_id,
                    subject_id=subj_row.id,
                    unit_id=unit_row.id,
                    chapter_number=chap.chapter_number if chap.chapter_number is not None else c_idx,
                    title=chap.name[:255],
                )
                session.add(chap_row)
                await session.flush()

                if chap.topics:
                    await _insert_topics_recursive(
                        session=session,
                        user_id=doc.user_id,
                        subject_id=subj_row.id,
                        unit_id=unit_row.id,
                        chapter_id=chap_row.id,
                        parent_topic_id=None,
                        topics=chap.topics,
                    )

    return len(reconciled.subjects)
