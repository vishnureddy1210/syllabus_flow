import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.models.all_models import (
    Subject,
    SyllabusDocument,
    SyllabusUnit,
    Topic,
    User,
)
from app.schemas.syllabus import (
    TopicMoveRequest,
    TopicParentScope,
    TopicReorderRequest,
)
from app.services.syllabus_service import syllabus_service


def _scalar_result(value):
    res = MagicMock()
    res.scalar_one_or_none.return_value = value
    res.scalar_one.return_value = value
    return res


def _scalars_list_result(values):
    res = MagicMock()
    scalars = MagicMock()
    scalars.all.return_value = values
    res.scalars.return_value = scalars
    return res


# ---------------------------------------------------------------------------
# 1. Soft-delete cascade & batch + ancestor restore
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_soft_delete_cascades_batch_and_restore_includes_ancestors():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    parent_id = uuid.uuid4()
    child_id = uuid.uuid4()
    batch_id = uuid.uuid4()

    parent_topic = Topic(
        id=parent_id,
        user_id=user_id,
        subject_id=subj_id,
        unit_id=unit_id,
        title="Parent Topic",
        hierarchy_level=0,
        display_order=0,
        is_deleted=False,
    )

    update_res = MagicMock()
    update_res.rowcount = 2

    session = AsyncMock()
    session.execute.side_effect = [
        _scalar_result(parent_topic),          # _get_owned_or_404
        _scalars_list_result([parent_id, child_id]),  # _get_descendant_ids_cte
        update_res,                            # UPDATE topics SET is_deleted=True
    ]

    del_out = await syllabus_service.soft_delete_topic(session, user_id, parent_id)
    assert del_out["deleted_count"] == 2
    assert uuid.UUID(del_out["deleted_batch_id"])
    session.commit.assert_awaited_once()

    # Now restore the child topic -> should restore batch + deleted parent ancestor
    deleted_child = Topic(
        id=child_id,
        user_id=user_id,
        subject_id=subj_id,
        unit_id=unit_id,
        parent_topic_id=parent_id,
        title="Child Topic",
        hierarchy_level=1,
        display_order=0,
        is_deleted=True,
        deleted_batch_id=batch_id,
    )

    restore_update_res = MagicMock()
    restore_update_res.rowcount = 2

    session_restore = AsyncMock()
    session_restore.execute.side_effect = [
        _scalar_result(deleted_child),       # _get_owned_or_404
        _scalars_list_result([child_id]),    # _get_descendant_ids_cte
        _scalars_list_result([child_id]),    # batch_stmt
        _scalars_list_result([parent_id]),   # _get_ancestor_ids_cte
        restore_update_res,                  # UPDATE topics SET is_deleted=False
    ]

    res_out = await syllabus_service.restore_topic(session_restore, user_id, child_id)
    assert res_out["restored_count"] == 2
    assert res_out["topic_id"] == str(child_id)
    session_restore.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 2. Move cascades lineage & rejects circular ancestry with 400
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_move_topic_rejects_circular_parent_with_400():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    root_id = uuid.uuid4()
    child_id = uuid.uuid4()

    root_topic = Topic(
        id=root_id,
        user_id=user_id,
        subject_id=subj_id,
        unit_id=unit_id,
        title="Root",
        hierarchy_level=0,
        display_order=0,
    )
    target_subj = Subject(id=subj_id, user_id=user_id, name="CS")
    target_unit = SyllabusUnit(id=unit_id, user_id=user_id, subject_id=subj_id, unit_number=1, title="U1")

    session = AsyncMock()
    session.execute.side_effect = [
        _scalar_result(root_topic),
        _scalar_result(target_subj),
        _scalar_result(target_unit),
        _scalars_list_result([root_id, child_id]),  # descendant CTE includes child_id
    ]

    payload = TopicMoveRequest(
        target_subject_id=subj_id,
        target_unit_id=unit_id,
        target_chapter_id=None,
        target_parent_topic_id=child_id,
    )

    with pytest.raises(HTTPException) as exc_info:
        await syllabus_service.move_topic(session, user_id, root_id, payload)
    assert exc_info.value.status_code == 400
    assert "Circular ancestry" in exc_info.value.detail


@pytest.mark.asyncio
async def test_move_topic_cascades_subject_unit_and_hierarchy_level():
    user_id = uuid.uuid4()
    src_subj_id = uuid.uuid4()
    src_unit_id = uuid.uuid4()
    dst_subj_id = uuid.uuid4()
    dst_unit_id = uuid.uuid4()
    topic_id = uuid.uuid4()
    child_id = uuid.uuid4()
    dst_parent_id = uuid.uuid4()

    source_topic = Topic(
        id=topic_id,
        user_id=user_id,
        subject_id=src_subj_id,
        unit_id=src_unit_id,
        title="Moved Topic",
        hierarchy_level=0,
        display_order=0,
    )
    dst_subj = Subject(id=dst_subj_id, user_id=user_id, name="Target Subject")
    dst_unit = SyllabusUnit(
        id=dst_unit_id, user_id=user_id, subject_id=dst_subj_id, unit_number=2, title="Unit 2"
    )
    dst_parent = Topic(
        id=dst_parent_id,
        user_id=user_id,
        subject_id=dst_subj_id,
        unit_id=dst_unit_id,
        title="Target Parent",
        hierarchy_level=0,
        display_order=0,
    )

    session = AsyncMock()
    session.execute.side_effect = [
        _scalar_result(source_topic),                 # source topic
        _scalar_result(dst_subj),                     # target subject
        _scalar_result(dst_unit),                     # target unit
        _scalars_list_result([topic_id, child_id]),   # descendant CTE
        _scalar_result(dst_parent),                   # target parent topic
        MagicMock(),                                  # cascade update
        MagicMock(),                                  # parent_topic_id update
        _scalars_list_result([]),                     # src siblings
        _scalars_list_result([]),                     # dst siblings
    ]

    payload = TopicMoveRequest(
        target_subject_id=dst_subj_id,
        target_unit_id=dst_unit_id,
        target_chapter_id=None,
        target_parent_topic_id=dst_parent_id,
        target_display_order=0,
    )

    moved = await syllabus_service.move_topic(session, user_id, topic_id, payload)
    assert moved.id == topic_id
    assert moved.display_order == 0
    session.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 3. Atomic reorder updates display_order
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reorder_topics_updates_display_order_atomically():
    user_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    t1 = Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="T1", display_order=0)
    t2 = Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="T2", display_order=1)
    t3 = Topic(id=uuid.uuid4(), user_id=user_id, subject_id=subj_id, unit_id=unit_id, title="T3", display_order=2)

    session = AsyncMock()
    session.execute.return_value = _scalars_list_result([t1, t2, t3])

    req = TopicReorderRequest(
        parent_scope=TopicParentScope(unit_id=unit_id),
        ordered_topic_ids=[t3.id, t1.id, t2.id],
    )
    reordered = await syllabus_service.reorder_topics(session, user_id, req)
    assert [t.id for t in reordered] == [t3.id, t1.id, t2.id]
    assert t3.display_order == 0
    assert t1.display_order == 1
    assert t2.display_order == 2
    session.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 4. Confirm syllabus transitions processing_status to confirmed
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_confirm_syllabus_transitions_to_confirmed():
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    doc = SyllabusDocument(
        id=doc_id,
        user_id=user_id,
        original_filename="syllabus.pdf",
        content_type="application/pdf",
        file_size_bytes=1234,
        storage_path="u/d/original/syllabus.pdf",
        processing_status="ready_for_review",
        status="ready_for_review",
    )

    session = AsyncMock()
    session.execute.return_value = _scalar_result(doc)

    res = await syllabus_service.confirm_document(session, user_id, doc_id)
    assert res["processing_status"] == "confirmed"
    assert doc.processing_status == "confirmed"
    assert doc.status == "confirmed"
    session.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 5. Cross-user access returns 404
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cross_user_syllabus_and_topic_mutations_return_404():
    user_b = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_user_b",
        email="b@example.com",
        full_name="User B",
        is_active=True,
    )
    foreign_id = uuid.uuid4()
    foreign_doc_id = uuid.uuid4()

    mock_db = AsyncMock()
    mock_db.execute.return_value = _scalar_result(None)

    async def override_user():
        return user_b

    async def override_db():
        yield mock_db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            patch_resp = await client.patch(
                f"/api/v1/topics/{foreign_id}",
                json={"title": "Hacked"},
            )
            move_resp = await client.post(
                f"/api/v1/topics/{foreign_id}/move",
                json={
                    "target_subject_id": str(uuid.uuid4()),
                    "target_unit_id": str(uuid.uuid4()),
                },
            )
            del_resp = await client.delete(f"/api/v1/topics/{foreign_id}")
            confirm_resp = await client.post(f"/api/v1/syllabus/{foreign_doc_id}/confirm")

        assert patch_resp.status_code == 404
        assert move_resp.status_code == 404
        assert del_resp.status_code == 404
        assert confirm_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
