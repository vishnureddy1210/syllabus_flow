import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import User
from app.schemas.analytics import (
    AnalyticsSummaryOut,
    CompletionTrendPoint,
    DailyActivityPoint,
)
from app.services.analytics_service import analytics_service
from app.utils.exporters import generate_progress_csv, generate_progress_pdf

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary", response_model=AnalyticsSummaryOut)
async def get_analytics_summary(
    subject_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalyticsSummaryOut:
    """Return user-scoped overall, subject, unit, pending, and revision analytics."""
    return await analytics_service.get_analytics_summary(db, current_user.id, subject_id=subject_id)


@router.get("/weekly-activity", response_model=list[DailyActivityPoint])
async def get_weekly_activity(
    days: int = Query(default=14, ge=7, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DailyActivityPoint]:
    """Return a continuous daily activity series of study minutes, sessions, and completions."""
    return await analytics_service.get_weekly_activity(db, current_user.id, days=days)


@router.get("/completion-trend", response_model=list[CompletionTrendPoint])
async def get_completion_trend(
    days: int = Query(default=30, ge=7, le=180),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CompletionTrendPoint]:
    """Return daily and cumulative topic completion counts over the requested window."""
    return await analytics_service.get_completion_trend(db, current_user.id, days=days)


@router.get("/export")
async def export_progress_report(
    format: str = Query(default="csv"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export the current user's syllabus progress report as CSV or PDF."""
    fmt = format.strip().lower()
    if fmt not in {"csv", "pdf"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported export format. Allowed formats: csv, pdf.",
        )

    if fmt == "csv":
        rows = await analytics_service.get_export_rows(db, current_user.id)
        csv_bytes = generate_progress_csv(rows)
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="syllabusflow_report.csv"'
            },
        )

    summary = await analytics_service.get_analytics_summary(db, current_user.id)
    pdf_bytes = generate_progress_pdf(
        summary=summary,
        student_name=current_user.full_name,
        student_email=current_user.email,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="syllabusflow_report.pdf"'},
    )
