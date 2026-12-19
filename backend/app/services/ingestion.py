"""Document and URL ingestion orchestrator coordinating validation, extraction, chunking, and DB writes."""

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Document, DocumentChunk, StudySession
from .chunker import chunk_segments
from .extractors.audio_extractor import extract_audio
from .extractors.base import ExtractionError, ExtractionResult
from .extractors.caption_extractor import extract_captions
from .extractors.docx_extractor import extract_docx
from .extractors.image_extractor import extract_image
from .extractors.pdf_extractor import extract_pdf
from .extractors.pptx_extractor import extract_pptx
from .extractors.txt_extractor import extract_txt
from .extractors.url_extractor import extract_url
from .extractors.video_extractor import extract_video
from .storage import FileValidationError, cleanup_stored_file, validate_and_store_file


def _infer_document_kind(filename: str, extension: str) -> str:
    lower = filename.lower()
    if "syllabus" in lower:
        return "syllabus"
    if extension in {".png", ".jpg", ".jpeg"}:
        return "image"
    if extension in {".mp3", ".wav", ".m4a"}:
        return "audio"
    if extension in {".mp4", ".mov"}:
        return "video"
    if extension in {".pptx", ".docx", ".txt", ".srt", ".vtt"} and "paper" not in lower:
        return "note"
    return "paper"


def _dispatch_extractor(
    extension: str,
    file_path: Path,
    original_name: str,
    settings: Settings,
) -> ExtractionResult:
    if extension == ".pdf":
        return extract_pdf(file_path, original_name, settings)
    if extension == ".docx":
        return extract_docx(file_path)
    if extension == ".pptx":
        return extract_pptx(file_path)
    if extension == ".txt":
        return extract_txt(file_path)
    if extension in {".srt", ".vtt"}:
        return extract_captions(file_path, extension)
    if extension in {".png", ".jpg", ".jpeg"}:
        return extract_image(file_path, settings)
    if extension in {".mp3", ".wav", ".m4a"}:
        return extract_audio(file_path, settings)
    if extension in {".mp4", ".mov"}:
        return extract_video(file_path, settings)
    raise FileValidationError(f"No extractor available for '{extension}'.")


def _ensure_session_source_capacity(db: Session, session_id: str, settings: Settings) -> None:
    count = db.query(Document).filter(Document.session_id == session_id).count()
    if count >= settings.max_sources_per_session:
        raise FileValidationError(
            f"Session has reached the limit of {settings.max_sources_per_session} sources."
        )


def ingest_uploaded_file(
    *,
    db: Session,
    session: StudySession,
    filename: str,
    content: bytes,
    declared_mime: str | None,
    settings: Settings,
) -> Document:
    """Validate, store, extract, chunk, and persist an uploaded file with rollback cleanup."""
    _ensure_session_source_capacity(db, session.id, settings)

    stored = validate_and_store_file(
        filename=filename,
        content=content,
        declared_mime=declared_mime,
        session_id=session.id,
        settings=settings,
    )

    try:
        # Prevent duplicate identical file ingestion in the same session
        existing_dup = (
            db.query(Document)
            .filter(
                Document.session_id == session.id,
                Document.sha256_hash == stored.sha256_hash,
            )
            .first()
        )
        if existing_dup:
            raise FileValidationError(
                f"File '{stored.original_name}' has already been added to this session.",
                status_code=409,
            )

        result = _dispatch_extractor(
            stored.extension, stored.storage_path, stored.original_name, settings
        )

        kind = _infer_document_kind(stored.original_name, stored.extension)
        chunks = chunk_segments(
            segments=result.segments,
            kind=kind,
            title=stored.original_name,
            paper_year=result.paper_year,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )

        doc = Document(
            session_id=session.id,
            kind=kind,
            title=stored.original_name,
            storage_ref=stored.relative_ref,
            mime_type=stored.mime_type,
            meta_label=result.meta_label,
            page_count=result.page_count,
            paper_year=result.paper_year,
            file_size_bytes=stored.size_bytes,
            sha256_hash=stored.sha256_hash,
            extraction_status=result.extraction_status,
            extraction_note=result.extraction_note,
        )
        db.add(doc)
        db.flush()

        for item in chunks:
            db.add(
                DocumentChunk(
                    document_id=doc.id,
                    chunk_code=item.chunk_code,
                    page_number=item.page_number,
                    question_number=item.question_number,
                    marks=item.marks,
                    chunk_order=item.chunk_order,
                    content=item.content,
                )
            )

        db.commit()
        db.refresh(doc)
        return doc
    except Exception:
        db.rollback()
        cleanup_stored_file(stored.storage_path)
        raise


def ingest_website_url(
    *,
    db: Session,
    session: StudySession,
    raw_url: str,
    custom_title: str | None,
    settings: Settings,
    http_client=None,
) -> Document:
    """Validate URL against SSRF, fetch readable text, chunk, and persist."""
    _ensure_session_source_capacity(db, session.id, settings)

    result = extract_url(raw_url, settings, http_client=http_client)
    parsed = urlparse(raw_url.strip())
    title = (custom_title or result.title or parsed.netloc)[:255]

    chunks = chunk_segments(
        segments=result.segments,
        kind="web",
        title=title,
        paper_year=None,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )

    if not chunks:
        raise ExtractionError("Website returned no chunkable text.")

    try:
        doc = Document(
            session_id=session.id,
            kind="web",
            title=title,
            mime_type="text/html",
            meta_label=result.meta_label or "Website link",
            page_count=1,
            url=raw_url.strip(),
            accessed_at=datetime.now(timezone.utc),
            extraction_status=result.extraction_status,
            extraction_note=result.extraction_note,
        )
        db.add(doc)
        db.flush()

        for item in chunks:
            db.add(
                DocumentChunk(
                    document_id=doc.id,
                    chunk_code=item.chunk_code,
                    page_number=item.page_number,
                    question_number=item.question_number,
                    marks=item.marks,
                    chunk_order=item.chunk_order,
                    content=item.content,
                )
            )

        db.commit()
        db.refresh(doc)
        return doc
    except Exception:
        db.rollback()
        raise
