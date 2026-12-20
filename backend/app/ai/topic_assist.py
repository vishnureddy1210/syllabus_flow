import asyncio
import json
import logging
import uuid
from typing import Any, Literal

from fastapi import HTTPException, status
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)


class TopicAssistRequest(BaseModel):
    mode: Literal["cheatsheet", "quiz"]


class QuizQuestion(BaseModel):
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str


class _QuizGeminiSchema(BaseModel):
    questions: list[QuizQuestion] = Field(min_length=5, max_length=5)


class TopicAssistResponse(BaseModel):
    topic_id: uuid.UUID
    mode: Literal["cheatsheet", "quiz"]
    cheatsheet_markdown: str | None = None
    questions: list[QuizQuestion] | None = None


class TopicAssistService:
    """Async wrapper around Gemini for topic-level cheat-sheets and 5-question quizzes."""

    def _get_client(self) -> genai.Client:
        if not settings.GEMINI_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI study assistant is unavailable (GEMINI_API_KEY is not configured).",
            )
        return genai.Client(api_key=settings.GEMINI_API_KEY)

    def _call_cheatsheet_sync(
        self,
        client: genai.Client,
        model_name: str,
        topic_title: str,
        subject_name: str,
        unit_name: str,
    ) -> str:
        prompt = (
            f"Subject: {subject_name}\n"
            f"Unit: {unit_name}\n"
            f"Topic: {topic_title}\n\n"
            "Write a concise, high-yield exam study cheat-sheet in clean Markdown with these exact sections:\n"
            "## Key Concepts\n"
            "## Formulas & Definitions\n"
            "## Common Exam Pitfalls\n"
            "## 2-Minute Summary\n"
            "Keep it crisp, accurate, and tailored to university-level exam preparation."
        )
        config = types.GenerateContentConfig(temperature=0.2)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=config,
        )
        text = (response.text or "").strip()
        if not text:
            raise ValueError("Empty cheat-sheet response from Gemini")
        return text

    def _call_quiz_sync(
        self,
        client: genai.Client,
        model_name: str,
        topic_title: str,
        subject_name: str,
        unit_name: str,
    ) -> list[QuizQuestion]:
        prompt = (
            f"Subject: {subject_name}\n"
            f"Unit: {unit_name}\n"
            f"Topic: {topic_title}\n\n"
            "Generate exactly 5 multiple-choice self-test questions for this topic. "
            "Each question must have exactly 4 distinct options, a valid correct_index (0-3), "
            "and a concise explanation."
        )
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_QuizGeminiSchema,
            temperature=0.3,
        )
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=config,
        )
        raw_text = (response.text or "").strip()
        if not raw_text:
            raise ValueError("Empty quiz response from Gemini")
        data: Any = json.loads(raw_text)
        validated = _QuizGeminiSchema.model_validate(data)
        return validated.questions

    async def generate_assist(
        self,
        topic_id: uuid.UUID,
        topic_title: str,
        subject_name: str,
        unit_name: str,
        mode: Literal["cheatsheet", "quiz"],
    ) -> TopicAssistResponse:
        client = self._get_client()
        models_to_try = [settings.GEMINI_MODEL]
        if settings.GEMINI_FALLBACK_MODEL and settings.GEMINI_FALLBACK_MODEL != settings.GEMINI_MODEL:
            models_to_try.append(settings.GEMINI_FALLBACK_MODEL)

        last_exc: Exception | None = None
        model_errors: list[str] = []
        for model_name in models_to_try:
            try:
                if mode == "cheatsheet":
                    markdown = await asyncio.wait_for(
                        asyncio.to_thread(
                            self._call_cheatsheet_sync,
                            client,
                            model_name,
                            topic_title,
                            subject_name,
                            unit_name,
                        ),
                        timeout=settings.GEMINI_TIMEOUT_SECONDS,
                    )
                    return TopicAssistResponse(
                        topic_id=topic_id,
                        mode="cheatsheet",
                        cheatsheet_markdown=markdown,
                    )
                questions = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._call_quiz_sync,
                        client,
                        model_name,
                        topic_title,
                        subject_name,
                        unit_name,
                    ),
                    timeout=settings.GEMINI_TIMEOUT_SECONDS,
                )
                return TopicAssistResponse(
                    topic_id=topic_id,
                    mode="quiz",
                    questions=questions,
                )
            except (
                genai_errors.APIError,
                TimeoutError,
                ValueError,
                json.JSONDecodeError,
                ValidationError,
            ) as exc:
                last_exc = exc
                logger.error("Topic AI assist failed on model %s: %s", model_name, exc)
                model_errors.append(f"{model_name}: {str(exc).strip()[:240]}")

        combined = " | ".join(model_errors) if model_errors else str(last_exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI service is temporarily unavailable ({combined})",
        )


topic_assist_service = TopicAssistService()
