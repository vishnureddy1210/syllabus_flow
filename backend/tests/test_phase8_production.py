import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.ai.pipeline import build_page_chunks, stage_reconciled_draft
from app.api.deps import get_current_user
from app.core.database import get_db
from app.document_processing.auditor import ExtractionAuditor
from app.document_processing.parser import DocumentParseError, parse_document_bytes
from app.document_processing.validator import DocumentValidationError, validate_upload
from app.document_processing.worker import (
    claim_next_job,
    complete_pipeline_job,
    complete_stage1_job,
    renew_job_lease,
)
from app.main import app
from app.models.all_models import (
    DocumentProcessingJob,
    SyllabusDocument,
    Topic,
    User,
)
from app.schemas.extraction import (
    ChunkExtractionResult,
    ExtractedSubject,
    ExtractedTopic,
    ExtractedUnit,
)
from app.schemas.syllabus import TopicMoveRequest
from app.services.syllabus_service import syllabus_service
from tests.fixtures.syllabus_fixtures import (
    make_corrupted_pdf,
    make_digital_pdf,
    make_docx_nested_and_tables,
    make_image_only_pdf,
    make_large_multipage_pdf,
    make_multilingual_docx,
)


def _scalar_res(val):
    r = MagicMock()
    r.scalar_one_or_none.return_value = val
    r.scalar_one.return_value = val
    r.rowcount = 0
    return r


def _all_res(rows):
    r = MagicMock()
    r.all.return_value = rows
    scalars = MagicMock()
    scalars.all.return_value = rows
    r.scalars.return_value = scalars
    return r


# ---------------------------------------------------------------------------
# 1. 10 Syllabus Format & Edge-Case Tests + Golden Comparison
# ---------------------------------------------------------------------------


def test_01_digital_pdf_extraction():
    pdf_bytes = make_digital_pdf(
        [("CS101 Intro", "Variables, control flow, functions, and recursion fundamentals.")]
    )
    res = parse_document_bytes(pdf_bytes, "pdf")
    assert res["page_count"] == 1
    assert res["is_ocr_used"] is False
    assert "recursion fundamentals" in res["pages"][0]["text"]


def test_02_scanned_image_pdf_ocr_fallback():
    pdf_bytes = make_image_only_pdf()
    with patch("app.document_processing.parser._ocr_image", return_value="Scanned OCR Syllabus Text") as mock_ocr:
        res = parse_document_bytes(pdf_bytes, "pdf")
    mock_ocr.assert_called_once()
    assert res["is_ocr_used"] is True
    assert res["pages"][0]["ocr_used"] is True
    assert res["pages"][0]["text"] == "Scanned OCR Syllabus Text"


def test_03_docx_extraction():
    docx_bytes = make_docx_nested_and_tables()
    res = parse_document_bytes(docx_bytes, "docx")
    assert res["is_ocr_used"] is False
    assert "Unit 1: Discrete Mathematics" in res["pages"][0]["headings"]


def test_04_docx_nested_bullet_points():
    docx_bytes = make_docx_nested_and_tables()
    res = parse_document_bytes(docx_bytes, "docx")
    text = res["pages"][0]["text"]
    assert "- Set Theory and Relations" in text
    assert "- Equivalence Relations and Partitions" in text
    assert "- Partial Orders and Lattices" in text


def test_05_docx_tables_preserved():
    docx_bytes = make_docx_nested_and_tables()
    res = parse_document_bytes(docx_bytes, "docx")
    assert "M1 | Graph Isomorphism | 6" in res["pages"][0]["text"]


def test_06_mathematical_expressions_preserved():
    pdf_bytes = make_digital_pdf(
        [("Calculus & Complexity", "Time complexity O(n log n), sum(i=1..n) = n(n+1)/2, div E = rho/eps0.")]
    )
    res = parse_document_bytes(pdf_bytes, "pdf")
    assert "O(n log n)" in res["pages"][0]["text"]
    assert "n(n+1)/2" in res["pages"][0]["text"]


def test_07_multilingual_text_preserved():
    docx_bytes = make_multilingual_docx()
    res = parse_document_bytes(docx_bytes, "docx")
    text = res["pages"][0]["text"]
    assert "Unité 1: Programmation et Mathématiques" in res["pages"][0]["headings"]
    assert "complexité asymptotique" in text
    assert "Data Structures" in text


def test_08_corrupted_pdf_raises_parse_error():
    bad_pdf = make_corrupted_pdf()
    with pytest.raises(DocumentParseError):
        parse_document_bytes(bad_pdf, "pdf")


def test_09_empty_zero_byte_file_rejected():
    with pytest.raises(DocumentValidationError, match="empty"):
        validate_upload("empty.pdf", b"")


def test_10_large_multipage_syllabus_chunking_and_golden_audit():
    large_pdf = make_large_multipage_pdf(12)
    raw_pages = parse_document_bytes(large_pdf, "pdf")
    assert raw_pages["page_count"] == 12

    chunks = build_page_chunks(raw_pages, target_chars=500, max_chars=700, overlap_pages=1)
    assert len(chunks) >= 3
    assert "[PAGE 1]" in chunks[0].text
    assert "[PAGE 12]" in chunks[-1].text

    auditor = ExtractionAuditor()
    expected = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="CS",
                units=[
                    ExtractedUnit(
                        name="U1",
                        topics=[
                            ExtractedTopic(title="Topic A", source_page=1, source_text="Topic A", extraction_confidence=0.9),
                            ExtractedTopic(title="Topic B", source_page=2, source_text="Topic B", extraction_confidence=0.9),
                        ],
                    )
                ],
            )
        ]
    )
    extracted = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="CS",
                units=[
                    ExtractedUnit(
                        name="U1",
                        topics=[
                            ExtractedTopic(title="Topic A", source_page=1, source_text="Topic A", extraction_confidence=0.9),
                            ExtractedTopic(title="Hallucinated Z", source_page=2, source_text="Z", extraction_confidence=0.9),
                        ],
                    )
                ],
            )
        ]
    )
    metrics = auditor.compare_against_golden(extracted, expected)
    assert metrics["missing_topics"] == ["Topic B"]
    assert metrics["extra_topics"] == ["Hallucinated Z"]
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 0.5


# ---------------------------------------------------------------------------
# 2. Worker Concurrency, Crash Recovery, Fencing & Idempotency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_worker_concurrent_claim_only_one_wins():
    job = DocumentProcessingJob(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        status="queued",
        idempotency_key="k1",
    )
    session_w1 = AsyncMock()
    session_w1.execute.return_value = _scalar_res(job)
    session_w2 = AsyncMock()
    session_w2.execute.return_value = _scalar_res(None)  # SKIP LOCKED skips locked row

    c1 = await claim_next_job(session_w1)
    c2 = await claim_next_job(session_w2)
    assert c1 is not None
    assert c2 is None


@pytest.mark.asyncio
async def test_worker_stale_lease_recovery_and_zombie_fencing():
    old_token = uuid.uuid4()
    stale_job = DocumentProcessingJob(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        status="ai_parsing",
        idempotency_key="k2",
        run_token=old_token,
        lease_expires_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
    )

    reclaim_session = AsyncMock()
    reclaim_session.execute.return_value = _scalar_res(stale_job)
    reclaimed = await claim_next_job(reclaim_session)
    assert reclaimed is not None
    _, new_token = reclaimed
    assert new_token != old_token

    # Zombie worker with old_token gets rowcount=0 and is fenced out
    fenced_res = MagicMock()
    fenced_res.rowcount = 0
    zombie_session = AsyncMock()
    zombie_session.execute.return_value = fenced_res

    assert await renew_job_lease(zombie_session, stale_job.id, old_token) is False
    assert (
        await complete_stage1_job(
            zombie_session,
            stale_job.id,
            old_token,
            stale_job.document_id,
            "u/d/artifacts/raw_pages.json",
            {"page_count": 1, "is_ocr_used": False, "pages": []},
        )
        is False
    )
    assert (
        await complete_pipeline_job(
            zombie_session, stale_job.id, old_token, stale_job.document_id, "u/d/artifacts/audit.json"
        )
        is False
    )


@pytest.mark.asyncio
async def test_stage_reconciled_draft_is_idempotent_on_retry():
    doc = SyllabusDocument(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        original_filename="s.pdf",
        content_type="application/pdf",
        file_size_bytes=100,
        storage_path="u/d/original/s.pdf",
    )
    reconciled = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Algorithms",
                units=[
                    ExtractedUnit(
                        name="Unit 1",
                        topics=[
                            ExtractedTopic(
                                title="Sorting",
                                source_page=1,
                                source_text="Sorting",
                                extraction_confidence=0.95,
                            )
                        ],
                    )
                ],
            )
        ]
    )

    session = AsyncMock()
    session.add = MagicMock()
    count = await stage_reconciled_draft(session, doc, reconciled)
    assert count == 1
    # First SQL statement deletes prior staged subjects for this document_id
    delete_sql = str(session.execute.call_args_list[0][0][0])
    assert "DELETE FROM subjects" in delete_sql
    assert "syllabus_document_id" in delete_sql


# ---------------------------------------------------------------------------
# 3. Hierarchical Integrity & Cross-User Penetration Suite
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_circular_move_rejected_and_cross_user_penetration_returns_404():
    user_a_id = uuid.uuid4()
    subj_id = uuid.uuid4()
    unit_id = uuid.uuid4()
    root_id = uuid.uuid4()
    child_id = uuid.uuid4()

    root = Topic(id=root_id, user_id=user_a_id, subject_id=subj_id, unit_id=unit_id, title="R", hierarchy_level=0)
    mock_move_db = AsyncMock()
    mock_move_db.execute.side_effect = [
        _scalar_res(root),
        _scalar_res(MagicMock(id=subj_id)),
        _scalar_res(MagicMock(id=unit_id, subject_id=subj_id)),
        _all_res([root_id, child_id]),
    ]
    with pytest.raises(HTTPException) as exc:
        await syllabus_service.move_topic(
            mock_move_db,
            user_a_id,
            root_id,
            TopicMoveRequest(
                target_subject_id=subj_id,
                target_unit_id=unit_id,
                target_parent_topic_id=child_id,
            ),
        )
    assert exc.value.status_code == 400

    # Cross-user penetration test as User B against User A's resource IDs
    user_b = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_user_b",
        email="b@example.com",
        full_name="User B",
        is_active=True,
    )
    foreign_id = uuid.uuid4()
    pen_db = AsyncMock()
    pen_db.execute.return_value = _scalar_res(None)

    async def override_user():
        return user_b

    async def override_db():
        yield pen_db

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_db] = override_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            responses = [
                await client.get(f"/api/v1/documents/{foreign_id}/status"),
                await client.post(f"/api/v1/documents/{foreign_id}/retry"),
                await client.delete(f"/api/v1/documents/{foreign_id}"),
                await client.patch(f"/api/v1/topics/{foreign_id}", json={"title": "X"}),
                await client.post(
                    f"/api/v1/topics/{foreign_id}/move",
                    json={"target_subject_id": str(uuid.uuid4()), "target_unit_id": str(uuid.uuid4())},
                ),
                await client.patch(f"/api/v1/plans/{foreign_id}", json={"title": "X"}),
                await client.patch(f"/api/v1/sessions/{foreign_id}/complete", json={"actual_minutes": 10}),
                await client.patch(f"/api/v1/revisions/{foreign_id}/complete", json={"schedule_next": True}),
                await client.patch(f"/api/v1/academic-years/{foreign_id}", json={"name": "2027"}),
                await client.delete(f"/api/v1/semesters/{foreign_id}"),
            ]
        for r in responses:
            assert r.status_code == 404
    finally:
        app.dependency_overrides.clear()
