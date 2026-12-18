import uuid
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.all_models import RevisionSchedule, StudySession, Topic, User
from app.schemas.planner import FocusSessionLogRequest
from app.schemas.revision import RevisionCompleteRequest
from app.services.planner_service import planner_service
from app.services.revision_service import revision_service


def _scalar_res(val):
    r = MagicMock()
    r.scalar_one_or_none.return_value = val
    return r


def _one_res(row):
    r = MagicMock()
    r.one_or_none.return_value = row
    return r


def _make_rev(
    user_id: uuid.UUID,
    topic_id: uuid.UUID,
    revision_count: int = 0,
    interval_days: int = 1,
    ease_factor: float = 2.5,
) -> RevisionSchedule:
    now = datetime.now(timezone.utc)
    return RevisionSchedule(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=topic_id,
        next_revision_date=date.today(),
        frequency_days=7,
        interval_days=interval_days,
        ease_factor=ease_factor,
        revision_count=revision_count,
        status="scheduled",
        created_at=now,
        updated_at=now,
    )


def _mock_rev_row(rev: RevisionSchedule):
    row = MagicMock()
    row.RevisionSchedule = rev
    row.topic_title = "Dynamic Programming"
    row.subject_name = "Algorithms"
    row.unit_name = "Unit 3"
    return row


@pytest.mark.asyncio
async def test_sm2_ratings_adjust_interval_and_ease_factor():
    user_id = uuid.uuid4()
    topic_id = uuid.uuid4()

    # 1. First review with "hard" -> 2 days, ease_factor 2.5 - 0.15 = 2.35
    rev_hard = _make_rev(user_id, topic_id, revision_count=0, interval_days=1, ease_factor=2.5)
    sess_hard = AsyncMock()
    sess_hard.execute.side_effect = [_scalar_res(rev_hard), _one_res(_mock_rev_row(rev_hard))]
    out_hard = await revision_service.complete_revision(
        sess_hard,
        user_id,
        rev_hard.id,
        RevisionCompleteRequest(schedule_next=True, rating="hard"),
    )
    assert out_hard.interval_days == 2
    assert out_hard.ease_factor == 2.35
    assert out_hard.revision_count == 1

    # 2. Second review with "good" (revision_count == 1) -> 7 days, ease unchanged
    rev_good = _make_rev(user_id, topic_id, revision_count=1, interval_days=3, ease_factor=2.5)
    sess_good = AsyncMock()
    sess_good.execute.side_effect = [_scalar_res(rev_good), _one_res(_mock_rev_row(rev_good))]
    out_good = await revision_service.complete_revision(
        sess_good,
        user_id,
        rev_good.id,
        RevisionCompleteRequest(schedule_next=True, rating="good"),
    )
    assert out_good.interval_days == 7
    assert out_good.ease_factor == 2.5
    assert out_good.revision_count == 2

    # 3. Subsequent review with "easy" -> round(10 * 2.5 * 1.3) = 32 or 33, ease = 2.65
    rev_easy = _make_rev(user_id, topic_id, revision_count=2, interval_days=10, ease_factor=2.5)
    sess_easy = AsyncMock()
    sess_easy.execute.side_effect = [_scalar_res(rev_easy), _one_res(_mock_rev_row(rev_easy))]
    out_easy = await revision_service.complete_revision(
        sess_easy,
        user_id,
        rev_easy.id,
        RevisionCompleteRequest(schedule_next=True, rating="easy"),
    )
    assert out_easy.interval_days == round(10 * 2.5 * 1.3)
    assert out_easy.ease_factor == 2.65
    assert out_easy.revision_count == 3


@pytest.mark.asyncio
async def test_log_focus_session_increments_actual_minutes_without_completing_topic():
    user_id = uuid.uuid4()
    topic_id = uuid.uuid4()
    topic = Topic(
        id=topic_id,
        user_id=user_id,
        subject_id=uuid.uuid4(),
        unit_id=uuid.uuid4(),
        title="Dijkstra Algorithm",
        status="in_progress",
        actual_minutes=15,
        is_deleted=False,
    )

    session = AsyncMock()
    session.add = MagicMock()

    async def fake_refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()

    session.refresh.side_effect = fake_refresh

    row = MagicMock()
    row.StudySession = StudySession(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=topic_id,
        title="Focus: Dijkstra Algorithm",
        scheduled_date=date.today(),
        planned_minutes=25,
        actual_minutes=25,
        status="completed",
    )
    row.topic_title = topic.title
    row.topic_status = topic.status
    row.subject_name = "Algorithms"
    row.unit_name = "Graph Theory"

    session.execute.side_effect = [_scalar_res(topic), _one_res(row)]

    out = await planner_service.log_focus_session(
        session,
        user_id,
        FocusSessionLogRequest(topic_id=topic_id, duration_minutes=25, notes="Pomodoro"),
    )

    assert topic.actual_minutes == 40
    assert topic.status == "in_progress"
    assert out.status == "completed"
    assert out.actual_minutes == 25


@pytest.mark.asyncio
async def test_log_focus_endpoint_cross_user_returns_404():
    user_b = User(id=uuid.uuid4(), clerk_user_id="clerk_b", email="b@example.com")
    mock_db = AsyncMock()
    mock_db.execute.return_value = _scalar_res(None)

    app.dependency_overrides[get_current_user] = lambda: user_b
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/sessions/log-focus",
                json={"topic_id": str(uuid.uuid4()), "duration_minutes": 25},
            )
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
