"""Voice Viva oral examination routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..models import StudySession, VivaAnswer, VivaSession
from ..schemas import VivaEvaluateRequest, VivaQuestionRequest, VivaSessionResponse
from ..services.ai_client import AIClientError
from ..services.viva_service import (
    evaluate_viva_answer,
    get_or_create_viva_session,
    serialize_viva_session,
)
from .deps import get_owned_session, require_device_id

router = APIRouter(prefix="/api/viva", tags=["viva"])


def _get_owned_viva(db: Session, viva_session_id: str, device_id: str) -> tuple[VivaSession, StudySession]:
    viva = db.get(VivaSession, viva_session_id)
    if not viva:
        raise HTTPException(status_code=404, detail="Viva session not found.")
    session = db.get(StudySession, viva.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this viva session.")
    return viva, session


@router.post("/question", response_model=VivaSessionResponse)
def get_or_start_viva(
    payload: VivaQuestionRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> VivaSessionResponse:
    """Start or resume a VivaSession with generated topic-specific questions."""
    session = get_owned_session(db, payload.session_id, device_id)
    try:
        viva = get_or_create_viva_session(
            db=db,
            session=session,
            topic=payload.topic,
            difficulty=payload.difficulty,
            count=payload.count,
            reset=payload.reset,
            settings=settings,
        )
    except AIClientError as exc:
        raise HTTPException(
            status_code=503,
            detail="The AI tutor could not write viva questions right now. Please try again in a moment.",
        ) from exc
    answers = (
        db.query(VivaAnswer)
        .filter(VivaAnswer.viva_session_id == viva.id)
        .order_by(VivaAnswer.question_index.asc())
        .all()
    )
    return VivaSessionResponse(**serialize_viva_session(viva, answers))


@router.post("/evaluate", response_model=VivaSessionResponse)
def evaluate_viva_response(
    payload: VivaEvaluateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> VivaSessionResponse:
    """Evaluate a spoken/typed viva answer and update session + progress metrics."""
    viva, session = _get_owned_viva(db, payload.viva_session_id, device_id)
    try:
        data = evaluate_viva_answer(
            db=db,
            viva=viva,
            session=session,
            question_index=payload.question_index,
            answer_text=payload.answer_text.strip(),
            confidence_pct=payload.confidence_pct,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return VivaSessionResponse(**data)


@router.get("/{viva_session_id}", response_model=VivaSessionResponse)
def get_viva_session(
    viva_session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> VivaSessionResponse:
    viva, _session = _get_owned_viva(db, viva_session_id, device_id)
    answers = (
        db.query(VivaAnswer)
        .filter(VivaAnswer.viva_session_id == viva.id)
        .order_by(VivaAnswer.question_index.asc())
        .all()
    )
    return VivaSessionResponse(**serialize_viva_session(viva, answers))


@router.post("/{viva_session_id}/end", response_model=VivaSessionResponse)
def end_viva_session(
    viva_session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> VivaSessionResponse:
    viva, _session = _get_owned_viva(db, viva_session_id, device_id)
    viva.status = "completed"
    db.commit()
    db.refresh(viva)
    answers = (
        db.query(VivaAnswer)
        .filter(VivaAnswer.viva_session_id == viva.id)
        .order_by(VivaAnswer.question_index.asc())
        .all()
    )
    return VivaSessionResponse(**serialize_viva_session(viva, answers))
