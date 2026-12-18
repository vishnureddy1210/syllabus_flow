import io
import uuid
import zipfile
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.core.database import get_db
from app.document_processing.parser import parse_document_bytes
from app.document_processing.validator import DocumentValidationError, validate_upload
from app.document_processing.worker import (
    claim_next_job,
    complete_stage1_job,
    fail_or_retry_job,
    renew_job_lease,
)
from app.main import app
from app.models.all_models import DocumentProcessingJob, SyllabusDocument, User


def _make_pdf_bytes(pages_text: list[tuple[str, str]]) -> bytes:
    doc = fitz.open()
    for heading, body in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), heading, fontsize=20)
        page.insert_text((72, 120), body, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Unit 1: Operating Systems", level=1)
    doc.add_paragraph("Process scheduling and memory management fundamentals.")
    doc.add_paragraph("Round Robin scheduling", style="List Bullet")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Topic"
    table.cell(0, 1).text = "Hours"
    table.cell(1, 0).text = "Deadlocks"
    table.cell(1, 1).text = "4"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (20, 20), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Magic-byte validation tests
# ---------------------------------------------------------------------------


def test_validate_valid_pdf_docx_png():
    pdf_res = validate_upload("syllabus.pdf", _make_pdf_bytes([("Title", "Enough digital text here to pass.")]))
    assert pdf_res.file_type == "pdf"
    assert pdf_res.content_type == "application/pdf"

    docx_res = validate_upload("syllabus.docx", _make_docx_bytes())
    assert docx_res.file_type == "docx"
    assert docx_res.content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    png_res = validate_upload("scan.png", _make_png_bytes())
    assert png_res.file_type == "png"
    assert png_res.content_type == "image/png"


def test_validate_rejects_spoofed_extension():
    png_bytes = _make_png_bytes()
    with pytest.raises(DocumentValidationError, match="does not match detected file content"):
        validate_upload("malicious.pdf", png_bytes)


def test_validate_rejects_empty_file():
    with pytest.raises(DocumentValidationError, match="empty"):
        validate_upload("empty.pdf", b"")


def test_validate_rejects_oversized_file():
    big_pdf = b"%PDF-1.4\n" + (b"0" * (2 * 1024 * 1024))
    with pytest.raises(DocumentValidationError, match="exceeds maximum allowed limit"):
        validate_upload("huge.pdf", big_pdf, max_upload_mb=1)


def test_validate_rejects_non_docx_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "not a docx")
    with pytest.raises(DocumentValidationError, match="not a valid DOCX"):
        validate_upload("fake.docx", buf.getvalue())


# ---------------------------------------------------------------------------
# 2. Digital PDF and DOCX extraction tests
# ---------------------------------------------------------------------------


def test_parse_digital_pdf_without_ocr():
    pdf_bytes = _make_pdf_bytes(
        [
            ("CS101 Algorithms", "Asymptotic notation, recurrence relations, and divide and conquer."),
            ("Dynamic Programming", "Memoization, tabulation, knapsack, and shortest path algorithms."),
        ]
    )
    result = parse_document_bytes(pdf_bytes, "pdf")
    assert result["page_count"] == 2
    assert result["is_ocr_used"] is False
    assert len(result["pages"]) == 2
    assert result["pages"][0]["page_number"] == 1
    assert result["pages"][0]["ocr_used"] is False
    assert "Asymptotic notation" in result["pages"][0]["text"]
    assert "CS101 Algorithms" in result["pages"][0]["headings"]
    assert result["pages"][1]["page_number"] == 2
    assert result["pages"][1]["ocr_used"] is False
    assert "Memoization" in result["pages"][1]["text"]


def test_parse_docx_structure():
    docx_bytes = _make_docx_bytes()
    result = parse_document_bytes(docx_bytes, "docx")
    assert result["page_count"] == 1
    assert result["is_ocr_used"] is False
    page = result["pages"][0]
    assert page["page_number"] == 1
    assert page["ocr_used"] is False
    assert "Unit 1: Operating Systems" in page["headings"]
    assert "- Round Robin scheduling" in page["text"]
    assert "Deadlocks | 4" in page["text"]


# ---------------------------------------------------------------------------
# 3. Worker lease claiming, run_token fencing & stale-lease recovery tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_worker_claim_and_stale_lease_recovery():
    stale_job = DocumentProcessingJob(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        status="extracting_text",
        idempotency_key="stale-key",
        run_token=uuid.uuid4(),
        lease_expires_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        attempt_count=0,
        max_attempts=3,
    )
    old_token = stale_job.run_token

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = stale_job

    session = AsyncMock()
    session.execute.return_value = mock_result

    claimed = await claim_next_job(session, lease_seconds=120)
    assert claimed is not None
    job, new_token = claimed
    assert job.id == stale_job.id
    assert new_token != old_token
    assert job.run_token == new_token
    assert job.status == "extracting_text"
    assert job.lease_expires_at is not None
    session.commit.assert_awaited_once()

    # Verify SQL includes stale lease recovery and SKIP LOCKED in PostgreSQL dialect
    executed_stmt = session.execute.call_args[0][0]
    sql_str = str(executed_stmt.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE SKIP LOCKED" in sql_str
    assert "lease_expires_at" in sql_str


@pytest.mark.asyncio
async def test_worker_run_token_fencing_blocks_stale_completion():
    stale_result = MagicMock()
    stale_result.rowcount = 0

    session = AsyncMock()
    session.execute.return_value = stale_result

    saved = await complete_stage1_job(
        session=session,
        job_id=uuid.uuid4(),
        run_token=uuid.uuid4(),
        document_id=uuid.uuid4(),
        raw_pages_path="u/d/artifacts/raw_pages.json",
        raw_pages={"page_count": 1, "is_ocr_used": False, "pages": []},
    )
    assert saved is False
    session.rollback.assert_awaited_once()
    session.commit.assert_not_awaited()

    renewed = await renew_job_lease(session, uuid.uuid4(), uuid.uuid4())
    assert renewed is False


@pytest.mark.asyncio
async def test_worker_fail_or_retry_backoff_and_terminal():
    ok_result = MagicMock()
    ok_result.rowcount = 1
    session = AsyncMock()
    session.execute.return_value = ok_result

    job_id = uuid.uuid4()
    run_token = uuid.uuid4()
    doc_id = uuid.uuid4()

    # Attempt 0 -> 1 (< 3): should re-queue with next_retry_at
    updated = await fail_or_retry_job(session, job_id, run_token, doc_id, 0, 3, "transient error")
    assert updated is True
    session.commit.assert_awaited_once()

    # Attempt 2 -> 3 (>= 3): should mark failed
    session.commit.reset_mock()
    updated_terminal = await fail_or_retry_job(session, job_id, run_token, doc_id, 2, 3, "fatal error")
    assert updated_terminal is True
    session.commit.assert_awaited_once()


# ---------------------------------------------------------------------------
# 4. Cross-user isolation on document endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cross_user_isolation_returns_404():
    user_b = User(
        id=uuid.uuid4(),
        clerk_user_id="clerk_user_b",
        email="b@example.com",
        full_name="User B",
        is_active=True,
    )
    foreign_doc_id = uuid.uuid4()

    # Simulate UserScopedRepository query returning None because doc belongs to User A
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    mock_db = AsyncMock()
    mock_db.execute.return_value = empty_result

    async def override_get_current_user():
        return user_b

    async def override_get_db():
        yield mock_db

    app.dependency_overrides[get_current_user] = override_get_current_user
    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            status_resp = await client.get(f"/api/v1/documents/{foreign_doc_id}/status")
            preview_resp = await client.get(f"/api/v1/documents/{foreign_doc_id}/preview-url")
            delete_resp = await client.delete(f"/api/v1/documents/{foreign_doc_id}")

        assert status_resp.status_code == 404
        assert preview_resp.status_code == 404
        assert delete_resp.status_code == 404
    finally:
        app.dependency_overrides.clear()
