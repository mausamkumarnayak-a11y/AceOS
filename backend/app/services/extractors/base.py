"""Shared extractor data structures and exceptions."""

from dataclasses import dataclass, field


class ExtractionError(Exception):
    """Controlled failure raised when document content cannot be extracted."""

    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class ExtractedSegment:
    """A single page, slide, or section of extracted text."""

    text: str
    page_number: int | None = None
    unit_label: str | None = None  # e.g., "Page 3" or "Slide 2"
    is_ocr: bool = False


@dataclass
class ExtractionResult:
    """Structured result returned by every format extractor."""

    segments: list[ExtractedSegment] = field(default_factory=list)
    page_count: int | None = None
    meta_label: str = ""
    paper_year: int | None = None
    title: str | None = None
    extraction_status: str = "completed"
    extraction_note: str | None = None
