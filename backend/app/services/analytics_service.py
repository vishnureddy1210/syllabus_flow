import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.all_models import (
    Chapter,
    RevisionSchedule,
    StudySession,
    Subject,
    SyllabusUnit,
    Topic,
    TopicStatusHistory,
)
from app.schemas.analytics import (
    AnalyticsOverallOut,
    AnalyticsSummaryOut,
    CompletionTrendPoint,
    DailyActivityPoint,
    PendingByPriority,
    PendingByStatus,
    PendingBySubjectItem,
    PendingDistributionOut,
    RevisionPerformanceOut,
    SubjectCompletionItem,
    UnitCompletionItem,
)


def _pct(completed: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((completed / total) * 100.0, 1)


class AnalyticsService:
    """Computes user-scoped analytics aggregations and report export datasets."""

    async def get_analytics_summary(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        subject_id: uuid.UUID | None = None,
    ) -> AnalyticsSummaryOut:
        subj_stmt = select(Subject).where(
            Subject.user_id == user_id,
            Subject.is_archived.is_(False),
        )
        if subject_id is not None:
            subj_stmt = subj_stmt.where(Subject.id == subject_id)
        subj_stmt = subj_stmt.order_by(Subject.created_at.asc())
        subjects = list((await session.execute(subj_stmt)).scalars().all())
        subj_ids = [s.id for s in subjects]
        subj_map = {s.id: s for s in subjects}

        units: list[SyllabusUnit] = []
        # Aggregated topic counts keyed by (subject_id, unit_id, status, priority)
        topic_agg_rows: list[Any] = []
        if subj_ids:
            unit_stmt = (
                select(SyllabusUnit)
                .where(SyllabusUnit.user_id == user_id, SyllabusUnit.subject_id.in_(subj_ids))
                .order_by(SyllabusUnit.unit_number.asc(), SyllabusUnit.created_at.asc())
            )
            units = list((await session.execute(unit_stmt)).scalars().all())

            topic_agg_stmt = (
                select(
                    Topic.subject_id,
                    Topic.unit_id,
                    Topic.status,
                    Topic.priority,
                    func.count(Topic.id).label("cnt"),
                )
                .where(
                    Topic.user_id == user_id,
                    Topic.is_deleted.is_(False),
                    Topic.subject_id.in_(subj_ids),
                )
                .group_by(Topic.subject_id, Topic.unit_id, Topic.status, Topic.priority)
            )
            topic_agg_rows = list((await session.execute(topic_agg_stmt)).all())

        # Study sessions totals
        sess_stmt = select(
            func.count(StudySession.id).label("cnt"),
            func.coalesce(
                func.sum(func.coalesce(StudySession.actual_minutes, StudySession.planned_minutes, 0)),
                0,
            ).label("mins"),
        ).where(StudySession.user_id == user_id, StudySession.status == "completed")
        sess_row = (await session.execute(sess_stmt)).one()
        completed_sessions_count = int(sess_row.cnt or 0)
        total_study_minutes = int(sess_row.mins or 0)

        # Aggregate topic counts in-memory from compact GROUP BY buckets
        total_topics = 0
        completed_topics = 0
        in_progress_topics = 0
        not_started_topics = 0
        needs_revision_topics = 0
        high_priority_pending = 0
        medium_priority_pending = 0
        low_priority_pending = 0
        subj_totals: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0, 0])  # [total, completed]
        unit_totals: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0, 0])  # [total, completed]

        for row in topic_agg_rows:
            if isinstance(row, Topic):
                cnt = 1
                subj_id = row.subject_id
                unit_id = row.unit_id
                t_status = row.status
                t_priority = row.priority
            else:
                cnt = int(row.cnt or 0)
                subj_id = row.subject_id
                unit_id = row.unit_id
                t_status = row.status
                t_priority = row.priority

            total_topics += cnt
            subj_totals[subj_id][0] += cnt
            unit_totals[unit_id][0] += cnt
            if t_status == "completed":
                completed_topics += cnt
                subj_totals[subj_id][1] += cnt
                unit_totals[unit_id][1] += cnt
            else:
                if t_status == "in_progress":
                    in_progress_topics += cnt
                elif t_status == "not_started":
                    not_started_topics += cnt
                elif t_status == "needs_revision":
                    needs_revision_topics += cnt
                if t_priority in {"high", "critical"}:
                    high_priority_pending += cnt
                elif t_priority == "medium":
                    medium_priority_pending += cnt
                elif t_priority == "low":
                    low_priority_pending += cnt

        overall = AnalyticsOverallOut(
            total_subjects=len(subjects),
            total_units=len(units),
            total_topics=total_topics,
            completed_topics=completed_topics,
            in_progress_topics=in_progress_topics,
            not_started_topics=not_started_topics,
            needs_revision_topics=needs_revision_topics,
            completion_percentage=_pct(completed_topics, total_topics),
            total_study_minutes=total_study_minutes,
            completed_sessions_count=completed_sessions_count,
        )

        subject_completion: list[SubjectCompletionItem] = []
        pending_by_subject: list[PendingBySubjectItem] = []
        for s in subjects:
            s_total, s_comp = subj_totals[s.id]
            s_rem = s_total - s_comp
            subject_completion.append(
                SubjectCompletionItem(
                    subject_id=s.id,
                    subject_name=s.name,
                    code=s.code,
                    color_hex=s.color_hex,
                    total_topics=s_total,
                    completed_topics=s_comp,
                    remaining_topics=s_rem,
                    completion_percentage=_pct(s_comp, s_total),
                )
            )
            pending_by_subject.append(
                PendingBySubjectItem(subject_name=s.name, pending_count=s_rem)
            )

        unit_completion: list[UnitCompletionItem] = []
        for u in units:
            u_total, u_comp = unit_totals[u.id]
            subj = subj_map.get(u.subject_id)
            unit_completion.append(
                UnitCompletionItem(
                    unit_id=u.id,
                    subject_id=u.subject_id,
                    subject_name=subj.name if subj else "",
                    unit_number=u.unit_number,
                    unit_name=u.title,
                    total_topics=u_total,
                    completed_topics=u_comp,
                    completion_percentage=_pct(u_comp, u_total),
                )
            )

        pending_distribution = PendingDistributionOut(
            by_status=PendingByStatus(
                not_started=not_started_topics,
                in_progress=in_progress_topics,
                needs_revision=needs_revision_topics,
            ),
            by_priority=PendingByPriority(
                high=high_priority_pending,
                medium=medium_priority_pending,
                low=low_priority_pending,
            ),
            by_subject=pending_by_subject,
        )

        # Revision performance
        today = datetime.now(timezone.utc).date()
        rev_stmt = (
            select(RevisionSchedule)
            .join(Topic, RevisionSchedule.topic_id == Topic.id)
            .where(RevisionSchedule.user_id == user_id, Topic.is_deleted.is_(False))
        )
        revisions = list((await session.execute(rev_stmt)).scalars().all())
        active_revs = [r for r in revisions if r.status != "completed"]
        revision_performance = RevisionPerformanceOut(
            total_scheduled=len(active_revs),
            total_revisions_completed=sum(int(r.revision_count or 0) for r in revisions),
            due_today=sum(1 for r in active_revs if r.next_revision_date == today),
            overdue=sum(
                1 for r in active_revs if r.next_revision_date is not None and r.next_revision_date < today
            ),
            upcoming=sum(
                1 for r in active_revs if r.next_revision_date is not None and r.next_revision_date > today
            ),
            topics_needing_revision=needs_revision_topics,
        )

        return AnalyticsSummaryOut(
            overall=overall,
            subject_completion=subject_completion,
            unit_completion=unit_completion,
            pending_distribution=pending_distribution,
            revision_performance=revision_performance,
        )

    async def get_weekly_activity(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        days: int = 14,
        today_override: date | None = None,
    ) -> list[DailyActivityPoint]:
        today = today_override or datetime.now(timezone.utc).date()
        start_date = today - timedelta(days=days - 1)
        start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc)

        sess_day = func.date(StudySession.completed_at)
        sess_stmt = (
            select(
                sess_day.label("day"),
                func.count(StudySession.id).label("cnt"),
                func.coalesce(
                    func.sum(
                        func.coalesce(
                            StudySession.actual_minutes,
                            StudySession.duration_minutes,
                            StudySession.planned_minutes,
                            0,
                        )
                    ),
                    0,
                ).label("mins"),
            )
            .where(
                StudySession.user_id == user_id,
                StudySession.status == "completed",
                StudySession.completed_at.is_not(None),
                StudySession.completed_at >= start_dt,
            )
            .group_by(sess_day)
        )
        sess_rows = (await session.execute(sess_stmt)).all()

        hist_day = func.date(TopicStatusHistory.changed_at)
        hist_stmt = (
            select(
                hist_day.label("day"),
                func.count(TopicStatusHistory.id).label("cnt"),
            )
            .where(
                TopicStatusHistory.user_id == user_id,
                TopicStatusHistory.new_status == "completed",
                TopicStatusHistory.changed_at >= start_dt,
            )
            .group_by(hist_day)
        )
        hist_rows = (await session.execute(hist_stmt)).all()

        minutes_by_day: dict[date, int] = defaultdict(int)
        sessions_by_day: dict[date, int] = defaultdict(int)
        for r in sess_rows:
            if isinstance(r, StudySession):
                if r.completed_at is None:
                    continue
                d = r.completed_at.date()
                mins = (
                    r.actual_minutes
                    if r.actual_minutes is not None
                    else (r.duration_minutes or r.planned_minutes or 0)
                )
                minutes_by_day[d] += int(mins)
                sessions_by_day[d] += 1
            else:
                d = date.fromisoformat(str(r.day))
                minutes_by_day[d] = int(r.mins or 0)
                sessions_by_day[d] = int(r.cnt or 0)

        topics_by_day: dict[date, int] = defaultdict(int)
        for r in hist_rows:
            if isinstance(r, TopicStatusHistory):
                topics_by_day[r.changed_at.date()] += 1
            else:
                d = date.fromisoformat(str(r.day))
                topics_by_day[d] = int(r.cnt or 0)

        series: list[DailyActivityPoint] = []
        for offset in range(days):
            d = start_date + timedelta(days=offset)
            series.append(
                DailyActivityPoint(
                    date=d.isoformat(),
                    study_minutes=minutes_by_day[d],
                    sessions_completed=sessions_by_day[d],
                    topics_completed=topics_by_day[d],
                )
            )
        return series

    async def get_completion_trend(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        days: int = 30,
        today_override: date | None = None,
    ) -> list[CompletionTrendPoint]:
        today = today_override or datetime.now(timezone.utc).date()
        start_date = today - timedelta(days=days - 1)

        stmt = (
            select(Topic.completed_at)
            .join(Subject, Topic.subject_id == Subject.id)
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Topic.status == "completed",
                Topic.completed_at.is_not(None),
                Subject.is_archived.is_(False),
            )
        )
        completed_dates = [
            dt.date() for dt in (await session.execute(stmt)).scalars().all() if dt is not None
        ]

        baseline = sum(1 for d in completed_dates if d < start_date)
        daily_counts: dict[date, int] = defaultdict(int)
        for d in completed_dates:
            if start_date <= d <= today:
                daily_counts[d] += 1

        cumulative = baseline
        series: list[CompletionTrendPoint] = []
        for offset in range(days):
            d = start_date + timedelta(days=offset)
            daily = daily_counts[d]
            cumulative += daily
            series.append(
                CompletionTrendPoint(
                    date=d.isoformat(),
                    daily_completed=daily,
                    cumulative_completed=cumulative,
                )
            )
        return series

    async def get_export_rows(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(
                Subject.name.label("subject_name"),
                SyllabusUnit.unit_number,
                SyllabusUnit.title.label("unit_name"),
                Chapter.title.label("chapter_name"),
                Topic.title.label("topic_title"),
                Topic.status,
                Topic.priority,
                Topic.difficulty,
                Topic.difficulty_rating,
                Topic.estimated_minutes,
                Topic.actual_minutes,
                Topic.completed_at,
            )
            .select_from(Topic)
            .join(Subject, Topic.subject_id == Subject.id)
            .join(SyllabusUnit, Topic.unit_id == SyllabusUnit.id)
            .outerjoin(Chapter, Topic.chapter_id == Chapter.id)
            .where(
                Topic.user_id == user_id,
                Topic.is_deleted.is_(False),
                Subject.user_id == user_id,
                Subject.is_archived.is_(False),
            )
            .order_by(
                Subject.name.asc(),
                SyllabusUnit.unit_number.asc(),
                Topic.display_order.asc(),
                Topic.order_index.asc(),
            )
        )
        rows = (await session.execute(stmt)).all()
        return [
            {
                "subject": r.subject_name,
                "unit": f"Unit {r.unit_number}: {r.unit_name}",
                "chapter": r.chapter_name or "",
                "topic": r.topic_title,
                "status": r.status,
                "priority": r.priority,
                "difficulty": (
                    str(r.difficulty_rating) if r.difficulty_rating is not None else r.difficulty
                ),
                "estimated_minutes": (
                    str(r.estimated_minutes) if r.estimated_minutes is not None else ""
                ),
                "actual_minutes": str(r.actual_minutes) if r.actual_minutes is not None else "",
                "completed_at": r.completed_at.isoformat() if r.completed_at else "",
            }
            for r in rows
        ]


analytics_service = AnalyticsService()
