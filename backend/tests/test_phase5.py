import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.all_models import (
    Subject,
    SyllabusUnit,
    Topic,
    TopicNote,
    TopicStatusHistory,
    User,
)
from app.schemas.progress import (
    TopicNoteUpsert,
    TopicStatusUpdate,
    TopicTrackingUpdate,
)
from app.services.progress_service import progress_service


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


def _one_res(row):
    r = MagicMock()
    r.one.return_value = row
    return r


# ---------------------------------------------------------------------------
# 1. Marking topic completed updates completed_at, logs history, increases %
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mark_topic_completed_sets_timestamps_history_and_percentages():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    topic_id = uuid.uuid4()

    topic = Topic(
        id=topic_id,
        user_id=user_id,
        subject_id=subj_id,
        unit_id=unit_id,
        title="Binary Search",
        status="not_started",
        started_at=None,
        completed_at=None,
    )
    subject = Subject(id=subj_id, user_id=user_id, name="Algorithms", is_archived=False)
    unit = SyllabusUnit(id=unit_id, user_id=user_id, subject_id=subj_id, unit_number=1, title="Searching")

    session = AsyncMock()
    session.add = MagicMock()
    session.execute.side_effect = [
        _scalar_res(topic),  # _get_owned_topic_or_404
        # list_unit_progress:
        _scalar_res(subject),
        _all_res([unit]),
        _all_res([SimpleNamespace(unit_id=unit_id, total=2, completed=1)]),
        # list_subject_progress:
        _all_res([subject]),
        _all_res([SimpleNamespace(subject_id=subj_id, cnt=1)]),
        _all_res([SimpleNamespace(subject_id=subj_id, total=2, completed=1, in_progress=0, needs_revision=0)]),
        # get_overview:
        _scalar_res(1),  # total_subjects
        _scalar_res(1),  # total_units
        _one_res(SimpleNamespace(total=2, completed=1, in_progress=0, not_started=1, needs_revision=0)),
        _all_res([]),     # recently_completed
        _all_res([]),     # needs_revision_list
    ]

    res = await progress_service.update_topic_status(
        session, user_id, topic_id, TopicStatusUpdate(status="completed")
    )

    assert res.status == "completed"
    assert res.started_at is not None
    assert res.completed_at is not None
    assert res.unit_progress.completed_topics == 1
    assert res.unit_progress.remaining_topics == 1
    assert res.unit_progress.completion_percentage == 50.0
    assert res.subject_progress.completion_percentage == 50.0
    assert res.overall_progress.completion_percentage == 50.0

    added_history = session.add.call_args[0][0]
    assert isinstance(added_history, TopicStatusHistory)
    assert added_history.old_status == "not_started"
    assert added_history.new_status == "completed"


# ---------------------------------------------------------------------------
# 2. Changing completed -> needs_revision clears completed_at & drops %
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reopen_completed_to_needs_revision_clears_completed_at_and_reduces_pct():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    topic_id = uuid.uuid4()

    now = datetime.now(timezone.utc)
    topic = Topic(
        id=topic_id,
        user_id=user_id,
        subject_id=subj_id,
        unit_id=unit_id,
        title="Dynamic Programming",
        status="completed",
        started_at=now,
        completed_at=now,
    )
    subject = Subject(id=subj_id, user_id=user_id, name="Algorithms", is_archived=False)
    unit = SyllabusUnit(id=unit_id, user_id=user_id, subject_id=subj_id, unit_number=1, title="DP")

    session = AsyncMock()
    session.add = MagicMock()
    session.execute.side_effect = [
        _scalar_res(topic),
        # list_unit_progress: 0 completed out of 2
        _scalar_res(subject),
        _all_res([unit]),
        _all_res([SimpleNamespace(unit_id=unit_id, total=2, completed=0)]),
        # list_subject_progress:
        _all_res([subject]),
        _all_res([SimpleNamespace(subject_id=subj_id, cnt=1)]),
        _all_res([SimpleNamespace(subject_id=subj_id, total=2, completed=0, in_progress=0, needs_revision=1)]),
        # get_overview:
        _scalar_res(1),
        _scalar_res(1),
        _one_res(SimpleNamespace(total=2, completed=0, in_progress=0, not_started=1, needs_revision=1)),
        _all_res([]),
        _all_res([]),
    ]

    res = await progress_service.update_topic_status(
        session, user_id, topic_id, TopicStatusUpdate(status="needs_revision")
    )

    assert res.status == "needs_revision"
    assert res.completed_at is None
    assert res.unit_progress.completed_topics == 0
    assert res.unit_progress.completion_percentage == 0.0
    assert res.subject_progress.needs_revision_topics == 1
    assert res.overall_progress.completed_topics == 0
    assert res.overall_progress.completion_percentage == 0.0


# ---------------------------------------------------------------------------
# 3. Tracking metadata & topic notes upsert/get
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_tracking_and_upsert_notes():
    user_id = uuid.uuid4()
    topic_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    topic = Topic(
        id=topic_id,
        user_id=user_id,
        subject_id=uuid.uuid4(),
        unit_id=uuid.uuid4(),
        title="Dijkstra",
        priority="medium",
        difficulty="medium",
        updated_at=now,
    )

    session = AsyncMock()
    session.execute.return_value = _scalar_res(topic)

    tracking = await progress_service.update_topic_tracking(
        session,
        user_id,
        topic_id,
        TopicTrackingUpdate(priority="high", difficulty=5, estimated_minutes=90, actual_minutes=60),
    )
    assert tracking.priority == "high"
    assert tracking.difficulty == "hard"
    assert tracking.difficulty_rating == 5
    assert tracking.estimated_minutes == 90
    assert tracking.actual_minutes == 60

    # Upsert note (create new)
    existing_note = TopicNote(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=topic_id,
        title="Key formula",
        content="Use min-heap for O((V+E) log V)",
        created_at=now,
        updated_at=now,
    )
    note_session = AsyncMock()
    note_session.add = MagicMock()
    note_session.execute.side_effect = [
        _scalar_res(topic),
        _scalar_res(existing_note),
    ]

    upserted = await progress_service.upsert_topic_note(
        note_session,
        user_id,
        topic_id,
        TopicNoteUpsert(content="Updated: min-heap Dijkstra notes"),
    )
    assert upserted.content == "Updated: min-heap Dijkstra notes"
    note_session.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 4. Global search matching, filtering, and sorting
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_global_search_filters_and_sorting():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    row = SimpleNamespace(
        id=uuid.uuid4(),
        title="Red-Black Trees",
        original_numbering="2.3",
        item_type="topic",
        status="needs_revision",
        priority="high",
        difficulty="hard",
        difficulty_rating=4,
        estimated_minutes=60,
        actual_minutes=30,
        subject_id=subj_id,
        subject_name="Data Structures",
        unit_id=unit_id,
        unit_name="Balanced Trees",
        chapter_id=None,
        chapter_name=None,
        note_content="Remember rotation invariants",
        source_page=4,
        updated_at=now,
    )

    session = AsyncMock()
    session.execute.side_effect = [
        _scalar_res(1),
        _all_res([row]),
    ]

    result = await progress_service.search_topics(
        session=session,
        user_id=user_id,
        q="rotation",
        status_filter="needs_revision",
        priority="high",
        sort="priority",
        limit=25,
        offset=0,
    )

    assert result.total == 1
    assert len(result.items) == 1
    assert result.items[0].title == "Red-Black Trees"
    assert result.items[0].note_snippet == "Remember rotation invariants"

    # Verify ILIKE and status/priority filters were included in the PostgreSQL SQL
    count_sql = str(session.execute.call_args_list[0][0][0].compile(dialect=postgresql.dialect()))
    assert "ILIKE" in count_sql.upper()
    assert "topics.status" in count_sql
    assert "topics.priority" in count_sql


# ---------------------------------------------------------------------------
# 5. Cross-user isolation returns 404
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cross_user_progress_and_tracking_return_404():
    user_b = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_user_b",
        email="b@example.com",
        full_name="User B",
        is_active=True,
    )
    foreign_topic_id = uuid.uuid4()
    foreign_subject_id = uuid.uuid4()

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
            status_resp = await client.patch(
                f"/api/v1/topics/{foreign_topic_id}/status",
                json={"status": "completed"},
            )
            notes_get_resp = await client.get(f"/api/v1/topics/{foreign_topic_id}/notes")
            notes_put_resp = await client.put(
                f"/api/v1/topics/{foreign_topic_id}/notes",
                json={"content": "stolen"},
            )
            hist_resp = await client.get(f"/api/v1/topics/{foreign_topic_id}/history")
            units_resp = await client.get(f"/api/v1/progress/units/{foreign_subject_id}")

        assert status_resp.status_code == 404
        assert notes_get_resp.status_code == 404
        assert notes_put_resp.status_code == 404
        assert hist_resp.status_code == 404
        assert units_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
