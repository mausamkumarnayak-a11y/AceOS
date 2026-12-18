"""Learning progress analytics route."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import ProgressResponse
from ..services.progress_service import compute_session_progress
from .deps import get_owned_session, require_device_id

router = APIRouter(prefix="/api/progress", tags=["progress"])


@router.get("/{session_id}", response_model=ProgressResponse)
def get_learning_progress(
    session_id: str,
    period: str = Query(default="4w", pattern="^(7d|4w|all)$"),
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> ProgressResponse:
    """Return real topic mastery, mistake breakdown, quiz trends, and recommendations."""
    session = get_owned_session(db, session_id, device_id)
    return ProgressResponse(**compute_session_progress(db, session, period=period))
