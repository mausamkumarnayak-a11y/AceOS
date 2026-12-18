"""Personalized study plan generation, retrieval, and task completion routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import StudyPlan, StudySession, StudyTask
from ..schemas import (
    StudyPlanGenerateRequest,
    StudyPlanResponse,
    StudyTaskResponse,
    StudyTaskUpdateRequest,
)
from ..services.planner_service import (
    compute_readiness,
    generate_study_plan,
    serialize_study_plan,
)
from .deps import get_owned_session, require_device_id

router = APIRouter(prefix="/api", tags=["study_plan"])


@router.get("/sessions/{session_id}/plan", response_model=StudyPlanResponse)
def get_study_plan(
    session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> StudyPlanResponse:
    """Retrieve existing study plan for a session, or create the initial schedule."""
    session = get_owned_session(db, session_id, device_id)
    plan = (
        db.query(StudyPlan)
        .filter(StudyPlan.session_id == session.id)
        .order_by(StudyPlan.created_at.desc())
        .first()
    )
    if not plan:
        plan = generate_study_plan(db=db, session=session, approved=True)
    return StudyPlanResponse(**serialize_study_plan(db, session, plan))


@router.post("/sessions/{session_id}/plan", response_model=StudyPlanResponse)
def regenerate_study_plan(
    session_id: str,
    payload: StudyPlanGenerateRequest | None = None,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> StudyPlanResponse:
    """Generate or regenerate a personalized study plan (requires approval if tasks are ticked)."""
    session = get_owned_session(db, session_id, device_id)
    body = payload or StudyPlanGenerateRequest()
    try:
        plan = generate_study_plan(
            db=db,
            session=session,
            daily_hours=body.study_hours_per_day,
            days_to_exam=body.days_to_exam,
            approved=body.approved,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return StudyPlanResponse(**serialize_study_plan(db, session, plan))


@router.patch("/plan/tasks/{task_id}", response_model=StudyTaskResponse)
def update_study_task(
    task_id: str,
    payload: StudyTaskUpdateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> StudyTaskResponse:
    """Toggle task completion or modify task hours/topic/priority."""
    task = db.get(StudyTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Study task not found.")
    plan = db.get(StudyPlan, task.study_plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="Study plan not found.")
    session = db.get(StudySession, plan.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this study task.")

    if payload.done is not None:
        task.done = payload.done
    if payload.topic is not None and payload.topic.strip():
        task.topic = payload.topic.strip()
    if payload.hours is not None:
        # Ensure daily total remains within daily_hours cap when increasing hours
        sibling_hours = sum(
            t.hours for t in plan.tasks if t.id != task.id and t.day_label == task.day_label
        )
        if sibling_hours + payload.hours > plan.daily_hours:
            raise HTTPException(
                status_code=400,
                detail=f"Task hours would exceed daily limit of {plan.daily_hours} h.",
            )
        task.hours = payload.hours
    if payload.priority is not None:
        task.priority = payload.priority

    db.flush()
    readiness = compute_readiness(db, session, plan)
    plan.readiness_score = readiness["overall"]
    db.commit()
    db.refresh(task)

    return StudyTaskResponse(
        id=task.id,
        day_label=task.day_label,
        day_date=task.day_date,
        day_goal=task.day_goal,
        is_today=task.is_today,
        topic=task.topic,
        hours=task.hours,
        priority=task.priority,
        task_type=task.task_type,
        done=task.done,
    )
