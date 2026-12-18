"""Document metadata, extracted chunks, and source lookup routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import DocumentChunk
from ..schemas import (
    DocumentResponse,
    DocumentWithChunksResponse,
    SourceLookupResponse,
)
from .deps import (
    get_owned_document,
    require_device_id,
    serialize_chunk,
    serialize_document,
)

router = APIRouter(prefix="/api", tags=["documents"])


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document_metadata(
    document_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Retrieve metadata for a single ingested document."""
    doc = get_owned_document(db, document_id, device_id)
    return serialize_document(db, doc)


@router.get("/documents/{document_id}/chunks", response_model=DocumentWithChunksResponse)
def get_document_chunks(
    document_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> DocumentWithChunksResponse:
    """Retrieve extracted text and ordered chunks with page/slide metadata for a document."""
    doc = get_owned_document(db, document_id, device_id)
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.chunk_order.asc())
        .all()
    )
    return DocumentWithChunksResponse(
        document=serialize_document(db, doc),
        chunks=[serialize_chunk(c) for c in chunks],
    )


@router.get("/sources/{source_id}", response_model=SourceLookupResponse)
def get_source_by_id(
    source_id: str,
    device_id: str = Depends(require_device_id),
    db: Session = Depends(get_db),
) -> SourceLookupResponse:
    """Retrieve a source and its extracted chunks (matches frontend api.getSource)."""
    doc = get_owned_document(db, source_id, device_id)
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == doc.id)
        .order_by(DocumentChunk.chunk_order.asc())
        .all()
    )
    return SourceLookupResponse(
        document=serialize_document(db, doc),
        chunks=[serialize_chunk(c) for c in chunks],
    )
