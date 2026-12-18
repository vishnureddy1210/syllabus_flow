import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.all_models import (
    ExamDate,
    RevisionSchedule,
    StudyPlan,
    StudySession,
    Subject,
    Topic,
    User,
)
from app.schemas.planner import (
    ExamDateCreate,
    GeneratePlanRequest,
    StudySessionCompleteRequest,
)
from app.schemas.revision import RevisionCompleteRequest
from app.services.planner_service import planner_service
from app.services.revision_service import revision_service


def _scalar_res(val):
    r = MagicMock()
    r.scalar_one_or_none.return_value = val
    r.scalar_one.return_value = val
    return r


def _all_res(rows):
    r = MagicMock()
    r.all.return_value = rows
    scalars = MagicMock()
    scalars.all.return_value = rows
    r.scalars.return_value = scalars
    return r


def _one_or_none_res(row):
    r = MagicMock()
    r.one_or_none.return_value = row
    return r


# ---------------------------------------------------------------------------
# 1. Exam date CRUD & days_remaining calculation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_exam_date_create_and_days_remaining():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    exam_dt = now + timedelta(days=10)

    subj = Subject(id=subj_id, user_id=user_id, name="Databases")

    async def fake_refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        obj.created_at = now
        obj.updated_at = now

    session = AsyncMock()
    session.add = MagicMock()
    session.refresh = AsyncMock(side_effect=fake_refresh)
    session.execute.return_value = _scalar_res(subj)

    created = await planner_service.create_exam(
        session,
        user_id,
        ExamDateCreate(
            subject_id=subj_id,
            title="Midterm Exam",
            exam_date=exam_dt,
            exam_type="midterm",
        ),
    )

    assert created.subject_name == "Databases"
    assert created.title == "Midterm Exam"
    assert created.days_remaining == 10
    session.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 2. Weighted schedule generator prioritization & daily_hours_target
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_weighted_schedule_generator_prioritizes_near_exam_and_respects_daily_cap():
    user_id = uuid.uuid4()
    near_subj_id = uuid.uuid4()
    far_subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()

    today = datetime.now(timezone.utc).date()
    t_low_far = Topic(
        id=uuid.uuid4(),
        user_id=user_id,
        subject_id=far_subj_id,
        unit_id=unit_id,
        title="Far Low Priority",
        priority="low",
        difficulty_rating=2,
        estimated_minutes=60,
        status="not_started",
        display_order=0,
    )
    t_high_near = Topic(
        id=uuid.uuid4(),
        user_id=user_id,
        subject_id=near_subj_id,
        unit_id=unit_id,
        title="Near High Priority",
        priority="high",
        difficulty_rating=4,
        estimated_minutes=60,
        status="not_started",
        display_order=1,
    )

    near_exam = ExamDate(
        id=uuid.uuid4(),
        user_id=user_id,
        subject_id=near_subj_id,
        title="OS Midterm",
        exam_date=datetime.combine(today + timedelta(days=3), datetime.min.time(), tzinfo=timezone.utc),
        exam_type="midterm",
    )
    far_exam = ExamDate(
        id=uuid.uuid4(),
        user_id=user_id,
        subject_id=far_subj_id,
        title="Math Final",
        exam_date=datetime.combine(today + timedelta(days=30), datetime.min.time(), tzinfo=timezone.utc),
        exam_type="final",
    )

    async def fake_refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        now = datetime.now(timezone.utc)
        obj.created_at = now
        obj.updated_at = now

    session = AsyncMock()
    session.add = MagicMock()
    session.refresh = AsyncMock(side_effect=fake_refresh)
    session.execute.side_effect = [
        _all_res(
            [
                SimpleNamespace(Topic=t_low_far, subject_name="Math", unit_name="U1"),
                SimpleNamespace(Topic=t_high_near, subject_name="OS", unit_name="U1"),
            ]
        ),
        _all_res([near_exam, far_exam]),
    ]

    # 1.0 hour/day = 60 mins/day -> only 1 topic per day over 2 days
    res = await planner_service.generate_study_plan(
        session,
        user_id,
        GeneratePlanRequest(
            title="Exam Sprint",
            start_date=today,
            end_date=today + timedelta(days=1),
            daily_hours_target=1.0,
        ),
    )

    assert res.total_topics_scheduled == 2
    assert res.unscheduled_topics_count == 0
    assert res.sessions[0].topic_title == "Near High Priority"
    assert res.sessions[0].scheduled_date == today
    assert res.sessions[1].topic_title == "Far Low Priority"
    assert res.sessions[1].scheduled_date == today + timedelta(days=1)


# ---------------------------------------------------------------------------
# 3. Completing a session updates actual_minutes WITHOUT completing the topic
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_session_does_not_complete_topic():
    user_id = uuid.uuid4()
    session_id = uuid.uuid4()
    topic_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    study_sess = StudySession(
        id=session_id,
        user_id=user_id,
        topic_id=topic_id,
        scheduled_date=now.date(),
        planned_minutes=45,
        status="planned",
    )
    topic = Topic(
        id=topic_id,
        user_id=user_id,
        subject_id=uuid.uuid4(),
        unit_id=uuid.uuid4(),
        title="Virtual Memory",
        status="in_progress",
        actual_minutes=15,
    )

    session = AsyncMock()
    session.execute.side_effect = [
        _scalar_res(study_sess),
        _scalar_res(topic),
        _one_or_none_res(
            SimpleNamespace(
                StudySession=study_sess,
                topic_title=topic.title,
                topic_status=topic.status,
                subject_name="OS",
                unit_name="Memory",
            )
        ),
    ]

    out = await planner_service.complete_session(
        session, user_id, session_id, StudySessionCompleteRequest(actual_minutes=50)
    )

    assert out.status == "completed"
    assert out.actual_minutes == 50
    assert topic.actual_minutes == 65
    # CRITICAL RULE: topic status MUST remain unchanged (not auto-completed)
    assert topic.status == "in_progress"


# ---------------------------------------------------------------------------
# 4. Revision dashboard bucketing & complete_revision advancement
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_revision_dashboard_buckets_and_complete_advances_date():
    user_id = uuid.uuid4()
    today = date(2026, 12, 16)
    now = datetime.now(timezone.utc)

    rev_overdue = RevisionSchedule(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=uuid.uuid4(),
        next_revision_date=today - timedelta(days=2),
        frequency_days=7,
        revision_count=1,
        last_revised_at=now - timedelta(days=9),
        status="scheduled",
        created_at=now,
        updated_at=now,
    )
    rev_today = RevisionSchedule(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=uuid.uuid4(),
        next_revision_date=today,
        frequency_days=7,
        revision_count=0,
        last_revised_at=None,
        status="scheduled",
        created_at=now,
        updated_at=now,
    )
    rev_upcoming = RevisionSchedule(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=uuid.uuid4(),
        next_revision_date=today + timedelta(days=4),
        frequency_days=7,
        revision_count=2,
        last_revised_at=now - timedelta(days=3),
        status="scheduled",
        created_at=now,
        updated_at=now,
    )

    session = AsyncMock()
    session.execute.return_value = _all_res(
        [
            SimpleNamespace(RevisionSchedule=rev_overdue, topic_title="T1", subject_name="S1", unit_name="U1"),
            SimpleNamespace(RevisionSchedule=rev_today, topic_title="T2", subject_name="S1", unit_name="U1"),
            SimpleNamespace(RevisionSchedule=rev_upcoming, topic_title="T3", subject_name="S1", unit_name="U1"),
        ]
    )

    dash = await revision_service.get_revision_dashboard(session, user_id, today_override=today)
    assert len(dash.overdue) == 1
    assert dash.overdue[0].topic_title == "T1"
    assert len(dash.due_today) == 1
    assert dash.due_today[0].topic_title == "T2"
    assert len(dash.upcoming) == 1
    assert dash.upcoming[0].topic_title == "T3"
    assert len(dash.recently_revised) == 2

    # Test complete_revision increments revision_count and advances next_revision_date
    comp_session = AsyncMock()
    comp_session.execute.side_effect = [
        _scalar_res(rev_today),
        _one_or_none_res(
            SimpleNamespace(
                RevisionSchedule=rev_today,
                topic_title="T2",
                subject_name="S1",
                unit_name="U1",
            )
        ),
    ]
    completed_out = await revision_service.complete_revision(
        comp_session, user_id, rev_today.id, RevisionCompleteRequest(schedule_next=True)
    )
    assert completed_out.revision_count == 1
    assert completed_out.last_revised_at is not None
    assert completed_out.next_revision_date == datetime.now(timezone.utc).date() + timedelta(days=7)


# ---------------------------------------------------------------------------
# 5. Cross-user isolation returns 404
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cross_user_planner_and_revisions_return_404():
    user_b = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_user_b",
        email="b@example.com",
        full_name="User B",
        is_active=True,
    )
    foreign_id = uuid.uuid4()

    mock_db = AsyncMock()
    mock_db.execute.return_value = _scalar_res(None)

    async def override_user():
        return user_b

    async def override_db():
        yield mock_db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            exam_resp = await client.patch(f"/api/v1/exams/{foreign_id}", json={"title": "X"})
            plan_resp = await client.patch(f"/api/v1/plans/{foreign_id}", json={"title": "X"})
            sess_resp = await client.patch(
                f"/api/v1/sessions/{foreign_id}/complete", json={"actual_minutes": 30}
            )
            rev_resp = await client.patch(
                f"/api/v1/revisions/{foreign_id}/complete", json={"schedule_next": True}
            )

        assert exam_resp.status_code == 404
        assert plan_resp.status_code == 404
        assert sess_resp.status_code == 404
        assert rev_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
