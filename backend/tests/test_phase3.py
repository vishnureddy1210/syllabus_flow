import uuid
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.ai.pipeline import (
    build_page_chunks,
    extract_chunks_with_checkpoints,
    reconcile_chunks,
)
from app.document_processing.auditor import ADVISORY_NOTE, ExtractionAuditor
from app.schemas.extraction import (
    ChunkExtractionResult,
    ExtractedChapter,
    ExtractedSubject,
    ExtractedTopic,
    ExtractedUnit,
)


def _topic(
    title: str,
    page: int = 1,
    item_type: str = "topic",
    confidence: float = 0.95,
    subtopics: list[ExtractedTopic] | None = None,
) -> ExtractedTopic:
    return ExtractedTopic(
        title=title,
        original_numbering="1.1",
        item_type=item_type,  # type: ignore[arg-type]
        source_page=page,
        source_text=title,
        extraction_confidence=confidence,
        needs_verification=confidence < 0.75,
        verification_reason="Low confidence" if confidence < 0.75 else None,
        subtopics=subtopics or [],
    )


# ---------------------------------------------------------------------------
# 1. Pydantic validation of ChunkExtractionResult
# ---------------------------------------------------------------------------


def test_chunk_extraction_schema_nested_and_item_types():
    payload = {
        "subjects": [
            {
                "name": "Operating Systems",
                "code": "CS301",
                "credits": 4.0,
                "units": [
                    {
                        "name": "Unit 1: Processes",
                        "unit_number": 1,
                        "chapters": [
                            {
                                "name": "CPU Scheduling",
                                "chapter_number": 1,
                                "source_page": 1,
                                "topics": [
                                    {
                                        "title": "Preemptive Scheduling",
                                        "original_numbering": "1.1",
                                        "item_type": "topic",
                                        "source_page": 1,
                                        "source_text": "1.1 Preemptive Scheduling",
                                        "extraction_confidence": 0.92,
                                        "needs_verification": False,
                                        "subtopics": [
                                            {
                                                "title": "Round Robin",
                                                "item_type": "subtopic",
                                                "source_page": 1,
                                                "source_text": "Round Robin time quantum",
                                                "extraction_confidence": 0.9,
                                                "needs_verification": False,
                                            }
                                        ],
                                    }
                                ],
                            }
                        ],
                        "topics": [
                            {
                                "title": "Lab 1: Fork and Exec",
                                "item_type": "practical",
                                "source_page": 2,
                                "source_text": "Lab 1: Fork and Exec in C",
                                "extraction_confidence": 0.88,
                                "needs_verification": False,
                            },
                            {
                                "title": "CO1: Analyze scheduling algorithms",
                                "item_type": "learning_outcome",
                                "source_page": 2,
                                "source_text": "CO1: Analyze scheduling algorithms",
                                "extraction_confidence": 0.94,
                                "needs_verification": False,
                            },
                        ],
                    }
                ],
            }
        ],
        "unclassified_warnings": [],
    }

    parsed = ChunkExtractionResult.model_validate(payload)
    unit = parsed.subjects[0].units[0]
    assert unit.chapters[0].topics[0].subtopics[0].title == "Round Robin"
    assert unit.topics[0].item_type == "practical"
    assert unit.topics[1].item_type == "learning_outcome"

    with pytest.raises(ValidationError):
        ExtractedTopic(
            title="Bad",
            item_type="invalid_type",  # type: ignore[arg-type]
            source_page=1,
            source_text="Bad",
            extraction_confidence=0.9,
        )


# ---------------------------------------------------------------------------
# 2. Page-aware chunking + checkpoint resume
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chunking_and_checkpoint_resume_skips_completed_chunks():
    raw_pages = {
        "page_count": 3,
        "is_ocr_used": False,
        "pages": [
            {"page_number": 1, "text": "A" * 100, "ocr_used": False, "headings": []},
            {"page_number": 2, "text": "B" * 100, "ocr_used": False, "headings": []},
            {"page_number": 3, "text": "C" * 100, "ocr_used": False, "headings": []},
        ],
    }

    chunks = build_page_chunks(raw_pages, target_chars=180, max_chars=250, overlap_pages=1)
    assert len(chunks) >= 2
    assert "[PAGE 1]" in chunks[0].text
    assert "[PAGE 2]" in chunks[1].text

    chunk0_result = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Algorithms",
                units=[ExtractedUnit(name="Unit 1", topics=[_topic("Asymptotics", page=1)])],
            )
        ]
    )
    chunk1_result = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Algorithms",
                units=[ExtractedUnit(name="Unit 2", topics=[_topic("Graphs", page=3)])],
            )
        ]
    )

    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    saved_chunk0_path = f"{user_id}/{doc_id}/artifacts/chunks/chunk_0.json"

    storage = AsyncMock()
    storage.download_bytes.return_value = chunk0_result.model_dump_json().encode("utf-8")
    storage.upload_bytes.return_value = "uploaded"

    gemini = AsyncMock()
    gemini.extract_chunk.return_value = chunk1_result

    manifest_updates: list[dict] = []

    async def on_update(m: dict) -> None:
        manifest_updates.append(m)

    results, final_manifest = await extract_chunks_with_checkpoints(
        user_id=user_id,
        document_id=doc_id,
        chunks=chunks[:2],
        existing_manifest={"total_chunks": 2, "completed": {"0": saved_chunk0_path}},
        on_manifest_update=on_update,
        gemini_client=gemini,
        storage=storage,
    )

    assert len(results) == 2
    storage.download_bytes.assert_awaited_once_with(saved_chunk0_path)
    # Chunk 0 was resumed from checkpoint, so Gemini was only called once (for chunk 1)
    gemini.extract_chunk.assert_awaited_once()
    assert "0" in final_manifest["completed"]
    assert "1" in final_manifest["completed"]
    assert len(manifest_updates) == 1


# ---------------------------------------------------------------------------
# 3. Reconciler boundary stitching & duplicate flagging
# ---------------------------------------------------------------------------


def test_reconciler_stitches_boundaries_and_flags_duplicates():
    chunk0 = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Data Structures",
                code="CS201",
                units=[
                    ExtractedUnit(
                        name="Unit 1: Sorting",
                        unit_number=1,
                        chapters=[
                            ExtractedChapter(
                                name="Comparison Sorts",
                                chapter_number=1,
                                topics=[_topic("Merge Sort", page=2, confidence=0.85)],
                            )
                        ],
                    )
                ],
            )
        ]
    )

    chunk1 = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Data Structures",
                code="CS201",
                units=[
                    ExtractedUnit(
                        name="Unit 1: Sorting",
                        unit_number=1,
                        chapters=[
                            ExtractedChapter(
                                name="Comparison Sorts",
                                chapter_number=1,
                                topics=[
                                    # Overlap duplicate (page 2): should merge, not duplicate
                                    _topic("Merge Sort", page=2, confidence=0.95),
                                    _topic("Quick Sort", page=3, confidence=0.90),
                                ],
                            ),
                            ExtractedChapter(
                                name="Advanced Review",
                                chapter_number=2,
                                topics=[
                                    # Non-adjacent duplicate (page 5): should keep & flag
                                    _topic("Merge Sort", page=5, confidence=0.88),
                                ],
                            ),
                        ],
                    )
                ],
            )
        ]
    )

    merged = reconcile_chunks([chunk0, chunk1])
    assert len(merged.subjects) == 1
    unit = merged.subjects[0].units[0]
    assert len(unit.chapters) == 2

    chap1_topics = unit.chapters[0].topics
    assert [t.title for t in chap1_topics] == ["Merge Sort", "Quick Sort"]
    assert chap1_topics[0].extraction_confidence == 0.95
    assert chap1_topics[0].is_potential_duplicate is False

    chap2_topics = unit.chapters[1].topics
    assert chap2_topics[0].title == "Merge Sort"
    assert chap2_topics[0].is_potential_duplicate is True


# ---------------------------------------------------------------------------
# 4. ExtractionAuditor golden-reference precision/recall test
# ---------------------------------------------------------------------------


def test_auditor_golden_precision_recall_and_missing_segments():
    auditor = ExtractionAuditor()

    expected = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Networks",
                units=[
                    ExtractedUnit(
                        name="Unit 1",
                        topics=[
                            _topic("TCP Congestion Control", page=1),
                            _topic("UDP Header Format", page=1),
                            _topic("DNS Resolution", page=2),
                        ],
                    )
                ],
            )
        ]
    )

    extracted = ChunkExtractionResult(
        subjects=[
            ExtractedSubject(
                name="Networks",
                units=[
                    ExtractedUnit(
                        name="Unit 1",
                        topics=[
                            _topic("TCP Congestion Control", page=1),
                            _topic("UDP Header Format", page=1),
                            # Missing: DNS Resolution
                            # Extra hallucinated topic:
                            _topic("Quantum Routing Protocol", page=2),
                        ],
                    )
                ],
            )
        ]
    )

    metrics = auditor.compare_against_golden(extracted, expected)
    assert metrics["matched_count"] == 2
    assert metrics["missing_topics"] == ["DNS Resolution"]
    assert metrics["extra_topics"] == ["Quantum Routing Protocol"]
    assert metrics["precision"] == pytest.approx(2 / 3, rel=1e-3)
    assert metrics["recall"] == pytest.approx(2 / 3, rel=1e-3)

    raw_pages = {
        "page_count": 2,
        "pages": [
            {
                "page_number": 1,
                "headings": ["Unit 1"],
                "text": "1.1 TCP Congestion Control\n1.2 UDP Header Format",
            },
            {
                "page_number": 2,
                "headings": [],
                "text": "1.3 DNS Resolution",
            },
        ],
    }
    report = auditor.audit(raw_pages, extracted)
    assert report["advisory_note"] == ADVISORY_NOTE
    missing_texts = [seg["text"] for seg in report["potentially_missing_segments"]]
    assert "1.3 DNS Resolution" in missing_texts
