import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.all_models import (
    RevisionSchedule,
    Subject,
    SyllabusUnit,
    Topic,
)
from app.repositories.base import UserScopedRepository
from app.schemas.revision import (
    RevisionCompleteRequest,
    RevisionCreate,
    RevisionDashboardOut,
    RevisionOut,
    RevisionUpdate,
)


class RevisionService:
    """User-scoped spaced revision scheduling and dashboard service."""

    async def _fetch_revision_out(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        revision_id: uuid.UUID,
    ) -> RevisionOut:
        stmt = (
            select(
                RevisionSchedule,
                Topic.title.label("topic_title"),
                Subject.name.label("subject_name"),
                SyllabusUnit.title.label("unit_name"),
            )
            .select_from(RevisionSchedule)
            .join(Topic, RevisionSchedule.topic_id == Topic.id)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(RevisionSchedule.id == revision_id, RevisionSchedule.user_id == user_id)
        )
        row = (await session.execute(stmt)).one_or_none()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Revision schedule not found"
            )
        rev: RevisionSchedule = row.RevisionSchedule
        return RevisionOut(
            id=rev.id,
            topic_id=rev.topic_id,
            topic_title=row.topic_title,
            subject_name=row.subject_name,
            unit_name=row.unit_name,
            next_revision_date=rev.next_revision_date,
            frequency_days=rev.frequency_days,
            interval_days=int(getattr(rev, "interval_days", 1) or 1),
            ease_factor=float(getattr(rev, "ease_factor", 2.5) or 2.5),
            revision_count=rev.revision_count,
            last_revised_at=rev.last_revised_at,
            status=rev.status,
            notes=rev.notes,
            created_at=rev.created_at,
            updated_at=rev.updated_at,
        )

    async def create_revision(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: RevisionCreate,
    ) -> RevisionOut:
        topic = await UserScopedRepository(session, Topic, user_id).get_by_id(payload.topic_id)
        if topic is None or topic.is_deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

        rev = RevisionSchedule(
            user_id=user_id,
            topic_id=payload.topic_id,
            next_revision_date=payload.next_revision_date,
            scheduled_for=datetime.combine(
                payload.next_revision_date, datetime.min.time(), tzinfo=timezone.utc
            ),
            frequency_days=payload.frequency_days,
            interval_days=payload.frequency_days,
            revision_count=0,
            status="scheduled",
            notes=payload.notes,
        )
        session.add(rev)
        await session.commit()
        await session.refresh(rev)
        return await self._fetch_revision_out(session, user_id, rev.id)

    async def update_revision(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        revision_id: uuid.UUID,
        payload: RevisionUpdate,
    ) -> RevisionOut:
        repo = UserScopedRepository(session, RevisionSchedule, user_id)
        data = payload.model_dump(exclude_unset=True)
        if "next_revision_date" in data and data["next_revision_date"] is not None:
            data["scheduled_for"] = datetime.combine(
                data["next_revision_date"], datetime.min.time(), tzinfo=timezone.utc
            )
        if "frequency_days" in data and data["frequency_days"] is not None:
            data["interval_days"] = data["frequency_days"]

        updated = await repo.update(revision_id, **data)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Revision schedule not found"
            )
        await session.commit()
        return await self._fetch_revision_out(session, user_id, updated.id)

    async def complete_revision(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        revision_id: uuid.UUID,
        payload: RevisionCompleteRequest,
    ) -> RevisionOut:
        repo = UserScopedRepository(session, RevisionSchedule, user_id)
        rev: RevisionSchedule | None = await repo.get_by_id(revision_id)
        if rev is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Revision schedule not found"
            )

        now = datetime.now(timezone.utc)
        today = now.date()
        prev_count = rev.revision_count or 0
        current_interval = int(getattr(rev, "interval_days", None) or rev.frequency_days or 1)
        ease = float(getattr(rev, "ease_factor", 2.5) or 2.5)

        rev.last_revised_at = now
        rev.revision_count = prev_count + 1
        if payload.notes is not None:
            rev.notes = payload.notes

        if payload.schedule_next:
            if payload.rating == "hard":
                next_interval = 2 if prev_count == 0 else max(1, round(current_interval * 0.8))
                rev.ease_factor = max(1.3, round(ease - 0.15, 2))
                rev.interval_days = next_interval
            elif payload.rating == "good":
                if prev_count == 0:
                    next_interval = 3
                elif prev_count == 1:
                    next_interval = 7
                else:
                    next_interval = max(1, round(current_interval * ease))
                rev.interval_days = next_interval
            elif payload.rating == "easy":
                next_interval = (
                    5 if prev_count == 0 else max(1, round(current_interval * ease * 1.3))
                )
                rev.ease_factor = min(3.0, round(ease + 0.15, 2))
                rev.interval_days = next_interval
            else:
                next_interval = rev.frequency_days

            next_date = today + timedelta(days=next_interval)
            rev.next_revision_date = next_date
            rev.scheduled_for = datetime.combine(next_date, datetime.min.time(), tzinfo=timezone.utc)
            rev.status = "scheduled"
        else:
            rev.status = "completed"
            rev.completed_at = now

        await session.commit()
        return await self._fetch_revision_out(session, user_id, rev.id)

    async def delete_revision(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        revision_id: uuid.UUID,
    ) -> dict[str, Any]:
        repo = UserScopedRepository(session, RevisionSchedule, user_id)
        deleted = await repo.delete(revision_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Revision schedule not found"
            )
        await session.commit()
        return {"deleted": True, "revision_id": str(revision_id)}

    async def get_revision_dashboard(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        today_override: date | None = None,
    ) -> RevisionDashboardOut:
        today = today_override or datetime.now(timezone.utc).date()

        stmt = (
            select(
                RevisionSchedule,
                Topic.title.label("topic_title"),
                Subject.name.label("subject_name"),
                SyllabusUnit.title.label("unit_name"),
            )
            .select_from(RevisionSchedule)
            .join(Topic, RevisionSchedule.topic_id == Topic.id)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(
                RevisionSchedule.user_id == user_id,
                Topic.is_deleted.is_(False),
                Subject.is_archived.is_(False),
            )
            .order_by(RevisionSchedule.next_revision_date.asc().nullslast())
        )
        rows = (await session.execute(stmt)).all()

        due_today: list[RevisionOut] = []
        overdue: list[RevisionOut] = []
        upcoming: list[RevisionOut] = []
        recently_revised_all: list[RevisionOut] = []

        for r in rows:
            rev: RevisionSchedule = r.RevisionSchedule
            out = RevisionOut(
                id=rev.id,
                topic_id=rev.topic_id,
                topic_title=r.topic_title,
                subject_name=r.subject_name,
                unit_name=r.unit_name,
                next_revision_date=rev.next_revision_date,
                frequency_days=rev.frequency_days,
                interval_days=int(getattr(rev, "interval_days", 1) or 1),
                ease_factor=float(getattr(rev, "ease_factor", 2.5) or 2.5),
                revision_count=rev.revision_count,
                last_revised_at=rev.last_revised_at,
                status=rev.status,
                notes=rev.notes,
                created_at=rev.created_at,
                updated_at=rev.updated_at,
            )
            if rev.last_revised_at is not None:
                recently_revised_all.append(out)

            if rev.status != "completed" and rev.next_revision_date is not None:
                if rev.next_revision_date < today:
                    overdue.append(out)
                elif rev.next_revision_date == today:
                    due_today.append(out)
                else:
                    upcoming.append(out)

        recently_revised = sorted(
            recently_revised_all,
            key=lambda x: x.last_revised_at or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )[:10]

        return RevisionDashboardOut(
            due_today=due_today,
            overdue=overdue,
            upcoming=upcoming,
            recently_revised=recently_revised,
        )


revision_service = RevisionService()
