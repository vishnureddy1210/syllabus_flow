import asyncio
import json
import logging
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.extraction import ChunkExtractionResult

logger = logging.getLogger(__name__)

SYLLABUS_EXTRACTION_SYSTEM_PROMPT = """You are an expert academic syllabus classifier and parser.
First, classify the provided document chunk in the same pass:
- Accept BOTH formal course/exam syllabi (document_type="syllabus") AND structured exam prep / topic reference sheets / study guides (document_type="study_guide"). For both, set is_syllabus=true, rejection_reason=null, and extract the complete hierarchy into subjects/units/chapters/topics.
- If the document is unrelated to academic syllabi or study guides (e.g., resume/CV, invoice, receipt, bank statement, legal contract, novel/story, random photo, meme, or general letter), set is_syllabus=false, document_type="other", leave subjects as an empty list [], and write a concise, friendly 1-sentence rejection_reason explaining what the file appears to be.

When is_syllabus=true, follow these strict extraction rules:
1. Never summarize, condense, or omit small topics, subtopics, or bullet points.
2. Preserve original terminology, numbering (e.g. "1.2.3", "Module II", "CO1"), order, mathematical expressions, and abbreviations verbatim.
3. Do not hallucinate or invent missing chapters or units. If a unit lists topics directly without chapters, place them in unit.topics; if it has chapters, place them in unit.chapters.
4. Classify practicals, lab exercises, assignments, and course/learning outcomes accurately using item_type ('topic', 'subtopic', 'practical', 'lab', 'assignment', 'learning_outcome').
5. Flag any low-confidence, ambiguous, or OCR-garbled item (extraction_confidence < 0.75) with needs_verification=true and provide a clear verification_reason.
6. Map every extracted item to its integer source_page from the [PAGE N] markers and include a short verbatim source_text snippet from that page.
"""


class GeminiExtractionError(RuntimeError):
    """Raised when Gemini extraction fails across retries and fallback models."""


class GeminiSyllabusClient:
    """Configurable async wrapper around google-genai for structured syllabus extraction."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        fallback_model: str | None = None,
        timeout_seconds: int | None = None,
        max_retries: int | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self._model = model if model is not None else settings.GEMINI_MODEL
        self._fallback_model = (
            fallback_model if fallback_model is not None else settings.GEMINI_FALLBACK_MODEL
        )
        self._timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else settings.GEMINI_TIMEOUT_SECONDS
        )
        self._max_retries = max_retries if max_retries is not None else settings.GEMINI_MAX_RETRIES

    def _get_client(self) -> genai.Client:
        if not self._api_key:
            raise GeminiExtractionError("GEMINI_API_KEY is not configured")
        return genai.Client(api_key=self._api_key)

    def _call_model_sync(self, client: genai.Client, model_name: str, chunk_text: str) -> str:
        config = types.GenerateContentConfig(
            system_instruction=SYLLABUS_EXTRACTION_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=ChunkExtractionResult,
            temperature=0.0,
        )
        response = client.models.generate_content(
            model=model_name,
            contents=f"Extract the syllabus structure from this document chunk:\n\n{chunk_text}",
            config=config,
        )
        return response.text or ""

    @staticmethod
    def _parse_response(raw_text: str) -> ChunkExtractionResult:
        if not raw_text.strip():
            raise ValueError("Empty response from Gemini")
        data: Any = json.loads(raw_text)
        return ChunkExtractionResult.model_validate(data)

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        if isinstance(exc, genai_errors.APIError):
            return getattr(exc, "code", None) == 429 or "429" in str(exc)
        return "429" in str(exc) or "rate limit" in str(exc).lower()

    async def extract_chunk(self, chunk_text: str) -> ChunkExtractionResult:
        """Extract a ChunkExtractionResult with retries, backoff, and fallback model."""
        client = self._get_client()
        models_to_try = [self._model]
        if self._fallback_model and self._fallback_model != self._model:
            models_to_try.append(self._fallback_model)

        last_error: Exception | None = None
        model_errors: list[str] = []

        for model_name in models_to_try:
            model_last_error: Exception | None = None
            for attempt in range(max(1, self._max_retries)):
                try:
                    raw_text = await asyncio.wait_for(
                        asyncio.to_thread(self._call_model_sync, client, model_name, chunk_text),
                        timeout=self._timeout_seconds,
                    )
                    return self._parse_response(raw_text)
                except (
                    asyncio.TimeoutError,
                    json.JSONDecodeError,
                    ValidationError,
                    ValueError,
                    genai_errors.APIError,
                    Exception,
                ) as exc:
                    last_error = exc
                    model_last_error = exc
                    is_last_attempt = attempt >= max(1, self._max_retries) - 1
                    logger.error(
                        "Gemini extraction failed (model=%s, attempt=%d/%d): %s",
                        model_name,
                        attempt + 1,
                        self._max_retries,
                        exc,
                    )
                    if not is_last_attempt:
                        base_delay = 4.0 if self._is_rate_limit_error(exc) else 1.5
                        await asyncio.sleep(min(30.0, base_delay * (2**attempt)))

            if model_last_error is not None:
                model_errors.append(f"{model_name}: {str(model_last_error).strip()[:240]}")

        combined = " | ".join(model_errors) if model_errors else str(last_error)
        raise GeminiExtractionError(
            f"Gemini extraction failed ({combined})"
        ) from last_error


gemini_syllabus_client = GeminiSyllabusClient()
