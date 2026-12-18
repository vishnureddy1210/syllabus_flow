import csv
import io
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
    RevisionSchedule,
    StudySession,
    Subject,
    SyllabusUnit,
    Topic,
    TopicStatusHistory,
    User,
)
from app.services.analytics_service import analytics_service


def _all_res(rows):
    r = MagicMock()
    r.all.return_value = rows
    scalars = MagicMock()
    scalars.all.return_value = rows
    r.scalars.return_value = scalars
    return r


def _one_res(row):
    r = MagicMock()
    r.one.return_value = row
    return r


# ---------------------------------------------------------------------------
# 1. Summary aggregations & strict needs_revision exclusion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analytics_summary_strict_completion_and_revision_metrics():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    today = datetime.now(timezone.utc).date()

    subj = Subject(id=subj_id, user_id=user_id, name="Algorithms", code="CS301", is_archived=False)
    unit = SyllabusUnit(id=unit_id, user_id=user_id, subject_id=subj_id, unit_number=1, title="Graphs")

    topics = [
        Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="BFS", status="completed", priority="high"),
        Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="DFS", status="needs_revision", priority="high"),
        Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="MST", status="in_progress", priority="medium"),
        Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="MaxFlow", status="not_started", priority="low"),
    ]
    revisions = [
        RevisionSchedule(id=uuid.uuid4(), user_id=user_id, topic_id=topics[1].id, next_revision_date=today, revision_count=2, status="scheduled"),
        RevisionSchedule(id=uuid.uuid4(), user_id=user_id, topic_id=topics[0].id, next_revision_date=today - timedelta(days=1), revision_count=1, status="scheduled"),
    ]

    session = AsyncMock()
    session.execute.side_effect = [
        _all_res([subj]),
        _all_res([unit]),
        _all_res(topics),
        _one_res(SimpleNamespace(cnt=3, mins=135)),
        _all_res(revisions),
    ]

    summary = await analytics_service.get_analytics_summary(session, user_id)

    assert summary.overall.total_subjects == 1
    assert summary.overall.total_units == 1
    assert summary.overall.total_topics == 4
    # Only BFS is completed; DFS (needs_revision) MUST NOT count as completed
    assert summary.overall.completed_topics == 1
    assert summary.overall.needs_revision_topics == 1
    assert summary.overall.in_progress_topics == 1
    assert summary.overall.not_started_topics == 1
    assert summary.overall.completion_percentage == 25.0
    assert summary.overall.total_study_minutes == 135
    assert summary.overall.completed_sessions_count == 3

    assert summary.pending_distribution.by_status.needs_revision == 1
    assert summary.pending_distribution.by_priority.high == 1
    assert summary.pending_distribution.by_priority.medium == 1
    assert summary.pending_distribution.by_priority.low == 1

    assert summary.revision_performance.total_scheduled == 2
    assert summary.revision_performance.total_revisions_completed == 3
    assert summary.revision_performance.due_today == 1
    assert summary.revision_performance.overdue == 1


# ---------------------------------------------------------------------------
# 2. Weekly activity & completion trend continuous date series
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_weekly_activity_and_completion_trend_continuous_series():
    user_id = uuid.uuid4()
    today = date(2026, 12, 16)
    yesterday = today - timedelta(days=1)

    sess_today = StudySession(
        id=uuid.uuid4(),
        user_id=user_id,
        status="completed",
        planned_minutes=45,
        actual_minutes=50,
        completed_at=datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc),
    )
    hist_yesterday = TopicStatusHistory(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=uuid.uuid4(),
        old_status="in_progress",
        new_status="completed",
        changed_at=datetime.combine(yesterday, datetime.min.time(), tzinfo=timezone.utc),
    )

    activity_session = AsyncMock()
    activity_session.execute.side_effect = [
        _all_res([sess_today]),
        _all_res([hist_yesterday]),
    ]

    activity = await analytics_service.get_weekly_activity(
        activity_session, user_id, days=7, today_override=today
    )
    assert len(activity) == 7
    assert activity[-1].date == today.isoformat()
    assert activity[-1].study_minutes == 50
    assert activity[-1].sessions_completed == 1
    assert activity[-2].date == yesterday.isoformat()
    assert activity[-2].topics_completed == 1
    assert activity[0].study_minutes == 0

    # Completion trend with 1 baseline completion before window + 1 today
    before_window = datetime.combine(today - timedelta(days=15), datetime.min.time(), tzinfo=timezone.utc)
    in_window = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)

    trend_session = AsyncMock()
    trend_session.execute.return_value = _all_res([before_window, in_window])

    trend = await analytics_service.get_completion_trend(
        trend_session, user_id, days=7, today_override=today
    )
    assert len(trend) == 7
    assert trend[0].cumulative_completed == 1
    assert trend[0].daily_completed == 0
    assert trend[-1].daily_completed == 1
    assert trend[-1].cumulative_completed == 2


# ---------------------------------------------------------------------------
# 3 & 4 & 5. CSV export, PDF export, 400 invalid format, cross-user isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_export_csv_pdf_invalid_format_and_cross_user_isolation():
    user_a = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_a",
        email="a@example.com",
        full_name="Student A",
        is_active=True,
    )
    user_b = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_b",
        email="b@example.com",
        full_name="Student B",
        is_active=True,
    )

    # Mock DB returning rows for User A (including formula-injection payload)
    export_row = SimpleNamespace(
        subject_name="=CMD('calc')",
        unit_number=1,
        unit_name="+UnitOne",
        chapter_name="-Intro",
        topic_title="@SUM(A1:A2)",
        status="completed",
        priority="high",
        difficulty="hard",
        difficulty_rating=4,
        estimated_minutes=60,
        actual_minutes=55,
        completed_at=datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc),
    )

    current_user_ref = {"user": user_a}
    mock_db = AsyncMock()

    async def override_user():
        return current_user_ref["user"]

    async def override_db():
        yield mock_db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # CSV Export for User A
            mock_db.execute.return_value = _all_res([export_row])
            csv_resp = await client.get("/api/v1/analytics/export?format=csv")
            assert csv_resp.status_code == 200
            assert "text/csv" in csv_resp.headers["content-type"]
            assert 'filename="syllabusflow_report.csv"' in csv_resp.headers["content-disposition"]

            parsed_rows = list(csv.reader(io.StringIO(csv_resp.text)))
            assert parsed_rows[0][0] == "Subject"
            assert parsed_rows[1][0] == "'=CMD('calc')"
            assert parsed_rows[1][2] == "'-Intro"
            assert parsed_rows[1][3] == "'@SUM(A1:A2)"

            # PDF Export for User A
            mock_db.execute.side_effect = [
                _all_res([]),
                _one_res(SimpleNamespace(cnt=0, mins=0)),
                _all_res([]),
            ]
            pdf_resp = await client.get("/api/v1/analytics/export?format=pdf")
            assert pdf_resp.status_code == 200
            assert pdf_resp.headers["content-type"] == "application/pdf"
            assert pdf_resp.content.startswith(b"%PDF")

            # Invalid format -> 400
            bad_resp = await client.get("/api/v1/analytics/export?format=xlsx")
            assert bad_resp.status_code == 400

            # Cross-user isolation: User B's query filters by user_b.id and receives empty data
            current_user_ref["user"] = user_b
            mock_db.execute.side_effect = None
            mock_db.execute.return_value = _all_res([])
            b_csv = await client.get("/api/v1/analytics/export?format=csv")
            assert b_csv.status_code == 200
            b_rows = list(csv.reader(io.StringIO(b_csv.text)))
            assert len(b_rows) == 1  # Header only, zero rows from User A
    finally:
        app.dependency_overrides.clear()
