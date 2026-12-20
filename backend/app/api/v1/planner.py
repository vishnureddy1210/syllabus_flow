import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.all_models import AcademicProfile, User
from app.schemas.planner import (
    CatchUpResponse,
    ExamDateCreate,
    ExamDateOut,
    ExamDateUpdate,
    FocusSessionLogRequest,
    GeneratePlanRequest,
    GeneratePlanResponse,
    StudyPlanCreate,
    StudyPlanOut,
    StudyPlanUpdate,
    StudySessionCompleteRequest,
    StudySessionCreate,
    StudySessionOut,
    StudySessionUpdate,
)
from app.services.planner_service import planner_service

router = APIRouter(tags=["planner"])


# ------------------------------------------------------------------
# Exams
# ------------------------------------------------------------------


@router.get("/exams", response_model=list[ExamDateOut])
async def list_exams(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ExamDateOut]:
    return await planner_service.list_exams(db, current_user.id)


@router.post("/exams", response_model=ExamDateOut, status_code=status.HTTP_201_CREATED)
async def create_exam(
    payload: ExamDateCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExamDateOut:
    return await planner_service.create_exam(db, current_user.id, payload)


@router.patch("/exams/{exam_id}", response_model=ExamDateOut)
async def update_exam(
    exam_id: uuid.UUID,
    payload: ExamDateUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExamDateOut:
    return await planner_service.update_exam(db, current_user.id, exam_id, payload)


@router.delete("/exams/{exam_id}")
async def delete_exam(
    exam_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await planner_service.delete_exam(db, current_user.id, exam_id)


# ------------------------------------------------------------------
# Study Plans
# ------------------------------------------------------------------


@router.get("/plans", response_model=list[StudyPlanOut])
async def list_plans(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Any]:
    return await planner_service.list_plans(db, current_user.id)


@router.post("/plans", response_model=StudyPlanOut, status_code=status.HTTP_201_CREATED)
async def create_plan(
    payload: StudyPlanCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    return await planner_service.create_plan(db, current_user.id, payload)


@router.post("/plans/generate", response_model=GeneratePlanResponse, status_code=status.HTTP_201_CREATED)
async def generate_plan(
    payload: GeneratePlanRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GeneratePlanResponse:
    prof_res = await db.execute(
        select(AcademicProfile).where(AcademicProfile.user_id == current_user.id).limit(1)
    )
    profile = prof_res.scalar_one_or_none()
    prefs = (profile.preferences if profile and profile.preferences else {}) or {}
    default_topic_minutes = int(prefs.get("default_topic_minutes", 45))
    return await planner_service.generate_study_plan(
        db, current_user.id, payload, default_topic_minutes=default_topic_minutes
    )


@router.patch("/plans/{plan_id}", response_model=StudyPlanOut)
async def update_plan(
    plan_id: uuid.UUID,
    payload: StudyPlanUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    return await planner_service.update_plan(db, current_user.id, plan_id, payload)


@router.delete("/plans/{plan_id}")
async def delete_plan(
    plan_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await planner_service.delete_plan(db, current_user.id, plan_id)


# ------------------------------------------------------------------
# Study Sessions
# ------------------------------------------------------------------


@router.get("/sessions", response_model=list[StudySessionOut])
async def list_sessions(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    overdue_only: bool = Query(default=False),
    local_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[StudySessionOut]:
    return await planner_service.list_sessions(
        db,
        current_user.id,
        start_date=start_date,
        end_date=end_date,
        status_filter=status_filter,
        overdue_only=overdue_only,
        local_date=local_date,
    )


@router.post("/sessions", response_model=StudySessionOut, status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: StudySessionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudySessionOut:
    return await planner_service.create_session(db, current_user.id, payload)


@router.post(
    "/sessions/log-focus",
    response_model=StudySessionOut,
    status_code=status.HTTP_201_CREATED,
)
async def log_focus_session(
    payload: FocusSessionLogRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudySessionOut:
    return await planner_service.log_focus_session(db, current_user.id, payload)


@router.patch("/sessions/{session_id}", response_model=StudySessionOut)
async def update_session(
    session_id: uuid.UUID,
    payload: StudySessionUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudySessionOut:
    return await planner_service.update_session(db, current_user.id, session_id, payload)


@router.patch("/sessions/{session_id}/complete", response_model=StudySessionOut)
async def complete_session(
    session_id: uuid.UUID,
    payload: StudySessionCompleteRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StudySessionOut:
    return await planner_service.complete_session(db, current_user.id, session_id, payload)


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await planner_service.delete_session(db, current_user.id, session_id)


@router.post("/sessions/catch-up", response_model=CatchUpResponse)
async def catch_up_sessions(
    local_date: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CatchUpResponse:
    """Redistribute overdue planned sessions starting today using default_daily_hours."""
    prof_res = await db.execute(
        select(AcademicProfile).where(AcademicProfile.user_id == current_user.id).limit(1)
    )
    profile = prof_res.scalar_one_or_none()
    prefs = (profile.preferences if profile and profile.preferences else {}) or {}
    default_daily_hours = float(prefs.get("default_daily_hours", 2.0))
    return await planner_service.catch_up_overdue_sessions(
        db,
        current_user.id,
        default_daily_hours=default_daily_hours,
        today_override=local_date,
    )


@router.get("/planner/export-ics")
async def export_planner_ics(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export upcoming exams and planned study sessions as an RFC 5545 .ics calendar."""
    ics_text = await planner_service.export_planner_ics(db, current_user.id)
    return Response(
        content=ics_text,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="syllabusflow_schedule.ics"',
        },
    )
