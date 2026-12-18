"""Shared session ownership validation and response serialization helpers."""

from fastapi import Header, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Document, DocumentChunk, ResearchRun, StudySession
from ..schemas import DocumentChunkResponse, DocumentResponse, SessionResponse


def require_device_id(x_device_id: str | None = Header(default=None, alias="X-Device-Id")) -> str:
    """Require an anonymous device UUID header matching frontend/src/lib/api.js."""
    if not x_device_id or not x_device_id.strip():
        raise HTTPException(
            status_code=400,
            detail="Missing required X-Device-Id header.",
        )
    cleaned = x_device_id.strip()
    if len(cleaned) > 64:
        raise HTTPException(status_code=400, detail="Invalid X-Device-Id header.")
    return cleaned


def get_owned_session(db: Session, session_id: str, device_id: str) -> StudySession:
    """Fetch a study session and verify anonymous device ownership."""
    session = db.get(StudySession, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Study session not found.")
    if session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this study session.")
    return session


def get_owned_document(db: Session, document_id: str, device_id: str) -> Document:
    """Fetch a document and verify device ownership through its parent session."""
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    session = db.get(StudySession, doc.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this document.")
    return doc


def get_owned_run(db: Session, run_id: str, device_id: str) -> ResearchRun:
    """Fetch a research run and verify device ownership through its parent session."""
    run = db.get(ResearchRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found.")
    session = db.get(StudySession, run.session_id)
    if not session or session.device_id != device_id:
        raise HTTPException(status_code=403, detail="Access denied for this research run.")
    return run


def serialize_document(
    db: Session,
    doc: Document,
    *,
    chunk_count: int | None = None,
) -> DocumentResponse:
    """Convert Document ORM row to safe API response (omitting storage_ref)."""
    resolved_count = (
        chunk_count
        if chunk_count is not None
        else db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).count()
    )
    return DocumentResponse(
        id=doc.id,
        session_id=doc.session_id,
        kind=doc.kind,
        title=doc.title,
        mime_type=doc.mime_type,
        meta_label=doc.meta_label,
        page_count=doc.page_count,
        paper_year=doc.paper_year,
        url=doc.url,
        accessed_at=doc.accessed_at,
        file_size_bytes=doc.file_size_bytes,
        extraction_status=doc.extraction_status,
        extraction_note=doc.extraction_note,
        chunk_count=resolved_count,
        created_at=doc.created_at,
    )


def serialize_chunk(chunk: DocumentChunk) -> DocumentChunkResponse:
    return DocumentChunkResponse(
        id=chunk.id,
        document_id=chunk.document_id,
        chunk_code=chunk.chunk_code,
        page_number=chunk.page_number,
        question_number=chunk.question_number,
        marks=chunk.marks,
        chunk_order=chunk.chunk_order,
        content=chunk.content,
        created_at=chunk.created_at,
    )


def serialize_session(db: Session, session: StudySession) -> SessionResponse:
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
    return SessionResponse(
        id=session.id,
        device_id=session.device_id,
        subject=session.subject,
        exam_date=session.exam_date,
        days_to_exam=session.days_to_exam,
        study_hours_per_day=session.study_hours_per_day,
        topic_prompt=session.topic_prompt,
        language=session.language,
        selected_outputs=session.selected_outputs or [],
        sources=[serialize_document(db, d, chunk_count=chunk_counts.get(d.id, 0)) for d in docs],
        created_at=session.created_at,
        updated_at=session.updated_at,
    )
