"""PPTX extraction service preserving slide numbers, titles, text, and notes."""

from pathlib import Path
from pptx import Presentation

from .base import ExtractedSegment, ExtractionError, ExtractionResult


def extract_pptx(file_path: Path) -> ExtractionResult:
    """Extract text per slide (title, body shapes, tables, speaker notes) from a PPTX deck."""
    try:
        prs = Presentation(str(file_path))
    except Exception as exc:
        raise ExtractionError("Corrupted or unreadable PPTX presentation.") from exc

    total_slides = len(prs.slides)
    if total_slides == 0:
        raise ExtractionError("PPTX presentation contains zero slides.")

    segments: list[ExtractedSegment] = []
    for idx, slide in enumerate(prs.slides, start=1):
        parts: list[str] = []
        title_shape = slide.shapes.title
        title_text = title_shape.text.strip() if title_shape and title_shape.has_text_frame else ""
        if title_text:
            parts.append(f"Slide {idx}: {title_text}")

        for shape in slide.shapes:
            if shape == title_shape:
                continue
            if shape.has_text_frame:
                txt = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                if txt:
                    parts.append(txt)
            elif shape.has_table:
                for row in shape.table.rows:
                    cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                    row_line = " | ".join(c for c in cells if c)
                    if row_line:
                        parts.append(row_line)

        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"Notes: {notes}")

        slide_text = "\n".join(parts).strip()
        if slide_text:
            segments.append(
                ExtractedSegment(
                    text=slide_text,
                    page_number=idx,
                    unit_label=f"Slide {idx}",
                )
            )

    if not segments:
        raise ExtractionError("PPTX presentation contains no readable text.")

    return ExtractionResult(
        segments=segments,
        page_count=total_slides,
        meta_label=f"PPTX, {total_slides} slide{'s' if total_slides != 1 else ''}",
        extraction_status="completed",
    )
