import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.all_models import (
    Chapter,
    Subject,
    SyllabusUnit,
    Topic,
    TopicNote,
    TopicStatusHistory,
)
from app.schemas.progress import (
    OverallProgressOut,
    SearchResultOut,
    SearchSortLiteral,
    SearchTopicItem,
    SubjectProgressOut,
    TopicHighlightOut,
    TopicHistoryOut,
    TopicNoteOut,
    TopicNoteUpsert,
    TopicStatusResponse,
    TopicStatusUpdate,
    TopicTrackingOut,
    TopicTrackingUpdate,
    UnitProgressOut,
)


def _calc_percentage(completed: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((completed / total) * 100.0, 1)


def _map_difficulty_label(rating: int) -> str:
    if rating <= 2:
        return "easy"
    if rating == 3:
        return "medium"
    return "hard"


async def _get_owned_topic_or_404(
    session: AsyncSession,
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
) -> Topic:
    stmt = select(Topic).where(
        Topic.id == topic_id,
        Topic.user_id == user_id,
        Topic.is_deleted.is_(False),
    )
    topic = (await session.execute(stmt)).scalar_one_or_none()
    if topic is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Topic not found",
        )
    return topic


class ProgressService:
    """Computes strict syllabus progress, status transitions, notes, and global search."""

    async def get_overview(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> OverallProgressOut:
        subj_count_stmt = select(func.count(Subject.id)).where(
            Subject.user_id == user_id,
            Subject.is_archived.is_(False),
        )
        total_subjects = int((await session.execute(subj_count_stmt)).scalar_one() or 0)

        unit_count_stmt = (
            select(func.count(SyllabusUnit.id))
            .select_from(SyllabusUnit)
            .join(Subject, SyllabusUnit.subject_id == Subject.id)
            .where(
                SyllabusUnit.user_id == user_id,
                Subject.user_id == user_id,
                Subject.is_archived.is_(False),
            )
        )
        total_units = int((await session.execute(unit_count_stmt)).scalar_one() or 0)

        counts_stmt = (
            select(
                func.count(Topic.id).label("total"),
                func.count(case((Topic.status == "completed", 1))).label("completed"),
                func.count(case((Topic.status == "in_progress", 1))).label("in_progress"),
                func.count(case((Topic.status == "not_started", 1))).label("not_started"),
                func.count(case((Topic.status == "needs_revision", 1))).label("needs_revision"),
            )
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Subject.user_id == user_id,
                Subject.is_archived.is_(False),
            )
        )
        row = (await session.execute(counts_stmt)).one()
        total_topics = int(row.total or 0)
        completed_topics = int(row.completed or 0)
        in_progress_topics = int(row.in_progress or 0)
        not_started_topics = int(row.not_started or 0)
        needs_revision_topics = int(row.needs_revision or 0)
        pending_topics = not_started_topics + in_progress_topics + needs_revision_topics

        recent_stmt = (
            select(
                Topic.id,
                Topic.title,
                Topic.subject_id,
                Subject.name.label("subject_name"),
                Topic.unit_id,
                SyllabusUnit.title.label("unit_name"),
                Topic.status,
                Topic.completed_at,
                Topic.updated_at,
            )
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Topic.status == "completed",
                Subject.is_archived.is_(False),
            )
            .order_by(Topic.completed_at.desc().nullslast(), Topic.updated_at.desc())
            .limit(5)
        )
        recent_rows = (await session.execute(recent_stmt)).all()
        recently_completed = [
            TopicHighlightOut(
                id=r.id,
                title=r.title,
                subject_id=r.subject_id,
                subject_name=r.subject_name,
                unit_id=r.unit_id,
                unit_name=r.unit_name,
                status=r.status,
                completed_at=r.completed_at,
                updated_at=r.updated_at,
            )
            for r in recent_rows
        ]

        rev_stmt = (
            select(
                Topic.id,
                Topic.title,
                Topic.subject_id,
                Subject.name.label("subject_name"),
                Topic.unit_id,
                SyllabusUnit.title.label("unit_name"),
                Topic.status,
                Topic.completed_at,
                Topic.updated_at,
            )
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Topic.status == "needs_revision",
                Subject.is_archived.is_(False),
            )
            .order_by(Topic.updated_at.desc())
            .limit(5)
        )
        rev_rows = (await session.execute(rev_stmt)).all()
        needs_revision_list = [
            TopicHighlightOut(
                id=r.id,
                title=r.title,
                subject_id=r.subject_id,
                subject_name=r.subject_name,
                unit_id=r.unit_id,
                unit_name=r.unit_name,
                status=r.status,
                completed_at=r.completed_at,
                updated_at=r.updated_at,
            )
            for r in rev_rows
        ]

        return OverallProgressOut(
            total_subjects=total_subjects,
            total_units=total_units,
            total_topics=total_topics,
            completed_topics=completed_topics,
            in_progress_topics=in_progress_topics,
            not_started_topics=not_started_topics,
            needs_revision_topics=needs_revision_topics,
            pending_topics=pending_topics,
            completion_percentage=_calc_percentage(completed_topics, total_topics),
            recently_completed=recently_completed,
            needs_revision_list=needs_revision_list,
        )

    async def list_subject_progress(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID | None = None,
    ) -> list[SubjectProgressOut]:
        subj_stmt = select(Subject).where(
            Subject.user_id == user_id,
            Subject.is_archived.is_(False),
        )
        if subject_id is not None:
            subj_stmt = subj_stmt.where(Subject.id == subject_id)
        subj_stmt = subj_stmt.order_by(Subject.created_at.asc())
        subjects = list((await session.execute(subj_stmt)).scalars().all())
        if not subjects:
            return []

        subj_ids = [s.id for s in subjects]

        unit_counts_stmt = (
            select(SyllabusUnit.subject_id, func.count(SyllabusUnit.id).label("cnt"))
            .where(SyllabusUnit.user_id == user_id, SyllabusUnit.subject_id.in_(subj_ids))
            .group_by(SyllabusUnit.subject_id)
        )
        unit_counts = {
            r.subject_id: int(r.cnt) for r in (await session.execute(unit_counts_stmt)).all()
        }

        topic_counts_stmt = (
            select(
                Topic.subject_id,
                func.count(Topic.id).label("total"),
                func.count(case((Topic.status == "completed", 1))).label("completed"),
                func.count(case((Topic.status == "in_progress", 1))).label("in_progress"),
                func.count(case((Topic.status == "needs_revision", 1))).label("needs_revision"),
            )
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Topic.subject_id.in_(subj_ids),
            )
            .group_by(Topic.subject_id)
        )
        topic_stats = {
            r.subject_id: r for r in (await session.execute(topic_counts_stmt)).all()
        }

        out: list[SubjectProgressOut] = []
        for s in subjects:
            stats = topic_stats.get(s.id)
            total = int(stats.total) if stats else 0
            completed = int(stats.completed) if stats else 0
            in_prog = int(stats.in_progress) if stats else 0
            needs_rev = int(stats.needs_revision) if stats else 0
            out.append(
                SubjectProgressOut(
                    subject_id=s.id,
                    subject_name=s.name,
                    code=s.code,
                    color_hex=s.color_hex,
                    total_units=unit_counts.get(s.id, 0),
                    total_topics=total,
                    completed_topics=completed,
                    remaining_topics=total - completed,
                    in_progress_topics=in_prog,
                    needs_revision_topics=needs_rev,
                    completion_percentage=_calc_percentage(completed, total),
                )
            )
        return out

    async def list_unit_progress(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
    ) -> list[UnitProgressOut]:
        subj_stmt = select(Subject).where(
            Subject.id == subject_id,
            Subject.user_id == user_id,
            Subject.is_archived.is_(False),
        )
        subject = (await session.execute(subj_stmt)).scalar_one_or_none()
        if subject is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Subject not found",
            )

        units_stmt = (
            select(SyllabusUnit)
            .where(SyllabusUnit.subject_id == subject_id, SyllabusUnit.user_id == user_id)
            .order_by(SyllabusUnit.unit_number.asc(), SyllabusUnit.created_at.asc())
        )
        units = list((await session.execute(units_stmt)).scalars().all())
        if not units:
            return []

        unit_ids = [u.id for u in units]
        counts_stmt = (
            select(
                Topic.unit_id,
                func.count(Topic.id).label("total"),
                func.count(case((Topic.status == "completed", 1))).label("completed"),
            )
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Topic.unit_id.in_(unit_ids),
            )
            .group_by(Topic.unit_id)
        )
        unit_stats = {r.unit_id: r for r in (await session.execute(counts_stmt)).all()}

        out: list[UnitProgressOut] = []
        for u in units:
            stats = unit_stats.get(u.id)
            total = int(stats.total) if stats else 0
            completed = int(stats.completed) if stats else 0
            out.append(
                UnitProgressOut(
                    unit_id=u.id,
                    unit_number=u.unit_number,
                    unit_name=u.title,
                    total_topics=total,
                    completed_topics=completed,
                    remaining_topics=total - completed,
                    completion_percentage=_calc_percentage(completed, total),
                )
            )
        return out

    async def update_topic_status(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
        payload: TopicStatusUpdate,
    ) -> TopicStatusResponse:
        topic = await _get_owned_topic_or_404(session, user_id, topic_id)
        now = datetime.now(timezone.utc)
        previous_status = topic.status
        new_status = payload.status

        if new_status != previous_status:
            history = TopicStatusHistory(
                user_id=user_id,
                topic_id=topic.id,
                old_status=previous_status,
                new_status=new_status,
                changed_at=now,
            )
            session.add(history)

        if new_status == "in_progress":
            if topic.started_at is None:
                topic.started_at = now
            topic.completed_at = None
        elif new_status == "completed":
            if topic.started_at is None:
                topic.started_at = now
            topic.completed_at = now
        else:
            topic.completed_at = None

        topic.status = new_status
        await session.commit()
        await session.refresh(topic)

        unit_list = await self.list_unit_progress(session, user_id, topic.subject_id)
        unit_prog = next(
            (u for u in unit_list if u.unit_id == topic.unit_id),
            UnitProgressOut(
                unit_id=topic.unit_id,
                unit_number=1,
                unit_name="",
                total_topics=0,
                completed_topics=0,
                remaining_topics=0,
                completion_percentage=0.0,
            ),
        )
        subj_list = await self.list_subject_progress(session, user_id, subject_id=topic.subject_id)
        subj_prog = subj_list[0]
        overall_prog = await self.get_overview(session, user_id)

        return TopicStatusResponse(
            topic_id=topic.id,
            status=topic.status,
            started_at=topic.started_at,
            completed_at=topic.completed_at,
            unit_progress=unit_prog,
            subject_progress=subj_prog,
            overall_progress=overall_prog,
        )

    async def update_topic_tracking(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
        payload: TopicTrackingUpdate,
    ) -> TopicTrackingOut:
        topic = await _get_owned_topic_or_404(session, user_id, topic_id)
        data = payload.model_dump(exclude_unset=True)

        if "priority" in data and data["priority"] is not None:
            topic.priority = data["priority"]
        if "difficulty" in data and data["difficulty"] is not None:
            rating = int(data["difficulty"])
            topic.difficulty_rating = rating
            topic.difficulty = _map_difficulty_label(rating)
        if "estimated_minutes" in data:
            topic.estimated_minutes = data["estimated_minutes"]
        if "actual_minutes" in data:
            topic.actual_minutes = data["actual_minutes"]

        await session.commit()
        await session.refresh(topic)
        return TopicTrackingOut.model_validate(topic)

    async def get_topic_history(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
    ) -> list[TopicHistoryOut]:
        await _get_owned_topic_or_404(session, user_id, topic_id)
        stmt = (
            select(TopicStatusHistory)
            .where(
                TopicStatusHistory.topic_id == topic_id,
                TopicStatusHistory.user_id == user_id,
            )
            .order_by(TopicStatusHistory.changed_at.desc())
        )
        rows = list((await session.execute(stmt)).scalars().all())
        return [
            TopicHistoryOut(
                id=r.id,
                previous_status=r.old_status,
                new_status=r.new_status,
                changed_at=r.changed_at,
            )
            for r in rows
        ]

    async def get_topic_note(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
    ) -> TopicNoteOut | None:
        await _get_owned_topic_or_404(session, user_id, topic_id)
        stmt = (
            select(TopicNote)
            .where(TopicNote.topic_id == topic_id, TopicNote.user_id == user_id)
            .order_by(TopicNote.updated_at.desc())
            .limit(1)
        )
        note = (await session.execute(stmt)).scalar_one_or_none()
        return TopicNoteOut.model_validate(note) if note else None

    async def upsert_topic_note(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        topic_id: uuid.UUID,
        payload: TopicNoteUpsert,
    ) -> TopicNoteOut:
        await _get_owned_topic_or_404(session, user_id, topic_id)
        stmt = (
            select(TopicNote)
            .where(TopicNote.topic_id == topic_id, TopicNote.user_id == user_id)
            .order_by(TopicNote.updated_at.desc())
            .limit(1)
        )
        note = (await session.execute(stmt)).scalar_one_or_none()
        if note is None:
            note = TopicNote(
                user_id=user_id,
                topic_id=topic_id,
                title=payload.title,
                content=payload.content,
            )
            session.add(note)
        else:
            note.content = payload.content
            if payload.title is not None:
                note.title = payload.title

        await session.commit()
        await session.refresh(note)
        return TopicNoteOut.model_validate(note)

    async def search_topics(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        q: str | None = None,
        subject_id: uuid.UUID | None = None,
        unit_id: uuid.UUID | None = None,
        status_filter: str | None = None,
        priority: str | None = None,
        difficulty: str | None = None,
        needs_revision_only: bool = False,
        sort: SearchSortLiteral = "syllabus_order",
        limit: int = 50,
        offset: int = 0,
    ) -> SearchResultOut:
        filters: list[Any] = [
            Topic.user_id == user_id,
            Topic.is_deleted.is_(False),
            Subject.user_id == user_id,
            Subject.is_archived.is_(False),
        ]

        if subject_id is not None:
            filters.append(Topic.subject_id == subject_id)
        if unit_id is not None:
            filters.append(Topic.unit_id == unit_id)
        if status_filter:
            filters.append(Topic.status == status_filter)
        if needs_revision_only:
            filters.append(Topic.status == "needs_revision")
        if priority:
            filters.append(Topic.priority == priority)
        if difficulty:
            if difficulty.isdigit():
                filters.append(Topic.difficulty_rating == int(difficulty))
            else:
                filters.append(Topic.difficulty == difficulty)
        if q and q.strip():
            pattern = f"%{q.strip()}%"
            filters.append(
                or_(
                    Subject.name.ilike(pattern),
                    SyllabusUnit.title.ilike(pattern),
                    Chapter.title.ilike(pattern),
                    Topic.title.ilike(pattern),
                    Topic.source_text.ilike(pattern),
                    TopicNote.content.ilike(pattern),
                )
            )

        base_from = (
            select(
                Topic.id,
                Topic.title,
                Topic.original_numbering,
                Topic.item_type,
                Topic.status,
                Topic.priority,
                Topic.difficulty,
                Topic.difficulty_rating,
                Topic.estimated_minutes,
                Topic.actual_minutes,
                Topic.subject_id,
                Subject.name.label("subject_name"),
                Topic.unit_id,
                SyllabusUnit.title.label("unit_name"),
                Topic.chapter_id,
                Chapter.title.label("chapter_name"),
                TopicNote.content.label("note_content"),
                Topic.source_page,
                Topic.updated_at,
            )
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .outerjoin(Chapter, Topic.chapter_id == Chapter.id)
            .outerjoin(
                TopicNote,
                (TopicNote.topic_id == Topic.id) & (TopicNote.user_id == user_id),
            )
            .where(*filters)
        )

        count_stmt = (
            select(func.count(func.distinct(Topic.id)))
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .outerjoin(Chapter, Topic.chapter_id == Chapter.id)
            .outerjoin(
                TopicNote,
                (TopicNote.topic_id == Topic.id) & (TopicNote.user_id == user_id),
            )
            .where(*filters)
        )
        total = int((await session.execute(count_stmt)).scalar_one() or 0)

        priority_rank = case(
            (Topic.priority.in_(["high", "critical"]), 0),
            (Topic.priority == "medium", 1),
            (Topic.priority == "low", 2),
            else_=3,
        )

        if sort == "alphabetical":
            order_by = [Topic.title.asc()]
        elif sort == "recently_updated":
            order_by = [Topic.updated_at.desc()]
        elif sort == "priority":
            order_by = [priority_rank.asc(), Topic.display_order.asc()]
        elif sort == "status":
            order_by = [Topic.status.asc(), Topic.display_order.asc()]
        else:
            order_by = [
                Subject.name.asc(),
                SyllabusUnit.unit_number.asc(),
                Topic.display_order.asc(),
                Topic.order_index.asc(),
            ]

        rows = (await session.execute(base_from.order_by(*order_by).limit(limit).offset(offset))).all()
        items = [
            SearchTopicItem(
                id=r.id,
                title=r.title,
                original_numbering=r.original_numbering,
                item_type=r.item_type,
                status=r.status,
                priority=r.priority,
                difficulty=r.difficulty,
                difficulty_rating=r.difficulty_rating,
                estimated_minutes=r.estimated_minutes,
                actual_minutes=r.actual_minutes,
                subject_id=r.subject_id,
                subject_name=r.subject_name,
                unit_id=r.unit_id,
                unit_name=r.unit_name,
                chapter_id=r.chapter_id,
                chapter_name=r.chapter_name,
                note_snippet=(r.note_content[:140] if r.note_content else None),
                source_page=r.source_page,
                updated_at=r.updated_at,
            )
            for r in rows
        ]

        return SearchResultOut(items=items, total=total, limit=limit, offset=offset)


progress_service = ProgressService()
