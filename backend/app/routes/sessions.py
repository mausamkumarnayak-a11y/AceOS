"""Study session, file upload, and website URL source routes."""

from pathlib import Path
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..db import get_db
from ..models import Document, DocumentChunk, ResearchReport, ResearchRun, StudySession
from ..schemas import (
    DocumentResponse,
    SessionCreateRequest,
    SessionListResponse,
    SessionResponse,
    SessionSummary,
    SessionSourcesResponse,
    SessionUpdateRequest,
    UploadResponse,
    UrlSourceCreateRequest,
)
from ..services.extractors.base import ExtractionError
from ..services.ingestion import ingest_uploaded_file, ingest_website_url
from ..services.storage import FileValidationError, cleanup_stored_file
from .deps import (
    get_owned_document,
    get_owned_session,
    require_device_id,
    serialize_document,
    serialize_session,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post("", response_model=SessionResponse, status_code=201)
def create_session(
    payload: SessionCreateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> SessionResponse:
    """Create a new study session owned by the caller's anonymous device UUID."""
    session = StudySession(
        device_id=device_id,
        subject=payload.subject.strip() or "Untitled Subject",
        exam_date=payload.exam_date,
        days_to_exam=payload.days_to_exam,
        study_hours_per_day=payload.study_hours_per_day,
        topic_prompt=payload.topic_prompt.strip(),
        language=payload.language.strip() or "English",
        selected_outputs=payload.selected_outputs,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return serialize_session(db, session)


@router.get("", response_model=SessionListResponse)
def list_sessions(
    limit: int = Query(default=50, ge=1, le=100),
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> SessionListResponse:
    """List this device's past study sessions (newest activity first) for the History page.

    Empty sessions (no sources, no typed topic, no research run) are left out.
    """
    sessions = (
        db.query(StudySession)
        .filter(StudySession.device_id == device_id)
        .order_by(StudySession.updated_at.desc())
        .limit(limit)
        .all()
    )
    if not sessions:
        return SessionListResponse(sessions=[])

    ids = [s.id for s in sessions]
    source_counts = {
        sid: int(cnt)
        for sid, cnt in db.query(Document.session_id, func.count(Document.id))
        .filter(Document.session_id.in_(ids))
        .group_by(Document.session_id)
        .all()
    }

    # Select only light columns: runs carry large JSON event logs we do not need here.
    latest_run: dict[str, tuple[str, str, object]] = {}
    for run_id, session_id, status, created_at in (
        db.query(ResearchRun.id, ResearchRun.session_id, ResearchRun.status, ResearchRun.created_at)
        .filter(ResearchRun.session_id.in_(ids))
        .order_by(ResearchRun.created_at.desc())
        .all()
    ):
        latest_run.setdefault(session_id, (run_id, status, created_at))

    run_ids_with_report = {
        run_id
        for (run_id,) in db.query(ResearchReport.run_id)
        .filter(ResearchReport.run_id.in_([r[0] for r in latest_run.values()]))
        .all()
    } if latest_run else set()

    summaries: list[SessionSummary] = []
    for s in sessions:
        run = latest_run.get(s.id)
        count = source_counts.get(s.id, 0)
        if count == 0 and not (s.topic_prompt or "").strip() and run is None:
            continue
        summaries.append(
            SessionSummary(
                id=s.id,
                subject=s.subject,
                topic_prompt=(s.topic_prompt or "")[:300],
                exam_date=s.exam_date,
                source_count=count,
                latest_run_id=run[0] if run else None,
                latest_run_status=run[1] if run else None,
                has_report=bool(run and run[0] in run_ids_with_report),
                created_at=s.created_at,
                updated_at=s.updated_at,
            )
        )
    return SessionListResponse(sessions=summaries)


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(
    session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> SessionResponse:
    """Retrieve a study session and its attached sources."""
    session = get_owned_session(db, session_id, device_id)
    return serialize_session(db, session)


@router.patch("/{session_id}", response_model=SessionResponse)
def update_session(
    session_id: str,
    payload: SessionUpdateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> SessionResponse:
    """Update session metadata, selected outputs, or language."""
    session = get_owned_session(db, session_id, device_id)
    if payload.subject is not None and payload.subject.strip():
        session.subject = payload.subject.strip()
    if payload.exam_date is not None:
        session.exam_date = payload.exam_date
    if payload.days_to_exam is not None:
        session.days_to_exam = payload.days_to_exam
    if payload.study_hours_per_day is not None:
        session.study_hours_per_day = payload.study_hours_per_day
    if payload.topic_prompt is not None:
        session.topic_prompt = payload.topic_prompt.strip()
    if payload.language is not None and payload.language.strip():
        session.language = payload.language.strip()
    if payload.selected_outputs is not None:
        session.selected_outputs = payload.selected_outputs

    db.commit()
    db.refresh(session)
    return serialize_session(db, session)


@router.delete("/{session_id}", status_code=204)
def delete_session(
    session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    """Delete a whole study session with its sources, runs, reports, plans and learning data."""
    session = get_owned_session(db, session_id, device_id)
    storage_refs = [
        ref
        for (ref,) in db.query(Document.storage_ref)
        .filter(Document.session_id == session.id, Document.storage_ref.isnot(None))
        .all()
    ]
    db.delete(session)
    db.commit()

    base_dir = Path(settings.upload_dir).resolve()
    for ref in storage_refs:
        cleanup_stored_file(base_dir / ref)


@router.post("/{session_id}/upload", response_model=UploadResponse, status_code=201)
async def upload_session_files(
    session_id: str,
    files: list[UploadFile] = File(...),
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    """Upload one or more study files, extract content, and persist metadata + chunks."""
    session = get_owned_session(db, session_id, device_id)
    if not files:
        raise HTTPException(status_code=400, detail="No files provided for upload.")

    uploaded_docs: list[DocumentResponse] = []
    max_read_bytes = (settings.max_upload_size_mb * 1024 * 1024) + 1

    for upload in files:
        try:
            raw_bytes = await upload.read(max_read_bytes)
            doc = ingest_uploaded_file(
                db=db,
                session=session,
                filename=upload.filename or "",
                content=raw_bytes,
                declared_mime=upload.content_type,
                settings=settings,
            )
            uploaded_docs.append(serialize_document(db, doc))
        except FileValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        except ExtractionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
        finally:
            await upload.close()

    return UploadResponse(session_id=session.id, uploaded=uploaded_docs)


@router.post("/{session_id}/urls", response_model=DocumentResponse, status_code=201)
def add_session_url(
    session_id: str,
    payload: UrlSourceCreateRequest,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentResponse:
    """Fetch an external webpage safely (SSRF-protected) and store its extracted chunks."""
    session = get_owned_session(db, session_id, device_id)
    try:
        doc = ingest_website_url(
            db=db,
            session=session,
            raw_url=payload.url,
            custom_title=payload.title,
            settings=settings,
        )
    except FileValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except ExtractionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return serialize_document(db, doc)


@router.get("/{session_id}/sources", response_model=SessionSourcesResponse)
def list_session_sources(
    session_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> SessionSourcesResponse:
    """List all uploaded documents and website sources belonging to a study session."""
    session = get_owned_session(db, session_id, device_id)
    docs = (
        db.query(Document)
        .filter(Document.session_id == session.id)
        .order_by(Document.created_at.asc())
        .all()
    )
    doc_ids = [d.id for d in docs]
    chunk_counts: dict[str, int] = {}
    if doc_ids:
        rows = (
            db.query(DocumentChunk.document_id, func.count(DocumentChunk.id))
            .filter(DocumentChunk.document_id.in_(doc_ids))
            .group_by(DocumentChunk.document_id)
            .all()
        )
        chunk_counts = {doc_id: int(cnt) for doc_id, cnt in rows}
    serialized = [serialize_document(db, d, chunk_count=chunk_counts.get(d.id, 0)) for d in docs]
    return SessionSourcesResponse(
        session_id=session.id,
        total=len(serialized),
        sources=serialized,
    )


@router.delete("/{session_id}/sources/{document_id}", status_code=204)
def delete_session_source(
    session_id: str,
    document_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    """Remove a source document, its chunks, and its stored file from disk."""
    get_owned_session(db, session_id, device_id)
    doc = get_owned_document(db, document_id, device_id)
    if doc.session_id != session_id:
        raise HTTPException(status_code=404, detail="Source not found in this session.")

    storage_ref = doc.storage_ref
    db.delete(doc)
    db.commit()

    if storage_ref:
        cleanup_stored_file(Path(settings.upload_dir).resolve() / storage_ref)
