import secrets
import uuid
from collections import defaultdict
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.all_models import Chapter, Subject, SyllabusUnit, Topic
from app.schemas.sharing import (
    CloneSyllabusOut,
    SharedChapterOut,
    SharedSyllabusOut,
    SharedTopicOut,
    SharedUnitOut,
    ShareLinkOut,
)


def _build_shared_topic_tree(topics: list[Topic]) -> list[SharedTopicOut]:
    by_id: dict[uuid.UUID, SharedTopicOut] = {}
    children_map: dict[uuid.UUID | None, list[SharedTopicOut]] = defaultdict(list)

    for t in sorted(topics, key=lambda x: (x.hierarchy_level, x.display_order, x.created_at)):
        node = SharedTopicOut(
            id=t.id,
            title=t.title,
            item_type=t.item_type,
            hierarchy_level=t.hierarchy_level,
            display_order=t.display_order,
            estimated_minutes=t.estimated_minutes,
            children=[],
        )
        by_id[t.id] = node

    for t in sorted(topics, key=lambda x: (x.hierarchy_level, x.display_order, x.created_at)):
        node = by_id[t.id]
        parent_id = t.parent_topic_id if t.parent_topic_id in by_id else None
        children_map[parent_id].append(node)

    for tid, node in by_id.items():
        node.children = children_map.get(tid, [])

    return children_map.get(None, [])


class SharingService:
    """Handles shareable read-only syllabus templates and 1-click cloning."""

    async def create_share_link(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
    ) -> ShareLinkOut:
        stmt = select(Subject).where(Subject.id == subject_id, Subject.user_id == user_id)
        subj = (await session.execute(stmt)).scalar_one_or_none()
        if subj is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")

        if not subj.share_token:
            subj.share_token = secrets.token_urlsafe(16)[:32]
        subj.is_shared = True
        await session.commit()
        return ShareLinkOut(
            share_token=subj.share_token,
            share_path=f"/share/{subj.share_token}",
        )

    async def revoke_share_link(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID,
    ) -> dict[str, Any]:
        stmt = select(Subject).where(Subject.id == subject_id, Subject.user_id == user_id)
        subj = (await session.execute(stmt)).scalar_one_or_none()
        if subj is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")

        subj.is_shared = False
        subj.share_token = None
        await session.commit()
        return {"revoked": True, "subject_id": str(subject_id)}

    async def _load_shared_subject(
        self, session: AsyncSession, share_token: str
    ) -> tuple[Subject, list[SyllabusUnit], list[Chapter], list[Topic]]:
        subj_stmt = select(Subject).where(
            Subject.share_token == share_token,
            Subject.is_shared.is_(True),
            Subject.is_archived.is_(False),
        )
        subj = (await session.execute(subj_stmt)).scalar_one_or_none()
        if subj is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Shared syllabus not found"
            )

        units_stmt = (
            select(SyllabusUnit)
            .where(SyllabusUnit.subject_id == subj.id)
            .order_by(SyllabusUnit.unit_number.asc(), SyllabusUnit.created_at.asc())
        )
        units = list((await session.execute(units_stmt)).scalars().all())

        chapters_stmt = (
            select(Chapter)
            .where(Chapter.subject_id == subj.id)
            .order_by(Chapter.chapter_number.asc(), Chapter.created_at.asc())
        )
        chapters = list((await session.execute(chapters_stmt)).scalars().all())

        topics_stmt = (
            select(Topic)
            .where(Topic.subject_id == subj.id, Topic.is_deleted.is_(False))
            .order_by(Topic.hierarchy_level.asc(), Topic.display_order.asc())
        )
        topics = list((await session.execute(topics_stmt)).scalars().all())
        return subj, units, chapters, topics

    async def get_shared_syllabus(
        self, session: AsyncSession, share_token: str
    ) -> SharedSyllabusOut:
        subj, units, chapters, topics = await self._load_shared_subject(session, share_token)

        chapters_by_unit: dict[uuid.UUID, list[Chapter]] = defaultdict(list)
        for c in chapters:
            chapters_by_unit[c.unit_id].append(c)

        topics_by_chapter: dict[uuid.UUID, list[Topic]] = defaultdict(list)
        unit_direct_topics: dict[uuid.UUID, list[Topic]] = defaultdict(list)
        for t in topics:
            if t.chapter_id is not None:
                topics_by_chapter[t.chapter_id].append(t)
            else:
                unit_direct_topics[t.unit_id].append(t)

        unit_outs: list[SharedUnitOut] = []
        for u in units:
            chap_outs = [
                SharedChapterOut(
                    id=c.id,
                    chapter_number=c.chapter_number,
                    title=c.title,
                    description=c.description,
                    topics=_build_shared_topic_tree(topics_by_chapter.get(c.id, [])),
                )
                for c in chapters_by_unit.get(u.id, [])
            ]
            unit_outs.append(
                SharedUnitOut(
                    id=u.id,
                    unit_number=u.unit_number,
                    title=u.title,
                    description=u.description,
                    chapters=chap_outs,
                    topics=_build_shared_topic_tree(unit_direct_topics.get(u.id, [])),
                )
            )

        return SharedSyllabusOut(
            name=subj.name,
            code=subj.code,
            credits=subj.credits,
            units=unit_outs,
        )

    async def clone_shared_syllabus(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        share_token: str,
    ) -> CloneSyllabusOut:
        subj, units, chapters, topics = await self._load_shared_subject(session, share_token)

        new_subj = Subject(
            id=uuid.uuid4(),
            user_id=user_id,
            code=subj.code,
            name=subj.name,
            credits=subj.credits,
            color_hex=subj.color_hex,
            instructor=subj.instructor,
            is_archived=False,
            is_shared=False,
            share_token=None,
        )
        session.add(new_subj)

        unit_id_map: dict[uuid.UUID, uuid.UUID] = {}
        for u in units:
            new_unit_id = uuid.uuid4()
            unit_id_map[u.id] = new_unit_id
            session.add(
                SyllabusUnit(
                    id=new_unit_id,
                    user_id=user_id,
                    subject_id=new_subj.id,
                    unit_number=u.unit_number,
                    title=u.title,
                    description=u.description,
                )
            )

        chapter_id_map: dict[uuid.UUID, uuid.UUID] = {}
        for c in chapters:
            mapped_unit_id = unit_id_map.get(c.unit_id)
            if mapped_unit_id is None:
                continue
            new_chap_id = uuid.uuid4()
            chapter_id_map[c.id] = new_chap_id
            session.add(
                Chapter(
                    id=new_chap_id,
                    user_id=user_id,
                    subject_id=new_subj.id,
                    unit_id=mapped_unit_id,
                    chapter_number=c.chapter_number,
                    title=c.title,
                    description=c.description,
                )
            )

        topic_id_map: dict[uuid.UUID, uuid.UUID] = {}
        for t in sorted(topics, key=lambda x: (x.hierarchy_level, x.display_order)):
            mapped_unit_id = unit_id_map.get(t.unit_id)
            if mapped_unit_id is None:
                continue
            new_topic_id = uuid.uuid4()
            topic_id_map[t.id] = new_topic_id
            mapped_chap_id = chapter_id_map.get(t.chapter_id) if t.chapter_id else None
            mapped_parent_id = topic_id_map.get(t.parent_topic_id) if t.parent_topic_id else None
            session.add(
                Topic(
                    id=new_topic_id,
                    user_id=user_id,
                    subject_id=new_subj.id,
                    unit_id=mapped_unit_id,
                    chapter_id=mapped_chap_id,
                    parent_topic_id=mapped_parent_id,
                    title=t.title,
                    item_type=t.item_type,
                    hierarchy_level=t.hierarchy_level,
                    display_order=t.display_order,
                    status="not_started",
                    priority=t.priority,
                    difficulty_rating=t.difficulty_rating,
                    estimated_minutes=t.estimated_minutes,
                    actual_minutes=0,
                    is_ai_extracted=False,
                    needs_verification=False,
                    is_potential_duplicate=False,
                    is_deleted=False,
                )
            )

        await session.commit()
        return CloneSyllabusOut(subject_id=new_subj.id, name=new_subj.name)


sharing_service = SharingService()
