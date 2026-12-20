import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import StorageError, storage_service
from app.models.all_models import (
    Chapter,
    Subject,
    SyllabusDocument,
    SyllabusUnit,
    Topic,
)
from app.repositories.base import UserScopedRepository
from app.schemas.syllabus import (
    ChapterTreeOut,
    ChapterUpdate,
    SubjectTreeOut,
    SubjectUpdate,
    SyllabusDraftOut,
    TopicCreate,
    TopicMoveRequest,
    TopicReorderRequest,
    TopicTreeOut,
    TopicUpdate,
    UnitTreeOut,
    UnitUpdate,
)


def _sibling_scope_filter(
    user_id: uuid.UUID,
    unit_id: uuid.UUID,
    chapter_id: uuid.UUID | None,
    parent_topic_id: uuid.UUID | None,
) -> list[Any]:
    clauses: list[Any] = [
        Topic.user_id == user_id,
        Topic.unit_id == unit_id,
        Topic.is_deleted.is_(False),
    ]
    if chapter_id is None:
        clauses.append(Topic.chapter_id.is_(None))
    else:
        clauses.append(Topic.chapter_id == chapter_id)
    if parent_topic_id is None:
        clauses.append(Topic.parent_topic_id.is_(None))
    else:
        clauses.append(Topic.parent_topic_id == parent_topic_id)
    return clauses


async def _get_owned_or_404(
    session: AsyncSession,
    model: type[Any],
    entity_id: uuid.UUID,
    user_id: uuid.UUID,
    label: str,
) -> Any:
    repo = UserScopedRepository(session, model, user_id)
    obj = await repo.get_by_id(entity_id)
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{label} not found",
        )
    return obj


async def _get_descendant_ids_cte(
    session: AsyncSession,
    user_id: uuid.UUID,
    root_topic_id: uuid.UUID,
) -> list[uuid.UUID]:
    base = (
        select(Topic.id)
        .where(Topic.id == root_topic_id, Topic.user_id == user_id)
        .cte(name="topic_descendants", recursive=True)
    )
    recursive = select(Topic.id).where(
        Topic.parent_topic_id == base.c.id,
        Topic.user_id == user_id,
    )
    cte = base.union_all(recursive)
    res = await session.execute(select(cte.c.id))
    return list(res.scalars().all())


async def _get_ancestor_ids_cte(
    session: AsyncSession,
    user_id: uuid.UUID,
    start_parent_id: uuid.UUID | None,
) -> list[uuid.UUID]:
    if start_parent_id is None:
        return []
    base = (
        select(Topic.id, Topic.parent_topic_id)
        .where(Topic.id == start_parent_id, Topic.user_id == user_id)
        .cte(name="topic_ancestors", recursive=True)
    )
    recursive = select(Topic.id, Topic.parent_topic_id).where(
        Topic.id == base.c.parent_topic_id,
        Topic.user_id == user_id,
    )
    cte = base.union_all(recursive)
    res = await session.execute(select(cte.c.id))
    return list(res.scalars().all())


def _build_topic_tree_nodes(topics: list[Topic]) -> dict[uuid.UUID, TopicTreeOut]:
    nodes: dict[uuid.UUID, TopicTreeOut] = {}
    for t in topics:
        nodes[t.id] = TopicTreeOut.model_validate(t)
    for t in topics:
        if t.parent_topic_id and t.parent_topic_id in nodes:
            nodes[t.parent_topic_id].subtopics.append(nodes[t.id])
    return nodes


async def build_subject_tree(
    session: AsyncSession,
    user_id: uuid.UUID,
    subject: Subject,
    include_deleted: bool = False,
) -> SubjectTreeOut:
    unit_stmt = (
        select(SyllabusUnit)
        .where(SyllabusUnit.subject_id == subject.id, SyllabusUnit.user_id == user_id)
        .order_by(SyllabusUnit.unit_number.asc(), SyllabusUnit.created_at.asc())
    )
    chap_stmt = (
        select(Chapter)
        .where(Chapter.subject_id == subject.id, Chapter.user_id == user_id)
        .order_by(Chapter.chapter_number.asc(), Chapter.created_at.asc())
    )
    topic_stmt = select(Topic).where(Topic.subject_id == subject.id, Topic.user_id == user_id)
    if not include_deleted:
        topic_stmt = topic_stmt.where(Topic.is_deleted.is_(False))
    topic_stmt = topic_stmt.order_by(
        Topic.display_order.asc(), Topic.order_index.asc(), Topic.created_at.asc()
    )

    units = list((await session.execute(unit_stmt)).scalars().all())
    chapters = list((await session.execute(chap_stmt)).scalars().all())
    topics = list((await session.execute(topic_stmt)).scalars().all())

    topic_nodes = _build_topic_tree_nodes(topics)

    chapter_out_by_id: dict[uuid.UUID, ChapterTreeOut] = {}
    chapters_by_unit: dict[uuid.UUID, list[ChapterTreeOut]] = {}
    for chap in chapters:
        chap_out = ChapterTreeOut.model_validate(chap)
        chapter_out_by_id[chap.id] = chap_out
        chapters_by_unit.setdefault(chap.unit_id, []).append(chap_out)

    unit_direct_topics: dict[uuid.UUID, list[TopicTreeOut]] = {}
    for t in topics:
        if t.parent_topic_id is not None and t.parent_topic_id in topic_nodes:
            continue
        node = topic_nodes[t.id]
        if t.chapter_id and t.chapter_id in chapter_out_by_id:
            chapter_out_by_id[t.chapter_id].topics.append(node)
        else:
            unit_direct_topics.setdefault(t.unit_id, []).append(node)

    unit_outs: list[UnitTreeOut] = []
    for unit in units:
        unit_out = UnitTreeOut.model_validate(unit)
        unit_out.chapters = chapters_by_unit.get(unit.id, [])
        unit_out.topics = unit_direct_topics.get(unit.id, [])
        unit_outs.append(unit_out)

    subj_out = SubjectTreeOut.model_validate(subject)
    subj_out.units = unit_outs
    return subj_out


class SyllabusService:
    """Transactional service for syllabus review, tree editing, and confirmation."""

    async def get_document_draft(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        include_deleted: bool = True,
    ) -> SyllabusDraftOut:
        doc: SyllabusDocument = await _get_owned_or_404(
            session, SyllabusDocument, document_id, user_id, "Document"
        )
        subj_stmt = (
            select(Subject)
            .where(Subject.syllabus_document_id == doc.id, Subject.user_id == user_id)
            .order_by(Subject.created_at.asc())
        )
        subjects = list((await session.execute(subj_stmt)).scalars().all())
        subject_trees = [
            await build_subject_tree(session, user_id, s, include_deleted=include_deleted)
            for s in subjects
        ]

        audit_report: dict[str, Any] | None = None
        if doc.audit_report_path:
            try:
                raw = await storage_service.download_bytes(doc.audit_report_path)
                audit_report = json.loads(raw.decode("utf-8"))
            except (StorageError, ValueError):
                audit_report = None

        return SyllabusDraftOut(
            document_id=doc.id,
            processing_status=doc.processing_status,
            original_filename=doc.original_filename,
            subjects=subject_trees,
            audit_report=audit_report,
        )

    async def confirm_document(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> dict[str, Any]:
        doc: SyllabusDocument = await _get_owned_or_404(
            session, SyllabusDocument, document_id, user_id, "Document"
        )
        if doc.processing_status != "ready_for_review":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Document must be in 'ready_for_review' status to confirm (current: '{doc.processing_status}')",
            )
        # Prevent duplicate subject imports (case-insensitive, trimmed name check)
        doc_subjs_res = await session.execute(
            select(Subject.name).where(
                Subject.user_id == user_id,
                Subject.syllabus_document_id == doc.id,
                Subject.is_archived.is_(False),
            )
        )
        doc_subj_names = [n.strip().lower() for n in doc_subjs_res.scalars().all() if n and n.strip()]
        if doc_subj_names:
            dup_res = await session.execute(
                select(Subject.name).where(
                    Subject.user_id == user_id,
                    Subject.syllabus_document_id != doc.id,
                    Subject.is_archived.is_(False),
                    func.lower(func.trim(Subject.name)).in_(doc_subj_names),
                ).limit(1)
            )
            dup_name = dup_res.scalar_one_or_none()
            if dup_name:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A subject with this name already exists. Rename it or delete the existing one first.",
                )

        doc.processing_status = "confirmed"
        doc.status = "confirmed"
        await session.commit()
        await session.refresh(doc)
        return {
            "document_id": str(doc.id),
            "processing_status": doc.processing_status,
        }

    async def list_subjects(self, session: AsyncSession, user_id: uuid.UUID) -> list[Subject]:
        stmt = (
            select(Subject)
            .where(Subject.user_id == user_id)
            .order_by(Subject.created_at.desc())
        )
        return list((await session.execute(stmt)).scalars().all())

    async def get_subject_tree(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
        include_deleted: bool = False,
    ) -> SubjectTreeOut:
        subject = await _get_owned_or_404(session, Subject, subject_id, user_id, "Subject")
        return await build_subject_tree(session, user_id, subject, include_deleted=include_deleted)

    async def update_subject(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
        payload: SubjectUpdate,
    ) -> Subject:
        repo = UserScopedRepository(session, Subject, user_id)
        updated = await repo.update(subject_id, **payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
        await session.commit()
        await session.refresh(updated)
        return updated

    async def delete_subject(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
    ) -> dict[str, Any]:
        """Delete an owned subject and cascade-remove its units, chapters, topics, and progress."""
        repo = UserScopedRepository(session, Subject, user_id)
        deleted = await repo.delete(subject_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")
        await session.commit()
        return {"deleted": True, "subject_id": str(subject_id)}

    async def update_unit(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        unit_id: uuid.UUID,
        payload: UnitUpdate,
    ) -> SyllabusUnit:
        repo = UserScopedRepository(session, SyllabusUnit, user_id)
        updated = await repo.update(unit_id, **payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found")
        await session.commit()
        await session.refresh(updated)
        return updated

    async def update_chapter(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        chapter_id: uuid.UUID,
        payload: ChapterUpdate,
    ) -> Chapter:
        repo = UserScopedRepository(session, Chapter, user_id)
        updated = await repo.update(chapter_id, **payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chapter not found")
        await session.commit()
        await session.refresh(updated)
        return updated

    async def create_topic(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: TopicCreate,
    ) -> Topic:
        await _get_owned_or_404(session, Subject, payload.subject_id, user_id, "Subject")
        unit: SyllabusUnit = await _get_owned_or_404(
            session, SyllabusUnit, payload.unit_id, user_id, "Unit"
        )
        if unit.subject_id != payload.subject_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unit does not belong to the specified subject",
            )

        if payload.chapter_id is not None:
            chap: Chapter = await _get_owned_or_404(
                session, Chapter, payload.chapter_id, user_id, "Chapter"
            )
            if chap.unit_id != payload.unit_id or chap.subject_id != payload.subject_id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Chapter does not belong to the specified unit/subject",
                )

        hierarchy_level = 0
        if payload.parent_topic_id is not None:
            parent: Topic = await _get_owned_or_404(
                session, Topic, payload.parent_topic_id, user_id, "Parent topic"
            )
            if (
                parent.subject_id != payload.subject_id
                or parent.unit_id != payload.unit_id
                or parent.chapter_id != payload.chapter_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Parent topic does not share the same subject/unit/chapter lineage",
                )
            hierarchy_level = parent.hierarchy_level + 1

        max_order_stmt = select(func.coalesce(func.max(Topic.display_order), -1)).where(
            *_sibling_scope_filter(
                user_id, payload.unit_id, payload.chapter_id, payload.parent_topic_id
            )
        )
        next_order = int((await session.execute(max_order_stmt)).scalar_one()) + 1

        topic = Topic(
            user_id=user_id,
            subject_id=payload.subject_id,
            unit_id=payload.unit_id,
            chapter_id=payload.chapter_id,
            parent_topic_id=payload.parent_topic_id,
            title=payload.title,
            description=payload.description,
            original_numbering=payload.original_numbering,
            item_type=payload.item_type,
            priority=payload.priority,
            difficulty=payload.difficulty,
            estimated_hours=payload.estimated_hours,
            hierarchy_level=hierarchy_level,
            display_order=next_order,
            order_index=next_order,
            is_ai_extracted=False,
            is_verified=True,
            needs_verification=False,
        )
        session.add(topic)
        await session.commit()
        await session.refresh(topic)
        return topic

    async def update_topic(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
        payload: TopicUpdate,
    ) -> Topic:
        data = payload.model_dump(exclude_unset=True)
        if data.get("is_verified") is True and "needs_verification" not in data:
            data["needs_verification"] = False

        repo = UserScopedRepository(session, Topic, user_id)
        updated = await repo.update(topic_id, **data)
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")
        await session.commit()
        await session.refresh(updated)
        return updated

    async def soft_delete_topic(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
    ) -> dict[str, Any]:
        await _get_owned_or_404(session, Topic, topic_id, user_id, "Topic")
        target_ids = await _get_descendant_ids_cte(session, user_id, topic_id)
        batch_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        res = await session.execute(
            update(Topic)
            .where(Topic.id.in_(target_ids), Topic.user_id == user_id)
            .values(
                is_deleted=True,
                deleted_at=now,
                deleted_batch_id=batch_id,
                updated_at=now,
            )
        )
        await session.commit()
        return {
            "deleted_count": res.rowcount or len(target_ids),
            "deleted_batch_id": str(batch_id),
        }

    async def restore_topic(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
    ) -> dict[str, Any]:
        topic: Topic = await _get_owned_or_404(session, Topic, topic_id, user_id, "Topic")
        ids_to_restore: set[uuid.UUID] = {topic.id}

        descendant_ids = await _get_descendant_ids_cte(session, user_id, topic.id)
        if topic.deleted_batch_id is not None:
            batch_stmt = select(Topic.id).where(
                Topic.user_id == user_id,
                Topic.deleted_batch_id == topic.deleted_batch_id,
                Topic.id.in_(descendant_ids),
            )
            batch_ids = list((await session.execute(batch_stmt)).scalars().all())
            ids_to_restore.update(batch_ids)

        ancestor_ids = await _get_ancestor_ids_cte(session, user_id, topic.parent_topic_id)
        ids_to_restore.update(ancestor_ids)

        now = datetime.now(timezone.utc)
        res = await session.execute(
            update(Topic)
            .where(
                Topic.id.in_(list(ids_to_restore)),
                Topic.user_id == user_id,
                Topic.is_deleted.is_(True),
            )
            .values(
                is_deleted=False,
                deleted_at=None,
                deleted_batch_id=None,
                updated_at=now,
            )
        )
        await session.commit()
        return {
            "restored_count": res.rowcount or 0,
            "topic_id": str(topic.id),
        }

    async def reorder_topics(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: TopicReorderRequest,
    ) -> list[Topic]:
        scope = payload.parent_scope
        stmt = (
            select(Topic)
            .where(
                *_sibling_scope_filter(
                    user_id, scope.unit_id, scope.chapter_id, scope.parent_topic_id
                )
            )
            .with_for_update()
        )
        siblings = list((await session.execute(stmt)).scalars().all())
        sibling_map = {t.id: t for t in siblings}

        if len(payload.ordered_topic_ids) != len(siblings) or set(payload.ordered_topic_ids) != set(
            sibling_map.keys()
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="ordered_topic_ids must contain the exact set of active siblings in parent_scope",
            )

        ordered: list[Topic] = []
        for idx, tid in enumerate(payload.ordered_topic_ids):
            topic = sibling_map[tid]
            topic.display_order = idx
            topic.order_index = idx
            ordered.append(topic)

        await session.commit()
        return ordered

    async def move_topic(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
        payload: TopicMoveRequest,
    ) -> Topic:
        source: Topic = await _get_owned_or_404(session, Topic, topic_id, user_id, "Topic")
        await _get_owned_or_404(
            session, Subject, payload.target_subject_id, user_id, "Target subject"
        )
        target_unit: SyllabusUnit = await _get_owned_or_404(
            session, SyllabusUnit, payload.target_unit_id, user_id, "Target unit"
        )
        if target_unit.subject_id != payload.target_subject_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Target unit does not belong to target subject",
            )

        if payload.target_chapter_id is not None:
            target_chap: Chapter = await _get_owned_or_404(
                session, Chapter, payload.target_chapter_id, user_id, "Target chapter"
            )
            if (
                target_chap.unit_id != payload.target_unit_id
                or target_chap.subject_id != payload.target_subject_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Target chapter does not belong to target unit/subject",
                )

        descendant_ids = await _get_descendant_ids_cte(session, user_id, source.id)

        new_root_level = 0
        if payload.target_parent_topic_id is not None:
            if (
                payload.target_parent_topic_id == source.id
                or payload.target_parent_topic_id in descendant_ids
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Circular ancestry detected: cannot move a topic under itself or its descendant",
                )
            target_parent: Topic = await _get_owned_or_404(
                session, Topic, payload.target_parent_topic_id, user_id, "Target parent topic"
            )
            if (
                target_parent.subject_id != payload.target_subject_id
                or target_parent.unit_id != payload.target_unit_id
                or target_parent.chapter_id != payload.target_chapter_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Target parent topic does not match target subject/unit/chapter",
                )
            new_root_level = target_parent.hierarchy_level + 1

        old_unit_id = source.unit_id
        old_chapter_id = source.chapter_id
        old_parent_id = source.parent_topic_id
        level_delta = new_root_level - source.hierarchy_level
        now = datetime.now(timezone.utc)

        # Update source + all descendants atomically
        await session.execute(
            update(Topic)
            .where(Topic.id.in_(descendant_ids), Topic.user_id == user_id)
            .values(
                subject_id=payload.target_subject_id,
                unit_id=payload.target_unit_id,
                chapter_id=payload.target_chapter_id,
                hierarchy_level=Topic.hierarchy_level + level_delta,
                updated_at=now,
            )
        )
        await session.execute(
            update(Topic)
            .where(Topic.id == source.id, Topic.user_id == user_id)
            .values(parent_topic_id=payload.target_parent_topic_id, updated_at=now)
        )

        # Re-sequence source siblings (excluding moved topic)
        src_siblings_stmt = (
            select(Topic)
            .where(*_sibling_scope_filter(user_id, old_unit_id, old_chapter_id, old_parent_id))
            .order_by(Topic.display_order.asc(), Topic.created_at.asc())
            .with_for_update()
        )
        src_siblings = [
            t for t in (await session.execute(src_siblings_stmt)).scalars().all() if t.id != source.id
        ]
        for idx, sib in enumerate(src_siblings):
            sib.display_order = idx
            sib.order_index = idx

        # Re-sequence destination siblings (inserting moved topic at target_display_order)
        dst_siblings_stmt = (
            select(Topic)
            .where(
                *_sibling_scope_filter(
                    user_id,
                    payload.target_unit_id,
                    payload.target_chapter_id,
                    payload.target_parent_topic_id,
                )
            )
            .order_by(Topic.display_order.asc(), Topic.created_at.asc())
            .with_for_update()
        )
        dst_siblings = [
            t for t in (await session.execute(dst_siblings_stmt)).scalars().all() if t.id != source.id
        ]

        insert_pos = (
            min(payload.target_display_order, len(dst_siblings))
            if payload.target_display_order is not None
            else len(dst_siblings)
        )
        await session.refresh(source)
        dst_siblings.insert(insert_pos, source)
        for idx, sib in enumerate(dst_siblings):
            sib.display_order = idx
            sib.order_index = idx

        await session.commit()
        await session.refresh(source)
        return source


syllabus_service = SyllabusService()
