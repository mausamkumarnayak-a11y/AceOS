"""DOCX extraction service preserving paragraphs, headings, and tables."""

from pathlib import Path
from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from .base import ExtractedSegment, ExtractionError, ExtractionResult


def extract_docx(file_path: Path) -> ExtractionResult:
    """Extract ordered paragraphs and tables from a DOCX file."""
    try:
        doc = DocxDocument(str(file_path))
    except Exception as exc:
        raise ExtractionError("Corrupted or unreadable DOCX file.") from exc

    lines: list[str] = []
    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if text:
                lines.append(text)
        elif isinstance(child, CT_Tbl):
            table = Table(child, doc)
            for row in table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                row_text = " | ".join(c for c in cells if c)
                if row_text:
                    lines.append(row_text)

    full_text = "\n".join(lines).strip()
    if not full_text:
        raise ExtractionError("DOCX document contains no readable text.")

    section_count = max(1, len(doc.sections))
    return ExtractionResult(
        segments=[
            ExtractedSegment(
                text=full_text,
                page_number=1,
                unit_label="Document",
            )
        ],
        page_count=section_count,
        meta_label="DOCX document",
        extraction_status="completed",
    )
