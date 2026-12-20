import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.all_models import (
    ExamDate,
    StudyPlan,
    StudySession,
    Subject,
    SyllabusUnit,
    Topic,
)
from app.repositories.base import UserScopedRepository
from app.schemas.planner import (
    ExamDateCreate,
    ExamDateOut,
    ExamDateUpdate,
    FocusSessionLogRequest,
    GeneratePlanRequest,
    GeneratePlanResponse,
    CatchUpResponse,
    StudyPlanCreate,
    StudyPlanOut,
    StudyPlanUpdate,
    StudySessionCompleteRequest,
    StudySessionCreate,
    StudySessionOut,
    StudySessionUpdate,
)

PRIORITY_WEIGHTS: dict[str, int] = {
    "critical": 4,
    "high": 3,
    "medium": 2,
    "low": 1,
}


def _days_remaining(exam_dt: datetime, today: date | None = None) -> int:
    ref = today or datetime.now(timezone.utc).date()
    return (exam_dt.date() - ref).days


def _score_topic(
    topic: Topic,
    nearest_exam_days: int | None,
) -> float:
    # Higher score = scheduled earlier
    if nearest_exam_days is not None:
        clamped_days = max(0, nearest_exam_days)
        exam_urgency = 100.0 / (clamped_days + 1.0)
    else:
        exam_urgency = 0.0

    priority_score = PRIORITY_WEIGHTS.get(topic.priority, 2) * 10.0
    difficulty_val = float(topic.difficulty_rating or 3)
    revision_boost = 5.0 if topic.status == "needs_revision" else 0.0
    return exam_urgency + priority_score + difficulty_val + revision_boost


class PlannerService:
    """User-scoped CRUD for exam dates, study plans, sessions, and weighted scheduling."""

    # ------------------------------------------------------------------
    # Exam Dates
    # ------------------------------------------------------------------

    async def list_exams(self, session: AsyncSession, user_id: uuid.UUID) -> list[ExamDateOut]:
        stmt = (
            select(ExamDate, Subject.name.label("subject_name"))
            .join(Subject, ExamDate.subject_id == Subject.id)
            .where(ExamDate.user_id == user_id, Subject.user_id == user_id)
            .order_by(ExamDate.exam_date.asc())
        )
        rows = (await session.execute(stmt)).all()
        today = datetime.now(timezone.utc).date()
        return [
            ExamDateOut(
                id=exam.id,
                subject_id=exam.subject_id,
                subject_name=subject_name,
                title=exam.title,
                exam_date=exam.exam_date,
                exam_type=exam.exam_type,
                location=exam.location,
                notes=exam.notes,
                days_remaining=_days_remaining(exam.exam_date, today),
                created_at=exam.created_at,
                updated_at=exam.updated_at,
            )
            for exam, subject_name in rows
        ]

    async def create_exam(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: ExamDateCreate,
    ) -> ExamDateOut:
        subj_repo = UserScopedRepository(session, Subject, user_id)
        subj = await subj_repo.get_by_id(payload.subject_id)
        if subj is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")

        exam = ExamDate(
            user_id=user_id,
            subject_id=payload.subject_id,
            title=payload.title,
            exam_date=payload.exam_date,
            exam_type=payload.exam_type,
            location=payload.location,
            notes=payload.notes,
        )
        session.add(exam)
        await session.commit()
        await session.refresh(exam)

        return ExamDateOut(
            id=exam.id,
            subject_id=exam.subject_id,
            subject_name=subj.name,
            title=exam.title,
            exam_date=exam.exam_date,
            exam_type=exam.exam_type,
            location=exam.location,
            notes=exam.notes,
            days_remaining=_days_remaining(exam.exam_date),
            created_at=exam.created_at,
            updated_at=exam.updated_at,
        )

    async def update_exam(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        exam_id: uuid.UUID,
        payload: ExamDateUpdate,
    ) -> ExamDateOut:
        repo = UserScopedRepository(session, ExamDate, user_id)
        updated = await repo.update(exam_id, **payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam date not found")
        await session.commit()
        await session.refresh(updated)

        subj = await UserScopedRepository(session, Subject, user_id).get_by_id(updated.subject_id)
        return ExamDateOut(
            id=updated.id,
            subject_id=updated.subject_id,
            subject_name=subj.name if subj else "",
            title=updated.title,
            exam_date=updated.exam_date,
            exam_type=updated.exam_type,
            location=updated.location,
            notes=updated.notes,
            days_remaining=_days_remaining(updated.exam_date),
            created_at=updated.created_at,
            updated_at=updated.updated_at,
        )

    async def delete_exam(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        exam_id: uuid.UUID,
    ) -> dict[str, Any]:
        repo = UserScopedRepository(session, ExamDate, user_id)
        deleted = await repo.delete(exam_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Exam date not found")
        await session.commit()
        return {"deleted": True, "exam_id": str(exam_id)}

    # ------------------------------------------------------------------
    # Study Plans
    # ------------------------------------------------------------------

    async def list_plans(self, session: AsyncSession, user_id: uuid.UUID) -> list[StudyPlan]:
        stmt = (
            select(StudyPlan)
            .where(StudyPlan.user_id == user_id)
            .order_by(StudyPlan.created_at.desc())
        )
        return list((await session.execute(stmt)).scalars().all())

    async def create_plan(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: StudyPlanCreate,
    ) -> StudyPlan:
        if payload.end_date < payload.start_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="end_date must be on or after start_date",
            )
        if payload.subject_id is not None:
            subj = await UserScopedRepository(session, Subject, user_id).get_by_id(payload.subject_id)
            if subj is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subject not found")

        plan = StudyPlan(
            user_id=user_id,
            subject_id=payload.subject_id,
            title=payload.title,
            start_date=payload.start_date,
            end_date=payload.end_date,
            status="active",
            is_ai_generated=False,
            daily_hours_target=(
                Decimal(str(payload.daily_hours_target))
                if payload.daily_hours_target is not None
                else None
            ),
        )
        session.add(plan)
        await session.commit()
        await session.refresh(plan)
        return plan

    async def update_plan(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        plan_id: uuid.UUID,
        payload: StudyPlanUpdate,
    ) -> StudyPlan:
        data = payload.model_dump(exclude_unset=True)
        if "daily_hours_target" in data and data["daily_hours_target"] is not None:
            data["daily_hours_target"] = Decimal(str(data["daily_hours_target"]))
        repo = UserScopedRepository(session, StudyPlan, user_id)
        updated = await repo.update(plan_id, **data)
        if updated is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study plan not found")
        await session.commit()
        await session.refresh(updated)
        return updated

    async def delete_plan(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        plan_id: uuid.UUID,
    ) -> dict[str, Any]:
        repo = UserScopedRepository(session, StudyPlan, user_id)
        deleted = await repo.delete(plan_id)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Study plan not found")
        await session.commit()
        return {"deleted": True, "plan_id": str(plan_id)}

    # ------------------------------------------------------------------
    # Study Sessions
    # ------------------------------------------------------------------

    def _to_session_out(
        self,
        sess: StudySession,
        topic_title: str | None,
        subject_name: str | None,
        unit_name: str | None,
        topic_status: str | None,
        today: date,
    ) -> StudySessionOut:
        is_overdue = (
            sess.scheduled_date is not None
            and sess.scheduled_date < today
            and sess.status == "planned"
        )
        return StudySessionOut(
            id=sess.id,
            study_plan_id=sess.study_plan_id,
            topic_id=sess.topic_id,
            title=sess.title,
            scheduled_date=sess.scheduled_date,
            planned_minutes=sess.planned_minutes,
            actual_minutes=sess.actual_minutes,
            status=sess.status,
            started_at=sess.started_at,
            completed_at=sess.completed_at,
            notes=sess.notes,
            topic_title=topic_title,
            subject_name=subject_name,
            unit_name=unit_name,
            topic_status=topic_status,
            is_overdue=is_overdue,
        )

    async def _fetch_session_out(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
    ) -> StudySessionOut:
        stmt = (
            select(
                StudySession,
                Topic.title.label("topic_title"),
                Topic.status.label("topic_status"),
                Subject.name.label("subject_name"),
                SyllabusUnit.title.label("unit_name"),
            )
            .select_from(StudySession)
            .outerjoin(Topic, StudySession.topic_id == Topic.id)
            .outerjoin(Subject, Topic.subject_id == Subject.id)
            .outerjoin(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(StudySession.id == session_id, StudySession.user_id == user_id)
        )
        row = (await session.execute(stmt)).one_or_none()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Study session not found"
            )
        today = datetime.now(timezone.utc).date()
        return self._to_session_out(
            row.StudySession,
            row.topic_title,
            row.subject_name,
            row.unit_name,
            row.topic_status,
            today,
        )

    async def list_sessions(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        start_date: date | None = None,
        end_date: date | None = None,
        status_filter: str | None = None,
        overdue_only: bool = False,
        local_date: date | None = None,
    ) -> list[StudySessionOut]:
        today = local_date or datetime.now(timezone.utc).date()
        filters: list[Any] = [StudySession.user_id == user_id]
        if start_date is not None:
            filters.append(StudySession.scheduled_date >= start_date)
        if end_date is not None:
            filters.append(StudySession.scheduled_date <= end_date)
        if status_filter:
            filters.append(StudySession.status == status_filter)
        if overdue_only:
            filters.append(StudySession.scheduled_date < today)
            filters.append(StudySession.status == "planned")

        stmt = (
            select(
                StudySession,
                Topic.title.label("topic_title"),
                Topic.status.label("topic_status"),
                Subject.name.label("subject_name"),
                SyllabusUnit.title.label("unit_name"),
            )
            .select_from(StudySession)
            .outerjoin(Topic, StudySession.topic_id == Topic.id)
            .outerjoin(Subject, Topic.subject_id == Subject.id)
            .outerjoin(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(*filters)
            .order_by(StudySession.scheduled_date.asc().nullslast(), StudySession.created_at.asc())
        )
        rows = (await session.execute(stmt)).all()
        return [
            self._to_session_out(
                r.StudySession,
                r.topic_title,
                r.subject_name,
                r.unit_name,
                r.topic_status,
                today,
            )
            for r in rows
        ]

    async def create_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: StudySessionCreate,
    ) -> StudySessionOut:
        if payload.study_plan_id is not None:
            plan = await UserScopedRepository(session, StudyPlan, user_id).get_by_id(
                payload.study_plan_id
            )
            if plan is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="Study plan not found"
                )
        if payload.topic_id is not None:
            topic = await UserScopedRepository(session, Topic, user_id).get_by_id(payload.topic_id)
            if topic is None or topic.is_deleted:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

        sess = StudySession(
            user_id=user_id,
            study_plan_id=payload.study_plan_id,
            topic_id=payload.topic_id,
            title=payload.title,
            scheduled_date=payload.scheduled_date,
            planned_minutes=payload.planned_minutes,
            status="planned",
            notes=payload.notes,
        )
        session.add(sess)
        await session.commit()
        await session.refresh(sess)
        return await self._fetch_session_out(session, user_id, sess.id)

    async def update_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        payload: StudySessionUpdate,
    ) -> StudySessionOut:
        repo = UserScopedRepository(session, StudySession, user_id)
        updated = await repo.update(session_id, **payload.model_dump(exclude_unset=True))
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Study session not found"
            )
        await session.commit()
        return await self._fetch_session_out(session, user_id, updated.id)

    async def complete_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        payload: StudySessionCompleteRequest,
    ) -> StudySessionOut:
        """Mark study session completed and add actual_minutes to topic, WITHOUT completing topic."""
        repo = UserScopedRepository(session, StudySession, user_id)
        sess: StudySession | None = await repo.get_by_id(session_id)
        if sess is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Study session not found"
            )

        now = datetime.now(timezone.utc)
        minutes = payload.actual_minutes if payload.actual_minutes is not None else sess.planned_minutes
        sess.status = "completed"
        sess.completed_at = now
        sess.actual_minutes = minutes
        sess.duration_minutes = minutes
        if sess.started_at is None:
            sess.started_at = now

        # CRITICAL RULE: Never automatically mark Topic.status = 'completed'
        if sess.topic_id is not None:
            topic = await UserScopedRepository(session, Topic, user_id).get_by_id(sess.topic_id)
            if topic is not None:
                topic.actual_minutes = (topic.actual_minutes or 0) + minutes

        await session.commit()
        return await self._fetch_session_out(session, user_id, sess.id)

    async def log_focus_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: FocusSessionLogRequest,
    ) -> StudySessionOut:
        """Create a completed study session from the focus timer and increment topic.actual_minutes."""
        topic = await UserScopedRepository(session, Topic, user_id).get_by_id(payload.topic_id)
        if topic is None or topic.is_deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

        now = datetime.now(timezone.utc)
        today = now.date()
        sess = StudySession(
            user_id=user_id,
            topic_id=topic.id,
            title=f"Focus: {topic.title}",
            scheduled_date=today,
            planned_minutes=payload.duration_minutes,
            actual_minutes=payload.duration_minutes,
            duration_minutes=payload.duration_minutes,
            status="completed",
            started_at=now - timedelta(minutes=payload.duration_minutes),
            completed_at=now,
            notes=payload.notes,
        )
        session.add(sess)
        # CRITICAL RULE: Never automatically mark Topic.status = 'completed'
        topic.actual_minutes = (topic.actual_minutes or 0) + payload.duration_minutes
        await session.commit()
        await session.refresh(sess)
        return await self._fetch_session_out(session, user_id, sess.id)

    async def delete_session(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        session_id: uuid.UUID,
    ) -> dict[str, Any]:
        repo = UserScopedRepository(session, StudySession, user_id)
        deleted = await repo.delete(session_id)
        if not deleted:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Study session not found"
            )
        await session.commit()
        return {"deleted": True, "session_id": str(session_id)}

    # ------------------------------------------------------------------
    # Weighted Schedule Generator
    # ------------------------------------------------------------------

    async def generate_study_plan(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        payload: GeneratePlanRequest,
        default_topic_minutes: int = 45,
    ) -> GeneratePlanResponse:
        if payload.end_date < payload.start_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="end_date must be on or after start_date",
            )

        topic_filters: list[Any] = [
            Topic.user_id == user_id,
            Topic.is_deleted.is_(False),
            Topic.status != "completed",
            Subject.user_id == user_id,
            Subject.is_archived.is_(False),
        ]
        if not payload.include_needs_revision:
            topic_filters.append(Topic.status != "needs_revision")
        if payload.subject_ids:
            topic_filters.append(Topic.subject_id.in_(payload.subject_ids))

        topics_stmt = (
            select(Topic, Subject.name.label("subject_name"), SyllabusUnit.title.label("unit_name"))
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(*topic_filters)
        )
        topic_rows = (await session.execute(topics_stmt)).all()

        today = datetime.now(timezone.utc).date()
        exam_stmt = select(ExamDate).where(
            ExamDate.user_id == user_id,
            ExamDate.exam_date >= datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc),
        )
        if payload.subject_ids:
            exam_stmt = exam_stmt.where(ExamDate.subject_id.in_(payload.subject_ids))
        exams = list((await session.execute(exam_stmt)).scalars().all())

        nearest_exam_by_subject: dict[uuid.UUID, int] = {}
        for ex in exams:
            days = _days_remaining(ex.exam_date, today)
            prev = nearest_exam_by_subject.get(ex.subject_id)
            if prev is None or days < prev:
                nearest_exam_by_subject[ex.subject_id] = days

        scored = sorted(
            topic_rows,
            key=lambda r: (
                -_score_topic(r.Topic, nearest_exam_by_subject.get(r.Topic.subject_id)),
                r.Topic.display_order,
            ),
        )

        plan = StudyPlan(
            user_id=user_id,
            subject_id=(payload.subject_ids[0] if payload.subject_ids and len(payload.subject_ids) == 1 else None),
            title=payload.title,
            start_date=payload.start_date,
            end_date=payload.end_date,
            status="active",
            is_ai_generated=True,
            daily_hours_target=Decimal(str(payload.daily_hours_target)),
        )
        session.add(plan)
        await session.flush()

        daily_capacity = max(15, int(round(payload.daily_hours_target * 60)))
        current_day = payload.start_date
        used_minutes_today = 0

        created_sessions: list[tuple[StudySession, str, str, str, str]] = []
        unscheduled_count = 0

        fallback_minutes = max(10, int(default_topic_minutes or 45))
        for row in scored:
            topic: Topic = row.Topic
            est_minutes = (
                topic.estimated_minutes
                if topic.estimated_minutes and topic.estimated_minutes > 0
                else fallback_minutes
            )

            while current_day <= payload.end_date and used_minutes_today > 0 and (
                used_minutes_today + est_minutes > daily_capacity
            ):
                current_day += timedelta(days=1)
                used_minutes_today = 0

            if current_day > payload.end_date:
                unscheduled_count += 1
                continue

            sess = StudySession(
                user_id=user_id,
                study_plan_id=plan.id,
                topic_id=topic.id,
                title=topic.title[:255],
                scheduled_date=current_day,
                planned_minutes=est_minutes,
                status="planned",
            )
            session.add(sess)
            created_sessions.append(
                (sess, topic.title, row.subject_name, row.unit_name, topic.status)
            )
            used_minutes_today += est_minutes

        await session.commit()
        await session.refresh(plan)

        session_outs: list[StudySessionOut] = []
        for sess, t_title, s_name, u_name, t_status in created_sessions:
            await session.refresh(sess)
            session_outs.append(
                self._to_session_out(sess, t_title, s_name, u_name, t_status, today)
            )

        est_completion = (
            max(s.scheduled_date for s in session_outs if s.scheduled_date is not None)
            if session_outs
            else None
        )
        warning: str | None = None
        if unscheduled_count > 0:
            warning = (
                f"{unscheduled_count} remaining topics could not fit within "
                f"{payload.start_date} to {payload.end_date} at {payload.daily_hours_target}h/day."
            )

        return GeneratePlanResponse(
            plan=StudyPlanOut.model_validate(plan),
            sessions=session_outs,
            estimated_completion_date=est_completion,
            total_topics_scheduled=len(session_outs),
            unscheduled_topics_count=unscheduled_count,
            warning=warning,
        )

    async def catch_up_overdue_sessions(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        default_daily_hours: float = 2.0,
        today_override: date | None = None,
    ) -> CatchUpResponse:
        """Redistribute overdue planned sessions starting today, respecting daily hours and exam urgency."""
        today = today_override or datetime.now(timezone.utc).date()
        overdue_stmt = (
            select(
                StudySession,
                Topic.subject_id.label("subject_id"),
                Topic.title.label("topic_title"),
                Topic.status.label("topic_status"),
                Subject.name.label("subject_name"),
                SyllabusUnit.title.label("unit_name"),
            )
            .select_from(StudySession)
            .outerjoin(Topic, StudySession.topic_id == Topic.id)
            .outerjoin(Subject, Topic.subject_id == Subject.id)
            .outerjoin(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .where(
                StudySession.user_id == user_id,
                StudySession.status == "planned",
                StudySession.scheduled_date.is_not(None),
                StudySession.scheduled_date < today,
            )
            .order_by(StudySession.scheduled_date.asc(), StudySession.created_at.asc())
        )
        overdue_rows = list((await session.execute(overdue_stmt)).all())
        if not overdue_rows:
            return CatchUpResponse(rescheduled_count=0, updated_sessions=[])

        # Nearest upcoming exam date per subject
        today_dt = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
        exam_stmt = (
            select(ExamDate.subject_id, ExamDate.exam_date)
            .where(ExamDate.user_id == user_id, ExamDate.exam_date >= today_dt)
            .order_by(ExamDate.exam_date.asc())
        )
        nearest_exam: dict[uuid.UUID, int] = {}
        for row in (await session.execute(exam_stmt)).all():
            if row.subject_id not in nearest_exam:
                nearest_exam[row.subject_id] = max(0, (row.exam_date.date() - today).days)

        # Already-planned minutes on today and future days
        future_stmt = select(StudySession.scheduled_date, StudySession.planned_minutes).where(
            StudySession.user_id == user_id,
            StudySession.status == "planned",
            StudySession.scheduled_date.is_not(None),
            StudySession.scheduled_date >= today,
        )
        used_minutes: dict[date, int] = {}
        for row in (await session.execute(future_stmt)).all():
            if row.scheduled_date is not None:
                used_minutes[row.scheduled_date] = used_minutes.get(row.scheduled_date, 0) + int(
                    row.planned_minutes or 0
                )

        # Sort overdue sessions by nearest exam first, then original scheduled date
        overdue_rows.sort(
            key=lambda r: (
                nearest_exam.get(r.subject_id, 9999) if r.subject_id else 9999,
                r.StudySession.scheduled_date or today,
            )
        )

        daily_cap = max(30, int(round(max(0.5, float(default_daily_hours or 2.0)) * 60)))
        updated_outs: list[StudySessionOut] = []

        for r in overdue_rows:
            sess: StudySession = r.StudySession
            mins = max(5, int(sess.planned_minutes or 45))
            cursor = today
            while True:
                day_used = used_minutes.get(cursor, 0)
                if day_used == 0 or (day_used + mins <= daily_cap):
                    break
                cursor += timedelta(days=1)

            sess.scheduled_date = cursor
            used_minutes[cursor] = used_minutes.get(cursor, 0) + mins
            updated_outs.append(
                self._to_session_out(
                    sess,
                    r.topic_title,
                    r.subject_name,
                    r.unit_name,
                    r.topic_status,
                    today,
                )
            )

        await session.commit()
        return CatchUpResponse(
            rescheduled_count=len(updated_outs),
            updated_sessions=updated_outs,
        )

    @staticmethod
    def _escape_ics_text(value: str) -> str:
        return (
            value.replace("\\", "\\\\")
            .replace("\r\n", "\\n")
            .replace("\n", "\\n")
            .replace(",", "\\,")
            .replace(";", "\\;")
        )

    async def export_planner_ics(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        today_override: date | None = None,
    ) -> str:
        """Generate RFC 5545 iCalendar (.ics) containing upcoming exams and planned sessions."""
        today = today_override or datetime.now(timezone.utc).date()
        today_dt = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
        dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        exams_stmt = (
            select(ExamDate, Subject.name.label("subject_name"))
            .join(Subject, ExamDate.subject_id == Subject.id)
            .where(ExamDate.user_id == user_id, ExamDate.exam_date >= today_dt)
            .order_by(ExamDate.exam_date.asc())
        )
        exam_rows = (await session.execute(exams_stmt)).all()

        sess_stmt = (
            select(
                StudySession,
                Topic.title.label("topic_title"),
                Subject.name.label("subject_name"),
            )
            .select_from(StudySession)
            .outerjoin(Topic, StudySession.topic_id == Topic.id)
            .outerjoin(Subject, Topic.subject_id == Subject.id)
            .where(
                StudySession.user_id == user_id,
                StudySession.status == "planned",
                StudySession.scheduled_date.is_not(None),
            )
            .order_by(StudySession.scheduled_date.asc(), StudySession.created_at.asc())
        )
        sess_rows = (await session.execute(sess_stmt)).all()

        lines: list[str] = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//SyllabusFlow//Study Planner//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
        ]

        for row in exam_rows:
            ex: ExamDate = row.ExamDate
            start_d = ex.exam_date.date()
            end_d = start_d + timedelta(days=1)
            summary = self._escape_ics_text(f"Exam: {ex.title} ({row.subject_name})")
            desc = self._escape_ics_text(
                f"Type: {ex.exam_type}" + (f" | {ex.notes}" if ex.notes else "")
            )
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:exam-{ex.id}@syllabusflow",
                    f"DTSTAMP:{dtstamp}",
                    f"DTSTART;VALUE=DATE:{start_d.strftime('%Y%m%d')}",
                    f"DTEND;VALUE=DATE:{end_d.strftime('%Y%m%d')}",
                    f"SUMMARY:{summary}",
                    f"DESCRIPTION:{desc}",
                    "END:VEVENT",
                ]
            )

        for row in sess_rows:
            sess: StudySession = row.StudySession
            if sess.scheduled_date is None:
                continue
            start_d = sess.scheduled_date
            end_d = start_d + timedelta(days=1)
            label = row.topic_title or sess.title or "Study Session"
            subj_part = f" - {row.subject_name}" if row.subject_name else ""
            summary = self._escape_ics_text(
                f"Study: {label}{subj_part} ({sess.planned_minutes}m)"
            )
            desc = self._escape_ics_text(sess.notes or f"Planned duration: {sess.planned_minutes} minutes")
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:session-{sess.id}@syllabusflow",
                    f"DTSTAMP:{dtstamp}",
                    f"DTSTART;VALUE=DATE:{start_d.strftime('%Y%m%d')}",
                    f"DTEND;VALUE=DATE:{end_d.strftime('%Y%m%d')}",
                    f"SUMMARY:{summary}",
                    f"DESCRIPTION:{desc}",
                    "END:VEVENT",
                ]
            )

        lines.append("END:VCALENDAR")
        return "\r\n".join(lines) + "\r\n"


planner_service = PlannerService()
