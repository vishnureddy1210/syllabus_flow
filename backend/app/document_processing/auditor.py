import re
import uuid
from typing import Any

from app.schemas.extraction import ChunkExtractionResult, ExtractedTopic

ADVISORY_NOTE = (
    "This audit report is an advisory review aid comparing extracted items against candidate "
    "headings and list lines in the raw document; it is not proof of completeness."
)

_CANDIDATE_LINE_RE = re.compile(
    r"^(?:[-*\u2022]\s+|(?:\d+\.)+\d*\s+|\(?[ivxIVX]+\)\s+|(?:Unit|Module|Chapter|Topic|CO|PO|Lab|Experiment)\b)",
    re.IGNORECASE,
)


def build_audit_report_path(
    user_id: uuid.UUID | str,
    document_id: uuid.UUID | str,
) -> str:
    return f"{user_id}/{document_id}/artifacts/audit_report.json"


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _flatten_topics(topics: list[ExtractedTopic]) -> list[ExtractedTopic]:
    flat: list[ExtractedTopic] = []
    for topic in topics:
        flat.append(topic)
        if topic.subtopics:
            flat.extend(_flatten_topics(topic.subtopics))
    return flat


def _collect_all_topics(result: ChunkExtractionResult) -> list[ExtractedTopic]:
    collected: list[ExtractedTopic] = []
    for subj in result.subjects:
        for unit in subj.units:
            collected.extend(_flatten_topics(unit.topics))
            for chap in unit.chapters:
                collected.extend(_flatten_topics(chap.topics))
    return collected


def _collect_corpus_strings(result: ChunkExtractionResult) -> list[str]:
    strings: list[str] = []
    for subj in result.subjects:
        strings.append(_normalize_text(subj.name))
        for unit in subj.units:
            strings.append(_normalize_text(unit.name))
            for chap in unit.chapters:
                strings.append(_normalize_text(chap.name))
    for topic in _collect_all_topics(result):
        strings.append(_normalize_text(topic.title))
        if topic.source_text:
            strings.append(_normalize_text(topic.source_text))
    return [s for s in strings if s]


class ExtractionAuditor:
    """Audits reconciled extractions against raw_pages and golden references."""

    def audit(
        self,
        raw_pages: dict[str, Any],
        reconciled: ChunkExtractionResult,
    ) -> dict[str, Any]:
        corpus = _collect_corpus_strings(reconciled)
        all_topics = _collect_all_topics(reconciled)

        unverified_count = sum(1 for t in all_topics if t.needs_verification)
        potential_duplicate_count = sum(1 for t in all_topics if t.is_potential_duplicate)

        potentially_missing: list[dict[str, Any]] = []
        seen_candidates: set[tuple[int, str]] = set()

        for page in raw_pages.get("pages", []):
            page_num = int(page.get("page_number", 1))
            headings = set(page.get("headings") or [])
            lines = (page.get("text") or "").splitlines()

            candidates = list(headings)
            for line in lines:
                stripped = line.strip()
                if len(stripped) < 4 or len(stripped) > 200:
                    continue
                if stripped in headings or _CANDIDATE_LINE_RE.match(stripped):
                    candidates.append(stripped)

            for cand in candidates:
                norm_cand = _normalize_text(cand)
                if len(norm_cand) < 4:
                    continue
                key = (page_num, norm_cand)
                if key in seen_candidates:
                    continue
                seen_candidates.add(key)

                matched = any(
                    norm_cand in item or item in norm_cand
                    for item in corpus
                    if len(item) >= 4
                )
                if not matched:
                    potentially_missing.append(
                        {
                            "source_page": page_num,
                            "text": cand.strip(),
                        }
                    )

        return {
            "potentially_missing_segments": potentially_missing,
            "unverified_count": unverified_count,
            "potential_duplicate_count": potential_duplicate_count,
            "total_extracted_topics": len(all_topics),
            "advisory_note": ADVISORY_NOTE,
        }

    def compare_against_golden(
        self,
        extracted: ChunkExtractionResult,
        expected: ChunkExtractionResult,
    ) -> dict[str, Any]:
        """Compute precision, recall, F1, missing, and extra/hallucinated topics."""
        extracted_topics = _collect_all_topics(extracted)
        expected_topics = _collect_all_topics(expected)

        extracted_map = {_normalize_text(t.title): t.title for t in extracted_topics}
        expected_map = {_normalize_text(t.title): t.title for t in expected_topics}

        extracted_keys = set(extracted_map.keys())
        expected_keys = set(expected_map.keys())

        matched_keys = extracted_keys & expected_keys
        missing_keys = expected_keys - extracted_keys
        extra_keys = extracted_keys - expected_keys

        precision = (
            len(matched_keys) / len(extracted_keys)
            if extracted_keys
            else (1.0 if not expected_keys else 0.0)
        )
        recall = (
            len(matched_keys) / len(expected_keys)
            if expected_keys
            else (1.0 if not extracted_keys else 0.0)
        )
        f1 = (
            (2 * precision * recall / (precision + recall))
            if (precision + recall) > 0
            else 0.0
        )

        return {
            "matched_count": len(matched_keys),
            "expected_count": len(expected_keys),
            "extracted_count": len(extracted_keys),
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "missing_topics": [expected_map[k] for k in sorted(missing_keys)],
            "extra_topics": [extracted_map[k] for k in sorted(extra_keys)],
        }


extraction_auditor = ExtractionAuditor()
