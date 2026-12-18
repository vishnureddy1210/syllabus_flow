import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.ai.topic_assist import QuizQuestion, TopicAssistResponse
from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.all_models import Chapter, ExamDate, StudySession, Subject, SyllabusUnit, Topic, User
from app.services.planner_service import planner_service
from app.services.sharing_service import sharing_service


def _scalar_res(val):
    r = MagicMock()
    r.scalar_one_or_none.return_value = val
    return r


def _all_res(items):
    r = MagicMock()
    r.all.return_value = items
    scalars = MagicMock()
    scalars.all.return_value = items
    r.scalars.return_value = scalars
    return r


@pytest.mark.asyncio
async def test_ai_assist_cheatsheet_quiz_and_cross_user_404():
    user_a = User(id=uuid.uuid4(), clerk_user_id="clerk_a", email="a@example.com")
    topic_id = uuid.uuid4()

    row = MagicMock()
    row.topic_title = "Red-Black Trees"
    row.subject_name = "Algorithms"
    row.unit_name = "Balanced Search Trees"

    one_res = MagicMock()
    one_res.one_or_none.return_value = row

    mock_db = AsyncMock()
    mock_db.execute.return_value = one_res

    app.dependency_overrides[get_current_user] = lambda: user_a
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        with patch(
            "app.api.v1.topics.topic_assist_service.generate_assist",
            new=AsyncMock(
                side_effect=[
                    TopicAssistResponse(
                        topic_id=topic_id,
                        mode="cheatsheet",
                        cheatsheet_markdown="## Key Concepts\n- Self-balancing BST",
                    ),
                    TopicAssistResponse(
                        topic_id=topic_id,
                        mode="quiz",
                        questions=[
                            QuizQuestion(
                                question=f"Question {i + 1}?",
                                options=["A", "B", "C", "D"],
                                correct_index=0,
                                explanation="Because A.",
                            )
                            for i in range(5)
                        ],
                    ),
                ]
            ),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                r1 = await client.post(
                    f"/api/v1/topics/{topic_id}/ai-assist", json={"mode": "cheatsheet"}
                )
                assert r1.status_code == 200
                assert "Key Concepts" in r1.json()["cheatsheet_markdown"]

                r2 = await client.post(
                    f"/api/v1/topics/{topic_id}/ai-assist", json={"mode": "quiz"}
                )
                assert r2.status_code == 200
                assert len(r2.json()["questions"]) == 5

        # Cross-user 404
        not_found_res = MagicMock()
        not_found_res.one_or_none.return_value = None
        mock_db.execute.return_value = not_found_res

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r404 = await client.post(
                f"/api/v1/topics/{topic_id}/ai-assist", json={"mode": "cheatsheet"}
            )
            assert r404.status_code == 404
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_share_public_sanitization_clone_and_revoke():
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    now = datetime.now(timezone.utc)

    subj = Subject(
        id=uuid.uuid4(),
        user_id=user_a,
        code="CS301",
        name="Operating Systems",
        credits=Decimal("4.0"),
        is_archived=False,
        is_shared=False,
        share_token=None,
        created_at=now,
        updated_at=now,
    )
    unit = SyllabusUnit(
        id=uuid.uuid4(),
        user_id=user_a,
        subject_id=subj.id,
        unit_number=1,
        title="Process Management",
        created_at=now,
        updated_at=now,
    )
    chap = Chapter(
        id=uuid.uuid4(),
        user_id=user_a,
        subject_id=subj.id,
        unit_id=unit.id,
        chapter_number=1,
        title="Scheduling",
        created_at=now,
        updated_at=now,
    )
    parent_topic = Topic(
        id=uuid.uuid4(),
        user_id=user_a,
        subject_id=subj.id,
        unit_id=unit.id,
        chapter_id=chap.id,
        parent_topic_id=None,
        title="CPU Scheduling",
        item_type="topic",
        hierarchy_level=1,
        display_order=0,
        status="completed",
        actual_minutes=120,
        is_deleted=False,
        created_at=now,
        updated_at=now,
    )
    child_topic = Topic(
        id=uuid.uuid4(),
        user_id=user_a,
        subject_id=subj.id,
        unit_id=unit.id,
        chapter_id=chap.id,
        parent_topic_id=parent_topic.id,
        title="Round Robin",
        item_type="subtopic",
        hierarchy_level=2,
        display_order=0,
        status="needs_revision",
        actual_minutes=45,
        is_deleted=False,
        created_at=now,
        updated_at=now,
    )

    # 1. Create share link
    share_db = AsyncMock()
    share_db.execute.return_value = _scalar_res(subj)
    share_out = await sharing_service.create_share_link(share_db, user_a, subj.id)
    assert subj.is_shared is True
    assert share_out.share_path == f"/share/{share_out.share_token}"

    # 2. Public read-only sanitized response (zero personal fields)
    pub_db = AsyncMock()
    pub_db.execute.side_effect = [
        _scalar_res(subj),
        _all_res([unit]),
        _all_res([chap]),
        _all_res([parent_topic, child_topic]),
    ]
    pub_out = await sharing_service.get_shared_syllabus(pub_db, share_out.share_token)
    dumped = pub_out.model_dump()
    assert dumped["name"] == "Operating Systems"
    topic_dict = dumped["units"][0]["chapters"][0]["topics"][0]
    assert "status" not in topic_dict
    assert "actual_minutes" not in topic_dict
    assert "user_id" not in topic_dict
    assert topic_dict["children"][0]["title"] == "Round Robin"

    # 3. 1-click clone into User B with fresh not_started statuses
    clone_db = AsyncMock()
    clone_db.add = MagicMock()
    clone_db.execute.side_effect = [
        _scalar_res(subj),
        _all_res([unit]),
        _all_res([chap]),
        _all_res([parent_topic, child_topic]),
    ]
    clone_out = await sharing_service.clone_shared_syllabus(
        clone_db, user_b, share_out.share_token
    )
    assert clone_out.name == "Operating Systems"
    added_objs = [call.args[0] for call in clone_db.add.call_args_list]
    cloned_topics = [o for o in added_objs if isinstance(o, Topic)]
    assert len(cloned_topics) == 2
    assert all(t.user_id == user_b for t in cloned_topics)
    assert all(t.status == "not_started" for t in cloned_topics)
    assert all(t.actual_minutes == 0 for t in cloned_topics)

    # 4. Revoke share link -> subsequent public fetch raises 404
    rev_db = AsyncMock()
    rev_db.execute.return_value = _scalar_res(subj)
    await sharing_service.revoke_share_link(rev_db, user_a, subj.id)
    assert subj.is_shared is False
    assert subj.share_token is None

    pub_404_db = AsyncMock()
    pub_404_db.execute.return_value = _scalar_res(None)
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await sharing_service.get_shared_syllabus(pub_404_db, share_out.share_token)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_catch_up_rescheduler_and_ics_export():
    user_id = uuid.uuid4()
    today = date(2026, 12, 18)
    subj_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    overdue_sess = StudySession(
        id=uuid.uuid4(),
        user_id=user_id,
        topic_id=uuid.uuid4(),
        title="Revise Graphs",
        scheduled_date=today - timedelta(days=2),
        planned_minutes=60,
        status="planned",
        created_at=now,
        updated_at=now,
    )
    overdue_row = MagicMock()
    overdue_row.StudySession = overdue_sess
    overdue_row.subject_id = subj_id
    overdue_row.topic_title = "Graph Traversal"
    overdue_row.topic_status = "not_started"
    overdue_row.subject_name = "Algorithms"
    overdue_row.unit_name = "Unit 4"

    catch_db = AsyncMock()
    catch_db.execute.side_effect = [
        _all_res([overdue_row]),
        _all_res([]),  # exams
        _all_res([]),  # future planned sessions
    ]
    res = await planner_service.catch_up_overdue_sessions(
        catch_db, user_id, default_daily_hours=2.0, today_override=today
    )
    assert res.rescheduled_count == 1
    assert overdue_sess.scheduled_date >= today

    # ICS export
    exam = ExamDate(
        id=uuid.uuid4(),
        user_id=user_id,
        subject_id=subj_id,
        title="Midterm Exam",
        exam_date=datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc),
        exam_type="midterm",
    )
    exam_row = MagicMock()
    exam_row.ExamDate = exam
    exam_row.subject_name = "Algorithms"

    sess_row = MagicMock()
    sess_row.StudySession = overdue_sess
    sess_row.topic_title = "Graph Traversal"
    sess_row.subject_name = "Algorithms"

    ics_db = AsyncMock()
    ics_db.execute.side_effect = [_all_res([exam_row]), _all_res([sess_row])]
    ics_text = await planner_service.export_planner_ics(ics_db, user_id, today_override=today)
    assert "BEGIN:VCALENDAR" in ics_text
    assert "BEGIN:VEVENT" in ics_text
    assert "Exam: Midterm Exam (Algorithms)" in ics_text
    assert "Study: Graph Traversal - Algorithms (60m)" in ics_text
    assert "END:VCALENDAR" in ics_text
